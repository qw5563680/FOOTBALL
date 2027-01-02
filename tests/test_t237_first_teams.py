"""Synthetic first-team approvals and provider IDs, plus one check of the committed list.

tests/conftest.py points every other test at an empty list.
"""

import hashlib
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

import pytest
import responses

from zucai.cloud_feeds import export_feeds, main, restore_feeds
from zucai.db import get_engine, init_db
from zucai.identity_categories import load_categories
from zucai.identity_first_teams import _approved
from zucai.league_registry import load_registry
from zucai.sources import apif_reconcile
from zucai.sources.football_data import read_json

PR = "https://github.com/qw5563680/FOOTBALL/pull/99"
APPROVAL = dict(
    status="approved", approved_by="qw5563680", approved_utc="2025-01-01T00:00:00Z", approval_pr=PR
)
FIRST = dict(
    APPROVAL,
    action="create_first_team",
    review_url=PR,
    provider="apif",
    competition_id="2",
    provider_team_id="91001",
    category="club/men/senior/first",
    canonical="合成甲",
)


def _write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def team_archive(tmp_path, monkeypatch):
    db = tmp_path / "seed/data/zucai.db"
    engine = get_engine(db)
    init_db(engine)
    engine.dispose()
    with sqlite3.connect(db) as con:
        con.executemany(
            "INSERT INTO teams VALUES(?,?, '[]')",
            [
                (1, "合成对手"),
                (2, "apif:team:91001"),
                (3, "fdorg:team:92001"),
                (4, "apif:team:91002"),
            ],
        )
        con.executemany(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) VALUES(?,?,'欧冠',?,1,?,'scheduled')",
            [
                ("apif:1", "apif", 2, "2025-03-02T12:00:00Z"),
                ("fdorg:2", "fdorg", 3, "2025-03-10T12:00:00Z"),
                ("apif:3", "apif", 4, "2025-03-20T12:00:00Z"),
            ],
        )
    scope = dict(leagues=["欧冠"], category=FIRST["category"])
    entry = dict(APPROVAL, canonical="合成甲", binding_scope=scope)
    apif = {"欧冠": {"91001": entry, "91002": dict(entry, canonical="合成乙")}}
    monkeypatch.setattr(apif_reconcile, "ALIASES", _write(tmp_path / "apif.json", apif))
    monkeypatch.setattr(
        apif_reconcile, "FDORG_ALIASES", _write(tmp_path / "fdorg.json", {"欧冠": {"92001": entry}})
    )

    def install(*decisions):
        path = _write(tmp_path / "approved.json", {"version": 1, "decisions": decisions})
        monkeypatch.setattr(apif_reconcile, "FIRST_TEAM_APPROVALS", path)

    return db, install


def _snapshot(db):
    with sqlite3.connect(db) as con:
        return (
            con.execute("SELECT * FROM teams ORDER BY id").fetchall(),
            con.execute(
                "SELECT match_id,home_team_id,away_team_id FROM matches ORDER BY match_id"
            ).fetchall(),
        )


def test_one_full_reconcile_creates_before_both_providers_and_repeats_safely(
    team_archive, tmp_path, monkeypatch
):
    db, install = team_archive
    install(FIRST)
    archive = tmp_path / "archive"
    export_feeds(db, archive, date(2025, 1, 2), "seed")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setenv("ZUCAI_DB", str(work / "data/zucai.db"))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.setattr(
        sys, "argv", ["feeds", "reconcile", "--archive", str(archive), "--run-id", "first"]
    )
    with responses.RequestsMock() as http:
        main()
        assert not http.calls
    db = tmp_path / "restored/data/zucai.db"
    report = restore_feeds(archive, db)["collection"]["apif"]
    assert report["created_first_teams"] == 1
    teams, matches = _snapshot(db)
    assert report["merged_teams"] == report["deleted_teams"] == 2
    assert report["rekeyed_matches"] == 2
    assert [(n, a) for _, n, a in teams[:-1]] == [("合成对手", "[]"), ("apif:team:91002", "[]")]
    tid, name, aliases = teams[-1]
    assert name == "合成甲"
    assert set(json.loads(aliases)) == {"apif:欧冠:team:91001", "fdorg:欧冠:team:92001"}
    assert matches == [("apif:1", tid, 1), ("apif:3", 4, 1), ("fdorg:2", tid, 1)]
    again = apif_reconcile.reconcile(db, "again")
    assert not again.get("created_first_teams")
    assert again["merged_teams"] == again["rekeyed_matches"] == 0
    assert _snapshot(db) == (teams, matches)


def test_approved_english_name_creates_first_team(team_archive):
    db, install = team_archive
    name = "Synthetic United"
    for path, key in ((apif_reconcile.ALIASES, "91001"), (apif_reconcile.FDORG_ALIASES, "92001")):
        aliases = json.loads(path.read_bytes())
        aliases["欧冠"][key]["canonical"] = name
        _write(path, aliases)
    install(dict(FIRST, canonical=name))

    report = apif_reconcile.reconcile(db, "english")
    teams, matches = _snapshot(db)
    tid, canonical, _ = teams[-1]
    assert report["created_first_teams"] == 1
    assert canonical == name
    assert matches == [("apif:1", tid, 1), ("apif:3", 4, 1), ("fdorg:2", tid, 1)]


def test_empty_list_keeps_missing_canonical_guard(team_archive):
    db, install = team_archive
    install()
    before = db.read_bytes()
    report = apif_reconcile.reconcile(db, "empty")
    assert report["merged_teams"] == report["rekeyed_matches"] == 0
    assert db.read_bytes() == before
    assert "规范球队在库中缺失" in (db.parent / "state/audit/apif_identity_merges.csv").read_text()


@pytest.mark.parametrize(
    "change",
    [
        {"status": "proposed"},
        {"approved_by": "other"},
        {"approved_utc": "2999-01-01T00:00:00Z"},
        {"review_url": "missing"},
        {"approval_pr": ""},
        {"canonical": ""},
        {"canonical": " 合成甲"},
        {"canonical": "apif:合成甲"},
        {"category": "club/men/senior/reserve"},
        {"provider_team_id": "91002"},
        {"competition_id": "3"},
        {"provider": "fdorg"},
        {"former_names": "合成旧名"},
        {"former_names": [""]},
        {"former_names": ["合成旧名队"]},
    ],
)
def test_invalid_or_unapproved_does_not_create_or_move(team_archive, change):
    db, install = team_archive
    install(dict(FIRST, **change))
    before = db.read_bytes()
    with pytest.raises(ValueError):
        apif_reconcile.reconcile(db, "invalid")
    assert db.read_bytes() == before


def test_creation_and_merging_roll_back_together(team_archive, monkeypatch):
    db, install = team_archive
    install(FIRST)
    before = _snapshot(db)

    def fail(*args):
        raise OSError("audit unavailable")

    monkeypatch.setattr(apif_reconcile, "write_audit", fail)
    with pytest.raises(OSError, match="audit unavailable"):
        apif_reconcile.reconcile(db, "rollback")
    assert _snapshot(db) == before


def test_creation_alone_survives_no_merges_and_assigns_no_aliases(team_archive):
    db, install = team_archive
    with sqlite3.connect(db) as con:
        con.execute("DELETE FROM matches")
    install(FIRST)
    report = apif_reconcile.reconcile(db, "no-games")
    assert report["created_first_teams"] == 1
    assert report["merged_teams"] == 0
    assert _snapshot(db)[0][-1][1:] == ("合成甲", "[]")


@pytest.mark.parametrize("collision", ["duplicate", "alias", "binding"])
def test_conflict_stops_whole_list(team_archive, collision):
    db, install = team_archive
    if collision == "duplicate":
        install(FIRST, FIRST)
    else:
        install(FIRST)
        value = "合成甲" if collision == "alias" else "apif:欧冠:team:91001"
        with sqlite3.connect(db) as con:
            con.execute("UPDATE teams SET aliases=? WHERE id=1", (json.dumps([value]),))
    before = db.read_bytes()
    with pytest.raises(ValueError, match="重复|占用"):
        apif_reconcile.reconcile(db, "collision")
    assert db.read_bytes() == before


def test_missing_approved_id_cannot_create_from_same_label_or_other_source(team_archive):
    db, install = team_archive
    install(FIRST)
    with sqlite3.connect(db) as con:
        con.execute("UPDATE teams SET name='apif:team:91003' WHERE id=2")
    before = _snapshot(db)
    apif_reconcile.reconcile(db, "different-id")
    assert _snapshot(db) == before


RENAMED = "合成新名"
APPROVED_RENAME = dict(FIRST, canonical=RENAMED, former_names=["合成甲"])


def _competition_names(name):
    for path, key in ((apif_reconcile.ALIASES, "91001"), (apif_reconcile.FDORG_ALIASES, "92001")):
        aliases = json.loads(path.read_bytes())
        aliases["欧冠"][key]["canonical"] = name
        _write(path, aliases)


def _seen_again(con):
    """The team's provider ID turns up bare, with one match."""
    con.execute("INSERT INTO teams VALUES(9,'apif:team:91001','[]')")
    con.execute(
        "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
        "kickoff_utc,status) VALUES('apif:77','apif','欧冠',9,1,"
        "'2025-04-02T12:00:00Z','scheduled')"
    )


def _created_renamed_and_seen_again(team_archive, *, keep_old_name=True):
    """The approved team exists, took a new name later, and its provider ID turns up bare again."""
    db, install = team_archive
    install(FIRST)
    apif_reconcile.reconcile(db, "first")
    with sqlite3.connect(db) as con:
        tid, aliases = con.execute("SELECT id,aliases FROM teams WHERE name='合成甲'").fetchone()
        labels = json.loads(aliases) + ["合成甲"] * keep_old_name
        con.execute(
            "UPDATE teams SET name=?,aliases=? WHERE id=?", (RENAMED, json.dumps(labels), tid)
        )
        _seen_again(con)
    return db, tid


@pytest.mark.parametrize("competition_name", ["合成甲", RENAMED])
def test_renamed_first_team_is_not_created_again_and_takes_the_bare_row(
    team_archive, competition_name
):
    db, tid = _created_renamed_and_seen_again(team_archive)
    _competition_names(competition_name)
    report = apif_reconcile.reconcile(db, "renamed")
    assert not report.get("created_first_teams")
    assert report["merged_teams"] == report["deleted_teams"] == report["rekeyed_matches"] == 1
    teams, matches = _snapshot(db)
    assert [(i, n) for i, n, _ in teams if i in (tid, 9) or n == "合成甲"] == [(tid, RENAMED)]
    assert ("apif:77", tid, 1) in matches
    again = apif_reconcile.reconcile(db, "again")
    assert again["merged_teams"] == again["rekeyed_matches"] == 0
    assert _snapshot(db) == (teams, matches)


@pytest.mark.parametrize(
    "broken", ["old name dropped", "competition names another", "row not renamed"]
)
def test_rename_that_does_not_meet_in_one_row_stops_whole_list(team_archive, broken):
    db, install = team_archive
    if broken == "row not renamed":
        install(FIRST)
        apif_reconcile.reconcile(db, "first")
        with sqlite3.connect(db) as con:
            con.execute("INSERT INTO teams VALUES(9,'apif:team:91001','[]')")
        _competition_names(RENAMED)
        install(dict(FIRST, canonical=RENAMED))
    else:
        db, _ = _created_renamed_and_seen_again(
            team_archive, keep_old_name=broken != "old name dropped"
        )
        _competition_names(RENAMED if broken == "old name dropped" else "合成对手")
    before = db.read_bytes()
    with pytest.raises(ValueError, match="不符|占用"):
        apif_reconcile.reconcile(db, "broken")
    assert db.read_bytes() == before


def _approved_rename(team_archive, *, bare, alias=False):
    """The list and the competition's names changed first. The stored row still has the old name."""
    db, install = team_archive
    install(FIRST)
    apif_reconcile.reconcile(db, "first")
    with sqlite3.connect(db) as con:
        tid, labels = con.execute("SELECT id,aliases FROM teams WHERE name='合成甲'").fetchone()
        if alias:
            labels = json.dumps([*json.loads(labels), RENAMED])
            con.execute("UPDATE teams SET aliases=? WHERE id=?", (labels, tid))
        if bare:
            _seen_again(con)
    _competition_names(RENAMED)
    install(APPROVED_RENAME)
    return db, install, tid


@pytest.mark.parametrize("bare", [True, False])
@pytest.mark.parametrize("alias", [True, False])
def test_an_approved_new_name_goes_to_the_same_row(team_archive, bare, alias):
    db, _, tid = _approved_rename(team_archive, bare=bare, alias=alias)
    before = _snapshot(db)
    report = apif_reconcile.reconcile(db, "rename")
    assert report["renamed_first_teams"] == 1 and "created_first_teams" not in report
    assert report["merged_teams"] == bare
    teams, matches = _snapshot(db)
    assert matches == [(key, tid if home == 9 else home, away) for key, home, away in before[1]]
    changed = [row for row in teams if row not in before[0]]
    assert [(i, name) for i, name, _ in changed] == [(tid, RENAMED)]
    labels = json.loads(changed[0][2])
    assert {"合成甲", "apif:欧冠:team:91001"} <= set(labels) and RENAMED not in labels
    assert not {"合成甲", "apif:team:91001"} & {name for _, name, _ in teams}
    again = apif_reconcile.reconcile(db, "again")
    assert "renamed_first_teams" not in again and _snapshot(db) == (teams, matches)


@pytest.mark.parametrize(
    "case, reason",
    [
        ("not listed", "占用"),
        ("taken", "占用"),
        ("taken alias", "占用"),
        ("another entry after", "重复"),
        ("another entry before", "重复"),
        ("same former name", "重复"),
        ("both", "重复"),
        ("names differ", "不符"),
    ],
)
def test_a_new_name_is_never_guessed(team_archive, case, reason):
    db, install, _ = _approved_rename(team_archive, bare=True)
    another = dict(FIRST, provider_team_id="91003")
    if case == "not listed":
        install(dict(APPROVED_RENAME, former_names=["合成别名"]))
    elif case == "another entry after":
        install(APPROVED_RENAME, another)
    elif case == "another entry before":
        install(another, APPROVED_RENAME)
    elif case == "same former name":
        install(APPROVED_RENAME, dict(another, canonical="合成丙", former_names=["合成甲"]))
    elif case == "both":
        install(dict(APPROVED_RENAME, former_names=["合成甲", RENAMED]))
    elif case == "names differ":
        _competition_names("合成甲")
    elif case == "taken alias":
        with sqlite3.connect(db) as con:
            con.execute("UPDATE teams SET aliases=? WHERE id=1", (json.dumps([RENAMED]),))
    else:
        with sqlite3.connect(db) as con:
            con.execute("UPDATE teams SET name=? WHERE id=1", (RENAMED,))
    before = db.read_bytes()
    with pytest.raises(ValueError, match=reason):
        apif_reconcile.reconcile(db, "broken")
    assert db.read_bytes() == before


def test_new_name_already_an_alias_still_needs_matching_approval(team_archive):
    db, _, _ = _approved_rename(team_archive, bare=False, alias=True)
    _competition_names("合成甲")
    before = db.read_bytes()
    with pytest.raises(ValueError, match="对照不符"):
        apif_reconcile.reconcile(db, "stale")
    assert db.read_bytes() == before


def test_blank_former_name_reports_invalid_approval(team_archive):
    db, install = team_archive
    install(dict(FIRST, former_names=["   "]))
    before = db.read_bytes()
    with pytest.raises(ValueError, match="一线队建档批准、类别或规范名无效"):
        apif_reconcile.reconcile(db, "blank")
    assert db.read_bytes() == before


def test_row_renamed_before_the_list_is_left_alone(team_archive):
    db, tid = _created_renamed_and_seen_again(team_archive)
    _competition_names(RENAMED)
    team_archive[1](APPROVED_RENAME)
    report = apif_reconcile.reconcile(db, "both")
    assert not report.keys() & set(apif_reconcile.FIRST_TEAM_COUNTS)
    assert report["merged_teams"] == report["rekeyed_matches"] == 1
    assert [name for i, name, _ in _snapshot(db)[0] if i in (tid, 9)] == [RENAMED]


@pytest.mark.parametrize("name", ["合成 B", "合成女", "合成 U21"])
def test_creation_vetoes_category_marker_even_when_approved_names_match(team_archive, name):
    db, install = team_archive
    aliases = json.loads(apif_reconcile.ALIASES.read_bytes())
    aliases["欧冠"]["91001"]["canonical"] = name
    _write(apif_reconcile.ALIASES, aliases)
    install(dict(FIRST, canonical=name))
    before = db.read_bytes()
    with pytest.raises(ValueError, match="规范名无效"):
        apif_reconcile.reconcile(db, "category-marker")
    assert db.read_bytes() == before


@pytest.mark.parametrize("status", ["auto_verified", "proposed"])
def test_creation_needs_owner_approved_alias(team_archive, status):
    db, install = team_archive
    aliases = json.loads(apif_reconcile.ALIASES.read_bytes())
    aliases["欧冠"]["91001"]["status"] = status
    _write(apif_reconcile.ALIASES, aliases)
    install(FIRST)
    before = db.read_bytes()
    with pytest.raises(ValueError, match="与已批准的赛事对照不符"):
        apif_reconcile.reconcile(db, "unapproved-alias")
    assert db.read_bytes() == before


def test_creation_checks_category_of_alias_scope(team_archive):
    db, install = team_archive
    aliases = json.loads(apif_reconcile.ALIASES.read_bytes())
    aliases["欧冠"]["91001"]["binding_scope"]["category"] = "club/women/senior/first"
    _write(apif_reconcile.ALIASES, aliases)
    install(FIRST)
    before = db.read_bytes()
    with pytest.raises(ValueError, match="与已批准的赛事对照不符"):
        apif_reconcile.reconcile(db, "category-mismatch")
    assert db.read_bytes() == before


def test_preview_does_not_even_read_first_team_approvals(team_archive, monkeypatch, tmp_path):
    from zucai.identity_rehearsal import _Trial

    db, _ = team_archive
    monkeypatch.setattr(apif_reconcile, "FIRST_TEAM_APPROVALS", tmp_path / "missing.json")
    aliases = json.loads(apif_reconcile.ALIASES.read_bytes())
    before = db.read_bytes()
    report = apif_reconcile.reconcile(db, "preview", _preview=_Trial(aliases, []))
    assert "created_first_teams" not in report and not report["rekeyed_matches"]
    assert db.read_bytes() == before


@pytest.mark.committed_team_aliases
def test_committed_first_teams_pass_the_program_check_and_match_their_formal_entries():
    root = Path(__file__).resolve().parents[1]
    document = read_json(apif_reconcile.FIRST_TEAM_APPROVALS)
    aliases = read_json(apif_reconcile.ALIASES)
    categories = load_categories(load_registry())
    assert document["version"] == 1 and document["decisions"]
    ids, names = set(), set()
    for row in document["decisions"]:
        key, name, league = _approved(row, categories)
        assert key not in ids and name.casefold() not in names
        ids.add(key)
        names.add(name.casefold())
        # The same check create_first_teams makes before it adds a team row.
        entry = aliases[league][key]
        assert entry["status"] == "approved" and entry["canonical"] == name
        assert entry.get("binding_scope", {}).get("category", row["category"]) == row["category"]
        assert row["evidence"]
        for proof in row["evidence"]:
            if "path" in proof:
                digest = hashlib.sha256((root / proof["path"]).read_bytes()).hexdigest()
                assert digest == proof["sha256"]
