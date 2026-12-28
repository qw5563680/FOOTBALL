"""Offline coverage of seasonal re-import, progress and the formal tail boundary."""

import hashlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
import responses

from test_apif_ingest import seed
from test_cloud_apis import CLOCK
from test_cloud_apis import environment as environment
from test_t194_season_refresh import _page, _snapshot
from test_t194_season_refresh import database as database
from test_t194_season_refresh import tail as tail
from zucai import identity_retry as retry
from zucai import identity_retry_plan as planning
from zucai.cloud_feeds import restore_feeds
from zucai.db import get_engine, session_scope
from zucai.models import Match, Team
from zucai.predict.goal_pricing.history import load_corpus
from zucai.sources.apif_audit import audit_apif
from zucai.stats_tail import TailBudget
from zucai.team_corrections import correct_teams

SEEN = CLOCK - timedelta(days=1)
KICK = datetime(2026, 9, 16, 8, tzinfo=UTC)


def store(
    db,
    code="41",
    fid=9901,
    *,
    run="one",
    seen=SEEN,
    issue=None,
    refresh=False,
    status="FT",
    known=False,
):
    doc = _page(code, number=fid, status=status)
    row = doc["response"][0]
    if known:
        home, away = (294, 292) if code == "98" else (945, 947)
        row["teams"]["home"]["id"] = home
        row["teams"]["away"]["id"] = away
    if issue == "page":
        doc["paging"]["total"] = 2
    if issue == "season":
        row["league"]["season"] = 2024
    folder = db.parent / f"state/catalogue/{run}"
    path = folder / f"backfill/api-football/2026-11-01/fixtures_{fid}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc))
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    url = f"https://v3.football.api-sports.io/fixtures?league={code}&season=2026"
    raw = dict(
        sha256=sha,
        path=path.relative_to(folder / "backfill").as_posix(),
        fetched_at_utc=seen.isoformat(),
        url=url + "0" if issue == "url" else url,
        status_code=503 if issue == "http" else 200,
    )
    if issue != "meta":
        path.with_suffix(".json.meta.json").write_text(json.dumps(raw))
    if issue == "sha":
        raw["sha256"] = "1" * 64
    scope = f"{code}/2026"
    if refresh:
        retry._save(
            db.parent,
            planning.PROGRESS,
            ("scope", "raw_path", "raw_sha256"),
            {
                scope: dict(
                    scope=scope, raw_path=path.relative_to(db.parent).as_posix(), raw_sha256=sha
                )
            },
        )
    else:
        (folder / "backfill.json").write_text(
            json.dumps(
                dict(scopes=[dict(scope=scope, code=code, season=2026, status="partial", raw=raw)])
            )
        )
    return sha


def block(
    db, sha, fid=9901, *, code="41", reason=planning.REASONS[2], audit="suspected_duplicates"
):
    path = db.parent / f"state/audit/apif_{audit}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    league = {"41": "英甲", "98": "日职", "188": "澳超"}[code]
    audit_apif(
        path,
        [
            dict(
                provider_match_id=fid,
                league=league,
                competition_code=code,
                home_provider_id=551,
                away_provider_id=552,
                kickoff_utc=KICK.isoformat(),
                reason=reason,
            )
        ],
        sha,
    )
    return path


def identities(db, mapping):
    fields = (
        "provider_match_id",
        "league_id",
        "season",
        "league",
        "kickoff_utc",
        "home_provider_id",
        "away_provider_id",
    )
    retry._save(
        db.parent,
        "state/audit/apif_identity_matches.csv",
        fields,
        {
            n: dict(zip(fields, (n, code, 2026, "英甲", KICK.isoformat(), 551, 552), strict=True))
            for n, code in mapping.items()
        },
    )


def run(db, days=0, waiting=lambda: False):
    start = CLOCK + timedelta(days=days)
    with responses.RequestsMock() as http:
        report = retry.collect_retry(db, "retry", TailBudget(start, waiting), now=lambda: start)
        assert not http.calls
        return report


def details(db):
    return {r["provider_match_id"]: r for r in planning.rows(db.parent, planning.TARGETS)}


def test_filter_nine_reasons_status_and_persistent_links(database):
    for i, reason in enumerate(planning.REASONS):
        block(database, "a", i + 1, reason="jc " + reason, audit=planning.AUDITS[i % 3])
    for i, reason in enumerate(
        ("没有完整比分", "同队三小时内有几个比赛编号", "同联赛三小时内已有另一场")
    ):
        block(database, "a", 20 + i, reason=reason)
    assert len(planning.targets(database, database.parent)) == 9
    with sqlite3.connect(database) as db:
        for k in (1, 2, 3):
            db.execute(
                """INSERT INTO matches(match_id,source,league,home_team_id,
                away_team_id,kickoff_utc,status)
            VALUES (?,'apif','英甲',1,2,?,'scheduled')""",
                (f"apif:{k}", KICK.isoformat()),
            )
        db.execute(
            "INSERT INTO results VALUES ('apif:1',2,1,NULL,NULL,?,'captured')", (SEEN.isoformat(),)
        )
        db.execute("UPDATE matches SET counterpart_id='apif:4' WHERE source!='apif'")
        db.execute(
            "INSERT INTO result_source_links VALUES ('apif:2','fd:1',?,'英甲',1,2,?,?)",
            (SEEN.isoformat(), KICK.isoformat(), KICK.isoformat()),
        )
    chosen = planning.targets(database, database.parent)
    assert sorted(chosen) == list("356789")
    assert not chosen["3"]["outside"]


@pytest.mark.parametrize("issue", ["sha", "meta", "http", "url", "season", "page"])
def test_partial_report_and_invalid_newer_fallback(database, issue):
    block(database, store(database))
    store(database, run="broken", seen=CLOCK, issue=issue)
    store(database, "98", 76, run="bad", issue=issue)
    block(database, "b", 76)
    block(database, "b", 88)
    identities(database, {76: "98", 88: "188"})
    original = _snapshot(database.parent)
    result = retry.preview(database, database.parent)
    assert _snapshot(database.parent) == original
    assert result["pending"] == 1 and "/one/" in result["pages"][0]["raw_path"]
    assert len(result["invalid"]) == 2 and all(r["reason"] for r in result["invalid"])
    report = run(database)
    assert report["finished"] == 1, report["errors"]
    data = details(database)
    assert data["76"]["outcome"] == "原件对不上" and data["88"]["outcome"] == "没有原件"


@pytest.mark.parametrize("refresh", [True, False])
def test_newest_stored_by_capture_and_missing_fixture(database, refresh):
    block(database, store(database))
    store(database, fid=9902, run="refresh", seen=CLOCK, refresh=refresh)
    assert run(database)["counts"]["页里没有"] == 1
    assert "/refresh/" in next(planning.rows(database.parent, planning.PAGES))["raw_path"]


def test_assumed_capture_identity_evidence_and_no_second_copy(database, monkeypatch, environment):
    root = database.parent
    sha = store(database)
    path = block(database, sha)
    identities(database, {9901: "41"})
    scopes = root / "state/audit/apif_identity_scopes.csv"
    scopes.write_text("league_id,season,raw_sha256\n41,2026,different\n")
    quota = root / "state/api_football_quota.json"
    proof = [path, scopes, root / "state/audit/apif_identity_matches.csv", quota]
    before = {p: p.read_bytes() if p.exists() else None for p in proof}
    catalogue = _snapshot(root / "state/catalogue")
    report = run(database)
    assert report["counts"]["有比分"] == 1 and not report["pages"][0]["latest"]
    assert _snapshot(root / "state/catalogue") == catalogue
    assert before == {p: p.read_bytes() if p.exists() else None for p in proof}
    with sqlite3.connect(database) as db:
        checked, available = db.execute("""SELECT result_checked_utc,available_utc FROM matches
        JOIN results USING(match_id) WHERE match_id='apif:9901'""").fetchone()
        assert datetime.fromisoformat(checked) == SEEN
        assert datetime.fromisoformat(available) == KICK + timedelta(hours=3)
    saved = _snapshot(root)
    copy = Mock(side_effect=AssertionError)
    monkeypatch.setattr(retry.shutil, "copytree", copy)
    publish = Mock()
    retry.retry_before_stats(
        database, environment, "again", TailBudget(CLOCK, lambda: False), publish, now=lambda: CLOCK
    )
    copy.assert_not_called()
    publish.assert_not_called()
    assert _snapshot(root) == saved


def external(database, league, names):
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add_all(Team(name=n) for n in names)
        session.flush()
        seed(session, "fd:fixture", *names, league=league, when=KICK)
    engine.dispose()


@pytest.mark.parametrize("actual", [True, False])
def test_link_existing_fd_and_actual_clock(database, actual):
    code = "98" if actual else "188"
    external(
        database,
        "日职" if actual else "澳超",
        ("川崎前锋", "东京") if actual else ("墨尔本城", "布里斯班"),
    )
    block(database, store(database, code, known=True), code=code)
    before = datetime.now(UTC)
    report = run(database)
    assert report["finished"] == 1, report["errors"]
    r = details(database)["9901"]
    with sqlite3.connect(database) as db:
        assert db.execute(
            "SELECT home_goals FROM results WHERE match_id='fd:fixture'"
        ).fetchone() == (9,)
        score = db.execute(
            "SELECT available_utc FROM results WHERE match_id='apif:9901'"
        ).fetchone()
        if not actual:
            assert r["outcome"] == "关联上" and r["match_id"] == "fd:fixture" and score is None
            assert run(database, 1)["attempted"] == 0
            return
        assert r["outcome"] == "有比分" and r["match_id"] == "apif:9901"
        assert datetime.fromisoformat(score[0]) >= before
        assert db.execute("SELECT counterpart_id FROM result_source_links").fetchone() == (
            "fd:fixture",
        )
    corpus = load_corpus(database)
    assert "apif:9901" not in set(corpus._eligible_results(before).match_id)
    visible = corpus._known_results(datetime.now(UTC) + timedelta(days=1))
    assert len([r for r in visible if r["match_id"] in {"fd:fixture", "apif:9901"}]) == 1


def test_blocked_dedup_and_changed_reason(database):
    external(database, "英甲", ("北港", "东岸"))
    sha = store(database)
    path = block(database, sha)
    original = path.read_bytes()
    report = run(database)
    target = details(database)["9901"]
    assert target["outcome"] == "挡下" and target["reason"]
    assert path.read_bytes().startswith(original)
    assert sum(c.total() for c in report["audit_added"].values()) == 1
    after = _snapshot(database.parent)
    assert run(database, 1)["attempted"] == 0
    assert _snapshot(database.parent) == after


def pair(database):
    for code, fid in (("41", 9901), ("98", 9902)):
        block(database, store(database, code, fid, run=code, status="NS"), fid, code=code)


def test_post_import_neighborhood_and_global_digest(database, monkeypatch):
    pair(database)
    assert run(database)["finished"] == 2
    assert run(database, 1)["attempted"] == 0
    with sqlite3.connect(database) as db:
        db.execute("INSERT INTO teams (name,aliases) VALUES ('其他联赛','[]')")
    assert run(database, 1)["attempted"] == 0
    external(database, "英甲", ("北港", "东岸"))
    assert run(database)["attempted"] == 0
    assert run(database, 1)["attempted"] == 1
    with sqlite3.connect(database) as db:
        db.execute("""UPDATE teams SET aliases='["apif:英甲:team:551"]' WHERE name='北港'""")
    assert run(database, 2)["attempted"] == 1
    with sqlite3.connect(database) as db:
        db.execute("""UPDATE matches SET home_team_id=1 WHERE match_id='fd:fixture'""")
    assert run(database, 3)["attempted"] == 1
    monkeypatch.setattr(planning, "global_version", lambda: "different")
    assert run(database, 4)["attempted"] == 2


def test_corrected_sides_reopen_only_their_page(database):
    block(database, store(database, status="NS", seen=KICK - timedelta(days=2)))
    block(database, store(database, "98", 9902, run="other", status="NS"), 9902, code="98")
    engine = get_engine(database)
    with session_scope(engine) as session:
        teams = [Team(name=f"apif:team:{number}", aliases=[]) for number in (552, 551)]
        session.add_all(teams)
        session.flush()
        session.add(
            Match(
                match_id="apif:9901",
                source="apif",
                league="英甲",
                home_team_id=teams[0].id,
                away_team_id=teams[1].id,
                kickoff_utc=KICK - timedelta(hours=25),
                status="scheduled",
            )
        )
    engine.dispose()
    assert run(database)["finished"] == 2
    assert details(database)["9901"]["outcome"] == "挡下"
    assert run(database, 1)["attempted"] == 0
    decision = dict(match_id="apif:9901", old=[552, 551], new=[551, 552])
    assert len(correct_teams(database, [decision], cursor={"records": {}}, now=CLOCK).changes) == 2
    assert run(database, 2)["attempted"] == 1
    assert details(database)["9901"]["outcome"] == "在库里，没比分"
    with sqlite3.connect(database) as db:
        stamp, writer, applied, location = db.execute(
            "SELECT new_kickoff_utc,writer,applied,raw_location FROM match_kickoff_moves "
            "WHERE match_id='apif:9901'"
        ).fetchone()
        assert (datetime.fromisoformat(stamp), writer, applied) == (KICK, "apif_schedule", 1)
        assert location.startswith("state/catalogue/")
    assert run(database, 3)["attempted"] == 0


def test_retry_budget_resume_and_three_failures(database, monkeypatch):
    pair(database)
    checks = iter((False, False, True))
    report = run(database, waiting=lambda: next(checks))
    assert report["finished"] == report["remaining"] == 1
    monkeypatch.setattr(retry, "fetch_apif", Mock(side_effect=ValueError("import")))
    for i in range(3):
        result = run(database, i)
        assert result["failed"] == 1 and "import" in result["errors"][0]
        assert run(database, i)["attempted"] == 0
    assert run(database, 3)["attempted"] == 0
    monkeypatch.setattr(planning, "global_version", lambda: "changed")
    assert run(database, 4)["failed"] == 2


def test_time_limit_does_not_interrupt_page(database):
    pair(database)
    now = Mock(side_effect=[CLOCK] * 4 + [CLOCK + timedelta(minutes=20)] * 3)
    report = retry.collect_retry(database, "one", TailBudget(CLOCK, lambda: False), now=now)
    assert report["finished"] == report["remaining"] == 1 and "20 分钟" in report["stop"]
    assert run(database)["finished"] == 1


def test_main_tail_checkpoint_before_stats_and_roundtrip(
    database, environment, tail, monkeypatch, tmp_path
):
    monkeypatch.setattr("zucai.season_refresh.refresh_before_stats", Mock())
    block(database, store(database))
    events, summary = tail("retry-tail", status=None)
    assert events == ["identity-retry", "technical"], summary
    restored = tmp_path / "restored/data.db"
    restore_feeds(environment, restored)
    for key in (planning.PAGES, planning.TARGETS):
        assert (restored.parent / key).read_bytes() == (database.parent / key).read_bytes()
    monkeypatch.setattr(retry, "collect_retry", Mock(side_effect=OSError("failure")))
    events, summary = tail("failed", status=None)
    assert events == ["technical"] and "failure" in summary


def test_progress_alone_and_failed_page_after_verification(database, environment, monkeypatch):
    pair(database)
    original = retry._retry

    def broken(db, page, members):
        if page["scope"] == "41/2026":
            (db.parent / page["raw_path"]).write_bytes(b"changed")
        return original(db, page, members)

    monkeypatch.setattr(retry, "_retry", broken)
    report = run(database)
    assert report["failed"] == report["finished"] == 1
    assert "原件已变" in report["errors"][0]


def test_no_swap_when_only_progress_changes(database, environment):
    block(database, store(database, fid=9902))
    identities(database, {9901: "41"})
    with sqlite3.connect(database) as db:
        db.execute(
            """INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,
            kickoff_utc,status,result_checked_utc) VALUES
            ('apif:9902','apif','英甲',1,2,?,'scheduled',?)""",
            (KICK.isoformat(), CLOCK.isoformat()),
        )
    # Run the real importer once so even any changed audit reason is already present.
    run(database)
    progress = next(planning.rows(database.parent, planning.PAGES))
    progress.update(global_sha256="old", day="2026-10-31")
    retry._save(database.parent, planning.PAGES, retry.PAGE_FIELDS, {"41": progress})
    publish = Mock()
    before = database.stat().st_ino, database.read_bytes()
    retry.retry_before_stats(
        database, environment, "next", TailBudget(CLOCK, lambda: False), publish, now=lambda: CLOCK
    )
    assert (database.stat().st_ino, database.read_bytes()) == before
    publish.assert_not_called()
    assert next(planning.rows(database.parent, planning.PAGES))["run_id"] == "next"
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT status FROM matches WHERE match_id='apif:9902'").fetchone() == (
            "scheduled",
        )


def test_replacement_unlocks_finished_observation(database):
    block(database, store(database))
    engine = get_engine(database)
    with session_scope(engine) as session:
        home, away, correct = [
            Team(name=f"apif:team:{number}", aliases=[]) for number in (557, 552, 551)
        ]
        session.add_all([home, away, correct])
        session.flush()
        session.add(
            Match(
                match_id="apif:9901",
                source="apif",
                league="英甲",
                home_team_id=home.id,
                away_team_id=away.id,
                kickoff_utc=KICK,
                status="scheduled",
            )
        )
    engine.dispose()
    assert run(database)["finished"] == 1
    assert details(database)["9901"]["outcome"] == "挡下"
    assert run(database, 1)["attempted"] == 0
    decision = dict(match_id="apif:9901", old=[557, 552], new=[551, 552])
    assert len(correct_teams(database, [decision], cursor={"records": {}}, now=CLOCK).changes) == 1
    assert run(database, 2)["attempted"] == 1
    assert details(database)["9901"]["outcome"] == "有比分"
    assert run(database, 3)["attempted"] == 0
