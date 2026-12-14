"""Offline score replay of the 13 T198 fixtures and their eight existing counterparts."""

import csv
import hashlib
import json
import logging
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from test_t185_health_check import _run
from zucai.cloud_backfill import collect_backfill
from zucai.db import get_engine, init_db
from zucai.identity_binding_archive import load_fd
from zucai.sources.base import RawStore
from zucai.sources.fd_ingest import fetch_fd
from zucai.sources.football_data import FootballDataCoUk, csv_url

FIXTURES = Path(__file__).resolve().parents[1] / "data/fixtures/t198"
BATCH = dict(
    batch_id="offline-t198",
    as_of_utc="2026-12-10T12:14:18Z",
    predictions=[{"match_id": "jc:t198"}],
)


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    store = RawStore(tmp_path / "raw")
    return {
        code: store.save(
            FootballDataCoUk.name,
            code,
            (FIXTURES / f"{code}.csv").read_bytes(),
            "csv",
            captured_at=datetime(2026, 11, 2, 21, tzinfo=UTC),
            url=csv_url(country=code),
            status_code=200,
        )
        for code in ("BRA", "USA")
    }


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "scores.db"
    engine = get_engine(path)
    init_db(engine)
    engine.dispose()
    with closing(sqlite3.connect(path)) as db, db:
        for table, section in json.loads((FIXTURES / "seed.json").read_bytes()).items():
            columns = ",".join(section["columns"])
            marks = ",".join("?" for _ in section["columns"])
            db.executemany(f"INSERT INTO {table} ({columns}) VALUES ({marks})", section["rows"])
        db.execute(
            "INSERT INTO matches (match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) VALUES "
            "('jc:t198','jc','美职',323,376,'2026-12-11T02:00:00.000000Z','scheduled')"
        )
    return path


def test_strict_identity_archive(files, tmp_path):
    rows, issues = load_fd(tmp_path / "raw", {}, {})
    assert not issues and len(rows) == 13
    assert all(row["status"] == "unverified" and row["score"] is None for row in rows)
    assert all(row["kickoff_utc"] is None for row in rows)


def test_equivalent_zones_invalid_clocks_and_strict_statistics():
    header, first, second, *_ = (FIXTURES.parent / "t08/main.csv").read_bytes().splitlines()
    dst = first.replace(b"21/08/2026,20:00", b"25/10/2026,01:30")
    raw = b"\n".join(
        [header, first, second, dst, dst.replace(b"01:30", b""), dst.replace(b"01:30", b"25:00")]
    )
    source = FootballDataCoUk(div_code="E0", season="2627")
    with closing(source.session):
        entry = dict(source.leagues["E0"], time_basis="Europe/London")
        source.leagues = {"E0": entry}
        entry["equivalent_time_bases_in_observed_sample"] = ["Europe/Lisbon"]
        strict = source.parse(raw)
        assert len(strict) == 2
        games = source.parse(raw, resolve_dst=True)
        assert games[:2] == strict and len(games) == 3
        assert games[2].kickoff_utc == datetime(2026, 10, 25, 1, 30, tzinfo=UTC)
        assert [row["row_number"] for row in source.rejected] == [5, 6]
        assert len(source.dst_resolved) == 1

        entry["equivalent_time_bases_in_observed_sample"] = ["Europe/Madrid"]
        assert not source.parse(b"\n".join([header, dst]), resolve_dst=True)
        assert "等价" in source.rejected[0]["reason"] and not source.dst_resolved
        assert not source.parse_statistics(b"\n".join([header, dst]))
        assert "夏令时" in source.rejected[0]["reason"]


def test_country_scores_and_dst_audit_keep_the_country_team_columns():
    header, first, *_ = (FIXTURES / "BRA.csv").read_bytes().splitlines()
    # Extra publisher columns must not displace the required Home/Away pair.
    raw = header + b",HomeTeam,AwayTeam\n" + first + b",extra1,extra2"
    source = FootballDataCoUk(div_code="BRA")
    with closing(source.session):
        (game,) = source.parse(raw, resolve_dst=True)
    (audit,) = source.dst_resolved
    assert game.home_raw == audit["home"] == "America MG"
    assert game.away_raw == audit["away"] == "Fortaleza"


def _replay(database, files):
    return {
        code: fetch_fd(
            db=database,
            country=code,
            from_season=2021,
            to_season=2026,
            assume=timedelta(hours=3),
            raw_file=path,
            audit_dir=database.parent / "state/audit",
        )
        for code, path in files.items()
    }


def _counts(report):
    keys = ("inserted", "linked_existing", "linked_apif", "rejected_rows", "suspected_duplicates")
    return {code: tuple(stats[key] for key in keys) for code, stats in report.items()}


def _training(doc):
    return Counter({y: counts["matches"] for y, counts in doc["training"]["years"].items()})


def test_score_replay_and_training(files, database, tmp_path, monkeypatch, capsys):
    # Only toggle the parser back to its strict default for the before run.
    parse = FootballDataCoUk.parse
    with monkeypatch.context() as strict:
        strict.setattr(FootballDataCoUk, "parse", lambda self, raw, **kw: parse(self, raw))
        before = _replay(database, files)
    assert _counts(before) == {"BRA": (0, 0, 0, 5, 0), "USA": (0, 0, 0, 8, 0)}
    for stats in before.values():
        assert all("夏令时" in row["reason"] for row in stats["files"][0]["rejected"])
    baseline = _run(database, tmp_path / "before", batch=BATCH)

    after = _replay(database, files)
    assert _counts(after) == {"BRA": (4, 1, 0, 0, 0), "USA": (8, 0, 5, 0, 0)}
    assert after["BRA"]["files"][0]["links"][0]["jc_id"] == "jc:2042212"
    assert {row["apif_id"] for row in after["USA"]["files"][0]["apif_links"]} == {
        "apif:981255",
        "apif:1139497",
        "apif:1490566",
        "apif:1490564",
        "apif:1490567",
    }
    current = _run(database, tmp_path / "after", batch=BATCH)
    assert current["training_matches"] == baseline["training_matches"] + 7
    assert _training(current) - _training(baseline) == {
        "2021": 2,
        "2023": 1,
        "2024": 1,
        "2025": 1,
        "2026": 2,
    }
    assert current["target_counts"] == baseline["target_counts"]
    assert len(current["targets"]) == 2
    with capsys.disabled():
        log = logging.Logger("t198.health")
        log.addHandler(logging.StreamHandler())
        for label, report, doc in (("strict", before, baseline), ("resolved", after, current)):
            log.info(
                "T198 %s db_sha256=%s replay=%s training=%s years=%s target_sides=%s",
                label,
                doc["database_sha256"],
                _counts(report),
                doc["training_matches"],
                dict(_training(doc)),
                len(doc["targets"]),
            )

    again = _replay(database, files)
    assert _counts(again) == {"BRA": (0, 1, 0, 0, 0), "USA": (0, 0, 0, 0, 0)}
    assert (again["BRA"]["unchanged"], again["USA"]["unchanged"]) == (4, 8)
    with closing(sqlite3.connect(database)) as db:
        scores = db.execute(
            "SELECT kickoff_utc,available_utc FROM matches JOIN results USING(match_id) "
            "WHERE source='fd'"
        ).fetchall()
    assert len(scores) == 12
    for kickoff, available in scores:
        start = datetime.fromisoformat(kickoff)
        assert start.hour == 1
        assert datetime.fromisoformat(available) == start + timedelta(hours=3)

    audit = tmp_path / "state/audit/fd_dst_resolved_rows.csv"
    with audit.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 13
    for code, path in files.items():
        expected = 5 if code == "BRA" else 8
        assert after[code]["dst_resolved_rows"] == again[code]["dst_resolved_rows"] == expected
        assert after[code]["files"][0]["dst_resolved_rows"] == expected
        with path.open(encoding="utf-8", newline="") as stream:
            inputs = list(csv.DictReader(stream))
        actual = [r for r in rows if r["div_code"] == code]
        assert len(actual) == expected
        for number, (raw, row) in enumerate(zip(inputs, actual, strict=True), 2):
            assert row["row_number"] == str(number)
            assert row["raw_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
            for key in ("Date", "Time", "Home", "Away", "Season"):
                assert row[key.lower()] == raw[key]
            kind = "nonexistent" if raw["Date"] == "26/03/2023" else "ambiguous"
            assert row["dst_kind"] == kind
            day = datetime.strptime(raw["Date"], "%d/%m/%Y").date()
            minute = raw["Time"][-2:]
            assert row["earlier_utc"] == f"{day}T00:{minute}:00+00:00"
            assert row["kickoff_utc"] == row["later_utc"] == f"{day}T01:{minute}:00+00:00"


def test_backfill_counts_and_audit_are_scoped(files, database, tmp_path, monkeypatch, caplog):
    source = FootballDataCoUk(store=RawStore(tmp_path / "raw"))
    monkeypatch.setattr("zucai.cloud_backfill._read_robots", lambda *_: {"allowed": True})
    monkeypatch.setattr(source, "fetch_raw", lambda **scope: files[scope["country"]])
    with caplog.at_level(logging.INFO, logger="zucai.sources.fd_ingest"):
        report = collect_backfill(
            database, "t198", codes="BRA,USA", first=2023, last=2023, _source=source
        )
    assert report["status"] == "complete"
    assert report["dst_resolved_rows"] == 3
    assert [s["dst_resolved_rows"] for s in report["scopes"]] == [1, 2]
    assert "dst_resolved_rows=1" in caplog.text and "dst_resolved_rows=2" in caplog.text
    with (tmp_path / "state/audit/fd_dst_resolved_rows.csv").open(encoding="utf-8") as stream:
        assert [row["season"] for row in csv.DictReader(stream)] == ["2023"] * 3
