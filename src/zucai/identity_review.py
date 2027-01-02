"""Dated, manifest-bound lists for the daily team and identity reports."""

import csv
import io
import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

from zucai.sources.base import _atomic_write

LOG = logging.getLogger(__name__)
REVIEW_FILE = "state/audit/apif_identity_review.csv"
DAILY_FILE = "state/audit/apif_daily_teams.csv"
AUTO_FILE = "state/audit/apif_auto_teams.csv"
FD_REVIEW_FILE = "state/audit/fd_identity_review.csv"
_FIELDS = (
    "provider",
    "provider_team_id",
    "league",
    "canonical_team_row_id",
    "canonical",
    "display_name",
    "section",
    "reason",
    "closest_hours",
    "closest_matches",
    "count",
    "example",
    "first_seen",
)


def _group(row):
    return row["provider"], row["provider_team_id"], row["league"]


def _club(row):
    return row.get("canonical_team_row_id") or _group(row)[:2]


def _read(path):
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("球队核对清单不允许符号链接")
    with path.open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream, strict=True)


def _write(path, decisions, today):
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("球队核对清单不允许符号链接")
    first = {_group(r): r["first_seen"] for r in _read(path)} if path.exists() else {}
    rows = []
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=_FIELDS, lineterminator="\n")
    writer.writeheader()
    for decision in sorted(decisions, key=_group):
        row = {k: decision[k] for k in _FIELDS if k in decision}
        row.update(
            first_seen=first.get(_group(row), today.isoformat()),
            count=len(decision["matches"]),
            example="、".join(decision.get("evidence_matches", ()))
            or decision["matches"][0]["match_id"],
        )
        rows.append(row)
        writer.writerow(dict(row, closest_matches=json.dumps(row.get("closest_matches", []))))
    content = buf.getvalue().encode("utf-8")
    if not path.exists() or path.read_bytes() != content:
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(path, content)
    return rows


def write_fd_review(database, decisions, today):
    return _write(
        Path(database).parent / FD_REVIEW_FILE,
        (row for row in decisions if row["section"] != "automatic"),
        today,
    )


def _rejected_bindings(database, clubs):
    """A rejected capture can leave no match or temporary team in the database."""
    from zucai.identity_clubs import UNAPPROVED

    provider = clubs.provider
    path = database.parent / f"state/audit/{provider}_rejected_rows.csv"
    if not path.exists():
        return
    # Recheck only actual rejections, not every untested historical label.
    by_reason = {
        f"{UNAPPROVED}：{provider}:{league}:team:{pid}": (league, pid)
        for league, pid in clubs.unmarked.keys() - clubs.decisions.keys()
    }
    groups = {}
    for record in _read(path):
        key = by_reason.get(record["reason"])
        if key:
            groups.setdefault(key, set()).add(record["provider_match_id"])
    for (league, pid), matches in groups.items():
        examples = [dict(match_id=f"{provider}:{mid}") for mid in sorted(matches)]
        row = clubs.authority(league, pid, examples)
        if row["section"] == "manual":
            yield row


def _indexes(db, apif_aliases=None, fdorg_aliases=None, fd_aliases=None):
    from zucai.identity_clubs import ClubIndex
    from zucai.identity_fd import fd_decisions
    from zucai.identity_inventory import inventory
    from zucai.sources.fdorg_verify import DEFAULT_ALIASES
    from zucai.sources.football_data import ALIASES_PATH, read_json

    snapshot = inventory(db, apif_aliases)
    if fdorg_aliases is None:
        fdorg_aliases = read_json(DEFAULT_ALIASES)
    fdorg = ClubIndex(db, "fdorg", fdorg_aliases, excluded=snapshot.excluded)
    if fd_aliases is None:
        fd_aliases = read_json(ALIASES_PATH)
    return snapshot, fdorg, fd_decisions(db, fd_aliases), fd_aliases


def before_first_collection(database):
    """On upgrade, known automatic groups must not all appear as today's additions."""
    if (database.parent / DAILY_FILE).exists():
        return set()
    from zucai.identity_daily import _decisions, _key

    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            snapshot, fdorg, fd, _ = _indexes(db)
            return {_key(r) for r in _decisions(db, (snapshot.clubs, fdorg), fd, [])}
    except Exception as exc:  # Only a report: the day's collection must still run.
        LOG.error("以前认过的队没清点成（%s：%s），采集照旧", type(exc).__name__, exc)
        return set()


def write_review(
    database, today, *, apif_aliases=None, fdorg_aliases=None, fd_aliases=None, previously_known=()
):
    from zucai.identity_crosscheck import inspect, write_checks
    from zucai.identity_daily import write_daily

    database = Path(database)
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        snapshot, fdorg, fd, fd_aliases = _indexes(db, apif_aliases, fdorg_aliases, fd_aliases)
        try:
            _, checks = inspect(db, database, snapshot)
        except Exception as exc:  # Only a report: the day's matches must still be saved.
            LOG.error(
                "球队反查没算成（%s：%s），清单留着上一次的，别的照旧", type(exc).__name__, exc
            )
            checks = None
        api = []
        for clubs in (snapshot.clubs, fdorg):
            api.extend(clubs.review_rows())
            api.extend(_rejected_bindings(database, clubs))
        rows = _write(database.parent / REVIEW_FILE, api, today)
        rows.extend(write_fd_review(database, fd.values(), today))
        try:
            write_daily(
                db,
                database.parent,
                today,
                (snapshot.clubs, fdorg),
                fd,
                fd_aliases,
                rows,
                snapshot.excluded,
                previously_known,
            )
        except Exception as exc:  # Only a report: the day's matches must still be saved.
            LOG.error(
                "当天新冒出来的队没写成（%s：%s），清单留着上一次的，别的照旧",
                type(exc).__name__,
                exc,
            )
    if checks is not None:
        write_checks(database, checks, today)
    return {"rows": rows}


def review_lines(archive, feed, today):
    paths = [key for key in (REVIEW_FILE, FD_REVIEW_FILE) if key in feed["files"]]
    if not paths:
        return []
    hidden = set()
    if DAILY_FILE in feed["files"]:
        hidden = {
            (r["provider"], r["number"], r["league"])
            for r in _read(Path(archive) / DAILY_FILE)
            if r["kind"] == "hidden"
        }
    earliest = {}
    for path in paths:
        for row in _read(Path(archive) / path):
            if _group(row) in hidden:
                continue
            key = _club(row)
            earliest[key] = min(earliest.get(key, row["first_seen"]), row["first_seen"])
    new = sum(day == today.isoformat() for day in earliest.values())
    added = f"，今天新增 {new} 支" if new else ""
    return [f"球队身份要人看 {len(earliest)} 支{added}。"]
