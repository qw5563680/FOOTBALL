"""Small faults around the saved season directory that a healthy answer never shows."""

import json
import subprocess
from datetime import UTC, datetime

import pandas as pd
import pytest

from test_t211_pregame_routes import NOW as MATCHDAY
from test_t211_pregame_routes import projection
from test_t211_pregame_wake import FLOW, load_watch
from test_t218_weekly_directory import (
    NOW,
    URL,
    WEEK,
    answer,
    feed,
    latest,
    league,
    save,
    season,
)
from test_t218_weekly_directory import two_leagues as two_leagues
from zucai import pregame_schedule, season_refresh, stats_scope
from zucai.predict.goal_pricing.absence_history import _ReadTimePages


@pytest.mark.parametrize("fault", ["raw", "status", "url", "version", "manifest"])
def test_evidence_failing_a_single_check_is_not_used(tmp_path, two_leagues, fault):
    index = save(tmp_path, latest(season(2027)))
    raw, meta = (index.parent / "old" / f"apif-{kind}.json" for kind in ("raw", "meta"))
    files = None
    if fault == "raw":
        # Still a complete answer, but not the one that the pointer and metadata name.
        raw.write_bytes(raw.read_bytes().replace(b'"injuries": true', b'"injuries": false'))
    elif fault == "version":
        index.write_text(json.dumps(json.loads(index.read_bytes()) | {"version": 2}))
    elif fault == "manifest":
        files = feed(tmp_path)["files"] | {stats_scope.LATEST: "0" * 64}
    else:
        wrong = {"status": {"status_code": 500}, "url": {"url": URL + "?id=40"}}[fault]
        meta.write_text(json.dumps(json.loads(meta.read_bytes()) | wrong))
    current = stats_scope.read_directory(tmp_path, files=files)
    assert current.table == two_leagues and not current.run


def test_only_learning_competitions_borrow_the_previous_switches(
    tmp_path, two_leagues, monkeypatch
):
    route = stats_scope._ROUTES["41"] | {"history_only": True}
    monkeypatch.setitem(stats_scope._ROUTES, "41", route)
    years = season(2026), season(2027, injuries=False) | {"current": True}
    save(tmp_path, answer(league(40, *years), league(41, *years)))
    table = stats_scope.read_directory(tmp_path).table["leagues"]
    assert table["40"]["2027"]["injuries"] is False
    assert table["41"]["2027"]["injuries"] is True


def test_new_season_without_absences_is_reported_unless_always_asked(tmp_path, monkeypatch):
    save(tmp_path, answer(league(71, season(2026), season(2027, injuries=False))))
    today = datetime(2027, 1, 1, 5, tzinfo=UTC)
    wanted = "巴甲 2027 伤停开关关了"
    assert wanted in season_refresh.directory_alerts(tmp_path, feed(tmp_path), today)[0]
    always = stats_scope.ALWAYS_ASK_INJURIES | {71}
    monkeypatch.setattr(stats_scope, "ALWAYS_ASK_INJURIES", always)
    assert wanted not in season_refresh.directory_alerts(tmp_path, feed(tmp_path), today)[0]


def test_pregame_routes_judge_every_match_with_the_saved_directory(tmp_path, monkeypatch):
    archive = projection(tmp_path)
    save(tmp_path, answer(league(41, season(2027, start="2026-10-01"))))
    archive["files"] |= feed(tmp_path)["files"]
    seen = []
    monkeypatch.setattr(
        pregame_schedule,
        "_candidate",
        lambda *args: seen.append(stats_scope.catalogue_season_started(41, 2027, MATCHDAY)),
    )
    assert not pregame_schedule.schedule(tmp_path, archive, MATCHDAY)
    assert seen and all(seen)


def test_truncated_replay_keeps_the_directory():
    directory = object()
    pages = _ReadTimePages((), previous={}, seasons={}, with_players=False, directory=directory)
    assert pages.truncated(pd.Timestamp(NOW)).directory is directory


def test_lineup_watcher_follows_the_pointer_to_a_new_commit(tmp_path, monkeypatch):
    def git(folder, *args):
        options = ("user.name=offline", "user.email=offline@example.invalid")
        options += ("commit.gpgsign=false", "core.hooksPath=/dev/null")
        config = [part for option in options for part in ("-c", option)]
        subprocess.check_output(["git", "-C", str(folder), *config, *args])

    def publish(run, stamp, *, injuries):
        save(origin, answer(league(41, season(2026, injuries=injuries))), run=run, stamp=stamp)
        (origin / "feed_manifest.json").write_text(json.dumps(feed(origin)))
        git(origin, "add", ".")
        git(origin, "commit", "-m", run)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_TOKEN", "offline")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-b", "data/football-feeds")
    git(origin, "config", "uploadpack.allowFilter", "true")
    publish("old", NOW - WEEK, injuries=True)
    partial = ("--depth=1", "--no-checkout", "--filter=blob:none")
    git(tmp_path, "clone", *partial, origin.as_uri(), "cloud-data")
    data = tmp_path / "cloud-data"
    wanted = "/feed_manifest.json", "/" + stats_scope.LATEST
    git(data, "sparse-checkout", "set", "--no-cone", *wanted)
    git(data, "checkout", "--detach")
    start = FLOW.split('if __name__ == "__main__":', 1)[1]
    assert start.index("directory(ARCHIVE)") < start.index("watch(sys.argv[1])")
    watcher = load_watch()
    watcher["directory"](watcher["ARCHIVE"])
    assert stats_scope.read_directory(data).run == "old"
    publish("new", NOW, injuries=False)
    watcher["refresh"]()
    current = stats_scope.read_directory(data)
    assert current.run == "new" and not current.table["leagues"]["41"]["2026"]["injuries"]
    folder = data / "state/catalogue"
    assert {p.relative_to(folder).as_posix() for p in folder.rglob("*.json")} == {
        "latest.json",
        "new/apif-raw.json",
        "new/apif-meta.json",
    }
