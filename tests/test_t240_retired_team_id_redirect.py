"""A team number can outlive multiple FD merges. All releases and teams are local."""

import json
import logging
import sqlite3

import pytest

from test_stats_rows import FIXTURE, LocalRelease, publish, rows, seed
from test_t199_fd_split_identities import _aliases
from test_t199_fd_split_identities import database as database
from zucai.db import get_engine, session_scope
from zucai.models import Match, MatchStat, Team
from zucai.stats_archive import ROWS_MANIFEST, read_rows_manifest
from zucai.stats_identity import approved_fd_merges, reconcile_fd_aliases
from zucai.stats_rows import _identity_redirects, restore_rows


def _approved(source, old, new):
    entry = approved_fd_merges()["英超", source]
    return dict(
        old_team_id=old,
        new_team_id=new,
        league="英超",
        source_name=source,
        canonical=entry["canonical"],
        approval_url=entry["approval_pr"],
    )


@pytest.fixture
def retired(tmp_path):
    path = tmp_path / "feeds.db"
    release = LocalRelease(tmp_path / "release")
    seed(path)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE teams SET name='西汉姆联' WHERE id=1")
        db.execute("UPDATE teams SET name='诺维奇' WHERE id=2")
        db.executemany(
            "INSERT INTO teams(name,aliases) VALUES(?,'[]')",
            [("海牙",), ("南安普敦",), ("West Ham",)],
        )
        db.execute("UPDATE matches SET home_team_id=5")
        db.execute("UPDATE match_stats SET team_id=5")
    previous = publish(path, tmp_path / "original", release)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE matches SET home_team_id=1")
        db.execute("UPDATE match_stats SET team_id=1")
        db.execute("DELETE FROM teams WHERE id=5")
    legacy = dict(
        old_team_id=9,
        new_team_id=3,
        approval_url=approved_fd_merges()["荷甲", "Den Haag"]["approval_pr"],
    )
    previous["identity_redirects"] = [
        legacy,
        _approved("West Ham", 5, 1),
        _approved("Southampton", 7, 4),
    ]
    return path, release, previous


def _add_new_team(path):
    engine = get_engine(path)
    with session_scope(engine) as session:
        team = Team(id=5, name="Norwich")
        session.add(team)
        session.flush()
        assert team.id == 5  # In the old archive, Norwich already had the retired ID.
        stat = json.loads(FIXTURE.read_bytes())["stat"]
        session.get(Match, stat["match_id"]).away_team_id = team.id
        stat.update(team_id=team.id, side="away", record_key="away:shots")
        session.add(MatchStat(**stat))
    engine.dispose()


@pytest.fixture
def reused(retired, tmp_path):
    path, release, previous = retired
    publish(path, tmp_path / "merged", release, previous=previous, run_id="merged")
    _add_new_team(path)
    return path, release, previous["identity_redirects"]


def test_sqlite_reuse_drops_only_the_stale_redirect_and_round_trips(reused, tmp_path, caplog):
    path, release, redirects = reused
    with caplog.at_level(logging.INFO, logger="zucai.stats_rows"):
        publish(path, tmp_path / "new", release, run_id="new")
    assert caplog.messages.count("旧球队编号 5 已发给 Norwich，去掉旧的换号记录") == 1
    assert read_rows_manifest(path)["identity_redirects"] == [redirects[0], redirects[2]]
    expected = rows(path)
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM match_stats")
    assert restore_rows(path, release=release)["match_stats"] == 2
    assert rows(path) == expected
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT side,team_id FROM match_stats ORDER BY id").fetchall() == [
            ("home", 1),
            ("away", 5),
        ]


def test_unmigrated_shard_still_blocks_publication(retired, tmp_path):
    path, release, previous = retired
    _add_new_team(path)  # The previous shard still says the home team was #5.
    before = (tmp_path / ROWS_MANIFEST).read_bytes()
    with pytest.raises(ValueError, match="技术数据行 ID 冲突"):
        publish(path, tmp_path / "blocked", release, previous=previous, run_id="blocked")
    assert (tmp_path / ROWS_MANIFEST).read_bytes() == before


def test_second_retirement_of_same_id_uses_only_second_merge(reused, tmp_path):
    path, release, _ = reused
    publish(path, tmp_path / "new", release, run_id="new")
    with sqlite3.connect(path) as db:
        db.execute("UPDATE matches SET away_team_id=2 WHERE away_team_id=5")
        db.execute("UPDATE match_stats SET team_id=2 WHERE team_id=5")
        db.execute("DELETE FROM teams WHERE id=5")
    previous = read_rows_manifest(path)
    second = _approved("Norwich", 5, 2)
    previous["identity_redirects"].append(second)
    block = publish(path, tmp_path / "second", release, previous=previous, run_id="second")
    assert [r for r in block["identity_redirects"] if r["old_team_id"] == 5] == [second]
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM match_stats")
    restore_rows(path, release=release)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT team_id FROM match_stats ORDER BY id").fetchall() == [(1,), (2,)]


def test_automatic_redirect_still_checks_unused_and_original_name(database, tmp_path, monkeypatch):
    _aliases(
        tmp_path, monkeypatch, {"法甲": {"Pau FC": dict(canonical="波城", status="auto_verified")}}
    )
    result = reconcile_fd_aliases(database, "auto")
    (item,) = result["identity_redirects"]
    assert item["kind"] == "automatic_fd_name"
    with sqlite3.connect(database) as db:
        assert _identity_redirects(db, result) == {7: 4}
        db.execute("INSERT INTO teams(id,name,aliases) VALUES(7,?,'[]')", (item["source_name"],))
        with pytest.raises(ValueError, match="跨联赛 fd 身份与球队绑定或来源对照不符"):
            _identity_redirects(db, result)
        db.execute("UPDATE teams SET name='新队' WHERE id=7")
        assert _identity_redirects(db, result) == {}


def test_without_reuse_manifest_stays_byte_identical(retired, tmp_path):
    path, release, previous = retired
    publish(path, tmp_path / "merged", release, previous=previous, run_id="merged")
    before = (tmp_path / ROWS_MANIFEST).read_bytes()
    assert json.loads(before)["identity_redirects"] == previous["identity_redirects"]
    publish(path, tmp_path / "again", release, run_id="merged")
    assert (tmp_path / ROWS_MANIFEST).read_bytes() == before


def test_legacy_source_name_and_duplicate_reused_id(retired):
    path, _, previous = retired
    legacy = previous["identity_redirects"][0]
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO teams(id,name,aliases) VALUES(9,'Den Haag','[]')")
        assert _identity_redirects(db, previous) == {9: 3, 5: 1, 7: 4}
        db.execute("UPDATE teams SET name='新队' WHERE id=9")
        assert _identity_redirects(db, previous) == {5: 1, 7: 4}
        previous["identity_redirects"].append(legacy)
        with pytest.raises(ValueError, match="缺少有效的批准记录"):
            _identity_redirects(db, previous)


def test_active_redirect_still_requires_approval_source_and_target(retired):
    path, _, previous = retired
    item = previous["identity_redirects"][1]
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO teams(name,aliases) VALUES('West Ham','[]')")
        assert _identity_redirects(db, previous)[5] == 1
        incomplete = dict(item)
        del incomplete["source_name"]
        for damaged in (incomplete, dict(item, approval_url="wrong"), dict(item, new_team_id=2)):
            with pytest.raises(ValueError, match="球队身份 redirect"):
                _identity_redirects(db, {"identity_redirects": [damaged]})
