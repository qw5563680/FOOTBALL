"""Classify each sale once, from the same frozen projection used by the collector."""

import json
from collections import Counter, defaultdict
from datetime import timedelta

from zucai.pregame_lineups import END_MINUTES, START_MINUTES, day_tag
from zucai.pregame_schedule import (
    COVERAGE,
    FILTERED,
    UNAPPROVED,
    UNMATCHED,
    FixtureRoutes,
    _catalog,
    checked,
    read_games,
    sale_ids,
)
from zucai.sources.apif_stats import instant
from zucai.sources.sporttery import BEIJING
from zucai.stats_direct import direct_league_id
from zucai.stats_match_identity import WINDOW, groups_from_links
from zucai.stats_schedule import pregame_links
from zucai.stats_scope import LEGACY_DETAIL_LEAGUES

FULL = "开球前采到官方首发"
EMPTY = "接口没给"
LIMIT = "到上限没问"
MISSED = "流程没醒"
ABSENT = "开球前库里没有接口比赛"
CATEGORIES = (FULL, EMPTY, LIMIT, MISSED, FILTERED, ABSENT, UNAPPROVED, UNMATCHED)


def _classify(route, state, at, retained):
    kickoff = instant(route.game.kickoff_utc)
    for name, category in (("complete", FULL), ("asked", EMPTY)):
        stamp = state.get(name, {}).get(route.fixture)
        if stamp and instant(stamp) < min(at, kickoff):
            return category, "同一份回答主客各 11 人" if name == "complete" else "已请求，未采全"
    blocked = state.get("limited", {}).get(route.fixture)
    if blocked:
        return LIMIT, "上限记录点名的首个被挡场次"
    # Other fixtures are attributable only if their entire possible request
    # window lies after the last daily slot and before the Beijing day turns.
    start = kickoff - timedelta(minutes=START_MINUTES)
    end = kickoff - timedelta(minutes=END_MINUTES)
    reached = state.get("cap_reached", {}).get(day_tag(start))
    if reached and instant(reached) <= start < at and day_tag(start) == day_tag(end):
        return LIMIT, "首发窗口全程已达当天上限"
    if not retained:
        return FILTERED, "未保留开售记录或已撤下"
    if route.category:
        return route.category, route.reason
    return MISSED, "有已核验的候选，窗口内无请求记录"


def _unlinked(game, apif):
    if game is None:
        return ABSENT, "清单里没有这场竞彩比赛"
    league = direct_league_id(game.league)
    if league is None:
        return UNAPPROVED, "赛事没有获准的技术采集入口"
    if league in LEGACY_DETAIL_LEAGUES:
        return UNMATCHED, "没有唯一对应的比赛索引"
    # This is evidence of a missing link only. Never turn nearby games into
    # collection candidates without one of the three existing proofs.
    kickoff = instant(game.kickoff_utc)
    if any(abs(when - kickoff) <= WINDOW for when in apif[game.league]):
        return UNMATCHED, "同赛事同时间窗有接口比赛，缺少同场证明"
    return ABSENT, "同赛事开球时间窗内没有接口比赛"


def _review_routes(archive, feed, games, sales, at):
    fixtures = FixtureRoutes(archive, feed, games, at)
    # Most direct fixtures have no connection to these sales. Avoid scanning the
    # full history for each cutoff. Keep both ends of every proof (including
    # competing claims) and both directions of explicit counterpart pointers.
    targets = sales | {games[k].counterpart_id for k in sales & games.keys()}
    for left, right, _ in fixtures.proofs:
        targets.update((left, right))
    fixtures.direct = {
        fixture: key
        for fixture, key in fixtures.direct.items()
        if key in targets or games[key].counterpart_id in sales
    }
    return fixtures


def _window_choices(fixtures, sales, catalog, state, at):
    games = fixtures.games
    windows = defaultdict(set)
    for key in sales & games.keys():
        end = instant(games[key].kickoff_utc) - timedelta(minutes=END_MINUTES)
        windows[min(at, end)].add(key)

    choices = defaultdict(list)
    for cutoff, keys in windows.items():
        retained = sale_ids((row for row in catalog if row["match_id"] in keys), cutoff)
        groups = groups_from_links(games, fixtures.proofs, as_of=cutoff)
        # A later index cannot block a direct route or compete with a timely proof.
        visible, late = {}, []
        for fixture, row in fixtures.index.items():
            if instant(row["captured_utc"]) <= cutoff:
                visible[fixture] = row
            else:
                late.append((row["match_id"], fixture))
        for route in fixtures.resolve(keys, groups, visible):
            for key in route.peers:
                category, reason = _classify(route, state, at, key in retained)
                choices[key].append((category, reason, "直连" if route.direct else "索引"))

        # Use late rows only to explain a missing route, never to establish identity.
        missing = keys - choices.keys()
        if missing and late:
            for peers in pregame_links(games, missing, groups, late).values():
                for key in peers:
                    choices[key].append((ABSENT, "首发窗口结束后才有比赛索引", ""))
    return choices


def classify_sales(archive, feed, catalog, state, at, sales):
    if not sales:
        return {}
    games = read_games(archive, feed)
    # Only the review's in-memory copy rolls finished matches back to scheduled.
    # A cancellation still blocks the route, including on a linked counterpart.
    for game in games.values():
        if game.status == "finished":
            game.status = "scheduled"
    fixtures = _review_routes(archive, feed, games, sales, at)
    choices = _window_choices(fixtures, sales, catalog, state, at)
    apif = defaultdict(list)
    if sales - choices.keys():
        for game in games.values():
            if game.source == "apif":
                apif[game.league].append(instant(game.kickoff_utc))
    records = {
        r["match_id"]: r
        for r in catalog
        if r["match_id"] in sales and instant(r["captured_utc"]) <= at
    }
    results = {}
    for key in sorted(sales):
        game = games.get(key)
        if key in choices:
            category, reason, route_name = min(
                choices[key], key=lambda item: CATEGORIES.index(item[0])
            )
        else:
            category, reason = _unlinked(game, apif)
            route_name = ""
        row = records.get(key, {})
        results[key] = dict(
            match_id=key,
            jc_num=getattr(game, "jc_num", None) or row.get("jc_num"),
            league=getattr(game, "league", None) or row.get("league") or "未知",
            kickoff_utc=getattr(game, "kickoff_utc", None) or row.get("kickoff_utc"),
            route=route_name,
            category=category,
            reason=reason,
        )
    return results


def describe(rows, *, legacy=False):
    counts = Counter(row["category"] for row in rows.values())
    missing = len(rows) - counts[FULL]
    if legacy:
        # Old index-only projections do not contain the team table.
        unmatched = sum(not r["route"] for r in rows.values())
        reasons = (
            f"接口没给 {counts[EMPTY]} 场，流程没跑到 {missing - unmatched - counts[EMPTY]} 场，"
            f"没对上接口比赛 {unmatched} 场"
        )
    else:
        reasons = "，".join(f"{key} {counts[key]} 场" for key in CATEGORIES[1:])
    return (
        f"昨天开售的竞彩比赛共 {len(rows)} 场，开球前采到官方首发 {counts[FULL]} 场，"
        f"没采到 {missing} 场（{reasons}）。"
    )


def report(archive, start, end):
    if end < start:
        raise ValueError("结束日早于开始日")
    feed = json.loads((archive / "feed_manifest.json").read_bytes())
    at = instant(feed["created_utc"])
    state = json.loads(checked(archive, feed, COVERAGE).read_bytes()).get("pregame_lineups")
    if state is None or instant(state["observed_utc"]) > at:
        raise ValueError("该归档没有可核对的赛前官方首发记录")
    catalog = list(_catalog(archive, feed))
    days = {}
    day = start
    while day <= end:
        days[day] = sale_ids(catalog, at, day=day)
        day += timedelta(days=1)
    rows = classify_sales(archive, feed, catalog, state, at, set().union(*days.values()))
    lines = []
    for day, keys in days.items():
        chosen = {k: rows[k] for k in sorted(keys)}
        lines.append(f"{day} 北京日 " + describe(chosen).replace("昨天开售", "当天开售"))
        for league in sorted({row["league"] for row in chosen.values()}):
            group = {k: r for k, r in chosen.items() if r["league"] == league}
            lines.append(f"  {league} " + describe(group).replace("昨天开售", "当天开售"))
            for key, r in group.items():
                if r["category"] == FULL:
                    continue
                kickoff = (
                    instant(r["kickoff_utc"]).astimezone(BEIJING).isoformat()
                    if r["kickoff_utc"]
                    else "未知"
                )
                lines.append(
                    f"    {r['jc_num'] or '编号未知'} {key} {league} {kickoff} "
                    f"{r['category']}（{r['reason']}）"
                )
    return "\n".join(lines)
