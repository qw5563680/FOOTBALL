"""Cutoff-relative result visibility from the offline source-arrival fixture."""

import json
from pathlib import Path

import pandas as pd
import pytest

from zucai.predict.pooled import evaluation_history, select_training_history

ROOT = Path(__file__).parents[1]
FIXTURE = json.loads((ROOT / "data/fixtures/t63/source-latency.json").read_text())
KICKOFF = pd.Timestamp("2026-09-10T10:00:00Z")
FD_COUNTERPART = "fd:synthetic:late"
RESTORED = "fd_replay_restored"


def _fixture_row(*, captured_hours=720, **fields):
    captured = KICKOFF + pd.Timedelta(hours=captured_hours)
    return {
        **FIXTURE["arrivals"][-1],
        "kickoff_utc": KICKOFF,
        "available_utc": captured,
        "counterpart_id": FD_COUNTERPART,
        **fields,
    }


@pytest.mark.parametrize("linked_selection", [False, True])
def test_historical_training_and_labels_restore_only_jc_games_with_fd_counterpart(linked_selection):
    linked = _fixture_row()
    unlinked = _fixture_row(match_id="jc:unlinked", counterpart_id=None, away="东岸")
    frame = pd.DataFrame([linked, unlinked])
    frame.attrs["linked_source_selection"] = linked_selection
    cutoff = KICKOFF + pd.Timedelta(days=1)
    original = frame.copy(deep=True)

    selected = select_training_history(frame, cutoff).set_index("match_id")
    assert selected.index.tolist() == [linked["match_id"]]
    assert selected.available_utc.tolist() == [KICKOFF + pd.Timedelta(hours=3)]
    assert selected.available_source.tolist() == ["assumed"]
    assert selected[RESTORED].tolist() == [True]
    labels = evaluation_history(frame, cutoff).set_index("match_id")
    assert labels.loc[linked["match_id"], "available_utc"] == KICKOFF + pd.Timedelta(hours=3)
    assert labels.loc[linked["match_id"], "available_source"] == "assumed"
    unknown = labels.loc[unlinked["match_id"]]
    assert pd.isna(unknown.available_utc) or unknown.available_utc > cutoff
    assert not unknown[RESTORED]
    pd.testing.assert_frame_equal(frame, original)


@pytest.mark.parametrize(
    ("capture_delay", "cutoff_delay", "expected"),
    [
        (2, 2.5, "captured"),
        (47, 24, None),
        (48, 24, None),
        (49, 24, "assumed"),
        (49, 3, None),
        (49, 49, "assumed"),
        (49, 49.5, "captured"),
    ],
)
def test_restore_threshold_and_strict_cutoff_boundaries(capture_delay, cutoff_delay, expected):
    frame = pd.DataFrame([_fixture_row(captured_hours=capture_delay)])
    result = select_training_history(frame, KICKOFF + pd.Timedelta(hours=cutoff_delay))
    if expected is None:
        assert result.empty
    else:
        assert result.available_source.tolist() == [expected]
        delay = 3 if expected == "assumed" else capture_delay
        assert result.available_utc.tolist() == [KICKOFF + pd.Timedelta(hours=delay)]
    assert (RESTORED in result) is (expected == "assumed")


@pytest.mark.parametrize(
    "overrides",
    [
        {"source": "apif", "match_id": "apif:1090"},
        {"source": "fdorg", "match_id": "fdorg:1090"},
        {"counterpart_id": "apif:1"},
        {"counterpart_id": "fd: "},
        {"available_utc": pd.NaT},
        {"available_source": "published"},
        {"available_source": "replayed"},
        {"available_source": "assumed"},
    ],
)
def test_restore_leaves_unqualified_sources_and_times_unchanged(overrides):
    frame = pd.DataFrame([_fixture_row(**overrides)])
    frame["available_utc"] = pd.to_datetime(frame.available_utc, utc=True)
    cutoff = KICKOFF + pd.Timedelta(days=1)
    assert select_training_history(frame, cutoff).empty
    pd.testing.assert_frame_equal(evaluation_history(frame, cutoff), frame)


@pytest.mark.parametrize("attrs", [{"strict_availability": True}, {"replay_delay": "60 days"}])
def test_strict_and_explicit_replay_paths_keep_their_existing_time_rules(attrs):
    frame = pd.DataFrame([_fixture_row()])
    frame.attrs.update(attrs)
    cutoff = KICKOFF + pd.Timedelta(days=1)
    assert select_training_history(frame, cutoff).empty
    pd.testing.assert_frame_equal(evaluation_history(frame, cutoff), frame)


def test_restored_jc_is_one_linked_representative_and_never_rewrites_the_source_frame():
    jc = _fixture_row()
    fd = _fixture_row(
        match_id=FD_COUNTERPART,
        source="fd",
        counterpart_id=jc["match_id"],
        captured_hours=3,
        available_source="assumed",
    )
    frame = pd.DataFrame([jc, fd])
    frame.attrs["linked_source_selection"] = True
    cutoff = KICKOFF + pd.Timedelta(days=1)
    for selected in (select_training_history(frame, cutoff), evaluation_history(frame, cutoff)):
        assert selected.match_id.tolist() == [jc["match_id"]]
        assert selected[RESTORED].tolist() == [True]
    future = KICKOFF + pd.Timedelta(days=31)
    after = select_training_history(frame, future)
    assert after.match_id.tolist() == [jc["match_id"]]
    assert after.available_source.tolist() == ["captured"]
    assert after.available_utc.tolist() == [jc["available_utc"]]
    assert RESTORED not in after and RESTORED not in frame
