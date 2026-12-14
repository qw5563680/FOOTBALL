"""T186 supplement. The list goes through the same savepoints as the real merger."""

import csv
import json
import sqlite3

import pytest

from test_t186_identity_splits import (
    APPROVED,
    CATEGORY,
    NOW,
    PID,
    SCOPE,
    SOURCE,
    TABLES,
    TARGET,
    _approve,
    split,  # noqa: F401
)
from zucai import identity_rehearsal
from zucai.identity_inventory import split_counts
from zucai.identity_splits import main, propose
from zucai.predict.goal_pricing.health_archive import _identity
from zucai.sources import apif_identity_guard, apif_reconcile
from zucai.sources.apif_aliases import validate_approvals
from zucai.sources.apif_reconcile import reconcile


def _audit(db):
    path = db.parent / "state/audit/apif_identity_merges.csv"
    return list(csv.DictReader(path.read_text().splitlines()))


def _save(path, mapping):
    path.write_text(json.dumps(mapping), encoding="utf-8")


def _league(db, target):
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE matches SET league=?", (target,))
        conn.execute("UPDATE apif_fixture_index SET league=?", (target,))
        conn.execute("UPDATE match_injuries SET league=?", (target,))
        label = json.dumps([f"apif:{target}:team:95912"])
        conn.execute("UPDATE teams SET aliases=? WHERE id=2", (label,))


def test_alias_only_local_scope_and_no_automatic_reuse(request, monkeypatch):
    db, path = request.getfixturevalue("split")
    _league(db, "荷兰杯")
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE teams SET aliases='[]' WHERE id=1")
    scope = dict(leagues=["荷甲"], category=CATEGORY)
    source = dict(canonical="甲队", binding_scope=scope, **APPROVED)
    aliases = {"荷甲": {PID: source}, "荷兰杯": {"7": dict(canonical="乙方", **APPROVED)}}
    _save(path, aliases)
    original = path.read_bytes(), db.read_bytes()
    report = propose(db, NOW, aliases_path=path)
    monkeypatch.setattr("zucai.identity_inventory.ALIASES", path)
    with sqlite3.connect(db) as conn:
        health = _identity(conn, NOW, set(), set())
    assert health["split"] == report["split"]
    assert health["approved_pending"] == report["approved_pending"]
    assert report["split"] == 1 and report["approved_pending"] == 0
    assert split_counts(db, aliases_path=path)["identities"] == 1
    (row,) = report["proposed"]
    assert not row["bindings"] and row["sources"][0]["pointer"] == f"/荷甲/{PID}"
    assert row["sources"][0]["scope"] == scope
    entry = report["entries"]["荷兰杯"][PID]
    assert entry["binding_scope"] == dict(leagues=["荷兰杯"], category=CATEGORY)
    assert not report["trial"]["differences"] and not report["trial"]["approved_pending_after"]
    assert original == (path.read_bytes(), db.read_bytes())
    assert reconcile(db, "not-approved")["rekeyed_matches"] == 0
    assert _audit(db)[0]["reason"] == "本赛事没有批准条目"
    aliases["荷兰杯"][PID] = dict(entry, **APPROVED)
    _save(path, aliases)
    assert split_counts(db, aliases_path=path)["approved_pending"] == 1
    now = propose(db, NOW, aliases_path=path)
    with sqlite3.connect(db) as conn:
        health = _identity(conn, NOW, set(), set())
    assert health["approved_pending"] == now["approved_pending"] == 1
    assert not now["proposed"] and now["previous"][0]["count"] == 3
    assert reconcile(db, "approved")["rekeyed_matches"] == 3
    with sqlite3.connect(db) as conn:
        health = _identity(conn, NOW, set(), set())
    final = propose(db, NOW, aliases_path=path)
    assert health["split"] == final["split"] == 0
    assert health["approved_pending"] == final["approved_pending"] == 0
    assert split_counts(db, aliases_path=path)["approved_pending"] == 0


def test_no_borrowing_an_unscoped_alias_from_another_league(request):
    db, path = request.getfixturevalue("split")
    aliases = json.loads(path.read_bytes())
    aliases[TARGET] = {"7": dict(canonical="丙队", **APPROVED)}
    _save(path, aliases)
    assert reconcile(db, "no")["merged_teams"] == 0
    assert _audit(db)[0]["reason"] == "本赛事没有批准条目"
    aliases[TARGET][PID] = dict(canonical="甲队", binding_scope=SCOPE, status="proposed")
    _save(path, aliases)
    original = path.read_bytes()
    report = propose(db, NOW, aliases_path=path)
    assert not report["entries"] and report["rejected"][0]["reason"] == "目标赛事对照待批准"
    assert not reconcile(db, "pending")["merged_teams"]
    assert [r["reason"] for r in _audit(db) if r["run_id"] == "pending"] == ["目标赛事对照待批准"]
    assert path.read_bytes() == original
    aliases[TARGET][PID] = aliases[SOURCE][PID]
    _save(path, aliases)
    assert reconcile(db, "yes")["rekeyed_matches"] == 3


@pytest.mark.parametrize(
    "origin,target,section,reason",
    [
        ("葡超", "亚冠乙", "rejected", "国别不符"),
        ("荷甲", "法国杯", "rejected", "国别不符"),
        ("英超", "俱世界杯", "manual", "未登记国家或足联"),
        ("亚冠精英", "中超", "manual", "洲际来源"),
    ],
)
def test_geography(request, origin, target, section, reason):
    db, path = request.getfixturevalue("split")
    _league(db, target)
    _save(path, {origin: {PID: dict(canonical="甲队", **APPROVED)}})
    report = propose(db, NOW, aliases_path=path)
    assert not report["entries"] and reason in report[section][0]["reason"]
    assert report["totals"]["all"]["matches"] == 3
    assert not report["trial"]["applied"]


def test_manual_evidence_format():
    proof = dict(kind="manual_geography", reviewer="核对人", originals=["原件"], conclusion="通过")
    table = {TARGET: {PID: dict(canonical="甲", evidence=[proof], **APPROVED)}}
    validate_approvals(table, require_metadata=True)
    proof["originals"] = []
    with pytest.raises(ValueError, match="人工国别核对"):
        validate_approvals(table, require_metadata=True)


@pytest.mark.parametrize("whole", [True, False])
def test_rehearsal_and_application_share_exclusions(request, tmp_path, monkeypatch, whole):
    db, path = request.getfixturevalue("split")
    item = dict(
        APPROVED,
        league=TARGET,
        team_id=PID,
        approved_by="qw5563680",
        evidence=[dict(kind="synthetic")],
        reason="同名",
    )
    if not whole:
        item["match_ids"] = ["apif:102"]
    exclusions = tmp_path / "exclusions.json"
    _save(exclusions, dict(version=1, exclusions=[item]))
    monkeypatch.setattr(apif_identity_guard, "EXCLUSIONS_PATH", exclusions)
    report = propose(db, NOW, aliases_path=path)
    assert report["totals"]["all"]["matches"] == report["totals"]["all"]["row_sum"] == 3
    assert report["excluded"][0]["count"] == (3 if whole else 1)
    if whole:
        assert not report["entries"] and report["rejected"][0]["reason"] == "批准排除"
        return
    entry = report["entries"][TARGET][PID]
    assert entry["evidence"][0]["match_ids"] == ["apif:101", "apif:103"]
    assert report["proposed"][0]["excluded_match_ids"] == ["apif:102"]
    _approve(path, entry)
    assert reconcile(db, "partial")["rekeyed_matches"] == 2
    assert split_counts(db, aliases_path=path)["approved_pending"] == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT match_id FROM matches WHERE home_team_id=3").fetchall() == [
            ("apif:102",)
        ]


def test_no_file_if_trial_and_owner_rows_differ(request, tmp_path, monkeypatch):
    db, path = request.getfixturevalue("split")
    out = tmp_path / "trial"
    monkeypatch.setattr(identity_rehearsal._Trial, "record", lambda self, plan: None)
    with pytest.raises(SystemExit) as exc:
        args = ["--database", str(db), "--as-of", NOW.isoformat(), "--aliases", str(path)]
        main([*args, "--out", str(out)])
    assert exc.value.code != 0
    assert not (out / "approvals.proposed.json").exists()
    r = json.loads((out / "proposals.json").read_bytes())
    assert r["trial"]["differences"][0]["provider_team_id"] == PID


def test_cannot_resolve_one_of_three_matches(request):
    db, path = request.getfixturevalue("split")
    with sqlite3.connect(db) as conn:
        conn.execute(
            "UPDATE matches SET kickoff_utc=(SELECT kickoff_utc FROM matches "
            "WHERE match_id='fd:1') WHERE match_id='fd:2'"
        )
    report = propose(db, NOW, aliases_path=path)
    assert not report["entries"] and not report["trial"]["applied"]
    reason = report["rejected"][0]["reason"]
    assert "同一场核不了" in reason and "apif:101" in reason and "三小时" in reason
    _approve(path, dict(canonical="甲队", binding_scope=SCOPE))
    assert reconcile(db, "forced")["rekeyed_matches"] == 0
    assert "apif:101" in _audit(db)[0]["alias_source"]
    assert split_counts(db, aliases_path=path)["approved_pending"] == 1


def test_two_temporary_opponents_and_a_verified_third_source(request):
    db, path = request.getfixturevalue("split")
    aliases = json.loads(path.read_bytes())
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE teams SET aliases='[]' WHERE id=2")
        conn.execute("INSERT INTO teams VALUES(4,'apif:team:95912','[]')")
        conn.execute("UPDATE matches SET away_team_id=4 WHERE source='apif'")
        conn.execute("UPDATE apif_fixture_index SET away_team_id=4")
        conn.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status,counterpart_id) SELECT 'jc:221','jc',league,1,2,"
            "kickoff_utc,status,'fd:1' FROM matches WHERE match_id='fd:1'"
        )
    first = propose(db, NOW, aliases_path=path)
    assert not first["entries"] and "apif:101" in first["rejected"][0]["reason"]
    aliases[SOURCE]["95912"] = dict(canonical="乙队", **APPROVED)
    _save(path, aliases)
    report = propose(db, NOW, aliases_path=path)
    assert len(report["proposed"]) == 2 and not report["trial"]["differences"]
    assert report["totals"]["proposed"]["matches"] == 3
    assert report["totals"]["proposed"]["row_sum"] == 6
    aliases[TARGET] = {k: dict(v, **APPROVED) for k, v in report["entries"][TARGET].items()}
    _save(path, aliases)
    assert reconcile(db, "both")["rekeyed_matches"] == 3
    assert split_counts(db, aliases_path=path)["approved_pending"] == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM result_source_links").fetchone()[0] == 2
        pointer = conn.execute("SELECT counterpart_id FROM matches WHERE match_id='jc:221'")
        assert pointer.fetchone() == ("fd:1",)


def test_ambiguous_provider_ids_are_both_manual(request):
    db, path = request.getfixturevalue("split")
    aliases = json.loads(path.read_bytes())
    aliases[SOURCE]["95913"] = dict(canonical="甲队", **APPROVED)
    _save(path, aliases)
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO teams VALUES(4,'apif:team:95913','[]')")
        conn.execute("UPDATE matches SET home_team_id=4 WHERE match_id='apif:103'")
    report = propose(db, NOW, aliases_path=path)
    assert len(report["manual"]) == 2 and not report["entries"]
    assert all("两个编号" in r["reason"] for r in report["manual"])
    assert not reconcile(db, "unchanged")["merged_teams"]


def test_three_competitions_are_order_independent(request, monkeypatch, tmp_path):
    db, path = request.getfixturevalue("split")
    aliases = json.loads(path.read_bytes())
    for league in ("亚冠乙", "荷兰杯", "葡萄牙杯"):
        entry = dict(canonical="甲队", binding_scope=dict(SCOPE, leagues=[league]), **APPROVED)
        aliases[league] = {PID: entry}
    _save(path, aliases)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE matches SET league='荷兰杯' WHERE match_id='apif:102'")
        conn.execute("UPDATE matches SET league='葡萄牙杯' WHERE match_id='apif:103'")
        conn.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) SELECT 'fd:3','fd',league,1,2,kickoff_utc,status "
            "FROM matches WHERE match_id='apif:102'"
        )
    alternate = tmp_path / "reverse/feeds.db"
    alternate.parent.mkdir()
    alternate.write_bytes(db.read_bytes())

    def apply(database):
        assert reconcile(database, "order")["rekeyed_matches"] == 2
        reasons = {r["league"]: r["reason"] for r in _audit(database)}
        assert "三小时" in reasons["荷兰杯"]
        with sqlite3.connect(database) as conn:
            return reasons, [
                conn.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
                for table in ("teams", "matches")
            ]

    normal = apply(db)
    original = apif_reconcile.apply_moves

    def reverse(session, plans):
        return original(session, list(reversed(plans)))

    monkeypatch.setattr(apif_reconcile, "apply_moves", reverse)
    assert apply(alternate) == normal


def test_name_exception_is_source_specific_and_archive_is_only_a_lead(request, tmp_path):
    db, path = request.getfixturevalue("split")
    _league(db, "荷兰杯")
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE teams SET name='apif:team:195' WHERE id=3")
        conn.execute("UPDATE teams SET aliases='[]' WHERE id=1")
        conn.execute("UPDATE apif_fixture_index SET home_provider_id=195")
        for table in TABLES:
            conn.execute(f"UPDATE {table} SET provider_team_id=195 WHERE team_id=3")
    # Use the checked-in exception for 89/195. It cannot cover another competition.
    entry = {"195": dict(name="Willem II", canonical="甲队", **APPROVED)}
    _save(path, {"英超": entry})
    denied = propose(db, NOW, aliases_path=path)
    assert not denied["entries"] and "队名标记" in denied["rejected"][0]["reason"]
    assert reconcile(db, "no-target")["rekeyed_matches"] == 0
    _save(path, {"荷乙": entry})
    original = db.read_bytes(), path.read_bytes()
    archive = tmp_path / "archive"
    archive.mkdir()
    report = propose(db, NOW, aliases_path=path, archive=archive)
    assert report["entries"]["荷兰杯"]["195"]["status"] == "proposed"
    premerge = report["premerge"]
    assert premerge["requests"] == 0 and not premerge["identity_conclusions"]
    assert premerge["coverage"]["missing_selected_leagues"] == [
        report["proposed"][0]["competition_id"]
    ]
    assert not premerge["coverage"]["selected_leagues_without_alias_key"]
    assert original == (db.read_bytes(), path.read_bytes())


@pytest.mark.parametrize("both", [False, True])
def test_group_rejection_names_only_the_owners_of_the_blocking_match(request, tmp_path, both):
    db, path = request.getfixturevalue("split")
    aliases = json.loads(path.read_bytes())
    aliases[SOURCE]["95912"] = dict(canonical="乙队", **APPROVED)
    aliases[SOURCE]["95913"] = dict(canonical="丙队", **APPROVED)
    _save(path, aliases)
    with sqlite3.connect(db) as conn:
        # 102 joins A to B and 103 joins B to C. Only 101 has conflicting peers.
        conn.execute("UPDATE teams SET aliases='[]' WHERE id=2")
        conn.executemany(
            "INSERT INTO teams VALUES(?,?,'[]')",
            [(4, "丙队"), (5, "apif:team:95912"), (6, "apif:team:95913")],
        )
        conn.execute("UPDATE matches SET away_team_id=5 WHERE match_id='apif:102'")
        conn.execute(
            "UPDATE matches SET home_team_id=5, away_team_id=6 WHERE match_id='apif:103'"
        )
        if both:
            conn.execute("UPDATE matches SET away_team_id=5 WHERE match_id='apif:101'")
            conn.execute("UPDATE apif_fixture_index SET away_team_id=5")
        conn.execute(
            "UPDATE matches SET kickoff_utc=(SELECT kickoff_utc FROM matches "
            "WHERE match_id='fd:1') WHERE match_id='fd:2'"
        )

    original = db.read_bytes()
    out = tmp_path / "report"
    main(
        [
            "--database",
            str(db),
            "--aliases",
            str(path),
            "--as-of",
            NOW.isoformat(),
            "--out",
            str(out),
        ]
    )
    report = json.loads((out / "proposals.json").read_bytes())
    assert not report["trial"]["applied"] and not report["proposed"]
    assert len(report["rejected"]) == 3 and db.read_bytes() == original
    reasons = {row["provider_team_id"]: row["reason"] for row in report["rejected"]}
    detail = "同联赛三小时内规范身份已有比赛"
    direct = f"同一场核不了（apif:101）{detail}"
    indirect = f"和 甲队／95911 同组；那一行的 apif:101 核不了（{detail}）"
    pair = f"和 甲队／95911、乙队／95912 同组；这些行的 apif:101 核不了（{detail}）"
    assert reasons == {
        PID: direct,
        "95912": direct if both else indirect,
        "95913": pair if both else indirect,
    }
    markdown = (out / "owners.md").read_text(encoding="utf-8")
    for pid, reason in reasons.items():
        line = next(line for line in markdown.splitlines() if line.startswith(f"| {pid} |"))
        assert reason in line
