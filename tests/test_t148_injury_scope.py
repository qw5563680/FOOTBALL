"""Catalogue-scoped T112 evidence leaves the legacy injury features intact."""

import json

import pytest
from sqlalchemy import select

from test_injuries_storage import CAPTURE, KICKOFF, document, ingest
from test_injuries_storage import injury_database as injury_database
from zucai.absences import make_apif_document
from zucai.db import get_engine, session_scope
from zucai.features.injuries import InjuryFeatures
from zucai.injuries_storage import ingest_injuries
from zucai.models import ApifFixtureIndex, Match
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore


def _build(database, *, catalogue_scope):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            builder = InjuryFeatures(session)
            return builder.build(
                builder.matches["fd:target"], as_of=KICKOFF, catalogue_scope=catalogue_scope
            )
    finally:
        engine.dispose()


def _retag(database, code, league):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            for row in session.scalars(select(Match)):
                row.league = league
            for row in session.scalars(select(ApifFixtureIndex)):
                row.league = league
                row.provider_league_id = code
                fixture = row.evidence["fixture"]
                row.evidence = {"fixture": {**fixture, "league": {**fixture["league"], "id": code}}}
    finally:
        engine.dispose()


def _save_page(database, code):
    page = document()
    page["parameters"]["league"] = str(code)
    for row in page["response"]:
        row["league"]["id"] = code
    return RawStore(database.parent / "raw").save(
        "api-football",
        "injuries",
        json.dumps(page).encode(),
        "json",
        captured_at=instant(CAPTURE),
        url=f"https://v3.football.api-sports.io/injuries?league={code}&season=2024",
        status_code=200,
    )


@pytest.mark.parametrize("code,league", [(2, "欧冠"), (3, "欧罗巴")])
def test_uefa_leagues_have_strict_evidence_in_frozen_t112_schema(injury_database, code, league):
    _retag(injury_database, code, league)
    page = _save_page(injury_database, code)
    assert (
        ingest_injuries(injury_database, page, league_id=code, season=2024, daily=True)["inserted"]
        == 4
    )

    old = _build(injury_database, catalogue_scope=False)
    assert old["home"]["missing_n"]["missing_reason"] == "no_injury_source_for_league"
    expanded = _build(injury_database, catalogue_scope=True)
    batch = {
        "batch_id": "t148-offline",
        "as_of_utc": KICKOFF,
        "predictions": [{"match_id": "fd:target"}],
    }
    attachment = make_apif_document(
        batch, "t148-offline", {"fd:target": expanded}, generated_utc=KICKOFF
    )
    match = attachment["matches"]["fd:target"]
    assert attachment["schema_version"] == 1
    assert match["home"]["status"] == match["away"]["status"] == "已列出"
    assert (match["home"]["missing_n"], match["away"]["missing_n"]) == (2, 1)
    assert match["home"]["questionable_n"] == 1
    assert match["page"]["collected_utc"] == instant(CAPTURE).isoformat()
    assert match["model_used"] is False


def test_catalogue_scope_preserves_both_legacy_and_explicit_unsupported(injury_database):
    ingest(injury_database)
    legacy = _build(injury_database, catalogue_scope=False)
    expanded = _build(injury_database, catalogue_scope=True)
    assert json.dumps(legacy, sort_keys=True) == json.dumps(expanded, sort_keys=True)

    _retag(injury_database, 848, "欧协联")
    unsupported = _build(injury_database, catalogue_scope=True)
    assert unsupported["home"]["missing_n"]["missing_reason"] == "no_injury_source_for_league"
