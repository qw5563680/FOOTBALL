"""T213: every hand-written name that misses, and every standings halt, reaches the health check."""

import json
from dataclasses import replace
from datetime import date

from test_t185_health_check import PARAMETERS
from test_t185_health_check import _run as run_health_check
from test_train_output_t16 import training_db as training_db
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_check, manual_lists
from zucai.predict.goal_pricing.health_report import changes, render
from zucai.predict.goal_pricing.league_standings import (
    Adjustment,
    LeagueTables,
    LeagueZone,
    read_league_zones,
)
from zucai.predict.goal_pricing.manual_lists import TableCensus, inspect_hand_lists
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues, _Edition
from zucai.predict.seasons import season_bounds

SOURCE = ("https://example.org/ruling",)
ZONE = LeagueZone(3, 4, 1, 1, False, SOURCE)
EAST_WEST = LeagueZone(
    4,
    3,
    1,
    0,
    False,
    SOURCE,
    europe_ceiling=1,
    format="conferences",
    members=(("甲", "乙"), ("丙", "丁")),
)
NAMES = {1: "甲", 2: "乙", 3: "丙", 4: "丁", 9: "apif:team:9"}
CUTOFF = utc("2025-06-01T00:00Z")
NO_RULES = NeutralVenues()
# Six rounds of a three-club double round robin, in kickoff order.
PAIRS = [(1, 2), (2, 3), (3, 1), (2, 1), (3, 2), (1, 3)]


def game(key, league, day, home, away, *, score=(1, 0), known=None, label=None):
    return dict(
        match_id=key,
        league=league,
        home_id=home,
        away_id=away,
        home=NAMES[home],
        away=NAMES[away],
        kickoff_utc=f"{day}T12:00Z",
        available_utc=f"{known or day}T15:00Z",
        home_goals=score[0],
        away_goals=score[1],
        round_name=label,
    )


def season(league, year, pairs=PAIRS, **late):
    return [
        game(
            f"{league}{year}-{i}", league, f"{year}-03-{i:02d}", home, away, known=late.get(f"g{i}")
        )
        for i, (home, away) in enumerate(pairs, 1)
    ]


def result(key, home, away, kickoff, at="2025-04-01T00:00Z", score=(0, 3)):
    return Adjustment(
        "result",
        utc(at),
        SOURCE,
        "裁决",
        match_id=key,
        home=home,
        away=away,
        kickoff_utc=utc(kickoff),
        home_goals=score[0],
        away_goals=score[1],
    )


def points(team, change, at="2025-04-01T00:00Z"):
    return Adjustment("points", utc(at), SOURCE, "裁决", team=team, points=change)


def ruled(*changes_):
    return replace(ZONE, adjustments=tuple(sorted(changes_, key=lambda item: item.effective_utc)))


def section(rows, zones, *, targets=(), venues=NO_RULES, cutoff=CUTOFF):
    # The unchanged builder accepts each example without an error or a log line.
    tables = LeagueTables(rows, zones)
    for row in (*rows, *targets):
        venues.apply(row)
        tables.context(row, "home", cutoff)
    before = json.dumps([rows, list(targets)], sort_keys=True, default=str)
    report = inspect_hand_lists(rows, list(targets), zones, None, venues, cutoff)
    assert json.dumps([rows, list(targets)], sort_keys=True, default=str) == before
    json.dumps(report, allow_nan=False)
    return report


def outcomes(items):
    return [(row["outcome"], row["status"]) for row in items]


def test_every_adjustment_entry_reports_how_it_was_used():
    rows = season("中超", 2025)
    zones = {
        ("中超", "2025"): ruled(
            result("中超2025-1", "甲", "乙", "2025-03-01T12:00Z", at="2025-04-01T00:00Z"),
            result("unknown", "乙", "丙", "2025-03-02T12:00Z", at="2025-04-02T00:00Z"),
            result("fd:forfeit", "乙", "甲", "2025-05-01T12:00Z", at="2025-04-03T00:00Z"),
            points("甲", -3, at="2025-04-04T00:00Z"),
            points("乙", 1, at="2025-07-01T00:00Z"),
        )
    }
    report = section(rows, zones)
    assert outcomes(report["adjustments"]) == [
        ("ruling_by_id", "ok"),
        ("ruling_by_names", "ok"),
        ("added", "ok"),
        ("points_applied", "ok"),
        ("not_effective", "listed"),
    ]
    assert report["problems"] == 0 and not any(report["problem_counts"].values())
    by_names = report["adjustments"][1]
    assert by_names["found"] == dict(match="中超2025-2", home="乙", away="丙", home_id=2, away_id=3)
    assert (report["adjustments"][2]["home_id"], report["adjustments"][2]["away_id"]) == (2, 1)


def test_adjustment_with_swapped_or_renamed_sides_is_a_problem():
    rows = season("中超", 2025)
    for home, away in (("乙", "甲"), ("Jia FC", "乙")):
        zones = {("中超", "2025"): ruled(result("中超2025-1", home, away, "2025-03-01T12:00Z"))}
        report = section(rows, zones)
        (entry,) = report["adjustments"]
        assert (entry["outcome"], entry["status"]) == ("names_differ", "problem")
        assert entry["found"] == dict(
            match="中超2025-1", home="甲", away="乙", home_id=1, away_id=2
        )
        assert report["problems"] == report["problem_counts"]["adjustments"] == 1
        text = "\n".join(render_section(report))
        assert (
            f"清单写的主队 {home}、客队 {away}；库里那场 中超2025-1 是甲（队号 1）对乙（队号 2）"
            in text
        )


def test_adjustment_names_that_miss_are_problems():
    rows = season("中超", 2025) + [
        game("twin", "中超", "2025-03-07", 9, 1),
    ]
    rows[-1]["home"] = "丙"  # Two identities share one name, so 丙 is no longer unique.
    zones = {
        ("中超", "2025"): ruled(
            result("fd:forfeit", "丙", "甲", "2025-05-01T12:00Z"),
            points("Yi United", -6),
        ),
        ("中超", "2024"): ruled(points("甲", -1, at="2024-05-01T00:00Z")),
        ("英超", "2526"): ruled(
            result("fd:late", "甲", "乙", "2025-09-01T12:00Z", at="2025-09-02T00:00Z")
        ),
    }
    report = section(rows, zones)
    assert outcomes(report["adjustments"]) == [
        ("season_empty", "problem"),
        ("name_not_unique", "problem"),
        ("name_not_unique", "problem"),
        ("not_effective", "listed"),
    ]
    assert report["adjustments"][1]["candidates"] == {"丙": [3, 9], "甲": [1]}
    assert report["adjustments"][2]["candidates"] == {"Yi United": []}
    assert report["problems"] == 3
    text = "\n".join(render_section(report))
    assert "本季叫 丙 的队号 3、9" in text and "本季叫 Yi United 的队号 没有" in text


def test_points_for_a_club_outside_the_table_are_a_problem():
    # 乙 plays a fifth game before 丁 appears, so the table stops and never admits 丁.
    rows = season("中超", 2025) + [
        game("extra", "中超", "2025-03-08", 2, 1),
        game("fourth", "中超", "2025-03-09", 4, 3),
    ]
    rows = [row for row in rows if row["match_id"] != "中超2025-6"]
    report = section(rows, {("中超", "2025"): ruled(points("丁", -2))})
    (entry,) = report["adjustments"]
    assert (entry["outcome"], entry["status"], entry["team_id"]) == (
        "team_not_in_table",
        "problem",
        4,
    )
    assert "库里是队号 4" in "\n".join(render_section(report))


def test_conference_list_names_are_checked_both_ways():
    rows = [
        game("mls24-1", "美职", "2024-04-01", 1, 2),
        game("mls24-2", "美职", "2024-04-02", 3, 9),
        game("mls25-1", "美职", "2025-04-01", 1, 2),
    ]
    zones = {("美职", "2024"): EAST_WEST, ("美职", "2025"): EAST_WEST, ("美职", "2026"): EAST_WEST}
    report = section(rows, zones)
    groups = report["conferences"]
    assert groups["seasons"] == 2  # 2026 has not started at the cutoff.
    assert [(r["season"], r["outcome"], r["status"], r["name"]) for r in groups["items"]] == [
        ("2024", "off_list", "problem", "apif:team:9"),
        ("2024", "never_played", "problem", "丁"),
        ("2025", "not_yet_played", "listed", "丙"),
        ("2025", "not_yet_played", "listed", "丁"),
    ]
    off_list = groups["items"][0]
    assert (off_list["match"], off_list["home_id"], off_list["away_id"]) == ("mls24-2", 3, 9)
    assert report["problem_counts"]["conferences"] == 2
    # The halt caused by the unlisted club is counted once more under the standings.
    assert report["league_tables"]["never_formed"] == []
    text = "\n".join(render_section(report))
    assert "比赛 mls24-2（丙（队号 3）对apif:team:9（队号 9））的 apif:team:9" in text
    assert "只列：还没过赛季边界，名单上有还没出现。美职 2025 名单上的 丁" in text


def test_neutral_venue_rules_that_match_nothing_are_problems():
    rows = [
        game("cup-1", "杯赛", "2025-03-01", 1, 2),
        game("cup-2", "杯赛", "2025-05-20", 3, 2),
        game("friendly", "友谊赛", "2025-03-05", 1, 3),
    ]
    targets = [game("target", "友谊赛", "2025-06-03", 2, 3)]

    def edition(name, start, end, *hosts):
        return _Edition(name, date.fromisoformat(start), date.fromisoformat(end), frozenset(hosts))

    def single(league, day, *sides):
        return league, date.fromisoformat(day), frozenset(sides)

    venues = NeutralVenues(
        {
            "杯赛": (
                edition("2025春", "2025-02-20", "2025-03-10", "甲", "Ding FC"),
                edition("2025夏", "2025-05-15", "2025-06-30", "丙", "丁"),
                edition("2026", "2026-01-01", "2026-02-01", "甲"),
            ),
            "世界杯": (edition("2025", "2025-01-01", "2025-01-31", "甲"),),
        },
        frozenset(
            {
                single("友谊赛", "2025-03-05", "甲", "丙"),
                single(None, "2025-06-03", "乙", "丙"),
                single("友谊赛", "2025-03-06", "甲", "丙"),
                single("友谊赛", "2025-06-09", "甲", "乙"),
            }
        ),
    )
    report = section(rows, {}, targets=targets, venues=venues)
    found = [
        (row.get("edition") or row["date_beijing"], row.get("name"), row["outcome"], row["status"])
        for row in report["venues"]["items"]
    ]
    assert found == [
        ("2025", None, "league_absent", "problem"),
        ("2025春", "Ding FC", "host_absent", "problem"),
        ("2025春", "甲", "host_seen", "ok"),
        ("2025夏", "丁", "host_pending", "listed"),
        ("2025夏", "丙", "host_seen", "ok"),
        ("2026", None, "not_started", "listed"),
        ("2025-03-05", None, "fixture_matched", "ok"),
        ("2025-03-06", None, "fixture_absent", "problem"),
        ("2025-06-03", None, "fixture_matched", "ok"),
        ("2025-06-09", None, "fixture_pending", "listed"),
    ]
    assert (report["venues"]["editions"], report["venues"]["fixtures"]) == (4, 4)
    assert report["problems"] == report["problem_counts"]["venues"] == 3
    text = "\n".join(render_section(report))
    assert "要处理：届次已结束，东道主在这届这项赛事的比赛里一次也没出现。杯赛 2025春" in text
    assert "不限赛事 2025-06-03 丙对乙" in text or "不限赛事 2025-06-03 乙对丙" in text


def test_standings_halts_and_never_formed_tables_are_listed():
    # The last regular result arrives after a playoff game, so the table stops and recovers.
    recovered = season("中超", 2025, g6="2025-03-20") + [
        game("playoff", "中超", "2025-03-10", 1, 2),
    ]
    # A fourth identity stops the next season for good.
    halted = season("中超", 2024)[:3] + [game("stray", "中超", "2024-03-04", 9, 1)]
    # Four identities from the second game on: no table was ever formed.
    never = [
        game("e1", "英超", "2024-09-01", 1, 2),
        game("e2", "英超", "2024-09-02", 3, 9),
        game("e3", "英超", "2024-09-03", 1, 3),
        game("e4", "英超", "2024-09-04", 1, 9),
    ]
    # Too early to judge: nobody has played three games.
    early = [game("f1", "法甲", "2024-09-01", 1, 2), game("f2", "法甲", "2024-09-02", 1, 3)]
    # Three of four clubs appear and nothing fails, yet the table is never complete.
    short = season("意甲", 2025)
    zones = {
        ("中超", "2025"): ZONE,
        ("中超", "2024"): ZONE,
        ("英超", "2425"): ZONE,
        ("法甲", "2425"): replace(ZONE, teams=4, rounds=6),
        ("意甲", "2425"): replace(ZONE, teams=4, rounds=6),
    }
    rows = recovered + halted + never + early + short
    report = section(rows, zones)
    tables = report["league_tables"]
    assert tables["seasons"] == 5
    assert tables["stops"] == [
        dict(
            league="中超",
            season="2024",
            at="2024-03-04T15:00:00+00:00",
            match="stray",
            reason="球队数超限",
            restored=None,
            home="apif:team:9",
            away="甲",
            home_id=9,
            away_id=1,
        ),
        dict(
            league="中超",
            season="2025",
            at="2025-03-10T15:00:00+00:00",
            match="playoff",
            reason="球队场数超限",
            restored="2025-03-20T15:00:00+00:00",
            home="甲",
            away="乙",
            home_id=1,
            away_id=2,
        ),
    ]
    assert tables["never_formed"] == [
        dict(
            league="意甲",
            season="2425",
            actual_teams=3,
            expected_teams=4,
            most_played=4,
            match=None,
            reason="出现的球队数与配置不符",
        ),
        dict(
            league="英超",
            season="2425",
            actual_teams=4,
            expected_teams=3,
            most_played=3,
            match="e2",
            reason="球队数超限",
            home="丙",
            away="apif:team:9",
            home_id=3,
            away_id=9,
        ),
    ]
    assert report["problems"] == report["problem_counts"]["league_tables"] == 4
    # Same count as the offline census of the same rows.
    census = TableCensus(rows, zones, cutoff=CUTOFF)
    assert sum(len(d["stops"]) for d in census.details.values()) == len(tables["stops"])
    text = "\n".join(render_section(report))
    assert (
        "| 中超 | 2024 | 2024-03-04T15:00:00+00:00 | stray apif:team:9（队号 9）对甲（队号 1）"
        in text
    )
    assert (
        "| 球队场数超限 | 2025-03-20T15:00:00+00:00 |" in text and "| 球队数超限 | 没恢复 |" in text
    )
    assert "| 英超 | 2425 | 4 / 3 | e2 丙（队号 3）对apif:team:9（队号 9） | 球队数超限 |" in text
    assert "| 意甲 | 2425 | 3 / 4 | — | 出现的球队数与配置不符 |" in text


def render_section(report):
    from zucai.predict.goal_pricing.health_report import _hand_lists

    return _hand_lists(report)


# Offline census of a fixed example, produced by the class as it stood in the T193 test file
# on main 1480f955 before the move. The command prints exactly these fields.
MOVED = {
    "中超 2024": {
        "played": {"1": 3, "2": 2, "3": 2, "9": 1},
        "details": {
            "timestamps": 4,
            "valid": 2,
            "stops": [{"at": "2024-03-04T15:00:00+00:00", "failure": ["stray", "球队数超限"]}],
            "skipped": [],
            "split": {},
            "announcements": [],
            "adjustments": [],
            "off_list": [],
        },
    },
    "中超 2025": {
        "played": {"1": 4, "2": 4, "3": 4},
        "details": {
            "timestamps": 7,
            "valid": 5,
            "stops": [
                {
                    "at": "2025-03-10T15:00:00+00:00",
                    "failure": ["playoff", "球队场数超限"],
                    "restored": "2025-03-20T15:00:00+00:00",
                }
            ],
            "skipped": ["playoff"],
            "split": {},
            "announcements": [
                {"at": "2025-04-01T00:00:00+00:00", "valid": True},
                {"at": "2025-04-04T00:00:00+00:00", "valid": True},
            ],
            "adjustments": [
                {
                    "match_id": "中超2025-1",
                    "action": "改判",
                    "source": "中超2025-1",
                    "kickoff": "2025-03-01T12:00:00+00:00",
                    "score": [1, 0],
                    "teams": [1, 2],
                    "effective_utc": "2025-04-01T00:00:00+00:00",
                },
                {
                    "team": "甲",
                    "team_id": 1,
                    "points": -3,
                    "effective_utc": "2025-04-04T00:00:00+00:00",
                    "in_table": True,
                },
                {"action": "未生效", "effective_utc": "2025-07-01T00:00:00+00:00", "note": "裁决"},
            ],
            "off_list": [],
        },
    },
    "美职 2024": {
        "played": {"1": 1, "2": 1, "3": 1, "9": 1},
        "details": {
            "timestamps": 2,
            "valid": 0,
            "stops": [],
            "skipped": [],
            "split": {},
            "announcements": [],
            "adjustments": [],
            "off_list": [["mls24-2", "apif:team:9"]],
        },
    },
}


def moved_example():
    rows = (
        season("中超", 2025, g6="2025-03-20")
        + [game("playoff", "中超", "2025-03-10", 1, 2)]
        + season("中超", 2024)[:3]
        + [game("stray", "中超", "2024-03-04", 9, 1)]
        + [game("mls24-1", "美职", "2024-04-01", 1, 2), game("mls24-2", "美职", "2024-04-02", 3, 9)]
    )
    zones = {
        ("中超", "2025"): ruled(
            result("中超2025-1", "甲", "乙", "2025-03-01T12:00Z"),
            points("甲", -3, at="2025-04-04T00:00Z"),
            points("乙", 1, at="2025-07-01T00:00Z"),
        ),
        ("中超", "2024"): ZONE,
        ("美职", "2024"): EAST_WEST,
    }
    return rows, zones


def test_moved_census_keeps_the_offline_command_fields():
    rows, zones = moved_example()
    census = TableCensus(rows, zones, cutoff=CUTOFF)
    found = {
        " ".join(key): dict(
            played={str(team): n for team, n in sorted(census.played[key].items())},
            details=census.details[key],
        )
        for key in sorted(zones)
    }
    assert json.loads(json.dumps(found, ensure_ascii=False)) == MOVED


def test_compare_labels_every_new_number_in_chinese():
    rows, zones = moved_example()
    zones[("中超", "2023")] = ruled(points("甲", -1, at="2023-05-01T00:00Z"))
    report = section(rows, zones)
    assert report["problems"] == 5
    table = changes({"schema_version": 1}, {"schema_version": 1, "hand_lists": report})
    assert "| 手写名单与积分榜 / 要处理条数 | — | 5 |" in table
    assert "| 手写名单与积分榜 / 各项要处理条数 / 积分榜 | — | 2 |" in table
    assert not any(char.isascii() and char.isalpha() for char in table)


def test_health_check_adds_section_nine_and_keeps_the_rest(training_db, tmp_path, monkeypatch):
    batch = dict(
        batch_id="t213", as_of_utc="2026-10-24T00:00Z", predictions=[{"match_id": "fd:t16-9"}]
    )
    after = run_health_check(training_db, tmp_path / "after", batch=batch)
    report = (tmp_path / "after/health.md").read_text(encoding="utf-8")
    lists = after["hand_lists"]
    # The archive holds one unfinished season of one league: no ruling finds its season, and
    # no name of a finished conference season ever played.
    zones = read_league_zones()
    cutoff = utc(batch["as_of_utc"])
    assert len(lists["adjustments"]) == sum(len(zone.adjustments) for zone in zones.values())
    assert {row["outcome"] for row in lists["adjustments"]} == {"season_empty"}
    finished = sum(
        zone.teams
        for key, zone in zones.items()
        if zone.members and season_bounds(key[1], key[0])[1] <= cutoff
    )
    assert finished and lists["problem_counts"] == dict(
        adjustments=len(lists["adjustments"]), conferences=finished, venues=0, league_tables=1
    )
    assert lists["problems"] == len(lists["adjustments"]) + finished + 1
    # Four clubs of twenty have played, some three times, and no table was ever formed.
    (never,) = lists["league_tables"]["never_formed"]
    assert (never["league"], never["season"]) == ("英超", "2627")
    assert (never["actual_teams"], never["expected_teams"]) == (4, 20)
    assert f"| 英超 | 2627 | 4 / 20 | {never['match']} " in report
    top = report.split("## 1 读取清单")[0]
    assert f"**手写名单和积分榜要处理 {lists['problems']} 条，请检查第 9 项。**" in top
    assert "## 9 手写名单与积分榜" in report.split("## 8 每天与回放路径")[1]
    assert after["resources"]["seconds"]["hand_lists"] >= 0
    assert "手写名单与积分榜" in report.split("## 7 资源")[1].split("## 8")[0]

    # The same run with the previous table class and no section: every other number is equal.
    with monkeypatch.context() as old:
        old.setattr(
            manual_lists,
            "TableCensus",
            lambda rows, zones, rounds, cutoff: LeagueTables(rows, zones, rounds),
        )
        old.setattr(manual_lists, "inspect_hand_lists", lambda *_, **__: None)
        folder = tmp_path / "before"
        (folder / "batch").mkdir(parents=True)
        (folder / "batch/forecast.json").write_text(json.dumps(batch), encoding="utf-8")
        before = health_check.inspect_inputs(training_db, folder / "batch", PARAMETERS, paths=False)
    before = json.loads(json.dumps(before, sort_keys=True, ensure_ascii=False, default=str))
    assert before.pop("hand_lists") is None
    for document in (before, after):
        document.pop("resources")
    after.pop("hand_lists")
    assert before == after

    clean = dict(json.loads((tmp_path / "after/health.json").read_bytes()))
    clean["hand_lists"] = inspect_hand_lists([], [], {}, None, NO_RULES, CUTOFF)
    assert clean["hand_lists"]["problems"] == 0
    top = render(clean).split("## 1 读取清单")[0]
    assert "手写名单和积分榜：没有要处理的。" in top and "请检查第 9 项" not in top
