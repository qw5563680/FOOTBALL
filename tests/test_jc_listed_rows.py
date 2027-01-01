"""A listed match that cannot be stored costs itself, never the page it stands on."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
import responses
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from zucai import cloud_feeds
from zucai.db import get_engine, init_db, session_scope, upsert_match
from zucai.digest_views import header_lines
from zucai.models import Match, MatchKickoffMove, Odds, Team
from zucai.sources import sporttery
from zucai.sources.base import RawStore
from zucai.sources.sporttery_aliases import JC_OTHER_NAME_USES

PAGE = Path(__file__).parents[1] / "data/fixtures/t39/jc_catalog_12.json"
CAPTURED = datetime(2026, 11, 4, 3, 30, tzinfo=UTC)
BAD = "jc:3900005"
KICKOFF = datetime(2026, 11, 4, 19, tzinfo=UTC)
RUN = "765432100-1"


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "data/zucai.db"
    monkeypatch.setenv("ZUCAI_DB", str(path))
    save = RawStore.save_response
    monkeypatch.setattr(
        RawStore, "save_response", lambda self, *args: save(self, *args, captured_at=CAPTURED)
    )
    monkeypatch.setattr(cloud_feeds, "fetch_results", lambda *args, **kwargs: None)
    engine = get_engine(path)
    init_db(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def fetch():
    def run(body=None, **options):
        metadata = {}
        with responses.RequestsMock() as api:
            api.get(
                sporttery.API + "getMatchCalculatorV1.qry",
                body=PAGE.read_bytes() if body is None else json.dumps(body).encode(),
            )
            return sporttery.fetch_schedule(metadata=metadata, **options), metadata

    return run


def store(session, home, away, *, kickoff=KICKOFF):
    teams = Team(name=home, aliases=[]), Team(name=away, aliases=[])
    session.add_all(teams)
    session.flush()
    upsert_match(
        session,
        writer="test_schedule",
        captured_utc="2026-11-04T00:00:00Z",
        match_id=BAD,
        source="jc",
        league="合成测试联赛",
        home_team_id=teams[0].id,
        away_team_id=teams[1].id,
        kickoff_utc=kickoff,
        jc_num="周三005",
        status="scheduled",
    )


def spoil(engine, monkeypatch, kind):
    """Make the fifth listed match of the page impossible to store in one particular way."""
    if kind == "two_owners":
        approved = {"合成测试联赛": {"样本主队005": {"status": "approved", "canonical": "甲城"}}}
        monkeypatch.setattr(sporttery, "load_aliases", lambda: approved)
        with session_scope(engine) as session:
            session.add_all([Team(name="甲城", aliases=[]), Team(name="乙城", aliases=["甲城"])])
        return "竞彩规范队名存在多个既有身份：甲城"
    if kind == "other_teams":
        with session_scope(engine) as session:
            store(session, "别的主队", "别的客队")
        return f"{BAD} 在售场次与原有主客队身份不符"
    if kind == "two_prices":
        with session_scope(engine) as session:
            store(session, "样本主队005", "样本客队005")
            for choice, price in (("H", 1.5), ("D", 4.0), ("A", 6.0)):
                session.add(
                    Odds(
                        match_id=BAD,
                        pool="had",
                        line=0,
                        selection=choice,
                        price=price,
                        snapshot_utc=CAPTURED,
                    )
                )
        return f"{BAD} 同一时刻出现互相矛盾的报价"
    upsert = sporttery.upsert_match

    def refuse(session, **values):
        upsert(session, **values)
        if values["match_id"] == BAD:
            raise IntegrityError("INSERT INTO matches", {}, Exception("UNIQUE constraint"))

    monkeypatch.setattr(sporttery, "upsert_match", refuse)
    return "IntegrityError"


def counts(engine):
    with session_scope(engine) as session:
        prices = dict(
            session.execute(select(Odds.match_id, func.count()).group_by(Odds.match_id)).all()
        )
        return set(session.scalars(select(Match.match_id))), prices


@pytest.mark.parametrize("kind", ["two_owners", "other_teams", "two_prices", "constraint"])
def test_one_bad_listed_match_costs_only_itself(database, monkeypatch, fetch, kind):
    reason = spoil(database, monkeypatch, kind)
    matches, prices = counts(database)

    (saved, quotes), metadata = fetch(run_id=RUN)

    assert (saved, quotes) == (9, 27)
    assert metadata["schedule_rejected"] == [
        {
            "match_id": BAD,
            "jc_num": "周三005",
            "league": "合成测试联赛",
            "home": "样本主队005",
            "away": "样本客队005",
            "kickoff_utc": "2026-11-04T19:00:00.000000Z",
            "reason": reason,
        }
    ]
    after, priced = counts(database)
    assert len(after - {BAD}) == 9 and (BAD in after) == (BAD in matches)
    assert priced.pop(BAD, 0) == prices.get(BAD, 0), "Its own earlier prices stay as they were"
    assert set(priced.values()) == {3} and len(priced) == 9
    with session_scope(database) as session:
        names = set(session.scalars(select(Team.name)))
    if kind != "two_prices":
        assert not names & {"样本主队005", "样本客队005"}, "Its new teams go with it"
    queue = Path(database.url.database).parent / "state/alias_candidates/jc.json"
    waiting = json.loads(queue.read_bytes())["合成测试联赛"]
    assert len(waiting) == 18 and not {"样本主队005", "样本客队005"} & set(waiting)


def test_a_page_where_nothing_fits_still_fails_as_a_whole(database, monkeypatch, fetch):
    body = json.loads(PAGE.read_bytes())
    day = body["value"]["matchInfoList"][0]
    day["subMatchList"] = [r for r in day["subMatchList"] if r["matchId"] in (3900005, 3900012)]
    assert len(day["subMatchList"]) == 2, "One listed match and one closed"
    spoil(database, monkeypatch, "other_teams")
    with pytest.raises(ValueError, match="身份不符"):
        fetch(body)

    def refuse(*args, **kwargs):
        raise ValueError("格式变了")

    monkeypatch.setattr(sporttery, "resolve_teams", refuse)
    with pytest.raises(ValueError, match="格式变了"):
        fetch()
    assert counts(database)[0] == {BAD}


def test_a_broken_disk_is_not_one_bad_match(database, monkeypatch, fetch):
    upsert = sporttery.upsert_match

    def fail(session, **values):
        if values["match_id"] == BAD:
            raise OSError("offline disk failure")
        upsert(session, **values)

    monkeypatch.setattr(sporttery, "upsert_match", fail)
    with pytest.raises(OSError, match="offline disk failure"):
        fetch()
    assert counts(database) == (set(), {})


def test_only_saved_matches_record_first_use_of_a_national_spelling(database, monkeypatch, fetch):
    monkeypatch.setattr(
        "zucai.sources.sporttery_aliases._national_other_names",
        lambda session: {"备用甲": "甲国", "备用乙": "乙国"},
    )
    body = json.loads(PAGE.read_bytes())
    rows = body["value"]["matchInfoList"][0]["subMatchList"]
    # The first pair resolves to one team, violating the real SQLite match constraint.
    rows[4].update(leagueAbbName="国际赛", homeTeamAbbName="备用甲", awayTeamAbbName="甲国")
    rows[5].update(leagueAbbName="国际赛", homeTeamAbbName="备用乙")
    (saved, quotes), meta = fetch(body, run_id=RUN)
    assert (saved, quotes) == (9, 27)
    (lost,) = meta["schedule_rejected"]
    assert (lost["match_id"], lost["reason"]) == (BAD, "IntegrityError")
    uses = json.loads((Path(database.url.database).parent / JC_OTHER_NAME_USES).read_bytes())
    assert set(uses) == {"乙国"} and uses["乙国"]["备用乙"]["run_id"] == RUN
    with session_scope(database) as session:
        assert session.scalar(select(Team).where(Team.name == "甲国")) is None


def test_its_backup_row_is_not_reported_as_replaced(database, monkeypatch, fetch):
    """The event is collected before the prices are written, so it has to go back with them."""
    spoil(database, monkeypatch, "two_prices")
    with session_scope(database) as session:
        match = session.get(Match, BAD)
        proof = dict(
            url="https://trade.500.com/jczq/",
            observed_utc="2026-11-04T01:00:00.000000Z",
            kickoff_utc=match.kickoff_utc,
            home_team_id=match.home_team_id,
            away_team_id=match.away_team_id,
            league=match.league,
            jc_num=match.jc_num,
            raw_sha256="0" * 64,
        )
    body = json.loads(PAGE.read_bytes())
    body["value"]["matchInfoList"][0]["subMatchList"][4]["matchTime"] = "04:00:00"
    _, metadata = fetch(body, backup_fixtures={BAD: proof})
    assert [row["match_id"] for row in metadata["schedule_rejected"]] == [BAD]
    assert metadata["backup_reconciliations"]["events"] == []
    with session_scope(database) as session:
        assert session.get(Match, BAD).kickoff_utc == proof["kickoff_utc"]
        assert session.scalar(select(MatchKickoffMove)) is None


def collected(engine, fetch_body=None):
    with responses.RequestsMock() as api:
        api.get(
            sporttery.API + "getMatchCalculatorV1.qry",
            body=PAGE.read_bytes() if fetch_body is None else fetch_body,
        )
        jc, complete = cloud_feeds.collect_jc(
            Path(engine.url.database),
            {"through_beijing": "2026-11-04"},
            date(2026, 11, 4),
            1,
            run_id=RUN,
        )
    assert complete
    return jc | {"run_id": RUN}


def header(jc, *, at=CAPTURED + timedelta(minutes=5), run=RUN):
    return "\n".join(
        header_lines(
            {"collection": {"jc": jc}},
            {},
            {},
            at,
            run_id=run,
            jc_sync_status="success",
            jc_sync_run_id=run.rsplit("-", 1)[0],
            jc_publish_status="success",
        )
    )


def test_the_report_names_the_lost_match_and_the_page_counts_as_read(database, monkeypatch):
    spoil(database, monkeypatch, "other_teams")
    jc = collected(database)
    # Not an error of the official site: nothing that waits for a healthy site may stop.
    assert jc["status"] == jc["schedule_status"] == "complete"
    assert jc["errors"] == jc["failed_stages"] == []
    assert jc["schedule_updated_utc"] == "2026-11-04T03:30:00.000000Z"
    assert (jc["schedule_matches"], jc["odds_snapshots"]) == (9, 27)
    line = (
        "竞彩在售名单有 1 场没存进库，新赔率也没有，别的场次照常："
        f"周三005 样本主队005 对 样本客队005（合成测试联赛），{BAD} 在售场次与原有主客队身份不符。"
    )
    assert "本次" + line in header(jc).splitlines()
    assert "归档最近一次" + line in header(jc, run="765432100-2").splitlines()
    assert "没存进库" not in header(jc | {"schedule_status": "failed"})
    assert "没存进库" not in header(jc, at=CAPTURED - timedelta(minutes=5))


def test_a_page_without_trouble_says_nothing(database):
    jc = collected(database)
    assert "schedule_rejected" not in jc and jc["schedule_matches"] == 10
    assert "没存进库" not in header(jc)


@pytest.mark.parametrize("started", [False, True])
def test_no_savable_match_after_rejections_marks_schedule_failed(database, started):
    body = json.loads(PAGE.read_bytes())
    day = body["value"]["matchInfoList"][0]
    rows = day["subMatchList"] = day["subMatchList"][:2]
    for row in rows:
        row["awayTeamAbbName"] = row["homeTeamAbbName"]
    if started:
        # save_schedule skips a match that has kicked off without raising.
        rows[1]["matchDate"] = "2026-11-04"
    jc = collected(database, json.dumps(body).encode())
    assert jc["status"] == "partial" and jc["schedule_status"] == "failed"
    assert jc["errors"] and jc["failed_stages"] == ["schedule"]
    assert jc["schedule_updated_utc"] is None and "schedule_rejected" not in jc
    assert counts(database) == (set(), {})


def test_repeated_failed_row_counts_once_per_match_in_one_notice(database):
    body = json.loads(PAGE.read_bytes())
    rows = body["value"]["matchInfoList"][0]["subMatchList"]
    for row in rows[4:6]:
        row["awayTeamAbbName"] = row["homeTeamAbbName"]
    rows.append(rows[4].copy())
    jc = collected(database, json.dumps(body).encode())
    assert (jc["schedule_matches"], jc["odds_snapshots"]) == (8, 24)
    assert [r["match_id"] for r in jc["schedule_rejected"]] == [BAD, "jc:3900006"]
    (notice,) = [line for line in header(jc).splitlines() if "没存进库" in line]
    assert "有 2 场" in notice and notice.count("周三005") == notice.count("周三006") == 1
