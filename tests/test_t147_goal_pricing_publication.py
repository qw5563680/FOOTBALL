"""Offline coverage of the actual shell, local data-branch pushes, and attachment receipts."""

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from shlex import quote
from textwrap import dedent

import pytest
from sqlalchemy import select

from sfc_publication_support import REF, commit_report, git, prepare_remote
from test_cloud_predict import NOW, scheduled_archive  # noqa: F401
from test_forecast_archive import staged_run
from test_stats_rows import LocalRelease
from zucai import cloud_predict, forecast_archive, forecast_publication
from zucai.cloud_feeds import digest, export_feeds
from zucai.db import get_engine, session_scope
from zucai.models import Match, MatchStat
from zucai.predict.goal_pricing.daily import unavailable_attachment
from zucai.report.render import load_batch
from zucai.stats_archive import ROW_TABLES, ROWS_MANIFEST
from zucai.stats_rows import publish_rows

ROOT = Path(__file__).resolve().parents[1]
RUN = "147-1"


def _add_release_technical_rows(archive, tmp_path, release):
    database = tmp_path / "seed.db"
    engine = get_engine(database)
    with session_scope(engine) as session:
        league_matches = session.scalars(
            select(Match).where(Match.source == "fd").order_by(Match.kickoff_utc).limit(24)
        )
        for index, match in enumerate(league_matches):
            for side, team_id, value in (
                ("home", match.home_team_id, 4 + index % 7),
                ("away", match.away_team_id, 3 + index % 4),
            ):
                session.add(
                    MatchStat(
                        provider="fd",
                        provider_fixture_id=match.match_id,
                        endpoint="csv",
                        record_key=f"{side}:shots_on_target",
                        match_id=match.match_id,
                        team_id=team_id,
                        side=side,
                        period_basis="90",
                        extra_time_included=False,
                        eligible_90=True,
                        captured_utc=NOW,
                        available_utc=None,
                        availability_basis="backfilled",
                        raw_sha256="a" * 64,
                        raw_location="fixture",
                        parser_version="t147-offline",
                        version=1,
                        stat_key="shots_on_target",
                        raw_value=value,
                        value=value,
                        unit="count",
                    )
                )
    engine.dispose()
    publish_rows(
        database,
        tmp_path / "release-staging",
        release=release,
        tag="stats-raw-202611",
        run_id=RUN,
    )
    export_feeds(database, archive, NOW.date(), "seed-with-technical-rows")


def _prepare_formal(archive, params, state, monkeypatch):
    remote = prepare_remote(archive, (NOW - timedelta(minutes=1)).isoformat())
    snapshot = git(archive, "rev-parse", "HEAD")
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    formal = cloud_predict.run(archive, params, RUN, production_state=state, feed_commit=snapshot)
    assert formal["formal_train_predict_seconds"] > 0
    with pytest.raises(ValueError, match="正式预测缺少有效发布回执"):
        cloud_predict.run_goal_pricing(archive, RUN, state, code_sha="a" * 40)
    commit_report(archive, (NOW + timedelta(seconds=1)).isoformat())
    published = NOW + timedelta(minutes=1)
    forecast_publication.confirm_publication(archive, clock=lambda: published)
    formal_head = commit_report(archive, (published + timedelta(seconds=1)).isoformat())
    return formal, remote, formal_head, published


@pytest.mark.parametrize(
    ("mode", "goal_reason"),
    [
        ("success", None),
        ("goal_failed", "failed"),
        ("goal_timeout", "timeout"),
        ("experiment_failed", None),
    ],
)
def test_goal_pricing_after_existing_experiments(
    scheduled_archive,  # noqa: F811
    tmp_path,
    monkeypatch,
    mode,
    goal_reason,
):
    archive, params = scheduled_archive
    state = tmp_path / "production-state"
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    manifest_sha = digest(archive / ROWS_MANIFEST)
    formal, remote, formal_head, published = _prepare_formal(archive, params, state, monkeypatch)
    frozen_database = (state / "zucai.db").read_bytes()
    with closing(sqlite3.connect(state / "zucai.db")) as db:
        assert all(db.execute(f"SELECT count(*) FROM {t}").fetchone() == (0,) for t in ROW_TABLES)

    # Source version and legacy experiment code run through their normal CLI. Only the
    # external Release service is redirected to an offline directory.
    cli = tmp_path / "offline_predict.py"
    cli.write_text(
        dedent(
            f"""\
            import sys
            from datetime import datetime
            from pathlib import Path
            from test_stats_rows import LocalRelease
            from zucai import cloud_predict, experimental_archive
            from zucai.predict.goal_pricing import technical

            worker = experimental_archive.freeze_parallel
            release = LocalRelease(Path({str(tmp_path / "release")!r}))
            experimental_archive.freeze_parallel = lambda *args, **kwargs: worker(
                *args, **kwargs, release_factory=lambda: release
            )
            technical.ReleaseStore = lambda: release
            cloud_predict._now = lambda: datetime.fromisoformat({published.isoformat()!r})
            cloud_predict.main()
            """
        ),
        newline="\n",
    )
    python = tmp_path / "python"
    python.write_text(
        dedent(
            f"""\
            #!/usr/bin/env bash
            set -euo pipefail
            if [[ "${{1:-}}" == -m && "${{2:-}}" == zucai.cloud_predict ]]; then
              if [[ "$3" == experiments ]]; then
                [[ "$MODE" != experiment_failed ]] || exit 21
                exec {quote(sys.executable)} {quote(str(cli))} "${{@:3}}"
              fi
              if [[ "$3" == goal-pricing && $# == 11 && "$MODE" == goal_* ]]; then
                for batch in "$5"/forecasts/*/"$7"; do
                  printf '{{"interrupted":' > "$batch/goal_pricing.json"
                done
                [[ "$MODE" != goal_failed ]] || exit 22
                sleep 5
              fi
              if [[ "$3" == goal-pricing ]]; then
                exec {quote(sys.executable)} {quote(str(cli))} "${{@:3}}"
              fi
            fi
            exec {quote(sys.executable)} "$@"
            """
        ),
        newline="\n",
    )
    python.chmod(0o755)
    timeout = tmp_path / "timeout"
    timeout.write_text(
        dedent(
            """\
            #!/usr/bin/env bash
            if [[ "$MODE" == goal_timeout && " $* " == *" goal-pricing "* &&
                  " $* " != *" --reason "* ]]; then
              exec /usr/bin/timeout --signal=TERM --kill-after=1s 1s "${@:4}"
            fi
            exec /usr/bin/timeout "$@"
            """
        ),
        newline="\n",
    )
    timeout.chmod(0o755)
    summary = tmp_path / "summary.md"
    subprocess.run(
        [
            "bash",
            str(ROOT / "scripts/publish-football-experiments.sh"),
            str(archive),
            str(state),
            "60",
        ],
        env=dict(
            os.environ,
            PATH=os.pathsep.join((str(tmp_path), os.environ["PATH"])),
            PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT / "tests"))),
            ZUCAI_PARAMS=str(params),
            GITHUB_RUN_ID="147",
            GITHUB_RUN_ATTEMPT="1",
            GITHUB_STEP_SUMMARY=str(summary),
            MODE=mode,
        ),
        check=True,
        cwd=tmp_path,
        timeout=60,
    )
    assert git(archive, "rev-parse", "HEAD") == formal_head
    assert git(archive, "status", "--porcelain") == ""
    assert git(archive, "worktree", "list", "--porcelain").count("worktree ") == 1
    assert (state / "zucai.db").read_bytes() == frozen_database
    final = tmp_path / "published"
    git(tmp_path, "clone", "--branch", "data/football-feeds", str(remote), str(final))
    manifest = forecast_archive.verify_forecasts(
        final, require_goal_pricing_receipts=True, require_web_facts_receipts=True
    )
    published_run = manifest["runs"][RUN]
    paths = []
    goal_commit = None
    for day, entry in published_run["forecasts"].items():
        path = entry["goal_pricing_path"]
        paths.append(path)
        assert path == f"forecasts/{day}/{RUN}/goal_pricing.json"
        document = json.loads((final / path).read_bytes())
        goal_commit = entry["goal_pricing_publication_evidence"]["commit"]
        assert document["schema_version"] == 3
        assert document["status"] == ("complete" if goal_reason is None else "unavailable")
        assert document["reason_code"] == goal_reason
        assert document["absence_variant"] == {
            "model_version": "t148-v1",
            "status": "unavailable",
            "reason_code": goal_reason or "absence_training_empty",
            "training_absence_rows": 0 if goal_reason is None else None,
            "predictions": [],
        }
        assert (
            document["timings_seconds"]["formal_train_predict"]
            == (formal["formal_train_predict_seconds"])
        )
        assert document["database_sha256"] == digest(state / "zucai.db")
        assert document["technical_manifest_sha256"] == manifest_sha
        if goal_reason is None:
            assert document["predictions"]
            assert document["technical_rows"] == dict.fromkeys(ROW_TABLES, 0) | {"match_stats": 48}
            assert document["technical_training_matches"] == 24
            assert all(
                document["timings_seconds"][phase] >= 0
                for phase in ("restore_technical", "read", "fit", "predict")
            )
        else:
            assert document["predictions"] == []
        experimental = json.loads((final / entry["experimental_path"]).read_bytes())
        assert "experimental_publication_evidence" in entry
        assert "absences_publication_evidence" in entry
        assert "web_facts_publication_evidence" in entry
        if mode == "experiment_failed":
            assert "experiment_failed" in json.dumps(experimental)
    assert set(git(final, "diff", "--name-only", f"{goal_commit}^", "HEAD").splitlines()) == {
        "forecast_manifest.json",
        *paths,
    }
    before = json.loads(git(final, "show", f"{goal_commit}^:forecast_manifest.json"))["runs"][RUN]
    for day, entry in published_run["forecasts"].items():
        assert {k: v for k, v in entry.items() if not k.startswith("goal_pricing_")} == (
            before["forecasts"][day]
        )
        for filename in forecast_archive.REPORT_FILES:
            primary = f"{entry['path']}/{filename}"
            assert (archive / primary).read_bytes() == (final / primary).read_bytes()
    summary_text = summary.read_text()
    assert "正式模型训练 + 出预测" in summary_text
    if goal_reason is None:
        assert "取回技术行 " in summary_text
    assert (
        "进球定价后台附件及发布回执已确认" in summary_text
        if goal_reason is None
        else (f"后台未生成（{goal_reason}）" in summary_text)
    )
    assert (
        "实验未生成（experiment_failed）" in summary_text
        if mode == "experiment_failed"
        else ("实验阶段归档及发布回执已确认" in summary_text)
    )


def _change_technical_feed(archive, edit):
    feed_path = archive / "feed_manifest.json"
    feed = json.loads(feed_path.read_bytes())
    edit(feed["technical_data"])
    forecast_archive._write(archive / ROWS_MANIFEST, feed["technical_data"])
    feed["files"][ROWS_MANIFEST] = digest(archive / ROWS_MANIFEST)
    forecast_archive._write(feed_path, feed)


def test_goal_pricing_uses_the_formal_data_commit_after_the_data_branch_advances(
    scheduled_archive,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    archive, params = scheduled_archive
    state = tmp_path / "production-state"
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    pinned_sha = digest(archive / ROWS_MANIFEST)
    formal, _, _, published = _prepare_formal(archive, params, state, monkeypatch)
    frozen = (state / "zucai.db").read_bytes()

    def remove_rows(block):
        for table in ROW_TABLES:
            block["counts"][table] = 0
        block["row_shards"] = []
        block.pop("snapshot", None)
        block.pop("checksum_asset", None)

    _change_technical_feed(archive, remove_rows)
    commit_report(archive, (published + timedelta(minutes=1)).isoformat())
    (state / ROWS_MANIFEST).write_bytes((archive / ROWS_MANIFEST).read_bytes())
    assert digest(archive / ROWS_MANIFEST) != pinned_sha
    assert digest(archive / "feed_manifest.json") != formal["feed_manifest_sha256"]
    run = cloud_predict.run_goal_pricing(archive, RUN, state, code_sha="a" * 40, release=release)
    for entry in run["forecasts"].values():
        document = json.loads((archive / entry["goal_pricing_path"]).read_bytes())
        assert document["status"] == "complete"
        assert document["technical_manifest_sha256"] == pinned_sha
        assert document["technical_rows"]["match_stats"] == 48
        assert document["technical_training_matches"] == 24
    assert (state / "zucai.db").read_bytes() == frozen


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("zero", "technical_data_empty"),
        ("download", "technical_restore_failed"),
        ("hash", "technical_data_invalid"),
        ("count", "technical_data_invalid"),
        ("pin", "technical_data_invalid"),
    ],
)
def test_technical_restore_gaps_freeze_no_prediction_rows(
    scheduled_archive,  # noqa: F811
    tmp_path,
    monkeypatch,
    fault,
    reason,
):
    archive, params = scheduled_archive
    state = tmp_path / "production-state"
    release = LocalRelease(tmp_path / "release")
    if fault not in {"zero", "pin"}:
        _add_release_technical_rows(archive, tmp_path, release)
    if fault == "count":

        def change_count(block):
            block["counts"]["match_stats"] += 1
            block["row_shards"][0]["counts"]["match_stats"] += 1
            block["row_shards"][0]["rows"] += 1

        _change_technical_feed(archive, change_count)
    if fault in {"download", "hash"}:
        block = json.loads((archive / ROWS_MANIFEST).read_bytes())
        shard = block["row_shards"][0]
        asset = release.root / shard["tag"] / shard["name"]
        if fault == "download":
            asset.unlink()
        else:
            broken = bytearray(asset.read_bytes())
            broken[-1] ^= 1
            asset.write_bytes(broken)
    manifest_sha = digest(archive / ROWS_MANIFEST)
    formal, _, _, _ = _prepare_formal(archive, params, state, monkeypatch)
    if fault == "pin":
        index = forecast_archive.verify_forecasts(archive)
        index["runs"][RUN]["feed_manifest_sha256"] = "a" * 64
        forecast_archive._write(archive / forecast_archive.MANIFEST, index)
        manifest_sha = None
    frozen = (state / "zucai.db").read_bytes()
    run = cloud_predict.run_goal_pricing(archive, RUN, state, code_sha="a" * 40, release=release)
    for entry in run["forecasts"].values():
        document = json.loads((archive / entry["goal_pricing_path"]).read_bytes())
        assert document["status"] == "unavailable"
        assert document["reason_code"] == reason
        assert document["predictions"] == []
        assert document["technical_manifest_sha256"] == manifest_sha
        assert document["database_sha256"] == formal["database_sha256"]
    assert (state / "zucai.db").read_bytes() == frozen


def test_goal_pricing_path_hash_and_post_push_receipt(tmp_path):
    archive = tmp_path / "archive"
    stage, run = staged_run(tmp_path, RUN)
    forecast_archive.publish_forecasts(archive, stage, run)
    assert forecast_archive.verify_forecasts(archive, require_goal_pricing_receipts=True)
    day = "2026-11-03"
    batch = load_batch(archive / run["forecasts"][day]["path"] / "forecast.json")
    early, late = NOW + timedelta(minutes=1), NOW + timedelta(minutes=3)
    document = unavailable_attachment(
        batch,
        RUN,
        reason="timeout",
        code_sha="a" * 40,
        database_sha256=run["database_sha256"],
        formal_seconds=None,
        generated_utc=NOW + timedelta(minutes=2),
    )
    prepare_remote(archive, early.isoformat())
    index = archive / forecast_archive.MANIFEST
    run = forecast_archive.attach_goal_pricing(archive, document, RUN, day)
    path = run["forecasts"][day]["goal_pricing_path"]
    attachment = archive / path
    frozen = attachment.read_bytes()
    other_reason = dict(document, reason_code="failed")
    assert forecast_archive.attach_goal_pricing(archive, other_reason, RUN, day) == run
    assert attachment.read_bytes() == frozen
    with pytest.raises(ValueError, match="缺少有效发布回执"):
        forecast_archive.verify_forecasts(archive, require_goal_pricing_receipts=True)
    commit_report(archive, late.isoformat())
    assert path not in forecast_publication.confirm_publication(
        archive, published_ref=REF, clock=lambda: late
    )
    with pytest.raises(ValueError, match="预测运行缺少进球定价后台附件"):
        forecast_publication.confirm_publication(
            archive, published_ref=REF, clock=lambda: late, goal_pricing_run=RUN
        )
    second_day = "2026-11-04"
    second_batch = load_batch(archive / run["forecasts"][second_day]["path"] / "forecast.json")
    second_doc = dict(document, batch_id=second_batch["batch_id"])
    run = forecast_archive.attach_goal_pricing(archive, second_doc, RUN, second_day)
    another_path = run["forecasts"][second_day]["goal_pricing_path"]
    with pytest.raises(ValueError, match="缺少有效发布回执"):
        forecast_publication.confirm_publication(
            archive, published_ref=REF, clock=lambda: late, goal_pricing_run=RUN
        )
    commit_report(archive, late.isoformat())
    with pytest.raises(ValueError, match="缺少有效发布回执"):
        forecast_publication.confirm_publication(
            archive, published_ref=REF, clock=lambda: early, goal_pricing_run=RUN
        )
    assert {path, another_path} == set(
        forecast_publication.confirm_publication(
            archive, published_ref=REF, clock=lambda: late, goal_pricing_run=RUN
        )
    )
    manifest = forecast_archive.verify_forecasts(archive, require_goal_pricing_receipts=True)
    assert path not in forecast_publication.publication_times(archive, manifest)
    attachment.write_bytes(b"{}\n")
    with pytest.raises(ValueError, match="SHA256 不符"):
        forecast_archive.verify_forecasts(archive)
    attachment.write_bytes(frozen)
    bad_path = f"forecasts/2026-11-04/{RUN}/wrong-goal-pricing.json"
    attachment.rename(archive / bad_path)
    manifest["runs"][RUN]["forecasts"][day]["goal_pricing_path"] = bad_path
    manifest["files"][bad_path] = manifest["files"].pop(path)
    forecast_archive._write(index, manifest)
    with pytest.raises(ValueError, match="进球定价后台附件路径"):
        forecast_archive.verify_forecasts(archive)
