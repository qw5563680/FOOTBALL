"""T186 supplement 12: per-side ownership and the read-only APIF batch check."""

import json
import logging
import sqlite3
from contextlib import closing

import pytest

from test_t155_people_identity import CUTOFF, _base_rows, _people, _save, _teams
from test_t186_identity_splits import APPROVED, NOW, PID, TARGET, _approve
from test_t186_identity_splits import split as split
from zucai import identity_people_check
from zucai.db import get_engine, session_scope
from zucai.identity_splits import propose
from zucai.sources import apif_identity_guard
from zucai.sources.apif_reconcile import reconcile
from zucai.stats_people_identity import PeopleIdentity
from zucai.stats_people_store import people_as_of

OPPONENT = 95912


def _exclude(path, *matches, league=TARGET):
    rule = dict(
        APPROVED,
        league=league,
        team_id=PID,
        approved_by="qw5563680",
        evidence=[dict(kind="synthetic")],
        reason="离线排除样本",
    )
    if matches:
        rule["match_ids"] = list(matches)
    _save(path, dict(version=1, exclusions=[rule]))


def _empty(path):
    _save(path, dict(version=1, exclusions=[]))


def _read(db, aliases):
    engine = get_engine(db)
    try:
        with session_scope(engine) as session:
            resolver = PeopleIdentity(session, aliases_path=aliases)
            rows = people_as_of(session, CUTOFF, identity=resolver)
            return rows, resolver.observations
    finally:
        engine.dispose()


@pytest.fixture
def merged(split, tmp_path, monkeypatch):
    db, aliases = split
    exclusions = tmp_path / "held.json"
    monkeypatch.setattr(apif_identity_guard, "EXCLUSIONS_PATH", exclusions)
    _exclude(exclusions, "apif:102")
    # Neither the canonical local ID nor NULL is the provisional row ID 3.
    _people(db, provider=int(PID), old=1, second=OPPONENT, second_local=None, league=TARGET)
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("UPDATE team_squad_snapshots SET team_id=NULL")
    before = tmp_path / "before/feeds.db"
    before.parent.mkdir()
    before.write_bytes(db.read_bytes())
    plan = propose(db, NOW, aliases_path=aliases)
    assert plan["trial"]["applied"][0]["match_ids"] == ["apif:101", "apif:103"]
    _approve(aliases, plan["entries"][TARGET][PID])
    mapping = json.loads(aliases.read_bytes())
    mapping[TARGET][str(OPPONENT)] = dict(canonical="乙队", **APPROVED)
    _save(aliases, mapping)
    assert reconcile(db, "partial")["rekeyed_matches"] == 2
    return before, db, aliases, exclusions, plan


def test_held_fixture_counts_for_opponent_and_only_held_side_is_ignored(merged):
    _, db, aliases, exclusions, _ = merged
    rows, seen = _read(db, aliases)
    assert _teams(rows) == (1, 2, 1, 1)
    assert set(seen[int(PID)]) == {(TARGET, 1)}
    assert len(seen[int(PID)][TARGET, 1]) == 2
    assert len(seen[OPPONENT][TARGET, 2]) == 3

    _exclude(exclusions, "apif:101")  # indexed row, 102 now disputes the owner again
    rows, seen = _read(db, aliases)
    assert len(seen[int(PID)][TARGET, 1]) == 1
    assert len(seen[int(PID)][TARGET, 3]) == 1
    assert len(seen[OPPONENT][TARGET, 2]) == 3
    assert _teams(rows) == (None, 2, None, None)

    _exclude(exclusions)
    rows, seen = _read(db, aliases)
    assert not seen.get(int(PID))
    assert len(seen[OPPONENT][TARGET, 2]) == 3
    assert rows["coach_tenures"][0]["team_resolution_code"] == "missing_current_team"

    _exclude(exclusions, league="另一赛事")
    rows, seen = _read(db, aliases)
    assert len(seen[int(PID)][TARGET, 1]) == 2
    assert rows["coach_tenures"][0]["team_resolution_code"] == "ambiguous_team_owner"


def test_empty_list_preserves_the_three_t155_projections(merged):
    _, db, aliases, exclusions, _ = merged
    _empty(exclusions)
    rows, _ = _read(db, aliases)
    # The pre-supplement T155 result keeps both owners for 95911, but just one for 95912.
    expected = _base_rows(rows)
    for table, records in expected.items():
        row = records[0]
        prefix = "from_" if table == "player_transfers" else ""
        row[f"current_{prefix}team_id"] = None
        row[prefix + "team_resolution_code"] = "ambiguous_team_owner"
        row[prefix + "team_resolution_reason"] = "同一个供应商编号对应多支候选球队"
    expected["player_transfers"][0].update(
        current_to_team_id=2, to_team_resolution_code=None, to_team_resolution_reason=None
    )
    baseline = json.dumps(expected, sort_keys=True).encode()
    assert json.dumps(rows, sort_keys=True).encode() == baseline


@pytest.mark.parametrize("invalid", [None, "{}", '{"version": 1, "exclusions": [{}]}'])
def test_unreadable_or_invalid_exclusions_fail_closed(merged, invalid):
    _, db, aliases, exclusions, _ = merged
    if invalid is None:
        exclusions.unlink()
    else:
        exclusions.write_text(invalid, encoding="utf-8")
    rows, _ = _read(db, aliases)
    assert _teams(rows) == (None, None, None, None)
    for table, items in rows.items():
        for side in ("from_", "to_") if table == "player_transfers" else ("",):
            assert items[0][side + "team_resolution_code"] == "invalid_identity_evidence"


def _args(before, db, plan_path, prior, aliases):
    return [
        "--before",
        str(before),
        "--after",
        str(db),
        "--plan",
        str(plan_path),
        "--before-aliases",
        str(prior),
        "--after-aliases",
        str(aliases),
    ]


def test_batch_by_provider_id_and_outside_changes(merged, tmp_path, capsys):
    before, db, aliases, exclusions, plan = merged
    plan_path = _save(tmp_path / "proposals.json", plan)
    prior = _save(tmp_path / "original.json", {})
    args = _args(before, db, plan_path, prior, aliases)
    originals = before.read_bytes(), db.read_bytes()
    assert identity_people_check.main(args) is None
    ok = json.loads(capsys.readouterr().out)
    for table, row in ok["after"].items():
        old = ok["before"][table]
        assert old["records"] == row["records"] == 1
        assert old["sha256"] == row["sha256"]
        assert old["affected"] == old["no_approved_binding"] == 1
        assert row["affected"] == row["projected"] == 1
        assert row["missing_merge_evidence"] == row["ambiguous_team_owner"] == 0
        assert row["other"] == 0 and not row["unresolved_by_provider"]
    transfers = "player_transfers"
    assert ok["before"][transfers]["outside_by_reason"] == {"no_approved_binding": 1}
    assert ok["after"][transfers]["outside_by_reason"] == {"projected": 1}
    assert ok["outside_changes"][transfers] == {str(OPPONENT): 1}

    _empty(exclusions)
    with pytest.raises(SystemExit) as exc:
        identity_people_check.main(args)
    assert exc.value.code == 1
    failed = json.loads(capsys.readouterr().out)
    for row in failed["after"].values():
        assert row["projected"] == 0
        assert row["ambiguous_team_owner"] == 1
        assert row["unresolved_by_provider"] == {PID: {"ambiguous_team_owner": 1}}
    assert (before.read_bytes(), db.read_bytes()) == originals
    with capsys.disabled():
        log = logging.Logger("t186.people")
        log.addHandler(logging.StreamHandler())
        for table in ok["after"]:
            log.info(
                "T186 synthetic %s before=%s after=%s removed=%s outside_changes=%s",
                table,
                ok["before"][table],
                ok["after"][table],
                failed["after"][table]["unresolved_by_provider"],
                ok["outside_changes"][table],
            )


def test_one_failure_and_repeated_approvals(merged, tmp_path, capsys):
    before, db, aliases, _, plan = merged
    moves = plan["trial"]["applied"]
    moves.append(dict(moves[0], league="另一赛事"))
    moves.append(dict(provider_team_id=str(OPPONENT), canonical_team_row_id=2))
    mapping = json.loads(aliases.read_bytes())
    del mapping[TARGET][str(OPPONENT)]
    _save(aliases, mapping)
    path = _save(tmp_path / "plan.json", plan)
    with pytest.raises(SystemExit) as exc:
        identity_people_check.main(_args(before, db, path, aliases, aliases))
    assert exc.value.code == 1
    report = json.loads(capsys.readouterr().out)
    assert sum(row["affected"] - row["projected"] for row in report["after"].values()) == 1
    assert report["after"]["player_transfers"]["unresolved_by_provider"] == {
        str(OPPONENT): {"no_approved_binding": 1}
    }
    moves[1]["canonical_team_row_id"] = 2
    with pytest.raises(ValueError, match="对应多个正式球队"):
        identity_people_check.compare(before, db, plan)
