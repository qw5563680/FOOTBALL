"""Walk real archived SFC slots through the approved rename and SFC match lookup."""

import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

from zucai import cloud_feeds, sfc_club_names, sfc_notice_approvals
from zucai.cloud_feeds import restore_feeds
from zucai.db import get_engine, session_scope
from zucai.identity_sfc_notice import propose
from zucai.models import Match, Team
from zucai.sources import apif_scoped_reconcile, sfc
from zucai.sources.c500 import SfcFixture

FIXTURE = Path(__file__).resolve().parents[1] / "data/fixtures/t175"
# Frozen with the archive: the checked-in table changes each time the owner approves a name.
ALIASES = FIXTURE / "api_football_aliases.json"


class ApprovalClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 9, 12, tzinfo=UTC).astimezone(tz)


def _write(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    return path


def test_real_notice_proposals_enable_both_sfc_slots_only_after_scoped_rename(
    tmp_path, monkeypatch
):
    provenance = json.loads((FIXTURE / "provenance.json").read_bytes())
    plan = propose(
        FIXTURE,
        data_commit=provenance["data_commit"],
        aliases=json.loads(ALIASES.read_bytes()),
    )
    metadata = {
        "status": "approved",
        "approved_by": "qw5563680",
        "approved_utc": "2026-12-09T02:00:00Z",
        "approval_pr": "https://github.com/qw5563680/FOOTBALL/pull/1",
    }
    decisions = [dict(proposal, **metadata) for proposal in plan["proposals"]]
    assert len(decisions) == 2
    approvals = _write(tmp_path / "approvals.json", {"version": 1, "decisions": decisions})
    monkeypatch.setattr(sfc_notice_approvals, "PATH", approvals)
    monkeypatch.setattr(sfc_notice_approvals, "datetime", ApprovalClock)

    api = {"欧罗巴": {}}
    clubs = json.loads(sfc_club_names.PATH.read_bytes())
    # Notice names approved later carry their own proofs, which the approvals written above do
    # not hold; keep the checked-in table but this archive's two approvals only.
    for entries in clubs["leagues"].values():
        for key in [k for k, entry in entries.items() if "t175_evidence_sha256" in entry]:
            del entries[key]
    for decision in decisions:
        evidence = decision["evidence"]
        binding = dict(
            metadata,
            canonical=decision["canonical"],
            t175_evidence_sha256=decision["evidence_sha256"],
        )
        api["欧罗巴"][decision["provider_team_id"]] = dict(
            binding, binding_scope={"leagues": ["欧罗巴"], "category": "club/men/senior/first"}
        )
        clubs["leagues"].setdefault("欧罗巴", {})[evidence["provider_listed_team_id"]] = dict(
            binding, label=evidence["listed_name"]
        )
    aliases_path = _write(tmp_path / "api.json", api)
    table = sfc_club_names.load(_write(tmp_path / "sfc.json", clubs))
    monkeypatch.setattr(sfc_club_names, "_table", lambda: table)

    archive = tmp_path / "archive"
    shutil.copytree(FIXTURE, archive)
    database = tmp_path / "before/feeds.db"
    restore_feeds(archive, database)
    issue = json.loads((FIXTURE / "state/sfc/26181.json").read_bytes())["issue"]
    snapshot = {row["seq"]: row for row in issue["snapshot"]}
    engine = get_engine(database)
    try:
        fixtures = {}
        with session_scope(engine) as session:
            for decision in decisions:
                evidence = decision["evidence"]
                row = snapshot[evidence["seq"]]
                fixtures[row["seq"]] = fixture = SfcFixture(
                    seq=row["seq"],
                    fixture_id=row["fixture_id"],
                    league=row["league"],
                    home=row["home"],
                    away=row["away"],
                    kickoff_utc=datetime.fromisoformat(row["source_kickoff_utc"]),
                    ended=False,
                    home_id=row["provider_home_id"],
                    away_id=row["provider_away_id"],
                )
                assert sfc._map_fixture(session, fixture, {}, mapped_only=True)[0] is None

    finally:
        engine.dispose()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(apif_scoped_reconcile, "ALIASES", aliases_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cloud_feeds",
            "scoped-reconcile",
            "--archive",
            str(archive),
            "--run-id",
            "offline-t175",
            "--leagues",
            "3",
        ],
    )
    cloud_feeds.main()
    receipt = cloud_feeds.archive_info(archive)["collection"]["apif_scoped"]
    assert receipt["status"] == "complete" and receipt["rekeyed_matches"] == 0
    assert receipt["decisions"] == 2
    restored = tmp_path / "after/feeds.db"
    restore_feeds(archive, restored)
    state_path = Path("state/sfc/26181.json")
    assert (FIXTURE / state_path).read_bytes() == (archive / state_path).read_bytes()
    engine = get_engine(restored)
    try:
        with session_scope(engine) as session:
            for decision in decisions:
                evidence = decision["evidence"]
                match, status, _, _ = sfc._map_fixture(
                    session, fixtures[evidence["seq"]], {}, mapped_only=True
                )
                assert status == "matched" and match.match_id == evidence["match_id"]
                assert match is session.get(Match, evidence["match_id"])
                assert (match.home_team_id, match.away_team_id) == (
                    evidence["home_team_id"],
                    evidence["away_team_id"],
                )
                assert session.get(Team, match.home_team_id).name == decision["canonical"]
    finally:
        engine.dispose()
