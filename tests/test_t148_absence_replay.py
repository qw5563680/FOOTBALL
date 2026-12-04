"""Run the frozen T148 selection and holdout against offline injury receipts."""

import json
import shutil
import sqlite3
from contextlib import closing
from hashlib import sha256

import pytest

from test_injuries_storage import document
from test_t110_absence_pages import _seal
from test_train_output_t16 import training_db as training_db
from zucai.injuries_storage import ingest_injuries
from zucai.predict.goal_pricing import absence_replay as replay
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore

WINDOWS = dict(
    selection_start="2026-09-24T00:00Z",
    holdout_start="2026-10-05T00:00Z",
    as_of="2026-10-16T00:00Z",
    fixture=True,
)


def _archive(tracking_db):
    matches = (37, 59, 65, 72, 73)
    entries = {}
    with closing(sqlite3.connect(tracking_db)) as db, db:
        db.execute(
            "UPDATE results SET ht_home_goals=home_goals / 2, ht_away_goals=away_goals / 2, "
            "available_utc=strftime('%Y-%m-%dT%H:%M:%f000Z', available_utc, '+1 second')"
        )
        for match in matches:
            match_id = f"fd:t16-{match}"
            kickoff, home, away = db.execute(
                "SELECT kickoff_utc, home_team_id, away_team_id FROM matches WHERE match_id=?",
                (match_id,),
            ).fetchone()
            provider = 700 + match
            entries[match] = (provider, kickoff)
            fixture = dict(
                fixture=dict(id=provider, date=kickoff, status=dict(short="FT")),
                league=dict(id=39, season=2026),
                teams=dict(home=dict(id=100 + home), away=dict(id=100 + away)),
            )
            db.execute(
                "INSERT INTO apif_fixture_index (provider_fixture_id, provider, endpoint, "
                "match_id, league, provider_league_id, season, kickoff_utc, home_provider_id, "
                "away_provider_id, home_team_id, away_team_id, captured_utc, "
                "availability_basis, raw_sha256, raw_location, parser_version, evidence, version) "
                "VALUES (?, 'apif', 'fixtures', ?, '英超', 39, 2026, ?, ?, ?, ?, ?, "
                "'2026-08-01T00:00:00.000Z', 'backfilled', ?, 'offline', 'test', ?, 1)",
                (
                    str(provider),
                    match_id,
                    kickoff,
                    100 + home,
                    100 + away,
                    home,
                    away,
                    "a" * 64,
                    json.dumps(dict(fixture=fixture)),
                ),
            )
            entries[match] += (home, away)

    def ingest_page(selection, captured, *, daily):
        page = document()
        page["parameters"]["season"] = "2026"
        template = page["response"][0]["player"]
        response = []
        for match, sides in selection.items():
            provider, kickoff, *team_ids = entries[match]
            for index, values in enumerate(sides):
                response.extend(
                    dict(
                        fixture=dict(id=provider, date=kickoff),
                        league=dict(id=39, season=2026),
                        team=dict(id=100 + team_ids[index], name=f"Team {team_ids[index]}"),
                        player=dict(template, id=1000 + item, type=kind),
                    )
                    for item, kind in values
                )
        page.update(response=response, results=len(response))
        raw = RawStore(tracking_db.parent / "raw").save(
            "api-football",
            "injuries",
            json.dumps(page).encode(),
            "json",
            captured_at=instant(captured),
            status_code=200,
            url="https://v3.football.api-sports.io/injuries?league=39&season=2026",
        )
        assert (
            ingest_injuries(tracking_db, raw, league_id=39, season=2026, daily=daily)["conflicts"]
            == 0
        )

    missing, questionable = "Missing Fixture", "Questionable"
    ingest_page(
        {
            37: ([(1, missing)], [(2, questionable)]),
            59: ([(1, missing), (2, missing)], [(3, questionable)]),
            65: ([(1, missing), (2, missing)], []),
            72: ([(1, missing), (2, missing)], []),
            73: ([], [(3, questionable)]),
        },
        "2029-01-20T08:00:00Z",
        daily=False,
    )
    ingest_page({65: ([(1, missing)], [])}, "2026-10-04T20:00:00Z", daily=True)
    ingest_page({72: ([(1, questionable)], [])}, "2026-10-12T10:00:00Z", daily=True)
    _seal(tracking_db)


def test_frozen_three_alpha_selection_paired_holdout_and_immutable_no_odds(
    training_db, tmp_path, monkeypatch
):
    _archive(training_db)
    original = replay.AbsenceReplay.holdout
    frozen_shas = []

    def holdout(self, folds, alpha, predictions_file):
        stage = predictions_file.parent
        data = (stage / "selection.json").read_bytes()
        digest = sha256(data).hexdigest()
        assert (stage / "selection.sha256").read_text() == f"{digest}  selection.json\n"
        frozen_shas.append(digest)
        selection = json.loads(data)
        assert [trial["alpha"] for trial in selection["trials"]] == [1, 0.1, 0.01]
        assert set(selection["market_counts"]) == {"had", "crs", "ttg", "hafu"}
        assert selection["parameters"]["absence_alpha"] == alpha
        assert all(
            match["kickoff_utc"] >= replay.utc(selection["end_utc"])
            for _, fixtures in folds
            for match in fixtures
        )
        assert not predictions_file.exists()
        return original(self, folds, alpha, predictions_file)

    monkeypatch.setattr(replay.AbsenceReplay, "holdout", holdout)
    source = training_db.read_bytes()
    first, second, third = (tmp_path / name for name in ("first", "second", "no-odds"))
    summary = replay.run(training_db, first, **WINDOWS)
    assert replay.run(training_db, second, **WINDOWS) == summary
    assert {p.name: p.read_bytes() for p in first.iterdir()} == {
        p.name: p.read_bytes() for p in second.iterdir()
    }
    assert training_db.read_bytes() == source
    stripped = tmp_path / "stripped.db"
    shutil.copyfile(training_db, stripped)
    with closing(sqlite3.connect(stripped)) as db, db:
        db.execute("DROP TABLE odds")
        db.execute("DROP TABLE closing_odds")
    assert replay.run(stripped, third, **WINDOWS) == summary
    for name in ("selection.json", "selection.sha256", "predictions.jsonl", "summary.json"):
        assert (first / name).read_bytes() == (third / name).read_bytes()

    manifest = json.loads((first / "manifest.json").read_bytes())
    assert manifest["status"] == "合成样本验收"
    assert frozen_shas == [manifest["selection_sha256"]] * 3
    assert summary["decision"] is None
    groups = summary["groups"]
    assert [groups[group]["n"] for group in ("all", "listed", "strict")] == [11, 3, 2]
    assert groups["listed"]["markets"]["had"]["blocks"] == 2
    assert groups["listed"]["markets"]["hafu"]["n"] == 3
    assert groups["strict"]["markets"]["crs"]["interval"] is not None
    assert summary["leagues"]["英超"]["n"] == 3
    assert [summary["leagues"][league]["n"] for league in ("欧冠", "欧罗巴")] == [0, 0]
    audit = summary["audit"]
    assert audit["checked"] == groups["all"]["n"] and audit["identical"]
    assert audit["used_after_cutoff"] == 0 and not audit["mismatches"]
    assert any(row["training_matches_with_list"] for row in summary["weekly"].values())
    assert summary["example"]["count_after"] == summary["example"]["count_before"] + 1
    rows = [json.loads(line) for line in (first / "predictions.jsonl").read_text().splitlines()]
    by_id = {row["match_id"]: row for row in rows}
    assert by_id["fd:t16-65"]["absences"]["historical"]["home"]["missing_n"] == 1
    assert by_id["fd:t16-72"]["absences"]["strict"]["home"]["missing_n"] == 0
    assert by_id["fd:t16-73"]["absences"]["historical"]["away"]["source"] == "backfilled"
    assert by_id["fd:t16-73"]["strict_prediction"] is None
    assert all(not row["bet_allowed"] and row["status"] == "实验未验证" for row in rows)
    report = (first / "report.md").read_text()
    for term in ("合成样本验收", "欧冠", "欧联", "严格赛前名单", "2,000", "效果估得过高"):
        assert term in report
    for line in (first / "SHA256SUMS").read_text().splitlines():
        digest, filename = line.split("  ")
        assert digest == sha256((first / filename).read_bytes()).hexdigest()


def test_adoption_uses_only_the_listed_group_and_the_lower_bound():
    summary = {
        "audit": dict(checked=200, identical=True, used_after_cutoff=0),
        "groups": {
            "listed": {"markets": {key: {"interval": [-1, 2]} for key in replay.BUCKETS}},
            "all": {"markets": {"had": {"interval": [1, 2]}}},
            "strict": {"markets": {"had": {"interval": [1, 2]}}},
        },
    }
    assert replay._decision(summary, fixture=False) == "带上"
    summary["groups"]["listed"]["markets"]["hafu"]["interval"] = [0.0, 2]
    assert replay._decision(summary, fixture=False) == "带上"
    summary["groups"]["listed"]["markets"]["hafu"]["interval"] = [0.00001, 2]
    assert replay._decision(summary, fixture=False) == "不带"
    summary["groups"]["listed"]["markets"]["hafu"]["interval"] = None
    with pytest.raises(ValueError, match="四个玩法"):
        replay._decision(summary, fixture=False)


def test_season_boundary_forecast_folds_share_their_actual_kickoff_week(tmp_path):
    left = {"probabilities": {"had": {"h": 0.5, "d": 0.25, "a": 0.25}}}
    right = {"probabilities": {"had": {"h": 0.6, "d": 0.2, "a": 0.2}}}
    clocks = (
        ("2026-06-30T17:00:00Z", "2026-06-28T23:59:59.999999Z"),
        ("2026-07-01T16:00:00Z", "2026-06-30T23:59:59.999999Z"),
        ("2026-07-07T12:00:00Z", "2026-07-05T23:59:59.999999Z"),
    )
    rows = [
        {
            "match_id": f"apif:{idx}",
            "kickoff_utc": kickoff,
            "cutoff_utc": cutoff,
            "league": "欧冠",
            "actual": {"home_goals": 1, "away_goals": 0},
            "predictions": {"t142-v1": left, "t148-v1": right},
            "strict_prediction": right,
            "absences": {"historical": {"home": {"listed": True}}},
        }
        for idx, (kickoff, cutoff) in enumerate(clocks)
    ]
    path = tmp_path / "predictions.jsonl"
    path.write_bytes(b"".join(replay._json(row) for row in rows))
    score = replay.summarize_predictions(path)
    assert score["leagues"]["欧冠"]["n"] == 3
    for scope in ("all", "listed", "strict"):
        market = score["groups"][scope]["markets"]["had"]
        assert market["n"] == 3
        assert market["blocks"] == 2
        assert len(market["interval"]) == 2
