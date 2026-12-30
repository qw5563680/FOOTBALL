"""CLI paths are offline by default; even index-only acquisition requires Actions."""

import json
from datetime import date
from pathlib import Path

import pytest

from test_stats_rows import FIXTURE as ROW_FIXTURE
from test_stats_rows import LocalRelease, rows, seed
from zucai.cli import build_parser, main
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.models import Match, MatchStat
from zucai.sources.api_football import LEAGUES, ApiFootball
from zucai.sources.football_data import read_json
from zucai.stats_command import fetch_index
from zucai.stats_link import INDEX_REQUEST_LEAGUES
from zucai.stats_rows import publish_rows


def test_stats_cli_exposes_offline_replays():
    args = build_parser().parse_args(
        [
            "stats",
            "ingest-fd",
            "--db",
            "feeds.db",
            "--raw-file",
            "E0.csv",
            "--div",
            "E0",
            "--season",
            "2425",
        ]
    )
    assert args.stats_command == "ingest-fd" and args.raw_file == Path("E0.csv")
    args = build_parser().parse_args(
        [
            "stats",
            "link",
            "--db",
            "feeds.db",
            "--raw-file",
            "fixtures.json",
            "--league",
            "2",
            "--season",
            "2024",
        ]
    )
    assert args.fetch is False
    assert (
        main(
            [
                "stats",
                "ingest-fd",
                "--db",
                "missing.db",
                "--raw-file",
                "missing.csv",
                "--div",
                "E0",
                "--season",
                "2425",
            ]
        )
        == 2
    )


def test_restore_cli_uses_each_shards_recorded_release_tag(tmp_path, monkeypatch):
    source = tmp_path / "source" / "feeds.db"
    source.parent.mkdir()
    seed(source)
    release, assets = LocalRelease(tmp_path / "release"), tmp_path / "assets"
    first_tag, next_tag = "stats-raw-202612", "stats-raw-202612-2"
    fixture = json.loads(ROW_FIXTURE.read_bytes())
    match_id = "fd:D1:20241001:home:away"
    stat = dict(fixture["stat"], match_id=match_id, provider_fixture_id=match_id)
    engine = get_engine(source)
    try:
        with session_scope(engine) as session:
            session.add(Match(**dict(fixture["matches"][0], match_id=match_id, league="德甲")))
            session.flush()
            session.add(MatchStat(**stat))
        previous = publish_rows(source, assets, release=release, tag=first_tag, run_id="first")
        with session_scope(engine) as session:
            session.add(
                MatchStat(**dict(stat, version=2, raw_sha256="b" * 64, value=4, raw_value=4))
            )
    finally:
        engine.dispose()
    block = publish_rows(source, assets, release=release, tag=next_tag, run_id="next")
    older = {shard["league"]: shard for shard in previous["row_shards"]}
    current = {shard["league"]: shard for shard in block["row_shards"]}
    assert current["英超"] == older["英超"]
    assert current["德甲"]["tag"] == next_tag
    assert current["德甲"]["sha256"] != older["德甲"]["sha256"]
    assert block["checksum_asset"]["tag"] == next_tag
    assert {path.name for path in (release.root / next_tag).iterdir()} == {
        current["德甲"]["name"],
        block["checksum_asset"]["name"],
    }
    checksum = release.root / next_tag / block["checksum_asset"]["name"]
    assert set(checksum.read_text().splitlines()) == {
        f"{shard['sha256']}  {shard['name']}" for shard in current.values()
    }
    archive = tmp_path / "archive"
    export_feeds(source, archive, date(2026, 12, 7), "rollover")
    monkeypatch.setattr("zucai.stats_release.ReleaseStore", lambda _repository: release)

    restored = tmp_path / "restored" / "feeds.db"
    restore_feeds(archive, restored)
    command = ["stats", "restore-rows", "--db", str(restored), "--archive", str(archive)]
    release.downloads.clear()
    assert main([*command, "--release", next_tag]) == 0
    assert [tag for tag, _ in release.downloads] == [next_tag]
    assert rows(restored) == rows(source)[1:]

    release.downloads.clear()
    assert main(command) == 0
    assert set(release.downloads) == {
        (shard["tag"], shard["name"]) for shard in block["row_shards"]
    }
    assert rows(restored) == rows(source)


def test_index_fetch_blocked_locally_before_client_creation(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(ValueError, match="Actions"):
        fetch_index(tmp_path / "feeds.db", league_id=2, season=2024)


def test_index_only_never_enters_normal_or_identity_importer(tmp_path):
    config = read_json(LEAGUES)
    assert config["2"]["index_only"] is True
    assert INDEX_REQUEST_LEAGUES == {2, 39, 140, 135, 78, 61, 88, 94, 40, 62, 71}
    for identity in (False, True):
        client = ApiFootball(
            leagues=config, quota_path=tmp_path / "quota.json", identity_only=identity
        )
        assert "2" not in client.leagues
        with pytest.raises(ValueError):
            client._scope(league_id=2, season=2024)
        client.session.close()


def test_unsupported_players_qualification_does_not_exclude_league_phase():
    config = json.loads(
        (Path(__file__).parents[1] / "data/api_football/stats_coverage.json").read_text()
    )
    cups = [
        r
        for r in config["unsupported"]
        if r["endpoint"] == "fixtures/players" and 3 in r["leagues"]
    ]
    assert len(cups) == 1 and cups[0]["stage"] == "qualification"


def test_actions_index_fetch_is_one_fixture_page_with_quota(tmp_path, monkeypatch):
    import responses

    from zucai.sources.base import RawStore

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-test-placeholder")
    fixture = json.loads((Path(__file__).parents[1] / "data/fixtures/t31/fixture.json").read_text())
    raw = dict(
        get="fixtures",
        parameters={"league": "2", "season": "2024"},
        errors=[],
        results=1,
        paging={"current": 1, "total": 1},
        response=[fixture],
    )
    database = tmp_path / "feeds.db"
    database.touch()
    with responses.RequestsMock() as http:
        http.get(
            "https://v3.football.api-sports.io/fixtures?league=2&season=2024",
            json=raw,
            headers={
                "x-ratelimit-requests-limit": "7500",
                "x-ratelimit-requests-remaining": "7499",
            },
        )
        result = fetch_index(database, league_id=2, season=2024)
        assert len(http.calls) == 1
    meta = RawStore(tmp_path / "raw").load_metadata(result)
    assert meta["quota_headers"]["x-ratelimit-requests-limit"] == "7500"
    assert json.loads(result.read_text()) == raw
    with pytest.raises(ValueError, match="索引请求"):
        fetch_index(database, league_id=3, season=2024)


@pytest.mark.parametrize("league_id", [2, 39])
def test_public_index_fetch_keeps_import_scope_and_uses_shared_quota(
    tmp_path, monkeypatch, league_id
):
    import responses

    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-test-placeholder")
    fixture = json.loads((Path(__file__).parents[1] / "data/fixtures/t31/fixture.json").read_text())
    fixture["league"]["id"] = league_id
    raw = dict(
        get="fixtures",
        parameters={"league": str(league_id), "season": "2024"},
        errors=[],
        results=1,
        paging={"current": 1, "total": 1},
        response=[fixture],
    )
    from zucai.sources.base import RawStore

    client = ApiFootball(store=RawStore(tmp_path / "raw"), quota_path=tmp_path / "quota.json")
    try:
        original_scopes = dict(client.leagues)
        with responses.RequestsMock() as http:
            http.get(
                f"https://v3.football.api-sports.io/fixtures?league={league_id}&season=2024",
                json=raw,
                headers={
                    "x-ratelimit-requests-limit": "7500",
                    "x-ratelimit-requests-remaining": "7499",
                },
            )
            path = client.fetch_index_raw(league_id=league_id, season=2024)
            assert len(http.calls) == 1 and client.request_count == 1
        assert json.loads(path.read_text()) == raw
        assert client.leagues == original_scopes and client.quota.reserve == 10
        assert (
            client.store.load_metadata(path)["quota_headers"]["x-ratelimit-requests-limit"]
            == "7500"
        )
        for bad in (3, 98):
            with pytest.raises(ValueError, match="索引请求"):
                client.fetch_index_raw(league_id=bad, season=2024)
        assert client.request_count == 1
    finally:
        client.session.close()
