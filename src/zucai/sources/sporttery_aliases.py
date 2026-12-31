"""Reviewed exact JC names with explicit competition or national-team scope."""

import csv
import io
import json
from contextlib import contextmanager
from datetime import UTC
from pathlib import Path

from sqlalchemy import select

from zucai import identity_veto
from zucai.db import session_scope
from zucai.models import Match, Team
from zucai.national_team_scope import RENAMED_NATIONAL_PREFIX, jc_national_competitions
from zucai.nations import senior_approval_records
from zucai.sources.base import _atomic_write
from zucai.sources.football_data import CONFIG_ROOT, read_json
from zucai.sources.teams import find_team, normalize_team, upsert_team

ALIASES_PATH = CONFIG_ROOT / "team_aliases/sporttery.json"
FULL_NAMES = "state/audit/jc_full_names.csv"
JC_OTHER_NAME_USES = "state/jc_national_other_names.json"
NATIONAL_TEAM_COMPETITIONS = frozenset({"欧国联", "友谊赛", "世预赛", "欧洲杯", "世界杯"})


def load_aliases(path=None):
    aliases = read_json(path if path is not None else ALIASES_PATH)
    if not isinstance(aliases, dict) or any(
        not isinstance(league, str)
        or not isinstance(entries, dict)
        or any(
            not isinstance(name, str) or not isinstance(row, dict) for name, row in entries.items()
        )
        for league, entries in aliases.items()
    ):
        raise ValueError("竞彩别名配置须按联赛和精确简称组织")
    return aliases


def approved_canonical(aliases, league, raw_name):
    """Use exact approved keys; team scope applies only in listed national competitions."""
    canonical_names = set()
    for configured_league, names in aliases.items():
        entry = names.get(raw_name)
        if entry is None or entry.get("status") != "approved":
            continue
        scope = entry.get("scope", "competition")
        if configured_league != league and not (
            scope == "national_team" and league in NATIONAL_TEAM_COMPETITIONS
        ):
            continue
        if scope not in {"competition", "national_team"} or (
            scope == "national_team" and configured_league not in NATIONAL_TEAM_COMPETITIONS
        ):
            raise ValueError(f"竞彩核准别名的适用范围无效：{configured_league}/{raw_name}")
        canonical = entry.get("canonical")
        if not isinstance(canonical, str) or not canonical.strip():
            raise ValueError(f"竞彩核准别名缺少规范名：{configured_league}/{raw_name}")
        if normalize_team(canonical) != canonical:
            raise ValueError(f"竞彩核准别名的规范名未规范化：{configured_league}/{raw_name}")
        canonical_names.add(canonical)
    if len(canonical_names) > 1:
        raise ValueError(f"竞彩核准别名的适用范围冲突：{league}/{raw_name}")
    return next(iter(canonical_names), None)


def _national_other_names(session):
    if "jc_national_other_names" not in session.info:
        approved, _ = senior_approval_records()
        session.info["jc_national_other_names"] = {
            name: entry["canonical"]
            for entry in approved.values()
            for name in entry.get("other_jc_names", ())
        }
    return session.info["jc_national_other_names"]


def _team_names(session, known, league, home, away, aliases):
    aliases = load_aliases() if aliases is None else aliases
    national = league in jc_national_competitions()
    other_names = _national_other_names(session) if national else {}
    for side, raw_name in (("home", home), ("away", away)):
        canonical = approved_canonical(aliases, league, raw_name)
        alternate = other_names.get(raw_name)
        if alternate is not None:
            if canonical is not None and canonical != alternate:
                raise ValueError(f"竞彩核准别名与国家队备用写法冲突：{raw_name}")
            canonical = alternate
        if canonical is not None:
            owners = {
                team.id
                for team in known
                if any(
                    normalize_team(name).casefold() == canonical.casefold()
                    for name in (team.name, *(team.aliases or []))
                )
            }
            if len(owners) > 1:
                raise ValueError(f"竞彩规范队名存在多个既有身份：{canonical}")
        lookup = canonical if canonical is not None else raw_name
        normalized = normalize_team(lookup).casefold()
        for present in known:
            if (
                any(label.startswith(RENAMED_NATIONAL_PREFIX) for label in present.aliases)
                and normalized
                in {normalize_team(label).casefold() for label in (present.name, *present.aliases)}
                and (not national or lookup != present.name)
            ):
                raise ValueError("竞彩队名或赛事与已定名的成年男子国家队不符")
        yield side, raw_name, canonical, alternate, lookup


def lookup_teams(session, league, home, away, *, aliases=None):
    """Read the JC identities without creating names, aliases or review evidence."""
    known = list(session.scalars(select(Team)))
    names = _team_names(session, known, league, home, away, aliases)
    return tuple(find_team(session, lookup) for _, _, _, _, lookup in names)


def _has_match(session, team):
    return (
        team is not None
        and session.scalar(
            select(Match.match_id)
            .where((Match.home_team_id == team.id) | (Match.away_team_id == team.id))
            .limit(1)
        )
        is not None
    )


def _from_full_name(session, known, game, side, raw):
    # The results page sometimes has only the short spelling. Reuse the original
    # proof on this exact fixture and side only, never as a new global alias.
    if identity_veto.excluded("jc-full", game.league, raw):
        return None
    full = getattr(game, side + "_full", None)
    if not full:
        saved = session.info.get("jc_full_names", {}).get((game.match_id, side, raw))
        current = session.get(Match, game.match_id)
        if saved and current and current.league == game.league:
            team_id = getattr(current, side + "_team_id")
            if int(saved["team_id"]) == team_id:
                return session.get(Team, team_id)
        return None
    if not isinstance(full, str):
        return None
    matches = [
        team
        for team in known
        if full in (team.name, *team.aliases)
        and not team.name.startswith(("apif:", "fdorg:", "jc:", "fd:"))
        and ":" not in full
    ]
    if len(matches) != 1 or not _has_match(session, matches[0]):
        return None
    team = matches[0]
    if any(name.startswith(RENAMED_NATIONAL_PREFIX) for name in team.aliases) and (
        game.league not in jc_national_competitions() or full != team.name
    ):
        return None
    return team


def resolve_teams(session, game, captured, *, aliases=None, candidates=None, other_name_uses=None):
    """Reuse approved canonical names without adding a globally active short alias."""
    known = list(session.scalars(select(Team)))
    teams = []
    names = _team_names(session, known, game.league, game.home, game.away, aliases)
    for side, raw_name, canonical, alternate, lookup in names:
        unresolved = canonical is None and not _has_match(session, find_team(session, lookup))
        full = _from_full_name(session, known, game, side, raw_name) if unresolved else None
        team = full or upsert_team(session, lookup, "jc")
        if alternate is not None and other_name_uses is not None:
            other_name_uses.append((alternate, raw_name, captured))
        if (
            unresolved
            and candidates is not None
            and (not full or getattr(game, side + "_full", None))
        ):
            candidates.append(
                dict(
                    league=game.league,
                    raw_name=raw_name,
                    team_id=team.id,
                    full_name=getattr(game, side + "_full") if full else None,
                    canonical=team.name,
                    evidence=dict(
                        match_id=game.match_id,
                        side=side,
                        kickoff_utc=game.kickoff_utc.astimezone(UTC)
                        .isoformat(timespec="microseconds")
                        .replace("+00:00", "Z"),
                        captured_utc=captured.astimezone(UTC)
                        .isoformat(timespec="microseconds")
                        .replace("+00:00", "Z"),
                    ),
                )
            )
        teams.append(team)
    return tuple(teams)


def _write_name_state(target, value):
    target.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(
        target, (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    )


def save_candidates(database, pending):
    """Write review-only records; the caller coordinates rollback with the database."""
    if not pending:
        return
    target = Path(database).parent / "state/alias_candidates/jc.json"
    candidates = read_json(target) if target.exists() else {}
    for row in pending:
        entry = candidates.setdefault(row["league"], {}).setdefault(
            row["raw_name"],
            dict(
                source="jc", canonical=None, status="pending", team_id=row["team_id"], evidence=[]
            ),
        )
        if entry["team_id"] != row["team_id"]:
            raise ValueError("竞彩简称候选对应多个球队身份，须人工核验")
        if row["evidence"] not in entry["evidence"]:
            entry["evidence"].append(row["evidence"])
    _write_name_state(target, candidates)


def _save_other_name_uses(target, uses, run_id):
    first_uses = read_json(target) if target.exists() else {}
    changed = False
    for canonical, raw_name, captured in sorted(uses, key=lambda use: use[2]):
        names = first_uses.setdefault(canonical, {})
        if raw_name not in names:
            names[raw_name] = dict(run_id=run_id, captured_utc=captured.astimezone(UTC).isoformat())
            changed = True
    if changed:
        _write_name_state(target, first_uses)


def _full_uses(path):
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        return {
            (r["match_id"], r["side"], r["raw_name"]): r for r in csv.DictReader(f, strict=True)
        }


def _save_full_names(path, saved, found):
    for row in found:
        proof = row["evidence"]
        key = (proof["match_id"], proof["side"], row["raw_name"])
        saved.setdefault(key, {**{k: v for k, v in row.items() if k != "evidence"}, **proof})
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=next(iter(saved.values())).keys())
    writer.writeheader()
    writer.writerows(saved.values())
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, out.getvalue().encode())


@contextmanager
def candidate_transaction(engine, *, run_id=None):
    """Keep the JC name evidence in step with the accepted database writes."""
    root = Path(engine.url.database).parent
    queue = root / "state/alias_candidates/jc.json"
    notices = root / JC_OTHER_NAME_USES
    previous = {}
    try:
        with session_scope(engine) as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            candidates, uses = [], []
            path = root / FULL_NAMES
            saved = session.info["jc_full_names"] = _full_uses(path)
            yield session, candidates, uses
            if found := [r for r in candidates if r.get("full_name")]:
                previous[path] = path.read_bytes() if path.exists() else None
                _save_full_names(path, saved, found)
                candidates = [r for r in candidates if not r.get("full_name")]
            if candidates:
                previous[queue] = queue.read_bytes() if queue.exists() else None
                save_candidates(engine.url.database, candidates)
            if run_id and uses:
                previous[notices] = notices.read_bytes() if notices.exists() else None
                _save_other_name_uses(notices, uses, run_id)
    except BaseException:
        for target, original in previous.items():
            if (target.read_bytes() if target.exists() else None) == original:
                continue
            if original is None:
                target.unlink(missing_ok=True)
            else:
                _atomic_write(target, original)
        raise
