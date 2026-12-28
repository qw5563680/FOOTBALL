"""Replay only reviewed match IDs from pinned full schedule captures."""

import hashlib
import json
import os
import shutil
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.db import get_engine, session_scope
from zucai.season_refresh import _safe_path, _write_summary
from zucai.sources import apif_command, fdorg_command
from zucai.sources.api_football import ApiFootball
from zucai.sources.apif_ingest import import_apif_games
from zucai.sources.apif_national_identity import scoped_national_aliases
from zucai.sources.apif_stats import instant
from zucai.sources.fdorg_ingest import import_fdorg_games
from zucai.sources.football_data import CONFIG_ROOT
from zucai.sources.football_data_org import FootballDataOrg
from zucai.stats_fixture_repair import fixture_originals


def _pending(db, page):
    ids = set()
    for expected in page["games"]:
        key = expected["match_id"]
        current = db.execute(
            "SELECT kickoff_utc,status,result_checked_utc FROM matches WHERE match_id=?", (key,)
        ).fetchone()
        if not current:
            continue  # Never recreate an absent or merged match from this list.
        kickoff, status, checked = current
        if checked and instant(checked) >= instant(page["captured_utc"]):
            continue
        if expected.get("kickoff_only"):
            done = instant(kickoff) == instant(expected["kickoff_utc"])
        elif expected["status"] in ("POSTPONED", "CANCELLED", "PST", "CANC", "ABD"):
            done = status == "cancelled"
        else:
            done = status == "finished"
        if (
            not done
            and not db.execute(
                "SELECT 1 FROM match_kickoff_moves WHERE match_id=? AND raw_sha256=?",
                (key, page["sha256"]),
            ).fetchone()
        ):
            ids.add(key)
    return ids


def _read(root, page, read, packages):
    path = page["location"]
    if path.startswith("release:"):
        asset = packages.get(path.split("#")[0])
        if not asset or (asset["size"], asset["sha256"]) != (page["zip_size"], page["zip_sha256"]):
            raise ValueError("附件描述不符")
        result = read(path)
        if not result:
            raise ValueError("原件包或成员校验失败")
        raw, meta = result
    elif path.startswith("state/catalogue/"):
        raw = _safe_path(root, path).read_bytes()
        meta = json.loads(_safe_path(root, path + ".meta.json").read_bytes())
    else:
        raise ValueError("未知原件位置")
    if (
        len(raw) != page["size"]
        or hashlib.sha256(raw).hexdigest() != page["sha256"]
        or not isinstance(meta, dict)
        or meta.get("status_code") != 200
        or meta.get("sha256") != page["sha256"]
        or meta.get("fetched_at_utc") != page["captured_utc"]
    ):
        raise ValueError("原件或采集凭据不符")
    return raw


def _replay_page(engine, raw, page, ids, imported):
    api = page["games"][0]["match_id"].startswith("apif:")
    parser = ApiFootball() if api else FootballDataOrg()
    with closing(parser.session):
        games = parser.parse(raw)
    for expected in page["games"]:
        selected = [
            g for g in games if f"{g.provider}:{g.provider_match_id}" == expected["match_id"]
        ]
        if len(selected) != 1:
            raise ValueError("原件没有唯一的目标比赛")
        game = selected[0]
        if (
            game.status != expected["status"]
            or game.kickoff_utc != instant(expected["kickoff_utc"])
            or any(
                list(score or ()) != (expected[key] or [])
                for key, score in (("full", game.full), ("half", game.half))
            )
        ):
            raise ValueError("原件中的状态、开球或比分与清单不符")
    if api:
        formal = apif_command.ALIASES.read_bytes()
        aliases, bindings = scoped_national_aliases(
            json.loads(formal), hashlib.sha256(formal).hexdigest()
        )
        kwargs = dict(aliases=aliases, national_bindings=bindings, retain_results=True)
    else:
        kwargs = dict(aliases=json.loads(fdorg_command.ALIASES.read_bytes()), actual_results=True)
    # Keep all rows for batch ambiguity checks. Only the write loop is restricted.
    with session_scope(engine) as session:
        return (import_apif_games if api else import_fdorg_games)(
            session,
            games,
            assume=None,
            seen=instant(page["captured_utc"]),
            imported_utc=imported,
            origin_location=page["location"],
            origin_sha256=page["sha256"],
            replay_match_ids=ids,
            **kwargs,
        )


def collect_replay(database, release, *, now, pages=None, staged=None, budget=None):
    """Operate on an offline copy. Avoid even copying the database when already complete."""
    root = database.parent
    if pages is None:
        pages = json.loads((CONFIG_ROOT / "reschedule_replay.json").read_bytes())
    with closing(sqlite3.connect(database)) as db:
        pending = [(page, _pending(db, page)) for page in pages]
    report = dict(changed=[], errors={}, requests=0)
    if not any(ids for _, ids in pending):
        return report
    if budget is not None and (stop := budget.before_batch(now(), 1000)):
        report["stop"] = stop
        return report
    manifest = root / "state/stats_rows_manifest.json"
    assets = json.loads(manifest.read_bytes()).get("raw_archives", []) if manifest.exists() else []
    packages = {f"release:{p['tag']}/{p['name']}": p for p in assets}
    engine = None
    try:
        with fixture_originals(assets, release, include_fdorg=True) as read:
            for page, ids in pending:
                if not ids:
                    continue
                try:
                    raw = _read(root, page, read, packages)
                    if engine is None:
                        if staged:
                            shutil.copytree(root, staged.parent)
                            database = staged
                        engine = get_engine(database)
                    result = _replay_page(engine, raw, page, ids, now())
                except (ValueError, OSError, TypeError, KeyError) as exc:
                    report["errors"].update(dict.fromkeys(sorted(ids), str(exc)))
                    continue
                failures = {
                    str(r["provider_match_id"]): r["reason"]
                    for kind in ("suspected", "rejected", "held")
                    for r in result.get(kind, ())
                }
                with closing(sqlite3.connect(database)) as db:
                    remaining = _pending(db, page)
                for key in sorted(ids):
                    reason = failures.get(key.split(":")[1])
                    if reason or key in remaining:
                        report["errors"][key] = reason or "未达到清单状态"
                    # A refusal also needs to be archived, exactly once.
                    if key not in remaining:
                        report["changed"].append(key)
    finally:
        if engine is not None:
            engine.dispose()
    return report


def replay_before_stats(database, archive, run_id, budget, publish, *, now, release):
    from zucai.cloud_feeds import archive_info, daily_collection, export_feeds
    from zucai.cloud_stats import require_actions
    from zucai.stats_batch import _adopt

    require_actions("tail")
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
        return
    detail = "改期原件补录"
    try:
        with TemporaryDirectory(dir=database.parent.parent) as temp:
            root = Path(temp)
            staged = root / "data" / database.name
            report = collect_replay(database, release, now=now, staged=staged, budget=budget)
            if "stop" in report:
                detail += f"按补采限制留待下一班（{report['stop']}）。"
                return report
            detail += f"写入 {len(report['changed'])} 场，体育接口请求 0 次。"
            for key, reason in report["errors"].items():
                detail += f"\n- {key} 未补，{reason}"
            if not report["changed"]:
                return report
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
        detail += "\n\n改期补录检查点已发布。"
        return report
    except Exception as exc:
        detail += f"\n\n改期补录检查点未确认（{type(exc).__name__} {exc}），继续技术补采。"
    finally:
        _write_summary(detail)
