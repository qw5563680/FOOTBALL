"""Archived fixture identity repairs through checked collection and current model readers."""

import json
from datetime import timedelta

import pytest
import responses

from test_stats_batch import FIX, NOW
from test_stats_batch import batch as batch
from test_stats_t180_pipeline import _doc, _fixture, _register_batch
from zucai.cloud_feeds import archive_info, export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.models import ApifFixtureIndex, Match, Result, Team
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.sources.api_football import API
from zucai.sources.base import RawStore
from zucai.stats_batch import collect_batch
from zucai.stats_context import refresh_context
from zucai.stats_fixture_repair import fixture_originals, retry_fixture_links
from zucai.stats_link_gaps import LINK_AUDIT
from zucai.stats_release import publish_raw
from zucai.stats_rows import restore_rows
from zucai.stats_schedule import match_units, plan
from zucai.stats_scope import DETAILS
from zucai.stats_storage import link_archive
from zucai.stats_tail import TailBudget

FIXTURE = "88413"
LEAGUE = "欧冠"
KICKOFF = NOW - timedelta(days=5)
DAY = KICKOFF.date().isoformat()
START = KICKOFF - timedelta(hours=1)
SEEN_RESULT = KICKOFF + timedelta(hours=3)
TAG = "stats-raw-202611"


def _provider_member(status="FT"):
    member = _fixture(int(FIXTURE), KICKOFF, season=2026, status=status)
    member["league"]["id"] = 2
    return member


def _schedule_original(store, *, status="NS", league_scope=False):
    member = _provider_member(status)
    response = _doc({field: member[field] for field in ("fixture", "league", "teams")})
    params = {"league": "2", "season": "2026"} if league_scope else {"date": DAY}
    response["parameters"] = params
    return store.save(
        "api-football",
        "fixtures",
        json.dumps(response).encode(),
        "json",
        url=f"{API}/fixtures?" + "&".join(f"{key}={value}" for key, value in params.items()),
        status_code=200,
        captured_at=START,
    )


def _match(source, key, *, league=LEAGUE, kickoff=KICKOFF, home=1, away=2, finished=False):
    return Match(
        match_id=f"{source}:{key}",
        source=source,
        league=league,
        home_team_id=home,
        away_team_id=away,
        status="finished" if finished else "scheduled",
        kickoff_utc=kickoff,
    )


def _result(match_id):
    return Result(
        match_id=match_id,
        home_goals=1,
        away_goals=0,
        available_utc=SEEN_RESULT,
        available_source="captured",
    )


def _bind(session, source):
    for team in (1, 2):
        current = session.get(Team, team)
        current.aliases = [*current.aliases, f"{source}:{LEAGUE}:team:{team}"]


def _selection():
    return plan("2", "2026", ",".join(DETAILS), NOW)


def _scheduled(database):
    return list(
        match_units(database, _selection(), NOW, daily=True, phase="tail", batch_order=True)
    )


@pytest.mark.parametrize("source", ["fdorg", "apif"])
def test_t181_scheduled_paid_row_gets_all_four_endpoints_and_deduplicates_scores(
    batch, tmp_path, source
):
    database, archive, release, factory = batch
    engine = get_engine(database)
    paid_id = f"{source}:{FIXTURE}"
    with session_scope(engine) as session:
        _bind(session, source)
        session.add(_match(source, FIXTURE))
    if source == "fdorg":
        path = _schedule_original(RawStore(tmp_path / "index"), league_scope=True)
        result = link_archive(
            database, path, league_id=2, season=2026, aliases_path=FIX / "t31/aliases.json"
        )
        assert result["linked"] == 1
    with session_scope(engine) as session:
        session.add(_match("jc", FIXTURE, finished=True))
        session.flush()
        session.add(_result(f"jc:{FIXTURE}"))
    assert not _scheduled(database)
    current = archive_info(archive)
    export_feeds(database, archive, NOW.date(), "t181-before", collection=current["collection"])
    repair = retry_fixture_links(database, tmp_path / "no-current-fixtures", observed_utc=NOW)
    assert repair["proofs"] == repair["same_match_groups"] == 1
    queue = _scheduled(database)
    assert {row["endpoint"] for row, _ in queue} == set(DETAILS)
    assert {row["match_id"] for row, _ in queue} == {paid_id}

    with responses.RequestsMock() as http:
        _register_batch(http, _provider_member())
        report = collect_batch(
            database,
            archive,
            _selection(),
            release=release,
            run_id=f"t181-{source}",
            now=NOW,
            daily=True,
            phase="tail",
            tail_budget=TailBudget(NOW, lambda: False),
            fixture_batch_charge=1,
            client_factory=factory,
        )
        assert report["requests"] == len(http.calls) == 1, report
        assert report["status"] == "complete", report
    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)
    restore_rows(restored, archive, release=release)
    cutoff = NOW + timedelta(days=1)

    def check_training(database):
        corpus = load_corpus(database)
        players = PlayerHistory.read(database)
        rows = [
            row for row in corpus.view(cutoff, with_schedule=False) if paid_id in row["member_ids"]
        ]
        assert len(rows) == 1
        row = rows[0]
        assert row["match_id"] == f"jc:{FIXTURE}"
        assert row["home_stats"]["expected_goals"] == 1.2
        assert row["home_events"]["penalties"] == 1
        assert row["home_coach_id"] == 41
        assert len(players._appearances(row["member_ids"], "home", row["kickoff_utc"], cutoff)) == 1

    check_training(restored)
    restored_engine = get_engine(restored)
    with session_scope(restored_engine) as session:
        match = session.get(Match, paid_id)
        assert match.status == "scheduled" and session.get(Result, paid_id) is None
        if source == "fdorg":
            assert session.get(ApifFixtureIndex, FIXTURE).match_id == paid_id
        match.status = "finished"
        session.add(_result(paid_id))
    check_training(restored)
    restored_engine.dispose()
    engine.dispose()


@pytest.mark.parametrize(
    "problem", ["league", "reversed", "time", "same_source", "overlap", "unbound", "no_score"]
)
def test_t181_missing_required_evidence_cannot_extend_technical_queue(batch, tmp_path, problem):
    database, *_ = batch
    engine = get_engine(database)
    with session_scope(engine) as session:
        if problem != "unbound":
            _bind(session, "apif")
        session.add(_match("apif", FIXTURE))
        params = {
            "league": {"league": "欧罗巴"},
            "reversed": {"home": 2, "away": 1},
            "time": {"kickoff": KICKOFF + timedelta(hours=3, seconds=1)},
        }.get(problem, {})
        session.add(_match("jc", FIXTURE, finished=True, **params))
        if problem == "same_source":
            session.add(_match("jc", "duplicate"))
        if problem == "overlap":
            session.add(Team(id=200, name="另一场的对手", aliases=[]))
            session.flush()
            session.add(_match("fd", "other", league="欧罗巴", away=200))
        session.flush()
        if problem != "no_score":
            session.add(_result(f"jc:{FIXTURE}"))
    repair = retry_fixture_links(database, tmp_path / "no-fixtures", observed_utc=NOW)
    assert not repair["proofs"] and not _scheduled(database)
    engine.dispose()


def test_t181_old_rejection_replays_archived_original_and_only_audits_a_change(
    batch, tmp_path, monkeypatch
):
    database, _, release, _ = batch
    config = tmp_path / "config/team_aliases"
    config.mkdir(parents=True)
    (config / "api_football.json").write_bytes((FIX / "t31/aliases.json").read_bytes())
    monkeypatch.setattr("zucai.stats_context.CONFIG_ROOT", config.parent)
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add_all([_match("fdorg", FIXTURE), _match("jc", FIXTURE, finished=True)])
        session.flush()
        session.add(_result(f"jc:{FIXTURE}"))
    store = RawStore(tmp_path / "originals")
    _schedule_original(store)
    archive = publish_raw(
        store.root, tmp_path / "assets", release=release, tag=TAG, run_id="fixture"
    )
    prefix = f"release:{TAG}/{archive['name']}#"
    assert refresh_context(
        database, store.root, lambda p: prefix + p.relative_to(store.root).as_posix()
    ) == (0, 0)
    audit = database.parent / LINK_AUDIT
    before = audit.read_bytes()
    assert "多对一" in before.decode()
    with fixture_originals([archive], release) as reader:
        result = retry_fixture_links(
            database, tmp_path / "empty", read_original=reader, observed_utc=NOW
        )
        assert result["index_updates"] == result["proofs"] == 0
        assert result["unavailable_originals"] == 0
        assert audit.read_bytes() == before
        with session_scope(engine) as session:
            _bind(session, "fdorg")
        result = retry_fixture_links(
            database, tmp_path / "empty", read_original=reader, observed_utc=NOW
        )
        assert result["index_updates"] == result["proofs"] == 1
        assert len(release.downloads) == 1
        after = audit.read_bytes()
        assert b"replayed_fixture_link" in after
        result = retry_fixture_links(
            database, tmp_path / "empty", read_original=reader, observed_utc=NOW
        )
        assert result["index_updates"] == 0 and audit.read_bytes() == after
    assert {row["endpoint"] for row, _ in _scheduled(database)} == set(DETAILS)
    engine.dispose()
