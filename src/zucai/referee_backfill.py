"""Read the referees' names once from every stored schedule page."""

import hashlib
import logging
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

from zucai.league_registry import provider_config
from zucai.referees import page_referees, store_referees
from zucai.round_backfill import _sources, capture, source_history, write_reports
from zucai.shootout_backfill import PACKAGE_FIELDS
from zucai.shootout_sources import (
    PACKAGES,
    _captured,
    _Deadline,
    _remaining_time,
    _TimerUnavailable,
)
from zucai.stats_release import sha256

LOG = logging.getLogger(__name__)
SOURCES = "state/audit/apif_referee_sources.csv"
ALL_SECONDS = 5 * 60
PACKAGE_SECONDS = 60


def _names(report, raw, at, leagues):
    """The registered competitions of one page. A page that cannot be read is not read again."""
    try:
        report["fixtures"], rows = page_referees(raw, at, leagues)
    except (AttributeError, KeyError, OSError, OverflowError, TypeError, ValueError):
        report["reasons"]["读不开"] += 1
        return []
    report["inserted"] = len(rows)
    if blank := report["fixtures"] - len(rows):
        report["reasons"]["没写裁判"] = blank
    return rows


def _history(database, prior, store):
    """Reopen a previously empty page only once its fixtures have actually been imported."""
    latest = {(r["path"], r["sha256"]): r for r in prior}
    empty = {k for k, r in latest.items() if r["fixtures"] == "0" and r["reasons"] == "{}"}
    if not store and not empty:
        return {}, prior
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as db:
        index = db.execute("SELECT DISTINCT raw_sha256,raw_location FROM apif_fixture_index")
        imported, places = set(), {}
        for sha, place in index:
            imported.add(sha)
            if place.startswith("release:") and "#" in place:
                places[sha] = place.removeprefix("release:")
        if empty:
            rounds = db.execute(
                "SELECT DISTINCT origin_sha256 FROM match_rounds WHERE provider='apif'"
            )
            imported.update(sha for (sha,) in rounds)
    return places, [r for k, r in latest.items() if k not in empty or k[1] not in imported]


def _packages(database, read, places):
    """Include later sightings, not just the first page used to establish the round."""
    digests = {}
    for row in source_history(database.parent / PACKAGES, None, PACKAGE_FIELDS)[0]:
        if row["provider"] == "apif":
            package = f"{row['tag']}/{row['package']}"
            places.setdefault(row["sha256"], f"{package}#{row['path']}")
            digests[package] = row["package_sha256"]
    packages = defaultdict(list)
    for sha, place in places.items():
        if sha not in read:
            packages[place.split("#")[0]].append((place, sha))
    for package, members in sorted(packages.items()):
        yield package, digests.get(package), members


def _open(store, package, digest, places, dest):
    store.public(*package.split("/"), dest)
    if digest and sha256(dest) != digest:
        raise ValueError("原件包哈希不符")
    pages = []
    with ZipFile(dest) as zipped:
        for place, sha in places:
            member = place.split("#", 1)[1]
            raw = zipped.read(member)
            at = _captured(zipped, member, sha)
            if not at or hashlib.sha256(raw).hexdigest() != sha:
                raise ValueError("原件或采集记录不符")
            pages.append((place, sha, raw, datetime.fromisoformat(at)))
    return pages


def _released(database, read, places, store):
    deadline = monotonic() + ALL_SECONDS
    with TemporaryDirectory(prefix="referees-") as folder:
        dest = Path(folder) / "package.zip"
        for package, digest, members in _packages(database, read, places):
            try:
                with _remaining_time(min(deadline, monotonic() + PACKAGE_SECONDS)):
                    pages = _open(store, package, digest, members, dest)
            except _TimerUnavailable:
                LOG.warning("裁判名字补旧无法限时，剩下的包下班再读")
                return
            except _Deadline:
                LOG.warning("裁判名字补旧到时限了，%s 下班再读", package)
                if monotonic() >= deadline:
                    return
            except (
                BadZipFile,
                EOFError,
                KeyError,
                OSError,
                RuntimeError,
                TypeError,
                ValueError,
                ZlibError,
            ) as exc:
                LOG.warning("裁判名字补旧跳过 %s，下班再读（%s）", package, type(exc).__name__)
            else:
                yield from pages
            finally:
                dest.unlink(missing_ok=True)


def _backfill(database, known, processed_at, store):
    root, path = database.parent, database.parent / SOURCES
    prior, now = source_history(path, processed_at)
    leagues, reports, rows = provider_config("apif"), [], []
    places, seen = _history(database, prior, store)
    for report, raw in _sources(root, seen, known, now):
        at, sha = capture(root, report)
        if sha != report["sha256"]:
            report["reasons"]["采集记录不全"] += 1
        else:
            rows += _names(report, raw, datetime.fromisoformat(at), leagues)
        reports.append(report)
    read = {row["sha256"] for row in (*seen, *reports)}
    for place, sha, raw, at in _released(database, read, places, store) if store else ():
        report = dict(path=place, sha256=sha, stamp="", fixtures=0, inserted=0, skipped=0)
        report.update(reasons=Counter(), processed_utc=now, observations=[])
        rows += _names(report, raw, at, leagues)
        reports.append(report)
    added = store_referees(path.parent, rows)
    write_reports(path, prior, reports)
    return dict(pages=len(reports), named=len(rows), added=added)


def backfill_referees(database, *, known=None, processed_at=None, store=None):
    """The archive's season pages, then those in the packages. Never stops the day's chain."""
    try:
        done = _backfill(Path(database).resolve(strict=True), known, processed_at, store)
    except Exception as exc:
        LOG.warning("裁判名字补旧没做完，下班再读：%s", exc)
        return None
    if done["pages"]:
        LOG.info("裁判名字补旧：%(pages)d 页，写着名字的 %(named)d 场次，新记 %(added)d 行", done)
    return done
