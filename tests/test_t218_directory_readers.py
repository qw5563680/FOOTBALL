"""The optional directory travels with the checked snapshot, never with the process."""

import ast
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from test_t211_pregame_wake import FLOW, load_watch
from test_t218_weekly_directory import NOW, answer, feed, league, save, season
from zucai import (
    cloud_fixture_batch_probe,
    cloud_predict,
    cloud_stats,
    pregame_schedule,
    stats_scope,
)
from zucai.stats_archive import ROWS_MANIFEST


def next_year():
    return answer(league(41, season(2027, start="2026-10-01")))


def test_only_named_readers_activate_a_saved_projection():
    root = Path("src/zucai")
    callers = {}
    for source in [*root.rglob("*.py"), *Path("scripts").glob("*.py")]:
        s = source.read_text(encoding="utf-8")
        if not any(key in s for key in ("read_directory", "use_directory", "copy_directory")):
            continue
        for node in ast.walk(ast.parse(s)):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", getattr(node.func, "attr", None))
                if name in ("read_directory", "use_directory", "copy_directory"):
                    callers.setdefault(name, set()).add(source.relative_to(root).as_posix())
    planning = {
        "cloud_stats.py",
        "cloud_fixture_batch_probe.py",
        "pregame_schedule.py",
        "features/injuries.py",
        "season_refresh.py",
    }
    assert callers == {
        "read_directory": planning | {"predict/goal_pricing/absence_history.py"},
        "use_directory": planning,
        "copy_directory": {"cloud_predict.py"},
    }
    assert "archived_calendar(" in (root / "predict/seasons.py").read_text()
    assert "crop_catalogue(" in Path("scripts/generate-apif-season-coverage.py").read_text()


def test_pregame_and_manual_probe_read_the_snapshot_then_reset(tmp_path, monkeypatch):
    index = save(tmp_path, next_year())
    before = stats_scope._table()
    routes = pregame_schedule.FixtureRoutes(tmp_path, feed(tmp_path), {}, NOW)
    assert 2027 in routes.selection["league_seasons"]["41"]
    assert stats_scope._table() is before

    def probe(*args, **kw):
        assert stats_scope.catalogue_season_started(41, 2027, NOW)
        raise RuntimeError("end of offline probe")

    monkeypatch.setattr(cloud_fixture_batch_probe, "require_probe_actions", lambda: None)
    monkeypatch.setattr(cloud_fixture_batch_probe, "_collect", probe)
    with pytest.raises(RuntimeError, match="end of offline probe"):
        cloud_fixture_batch_probe.collect_fixture_batch_probe(tmp_path / "db", "1-1")
    assert stats_scope._table() is before
    index.write_text("{")
    fallback = pregame_schedule.FixtureRoutes(tmp_path, feed(tmp_path), {}, NOW)
    assert fallback.directory.table is before
    assert 2027 not in fallback.selection.get("league_seasons", {}).get("41", [])


@pytest.mark.parametrize("command", ["daily", "backfill"])
def test_stats_plan_scope_is_restored_even_on_failure(tmp_path, monkeypatch, command):
    save(tmp_path, next_year())
    before = stats_scope._table()
    monkeypatch.setattr(cloud_stats, "require_actions", lambda command: None)

    def check(*args):
        assert stats_scope.catalogue_season_started(41, 2027, NOW)
        raise RuntimeError("offline plan")

    monkeypatch.setattr(cloud_stats, "plan", check)
    with pytest.raises(RuntimeError, match="offline plan"):
        cloud_stats.main(
            [command, "--archive", str(tmp_path), "--db", str(tmp_path / "db"), "--run-id", "123-1"]
        )
    assert stats_scope._table() is before


@pytest.mark.parametrize("bad", [None, "no index", "wrong raw", "wrong meta"])
def test_frozen_technical_snapshot_keeps_its_own_directory(tmp_path, monkeypatch, bad):
    archive = tmp_path / "feed"
    index = save(archive, next_year())
    raw = index.parent / "old/apif-raw.json"
    saved = feed(archive)
    rows = b"technical manifest"
    sha = hashlib.sha256(rows).hexdigest()
    saved["files"][ROWS_MANIFEST] = sha
    commit = "5" * 40
    manifest = json.dumps(saved).encode()
    run = dict(
        feed_snapshot=dict(commit=commit), feed_manifest_sha256=hashlib.sha256(manifest).hexdigest()
    )
    if bad == "no index":
        index.unlink()
    elif bad == "wrong raw":
        raw.write_bytes(b"changed")
    elif bad == "wrong meta":
        raw.with_name("apif-meta.json").write_bytes(b"{}")

    def frozen(root, op, spec, *args):
        if op == "merge-base":
            return b""
        assert op == "show" and spec.startswith(commit + ":")
        name = spec.split(":", 1)[1]
        if name == "feed_manifest.json":
            return manifest
        if name == ROWS_MANIFEST:
            return rows
        return (root / name).read_bytes()

    monkeypatch.setattr("zucai.publication_history.git_read", frozen)
    target = tmp_path / "job_technical"
    restored, digest = cloud_predict._goal_pricing_technical_source(
        archive, run, target, restore=True
    )
    assert digest == sha and restored.read_bytes() == rows
    current = stats_scope.read_directory(target)
    if bad:
        assert not current.run and current.table == stats_scope._table()
    else:
        assert current.run == "old" and "2027" in current.table["leagues"]["41"]
        assert {p.name for p in (target / "state/catalogue").rglob("*.json")} == {
            "apif-raw.json",
            "apif-meta.json",
            "latest.json",
        }


def test_lineup_watcher_reads_only_two_named_files_on_start_and_refresh(tmp_path, monkeypatch):
    assert "/state/catalogue/latest.json" in FLOW and "/state/catalogue/*" not in FLOW
    watcher = load_watch()
    root = tmp_path / "cloud-data"
    index = save(root, next_year())
    (root / "feed_manifest.json").write_text(json.dumps(feed(root)))
    originals = {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in (index.parent / "old").glob("apif-*.json")
    }
    for name in originals:
        (root / name).unlink()
    calls = []

    def check_output(args, **kw):
        if "show" in args:
            key = args[-1].removeprefix("HEAD:")
            calls.append(key)
            return originals[key]
        assert "ls-remote" in args or "rev-parse" in args
        return "a" * 40

    monkeypatch.setattr(subprocess, "check_output", check_output)
    monkeypatch.setenv("GITHUB_TOKEN", "offline")
    watcher["ARCHIVE"] = root
    watcher["directory"](root)
    assert set(calls) == originals.keys() and stats_scope.read_directory(root).run == "old"
    calls.clear()
    watcher["refresh"]()
    assert set(calls) == originals.keys()

    def missing(*args, **kw):
        raise subprocess.CalledProcessError(1, "git")

    monkeypatch.setattr(subprocess, "check_output", missing)
    for name in originals:
        (root / name).unlink()
    watcher["directory"](root)
    assert not stats_scope.read_directory(root).run


def test_tail_replans_with_adopted_directory_before_retries(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    db = tmp_path / "zucai.db"
    db.touch()
    before = stats_scope._table()
    save(tmp_path, answer(league(41, season(2026))))
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setattr(cloud_stats, "require_actions", lambda command: None)
    monkeypatch.setattr(cloud_stats, "actions_client", lambda: None)
    monkeypatch.setattr(cloud_stats, "queue_waiting", lambda *args: False)
    monkeypatch.setattr(cloud_stats, "ReleaseStore", Mock)
    monkeypatch.setattr(cloud_stats, "confirmed_fixture_charge", lambda: 1)
    monkeypatch.setattr(
        cloud_stats,
        "datetime",
        SimpleNamespace(now=lambda tz: NOW, fromtimestamp=type(NOW).fromtimestamp),
    )
    seen = []
    original = cloud_stats.plan

    def plan(*args):
        result = original(*args)
        seen.append(2027 in result.get("league_seasons", {}).get("41", []))
        return result

    def adopt(*args, **kw):
        save(tmp_path, next_year(), run="new", stamp=NOW)

    def finish(*args, **kw):
        assert seen == [False, True]
        assert stats_scope.catalogue_season_started(41, 2027, NOW)
        raise RuntimeError("offline retry")

    monkeypatch.setattr(cloud_stats, "plan", plan)
    monkeypatch.setattr("zucai.season_refresh.refresh_before_stats", adopt)
    monkeypatch.setattr("zucai.identity_retry.retry_before_stats", finish)
    with pytest.raises(RuntimeError, match="offline retry"):
        cloud_stats.main(["tail", "--archive", str(tmp_path), "--db", str(db), "--run-id", "123-1"])
    assert stats_scope._table() is before
