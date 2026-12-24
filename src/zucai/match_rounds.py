"""Persist provider schedule facts, following only recorded, one-hop match identities."""

import csv
import io
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import event, select

from zucai.models import MatchRound
from zucai.sources.base import _atomic_write

CHANGE_FIELDS = (
    "match_id",
    "provider_match_id",
    "previous_id",
    "old_round",
    "old_matchday",
    "round_label",
    "matchday",
    "captured_utc",
    "origin_sha256",
    "reason",
)


def write_csv(path, fields, entries):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    writer.writerows(entries)
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, buf.getvalue().encode())


def append_changes(path, changes, fields=CHANGE_FIELDS, *, deduplicate=False):
    if not changes:
        return
    previous = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != list(fields):
                raise ValueError(f"{path.name} 变更审计字段不符")
            previous = list(reader)
    if deduplicate:
        seen = {tuple(row[k] for k in fields) for row in previous}
        changes = [
            row
            for row in changes
            if tuple("" if row.get(k) is None else str(row[k]) for k in fields) not in seen
        ]
    if changes:
        write_csv(path, fields, previous + changes)


class RoundTargets:
    """Index one capture at a time, or the whole archive for offline backfill."""

    def __init__(self, db, keys=None):
        sql = "SELECT match_id,counterpart_id FROM matches"
        params = ()
        if keys is not None and len(keys) <= 400:
            marks = ",".join("?" for _ in keys)
            sql += f" WHERE match_id IN ({marks}) OR counterpart_id IN ({marks})"
            params = (*keys, *keys)
        self.matches = dict(db.execute(sql, params))
        self.reverse = defaultdict(list)
        self.links = defaultdict(set)
        for key, other in self.matches.items():
            if other:
                self.reverse[other].append(key)
        for key, other in db.execute(
            "SELECT provider_match_id,counterpart_id FROM result_source_links"
        ):
            self.links[key].add(other)
            self.links[other].add(key)
        if params:
            # The import target can be a transient FD link. A stored pointer can
            # also refer to an ID without its own row, so check actual existence.
            related = set(self.matches.values()) - {None}
            for key in keys:
                related.update(self.links.get(key, ()))
            self.matches.update(
                (row[0], None)
                for row in db.execute(
                    "SELECT match_id FROM matches WHERE match_id IN ("
                    + ",".join("?" for _ in related)
                    + ")",
                    tuple(related),
                )
                if row[0] not in self.matches
            )

    def resolve(self, key, target=None):
        found = {}
        if key in self.matches:
            found[key] = "own_row"
        if target in self.matches:
            found.setdefault(target, "import_target")
        other = self.matches.get(key)
        if other in self.matches:
            found.setdefault(other, "counterpart")
        for match in self.reverse.get(key, ()):
            found.setdefault(match, "points_here")
        for match in sorted(self.links.get(key, ())):
            if match in self.matches:
                found.setdefault(match, "result_link")
        return found


def store_rounds(session, observations, seen, sha, audit_dir):
    if not observations:
        return
    session.flush()
    keys = {k for _, key, target in observations for k in (key, target)}
    index = RoundTargets(session.connection().connection.driver_connection, keys)
    provider = observations[0][0].provider
    updates = {}
    for game, key, target in observations:
        for match, via in index.resolve(key, target).items():
            updates.setdefault(match, []).append((key, via, game.round_label, game.matchday))
    changes = []
    existing = {
        row.match_id: row
        for row in session.scalars(
            select(MatchRound).where(
                MatchRound.provider == provider, MatchRound.match_id.in_(updates)
            )
        )
    }
    for match, values in updates.items():
        for key, via, label, day in values:
            old = existing.get(match)
            if old is None:
                row = MatchRound(
                    match_id=match,
                    provider=provider,
                    provider_match_id=key,
                    round_label=label,
                    matchday=day,
                    via=via,
                    captured_utc=seen,
                    origin_sha256=sha,
                )
                session.add(row)
                existing[match] = row
                continue
            conflict = old.provider_match_id != key
            if not conflict and (old.round_label, old.matchday) == (label, day):
                continue
            prior = old.captured_utc
            stale = seen < (datetime.fromisoformat(prior) if isinstance(prior, str) else prior)
            changes.append(
                dict(
                    match_id=match,
                    provider_match_id=key,
                    previous_id=old.provider_match_id,
                    old_round=old.round_label,
                    old_matchday=old.matchday,
                    round_label=label,
                    matchday=day,
                    captured_utc=seen.astimezone(UTC).isoformat(),
                    origin_sha256=sha,
                    reason="同一行两个编号" if conflict else "较早观察" if stale else "轮次变更",
                )
            )
            if not conflict and not stale:
                old.round_label, old.matchday, old.via = label, day, via
                old.captured_utc, old.origin_sha256 = seen, sha
    session.flush()
    if changes:
        queue_audit(session, audit_dir, f"{provider}_round_changes.csv", CHANGE_FIELDS, changes)


def queue_audit(session, audit_dir, filename, fields, changes, *, deduplicate=False):
    folder = (
        Path(audit_dir)
        if audit_dir
        else Path(session.get_bind().url.database or ".").parent / "state/audit"
    )
    pending = session.info.setdefault("provider_audits", defaultdict(list))
    pending[folder / filename, fields, deduplicate].extend(changes)
    if not event.contains(session, "after_commit", _commit):
        event.listen(session, "after_commit", _commit)
        event.listen(session, "after_rollback", _rollback)


def _commit(session):
    if not session.in_nested_transaction():
        for (path, fields, deduplicate), changes in session.info.pop("provider_audits", {}).items():
            append_changes(path, changes, fields, deduplicate=deduplicate)


def _rollback(session):
    if not session.in_nested_transaction():
        session.info.pop("provider_audits", None)
