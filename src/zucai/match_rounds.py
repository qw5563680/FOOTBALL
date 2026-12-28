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


def season_index(rows):
    """Both the APIF key and a retained counterpart can be the only stored row."""
    seasons, latest = {}, {}
    for match, key, season, captured in rows:
        if type(season) is not int:
            continue
        # A newly linked counterpart can hold an older observation of the same fixture.
        # SQLite and the pregame file need the same answer regardless of read order.
        if match != key:
            seasons[match] = season
        if key not in latest or (captured, match) > latest[key]:
            latest[key] = (captured, match)
            seasons[key] = season
    return seasons


def stored_seasons(db):
    # Frozen training databases can predate either the table or the column.
    if not any(row[1] == "season" for row in db.execute("PRAGMA table_info(match_rounds)")):
        return {}
    return season_index(
        db.execute(
            "SELECT match_id,provider_match_id,season,captured_utc FROM match_rounds "
            "WHERE provider='apif' AND season IS NOT NULL"
        )
    )


def session_seasons(session):
    if "apif_round_seasons" not in session.info:
        session.flush()
        db = session.connection().connection.driver_connection
        session.info["apif_round_seasons"] = stored_seasons(db)
    return session.info["apif_round_seasons"]


class RoundTargets:
    """Index one capture at a time, or the whole archive for offline backfill."""

    def __init__(self, db, keys=None):
        sql = "SELECT match_id,counterpart_id,league FROM matches"
        params = ()
        if keys is not None and len(keys) <= 400:
            marks = ",".join("?" for _ in keys)
            sql += f" WHERE match_id IN ({marks}) OR counterpart_id IN ({marks})"
            params = (*keys, *keys)
        self.matches, self.leagues = {}, {}
        for key, other, league in db.execute(sql, params):
            self.matches[key], self.leagues[key] = other, league
        self.reverse = defaultdict(list)
        self.links = defaultdict(set)
        for key, other in self.matches.items():
            if other:
                self.reverse[other].append(key)
        from zucai.result_source_links import current_pairs

        for key, other in current_pairs(db, keys):
            self.links[key].add(other)
            self.links[other].add(key)
        if params:
            # The import target can be a transient FD link. A stored pointer can
            # also refer to an ID without its own row, so check actual existence.
            related = set(self.matches.values()) - {None}
            for key in keys:
                related.update(self.links.get(key, ()))
            for key, league in db.execute(
                "SELECT match_id,league FROM matches WHERE match_id IN ("
                + ",".join("?" for _ in related)
                + ")",
                tuple(related),
            ):
                self.matches.setdefault(key, None)
                self.leagues[key] = league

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


def store_rounds(session, observations, seen, sha, audit_dir, *, insert_only=False):
    if not observations:
        return
    session.flush()
    keys = {k for _, key, target in observations for k in (key, target)}
    index = RoundTargets(session.connection().connection.driver_connection, keys)
    provider = observations[0][0].provider
    updates = {}
    for game, key, target in observations:
        for match, via in index.resolve(key, target).items():
            updates.setdefault(match, []).append((key, via, game))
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
        # Pinned reschedule pages may supply missing rounds, but must not backfill
        # seasons or refresh the evidence of already archived rounds.
        if insert_only and match in existing:
            continue
        for key, via, game in values:
            label, day = game.round_label, game.matchday
            season = game.season if provider == "apif" else None
            mismatch = season is not None and game.league != index.leagues[match]
            if mismatch:
                season = None
            old = existing.get(match)
            conflict = old is not None and old.provider_match_id != key
            if old is None:
                row = MatchRound(
                    match_id=match,
                    provider=provider,
                    provider_match_id=key,
                    round_label=label,
                    matchday=day,
                    season=season,
                    via=via,
                    captured_utc=seen,
                    origin_sha256=sha,
                )
                session.add(row)
                existing[match] = row
                if not mismatch:
                    continue
            if old and not conflict and old.season is None:
                # Filling a missing fact does not re-date the original round.
                old.season = season
            round_change = old and (old.round_label, old.matchday) != (label, day)
            season_change = old and season is not None and old.season != season
            # Backfill audits existing mismatches. A repeat capture alone is not a change.
            if not (conflict or (mismatch and old is None) or round_change or season_change):
                continue
            prior = old.captured_utc if old else seen
            stale = seen < (datetime.fromisoformat(prior) if isinstance(prior, str) else prior)
            reasons = []
            if conflict:
                reasons.append("同一行两个编号")
            elif stale:
                reasons.append("较早观察")
            elif round_change:
                reasons.append("轮次变更")
            if mismatch:
                reasons.append("赛事不符，不存赛季")
            elif season_change and not conflict:
                reasons.append(f"赛季变更 {old.season}→{season}")
            changes.append(
                dict(
                    match_id=match,
                    provider_match_id=key,
                    previous_id=old.provider_match_id if old else None,
                    old_round=old.round_label if old else None,
                    old_matchday=old.matchday if old else None,
                    round_label=label,
                    matchday=day,
                    captured_utc=seen.astimezone(UTC).isoformat(),
                    origin_sha256=sha,
                    reason="，".join(reasons),
                )
            )
            if not conflict and not stale and (round_change or season_change):
                if season_change:
                    old.season = season
                old.round_label, old.matchday, old.via = label, day, via
                old.captured_utc, old.origin_sha256 = seen, sha
    session.flush()
    session.info.pop("apif_round_seasons", None)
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
