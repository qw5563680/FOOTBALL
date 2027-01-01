"""A checkpoint opens only the published shards that it does not repeat byte for byte."""

import copy
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from test_stats_rows import FIXTURE, LocalRelease, publish, seed
from zucai import stats_rows
from zucai.db import get_engine, session_scope
from zucai.models import Match, MatchStat
from zucai.stats_archive import read_rows_manifest, row_snapshot
from zucai.stats_schema import STATS_COLUMNS

SEASONS = ("2223", "2324", "2425")


@pytest.fixture
def library(tmp_path):
    """Three seasons of one league, two rows in each."""
    path = tmp_path / "feeds.db"
    seed(path, versions=0)
    data = json.loads(FIXTURE.read_text())
    engine = get_engine(path)
    with session_scope(engine) as session:
        for season in SEASONS:
            day = f"20{season[:2]}-11-05"
            match = f"fd:E0:{day.replace('-', '')}:home:away"
            kickoff = f"{day}T19:00:00Z"
            session.add(Match(**dict(data["matches"][0], match_id=match, kickoff_utc=kickoff)))
            session.flush()
            for version in (1, 2):
                stat = dict(copy.deepcopy(data["stat"]), match_id=match, provider_fixture_id=match)
                stat.update(version=version, value=version, raw_sha256=f"{version}" * 64)
                session.add(MatchStat(**stat))
    engine.dispose()
    return path


@pytest.fixture
def opened(monkeypatch):
    """The seasons of the shards whose rows were read, not merely checked as files."""
    seasons, read = [], stats_rows._read_shard

    def counted(compressed, shard, diagnostics):
        seasons.append(shard["provider_season"])
        yield from read(compressed, shard, diagnostics)

    monkeypatch.setattr(stats_rows, "_read_shard", counted)
    return seasons


def _change(path, statement):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(statement)


def _grow_middle_season(library):
    with closing(sqlite3.connect(library)) as db, db:
        row = list(db.execute("SELECT * FROM match_stats WHERE id=3").fetchone())
        for name, value in dict(id=7, version=3, raw_sha256="3" * 64).items():
            row[list(STATS_COLUMNS["match_stats"]).index(name)] = value
        db.execute(f"INSERT INTO match_stats VALUES ({','.join('?' * len(row))})", row)


def test_only_a_changed_season_is_read_again(tmp_path, library, opened):
    release = LocalRelease(tmp_path / "release")
    first = publish(library, tmp_path / "one", release)
    assert [shard["provider_season"] for shard in first["row_shards"]] == list(SEASONS)
    again = publish(library, tmp_path / "two", release, run_id="two", previous=first)
    assert opened == [] and again["row_shards"] == first["row_shards"]
    assert sorted(release.downloads) == sorted((s["tag"], s["name"]) for s in first["row_shards"])
    for old, new in zip(first["row_shards"], again["row_shards"], strict=True):
        assert old is not new
        assert old["counts"] is not new["counts"]
    assert again["snapshot"] == first["snapshot"]
    assert not list((tmp_path / "two").glob("stats-rows-*"))

    _grow_middle_season(library)
    grown = publish(library, tmp_path / "three", release, run_id="three")
    assert opened == ["2324"]
    old, new = first["row_shards"], grown["row_shards"]
    assert new[0] == old[0] and new[2] == old[2]
    assert new[1]["rows"] == 3 and new[1]["sha256"] != old[1]["sha256"]
    with closing(sqlite3.connect(library)) as db:
        assert grown["snapshot"] == row_snapshot(db)


@pytest.mark.parametrize(
    "damage,error",
    [
        # One digit for another: the packed season keeps its size.
        ("UPDATE match_stats SET value=8 WHERE id=3", "冲突"),
        ("DELETE FROM match_stats WHERE id=3", "不完整"),
        ("DELETE FROM match_stats WHERE id IN (3,4)", "不完整"),
        (
            f"UPDATE match_stats SET version=3, raw_sha256='{'3' * 64}',"
            " (match_id, provider_fixture_id) ="
            " (SELECT match_id, provider_fixture_id FROM match_stats WHERE id=1) WHERE id=3",
            "冲突",
        ),
    ],
    ids=["changed", "lost", "season lost", "moved to another season"],
)
def test_a_lost_or_changed_row_still_stops_the_checkpoint(tmp_path, library, opened, damage, error):
    release = LocalRelease(tmp_path / "release")
    before = publish(library, tmp_path / "one", release)
    stored = sorted(path.name for path in (release.root / "stats-raw-202611").iterdir())
    _change(library, damage)
    with pytest.raises(ValueError, match=error):
        publish(library, tmp_path / "two", release, run_id="two")
    assert "2324" in opened and "2425" not in opened
    assert read_rows_manifest(library) == before
    assert sorted(path.name for path in (release.root / "stats-raw-202611").iterdir()) == stored


def test_a_run_that_corrects_teams_reads_every_season(tmp_path, library, opened):
    release = LocalRelease(tmp_path / "release")
    first = publish(library, tmp_path / "one", release)
    nothing = SimpleNamespace(corrected=lambda table, row: None)
    again = publish(library, tmp_path / "two", release, run_id="two", team_corrections=nothing)
    assert opened == list(SEASONS) and again["row_shards"] == first["row_shards"]


def test_corrupt_unchanged_cache_stops_upload_of_a_changed_season(tmp_path, library, opened):
    release = LocalRelease(tmp_path / "release")
    cache = tmp_path / "cache"
    first = publish(library, tmp_path / "one", release, shard_cache=cache)
    release.uploaded_tags.clear()
    _grow_middle_season(library)
    # Same length, different bytes. This shard comes after the one waiting to be uploaded.
    cached = cache / (first["row_shards"][-1]["sha256"] + ".jsonl.zst")
    data = bytearray(cached.read_bytes())
    data[-1] ^= 1
    cached.write_bytes(data)
    with pytest.raises(ValueError, match="SHA256"):
        publish(library, tmp_path / "two", release, run_id="two", shard_cache=cache)
    assert opened == ["2324"]
    assert not release.uploaded_tags and read_rows_manifest(library) == first


def test_matching_bytes_do_not_excuse_wrong_row_counts(tmp_path, library, opened):
    release = LocalRelease(tmp_path / "release")
    first = publish(library, tmp_path / "one", release)
    release.uploaded_tags.clear()
    # The manifest totals still add up. Reading each affected shard reveals the mismatch.
    for shard, delta in zip(first["row_shards"][:2], (1, -1), strict=True):
        shard["rows"] += delta
        shard["counts"]["match_stats"] += delta
    with pytest.raises(ValueError, match="分片行数校验失败"):
        publish(library, tmp_path / "two", release, run_id="two", previous=first)
    assert opened == ["2223"] and not release.uploaded_tags


def test_identical_bytes_under_another_name_still_require_verification(tmp_path, library, opened):
    release = LocalRelease(tmp_path / "release")
    first = publish(library, tmp_path / "one", release)
    shard = first["row_shards"][1]
    path = release.root / shard["tag"] / shard["name"]
    shard["name"] = "stats-rows-legacy-2324.jsonl.zst"
    path.rename(path.with_name(shard["name"]))
    again = publish(library, tmp_path / "two", release, run_id="two", previous=first)
    assert opened == ["2324"]
    assert again["row_shards"][1]["name"] == path.name
