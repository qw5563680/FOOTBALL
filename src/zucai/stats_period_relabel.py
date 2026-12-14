"""Correct direct-row periods from their own immutable batch responses."""

import hashlib
import json
import re
import sqlite3
import zipfile
import zlib
from collections import Counter, defaultdict
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.fixture_batch import batch_parameters
from zucai.github_api import GitHubRateLimited
from zucai.sources.apif_stats import envelope, identifier, period_for_status
from zucai.stats_archive import LEGACY_ROW_TABLES, validate_asset
from zucai.stats_direct import DIRECT_PARSER_SUFFIX, DirectArchiveIdentity, direct_row_season
from zucai.stats_finished_fixtures import batch_fixture_context
from zucai.stats_period_queue import history_entries, standalone_period_fixtures
from zucai.stats_release import sha256, validate_name, validate_tag
from zucai.stats_schedule import EMPTY_CIRCUIT_REASON
from zucai.stats_schema import STATS_COLUMNS

_LOCATION = re.compile(
    r"release:(?P<tag>stats-raw-[0-9-]+)/(?P<name>stats-raw-[\w.-]+\.zip)#"
    r"(?P<member>api-football/[0-9]{4}-[0-9]{2}-[0-9]{2}/stats-fixture-batch_[\w.-]+\.json)"
    r"\?fixture=(?P<fixture>[1-9][0-9]*)/(?P<endpoint>statistics|events|lineups|players)"
)
_COLUMNS = (
    "provider",
    "provider_fixture_id",
    "match_id",
    "endpoint",
    "raw_location",
    "raw_sha256",
    "parser_version",
    "team_id",
    "provider_team_id",
    "side",
    "period_basis",
    "eligible_90",
    "extra_time_included",
)
_PERIOD = ("period_basis", "eligible_90", "extra_time_included")
_ORIGIN = ("match_id", "raw_location", "raw_sha256")
_UNKNOWN = ("unknown", 0, 0)
_ENDPOINTS = {
    "match_stats": ("statistics",),
    "match_events": ("events",),
    "match_lineups": ("lineups", "players"),
}
_SUFFIX_GLOB = DIRECT_PARSER_SUFFIX + ":[0-9][0-9][0-9][0-9]"
_POSITIONS = {
    table: {name: index for index, name in enumerate(STATS_COLUMNS[table])}
    for table in LEGACY_ROW_TABLES
}


@dataclass(frozen=True)
class SavedRawArchives:
    """Read predownloaded ZIPs from a flat or per-Release directory."""

    directory: Path

    def download(self, tag, name, dest):
        root = Path(self.directory)
        path = root / tag / name
        if not path.is_file():
            path = root / name
        if not path.is_file():
            raise FileNotFoundError(name)
        return path


@dataclass(frozen=True)
class PeriodRelabel:
    changes: Mapping[tuple[str, str, str], tuple[str, int, int]]
    summary: dict
    audit: tuple[dict, ...]

    def authorizes(self, table, before, after):
        """Allow only this run's proven three-column changes to earlier snapshots."""
        pos = _POSITIONS.get(table)
        if (
            not pos
            or before[pos["provider"]] != "apif"
            or before[pos["endpoint"]] not in _ENDPOINTS[table]
            or (table == "match_lineups" and before[pos["captured_before_kickoff"]])
        ):
            return False
        target = self.changes.get(tuple(before[pos[key]] for key in _ORIGIN))
        if (
            target is None
            or direct_row_season({"parser_version": before[pos["parser_version"]]}) is None
        ):
            return False
        period = tuple(pos[key] for key in _PERIOD)
        return (
            tuple(before[index] for index in period) == _UNKNOWN
            and tuple(after[index] for index in period) == target
            and all(
                a == b
                for i, (a, b) in enumerate(zip(before, after, strict=True))
                if i not in period
            )
        )


def _row_scope(table, prefix=""):
    endpoints = ",".join(f"'{endpoint}'" for endpoint in _ENDPOINTS[table])
    where = (
        f"{prefix}provider='apif' AND {prefix}endpoint IN ({endpoints}) "
        f"AND substr({prefix}parser_version, -{len(DIRECT_PARSER_SUFFIX) + 5}) "
        f"GLOB '{_SUFFIX_GLOB}'"
    )
    if table == "match_lineups":
        where += f" AND {prefix}captured_before_kickoff=0"
    return where


def _batch_rows(db, tables, extra_matches):
    """Group observations, not millions of individual technical values."""
    groups = defaultdict(list)
    for table in tables:
        for values in db.execute(
            f"SELECT DISTINCT {','.join(_COLUMNS)} FROM {table} WHERE {_row_scope(table)} "
            "AND (instr(raw_location, 'stats-fixture-batch_') > 0 "
            "OR instr(raw_location, '?fixture=') > 0)"
        ):
            row = dict(zip(_COLUMNS, values, strict=True))
            groups[row["match_id"]].append(row)
    return {
        match_id: rows
        for match_id, rows in groups.items()
        if match_id in extra_matches or any(row["period_basis"] == "unknown" for row in rows)
    }


def _standalone_rows(db, tables, pairs, audits):
    """Validate the original rows themselves, independently of any later response."""
    targets = defaultdict(list)
    if not pairs:
        return targets
    identity = DirectArchiveIdentity(db)
    for table in tables:
        for values in db.execute(
            f"SELECT DISTINCT {','.join(_COLUMNS)} FROM {table} WHERE {_row_scope(table)} "
            "AND period_basis='unknown'"
        ):
            row = dict(zip(_COLUMNS, values, strict=True))
            pair = row["provider_fixture_id"], row["endpoint"]
            if pair not in pairs:
                continue
            try:
                identity.validate(row)
                context = identity.context(pair[0])
                if not context or direct_row_season(row) != context["league"]["season"]:
                    raise ValueError("单项原件与库内直连比赛的赛季不符")
            except (ValueError, OverflowError) as exc:
                _audit(audits, row, "identity_mismatch", str(exc))
                continue
            targets[pair].append(row)
    return targets


def _cursor_sources(fixtures, targets, entries):
    """The receipt can belong to another endpoint. A single receipt never proves status."""
    samples = {fixture: rows[0] for (fixture, _), rows in targets.items()}
    for (fixture, endpoint), entry in entries.items():
        location = entry.get("raw_location") or ""
        if fixture not in samples or not entry.get("received") or entry["outcome"] == "error":
            continue
        if "?fixture=" not in location and "stats-fixture-batch_" not in location:
            continue
        row = samples[fixture]
        fixtures.setdefault(row["match_id"], []).append(
            dict(
                row,
                endpoint=endpoint,
                raw_location=location,
                raw_sha256=entry.get("raw_sha256") or "",
                witness=True,
            )
        )


def _raw_jobs(db, fixtures, audits):
    identity = DirectArchiveIdentity(db)
    jobs = defaultdict(lambda: defaultdict(dict))
    for _, rows in sorted(fixtures.items()):
        fixture_id = rows[0]["provider_fixture_id"]
        try:
            context = identity.context(fixture_id)
        except (ValueError, OverflowError) as exc:
            for row in rows:
                _audit(audits, row, "identity_mismatch", str(exc))
            continue
        for row in rows:
            location = _LOCATION.fullmatch(row["raw_location"])
            if (
                location is None
                or location["fixture"] != row["provider_fixture_id"]
                or location["endpoint"] != row["endpoint"]
            ):
                _audit(audits, row, "invalid_raw_location")
                continue
            try:
                validate_tag(location["tag"])
                validate_name(location["name"])
            except ValueError:
                _audit(audits, row, "invalid_raw_location")
                continue
            try:
                if not row.get("witness"):
                    identity.validate(row)
                if not context or direct_row_season(row) != context["league"]["season"]:
                    raise ValueError("直连比赛或原解析赛季与库内记录不符")
            except (ValueError, OverflowError) as exc:
                _audit(audits, row, "identity_mismatch", str(exc))
                continue
            package = location["tag"], location["name"]
            origin = tuple(row[key] for key in _ORIGIN)
            member_jobs = jobs[package][location["member"]]
            if origin not in member_jobs:
                member_jobs[origin] = (row, context, set())
            if not row.get("witness"):
                member_jobs[origin][2].add(tuple(row[key] for key in _PERIOD))
    return jobs


def _audit(audits, row, reason, detail="", *, outcome="rejected"):
    fixture, match, location, digest = (row[key] for key in ("provider_fixture_id", *_ORIGIN))
    audits[(match, reason, location, digest)] = dict(
        provider_fixture_id=fixture,
        endpoint="period_relabel",
        record_key=location,
        outcome=outcome,
        reason=reason,
        raw_location=location,
        raw_sha256=digest,
        detail={"match_id": match, "diagnostic": detail},
    )


def _batch_members(raw):
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("parameters"), dict):
        raise ValueError("批量原件缺少请求范围")
    actual = data["parameters"].get("ids")
    if not isinstance(actual, str):
        raise ValueError("批量原件缺少请求编号")
    ids = actual.split("-")
    params = batch_parameters(ids)
    requested = set(ids)
    members = defaultdict(list)
    for row in envelope(data, "fixtures", params):
        fixture = row.get("fixture")
        try:
            key = str(identifier(fixture.get("id") if isinstance(fixture, dict) else None))
        except ValueError:
            continue
        if key in requested:
            members[key].append(row)
    return members


def _read_member(archive, names, name, sources, statuses, candidates, audits):
    if names[name] != 1:
        reason = "ambiguous_raw_member" if names[name] else "missing_raw_member"
        for row, _, _ in sources.values():
            _audit(audits, row, reason)
        return
    try:
        raw = archive.read(name)
    except (OSError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error):
        for row, _, _ in sources.values():
            _audit(audits, row, "unreadable_raw_member")
        return
    digest = hashlib.sha256(raw).hexdigest()
    try:
        members = _batch_members(raw)
    except ValueError:
        members = None
    for origin, (row, context, stored) in sources.items():
        fixture_id, match_id = row["provider_fixture_id"], row["match_id"]
        if digest != row["raw_sha256"]:
            _audit(audits, row, "raw_hash_mismatch")
            continue
        if members is None:
            _audit(audits, row, "invalid_batch_response")
            continue
        matches = members.get(fixture_id, ())
        if len(matches) != 1:
            _audit(audits, row, "ambiguous_fixture" if matches else "missing_fixture")
            continue
        try:
            verified = batch_fixture_context(matches[0], fixture_id, context)
            status = verified["fixture"]["status"]["short"]
            if not isinstance(status, str) or not status:
                raise ValueError("批量原件的结束方式无效")
        except (ValueError, OverflowError) as exc:
            _audit(audits, row, "identity_mismatch", str(exc))
            continue
        fields = period_for_status(status)
        target = tuple(fields[key] for key in _PERIOD)
        if stored - {_UNKNOWN, target}:
            _audit(audits, row, "stored_period_conflict", status)
            continue
        statuses[match_id][status] = row
        if _UNKNOWN in stored and target != _UNKNOWN:
            candidates[origin] = target


def _read_package(package, members, asset, release, statuses, candidates, audits):
    with TemporaryDirectory(prefix="stats-period-raw-") as temporary:
        try:
            if asset is None:
                raise FileNotFoundError
            validate_asset(asset)
            path = Path(release.download(*package, Path(temporary) / package[1]))
            if path.stat().st_size != asset["size"] or sha256(path) != asset["sha256"]:
                reason = "archive_hash_mismatch"
            else:
                with zipfile.ZipFile(path) as archive:
                    names = Counter(archive.namelist())
                    for name, sources in sorted(members.items()):
                        _read_member(archive, names, name, sources, statuses, candidates, audits)
                return
        except (OSError, GitHubRateLimited, ValueError, zipfile.BadZipFile):
            reason = "unavailable_archive"
    for sources in members.values():
        for row, _, _ in sources.values():
            _audit(audits, row, reason)


def _update_rows(db, changes, tables):
    if not changes:
        return 0
    db.execute("""CREATE TEMP TABLE period_relabel (
        match_id, raw_location, raw_sha256, period_basis, eligible_90, extra_time_included,
        PRIMARY KEY(match_id, raw_location, raw_sha256)) WITHOUT ROWID""")
    db.executemany(
        "INSERT INTO period_relabel VALUES (?, ?, ?, ?, ?, ?)",
        ((*origin, *target) for origin, target in changes.items()),
    )
    updated = 0
    for table in tables:
        updated += db.execute(f"""UPDATE {table} AS t SET
            period_basis=p.period_basis, eligible_90=p.eligible_90,
            extra_time_included=p.extra_time_included
            FROM period_relabel p WHERE t.match_id=p.match_id AND t.raw_location=p.raw_location
            AND t.raw_sha256=p.raw_sha256 AND t.period_basis='unknown'
            AND {_row_scope(table, "t.")}""").rowcount
    return updated


def _finish(entry, source, status):
    if entry is None:
        return
    entry["period_evidence"] = {
        "status": status,
        "raw_location": source["raw_location"],
        "raw_sha256": source["raw_sha256"],
    }
    # A sibling proves the period only. Keep independent failures and access denials.
    if entry["outcome"] in {"error", "missed"} or (
        entry["outcome"] == "unsupported" and entry.get("reason") != EMPTY_CIRCUIT_REASON
    ):
        return
    entry.update(
        outcome="ok",
        reason=f"已按同场批量结束方式 {status} 标记原单项数据",
        unit=dict(entry["unit"], period_recheck=True),
    )


def _mark_standalone(rows, status, changes):
    fields = period_for_status(status)
    target = tuple(fields[key] for key in _PERIOD)
    if target == _UNKNOWN:
        return False
    for row in rows:
        changes[tuple(row[key] for key in _ORIGIN)] = target
    return True


def apply_fresh_periods(database, pending, receipts, previous):
    """Apply verified answers before the same checkpoint publishes its technical rows."""
    audits, changes = {}, {}
    counts = defaultdict(set)
    for pair, (status, entry) in receipts.items():
        rows = pending[pair]
        if _mark_standalone(rows, status, changes):
            _finish(entry, entry, status)
            counts[status].add(pair[0])
        else:
            entry.update(
                outcome="empty",
                batch_empty=True,
                reason=f"结束方式 {status} 未识别，保留原时段",
            )
            _audit(audits, rows[0], "unrecognized_status", status, outcome="unchanged")
    with closing(sqlite3.connect(database)) as db, db:
        updated = _update_rows(db, changes, LEGACY_ROW_TABLES)
    return PeriodRelabel(
        changes={**(previous.changes if previous else {}), **changes},
        summary=dict(
            updated_rows=updated,
            updated_by_status={key: len(fixtures) for key, fixtures in counts.items()},
            unchanged=len(audits),
        ),
        audit=tuple(audits.values()),
    )


def relabel_periods(database, *, raw_archives, release, cursor=None, pending=None):
    """Transactionally update period flags on proven rows and return archive authorization.

    `raw_archives` are the existing technical manifest's ZIP descriptors. The
    release transport can serve a local cache for disconnected verification.
    `audit` contains deduplicated records in the technical ingest audit format.
    """
    archives = {(item["tag"], item["name"]): item for item in raw_archives}
    audits, candidates = {}, {}
    statuses = defaultdict(dict)
    pairs = standalone_period_fixtures(database)
    entries = history_entries(cursor) if cursor is not None else {}
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        present = {
            name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        tables = tuple(table for table in LEGACY_ROW_TABLES if table in present)
        targets = _standalone_rows(db, tables, pairs, audits)
        matches = {rows[0]["match_id"] for rows in targets.values()}
        fixtures = _batch_rows(db, tables, matches)
        _cursor_sources(fixtures, targets, entries)
        if fixtures:
            jobs = _raw_jobs(db, fixtures, audits)
            for package, members in sorted(jobs.items()):
                _read_package(
                    package, members, archives.get(package), release, statuses, candidates, audits
                )
        for values in statuses.values():
            if len(values) > 1:
                detail = {status: row["raw_location"] for status, row in sorted(values.items())}
                first = next(iter(values.values()))
                _audit(audits, first, "conflicting_statuses", detail)
        rejected = {key[0] for key in audits}
        unknown_statuses = Counter()
        for match_id, values in statuses.items():
            if match_id in rejected:
                continue
            ((status, row),) = values.items()
            if period_for_status(status)["period_basis"] == "unknown":
                _audit(audits, row, "unrecognized_status", status, outcome="unchanged")
                unknown_statuses[status] += 1
        changes = {
            origin: target for origin, target in candidates.items() if origin[0] not in rejected
        }
        for pair, rows in targets.items():
            match = rows[0]["match_id"]
            if match in rejected:
                continue
            entry = entries.get(pair)
            if match not in statuses:
                if pending is not None:
                    pending[pair] = rows
                if entry and entry.get("outcome") == "unsupported":
                    _audit(audits, rows[0], "no_batch_receipt", pair[1], outcome="unchanged")
                continue
            ((status, source),) = statuses[match].items()
            if _mark_standalone(rows, status, changes):
                _finish(entry, source, status)
        changed_matches = {key[0] for key in changes}
        updated = _update_rows(db, changes, tables)
    counts = Counter(next(iter(statuses[match])) for match in changed_matches)
    return PeriodRelabel(
        changes=changes,
        summary=dict(
            updated_matches=len(changed_matches),
            updated_rows=updated,
            updated_by_status={status: counts[status] for status in ("FT", "AET", "PEN")},
            unknown_by_status=dict(sorted(unknown_statuses.items())),
            audited_matches=len(rejected),
            missing_batch_matches=len({key[0] for key in audits if key[1] == "no_batch_receipt"}),
            audit_reasons=dict(sorted(Counter(row["reason"] for row in audits.values()).items())),
        ),
        audit=tuple(audits[key] for key in sorted(audits)),
    )
