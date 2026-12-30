"""Retry rejected technical fixture links using the same archived originals."""

import csv
import hashlib
import json
import re
import sqlite3
import zipfile
import zlib
from collections import Counter, defaultdict
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from zucai.github_api import GitHubRateLimited
from zucai.predict.base import SFC_FIXTURE_SOURCE
from zucai.sale_first_fixtures import add_sale_first_fixtures
from zucai.sources.apif_stats import envelope, instant
from zucai.stats_archive import validate_asset
from zucai.stats_context import _scope, refresh_context
from zucai.stats_link import reconcile_technical_match_links
from zucai.stats_link_gaps import latest_fixture_audit, registered_fixtures
from zucai.stats_release import sha256
from zucai.stats_storage import transaction

RETRY_REASONS = {"多对一", "候选不全", "同窗冲突"}
_RELEASE_LOCATION = re.compile(
    r"release:(stats-raw-[0-9-]+)/(stats-raw-[A-Za-z0-9_.-]+\.zip)#"
    r"((?:api-football|football-data-org)/[0-9-]{10}/[A-Za-z0-9_.-]+\.json)"
)


@contextmanager
def fixture_originals(raw_archives, release, *, include_fdorg=False):
    """Read archived bytes through the current Release transport or a local equivalent."""
    descriptors = {(asset["tag"], asset["name"]): asset for asset in raw_archives}
    cached = {}
    with TemporaryDirectory(prefix="stats-fixture-repair-") as temp, ExitStack() as stack:

        def read(location):
            match = _RELEASE_LOCATION.fullmatch(location)
            if match is None:
                return None
            tag, name, member = match.groups()
            if not include_fdorg and not member.startswith("api-football/"):
                return None
            key = tag, name
            if key not in cached:
                cached[key] = None
                asset = descriptors.get(key)
                if asset is None:
                    return None
                try:
                    validate_asset(asset)
                    destination = Path(temp) / f"{len(cached)}.zip"
                    package = Path(release.download(tag, name, destination))
                    if (
                        package.stat().st_size == asset["size"]
                        and sha256(package) == asset["sha256"]
                    ):
                        archive = stack.enter_context(zipfile.ZipFile(package))
                        cached[key] = archive, Counter(archive.namelist())
                except (OSError, TypeError, ValueError, zipfile.BadZipFile, GitHubRateLimited):
                    return None
            item = cached[key]
            if item is None:
                return None
            archive, names = item
            sidecar = member + ".meta.json"
            if names[member] != 1 or names[sidecar] != 1:
                return None
            try:
                return archive.read(member), json.loads(archive.read(sidecar))
            except (OSError, RuntimeError, ValueError, zipfile.BadZipFile, zlib.error):
                return None

        yield read


def _local_original(root, location):
    match = _RELEASE_LOCATION.fullmatch(location)
    if match:
        member = match[3]
        if not member.startswith("api-football/"):
            return None
    else:
        path = PurePosixPath(location)
        if not path.parts or "api-football" not in path.parts or ".." in path.parts:
            return None
        member = Path(*path.parts[path.parts.index("api-football") :])
    path = root / member
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        return None
    try:
        return path.read_bytes(), json.loads(path.with_suffix(".json.meta.json").read_bytes())
    except (OSError, ValueError):
        return None


def _matches_receipt(original, receipts):
    if original is None:
        return False
    raw, meta = original
    if not isinstance(meta, dict):
        return False
    digest = hashlib.sha256(raw).hexdigest()
    try:
        observed = instant(meta.get("fetched_at_utc"))
        if (
            meta.get("status_code") != 200
            or meta.get("sha256") != digest
            or not all(
                digest == row["raw_sha256"] and observed == instant(row["captured_utc"])
                for row in receipts
            )
        ):
            return False
        doc = json.loads(raw)
        if not isinstance(doc, dict):
            return False
        scope = _scope(doc, meta)
        if "ids" in scope:
            return False
        envelope(doc, "fixtures", scope)
        return True
    except ValueError:
        return False


def _identity_version(database):
    from zucai.stats_context import CONFIG_ROOT

    aliases = json.loads((CONFIG_ROOT / "team_aliases/api_football.json").read_bytes())
    # Ignore formatting, incidental FD aliases and unrelated new fixtures.
    # Include canonical names even before their first APIF binding is written.
    names = {
        entry.get("canonical")
        for records in aliases.values()
        for entry in records.values()
        if isinstance(entry, dict)
    }
    temporary = {f"apif:team:{key}" for entries in aliases.values() for key in entries}
    teams = []
    with closing(sqlite3.connect(database)) as db:
        for tid, name, raw in db.execute("SELECT id,name,aliases FROM teams ORDER BY id"):
            labels = sorted(x for x in json.loads(raw) if x.startswith("apif:") or x in names)
            if labels or name in names or name in temporary:
                teams.append((tid, name, labels))

    # A partial move can leave both the provisional team and a previously
    # bound canonical row in place. The executed audit still proves a change.
    from zucai.stats_failures import SCOPED_AUDIT
    from zucai.stats_people_identity import ORDINARY_AUDIT

    for relative in (ORDINARY_AUDIT, SCOPED_AUDIT):
        audit = database.parent / relative
        if audit.exists():
            with audit.open(encoding="utf-8", newline="") as stream:
                teams.extend(
                    (row["run_id"], row["league"], row["team_id"], row["matches_rekeyed"])
                    for row in csv.DictReader(stream)
                    if row.get("reason")
                    in {"merged", "merged_and_linked", "scoped_identity_merged"}
                )

    def digest(value):
        return hashlib.sha256(
            json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    return dict(aliases_sha256=digest(aliases), teams_sha256=digest(teams))


def _list_receipts(db, cutoff):
    # A single-candidate link need not have produced any audit row. The index
    # itself retains that original and, if refreshed, the later fixture receipt.
    for key, captured, sha, location, evidence in db.execute(
        """SELECT i.provider_fixture_id, i.captured_utc, i.raw_sha256, i.raw_location, i.evidence
           FROM apif_fixture_index i JOIN matches m ON m.match_id=i.match_id
           WHERE m.source=?""",
        (SFC_FIXTURE_SOURCE,),
    ):
        proof = json.loads(evidence)
        stamp = proof.get("fixture_captured_utc", captured)
        if instant(stamp) <= cutoff:
            yield (
                key,
                dict(
                    provider_fixture_id=key,
                    captured_utc=stamp,
                    raw_sha256=proof.get("fixture_raw_sha256", sha),
                    raw_location=proof.get("fixture_raw_location", location),
                    reason="list_fixture",
                ),
            )


def retry_fixture_links(database, raw_root, *, read_original=None, observed_utc, queue_ids=None):
    """Recover links using archived receipts, retaining unresolved evidence by reason."""
    database, raw_root = Path(database), Path(raw_root)
    latest = latest_fixture_audit(database, observed_utc)
    coverage = database.parent / "state/stats_coverage.json"
    summary = json.loads(coverage.read_bytes()) if coverage.exists() else {}
    previous = summary.get("identity_recheck", {})
    pending = {
        key
        for key, row in latest.items()
        if row["outcome"] == "rejected" and row["reason"] == "身份临时"
    }
    with closing(sqlite3.connect(database)) as db:
        pending -= registered_fixtures(db, pending)
        listed = dict(_list_receipts(db, observed_utc))
    if pending:
        version = _identity_version(database)
        if all(previous.get(key) == value for key, value in version.items()):
            pending.clear()
    grouped = defaultdict(list)
    for key, row in latest.items():
        if key in listed:
            # Reuse the latest audited original if at least as recent as the index.
            if instant(row["captured_utc"]) >= instant(listed[key]["captured_utc"]):
                listed[key] = row
        elif key in pending or (row["outcome"] == "rejected" and row["reason"] in RETRY_REASONS):
            grouped[row["raw_location"]].append(row)
    for row in listed.values():
        grouped[row["raw_location"]].append(row)
    with transaction(database, "stats_link_audit.csv") as (session, _):
        add_sale_first_fixtures(session)
        report = reconcile_technical_match_links(session, observed_utc)
    names, filters, unavailable = {}, {}, Counter()
    # A retained apif: match can already be queued without a fixture index.
    before = queue_ids() if pending and queue_ids else set()
    with TemporaryDirectory(prefix="stats-retry-fixtures-", dir=database.parent) as temp:
        root = Path(temp)
        for location, receipts in grouped.items():
            original = _local_original(raw_root, location)
            if not _matches_receipt(original, receipts) and read_original is not None:
                original = read_original(location)
            if not _matches_receipt(original, receipts):
                unavailable.update(receipt["reason"] for receipt in receipts)
                continue
            raw, meta = original
            path = root / "api-football" / f"fixture-{len(names)}.json"
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(raw)
            path.with_suffix(".json.meta.json").write_text(json.dumps(meta), encoding="utf-8")
            names[path] = location
            filters[path] = {receipt["provider_fixture_id"] for receipt in receipts}
        updated, _ = refresh_context(
            database,
            root,
            names.__getitem__,
            observed_utc=observed_utc,
            fixture_filters=filters,
            proof_report=report,
            previous_receipts=latest,
        )
    if pending:
        from zucai.sources.base import _atomic_write

        attempted = pending.intersection(set().union(*filters.values()))
        with closing(sqlite3.connect(database)) as db:
            newly_linked = registered_fixtures(db, attempted)
        after = queue_ids() if newly_linked and queue_ids else set()
        receipt = dict(
            **_identity_version(database),
            checked_utc=observed_utc.isoformat(),
            attempted=len(attempted),
            registered=len(newly_linked),
            rejected=len(attempted - newly_linked),
            missing_originals=sorted(pending - attempted),
            new_queue_fixtures=len(newly_linked & (after - before)),
        )
        summary["identity_recheck"] = receipt
        _atomic_write(
            coverage,
            (json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode(),
        )
        report["identity_recheck"] = receipt
    return dict(
        **report,
        index_updates=updated,
        unavailable_originals=sum(unavailable.values()),
        unavailable_by_reason=dict(sorted(unavailable.items())),
    )
