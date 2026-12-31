"""Read-only APIF split inventory and scoped proposals for owner review."""

import argparse
import hashlib
import json
import logging
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from zucai.identity_clubs import _decision
from zucai.identity_cups import ELIMINATED, UNKNOWN_ROUND
from zucai.identity_inventory import inventory
from zucai.identity_inventory import split_counts as split_counts
from zucai.identity_rehearsal import active_copy, match_ids, rehearse
from zucai.sources.apif_aliases import validate_approvals
from zucai.sources.apif_command import ALIASES
from zucai.sources.apif_stats import instant

_TECHNICAL = ("match_stats", "match_half_stats", "match_events", "match_lineups")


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
    "automatic": "程序自己认",
    "collision": "撞车，要人看",
    "round_unknown": UNKNOWN_ROUND,
    "eliminated": ELIMINATED,
    "late_cup": "认过以后出现杯赛疑点",
    "late_clash": "认过以后出现撞车",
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
        scored=sum(m.get("scored", False) for m in games.values()),
        technical=sum(m.get("scored", False) and m["technical"] for m in games.values()),
    )


def propose(database, cutoff, *, aliases_path=ALIASES, categories_path=None, archive=None):
    """Read a consistent snapshot and only rehearse on a rollback-only scratch copy."""
    raw = Path(aliases_path).read_bytes()
    aliases = json.loads(raw)
    validate_approvals(aliases, require_metadata=True)
    sha = hashlib.sha256(raw).hexdigest()
    report = {section: [] for section in SECTIONS}
    candidates = []
    entries = {}
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        snapshot = inventory(db, aliases, categories_path=categories_path)
        clubs = snapshot.clubs
        groups = _games(db, snapshot.split, cutoff)
        for (pid, league), games in sorted(groups.items()):
            team = snapshot.temporary[pid]
            owners = snapshot.owners[pid]
            omitted = [m for m in games if m["match_id"] in snapshot.excluded]
            kept = [m for m in games if m["match_id"] not in snapshot.excluded]
            decision = clubs.decisions.get((league, pid))
            row = _details(
                decision
                or dict(
                    provider="apif",
                    provider_team_id=pid,
                    provisional_team_row_id=team,
                    league=league,
                ),
                kept or games,
            )
            row["excluded_match_ids"] = [m["match_id"] for m in omitted]
            if decision is None:
                reason = _decision(row, owners, aliases, clubs.categories, clubs.exceptions, "apif")
                row.update(
                    section="rejected" if reason else "previous", reason=reason or "本赛事批准条目"
                )
            if omitted:
                report["excluded"].append(
                    _details(dict(row, section="excluded", reason="批准排除"), omitted)
                )
            if not kept:
                report["rejected"].append(dict(row, section="rejected", reason="批准排除"))
            elif row["section"] in {"automatic", "round_unknown"}:
                candidates.append(row)
                entries.setdefault(league, {})[pid] = _entry(row, sha)
            else:
                report[row["section"]].append(row)

        trial = rehearse(db, aliases, entries, candidates, report["previous"], report["rejected"])
        for row in candidates:
            report[row["section"]].append(row)
        # Only unresolved rounds can go through the former manual proposal path.
        # Never export automatic bindings, clashes or an elimination as proposals.
        report["proposed"] = report["round_unknown"]
        entries = {}
        for row in report["proposed"]:
            entries.setdefault(row["league"], {})[row["provider_team_id"]] = _entry(row, sha)
        for row in clubs.monitored():
            report[row["section"]].append(
                dict(row, count=len(row["matches"]), excluded_match_ids=[])
            )
    totals = {k: _total(report[k]) for k in SECTIONS}
    # Whole-row exclusions are also explained in the rejected section. Count once.
    totals["all"] = _total(
        [
            r
            for k in SECTIONS
            for r in report[k]
            if not r.get("applied") and (k != "rejected" or r["reason"] != "批准排除")
        ]
    )
    totals["proposed"] = _total(report["proposed"])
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
        **snapshot.counts(),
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
        "全表只计仍分开记账的比赛。已并的另列，整行排除只计一次。轮次不知道的杯赛须另行批准。",
        f"程序自己认、尚未并队 {report['automatic_pending']} 组。"
        "以下按原因清点，演练没通过的组在不提案段列出具体原因。",
        *(
            f"- {reason} {counts['groups']} 组，{counts['identities']} 个编号。"
            for reason, counts in sorted(report["review"].items())
        ),
        "",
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
        by_team = defaultdict(list)
        for row in report[section]:
            by_team[row["provider_team_id"]].append(row)
        for pid, rows in by_team.items():
            name = rows[0].get("display_name", rows[0].get("canonical", "多个候选"))
            columns = zip(*(_owner_cells(row) for row in rows), strict=True)
            lines.append(
                f"| {pid} | {name} | " + " | ".join("<br>".join(c) for c in columns) + " |"
            )
    return "\n".join(lines) + "\n"


def _owner_cells(row):
    example = row["matches"][0]["match_id"]
    detail = row["reason"]
    if row.get("evidence_matches"):
        example = "、".join(row["evidence_matches"])
    if row.get("section") == "round_unknown" and detail != UNKNOWN_ROUND:
        detail = f"{UNKNOWN_ROUND}，演练未通过，{detail}"
    if row.get("clash"):
        example = "、".join(row["closest_matches"])
        detail += f"，相差 {row['closest_hours']:.4f} 小时"
    if omitted := row["excluded_match_ids"]:
        detail += "，排除 " + "、".join(omitted)
    return row["league"], str(row["count"]), example, detail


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
