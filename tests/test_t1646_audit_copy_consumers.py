"""Offline snapshot and trial readers retain numbered technical audit receipts."""

import hashlib
import json
import sqlite3

import pytest

from sfc_publication_support import git
from zucai import identity_trial
from zucai.cloud_predict import _goal_pricing_technical_source
from zucai.predict.experiments.injury_command import _input_hashes
from zucai.predict.goal_pricing.t263_transfers import MANIFEST
from zucai.predict.goal_pricing.technical import TechnicalRestoreError
from zucai.stats_archive import ROWS_MANIFEST

AUDIT = "state/audit/stats_ingest_audit.csv"
SHARDS = (
    "state/audit/stats_ingest_audit/000001.csv",
    "state/audit/stats_ingest_audit/000002.csv",
)


def _write(root, relative, body):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path


@pytest.mark.parametrize("tampered", [False, True])
def test_prediction_reopens_numbered_receipts_from_its_frozen_commit(tmp_path, tampered):
    archive = tmp_path / "archive"
    payloads = {
        ROWS_MANIFEST: b"{}\n",
        SHARDS[0]: b"record_key\nfirst\n",
        SHARDS[1]: b"record_key\nsecond\n",
        MANIFEST: b'{"shards": {}}\n',
        "state/audit/stats_ingest_audit/000000.csv": b"not a numbered audit\n",
    }
    for key, body in payloads.items():
        _write(archive, key, body)
    files = {key: hashlib.sha256(body).hexdigest() for key, body in payloads.items()}
    if tampered:
        files[SHARDS[1]] = "0" * 64
    feed = json.dumps({"files": files}).encode()
    _write(archive, "feed_manifest.json", feed)
    git(archive, "init", "-b", "main")
    git(archive, "config", "user.name", "Offline fixture")
    git(archive, "config", "user.email", "offline@example.invalid")
    git(archive, "add", ".")
    git(archive, "commit", "-m", "Frozen numbered audit fixture")
    run = {
        "feed_snapshot": {"commit": git(archive, "rev-parse", "HEAD")},
        "feed_manifest_sha256": hashlib.sha256(feed).hexdigest(),
    }
    # Neither legacy nor numbered current files can stand in for pinned evidence.
    for key in payloads:
        (archive / key).unlink()
    restored = tmp_path / "restored"
    if tampered:
        with pytest.raises(TechnicalRestoreError, match="哈希不符"):
            _goal_pricing_technical_source(archive, run, restored, restore=True)
    else:
        _goal_pricing_technical_source(archive, run, restored, restore=True)
        assert {(restored / key).read_bytes() for key in SHARDS} == {
            payloads[key] for key in SHARDS
        }
        assert (restored / MANIFEST).read_bytes() == payloads[MANIFEST]
        assert not (restored / AUDIT).exists()
        assert not (restored / "state/audit/stats_ingest_audit/000000.csv").exists()


@pytest.mark.parametrize("legacy", [False, True])
def test_identity_restore_trial_copies_all_receipt_parts(tmp_path, monkeypatch, legacy):
    database = tmp_path / "source" / "feeds.db"
    database.parent.mkdir()
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE marker (value INTEGER)")
        db.execute("INSERT INTO marker VALUES (1)")
    payloads = {key: f"receipt-{index}\n".encode() for index, key in enumerate(SHARDS)}
    if legacy:
        payloads[AUDIT] = b"original immutable receipt\n"
    for key, body in payloads.items():
        _write(database.parent, key, body)
    checked = []

    def restore(scratch, **kwargs):
        checked.append(scratch)
        assert kwargs["release"] is None
        assert {key: (scratch.parent / key).read_bytes() for key in payloads} == payloads
        assert (scratch.parent / AUDIT).exists() == legacy
        with sqlite3.connect(scratch) as db:
            assert db.execute("SELECT value FROM marker").fetchone() == (1,)

    monkeypatch.setattr(identity_trial, "restore_rows", restore)
    before = database.read_bytes()
    identity_trial.verify_merge_restore(
        database,
        {"version": 2, "row_shards": [], "counts": {"apif_fixture_index": 0}},
    )
    assert len(checked) == 1
    assert database.read_bytes() == before
    assert {key: (database.parent / key).read_bytes() for key in payloads} == payloads


def test_injury_experiment_hashes_numbered_only_receipts(tmp_path):
    database = _write(tmp_path, "feeds.db", b"static input database")
    _write(tmp_path, SHARDS[0], b"first receipt\n")
    _write(tmp_path, SHARDS[1], b"second receipt\n")
    before = _input_hashes(database)
    assert AUDIT not in before
    assert set(before) == {"feeds.db", *SHARDS}
    _write(tmp_path, SHARDS[1], b"changed second receipt\n")
    after = _input_hashes(database)
    assert before[SHARDS[0]] == after[SHARDS[0]]
    assert before[SHARDS[1]] != after[SHARDS[1]]
