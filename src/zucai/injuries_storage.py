"""Content-versioned injuries and compact pointers to complete compressed receipts."""

import gzip
import hashlib
import json
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

from sqlalchemy import select

from zucai.injuries_identity import (
    INDEX_FIELDS,
    MATCH_FIELDS,
    binding_side,
    direct_injury_binding,
    injury_kickoff,
    retained_injury_league_id,
)
from zucai.kickoff_moves import session_kickoffs
from zucai.match_rounds import session_seasons
from zucai.models import ApifFixtureIndex, Match, MatchInjury
from zucai.sources.apif_injuries import INJURY_TYPES, parse_injuries
from zucai.sources.apif_stats import identifier, instant
from zucai.sources.base import _atomic_write
from zucai.stats_direct import direct_teams, technical_competitions
from zucai.stats_storage import load_raw, read_audit, transaction, write_audit

AUDIT_NAME = "injuries_ingest_audit.csv"
RELINK_AUDIT_NAME = "injuries_relink_audit.csv"
RECEIPT_VERSION = "t38-injury-capture-v3"
CAPTURE_DIRECTORY = "state/injuries_captures"
EMPTY_IDENTITY = dict(match_id=None, team_id=None, side=None)


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def injury_content_sha256(raw_value, identity):
    return hashlib.sha256(_encoded(dict(raw_value=raw_value, **identity))).hexdigest()


def valid_followup_attachment(before, after):
    """Recognize the exact preserved observation plus its newly verified identity."""
    if any(before[key] is not None or after[key] is None for key in EMPTY_IDENTITY):
        return False
    raw = json.loads(before["raw_value"])
    identity = {key: after[key] for key in EMPTY_IDENTITY}
    return before["content_sha256"] == injury_content_sha256(raw, EMPTY_IDENTITY) and after == dict(
        before, **identity, content_sha256=injury_content_sha256(raw, identity)
    )


def injury_record_key(player_id, raw_value):
    # An absent ID is never bound by player name or merged with another unknown player.
    value = (
        ["player", player_id]
        if player_id is not None
        else ["unidentified", hashlib.sha256(_encoded(raw_value)).hexdigest()]
    )
    return _encoded(value).decode()


def read_capture_receipt(directory, detail):
    """Verify a local compressed capture before treating its membership as complete."""
    sha = detail.get("receipt_sha256", "")
    if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        raise ValueError("伤停捕获回执 SHA256 无效")
    relative = f"{CAPTURE_DIRECTORY}/{sha}.json.gz"
    if detail.get("receipt_path") != relative:
        raise ValueError("伤停捕获回执路径无效")
    path = Path(directory) / relative
    raw = path.read_bytes()
    if type(detail.get("receipt_bytes")) is not int or (
        len(raw) != detail["receipt_bytes"] or hashlib.sha256(raw).hexdigest() != sha
    ):
        raise ValueError("伤停捕获回执校验失败")
    payload = json.loads(gzip.decompress(raw))
    if (
        not isinstance(payload, dict)
        or payload.get("receipt_version") != RECEIPT_VERSION
        or payload.get("captured_utc") != detail["captured_utc"]
        or payload.get("raw_sha256") != detail["raw_sha256"]
        or not isinstance(payload.get("fixtures"), dict)
        or len(payload["fixtures"]) != detail["fixture_count"]
        or len(payload.get("page_errors", [])) != detail["page_errors"]
    ):
        raise ValueError("伤停捕获回执范围或计数不符")
    snapshots = payload["fixtures"].values()
    if (
        any(
            not isinstance(snapshot, dict)
            or set(snapshot) != {"entries", "rejected", "conflicts", "unresolved"}
            or any(not isinstance(values, list) for values in snapshot.values())
            for snapshot in snapshots
        )
        or sum(len(snapshot["entries"]) for snapshot in snapshots) != detail["parsed_rows"]
    ):
        raise ValueError("伤停捕获回执成员不完整")
    return payload


def verify_capture_row(row, payload):
    if any(payload[key] != row[key] for key in ("captured_utc", "raw_sha256")) or (
        payload["capture_record_key"] != row["record_key"]
    ):
        raise ValueError("伤停捕获回执与审计时钟或键不符")


def unresolved_capture_identity(snapshot, injuries):
    """Distinguish row-local player defects from still-unverified fixture identities."""
    recoverable = {"fixture_index_missing", "player_id_missing", "unknown_injury_type"}
    for item in snapshot["unresolved"]:
        if not isinstance(item, dict) or not isinstance(item.get("reasons"), list):
            return True
        if all(reason in recoverable for reason in item["reasons"]):
            continue
        row = injuries.get(item.get("row_id"))
        if row is None or row["match_id"] is None:
            return True
    return False


def capture_receipt_paths(directory):
    """Return all verified local capture dependencies named by the compact CSV."""
    paths = set()
    for row in read_audit(Path(directory) / "state/audit" / AUDIT_NAME):
        detail = json.loads(row["detail"])
        if isinstance(detail, dict) and detail.get("receipt_version") == RECEIPT_VERSION:
            verify_capture_row(row, read_capture_receipt(directory, detail))
            paths.add(Path(directory) / detail["receipt_path"])
    return sorted(paths)


def _write_capture(directory, payload, created):
    raw = gzip.compress(_encoded(payload), mtime=0)
    sha = hashlib.sha256(raw).hexdigest()
    relative = f"{CAPTURE_DIRECTORY}/{sha}.json.gz"
    path = Path(directory) / relative
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("伤停捕获回执内容地址冲突")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        created.append(path)
        _atomic_write(path, raw)
    return dict(receipt_path=relative, receipt_sha256=sha, receipt_bytes=len(raw))


class _InjuryLinker:
    def __init__(self, session):
        self.session = session
        self.fixtures = {}
        self.previous = session_kickoffs(session)
        self.seasons = session_seasons(session)

    def _fixture(self, fixture_id):
        if fixture_id not in self.fixtures:
            index = self.session.get(ApifFixtureIndex, fixture_id)
            match = self.session.get(Match, index.match_id if index else f"apif:{fixture_id}")
            binding, reason = None, "fixture_index_missing"
            if index is not None:
                reason = "fixture_index_mismatch"
                if match and all(
                    getattr(match, key) == getattr(index, key)
                    for key in ("league", "home_team_id", "away_team_id")
                ):
                    binding = {key: getattr(index, key) for key in INDEX_FIELDS}
            elif match is not None:
                reason = "direct_fixture_identity_unverified"
                binding = direct_injury_binding(
                    {key: getattr(match, key) for key in MATCH_FIELDS},
                    direct_teams(self.session),
                    self.seasons.get(match.match_id),
                )
            self.fixtures[fixture_id] = binding, reason, match
        return self.fixtures[fixture_id]

    def link(self, injury, league, league_id):
        binding, reason, match = self._fixture(injury.provider_fixture_id)
        if binding is None:
            return EMPTY_IDENTITY, reason
        previous = self.previous.get(binding["match_id"], ())
        recorded = self.seasons.get(
            f"apif:{injury.provider_fixture_id}", self.seasons.get(binding["match_id"])
        )
        side, reason = binding_side(
            binding,
            previous=previous,
            league=league,
            league_id=league_id,
            season=injury.provider_season,
            recorded_season=recorded,
            kickoff=injury.fixture_kickoff_utc,
            team=injury.provider_team_id,
        )
        if side is None:
            return EMPTY_IDENTITY, reason
        if not injury_kickoff(
            match.kickoff_utc,
            injury.fixture_kickoff_utc,
            previous,
            league_id=league_id,
            season=injury.provider_season,
            recorded_season=recorded,
        ):
            return EMPTY_IDENTITY, "fixture_index_mismatch"
        return dict(
            match_id=binding["match_id"], team_id=binding[f"{side}_team_id"], side=side
        ), None


def _retry_links(session, audit, linker):
    linked, rejected = set(), defaultdict(set)
    outcomes = {}
    count = 0
    for row in session.scalars(select(MatchInjury).where(MatchInjury.match_id.is_(None))):
        fixture = row.provider_fixture_id
        try:
            league_id = retained_injury_league_id(
                row.raw_value,
                fixture,
                row.provider_season,
                row.fixture_kickoff_utc,
                row.provider_team_id,
            )
        except ValueError:
            identity, reason = EMPTY_IDENTITY, "invalid_retained_identity"
        else:
            identity, reason = linker.link(row, row.league, league_id)
        if reason:
            rejected[reason].add(fixture)
        else:
            for key, value in identity.items():
                setattr(row, key, value)
            row.content_sha256 = injury_content_sha256(row.raw_value, identity)
            linked.add(fixture)
            count += 1
        outcome = reason or "linked"
        outcomes.setdefault(
            (fixture, outcome),
            dict(
                provider_fixture_id=fixture,
                endpoint="injuries-relink",
                record_key=fixture,
                league=row.league,
                season=row.provider_season,
                outcome="unlinked" if reason else "linked",
                reason=outcome,
                detail={} if reason else identity,
                captured_utc=row.captured_utc,
            ),
        )
    if outcomes:
        write_audit(audit, outcomes.values())
    return dict(
        linked_rows=count,
        linked_fixtures=len(linked),
        unlinked_fixtures=len(set().union(*rejected.values())),
        unlinked_by_reason={reason: len(fixtures) for reason, fixtures in sorted(rejected.items())},
    )


def relink_injuries(database):
    """Retry retained injury identities with no acquisition or clock changes."""
    with transaction(database, RELINK_AUDIT_NAME) as (session, audit):
        return _retry_links(session, audit, _InjuryLinker(session))


def ingest_injuries(database, raw_file, *, league_id, season, daily=False, raw_location=None):
    """Replay one verified capture; unchanged later content only extends its last clock."""
    identifier(league_id)
    identifier(season)
    config = technical_competitions().get(league_id)
    if not config:
        raise ValueError("伤停联赛不在既有 API-Football 配置中")
    league = config["league"]
    raw, metadata = load_raw(
        raw_file,
        endpoint="injuries",
        parameters={"league": league_id, "season": season},
        location=raw_location,
    )
    capture_key = f"capture:{league_id}:{season}:{metadata['captured_utc']}:{int(daily)}"
    base = dict(
        provider_fixture_id="", endpoint="injuries", league=league, season=season, **metadata
    )
    relinked = relink_injuries(database)["linked_rows"]
    created = []
    try:
        with transaction(database, AUDIT_NAME) as (session, audit):
            linker = _InjuryLinker(session)
            for receipt in read_audit(audit):
                if (
                    receipt["record_key"] == capture_key
                    and receipt["raw_sha256"] == metadata["raw_sha256"]
                    and receipt["outcome"] == "ingested"
                ):
                    read_capture_receipt(Path(database).parent, json.loads(receipt["detail"]))
                    result = dict(inserted=0, rejected=0, conflicts=0, unlinked=0, duplicate=True)
                    break
            else:
                result = _ingest_capture(
                    session,
                    audit,
                    database,
                    raw,
                    metadata,
                    base,
                    capture_key,
                    created,
                    linker=linker,
                    league_id=league_id,
                    season=season,
                    league=league,
                    daily=daily,
                )
            if relinked:
                result["relinked_rows"] = relinked
            return result
    except BaseException:
        # CSV and DB roll back together in transaction(); uncommitted payloads do too.
        for path in created:
            path.unlink(missing_ok=True)
        raise


def _ingest_capture(
    session,
    audit,
    database,
    raw,
    metadata,
    base,
    capture_key,
    created,
    *,
    linker,
    league_id,
    season,
    league,
    daily,
):
    rejected, invalid = [], False
    try:
        injuries = parse_injuries(
            raw,
            league_id=league_id,
            season=season,
            captured_utc=metadata["captured_utc"],
            daily=daily,
            rejected=rejected,
        )
    except ValueError as exc:
        injuries, invalid = [], True
        rejected.append(dict(provider_fixture_id=None, reason=str(exc)))
    fixtures = defaultdict(lambda: dict(entries=[], rejected=[], conflicts=[], unresolved=[]))
    inserted, unlinked, page_errors = 0, 0, []
    for item in rejected:
        if item["provider_fixture_id"]:
            fixtures[item["provider_fixture_id"]]["rejected"].append(item)
        else:
            page_errors.append(item)
    versions = defaultdict(list)
    for row in session.scalars(
        select(MatchInjury).where(
            MatchInjury.provider == "apif",
            MatchInjury.league == league,
            MatchInjury.provider_season == season,
        )
    ):
        versions[row.provider_fixture_id, row.record_key].append(row)
    for injury in injuries:
        identity, link_reason = linker.link(injury, league, league_id)
        reasons = [link_reason] if link_reason else []
        if injury.player_id is None:
            reasons.append("player_id_missing")
        if injury.injury_type not in INJURY_TYPES:
            reasons.append("unknown_injury_type")
        key = injury_record_key(injury.player_id, injury.raw_value)
        content_sha = injury_content_sha256(injury.raw_value, identity)
        history = versions[injury.provider_fixture_id, key]
        eligible = [row for row in history if instant(row.captured_utc) <= injury.captured_utc]
        previous = max(
            eligible, key=lambda row: (instant(row.captured_utc), row.version), default=None
        )
        if previous is not None and previous.content_sha256 == content_sha:
            previous.last_captured_utc = max(
                instant(previous.last_captured_utc), injury.captured_utc
            )
        else:
            fields = asdict(injury)
            fields.pop("provider_league_id")
            fields.update(
                provider="apif",
                endpoint="injuries",
                league=league,
                **identity,
                **metadata,
                last_captured_utc=metadata["captured_utc"],
                record_key=key,
                content_sha256=content_sha,
                version=max((row.version for row in history), default=0) + 1,
            )
            previous = MatchInjury(**fields)
            session.add(previous)
            session.flush()
            history.append(previous)
            inserted += 1
        snapshot = fixtures[injury.provider_fixture_id]
        snapshot["entries"].append(
            dict(
                row_id=previous.id,
                record_key=key,
                raw_sha256=previous.raw_sha256,
                version=previous.version,
                outcome="observed",
            )
        )
        if reasons:
            unlinked += 1
            snapshot["unresolved"].append(dict(record_key=key, row_id=previous.id, reasons=reasons))
    payload = dict(
        receipt_version=RECEIPT_VERSION,
        capture_record_key=capture_key,
        captured_utc=metadata["captured_utc"],
        raw_sha256=metadata["raw_sha256"],
        fixtures=dict(fixtures),
        page_errors=page_errors,
    )
    pointer = _write_capture(Path(database).parent, payload, created)
    total_rejected = len(rejected) + unlinked
    detail = dict(
        receipt_version=RECEIPT_VERSION,
        provider="apif",
        provider_league_id=league_id,
        provider_season=season,
        daily=bool(daily),
        **metadata,
        empty=not injuries and not rejected,
        parsed_rows=len(injuries),
        inserted=inserted,
        rejected=total_rejected,
        unresolved=unlinked,
        page_errors=len(page_errors),
        fixture_count=len(fixtures),
        **pointer,
    )
    write_audit(
        audit,
        [
            dict(
                base,
                record_key=capture_key,
                outcome="rejected" if invalid else "ingested",
                reason="invalid_page" if invalid else "",
                detail=detail,
            )
        ],
    )
    result = dict(
        inserted=inserted,
        rejected=total_rejected,
        conflicts=0,
        unlinked=unlinked,
        empty=detail["empty"],
        duplicate=False,
    )
    if invalid:
        result["invalid"] = True
    return result
