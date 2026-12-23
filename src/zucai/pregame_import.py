"""Replay immutable lineup observations inside the technical batch's staging area."""

import hashlib
import json
import logging
import sqlite3
from collections import defaultdict
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from zucai.github_api import GitHubRateLimited
from zucai.pregame_lineups import ANSWER, ASK, DAILY_LIMIT, _safe_fields, _stamp, day_tag
from zucai.sources.api_football import API
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore
from zucai.stats_audit import AUDIT_FILE, iter_audit
from zucai.stats_release import sha256
from zucai.stats_storage import ingest_apif, ingest_direct_lineup

LOG = logging.getLogger(__name__)


def _replay(database, release, tag, name, answer, now):
    fixture, start, end, _, digest = answer.groups()
    with TemporaryDirectory() as temp:
        path = Path(temp) / "answer.zip"
        release.download(tag, name, path)
        if sha256(path) != digest:
            raise ValueError("首发附件哈希不符")
        with ZipFile(path) as bundle:
            if any(item.file_size > 3 * 1024 * 1024 for item in bundle.infolist()):
                raise ValueError("首发附件过大")
            row = json.loads(bundle.read("manifest.json"))
            asked = instant(row["asked_utc"])
            captured = instant(row["captured_utc"])
            if (
                row["fixture_id"] != fixture
                or day_tag(_stamp(start)) != tag
                or not _stamp(start) <= asked <= captured
                or captured != _stamp(end)
            ):
                raise ValueError("首发附件场次或时间不符")
            if not row["requested"] or row["status"] != 200 or not row["raw_sha256"]:
                return row, 0
            raw = bundle.read("lineups.json")
            if hashlib.sha256(raw).hexdigest() != row["raw_sha256"]:
                raise ValueError("首发原件哈希不符")
            _safe_fields(raw)
        saved = RawStore(temp).save(
            "api-football",
            "stats-lineups",
            raw,
            "json",
            captured_at=captured,
            url=f"{API}/fixtures/lineups?fixture={fixture}",
            status_code=200,
        )
        location = f"release:{tag}/{name}#lineups.json"
        if "direct" in row:
            expired = now >= instant(row["kickoff_utc"]) + timedelta(hours=72)
            result = ingest_direct_lineup(database, saved, row, location, expired=expired)
            if result["rejected"] and not expired:
                return row, None
        else:
            result = ingest_apif(
                database, saved, endpoint="lineups", daily=True, raw_location=location
            )
        if result["rejected"]:
            LOG.warning("首发回答未通过入库校验，场次 %s，见技术审计", fixture)
        return row, result["inserted"]


def import_pending(database, release, state, now):
    """Mark a receipt only in staged state, adopted with rows and audit on publication."""
    inserted = errors = processed = 0
    done = state.setdefault("done", {})
    asked = state.setdefault("asked", {})
    closed = set(state.get("closed", []))
    try:
        tags = release.lineup_days()
    except (OSError, ValueError, KeyError, TypeError, GitHubRateLimited) as exc:
        LOG.warning("首发附件目录暂不可读，留下一班：%s", type(exc).__name__)
        return dict(inserted=0, processed=0, errors=1)
    for tag in sorted(set(tags) - closed):
        try:
            assets = release.lineup_assets(tag)
        except (OSError, ValueError, KeyError, TypeError, GitHubRateLimited) as exc:
            LOG.warning("首发日库 %s 暂不可读：%s", tag, type(exc).__name__)
            errors += 1
            continue
        saved = set(done.get(tag, []))
        pending = False
        if "limit.json" in assets and "limit.json" not in saved:
            try:
                with TemporaryDirectory() as tmp:
                    path = Path(tmp) / "limit.json"
                    release.download(tag, "limit.json", path)
                    limit = json.loads(path.read_bytes())
                if limit["daily_requests"] < DAILY_LIMIT:
                    raise ValueError("首发上限记录与当天计数不符")
                state.setdefault("limited", {})[limit["stopped_at"]] = tag
                reservations = [_stamp(m[2]) for name in assets if (m := ASK.fullmatch(name))]
                if len(reservations) >= DAILY_LIMIT:
                    state.setdefault("cap_reached", {})[tag] = max(reservations).isoformat()
                saved.add("limit.json")
            except (ValueError, KeyError, TypeError, OSError, GitHubRateLimited) as exc:
                LOG.warning("首发上限记录 %s 留待重读：%s", tag, type(exc).__name__)
                pending = True
                errors += 1
        for name in sorted(assets):
            match = ANSWER.fullmatch(name)
            if not match or name in saved:
                continue
            try:
                if f"ask-{match[1]}-{match[2]}.json" not in assets:
                    raise ValueError("首发回答缺少请求登记")
                row, count = _replay(database, release, tag, name, match, now)
            except (ValueError, KeyError, TypeError, OSError, BadZipFile, GitHubRateLimited) as exc:
                LOG.warning("首发附件 %s 留待重读：%s", name, type(exc).__name__)
                pending = True
                errors += 1
                continue
            if row["requested"]:
                asked[row["fixture_id"]] = row["asked_utc"]
            if count is None:
                pending = True
                errors += 1
                continue
            saved.add(name)
            processed += 1
            inserted += count
        # No new polls can write a two-day-old tag. Retain its receipt compactly.
        if not pending and tag < day_tag(now - timedelta(days=1)):
            closed.add(tag)
            done.pop(tag, None)
        else:
            done[tag] = sorted(saved)
    state["closed"] = sorted(closed)
    return dict(inserted=inserted, processed=processed, errors=errors)


def complete_lineups(db, database):
    """Both sides must be proven by one accepted, pre-kickoff response, never a union."""
    starters = defaultdict(dict)
    kickoffs = {}
    for fixture, key, stamp, kickoff in db.execute("""
        SELECT l.provider_fixture_id,l.record_key,l.captured_utc,m.kickoff_utc
        FROM match_lineups l JOIN matches m USING(match_id)
        WHERE l.provider='apif' AND l.endpoint='lineups' AND l.role='start'
        AND l.captured_before_kickoff=1 AND l.captured_utc<m.kickoff_utc
        AND l.team_id=CASE l.side WHEN 'home' THEN m.home_team_id ELSE m.away_team_id END
    """):
        kickoffs[fixture] = instant(kickoff)
        times = starters[fixture]
        stamp = instant(stamp)
        times[key] = min(stamp, times.get(key, stamp))
    if not starters:
        return {}
    complete = {}
    for row in iter_audit(database.parent / AUDIT_FILE):
        key = row["provider_fixture_id"]
        if key not in starters or row["endpoint"] != "lineups" or row["outcome"] != "ingested":
            continue
        captured = instant(row["captured_utc"])
        if captured >= kickoffs[key]:
            continue
        detail = json.loads(row["detail"])
        keys = set(detail.get("valid_keys", []))
        if detail.get("rejected"):
            continue
        for side in ("home", "away"):
            ids = {k for k in keys if k.startswith(f"{side}:start:")}
            if (
                f"{side}:team" not in keys
                or len(ids) != 11
                or any(k not in starters[key] or starters[key][k] > captured for k in ids)
            ):
                break
        else:
            if key not in complete or captured < instant(complete[key]):
                complete[key] = captured.isoformat()
    return complete


def update_coverage(database, state, cursor, now):
    with sqlite3.connect(database) as db:
        state["complete"] = complete_lineups(db, database)
    recent = now - timedelta(days=7)
    asked = state.setdefault("asked", {})
    for record in cursor["records"].values():
        item = record["unit"]
        if item["phase"] == "pregame" and record.get("last_attempt_utc"):
            asked[item["fixture_id"]] = record["last_attempt_utc"]
    state["asked"] = {k: v for k, v in asked.items() if instant(v) >= recent}
    for field in ("cap_reached", "limited"):
        if field in state:
            state[field] = {
                key: value
                for key, value in state[field].items()
                if (key if field == "cap_reached" else value) >= day_tag(recent)
            }
    state["observed_utc"] = now.isoformat()
