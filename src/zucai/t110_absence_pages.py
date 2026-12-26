"""Read frozen T38 injury capture memberships for the offline T110 replay."""

import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from functools import cached_property
from pathlib import Path

from zucai.injuries_identity import after_earlier_kickoff, injury_kickoff
from zucai.injuries_storage import (
    AUDIT_NAME,
    RECEIPT_VERSION,
    read_capture_receipt,
    unresolved_capture_identity,
    verify_capture_row,
)
from zucai.sources.apif_injuries import unusable_injury_player
from zucai.sources.apif_stats import instant
from zucai.stats_storage import read_audit

UNKNOWN_COUNTS = (None, None)


@dataclass(frozen=True)
class Page:
    root: Path
    row: dict
    detail: dict
    stamp: datetime
    asset: dict | None

    @cached_property
    def fixtures(self):
        metadata = self.detail
        if (
            self.row["outcome"] != "ingested"
            or not self.asset
            or self.asset["sha256"] != metadata["receipt_sha256"]
            or self.asset["size"] != metadata["receipt_bytes"]
        ):
            return None
        relative = self.root / metadata["receipt_path"]
        if not relative.resolve().is_relative_to(self.root) or any(
            p.is_symlink() for p in (relative, *relative.parents) if p.is_relative_to(self.root)
        ):
            return None
        try:
            payload = read_capture_receipt(self.root, metadata)
            verify_capture_row(self.row, payload)
        except (OSError, ValueError, TypeError, KeyError, EOFError):
            return None
        return payload["fixtures"]


def read_pages(root, league_names):
    """Index receipt metadata by league, provider league, season and daily capture."""
    root = Path(root).resolve()
    assets = {}
    document = json.loads((root / "state/stats_rows_manifest.json").read_bytes())
    if document.get("version") != 3 or not isinstance(document.get("injury_receipts"), list):
        raise ValueError("T110 requires the frozen version 3 injury receipt manifest")
    for receipt in document["injury_receipts"]:
        path = receipt["relative_path"]
        if path in assets:
            raise ValueError(f"Duplicate frozen injury receipt path: {path}")
        assets[path] = receipt
    audit = root / "state/audit" / AUDIT_NAME
    if not audit.is_file():
        raise FileNotFoundError(audit)
    groups = defaultdict(list)
    for row in read_audit(audit):
        if row["endpoint"] != "injuries" or row["league"] not in league_names:
            continue
        detail = json.loads(row["detail"])
        if detail.get("receipt_version") != RECEIPT_VERSION:
            continue
        code, season, daily = (
            detail[k] for k in ("provider_league_id", "provider_season", "daily")
        )
        if (
            detail["provider"] != "apif"
            or type(code) is not int
            or type(season) is not int
            or str(season) != row["season"]
            or type(daily) is not bool
            or detail["captured_utc"] != row["captured_utc"]
            or detail["raw_sha256"] != row["raw_sha256"]
        ):
            raise ValueError(f"Invalid injury capture scope: {row['record_key']}")
        groups[(row["league"], code, season, daily)].append(
            Page(
                root, row, detail, instant(row["captured_utc"]), assets.get(detail["receipt_path"])
            )
        )
    return groups


def _read_database(path, league_names):
    url = Path(path).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(url, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        filter_leagues = "WHERE league IN (" + ",".join("?" for _ in league_names) + ")"

        def rows(table, columns, key):
            return {
                row[key]: row
                for row in connection.execute(
                    f"SELECT {columns} FROM {table} {filter_leagues}", league_names
                )
            }

        matches = rows(
            "matches", "match_id,league,kickoff_utc,home_team_id,away_team_id", "match_id"
        )
        indices = rows(
            "apif_fixture_index",
            "match_id,provider_fixture_id,league,provider_league_id,season,"
            "home_provider_id,away_provider_id,home_team_id,away_team_id",
            "match_id",
        )
        injuries = rows(
            "match_injuries",
            "id,match_id,provider_fixture_id,league,provider_season,provider_team_id,team_id,side,"
            "player_id,injury_type,captured_utc,last_captured_utc,availability_basis,"
            "raw_sha256,record_key,version",
            "id",
        )
    return matches, indices, injuries


def latest_page(candidates):
    """Choose the latest archived page; equal clocks with different receipts conflict."""
    ranked = [(page, rows) for page, rows in candidates]
    if not ranked:
        return None, None
    last = max(page.stamp for page, _ in ranked)
    same_time = [(page, rows) for page, rows in ranked if page.stamp == last]
    if len({page.detail["receipt_sha256"] for page, _ in same_time}) != 1:
        return None, None
    return same_time[-1]


def count_fixture(page, injuries, fixture, *, basis, verify_identity=False):
    """Count distinct missing players only on the sides shown in the selected receipt."""
    counts, reason, _, _ = _fixture_roster(page, injuries, fixture, basis, verify_identity)
    return counts, reason


def verified_fixture_roster(page, injuries, fixture, *, with_players=False):
    """Verify whole-page membership and optionally return the missing player IDs."""
    roster = _fixture_roster(page, injuries, fixture, None, True, with_players=with_players)
    return roster if with_players else roster[:3]


def _fixture_roster(page, injuries, fixture, basis, verify_identity, *, with_players=False):
    unavailable = UNKNOWN_COUNTS, "unusable", 0, UNKNOWN_COUNTS
    if page is None or (fixtures := page.fixtures) is None:
        return unavailable
    snapshot = fixtures.get(fixture["provider_fixture_id"])
    if snapshot is None:
        return UNKNOWN_COUNTS, "fixture_absent", 0, UNKNOWN_COUNTS
    if snapshot["conflicts"] or (snapshot["rejected"] and not verify_identity):
        return unavailable
    if verify_identity and unresolved_capture_identity(snapshot, injuries):
        return unavailable
    indexed_kickoff = instant(fixture["kickoff_utc"]) if verify_identity else None
    previous = getattr(injuries, "previous", {}).get(fixture["match_id"], ())
    seasons = getattr(injuries, "seasons", {})
    recorded = seasons.get(
        f"apif:{fixture['provider_fixture_id']}", seasons.get(fixture["match_id"])
    )
    if (
        indexed_kickoff is not None
        and page.detail["daily"]
        and after_earlier_kickoff(
            fixture.get("match_kickoff", indexed_kickoff), previous, page.stamp
        )
    ):
        return unavailable
    side_by_id = {fixture[f"{side}_provider_id"]: side for side in ("home", "away")}
    listed = set()
    verified_rows = set()
    missing = {"home": set(), "away": set()}
    for entry in snapshot["entries"]:
        if not isinstance(entry, dict) or type(entry.get("row_id")) is not int:
            return unavailable
        row = injuries.get(entry["row_id"])
        if (
            row is None
            or any(row[key] != entry.get(key) for key in ("raw_sha256", "record_key", "version"))
            or not instant(row["captured_utc"]) <= page.stamp <= instant(row["last_captured_utc"])
        ):
            return unavailable
        if indexed_kickoff is not None:
            kickoff = instant(row["fixture_kickoff_utc"])
            if not injury_kickoff(
                indexed_kickoff,
                kickoff,
                previous,
                league_id=fixture.get("provider_league_id"),
                season=row["provider_season"],
                recorded_season=recorded,
            ) or (page.detail["daily"] and page.stamp >= kickoff):
                return unavailable
        if basis is not None and row["availability_basis"] != basis:
            continue
        side = side_by_id.get(row["provider_team_id"])
        player = row["player_id"]
        if (
            not side
            or row["provider_fixture_id"] != fixture["provider_fixture_id"]
            or row["league"] != fixture["league"]
            or row["provider_season"] != fixture["season"]
        ):
            return unavailable
        current = (row["match_id"], row["team_id"], row["side"])
        equivalent = fixture.get("equivalent_match_id") if isinstance(fixture, dict) else None
        expected_id = (
            equivalent
            if equivalent is not None and equivalent == row["match_id"]
            else fixture["match_id"]
        )
        expected = (expected_id, fixture[f"{side}_team_id"], side)
        if current != expected and not (
            (basis == "captured" or (verify_identity and page.detail["daily"]))
            and current == (None, None, None)
        ):
            return unavailable
        if unusable_injury_player(row):
            if not verify_identity:
                return unavailable
            continue
        listed.add(side)
        verified_rows.add(entry["row_id"])
        if row["injury_type"] == "Missing Fixture":
            missing[side].add(player)
    if not listed:
        return unavailable
    counts = tuple(len(missing[side]) if side in listed else None for side in ("home", "away"))
    players = (
        tuple(tuple(sorted(missing[side])) if side in listed else None for side in ("home", "away"))
        if with_players
        else UNKNOWN_COUNTS
    )
    return counts, "both_listed" if len(listed) == 2 else "one_side", len(verified_rows), players


def _attach(annotation, name, page, rows, fixture):
    # The final diagnostic uses the actual post-kickoff page membership. An unchanged
    # row may retain its original captured basis while appearing in that later page.
    basis = {"main": "backfilled", "strict": "captured", "final": None}[name]
    counts, status = count_fixture(page, rows, fixture, basis=basis)
    annotation[name] = counts
    annotation[f"{name}_status"] = status
    annotation[f"{name}_capture_utc"] = page.stamp.isoformat() if page else None
    annotation[f"{name}_receipt_sha256"] = page.detail["receipt_sha256"] if page else None


def build_samples(
    db_path,
    bundle_root,
    predictions,
    *,
    supplemental_root=None,
    supplemental_db_path=None,
    supplemental_after=None,
):
    """Attach frozen whole-page counts to exact model matches, without changing the archive."""
    if (supplemental_root is None) != (supplemental_db_path is None):
        raise ValueError("T110 supplemental archive root and database must be provided together")
    league_names = sorted({row["league"] for row in predictions})
    if not league_names:
        return []
    matches, indices, injuries = _read_database(db_path, league_names)
    pages = read_pages(bundle_root, league_names)
    extra_pages, extra_indices, extra_injuries = {}, {}, {}
    if supplemental_root is not None:
        _, extra_indices, extra_injuries = _read_database(supplemental_db_path, league_names)
        extra_pages = read_pages(supplemental_root, league_names)
    result = []
    for prediction in predictions:
        match_id = prediction["match_id"]
        league = prediction["league"]
        kickoff = instant(prediction["kickoff_utc"])
        match = matches.get(match_id)
        if match is None or match["league"] != league or instant(match["kickoff_utc"]) != kickoff:
            raise ValueError(f"Prediction disagrees with the frozen fixture: {match_id}")
        fixture = indices.get(match_id)
        row = dict(prediction, joined=fixture is not None, provider_season=prediction["season"])
        for key in ("main", "strict", "final"):
            row.update(
                {
                    key: UNKNOWN_COUNTS,
                    key + "_status": "unusable" if fixture else "not_joined",
                    key + "_capture_utc": None,
                    key + "_receipt_sha256": None,
                }
            )
        result.append(row)
        if fixture is None:
            continue
        row["provider_season"] = fixture["season"]
        if any(fixture[key] != match[key] for key in ("league", "home_team_id", "away_team_id")):
            continue
        scope = (league, fixture["provider_league_id"], fixture["season"])
        backfills = pages.get((*scope, False), ())
        captures = pages.get((*scope, True), ())
        page, rows = latest_page((page, injuries) for page in backfills)
        _attach(row, "main", page, rows, fixture)
        page, rows = latest_page((page, injuries) for page in captures if page.stamp < kickoff)
        _attach(row, "strict", page, rows, fixture)
        finals = [(page, injuries) for page in backfills if page.stamp > kickoff]
        extra = extra_indices.get(match_id)
        if extra is not None and dict(extra) == dict(fixture):
            finals.extend(
                (page, extra_injuries)
                for page in extra_pages.get((*scope, False), ())
                if page.stamp > kickoff
                and (
                    supplemental_after is None
                    or (fixture["season"] == 2026 and page.stamp > supplemental_after)
                )
            )
        page, rows = latest_page(finals)
        _attach(row, "final", page, rows, fixture)
        row["final_from_supplement"] = rows is extra_injuries and page is not None
    return result
