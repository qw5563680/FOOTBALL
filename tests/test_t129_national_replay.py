"""The offline replay uses the two production fitting paths and leaves its database intact."""

import json
import socket
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from zucai.db import get_engine, init_db
from zucai.models import Match, Result, Team

FIXTURE = Path(__file__).parents[1] / "data/fixtures/t129/national-replay.json"


@pytest.fixture
def database(tmp_path):
    data = json.loads(FIXTURE.read_bytes())
    path = tmp_path / "replay.db"
    engine = get_engine(path)
    init_db(engine)
    with Session(engine) as session, session.begin():
        teams = {
            name: Team(
                name=name,
                aliases=[
                    f"apif:{league}:team:{number}"
                    for league in ("欧国联", "世预赛欧洲区", "国际友谊赛")
                ],
            )
            for name, number in data["teams"].items()
        }
        session.add_all(teams.values())
        session.flush()
        for key, league, kickoff, home, away, home_score, away_score, *known in data["matches"]:
            kickoff = datetime.fromisoformat(kickoff)
            captured = datetime.fromisoformat(known[0]) if known else kickoff + timedelta(hours=3)
            match = Match(
                match_id=f"apif:{key}",
                source="apif",
                league=league,
                home_team_id=teams[home].id,
                away_team_id=teams[away].id,
                status="finished",
                kickoff_utc=kickoff,
                result_checked_utc=captured,
                result_provider="apif",
            )
            session.add(match)
            session.flush()
            session.add(
                Result(
                    match_id=match.match_id,
                    home_goals=home_score,
                    away_goals=away_score,
                    available_utc=captured,
                    available_source="captured",
                )
            )
    engine.dispose()
    return path


def test_cli_runs_identical_no_network_daily_forecasts(database, tmp_path, monkeypatch):
    from zucai.predict.national_replay import main

    def block_network(*args, **kwargs):
        pytest.fail("T129 离线回放不能联网")

    monkeypatch.setattr(socket, "socket", block_network)
    input_bytes = database.read_bytes()
    args = ["--db", str(database), "--since", "2022-06-01", "--through", "2022-07-05"]
    first, second = tmp_path / "one", tmp_path / "two"
    main([*args, "--out", str(first)])
    main([*args, "--out", str(second)])
    for name in ("predictions.jsonl", "summary.json"):
        assert (first / name).read_bytes() == (second / name).read_bytes()
    with pytest.raises(FileExistsError, match="新目录"):
        main([*args, "--out", str(database)])
    assert database.read_bytes() == input_bytes
    rows = [json.loads(line) for line in (first / "predictions.jsonl").read_bytes().splitlines()]
    assert [row["match_id"] for row in rows] == ["apif:21", "apif:22", "apif:23"]
    assert rows[0]["cutoff_utc"] == rows[1]["cutoff_utc"] == "2022-05-31T15:59:59.999999+00:00"
    for row in rows:
        for key in ("old", "new"):
            assert list(row[key]["probabilities"]) == ["h", "d", "a"]
            assert sum(row[key]["probabilities"].values()) == pytest.approx(1)
        assert row["old"]["probabilities"] != row["new"]["probabilities"]
    summary = json.loads((first / "summary.json").read_bytes())
    assert summary["targets"] == summary["paired"] == 3
    assert summary["folds"][0]["old"]["training_rows"] == 8
    assert summary["folds"][0]["new"]["training_rows"] == 11
    assert summary["folds"][0]["new"]["fitting_method"] == "pooled_dc_full_gradient_al_slsqp_v1"
    assert summary["comparison"]["n"] == 3
    assert summary["comparison"]["months"] == 2
    assert summary["comparison"]["resamples"] == 2000
    assert summary["gate_passed"] is None
    assert summary["gate_reason"] == "outside_preregistered_window"


def test_month_bootstrap_is_paired_and_weights_resampled_blocks_by_fixture_count():
    from zucai.predict.national_replay import compare

    rows = [
        {
            "date_beijing": day,
            "actual": "h",
            "old": {"probabilities": {"h": 0.5, "d": 0.25, "a": 0.25}},
            "new": {"probabilities": {"h": p, "d": (1 - p) / 2, "a": (1 - p) / 2}},
        }
        for day, p in (("2022-06-01", 0.5), ("2022-06-03", 0.5), ("2022-07-01", 0.25))
    ]
    rows.append({**rows[-1], "new": {"probabilities": None}})
    result = compare(rows)
    assert result == compare(rows)
    assert result["n"] == 3
    assert result["difference"] == pytest.approx(0.6931471805599453 / 3)
    assert result["interval"] == pytest.approx([0.0, 0.6931471805599453])
    assert result["old"]["top_accuracy"] == 1.0
    assert result["new"]["top_accuracy"] == pytest.approx(2 / 3)
    assert result["new"]["brier"] == pytest.approx((0.375 + 0.375 + 0.84375) / 3)
