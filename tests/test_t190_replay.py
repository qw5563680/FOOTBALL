"""Run 454, reduced to source identities, schedules and catalogue observations only."""

import json
import logging
from collections import Counter
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from test_digest_review_regressions import install
from zucai import web_facts, web_research_targets
from zucai.cloud_feeds import TABLES, archive_info, digest, export_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.digest_context import jc_coverage, not_yet_on_sale
from zucai.models import Match, Odds, Team
from zucai.sources.c500 import SfcFixture, SfcSnapshot
from zucai.sources.sfc import _snapshot_rows
from zucai.sources.sporttery import (
    BEIJING,
    CATALOG_FIELDS,
    _paused_fixtures,
    paused_listing,
    save_schedule,
)

SAMPLE = Path(__file__).parents[1] / "data/fixtures/t190/454.json"
FALLBACK = {
    1: "fdorg:560688",
    2: "fdorg:560682",
    4: "fdorg:560683",
    5: "fdorg:565889",
    6: "fdorg:565891",
    10: "fdorg:558489",
    14: "fdorg:559594",
}


def _snapshot(session, data):
    fixtures = [
        SfcFixture(seq, fid, league, home, away, datetime.fromisoformat(at), False, hid, aid)
        for seq, fid, home, away, league, at, hid, aid, _ in data["fixtures"]
    ]
    bridges = {b["fixture_id"]: b for b in data["bridges"]}
    issue = SfcSnapshot("26184", None, fixtures, "sale_end_year")
    return _snapshot_rows(session, issue, bridges, mapped_only=True)


def _jc_ids(session):
    return set(session.scalars(select(Match.match_id).where(Match.source == "jc")))


def test_454_real_catalogue_before_and_after(tmp_path, capsys):
    data = json.loads(SAMPLE.read_bytes())
    cutoff = datetime.fromisoformat(data["as_of"])
    catalog = [dict(zip(CATALOG_FIELDS[:13], row, strict=True)) for row in data["catalog"]]
    paused = [row for row in catalog if paused_listing(row)]
    stamp = paused[0]["captured_utc"]
    assert len(paused) == 25 and all(row["captured_utc"] == stamp for row in paused)
    database = tmp_path / "454.db"
    engine = get_engine(database)
    init_db(engine)
    with session_scope(engine) as session:
        for key, name, aliases in data["teams"]:
            session.add(Team(id=key, name=name, aliases=aliases))
        session.flush()
        for values in data["matches"]:
            session.add(Match(**dict(zip(TABLES["matches"][:8], values, strict=True))))
    before_hash = digest(database)
    with session_scope(engine) as session:
        existing = _jc_ids(session)
        assert len(existing) == 12
        assert sum(bool(row[-1]) for row in data["fixtures"]) == 7
        fallback = _snapshot(session, data)
        assert len(fallback) == 14 and all(r["mapping"] == "matched" for r in fallback)
        for seq, expected in FALLBACK.items():
            row = fallback[seq - 1]
            assert row["match_id"] == expected
            assert row["mapping_evidence"]["bridge_fallback_reason"] == "target_match_missing"

        skipped = Counter()
        games = _paused_fixtures(paused, skipped)
        counts = save_schedule(session, games, datetime.fromisoformat(stamp), paused_skips=skipped)
        assert counts == (25, 0) and not skipped
        assert session.scalar(select(Odds)) is None
        teams = session.scalars(select(Team).order_by(Team.id))
        assert [[t.id, t.name, t.aliases] for t in teams] == data["teams"]
        added = _jc_ids(session) - existing
        assert len(added) == 13 and added == not_yet_on_sale(catalog, cutoff)
        days = Counter(g.kickoff_utc.astimezone(BEIJING).day for g in games if g.match_id in added)
        assert days == {13: 3, 14: 5, 15: 5}
        assert len(jc_coverage(cutoff, catalog)[cutoff.date().replace(day=15)]) == 5
        resolved = _snapshot(session, data)
        assert all(r["mapping"] == "matched" for r in resolved)
        for seq in FALLBACK:
            row = resolved[seq - 1]
            assert row["match_id"] == fallback[seq - 1]["mapping_evidence"]["bridge"]["jc_id"]
    engine.dispose()

    archive = tmp_path / "archive"
    sync = {"schedule_status": "complete", "schedule_updated_utc": stamp}
    export_feeds(database, archive, cutoff.date(), "offline-454", collection={"jc": sync})
    install(archive, catalog)
    assert not web_research_targets._selling(archive, archive_info(archive), cutoff)[0]
    assert web_research_targets.select(archive, cutoff) == []
    chosen = web_facts.select_candidates(archive, cutoff, [], max_matches=20)
    assert 1 <= len(chosen) <= 20
    assert {item.match_id for item in chosen} <= existing | added
    # Report reproducible fingerprints of this reduced database, separate from production.
    with capsys.disabled():
        log = logging.Logger("t190.replay")
        log.addHandler(logging.StreamHandler())
        log.info(
            "T190 454 DB %s -> %s, facts 0 -> %d", before_hash, digest(database), len(chosen)
        )
