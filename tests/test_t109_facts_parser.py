import io
import json
import logging
import re
import signal
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep

import pytest
import responses

from zucai import web_research_provider

FIXTURES = Path(__file__).resolve().parents[1] / "data" / "fixtures"
ENDPOINT = "https://api.deepseek.com/chat/completions"
URL1 = "https://one.example/preview"
URL2 = "https://two.example/preview"
MATERIAL = {
    "league": "测试联赛",
    "home_names": ["甲队", "North City"],
    "away_names": ["乙队", "South United"],
    "kickoff_beijing": "2026-11-28T20:30:00+08:00",
    "kickoff_utc": "2026-11-28T12:30:00+00:00",
}
KICKOFF = {
    "match_id": "jc:123",
    "run_id": "456-1",
    "collected_utc": "2026-11-28T10:30:00+00:00",
}


def source(url, *, title="North City vs South United", snippet="", published_at="2026-11-27"):
    return {"url": url, "title": title, "snippet": snippet, "published_at": published_at}


def citation(text, url, start, end):
    return {
        "type": "url_citation",
        "url_citation": {
            "start_index": text.index(start),
            "end_index": text.index(end) + len(end),
            "url": url,
        },
    }


def step(text, *, sources=(), annotations=(), finish="stop"):
    message = {
        "role": "assistant",
        "content": text,
        "annotations": list(annotations),
        "server_tool_calls": [
            {"calls": [{"kind": "search", "type": "deepseek_web_search", "sources": list(sources)}]}
        ],
    }
    return web_research_provider.Step(
        text=text,
        citations=message["annotations"],
        usage={},
        tool_calls=1,
        estimated_cost=None,
        raw={"choices": [{"message": message, "finish_reason": finish}]},
        finish_reason=finish,
    )


def parse(research, repair=None, material=MATERIAL):
    from zucai import web_facts_parser

    return web_facts_parser.parse_facts(research, material, **KICKOFF, repair=repair)


def test_unicode_cross_line_annotations_bind_by_last_character_and_keep_both_urls():
    report = "赛前⚽。\nFACT|H|Sam O’Neil|OUT|INJ|Sam O’Neil is out.\nNOINFO|A"
    result = parse(
        step(
            report,
            sources=[
                source(URL1, published_at="2026-11-20T16:00:00+00:00"),
                source(URL2, published_at=None),
            ],
            annotations=[
                citation(report, URL1, "。", "is out."),
                citation(report, URL2, "。", "is out."),
            ],
        )
    )

    assert result["status"] == "ok"
    assert result["home"] == {
        "status": "已列出",
        "reason_code": None,
        "missing_n": 1,
        "questionable_n": 0,
        "records": [
            {
                **KICKOFF,
                "side": "home",
                "player_name": "Sam O’Neil",
                "player_id": None,
                "status": "确定缺阵",
                "reason": "INJ",
                "source": "web",
                "evidence": [URL1, URL2],
                "source_date": "2026-11-21",
                "quote": "Sam O’Neil is out.",
                "provenance": "annotation",
                "freshness": "ok",
            }
        ],
    }
    assert result["away"]["status"] == "来源未提及"
    assert result["away"]["missing_n"] is None
    assert result["diagnostics"]["invalid_lines"] == 1


def test_only_well_formed_lines_survive_and_repeated_player_status_counts_once():
    rows = [
        "FACT|A|Alex Hunter|DOUBT|INJ|Hunter is doubtful.",
        "FACT|A|Alex Hunter|DOUBT|INJ|Hunter may miss Saturday.",
        "FACT|A|Beth Young|BACK|OTHER|Beth Young is available.",
        "FACT|H|Kim Fox|OUT|INJ",
        "FACT|A|Chris Lake|OUT|NEW|Chris Lake is out.",
        "NOINFO|H",
        "LINEUP|A|PREDICTED|Predicted lineup for South United.",
    ]
    result = parse(
        step(
            "\r\n".join(rows),
            sources=[
                source(URL1, snippet="Alex Hunter and Beth Young remain under review."),
                source(URL2, snippet="A late check is scheduled for Alex Hunter."),
            ],
        )
    )

    assert result["away"]["status"] == "已列出"
    assert result["away"]["questionable_n"] == 1
    assert result["away"]["missing_n"] == 0
    assert [row["status"] for row in result["away"]["records"]] == ["存疑", "复出可用"]
    assert result["away"]["records"][0]["evidence"] == [URL1, URL2]
    assert result["away"]["records"][0]["provenance"] == "snippet_name"
    assert result["lineups"][0]["status"] == "PREDICTED"
    assert result["diagnostics"]["invalid_lines"] == 2


@pytest.mark.parametrize(
    "wording",
    [
        "门将缺阵，主胜赔率1.25。",
        "受伤，盘口与水位变化。",
        "缺阵，主队赢球概率更高。",
        "缺阵，主队胜率 ８０％。",
        "门将缺阵，主胜 &#x8D54;&#x7387; 1.25。",
        "门将缺阵，主胜 2.12，平 3.2，客胜 3.5。",
        "预测比分：2 比 1。",
        "预计主队 2-1 获胜。",
        "预测主胜。",
        "North City final score: 2-1.",
        "球员缺阵，甲队将拿下三分。",
        "The decimal odds are 2.35.",
        "Alex is out. Home win 63&#37;.",
        "Alex is out. Home win 2.12, draw 3.2, away win 3.5.",
        "Alex is out. Away team to win at 3.5.",
        "Moneyline moved again.",
        "Home team is a heavy betting favorite.",
        "Supporters give a 65% chance of success.",
        "Bookmakers think the away side will win.",
        "Our prediction: 2-1.",
    ],
)
def test_rejects_market_and_score_prediction_text_in_quotes(wording):
    result = parse(
        step(
            f"FACT|H|Alex Hunter|OUT|INJ|{wording}\nNOINFO|A",
            sources=[source(URL1)],
        )
    )

    assert result["status"] == "no_info"
    assert result["home"]["records"] == []
    assert result["diagnostics"]["rejected_terms"] == 1


def test_lineup_prediction_wording_remains_allowed_but_market_info_does_not():
    result = parse(
        step(
            "LINEUP|A|PREDICTED|Starting line-up prediction for Saturday.\n"
            "LINEUP|H|PREDICTED|Predicted lineup for Saturday. Home win 2.12.",
            sources=[source(URL1)],
        )
    )
    assert [lineup["side"] for lineup in result["lineups"]] == ["away"]
    assert result["diagnostics"]["rejected_terms"] == 1


@pytest.mark.parametrize("date", [None, "2026-11-20", "2026-11-29"])
def test_unknown_old_or_post_match_source_date_never_counts(date):
    result = parse(
        step(
            "FACT|H|Alex Hunter|OUT|INJ|Alex Hunter is out.",
            sources=[source(URL1, snippet="Alex Hunter is out.", published_at=date)],
        )
    )

    assert result["status"] == "ok"
    assert result["home"]["status"] == "来源未提及"
    assert result["home"]["missing_n"] is None
    assert result["home"]["records"][0]["source_date"] == date
    assert result["home"]["records"][0]["freshness"] == "unverified"


def test_player_requires_literal_spelling_in_source_title_or_snippet():
    result = parse(
        step(
            "FACT|H|Alex Hunt|OUT|INJ|Alex Hunt is out.",
            sources=[source(URL1, snippet="Alex Hunter is out.")],
        )
    )

    assert result["status"] == "ok"
    assert result["home"]["records"][0]["evidence"] == []
    assert result["home"]["records"][0]["provenance"] == "none"
    assert result["diagnostics"]["no_provenance_records"] == 1


def test_titles_and_snippets_must_support_the_same_match():
    report = "FACT|H|Alex Hunter|OUT|INJ|Alex Hunter is out."
    result = parse(
        step(
            report,
            sources=[
                source(URL1, title="North City", snippet="South United"),
                source(URL2, title="South United", snippet="Alex Hunter is out."),
            ],
        )
    )

    assert result["status"] == "identity_not_confirmed"
    assert result["home"]["status"] == "未取得：identity_not_confirmed"
    assert result["home"]["records"] == []
    assert result["away"]["questionable_n"] is None


def test_overlapping_team_names_cannot_supply_both_teams():
    material = {**MATERIAL, "home_names": ["United"], "away_names": ["South United"]}
    result = parse(
        step("NOINFO|H", sources=[source(URL1, title="South United preview")]), material=material
    )
    assert result["status"] == "identity_not_confirmed"


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        ("NOINFO|H\nFACT|A|Alex Hunter|OUT|INJ|Alex is out.", "no_info"),
        ("FACT|A|Alex Hunter|OUT|INJ|Alex is out.\n", "unparsed:truncated"),
        ("A foreword\nFACT|A|Alex Hunter|OUT|INJ|Alex", "unparsed:truncated"),
    ],
)
def test_length_always_discards_final_physical_line(report, expected):
    result = parse(step(report, sources=[source(URL1)], finish="length"))

    assert result["truncated"] is True
    assert result["status"] == expected
    assert result["away"]["records"] == []


def test_repair_uses_only_source_markers_bound_to_original_annotations():
    from zucai import web_facts_parser

    report = "North City vs South United\n⚽。 Alex Hunter will miss the game. [S1]"
    research = step(
        report,
        sources=[
            source(URL1, snippet="Alex Hunter is out."),
            source(URL1),
            source(URL2),
        ],
        annotations=[citation(report, URL1, "。", "game.")],
    )
    assert web_facts_parser.annotated_report(research).splitlines()[1] == (
        "⚽。 Alex Hunter will miss the game.[S1] ［S1］"
    )

    repair = step(
        "FACT|H|Alex Hunter|OUT|INJ|Alex Hunter will miss the game. [S1]\n"
        "FACT|A|Imani Mason|DOUBT|INJ|Imani Mason is doubtful. [S2]"
    )
    result = parse(research, repair)
    row = result["home"]["records"][0]
    assert row["quote"] == "Alex Hunter will miss the game."
    assert row["provenance"] == "annotation"
    assert row["evidence"] == [URL1]
    assert result["away"]["records"][0]["provenance"] == "none"
    assert result["home"]["missing_n"] == 1
    assert result["away"]["questionable_n"] is None


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-test-key")
    return web_research_provider.DeepSeek()


@responses.activate
def test_fact_transport_sends_only_match_material_and_tools_are_separate(provider):
    research_payload = json.loads((FIXTURES / "t70/provider-research.synthetic.json").read_bytes())
    repaired_payload = json.loads((FIXTURES / "t70/provider-structure.synthetic.json").read_bytes())
    responses.post(ENDPOINT, json=research_payload)
    responses.post(ENDPOINT, json=repaired_payload)

    material = {**MATERIAL, "odds": {"h": 1.5}, "model_probability": 0.7, "predictions": [1, 2]}
    research = provider.facts_research("事实提示词", material)
    repair = provider.facts_repair("整理提示词", "原文。[S1]")
    first, second = (json.loads(call.request.body) for call in responses.calls)

    assert first["tools"] == [{"type": "deepseek_web_search"}]
    assert first["safety_check"] == {"level": "high"}
    assert json.loads(first["messages"][1]["content"]) == MATERIAL
    assert all(key not in second for key in ("tools", "safety_check", "response_format"))
    assert "response_format" not in first
    assert json.loads(second["messages"][1]["content"]) == {"report": "原文。[S1]"}
    assert research.raw == research_payload
    assert repair.raw == repaired_payload
    assert provider.facts_research_reserve(
        "事实提示词", material
    ) == provider.facts_research_reserve("事实提示词", MATERIAL)


@responses.activate
def test_t70_provider_requests_stay_byte_identical(provider):
    for stage in ("research", "structure"):
        payload = json.loads((FIXTURES / f"t70/provider-{stage}.synthetic.json").read_bytes())
        responses.post(ENDPOINT, json=payload)
    material = {
        "match_id": "jc:1",
        "jc_num": "周五001",
        "league": "测试联赛",
        "home": "主队",
        "away": "客队",
        "kickoff_beijing": "2026-11-27T19:00:00+08:00",
        "recent": [{"match_id": "jc:2"}],
    }
    research = provider.research("提示词原文。", material)
    provider.structure(research.text, material)

    assert [sha256(call.request.body).hexdigest() for call in responses.calls] == [
        "6a18c446be3242b7bf29de230d8c579ebd9a9fc1d9144c791eb9dad13beed899",
        "47f07cb45668e4bd5fb7eb0338c0a777747e08e5b90a9a27a9ba35aea2feaac5",
    ]


def test_prompt_version_requires_registered_bytes(monkeypatch, tmp_path):
    from zucai import web_facts_parser

    version, digest, research, repair = web_facts_parser.load_prompts()
    assert version == "v1"
    assert len(digest) == 64
    assert "FACT|H 或 A|" in research and "LINEUP|H 或 A|" in repair
    monkeypatch.setattr(web_facts_parser, "PROMPT_DIRECTORY", tmp_path)
    for stage, prompt in (("research", research), ("repair", repair + "\n篡改")):
        (tmp_path / f"web_facts_{stage}_{version}.md").write_text(prompt, encoding="utf-8")
    with pytest.raises(ValueError, match="prompt_version_mismatch"):
        web_facts_parser.load_prompts()


def test_duplicate_older_annotated_claim_keeps_fresh_player_mention_counted():
    report = (
        "FACT|H|Alex Hunter|OUT|INJ|Hunter did not travel.\n"
        "FACT|H|Alex Hunter|OUT|INJ|Alex Hunter is out."
    )
    result = parse(
        step(
            report,
            sources=[
                source(URL1, published_at="2026-11-19"),
                source(URL2, snippet="Alex Hunter is out."),
            ],
            annotations=[citation(report, URL1, "FACT", "did not travel.")],
        )
    )
    assert result["home"]["missing_n"] == 1
    assert result["home"]["records"][0]["evidence"] == [URL2]


@responses.activate
def test_fact_request_timeout_covers_streamed_body(provider, monkeypatch):
    raw = (FIXTURES / "t70/provider-research.synthetic.json").read_bytes()
    responses.post(ENDPOINT, body=raw)
    times = iter((0.0, 20.0, 76.0))
    monkeypatch.setattr(web_research_provider, "monotonic", lambda: next(times))

    with pytest.raises(web_research_provider.ProviderError, match="^timeout$"):
        provider.facts_research("提示词", MATERIAL)


@pytest.mark.parametrize(
    ("status", "fixture"),
    [(400, "http-400.archived.json"), (422, "http-422.synthetic.json")],
)
@responses.activate
def test_fact_provider_retains_archived_or_constructed_http_error(provider, status, fixture):
    error = (FIXTURES / "t109_web_facts" / fixture).read_bytes()
    responses.post(ENDPOINT, status=status, body=error)
    with pytest.raises(web_research_provider.ProviderError, match=f"^http {status}$") as caught:
        provider.facts_research("提示词", MATERIAL)
    assert caught.value.status_code == status
    assert caught.value.detail == error.decode()


@pytest.mark.parametrize(
    ("run", "home", "away", "annotation_n", "source_n"),
    [
        (
            "46122498875-1",
            ["中央海岸", "Central Coast Mariners"],
            ["奥克兰", "Auckland FC"],
            10,
            4,
        ),
        (
            "46125497755-1",
            ["中央海岸", "Central Coast Mariners"],
            ["奥克兰", "Auckland FC"],
            10,
            5,
        ),
        (
            "46133000711-1",
            ["布莱克本", "Blackburn Rovers"],
            ["查尔顿", "Charlton Athletic"],
            14,
            7,
        ),
        (
            "46141436280-1",
            ["布莱克本", "Blackburn Rovers"],
            ["查尔顿", "Charlton Athletic"],
            11,
            8,
        ),
        (
            "46144898949-1",
            ["贝蒂斯", "Real Betis"],
            ["巴列卡诺", "Rayo Vallecano"],
            16,
            8,
        ),
    ],
)
@responses.activate
def test_archived_markdown_matches_identity_and_all_retained_annotations(
    provider, run, home, away, annotation_n, source_n
):
    from zucai import web_facts_parser

    raw = (FIXTURES / "t109_web_facts" / f"{run}.research.json").read_bytes()
    responses.post(ENDPOINT, body=raw)
    material = {**MATERIAL, "home_names": home, "away_names": away}
    research = provider.facts_research("事实提示词", material)
    result = parse(research, material=material)
    markers = re.findall(r"\[S\d+\]", web_facts_parser.annotated_report(research))

    assert result["status"] == "unparsed:no_valid_lines"
    assert len(markers) == annotation_n
    assert len(set(markers)) == source_n


@responses.activate
def test_archived_citation_crosses_punctuation_and_newlines_before_factual_record(provider):
    raw = (FIXTURES / "t109_web_facts/46125497755-1.research.json").read_bytes()
    responses.post(ENDPOINT, body=raw)
    material = {
        **MATERIAL,
        "home_names": ["中央海岸", "Central Coast Mariners"],
        "away_names": ["奥克兰", "Auckland FC"],
    }
    research = provider.facts_research("事实提示词", material)
    original = research.text
    start, end = 414, 539
    line_start, line_end = original.rfind("\n", 0, end) + 1, original.index("\n", end)
    assert original[start : start + 4] == "。\n\n "
    assert (line_start, line_end) == (434, 571)

    # Replace only the Markdown away-injury line with a synthetic T109 line of
    # equal length. The real response's source order, dates and offsets stay intact.
    fact = "FACT|A|Jake Brimmer|OUT|INJ|Jake Brimmer (injury) will not play."
    rewritten = original[:line_start] + fact.ljust(line_end - line_start) + original[line_end:]
    result = parse(replace(research, text=rewritten), material=material)

    away = result["away"]
    assert result["status"] == "ok"
    assert away["missing_n"] == 1
    assert away["records"][0]["provenance"] == "annotation"
    assert away["records"][0]["source_date"] == "2026-11-28"
    assert away["records"][0]["evidence"] == [
        "https://www.fotmob.com/matches/central-coast-mariners-vs-auckland-fc/hdixiwbk",
        "https://www.fotmob.com/ru/matches/central-coast-mariners-vs-auckland-fc/hdixiwbk#1000017587#1",
        (
            "https://www.scoresway.com/en_GB/soccer/a-league-men-2026-2027/"
            "1ztoqmkrzy1d4ejf5jokthiqc/match/central-coast-mariners-vs-auckland/"
            "4pei60cw2wccao32zjs3tflzo/match-preview"
        ),
    ]


@pytest.mark.skipif(not hasattr(signal, "setitimer"), reason="POSIX real timer")
def test_fact_deadline_interrupts_log_write(provider, monkeypatch):
    events = []
    swallowed = []
    original = signal.getsignal(signal.SIGALRM)

    class Stream(io.StringIO):
        def write(self, message):
            events.append("writing")
            sleep(1)
            return super().write(message)

    handler = logging.StreamHandler(Stream())
    handler.handleError = swallowed.append
    logger = logging.Logger("offline-facts")
    logger.addHandler(handler)

    def post(*args, **kwargs):
        logger.warning("waiting for headers")
        events.append("still waiting")
        sleep(1)
        raise web_research_provider.requests.Timeout

    monkeypatch.setattr(web_research_provider.requests, "post", post)
    monkeypatch.setattr(web_research_provider, "_FACTS_REQUEST_SECONDS", 0.1)
    start = monotonic()
    try:
        with pytest.raises(web_research_provider.ProviderError, match="^timeout$"):
            provider.facts_research("提示词", MATERIAL)
    finally:
        logger.removeHandler(handler)
        handler.close()
    elapsed = monotonic() - start
    assert signal.getsignal(signal.SIGALRM) == original
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)
    assert events == ["writing"] and not swallowed and elapsed < 0.75


@pytest.mark.skipif(not hasattr(signal, "setitimer"), reason="POSIX real timer")
@pytest.mark.parametrize("wait_for", ["headers", "body"])
def test_fact_deadline_interrupts_blocking_network_wait(provider, monkeypatch, wait_for):
    class Response:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def iter_content(self, **_):
            sleep(1.0)
            yield b"{}"

    def post(*_, **__):
        if wait_for == "headers":
            sleep(1.0)
        return Response()

    original = signal.getsignal(signal.SIGALRM)
    monkeypatch.setattr(web_research_provider.requests, "post", post)
    monkeypatch.setattr(web_research_provider, "_FACTS_REQUEST_SECONDS", 0.05)

    start = monotonic()
    with pytest.raises(web_research_provider.ProviderError, match="^timeout$"):
        provider.facts_research("提示词", MATERIAL)
    assert monotonic() - start < 0.75
    assert signal.getsignal(signal.SIGALRM) == original
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)
