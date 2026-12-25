"""Move mutable fixture references within an already checked identity plan."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import inspect, or_, select, update
from sqlalchemy.exc import IntegrityError

from zucai.models import (
    ApifFixtureIndex,
    Match,
    MatchEvent,
    MatchHalfStat,
    MatchInjury,
    MatchLineup,
    MatchStat,
    Team,
)
from zucai.sources.apif_stats import instant
from zucai.stats_match_identity import (
    MatchWindows,
    has_bound_team,
    matches_provider_fixture,
    record_technical_links,
    verified_match_groups,
)

TECHNICAL = (MatchStat, MatchHalfStat, MatchEvent, MatchLineup, MatchInjury)


def _team_references(session):
    """Include legacy or extension tables not represented in the current ORM."""
    inspector = inspect(session.connection())
    for table in inspector.get_table_names():
        for fk in inspector.get_foreign_keys(table):
            if fk["referred_table"] == "teams" and fk["referred_columns"] == ["id"]:
                yield table, fk["constrained_columns"][0]


def delete_if_unused(session, temporary, row):
    session.flush()
    if "team_references" not in session.info:
        session.info["team_references"] = list(_team_references(session))
    refs = {}
    quote = session.connection().dialect.identifier_preparer.quote
    for table, col in session.info["team_references"]:
        count = (
            session.connection()
            .exec_driver_sql(
                f"SELECT COUNT(*) FROM {quote(table)} WHERE {quote(col)}=?", (temporary.id,)
            )
            .scalar_one()
        )
        if count:
            refs[table] = refs.get(table, 0) + count
    if refs:
        note(row, remaining_references=refs)
        return False
    session.delete(temporary)
    session.flush()
    return True


def note(row, **fields):
    evidence = json.loads(row["alias_source"])
    evidence.update(fields)
    row["alias_source"] = json.dumps(evidence, ensure_ascii=False, sort_keys=True)


def move_technical(session, temporary, target, games, row):
    """Move just the approved matches and their mutable identities, never frozen proof rows."""
    from zucai.injuries_storage import injury_content_sha256

    old, new = temporary.id, target.id
    provider_id = int(row["team_id"])
    by_id = {game.match_id: game for game in games}
    counts = {}
    for model in TECHNICAL:
        table = model.__table__
        affected = table.c.match_id.in_(by_id)
        wrong = or_(
            (table.c.side == "home") & (table.c.team_id != Match.home_team_id),
            (table.c.side == "away") & (table.c.team_id != Match.away_team_id),
            (table.c.team_id == old)
            & (table.c.provider == "apif")
            & (table.c.provider_team_id != provider_id),
        )
        if (
            session.scalar(
                select(table.c.id)
                .join(Match, Match.match_id == table.c.match_id)
                .where(affected, wrong)
                .limit(1)
            )
            is not None
        ):
            raise ValueError(f"{table.name} 主客或接口球队编号与比赛不符")
        affected = affected & (table.c.team_id == old)
        if model is MatchInjury:
            injuries = list(session.scalars(select(MatchInjury).where(affected)))
            for injury in injuries:
                if (
                    injury_content_sha256(
                        injury.raw_value,
                        dict(team_id=old, match_id=injury.match_id, side=injury.side),
                    )
                    != injury.content_sha256
                ):
                    raise ValueError("并队前伤停内容校验失败")
                injury.team_id = new
                injury.content_sha256 = injury_content_sha256(
                    injury.raw_value, dict(team_id=new, match_id=injury.match_id, side=injury.side)
                )
            counts[table.name] = len(injuries)
        else:
            counts[table.name] = session.execute(
                update(table).where(affected).values(team_id=new)
            ).rowcount
    for index in session.scalars(
        select(ApifFixtureIndex).where(ApifFixtureIndex.match_id.in_(by_id))
    ):
        game = by_id[index.match_id]
        side = "home" if game.home_team_id == old else "away"
        if (
            index.provider_fixture_id != game.match_id.removeprefix("apif:")
            or (index.league, index.home_team_id, index.away_team_id)
            != (game.league, game.home_team_id, game.away_team_id)
            or getattr(index, side + "_provider_id") != provider_id
        ):
            raise ValueError("接口比赛索引与球队编号不一致")
        setattr(index, side + "_team_id", new)
        counts["apif_fixture_index"] = counts.get("apif_fixture_index", 0) + 1
    if any(counts.values()):
        note(row, technical_rows=counts)
    for game in games:
        if new in (game.home_team_id, game.away_team_id):
            raise ValueError("投影后主客球队相同")
        if game.home_team_id == old:
            game.home_team_id = new
        elif game.away_team_id == old:
            game.away_team_id = new
        else:
            raise ValueError("比赛已不属于待合并球队")
    session.flush()


def _claimed_elsewhere(session, match, member_ids, *, record_proof):
    target = match.counterpart_id
    if not target or target in member_ids:
        return False
    # FD ingestion can leave just a reference on the JC row. Keep it intact
    # and require a T181 proof instead of relying on a new JC pointer.
    if record_proof and match.source == "jc" and target.startswith("fd:"):
        return session.get(Match, target) is not None
    return True


def confirm_peers(session, games, *, required, scoped, checking=None):
    """T181 checks for a retained provider row and a unique exact peer group."""

    session.info.pop("t181_provider_binding_owners", None)
    linked = []
    opponents = {t for m in games for t in (m.home_team_id, m.away_team_id)}
    windows = MatchWindows(
        session.scalars(
            select(Match).where(
                or_(Match.home_team_id.in_(opponents), Match.away_team_id.in_(opponents))
            )
        )
    )
    groups = verified_match_groups(session)
    for game in games:
        if checking is not None:
            checking[:] = [game.match_id]
        peers = windows.nearby(game.home_team_id, game.away_team_id, instant(game.kickoff_utc))
        if not any(
            other.match_id != game.match_id and other.league == game.league
            for other in peers.values()
        ):
            continue
        member_ids = set(peers)
        fixture = game.match_id.removeprefix("apif:")
        bound = all(
            has_bound_team(session, m, t)
            for m in peers.values()
            if m.source in {"apif", "fdorg"}
            for t in (m.home_team_id, m.away_team_id)
        )
        if not bound and not required:
            continue
        if (
            not bound
            or not windows.exact(list(peers.values()))
            or not matches_provider_fixture(member_ids, fixture)
        ):
            raise ValueError("同联赛三小时内规范身份已有比赛")
        # Legacy JC rows sometimes lack the canonical fractional-second format
        # required by immutable result snapshots. Keep T41's JC link for those
        # rows without rewriting the original kickoff or forging a T181 proof.
        pointer_only = (
            (scoped or not required)
            and {m.source for m in peers.values()} == {"apif", "jc"}
            and any(
                m.kickoff_utc
                != instant(m.kickoff_utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
                for m in peers.values()
            )
        )
        if any(
            _claimed_elsewhere(session, m, member_ids, record_proof=not pointer_only)
            for m in peers.values()
        ) or any(not groups.get(mid, set()) <= member_ids for mid in member_ids):
            raise ValueError("同场比赛已有其他来源占用")
        if session.scalar(
            select(Match.match_id)
            .where(Match.counterpart_id.in_(member_ids), ~Match.match_id.in_(member_ids))
            .limit(1)
        ) or session.scalar(
            select(ApifFixtureIndex.provider_fixture_id)
            .where(
                ApifFixtureIndex.match_id.in_(member_ids),
                ApifFixtureIndex.provider_fixture_id != fixture,
            )
            .limit(1)
        ):
            raise ValueError("同场比赛已有其他来源占用")
        if pointer_only:
            continue
        if record_technical_links(session, peers.values(), datetime.now(UTC)):
            linked.append(sorted(member_ids))
    return linked


@dataclass
class IdentityMove:
    temporary: Team
    target: Team
    binding: str
    games: list
    row: dict
    conflicts: set
    links: list
    scoped: bool = False


def _joint_plans(plans):
    # Two provisional opponents of one stored fixture may need to move together
    # before its already-canonical peer can be verified.
    parents = list(range(len(plans)))

    def root(i):
        while parents[i] != i:
            i = parents[i]
        return i

    games = {}
    for i, move in enumerate(plans):
        for game in move.games:
            mid = game.match_id
            other = games.setdefault(mid, i)
            parents[root(i)] = root(other)
    grouped = {}
    for i, move in enumerate(plans):
        grouped.setdefault(root(i), []).append(move)
    return grouped.values()


def apply_moves(session, plans):
    ordered = sorted(plans, key=lambda move: (move.temporary.id, move.row["league"]))
    for group in _joint_plans(ordered):
        checking = []
        try:
            with session.begin_nested():
                for plan in group:
                    move_technical(session, plan.temporary, plan.target, plan.games, plan.row)
                    if plan.binding not in plan.target.aliases:
                        plan.target.aliases.append(plan.binding)
                session.flush()
                for plan in group:
                    if plan.conflicts or plan.links:
                        ids = plan.conflicts | {m.match_id for m, _ in plan.links}
                        pairs = confirm_peers(
                            session,
                            [m for m in plan.games if m.match_id in ids],
                            required=bool(plan.conflicts),
                            scoped=plan.scoped,
                            checking=checking,
                        )
                        if pairs:
                            note(plan.row, verified_groups=pairs)
        except (IntegrityError, ValueError) as exc:
            for plan in group:
                evidence = json.loads(plan.row["alias_source"])
                if checking:
                    evidence["blocked_match_ids"] = checking
                for key in ("technical_rows", "verified_groups"):
                    evidence.pop(key, None)
                plan.row.update(
                    reason=str(exc) if isinstance(exc, ValueError) else "并队数据约束冲突",
                    alias_source=json.dumps(evidence, ensure_ascii=False, sort_keys=True),
                )
                yield plan, False
        else:
            for plan in group:
                yield plan, True
