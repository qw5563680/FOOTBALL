"""Read-only T193 season census, runnable against a restored database with --database."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from test_t185_health_check import _run as run_health_check
from test_train_output_t16 import training_db as training_db
from zucai.db import get_engine
from zucai.models import Match, Team
from zucai.predict import seasons
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_check, history, t164_context
from zucai.predict.goal_pricing.health_check import _digest
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import LeagueTables, LeagueZone, read_league_zones
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.replay import _read_session
from zucai.predict.seasons import season_bounds, season_for


class _Census(LeagueTables):
    """Inspect the same series even if extra identities invalidate the final standings."""

    def __init__(self, *args):
        self.played = {}
        super().__init__(*args)

    def _build_checkpoints(self, rows, zone):
        stamps, states = super()._build_checkpoints(rows, zone)
        first = rows[0][2]
        league = first["league"]
        key = league, season_for(first["kickoff_utc"], league)
        fixtures = {(r["home_id"], r["away_id"], r["kickoff_utc"]) for _, _, r in rows}
        if len(fixtures) != len(stamps):
            raise ValueError(f"{key} 自查场数与建表场数不一致")
        self.played[key] = Counter(team for h, a, _ in fixtures for team in (h, a))
        return stamps, states


def inspect_seasons(database, cutoff):
    database = database.resolve(strict=True)
    fingerprint = _digest(database)
    zones = read_league_zones()
    corpus = history.load_corpus(database, with_absences=True)
    engine = _read_session(database)
    try:
        with Session(engine) as session:
            rounds = read_schedule_rounds(session)
            names = dict(session.execute(select(Team.id, Team.name)).all())
    finally:
        engine.dispose()
    rows = t164_context.full_history(corpus, cutoff, neutral_venues=NeutralVenues.read())
    schedule = MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
    played = _Census(rows, zones, schedule.rounds).played
    seasons = []
    for key, zone in sorted(zones.items()):
        start, end = season_bounds(key[1], key[0])
        if start >= cutoff:
            continue
        counts = played.get(key, {})
        seasons.append(
            dict(
                league=key[0],
                season=key[1],
                boundary_passed=end <= cutoff,
                expected_teams=zone.teams,
                actual_teams=len(counts),
                rounds=zone.rounds,
                matches=sum(counts.values()) // 2,
                clubs=[
                    dict(team_id=team, name=names.get(team), played=n, delta=n - zone.rounds)
                    for team, n in sorted(counts.items())
                ],
            )
        )
    if fingerprint != _digest(database):
        raise ValueError("自查期间数据库指纹变化")
    return dict(
        database_sha256=fingerprint,
        as_of_utc=cutoff.isoformat(),
        training_matches=len(rows),
        seasons=seasons,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--as-of", required=True)
    args = parser.parse_args(argv)
    report = inspect_seasons(args.database, utc(args.as_of))
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


def test_census_uses_only_rows_accepted_by_the_standings_builder():
    zone = LeagueZone(3, 4, 1, 1, False, ("https://example.org/2025",))
    base = dict(
        match_id="one",
        league="中超",
        home_id=1,
        away_id=2,
        home_goals=1,
        away_goals=1,
        kickoff_utc="2025-04-01T12:00Z",
        available_utc="2025-04-01T15:00Z",
    )
    rows = [
        base,
        dict(base, match_id="duplicate"),
        dict(base, match_id="indexed", away_id=3),
        dict(base, match_id="own", away_id=4, round_name="Play-In"),
        dict(base, match_id="missing", away_id=5, available_utc=None),
        dict(base, match_id="extra", away_id=6, round_name="Round 1"),
        dict(base, match_id="overflow", away_id=7),
    ]
    key = ("中超", "2025")
    rounds = {"indexed": "Round of 16", "extra": "3rd Place"}
    assert _Census(rows, {key: zone}, rounds).played[key] == {1: 3, 2: 1, 6: 1, 7: 1}


def test_read_only_census_on_t16_archive(training_db, capsys):
    before = _digest(training_db)
    main(["--database", str(training_db), "--as-of", "2026-10-24T00:00Z"])
    report = json.loads(capsys.readouterr().out)
    assert report["database_sha256"] == before == _digest(training_db)
    season = next(
        s for s in report["seasons"] if s["league"] == "英超" and s["season"] == "2627"
    )
    assert season["actual_teams"] == 4
    assert season["matches"] == report["training_matches"] > 0
    assert len(season["clubs"]) == 4
    assert not season["boundary_passed"]


def test_health_check_reads_standings_without_inferring_unlabelled_next_match(
    training_db, tmp_path, monkeypatch, record_testsuite_property
):
    # Use T16's first eight results as one full round. Games 0 and 2 already cover A-D.
    engine = get_engine(training_db)
    try:
        with Session(engine) as session, session.begin():
            for match in session.scalars(select(Match)):
                match.league = "中超"
            for index in (1, 3, 4, 5, 6, 7):
                match = session.get(Match, f"fd:t16-{index}")
                home, away = Team(name=f"H{index}"), Team(name=f"A{index}")
                session.add_all([home, away])
                session.flush()
                match.home_team_id, match.away_team_id = home.id, away.id
    finally:
        engine.dispose()

    batch = dict(
        batch_id="t193",
        as_of_utc="2026-08-10T00:00Z",
        predictions=[{"match_id": "fd:t16-9"}],
    )
    original = {
        key: zone
        for key, zone in read_league_zones().items()
        if key[0] in {"英超", "西甲", "意甲", "德甲", "法甲"} and key[1] in {"2425", "2526", "2627"}
    }
    with monkeypatch.context() as old:
        old.setattr(seasons, "LEAGUE_SEASON_RULES", seasons._LEGACY_LEAGUE_SEASON_RULES)
        old.setattr(health_check, "read_league_zones", lambda: original)
        before = run_health_check(training_db, tmp_path / "before", batch=batch)
    after = run_health_check(training_db, tmp_path / "after", batch=batch)
    record_testsuite_property("T193_database_sha256", after["database_sha256"])
    assert before["database_sha256"] == after["database_sha256"]
    assert before["training_matches"] == after["training_matches"] == 9
    for report, expected in ((before, 0), (after, 2)):
        training = report["training"]["years"]["2026"]
        target = report["target_counts"]["2026"]
        assert (training["sides"], target["sides"]) == (18, 2)
        assert training.get("standings", 0) == target["standings"] == expected
        assert training.get("next_match", 0) == target["next_match"] == 0
    for section in ("archive", "red_lines", "parameters_sha256", "reconciliation", "duplicates"):
        assert before[section] == after[section]


if __name__ == "__main__":
    main()
