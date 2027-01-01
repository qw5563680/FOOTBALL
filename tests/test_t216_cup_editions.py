"""T216-2: cup progress follows the stored edition, and a match already called off is not next."""

import pytest
from sqlalchemy import create_engine, text, update
from sqlalchemy.orm import Session

from zucai.models import Base, Match, MatchRound, Result, Team
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.known_schedule import CupResultHistory, MotivationSchedule
from zucai.predict.goal_pricing.t164_context import DailySchedule

ME, OTHER, THIRD, FOURTH = 1, 2, 3, 4


def tie(day, home, away, stage, season=None, *, cup="挪威杯", **changes):
    row = dict(
        match_id=f"{cup}:{day}:{home}",
        source="apif",
        league=cup,
        kickoff_utc=f"{day}T12:00Z",
        available_utc=f"{day}T15:00Z",
        home_id=home,
        away_id=away,
        round_name=stage,
        season=season,
    )
    return {**row, **changes}


def progress(games, day, *, league="挪超", kind="domestic_cup", full=True, cut=False):
    """What is known on a league day of ME, before that day's kickoff."""
    row = tie(day, ME, 9, "Regular Season - 20", cup=league)
    schedule = MotivationSchedule([*games, row], {}, full_profile=full)
    if cut:
        schedule = schedule.truncated(row["kickoff_utc"])
    return CupResultHistory(games, schedule).context(row, "home", row["kickoff_utc"])[kind]


# Norway: the 2025 final was played in December, the 2026 cup had begun in August.
OUT_2025 = [
    tie("2025-06-18", OTHER, ME, "Round of 16", 2025),
    tie("2025-09-24", OTHER, THIRD, "Semi-finals", 2025),
]
IN_2026 = [
    tie("2025-08-27", 5, ME, "2nd Round", 2026),
    tie("2026-03-08", ME, 6, "Round of 16", 2026),
]
OUT_2026 = [
    tie("2025-08-27", 5, ME, "2nd Round", 2026),
    tie("2025-09-25", 5, 6, "3rd Round", 2026),
]


@pytest.mark.parametrize(
    "games, day, expected",
    [
        (OUT_2025, "2025-10-05", 0),
        ([*OUT_2025, *OUT_2026], "2025-10-05", 0),
        # Still in the new one: the draw for March is known, its date lies in the next year.
        ([*OUT_2025, *IN_2026], "2025-10-05", 1),
        # The new year changes nothing about who is left in the edition that is running.
        ([*OUT_2025, *OUT_2026, tie("2026-03-08", 5, 6, "Round of 16", 2026)], "2026-04-05", 0),
        # Nothing of 2026 was played yet: the edition of that number is the one to look at.
        (OUT_2026, "2026-02-18", 0),
        # Nor anything of the new edition: my own next tie shows that it exists.
        ([OUT_2025[0], IN_2026[0]], "2025-08-23", 1),
    ],
)
@pytest.mark.parametrize("cut", [False, True])
def test_two_editions_of_one_year_are_kept_apart(games, day, expected, cut):
    assert progress(games, day, cut=cut) == expected


def test_a_copy_without_a_season_takes_it_from_the_other():
    lottery = dict(
        OUT_2026[0], match_id="jc:1", source="jc", season=None, kickoff_utc="2025-08-27T11:00Z"
    )
    assert progress([lottery, *OUT_2026], "2026-02-18") == 0
    # Two different numbers for one match prove nothing; the date decides again.
    wrong = dict(lottery, season=2025)
    assert progress([wrong, *OUT_2026], "2026-02-18") is None


def test_a_first_round_in_spring_belongs_to_the_next_edition():
    """Sweden starts in May, before the previous final: a winner there is not out."""
    old = [
        tie("2024-08-21", OTHER, ME, "2nd Round", 2024, cup="瑞典杯"),
        tie("2025-05-29", THIRD, FOURTH, "Final", 2024, cup="瑞典杯"),
    ]
    won = tie("2025-05-20", 5, ME, "1st Round", 2025, cup="瑞典杯")
    assert progress([*old, won], "2025-06-14", league="瑞典超甲") is None
    assert progress([*old, won], "2025-06-14", league="瑞典超甲", full=False) == 0
    # Losing the second round in August settles it, whatever the calendar says.
    lost = tie("2025-08-20", OTHER, ME, "2nd Round", 2025, cup="瑞典杯")
    later = tie("2026-02-21", OTHER, THIRD, "Group Stage - 1", 2025, cup="瑞典杯")
    assert progress([*old, won, lost, later], "2026-04-04", league="瑞典超甲") == 0
    # Before anyone has played in the new edition, nobody is in it.
    third = tie("2024-10-30", OTHER, THIRD, "Round of 32", 2024, cup="瑞典杯")
    others = tie("2025-05-20", 5, 6, "1st Round", 2025, cup="瑞典杯")
    for day, state in (("2025-05-10", 0), ("2025-05-24", 1)):
        assert progress([old[0], third, others, lost], day, league="瑞典超甲") == state


def test_japanese_cups_now_run_over_the_new_year():
    games = [
        tie("2026-10-14", OTHER, ME, "Round of 32", 2026, cup="日联赛杯"),
        tie("2026-11-11", OTHER, THIRD, "Quarter-finals", 2026, cup="日联赛杯"),
    ]
    for cut in (False, True):  # No tie of 2027 was played yet.
        assert progress(games, "2026-12-05", league="日职", cut=cut) == 0
        assert progress(games, "2027-02-20", league="日职", cut=cut) == 0
    before = [
        tie("2025-05-21", OTHER, ME, "3rd Round", 2025, cup="日联赛杯"),
        tie("2025-09-03", OTHER, THIRD, "Quarter-finals", 2025, cup="日联赛杯"),
    ]
    assert progress(before, "2025-10-04", league="日职") == 0
    assert progress(before, "2026-03-07", league="日职") is None  # A new year, a new cup.


def test_the_next_season_is_not_pulled_forward():
    """An ordinary cup: in June nobody is in the edition that starts in August."""
    games = [
        tie("2025-04-26", OTHER, ME, "Semi-finals", 2024, cup="法国杯"),
        tie("2025-08-17", ME, 6, "1st Round", 2025, cup="法国杯"),
    ]
    assert progress(games, "2025-05-17", league="法甲") is None
    assert progress(games, "2025-07-05", league="法甲") == 1


def test_an_edition_is_over_for_everyone_once_its_final_kicked_off():
    final = tie("2025-03-16", ME, OTHER, "Final", 2024, cup="英联赛杯")
    semi = tie("2025-02-05", THIRD, ME, "Semi-finals", 2024, cup="英联赛杯")
    fa_cup = [
        tie("2025-01-11", OTHER, ME, "Round of 64", 2024, cup="英格兰足总杯"),
        tie("2025-02-08", OTHER, THIRD, "Round of 32", 2024, cup="英格兰足总杯"),
    ]
    assert progress([semi, final], "2025-03-08", league="英超") == 1
    assert progress([semi, final], "2025-04-05", league="英超") == 0
    assert progress([semi, final, *fa_cup], "2025-04-05", league="英超") == 0
    assert progress([semi, final], "2025-04-05", league="英超", full=False) is None
    # The provider's page may never get the score of a final that was played.
    lost = dict(final, status="cancelled", available_utc=None)
    assert progress([semi, lost], "2025-04-05", league="英超") == 0


def test_an_edition_that_ran_over_ends_at_its_final():
    """The European cups of 2019-20 were finished in August 2020, in the next season."""
    games = [
        tie("2020-02-20", OTHER, ME, "Round of 32", 2019, cup="欧罗巴"),
        tie("2020-08-10", OTHER, THIRD, "Quarter-finals", 2019, cup="欧罗巴"),
        tie("2020-08-21", OTHER, FOURTH, "Final", 2019, cup="欧罗巴"),
    ]
    assert progress(games, "2020-08-15", league="瑞超", kind="europe") == 0
    assert progress(games, "2020-09-20", league="瑞超", kind="europe") is None


@pytest.mark.parametrize(
    "cup, league, kind, main",
    [
        ("英格兰社区盾", "英超", "domestic_cup", "英格兰足总杯"),
        ("欧洲超级杯", "西甲", "europe", "欧罗巴"),
    ],
)
def test_a_super_cup_already_played_does_not_speak_for_the_season(cup, league, kind, main):
    shield = tie("2025-08-10", ME, OTHER, "Final", 2025, cup=cup)
    assert progress([shield], "2025-08-09", league=league, kind=kind) == 1
    assert progress([shield], "2025-08-23", league=league, kind=kind) is None
    out = [
        tie("2026-01-10", OTHER, ME, "Round of 64", 2025, cup=main),
        tie("2026-02-14", OTHER, THIRD, "Round of 32", 2025, cup=main),
    ]
    assert progress([shield, *out], "2026-03-07", league=league, kind=kind) == 0


def test_without_a_stored_season_the_date_decides_as_before():
    old = [
        tie("2024-10-30", OTHER, ME, "2nd Round", cup="德国杯"),
        tie("2025-02-05", OTHER, THIRD, "Quarter-finals", cup="德国杯"),
    ]
    assert progress(old, "2025-04-05", league="德甲") == 0
    assert progress(old, "2025-08-23", league="德甲") is None
    # Rows with and without the number meet in one edition.
    mixed = [old[0], dict(old[1], season=2024)]
    assert progress(mixed, "2025-04-05", league="德甲") == 0
    year = [
        tie("2025-04-30", OTHER, ME, "3rd Round", cup="巴西杯"),
        tie("2025-08-06", OTHER, THIRD, "Round of 16", 2025, cup="巴西杯"),
    ]
    assert progress(year, "2025-09-14", league="巴甲") == 0


def test_the_old_profile_reads_neither_the_number_nor_the_final():
    games = [*OUT_2025, *IN_2026]
    bare = [{key: value for key, value in game.items() if key != "season"} for game in games]
    for day in ("2025-10-05", "2026-04-05"):
        assert progress(games, day, full=False) == progress(bare, day, full=False)


def stored(rounds):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    if not rounds:
        MatchRound.__table__.drop(engine)
    session = Session(engine)
    session.add_all([Team(id=1, name="甲", aliases=[]), Team(id=2, name="乙", aliases=[])])
    session.flush()
    for key, day in (("apif:1", "2025-08-13"), ("fd:2", "2025-08-16")):
        row = dict(match_id=key, home_team_id=1, away_team_id=2, kickoff_utc=f"{day}T17:00:00Z")
        session.add(Match(**row, source=key.split(":")[0], league="挪威杯", status="finished"))
        session.flush()
        session.add(Result(match_id=key, home_goals=1, away_goals=0))
    if rounds:
        seen = dict(captured_utc="2025-08-14T00:00:00Z", via="own_row", round_label="1st Round")
        for provider, season in (("apif", 2026), ("fdorg", None)):
            session.add(
                MatchRound(
                    match_id="apif:1",
                    provider=provider,
                    provider_match_id="1",
                    season=season,
                    **seen,
                )
            )
    session.commit()
    return session


@pytest.mark.parametrize("rounds, season", [(True, 2026), (False, None)])
def test_the_season_is_read_for_the_schedule_only(rounds, season):
    with stored(rounds) as session:
        fixtures = history._read_fixtures(session)
        results = history._read_results(session, fixtures, [])
    assert fixtures["apif:1"]["season"] == season
    assert fixtures["fd:2"]["season"] is None
    assert len(results) == 2
    assert not {"season", "status"} & set(results.columns)


def test_two_sources_that_disagree_give_no_season():
    with stored(True) as session:
        assert history._read_seasons(session) == {"apif:1": 2026}
        session.execute(update(MatchRound).values(season=2025).filter_by(provider="fdorg"))
        assert history._read_seasons(session) == {}


def test_a_library_from_before_the_season_column_still_reads():
    with stored(True) as session:
        session.execute(text("ALTER TABLE match_rounds DROP COLUMN season"))
        assert history._read_fixtures(session)["apif:1"]["season"] is None


ROW = tie("2027-01-02", ME, OTHER, "Regular Season - 24", cup="英超")
SOON = tie(
    "2027-01-09",
    ME,
    THIRD,
    "Regular Season - 25",
    cup="英超",
    status="cancelled",
    result_checked_utc="2026-12-28T16:48Z",
)
AFTER = tie("2027-01-10", ME, FOURTH, "Regular Season - 26", cup="英超")


@pytest.mark.parametrize(
    "changes, at, found",
    [
        ({}, "2026-12-29T00:00Z", AFTER),
        ({}, "2026-12-28T16:48Z", AFTER),
        # Earlier that day nobody had read it: a replay must not know.
        ({}, "2026-12-28T16:00Z", SOON),
        ({"result_checked_utc": None}, "2026-12-29T00:00Z", SOON),
        ({"status": "scheduled"}, "2026-12-29T00:00Z", SOON),
    ],
)
@pytest.mark.parametrize("full", [False, True])
def test_a_match_known_to_be_called_off_is_not_next(changes, at, found, full):
    games = [ROW, {**SOON, **changes}, AFTER]
    replay = MotivationSchedule(games, {}, full_profile=full)
    daily = DailySchedule(games, {}, {}, cutoff=at, full_profile=full)
    for schedule in (replay, daily):
        assert schedule.next_match(ROW, "home", at)["match_id"] == found["match_id"]


def test_one_live_copy_keeps_the_match():
    """Two providers, one of them still showing the old day as postponed."""
    live = dict(
        SOON,
        match_id="jc:1",
        source="jc",
        status="scheduled",
        kickoff_utc="2027-01-09T15:00Z",
        result_checked_utc=None,
    )
    schedule = MotivationSchedule([ROW, SOON, live, AFTER], {}, full_profile=True)
    assert schedule.next_match(ROW, "home", "2026-12-29T00:00Z")["match_id"] == SOON["match_id"]
    # Nobody knows when the second one was read.
    blank = dict(live, status="cancelled")
    schedule = MotivationSchedule([ROW, SOON, blank, AFTER], {}, full_profile=True)
    assert schedule.next_match(ROW, "home", "2026-12-29T00:00Z")["match_id"] == SOON["match_id"]
    # Both say so, but the second was only read later.
    late = dict(live, status="cancelled", result_checked_utc="2026-12-30T00:00Z")
    schedule = MotivationSchedule([ROW, SOON, late, AFTER], {}, full_profile=True)
    for at, found in (("2026-12-29T00:00Z", SOON), ("2026-12-30T00:00Z", AFTER)):
        assert schedule.next_match(ROW, "home", at)["match_id"] == found["match_id"]


def test_a_cup_i_have_yet_to_enter_is_not_lost():
    """England's top sides join the FA Cup in January: losing the League Cup settles nothing."""
    lost = [
        tie("2025-08-26", OTHER, ME, "2nd Round", 2025, cup="英联赛杯"),
        tie("2025-09-23", OTHER, THIRD, "3rd Round", 2025, cup="英联赛杯"),
    ]
    last = tie("2025-01-11", ME, 7, "3rd Round", 2024, cup="英足总杯")
    early = tie("2025-08-16", 5, 6, "Preliminary Round", 2025, cup="英足总杯")
    later = tie("2025-10-11", 5, 6, "Preliminary Round", 2025, cup="英足总杯")
    final = tie("2026-05-16", 5, 6, "Final", 2025, cup="英足总杯")

    def state(*games, day="2025-10-05"):
        return progress([*lost, *games], day, league="英超")

    assert state(last, early) is None
    # Not in it last year, not begun by then, already decided: as before.
    older = tie("2024-01-06", ME, 7, "3rd Round", 2023, cup="英足总杯")
    assert state(older, early) == 0
    assert state(last, later) == 0
    assert state(last, early, final, day="2026-05-24") == 0
    # The old profile keeps its answer.
    trophy = [dict(game, league="英锦标赛") for game in (last, early)]
    for full, expected in ((True, None), (False, 0)):
        found = progress([*lost, *trophy], "2025-10-05", league="英甲", full=full)
        assert found == expected
    # Once I have played there, that edition speaks for itself.
    mine = tie("2026-01-10", ME, 8, "3rd Round", 2025, cup="英足总杯")
    after = tie("2026-02-14", 8, 9, "4th Round", 2025, cup="英足总杯")
    assert state(last, early, mine, after, day="2026-02-21") == 0


def test_european_cups_are_entered_by_right_not_by_waiting():
    """Out of the Champions League; the Europa League of last season is no ticket for this one."""
    games = [
        tie("2025-01-23", ME, 7, "League Stage - 7", 2024, cup="欧罗巴"),
        tie("2025-08-12", OTHER, ME, "3rd Qualifying Round", 2025, cup="欧冠"),
        tie("2025-08-19", OTHER, THIRD, "Play-offs", 2025, cup="欧冠"),
        tie("2025-08-21", 5, 6, "Play-offs", 2025, cup="欧罗巴"),
    ]
    assert progress(games, "2025-10-05", league="英超", kind="europe") == 0
