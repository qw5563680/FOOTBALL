"""Parse DeepSeek's search-only pre-match facts and bind their source evidence."""

import re
import unicodedata
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from hashlib import sha256
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from zucai.web_research_provider import Step

PROMPT_DIRECTORY = Path(__file__).resolve().parents[2] / "data" / "prompts"
PROMPT_VERSION = "v1"
# SHA256 of the exact research and repair files with a NUL separator.
_PROMPT_HASHES = {"v1": "18678f82058cd2064d9602ce85bce012a23e511182b2de5c3ed7409f457a8d75"}

_BEIJING = ZoneInfo("Asia/Shanghai")
_SIDES = {"H": "home", "A": "away"}
_PLAYER_STATUSES = {"OUT": "确定缺阵", "DOUBT": "存疑", "BACK": "复出可用"}
_REASONS = {"INJ", "SUSP", "OTHER", "UNK"}
_LINEUP_STATUSES = {"OFFICIAL", "PREDICTED"}
_LINE_BREAKS = "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"
_SOURCE_MARKER = re.compile(r"\[(S[0-9]+)\]")
_TRAILING_MARKERS = re.compile(r"(?:[ \t]*\[S[0-9]+\])+$")
_MARKET_TERMS = re.compile(
    r"赔率|賠率|盘口|盤口|水位|胜率|勝率|概率|機率|几率|賠付|赔付|投注|下注|串关|串關"
    r"|让球|讓球|大小球|欧赔|歐賠|亚盘|亞盤|足彩推荐|竞彩推荐|競彩推薦|\d\s*[%٪]"
    r"|(?:主[胜勝]|客[胜勝]|平局)\s*[:=]?\s*\(?\s*\d+\.\d+"
    r"|\b(?:home|away)\s+(?:team\s+)?(?:to\s+)?(?:win|victory)\s*"
    r"(?:(?:at\b|[:=])\s*)?\(?\s*\d+\.\d+"
    r"|\b(?:odds|bookmakers?|sportsbooks?|money\s?lines?|handicaps?|wager(?:s|ing)?|"
    r"bets?|betting|parlays?|probabilit(?:y|ies)|likelihood|win\s+rate|percent(?:age)?|"
    r"point\s+spread|over\s*/\s*under)\b",
    re.IGNORECASE | re.ASCII,
)
_OUTCOME_TERMS = re.compile(
    r"(?:预测|預測|预计|預計|预估|預估|看好|倾向|傾向|有望|将|將)[^。.!?！？,，;；]{0,32}"
    r"(?:比分|赛果|賽果|结果|結果|主胜|主勝|客胜|客勝|获胜|獲勝|取胜|取勝|"
    r"赢球|贏球|打平|平局|战平|戰平|拿下|全取三分|战胜|戰勝|击败|擊敗)"
    r"|胜负判断|勝負判斷|比分预测|比分預測|赛果预测|賽果預測"
    r"|\b(?:score\s+(?:prediction|forecast|pick)|match\s+(?:prediction|forecast|pick)|"
    r"predictions?|predicts?(?:\s+(?:a|the))?\s+(?:win|draw|score|result|victory)|"
    r"(?:will|should|to)\s+(?:win|beat|draw|prevail)|"
    r"(?:expected|favou?red|likely|tipped)\s+to\s+(?:win|beat|draw|prevail))\b"
    r"|\b(?:final|correct)\s+score\s*[:：]",
    re.IGNORECASE | re.ASCII,
)
_LINEUP_PROJECTION = re.compile(
    r"\b(?:predicted\s+(?:starting\s+)?line[- ]?ups?|(?:starting\s+)?line[- ]?up\s+predictions?)\b",
    re.IGNORECASE,
)


@dataclass
class _Source:
    url: str
    texts: list[str]
    published: date | None


def load_prompts() -> tuple[str, str, str, str]:
    """Load both approved prompt stages before the caller sends any request."""
    try:
        research, repair = (
            (PROMPT_DIRECTORY / f"web_facts_{phase}_{PROMPT_VERSION}.md").read_bytes()
            for phase in ("research", "repair")
        )
        digest = sha256(research + b"\0" + repair).hexdigest()
        if digest == _PROMPT_HASHES.get(PROMPT_VERSION):
            return PROMPT_VERSION, digest, research.decode("utf-8"), repair.decode("utf-8")
    except (OSError, UnicodeError):
        pass
    raise ValueError("prompt_version_mismatch")


def _array(value):
    return value if isinstance(value, list) else ()


def _url(value):
    if not isinstance(value, str) or any(
        char.isspace() or ord(char) <= 32 or char in '<>\\"' for char in value
    ):
        return None
    try:
        parts = urlsplit(value)
        if (
            parts.scheme in {"http", "https"}
            and parts.hostname
            and parts.username is None
            and parts.port != 0
        ):
            return value
    except ValueError:
        pass
    return None


def _published_date(value):
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        pass
    try:
        timestamp = datetime.fromisoformat(value)
        if timestamp.utcoffset() is not None:
            # In archived searches the day is encoded at midnight Beijing time.
            return timestamp.astimezone(_BEIJING).date()
    except (ValueError, OverflowError):
        pass
    return None


def _search_sources(step):
    sources = {}
    choices = _array(step.raw.get("choices"))
    if not choices or not isinstance(choices[0], dict):
        return sources
    message = choices[0].get("message")
    if not isinstance(message, dict):
        return sources
    for tool_step in _array(message.get("server_tool_calls")):
        if not isinstance(tool_step, dict):
            continue
        for call in _array(tool_step.get("calls")):
            if not isinstance(call, dict) or call.get("type") != "deepseek_web_search":
                continue
            for item in _array(call.get("sources")):
                if not isinstance(item, dict) or not (url := _url(item.get("url"))):
                    continue
                record = sources.setdefault(url, _Source(url, [], None))
                for key in ("title", "snippet"):
                    if isinstance(value := item.get(key), str) and value not in record.texts:
                        record.texts.append(value)
                record.published = record.published or _published_date(item.get("published_at"))
    return sources


def _annotation_ends(step):
    annotations = defaultdict(list)
    for item in step.citations:
        if not isinstance(item, dict) or item.get("type") != "url_citation":
            continue
        citation = item.get("url_citation")
        if not isinstance(citation, dict):
            continue
        start, end = citation.get("start_index"), citation.get("end_index")
        if (
            type(start) is int
            and type(end) is int
            and 0 <= start < end <= len(step.text)
            and (url := _url(citation.get("url")))
        ):
            annotations[end].append(url)
    return annotations


def _source_markers(sources, annotations):
    # Use original search-result order after deduplication. Annotation-only URLs
    # can be archived directly, but have no returned source number for repair.
    markers = {url: f"S{n}" for n, url in enumerate(sources, 1)}
    return {markers[url]: url for urls in annotations.values() for url in urls if url in markers}


def annotated_report(research: Step) -> str:
    """Insert program-assigned source numbers into the original Unicode text."""
    annotations = _annotation_ends(research)
    markers = {
        url: marker
        for marker, url in _source_markers(_search_sources(research), annotations).items()
    }
    # Escape pre-existing lookalikes without changing the provider's character offsets.
    text = _SOURCE_MARKER.sub(lambda match: f"［{match[1]}］", research.text)
    previous = 0
    pieces = []
    for end, urls in sorted(annotations.items()):
        pieces.append(text[previous:end])
        pieces.extend(f"[{markers[url]}]" for url in dict.fromkeys(urls) if url in markers)
        previous = end
    pieces.append(text[previous:])
    return "".join(pieces)


def _latin_word(char):
    return bool(
        char.isdigit()
        or unicodedata.name(char, "").startswith("LATIN")
        or unicodedata.combining(char)
    )


def _name_matches(name, text):
    # Preserve case, accents and punctuation. Guard Latin tokens against
    # matching the beginning of a different name (e.g. Hunt in Hunter).
    left, right = _latin_word(name[0]), _latin_word(name[-1])
    for match in re.finditer(re.escape(name), text):
        if left and match.start() > 0 and _latin_word(text[match.start() - 1]):
            continue
        if right and match.end() < len(text) and _latin_word(text[match.end()]):
            continue
        yield match


def _both_teams(text, home_names, away_names):
    # A single occurrence cannot supply two team names when one is a substring
    # of the other. A spelling shared by both lists cannot distinguish them.
    homes = [(name, match.span()) for name in home_names for match in _name_matches(name, text)]
    for away in away_names:
        for match in _name_matches(away, text):
            if any(
                home != away and (stop <= match.start() or match.end() <= start)
                for home, (start, stop) in homes
            ):
                return True
    return False


def _bare_lines(text, truncated):
    parts = text.splitlines(keepends=True)
    start = 0
    for part in parts[:-1] if truncated else parts:
        yield start, part.rstrip(_LINE_BREAKS)
        start += len(part)


def _row(line):
    fields = [field.strip() for field in line.split("|")]
    kind, side, *values = fields if len(fields) >= 2 else ("", "")
    if side not in _SIDES:
        return None
    if kind == "NOINFO" and not values:
        return kind, {"side": _SIDES[side]}
    if kind == "FACT" and len(values) == 4:
        name, status, reason, quote = values
        if name and status in _PLAYER_STATUSES and reason in _REASONS and quote:
            return kind, {
                "side": _SIDES[side],
                "player_name": name,
                "status": _PLAYER_STATUSES[status],
                "reason": reason,
                "quote": quote,
            }
    if kind == "LINEUP" and len(values) == 2 and values[0] in _LINEUP_STATUSES and values[1]:
        return kind, {"side": _SIDES[side], "status": values[0], "quote": values[1]}
    return None


def _excluded(line, kind):
    text = unicodedata.normalize("NFKC", unescape(line))
    if kind == "LINEUP":
        text = _LINEUP_PROJECTION.sub("", text)
    return bool(_MARKET_TERMS.search(text) or _OUTCOME_TERMS.search(text))


def _repair_quote(quote, markers):
    suffix = _TRAILING_MARKERS.search(quote)
    urls = (
        [markers[token] for token in _SOURCE_MARKER.findall(suffix[0]) if token in markers]
        if suffix
        else []
    )
    return _SOURCE_MARKER.sub("", quote).strip(), urls


def _source_evidence(urls, sources, earliest, latest, name):
    provenance = "annotation"
    if not urls:
        urls = [
            entry.url
            for entry in sources.values()
            if name and any(next(_name_matches(name, text), None) for text in entry.texts)
        ]
        provenance = "snippet_name" if urls else "none"
    dates = {sources[url].published for url in urls if url in sources} - {None}
    usable = [day for day in dates if day <= latest]
    return {
        "evidence": list(dict.fromkeys(urls)),
        "source_date": max(usable or dates).isoformat() if dates else None,
        "provenance": provenance,
        "freshness": "ok" if any(day >= earliest for day in usable) else "unverified",
    }


def _rows(step, sources, annotations, earliest, latest, *, markers=None):
    ends = sorted(annotations)
    player_rows = {}
    lineups = []
    found = False
    invalid = rejected = 0
    for start, line in _bare_lines(step.text, step.finish_reason == "length"):
        if not line.strip():
            continue
        parsed = _row(line)
        kind = parsed[0] if parsed else None
        if _excluded(line, kind):
            rejected += 1
            continue
        if parsed is None:
            invalid += 1
            continue
        _, row = parsed
        if kind == "NOINFO":
            found = True
            continue
        if markers is not None:
            row["quote"], urls = _repair_quote(row["quote"], markers)
            if not row["quote"]:
                invalid += 1
                continue
        else:
            # Offsets are exclusive. E-1 belongs to this line iff start < E <=
            # start + its content length. Separators belong to neither line.
            urls = [
                url
                for end in ends[bisect_right(ends, start) : bisect_right(ends, start + len(line))]
                for url in annotations[end]
            ]
        name = row.get("player_name")
        evidence = _source_evidence(urls, sources, earliest, latest, name)
        found = True
        if kind == "LINEUP":
            lineups.append({**row, **evidence})
            continue
        key = (row["side"], name, row["status"])
        player_rows[key] = _merge(player_rows.get(key), {**row, **evidence}, latest)
    return list(player_rows.values()), lineups, found, invalid, rejected


def _merge(previous, current, latest):
    if previous is None:
        return current
    priorities = {"none": 0, "snippet_name": 1, "annotation": 2}
    preferred = max(
        (previous, current),
        key=lambda row: (row["freshness"] == "ok", priorities[row["provenance"]]),
    )
    if previous["provenance"] != current["provenance"]:
        return preferred
    dates = [row["source_date"] for row in (previous, current) if row["source_date"]]
    available_dates = [day for day in dates if day <= latest.isoformat()]
    return {
        **preferred,
        "evidence": list(dict.fromkeys(previous["evidence"] + current["evidence"])),
        "source_date": max(available_dates or dates, default=None),
    }


def empty_sides(status: str) -> dict:
    return {
        side: {
            "status": f"未取得：{status}",
            "reason_code": status,
            "missing_n": None,
            "questionable_n": None,
            "records": [],
        }
        for side in _SIDES.values()
    }


def _sides(records, match_id, run_id, collected_utc):
    result = {}
    for side in _SIDES.values():
        rows = [
            {
                **row,
                "match_id": match_id,
                "run_id": run_id,
                "collected_utc": collected_utc,
                "player_id": None,
                "source": "web",
            }
            for row in records
            if row["side"] == side
        ]
        counted = [row for row in rows if row["freshness"] == "ok" and row["evidence"]]
        result[side] = {
            "status": "已列出" if counted else "来源未提及",
            "reason_code": None,
            "missing_n": sum(row["status"] == "确定缺阵" for row in counted) if counted else None,
            "questionable_n": sum(row["status"] == "存疑" for row in counted) if counted else None,
            "records": rows,
        }
    return result


def parse_facts(
    research: Step,
    material: dict,
    *,
    match_id: str,
    run_id: str,
    collected_utc: str,
    repair: Step | None = None,
) -> dict:
    """Return the per-match status, v1 records and counters for the run ledger."""
    sources = _search_sources(research)
    annotations = _annotation_ends(research)
    home, away = material["home_names"], material["away_names"]
    identity = any(
        _both_teams(text, home, away) for entry in sources.values() for text in entry.texts
    )
    kickoff_day = datetime.fromisoformat(material["kickoff_beijing"]).astimezone(_BEIJING).date()
    captured_day = datetime.fromisoformat(collected_utc).astimezone(_BEIJING).date()
    earliest, latest = kickoff_day - timedelta(days=7), min(kickoff_day, captured_day)
    records, lineups, found, invalid, rejected = _rows(
        research, sources, annotations, earliest, latest
    )
    truncated = research.finish_reason == "length"
    if not found and not truncated and identity and repair is not None:
        records, lineups, found, more_invalid, more_rejected = _rows(
            repair, sources, {}, earliest, latest, markers=_source_markers(sources, annotations)
        )
        truncated = repair.finish_reason == "length"
        invalid += more_invalid
        rejected += more_rejected

    if not identity:
        status = "identity_not_confirmed"
        records, lineups = [], []
    elif not found:
        status = "unparsed:truncated" if truncated else "unparsed:no_valid_lines"
    else:
        status = "ok" if records or lineups else "no_info"
    sides = (
        _sides(records, match_id, run_id, collected_utc)
        if status in {"ok", "no_info"}
        else empty_sides(status)
    )
    return {
        "status": status,
        "truncated": truncated,
        **sides,
        "lineups": lineups,
        "diagnostics": {
            "invalid_lines": invalid,
            "rejected_terms": rejected,
            "records": len(records),
            "no_provenance_records": sum(row["provenance"] == "none" for row in records),
        },
    }
