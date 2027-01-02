"""Full daily inference from checked-in synthetic training and technical fixtures."""
# ruff: noqa: F401, F811

import json
import sqlite3
from datetime import date, timedelta

import numpy as np
import pytest
from sqlalchemy import create_engine

from test_t147_goal_pricing_daily import (
    CODE_SHA,
    CUT,
    KNOWN,
    MISSING,
    RUN,
    daily_database,
    technical_case,
)
from test_t149_goal_pricing_formal import _shell
from test_t164_version_parameters import selected_document
from test_t263_transfers import write_transfers
from test_train_output_t16 import training_db
from zucai.predict.base import utc
from zucai.predict.goal_pricing import formal, manual_lists, t157_model, t164_daily, technical
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LEGACY_METRIC_PROFILE
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.t164_context import DailySchedule, prepare_fold
from zucai.predict.goal_pricing.version_parameters import (
    EXTRAS,
    read_version_parameters,
    write_version_parameters,
)


@pytest.mark.parametrize("version", ["t164-pre", "t164-v2", "t164-v3", "t164-v4"])
def test_daily_full_version_uses_replay_inference_and_freezes_all_current_inputs(
    daily_database, tmp_path, version
):
    params = dict(selected_document(), model_version=version)
    if version != "t164-pre":
        params["metric_profile"] = FULL_METRIC_PROFILE
    guessed = version in ("t164-v3", "t164-v4")
    if guessed:
        params["selected_configuration"].update(personnel_mode="expected", use_absence_counts=False)
    if version == "t164-v4":
        params["selected_configuration"]["extras"] = [*EXTRAS]
        shard = write_transfers(daily_database.parent)
    path = tmp_path / f"goal_pricing_{version}.json"
    write_version_parameters(path, params)
    config = read_version_parameters(version, path=path)
    engine = create_engine(f"sqlite:///{daily_database}")
    shell = _shell(engine)
    engine.dispose()
    envelope = dict(document=config.document, sha256=config.sha256)
    batches, docs = formal.build_formal_batches(
        daily_database,
        [shell],
        RUN,
        technical=technical.read_technical_inputs(daily_database),
        code_sha=CODE_SHA,
        requested_version=version,
        version_parameters=envelope,
        generated_utc=utc(CUT),
        absences={},
    )
    batch, doc = batches[shell["batch_id"]], docs[shell["batch_id"]]
    assert doc["schema_version"] == 4 and doc["params_sha256"] == config.sha256
    assert doc["version_parameters"] == params
    assert doc["hand_lists"]["problems"] == sum(doc["hand_lists"]["problem_counts"].values())
    assert batch.get("metric_profile") == params.get("metric_profile")
    row = next(row for row in batch["predictions"] if row["match_id"] == KNOWN)
    fields = {"form", "motivation", "personnel"}
    if version != "t164-pre":
        fields.update(("absence", "coach", "neutral_venue"))
    if version == "t164-v4":
        fields.update(("referee", "halves"))
    assert row["status"] == "predicted" and row["t164_inputs"].keys() == fields
    assert row["model_version"] == version
    if guessed:
        slot = row["t164_inputs"]["personnel"]["home"]["expected_lineup"]
        assert slot["source"] == "unavailable" and slot["reason"] == "看得清的场不足"
        receipt = doc["expected_lineup_models"]
        if version == "t164-v4":
            assert receipt["transfers"] == {"sha256": shard["sha256"], "rows": shard["rows"]}
            assert receipt["referees"]["files"] == receipt["halves"]["files"] == 0
        else:
            assert not {"transfers", "referees", "halves"} & receipt.keys()
        assert len(receipt["fields"]) == (26 if version == "t164-v4" else 20)
        assert len(receipt["months"][slot["month"]]["groups"]) == 4
    for values in next(
        row for row in doc["absence_variant"]["predictions"] if row["match_id"] == KNOWN
    )["probabilities"].values():
        if values is not None:
            assert abs(sum(values.values()) - 1) <= 1e-9
    original = t164_daily.prepare_fold
    rebuilt = []

    def capture(*args, **kwargs):
        context = original(*args, **kwargs)
        profile = config.metric_profile
        assert context.technical.earned_at(CUT).metric_profile == profile
        assert context.personnel.players.full_metrics == (profile == FULL_METRIC_PROFILE)
        predict = context.fold.predict

        def observe(trial, targets, **flags):
            values = predict(trial, targets, **flags)
            if flags.get("use_absences"):
                rebuilt.extend(zip(targets, values, strict=True))
            return values

        context.fold.predict = observe
        return context

    from unittest.mock import patch

    with (
        patch.object(t164_daily, "prepare_fold", capture),
        patch.object(NeutralVenues, "read", wraps=NeutralVenues.read) as venue_reader,
    ):
        repeat = t164_daily.build_attachments(
            daily_database,
            [shell],
            RUN,
            code_sha=CODE_SHA,
            formal_seconds=None,
            technical=technical.read_technical_inputs(daily_database),
            requested_version=version,
            version_parameters=envelope,
            measure=False,
            generated_utc=utc(CUT),
            absences={},
        )[shell["batch_id"]]
    venue_reader.assert_called_once_with()
    assert repeat["hand_lists"] == doc["hand_lists"]
    predicted = {row["match_id"]: row for row in repeat["absence_variant"]["predictions"]}
    assert rebuilt
    if guessed:
        from zucai.predict.goal_pricing.history import load_corpus
        from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
        from zucai.predict.goal_pricing.t164_model import Trial
        from zucai.predict.goal_pricing.t164_replay import Replay

        corpus = load_corpus(daily_database, with_absences=True)
        worker = Replay(
            corpus,
            daily_database,
            MotivationSchedule(corpus._fixtures, {}, full_profile=True),
            {},
            None,
            metric_profile=FULL_METRIC_PROFILE,
        )
        context = worker._new_fold(utc(CUT), config.parameters)
        targets = context.targets([corpus.fixture(row["match_id"]) for row, _ in rebuilt])
        for enabled, group in ((True, repeat["absence_variant"]), (False, repeat)):
            daily_rows = {r["match_id"]: r for r in group["predictions"]}
            values = context.fold.predict(Trial(**config.trial), targets, use_absences=enabled)
            for target, replayed in zip(targets, values, strict=True):
                stored = daily_rows[target["match_id"]]
                assert stored["t164_inputs"]["personnel"] == replayed["t164_inputs"]["personnel"]
                np.testing.assert_allclose(
                    stored["score_matrix"], replayed["score_matrix"], atol=1e-9, rtol=0
                )
        found = context.personnel.receipts(config.trial.get("extras", ()))
        assert repeat["expected_lineup_models"] == found
    for target, forecast in rebuilt:
        np.testing.assert_allclose(
            predicted[target["match_id"]]["score_matrix"], forecast["score_matrix"], atol=1e-9
        )
    assert "market" not in json.dumps(doc) and "odds" not in json.dumps(doc)


def test_daily_schedule_snapshots_next_fixture_without_changing_historical_rules():
    from test_t157_model import _row

    first, second = _row(25), _row(26)
    second["home_id"] = first["home_id"]
    # The current snapshot includes these actual future identities even without round proofs.
    cutoff = first["kickoff_utc"] - timedelta(hours=1)
    schedule = DailySchedule([first, second], {}, {}, cutoff=cutoff)
    current = schedule.next_match(first, "home", cutoff)
    assert current is not None and current["proof"] == "frozen_daily_schedule"
    assert (
        schedule._proof(schedule._fixtures[-1], cutoff - timedelta(days=1))
        != "frozen_daily_schedule"
    )


def _batch(name, match=KNOWN, cutoff=CUT):
    return dict(
        batch_id=name, as_of_utc=cutoff, generated_utc=cutoff, predictions=[dict(match_id=match)]
    )


def _attachments(database, *batches):
    return t164_daily.build_attachments(
        database,
        batches,
        RUN,
        code_sha=CODE_SHA,
        formal_seconds=None,
        technical=technical.read_technical_inputs(database),
        requested_version="t164-pre",
        measure=False,
    )


def test_hand_lists_use_this_batch_targets_and_one_census_per_cutoff(daily_database, monkeypatch):
    built = []
    census = manual_lists.TableCensus

    def record(*args, cutoff):
        built.append(cutoff)
        return census(*args, cutoff=cutoff)

    monkeypatch.setattr(manual_lists, "TableCensus", record)
    monkeypatch.setattr(t164_daily, "read_league_zones", lambda: {})
    rule = (None, date(2026, 10, 25), frozenset(("A", "B")))
    monkeypatch.setattr(NeutralVenues, "read", lambda: NeutralVenues(fixtures={rule}))
    later = "2026-10-24T01:00:00+00:00"
    docs = _attachments(
        daily_database, _batch("a"), _batch("b", MISSING), _batch("c", cutoff=later)
    )
    assert built == [utc(CUT), utc(later)]
    assert [doc["hand_lists"]["venues"]["items"][0]["outcome"] for doc in docs.values()] == [
        "fixture_matched",
        "fixture_pending",
        "fixture_matched",
    ]


@pytest.mark.parametrize(
    "other_label, expected",
    [(None, "Regular Season - 8"), ("Playoffs", "conflicting archived rounds")],
    ids=["one-missing", "conflicting"],
)
def test_hand_lists_share_grouped_rounds_with_model(daily_database, other_label, expected):
    from unittest.mock import Mock, patch

    with sqlite3.connect(daily_database) as db:
        db.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) "
            "SELECT 'apif:314','apif',league,home_team_id,away_team_id,kickoff_utc,status "
            "FROM matches WHERE match_id=?",
            (KNOWN,),
        )
        for key, label in (("apif:314", "Regular Season - 8"), (KNOWN, other_label)):
            if label:
                db.execute(
                    "INSERT INTO match_rounds(match_id,provider,provider_match_id,round_label,"
                    "via,captured_utc) VALUES (?,'apif','314',?,?,?)",
                    (key, label, "own_row" if key == "apif:314" else "counterpart", CUT),
                )

    grouped = Mock(wraps=DailySchedule.rounds.fget)
    with (
        patch.object(DailySchedule, "rounds", property(grouped)),
        patch.object(t157_model, "LeagueTables", wraps=t157_model.LeagueTables) as tables,
        patch.object(
            manual_lists, "inspect_hand_lists", wraps=manual_lists.inspect_hand_lists
        ) as inspect,
    ):
        _attachments(daily_database, _batch("a"), _batch("b"))

    tables.assert_called_once()
    model_rounds = tables.call_args.args[2]
    assert model_rounds[KNOWN] == model_rounds["apif:314"] == expected
    first, second = inspect.call_args_list
    assert first.args[3] == model_rounds
    assert first.args[3] is second.args[3] is first.kwargs["census"].rounds
    assert grouped.call_count == 2  # Once for the model, once for both batches of checks.


def test_hand_lists_warn_first_five_without_changing_predictions(
    daily_database, monkeypatch, caplog
):
    monkeypatch.setattr(t164_daily, "read_league_zones", lambda: {})
    rules = set()
    monkeypatch.setattr(NeutralVenues, "read", lambda: NeutralVenues(fixtures=rules))
    batch = _batch("check")
    original = _attachments(daily_database, batch)["check"]
    assert original.pop("hand_lists")["problems"] == 0
    assert not [r for r in caplog.records if r.name == t164_daily.__name__]
    rules.update((None, date(2026, 1, i), frozenset((f"错队{i}", "客队"))) for i in range(1, 7))
    changed = _attachments(daily_database, batch)["check"]
    report = changed.pop("hand_lists")
    assert report["problems"] == 6
    assert report["problem_counts"] == dict(adjustments=0, conferences=0, venues=6, league_tables=0)
    assert all(row["outcome"] == "fixture_absent" for row in report["venues"]["items"])
    assert json.dumps(original, sort_keys=True) == json.dumps(changed, sort_keys=True)
    [warning] = [r for r in caplog.records if r.name == t164_daily.__name__]
    assert warning.levelname == "WARNING" and "6 条" in warning.message
    assert all(f"错队{i}" in warning.message for i in range(1, 6))
    assert "错队6" not in warning.message


@pytest.mark.parametrize("where", ["TableCensus", "inspect_hand_lists"])
def test_hand_lists_failure_is_local_to_report(daily_database, monkeypatch, caplog, where):
    def fail(*args, **kwargs):
        raise ValueError("测试检查失败")

    monkeypatch.setattr(manual_lists, where, fail)
    doc = _attachments(daily_database, _batch("keep"))["keep"]
    assert doc["hand_lists"]["status"] == "unavailable"
    assert "测试检查失败" in doc["hand_lists"]["reason"] and "测试检查失败" in caplog.text
    assert (
        doc["predictions"][0]["status"]
        == doc["absence_variant"]["predictions"][0]["status"]
        == "predicted"
    )


def test_hand_lists_validation_is_separate_from_the_prediction_envelope(daily_database):
    batch = _batch("check")
    doc = _attachments(daily_database, batch)["check"]
    section = doc["hand_lists"]
    counts = section["problem_counts"]
    for bad in (
        None,
        dict(section, problems=section["problems"] + 1),
        dict(section, problem_counts=dict(counts, extra=0)),
        dict(section, problem_counts=dict(counts, venues=False)),
        dict(section, venues=dict(section["venues"], items={})),
        dict(section, league_tables={}),
        dict(status="unavailable", reason=""),
    ):
        with pytest.raises(ValueError):
            t164_daily.validate_attachment(dict(doc, hand_lists=bad), batch, RUN)
    unavailable = t164_daily.unavailable_attachment(
        batch,
        RUN,
        version="t164-pre",
        reason="failed",
        code_sha=CODE_SHA,
        database_sha256=doc["database_sha256"],
        formal_seconds=None,
        generated_utc=CUT,
    )
    assert "hand_lists" not in unavailable
    with pytest.raises(ValueError):
        t164_daily.validate_attachment(dict(unavailable, hand_lists=section), batch, RUN)


def test_bad_report_does_not_poison_next_batch_at_same_cutoff(daily_database, monkeypatch):
    inspect = manual_lists.inspect_hand_lists

    def broken_first(rows, targets, *args, **kwargs):
        result = inspect(rows, targets, *args, **kwargs)
        if targets:
            result["problems"] += 1
        return result

    monkeypatch.setattr(manual_lists, "inspect_hand_lists", broken_first)
    docs = _attachments(daily_database, _batch("bad"), _batch("next", MISSING))
    assert docs["bad"]["hand_lists"]["status"] == "unavailable"
    assert docs["bad"]["predictions"][0]["status"] == "predicted"
    assert "problem_counts" in docs["next"]["hand_lists"]


@pytest.mark.parametrize("extra", ["referee", "halves"])
def test_an_unreadable_file_leaves_the_day_on_the_requested_version(
    daily_database, tmp_path, caplog, extra
):
    from test_t263_halves import NOTHING, write_halves
    from test_t263_strictness import UNKNOWN, write_referees

    receipt, unknown, write, message = dict(
        referee=("referees", UNKNOWN, write_referees, "裁判的名字没有还原"),
        halves=("halves", NOTHING, write_halves, "上下半场的数没有还原"),
    )[extra]
    version = "t164-v4"
    params = dict(selected_document(), model_version=version, metric_profile=FULL_METRIC_PROFILE)
    params["selected_configuration"].update(
        personnel_mode="expected", use_absence_counts=False, extras=[extra]
    )
    path = tmp_path / f"goal_pricing_{version}.json"
    write_version_parameters(path, params)
    config = read_version_parameters(version, path=path)
    engine = create_engine(f"sqlite:///{daily_database}")
    shell = _shell(engine)
    engine.dispose()

    def build(files=0):
        batches, docs = formal.build_formal_batches(
            daily_database,
            [shell],
            RUN,
            technical=technical.read_technical_inputs(daily_database),
            code_sha=CODE_SHA,
            requested_version=version,
            version_parameters=dict(document=config.document, sha256=config.sha256),
            generated_utc=utc(CUT),
            absences={},
        )
        batch, doc = batches[shell["batch_id"]], docs[shell["batch_id"]]
        assert batch["formal_model_version"] == version
        assert doc["expected_lineup_models"][receipt]["files"] == files
        row = next(row for row in batch["predictions"] if row["match_id"] == KNOWN)
        assert row["status"] == "predicted" and row["t164_inputs"][extra] == unknown
        return row["score_matrix"]

    missing = build()
    [path] = write(daily_database.parent)
    good = path.read_bytes()
    path.write_bytes(b"broken file")
    caplog.clear()
    assert build() == missing
    assert caplog.text.count(message) == 1
    path.write_bytes(good)
    assert build(files=1) == missing
