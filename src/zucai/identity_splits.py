"""Read-only APIF split inventory and scoped proposals for owner review."""

import argparse
import hashlib
import json
import logging
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from zucai.identity_binding import _category_veto
from zucai.identity_categories import apply_team_exceptions, load_categories
from zucai.league_registry import load_registry
from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.apif_command import ALIASES
from zucai.sources.apif_stats import instant
from zucai.sources.fd_ingest import _canonical, normalize_team

_TEMP = re.compile(r"apif:team:([1-9][0-9]*)")
_BINDING = re.compile(r"apif:(.+):team:([1-9][0-9]*)")
_TECHNICAL = ("match_stats", "match_half_stats", "match_events", "match_lineups")


def _owners(db):
    temporary, owners = {}, defaultdict(dict)
    for team, name, raw in db.execute("SELECT id,name,aliases FROM teams ORDER BY id"):
        if match := _TEMP.fullmatch(name):
            temporary[match[1]] = team
        elif not name.startswith(("apif:", "fdorg:", "fd:", "jc:")):
            labels = json.loads(raw)
            for label in labels:
                if binding := _BINDING.fullmatch(label):
                    owners[binding[2]].setdefault(team, (name, labels, set()))[2].add(binding[1])
    return temporary, owners


def split_counts(database):
    """Cheap coverage counters, unlike the proposal no scans of technical tables."""
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        temporary, owners = _owners(db)
        ids = {temporary[key] for key in temporary.keys() & owners.keys()}
        games = sum(
            home in ids or away in ids
            for home, away in db.execute("SELECT home_team_id,away_team_id FROM matches")
        )
    return dict(identities=len(ids), matches=games)


def _category_map(registry, path):
    categories = load_categories(registry, path)
    approved = {}
    for code, item in categories.items():
        if item["status"] == "approved":
            approved.setdefault(item["league"], []).append((code, item))
    return {league: rows[0] for league, rows in approved.items() if len(rows) == 1}


def _exceptions(registry, categories, aliases):
    # Only use a reviewed exception when both the competition and APIF team agree.
    observations = [
        dict(competition_id=categories[league][0], home=key, away="")
        for league, entries in aliases.items()
        for key in sorted(entries)
        if league in categories
    ]
    apply_team_exceptions(observations, {}, registry)
    return {
        (row["competition_id"], row["home"]): row["home_category_exception"]
        for row in observations
        if "home_category_exception" in row
    }


def _decision(row, owners, aliases, categories, exceptions):
    league, key = row["league"], row["provider_team_id"]
    if len(owners) != 1:
        return "同一接口编号绑定多支正式球队"
    team, (name, labels, origins) = next(iter(owners.items()))
    row.update(
        canonical=name,
        canonical_team_row_id=team,
        bindings=[f"apif:{origin}:team:{key}" for origin in sorted(origins)],
    )
    if league not in categories:
        return "目标赛事未唯一登记获批类别"
    code, target = categories[league]
    row.update(
        competition_id=code, target_category=target["category"], category_proof=target["provenance"]
    )
    prefix = f"apif:{league}:team:"
    if any(label.startswith(prefix) and label != prefix + key for label in labels):
        return "正式球队在目标赛事已绑定另一接口编号"
    names = {normalize_team(label) for label in [name, *labels]}
    target_entry = aliases.get(league, {}).get(key, {})
    if "binding_scope" in target_entry and not all(
        binding_scope_allows(target_entry, league, kickoff_utc=match["kickoff_utc"])
        for match in row["matches"]
    ):
        return "目标赛事现有条目范围不允许"
    for other in aliases.get(league, {}):
        if other != key and _canonical(aliases, league, other) in names:
            return "目标赛事正式对照已有另一接口编号"
    usable = []
    for origin in sorted(aliases):
        canonical = _canonical(aliases, origin, key)
        if not canonical:
            continue
        if canonical not in names:
            return "同一接口编号的正式对照指向别的球队"
        if origin not in categories:
            continue
        entry = aliases[origin][key]
        origin_code, category = categories[origin]
        exception = exceptions.get((origin_code, key), {})
        kind = exception.get("category", category["category"])
        if entry.get("binding_scope", {}).get("category", kind) != kind:
            return "来源对照与已批准球队类别冲突"
        if kind != target["category"]:
            return "球队与目标赛事类别不同"
        for label in (name, entry.get("name") or ""):
            marked = re.sub(r"(?<=[一-龥])(?=U[- ]?\d{2}|B队)", " ", label)
            marked = re.sub(r"(?<=B)(?=队)", " ", marked)
            if label not in exception.get("allowed_labels", []) and (
                _category_veto(marked, kind) or ("青年" in label and "/senior/" in kind)
            ):
                return "队名标记与获批类别冲突"
        if all(
            binding_scope_allows(entry, league, kickoff_utc=m["kickoff_utc"])
            for m in row["matches"]
        ):
            usable.append(
                dict(
                    league=origin,
                    pointer=f"/{origin}/{key}",
                    status=entry["status"],
                    scope=entry.get("binding_scope"),
                    team_category=kind,
                    category_proof=exception.get("provenance", category["provenance"]),
                )
            )
    if not usable:
        if any(_canonical(aliases, o, key) for o in aliases if o in categories):
            return "来源条目范围不允许"
        return "查不到同编号的生效来源对照及获批类别"
    row["sources"] = usable
    if any(m["source"] != "apif" for m in row["matches"]):
        return "临时行有非接口比赛"
    return None


def propose(database, cutoff, *, aliases_path=ALIASES, categories_path=None):
    """Generate two disjoint lists; one row per provider ID and competition."""
    registry = load_registry()
    categories = _category_map(registry, categories_path)
    raw = Path(aliases_path).read_bytes()
    aliases = json.loads(raw)
    validate_approvals(aliases, require_metadata=True)
    sha = hashlib.sha256(raw).hexdigest()
    groups = defaultdict(list)
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        temporary, owners = _owners(db)
        split = {temporary[k]: k for k in temporary.keys() & owners.keys()}
        exceptions = _exceptions(registry, categories, aliases)
        technical = set()
        match_stats = set()
        for table in _TECHNICAL:
            technical.update(m for (m,) in db.execute(f"SELECT DISTINCT match_id FROM {table}"))
            if table == "match_stats":
                match_stats = technical.copy()
        for mid, source, league, home, away, kickoff, score in db.execute("""
            SELECT m.match_id,m.source,m.league,m.home_team_id,m.away_team_id,m.kickoff_utc,
                   r.match_id
            FROM matches m LEFT JOIN results r USING(match_id) ORDER BY m.kickoff_utc,m.match_id
        """):
            for team in (home, away):
                if team not in split:
                    continue
                groups[split[team], league].append(
                    dict(
                        match_id=mid,
                        source=source,
                        kickoff_utc=kickoff,
                        home_team_id=home,
                        away_team_id=away,
                        scored=bool(score and instant(kickoff) < cutoff),
                        technical=mid in match_stats,
                        any_detail=mid in technical,
                    )
                )
    proposed, rejected, entries = [], [], {}
    for (key, league), matches in sorted(groups.items()):
        row = dict(
            provider_team_id=key,
            provisional_team_row_id=temporary[key],
            league=league,
            matches=matches,
            count=len(matches),
            first=matches[0]["kickoff_utc"],
            last=matches[-1]["kickoff_utc"],
            technical=sum(m["technical"] for m in matches),
            any_detail=sum(m["any_detail"] for m in matches),
            scored=sum(m["scored"] for m in matches),
        )
        reason = _decision(row, owners[key], aliases, categories, exceptions)
        if reason:
            rejected.append(dict(row, reason=reason))
            continue
        proposed.append(row)
        # A proposal may narrow an existing validity window, never extend it.
        scope = dict(leagues=[league], category=row["target_category"])
        first = (
            aliases.get(league, {}).get(key, {}).get("binding_scope")
            or row["sources"][0].get("scope")
            or {}
        )
        if "start_utc" in first:
            scope.update(start_utc=first["start_utc"], end_utc=first["end_utc"])
        entries.setdefault(league, {})[key] = dict(
            status="proposed",
            canonical=row["canonical"],
            binding_scope=scope,
            approved_by=None,
            approved_utc=None,
            approval_pr=None,
            evidence=[
                dict(
                    kind="same_provider_id",
                    formal_aliases_sha256=sha,
                    source_leagues=[s["league"] for s in row["sources"]],
                    sources=row["sources"],
                    bindings=row["bindings"],
                    target_category=row["category_proof"],
                    provisional_team_row_id=row["provisional_team_row_id"],
                    canonical_team_row_id=row["canonical_team_row_id"],
                    match_ids=[m["match_id"] for m in matches],
                )
            ],
        )
    return dict(
        as_of_utc=cutoff.isoformat(),
        aliases_sha256=sha,
        temporary=len(temporary),
        split=len(split),
        proposed=proposed,
        rejected=rejected,
        entries=entries,
    )


def owner_report(report):
    teams = defaultdict(list)
    for row in report["proposed"] + report["rejected"]:
        teams[row["provider_team_id"]].append(row)
    lines = [
        "# 接口球队分开记账清单",
        "",
        f"共 {len(teams)} 支。每项列明比赛数和一场例子，批准前只作核对。",
        "",
        "| 接口编号 | 球队 | 赛事、场数、例子和结论 |",
        "| --- | --- | --- |",
    ]
    for key, rows in sorted(teams.items()):
        detail = "；".join(
            f"{r['league']} {r['count']} 场（{r['matches'][0]['match_id']}），"
            f"{r.get('reason', '待批准')}"
            for r in rows
        )
        lines.append(f"| {key} | {rows[0].get('canonical', '多支球队')} | {detail} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="只读核对同一 APIF 编号下的临时身份和正式球队")
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--as-of", type=instant, required=True)
    parser.add_argument("--aliases", type=Path, default=ALIASES)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    report = propose(args.database, args.as_of, aliases_path=args.aliases)
    args.out.mkdir(parents=True, exist_ok=False)
    entries = report.pop("entries")
    for name, value in (("proposals.json", report), ("approvals.proposed.json", entries)):
        (args.out / name).write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    (args.out / "owners.md").write_text(owner_report(report), encoding="utf-8")
    logging.info("接口球队临时身份 %d，另有正式身份 %d", report["temporary"], report["split"])


if __name__ == "__main__":
    main()
