"""Freeze T170 transfer selection, then rescore the original T164 configuration offline."""

import argparse
import gc
import hashlib
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing, nullcontext
from dataclasses import replace
from datetime import timedelta
from importlib.metadata import version as package_version
from itertools import zip_longest
from math import fsum, log
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import numpy as np
from sqlalchemy.orm import Session
from threadpoolctl import threadpool_limits

from zucai.cloud_feeds import restore_feeds
from zucai.league_registry import REGISTRY_PATH
from zucai.national_team_scope import SCOPE_PATH
from zucai.predict.base import utc
from zucai.predict.goal_pricing.absence_replay import BASELINE, BASELINE_FILE
from zucai.predict.goal_pricing.evaluation import Comparisons
from zucai.predict.goal_pricing.history import future_rows_used, load_corpus
from zucai.predict.goal_pricing.known_schedule import (
    MotivationSchedule,
    conditional_schedule_audit,
    read_schedule_rounds,
)
from zucai.predict.goal_pricing.league_standings import ZONES_PATH, read_league_zones
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, fit_pair
from zucai.predict.goal_pricing.replay import AUDIT_SIZE, _digest, _folds, _json, _read_session
from zucai.predict.goal_pricing.same_level_form import WINDOWS, competition_kind
from zucai.predict.goal_pricing.selection import TOLERANCE
from zucai.predict.goal_pricing.t157_model import _current_baseline
from zucai.predict.goal_pricing.t157_replay import _changed_truth
from zucai.predict.goal_pricing.t164_context import prepare_fold
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_replay import (
    ACTUAL_FIELDS,
    Checkpoint,
    _actual_roster_future_use,
    _init_worker,
    _known_picks,
    _save,
    _score,
)
from zucai.predict.goal_pricing.t164_replay import (
    Replay as SharedReplay,
)
from zucai.predict.goal_pricing.t164_report import verify_team_output
from zucai.predict.goal_pricing.t164_selection import (
    FRESH_START,
    HOLDOUT_START,
    SELECTION_START,
    assert_window,
)
from zucai.predict.goal_pricing.t170_report import render, summarize
from zucai.predict.goal_pricing.t170_selection import MODES, tune_turnover
from zucai.predict.goal_pricing.t170_snapshot import APPROVAL_SNAPSHOT, restore_people_snapshot
from zucai.predict.goal_pricing.technical import _LocalRelease, read_technical_inputs
from zucai.predict.goal_pricing.version_parameters import (
    read_version_parameters,
    validate_version_parameters,
    write_version_parameters,
)
from zucai.stats_archive import ROWS_MANIFEST
from zucai.stats_audit import AUDIT_FILE, audit_files, is_audit_file

LOG = logging.getLogger(__name__)
AUDIT_SEED = 170
MAX_FEATURE_CACHE_ENTRIES = 150_000
SOURCE_ROOT = Path(__file__).resolve().parents[4]
INJURIES_AUDIT = "state/audit/injuries_ingest_audit.csv"
CAPTURE_FOLDER = "state/injuries_captures"


def freeze_then_replay(replay, directory, end, *, publish_version=None, sealed=None):
    """Persist all choices and their digest before requesting evaluation matches."""
    start, selection_end, end = map(utc, (SELECTION_START, HOLDOUT_START, end))
    if end <= selection_end:
        raise ValueError("T170 回放截止须晚于留出窗口开始")
    selection_file = directory / "selection.json"
    if sealed is None:
        selection_rows = replay.fixtures(start, selection_end)
        assert_window(selection_rows, start, selection_end)
        if not selection_rows:
            raise ValueError("T170 选参没有可用赛果")
        folds = _folds(selection_rows)
        selected, loss, rounds = tune_turnover(
            replay.base.trial, lambda choices: replay.score_candidates(folds, choices)
        )
        mode_losses = [trial["log_loss"] for trial in rounds[1]["trials"]]
        receipt = {
            "t164_version": replay.base.version,
            "t164_parameters_sha256": replay.base.sha256,
            "t164_trial": replay.base.trial,
            "t164_parameters": replay.base.document["parameters"],
            "coverage": replay.selection_coverage(folds, selected),
            "matches": len(selection_rows),
            "folds": len(folds),
            "selection_start_utc": start.isoformat(),
            "selection_end_utc": selection_end.isoformat(),
            "scoring": "31-bin-90-minute-log-loss",
            "tolerance": TOLERANCE,
            "rounds": rounds,
            "selected": selected.receipt(),
            "selected_log_loss": loss,
            "indistinguishable": max(mode_losses) - min(mode_losses) < TOLERANCE,
        }
        verify_team_output(receipt)
        _save(selection_file, receipt)
        digest = _digest(selection_file)
        with (directory / "selection.sha256").open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(f"{digest}  selection.json\n")
            stream.flush()
            os.fsync(stream.fileno())
        if publish_version is not None:
            publish_version(receipt, selected, digest)
    else:
        receipt, digest, selected, files = sealed
        for name, raw in files.items():
            with (directory / name).open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
    LOG.info("T170 选参已封存 %s，方式 %s，开始留出和全新窗口", digest, selected.mode)
    evaluation = replay.fixtures(selection_end, end)
    assert_window(evaluation, selection_end, end)
    if not evaluation:
        raise ValueError("T170 留出没有可用赛果")
    comparison = replay.compare(_folds(evaluation), selected, directory)
    if _digest(selection_file) != digest:
        raise ValueError("T170 封存的选定配置发生变化")
    if sealed is not None and any(
        _digest(directory / name) != hashlib.sha256(raw).hexdigest() for name, raw in files.items()
    ):
        raise ValueError("T170 封存选参或版本文件的字节发生变化")
    return receipt, digest, comparison


def _team_group(fixture, record, capture_scope, placeholder_ids, cutoff):
    sides = record["t170_inputs"]
    national = competition_kind(fixture["league"]) == "national"
    reasons, recent = [], False
    for side in ("home", "away"):
        values = sides[side]
        if not values["covered"]:
            team = fixture[f"{side}_id"]
            reason = "not_collected"
            if national:
                reason = "no_transfers"
            elif team in placeholder_ids:
                reason = "unapproved"
            elif team not in capture_scope:
                reason = "out_of_scope"
            reasons.append(reason)
        if values["change_day"]:
            day = utc(values["change_day"])
            recent |= utc(cutoff).normalize() - timedelta(days=119) <= day <= utc(cutoff)
    return {"recent_turnover": recent, "uncovered_reasons": reasons}


def _baseline_strength_share(model, target, prediction):
    # Absolute log-rate contributions can be compared even when terms cancel.
    _, _, strength, _ = _current_baseline(model, target)
    form, fit = prediction["t164_inputs"]["form"], prediction["t164_fit"]
    shortage = (
        1
        - min(form[side]["windows"][WINDOWS[-1]]["count"] for side in ("home", "away"))
        / WINDOWS[-1]
    )
    scale = (
        1
        if not fit or "fallback" in fit
        else (
            fit["baseline_offset_coefficient"]
            + fit["reference_full_coefficient"]
            + shortage * fit["reference_shortage_coefficient"]
        )
    )
    effects = []
    for value, side in zip(strength * scale, ("home", "away"), strict=True):
        residual = log(max(1e-15, prediction[f"expected_{side}_goals"])) - value
        total = abs(value) + abs(residual)
        effects.append(float(abs(value) / total) if total else 0.0)
    return sum(effects) / 2


def _transfer_future_use(predictions, targets, cutoff):
    count = 0
    for prediction, target in zip(predictions, targets, strict=True):
        at = min(utc(cutoff), utc(target["kickoff_utc"]))
        inputs = prediction["t170_inputs"]
        for side in ("home", "away"):
            for direction in ("transfer_in", "transfer_out"):
                count += sum(utc(row["available_utc"]) >= at for row in inputs[side][direction])
    return count


class Replay(SharedReplay):
    """Keep all transfer features in the daily fold implementation and pricing path."""

    def __init__(
        self, corpus, database, schedule, zones, base, transfers, capture_scope, placeholder_ids
    ):
        super().__init__(
            corpus, database, schedule, zones, t157_trial=None, metric_profile=base.metric_profile
        )
        self.base, self.base_trial = base, Trial(**base.trial)
        self.parameters = base.parameters
        self.transfers, self.delayed = transfers, transfers.delayed()
        self.capture_scope, self.placeholder_ids = capture_scope, placeholder_ids
        # Before forking workers so all folds see the same immutable player rows.
        self._player_history()

    def _context(
        self, cutoff, choice=None, *, corpus=None, schedule=None, players=None, transfers=None
    ):
        normal = corpus is None
        if normal and sum(map(len, self.feature_cache.values())) >= MAX_FEATURE_CACHE_ENTRIES:
            self.feature_cache.clear()
        kwargs = (
            {}
            if choice is None
            else dict(
                turnover_history=self.transfers if transfers is None else transfers,
                turnover=choice.receipt(),
                trial=self.base_trial,
            )
        )
        return prepare_fold(
            self.corpus if normal else corpus,
            cutoff,
            parameters=self.parameters,
            schedule=self.schedule if schedule is None else schedule,
            zones=self.zones,
            players=self._player_history() if players is None else players,
            feature_cache=self.feature_cache if normal else None,
            component_cache=self.component_cache if normal else {},
            metric_profile=self.metric_profile,
            **kwargs,
        )

    def _score_week(self, week, choices):
        cutoff, batch = week
        outcomes = _known_picks(batch)
        output = []
        for choice in choices:
            context = self._context(cutoff, choice)
            probabilities = context.fold.score_probabilities(
                self.base_trial, context.targets(batch)
            )
            output.append(_score(probabilities, outcomes))
        return output

    def score_candidates(self, folds, choices):
        by_choice = [[] for _ in choices]
        for index, scores in enumerate(self._weeks("_score_week", folds, choices), 1):
            for results, loss in zip(by_choice, scores, strict=True):
                results.append(loss)
            if index % 5 == 0 or index == len(folds):
                LOG.info("T170 选参 %d/%d 个周折", index, len(folds))
        matches = sum(len(batch) for _, batch in folds)
        return [fsum(values) / matches for values in by_choice]

    def _selection_week(self, week, choice):
        cutoff, batch = week
        context = self._context(cutoff, choice)
        transfers, players = 0, 0
        for row in context.targets(batch):
            data = context.turnover.features(row, cutoff, threshold=choice.threshold)
            transfers += any(
                data[side][direction]
                for side in ("home", "away")
                for direction in ("transfer_in", "transfer_out")
            )
            players += context.turnover.has_player_history(row, cutoff)
        return {"matches_with_transfers": transfers, "matches_with_player_data": players}

    def selection_coverage(self, folds, choice):
        total = Counter()
        for receipt in self._weeks("_selection_week", folds, choice):
            total.update(receipt)
        return {key: total[key] for key in ("matches_with_transfers", "matches_with_player_data")}

    def _version_coefficients(self, choice):
        prepared = self._context(HOLDOUT_START, choice)
        return {
            scope: receipt.get("turnover", {})
            for scope, receipt in prepared.coefficients(self.base_trial)["candidate"].items()
        }

    def _audit(self, cutoff, batch, choice, selected, checked):
        sample = [batch[index] for index in checked]
        visibility = (
            {"inclusive_absences": True} if self.metric_profile == FULL_METRIC_PROFILE else {}
        )
        truncated = self._context(
            cutoff,
            choice,
            corpus=self.corpus.truncated(cutoff, **visibility),
            schedule=self.schedule.truncated(cutoff),
            players=self._player_history().truncated(cutoff, **visibility),
            transfers=self.transfers.truncated(cutoff),
        )
        cropped = truncated.fold.predict(self.base_trial, truncated.targets(sample))
        del truncated
        # Bound-method caches keep a prepared fold alive until cyclic collection.
        gc.collect()
        changed = self._context(cutoff, choice, corpus=_changed_truth(self.corpus, cutoff))
        rewritten = [dict(row, **dict.fromkeys(ACTUAL_FIELDS, 7)) for row in sample]
        actual = changed.fold.predict(self.base_trial, changed.targets(rewritten))
        del changed
        gc.collect()
        return {
            "sample": [row["match_id"] for row in sample],
            "truncation_mismatches": [
                batch[index]["match_id"]
                for index, saved in zip(checked, cropped, strict=True)
                if _json(saved) != _json(selected[index])
            ],
            "outcome_mismatches": [
                batch[index]["match_id"]
                for index, saved in zip(checked, actual, strict=True)
                if _json(saved["t170_inputs"]) != _json(selected[index]["t170_inputs"])
                or _json(saved["t164_inputs"]) != _json(selected[index]["t164_inputs"])
            ],
        }

    def _evaluation_week(self, week, choice):
        cutoff, batch, checked = week
        old_rows, old_targets, old_prepared = self._old_fold(cutoff, batch)
        del old_rows
        old_without_absences, old = fit_pair(old_prepared, cutoff, BASELINE)
        old_predictions = [old.predict(row) for row in old_targets]
        del old_without_absences, old, old_prepared, old_targets

        baseline = self._context(cutoff)
        base_targets = baseline.targets(batch)
        base_predictions = baseline.fold.predict(self.base_trial, base_targets)
        strength_share = fsum(
            _baseline_strength_share(baseline.fold.baseline, target, prediction)
            for target, prediction in zip(base_targets, base_predictions, strict=True)
        )
        del baseline, base_targets
        gc.collect()

        primary = self._context(cutoff, choice)
        targets = primary.targets(batch)
        selected = primary.fold.predict(self.base_trial, targets)
        diagnostics = dict(primary.turnover_diagnostics)
        used_after_cutoff = future_rows_used(primary.history, cutoff)
        del primary
        gc.collect()

        predictions = {
            "t164": base_predictions,
            "selected": selected,
            "t148-v1": old_predictions,
        }
        for mode in MODES[1:]:
            if mode == choice.mode:
                predictions[mode] = selected
            else:
                context = self._context(cutoff, replace(choice, mode=mode))
                probabilities = context.fold.probabilities(self.base_trial, context.targets(batch))
                predictions[mode] = [{"probabilities": row} for row in probabilities]
                del context
                gc.collect()
        delayed = self._context(cutoff, choice, transfers=self.delayed)
        predictions["delayed"] = [
            {"probabilities": row}
            for row in delayed.fold.probabilities(self.base_trial, delayed.targets(batch))
        ]
        del delayed
        gc.collect()
        audit = (
            self._audit(cutoff, batch, choice, selected, checked)
            if checked
            else dict(sample=[], truncation_mismatches=[], outcome_mismatches=[])
        )
        evidence = []
        for index, fixture in enumerate(batch):
            info = {name: rows[index] for name, rows in predictions.items()}
            group = _team_group(
                fixture, info["selected"], self.capture_scope, self.placeholder_ids, cutoff
            )
            evidence.append(
                dict(
                    match_id=fixture["match_id"],
                    league=fixture["league"],
                    kickoff_utc=utc(fixture["kickoff_utc"]).isoformat(),
                    cutoff_utc=cutoff.isoformat(),
                    actual={field: fixture.get(field) for field in ACTUAL_FIELDS},
                    group=group,
                    predictions=info,
                    bet_allowed=False,
                    status="实验未验证",
                )
            )
        diagnostics.update(
            cutoff_utc=cutoff.isoformat(), matches=len(evidence), strength_share=strength_share
        )
        audit["transfer_rows_after_cutoff"] = _transfer_future_use(selected, targets, cutoff)
        audit["used_after_cutoff"] = (
            used_after_cutoff
            + self._target_future_use(targets, cutoff)
            + audit["transfer_rows_after_cutoff"]
        )
        if self.metric_profile == FULL_METRIC_PROFILE:
            audit["used_after_cutoff"] += _actual_roster_future_use(
                (selected,), targets, cutoff, full=True
            )
        return evidence, diagnostics, audit

    def compare(self, folds, selected, directory):
        all_targets = [row for _, batch in folds for row in batch]
        picked = set(
            np.random.default_rng(AUDIT_SEED)
            .choice(len(all_targets), size=min(AUDIT_SIZE, len(all_targets)), replace=False)
            .tolist()
        )
        jobs, offset = [], 0
        for cutoff, batch in folds:
            jobs.append((cutoff, batch, [i for i in range(len(batch)) if offset + i in picked]))
            offset += len(batch)
        audit = dict(
            sample=[],
            truncation_mismatches=[],
            outcome_mismatches=[],
            used_after_cutoff=0,
            transfer_rows_after_cutoff=0,
        )
        threshold = {key: dict(changed=0, teams=0) for key in ("0.35", "0.25", "0.15")}
        strength, discounted, covered, all_teams = [], [], set(), set()
        covered_ids = set(self.transfers.coverage["covered_team_ids"])
        engine = _read_session(self.database)
        try:
            with (
                Session(engine) as session,
                (directory / "predictions.jsonl").open("xb") as model,
                (directory / "references.jsonl").open("xb") as references,
                (directory / "folds.jsonl").open("xb") as statistics,
            ):
                comparator = Comparisons(session)
                quotes = comparator.markets(all_targets)
                for (cutoff, batch, _), (rows, diagnostics, verified) in zip(
                    jobs, self._weeks("_evaluation_week", jobs, selected), strict=True
                ):
                    ids = [row["match_id"] for row in batch]
                    if ids != [row["match_id"] for row in rows]:
                        raise ValueError("T170 评估未按同场编号顺序返回")
                    teams = {row[f"{side}_id"] for row in batch for side in ("home", "away")}
                    all_teams.update(teams)
                    covered.update(teams & covered_ids)
                    blind = comparator.blind(cutoff)
                    for row in rows:
                        verify_team_output(row)
                        model.write(_json(row))
                        key = row["match_id"]
                        references.write(
                            _json(
                                dict(
                                    match_id=key,
                                    comparisons=dict(blind=blind, market=quotes.get(key)),
                                )
                            )
                        )
                    statistics.write(_json(diagnostics))
                    for key, count in threshold.items():
                        count["changed"] += diagnostics["changed_teams"][key]
                        count["teams"] += diagnostics["teams"]
                    strength.append(diagnostics["strength_share"])
                    discounted.append(diagnostics["discounted_training_matches"])
                    for key in ("sample", "truncation_mismatches", "outcome_mismatches"):
                        audit[key].extend(verified[key])
                    audit["used_after_cutoff"] += verified["used_after_cutoff"]
                    audit["transfer_rows_after_cutoff"] += verified["transfer_rows_after_cutoff"]
        finally:
            engine.dispose()
        audit["conditional_schedule_safe"] = conditional_schedule_audit()
        if (
            audit["truncation_mismatches"]
            or audit["outcome_mismatches"]
            or audit["used_after_cutoff"]
            or not audit["conditional_schedule_safe"]
        ):
            LOG.error("T170 截点可知时间核对不符 %s", audit)
            raise ValueError("T170 截点可知时间核对失败")
        return dict(
            audit=audit,
            coverage=dict(
                people=self.transfers.coverage,
                covered_teams=len(covered),
                uncovered_teams=len(all_teams - covered),
                threshold_coverage=threshold,
                discounted_training_matches_by_fold=discounted,
                baseline_strength_share=fsum(strength) / len(all_targets),
            ),
        )


def _source_snapshot(database, archive, base_path, reconstruction, data_commit):
    receipt = json.loads(reconstruction.read_bytes())
    manifest = _digest(archive / "feed_manifest.json")
    database_hash = _digest(database)
    if (
        receipt["data_commit"] != data_commit
        or receipt["manifest_sha256"] != manifest
        or receipt["database"]["sha256"] != database_hash
    ):
        raise ValueError("T170 数据提交、数据库或采集清单与恢复回执不符")
    technical = read_technical_inputs(database)
    feed = json.loads((archive / "feed_manifest.json").read_bytes())
    recorded = feed["files"]
    if technical.manifest_sha256 != recorded.get(ROWS_MANIFEST):
        raise ValueError("T170 技术行清单未绑定到固定数据提交")
    if json.loads((database.parent / ROWS_MANIFEST).read_bytes()) != feed["technical_data"]:
        raise ValueError("T170 已还原技术行清单与采集清单不符")
    pinned = {key: item["sha256"] for key, item in receipt["sidecars"].items()}
    audits = {key: want for key, want in recorded.items() if is_audit_file(key)}
    actual_audits = {
        item.relative_to(database.parent).as_posix()
        for item in audit_files(database.parent / AUDIT_FILE)
    }
    if actual_audits != audits.keys() or any(
        pinned.get(key, want) != want for key, want in audits.items()
    ):
        raise ValueError("T170 技术审计分片与冻结清单不符")
    pinned.update(audits)
    if INJURIES_AUDIT in recorded:
        if pinned.get(INJURIES_AUDIT, recorded[INJURIES_AUDIT]) != recorded[INJURIES_AUDIT]:
            raise ValueError("T170 伤停审计与恢复回执不符")
        pinned[INJURIES_AUDIT] = recorded[INJURIES_AUDIT]
    elif (database.parent / INJURIES_AUDIT).exists():
        raise ValueError("T170 存在未登记的伤停审计")
    captures = {
        item["relative_path"]: item["sha256"]
        for item in feed["technical_data"].get("injury_receipts", ())
    }
    actual_captures = {
        item.relative_to(database.parent).as_posix()
        for item in (database.parent / CAPTURE_FOLDER).glob("*.json.gz")
    }
    if actual_captures != captures.keys():
        raise ValueError("T170 已还原伤停回执与采集清单不符")
    for key, want in captures.items():
        if key in pinned and pinned[key] != want:
            raise ValueError(f"T170 伤停回执与恢复清单不符：{key}")
        pinned[key] = want
    for key, want in pinned.items():
        path = database.parent / key
        if (
            path.is_symlink()
            or not path.resolve().is_relative_to(database.parent)
            or _digest(path) != want
        ):
            raise ValueError(f"T170 已恢复输入哈希不符：{key}")
    return {
        "data_commit": data_commit,
        "data_manifest_sha256": manifest,
        "database_sha256": database_hash,
        "technical_manifest_sha256": technical.manifest_sha256,
        "restored_files_sha256": pinned,
        "t164_parameters_sha256": _digest(base_path),
        "reconstruction_sha256": _digest(reconstruction),
        "code_commit": subprocess.check_output(
            ["git", "-C", SOURCE_ROOT, "rev-parse", "HEAD"], text=True
        ).strip(),
        "code_files_sha256": {
            path.relative_to(SOURCE_ROOT).as_posix(): _digest(path)
            for path in sorted((SOURCE_ROOT / "src/zucai").rglob("*.py"))
        },
        "code_data_sha256": {
            path.relative_to(SOURCE_ROOT).as_posix(): _digest(path)
            for path in (BASELINE_FILE, ZONES_PATH, REGISTRY_PATH, SCOPE_PATH)
        },
        "python_version": sys.version,
        "packages": {
            name: package_version(name) for name in ("numpy", "scipy", "pandas", "SQLAlchemy")
        },
    }


def _verify_people_core(database, core):
    """Compare the exact ownership inputs before using the smaller archive restore."""
    with (
        closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as frozen,
        closing(sqlite3.connect(core.as_uri() + "?mode=ro&immutable=1", uri=True)) as private,
    ):
        for table, key in (
            ("teams", "id"),
            ("matches", "match_id"),
            ("apif_fixture_index", "provider_fixture_id"),
        ):
            query = f"SELECT * FROM {table} ORDER BY {key}"
            left, right = frozen.execute(query), private.execute(query)
            if left.description != right.description or any(
                original != copy for original, copy in zip_longest(left, right)
            ):
                raise ValueError(f"T170 人员归属核心库与冻结技术库不符：{table}")


def _runtime(database, end, base, snapshot, aliases, captured_at, *, people_database):
    from zucai.predict.goal_pricing.t170_transfers import TransferHistory, transfer_capture_scope

    transfers = TransferHistory.read(
        people_database, end, manifest_sha256=snapshot.manifest_sha256, aliases_path=aliases
    )
    corpus = load_corpus(database, with_absences=True)
    zones = read_league_zones()
    engine = _read_session(database)
    try:
        with Session(engine) as session:
            schedule = MotivationSchedule(
                corpus._fixtures,
                zones,
                read_schedule_rounds(session),
                full_profile=base.metric_profile == FULL_METRIC_PROFILE,
            )
    finally:
        engine.dispose()
    people_engine = _read_session(people_database)
    try:
        with Session(people_engine) as session:
            allowed = transfer_capture_scope(session, captured_at, json.loads(aliases.read_bytes()))
    finally:
        people_engine.dispose()
    placeholders = {
        row[f"{side}_id"]
        for row in corpus._fixtures.values()
        for side in ("home", "away")
        if row[side].startswith(("apif:", "fd:", "fdorg:"))
    }
    return Replay(corpus, database, schedule, zones, base, transfers, allowed, placeholders)


def _version_document(base, selected, receipt, digest, data_commit, source_pr, weights):
    chosen = selected.receipt()
    players = chosen.pop("player_parameters")
    turnover = {**chosen, "coefficients": weights, "selection_losses": receipt["rounds"]}
    if base.trial["personnel_mode"] == "count" and selected.mode != "none":
        turnover["player_parameters"] = (
            players
            if "b" in selected.mode
            else {"player_half_life_days": players["player_half_life_days"]}
        )
    return dict(
        base.document,
        model_version="t170-v1",
        data_commit=data_commit,
        source_pr=source_pr,
        selection_sha256=digest,
        turnover=turnover,
    )


def _write_version(path, replay, selected, receipt, digest, data_commit, source_pr):
    weights = replay._version_coefficients(selected) if "b" in selected.mode else {}
    return write_version_parameters(
        path,
        _version_document(replay.base, selected, receipt, digest, data_commit, source_pr, weights),
    )


def _frozen_selection(directory, expected_sha, expected_version_sha, source, base, source_pr):
    """Accept an earlier seal only for an identical input and scoped replay change."""
    directory = Path(directory).resolve(strict=True)
    inputs = {}
    for name in ("input.json", "selection.json", "selection.sha256", "goal_pricing_t170-v1.json"):
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"T170 封存选参缺少固定文件：{name}")
        inputs[name] = path.read_bytes()

    previous_raw = inputs.pop("input.json")
    previous = json.loads(previous_raw)
    if previous_raw != _json(previous):
        raise ValueError("T170 旧回放出处清单不是规范冻结记录")
    old_code, new_code = previous["code_commit"], source["code_commit"]
    old_hashes, new_hashes = previous["code_files_sha256"], source["code_files_sha256"]
    replay_path = Path(__file__).resolve().relative_to(SOURCE_ROOT).as_posix()
    unchanged = set(new_hashes) - {replay_path}
    code_keys = {"code_commit", "code_files_sha256"}
    if (
        not re.fullmatch(r"[0-9a-f]{40}", old_code)
        or old_hashes.keys() != new_hashes.keys()
        or any(old_hashes[path] != new_hashes[path] for path in unchanged)
        or {key: item for key, item in previous.items() if key not in code_keys}
        != {key: item for key, item in source.items() if key not in code_keys}
    ):
        raise ValueError("T170 封存选参的输入、归属、基线或代码不符")
    git = ["git", "-C", SOURCE_ROOT]
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1"}
    if subprocess.run(
        [*git, "merge-base", "--is-ancestor", old_code, new_code], env=env
    ).returncode:
        raise ValueError("T170 封存选参不是来自当前代码祖先")
    try:
        old_source = subprocess.check_output([*git, "show", f"{old_code}:{replay_path}"], env=env)
    except subprocess.CalledProcessError as exc:
        raise ValueError("T170 封存选参的旧程序原件不可读") from exc
    if hashlib.sha256(old_source).hexdigest() != old_hashes[replay_path]:
        raise ValueError("T170 封存选参的旧程序指纹不符")

    raw = inputs["selection.json"]
    digest = hashlib.sha256(raw).hexdigest()
    if (
        digest != expected_sha
        or inputs["selection.sha256"] != f"{digest}  selection.json\n".encode()
    ):
        raise ValueError("T170 选参封存 SHA256 不符")
    receipt = json.loads(raw)
    verify_team_output(receipt)
    if raw != _json(receipt) or any(
        receipt[key] != want
        for key, want in {
            "t164_version": base.version,
            "t164_parameters_sha256": base.sha256,
            "t164_trial": base.trial,
            "t164_parameters": base.document["parameters"],
            "selection_start_utc": utc(SELECTION_START).isoformat(),
            "selection_end_utc": utc(HOLDOUT_START).isoformat(),
            "scoring": "31-bin-90-minute-log-loss",
            "tolerance": TOLERANCE,
        }.items()
    ):
        raise ValueError("T170 选参封存的参数、窗口或评分口径不符")

    values = {
        _json(trial["config"]): trial["log_loss"]
        for step in receipt["rounds"]
        for trial in step["trials"]
    }
    selected, loss, rounds = tune_turnover(
        base.trial,
        lambda candidates: [values[_json(candidate.receipt())] for candidate in candidates],
    )
    if (
        receipt["selected"] != selected.receipt()
        or receipt["selected_log_loss"] != loss
        or receipt["rounds"] != rounds
    ):
        raise ValueError("T170 封存的选择与候选损失不一致")
    version_raw = inputs["goal_pricing_t170-v1.json"]
    if hashlib.sha256(version_raw).hexdigest() != expected_version_sha:
        raise ValueError("T170 封存版本文件 SHA256 不符")
    document = validate_version_parameters(json.loads(version_raw), "t170-v1")
    intended = _version_document(
        base,
        selected,
        receipt,
        digest,
        source["data_commit"],
        source_pr,
        document["turnover"]["coefficients"],
    )
    if (
        document != intended
        or version_raw
        != (
            json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
            + "\n"
        ).encode()
    ):
        raise ValueError("T170 封存版本文件与选定配置或出处不符")
    predecessor = {
        "code_commit": old_code,
        "replay_code_sha256": old_hashes[replay_path],
        "checkpoint_input_sha256": hashlib.sha256(previous_raw).hexdigest(),
        "files_sha256": {name: hashlib.sha256(raw).hexdigest() for name, raw in inputs.items()},
    }
    return (receipt, digest, selected, inputs), predecessor


def _read_comparison(path):
    rows = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["match_id"] in rows:
                raise ValueError("T170 对照文件有重复比赛")
            rows[row["match_id"]] = row["comparisons"]
    return rows


def run(
    database,
    archive,
    out,
    *,
    data_commit,
    base_version,
    base_parameters,
    source_pr,
    reconstruction,
    shard_cache,
    aliases=None,
    as_of=None,
    checkpoint=None,
    workers=1,
    frozen_selection=None,
    frozen_selection_sha256=None,
    frozen_version_sha256=None,
):
    """Rescore a complete verified local personnel snapshot, without changing any input."""
    began = monotonic()
    database, archive, base_parameters, reconstruction, shard_cache = (
        Path(path).resolve(strict=True)
        for path in (database, archive, base_parameters, reconstruction, shard_cache)
    )
    out = Path(out).resolve()
    aliases = Path(aliases).absolute() if aliases is not None else None
    if aliases is not None and aliases.is_symlink():
        raise ValueError("T170 归属批准表需要固定的本地文件")
    explicit_approval_sha = _digest(aliases) if aliases is not None else None
    if out.exists():
        raise FileExistsError("T170 禁止覆盖既有离线回放")
    if not re.fullmatch(r"[0-9a-f]{40}", data_commit) or base_version not in {
        "t164-pre",
        "t164-v1",
    }:
        raise ValueError("T170 需要固定的完整数据提交号和 t164-pre 或 t164-v1 对照")
    sealed_digests = (frozen_selection_sha256, frozen_version_sha256)
    if frozen_selection is None:
        if any(value is not None for value in sealed_digests):
            raise ValueError("T170 读取封存选参需要固定目录")
    elif not all(value and re.fullmatch(r"[a-f0-9]{64}", value) for value in sealed_digests):
        raise ValueError("T170 读取封存选参须提供选参和版本文件的完整 SHA256")
    if not shard_cache.is_dir() or workers <= 0:
        raise ValueError("T170 回放仅接受本地附件和正数并行数")
    source = _source_snapshot(database, archive, base_parameters, reconstruction, data_commit)
    feed = json.loads((archive / "feed_manifest.json").read_bytes())
    archive_cutoff = utc(feed["created_utc"])
    end = archive_cutoff if as_of is None else utc(as_of)
    if end > archive_cutoff:
        raise ValueError("T170 回放截止晚于归档")
    base = read_version_parameters(base_version, path=base_parameters)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="t170-replay-", dir=out.parent) as staging:
        staging = Path(staging)
        working = staging / "people/feeds.db"
        restore_feeds(archive, working)
        _verify_people_core(database, working)
        snapshot = restore_people_snapshot(
            working,
            archive,
            release=_LocalRelease(shard_cache),
            shard_cache=shard_cache,
            expected_feed_sha256=source["data_manifest_sha256"],
            replay_aliases=aliases,
        )
        approved = working.parent / APPROVAL_SNAPSHOT
        if _digest(approved) != snapshot.approval_sha256 or (
            explicit_approval_sha is not None and explicit_approval_sha != snapshot.approval_sha256
        ):
            raise ValueError("T170 归属批准表与固定版本不符")
        approval_source = {"sha256": snapshot.approval_sha256}
        if APPROVAL_SNAPSHOT in feed["files"]:
            approval_source.update(origin="feed_snapshot", file=APPROVAL_SNAPSHOT)
        else:
            approval_source.update(origin="explicit_replay_snapshot", file=aliases.name)
        stage = staging / "out"
        stage.mkdir()
        replay = _runtime(
            database, end, base, snapshot, approved, archive_cutoff, people_database=working
        )
        frozen = dict(
            source,
            people_manifest_sha256=snapshot.manifest_sha256,
            frozen_files_sha256=snapshot.files,
            as_of_utc=end.isoformat(),
            identity=replay.transfers.provenance["identity"],
            approval_source=approval_source,
        )
        if frozen["identity"]["sha256"] != snapshot.approval_sha256:
            raise ValueError("T170 回放实际采用的归属批准表不符")
        sealed = None
        if frozen_selection is not None:
            sealed, predecessor = _frozen_selection(
                frozen_selection, *sealed_digests, frozen, base, source_pr
            )
            frozen["selection_predecessor"] = predecessor
        resume = Checkpoint(Path(checkpoint), frozen) if checkpoint is not None else nullcontext()
        pool = (
            ProcessPoolExecutor(
                max_workers=workers,
                mp_context=get_context("fork"),
                initializer=_init_worker,
                initargs=(replay,),
            )
            if workers > 1
            else nullcontext()
        )

        version_path = stage / "goal_pricing_t170-v1.json"

        def publish(receipt, choice, digest, *, context=replay):
            _write_version(version_path, context, choice, receipt, digest, data_commit, source_pr)

        with threadpool_limits(limits=1), resume as replay.checkpoint, pool as replay.executor:
            selection, digest, comparison = freeze_then_replay(
                replay, stage, end, publish_version=publish, sealed=sealed
            )
        del publish, replay
        gc.collect()
        references = _read_comparison(stage / "references.jsonl")
        with (stage / "predictions.jsonl").open(encoding="utf-8") as stream:
            summary = summarize((json.loads(line) for line in stream), references)
        _save(stage / "summary.json", summary)
        receipt = dict(
            frozen,
            **comparison,
            source_pr=source_pr,
            status="初步（t164-pre 对照）" if base_version == "t164-pre" else "最终回放",
            bet_allowed=False,
            archived_utc=archive_cutoff.isoformat(),
            holdout_start_utc=HOLDOUT_START.isoformat(),
            fresh_start_utc=FRESH_START.isoformat(),
            selection_sha256=digest,
            elapsed_seconds=monotonic() - began,
            restore_people_seconds=snapshot.restore_seconds,
            archived_transfer_rows=snapshot.transfer_rows,
            workers=workers,
            artifacts_sha256={path.name: _digest(path) for path in sorted(stage.iterdir())},
        )
        _save(stage / "manifest.json", receipt)
        (stage / "README.md").write_text(
            render(summary, selection, receipt), encoding="utf-8", newline="\n"
        )
        (stage / "SHA256SUMS").write_text(
            "".join(f"{_digest(path)}  {path.name}\n" for path in sorted(stage.iterdir())),
            encoding="utf-8",
            newline="\n",
        )
        if any(_digest(archive / key) != want for key, want in snapshot.files.items()):
            raise ValueError("T170 人员表归档输入在回放期间发生变化")
        if _digest(approved) != snapshot.approval_sha256 or (
            aliases is not None and _digest(aliases) != explicit_approval_sha
        ):
            raise ValueError("T170 归属批准表在回放期间发生变化")
        if (
            _source_snapshot(database, archive, base_parameters, reconstruction, data_commit)
            != source
        ):
            raise ValueError("T170 回放使用的固定输入或代码发生变化")
        stage.rename(out)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("db", "archive", "out", "base-parameters", "reconstruction", "shard-cache"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--base-version", required=True, choices=("t164-pre", "t164-v1"))
    parser.add_argument("--data-commit", required=True)
    parser.add_argument("--source-pr", required=True)
    parser.add_argument("--as-of")
    parser.add_argument("--aliases", type=Path, help="旧数据提交未归档批准表时使用的固定本地文件")
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--frozen-selection", type=Path, help="先前封存选参及出处清单所在目录")
    parser.add_argument("--frozen-selection-sha256", help="先前日志登记的选参完整 SHA256")
    parser.add_argument("--frozen-version-sha256", help="先前封存版本参数文件的完整 SHA256")
    parser.add_argument("--workers", type=int, default=1)
    args = vars(parser.parse_args(argv))
    logging.basicConfig(level=logging.INFO)
    run(args.pop("db"), args.pop("archive"), args.pop("out"), **args)


if __name__ == "__main__":
    main()
