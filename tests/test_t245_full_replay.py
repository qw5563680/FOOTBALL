"""The complete t164_replay.run, formal profile, on the small offline library."""

import gc
import json
import sys
from copy import deepcopy
from hashlib import sha256
from weakref import ref

import pytest
from sqlalchemy import inspect, select

from test_injuries_storage import injury_database as injury_database
from test_t212_cache_order import archive as archive
from zucai.db import get_engine, session_scope
from zucai.models import MatchStat
from zucai.predict.base import utc
from zucai.predict.goal_pricing import t150_absences, t164_replay
from zucai.predict.goal_pricing.t263_transfers import list_files
from zucai.stats_audit import audit_files

VERSION = "t164-v99"
DATA_COMMIT = "a" * 40
WINDOWS = dict(
    SELECTION_START=utc("2024-09-16T00:00Z"),
    HOLDOUT_START=utc("2024-10-01T00:00Z"),
    FRESH_START=utc("2024-10-07T00:00Z"),
)
DATA = (
    "predictions.jsonl",
    "references.jsonl",
    "coefficients.jsonl",
    "selection.json",
    "selection.sha256",
    "t164-base.json",
    f"goal_pricing_{VERSION}.json",
    "summary.json",
)


def _digest(path):
    return sha256(path.read_bytes()).hexdigest()


def _save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _frozen():
    def side(name, players):
        records = [
            dict(match_id="fd:target", side=name, player_name=f"缺{key}", player_id=str(key))
            | dict(status="确定缺阵", reason="伤", source="apif", source_date=None, run_id="1-1")
            | dict(evidence=dict(raw_location="x", raw_sha256="0" * 64))
            | dict(collected_utc="2024-09-10T09:00:00+00:00")
            for key in players
        ]
        return dict(
            status="已列出",
            reason_code=None,
            missing_n=len(records),
            questionable_n=0,
            records=records,
        )

    return {"fd:target": dict(home=side("home", (10, 12)), away=side("away", (51,)))}


def _add_ablated_metrics(database):
    """Give every side with stored statistics the four metrics that the replay leaves out."""
    engine = get_engine(database)
    with session_scope(engine) as session:
        kept = {(row.match_id, row.side): row for row in session.scalars(select(MatchStat))}
        fields = [column.key for column in inspect(MatchStat).columns if column.key != "id"]
        for number, ((_, side), row) in enumerate(sorted(kept.items()), 1):
            for offset, key in enumerate(t164_replay.TEAM_ABLATIONS, 1):
                value = float(number * offset % 7)
                changes = dict(stat_key=key, record_key=f"{side}:{key}", unit="count")
                values = {name: getattr(row, name) for name in fields} | changes
                session.add(MatchStat(**values | dict(raw_value=value, value=value)))
    engine.dispose()


def _windows(monkeypatch, dates):
    loaded = [
        module
        for name, module in list(sys.modules.items())
        if name.startswith("zucai.predict.goal_pricing.t1") and module is not None
    ]
    for name, start in dates.items():
        for module in loaded:
            if hasattr(module, name):
                monkeypatch.setattr(module, name, start)


@pytest.fixture
def inputs(archive, tmp_path, monkeypatch):
    """Everything replaced here belongs to the sample. The program itself stays untouched."""
    from test_t263_transfers import write_transfers

    _add_ablated_metrics(archive)
    _windows(monkeypatch, WINDOWS)
    monkeypatch.setattr(t150_absences, "EXAMPLE", "fd:target")
    monkeypatch.setattr(
        t150_absences, "read_example", lambda _: (utc("2024-09-10T11:00Z"), _frozen())
    )
    # The sample has too few rows for a strength above zero. Record the verdict, never relax it.
    verdicts = []

    def verdict(latest, sample, *, real=t150_absences.check_strength):
        try:
            real(latest, sample)
        except ValueError as error:
            verdicts.append(str(error))

    monkeypatch.setattr(t150_absences, "check_strength", verdict)

    source = tmp_path / "archive"
    count = dict.fromkeys(("statistics", "events", "lineups", "players"), 0)
    part = dict(fixtures=0, collected=count, pending=0, review_pending_by_endpoint=count)
    progress = dict(observed_utc="2024-10-14T00:00:00Z", current=part, history=part)
    coverage = source / "state/stats_coverage.json"
    _save(coverage, dict(rows=[], fixture_progress=progress, direct_unknown_period=count))
    _save(
        source / "feed_manifest.json",
        dict(
            created_utc="2024-10-14T00:00:00Z",
            files={"state/stats_coverage.json": _digest(coverage)},
            collection=dict(stats=dict(stats_progress=progress)),
        ),
    )
    trial = dict(variant="t157-b", shrinkage=10, opponent_adjusted=False, motivation=0)
    selection = tmp_path / "t157-selection.json"
    _save(selection, dict(selected={"t157-b": trial}))
    monkeypatch.setattr(t164_replay, "T157_SELECTION_SHA", _digest(selection))

    base = archive.parent
    write_transfers(base)
    ingest = base / "state/audit/stats_ingest_audit.csv"
    sidecars = (
        base / "state/stats_rows_manifest.json",
        base / "state/audit/injuries_ingest_audit.csv",
        *(audit_files(ingest) or [ingest]),
        *list_files(base),
    )
    receipt = tmp_path / "reconstruction.json"
    _save(
        receipt,
        dict(
            data_commit=DATA_COMMIT,
            manifest_sha256=_digest(source / "feed_manifest.json"),
            database=dict(sha256=_digest(archive)),
            sidecars={
                path.relative_to(base).as_posix(): dict(sha256=_digest(path)) for path in sidecars
            },
        ),
    )

    def replay(name, **options):
        out = tmp_path / name
        t164_replay.run(
            archive,
            source,
            out,
            data_commit=DATA_COMMIT,
            source_pr="T245",
            t157_selection=selection,
            reconstruction=receipt,
            version=VERSION,
            **options,
        )
        return out

    replay.verdicts = verdicts
    return replay


def _rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_full_replay_writes_every_product_and_repeats_byte_for_byte(inputs, tmp_path):
    first, second = inputs("first"), inputs("second")
    assert {path.name for path in first.iterdir()} == {
        *DATA,
        "manifest.json",
        "README.md",
        "SHA256SUMS",
    }
    assert {name: _digest(first / name) for name in DATA} == {
        name: _digest(second / name) for name in DATA
    }
    receipts = [json.loads((path / "manifest.json").read_bytes()) for path in (first, second)]
    for receipt in receipts:
        assert receipt.pop("elapsed_seconds") > 0
    assert receipts[0] == receipts[1]
    reports = [(path / "README.md").read_text(encoding="utf-8") for path in (first, second)]
    kept = [[x for x in text.splitlines() if "实际耗时" not in x] for text in reports]
    assert kept[0] == kept[1] and len(kept[0]) + 1 == len(reports[0].splitlines())
    windows = json.loads((first / "summary.json").read_bytes())["blocks"]
    assert all(windows[name]["n"] for name in ("holdout", "fresh"))
    # The real gate must still speak on this sample: nothing above relaxed it.
    assert len(inputs.verdicts) == 2 and all("力度" in text for text in inputs.verdicts)


def test_checkpoint_keeps_the_values_of_an_uninterrupted_replay(inputs, tmp_path):
    whole = inputs("whole")
    saved = tmp_path / "saved"
    fresh, resumed = inputs("fresh", checkpoint=saved), inputs("resumed", checkpoint=saved)
    _identical(fresh, resumed)
    for out in (fresh, resumed):
        for name in DATA:
            if name == "predictions.jsonl":
                assert _rows(out / name) == _rows(whole / name)
            else:
                assert (out / name).read_bytes() == (whole / name).read_bytes(), name
    # The spot checks read a finished week from its file, where number keys have become text.
    audits = [
        json.loads((out / "manifest.json").read_bytes())["audit"] for out in (whole, fresh, resumed)
    ]
    assert audits[0] == audits[1] == audits[2] and audits[0]["checked"]
    assert not audits[0]["truncation_mismatches"] + audits[0]["outcome_mismatches"]


def test_comparison_holds_one_set_of_fits_and_one_copy_at_a_time(inputs, monkeypatch):
    from types import SimpleNamespace

    prepare, compare = t164_replay.Replay._new_fold, t164_replay.Replay.compare
    folds, alive, held, copies, left, trims = [], [], [], [], [], []
    system = SimpleNamespace(malloc_trim=trims.append)

    def comparing(self, *arguments):
        # Selection is over. Only the folds and fits of the comparison count below.
        folds.clear(), alive.clear(), held.clear(), copies.clear(), left.clear()
        return compare(self, *arguments)

    def former(*arguments, build=t164_replay.T157Fold, **options):
        fold = build(*arguments, **options)
        folds.append(ref(fold.form))
        return fold

    def counted(self, cutoff, parameters, **options):
        if "corpus" in options:
            results = options["corpus"]._results
            later = results.loc[results.kickoff_utc >= cutoff, "home_goals"]
            copies.append((dict(options["cache"]), sorted(set(later))))
            stores = [self.component_cache, self.feature_cache, self.legacy_feature_cache]
            if "players" in options:  # The other copy reads, and fills, the shared history.
                history = self._player_history()
                stores += [history._match_cache, history._revision_clocks]
            left.append((len(held), sum(map(len, stores))))
        fold = prepare(self, cutoff, parameters, **options)
        folds.append(ref(fold.technical))
        alive.append(sum(item() is not None for item in folds))
        if "corpus" not in options:
            held.append(
                {key[2] for cache in (self.component_cache, self.feature_cache) for key in cache}
            )
        return fold

    monkeypatch.setattr(t164_replay.Replay, "compare", comparing)
    monkeypatch.setattr(t164_replay.Replay, "_new_fold", counted)
    monkeypatch.setattr(t164_replay, "T157Fold", former)
    monkeypatch.setattr(t164_replay, "ctypes", SimpleNamespace(CDLL=lambda _: system))
    # The recent form of a fold is a reference cycle through its own lru_cache.
    # Only a collection that the program asks for may free it here.
    gc.disable()
    try:
        inputs("counted")
    finally:
        gc.enable()
    # The week itself is gone before its two rebuilt copies are made, one after the other.
    assert max(alive) == 1
    assert all(len(names) == 1 for names in held)
    # Every feature goes through all weeks before the next one starts.
    order = [names for names in (tuple(*names) for names in held) if names]
    assert order == [(name,) for name in t164_replay.TEAM_ABLATIONS for _ in range(2)]
    # Both copies start from nothing remembered: one without later scores, one with wrong ones.
    assert copies == [({}, []), ({}, [7])] * 2
    # They wait for the last week, and by then the folds they check have left nothing behind.
    assert left == [(len(held), 0)] * 4
    # What they held goes back to the system before the first copy and before the second.
    assert trims == ([0] * 4 if sys.platform == "linux" else [])


def test_each_ablation_equals_a_fold_prepared_on_its_own(inputs, monkeypatch):
    # Goals alone would win on this sample, and then no team metric is read at all.
    def both(trial_type, score, *, axes, real=t164_replay.tune_trials):
        axes = [(key, ("both",) if key == "form_mode" else choices) for key, choices in axes]
        return real(trial_type, score, axes=tuple(axes))

    monkeypatch.setattr(t164_replay, "tune_trials", both)
    shared, own = t164_replay.Replay._ablation_week, {}

    def alone(self, week, parameters, trial, feature):
        cutoff, batch = week
        options = dict(corpus=self.corpus, cache={}, excluded_team_features=(feature,))
        fold = self._new_fold(cutoff, parameters, **options)
        expected = fold.fold.probabilities(trial, fold.targets(batch))
        scored = shared(self, week, parameters, trial, feature)
        for index, (row, item, other) in enumerate(zip(batch, scored, expected, strict=True)):
            assert t164_replay._json(item) == t164_replay._json(other)
            # A week of this sample repeats one pairing. Mark each match to see where it lands.
            item["had"]["h"] -= index * 1e-6
            item["had"]["a"] += index * 1e-6
            own[row["match_id"], f"team_without_{feature}"] = json.loads(t164_replay._json(item))
        return scored

    monkeypatch.setattr(t164_replay.Replay, "_ablation_week", alone)
    out = inputs("shared")
    names = [f"team_without_{feature}" for feature in t164_replay.TEAM_ABLATIONS]
    kept = {
        (row["match_id"], name): row["predictions"][name]["probabilities"]
        for row in _rows(out / "predictions.jsonl")
        for name in names
    }
    assert kept == own
    # The sample tells all four apart, so a mixed-up column cannot pass unnoticed.
    columns = [[item for (_, name), item in kept.items() if name == wanted] for wanted in names]
    assert all(a != b for i, a in enumerate(columns) for b in columns[:i])


def test_audit_still_reports_what_either_copy_disagrees_with(inputs, monkeypatch):
    verify = t164_replay.Replay._verify_fold
    changed = []

    def tampered(self, cutoff, batch, params, variants, observed, sample, audit):
        index, name = sample[0], sorted(variants)[-1]
        row = deepcopy(observed[name][index])
        observed = dict(observed, **{name: [*observed[name]]})
        observed[name][index] = row
        if not changed:
            # A probability alone concerns the truncated copy.
            row["expected_home_goals"] += 1e-9
        else:
            # An input concerns both copies.
            t164_replay._inputs(row)["absence"]["home"]["known"] = "改过"
        changed.append([batch[index]["match_id"], name])
        return verify(self, cutoff, batch, params, variants, observed, sample, audit)

    monkeypatch.setattr(t164_replay.Replay, "_verify_fold", tampered)
    monkeypatch.setattr(t164_replay, "future_rows_used", lambda *_: 1)
    monkeypatch.setattr(t164_replay, "_full_target_future_use", lambda *_: 10)
    audit = json.loads((inputs("tampered") / "manifest.json").read_bytes())["audit"]
    assert len(changed) == 2 and audit["checked"] == len(audit["sample"]) > 2
    assert audit["truncation_mismatches"] == changed
    assert audit["outcome_mismatches"] == changed[1:]
    # The week itself and both of its copies, in both weeks.
    assert audit["used_after_cutoff"] == 2 * 3 * (1 + 10)


def _identical(left, right):
    for name in DATA:
        assert _digest(left / name) == _digest(right / name), name
    manifests = [json.loads((p / "manifest.json").read_bytes()) for p in (left, right)]
    for item in manifests:
        item.pop("elapsed_seconds")
    assert manifests[0] == manifests[1]
    reports = [
        [
            line
            for line in (p / "README.md").read_bytes().splitlines()
            if "实际耗时".encode() not in line
        ]
        for p in (left, right)
    ]
    assert reports[0] == reports[1]


def test_relay_then_three_plus_four_plus_three_parts(inputs, monkeypatch, tmp_path):
    # Three real folds on either side of the seal. No fit, prediction or audit is mocked.
    _windows(
        monkeypatch,
        dict(SELECTION_START=utc("2024-09-02T00:00Z"), HOLDOUT_START=utc("2024-09-23T00:00Z")),
    )
    opts = dict(trial_weeks="1:3,1:3")
    whole = inputs("whole", checkpoint=tmp_path / "direct", **opts)
    saved = tmp_path / "relay"
    with monkeypatch.context() as m:
        original = t164_replay.Replay._base_week
        seen = []

        def stop(worker, week, params):
            seen.append(week[0])
            if len(seen) == 2:
                raise TimeoutError
            return original(worker, week, params)

        m.setattr(t164_replay.Replay, "_base_week", stop)
        with pytest.raises(TimeoutError):
            inputs("locked", checkpoint=saved, phase="select", **opts)
    assert not (tmp_path / "locked").exists()
    with monkeypatch.context() as m:

        def forbidden(*args, **kwargs):
            pytest.fail("选参提前开了留出或定系数")

        m.setattr(t164_replay.Replay, "version_weights", forbidden)
        m.setattr(t164_replay.Replay, "compare", forbidden)
        locked = inputs("locked", checkpoint=saved, phase="select", **opts)
    assert {p.name for p in locked.iterdir()} == set(t164_replay.LOCK_FILES)
    original = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in locked.iterdir()}
    assert all(_digest(whole / k) == _digest(locked / k) for k in original)
    parts = []
    for stage, keys in [
        ("selection-data", range(1, 4)),
        ("ablation", t164_replay.TEAM_ABLATIONS),
        ("holdout", range(1, 4)),
    ]:
        for key in keys:
            part = tmp_path / f"{stage}-{key}"
            args = (
                dict(first_week=key, weeks=1)
                if isinstance(key, int)
                else dict(first_week=1, weeks=3, feature=key)
            )
            inputs("unused", phase=stage, locked=locked, checkpoint=part, **args, **opts)
            parts.append(part)
    assert len(inputs.verdicts) == 2
    assert not (tmp_path / "unused").exists()
    # All weeks are present. A shard without its own receipt still cannot be accepted.
    receipt = next((parts[0] / "receipts").glob("*.json"))
    raw = receipt.read_bytes()
    receipt.unlink()
    with pytest.raises(ValueError, match="selection-data-1.*缺少小回执"):
        inputs("bad", checkpoint=saved, parts=parts, strict=True, locked=locked, **opts)
    receipt.write_bytes(raw)
    with monkeypatch.context() as m:
        m.setattr(t164_replay.Replay, "_measure_weeks", lambda *a: pytest.fail("收尾现算"))
        joined = inputs(
            "joined", checkpoint=saved, parts=parts + [parts[0]], strict=True, locked=locked, **opts
        )
    _identical(whole, joined)
    assert json.loads((joined / "manifest.json").read_bytes())["status"] == "试跑"
    assert original == {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in locked.iterdir()}
    receipts = [json.loads(p.read_bytes()) for p in (saved / "receipts").glob("*.json")]
    assert len(receipts) == 13
    for receipt in receipts:
        assert receipt["visible"] == receipts[0]["visible"]
        assert all(receipt["visible"].values())
        assert receipt["selection_sha256"] == _digest(locked / "selection.json")
        assert receipt["input_sha256"] == _digest(saved / "input.json")
        assert (
            receipt["cpu"]
            and receipt["process_peak_bytes"] > 0
            and receipt["disk_min_free_bytes"] > 0
        )
        assert all(w["seconds"] >= 0 for w in receipt["weeks"])
        if receipt["phase"] == "finish":
            assert all(w["cached"] for w in receipt["weeks"])
    assert any(w["cached"] for r in receipts if r["phase"] == "select" for w in r["weeks"])
    # Damage one item at a time in the now complete set, keeping the lock immutable.
    for method, label in t164_replay.STAGES.items():
        file = next((saved / method).glob("*/*.json"))
        raw = file.read_bytes()
        file.unlink()
        with pytest.raises(ValueError, match=label + ".*周 2024"):
            inputs("bad", checkpoint=saved, locked=locked, strict=True, **opts)
        file.write_bytes(raw)
    file = next((saved / "_base_week").glob("*/*.json"))
    scores = json.loads(file.read_bytes())
    scores[0] += 1e-8
    _save(file, scores)
    with pytest.raises(ValueError, match="得分"):
        inputs("bad", checkpoint=saved, locked=locked, strict=True, **opts)


@pytest.mark.parametrize("damage", ["missing", "size", "digest"])
def test_receipts_fail_before_loading_data_even_with_a_transported_db(
    inputs, archive, damage, monkeypatch
):
    root = archive.parent
    [path] = (root / "state/injuries_captures").glob("*.json.gz")
    raw = path.read_bytes()
    if damage == "missing":
        path.unlink()
    elif damage == "size":
        path.write_bytes(raw + b" ")
    else:
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    monkeypatch.setattr(
        t164_replay, "load_corpus", lambda *_a, **_kw: pytest.fail("凭证未核就读库")
    )
    with pytest.raises(ValueError, match=path.name):
        inputs("forbidden", checkpoint=root / "cp", phase="select")


def test_missing_or_changed_lock_cannot_begin_a_week(inputs, tmp_path, monkeypatch):
    lock = tmp_path / "locked"
    _save(lock / "selection.json", {})
    args = dict(locked=lock, phase="holdout", checkpoint=tmp_path / "cp", first_week=1, weeks=1)
    monkeypatch.setattr(t164_replay, "load_corpus", lambda *_a, **_kw: pytest.fail("验锁前读库"))
    with pytest.raises(FileNotFoundError, match="selection.sha256"):
        inputs("unused", **args)
    (lock / "selection.sha256").write_bytes(b"wrong")
    with pytest.raises(ValueError, match="selection.json SHA"):
        inputs("unused", **args)


def test_census_input_and_duplicate_files_are_checked(tmp_path):
    part = tmp_path / "part"
    file = part / "_holdout_week" / ("c" * 64) / ("d" * 64 + ".json")
    row = dict(
        visible=dict(matches=2, absence_sides=4, player_rows=7),
        input_sha256="a",
        selection_sha256="b",
    )
    source = dict(injury_receipts_verified=1)
    _save(file, [1.125])
    _save(part / "input.json", {})
    receipt = part / "receipts" / "test.json"
    _save(receipt, row)
    with t164_replay.Checkpoint(tmp_path / "all", source) as cp:
        cp.report = row
        cp.receipt = cp.directory / "receipts/new.json"
        cp.receipt.parent.mkdir()
        with pytest.raises(ValueError, match="已改变"):
            cp.merge(part)
        (part / "input.json").write_bytes(t164_replay._json(source))
        for key in ("input_sha256", "selection_sha256", *row["visible"]):
            changed = deepcopy(row)
            if key in row:
                changed[key] = "different"
            else:
                changed["visible"][key] += 1
            _save(receipt, changed)
            with pytest.raises(ValueError, match="小回执"):
                cp.merge(part)
        _save(receipt, row)
        cp.merge(part)
        cp.merge(part)
        file.write_bytes(file.read_bytes() + b" ")
        with pytest.raises(ValueError, match="留出.*同一周.*" + file.name):
            cp.merge(part)


def test_ranges_and_fingerprint_do_not_mix_with_a_full_replay(inputs, tmp_path, monkeypatch):
    def interrupt(worker):
        raise TimeoutError

    monkeypatch.setattr(t164_replay.Replay, "prepare_technical", interrupt)
    for a, b in [(None, "1:1,2:1"), ("1:1,2:1", None)]:
        cp = tmp_path / ("real" if a is None else "trial")
        with pytest.raises(TimeoutError):
            inputs("ignored", checkpoint=cp, phase="select", trial_weeks=a)
        with pytest.raises(ValueError, match="已改变"):
            inputs("ignored", checkpoint=cp, phase="select", trial_weeks=b)
        document = json.loads((cp / "input.json").read_bytes())
        assert document["injury_receipts_verified"] == 1
        assert bool(document["trial_weeks"]) == bool(a)
    with pytest.raises(ValueError, match="t164-v99"):
        t164_replay.trial_ranges("1:1,2:1", "t164-v1")


def test_global_sample_before_slicing_and_identity_ablations(monkeypatch):
    from types import SimpleNamespace

    import numpy as np

    from zucai.predict.goal_pricing.t164_model import Trial

    rows = [
        dict(match_id=f"jc:{i}", kickoff_utc=utc(f"2024-10-{1 + i // 80 * 7:02}T12:00Z"))
        for i in range(240)
    ]
    monkeypatch.setattr(t164_replay, "HOLDOUT_START", utc("2024-10-01T00:00Z"))
    worker = object.__new__(t164_replay.Replay)
    worker.corpus = SimpleNamespace(matches=lambda *_: rows, first_team_technical_utc=None)
    worker.metric_profile = t164_replay.LEGACY_METRIC_PROFILE
    worker.trial_type = Trial
    worker.trial_weeks = None
    args = dict(
        variant="t164-a",
        shrinkage=10,
        opponent_adjusted=False,
        motivation=0,
        form_mode="both",
        personnel_mode="count",
        regularization=10,
    )
    choice = dict(parameters={}, candidates={"t164-a": args}, primary="t164-a")
    seen, checks = [], []

    def collect(method, folds, *args):
        if method == "_ablation_week":
            assert not folds
        elif method == "_holdout_week":
            return [
                ([dict(predictions={"t164-a": row["match_id"]}) for row in week], [], {})
                for _, week, _ in folds
            ]
        else:
            # A check gets its own matches, each with what the finished week says about it.
            checks.append(len(folds))
            for _, week, sample, given in folds:
                seen.extend(week[i]["match_id"] for i in sample)
                kept = {i: item for i, item in enumerate(given["t164-a"]) if item is not None}
                assert kept == {i: week[i]["match_id"] for i in sample}
        return ()

    worker._weeks = collect
    end = utc("2024-10-20T00:00Z")
    for number in (1, 2, 3):
        worker.shard("holdout", choice, end, (number, 1), None)
    expected = sorted(np.random.default_rng(164).choice(240, size=200, replace=False))
    assert seen == [rows[key]["match_id"] for key in expected] and checks == [1, 1, 1]
    # Two whole folds are rebuilt only for a week with a sampled match.
    monkeypatch.setattr(t164_replay, "AUDIT_SIZE", 1)
    for number in (1, 2, 3):
        worker.shard("holdout", choice, end, (number, 1), None)
    assert sorted(checks[3:]) == [0, 0, 1]
    worker.shard("ablation", choice, end, (1, 3), "saves")
    worker.trial_weeks = [[1, 1], [2, 1]]
    assert worker.fixtures(t164_replay.HOLDOUT_START, end) == rows[80:160]


def test_exact_receipt_for_an_existing_database(inputs, archive, tmp_path):
    from zucai.predict.goal_pricing.t245_restore import write_reconstruction

    a, b = tmp_path / "one", tmp_path / "two"
    for path in (a, b):
        write_reconstruction(archive, tmp_path / "archive", DATA_COMMIT, path)
    assert a.read_bytes() == b.read_bytes()
    assert str(tmp_path).encode() not in a.read_bytes()
    (tmp_path / "reconstruction.json").write_bytes(a.read_bytes())
    archive.write_bytes(archive.read_bytes() + b"x")
    with pytest.raises(ValueError, match="哈希不一致"):
        inputs("bad")
