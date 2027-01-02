"""Create or rename first-team rows in the full reconcile transaction. Never bind a source."""

import re
from datetime import UTC, datetime

from zucai.identity_binding import _category_veto, _utc
from zucai.identity_categories import load_categories
from zucai.identity_provider_only import REVIEW_URL
from zucai.league_registry import load_registry
from zucai.models import Team
from zucai.sources.apif_aliases import validate_approvals
from zucai.sources.apif_ingest import _Teams
from zucai.sources.football_data import read_json
from zucai.sources.teams import normalize_team


def _valid_former_names(names):
    if not isinstance(names, list):
        return False
    try:
        return all(isinstance(old, str) and normalize_team(old) == old for old in names)
    except ValueError:  # Normalization can leave an empty name.
        return False


def _approved(row, categories):
    if not isinstance(row, dict) or row.get("status") != "approved":
        raise ValueError("一线队建档须逐队批准")
    validate_approvals({"creation": {"1": row}}, require_metadata=True)
    name, key = row.get("canonical"), row.get("provider_team_id")
    code, category = row.get("competition_id"), row.get("category")
    if (
        row.get("action") != "create_first_team"
        or row.get("provider") != "apif"
        or row.get("approved_by") != "qw5563680"
        or _utc(row["approved_utc"]) > datetime.now(UTC)
        or not isinstance(row.get("review_url"), str)
        or not re.fullmatch(REVIEW_URL, row["review_url"])
        or not isinstance(key, str)
        or not re.fullmatch(r"[1-9][0-9]*", key)
        or not isinstance(code, str)
        or code not in categories
        or categories[code]["status"] != "approved"
        or category not in ("club/men/senior/first", "club/women/senior/first")
        or categories[code]["category"] != category
        or not isinstance(name, str)
        or not name
        or normalize_team(name) != name
        or ":" in name
        or _category_veto(name, category)
        or not _valid_former_names(row.get("former_names", []))
    ):
        raise ValueError("一线队建档批准、类别或规范名无效")
    return key, name, categories[code]["league"]


def create_first_teams(session, path, aliases):
    document = read_json(path)
    if (
        not isinstance(document, dict)
        or type(document.get("version")) is not int
        or document["version"] != 1
        or not isinstance(document.get("decisions"), list)
    ):
        raise ValueError("一线队建档清单格式无效")
    if not document["decisions"]:
        return 0, 0

    categories = load_categories(load_registry())
    lookup = _Teams(session, {})
    ids, names, pending, renamed = set(), set(), [], []
    for row in document["decisions"]:
        key, name, league = _approved(row, categories)
        former = row.get("former_names", [])
        labels = [label.casefold() for label in (name, *former)]
        if key in ids or names.intersection(labels) or len(set(labels)) < len(labels):
            raise ValueError("一线队建档编号或规范名重复")
        ids.add(key)
        names.update(labels)
        # A decision is for this stored provider ID only. Never recreate a retired row.
        temporary = f"apif:team:{key}"
        source = lookup.one(temporary)
        has_source = source is not None and source.name == temporary
        if not has_source and not former:
            continue
        bound = lookup.one(f"apif:{league}:team:{key}")
        rename = bound is not None and bound.name in former
        if not has_source and not rename:
            continue
        entry = aliases.get(league, {}).get(key, {})
        if (
            not isinstance(entry, dict)
            or entry.get("status") != "approved"
            or entry.get("binding_scope", {}).get("category", row["category"]) != row["category"]
            # The new name may already be an alias. Still require the exact approved name.
            or (rename and entry.get("canonical") != name)
        ):
            raise ValueError(f"一线队建档与已批准的赛事对照不符：{league}/{key}")
        canonical = entry.get("canonical")
        existing = lookup.one(name)
        if rename and (existing is None or existing is bound):
            # This very club got another name. Its row keeps the ID, and the old name as an alias.
            renamed.append((bound, name))
            continue
        if (
            bound is not None
            and bound is existing
            and isinstance(canonical, str)
            and lookup.one(canonical) is bound
        ):
            # Created earlier and renamed since. The approved name, the competition's own
            # name and the provider ID still meet in one row: there is nothing to create.
            continue
        if canonical != name:
            raise ValueError(f"一线队建档与已批准的赛事对照不符：{league}/{key}")
        if (existing and existing.name != name) or (bound and bound is not existing):
            raise ValueError(f"一线队建档规范名或来源编号已被占用：{name}")
        if existing is None:
            pending.append(Team(name=name, aliases=[]))
    for team, name in renamed:
        team.aliases = [*(alias for alias in team.aliases if alias != name), team.name]
        team.name = name
    session.add_all(pending)
    session.flush()
    return len(pending), len(renamed)
