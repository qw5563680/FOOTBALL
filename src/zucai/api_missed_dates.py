"""Retain unresolved API observations without scheduling extra collection."""

import json
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from zucai.sources.base import _atomic_write

MISSED_DATES_FILE = "state/api_missed_dates.json"
# Maximum UTC age of a date included in each provider's normal daily request.
_DAILY_LOOKBACK = {"apif": 2, "fdorg": 3}


def _date(value):
    parsed = date.fromisoformat(value)
    if value != parsed.isoformat():
        raise ValueError("接口待补日期须为 YYYY-MM-DD")
    return parsed


def read_missed_dates(root: Path) -> dict[str, dict[str, datetime]]:
    path = root / MISSED_DATES_FILE
    try:
        if path.is_symlink():
            raise ValueError("接口待补日期不允许符号链接")
        if not path.exists():
            return {}
        if path.parent.is_symlink():
            raise ValueError("接口待补日期不允许符号链接")
        saved = json.loads(path.read_bytes())
        if (
            not isinstance(saved, dict)
            or set(saved) != {"version", "pending"}
            or type(saved["version"]) is not int
            or saved["version"] != 1
            or not isinstance(saved["pending"], dict)
            or not saved["pending"]
            or set(saved["pending"]) - _DAILY_LOOKBACK.keys()
        ):
            raise ValueError("接口待补日期字段或版本无效")
        pending = {}
        for source, entries in saved["pending"].items():
            if not isinstance(entries, dict) or not entries:
                raise ValueError("接口待补日期来源记录无效")
            pending[source] = {}
            for day, value in entries.items():
                observed = datetime.fromisoformat(value)
                if observed.utcoffset() != timedelta(0) or _date(day) > observed.date():
                    raise ValueError("接口待补日期的首次失败时间无效")
                pending[source][day] = observed
        return pending
    except (OSError, TypeError, ValueError) as exc:
        raise ValueError("接口待补日期清单校验失败") from exc


def update_missed_dates(root: Path, now: datetime, *, attempted_dates, failed_dates) -> None:
    """Clear a source/date only after that exact date succeeds in a later run."""
    now = now.astimezone(UTC)
    previous = read_missed_dates(root)
    pending = {}
    for source in _DAILY_LOOKBACK:
        attempted = {day for day in attempted_dates.get(source, ()) if _date(day) <= now.date()}
        failed = attempted.intersection(failed_dates.get(source, ()))
        succeeded = attempted - failed
        entries = {
            day: observed
            for day, observed in previous.get(source, {}).items()
            if day not in succeeded or observed > now
        }
        for day in failed:
            entries.setdefault(day, now)
        if entries:
            pending[source] = entries
    if pending == previous:
        return
    path = root / MISSED_DATES_FILE
    if not pending:
        path.unlink()
        return
    data = {
        "version": 1,
        "pending": {
            source: {day: time.isoformat() for day, time in entries.items()}
            for source, entries in pending.items()
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, (json.dumps(data, sort_keys=True) + "\n").encode())


def missed_date_lines(root: Path, at: datetime) -> list[str]:
    at = at.astimezone(UTC)
    expired = defaultdict(list)
    for source, entries in read_missed_dates(root).items():
        for day, first_failure in entries.items():
            if first_failure <= at and (at.date() - _date(day)).days > _DAILY_LOOKBACK[source]:
                expired[day].append(source)
    if not expired:
        return []
    details = "、".join(
        f"{day}（{'、'.join(sorted(sources))}）" for day, sources in sorted(expired.items())
    )
    return [f"接口比赛还有 {len(expired)} 个日期没补上：{details}。"]
