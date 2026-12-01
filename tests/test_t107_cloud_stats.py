"""Technical diagnostics expose fixed codes rather than external exception bodies."""

from zucai import cloud_stats


def test_summary_only_uses_safe_codes_when_structured_issue_is_present(tmp_path, monkeypatch):
    path = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
    report = {
        "status": "partial",
        "requests": 0,
        "errors": ["https://example.invalid/data?token=secret-t107 API_KEY=secret-t107"],
        "reason_codes": ["ARCHIVE_UPLOAD_FAILED"],
        "issues": [
            {"provider": "archive", "endpoint": "archive_upload", "code": "ARCHIVE_UPLOAD_FAILED"}
        ],
    }
    cloud_stats.write_summary(report)
    text = path.read_text()
    assert "ARCHIVE_UPLOAD_FAILED" in text
    assert "https://" not in text and "secret-t107" not in text and "API_KEY" not in text


def test_workflow_outputs_are_safe_status_and_json_codes(tmp_path, monkeypatch):
    import json

    path = tmp_path / "outputs"
    monkeypatch.setenv("GITHUB_OUTPUT", str(path))
    cloud_stats.write_outputs(
        {
            "status": "partial",
            "reason_codes": ["FD_RAW_INVALID", "https://x.invalid/?secret=t107"],
        }
    )
    pairs = dict(line.split("=", 1) for line in path.read_text().splitlines())
    assert pairs["status"] == "partial"
    assert json.loads(pairs["reason_codes"]) == ["FD_RAW_INVALID", "COLLECTION_FAILED"]
    assert "https://" not in path.read_text() and "secret=t107" not in path.read_text()


def test_startup_exception_is_logged_as_constant_without_url_or_token(
    tmp_path, monkeypatch, caplog
):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")

    def fail(*_args, **_kwargs):
        raise ValueError("https://example.invalid/data?token=secret-t107 API_KEY=secret-t107")

    monkeypatch.setattr(cloud_stats, "restore_feeds", fail)
    assert (
        cloud_stats.main(
            [
                "daily",
                "--archive",
                str(tmp_path),
                "--db",
                str(tmp_path / "missing.db"),
                "--run-id",
                "safe-run",
            ]
        )
        == 1
    )
    text = caplog.text
    assert "COLLECTION_FAILED" in text
    assert "https://" not in text and "secret-t107" not in text and "API_KEY" not in text
