"""T271 uses only checked-in cuts of the November 4 fixture pages."""

import json
import sqlite3
import sys
import zipfile
from collections import Counter
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import pytest
from sqlalchemy import select

from test_stats_workflow import condition, evaluate, jobs
from zucai.cloud_feeds import archive_info, export_feeds, main
from zucai.db import get_engine, init_db, session_scope, upsert_match
from zucai.models import Match, MatchRound, Team
from zucai.sources import stored_page_links
from zucai.sources import stored_pages as stored
from zucai.sources.api_common import ApiGame
from zucai.sources.api_football import (
    APIF_IDENTITY_LEAGUE_IDS,
    APIF_INDEX_LEAGUE_IDS,
    APIF_LEAGUE_IDS,
)
from zucai.sources.fdorg_ingest import import_fdorg_games
from zucai.stats_archive import write_rows_manifest
from zucai.stats_release import descriptor

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data/fixtures/t271"
NOW = datetime(2026, 12, 30, tzinfo=UTC)


def test_registry_and_two_exact_dispatches():
    untouched = {2, 39, 61, 78, 88, 94, 135, 140}
    assert not APIF_LEAGUE_IDS & untouched
    assert APIF_IDENTITY_LEAGUE_IDS == untouched - {2}
    assert APIF_INDEX_LEAGUE_IDS == APIF_IDENTITY_LEAGUE_IDS | {2, 40, 62, 71}
    cl = stored._plan("2")
    playoffs = stored._plan("61,78,88,94,135")
    assert [sum(p["rounds"].values()) for p in cl] == [214, 89, 90, 92, 90]
    assert len(playoffs) == 16
    assert Counter(p["league_id"] for p in playoffs for _ in range(sum(p["rounds"].values()))) == {
        78: 8,
        61: 6,
        88: 51,
        94: 8,
        135: 1,
    }
    assert len({p["sha256"] for p in cl + playoffs}) == 21
    for bad in ("", "2,78", "78", "2,2", "39,61,78,88,94,135,140"):
        with pytest.raises(ValueError):
            stored._plan(bad)


def test_no_secret_and_no_fetch():
    workflow = (ROOT / ".github/workflows/football-feeds.yml").read_text()
    step = workflow.split("if: ${{ env.FEED_MODE == 'stored-pages' }}")[1].split("      - name:")[0]
    assert (
        "GITHUB_TOKEN" in step
        and "API_FOOTBALL_KEY" not in step
        and "FOOTBALL_DATA_ORG_TOKEN" not in step
    )
    assert "zucai.cloud_feeds stored-pages" in step
    context = {
        "inputs.operation": "stored-pages",
        "github.ref_name": "main",
        "env.FEED_MODE": "stored-pages",
    }
    assert {name for name, job in jobs().items() if evaluate(condition(job), **context)} == {"apis"}
    active = [
        v
        for v in jobs()["apis"].split("      - name:")[1:]
        if "        if:" not in v or evaluate(condition(v), **context)
    ]
    assert all("API_FOOTBALL_KEY" not in v and "FOOTBALL_DATA_ORG_TOKEN" not in v for v in active)
    assert any("cloud_feeds stored-pages" in v for v in active)
    assert any("publish-football-feeds.sh" in v for v in active)
    source = stored._reader(2)
    for call in (
        lambda: source.fetch_raw(league_id=2, season=2022),
        lambda: source._request("url"),
        lambda: source._send("url"),
    ):
        with pytest.raises(RuntimeError, match="禁止"):
            call()


@pytest.fixture
def sample(tmp_path, monkeypatch):
    database = tmp_path / "test.db"
    engine = get_engine(database)
    init_db(engine)
    engine.dispose()
    # Synthetic minimal domestic bindings, independent of team-name approvals.
    aliases = tmp_path / "aliases.json"
    aliases.write_text(
        json.dumps(
            {
                league: {key: dict(canonical=name, status="auto_verified")}
                for league, key, name in [
                    ("英超", "50", "曼城"),
                    ("意甲", "505", "国际米兰"),
                    ("德甲", "176", "波鸿"),
                ]
            }
        )
    )
    monkeypatch.setattr(stored, "ALIASES", aliases)
    rules = []
    originals = {}
    full = stored._plan("2") + stored._plan("61,78,88,94,135")
    for item in json.loads((SAMPLES / "source.json").read_text()):
        raw = (SAMPLES / item["file"]).read_bytes()
        assert sha256(raw).hexdigest() == item["sha256"]
        rule = next(p for p in full if p["sha256"] == item["source_sha256"])
        rule["rounds"] = {
            "2-2022.json": {"整页": 10},
            "2-2024.json": {"1st Qualifying Round": 8},
            "78-2023.json": {"Relegation Round": 2},
            "61-2025.json": {"Final": 2},
        }[item["file"]]
        rule.update(sha256=item["sha256"], results=json.loads(raw)["results"])
        originals[rule["file"]] = (
            raw,
            dict(
                sha256=rule["sha256"],
                fetched_at_utc=item["fetched_at_utc"],
                status_code=200,
                url=f"https://v3.football.api-sports.io/fixtures?league={rule['league_id']}&season={rule['season']}",
            ),
        )
        rules.append(rule)
    monkeypatch.setattr(stored, "_plan", lambda _: rules)
    monkeypatch.setattr(stored_page_links, "_hashes", lambda: tuple(p["sha256"] for p in rules))
    package = tmp_path / "stats-raw-41856263820-1.zip"

    class Local:
        def download(self, tag, name, destination):
            assert (tag, name) == ("stats-raw-202611", package.name)
            return package

    def run(now=NOW, *, archive=None, collection=None):
        with zipfile.ZipFile(package, "w") as z:
            for name, (data, meta) in originals.items():
                path = "api-football/2026-11-04/" + name
                z.writestr(path, data)
                z.writestr(path + ".meta.json", json.dumps(meta))
        block = {"raw_archives": [descriptor("stats-raw-202611", package)]}
        if archive:
            prior = export_feeds(database, archive, now.date(), "empty")
            write_rows_manifest(database, prior["technical_data"] | block)
            export_feeds(database, archive, now.date(), "before", collection=collection)
            monkeypatch.setattr("zucai.stats_release.ReleaseStore", Local)
            return
        write_rows_manifest(database, block)
        return stored.import_stored_pages(database, "2", Local(), imported_utc=now)

    return database, rules, originals, run


def _dump(database):
    with sqlite3.connect(database) as db:
        return list(db.iterdump())


def test_exact_rounds_known_time_shootouts_and_second_run(sample):
    database, _, _, run = sample
    assert run()["inserted"] == 22
    with sqlite3.connect(database) as db:
        assert db.execute("select count(*) from apif_fixture_index").fetchone() == (0,)
        assert db.execute("select count(*) from match_shootouts").fetchone() == (2,)
        assert db.execute(
            "select count(*) from match_rounds where round_label='Relegation Round' and season=2023"
        ).fetchone() == (2,)
        games = db.execute(
            "select match_id,league,kickoff_utc,available_source,available_utc "
            "from matches join results using(match_id)"
        ).fetchall()
        assert Counter(row[1] for row in games) == {"欧冠": 18, "德甲": 2, "法甲": 2}
        assert "apif:1388000" not in {m[0] for m in games}  # 法甲常规赛的 AWD
        for _, league, kickoff, how, stamp in games:
            if league == "欧冠":
                assert how == "assumed" and datetime.fromisoformat(stamp) == datetime.fromisoformat(
                    kickoff
                ) + timedelta(hours=3)
            else:
                assert how == "captured" and datetime.fromisoformat(stamp) == NOW
        for row in json.loads((SAMPLES / "2-2022.json").read_bytes())["response"]:
            score = row["score"]["fulltime"]
            assert db.execute(
                "select home_goals,away_goals from results where match_id=?",
                (f"apif:{row['fixture']['id']}",),
            ).fetchone() == (score["home"], score["away"])
        assert db.execute("select count(*) from teams where name='曼城'").fetchone() == (1,)
    before = _dump(database)
    assert run(NOW + timedelta(days=1))["inserted"] == 0
    assert _dump(database) == before


@pytest.mark.parametrize("broken", ["count", "hash", "live", "metadata", "missing"])
def test_stop_before_first_write(sample, broken):
    database, rules, originals, run = sample
    page = rules[-1]
    raw, meta = originals[page["file"]]
    if broken == "count":
        page["rounds"]["Relegation Round"] = 1
    elif broken == "hash":
        originals[page["file"]] = (raw + b" ", meta)
    elif broken == "live":
        doc = json.loads(raw)
        doc["response"][0]["fixture"]["status"]["short"] = "2H"
        raw = json.dumps(doc).encode()
        page["sha256"] = meta["sha256"] = sha256(raw).hexdigest()
        originals[page["file"]] = (raw, meta)
    elif broken == "metadata":
        meta["url"] = meta["url"].replace("2023", "2024")
    else:
        del originals[page["file"]]
    before = _dump(database)
    with pytest.raises(ValueError):
        run()
    assert _dump(database) == before


FINAL = datetime.fromisoformat(
    json.loads((SAMPLES / "2-2022.json").read_bytes())["response"][-1]["fixture"]["date"]
)


def _seed(session, source, when, league, names):
    sides = [Team(name=name, aliases=[]) for name in names]
    session.add_all(sides)
    session.flush()
    return upsert_match(
        session,
        writer="seed",
        captured_utc=NOW,
        match_id=f"{source}:987654",
        source=source,
        league=league,
        home_team_id=sides[0].id,
        away_team_id=sides[1].id,
        kickoff_utc=when,
        status="finished",
    )


@pytest.mark.parametrize("source", ["jc", "fdorg"])
def test_existing_target_has_one_match(sample, source):
    database, _, _, run = sample
    engine = get_engine(database)
    with session_scope(engine) as session:
        _seed(session, source, FINAL, "欧冠", ["曼城", "国际米兰"])
    assert run()["inserted"] == 21
    with session_scope(engine) as session:
        assert session.get(Match, "apif:1027909") is None
        assert (
            session.get(MatchRound, (f"{source}:987654", "apif")).provider_match_id
            == "apif:1027909"
        )
    engine.dispose()


def test_last_page_ambiguity_rolls_back_earlier_pages(sample):
    database, _, _, run = sample
    engine = get_engine(database)
    first = json.loads((SAMPLES / "78-2023.json").read_bytes())["response"][0]
    with session_scope(engine) as session:
        _seed(
            session,
            "jc",
            datetime.fromisoformat(first["fixture"]["date"]),
            "德甲",
            ["波鸿", "另一队"],
        )
    engine.dispose()
    before = _dump(database)
    with pytest.raises(ValueError, match="1200849"):
        run()
    assert _dump(database) == before


def test_late_jc_and_fdorg_report_instead_of_inserting(sample):
    database, _, _, run = sample
    run()
    engine = get_engine(database)
    with session_scope(engine) as session:
        match = session.get(Match, "apif:1027909")
        with pytest.raises(ValueError, match="apif:1027909"):
            upsert_match(
                session,
                writer="jc_schedule",
                captured_utc=NOW,
                match_id="jc:111",
                source="jc",
                league="欧冠",
                home_team_id=match.home_team_id,
                away_team_id=match.away_team_id,
                kickoff_utc=FINAL + timedelta(hours=3),
                status="scheduled",
            )
        game = ApiGame(
            "fdorg",
            222,
            "CL",
            "欧冠",
            FINAL,
            "FINISHED",
            "Man City",
            "Inter",
            1,
            2,
            (1, 0),
            None,
            "regular",
        )
        aliases = {
            "欧冠": {
                str(k): dict(canonical=name, status="auto_verified")
                for k, name in [(1, "曼城"), (2, "国际米兰")]
            }
        }
        result = import_fdorg_games(
            session, [game], seen=NOW, assume=timedelta(hours=3), aliases=aliases
        )
        assert (
            result["suspected_duplicates"] == 1
            and "apif:1027909" in result["suspected"][0]["candidates"]
        )
        assert not list(session.scalars(select(Match).where(Match.source.in_(("jc", "fdorg")))))
    engine.dispose()


@pytest.mark.parametrize(
    "collection",
    [
        {},
        {
            "apif": {"run_id": "previous-1", "status": "complete", "requests": 7},
            "fd_backfill": {"run_id": "history-2", "status": "partial", "requests": 2},
        },
    ],
    ids=["empty", "preserve-collection"],
)
def test_manual_archive_round_trip(sample, tmp_path, monkeypatch, collection):
    _, _, _, run = sample
    archive = tmp_path / "archive"
    run(archive=archive, collection=collection)
    monkeypatch.setattr(
        "requests.sessions.Session.request", lambda *args, **kwargs: pytest.fail("network")
    )
    monkeypatch.delenv("API_FOOTBALL_KEY", raising=False)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    for attempt in (1, 2):
        work = tmp_path / f"work-{attempt}"
        work.mkdir()
        monkeypatch.chdir(work)
        monkeypatch.setenv("ZUCAI_DB", str(work / "data/zucai.db"))
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "cloud_feeds",
                "stored-pages",
                "--leagues",
                "2",
                "--archive",
                str(archive),
                "--run-id",
                str(attempt),
            ],
        )
        main()
        meta = archive_info(archive)
        assert meta["counts"]["matches"] == meta["counts"]["results"] == 22
        assert meta["through_beijing"] == NOW.date().isoformat()
        assert meta["collection"] == collection
        if attempt == 1:
            files = meta["files"]
        else:
            assert meta["files"] == files


def test_earlier_playoff_is_linked_even_on_the_actual_capture_route(sample):
    database, _, _, run = sample
    aliases = json.loads(stored.ALIASES.read_bytes())
    aliases["德甲"]["158"] = dict(canonical="杜塞多夫", status="auto_verified")
    stored.ALIASES.write_text(json.dumps(aliases))
    engine = get_engine(database)
    first = json.loads((SAMPLES / "78-2023.json").read_bytes())["response"][0]
    with session_scope(engine) as session:
        _seed(
            session,
            "jc",
            datetime.fromisoformat(first["fixture"]["date"]),
            "德甲",
            ["波鸿", "杜塞多夫"],
        )
    assert run()["inserted"] == 21
    with session_scope(engine) as session:
        assert session.get(Match, "apif:1200849") is None
        assert session.get(Match, "jc:987654").counterpart_id == "apif:1200849"
        assert session.get(MatchRound, ("jc:987654", "apif")).round_label == "Relegation Round"
    engine.dispose()


def test_existing_provisional_team_used_again_by_id(sample):
    database, _, _, run = sample
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add(Team(id=870, name="apif:team:2249", aliases=[]))
    run()
    with session_scope(engine) as session:
        assert session.get(Match, "apif:865411").home_team_id == 870
    engine.dispose()


def _champions_capture(sample, season):
    _, rules, originals, _ = sample
    rule = next(r for r in rules if (r["league_id"], r["season"]) == (2, season))
    capture, _, _ = stored._read(rule, lambda location: originals[location.split("/")[-1]])
    return capture


def test_ordinary_collection_does_not_enable_champions_bridge(sample, tmp_path):
    database, _, _, _ = sample
    capture = _champions_capture(sample, 2022)
    aliases = json.loads(stored.ALIASES.read_bytes())
    ordinary = stored.resolve_cup_aliases(
        "apif", database, aliases, [capture], tmp_path / "ordinary"
    )
    assert "欧冠" not in ordinary
    offline = stored.resolve_cup_aliases(
        "apif", database, aliases, [capture], tmp_path / "stored", stored_champions=True
    )
    assert offline["欧冠"]["50"]["canonical"] == "曼城"


def test_one_shared_team_also_blocks_a_late_match(sample):
    database, _, _, run = sample
    run()
    engine = get_engine(database)
    with session_scope(engine) as session:
        final = session.get(Match, "apif:1027909")
        others = [Team(name=name, aliases=[]) for name in ("另一主队", "另一客队")]
        session.add_all(others)
        session.flush()
        home, away = (team.id for team in others)
        for pair in ((final.home_team_id, away), (home, final.away_team_id)):
            assert stored_page_links.stored_candidates(session, "欧冠", FINAL, pair) == [
                final.match_id
            ]
        assert stored_page_links.stored_candidates(session, "欧冠", FINAL, (home, away)) == []
    engine.dispose()


def test_partial_rounds_never_prove_whole_season_coverage(sample):
    assert _champions_capture(sample, 2022)["complete"] is True
    partial = _champions_capture(sample, 2024)
    assert len(partial["games"]) == 8
    assert partial["complete"] is False
