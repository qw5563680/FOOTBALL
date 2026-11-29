import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
import responses

from zucai.prematch.schema import league_scope
from zucai.prematch.web import Collector, FactProvider, SearchCache, _receipts, validated
from zucai.web_research_provider import Step

CAPTURE = datetime(2026, 11, 28, 19, tzinfo=UTC)
KICKOFF = datetime(2026, 11, 29, 12, tzinfo=UTC)
LEAGUE = {
    "id": "master-001",
    "league": "英超",
    "names": ["英超", "Premier League"],
    "providers": {"apif": "39"},
    "country": "England",
}
TARGET = {
    "match_id": "jc:one",
    "league": "英超",
    "home": "North City",
    "away": "South City",
    "kickoff_utc": "2026-11-26T20:00:00+00:00",
}
FETCH = "https://api.deepseek.com/v1/tools/fetch"
CHAT = "https://api.deepseek.com/chat/completions"


@pytest.fixture
def evidence():
    path = Path("data/fixtures/prematch/provider-contract.synthetic.json")
    return json.loads(path.read_text(encoding="utf8"))


def detail(evidence):
    return {
        "key": "fixture_detail",
        "url": evidence["url"],
        "published_utc": evidence["published_utc"],
        "quote": "North City vs South City",
        "home": TARGET["home"],
        "away": TARGET["away"],
        "league": "Premier League",
        "league_quote": "## Premier League",
        "kickoff_utc": TARGET["kickoff_utc"],
        "kickoff_quote": f"Kickoff: {TARGET['kickoff_utc']}",
        "goals": [2, 1],
        "goals_quote": "Full time: 2–1",
        "half": [1, 0],
        "half_quote": "Half time: 1–0",
        "venue": "neutral",
        "venue_quote": "Venue: Neutral",
    }


def completion(obj, evidence):
    message = {
        "role": "assistant",
        "content": json.dumps(obj, ensure_ascii=False),
        "server_tool_calls": [{"calls": [evidence["search"], evidence["read"]]}],
        "annotations": [{"type": "url_citation", "url_citation": {"url": evidence["url"]}}],
    }
    raw = {
        "choices": [{"message": message, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 20},
    }
    return Step(message["content"], message["annotations"], raw["usage"], 2, Decimal(0), raw)


def stats_query():
    return {"kind": "stats", "identity": TARGET, "scope": LEAGUE, "version": 2}


def test_shared_league_name_needs_independently_witnessed_country(evidence):
    scope = league_scope("意甲")
    assert "德甲" in league_scope("德甲")["names"]
    target = TARGET | {"league": "意甲"}
    row = detail(evidence) | {"league": "Serie A", "league_quote": "## Serie A"}
    obj = {"identity": target, "facts": [row]}
    page = evidence["page"]["content"].replace("Premier League", "Serie A")
    receipt = {"opened": True, "text": [page], "dates": [evidence["published_utc"]]}
    query = stats_query() | {"identity": target, "scope": scope}
    assert validated(
        query, obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    ) == (
        [],
        ["competition_unverified"],
    )
    row["country_quote"] = "Country: Italy"
    receipt["text"] = [page + "\n" + row["country_quote"]]
    facts, rejected = validated(
        query, obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    )
    assert not rejected and facts[0]["competition_id"] == scope["id"]


def test_documented_chat_page_metadata_is_not_original_text(evidence):
    obj = {"identity": TARGET, "facts": [detail(evidence)]}
    step = completion(obj, evidence)
    receipt = _receipts(step)[evidence["url"]]
    assert receipt["opened"] is True
    assert receipt["text"] == []
    assert receipt["dates"] == [evidence["published_utc"]]
    assert validated(stats_query(), obj, step, CAPTURE) == ([], ["source_text_unavailable"])


@pytest.mark.parametrize(
    ("chat_date", "original_date", "expected_status"),
    [
        ("2026-11-26T22:00:00+00:00", None, "ok"),
        ("2026-11-26", "2026-11-26T22:00:00+00:00", "ok"),
        ("2026-11-26T22:00:00+00:00", "2026-11-26T23:00:00+00:00", "no_verified_facts"),
    ],
)
def test_documented_fetch_supplies_text_and_counts_fee(
    evidence, tmp_path, monkeypatch, chat_date, original_date, expected_status
):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "synthetic-contract-key")
    evidence["search"]["sources"][0]["published_at"] = chat_date
    if original_date:
        evidence["page"]["content"] += f"\nPublished: {original_date}"
    obj = {"identity": TARGET, "facts": [detail(evidence)]}
    step = completion(obj, evidence)
    cache = SearchCache(tmp_path / "search.db")
    try:
        collector = Collector(cache, clock=lambda: CAPTURE, limit="1", provider=FactProvider())
        with responses.RequestsMock() as mocked:
            mocked.post(CHAT, json=step.raw)
            request = mocked.post(FETCH, json=evidence["page"])
            result = collector.get(stats_query(), cutoff=CAPTURE, live=True, kickoff=KICKOFF)
            assert request.call_count == 1
            assert json.loads(mocked.calls[1].request.body) == {"url": evidence["url"]}
        assert result["status"] == expected_status
        assert collector.budget.requests == 2
        assert collector.budget.charged == Decimal("0.000777")
        saved = cache.read(stats_query(), CAPTURE)
        receipt = saved["source_receipts"][evidence["url"]]
        assert receipt["text"] == [evidence["page"]["content"]]
        if expected_status != "ok":
            assert result["rejections"] == ["publication_time_not_in_source_receipt"]
            return
        (row,) = result["facts"]
        assert row["league"] == "英超"
        assert row["competition_id"] == LEAGUE["id"]
        assert (row["goals"], row["half"], row["venue"]) == ([2, 1], [1, 0], "neutral")
        assert row["source_method"] == "deepseek_fetch"
        assert result["source_receipts"][evidence["url"]]["body_sha256"] == row["source_sha256"]
    finally:
        cache.close()


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (
            {"league": "Premier League 2", "league_quote": "## Premier League 2"},
            "competition_unverified",
        ),
        ({"kickoff_quote": "Kickoff: 2026-11-25T20:00:00+00:00"}, "fixture_kickoff_unverified"),
        ({"goals": [1, 2]}, "fixture_goals_unverified"),
        ({"half": [2, 1], "half_quote": "Full time: 2–1"}, "fixture_half_unverified"),
        ({"venue": "away"}, "fixture_venue_unverified"),
    ],
)
def test_fixture_detail_can_only_use_the_exact_source_fields(evidence, change, reason):
    row = detail(evidence) | change
    obj = {"identity": TARGET, "facts": [row]}
    step = completion(obj, evidence)
    receipt = {
        "opened": True,
        "text": [evidence["page"]["content"] + "\n## Premier League 2"],
        "dates": [evidence["published_utc"]],
    }
    assert validated(stats_query(), obj, step, CAPTURE, {evidence["url"]: receipt}) == (
        [],
        [reason],
    )


def test_recent_requires_original_competition_heading(evidence):
    row = detail(evidence) | {"period": "90", "senior": True, "finished": True}
    query = stats_query() | {"kind": "recent", "subject": TARGET["home"]}
    obj = {"identity": TARGET, "facts": [row]}
    receipt = {
        "opened": True,
        "text": [evidence["page"]["content"]],
        "dates": [evidence["published_utc"]],
    }
    facts, rejected = validated(
        query, obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    )
    assert not rejected
    assert facts[0]["league"] == LEAGUE["league"]
    assert facts[0]["competition_id"] == LEAGUE["id"]
    row["league_quote"] = "Premier League"
    assert validated(
        query, obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    ) == ([], ["competition_unverified"])


def stat(evidence):
    return {
        "key": "shots_on_target",
        "period": "90",
        "provider": "example.org",
        "home": 3,
        "away": None,
        "url": evidence["url"],
        "published_utc": evidence["published_utc"],
        "quote": "Home shots on target: 3",
        "fixture_quote": "North City vs South City",
        "source_home": "North City",
        "source_away": "South City",
        "league": "Premier League",
        "league_quote": "## Premier League",
        "kickoff_quote": "日期（北京时间）：2026-11-27",
    }


def test_stats_preserve_unknown_side_and_resolve_only_exact_approved_team_names(evidence):
    row = stat(evidence)
    query = stats_query()
    target = TARGET | {"home": "北城", "away": "南城"}
    query.update(identity=target, team_names={"北城": ["North City"], "南城": ["South City"]})
    obj = {"identity": target, "facts": [row]}
    page = "\n".join(
        (row["league_quote"], row["fixture_quote"], row["kickoff_quote"], row["quote"])
    )
    receipt = {"opened": True, "text": [page], "dates": [evidence["published_utc"]]}
    facts, rejected = validated(
        query, obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    )
    assert not rejected
    assert (facts[0]["home"], facts[0]["away"], facts[0]["period"]) == (3, None, "90")
    ambiguous = query | {"team_names": query["team_names"] | {"另一北城": ["North City"]}}
    assert validated(
        ambiguous, obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    ) == ([], ["fixture_team_alias_unverified"])
    receipt["text"] = [page.replace("2026-11-27", "2026-11-26")]
    row["kickoff_quote"] = "日期（北京时间）：2026-11-26"
    assert validated(
        query, obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    ) == ([], ["fixture_kickoff_unverified"])


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"quote": "Shots on target: 3"}, "stat_side_unverified"),
        ({"quote": "Shots on target: 2–3", "away": 2}, "value_not_in_source_quote"),
        ({"key": "shots"}, "stat_metric_unverified"),
        (
            {
                "key": "first_half_corners",
                "period": "first_half",
                "quote": "Corners: 3–2",
                "away": 2,
            },
            "stat_period_unverified",
        ),
    ],
)
def test_stat_quote_cannot_swap_sides_or_period(evidence, change, reason):
    row = stat(evidence) | change
    obj = {"identity": TARGET, "facts": [row]}
    page = "\n".join(
        (row["league_quote"], row["fixture_quote"], row["kickoff_quote"], row["quote"])
    )
    receipt = {"opened": True, "text": [page], "dates": [evidence["published_utc"]]}
    assert validated(
        stats_query(), obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    ) == ([], [reason])


def test_fixture_detail_does_not_borrow_a_different_match_score(evidence):
    row = detail(evidence)
    obj = {"identity": TARGET, "facts": [row]}
    first = evidence["page"]["content"].split("Full time:", 1)[0]
    other = "North City vs East City\nFull time: 2–1\nHalf time: 1–0\nVenue: Neutral"
    receipt = {"opened": True, "text": [first + other], "dates": [evidence["published_utc"]]}
    assert validated(
        stats_query(), obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    ) == ([], ["fixture_goals_unverified"])


def test_context_correction_must_name_the_earlier_source_in_the_original(evidence):
    query = stats_query() | {"kind": "context"}
    old = "https://example.org/earlier-team-news"
    row = {
        "key": "player",
        "side": "home",
        "state": "out",
        "player": "Alex Example",
        "url": evidence["url"],
        "published_utc": evidence["published_utc"],
        "quote": "Alex Example has been ruled out.",
        "fixture_quote": "North City vs South City",
        "league": "Premier League",
        "league_quote": "## Premier League",
        "kickoff_quote": "Kickoff: 2026-11-26 20:00 UTC",
        "supersedes_url": old,
        "correction_quote": f"Correction to our [earlier team news]({old}).",
    }
    obj = {"identity": TARGET, "facts": [row]}
    page = "\n".join(
        row[k]
        for k in ("league_quote", "fixture_quote", "kickoff_quote", "quote", "correction_quote")
    )
    receipt = {"opened": True, "text": [page], "dates": [evidence["published_utc"]]}
    facts, rejected = validated(
        query, obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    )
    assert not rejected
    assert facts[0]["supersedes_url"] == old
    row["supersedes_url"] = "https://different.example.org/earlier-team-news"
    facts, rejected = validated(
        query, obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    )
    assert not rejected
    assert "supersedes_url" not in facts[0]


def test_expected_lineup_never_counts_as_confirmed(evidence):
    query = stats_query() | {"kind": "context"}
    row = stat(evidence) | {
        "key": "player",
        "side": "home",
        "state": "confirmed_start",
        "player": "Alex Example",
        "quote": "Predicted starting XI: Alex Example",
    }
    page = "\n".join(
        row[key] for key in ("league_quote", "fixture_quote", "kickoff_quote", "quote")
    )
    receipt = {"opened": True, "text": [page], "dates": [evidence["published_utc"]]}
    obj = {"identity": TARGET, "facts": [row]}
    assert validated(
        query, obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    ) == (
        [],
        ["player_status_unverified"],
    )
    row["state"] = "expected_start"
    facts, rejected = validated(
        query, obj, completion(obj, evidence), CAPTURE, {evidence["url"]: receipt}
    )
    assert not rejected and facts[0]["state"] == "expected_start"
