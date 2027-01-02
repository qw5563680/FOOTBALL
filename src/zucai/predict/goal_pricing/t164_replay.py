"""Freeze T164 selection and replay both variants without writing the formal model."""

import argparse
import ctypes
import gc
import hashlib
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext, suppress
from dataclasses import asdict, is_dataclass, replace
from importlib.metadata import version as package_version
from itertools import repeat
from math import fsum
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
from threadpoolctl import threadpool_limits

from zucai.league_registry import REGISTRY_PATH
from zucai.predict.base import utc
from zucai.predict.derive import crs
from zucai.predict.experiments.evaluate import fold_cutoff
from zucai.predict.goal_pricing import awarded_results
from zucai.predict.goal_pricing.absence_replay import BASELINE, BASELINE_FILE, AbsenceReplay
from zucai.predict.goal_pricing.evaluation import Comparisons, actual_buckets
from zucai.predict.goal_pricing.history import (
    _full_training_rows,
    future_rows_used,
    load_corpus,
)
from zucai.predict.goal_pricing.known_schedule import (
    MotivationSchedule,
    conditional_schedule_audit,
    read_schedule_rounds,
)
from zucai.predict.goal_pricing.league_standings import (
    ADJUSTMENTS_PATH,
    ZONES_PATH,
    read_league_zones,
)
from zucai.predict.goal_pricing.model import (
    FULL_METRIC_PROFILE,
    LEGACY_METRIC_PROFILE,
    AbsenceFitError,
    fit_pair,
    prepare,
    read_parameters,
)
from zucai.predict.goal_pricing.national_targets import route_national_target
from zucai.predict.goal_pricing.neutral_venues import CONFIG as NEUTRAL_VENUES_PATH
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.replay import AUDIT_SIZE, _digest, _folds, _json, _read_session
from zucai.predict.goal_pricing.selection import TOLERANCE, select_parameters
from zucai.predict.goal_pricing.t157_model import CandidateFold as T157Fold
from zucai.predict.goal_pricing.t157_model import Trial as T157Trial
from zucai.predict.goal_pricing.t157_replay import (
    _changed_truth,
    _measure,
    _ordered_targets,
    _target_future_use,
)
from zucai.predict.goal_pricing.t164_report import (
    data_prerequisites,
    render,
    summarize,
    summarize_selection,
)
from zucai.predict.goal_pricing.t164_selection import (
    AXES,
    EXTRA_AXES,
    FRESH_START,
    FULL_BASE_COORDINATES,
    HOLDOUT_START,
    SELECTION_START,
    assert_window,
    choose_candidate,
    selection_edges,
    trial_values,
    tune_trials,
)
from zucai.predict.goal_pricing.t182_selection_audit import (
    Arm,
    comparison_plan,
    measure_arms,
    paired_rows,
)
from zucai.predict.goal_pricing.t245_restore import check_injuries, sidecars

LOG = logging.getLogger(__name__)
T157_SELECTION_SHA = "867e9503ac019029ebee67b8334bed313dab1747e054f06e62d124bace094f33"
ACTUAL_FIELDS = ("home_goals", "away_goals", "ht_home_goals", "ht_away_goals")
TEAM_ABLATIONS = ("fouls", "offsides", "saves", "goals_prevented")
AUDIT_SEED = 164
TECHNICAL_CLOCK = "t148-v1/conservative"
# The selection stores up to six rows for every training match, one for its motivation and one for
# each way to read its form: 870,000 entries by now, 1,440,000 with the domestic leagues. A limit
# below one fold's own rows empties the store before every fold, which then computes them all again.
MAX_FEATURE_CACHE_ENTRIES = 1_500_000
SOURCE_ROOT = Path(__file__).resolve().parents[4]
_PROCESS_REPLAY = None


def _init_worker(replay):
    global _PROCESS_REPLAY
    _PROCESS_REPLAY = replay
    threadpool_limits(limits=1)


def _fold_job(method, arguments, week):
    return getattr(_PROCESS_REPLAY, method)(week, *arguments)


def _save(path, data):
    with path.open("xb") as stream:
        stream.write(_json(data))
        stream.flush()
        os.fsync(stream.fileno())


def _job_key(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, dict):
        return {key: _job_key(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_job_key(item) for item in value]
    return value


def _give_memory_back():
    """Collect what nobody uses any more and return it to the system, which glibc does not."""
    gc.collect()
    if sys.platform == "linux":
        with suppress(AttributeError):
            ctypes.CDLL(None).malloc_trim(0)


def _as_saved(value):
    """Exact bytes, with every key as text and in the order that a week's file gives back."""
    return _json(json.loads(_json(value)))


def _spot_checks(job, rows, names):
    """The sampled matches of one finished week, with what they were given there."""
    cutoff, batch, sample = job
    if not sample:
        return []
    given = {
        name: [row["predictions"][name] if i in sample else None for i, row in enumerate(rows)]
        for name in names
    }
    return [(cutoff, batch, sample, given)]


STAGES = {
    "_base_week": "基准",
    "_candidate_week": "候选",
    "_selection_data_week": "选参明细",
    "_ablation_week": "去掉一样",
    "_holdout_week": "留出",
    "_audit_week": "抽查",
}
LOCK_FILES = ("selection.json", "t164-base.json", "selection.sha256")


def read_lock(directory):
    """Never refit or reserialize the machine-dependent part of the sealed choice."""
    path = directory / "selection.json"
    digest = _digest(path)
    if (directory / "selection.sha256").read_bytes() != f"{digest}  selection.json\n".encode():
        raise ValueError("锁定的 selection.json SHA256 不符")
    choice = json.loads(path.read_bytes())
    profile = {"metric_profile": choice["metric_profile"]} if "metric_profile" in choice else {}
    base = dict(
        model_version="t164-base",
        parameters=choice["parameters"],
        selection_sha256=digest,
        **profile,
    )
    if (directory / "t164-base.json").read_bytes() != _json(base):
        raise ValueError("t164-base.json 与锁定参数不符")
    return choice, digest


def _questions(corpus, rows):
    """Ask each real match once, under the competition its daily forecast uses."""
    questions = []
    for row in _full_training_rows(rows):
        target, _ = route_national_target(corpus.fixture(row["match_id"]), corpus._fixtures)
        questions.append(dict(row, league=target["league"]))
    return questions


def _visible(worker, cutoff):
    # Count only the common, time-filtered input. Do not open or score an evaluation fold.
    rows = worker.corpus._known_results(cutoff)
    if worker.metric_profile == FULL_METRIC_PROFILE:
        rows = _full_training_rows(rows)
    archive = worker.corpus._absence_reader(worker.metric_profile)
    known = sum(
        cells[side + "_absence"]["missing_n"] is not None
        for row in rows
        for cells in (archive.cells(row, cutoff, mode="training"),)
        for side in ("home", "away")
    )
    players = sum(
        item.appearance is not None and item.effective is not None and item.effective < cutoff
        for group in worker._player_history()._records.values()
        for item in group
    )
    return dict(matches=len(rows), absence_sides=known, player_rows=players)


def machine():
    cpu = Path("/proc/cpuinfo")
    model = platform.processor()
    if cpu.exists():
        model = next(
            (
                x.split(":", 1)[1].strip()
                for x in cpu.read_text(encoding="utf-8").splitlines()
                if x.startswith("model name")
            ),
            model,
        )
    return dict(
        cpu=model,
        **{key: os.getenv(key) for key in ("OPENBLAS_CORETYPE", "NPY_DISABLE_CPU_FEATURES")},
    )


def resources(folder):
    import resource

    ram = Path("/proc/meminfo")
    used = None
    if ram.is_file():
        fields = {
            k: int(v.split()[0])
            for k, v in (line.split(":") for line in ram.read_text(encoding="utf-8").splitlines())
        }
        used = (fields["MemTotal"] - fields["MemAvailable"]) * 1024
    disk = shutil.disk_usage(folder)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return dict(
        process_peak_bytes=peak * (1 if sys.platform == "darwin" else 1024),
        machine_peak_bytes=used or 0,
        disk_min_free_bytes=disk.free,
        disk_peak_bytes=disk.used,
    )


def update_resources(report, current):
    for key, value in current.items():
        combine = min if key == "disk_min_free_bytes" else max
        report[key] = combine(report.get(key, value), value)


class Checkpoint:
    """Resume the same frozen job with completed weeks retained across interruptions."""

    def __init__(self, directory, source, *, strict=False):
        self.directory, self.source = directory, source
        self.strict = strict
        self.report = None
        self.totals = {stage: [0, 0] for stage in STAGES.values()}

    def start(self, worker, end, phase, digest, job_id, parts):
        ident = job_id or uuid4().hex
        if not re.fullmatch("[a-zA-Z0-9_-]+", ident):
            raise ValueError("回执编号无效")
        folder = self.directory / "receipts"
        folder.mkdir(exist_ok=True)
        self.receipt = folder / f"{ident}.json"
        self.report = dict(
            **machine(),
            phase=phase,
            input_sha256=_digest(self.directory / "input.json"),
            selection_sha256=digest,
            visible=_visible(worker, end),
            weeks=[],
            **{key: self.source[key] for key in ("python_version", "packages", "code_commit")},
        )
        LOG.info("本机回执 %s", self.report)
        for part in parts:
            self.merge(Path(part))
        previous = sorted(folder.glob("*.json"))
        if self.strict and not previous:
            raise ValueError("严格收尾缺少各份小回执")
        for path in previous:
            self._check(path)
        if self.receipt.exists():
            raise ValueError(f"机器回执编号重复 {ident}")
        self.record()

    def _check(self, path):
        record = json.loads(path.read_bytes())
        for key in ("input_sha256", "visible", "selection_sha256"):
            if key == "selection_sha256" and self.report[key] is None:
                continue
            if record[key] != self.report[key]:
                raise ValueError(f"小回执 {path.name} 的 {key} 不符")

    def merge(self, part):
        if (part / "input.json").read_bytes() != _json(self.source):
            raise ValueError(f"{part} 续跑的输入、代码或回放设定已改变")
        receipts = list((part / "receipts").glob("*.json"))
        if not receipts:
            raise ValueError(f"{part} 缺少小回执")
        dates = {}
        for path in receipts:
            self._check(path)
            for entry in json.loads(path.read_bytes()).get("weeks", []):
                dates[entry["file"]] = entry["cutoff"]
        for method in STAGES:
            for path in (part / method).glob("*/*.json"):
                relative = path.relative_to(part)
                dest = self.directory / relative
                if dest.exists() and _digest(dest) != _digest(path):
                    cutoff = dates.get(relative.as_posix(), "")
                    raise ValueError(f"{STAGES[method]} 同一周 {cutoff} 两份字节不一致 {relative}")
                if not dest.exists():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, dest)
        for path in receipts:
            dest = self.receipt.parent / path.name
            if dest.exists() and dest.read_bytes() != path.read_bytes():
                raise ValueError(f"小回执重复且不同 {path.name}")
            if not dest.exists():
                shutil.copyfile(path, dest)

    def record(self):
        update_resources(self.report, resources(self.directory))
        self.save(self.receipt, self.report)

    def sealed(self, digest):
        # Earlier relays could not know the eventual SHA. Bind their verified input to it once.
        if self.report["phase"] in ("select", "all"):
            for path in self.receipt.parent.glob("*.json"):
                item = json.loads(path.read_bytes())
                if item["selection_sha256"] not in (None, digest):
                    raise ValueError(f"小回执 {path.name} 的 selection_sha256 不符")
                if item["selection_sha256"] is None:
                    item["selection_sha256"] = digest
                    self.save(path, item)
        self.report["selection_sha256"] = digest
        self.record()

    def week(self, method, path, cutoff, cached, seconds):
        if self.report is None:
            return
        stage = STAGES[method]
        self.totals[stage][int(not cached)] += 1
        LOG.info("%s %s %s %.2f 秒 %s", stage, cutoff, "续上" if cached else "现算", seconds, path)
        self.report["weeks"].append(
            dict(
                stage=stage,
                cutoff=cutoff.isoformat(),
                file=path.relative_to(self.directory).as_posix(),
                cached=cached,
                seconds=round(seconds, 3),
            )
        )
        if not cached:
            self.record()

    def __enter__(self):
        import fcntl

        self.directory.mkdir(parents=True, exist_ok=True)
        lock = (self.directory / "lock").open("ab")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            receipt = self.directory / "input.json"
            if receipt.exists():
                if receipt.read_bytes() != _json(self.source):
                    raise ValueError("T164 续跑的输入、代码或回放设定已改变")
            elif self.strict:
                raise ValueError("严格收尾缺少 input.json")
            else:
                self.save(receipt, self.source)
        except BaseException:
            lock.close()
            raise
        self.lock = lock
        return self

    def __exit__(self, *_):
        self.lock.close()
        for stage, (cached, new) in self.totals.items():
            LOG.info("%s 续上 %d 周次，现算 %d 周次", stage, cached, new)

    def paths(self, method, args, folds):
        folder = self.directory / method / hashlib.sha256(_json(_job_key(args))).hexdigest()
        folder.mkdir(parents=True, exist_ok=True)
        for cutoff, batch, *rest in folds:
            key = _json((cutoff.isoformat(), [row["match_id"] for row in batch], rest))
            yield folder / f"{hashlib.sha256(key).hexdigest()}.json"

    @staticmethod
    def save(path, value):
        with TemporaryDirectory(prefix="write-", dir=path.parent) as directory:
            tmp = Path(directory) / path.name
            _save(tmp, value)
            tmp.rename(path)


def freeze_then_replay(
    replay,
    directory,
    end,
    *,
    publish_version=None,
    verify_strength=None,
    select_only=False,
    locked=None,
):
    """Publish the choice and its digest before opening either evaluation window."""
    end = utc(end)
    if end <= utc(HOLDOUT_START):
        raise ValueError("T164 回放截止须晚于留出窗的开始")
    if locked is not None:
        frozen, digest = read_lock(locked)
        technical = frozen["team_earned_goals"]
    else:
        technical = replay.prepare_technical()
    matches = replay.fixtures(SELECTION_START, HOLDOUT_START)
    assert_window(matches, SELECTION_START, HOLDOUT_START)
    if not matches:
        raise ValueError("T164 选参窗口无可用赛果")
    folds = _folds(matches)
    full = replay.metric_profile == FULL_METRIC_PROFILE
    base_options = {"coordinates": FULL_BASE_COORDINATES} if full else {}
    parameters, base_trials = select_parameters(
        lambda subset: replay.score_base(folds, subset), **base_options
    )
    # Earlier replay profiles have no position evidence. Preserve their frozen design.
    fixed = {} if full else dict(personnel_mode=("weighted",), widen=(True,), draws=(False,))
    # The draw factors are learned after every other input, so their round stays last.
    choices = (*AXES[:-1], *EXTRA_AXES, AXES[-1]) if full else AXES
    axes = tuple((key, fixed.get(key, values)) for key, values in choices)
    selected, losses, rounds = tune_trials(
        replay.trial_type,
        lambda subset: replay.score_candidates(folds, parameters, subset),
        axes=axes,
    )
    primary = choose_candidate(selected, losses)
    choice = dict(
        selection_start_utc=SELECTION_START.isoformat(),
        selection_end_utc=HOLDOUT_START.isoformat(),
        matches=len(matches),
        folds=len(folds),
        scored_market="crs",
        tolerance=TOLERANCE,
        rule="ordered_frozen_coordinates",
        historical_technical_clock=TECHNICAL_CLOCK,
        team_earned_goals=technical,
        candidate_axes=axes,
        base_trials=base_trials,
        parameters=asdict(parameters),
        candidate_rounds=rounds,
        candidates={name: trial_values(trial) for name, trial in selected.items()},
        candidate_losses={name: losses[trial] for name, trial in selected.items()},
        primary=primary,
    )
    profile = {"metric_profile": replay.metric_profile} if full else {}
    if full:
        choice["selection_edges"] = selection_edges(parameters)
    choice.update(profile)
    path = directory / "selection.json"
    if locked is not None:
        # Compare the full search trace as well as the three decisions.
        if json.loads(_json(choice)) != frozen:
            raise ValueError("续跑得分重选的参数、候选、主候选或得分与锁定选择不同")
        if verify_strength is not None:
            verify_strength(parameters, selected[primary])
        for name in LOCK_FILES:
            shutil.copyfile(locked / name, directory / name)
        if read_lock(directory)[1] != digest:
            raise ValueError("收尾期间选参文件已改变")
    else:
        # Lock the winner privately before checking its strength. A rejected fit
        # leaves neither a public selection nor a version, and never tries a runner-up.
        with TemporaryDirectory(dir=directory) as temporary:
            locked = Path(temporary) / "locked.json"
            _save(locked, choice)
            digest = _digest(locked)
            if verify_strength is not None:
                verify_strength(parameters, selected[primary])
            locked.rename(path)
        _save(
            directory / "t164-base.json",
            dict(
                model_version="t164-base",
                parameters=asdict(parameters),
                selection_sha256=digest,
                **profile,
            ),
        )
        with (directory / "selection.sha256").open("x", encoding="utf-8", newline="\n") as f:
            f.write(f"{digest}  selection.json\n")
            f.flush()
            os.fsync(f.fileno())
    if select_only:
        return choice, digest, None
    if publish_version is not None:
        publish_version(choice, digest)
    LOG.info("T164 选参已冻结，SHA256 %s，主候选 %s，开始留出和全新窗口", digest, primary)
    holdout = replay.fixtures(HOLDOUT_START, end)
    assert_window(holdout, HOLDOUT_START, end)
    if not holdout:
        raise ValueError("T164 对比窗口无可用赛果")
    comparison = replay.compare(_folds(holdout), parameters, selected, primary, directory)
    if _digest(path) != digest:
        raise ValueError("T164 评估期间的选参文件发生变化")
    return choice, digest, comparison


def _score(probabilities, outcomes):
    return fsum(
        _measure(probabilities_for_match, "crs", outcome)[0]
        for probabilities_for_match, outcome in zip(probabilities, outcomes, strict=True)
    )


def _known_picks(batch):
    return tuple(actual_buckets(row)["crs"] for row in batch)


def _inputs(prediction):
    return prediction["t164_inputs"]


def _presence(inputs):
    # Both booleans are recorded from the shared inference receipt.
    sides = inputs.get("personnel", {})
    lineup = any(
        value is not None and bool(value.get("lineup_official")) for value in sides.values()
    )
    form = inputs.get("form", {})
    technical = any(
        window.get("technical_count", 0) > 0
        for side in ("home", "away")
        for window in form.get(side, {}).get("windows", {}).values()
    )
    return lineup, technical


def _target_evidence_counts(archive, targets, predictions, cutoff, *, receipts=None):
    counts = dict(exact_fallback=0, after_cutoff=0, read_time=0, next_known=0, next_unknown=0)
    for target, prediction in zip(targets, predictions, strict=True):
        receipt = archive.identity_receipt(target, cutoff)
        if receipts is not None:
            receipts.append(receipt)
        for name in ("exact_fallback", "after_cutoff", "read_time"):
            counts[name] += bool(receipt.get(name))
        for side in ("home", "away"):
            next_match = _inputs(prediction)["motivation"][side]["next_match"]
            counts["next_known" if next_match is not None else "next_unknown"] += 1
    return counts


def _full_target_future_use(targets, cutoff):
    return sum(
        any(
            utc(seen) > cutoff or utc(seen) >= utc(target["kickoff_utc"])
            for side in ("home", "away")
            for field in ("captured_utc", "available_utc")
            if (seen := (target.get(f"{side}_absence") or {}).get(field)) is not None
        )
        for target in targets
    )


def _actual_roster_future_use(predictions, targets, cutoff, *, full=False):
    violations = set()
    for candidate in predictions:
        for prediction, target in zip(candidate, targets, strict=True):
            at, kickoff = utc(cutoff), utc(target["kickoff_utc"])
            limit = min(at, kickoff)
            for side, roster in _inputs(prediction)["personnel"].items():
                for source in ("lineup_evidence", "absence_evidence"):
                    evidence = roster.get(source) or {}
                    clocks = (
                        utc(evidence[field])
                        for field in ("captured_utc", "available_utc")
                        if evidence.get(field) is not None
                    )
                    if any(
                        (clock > at or clock >= kickoff)
                        if full and source == "absence_evidence"
                        else clock >= limit
                        for clock in clocks
                    ):
                        violations.add((target["match_id"], side, source))
            seen = (_inputs(prediction).get("referee") or {}).get("captured_utc")
            if seen is not None and utc(seen) >= limit:
                violations.add((target["match_id"], "referee", "captured_utc"))
    return len(violations)


def _iso(value):
    return value.isoformat() if value is not None else None


def _before_monthly_training(first_observation, cutoff):
    month = utc(cutoff).normalize().replace(day=1)
    return first_observation is None or first_observation >= month


def _same_team_ablation(first_observation, cutoff, trial):
    # Removing the only stat on one side can change the observed technical
    # window count even when the month has no fitted earned-goal weights.
    return _before_monthly_training(first_observation, cutoff) and (
        trial.form_mode == "goals" or first_observation is None or first_observation >= utc(cutoff)
    )


def _player_trial(trial, first_observation, cutoff):
    if trial.personnel_mode == "count" or _before_monthly_training(first_observation, cutoff):
        # These settings affect player strength only. No monthly scores means
        # the columns are unchanged even when pregame lineups are observed.
        return replace(
            trial, regularization=10, player_shrinkage_matches=5, player_half_life_days=180
        )
    return trial


class Replay:
    def __init__(
        self,
        corpus,
        database,
        schedule,
        zones,
        t157_trial,
        *,
        metric_profile=LEGACY_METRIC_PROFILE,
        legacy_schedule=None,
        neutral_venues=None,
    ):
        from zucai.predict.goal_pricing.t164_model import Trial

        self.trial_type = Trial
        self.corpus, self.database = corpus, database
        self.schedule, self.zones = schedule, zones
        self.legacy_schedule = schedule if legacy_schedule is None else legacy_schedule
        self.t157_trial = t157_trial
        self.metric_profile = metric_profile
        self._target_future_use = (
            _full_target_future_use if metric_profile == FULL_METRIC_PROFILE else _target_future_use
        )
        self.neutral_venues = (
            NeutralVenues.read()
            if neutral_venues is None and metric_profile == FULL_METRIC_PROFILE
            else neutral_venues
        )
        self.legacy = AbsenceReplay(corpus)
        self.component_cache = {}
        self.feature_cache = {}
        self.legacy_feature_cache = {}
        self.base_losses = {}
        self.candidate_losses = {}
        self.executor = None
        self.checkpoint = None
        self._players = None
        self.trial_weeks = None

    def fixtures(self, start, end):
        rows = self.corpus.matches(start, end)
        if self.metric_profile == FULL_METRIC_PROFILE:
            rows = _questions(self.corpus, rows)
        if self.trial_weeks:
            window = 0 if start == SELECTION_START else 1
            weeks = _slice(_folds(rows), *self.trial_weeks[window])
            rows = [row for _, batch in weeks for row in batch]
        return rows

    def _technical_history(self):
        from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory

        source = self.corpus if self.metric_profile == FULL_METRIC_PROFILE else id(self.corpus)
        key = ("components", source, (), self.metric_profile)
        if self.metric_profile == FULL_METRIC_PROFILE:
            key += (self._player_history().cache_token,)
        cache = self.component_cache.setdefault(key, {})
        technical = TechnicalFormHistory(
            (),
            self.corpus,
            earned_models=cache.setdefault("earned", {}),
            metric_profile=self.metric_profile,
        )
        if self.metric_profile == FULL_METRIC_PROFILE:
            from zucai.predict.goal_pricing.t164_context import PersonnelAdapter

            personnel = PersonnelAdapter(self.corpus, self._player_history(), technical, cache)
            personnel.attach_snapshot_reader()
        return technical

    def prepare_technical(self):
        technical = self._technical_history()
        first = fold_cutoff(SELECTION_START, "weekly").normalize().replace(day=1)
        receipts = {}
        for month in pd.date_range(first, HOLDOUT_START, freq="MS"):
            earned = technical.earned_at(month)
            receipts[month.isoformat()] = earned.coefficients
        return dict(
            monthly_fits=receipts,
            first_effective_team_observation_utc=_iso(self.corpus.first_team_technical_utc),
            first_effective_player_observation_utc=_iso(
                self._player_history().first_player_observation
            ),
            share_identical_player_strength_columns=True,
        )

    def _old_fold(self, cutoff, batch):
        rows, _, earned = self.legacy.prepared(cutoff, batch)
        targets = _ordered_targets(self.corpus, cutoff, batch, rows)
        return rows, targets, prepare(rows, cutoff, earned=earned)

    def _player_history(self):
        from zucai.predict.goal_pricing.t164_players import PlayerHistory

        if self._players is None:
            full = self.metric_profile == FULL_METRIC_PROFILE
            self._players = PlayerHistory.read(
                self.database, with_absences=True, full_metrics=full, date_late=full
            )
        return self._players

    def _new_fold(
        self,
        cutoff,
        parameters,
        *,
        corpus=None,
        schedule=None,
        cache=None,
        players=None,
        excluded_team_features=(),
        **options,
    ):
        from zucai.predict.goal_pricing.t164_context import prepare_fold

        features = None
        if corpus is None:
            features = self.feature_cache
            if (stored := sum(map(len, features.values()))) >= MAX_FEATURE_CACHE_ENTRIES:
                LOG.warning("存着的近况和积分形势有 %d 条，到了上限，倒掉重算", stored)
                if self.metric_profile == FULL_METRIC_PROFILE:
                    for entries in features.values():
                        personnel = entries.get("personnel_lru")
                        entries.clear()
                        if personnel is not None:
                            entries["personnel_lru"] = personnel
                else:
                    features.clear()
        if self.metric_profile == FULL_METRIC_PROFILE:
            options.setdefault("neutral_venues", self.neutral_venues)
        return prepare_fold(
            self.corpus if corpus is None else corpus,
            cutoff,
            parameters=parameters,
            schedule=self.schedule if schedule is None else schedule,
            zones=self.zones,
            players=self._player_history() if players is None else players,
            feature_cache=features,
            component_cache=self.component_cache if cache is None else cache,
            excluded_team_features=excluded_team_features,
            metric_profile=self.metric_profile,
            **options,
        )

    def _weeks(self, method, folds, *args):
        paths = (
            list(self.checkpoint.paths(method, args, folds))
            if self.checkpoint is not None
            else [None] * len(folds)
        )
        cached = [path is not None and path.is_file() for path in paths]
        pending = [fold for fold, saved in zip(folds, cached, strict=True) if not saved]
        if self.checkpoint is not None and self.checkpoint.strict and pending:
            detail = args[-1] if method == "_ablation_week" else ""
            raise ValueError(
                f"严格收尾缺少{STAGES[method]} {detail} 周 {pending[0][0].isoformat()}"
            )
        measured = iter(self._measure_weeks(method, pending, args)) if pending else None
        for path, saved, fold in zip(paths, cached, folds, strict=True):
            started = monotonic()
            if not saved:
                value = next(measured)
                if path is not None:
                    self.checkpoint.save(path, value)
            if path is not None:
                # Fresh and resumed weeks must have identical JSON key types.
                value = json.loads(path.read_bytes())
                self.checkpoint.week(method, path, fold[0], saved, monotonic() - started)
            yield value

    def _measure_weeks(self, method, folds, args):
        if self.executor is None:
            # Measure deterministic aggregation in chronological fold order.
            return (getattr(self, method)(week, *args) for week in folds)
        return self.executor.map(_fold_job, repeat(method), repeat(args), folds)

    def _base_week(self, week, params):
        cutoff, batch = week
        if self.metric_profile == FULL_METRIC_PROFILE:
            from zucai.predict.goal_pricing.t164_context import full_history, full_targets

            rows = full_history(self.corpus, cutoff, neutral_venues=self.neutral_venues)
            targets = full_targets(
                self.corpus, cutoff, batch, history=rows, neutral_venues=self.neutral_venues
            )
            if [row["match_id"] for row in targets] != [row["match_id"] for row in batch]:
                raise ValueError("T164 目标比赛无法按唯一编号逐场配对")
            inputs = prepare(rows, cutoff, earned=self._technical_history().earned_at(cutoff))
        else:
            _, targets, inputs = self._old_fold(cutoff, batch)
        realized = _known_picks(batch)
        scores = []
        for configuration in params:
            try:
                _, model = fit_pair(inputs, cutoff, configuration)
            except AbsenceFitError as exc:
                if self.metric_profile != FULL_METRIC_PROFILE:
                    raise
                model = exc.baseline
            scores.append(
                _score((crs(model.predict_score_matrix(target)) for target in targets), realized)
            )
        return scores

    def _loss_scope(self, folds):
        # On a fixed corpus the ordered fixtures and cutoffs determine the
        # features and labels. A different selection window needs fresh losses.
        return tuple((cutoff, tuple(row["match_id"] for row in batch)) for cutoff, batch in folds)

    def score_base(self, folds, candidates):
        measured = self.base_losses.setdefault(self._loss_scope(folds), {})
        unseen = tuple(candidate for candidate in candidates if candidate not in measured)
        scores = {key: [] for key in unseen}
        n = sum(len(batch) for _, batch in folds)
        if unseen:
            for number, week in enumerate(self._weeks("_base_week", folds, unseen), 1):
                for params, value in zip(unseen, week, strict=True):
                    scores[params].append(value)
                if number % 5 == 0 or number == len(folds):
                    LOG.info("T164 基准选参第 %d/%d 个周折", number, len(folds))
            measured.update({key: fsum(items) / n for key, items in scores.items()})
        return [measured[params] for params in candidates]

    def _candidate_week(self, week, parameters, candidates):
        cutoff, batch = week
        realized = _known_picks(batch)
        context = self._new_fold(cutoff, parameters)
        targets = context.targets(batch)
        return [
            _score(context.fold.score_probabilities(trial, targets), realized)
            for trial in candidates
        ]

    def score_candidates(self, folds, parameters, candidates):
        first = self._player_history().first_player_observation
        latest = max(cutoff for cutoff, _ in folds)
        equivalent = [_player_trial(trial, first, latest) for trial in candidates]
        measured = self.candidate_losses.setdefault((self._loss_scope(folds), parameters), {})
        unseen = tuple(dict.fromkeys(trial for trial in equivalent if trial not in measured))
        if not unseen:
            return [measured[trial] for trial in equivalent]
        scores = {trial: [] for trial in unseen}
        for number, week in enumerate(self._weeks("_candidate_week", folds, parameters, unseen), 1):
            for trial, value in zip(unseen, week, strict=True):
                scores[trial].append(value)
            if number % 5 == 0 or number == len(folds):
                LOG.info("T164 候选择取第 %d/%d 个周折", number, len(folds))
        n = sum(len(batch) for _, batch in folds)
        measured.update({trial: fsum(scores[trial]) / n for trial in unseen})
        return [measured[trial] for trial in equivalent]

    def _selection_data_week(self, week, plan, selected):
        cutoff, batch = week
        last_history = []

        def prepare_arm(arm):
            return self._new_fold(
                cutoff,
                arm.parameters,
                neutral_venues=self.neutral_venues if arm.use_neutral_venues else NeutralVenues(),
                captured_training_only=arm.captured_training_only,
                disabled_features=arm.disabled,
                last_history=last_history,
            )

        comparison = plan.get("strict_training_weighted_absence", plan["strict_training_absence"])
        counts = dict.fromkeys((comparison.use, comparison.without))
        rows = paired_rows(
            batch,
            plan,
            lambda arms: measure_arms(
                prepare_arm, batch, arms, self.neutral_venues, training_absence_counts=counts
            ),
            selected,
        )
        return rows, dict(
            cutoff_utc=cutoff.isoformat(),
            use=counts[comparison.use],
            captured_only=counts[comparison.without],
        )

    def _selection_weeks(self, parameters, selected, base_trials, window=None):
        chosen = Arm(parameters, selected)
        neutral_empty = not (self.neutral_venues.editions or self.neutral_venues.fixtures)
        plan = comparison_plan(parameters, selected, base_trials, neutral_empty=neutral_empty)
        matches = self.fixtures(SELECTION_START, HOLDOUT_START)
        assert_window(matches, SELECTION_START, HOLDOUT_START)
        folds = _folds(matches)
        if window:
            folds = _slice(folds, *window)
        return self._weeks("_selection_data_week", folds, plan, chosen)

    def selection_data(self, parameters, selected, base_trials):
        training_absence_counts = []

        def rows():
            for week, counts in self._selection_weeks(parameters, selected, base_trials):
                training_absence_counts.append(counts)
                yield from week

        summary = summarize_selection(rows())
        summary["training_player_absence_counts"] = training_absence_counts
        return summary

    def _verify_fold(self, cutoff, batch, params, variants, observed, sample, audit):
        visibility = (
            {"inclusive_absences": True} if self.metric_profile == FULL_METRIC_PROFILE else {}
        )
        subset = [batch[i] for i in sample]

        def rebuild(fixtures, view, mismatches, **options):
            context = self._new_fold(cutoff, params, cache={}, **options)
            targets = context.targets(fixtures)
            audit["used_after_cutoff"] += future_rows_used(context.history, cutoff)
            audit["used_after_cutoff"] += self._target_future_use(targets, cutoff)
            for name, trial in variants.items():
                rebuilt = context.fold.predict(trial, targets)
                for index, row in zip(sample, rebuilt, strict=True):
                    if _as_saved(view(row)) != _as_saved(view(observed[name][index])):
                        audit[mismatches].append([batch[index]["match_id"], name])

        # Each copy carries a whole fold with its own monthly fits. Two at once do not fit.
        rebuild(
            subset,
            lambda row: row,
            "truncation_mismatches",
            corpus=self.corpus.truncated(cutoff, **visibility),
            schedule=self.schedule.truncated(cutoff),
            players=self._player_history().truncated(cutoff, **visibility),
        )
        _give_memory_back()
        rebuild(
            [dict(row, **dict.fromkeys(ACTUAL_FIELDS, 7)) for row in subset],
            _inputs,
            "outcome_mismatches",
            corpus=_changed_truth(self.corpus, cutoff),
        )
        gc.collect()
        audit["sample"].extend(batch[i]["match_id"] for i in sample)

    def version_weights(self, parameters, trial):
        context = self._new_fold(HOLDOUT_START, parameters)
        weights = dict(
            **context.coefficients(trial),
            reference_cutoff_utc=HOLDOUT_START.isoformat(),
            refit_basis="monthly_cutoff",
        )
        if self.metric_profile == FULL_METRIC_PROFILE:
            weights["monthly_cutoff_utc"] = context.receipts["monthly_cutoff_utc"]
        return weights

    def _former_predictions(self, cutoff, batch, parameters):
        """Predict with the former models. Nothing of their folds outlives this call."""
        rows, targets, prepared = self._old_fold(cutoff, batch)
        _, old = fit_pair(prepared, cutoff, BASELINE)
        t157 = T157Fold(
            rows,
            old,
            cutoff,
            self.legacy_schedule,
            self.zones,
            feature_cache=self.legacy_feature_cache,
            official=self.corpus.official_results(cutoff, rows),
        )
        predictions = {
            "t148-v1": [old.predict(t) for t in targets],
            "t157-b": t157.predict(self.t157_trial, targets),
        }
        if self.metric_profile != FULL_METRIC_PROFILE:
            _, base = fit_pair(prepared, cutoff, parameters)
            predictions["t164-base"] = [base.predict(t) for t in targets]
        return predictions

    def _keep_caches(self, excluded):
        """Hold the monthly fits and training features of one set of metrics at a time."""
        for cache in (self.component_cache, self.feature_cache):
            for key in [key for key in cache if key[2] != excluded]:
                del cache[key]
        # Folds sit in reference cycles through their own lru_caches.
        gc.collect()

    def _ablation_week(self, week, parameters, trial, feature):
        """Score one week without one team metric. The other weeks reuse its fits."""
        cutoff, batch = week
        self._keep_caches((feature,))
        masked = self._new_fold(cutoff, parameters, excluded_team_features=(feature,))
        return masked.fold.probabilities(trial, masked.targets(batch))

    def _holdout_week(self, week, parameters, variants, primary):
        cutoff, batch, _ = week
        predictions = self._former_predictions(cutoff, batch, parameters)
        self._keep_caches(())
        context = self._new_fold(cutoff, parameters)
        targets = context.targets(batch)
        if self.metric_profile == FULL_METRIC_PROFILE:
            predictions["t164-base"] = [context.baseline.predict(t) for t in targets]
        coefficients = []
        for name, trial in variants.items():
            predictions[name] = context.fold.predict(trial, targets)
            coefficients.append(
                dict(
                    cutoff_utc=cutoff.isoformat(),
                    variant=name,
                    **context.receipts,
                    **context.coefficients(trial),
                )
            )
        trial = variants[primary]
        goals = replace(trial, form_mode="goals")
        probabilities = (
            [prediction["probabilities"] for prediction in predictions[primary]]
            if goals == trial
            else context.fold.probabilities(goals, targets)
        )
        predictions["window_goals_only"] = [{"probabilities": item} for item in probabilities]
        predictions["without_absences"] = [
            {
                key: prediction[key]
                for key in ("probabilities", "expected_home_goals", "expected_away_goals")
            }
            for prediction in context.fold.predict(trial, targets, use_absences=False)
        ]
        if self.metric_profile == FULL_METRIC_PROFILE:
            # Display only. Every other prediction above keeps what was seen by the cutoff.
            found = {"later_absences": context.later_absences(targets)}
            if "referee" in trial.extras:
                found["later_referees"] = context.later_referees(targets)
            for name, later in found.items():
                changed = context.fold.predict(trial, list(later.values())) if later else []
                rows = [dict(row, used=False) for row in predictions[primary]]
                for index, row in zip(later, changed, strict=True):
                    rows[index] = dict(row, used=True)
                predictions[name] = [
                    {
                        key: row[key]
                        for key in (
                            "probabilities",
                            "expected_home_goals",
                            "expected_away_goals",
                            "used",
                        )
                    }
                    for row in rows
                ]
        if trial.personnel_mode == "expected" and context.personnel.expected is not None:
            receipt = next(entry for entry in coefficients if entry["variant"] == primary)
            receipt["expected_lineup_models"] = context.personnel.receipts(trial.extras)
        same_team_inputs = _same_team_ablation(self.corpus.first_team_technical_utc, cutoff, trial)
        audit = dict(
            used_after_cutoff=future_rows_used(context.history, cutoff)
            + self._target_future_use(targets, cutoff)
            + _actual_roster_future_use(
                (predictions[name] for name in variants),
                targets,
                cutoff,
                full=self.metric_profile == FULL_METRIC_PROFILE,
            ),
            team_ablation_identical_before_first_monthly_training=same_team_inputs,
        )
        identities = []
        if self.metric_profile == FULL_METRIC_PROFILE:
            audit["target_evidence"] = _target_evidence_counts(
                self.corpus._absences.full,
                targets,
                predictions[primary],
                cutoff,
                receipts=identities,
            )
        evidence = []
        for index, fixture in enumerate(batch):
            row = {name: items[index] for name, items in predictions.items()}
            chosen = row[primary]
            lineup, technical = _presence(_inputs(chosen))
            evidence.append(
                dict(
                    match_id=fixture["match_id"],
                    league=fixture["league"],
                    kickoff_utc=fixture["kickoff_utc"].isoformat(),
                    cutoff_utc=cutoff.isoformat(),
                    team_ids=[targets[index][f"{side}_id"] for side in ("home", "away")],
                    scope=chosen["form_scope"],
                    level_change=chosen["level_change"],
                    lineup=lineup,
                    technical=technical,
                    actual={field: fixture.get(field) for field in ACTUAL_FIELDS},
                    predictions=row,
                    bet_allowed=False,
                    status="实验未验证",
                )
            )
            if identities:
                evidence[-1]["identity_receipt"] = identities[index]
        return evidence, coefficients, audit

    def _audit_week(self, week, parameters, variants, primary):
        """Rebuild two whole folds of their own for the sampled matches of one week."""
        cutoff, batch, sample, given = week
        # They share nothing with the folds they check, so nothing of those has to stay.
        for cache in (self.component_cache, self.feature_cache, self.legacy_feature_cache):
            cache.clear()
        self._player_history().release_matches()
        _give_memory_back()
        audit = dict(
            sample=[], truncation_mismatches=[], outcome_mismatches=[], used_after_cutoff=0
        )
        self._verify_fold(cutoff, batch, parameters, variants, given, sample, audit)
        return audit

    @staticmethod
    def _audit_jobs(folds):
        fixtures = [row for _, batch in folds for row in batch]
        samples = set(
            np.random.default_rng(AUDIT_SEED)
            .choice(len(fixtures), size=min(AUDIT_SIZE, len(fixtures)), replace=False)
            .tolist()
        )
        offset = 0
        jobs = []
        for cutoff, batch in folds:
            jobs.append((cutoff, batch, [i for i in range(len(batch)) if offset + i in samples]))
            offset += len(batch)
        return jobs

    def _ablation_folds(self, folds, trial):
        first = self.corpus.first_team_technical_utc
        return [week for week in folds if not _same_team_ablation(first, week[0], trial)]

    def shard(self, phase, choice, end, window, feature):
        parameters = read_parameters(choice["parameters"])
        variants = {key: self.trial_type(**item) for key, item in choice["candidates"].items()}
        primary = choice["primary"]
        trial = variants[primary]
        if phase == "selection-data":
            result = self._selection_weeks(parameters, trial, choice["base_trials"], window)
        else:
            matches = self.fixtures(HOLDOUT_START, end)
            assert_window(matches, HOLDOUT_START, end)
            folds = _folds(matches)
            if phase == "plan":
                earlier = _folds(self.fixtures(SELECTION_START, HOLDOUT_START))
                return [[cutoff.isoformat() for cutoff, _ in group] for group in (earlier, folds)]
            if phase == "holdout":
                jobs = _slice(self._audit_jobs(folds), *window)
                weeks = self._weeks("_holdout_week", jobs, parameters, variants, primary)
                checks = [
                    check
                    for job, (rows, *_) in zip(jobs, weeks, strict=True)
                    for check in _spot_checks(job, rows, variants)
                ]
                result = self._weeks("_audit_week", checks, parameters, variants, primary)
            else:
                weeks = self._ablation_folds(_slice(folds, *window), trial)
                result = self._weeks("_ablation_week", weeks, parameters, trial, feature)
        for _ in result:
            pass

    def compare(self, folds, parameters, variants, primary, directory):
        fixtures = [row for _, batch in folds for row in batch]
        jobs = self._audit_jobs(folds)
        audit = dict(
            sample=[],
            truncation_mismatches=[],
            outcome_mismatches=[],
            used_after_cutoff=0,
            team_ablation_reused_cutoffs_utc=[],
        )
        engine = _read_session(self.database)
        try:
            with (
                Session(engine) as session,
                (directory / "predictions.jsonl").open("xb") as models,
                (directory / "references.jsonl").open("xb") as references,
                (directory / "coefficients.jsonl").open("xb") as coefficients,
            ):
                comparisons = Comparisons(session)
                markets = comparisons.markets(fixtures)
                # One feature through all its weeks, so only one set of monthly fits is held.
                trial = variants[primary]
                weeks = self._ablation_folds(folds, trial)
                ablations = {
                    feature: {
                        cutoff: probabilities
                        for (cutoff, _), probabilities in zip(
                            weeks,
                            self._weeks("_ablation_week", weeks, parameters, trial, feature),
                            strict=True,
                        )
                    }
                    for feature in TEAM_ABLATIONS
                }
                result = self._weeks("_holdout_week", jobs, parameters, variants, primary)
                offset = 0
                checks = []
                for job, (rows, terms, week_audit) in zip(jobs, result, strict=True):
                    cutoff = job[0]
                    blind = comparisons.blind(cutoff)
                    for index, row in enumerate(rows):
                        key = row["match_id"]
                        full = row["predictions"][primary]["probabilities"]
                        for feature, scored in ablations.items():
                            item = scored[cutoff][index] if cutoff in scored else full
                            row["predictions"][f"team_without_{feature}"] = {"probabilities": item}
                        models.write(_json(row))
                        references.write(
                            _json(
                                dict(
                                    match_id=key,
                                    comparisons=dict(blind=blind, market=markets.get(key)),
                                )
                            )
                        )
                    coefficients.writelines(_json(row) for row in terms)
                    checks.extend(_spot_checks(job, rows, variants))
                    audit["used_after_cutoff"] += week_audit["used_after_cutoff"]
                    if "target_evidence" in week_audit:
                        totals = audit.setdefault("target_evidence", {})
                        for name, count in week_audit["target_evidence"].items():
                            totals[name] = totals.get(name, 0) + count
                    if week_audit["team_ablation_identical_before_first_monthly_training"]:
                        audit["team_ablation_reused_cutoffs_utc"].append(cutoff.isoformat())
                    offset += len(rows)
                    LOG.info("T164 对比累计 %d/%d 场", offset, len(fixtures))
                for found in self._weeks("_audit_week", checks, parameters, variants, primary):
                    audit["used_after_cutoff"] += found["used_after_cutoff"]
                    for key in ("sample", "truncation_mismatches", "outcome_mismatches"):
                        audit[key].extend(found[key])
        finally:
            engine.dispose()
        audit.update(
            checked=len(audit["sample"]), conditional_schedule_safe=conditional_schedule_audit()
        )
        return audit


def _snapshot(database, archive, t157_selection, reconstruction, *, full=False, readiness=None):
    wal = database.with_name(database.name + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("T164 须使用完整的静态 SQLite 副本")
    source = SOURCE_ROOT / "src/zucai"
    files = {
        path.relative_to(SOURCE_ROOT).as_posix(): _digest(path)
        for path in sorted(source.rglob("*.py"))
    }
    for path in (BASELINE_FILE, ZONES_PATH, ADJUSTMENTS_PATH):
        files[path.relative_to(SOURCE_ROOT).as_posix()] = _digest(path)
    files["data/model/awarded_results.json"] = _digest(awarded_results.PATH)
    if full:
        for path in (NEUTRAL_VENUES_PATH, REGISTRY_PATH):
            files[path.relative_to(SOURCE_ROOT).as_posix()] = _digest(path)
    options = {"data_readiness_sha256": _digest(readiness)} if readiness is not None else {}
    return dict(
        data_manifest_sha256=_digest(archive / "feed_manifest.json"),
        coverage_sha256=_digest(archive / "state/stats_coverage.json"),
        database_sha256=_digest(database),
        restored_state_sha256=sidecars(database),
        reconstruction_receipt_sha256=_digest(reconstruction),
        t157_selection_sha256=_digest(t157_selection),
        code_commit=subprocess.check_output(
            ["git", "-C", SOURCE_ROOT, "rev-parse", "HEAD"], text=True
        ).strip(),
        code_files_sha256=files,
        python_version=sys.version,
        packages={
            name: package_version(name) for name in ("numpy", "scipy", "pandas", "SQLAlchemy")
        },
        **options,
    )


def _verify_reconstruction(source, reconstruction, data_commit):
    receipt = json.loads(reconstruction.read_bytes())
    if (
        receipt["data_commit"] != data_commit
        or receipt["manifest_sha256"] != source["data_manifest_sha256"]
        or receipt["database"]["sha256"] != source["database_sha256"]
        or receipt["sidecars"].keys() != source["restored_state_sha256"].keys()
        or any(
            receipt["sidecars"][name]["sha256"] != digest
            for name, digest in source["restored_state_sha256"].items()
        )
    ):
        raise ValueError("T164 固定数据、恢复库或回执的提交号及哈希不一致")


def _read_confirmations(path, data_commit):
    if path is None:
        return None
    document = json.loads(path.read_bytes())
    if (
        not isinstance(document, dict)
        or document.keys() != {"data_commit", "confirmations"}
        or document["data_commit"] != data_commit
    ):
        raise ValueError("T182 数据前提核对回执与固定数据提交不一致")
    return document["confirmations"]


def _background(database, archive, manifest, dated=None):
    coverage = json.loads((archive / "state/stats_coverage.json").read_bytes())
    latest = max(
        (
            row["stats_progress"]
            for row in manifest["collection"].values()
            if isinstance(row, dict) and row.get("stats_progress")
        ),
        key=lambda row: utc(row["observed_utc"]),
    )
    current = latest["current"]
    names = {
        "statistics": "球队统计",
        "events": "事件",
        "lineups": "首发",
        "players": "球员",
    }
    counts = "、".join(f"{label} {current['collected'][key]:,} 场" for key, label in names.items())
    seasons = {2023, 2024, 2025}
    past = {}
    for row in coverage["rows"]:
        if row["season"] in seasons and row["phase"] == "history" and row["endpoint"] in names:
            past.setdefault(row["league"], {}).setdefault(row["endpoint"], {})[row["season"]] = {
                key: row[key] for key in ("expected", "valid", "unsupported")
            }

    def complete(years):
        return years.keys() == seasons and all(
            row["valid"] == row["expected"] and row["expected"] > 0 for row in years.values()
        )

    by_endpoint = {
        endpoint: sorted(
            name for name, fields in past.items() if complete(fields.get(endpoint, {}))
        )
        for endpoint in names
    }
    completed = "、".join(by_endpoint["statistics"]) or "无已核实赛事"
    qualified = "。".join(
        f"{label}已核齐赛事 {('、'.join(by_endpoint[key]) or '无')}"
        for key, label in names.items()
        if key != "statistics"
    )
    coverage_text = (
        f"固定归档的本赛季范围为 {current['fixtures']:,} 场，已有{counts}。"
        f"往年按 2023–2025 既有游标逐年核对，球队统计均有有效回执的赛事为 {completed}。"
        f"{qualified}。"
    )

    engine = _read_session(database)
    try:
        with engine.connect() as connection:
            delayed = connection.exec_driver_sql(
                "SELECT m.league, count(*) FROM matches m JOIN results r USING(match_id) "
                "WHERE m.kickoff_utc >= '2026-03-03T00:00:00' "
                "AND r.available_utc IS NOT NULL "
                "AND julianday(r.available_utc)-julianday(m.kickoff_utc) > 7 "
                "GROUP BY m.league ORDER BY count(*) DESC, m.league"
            ).all()
            jc_batch = connection.exec_driver_sql(
                "SELECT count(*) FROM matches m JOIN results r USING(match_id) "
                "WHERE m.source='jc' AND date(m.kickoff_utc, '+8 hours') >= '2026-09-01' "
                "AND date(m.kickoff_utc, '+8 hours') < '2026-11-01' "
                "AND date(r.available_utc, '+8 hours')='2026-11-01'"
            ).scalar_one()
    finally:
        engine.dispose()
    amount = sum(count for _, count in delayed)
    top = "、".join(f"{name} {count:,} 条" for name, count in delayed[:6])
    late = "回放到这些赛果真正可知之前无法使用它们，近况资料因此偏少。"
    if dated is not None:
        late = (
            "这样晚到的赛果和同场证明，回放里和补采的技术数据一样，按随后周一 12:00 UTC 可知计，"
            f"全库共改了 {sum(dated['results'].values()):,} 场赛果、{dated['proofs']:,} 条证明。"
        )
    text = (
        f"这份归档里，9、10 月的竞彩比赛有 {jc_batch:,} 条赛果到北京时间 11 月 1 日才可见。"
        f"从 2026-03-03 UTC 起至固定归档，赛果晚于开球七天以上才可见的共有 {amount:,} 条。"
        f"前几名为 {top or '无'}。{late}"
    )
    return dict(
        coverage_text=coverage_text,
        delay_text=text,
        progress=latest,
        historical_valid_by_league=past,
        delayed_rows=amount,
        delayed_by_league=dict(delayed),
        september_october_jc_rows_visible_nov1=jc_batch,
        **({} if dated is None else {"dated_late": dated}),
    )


SHARDS = ("selection-data", "ablation", "holdout")
PHASES = ("all", "select", "plan", *SHARDS)


def _slice(folds, first, count):
    if first < 1 or count < 1 or first + count - 1 > len(folds):
        raise ValueError(f"第 {first} 周起 {count} 周，超出可用的 {len(folds)} 周")
    return folds[first - 1 : first - 1 + count]


def trial_ranges(value, version):
    if not value:
        return None
    if version != "t164-v99" or not re.fullmatch(r"[1-9]\d*:[1-9]\d*,[1-9]\d*:[1-9]\d*", value):
        raise ValueError("试跑须用 t164-v99 和两段周数，如 1:3,9:3")
    return [list(map(int, item.split(":"))) for item in value.split(",")]


def run(
    database,
    archive,
    destination,
    *,
    data_commit,
    source_pr,
    t157_selection,
    reconstruction,
    version="t164-pre",
    as_of=None,
    workers=1,
    checkpoint=None,
    readiness=None,
    phase="all",
    locked=None,
    first_week=None,
    weeks=None,
    feature=None,
    strict=False,
    trial_weeks=None,
    parts=(),
    job_id=None,
):
    """Use one frozen static database and publish into a new directory atomically."""
    from zucai.predict.goal_pricing.t178_coefficients import render_coefficients
    from zucai.predict.goal_pricing.version_parameters import (
        VERSION,
        read_version_parameters,
        write_version_parameters,
    )

    started = monotonic()
    database, archive, t157_selection, reconstruction = (
        Path(path).resolve(strict=True)
        for path in (database, archive, t157_selection, reconstruction)
    )
    shard = phase in (*SHARDS, "plan")
    if phase not in PHASES or (strict and phase != "all"):
        raise ValueError("严格收尾不能与分段计算混用")
    if (strict or phase != "all") and checkpoint is None:
        raise ValueError("分段回放需要续跑目录")
    if (strict or shard) != (locked is not None):
        raise ValueError("按周计算和严格收尾须指定锁定目录")
    if phase in SHARDS and (first_week is None or weeks is None):
        raise ValueError("按周计算须指定起始周和周数")
    if phase not in SHARDS and (first_week is not None or weeks is not None):
        raise ValueError("指定周只用于拆开的三段")
    if (phase == "ablation") != (feature is not None) or (
        feature is not None and feature not in TEAM_ABLATIONS
    ):
        raise ValueError("去掉一样须指定四样之一")
    if parts and not (strict or phase in SHARDS):
        raise ValueError("只有严格收尾和分片续跑能合入各份")
    if not shard:
        destination = Path(destination).resolve()
        if destination.exists():
            raise FileExistsError("回放输出目录已存在，禁止覆盖")
    else:
        destination = Path(checkpoint).resolve()
    frozen = None
    if locked is not None:
        locked = Path(locked)
        frozen, frozen_sha = read_lock(locked)
    trial = trial_ranges(trial_weeks, version)
    if not re.fullmatch(r"[0-9a-f]{40}", data_commit) or not VERSION.fullmatch(version):
        raise ValueError("T164 需要数据的完整 Git 提交号及已知版本")
    if workers < 1:
        raise ValueError("并行周折数需大于零")
    full = version != "t164-pre"
    if not full and (strict or phase != "all"):
        raise ValueError("分段回放只用于完整版")
    if readiness is not None and not full:
        raise ValueError("数据前提回执只用于完整版回放")
    readiness = Path(readiness).resolve(strict=True) if readiness is not None else None
    snapshot_options = {"full": True, "readiness": readiness} if full else {}
    snapshot_args = database, archive, t157_selection, reconstruction
    source = _snapshot(*snapshot_args, **snapshot_options)
    _verify_reconstruction(source, reconstruction, data_commit)
    verified = check_injuries(database)
    LOG.info("伤停凭证已逐份核过，共 %d 份，数据库 SHA256 %s", verified, source["database_sha256"])
    if source["t157_selection_sha256"] != T157_SELECTION_SHA:
        raise ValueError("T157 配对配置与已批准的原选参 SHA 不符")
    manifest = json.loads((archive / "feed_manifest.json").read_bytes())
    if source["coverage_sha256"] != manifest["files"]["state/stats_coverage.json"]:
        raise ValueError("固定归档的技术进度 SHA 不符")
    archived_at = utc(manifest["created_utc"])
    end = archived_at if as_of is None else utc(as_of)
    if end > archived_at:
        raise ValueError("回放截止不能晚于固定归档")
    provenance = json.loads(t157_selection.read_bytes())
    t157 = T157Trial(**provenance["selected"]["t157-b"])
    corpus = load_corpus(database, with_absences=True, date_late=full)
    zones = read_league_zones()
    engine = _read_session(database)
    try:
        with Session(engine) as session:
            rounds = read_schedule_rounds(session)
    finally:
        engine.dispose()
    legacy_schedule = MotivationSchedule(corpus._fixtures, zones, rounds)
    schedule = (
        MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
        if full
        else (legacy_schedule)
    )
    metric_profile = FULL_METRIC_PROFILE if full else LEGACY_METRIC_PROFILE
    worker = Replay(
        corpus,
        database,
        schedule,
        zones,
        t157,
        metric_profile=metric_profile,
        legacy_schedule=legacy_schedule,
    )
    worker.trial_weeks = trial
    full_receipt = {}
    if full:
        neutral = worker.neutral_venues
        coverage = json.loads((archive / "state/stats_coverage.json").read_bytes())
        confirmations = _read_confirmations(readiness, data_commit)
        full_receipt["data_prerequisites"] = data_prerequisites(
            coverage,
            manifest["collection"],
            confirmations=confirmations,
            neutral_empty=not (neutral.editions or neutral.fixtures),
        )
        full_receipt["competition_coverage"] = schedule.competition_coverage(
            corpus._fixtures,
            direct_matches=(
                key
                for key, row in corpus._fixtures.items()
                if row["source"] == "apif" and key.startswith("apif:")
            ),
        )
    resume = (
        Checkpoint(
            Path(checkpoint),
            dict(
                **source,
                data_commit=data_commit,
                as_of=end.isoformat(),
                model_version=version,
                source_pr=source_pr,
                injury_receipts_verified=verified,
                trial_weeks=trial,
            ),
            strict=strict,
        )
        if checkpoint is not None
        else nullcontext()
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="goal-pricing-t164-", dir=destination.parent) as temporary:
        stage = Path(temporary) / "run"
        stage.mkdir()
        version_file = stage / f"goal_pricing_{version}.json"
        data_comparisons = None

        absence_audit = {}

        def verify_strength(parameters, trial):
            from zucai.predict.goal_pricing.t150_absences import audit_strength, player_errors

            begin = monotonic()
            absence_audit.update(audit_strength(worker, archive, end, parameters, trial))
            LOG.info("伤停力度复核 %.2f 秒", monotonic() - begin)
            absence_audit["review"] = player_errors(archive, database, coverage)

        def publish(choice, digest):
            nonlocal data_comparisons
            selected = choice["candidates"][choice["primary"]]
            parameters = read_parameters(choice["parameters"])
            trial = worker.trial_type(**selected)
            document = dict(
                schema_version=1,
                algorithm_family="goal-pricing",
                model_version=version,
                selected_configuration=selected,
                parameters=choice["parameters"],
                weights=worker.version_weights(parameters, trial),
                data_commit=data_commit,
                source_pr=source_pr,
                selection_sha256=digest,
            )
            if "metric_profile" in choice:
                document["metric_profile"] = choice["metric_profile"]
            write_version_parameters(version_file, document)
            if full:
                data_comparisons = worker.selection_data(parameters, trial, choice["base_trials"])

        with threadpool_limits(limits=1):
            # Fork the frozen read-only corpus once and share its unchanged pages.
            pool = (
                ProcessPoolExecutor(
                    max_workers=workers,
                    mp_context=get_context("fork"),
                    initializer=_init_worker,
                    initargs=(worker,),
                )
                if workers > 1
                else nullcontext()
            )
            with resume as worker.checkpoint, pool as worker.executor:
                saved = worker.checkpoint
                if saved:
                    saved.start(
                        worker,
                        end,
                        "finish" if strict else phase,
                        frozen_sha if frozen else None,
                        job_id,
                        parts,
                    )
                if shard:
                    result = worker.shard(phase, frozen, end, (first_week, weeks), feature)
                    if read_lock(locked)[1] != frozen_sha:
                        raise ValueError("分片期间选参文件已改变")
                    saved.record()
                else:
                    choice, digest, audit = freeze_then_replay(
                        worker,
                        stage,
                        end,
                        publish_version=publish,
                        verify_strength=verify_strength if full else None,
                        select_only=phase == "select",
                        locked=locked,
                    )
                    if saved:
                        saved.sealed(digest)
        if shard or phase == "select":
            if _snapshot(*snapshot_args, **snapshot_options) != source:
                raise ValueError("T164 离线回放期间的固定输入或可执行代码发生变化")
            if shard:
                return result
            stage.rename(destination)
            return None
        begin = monotonic()
        summary = summarize(
            stage / "predictions.jsonl", stage / "references.jsonl", primary=choice["primary"]
        )
        LOG.info("汇总及区间计算 %.2f 秒", monotonic() - begin)
        begin = monotonic()
        if full:
            if absence_audit["example"]["configuration"]["personnel_mode"] == "expected":
                from zucai.predict.goal_pricing.t150_lineup_report import replay_quality

                absence_audit["quality"] = replay_quality(
                    worker, end, stage / "predictions.jsonl", choice["primary"]
                )
            summary["absences"].update(absence_audit)
            summary["selection_data"] = data_comparisons
            full_receipt["selection_edges"] = choice["selection_edges"]
        _save(stage / "summary.json", summary)
        receipt = dict(
            **source,
            data_commit=data_commit,
            source_pr=source_pr,
            archived_utc=archived_at.isoformat(),
            as_of_utc=end.isoformat(),
            historical_technical_clock=TECHNICAL_CLOCK,
            selection_sha256=digest,
            version_sha256=_digest(version_file),
            holdout_start_utc=HOLDOUT_START.isoformat(),
            fresh_start_utc=FRESH_START.isoformat(),
            status="试跑"
            if trial
            else ("初步（数据没补全）" if version == "t164-pre" else "最终回放"),
            bet_allowed=False,
            data_background=_background(database, archive, manifest, corpus.dated_late),
            elapsed_seconds=monotonic() - started,
            workers=workers,
            audit=audit,
            artifacts_sha256={path.name: _digest(path) for path in sorted(stage.iterdir())},
            **full_receipt,
        )
        if "metric_profile" in choice:
            receipt["metric_profile"] = choice["metric_profile"]
        _save(stage / "manifest.json", receipt)
        config = read_version_parameters(version, path=version_file)
        report = render(summary, receipt) + render_coefficients(
            config.weights, metric_profile=config.metric_profile
        )
        (stage / "README.md").write_text(report, encoding="utf-8", newline="\n")
        (stage / "SHA256SUMS").write_text(
            "".join(f"{_digest(path)}  {path.name}\n" for path in sorted(stage.iterdir())),
            encoding="utf-8",
            newline="\n",
        )
        if _snapshot(*snapshot_args, **snapshot_options) != source:
            raise ValueError("T164 离线回放期间的固定输入或可执行代码发生变化")
        LOG.info("出报告 %.2f 秒", monotonic() - begin)
        if saved:
            saved.record()
        stage.rename(destination)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--phase", choices=("all", "select", *SHARDS), default="all")
    parser.add_argument("--locked", type=Path)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--part", type=Path, action="append", default=[])
    parser.add_argument("--first-week", type=int)
    parser.add_argument("--weeks", type=int)
    parser.add_argument("--feature", choices=TEAM_ABLATIONS)
    parser.add_argument("--trial-weeks", help="选参、对比两段的起始周:周数，如 1:3,9:3")
    parser.add_argument("--data-commit", required=True)
    parser.add_argument("--source-pr", required=True)
    parser.add_argument("--t157-selection", type=Path, required=True)
    parser.add_argument("--reconstruction", type=Path, required=True)
    parser.add_argument("--version", default="t164-pre")
    parser.add_argument("--as-of")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--data-readiness", type=Path, help="完整版的固定数据前提核对回执")
    args = parser.parse_args(argv)
    if not args.out and args.phase not in SHARDS:
        parser.error("选参和出报告须指定 --out")
    logging.basicConfig(level=logging.INFO)
    run(
        args.db,
        args.archive,
        args.out,
        data_commit=args.data_commit,
        source_pr=args.source_pr,
        t157_selection=args.t157_selection,
        reconstruction=args.reconstruction,
        version=args.version,
        as_of=args.as_of,
        workers=args.workers,
        checkpoint=args.checkpoint,
        readiness=args.data_readiness,
        phase=args.phase,
        locked=args.locked,
        strict=args.strict,
        parts=args.part,
        first_week=args.first_week,
        weeks=args.weeks,
        feature=args.feature,
        trial_weeks=args.trial_weeks,
    )


if __name__ == "__main__":
    main()
