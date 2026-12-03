"""Offline integrity checks and verifiable historical repair of archived originals.

This module deliberately uses only the standard library so the publisher can also
execute this file directly from a separate source checkout.
"""

import argparse
import csv
import hashlib
import html
import io
import json
import logging
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

SIDECAR = ".meta.json"
MANIFEST = "feed_manifest.json"
AUDIT = "state/audit/archive_originals_repairs.csv"
FIELDS = (
    "run_id",
    "path",
    "sidecar",
    "expected_sha256",
    "before_sha256",
    "after_sha256",
    "source_commit",
    "base_commit",
)
SHA = re.compile(r"[0-9a-f]{64}\Z")
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
LOG = logging.getLogger(__name__)
RECHECKOUT_MESSAGE = "已按换行规则重新检出"


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate_json_key")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=unique)


def _safe(key):
    return (
        isinstance(key, str)
        and bool(key)
        and not key.startswith("/")
        and not any(c in key for c in "\\:")
        and not any(ord(c) < 32 or ord(c) == 127 for c in key)
        and all(part not in ("", ".", "..", ".git") for part in key.split("/"))
        and PurePosixPath(key).as_posix() == key
    )


def _git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if result.returncode:
        # Do not expose checkout credentials, remote URLs, or provider responses.
        raise ValueError("git_history_unavailable")
    return result.stdout


class _Archive:
    def __init__(self, root, candidate="WORKTREE", *, require_commit=False):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError("archive_directory_missing")
        self.candidate = candidate
        self.entries = {}
        self.cache = {}
        if candidate == "WORKTREE":
            for folder, directories, files in os.walk(self.root, followlinks=False):
                directories[:] = [name for name in directories if name != ".git"]
                for name in [*directories, *files]:
                    path = Path(folder) / name
                    if path.is_symlink():
                        self.entries[path.relative_to(self.root).as_posix()] = ("120000", None)
                for name in files:
                    path = Path(folder) / name
                    key = path.relative_to(self.root).as_posix()
                    self.entries.setdefault(key, ("100644", None))
        else:
            top = _git(self.root, "rev-parse", "--show-toplevel").decode().strip()
            if Path(top).resolve() != self.root:
                raise ValueError("archive_must_be_git_root")
            if candidate == "INDEX":
                records = _git(self.root, "ls-files", "--stage", "-z")
            else:
                try:
                    self.candidate = (
                        _git(self.root, "rev-parse", "--verify", f"{candidate}^{{commit}}")
                        .decode()
                        .strip()
                    )
                except ValueError:
                    if require_commit:
                        raise
                    self.candidate = (
                        _git(self.root, "rev-parse", "--verify", f"{candidate}^{{tree}}")
                        .decode()
                        .strip()
                    )
                records = _git(self.root, "ls-tree", "-r", "-z", self.candidate)
            for record in records.split(b"\x00"):
                if not record:
                    continue
                header, key = record.split(b"\t", 1)
                mode, middle, final = header.decode("ascii").split()
                key = key.decode("utf-8")
                if candidate == "INDEX":
                    if final != "0" or key in self.entries:
                        raise ValueError("unmerged_git_index")
                    oid = middle
                else:
                    if middle != "blob":
                        continue
                    oid = final
                self.entries[key] = (mode, oid)

    def read(self, key):
        if not _safe(key):
            raise ValueError("unsafe_archive_path")
        if key not in self.entries:
            raise ValueError("file_missing")
        mode, oid = self.entries[key]
        if mode not in ("100644", "100755"):
            raise ValueError("symbolic_link_or_nonregular_file")
        if key not in self.cache:
            if self.candidate == "WORKTREE":
                path = self.root / key
                if any(p.is_symlink() for p in [path, *path.parents] if p != self.root.parent):
                    raise ValueError("symbolic_link_or_nonregular_file")
                if not path.is_file() or not path.resolve().is_relative_to(self.root):
                    raise ValueError("unsafe_archive_path")
                return path.read_bytes()
            else:
                self.cache[key] = _git(self.root, "cat-file", "blob", oid)
        return self.cache[key]


def _issue(path, reason, *, expected=None, actual=None, sidecar=None):
    return dict(
        path=path,
        sidecar=sidecar if sidecar is not None else path + SIDECAR,
        reason=reason,
        expected_sha256=expected,
        actual_sha256=actual,
    )


def _same(old, current, key):
    if key not in old.entries or key not in current.entries:
        return False
    old_mode, oid = old.entries[key]
    mode, current_oid = current.entries[key]
    if old_mode not in ("100644", "100755") or mode not in ("100644", "100755"):
        return False
    if current.candidate != "WORKTREE":
        return old_mode == mode and oid == current_oid
    raw = current.read(key)
    # Compare exact checkout bytes to Git's object ID without one cat-file
    # process per old original. INDEX/tree candidates compare object IDs only.
    digest = hashlib.sha1() if len(oid) == 40 else hashlib.sha256()
    digest.update(f"blob {len(raw)}\0".encode("ascii"))
    digest.update(raw)
    return digest.hexdigest() == oid


def _scan(archive, sidecars=None):
    records, issues = {}, []
    if sidecars is None:
        sidecars = sorted(key for key in archive.entries if key.endswith(SIDECAR))
    for key, (mode, _) in sorted(archive.entries.items()):
        if mode == "120000" and not key.endswith(SIDECAR) and key + SIDECAR not in archive.entries:
            issues.append(_issue(key, "symbolic_link_or_nonregular_file"))
    for sidecar in sidecars:
        path = sidecar[: -len(SIDECAR)]
        expected = actual = None
        try:
            metadata = _json(archive.read(sidecar))
            if not isinstance(metadata, dict) or not isinstance(metadata.get("sha256"), str):
                raise ValueError("invalid_sidecar_sha256")
            expected = metadata["sha256"]
            if not SHA.fullmatch(expected):
                raise ValueError("invalid_sidecar_sha256")
            actual = _sha(archive.read(path))
            records[path] = dict(sidecar=sidecar, expected=expected, actual=actual)
            if actual != expected:
                raise ValueError("sha256_mismatch")
        except (OSError, UnicodeError, ValueError, TypeError):
            # The reason is stable and contains no untrusted metadata text.
            if expected is not None and SHA.fullmatch(expected) and actual is not None:
                reason = "sha256_mismatch"
            elif path not in archive.entries:
                reason = "original_missing"
            elif (
                archive.entries.get(sidecar, (None,))[0] == "120000"
                or archive.entries.get(path, (None,))[0] == "120000"
            ):
                reason = "symbolic_link_or_nonregular_file"
            else:
                reason = "invalid_sidecar_or_original"
            issues.append(_issue(path, reason, expected=expected, actual=actual, sidecar=sidecar))
    return records, issues, len(sidecars)


def _report(operation, checked, issues, **extra):
    return dict(
        schema_version=1,
        operation=operation,
        status="ok" if not issues else "mismatch",
        checked=checked,
        mismatch_count=len(issues),
        issues=issues,
        **extra,
    )


def _recheckout_original(archive, issue):
    path = issue["path"]
    expected = issue["expected_sha256"]
    try:
        before = archive.read(path)
        normalized = before.replace(b"\r\n", b"\n")
        if _sha(before) != issue["actual_sha256"] or _sha(normalized) != expected:
            return False
        root = archive.root
        if Path(_git(root, "rev-parse", "--show-toplevel").decode().strip()).resolve() != root:
            return False

        literal = "--literal-pathspecs"
        entry, eol, indexed_path = (
            _git(root, literal, "ls-files", "--stage", "--eol", "-z", "--", path)
            .removesuffix(b"\0")
            .split(b"\t")
        )
        mode, oid, stage = entry.split()
        if (
            indexed_path != path.encode("utf-8")
            or mode not in (b"100644", b"100755")
            or stage != b"0"
            or eol.rpartition(b"attr/")[2].strip() != b"-text"
        ):
            return False
        attrs = _git(root, "check-attr", "--all", "-z", "--", path).split(b"\0")
        attributes = dict(zip(attrs[1::3], attrs[2::3], strict=True))
        if attributes.get(b"text") != b"unset" or b"filter" in attributes:
            return False
        blob = oid.decode("ascii")
        if _git(root, "cat-file", "blob", blob) != normalized:
            return False
        # Materialize Git's checkout bytes for the proven object before replacing the
        # file. Attributes such as ident or working-tree-encoding can also alter bytes.
        checkout = _git(root, "cat-file", "--filters", f"--path={path}", blob)
        if checkout != normalized:
            return False
        if archive.read(path) != before:
            return False
        destination = _destination(root, path)
        _atomic_write(destination, checkout, mode=stat.S_IMODE(destination.stat().st_mode))
        return _sha(archive.read(path)) == expected
    except (OSError, ValueError):
        return False


def scan(archive, *, read_only=False):
    """Check archived originals and recover proven line-ending drift on the collection runner."""
    worktree = _Archive(archive)
    _, issues, checked = _scan(worktree)
    if (
        issues
        and not read_only
        and sys.platform == "win32"
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "self-hosted"
        and os.environ.get("GITHUB_JOB") == "sporttery"
    ):
        remaining, rechecked_out = [], []
        for issue in issues:
            if issue["reason"] == "sha256_mismatch" and _recheckout_original(worktree, issue):
                path = issue["path"]
                rechecked_out.append({"path": path, "message": RECHECKOUT_MESSAGE})
                LOG.info("%s：%s", RECHECKOUT_MESSAGE, json.dumps(path, ensure_ascii=True)[1:-1])
            else:
                remaining.append(issue)
        if rechecked_out:
            return _report("scan", checked, remaining, rechecked_out=rechecked_out)
    return _report("scan", checked, issues)


def _history(root, base, path, expected):
    for commit in _git(root, "log", "--format=%H", base, "--", path).decode().splitlines():
        # A version may have survived many unrelated commits before corruption.
        # Its nearest trustworthy snapshot is then the bad change's parent,
        # rather than the much older commit which first introduced these bytes.
        versions = _git(root, "rev-list", "--parents", "-n", "1", commit).decode().split()
        for version in versions:
            try:
                raw = _git(root, "show", f"{version}:{path}")
            except ValueError:
                continue
            if _sha(raw) == expected:
                return version, raw
    return None


def _audit_rows(raw):
    if raw is None:
        return []
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True)
    if reader.fieldnames != list(FIELDS):
        raise ValueError("invalid_repair_audit")
    rows = list(reader)
    if any(None in row or any(value is None for value in row.values()) for row in rows):
        raise ValueError("invalid_repair_audit")
    return rows


def _append_audit(previous, rows):
    _audit_rows(previous)
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, FIELDS, lineterminator="\n")
    if previous is None:
        writer.writeheader()
    elif previous and not previous.endswith(b"\n"):
        raise ValueError("invalid_repair_audit_ending")
    writer.writerows(rows)
    return (previous or b"") + stream.getvalue().encode("utf-8")


def _json_spans(raw):
    """Locate JSON value tokens while preserving every unrelated original byte."""
    value = _json(raw)
    if not isinstance(value, dict) or not isinstance(value.get("files"), dict):
        raise ValueError("invalid_feed_manifest")
    text = raw.decode("utf-8")
    decoder = json.JSONDecoder()
    spans, closes = {}, {}

    def whitespace(index):
        while index < len(text) and text[index].isspace():
            index += 1
        return index

    def visit(index, trail):
        start = whitespace(index)
        if text[start] == "{":
            index = whitespace(start + 1)
            while text[index] != "}":
                key, index = decoder.raw_decode(text, index)
                index = whitespace(index)
                if text[index] != ":":
                    raise ValueError("invalid_feed_manifest")
                index = visit(index + 1, (*trail, key))
                index = whitespace(index)
                if text[index] == ",":
                    index = whitespace(index + 1)
                else:
                    break
            closes[trail] = index
            end = index + 1
        else:
            _, end = decoder.raw_decode(text, start)
        spans[trail] = (start, end)
        return end

    visit(0, ())
    return value, text, spans, closes


def _manifest_patch(previous, replacements, audit_sha):
    manifest, text, spans, closes = _json_spans(previous)
    patches = []
    for key, value in {**replacements, AUDIT: audit_sha}.items():
        if not _safe(key) or not SHA.fullmatch(value):
            raise ValueError("invalid_manifest_repair")
        old = manifest["files"].get(key)
        if key != AUDIT and (not isinstance(old, str) or not SHA.fullmatch(old)):
            raise ValueError("original_missing_from_manifest")
        token = json.dumps(value)
        if key in manifest["files"]:
            start, end = spans[("files", key)]
            patches.append((start, end, token))
        else:
            # Only the fixed audit path may be newly registered. No reserialization.
            end = closes[("files",)]
            addition = ("," if manifest["files"] else "") + json.dumps(key) + ":" + token
            patches.append((end, end, addition))
    for start, end, replacement in sorted(patches, reverse=True):
        text = text[:start] + replacement + text[end:]
    result = text.encode("utf-8")
    updated = _json(result)
    expected = {**manifest["files"], **replacements, AUDIT: audit_sha}
    if updated["files"] != expected:
        raise ValueError("manifest_patch_failed")
    return result


def _atomic_write(path, raw, *, mode=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".originals-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
        if mode is not None:
            os.chmod(name, mode)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _destination(root, key):
    if not _safe(key):
        raise ValueError("unsafe_archive_path")
    path = root / key
    if any(part.is_symlink() for part in [path, *path.parents] if part != root.parent):
        raise ValueError("symbolic_link_or_nonregular_file")
    if not path.resolve().is_relative_to(root):
        raise ValueError("unsafe_archive_path")
    return path


def repair(archive, run_id):
    """Restore only exact sidecar-hashed historical bytes and a local manifest patch."""
    if not RUN_ID.fullmatch(run_id):
        raise ValueError("invalid_run_id")
    current = _Archive(archive)
    base = _Archive(archive, "HEAD", require_commit=True)
    records, issues, checked = _scan(current)
    changed, unresolved = [], []
    # Sidecars are the trust root. A pending edit cannot authorize its own repair.
    for item in issues:
        path, sidecar = item["path"], item["sidecar"]
        try:
            if sidecar not in base.entries or current.read(sidecar) != base.read(sidecar):
                raise ValueError("sidecar_not_committed_or_changed")
            metadata = _json(base.read(sidecar))
            expected = metadata.get("sha256") if isinstance(metadata, dict) else None
            if not isinstance(expected, str) or not SHA.fullmatch(expected):
                raise ValueError("invalid_committed_sidecar")
            # Never turn a legitimate pending import/edit into a historical repair.
            before = base.read(path)
            if _sha(before) == expected:
                raise ValueError("committed_original_already_trusted")
            if path in current.entries and current.read(path) != before:
                raise ValueError("original_has_pending_changes")
            found = _history(current.root, base.candidate, path, expected)
            if found is None:
                raise ValueError("matching_history_not_found")
            source_commit, raw = found
            row = dict(
                run_id=run_id,
                path=path,
                sidecar=sidecar,
                expected_sha256=expected,
                before_sha256=_sha(before),
                after_sha256=expected,
                source_commit=source_commit,
                base_commit=base.candidate,
            )
            changed.append((row, raw))
        except (OSError, UnicodeError, ValueError) as exc:
            unresolved.append(
                {**item, "reason": str(exc) if isinstance(exc, ValueError) else "read_failed"}
            )
    if changed:
        for key in (MANIFEST, AUDIT):
            if key in base.entries:
                if key not in current.entries or current.read(key) != base.read(key):
                    raise ValueError("repair_manifest_or_audit_has_pending_changes")
            elif key in current.entries:
                raise ValueError("repair_audit_has_pending_changes")
        old_audit = base.read(AUDIT) if AUDIT in base.entries else None
        new_audit = _append_audit(old_audit, [row for row, _ in changed])
        new_manifest = _manifest_patch(
            base.read(MANIFEST),
            {row["path"]: row["after_sha256"] for row, _ in changed},
            _sha(new_audit),
        )
        updates = {row["path"]: raw for row, raw in changed}
        updates.update({AUDIT: new_audit, MANIFEST: new_manifest})
        destinations = {key: _destination(current.root, key) for key in updates}
        previous = {key: current.read(key) if key in current.entries else None for key in updates}
        try:
            for key, raw in updates.items():
                _atomic_write(destinations[key], raw)
        except BaseException:
            for key, raw in previous.items():
                path = destinations[key]
                if raw is None:
                    path.unlink(missing_ok=True)
                else:
                    _atomic_write(path, raw)
            raise
    result = _report(
        "repair", checked, unresolved, repaired=len(changed), unresolved=len(unresolved)
    )
    result["status"] = "partial" if unresolved else "ok"
    result["details"] = [row for row, _ in changed]
    return result


def _verified_repairs(base, candidate, modified):
    if not modified:
        return set()
    if AUDIT not in candidate.entries:
        return set()
    previous = base.read(AUDIT) if AUDIT in base.entries else None
    current = candidate.read(AUDIT)
    old_rows, rows = _audit_rows(previous), _audit_rows(current)
    if rows[: len(old_rows)] != old_rows or (
        previous is not None and not current.startswith(previous)
    ):
        raise ValueError("repair_audit_history_changed")
    additions = rows[len(old_rows) :]
    if len(additions) != len(modified):
        raise ValueError("repair_audit_does_not_match_changes")
    seen = set()
    replacements = {}
    for row in additions:
        path = row["path"]
        if path not in modified or path in seen or not RUN_ID.fullmatch(row["run_id"]):
            raise ValueError("invalid_repair_authorization")
        seen.add(path)
        sidecar = path + SIDECAR
        if row["sidecar"] != sidecar or candidate.read(sidecar) != base.read(sidecar):
            raise ValueError("repair_sidecar_changed")
        metadata = _json(base.read(sidecar))
        expected = metadata.get("sha256") if isinstance(metadata, dict) else None
        if not isinstance(expected, str) or not SHA.fullmatch(expected):
            raise ValueError("invalid_committed_sidecar")
        before, after = base.read(path), candidate.read(path)
        if _sha(before) == expected or _sha(after) != expected:
            raise ValueError("repair_is_not_trusted_restoration")
        found = _history(base.root, base.candidate, path, expected)
        if found is None:
            raise ValueError("matching_history_not_found")
        source_commit, raw = found
        if (
            after != raw
            or row["base_commit"] != base.candidate
            or row["source_commit"] != source_commit
            or row["expected_sha256"] != expected
            or row["after_sha256"] != expected
            or row["before_sha256"] != _sha(before)
        ):
            raise ValueError("repair_receipt_does_not_match_history")
        replacements[path] = expected
    # A receipt is evidence, never a general manifest editing permission.
    if candidate.read(MANIFEST) != _manifest_patch(
        base.read(MANIFEST), replacements, _sha(current)
    ):
        raise ValueError("repair_manifest_has_unrelated_changes")
    if current != _append_audit(previous, additions):
        raise ValueError("repair_audit_bytes_changed")
    return seen


def guard(archive, base="HEAD", candidate="WORKTREE"):
    """Protect both original bytes and committed sidecars before commit or push."""
    old = _Archive(archive, base, require_commit=True)
    current = _Archive(archive, candidate)
    issues = []
    modified = set()
    changed_sidecars = set()
    for sidecar in sorted(key for key in old.entries if key.endswith(SIDECAR)):
        path = sidecar[: -len(SIDECAR)]
        for key in (sidecar, path):
            try:
                if key not in old.entries and key not in current.entries:
                    # An old orphan is a scan warning, not a deletion in this run.
                    continue
                if key not in current.entries:
                    raise ValueError("archived_file_deleted")
                if not _same(old, current, key):
                    changed_sidecars.add(sidecar)
                    if key == path:
                        modified.add(path)
                    else:
                        raise ValueError("archived_sidecar_modified")
            except (OSError, UnicodeError, ValueError) as exc:
                issues.append(
                    _issue(
                        key,
                        str(exc) if isinstance(exc, ValueError) else "read_failed",
                        sidecar=sidecar,
                    )
                )
    candidate_sidecars = {key for key in current.entries if key.endswith(SIDECAR)}
    changed_sidecars.update(candidate_sidecars - old.entries.keys())
    _, scan_issues, _ = _scan(current, sorted(changed_sidecars & candidate_sidecars))
    checked = len(candidate_sidecars)
    verified = set()
    if modified:
        try:
            verified = _verified_repairs(old, current, modified)
        except (OSError, UnicodeError, ValueError, csv.Error):
            # Keep the actual original paths prominent even if receipt validation fails.
            verified = set()
        for path in sorted(modified - verified):
            issues.append(_issue(path, "archived_original_modified"))
    # A pre-existing damaged archive is reported by scan, but must not block an
    # unrelated daily run. New/changed pairs, however, must be independently valid.
    for item in scan_issues:
        sidecar, path = item["sidecar"], item["path"]
        unchanged = False
        if sidecar in old.entries and path in old.entries:
            try:
                unchanged = _same(old, current, sidecar) and _same(old, current, path)
            except (OSError, ValueError):
                pass
        if not unchanged and not any(row["path"] == path for row in issues):
            issues.append(item)
    result = _report("guard", checked, issues, verified_repairs=len(verified))
    result["base_commit"] = old.candidate
    result["candidate"] = current.candidate
    return result


def write_summary(report, path):
    """Append escaped failures and recoveries to the caller's step summary.

    No environment variables are read and no source archive is modified. Each
    issue is also logged with an escaped relative path, never provider metadata.
    """
    issues = report.get("issues", [])
    lines = []
    if issues:
        lines.append(f"\n### 存档原件校验不符：{len(issues)} 份\n\n")
        for item in issues:
            name = json.dumps(item["path"], ensure_ascii=True)
            reason = str(item["reason"])
            LOG.warning("存档原件校验不符：%s (%s)", name, json.dumps(reason, ensure_ascii=True))
            lines.append(f"- <code>{html.escape(name)}</code>：{html.escape(reason)}\n")
    if rechecked_out := report.get("rechecked_out"):
        lines.append("\n")
        for item in rechecked_out:
            name = html.escape(json.dumps(item["path"], ensure_ascii=True)[1:-1])
            lines.append(f"- {RECHECKOUT_MESSAGE}：<code>{name}</code>\n")
    if lines:
        with Path(path).open("a", encoding="utf-8", newline="") as stream:
            stream.writelines(lines)


def _report_destination(archive, report):
    """A report can never overwrite the archive being inspected or Git state."""
    root = Path(archive).resolve()
    target = Path(report).resolve()
    if ".git" in target.parts or ".git" in Path(report).absolute().parts:
        raise ValueError("unsafe_report_destination")
    if not target.is_relative_to(root):
        return
    key = target.relative_to(root).as_posix()
    if target.exists() or not _safe(key) or key.endswith(SIDECAR) or key in (MANIFEST, AUDIT):
        raise ValueError("unsafe_report_destination")
    current = _Archive(root)
    if key + SIDECAR in current.entries:
        raise ValueError("unsafe_report_destination")
    try:
        previous = _Archive(root, "HEAD", require_commit=True)
    except ValueError:
        previous = None  # Scan also supports a plain, non-Git restored archive.
    if previous is not None and (key in previous.entries or key + SIDECAR in previous.entries):
        raise ValueError("unsafe_report_destination")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("scan", "guard", "repair"):
        item = subparsers.add_parser(command)
        item.add_argument("--archive", type=Path, required=True)
        item.add_argument("--report", type=Path)
        if command == "guard":
            item.add_argument("--base", default="HEAD")
            item.add_argument("--candidate", default="WORKTREE")
        if command == "repair":
            item.add_argument("--run-id", required=True)
    args = parser.parse_args(argv)
    if args.report:
        try:
            _report_destination(args.archive, args.report)
        except (OSError, UnicodeError, ValueError):
            sys.stdout.write("report: unsafe_report_destination\n")
            return 1
    try:
        if args.command == "guard":
            report = guard(args.archive, args.base, args.candidate)
        elif args.command == "repair":
            report = repair(args.archive, args.run_id)
        else:
            report = scan(args.archive, read_only=True)
    except (OSError, UnicodeError, ValueError, csv.Error):
        report = _report(args.command, 0, [_issue(".", "archive_operation_failed")])
    if args.report:
        _atomic_write(
            args.report, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        )
    for issue in report["issues"]:
        # JSON escaping keeps malicious file names from injecting terminal control lines.
        sys.stdout.write(
            json.dumps(issue["path"], ensure_ascii=True) + ": " + issue["reason"] + "\n"
        )
    return int(
        bool(report["issues"])
        and (args.command == "guard" or report["issues"][0]["reason"] == "archive_operation_failed")
    )


if __name__ == "__main__":
    raise SystemExit(main())
