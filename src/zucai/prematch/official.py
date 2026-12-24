"""Read authenticated full-time technical observations for one archived match."""

import json
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select

from zucai.injuries_identity import KICKOFF_TOLERANCE
from zucai.models import ApifFixtureIndex
from zucai.prematch.schema import SIDES, league_scope, numeric, physical
from zucai.sources.api_football import API
from zucai.sources.apif_stats import fixture_identity, instant, parse_endpoint
from zucai.stats_client import ALLOWED_LEAGUES, StatsClient
from zucai.stats_storage import load_raw

_FIELDS = {"corners", "shots", "shots_on_target"}
_ENDPOINT = "fixtures/statistics"


def _fixture(history, game, at):
    if (
        ApifFixtureIndex.__tablename__ not in history.tables
        or game.get("score_status") == "ambiguous_kickoff"
        or (match := history.matches.get(game["match_id"])) is None
        or physical(match) != physical(game)
        or instant(match["kickoff_utc"]) >= at
    ):
        return None
    group = history.groups[physical(match)]
    rows = list(
        history.session.scalars(
            select(ApifFixtureIndex).where(
                ApifFixtureIndex.match_id.in_([row["match_id"] for row in group])
            )
        )
    )
    if len(rows) != 1:
        return None
    [row] = rows
    scope = league_scope(match["league"]) or {}
    if (
        row.league != match["league"]
        or row.home_team_id != match["home_team_id"]
        or row.away_team_id != match["away_team_id"]
        or row.provider_league_id not in ALLOWED_LEAGUES
        or str(row.provider_league_id) != scope.get("providers", {}).get("apif")
    ):
        return None
    try:
        evidence = row.evidence["fixture"]
        identity = fixture_identity(evidence)
        captured = instant(row.captured_utc)
        available = instant(row.available_utc) if row.available_utc else captured
        witness = instant(row.evidence.get("fixture_captured_utc", row.captured_utc))
        if (
            identity.pop("status") != "FT"
            or not captured <= available <= at
            or not instant(match["kickoff_utc"]) < witness <= at
            or abs(instant(row.kickoff_utc) - instant(match["kickoff_utc"])) > KICKOFF_TOLERANCE
            or any(
                value != (instant(row.kickoff_utc) if key == "kickoff_utc" else getattr(row, key))
                for key, value in identity.items()
            )
        ):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    return row, evidence


def _facts(path, fixture, wanted, cutoff, deadline, status):
    index, evidence = fixture
    fixture_id = index.provider_fixture_id
    parameters = {"fixture": fixture_id}
    try:
        raw, proof = load_raw(path, endpoint=_ENDPOINT, parameters=parameters)
        captured = instant(proof["captured_utc"])
        if not instant(index.kickoff_utc) < captured <= cutoff or captured >= deadline:
            return None
        document = json.loads(raw)
        if not isinstance(document, dict) or set(document.get("parameters", ())) != set(parameters):
            return None
        rows = parse_endpoint(
            document, endpoint="statistics", fixture=evidence, captured_utc=captured
        )
    except (OSError, AttributeError, TypeError, ValueError):
        # Malformed or mismatched inputs are not evidence. Do not echo third-party errors.
        return None
    cells = defaultdict(dict)
    for row in rows:
        key, side, value = row["stat_key"], row["side"], row["value"]
        if (
            (key, side) in wanted
            and row["eligible_90"]
            and not row["missing_reason"]
            and numeric(key, value)
        ):
            cells[key][side] = value
    if not cells:
        return None
    source = dict(
        provider="apif",
        provider_fixture_id=fixture_id,
        period="90",
        url=f"{API}/{_ENDPOINT}?fixture={fixture_id}",
        captured_utc=proof["captured_utc"],
        source_method="apif_api",
        source_sha256=proof["raw_sha256"],
        source_fetched_utc=proof["captured_utc"],
        raw_location=proof["raw_location"],
    )
    return dict(
        status=status,
        **source,
        facts=[
            dict(key=key, home=values.get("home"), away=values.get("away"), **source)
            for key, values in sorted(cells.items())
        ],
    )


class OfficialStatistics:
    def __init__(self, raw_files=(), *, clock, client=None):
        self.raw_files = tuple(map(Path, raw_files))
        self.clock, self.client = clock, client
        self.downloads = {}

    @property
    def requests(self):
        return self.client.request_count if self.client is not None else 0

    def _fetch(self, index, deadline):
        client = self.client
        limiter = client.limiter if isinstance(client, StatsClient) else None

        previous = limiter.preflight if limiter is not None else None

        def preflight(now):
            if previous is not None:
                previous(now)
            if now >= deadline or self.clock() >= deadline:
                raise ValueError("已到目标比赛开球时间")

        if limiter is not None:
            # Recheck after API-Football's rate limiter sleeps, before quota is charged.
            limiter.preflight = preflight
        try:
            return client.fetch(
                "statistics",
                league_id=index.provider_league_id,
                season=index.season,
                fixture_id=index.provider_fixture_id,
            )
        except (OSError, ValueError):
            return None
        finally:
            if limiter is not None:
                limiter.preflight = previous

    def collect(self, history, game, wanted, *, at, live, deadline):
        wanted = {
            (item["key"], item["side"])
            for item in wanted
            if item.get("provider") == "apif"
            and item.get("key") in _FIELDS
            and item.get("side") in SIDES
        }
        if not wanted:
            return dict(status="not_requested", facts=[])
        at, deadline = instant(at), instant(deadline)
        if at >= deadline:
            return dict(status="kickoff_passed", facts=[])
        fixture = _fixture(history, game, at)
        if fixture is None:
            return dict(status="fixture_unverified", facts=[])
        index, _ = fixture
        fid = index.provider_fixture_id
        if archived := max(
            (
                result
                for path in self.raw_files
                if (result := _facts(path, fixture, wanted, at, deadline, "archive")) is not None
            ),
            key=lambda row: instant(row["captured_utc"]),
            default=None,
        ):
            return archived
        if fid not in self.downloads and live and self.client is not None:
            if self.clock() >= deadline:
                return dict(status="kickoff_passed", facts=[])
            self.downloads[fid] = self._fetch(index, deadline)
        if fid in self.downloads:
            path = self.downloads[fid]
            if path is None:
                return dict(status="request_failed", facts=[])
            cutoff = self.clock() if live else at
            if cutoff >= deadline:
                return dict(status="kickoff_passed", facts=[])
            if result := _facts(path, fixture, wanted, cutoff, deadline, "api"):
                return result
        return dict(status="not_captured_by_cutoff", facts=[])
