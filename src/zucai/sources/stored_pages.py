"""Import only the approved rounds from the November 4 archive, without a sports client."""

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

from zucai.db import get_engine, session_scope
from zucai.league_registry import provider_config
from zucai.sources.api_football import ApiFootball
from zucai.sources.apif_aliases import validate_approvals
from zucai.sources.apif_command import ALIASES
from zucai.sources.apif_ingest import import_apif_games
from zucai.sources.cup_identity import identity_capture, resolve_cup_aliases
from zucai.sources.fdorg_command import _capture_time, _url_identity
from zucai.sources.stored_page_links import RULES
from zucai.stats_archive import read_rows_manifest
from zucai.stats_fixture_repair import fixture_originals

LOCATION = "release:stats-raw-202611/stats-raw-41856263820-1.zip#api-football/2026-11-04/"
PLAYOFFS = "61,78,88,94,135"


def _plan(leagues):
    if leagues not in ("2", PLAYOFFS):
        raise ValueError(f"补存页 leagues 只允许 2 或 {PLAYOFFS}")
    codes = set(map(int, leagues.split(",")))
    pages = json.loads(RULES.read_bytes())
    selected = [p for p in pages if p["league_id"] in codes]
    counts = Counter()
    for page in selected:
        key = page["league_id"], page["season"]
        rounds = page["rounds"]
        if (
            not rounds
            or any(type(n) is not int or n <= 0 for n in rounds.values())
            or (("整页" in rounds) != (key == (2, 2022)))
        ):
            raise ValueError(f"补存页轮次清单无效 {key}")
        counts[page["league_id"]] += sum(rounds.values())
    expected = {2: 575} if leagues == "2" else {61: 6, 78: 8, 88: 51, 94: 8, 135: 1}
    scopes = {(p["league_id"], p["season"]) for p in selected}
    if (
        counts != expected
        or len(scopes) != len(selected)
        or len(selected) != (5 if leagues == "2" else 16)
    ):
        raise ValueError("补存页清单缺页、重复或场数不符")
    return selected


class _Offline(ApiFootball):
    def _request(self, *args, **kwargs):
        raise RuntimeError("补存页禁止请求体育接口")

    fetch_raw = _send = _request


def _reader(code):
    # This parser has neither the registry's online permissions nor a transport.
    league = provider_config("apif")[str(code)]["league"]
    return _Offline(session=object(), leagues={str(code): {"league": league}})


def _read(page, read):
    location = LOCATION + page["file"]
    original = read(location)
    if not original:
        raise ValueError(f"缺少或无法校验整季页 {location}")
    raw, meta = original
    scope = {k: page[k] for k in ("league_id", "season")}
    source = _reader(page["league_id"])
    if (
        hashlib.sha256(raw).hexdigest() != page["sha256"]
        or meta.get("sha256") != page["sha256"]
        or meta.get("status_code") != 200
        or _url_identity(meta["url"]) != _url_identity(source.request_url(**scope))
    ):
        raise ValueError(f"补存页 SHA-256 或采集说明不符 {location}")
    # Count on the original page, before parsing can discard e.g. a forfeited
    # match. A rejected regular-season row outside the list is irrelevant.
    doc = json.loads(raw)
    if doc["paging"] != {"current": 1, "total": 1} or len(doc["response"]) != page["results"]:
        raise ValueError(f"整季页不完整 {scope}")
    wanted = page["rounds"]
    whole = "整页" in wanted
    rows = [row for row in doc["response"] if whole or row["league"].get("round") in wanted]
    counts = Counter("整页" if whole else row["league"]["round"] for row in rows)
    if counts != wanted:
        raise ValueError(f"补存页各轮场数不符 {scope} {counts}")
    ids = {row["fixture"]["id"] for row in rows}
    selected = [g for g in source.parse(raw, **scope) if g.provider_match_id in ids]
    if len(selected) != len(rows):
        raise ValueError(f"清单内比赛未通过解析 {scope} {source.rejected}")
    capture = identity_capture(selected, source.rejected, scope, raw, meta, location + ".meta.json")
    for game in selected:
        if (
            game.status not in {"FT", "AET", "PEN"}
            or not game.round_label
            or (game.status == "PEN" and not game.penalties)
        ):
            raise ValueError(f"补存页非完赛或轮次、点球不全 apif:{game.provider_match_id}")
    # A partial round list must not prove that the whole season was observed.
    capture["complete"] = capture["complete"] and whole
    return capture, location, _capture_time(meta)


def import_stored_pages(database, leagues, release, *, imported_utc=None):
    """Verify every original first and roll back all pages on an uncertain fixture."""
    plan = _plan(leagues)
    assets = (read_rows_manifest(database) or {}).get("raw_archives")
    if not assets:
        raise ValueError("技术存档缺少长期库原件清单")
    with fixture_originals(assets, release) as read:
        pages = [_read(page, read) for page in plan]
    ids = [g.provider_match_id for capture, _, _ in pages for g in capture["games"]]
    if len(set(ids)) != len(ids):
        raise ValueError("补存页比赛编号重复")
    aliases = json.loads(ALIASES.read_bytes())
    validate_approvals(aliases, require_metadata=True)
    audit = Path(database).parent / "audit"
    aliases = resolve_cup_aliases(
        "apif",
        database,
        aliases,
        [capture for capture, _, _ in pages],
        audit,
        stored_champions=True,
    )
    imported = imported_utc or datetime.now(UTC)
    totals = Counter(requests=0, inserted=0)
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            for capture, location, seen in pages:
                result = import_apif_games(
                    session,
                    capture["games"],
                    seen=seen,
                    assume=timedelta(hours=3),
                    aliases=aliases,
                    retain_results=True,
                    link_only_if_matched=True,
                    imported_utc=imported,
                    origin_sha256=capture["raw_sha256"],
                    origin_location=location,
                    round_audit_dir=audit,
                )
                issues = result["rejected"] + result["suspected"] + result["held"]
                if issues or result["skipped"]:
                    raise ValueError(
                        f"补存页需核对，整趟回退 {location} {issues or result['skipped']}"
                    )
                totals.update(row["outcome"] for row in result["outcomes"])
    finally:
        engine.dispose()
    return dict(totals)
