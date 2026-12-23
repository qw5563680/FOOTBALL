"""Offline provider, identity, snapshot and incremental replay checks for T215-1."""

import csv
import hashlib
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

import test_apif_ingest as apif
import test_fdorg_ingest as fdorg
from test_apif_ingest import db as db
from test_t194_season_refresh import _page
from zucai import cloud_feeds, identity_gate_evidence, shootout_backfill
from zucai.db import session_scope
from zucai.match_shootouts import store_shootouts
from zucai.models import MatchRound, MatchShootout, Result
from zucai.round_archive import SHOOTOUT_FILE
from zucai.round_backfill import SOURCES as ROUND_SOURCES
from zucai.round_backfill import backfill_rounds
from zucai.shootout_backfill import SOURCES, backfill_shootouts
from zucai.sources.api_football import ApiFootball
from zucai.sources.football_data_org import FootballDataOrg

FIX = Path(__file__).resolve().parents[1] / "data/fixtures"
SHA = "a" * 64


@pytest.mark.parametrize(
    "state,pair,want",
    [
        ("PEN", {"home": 4, "away": 3}, (4, 3)),
        ("PEN", {"home": 0, "away": 2}, (0, 2)),
        ("FT", {"home": 4, "away": 3}, None),
        ("PEN", {"home": 0, "away": 0}, None),
        ("PEN", None, None),
        ("PEN", {}, None),
        ("PEN", ["x"], None),
        ("PEN", {"home": 2, "away": 2}, None),
        ("PEN", {"home": -1, "away": 1}, None),
        ("PEN", {"home": True, "away": 2}, None),
        ("PEN", {"home": 3, "away": "1"}, None),
    ],
)
def test_api_optional_penalties_leave_regular_score_intact(db, state, pair, want):
    doc = _page(status=state)
    score = doc["response"][0]["score"]
    score["penalty"] = pair
    source = ApiFootball()
    try:
        [game] = source.parse(json.dumps(doc).encode())
    finally:
        source.session.close()
    assert game.penalties == want
    assert game.full == (score["fulltime"]["home"], score["fulltime"]["away"])
    with session_scope(db) as session:
        assert apif.ingest(session, game)["inserted"] == 1
        assert bool(session.scalar(select(MatchShootout))) is (want is not None)
        result = session.scalar(select(Result))
        assert (result.home_goals, result.away_goals) == game.full


@pytest.mark.parametrize("year", [2023, 2024])
def test_org_only_penalty_shootout(year):
    doc = json.loads((FIX / f"t20/fdorg_cl_{year}.json").read_bytes())
    org = FootballDataOrg()
    try:
        for row in doc["matches"]:
            if row["score"]["duration"] != "PENALTY_SHOOTOUT":
                row["score"]["penalties"] = {"home": 4, "away": 1}
        games = org.parse(json.dumps(doc).encode(), competition="CL", season=year)
        for g, r in zip(games, doc["matches"], strict=True):
            score = r["score"]
            if score["duration"] == "PENALTY_SHOOTOUT":
                assert g.penalties == (score["penalties"]["home"], score["penalties"]["away"])
                assert g.full == (score["regularTime"]["home"], score["regularTime"]["away"])
            else:
                assert g.penalties is None
        doc["matches"][0]["score"]["penalties"] = {"home": 4, "away": False}
        assert (
            org.parse(json.dumps(doc).encode(), competition="CL", season=year)[0].penalties is None
        )
    finally:
        org.session.close()


def audit(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize(
    "module,target",
    [
        (apif, None),
        (fdorg, None),
        (apif, "jc:other"),
        (apif, "fd:other"),
        (fdorg, "jc:other"),
        (fdorg, "fd:other"),
    ],
)
def test_import_targets_first_observation_and_corrections(db, module, target):
    mid = target or module.KEY
    game = module.game(penalties=(4, 3))
    with session_scope(db) as s:
        if target:
            module.seed(s, target)
        module.ingest(s, game)
        row = s.scalars(select(MatchShootout)).one()
        assert (row.provider_match_id, row.match_id) == (module.KEY, mid)
        assert row.via == ("import_target" if target else "own_row")
    with session_scope(db) as s:
        module.ingest(s, game, seen=module.SEEN + timedelta(hours=1))
        row = s.scalars(select(MatchShootout)).one()
        assert datetime.fromisoformat(row.captured_utc) == module.SEEN
    with session_scope(db) as s:
        module.ingest(s, module.game(penalties=(4, 5)), seen=module.SEEN + timedelta(hours=2))
        store_shootouts(s, [(game.provider + ":99", mid, (6, 7), module.SEEN, SHA)])
        row = s.scalars(select(MatchShootout)).one()
        assert row.provider_match_id == module.KEY and row.away_penalties == 5
    changes = audit(Path(f"state/audit/{game.provider}_shootout_changes.csv"))
    assert [r["reason"] for r in changes] == ["点球数变更", "同一行两个编号"]
    assert (changes[0]["old_away"], changes[0]["away_penalties"]) == ("3", "5")


def raw(root, name, *pairs, at=apif.SEEN):
    path = root / f"state/catalogue/offline/backfill/api-football/2026-10-12/fixtures_{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = _page()
    doc["response"] = []
    for fid, status, score in pairs:
        row = _page(status=status, number=fid)["response"][0]
        row["league"]["round"] = "Round 3"
        row["score"]["penalty"] = dict(home=score[0], away=score[1]) if score else None
        doc["response"].append(row)
    doc["results"] = len(pairs)
    encoded = json.dumps(doc).encode()
    path.write_bytes(encoded)
    sha = hashlib.sha256(encoded).hexdigest()
    path.with_suffix(".json.meta.json").write_text(
        json.dumps(dict(fetched_at_utc=at.isoformat(), sha256=sha))
    )
    return sha


def result_link(s, key, other):
    s.connection().exec_driver_sql(
        "INSERT INTO result_source_links VALUES(?,?,?,'日职',1,2,?,?)",
        (key, other, apif.SEEN.isoformat(), apif.WHEN.isoformat(), apif.WHEN.isoformat()),
    )


def test_replay_existing_links_both_directions_and_late_bindings(db, tmp_path, monkeypatch, capsys):
    path = Path(db.url.database)
    with session_scope(db) as s:
        for mid, other in [
            (apif.KEY, "fd:there"),
            ("fd:there", None),
            ("jc:here", apif.KEY),
            ("fd:link", None),
            ("fd:similar", None),
            ("fdorg:99", None),
            ("apif:42", None),
        ]:
            apif.seed(s, mid, counterpart=other)
        result_link(s, apif.KEY, "fd:link")
        result_link(s, "apif:42", "fdorg:99")
        store_shootouts(s, [("fdorg:99", None, (4, 5), apif.SEEN, SHA)])
        assert s.get(MatchShootout, ("apif:42", "fdorg")).via == "result_link"
    raw(tmp_path, "one", (91001, "PEN", (3, 4)))
    monkeypatch.setattr("sys.argv", ["shootout_backfill", "--database", str(path)])
    shootout_backfill.main()
    result = json.loads(capsys.readouterr().out)
    assert (result["inserted"], result["files"]) == (4, 1)
    assert backfill_rounds(path)["inserted"] == 4
    with session_scope(db) as s:
        assert {
            r.match_id: r.via
            for r in s.scalars(select(MatchShootout).where(MatchShootout.provider == "apif"))
        } == {
            apif.KEY: "own_row",
            "fd:there": "counterpart",
            "jc:here": "points_here",
            "fd:link": "result_link",
        }
    before = path.read_bytes()
    original = Path.open

    def guarded(file, *a, **kw):
        assert not (file.name.startswith("fixtures_") and not file.name.endswith(".meta.json"))
        return original(file, *a, **kw)

    monkeypatch.setattr(Path, "open", guarded)
    for source in (SOURCES, ROUND_SOURCES):
        [entry] = audit(tmp_path / source)
        assert entry["path"].endswith("fixtures_one.json")
    assert backfill_shootouts(path)["inserted"] == backfill_rounds(path)["inserted"] == 0
    assert path.read_bytes() == before
    with session_scope(db) as s:
        apif.seed(s, "jc:late", counterpart=apif.KEY)
    for func, model in [(backfill_shootouts, MatchShootout), (backfill_rounds, MatchRound)]:
        assert func(path)["inserted"] == 1
        with session_scope(db) as s:
            assert s.get(model, ("jc:late", "apif")).via == "points_here"


def test_retained_shootout_remembers_time_when_legacy_catalogue_is_absent(db, tmp_path):
    path = Path(db.url.database)
    sha = raw(tmp_path, "gone", (91001, "PEN", (4, 2)))
    assert backfill_shootouts(path)["inserted"] == 0
    [entry] = audit(tmp_path / SOURCES)
    assert datetime.fromisoformat(entry["fetched_at_utc"]) == apif.SEEN
    (tmp_path / "state/catalogue").rename(tmp_path / "retired")
    with session_scope(db) as s:
        apif.seed(s, apif.KEY)
    assert backfill_shootouts(path)["inserted"] == 1
    with session_scope(db) as s:
        item = s.get(MatchShootout, (apif.KEY, "apif"))
        assert datetime.fromisoformat(item.captured_utc) == apif.SEEN and item.origin_sha256 == sha


def test_require_consensus_dont_guess_and_move_first_capture_earlier(db, tmp_path):
    path = Path(db.url.database)
    with session_scope(db) as s:
        for fid in range(1, 6):
            apif.seed(s, f"apif:{fid}")
        apif.seed(s, "jc:wrong", home="东岸", away="北港", counterpart="apif:1")
        apif.seed(s, "jc:first", counterpart="apif:6")
        apif.seed(s, "jc:second", counterpart="apif:6")
        apif.seed(s, "jc:only", counterpart="apif:7")
    raw(
        tmp_path,
        "a",
        *((i, "PEN", (4, 3)) for i in (1, 2, 3, 6, 7, 8)),
        (4, "PEN", None),
        (5, "PEN", (0, 0)),
    )
    raw(tmp_path, "b", (1, "PEN", None), (2, "FT", (4, 3)), (3, "PEN", (4, 2)))
    report = backfill_shootouts(path)
    assert report["inserted"] == 2
    assert report["skipped"] == dict(
        非点球决胜=1,
        点球数空=1,
        点球数冲突=1,
        点球数无效=1,
        无已记录关联=1,
        同一场的别的行主客对不上=1,
        这一场主客认不准=1,
    )
    changes = tmp_path / "state/audit/apif_shootout_changes.csv"
    assert {r["reason"] for r in audit(changes)} == {"这一场主客认不准", "同一场的别的行主客对不上"}
    earlier = apif.SEEN - timedelta(hours=1)
    sha = raw(tmp_path, "earlier", (1, "PEN", (4, 3)), at=earlier)
    assert backfill_shootouts(path)["inserted"] == 0
    with session_scope(db) as s:
        one = s.get(MatchShootout, ("apif:1", "apif"))
        assert datetime.fromisoformat(one.captured_utc) == earlier and one.origin_sha256 == sha
        assert s.get(MatchShootout, ("jc:only", "apif")).via == "points_here"
    assert [r["reason"] for r in audit(changes)][2:] == ["较早观察", "同一场的别的行主客对不上"]
    previous = changes.read_bytes()
    assert backfill_shootouts(path)["inserted"] == 0 and changes.read_bytes() == previous


def test_feed_roundtrip_identity_restore_legacy_and_export_switch(db, tmp_path, monkeypatch):
    path = Path(db.url.database)
    with session_scope(db) as s:
        apif.seed(s, apif.KEY)
    old = tmp_path / "old"
    cloud_feeds.export_feeds(path, old, apif.SEEN.date(), "old")
    with session_scope(db) as s:
        store_shootouts(s, [(apif.KEY, None, (3, 4), apif.SEEN, SHA)])
    files = [
        SOURCES,
        "state/audit/apif_shootout_changes.csv",
        "state/audit/fdorg_shootout_changes.csv",
    ]
    for name in files:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"sample\n")
    archive = tmp_path / "current"
    cloud_feeds.export_feeds(path, archive, apif.SEEN.date(), "shootouts")
    manifest = archive / "feed_manifest.json"
    meta = cloud_feeds.archive_info(archive)
    assert meta["match_shootouts"]["count"] == 1
    assert identity_gate_evidence.restorable_state_file(SHOOTOUT_FILE)
    state = identity_gate_evidence.export(
        tmp_path,
        dict(
            path="current/feed_manifest.json",
            sha256=hashlib.sha256(manifest.read_bytes()).hexdigest(),
        ),
    )

    def table(p):
        with sqlite3.connect(p) as con:
            return con.execute("select * from match_shootouts").fetchall()

    with identity_gate_evidence.restored_memory(state) as (_, con):
        assert con.execute("select * from match_shootouts").fetchall() == table(path)
    monkeypatch.setattr(cloud_feeds, "EXPORT_SHOOTOUTS", False)
    disabled = tmp_path / "disabled"
    without = cloud_feeds.export_feeds(path, disabled, apif.SEEN.date(), "off")
    assert "match_shootouts" not in without and SHOOTOUT_FILE not in without["files"]
    assert not (disabled / SHOOTOUT_FILE).exists()
    dest = tmp_path / "restore/feeds.db"
    cloud_feeds.restore_feeds(archive, dest)
    assert table(path) == table(dest)
    for file in files:
        assert (dest.parent / file).read_bytes() == b"sample\n"
    (dest.parent / SHOOTOUT_FILE).write_bytes(b"stale")
    cloud_feeds.restore_feeds(old, dest)
    assert not table(dest) and not any(
        (dest.parent / file).exists() for file in [*files, SHOOTOUT_FILE]
    )
    meta["match_shootouts"]["count"] += 1
    manifest.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="行数"):
        cloud_feeds.restore_feeds(archive, dest)
    (archive / SHOOTOUT_FILE).write_bytes(b"bad")
    with pytest.raises(ValueError, match="校验"):
        cloud_feeds.archive_info(archive)
