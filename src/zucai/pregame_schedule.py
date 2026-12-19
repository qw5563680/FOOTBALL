"""Read a projection of the frozen schedule without restoring or changing a database."""

import csv
import json
import re
from datetime import timedelta
from types import SimpleNamespace

from zucai.forecast_archive import _path
from zucai.result_source_links import RESULT_LINK_FILE, validate_result_links_manifest
from zucai.sources.apif_stats import fixture_identity, instant
from zucai.stats_archive import INDEX_FILE
from zucai.stats_cursor import CURSOR_FILE, CURSOR_PARTS_PREFIX
from zucai.stats_match_identity import groups_from_links
from zucai.stats_release import sha256
from zucai.stats_schedule import _seasons, plan, pregame_links, unit, unsupported

COVERAGE = "state/stats_coverage.json"
QUOTA = "state/api_football_quota.json"


def checked(archive, feed, key):
    path = _path(archive, key)
    if sha256(path) != feed["files"][key]:
        raise ValueError(f"首发赛程归档校验失败 {key}")
    return path


def _rows(archive, feed, key, columns):
    with checked(archive, feed, key).open(encoding="utf-8") as stream:
        for line in stream:
            yield dict(zip(columns, json.loads(line), strict=True))


def sale_ids(rows, now, *, day=None):
    # The digest counts sales on one business date. Pregame collection spans
    # sales days and only a game's own latest status can withdraw it.
    latest = {}
    sales = set()
    for row in rows:
        captured = instant(row["captured_utc"])
        key = row.get("match_id") or ""
        if captured > now or not key.startswith("jc:"):
            continue
        if day is None:
            if key not in latest or captured >= latest[key][0]:
                latest[key] = captured, row["matchStatus"]
        elif row["business_date"] != day.isoformat():
            continue
        if (
            row["matchStatus"] == "Selling"
            and row["sellStatus"] == "1"
            and (day is not None or row["retained"] == "1")
        ):
            sales.add(key)
    if day is not None:
        return sales
    return {key for key in sales if latest[key][1] == "Selling"}


def _catalog(archive, feed):
    for key in sorted(feed["files"]):
        if re.fullmatch(r"state/audit/jc_catalog(?:/[0-9]{4}-[0-9]{2})?\.csv", key):
            with checked(archive, feed, key).open(encoding="utf-8-sig", newline="") as stream:
                rows = csv.reader(stream, strict=True)
                columns = next(rows)
                fields = (
                    "business_date",
                    "match_id",
                    "captured_utc",
                    "matchStatus",
                    "sellStatus",
                    "retained",
                )
                positions = [columns.index(name) for name in fields]
                for row in rows:
                    yield {key: row[pos] for key, pos in zip(fields, positions, strict=True)}


def _current_issue(archive, feed, now):
    for key in sorted(feed["files"], reverse=True):
        if not re.fullmatch(r"state/sfc/[0-9]{5}\.json", key):
            continue
        data = json.loads(checked(archive, feed, key).read_bytes())
        observed = data["issue"].get("observed_utc")
        if observed and instant(observed) <= now:
            return {item["match_id"] for item in data["matches"]}
    return set()


def _groups(archive, feed, games, now):
    links = []
    if validate_result_links_manifest(feed):
        for row in _rows(archive, feed, RESULT_LINK_FILE, feed["result_source_links"]["columns"]):
            left, right = row["provider_match_id"], row["counterpart_id"]
            if all(
                key in games
                and games[key].kickoff_utc == row[side + "_kickoff_utc"]
                and all(
                    getattr(games[key], k) == row[k]
                    for k in ("league", "home_team_id", "away_team_id")
                )
                for key, side in ((left, "provider"), (right, "counterpart"))
            ):
                links.append((left, right, row["verified_utc"]))
    return groups_from_links(games, links, as_of=now)


def linked_games(archive, feed, sales, now):
    """Keep all index claims for ambiguity checks, even outside the time window."""
    if not sales or INDEX_FILE not in feed["files"]:
        return
    games = {
        row["match_id"]: SimpleNamespace(**row)
        for row in _rows(archive, feed, "state/matches.jsonl", feed["columns"]["matches"])
    }
    groups = _groups(archive, feed, games, now)
    columns = feed["technical_data"]["columns"]["apif_fixture_index"]
    index = list(_rows(archive, feed, INDEX_FILE, columns))
    pairs = [(row["match_id"], row["provider_fixture_id"]) for row in index]
    links = pregame_links(games, sales & games.keys(), groups, pairs)
    for row in index:
        key = row["match_id"]
        if peers := links.get(row["provider_fixture_id"]):
            members = groups.get(key, {key}) | peers
            yield row, peers, games[key], all(games[k].status == "scheduled" for k in members)


def schedule(archive, feed, now):
    sales = sale_ids(_catalog(archive, feed), now)
    sales.update(_current_issue(archive, feed, now))
    cursor = {"unsupported": {}}
    meta = CURSOR_PARTS_PREFIX + "meta.json"
    if meta in feed["files"]:
        cursor = json.loads(checked(archive, feed, meta).read_bytes())["metadata"]
    elif CURSOR_FILE in feed["files"]:
        cursor = json.loads(checked(archive, feed, CURSOR_FILE).read_bytes())
    previous = {}
    if COVERAGE in feed["files"]:
        previous = json.loads(checked(archive, feed, COVERAGE).read_bytes()).get(
            "pregame_lineups", {}
        )
    selection = plan(None, None, "lineups", now)
    candidates = []
    for row, _, game, scheduled in linked_games(archive, feed, sales, now):
        fixture = row["provider_fixture_id"]
        league = row["provider_league_id"]
        kickoff = instant(game.kickoff_utc)
        if (
            not scheduled
            or kickoff <= now
            or instant(row["captured_utc"]) > now
            or league not in selection["leagues"]
            or row["season"] not in _seasons(selection, league)
            or fixture in previous.get("complete", {})
        ):
            continue
        context = json.loads(row["evidence"]).get("fixture")
        if not context:
            continue
        identity = fixture_identity(context)
        if any(
            identity[k] != row[k]
            for k in (
                "provider_fixture_id",
                "provider_league_id",
                "season",
                "home_provider_id",
                "away_provider_id",
            )
        ) or abs(identity["kickoff_utc"] - kickoff) > timedelta(hours=3):
            continue
        item = unit(
            "lineups",
            league,
            row["season"],
            fixture,
            league=game.league,
            phase="pregame",
            match_id=game.match_id,
            kickoff_utc=game.kickoff_utc,
        )
        if not unsupported(item, cursor, context):
            candidates.append(dict(item, fixture=context))
    return candidates


def daily_line(archive, feed, catalog, coverage, at):
    from zucai.sources.sporttery import BEIJING

    yesterday = at.astimezone(BEIJING).date() - timedelta(days=1)
    state = (coverage or {}).get("pregame_lineups")
    if state is None or instant(state["observed_utc"]) > at or not catalog:
        return "昨天开售的竞彩比赛，赛前官方首发覆盖情况暂无可核对的记录。"
    sales = sale_ids(catalog, at, day=yesterday)
    linked = set()
    asked = set()
    complete = set()
    for row, keys, game, _ in linked_games(archive, feed, sales, at):
        fixture = row["provider_fixture_id"]
        linked.update(keys)
        kickoff = instant(game.kickoff_utc)
        if (stamp := state["asked"].get(fixture)) and instant(stamp) < min(at, kickoff):
            asked.update(keys)
        if (stamp := state["complete"].get(fixture)) and instant(stamp) < min(at, kickoff):
            complete.update(keys)
    return (
        f"昨天开售的竞彩比赛共 {len(sales)} 场，开球前采到官方首发 {len(complete)} 场，"
        f"没采到 {len(sales - complete)} 场（接口没给 {len(asked - complete)} 场，"
        f"流程没跑到 {len(linked - asked - complete)} 场，"
        f"没对上接口比赛 {len(sales - linked)} 场）。"
    )
