"""T263-2: who has left a team and who has joined it. Synthetic transfers only."""

import json
import logging
import sqlite3
from contextlib import closing
from datetime import timedelta
from hashlib import sha256
from types import SimpleNamespace

import numpy as np
import pytest
import zstandard

from sfc_publication_support import commit_report
from test_cloud_predict import NOW as DAILY_NOW
from test_cloud_predict import scheduled_archive as scheduled_archive
from test_injuries_storage import injury_database as injury_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_t150_expected import _history
from test_t188_daily import daily_job as daily_job
from test_t263_on_pitch import _match, _scores, _trial
from test_train_output_t16 import training_db as training_db
from zucai import cloud_predict, job_technical
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_inputs, technical
from zucai.predict.goal_pricing import t164_expected_lineup as expected
from zucai.predict.goal_pricing import t164_model as model
from zucai.predict.goal_pricing.t164_expected_lineup import Game
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.t263_transfers import (
    MANIFEST,
    TransferHistory,
    TransfersMissing,
    list_files,
)
from zucai.predict.goal_pricing.version_parameters import EXTRAS
from zucai.stats_people_store import PEOPLE_COLUMNS

NOW = utc("2024-09-01T00:00:00Z")
OURS, OTHER, FOREIGN = 100, 200, 300  # Provider clubs. The first two are teams of ours.
NUMBERS = ((1, OURS), (2, OTHER), (3, OTHER))
BEFORE = EXTRAS[: EXTRAS.index("transfers")]
AFTER = (*BEFORE, "transfers")


def move(player, date, origin, target, *, known=None, doubtful=0):
    """One stored row. It is known the day after the move unless the test says otherwise."""
    known = known or (utc(f"{date}T00:00Z") + timedelta(days=1)).isoformat()
    return player, date, origin, target, known, doubtful


def write_transfers(root, *moves):
    """Put a list beside a database the way the archive keeps it: a description and one shard."""
    columns = PEOPLE_COLUMNS["player_transfers"]
    names = ("player_id", "transfer_date", "from_provider_team_id", "to_provider_team_id")
    lines = []
    for number, values in enumerate(moves or [move(900001, "2020-01-01", 900002, 900003)], 1):
        row = dict.fromkeys(columns) | dict(id=number, provider="apif", record_key=str(number))
        row |= dict(zip((*names, "available_utc", "suspicious_date"), values, strict=True))
        text = json.dumps([row[name] for name in columns], ensure_ascii=False, separators=",:")
        lines.append(f"{text}\n".encode())
    body = b"".join(lines)
    packed, content = zstandard.ZstdCompressor().compress(body), sha256(body).hexdigest()
    shard = dict(
        tag="stats-raw-202612",
        name=f"stats-people-player_transfers-{content[:16]}.jsonl.zst",
        sha256=sha256(packed).hexdigest(),
        size=len(packed),
        columns=[*columns],
        rows=len(lines),
        content_sha256=content,
    )
    (root / "state").mkdir(exist_ok=True)
    (root / "state" / f"{shard['sha256']}.jsonl.zst").write_bytes(packed)
    block = dict(version=1, shards=dict(player_transfers=shard), raw_archives=[])
    (root / MANIFEST).write_text(json.dumps(block), encoding="utf-8")
    return shard


def _game(days, minutes, *, bench=(), now=NOW):
    """A match that many days before ``now``. The first eleven names started."""
    men = tuple(minutes)
    return Game(now - timedelta(days=days), "英超", men[:11], {}, dict(minutes), set(), bench=bench)


def _eleven(*others, minutes=90):
    return dict.fromkeys((*others, *range(1, 12 - len(others))), minutes)


@pytest.mark.parametrize(
    "moves,left",
    [
        ([move(7, "2024-07-01", OURS, OTHER)], True),
        ([move(7, "2024-07-01", OURS, None)], True),  # Released, or retired.
        ([move(7, "2024-07-01", OURS, OTHER), move(7, "2024-07-01", OURS, FOREIGN)], True),
        # Known one second before the question, and exactly at it.
        ([move(7, "2024-08-30", OURS, OTHER, known="2024-08-31T23:59:59Z")], True),
        ([move(7, "2024-08-30", OURS, OTHER, known="2024-09-01T00:00:00Z")], False),
        # Lent out and back again. Back and sold on the same day: he left with the first loan.
        ([move(7, "2024-06-20", OURS, OTHER), move(7, "2024-08-01", OTHER, OURS)], False),
        (
            [
                move(7, "2024-06-20", OURS, OTHER),
                move(7, "2024-08-01", OTHER, OURS),
                move(7, "2024-08-01", OURS, FOREIGN),
            ],
            True,
        ),
        # He played for us after that move, so it cannot be the one that took him away.
        ([move(7, "2024-05-01", OURS, OTHER)], False),
        ([move(7, "2024-07-01", FOREIGN, OTHER)], False),
        # His loan was ended and renewed on one day. The two rows cancel out.
        ([move(7, "2024-07-01", OURS, OTHER), move(7, "2024-07-01", OTHER, OURS)], False),
        ([move(7, "2024-07-01", OURS, OURS)], False),
        ([move(7, "2024-07-01", OURS, OTHER, doubtful=1)], False),
    ],
)
def test_a_man_is_gone_after_a_known_move_away_from_this_club(moves, left):
    games = [_game(100, _eleven(), bench=(12,)), _game(107, _eleven(13))]
    sold = [move(player, "2024-07-01", OURS, OTHER) for player in (12, 13, 99)]
    moves = TransferHistory([*moves, *sold], NUMBERS)
    # A substitute who never came on counts too. Man 99 was not on any of these sheets.
    assert moves.gone(1, NOW, games) == ({7, 12, 13} if left else {12, 13})
    assert moves.gone(1, NOW, []) == moves.gone(4, NOW, games) == frozenset()


def _clubs():
    """Ten matches of ours, and ten of one other club that we hold under two team rows."""
    ours = [_game(3 + 7 * i, _eleven(8) | ({12: 45} if i < 5 else {})) for i in range(10)]
    regular = [_game(60 + 7 * i, {21: 90, 22: 90 * (i % 2), 25: 90, 1: 90}) for i in range(10)]
    regular[3].minutes[21] = 120  # Extra time does not make more than one match.
    return {1: ours, 2: regular[::2], 3: regular[1::2]}


def _evidence(moves, *, at=NOW, missing=(), teams=None, numbers=NUMBERS):
    teams, asked = teams or _clubs(), []

    def recent(team, when):
        asked.append((team, when))
        return [game for game in teams.get(team, ()) if game.kickoff < when][:10]

    moves = moves if isinstance(moves, TransferHistory) else TransferHistory(moves, numbers)
    games = recent(1, at)
    values, who = moves.evidence(1, at, games, moves.gone(1, at, games), missing, recent, {})
    return values, who, asked[1:]


def test_minutes_that_went_and_minutes_that_came():
    moves = [
        move(8, "2024-08-30", OURS, OTHER),
        move(12, "2024-08-30", OURS, None),
        move(21, "2024-08-01", OTHER, OURS),
        move(22, "2024-08-01", OTHER, OURS),
        move(1, "2024-08-02", OTHER, OURS),  # Plays every minute here already.
        move(23, "2024-08-03", FOREIGN, OURS),  # We hold no match of his old club.
        move(24, "2024-08-03", None, OURS),
        move(25, "2024-06-01", OTHER, OURS),  # Longer here than these ten matches reach back.
        move(26, "2024-08-05", OTHER, OURS),
        move(26, "2024-08-06", OURS, FOREIGN),  # Gone again.
    ]
    values, who, asked = _evidence(moves)
    assert values["left_minutes"] == pytest.approx(1 + 5 * 45 / 900)
    assert values["joined_minutes"] == values["nominal_joined_minutes"] == pytest.approx(1.5)
    assert who["left"] == [dict(player_id=8, minutes=1.0), dict(player_id=12, minutes=0.25)]
    came = {man["player_id"]: man["minutes"] for man in who["joined"]}
    assert came == pytest.approx({1: 0.0, 21: 1.0, 22: 0.5, 23: None, 24: None})
    # His old club is asked as it was on the day he moved, under both of its team rows, once.
    assert sorted(asked) == [
        (team, utc(f"2024-08-0{day}T00:00Z")) for team in (2, 3) for day in (1, 2)
    ]
    # A newcomer on today's list does not play today. Leaving absences out puts him back.
    values, _, _ = _evidence(moves, missing=[21, 8])
    assert values["joined_minutes"] == pytest.approx(0.5)
    assert values["nominal_joined_minutes"] == pytest.approx(1.5)
    assert values["left_minutes"] == pytest.approx(1.25)


def test_several_rows_of_one_day_are_one_move():
    moves = [
        move(21, "2024-08-01", OTHER, OURS),
        move(21, "2024-08-01", OURS, None),  # Signed and released.
        move(22, "2024-08-01", OTHER, OURS),
        move(22, "2024-08-01", OTHER, FOREIGN),  # Two destinations: he left, not where to.
        move(25, "2024-08-01", OTHER, OURS),
        move(25, "2024-08-01", FOREIGN, OURS),  # Two origins: he is here, not from where.
    ]
    values, who, _ = _evidence(moves)
    assert who == dict(left=[], joined=[dict(player_id=25, minutes=None)])
    assert values["joined_minutes"] == values["nominal_joined_minutes"] == 0


def test_the_last_ten_matches_of_his_old_club_count_across_its_two_rows():
    teams = {
        1: _clubs()[1],
        2: [_game(80 + 7 * i, _eleven(30)) for i in range(10)],  # The older ones, without him.
        3: [_game(35 + 7 * i, _eleven(21)) for i in range(6)],
    }
    values, _, _ = _evidence([move(21, "2024-08-01", OTHER, OURS)], teams=teams)
    assert values["joined_minutes"] == pytest.approx(0.6)


def test_only_the_last_half_year_counts_and_starters_play_ninety_without_a_page():
    """Three matches within 180 days, one just outside, at his new club and at his old one."""
    ours = [_game(days, _eleven(12)) for days in (3, 90, 180)] + [_game(181, _eleven(13))]
    for game in ours:
        game.minutes.clear()
    moves = [
        move(12, "2024-08-30", OURS, OTHER),
        move(13, "2024-08-30", OURS, OTHER),  # Last seen 181 days ago.
        move(21, "2024-03-05", OTHER, OURS),  # The day of the oldest match that counts.
        move(22, "2024-03-04", OTHER, OURS),
    ]
    joined = utc("2024-03-05T00:00Z")
    for oldest, there in ((180, 1.0), (181, None)):
        old = [_game(days, _eleven(21, 22), now=joined) for days in (1, 2, oldest)]
        values, who, _ = _evidence(moves, teams={1: ours, 2: old})
        assert values["left_minutes"] == 1 and values["joined_minutes"] == (there or 0)
        assert who["left"] == [dict(player_id=12, minutes=1.0)]
        assert who["joined"] == [dict(player_id=21, minutes=there)]
    # Two matches in the half year are too few, however many came before them.
    few = {1: [ours[0], ours[1], *(_game(181 + i, _eleven(12)) for i in range(8))]}
    assert _evidence(moves, teams=few)[1] is None


def test_unknown_is_not_nobody():
    nobody = dict(left_minutes=0.0, joined_minutes=0.0, nominal_joined_minutes=0.0)
    listed = [move(99, "2024-08-01", OTHER, OURS, known="2024-08-31T23:59:59Z")]
    assert _evidence(listed)[0] == nobody
    # The list first names this club at the very moment of the question, or never. A row
    # with the same club twice names nobody's move.
    late = move(99, "2024-08-01", OTHER, OURS, known=NOW.isoformat())
    for moves in ([late], [move(98, "2024-08-01", OURS, OURS)], []):
        values, who, _ = _evidence([move(99, "2024-08-01", OTHER, FOREIGN), *moves])
        assert values == dict.fromkeys(nobody) and who is None
    assert _evidence(listed, numbers=((2, OTHER),))[0] == dict.fromkeys(nobody)
    short = _clubs()
    short[1] = short[1][:2]
    assert _evidence(listed, teams=short)[0] == dict.fromkeys(nobody)


def test_the_past_answers_the_same_without_what_came_later():
    rng = np.random.default_rng(263)
    clubs, days = [OURS, OTHER, FOREIGN, None], np.arange(200)
    rows = []
    for _ in range(400):
        date = utc("2024-02-20T00:00Z") + timedelta(days=int(rng.choice(days)))
        known = date + timedelta(days=int(rng.integers(1, 20)))
        origin, target = rng.choice(4, 2)
        rows.append(
            move(
                int(rng.integers(1, 30)),
                date.date().isoformat(),
                clubs[origin],
                clubs[target],
                known=known.isoformat(),
                doubtful=int(rng.integers(10) == 0),
            )
        )
    whole = TransferHistory(rows, NUMBERS)
    reversed_rows = TransferHistory(rows[::-1], NUMBERS[::-1])
    differ = 0
    for day in range(0, 90, 6):
        at = NOW - timedelta(days=day)
        cut = whole.truncated(at)
        known = [row for row in rows if utc(row[4]) < at]
        answers = [_evidence(x, at=at)[:2] for x in (whole, cut, reversed_rows)]
        answers.append(_evidence(known, at=at)[:2])
        assert all(answer == answers[0] for answer in answers)
        # The shortened list has forgotten what came later, whenever it is asked.
        later = at + timedelta(days=12)
        assert _evidence(cut, at=later)[:2] == _evidence(known, at=later)[:2]
        differ += answers[0] != _evidence(whole, at=later)[:2]
    assert differ > 5


def _engine(moves=None, **changes):
    from zucai.predict.goal_pricing.t164_players import _Squads

    engine, target, positions = _history(**changes)
    at, scores = target["kickoff_utc"], _scores()
    engine.pitch = SimpleNamespace(clocks=lambda members: [], page=lambda members, when: None)
    engine.scores_at, engine.pitch_receipts = lambda when: scores, {}
    if moves is not None:
        engine.transfers = TransferHistory(moves, NUMBERS, dict(sha256="0" * 64, rows=len(moves)))
        engine._played_before = {}
    squads = _Squads(
        {p: (p / 10, p / 12) for p in positions},
        {1: ()},
        expected.month_of(at),
        180,
        10,
        rosters={},
        player_positions=positions,
    )

    def slot(missing=(), details=True, late=timedelta(0)):
        return engine.evidence(target, 1, at + late, missing, None, squads, None, details=details)

    return engine, target, slot


def test_departed_men_are_neither_guessed_nor_missed():
    sold = [move(2, "2024-10-14", OURS, OTHER, known="2024-10-14T12:00:00Z")]
    plain, _, before = _engine()
    engine, target, after = _engine(sold)
    assert target["kickoff_utc"] == utc("2024-10-15T12:00Z")
    assert 2 in before()["expected_lineup"]["starters"]
    slot = after()
    guess = slot["expected_lineup"]
    assert 2 not in guess["starters"] and len(guess["starters"]) == 11
    # Without today's absences he is still gone. A listed man who left is not a missing man.
    assert 2 not in guess["without_missing"] and guess["would_start"] == []
    listed = after([2, 3])
    assert listed["expected_lineup"]["would_start"] == [3]
    assert listed["extras"]["absent_minutes"] == 1 == before([3])["extras"]["absent_minutes"]
    assert before([2, 3])["extras"]["absent_minutes"] == 2
    assert slot["extras"]["left_minutes"] == 1 and slot["extras"]["joined_minutes"] == 0
    assert slot["transfers"]["left"] == [dict(player_id=2, minutes=1.0)]
    assert slot["extras"]["defenders"] is None or slot["extras"]["defenders"] <= 0
    # Known on the day itself is too late: nobody could have read it before the match.
    late = [move(2, "2024-10-14", OURS, OTHER, known=target["kickoff_utc"].isoformat())]
    assert _engine(late)[2]()["expected_lineup"] == before()["expected_lineup"]
    assert "transfers" not in before() and "left_minutes" not in before()["extras"]
    assert engine.receipts()["transfers"] == dict(sha256="0" * 64, rows=1)
    assert "transfers" not in plain.receipts()
    training = after(details=False)
    assert "transfers" not in training
    assert training["extras"].items() <= slot["extras"].items()


def test_nothing_learned_after_the_kickoff_is_used():
    """However late a match is asked about, only what was known before it counts."""
    sold = [move(2, "2024-10-14", OURS, OTHER, known="2024-10-15T12:00:01Z")]
    engine, target, slot = _engine(sold)
    kickoff, late = target["kickoff_utc"], timedelta(days=30)
    assert slot(late=late) == slot()
    assert slot(late=late)["extras"]["left_minutes"] is None
    assert engine.transfers.gone(1, kickoff + late, engine.recent(1, kickoff)) == {2}


def test_a_man_who_left_while_he_was_out_does_not_return():
    sold = [move(3, "2024-10-14", OURS, OTHER, known="2024-10-14T12:00:00Z")]
    for moves, back in ((None, [3, 4]), (sold, [4])):
        engine, target, slot = _engine(moves)
        engine.recent(1, target["kickoff_utc"])[0].missing.update((3, 4))
        assert slot()["expected_lineup"]["returning"] == back


def test_the_guess_is_taught_with_the_same_men_it_is_made_from():
    """Man 2 leaves on the eve of match 289. Until then he is a candidate."""
    sold = [move(2, "2024-10-14", OURS, OTHER, known="2024-10-14T12:00:00Z")]
    engine, target, _ = _engine(sold)
    rows = [row for _, row, _ in (ref for ref, _ in engine.teams[1])]
    at = target["kickoff_utc"]
    for row, there in ((rows[270], True), (rows[288], False)):
        kickoff = row["kickoff_utc"]
        ids, x = engine._label_design(row, "home", set())
        assert (2 in ids) == there
        lines = engine.positions(expected.month_of(kickoff))
        result = engine._predict(row, 1, kickoff, engine.recent(1, kickoff), (), lines, False)
        assert (2 in result["starters"]) == there
        kept = engine._pending[row["match_id"], 1]
        assert kept[4] == ids and np.array_equal(kept[5], x)
        # The kept design is the one the later label join reads.
        again, same = engine._label_design(row, "home", set())
        assert again is kept[4] and same is kept[5]
    changed = engine.models_at(expected.month_of(at) + timedelta(days=31))
    assert changed != _engine()[0].models_at(expected.month_of(at) + timedelta(days=31))


def _slot(left, joined, nominal=None):
    nominal = joined if nominal is None else nominal
    return dict(
        extras=dict(left_minutes=left, joined_minutes=joined, nominal_joined_minutes=nominal)
    )


def test_columns_can_only_cost_the_team_that_lost_men_and_help_the_one_that_gained():
    trial, two = _trial(("transfers",)), ((1, 1), (1, 1))
    names = [f"{who}_{what}_minutes" for what in ("left", "joined") for who in ("own", "other")]
    flags, signals = model._full_personnel_fields(trial)
    # The slopes of the last columns cannot go below 0.
    assert signals[-4:] == tuple(names)

    def columns(home, away, counts=two, **options):
        options = dict(use_absences=True, disabled=set()) | options
        rows = model._full_personnel_columns(trial, counts, dict(home=home, away=away), **options)
        rows = [dict(zip((*flags, *signals), row, strict=True)) for row in rows]
        return [[row[name] for name in names] for row in rows], [
            [row[f"{name}_known"] for name in names] for row in rows
        ]

    values, known = columns(_slot(2.0, 0.5), _slot(0.25, 3.0))
    assert values == [[-2.0, 0.25, 0.5, -3.0], [-0.25, 2.0, 3.0, -0.5]]
    assert known == [[1] * 4] * 2
    # Needs no absence list of today. An unknown side is not a side that nobody left.
    unlisted = ((np.nan, 1), (1, np.nan))
    values, known = columns(_slot(None, None), _slot(0.25, 3.0), unlisted)
    assert values == [[0, 0.25, 0, -3.0], [-0.25, 0, 3.0, 0]]
    assert known == [[0, 1, 0, 1], [1, 0, 1, 0]]
    listed = _slot(2.0, 0.5, nominal=1.5)
    assert columns(listed, _slot(0.25, 3.0))[0][0][2] == 0.5
    assert columns(listed, _slot(0.25, 3.0), use_absences=False)[0][0][2] == 1.5
    # Leagues do not lend these slopes to cups. Cups have enough of their own.
    assert not {*names} & model._LEAGUE_TAUGHT
    before = sum(model._full_personnel_fields(_trial(BEFORE)), ())
    after = sum(model._full_personnel_fields(_trial(AFTER)), ())
    added = [name for name in after if name not in before]
    assert added == [f"{name}_known" for name in names] + names
    assert [name for name in after if name in before] == [*before]


def test_only_a_version_that_reads_transfers_opens_the_list(injury_database):
    from test_t263_on_pitch import _small_fold

    context, target = _small_fold(injury_database, component_cache={}, feature_cache={})
    fold, targets = context.fold, [target]
    before = fold.inputs(_trial(BEFORE), targets)[0]
    assert "transfers" not in json.dumps(before, default=str)
    assert "left_minutes" not in json.dumps(before, default=str)
    (injury_database.parent / MANIFEST).unlink()
    with pytest.raises(TransfersMissing, match="转会名单"):
        fold.inputs(_trial(AFTER), targets)
    write_transfers(injury_database.parent)
    after = fold.inputs(_trial(AFTER), targets)[0]
    for side in ("home", "away"):
        extras = after["personnel"][side]["extras"]
        for name in ("left_minutes", "joined_minutes", "nominal_joined_minutes"):
            assert extras.pop(name) is None  # The made-up list names other clubs.
        assert after["personnel"][side].pop("transfers") is None
    assert after == before
    # The training rows of both versions go through one cache.
    row, trials = fold.rows[-1], (_trial(BEFORE), _trial(AFTER))
    kept = [fold._training_evidence(trial, row, row["kickoff_utc"]) for trial in trials]
    assert kept[0] is not kept[1] and fold.personnel_cache_hits == 0


def test_a_past_cutoff_drops_later_rows_of_the_list(injury_database):
    early, late = move(8, "2024-08-01", OURS, OTHER), move(9, "2024-09-20", OURS, OTHER)
    write_transfers(injury_database.parent, early, late)
    players = PlayerHistory.read(injury_database, full_metrics=True)
    whole, past = (archive.transfers._moves for archive in (players, players.truncated(NOW)))
    assert (whole[:, 0].tolist(), past[:, 0].tolist()) == ([8, 9], [8])


def test_a_damaged_list_is_a_missing_list(injury_database):
    shard = write_transfers(injury_database.parent)
    assert TransferHistory.read(injury_database).receipt == dict(sha256=shard["sha256"], rows=1)
    path = list_files(injury_database.parent)[1]
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(TransfersMissing, match="SHA256"):
        TransferHistory.read(injury_database)
    path.unlink()
    with pytest.raises(TransfersMissing, match="本地缺少"):
        TransferHistory.read(injury_database)


@pytest.mark.parametrize(
    "damage", [None, "no description", "no shard", "wrong bytes", "something nobody thought of"]
)
def test_restore_puts_the_list_beside_the_database_and_never_fails_for_it(
    technical_case, tmp_path, damage, caplog
):
    frozen, manifest, release, _ = technical_case
    root, store = tmp_path / "restored", tmp_path / "kept"
    root.mkdir(), store.mkdir()
    shard = write_transfers(store)
    if damage != "no description":
        (root / "state").mkdir()
        (root / MANIFEST).write_bytes((store / MANIFEST).read_bytes())
    asked = []

    def download(tag, name, path):
        if name != shard["name"]:
            return release.download(tag, name, path)
        asked.append((tag, name))
        if damage == "no shard":
            raise OSError("附件取不到")
        if damage == "something nobody thought of":
            raise KeyError(name)
        packed = list_files(store)[1].read_bytes()
        path.write_bytes(packed[::-1] if damage == "wrong bytes" else packed)
        return path

    with caplog.at_level(logging.WARNING):
        inputs = technical.restore_technical_database(
            frozen, root / "zucai.db", manifest, release=SimpleNamespace(download=download)
        )
    assert technical.read_technical_inputs(root / "zucai.db") == inputs
    assert len(asked) == (damage != "no description")
    assert ("转会名单没有还原" in caplog.text) == bool(damage)
    if damage is None:
        assert TransferHistory.read(root / "zucai.db").receipt["rows"] == 1
    else:
        with pytest.raises(TransfersMissing):
            TransferHistory.read(root / "zucai.db")


@pytest.mark.parametrize("seconds", [60, 0.001])
def test_a_list_that_hangs_costs_the_day_only_the_list(daily_job, monkeypatch, caplog, seconds):
    archive, params, state, release = daily_job
    shard = write_transfers(archive)
    kept = release.root / shard["tag"] / shard["name"]
    kept.parent.mkdir(parents=True, exist_ok=True)
    list_files(archive)[1].rename(kept)
    feed = json.loads((archive / "feed_manifest.json").read_bytes())
    feed["files"][MANIFEST] = sha256((archive / MANIFEST).read_bytes()).hexdigest()
    (archive / "feed_manifest.json").write_text(json.dumps(feed), encoding="utf-8")
    commit_report(archive, (DAILY_NOW - timedelta(seconds=30)).isoformat())
    monkeypatch.setattr(job_technical, "TRANSFER_SECONDS", seconds)
    with caplog.at_level(logging.WARNING):
        result = cloud_predict.run(
            archive, params, "263-1", production_state=state, technical_cache=release.root
        )
    # The sample is too small for t148-v1. The version before it reads the same library.
    assert (result["formal_model"], result["formal_model_version"]) == ("goal-pricing", "t142-v1")
    root = state / "technical"
    assert "reason" not in json.loads((root / "receipt.json").read_bytes())
    assert ("转会名单没有还原" in caplog.text) == (seconds < 1)
    if seconds < 1:
        with pytest.raises(TransfersMissing):
            TransferHistory.read(root / "restored.db")
    else:
        assert TransferHistory.read(root / "restored.db").receipt["rows"] == 1


def test_an_archive_from_before_the_list_fetches_nothing(daily_job, monkeypatch):
    archive, params, state, release = daily_job
    started = []
    monkeypatch.setattr(job_technical, "_fetch_transfers", started.append)
    cloud_predict.run(
        archive, params, "263-1", production_state=state, technical_cache=release.root
    )
    assert "reason" not in json.loads((state / "technical/receipt.json").read_bytes())
    assert not started


def test_restore_command_takes_the_list_along(technical_case, tmp_path):
    frozen, manifest, release, _ = technical_case
    shard = write_transfers(tmp_path)
    description, packed = list_files(tmp_path)
    (manifest.parent / description.name).write_bytes(description.read_bytes())
    kept = release.root / shard["tag"] / shard["name"]
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(packed.read_bytes())
    out = tmp_path / "restored"
    options = {"database": frozen, "manifest": manifest, "shard-cache": release.root, "out": out}
    assert not technical.main([f"--{name}={value}" for name, value in options.items()])
    assert TransferHistory.read(out / "zucai.db").receipt["rows"] == 1


def test_an_exam_records_the_list_it_read(tmp_path):
    from zucai.predict.goal_pricing.t245_restore import ROWS, sidecars

    audits = [f"state/audit/{name}_ingest_audit.csv" for name in ("injuries", "stats")]
    (tmp_path / "state/audit").mkdir(parents=True)
    for name in (ROWS, *audits):
        (tmp_path / name).write_text(name, encoding="utf-8")
    database = tmp_path / "zucai.db"
    assert {*sidecars(database)} == {ROWS, *audits}  # An archive from before this list.
    write_transfers(tmp_path)
    _, shard = list_files(tmp_path)
    found = sidecars(database)
    assert {*found} == {ROWS, *audits, MANIFEST, f"state/{shard.name}"}
    assert found[f"state/{shard.name}"] == sha256(shard.read_bytes()).hexdigest()
    shard.unlink()
    with pytest.raises(FileNotFoundError):
        sidecars(database)


def test_an_exam_stops_when_its_list_cannot_be_fetched(tmp_path, monkeypatch):
    from test_t263_halves import write_halves
    from test_t263_strictness import write_referees
    from zucai import cloud_feeds
    from zucai.predict.goal_pricing import t245_restore

    kept, asked = tmp_path / "kept", []
    kept.mkdir()
    write_transfers(kept)

    def feeds(archive, source):
        source.write_bytes(b"")
        write_referees(source.parent)
        write_halves(source.parent)
        if archive == kept:
            (source.parent / MANIFEST).write_bytes((archive / MANIFEST).read_bytes())

    def lost(tag, name, path):
        asked.append(name)
        raise OSError("附件取不到")

    def restore(*args, transfers=True, **kwargs):
        # No warn-and-continue pass before the exam's one mandatory download.
        assert transfers is False

    monkeypatch.setattr(cloud_feeds, "restore_feeds", feeds)
    monkeypatch.setattr(technical, "restore_technical_database", restore)
    release = SimpleNamespace(download=lost)
    for archive in (tmp_path / "older", kept):
        root = tmp_path / f"root-{archive.name}"
        root.mkdir()
        if archive == kept:
            with pytest.raises(OSError, match="附件取不到"):
                t245_restore._restore(archive, root, release)
        else:
            t245_restore._restore(archive, root, release)
            assert not asked and not (root / "feeds.db").exists()
    assert len(asked) == 1


def test_report_says_where_the_moves_were_known():
    from zucai.predict.goal_pricing.t182_selection_audit import _availability

    target, venues = dict(home_id=1, away_id=2), SimpleNamespace(classify=lambda row: None)
    rest = dict(motivation={}, absence={}, form=dict.fromkeys(("home", "away"), dict(windows={})))
    for left, known in ((0.0, True), (0.4, True), (None, False)):
        inputs = dict(rest, personnel=dict(home={}, away=_slot(left, 0.0)))
        found = _availability(target, inputs, (set(), set(), set(), set()), venues)
        assert found["transfers"] is known


def test_health_check_counts_the_sides_and_the_men_by_year(monkeypatch):
    from zucai.predict.goal_pricing.health_report import _added

    class Reader:
        def __init__(self, *_):
            self.teams = _clubs()

        def recent(self, team, at):
            return [game for game in self.teams.get(team, ()) if game.kickoff < at][:10]

    monkeypatch.setattr(health_inputs, "ExpectedLineups", Reader)
    moves = TransferHistory(
        [move(8, "2024-08-30", OURS, OTHER), move(21, "2024-08-01", OTHER, OURS)],
        NUMBERS,
        dict(sha256="0" * 64, rows=2),
    )
    rows = [
        dict(match_id="x", home_id=1, away_id=9, kickoff_utc=NOW),
        dict(match_id="y", home_id=1, away_id=1, kickoff_utc=NOW - timedelta(days=10)),
    ]
    found = health_inputs._transfers(SimpleNamespace(transfers=moves), rows, NOW)
    assert found == dict(rows=2, years={"2024": dict(sides=3, left=pytest.approx(1 / 3), joined=1)})
    added = dict(years={}, month_utc="2025-03", on_pitch={}, absent_minutes=dict(sides=0))
    assert _added(added | dict(transfers=found))[-1] == "| 2024 | 3 | 0.33 | 1.00 |"

    class Unread:
        @property
        def transfers(self):
            raise TransfersMissing("库旁边没有")

    found = health_inputs._transfers(Unread(), rows, NOW)
    assert found == dict(reason="库旁边没有")
    assert _added(added | dict(transfers=found))[-1] == "转会没数：库旁边没有。"


def test_daily_note_never_says_nothing_moved_when_a_listed_newcomer_did():
    from zucai.digest_absences import _expected_note

    names = ("expected_own_attack", "expected_other_defense", "own_absent_minutes")
    idle = dict.fromkeys(names, 0.0)
    assert "缺阵没有改动预测" in _expected_note(_match(0.2, 0.2, (0.1, 0.1), **idle))
    weights = idle | dict(own_joined_minutes=0.01)
    assert "缺阵没有改动预测" not in _expected_note(_match(0.2, 0.2, (0.1, 0.1), **weights))


def test_formal_run_without_the_list_hands_over_to_the_version_before(monkeypatch):
    from zucai.digest_views import formal_fallback_lines
    from zucai.predict.goal_pricing import formal

    def unread(*_, **__):
        raise TransfersMissing("库旁边没有")

    monkeypatch.setattr(formal.daily, "build_attachments", unread)
    with pytest.raises(formal.FormalGoalPricingError, match="库旁边没有") as failed:
        formal.build_formal_batches(
            None, [], "1-1", technical=None, code_sha="a" * 40, requested_version="t142-v1"
        )
    assert failed.value.reason_code == "goal_pricing_transfers_missing"
    lines = formal_fallback_lines(
        dict(
            formal_fallback_reason="goal_pricing_transfers_missing",
            previous_model_version="t164-v1",
            formal_model="goal-pricing",
            formal_model_version="t164-v1",
        )
    )
    assert lines[0].startswith("新模型本班未生成（转会名单没有还原") and "t164-v1 顶班" in lines[0]
    assert "goal_pricing_transfers_missing" not in technical.TECHNICAL_RESTORE_REASONS


def test_team_numbers_come_from_the_team_row_of_a_line_up_page(tmp_path):
    write_transfers(tmp_path)
    rows = [("apif", "team", 1, 11), ("apif", "team", 1, 11), ("apif", "team", 2, 22)]
    # Another source, a player's row, and pages that lack one of the two numbers.
    rows += [("fdorg", "team", 1, 99), ("apif", "start", 2, 98)]
    rows += [("apif", "team", None, 33), ("apif", "team", 3, None)]
    with closing(sqlite3.connect(tmp_path / "zucai.db")) as db, db:
        db.execute("CREATE TABLE match_lineups (provider, role, team_id, provider_team_id)")
        db.executemany("INSERT INTO match_lineups VALUES (?, ?, ?, ?)", rows)
    assert TransferHistory.read(tmp_path / "zucai.db").numbers == {1: 11, 2: 22}


@pytest.mark.parametrize("damage", ["missing", "hash"])
def test_bad_transfer_manifest_leaves_the_pinned_technical_rows_usable(
    tmp_path, monkeypatch, caplog, damage
):
    from zucai import publication_history
    from zucai.stats_archive import ROWS_MANIFEST

    rows = b"pinned technical rows"
    files = {ROWS_MANIFEST: sha256(rows).hexdigest(), MANIFEST: "0" * 64}
    feed = json.dumps({"files": files}).encode()
    commit = "a" * 40
    run = {"feed_snapshot": {"commit": commit}, "feed_manifest_sha256": sha256(feed).hexdigest()}

    def read(root, command, *args):
        if command == "merge-base":
            return
        if args == (f"{commit}:{MANIFEST}",):
            if damage == "missing":
                raise publication_history.PublicationHistoryError("no such file")
            return b"unverified transfer manifest"
        return {f"{commit}:feed_manifest.json": feed, f"{commit}:{ROWS_MANIFEST}": rows}[args[0]]

    monkeypatch.setattr(publication_history, "git_read", read)
    with caplog.at_level(logging.WARNING):
        path, digest = cloud_predict._goal_pricing_technical_source(
            None, run, tmp_path, restore=True
        )
    assert path.read_bytes() == rows and digest == files[ROWS_MANIFEST]
    assert not (tmp_path / MANIFEST).exists()
    assert caplog.text.count("转会名单没有还原") == 1
