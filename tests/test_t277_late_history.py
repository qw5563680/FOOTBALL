"""T277: the full version reads old matches that were stored late. Older versions do not."""

import json
from pathlib import Path

import pandas as pd
import pytest

import test_t245_full_replay as full_replay
from test_injuries_storage import injury_database as injury_database
from test_t142_history import KICKOFF, TEAMS, _coach, _fixture, _stat
from test_t142_history import db_session as db_session
from test_t164_players import _past_players
from test_t164_version_parameters import selected_document
from test_t185_health_check import _run as run_health_check
from test_t212_cache_order import archive as archive
from test_t245_full_replay import inputs as inputs
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result, Team
from zucai.predict.goal_pricing import history, t164_context, t164_daily, t164_replay
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.version_parameters import write_version_parameters
from zucai.result_source_identity import record_result_identity
from zucai.result_source_links import record_result_link

MONDAY = pd.Timestamp("2026-08-10T12:00Z")  # KICKOFF is the Tuesday before.
INSTANT = pd.Timedelta(microseconds=1)
WEEK = pd.Timedelta(days=7)
LATE = pd.Timedelta(days=120)


def _corpora(session):
    session.flush()
    return history.HistoryCorpus(session), history.HistoryCorpus(session, date_late=True)


def _ids(corpus, at):
    return [row["match_id"] for row in corpus.view(at)]


@pytest.mark.parametrize("cause", ["identity", "result"])
def test_match_known_months_later_counts_from_the_next_monday(db_session, cause):
    late = dict(identity=KICKOFF + LATE, result=KICKOFF + pd.Timedelta(hours=4))
    for team in TEAMS:
        db_session.get(Team, team).aliases = [f"apif:美职:team:{team}"]
    match = _fixture(
        db_session,
        "apif:12",
        league="美职",
        available=KICKOFF + LATE if cause == "result" else None,
    )
    record_result_identity(db_session, match, late[cause])
    plain, dated = _corpora(db_session)
    assert _ids(plain, KICKOFF + LATE) == [] and _ids(plain, KICKOFF + LATE + INSTANT) != []
    assert _ids(dated, MONDAY) == [] and _ids(dated, MONDAY + INSTANT) == [match.match_id]
    [then], [today] = dated.view(MONDAY + INSTANT), plain.view(KICKOFF + LATE + INSTANT)
    assert (then["home_goals"], then["away_goals"]) == (today["home_goals"], today["away_goals"])
    assert plain.dated_late is None and dated.dated_late == dict(results={"美职": 1}, proofs=0)


def test_late_proof_lends_technical_rows_from_the_same_monday(db_session):
    fd, api = _fixture(db_session, "fd:E0:one"), _fixture(db_session, "apif:172")
    record_result_link(db_session, api, fd, KICKOFF + LATE)
    _stat(db_session, api, "expected_goals", "home", 24 * 200, 1.3)
    _coach(db_session, api, "away", 24 * 200, 55)
    plain, dated = _corpora(db_session)
    # Without its proof the provider row stays a match of its own.
    assert len(plain.view(MONDAY + INSTANT)) == len(dated.view(MONDAY)) == 2
    [row] = dated.view(MONDAY + INSTANT)
    assert row["member_ids"] == (api.match_id, fd.match_id)
    assert row["home_stats"] == {"expected_goals": 1.3} and row["away_coach_id"] == 55
    [today] = plain.view(KICKOFF + LATE + INSTANT)
    assert {k: v for k, v in row.items() if "utc" not in k} == {
        k: v for k, v in today.items() if "utc" not in k
    }
    assert dated.dated_late == dict(results={}, proofs=1)


def test_rows_known_within_a_week_keep_their_own_time(db_session):
    fd = _fixture(db_session, "fd:E0:one", available=KICKOFF + WEEK)
    api = _fixture(db_session, "apif:172")
    record_result_link(db_session, api, fd, KICKOFF + WEEK)
    later = _fixture(db_session, "fd:E0:two", KICKOFF + pd.Timedelta(days=1))
    plain, dated = _corpora(db_session)
    assert dated.dated_late == dict(results={}, proofs=0)
    pd.testing.assert_frame_equal(plain._results, dated._results)
    assert plain._links == dated._links
    for at in (KICKOFF + WEEK, KICKOFF + WEEK + INSTANT, MONDAY + INSTANT):
        assert plain.view(at) == dated.view(at)
    assert later.match_id in _ids(dated, KICKOFF + pd.Timedelta(days=2))


def test_lottery_rows_with_an_fd_counterpart_keep_their_older_clock(db_session):
    # T126 lets them count from three hours after kickoff, before that Monday.
    _fixture(db_session, "jc:one", available=KICKOFF + LATE, counterpart="fd:E0:gone")
    _fixture(db_session, "jc:two", KICKOFF + pd.Timedelta(days=1), available=KICKOFF + LATE)
    plain, dated = _corpora(db_session)
    early = KICKOFF + pd.Timedelta(hours=4)
    assert _ids(plain, early) == _ids(dated, early) == ["jc:one"]
    assert _ids(plain, MONDAY + INSTANT) == ["jc:one"]
    assert _ids(dated, MONDAY + INSTANT) == ["jc:one", "jc:two"]
    assert dated.dated_late["results"] == {"离线赛事": 1}


def test_a_late_shootout_is_dated_like_its_score(db_session):
    # T215-2 adds this clock to the rows. Here it is set by hand.
    soon, late = KICKOFF + pd.Timedelta(days=2), KICKOFF + LATE
    clocks = {
        "fd:1": (soon, soon),
        "fd:2": (soon, late),
        "fd:3": (late, late),
        "fd:4": (late, None),
        "jc:5": (late, late),
    }
    for key, (score, _) in clocks.items():
        counterpart = "fd:E0:gone" if key == "jc:5" else None
        _fixture(db_session, key, available=score, counterpart=counterpart)
    db_session.flush()
    corpus = history.HistoryCorpus(db_session)
    shootouts = [clocks[key][1] for key in corpus._results.match_id]
    rows = corpus._results.assign(penalties_available_utc=pd.Series(shootouts, dtype=object))
    dated, _ = history._date_results(corpus._fixtures, rows)
    found = {row.match_id: row for row in dated.itertuples()}
    assert {key: row.available_utc for key, row in found.items()} == {
        "fd:1": soon,
        "fd:2": soon,
        "fd:3": MONDAY,
        "fd:4": MONDAY,
        "jc:5": late,  # T126 has its own clock for this row.
    }
    assert {key: row.penalties_available_utc for key, row in found.items()} == {
        "fd:1": soon,
        "fd:2": MONDAY,
        "fd:3": MONDAY,
        "fd:4": None,
        "jc:5": late,
    }
    assert rows.penalties_available_utc.tolist() == shootouts


def test_late_ruling_on_one_match_booked_twice_moves_with_its_matches(db_session):
    first = _fixture(db_session, "apif:1")
    second = _fixture(db_session, "apif:2", KICKOFF + pd.Timedelta(days=1))
    db_session.flush()
    corpus = history.HistoryCorpus(db_session)
    pair = dict(match_ids=[first.match_id, second.match_id], decision="same", decision_id="x")
    late, soon = (KICKOFF + LATE).isoformat(), (KICKOFF + pd.Timedelta(days=3)).isoformat()
    corpus._results.attrs["cross_day_decisions"] = [
        dict(pair, effective_utc=late),
        dict(pair, effective_utc=soon),
    ]
    results, _ = history._date_results(corpus._fixtures, corpus._results)
    rulings = results.attrs["cross_day_decisions"]
    assert [pd.Timestamp(row["effective_utc"]) for row in rulings] == [MONDAY, pd.Timestamp(soon)]


def test_pruned_copy_reads_the_same_and_nothing_from_the_future(db_session):
    fd, api = _fixture(db_session, "fd:E0:one"), _fixture(db_session, "apif:172")
    record_result_link(db_session, api, fd, KICKOFF + LATE)
    _stat(db_session, api, "shots", "home", 24 * 200, 5)
    _fixture(db_session, "fd:E0:two", KICKOFF + pd.Timedelta(days=5), available=KICKOFF + LATE)
    _, dated = _corpora(db_session)
    for cutoff in (MONDAY, MONDAY + INSTANT, KICKOFF + LATE):
        rows = dated.view(cutoff)
        assert dated.truncated(cutoff).view(cutoff) == rows
        assert history.future_rows_used(rows, cutoff) == 0


def test_players_reach_the_old_match_through_a_late_proof(injury_database):
    _past_players(injury_database)  # The page of this match is stored with fd:older.
    kickoff = pd.Timestamp("2024-08-20T12:00Z")
    engine = get_engine(injury_database)
    try:
        with session_scope(engine) as session:
            old = session.get(Match, "fd:older")
            twin = Match(
                match_id="fdorg:55",
                source="fdorg",
                league=old.league,
                home_team_id=old.home_team_id,
                away_team_id=old.away_team_id,
                kickoff_utc=old.kickoff_utc,
                status="finished",
            )
            session.add(twin)
            session.flush()
            record_result_link(session, twin, old, kickoff + LATE)
    finally:
        engine.dispose()
    monday = pd.Timestamp("2024-08-26T12:00Z")
    plain = PlayerHistory.read(injury_database, full_metrics=True)
    dated = PlayerHistory.read(injury_database, full_metrics=True, date_late=True)
    row = dict(plain._fixtures["fdorg:55"], match_id="fdorg:55")
    assert plain._members(row, kickoff + LATE) == ("fdorg:55",)
    assert dated._members(row, monday) == ("fdorg:55",)
    for history_, at in ((dated, monday + INSTANT), (plain, kickoff + LATE + INSTANT)):
        assert history_._members(row, at) == ("fd:older", "fdorg:55")
        assert len(history_._appearances(("fd:older", "fdorg:55"), "home", kickoff, at)) == 11
    assert dated.truncated(monday)._members(row, monday) == ("fdorg:55",)


class _Read(Exception):
    pass


@pytest.mark.parametrize("version, asked", [("t164-v99", True), ("t164-pre", False)])
def test_only_the_full_version_asks_for_it(inputs, monkeypatch, tmp_path, version, asked):
    seen = []

    def read(database, **options):
        seen.append(options)
        raise _Read

    # The replay and the daily run of one version read the same history.
    monkeypatch.setattr(full_replay, "VERSION", version)
    monkeypatch.setattr(t164_replay, "load_corpus", read)
    monkeypatch.setattr(t164_daily, "load_corpus", read)
    with pytest.raises(_Read):
        inputs("stopped")
    profile = t164_replay.FULL_METRIC_PROFILE if asked else t164_replay.LEGACY_METRIC_PROFILE
    chosen = dict(selected_document(), model_version=version)
    write_version_parameters(
        tmp_path / "chosen.json", chosen | ({"metric_profile": profile} if asked else {})
    )
    with pytest.raises(_Read):
        t164_daily.build_attachments(
            "unused",
            [],
            "1-1",
            code_sha="a" * 40,
            formal_seconds=None,
            technical=None,
            requested_version=version,
            params_path=tmp_path / "chosen.json",
        )
    options = dict(with_absences=True, date_late=asked)
    daily_options = options.copy()
    if "new_teams" in history.load_corpus.__kwdefaults__:
        # T237-4 adds a separate switch for the daily run only.
        daily_options["new_teams"] = True
    assert seen == [options, daily_options]

    monkeypatch.setattr(PlayerHistory, "read", read)
    worker = object.__new__(t164_replay.Replay)
    worker.database, worker._players, worker.metric_profile = "unused", None, profile
    with pytest.raises(_Read):
        worker._player_history()
    players = dict(with_absences=True, full_metrics=asked, date_late=asked)
    assert seen.pop() == players
    if asked:
        with pytest.raises(_Read):
            t164_context.prepare_fold(
                None,
                MONDAY,
                parameters=None,
                schedule=None,
                zones=None,
                database="unused",
                metric_profile=profile,
            )
        assert seen.pop() == players


def test_health_check_reads_like_the_full_version(injury_database, monkeypatch, tmp_path):
    seen = []

    def watch(owner, name):
        real = getattr(owner, name)

        def read(*args, **options):
            seen.append((name, options.get("date_late")))
            return real(*args, **options)

        monkeypatch.setattr(owner, name, read)

    watch(history, "load_corpus")
    watch(PlayerHistory, "read")
    run_health_check(injury_database, tmp_path)
    assert seen == [("load_corpus", True), ("read", True)]


def test_final_replay_says_what_it_moved(inputs, archive):
    engine = get_engine(archive)
    try:
        with session_scope(engine) as session:
            moved = session.query(Result).filter(Result.match_id == "fd:older").one_or_none()
            assert moved is None or moved.available_utc
    finally:
        engine.dispose()
    out = inputs("told")
    background = json.loads((out / "manifest.json").read_bytes())["data_background"]
    assert set(background["dated_late"]) == {"results", "proofs"}
    assert "按随后周一 12:00 UTC 可知计" in background["delay_text"]
    assert "回放到这些赛果真正可知之前无法使用它们" not in background["delay_text"]
    assert background["delay_text"] in (out / "README.md").read_text(encoding="utf-8")


def test_the_formal_daily_forecast_never_mentions_the_switch():
    source = Path(history.__file__).parents[2]
    users = {p.name for p in source.rglob("*.py") if "date_late" in p.read_text(encoding="utf-8")}
    assert users == {
        "history.py",
        "t164_context.py",
        "t164_daily.py",
        "t164_players.py",
        "t164_replay.py",
        "health_check.py",
    }
    assert history.load_corpus.__kwdefaults__["date_late"] is False
    assert PlayerHistory.read.__func__.__kwdefaults__["date_late"] is False


def test_no_score_time_or_proof_time_is_invented(db_session):
    first = _fixture(db_session, "fd:E0:a")
    second = _fixture(db_session, "apif:1")
    db_session.flush()
    corpus = history.HistoryCorpus(db_session)
    results = corpus._results.copy()
    results.loc[results.match_id == first.match_id, "available_utc"] = pd.NaT
    dated, counts = history._date_results(corpus._fixtures, results)
    pd.testing.assert_frame_equal(dated, results)
    assert counts == {}
    links = [(first.match_id, second.match_id, None)]
    assert history._date_links(corpus._fixtures, links) == links


def test_later_kickoff_sets_both_the_seven_day_limit_and_the_monday():
    sunday = MONDAY - pd.Timedelta(hours=13)
    monday = sunday + pd.Timedelta(hours=2)
    fixtures = {"a": {"kickoff_utc": sunday}, "b": {"kickoff_utc": monday}}
    boundary = monday + WEEK
    for left, right in (("a", "b"), ("b", "a")):
        proof = (left, right, boundary)
        after = (left, right, boundary + INSTANT)
        assert history._date_links(fixtures, [proof, after]) == [
            proof,
            (left, right, MONDAY + WEEK),
        ]
    early = "2026-08-12T14:00:00.000000Z"
    rows = pd.DataFrame(
        [
            dict(
                source="fd",
                league="英超",
                kickoff_utc=sunday,
                available_utc=MONDAY,
                counterpart_id=None,
            )
        ]
    )
    rows.attrs["cross_day_decisions"] = [
        dict(match_ids=["a", "b"], effective_utc=early),
        dict(match_ids=["a", "b"], effective_utc=(monday + LATE).isoformat()),
    ]
    dated, _ = history._date_results(fixtures, rows)
    first, second = dated.attrs["cross_day_decisions"]
    assert first["effective_utc"] == early
    assert pd.Timestamp(second["effective_utc"]) == MONDAY + WEEK
    assert rows.attrs["cross_day_decisions"][1]["effective_utc"] == (monday + LATE).isoformat()
