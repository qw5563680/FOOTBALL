"""In-memory availability assumptions for development-stage historical replay."""

from datetime import timedelta

import pandas as pd

from zucai.predict.base import availability_sources, utc

FD_REPLAY_RESTORED = "fd_replay_restored"
_FD_LATE_CAPTURE_THRESHOLD = pd.Timedelta(hours=48)
_FD_HISTORICAL_DELAY = pd.Timedelta(hours=3)


def _has_fd_counterpart(value):
    return isinstance(value, str) and value.startswith("fd:") and bool(value[3:].strip())


def fd_counterpart_replay_time(
    *, source, counterpart_id, available_source, kickoff_utc, available_utc
):
    """Return the approved historical FD clock for a late captured JC result."""
    if (
        source != "jc"
        or not _has_fd_counterpart(counterpart_id)
        or (not pd.isna(available_source) and available_source != "captured")
        or pd.isna(kickoff_utc)
        or pd.isna(available_utc)
    ):
        return None
    kickoff = utc(kickoff_utc)
    available = utc(available_utc)
    if available - kickoff > _FD_LATE_CAPTURE_THRESHOLD:
        return kickoff + _FD_HISTORICAL_DELAY
    return None


def restore_fd_counterpart_availability(history, cutoff):
    """Project a result clock for this cutoff only, preserving the captured record."""
    if (
        history.empty
        or "counterpart_id" not in history
        or history.attrs.get("strict_availability")
        or history.attrs.get("replay_delay") is not None
    ):
        return history
    cutoff = utc(cutoff)
    # The captured timestamp takes precedence once it is strictly before the cutoff.
    candidates = history.source.eq("jc") & history.available_utc.ge(cutoff)
    if not candidates.any():
        return history
    rows = history.loc[candidates]
    projected_times = rows.kickoff_utc + _FD_HISTORICAL_DELAY
    restored = (
        rows.counterpart_id.map(_has_fd_counterpart)
        & availability_sources(rows).eq("captured")
        & (rows.available_utc - rows.kickoff_utc > _FD_LATE_CAPTURE_THRESHOLD)
        & projected_times.lt(cutoff)
    )
    if not restored.any():
        return history
    result = history.copy()
    result[FD_REPLAY_RESTORED] = candidates
    result.loc[candidates, FD_REPLAY_RESTORED] = restored.to_numpy()
    if "available_source" not in result:
        result["available_source"] = "captured"
    result.loc[result[FD_REPLAY_RESTORED], "available_source"] = "assumed"
    result.loc[result[FD_REPLAY_RESTORED], "available_utc"] = projected_times.loc[
        restored
    ].to_numpy()
    return result


def replay_history(history: pd.DataFrame, delay: timedelta) -> pd.DataFrame:
    """Copy a history, advancing only late observed labels; never infer missing times."""
    delay = pd.Timedelta(delay)
    if pd.isna(delay) or delay <= pd.Timedelta(0):
        raise ValueError("重放延时必须是正数")
    replayed = history.copy(deep=True)
    provenance = availability_sources(history)
    mask = provenance.isin(("published", "captured")) & (
        history.available_utc - history.kickoff_utc > delay
    )
    replayed.loc[mask, "available_utc"] = history.loc[mask, "kickoff_utc"] + delay
    replayed.loc[mask, "available_source"] = "replayed"
    replayed.attrs["replay_delay"] = str(delay)
    return replayed
