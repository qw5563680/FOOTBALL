"""T175 rejects fewer unrelated overlaps without changing other duplicate guards."""

from copy import deepcopy
from datetime import datetime, timedelta

import pytest

from test_apif_ingest import DELAY, KEY, SAMPLE, SEEN, WHEN, game, seed, team
from test_apif_ingest import db as db
from zucai.db import session_scope, upsert_match
from zucai.models import Match, Result, Team
from zucai.sources.apif_ingest import import_apif_games


def _mapping(*, both_unknown=False):
    aliases = deepcopy(SAMPLE["aliases"])
    aliases["日职"].pop("552")
    if both_unknown:
        aliases["日职"].pop("551")
    return aliases


def _ingest(session, *, retain=False, both_unknown=False, known=False):
    return import_apif_games(
        session,
        [game()],
        seen=SEEN,
        assume=DELAY,
        imported_utc=SEEN,
        aliases=SAMPLE["aliases"] if known else _mapping(both_unknown=both_unknown),
        retain_results=retain,
    )


def _candidate(
    session,
    source="jc",
    *,
    index=1,
    home_aliases=None,
    away_aliases=None,
    home_name=None,
    away_name=None,
):
    home = Team(name=home_name or f"候选主队{index}", aliases=home_aliases or [])
    away = Team(name=away_name or f"候选客队{index}", aliases=away_aliases or [])
    session.add_all([home, away])
    session.flush()
    key = f"{source}:candidate-{index}"
    upsert_match(
        session,
        writer="test_schedule",
        captured_utc="2026-01-01T00:00:00Z",
        match_id=key,
        source=source,
        league="日职",
        kickoff_utc=WHEN,
        home_team_id=home.id,
        away_team_id=away.id,
        status="finished",
    )
    session.add(
        Result(
            match_id=key,
            home_goals=2,
            away_goals=1,
            available_utc=WHEN + DELAY,
            available_source="published",
        )
    )
    session.flush()
    return key


def _snapshot(session, keys):
    return {
        key: (
            tuple(getattr(session.get(Match, key), c.name) for c in Match.__table__.columns),
            tuple(getattr(session.get(Result, key), c.name) for c in Result.__table__.columns),
        )
        for key in keys
    }


def _blocked(session, report, *, held=False):
    assert report["held_unbound"] == int(held)
    assert report["suspected_duplicates"] == int(not held)
    assert report["rejected_rows"] == report["inserted"] == 0
    assert session.get(Match, KEY) is None and session.get(Result, KEY) is None


@pytest.mark.parametrize("source", ["jc", "fd", "fdorg"])
@pytest.mark.parametrize("retain", [False, True])
@pytest.mark.parametrize("both_unknown", [False, True])
def test_other_scoped_binding_admits_the_original_score_without_linking_or_rewriting(
    db, source, retain, both_unknown
):
    with session_scope(db) as session:
        key = _candidate(session, source, home_aliases=["apif:日职:team:8801"])
        before = _snapshot(session, [key])
        report = _ingest(session, retain=retain, both_unknown=both_unknown)
        assert report["inserted"] == 1
        assert report["held_unbound"] == report["suspected_duplicates"] == 0
        assert session.get(Match, KEY).counterpart_id is None
        score = session.get(Result, KEY)
        assert (score.home_goals, score.away_goals) == (2, 1)
        assert (score.ht_home_goals, score.ht_away_goals) == (1, 0)
        assert score.available_source == ("captured" if retain else "assumed")
        assert datetime.fromisoformat(score.available_utc) == (SEEN if retain else WHEN + DELAY)
        assert _snapshot(session, [key]) == before
        assert _ingest(session, retain=retain, both_unknown=both_unknown)["unchanged"] == 1
        assert _snapshot(session, [key]) == before


def test_three_unrelated_official_matches_do_not_block_an_unbound_observation(db):
    with session_scope(db) as session:
        keys = [
            _candidate(session, index=n, home_aliases=[f"apif:日职:team:{8800 + n}"])
            for n in range(1, 4)
        ]
        before = _snapshot(session, keys)
        report = _ingest(session)
        assert report["inserted"] == 1 and report["suspected_duplicates"] == 0
        assert _snapshot(session, keys) == before


@pytest.mark.parametrize("retain", [False, True])
def test_one_possible_same_official_match_still_holds_after_other_matches_are_excluded(db, retain):
    with session_scope(db) as session:
        seed(session, "jc:same")
        old_score = session.get(Result, "jc:same")
        old_score.home_goals, old_score.away_goals = 2, 1
        team(session, "北港").aliases = ["apif:日职:team:551"]
        keys = ["jc:same", _candidate(session, home_aliases=["apif:日职:team:8801"])]
        before = _snapshot(session, keys)
        _blocked(session, _ingest(session, retain=retain), held=True)
        assert _snapshot(session, keys) == before


@pytest.mark.parametrize("retain", [False, True])
@pytest.mark.parametrize("count", [1, 2])
def test_unbound_candidates_still_block_with_original_one_vs_many_classification(db, retain, count):
    with session_scope(db) as session:
        keys = [_candidate(session, index=n) for n in range(1, count + 1)]
        before = _snapshot(session, keys)
        _blocked(session, _ingest(session, retain=retain, both_unknown=True), held=count == 1)
        assert _snapshot(session, keys) == before


@pytest.mark.parametrize(
    "aliases",
    [
        ["apif:欧罗巴:team:8801"],
        ["apif:team:8801"],
        ["fdorg:日职:team:8801"],
        ["apif:日职:team:0"],
        ["apif:日职:team:08801"],
        ["apif:日职:team:８８０１"],
        ["apif:日职:team:8801-invalid"],
        ["apif:日职:team:8801", "apif:日职:team:8802"],
    ],
)
def test_other_league_global_malformed_and_ambiguous_bindings_cannot_prove_distinctness(
    db, aliases
):
    with session_scope(db) as session:
        _candidate(session, home_aliases=aliases)
        _blocked(session, _ingest(session, both_unknown=True), held=True)


@pytest.mark.parametrize("source", ["fd", "fdorg"])
def test_fd_raw_name_veto_remains_even_with_a_different_scoped_binding(db, source):
    with session_scope(db) as session:
        _candidate(session, source, home_name=game().home_raw, home_aliases=["apif:日职:team:8801"])
        _blocked(session, _ingest(session))


def test_fdorg_placeholder_veto_remains_even_with_a_different_scoped_binding(db):
    with session_scope(db) as session:
        _candidate(
            session, "fdorg", home_name="fdorg:team:8801", home_aliases=["apif:日职:team:8801"]
        )
        _blocked(session, _ingest(session))


def test_shared_canonical_team_veto_is_not_removed_by_the_new_binding_evidence(db):
    with session_scope(db) as session:
        key = _candidate(session, home_aliases=["apif:日职:team:8801"])
        session.get(Match, key).away_team_id = team(session, "北港").id
        _blocked(session, _ingest(session))


@pytest.mark.parametrize("source", ["jc", "fd", "fdorg"])
def test_two_known_sides_keep_the_existing_exact_link_behavior(db, source):
    with session_scope(db) as session:
        key = f"{source}:same"
        seed(session, key)
        before = _snapshot(session, [key])
        report = _ingest(session, known=True)
        assert (
            report[{"jc": "linked_existing", "fd": "linked_fd", "fdorg": "linked_fdorg"}[source]]
            == 1
        )
        assert report["suspected_duplicates"] == report["inserted"] == 0
        assert session.get(Match, KEY) is None
        assert _snapshot(session, [key])[key][1] == before[key][1]


def test_other_apif_id_sharing_a_team_remains_a_conflict(db):
    with session_scope(db) as session:
        key = _candidate(session, "apif", home_aliases=["apif:日职:team:8801"])
        session.get(Match, key).away_team_id = team(session, "北港").id
        report = _ingest(session)
        _blocked(session, report)
        assert "同联赛三小时内已有另一 apif 比赛ID" in report["suspected"][0]["reason"]


@pytest.mark.parametrize(
    "risk", ["score", "reverse", "occupied", "reverse_claim", "fd", "apif", "existing"]
)
def test_only_unbound_substantive_guards_remain_strict(db, risk):
    with session_scope(db) as session:
        seed(session, "jc:same")
        score = session.get(Result, "jc:same")
        score.home_goals, score.away_goals = 2, 1
        incumbent = session.get(Match, "jc:same")
        if risk == "score":
            score.home_goals = 3
        elif risk == "reverse":
            incumbent.home_team_id, incumbent.away_team_id = (
                incumbent.away_team_id,
                incumbent.home_team_id,
            )
        elif risk == "occupied":
            incumbent.counterpart_id = "apif:other"
        elif risk == "reverse_claim":
            seed(session, "jc:earlier", when=WHEN - timedelta(days=1), counterpart=KEY)
        elif risk in {"fd", "apif"}:
            _candidate(session, risk)
        else:
            seed(session, KEY)
        before = _snapshot(session, ["jc:same"])
        report = _ingest(session)
        assert report["held_unbound"] == 0 and report["suspected_duplicates"] == 1
        assert _snapshot(session, ["jc:same"]) == before
        if risk != "existing":
            assert session.get(Match, KEY) is None and session.get(Result, KEY) is None
