"""T266: ask once which handicap prices the provider offers. No price enters a database."""

import html
import json
import logging
import os
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

from zucai.cloud_apis import failure_reason
from zucai.cloud_probe import require_probe_actions
from zucai.cloud_season_pages_probe import QUOTA, RESERVE, _publish
from zucai.sources.api_football import API, ApiFootball, ApifResponseError
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.base import RawStore, _atomic_write

LOG = logging.getLogger(__name__)
# Kept with the originals in the run's artifact. The data branch never receives it.
REPORT = "state/odds_probe.json"
MAX_REQUESTS = 15
AHEAD, BEHIND = 1, (1, 3, 6, 8, 15)
HANDICAP = re.compile(r"\basian handicap\b", re.I)


class _Unrecognized(ValueError):
    """Only fixed explanations may leave the original response."""


def _rows(document, endpoint, page):
    if not isinstance(document, dict) or document.get("get") != endpoint:
        raise _Unrecognized("回答的接口名称不符")
    if document.get("errors") not in ([], {}):
        raise _Unrecognized("接口返回了错误，或缺少 errors 栏")
    rows, paging = document.get("response"), document.get("paging")
    if not isinstance(rows, list):
        raise _Unrecognized("回答中没有条目列表")
    if not isinstance(paging, dict) or type(paging.get("total")) is not int:
        raise _Unrecognized("缺少有效的总页数")
    total = paging["total"]
    if paging.get("current") != page or (
        total < page and not (total == 0 and not rows and page == 1)
    ):
        raise _Unrecognized("页码或总页数不符")
    return rows, total


def _number(value):
    if type(value) is not int or value <= 0:
        raise _Unrecognized("编号或年份无效")
    return value


def _name(value):
    if not isinstance(value, str) or not value.strip():
        raise _Unrecognized("缺少名称")
    return value.strip()


def _names(rows):
    readable = []
    for row in rows:
        try:
            readable.append((_number(row["id"]), _name(row["name"])))
        except (KeyError, TypeError, _Unrecognized):
            continue
    if rows and not readable:
        raise _Unrecognized("没有一行看得懂")
    return readable


def _date(value):
    try:
        stamp = datetime.fromisoformat(value)
    except (ValueError, TypeError):
        raise _Unrecognized("时间格式不符") from None
    if stamp.tzinfo is None:
        raise _Unrecognized("时间缺少时区")
    return stamp.astimezone(UTC).date().isoformat()


def _listed(rows):
    days = sorted(_date(row["fixture"]["date"]) for row in rows)
    return dict(
        matches=len(rows),
        leagues=len({_number(row["league"]["id"]) for row in rows}),
        first=days[0] if days else None,
        last=days[-1] if days else None,
    )


def _line(value):
    if not isinstance(value, dict):
        raise _Unrecognized("价钱栏的格式不符")
    price = value.get("odd")
    if not re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", str(price)) or not 0 < float(price) < float("inf"):
        raise _Unrecognized("价钱缺失或不是有效数字")
    label = value["value"]
    if not isinstance(label, str):
        raise _Unrecognized("盘口格式不符")
    if value.get("handicap") is not None:
        label += " " + str(value["handicap"])
    if not re.fullmatch(r"(?:Home|Away) [+-]?[0-9]+(?:[.][0-9]+)?", label, re.I):
        raise _Unrecognized("盘口写法与预想不同，请核对原件")
    return label


def _quoted(row, bet, day):
    """One match: who quotes the handicap and which lines. Prices stay in the original."""
    league, fixture = row["league"], row["fixture"]
    if _date(fixture["date"]) != day:
        raise _Unrecognized("开球日期与提问的 UTC 日期不符")
    _date(row["update"])
    lines = {}
    for book in row["bookmakers"]:
        name = _name(book["name"])
        for offer in book["bets"]:
            if _number(offer["id"]) != bet:
                continue
            labels = [_line(value) for value in offer["values"]]
            if labels:
                lines.setdefault(name, []).extend(labels)
    return dict(
        fixture=_number(fixture["id"]),
        kickoff=fixture["date"],
        league=[
            _number(league["id"]),
            _name(league["country"]),
            _name(league["name"]),
            _number(league["season"]),
        ],
        update=row["update"],
        lines=lines,
    )


class _Questions:
    """At most MAX_REQUESTS; a refusal or an unknown layout keeps its original and moves on."""

    def __init__(self, client):
        self.client, self.asked, self.stopped = client, [], None

    def ask(self, endpoint, read, **parameters):
        if self.stopped or self.client.request_count >= MAX_REQUESTS:
            return None, 0
        item = dict(endpoint=endpoint, parameters=parameters, outcome="error", reason=None)
        self.asked.append(item)
        self.client.pages.clear()
        answer, pages = None, 0
        try:
            url = f"{API}/{endpoint}" + (f"?{urlencode(parameters)}" if parameters else "")
            path = self.client._request(url, name="odds-probe", remaining_after=RESERVE)
            rows, pages = _rows(json.loads(path.read_bytes()), endpoint, parameters.get("page", 1))
            # A bad line does not invalidate the page count needed for the next question.
            item.update(results=len(rows), pages=pages)
            answer = read(rows)
            item["outcome"] = "ok"
        except QuotaExceeded as exc:
            item["reason"] = self.stopped = failure_reason(exc)
        except _Unrecognized as exc:
            item["reason"] = str(exc)
        except ApifResponseError:
            item["reason"] = "接口拒绝了当前套餐或权限"
        except KeyError as exc:
            item["reason"] = f"缺少 {exc.args[0]} 栏"
        except (TypeError, AttributeError, OverflowError):
            item["reason"] = "条目格式不符"
        except (OSError, ValueError) as exc:
            item["reason"] = failure_reason(exc)
        if self.client.pages:
            meta = self.client.store.load_metadata(self.client.pages[-1])
            if meta["status_code"] != 200:
                item["reason"] = f"HTTP {meta['status_code']}"
            item.update(http=meta["status_code"], raw_sha256=meta["sha256"])
        return answer, pages

    def names(self, endpoint):
        pairs, _ = self.ask(endpoint, _names)
        if pairs is None:
            return None
        item = self.asked[-1]
        item["skipped"] = item["results"] - len(pairs)
        return dict(pairs)


def collect(client, now):
    asking = _Questions(client)
    kinds = asking.names("odds/bets")
    books = asking.names("odds/bookmakers")
    handicaps = {key: name for key, name in (kinds or {}).items() if HANDICAP.search(str(name))}
    # The full-match line has the shortest name; half-time and team variants add words.
    bet = min(handicaps, key=lambda key: (len(handicaps[key]), key), default=None)
    days = {}

    def ask_day(offset, page=1):
        day = (now + timedelta(days=offset)).date().isoformat()
        more = dict(page=page) if page > 1 else {}
        found, pages = asking.ask(
            "odds", lambda rows: [_quoted(row, bet, day) for row in rows], date=day, bet=bet, **more
        )
        if found is not None:
            item = days.setdefault(day, dict(pages=pages, read=0, matches=[]))
            item["pages"] = pages
            item["read"] += 1
            item["matches"] += found
        return pages

    ahead = ask_day(AHEAD) if bet is not None else 0
    if bet is not None:
        for offset in BEHIND:
            ask_day(-offset)
    first, pages = asking.ask("odds/mapping", _listed)
    last = asking.ask("odds/mapping", _listed, page=pages)[0] if pages > 1 else None
    for page in range(2, 7):
        if page > ahead or asking.stopped:
            break
        # A failed page does not cancel the next question or expand this fixed allowance.
        latest = ask_day(AHEAD, page)
        if latest:
            ahead = latest
    return dict(
        requests=client.request_count,
        stopped=asking.stopped,
        kinds_known=kinds is not None,
        bookmakers=books,
        handicaps=handicaps,
        bet=bet,
        days=dict(sorted(days.items())),
        mapping=dict(pages=pages, first=first, last=last),
        questions=asking.asked,
    )


def _counted(counter):
    return "、".join(f"{name} {count}" for name, count in counter.most_common()) or "没有"


def summary_lines(report):
    """Whether, whose, which competitions, and how long: one plain line for each."""
    failed = [item for item in report["questions"] if item["outcome"] != "ok"]
    yield f"问了 {report['requests']} 次，没问成 {len(failed)} 次。"
    if report["bet"] is None:
        known = report["kinds_known"]
        yield "玩法表里没有亚洲让球盘。" if known else "玩法表没问成，有没有让球盘还不知道。"
    else:
        kinds = "、".join(f"{name}（{key}）" for key, name in report["handicaps"].items())
        yield f"玩法表里的亚洲让球盘：{kinds}；这次问的是 {report['bet']}。"
        found = [match for day in report["days"].values() for match in day["matches"]]
        priced = [match for match in found if match["lines"]]
        unread = sum(item["endpoint"] == "odds" for item in failed)
        if found or not unread:
            yield f"问到 {len(found)} 场，有让球盘的 {len(priced)} 场。"
        if priced:
            companies = Counter(name for m in priced for name in m["lines"])
            yield "哪几家有（场数）：" + _counted(companies)
            names = ("{1} {2}（{0}）".format(*match["league"]) for match in priced)
            yield "哪些赛事有（场数）：" + _counted(Counter(names))
        elif unread:
            yield f"有这个名目，{unread} 页没问成，有没有价还不知道，请核对原件。"
        elif report["stopped"]:
            yield "有这个名目，因配额停止探测，有没有价还不知道。"
        else:
            yield "有这个名目，这次没拿到价。"
        for day, item in report["days"].items():
            count = len(item["matches"])
            quoted = sum(bool(m["lines"]) for m in item["matches"])
            yield (
                f"{day} 的比赛：共 {item['pages']} 页，读了 {item['read']} 页、{count} 场。"
                f"其中 {quoted} 场有让球盘。"
            )
        yield "只统计读到的场次。样本少时不能据此认定过期。"
        for match in priced[:1]:
            name, labels = next(iter(match["lines"].items()))
            yield f"盘口的写法（{name}，不带价）：" + "、".join(labels[:12])
    mapping = report["mapping"]
    if mapping["first"] is not None:
        yield f"有赔率的比赛清单共 {mapping['pages']} 页。"
        for page, title in (("first", "首页"), ("last", "末页")):
            part = mapping[page]
            if part:
                span = f"，从 {part['first']} 到 {part['last']}" if part["matches"] else ""
                yield f"{title}读到 {part['matches']} 场{span}。"
    if report["bookmakers"] is not None:
        yield f"登记的公司 {len(report['bookmakers'])} 家。"
    labels = {
        "odds/bets": "玩法表",
        "odds/bookmakers": "公司表",
        "odds/mapping": "有赔率的比赛清单",
    }
    for item in report["questions"]:
        if skipped := item.get("skipped"):
            yield f"{labels[item['endpoint']]}有 {skipped} 行看不懂，跳过了。"
    for item in failed:
        params = item["parameters"]
        name = labels.get(item["endpoint"], params.get("date"))
        yield f"没问成：{name}第 {params.get('page', 1)} 页，{item['reason']}。"
    if report["stopped"]:
        yield f"为每天的采集预留 {RESERVE} 次，后面不再问。"


def archive_odds_probe(archive, target, run_id):
    from zucai.cloud_feeds import CATALOGUE_RUN_ID, MANIFEST, archive_info

    require_probe_actions()
    if (
        os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
        or os.environ.get("ZUCAI_OPERATION") != "probe"
        or os.environ.get("GITHUB_REF") != "refs/heads/main"
    ):
        raise ValueError("odds 探测仅允许主干 github-hosted Actions 手动 operation=probe")
    if not re.fullmatch(CATALOGUE_RUN_ID, run_id):
        raise ValueError("odds 探测的运行编号无效")
    root = target.resolve().parent
    if target.exists() or (root / "state").exists():
        raise ValueError("odds 探测须在新的隔离目录中运行")
    before = (archive / MANIFEST).read_bytes()
    meta = archive_info(archive)
    (root / "state").mkdir(parents=True)
    if QUOTA in meta["files"]:
        _atomic_write(root / QUOTA, (archive / QUOTA).read_bytes())
    client = ApiFootball(store=RawStore(root / "raw"), quota_path=root / QUOTA)
    with client.session:
        report = dict(run_id=run_id, **collect(client, datetime.now(UTC)))
    content = json.dumps(report, ensure_ascii=False, indent=1) + "\n"
    _atomic_write(root / REPORT, content.encode("utf-8"))
    _publish(archive, root, meta, before, [QUOTA])
    lines = list(summary_lines(report))
    for line in lines:
        LOG.info("%s", line)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as output:
            output.write("### 问一次接口：有没有让球盘\n\n<pre>\n")
            output.write(html.escape("\n".join(lines), quote=False) + "\n</pre>\n")
    return report
