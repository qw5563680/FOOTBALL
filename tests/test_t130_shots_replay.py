import json
import socket
from datetime import timedelta
from math import log
from pathlib import Path

import numpy as np
import pytest
import requests
from sqlalchemy import event
from sqlalchemy.engine import Engine

from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, MatchStat, Result, Team
from zucai.predict.backtest import evaluate, read_history
from zucai.predict.base import utc
from zucai.predict.derive import crs, had, ttg
from zucai.predict.dixon_coles import DixonColes
from zucai.predict.experiments.shots_data import CONSERVATIVE, ShotHistory
from zucai.predict.experiments.shots_fit import fit_hybrid

FIXTURES = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "t33"
TRIAL_START = "2024-06-30"
TRIAL_END = "2024-07-23"
BACKFILL_CAPTURE = utc("2026-11-04T12:00Z")


@pytest.fixture
def replays(tmp_path):
    database = tmp_path / "offline snapshot #130.sqlite"
    engine = get_engine(database)
    init_db(engine)
    samples = json.loads((FIXTURES / "intensity.json").read_bytes())["rows"][:44]
    names = json.loads((FIXTURES / "timeline.json").read_bytes())["teams"]
    with session_scope(engine) as session:
        teams = {name: Team(name=name) for name in names}
        session.add_all(teams.values())
        session.flush()
        for i, sample in enumerate(samples):
            kickoff = utc("2024-06-05T15:00Z") + timedelta(days=i)
            home, away = names[i % 3], names[(i + 1) % 3]
            key = f"fd:synthetic-{i:02}"
            session.add(
                Match(
                    match_id=key,
                    source="fd",
                    league="英超",
                    status="finished",
                    home_team_id=teams[home].id,
                    away_team_id=teams[away].id,
                    kickoff_utc=kickoff,
                )
            )
            session.flush()
            session.add(
                Result(
                    match_id=key,
                    home_goals=sample["home_goals"],
                    away_goals=sample["away_goals"],
                    available_source="assumed" if i != 40 else None,
                    available_utc=kickoff + timedelta(hours=3) if i != 40 else None,
                )
            )
            for side, team in (("home", home), ("away", away)):
                if i % 5 == 0 and side == "away":
                    continue
                count = int(sample[f"{side}_for"] * 2) + sample[f"{side}_goals"]
                session.add(
                    MatchStat(
                        provider="fd",
                        provider_fixture_id=key,
                        endpoint="csv",
                        record_key=f"{side}:shots_on_target",
                        match_id=key,
                        team_id=teams[team].id,
                        side=side,
                        period_basis="90",
                        extra_time_included=False,
                        eligible_90=True,
                        captured_utc=BACKFILL_CAPTURE,
                        available_utc=None,
                        availability_basis="backfilled",
                        raw_sha256="a" * 64,
                        raw_location="fixture",
                        parser_version="test",
                        version=1,
                        stat_key="shots_on_target",
                        raw_value=count,
                        value=count,
                        unit="count",
                    )
                )
    with session_scope(engine) as session:
        history = read_history(session, league="英超", source="fd,jc")
    official = evaluate(
        history,
        {},
        since=utc(TRIAL_START + "T00:00Z"),
        as_of=utc(TRIAL_END + "T00:00Z"),
        parameters_by_season={"2425": 730.0},
        calibration_by_season={"2425": False},
    )
    engine.dispose()
    return database, official


def test_weekly_command_is_reproducible_read_only_and_matches_official_baseline(
    replays, tmp_path, monkeypatch
):
    from zucai.predict.experiments.shots_replay import main

    def deny_network(*args, **kwargs):
        pytest.fail("T130 离线回放不能发起请求")

    monkeypatch.setattr(socket.socket, "connect", deny_network)
    monkeypatch.setattr(requests.sessions.Session, "request", deny_network)
    monkeypatch.delenv("ZUCAI_PARAMS", raising=False)
    database, official = replays
    original = database.read_bytes()
    queried = []

    def record_statement(conn, cursor, statement, parameters, context, executemany):
        queried.append(statement)

    arguments = [
        "--db",
        str(database),
        "--leagues",
        "英超",
        "--since",
        TRIAL_START,
        "--as-of",
        TRIAL_END,
    ]
    first, second = tmp_path / "first", tmp_path / "second"
    event.listen(Engine, "before_cursor_execute", record_statement)
    try:
        for out in (first, second):
            main([*arguments, "--out", str(out)])
    finally:
        event.remove(Engine, "before_cursor_execute", record_statement)
    assert database.read_bytes() == original
    assert {path.name for path in tmp_path.iterdir()} == {database.name, "first", "second"}
    assert not any("odds" in statement.lower() for statement in queried)
    assert {p.name: p.read_bytes() for p in first.iterdir()} == {
        p.name: p.read_bytes() for p in second.iterdir()
    }
    manifest = json.loads((first / "manifest.json").read_bytes())
    summary = json.loads((first / "summary.json").read_bytes())
    assert manifest["schema_version"] == summary["schema_version"] == 2
    assert manifest["official_parameters"] is True

    output = [json.loads(line) for line in (first / "predictions.jsonl").read_bytes().splitlines()]
    period = [row for row in output if row["policy"] == "conservative"]
    optimistic = [row for row in output if row["policy"] == "three_hours"]
    assert {row["model_version"] for row in output} == {"t130-v2"}
    assert {row["status"] for row in output} == {"实验未验证", "未生成"}
    expected = {row["match_id"]: row["probabilities"] for row in official["predictions"]}
    assert {
        row["match_id"]: tuple(row["baseline"]) for row in period if row["baseline"]
    } == expected
    assert [row["match_id"] for row in period] == [row["match_id"] for row in optimistic]
    assert set(expected) == {row["match_id"] for row in period if row["candidate"]}
    excluded = [row for row in period if row["reason"]]
    assert [(row["match_id"], row["reason"]) for row in excluded] == [
        ("fd:synthetic-40", "unavailable_result_label")
    ]
    assert all(row["baseline_score_matrix"] is None for row in excluded)
    assert all(row["candidate_score_matrix"] is None for row in excluded)
    assert all(row["additional_log_loss"] is None for row in excluded)
    assert {row["half_life_days"] for row in period if row["season"] == "2324"} == {90.0}
    assert {row["half_life_days"] for row in period if row["season"] == "2425"} == {730.0}
    newest = next(row for row in period if row["match_id"] == "fd:synthetic-26")
    assert newest["cutoff_utc"] == "2024-06-30T23:59:59.999999+00:00"
    assert utc(newest["cutoff_utc"]) < BACKFILL_CAPTURE
    assert newest["training_shots"] > 0
    cutoff = utc(newest["cutoff_utc"])
    check_engine = get_engine(database)
    try:
        with session_scope(check_engine) as session:
            history = read_history(session, league="英超", source="fd,jc")
            shots = ShotHistory(session, leagues=("英超",))
    finally:
        check_engine.dispose()
    fixture = history.loc[history.match_id == newest["match_id"]].iloc[0].to_dict()
    baseline_grid = DixonColes(730).fit(history, as_of=cutoff).predict_with_metadata(fixture)[0]
    hybrid_grid = fit_hybrid(
        history,
        shots=shots,
        as_of=cutoff,
        policy=CONSERVATIVE,
        half_life_days=730,
        draw_calibration=False,
    ).predict_with_metadata(fixture)[0]
    np.testing.assert_array_equal(newest["baseline_score_matrix"], baseline_grid)
    np.testing.assert_array_equal(
        newest["candidate_score_matrix"], (baseline_grid + hybrid_grid) / 2
    )
    assert (newest["home_goals"], newest["away_goals"]) == (7, 2)
    for market, outcome, derive in (("total_goals", "7+", ttg), ("score", "胜其他", crs)):
        scored = newest["additional_log_loss"][market]
        assert scored["outcome"] == outcome
        baseline_probability = derive(baseline_grid)[outcome]
        candidate_probability = derive(newest["candidate_score_matrix"])[outcome]
        assert scored["difference"] == pytest.approx(
            log(baseline_probability / candidate_probability)
        )
    assert all(utc(row["cutoff_utc"]) < utc(row["kickoff_utc"]) for row in period)
    assert any(row["has_sot"] for row in period) and any(not row["has_sot"] for row in period)
    assert any(row["candidate"] != row["baseline"] for row in period)
    assert any(
        earlier["training_shots"] < later["training_shots"]
        for earlier, later in zip(period, optimistic, strict=True)
        if earlier["training_shots"] is not None and later["training_shots"] is not None
    )
    assert all(
        row["candidate"]
        == pytest.approx([(p + q) / 2 for p, q in zip(row["baseline"], row["hybrid"], strict=True)])
        for row in period
        if row["candidate"]
    )
    for row in output:
        if row["candidate"] is not None:
            assert row["candidate"] == list(had(row["candidate_score_matrix"]).values())


def test_replay_rejects_season_2627_and_existing_output(replays, tmp_path):
    from zucai.predict.experiments.shots_replay import run

    database, _ = replays
    output = tmp_path / "frozen"
    with pytest.raises(ValueError, match="2026/27"):
        run(database, output, since="2026-07-01", as_of="2026-08-01", leagues=["英超"])
    assert not output.exists()
    output.mkdir()
    (output / "old").write_bytes(b"frozen")
    with pytest.raises(FileExistsError):
        run(database, output, since=TRIAL_START, as_of=TRIAL_END, leagues=["英超"])
    assert (output / "old").read_bytes() == b"frozen"
