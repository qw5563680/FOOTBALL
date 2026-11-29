"""Pre-prediction evidence only. No model outputs or odds go into a search request."""

import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests

from zucai.prematch.schema import (
    CONTEXT,
    METRICS,
    NOTE_TOPICS,
    PLAYER_STATES,
    SIDES,
    apif_attribution,
    cell,
    competition_label,
    encoded,
    formal,
    numeric,
    senior_club,
    sha,
    stamp,
)
from zucai.sources.apif_stats import STAT_TYPES, instant
from zucai.web_research import CostBudget, _used_web_tools
from zucai.web_research_identity_evidence import _kickoff
from zucai.web_research_provider import (
    DeepSeek,
    ProviderError,
    Step,
    _error_detail,
    _json,
    _reserve,
    _response_object,
)
from zucai.web_research_validation import _citation_url

FETCH_URL = "https://api.deepseek.com/v1/tools/fetch"
FETCH_USD = Decimal("0.00075")  # Standalone Fetch is billed per successful page, unlike chat tools.

SEARCH = """联网搜索并打开原始出处，只采集足球事实。不要预测、引用赔率或推荐。
核对实际比赛双方、联赛、开球时刻及主客身份；同名队或不符时留空。仅采用在查询时已发表的
官方或可靠专业比赛中心资料。不得用其他赛季/双方历史交锋页、新闻推算数值或把缺失写成零。
每条给原网页 URL、含时区的实际发布时间 published_utc、可在来源核对的 quote 原文（研究正文中保留）。
返回一个 JSON 对象。identity 是本次查询的比赛，字段为 match_id、league、home、away、kickoff_utc。
match_id 是请求中的内部编号，逐字回填，不用网站编号代替。核对联赛、主客队、含时区开球时刻；
相符时使用请求中的标准名，网页原名和证明写在 facts 中。发现实际身份不同就留空，不要改成请求值。
recent 的 identity 指请求的目标比赛，每场历史比赛的身份分别填入 facts；
stats 的 identity 指本次查询的那场已完赛比赛。
facts 为数组。每条证据都要用联网工具引用原 URL。不可核实的留空。
kind=context：搜双方伤停、停赛资格、首发与预计轮换、场地。每条含 key、side、value（数值）、
complete=true、
url、published_utc、quote。人数须有完整名单或来源明确的合计。单个球员的公告单列 key=player，
side、player（原文姓名）、state（out/suspended/doubtful/ineligible/eligible/confirmed_start/
expected_start/expected_rotation）、
position（GK/DF/MF/FW，可空）、url、published_utc、quote。确认首发须官宣。
正式首发与预计首发、预计轮换分开记录。状态不在球员引文同一行时，另抄含状态的原文标题 status_quote。
多条来源有冲突须分别保留。
同一网站原文确实明确更正其更早发布的同一场资料时，才给 supersedes_url 和 correction_quote。
后者逐字引述更正句并含旧链接。仅发布时间较晚不算更正。
同时查战术对位、换帅、场地、旅程、前后十日赛程和资格。可核实但不宜量化的消息以 key=note、
side、topic（tactics/venue/travel/schedule/coach/eligibility/lineup）和原文证据保留。
kind=stats：查询指定已完赛比赛 90 分钟（不含加时）双方全部所列指标，包括半场角球。每条含 key、period
（90 或 first_half）、home、away（数值）、provider（底层数据商，不明为空）、
url、published_utc、quote。
两侧用原页明确的主客顺序。只找到一侧时另一侧填 null，并抄录写明哪一方的原句。
上半场角球必须在 quote 原文中明确标为上半场。
quote 应逐字包含该指标名和原始数值，不能把其他字段的同值写成所查指标。
保留字段定义，不能以其他对抗或抢断口径代替。xG 必须知道模型提供方。百分比填0到100。
伤停、阵容和各项技术统计均给 fixture_quote、league、league_quote、kickoff_quote，
来源两队名与项目原名不同时另给来源原名 source_home、source_away。
用原页的一段同场材料证明主客顺序、赛事和开球时间。仅有球队新闻、赛季名、对阵关键词不够。
日期明确标注 UTC 或北京时间也可用于这类证据；没有时区的日期不可猜测。
kind=recent：只查 subject 队在 scope 指定赛事的最近10场有效的一线队正式比赛。
每场给 home、away、league、kickoff_utc、goals、half、venue、period=90、senior=true、
finished=true、url、published_utc、quote。不含杯赛或其他赛事、热身赛、梯队、未完赛场次。
最近比赛和 kind=stats 的可选 key=fixture_detail 均须给同场来源的以下证据：
quote 逐字引述按主客顺序写明双方的行，home/away 与该行一致；
league 给来源实际赛事名，league_quote 抄全赛事标题或单元格；
同名联赛如 Serie A 还需抄同一段的国家字段 country_quote，与 scope.country 对照；
kickoff_quote 抄同场开球字段及带时区的时刻；goals_quote 抄常规时间主客比分与时段标签；
half_quote 抄上半场主客比分与时段标签；venue_quote 抄明确为主队主场、客队主场或中立的场地性质。
无来源的字段留 null；recent 必须有可核实的常规时间比分，fixture_detail 至少有一项比分或场地证据。
各 *_quote 必须是逐字的整行或表格单元格。赛事名不自行翻译、归并或缩短。
勿将加时、点球比分当作常规比分。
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

    def fetch_page(self, url):
        """Fetch Markdown directly from the provider; Chat Completions returns metadata."""
        if not _source_url(url):
            raise ProviderError("source_url_unusable")
        try:
            with requests.post(
                FETCH_URL,
                headers={"Authorization": f"Bearer {self._key}"},
                json={"url": url},
                timeout=(5, 30),
                allow_redirects=False,
                stream=True,
            ) as response:
                if response.status_code != 200:
                    raise ProviderError(
                        "http", response.status_code, detail=_error_detail(response, self._key)
                    )
                data, canonical = _response_object(response)
        except requests.Timeout:
            raise ProviderError("timeout") from None
        except requests.RequestException:
            raise ProviderError("transport") from None
        if _json(self._key)[1:-1].encode("ascii") in canonical:
            raise ProviderError("secret_echo")
        content = data.get("content")
        if not isinstance(content, str) or not isinstance(data.get("title"), str):
            raise ProviderError("invalid_fetch_response")
        return Step(content, [], {}, 0, FETCH_USD if content.strip() else Decimal(0), {})


def _source_url(url):
    if not isinstance(url, str) or not 1 <= len(url) <= 8192:
        return False
    try:
        parts = urlsplit(url)
        return parts.scheme == "https" and bool(parts.hostname) and parts.username is None
    except ValueError:
        return False


def _sources(call):
    """Separate search metadata from a successful read of the same page."""
    if not isinstance(call, dict) or call.get("status") != "completed":
        return
    page = call.get("page")
    action = call.get("action")
    if isinstance(page, dict) and isinstance(action, dict) and action.get("url") == page.get("url"):
        yield page, True
    sources = call.get("sources")
    if isinstance(sources, list):
        for source in sources:
            if isinstance(source, dict):
                yield source, False


def _receipts(step):
    """Chat metadata identifies a URL and possibly its time, but supplies no original text."""
    result = defaultdict(lambda: {"opened": False, "text": [], "dates": []})
    choices = step.raw.get("choices") or []
    calls = choices[0].get("message", {}).get("server_tool_calls", []) if choices else []
    for group in calls if isinstance(calls, list) else ():
        if not isinstance(group, dict) or not isinstance(group.get("calls"), list):
            continue
        for call in group["calls"]:
            for source, opened in _sources(call):
                if not _source_url(source.get("url")):
                    continue
                record = result[source["url"]]
                record["opened"] |= opened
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
        if _source_url(value):
            items.add(value)
    return items


def _scores(value):
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(type(g) is int and 0 <= g < 100 for g in value)
    )


def _stat_quote(row, teams):
    quote = competition_label(row["quote"])
    if row["key"] == "first_half_corners" and not re.search(
        r"\b(?:first[- ]half|1st[- ]half|half[- ]time|ht)\b|上半场|半场角球", quote
    ):
        raise ValueError("stat_period_unverified")
    values = [
        float(number.replace(",", ""))
        for number in re.findall(
            r"(?<![\w.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:[.]\d+)?(?![\w.,])", quote
        )
    ]
    measured = [side for side in SIDES if row.get(side) is not None]
    if values != [row[s] for s in measured]:
        raise ValueError("value_not_in_source_quote")
    locations = {
        side: re.search(
            r"(?<!\w)(?:"
            + re.escape(competition_label(teams[side]))
            + r"|"
            + side
            + (r"|主队|主方" if side == "home" else r"|客队|客方")
            + r")(?!\w)",
            quote,
        )
        for side in SIDES
    }
    named = sorted(
        (side for side in SIDES if locations[side]), key=lambda side: locations[side].start()
    )
    if (len(measured) == 1 or named) and named != measured:
        raise ValueError("stat_side_unverified")
    key = "corners" if row["key"] == "first_half_corners" else row["key"]
    names = {key.replace("_", " "), METRICS[key].split("（", 1)[0]}
    names.update(name for name, (metric, _) in STAT_TYPES.items() if metric == key)
    if key == "expected_goals":
        names.add("xg")
    names = {competition_label(name) for name in names}
    labels = re.split(r"[:|]", quote)
    qualifiers = {
        "home",
        "away",
        "主队",
        "客队",
        "主方",
        "客方",
        "full time",
        "90 minutes",
        "全场",
        "上半场",
        "first half",
        "first-half",
        "1st half",
        "1st-half",
        "half time",
        "half-time",
        "ht",
        *(competition_label(name) for name in teams.values()),
    }
    prefix = re.compile(r"^(?:" + "|".join(re.escape(v) for v in sorted(qualifiers)) + r")\s+")
    normalized = set()
    for label in labels:
        label = label.strip(" #")
        while match := prefix.match(label):
            label = label[match.end() :]
        normalized.add(label)
    if not names & normalized:
        raise ValueError("stat_metric_unverified")


_VERSUS = r"\s+(?:vs?\.?|对阵|对)\s+"
_HEADING = re.compile(r"^(#{1,6})\s+")
_BEIJING = ZoneInfo("Asia/Shanghai")


def _line_fields(line):
    return {field.strip() for field in (line, *line.split("|")) if field.strip()}


def _fixture_sections(receipt, anchor):
    """Find evidence under an original fixture heading, before the next fixture or peer section."""
    for text in receipt["text"]:
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if anchor not in _line_fields(line):
                continue
            heading = _HEADING.match(line.strip())
            size = len(heading[1]) if heading else 6
            fields = _line_fields(line)
            # A competition heading can immediately precede the fixture title.
            previous = next((val for val in reversed(lines[max(i - 4, 0) : i]) if val.strip()), "")
            if not re.search(_VERSUS, competition_label(previous)):
                fields.update(_line_fields(previous))
            for following in lines[i + 1 : i + 31]:
                section = _HEADING.match(following.strip())
                if (section and len(section[1]) <= size) or re.search(
                    _VERSUS, competition_label(following)
                ):
                    break
                fields.update(_line_fields(following))
            yield fields


def _field_quote(row, key, fields):
    quote = row.get(key + "_quote")
    return competition_label(quote) if isinstance(quote, str) and quote in fields else None


def _after_label(text, labels, *, allow_no_label=False):
    if text is None:
        return ""
    text = re.sub(r"^#{1,6}\s+", "", text)
    label, separator, value = text.partition(":")
    if separator and label.strip() in labels:
        return value.strip()
    return text if allow_no_label else ""


def _printed_timestamp(raw):
    if re.search(r"\s(?:jst|cet|cest)$", raw):
        local_offsets = {"jst": "+09:00", "cet": "+01:00", "cest": "+02:00"}
        text, zone = raw.rsplit(maxsplit=1)
        raw = f"{text}{local_offsets[zone]}"
    parsed = _kickoff(raw)
    return parsed[1] if parsed else None


def _printed_publications(text):
    labels = {
        "published",
        "published at",
        "first published",
        "datepublished",
        "发布时间",
        "首次发布",
    }
    return sorted(
        {
            stamp
            for line in text.splitlines()
            for field in _line_fields(line)
            if (stamp := _printed_timestamp(_after_label(competition_label(field), labels)))
        }
    )


def recent_in_scope(row, scope):
    return bool(
        scope and row.get("league") == scope["league"] and row.get("competition_id") == scope["id"]
    )


def _team_aliases(query):
    candidates = defaultdict(set)
    for canonical, aliases in query.get("team_names", {}).items():
        for alias in (canonical, *aliases):
            if senior_club(alias):
                candidates[competition_label(alias)].add(canonical)
    for side in SIDES:
        canonical = query["identity"][side]
        candidates[competition_label(canonical)].add(canonical)
    return candidates


def _source_teams(query, teams):
    if "team_names" not in query:
        return teams
    candidates = _team_aliases(query)
    resolved = {}
    for side, source in teams.items():
        choices = candidates[competition_label(source)]
        if len(choices) != 1:
            raise ValueError("fixture_team_alias_unverified")
        resolved[side] = next(iter(choices))
    if resolved["home"] == resolved["away"]:
        raise ValueError("fixture_teams_unverified")
    return resolved


def _source_time(line, kickoff, *, exact):
    labels = {"kickoff", "kick-off", "kickoff time", "开球", "开球时间"}
    raw = _after_label(line, labels)
    # Reuse T70's extraction of source-printed offsets, UTC and Beijing timestamps.
    if observed := _printed_timestamp(raw):
        return kickoff == observed
    for zone, clocks in (
        (UTC, {"utc"}),
        (_BEIJING, {"beijing", "北京时间", "bjt"}),
    ):
        names = {"kickoff", "kick-off", "kickoff time", "开球", "开球时间"}
        if not exact:
            names.update(("date", "日期", "比赛日期"))
        clock_labels = {
            f"{name}{sep}{clock}{end}"
            for name in names
            for clock in clocks
            for sep, end in ((" ", ""), (" (", ")"), ("(", ")"))
        }
        value = _after_label(line, clock_labels)
        if not value:
            continue
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            for pattern in ("%d %B %Y", "%B %d, %Y"):
                try:
                    parsed = datetime.strptime(value, pattern)
                    break
                except ValueError:
                    pass
            else:
                continue
        if re.search(r"\d{1,2}:\d{2}", value):
            when = parsed if parsed.tzinfo else parsed.replace(tzinfo=zone)
            return when.utcoffset() == when.astimezone(zone).utcoffset() and stamp(when) == kickoff
        if not exact:
            return parsed.date() == instant(kickoff).astimezone(zone).date()
    return False


def _fixture_witness(query, row, receipt, teams, kickoff, *, exact):
    scope = query.get("scope")
    anchor = row.get("quote" if exact else "fixture_quote")
    if (
        not isinstance(anchor, str)
        or any(not senior_club(name) for name in teams.values())
        or teams["home"] == teams["away"]
        or not re.fullmatch(
            re.escape(competition_label(teams["home"]))
            + _VERSUS
            + re.escape(competition_label(teams["away"])),
            _HEADING.sub("", competition_label(anchor)),
        )
    ):
        raise ValueError("fixture_teams_unverified")
    sections = list(_fixture_sections(receipt, anchor))
    if not sections:
        raise ValueError("fixture_teams_unverified")
    candidates = [fields for fields in sections if row.get("league_quote") in fields]
    fields = next((f for f in candidates if row.get("kickoff_quote") in f), None)
    source_league = _after_label(
        _field_quote(row, "league", candidates[0]) if candidates else None,
        {"competition", "league", "赛事", "联赛"},
        allow_no_label=True,
    )
    known = scope and source_league in {competition_label(name) for name in scope["names"]}
    if not known and scope and fields and scope.get("country"):
        country = _after_label(
            _field_quote(row, "country", fields), {"country", "国家"}, allow_no_label=True
        )
        known = country == competition_label(scope["country"]) and source_league in {
            competition_label(name) for name in scope.get("qualified_names", ())
        }
    if (
        not scope
        or not isinstance(row.get("league"), str)
        or not formal(row["league"])
        or source_league != competition_label(row["league"])
        or not known
    ):
        raise ValueError("competition_unverified")
    if fields is None:
        raise ValueError("fixture_kickoff_unverified")
    if not _source_time(_field_quote(row, "kickoff", fields), kickoff, exact=exact):
        raise ValueError("fixture_kickoff_unverified")
    return fields, _source_teams(query, teams)


def _fixture_detail(query, row, receipt):
    kickoff = stamp(row.get("kickoff_utc"))
    teams = {side: row.get(side) for side in SIDES}
    fields, teams = _fixture_witness(query, row, receipt, teams, kickoff, exact=True)
    scope = query["scope"]
    target = query["identity"]
    if query["kind"] == "stats" and (
        kickoff != target["kickoff_utc"] or any(teams[s] != target[s] for s in SIDES)
    ):
        raise ValueError("fixture_detail_identity_mismatch")
    result = dict(league=scope["league"], competition_id=scope["id"], kickoff_utc=kickoff, **teams)
    if _field_quote(row, "country", fields):
        result["country_quote"] = row["country_quote"]
    labels = {
        "goals": {"full time", "regular time", "90 minutes", "ft", "常规时间", "全场"},
        "half": {"half time", "half-time", "first half", "ht", "半场", "上半场"},
    }
    for key, options in labels.items():
        score = row.get(key)
        if score is not None:
            raw = _after_label(_field_quote(row, key, fields), options)
            pair = re.fullmatch(r"(\d{1,2})\s*[-:–—]\s*(\d{1,2})", raw)
            if not _scores(score) or not pair or list(map(int, pair.groups())) != score:
                raise ValueError(f"fixture_{key}_unverified")
            result[key + "_quote"] = row[key + "_quote"]
        result[key] = score
    if (
        result["goals"]
        and result["half"]
        and any(h > g for h, g in zip(result["half"], result["goals"], strict=True))
    ):
        raise ValueError("fixture_half_exceeds_regular_time")
    venue = row.get("venue")
    if venue is not None:
        raw = _after_label(_field_quote(row, "venue", fields), {"venue", "场地", "场地性质"})
        venues = {
            "home": {"home", "home ground", "主队主场", "主场"},
            "away": {"away", "away ground", "客队主场"},
            "neutral": {"neutral", "neutral venue", "中立", "中立场"},
        }
        if not isinstance(venue, str) or raw not in venues.get(venue, ()):
            raise ValueError("fixture_venue_unverified")
        result["venue_quote"] = row["venue_quote"]
    return dict(
        result, venue=venue, league_quote=row["league_quote"], kickoff_quote=row["kickoff_quote"]
    )


def _correction(row, fields):
    earlier = row.get("supersedes_url")
    quote = row.get("correction_quote")
    if (
        _source_url(earlier)
        and earlier != row["url"]
        and urlsplit(earlier).hostname == urlsplit(row["url"]).hostname
        and isinstance(quote, str)
        and quote in fields
        and earlier in re.findall(r"https://[^\s<>()\[\]]+", quote)
        and re.search(r"更正|修订|\bcorrection\b|\bupdate to\b", quote, re.I)
    ):
        return {"supersedes_url": earlier, "correction_quote": quote}
    return {}


def _player_status(row, fields):
    state = row["state"]
    if state not in {"confirmed_start", "expected_start", "expected_rotation"}:
        return {}
    raw = row.get("status_quote", row["quote"])
    if not isinstance(raw, str) or raw not in fields:
        raise ValueError("player_status_unverified")
    text = competition_label(raw)
    expected = re.search(
        r"\b(?:expected|predicted|projected|possible|unconfirmed|not confirmed)\b"
        r"|预计|预测|可能|未官宣",
        text,
    )
    rotation = re.search(r"\b(?:rotation|rotate)\b|轮换", text)
    lineup = re.search(r"\b(?:line[- ]?up|starting xi|starter)\b|首发|先発", text)
    official = re.search(r"\b(?:confirmed|official|announced)\b|官宣|公布|発表", text)
    if not {
        "confirmed_start": lineup and official and not expected,
        "expected_start": lineup and expected,
        "expected_rotation": rotation and expected,
    }[state]:
        raise ValueError("player_status_unverified")
    return {"status_quote": raw}


def _identity_error(query, observed):
    """Only normalize registered names and equivalent instants. Never infer missing fields."""
    target = query["identity"]
    if not isinstance(observed, dict):
        return "identity_mismatch:missing_identity"
    mismatches = []
    if observed.get("match_id") != target["match_id"]:
        mismatches.append("match_id")
    scope = query.get("scope") or {}
    leagues = {target["league"]}
    if scope.get("league") == target["league"]:
        leagues.update(scope.get("names", []))  # excludes ambiguous, country-qualified aliases
    league = observed.get("league")
    if not isinstance(league, str) or competition_label(league) not in {
        competition_label(name) for name in leagues
    }:
        mismatches.append("league")
    aliases = _team_aliases(query)
    for side in SIDES:
        name = observed.get(side)
        if not senior_club(name) or aliases[competition_label(name)] != {target[side]}:
            mismatches.append(side)
    try:
        same_time = stamp(observed.get("kickoff_utc")) == target["kickoff_utc"]
    except (ValueError, TypeError, OverflowError):
        same_time = False
    if not same_time:
        mismatches.append("kickoff_utc")
    return "identity_mismatch:" + ",".join(mismatches) if mismatches else None


def validated(query, obj, step, captured, receipts=None):
    if problem := _identity_error(query, (obj or {}).get("identity")):
        raise ValueError(problem)
    rows, rejected = [], []
    receipts = _receipts(step) if receipts is None else receipts
    urls = _urls(step.citations) | set(receipts)
    # JSON allows escaped Unicode (and slashes). Compare decoded quotes only from
    # the original research response; a second-stage extraction cannot supply evidence.
    research = _object(step.text) or {}
    original_quotes = {
        row["quote"]
        for row in research.get("facts", [])[:128]
        if isinstance(row, dict) and isinstance(row.get("quote"), str)
    }
    for row in obj["facts"][:128]:
        try:
            if not isinstance(row, dict) or row.get("url") not in urls:
                raise ValueError("missing_provider_citation")
            published = instant(row.get("published_utc"))
            if published > captured:
                raise ValueError("publication_after_capture")
            quote = row.get("quote")
            if (
                not isinstance(quote, str)
                or not quote.strip()
                or (
                    quote not in original_quotes
                    and quote not in step.text
                    and _json(quote)[1:-1] not in step.text
                )
            ):
                raise ValueError("missing_evidence_quote")
            receipt = receipts.get(row["url"], {})
            if not receipt.get("opened"):
                raise ValueError("source_page_not_opened")
            if not receipt.get("text"):
                raise ValueError("source_text_unavailable")
            if not any(quote in excerpt for excerpt in receipt["text"]):
                raise ValueError("quote_not_in_source_receipt")
            if set(receipt["dates"]) != {stamp(published)}:
                raise ValueError("publication_time_not_in_source_receipt")
            # Do not accept a generated value beside a genuine, unrelated quotation.
            if query["kind"] == "context" and type(row.get("value")) in (int, float):
                quoted_numbers = {float(v) for v in re.findall(r"\d+(?:[.]\d+)?", quote)}
                if row["value"] not in quoted_numbers:
                    raise ValueError("value_not_in_source_quote")
            if query["kind"] == "stats" and published < instant(query["identity"]["kickoff_utc"]):
                raise ValueError("statistics_published_before_historical_match")
            source = {
                "url": row["url"],
                "published_utc": stamp(published),
                "quote": quote,
                "captured_utc": stamp(captured),
            }
            if receipt.get("body_sha256"):
                source.update(
                    source_method="deepseek_fetch",
                    source_sha256=receipt["body_sha256"],
                    source_fetched_utc=receipt["fetched_utc"],
                )
            key = row.get("key")
            if query["kind"] == "context" or (query["kind"] == "stats" and key != "fixture_detail"):
                target_teams = {side: query["identity"][side] for side in SIDES}
                teams = {side: row.get("source_" + side, target_teams[side]) for side in SIDES}
                fields, resolved = _fixture_witness(
                    query, row, receipt, teams, query["identity"]["kickoff_utc"], exact=False
                )
                if resolved != target_teams:
                    raise ValueError("fixture_detail_identity_mismatch")
                if quote not in fields:
                    raise ValueError("fact_outside_fixture_witness")
                source.update(
                    fixture_quote=row["fixture_quote"],
                    league_quote=row["league_quote"],
                    kickoff_quote=row["kickoff_quote"],
                )
                if _field_quote(row, "country", fields):
                    source["country_quote"] = row["country_quote"]
                if query["kind"] == "context":
                    source.update(_correction(row, fields))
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
                    or state not in PLAYER_STATES
                ):
                    raise ValueError("unverified_player")
                source.update(_player_status(row, fields))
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
            elif query["kind"] == "stats" and key == "fixture_detail":
                detail = _fixture_detail(query, row, receipt)
                if not any(detail[k] is not None for k in ("goals", "half", "venue")):
                    raise ValueError("fixture_details_unavailable")
                if "missing_fields" in query:
                    requested = {f["key"] for f in query["missing_fields"] if f["side"] == "match"}
                    for field in ("goals", "half", "venue"):
                        if field not in requested:
                            detail[field] = None
                            detail.pop(field + "_quote", None)
                    if not any(detail.get(field) is not None for field in requested):
                        raise ValueError("no_requested_fixture_field")
                rows.append(dict(key=key, **detail, **source))
            elif query["kind"] == "stats":
                period = "first_half" if key == "first_half_corners" else "90"
                provider = row.get("provider") or urlsplit(row["url"]).hostname
                if (
                    key not in METRICS
                    or str(row.get("period")) != period
                    or not isinstance(provider, str)
                    or not provider.strip()
                    or (key in {"expected_goals", "non_penalty_xg"} and not row.get("provider"))
                    or not any(row.get(s) is not None for s in SIDES)
                    or not all(row.get(s) is None or numeric(key, row[s]) for s in SIDES)
                ):
                    raise ValueError("stat_definition_or_period")
                _stat_quote(row, teams)
                values = {s: row.get(s) for s in SIDES}
                provider = provider.strip().lower()
                if "missing_fields" in query:
                    if provider in {"api-football", "api-sports", "api football", "api sports"}:
                        provider = "apif"
                    # Verify the full printed pair before keeping only the required cells.
                    wanted = {
                        f["side"]
                        for f in query["missing_fields"]
                        if f["key"] == key and f.get("provider") == provider
                    }
                    if not any(values[s] is not None for s in SIDES if s in wanted):
                        raise ValueError("stat_outside_requested_fields_or_provider")
                    if provider == "apif" and not any(
                        apif_attribution(row["url"], body) for body in receipt["text"]
                    ):
                        raise ValueError("stat_provider_not_in_source")
                    values = {s: values[s] if s in wanted else None for s in SIDES}
                rows.append(
                    {
                        "key": key,
                        "provider": provider,
                        "period": period,
                        **values,
                        **source,
                    }
                )
            else:
                detail = _fixture_detail(query, row, receipt)
                kickoff = instant(detail["kickoff_utc"])
                if (
                    str(row.get("period")) != "90"
                    or row.get("senior") is not True
                    or row.get("finished") is not True
                    or query["subject"] not in (detail["home"], detail["away"])
                    or not kickoff < published <= captured
                    or not _scores(row.get("goals"))
                ):
                    raise ValueError("unverified_history")
                identity = {k: detail[k] for k in ("league", "home", "away", "kickoff_utc")}
                rows.append(
                    {
                        **detail,
                        "match_id": "web:" + sha(identity)[:24],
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
            {key: value for key, value in query.items() if key != "team_names"},
            fields=CONTEXT
            if query["kind"] == "context"
            else METRICS
            if query["kind"] == "stats"
            else {},
            requested_utc=stamp(started),
        )
        if query.get("team_names"):
            prompt["identity_aliases"] = {
                side: query["team_names"].get(query["identity"][side], []) for side in SIDES
            }
        if "missing_fields" in query:
            prompt["fields"] = {
                f["key"]: METRICS[f["key"]] for f in query["missing_fields"] if f["key"] in METRICS
            }
            prompt["focus"] = (
                "只检索 missing_fields 所列的这场历史比赛的缺项、主客方和数据商；"
                "goals/half 用 fixture_detail。apif 指 API-Football/API-Sports，"
                "来源原页须为其官网或明确署名由其提供数据，确认后填 provider=apif；"
                "有主客双方同一行时抄整行。没有合格数据就返回空 facts。"
            )
        before_requests = self.budget.requests
        step, stop, error = self.budget.request(
            self.provider.research_reserve(SEARCH, prompt),
            lambda: self.provider.research(SEARCH, prompt),
            web_research=True,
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
            if obj is not None and (problem := _identity_error(query, obj.get("identity"))):
                # Reject the wrong fixture before paying to fetch pages.
                data.update(status="invalid_response", reason=problem)
                obj = None
            if obj is not None and not stop:
                receipts = _receipts(step)
                to_read = sorted(
                    {
                        r["url"]
                        for r in obj["facts"][:128]
                        if isinstance(r, dict)
                        and isinstance(r.get("url"), str)
                        and r["url"] in receipts
                        and not receipts[r["url"]]["text"]
                    }
                )[:10]
                for url in to_read:
                    if self.clock() >= kickoff:
                        break
                    page, stop, error = self.budget.request(
                        FETCH_USD, lambda url=url: self.provider.fetch_page(url)
                    )
                    if stop:
                        if stop == "provider_failed" and error.get("http_status") in (403, 404):
                            receipts[url]["fetch_error"] = error
                            stop, error = None, None
                            continue
                        break
                    if page and page.text.strip():
                        publication_times = _printed_publications(page.text)
                        receipt = receipts[url]
                        receipts[url].update(
                            opened=True,
                            text=[page.text],
                            fetched_utc=stamp(self.clock()),
                            body_sha256=hashlib.sha256(page.text.encode()).hexdigest(),
                            original_dates=publication_times,
                            dates=sorted(set(receipt["dates"] + publication_times)),
                        )
                try:
                    data["facts"], data["rejections"] = validated(
                        query, obj, step, self.clock(), receipts
                    )
                    data["status"] = "ok" if data["facts"] else "no_verified_facts"
                except (ValueError, TypeError, KeyError, OverflowError) as exc:
                    data["status"] = "invalid_response"
                    data["reason"] = str(exc)
                data["source_receipts"] = receipts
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
