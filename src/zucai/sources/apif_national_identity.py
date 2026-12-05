"""Use approved Nations League IDs in the specifically authorized senior competitions."""

from collections import defaultdict

from sqlalchemy import or_, select

from zucai.alias_propagation import propagated_entry
from zucai.models import ApifFixtureIndex, Match, Team
from zucai.national_team_scope import (
    RENAMED_NATIONAL_PREFIX,
    classified_senior_competitions,
    jc_national_competitions,
    senior_competitions,
)
from zucai.nations import (
    LEAGUE,
    SENIOR_CATEGORY,
    identities,
    senior_approval,
    senior_approval_records,
)
from zucai.sources.teams import normalize_team

TARGET_CODES = (1, 4, 10, 32, 960, 1222)
CATEGORY = SENIOR_CATEGORY


def _from_nations(entry):
    return (
        isinstance(entry, dict)
        and entry.get("status") == "approved"
        and any(
            isinstance(item, dict)
            and item.get("kind") == "same_provider_id"
            and item.get("source_league") == LEAGUE
            for item in (entry.get("evidence") or ())
        )
    )


def _senior_rules(aliases):
    approvals, held = senior_approval_records()
    for key, entry in list(approvals.items()):
        names = {
            local[key]["canonical"]
            for local in aliases.values()
            if isinstance(local, dict)
            and isinstance(local.get(key), dict)
            and local[key].get("status") in {"approved", "auto_verified"}
            and isinstance(local[key].get("canonical"), str)
        }
        if names - {entry["canonical"]}:
            del approvals[key]
            held[key] = "同一来源编号已对应不同规范队名"
    return approvals, held


def new_senior_aliases(aliases, *, decisions=None):
    """Project only the new signed approvals and leave legacy entries untouched."""
    approvals, held = _senior_rules(aliases)
    output, projected = dict(aliases), set()
    for key, entry in approvals.items():
        for league in entry["binding_scope"]["leagues"]:
            if key not in aliases.get(league, {}):
                output[league] = {**output.get(league, {}), key: entry}
                projected.add((league, key))
    if decisions is not None:
        decisions.update(approved=approvals, held=held)
    return output, projected


def scoped_national_aliases(aliases, source_sha, *, decisions=None):
    """Project signed scopes in memory, preserving independent local approvals."""
    origins = aliases.get(LEAGUE, {})
    direct = {
        (league, key)
        for league, records in aliases.items()
        if isinstance(records, dict)
        for key, entry in records.items()
        if _from_nations(entry)
    }
    if not origins and not direct:
        return new_senior_aliases(aliases, decisions=decisions)
    senior = senior_competitions()
    effective = dict(aliases)
    bindings = set()
    for code in TARGET_CODES:
        league = senior[code]
        existing = aliases.get(league, {})
        updated = dict(existing)
        bindings.update((league, key) for key in existing if (league, key) in direct)
        for key, source in origins.items():
            scope = source.get("binding_scope", {})
            if source.get("status") != "approved" or league not in scope.get("leagues", ()):
                continue
            _validate_approval(key, source)
            if key not in existing:
                updated[key] = propagated_entry(source, LEAGUE, source_sha)
            if updated[key].get("status") == "approved":
                bindings.add((league, key))
        if updated != existing:
            effective[league] = updated
    effective, projected = new_senior_aliases(effective, decisions=decisions)
    return effective, bindings | projected


def _validate_approval(key, entry):
    if (
        entry.get("approved_by") != "qw5563680"
        or entry.get("binding_scope", {}).get("category") != CATEGORY
        or not entry.get("evidence")
    ):
        raise ValueError("国家队沿用须有所有者批准的成年男子国家队范围及证据")
    expected = identities()["teams"].get(key)
    if expected is None or expected["canonical"] != entry.get("canonical"):
        raise ValueError("国家队沿用编号或规范身份与欧国联核验表不同")


def conflicting_national_ids(session, bindings):
    """Find contrary appearances by APIF number, including indexed original observations."""
    if not bindings:
        return {}
    keys = {key for _league, key in bindings}
    senior = classified_senior_competitions()
    owners = {team.id: {team.name, *(team.aliases or ())} for team in session.scalars(select(Team))}
    conflicts = defaultdict(set)
    for league, home, away in session.execute(
        select(Match.league, Match.home_team_id, Match.away_team_id).where(
            Match.source == "apif", Match.league.not_in(set(senior.values()))
        )
    ):
        prefix = f"apif:{league}:team:"
        ids = {
            label.removeprefix(binding)
            for label in (owners[home] | owners[away])
            for binding in (prefix, "apif:team:", RENAMED_NATIONAL_PREFIX)
            if label.startswith(binding)
        }
        for key in ids & keys:
            conflicts[key].add(league)
    numeric = {int(key) for key in keys if key.isascii() and key.isdecimal()}
    for league, home, away in session.execute(
        select(
            ApifFixtureIndex.league,
            ApifFixtureIndex.home_provider_id,
            ApifFixtureIndex.away_provider_id,
        ).where(
            ApifFixtureIndex.provider_league_id.not_in(senior),
            or_(
                ApifFixtureIndex.home_provider_id.in_(numeric),
                ApifFixtureIndex.away_provider_id.in_(numeric),
            ),
        )
    ):
        for key in {str(home), str(away)} & keys:
            conflicts[key].add(league)
    return conflicts


def validate_national_binding(teams, key, entry, conflicts, *, session=None, allow_rename=False):
    new = senior_approval(entry)
    if new:
        approved, _ = senior_approval_records()
        if approved.get(key) != entry:
            raise ValueError("缺少同编号、同规范队名及同适用范围的所有者批准")
    else:
        _validate_approval(key, entry)
    if leagues := conflicts.get(key):
        raise ValueError(f"同一来源编号在非成年男子国家队赛事出现：{'、'.join(sorted(leagues))}")
    if new:
        if normalize_team(entry["canonical"]) != entry["canonical"]:
            raise ValueError("获批规范队名须符合竞彩精确队名口径")
        target = teams.one(entry["canonical"])
        renaming = target is None and allow_rename
        if renaming:
            target = teams.one(f"apif:team:{key}")
        elif target is not None and target.name != entry["canonical"]:
            raise ValueError("获批规范队名已有别名归属，须核对现存球队")
        if target is None:
            raise ValueError("库内没有获批规范队名的唯一既有行")
        if any(
            label.startswith(RENAMED_NATIONAL_PREFIX) and label != f"{RENAMED_NATIONAL_PREFIX}{key}"
            for label in target.aliases
        ):
            raise ValueError("获批规范球队已由另一个国家队接口编号定名")
        allowed = jc_national_competitions() | frozenset(classified_senior_competitions().values())
        incompatible = Match.league.not_in(allowed)
        if renaming:
            incompatible = or_(incompatible, Match.source != "apif")
        if session.scalar(
            select(Match.match_id)
            .where(
                incompatible,
                or_(Match.home_team_id == target.id, Match.away_team_id == target.id),
            )
            .limit(1)
        ):
            raise ValueError("获批目标球队在库内也用于非成年男子国家队赛事")
        return
    target = teams.one(f"apif:{LEAGUE}:team:{key}")
    if target is None or target.name != entry["canonical"]:
        raise ValueError("库内缺少与核验表一致的欧国联球队编号绑定")
