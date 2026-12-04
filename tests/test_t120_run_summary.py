"""Daily technical collection writes separate injury and match-stat results."""

from datetime import timedelta

import responses

from test_stats_batch import batch as batch
from test_stats_batch import register
from test_t120_stats_batch import TODAY, _calls, _register_injuries, _run
from test_t120_stats_batch import legacy_injury_catalogue as legacy_injury_catalogue
from zucai.daily_digest import generate
from zucai.stats_schedule import plan


def test_actions_summary_reports_injuries_and_statistics_separately(tmp_path, monkeypatch):
    from zucai.stats_schedule import write_daily_summary

    output = tmp_path / "summary.md"
    output.write_text("prior step\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(output))

    write_daily_summary(
        {
            "daily_injuries": {"planned": 11, "ingested": 11, "requests": 11, "reason_codes": []},
            "daily_statistics": {
                "requests": 289,
                "reason_codes": ["REQUEST_LIMIT_REACHED", "unexpected detail"],
            },
        }
    )

    summary = output.read_text(encoding="utf-8")
    assert summary.startswith("prior step\n")
    assert "伤停：已采 11/11" in summary
    assert "统计：撞上限（REQUEST_LIMIT_REACHED）" in summary
    assert "本班请求 289 次" in summary
    assert "unexpected detail" not in summary


def test_summary_reports_incomplete_injuries_without_blaming_statistics():
    from zucai.stats_schedule import daily_summary_lines

    assert daily_summary_lines(
        {"planned": 11, "ingested": 0, "requests": 1, "reason_codes": ["NETWORK_FAILED"]},
        {"requests": 0, "reason_codes": []},
    ) == ["伤停：已采 0/11（NETWORK_FAILED）。", "统计：本班请求 0 次。"]


def test_daily_summary_survives_following_fd_run_and_reaches_the_digest(
    batch, tmp_path, monkeypatch
):
    _, archive, _, _ = batch
    step_summary = tmp_path / "action-summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(step_summary))
    run = "t120-archive-summary"
    with responses.RequestsMock(assert_all_requests_are_fired=False) as http:
        _register_injuries(http)
        register(http, "102")
        register(http, "103")
        assert _run(batch, run, cap=3)["requests"] == 3
        assert [endpoint for endpoint, _ in _calls(http)] == ["injuries", "injuries", "statistics"]
    before_fd = step_summary.read_text(encoding="utf-8")
    assert "伤停：已采 2/2" in before_fd
    assert "统计：撞上限（REQUEST_LIMIT_REACHED）" in before_fd

    with responses.RequestsMock() as http:
        report = _run(batch, run + "-fd", selection=plan(None, "2026", "fd", TODAY))
        assert not http.calls
    assert report["requests"] == 0
    assert step_summary.read_text(encoding="utf-8") == before_fd
    digest = generate(archive, tmp_path / "daily", now=TODAY + timedelta(minutes=1), run_id=run)
    header = digest.read_text(encoding="utf-8").split("## ", 1)[0]
    assert "伤停：已采 2/2" in header
    assert "统计：撞上限（REQUEST_LIMIT_REACHED）" in header
