"""T122 publication diagnostics using the trimmed 500.com issue fixture."""

import json
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import delete

from test_sfc_report import NOW, build
from test_sfc_report import complete_issue as complete_issue
from zucai.cloud_feeds import export_feeds
from zucai.daily_digest import generate
from zucai.db import session_scope
from zucai.models import SfcIssue, SfcIssueMatch
from zucai.report.sfc import _csv, _markdown

PENDING = {"side": "away", "provider_team_id": "1923", "listed_name": "奥格斯"}
CANDIDATE = {"match_id": "apif:1648354", "home": "波鸿", "away": "奥格斯堡"}
PENDING_REASON = "简称『奥格斯』（500 网编号 1923）还没有批准"
LEAGUE_REASON = "名单上的赛事名『杯赛原名』还没有登记"


def _unmapped(row, **evidence):
    row.update(
        match_id=None,
        matched_identity=None,
        mapping="unmatched",
        reason="unmatched",
        mapping_evidence={"basis": "exact_team_names", **evidence},
    )


def test_report_discloses_specific_mapping_gaps_without_probabilities(complete_issue, monkeypatch):
    engine, issue, batch = complete_issue
    rows = deepcopy(issue.snapshot)
    _unmapped(
        rows[0],
        pending_short_names=[PENDING],
        possible_fixture=CANDIDATE,
        own_fixture_team_gaps={"away": "team_missing"},
    )
    _unmapped(rows[1], unregistered_league="杯赛原名")
    _unmapped(rows[2], own_fixture_team_gaps={"away": "team_missing"})
    monkeypatch.setattr("zucai.report.sfc.refresh_snapshot", lambda *_: deepcopy(rows))
    report = build(engine, issue, batch, allow_missing=True)
    gap_rows = report["rows"][:3]
    assert [row["probabilities"] for row in gap_rows] == [None, None, None]
    assert PENDING_REASON in gap_rows[0]["reason"]
    assert "客队未对应到库内已有球队" not in gap_rows[0]["reason"]
    assert LEAGUE_REASON in gap_rows[1]["reason"]
    assert "客队未对应到库内已有球队" in gap_rows[2]["reason"]

    report.update(
        publication_schema=1,
        published_utc=None,
        publication_commit=None,
        sale_end_utc=issue.sale_end_utc,
        sale_state="deadline_unconfirmed",
    )
    for rendered in (_markdown(report).decode(), _csv(report).decode("utf-8-sig")):
        assert "无冻结概率；未映射：" + PENDING_REASON in rendered
        assert "无冻结概率；未映射：" + LEAGUE_REASON in rendered


def test_archive_preserves_pending_observations_and_digest_counts_same_batch(
    complete_issue, tmp_path
):
    from zucai.sfc_state import pending_short_names

    engine, original, _ = complete_issue
    number = original.issue_no
    home_pending = {"side": "home", "provider_team_id": "1195", "listed_name": "斯图加"}
    with session_scope(engine) as session:
        issue = session.get(SfcIssue, number)
        rows = deepcopy(issue.snapshot)
        _unmapped(rows[0], pending_short_names=[home_pending, PENDING], possible_fixture=CANDIDATE)
        _unmapped(rows[1], pending_short_names=[PENDING])
        _unmapped(rows[2], unregistered_league="杯赛原名")
        issue.snapshot = rows
        session.execute(delete(SfcIssueMatch).where(SfcIssueMatch.seq.in_([1, 2, 3])))

    observed = original.observed_utc
    pending = pending_short_names(number, rows, observed_utc=observed)
    archive = tmp_path / "archive"
    database = Path(engine.url.database)
    collected = {"status": "complete", "errors": [], "run_id": "offline", "observed_utc": observed}
    day = date(2026, 11, 1)
    export_feeds(database, archive, day, "offline", collection={"sfc": collected})
    manifest_path = archive / "feed_manifest.json"
    manifest = json.loads(manifest_path.read_bytes())

    def render(variant, sfc, *, run_id="offline"):
        manifest["collection"]["sfc"] = sfc
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        return generate(archive, tmp_path / variant, now=NOW, run_id=run_id).read_bytes()

    summary = "还有 2 个简称没批准，2 场因此没对上。"
    baseline = render("baseline", collected)
    assert PENDING_REASON in baseline.decode()
    assert LEAGUE_REASON in baseline.decode()
    assert render("empty", {**collected, "pending_short_names": []}) == baseline
    future = (NOW + timedelta(seconds=1)).isoformat()
    assert (
        render(
            "future",
            {
                **collected,
                "pending_short_names": [{**record, "observed_utc": future} for record in pending],
            },
        )
        == baseline
    )
    same_batch = {**collected, "pending_short_names": pending}
    assert render("stale", same_batch, run_id="later") == render(
        "stale-baseline", collected, run_id="later"
    )
    export_feeds(database, archive, day, "offline", collection={"sfc": same_batch})
    archived = json.loads(manifest_path.read_bytes())["collection"]["sfc"]["pending_short_names"]
    assert archived == [
        dict(
            issue_no=number,
            seq=1,
            league=rows[0]["league"],
            observed_utc=observed,
            possible_fixture=CANDIDATE,
            **home_pending,
        ),
        dict(
            issue_no=number,
            seq=1,
            league=rows[0]["league"],
            observed_utc=observed,
            possible_fixture=CANDIDATE,
            **PENDING,
        ),
        dict(
            issue_no=number,
            seq=2,
            league=rows[1]["league"],
            observed_utc=observed,
            possible_fixture=None,
            **PENDING,
        ),
    ]
    digest = generate(archive, tmp_path / "same-batch", now=NOW, run_id="offline").read_text()
    section = digest.split("## 14 场胜负彩\n", 1)[1].split("\n## ", 1)[0]
    assert section.strip().splitlines()[-1] == summary
    assert digest.count(summary) == 1
