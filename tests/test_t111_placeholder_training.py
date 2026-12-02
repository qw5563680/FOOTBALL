"""Offline coverage for cutoff-scoped placeholder result exclusions."""

import pandas as pd
import pytest
from sqlalchemy import select

from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Result, Team
from zucai.predict.backtest import evaluate, read_history
from zucai.predict.base import reject_cross_source_overlaps
from zucai.predict.command import train
from zucai.predict.dixon_coles import DixonColes
from zucai.predict.pooled import select_training_history
from zucai.result_source_links import record_result_link

KICKOFF = pd.Timestamp("2026-11-21T10:00:00Z")
CUTOFF = KICKOFF + pd.Timedelta(days=4)
EXCLUSIONS = "placeholder_overlap_exclusions"
ERROR = "同联赛三小时内存在跨来源重复或待核对的身份重叠："


def game(match_id, home, away, *, offset="0h", league="欧冠", **changes):
    kickoff = KICKOFF + pd.Timedelta(offset)
    return (
        dict(
            match_id=match_id,
            source=match_id.split(":")[0],
            league=league,
            kickoff_utc=kickoff,
            available_utc=kickoff + pd.Timedelta(hours=3),
            available_source="captured",
            home=home,
            away=away,
            home_goals=2,
            away_goals=1,
            counterpart_id=None,
        )
        | changes
    )


def placeholder():
    return game("apif:opaque", "apif:team:12", "apif:team:34", home_goals=0)


def retained_games(league="欧冠"):
    return [
        game(
            f"fd:old-{i}",
            "甲队" if i % 2 else "乙队",
            "乙队" if i % 2 else "甲队",
            league=league,
            offset=f"-{i + 9}D",
            home_goals=i % 3,
        )
        for i in range(12)
    ]


def assert_guard_error(call, first, second):
    with pytest.raises(ValueError) as error:
        call()
    assert str(error.value) == ERROR + f"{first} / {second}"


def test_one_placeholder_collects_all_overlaps_with_evidence_and_keeps_official_rows():
    opaque = placeholder()
    official = game("fd:official", "甲队", "乙队", offset="1h")
    other = game("fd:other", "丙队", "丁队", offset="2h", away_goals=3)
    frame = pd.DataFrame([other, opaque, official])
    selected = select_training_history(frame, CUTOFF)
    assert selected.match_id.tolist() == ["fd:other", "fd:official"]
    assert selected.attrs[EXCLUSIONS] == [
        {
            "match_id": "apif:opaque",
            "league": "欧冠",
            "source": "apif",
            "kickoff_utc": KICKOFF.isoformat(),
            "placeholder_teams": ["apif:team:12", "apif:team:34"],
            "home_goals": 0,
            "away_goals": 1,
            "overlaps": [
                {"match_id": "fd:official", "source": "fd", "home_goals": 2, "away_goals": 1},
                {"match_id": "fd:other", "source": "fd", "home_goals": 2, "away_goals": 3},
            ],
        }
    ]
    assert frame.match_id.tolist() == ["fd:other", "apif:opaque", "fd:official"]
    assert EXCLUSIONS not in frame.attrs
    assert_guard_error(lambda: reject_cross_source_overlaps(frame), "apif:opaque", "fd:official")


@pytest.mark.parametrize(
    ("other_id", "other_home", "kept"),
    [
        ("fd:official", "甲队", ["fd:official"]),
        ("apif:official", "甲队", ["apif:official"]),
        ("apif:opaque", "apif:team:12", []),
    ],
)
def test_fdorg_placeholder_is_set_aside_for_old_and_api_guards(other_id, other_home, kept):
    origin = game("fdorg:opaque", "fdorg:team:56", "乙队")
    other = game(other_id, other_home, "乙队", offset="1h")
    selected = select_training_history(pd.DataFrame([origin, other]), CUTOFF)
    assert selected.match_id.tolist() == kept
    evidence = selected.attrs[EXCLUSIONS]
    assert [row["match_id"] for row in evidence] == (
        ["fdorg:opaque"] if kept else ["fdorg:opaque", "apif:opaque"]
    )
    assert [row["match_id"] for row in evidence[0]["overlaps"]] == [other_id]
    if not kept:
        assert [row["match_id"] for row in evidence[1]["overlaps"]] == ["fdorg:opaque"]


def test_actual_and_assumed_availability_use_the_existing_cutoff():
    arrival = KICKOFF + pd.Timedelta(days=1)
    jc = game("jc:late", "甲队", "乙队", offset="1h", available_utc=arrival)
    frame = pd.DataFrame([placeholder(), jc])
    on_arrival = select_training_history(frame, arrival)
    assert on_arrival.match_id.tolist() == ["apif:opaque"]
    assert EXCLUSIONS not in on_arrival.attrs
    after = select_training_history(frame, arrival + pd.Timedelta(microseconds=1))
    assert after.match_id.tolist() == ["jc:late"]
    assert [row["match_id"] for row in after.attrs[EXCLUSIONS]] == ["apif:opaque"]

    fd = game(
        "fd:assumed",
        "甲队",
        "乙队",
        offset="1h",
        available_source="assumed",
        result_checked_utc=KICKOFF + pd.Timedelta(hours=4, days=9),
    )
    before_observation = select_training_history(pd.DataFrame([placeholder(), fd]), arrival)
    assert before_observation.match_id.tolist() == ["fd:assumed"]
    assert [row["match_id"] for row in before_observation.attrs[EXCLUSIONS]] == ["apif:opaque"]
    assert before_observation.iloc[0].available_utc == fd["available_utc"]


@pytest.mark.parametrize(
    ("first_source", "first_home"),
    [("fd", "甲队"), ("jc", "apif:team:12"), ("fd", "fdorg:team:12")],
)
def test_existing_guard_still_rejects_unresolved_pairs(first_source, first_home):
    first = game(f"{first_source}:one", first_home, "乙队")
    second = game("apif:other", "丙队", "乙队", offset="1h")
    frame = pd.DataFrame([first, second])
    assert_guard_error(
        lambda: select_training_history(frame, CUTOFF), first["match_id"], "apif:other"
    )


def test_guard_reports_formal_pair_after_placeholder_is_removed():
    first = game("fd:official", "甲队", "乙队", offset="1h")
    second = game("apif:official", "甲队", "丁队", offset="2h")
    frame = pd.DataFrame([placeholder(), first, second])
    assert_guard_error(
        lambda: select_training_history(frame, CUTOFF), "fd:official", "apif:official"
    )


@pytest.mark.parametrize(
    ("other", "excluded"),
    [
        (game("fd:later", "甲队", "乙队", offset="3h1s"), False),
        (game("apif:later", "apif:team:43", "apif:team:21", offset="1h"), False),
        (game("fd:other-league", "甲队", "乙队", offset="1h", league="欧罗巴"), False),
        (game("fd:later", "甲队", "乙队", offset="3h"), True),
        (game("fd:earlier", "甲队", "乙队", offset="-3h"), True),
    ],
)
def test_placeholder_overlap_window_source_and_league(other, excluded):
    frame = pd.DataFrame([placeholder(), other])
    selected = select_training_history(frame, CUTOFF)
    if excluded:
        assert selected.match_id.tolist() == [other["match_id"]]
        assert [row["match_id"] for row in selected.attrs[EXCLUSIONS]] == ["apif:opaque"]
    else:
        pd.testing.assert_frame_equal(selected, frame)
        assert EXCLUSIONS not in selected.attrs


def test_higher_priority_representative_replaces_overlap_before_screening():
    frame = pd.DataFrame(
        [
            placeholder(),
            game("fdorg:counterpart", "甲队", "乙队", offset="3h", counterpart_id="jc:tracked"),
            game("jc:tracked", "甲队", "乙队", offset="4h"),
        ]
    )
    frame.attrs["linked_source_selection"] = True
    selected = select_training_history(frame, CUTOFF)
    pd.testing.assert_frame_equal(selected, frame.iloc[[0, 2]])
    assert EXCLUSIONS not in selected.attrs


def test_binding_without_a_link_fails_until_higher_priority_source_is_linked():
    frame = pd.DataFrame([placeholder(), game("jc:official", "甲队", "乙队", offset="1h")])
    frame.attrs["linked_source_selection"] = True
    assert select_training_history(frame, CUTOFF).match_id.tolist() == ["jc:official"]
    frame.loc[0, ["home", "away"]] = ["甲队", "乙队"]
    assert_guard_error(lambda: select_training_history(frame, CUTOFF), "apif:opaque", "jc:official")
    frame.loc[0, "counterpart_id"] = "jc:official"
    selected = select_training_history(frame, CUTOFF)
    assert selected.match_id.tolist() == ["jc:official"]
    assert EXCLUSIONS not in selected.attrs


def insert_games(session, games):
    names = {name for row in games for name in (row["home"], row["away"])}
    teams = {name: Team(name=name) for name in sorted(names)}
    session.add_all(teams.values())
    session.flush()
    for row in games:
        session.add(
            Match(
                match_id=row["match_id"],
                source=row["source"],
                league=row["league"],
                kickoff_utc=row["kickoff_utc"],
                home_team_id=teams[row["home"]].id,
                away_team_id=teams[row["away"]].id,
                status="finished",
            )
        )
    session.flush()
    for row in games:
        session.add(
            Result(
                **{
                    key: row[key]
                    for key in (
                        "match_id",
                        "home_goals",
                        "away_goals",
                        "available_utc",
                        "available_source",
                    )
                }
            )
        )


@pytest.mark.parametrize(
    ("league", "scope", "protocol", "official_source"),
    [
        ("欧冠", ["欧冠"], "legacy", "fd"),
        ("欧冠", ["欧冠"], None, "fd"),
        ("韩职", None, "cutoff", "jc"),
        ("欧冠", None, "cutoff", "fd"),
        ("瑞超", None, "cutoff", "fd"),
    ],
    ids=[
        "legacy-dated-pool",
        "unlinked-pool",
        "cutoff-domestic",
        "plain-domestic",
        "actual-results",
    ],
)
def test_read_retains_raw_history_and_obeys_existing_source_policy(
    tmp_path, league, scope, protocol, official_source
):
    engine = get_engine(tmp_path / "results.db")
    init_db(engine)
    official_id = f"{official_source}:official"
    params = dict(
        league=league,
        source=f"apif,{official_source}",
        training_leagues=scope,
        source_selection=protocol,
    )
    opaque = dict(placeholder(), league=league)
    games = [
        opaque,
        game(official_id, "甲队", "乙队", offset="1h", league=league),
    ]
    if protocol == "legacy":
        games.extend(
            [
                game("fd:anchor", "丙队", "丁队", league=league, offset="-10D"),
                game("apif:anchor", "丙队", "丁队", league=league, offset="-10D"),
            ]
        )
    with session_scope(engine) as session:
        insert_games(session, games)
        if protocol == "legacy":
            assert record_result_link(
                session,
                session.get(Match, "apif:anchor"),
                session.get(Match, "fd:anchor"),
                KICKOFF - pd.Timedelta(days=9),
            )
        history = read_history(session, **params)
        assert {"apif:opaque", official_id} <= set(history.match_id)
        assert EXCLUSIONS not in history.attrs
        assert history.attrs.get("legacy_source_policy", False) == (protocol == "legacy")
        assert history.attrs.get("linked_source_selection", False) == (
            protocol == "legacy" or league in {"韩职", "瑞超"}
        )
        selected = select_training_history(history, CUTOFF)
        assert "apif:opaque" not in set(selected.match_id)
        assert official_id in set(selected.match_id)
        if league == "瑞超":
            assert selected.attrs["unverified_source_rows"] == ["apif:opaque"]
            assert EXCLUSIONS not in selected.attrs
        else:
            assert [row["match_id"] for row in selected.attrs[EXCLUSIONS]] == ["apif:opaque"]
            session.get(Match, "apif:opaque").home_team_id = session.scalar(
                select(Team.id).where(Team.name == "甲队")
            )
            session.get(Match, "apif:opaque").away_team_id = session.scalar(
                select(Team.id).where(Team.name == "乙队")
            )
            assert_guard_error(lambda: read_history(session, **params), "apif:opaque", official_id)
    engine.dispose()


def test_direct_pooled_fit_uses_its_cutoff_and_keeps_the_original_guard():
    official = game("fd:official", "甲队", "乙队", offset="1h", available_utc=CUTOFF)
    history = pd.DataFrame([*retained_games(), placeholder(), official])
    early = DixonColes(pooled=True).fit(history, as_of=CUTOFF)
    late = DixonColes(pooled=True).fit(history, as_of=CUTOFF + pd.Timedelta(days=1))
    assert early.training_source_counts == {"apif": 1, "fd": 12}
    assert late.training_source_counts == {"fd": 13}

    history.loc[history.match_id.eq("apif:opaque"), ["home", "away"]] = ["甲队", "乙队"]
    assert_guard_error(
        lambda: DixonColes(pooled=True).fit(history, as_of=CUTOFF),
        "apif:opaque",
        "fd:official",
    )


@pytest.mark.parametrize("linked", [False, True])
def test_backtest_fits_later_fold_and_counts_excluded_label_as_unavailable(linked):
    fd = game("fd:official", "甲队", "乙队", offset="1h")
    later = game("fd:next-fold", "乙队", "甲队", offset="3D")
    history = pd.DataFrame([*retained_games(), placeholder(), fd, later])
    if linked:
        history.attrs["linked_source_selection"] = True
    backtest = evaluate(history, {}, since=KICKOFF, as_of=CUTOFF, target_leagues=["欧冠"])
    assert backtest["in_period"] == 3
    assert backtest["unavailable_labels"] == 1
    assert [row["status"] for row in backtest["folds"]] == ["fitted", "fitted"]
    assert backtest["folds"][-1]["training_games"] == 13
    assert [row["match_id"] for row in backtest["predictions"]] == ["fd:official", "fd:next-fold"]


def test_standalone_training_records_exact_cutoff_exclusions(tmp_path):
    db = tmp_path / "results.db"
    engine = get_engine(db)
    init_db(engine)
    official = game("fd:official", "甲队", "乙队", offset="1h")
    with session_scope(engine) as session:
        insert_games(session, [*retained_games(), placeholder(), official])
        history = read_history(session, "欧冠", "apif,fd")
    engine.dispose()
    report = train(
        db=db,
        league="欧冠",
        source="apif,fd",
        since=KICKOFF,
        as_of=CUTOFF,
        output=tmp_path / "model.pkl",
    )
    assert report[EXCLUSIONS] == select_training_history(history, CUTOFF).attrs[EXCLUSIONS]
    assert report["training_rows"] == 13
