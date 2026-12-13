"""Missing JC targets preserve source identity proof and the original T78 conditions."""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from test_sfc_report import NOW, build
from test_sfc_report import complete_issue as complete_issue
from test_t52_sfc_bridge import national_bridge as national_bridge
from test_t52_sfc_bridge import snapshot_row
from zucai.report.sfc import _unmapped_reason
from zucai.sfc_digest import _issue_lines
from zucai.sources.c500 import SfcSnapshot
from zucai.sources.sfc import _snapshot_rows


@pytest.mark.parametrize("conflict", ["id", "time", "name"])
def test_missing_club_target_never_overrules_conflicts(national_bridge, conflict):
    session, candidate, fixture, bridge = national_bridge
    candidate.league = bridge["league"] = "英超"
    fixture = replace(fixture, league="英超", home="亚美尼亚", away="塞浦路斯")
    if conflict == "id":
        bridge["away_id"] = "999"
    elif conflict == "time":
        bridge["kickoff_utc"] = (fixture.kickoff_utc + timedelta(minutes=1)).isoformat()
    else:
        bridge["away"] = fixture.home
    session.flush()
    row = snapshot_row(session, fixture, bridge)
    assert row["match_id"] is None and row["reason"] == "conflicting_identity"


@pytest.mark.parametrize("use_approved", [False, True])
def test_missing_target_can_use_printed_name_and_t78(national_bridge, monkeypatch, use_approved):
    session, candidate, fixture, bridge = national_bridge
    candidate.league = bridge["league"] = "英超"
    candidate.kickoff_utc = fixture.kickoff_utc - timedelta(days=10)
    fixture = replace(fixture, league="英超", home="亚美尼亚", away="塞浦路斯")
    bridge["home"] = "未登记印法"
    if use_approved:
        fixture = replace(fixture, home="核准简称")

        def approved(league, team_id, label, *, across_competitions):
            assert (league, team_id, label) == ("英超", fixture.home_id, fixture.home)
            return "亚美尼亚"

        monkeypatch.setattr("zucai.sources.sfc.club_name", approved)
    session.flush()
    issue = SfcSnapshot("26163", None, [fixture], "sale_end_year")
    (row,) = _snapshot_rows(
        session, issue, {fixture.fixture_id: bridge}, mapped_only=True, own_fixtures=True
    )
    assert row["match_id"] == "c500:" + fixture.fixture_id
    assert row["mapping_evidence"]["basis"] == "sfc_own_fixture"
    assert row["mapping_evidence"]["bridge_fallback_reason"] == "target_match_missing"
    assert row["mapping_evidence"]["bridge"] == bridge
    if use_approved:
        assert row["mapping_evidence"]["names"]["home"]["canonical"] == "亚美尼亚"


def test_sfc_discloses_unsold_rows_and_still_uses_model(complete_issue):
    engine, issue, batch = complete_issue
    batch["predictions"][0]["jc_sale_status"] = "not_yet_on_sale"
    report = build(engine, issue, batch)
    assert report["rows"][0]["probabilities"] == batch["predictions"][0]["model_probabilities"]
    report.update(
        publication_schema=1,
        published_utc=None,
        publication_commit=None,
        sale_end_utc=issue.sale_end_utc,
        sale_state="deadline_unconfirmed",
    )
    lines = _issue_lines(
        "state/sfc/26156.json",
        dict(issue_no=issue.issue_no, sale_end_utc=issue.sale_end_utc, snapshot=issue.snapshot),
        [("sfc/26156", report)],
        [],
        NOW,
        lambda path: path,
    )
    assert any("竞彩未开售" in line for line in lines)


def test_reasons_describe_the_actual_gap():
    bridge = {"jc_id": "jc:2043430"}
    evidence = dict(
        basis="exact_team_names", bridge=bridge, bridge_fallback_reason="target_match_missing"
    )
    row = {"mapping_evidence": evidence}
    assert "500 网对照到竞彩编号 2043430" in _unmapped_reason(row, "unmatched")
    evidence["own_fixture_team_gaps"] = {"away": "team_missing"}
    assert _unmapped_reason(row, "unmatched") == "客队未对应到库内已有球队"
    evidence["pending_short_names"] = [
        {"side": "away", "listed_name": "伯恩茅", "provider_team_id": "667"}
    ]
    assert "简称『伯恩茅』（500 网编号 667）还没有批准" in _unmapped_reason(row, "unmatched")
    source = Path(__file__).parents[1] / "src"
    assert not [
        path
        for path in source.rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and "竞彩开售状态未核实".encode() in path.read_bytes()
    ]
