"""Offline checks for the identity evidence used in the daily team list."""

import json
import sqlite3

import pytest
import responses

from test_t68_jc_kickoffs import module as module
from test_t68_jc_kickoffs import verified_db_archive
from test_t96_jc_candidate_queue import KO, NOW, approve, write_queue
from test_t96_jc_candidate_queue import fixture as fixture
from zucai.cloud_feeds import restore_feeds
from zucai.identity_binding import _category_veto, _source_label_veto
from zucai.jc_candidate_queue import resolve_pending


@pytest.mark.parametrize(
    "name",
    [
        "城二队",
        "城U21队",
        "城U21",
        "城B队",
        "City Féminin",
        "City Féminines",
        "City Frauen",
        "City Femenino",
        "City Femení",
        "City Femminile",
        "City Ladies",
        "City WFC",
        "City U21s",
        "City Sub-20",
        "City Vrouwen",
        "City Kvinner",
    ],
)
def test_negative_labels_block_senior_men(name):
    assert _category_veto(name, "club/men/senior/first")


def test_negative_labels_preserve_categories_and_scoped_exceptions():
    assert not _category_veto("女王巡游", "club/men/senior/first")
    assert not _category_veto("城U21队", "national/men/U21/first")
    assert not _category_veto("City Sub-20", "club/men/U20/first")
    assert not _category_veto("城二队", "club/men/senior/reserve")
    assert not _category_veto("City WFC", "club/women/senior/first")
    assert not _source_label_veto(
        dict(
            home_name="Willem II",
            home_category="club/men/senior/first",
            home_category_exception={"allowed_labels": ["Willem II"]},
        ),
        "home",
    )


@responses.activate
@pytest.mark.parametrize("change", ["added", "edited", "deleted"])
def test_catalogue_preserves_old_aliases_and_archive_digest(tmp_path, module, monkeypatch, change):
    path = tmp_path / "aliases.json"
    old = {"英联赛杯": {"旧名": {"canonical": "加的夫城", "status": "approved"}}}
    path.write_text(json.dumps(old))
    monkeypatch.setattr(module, "ALIASES_PATH", path)
    archive = verified_db_archive(tmp_path)
    database = tmp_path / "work/data/zucai.db"
    restore_feeds(archive, database)
    module.collect_kickoffs(database, "offline", archive=archive)
    before = module.plan_kickoffs(database.parent)["verified"]
    old["英联赛杯"]["别名"] = {"canonical": "切尔西", "status": "approved"}
    if change == "deleted":
        del old["英联赛杯"]["旧名"]
    if change == "edited":
        old["英联赛杯"]["旧名"]["canonical"] = "切尔西"
    path.write_text(json.dumps(old))
    if change == "added":
        evidence = module.plan_kickoffs(database.parent)["verified"][0]["evidence"][0]
        for key in ("snapshot_key", "aliases_sha256", "aliases_path", "kickoff_utc"):
            assert evidence[key] == before[0]["evidence"][0][key]
    else:
        with pytest.raises(ValueError, match="英联赛杯.*旧名"):
            module.plan_kickoffs(database.parent)
    assert not responses.calls


@pytest.mark.parametrize(
    "kind", ["matched", "missing", "other_side", "ambiguous", "not_approved", "other_kickoff"]
)
def test_generic_queue_requires_same_fixture_and_approved_binding(fixture, kind):
    database, entry = fixture
    queue = write_queue(database, entry)
    queue.write_text(queue.read_text().replace("测试联赛", "杯赛"))
    with sqlite3.connect(database) as db:
        db.execute("UPDATE matches SET league='杯赛'")
        db.execute("UPDATE teams SET aliases=? WHERE id=1", (json.dumps(["apif:洲际杯:team:91"]),))
        for i in range({"missing": 0, "ambiguous": 2}.get(kind, 1)):
            pair = (2, 1) if kind == "other_side" else (1, 2)
            kickoff = KO.replace("19:30", "20:30") if kind == "other_kickoff" else KO
            db.execute(
                "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
                "kickoff_utc,status) VALUES(?, 'apif','洲际杯',?,?,?,'scheduled')",
                (f"apif:{42 + i}", *pair, kickoff),
            )
    aliases = {"apif": {"洲际杯": {"91": approve()}}} if kind != "not_approved" else {}
    changed = resolve_pending(database, "offline", recorded=NOW, aliases=aliases)
    assert changed == (kind == "matched")
    if changed:
        proof = json.loads(queue.read_bytes())["杯赛"]["样本队"]["resolution"]
        assert proof["binding"] == "apif:洲际杯:team:91"
        assert proof["provider_matches"] == ["apif:42"]
