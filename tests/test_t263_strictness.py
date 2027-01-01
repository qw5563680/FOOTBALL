"""T263-3: how many more yellow cards than usual a referee shows. Made-up cards only."""

import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import timedelta
from hashlib import sha256
from types import SimpleNamespace

import numpy as np
import pytest

from test_injuries_storage import injury_database as injury_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_t212_cache_order import archive as archive
from test_t245_full_replay import _rows
from test_t245_full_replay import inputs as inputs
from test_t263_on_pitch import _goal, _item, _small_fold, _trial
from test_train_output_t16 import training_db as training_db
from zucai import cloud_predict
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_inputs, t263_referees, technical
from zucai.predict.goal_pricing import t164_model as model
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.t164_replay import _actual_roster_future_use
from zucai.predict.goal_pricing.t263_on_pitch import read_page
from zucai.predict.goal_pricing.t263_referees import (
    AUDIT,
    RefereeHistory,
    Referees,
    above_average,
    fits,
    list_files,
    people,
    words,
)
from zucai.predict.goal_pricing.version_parameters import EXTRAS
from zucai.referees import FILES, store_referees

NOW = utc("2024-09-02T00:00:00Z")  # A Monday.
DAY, HOUR = timedelta(days=1), timedelta(hours=1)
BEFORE = tuple(item for item in EXTRAS if item != "referee")
UNKNOWN = dict(name=None, captured_utc=None, matches=0, strictness=0.0)
OLIVER = "M. Oliver, England"


def write_referees(root, *rows):
    """Put names beside a database: (kickoff, fixture number, name, capture time)."""
    rows = rows or [("2024-08-20T12:00Z", 999, "Nobody, Nowhere", "2024-08-20T09:00Z")]
    (root / AUDIT).mkdir(parents=True, exist_ok=True)
    store_referees(root / AUDIT, [(utc(k), n, name, utc(at)) for k, n, name, at in rows])
    return list_files(root)


def _match(number, days, cards, *, league="英超", known=None):
    """A match so many days before NOW. Its cards are known three hours after the kickoff."""
    kickoff = NOW - days * DAY
    return dict(
        match_id=f"apif:{number}",
        number=number,
        league=league,
        kickoff_utc=kickoff,
        home_stats=dict(yellow_cards=cards),
        away_stats=dict(yellow_cards=None if cards is None else 0),
        earned_technical_available_utc=known or kickoff + 3 * HOUR,
    )


def _named(row, name=OLIVER, before=2 * DAY):
    seen = (row["kickoff_utc"] - before).value
    return row["number"], seen, seen, name


def _fold(rows, sightings, *, cutoff=NOW, pages=None):
    players = SimpleNamespace(_members=lambda row, at: (row["match_id"],))
    pitch = SimpleNamespace(players=players, page=lambda ids, at: (pages or {}).get(ids[0]))
    history = sightings if isinstance(sightings, RefereeHistory) else RefereeHistory(sightings)
    return Referees(history, rows, cutoff, pitch)


def _others(n=40, **kwargs):
    """Matches of four cards each. Nobody wrote down who refereed them."""
    return [_match(1000 + i, 40 + i, 4, **kwargs) for i in range(n)]


def _his(*cards):
    """His matches a month ago. Their cards became known two days before NOW."""
    return [_match(i, 30 + i, n, known=NOW - 2 * DAY) for i, n in enumerate(cards, 1)]


@pytest.mark.parametrize(
    "one,other,same",
    [
        ("Michael Oliver", "M. Oliver", True),
        ("Oliver Michael", "Michael Oliver", True),
        ("Michael Oliver", "Mark Oliver", False),
        ("Benjamin Speedie", "Ben Speedie", True),
        ("Mike Martin", "Martin Mike", True),
        ("Michael Oliver", "A. Oliver", False),
        ("Jesús Gil Manzano", "J. Gil", True),
        ("Jesús Gil Manzano", "J. Manzano", True),
        ("Jesús Gil Manzano", "J. Gil Soto", False),
        ("Ørjan Łukasz-Kløve", "O. Lukasz Klove", True),
        ("Oliver", "Oliver Kahn", False),  # A lone surname is nobody's.
        ("Oliver Oliver", "Oliver", False),
        ("O.", "Oliver Kahn", False),
    ],
)
def test_two_spellings_can_be_one_man(one, other, same):
    assert fits(words(one), words(other)) == fits(words(other), words(one)) == same


def test_a_short_spelling_joins_the_only_man_it_fits():
    full, short, twin = (words(name) for name in ("Michael Oliver", "M. Oliver", "Mark Oliver"))
    days = {("england", full): [1, 8], ("england", short): [15], ("wales", short): [1]}
    joined = people(days)
    assert joined["england", short] == joined["england", full] == ("england", full)
    assert joined["wales", short] == ("wales", short)
    assert people(dict(reversed(days.items()))) == joined
    # Both spellings at work on one day are two men. A spelling that fits two men is neither.
    for more in ({("england", short): [8]}, {("england", twin): [2]}):
        apart = people(days | more)
        assert apart["england", short] == ("england", short)
        assert apart["england", full] == ("england", full)
    # A spelling that has joined brings its days along.
    longer = words("Michael James Oliver")
    three = people({("england", longer): [1], ("england", full): [8], ("england", short): [8]})
    assert three["england", full] == ("england", longer) != three["england", short]


def test_cards_above_his_competitions_average_shrink_towards_none():
    """Against the usual four he showed 6, 7 and 3: two, three and minus one, over 3 + 12."""
    his, later = _his(6, 7, 3), _match(4, 1, None)
    target = _match(9, -1, None)
    rows = [*_others(), *his, later]
    men = _fold(rows, [_named(row) for row in (*his, later, target)])
    assert men.evidence(target) == dict(
        name=OLIVER,
        captured_utc="2024-09-01T00:00:00+00:00",
        matches=3,
        strictness=pytest.approx(4 / 15),
    )
    json.dumps(men.evidence(target))  # The exam writes and compares it as it is.
    # His own matches were played before any of these cards were known. The last one was not.
    assert men.training.tolist() == [0] * 43 + [pytest.approx(4 / 15)]
    assert men.named.tolist() == [False] * 40 + [True] * 4
    # Another competition has its own average, and here too few matches for one.
    cup = [dict(row, league="英足总杯") for row in his]
    assert _fold([*_others(), *cup], [_named(r) for r in (*cup, target)]).evidence(target) == dict(
        UNKNOWN, name=OLIVER, captured_utc="2024-09-01T00:00:00+00:00"
    )


@pytest.mark.parametrize("n,oldest,counts", [(30, 395, True), (30, 397, False), (29, 90, False)])
def test_an_average_needs_thirty_matches_of_the_last_year(n, oldest, counts):
    """His match was 31 days ago, so the year before it began 396 days ago."""
    others = [*_others(n - 1), _match(2000, oldest, 4)]
    (his,), target = _his(6), _match(9, -1, None)
    seen = _fold([*others, his], [_named(his), _named(target)]).evidence(target)
    assert (seen["matches"], seen["strictness"]) == ((1, 2 / 13) if counts else (0, 0))


def test_average_matches_a_plain_count():
    rng = np.random.default_rng(263)
    day = DAY // timedelta(microseconds=1) * 1000
    n = 900
    leagues = rng.choice(np.array(["a", "b", "c"], dtype=object), n, p=(0.6, 0.35, 0.05))
    kickoffs = np.sort(rng.integers(0, 900, n)) * day
    clocks = kickoffs + rng.choice([1, 3, 400], n, p=(0.7, 0.2, 0.1)) * day
    cards = np.where(rng.random(n) < 0.15, np.nan, rng.integers(0, 9, n).astype(float))
    found = above_average(leagues, kickoffs, cards, clocks)
    counted = 0
    for i in range(n):
        known = (leagues == leagues[i]) & np.isfinite(cards) & (clocks < kickoffs[i])
        known &= np.maximum(kickoffs + 365 * day, clocks) >= kickoffs[i]
        plain = cards[i] - cards[known].mean() if known.sum() >= 30 else np.nan
        np.testing.assert_allclose(found[i], plain, atol=1e-9)
        counted += np.isfinite(plain)
    assert 300 < counted < 700


def test_cards_come_from_the_event_page_then_from_the_statistics():
    page = read_page(
        [
            _item("Card", "Yellow Card", 50),
            _item("Card", "Yellow Card", 90, "away", extra=4),
            _item("Card", "Yellow Card", None),
            _item("Card", "Yellow Card", 105),
            _item("Card", "Yellow Card", -3),
            _item("Card", "Second Yellow card", 70),
            _item("Card", "Red Card", 80),
            _goal(10),
        ]
    )
    assert page.booked == 3
    target = _match(9, -1, None)
    quiet, half = read_page([_goal(10)]), dict(home_stats=dict(yellow_cards=9), away_stats={})
    for his, pages, excess in (
        (_his(9), {"apif:1": page}, -1),
        (_his(9), {"apif:1": quiet}, -4),
        (_his(9), {}, 5),
        ([dict(_his(9)[0], **half)], {}, None),
        ([dict(_his(9)[0], earned_technical_available_utc=None)], {}, None),
    ):
        names = [_named(row) for row in (*his, target)]
        seen = _fold([*_others(), *his], names, pages=pages).evidence(target)
        assert seen["matches"] == (excess is not None)
        assert seen["strictness"] == pytest.approx((excess or 0) / 13)


@pytest.mark.parametrize(
    "kickoff,captured,official",
    [
        (NOW + DAY, NOW - timedelta(microseconds=1), True),
        (NOW + DAY, NOW, False),  # Seen at the very moment of the forecast.
        (NOW + DAY, NOW + 2 * HOUR, False),
        (NOW + DAY, NOW + 2 * DAY, False),  # Written down after the match.
        (NOW - DAY, NOW - DAY - HOUR, True),
        (NOW - DAY, NOW - HOUR, False),  # Seen before the forecast, after the kickoff.
    ],
)
def test_only_a_page_from_before_the_forecast_and_the_kickoff_names_him(
    kickoff, captured, official
):
    his, target = _his(6, 7, 3), dict(_match(9, -1, None), kickoff_utc=kickoff)
    names = [*map(_named, his), (9, captured.value, captured.value, OLIVER)]
    men = _fold([*_others(), *his], names)
    known = men.evidence(dict(target, later_referee=True))
    assert (known["name"], known["matches"]) == (OLIVER, 3)
    assert men.evidence(target) == (known if official else UNKNOWN)
    assert men.found_later(target) is not official
    # His later cards stay out of both answers: three days ago none of them was known.
    before = dict(target, kickoff_utc=NOW - 3 * DAY)
    assert men.evidence(dict(before, later_referee=True))["matches"] == 0
    # Nobody ever wrote his name down.
    silent = _fold([*_others(), *his], names[:-1])
    assert silent.evidence(target) == UNKNOWN and not silent.found_later(target)


def test_the_last_page_before_the_match_counts():
    his, target = _his(6, 7, 3), _match(9, -1, None)
    names = [*map(_named, his), _named(target, "A. Taylor, England", 9 * DAY), _named(target)]
    men = _fold([*_others(), *his], names)
    assert men.evidence(target)["name"] == OLIVER
    early = _fold([*_others(), *his], names, cutoff=NOW - 3 * DAY)
    assert early.evidence(target)["name"] == "A. Taylor, England"


def test_a_spelling_the_training_matches_never_had():
    his, target = _his(6, 7, 3), _match(9, -1, None)
    rows = [*_others(), *his]
    for trained, asked, matches in (
        (["Michael Oliver, England"] * 3, OLIVER, 3),
        ([OLIVER] * 3, "Michael Oliver, England", 3),
        # Without a country he works where the competition is played.
        ([OLIVER] * 3, "M. Oliver", 3),
        ([OLIVER] * 3, "M. Oliver, Wales", 0),
        (["Michael Oliver, England", *["Mark Oliver, England"] * 2], OLIVER, 0),
        ([OLIVER] * 3, "A. Taylor, England", 0),
        ([OLIVER] * 3, "待定", 0),
    ):
        names = [_named(row, name) for row, name in zip(his, trained, strict=True)]
        seen = _fold(rows, [*names, _named(target, asked)]).evidence(target)
        assert (seen["name"], seen["matches"]) == (asked, matches)
        assert bool(seen["strictness"]) == bool(matches)


def test_a_new_spelling_cannot_join_a_referee_who_worked_earlier_that_day():
    his = _his(6, 7, 3)
    earlier = _match(4, 0, None)
    target = dict(_match(5, 0, None), kickoff_utc=NOW + 15 * HOUR)
    cutoff = NOW + 8 * HOUR
    names = [_named(row) for row in (*his, earlier)]
    fresh = _named(target, "Michael Oliver, England")
    for previous, expected in ((his, 3), ([*his, earlier], 0)):
        fold = _fold([*_others(), *previous], [*names, fresh], cutoff=cutoff)
        assert fold.evidence(target)["matches"] == expected


def _plain_count(rows, names, men, at):
    """The same number for every match, counted the long way round."""

    def cards(row):
        known = row["earned_technical_available_utc"] is not None
        return row["home_stats"]["yellow_cards"] if known else None

    def excess(row):
        kickoff = row["kickoff_utc"]
        known = [
            cards(other)
            for other in rows
            if other["league"] == row["league"]
            and cards(other) is not None
            and other["earned_technical_available_utc"] < kickoff
            and kickoff <= other["kickoff_utc"] + 365 * DAY
        ]
        return None if len(known) < 30 else cards(row) - sum(known) / len(known)

    who, his, result = {}, defaultdict(list), []
    for number, _, clock, name in sorted(names, key=lambda row: row[1]):
        if clock < at.value:
            who[number] = men["england", words(name.split(",")[0])], clock
    for row in rows:
        if row["number"] in who and cards(row) is not None:
            man, clock = who[row["number"]]
            known = max(clock, row["earned_technical_available_utc"].value)
            his[man].append((known, excess(row)))
    for row in rows:
        man, _ = who.get(row["number"], (None, None))
        above = [n for known, n in his[man] if known < row["kickoff_utc"].value and n is not None]
        result.append(sum(above) / (len(above) + 12))
    return result


def test_the_past_answers_the_same_without_what_came_later():
    rng = np.random.default_rng(2633)
    spellings = ["Michael Oliver", "M. Oliver", "Anthony Taylor", "A. Taylor", "Taylor Anthony"]
    spellings += ["Mark Clattenburg", "M. Dean", "Mike Dean"]
    rows, names = [], []
    for number in range(1, 601):
        days, league = int(rng.integers(0, 420)), rng.choice(["英超", "英冠"])
        cards = None if rng.random() < 0.1 else int(rng.integers(0, 9))
        known = NOW + (int(rng.integers(1, 12)) - days) * DAY
        rows.append(_match(number, days, cards, known=known, league=league))
        for _ in range(int(rng.integers(0, 3))):
            seen = rows[-1]["kickoff_utc"] + int(rng.integers(-5, 40)) * DAY
            # A page stored long after the match counts from an earlier moment than its own.
            clock = min(seen, rows[-1]["kickoff_utc"] + 8 * DAY)
            names.append((number, seen.value, clock.value, f"{rng.choice(spellings)}, England"))
    whole, counted = RefereeHistory(names), 0
    for back in (0, 60, 150):
        at = NOW - back * DAY
        visible = [
            dict(row, earned_technical_available_utc=known if known < at else None)
            for row in rows
            if row["kickoff_utc"] < at
            for known in (row["earned_technical_available_utc"],)
        ]
        past = RefereeHistory([row for row in names if row[2] < at.value])
        full, cut, kept = (_fold(visible, x, cutoff=at) for x in (whole, whole.truncated(at), past))
        plain = _plain_count(visible, names, full.men, at)
        np.testing.assert_allclose(full.training, plain, atol=1e-12)
        counted += np.count_nonzero(plain)
        for fold in (cut, kept):
            np.testing.assert_array_equal(fold.training, full.training)
            assert fold.men == full.men
            for row in rows:
                target = dict(row, kickoff_utc=at + DAY)
                assert fold.evidence(target) == full.evidence(target)
    assert counted > 300


def test_constants_are_those_fixed_before_august_2025():
    fixed = t263_referees.PRIOR_MATCHES, t263_referees.AVERAGE_DAYS, t263_referees.AVERAGE_MATCHES
    assert fixed == (12, 365, 30)


def test_names_are_read_beside_the_database_each_with_its_clock(injury_database):
    kickoff, root = "2024-08-20T12:00Z", injury_database.parent
    assert RefereeHistory.read(injury_database).fixture(["fd:older"]) == 103
    assert not len(RefereeHistory.read(injury_database).seen(103))  # An archive without names.
    write_referees(
        root,
        (kickoff, 103, "A. Taylor", "2024-08-19T10:00Z"),
        (kickoff, 103, OLIVER, "2024-08-27T11:00Z"),
        # Stored far later than a week after the match, like a back-filled page of statistics.
        (kickoff, 103, "Michael Oliver, England", "2024-12-24T10:00Z"),
        ("2024-09-10T12:00Z", 100, OLIVER, "2024-09-08T10:00Z"),
        (kickoff, 555, "Nobody, Nowhere", "2024-08-19T10:00Z"),  # We hold no such match.
    )
    history = RefereeHistory.read(injury_database)
    places = history.seen(103)
    assert [history.spelling(place)[0] for place in places] == [
        "A. Taylor",
        OLIVER,
        "Michael Oliver, England",
    ]
    assert [*history.clock(places)] == [
        utc(at).value for at in ("2024-08-19T10:00Z", "2024-08-27T11:00Z", "2024-08-26T12:00Z")
    ]
    assert not len(history.seen(555)) and not len(history.seen(0))
    # A man without a country works where his match is played.
    assert history.name(places[0], "英超") == history.name(places[0], "英足总杯")
    assert history.name(places[0], "英超") == ("england", ("a", "taylor"))
    assert history.name(places[0], "欧冠")[0] == "world"
    digest = sha256(b"".join(path.read_bytes() for path in list_files(root))).hexdigest()
    assert history.receipt == dict(files=2, rows=4, sha256=digest)
    for at, newest in (("2024-08-19T10:00Z", None), ("2024-08-26T12:00Z", "A. Taylor")):
        for known in (history, history.truncated(at)):
            [place] = known.newest(np.array([103]), known.known(at))
            assert (known.spelling(place)[0] if place >= 0 else None) == newest
    past = PlayerHistory.read(injury_database, with_absences=False, full_metrics=True)
    assert len(past.referees.seen(103)) == 3 and past.referees.receipt == history.receipt
    assert len(past.truncated(utc("2024-08-26T12:00Z")).referees.seen(103)) == 1
    [place] = history.newest(np.array([103]), history.known("2024-08-26T12:00:01Z"))
    assert history.spelling(place)[0] == "Michael Oliver, England"
    # Two numbers for one match name nobody, and neither does none at all.
    assert history.fixture(["fd:older", "apif:103"]) == 103
    assert history.fixture(["fd:older", "apif:104"]) == history.fixture(["jc:1"]) == 0


def test_columns_tell_all_goals_from_those_of_the_side_at_home():
    trial, sides = _trial(("roster", "referee")), dict(home={}, away={})
    names = (*model._full_personnel_fields(trial)[0], *model._full_personnel_fields(trial)[1])
    assert names[:2] == ("referee_goals", "referee_home") == model._REFEREE
    assert names[2:] == sum(model._full_personnel_fields(_trial(("roster",))), ())
    fold = object.__new__(model.CandidateFold)
    fold.full_profile, fold.disabled_features = True, set()
    row = dict(match_id="x", kickoff_utc=NOW)

    def columns(trial, **place):
        return fold._personnel_columns(
            trial, row | place, NOW, sides, use_absences=True, strictness=0.5
        )

    assert [side[:2] for side in columns(trial)] == [[0.5, 0.5], [0.5, -0.5]]
    assert [side[:2] for side in columns(trial, neutral_venue=True)] == [[0.5, 0], [0.5, 0]]
    # The side listed second is the one at home.
    assert [side[:2] for side in columns(trial, away_ground=True)] == [[0.5, -0.5], [0.5, 0.5]]
    plain = columns(_trial(("roster",)))
    assert plain == [side[2:] for side in columns(trial)]


def _with_numbers(fold, number=0.25):
    """Every training match of this fold, and every target, with a man of known strictness."""
    found = dict(UNKNOWN, name=OLIVER, matches=5, strictness=number)
    training = np.linspace(-1, 1, len(fold.rows))
    fold.referees = SimpleNamespace(training=training, evidence=lambda row: dict(found))
    return training, found


def test_only_a_version_that_reads_referees_is_moved_by_one(injury_database, monkeypatch):
    context, target = _small_fold(injury_database)
    fold, targets = context.fold, [target]

    def forbidden(*args):
        pytest.fail("a version without the referee may not open the name files")

    with monkeypatch.context() as guard:
        guard.setattr(t263_referees, "read_referees", forbidden)
        before = fold.predict(_trial(BEFORE), targets)
    assert not len(fold.referees.history.seen(100))
    unknown = fold.inputs(_trial(), targets)[0]
    assert unknown["referee"] == UNKNOWN
    training, found = _with_numbers(fold)
    fold._fit.clear(), fold._personnel_arrays.clear(), fold._target_inputs.clear()
    assert fold.predict(_trial(BEFORE), targets) == before
    assert "referee" not in json.dumps(before, default=str)
    known = fold.inputs(_trial(), targets)[0]
    assert known.pop("referee") == found
    del unknown["referee"]
    assert known == unknown == fold.inputs(_trial(BEFORE), targets)[0]
    # Each training match carries its own number, once for either side.
    arrays = {extras: fold._training_personnel(_trial(extras)) for extras in (BEFORE, EXTRAS)}
    np.testing.assert_array_equal(arrays[EXTRAS][:, 2:], arrays[BEFORE])
    np.testing.assert_allclose(arrays[EXTRAS][::2, 0], training)
    np.testing.assert_allclose(arrays[EXTRAS][1::2, 0], training)
    np.testing.assert_allclose(arrays[EXTRAS][::2, 1], training)
    np.testing.assert_allclose(arrays[EXTRAS][1::2, 1], -training)


def test_a_name_from_after_the_forecast_is_counted_as_a_violation():
    target = _match(9, -1, None)
    for seen, wrong in ((NOW - HOUR, 0), (NOW, 1), (NOW + DAY, 1), (None, 0)):
        referee = dict(UNKNOWN, captured_utc=seen and seen.isoformat())
        prediction = dict(t164_inputs=dict(personnel={}, absence={}, referee=referee))
        assert _actual_roster_future_use([[prediction]], [target], NOW, full=True) == wrong


def _sample_names(archive):
    """Two men share the sample's matches. Every third name was up a week early."""
    with closing(sqlite3.connect(archive)) as db:
        games = db.execute(
            "SELECT match_id, kickoff_utc FROM matches WHERE match_id LIKE 'jc:20%' ORDER BY 2"
        ).fetchall()
    names, numbers = [], {match: number for number, (match, _) in enumerate(games, 7000)}
    for i, (match, kickoff) in enumerate(games):
        seen = (utc(kickoff) - (1 if i % 3 else 9) * DAY).value
        names.append([numbers[match], seen, seen, ("A. Strict, England", "B. Kind")[i % 2]])
    return names, numbers


def test_full_replay_keeps_a_later_name_out_of_the_score(inputs, archive, tmp_path, monkeypatch):
    names, numbers = _sample_names(archive)
    names[-3][3], names[-3][1] = "C. New, England", names[0][1]  # His only match. Known early.
    history = RefereeHistory(names, numbers, write_referees(tmp_path / "names"))

    def cards(row, page):
        return 1 + 6 * (history.fixture([row["match_id"]]) % 2) + row["home_goals"] % 2

    monkeypatch.setattr(RefereeHistory, "read", classmethod(lambda cls, path: history))
    monkeypatch.setattr(t263_referees, "AVERAGE_MATCHES", 1)
    monkeypatch.setattr(t263_referees, "yellow_cards", cards)
    out = inputs("named")
    primary = json.loads((out / "selection.json").read_bytes())["primary"]
    named, measured, moved = [], 0, 0
    for row in _rows(out / "predictions.jsonl"):
        official, later = (row["predictions"][name] for name in (primary, "later_referees"))
        limit = min(utc(row["cutoff_utc"]), utc(row["kickoff_utc"]))
        named.append(bool(len(history.seen(numbers[row["match_id"]], limit))))
        seen = official["t164_inputs"]["referee"]
        assert (seen["name"] is not None) == named[-1]
        assert (seen["matches"] > 0) == (named[-1] and seen["name"] != "C. New, England")
        measured += seen["matches"] > 0
        assert later["used"] is not named[-1]
        same = later["probabilities"] == official["probabilities"]
        assert same or later["used"]
        moved += not same
    assert 0 < measured < sum(named) < len(named) and moved
    # The library cut off at each week gives the same numbers, names included.
    assert json.loads((out / "manifest.json").read_bytes())["audit"]["used_after_cutoff"] == 0
    for week in _rows(out / "coefficients.jsonl"):
        if "expected_lineup_models" in week:
            assert week["expected_lineup_models"]["referees"] == history.receipt
    found = json.loads((out / "summary.json").read_bytes())["absences"]
    counts = dict(matches=len(named), named=sum(named), measured=measured)
    assert found["referees"]["blocks"]["combined"] == counts
    assert found["referees"]["later"]["combined"]["n"] == len(named) - sum(named)
    text = (out / "README.md").read_text(encoding="utf-8")
    assert f"- 合计 {len(named)} 场：截点前、开球前的页上写着裁判的 {sum(named)} 场" in text
    assert f"黄牌数得出的 {measured} 场" in text
    learned = found["monthly"][-1]["personnel"]["league"]
    goals, home = (100 * np.expm1(learned[name]) for name in model._REFEREE)
    assert goals and f"两队进球各变 {goals:+.1f}%，主场那一边再变 {home:+.1f}%" in text
    assert "### 只给看、不算数：后来才写上的裁判也用上" in text


def test_report_says_where_his_cards_were_known():
    from zucai.predict.goal_pricing.t182_selection_audit import _availability

    target, venues = dict(home_id=1, away_id=2), SimpleNamespace(classify=lambda row: None)
    rest = dict(motivation={}, absence={}, form=dict.fromkeys(("home", "away"), dict(windows={})))
    rest["personnel"] = dict(home={}, away={})
    for added, known in (({}, False), ({"matches": 0}, False), ({"matches": 2}, True)):
        inputs = dict(rest, referee=added) if added else rest
        found = _availability(target, inputs, (set(), set(), set(), set()), venues)
        assert found["referee"] is known


@pytest.mark.parametrize("broken", [None, "one file", "no files", "write failed"])
def test_a_day_takes_all_names_of_its_own_commit_or_none(broken, tmp_path, monkeypatch, caplog):
    from zucai import publication_history
    from zucai.stats_archive import ROWS_MANIFEST

    names = {f"state/audit/{name}": name.encode() for name in FILES[:3]}
    kept = {ROWS_MANIFEST: b"pinned technical rows"} | (names if broken != "no files" else {})
    feed = json.dumps(dict(files={key: sha256(raw).hexdigest() for key, raw in kept.items()}))
    commit = "a" * 40
    frozen = {f"{commit}:{key}": raw for key, raw in kept.items()}
    frozen[f"{commit}:feed_manifest.json"] = feed.encode()
    if broken == "one file":
        frozen[f"{commit}:state/audit/{FILES[2]}"] = b"something else"
    run = {"feed_snapshot": {"commit": commit}}
    run["feed_manifest_sha256"] = sha256(feed.encode()).hexdigest()
    monkeypatch.setattr(
        publication_history, "git_read", lambda root, command, *args: frozen.get(args[0])
    )
    if broken == "write failed":
        write = cloud_predict._atomic_write

        def fail_second(path, raw):
            if path.name == FILES[1]:
                assert (path.parent / FILES[0]).is_file()
                raise OSError("cannot write the second month")
            write(path, raw)

        monkeypatch.setattr(cloud_predict, "_atomic_write", fail_second)
    manifest, digest = cloud_predict._goal_pricing_technical_source(
        None, run, tmp_path, restore=True
    )
    # The technical rows never suffer for it.
    assert sha256(manifest.read_bytes()).hexdigest() == digest
    found = {f"state/audit/{path.name}": path.read_bytes() for path in list_files(tmp_path)}
    assert found == ({} if broken else names)
    assert caplog.text.count("裁判的名字没有还原") == int(bool(broken))


def test_restore_command_takes_the_names_along(technical_case, tmp_path):
    frozen, manifest, release, _ = technical_case
    for path in write_referees(tmp_path / "kept"):
        (manifest.parent / "audit").mkdir(exist_ok=True)
        (manifest.parent / "audit" / path.name).write_bytes(path.read_bytes())
    out = tmp_path / "restored"
    options = {"database": frozen, "manifest": manifest, "shard-cache": release.root, "out": out}
    assert not technical.main([f"--{name}={value}" for name, value in options.items()])
    assert [path.name for path in list_files(out)] == ["apif_referees_aug.csv"]


def test_an_exam_records_the_names_it_read_and_needs_some(tmp_path, monkeypatch):
    from zucai import cloud_feeds
    from zucai.predict.goal_pricing import t245_restore

    audits = [f"state/audit/{name}_ingest_audit.csv" for name in ("injuries", "stats")]
    (tmp_path / AUDIT).mkdir(parents=True)
    for name in (t245_restore.ROWS, *audits):
        (tmp_path / name).write_text(name, encoding="utf-8")
    database = tmp_path / "zucai.db"
    with pytest.raises(ValueError, match="没有裁判名字"):
        monkeypatch.setattr(cloud_feeds, "restore_feeds", lambda archive, source: None)
        t245_restore._restore(None, tmp_path, None)
    [names] = write_referees(tmp_path)
    found = t245_restore.sidecars(database)
    assert {*found} == {t245_restore.ROWS, *audits, f"state/audit/{names.name}"}
    assert found[f"state/audit/{names.name}"] == sha256(names.read_bytes()).hexdigest()


def test_an_exam_rejects_an_unreadable_month_before_restoring_technical_rows(tmp_path, monkeypatch):
    from zucai import cloud_feeds
    from zucai.predict.goal_pricing import t245_restore

    write_referees(tmp_path)
    (tmp_path / AUDIT / FILES[0]).write_bytes(b"not a referee file")
    monkeypatch.setattr(cloud_feeds, "restore_feeds", lambda archive, source: None)
    monkeypatch.setattr(technical, "restore_technical_database", lambda *a, **kw: pytest.fail())
    with pytest.raises(ValueError, match="审计字段"):
        t245_restore._restore(None, tmp_path, None)


def test_health_includes_a_measured_average_of_exactly_zero():
    his, target = _his(4), _match(2, 1, None)
    rows = [*_others(), *his, target]
    names = RefereeHistory([_named(his[0]), _named(target)])
    names.receipt["files"] = 1
    players = SimpleNamespace(_members=lambda row, at: (row["match_id"],), referees=names)
    pitch = SimpleNamespace(players=players, page=lambda ids, at: None)
    counts = health_inputs._referees(pitch, rows, NOW)["years"]["2024"]
    assert counts["measured"] == 1
    assert counts["lowest"] == counts["mean"] == counts["highest"] == 0.0


def test_health_check_counts_named_matches_by_year():
    from zucai.predict.goal_pricing.health_report import _referees

    his, later, older = _his(6, 7, 3), _match(4, 1, None), _match(5, 300, None)
    rows = [older, *_others(), *his, later]
    names = [_named(row) for row in (*his, older)] + [_named(later, before=-2 * HOUR)]
    players = SimpleNamespace(_members=lambda row, at: (row["match_id"],))
    pitch = SimpleNamespace(players=players, page=lambda ids, at: None)
    players.referees = RefereeHistory(names)
    found = health_inputs._referees(pitch, rows, NOW)
    assert _referees(found) == ["", f"裁判没数：{found['reason']}。"]
    players.referees.receipt["files"] = 1
    found = health_inputs._referees(pitch, rows, NOW)
    nothing = dict(measured=0, lowest=None, mean=None, highest=None)
    number = pytest.approx(4 / 15)
    assert found == dict(
        men=1,
        years={
            "2023": dict(matches=1, named=1, early=1, **nothing),
            "2024": dict(
                matches=44, named=4, early=3, measured=1, lowest=number, mean=number, highest=number
            ),
        },
    )
    text = _referees(found)
    assert "训练比赛里一共认出 1 个裁判：" in text
    assert text[-2:] == [
        "| 2023 | 1 | 1 | 1 | 0 | — | — | — |",
        "| 2024 | 44 | 4 | 3 | 1 | +0.27 | +0.27 | +0.27 |",
    ]
    assert _referees(None) == []  # A document from before this input.


def test_health_report_ends_with_the_referees(injury_database, tmp_path):
    from test_t185_health_check import _past_players, _run, _seal

    _past_players(injury_database)
    _seal(injury_database)
    found = _run(injury_database, tmp_path / "before")["added_inputs"]["referees"]
    text = (tmp_path / "before/health.md").read_text(encoding="utf-8")
    assert text.endswith(f"\n裁判没数：{found['reason']}。\n")
    name = "2024-08-20T12:00Z", 103, "M. Oliver, England", "2024-08-19T12:00Z"
    write_referees(injury_database.parent, name)
    found = _run(injury_database, tmp_path / "after")["added_inputs"]["referees"]
    assert found["men"] == found["years"]["2024"]["early"] == 1
    last = (tmp_path / "after/health.md").read_text(encoding="utf-8").splitlines()[-1]
    assert last == f"| 2024 | {found['years']['2024']['matches']} | 1 | 1 | 0 | — | — | — |"
