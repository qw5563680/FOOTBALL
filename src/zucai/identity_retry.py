"""Retry blocked APIF matches from verified seasons in the post-digest tail."""

import argparse
import csv
import hashlib
import io
import json
import os
import shutil
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.cloud_feeds import archive_info, daily_collection, export_feeds
from zucai.identity_retry_plan import (
    AUDITS,
    PAGES,
    TARGETS,
    Neighborhood,
    audit,
    connect,
    describe,
    plan,
    preview,
    rows,
    targets,
)
from zucai.season_refresh import BEIJING, _safe_path, _write_summary
from zucai.sources.apif_audit import _key
from zucai.sources.apif_command import fetch_apif
from zucai.sources.base import _atomic_write
from zucai.stats_batch import _adopt, _adopt_files
from zucai.stats_tail import STOP_LABELS

OUTCOMES = ("有比分", "关联上", "在库里，没比分", "挡下", "页里没有", "没有原件", "原件对不上")
PAGE_FIELDS = (
    "scope",
    "raw_path",
    "raw_sha256",
    "original_utc",
    "global_sha256",
    "local_sha256",
    "run_id",
    "day",
    "outcome",
    "attempts",
    "targets",
    "parsed_matches",
    *OUTCOMES,
    "seconds",
    "reason",
)
TARGET_FIELDS = (
    "provider_match_id",
    "league",
    "scope",
    "kickoff_utc",
    "raw_sha256",
    "global_sha256",
    "run_id",
    "outcome",
    "match_id",
    "reason",
)


def _save(root, path, fields, entries):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fields)
    writer.writeheader()
    writer.writerows(entries[k] for k in sorted(entries))
    dest = _safe_path(root, path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    payload = buf.getvalue().encode()
    if not dest.exists() or dest.read_bytes() != payload:
        _atomic_write(dest, payload)


def _snapshot(database):
    with connect(database) as db:
        return {
            key: tuple(row)
            for key, *row in db.execute("""
            SELECT match_id, league, kickoff_utc, status, counterpart_id, result_checked_utc,
                   home_goals, away_goals, ht_home_goals, ht_away_goals
            FROM matches LEFT JOIN results USING(match_id)
            WHERE source IN ('apif','jc','fd','fdorg')
        """)
        }


def _non_targets(before, after, targeted):
    counts = defaultdict(Counter)
    for key, row in after.items():
        old = before.get(key)
        if old == row or key in targeted or row[3] in targeted:
            continue
        league, kickoff, status, other, checked, *score = row
        change = counts[league]
        if old is None:
            change["新进库"] += 1
        if score[0] is not None and (old is None or old[5] is None):
            change["新有比分"] += 1
        elif old and old[5:] != row[5:]:
            change["更正"] += 1
        if old and old[1] != kickoff:
            change["改开球"] += 1
        if status == "cancelled" and (not old or old[2] != status):
            change["取消"] += 1
        if other and (not old or old[3] != other):
            change["记下对应场"] += 1
        if old and old[:4] == row[:4] and old[5:] == row[5:] and old[4] != checked:
            change["只改核对时间"] += 1
    return counts


def _audit_keys(root):
    return {name: {_key(r) for r in audit(root, name)} for name in AUDITS}


def _additions(before, after):
    result = {}
    for name, keys in before.items():
        known = {fid for fid, _, _ in keys}
        causes = {(fid, reason) for fid, _, reason in keys}
        counts = Counter(dict.fromkeys(("新场", "新原因", "同原因不同页"), 0))
        for fid, _, reason in after[name] - keys:
            counts[
                "新场"
                if fid not in known
                else "新原因"
                if (fid, reason) not in causes
                else "同原因不同页"
            ] += 1
        result[name] = counts
    return result


def _retry(database, page, members):
    from zucai.identity_clubs import UNAPPROVED

    root = database.parent
    path = _safe_path(root, page["raw_path"])
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != page["raw_sha256"]:
        raise ValueError("核验后原件已变")
    present = {str(g["fixture"].get("id")) for g in json.loads(raw)["response"]}
    league, season = map(int, page["scope"].split("/"))
    with TemporaryDirectory() as temp:
        result = fetch_apif(
            league_id=league,
            seasons=[season],
            assume=timedelta(hours=3),
            db=database,
            raw_file=path,
            binding_replays={
                f"apif:{row['provider_match_id']}"
                for row in audit(root, "rejected_rows")
                if row["raw_sha256"] == page["raw_sha256"]
                and row["reason"].startswith(UNAPPROVED + "：")
            },
            raw_root=temp,
            audit_dir=root / "state/audit",
            quota_path=root / "state/api_football_quota.json",
        )
    if result["requests"] or result.get("status_requests"):
        raise ValueError("本地重放出现接口请求")
    file = result["files"][0]
    blocked = {
        str(row.get("provider_match_id")): row["reason"]
        for group in ("rejected", "suspected", "held")
        for row in file[group]
    }
    links = {str(r["provider_match_id"]): r["match_id"] for r in file["links"]}
    outcomes = {}
    with connect(database) as db:
        for fid in members:
            key = f"apif:{fid}"
            match = db.execute(
                "SELECT home_goals FROM matches LEFT JOIN results USING(match_id) WHERE match_id=?",
                (key,),
            ).fetchone()
            if fid not in present:
                outcome, linked = "页里没有", ""
            elif match and match[0] is not None:
                outcome, linked = "有比分", key
            elif fid in links:
                outcome, linked = "关联上", links[fid]
            elif fid in blocked:
                outcome, linked = "挡下", key if match else ""
            elif match:
                outcome, linked = "在库里，没比分", key
            else:
                outcome, linked = "挡下", ""
            reason = blocked.get(fid, "未入库，原件无可用观察") if outcome == "挡下" else ""
            outcomes[fid] = dict(outcome=outcome, match_id=linked, reason=reason)
    return outcomes, present


def _stop(started, now, budget):
    if now - started >= timedelta(minutes=20):
        return "本班重试已用 20 分钟"
    code = budget.before_batch(now, 1000)
    return STOP_LABELS.get(code, code)


def _post_versions(database, completed, progress, origins, groups):
    # A full-page import can add blocked rows too. Include them and all cross-page
    # changes in the saved dependency set, without inventing extra initial targets.
    remaining = targets(database, database.parent)
    index = Neighborhood(database)
    for scope, page in completed.items():
        members = {
            fid: groups[scope].get(fid, t)
            for fid, t in remaining.items()
            if origins.get(fid) == scope
        }
        if members and progress[scope]["outcome"] == "做完":
            describe(database.parent, page, members, None)
        progress[scope]["local_sha256"] = index.version(members)


def collect_retry(database, run_id, budget, *, now, staged=None):
    """Operate on a disposable offline copy, or create one only for actual work."""
    root = database.parent
    started = now()
    report, groups, progress = plan(database, root, started.astimezone(BEIJING).date())
    details = {r["provider_match_id"]: r for r in rows(root, TARGETS)}
    report.update(
        attempted=0,
        finished=0,
        failed=0,
        remaining=report["pending"],
        requests=0,
        counts=Counter(dict.fromkeys(OUTCOMES, 0)),
        non_targets={},
        audit_added={},
        errors=[],
        stop="",
    )
    version = report["global_sha256"]
    origins = {fid: scope for scope, group in groups.items() for fid in group}

    def record(fid, scope, sha, **outcome):
        item = groups[scope][fid]
        details[fid] = dict(
            provider_match_id=fid,
            scope=scope,
            league=item["league"],
            kickoff_utc=item["kickoff_utc"],
            raw_sha256=sha,
            global_sha256=version,
            run_id=run_id,
            **outcome,
        )
        report["counts"][outcome["outcome"]] += 1

    unavailable_changed = False
    for fid, missing in report["unavailable"].items():
        previous = details.get(fid, {})
        if (previous.get("outcome"), previous.get("scope"), previous.get("global_sha256")) == (
            missing["outcome"],
            missing["scope"],
            version,
        ):
            report["counts"][missing["outcome"]] += 1
            continue
        record(
            fid,
            missing["scope"],
            "",
            outcome=missing["outcome"],
            match_id="",
            reason=missing["outcome"],
        )
        unavailable_changed = True
    completed = {}
    for page in report["pages"]:
        if page["skip"]:
            continue
        if stop := _stop(started, now(), budget):
            report["stop"] = stop
            break
        if not report["attempted"]:
            if staged is not None:
                shutil.copytree(root, staged.parent)
                database, root = staged, staged.parent
            before, audits = _snapshot(database), _audit_keys(root)
            if stop := _stop(started, now(), budget):
                report["stop"] = stop
                break
        at = now()
        scope = page["scope"]
        row = {k: page[k] for k in PAGE_FIELDS if k in page}
        row.update(
            run_id=run_id,
            day=at.astimezone(BEIJING).date().isoformat(),
            global_sha256=version,
            attempts=page["attempts"] + 1,
            reason="",
            **dict.fromkeys(OUTCOMES, 0),
        )
        report["attempted"] += 1
        report["remaining"] -= 1
        try:
            outcomes, present = _retry(database, page, groups[scope])
        except Exception as exc:
            report["failed"] += 1
            row.update(outcome="失败", reason=f"{type(exc).__name__} {exc}")
            report["errors"].append(f"{scope} {row['reason']}")
        else:
            for fid in present:
                origins.setdefault(fid, scope)
            for fid, outcome in outcomes.items():
                record(fid, scope, page["raw_sha256"], **outcome)
                row[outcome["outcome"]] += 1
            report["finished"] += 1
            row["outcome"] = "做完"
        row["seconds"] = round((now() - at).total_seconds(), 3)
        progress[scope] = row
        completed[scope] = page

    if completed:
        _post_versions(database, completed, progress, origins, groups)
        report["non_targets"] = _non_targets(
            before, _snapshot(database), {f"apif:{f}" for g in groups.values() for f in g}
        )
        report["audit_added"] = _additions(audits, _audit_keys(root))
        _save(root, PAGES, PAGE_FIELDS, progress)
    if completed or unavailable_changed:
        _save(root, TARGETS, TARGET_FIELDS, details)
    if not report["stop"]:
        report["stop"] = "本班已做完" if completed else "身份没变，跳过"
        if not completed and any(p["skip"] == "北京当天已试" for p in report["pages"]):
            report["stop"] = "北京当天已试"
        elif not completed and any(p["skip"] == "失败已满三次" for p in report["pages"]):
            report["stop"] = "失败已满三次"
    report["seconds"] = round((now() - started).total_seconds(), 3)
    return report


def _summary(report):
    lines = [
        "### 认队重试（接口请求 0 次）",
        f"全局摘要{'已变' if report['global_changed'] else '未变'}，"
        f"相关身份变化 {report['local_changed']} 页。",
        f"本班尝试 {report['attempted']} 页，做完 {report['finished']}，"
        f"失败 {report['failed']}，剩余 {report['remaining']}。"
        f"用时 {report['seconds']} 秒。{report['stop']}。",
        f"原件共 {report['originals']} 份，核对失败 {len(report['invalid'])} 份。",
    ]
    lines.extend(f"原件对不上 {r['raw_path']} {r['reason']}" for r in report["invalid"])
    lines.extend(report["errors"])
    for name, counts in [
        ("目标", report["counts"]),
        *report["non_targets"].items(),
        *report["audit_added"].items(),
    ]:
        prefix = "非目标 " if name in report["non_targets"] else ""
        lines.append(prefix + name + "　" + "，".join(f"{k} {v}" for k, v in counts.items()))
    return "\n\n".join(lines)


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def retry_before_stats(database, archive, run_id, budget, publish, *, now):
    from zucai.cloud_stats import require_actions

    detail = ""
    try:
        require_actions("tail")
        if os.environ.get("GITHUB_REF") != "refs/heads/main":
            return
        with TemporaryDirectory(dir=database.parent.parent) as temp:
            root = Path(temp)
            staged = root / "data" / database.name
            report = collect_retry(database, run_id, budget, now=now, staged=staged)
            detail = _summary(report)
            if not report["attempted"]:
                if (staged.parent / TARGETS).is_file():
                    _save(
                        database.parent,
                        TARGETS,
                        TARGET_FIELDS,
                        {r["provider_match_id"]: r for r in rows(staged.parent, TARGETS)},
                    )
                return
            changed = any(report["audit_added"][name].total() for name in AUDITS)
            if not changed and _sha(staged) == _sha(database):
                updates = {
                    database.parent / path: staged.parent / path for path in (PAGES, TARGETS)
                }
                # Keep auxiliary audit additions too, for the normal stats checkpoint.
                for path in (staged.parent / "state/audit").glob("apif_*.csv"):
                    dest = database.parent / "state/audit" / path.name
                    if not dest.exists() or _sha(path) != _sha(dest):
                        updates[dest] = path
                _adopt_files(updates, root / "backups")
                detail += "\n\n仅进度或辅助审计变化，随技术数据保存。"
                return
            original = archive_info(archive)
            collection = original.get("collection", {})
            feed = root / "feed"
            meta = export_feeds(
                staged,
                feed,
                date.fromisoformat(original["through_beijing"]),
                run_id,
                collection=collection,
                status_collection=daily_collection(collection),
            )
            _adopt(database, staged, archive, feed, meta, original, root / "backups")
        publish(archive)
        detail += "\n\n认队重试检查点已发布。"
    except Exception as exc:
        detail += f"\n\n认队重试检查点未确认（{type(exc).__name__} {exc}），继续技术补采。"
    finally:
        _write_summary(detail)


def main():
    parser = argparse.ArgumentParser(description="只读预演认队重试")
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(preview(args.database, args.root), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
