"""T237-1: cup checks at capture, at reconciliation and after an automatic binding."""

import csv
import json
import sqlite3
from datetime import datetime, timedelta

import pytest

import test_apif_ingest as apif
import test_fdorg_ingest as fdorg
from test_apif_ingest import WHEN
from test_apif_ingest import db as db
from test_t119_identity_guard import _pairs, _stock
from test_t209_club_leagues import exclude_fixture as exclude_fixture
from zucai.db import session_scope
from zucai.identity_inventory import inventory
from zucai.models import Match, Team
from zucai.predict.goal_pricing.known_schedule import _round_order
from zucai.sources.apif_reconcile import reconcile


@pytest.mark.parametrize(
    "league,label,rank,group",
    [
        ("亚冠精英", "League Phase West - 2", 52, True),
        ("亚冠精英", "League Phase East - 3", 53, True),
        ("亚冠精英", "Ranking of second-placed teams - 1", 51, True),
        ("日联赛杯", "1st Round - 11", 41, True),
        ("英锦标赛", "Sectional Quarter-finals", 90, False),
        ("英锦标赛", "Sectional Semi-finals", 91, False),
        ("英锦标赛", "Sectional Finals", 92, False),
        ("亚冠乙", "Zonal Semi-finals", 90, False),
        ("亚冠乙", "Zonal Finals", 91, False),
        ("亚冠乙", "Inter-zonal Semi-finals", 92, False),
        ("亚冠乙", "Inter-zonal Finals", 93, False),
        ("亚冠乙", "Qualification Round - 2", 2, True),
        ("解放者杯", "Qualification Round 2", 2, False),
    ],
)
def test_identity_only_rounds(league, label, rank, group):
    from zucai.identity_cups import cup_stage

    assert _round_order(label) is None
    assert cup_stage(league, label) == (rank, group)
    assert cup_stage("法国杯", label) == (None, False)
    assert cup_stage("英锦标赛", "Group Stage - 10") == (60, True)


@pytest.mark.parametrize(
    ("league", "label", "stage"),
    [
        ("南美杯", "Qualification Round 1", (1, False)),
        ("非洲冠军联赛", "Regular season - 6", (56, True)),
        ("非洲联合会杯", "Caf Confederation Cup - 6", (56, True)),
        ("大洋洲冠军联赛", "Ofc Champions League - 3", (53, True)),
        ("大洋洲冠军联赛", "Preliminary", (0, False)),
        ("阿联酋卡塔尔超级杯", "Qatar - Final", (206, False)),
        ("中美洲俱乐部杯", "Play-In Round", (100, False)),
        ("美墨联赛杯", "Group Stage", (50, True)),
        ("大洋洲职业联赛", "Leaders Group", (50, True)),
        ("美墨联赛杯", "Third place", (205, False)),
    ],
)
def test_rounds_of_the_competitions_between_countries(league, label, stage):
    from zucai.identity_cups import cup_stage

    assert cup_stage(league, label) == stage


def _game(offset, label, **kwargs):
    return apif.game(
        **(
            dict(
                league="日天皇杯",
                season=2026,
                round_label=label,
                provider_match_id=91001 + offset,
                kickoff_utc=WHEN + timedelta(days=offset),
                full=(0, 1),
                half=(0, 0),
            )
            | kwargs
        )
    )


def _origin(league="日职"):
    return {league: {"551": dict(status="auto_verified", canonical="北港")}}


@pytest.mark.parametrize(
    "label,season,score,pens,known",
    [
        ("1st Round", 2026, (0, 1), None, False),
        ("1st Round", 2026, (1, 1), (3, 4), False),
        ("1st Round", 2026, (1, 1), None, True),
        ("1st Round", 2025, (0, 1), None, True),
        ("Group Stage - 10", 2026, (0, 1), None, True),
        ("3rd Round", 2026, (0, 1), None, True),
        ("Unranked", 2026, (0, 1), None, False),
        (None, 2026, (0, 1), None, False),
    ],
)
def test_entire_first_page_checked_before_any_binding(db, label, season, score, pens, known):
    earlier = _game(
        -7, label, season=season, full=score, penalties=pens, status="PEN" if pens else "FT"
    )
    with session_scope(db) as s:
        result = apif.ingest(s, _game(0, "2nd Round"), earlier, mapping=_origin())
        assert result["inserted"] == 2
        for mid in ("apif:91001", "apif:90994"):
            assert (s.get(Match, mid).home_team_id == 1) is known


def test_first_appearance_and_later_reappearance_are_audited(db):
    from zucai.identity_review import write_review

    with session_scope(db) as s:
        assert apif.ingest(s, _game(-7, "1st Round"), mapping=_origin())["inserted"] == 1
        assert s.get(Match, "apif:90994").home_team_id == 1
        assert apif.ingest(s, _game(0, "2nd Round"), mapping=_origin())["inserted"] == 1
        assert s.get(Match, "apif:91001").home_team_id == 1
    review = write_review(db.url.database, WHEN.date(), apif_aliases=_origin())["rows"]
    row = next(r for r in review if r["provider_team_id"] == "551")
    assert "淘汰了又出现" in row["reason"]
    assert "apif:90994" in row["example"] and "apif:91001" in row["example"]


def _round(con, mid, label, season):
    con.execute(
        "INSERT INTO match_rounds(match_id,provider,provider_match_id,round_label,"
        "via,captured_utc,season) VALUES(?,'apif',?,?,'own_row','2024-08-01T00:00:00Z',?)",
        (mid, mid, label, season),
    )


def _stock_cup(tmp_path, monkeypatch, *, first="1st Round", last="2nd Round", season=2024):
    database, aliases = _stock(tmp_path, monkeypatch, "荷甲", "荷兰杯")
    with sqlite3.connect(database) as con:
        for i, label in enumerate((first, last), 1):
            if label:
                _round(con, f"apif:9100{i}", label, season)
        con.execute("INSERT INTO results(match_id,home_goals,away_goals) VALUES('apif:91001',0,1)")
    return database, aliases


def _read(db, aliases):
    with sqlite3.connect(db) as con:
        return inventory(con, json.loads(aliases.read_bytes())).clubs.decisions["荷兰杯", "9101"]


def test_knockout_blocks_until_wrong_fixture_is_excluded(tmp_path, monkeypatch, exclude_fixture):
    database, aliases = _stock_cup(tmp_path, monkeypatch)
    row = _read(database, aliases)
    assert row["reason"] == "淘汰了又出现"
    assert row["evidence_matches"] == ["apif:91001", "apif:91002"]
    exclude_fixture("荷兰杯", "apif:91001")
    assert _read(database, aliases)["section"] == "automatic"
    assert reconcile(database, "once")["rekeyed_matches"] == 1
    assert _pairs(database)[0][1:] == ("apif:team:9101", "apif:team:9102")
    assert reconcile(database, "twice")["rekeyed_matches"] == 0


def test_missing_round_blocks_but_uncertain_year_is_not_evidence(tmp_path, monkeypatch):
    database, aliases = _stock_cup(tmp_path, monkeypatch, first=None)
    assert _read(database, aliases)["reason"] == "轮次不知道"
    with sqlite3.connect(database) as con:
        _round(con, "apif:91001", "1st Round", None)
    assert _read(database, aliases)["section"] == "automatic"


@pytest.mark.parametrize(
    "return_score,pens,same_opponent,reason",
    [
        ((0, 0), None, True, "淘汰了又出现"),
        ((0, 1), (5, 4), True, "淘汰了又出现"),
        ((0, 1), None, True, "程序自己认"),
        ((0, 2), None, True, "程序自己认"),
        ((0, 0), None, False, "程序自己认"),
        (None, None, True, "程序自己认"),
    ],
)
def test_aggregate_with_legs_in_opposite_directions(
    tmp_path, monkeypatch, return_score, pens, same_opponent, reason
):
    database, aliases = _stock_cup(tmp_path, monkeypatch)
    with sqlite3.connect(database) as con:
        con.execute("INSERT INTO teams VALUES (5, '其他对手', '[]')")
        con.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) "
            "VALUES('apif:back','apif','荷兰杯',?,3,'2024-08-24T20:00:00Z','finished')",
            (4 if same_opponent else 5,),
        )
        _round(con, "apif:back", "1st Round", 2024)
        if return_score:
            con.execute(
                "INSERT INTO results(match_id,home_goals,away_goals) VALUES('apif:back',?,?)",
                return_score,
            )
        if pens:
            con.execute(
                "INSERT INTO match_shootouts(match_id,provider,provider_match_id,home_penalties,"
                "away_penalties,via,captured_utc) "
                "VALUES('apif:back','apif','apif:back',?,?,'own_row','2024-08-25T00:00:00Z')",
                pens,
            )
    row = _read(database, aliases)
    assert row["reason"] == reason
    if reason != "程序自己认":
        assert row["evidence_matches"] == ["apif:91001", "apif:back", "apif:91002"]


def test_same_hour_alone_does_not_prove_the_opponent(tmp_path, monkeypatch):
    database, aliases = _stock_cup(tmp_path, monkeypatch, first="Group Stage - 1")
    with sqlite3.connect(database) as con:
        con.execute("INSERT INTO teams VALUES (5,'另一个对手','[]')")
        con.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) "
            "SELECT 'jc:1','jc',league,1,5,kickoff_utc,status FROM matches "
            "WHERE match_id='apif:91001'"
        )
    row = _read(database, aliases)
    assert row["reason"] == "轮次不知道" and row["evidence_matches"] == ["jc:1"]
    with sqlite3.connect(database) as con:
        con.execute("UPDATE teams SET aliases=? WHERE id=5", (json.dumps(["apif:荷甲:team:999"]),))
    assert _read(database, aliases)["reason"] == "轮次不知道"
    with sqlite3.connect(database) as con:
        con.execute("UPDATE matches SET counterpart_id='apif:91001' WHERE match_id='jc:1'")
        con.execute("UPDATE matches SET counterpart_id='jc:1' WHERE match_id='apif:91001'")
    assert _read(database, aliases)["section"] == "automatic"
    with sqlite3.connect(database) as con:
        con.execute("UPDATE matches SET counterpart_id=NULL")
        con.execute("UPDATE matches SET away_team_id=2 WHERE match_id='jc:1'")
    assert _read(database, aliases)["section"] == "automatic"


def test_held_observations_match_team_and_must_agree(tmp_path, monkeypatch):
    database, aliases = _stock_cup(tmp_path, monkeypatch, first="Group Stage - 1")
    with sqlite3.connect(database) as con:
        con.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) "
            "VALUES('jc:1','jc','荷兰杯',1,2,'2024-09-08T20:00:00Z','scheduled')"
        )
    folder = database.parent / "state/audit"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "apif_held_unbound.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["league", "provider_match_id", "home_provider_id", "away_provider_id", "candidates"]
        )
        for mid, pid in [(10, 9101), (11, 999)]:
            writer.writerow(["荷兰杯", mid, 119, pid, json.dumps(["jc:1"])])

    def write_rounds(*observations):
        with (folder / "apif_round_sources.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["observations"])
            for item in observations:
                writer.writerow([json.dumps([item])])

    write_rounds((11, "Final"))
    assert _read(database, aliases)["reason"] == "轮次不知道"
    write_rounds((11, "Final"), (10, "3rd Round"), (10, "3rd Round"))
    assert _read(database, aliases)["section"] == "automatic"
    write_rounds((10, "3rd Round"), (10, "4th Round"))
    assert _read(database, aliases)["reason"] == "轮次不知道"


@pytest.mark.parametrize("provider", ["apif", "fdorg"])
def test_new_result_and_reschedule_wait_on_provisional_row(db, monkeypatch, tmp_path, provider):
    from zucai.models import Result
    from zucai.sources import apif_reconcile
    from zucai.sources.apif_identity_guard import load_geography

    api = apif if provider == "apif" else fdorg
    if provider == "fdorg":
        geography = load_geography()
        geography.leagues["fdorg", "荷乙"] = geography.by_league("apif", "荷乙")
        monkeypatch.setattr("zucai.identity_clubs.load_geography", lambda registry: geography)
    aliases = _origin("荷甲")
    path = tmp_path / "mapping.json"
    path.write_text(json.dumps(aliases))
    monkeypatch.setattr(apif_reconcile, "ALIASES" if api == apif else "FDORG_ALIASES", path)
    scheduled = "NS" if api == apif else "TIMED"

    def game(**changes):
        return api.game(league="荷乙", **changes)

    key = provider + ":91001"
    new_key = provider + ":91002"
    with session_scope(db) as s:
        old = game(status=scheduled, full=None, half=None)
        assert api.ingest(s, old, seen=WHEN - timedelta(days=3), mapping={})["inserted"] == 1
        tid = s.get(Match, key).home_team_id
        assert s.get(Team, tid).name == provider + ":team:551"
        new = game(provider_match_id=91002, kickoff_utc=WHEN - timedelta(days=8))
        assert api.ingest(s, new, seen=WHEN - timedelta(days=2), mapping=aliases)["inserted"] == 1
        assert s.get(Match, new_key).home_team_id == tid
        changed = WHEN + timedelta(hours=2)
        moved = game(status=scheduled, full=None, half=None, kickoff_utc=changed)
        update = api.ingest(s, moved, seen=WHEN - timedelta(days=1), mapping=aliases)
        assert (
            not update["rejected"]
            and datetime.fromisoformat(s.get(Match, key).kickoff_utc) == changed
        )
        score = api.ingest(s, game(kickoff_utc=changed), mapping=aliases)
        assert not score["rejected"] and s.get(Result, key).home_goals == 2
        assert s.get(Match, key).home_team_id == tid
        assert f"{provider}:荷乙:team:551" not in s.get(Team, 1).aliases
        approved = api.ingest(
            s,
            game(provider_match_id=91003, kickoff_utc=WHEN - timedelta(days=15)),
            mapping={"荷乙": {"551": dict(status="approved", canonical="北港")}},
        )
        assert (
            "须先核对存量比赛" in str(approved["rejected"])
            and s.get(Match, provider + ":91003") is None
        )
    assert reconcile(db.url.database, "first")["rekeyed_matches"] == 2
    with session_scope(db) as s:
        assert s.get(Match, key).home_team_id == s.get(Match, new_key).home_team_id == 1
    assert reconcile(db.url.database, "again")["rekeyed_matches"] == 0


def test_league_and_cup_stock_move_in_the_same_pass(tmp_path, monkeypatch):
    database, aliases = _stock_cup(tmp_path, monkeypatch, first="Group Stage - 1")
    with sqlite3.connect(database) as con:
        con.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) "
            "VALUES('apif:91003','apif','荷甲',3,4,'2024-09-10T19:00:00Z','finished')"
        )
    assert reconcile(database, "league-and-cup")["rekeyed_matches"] == 3
    assert [p[1:] for p in _pairs(database)] == [("合成甲", "合成乙")] * 3
    before = database.read_bytes()
    assert reconcile(database, "again")["rekeyed_matches"] == 0
    assert database.read_bytes() == before


def test_excluded_only_stock_does_not_keep_new_matches_provisional(db, exclude_fixture):
    old = _game(-7, "1st Round", home_provider_id=9101)
    fresh = _game(0, "2nd Round", home_provider_id=9101)
    with session_scope(db) as s:
        assert apif.ingest(s, old, mapping={})["inserted"] == 1
        previous = s.get(Match, "apif:90994").home_team_id
        assert previous != 1
    exclude_fixture("日天皇杯", "apif:90994")
    with session_scope(db) as s:
        aliases = {"日职": {"9101": dict(status="auto_verified", canonical="北港")}}
        assert apif.ingest(s, fresh, mapping=aliases)["inserted"] == 1
        assert s.get(Match, "apif:91001").home_team_id == 1
        assert s.get(Match, "apif:90994").home_team_id == previous


def test_asian_qualification_rounds_are_not_elimination(tmp_path, monkeypatch):
    database, aliases = _stock_cup(
        tmp_path, monkeypatch, first="Qualification Round - 1", last="Qualification Round - 2"
    )
    with sqlite3.connect(database) as con:
        con.execute("UPDATE matches SET league='亚冠乙'")
    mapping = json.loads(aliases.read_bytes())
    mapping["日职"] = mapping.pop("荷甲")
    with sqlite3.connect(database) as con:
        row = inventory(con, mapping).clubs.decisions["亚冠乙", "9101"]
        assert row["section"] == "automatic"


def test_single_or_ambiguous_season_from_competition_dates(tmp_path, monkeypatch):
    database, aliases = _stock_cup(tmp_path, monkeypatch)
    with sqlite3.connect(database) as con:
        con.execute("UPDATE match_rounds SET season=NULL WHERE match_id='apif:91001'")

        def boundary(mid, when, season):
            con.execute(
                "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
                "kickoff_utc,status) "
                "VALUES(?,'apif','荷兰杯',5,6,?,'finished')",
                (mid, when),
            )
            _round(con, mid, "Group Stage - 1", season)

        con.execute("INSERT INTO teams VALUES (5,'东','[]'),(6,'西','[]')")
        boundary("apif:a", "2024-08-12T12:00:00Z", 2024)
        con.commit()
        assert _read(database, aliases)["reason"] == "淘汰了又出现"
        boundary("apif:b", "2024-08-11T12:00:00Z", 2023)
        boundary("apif:c", "2024-08-22T12:00:00Z", 2023)
    assert _read(database, aliases)["section"] == "automatic"


@pytest.mark.parametrize(
    "scores,pens,leg,reason",
    [
        # Only the provider row has the score. The lottery row of the same match has none.
        ({"apif:91001": (0, 1)}, None, None, "淘汰了又出现"),
        # Both rows have the level score, only one has the shootout.
        ({"apif:91001": (1, 1), "jc:1": (1, 1)}, (3, 4), None, "淘汰了又出现"),
        # One leg is stored twice. The aggregate is level, so nobody is known to be out.
        ({"apif:91001": (0, 1), "jc:1": (0, 1)}, None, (0, 1), "程序自己认"),
        # Won 1:0, lost the return 0:2.
        ({"apif:91001": (1, 0), "jc:1": (1, 0)}, None, (2, 0), "淘汰了又出现"),
    ],
)
@pytest.mark.parametrize("hours", [0, 5])
def test_one_match_in_two_rows_counts_once(tmp_path, monkeypatch, scores, pens, leg, reason, hours):
    database, aliases = _stock_cup(tmp_path, monkeypatch)
    with sqlite3.connect(database) as con:
        con.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status,counterpart_id) SELECT 'jc:1','jc',league,1,2,"
            "strftime('%Y-%m-%dT%H:%M:%SZ',kickoff_utc,?),status,"
            "'apif:91001' FROM matches WHERE match_id='apif:91001'",
            (f"+{hours} hours",),
        )
        con.execute("UPDATE matches SET counterpart_id='jc:1' WHERE match_id='apif:91001'")
        con.execute("DELETE FROM results")
        con.executemany(
            "INSERT INTO results(match_id,home_goals,away_goals) VALUES(?,?,?)",
            [(mid, *score) for mid, score in scores.items()],
        )
        if pens:
            con.execute(
                "INSERT INTO match_shootouts(match_id,provider,provider_match_id,home_penalties,"
                "away_penalties,via,captured_utc) VALUES('apif:91001','apif','apif:91001',?,?,"
                "'own_row','2024-08-20T00:00:00Z')",
                pens,
            )
        if leg:
            con.execute(
                "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
                "kickoff_utc,status) "
                "VALUES('apif:back','apif','荷兰杯',4,3,'2024-08-24T20:00:00Z','finished')"
            )
            _round(con, "apif:back", "1st Round", 2024)
            con.execute(
                "INSERT INTO results(match_id,home_goals,away_goals) VALUES('apif:back',?,?)", leg
            )
    row = _read(database, aliases)
    assert row["reason"] == reason
    if reason != "程序自己认":
        assert row["evidence_matches"][0] == "apif:91001"
        assert row["evidence_matches"][-1] == "apif:91002"


@pytest.mark.parametrize(
    "label,matchday,known",
    [
        ("LEAGUE_STAGE", 1, True),
        ("LAST_16", None, True),
        ("PLAYOFFS", None, True),
        (None, 1, False),
    ],
)
def test_football_data_org_stage_names_are_readable(db, label, matchday, known):
    page = fdorg.game(
        league="欧冠",
        competition_code="CL",
        round_label=label,
        matchday=matchday,
        status="TIMED",
        full=None,
        half=None,
    )
    with session_scope(db) as s:
        assert fdorg.ingest(s, page, mapping=_origin("德甲"))["inserted"] == 1
        assert (s.get(Match, "fdorg:91001").home_team_id == 1) is known


def test_stored_football_data_org_stage_names_are_readable(db):
    def page(offset, label, matchday=None):
        return fdorg.game(
            league="欧冠",
            competition_code="CL",
            provider_match_id=91001 + offset,
            kickoff_utc=WHEN + timedelta(days=offset),
            round_label=label,
            matchday=matchday,
            status="TIMED",
            full=None,
            half=None,
        )

    with session_scope(db) as s:
        assert fdorg.ingest(s, page(0, "LEAGUE_STAGE", 1), mapping={})["inserted"] == 1
        assert s.get(Match, "fdorg:91001").home_team_id != 1
    from zucai.identity_clubs import ClubIndex

    with sqlite3.connect(db.url.database) as con:
        row = ClubIndex(con, "fdorg", _origin("德甲")).decisions["欧冠", "551"]
    assert row["section"] == "automatic"


def _extra(con, mid, when, *, status="finished", teams=(5, 6)):
    con.execute(
        "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
        "kickoff_utc,status) VALUES(?,'apif','荷兰杯',?,?,?,?)",
        (mid, *teams, when, status),
    )


def test_a_cancelled_match_neither_blocks_nor_proves(tmp_path, monkeypatch):
    database, aliases = _stock_cup(tmp_path, monkeypatch, first="1st Round", last="1st Round")
    with sqlite3.connect(database) as con:
        home, away = con.execute(
            "SELECT home_team_id,away_team_id FROM matches WHERE match_id='apif:91002'"
        ).fetchone()
        for i, label in enumerate((None, "Final")):
            when = f"2024-10-{10 + 7 * i}T20:00:00Z"
            _extra(con, f"apif:off{i}", when, status="cancelled", teams=(home, away))
            if label:
                _round(con, f"apif:off{i}", label, 2024)
    assert _read(database, aliases)["section"] == "automatic"


@pytest.mark.parametrize("mine,other", [(2024, 2023), (2023, 2024)])
def test_two_possible_seasons_never_prove_an_elimination(tmp_path, monkeypatch, mine, other):
    database, aliases = _stock_cup(tmp_path, monkeypatch, season=mine)
    with sqlite3.connect(database) as con:
        con.execute("UPDATE match_rounds SET season=NULL WHERE match_id='apif:91001'")
        con.execute("INSERT INTO teams VALUES (5,'东','[]'),(6,'西','[]')")
        for mid, day, season in (("a", 10, mine), ("b", 11, other), ("c", 22, other)):
            _extra(con, f"apif:{mid}", f"2024-08-{day}T12:00:00Z")
            _round(con, f"apif:{mid}", "Group Stage - 1", season)
    assert _read(database, aliases)["section"] == "automatic"


def test_an_eliminated_group_is_never_offered_for_approval(tmp_path, monkeypatch):
    from test_t186_identity_splits import NOW
    from zucai.identity_splits import propose

    database, aliases = _stock_cup(tmp_path, monkeypatch)
    report = propose(database, NOW, aliases_path=aliases)
    assert [row["reason"] for row in report["eliminated"]] == ["淘汰了又出现"]
    assert not report["proposed"]


@pytest.mark.parametrize("score,pens", [((0, 1), None), ((1, 1), (3, 4))])
def test_an_unlinked_earlier_row_hides_no_result(tmp_path, monkeypatch, score, pens):
    """The lottery row comes first, knows nothing and was never linked to the provider row."""
    database, aliases = _stock_cup(tmp_path, monkeypatch)
    with sqlite3.connect(database) as con:
        con.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) SELECT 'jc:1','jc',league,1,2,"
            "strftime('%Y-%m-%dT%H:%M:%SZ',kickoff_utc,'-1 hours'),status "
            "FROM matches WHERE match_id='apif:91001'"
        )
        con.execute("UPDATE results SET home_goals=?,away_goals=?", score)
        if pens:
            con.execute(
                "INSERT INTO match_shootouts(match_id,provider,provider_match_id,home_penalties,"
                "away_penalties,via,captured_utc) VALUES('apif:91001','apif','apif:91001',?,?,"
                "'own_row','2024-08-20T00:00:00Z')",
                pens,
            )
    assert _read(database, aliases)["reason"] == "淘汰了又出现"


def test_an_old_fdorg_binding_still_waits_for_the_provisional_row(db):
    from test_t237_old_bindings import bind, entry

    binding = "fdorg:欧冠:team:551"
    with session_scope(db) as s:
        home = bind(s, binding)
        s.add(Team(name="fdorg:team:551"))
        s.flush()
        when = WHEN - timedelta(days=9)
        apif.seed(s, "fdorg:other", home="fdorg:team:551", league="欧冠", when=when)
        page = fdorg.game(league="欧冠", competition_code="CL")
        result = fdorg.ingest(s, page, mapping={"英超": {"551": entry()}})
        assert "须先核对存量比赛" in str(result["rejected"])
        assert "t209:" + binding not in home.aliases


@pytest.mark.parametrize("known", [True, False])
@pytest.mark.parametrize("provider", ["apif", "fdorg"])
def test_a_newcomer_the_lottery_listed_first(db, provider, known):
    """The lottery row has no round. It may borrow the one on the page, if the opponent agrees."""
    api = apif if provider == "apif" else fdorg
    league, origin = ("荷兰杯", "荷甲") if provider == "apif" else ("欧冠", "德甲")
    aliases = _origin(origin)
    if known:
        aliases[league] = {"552": dict(status="approved", canonical="东岸")}
    more = dict(status="NS", round_label="1st Round")
    if provider == "fdorg":
        more = dict(status="TIMED", round_label="LEAGUE_STAGE", matchday=1, competition_code="CL")
    with session_scope(db) as s:
        s.add(
            Match(
                match_id="jc:9",
                source="jc",
                league=league,
                home_team_id=1,
                away_team_id=2,
                kickoff_utc=WHEN,
                status="scheduled",
            )
        )
        s.flush()
        api.ingest(s, api.game(league=league, full=None, half=None, **more), mapping=aliases)
        linked = s.get(Match, "jc:9").counterpart_id
        assert linked == (f"{provider}:91001" if known else None)
        assert s.get(Match, f"{provider}:91001") is None
