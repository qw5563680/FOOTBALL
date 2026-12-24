"""T232 合成小库，比分早于同场证明，身份记录可以更晚。"""

import json
from pathlib import Path

import pandas as pd
import pytest

from zucai.cloud_predict import _json
from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Result, Team
from zucai.predict.backtest import read_archive_evidence, read_history
from zucai.predict.command import train
from zucai.predict.pooled import evaluation_history, select_training_history
from zucai.result_source_identity import record_result_identity
from zucai.result_source_links import record_result_link

KICK = pd.Timestamp("2024-02-16T12:00Z")
MID = KICK + pd.Timedelta(days=2)
PROOF = KICK + pd.Timedelta(days=5)
IDENTITY = PROOF + pd.Timedelta(hours=1)
TICK = pd.Timedelta(microseconds=1)
KEY = "identity_pending_overlap_rows"
FIXTURES = Path(__file__).parents[1] / "data/fixtures/t21"


@pytest.fixture
def session(tmp_path):
    engine = get_engine(tmp_path / "pool.db")
    init_db(engine)
    try:
        with session_scope(engine) as db:
            yield db
    finally:
        engine.dispose()


def add_match(db, teams, key, league, kickoff, home="甲队", away="乙队", goals=(1, 2)):
    game = Match(
        match_id=key,
        source=key.split(":")[0],
        league=league,
        home_team_id=teams[home].id,
        away_team_id=teams[away].id,
        kickoff_utc=kickoff,
        status="finished",
        counterpart_id="fd:absent" if key == "jc:1" else None,
    )
    db.add(game)
    db.flush()
    db.add(
        Result(
            match_id=key,
            home_goals=goals[0],
            away_goals=goals[1],
            available_utc=kickoff + pd.Timedelta(hours=2),
            available_source="captured",
        )
    )
    db.flush()
    return game


def late_pair(db, *, provider="apif", other="jc", league="英超", identity=IDENTITY):
    teams = {
        name: Team(name=name, aliases=[f"{provider}:{league}:team:{i}"])
        for i, name in enumerate(["甲队", "乙队", "丙队", "丁队"], start=1)
    }
    db.add_all(teams.values())
    db.flush()
    target = add_match(db, teams, f"{other}:1", league, KICK)
    api = add_match(db, teams, f"{provider}:2", league, KICK + pd.Timedelta(minutes=10))
    assert record_result_link(db, api, target, PROOF.to_pydatetime())
    if identity is not None:
        assert record_result_identity(db, api, identity.to_pydatetime())
    return teams


def history(db, **kwargs):
    return read_history(db, "欧战", "jc,fd,apif,fdorg", training_leagues=["英超", "欧冠"], **kwargs)


@pytest.mark.parametrize("archived", [False, True])
def test_a_late_proof_and_identity(session, archived):
    late_pair(session)
    evidence = read_archive_evidence(session) if archived else None
    frame = history(session, archive_evidence=evidence)
    assert frame.match_id.tolist() == ["jc:1", "apif:2"]
    assert frame.counterpart_id.iloc[0] == "fd:absent"
    assert len(frame.attrs["verified_result_links"]) == 1
    for cutoff, expected, pending in [
        (KICK, [], []),
        (MID, ["jc:1"], ["apif:2"]),
        (PROOF, ["jc:1"], ["apif:2"]),
        (PROOF + TICK, ["jc:1"], []),
        (IDENTITY + TICK, ["jc:1"], []),
    ]:
        selected = select_training_history(frame, cutoff)
        assert selected.match_id.tolist() == expected
        assert selected.attrs[KEY] == pending
    assert frame.match_id.tolist() == ["jc:1", "apif:2"]


@pytest.mark.parametrize(
    ("league", "identity"),
    [("英超", None), ("英超", MID - TICK), ("欧冠", IDENTITY)],
    ids=["b-no-record", "c-already-verified", "d-outside-t63"],
)
def test_original_guard(session, league, identity):
    late_pair(session, league=league, identity=identity)
    frame = history(session)
    with pytest.raises(ValueError) as error:
        select_training_history(frame, MID)
    assert str(error.value) == "同联赛三小时内存在跨来源重复或待核对的身份重叠：jc:1 / apif:2"


@pytest.mark.parametrize("other", ["jc", "fd"])
def test_e_fdorg(session, other):
    late_pair(session, provider="fdorg", other=other, identity=PROOF)
    selected = select_training_history(history(session), PROOF)
    assert selected.match_id.tolist() == [f"{other}:1"]
    assert selected.attrs[KEY] == ["fdorg:2"]


def test_f_uncontested_pending_identity_still_trains(session):
    teams = late_pair(session)
    # 同来源、不同联赛、不同队、超过三小时都不构成重叠。
    kickoff = KICK + pd.Timedelta(days=1)
    api = add_match(session, teams, "apif:3", "英超", kickoff)
    assert record_result_identity(session, api, IDENTITY.to_pydatetime())
    add_match(session, teams, "apif:4", "英超", kickoff)
    add_match(session, teams, "jc:5", "欧冠", kickoff)
    add_match(session, teams, "jc:6", "英超", kickoff, "丙队", "丁队")
    add_match(session, teams, "jc:7", "英超", kickoff + pd.Timedelta(hours=3) + TICK)
    selected = select_training_history(history(session), MID)
    assert set(selected.match_id) == {"jc:1", "apif:3", "apif:4", "jc:5", "jc:6", "jc:7"}
    assert selected.attrs[KEY] == ["apif:2"]


def test_g_cutoff_rows_match_main(session):
    late_pair(session)
    frame = history(session, source_selection="cutoff")
    for cutoff in (KICK, MID, PROOF, PROOF + TICK, IDENTITY + TICK):
        selected = select_training_history(frame, cutoff)
        expected = frame[frame.match_id.eq("jc:1") & (frame.available_utc < cutoff)]
        pd.testing.assert_frame_equal(selected, expected)
        assert KEY not in selected.attrs


def test_h_evaluation_keeps_pending_row_unknown(session):
    late_pair(session)
    frame = history(session)
    labels = evaluation_history(frame, MID).set_index("match_id")
    assert pd.isna(labels.at["apif:2", "available_utc"])
    assert labels.at["jc:1", "available_utc"] == KICK + pd.Timedelta(hours=2)
    assert evaluation_history(frame, PROOF + TICK).match_id.tolist() == ["jc:1"]


def test_i_train_json_only_lists_nonempty_exclusions(tmp_path):
    # T21 的合成比赛给欧战合池提供可拟合的历史。
    path = tmp_path / "train.db"
    engine = get_engine(path)
    init_db(engine)
    with session_scope(engine) as db:
        teams = late_pair(db)
        games = pd.read_csv(FIXTURES / "model-history.csv", comment="#")
        for name in sorted((set(games.home) | set(games.away)) - teams.keys()):
            teams[name] = Team(name=name)
            db.add(teams[name])
        db.flush()
        for row in games.itertuples():
            add_match(
                db,
                teams,
                row.match_id,
                row.league,
                pd.Timestamp(row.kickoff_utc),
                row.home,
                row.away,
                (row.home_goals, row.away_goals),
            )
    engine.dispose()
    config = json.loads((FIXTURES / "pipeline-contract.json").read_bytes())["parameters"]
    params = tmp_path / "params.json"
    _json(params, {"schema_version": 1, "leagues": {"欧战": config}})
    output = tmp_path / "欧战.train.json"
    for cutoff in (MID, IDENTITY + TICK):
        report = train(
            db=path,
            league="欧战",
            source="jc,fd,apif,fdorg",
            since="2024-02-01T00:00Z",
            as_of=cutoff,
            params_file=params,
            output=tmp_path / "pool.pkl",
        )
        _json(output, report)
        saved = json.loads(output.read_bytes())
        if cutoff == MID:
            assert saved[KEY] == ["apif:2"]
        else:
            assert KEY not in saved


def test_three_hours_one_shared_team_and_sorted_ids(session):
    teams = late_pair(session)
    kickoff = KICK + pd.Timedelta(days=1)
    for key, hours in [("apif:9", -3), ("apif:1", 3)]:
        api = add_match(session, teams, key, "英超", kickoff + pd.Timedelta(hours=hours))
        assert record_result_identity(session, api, MID.to_pydatetime())
    target = add_match(session, teams, "jc:5", "英超", kickoff, "丙队", "甲队")
    # 无同场证明时，读表这一遍检查仍然报错。单独检查截点筛查的三小时边界。
    with pytest.raises(ValueError, match="跨来源重复"):
        history(session)
    target.league = "欧冠"
    session.flush()
    frame = history(session)
    frame.loc[frame.match_id == "jc:5", "league"] = "英超"
    selected = select_training_history(frame, MID)
    assert selected.match_id.tolist() == ["jc:1", "jc:5"]
    assert selected.attrs[KEY] == ["apif:1", "apif:2", "apif:9"]


def test_placeholder_screen_runs_before_pending_check(session):
    teams = late_pair(session)
    kickoff = KICK + pd.Timedelta(days=1)
    api = add_match(session, teams, "apif:3", "英超", kickoff)
    assert record_result_identity(session, api, IDENTITY.to_pydatetime())
    teams["fdorg:team:9"] = Team(name="fdorg:team:9")
    session.add(teams["fdorg:team:9"])
    session.flush()
    add_match(session, teams, "fdorg:4", "英超", kickoff, "甲队", "fdorg:team:9")
    selected = select_training_history(history(session), MID)
    assert selected.match_id.tolist() == ["jc:1", "apif:3"]
    assert selected.attrs[KEY] == ["apif:2"]
    assert [r["match_id"] for r in selected.attrs["placeholder_overlap_exclusions"]] == ["fdorg:4"]
