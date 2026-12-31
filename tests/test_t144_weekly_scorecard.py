"""Offline weekly scorecard against genuine frozen fixture shapes and observations."""

import hashlib
import json
import math
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, date, datetime, timedelta

import pytest

from forecast_publication_support import confirm_fixture
from test_forecast_archive import staged_run
from test_stats_workflow import condition, evaluate, jobs, step
from test_t149_model_archive import DAYS, PUBLISHED, RUN, _stage_goal_run
from zucai import daily_digest, forecast_archive
from zucai.cloud_feeds import export_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Odds, Result, Team
from zucai.predict.derive import crs, had, hafu, ttg
from zucai.predict.goal_pricing.evaluation import BUCKETS
from zucai.report.render import load_batch, write_report
from zucai.scoreboard import command, weekly, weekly_render
from zucai.scoreboard.score import record_key
from zucai.scoreboard.weekly_metrics import archived_scores, summarize

FRIDAY = "2026-11-06"
GENERATION = "2026-11-02T18:00:00+00:00"
SCORE_AT = datetime(2026, 11, 6, 2, 45, tzinfo=UTC)
ACTUAL = dict(had="h", crs="1:0", ttg="1", hafu="dh")
HALF = dict(tier="league", share=0.5, ht_matches=2, ht_goals=3, full_goals=6)


def _grid(home, away):
    grid = [[0.0] * 10 for _ in range(10)]
    grid[0][0], grid[1][0], grid[0][1] = 1 - home - away, home, away
    return grid


def _half(grid):
    return dict(
        status="experimental",
        probabilities=hafu(grid, HALF["share"]),
        share=HALF["share"],
        share_tier=HALF["tier"],
        share_ht_matches=HALF["ht_matches"],
        share_ht_goals=HALF["ht_goals"],
        share_full_goals=HALF["full_goals"],
    )


def _forecast(row, home, away):
    grid = _grid(home, away)
    return dict(
        row,
        score_matrix=grid,
        model_probabilities=had(grid),
        half_full_time=_half(grid),
        top_scores=[{"score": "1-0", "probability": home}],
        jc_num="周二001",
    )


def _goal_row(row, home, away):
    grid = _grid(home, away)
    return dict(
        row,
        score_matrix=grid,
        expected_home_goals=home,
        expected_away_goals=away,
        probabilities=dict(had=had(grid), crs=crs(grid), ttg=ttg(grid), hafu=hafu(grid)),
        half_share=HALF,
        half_share_reason_code=None,
    )


def _promote_goal_fixture(stage, run):
    run["formal_model_version"] = "t148-v1"
    for entry in run["forecasts"].values():
        folder = stage / entry["path"]
        batch = load_batch(folder / "forecast.json")
        goal_path = stage / entry["goal_pricing_path"]
        attachment = json.loads(goal_path.read_bytes())
        base = _goal_row(attachment["predictions"][0], 0.4, 0.1)
        variant = _goal_row(base, 0.6, 0.1)
        base_absence = dict(
            missing_n=None, effective_missing_n=None, source=None, captured_utc=None
        )
        variant.update(
            model_version="t148-v1",
            absences=dict(
                reason=None,
                home=dict(
                    missing_n=1,
                    effective_missing_n=1,
                    source="captured",
                    captured_utc="2026-11-02T17:00:00+00:00",
                    expected_goals_delta=0.6 - 0.4,
                ),
                away=dict(base_absence, expected_goals_delta=0.0),
            ),
        )
        attachment.update(
            schema_version=3,
            predictions=[base],
            absence_variant=dict(
                model_version="t148-v1",
                status="complete",
                reason_code=None,
                training_absence_rows=2,
                predictions=[variant],
            ),
        )
        attachment["technical_rows"]["match_injuries"] = 2
        prediction = _forecast(batch["predictions"][0], 0.6, 0.1)
        prediction.update(
            model_version="t148-v1",
            absences=variant["absences"],
            team_strengths=dict(
                method="goal-pricing",
                home_expected_goals=0.6,
                away_expected_goals=0.1,
            ),
        )
        batch.update(formal_model_version="t148-v1", predictions=[prediction])
        batch["models"][0]["model_version"] = "t148-v1"
        shutil.rmtree(folder)
        write_report(batch, folder)
        forecast_archive._write(goal_path, attachment)


def _fallback_run(tmp_path, archive):
    stage, run = staged_run(tmp_path, "later-fallback")
    later = (PUBLISHED + timedelta(hours=1)).isoformat()
    run.update(generated_utc=later, formal_fallback_reason="goal_pricing_failed")
    day = DAYS[1]
    entry = run["forecasts"][day]
    directory = stage / entry["path"]
    batch = load_batch(directory / "forecast.json")
    source = load_batch(archive / f"forecasts/{day}/{RUN}/forecast.json")
    row = dict(
        source["predictions"][0],
        model_name="dixon-coles",
        model_version=batch["models"][0]["model_version"],
        p2_ready=True,
        p2_label="P2 可用",
    )
    row.pop("absences")
    row.pop("paper_eligible")
    batch.update(
        generated_utc=later,
        formal_fallback_reason="goal_pricing_failed",
        predictions=[_forecast(row, 0.2, 0.1)],
    )
    entry.update(generated_utc=later, predicted=1)
    shutil.rmtree(directory)
    write_report(batch, directory)
    forecast_archive.publish_forecasts(archive, stage, run)
    confirm_fixture(archive, only_unpublished=True)


def _database(path):
    engine = get_engine(path)
    init_db(engine)
    with session_scope(engine) as session:
        home, away = Team(name="A"), Team(name="B")
        session.add_all([home, away])
        session.flush()
        for day in DAYS:
            kickoff = datetime.fromisoformat(f"{day}T12:00:00+00:00")
            key = f"jc:{day}"
            session.add(
                Match(
                    match_id=key,
                    source="jc",
                    league="英超",
                    home_team_id=home.id,
                    away_team_id=away.id,
                    kickoff_utc=kickoff.isoformat(),
                    jc_num="周二001",
                    status="finished",
                )
            )
            session.flush()
            session.add(
                Result(
                    match_id=key,
                    home_goals=1,
                    away_goals=0,
                    ht_home_goals=0,
                    ht_away_goals=0,
                    available_utc=(kickoff + timedelta(hours=3)).isoformat(),
                    available_source="captured",
                )
            )
            for pool, labels in BUCKETS.items():
                snapshots = (
                    [
                        (GENERATION, 2.0, 4.0),
                        ("2026-11-02T18:30:00+00:00", 3.0, 5.0),
                    ]
                    if day == DAYS[0]
                    else [("2026-11-03T12:00:00+00:00", 3.0, 5.0)]
                )
                for stamp, favorite, other in snapshots:
                    for label in labels:
                        archived = {
                            "胜其他": "5+",
                            "平其他": "draw_other",
                            "负其他": "away_other",
                        }.get(label, label)
                        session.add(
                            Odds(
                                match_id=key,
                                pool=pool,
                                line=0,
                                selection=archived,
                                price=favorite if label == ACTUAL[pool] else other,
                                snapshot_utc=stamp,
                            )
                        )
    engine.dispose()


@pytest.fixture
def weekly_archive(tmp_path):
    archive = tmp_path / "archive"
    database = tmp_path / "seed.db"
    _database(database)
    export_feeds(database, archive, date.fromisoformat(FRIDAY), "weekly-source")
    stage, run, shadows = _stage_goal_run(tmp_path)
    _promote_goal_fixture(stage, run)
    forecast_archive.publish_forecasts(archive, stage, run)
    confirm_fixture(archive, PUBLISHED.isoformat())
    # Compare the same-pack background model and distinguish it from a later official fallback.
    for day in DAYS:
        document = shadows[day]
        document["predictions"] = [_forecast(document["predictions"][0], 0.4, 0.25)]
        forecast_archive.attach_dixon_coles(archive, document, RUN, day)
    confirm_fixture(archive, (PUBLISHED + timedelta(minutes=2)).isoformat(), only_unpublished=True)
    _fallback_run(tmp_path, archive)
    command.run(archive, as_of=SCORE_AT)
    return archive, database


def _files(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_real_weekly_report_uses_last_official_batch_its_shadow_and_archived_blind(weekly_archive):
    archive, database = weekly_archive
    before, db_before = _files(archive), database.read_bytes()
    report = weekly.run(archive, FRIDAY, now=SCORE_AT)
    card = json.loads(report.with_suffix(".json").read_bytes())
    stores = [
        json.loads(line)
        for line in before[report.parents[1].relative_to(archive) / "markets.jsonl"].splitlines()
    ]
    assert card["period"]["matches"] == card["cumulative"]["matches"] == 2
    first, second = card["matches"]
    assert first["batch_id"] == f"{RUN}-{DAYS[0]}"
    assert second["batch_id"] == f"later-fallback-{DAYS[1]}"
    assert second["formal_group"] == "fallback"
    assert not second["scores"]["odds"] and "shadow" not in second["scores"]
    assert "shadow" in first["scores"] and "absences" not in first["scores"]
    assert first["scores"]["with_absences"]["had"]["log_loss"] == pytest.approx(-math.log(0.6))
    assert first["scores"]["without_absences"]["had"]["log_loss"] == pytest.approx(-math.log(0.4))
    expected = dict(had=0.6, crs=0.6, ttg=0.7, hafu=0.3)
    shadow = dict(had=0.4, crs=0.4, ttg=0.65, hafu=0.2)
    markets = card["period"]["markets"]
    for pool, totals in markets.items():
        for name in ("formal", "shadow", "fallback", "odds"):
            assert totals["models"][name]["n"] == 1
        assert totals["models"]["formal"]["log_loss"] == pytest.approx(-math.log(expected[pool]))
        assert totals["models"]["shadow"]["log_loss"] == pytest.approx(-math.log(shadow[pool]))
        assert totals["models"]["odds"]["log_loss"] == pytest.approx(
            -math.log(2 / (len(BUCKETS[pool]) + 1))
        )
        assert first["scores"]["odds"][pool]["snapshot_utc"] == GENERATION
        for pair in totals["comparisons"].values():
            assert pair["n"] == 1 and pair["difference"] is pair["ci95"] is None
    assert markets["had"]["models"]["formal"]["hit_rate"] == 1
    assert markets["hafu"]["models"]["formal"]["hit_rate"] == 0
    assert markets["crs"]["models"]["formal"]["top_five_hit_rate"] == 1
    assert markets["ttg"]["models"]["formal"]["expected_goals"] == pytest.approx(0.7)
    assert markets["ttg"]["models"]["odds"]["expected_goals"] is None
    assert markets["ttg"]["models"]["odds"]["actual_goals"] == 1
    stored = next(row for row in stores if row["record_id"] == first["record_id"])
    assert first["scores"]["blind"]["crs"]["log_loss"] == stored["score"]["baseline_log_loss"]
    assert first["scores"]["blind"]["ttg"]["actual_goals"] == 1
    lines = report.read_text().splitlines()
    assert all("场次太少，不下结论" in line for line in lines[2:6])
    assert "这是第一张" in report.read_text()
    assert all((archive / path).read_bytes() == value for path, value in before.items())
    assert database.read_bytes() == db_before
    first_output = _files(report.parent)
    assert weekly.run(archive, FRIDAY, now=SCORE_AT) == report
    assert _files(report.parent) == first_output
    revised = weekly.run(archive, FRIDAY, reissue=True, now=SCORE_AT)
    assert revised.name == FRIDAY + "-2.md"
    assert all((report.parent / path).read_bytes() == value for path, value in first_output.items())


def test_post_generation_quotes_cannot_change_weekly_bytes(weekly_archive, tmp_path):
    archive, database = weekly_archive
    original = weekly.run(archive, FRIDAY, now=SCORE_AT)
    variant = tmp_path / "changed"
    shutil.copytree(archive, variant, ignore=shutil.ignore_patterns("weekly"))
    with closing(sqlite3.connect(database)) as db, db:
        db.execute(
            "UPDATE odds SET price=52 WHERE julianday(snapshot_utc)>julianday(?)",
            (GENERATION,),
        )
    export_feeds(database, variant, date.fromisoformat(FRIDAY), "changed-future-odds")
    changed = weekly.run(variant, FRIDAY, now=SCORE_AT)
    assert changed.read_bytes() == original.read_bytes()
    assert changed.with_suffix(".json").read_bytes() == original.with_suffix(".json").read_bytes()


def test_archived_half_time_losses_do_not_pair_with_a_corrected_label(weekly_archive):
    archive, _database = weekly_archive
    scores, _, summary, _ = command.read_state(archive)
    markets, _ = command._read_markets(archive, summary)
    score = next(row for row in scores if row["batch_id"] == f"{RUN}-{DAYS[0]}")
    sidecar = next(row for row in markets if row["record_id"] == score["record_id"])
    corrected = dict(home_goals=1, away_goals=0, ht_home_goals=1, ht_away_goals=0)
    model, blind = archived_scores(score, sidecar, corrected)
    assert set(model) == set(blind) == {"had", "crs", "ttg"}


@pytest.mark.parametrize(("actual", "delta"), [("h", -0.0704), ("d", 0.0), ("a", 0.1)])
def test_blind_outcome_uses_the_stored_three_year_frequencies(actual, delta):
    result = dict(home_goals=int(actual == "h"), away_goals=int(actual == "a"))
    score = dict(
        actual=actual,
        model=dict(log_loss=1.0039, probabilities=dict(h=0.6, d=0.3, a=0.1)),
        uniform=dict(log_loss=math.log(3), probabilities=dict.fromkeys("hda", 1 / 3)),
    )
    block = dict(
        actual=f"{result['home_goals']}:{result['away_goals']}",
        model_log_loss=1.7,
        model_hit=False,
        baseline_log_loss=2.1,
        baseline_hit=False,
    )
    model, blind = archived_scores(
        score, {"score": dict(block, outcome_log_loss_difference=delta)}, result
    )
    assert model["had"]["log_loss"] == 1.0039
    assert blind["had"] == dict(log_loss=pytest.approx(1.0039 - delta), hit=actual == "h")
    for old in (
        {},
        {"score": block},
        {"score": dict(block, actual="2:1", outcome_log_loss_difference=delta)},
    ):
        model, blind = archived_scores(score, old, result)
        assert "had" in model and "had" not in blind


def test_weekly_comparison_warns_only_for_unequal_counts():
    period, cumulative = summarize([]), summarize([])
    card = dict(
        period_end_beijing=FRIDAY,
        score_through_utc=GENERATION,
        period=dict(matches=0, markets=period),
        cumulative=dict(matches=0, markets=cumulative),
        previous=None,
    )
    note = "场数不一样的两行不能直接比，同一批比赛的比较看下一张表。"
    assert note not in weekly_render.render(card).decode()
    for models in (period["had"]["models"], cumulative["had"]["models"]):
        for row in models.values():
            row["n"] = 50
    assert note not in weekly_render.render(card).decode()
    period["had"]["models"]["odds"]["n"] = 48
    text = weekly_render.render(card).decode()
    assert text.count(note) == 1
    assert text.index("| 范围 | 来源") < text.index(note) < text.index("| 范围 | 同场比较")
    assert "三年" in text and "频率" in text


@pytest.mark.parametrize(
    ("last", "phrase"),
    [
        (0.3, "比上期好"),
        (-0.3, "比上期差"),
        (0.2, "和上期比说不准"),
        (-0.2, "和上期比说不准"),
        (None, "场次太少，不下结论"),
    ],
)
def test_weekly_progress_needs_last_week_outside_this_weeks_interval(last, phrase):
    pair = dict(difference=-0.1, ci95=[-0.2, 0.2])
    assert phrase in weekly_render._progress("had", pair, 0.5, {"formal_odds": {"had": last}})


def test_paired_loss_uses_only_shared_matches_and_day_blocks():
    rows = [
        {
            "kickoff_utc": ("2026-11-03T10:30:00Z" if n < 15 else "2026-11-03T20:30:00Z"),
            "scores": {
                label: {pool: dict(log_loss=loss, hit=True) for pool in BUCKETS}
                for label, loss in (
                    ("formal", 0.25 if n < 15 else 0.75),
                    ("odds", 1.25),
                    ("blind", 1.0),
                    ("shadow", 1.5),
                    ("with_absences", 0.5),
                    ("without_absences", 1.5),
                )
                if n < 30 or label == "formal"
            },
        }
        for n in range(31)
    ]
    report = summarize(rows)
    assert report == summarize(rows)
    for pool in BUCKETS:
        pairs = report[pool]["comparisons"]
        assert pairs["formal_odds"]["n"] == 30
        assert pairs["formal_odds"]["difference"] == -0.75
        assert pairs["formal_odds"]["ci95"] == [-1.0, -0.5]
        assert pairs["formal_blind"]["difference"] == -0.5
        assert pairs["formal_shadow"]["difference"] == -1.0
        assert pairs["absence"]["difference"] == -1.0


def test_period_bounds_actual_kickoff_and_latest_valid_frozen_batch():
    end = datetime(2026, 11, 6, 4, tzinfo=UTC)
    start = end - timedelta(days=7)
    after = end + timedelta(days=1)
    forecasts, results, scores = [], {}, {}
    boundaries = (
        ("before", start - timedelta(seconds=1)),
        ("left", start),
        ("right", end - timedelta(seconds=1)),
        ("after", end),
    )
    for name, kickoff in boundaries:
        key = f"jc:{name}"
        base = dict(
            match_id=key,
            source="jc",
            league="英超",
            home="A",
            away="B",
            kickoff_utc=kickoff.isoformat(),
        )
        generated = (kickoff - timedelta(hours=1)).isoformat()
        forecasts.append(
            dict(
                base,
                batch_id="valid",
                status="predicted",
                mode="prematch",
                jc_num="周二001",
                as_of_utc=generated,
                generated_utc=generated,
                published_utc=generated,
            )
        )
        available = (kickoff + timedelta(hours=3)).isoformat()
        results[key] = dict(
            base,
            status="finished",
            home_goals=1,
            away_goals=0,
            available_utc=available,
            available_source="captured",
        )
        scores[record_key(key, "valid")] = dict(
            batch_id="valid", home_goals=1, away_goals=0, available_utc=available
        )
    left = forecasts[1]
    too_late = (start + timedelta(minutes=1)).isoformat()
    forecasts.append(
        dict(
            left,
            batch_id="obsolete-kickoff",
            kickoff_utc=(start + timedelta(hours=1)).isoformat(),
            generated_utc=too_late,
            published_utc=too_late,
        )
    )
    paired, excluded = weekly._eligible(forecasts, scores, results, {}, start, end, start, after)
    assert [(row["match_id"], row["batch_id"]) for row, _, _ in paired] == [
        ("jc:left", "valid"),
        ("jc:right", "valid"),
    ]
    assert excluded == {}


def test_previous_report_is_read_from_saved_json(weekly_archive, monkeypatch):
    archive, _ = weekly_archive
    initial = weekly.run(archive, FRIDAY, now=SCORE_AT)
    previous = json.loads(initial.with_suffix(".json").read_bytes())
    for pool in BUCKETS:
        previous["period"]["markets"][pool]["comparisons"]["formal_odds"]["difference"] = 0.25
    initial.with_suffix(".json").write_bytes(weekly._json(previous))

    summarize_original = weekly.summarize
    deltas = iter((0.125, 0.0625))

    def summarized(rows):
        result = summarize_original(rows)
        difference = next(deltas)
        for pool in BUCKETS:
            result[pool]["comparisons"]["formal_odds"].update(
                n=30, difference=difference, status="measured", ci95=[-0.05, 0.35]
            )
        return result

    monkeypatch.setattr(weekly, "summarize", summarized)
    next_card = weekly.run(archive, "2026-11-13")
    assert next_card.read_text().count("上期 +0.2500，本期 +0.1250，累计 +0.0625") == 4
    assert next_card.read_text().count("和上期比说不准，一周的起伏比这个差别大") == 4
    assert json.loads(next_card.with_suffix(".json").read_bytes())["previous"]["sha256"] == (
        hashlib.sha256(initial.with_suffix(".json").read_bytes()).hexdigest()
    )


def test_manual_cli_only_exports_weekly_files_and_links_only_supplied_friday(
    weekly_archive, monkeypatch, tmp_path
):
    archive, _ = weekly_archive
    original = _files(archive)
    output = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "scoreboard",
            "run",
            "--archive",
            str(archive),
            "--dispatch-options",
            json.dumps({"weekly_end": FRIDAY}),
        ],
    )
    command.main()
    relative = "scoreboard/weekly/2026-11-06.md"
    assert output.read_text() == f"weekly_scorecard={relative}\n"
    assert all((archive / key).read_bytes() == value for key, value in original.items())
    first_weekly = _files(archive / weekly.DIRECTORY)
    options = {"weekly_end": FRIDAY, "weekly_reissue": True}
    monkeypatch.setattr(
        sys,
        "argv",
        ["scoreboard", "run", "--archive", str(archive), "--dispatch-options", json.dumps(options)],
    )
    command.main()
    revised = "scoreboard/weekly/2026-11-06-2.md"
    assert output.read_text().splitlines()[-1] == f"weekly_scorecard={revised}"
    assert all(
        (archive / weekly.DIRECTORY / key).read_bytes() == value
        for key, value in first_weekly.items()
    )
    monkeypatch.setattr(
        sys, "argv", ["scoreboard", "weekly", "--archive", str(archive), "--period-end", FRIDAY]
    )
    command.main()
    assert output.read_text().splitlines()[-1] == f"weekly_scorecard={revised}"
    stable = _files(archive)
    options["weekly_end"] = "2026-11-07"
    monkeypatch.setattr(
        sys,
        "argv",
        ["scoreboard", "run", "--archive", str(archive), "--dispatch-options", json.dumps(options)],
    )
    with pytest.raises(SystemExit) as exc:
        command.main()
    assert exc.value.code == 2 and _files(archive) == stable

    for offset in (0, 1):
        now = SCORE_AT + timedelta(days=offset)
        normal = daily_digest.generate(archive, tmp_path / f"normal-{offset}", now=now)
        linked = daily_digest.generate(
            archive,
            tmp_path / f"linked-{offset}",
            now=now,
            weekly_scorecard=revised,
        )
        before, after = normal.read_text().splitlines(), linked.read_text().splitlines()
        if offset:
            assert before == after
        else:
            difference = [line for line in after if "本周成绩单已出" in line]
            assert len(difference) == 1 and revised in difference[0]
            assert before == after


def test_friday_digest_uses_latest_verified_card_until_midnight(weekly_archive, tmp_path, caplog):
    archive, _ = weekly_archive

    def digest(label, now=SCORE_AT, supplied=None):
        return daily_digest.generate(
            archive, tmp_path / label, now=now, weekly_scorecard=supplied
        ).read_text()

    empty = digest("before")
    assert "本周成绩单已出" not in empty
    first = weekly.run(archive, FRIDAY, now=SCORE_AT).relative_to(archive).as_posix()
    weekly.run(archive, FRIDAY, now=SCORE_AT, reissue=True)
    latest = weekly.run(archive, FRIDAY, now=SCORE_AT, reissue=True)
    path = f"scoreboard/weekly/{FRIDAY}-3.md"
    linked = digest("latest")
    line = f"本周成绩单已出。[{path}](../{path})\n"
    assert linked.count(line) == 1 and linked.replace(line, "") == empty
    assert digest("supplied", supplied=first) == linked.replace(path, first)
    assert path in digest("friday", datetime(2026, 11, 6, 15, 59, tzinfo=UTC))
    assert "本周成绩单已出" not in digest("saturday", datetime(2026, 11, 6, 16, tzinfo=UTC))
    (archive / first).write_bytes(b"tampered")
    assert digest("fallback", supplied=first) == linked
    caplog.clear()
    latest.write_bytes(b"tampered")
    assert digest("invalid") == empty
    assert caplog.text.count("每周成绩单待核对") == 1


def test_backdated_weekly_job_links_todays_card_only_on_friday(weekly_archive, tmp_path):
    archive, _ = weekly_archive
    old = weekly.run(archive, FRIDAY, now=SCORE_AT).relative_to(archive).as_posix()
    friday = SCORE_AT + timedelta(days=7)
    today = weekly.run(archive, "2026-11-13", now=friday).relative_to(archive).as_posix()
    for offset in (0, 1):
        text = daily_digest.generate(
            archive, tmp_path / "daily", now=friday + timedelta(days=offset), weekly_scorecard=old
        ).read_text()
        lines = [line for line in text.splitlines() if "本周成绩单已出" in line]
        assert lines == ([] if offset else [f"本周成绩单已出。[{today}](../{today})"])


def test_weekly_workflow_orders_scoring_then_generation_and_only_early_schedule():
    workflow = jobs()
    board = workflow["scoreboard"]
    marker = "Generate weekly scorecard for the first Friday slot"
    generate = step(marker, board)
    for context, accepted in [
        ({"github.event_name": "schedule", "github.event.schedule": "40 2 * * *"}, True),
        ({"github.event_name": "schedule", "github.event.schedule": "40 7 * * *"}, False),
        ({"github.event_name": "schedule", "github.event.schedule": "40 9 * * *"}, False),
        ({"github.event_name": "workflow_dispatch", "inputs.operation": "scoreboard"}, False),
    ]:
        assert evaluate(condition(generate), **context) is accepted
    assert (
        board.index("Restore, score frozen predictions")
        < board.index(marker)
        < board.index("Publish scoreboard")
    )
    assert "steps.weekly.outputs.weekly_scorecard || steps.score.outputs.weekly_scorecard" in board
    assert "steps.publish.outcome == 'success' &&" in board
    assert "id: publish" in step("Publish scoreboard", board)
    assert (
        "WEEKLY_SCORECARD: ${{ needs.scoreboard.outputs.weekly_scorecard }}" in workflow["digest"]
    )
    assert '--dispatch-options "$SCOREBOARD_OPTIONS"' in step(
        "Restore, score frozen predictions", board
    )
    assert weekly.dispatch_options('{"slot":"late"}') == (None, False)


@pytest.mark.parametrize(
    "options",
    [
        '{"weekly_reissue":true}',
        '{"weekly_end":"2026-11-07"}',
        '{"weekly_end":6}',
        '{"weekly_end":"2026-11-06","weekly_reissue":"false"}',
    ],
)
def test_manual_weekly_period_and_revision_are_validated(options):
    with pytest.raises(ValueError):
        weekly.dispatch_options(options)
