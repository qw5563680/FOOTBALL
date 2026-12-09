"""Exercise injury ingestion against the competition list used by the daily plan."""

import hashlib
import json

import pytest

from test_injuries_storage import CAPTURE, document, receipts, rows
from test_injuries_storage import injury_database as injury_database
from test_t148_injury_scope import _retag, _save_page
from zucai.injuries_storage import ingest_injuries, read_capture_receipt
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore
from zucai.stats_direct import technical_competitions
from zucai.stats_schedule import injury_units

PLANS = list(
    injury_units(
        {"endpoints": ["injuries"], "leagues": sorted(technical_competitions()), "seasons": [2024]}
    )
)


def test_russian_injury_page_links_its_four_rows_and_keeps_capture_receipt(injury_database):
    # T38's synthetic observations are retagged to the Russian league in the page and DB.
    _retag(injury_database, 235, "俄超")
    page = _save_page(injury_database, 235)
    report = ingest_injuries(injury_database, page, league_id=235, season=2024, daily=True)

    assert (report["inserted"], report["unlinked"], report["rejected"]) == (4, 0, 0)
    stored = rows(injury_database)
    assert {(row["player_id"], row["side"]) for row in stored} == {
        (10, "home"),
        (11, "home"),
        (12, "home"),
        (20, "away"),
    }
    assert {(row["league"], row["match_id"]) for row in stored} == {("俄超", "fd:target")}
    [audit] = receipts(injury_database)
    detail = json.loads(audit["detail"])
    assert audit["league"] == "俄超" and audit["outcome"] == "ingested"
    assert audit["raw_sha256"] == hashlib.sha256(page.read_bytes()).hexdigest()
    assert detail["parsed_rows"] == detail["inserted"] == 4 and detail["unresolved"] == 0
    capture = read_capture_receipt(injury_database.parent, detail)
    assert {entry["row_id"] for entry in capture["fixtures"]["100"]["entries"]} == {
        row["id"] for row in stored
    }


@pytest.mark.parametrize("unit", PLANS, ids=lambda unit: str(unit["league_id"]))
def test_every_planned_competition_passes_the_ingest_scope(injury_database, unit):
    code, season = unit["league_id"], unit["season"]
    body = dict(document(), parameters={"league": str(code), "season": str(season)}, results=0)
    body["response"] = []
    page = RawStore(injury_database.parent / "raw").save(
        "api-football",
        "injuries",
        json.dumps(body).encode(),
        "json",
        captured_at=instant(CAPTURE),
        status_code=200,
        url=f"https://v3.football.api-sports.io/injuries?league={code}&season={season}",
    )

    report = ingest_injuries(injury_database, page, league_id=code, season=season, daily=True)

    assert report["empty"] and not report["duplicate"] and not report["rejected"]
    [audit] = receipts(injury_database)
    assert audit["league"] == unit["league"] and audit["outcome"] == "ingested"


def test_unplanned_competition_is_refused_before_writing(injury_database):
    code = 999999
    assert code not in technical_competitions()
    page = _save_page(injury_database, code)
    before = injury_database.read_bytes()

    with pytest.raises(ValueError, match="伤停联赛不在既有 API-Football 配置中"):
        ingest_injuries(injury_database, page, league_id=code, season=2024, daily=True)

    assert injury_database.read_bytes() == before and not receipts(injury_database)
