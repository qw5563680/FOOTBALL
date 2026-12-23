"""Independent, serialized pregame observations. No database or feed writes."""

import hashlib
import json
import logging
import os
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from zucai.sources.apif_stats import instant, parse_endpoint
from zucai.sources.base import RawStore
from zucai.sources.sporttery import BEIJING
from zucai.stats_client import LineupWindowMissed, StatsClient, StatsStopped
from zucai.stats_release import ReleaseStore, sha256, upload_verified

LOG = logging.getLogger(__name__)
START_MINUTES, END_MINUTES, MAX_ATTEMPTS, GAP_MINUTES = 90, 5, 6, 15
DAILY_LIMIT = 300
CLOCK = "%Y%m%dT%H%M%S%f"
SLOT = r"([1-9][0-9]*)-([0-9]{8}T[0-9]{12})"
ASK = re.compile(rf"ask-{SLOT}\.json")
ANSWER = re.compile(rf"answer-{SLOT}-([0-9]{{8}}T[0-9]{{12}})-(full|other)-([0-9a-f]{{64}})\.zip")


def day_tag(stamp):
    return f"pregame-lineups-{stamp.astimezone(BEIJING):%Y%m%d}"


def _safe_fields(raw):
    # Inspect even duplicate JSON keys before persisting any bytes.
    def check(items):
        obj = {}
        for key, value in items:
            if key in obj or re.search(
                r"odds?|bookmakers?|markets?|prices?|^sp$|^bets?$|handicap|赔率", key, re.I
            ):
                raise ValueError("首发回答含非名单字段或重复键")
            obj[key] = value
        return obj

    json.loads(raw, object_pairs_hook=check)


class LineupStore(RawStore):
    def save_response(self, source, name, response, ext, **kwargs):
        _safe_fields(response.content)
        return super().save_response(source, name, response, ext, **kwargs)


def _stamp(value):
    return datetime.strptime(value, CLOCK).replace(tzinfo=UTC)


def _history(release, now):
    # A window may start on the preceding Beijing day. Asset names suffice,
    # so subsequent polls never download the archived responses.
    today = day_tag(now)
    slots = defaultdict(dict)
    complete = set()
    count = 0
    for tag in set(release.lineup_days()) & {today, day_tag(now - timedelta(days=1))}:
        names = release.lineup_assets(tag)
        for name in names:
            if ask := ASK.fullmatch(name):
                fixture, start = ask.groups()
                # If a job died after reserving, allow for the bounded setup time.
                slots[fixture].setdefault(start, _stamp(start) + timedelta(minutes=1))
                count += int(tag == today)
            elif answer := ANSWER.fullmatch(name):
                fixture, start, end, outcome, _ = answer.groups()
                if f"ask-{fixture}-{start}.json" not in names:
                    raise ValueError("首发附件缺少请求登记")
                slots[fixture][start] = _stamp(end)
                if outcome == "full":
                    complete.add(fixture)
    return slots, complete, count


def _window(kickoff, now):
    return END_MINUTES * 60 <= (kickoff - now).total_seconds() <= START_MINUTES * 60


def _save_json(directory, release, tag, name, data):
    path = directory / name
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    upload_verified(release, tag, path)


def _observe(client, game, tag, reserved):
    kickoff = instant(game["kickoff_utc"])
    asked = None

    def preflight(now):
        nonlocal asked
        if (
            not _window(kickoff, now)
            or day_tag(now) != tag
            or not reserved <= now <= reserved + timedelta(minutes=1)
        ):
            raise LineupWindowMissed("登记后已离开首发窗口")
        asked = now

    client.batch_preflight = preflight
    before = len(client.pages)
    requests = client.request_count
    reason = None
    try:
        client.fetch(
            "lineups",
            league_id=game["league_id"],
            season=game["season"],
            fixture_id=game["fixture_id"],
            pregame=True,
        )
    except (ValueError, OSError) as exc:
        reason = type(exc).__name__
    finally:
        client.batch_preflight = None
    raw = None
    captured = client.now()
    players = []
    counts = Counter()
    if len(client.pages) > before:
        path = client.pages[-1]
        info = client.store.load_metadata(path)
        captured = instant(info["fetched_at_utc"])
        try:
            data = path.read_bytes()
            _safe_fields(data)
            raw = data
            if info["status_code"] == 200:
                if str(game["fixture"]["fixture"]["id"]) != game["fixture_id"]:
                    raise ValueError("首发场次与请求不符")
                players = parse_endpoint(
                    raw, endpoint="lineups", fixture=game["fixture"], captured_utc=captured
                )
                counts.update(row["side"] for row in players if row["role"] == "start")
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            reason = type(exc).__name__
    if not reason and (counts["home"], counts["away"]) != (11, 11):
        reason = "incomplete" if players else "empty"
    if captured >= kickoff and not reason:
        reason = "after_kickoff"
    asked = asked or reserved
    record = dict(
        fixture_id=game["fixture_id"],
        match_id=game["match_id"],
        league=game["league"],
        kickoff_utc=kickoff.isoformat(),
        asked_utc=asked.isoformat(),
        captured_utc=captured.isoformat(),
        minutes=(kickoff - asked).total_seconds() / 60,
        home=counts["home"],
        away=counts["away"],
        reason=reason,
        status=client.last_http,
        requested=client.request_count > requests,
        raw_sha256=hashlib.sha256(raw).hexdigest() if raw is not None else None,
    )
    if game["fixture"].get("direct"):
        teams = game["fixture"]["teams"]
        record["direct"] = dict(
            league_id=game["league_id"],
            season=game["season"],
            home_id=teams["home"]["id"],
            away_id=teams["away"]["id"],
        )
    return record, raw


def collect(games, release, client):
    now = client.now()
    tag = day_tag(now)
    slots, complete, count = _history(release, now)
    report = dict(day=tag, daily_requests=count, attempts=[], stopped_at=None)
    with TemporaryDirectory() as folder:
        directory = Path(folder)
        for game in sorted(games, key=lambda g: (instant(g["kickoff_utc"]), g["fixture_id"])):
            fixture = game["fixture_id"]
            kickoff = instant(game["kickoff_utc"])
            reserved = client.now()
            if day_tag(reserved) != tag:
                break
            history = slots[fixture]
            if (
                fixture in complete
                or not _window(kickoff, reserved)
                or len(history) >= MAX_ATTEMPTS
                or (history and reserved - max(history.values()) < timedelta(minutes=GAP_MINUTES))
            ):
                continue
            if count >= DAILY_LIMIT:
                report["stopped_at"] = fixture
                if "limit.json" not in release.lineup_assets(tag):
                    _save_json(
                        directory,
                        release,
                        tag,
                        "limit.json",
                        dict(daily_requests=count, stopped_at=fixture),
                    )
                break
            # One durable reservation per potential charge. A failed upload stops
            # the run before spending quota. Never refund an ambiguous request.
            start = reserved.strftime(CLOCK)
            key = f"{fixture}-{start}"
            count += 1
            report["daily_requests"] = count
            _save_json(
                directory,
                release,
                tag,
                f"ask-{key}.json",
                dict(fixture_id=fixture, reserved_utc=reserved.isoformat(), daily_requests=count),
            )
            row, raw = _observe(client, game, tag, reserved)
            row["daily_requests"] = count
            report["attempts"].append(row)
            captured = instant(row["captured_utc"])
            finished = max(instant(row["asked_utc"]), captured)
            history[start] = finished
            full = row["home"] == row["away"] == 11 and captured < kickoff
            if full:
                complete.add(fixture)
            path = directory / "observation.zip"
            with ZipFile(path, "w", compression=ZIP_DEFLATED) as bundle:
                bundle.writestr("manifest.json", json.dumps(row, ensure_ascii=False))
                if raw is not None:
                    bundle.writestr("lineups.json", raw)
            status = "full" if full else "other"
            name = f"answer-{key}-{finished.strftime(CLOCK)}-{status}-{sha256(path)}.zip"
            upload_verified(release, tag, path.rename(directory / name))
            if client.stopped or row["reason"] == StatsStopped.__name__:
                report["stopped_at"] = fixture
                break
    LOG.info(
        "赛前首发 北京日 %s，今日累计 %d 次，本班 %d 次，停止场次 %s",
        tag,
        count,
        len(report["attempts"]),
        report["stopped_at"] or "无",
    )
    return report


def run(archive):
    from zucai.pregame_schedule import QUOTA, checked, schedule

    if (
        os.getenv("GITHUB_ACTIONS") != "true"
        or os.getenv("GITHUB_REF") != "refs/heads/main"
        or os.getenv("GITHUB_EVENT_NAME") not in ("workflow_dispatch", "schedule")
    ):
        raise ValueError("仅限主干首发定时或手动运行")
    if not os.getenv("GITHUB_TOKEN") or not os.getenv("API_FOOTBALL_KEY"):
        raise ValueError("首发流程缺少必需的 Actions 凭据")
    feed = json.loads((archive / "feed_manifest.json").read_bytes())
    games = schedule(archive, feed, datetime.now(UTC))
    release = ReleaseStore()
    with TemporaryDirectory() as folder:
        quota = Path(folder) / "quota.json"
        quota.write_bytes(checked(archive, feed, QUOTA).read_bytes())
        client = StatsClient(
            store=LineupStore(Path(folder) / "raw"), quota_path=quota, max_requests=DAILY_LIMIT
        )
        try:
            return collect(games, release, client)
        finally:
            client.session.close()
            release.session.close()
