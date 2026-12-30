"""Pinned cuts, offline ZIP transport, and the daily importers' schedule gates."""

import hashlib
import json
import sqlite3
import zipfile
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

import test_apif_ingest as apif
import test_fdorg_ingest as fdorg
from test_apif_ingest import db as db
from zucai import cloud_feeds
from zucai import reschedule_replay as replay
from zucai.db import get_engine, init_db, session_scope
from zucai.kickoff_moves import CLAIM_REFUSAL, FD_REFUSAL, TEAM_CHANGED
from zucai.match_rounds import RoundTargets, store_rounds
from zucai.models import ApifFixtureIndex, Match, MatchKickoffMove, Result, Team
from zucai.result_source_identity import record_result_identity
from zucai.result_source_links import load_result_links, record_result_link
from zucai.sources.apif_ingest import import_apif_games
from zucai.sources.apif_stats import instant
from zucai.sources.football_data import CONFIG_ROOT
from zucai.stats_release import descriptor

NOW = instant("2026-12-23T00:00:00Z")
OLD = {
    "apif:1494798": "11-07T15:00",
    "apif:1551903": "11-27T19:00",
    "apif:1556196": "12-19T11:00",
    "fdorg:567352": "11-07T15:30",
    "fdorg:567348": "11-08T15:30",
    "fdorg:558810": "12-06T15:45",
}
NOR = "apif:1494798"
JC = "jc:2042599"
FD = "fd:NOR:1"
P1 = "fd:P1:2"


def _match(key, league, teams, kickoff, **kw):
    return Match(
        match_id=key,
        source=key.split(":")[0],
        league=league,
        home_team_id=teams[0],
        away_team_id=teams[1],
        kickoff_utc=kickoff,
        **kw,
    )


class Local:
    def __init__(self, root):
        self.root = root
        self.downloads = []

    def download(self, tag, name, destination):
        self.downloads.append(name)
        return self.root / name


def _package(tmp_path, pages):
    assets = {}
    for page in pages:
        key = page["games"][0]["match_id"]
        raw = (
            CONFIG_ROOT / "fixtures/reschedule_replay" / (key.split(":")[1] + ".json")
        ).read_bytes()
        page.update(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        meta = json.dumps(
            dict(status_code=200, sha256=page["sha256"], fetched_at_utc=page["captured_utc"])
        )
        location = page["location"]
        if location.startswith("release:"):
            asset, member = location[8:].split("#")
            tag, name = asset.split("/")
            with zipfile.ZipFile(tmp_path / name, "a") as archive:
                archive.writestr(member, raw)
                archive.writestr(member + ".meta.json", meta)
            assets[asset] = descriptor(tag, tmp_path / name)
        else:
            path = tmp_path / "db" / location
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            Path(str(path) + ".meta.json").write_text(meta)
    for page in pages:
        if page["location"].startswith("release:"):
            asset = assets[page["location"][8:].split("#")[0]]
            page.update(zip_size=asset["size"], zip_sha256=asset["sha256"])
    manifest = tmp_path / "db/state/stats_rows_manifest.json"
    manifest.write_text(json.dumps(dict(raw_archives=list(assets.values()))))
    return Local(tmp_path)


@pytest.fixture
def captures(tmp_path, monkeypatch):
    pages = json.loads((CONFIG_ROOT / "reschedule_replay.json").read_bytes())
    assert {g["match_id"] for p in pages for g in p["games"]} == set(OLD) | {
        "apif:1640086",
        "apif:1647365",
        "apif:1640087",
        "apif:1647368",
        "apif:1640088",
        "apif:1640519",
        "apif:1649553",
    }
    local = _package(tmp_path, pages)
    path = tmp_path / "db/feeds.db"
    engine = get_engine(path)
    init_db(engine)
    aliases = {}
    with session_scope(engine) as s:
        for key, when in OLD.items():
            api = key.startswith("apif:")
            raw = (
                CONFIG_ROOT / "fixtures/reschedule_replay" / (key.split(":")[1] + ".json")
            ).read_bytes()
            game = (replay.ApiFootball() if api else replay.FootballDataOrg()).parse(raw)[0]
            assert key == f"{game.provider}:{game.provider_match_id}"
            old = instant(f"2026-{when}:00Z")
            pair = []
            for number in (game.home_provider_id, game.away_provider_id):
                name = f"队{number}"
                aliases.setdefault(game.league, {})[str(number)] = dict(
                    canonical=name, status="approved", name=name
                )
                team = Team(name=name, aliases=[f"{game.provider}:{game.league}:team:{number}"])
                s.add(team)
                s.flush()
                pair.append(team.id)
            own = _match(key, game.league, pair, old, result_checked_utc=old - timedelta(days=1))
            s.add(own)
            if key in {"fdorg:567348", "fdorg:558810"}:
                record_result_identity(s, own, old)
            if key in (NOR, "apif:1551903"):
                jc = _match(
                    JC if key == NOR else "jc:2043058",
                    game.league,
                    pair,
                    old,
                    status="cancelled",
                    counterpart_id=key,
                )
                s.add(jc)
                if key == NOR:
                    record_result_link(s, own, jc, old)
            if api:
                store_rounds(s, [(replace(game, season=None), key, key)], old, "0" * 64, None)
            if key in (NOR, "fdorg:567352"):
                s.add(_match(FD if api else P1, game.league, pair, game.kickoff_utc))
            if key == NOR:
                s.add(
                    ApifFixtureIndex(
                        provider_fixture_id="1494798",
                        match_id=key,
                        league=game.league,
                        provider_league_id=103,
                        season=2026,
                        kickoff_utc=old,
                        home_provider_id=320,
                        away_provider_id=326,
                        home_team_id=pair[0],
                        away_team_id=pair[1],
                        captured_utc=old,
                        raw_sha256="a" * 64,
                        raw_location="fixture",
                        parser_version="test",
                        evidence={},
                    )
                )
    mapping = tmp_path / "aliases.json"
    mapping.write_text(json.dumps(aliases))
    monkeypatch.setattr(replay.apif_command, "ALIASES", mapping)
    monkeypatch.setattr(replay.fdorg_command, "ALIASES", mapping)
    yield engine, path, local, pages
    engine.dispose()


def test_six_originals_scoped_repeat_and_roundtrip(captures, tmp_path):
    engine, path, local, pages = captures
    with sqlite3.connect(path) as db:
        old_rounds = set(db.execute("SELECT * FROM match_rounds"))

    def run():
        return replay.collect_replay(path, local, now=lambda: NOW, pages=pages)

    report = run()
    assert report["errors"] == {}
    assert set(report["changed"]) == set(OLD)
    assert report["requests"] == 0 and len(local.downloads) == 5
    fingerprint = hashlib.sha256(path.read_bytes()).digest()
    assert not run()["changed"] and len(local.downloads) == 5
    assert hashlib.sha256(path.read_bytes()).digest() == fingerprint
    with session_scope(engine) as s:
        assert len(list(s.scalars(select(Match)))) == 10
        assert s.get(Match, JC).counterpart_id is s.get(Match, "jc:2043058").counterpart_id is None
        assert s.get(Match, "fdorg:567352").counterpart_id == P1
        for page in pages[:6]:
            expected = page["games"][0]
            key = expected["match_id"]
            match, score = s.get(Match, key), s.get(Result, key)
            captured = instant(page["captured_utc"])
            assert instant(match.result_checked_utc) == captured
            if expected["full"]:
                assert instant(match.kickoff_utc) == instant(expected["kickoff_utc"])
                assert match.status == "finished"
                assert [score.home_goals, score.away_goals] == expected["full"]
                assert [score.ht_home_goals, score.ht_away_goals] == expected["half"]
                assert instant(score.available_utc) == (captured if key == "apif:1551903" else NOW)
            else:
                assert score is None and match.status == "cancelled"
                assert instant(match.kickoff_utc) == instant(f"2026-{OLD[key]}:00Z")
            move = s.get(MatchKickoffMove, (key, 1))
            assert move.applied and move.writer == "reschedule_replay"
            assert move.raw_sha256 == page["sha256"] and move.raw_location == page["location"]
            assert move.released_claims == {NOR: [JC], "apif:1551903": ["jc:2043058"]}.get(key, [])
            if not score:
                assert move.old_kickoff_utc == move.new_kickoff_utc
                assert (move.old_status, move.new_status) == ("scheduled", "cancelled")
        index = s.get(ApifFixtureIndex, "1494798")
        assert index.kickoff_utc == s.get(Match, NOR).kickoff_utc
        assert index.evidence["kickoff_history"][0]["seq"] == 1
        assert {(a, b) for a, b, _ in load_result_links(s)} == {(NOR, FD), ("fdorg:567352", P1)}
        assert JC not in RoundTargets(s.connection().connection.driver_connection).resolve(NOR)
        own = s.get(Match, NOR)
        new = _match("jc:999", own.league, (own.home_team_id, own.away_team_id), own.kickoff_utc)
        s.add(new)
        assert record_result_link(s, own, new, NOW)
        assert len(load_result_links(s)) == 3
        other = _match("jc:1000", own.league, (own.home_team_id, own.away_team_id), own.kickoff_utc)
        s.add(other)
        with pytest.raises(ValueError, match="同来源"):
            record_result_link(s, own, other, NOW)
    with sqlite3.connect(path) as db:
        assert {
            r[0]
            for r in db.execute(
                "SELECT match_id FROM result_source_identities "
                "WHERE verified_utc LIKE '2026-12-23%'"
            )
        } == {NOR, "apif:1556196", "fdorg:567352"}
        rounds = set(db.execute("SELECT * FROM match_rounds"))
        assert old_rounds < rounds
        assert {(r[0], r[5]) for r in rounds - old_rounds} == {
            (FD, "result_link"),
            (P1, "import_target"),
            ("fdorg:567352", "own_row"),
            ("fdorg:567348", "own_row"),
            ("fdorg:558810", "own_row"),
        }
        assert db.execute("SELECT count(*) FROM result_source_links").fetchone() == (4,)
    (path.parent / "state/stats_rows_manifest.json").unlink()
    archive = tmp_path / "archive"
    cloud_feeds.export_feeds(path, archive, date(2026, 12, 23), "one")
    output = tmp_path / "new/feeds.db"
    cloud_feeds.restore_feeds(archive, output)
    with sqlite3.connect(output) as db:
        assert db.execute("SELECT count(*) FROM match_kickoff_moves").fetchone() == (6,)
        assert db.execute("SELECT count(*) FROM result_source_links").fetchone() == (4,)
        db.execute(
            "UPDATE result_source_links SET verified_utc='2026-12-21T00:00:00+00:00' "
            "WHERE counterpart_id=?",
            (JC,),
        )
    with pytest.raises(ValueError, match="赛果关联"):
        cloud_feeds.export_feeds(output, tmp_path / "bad", date(2026, 12, 23), "two")


def test_bad_page_early_result_and_no_other_writes(captures):
    engine, path, local, pages = captures
    with session_scope(engine) as s:
        s.get(Match, "apif:1556196").result_checked_utc = NOW
    pages[0]["sha256"] = "0" * 64
    report = replay.collect_replay(path, local, now=lambda: NOW, pages=pages[:3])
    assert list(report["errors"]) == [NOR] and report["changed"] == ["apif:1551903"]
    assert len(local.downloads) == 2
    with session_scope(engine) as s:
        assert s.get(Match, NOR).status == "scheduled"
        assert s.get(Match, JC).counterpart_id == NOR
        assert len(list(s.scalars(select(Match)))) == 10


@pytest.mark.parametrize("reason", ["old", "reversed", "other", "fd", "fdorg"])
def test_blocked_claim_or_unretained_target_remembers_one_refusal(
    db, reason, tmp_path, monkeypatch
):
    monkeypatch.setenv("GITHUB_JOB", "collect" if reason == "old" else "apis")
    monkeypatch.setenv("GITHUB_RUN_ID", "1234")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    with session_scope(db) as s:
        old = apif.WHEN - timedelta(days=1)
        apif.ingest(s, apif.game(status="NS", kickoff_utc=old), seen=old - apif.DELAY)
        own = s.get(Match, apif.KEY)
        pair = (own.home_team_id, own.away_team_id)
        releasable = _match("jc:10", "日职", pair, old, status="cancelled", counterpart_id=apif.KEY)
        s.add(releasable)
        if reason in ("fd", "fdorg"):
            s.add(_match(reason + ":1", "日职", pair, apif.WHEN))
        else:
            s.add(
                _match(
                    "fd:11" if reason == "other" else "jc:11",
                    "日职",
                    pair[::-1] if reason == "reversed" else pair,
                    old,
                    status="scheduled" if reason == "old" else "cancelled",
                    counterpart_id=apif.KEY,
                )
            )
        for _ in range(2):
            summary = import_apif_games(
                s,
                [apif.game()],
                seen=apif.SEEN,
                assume=None,
                aliases=apif.SAMPLE["aliases"],
                origin_sha256="2" * 64,
                origin_location="/tmp/runner/api-football/2026-10-12/fixtures_x.json",
            )
            assert summary["suspected_duplicates"] == 1
            assert releasable.counterpart_id == apif.KEY
            assert instant(own.kickoff_utc) == old
        move = s.scalars(select(MatchKickoffMove)).one()
        assert move.applied == 0 and move.reason == (
            FD_REFUSAL if reason in ("fd", "fdorg") else CLAIM_REFUSAL
        )
        assert move.released_claims == [] and "/tmp" not in move.raw_location
        prefix = "state/catalogue/1234-2/backfill/" if reason == "old" else "stats-raw-1234-2.zip#"
        assert move.raw_location == prefix + "api-football/2026-10-12/fixtures_x.json"
    archive = tmp_path / "archive"
    cloud_feeds.export_feeds(Path(db.url.database), archive, date(2026, 10, 12), "run")
    cloud_feeds.restore_feeds(archive, tmp_path / "copy/db")


@pytest.mark.parametrize(
    "module,notice,fixed",
    [
        (fdorg, "POSTPONED", "TIMED"),
        (fdorg, "CANCELLED", "TIMED"),
        (apif, "PST", "NS"),
        (apif, "CANC", "NS"),
        (apif, "ABD", "NS"),
    ],
)
@pytest.mark.parametrize("days", [0, 3])
def test_void_keeps_real_time_then_reopens(db, module, notice, fixed, days):
    start = module.WHEN
    old = start - timedelta(days=3)
    with session_scope(db) as s:
        module.ingest(s, module.game(status=fixed), seen=old)
        placeholder = (
            start.replace(hour=0) - timedelta(days=days) if module == fdorg or days else start
        )
        module.ingest(
            s, module.game(status=notice, kickoff_utc=placeholder), seen=old + module.DELAY
        )
        own = s.get(Match, module.KEY)
        assert own.status == "cancelled" and instant(own.kickoff_utc) == start
        move = s.scalars(select(MatchKickoffMove)).one()
        assert move.old_kickoff_utc == move.new_kickoff_utc and move.new_status == "cancelled"
        new = start + timedelta(days=5)
        module.ingest(s, module.game(status=fixed, kickoff_utc=new), seen=module.SEEN)
        assert own.status == "scheduled" and instant(own.kickoff_utc) == new
        assert (
            s.get(MatchKickoffMove, (module.KEY, 2)).writer
            == module.KEY.split(":")[0] + "_schedule"
        )


@pytest.mark.parametrize(
    "case", ["stale", "TBD", "1H", "NS", "batch", "score", "pointer", "rival", "SCHEDULED"]
)
def test_large_shift_still_requires_safe_observation(db, case):
    module = fdorg if case == "SCHEDULED" else apif
    old = module.WHEN - timedelta(days=2)
    seen = module.SEEN
    with session_scope(db) as s:
        first = module.game(kickoff_utc=old)
        if case != "score":
            first = replace(first, status="NS" if module == apif else "TIMED")
        module.ingest(s, first, seen=seen if case == "stale" else old + module.DELAY)
        match = s.get(Match, module.KEY)
        if case == "pointer":
            match.counterpart_id = "fd:1"
        if case == "rival":
            s.add(
                _match(
                    "apif:2", match.league, (match.home_team_id, match.away_team_id), module.WHEN
                )
            )
        observation = module.game()
        if case in {"TBD", "1H", "NS", "SCHEDULED"}:
            observation = replace(observation, status=case)
        games = [observation]
        if case == "batch":
            games.append(replace(observation, provider_match_id=9999))
        module.ingest(s, *games, seen=seen - module.DELAY if case == "stale" else seen)
        assert instant(match.kickoff_utc) == old
        assert not list(s.scalars(select(MatchKickoffMove)))


@pytest.mark.parametrize("module,notice", [(apif, "PST"), (fdorg, "POSTPONED")])
def test_placeholder_time_cannot_move_or_void_an_existing_score(db, module, notice):
    with session_scope(db) as s:
        module.ingest(s, module.game())
        module.ingest(
            s,
            module.game(status=notice, kickoff_utc=module.WHEN - timedelta(hours=1)),
            seen=module.SEEN + module.DELAY,
        )
        assert s.get(Match, module.KEY).status == "finished"
        assert s.get(Result, module.KEY) is not None
        assert instant(s.get(Match, module.KEY).kickoff_utc) == module.WHEN
        assert not list(s.scalars(select(MatchKickoffMove)))


@pytest.mark.parametrize("hours,claimed", [(2, True), (3, True), (8, True), (8, False)])
def test_link_only_keeps_clock_and_jc(db, hours, claimed):
    with session_scope(db) as s:
        old = apif.WHEN - timedelta(hours=hours)
        checked = old - apif.DELAY
        apif.ingest(s, apif.game(status="NS", kickoff_utc=old), seen=checked)
        own = s.get(Match, apif.KEY)
        jc = _match(
            "jc:1",
            own.league,
            (own.home_team_id, own.away_team_id),
            apif.WHEN,
            counterpart_id=apif.KEY if claimed else None,
        )
        s.add(jc)
        for _ in range(2):
            report = apif.ingest(s, apif.game())
            assert report["linked_existing"] + report["linked_late_jc"] == 1
            assert jc.counterpart_id == apif.KEY
            assert instant(own.kickoff_utc) == apif.WHEN
            assert instant(own.result_checked_utc) == checked and own.status == "scheduled"
            assert s.get(Result, apif.KEY) is None
        move = s.scalars(select(MatchKickoffMove)).one()
        assert move.new_status == "scheduled" and not move.released_claims
        apif.ingest(s, apif.game(kickoff_utc=old), seen=apif.SEEN - timedelta(minutes=1))
        assert instant(own.kickoff_utc) == apif.WHEN


@pytest.mark.parametrize("case", ["TBD", "LIVE", "old", "score"])
def test_link_only_declines_unconfirmed_change(db, case):
    with session_scope(db) as s:
        old = apif.WHEN - timedelta(hours=2)
        apif.ingest(
            s,
            apif.game(kickoff_utc=old, status="FT" if case == "score" else "NS"),
            seen=apif.SEEN - apif.DELAY,
        )
        own = s.get(Match, apif.KEY)
        s.add(
            _match(
                "jc:1",
                own.league,
                (own.home_team_id, own.away_team_id),
                apif.WHEN,
                counterpart_id=apif.KEY,
            )
        )
        game = apif.game(status={"LIVE": "1H", "TBD": "TBD"}.get(case, "FT"))
        apif.ingest(s, game, seen=apif.SEEN - 2 * apif.DELAY if case == "old" else apif.SEEN)
        assert instant(own.kickoff_utc) == old and not list(s.scalars(select(MatchKickoffMove)))


@pytest.mark.parametrize(
    "case", ["ok", "minute", "reversed", "cancelled", "two", "rival", "bad_sha"]
)
def test_national_claim_needs_exact_current_pair(captures, case):
    engine, path, local, pages = captures
    page = pages[6]
    key = "apif:1640086"
    game = replay.ApiFootball().parse((path.parent / page["location"]).read_bytes())[0]
    kickoff = game.kickoff_utc
    with session_scope(engine) as s:
        teams = [
            Team(name=name, aliases=[f"apif:国际友谊赛:team:{number}"])
            for name, number in [("日本", 12), ("巴西", 6)]
        ]
        s.add_all(teams)
        s.flush()
        pair = tuple(t.id for t in teams)
        s.add(_match(key, "国际友谊赛", pair, kickoff))
        s.add(
            _match(
                "jc:11",
                "国际赛",
                pair[::-1] if case == "reversed" else pair,
                kickoff + timedelta(minutes=int(case == "minute")),
                counterpart_id=key,
                status="cancelled" if case == "cancelled" else "scheduled",
            )
        )
        if case == "two":
            s.add(_match("jc:12", "国际赛", pair, kickoff, counterpart_id=key))
        if case == "rival":
            s.add(_match("apif:101", "国际友谊赛", pair, kickoff))
    if case == "bad_sha":
        page["sha256"] = "3" * 64
    with sqlite3.connect(path) as conn:
        before = conn.execute("SELECT * FROM matches WHERE match_id='jc:11'").fetchone()
    report = replay.collect_replay(path, local, now=lambda: NOW, pages=[page])
    assert report["changed"] == ([key] if case == "ok" else []), report
    assert bool(report["errors"]) == (case != "ok")
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT * FROM matches WHERE match_id='jc:11'").fetchone() == before
        assert conn.execute(
            "SELECT home_goals,away_goals FROM results WHERE match_id=?", (key,)
        ).fetchone() == ((3, 2) if case == "ok" else None)


@pytest.mark.parametrize("module", [apif, fdorg])
@pytest.mark.parametrize("case", ["one", "both", "swap", "league"])
def test_changed_sides_are_a_review_decision_not_a_daily_update(db, module, case):
    with session_scope(db) as s:
        game = module.game()
        module.ingest(s, game)
        current = s.get(Match, module.KEY)
        before = (current.home_team_id, current.away_team_id)
        if case == "league":
            current.league = "不同联赛"
        elif case == "swap":
            game = replace(
                game, home_provider_id=game.away_provider_id, away_provider_id=game.home_provider_id
            )
        else:
            game = replace(
                game,
                home_provider_id=98765,
                away_provider_id=98766 if case == "both" else game.away_provider_id,
            )
        result = module.ingest(s, game, seen=module.SEEN + module.DELAY)
        assert result["rejected"][0]["reason"] == (
            "既有比赛的来源、联赛或主客身份冲突，须人工复核" if case == "league" else TEAM_CHANGED
        )
        assert (current.home_team_id, current.away_team_id) == before


def test_tail_publishes_one_checked_copy_only_on_main(captures, tmp_path, monkeypatch):
    from zucai.stats_tail import TailBudget

    engine, path, local, pages = captures
    engine.dispose()
    page = next(p for p in pages if p["games"][0]["match_id"] == "apif:1551903")
    asset, member = page["location"].split("#")
    page["location"] = f"state/catalogue/123-1/backfill/{member}"
    dest = path.parent / page["location"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(tmp_path / Path(asset).name) as archive:
        for suffix in ("", ".meta.json"):
            Path(str(dest) + suffix).write_bytes(archive.read(member + suffix))
    (path.parent / "state/stats_rows_manifest.json").unlink()
    (tmp_path / "reschedule_replay.json").write_text(json.dumps([page]))
    monkeypatch.setattr(replay, "CONFIG_ROOT", tmp_path)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    archive = tmp_path / "archive"
    cloud_feeds.export_feeds(path, archive, date(2026, 12, 23), "before")
    published = []

    def run(queued=False):
        return replay.replay_before_stats(
            path,
            archive,
            "after",
            TailBudget(NOW, lambda: queued),
            published.append,
            now=lambda: NOW,
            release=local,
        )

    monkeypatch.setenv("GITHUB_REF", "refs/heads/other")
    assert run() is None
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    assert run(True)["stop"] == "queued"
    assert not published
    assert run()["changed"] == ["apif:1551903"]
    assert not run()["changed"]
    assert published == [archive] and local.downloads == []
    restored = tmp_path / "read/feeds.db"
    cloud_feeds.restore_feeds(archive, restored)
    for database in (path, restored):
        with sqlite3.connect(database) as conn:
            assert conn.execute("SELECT match_id FROM match_kickoff_moves").fetchall() == [
                ("apif:1551903",)
            ]


def test_daily_result_after_approved_replacement_and_late_jc(db):
    from zucai.team_corrections import correct_teams

    with session_scope(db) as s:
        apif.team(s, "南川").aliases = ["apif:日职:team:553"]
        apif.ingest(
            s, apif.game(status="NS", full=None, half=None), seen=apif.WHEN - timedelta(days=1)
        )
    mapping = json.loads(json.dumps(apif.SAMPLE["aliases"]))
    mapping["日职"]["553"] = dict(name="South", canonical="南川", status="approved")
    decision = dict(match_id=apif.KEY, old=[551, 552], new=[553, 552])
    changed = correct_teams(db.url.database, [decision], cursor={"records": {}}, now=apif.SEEN)
    assert len(changed.changes) == 1, changed
    fresh = apif.game(home_provider_id=553, home_raw="South")
    with session_scope(db) as s:
        apif.ingest(s, fresh, mapping=mapping)
        assert s.get(Result, apif.KEY).home_goals == 2
        old = apif.ingest(s, apif.game(full=(3, 1)), seen=apif.SEEN + timedelta(hours=1))
        assert old["rejected"][0]["reason"] == TEAM_CHANGED
        assert s.get(Result, apif.KEY).home_goals == 2
        apif.seed(s, "jc:late", home="南川")
        answer = apif.ingest(s, fresh, mapping=mapping, seen=apif.SEEN + timedelta(hours=2))
        assert answer["linked_late_jc"] == 1
        assert s.get(Match, "jc:late").counterpart_id == apif.KEY


@pytest.mark.parametrize("module", [apif, fdorg])
@pytest.mark.parametrize("hours", [-5, 26])
def test_finished_match_keeps_its_clock_and_records_the_refusal(db, module, hours):
    new = module.WHEN + timedelta(hours=hours)
    with session_scope(db) as s:
        module.ingest(s, module.game())
        for days in (3, 4):
            seen = module.SEEN + timedelta(days=days)
            module.ingest(s, module.game(kickoff_utc=new, full=(3, 1)), seen=seen)
        own = s.get(Match, module.KEY)
        assert own.status == "finished" and instant(own.kickoff_utc) == module.WHEN
        assert s.get(Result, module.KEY).home_goals == 3
        move = s.scalars(select(MatchKickoffMove)).one()
        assert not move.applied and instant(move.new_kickoff_utc) == new
        assert move.reason == "已完场的比赛开球改动超过三小时，不自动改"


@pytest.mark.parametrize("module,notice", [(apif, "PST"), (fdorg, "POSTPONED")])
def test_postponed_match_with_a_lottery_twin_is_cancelled(db, module, notice):
    plan = dict(status="NS" if module is apif else "TIMED", full=None, half=None)
    with session_scope(db) as s:
        module.ingest(s, module.game(**plan), seen=module.WHEN - timedelta(days=2))
        own = s.get(Match, module.KEY)
        pair = own.home_team_id, own.away_team_id
        s.add(_match("jc:10", own.league, pair, module.WHEN, counterpart_id=module.KEY))
        seen = module.WHEN - timedelta(days=1)
        module.ingest(s, module.game(**plan | dict(status=notice)), seen=seen)
        assert own.status == "cancelled" and instant(own.kickoff_utc) == module.WHEN
        claim = s.get(Match, "jc:10")
        assert claim.status == "scheduled" and claim.counterpart_id == module.KEY


def test_fdorg_blocked_claim_keeps_the_clock_and_remembers_one_refusal(db):
    old = fdorg.WHEN - timedelta(days=1)
    with session_scope(db) as s:
        plan = fdorg.game(status="TIMED", kickoff_utc=old, full=None, half=None)
        fdorg.ingest(s, plan, seen=old - fdorg.DELAY)
        own = s.get(Match, fdorg.KEY)
        pair = own.home_team_id, own.away_team_id
        s.add(_match("jc:11", own.league, pair, old, counterpart_id=fdorg.KEY))
        for _ in range(2):
            assert fdorg.ingest(s, fdorg.game())["suspected_duplicates"] == 1
            assert own.status == "scheduled" and instant(own.kickoff_utc) == old
            assert s.get(Result, fdorg.KEY) is None
        assert s.scalars(select(MatchKickoffMove)).one().reason == CLAIM_REFUSAL
