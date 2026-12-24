"""A sale-first fixture must be usable in the same offline tail run."""

import logging
from datetime import timedelta

import pytest
import responses
from sqlalchemy import select

from test_stats_batch import NOW
from test_stats_batch import batch as batch
from test_stats_t180_pipeline import _register_batch, _rows
from test_t181_fixture_links import (
    FIXTURE,
    KICKOFF,
    SEEN_RESULT,
    START,
    _bind,
    _match,
    _provider_member,
    _result,
    _scheduled,
    _selection,
)
from zucai.cloud_feeds import archive_info, export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result, ResultSourceLink, Team
from zucai.stats_batch import collect_batch
from zucai.stats_cursor import CURSOR_FILE, load_cursor
from zucai.stats_fixture_repair import retry_fixture_links
from zucai.stats_rows import restore_rows
from zucai.stats_scope import DETAILS
from zucai.stats_tail import TailBudget

PROVIDER = f"apif:{FIXTURE}"
SALE = "jc:730"


def _sale(session, *, finished=False):
    _bind(session, "apif")
    sale = _match("jc", "730", finished=finished)
    sale.counterpart_id = PROVIDER
    sale.jc_num = "周一001"
    session.add(sale)
    if finished:
        sale.result_checked_utc = SEEN_RESULT
        sale.result_provider = "jc"
        session.flush()
        session.add(_result(SALE))
    return sale


def _tail(batch, member):
    database, archive, release, factory = batch
    engine = get_engine(database)
    with session_scope(engine) as session:
        _sale(session, finished=True)
    engine.dispose()
    assert not _scheduled(database)
    export_feeds(
        database, archive, NOW.date(), "before", collection=archive_info(archive)["collection"]
    )
    with responses.RequestsMock() as http:
        _register_batch(http, member)
        report = collect_batch(
            database,
            archive,
            _selection(),
            release=release,
            run_id="t220",
            now=NOW,
            daily=True,
            phase="tail",
            tail_budget=TailBudget(NOW, lambda: False),
            fixture_batch_charge=1,
            client_factory=factory,
        )
        assert report["requests"] == len(http.calls) == 1, report
    assert report["technical_same_match"]["proofs"] == 1
    return report


def _check_pair(database):
    engine = get_engine(database)
    with session_scope(engine) as session:
        sale = session.get(Match, SALE)
        added = session.get(Match, PROVIDER)
        assert sale.counterpart_id == PROVIDER and sale.status == "finished"
        assert added.source == "apif" and added.status == "scheduled"
        for field in ("league", "home_team_id", "away_team_id", "kickoff_utc"):
            assert getattr(added, field) == getattr(sale, field)
        for field in ("jc_num", "result_checked_utc", "result_provider", "counterpart_id"):
            assert getattr(added, field) is None
        assert session.get(Result, PROVIDER) is None
        score = session.get(Result, SALE)
        assert (score.home_goals, score.away_goals) == (1, 0)
        assert session.execute(
            select(ResultSourceLink.provider_match_id, ResultSourceLink.counterpart_id)
        ).all() == [(PROVIDER, SALE)]
    engine.dispose()


def test_same_tail_adds_links_and_archives_all_four_once(batch, tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="zucai.sale_first_fixtures")
    database, archive, release, _ = batch
    report = _tail(batch, _provider_member())
    assert report["status"] == "complete"
    assert {(row["match_id"], row["endpoint"]) for row, _ in _scheduled(database)} == {
        (PROVIDER, endpoint) for endpoint in DETAILS
    }
    _check_pair(database)
    stored = _rows(database)
    assert {(r["match_id"], r["endpoint"]) for table in stored.values() for r in table} == {
        (PROVIDER, endpoint) for endpoint in DETAILS
    }
    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)
    restore_rows(restored, archive, release=release)
    assert _rows(restored) == stored
    _check_pair(restored)
    assert retry_fixture_links(restored, tmp_path / "empty", observed_utc=NOW)["proofs"] == 0
    _check_pair(restored)
    assert [m for m in caplog.messages if "竞彩先到" in m] == [
        "竞彩先到的比赛补接口行 1 场",
        "竞彩先到的比赛补接口行 0 场",
    ]


def test_mismatched_kickoff_keeps_response_for_review(batch):
    database, archive, *_ = batch
    member = _provider_member()
    member["fixture"]["date"] = (KICKOFF + timedelta(hours=1)).isoformat()
    assert _tail(batch, member)["status"] == "partial"
    assert not any(_rows(database).values())
    entries = list(load_cursor(archive / CURSOR_FILE)["records"].values())
    assert {entry["unit"]["endpoint"] for entry in entries} == set(DETAILS)
    for entry in entries:
        assert entry["outcome"] == "error" and entry["response_errors"] == 1
        assert "开球" in entry["reason"] and entry["raw_location"]
    _check_pair(database)


def test_upcoming_sale_waits_for_score_before_linking(batch, tmp_path):
    database, *_ = batch
    engine = get_engine(database)
    with session_scope(engine) as session:
        _sale(session)
    assert retry_fixture_links(database, tmp_path / "empty", observed_utc=START)["proofs"] == 0
    with session_scope(engine) as session:
        assert session.get(Match, PROVIDER).status == "scheduled"
        assert session.scalar(select(ResultSourceLink)) is None
        session.get(Match, SALE).status = "finished"
        session.add(_result(SALE))
    engine.dispose()
    assert retry_fixture_links(database, tmp_path / "empty", observed_utc=NOW)["proofs"] == 1
    _check_pair(database)


@pytest.mark.parametrize(
    "case",
    [
        "cancelled",
        "duplicate",
        "cancelled-owner",
        "unbound",
        "ambiguous",
        "shared-team",
        "provisional",
        "indexed",
        "existing",
        "other-source",
        "fdorg:35",
        "apif:",
        "apif:0",
        "apif:012",
        "apif:1a",
        "apif:１２",
        "apif:1\n",
    ],
)
def test_unsafe_or_already_known_fixture_is_not_added(batch, tmp_path, case, caplog):
    caplog.set_level(logging.INFO, logger="zucai.sale_first_fixtures")
    database, *_ = batch
    engine = get_engine(database)
    with session_scope(engine) as session:
        sale = _sale(session)
        if case == "cancelled":
            sale.status = "cancelled"
        elif case in ("duplicate", "cancelled-owner"):
            other = _match("jc", "731")
            other.counterpart_id = PROVIDER
            if case == "cancelled-owner":
                other.status = "cancelled"
            session.add(other)
        elif case == "unbound":
            session.get(Team, 2).aliases = []
        elif case == "ambiguous":
            home = session.get(Team, 1)
            home.aliases = [*home.aliases, "apif:欧冠:team:3"]
        elif case == "shared-team":
            session.add(Team(id=3, name="另一队", aliases=["apif:欧冠:team:2"]))
        elif case == "provisional":
            session.get(Team, 1).name = "apif:1"
        elif case == "indexed":
            sale.counterpart_id = "apif:103"
        elif case == "existing":
            session.add(_match("apif", FIXTURE, kickoff=START))
        elif case == "other-source":
            sale.source, sale.match_id = "fd", "fd:730"
        else:
            sale.counterpart_id = case
    assert retry_fixture_links(database, tmp_path / "empty", observed_utc=NOW)["proofs"] == 0
    with session_scope(engine) as session:
        providers = session.scalars(select(Match).where(Match.source == "apif")).all()
        if case == "existing":
            assert (
                len(providers) == 1
                and providers[0].kickoff_utc != session.get(Match, SALE).kickoff_utc
            )
        else:
            assert not providers
    engine.dispose()
    assert "竞彩先到的比赛补接口行 0 场" in caplog.messages


def test_failed_reconciliation_rolls_back_new_fixture(batch, tmp_path, monkeypatch):
    database, *_ = batch
    engine = get_engine(database)
    with session_scope(engine) as session:
        _sale(session, finished=True)

    def fail(session, observed_utc):
        assert session.get(Match, PROVIDER) is not None
        raise RuntimeError("proof failed")

    monkeypatch.setattr("zucai.stats_fixture_repair.reconcile_technical_match_links", fail)
    with pytest.raises(RuntimeError, match="proof failed"):
        retry_fixture_links(database, tmp_path / "empty", observed_utc=NOW)
    with session_scope(engine) as session:
        assert session.get(Match, PROVIDER) is None
        assert session.get(Result, SALE).home_goals == 1
    engine.dispose()
