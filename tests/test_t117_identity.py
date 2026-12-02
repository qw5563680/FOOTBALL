"""Offline regression tests for exact database identities in the cup bridge."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime

import pytest

from test_cup_identity import identity_inputs
from zucai.db import get_engine, session_scope
from zucai.sources.apif_reconcile import _formal_entry
from zucai.sources.cup_identity import _bridge, resolve_cup_aliases

CONFLICT = "跨联赛的同源数字球队 ID 存在规范名冲突"


def _rename(db, league, stored_alias=True):
    names = [f"apif:{league}:team:9101"]
    if stored_alias:
        names.append("Brighton")
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute(
            "UPDATE teams SET name=?, aliases=? WHERE id=1", ("布赖顿", json.dumps(names))
        )


def _config(name):
    return {"9101": {"canonical": name, "status": "auto_verified"}}


def test_cup_bridge_accepts_recorded_old_name_and_uses_current_database_name(tmp_path):
    db, league, capture, _ = identity_inputs(tmp_path, "apif")
    _rename(db, league)
    formal = {league: _config("Brighton"), "英超": _config("Brighton")}

    runtime = resolve_cup_aliases("apif", db, formal, [capture], tmp_path / "audit")

    assert runtime[league]["9101"]["canonical"] == "布赖顿"
    assert runtime[league]["9102"]["canonical"] == "合成乙"
    assert formal[league]["9101"]["canonical"] == "Brighton"


def test_cup_bridge_keeps_existing_output_without_a_name_disagreement(tmp_path):
    db, league, _, _ = identity_inputs(tmp_path, "apif")
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute(
            "UPDATE teams SET name=?, aliases=? WHERE id=1", ("布赖顿", '["Brighton"]')
        )
    formal = {"英超": _config("Brighton")}
    runtime = _bridge("apif", db, league, {"9101": "Synthetic Alpha"}, formal)

    assert runtime["9101"]["canonical"] == "Brighton"


def test_confirmed_old_name_cannot_hide_a_scoped_reverse_conflict(tmp_path):
    db, league, _, _ = identity_inputs(tmp_path, "apif")
    _rename(db, league)
    other = {
        **_config("Brighton")["9101"],
        "binding_scope": {"leagues": [league], "category": "club/men/senior/first"},
    }
    formal = {league: {"9999": other}, "英超": _config("Brighton")}

    with pytest.raises(ValueError, match="Existing alias conflict"):
        _bridge("apif", db, league, {"9101": "Synthetic Alpha"}, formal)


@pytest.mark.parametrize("known_old_name", ["unknown", "different", "ambiguous"])
def test_bridge_rejects_unresolved_or_different_exact_identities(tmp_path, known_old_name):
    db, league, _, _ = identity_inputs(tmp_path, "apif")
    _rename(db, league, stored_alias=known_old_name == "ambiguous")
    if known_old_name != "unknown":
        with closing(sqlite3.connect(db)) as connection, connection:
            connection.execute("UPDATE teams SET aliases='[\"Brighton\"]' WHERE id=2")

    with pytest.raises(ValueError, match=CONFLICT) as conflict:
        _bridge("apif", db, league, {"9101": "Brighton"}, {"英超": _config("Brighton")})

    assert conflict.value.details == {
        "league": league,
        "team_id": "9101",
        "names": ["Brighton", "布赖顿"],
    }


def test_bridge_isolates_conflicting_cup_when_the_caller_requests_partial_results(tmp_path):
    db, league, capture, _ = identity_inputs(tmp_path, "apif")
    _rename(db, league, stored_alias=False)
    game = capture["games"][0]
    capture["games"].append(
        replace(
            game,
            provider_match_id=game.provider_match_id + 1,
            league="欧协联",
            home_provider_id=9103,
        )
    )
    issues = []

    result = resolve_cup_aliases(
        "apif",
        db,
        {"英超": _config("Brighton")},
        [capture],
        tmp_path / "audit",
        identity_conflicts=issues,
    )

    assert league not in result
    assert "9103" in result["欧协联"]
    assert issues == [{"league": league, "team_id": "9101", "names": ["Brighton", "布赖顿"]}]


def test_conflicting_day_cannot_supply_a_witness_for_the_next_day(tmp_path):
    db, league, capture, _ = identity_inputs(tmp_path, "fdorg")
    official_time = "2024-08-20T23:30:00+00:00"
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute("UPDATE matches SET kickoff_utc=?", (official_time,))
    blocked = replace(capture["games"][0], kickoff_utc=datetime.fromisoformat(official_time))
    later = replace(
        blocked,
        provider_match_id=blocked.provider_match_id + 1,
        home_provider_id=9103,
        away_provider_id=9104,
        kickoff_utc=datetime.fromisoformat("2024-08-21T00:30:00+00:00"),
    )
    capture["games"] = [blocked, later]

    result = resolve_cup_aliases(
        "fdorg",
        db,
        {},
        [capture],
        tmp_path / "audit",
        blocked_dates={league: {"2024-08-20"}},
    )

    assert set(result[league]) == {"9103", "9104"}
    assert result[league]["9103"]["canonical"] is None
    assert result[league]["9104"]["canonical"] is None


def test_formal_reconcile_accepts_the_same_database_team_without_changing_scope(tmp_path):
    db, league, _, _ = identity_inputs(tmp_path, "apif")
    _rename(db, league)
    aliases = {"英超": _config("Brighton"), league: _config("布赖顿")}
    engine = get_engine(db)
    try:
        with session_scope(engine) as session:
            entry, origins = _formal_entry(session, aliases, league, "9101")
            assert entry == aliases[league]["9101"]
            assert set(origins) == {"英超", league}

            aliases["英超"] = _config("合成乙")
            with pytest.raises(ValueError, match=CONFLICT):
                _formal_entry(session, aliases, league, "9101")
    finally:
        engine.dispose()
