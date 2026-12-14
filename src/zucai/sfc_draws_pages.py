"""Offline inspection of public 14-match and pick-nine draw pages (T191-1)."""

import re
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

from lxml import etree, html

FIELDS = (
    "期号",
    "开奖日期",
    "赛果串",
    "对阵",
    "14场销售额",
    "任九销售额",
    "一等奖注数",
    "一等奖单注奖金",
    "二等奖注数",
    "二等奖单注奖金",
    "任九注数",
    "任九单注奖金",
    "奖池余额",
)
DRAW = re.compile(r"开奖|往期|胜负|任[选意]?[9九]|14\s*场|历史奖|足彩")
ISSUE = re.compile(r"(?<!\d)(\d{2}[0-3]\d{2})(?!\d)")
UNSAFE = re.compile(
    r"登录|登陆|注册|会员|账户|购彩|投注|下注|合买|直播|充值|支付|购买"
    r"|login|log[-_]?in|register|sign[-_]?in|member|user|passport|account|auth"
    r"|buy|bet|shop|pay|trade|live|video|ticket|order|cart|recharge|logout"
    r"|goucai|huiyuan|zhibo|denglu|chongzhi|touzhu",
    re.I,
)
API = re.compile(
    r"(?:^|[/_.-])(?:webapi|api|json|data|gateway|ajax|interface)(?=[./_?-]|$)"
    r"|\.(?:json[p]?|qry|xml|do|ashx|action)(?:[?#]|$)|[?&](?:format|type)=json",
    re.I,
)
MONEY = r"(\d[\d,，]*(?:\.\d+)?)"
DATE = r"(\d{4}[-年./]\d{1,2}[-月./]\d{1,2}日?)"
RESULT = re.compile(r"(?<!\d)([310](?:[\s,，-]*[310]){13})(?!\d)")
NINE = r"任[选意]?[9九](?:场)?"
SALES = r"(?:全国)?(?:本期|当期)?(?:总?销售(?:额|金额|总额|量)|销量)"
SEP = r"[\s:：()（）元]*"


def _text(node):
    return " ".join(" ".join(node.itertext()).split())


def _first(pattern, text):
    match = re.search(pattern, text)
    return match[1] if match else None


def _url(base, href):
    try:
        url = urlsplit(urljoin(base, href.strip()))
        if url.scheme in {"http", "https"} and url.hostname and url.netloc == url.hostname:
            return urlunsplit((url.scheme, url.netloc, url.path or "/", url.query, ""))
    except ValueError:
        pass
    return None


def _local(url, domain):
    host = urlsplit(url).hostname
    return host == domain or host.endswith("." + domain)


def _decoded(url):
    for _ in range(3):
        url = unquote(url)
    return url


def _links(doc, base, domain, scripts):
    links, interfaces = {}, set()
    for node in doc.xpath("//a[@href]"):
        url = _url(base, node.get("href"))
        if not url or not _local(url, domain):
            continue
        label = _text(node) or node.get("title", "")
        decoded = _decoded(url)
        if API.search(decoded):
            interfaces.add(url)
            continue
        if (
            not url.startswith("https://")
            or url in scripts
            or UNSAFE.search(label + " " + decoded)
            or re.search(r"\\|%|[\x00-\x1f]|\.(?:js|css|pdf|zip|png|jpg)(?:\?|$)", decoded, re.I)
        ):
            continue
        issue = _first(ISSUE, label) or _first(ISSUE, decoded)
        if re.search("玩法|游戏介绍|游戏规则|返奖规则|兑奖规则|胜负.*介绍", label):
            kind = "规则"
        elif re.search("尾页|末页|最后一页", label) or node.get("rel") == "last":
            kind = "末页"
        elif issue and (DRAW.search(label) or re.fullmatch(r"第?\s*\d{5}\s*期?", label)):
            kind = "单期"
        elif re.search("往期|历史|第一页", label) or node.get("rel") == "first":
            kind = "列表"
        elif DRAW.search(label):
            kind = "栏目"
        else:
            continue
        links[url] = dict(url=url, label=label, kind=kind, issue=issue)
    # Text and script literals are evidence only. Never enqueue these as pages.
    for href in re.findall(r"""(?:https?://|/)[^\s"'<>\\()]+""", " ".join(doc.itertext())):
        if API.search(href):
            url = _url(base, href)
            if url and _local(url, domain):
                interfaces.add(url)
    for script in doc.xpath("//script/text()"):
        for href in re.findall(r"""(?:fetch\(|getJSON\(|url\s*[:=])\s*["']([^"']+)""", script):
            url = _url(base, href)
            if url and _local(url, domain):
                interfaces.add(url)
    return [link for url, link in links.items() if url not in interfaces], sorted(interfaces)


def _detail(body):
    """Read only explicitly labelled values. Keep counts of zero and leading result zeros."""
    text = body.replace("，", ",")
    values = {
        "期号": _first(r"(?:第\s*|期号[\s:：]*)(\d{5})(?!\d)", text)
        or _first(r"(?<!\d)(\d{5})\s*期", text),
        "开奖日期": _first(r"(?:开奖|计奖)(?:日期|时间)?" + SEP + DATE, text),
        "奖池余额": _first(r"(?:奖池(?:余额|金额|资金)?|滚存)" + SEP + MONEY, text),
    }
    result = _first(RESULT, text)
    if result:
        values["赛果串"] = re.sub(r"\D", "", result)
    for label, game in (("14场", r"(?:胜负彩?|14\s*场)"), ("任九", NINE)):
        values[label + "销售额"] = _first(game + SEP + SALES + SEP + MONEY, text)
    if not values["14场销售额"] and not re.search(NINE, text):
        values["14场销售额"] = _first(SALES + SEP + MONEY, text)
    for level, pattern in (("一等奖", "一等奖"), ("二等奖", "二等奖"), ("任九", NINE)):
        count = pattern + r"(?:奖|中奖)?(?:注数)?" + SEP + MONEY
        values[level + "注数"] = _first(count + r"\s*注", text)
        prize = pattern + r"(?:奖|中奖)?(?:[ :：]*\d[\d,]*\s*注)?[ ,:：]*"
        values[level + "单注奖金"] = _first(
            prize + r"(?:单注奖金|单注奖金额|每注(?:奖金)?|单注|×)" + SEP + MONEY, text
        )
    return {key: value for key, value in values.items() if value}


def _heading(label):
    label = re.sub(r"\s+|[（(][元注][)）]", "", label)
    if re.fullmatch("期号|期次|开奖期号", label):
        return "期号"
    if re.fullmatch("(?:开奖|计奖)(?:时间|日期)|日期", label):
        return "开奖日期"
    if re.fullmatch("赛果串?|开奖结果|开奖号码|胜负结果", label):
        return "赛果串"
    if re.fullmatch("场序|序号|场次|编号", label):
        return "场序"
    if label.startswith(("主队", "客队")):
        return label[:2]
    if re.search(SALES, label):
        return "任九销售额" if re.search(NINE, label) else "14场销售额"
    if re.search("奖池|滚存", label):
        return "奖池余额"
    for tier in ("一等奖", "二等奖", "任九"):
        if re.search(NINE if tier == "任九" else tier, label):
            if "注数" in label:
                return tier + "注数"
            if "奖金" in label:
                return tier + "单注奖金"
    return None


def _table(rows, detail):
    fields, records, matches, grid = [], [], [], {}
    for cells in rows:
        if not cells:
            continue
        names = [_heading(cell) for cell in cells]
        if "期号" in names or {"主队", "客队"} <= set(names):
            fields = names
            continue
        if len(cells) == 15 and names[0]:
            grid[names[0]] = cells[1:]
        if len(cells) == 3 and re.fullmatch(r"一等奖|二等奖|" + NINE, cells[0]):
            tier = "任九" if cells[0].startswith("任") else cells[0]
            for suffix, value in zip(("注数", "单注奖金"), cells[1:], strict=True):
                number = _first(MONEY, value)
                if number:
                    detail[tier + suffix] = number
        if not fields or len(fields) != len(cells):
            continue
        row = {key: cell for key, cell in zip(fields, cells, strict=True) if key and cell}
        if "期号" in row and (issue := _first(ISSUE, row["期号"])):
            record = {"期号": issue}
            for key, value in row.items():
                if key == "赛果串":
                    if result := _first(RESULT, value):
                        record[key] = re.sub(r"\D", "", result)
                elif key in FIELDS and key != "期号":
                    found = _first(DATE if key == "开奖日期" else MONEY, value)
                    if found:
                        record[key] = found
            records.append(record)
        elif {"场序", "主队", "客队"} <= row.keys() and row["场序"].isdigit():
            matches.append({key: row[key] for key in ("场序", "主队", "客队")})
    if {"场序", "主队", "客队"} <= grid.keys():
        matches = [{key: grid[key][i] for key in ("场序", "主队", "客队")} for i in range(14)]
    if matches:
        detail["对阵"] = matches
    if "赛果串" in grid:
        result = "".join(grid["赛果串"])
        if re.fullmatch("[310]{14}", result):
            detail["赛果串"] = result
    return records


def complete(record):
    return all(record.get(key) for key in FIELDS) and [
        row["场序"].lstrip("0") for row in record["对阵"] if row["主队"] and row["客队"]
    ] == [str(i) for i in range(1, 15)]


def inspect_page(raw, url, domain):
    try:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeError:
            text = raw.decode("gb18030")
        doc = html.document_fromstring(text)
    except (UnicodeError, ValueError, etree.ParserError):
        return {"result": "读不到", "reason": "页面无法解码或解析"}

    scripts = sorted(
        {link for src in doc.xpath("//script/@src") if (link := _url(url, src))}
    )
    links, interfaces = _links(doc, url, domain, scripts)
    count = len(doc.xpath("//script"))
    for node in doc.xpath("//script|//style|//template|//noscript"):
        node.drop_tree()
    title = doc.xpath("normalize-space(//title)")
    tables = doc.xpath("//table")
    visible = _text(doc)
    # A navigation label is not a period we actually managed to read.
    content = " ".join(doc.xpath("//text()[not(ancestor::a)]"))
    detail = _detail(content)
    records = []
    for table in tables:
        rows = [
            [_text(cell) for cell in tr.xpath("./td|./th")]
            for tr in table.xpath("./tr|./thead/tr|./tbody/tr|./tfoot/tr")
        ]
        records.extend(_table(rows, detail))
    if not records and detail:
        records.append(detail)
    periods = sorted({row["期号"] for row in records if "期号" in row})
    needs_js = count and not any(row.keys() - {"期号"} for row in records) and (
        doc.body is None
        or not _text(doc.body)
        or interfaces
        or re.search(r"加载中|执行脚本|开启.*?JavaScript|请启用|请稍候", visible, re.I)
    )
    if needs_js:
        result = "需要执行脚本"
    elif any(map(complete, records)):
        result = "普通网页且字段齐"
    else:
        result = "普通网页但缺字段"
    missing = "要执行脚本" if needs_js else "没有"
    fields = {
        key: "有" if any(row.get(key) for row in records) else missing for key in FIELDS
    }
    return dict(
        fields=fields,
        title=title,
        table_count=len(tables),
        script_count=count,
        scripts=scripts,
        interfaces=interfaces,
        links=links,
        records=records,
        periods=periods,
        period_count=len(periods),
        rules=re.findall(
            r"[^。！？]{0,60}(?:返奖|奖级|奖池|计奖|奖金比例)[^。！？]{0,140}", visible
        ),
        result=result,
    )
