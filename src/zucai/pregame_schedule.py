"""Read a projection of the frozen schedule without restoring or changing a database."""

import csv
import json
import re
from dataclasses import dataclass
from datetime import timedelta
from types import SimpleNamespace

from zucai.forecast_archive import _path
from zucai.match_rounds import season_index
from zucai.result_source_links import RESULT_LINK_FILE, validate_result_links_manifest
from zucai.round_archive import ROUND_FILE, validate_round_manifest
from zucai.sources.apif_stats import fixture_identity, instant
from zucai.stats_archive import INDEX_FILE
from zucai.stats_cursor import CURSOR_FILE, CURSOR_PARTS_PREFIX
from zucai.stats_direct import direct_league_id, pregame_context, stored_teams, technical_season
from zucai.stats_match_identity import WINDOW, groups_from_links
from zucai.stats_release import sha256
from zucai.stats_schedule import _seasons, plan, pregame_links, unit, unsupported
from zucai.stats_scope import read_directory, use_directory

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
                fields += tuple(k for k in ("jc_num", "league", "kickoff_utc") if k in columns)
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


def _proofs(archive, feed, games):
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
    return links


FILTERED = "被规矩筛掉"
UNAPPROVED = "接口这一路没批准"
UNMATCHED = "身份没对上"


@dataclass
class Route:
    fixture: str
    game: SimpleNamespace
    peers: set
    direct: bool
    candidate: dict | None = None
    category: str = ""
    reason: str = ""

    def reject(self, category, reason):
        self.category, self.reason = category, reason


def read_games(archive, feed):
    return {
        row["match_id"]: SimpleNamespace(**row)
        for row in _rows(archive, feed, "state/matches.jsonl", feed["columns"]["matches"])
    }


def _teams(archive, feed):
    # The previous workflow checked out the index without the team table.
    key = "state/teams.jsonl"
    if key not in feed["files"] or not _path(archive, key).exists():
        return stored_teams(())
    rows = _rows(archive, feed, key, feed["columns"]["teams"])
    return stored_teams((r["id"], r["name"], r["aliases"]) for r in rows)


def _seasons_from_rounds(archive, feed):
    if ROUND_FILE not in feed["files"] or not _path(archive, ROUND_FILE).exists():
        return {}
    validate_round_manifest(feed)
    block = feed["match_rounds"]
    if "season" not in block["columns"]:
        return {}
    rows = _rows(archive, feed, ROUND_FILE, block["columns"])
    return season_index(
        (r["match_id"], r["provider_match_id"], r["season"], r["captured_utc"])
        for r in rows
        if r["provider"] == "apif"
    )


def _candidate(route, row, members, teams, now, selection, cursor, recorded=None):
    game = route.game
    kickoff = instant(game.kickoff_utc)
    league = direct_league_id(game.league) if route.direct else row["provider_league_id"]
    if league not in selection["leagues"]:
        return route.reject(UNAPPROVED, "赛事未在技术采集范围")
    season = technical_season(kickoff, league, recorded) if route.direct else row["season"]
    if season not in _seasons(selection, league):
        return route.reject(FILTERED, "赛季不在范围")
    if route.direct:
        context = pregame_context(game, teams, recorded)
        if not context:
            return route.reject(UNMATCHED, "主客接口队号缺失、有歧义或相同")
    else:
        if instant(row["captured_utc"]) > now:
            return route.reject(FILTERED, "索引尚不可知")
        context = json.loads(row["evidence"]).get("fixture")
        if not context:
            return route.reject(UNMATCHED, "索引没有比赛原件")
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
        ):
            return route.reject(UNMATCHED, "索引与原件身份不同")
        if abs(identity["kickoff_utc"] - kickoff) > WINDOW:
            return route.reject(FILTERED, "索引与比赛开球相差超过 3 小时")
    if any(abs(instant(m.kickoff_utc) - kickoff) > WINDOW for m in members):
        return route.reject(FILTERED, "关联比赛开球相差超过 3 小时")
    if any(m.status != "scheduled" for m in members):
        return route.reject(FILTERED, "清单中的比赛状态不是未赛")
    item = unit(
        "lineups",
        league,
        season,
        route.fixture,
        league=game.league,
        phase="pregame",
        match_id=game.match_id,
        kickoff_utc=game.kickoff_utc,
    )
    if reason := unsupported(item, cursor, context, permission_only=True):
        return route.reject(FILTERED, str(reason))
    route.candidate = dict(item, fixture=context)


class FixtureRoutes:
    """Read the checked projection once, even when reviewing several kickoff windows."""

    def __init__(self, archive, feed, games, now):
        self.archive, self.feed = archive, feed
        self.games, self.now = games, now
        self.proofs = _proofs(archive, feed, games)
        self.index = {}
        if INDEX_FILE in feed["files"]:
            columns = feed["technical_data"]["columns"]["apif_fixture_index"]
            self.index = {
                r["provider_fixture_id"]: r for r in _rows(archive, feed, INDEX_FILE, columns)
            }
        self.direct = {
            key[5:]: key
            for key, game in games.items()
            if game.source == "apif" and re.fullmatch(r"apif:[1-9][0-9]*", key)
        }
        self.cursor = {"unsupported": {}}
        meta = CURSOR_PARTS_PREFIX + "meta.json"
        if meta in feed["files"]:
            self.cursor = json.loads(checked(archive, feed, meta).read_bytes())["metadata"]
        elif CURSOR_FILE in feed["files"]:
            self.cursor = json.loads(checked(archive, feed, CURSOR_FILE).read_bytes())
        self.directory = read_directory(archive, files=feed["files"])
        with use_directory(self.directory):
            self.selection = plan(None, None, "lineups", now)
        self.teams = None
        self.seasons = None

    def resolve(self, sales, groups, index):
        """Check all visible claims together, then emit one route per provider fixture."""
        games = self.games
        claims = [(r["match_id"], fixture) for fixture, r in index.items()]
        claims.extend((key, fixture) for fixture, key in self.direct.items())
        links = pregame_links(games, sales & games.keys(), groups, claims)
        for fixture, peers in links.items():
            if not peers:
                continue
            row = index.get(fixture)
            if row is None and self.teams is None:
                self.teams = _teams(self.archive, self.feed)
                self.seasons = _seasons_from_rounds(self.archive, self.feed)
            key = row["match_id"] if row else self.direct[fixture]
            route = Route(fixture, games[key], peers, row is None)
            members = [games[k] for k in groups.get(key, {key}) | peers]
            with use_directory(self.directory):
                _candidate(
                    route,
                    row,
                    members,
                    self.teams,
                    self.now,
                    self.selection,
                    self.cursor,
                    self.seasons.get(key) if route.direct else None,
                )
            yield route


def linked_games(archive, feed, games, sales, now):
    if not sales:
        return
    fixtures = FixtureRoutes(archive, feed, games, now)
    groups = groups_from_links(games, fixtures.proofs, as_of=now)
    yield from fixtures.resolve(sales, groups, fixtures.index)


def schedule(archive, feed, now):
    sales = sale_ids(_catalog(archive, feed), now)
    sales.update(_current_issue(archive, feed, now))
    if not sales:
        return []
    previous = {}
    if COVERAGE in feed["files"]:
        previous = json.loads(checked(archive, feed, COVERAGE).read_bytes()).get(
            "pregame_lineups", {}
        )
    return [
        r.candidate
        for r in linked_games(archive, feed, read_games(archive, feed), sales, now)
        if r.candidate
        and instant(r.game.kickoff_utc) > now
        and r.fixture not in previous.get("complete", {})
    ]


def daily_line(archive, feed, catalog, coverage, at):
    from zucai.sources.sporttery import BEIJING

    yesterday = at.astimezone(BEIJING).date() - timedelta(days=1)
    state = (coverage or {}).get("pregame_lineups")
    if state is None or instant(state["observed_utc"]) > at or not catalog:
        return "昨天开售的竞彩比赛，赛前官方首发覆盖情况暂无可核对的记录。"
    sales = sale_ids(catalog, at, day=yesterday)
    from zucai.pregame_coverage import classify_sales, describe

    rows = classify_sales(archive, feed, catalog, state, at, sales)
    return describe(rows, legacy="teams" not in feed["columns"])
