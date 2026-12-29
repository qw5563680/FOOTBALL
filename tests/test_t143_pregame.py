"""Offline T143-1: a fresh client for every scheduled or manual run."""

import hashlib
import json
from datetime import timedelta

import pytest
import responses

from test_stats_rows import LocalRelease
from test_t139_missing_player_id import (
    FIXTURE_ID,
    ORIGINAL,
    _fixture,
    _lineups,
)
from test_t139_missing_player_id import lineup_database as lineup_database
from zucai import pregame_lineups as probe
from zucai.sources import api_football
from zucai.sources.apif_stats import instant
from zucai.stats_client import StatsClient

KICK = instant(_fixture()["fixture"]["date"])
RAW = (ORIGINAL / f"lineups-{FIXTURE_ID}.json").read_bytes()
GAME = dict(
    fixture_id=FIXTURE_ID,
    league="挪超",
    league_id=103,
    season=2026,
    kickoff_utc=KICK.isoformat(),
    match_id="apif:" + FIXTURE_ID,
    fixture=_fixture(),
)


class Library(LocalRelease):
    def lineup_days(self):
        return sorted(p.name for p in self.root.glob("pregame-lineups-*"))

    def lineup_assets(self, tag):
        return {
            p.name: {"digest": "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()}
            for p in (self.root / tag).glob("*")
        }


@pytest.fixture
def observe(tmp_path, monkeypatch):
    release = Library(tmp_path / "releases")
    (tmp_path / "quota.json").write_text(
        json.dumps(json.loads((ORIGINAL.parents[1] / "t32/runtime.json").read_bytes())["quota"])
    )
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-placeholder")

    def run(minutes, raw=RAW, games=None, status=200):
        stamp = KICK - timedelta(minutes=minutes)

        class Clock:
            @staticmethod
            def now(tz):
                return stamp

        monkeypatch.setattr(api_football, "datetime", Clock)
        with responses.RequestsMock(assert_all_requests_are_fired=False) as http:
            for game in games or [GAME]:
                http.add(
                    "GET",
                    api_football.API + "/fixtures/lineups?fixture=" + game["fixture_id"],
                    body=raw,
                    status=status,
                )
            client = StatsClient(
                store=probe.LineupStore(tmp_path / "raw"),
                quota_path=tmp_path / "quota.json",
                now=lambda: stamp,
                sleep=lambda _: None,
            )
            result = probe.collect(games or [GAME], release, client)
            assert len(http.calls) == len(result["attempts"])
            return result

    run.release = release
    return run


def test_window_persisted_spacing_and_both_elevens(observe):
    assert not observe(90.01)["attempts"]
    partial = _lineups()
    partial["response"][1]["startXI"].pop()
    first = observe(90, json.dumps(partial).encode())["attempts"][0]
    assert first["reason"] == "incomplete"
    assert (first["home"], first["away"], first["minutes"]) == (11, 10, 90)
    assert not observe(75.01)["attempts"]
    full = observe(75)["attempts"][0]
    assert (full["home"], full["away"], full["minutes"]) == (11, 11, 75)
    assert not observe(60)["attempts"]


def test_six_empty_even_across_runs_and_stop_at_five_minutes(observe):
    raw = json.dumps(dict(_lineups(), response=[], results=0)).encode()
    for n in range(6):
        result = observe(90 - 15 * n, raw)
        assert result["daily_requests"] == n + 1
        assert result["attempts"][0]["reason"] == "empty"
        assert result["attempts"][0]["home"] == result["attempts"][0]["away"] == 0
    assert not observe(5)["attempts"]


def test_window_end_and_quota(observe, monkeypatch):
    assert not observe(4.999)["attempts"]
    monkeypatch.setattr(probe, "DAILY_LIMIT", 1)
    games = [GAME, dict(GAME, fixture_id="1494797")]
    report = observe(5, games=games)
    assert len(report["attempts"]) == 1 and report["stopped_at"] == "1494797"
    assert observe(5, games=games)["stopped_at"] == "1494797"


def test_real_original_late_import_same_bytes_and_strict_cutoff(lineup_database, observe):
    import sqlite3
    from zipfile import ZipFile

    from zucai.predict.goal_pricing.t164_players import PlayerHistory
    from zucai.pregame_import import complete_lineups, import_pending
    from zucai.stats_audit import AUDIT_FILE, read_audit

    report = observe(40)
    release = observe.release
    (archive,) = release.root.rglob("answer-*.zip")
    with ZipFile(archive) as z:
        assert z.read("lineups.json") == RAW
        assert json.loads(z.read("manifest.json")) == report["attempts"][0]
    state = {}
    late = KICK + timedelta(days=3)
    expected = KICK - timedelta(minutes=40)
    assert import_pending(lineup_database, release, state, late) == dict(
        processed=1, inserted=39, errors=0
    )
    assert import_pending(lineup_database, release, state, late)["processed"] == 0
    assert len(release.downloads) == 1
    assert import_pending(lineup_database, release, {}, late)["inserted"] == 0
    audit = read_audit(lineup_database.parent / AUDIT_FILE)
    assert sum(row["outcome"] == "ingested" for row in audit) == 1
    with sqlite3.connect(lineup_database) as db:
        rows = db.execute(
            "SELECT side,captured_utc,captured_before_kickoff,raw_sha256 "
            "FROM match_lineups WHERE role='start'"
        ).fetchall()
        assert len(rows) == 22
        assert all(
            instant(t) == expected and flag and sha == hashlib.sha256(RAW).hexdigest()
            for _, t, flag, sha in rows
        )
        assert complete_lineups(db, lineup_database) == {FIXTURE_ID: expected.isoformat()}
    history = PlayerHistory.read(lineup_database, with_absences=False, full_metrics=True)
    for side in ("home", "away"):

        def read(at, side=side):
            return history._lineup((GAME["match_id"],), side, at, pregame=True)

        assert read(expected - timedelta(seconds=1)) is None
        assert read(expected) is None
        assert len(read(expected + timedelta(seconds=1)).players) == 11


def test_late_response_is_not_pregame(observe, lineup_database, monkeypatch):
    import sqlite3

    from zucai.predict.goal_pricing.t164_players import PlayerHistory
    from zucai.pregame_import import complete_lineups, import_pending

    save = probe.LineupStore.save_response

    def slow(*args, **kwargs):
        kwargs["captured_at"] = KICK + timedelta(seconds=1)
        return save(*args, **kwargs)

    monkeypatch.setattr(probe.LineupStore, "save_response", slow)
    observe(5)
    result = import_pending(lineup_database, observe.release, {}, KICK + timedelta(hours=1))
    assert result["inserted"] == 39
    with sqlite3.connect(lineup_database) as db:
        assert db.execute("SELECT sum(captured_before_kickoff) FROM match_lineups").fetchone() == (
            0,
        )
        assert not complete_lineups(db, lineup_database)
    history = PlayerHistory.read(lineup_database, with_absences=False)
    assert not history._lineup((GAME["match_id"],), "home", KICK + timedelta(hours=2), pregame=True)


def test_tampering_not_marked_done_and_recovers(lineup_database, observe):
    from zucai.pregame_import import import_pending

    observe(5)
    (archive,) = observe.release.root.rglob("answer-*.zip")
    raw = archive.read_bytes()
    state = {}
    archive.write_bytes(raw + b"x")
    now = KICK + timedelta(days=4)
    assert import_pending(lineup_database, observe.release, state, now)["errors"] == 1
    archive.write_bytes(raw)
    assert import_pending(lineup_database, observe.release, state, now)["inserted"] == 39


def test_error_isolated_and_no_forbidden_payload(observe, tmp_path):
    from zipfile import ZipFile

    bad = dict(GAME, fixture_id="1494795")
    result = observe(30, games=[bad, GAME])
    failed, success = result["attempts"]
    assert failed["reason"] and success["away"] == 11
    other = observe(10, json.dumps(dict(_lineups(), odds="forbidden")).encode(), games=[bad])
    assert not other["attempts"][0]["raw_sha256"]
    for path in (tmp_path / "raw").rglob("*json"):
        assert b"forbidden" not in path.read_bytes()
    for path in observe.release.root.rglob("*.zip"):
        with ZipFile(path) as z:
            assert all(b"forbidden" not in z.read(n) for n in z.namelist())


def _projection(tmp_path):
    """Only the allowed schedule columns, including a proven counterpart and a paused sale."""
    from zucai.result_source_links import RESULT_LINK_COLUMNS, RESULT_LINK_FILE
    from zucai.stats_archive import INDEX_FILE
    from zucai.stats_schema import STATS_COLUMNS

    columns = (
        "match_id source league home_team_id away_team_id kickoff_utc status counterpart_id".split()
    )
    feed = {
        "columns": {"matches": columns},
        "technical_data": {"columns": STATS_COLUMNS},
        "files": {},
    }

    def save(key, raw):
        path = tmp_path / key
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(raw.encode())
        feed["files"][key] = hashlib.sha256(path.read_bytes()).hexdigest()

    game_ids = ["jc:1", "jc:2", "jc:3", "jc:4", "apif:1494796", "jc:6", "jc:7"]
    matches = [
        [
            key,
            key.split(":")[0],
            "挪超",
            1,
            2,
            KICK.isoformat(),
            "finished" if key == "jc:6" else "scheduled",
            None,
        ]
        for key in game_ids
    ]
    save("state/matches.jsonl", "".join(json.dumps(row) + "\n" for row in matches))
    base = KICK - timedelta(hours=2)
    link = [
        "apif:1494796",
        "jc:1",
        base.isoformat(),
        "挪超",
        1,
        2,
        KICK.isoformat(),
        KICK.isoformat(),
    ]
    feed["result_source_links"] = dict(version=1, count=1, columns=list(RESULT_LINK_COLUMNS))
    save(RESULT_LINK_FILE, json.dumps(link))
    rows = []
    for n, key in enumerate(["apif:1494796", "jc:2", "jc:3", "jc:6", "jc:7"]):
        fixture = _fixture()
        fixture["fixture"]["id"] += n
        item = dict(
            provider_fixture_id=str(fixture["fixture"]["id"]),
            provider_league_id=103,
            match_id=key,
            league="挪超",
            season=2026,
            kickoff_utc=KICK.isoformat(),
            captured_utc=base.isoformat(),
            home_provider_id=fixture["teams"]["home"]["id"],
            away_provider_id=fixture["teams"]["away"]["id"],
            evidence=json.dumps(dict(fixture=fixture)),
        )
        rows.append([item.get(k) for k in STATS_COLUMNS["apif_fixture_index"]])
    save(INDEX_FILE, "".join(json.dumps(row) + "\n" for row in rows))
    withdrawn = (KICK - timedelta(minutes=45)).isoformat()
    save(
        "state/audit/jc_catalog/2026-11.csv",
        "business_date,match_id,captured_utc,matchStatus,sellStatus,retained\n"
        + "".join(f"2026-11-08,jc:{i},{base.isoformat()},Selling,1,1\n" for i in [1, 2, 3, 4])
        + f"2026-11-08,jc:1,{(base + timedelta(seconds=2)).isoformat()},Selling,1,1\n"
        + f"2026-11-08,jc:3,{(base + timedelta(seconds=2)).isoformat()},Selling,2,0\n"
        + f"2026-11-08,jc:1,{withdrawn},Selling,1,1\n"
        + f"2026-11-08,jc:3,{withdrawn},Closed,0,0\n",
    )
    for issue, keys in (("26170", ["jc:3"]), ("26171", ["jc:2", "jc:6", "jc:7"])):
        save(
            f"state/sfc/{issue}.json",
            json.dumps(
                dict(
                    issue={"observed_utc": base.isoformat()},
                    matches=[dict(match_id=k) for k in keys],
                )
            ),
        )
    return feed


def test_previous_sales_day_pause_still_eligible_until_withdrawn(tmp_path):
    from zucai.pregame_schedule import schedule

    feed = _projection(tmp_path)
    # 01:15 in Beijing, kickoff at 02:15. The sales day was November 8.
    now = instant("2026-11-08T17:15:00Z")
    assert KICK - now == timedelta(minutes=60)
    selected = schedule(tmp_path, feed, now)
    assert {item["match_id"] for item in selected} == {"apif:1494796", "jc:2", "jc:3", "jc:7"}
    withdrawn = schedule(tmp_path, feed, now + timedelta(minutes=15))
    assert "jc:3" not in {item["match_id"] for item in withdrawn}


def test_pregame_uses_each_games_latest_visible_status_and_requires_a_retained_sale():
    from zucai.pregame_schedule import sale_ids

    now = instant("2026-12-18T16:44:53Z")

    def row(key, minutes, status="Selling", sell="1", retained="1"):
        return dict(
            match_id=key,
            business_date="2026-12-18",
            captured_utc=(now + timedelta(minutes=minutes)).isoformat(),
            matchStatus=status,
            sellStatus=sell,
            retained=retained,
        )

    rows = [
        row("jc:1", -80),
        row("jc:1", -30, sell="2", retained="0"),
        row("jc:1", 1, "Closed", "0", "0"),
        row("jc:2", -20, sell="2", retained="0"),
        row("jc:2", 1),
        row("jc:3", -80, retained="0"),
        row("jc:3", -20, sell="2", retained="0"),
        row("jc:4", -80),
        row("jc:4", -10, "NotSelling", "0", "0"),
        row("jc:5", 0),
    ]
    for snapshots in (rows, reversed(rows)):
        assert sale_ids(snapshots, now) == {"jc:1", "jc:5"}


def test_schedule_projection_and_daily_counts(tmp_path):
    from zucai.pregame_schedule import _catalog, daily_line, schedule

    feed = _projection(tmp_path)
    now = KICK - timedelta(minutes=30)
    selected = schedule(tmp_path, feed, now)
    assert {row["match_id"] for row in selected} == {"apif:1494796", "jc:2", "jc:7"}
    assert len(selected) == 3
    state = dict(
        observed_utc=now.isoformat(),
        asked={"1494797": now.isoformat()},
        complete={"1494796": now.isoformat()},
    )
    line = daily_line(
        tmp_path, feed, list(_catalog(tmp_path, feed)), {"pregame_lineups": state}, KICK
    )
    assert "共 4 场，开球前采到官方首发 1 场，没采到 3 场" in line
    assert "接口没给 1 场，流程没跑到 1 场，没对上接口比赛 1 场" in line
    (tmp_path / "state/matches.jsonl").write_bytes(b"changed")
    with pytest.raises(ValueError, match="校验"):
        schedule(tmp_path, feed, now)


def test_workflow_and_manual_share_single_command_no_writer(monkeypatch, tmp_path):
    from pathlib import Path

    from zucai.cli import main

    path = Path(".github/workflows/football-pregame-lineups.yml")
    workflow = path.read_text()
    command = "zucai stats pregame-lineups --archive cloud-data"
    assert "  schedule:" in workflow and "  workflow_dispatch:" in workflow
    assert [line.strip() for line in workflow.splitlines() if "pregame-lineups --" in line] == [
        "run: " + command
    ]
    assert "github.event_name" not in workflow and "group: football-pregame-lineups" in workflow
    assert "write-football-feed-data" not in workflow
    assert all(
        item not in workflow for item in ("git push", "publish-football", "--db", "restore", "odds")
    )
    assert workflow.count("persist-credentials: false") == 2
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert main(command.split()[1:]) == 2


def test_six_and_cap_and_delay_do_not_reset_at_midnight(observe):
    games = [dict(GAME, kickoff_utc=(KICK - timedelta(hours=1, minutes=30)).isoformat())]
    raw = json.dumps(dict(_lineups(), results=0, response=[])).encode()
    assert observe(140, raw, games=games)["daily_requests"] == 1
    assert not observe(130, raw, games=games)["attempts"]
    assert observe(125, raw, games=games)["daily_requests"] == 1


@pytest.mark.parametrize("phase", ["recent", "tail"])
def test_technical_batch_publishes_without_extra_api_requests(
    lineup_database, observe, tmp_path, phase
):
    import sqlite3

    from zucai.cloud_feeds import export_feeds, restore_feeds
    from zucai.stats_batch import collect_batch
    from zucai.stats_rows import restore_rows
    from zucai.stats_schedule import plan
    from zucai.stats_tail import TailBudget

    db = tmp_path / "data/feeds.db"
    db.parent.mkdir()
    lineup_database.rename(db)
    archive = tmp_path / "archive"
    now = KICK + timedelta(hours=4)
    export_feeds(db, archive, now.date(), "initial")
    observe(30)
    release = observe.release
    with responses.RequestsMock() as network:
        report = collect_batch(
            db,
            archive,
            plan("2", "2024", "lineups", now),
            release=release,
            now=now,
            run_id="daily-1",
            daily=True,
            phase=phase,
            import_lineups=True,
            tail_budget=TailBudget(now, lambda: False) if phase == "tail" else None,
            client_factory=lambda **kw: StatsClient(**kw, now=lambda: now),
        )
        assert not network.calls
    assert not report.get("archive_failed"), report.get("errors")
    assert report["pregame_import"] == dict(inserted=39, processed=1, errors=0)
    assert report["requests"] == 0
    snapshot = json.loads((archive / "state/stats_coverage.json").read_bytes())["pregame_lineups"]
    assert instant(snapshot["complete"][FIXTURE_ID]) == KICK - timedelta(minutes=30)
    fresh = tmp_path / "restored/feeds.db"
    restore_feeds(archive, fresh)
    restore_rows(fresh, archive, release=release)
    with sqlite3.connect(fresh) as conn:
        assert conn.execute(
            "SELECT count(*) FROM match_lineups WHERE captured_before_kickoff=1 AND role='start'"
        ).fetchone() == (22,)


def test_lineups_saved_by_the_next_batch_clear_the_failure_notice(
    lineup_database, observe, tmp_path, monkeypatch
):
    from zucai.cloud_feeds import archive_info, export_feeds
    from zucai.stats_batch import collect_batch
    from zucai.stats_schedule import plan

    db = tmp_path / "data/feeds.db"
    db.parent.mkdir()
    lineup_database.rename(db)
    archive = tmp_path / "archive"
    now = KICK + timedelta(hours=4)
    export_feeds(db, archive, now.date(), "initial")
    observe(30)

    def batch(run_id, minutes):
        at = now + timedelta(minutes=minutes)
        with responses.RequestsMock() as network:
            report = collect_batch(
                db,
                archive,
                plan("2", "2024", "lineups", at),
                release=observe.release,
                now=at,
                run_id=run_id,
                daily=True,
                import_lineups=True,
                client_factory=lambda **kw: StatsClient(**kw, now=lambda: at),
            )
            assert not network.calls
        return report, archive_info(archive)["collection"]["stats"]["daily_archives"]["apif"]

    def refuse(tag, path):
        raise RuntimeError("offline upload refused")

    with monkeypatch.context() as patch:
        patch.setattr(observe.release, "upload", refuse)
        lost, note = batch("daily-1", 0)
    assert lost["archive_failed"] and not note["recovered"]
    # The second batch asks the provider nothing: its only rows are the stored lineups.
    saved, note = batch("daily-2", 30)
    assert not saved.get("archive_failed"), saved.get("errors")
    assert saved["requests"] == 0 and saved["pregame_import"]["inserted"] == 39
    assert saved["inserted"] == note["inserted"] == 39
    assert note["recovered"] and [f["run_id"] for f in note["failures"]] == ["daily-1"]


def test_real_cap_and_conservative_accounting_for_interrupted_uploads(observe):
    tag = probe.day_tag(KICK)
    directory = observe.release.root / tag
    directory.mkdir(parents=True)
    start = (KICK - timedelta(minutes=50)).strftime(probe.CLOCK)
    for n in range(1, 300):
        (directory / f"ask-{n}-{start}.json").write_text("{}")
    games = [GAME, dict(GAME, fixture_id="1494797")]
    report = observe(30, games=games)
    assert report["daily_requests"] == 300 and len(report["attempts"]) == 1
    assert json.loads((directory / "limit.json").read_bytes()) == dict(
        daily_requests=300, stopped_at="1494797"
    )
    assert not observe(10, games=games)["attempts"]


def test_release_listing_is_scoped_and_does_not_create_a_day():
    from zucai.stats_release import ReleaseStore, validate_tag

    client = ReleaseStore("test/football", token="offline-token")
    api = "https://api.github.com/repos/test/football"
    with responses.RequestsMock() as http:
        tag = probe.day_tag(KICK)
        http.get(
            api + "/git/matching-refs/tags/pregame-lineups-",
            json=[
                {"ref": "refs/tags/" + v} for v in ("stats-raw-202611", tag, "pregame-lineups-test")
            ],
        )
        http.get(api + "/releases/tags/" + tag, json={"id": 123})
        http.get(api + "/releases/123/assets", json=[{"name": "limit.json"}])
        assert client.lineup_days() == [tag]
        assert list(client.lineup_assets(tag)) == ["limit.json"]
        with pytest.raises(ValueError):
            client.lineup_assets("stats-raw-202611")
        with pytest.raises(ValueError):
            validate_tag(tag)
        assert all(call.request.method == "GET" for call in http.calls)


def test_partial_snapshots_cannot_be_combined(observe, lineup_database):
    import sqlite3

    from zucai.pregame_import import complete_lineups, import_pending

    for n in range(2):
        payload = _lineups()
        payload["response"][n]["startXI"].pop()
        observe(60 - 20 * n, json.dumps(payload).encode())
    state = {}
    assert import_pending(lineup_database, observe.release, state, KICK)["processed"] == 2
    with sqlite3.connect(lineup_database) as db:
        assert db.execute("SELECT count(*) FROM match_lineups WHERE role='start'").fetchone() == (
            22,
        )
        assert not complete_lineups(db, lineup_database)
    observe(10)
    assert import_pending(lineup_database, observe.release, state, KICK)["processed"] == 1
    with sqlite3.connect(lineup_database) as db:
        assert set(complete_lineups(db, lineup_database)) == {FIXTURE_ID}
