"""Resolve the current owner of a frozen APIF people observation, read-only."""

import csv
import hashlib
import json
from collections import defaultdict
from datetime import UTC, date, datetime, time
from pathlib import Path

from sqlalchemy import inspect, or_, select

from zucai.identity_canonical import LINK_ACTION, RECEIPTS, _approval, _json, _read_receipts
from zucai.identity_fd_witness import WINDOW
from zucai.injuries_identity import KICKOFF_TOLERANCE
from zucai.models import ApifFixtureIndex, Match, Team
from zucai.sources import apif_identity_guard
from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.apif_reconcile import FIELDS
from zucai.sources.apif_stats import instant
from zucai.stats_direct import direct_teams
from zucai.stats_failures import SCOPED_AUDIT
from zucai.stats_scoped_identity import ALIASES, ScopedRedirects

ORDINARY_AUDIT = "state/audit/apif_identity_merges.csv"
APPROVAL_SNAPSHOT = "state/team_aliases/api_football.json"
REASONS = {
    "missing_provider_team_id": "未取得供应商球队编号",
    "no_approved_binding": "这个供应商编号没有有效批准",
    "outside_binding_scope": "没有与人员记录时点相符的获批赛事证据",
    "ambiguous_team_owner": "同一个供应商编号对应多支候选球队",
    "missing_merge_evidence": "旧球队行号和当前球队不同，缺少已批准的并队证据",
    "missing_current_team": "未找到与获批编号一致的现存球队或比赛",
    "invalid_identity_evidence": "球队批准表或并队审计无法完整核实",
}


def _positive(value):
    return type(value) is int and value > 0


def _csv_rows(path, fields):
    if path.is_symlink():
        raise ValueError("球队并队审计不接受符号链接")
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        if rows.fieldnames != list(fields):
            raise ValueError("球队并队审计列头不符")
        result = list(rows)
    if any(None in row or None in row.values() for row in result):
        raise ValueError("球队并队审计行无效")
    return result


def _scope(entry, league, kickoff, low, high):
    """For a date-only record, require the entire UTC day to be authorized."""
    return all(
        binding_scope_allows(entry, league, kickoff_utc=point) for point in (kickoff, low, high)
    )


def _approval_entries(document):
    if not isinstance(document, dict):
        raise ValueError("球队批准表不是对象")
    result = defaultdict(dict)
    for league, entries in document.items():
        if not isinstance(entries, dict):
            raise ValueError("赛事球队批准表不是对象")
        for key, entry in entries.items():
            if not key.isascii() or not key.isdecimal() or int(key) < 1:
                continue
            if not isinstance(entry, dict) or entry.get("status") != "approved":
                continue
            if not isinstance(entry.get("canonical"), str) or not entry["canonical"].strip():
                raise ValueError("已批准的供应商编号缺少规范球队")
            validate_approvals({league: {key: entry}}, require_metadata=True)
            result[int(key)][league] = entry
    return result


def _load_ordinary(path):
    records = {}
    for row in _csv_rows(path, FIELDS):
        if row["reason"] not in {"merged", "merged_and_linked"}:
            continue
        pid, old, count = (
            int(row[key])
            for key in (
                "team_id",
                "provisional_team_row_id",
                "matches_rekeyed",
            )
        )
        if min(old, pid, count) < 1 or not row["league"] or not row["run_id"]:
            raise ValueError("普通并队回执缺少编号或实改比赛数")
        key = row["league"], pid, old
        if key in records:
            raise ValueError("普通并队回执存在多个目标")
        records[key] = row
    return records


def _sidecar(directory, key, files):
    """Use the frozen file list when the database has its own feed manifest."""
    path = directory / key
    if path.is_symlink():
        raise ValueError("球队依据不接受符号链接")
    if files is None:
        return path if path.is_file() else None
    if key not in files:
        return None
    if hashlib.sha256(path.read_bytes()).hexdigest() != files[key]:
        raise ValueError("球队依据与归档清单的哈希不符")
    return path


class PeopleIdentity:
    """Only the viewed database's match/approval evidence may determine an owner."""

    def __init__(self, session, *, aliases_path=None):
        self.session = session
        connection = session.connection()
        filename = next(
            path
            for _, schema, path in connection.exec_driver_sql("PRAGMA database_list")
            if schema == "main"
        )
        database = Path(filename) if filename else None
        directory = database.parent if database is not None else None
        self.invalid = False
        self.provenance = {"origin": "checked_out_config", "sha256": None}
        self.cache = {}
        self.ordinary = {}
        self.scoped = {}
        self.jc = {}
        self.teams = {}
        self.numeric_owners = {}
        self.observations = defaultdict(lambda: defaultdict(set))
        self.loaded = False
        try:
            manifest = directory / "feed_manifest.json" if directory is not None else None
            if manifest is not None and manifest.is_symlink():
                raise ValueError("球队依据的归档清单不接受符号链接")
            files = (
                json.loads(manifest.read_bytes())["files"]
                if manifest and manifest.is_file()
                else None
            )
            if files is not None and not isinstance(files, dict):
                raise ValueError("球队依据的归档文件清单无效")
            approval_path = ALIASES
            if aliases_path is not None:
                self.provenance["origin"] = "explicit_snapshot"
                approval_path = Path(aliases_path)
            elif files is not None and APPROVAL_SNAPSHOT in files:
                self.provenance["origin"] = "database_snapshot"
                approval_path = _sidecar(directory, APPROVAL_SNAPSHOT, files)
            raw = approval_path.read_bytes()
            self.provenance["sha256"] = hashlib.sha256(raw).hexdigest()
            self.approvals = _approval_entries(json.loads(raw))
            self.exclusions = apif_identity_guard.load_exclusions()
            if directory is None:
                return
            if scoped_audit := _sidecar(directory, SCOPED_AUDIT, files):
                scoped = ScopedRedirects(
                    connection.connection.driver_connection, database, scoped_audit=scoped_audit
                )
                self.scoped = scoped.audit
            if ordinary := _sidecar(directory, ORDINARY_AUDIT, files):
                self.ordinary = _load_ordinary(ordinary)
            if canonical := _sidecar(directory, RECEIPTS, files):
                self.jc = self._jc_receipts(canonical)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, csv.Error):
            self.invalid = True

    def _jc_receipts(self, path):
        if path.is_symlink():
            raise ValueError("竞彩定名审计不接受符号链接")
        result = {}
        for row in _read_receipts(path):
            decision = json.loads(row["decision_json"])
            if decision.get("action") != LINK_ACTION:
                continue
            _approval(decision, LINK_ACTION)
            old = decision.get("absorb_project_team_id")
            old = int(old) if old else None
            current, provider = int(row["project_team_id"]), int(decision["provider_team_id"])
            if (
                min(current, provider) < 1
                or (old is not None and (old < 1 or old == current))
                or str(current) != decision["project_team_id"]
                or row["canonical"] != decision["canonical"]
                or row["official_team_id"] != decision["official_team_id"]
                or instant(row["created_utc"]) < instant(decision["approved_utc"])
                or hashlib.sha256(_json(decision["witness"]).encode()).hexdigest()
                != decision["witness_sha256"]
                or hashlib.sha256(_json(decision["evidence"]).encode()).hexdigest()
                != decision["evidence_sha256"]
                or not decision["witness"].get("witnesses")
            ):
                raise ValueError("竞彩定名记录与批准内容不一致")
            result[current, provider] = old, decision
        return result

    def _read_teams_and_matches(self):
        self.teams = {
            team_id: (name, aliases)
            for team_id, name, aliases in self.session.execute(
                select(Team.id, Team.name, Team.aliases)
            )
        }
        direct = direct_teams(self.session)
        self.numeric_owners = direct.owners
        # A held-back fixture is evidence for the opponent, not for the excluded ID.
        blocked = apif_identity_guard.excluded_database_matches(self.session, self.exclusions)
        excluded = {(mid, int(hit.team_id)) for mid, hits in blocked.items() for hit in hits}
        columns = (
            Match.match_id,
            Match.league,
            Match.kickoff_utc,
            Match.source,
            Match.home_team_id,
            Match.away_team_id,
        )
        query = select(*columns).where(Match.status != "cancelled")
        if inspect(self.session.connection()).has_table(ApifFixtureIndex.__tablename__):
            index = ApifFixtureIndex
            query = (
                query.add_columns(index.kickoff_utc, index.home_provider_id, index.away_provider_id)
                .outerjoin(
                    index,
                    (index.match_id == Match.match_id)
                    & (index.league == Match.league)
                    & (index.home_team_id == Match.home_team_id)
                    & (index.away_team_id == Match.away_team_id),
                )
                .where(or_(Match.source == "apif", index.match_id.is_not(None)))
            )
        else:
            query = query.where(Match.source == "apif")
        for mid, league, kickoff, source, home, away, *indexed in self.session.execute(query):
            if (
                indexed
                and all(_positive(pid) for pid in indexed[1:])
                and abs(instant(indexed[0]) - instant(kickoff)) <= KICKOFF_TOLERANCE
            ):
                ids = indexed[1:]
            elif source == "apif":
                ids = [direct.provider_id(tid, league) for tid in (home, away)]
            else:
                continue
            for local, provider in zip((home, away), ids, strict=True):
                if provider in self.approvals and (mid, provider) not in excluded:
                    self.observations[provider][(league, local)].add(kickoff)

    def _canonical_receipt(self, current, provider, league):
        if (current, provider) not in self.jc:
            return None
        old, decision = self.jc[current, provider]
        if old in self.teams:
            return None
        name, aliases = self.teams[current]
        marker = "jc:team:" + decision["official_team_id"]
        if (
            name != decision["canonical"]
            or decision["previous_name"] not in aliases
            or {local for local, (_, tokens) in self.teams.items() if marker in tokens} != {current}
        ):
            return None
        # The executed receipt identifies the same-club witness by match and side.
        for witness in decision["witness"]["witnesses"]:
            side = witness.get("side")
            if side not in {"home", "away"}:
                continue
            match = self.session.get(Match, witness.get("provider_match_id"))
            if (
                match is not None
                and match.source == "apif"
                and match.league == league
                and getattr(match, side + "_team_id") == current
                and abs(instant(match.kickoff_utc) - instant(witness["kickoff_utc"])) <= WINDOW
            ):
                return old, decision["previous_name"]
        return None

    def _valid_targets(self, provider, old, entries, low, high):
        eligible = self.observations[provider]
        allowed = False
        candidates = set()
        for (league, current), kickoffs in eligible.items():
            name, former = self.teams[current]
            jc = self._canonical_receipt(current, provider, league)
            # A renamed club keeps its earlier names as aliases; approvals and
            # merge receipts written before the rename still name the same row.
            labels = {name, *former, jc[1]} if jc else {name, *former}
            absorbed = jc is not None and old == jc[0]
            ordinary = self.ordinary.get((league, provider, old))
            scoped = self.scoped.get((league, old, str(provider)))
            for origin, entry in entries.items():
                if not self._can_apply(origin, league, entry, ordinary):
                    continue
                for kickoff in kickoffs:
                    if not _scope(entry, league, kickoff, low, high):
                        continue
                    allowed = True
                    if current == old or (
                        entry["canonical"] in labels
                        and (
                            old is None
                            or absorbed
                            or self._apif_merge(
                                scoped, ordinary, origin, labels, league, kickoff, low, high
                            )
                        )
                    ):
                        candidates.add(current)
                    break
        return candidates, allowed

    @staticmethod
    def _can_apply(origin, league, entry, ordinary):
        return (
            origin == league
            or ("binding_scope" in entry and league in entry["binding_scope"]["leagues"])
            or (ordinary is not None and "binding_scope" not in entry)
        )

    @staticmethod
    def _apif_merge(scoped, ordinary, origin, labels, league, kickoff, low, high):
        for row in (scoped, ordinary):
            if row is None or row["alias_status"] != "approved" or row["canonical"] not in labels:
                continue
            source = json.loads(row["alias_source"])
            if row is ordinary and (
                source.get("kind"),
                source.get("provider"),
                source.get("league"),
                source.get("team_id"),
            ) != ("same_provider_id", "apif", league, row["team_id"]):
                continue
            archived = (
                source.get("entry")
                if row is scoped
                else source.get("source_entries", {}).get(origin)
            )
            if (
                not isinstance(archived, dict)
                or archived.get("canonical") != row["canonical"]
                or archived.get("status") != "approved"
                or (row is scoped and "binding_scope" not in archived)
            ):
                continue
            # A scoped receipt archives the target league's own approval. An
            # ordinary receipt stores a separate approval for each source league.
            approval_league = row["league"] if row is scoped else origin
            validate_approvals({approval_league: {row["team_id"]: archived}}, require_metadata=True)
            if _scope(archived, league, kickoff, low, high):
                return True
        return False

    def project(self, provider, provider_id, old, *, low, high):
        if not _positive(provider_id):
            return None, "missing_provider_team_id"
        if self.invalid:
            return None, "invalid_identity_evidence"
        if provider != "apif" or not (entries := self.approvals.get(provider_id)):
            return None, "no_approved_binding"
        if not self.loaded:
            self._read_teams_and_matches()
            self.loaded = True
        key = provider_id, old, low, high
        if key not in self.cache:
            self.cache[key] = self._project(provider_id, old, entries, low, high)
        return self.cache[key]

    def _project(self, provider_id, old, entries, low, high):
        if len({entry["canonical"] for entry in entries.values()}) > 1:
            return None, "ambiguous_team_owner"
        leagues = set(entries)
        for entry in entries.values():
            leagues.update(entry.get("binding_scope", {}).get("leagues", ()))
        if len(self.numeric_owners.get(f"apif:team:{provider_id}", ())) > 1 or any(
            len(self.numeric_owners.get(f"apif:{league}:team:{provider_id}", ())) > 1
            for league in leagues
        ):
            return None, "ambiguous_team_owner"
        if not self.observations.get(provider_id):
            return None, "missing_current_team"
        try:
            candidates, allowed = self._valid_targets(provider_id, old, entries, low, high)
        except (KeyError, TypeError, ValueError):
            return None, "invalid_identity_evidence"
        if len(candidates) > 1:
            return None, "ambiguous_team_owner"
        if candidates:
            # Do not choose one owner if the same ID is actively claimed by
            # another canonical row in a supported context.
            candidate = next(iter(candidates))
            compatible = {candidate}
            for league, owner in self.observations[provider_id]:
                if owner != candidate and (
                    self.teams[owner][0] != f"apif:team:{provider_id}"
                    or self.teams[candidate][0] == f"apif:team:{provider_id}"
                    or any(origin == league for origin in entries)
                ):
                    compatible.add(owner)
            if len(compatible) > 1:
                return None, "ambiguous_team_owner"
            return candidate, None
        return None, "missing_merge_evidence" if allowed else "outside_binding_scope"


def annotate_team_ownership(resolver, table, row):
    if table == "team_squad_snapshots":
        low = high = row["captured_utc"]
    else:
        day = date.fromisoformat(
            row["transfer_date"] if table == "player_transfers" else row["start_date"]
        )
        low = datetime.combine(day, time.min, UTC).isoformat()
        high = datetime.combine(day, time.max, UTC).isoformat()
    for prefix in ("from_", "to_") if table == "player_transfers" else ("",):
        current, reason = resolver.project(
            row["provider"],
            row[prefix + "provider_team_id"],
            row[prefix + "team_id"],
            low=low,
            high=high,
        )
        row[f"current_{prefix}team_id"] = current
        row[f"{prefix}team_resolution_code"] = reason
        row[f"{prefix}team_resolution_reason"] = REASONS.get(reason)
