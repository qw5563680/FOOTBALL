"""A pending fixture is rechecked from its receipt only on a changed identity."""

import hashlib
import json
import sqlite3

import pytest
import responses

from test_stats_batch import FIX, NOW
from test_stats_batch import batch as batch
from test_stats_t180_pipeline import _register_batch
from test_t181_fixture_links import (
    FIXTURE,
    KICKOFF,
    LEAGUE,
    TAG,
    _match,
    _provider_member,
    _result,
    _schedule_original,
    _scheduled,
    _selection,
)
from zucai.cloud_feeds import export_feeds
from zucai.db import get_engine, session_scope
from zucai.injuries_storage import injury_content_sha256
from zucai.models import MatchInjury, Team
from zucai.sources.base import RawStore
from zucai.stats_batch import collect_batch
from zucai.stats_context import refresh_context
from zucai.stats_fixture_repair import retry_fixture_links
from zucai.stats_link_gaps import latest_fixture_audit, link_gaps
from zucai.stats_rows import publish_rows
from zucai.stats_tail import TailBudget


def _unattached(session):
    row = json.loads((FIX / "t38/archive.json").read_bytes())["injuries"][1]
    raw = dict(
        row["raw_value"],
        fixture=dict(id=int(FIXTURE), date=KICKOFF.isoformat()),
        league=dict(id=2, season=2026),
        team=dict(id=1),
    )
    row.update(
        provider_fixture_id=FIXTURE,
        league=LEAGUE,
        provider_season=2026,
        fixture_kickoff_utc=KICKOFF.isoformat(),
        captured_utc=NOW.isoformat(),
        last_captured_utc=NOW.isoformat(),
        captured_day=NOW.date().isoformat(),
        raw_value=raw,
        provider_team_id=1,
        content_sha256=injury_content_sha256(raw, dict(team_id=None, match_id=None, side=None)),
    )
    session.add(MatchInjury(**row))


@pytest.fixture
def pending(batch, tmp_path, monkeypatch):
    database, *_ = batch
    config = tmp_path / "config/team_aliases"
    config.mkdir(parents=True)
    aliases = config / "api_football.json"
    aliases.write_text("{}")
    monkeypatch.setattr("zucai.stats_context.CONFIG_ROOT", config.parent)
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add(_match("jc", FIXTURE, finished=True))
        session.flush()
        session.add(_result(f"jc:{FIXTURE}"))
        _unattached(session)
    engine.dispose()
    store = RawStore(database.parent / "raw")
    _schedule_original(store, status="FT")
    assert refresh_context(
        database, store.root, lambda p: p.relative_to(store.root).as_posix()
    ) == (0, 0)
    assert latest_fixture_audit(database, NOW)[FIXTURE]["reason"] == "身份临时"
    return aliases


def test_previous_temporary_rejection_replays_only_on_change_and_queues_all_four_endpoints(
    batch, pending
):
    database, archive, release, factory = batch
    root = database.parent / "raw"
    initial = retry_fixture_links(database, root, observed_utc=NOW)
    assert initial["identity_recheck"]["attempted"] == initial["identity_recheck"]["rejected"] == 1
    before = hashlib.sha256(database.read_bytes()).digest()
    assert "identity_recheck" not in retry_fixture_links(database, root, observed_utc=NOW)
    assert before == hashlib.sha256(database.read_bytes()).digest()
    assert not _scheduled(database)
    publish_rows(database, database.parent / "assets", release=release, tag=TAG, run_id="seed")
    export_feeds(database, archive, NOW.date(), "before")
    pending.write_bytes((FIX / "t31/aliases.json").read_bytes())
    with responses.RequestsMock() as http:
        _register_batch(http, _provider_member())
        report = collect_batch(
            database,
            archive,
            _selection(),
            release=release,
            run_id="identity",
            now=NOW,
            daily=True,
            phase="tail",
            tail_budget=TailBudget(NOW, lambda: False),
            fixture_batch_charge=1,
            client_factory=factory,
        )
        assert not report.get("archive_failed"), report
        assert report["requests"] == len(http.calls) == 1
        assert "ids=" in http.calls[0].request.url
    saved = json.loads((archive / "state/stats_coverage.json").read_bytes())
    receipt = saved["identity_recheck"]
    assert receipt == report["identity_recheck"]
    assert receipt["aliases_sha256"] != initial["identity_recheck"]["aliases_sha256"]
    assert receipt["attempted"] == receipt["registered"] == receipt["new_queue_fixtures"] == 1
    assert receipt["rejected"] == 0
    assert saved["split_identities"] == dict(
        identities=0, matches=0, approved_pending=0, automatic_pending=0, review={}
    )
    assert not saved["link_gaps"]["unlinked_injury_fixtures"]
    assert not link_gaps(database, NOW)["unlinked_fixtures"]
    audit = latest_fixture_audit(database, NOW)[FIXTURE]
    assert audit["outcome"] == "linked" and "已登记" in audit["detail"]
    assert len(_scheduled(database)) == 4
    with sqlite3.connect(database) as db:
        assert db.execute("select team_id,match_id from match_injuries").fetchall() == [
            (1, f"jc:{FIXTURE}")
        ]
    assert "identity_recheck" not in retry_fixture_links(database, root, observed_utc=NOW)


def test_binding_change_rechecks_and_retains_new_reason(batch, pending):
    database, *_ = batch
    root = database.parent / "raw"
    aliases = json.loads((FIX / "t31/aliases.json").read_bytes())
    aliases["英超"]["1"]["canonical"] = "新主队"
    pending.write_text(json.dumps(aliases))
    assert (
        retry_fixture_links(database, root, observed_utc=NOW)["identity_recheck"]["rejected"] == 1
    )
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add(Team(id=4, name="新主队", aliases=["apif:英超:team:1"]))
    engine.dispose()
    report = retry_fixture_links(database, root, observed_utc=NOW)
    assert report["identity_recheck"]["rejected"] == 1
    assert latest_fixture_audit(database, NOW)[FIXTURE]["reason"] == "同窗冲突"
    assert link_gaps(database, NOW)["unlinked_injury_fixtures"] == 1


def test_already_registered_temporary_rejection_is_not_replayed(batch, pending):
    database, *_ = batch
    root = database.parent / "raw"
    pending.write_bytes((FIX / "t31/aliases.json").read_bytes())
    refresh_context(database, root, lambda p: p.relative_to(root).as_posix())
    assert latest_fixture_audit(database, NOW)[FIXTURE]["reason"] == "身份临时"
    assert not link_gaps(database, NOW)["unlinked_fixtures"]
    assert "identity_recheck" not in retry_fixture_links(database, root, observed_utc=NOW)


def test_fixture_recheck_cannot_borrow_identity_with_local_provisional_games(batch, pending):
    database, *_ = batch
    root = database.parent / "raw"
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add(Team(id=4, name="apif:team:1", aliases=[]))
        session.flush()
        session.add(_match("apif", "87531", kickoff=NOW, home=4))
    engine.dispose()
    pending.write_bytes((FIX / "t31/aliases.json").read_bytes())
    result = retry_fixture_links(database, root, observed_utc=NOW)
    assert result["identity_recheck"]["rejected"] == 1
    row = latest_fixture_audit(database, NOW)[FIXTURE]
    assert row["reason"] == "身份临时" and "缺本赛事生效条目" in row["detail"]
    assert link_gaps(database, NOW)["unlinked_injury_fixtures"] == 1
