"""Import API-Football observations with ID-based teams and official-first linking."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from zucai.db import upsert_match
from zucai.kickoff_moves import schedule_observation, validate_schedule_identity
from zucai.models import Match, Result, Team
from zucai.national_team_scope import RENAMED_NATIONAL_PREFIX, classified_senior_leagues
from zucai.sfc_notice_approvals import (
    RENAMED_PREFIX,
    approved_binding,
    load_approvals,
    national_league,
)
from zucai.sources.api_common import LocalValidationError
from zucai.sources.apif_aliases import binding_scope_allows
from zucai.sources.apif_identity_guard import (
    audit_exclusions,
    excluded_database_matches,
    load_exclusions,
    matching_exclusions,
)
from zucai.sources.apif_national_identity import conflicting_national_ids, validate_national_binding
from zucai.sources.fd_ingest import WINDOW, _canonical
from zucai.sources.jc_counterpart import CounterpartConflict, check_late_observation
from zucai.sources.results import GameResult, apply_result
from zucai.sources.teams import normalize_team

COUNT_KEYS = (
    "inserted",
    "updated",
    "corrected",
    "availability_corrected",
    "availability_quarantined",
    "unchanged",
    "cancelled",
    "skipped",
    "linked_existing",
    "linked_late_jc",
    "linked_fd",
    "linked_fdorg",
    "rejected_rows",
    "suspected_duplicates",
    "held_unbound",
    "assumed",
)

TBD = {"TBD", "NS"}
CANC = {"PST", "CANC", "ABD"}
LIVE = {"1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT", "LIVE"}
FINISHED = {"FT", "AET", "PEN"}
STORED_STATUS = {
    "TBD": "scheduled",
    "NS": "scheduled",
    "FT": "finished",
    "AET": "finished",
    "PEN": "finished",
    "ABD": "cancelled",
    "PST": "cancelled",
    "CANC": "cancelled",
}


class _Suspected(ValueError):
    def __init__(self, reason, candidates):
        super().__init__(reason)
        self.candidates = sorted(set(candidates))


@dataclass(frozen=True)
class _Side:
    name: str
    team: Team | None
    binding: str | None
    automatic: bool = False


class _Teams:
    """Look up canonical and source-qualified identities without fuzzy name matching."""

    def __init__(self, session, aliases):
        self.automatic = {}
        self.geography = None
        self.owners = defaultdict(dict)
        for team in session.scalars(select(Team)):
            self.remember(team)
        self.aliases = aliases
        self.collisions = set()
        self.notice_approvals = None
        if not isinstance(aliases, dict):
            raise LocalValidationError("别名配置必须按联赛和数字ID组织")
        from zucai.sources.apif_aliases import validate_approvals

        validate_approvals(aliases)
        for league, entries in aliases.items():
            if not isinstance(entries, dict):
                raise ValueError(f"联赛别名配置无效：{league}")
            reverse = defaultdict(list)
            for key in entries:
                if (
                    not isinstance(key, str)
                    or not key.isascii()
                    or not key.isdecimal()
                    or key.startswith("0")
                ):
                    continue
                try:
                    name = _canonical(aliases, league, key)
                    if name:
                        owner = self.one(name)
                        reverse[owner.id if owner else name.casefold()].append(key)
                except ValueError:
                    continue  # Resolve rejects just the rows that reference this malformed entry.
            for keys in reverse.values():
                if len(keys) > 1:
                    self.collisions.update((league, key) for key in keys)

    def remember(self, team):
        for name in (team.name, *(team.aliases or [])):
            self.owners[normalize_team(name).casefold()][team.id] = team

    def one(self, label):
        found = self.owners.get(label.casefold(), {})
        if len(found) > 1:
            raise ValueError(f"球队名称或来源ID有多个既有身份：{label}")
        return next(iter(found.values()), None)

    def resolve(self, session, league, provider_id, *, kickoff_utc=None, excluded=()):
        entry = self.aliases.get(league, {}).get(str(provider_id), {})
        if "binding_scope" in entry and not binding_scope_allows(
            entry, league, kickoff_utc=kickoff_utc
        ):
            raise LocalValidationError("binding_scope does not authorize this fixture time/league")
        if (league, str(provider_id)) in self.collisions:
            raise LocalValidationError("同一规范球队对应多个生效的来源球队ID")
        canonical = _canonical(self.aliases, league, str(provider_id))
        provisional = f"apif:team:{provider_id}"
        prefix = f"apif:{league}:team:"
        binding = f"{prefix}{provider_id}"
        previous = self.one(binding)
        independent = self.one(provisional)
        renamed = self.one(f"{RENAMED_NATIONAL_PREFIX}{provider_id}")
        notice_team = self.one(f"{RENAMED_PREFIX}{provider_id}")
        if independent and independent.name != provisional:
            raise ValueError(f"来源保留队名已被用作别名：{provisional}")
        if notice_team and (independent is not None or renamed is not None):
            raise LocalValidationError("体彩通知定名的接口编号出现多个既有身份")
        if renamed is not None and (
            independent is not None or league not in classified_senior_leagues()
        ):
            raise LocalValidationError("已定名国家队的接口编号或赛事类别冲突")
        automatic = False
        if canonical is None:
            if "t175_evidence_sha256" in entry:
                raise LocalValidationError("体彩通知定名须有生效的接口绑定")
            if previous:
                from zucai.identity_clubs import check_stored_binding

                check_stored_binding(self, "apif", league, str(provider_id), previous, binding)
                canonical = previous.name
            elif retained := renamed or notice_team:
                # Keep the provider row outside the approval, without asserting a binding.
                return _Side(retained.name, retained, None)
            elif decision := self.automatic.get((league, str(provider_id))):
                canonical = decision["canonical"]
            else:
                return _Side(provisional, independent, None)
            automatic = True
        if canonical.casefold().startswith("apif:"):
            raise ValueError(f"规范队名使用了来源ID保留前缀：{canonical}")
        team = self.one(canonical)
        if "t175_evidence_sha256" in entry:
            if self.notice_approvals is None:
                self.notice_approvals = load_approvals()
            approval = approved_binding(self.notice_approvals, league, str(provider_id), entry)
            evidence = approval["evidence"]
            approved_row = evidence[f"{evidence['side']}_team_id"]
            if (
                team is None
                or team is not notice_team
                or team.id != approved_row
                or team != previous
            ):
                raise LocalValidationError("体彩通知定名须先通过范围合并")
        elif team is None and "binding_scope" in entry and not national_league(league):
            raise LocalValidationError("俱乐部规范身份缺失，须先建档或完成体彩通知定名")
        if renamed is not None and renamed != team:
            raise LocalValidationError("已定名国家队的获批规范行不一致")
        if notice_team is not None and notice_team != team:
            raise LocalValidationError("体彩通知定名的既有规范行不一致")
        if previous and team != previous:
            raise ValueError(f"来源球队ID的规范身份发生变化：{binding}")
        if team and any(a.startswith(prefix) and a != binding for a in team.aliases):
            raise ValueError(f"规范队名已有不同的来源球队ID：{canonical}")
        if independent and session.scalar(
            select(Match.match_id)
            .where(
                Match.league == league,
                Match.match_id.not_in(excluded),
                or_(Match.home_team_id == independent.id, Match.away_team_id == independent.id),
            )
            .limit(1)
        ):
            # Only a new automatic decision may wait for reconciliation on
            # the provisional row. Local approvals and old bindings still block.
            if automatic and not previous:
                return _Side(provisional, independent, None)
            raise ValueError(f"{binding} 在本联赛已有独立球队身份，须先核对存量比赛")
        return _Side(canonical, team, binding, automatic)

    def sides(self, session, game, unknown, *, blocked=False, excluded=()):
        sides = []
        for provider_id, raw in (
            (game.home_provider_id, game.home_raw),
            (game.away_provider_id, game.away_raw),
        ):
            if blocked:
                name = f"apif:team:{provider_id}"
                if self.one(f"{RENAMED_NATIONAL_PREFIX}{provider_id}") is not None:
                    raise LocalValidationError("已定名国家队的本次观察未通过身份核验")
                if self.one(f"{RENAMED_PREFIX}{provider_id}") is not None:
                    raise LocalValidationError("体彩通知定名球队的本次观察未通过身份核验")
                team = self.one(name)
                if team and team.name != name:
                    raise ValueError(f"来源保留队名已被用作别名：{name}")
                side = _Side(name, team, None)
            else:
                side = self.resolve(
                    session,
                    game.league,
                    provider_id,
                    kickoff_utc=game.kickoff_utc.isoformat(),
                    excluded=excluded,
                )
            if side.binding is None:
                unknown[game.league, provider_id] = raw
            sides.append(side)
        home, away = sides
        if home.name.casefold() == away.name.casefold() or (home.team and home.team == away.team):
            raise LocalValidationError("两个来源球队ID指向同一球队")
        return sides


def _materialize(session, side):
    team = side.team
    if team is None:
        team = Team(name=side.name, aliases=[])
        session.add(team)
    if side.binding and side.binding not in team.aliases:
        team.aliases.append(side.binding)
    if side.binding:
        from zucai.identity_clubs import automatic_marker, remember_auto

        if side.automatic:
            remember_auto(team, side.binding)
        elif (marker := automatic_marker(side.binding)) in team.aliases:
            team.aliases.remove(marker)
    return team


def _validate(game, seen):
    if game.provider != "apif" or any(
        type(value) is not int or value <= 0
        for value in (game.provider_match_id, game.home_provider_id, game.away_provider_id)
    ):
        raise LocalValidationError("来源或比赛/球队数字ID无效")
    if game.home_provider_id == game.away_provider_id:
        raise LocalValidationError("主客球队ID相同")
    if not all(
        isinstance(value, str) and value.strip()
        for value in (game.league, game.home_raw, game.away_raw)
    ):
        raise LocalValidationError("缺少联赛或球队名称")
    if not isinstance(game.kickoff_utc, datetime) or game.kickoff_utc.utcoffset() is None:
        raise LocalValidationError("开球时刻须含UTC偏移")
    if game.status in {"AWD", "WO"}:
        raise LocalValidationError("AWD/WO 判罚比分不作为常规时间赛果")
    if game.status in LIVE and game.kickoff_utc > seen:
        raise LocalValidationError("比赛进行中的观察早于来源开球时间，须核对赛程")
    if game.status in TBD | CANC | LIVE:
        return
    if game.status not in FINISHED:
        raise ValueError(f"未知状态：{game.status}")
    if seen <= game.kickoff_utc or game.regular_time_basis not in {"regular", "derived"}:
        raise LocalValidationError("完赛观察须晚于开球且有明确常规时间比分依据")
    for score in (game.full,) if game.half is None else (game.full, game.half):
        if (
            not isinstance(score, tuple)
            or len(score) != 2
            or any(type(value) is not int or not 0 <= value <= 99 for value in score)
        ):
            raise LocalValidationError("无效的常规时间或半场比分")
    if game.half and any(a > b for a, b in zip(game.half, game.full, strict=True)):
        raise LocalValidationError("半场比分大于全场比分")


def _check_capture(games, seen):
    """Index valid rows by source team so the first processed row cannot claim an ambiguous link."""
    rows, per_team = [], defaultdict(list)
    for game in games:
        try:
            _validate(game, seen)
        except (TypeError, ValueError, OverflowError) as exc:
            rows.append((game, str(exc)))
            continue
        rows.append((game, None))
        if game.status not in CANC:
            for team_id in (game.home_provider_id, game.away_provider_id):
                per_team[game.league, team_id].append((game.kickoff_utc, game.provider_match_id))
    return rows, per_team


def _check_claims(game, per_team, target=None):
    when = target.kickoff_utc if target else game.kickoff_utc
    if isinstance(when, str):
        when = datetime.fromisoformat(when)
    others = set()
    for team_id in (game.home_provider_id, game.away_provider_id):
        for kickoff, other_id in per_team[game.league, team_id]:
            if other_id != game.provider_match_id and abs(kickoff - when) <= WINDOW:
                others.add(f"apif:{other_id}")
    if others:
        if target:
            others.add(target.match_id)
        raise _Suspected("本批三小时内同队有多个来源比赛ID", others)


class _HeldUnbound(_Suspected):
    pass


def _only_unbound(session, key, game, sides, existing, conflicts, exact):
    """Downgrade only the identity guard, after checking substantive risks."""
    if existing or len(conflicts["jc"]) != 1 or any(exact.values()):
        return False
    if any(conflicts[source] for source in ("fd", "fdorg", "apif")):
        return False
    candidate = session.get(Match, conflicts["jc"][0])
    if (candidate.counterpart_id or "").startswith("apif:"):
        return False
    if session.scalar(select(Match.match_id).where(Match.counterpart_id == key)):
        return False
    for side, target_id in zip(
        sides, (candidate.home_team_id, candidate.away_team_id), strict=True
    ):
        if side.binding is not None and (side.team is None or side.team.id != target_id):
            return False
    result = session.get(Result, candidate.match_id)
    if result and game.full and (result.home_goals, result.away_goals) != game.full:
        return False
    return True


def _link_target(session, key, game, sides, existing, per_team, *, retain=False):
    _check_claims(game, per_team)
    pair = tuple(side.team.id if side.team else None for side in sides)
    known = all(side.binding is not None for side in sides)
    prefix = f"apif:{game.league}:team:"
    observed = {
        f"{prefix}{provider_id}" for provider_id in (game.home_provider_id, game.away_provider_id)
    }

    def other_binding(team_id):
        bindings = {
            alias
            for alias in (session.get(Team, team_id).aliases or [])
            if alias.startswith(prefix)
        }
        if len(bindings) != 1:
            return False
        binding = next(iter(bindings))
        number = binding[len(prefix) :]
        return (
            number.isascii()
            and number.isdecimal()
            and not number.startswith("0")
            and binding not in observed
        )

    linked_fd = None
    if existing and (existing.counterpart_id or "").startswith("fd:"):
        from zucai.sources.fd_apif_counterpart import check_linked_observation

        try:
            linked_fd = check_linked_observation(session, existing, game, pair)
        except CounterpartConflict as exc:
            raise _Suspected(str(exc), exc.candidates) from exc
    window = session.scalars(
        select(Match).where(
            Match.source.in_(("jc", "fd", "fdorg", "apif")),
            Match.match_id != key,
            Match.league == game.league,
            Match.kickoff_utc.between(game.kickoff_utc - WINDOW, game.kickoff_utc + WINDOW),
        )
    )
    exact, conflicts = defaultdict(list), defaultdict(list)
    other_apif = False
    raw_names = {normalize_team(raw).casefold() for raw in (game.home_raw, game.away_raw)}
    for candidate in window:
        oriented = (candidate.home_team_id, candidate.away_team_id)
        source = candidate.source
        other_apif |= source == "apif"
        if linked_fd is not None and candidate.match_id == linked_fd.match_id:
            exact[source].append(candidate)
        elif source != "apif" and known and pair == oriented:
            exact[source].append(candidate)
        elif (
            (source != "apif" and not known and not any(other_binding(t) for t in oriented))
            or source == "fdorg"
            and any(session.get(Team, t).name.startswith("fdorg:team:") for t in oriented)
            or any(t in pair for t in oriented)
            # T08 may retain provisional English teams. Their names can veto a duplicate,
            # but only two verified numeric identities can ever establish a link.
            or source in {"fd", "fdorg"}
            and any(
                normalize_team(session.get(Team, t).name).casefold() in raw_names for t in oriented
            )
        ):
            conflicts[source].append(candidate.match_id)
    if conflicts["apif"]:
        raise _Suspected("同联赛三小时内已有另一 apif 比赛ID", conflicts["apif"])
    if (
        not known
        and not other_apif
        and _only_unbound(session, key, game, sides, existing, conflicts, exact)
    ):
        raise _HeldUnbound("球队未绑定，三小时竞彩窗口暂缓入库", conflicts["jc"])
    if retain:
        for source in ("jc", "fd", "fdorg"):
            if conflicts[source] or len(exact[source]) > 1:
                raise _Suspected(
                    f"{source} 多来源赛果关系有身份冲突或多候选",
                    conflicts[source] + [m.match_id for m in exact[source]],
                )
        if existing and (
            existing.league != game.league
            or (existing.home_team_id, existing.away_team_id) != pair
            or abs(datetime.fromisoformat(existing.kickoff_utc) - game.kickoff_utc) > WINDOW
        ):
            raise _Suspected("既有付费行的身份或开球与观察不符", [key])
    target = None
    for source in ("jc", "fd", "fdorg"):
        matches = exact[source]
        candidates = conflicts[source] + [m.match_id for m in matches]
        if (
            conflicts[source]
            or len(matches) > 1
            or (not retain and existing and matches and source != "jc" and linked_fd is None)
        ):
            raise _Suspected(f"{source} 候选身份不全、主客冲突或存在重复比赛", candidates)
        if matches:
            target = matches[0]
            _check_claims(game, per_team, target)
            if existing and source == "jc" and not retain:
                try:
                    check_late_observation(session, existing, game, pair, target)
                except CounterpartConflict as exc:
                    raise _Suspected(str(exc), exc.candidates) from exc
            break
    if linked_fd is not None and (target is None or target.match_id != linked_fd.match_id):
        raise _Suspected("既有 apif→fd 链接与本次候选不符", [linked_fd.match_id])
    claimed = set(session.scalars(select(Match.match_id).where(Match.counterpart_id == key)))
    if (
        target is None
        and len(claimed) == 1
        and existing
        and known
        and existing.league == game.league
        and existing.source == "apif"
        and datetime.fromisoformat(existing.kickoff_utc) == game.kickoff_utc
    ):
        from zucai.national_match_links import current_national_pair

        jc = session.get(Match, next(iter(claimed)))
        fixtures = session.scalars(
            select(Match).where(Match.source == "apif", Match.kickoff_utc == game.kickoff_utc)
        )
        if jc.status != "cancelled" and current_national_pair(
            vars(jc), vars(existing), fixtures=(vars(m) for m in fixtures)
        ):
            return None
    if claimed and (target is None or claimed != {target.match_id}):
        raise _Suspected("来源比赛ID已有另一关联，当前身份或开球无法复核", claimed)
    if (
        target
        and (target.counterpart_id or "").startswith("apif:")
        and target.counterpart_id != key
    ):
        raise _Suspected("候选比赛已有其他 apif 比赛ID", [target.match_id])
    return target


def _reconcile_unsettled(match, score, seen):
    """Reconcile an independently identified, post-kickoff non-final observation with a score."""
    last = datetime.fromisoformat(match.result_checked_utc) if match.result_checked_utc else None
    if score.available_utc is not None:
        if score.available_source != "assumed" or seen < datetime.fromisoformat(
            score.available_utc
        ):
            return None
        if last is not None and match.result_provider == "apif":
            if last < seen:
                return (
                    None  # A final score was already observed before this later status regression.
                )
            if last > seen:
                score.available_utc = match.result_checked_utc
                score.available_source = "captured"
                return "availability_corrected"
        score.available_utc = score.available_source = None
    elif last is not None and seen <= last:
        return None  # Already excluded from training; retain the newer observation.
    if last is None or seen > last:
        match.result_checked_utc = seen
    return "availability_quarantined"


def _persist(
    session,
    key,
    game,
    seen,
    assume,
    existing,
    sides,
    *,
    actual_clock=False,
    binding_replay=False,
    raw_sha256="",
    raw_location="",
):
    old = session.get(Result, key, populate_existing=True)
    if existing:
        validate_schedule_identity(existing, game, sides, "apif")
    live = game.status in LIVE
    # The schema uses scheduled for an unsettled fixture. A LIVE row can only have a past kickoff.
    status = "scheduled" if live else STORED_STATUS[game.status]
    previous = existing.status if existing else None
    kickoff = datetime.fromisoformat(existing.kickoff_utc) if existing else None
    checked = max(
        (
            datetime.fromisoformat(t)
            for t in (
                existing.result_checked_utc if existing else None,
                # T63 availability is the import clock, not source observation order.
                old.available_utc
                if old and (not actual_clock or not (existing and existing.result_checked_utc))
                else None,
            )
            if t
        ),
        default=None,
    )
    if (
        status == "scheduled"
        and old
        and previous == "finished"
        and game.kickoff_utc == kickoff <= seen
    ):
        resolution = _reconcile_unsettled(existing, old, seen)
        if resolution:
            return resolution, False, ()
    if live and (old or previous in {"finished", "cancelled"}):
        return "skipped", False, ()
    changed = bool(
        old
        and (
            (old.home_goals, old.away_goals) != game.full
            or (game.half is not None and (old.ht_home_goals, old.ht_away_goals) != game.half)
        )
    )
    if checked and seen <= checked:
        if seen == checked and (
            status != previous or kickoff != game.kickoff_utc or (old and changed)
        ):
            raise LocalValidationError("同一采集时刻出现冲突的赛程或比分")
        return "unchanged", False, ()
    if (
        status == "scheduled"
        and kickoff
        and game.kickoff_utc <= seen
        and game.kickoff_utc != kickoff
    ):
        raise LocalValidationError("未结算观察已到开球时间，但与原有赛程的开球时刻不符")
    if status == "scheduled" and (
        old or previous == "finished" or (previous == "cancelled" and game.kickoff_utc <= seen)
    ):
        return "unchanged", False, ()
    # The page was already captured. Rechecking an old binding alone must
    # not advance result_checked_utc on a match already in the database.
    if (
        binding_replay
        and not live
        and previous == status
        and kickoff == game.kickoff_utc
        and not changed
        and (status == "scheduled" or (status == "finished" and old and old.available_utc))
    ):
        return "unchanged", False, ()
    teams = [_materialize(session, side) for side in sides]
    session.flush()
    if status == "scheduled":
        upsert_match(
            session,
            match_id=key,
            source="apif",
            league=game.league,
            home_team_id=teams[0].id,
            away_team_id=teams[1].id,
            kickoff_utc=game.kickoff_utc,
            writer="apif_schedule",
            captured_utc=seen,
            raw_sha256=raw_sha256,
            raw_location=raw_location,
            status="scheduled",
            result_checked_utc=seen,
            result_provider="apif",
        )
        if previous is None:
            return "inserted", False, teams
        outcome = (
            "updated" if live or previous != status or kickoff != game.kickoff_utc else "unchanged"
        )
        return outcome, False, teams
    observed = GameResult(
        key,
        game.league,
        None,
        teams[0].name,
        teams[1].name,
        game.kickoff_utc.date(),
        status,
        game.full if status == "finished" else None,
        game.half if status == "finished" else None,
        kickoff_utc=game.kickoff_utc,
        raw_sha256=raw_sha256,
        raw_location=raw_location,
    )
    if old and old.available_utc and status == "finished" and not changed:
        if datetime.fromisoformat(old.available_utc) <= game.kickoff_utc:
            raise LocalValidationError("开球更改后原比分可知时刻不再有效，须人工复核")
    # A later known non-final observation rules out an earlier assumed availability.
    if old and (old.available_utc is None or old.available_source in {"published", "captured"}):
        assume = None
    elif checked and assume and not old and game.kickoff_utc + assume <= checked:
        assume = None
    state = apply_result(session, observed, seen, assume, apif_teams=teams)
    if state in {"unchanged", "cancelled"}:
        return state, False, teams
    if old:
        session.flush()
        session.refresh(old)  # Expose the persisted UTC strings and any DB correction trigger.
    outcome = "inserted" if previous is None else "updated"
    if changed or previous == "cancelled":
        outcome = "corrected"
    return outcome, state == "assumed", teams


def import_apif_games(
    session,
    games,
    *,
    seen,
    assume,
    aliases,
    retain_results=False,
    link_only_if_matched=False,
    binding_replays=(),
    imported_utc=None,
    exclusions=None,
    guard_rows=None,
    national_bindings=(),
    origin_sha256=None,
    origin_location="",
    round_audit_dir=None,
    replay_match_ids=None,
):
    """Import one capture in the caller's transaction, with a savepoint per fixture."""
    if not isinstance(seen, datetime) or seen.utcoffset() is None:
        raise LocalValidationError("采集时刻须含UTC偏移")
    if assume is not None and (
        not isinstance(assume, timedelta) or not timedelta(0) < assume <= timedelta(days=14)
    ):
        raise LocalValidationError("--assume-known-after 须为正延时且不超过14天")
    conn = session.connection()
    if conn.dialect.name == "sqlite" and not conn.connection.driver_connection.in_transaction:
        # SQLite can otherwise commit a top-level SAVEPOINT independently of the caller.
        conn.exec_driver_sql("BEGIN IMMEDIATE")
    index = _Teams(session, aliases)
    exclusions = load_exclusions() if exclusions is None else exclusions
    guard_rows = {} if guard_rows is None else guard_rows
    excluded = set(excluded_database_matches(session, exclusions))
    from zucai.predict.training_sources import actual_result_leagues

    retained_leagues = actual_result_leagues() if retain_results else set()
    imported = imported_utc if imported_utc is not None else datetime.now(UTC)
    rows, per_team = _check_capture(games, seen)
    leagues = {game.league for game, invalid in rows if not invalid}
    national_bindings = {binding for binding in national_bindings if binding[0] in leagues}
    national_conflicts = conflicting_national_ids(session, national_bindings)
    observation_blocks = {}
    for game, invalid in rows:
        if invalid:
            continue
        match_id = f"apif:{game.provider_match_id}"
        if hits := tuple(
            matching_exclusions(
                exclusions, game.league, (game.home_provider_id, game.away_provider_id), match_id
            )
        ):
            observation_blocks[match_id] = hits
    excluded.update(observation_blocks)
    from zucai.identity_clubs import capture_rules, remember_stored_bindings

    index.automatic = capture_rules(session, "apif", index, rows, STORED_STATUS, excluded)
    counts = dict.fromkeys(COUNT_KEYS, 0)
    rejected, suspected, held, links, outcomes = [], [], [], [], []
    unmatched = {}
    rounds = []
    shootouts = []
    for game, invalid in rows:
        if (
            replay_match_ids is not None
            and f"apif:{game.provider_match_id}" not in replay_match_ids
        ):
            continue
        audit = dict(
            competition_code=game.competition_code,
            league=game.league,
            provider_match_id=game.provider_match_id,
            home_provider_id=game.home_provider_id,
            away_provider_id=game.away_provider_id,
            home=game.home_raw,
            away=game.away_raw,
            status=game.status,
            kickoff_utc=game.kickoff_utc.isoformat()
            if isinstance(game.kickoff_utc, datetime)
            else str(game.kickoff_utc),
        )
        unknown = {}
        teams = []
        assumed = False
        key = f"apif:{game.provider_match_id}"
        match_id = key
        try:
            with session.begin_nested():
                if invalid:
                    raise ValueError(invalid)
                existing = session.get(Match, key, populate_existing=True)
                blocks = observation_blocks.get(key, ())
                audit_exclusions(guard_rows, blocks, aliases, key)
                if key in excluded and existing:
                    counts["skipped"] += 1
                    continue
                if not blocks:
                    for provider_id in (game.home_provider_id, game.away_provider_id):
                        team_key = str(provider_id)
                        if (game.league, team_key) in national_bindings:
                            validate_national_binding(
                                index,
                                team_key,
                                aliases[game.league][team_key],
                                national_conflicts,
                                session=session,
                            )
                sides = index.sides(session, game, unknown, blocked=bool(blocks), excluded=excluded)
                retain = game.league in retained_leagues
                if retain and (
                    not isinstance(imported, datetime)
                    or imported.utcoffset() is None
                    or imported < seen
                ):
                    raise LocalValidationError("实际导入核验时刻须带时区且不能早于来源捕获")
                if game.status not in CANC:
                    _check_claims(game, per_team)
                game, move = schedule_observation(
                    session,
                    existing,
                    game,
                    sides,
                    source="apif",
                    seen=seen,
                    raw_sha256=origin_sha256,
                    raw_location=origin_location,
                    retain=retain,
                    replay=replay_match_ids is not None,
                )
                if move and not move.applied:
                    counts["suspected_duplicates"] += 1
                    suspected.append(dict(audit, candidates=[key], reason=move.reason))
                    continue
                target = _link_target(session, key, game, sides, existing, per_team, retain=retain)
                # Stored-page gap filling may link an earlier source but must never
                # create the parallel result row used by ordinary paid imports.
                if retain and not (link_only_if_matched and target):
                    # A linked observation still has its own original score and
                    # clock. Existing counterpart/score fields are never replaced.
                    outcome, assumed, teams = _persist(
                        session,
                        key,
                        game,
                        seen,
                        None,
                        existing,
                        sides,
                        actual_clock=True,
                        binding_replay=key in binding_replays,
                        raw_sha256=origin_sha256,
                        raw_location=origin_location,
                    )
                    session.flush()
                    paid = session.get(Match, key)
                    if (
                        outcome in {"inserted", "updated", "corrected"} and game.status in FINISHED
                    ) or outcome == "availability_corrected":
                        score = session.get(Result, key)
                        score.available_utc = max(
                            datetime.fromisoformat(score.available_utc), imported
                        )
                    if all(side.binding is not None for side in sides):
                        from zucai.result_source_identity import record_result_identity

                        record_result_identity(session, paid, imported)
                    if target:
                        from zucai.result_source_links import record_result_link

                        targets = session.scalars(
                            select(Match).where(
                                Match.source.in_(("jc", "fd", "fdorg")),
                                Match.league == paid.league,
                                Match.home_team_id == paid.home_team_id,
                                Match.away_team_id == paid.away_team_id,
                                Match.kickoff_utc.between(
                                    game.kickoff_utc - WINDOW, game.kickoff_utc + WINDOW
                                ),
                            )
                        )
                        for other in targets:
                            record_result_link(session, paid, other, imported)
                elif target and not (existing and game.status in CANC):
                    if target.source == "jc" and existing:
                        if move:
                            move.new_status = existing.status
                        else:
                            schedule_observation(
                                session,
                                existing,
                                game,
                                sides,
                                source="apif",
                                seen=seen,
                                raw_sha256=origin_sha256,
                                raw_location=origin_location,
                                retain=False,
                                replay=replay_match_ids is not None,
                                link_only=True,
                            )
                    match_id = target.match_id
                    outcome = (
                        "linked_existing" if target.source == "jc" else "linked_" + target.source
                    )
                    if target.source == "jc" and target.counterpart_id is None:
                        if existing:
                            outcome = "linked_late_jc"
                        target.counterpart_id = key
                else:
                    outcome, assumed, teams = _persist(
                        session,
                        key,
                        game,
                        seen,
                        assume,
                        existing,
                        sides,
                        binding_replay=key in binding_replays,
                        raw_sha256=origin_sha256,
                        raw_location=origin_location,
                    )
                if move and outcome == "unchanged":
                    outcome = "updated"
                if not teams and outcome != "skipped":
                    remember_stored_bindings(sides)
                session.flush()
        except _HeldUnbound as exc:
            counts["held_unbound"] += 1
            held.append(
                dict(audit, candidates=exc.candidates, reason=str(exc), reason_code="held_unbound")
            )
            unmatched.update(unknown)
            continue
        except _Suspected as exc:
            counts["suspected_duplicates"] += 1
            suspected.append(dict(audit, candidates=exc.candidates, reason=str(exc)))
            unmatched.update(unknown)
            continue
        except (ValueError, TypeError, KeyError, IntegrityError, OverflowError) as exc:
            counts["rejected_rows"] += 1
            rejected.append(dict(audit, reason=str(exc)))
            continue
        for team in teams:
            index.remember(team)
        unmatched.update(unknown)
        counts[outcome] += 1
        counts["assumed"] += int(assumed)
        record = dict(audit, apif_id=key, match_id=match_id, outcome=outcome)
        if outcome in {"availability_corrected", "availability_quarantined"}:
            result = session.get(Result, key)
            record.update(
                available_utc=result.available_utc, available_source=result.available_source
            )
        if outcome == "availability_quarantined":
            counts["rejected_rows"] += 1
            rejected.append(
                dict(audit, reason="已知该时仍未结算，缺可靠的更晚终场采集时刻，已隔离比分可知时间")
            )
        outcomes.append(record)
        if game.round_label or game.matchday is not None:
            rounds.append((game, key, match_id))
        if game.penalties is not None:
            shootouts.append((key, match_id, game.penalties, seen, origin_sha256))
        if outcome in {"linked_existing", "linked_late_jc", "linked_fd", "linked_fdorg"}:
            field = "jc_id" if target.source == "jc" else outcome.removeprefix("linked_") + "_id"
            links.append({**record, field: match_id})
    from zucai.match_rounds import store_rounds
    from zucai.match_shootouts import store_shootouts

    store_rounds(
        session,
        rounds,
        seen,
        origin_sha256,
        round_audit_dir,
        insert_only=replay_match_ids is not None,
    )
    store_shootouts(session, shootouts, audit_dir=round_audit_dir)
    return dict(
        counts,
        rejected=rejected,
        suspected=suspected,
        held=held,
        links=links,
        outcomes=outcomes,
        unmatched_names=[
            {"league": league, "id": i, "name": unmatched[league, i]}
            for league, i in sorted(unmatched)
        ],
    )
