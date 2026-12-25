"""T234. Exercise the technical index, archived originals and both injury readers offline."""

import json
from copy import deepcopy

import pytest
from sqlalchemy import delete

from test_injuries_storage import KICKOFF, ingest, rows
from test_injuries_storage import injury_database as injury_database
from test_stats_context import ALIASES, FIX, initial, page, save
from test_stats_context import database as database
from test_stats_link import source
from test_t110_absence_pages import _seal
from test_t181_fixture_links import _bind, _match
from zucai.db import get_engine, session_scope
from zucai.features.injuries import InjuryFeatures
from zucai.models import ApifFixtureIndex, Match, MatchEvent, MatchLineup, MatchStat, Result
from zucai.predict.base import SFC_FIXTURE_SOURCE, utc
from zucai.predict.goal_pricing.absence_history import AbsenceHistory
from zucai.sources.apif_stats import instant
from zucai.stats_context import refresh_context
from zucai.stats_fixture_repair import retry_fixture_links
from zucai.stats_link import link_fixtures, reconcile_technical_match_links
from zucai.stats_link_gaps import LINK_AUDIT
from zucai.stats_match_identity import linked_completed_matches, record_technical_links
from zucai.stats_storage import read_audit

START = instant("2024-10-02T19:00:00Z")
NOW = instant("2026-11-05T12:00:00Z")
LIST_ID = "c500:77"


def _list_row(session, registered=False):
    game = _match(SFC_FIXTURE_SOURCE, 77, kickoff=START)
    session.add(game)
    session.flush()
    if registered:
        session.get(ApifFixtureIndex, "102").match_id = game.match_id
    else:
        session.execute(delete(ApifFixtureIndex))
    session.flush()
    return game


def _link(session):
    raw, meta = source()
    return link_fixtures(
        session, raw, league_id=2, season=2024, aliases=ALIASES, metadata=meta, observed_utc=NOW
    )


def _pair(session, *, proven):
    _bind(session, "fdorg")
    other = _match("fdorg", 2, kickoff=START)
    session.add(other)
    session.flush()
    if proven:
        assert record_technical_links(session, [other, session.get(Match, "jc:1")], NOW) == 1
    return other


def test_a_no_registering_a_list_only_fixture(database):
    with session_scope(get_engine(database)) as s:
        _list_row(s)
        s.delete(s.get(Match, "jc:1"))
        s.flush()
        result = _link(s)
        assert result["linked"] == 0 and result["audit"][0]["reason"] == "候选不全"
        assert not result["audit"][0]["candidates"]


@pytest.mark.parametrize("proven", [False, True])
def test_b_c_proof_does_not_depend_on_list_neighbor(database, proven):
    with session_scope(get_engine(database)) as s:
        _list_row(s)
        _pair(s, proven=proven)
        result = _link(s)
        assert result["proofs"] == int(not proven)
        assert result["linked"] == 1 and s.get(ApifFixtureIndex, "102").match_id == "jc:1"


def test_d_repoint_once_and_preserve_proof_on_later_result(database):
    with session_scope(get_engine(database)) as s:
        old = _list_row(s, True)
        _pair(s, proven=True)
        result = _link(s)
        assert result["linked"] == 1
        [audit] = result["audit"]
        assert audit["reason"] == "repointed_list_fixture" and audit["outcome"] == "linked"
        index = s.get(ApifFixtureIndex, "102")
        assert index.match_id == "jc:1"
        [move] = index.evidence["repoints"]
        assert move == dict(
            from_match_id=LIST_ID,
            to_match_id="jc:1",
            captured_utc=source()[1]["captured_utc"],
            raw_sha256=source()[1]["raw_sha256"],
        )
        evidence = deepcopy(index.evidence)
        assert _link(s)["unchanged"] == 1 and evidence == index.evidence
        assert old.status == "scheduled" and not old.counterpart_id


@pytest.mark.parametrize("model", [MatchStat, MatchEvent, MatchLineup])
def test_e_attached_technical_rows_still_block(database, model):
    with session_scope(get_engine(database)) as s:
        _list_row(s, True)
        values = json.loads((FIX / "t31/store.json").read_bytes())["stat"]
        values.update(
            provider="apif", provider_fixture_id="102", match_id=LIST_ID, provider_team_id=1
        )
        if model is not MatchStat:
            values.pop("stat_key")
            values.pop("unit")
            values.update(raw_value={}, value={})
        if model is MatchLineup:
            values.update(role="starter", captured_before_kickoff=False)
        s.add(model(**values))
        s.flush()
        [audit] = _link(s)["audit"]
        assert audit["detail"] == "既有索引禁止重指向"
        assert s.get(ApifFixtureIndex, "102").match_id == LIST_ID


@pytest.mark.parametrize("case", ["league", "teams", "cancelled", "older", "provider"])
def test_f_incompatible_replacement_still_blocked(database, case):
    with session_scope(get_engine(database)) as s:
        _list_row(s, True)
        target = s.get(Match, "jc:1")
        index = s.get(ApifFixtureIndex, "102")
        if case == "league":
            target.league = "英超"
        if case == "teams":
            target.home_team_id, target.away_team_id = 2, 1
        if case == "cancelled":
            target.status = "cancelled"
        if case == "older":
            index.captured_utc = NOW
        if case == "provider":
            index.away_provider_id = 99
        s.flush()
        assert not _link(s)["linked"] and index.match_id == LIST_ID


def test_g_scored_fd_and_fdorg_select_fd(database):
    with session_scope(get_engine(database)) as s:
        _list_row(s)
        s.delete(s.get(Match, "jc:1"))
        pair = [_match(src, 2, kickoff=START, finished=True) for src in ("fd", "fdorg")]
        s.add_all(pair)
        s.flush()
        assert record_technical_links(s, pair, NOW) == 1
        assert _link(s)["linked"] == 1
        assert s.get(ApifFixtureIndex, "102").match_id == "fd:2"


def test_h_i_list_row_is_neither_a_competitor_nor_a_peer(database):
    with session_scope(get_engine(database)) as s:
        _list_row(s)
        other = _pair(s, proven=False)
        other.status = "finished"
        s.add(
            Result(
                match_id=other.match_id,
                home_goals=1,
                away_goals=0,
                available_utc=NOW,
                available_source="captured",
            )
        )
        s.flush()
        assert _link(s)["proofs"] == 1
        assert linked_completed_matches(s) == {"jc:1", "fdorg:2"}


def test_h_reconcile_anchored_group_with_list_neighbor(database):
    with session_scope(get_engine(database)) as s:
        _list_row(s)
        _bind(s, "apif")
        s.add(_match("apif", 102, kickoff=START, finished=True))
        s.flush()
        s.add(
            Result(
                match_id="apif:102",
                home_goals=1,
                away_goals=0,
                available_utc=NOW,
                available_source="captured",
            )
        )
        s.flush()
        assert reconcile_technical_match_links(s, NOW)["proofs"] == 1
        assert linked_completed_matches(s) == {"jc:1", "apif:102"}


@pytest.mark.parametrize("case", ["present", "missing", "regular"])
def test_n_o_replay_registered_original_and_later_final_page(database, tmp_path, case):
    path = save(
        tmp_path, initial(), url="https://v3.football.api-sports.io/fixtures?league=2&season=2024"
    )
    raw = path.read_bytes()
    meta = json.loads(path.with_suffix(".json.meta.json").read_bytes())
    with session_scope(get_engine(database)) as s:
        if case != "regular":
            _list_row(s, True)
        index = s.get(ApifFixtureIndex, "102")
        index.raw_sha256 = meta["sha256"]
        index.raw_location = str(path)
        index.captured_utc = meta["fetched_at_utc"]
    calls = []

    def archive(location):
        calls.append(location)
        return None if case == "missing" else (raw, meta)

    def retry():
        return retry_fixture_links(
            database, tmp_path / "empty", read_original=archive, observed_utc=NOW
        )

    result = retry()
    assert calls == ([] if case == "regular" else [str(path)])
    assert result["unavailable_originals"] == int(case == "missing")
    assert result["index_updates"] == int(case == "present")
    with session_scope(get_engine(database)) as s:
        index = s.get(ApifFixtureIndex, "102")
        assert index.match_id == (LIST_ID if case == "missing" else "jc:1")
        if case != "present":
            return
        proof = deepcopy(index.evidence["repoints"])
    audit = database.parent / LINK_AUDIT
    [receipt] = read_audit(audit)
    assert receipt["reason"] == "repointed_list_fixture"
    assert retry()["index_updates"] == 0 and read_audit(audit) == [receipt]
    later = tmp_path / "later"
    save(later, page(), captured="2024-10-02T23:00:00Z")
    assert refresh_context(database, later / "raw", str)[0] == 1
    with session_scope(get_engine(database)) as s:
        index = s.get(ApifFixtureIndex, "102")
        assert index.match_id == "jc:1" and index.evidence["repoints"] == proof
        assert index.evidence["fixture"]["fixture"]["status"]["short"] == "FT"


def _injury_index(path, case):
    source = "fd" if case == "cancelled" else SFC_FIXTURE_SOURCE
    key = f"{source}:77"
    with session_scope(get_engine(path)) as s:
        s.add(_match(source, 77, kickoff=instant(KICKOFF), league="英超"))
        s.add(_match("jc", 77, kickoff=instant(KICKOFF), league="英超"))
        s.flush()
        s.get(ApifFixtureIndex, "100").match_id = key
    ingest(path)
    _seal(path)
    before = _counts(path, key)
    with session_scope(get_engine(path)) as s:
        idx = s.get(ApifFixtureIndex, "100")
        idx.match_id = "jc:77"
        old = s.get(Match, key)
        if case == "league":
            old.league = "英冠"
        if case == "teams":
            old.home_team_id, old.away_team_id = 2, 1
        if case == "cancelled":
            old.status = "cancelled"
        if case != "absent":
            move = dict(
                from_match_id=key if case != "different" else "c500:78",
                to_match_id=idx.match_id,
            )
            idx.evidence = dict(idx.evidence, repoints=[move])
    return before


def _counts(path, key):
    cutoff = utc("2024-09-10T11:30:00Z")
    with session_scope(get_engine(path)) as s:
        game = dict(match_id=key, league="英超", home_id=1, away_id=2, kickoff_utc=utc(KICKOFF))
        hist = AbsenceHistory.read(s).cells(game, cutoff, mode="training")
        daily = InjuryFeatures(s).build({"match_id": key}, as_of=cutoff)
        return (
            tuple(hist[side + "_absence"]["missing_n"] for side in ("home", "away")),
            tuple(daily[side]["missing_n"]["value"] for side in ("home", "away")),
        )


def test_k_p_both_readers_keep_the_counts_without_moving_injuries(injury_database):
    path = injury_database
    before = _injury_index(path, "ok")
    original = rows(path)
    assert before == ((2, 1), (2, 1))
    assert _counts(path, "jc:77") == before
    ingest(path, captured="2024-09-10T11:00:00Z")
    _seal(path)
    combined = rows(path)
    assert combined[: len(original)] == original and all(
        row["match_id"] == LIST_ID for row in original
    )
    assert {row["match_id"] for row in combined[len(original) :]} == {"jc:77"}
    assert _counts(path, "jc:77") == before


@pytest.mark.parametrize("case", ["absent", "different", "league", "teams", "cancelled"])
def test_l_history_requires_the_same_former_list_row_and_identity(injury_database, case):
    _injury_index(injury_database, case)
    assert _counts(injury_database, "jc:77")[0] == (None, None)
