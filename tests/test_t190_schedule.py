"""Paused schedule writes, team evidence, backup reconciliation and coverage."""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import responses
from sqlalchemy import select

from test_jc_catalog import FIXTURE, capture_at
from zucai import cloud_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.forecast_coverage import build_coverage, coverage_summary, read_coverage
from zucai.jc_fixture_backup import collect_backup, officially_excluded
from zucai.models import Match, Odds, Team
from zucai.sources.c500 import C500JcRoot
from zucai.sources.sporttery import API, SportteryCalculator, fetch_schedule, utc_stamp

FIX = Path(__file__).parents[1] / "data/fixtures/t36_odds/closed_real_trimmed.json"
AT = datetime.fromisoformat("2026-11-06T15:26:05.030882Z")
URL = API + "getMatchCalculatorV1.qry"
KEY = "jc:2042556"
KICKOFF = "2026-11-06T17:30:00.000000Z"


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db = tmp_path / "seed.db"
    monkeypatch.setenv("ZUCAI_DB", str(db))
    engine = get_engine(db)
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all(
            [
                Team(id=1, name="不伦瑞克", aliases=[]),
                Team(id=2, name="科特布斯", aliases=[]),
                Team(id=3, name="哈马比", aliases=[]),
            ]
        )
    queue = tmp_path / "state/alias_candidates/jc.json"
    queue.parent.mkdir(parents=True)
    queue.write_bytes(b"{}\n")
    yield engine, db, queue
    engine.dispose()


def _fetch(body, *, proofs=None):
    meta = {}
    with responses.RequestsMock() as http:
        http.get(URL, json=body)
        result = fetch_schedule(metadata=meta, backup_fixtures=proofs, run_id="offline")
    return result, meta


def _body(*, selling=False):
    body = json.loads(FIX.read_bytes())
    if selling:
        offered = json.loads(FIXTURE.read_bytes())["value"]["matchInfoList"][0]["subMatchList"][0]
        for row in body["value"]["matchInfoList"][0]["subMatchList"]:
            row.update(sellStatus=1, poolList=offered["poolList"], had=offered["had"])
    return body


def _coverage(session, feed, at, batches=()):
    return build_coverage(
        session,
        run_id="t190",
        as_of=at,
        generated=at,
        catalog=feed.catalog,
        skipped=feed.skipped,
        schedule={},
        batches=batches,
        configured_leagues={"德乙", "瑞超"},
    )


def test_paused_then_sold_does_not_create_aliases_or_prices_early(seeded, monkeypatch):
    engine, db, queue = seeded
    with monkeypatch.context() as first:
        capture_at(first, AT)
        body = _body()
        body["value"]["matchInfoList"][0]["subMatchList"][0]["homeTeamAbbName"] = "不伦瑞克队"
        result, meta = _fetch(body)
    assert result == (1, 0)
    assert meta["paused_rows"] == 2 and meta["paused_saved"] == 1
    assert meta["paused_skipped"] == {"unknown_team": 1}
    assert queue.read_bytes() == b"{}\n"
    assert not (db.parent / "state/jc_national_other_names.json").exists()
    with session_scope(engine) as session:
        assert [(t.name, t.aliases) for t in session.scalars(select(Team).order_by(Team.id))] == [
            ("不伦瑞克", []),
            ("科特布斯", []),
            ("哈马比", []),
        ]
        match = session.scalars(select(Match)).one()
        assert (match.match_id, match.source, match.status) == (KEY, "jc", "scheduled")
        assert (match.league, match.home_team_id, match.away_team_id) == ("德乙", 1, 2)
        assert (match.jc_num, match.kickoff_utc) == ("周五002", KICKOFF)
        assert session.scalar(select(Odds)) is None
    capture_at(monkeypatch, AT + timedelta(minutes=5))
    assert _fetch(_body(selling=True))[0] == (2, 6)
    with session_scope(engine) as session:
        assert set(session.scalars(select(Match.match_id))) == {KEY, "jc:2042557"}
        assert len(list(session.scalars(select(Odds).where(Odds.match_id == KEY)))) == 3
    assert "埃夫斯堡" in json.loads(queue.read_bytes())["瑞超"]


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"homeTeamAbbName": "科特布斯"}, "same_team"),
        ({"homeTeamAbbName": "共用简称"}, "identity_error"),
        ({"matchTime": "00:01:00", "matchDate": "2026-11-06"}, "already_started"),
        ({"matchStatus": "Stopped"}, None),
        ({"sellStatus": 0}, None),
        ({"sellStatus": 3}, None),
    ],
)
def test_unsafe_rows_never_create_teams_or_matches(seeded, monkeypatch, change, reason):
    engine, _, queue = seeded
    with session_scope(engine) as session:
        for team in session.scalars(select(Team)):
            team.aliases.append("共用简称")
    capture_at(monkeypatch, AT)
    body = _body()
    rows = body["value"]["matchInfoList"][0]["subMatchList"]
    rows.pop()
    rows[0].update(change)
    result, meta = _fetch(body)
    assert result == (0, 0)
    assert meta["paused_skipped"] == ({reason: 1} if reason else {})
    assert meta["paused_rows"] == int(bool(reason))
    assert queue.read_bytes() == b"{}\n"
    with session_scope(engine) as session:
        assert session.scalar(select(Match)) is None


def _prior(session):
    session.add(
        Match(
            match_id=KEY,
            source="jc",
            status="scheduled",
            home_team_id=3,
            away_team_id=2,
            kickoff_utc=KICKOFF,
            league="德乙",
            jc_num="周五002",
        )
    )


def test_national_approved_alias_and_alternative_do_not_record_use(seeded, monkeypatch):
    engine, db, queue = seeded
    with session_scope(engine) as session:
        session.get(Team, 1).name = "阿尔巴尼亚"
    monkeypatch.setattr(
        "zucai.sources.sporttery_aliases._national_other_names",
        lambda session: {"备用客队": "科特布斯"},
    )
    body = _body()
    rows = body["value"]["matchInfoList"][0]["subMatchList"]
    rows.pop()
    rows[0].update(leagueAbbName="欧国联", homeTeamAbbName="阿尔巴尼", awayTeamAbbName="备用客队")
    capture_at(monkeypatch, AT)
    assert _fetch(body)[0] == (1, 0)
    assert queue.read_bytes() == b"{}\n"
    assert not (db.parent / "state/jc_national_other_names.json").exists()
    with session_scope(engine) as session:
        assert session.get(Match, KEY).home_team_id == 1
        assert session.get(Team, 1).aliases == session.get(Team, 2).aliases == []


def test_identity_mismatch_is_counted_when_paused_and_named_when_offered(seeded, monkeypatch):
    engine, _, _ = seeded
    with session_scope(engine) as session:
        _prior(session)
    with monkeypatch.context() as first:
        capture_at(first, AT)
        _, meta = _fetch(_body())
    assert meta["paused_skipped"] == {"identity_mismatch": 1, "unknown_team": 1}
    capture_at(monkeypatch, AT + timedelta(minutes=5))
    (saved, _), meta = _fetch(_body(selling=True))
    assert saved == 1, "The other offered match is kept"
    (lost,) = meta["schedule_rejected"]
    assert lost["match_id"] == KEY and lost["reason"].endswith("在售场次与原有主客队身份不符")
    with session_scope(engine) as session:
        assert session.get(Match, KEY).home_team_id == 3


@pytest.mark.parametrize("known", [True, False])
def test_official_pause_reconciles_only_identified_backup(seeded, monkeypatch, known):
    engine, _, _ = seeded
    with session_scope(engine) as session:
        _prior(session)
    proof = dict(
        observed_utc=utc_stamp(AT - timedelta(hours=1)),
        kickoff_utc=KICKOFF,
        home_team_id=3,
        away_team_id=2,
        league="德乙",
        jc_num="周五002",
        raw_sha256="a" * 64,
        sale_status="未核实",
    )
    capture_at(monkeypatch, AT)
    body = _body()
    if not known:
        body["value"]["matchInfoList"][0]["subMatchList"][0]["homeTeamAbbName"] = "未知"
    _, meta = _fetch(body, proofs={KEY: proof})
    (event,) = meta["backup_reconciliations"]["events"]
    assert event["changes"]["sale_status"]["official"] == "Selling/2"
    assert event["retained"] is known
    state = {"reconciled": [event]}
    assert officially_excluded(state, [], AT.isoformat(), AT) == (set() if known else {KEY})
    with session_scope(engine) as session:
        assert session.get(Match, KEY).home_team_id == (1 if known else 3)


def test_sync_passes_paused_counts_to_collection_without_an_extra_request(seeded, monkeypatch):
    _, db, _ = seeded
    capture_at(monkeypatch, AT)
    monkeypatch.setattr(cloud_feeds, "fetch_results", lambda *args, **kwargs: None)
    monkeypatch.setattr(cloud_feeds.time, "sleep", lambda _: None)
    with responses.RequestsMock() as http:
        http.get(URL, body=FIX.read_bytes())
        jc, _ = cloud_feeds.collect_jc(db, {"through_beijing": "2026-11-05"}, AT.date(), 3)
        collect_backup(db, jc, C500JcRoot(), at=AT)
        assert len(http.calls) == 1
    assert jc["paused_rows"] == 2 and jc["paused_saved"] == 1
    assert jc["paused_skipped"] == {"unknown_team": 1}
    assert "_backup_reconciliations" not in jc


def test_previous_sale_day_uses_earlier_publication_only_if_kickoff_passed_during_run(seeded):
    engine, _, _ = seeded
    feed = SportteryCalculator()
    feed.parse(FIX.read_bytes(), captured=AT)
    listing = next(row for row in feed.catalog if row["match_id"] == KEY)
    cutoff = AT + timedelta(hours=1)
    kickoff = datetime.fromisoformat(KICKOFF)
    before = kickoff - timedelta(seconds=1)
    prediction = dict(
        listing,
        source="jc",
        model_name="dixon-coles",
        status="predicted",
        model_probabilities={"h": 0.4, "d": 0.3, "a": 0.3},
    )
    prior = dict(
        prediction,
        mode="prematch",
        as_of_utc=AT.isoformat(),
        generated_utc=AT.isoformat(),
        published_utc=AT.isoformat(),
    )
    excluded = dict(prediction, status="excluded", reason="计算结束时已开赛")

    def coverage(generated, previous=(), current=excluded):
        return build_coverage(
            session,
            run_id="t235",
            as_of=cutoff,
            generated=generated,
            catalog=[listing],
            skipped=feed.skipped,
            schedule={},
            batches=[
                dict(
                    as_of_utc=cutoff.isoformat(),
                    generated_utc=generated.isoformat(),
                    mode="prematch",
                    predictions=[current] if current else [],
                )
            ],
            configured_leagues={"德乙"},
            previous_rows=previous,
        )

    with session_scope(engine) as session:
        _prior(session)
        session.flush()
        session.get(Match, KEY).home_team_id = 1
        session.flush()
        assert not coverage(before, current=prediction)["gaps"]
        assert coverage(before, [prior], current=None)["gaps"][0]["match_id"] == KEY
        missing = coverage(kickoff)
        assert missing["jc_previous"]["2026-11-06"][0]["reason"] == "计算结束时已开赛"
        for change in (
            {"mode": "replay"},
            {"home": "另一队"},
            {"published_utc": KICKOFF},
            {"formal_model": "goal-pricing", "formal_model_version": "t148-v1"},
        ):
            assert coverage(kickoff, [{**prior, **change}]) == missing
        del missing["jc_previous"]
        missing["gaps"] = []
        assert coverage(kickoff, [prior]) == missing
        later = coverage(kickoff + timedelta(minutes=1), [prior])
        assert not later["gaps"] and "jc_previous" not in later and not any(later["jc"].values())


def test_previous_day_gaps_only_until_kickoff_and_not_when_predicted(seeded, tmp_path):
    engine, _, _ = seeded
    feed = SportteryCalculator()
    assert not feed.parse(FIX.read_bytes(), captured=AT)
    after_midnight = AT + timedelta(hours=1)
    with session_scope(engine) as session:
        missing = _coverage(session, feed, after_midnight)
        one, two = missing["gaps"]
        assert one["reason"] == "竞彩还没开卖、两队都认得，却没存进库，待查"
        assert one["action"] == "采集维护人核对竞彩入库"
        assert "客队『埃夫斯堡』还没对应到库内球队" in two["reason"]
        assert all(r["group"] == "2026-11-06" for r in missing["gaps"])
        assert not any(missing["jc"].values())
        assert "竞彩今日：正式预测 0/0" in coverage_summary(missing)
        (tmp_path / "coverage.json").write_text(json.dumps(missing))
        run = dict(
            coverage_path="coverage.json", run_id="t190", generated_utc=missing["generated_utc"]
        )
        assert read_coverage(tmp_path, run) == missing
        assert not _coverage(session, feed, AT + timedelta(hours=3))["gaps"]
        _prior(session)
        session.flush()
        session.get(Match, KEY).home_team_id = 1
        session.flush()
        row = dict(
            feed.catalog[0],
            source="jc",
            model_name="dixon-coles",
            status="predicted",
            model_probabilities={"h": 0.4, "d": 0.3, "a": 0.3},
        )
        batch = dict(
            as_of_utc=after_midnight.isoformat(),
            generated_utc=after_midnight.isoformat(),
            mode="prematch",
            predictions=[row],
        )
        current = _coverage(session, feed, after_midnight, [batch])
        assert [r["match_id"] for r in current["gaps"]] == ["jc:2042557"]
