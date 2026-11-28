import hashlib
import json
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from test_prediction_batch import CUTOFF, setup_batch  # noqa: F401
from zucai.cli import build_parser
from zucai.db import session_scope
from zucai.models import Match, MatchStat, Result
from zucai.predict.base import utc
from zucai.predict.dixon_coles import DixonColes
from zucai.prematch.command import run
from zucai.prematch.history import History
from zucai.prematch.inputs import query
from zucai.prematch.schema import METRICS, SIDES, fixture, sha, stamp
from zucai.prematch.training import observations, remember
from zucai.prematch.web import SearchCache, validated
from zucai.report.batch import _models
from zucai.web_research_provider import Step

URL = "https://example.org/team-news"


def source_read(row):
    template = (
        Path(__file__).resolve().parents[1] / "data/fixtures/prematch/source-read.synthetic.json"
    )
    raw = json.loads(template.read_text(encoding="utf-8"))
    source = raw["choices"][0]["message"]["server_tool_calls"][0]["calls"][0]["sources"][0]
    source.update(text=row["quote"], published_at=row["published_utc"])
    return raw


class FixtureSearch:
    def __init__(self, missing=2):
        self.missing = missing
        self.calls = []

    def research_reserve(self, prompt, material):
        return Decimal("0.01")

    def research(self, prompt, material):
        self.calls.append(material["kind"])
        assert not ({"probabilities", "odds", "forecast", "score_matrix"} & material.keys())
        facts = []
        if material["kind"] == "context":
            facts = [
                dict(
                    key="suspended_n",
                    side="home",
                    value=self.missing,
                    complete=True,
                    url=URL,
                    published_utc=stamp(CUTOFF - timedelta(hours=1)),
                    quote=f"Home suspensions: {self.missing}",
                )
            ]
        elif material["kind"] == "stats":
            facts = [
                dict(
                    key="first_half_corners",
                    period="first_half",
                    home=0,
                    away=1,
                    provider="example",
                    url=URL,
                    published_utc=stamp(CUTOFF - timedelta(hours=2)),
                    quote="First-half corners: 0–1",
                )
            ]
        body = json.dumps({"identity": material["identity"], "facts": facts}, ensure_ascii=False)
        return Step(
            body, [{"url": URL}], {}, 1, Decimal("0.002"), source_read(facts[0]) if facts else {}
        )


def prepare(setup_batch, tmp_path):  # noqa: F811
    engine, model_file, _, database = setup_batch
    definition = _models([model_file], utc(CUTOFF))[("jc", "L")][1]["model_definition_id"]
    cache_file = tmp_path / "facts.db"
    cache = SearchCache(cache_file)
    observations(cache)
    with session_scope(engine) as session:
        target = session.get(Match, "jc:1")
        for n in range(14):
            kickoff = CUTOFF - timedelta(days=20 - n)
            m = Match(
                match_id=f"jc:past{n}",
                source="jc",
                league="L",
                home_team_id=target.home_team_id,
                away_team_id=target.away_team_id,
                kickoff_utc=kickoff,
                status="finished",
            )
            session.add(m)
            session.flush()
            session.add(
                Result(
                    match_id=m.match_id,
                    home_goals=2 if n % 2 == 0 else 0,
                    away_goals=1,
                    available_source="captured",
                    available_utc=kickoff + timedelta(hours=2),
                )
            )
            ident = dict(
                match_id=m.match_id, league="L", home="A", away="B", kickoff_utc=stamp(kickoff)
            )
            count = 2 * (n % 2)
            pair = [
                {"team/context.suspended_n": count, "opponent/context.suspended_n": 0},
                {"team/context.suspended_n": 0, "opponent/context.suspended_n": count},
            ]
            remember(
                cache,
                dict(
                    target=ident,
                    at=stamp(kickoff - timedelta(hours=1)),
                    pair=pair,
                    grid=(np.ones((3, 3)) / 9).tolist(),
                    definition=definition,
                    source="offline-fixture",
                    source_sha256="a" * 64,
                    input_sha256=sha(pair),
                ),
            )
    cache.close()
    return build_parser().parse_args(
        [
            "predict",
            "--data-first",
            "--db",
            str(database),
            "--model-file",
            str(model_file),
            "--match-id",
            "jc:1",
            "--out",
            str(tmp_path / "output"),
            "--fact-store",
            str(cache_file),
            "--max-web-cost",
            "1",
        ]
    )


def test_live_collects_before_model_and_repeat_is_free(setup_batch, tmp_path, monkeypatch):  # noqa: F811
    args = prepare(setup_batch, tmp_path)
    web = FixtureSearch()
    predict = DixonColes.predict_score_matrix

    def check_order(model, row):
        assert len(web.calls) == 13  # context, two team lists, ten shared historical matches
        assert list(tmp_path.glob(".prematch-*/batch/input-*.json"))
        return predict(model, row)

    monkeypatch.setattr(DixonColes, "predict_score_matrix", check_order)
    batch = run(args, clock=lambda: CUTOFF, provider=web)
    p = batch["predictions"][0]
    assert p["status"] == "predicted" and p["training_n"] == 14
    assert sum(p["probabilities"].values()) == pytest.approx(1)
    assert len(p["score"]) == 2 and not batch["bet_allowed"]
    packet = json.loads((tmp_path / "output" / p["input_file"]).read_text())
    assert (
        sha(packet)
        == p["input_sha256"]
        == hashlib.sha256((tmp_path / "output" / p["input_file"]).read_bytes()).hexdigest()
    )
    assert "主比分" in (tmp_path / "output/report.md").read_text()
    assert len(packet["games"]) == 10
    assert all(len(packet["recent"][side]) == 10 for side in SIDES)
    assert len(METRICS) == 39
    stats = next(iter(packet["games"].values()))["statistics"]["home"]
    assert stats["first_half_corners"]["value"] == 0 and stats["corners"] is None
    assert "team/context.suspended_n" in p["used_features"]
    assert "team/context.suspended_n" in p["web_input_features"]
    assert p["feature_contributions"]["home"]["team/context.suspended_n"]["value"] == 2
    args.out = tmp_path / "again"
    again = run(args, clock=lambda: CUTOFF, provider=web)
    assert (
        again["provider_requests"] == 0
        and again["predictions"][0]["probabilities"] == p["probabilities"]
    )
    with pytest.raises(ValueError, match="已存在"):
        run(args, clock=lambda: CUTOFF, provider=web)


def test_counterfactual_and_historical_cutoff(setup_batch, tmp_path):  # noqa: F811
    args = prepare(setup_batch, tmp_path)
    one = run(args, clock=lambda: CUTOFF, provider=FixtureSearch(0))
    args.out = tmp_path / "second"
    later = CUTOFF + timedelta(minutes=16)
    two = run(args, clock=lambda: later, provider=FixtureSearch(2))
    assert one["predictions"][0]["probabilities"]["h"] > two["predictions"][0]["probabilities"]["h"]
    args.replay, args.as_of, args.out = True, stamp(CUTOFF), tmp_path / "replay"
    replay = run(args, clock=lambda: later, provider=object())
    assert replay["provider_requests"] == 0
    assert replay["predictions"][0]["probabilities"] == one["predictions"][0]["probabilities"]


def test_read_followup_consumes_budget_and_source_receipt(setup_batch, tmp_path):  # noqa: F811
    class SearchThenRead(FixtureSearch):
        def research(self, prompt, material):
            step = super().research(prompt, material)
            self.original = step
            return replace(step, raw={})

        def reading_payload(self, urls):
            assert urls == [URL]
            return {"max_tokens": 12, "urls": urls}

        def read_pages(self, payload):
            return replace(self.original, estimated_cost=Decimal("0.000001"))

    args = prepare(setup_batch, tmp_path)
    web = SearchThenRead()
    batch = run(args, clock=lambda: CUTOFF, provider=web)
    assert batch["predictions"][0]["status"] == "predicted"
    assert batch["provider_requests"] == len(web.calls) + 11


def test_collection_only_when_model_missing(setup_batch, tmp_path):  # noqa: F811
    args = prepare(setup_batch, tmp_path)
    with session_scope(setup_batch[0]) as session:
        session.get(Match, "jc:1").league = "New league"
    web = FixtureSearch()
    row = run(args, clock=lambda: CUTOFF, provider=web)["predictions"][0]
    assert row["reason"] == "no_compatible_team_model"
    assert web.calls and (tmp_path / "output" / row["input_file"]).is_file()


def test_no_history_or_finished_is_not_enhanced(setup_batch, tmp_path):  # noqa: F811
    args = prepare(setup_batch, tmp_path)
    args.fact_store = tmp_path / "empty.db"
    args.match_id = ["jc:1", "jc:3", "jc:4", "jc:unknown"]
    got = run(args, clock=lambda: CUTOFF, provider=FixtureSearch())["predictions"]
    assert [p["reason"] for p in got] == [
        "no_supported_training_features",
        "kickoff_passed",
        "not_scheduled",
        "unknown_fixture",
    ]
    assert all("probabilities" not in p for p in got)


@pytest.mark.parametrize(
    ("different_definition", "reason", "validation_status"),
    [
        (True, "no_supported_training_features", "insufficient_history"),
        (False, "training_fit_failed", "fit_failed"),
    ],
)
def test_unusable_training_scope_preserves_other_league(
    setup_batch,  # noqa: F811
    tmp_path,
    different_definition,
    reason,
    validation_status,
):
    args = prepare(setup_batch, tmp_path)
    engine, _, model, _ = setup_batch
    other_model = tmp_path / "other-league.pkl"
    model.league = "M"
    model.save(other_model)
    definition = _models([other_model], CUTOFF)[("jc", "M")][1]["model_definition_id"]
    args.model_file = [str(other_model), *args.model_file]
    args.match_id = ["jc:other", "jc:1"]
    with session_scope(engine) as session:
        target = session.get(Match, "jc:1")
        session.add(
            Match(
                match_id="jc:other",
                source="jc",
                league="M",
                home_team_id=target.home_team_id,
                away_team_id=target.away_team_id,
                kickoff_utc=CUTOFF + timedelta(hours=2),
                status="scheduled",
            )
        )
        for i in range(2):
            session.get(Match, f"jc:past{i}").league = "M"
    cache = SearchCache(Path(args.fact_store))
    try:
        known_samples = cache.db.execute("SELECT body FROM observations").fetchall()
        for (blob,) in known_samples:
            sample = json.loads(blob)
            match_id = sample["target"]["match_id"]
            if match_id not in {"jc:past0", "jc:past1"}:
                continue
            sample["target"]["league"] = "M"
            sample["definition"] = (
                "previous-model-definition" if different_definition else definition
            )
            if match_id == "jc:past1":
                sample["grid"] = (np.ones((4, 4)) / 16).tolist()
            remember(cache, sample)
    finally:
        cache.close()

    batch = run(args, clock=lambda: CUTOFF, provider=FixtureSearch())
    unavailable, predicted = batch["predictions"]
    assert unavailable["status"] == "not_generated"
    assert unavailable["reason"] == reason
    assert "probabilities" not in unavailable
    assert predicted["status"] == "predicted"
    assert predicted["training_n"] == 12
    training = json.loads(
        (Path(args.out) / ("training-" + sha(("M", definition))[:18] + ".json")).read_bytes()
    )
    assert training["model"] is None
    assert training["validation"]["status"] == validation_status
    if not different_definition:
        assert "shape" in training["validation"]["detail"]


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"published_utc": None}, "技术数据时间须含时区"),
        ({"published_utc": stamp(CUTOFF + timedelta(seconds=1))}, "publication_after_capture"),
        ({"url": "https://example.org/other"}, "missing_provider_citation"),
        ({"period": "90"}, "stat_definition_or_period"),
        ({"key": "odds"}, "stat_definition_or_period"),
    ],
)
def test_excludes_unverified_and_market_facts(change, why):
    target = dict(
        match_id="jc:a",
        league="L",
        home="A",
        away="B",
        kickoff_utc=stamp(CUTOFF - timedelta(days=2)),
    )
    row = dict(
        key="first_half_corners",
        period="first_half",
        home=0,
        away=1,
        provider="example",
        url=URL,
        published_utc=stamp(CUTOFF - timedelta(days=1)),
        quote="First-half corners: 0–1",
    )
    obj = {"identity": target, "facts": [row | change]}
    step = Step("First-half corners: 0–1", [{"url": URL}], {}, 1, Decimal(0), source_read(row))
    facts, rejected = validated(query("stats", target), obj, step, CUTOFF)
    assert not facts and rejected == [why]
    with pytest.raises(ValueError, match="identity"):
        validated(
            query("stats", target), dict(obj, identity=target | {"home": "other"}), step, CUTOFF
        )


def test_search_summary_alone_never_passes_as_a_verified_web_fact():
    target = dict(
        match_id="jc:1",
        league="L",
        home="A",
        away="B",
        kickoff_utc=stamp(CUTOFF + timedelta(hours=2)),
    )
    row = dict(
        key="missing_n",
        side="home",
        value=1,
        complete=True,
        url=URL,
        published_utc=stamp(CUTOFF),
        quote="One player unavailable",
    )
    obj = dict(identity=target, facts=[row])
    raw = source_read(row)
    c = raw["choices"][0]["message"]["server_tool_calls"][0]["calls"][0]
    c.update(type="deepseek_web_search", action={"type": "search"})
    step = Step(row["quote"], [{"url": URL}], {}, 1, Decimal(0), raw)
    assert validated(query("context", target), obj, step, CUTOFF) == (
        [],
        ["source_page_not_opened"],
    )
    c.update(type="deepseek_read_url", action={"type": "open", "url": URL})
    c["sources"][0]["published_at"] = stamp(CUTOFF - timedelta(hours=1))
    assert validated(query("context", target), obj, step, CUTOFF) == (
        [],
        ["publication_time_not_in_source_receipt"],
    )


def test_budget_refusal_does_not_poison_future_authorized_search(setup_batch, tmp_path):  # noqa: F811
    args = prepare(setup_batch, tmp_path)
    args.max_web_cost = "0.0001"
    web = FixtureSearch()
    run(args, clock=lambda: CUTOFF, provider=web)
    assert not web.calls
    args.max_web_cost = "1"
    args.out = tmp_path / "funded"
    assert run(args, clock=lambda: CUTOFF, provider=web)["provider_requests"] > 0


def test_history_rejects_future_scores(setup_batch, tmp_path):  # noqa: F811
    prepare(setup_batch, tmp_path)
    with session_scope(setup_batch[0]) as session:
        result = session.get(Result, "jc:past13")
        result.available_utc = CUTOFF + timedelta(hours=1)
    with session_scope(setup_batch[0]) as session:
        history = History(session)
        assert "jc:past13" not in {r["match_id"] for r in history.recent("A", CUTOFF)}
        assert fixture(history.matches["jc:1"])["home"] == "A"


def test_archived_api_measurement_uses_version_available_before_cutoff(setup_batch, tmp_path):  # noqa: F811
    prepare(setup_batch, tmp_path)
    path = Path(__file__).resolve().parents[1] / "data/fixtures/t31/store.json"
    original = json.loads(path.read_text())["stat"]
    with session_scope(setup_batch[0]) as session:
        game = session.get(Match, "jc:past13")
        for side in SIDES:
            for version, offset, value in [(1, -2, 0), (2, 1, 9)]:
                at = CUTOFF + timedelta(hours=offset)
                row = dict(
                    original,
                    provider="apif",
                    match_id=game.match_id,
                    side=side,
                    record_key=side + ":shots_on_target",
                    stat_key="shots_on_target",
                    team_id=getattr(game, side + "_team_id"),
                    period_basis="90",
                    eligible_90=True,
                    extra_time_included=False,
                    version=version,
                    captured_utc=at,
                    available_utc=at,
                    availability_basis="captured",
                    raw_sha256=str(version) * 64,
                    missing_reason=None,
                    value=value,
                )
                session.add(MatchStat(**row))
    with session_scope(setup_batch[0]) as session:
        history = History(session)
        game = history.recent("A", CUTOFF)[0]
        for at, expected in [(CUTOFF, 0), (CUTOFF + timedelta(hours=2), 9)]:
            stats = history.stats(game, at)
            assert [stats[s]["shots_on_target"]["value"] for s in SIDES] == [expected, expected]
            assert stats["home"]["shots_on_target"]["provider"] == "apif"
