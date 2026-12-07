"""T169: new defaults and presentation preserve frozen historical report bytes."""

import hashlib
import json
from datetime import timedelta
from pathlib import Path

import pytest

from sfc_publication_support import commit_report, confirm_report
from test_sfc_daily import files, freeze, install_results
from test_sfc_daily import sfc_archive as sfc_archive
from test_sfc_report import NOW
from test_sfc_report import complete_issue as complete_issue
from zucai import sfc_reports
from zucai.cli import build_parser
from zucai.cloud_feeds import export_feeds
from zucai.db import session_scope
from zucai.pick_nine import DEFAULT_PICK_NINE_MAX_LINES, DEFAULT_SFC_MAX_LINES, optimize_pick_nine
from zucai.report.sfc import (
    build_sfc_report,
    optimize_cover,
    pick_nine_multi_lines,
    write_sfc_report,
)
from zucai.scoreboard.score import read_results
from zucai.scoreboard.sfc import settle
from zucai.sfc_reports import read_report, read_reports


def test_new_reports_and_both_optimizers_default_to_864(complete_issue):
    engine, issue, batch = complete_issue
    probabilities = [row["model_probabilities"] for row in batch["predictions"]]
    small = optimize_cover(probabilities, 64)
    large = optimize_cover(probabilities)
    assert DEFAULT_SFC_MAX_LINES == DEFAULT_PICK_NINE_MAX_LINES == 864
    assert large == optimize_cover(probabilities, 864)
    assert small["selections"] != large["selections"]
    assert large["coverage_probability"] >= small["coverage_probability"]
    assert large["lines"] <= 864
    with session_scope(engine) as session:
        report = build_sfc_report(session, issue, batch, forecast_sha256="a" * 64, generated=NOW)
    assert report["max_lines"] == report["pick_nine_max_lines"] == 864
    assert report["combo"] == large
    assert optimize_pick_nine(report["rows"])["max_lines"] == 864
    args = build_parser().parse_args(["report", "sfc", "--batch", "frozen.json", "--out", "new"])
    assert args.max_lines == 864


def test_only_fourteen_cap_change_versions_same_run_without_overwriting(
    complete_issue, tmp_path, monkeypatch
):
    engine, issue, batch = complete_issue
    for prediction in batch["predictions"]:
        prediction.update(
            model_probabilities={"h": 1.0, "d": 0.0, "a": 0.0},
            score_matrix=[[0.0, 0.0], [1.0, 0.0]],
        )
    archive = tmp_path / "archive"
    export_feeds(Path(engine.url.database), archive, NOW.date(), "offline")
    freeze(archive, tmp_path / "stage", batch, "same-run", NOW)
    monkeypatch.setattr(sfc_reports, "DEFAULT_SFC_MAX_LINES", 64)
    assert sfc_reports.publish_reports(archive, now=NOW) == [issue.issue_no]
    [(original_path, first)] = read_reports(archive, include_unconfirmed=True)
    original = files(archive / original_path)
    monkeypatch.setattr(sfc_reports, "DEFAULT_SFC_MAX_LINES", 864)
    assert sfc_reports.publish_reports(archive, now=NOW) == [issue.issue_no]
    versions = dict(read_reports(archive, include_unconfirmed=True))
    [(new_path, second)] = [(p, r) for p, r in versions.items() if p != original_path]
    assert "-mapping-" in new_path
    assert first["max_lines"] == 64 and second["max_lines"] == 864
    assert all(first[key] == second[key] for key in ("rows", "source", "pick_nine_max_lines"))
    assert files(archive / original_path) == original
    assert sfc_reports.publish_reports(archive, now=NOW) == []


def _multi_report():
    return dict(
        source={"sale_end_utc": "2026-11-08T11:00:00Z"},
        sale_end_utc="2026-11-08T11:00:00Z",
        sale_state="published_before_deadline",
        published_utc="2026-11-08T10:00:00Z",
        mode="prematch",
        pick_nine_max_lines=864,
        pick_nine_rule=2,
        rows=[
            dict(
                seq=n,
                home="主",
                away="客",
                kickoff_utc="2026-11-08T12:00:00Z",
                probabilities={"h": 0.5, "d": 0.3, "a": 0.2},
            )
            for n in range(1, 15)
        ],
    )


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("unconfirmed", "未确认报告在截止前发布"),
        ("replay", "没有赛前冻结预测"),
        ("few", "只有 8 场有可用赛前概率，不足 9 场"),
        ("conflict", "官方公告和 500 网的场序或主客队不一致"),
    ],
)
def test_multi_heading_keeps_each_unavailable_reason(case, reason):
    report = _multi_report()
    if case == "unconfirmed":
        report["sale_state"] = "deadline_unconfirmed"
    elif case == "replay":
        report["mode"] = "historical_replay"
    elif case == "few":
        report["rows"] = report["rows"][:8]
    else:
        report["source"]["official_verification"] = {
            "differences": [{"status": "conflict", "field": "home"}]
        }
    text = "\n".join(pick_nine_multi_lines(report))
    assert text.startswith("### 任九 · 模型复式\n") and reason in text
    assert "任九 · 模型单选" not in text and "| 原场号 |" not in text


def test_old_markdown_with_single_section_still_reads_and_checks_exact_hash(
    complete_issue, tmp_path
):
    engine, issue, batch = complete_issue
    archive = tmp_path / "archive"
    directory = f"sfc/{issue.issue_no}/history/legacy-64"
    with session_scope(engine) as session:
        report = build_sfc_report(
            session,
            issue,
            batch,
            forecast_sha256="a" * 64,
            generated=NOW,
            max_lines=64,
            pick_nine_max_lines=64,
        )
    write_sfc_report(report, archive / directory)
    markdown = archive / directory / "report.md"
    markdown.write_bytes(markdown.read_bytes() + "### 任九 · 模型单选\n\n历史冻结内容。\n".encode())
    manifest_path = archive / directory / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"]["report.md"] = hashlib.sha256(markdown.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    before = files(archive)
    assert read_report(archive, directory)["max_lines"] == 64
    assert files(archive) == before
    markdown.write_bytes(markdown.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="SHA256"):
        read_report(archive, directory)


@pytest.mark.parametrize("new_report", [False, True])
def test_settlement_uses_latest_published_cap_and_keeps_older_bytes(
    sfc_archive, monkeypatch, new_report
):
    archive, database, _, issue = sfc_archive
    monkeypatch.setattr(sfc_reports, "DEFAULT_SFC_MAX_LINES", 64)
    assert sfc_reports.publish_reports(archive, now=NOW, pick_nine_max_lines=64)
    confirm_report(archive)
    old_history = files(archive / f"sfc/{issue.issue_no}/history")
    if new_report:
        monkeypatch.setattr(sfc_reports, "DEFAULT_SFC_MAX_LINES", 864)
        at = NOW + timedelta(minutes=2)
        assert sfc_reports.publish_reports(archive, now=at, pick_nine_max_lines=864)
        commit_report(archive, (at + timedelta(minutes=1)).isoformat())
        assert sfc_reports.confirm_publication(archive)
    install_results(database)
    added, summary = settle(archive, read_results(database), [], NOW + timedelta(days=2))
    [record] = added
    latest = json.loads((archive / record["report_path"]).read_bytes())
    cap = 864 if new_report else 64
    assert latest["max_lines"] == latest["pick_nine_max_lines"] == cap
    pick = summary["pick_nine_multi"][issue.issue_no]
    assert pick["report_path"] == record["report_path"]
    assert all(
        (archive / f"sfc/{issue.issue_no}/history" / path).read_bytes() == raw
        for path, raw in old_history.items()
    )


@pytest.mark.parametrize("cap", [64, 864])
@pytest.mark.parametrize("missing", [False, True])
def test_digest_displays_each_frozen_cap_for_cover_and_overflow(
    complete_issue, tmp_path, monkeypatch, cap, missing
):
    from zucai.daily_digest import generate

    engine, issue, batch = complete_issue
    if missing:
        batch["predictions"] = []
    archive = tmp_path / "archive"
    export_feeds(Path(engine.url.database), archive, NOW.date(), "offline")
    freeze(archive, tmp_path / "stage", batch, "digest-cap", NOW)
    monkeypatch.setattr(sfc_reports, "DEFAULT_SFC_MAX_LINES", cap)
    assert sfc_reports.publish_reports(archive, now=NOW, pick_nine_max_lines=cap)
    confirm_report(archive)
    [(_, report)] = read_reports(archive)
    text = generate(archive, tmp_path / "digest", now=NOW + timedelta(minutes=2)).read_text()
    if missing:
        assert f"超过 {cap} 注上限" in text
    else:
        assert f"复式 {report['combo']['lines']} 注 / 上限 {cap}；" in text
        assert "单选首项" in text and "各取模型最高项" in text
    assert "### 任九 · 模型复式" in text
    assert "### 任九 · 模型单选" not in text
    assert "按相同精度计算的一注方案" not in text and "同一期单选" not in text
