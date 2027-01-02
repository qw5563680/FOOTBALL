"""T229: synthetic league fixtures, never a live schedule."""

from dataclasses import replace

import pytest

from test_t196_rules import BASE, POINTS, RESULT, SPLIT, read
from test_t196_standings import GAMES, KEY, match
from test_t213_hand_lists import ZONE, game, render_section, season, section
from zucai.predict.base import utc
from zucai.predict.goal_pricing import manual_lists
from zucai.predict.goal_pricing.league_standings import Adjustment, LeagueTables
from zucai.predict.goal_pricing.manual_lists import TableCensus
from zucai.predict.seasons import season_bounds


def playoff(row, **overrides):
    return (
        dict(
            league=KEY[0],
            season=KEY[1],
            kind="playoff",
            evidence=["https://example.org/playoff"],
            note="合成附加赛",
            match_id=row["match_id"],
            home=row["home"],
            away=row["away"],
            kickoff_utc=row["kickoff_utc"],
        )
        | overrides
    )


def test_playoff_schema_and_no_duplicate_or_conflicting_id(tmp_path):
    entry = playoff(GAMES[0])
    assert read(tmp_path, BASE, [entry]).adjustments[0].effective_utc is None
    for field in entry:
        with pytest.raises(ValueError):
            read(tmp_path, BASE, [POINTS, {k: v for k, v in entry.items() if k != field}])
    for bad in (
        dict(unknown="x"),
        dict(effective_utc=RESULT["effective_utc"]),
        dict(home_goals=1, away_goals=0),
        dict(away=entry["home"]),
        dict(evidence=["http://example.org"]),
        dict(kickoff_utc="2026-09-01T12:00+09:00"),
        dict(kind="cancel"),
        dict(league="未配表"),
        dict(note=" "),
    ):
        with pytest.raises(ValueError):
            read(tmp_path, BASE, [POINTS, entry | bad])
    for pair in ([entry, entry], [entry, RESULT], [RESULT, entry]):
        with pytest.raises(ValueError, match="附加赛编号重复或与改判冲突"):
            read(tmp_path, BASE, pair)


def snapshots(tables, at):
    clocks, states = tables._checkpoints[KEY]
    return next((s for t, s in reversed(list(zip(clocks, states, strict=True))) if t <= at), None)


def assert_same_tables(left, right):
    for clock in set(left._checkpoints[KEY][0]) | set(right._checkpoints[KEY][0]):
        assert snapshots(left, clock) == snapshots(right, clock)


@pytest.mark.parametrize("kind", [BASE, SPLIT])
def test_outside_playoff_does_not_halt_or_change_any_table(tmp_path, kind):
    extra = dict(match(7, 5, 6), kickoff_utc="2026-09-03T09:00Z", available_utc="2026-09-03T11:00Z")
    raw = {KEY: read(tmp_path, kind)}
    broken = TableCensus([*GAMES, extra], raw)
    [stop] = broken.details[KEY]["stops"]
    assert stop["failure"] == (extra["match_id"], "球队数超限")
    zone = read(tmp_path, kind, [playoff(extra)])
    fixed = TableCensus([*GAMES, extra], {KEY: zone})
    assert_same_tables(fixed, LeagueTables(GAMES, raw))
    assert not fixed.details[KEY]["stops"] and not fixed.details[KEY]["skipped"]
    assert fixed.played[KEY] == {1: 3, 2: 3, 3: 3, 4: 3}
    assert fixed.context(extra, "home", extra["kickoff_utc"]) is None
    assert fixed.details[KEY]["adjustments"] == [
        dict(
            match_id="m7",
            action="不进表",
            source="m7",
            kickoff=utc(extra["kickoff_utc"]).isoformat(),
            score=[1, 0],
            teams=[5, 6],
        )
    ]


@pytest.mark.parametrize("by_id", [True, False])
def test_hidden_game_and_duplicate_are_not_targets_even_before_the_result(tmp_path, by_id):
    target = GAMES[2]
    other = dict(target, match_id="also", available_utc="2026-09-04T16:00Z")
    change = playoff(target) if by_id else playoff(target, match_id="old-id")
    zone = read(tmp_path, BASE, [change])
    clean = LeagueTables(GAMES[:2], {KEY: read(tmp_path, BASE)})
    for rows in (GAMES[:2], [*GAMES[:3], other]):
        tables = TableCensus(rows, {KEY: zone})
        assert_same_tables(tables, clean)
        assert tables.played[KEY] == {1: 1, 2: 1, 3: 1, 4: 1}
        for side in ("home", "away"):
            for row in (target, other):
                assert clean.context(row, side, row["kickoff_utc"])
                assert tables.context(row, side, row["kickoff_utc"]) is None
            assert tables.context(GAMES[4], side, GAMES[4]["kickoff_utc"]) == clean.context(
                GAMES[4], side, GAMES[4]["kickoff_utc"]
            )


def test_missing_playoff_is_never_inserted_and_names_must_be_unique(tmp_path):
    target = GAMES[2]
    wrong = playoff(target, match_id="old-id", kickoff_utc="2026-09-03T13:00Z")
    raw = {KEY: read(tmp_path, BASE)}
    missing = TableCensus(GAMES, {KEY: read(tmp_path, BASE, [wrong])})
    assert_same_tables(missing, LeagueTables(GAMES, raw))
    assert missing.details[KEY]["adjustments"][0]["action"] == "没找到"
    assert missing.context(target, "home", target["kickoff_utc"])
    fallback = read(tmp_path, BASE, [playoff(target, match_id="old-id")])
    rows = [GAMES[0], dict(GAMES[1], home="A"), target]
    ambiguous = TableCensus(rows, {KEY: fallback})
    assert_same_tables(ambiguous, LeagueTables(rows, raw))
    assert ambiguous.context(target, "home", target["kickoff_utc"])
    # A name collision first visible after kickoff cannot affect the earlier target.
    late = dict(GAMES[3], home="A")
    earlier = LeagueTables([*GAMES[:3], late], {KEY: fallback})
    assert earlier.context(target, "home", target["kickoff_utc"]) is None


def test_finished_game_no_longer_appears_in_skipped(tmp_path):
    extra = match(7, 1, 2)
    rows = [*GAMES, extra]
    raw = TableCensus(rows, {KEY: read(tmp_path, BASE)})
    zone = read(tmp_path, BASE, [POINTS, playoff(extra)])
    before_points = utc("2026-09-08T11:00Z")
    fixed = TableCensus(rows, {KEY: zone}, cutoff=before_points)
    assert raw.details[KEY]["skipped"] == ["m7"]
    assert not fixed.details[KEY]["skipped"]
    assert [item["action"] for item in fixed.details[KEY]["adjustments"]] == ["不进表", "未生效"]
    assert fixed.played == raw.played
    assert_same_tables(TableCensus(rows, {KEY: read(tmp_path, BASE, [playoff(extra)])}), raw)


SEASON = ("中超", "2025")
BOUNDARY = season_bounds(SEASON[1], SEASON[0])[1]
ROWS = season(*SEASON)
EXTRA = game("extra", "中超", "2025-03-08", 1, 4)
# The provider's own copy arrives later. Its round alone keeps it out of the table.
LABELLED = dict(EXTRA, match_id="late", round_name="Relegation Round")
# A second club of the same name: the rule finds nobody, and the game stays in the table.
TWIN = dict(ROWS[1], match_id="twin", home_id=9, home=EXTRA["home"])


def with_rule(row, **override):
    rule = Adjustment(
        "playoff",
        None,
        ("https://example.org",),
        "合成",
        match_id=row["match_id"],
        home=row["home"],
        away=row["away"],
        kickoff_utc=utc(row["kickoff_utc"]),
    )
    return {SEASON: replace(ZONE, adjustments=(replace(rule, **override),))}


@pytest.mark.parametrize(
    ("rows", "zones", "cutoff", "outcome", "status"),
    [
        ([*ROWS, EXTRA], with_rule(EXTRA), BOUNDARY, "playoff_by_id", "ok"),
        ([*ROWS, EXTRA], with_rule(EXTRA, match_id="old"), BOUNDARY, "playoff_by_names", "ok"),
        (ROWS, with_rule(EXTRA), utc("2025-10-01T00:00Z"), "playoff_pending", "listed"),
        (ROWS, with_rule(EXTRA), BOUNDARY, "playoff_missing", "problem"),
        (ROWS, with_rule(ROWS[2]), BOUNDARY, "playoff_short", "problem"),
        (ROWS, with_rule(ROWS[2]), utc("2025-03-10T00:00Z"), "playoff_by_id", "ok"),
        ([*ROWS, EXTRA], with_rule(EXTRA, home="错名"), BOUNDARY, "names_differ", "problem"),
        ([], with_rule(EXTRA), BOUNDARY, "season_empty", "problem"),
        ([*ROWS, LABELLED], with_rule(EXTRA), BOUNDARY, "playoff_by_round", "ok"),
        ([*ROWS, LABELLED], with_rule(LABELLED, home="错名"), BOUNDARY, "playoff_by_round", "ok"),
        ([*ROWS, LABELLED], with_rule(EXTRA, home="错名"), BOUNDARY, "playoff_missing", "problem"),
        (
            [*ROWS, TWIN, dict(EXTRA, match_id="late")],
            with_rule(EXTRA),
            BOUNDARY,
            "playoff_missing",
            "problem",
        ),
        # At the very moment of its result it is not known yet.
        (
            [*ROWS, LABELLED],
            with_rule(EXTRA),
            utc(EXTRA["available_utc"]),
            "playoff_pending",
            "listed",
        ),
    ],
)
def test_playoff_health_report(rows, zones, cutoff, outcome, status):
    report = section(rows, zones, cutoff=cutoff)
    [entry] = report["adjustments"]
    assert (entry["outcome"], entry["status"]) == (outcome, status)
    assert "effective_utc" not in entry
    assert report["problem_counts"]["adjustments"] == int(status == "problem")
    text = "\n".join(render_section(report))
    assert "附加赛不进表" in text and "不适用" in text
    assert manual_lists.OUTCOMES[outcome][1] in text


def test_round_kept_beside_the_row_says_the_same_and_leaves_the_table_alone():
    rows, zones = [*ROWS, dict(LABELLED, round_name=None)], with_rule(EXTRA)
    census = TableCensus(iter(rows), zones, {"late": "Relegation Round"}, cutoff=BOUNDARY)
    [entry] = census.notes[SEASON]["rulings"]
    assert (entry["outcome"], entry["match"]) == ("playoff_by_round", "extra")
    assert census.played == TableCensus(ROWS, {SEASON: ZONE}, cutoff=BOUNDARY).played
    # Without any round the rule itself is still needed.
    [entry] = TableCensus(rows, zones, cutoff=BOUNDARY).notes[SEASON]["rulings"]
    assert entry["outcome"] == "playoff_by_names"


def test_playoff_self_check_rejects_a_different_audit_decision(monkeypatch):
    adjust = manual_lists._adjust

    def incorrect(games, changes, aliases, audit=None):
        result = adjust(games, changes, aliases, audit)
        if audit:
            audit[0]["action"] = "没找到"
        return result

    monkeypatch.setattr(manual_lists, "_adjust", incorrect)
    with pytest.raises(ValueError, match="附加赛的自查与建表不一致"):
        section([*ROWS, EXTRA], with_rule(EXTRA), cutoff=BOUNDARY)
