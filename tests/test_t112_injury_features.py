"""Read-time identities and exact pre-cutoff pages using the offline T38 samples."""

import shutil

import pytest

from test_injuries_storage import CAPTURE, KICKOFF, document, ingest, receipts, rows
from test_injuries_storage import injury_database as injury_database
from test_injury_features import build
from zucai.db import get_engine, session_scope
from zucai.injuries_storage import AUDIT_NAME, capture_receipt_paths
from zucai.models import ApifFixtureIndex, Match, MatchInjury
from zucai.sources.apif_stats import instant


def change(database, model, key, **fields):
    engine = get_engine(database)
    with session_scope(engine) as session:
        row = session.get(model, key)
        if fields:
            for name, value in fields.items():
                setattr(row, name, value)
        else:
            session.delete(row)
    engine.dispose()


def isolated_database(database, *, audit=True):
    working = database.parent / "isolated/data/experiment.db"
    working.parent.mkdir(parents=True)
    shutil.copyfile(database, working)
    shutil.copytree(
        database.parent / "state/injuries_captures", working.parent / "state/injuries_captures"
    )
    if audit:
        copy_capture_audit(database, working)
    return working


def copy_capture_audit(database, working):
    destination = working.parent / "state/audit"
    destination.mkdir()
    shutil.copyfile(database.parent / "state/audit" / AUDIT_NAME, destination / AUDIT_NAME)


@pytest.mark.parametrize("index_at_read", [False, True])
def test_original_identity_failure_recovers_both_lists(injury_database, index_at_read):
    if index_at_read:
        engine = get_engine(injury_database)
        with session_scope(engine) as session:
            index = session.get(ApifFixtureIndex, "100")
            saved = {
                column.key: getattr(index, column.key)
                for column in ApifFixtureIndex.__table__.columns
            }
        engine.dispose()
    change(injury_database, ApifFixtureIndex, "100")
    assert ingest(injury_database)["unlinked"] == 4
    if index_at_read:
        engine = get_engine(injury_database)
        with session_scope(engine) as session:
            session.add(ApifFixtureIndex(**dict(saved, captured_utc="2024-09-09T11:00:00Z")))
        engine.dispose()

    working = isolated_database(injury_database)
    feature = build(working)
    failure_before_t112 = (
        "unresolved_injury_identity" if index_at_read else "fixture_identity_missing"
    )
    assert feature["home"]["missing_n"]["value"] == 2, (
        failure_before_t112,
        feature["home"]["missing_n"]["missing_reason"],
    )
    assert feature["away"]["missing_n"]["value"] == 1
    assert feature["identity_path"] == ("index+read_time" if index_at_read else "read_time")
    assert feature["sides"]["home"]["status"] == feature["sides"]["away"]["status"] == "已列出"
    assert feature["sides"]["away"]["records"][0]["player_name"] == "Synthetic Away Starter"
    assert feature["page"]["collected_utc"] == "2024-09-09T10:00:00+00:00"
    assert all(row["match_id"] is None and row["side"] is None for row in rows(working))


def test_isolated_receipt_requires_its_audit_catalogue(injury_database):
    ingest(injury_database)
    working = isolated_database(injury_database, audit=False)
    result = build(working)
    assert result["home"]["missing_n"]["missing_reason"] == "capture_receipt_missing"
    copy_capture_audit(injury_database, working)
    result = build(working)
    assert result["home"]["missing_n"]["value"] == 2
    assert result["away"]["missing_n"]["value"] == 1


@pytest.mark.parametrize(
    "variant,reason",
    [
        ("team_collision", "read_time_team_identity_ambiguous"),
        ("fixture_collision", "read_time_fixture_ambiguous"),
        ("clock", "read_time_kickoff_mismatch"),
        ("third_team", "read_time_unexpected_team"),
    ],
)
def test_read_time_uncertainty_never_returns_partial_counts(injury_database, variant, reason):
    change(injury_database, ApifFixtureIndex, "100")
    data = document()
    if variant == "team_collision":
        change(injury_database, ApifFixtureIndex, "103", home_team_id=4)
    elif variant == "fixture_collision":
        other = document()["response"]
        for row in other:
            row["fixture"]["id"] = 999
        data["response"].extend(other)
        data["results"] += len(other)
    elif variant == "clock":
        for row in data["response"]:
            row["fixture"]["date"] = "2024-09-10T16:00:00Z"
    elif variant == "third_team":
        data["response"][-1]["team"]["id"] = 3
    ingest(injury_database, data=data)
    result = build(injury_database)
    for side in ("home", "away"):
        assert result[side]["missing_n"]["missing_reason"] == reason
        assert result[side]["missing_n"]["value"] is None
        assert result["sides"][side] == {"status": "未取得", "records": []}


def test_index_and_read_time_must_agree_on_provider_fixture(injury_database):
    data = document()
    for row in data["response"]:
        row["fixture"]["id"] = 999
    ingest(injury_database, data=data)
    result = build(injury_database)
    assert result["home"]["missing_n"]["missing_reason"] == "read_time_identity_conflict"


def test_row_identity_must_agree_with_target_group(injury_database):
    ingest(injury_database)
    change(injury_database, MatchInjury, rows(injury_database)[0]["id"], match_id="fd:older")
    result = build(injury_database)
    assert result["home"]["missing_n"]["missing_reason"] == "read_time_identity_conflict"
    assert result["away"]["missing_n"]["value"] is None


def test_existing_index_respects_same_group_fdorg_identity(injury_database):
    engine = get_engine(injury_database)
    with session_scope(engine) as session:
        session.add(
            Match(
                match_id="fdorg:target",
                source="fdorg",
                league="英超",
                home_team_id=1,
                away_team_id=2,
                kickoff_utc=KICKOFF,
                status="scheduled",
            )
        )
    engine.dispose()
    change(injury_database, ApifFixtureIndex, "100", match_id="fdorg:target")
    ingest(injury_database)
    result = build(injury_database)
    assert result["identity_path"] == "index"
    assert result["home"]["missing_n"]["value"] == 2
    assert result["sides"]["away"]["records"][0]["match_id"] == "fd:target"


def test_only_index_rows_strictly_before_cutoff_can_supply_team_bindings(injury_database):
    change(injury_database, ApifFixtureIndex, "100", captured_utc=KICKOFF)
    change(injury_database, ApifFixtureIndex, "102", captured_utc=KICKOFF)
    ingest(injury_database)
    result = build(injury_database)
    assert result["home"]["missing_n"]["missing_reason"] == "read_time_team_identity_missing"
    assert result["away"]["missing_n"]["value"] is None


def test_one_side_unlisted_keeps_null_counts_and_selected_page(injury_database):
    change(injury_database, ApifFixtureIndex, "100")
    data = document()
    data["response"].pop()
    data["results"] -= 1
    ingest(injury_database, data=data)
    ingest(injury_database, captured=KICKOFF)
    result = build(injury_database)
    assert result["sides"]["home"]["status"] == "已列出"
    assert result["sides"]["away"] == {"status": "页内有本场但未列出该队", "records": []}
    assert result["away"]["missing_n"]["value"] is None
    assert result["away"]["questionable_n"]["value"] is None
    assert result["page"]["collected_utc"] == "2024-09-09T10:00:00+00:00"


def test_empty_page_distinguishes_fixture_not_listed_from_failure(injury_database):
    data = document()
    data.update(response=[], results=0)
    ingest(injury_database, data=data)
    result = build(injury_database)
    assert result["sides"]["home"] == {"status": "页内没有本场", "records": []}
    assert result["home"]["missing_n"]["value"] is None
    assert result["page"]["raw_sha256"]


def test_unapproved_league_reports_no_injury_source(injury_database):
    change(injury_database, Match, "fd:target", league="欧冠")
    result = build(injury_database)
    assert result["home"]["missing_n"]["missing_reason"] == "no_injury_source_for_league"


def test_later_daily_page_supplies_its_own_pregame_clock_for_unchanged_rows(injury_database):
    ingest(injury_database, daily=False, captured=CAPTURE)
    ingest(injury_database, captured="2024-09-09T11:00:00Z")
    result = build(injury_database)
    assert result["home"]["missing_n"]["value"] == 2
    assert result["away"]["missing_n"]["value"] == 1
    assert result["page"]["collected_utc"] == "2024-09-09T11:00:00+00:00"
    assert (
        build(injury_database, as_of="2024-09-09T11:00:00Z")["home"]["missing_n"]["value"] is None
    )
    assert build(injury_database, mode="backfill_replay")["home"]["missing_n"]["value"] == 2


def test_newer_backfilled_page_does_not_displace_latest_daily_capture(injury_database):
    ingest(injury_database)
    data = document()
    data["response"][0]["player"]["type"] = "Questionable"
    ingest(injury_database, data=data, daily=False, captured="2024-09-09T11:00:00Z")
    result = build(injury_database)
    assert result["home"]["missing_n"]["value"] == 2
    assert result["away"]["missing_n"]["value"] == 1
    assert result["page"]["collected_utc"] == "2024-09-09T10:00:00+00:00"


def test_latest_corrupt_receipt_does_not_fall_back_to_an_older_list(injury_database):
    ingest(injury_database)
    older = set(capture_receipt_paths(injury_database.parent))
    ingest(injury_database, captured="2024-09-09T11:00:00Z")
    (latest,) = set(capture_receipt_paths(injury_database.parent)) - older
    latest.write_bytes(latest.read_bytes() + b"truncated or corrupted")
    result = build(injury_database)
    assert result["page"] is None
    assert result["home"]["missing_n"]["missing_reason"] == "incomplete_capture"
    assert result["home"]["missing_n"]["value"] is None


def test_selected_whole_page_source_survives_unchanged_version_reuse(injury_database):
    ingest(injury_database)
    data = document()
    data["response"][0]["player"]["reason"] = "Groin Injury"
    ingest(injury_database, data=data, captured="2024-09-09T11:00:00Z")
    earlier, later = receipts(injury_database)
    result = build(injury_database)
    assert result["page"] == {
        "collected_utc": later["captured_utc"],
        "raw_sha256": later["raw_sha256"],
        "raw_location": later["raw_location"],
    }
    assert result["away"]["missing_n"]["evidence"][0]["raw_sha256"] == earlier["raw_sha256"]
    assert instant(result["sides"]["away"]["records"][0]["captured_utc"]) == instant(
        earlier["captured_utc"]
    )


def test_same_player_with_two_distinct_same_status_rows_is_conflicting(injury_database):
    data = document()
    other = document()["response"][0]
    other["player"]["reason"] = "Groin Injury"
    data["response"].append(other)
    data["results"] += 1
    ingest(injury_database, data=data)
    result = build(injury_database)
    assert result["home"]["missing_n"]["missing_reason"] == "same_day_content_conflict"
    assert result["away"]["missing_n"]["value"] is None
