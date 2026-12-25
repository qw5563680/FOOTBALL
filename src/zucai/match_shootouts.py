"""Keep shootout scores separate from regular-time results and verify their direction."""

from collections import Counter, defaultdict
from datetime import UTC, datetime

from sqlalchemy import select

from zucai.match_rounds import RoundTargets, queue_audit
from zucai.models import Match, MatchShootout

CHANGE_FIELDS = (
    "match_id",
    "provider_match_id",
    "previous_id",
    "old_home",
    "old_away",
    "home_penalties",
    "away_penalties",
    "captured_utc",
    "origin_sha256",
    "reason",
)


def store_shootouts(session, observations, *, audit_dir=None, backfill=False, preserve_captures=()):
    """Apply one provider's accepted observations, returning per-fixture outcomes."""
    counts = defaultdict(Counter)
    if not observations:
        return counts
    session.flush()
    MatchShootout.__table__.create(session.connection(), checkfirst=True)
    keys = {k for key, target, *_ in observations for k in (key, target) if k}
    index = RoundTargets(session.connection().connection.driver_connection, keys)
    resolved = {key: index.resolve(key, target) for key, target, *_ in observations}
    targets = {mid for matches in resolved.values() for mid in matches}
    sides = {
        mid: (home, away)
        for mid, home, away in session.execute(
            select(Match.match_id, Match.home_team_id, Match.away_team_id).where(
                Match.match_id.in_(targets)
            )
        )
    }
    provider = observations[0][0].split(":")[0]
    existing = {
        row.match_id: row
        for row in session.scalars(
            select(MatchShootout).where(
                MatchShootout.provider == provider, MatchShootout.match_id.in_(targets)
            )
        )
    }
    changes = []
    for observation in observations:
        key = observation[0]
        _save(
            session,
            observation,
            resolved[key],
            sides,
            existing,
            counts,
            changes,
            backfill,
            key in preserve_captures,
        )
    session.flush()
    if changes:
        queue_audit(
            session,
            audit_dir,
            f"{provider}_shootout_changes.csv",
            CHANGE_FIELDS,
            changes,
            deduplicate=backfill,
        )
    return counts


def _save(
    session, observation, found, sides, existing, counts, changes, backfill, preserve_capture
):
    key, target, (home, away), seen, sha = observation
    provider = key.split(":")[0]
    at = seen.astimezone(UTC).isoformat()

    def audit(reason, mid="", prior=None):
        counts[key][reason] += 1
        changes.append(
            dict(
                match_id=mid,
                provider_match_id=key,
                previous_id=prior.provider_match_id if prior else None,
                old_home=prior.home_penalties if prior else None,
                old_away=prior.away_penalties if prior else None,
                home_penalties=home,
                away_penalties=away,
                captured_utc=at,
                origin_sha256=sha,
                reason=reason,
            )
        )

    if not found:
        counts[key]["无已记录关联"] += 1
        return
    reference = sides.get(key) or sides.get(target)
    if reference is None:
        reverse = [mid for mid, via in found.items() if via == "points_here"]
        if len(reverse) != 1:
            audit("这一场主客认不准")
            return
        reference = sides[reverse[0]]
    for mid, via in found.items():
        if sides[mid] != reference:
            audit("同一场的别的行主客对不上", mid)
            continue
        old = existing.get(mid)
        if old is None:
            row = MatchShootout(
                match_id=mid,
                provider=provider,
                provider_match_id=key,
                home_penalties=home,
                away_penalties=away,
                via=via,
                captured_utc=seen,
                origin_sha256=sha,
            )
            session.add(row)
            existing[mid] = row
            counts[key]["inserted"] += 1
            continue
        if old.provider_match_id != key:
            audit("同一行两个编号", mid, old)
            continue
        stamp = old.captured_utc
        previous = datetime.fromisoformat(stamp) if isinstance(stamp, str) else stamp
        if (old.home_penalties, old.away_penalties) == (home, away):
            # A recovered ZIP may predate a verified T215 row. Keep the archive
            # evidence separately without rewriting that row's capture or hash.
            if backfill and not preserve_capture and seen < previous:
                audit("较早观察", mid, old)
                old.captured_utc, old.origin_sha256 = seen, sha
            continue
        if backfill or seen <= previous:
            audit("与已存点球数不符", mid, old)
            continue
        audit("点球数变更", mid, old)
        old.home_penalties, old.away_penalties = home, away
        old.captured_utc, old.origin_sha256, old.via = seen, sha, via
