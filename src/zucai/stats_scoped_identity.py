"""Rebind frozen APIF rows only for completed and still-approved scoped merges."""

import csv
import hashlib
import io
import json
import re
from functools import cached_property
from pathlib import Path

from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.apif_identity_guard import legacy_reuse_reason, load_geography
from zucai.sources.apif_national_identity import new_senior_aliases
from zucai.sources.apif_reconcile import FIELDS, _daily_domestic_leagues
from zucai.sources.fd_ingest import _canonical, normalize_team
from zucai.sources.football_data import CONFIG_ROOT
from zucai.stats_failures import SCOPED_AUDIT, ScopedIdentityRedirectError

ALIASES = CONFIG_ROOT / "team_aliases/api_football.json"
PROVENANCE_FIELDS = frozenset(
    {
        "league",
        "provider_team_id",
        "old_team_id",
        "new_team_id",
        "canonical",
        "audit_run_id",
        "audit_row_sha256",
        "approval_pr",
    }
)
_ID = re.compile(r"[1-9][0-9]*")


def _positive(value):
    return type(value) is int and value > 0


def _sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_scoped_redirects(records):
    """Persist descriptive receipts independently of the FD authorization list."""
    if not isinstance(records, list):
        raise ValueError("按赛事并队的技术分片回执清单无效")
    seen = set()
    for row in records:
        if not isinstance(row, dict) or row.keys() not in (
            PROVENANCE_FIELDS,
            (PROVENANCE_FIELDS - {"approval_pr"}) | {"verified_entry_sha256"},
        ):
            raise ValueError("按赛事并队的技术分片回执字段无效")
        if (
            any(
                not _positive(row[key])
                for key in ("provider_team_id", "old_team_id", "new_team_id")
            )
            or row["old_team_id"] == row["new_team_id"]
            or any(
                not isinstance(row[key], str) or not row[key].strip()
                for key in ("canonical", "league", "audit_run_id", "audit_row_sha256")
            )
            or not re.fullmatch(r"[0-9a-f]{64}", row["audit_row_sha256"])
            or row["audit_row_sha256"] in seen
        ):
            raise ValueError("按赛事并队的技术分片回执内容无效")
        if "verified_entry_sha256" in row:
            if not isinstance(row["verified_entry_sha256"], str) or not re.fullmatch(
                r"[0-9a-f]{64}", row["verified_entry_sha256"]
            ):
                raise ValueError("普通并队自动核验条目摘要无效")
            seen.add(row["audit_row_sha256"])
            continue
        urls = row["approval_pr"]
        urls = [urls] if isinstance(urls, str) else urls
        if (
            not isinstance(urls, list)
            or not urls
            or any(
                not isinstance(url, str)
                or not re.fullmatch(
                    r"https://github\.com/qw5563680/FOOTBALL/pull/[1-9][0-9]*(?:#issuecomment-[1-9][0-9]*)?",
                    url,
                )
                for url in urls
            )
        ):
            raise ValueError("按赛事并队的技术分片回执缺少批准 PR")
        seen.add(row["audit_row_sha256"])


class ScopedRedirects:
    def __init__(self, db, database, *, scoped_audit=None, audit_sha256=None):
        self.db = db
        self.audit_path = (
            Path(scoped_audit)
            if scoped_audit not in (None, False)
            else (Path(database).parent / SCOPED_AUDIT)
        )
        self.audit_disabled = scoped_audit is False
        self.audit_sha256 = audit_sha256
        self.teams = {}
        self.matches = {}
        self.targets = {}
        self.original_teams = {}
        self.receipts = {}

    @cached_property
    def audit(self):
        try:
            if self.audit_disabled:
                return {}
            if self.audit_path.is_symlink():
                raise ValueError("按赛事并队审计不接受符号链接")
            if not self.audit_path.exists():
                if self.audit_sha256:
                    raise ValueError("feeds 清单中的按赛事并队审计缺失")
                return {}
            raw = self.audit_path.read_bytes()
            if self.audit_sha256 and _sha256(raw) != self.audit_sha256:
                raise ValueError("按赛事并队审计 SHA256 与 feeds 清单不符")
            with io.StringIO(raw.decode("utf-8"), newline="") as stream:
                reader = csv.DictReader(stream, strict=True)
                if reader.fieldnames != list(FIELDS):
                    raise ValueError("按赛事并队审计列头无效")
                records = {}
                for row in reader:
                    if None in row or any(v is None for v in row.values()):
                        raise ValueError("按赛事并队审计行不完整")
                    if row["reason"] not in {"scoped_identity_merged", "ordinary_identity_merged"}:
                        continue
                    if (
                        not _ID.fullmatch(row["provisional_team_row_id"])
                        or not _ID.fullmatch(row["team_id"])
                        or not _ID.fullmatch(row["matches_rekeyed"])
                        or not row["run_id"]
                        or not row["league"]
                        or not row["canonical"]
                    ):
                        raise ValueError("按赛事并队审计缺少已执行的赛事或球队编号")
                    key = (row["league"], int(row["provisional_team_row_id"]), row["team_id"])
                    if key in records and records[key] != row:
                        raise ValueError("同一赛事的临时球队有冲突的并队审计")
                    records[key] = row
                return records
        except (ValueError, csv.Error, OSError) as exc:
            raise ScopedIdentityRedirectError("无法核实按赛事并队审计") from exc

    @cached_property
    def aliases(self):
        try:
            aliases = json.loads(Path(ALIASES).read_bytes())
            return new_senior_aliases(aliases)[0]
        except (OSError, ValueError) as exc:
            raise ScopedIdentityRedirectError("无法核实当前 APIF 球队批准表") from exc

    def _ordinary(self, audit, evidence, provider_id, league):
        """Replay the archived authority, without inventing a scoped approval."""
        entries = evidence["source_entries"]
        eligible = [origin for origin in sorted(entries) if "binding_scope" not in entries[origin]]
        origin = league if league in entries else eligible[0] if eligible else None
        if (
            not origin
            or evidence.get("kind") != "same_provider_id"
            or (evidence["league"], evidence["provider"], evidence["team_id"])
            != (league, "apif", provider_id)
            or league not in self.aliases
            or league in _daily_domestic_leagues()["apif"]
            and origin != league
            or sorted(entries) != sorted(evidence["source_leagues"])
        ):
            raise ValueError("普通并队依据与目标赛事不符")
        entry = self.aliases[origin][provider_id]
        archived = entries[origin]
        if (
            entry != archived
            or _canonical(self.aliases, origin, provider_id) != audit["canonical"]
            or entry["status"] != audit["alias_status"]
            or entry["status"] == "auto_verified"
            and not entry.get("evidence")
            or "binding_scope" not in entry
            and legacy_reuse_reason(
                load_geography(), "apif", self.aliases, league, provider_id, sorted(entries)
            )
        ):
            raise ValueError("普通并队对照已变或核验依据不全")
        validate_approvals({origin: {provider_id: entry}}, require_metadata=True)
        owner = self.db.execute(
            "SELECT name,aliases FROM teams WHERE id=?", (evidence["canonical_team_row_id"],)
        ).fetchone()
        if not owner or f"apif:{league}:team:{provider_id}" not in json.loads(owner[1]):
            raise ValueError("普通并队缺少目标赛事球队绑定")
        if audit["canonical"] not in {normalize_team(n) for n in [owner[0], *json.loads(owner[1])]}:
            raise ValueError("普通并队来源对照与当前规范球队不符")
        return entry, archived, owner[0]

    @cached_property
    def clubs(self):
        from zucai.identity_clubs import ClubIndex

        # Recheck current authority and the saved binding. Later fixtures are
        # monitored separately and cannot undo a completed, audited merge.
        return ClubIndex(self.db, "apif", self.aliases, requested=())

    def _automatic(self, audit, evidence, provider_id, league):
        from zucai.identity_clubs import AUTO, CLASH

        origin = evidence["source_leagues"][0]
        archived = evidence["source_entry"]
        entry = self.aliases[origin][provider_id]
        target = evidence["canonical_team_row_id"]
        hours = evidence["closest_hours"]
        # Explicit confirmation replaces the automatic marker on the next
        # observation. Still require the same stored binding and original proof.
        local = self.aliases.get(league, {}).get(provider_id, {})
        confirmed = _canonical(self.aliases, league, provider_id)
        if confirmed:
            validate_approvals({league: {provider_id: local}}, require_metadata=True)
            if local["status"] == "auto_verified" and not local.get("evidence"):
                raise ValueError("本赛事自动核验条目缺少证据")
        stored = self.clubs.owners.get(provider_id, {}).get(target)
        if (
            evidence["basis"] != AUTO
            or (evidence["league"], evidence["provider"], evidence["team_id"])
            != (league, "apif", provider_id)
            or evidence["pointer"] != f"/{origin}/{provider_id}"
            or origin == league
            or entry != archived
            or entry.get("status") not in {"approved", "auto_verified"}
            or (entry["status"] == "auto_verified" and not entry.get("evidence"))
            or not stored
            or league not in stored[2]
            or (not confirmed and self.clubs.bound.get((league, provider_id)) != target)
            or type(evidence["checked_matches"]) is not int
            or evidence["checked_matches"] < 0
            or (hours is not None and not hours >= CLASH.total_seconds() / 3600)
        ):
            raise ValueError("自动并队缺少有效的来源对照、绑定或撞车检查")
        validate_approvals({origin: {provider_id: entry}}, require_metadata=True)
        # Each restored kickoff is checked against the original scope in team_for.
        authority = self.clubs.authority(league, provider_id, [])
        if (
            authority.get("section") != ("previous" if confirmed else None)
            or authority.get("canonical") != audit["canonical"]
            or authority.get("canonical_team_row_id") != target
            or origin not in {s["league"] for s in authority["sources"]}
        ):
            raise ValueError("自动并队来源与当前球队或赛事不符")
        return entry, archived, authority["canonical"], origin

    def _approval(self, key):
        if key in self.targets:
            return self.targets[key]
        league, old, provider_id = key
        audit = self.audit.get(key)
        if audit is None:
            raise ScopedIdentityRedirectError("赛事和供应商球队编号没有对应的已执行并队审计")
        try:
            entry = self.aliases.get(league, {}).get(provider_id)
            evidence = json.loads(audit["alias_source"])
            canonical = audit["canonical"]
            scope_league = league
            if audit["alias_status"] == "automatic":
                entry, archived, canonical, scope_league = self._automatic(
                    audit, evidence, provider_id, league
                )
            elif audit["reason"] == "ordinary_identity_merged":
                entry, archived, canonical = self._ordinary(audit, evidence, provider_id, league)
            else:
                archived = evidence["entry"]
                if (
                    any(
                        not isinstance(value, dict)
                        or value.get("status") != "approved"
                        or "binding_scope" not in value
                        or value.get("canonical") != audit["canonical"]
                        for value in (entry, archived)
                    )
                    or audit["alias_status"] != "approved"
                ):
                    raise ValueError("当前批准表或审计的批准身份与规范球队不符")
                for value in (entry, archived):
                    validate_approvals({league: {provider_id: value}}, require_metadata=True)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
            raise ScopedIdentityRedirectError("球队对应缺少仍有效的赛事范围批准") from exc
        matches = self.db.execute(
            "SELECT id FROM teams WHERE name=? LIMIT 2", (canonical,)
        ).fetchall()
        if (
            len(matches) != 1
            or matches[0][0] == old
            or canonical.startswith(("apif:", "fdorg:", "fd:"))
        ):
            raise ScopedIdentityRedirectError("并队审计的规范队名无法唯一命中既有球队")
        target = matches[0][0]
        if evidence.get("canonical_team_row_id", target) != target:
            raise ScopedIdentityRedirectError("并队审计的规范球队行号与当前库不符")
        receipt = {
            "league": league,
            "provider_team_id": int(provider_id),
            "old_team_id": old,
            "new_team_id": target,
            "canonical": canonical,
            "audit_run_id": audit["run_id"],
            "audit_row_sha256": _sha256(
                json.dumps(
                    audit, sort_keys=True, ensure_ascii=False, separators=(",", ":")
                ).encode()
            ),
        }
        if archived["status"] == "approved":
            receipt["approval_pr"] = archived["approval_pr"]
        else:
            receipt["verified_entry_sha256"] = _sha256(
                json.dumps(archived, sort_keys=True, separators=(",", ":")).encode()
            )
        result = (entry, archived, target, receipt, scope_league)
        self.targets[key] = result
        return result

    def team_for(self, table, row):
        """Return a replacement ID only if this archived row needs an approved redirect."""
        if (
            row["provider"] != "apif"
            or row["team_id"] is None
            or row["side"] not in {"home", "away"}
        ):
            return None
        match_id = row["match_id"]
        if match_id not in self.matches:
            self.matches[match_id] = self.db.execute(
                "SELECT league,kickoff_utc,home_team_id,away_team_id FROM matches WHERE match_id=?",
                (match_id,),
            ).fetchone()
        match = self.matches[match_id]
        if match is None:
            return None  # Existing validators handle a row with no match.
        league, kickoff, home, away = match
        expected = home if row["side"] == "home" else away
        old = row["team_id"]
        if old == expected:
            return None
        if old not in self.teams:
            self.teams[old] = self.db.execute(
                "SELECT name FROM teams WHERE id=?", (old,)
            ).fetchone()
        old_name = self.teams[old]
        if old_name is not None and not old_name[0].startswith("apif:team:"):
            return None  # Preserve ordinary corruption checks for non-provisional rows.
        provider_id = row["provider_team_id"]
        if (
            not _positive(old)
            or not _positive(provider_id)
            or (old_name is not None and old_name[0] != f"apif:team:{provider_id}")
            or ("league" in row and row["league"] != league)
        ):
            raise ScopedIdentityRedirectError("技术行与待并队的供应商编号或赛事不符")
        entry, archived, target, receipt, scope_league = self._approval(
            (league, old, str(provider_id))
        )
        if scope_league != league and _canonical(self.aliases, league, str(provider_id)):
            local = self.aliases[league][str(provider_id)]
            if not binding_scope_allows(local, league, kickoff_utc=kickoff):
                raise ScopedIdentityRedirectError("规范球队不在后续本赛事批准范围内")
        if target != expected or not all(
            binding_scope_allows(value, scope_league, kickoff_utc=kickoff)
            for value in (entry, archived)
        ):
            raise ScopedIdentityRedirectError("规范球队不在本场获批范围或不等于当前主客一侧")
        self.original_teams.setdefault(table, {})[row["id"]] = old
        self.receipts[receipt["audit_row_sha256"]] = receipt
        return target
