"""Offline acceptance of exact national spellings and their first-batch notices."""

import csv
import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
import responses
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from test_t54_jc_aliases import CAPTURED, SEEN, candidate_file, result, schedule, schedule_body
from test_t54_jc_aliases import database as database
from test_t156_national_identity import approvals as approvals
from zucai import nations
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.daily_digest import generate
from zucai.db import session_scope
from zucai.models import Match, Team
from zucai.sources.base import RawStore
from zucai.sources.results import ResultRowsRejected, SportteryResults, fetch_results
from zucai.sources.sporttery import API, fetch_schedule, save_schedule
from zucai.sources.sporttery_aliases import JC_OTHER_NAME_USES, candidate_transaction

OTHER = "样本甲共和国"
TEAM_ID = 990101
RUN = "160001-1"
LATER = "160002-1"
NOTICE = f"竞彩写作『{OTHER}』，按已批准的对照记在『样本甲国』名下"


def test_approval_without_optional_field_retains_original_bytes(approvals):
    encode = lambda row: json.dumps(row, ensure_ascii=False).encode()  # noqa: E731
    accepted, held = nations.senior_approval_records()
    assert not held
    assert [encode(row) for row in accepted.values()] == [encode(row) for row in approvals]

    approvals[0]["other_jc_names"] = [f" {OTHER} "]
    accepted, held = nations.senior_approval_records()
    assert not held
    assert accepted[str(TEAM_ID)]["other_jc_names"] == [OTHER]
    assert encode(accepted["990102"]) == encode(approvals[1])


@pytest.mark.parametrize(
    ("values", "reason"),
    [
        ("样本甲共和国", "必须是中文队名数组"),
        (["样本甲国"], "与本条规范名相同"),
        ([OTHER, f" {OTHER} "], "备用写法重复"),
        (["apif:样本甲国"], "来源前缀"),
        (["FD:样本甲国"], "来源前缀"),
        (["fdorg:样本甲国"], "来源前缀"),
        (["jc:样本甲国"], "来源前缀"),
        (["阿尔巴尼亚"], "欧洲表规范名冲突"),
        (["  "], "非空中文队名"),
        (["Sample Alpha"], "非空中文队名"),
        ([12], "非空中文队名"),
    ],
)
def test_invalid_optional_name_holds_entire_approval(approvals, values, reason):
    approvals[0]["other_jc_names"] = values
    accepted, held = nations.senior_approval_records()
    assert set(accepted) == {"990102"}
    assert reason in held[str(TEAM_ID)]


@pytest.mark.parametrize("collision", ["canonical", "alternate"])
def test_shared_jc_spelling_holds_both_entries(approvals, collision):
    name = approvals[1]["canonical"] if collision == "canonical" else OTHER
    approvals[0]["other_jc_names"] = [name]
    if collision == "alternate":
        approvals[1]["other_jc_names"] = [f" {name} "]
    accepted, held = nations.senior_approval_records()
    assert not accepted
    assert set(held) == {"990101", "990102"}
    assert all(name in reason and "多个批准条目" in reason for reason in held.values())


@pytest.fixture
def national_teams(database, approvals):
    approvals[0]["other_jc_names"] = [OTHER]
    with session_scope(database) as session:
        session.add(Team(id=TEAM_ID, name=approvals[0]["canonical"], aliases=[]))
    return database


def _assert_only_empty_opponent_pending(database):
    # The approved spelling still needs no review. The synthetic opponent has
    # no earlier matches, so T237-4 requires a separate notice for it.
    pending = json.loads(candidate_file(database).read_bytes())
    assert set(pending) == {"国际赛"}
    assert set(pending["国际赛"]) == {"芬兰"}
    opponent = pending["国际赛"]["芬兰"]
    assert opponent["team_id"] == 1148 and opponent["status"] == "pending"
    assert [(r["match_id"], r["side"]) for r in opponent["evidence"]] == [("jc:2042694", "away")]


def _schedule_response():
    body = schedule_body(OTHER)
    body["value"]["matchInfoList"][0]["subMatchList"][0]["leagueAbbName"] = "国际赛"
    return body


def test_sale_uses_existing_row_preserves_raw_name_and_notifies_only_first_batch(
    national_teams, monkeypatch, tmp_path
):
    database = Path(national_teams.url.database)
    archive = tmp_path / "archive"
    capture = CAPTURED
    save = RawStore.save_response
    monkeypatch.setattr(
        RawStore, "save_response", lambda self, *a: save(self, *a, captured_at=capture)
    )
    with responses.RequestsMock() as api:
        api.get(API + "getMatchCalculatorV1.qry", json=_schedule_response())
        assert fetch_schedule(run_id=RUN)[0] == 1
        assert fetch_schedule(run_id=RUN)[0] == 1
        with session_scope(national_teams) as session:
            assert session.get(Match, "jc:2042694").home_team_id == TEAM_ID
            assert session.get(Team, TEAM_ID).aliases == []
            assert len(session.scalars(select(Team)).all()) == 3
        _assert_only_empty_opponent_pending(national_teams)
        catalog = database.parent / "state/audit/jc_catalog/2026-11.csv"
        with catalog.open(encoding="utf-8", newline="") as stream:
            assert [row["home"] for row in csv.DictReader(stream)] == [OTHER]
        first = (database.parent / JC_OTHER_NAME_USES).read_bytes()
        export_feeds(database, archive, CAPTURED.date(), RUN)
        rendered = generate(archive, tmp_path / "daily", now=CAPTURED, run_id=RUN).read_text()
        assert rendered.count(NOTICE) == 1
        assert "竞彩待核新队名 1 个。" in rendered
        assert [line.split("，")[0] for line in rendered.splitlines() if "首次比赛" in line] == [
            "- 芬兰（国际赛）"
        ]

        restored = tmp_path / "next" / "feeds.db"
        restore_feeds(archive, restored)
        monkeypatch.setenv("ZUCAI_DB", str(restored))
        capture += timedelta(hours=1)
        assert fetch_schedule(run_id=LATER)[0] == 1
        assert (restored.parent / JC_OTHER_NAME_USES).read_bytes() == first
        export_feeds(restored, archive, capture.date(), LATER)
        rendered = generate(archive, tmp_path / "daily", now=capture, run_id=LATER).read_text()
        assert NOTICE not in rendered


@pytest.mark.parametrize("league", ["英超", "足总杯", "亚青赛", "女足世界杯"])
def test_alternate_name_is_not_reused_outside_senior_mens_competitions(national_teams, league):
    game = schedule(home=OTHER, league=league)
    candidates, uses = [], []
    with session_scope(national_teams) as session:
        save_schedule(session, [game], CAPTURED, alias_candidates=candidates, other_name_uses=uses)
        club_id = session.get(Match, game.match_id).home_team_id
        assert club_id != TEAM_ID
        assert session.get(Team, club_id).name == OTHER
    assert candidates[0]["team_id"] == club_id
    assert not uses


def test_missing_canonical_row_is_created_and_first_use_is_saved(database, approvals):
    approvals[0]["other_jc_names"] = [OTHER]
    fixture = schedule(home=OTHER, league="国际赛")
    canonical = approvals[0]["canonical"]
    with candidate_transaction(database, run_id=RUN) as (session, candidates, uses):
        assert save_schedule(
            session, [fixture], CAPTURED, alias_candidates=candidates, other_name_uses=uses
        ) == (1, 0)
    with session_scope(database) as session:
        team_id = session.get(Match, fixture.match_id).home_team_id
        team = session.get(Team, team_id)
        assert (team.name, team.aliases) == (canonical, [])
        assert {team.name for team in session.scalars(select(Team))} == {
            "阿尔巴尼亚",
            "芬兰",
            canonical,
        }
    path = Path(database.url.database).parent / JC_OTHER_NAME_USES
    assert json.loads(path.read_bytes()) == {
        canonical: {OTHER: {"run_id": RUN, "captured_utc": CAPTURED.isoformat()}}
    }
    _assert_only_empty_opponent_pending(database)

    with session_scope(database) as session:
        assert save_schedule(session, [replace(fixture, home=canonical)], CAPTURED) == (1, 0)
        assert session.get(Match, fixture.match_id).home_team_id == team_id
        assert len(session.scalars(select(Team)).all()) == 3


def test_schedule_batch_keeps_other_matches_when_alternate_creates_canonical_row(
    database, approvals
):
    approvals[0]["other_jc_names"] = [OTHER]
    first = replace(schedule(home="阿尔巴尼亚", match_id="jc:2042693"), jc_num="周四002")
    alternate = schedule(home=OTHER, league="国际赛")
    last = replace(
        schedule(home="芬兰", match_id="jc:2042695"), away="阿尔巴尼亚", jc_num="周四004"
    )
    with candidate_transaction(database, run_id=RUN) as (session, candidates, uses):
        assert save_schedule(
            session,
            [first, alternate, last],
            CAPTURED,
            alias_candidates=candidates,
            other_name_uses=uses,
        ) == (3, 0)
    with session_scope(database) as session:
        assert {
            fixture.match_id: (fixture.home_team_id, fixture.away_team_id)
            for fixture in session.scalars(select(Match))
            if fixture.match_id != alternate.match_id
        } == {first.match_id: (1149, 1148), last.match_id: (1148, 1149)}
        new_match = session.get(Match, alternate.match_id)
        assert session.get(Team, new_match.home_team_id).name == approvals[0]["canonical"]
        assert new_match.away_team_id == 1148


def test_results_keep_only_successful_alternate_uses(national_teams, monkeypatch):
    item = replace(result(home=OTHER), league="国际赛")
    rows = [(replace(item, away=OTHER), SEEN)]
    monkeypatch.setattr(SportteryResults, "day_results", lambda self, day: rows)
    path = Path(national_teams.url.database).parent / JC_OTHER_NAME_USES
    with pytest.raises(ResultRowsRejected):
        fetch_results(item.play_date, item.play_date, run_id=RUN)
    assert not path.exists()

    rows[:] = [(item, SEEN)]
    fetch_results(item.play_date, item.play_date, run_id=LATER)
    assert json.loads(path.read_bytes())["样本甲国"][OTHER]["run_id"] == LATER
    _assert_only_empty_opponent_pending(national_teams)
    with session_scope(national_teams) as session:
        assert session.get(Match, item.match_id).home_team_id == TEAM_ID


def test_failed_commit_rolls_back_first_use(national_teams, monkeypatch):
    save = RawStore.save_response
    monkeypatch.setattr(
        RawStore, "save_response", lambda self, *a: save(self, *a, captured_at=CAPTURED)
    )

    def fail_commit(_session):
        raise OSError("offline commit failure")

    event.listen(Session, "before_commit", fail_commit)
    try:
        with responses.RequestsMock() as api:
            api.get(API + "getMatchCalculatorV1.qry", json=_schedule_response())
            with pytest.raises(OSError, match="offline commit failure"):
                fetch_schedule(run_id=RUN)
    finally:
        event.remove(Session, "before_commit", fail_commit)
    assert not (Path(national_teams.url.database).parent / JC_OTHER_NAME_USES).exists()
    with session_scope(national_teams) as session:
        assert session.get(Match, "jc:2042694") is None
