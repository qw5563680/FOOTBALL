"""Freeze the same offline roster in processes with different hash seeds."""

import json
import os
import subprocess
import sys
from pathlib import Path

from test_t112_digest_absences import BATCH, GENERATED, MATCH_ID, RUN, _reader


def test_apif_evidence_order_is_independent_of_hash_seed():
    inputs = dict(batch=BATCH, run_id=RUN, matches={MATCH_ID: _reader()}, generated_utc=GENERATED)
    freeze = """
import json
import sys
from zucai.absences import make_apif_document

document = make_apif_document(**json.load(sys.stdin))
sys.stdout.buffer.write(json.dumps(document, ensure_ascii=False).encode())
"""
    documents = [
        subprocess.check_output(
            [sys.executable, "-c", freeze],
            cwd=Path(__file__).resolve().parents[1] / "src",
            env={**os.environ, "PYTHONHASHSEED": seed},
            input=json.dumps(inputs).encode(),
        )
        for seed in ("0", "1")
    ]
    assert documents[0] == documents[1]
    records = json.loads(documents[0])["matches"][MATCH_ID]["home"]["records"]
    assert list(records[0]["evidence"]) == ["raw_location", "raw_sha256"]
