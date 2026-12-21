"""Offline weekly downloads, independent daily publications and digest editions."""

import json
import re
from datetime import timedelta

import pytest
import responses

from test_cloud_apis import FIXTURES, configure_fd, forget_fd_success, mock_apis, run_apis
from test_cloud_apis import environment as environment
from test_daily_digest import NOW
from test_daily_digest import digest_archive as digest_archive
from test_stats_batch import Release
from test_t66_fd_schedule import FD_URL, STATE
from zucai.cloud_apis import fd_due
from zucai.cloud_feeds import archive_info
from zucai.daily_digest import generate
from zucai.stats_batch import _batch_collection, collect_batch
from zucai.stats_cursor import CURSOR_FILE, load_cursor, save_cursor
from zucai.stats_failures import REASON_CODES, reason_label
from zucai.stats_schedule import daily_summary_lines, plan, record, unit


def test_every_reason_is_chinese_in_both_daily_sections():
    for code in REASON_CODES:
        label = reason_label(code)
        assert re.search("[一-龥]", label) and code not in label
        lines = daily_summary_lines(
            {"planned": 14, "ingested": 13, "reason_codes": [code]},
            {"requests": 1, "reason_codes": [code]},
        )
        assert len(lines) == 2 and all(label in line and code not in line for line in lines)
        assert ("撞上限" in lines[1]) == (code == "REQUEST_LIMIT_REACHED")


def edition(archive, out, run, at, steps=()):
    path = archive / "feed_manifest.json"
    manifest = json.loads(path.read_bytes())
    collection = manifest["collection"]
    collection.update(
        jc={"status": "complete"},
        apif={"status": "complete"},
        fdorg={"status": "complete"},
        fd={"status": "skipped", "reason": "本周已采过"},
    )
    outputs = {}
    for provider, outcome in steps:
        fd = provider == "fd"
        failed = outcome == "failed"
        codes = {"failed": ["CONTEXT_REFRESH_FAILED"], "rows": ["INGEST_REJECTED"]}.get(outcome, [])
        status = "partial" if codes else "complete"
        report = dict(
            mode="daily",
            run_id=run + ("-fd" if fd else ""),
            observed_utc=at.isoformat(),
            status=status,
            inserted=0 if failed else 16,
            rejected_rows=int(outcome == "rows"),
            reason_codes=codes,
            archive_failed=failed,
        )
        if fd:
            report["reused_files"] = int(not failed)
            collection["fd"] = {"status": "complete"}
        else:
            report["daily_injuries"] = dict(
                run_id=run, observed_utc=at.isoformat(), planned=14, ingested=14, reason_codes=[]
            )
            report["daily_statistics"] = dict(
                run_id=run, observed_utc=at.isoformat(), requests=1, reason_codes=codes
            )
        collection = _batch_collection({"collection": collection}, report, fd_only=fd)
        outputs[provider] = {"status": status, "reason_codes": json.dumps(codes)}
    manifest["collection"] = collection
    path.write_text(json.dumps(manifest))
    return (
        generate(
            archive, out / run, run_id=run, now=at + timedelta(minutes=1), stats_collection=outputs
        )
        .read_text()
        .split("## ", 1)[0]
    )


@pytest.mark.parametrize("provider,label", [("fd", "FD"), ("apif", "API-Football")])
def test_archive_warning_lives_until_that_source_recovers(
    digest_archive, tmp_path, provider, label
):
    other = "apif" if provider == "fd" else "fd"

    def render(run, minutes, steps=()):
        return edition(digest_archive, tmp_path, run, NOW + timedelta(minutes=minutes), steps)

    normal = render("normal", 0, [(provider, "ok")])
    assert "没存上" not in normal and "已补上" not in normal
    assert "竞彩 jc=完整" in normal and "football-data.org fdorg=完整" in normal
    assert "API-Football apif=完整" in normal
    failed = render("lost", 5, [(provider, "failed")])
    assert f"技术统计采集：{label}" in failed and "这一班技术数据一行没存上" in failed
    assert "下一班重试" in failed and "CONTEXT_REFRESH_FAILED" not in failed
    later = render("later", 15, [(other, "ok")])
    assert "18:05" in later and "一行没存上" in later and "已补上" not in later
    assert (
        reason_label("CONTEXT_REFRESH_FAILED") in failed
        and reason_label("CONTEXT_REFRESH_FAILED") in later
    )
    fixed = render("fixed", 25, [(provider, "rows")])
    assert "18:05 那班没存上，18:25 这班已补上" in fixed
    assert "存上 16 行、挡在库外 1 行" in fixed and "下一班重试" not in fixed
    after = render("after", 30, [(other, "ok")])
    assert "没存上" not in after and "已补上" not in after and "挡在库外" not in after
    render("again", 35, [(provider, "failed")])
    tomorrow = render("tomorrow", 360)
    assert "没存上" not in tomorrow and "已补上" not in tomorrow
    assert "fd=本班不采（本周已采过）" in tomorrow and "football-data 英国站" in tomorrow
    render("new-day", 365, [(other, "ok")])
    assert "daily_archives" not in archive_info(digest_archive)["collection"]["stats"]


def test_both_failures_survive_fd_publish_and_only_apif_recovers(digest_archive, tmp_path):
    failed = edition(digest_archive, tmp_path, "both", NOW, [("apif", "failed"), ("fd", "failed")])
    assert failed.count("这一班技术数据一行没存上") == 2
    after = edition(
        digest_archive, tmp_path, "partial", NOW + timedelta(minutes=5), [("apif", "ok")]
    )
    assert "技术统计采集：API-Football 18:00 那班没存上，18:05 这班已补上" in after
    assert "技术统计采集：FD" in after and "一行没存上" in after
    again = edition(
        digest_archive, tmp_path, "twice", NOW + timedelta(minutes=10), [("fd", "failed")]
    )
    assert again.count("一行没存上") == 2 and "已补上" not in again
    fixed = edition(digest_archive, tmp_path, "fixed", NOW + timedelta(minutes=15), [("fd", "ok")])
    for when in ("18:00", "18:10"):
        assert f"FD {when} 那班没存上，18:15 这班已补上" in fixed


def test_status_words_and_safe_fallback(digest_archive, tmp_path):
    path = digest_archive / "feed_manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["collection"].update(
        jc={"status": "failure"},
        apif={"status": "failed"},
        fd={"status": "skipped"},
        fdorg={"status": "partial"},
    )
    path.write_text(json.dumps(manifest))
    text = generate(digest_archive, tmp_path / "daily", now=NOW).read_text()
    states = next(line for line in text.splitlines() if line.startswith("采集状态："))
    assert "竞彩 jc=失败" in states and "API-Football apif=失败" in states
    assert "football-data 英国站 fd=本班不采（未记录原因）" in states
    assert "football-data.org fdorg=不完整" in states


def test_weekly_receipt_requires_every_exact_file_even_after_beijing_midnight(environment):
    path = environment / CURSOR_FILE
    cursor = load_cursor(path)

    def item(code, sha):
        return unit("fd", code, 2026, sha * 64, league=code, phase="daily")

    first, old, second = item("E0", "a"), item("E1", "b"), item("E1", "c")
    cursor["fd_weekly_keys"] = [first["key"], second["key"]]
    record(cursor, first, "ok", NOW)
    record(cursor, old, "ok", NOW)
    later = NOW + timedelta(hours=7)
    for outcome in (None, "error", "ok"):
        if outcome:
            record(cursor, second, outcome, NOW, rejected_rows=3)
        save_cursor(path, cursor)
        assert fd_due(later, state=environment / STATE) == (outcome != "ok")


@pytest.fixture
def weekly_fd(environment, tmp_path, monkeypatch):
    forget_fd_success(environment)
    configure_fd(monkeypatch, tmp_path)
    # Combine the match columns from T14 with the technical columns from T31.
    header, row = (FIXTURES / "fd.csv").read_bytes().splitlines()
    fields, values = (FIXTURES.parent / "t31/fd.csv").read_bytes().splitlines()
    csv = (
        header
        + b","
        + fields.split(b",", 5)[5]
        + b"\n"
        + row
        + b","
        + values.split(b",", 5)[5]
        + b"\n"
    )
    invalid_row = csv.splitlines(keepends=True)[1].replace(b"01/11/2026", b"31/11/2026")

    def collect(name, at, due, rejected=1):
        monkeypatch.setattr("test_cloud_apis.CLOCK", at)
        with responses.RequestsMock() as http:
            mock_apis(http)
            if due:
                http.get(FD_URL, body=csv + invalid_row * rejected)
            work = run_apis(tmp_path, monkeypatch, environment, name)
            assert sum(call.request.url == FD_URL for call in http.calls) == int(due)
        return work / "data/zucai.db"

    return collect


def test_fd_upload_failure_reports_rejected_rows_separately(weekly_fd, environment, tmp_path):
    database = weekly_fd("lost", NOW, True, rejected=4)
    with responses.RequestsMock() as http:
        report = collect_batch(
            database,
            environment,
            plan("E0", "2026", "fd", NOW),
            release=Release(tmp_path / "release", fail="stats-raw"),
            run_id="lost-fd",
            now=NOW,
            daily=True,
        )
        assert not http.calls
    assert report["archive_failure_code"] == "ARCHIVE_UPLOAD_FAILED"
    assert report["reason_codes"] == ["INGEST_REJECTED", "ARCHIVE_UPLOAD_FAILED"]
    note = archive_info(environment)["collection"]["stats"]["daily_archives"]["fd"]
    assert note["failures"][0]["reason_codes"] == ["ARCHIVE_UPLOAD_FAILED"]
    outputs = {
        "fd": {"status": report["status"], "reason_codes": json.dumps(report["reason_codes"])}
    }
    digest = generate(
        environment, tmp_path / "daily", run_id="lost", now=NOW, stats_collection=outputs
    )
    expected = [
        "技术统计采集：FD 这一班技术数据一行没存上（原因：技术数据存档上传失败），下一班重试。",
        "技术统计采集：FD 存上 0 行、挡在库外 4 行。",
    ]

    def fd_lines(path):
        lines = [line.removeprefix("- ") for line in path.read_text().splitlines()]
        return [line for line in lines if line.startswith("技术统计采集：FD")]

    assert fd_lines(digest) == expected
    assert fd_lines(database.parent.parent / "summary.md") == expected
    later = generate(environment, tmp_path / "next", run_id="later", now=NOW + timedelta(hours=1))
    assert fd_lines(later) == [expected[0].replace("这一班", "18:00 那班")]


@pytest.mark.parametrize("fail", [True, False])
def test_weekly_fd_retries_only_uncommitted_files(weekly_fd, environment, tmp_path, fail):
    release = Release(tmp_path / "release")
    at = NOW
    for index in range(1 + int(fail)):
        run = f"weekly-{index}"
        database = weekly_fd(run, at, True)
        release.fail = "stats-raw" if fail and index == 0 else None
        with responses.RequestsMock() as http:
            report = collect_batch(
                database,
                environment,
                plan("E0", "2026", "fd", at),
                release=release,
                run_id=run + "-fd",
                now=at,
                daily=True,
            )
            assert not http.calls
        summary = (database.parent.parent / "summary.md").read_text()
        at += timedelta(hours=1)
        if release.fail:
            assert "这一班技术数据一行没存上" in summary and "下一班重试" in summary
            assert report["archive_failed"] and report["inserted"] == 0
            assert not report.get("fd_saved")
            saved = archive_info(environment)["collection"]["stats"]
            assert saved["daily_archives"]["fd"]["failures"][0]["run_id"] == run
            assert not saved.get("fd_saved")
            assert fd_due(at, state=environment / STATE)
        else:
            assert "存上 16 行、挡在库外 1 行" in summary
            assert report["inserted"] == 16 and report["rejected_rows"] == 1, report
            assert not fd_due(at, state=environment / STATE)
            saved = archive_info(environment)["collection"]["stats"]
            assert saved["daily_archives"]["fd"]["recovered"] is fail
    records = load_cursor(environment / CURSOR_FILE)["records"]
    assert len(records) == 1 and next(iter(records.values()))["outcome"] == "ok"
    weekly_fd("skip-again", at, False)
    assert archive_info(environment)["collection"]["fd"]["status"] == "skipped"
