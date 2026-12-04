"""Frozen model switches pause paper decisions and keep published historical receipts."""

import hashlib
import json
from datetime import date

import pytest

from test_parlay_paper import AFTER, BEFORE, results
from test_parlay_paper import document as document
from test_parlay_single_double import FIX
from test_scoreboard_paper import DECISION, NOW, paper_samples
from zucai import digest_parlay
from zucai.parlay import paper as parlay_paper
from zucai.parlay.archive import load_documents, raw_json
from zucai.parlay.single_double import build
from zucai.scoreboard import paper

GOAL = {"formal_model": "goal-pricing", "formal_model_version": "t148-v1"}
FALLBACK = {
    "formal_model": "dixon-coles",
    "formal_model_version": None,
    "formal_fallback_reason": "technical_rows_unavailable",
}


@pytest.mark.parametrize("choice", [GOAL, FALLBACK])
def test_pause_blocks_eligible_legacy_prices_and_background_but_settles_old_tickets(choice):
    forecasts, outcomes = paper_samples()
    old = paper.advance_ledger(forecasts, {}, [], DECISION)
    assert any(row["record_type"] == "ticket" for row in old)
    promoted = [dict(row, **choice, p2_ready=True, batch_id="paused") for row in forecasts]
    shadow = [
        dict(row, batch_id="shadow", forecast_path="forecasts/day/run/dixon_coles.json")
        for row in forecasts
    ]
    assert paper.advance_ledger(promoted + shadow, {}, [], DECISION) == []
    late_old = [
        dict(row, batch_id="old-arrived-late", match_id=f"jc:late-{i}")
        for i, row in enumerate(forecasts)
    ]
    reopened = paper.advance_ledger(
        promoted + late_old + shadow, outcomes, old, NOW, orders_paused=True
    )
    assert reopened == paper.advance_ledger([], outcomes, old, NOW)
    assert all(row["settlement"] for row in reopened if row["record_type"] == "ticket")
    assert any(row["settlement"] is None for row in old if row["record_type"] == "ticket")
    retry = paper.advance_ledger(late_old, outcomes, reopened, NOW, orders_paused=True)
    assert raw_json(retry) == raw_json(reopened)


@pytest.mark.parametrize("choice", [GOAL, FALLBACK])
def test_parlay_build_and_f_receipts_only_use_market_for_new_combinations(choice, document):
    sample = json.loads((FIX / "input.json").read_bytes())
    for row in sample["batch"]["predictions"]:
        row.update(p2_ready=True, p2_label="可用", prospective_verified=True)
    regular = build(**sample)
    sample["batch"].update(formal_model="dixon-coles", formal_model_version=None)
    assert raw_json(build(**sample)) == raw_json(regular)
    sample["batch"].update(choice)
    assert not build(**sample)["groups"]
    if choice == GOAL:
        # Market reference remains frozen even on a match lacking any formal probability.
        for row in sample["batch"]["predictions"]:
            row.update(
                status="excluded", model_probabilities=None, market_reference=row.pop("market")
            )
    paused = build(**sample)
    assert paused["groups"] == paused["boards"] == []
    assert paused["market_reference"] == regular["market_reference"]
    assert paused["market_reference"]["groups"]

    recorded = parlay_paper.advance_ledger([document], {}, [], BEFORE)
    assert any(r["record_type"] == "group" for r in recorded)
    marked = dict(document, **choice, batch_id="paused")
    assert parlay_paper.advance_ledger([marked], {}, [], BEFORE) == []
    late_old = dict(document, batch_id="later-old-receipt")
    settled = parlay_paper.advance_ledger(
        [marked, late_old], results(), recorded, AFTER, orders_paused=True
    )
    assert settled == parlay_paper.advance_ledger([], results(), recorded, AFTER)
    group = next(r for r in settled if r["record_type"] == "group")
    assert group["settlement"]["profit"] == -0.4
    assert (
        parlay_paper.advance_ledger([late_old], {}, settled, AFTER, orders_paused=True) == settled
    )


@pytest.mark.parametrize("choice", [GOAL, FALLBACK])
def test_published_old_candidate_document_inherits_its_actual_parent(tmp_path, choice, document):
    folder = "forecasts/2026-11-06/test"
    parent, attachment = f"{folder}/forecast.json", f"{folder}/parlay_sd.json"
    (tmp_path / folder).mkdir(parents=True)
    (tmp_path / parent).write_bytes(raw_json(choice))
    raw = raw_json(document)
    (tmp_path / attachment).write_bytes(raw)
    entry = {"path": folder, "parlay_path": attachment, "batch_id": document["batch_id"]}
    manifest = {
        "files": {attachment: hashlib.sha256(raw).hexdigest()},
        "runs": {"test": {"forecasts": {"2026-11-06": entry}}},
    }
    receipt = {"published_utc": document["published_utc"]}
    documents = load_documents(
        tmp_path, manifest, BEFORE, publications={name: receipt for name in [parent, attachment]}
    )
    assert documents[0]["groups"]
    assert parlay_paper.advance_ledger(documents, {}, [], BEFORE) == []
    saved = parlay_paper.advance_ledger([document], {}, [], BEFORE)
    settled = parlay_paper.advance_ledger(documents, results(), saved, AFTER)
    assert settled == parlay_paper.advance_ledger([], results(), saved, AFTER)
    assert parlay_paper.publication_view(documents, results(), settled, AFTER)[0] == settled
    assert (tmp_path / attachment).read_bytes() == raw


def test_digest_market_reference_outlives_new_candidates_and_historical_settlement(
    tmp_path, monkeypatch, document
):
    day = "2026-11-06"
    old = dict(document, day=day)
    old["experimental_boards"] = [dict(old["market_reference"], name="球队＋市场（实验）")]
    manifest = {
        "runs": {
            "historical": {
                "forecasts": {day: {key: old[key] for key in ("batch_id", "generated_utc")}}
            }
        }
    }
    monkeypatch.setattr(digest_parlay, "load_documents", lambda *args: [old])
    ledger = []
    monkeypatch.setattr(digest_parlay, "read_ledger", lambda *args: ledger)

    def render(at, choice, previous=None):
        lines, pending, _ = digest_parlay.section(
            tmp_path, manifest, None, at, None, matches={}, previous=previous, formal_run=choice
        )
        return "\n".join(lines), pending

    empty, _ = render(BEFORE, GOAL)
    account, market = empty.split("## 市场参考榜")
    assert account.strip().splitlines() == [
        "## 二串一候选（单选＋双选，纸面）",
        "",
        paper.PAPER_PAUSE_NOTICE,
    ]
    assert "市场参考：1 组参考" in market and "球队1 VS 球队2" in market
    assert "实验模型参考榜" not in empty and "球队＋市场（实验）" not in empty
    fallback, _ = render(BEFORE, FALLBACK)
    assert "实验模型参考榜" in fallback and "市场参考榜" in fallback
    assert "本版合格主候选" not in fallback

    ledger = parlay_paper.advance_ledger([old], {}, [], BEFORE)
    pending_report, pending = render(BEFORE, GOAL)
    assert "F 待结：发报时未开球 1 组" in pending_report
    ledger = parlay_paper.advance_ledger([], results(), ledger, AFTER, orders_paused=True)
    final, _ = render(AFTER, GOAL, {"parlay_pending": pending})
    assert "F 当日结算 1 组" in final and "整组盈亏 -0.40 元" in final
    assert "本版补结 1 组" in final and "盈利 0 组、亏损 1 组" in final
    next_day, _ = render("2026-11-08T01:00:00Z", GOAL)
    assert "F 当日结算" not in next_day and "F 待结" not in next_day
    assert paper.PAPER_PAUSE_NOTICE in next_day


def test_settlement_date_uses_beijing_and_actual_observation_cutoff():
    receipt = {"settlement": {"settled_utc": "2026-12-04T16:01:00Z"}}
    day = date(2026, 12, 5)
    assert paper.settled_on([receipt], date(2026, 12, 4)) == []
    assert paper.settled_on([receipt], day, as_of="2026-12-04T16:00:59Z") == []
    assert paper.settled_on([receipt, {"settlement": None}], day) == [receipt]
