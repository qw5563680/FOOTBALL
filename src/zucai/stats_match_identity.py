"""Use exact same-match proofs for technical-data collection and validation."""

import json
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import timedelta
from operator import itemgetter

from sqlalchemy import or_, select

from zucai.kickoff_moves import has_moves_table, proof_kickoff
from zucai.models import Match, Result, Team
from zucai.predict.base import SFC_FIXTURE_SOURCE
from zucai.result_source_links import load_result_links, record_result_link
from zucai.sources.apif_stats import instant

WINDOW = timedelta(hours=3)


def earlier_edition(captured, kickoff, *, include_boundary=False):
    """Only team lineup history also excludes a capture exactly at the window start."""
    start = instant(kickoff) - WINDOW
    when = instant(captured)
    return when <= start if include_boundary else when < start


def matches_provider_fixture(members, fixture_id):
    """A retained APIF match is also an explicit claim to its provider fixture ID."""
    return all(
        not member.startswith("apif:") or member == f"apif:{fixture_id}" for member in members
    )


def verified_match_groups(session, *, as_of=None):
    """Include the complete proof graph, including scheduled/out-of-window members.

    The proof loader checks current identity snapshots and rejects competing
    claims from the same source. Names, scores and legacy pointers add no edges.
    ``as_of`` is for operational scheduling; archived fixture pages may be indexed
    using a proof verified later than the page's original capture.
    """
    links = load_result_links(session)
    if not links:
        return {}
    ids = {key for left, right, _ in links for key in (left, right)}
    matches = {
        match.match_id: match
        for match in session.scalars(select(Match).where(Match.match_id.in_(ids)))
    }
    return groups_from_links(matches, links, as_of=as_of)


def groups_from_links(matches, links, *, as_of):
    """Group validated current identities, ignoring proof observed after the cutoff."""
    cutoff = instant(as_of) if as_of is not None else None
    groups = {}
    for left, right, verified in links:
        if cutoff is not None and instant(verified) > cutoff:
            continue
        if abs(instant(matches[left].kickoff_utc) - instant(matches[right].kickoff_utc)) > WINDOW:
            raise ValueError("赛果关联开球快照超过三小时")
        members = groups.get(left, frozenset({left})) | groups.get(right, frozenset({right}))
        for member in members:
            groups[member] = members
    return groups


class MatchWindows:
    """Index both teams across competitions; a competing fixture blocks a new proof."""

    def __init__(self, matches):
        by_team = defaultdict(list)
        for match in matches:
            kickoff = instant(match.kickoff_utc)
            by_team[match.home_team_id].append((kickoff, match))
            by_team[match.away_team_id].append((kickoff, match))
        self.by_team = {
            team: sorted(rows, key=lambda item: item[0]) for team, rows in by_team.items()
        }

    def nearby(self, home, away, kickoff):
        found = {}
        for team in (home, away):
            rows = self.by_team.get(team, ())
            key = itemgetter(0)
            start = bisect_left(rows, kickoff - WINDOW, key=key)
            stop = bisect_right(rows, kickoff + WINDOW, key=key)
            found.update((m.match_id, m) for _, m in rows[start:stop])
        return found

    def exact(self, matches, *, fixture_kickoff=None):
        if len(matches) < 2 or len({m.source for m in matches}) != len(matches):
            return False
        first = matches[0]
        shape = first.league, first.home_team_id, first.away_team_id
        if any((m.league, m.home_team_id, m.away_team_id) != shape for m in matches):
            return False
        clocks = [instant(m.kickoff_utc) for m in matches]
        if fixture_kickoff is not None:
            clocks.append(fixture_kickoff)
        if max(clocks) - min(clocks) > WINDOW:
            return False
        ids = {m.match_id for m in matches}
        return all(self.nearby(*shape[1:], clock).keys() <= ids for clock in set(clocks))


def linked_completed_matches(session, games=None, *, as_of=None):
    """A scheduled retained row can use a verified same-match result for collection."""
    groups = set(verified_match_groups(session, as_of=as_of).values())
    if not groups:
        return set()
    if games is None:
        games = {match.match_id: match for match in session.scalars(select(Match))}
    groups = [group for group in groups if any(games[key].status == "finished" for key in group)]
    if not groups:
        return set()
    scored = select(Result.match_id).join(Match).where(Match.status == "finished")
    if as_of is not None:
        scored = scored.where(or_(Result.available_utc.is_(None), Result.available_utc <= as_of))
    finished = set(session.scalars(scored))
    windows = MatchWindows(game for game in games.values() if game.source != SFC_FIXTURE_SOURCE)
    return {
        key
        for group in groups
        if finished & group and windows.exact([games[key] for key in group])
        for key in group
        if games[key].status != "cancelled"
    }


def has_saved_linked_score(db, match_id):
    """Verify current proof snapshots and a scored counterpart at the storage boundary."""
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='result_source_links'"
    ).fetchone():
        return False
    # Keep recursive traversal and the separate live pair window in SQLite. Supply
    # only the old proof instants that pass the same check as load_result_links.
    allowed = []
    if has_moves_table(db):
        for key, current, previous in db.execute(
            "SELECT m.match_id,m.kickoff_utc,k.old_kickoff_utc FROM match_kickoff_moves k "
            "JOIN matches m ON m.match_id=k.match_id WHERE k.applied=1"
        ):
            if proof_kickoff(current, previous, (instant(previous),)):
                allowed.append((key, previous))
    return (
        db.execute(
            """
        WITH RECURSIVE prior(id,stamp) AS (
            SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]') FROM json_each(?)
        ), proofs(provider, counterpart) AS (
            SELECT p.match_id, c.match_id FROM result_source_links r
            JOIN matches p ON p.match_id=r.provider_match_id
            JOIN matches c ON c.match_id=r.counterpart_id
            WHERE p.league=r.league AND c.league=r.league
              AND p.home_team_id=r.home_team_id AND c.home_team_id=r.home_team_id
              AND p.away_team_id=r.away_team_id AND c.away_team_id=r.away_team_id
              AND (p.kickoff_utc=r.provider_kickoff_utc
                OR (p.match_id,r.provider_kickoff_utc) IN prior)
              AND (c.kickoff_utc=r.counterpart_kickoff_utc
                OR (c.match_id,r.counterpart_kickoff_utc) IN prior)
              AND abs(julianday(p.kickoff_utc)-julianday(c.kickoff_utc))<=0.125
              AND ((p.source='apif' AND c.source IN ('fd', 'fdorg', 'jc')) OR
                   (p.source='fdorg' AND c.source IN ('fd','jc')))
        ), members(id) AS (
            SELECT ?
            UNION SELECT counterpart FROM proofs JOIN members ON provider=id
            UNION SELECT provider FROM proofs JOIN members ON counterpart=id
        )
        SELECT 1 FROM members
        JOIN matches m ON m.match_id=id JOIN results r ON r.match_id=id
        WHERE m.status='finished' AND m.match_id<>? LIMIT 1
        """,
            (json.dumps(allowed), match_id, match_id),
        ).fetchone()
        is not None
    )


def has_current_linked_score(session, match_id):
    cache = session.info.setdefault("t181_linked_scores", {})
    if match_id not in cache:
        cache[match_id] = has_saved_linked_score(session.connection().connection, match_id)
    return cache[match_id]


def has_bound_team(session, match, team_id):
    """An existing binding names exactly one approved provider team owner."""
    team = session.get(Team, team_id)
    if not team or team.name.casefold().startswith(("apif:", "fdorg:", "fd:", "jc:")):
        return False
    prefix = f"{match.source}:{match.league}:team:"
    bindings = [alias for alias in team.aliases if alias.startswith(prefix)]
    if len(bindings) != 1:
        return False
    key = bindings[0].removeprefix(prefix)
    if not key.isascii() or not key.isdecimal() or key.startswith("0"):
        return False
    owners = session.info.get("t181_provider_binding_owners")
    if owners is None:
        owners = defaultdict(set)
        for identity, aliases in session.execute(select(Team.id, Team.aliases)):
            for alias in aliases:
                if alias.startswith(("apif:", "fdorg:")):
                    owners[alias].add(identity)
        session.info["t181_provider_binding_owners"] = owners
    return owners[bindings[0]] == {team_id}


def record_technical_links(session, rows, observed_utc):
    """Persist already checked identity edges with the real time of the check."""
    by_source = {match.source: match for match in rows}
    provider = by_source.get("apif") or by_source.get("fdorg")
    allowed = {"apif", "fdorg", "jc", "fd"} if "apif" in by_source else {"fdorg", "jc", "fd"}
    if provider is None or not by_source.keys() <= allowed:
        raise ValueError("技术对照的来源组合不支持可审计同场证明")
    with session.begin_nested():
        return sum(
            record_result_link(session, provider, target, observed_utc)
            for target in sorted(rows, key=lambda match: match.match_id)
            if target is not provider
        )
