"""Synthetic, offline checks for the T170 experiment protocol and report."""

import json
import shutil
import subprocess
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from test_cloud_predict import scheduled_archive  # noqa: F401
from test_stats_rows import LocalRelease
from test_t147_goal_pricing_publication import _add_release_technical_rows
from test_t155_people_identity import APPROVAL
from test_t170_daily import _add_people
from zucai.cloud_feeds import restore_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Result, Team
from zucai.predict.base import utc
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LEGACY_METRIC_PROFILE
from zucai.predict.goal_pricing.replay import _digest
from zucai.predict.goal_pricing.t164_selection import FRESH_START, HOLDOUT_START, SELECTION_START
from zucai.predict.goal_pricing.t170_replay import (
    CAPTURE_FOLDER,
    INJURIES_AUDIT,
    _source_snapshot,
    _transfer_future_use,
    _verify_people_core,
    _write_version,
    freeze_then_replay,
    run,
)
from zucai.predict.goal_pricing.t170_report import render, summarize
from zucai.predict.goal_pricing.t170_selection import DISCOUNTS, MODES, THRESHOLDS, tune_turnover
from zucai.predict.goal_pricing.t170_snapshot import (
    APPROVAL_SNAPSHOT,
    PeopleSnapshotError,
    restore_people_snapshot,
)
from zucai.predict.goal_pricing.technical import restore_technical_database
from zucai.predict.goal_pricing.version_parameters import (
    read_version_parameters,
    write_version_parameters,
)
from zucai.stats_archive import ROWS_MANIFEST
from zucai.stats_audit import AUDIT_FILE, audit_files


def _base():
    source = Path(__file__).parents[1] / "data/model/goal_pricing_t164-pre.json"
    return read_version_parameters("t164-pre", path=source)


def test_t170_ties_choose_simplest_and_keep_all_nine_threshold_discounts():
    selected, score, rounds = tune_turnover(_base().trial, lambda candidates: [1] * len(candidates))
    assert selected.mode == "none" and score == 1
    assert [step["stage"] for step in rounds] == ["threshold_discount", "mode"]
    assert [
        (entry["config"]["threshold"], entry["config"]["discount"]) for entry in rounds[0]["trials"]
    ] == [(t, d) for t in THRESHOLDS for d in DISCOUNTS]
    assert [entry["config"]["mode"] for entry in rounds[1]["trials"]] == list(MODES)
    assert selected.threshold == 0.35 and selected.discount == 0.7


@pytest.mark.parametrize(
    ("mode", "extra"),
    [
        ("a", ["player_half_life_days"]),
        ("b", ["regularization", "player_shrinkage_matches", "player_half_life_days"]),
        ("ab", ["regularization", "player_shrinkage_matches", "player_half_life_days"]),
    ],
)
def test_t170_supplements_only_used_parameters_after_freezing_mode_and_threshold(mode, extra):
    base = _base().trial

    def score(candidates):
        return [
            (0 if candidate.mode == mode else 0.01)
            + (0 if candidate.threshold == 0.25 and candidate.discount == 0.5 else 0.001)
            + sum(
                abs(a - b) / 1000
                for a, b in zip(candidate.player_parameters, (3, 10, 90), strict=True)
            )
            for candidate in candidates
        ]

    selected, _, rounds = tune_turnover(base, score)
    assert selected.mode == mode
    assert (selected.threshold, selected.discount) == (0.25, 0.5)
    assert [item["stage"] for item in rounds] == ["threshold_discount", "mode", *extra]
    assert selected.player_parameters == ((10, 5, 90) if mode == "a" else (3, 10, 90))
    weighted = dict(base, personnel_mode="weighted")
    assert len(tune_turnover(weighted, score)[2]) == 2


@pytest.mark.parametrize("tamper", [False, True])
def test_freeze_precedes_evaluation_and_version_preserves_t164_base(tmp_path, tamper):
    base = _base()
    selection_file = tmp_path / "selection.json"
    version_path = tmp_path / "goal_pricing_t170-v1.json"
    end = utc("2026-12-14T00:00Z")
    windows = []

    class FixtureReplay:
        def fixtures(self, start, stop):
            windows.append((start, stop))
            if start == utc(SELECTION_START):
                assert not selection_file.exists()
                return [dict(match_id="offline:choose", kickoff_utc=utc("2026-05-11T12:00Z"))]
            assert start == utc(HOLDOUT_START) and stop == end
            assert selection_file.exists() and version_path.exists()
            assert (tmp_path / "selection.sha256").read_text().split()[0] == _digest(selection_file)
            return [dict(match_id="offline:judge", kickoff_utc=FRESH_START)]

        def score_candidates(self, weeks, choices):
            assert not selection_file.exists()
            assert [row["match_id"] for _, batch in weeks for row in batch] == ["offline:choose"]
            return [1.0 for _ in choices]

        def selection_coverage(self, _weeks, _selected):
            return {"matches_with_transfers": 0, "matches_with_player_data": 0}

        def compare(self, weeks, selected, directory):
            assert selected.mode == "none"
            assert [row["match_id"] for _, batch in weeks for row in batch] == ["offline:judge"]
            if tamper:
                (directory / "selection.json").write_text("{}")
            return {"matches": 1}

    worker = FixtureReplay()
    worker.base = base

    def publish(receipt, selected, digest):
        _write_version(version_path, worker, selected, receipt, digest, "a" * 40, "fixture-pr")

    if tamper:
        with pytest.raises(ValueError, match="封存"):
            freeze_then_replay(worker, tmp_path, end, publish_version=publish)
        return
    selection, digest, evaluation = freeze_then_replay(
        worker, tmp_path, end, publish_version=publish
    )
    assert len(windows) == 2 and selection["indistinguishable"] and evaluation == {"matches": 1}
    saved = read_version_parameters("t170-v1", path=version_path).document
    assert saved["selected_configuration"] == base.trial
    assert saved["parameters"] == base.document["parameters"]
    assert saved["weights"] == base.weights and saved["selection_sha256"] == digest
    assert "player_parameters" not in saved["turnover"]


def _row(number, stamp, *, uncovered=(), recent=False):
    values = {
        "selected": 0.6,
        "t164": 0.4,
        "t148-v1": 0.5,
        "a": 0.4,
        "b": 0.58,
        "ab": 0.6,
        "delayed": 0.55,
    }
    return {
        "match_id": f"offline:{number}",
        "league": "英超",
        "kickoff_utc": stamp,
        "actual": {"home_goals": 1, "away_goals": 0},
        "group": {"uncovered_reasons": list(uncovered), "recent_turnover": recent},
        "predictions": {
            name: {"probabilities": {"had": {"h": p, "d": 0.3, "a": 0.7 - p}}}
            for name, p in values.items()
        },
    }


def test_report_pairs_scope_and_three_date_blocks_and_rejects_markets_in_team_bytes():
    rows = [
        _row(1, "2026-12-04T23:59:59.999999Z", uncovered=("unapproved", "out_of_scope")),
        _row(2, "2026-12-05T00:00:00Z", recent=True),
        _row(3, "2026-12-12T10:00Z", uncovered=("no_transfers",)),
    ]
    refs = {row["match_id"]: {} for row in rows}
    refs["offline:2"] = {"market": {"had": {"h": 0.1, "d": 0.3, "a": 0.6}}}
    summary = summarize(rows, refs)
    assert [part["n"] for part in summary["blocks"].values()] == [1, 2, 3]
    assert summary["blocks"]["fresh"]["point_only"]
    assert summary["blocks"]["fresh"]["comparisons"]["t164"]["had"]["interval"] is None
    combined = summary["blocks"]["combined"]
    assert combined["comparisons"]["t164"]["had"]["interval"]
    assert combined["comparisons"]["market"]["had"]["n"] == 1
    assert combined["a_b_effects"]["a"]["had"]["difference"] == 0
    assert summary["groups"]["uncovered"]["n"] == 2
    for name in ("unapproved", "out_of_scope", "no_transfers"):
        assert summary["groups"]["uncovered:" + name]["n"] == 1
    assert summary["groups"]["change_last_120_days"]["n"] == 1
    selection = {
        "selected": {"mode": "ab"},
        "t164_trial": _base().trial,
        "matches": 1,
        "coverage": {"matches_with_transfers": 1, "matches_with_player_data": 1},
        "indistinguishable": False,
    }
    manifest = {
        "status": "初步（离线构造）",
        "data_commit": "x",
        "people_manifest_sha256": "sha-a",
        "identity": {"sha256": "sha-b"},
        "approval_source": {
            "origin": "feed_snapshot",
            "file": APPROVAL_SNAPSHOT,
            "sha256": "sha-b",
        },
        "archived_transfer_rows": 2,
        "selection_sha256": "sha-c",
        "elapsed_seconds": 1,
        "audit": {
            "sample": ["offline:2"],
            "truncation_mismatches": [],
            "outcome_mismatches": [],
            "used_after_cutoff": 0,
        },
        "coverage": {
            "people": {"transfer_rows": 2, "captured_provider_teams": 1},
            "covered_teams": 1,
            "uncovered_teams": 2,
            "baseline_strength_share": 0.4,
            "threshold_coverage": {"0.35": {"changed": 1, "teams": 2}},
            "discounted_training_matches_by_fold": [3, 3, 5],
        },
    }
    report = render(summary, selection, manifest)
    assert "场次不够，只报点值" in report and report.count("补采延迟到第八天的损失差") == 3
    assert not any(label in report for label in ("过关", "没过关"))
    rows[0]["predictions"]["selected"]["t170_inputs"] = {"home": {"odds": []}}
    with pytest.raises(ValueError, match="市场字段"):
        summarize(rows, refs)


def test_transfer_audit_rejects_available_at_cutoff_even_if_actual_capture_is_optional():
    cutoff = utc("2026-11-03T00:00Z")
    inputs = {
        "home": {"transfer_in": [{"available_utc": cutoff.isoformat()}], "transfer_out": []},
        "away": {"transfer_in": [], "transfer_out": [{"available_utc": "2026-11-02T00:00Z"}]},
    }
    assert _transfer_future_use([{"t170_inputs": inputs}], [{"kickoff_utc": cutoff}], cutoff) == 1


def test_people_core_requires_exact_frozen_identity_tables(tmp_path):
    frozen, core = tmp_path / "technical.db", tmp_path / "people.db"
    engine = get_engine(frozen)
    init_db(engine)
    with session_scope(engine) as session:
        session.add(Team(name="Frozen owner", aliases=["apif:英超:team:47"]))
    engine.dispose()
    shutil.copyfile(frozen, core)
    _verify_people_core(frozen, core)
    engine = get_engine(core)
    with session_scope(engine) as session:
        session.get(Team, 1).aliases = ["apif:英超:team:48"]
    engine.dispose()
    with pytest.raises(ValueError, match="归属核心库与冻结技术库不符：teams"):
        _verify_people_core(frozen, core)


@pytest.mark.parametrize("tamper", ["injury_capture", "stats_audit", "extra_audit"])
def test_frozen_source_rejects_modified_capture_or_audit(tmp_path, monkeypatch, tamper):
    from zucai.predict.goal_pricing import t170_replay as replay

    root, archive = tmp_path / "source", tmp_path / "archive"
    (root / CAPTURE_FOLDER).mkdir(parents=True)
    (root / "state/audit").mkdir()
    archive.mkdir()
    db, base, reconstruction = root / "data.db", tmp_path / "base.json", tmp_path / "rebuild.json"
    db.write_bytes(b"fixture static database")
    base.write_text("{}")
    raw = b"original capture fixture"
    key = f"{CAPTURE_FOLDER}/{sha256(raw).hexdigest()}.json.gz"
    (root / key).write_bytes(raw)
    (root / INJURIES_AUDIT).write_text("fixture audit\n")
    (root / AUDIT_FILE).write_text("fixture stats audit\n")
    technical = {"injury_receipts": [{"relative_path": key, "sha256": _digest(root / key)}]}
    (root / ROWS_MANIFEST).write_text(json.dumps(technical))
    feed = {
        "files": {
            ROWS_MANIFEST: _digest(root / ROWS_MANIFEST),
            INJURIES_AUDIT: _digest(root / INJURIES_AUDIT),
            AUDIT_FILE: _digest(root / AUDIT_FILE),
        },
        "technical_data": technical,
    }
    source = archive / "feed_manifest.json"
    source.write_text(json.dumps(feed))
    reconstruction.write_text(
        json.dumps(
            {
                "data_commit": "a" * 40,
                "manifest_sha256": _digest(source),
                "database": {"sha256": _digest(db)},
                "sidecars": {},
            }
        )
    )
    monkeypatch.setattr(
        replay,
        "read_technical_inputs",
        lambda _: SimpleNamespace(manifest_sha256=_digest(root / ROWS_MANIFEST)),
    )
    assert _source_snapshot(db, archive, base, reconstruction, "a" * 40)["restored_files_sha256"][
        key
    ] == _digest(root / key)
    if tamper == "extra_audit":
        extra = (root / AUDIT_FILE).with_suffix("") / "000001.csv"
        extra.parent.mkdir()
        extra.write_text("unrecorded shard")
        reason = "技术审计分片与冻结清单不符"
    else:
        (root / (key if tamper == "injury_capture" else AUDIT_FILE)).write_bytes(b"tampered")
        reason = "已恢复输入哈希不符"
    with pytest.raises(ValueError, match=reason):
        _source_snapshot(db, archive, base, reconstruction, "a" * 40)


@pytest.mark.parametrize(
    ("explicit_approval", "base_version"),
    [(False, "t164-pre"), (True, "t164-pre"), (True, "t164-v1")],
)
def test_t170_replay_uses_local_restores_and_actual_fold_pipeline(
    scheduled_archive,  # noqa: F811
    tmp_path,
    explicit_approval,
    base_version,
    monkeypatch,
):
    archive, _ = scheduled_archive
    seed = get_engine(tmp_path / "seed.db")
    with session_scope(seed) as session:
        team = session.scalars(select(Team).where(Team.name == "A")).one()
        team.aliases = ["apif:英超:team:47"]
        witness = Match(
            match_id="apif:1700001",
            source="apif",
            league="英超",
            home_team_id=team.id,
            away_team_id=session.scalars(select(Team.id).where(Team.name == "B")).one(),
            kickoff_utc="2026-11-01T18:00Z",
        )
        session.add(witness)
        rows = session.execute(select(Match, Result).join(Result).order_by(Match.kickoff_utc)).all()
        for index, (match, result) in enumerate(rows):
            if index < 75:
                day = utc("2025-04-01T12:00Z") + timedelta(days=index)
            else:
                group, offset = divmod(index - 75, 3)
                day = utc(("2025-08-04T12:00Z", "2026-07-06T12:00Z", "2026-12-07T12:00Z")[group])
                day += timedelta(days=offset)
            match.kickoff_utc = day.isoformat()
            result.available_utc = (day + timedelta(hours=3)).isoformat()
    seed.dispose()
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    _add_people(archive, tmp_path, release, "valid")
    approvals = archive / APPROVAL_SNAPSHOT
    approvals.write_text(json.dumps({"英超": {"47": dict(APPROVAL, canonical="A")}}))
    feed = archive / "feed_manifest.json"
    body = json.loads(feed.read_bytes())
    body["created_utc"] = "2026-12-12T00:00Z"
    body["files"][APPROVAL_SNAPSHOT] = _digest(approvals)
    external = None
    if explicit_approval:
        external = approvals.rename(tmp_path / "fixed-approvals.json")
        body["files"].pop(APPROVAL_SNAPSHOT)
    feed.write_text(json.dumps(body))
    raw_database = tmp_path / "raw/feeds.db"
    raw_database.parent.mkdir()
    restore_feeds(archive, raw_database)
    database = tmp_path / "technical/feeds.db"
    database.parent.mkdir()
    restore_technical_database(
        raw_database, database, archive / ROWS_MANIFEST, release=release, shard_cache=release.root
    )
    for audit in audit_files(archive / AUDIT_FILE):
        checked = database.parent / audit.relative_to(archive)
        checked.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(audit, checked)
    reconstruction = tmp_path / "reconstruction.json"
    data_commit = "a" * 40
    reconstruction.write_text(
        json.dumps(
            {
                "data_commit": data_commit,
                "manifest_sha256": _digest(feed),
                "database": {"sha256": _digest(database)},
                "sidecars": {ROWS_MANIFEST: {"sha256": _digest(database.parent / ROWS_MANIFEST)}},
            }
        )
    )
    base_parameters = Path(__file__).parents[1] / "data/model/goal_pricing_t164-pre.json"
    if base_version == "t164-v1":
        base_parameters = tmp_path / "goal_pricing_t164-v1.json"
        write_version_parameters(
            base_parameters,
            dict(_base().document, model_version=base_version, metric_profile=FULL_METRIC_PROFILE),
        )
    options = dict(
        data_commit=data_commit,
        base_version=base_version,
        base_parameters=base_parameters,
        source_pr="https://github.com/qw5563680/FOOTBALL/pull/1",
        reconstruction=reconstruction,
        shard_cache=release.root,
        as_of="2026-12-11T00:00Z",
    )
    if not explicit_approval:
        mismatched = tmp_path / "mismatched-approvals.json"
        mismatched.write_text("{}")
        rejected = tmp_path / "rejected"
        with pytest.raises(PeopleSnapshotError) as failure:
            run(database, archive, rejected, aliases=mismatched, **options)
        assert failure.value.reason_code == "turnover_data_invalid"
        assert not rejected.exists()
    out = tmp_path / "output"
    output = run(database, archive, out, aliases=external, **options)
    assert output["blocks"]["holdout"]["n"] == output["blocks"]["fresh"]["n"] == 3
    receipt = json.loads((out / "manifest.json").read_bytes())
    assert (
        receipt["audit"]["used_after_cutoff"] == receipt["audit"]["transfer_rows_after_cutoff"] == 0
    )
    assert len(receipt["audit"]["sample"]) == 6
    assert receipt["coverage"]["people"]["transfer_rows"] == 17
    assert receipt["coverage"]["covered_teams"] == 1
    assert receipt["approval_source"] == {
        "origin": "explicit_replay_snapshot" if explicit_approval else "feed_snapshot",
        "file": external.name if explicit_approval else APPROVAL_SNAPSHOT,
        "sha256": _digest(external if explicit_approval else approvals),
    }
    predictions = [
        json.loads(line) for line in (out / "predictions.jsonl").read_text().splitlines()
    ]
    assert any(
        entry["predictions"]["selected"]["t170_inputs"][side]["transfer_in"]
        for entry in predictions
        for side in ("home", "away")
    )
    selection = _digest(out / "selection.json")
    model = read_version_parameters("t170-v1", path=out / "goal_pricing_t170-v1.json")
    assert model.document["selection_sha256"] == receipt["selection_sha256"] == selection

    if not explicit_approval:
        from zucai.predict.goal_pricing import t170_replay

        # Rebuild the old single database with both kinds of rows to prove
        # the split reads the same evidence and produces identical predictions.
        combined = tmp_path / "combined/feeds.db"
        combined.parent.mkdir()
        shutil.copyfile(database, combined)
        injury_audit = database.parent / INJURIES_AUDIT
        if injury_audit.is_file():
            destination = combined.parent / INJURIES_AUDIT
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(injury_audit, destination)
        captures = database.parent / CAPTURE_FOLDER
        if captures.is_dir():
            shutil.copytree(captures, combined.parent / CAPTURE_FOLDER)
        restore_people_snapshot(combined, archive, release=release)
        runtime = t170_replay._runtime

        def single_database(_, *args, people_database):
            return runtime(combined, *args, people_database=combined)

        reference = tmp_path / "combined-output"
        with monkeypatch.context() as comparison_code:
            comparison_code.setattr(t170_replay, "_runtime", single_database)
            assert run(database, archive, reference, **options) == output
        comparable = (
            "selection.json",
            "goal_pricing_t170-v1.json",
            "predictions.jsonl",
            "references.jsonl",
            "folds.jsonl",
        )
        for filename in comparable:
            assert (reference / filename).read_bytes() == (out / filename).read_bytes()

        sealed = tmp_path / "frozen"
        sealed.mkdir()
        for filename in ("selection.json", "selection.sha256", "goal_pricing_t170-v1.json"):
            shutil.copyfile(out / filename, sealed / filename)
        selection_input = {
            key: receipt[key]
            for key in (
                *t170_replay._source_snapshot(
                    database, archive, base_parameters, reconstruction, data_commit
                ),
                "people_manifest_sha256",
                "frozen_files_sha256",
                "as_of_utc",
                "identity",
                "approval_source",
            )
        }
        replay_path = "src/zucai/predict/goal_pricing/t170_replay.py"
        prior_code = subprocess.check_output(
            ["git", "-C", str(Path(__file__).parents[1]), "show", f"HEAD:{replay_path}"]
        )
        selection_input["code_files_sha256"][replay_path] = sha256(prior_code).hexdigest()
        (sealed / "input.json").write_bytes(t170_replay._json(selection_input))

        def forbid_scoring(*args, **kwargs):
            pytest.fail("A sealed selection must not refit candidates")

        monkeypatch.setattr(t170_replay.Replay, "score_candidates", forbid_scoring)
        resumed = tmp_path / "resume-evaluation"
        version_digest = _digest(out / "goal_pricing_t170-v1.json")
        assert (
            run(
                database,
                archive,
                resumed,
                **options,
                checkpoint=tmp_path / "fresh-checkpoint",
                frozen_selection=sealed,
                frozen_selection_sha256=selection,
                frozen_version_sha256=version_digest,
            )
            == output
        )
        for filename in comparable:
            assert (resumed / filename).read_bytes() == (out / filename).read_bytes()
        assert (
            json.loads((resumed / "manifest.json").read_bytes())["selection_predecessor"][
                "files_sha256"
            ]["selection.json"]
            == selection
        )

        with pytest.raises(ValueError, match="选参封存 SHA256 不符"):
            run(
                database,
                archive,
                tmp_path / "unsealed",
                **options,
                frozen_selection=sealed,
                frozen_selection_sha256="0" * 64,
                frozen_version_sha256=version_digest,
            )
        with pytest.raises(ValueError, match="封存版本文件 SHA256 不符"):
            run(
                database,
                archive,
                tmp_path / "changed-version",
                **options,
                frozen_selection=sealed,
                frozen_selection_sha256=selection,
                frozen_version_sha256="0" * 64,
            )
    expected_profile = FULL_METRIC_PROFILE if base_version == "t164-v1" else LEGACY_METRIC_PROFILE
    assert model.metric_profile == expected_profile
    assert ("metric_profile" in model.document) is (base_version == "t164-v1")
