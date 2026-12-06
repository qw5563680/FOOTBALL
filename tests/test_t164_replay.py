import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from zucai.predict.goal_pricing.t164_replay import freeze_then_replay
from zucai.predict.goal_pricing.t164_selection import FRESH_START, HOLDOUT_START, SELECTION_START


@dataclass(frozen=True)
class Trial:
    variant: str
    shrinkage: int
    opponent_adjusted: bool
    motivation: int
    form_mode: str
    personnel_mode: str
    regularization: float


def _fixture(mid, kickoff):
    return dict(match_id=mid, kickoff_utc=kickoff)


def test_holdout_and_fresh_are_opened_only_after_selection_hash_is_written(tmp_path):
    observed = []

    class Replay:
        trial_type = Trial

        def fixtures(self, start, end):
            if start == SELECTION_START:
                assert end == HOLDOUT_START
                assert not (tmp_path / "selection.json").exists()
                return [_fixture("selection", start + timedelta(days=1))]
            assert start == HOLDOUT_START
            manifest = tmp_path / "selection.json"
            assert manifest.exists()
            receipt = tmp_path / "selection.sha256"
            assert hashlib.sha256(manifest.read_bytes()).hexdigest() in receipt.read_text()
            return [_fixture("heldout", start), _fixture("fresh", FRESH_START)]

        def score_base(self, folds, candidates):
            assert all(row["match_id"] == "selection" for _, rows in folds for row in rows)
            return [3.1] * len(candidates)

        def score_candidates(self, folds, parameters, candidates):
            assert all(row["match_id"] == "selection" for _, rows in folds for row in rows)
            return [3.2 if c.variant == "t164-a" else 3.1 for c in candidates]

        def compare(self, folds, parameters, variants, primary, directory):
            assert primary == "t164-b"
            assert set(variants) == {"t164-a", "t164-b"}
            assert (directory / "t164-base.json").is_file()
            observed.extend(row["match_id"] for _, batch in folds for row in batch)
            return {}

    selected, digest, _ = freeze_then_replay(Replay(), tmp_path, datetime(2026, 12, 6, tzinfo=UTC))
    assert observed == ["heldout", "fresh"]
    assert selected["primary"] == "t164-b"
    assert digest in (tmp_path / "selection.sha256").read_text()


def test_rejects_selection_input_outside_approved_window(tmp_path):
    class Replay:
        def fixtures(self, *_):
            return [_fixture("contaminated", HOLDOUT_START)]

    with pytest.raises(ValueError, match="超出"):
        freeze_then_replay(Replay(), tmp_path, datetime(2026, 12, 6, tzinfo=UTC))
    assert not (tmp_path / "selection.json").exists()
