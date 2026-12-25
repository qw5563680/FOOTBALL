"""Read catalogue and public Release pages. Persist observations, never extract a ZIP."""

import csv
import hashlib
import json
import logging
import re
import signal
import threading
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

from zucai.artifact_packages import PACKAGE, _members
from zucai.match_rounds import write_csv
from zucai.stats_release import TAG, sha256

LOG = logging.getLogger(__name__)
PACKAGE_SECONDS = 10 * 60
PER_PACKAGE_SECONDS = 60
PACKAGES = "state/audit/apif_shootout_packages.csv"
PENDING = "state/audit/apif_shootout_pending.csv"
SCAN = "state/audit/apif_shootout_scan.csv"
SCAN_FIELDS = ("processed_utc", "status", "listed", "read", "remaining", "missing")
DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
API_PAGE = re.compile(rf"api-football/{DATE}/(?:stats-)?fixtures_[^/]+\.json")
ORG_PAGE = re.compile(rf"football-data-org/{DATE}/matches_[^/]+\.json")
FINAL = {"apif": "PEN", "fdorg": "FINISHED:PENALTY_SHOOTOUT"}
LIVE = {
    "apif": {"P", "ET", "BT", "1H", "2H", "HT", "LIVE", "INT", "SUSP"},
    "fdorg": {"IN_PLAY", "PAUSED", "SUSPENDED"},
}


def candidate(provider, state, pair):
    return state == FINAL[provider] or (
        isinstance(pair, list) and any(type(n) in (int, float) for n in pair)
    )


def read_page(report, raw):
    provider = report.get("provider", "apif")
    try:
        games = json.loads(raw)["response" if provider == "apif" else "matches"]
        if not isinstance(games, list):
            raise ValueError
    except (ValueError, TypeError, KeyError):
        report["reasons"]["读不开"] += 1
        return
    report["fixtures"] = len(games)
    for row in games:
        try:
            score = row.get("score") or {}
            if provider == "apif":
                fixture = row["fixture"]
                fid = fixture["id"]
                state = (fixture.get("status") or {}).get("short")
                pair = score.get("penalty")
            else:
                fid = row["id"]
                state = f"{row.get('status')}:{score.get('duration')}"
                pair = score.get("penalties")
            if type(fid) is not int or fid <= 0:
                raise ValueError
        except (KeyError, ValueError, TypeError, AttributeError):
            report["reasons"]["比赛字段无效"] += 1
            continue
        if isinstance(pair, dict):
            pair = [pair.get("home"), pair.get("away")]
        elif pair is not None:
            pair = "invalid"
        # Keep the original T215 catalogue format, but do not duplicate entire
        # schedules in the new audit of frequently repeated Release pages.
        if "package" not in report or candidate(provider, state, pair):
            report["observations"].append((fid, state, pair))
        else:
            report["reasons"]["无点球字段"] += 1


def _inventory(store):
    # The releases list embeds the assets, including their SHA256. raw_archives
    # in the technical manifest intentionally omits the T217-1 packages.
    inventory = {}
    for release in store._pages("releases"):
        tag = release["tag_name"]
        if (
            not isinstance(tag, str)
            or not tag.startswith("stats-raw-")
            or not re.fullmatch(TAG, tag)
        ):
            continue
        for asset in release["assets"]:
            name = asset["name"]
            if (
                not isinstance(name, str)
                or not name.startswith("stats-raw-")
                or not name.endswith(".zip")
            ):
                continue
            digest = asset.get("digest") or ""
            if not isinstance(digest, str) or not re.fullmatch("sha256:[0-9a-f]{64}", digest):
                LOG.warning("点球补旧无法核实 %s 的 SHA256", name)
                raise ValueError("长期原件包缺少有效 SHA256")
            inventory.setdefault((name, digest[7:]), (tag, asset["size"]))
    return inventory


def _provider(path, originals):
    if path.endswith(".meta.json"):
        return None
    if originals:
        parts = path.split("/")
        if len(parts) < 4 or parts[-4] != "raw" or "catalogue" in parts:
            return None
        path = "/".join(parts[-3:])
        if ORG_PAGE.fullmatch(path):
            return "fdorg"
    if API_PAGE.fullmatch(path):
        return "apif"
    return None


def _captured(zipped, member, digest):
    try:
        meta = json.loads(zipped.read(member + ".meta.json"))
        at = datetime.fromisoformat(meta["fetched_at_utc"])
        if at.tzinfo and meta["sha256"] == digest:
            return at.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return None


def _package(path, tag, name, digest, now):
    def record(member="", provider=""):
        return dict(
            package=name,
            package_sha256=digest,
            tag=tag,
            path=member,
            provider=provider,
            sha256="",
            stamp="",
            fixtures=0,
            inserted=0,
            skipped=0,
            reasons=Counter(),
            processed_utc=now,
            observations=[],
            fetched_at_utc=None,
        )

    reports = []
    originals = PACKAGE.fullmatch(name)
    with ZipFile(path) as zipped:
        for info in _members(zipped):
            provider = _provider(info.filename, originals)
            if not provider:
                continue
            report = record(info.filename, provider)
            raw = zipped.read(info)
            report["sha256"] = hashlib.sha256(raw).hexdigest()
            report["fetched_at_utc"] = _captured(zipped, info.filename, report["sha256"])
            read_page(report, raw)
            reports.append(report)
    # A verified ZIP with no eligible pages is also complete.
    return reports or [record()]


def _record_scan(path, now, listed, read, missing):
    status = "unavailable" if listed is None else "partial" if missing else "complete"
    remaining = len(missing) if listed is not None else None
    row = dict(
        processed_utc=now,
        status=status,
        listed=listed,
        read=read,
        remaining=remaining,
        missing=json.dumps(missing, separators=(",", ":")),
    )
    write_csv(path, SCAN_FIELDS, [row])
    LOG.info("点球补旧列出 %s 个包，本班读入 %d 个，还剩 %s 个", listed, read, remaining)


class _Deadline(BaseException):
    """A one-shot alarm must escape broad Exception handlers, including logging.emit."""


class _TimerUnavailable(RuntimeError):
    """Do not start transfers when the job cannot enforce a deadline."""


def _stop_read(*_):
    raise _Deadline


@contextmanager
def _remaining_time(deadline):
    # The apis job runs in the main thread on Linux. Never replace another
    # timer or start a download that we cannot interrupt at the deadline.
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise _Deadline
    if (
        not hasattr(signal, "setitimer")
        or threading.current_thread() is not threading.main_thread()
        or any(signal.getitimer(signal.ITIMER_REAL))
    ):
        raise _TimerUnavailable
    previous = signal.signal(signal.SIGALRM, _stop_read)
    try:
        signal.setitimer(signal.ITIMER_REAL, remaining)
        yield
        if monotonic() >= deadline:
            raise _Deadline
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def read_packages(root, store, prior, now):
    """Until the whole listing is available a later ZIP could veto any score."""
    path = root / SCAN
    if store is None:
        if not path.is_file():
            return [], False
        with path.open(encoding="utf-8", newline="") as stream:
            last = next(csv.DictReader(stream), {})
        return [], last.get("status") == "complete"
    seen = {(r["package"], r["package_sha256"]) for r in prior}
    try:
        inventory = _inventory(store)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        LOG.warning("点球补旧列长期库失败，下班再读（%s）", type(exc).__name__)
        _record_scan(path, now, None, 0, [])
        return [], False
    deadline = monotonic() + PACKAGE_SECONDS
    pending = sorted(inventory.keys() - seen)
    reports = []
    with TemporaryDirectory(prefix="shootouts-") as directory:
        dest = Path(directory) / "package.zip"
        for name, digest in pending:
            tag, size = inventory[name, digest]
            try:
                package_deadline = min(deadline, monotonic() + PER_PACKAGE_SECONDS)
                with _remaining_time(package_deadline):
                    store.public(tag, name, dest)
                    if dest.stat().st_size != size or sha256(dest) != digest:
                        raise ValueError("长期原件包大小或 SHA256 不符")
                    pages = _package(dest, tag, name, digest, now)
                reports.extend(pages)
                seen.add((name, digest))
            except _TimerUnavailable:
                LOG.warning("点球补旧无法启用限时读取，剩余包下班再读")
                break
            except _Deadline:
                if monotonic() >= deadline:
                    LOG.warning("点球补旧总时限已到，%s 和剩余包下班再读", name)
                    break
                LOG.warning(
                    "点球补旧跳过 %s，下班再读（单包限时 %d 秒）", name, PER_PACKAGE_SECONDS
                )
            except (
                OSError,
                RuntimeError,
                ValueError,
                KeyError,
                TypeError,
                BadZipFile,
                EOFError,
                ZlibError,
            ) as exc:
                status = getattr(exc, "status_code", None)
                reason = f"HTTP {status}" if status else type(exc).__name__
                LOG.warning("点球补旧跳过 %s，下班再读（%s）", name, reason)
            finally:
                dest.unlink(missing_ok=True)
    missing = sorted(name for name, digest in inventory.keys() - seen)
    _record_scan(path, now, len(inventory), len(pending) - len(missing), missing)
    return reports, not missing
