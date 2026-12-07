"""T170 uses only cutoff-visible transfer and month-start appearance evidence."""

import json
import sqlite3
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256

import pytest

from test_t141_people_store import content, sample
from test_t155_people_identity import APPROVAL
from test_t164_players import _HOME, _past_players, _store, _team
from test_t164_players import injury_database as injury_database
from zucai.db import get_engine, init_db, session_scope
from zucai.models import ApifFixtureIndex, Match, Result, Team
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.t164_context import PersonnelAdapter
from zucai.predict.goal_pricing.t164_players import PlayerHistory, _Squads, _TeamMatch
from zucai.predict.goal_pricing.t170_transfers import (
    TransferHistory,
    TurnoverAdapter,
    _chain,
    _Transfer,
)
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory
from zucai.stats_audit import AUDIT_FILE, write_audit
from zucai.stats_people_identity import APPROVAL_SNAPSHOT
from zucai.stats_people_store import migrate_people, parse_people

AT = "2024-09-10T11:00:00Z"
TARGET = {"home_id": 1, "away_id": 2, "kickoff_utc": "2024-09-10T12:00:00Z"}
MANIFEST = "a" * 64


def move(player, day, source, destination, *, available=None, suspicious=False, source_reason=None):
    return _Transfer.read(
        {
            "player_id": player,
            "transfer_date": day,
            "available_utc": available
            or f"{date.fromisoformat(day) + timedelta(days=1)}T00:00:00Z",
            "availability_basis": "captured" if available else "transfer_date_backfill",
            "current_from_team_id": source,
            "current_to_team_id": destination,
            "from_team_resolution_code": source_reason
            or ("missing_provider_team_id" if source is None else None),
            "to_team_resolution_code": "no_approved_binding" if destination is None else None,
            "suspicious_date": suspicious,
        }
    )


class Personnel:
    first_strength_cutoff = utc("2024-01-01T00:00:00Z")

    def __init__(self, appearances, scores):
        self.appearances, self.scores = appearances, scores
        self.months = []

    def squads(self, month, *, half_life_days, lineup_matches, **options):
        self.months.append(month)
        teams = {
            team: [
                _TeamMatch(utc(kickoff), minutes, ())
                for kickoff, minutes in sorted(rows)
                if utc(kickoff) < month
            ]
            for team, rows in self.appearances.items()
        }
        return _Squads(self.scores, teams, month, half_life_days, lineup_matches)


def history(rows, covered=(1, 2, 3)):
    return TransferHistory(
        rows,
        coverage={"covered_team_ids": sorted(covered)},
        provenance={
            "people_manifest_sha256": MANIFEST,
            "identity": {"origin": "fixture", "sha256": "b" * 64},
        },
    )


def adapt(rows, *, appearances=None, scores=None, covered=(1, 2, 3)):
    return TurnoverAdapter(
        history(rows, covered),
        Personnel(appearances or {}, scores or {}),
        regularization=1,
        half_life_days=10,
        shrinkage_minutes=0,
    )


def test_pretransfer_prefix_current_strength_and_rolling_ratio_by_hand():
    left = move(11, "2024-08-15", 1, 2)
    joined = move(13, "2024-08-15", 2, 1)
    data = adapt(
        [joined, left],
        appearances={
            1: [
                ("2024-08-01T12:00:00Z", {11: 90}),
                ("2024-08-11T12:00:00Z", {11: 45}),
                ("2024-08-21T12:00:00Z", {13: 60}),
            ],
            2: [("2024-08-11T12:00:00Z", {13: 100})],
        },
        scores={11: (2, 4), 13: (3, 6)},
    )
    result = data.features(TARGET, AT, threshold=0.15, discount=0.5)
    team = result["home"]
    assert team["transfer_out"][0]["importance"] == pytest.approx(2 / 3)
    assert team["transfer_in"][0]["importance"] == 1
    assert team["loss"] == pytest.approx({"attack": 4 / 7, "defense": 8 / 7})
    assert team["gain"] == pytest.approx({"attack": 13 / 7, "defense": 26 / 7})
    assert team["turnover_ratio"] == pytest.approx((2 / 3 + 1) / 11)
    assert team["change_day_ratio"] == team["turnover_ratio"]
    assert team["change_day"] == "2024-08-15T00:00:00+00:00" and team["discount_applied"]
    assert data.change_dates(AT, 0.15) == dict.fromkeys((1, 2), datetime(2024, 8, 15, tzinfo=UTC))
    assert data.change_dates(AT, 0.25) == {}
    assert data.has_player_history(TARGET, AT)
    assert len(data.personnel.months) == 1


def test_last_involving_move_excludes_future_corrections_and_uses_training_kickoff():
    events = [
        move(11, "2024-08-01", 1, 2),
        move(11, "2024-08-02", 2, 1),  # Returned before cutoff.
        move(12, "2024-08-03", 1, 2),
        move(12, "2024-08-04", 2, 1, available="2024-09-11T00:00:00Z"),
        move(13, "2024-08-05", 1, 2),
        move(13, "2024-08-06", 2, 3),  # No involvement with team 1.
        move(14, "2024-08-07", 2, 1),
        move(14, "2024-08-08", 1, 3),  # Arrived and then left.
        move(15, "2024-08-09", 2, 1),
        move(15, "2024-08-10", 1, 3, available="2024-09-12T00:00:00Z"),
        move(16, "2024-09-07", 1, 2, available=AT),
        move(17, "2024-09-10", 1, 2),
        move(18, "2024-09-11", 1, 2, available="2024-09-01T00:00:00Z"),
        move(19, "1926-02-01", 1, 2, suspicious=True),
    ]
    adapter = adapt(
        events,
        appearances={1: [("2024-07-31T12:00:00Z", {12: 90, 13: 90, 14: 90})]},
        scores={12: (2, 4), 13: (1, 2), 14: (1, 1)},
    )
    result = adapter.features(TARGET, AT)
    assert [row["player_id"] for row in result["home"]["transfer_out"]] == [12, 13, 14]
    assert [row["player_id"] for row in result["home"]["transfer_in"]] == [11, 15]
    assert result["suspicious_date_rows"] == 1
    assert result["home"]["loss"]["attack"] == 4
    earlier = dict(TARGET, kickoff_utc="2024-08-04T12:00:00Z")
    train = adapter.features(earlier, AT, evidence=False)
    assert train["home"]["loss"] == {"attack": 2, "defense": 4}


def test_missing_scores_minutes_and_unresolved_origins_stay_distinct():
    events = [
        move(11, "2024-08-20", None, 1),
        move(12, "2024-08-21", None, 1, source_reason="no_approved_binding"),
        move(13, "2024-08-22", 1, None),
        move(14, "2024-08-23", 2, 1),
        move(15, "2024-08-24", 2, 1),
        move(16, "2024-08-24", 2, 1),
    ]
    result = adapt(
        events,
        covered=(1,),
        appearances={
            1: [("2024-08-25T12:00:00Z", {14: 90, 15: 90})],
            2: [("2024-08-15T12:00:00Z", {14: 45, 15: 45, 16: 90})],
        },
        scores={11: (1, 1), 12: (1, 1), 13: (1, 1), 14: (1, 1), 16: (3, 4)},
    ).features(TARGET, AT)
    counts = result["home"]["counts"]
    assert counts["unresolved_origin"] == {"missing_provider_team_id": 1, "no_approved_binding": 1}
    assert counts["missing_player_strength"] == {"transfer_in": 1}
    assert counts["missing_appearances"] == {"transfer_out": 1}
    assert result["unresolved_sides"] == {
        "from": {"missing_provider_team_id": 1, "no_approved_binding": 1},
        "to": {"no_approved_binding": 1},
    }
    assert result["home"]["gain"] == {"attack": 3, "defense": 4}
    assert result["away"]["coverage_reason"] == "people_table_missing_for_team"
    assert result["away"]["transfer_out"] == []
    assert result["away"]["loss"] == {"attack": 0, "defense": 0}
    no_scores = adapt(events, appearances={1: [("2024-08-01T12:00:00Z", {13: 90})]})
    early = no_scores.features(TARGET, AT)["home"]
    assert early["gain"] == early["loss"] == {"attack": 0, "defense": 0}
    assert early["turnover_ratio"] == 0 and early["transfer_out"][0]["importance"] == 0


def test_real_transfer_sample_removes_three_missing_opposite_duplicates():
    rows, rejected = parse_people(
        content("transfers-47"), endpoint="transfers", provider_team_id=47
    )
    assert not rejected
    expected = {
        (273757, "2025-07-01"): (261, 47),
        (293163, "2025-12-31"): (75, 47),
        (293163, "2026-01-01"): (47, 1338),
    }
    for (player, day), route in expected.items():
        records = [
            move(player, day, row["from_provider_team_id"], row["to_provider_team_id"])
            for row in rows
            if (row["player_id"], row["transfer_date"]) == (player, day)
        ]
        assert len(records) == 2
        (resolved,) = _chain(records)
        assert (resolved.source, resolved.destination) == route


def test_same_day_unique_chain_and_ambiguous_paths():
    day = "2024-08-18"
    records = [
        move(10, day, 1, 3),
        move(10, day, 2, 1),
        move(11, day, 1, 2),
        move(11, day, 1, 3),
        move(12, day, 1, 2),
        move(12, day, 2, 1),
    ]
    team = adapt(records).features(TARGET, AT)["home"]
    assert team["transfer_in"] == []
    assert [row["player_id"] for row in team["transfer_out"]] == [10]
    assert team["transfer_out"][0]["current_to_team_id"] == 3
    assert team["counts"]["ambiguous_same_day_players"] == 2


def test_transfer_windows_and_sensitivity_do_not_change_historical_coverage():
    records = [move(11, "2024-01-01", 1, 2), move(12, "2024-04-29", 2, 1)]
    data = adapt(
        records,
        appearances={
            1: [("2023-12-02T12:00:00Z", {11: 90})],
            2: [("2023-12-02T12:00:00Z", {12: 90})],
        },
        scores={11: (1, 1), 12: (1, 1)},
    )
    # Exactly 119 days earlier remains in the rolling history, then the two ages expire.
    assert data.change_dates(AT, 0.15) == {
        1: datetime(2024, 4, 29, tzinfo=UTC),
        2: datetime(2024, 4, 29, tzinfo=UTC),
    }
    end = "2025-09-10T11:00:00Z"
    old = data.features(dict(TARGET, kickoff_utc=end), end, threshold=0.15)["home"]
    assert old["change_day"] == "2024-04-29T00:00:00+00:00"
    assert old["turnover_ratio"] == 0 and old["transfer_out"] == old["transfer_in"] == []
    earlier = utc("2024-01-06T00:00:00Z")
    assert list(data.history._movements(1, earlier))
    delayed = data.history.delayed()
    assert not list(delayed._movements(1, earlier))
    assert delayed.coverage == data.history.coverage


def _seed_projection(database, approved, *, capture, transfer=False):
    engine = get_engine(database)
    init_db(engine)
    migrate_people(engine)
    teams = {provider: provider + 10000 for provider in (47, 75, 261, 1338, 888)}
    with session_scope(engine) as session:
        session.add_all(
            Team(id=local, name=f"Team {provider}", aliases=[f"apif:英超:team:{provider}"])
            for provider, local in teams.items()
        )
        session.flush()
        for provider, local in teams.items():
            if provider != 888:
                session.add(
                    Match(
                        match_id=f"apif:{provider}",
                        league="英超",
                        source="apif",
                        home_team_id=local,
                        away_team_id=teams[888],
                        kickoff_utc=capture,
                    )
                )
        if transfer:
            sample(session, "transfers-47", "transfers", at=capture, bootstrap=True)
    engine.dispose()
    path = database.parent / "approvals.json"
    path.write_text(
        json.dumps(
            {
                "英超": {
                    str(provider): dict(APPROVAL, canonical=f"Team {provider}")
                    for provider in approved
                }
            }
        )
    )
    return path, teams


def _receipt(provider, captured, outcome):
    return dict(
        endpoint="transfers",
        record_key=f"team:{provider}:capture:{captured.isoformat()}",
        outcome=outcome,
        captured_utc=captured.isoformat(),
    )


def test_read_once_uses_frozen_identity_receipts_and_audit_parts(tmp_path, monkeypatch):
    from zucai.predict.goal_pricing import t170_transfers

    database = tmp_path / "data/feeds.db"
    database.parent.mkdir()
    capture = datetime(2026, 12, 5, 8, 30, tzinfo=UTC)
    approvals, teams = _seed_projection(
        database, (47, 75, 261, 1338), capture=capture, transfer=True
    )
    monkeypatch.setattr("zucai.stats_audit.AUDIT_PART_BYTES", 256)
    audit = database.parent / AUDIT_FILE
    write_audit(
        audit,
        [
            _receipt(47, capture, "ok"),
            _receipt(75, capture, "empty"),
            _receipt(261, capture, "partial"),
            _receipt(1338, capture, "error"),
            _receipt(888, capture, "ok"),
        ],
    )
    assert (audit.with_suffix("") / "000001.csv").is_file()
    original, calls = t170_transfers.people_as_of, []

    def once(*args, **kwargs):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(t170_transfers, "people_as_of", once)
    cutoff = "2026-02-01T00:00:00Z"
    replay = TransferHistory.read(
        database, cutoff, manifest_sha256=MANIFEST, aliases_path=approvals
    )
    assert len(calls) == 1 and calls[0][1]["endpoint"] == "transfers"
    assert replay.coverage["covered_team_ids"] == sorted(teams[i] for i in (47, 75, 261))
    assert replay.coverage["captured_provider_teams"] == 4
    assert replay.coverage["coverage_unresolved_by_reason"] == {"no_approved_binding": 1}
    projected = [
        row for row in replay._rows if row.source == teams[1338] or row.destination == teams[1338]
    ]
    assert projected  # Transferred to/from, but its own capture never succeeded.
    contents = database.read_bytes()
    daily = TransferHistory.read(
        database, cutoff, manifest_sha256=MANIFEST, aliases_path=approvals, daily=True
    )
    assert daily.coverage["covered_team_ids"] == []
    assert database.read_bytes() == contents
    replay.delayed().truncated(cutoff)
    assert len(calls) == 2


def test_independent_earlier_transfer_database_gives_identical_input(tmp_path):
    archive = tmp_path / "all"
    archive.mkdir()
    database = archive / "feeds.db"
    capture = datetime(2026, 12, 5, 8, 30, tzinfo=UTC)
    approvals, teams = _seed_projection(
        database, (47, 75, 261, 1338), capture=capture, transfer=True
    )
    audit = archive / AUDIT_FILE
    write_audit(audit, [_receipt(47, capture, "ok")])
    before = "2025-07-20T00:00:00Z"
    cutoff = utc(before)
    full = TransferHistory.read(
        database, "2026-12-10T00:00:00Z", manifest_sha256=MANIFEST, aliases_path=approvals
    )
    cropped_path = archive / "earlier.db"
    with sqlite3.connect(database) as initial, sqlite3.connect(cropped_path) as cropped:
        initial.backup(cropped)
        cropped.execute(
            "DELETE FROM player_transfers WHERE julianday(available_utc) >= julianday(?)", (before,)
        )
    early = TransferHistory.read(
        cropped_path, cutoff, manifest_sha256=MANIFEST, aliases_path=approvals
    )
    player_month = Personnel({}, {})
    target = dict(home_id=teams[47], away_id=teams[75], kickoff_utc="2025-07-23T00:00:00Z")
    payloads = [
        TurnoverAdapter(
            history, player_month, regularization=1, half_life_days=180, shrinkage_minutes=0
        ).features(target, cutoff)
        for history in (full, early)
    ]
    assert json.dumps(payloads[0], sort_keys=True) == json.dumps(payloads[1], sort_keys=True)
    assert payloads[0]["home"]["transfer_in"]
    assert not (
        {"captured_utc", "api_updated", "type_text", "last_captured_utc", "id"}
        & payloads[0]["home"]["transfer_in"][0].keys()
    )


def test_daily_recalculation_pins_older_approval_while_replay_uses_its_fixed_version(
    tmp_path, monkeypatch
):
    database = tmp_path / "feeds.db"
    capture = datetime(2026, 12, 5, 8, 30, tzinfo=UTC)
    initial, teams = _seed_projection(database, (47,), capture=capture, transfer=True)
    frozen = tmp_path / APPROVAL_SNAPSHOT
    frozen.parent.mkdir(parents=True, exist_ok=True)
    frozen.write_bytes(initial.read_bytes())
    frozen_sha = sha256(frozen.read_bytes()).hexdigest()
    (tmp_path / "feed_manifest.json").write_text(
        json.dumps({"files": {APPROVAL_SNAPSHOT: frozen_sha}})
    )
    write_audit(tmp_path / AUDIT_FILE, [_receipt(47, capture, "ok")])
    cutoff = "2026-12-05T10:00:00Z"
    original = TransferHistory.read(database, cutoff, manifest_sha256=MANIFEST, daily=True)
    changed = json.loads(initial.read_bytes())
    changed["英超"]["75"] = dict(APPROVAL, canonical="Team 75", approved_utc="2026-12-07T00:00:00Z")
    initial.write_text(json.dumps(changed))
    monkeypatch.setattr("zucai.stats_people_identity.ALIASES", initial)
    repeated = TransferHistory.read(database, cutoff, manifest_sha256=MANIFEST, daily=True)
    assert repeated.provenance == original.provenance
    assert repeated.provenance["identity"] == {"origin": "database_snapshot", "sha256": frozen_sha}
    assert repeated._rows == original._rows
    replay = TransferHistory.read(database, cutoff, manifest_sha256=MANIFEST, aliases_path=initial)
    assert any(row.source == teams[75] for row in replay._rows)
    assert all(row.source != teams[75] for row in original._rows)


def test_actual_monthly_squads_ignore_late_player_rows_and_new_team_debut(
    injury_database, tmp_path
):
    database = injury_database
    cutoff = "2024-09-02T11:00:00Z"
    _past_players(database)
    engine = get_engine(database)
    with session_scope(engine) as session:
        kickoff = "2024-08-27T12:00:00Z"
        for match_id in ("fd:homeprev", "jc:homeprev"):
            session.get(Match, match_id).kickoff_utc = kickoff
        session.get(Result, "fd:homeprev").available_utc = "2024-08-27T15:00:00Z"
        index = session.get(ApifFixtureIndex, "101")
        index.kickoff_utc = kickoff
        fixture = index.evidence["fixture"]
        index.evidence = {
            "fixture": {**fixture, "fixture": {**fixture["fixture"], "date": kickoff}}
        }
    engine.dispose()
    # The same old fixture contains evidence relevant to all three cases: 10 left team 1
    # later, 32 joined from team 3 later, and 31 played for the new club after joining.
    _store(
        database,
        "players",
        "101",
        [_team(1, (*_HOME[1:], 31), 18), _team(3, (32, *range(40, 50)), 5)],
        "2024-09-03T09:00:00Z",
    )
    known = [
        move(10, "2024-08-28", 1, 2),
        move(31, "2024-08-23", 3, 1),
        move(32, "2024-08-28", 3, 1),
    ]
    late = move(10, "2024-09-02", 2, 1, available="2024-09-11T00:00:00Z")

    def features(path, rows):
        corpus = load_corpus(path)
        past = corpus.view(cutoff, extended_technical=True)
        personnel = PersonnelAdapter(
            corpus, PlayerHistory.read(path), TechnicalFormHistory(past, corpus), {}
        )
        return TurnoverAdapter(
            history(rows),
            personnel,
            regularization=1,
            half_life_days=180,
            shrinkage_minutes=0,
        ).features(TARGET, cutoff)

    cropped_path = tmp_path / "earlier-player-data.db"
    with sqlite3.connect(database) as initial, sqlite3.connect(cropped_path) as cropped:
        initial.backup(cropped)
        cropped.execute(
            "DELETE FROM match_lineups WHERE julianday(available_utc) >= julianday(?)", (cutoff,)
        )
    full = features(database, [*known, late])
    pruned = features(cropped_path, known)
    assert json.dumps(full, sort_keys=True) == json.dumps(pruned, sort_keys=True)
    team = full["home"]
    assert team["transfer_out"][0]["player_id"] == 10
    assert team["transfer_out"][0]["importance"] == 1
    assert [row["importance"] for row in team["transfer_in"]] == [1, 1]
    assert [row["team_minutes_share"] for row in team["transfer_in"]] == [0, 0]
    assert team["gain"]["attack"] == 0  # The original team registered no shots in the known game.

    # Timing is the only change in this counterfactual, so these data could have mattered.
    with sqlite3.connect(database) as changed:
        changed.execute(
            """
            UPDATE match_lineups SET captured_utc = ?, available_utc = ?
            WHERE provider_fixture_id = '101'
        """,
            ("2024-08-27T15:01:00Z", "2024-08-27T15:01:00Z"),
        )
    timely = features(database, known)["home"]
    assert timely["transfer_out"][0]["importance"] < 1
    assert timely["transfer_in"][0]["team_minutes_share"] > 0
