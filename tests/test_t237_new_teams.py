"""T237-4: a lottery team nobody has recognised yet reads the history of the club it plays as."""

import csv
import hashlib
import json
import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from sfc_publication_support import git
from test_fdorg_command import API as FDORG
from test_fdorg_command import archive as fdorg_page
from test_fdorg_command import call as fetch_fdorg
from test_t147_goal_pricing_daily import BATCH, RUN
from test_t147_goal_pricing_daily import NEW_TEAM as FIRST_MATCH
from test_t147_goal_pricing_daily import daily_database as daily_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_t148_goal_pricing_daily import _build, _frozen_roster
from test_t148_goal_pricing_daily import injected_roster_counts as injected_roster_counts
from test_train_output_t16 import training_db as training_db
from zucai.cloud_feeds import STATE_FILE
from zucai.cloud_predict import _goal_pricing_technical_source
from zucai.digest_aliases import pending_name_lines
from zucai.models import Base, Match, Result, Team
from zucai.predict.goal_pricing import daily, new_teams, technical
from zucai.predict.goal_pricing.history import load_corpus
from zucai.sources.api_football import API
from zucai.sources.apif_audit import audit_unattached_scores
from zucai.sources.apif_command import fetch_apif
from zucai.sources.apif_identity_guard import Exclusion
from zucai.sources.base import RawStore

KICKOFF = pd.Timestamp("2026-12-10T17:45Z")
CUP = "欧协联"
KNOWN, NEW, STORED, FORMAL, OTHER = 1, 2, 3, 4, 5
DAY = pd.Timedelta(days=1)


def _match(session, key, home, away, kickoff=KICKOFF, *, score=None, league=CUP, status=None):
    session.add(
        Match(
            match_id=key,
            source=key.split(":")[0],
            league=league,
            home_team_id=home,
            away_team_id=away,
            kickoff_utc=kickoff,
            status=status or ("finished" if score else "scheduled"),
        )
    )
    session.flush()
    if score:
        session.add(
            Result(
                match_id=key,
                home_goals=score[0],
                away_goals=score[1],
                available_utc=kickoff + pd.Timedelta(hours=3),
                available_source="captured",
            )
        )


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "zucai.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(
            [
                Team(id=KNOWN, name="弗赖堡", aliases=[f"apif:{CUP}:team:160"]),
                Team(id=NEW, name="帕纳辛纳", aliases=[]),
                Team(id=STORED, name="apif:team:617", aliases=[]),
                Team(id=OTHER, name="布兰", aliases=[f"apif:{CUP}:team:319"]),
            ]
        )
        session.flush()
        for week in range(1, 6):
            _match(session, f"apif:{week}", STORED, OTHER, KICKOFF - 7 * week * DAY, score=(2, 1))
        _match(session, "jc:900", KNOWN, NEW)
        _match(session, "apif:900", KNOWN, STORED)
        yield session, path
    engine.dispose()


def _judge(session):
    session.commit()
    return new_teams.recognise(session)[NEW]


def _finish(session, key, score):
    match = session.get(Match, key)
    match.status = "finished"
    session.add(
        Result(
            match_id=key,
            home_goals=score[0],
            away_goals=score[1],
            available_utc=pd.Timestamp(match.kickoff_utc) + pd.Timedelta(hours=3),
            available_source="captured",
        )
    )


def test_new_team_reads_the_old_matches_before_its_first_kickoff(store):
    session, path = store
    found = _judge(session)
    assert (found.reason, found.provider, found.number) == (None, "apif", "617")
    assert found.borrowed_id == STORED and not found.confirmed
    cutoff = KICKOFF - pd.Timedelta(hours=6)

    plain, corpus = load_corpus(path), load_corpus(path, new_teams=True)
    assert plain.fixture("jc:900")["away_id"] == NEW and plain.new_teams == {}
    target = corpus.fixture("jc:900")
    # Same club, but the match keeps the names the lottery printed.
    assert (target["home_id"], target["away_id"]) == (KNOWN, STORED)
    assert (target["home"], target["away"]) == ("弗赖堡", "帕纳辛纳")
    old = [row for row in corpus.view(cutoff) if STORED in (row["home_id"], row["away_id"])]
    assert len(old) == 5
    # Nothing was written: leaving the switch out brings everything back.
    session.expire_all()
    assert session.get(Match, "jc:900").away_team_id == NEW
    assert session.get(Team, NEW).aliases == []


def test_approved_club_is_preferred_to_the_provisional_row(store):
    session, _ = store
    session.add(Team(id=FORMAL, name="帕纳辛奈科斯", aliases=["t209:apif:希腊超:team:617"]))
    assert _judge(session).borrowed_id == FORMAL


@pytest.mark.parametrize(
    "case, reason",
    [
        ("another minute", new_teams.NO_MATCH),
        ("sides turned", new_teams.NO_MATCH),
        ("opponent unknown", new_teams.NO_OPPONENT),
        ("two numbers", new_teams.SEVERAL),
        ("two clubs", new_teams.SHARED),
        ("its own opponent", new_teams.ITSELF),
        ("busy the day before", new_teams.CLASHED),
        ("national sides", new_teams.NATIONAL),
    ],
)
def test_anything_short_of_the_four_checks_is_not_recognised(store, case, reason):
    session, path = store
    stored = session.get(Match, "apif:900")
    if case == "another minute":
        stored.kickoff_utc = KICKOFF + pd.Timedelta(minutes=1)
    elif case == "sides turned":
        stored.home_team_id, stored.away_team_id = STORED, KNOWN
    elif case == "opponent unknown":
        session.get(Team, KNOWN).aliases = []
    elif case == "two numbers":
        session.add(Team(id=FORMAL, name="apif:team:999", aliases=[]))
        session.flush()
        _match(session, "apif:901", KNOWN, FORMAL)
    elif case == "two clubs":
        session.add_all(
            Team(id=20 + n, name=f"甲{n}", aliases=[f"apif:赛{n}:team:617"]) for n in range(2)
        )
    elif case == "its own opponent":
        session.add(Team(id=FORMAL, name="奥林匹亚", aliases=["apif:希腊超:team:617"]))
        session.flush()
        _match(session, "jc:901", FORMAL, NEW, KICKOFF + 30 * DAY)
    elif case == "national sides":
        session.get(Match, "jc:900").league = "国际赛"
    else:
        _match(session, "apif:902", OTHER, STORED, KICKOFF - DAY)
    assert _judge(session).reason == reason
    assert load_corpus(path, new_teams=True).fixture("jc:900")["away_id"] == NEW


@pytest.mark.parametrize("matches", [None, {"apif:900"}, {"apif:8"}])
def test_the_owners_list_of_wrong_numbers_is_obeyed(store, monkeypatch, matches):
    """Registering the provider's match (or the number in that competition) takes it back."""
    session, path = store
    ids = None if matches is None else frozenset(matches)
    vetoes = {(CUP, "617"): Exclusion(CUP, "617", "不是这一支", ids)}
    monkeypatch.setattr(new_teams, "load_exclusions", lambda: vetoes)
    team = _judge(session)
    away = load_corpus(path, new_teams=True).fixture("jc:900")["away_id"]
    if matches == {"apif:8"}:
        assert team.reason is None and team.number == "617" and away == STORED
    else:
        assert team.reason == new_teams.VETOED and team.borrowed_id is None and away == NEW


def test_names_are_never_compared(store):
    session, _ = store
    session.add(Team(id=FORMAL, name="帕纳辛纳二队", aliases=[f"apif:{CUP}:team:618"]))
    assert _judge(session).borrowed_id == STORED


def test_equal_score_confirms_and_serves_later_matches_too(store):
    session, path = store
    _finish(session, "jc:900", (1, 2))
    _finish(session, "apif:900", (1, 2))
    session.add(Team(id=FORMAL, name="中日德兰", aliases=[]))
    session.flush()
    _match(session, "jc:910", FORMAL, NEW, KICKOFF + 7 * DAY)
    found = _judge(session)
    assert found.reason is None and found.confirmed

    corpus = load_corpus(path, new_teams=True)
    later = corpus.fixture("jc:910")  # The opponent is unknown here. The first match vouches.
    assert (later["home_id"], later["away_id"]) == (FORMAL, STORED)
    rows = corpus.view(KICKOFF + 6 * DAY)
    assert sum(row["kickoff_utc"] == KICKOFF for row in rows) == 1
    assert (
        sum(row["kickoff_utc"] == KICKOFF for row in load_corpus(path).view(KICKOFF + 6 * DAY)) == 2
    )


def test_different_score_withdraws_it_for_good(store):
    session, path = store
    _finish(session, "jc:900", (1, 2))
    _finish(session, "apif:900", (0, 2))
    _match(session, "jc:910", OTHER, NEW, KICKOFF + 7 * DAY)
    _match(session, "apif:910", OTHER, STORED, KICKOFF + 7 * DAY)
    assert _judge(session).reason == new_teams.SCORE
    corpus = load_corpus(path, new_teams=True)
    assert {corpus.fixture(key)["away_id"] for key in ("jc:900", "jc:910")} == {NEW}


def _page(home, away):
    game = SimpleNamespace(provider_match_id=900, full=(home, away))
    return [game], [dict(provider_match_id=900, candidates=["jc:900"])]


def test_score_kept_beside_the_database_confirms_or_withdraws(store):
    """The lottery's unbound team keeps the provider's own result out of the database."""
    session, path = store
    _finish(session, "jc:900", (2, 1))
    session.commit()
    assert not load_corpus(path, new_teams=True).new_teams[NEW].confirmed
    for page, reason in (((2, 1), None), ((2, 2), new_teams.SCORE), ((2, 1), None)):
        audit_unattached_scores(path.parent / "state/audit", "apif", *_page(*page), "sha")
        corpus = load_corpus(path, new_teams=True)
        found = corpus.new_teams[NEW]
        assert (found.reason, found.confirmed) == (reason, reason is None)
        assert corpus.fixture("jc:900")["away_id"] == (NEW if reason else STORED)


def test_forecast_folder_receives_the_score_lists_of_its_own_feed(tmp_path):
    """The forecast reads a copy of the database in a folder of its own."""
    archive, folder = tmp_path / "archive", tmp_path / "technical"
    files = {"state/stats_rows_manifest.json": b"{}\n"}
    for number, provider in enumerate(new_teams.PROVIDERS, 1):
        text = f"provider_match_id,jc_match_id,home_goals,away_goals\n9,jc:1,{number},0\n"
        files[new_teams.SCORES.format(provider)] = text.encode()
    assert all(re.fullmatch(STATE_FILE, key) for key in (*files, new_teams.LIST))
    for key, body in files.items():
        (archive / key).parent.mkdir(parents=True, exist_ok=True)
        (archive / key).write_bytes(body)
    shas = {key: hashlib.sha256(body).hexdigest() for key, body in files.items()}
    feed = json.dumps({"files": shas}).encode()
    (archive / "feed_manifest.json").write_bytes(feed)
    git(archive, "init", "-b", "main")
    git(archive, "config", "user.name", "Offline fixture")
    git(archive, "config", "user.email", "offline@example.invalid")
    git(archive, "add", ".")
    git(archive, "commit", "-m", "Frozen feed")
    run = {
        "feed_snapshot": {"commit": git(archive, "rev-parse", "HEAD")},
        "feed_manifest_sha256": hashlib.sha256(feed).hexdigest(),
    }
    _goal_pricing_technical_source(archive, run, folder, restore=True)
    assert new_teams.read_scores(folder) == {"apif:9": (1, 0), "fdorg:9": (2, 0)}


def test_real_pages_recognise_a_new_team_and_later_compare_the_score(tmp_path):
    """The provider's schedule comes first, the lottery's match next, the final score last."""
    samples = Path(__file__).resolve().parents[1] / "data/fixtures/t10"
    aliases = tmp_path / "aliases.json"
    known = json.loads((samples / "synthetic_aliases.json").read_bytes())["日职"]["551"]
    aliases.write_text(json.dumps({"日职": {"551": known}}), "utf-8")
    path, day = tmp_path / "zucai.db", "2024-09-16"

    def page(captured, status, score):
        document = json.loads((samples / "synthetic_season.json").read_bytes())
        game = document["response"][3]
        game["fixture"]["status"]["short"] = status
        goals = dict(zip(("home", "away"), score, strict=True))
        empty = dict(home=None, away=None)
        game["goals"] = goals
        game["score"].update(fulltime=goals, halftime=empty, extratime=empty)
        document.update(results=1, response=[game], parameters={"date": day})
        file = RawStore(tmp_path / "raw").save(
            "api-football",
            "fixtures",
            json.dumps(document).encode(),
            "json",
            captured_at=datetime(2024, 9, captured, tzinfo=UTC),
            url=f"{API}/fixtures?date={day}",
            status_code=200,
        )
        return fetch_apif(
            date=day,
            raw_file=file,
            db=path,
            aliases_path=aliases,
            audit_dir=tmp_path / "state/audit",
            quota_path=tmp_path / "quota.json",
        )

    assert page(10, "NS", (None, None))["inserted"] == 1
    engine = create_engine(f"sqlite:///{path}")
    with Session(engine) as session:
        stored = session.get(Match, "apif:9904")
        club, kickoff = stored.away_team_id, pd.Timestamp("2024-09-16T08:00Z")
        session.add(Team(id=99, name="新来的", aliases=[]))
        session.flush()
        _match(session, "jc:1", stored.home_team_id, 99, kickoff, league="日职")
        session.commit()
        before = load_corpus(path, new_teams=True)
        assert before.new_teams[99].borrowed_id == club and not before.new_teams[99].confirmed
        _finish(session, "jc:1", (2, 1))
        session.commit()

        result = page(17, "FT", (2, 1))
        assert result["suspected_duplicates"] == 1
        session.expire_all()
        # The provider's own row still has no result. Only the list beside the database does.
        assert session.get(Result, "apif:9904") is None
    engine.dispose()
    after = load_corpus(path, new_teams=True)
    assert after.new_teams[99].confirmed
    assert after.fixture("jc:1")["away_id"] == club


def test_football_data_command_keeps_the_score_it_could_not_store(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'db.sqlite'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([Team(id=1, name="北区"), Team(id=99, name="新来的")])
        session.flush()
        _match(session, "jc:1", 1, 99, pd.Timestamp("2026-11-01T12:00Z"), league="英超")
        session.commit()
    engine.dispose()
    page = fdorg_page(tmp_path, f"{FDORG}/competitions/PL/matches?season=2026")
    assert fetch_fdorg(tmp_path, page, "--season", "2026", "--assume-known-after", "3h") == 0
    kept = (tmp_path / "fdorg_unattached_scores.csv").read_text("utf-8").splitlines()
    assert len(kept) == 2 and kept[1].startswith("990001,jc:1,1,0,")


def test_score_list_keeps_only_matches_one_lottery_match_kept_out(tmp_path):
    games, blocked = _page(2, 1)
    audit_unattached_scores(tmp_path, "apif", games, [], "a")
    unplayed = [SimpleNamespace(provider_match_id=900, full=None)]
    audit_unattached_scores(tmp_path, "apif", unplayed, blocked, "a")
    for candidates in (["jc:900", "jc:901"], ["fd:1"], ["apif:7"], []):
        other = [dict(blocked[0], candidates=candidates)]
        audit_unattached_scores(tmp_path, "apif", games, other, "a")
    assert not list(tmp_path.iterdir())

    def read(provider="apif"):
        with (tmp_path / f"{provider}_unattached_scores.csv").open(encoding="utf-8") as stream:
            return list(csv.DictReader(stream))

    row = dict(provider_match_id="900", jc_match_id="jc:900", home_goals="2", away_goals="1")
    audit_unattached_scores(tmp_path, "apif", games, blocked, "first")
    audit_unattached_scores(tmp_path, "fdorg", games, blocked, "other source")
    audit_unattached_scores(tmp_path, "apif", games, blocked, "same score again")
    assert read() == [dict(row, raw_sha256="first")]
    audit_unattached_scores(tmp_path, "apif", *_page(2, 2), "corrected")
    assert read() == [dict(row, away_goals="2", raw_sha256="corrected")]
    assert read("fdorg") == [dict(row, raw_sha256="other source")]


@pytest.mark.parametrize(
    "broken",
    [
        "provider_match_id\n900\n",
        "provider_match_id,home_goals,away_goals\n900,two,1\n",
    ],
)
def test_a_failure_leaves_the_forecast_as_it_was(store, broken):
    session, path = store
    session.commit()
    scores = path.parent / new_teams.SCORES.format("apif")
    scores.parent.mkdir(parents=True)
    scores.write_text(broken, "utf-8")
    corpus = load_corpus(path, new_teams=True)
    assert corpus.new_teams == {} and corpus.new_team_matches == {}
    assert corpus.fixture("jc:900")["away_id"] == NEW
    new_teams.write_list(path, "run-1")
    assert not (path.parent / new_teams.LIST).exists()


def _digest(path, *, run="run-1", **review):
    entry = dict(
        source="jc",
        canonical=None,
        status="pending",
        team_id=NEW,
        evidence=[dict(match_id="jc:900", side="away", captured_utc="2026-12-09T00:00:00Z")],
        **review,
    )
    queue = "state/alias_candidates/jc.json"
    (path.parent / queue).parent.mkdir(parents=True, exist_ok=True)
    (path.parent / queue).write_text(json.dumps({CUP: {"帕纳辛纳": entry}}), "utf-8")
    feed = dict(run=run, files={queue: "", new_teams.LIST: ""})
    header, blank, line, *rest = pending_name_lines(path.parent, feed, "2026-12-12T00:00:00Z")
    assert rest == [""]  # Named once.
    assert (header, blank) == ("竞彩待核新队名 1 个。", "")
    assert line.startswith("- 帕纳辛纳（欧协联），首次比赛 jc:900：")
    return line.partition("jc:900：")[2]


def test_digest_says_whom_the_program_recognised_and_whom_it_took_back(store):
    session, path = store
    session.commit()
    new_teams.write_list(path, "run-1")
    assert _digest(path) == (
        "程序先认成接口 617 号，拿它的老比赛算：12-11 01:45 客场对弗赖堡这一场，"
        "开球一样、对手认得、主客没反、只有一种对法；踢完再对比分。"
    )
    # Another run's list says nothing about today.
    assert _digest(path, run="run-2") == "从未处置，待审查者核对。"

    # The provider's season page can stay unread for weeks after the match was played.
    _finish(session, "jc:900", (1, 2))
    session.commit()
    new_teams.write_list(path, "run-1")
    assert _digest(path).endswith("；踢完了，接口的比分还没记下来，先不能对。")
    _finish(session, "apif:900", (1, 2))
    session.get(Team, STORED).name = "Panathinaikos"
    session.get(Team, STORED).aliases = ["apif:希腊超:team:617"]
    session.commit()
    new_teams.write_list(path, "run-1")
    assert _digest(path) == (
        "程序认成接口 617 号（库里叫Panathinaikos）：12-11 01:45 客场对弗赖堡，"
        "踢完比分也一样（1:2），正式认下。"
    )

    session.get(Result, "apif:900").home_goals = 0
    session.commit()
    new_teams.write_list(path, "run-1")
    assert _digest(path) == (
        "程序不认接口 617 号（库里叫Panathinaikos）：12-11 01:45 客场对弗赖堡，踢完比分对不上"
        "（竞彩 1:2，接口 0:2），先前认过的也撤了，不拿它的老比赛算；Claude 去查。"
    )

    session.get(Match, "apif:900").kickoff_utc = KICKOFF + pd.Timedelta(hours=2)
    session.commit()
    new_teams.write_list(path, "run-1")
    assert _digest(path) == ("程序没认上（接口那边没有对得上的一场），先当没有老比赛的队算。")


def test_digest_also_names_recognised_teams_outside_the_queue(store):
    session, path = store
    session.commit()
    new_teams.write_list(path, "run-1")

    def lines(**feed):
        return pending_name_lines(
            path.parent, dict(files={new_teams.LIST: ""}) | feed, "2026-12-12T00:00:00Z"
        )

    expected = [
        "不在待核名单上、程序认过的队 1 支。",
        "",
        "- 帕纳辛纳（欧协联）：程序先认成接口 617 号，拿它的老比赛算："
        "12-11 01:45 客场对弗赖堡这一场，"
        "开球一样、对手认得、主客没反、只有一种对法；踢完再对比分。",
        "",
    ]
    assert lines(run="run-1") == expected
    # A top-up after the collection changes the run of the feed only.
    collection = {key: dict(run_id="run-1") for key in ("apif", "jc")}
    assert lines(run="tail-1", collection=collection) == expected
    # A list that a later collection failed to rewrite is not today's.
    assert lines(run="tail-1", collection=dict(jc=dict(run_id="run-2"))) == []
    _finish(session, "jc:900", (1, 2))
    _finish(session, "apif:900", (0, 2))
    session.commit()
    new_teams.write_list(path, "run-1")
    assert "程序不认接口 617 号" in lines(run="run-1")[2]
    # Teams outside the queue were silent before. Only a use or a withdrawal needs a line.
    session.get(Match, "apif:900").kickoff_utc = KICKOFF + pd.Timedelta(hours=2)
    session.commit()
    new_teams.write_list(path, "run-1")
    assert lines(run="run-1") == []


@pytest.mark.parametrize("conclusion", ["duplicate", "unresolved"])
def test_a_reviewed_name_still_says_whose_history_was_used(store, conclusion):
    session, path = store
    session.commit()
    new_teams.write_list(path, "run-1")
    review = dict(conclusion=conclusion, recorded_utc="2026-12-10T00:00:00Z")
    line = _digest(path, review=review)
    assert line.startswith("处置结论") and "；程序先认成接口 617 号" in line
    # Nobody's history was used, so the conclusion stands alone, as before.
    session.get(Match, "apif:900").kickoff_utc = KICKOFF + pd.Timedelta(hours=2)
    session.commit()
    new_teams.write_list(path, "run-1")
    line = _digest(path, review=review)
    assert line.startswith("处置结论") and "程序" not in line


def test_a_name_waiting_in_two_competitions_is_explained_in_both(store):
    session, path = store
    session.commit()
    new_teams.write_list(path, "run-1")
    _digest(path)
    queue = "state/alias_candidates/jc.json"
    names = json.loads((path.parent / queue).read_text("utf-8"))
    (path.parent / queue).write_text(json.dumps(names | {"杯赛": names[CUP]}), "utf-8")
    feed = dict(run="run-1", files={queue: "", new_teams.LIST: ""})
    lines = pending_name_lines(path.parent, feed, "2026-12-12T00:00:00Z")
    assert ["程序先认成接口 617 号" in line for line in lines] == [False, False, True, True, False]


def test_two_new_teams_do_not_share_their_busy_days(store):
    session, _ = store
    session.add_all([Team(id=6, name="另一支", aliases=[]), Team(id=7, name="apif:team:700")])
    session.flush()
    _match(session, "jc:901", 6, OTHER)
    _match(session, "apif:901", 7, OTHER)
    # A match of the second club, one day before both new teams play.
    _match(session, "apif:902", 7, KNOWN, KICKOFF - DAY)
    session.commit()
    found = new_teams.recognise(session)
    assert (found[NEW].reason, found[NEW].borrowed_id) == (None, STORED)
    assert (found[6].reason, found[6].borrowed_id) == (new_teams.CLASHED, 7)


def test_a_second_row_of_the_same_match_is_not_another_match(store):
    session, _ = store
    _match(session, "c500:900", KNOWN, STORED)
    assert _judge(session).reason is None
    # Another opponent in the same minute is what a wrong number looks like.
    _match(session, "c500:901", STORED, OTHER)
    assert _judge(session).reason == new_teams.CLASHED


@pytest.mark.parametrize(
    ("home", "away", "hours"), [(STORED, KNOWN, 0), (KNOWN, STORED, 24), (KNOWN, STORED, -1)]
)
def test_the_same_two_teams_at_another_time_or_turned_round_still_count(store, home, away, hours):
    session, _ = store
    _match(session, "c500:900", home, away, KICKOFF + pd.Timedelta(hours=hours))
    assert _judge(session).reason == new_teams.CLASHED


def test_only_teams_without_a_number_or_a_history_are_judged(store):
    session, _ = store
    session.commit()
    assert set(new_teams.recognise(session)) == {NEW}
    # A national side is stored under its own name and has matches of its own.
    _match(session, "apif:950", NEW, OTHER, KICKOFF - 30 * DAY, score=(1, 0))
    session.commit()
    assert new_teams.recognise(session) == {}


def test_forecast_says_whose_history_it_used(store):
    session, path = store
    session.commit()
    corpus = load_corpus(path, new_teams=True)
    row = dict(match_id="jc:900", home_id=KNOWN, away_id=STORED)
    evidence = corpus.new_team_matches["jc:900"]
    assert evidence == [
        dict(
            side="away",
            provider="apif",
            number="617",
            team_id=NEW,
            borrowed_team_id=STORED,
            witness=["jc:900", "apif:900"],
            confirmed=False,
        )
    ]
    assert new_teams.valid_evidence(evidence, row)
    for change in (
        dict(borrowed_team_id=NEW),
        dict(number="0"),
        dict(side="home"),
        dict(witness=["apif:900", "jc:900"]),
        dict(confirmed=None),
    ):
        assert not new_teams.valid_evidence([{**evidence[0], **change}], row)
    assert not new_teams.valid_evidence(evidence * 2, row)
    assert not new_teams.valid_evidence([], row)


@pytest.mark.parametrize("absences", ["none", "unreadable", "fitted"])
def test_the_daily_forecast_reads_it_and_says_so(daily_database, monkeypatch, request, absences):
    """The second attempt, without absences, must know the new team as well."""
    engine = create_engine(f"sqlite:///{daily_database}")
    with Session(engine) as session, session.begin():
        first = session.get(Match, FIRST_MATCH)
        home, club = (session.scalar(select(Team).where(Team.name == name)) for name in "AD")
        home.aliases, club.aliases = ["apif:英超:team:1"], ["apif:英超:team:4"]
        _match(session, "apif:900", home.id, club.id, first.kickoff_utc, league=first.league)
        new, club = first.away_team_id, club.id
    engine.dispose()
    inputs, rosters = technical.read_technical_inputs(daily_database), {}
    if absences == "fitted":
        inputs = request.getfixturevalue("injected_roster_counts")
        rosters = {BATCH["batch_id"]: _frozen_roster()}
    elif absences == "unreadable":
        load = daily.load_corpus

        def without_absences(database, *, with_absences=False, **options):
            if with_absences:
                raise OSError("离线名单凭证不可读")
            return load(database, **options)

        monkeypatch.setattr(daily, "load_corpus", without_absences)
    document = _build(daily_database, inputs, rosters)
    rows = {row["match_id"]: row for row in document["predictions"]}
    row = rows.pop(FIRST_MATCH)
    assert row["away_id"] == club and row["training_matches"]["away"] > 0
    assert row["uses_league_prior"] == {"home": False, "away": False}
    (said,) = row["new_team"]
    assert (said["team_id"], said["borrowed_team_id"], said["number"]) == (new, club, "4")
    assert not any("new_team" in other for other in rows.values())
    assert daily.validate_attachment(document, BATCH, RUN) == document
    variants = {row["match_id"]: row for row in document["absence_variant"]["predictions"]}
    assert bool(variants) == (absences == "fitted")
    if variants:
        assert variants[FIRST_MATCH]["new_team"] == [said]
        variants[FIRST_MATCH]["new_team"] = [{**said, "confirmed": True}]
    else:
        said["borrowed_team_id"] = new
    with pytest.raises(ValueError):
        daily.validate_attachment(document, BATCH, RUN)


def test_only_the_daily_forecast_and_the_health_check_ask_for_it():
    """The exam knows every approved name already. Its questions must not move."""
    folder = Path(new_teams.__file__).parent
    users = {
        path.name for path in folder.glob("*.py") if "new_teams=True" in path.read_text("utf-8")
    }
    assert users == {"daily.py", "t164_daily.py", "health_check.py"}


def test_witness_already_linked_elsewhere_is_left_alone(store):
    session, path = store
    _finish(session, "jc:900", (1, 2))
    _finish(session, "apif:900", (1, 2))
    found = {NEW: _judge(session)}
    fixtures = load_corpus(path)._fixtures
    assert new_teams.proven_pairs(found, fixtures, []) == [("jc:900", "apif:900", None)]
    assert new_teams.proven_pairs(found, fixtures, [("fd:1", "apif:900", None)]) == []
    fixtures["jc:900"]["league"] = "杯赛"
    assert new_teams.proven_pairs(found, fixtures, []) == []
    withdrawn = {NEW: replace(found[NEW], reason=new_teams.SCORE)}
    assert new_teams.proven_pairs(withdrawn, fixtures, []) == []


def test_archive_round_trip_keeps_the_three_lists_and_old_snapshots_clear_them(store):
    from datetime import date

    from zucai.cloud_feeds import export_feeds, restore_feeds

    session, path = store
    session.commit()
    original = hashlib.sha256(path.read_bytes()).hexdigest()
    old = path.parent / "old"
    export_feeds(path, old, date(2026, 12, 10), "previous")
    files = [new_teams.LIST]
    for provider in new_teams.PROVIDERS:
        audit_unattached_scores(path.parent / "state/audit", provider, *_page(1, 2), "sha")
        files.append(new_teams.SCORES.format(provider))
    new_teams.write_list(path, "now")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == original
    current = path.parent / "current"
    export_feeds(path, current, date(2026, 12, 10), "now")
    restored = path.parent / "restored/data.db"
    meta = restore_feeds(current, restored)
    for name in files:
        raw = (path.parent / name).read_bytes()
        assert meta["files"][name] == hashlib.sha256(raw).hexdigest()
        assert (restored.parent / name).read_bytes() == raw
    restore_feeds(old, restored)
    assert all(not (restored.parent / name).exists() for name in files)


def test_a_bad_score_file_is_not_overwritten_or_fatal(tmp_path, caplog):
    path = tmp_path / "fdorg_unattached_scores.csv"
    path.write_bytes(b"unexpected\n")
    audit_unattached_scores(tmp_path, "fdorg", *_page(2, 0), "new")
    assert path.read_bytes() == b"unexpected\n"
    assert "fdorg" in caplog.text


def test_an_exclusion_for_the_opponents_merge_does_not_veto_the_new_number(store, monkeypatch):
    """As with 磐田喜悦 280 and 大宫松鼠 313, the exclusion belongs to just one side."""
    session, _ = store
    exclusion = Exclusion(CUP, "160", "临时身份不并队", frozenset({"apif:900"}))
    monkeypatch.setattr(new_teams, "load_exclusions", lambda: {(CUP, "160"): exclusion})
    assert _judge(session).borrowed_id == STORED


def test_fdorg_has_its_own_number_and_apif_takes_priority(store):
    session, path = store
    session.get(Team, KNOWN).aliases = ["fdorg:德甲:team:515"]
    session.add(Team(id=FORMAL, name="另一队", aliases=["fdorg:希腊超:team:281"]))
    session.flush()
    _match(session, "fdorg:900", KNOWN, FORMAL)
    assert _judge(session).borrowed_id == FORMAL
    _finish(session, "jc:900", (1, 0))
    session.commit()
    audit_unattached_scores(path.parent / "state/audit", "fdorg", *_page(1, 0), "sha")
    team = load_corpus(path, new_teams=True).new_teams[NEW]
    assert (team.provider, team.number, team.confirmed) == ("fdorg", "281", True)
    session.get(Team, KNOWN).aliases = ["fdorg:德甲:team:515", f"apif:{CUP}:team:160"]
    assert _judge(session).borrowed_id == STORED


def test_confirmed_evidence_names_the_match_that_confirmed_it(store):
    session, path = store
    _match(session, "jc:901", KNOWN, NEW, KICKOFF + 7 * DAY, score=(1, 1))
    _match(session, "apif:901", KNOWN, STORED, KICKOFF + 7 * DAY, score=(1, 1))
    session.commit()
    corpus = load_corpus(path, new_teams=True)
    (evidence,) = corpus.new_team_matches["jc:900"]
    assert evidence["confirmed"] and evidence["witness"] == ["jc:901", "apif:901"]


def test_archive_rejects_malformed_witness_and_boolean_ids(store):
    session, path = store
    session.commit()
    (evidence,) = load_corpus(path, new_teams=True).new_team_matches["jc:900"]
    row = dict(match_id="jc:900", home_id=STORED, away_id=KNOWN)
    for change in (
        dict(borrowed_team_id=True),
        dict(team_id=-1),
        dict(witness=["jc", "apif"]),
        dict(witness=["jc:", "apif:"]),
    ):
        assert not new_teams.valid_evidence(
            [{**evidence, "borrowed_team_id": KNOWN, **change}], row
        )


def test_more_lottery_fixtures_do_not_repeat_the_provider_scan(store):
    from sqlalchemy import event

    session, _ = store
    for week in range(1, 10):
        _match(session, f"jc:{900 + week}", KNOWN, NEW, KICKOFF + week * 7 * DAY)
    session.commit()
    reads = []

    def on_read(conn, cursor, statement, parameters, context, executemany):
        if "matches.source IN" in statement:
            reads.append(statement)

    event.listen(session.get_bind(), "before_cursor_execute", on_read)
    try:
        assert new_teams.recognise(session)[NEW].borrowed_id == STORED
    finally:
        event.remove(session.get_bind(), "before_cursor_execute", on_read)
    assert len(reads) == 1
