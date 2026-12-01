"""T110 receipt-based replay tests using synthetic T38 captures."""

import copy
import json
import sqlite3

from test_injuries_storage import document, ingest, receipts
from test_injuries_storage import injury_database as injury_database
from zucai.sources.apif_stats import instant
from zucai.t110_absence_pages import build_samples


def _seal(database):
    manifest = database.parent / "state/stats_rows_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 3,
                "injury_receipts": [
                    {
                        "relative_path": detail["receipt_path"],
                        "sha256": detail["receipt_sha256"],
                        "size": detail["receipt_bytes"],
                    }
                    for row in receipts(database)
                    if (detail := json.loads(row["detail"]))
                ],
            }
        )
    )


def _page(*rows):
    return dict(document(), response=list(rows), results=len(rows))


def _prediction(match_id="fd:target", kickoff="2024-09-10T12:00:00Z"):
    return {
        "match_id": match_id,
        "league": "英超",
        "season": 2024,
        "kickoff_utc": instant(kickoff),
        "probabilities": [0.45, 0.30, 0.25],
        "actual": 0,
    }


def test_latest_whole_page_counts_only_its_members_and_deduplicates_player(injury_database):
    database = injury_database
    home, _, _, away = document()["response"]
    ingest(database, daily=False)
    duplicate = copy.deepcopy(home)
    duplicate["player"]["type"] = "Questionable"
    ingest(
        database,
        data=_page(home, duplicate, away),
        captured="2024-09-12T00:00:00Z",
        daily=False,
    )
    # The later backfill repeats the home and away missing records unchanged. They retain
    # their first timestamps, while the substitute from the first page must disappear.
    _seal(database)
    before = database.read_bytes()
    rows = build_samples(
        database,
        database.parent,
        [
            _prediction(),
            _prediction("fd:older", "2024-08-20T12:00:00Z"),
            _prediction("jc:homeprev", "2024-09-01T12:00:00Z"),
        ],
    )
    assert rows[0]["main"] == (1, 1)
    assert rows[0]["main_status"] == "both_listed"
    assert rows[0]["main_capture_utc"] == "2024-09-12T00:00:00+00:00"
    assert rows[1]["main"] == (None, None)
    assert rows[1]["main_status"] == "fixture_absent"
    assert rows[2]["joined"] is False  # Existing fd counterpart does not qualify.
    assert rows[2]["main_status"] == "not_joined"
    assert database.read_bytes() == before


def test_one_side_status_and_questionable_counts_zero(injury_database):
    database = injury_database
    _, questionable, _, _ = document()["response"]
    ingest(database, daily=False, data=_page(questionable))
    _seal(database)
    (row,) = build_samples(database, database.parent, [_prediction()])
    assert row["main"] == (0, None)
    assert row["main_status"] == "one_side"


def test_strict_relinks_unlinked_rows_and_excludes_page_at_kickoff(injury_database):
    database = injury_database
    with sqlite3.connect(database) as db:
        index = db.execute(
            "SELECT * FROM apif_fixture_index WHERE provider_fixture_id='100'"
        ).fetchone()
        db.execute("DELETE FROM apif_fixture_index WHERE provider_fixture_id='100'")
    ingest(database, daily=True)
    with sqlite3.connect(database) as db:
        placeholders = ",".join("?" for _ in index)
        db.execute(f"INSERT INTO apif_fixture_index VALUES({placeholders})", index)
    ingest(database, daily=True, data=_page(), captured="2024-09-10T12:00:00Z")
    _seal(database)
    (row,) = build_samples(database, database.parent, [_prediction()])
    assert row["strict"] == (2, 1)
    assert row["strict_status"] == "both_listed"
    assert row["strict_capture_utc"] == "2024-09-09T10:00:00+00:00"


def test_corrupt_selected_receipt_keeps_result_unusable_without_falling_back(injury_database):
    database = injury_database
    ingest(database, daily=False)
    ingest(database, daily=False, data=_page(), captured="2024-09-11T12:00:00Z")
    _seal(database)
    latest = json.loads(receipts(database)[-1]["detail"])
    (database.parent / latest["receipt_path"]).write_bytes(b"not authentic")
    (row,) = build_samples(database, database.parent, [_prediction()])
    assert row["joined"] is True
    assert row["main"] == (None, None)
    assert row["main_status"] == "unusable"


def test_supplement_only_feeds_after_kickoff_diagnostic_even_if_content_unchanged(
    injury_database, tmp_path
):
    database = injury_database
    ingest(database, daily=True)
    _seal(database)
    supplemental_root = tmp_path / "supplement"
    supplemental_root.mkdir()
    supplemental_database = supplemental_root / "feeds.db"
    supplemental_database.write_bytes(database.read_bytes())
    ingest(
        supplemental_database,
        captured="2024-09-11T15:00:00Z",
        daily=False,
    )
    _seal(supplemental_database)
    (row,) = build_samples(
        database,
        database.parent,
        [_prediction()],
        supplemental_root=supplemental_root,
        supplemental_db_path=supplemental_database,
    )
    assert row["main"] == (None, None)
    assert row["strict"] == (2, 1)
    # The same ballplayer rows retain captured basis but the later receipt proves
    # that they belong to the actual post-kickoff page too.
    assert row["final"] == (2, 1)
    assert row["final_status"] == "both_listed"
    assert row["final_capture_utc"] == "2024-09-11T15:00:00+00:00"
