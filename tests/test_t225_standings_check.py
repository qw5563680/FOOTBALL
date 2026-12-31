"""合成榜单和时间点，覆盖 T225-1 的逐行抵扣与体检边界。"""

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest

from zucai.predict.base import utc
from zucai.predict.goal_pricing import manual_lists
from zucai.predict.goal_pricing import standings_check as check
from zucai.predict.goal_pricing.league_standings import _Club
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues

AT = utc("2026-06-20T12:00Z")
KEY = ("中超", "2026")
A = (3, 9, 6, 0)
B = (3, 0, 0, 6)
C = (2, 6, 4, 0)
D = (2, 0, 0, 4)


def page(*rows, at=AT):
    teams = [
        dict(
            team_id=i,
            name=f"合成{i}",
            played=n,
            points=p,
            goals_for=f,
            goals_against=a,
            update="2026-05-01T00:00Z",
        )
        for i, (n, p, f, a) in enumerate(rows, 1)
    ]
    return dict(
        league=KEY[0],
        season=KEY[1],
        tables=[dict(teams=teams)] if teams else [],
        fetched_utc=at.isoformat(),
    )


def census(*history, most=0):
    stamps = [(AT + timedelta(days=n), 1) for n, _ in history]
    tables = [tuple(_Club(i, *r) for i, r in enumerate(rows, 101)) or None for _, rows in history]
    return SimpleNamespace(
        _checkpoints={KEY: (stamps, tables)},
        cutoff=AT + timedelta(days=60),
        zones={KEY: SimpleNamespace(teams=2)},
        played={KEY: {101: most}},
    )


def compare(official, *history, **options):
    return check.compare_season(
        official,
        census(*history, most=options.pop("most", 0)),
        {101: "甲队", 102: "乙队"},
        {("中超", 1): "甲队"},
        **options,
    )


def test_match_numbers_only_keep_longest_group_and_names():
    p = page(B, A)
    p["tables"].insert(0, page(C, D)["tables"][0])
    assert compare(p, (0, [A, B]))["outcome"] == "一样"
    points = compare(page((3, 6, 6, 0), B), (0, [A, B]))
    assert points["outcome"] == "只差积分"
    assert points["official"][0]["team_id"] == 1 and points["official"][0]["local_name"] == "甲队"
    assert points["ours"][0]["name"] == "甲队" and points["point_differences"] == [-3]
    wrong = compare(page(A, (3, 0, 0, 5)), (0, [A, B]))
    assert wrong["outcome"] == "进失球也差"
    assert wrong["official"][0]["local_name"] == "没认出"
    assert wrong["ours"][0]["team_id"] == 102


def test_gate_and_first_weeks():
    assert compare(page(A), (0, [A, B]))["outcome"] == "官方表不是这一季的"
    bad = page(A, B)
    bad["tables"][0]["teams"][0]["update"] = "2027-01-01T00:00Z"
    assert compare(bad, (-2, [A, B]), (-1, []))["outcome"] == "官方表不是这一季的"
    assert compare(page(A, B), (-2, [A, B]), (-1, []))["outcome"] == "咱们的表停了"
    assert compare(page(A, B), (-2, [A, B]), (-1, []), (0, [A, B]))["outcome"] == "一样"
    assert compare(page(A, B), most=3)["outcome"] == "咱们的表停了"
    assert compare(page(A, B), most=2)["outcome"] == "还没成表"
    assert compare(page())["outcome"] == "还没开踢"
    assert compare(page((0, 0, 0, 0)))["outcome"] == "还没开踢"
    assert compare(page(), most=1)["outcome"] != "还没开踢"


def test_lag_uses_snapshot_in_force_at_left_edge_and_exact_one_to_one_assignment():
    assert compare(page(A, D), (-20, [C, D]), (-1, [A, B]))["outcome"] == "一样"
    assert compare(page(C, D), (-20, [C, D]), (-8, [A, B]))["outcome"] == "进失球也差"
    # Both clubs had C, only the first had D. Greedy matching cannot recover this case.
    assert compare(page(C, D), (-5, [D, C]), (-2, [C, C]), (0, [A, B]))["outcome"] == "一样"
    assert compare(page(C, C), (-5, [C, D]), (0, [A, B]))["outcome"] != "一样"
    assert (
        compare(page(C, D), (-10, [C, D]), (-2, [A, B]), (10, [(4, 12, 8, 0), (4, 0, 0, 8)]))[
            "outcome"
        ]
        == "一样"
    )


def test_lead_remembers_the_exact_unmatched_rows_not_just_club_or_played_count():
    past = compare(page(A, B), (-1, [C, D]))
    assert past["outcome"] == "官方多 1 场，等下周"
    assert {(r["team_id"], r["points"]) for r in past["waiting"]} == {(1, 9), (2, 0)}
    assert (
        compare(page(A, B, at=AT + timedelta(days=5)), (-1, [C, D]), previous=past)["outcome"]
        == past["outcome"]
    )
    later = page(A, B, at=AT + timedelta(days=6))
    other = [(3, 7, 6, 0), (3, 1, 0, 6)]
    assert (
        compare(later, (-1, [C, D]), (1, other), (4, [C, D]), previous=past)["outcome"]
        == "进失球也差"
    )
    # A later table contained the old figures, with opposite names. This is a new lag.
    again = page((5, 15, 10, 0), (5, 0, 0, 10), at=AT + timedelta(days=7))
    assert (
        compare(again, (-1, [C, D]), (1, [B, A]), (4, other), previous=past)["outcome"]
        == "官方多 2 场，等下周"
    )
    # The missing game came in later with its own, earlier clock. Another one is late now.
    late = page((4, 12, 8, 0), (4, 0, 0, 8), at=AT + timedelta(days=7))
    assert (
        compare(late, (-1, [C, D]), (-0.5, [A, B]), previous=past)["outcome"]
        == "官方多 1 场，等下周"
    )
    # One that was already in the older table does not count as having come in since.
    assert (
        compare(late, (-2, [A, B]), (-1, [C, D]), (4, other), previous=past)["outcome"]
        == "进失球也差"
    )
    for t in later["tables"][0]["teams"]:
        t["team_id"] += 7
    assert compare(later, (-1, [C, D]), previous=past)["outcome"] == past["outcome"]


@pytest.mark.parametrize(
    "kind,team_ids,fixture",
    [
        ("官方给的不是这一季的表", [], page(A)),
        ("官方的表自己有错", [2], page(A, (3, 0, 0, 5))),
    ],
)
def test_exceptions_cover_the_actual_residual_and_expired_are_reported(kind, team_ids, fixture):
    item = dict(
        league=KEY[0],
        season=KEY[1],
        kind=kind,
        team_ids=team_ids,
        note="合成说明",
        evidence=["合成出处"],
    )
    doc = check.compare_all([fixture], census((0, [A, B])), {}, {}, exceptions=[item])
    assert doc["seasons"][0]["outcome"] == "已查清"
    assert doc["seasons"][0]["exception"] == item and doc["problems"] == 0
    old = check.compare_all([page(A, B)], census((0, [A, B])), {}, {}, exceptions=[item])
    assert old["unused"] == [item] and old["problems"] == 1
    diff = check.compare_all(
        [page((3, 1, 2, 0), B)], census((0, [A, B])), {}, {}, exceptions=[item]
    )
    assert diff["unused"] == [item] and diff["seasons"][0]["outcome"] == "进失球也差"


def test_original_six_keys_and_classifications_are_frozen():
    lists = manual_lists.inspect_hand_lists([], [], {}, {}, NeutralVenues.read(), AT)
    keys = {"adjustments", "conferences", "venues", "league_tables"}
    assert lists.keys() == keys | {"problems", "problem_counts"}
    assert lists["problem_counts"].keys() == keys
    assert lists["problems"] == sum(lists["problem_counts"].values())
    frozen = {
        "ok": {
            "playoff_by_id",
            "playoff_by_names",
            "ruling_by_id",
            "ruling_by_names",
            "added",
            "points_applied",
            "host_seen",
            "fixture_matched",
        },
        "listed": {
            "playoff_pending",
            "not_effective",
            "not_yet_played",
            "host_pending",
            "not_started",
            "fixture_pending",
        },
        "problem": {
            "playoff_missing",
            "playoff_short",
            "season_empty",
            "name_not_unique",
            "names_differ",
            "team_not_in_table",
            "off_list",
            "never_played",
            "league_absent",
            "host_absent",
            "fixture_absent",
        },
    }
    for group, names in frozen.items():
        for name in names:
            assert manual_lists.OUTCOMES[name][0] == group


def test_probe_timestamp_and_latest_update_win_regardless_of_argument_order(tmp_path):
    probe = page(A, B)
    del probe["fetched_utc"]
    probe["member"] = "api-football/2026-06-02/standings_004950906856Z_abcd.json"
    newer = page(C, D)
    newer["tables"][0]["teams"][0]["update"] = "2026-06-02T00:00Z"
    paths = [tmp_path / "probe.json", tmp_path / "weekly.json"]
    for path, row in zip(paths, [probe, newer], strict=True):
        path.write_text(json.dumps(dict(seasons=[row])))
    assert check.read_pages(paths[:1])[0]["fetched_utc"].startswith("2026-06-02T00:49:50.906856")
    for order in (paths, paths[::-1]):
        assert check.read_pages(order) == [newer]


def test_labels_use_scoped_or_general_aliases_and_ignore_ambiguous_ones():
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE teams(id INT, name TEXT, aliases TEXT)")
        db.executemany(
            "INSERT INTO teams VALUES(?,?,?)",
            [
                (101, "合成甲", json.dumps(["apif:中超:team:1", "apif:team:3"])),
                (102, "合成乙", json.dumps(["apif:team:2", "apif:team:3"])),
            ],
        )
        names, labels = check.club_labels(db)
        assert labels == {("中超", 1): "合成甲", (None, 2): "合成乙"}
        res = check.compare_season(page(C, D), census((0, [A, B])), names, labels)
        assert {r["local_name"] for r in res["official"]} == {"合成甲", "合成乙"}


def test_partial_week_does_not_erase_first_sighting_or_repeat_a_stop():
    past = compare(page(A, B), (-1, [C, D]))
    missing = compare(dict(page(), outcome="failed", reason="合成失败"), previous=past)
    assert missing["waiting"] == past["waiting"]
    later = page(A, B, at=AT + timedelta(days=7))
    assert compare(later, (-1, [C, D]), previous=missing)["outcome"] == "进失球也差"
    stopped = census((-2, [A, B]), (-1, []))
    assert check.compare_all([page(A, B)], stopped, {}, {}, exceptions=[])["problems"] == 0
