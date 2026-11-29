"""Offline regression coverage for the trial's identity and targeted-stat failures."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest

from zucai.prematch.web import Collector, SearchCache, validated
from zucai.web_research_provider import Step

CAPTURE = datetime(2026, 11, 28, tzinfo=UTC)


@pytest.fixture
def query():
    return {
        "kind": "stats",
        "identity": {
            "match_id": "fdorg:example",
            "league": "英超",
            "home": "北城",
            "away": "南城",
            "kickoff_utc": "2026-11-26T20:00:00+00:00",
        },
        "scope": {"league": "英超", "names": ["英超", "Premier League"]},
        "team_names": {"北城": ["North City"], "南城": ["South City"]},
        "missing_fields": [{"key": "shots_on_target", "side": "home", "provider": "apif"}],
    }


@pytest.fixture
def original():
    return json.loads(Path("data/fixtures/prematch/provider-contract.synthetic.json").read_bytes())


def response(query, original, **changes):
    identity = {
        **query["identity"],
        "league": "Premier League",
        "home": "North City",
        "away": "South City",
        "kickoff_utc": "2026-11-26T21:00:00+01:00",
        **changes,
    }
    row = dict(
        key="shots_on_target",
        period="90",
        home=3,
        away=1,
        provider="API-Football",
        url=original["url"],
        published_utc=original["published_utc"],
        quote="Shots on target: 3–1",
        fixture_quote="North City vs South City",
        league="Premier League",
        league_quote="## Premier League",
        kickoff_quote="Kickoff: 2026-11-26T20:00:00+00:00",
        source_home="North City",
        source_away="South City",
    )
    obj = {"identity": identity, "facts": [row]}
    raw = {"choices": [{"message": {"server_tool_calls": [{"calls": [original["search"]]}]}}]}
    step = Step(json.dumps(obj), [], {}, 1, Decimal("0.002"), raw)
    receipt = {
        "opened": True,
        "dates": [original["published_utc"]],
        "text": [original["page"]["content"] + "\n" + row["quote"]],
    }
    return obj, step, {original["url"]: receipt}


def test_same_fixture_registered_aliases_still_require_original_data_supplier(query, original):
    obj, step, receipts = response(query, original)
    assert validated(query, obj, step, CAPTURE, receipts) == ([], ["stat_provider_not_in_source"])
    receipts[original["url"]]["text"][0] += "\nData provided by API-Football"
    rows, rejected = validated(query, obj, step, CAPTURE, receipts)
    assert not rejected
    assert [(r["home"], r["away"], r["provider"]) for r in rows] == [(3, None, "apif")]
    wrong_metric = {
        **query,
        "missing_fields": [{"key": "corners", "side": "home", "provider": "apif"}],
    }
    assert validated(wrong_metric, obj, step, CAPTURE, receipts) == (
        [],
        ["stat_outside_requested_fields_or_provider"],
    )


@pytest.mark.parametrize(
    ("change", "fields"),
    [
        ({"match_id": "jc:future"}, "match_id"),
        ({"league": "FA Cup"}, "league"),
        ({"home": "South City", "away": "North City"}, "home,away"),
        ({"away": "South City U21"}, "away"),
        ({"kickoff_utc": "2026-11-26T20:00:00"}, "kickoff_utc"),
        ({"kickoff_utc": "2026-11-26T20:01:00Z"}, "kickoff_utc"),
    ],
)
def test_wrong_or_incomplete_identity_stops_before_paid_fetch(
    query, original, tmp_path, change, fields
):
    _, step, _ = response(query, original, **change)
    provider = Mock()
    provider.research.return_value = step
    provider.research_reserve.return_value = Decimal("0.005")
    cache = SearchCache(tmp_path / "cache.sqlite")
    try:
        result = Collector(cache, clock=lambda: CAPTURE, limit="1", provider=provider).get(
            query, cutoff=CAPTURE, live=True, kickoff=datetime(2026, 11, 29, tzinfo=UTC)
        )
    finally:
        cache.close()
    assert result["status"] == "invalid_response"
    assert result["reason"] == "identity_mismatch:" + fields
    assert provider.research.call_args.args[1]["fields"] == {"shots_on_target": "射正"}
    provider.fetch_page.assert_not_called()


def test_ambiguous_team_alias_does_not_identify_match(query, original):
    query["team_names"]["第三队"] = ["North City"]
    obj, step, receipts = response(query, original)
    with pytest.raises(ValueError, match="identity_mismatch:home"):
        validated(query, obj, step, CAPTURE, receipts)
