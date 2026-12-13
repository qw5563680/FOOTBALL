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
from zucai.identity_inventory import inventory
from zucai.identity_inventory import split_counts as split_counts
from zucai.identity_rehearsal import active_copy, collisions, key, match_ids, rehearse
from zucai.league_registry import load_registry
from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.apif_command import ALIASES
from zucai.sources.apif_identity_guard import legacy_origin_leagues, load_geography
from zucai.sources.apif_stats import instant
from zucai.sources.fd_ingest import _canonical, normalize_team

_TECHNICAL = ("match_stats", "match_half_stats", "match_events", "match_lineups")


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
    row["display_name"] = next(
        (label for label in [name, *labels] if ":" not in label and re.search("[一-龥]", label)),
        name,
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
    names = {normalize_team(label).casefold() for label in [name, *labels]}
    target_entry = aliases.get(league, {}).get(key, {})
    # An unspecific legacy placeholder can receive a new proposal. Do not replace
    # a pending decision that already names a club or carries an explicit scope.
    if target_entry.get("status") == "proposed" and (
        "binding_scope" in target_entry or target_entry.get("canonical")
    ):
        return "目标赛事对照待批准"
    if "binding_scope" in target_entry and not all(
        binding_scope_allows(target_entry, league, kickoff_utc=match["kickoff_utc"])
        for match in row["matches"]
    ):
        return "目标赛事现有条目范围不允许"
    for other in aliases.get(league, {}):
        mapped = _canonical(aliases, league, other)
        if other != key and mapped and mapped.casefold() in names:
            return "目标赛事正式对照已有另一接口编号"
    usable = []
    for origin in sorted(aliases):
        canonical = _canonical(aliases, origin, key)
        if not canonical:
            continue
        if canonical.casefold() not in names:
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
            if kind.split("/")[0] != target["category"].split("/")[0]:
                return "国别不符，国家队与俱乐部类别不同"
            return "球队与目标赛事类别不同"
        for label in (name, entry.get("name") or ""):
            marked = re.sub(r"(?<=[一-龥])(?=U[- ]?\d{2}|B队)", " ", label)
            marked = re.sub(r"(?<=B)(?=队)", " ", marked)
            if label not in exception.get("allowed_labels", []) and (
                _category_veto(marked, kind) or ("青年" in label and "/senior/" in kind)
            ):
                return "队名标记与获批类别冲突"
        # The original scope limits application. Its identity proof is still evidence
        # for a *separate*, independently approved target. Preserve time limits.
        if all(
            binding_scope_allows(entry, origin, kickoff_utc=m["kickoff_utc"])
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
        return "查不到同编号的生效来源对照及获批类别"
    row["sources"] = usable
    if any(m["source"] != "apif" for m in row["matches"]):
        return "临时行有非接口比赛"
    return None


def _location(row, aliases, geography):
    league, pid = key(row)
    origins = set()
    for source in row["sources"]:
        origin = source["league"]
        if source["scope"]:
            origins.add(origin)
        else:
            origins.update(legacy_origin_leagues(aliases, origin, pid))
    row["origin_leagues"] = sorted(origins)
    reason = geography.legacy_reason("apif", league, origins)
    if reason is None:
        return None
    if reason in {"目标赛事未登记国家或足联", "洲际来源赛事无法确定俱乐部所属国家"}:
        return "需人工核，" + reason
    return "国别不符，" + reason


def _entry(row, sha):
    scope = dict(leagues=[row["league"]], category=row["target_category"])
    window = row["sources"][0]["scope"] or {}
    if "start_utc" in window:
        scope.update(start_utc=window["start_utc"], end_utc=window["end_utc"])
    return dict(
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
                match_ids=match_ids(row),
            )
        ],
    )


def _games(db, split, cutoff):
    groups = defaultdict(list)
    technical = set()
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
            if team in split:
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
    return groups


def _details(row, matches):
    return dict(
        row,
        matches=matches,
        count=len(matches),
        first=matches[0]["kickoff_utc"],
        last=matches[-1]["kickoff_utc"],
        technical=sum(m["technical"] for m in matches),
        any_detail=sum(m["any_detail"] for m in matches),
        scored=sum(m["scored"] for m in matches),
    )


SECTIONS = {
    "proposed": "提案",
    "previous": "以前批准过、这次一并应用",
    "manual": "需人工核",
    "rejected": "不提案",
    "excluded": "排除清单里留在临时身份名下的场",
}


def _total(rows):
    games = {m["match_id"]: m for row in rows for m in row["matches"]}
    return dict(
        teams=len({row["provider_team_id"] for row in rows}),
        matches=len(games),
        row_sum=sum(row["count"] for row in rows),
        scored=sum(m["scored"] for m in games.values()),
        technical=sum(m["scored"] and m["technical"] for m in games.values()),
    )


def propose(database, cutoff, *, aliases_path=ALIASES, categories_path=None, archive=None):
    """Read a consistent snapshot and only rehearse on a rollback-only scratch copy."""
    registry = load_registry()
    geography = load_geography(registry)
    categories = _category_map(registry, categories_path)
    raw = Path(aliases_path).read_bytes()
    aliases = json.loads(raw)
    validate_approvals(aliases, require_metadata=True)
    sha = hashlib.sha256(raw).hexdigest()
    exceptions = _exceptions(registry, categories, aliases)
    report = {section: [] for section in SECTIONS}
    candidates = []
    entries = {}
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        snapshot = inventory(db, aliases)
        groups = _games(db, snapshot.split, cutoff)
        for (pid, league), games in sorted(groups.items()):
            team = snapshot.temporary[pid]
            owners = snapshot.owners[pid]
            omitted = [m for m in games if m["match_id"] in snapshot.excluded]
            kept = [m for m in games if m["match_id"] not in snapshot.excluded]
            row = _details(
                dict(provider_team_id=pid, provisional_team_row_id=team, league=league),
                kept or games,
            )
            row["excluded_match_ids"] = [m["match_id"] for m in omitted]
            reason = _decision(row, owners, aliases, categories, exceptions)
            if omitted:
                report["excluded"].append(_details(dict(row, reason="批准排除"), omitted))
            if not kept:
                report["rejected"].append(dict(row, reason="批准排除"))
            elif reason:
                report["rejected"].append(dict(row, reason=reason))
            elif _canonical(aliases, league, pid):
                report["previous"].append(row)
            elif reason := _location(row, aliases, geography):
                section = "manual" if reason.startswith("需人工核") else "rejected"
                report[section].append(dict(row, reason=reason))
            else:
                candidates.append(row)

        duplicates = collisions(candidates)
        for row in candidates:
            if key(row) in duplicates:
                report["manual"].append(dict(row, reason="同一赛事两个编号指向同一支球队"))
                continue
            entries.setdefault(row["league"], {})[row["provider_team_id"]] = _entry(row, sha)
            report["proposed"].append(row)

        trial = rehearse(
            db, aliases, entries, report["proposed"], report["previous"], report["rejected"]
        )
    totals = {k: _total(report[k]) for k in SECTIONS}
    # Whole-row exclusions are also explained in the rejected section. Count once.
    totals["all"] = _total(
        [r for k in SECTIONS for r in report[k] if k != "rejected" or r["reason"] != "批准排除"]
    )
    if totals["all"]["teams"] != len(snapshot.split):
        raise ValueError("清单编号数与临时身份清点不一致")
    if archive is not None:
        from zucai.sources.apif_premerge_check import check_archive

        codes = sorted({row["competition_id"] for row in report["proposed"]}, key=int)
        report["premerge"] = (
            check_archive(archive, codes, active_copy(aliases, entries)) if codes else None
        )
    report.update(
        as_of_utc=cutoff.isoformat(),
        aliases_sha256=sha,
        temporary=len(snapshot.temporary),
        split=len(snapshot.split),
        approved_pending=len(snapshot.approved_pending),
        totals=totals,
        trial=trial,
        entries=entries,
    )
    return report


def _summary(total):
    return (
        f"{total['teams']} 个编号，去重 {total['matches']} 场，"
        f"按行加总 {total['row_sum']} 场，其中去重后有赛果 {total['scored']} 场。"
    )


def owner_report(report):
    lines = [
        "# 接口球队分开记账清单",
        "",
        "全表共 " + _summary(report["totals"]["all"]),
        "整行排除在不提案段解释，场数在排除段计入全表。所有提案均须先批准。",
        f"有批准仍有未排除存量的编号，演练前 {report['approved_pending']}，"
        f"演练后 {report['trial']['approved_pending_after']}。",
    ]
    for section, title in SECTIONS.items():
        lines.extend(
            [
                "",
                "## " + title,
                "",
                _summary(report["totals"][section]),
                "",
                "| 编号 | 球队 | 赛事 | 场数 | 比赛举例 | 结论 |",
                "| --- | --- | --- | ---: | --- | --- |",
            ]
        )
        for row in report[section]:
            name = row.get("display_name", row.get("canonical", "多个候选"))
            example = row["matches"][0]["match_id"]
            detail = row.get("reason", "待批准" if section == "proposed" else "已批准")
            if omitted := row["excluded_match_ids"]:
                detail += "，排除 " + "、".join(omitted)
            lines.append(
                f"| {row['provider_team_id']} | {name} | {row['league']} | {row['count']} "
                f"| {example} | {detail} |"
            )
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="只读核对同一 APIF 编号下的临时身份和正式球队")
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--as-of", type=instant, required=True)
    parser.add_argument("--aliases", type=Path, default=ALIASES)
    parser.add_argument("--archive", type=Path, help="附加 T119 原件核对线索，不能据此批准")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    report = propose(args.database, args.as_of, aliases_path=args.aliases, archive=args.archive)
    args.out.mkdir(parents=True, exist_ok=False)
    entries = report.pop("entries")

    def save(filename, value):
        (args.out / filename).write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    if "premerge" in report:
        save("premerge.json", report.pop("premerge"))
    save("proposals.json", report)
    (args.out / "owners.md").write_text(owner_report(report), encoding="utf-8")
    trial = report["trial"]
    for diff in trial["differences"]:
        logging.error("演练差异 %s", diff)
    if trial["differences"] or trial["approved_pending_after"]:
        parser.error("演练与清单不符或仍有未并完的批准行，未生成批准文件")
    save("approvals.proposed.json", entries)
    logging.info("接口球队临时身份 %d，另有正式身份 %d", report["temporary"], report["split"])


if __name__ == "__main__":
    main()
