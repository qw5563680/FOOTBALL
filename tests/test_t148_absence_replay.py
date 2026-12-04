"""Run the fixed T148 strict holdout against offline injury receipts."""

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
    holdout_start="2026-10-05T00:00Z",
    as_of="2026-10-16T00:00Z",
    fixture=True,
)


def _archive(tracking_db, *, target_backfill=True):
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
            **({73: ([], [(3, questionable)])} if target_backfill else {}),
        },
        "2029-01-20T08:00:00Z",
        daily=False,
    )
    ingest_page({65: ([(1, missing)], [])}, "2026-10-04T20:00:00Z", daily=True)
    ingest_page({72: ([(1, questionable)], [])}, "2026-10-12T10:00:00Z", daily=True)
    _seal(tracking_db)


def _predictions(path):
    return {
        row["match_id"]: row for line in path.read_text().splitlines() if (row := json.loads(line))
    }


def test_fixed_strict_holdout_reproducible_with_no_odds_or_optimistic_targets(
    training_db, tmp_path, monkeypatch
):
    alternative = tmp_path / "without-target-backfill"
    alternative.mkdir()
    stripped_target = alternative / "test.db"
    shutil.copyfile(training_db, stripped_target)
    _archive(stripped_target, target_backfill=False)
    _archive(training_db)
    original = replay.AbsenceReplay.holdout
    frozen_shas = []

    def holdout(self, folds, predictions_file, *, reference_file=None):
        stage = predictions_file.parent
        data = (stage / "fixed-parameters.json").read_bytes()
        digest = sha256(data).hexdigest()
        assert (stage / "fixed-parameters.sha256").read_text() == (
            f"{digest}  fixed-parameters.json\n"
        )
        frozen_shas.append(digest)
        params = json.loads(data)
        assert params == replay._fixed_parameters(replay.BASELINE_FILE)
        assert params["absence_regularization"] == 1
        assert "absence_alpha" not in params["parameters"]
        assert not (stage / "selection.json").exists()
        assert all(
            match["kickoff_utc"] >= replay.utc(WINDOWS["holdout_start"])
            for _, fixtures in folds
            for match in fixtures
        )
        assert not predictions_file.exists()
        return original(self, folds, predictions_file, reference_file=reference_file)

    monkeypatch.setattr(replay.AbsenceReplay, "holdout", holdout)
    source = training_db.read_bytes()
    first, second, third = (tmp_path / name for name in ("strict", "repeat", "no-odds"))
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
    for name in (
        "fixed-parameters.json",
        "fixed-parameters.sha256",
        "predictions.jsonl",
        "summary.json",
    ):
        assert (first / name).read_bytes() == (third / name).read_bytes()

    reference = tmp_path / "reference"
    with_reference = replay.run(training_db, reference, reference=True, **WINDOWS)
    assert all(
        with_reference["groups"][group] == stats for group, stats in summary["groups"].items()
    )
    assert with_reference["groups"]["reference"]["n"] == 3
    assert with_reference["groups"]["reference"]["label"] == "参考，偏乐观"
    assert with_reference["audit"] == summary["audit"]
    assert (reference / "predictions.jsonl").read_bytes() == (
        first / "predictions.jsonl"
    ).read_bytes()
    assert not (first / "reference-optimistic.jsonl").exists()
    assert "reference" not in summary["groups"]
    with pytest.raises(ValueError, match="名单口径"):
        replay.summarize_predictions(reference / "reference-optimistic.jsonl")

    manifest = json.loads((first / "manifest.json").read_bytes())
    assert manifest["status"] == "合成样本验收"
    assert manifest["reference"] is None
    assert frozen_shas == [manifest["fixed_parameters_sha256"]] * 4
    assert summary["decision"] is None
    groups = summary["groups"]
    assert [groups[group]["n"] for group in ("all", "strict")] == [11, 2]
    strict = groups["strict"]
    assert strict["utc_weeks"] == 2
    assert strict["weeks_warning"] == "周数不够，区间不可靠"
    assert strict["markets"]["hafu"]["n"] == 2
    assert strict["markets"]["crs"]["interval"] is not None
    assert summary["leagues"]["英超"]["strict"]["n"] == 2
    assert with_reference["leagues"]["英超"]["reference"]["n"] == 3
    assert [summary["leagues"][league]["strict"]["n"] for league in ("欧冠", "欧罗巴")] == [0, 0]
    audit = summary["audit"]
    assert audit["checked"] == groups["all"]["n"] and audit["identical"]
    assert audit["listed_checked"] == strict["n"]
    assert audit["used_after_cutoff"] == 0 and not audit["mismatches"]
    assert any(row["training_matches_with_list"] for row in summary["weekly"].values())
    assert summary["example"]["count_after"] == summary["example"]["count_before"] + 1
    by_id = _predictions(first / "predictions.jsonl")
    examples = _predictions(reference / "reference-optimistic.jsonl")
    assert by_id["fd:t16-65"]["absences"]["home"]["missing_n"] == 1
    assert by_id["fd:t16-72"]["absences"]["home"]["missing_n"] == 0
    assert by_id["fd:t16-72"]["absences"]["home"]["captured_utc"] > by_id["fd:t16-72"]["cutoff_utc"]
    assert all(cell["missing_n"] is None for cell in by_id["fd:t16-73"]["absences"].values())
    assert examples["fd:t16-73"]["absences"]["away"]["source"] == "backfilled"
    assert examples["fd:t16-73"]["roster_scope"] == "参考，偏乐观"
    assert all(not row["bet_allowed"] and row["status"] == "实验未验证" for row in by_id.values())
    without = tmp_path / "target-backfill-removed"
    replay.run(stripped_target, without, **WINDOWS)
    assert replay._json(by_id["fd:t16-73"]) == replay._json(
        _predictions(without / "predictions.jsonl")["fd:t16-73"]
    )
    report = (reference / "report.md").read_text()
    for term in ("合成样本验收", "欧冠", "欧联", "严格赛前名单", "2,000", "参考，偏乐观"):
        assert term in report
    assert "周数不够，区间不可靠" in report
    for line in (first / "SHA256SUMS").read_text().splitlines():
        digest, filename = line.split("  ")
        assert digest == sha256((first / filename).read_bytes()).hexdigest()


def test_fixed_parameters_must_match_the_t147_config(tmp_path):
    expected = dict(
        half_life_days=730, mix=0.5, shrink=0.3, season_discount=1.0, coach_discount=1.0
    )
    assert replay._fixed_parameters(replay.BASELINE_FILE) == {
        "baseline_version": "t142-v1",
        "parameters": expected,
        "absence_regularization": 1,
    }
    path = tmp_path / "goal_pricing.json"
    path.write_text(json.dumps(dict(model_version="t142-v1", parameters=expected)))
    assert replay._fixed_parameters(path)["parameters"] == expected
    path.write_text(json.dumps(dict(model_version="t142-v1", parameters=dict(expected, mix=0.25))))
    with pytest.raises(ValueError, match="goal_pricing.json 不一致"):
        replay._fixed_parameters(path)


def test_adoption_uses_only_strict_and_the_lower_bound():
    summary = {
        "audit": dict(checked=200, identical=True, used_after_cutoff=0),
        "groups": {
            "strict": {"markets": {key: {"interval": [-1, 2]} for key in replay.BUCKETS}},
            "all": {"markets": {"had": {"interval": [1, 2]}}},
            "reference": {"markets": {"had": {"interval": [1, 2]}}},
        },
    }
    assert replay._decision(summary, fixture=False) == "带上"
    summary["groups"]["strict"]["markets"]["hafu"]["interval"] = [0.0, 2]
    assert replay._decision(summary, fixture=False) == "带上"
    summary["groups"]["strict"]["markets"]["hafu"]["interval"] = [0.00001, 2]
    assert replay._decision(summary, fixture=False) == "不带"
    summary["groups"]["strict"]["markets"]["hafu"]["interval"] = None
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
            "roster_scope": replay.STRICT_LABEL,
            "absences": {
                "home": {"listed": True, "source": "captured", "captured_utc": cutoff},
            },
        }
        for idx, (kickoff, cutoff) in enumerate(clocks)
    ]
    path = tmp_path / "predictions.jsonl"
    path.write_bytes(b"".join(replay._json(row) for row in rows))
    score = replay.summarize_predictions(path)
    assert score["leagues"]["欧冠"]["strict"]["n"] == 3
    for scope in ("all", "strict"):
        market = score["groups"][scope]["markets"]["had"]
        assert market["n"] == 3
        assert market["blocks"] == 2
        assert len(market["interval"]) == 2

    rows[0]["absences"]["home"]["captured_utc"] = rows[0]["kickoff_utc"]
    path.write_bytes(b"".join(replay._json(row) for row in rows))
    with pytest.raises(ValueError, match="缺少开球前的采集证明"):
        replay.summarize_predictions(path)
