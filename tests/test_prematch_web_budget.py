"""Offline settlement checks for variable server-side search costs."""

import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

from test_prematch_provider_receipts import (
    CAPTURE,
    KICKOFF,
    TARGET,
    completion,
    detail,
    stats_query,
)
from zucai.prematch.web import Collector, FactProvider, SearchCache
from zucai.web_research import CostBudget
from zucai.web_research_provider import Step, _cost


def search_step(estimate):
    return Step("retained answer", [], {}, 1, estimate, {})


def unexpected_call():
    raise AssertionError("Budget refused the call before any provider request")


def test_search_from_run_46254651548_fits_single_match_budget():
    # Metered token counts and previous spend from the saved Valencia trial.
    budget = CostBudget("1")
    budget.charged = Decimal("0.0223578")
    step = search_step(_cost(22765, 4139))
    result, stop, _ = budget.request(Decimal("0.0111"), lambda: step, web_research=True)
    assert result is step and stop is None
    assert budget.charged == Decimal("0.0341541")


def test_real_search_cost_sets_floor_for_next_search_but_not_fixed_price_fetch():
    budget = CostBudget("0.022")
    actual = search_step(Decimal("0.0117963"))
    assert budget.request(Decimal("0.010"), lambda: actual, web_research=True)[1] is None
    assert budget.request(Decimal("0.010"), unexpected_call, web_research=True)[1] == "cost_limit"
    fetch = search_step(Decimal("0.00075"))
    assert budget.request(Decimal("0.00075"), lambda: fetch)[1] is None
    assert budget.requests == 2


def test_collector_checks_original_page_after_underestimated_chat(tmp_path):
    evidence = json.loads(
        Path("data/fixtures/prematch/provider-contract.synthetic.json").read_text()
    )
    obj = {"identity": TARGET, "facts": [detail(evidence)]}
    step = completion(obj, evidence)
    provider = Mock(spec=FactProvider)
    provider.research_reserve.return_value = Decimal("0.0111")
    provider.research.return_value = Step(
        step.text, step.citations, step.usage, step.tool_calls, _cost(22765, 4139), step.raw
    )
    provider.fetch_page.return_value = Step(
        evidence["page"]["content"], [], {}, 0, Decimal("0.00075"), {}
    )
    cache = SearchCache(tmp_path / "trial.db")
    try:
        collector = Collector(cache, clock=lambda: CAPTURE, limit="1", provider=provider)
        result = collector.get(stats_query(), cutoff=CAPTURE, live=True, kickoff=KICKOFF)
        assert result["status"] == "ok"
        assert result["facts"][0]["goals"] == [2, 1]
        assert collector.budget.charged == Decimal("0.0125463")
        provider.research.assert_called_once()
        provider.fetch_page.assert_called_once_with(evidence["url"])
    finally:
        cache.close()


def test_unknown_reservations_count_when_settling_search_at_batch_cap():
    budget = CostBudget("0.02")
    unknown = search_step(None)
    _, stop, _ = budget.request(Decimal("0.009"), lambda: unknown)
    assert stop == "unknown_cost"
    result = search_step(Decimal("0.0111"))
    _, stop, _ = budget.request(Decimal("0.011"), lambda: result, web_research=True)
    assert stop == "cost_limit"
    assert budget.charged == Decimal("0.0111")
    assert budget.reserved == Decimal("0.009")
    assert budget.request(Decimal("0.001"), unexpected_call, web_research=True)[1] == "cost_limit"
    assert budget.requests == 2
