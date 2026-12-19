"""The dated, manifest-bound list behind the one-line daily identity summary."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from zucai.sources.base import _atomic_write

REVIEW_FILE = "state/identity_review.json"


def _group(row):
    return row["provider"], row["provider_team_id"], row["league"]


def _club(row):
    return row.get("canonical_team_row_id") or _group(row)[:2]


def _rows(db, apif_aliases, fdorg_aliases, fd_aliases):
    from zucai.identity_clubs import ClubIndex
    from zucai.identity_fd import fd_decisions
    from zucai.identity_inventory import inventory
    from zucai.sources.fdorg_verify import DEFAULT_ALIASES
    from zucai.sources.football_data import ALIASES_PATH, read_json

    snapshot = inventory(db, apif_aliases)
    yield from snapshot.clubs.review_rows()
    if fdorg_aliases is None:
        fdorg_aliases = read_json(DEFAULT_ALIASES)
    yield from ClubIndex(db, "fdorg", fdorg_aliases, excluded=snapshot.excluded).review_rows()
    if fd_aliases is None:
        fd_aliases = read_json(ALIASES_PATH)
    for row in fd_decisions(db, fd_aliases).values():
        if row["section"] != "automatic":
            yield row


def write_review(database, today, *, apif_aliases=None, fdorg_aliases=None, fd_aliases=None):
    database = Path(database)
    path = database.parent / REVIEW_FILE
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("球队核对清单不允许符号链接")
    previous = json.loads(path.read_bytes()) if path.exists() else {"rows": []}
    first = {_group(r): r["first_seen"] for r in previous["rows"]}
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        rows = []
        for decision in _rows(db, apif_aliases, fdorg_aliases, fd_aliases):
            row = {
                k: decision[k]
                for k in (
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
                )
                if k in decision
            }
            row.update(
                first_seen=first.get(_group(row), today.isoformat()),
                count=len(decision["matches"]),
                example=decision["matches"][0]["match_id"],
            )
            rows.append(row)
    rows.sort(key=_group)
    result = dict(version=1, rows=rows)
    if result != previous:
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(
            path, (json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        )
    return result


def review_lines(archive, feed, today):
    if REVIEW_FILE not in feed["files"]:
        return []
    rows = json.loads((Path(archive) / REVIEW_FILE).read_bytes())["rows"]
    earliest = {}
    for row in rows:
        key = _club(row)
        earliest[key] = min(earliest.get(key, row["first_seen"]), row["first_seen"])
    new = sum(day == today.isoformat() for day in earliest.values())
    added = f"，今天新增 {new} 支" if new else ""
    return [f"球队身份要人看 {len(earliest)} 支{added}。"]
