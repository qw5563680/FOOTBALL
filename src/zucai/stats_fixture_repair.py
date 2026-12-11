"""Retry rejected technical fixture links using the same archived originals."""

import hashlib
import json
import re
import zipfile
import zlib
from collections import Counter, defaultdict
from contextlib import ExitStack, contextmanager
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from zucai.github_api import GitHubRateLimited
from zucai.sources.apif_stats import envelope, instant
from zucai.stats_archive import validate_asset
from zucai.stats_context import _scope, refresh_context
from zucai.stats_link import reconcile_technical_match_links
from zucai.stats_link_gaps import latest_fixture_audit
from zucai.stats_release import sha256
from zucai.stats_storage import transaction

RETRY_REASONS = {"多对一", "候选不全", "同窗冲突"}
_RELEASE_LOCATION = re.compile(
    r"release:(stats-raw-[0-9-]+)/(stats-raw-[A-Za-z0-9_.-]+\.zip)#"
    r"(api-football/[0-9-]{10}/[A-Za-z0-9_.-]+\.json)"
)


@contextmanager
def fixture_originals(raw_archives, release):
    """Read archived bytes through the current Release transport or a local equivalent."""
    descriptors = {(asset["tag"], asset["name"]): asset for asset in raw_archives}
    cached = {}
    with TemporaryDirectory(prefix="stats-fixture-repair-") as temp, ExitStack() as stack:

        def read(location):
            match = _RELEASE_LOCATION.fullmatch(location)
            if match is None:
                return None
            tag, name, member = match.groups()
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


def retry_fixture_links(database, raw_root, *, read_original=None, observed_utc):
    """Recover links using archived receipts, retaining unresolved evidence by reason."""
    database, raw_root = Path(database), Path(raw_root)
    latest = latest_fixture_audit(database, observed_utc)
    grouped = defaultdict(list)
    for row in latest.values():
        if row["outcome"] == "rejected" and row["reason"] in RETRY_REASONS:
            grouped[row["raw_location"]].append(row)
    with transaction(database, "stats_link_audit.csv") as (session, _):
        report = reconcile_technical_match_links(session, observed_utc)
    names, filters, unavailable = {}, {}, Counter()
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
    return dict(
        **report,
        index_updates=updated,
        unavailable_originals=sum(unavailable.values()),
        unavailable_by_reason=dict(sorted(unavailable.items())),
    )
