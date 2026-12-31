import csv
from datetime import UTC, datetime
from types import SimpleNamespace

from zucai.apif_identity_metrics import record_matches


def capture(sha, days, *, complete=True):
    games = [
        SimpleNamespace(
            provider_match_id=number,
            competition_code="95",
            league="葡甲",
            kickoff_utc=datetime(2026, 12, day, 18, tzinfo=UTC),
            home_provider_id=number + 1,
            away_provider_id=number + 2,
            home_raw="Home",
            away_raw="Away",
        )
        for number, day in days.items()
    ]
    scope = dict(league_id="95", season=2026)
    return dict(games=games, scope=scope, complete=complete, raw_sha256=sha * 64)


def stored(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return [
            (row["provider_match_id"], row["raw_sha256"][0], row["kickoff_utc"][8:10])
            for row in csv.DictReader(stream)
        ]


def test_a_refreshed_season_replaces_its_own_rows(tmp_path):
    path = tmp_path / "state/audit/apif_identity_matches.csv"
    record_matches(path, [capture("a", {10: 1, 20: 2, 30: 3})])
    # 20 was moved and 30 is gone from the page: its last known row stays.
    record_matches(path, [capture("b", {10: 1, 20: 5})])
    assert stored(path) == [("30", "a", "03"), ("10", "b", "01"), ("20", "b", "05")]
    before = path.read_bytes()
    record_matches(path, [capture("b", {10: 1, 20: 5})])
    assert path.read_bytes() == before


def test_an_incomplete_page_removes_nothing(tmp_path):
    path = tmp_path / "state/audit/apif_identity_matches.csv"
    record_matches(path, [capture("a", {10: 1, 20: 2})])
    record_matches(path, [capture("b", {10: 4}, complete=False)])
    assert stored(path) == [("10", "a", "01"), ("20", "a", "02"), ("10", "b", "04")]
