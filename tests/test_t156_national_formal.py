"""The formal target route affects only the designated JC national fixture."""

import json
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pytest

from test_daily_digest import NOW, snapshot
from test_daily_digest import digest_archive as digest_archive
from test_t147_goal_pricing_daily import BATCH, CODE_SHA, CUT, FUTURE, KNOWN, RUN
from test_t147_goal_pricing_daily import daily_database as daily_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_t148_goal_pricing_daily import injected_roster_counts as injected_roster_counts
from test_t156_national_identity import _add_match
from test_t156_national_identity import approvals as approvals
from test_train_output_t16 import training_db as training_db
from zucai import daily_digest
from zucai.cloud_feeds import export_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Result, Team
from zucai.predict.base import utc
from zucai.predict.goal_pricing import daily
from zucai.predict.goal_pricing.formal import build_formal_batches
from zucai.predict.goal_pricing.national_targets import ROUTE, UNMATCHED
from zucai.sources import apif_scoped_reconcile
from zucai.sources.sporttery import (
    CATALOG_FIELDS,
    LEGACY_AUDIT_MONTH,
    JcMatch,
    _audit_content,
    save_schedule,
)

MATCHED = "jc:156101"
UNLINKED = "jc:156102"
TEMP_HOME = "apif:team:990101"
TEMP_AWAY = "apif:team:990102"
NATIONAL_TEAMS = ("样本甲国", "样本乙国")


def _national_matches(database, *, alternate=None):
    engine = get_engine(database)
    with session_scope(engine) as session:
        teams = [Team(name=name) for name in (*NATIONAL_TEAMS, TEMP_HOME, TEMP_AWAY)]
        session.add_all(teams)
        session.flush()
        h, a, ph, pa = [team.id for team in teams]
        for i, league, home, away, counter, kickoff, score in [
            (1, "国际友谊赛", ph, pa, None, utc(CUT) - timedelta(days=10), (4, 3)),
            (2, "国际友谊赛", pa, ph, None, utc(CUT) - timedelta(days=12), (4, 1)),
            (3, "国际友谊赛", ph, pa, None, utc(CUT) - timedelta(days=15), (3, 1)),
            (4, "国际赛", h, a, None, utc(CUT) - timedelta(days=16), (1, 0)),
            (101, "国际友谊赛", ph, pa, None, utc(FUTURE), None),
            (101, "国际赛", h, a, None, utc(FUTURE), None),
            (102, "国际赛", h, a, None, utc(FUTURE) + timedelta(hours=7), None),
        ]:
            mid = f"{'jc' if league == '国际赛' else 'apif'}:156{i:03d}"
            if mid == MATCHED and alternate:
                sale = JcMatch(
                    mid,
                    utc(CUT).date(),
                    "周二001",
                    league,
                    alternate,
                    NATIONAL_TEAMS[1],
                    kickoff,
                    [],
                )
                candidates = []
                assert save_schedule(
                    session, [sale], utc(CUT), aliases={}, alias_candidates=candidates
                ) == (1, 0)
                assert not candidates
                match = session.get(Match, mid)
                assert (match.home_team_id, match.away_team_id) == (h, a)
                continue
            session.add(
                Match(
                    match_id=mid,
                    source=mid.split(":")[0],
                    league=league,
                    home_team_id=home,
                    away_team_id=away,
                    kickoff_utc=kickoff,
                    counterpart_id=counter,
                    status="finished" if score else "scheduled",
                )
            )
            session.flush()
            if score:
                session.add(
                    Result(
                        match_id=mid,
                        home_goals=score[0],
                        away_goals=score[1],
                        ht_home_goals=score[0] // 2,
                        ht_away_goals=score[1] // 2,
                        available_utc=kickoff + timedelta(hours=3),
                        available_source="assumed",
                    )
                )
    engine.dispose()


def _models(database, inputs):
    batch = {
        **BATCH,
        "exclusions": [],
        "predictions": [{"match_id": key} for key in (KNOWN, MATCHED, UNLINKED)],
    }
    formal, artifacts = build_formal_batches(
        database,
        [batch],
        RUN,
        code_sha=CODE_SHA,
        technical=inputs,
        requested_version="t148-v1",
        generated_utc=CUT,
        absences={},
    )
    return formal[batch["batch_id"]], artifacts[batch["batch_id"]]


def _row(rows, match_id):
    return next(row for row in rows if row["match_id"] == match_id)


@pytest.mark.parametrize("alternate", [None, "样本甲共和国"])
def test_formal_route_preserves_club_bytes_and_uses_joined_league(
    daily_database, injected_roster_counts, approvals, monkeypatch, alternate
):
    if alternate:
        approvals[0]["other_jc_names"] = [alternate]
    _national_matches(daily_database, alternate=alternate)
    report = apif_scoped_reconcile.reconcile_scoped(
        daily_database,
        ["10"],
        "t156-model",
        aliases_path=Path(__file__).parents[1] / "data/fixtures/t208/api_football.json",
    )
    assert report["linked"] == 1 and report["rekeyed_matches"] == 4
    formal, attachment = _models(daily_database, injected_roster_counts)
    assert formal["formal_model"] == "goal-pricing"
    assert formal["formal_model_version"] == "t148-v1"
    matched = _row(attachment["absence_variant"]["predictions"], MATCHED)
    unlinked = _row(attachment["absence_variant"]["predictions"], UNLINKED)
    assert matched["league"] == "国际赛"
    assert matched[ROUTE] == {
        "model_league": "国际友谊赛",
        "counterpart_id": "apif:156101",
        "status": "matched",
        "reason": None,
    }
    assert matched["training_matches"] == {"home": 4, "away": 4}
    assert unlinked[ROUTE]["reason"] == UNMATCHED
    assert unlinked["status"] == "predicted"
    assert set(matched["probabilities"]) == {"had", "crs", "ttg", "hafu"}

    monkeypatch.setattr(daily, "route_national_target", lambda fixture, _: (fixture, None))
    legacy, legacy_attachment = _models(daily_database, injected_roster_counts)
    for key in (KNOWN, UNLINKED):
        assert json.dumps(_row(legacy["predictions"], key)) == json.dumps(
            _row(formal["predictions"], key)
        )
    assert json.dumps(_row(legacy_attachment["predictions"], KNOWN)) == json.dumps(
        _row(attachment["predictions"], KNOWN)
    )
    assert (
        _row(legacy["predictions"], MATCHED)["model_probabilities"]
        != _row(formal["predictions"], MATCHED)["model_probabilities"]
    )
    assert legacy["models"] == formal["models"]


def _national_sales_file(directory):
    at = NOW + timedelta(hours=3)
    row = dict.fromkeys(CATALOG_FIELDS, "")
    row.update(
        business_date="2026-11-03",
        league="国际赛",
        jc_num="周二001",
        match_id=MATCHED,
        matchId=MATCHED.split(":")[1],
        home=NATIONAL_TEAMS[0],
        away=NATIONAL_TEAMS[1],
        matchStatus="Selling",
        sellStatus="1",
        has_fixed_odds="1",
        retained="1",
        captured_utc=(NOW - timedelta(minutes=10)).isoformat(),
        kickoff_utc=at.isoformat(),
    )
    path = directory / "state/audit/jc_catalog.csv"
    path.parent.mkdir(parents=True)
    assert LEGACY_AUDIT_MONTH == "2026-11"
    path.write_bytes(_audit_content(path, [row], CATALOG_FIELDS, ("match_id", "captured_utc")))


def _digest_feeds(directory, archive, *, complete):
    db = directory / "data/zucai.db"
    engine = get_engine(db)
    init_db(engine)
    engine.dispose()
    _national_sales_file(db.parent)
    kickoff = (NOW + timedelta(hours=3)).isoformat()
    before = (NOW - timedelta(days=3)).isoformat()
    with closing(sqlite3.connect(db)) as sqlite, sqlite:
        sqlite.executemany(
            "INSERT INTO teams VALUES (?,?,?)",
            [
                (1, NATIONAL_TEAMS[0], '["apif:国际友谊赛:team:990101"]'),
                (2, NATIONAL_TEAMS[1], '["apif:国际友谊赛:team:990102"]' if complete else "[]"),
                (3, TEMP_AWAY, "[]"),
            ],
        )
        _add_match(sqlite, MATCHED, "国际赛", (1, 2), kickoff)
        _add_match(sqlite, "apif:156201", "国际友谊赛", (1, 2 if complete else 3), kickoff)
        _add_match(
            sqlite, "apif:156202", "国际友谊赛", (1, 2 if complete else 3), before, score=(1, 1)
        )
        if complete:
            sqlite.execute(
                "UPDATE matches SET counterpart_id='apif:156201' WHERE match_id=?", (MATCHED,)
            )
    export_feeds(db, archive, date(2026, 11, 3), "t156-digest")


def test_digest_top_and_anomaly_explain_only_current_unlinked_national_sales(
    digest_archive, approvals, tmp_path, monkeypatch
):
    for complete in (False, True):
        _digest_feeds(tmp_path / f"seed-{complete}", digest_archive, complete=complete)
        before = snapshot(digest_archive)
        path = daily_digest.generate(
            digest_archive, tmp_path / f"new-{complete}", now=NOW, run_id="t156-same"
        )
        new = path.read_text()
        with monkeypatch.context() as legacy:
            legacy.setattr(daily_digest, "national_digest_lines", lambda *_: ([], []))
            path = daily_digest.generate(
                digest_archive, tmp_path / f"old-{complete}", now=NOW, run_id="t156-same"
            )
        old = path.read_text()
        if complete:
            assert new == old
        else:
            missing = "国家队比赛有 1 支球队的历史还没接上：样本乙国。"
            unmatched = "- 国家队比赛赛事口径未对上：周二001（jc:156101）。"
            assert new.index(missing) < new.index("## 异常与采集记录") < new.index(unmatched)
            assert new.replace(missing + "\n", "").replace(unmatched + "\n", "") == old
        assert snapshot(digest_archive) == before
