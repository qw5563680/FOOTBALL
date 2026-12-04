"""Run the daily goal-pricing model from immutable offline fixtures."""

import json
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import closing
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from test_forecast_archive import staged_run
from test_train_output_t16 import training_db as training_db
from zucai.models import Match, MatchEvent, MatchLineup, MatchStat, Result, Team
from zucai.predict.base import utc
from zucai.predict.derive import crs, had, hafu, ttg
from zucai.predict.goal_pricing import daily
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.model import Parameters, fit, fit_earned_goals, prepare
from zucai.report.render import load_batch, write_report

ROOT = Path(__file__).resolve().parents[1]
CONFIG = daily.DEFAULT_PARAMS
CUT = "2026-10-24T00:00:00+00:00"
FUTURE = "2026-10-25T12:00:00+00:00"
RUN = "offline-t147"
CODE_SHA = "7" * 40
KNOWN = "jc:known"
NEW_TEAM = "jc:new-team"
UNSEEN_LEAGUE = "jc:unseen"
STARTED = "fd:t16-83"
MISSING = "jc:missing"
BATCH = {
    "batch_id": f"{RUN}-2026-10-25",
    "as_of_utc": CUT,
    "predictions": [
        {"match_id": KNOWN, "status": "excluded", "market_reference": {"h": 9.9}},
        {"match_id": MISSING},
        {"match_id": STARTED},
    ],
    "exclusions": [{"match_id": UNSEEN_LEAGUE}, {"match_id": NEW_TEAM}, {"match_id": KNOWN}],
}


@pytest.fixture
def daily_database(training_db):
    engine = create_engine(f"sqlite:///{training_db}")
    with Session(engine) as session, session.begin():
        names = {team.name: team.id for team in session.scalars(select(Team))}
        new_team = Team(name="首次参赛队")
        session.add(new_team)
        session.flush()
        for key, league, away in (
            (KNOWN, "英超", names["B"]),
            (NEW_TEAM, "英超", new_team.id),
            (UNSEEN_LEAGUE, "未训练联赛", names["C"]),
        ):
            session.add(
                Match(
                    match_id=key,
                    source="jc",
                    league=league,
                    home_team_id=names["A"],
                    away_team_id=away,
                    kickoff_utc=FUTURE,
                    status="scheduled",
                )
            )
        for result in session.scalars(select(Result)):
            result.ht_home_goals = int(result.home_goals >= 2)
            result.ht_away_goals = int(result.away_goals >= 2)
            # This offline sample supplies the added half scores one minute after the result.
            result.available_utc = utc(result.available_utc) + timedelta(minutes=1)
    engine.dispose()
    return training_db


def _build(database, batch=BATCH, *, measure=False):
    return daily.build_attachments(
        database,
        [batch],
        RUN,
        code_sha=CODE_SHA,
        formal_seconds=12.5 if measure else None,
        params_path=CONFIG,
        measure=measure,
    )[batch["batch_id"]]


def test_parameters_equal_the_frozen_t142_selection():
    configuration = json.loads(CONFIG.read_bytes())
    checksums = (ROOT / configuration["selection_source"] / "SHA256SUMS").read_text()
    entries = (line.split("  ") for line in checksums.splitlines())
    checksums = {name: digest for digest, name in entries}
    assert configuration["selection_sha256"] == checksums["selection.json"]
    parameters, digest = daily._load_parameters(CONFIG)
    assert digest == sha256(CONFIG.read_bytes()).hexdigest()
    assert parameters == Parameters(
        half_life_days=730, mix=0.5, shrink=0.3, season_discount=1.0, coach_discount=1.0
    )


def test_batch_coverage_and_probabilities_match_the_direct_model(daily_database):
    doc = _build(daily_database, measure=True)
    assert doc["database_sha256"] == sha256(daily_database.read_bytes()).hexdigest()
    assert doc["code_sha"] == CODE_SHA
    assert doc["timings_seconds"]["formal_train_predict"] == 12.5
    assert all(doc["timings_seconds"][name] > 0 for name in ("read", "fit", "predict"))
    rows = {row["match_id"]: row for row in doc["predictions"]}
    assert set(rows) == {KNOWN, MISSING, NEW_TEAM, STARTED, UNSEEN_LEAGUE}
    assert rows[MISSING]["reason_code"] == "missing_identity"
    assert rows[STARTED]["reason_code"] == "not_before_kickoff"
    assert rows[UNSEEN_LEAGUE]["reason_code"] == "competition_not_in_training"
    assert rows[KNOWN]["status"] == rows[NEW_TEAM]["status"] == "predicted"
    assert rows[NEW_TEAM]["training_matches"]["away"] == 0
    assert rows[NEW_TEAM]["uses_league_prior"] == {"home": False, "away": True}
    assert all(
        not row["bet_allowed"] and row["validation_status"] == "实验未验证" for row in rows.values()
    )

    cutoff = utc(CUT)
    corpus = load_corpus(daily_database)
    history = corpus.view(cutoff)
    month = cutoff.normalize().replace(day=1)
    earned = fit_earned_goals(corpus.view(month, with_schedule=False), cutoff=month)
    prepared = prepare(history, cutoff, earned=earned)
    model = fit(prepared, cutoff, daily._load_parameters(CONFIG)[0])
    assert doc["training_matches"] == model.training_rows == len(history)
    targets = corpus.targets(
        cutoff, [corpus.fixture(KNOWN), corpus.fixture(NEW_TEAM)], history=history
    )
    for target in targets:
        row = rows[target["match_id"]]
        expected = model.predict(target)
        assert {key: row[key] for key in expected} == expected
        grid = row["score_matrix"]
        probabilities = row["probabilities"]
        assert all(value >= 0 for line in grid for value in line)
        assert sum(map(sum, grid)) == pytest.approx(1, abs=1e-12)
        assert probabilities == {
            "had": had(grid),
            "crs": crs(grid),
            "ttg": ttg(grid),
            "hafu": hafu(grid, row["half_share"]["share"]),
        }
        assert [len(values) for values in probabilities.values()] == [3, 31, 8, 9]
        assert all(
            sum(values.values()) == pytest.approx(1, abs=1e-12) for values in probabilities.values()
        )


def test_repeat_cutoff_fits_once_and_reuses_the_monthly_regression(daily_database, monkeypatch):
    calls = Counter()

    def count_calls(name):
        real = getattr(daily, name)

        def call(*args, **kwargs):
            calls[name] += 1
            return real(*args, **kwargs)

        monkeypatch.setattr(daily, name, call)

    for name in ("load_corpus", "fit", "fit_earned_goals"):
        count_calls(name)
    batches = [
        BATCH,
        dict(BATCH, batch_id="2", as_of_utc="2026-10-24T08:00+08:00"),
        dict(BATCH, batch_id="3", as_of_utc="2026-10-24T01:00Z"),
    ]
    docs = daily.build_attachments(
        daily_database,
        batches,
        RUN,
        code_sha=CODE_SHA,
        formal_seconds=None,
        params_path=CONFIG,
        measure=False,
    )
    assert calls == {"load_corpus": 1, "fit": 2, "fit_earned_goals": 1}
    assert docs[BATCH["batch_id"]]["predictions"] == docs["2"]["predictions"]
    with pytest.raises(ValueError, match="正式冻结记录不符"):
        daily.build_attachments(
            daily_database,
            batches,
            RUN,
            code_sha=CODE_SHA,
            formal_seconds=None,
            expected_database_sha256="0" * 64,
        )
    assert calls["load_corpus"] == 1


def _append_late_evidence(database):
    engine = create_engine(f"sqlite:///{database}")
    with Session(engine) as session, session.begin():
        historical = session.get(Match, STARTED)
        future = session.get(Match, KNOWN)
        session.add(
            Match(
                match_id="fd:added-after-cutoff",
                source="fd",
                league="英超",
                home_team_id=future.home_team_id,
                away_team_id=future.away_team_id,
                kickoff_utc=FUTURE,
                status="finished",
            )
        )
        session.add(
            Result(
                match_id="fd:added-after-cutoff",
                home_goals=9,
                away_goals=1,
                available_utc="2026-10-25T15:00Z",
                available_source="captured",
            )
        )
        evidence = dict(
            provider="fd",
            provider_fixture_id=STARTED,
            match_id=STARTED,
            team_id=historical.home_team_id,
            side="home",
            period_basis="90",
            extra_time_included=False,
            eligible_90=True,
            captured_utc=FUTURE,
            available_utc=FUTURE,
            availability_basis="captured",
            raw_sha256="a" * 64,
            raw_location="offline:t147",
            parser_version="offline-t147",
            version=1,
        )
        session.add_all(
            [
                MatchStat(
                    **evidence,
                    record_key="home:shots_on_target",
                    endpoint="csv",
                    stat_key="shots_on_target",
                    raw_value=20,
                    value=20,
                    unit="count",
                ),
                MatchEvent(
                    **evidence,
                    record_key="event:1",
                    endpoint="events",
                    event_type="Goal",
                    detail="Normal Goal",
                    elapsed=8,
                    raw_value={},
                    value={},
                ),
                MatchLineup(
                    **evidence,
                    record_key="home:team",
                    endpoint="lineups",
                    role="team",
                    captured_before_kickoff=False,
                    raw_value={"coach": {"id": 142}},
                    value={"coach": {"id": 142}},
                ),
            ]
        )
    engine.dispose()


def test_post_cutoff_records_and_odds_removal_leave_computed_bytes_identical(
    daily_database, tmp_path
):
    original = _build(daily_database)
    original_sha = original.pop("database_sha256")
    assert all(part not in json.dumps(original) for part in ("odds", "market", "closing"))

    future = tmp_path / "future.db"
    shutil.copyfile(daily_database, future)
    _append_late_evidence(future)
    corpus = load_corpus(future)
    rows_at = {row["match_id"]: row for row in corpus.view(CUT)}
    rows_later = {row["match_id"]: row for row in corpus.view("2026-10-27T00:00Z")}
    assert "fd:added-after-cutoff" not in rows_at and "fd:added-after-cutoff" in rows_later
    assert rows_at[STARTED]["technical_available_utc"] is None
    assert rows_later[STARTED]["home_stats"]["shots_on_target"] == 20
    assert rows_later[STARTED]["home_coach_id"] == 142
    assert rows_at[STARTED]["home_events"] != rows_later[STARTED]["home_events"]

    no_odds = tmp_path / "without-odds.db"
    shutil.copyfile(daily_database, no_odds)
    with closing(sqlite3.connect(no_odds)) as connection, connection:
        connection.execute("DROP TABLE odds")
        connection.execute("DROP TABLE closing_odds")
    for database in (future, no_odds):
        output = _build(database)
        # The file fingerprint must truthfully identify the different SQLite file.
        assert output.pop("database_sha256") != original_sha
        assert json.dumps(output).encode() == json.dumps(original).encode()
    assert sha256(daily_database.read_bytes()).hexdigest() == original_sha


def test_cli_replays_a_frozen_batch_and_uses_only_reference_telemetry(daily_database, tmp_path):
    stage, run = staged_run(tmp_path / "stage", RUN)
    frozen = stage / next(iter(run["forecasts"].values()))["path"] / "forecast.json"
    batch = load_batch(frozen)
    batch.update(as_of_utc=CUT, generated_utc=CUT)
    batch["predictions"] = [dict(match_id=KNOWN, status="excluded", reason="正式模型未生成")]
    directory = tmp_path / "batch"
    write_report(batch, directory)
    daily_attachment = _build(daily_database, batch, measure=True)
    reference = tmp_path / "reference.json"
    reference.write_text(json.dumps(daily_attachment, ensure_ascii=False, indent=2) + "\n")
    args = [
        sys.executable,
        "-m",
        "zucai.predict.goal_pricing.daily",
        "--database",
        str(daily_database),
        "--batch",
        str(directory),
        "--run-id",
        RUN,
        "--code-sha",
        CODE_SHA,
        "--params",
        str(CONFIG),
    ]
    first, second, copy = (tmp_path / f"{name}.json" for name in ("first", "second", "copy"))
    subprocess.run([*args, "--out", str(first)], check=True)
    subprocess.run([*args, "--out", str(second)], check=True)
    subprocess.run([*args, "--out", str(copy), "--reference", str(reference)], check=True)
    assert first.read_bytes() == second.read_bytes()
    assert daily_attachment["predictions"][0]["status"] == "predicted"
    assert json.loads(first.read_bytes())["predictions"] == daily_attachment["predictions"]
    assert copy.read_bytes() == reference.read_bytes()


def test_offline_match_list_keeps_prediction_when_half_time_data_are_missing(
    daily_database, tmp_path
):
    with closing(sqlite3.connect(daily_database)) as connection, connection:
        connection.execute(
            "UPDATE results SET ht_home_goals=NULL, ht_away_goals=NULL, "
            "available_utc=strftime('%Y-%m-%dT%H:%M:%f000Z', available_utc, '+1 minute')"
        )
    target = tmp_path / "matches.json"
    target.write_text(json.dumps([KNOWN, KNOWN]), encoding="utf-8")
    output = tmp_path / "goal_pricing.json"
    assert (
        daily.main(
            [
                "--db",
                str(daily_database),
                "--matches",
                str(target),
                "--as-of",
                CUT,
                "--batch-id",
                BATCH["batch_id"],
                "--run-id",
                RUN,
                "--code-sha",
                CODE_SHA,
                "--out",
                str(output),
            ]
        )
        == 0
    )
    [row] = json.loads(output.read_bytes())["predictions"]
    assert row["match_id"] == KNOWN
    assert row["status"] == "predicted"
    assert row["probabilities"]["had"] is not None
    assert row["probabilities"]["hafu"] is row["half_share"] is None
    assert row["half_share_reason_code"] == "no_usable_half_time_training_sample"
