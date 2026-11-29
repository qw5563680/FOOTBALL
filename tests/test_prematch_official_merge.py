from datetime import UTC, datetime, timedelta

import pytest

from zucai.prematch.audit import _display_use, historical_supplements
from zucai.prematch.inputs import assemble, model_inputs
from zucai.prematch.schema import CONTEXT, METRICS, SIDES, slots, stamp

CUTOFF = datetime(2026, 11, 29, 11, 59, tzinfo=UTC)
TARGET = {
    "match_id": "jc:2043117",
    "league": "西甲",
    "home": "巴伦西亚",
    "away": "奥萨苏纳",
    "kickoff_utc": "2026-11-29T13:00:00+00:00",
}
WANTED = [{"key": "corners", "side": "home", "provider": "apif"}]
API_FACT = {
    "key": "corners",
    "provider": "apif",
    "period": "90",
    "home": 5,
    "away": None,
    "url": "https://v3.football.api-sports.io/fixtures/statistics?fixture=1",
    "captured_utc": stamp(CUTOFF - timedelta(minutes=1)),
    "source_method": "apif_api",
    "source_sha256": "a" * 64,
    "source_fetched_utc": stamp(CUTOFF - timedelta(minutes=1)),
    "raw_location": "test-response.json",
}
WEB_FACT = {
    "key": "corners",
    "provider": "apif",
    "period": "90",
    "home": 7,
    "away": None,
    "url": "https://example.org/stats",
    "captured_utc": stamp(CUTOFF - timedelta(minutes=1)),
    "published_utc": stamp(CUTOFF - timedelta(days=1)),
    "source_method": "deepseek_fetch",
}


class History:
    game = TARGET | {
        "match_id": "jc:past",
        "away": "巴萨",
        "kickoff_utc": stamp(CUTOFF - timedelta(days=2)),
        "goals": [1, 0],
        "half": None,
        "score_status": "known",
    }

    def recent(self, team, cutoff, *, league):
        return [self.game] if team == TARGET["home"] else []

    def source_names(self, league, teams):
        return {}

    def context(self, target, at):
        return {side: slots(CONTEXT) for side in SIDES}

    def stats(self, game, cutoff):
        return {side: slots(METRICS) for side in SIDES}


class Official:
    def collect(self, history, game, wanted, *, at, live, deadline):
        assert wanted == WANTED
        return {"status": "ok", "facts": [API_FACT], "captured_utc": API_FACT["captured_utc"]}


class Website:
    def __init__(self, conflict):
        self.conflict = conflict
        self.paid = []

    def get(self, q, *, cutoff, live, kickoff):
        if live:
            self.paid.append(q)
        facts = [WEB_FACT] if self.conflict and q.get("missing_fields") == WANTED else []
        return {"status": "ok", "facts": facts}


@pytest.mark.parametrize("conflict", [False, True])
def test_official_value_first_and_cached_website_conflict_survives(conflict):
    web = Website(conflict)
    packet = assemble(
        History(),
        web,
        TARGET,
        CUTOFF,
        live=True,
        history_plan={"jc:past": WANTED},
        official=Official(),
    )
    game = packet["games"]["jc:past"]
    assert not web.paid
    assert game["statistics_archived"]["home"]["corners"] is None
    api = game["statistics_apif"]["home"]["corners"][0]
    assert api["value"] == 5
    assert api["source_sha256"] == "a" * 64 and "published_utc" not in api
    evidence = model_inputs(packet, with_evidence=True)[0]
    uses = {("home", "team/for.corners.apif"): 5}
    contributions = {"home": {"team/for.corners.apif": {"value": 5}}}
    if conflict:
        assert game["statistics"]["home"]["corners"] is None
        assert game["statistics_web"]["home"]["corners"][0]["value"] == 7
        assert game["conflicts"][0]["key"] == "corners"
        assert game["conflicts"][0]["apif"][0]["value"] == 5
        assert game["conflicts"][0]["web"][0]["value"] == 7
        assert "team/for.corners.apif" not in evidence
        assert historical_supplements(packet, contributions)["apif"] == {"added": 0, "used": 0}
    else:
        assert game["statistics"]["home"]["corners"] == api
        assert evidence["team/for.corners.apif"] == {"value": 5, "n": 1, "web_n": 0, "apif_n": 1}
        assert historical_supplements(packet, contributions)["apif"] == {"added": 1, "used": 1}
        assert "官方接口值参与" in _display_use(contributions, api, uses)
