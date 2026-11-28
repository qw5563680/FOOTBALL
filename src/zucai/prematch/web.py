"""Pre-prediction evidence only. No model outputs or odds go into a search request."""

import json
import re
import sqlite3
from collections import defaultdict
from datetime import timedelta
from urllib.parse import urlsplit

from zucai.prematch.schema import (
    CONTEXT,
    METRICS,
    NOTE_TOPICS,
    SIDES,
    cell,
    encoded,
    fixture,
    formal,
    numeric,
    sha,
    stamp,
)
from zucai.sources.apif_stats import instant
from zucai.web_research import CostBudget, _used_web_tools
from zucai.web_research_provider import DeepSeek, _reserve
from zucai.web_research_validation import _citation_url

SEARCH = """联网搜索并打开原始出处，只采集足球事实。不要预测、引用赔率或推荐。
核对实际比赛双方、联赛、开球时刻及主客身份；同名队或不符时留空。仅采用在查询时已发表的
官方或可靠专业比赛中心资料。不得用其他赛季/双方历史交锋页、新闻推算数值或把缺失写成零。
每条给原网页 URL、含时区的实际发布时间 published_utc、可在来源核对的 quote 原文（研究正文中保留）。
返回一个 JSON 对象，identity 逐项填实际核对的比赛身份
（含 match_id、league、home、away、kickoff_utc），
facts 为数组。每条证据都要用联网工具引用原 URL。不可核实的留空。
kind=context：搜双方伤停、停赛资格、首发与预计轮换、场地。每条含 key、side、value（数值）、
complete=true、
url、published_utc、quote。人数须有完整名单或来源明确的合计。单个球员的公告单列 key=player，
side、player（原文姓名）、state（out/suspended/doubtful/ineligible/confirmed_start/expected_rotation）、
position（GK/DF/MF/FW，可空）、url、published_utc、quote。确认首发须官宣。
同时查战术对位、换帅、场地、旅程、前后十日赛程和资格。可核实但不宜量化的消息以 key=note、
side、topic（tactics/venue/travel/schedule/coach/eligibility/lineup）和原文证据保留。
kind=stats：查询指定已完赛比赛 90 分钟（不含加时）双方全部所列指标，包括半场角球。每条含 key、period
（90 或 first_half）、home、away（数值）、provider（底层数据商，不明为空）、
url、published_utc、quote。
保留字段定义，不能以其他对抗或抢断口径代替。xG 必须知道模型提供方。百分比填0到100。
kind=recent：检查 subject 队最近10场已完赛一线队正式比赛，覆盖各赛事。每条含 league、home、away、
kickoff_utc、goals（主客两个整数，常规时间）、half（可空）、venue（home 或 neutral，未知为空）、
period=90、senior=true、finished=true、url、published_utc、quote。不含目标场、热身赛或青年队。
所有时间为 ISO 格式且必须含时区。查不到资料时 facts=[]。"""
EXTRACT = """把原研究正文已经列出的事实整理为指定 JSON，不补事实、URL、发布时间或身份。
保留 identity 和 facts，逐项沿用原文数值、逐字 quote、URL、时间、字段；缺失留空。"""


def _object(text):
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text.split("\n", 1)[-1].removesuffix("```")
    try:
        obj = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return obj if isinstance(obj, dict) and isinstance(obj.get("facts"), list) else None


class FactProvider(DeepSeek):
    def _structuring_payload(self, report, material):
        return self._payload("structure", EXTRACT + "\n" + SEARCH, {"report": report, **material})

    def reading_payload(self, urls):
        payload = self._payload(
            "research",
            "逐个打开下列比赛资料原页。引用页面原文和发布时间。仅核实来源。",
            {"urls": urls},
        )
        payload["tools"] = [{"type": "deepseek_read_url"}]
        return payload

    def read_pages(self, payload):
        return self._request(payload, research=True)


def _receipts(step):
    """Use server tool records for the URL, page read, excerpt and publication time."""
    result = defaultdict(lambda: {"opened": False, "text": [], "dates": []})
    choices = step.raw.get("choices") or []
    calls = choices[0].get("message", {}).get("server_tool_calls", []) if choices else []
    for group in calls:
        for call in group.get("calls", []):
            if call.get("status") != "completed":
                continue
            action = call.get("action") or {}
            read = call.get("type") == "deepseek_read_url" or action.get("type") in {
                "open",
                "read_url",
                "fetch",
            }
            urls = {
                s["url"]
                for s in call.get("sources", [])
                if isinstance(s, dict) and isinstance(s.get("url"), str)
            }
            if read and isinstance(action.get("url"), str):
                urls.add(action["url"])
            if read:
                for url in urls:
                    result[url]["opened"] = True
            for source in call.get("sources", []):
                if not isinstance(source, dict) or source.get("url") not in urls:
                    continue
                record = result[source["url"]]
                for key in ("snippet", "text", "content"):
                    if read and isinstance(source.get(key), str) and source[key]:
                        record["text"].append(source[key])
                if source.get("published_at"):
                    try:
                        record["dates"].append(stamp(source["published_at"]))
                    except (TypeError, ValueError):
                        pass
    return dict(result)


def _urls(citations):
    items = set()
    for c in citations:
        value = _citation_url(c)
        if isinstance(value, str) and urlsplit(value).scheme in ("https", "http"):
            items.add(value)
    return items


def _scores(value):
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(type(g) is int and 0 <= g < 100 for g in value)
    )


def _quoted_values(kind, row):
    if kind == "stats":
        return [row.get("home"), row.get("away")]
    if kind == "context":
        return [row.get("value")]
    return list(row.get("goals") or []) + list(row.get("half") or [])


def validated(query, obj, step, captured, receipts=None):
    if not obj or fixture(obj["identity"]) != query["identity"]:
        raise ValueError("identity_mismatch")
    rows, rejected = [], []
    receipts = _receipts(step) if receipts is None else receipts
    urls = _urls(step.citations) | set(receipts)
    for row in obj["facts"][:128]:
        try:
            if not isinstance(row, dict) or row.get("url") not in urls:
                raise ValueError("missing_provider_citation")
            published = instant(row.get("published_utc"))
            if published > captured:
                raise ValueError("publication_after_capture")
            quote = row.get("quote")
            if not isinstance(quote, str) or not quote.strip() or quote not in step.text:
                raise ValueError("missing_evidence_quote")
            receipt = receipts.get(row["url"], {})
            if not receipt.get("opened"):
                raise ValueError("source_page_not_opened")
            if not any(quote in excerpt for excerpt in receipt["text"]):
                raise ValueError("quote_not_in_source_receipt")
            if stamp(published) not in receipt["dates"]:
                raise ValueError("publication_time_not_in_source_receipt")
            # Do not accept a generated value beside a genuine, unrelated quotation.
            quoted_numbers = {float(v) for v in re.findall(r"\d+(?:[.]\d+)?", quote)}
            for value in _quoted_values(query["kind"], row):
                if type(value) in (int, float) and value not in quoted_numbers:
                    raise ValueError("value_not_in_source_quote")
            if query["kind"] == "stats" and published < instant(query["identity"]["kickoff_utc"]):
                raise ValueError("statistics_published_before_historical_match")
            source = {
                "url": row["url"],
                "published_utc": stamp(published),
                "quote": quote,
                "captured_utc": stamp(captured),
            }
            key = row.get("key")
            if query["kind"] == "context" and key == "note":
                if row.get("side") not in SIDES or row.get("topic") not in NOTE_TOPICS:
                    raise ValueError("unverified_context_note")
                rows.append(dict(key=key, side=row["side"], topic=row["topic"], **source))
            elif query["kind"] == "context" and key == "player":
                name, state, side = row.get("player"), row.get("state"), row.get("side")
                if (
                    not isinstance(name, str)
                    or not name.strip()
                    or name.casefold() not in quote.casefold()
                    or len(name) > 100
                    or side not in SIDES
                    or state
                    not in {
                        "out",
                        "suspended",
                        "doubtful",
                        "ineligible",
                        "confirmed_start",
                        "expected_rotation",
                    }
                ):
                    raise ValueError("unverified_player")
                position = row.get("position")
                rows.append(
                    dict(
                        key=key,
                        side=side,
                        player=name.strip(),
                        state=state,
                        position=position if position in ("GK", "DF", "MF", "FW") else None,
                        **source,
                    )
                )
            elif query["kind"] == "context":
                if (
                    key not in CONTEXT
                    or row.get("side") not in SIDES
                    or row.get("complete") is not True
                    or not numeric(key, row.get("value"))
                ):
                    raise ValueError("context_not_verified")
                rows.append(
                    {"key": key, "side": row["side"], **cell(row["value"], "web", **source)}
                )
            elif query["kind"] == "stats":
                period = "first_half" if key == "first_half_corners" else "90"
                provider = row.get("provider") or urlsplit(row["url"]).hostname
                if (
                    key not in METRICS
                    or str(row.get("period")) != period
                    or not isinstance(provider, str)
                    or not provider.strip()
                    or (key in {"expected_goals", "non_penalty_xg"} and not row.get("provider"))
                    or not all(numeric(key, row.get(s)) for s in SIDES)
                ):
                    raise ValueError("stat_definition_or_period")
                rows.append(
                    {
                        "key": key,
                        "provider": provider.lower(),
                        **{s: row[s] for s in SIDES},
                        **source,
                    }
                )
            else:
                kickoff = instant(row.get("kickoff_utc"))
                if (
                    not formal(row.get("league"))
                    or str(row.get("period")) != "90"
                    or row.get("senior") is not True
                    or row.get("finished") is not True
                    or not all(isinstance(row.get(s), str) and row[s].strip() for s in SIDES)
                    or query["subject"] not in (row["home"], row["away"])
                    or row["home"] == row["away"]
                    or not kickoff < published <= captured
                    or not _scores(row.get("goals"))
                ):
                    raise ValueError("unverified_history")
                identity = {k: row[k] for k in ("league", "home", "away")}
                identity["kickoff_utc"] = stamp(kickoff)
                rows.append(
                    {
                        **identity,
                        "match_id": "web:" + sha(identity)[:24],
                        "goals": row["goals"],
                        "half": row["half"] if _scores(row.get("half")) else None,
                        "venue": row.get("venue")
                        if row.get("venue") in ("home", "neutral")
                        else None,
                        "score_source": row["url"],
                        "score_status": "known",
                        "score_captured_utc": stamp(captured),
                        **source,
                    }
                )
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            rejected.append(str(exc))
    return rows, rejected


class SearchCache:
    """A committed claim survives an interrupted provider call and prevents double spending."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=30)
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS searches (
                query TEXT NOT NULL, started TEXT NOT NULL, captured TEXT, payload TEXT,
                PRIMARY KEY (query, started))""")
            self.db.execute("CREATE INDEX IF NOT EXISTS found ON searches(query, captured)")

    def close(self):
        self.db.close()

    def read(self, query, at):
        row = self.db.execute(
            "SELECT captured,payload FROM searches WHERE query=? AND captured<=? "
            "ORDER BY captured DESC LIMIT 1",
            (sha(query), stamp(at)),
        ).fetchone()
        if row is None:
            return None
        ttl = {
            "context": timedelta(minutes=15),
            "recent": timedelta(hours=6),
            "stats": timedelta(days=1),
        }
        entry = json.loads(row[1])
        if at - instant(row[0]) > ttl[query["kind"]]:
            return None
        return entry

    def claim(self, query, at):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current = self.read(query, at)
            if current is not None:
                return current, False
            pending = self.db.execute(
                "SELECT 1 FROM searches WHERE query=? AND captured IS NULL AND started>=?",
                (sha(query), stamp(at - timedelta(minutes=5))),
            ).fetchone()
            if pending:
                return {"status": "in_progress", "facts": []}, False
            self.db.execute(
                "INSERT INTO searches(query,started) VALUES (?,?)", (sha(query), stamp(at))
            )
        return None, True

    def complete(self, query, started, captured, data):
        with self.db:
            self.db.execute(
                "UPDATE searches SET captured=?,payload=? WHERE query=? AND started=?",
                (stamp(captured), encoded(data).decode(), sha(query), stamp(started)),
            )


class Collector:
    def __init__(self, cache, *, clock, limit=None, provider=None):
        self.cache, self.clock, self.provider = cache, clock, provider
        self.budget = CostBudget(limit) if limit is not None else None
        self.stop = None

    def get(self, query, *, cutoff, live, kickoff):
        cached = self.cache.read(query, cutoff)
        if cached is not None:
            return cached
        if not live or self.stop:
            return {"status": self.stop or "not_captured_by_cutoff", "facts": []}
        started = self.clock()
        if started >= kickoff:
            return {"status": "kickoff_passed", "facts": []}
        if self.budget is None:
            raise ValueError("联网须给出本批已批准的 --max-web-cost 美元估算上限")
        if self.provider is None:
            self.provider = FactProvider()
        existing, claimed = self.cache.claim(query, started)
        if not claimed:
            return existing
        data = {"status": "failed", "facts": [], "query": query}
        prompt = dict(
            query,
            fields=CONTEXT
            if query["kind"] == "context"
            else METRICS
            if query["kind"] == "stats"
            else {},
            requested_utc=stamp(started),
        )
        before_requests = self.budget.requests
        step, stop, error = self.budget.request(
            self.provider.research_reserve(SEARCH, prompt),
            lambda: self.provider.research(SEARCH, prompt),
        )
        if step:
            data.update(report=step.text, citations=step.citations, usage=step.usage)
        if not stop and step and _used_web_tools(step) and step.finish_reason == "stop":
            obj = _object(step.text)
            if obj is None and self.clock() < kickoff:
                payload = self.provider._structuring_payload(step.text, prompt)
                structured, stop, error = self.budget.request(
                    _reserve(payload), lambda: self.provider.structure(step.text, prompt)
                )
                if structured:
                    data["extraction"] = structured.text
                    obj = _object(structured.text) if structured.finish_reason == "stop" else None
            if obj is not None and not stop:
                receipts = _receipts(step)
                cited = _urls(step.citations) | set(receipts)
                to_read = sorted(
                    {
                        r["url"]
                        for r in obj["facts"]
                        if isinstance(r, dict)
                        and isinstance(r.get("url"), str)
                        and r["url"] in cited
                        and not receipts.get(r["url"], {}).get("opened")
                    }
                )[:10]
                if to_read and self.clock() < kickoff:
                    payload = self.provider.reading_payload(to_read)
                    page, stop, error = self.budget.request(
                        _reserve(payload), lambda: self.provider.read_pages(payload)
                    )
                    if page:
                        for url, new in _receipts(page).items():
                            old = receipts.get(url, {"opened": False, "text": [], "dates": []})
                            receipts[url] = {
                                "opened": old["opened"] or new["opened"],
                                "text": old["text"] + new["text"],
                                "dates": old["dates"] + new["dates"],
                            }
                data["source_receipts"] = receipts
                try:
                    data["facts"], data["rejections"] = validated(
                        query, obj, step, self.clock(), receipts
                    )
                    data["status"] = "ok" if data["facts"] else "no_verified_facts"
                except (ValueError, TypeError, KeyError, OverflowError) as exc:
                    data["status"] = "invalid_response"
                    data["reason"] = str(exc)
        if stop:
            self.stop = stop
            data.update(status=stop, error=error)
            if before_requests == self.budget.requests:
                with self.cache.db:
                    self.cache.db.execute(
                        "DELETE FROM searches WHERE query=? AND started=? AND captured IS NULL",
                        (sha(query), stamp(started)),
                    )
                return data
        captured = self.clock()
        data["captured_utc"] = stamp(captured)
        if captured >= kickoff:
            data.update(status="kickoff_passed", facts=[])
        self.cache.complete(query, started, captured, data)
        return data
