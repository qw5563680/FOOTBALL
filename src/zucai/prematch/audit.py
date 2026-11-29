"""Render the evidence and actual model inputs for one frozen pre-match packet."""

from collections import defaultdict
from urllib.parse import quote, urlsplit

from zucai.prematch.schema import CONTEXT, METRICS, PERCENT, PLAYER_STATES, RATE_COMPONENTS, SIDES
from zucai.report.render import _beijing, _md
from zucai.sources.apif_stats import instant

SIDE = {"home": "主队", "away": "客队"}
VENUE = {"home": "名义主队主场", "away": "名义客队主场", "neutral": "中立场"}
TOPICS = {
    "tactics": "战术",
    "venue": "场地",
    "travel": "旅程",
    "schedule": "赛程",
    "coach": "教练",
    "eligibility": "参赛资格",
    "lineup": "首发",
}
SEARCH_STATUS = {
    "ok": "获得可核实资料",
    "failed": "请求失败",
    "no_verified_facts": "没有通过核对的资料",
    "invalid_response": "响应格式或比赛身份不符",
    "not_captured_by_cutoff": "截至截点无可用网页记录",
    "in_progress": "采集尚未完成",
    "budget_exhausted": "预算用尽",
    "kickoff_passed": "已过开球截点",
    "archive": "已核对官方接口归档原件",
    "api": "已核对官方接口返回值",
    "not_requested": "没有对应的官方接口原件或本批可用请求",
    "fixture_unverified": "官方接口比赛身份待核",
    "request_failed": "官方接口请求或原件核验失败",
}
SEARCH_KIND = {
    "context": "赛前情况",
    "recent": "近期比赛",
    "stats": "技术统计",
    "details": "赛况",
    "apif_statistics": "API-Football 技术统计",
}
HEADER = (
    "| 对象 | 字段 | 统计时段 | 库里原值 | 接口／网页查到的值 | 核对结果 | 来源 | "
    "发布时间（北京时间） | 采集时间（北京时间） | 是否实际入模 |"
)
SEPARATOR = "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"


def _url(value):
    if not isinstance(value, str):
        return False
    try:
        parts = urlsplit(value)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


def _origin(record):
    if not record:
        return "—"
    provenance = record.get("provenance") or {}
    source = (
        record.get("url")
        or record.get("source")
        or record.get("score_source")
        or provenance.get("raw_location")
        or record.get("provider")
    )
    if _url(source):
        destination = quote(source, safe=":/?#@!$&'*,;=+%[]")
        return f"[原文](<{destination}>)"
    return _md(source)


def _clock(record, field):
    if not record:
        return "—"
    value = record.get(field) or (record.get("provenance") or {}).get(field)
    if field == "published_utc" and not value and record.get("score_clock_basis") == "published":
        value = record.get("score_captured_utc")
    if field == "captured_utc" and not value and record.get("score_clock_basis") != "published":
        value = record.get("score_captured_utc")
    return _beijing(value)


def _value(value, field):
    if field == "开球时间":
        return _md(_beijing(value))
    if field == "场地":
        return _md(VENUE.get(value, value))
    if isinstance(value, (list, tuple)):
        return "–".join(map(_md, value))
    return _md(value)


def _comparison(original, web, current, missing, conflict=False):
    known = original["value"] if original else None
    candidates = [cell["value"] for cell in web]
    if (
        current
        and not conflict
        and (
            (known is not None and current["value"] != known and current["value"] in candidates)
            or any(
                current.get("supersedes_url") == cell.get("url")
                and cell.get("url")
                and cell["value"] != current["value"]
                for cell in web
            )
        )
    ):
        return "更新（采用已核实的新公告）"
    if (
        conflict
        or (candidates and any(value != candidates[0] for value in candidates[1:]))
        or (known is not None and any(value != known for value in candidates))
    ):
        return "冲突（保留库值）" if current else "冲突（保留缺失）"
    if current is None:
        return "缺失（取回值未满足采用条件）" if web else f"缺失（{missing}）"
    if web:
        return "复核（值一致）" if known is not None else "新增"
    return "原库"


def _row(subject, field, period, original, web, current, used, missing, *, conflict=False):
    records = [("原库", original)] if original else []
    observations = [
        (f"{'官方接口' if item.get('source_method') == 'apif_api' else '网页'} {index}", item)
        for index, item in enumerate(web, 1)
    ]
    records.extend(observations)

    def trace(to_text):
        entries = []
        for label, item in records:
            value = to_text(item)
            if value != "—":
                entries.append(f"{label} {value}")
        return "<br>".join(entries) or "—"

    old = _value(original["value"], field) if original else "—"
    online = (
        "<br>".join(f"{label} {_value(item['value'], field)}" for label, item in observations)
        or "—"
    )
    result = _comparison(original, web, current, missing, conflict)
    return (
        f"| {_md(subject)} | {_md(field)} | {period} | {old} | {online} | {result} | "
        f"{trace(_origin)} | {trace(lambda item: _clock(item, 'published_utc'))} | "
        f"{trace(lambda item: _clock(item, 'captured_utc'))} | {used} |"
    )


def _model_uses(contributions, side, names):
    other = "away" if side == "home" else "home"
    values = {}
    for prediction_side, role in ((side, "team"), (other, "opponent")):
        for name in names:
            key = f"{role}/{name}"
            if key in contributions.get(prediction_side, {}):
                values[prediction_side, key] = contributions[prediction_side][key]["value"]
    return values


def _display_use(contributions, current, used, reason=None):
    if current is None:
        return "否（无采用值）"
    if not contributions:
        return "否（未生成模型结果）"
    if used:
        names = []
        for (side, key), value in used.items():
            clean = key.replace("|", "&#124;").replace("`", "&#96;")
            names.append(f"{SIDE[side]}计算 `{clean}` = {value:.6g}")
        fields = "、".join(names)
        if current.get("source_method") == "apif_api":
            return f"是（官方接口值参与，{fields}）"
        if current.get("url"):
            return f"是（网页值参与，{fields}）"
        return f"是（库值参与，{fields}）"
    return f"否（{reason or '本次模型未使用该值'}）"


def _historical_uses(packet, game, measured_side, features, contributions):
    used = {}
    for side, keys in packet["recent"].items():
        if game["match_id"] not in keys:
            continue
        if measured_side is None:
            if (
                not keys
                or keys[0] != game["match_id"]
                or game["score_status"] == "ambiguous_kickoff"
            ):
                continue
            names = features
        else:
            direction = "for" if game[measured_side] == packet["target"][side] else "against"
            names = [f"{direction}.{feature}" for feature in features]
        used.update(_model_uses(contributions, side, names))
    return used


def _searches(packet, match_id):
    searches = [
        item for item in packet.get("searches", {}).values() if item["match_id"] == match_id
    ]
    if not searches:
        return ""
    text = []
    for item in searches:
        status = SEARCH_STATUS.get(item["status"], item["status"])
        detail = "、".join(sorted(set(item.get("rejections", ()))))
        if detail:
            status += f"（{detail}）"
        text.append(f"{SEARCH_KIND.get(item['kind'], item['kind'])} {_md(status)}")
    return "取数故障或缺项记录　" + " · ".join(text) + "。"


def _match_cell(game, key):
    if not game or game.get(key) is None:
        return None
    prefix = {"goals": "score", "half": "half", "venue": "venue"}.get(key)
    if prefix and game.get(prefix + "_from_web"):
        return {**game[prefix + "_web_evidence"], "value": game[key]}
    if key == "half" and game.get("half_archive_evidence"):
        return {**game["half_archive_evidence"], "value": game[key]}
    return {**game, "value": game[key]}


def _fixture_rows(packet, game, contributions):
    original = game.get("archived")
    web = [*game.get("web", ()), *game.get("details_web", ())]
    fields = {
        "kickoff_utc": ("开球时间", "赛程"),
        "league": ("赛事", "赛程"),
        "home": ("主队", "赛程"),
        "away": ("客队", "赛程"),
        "venue": ("场地", "赛程"),
        "goals": ("90 分钟比分", "常规时间"),
        "half": ("半场比分", "上半场"),
    }
    for key, (label, period) in fields.items():
        observed = [item for row in web if (item := _match_cell(row, key)) is not None]
        current = _match_cell(game, key)
        used = {}
        if key == "kickoff_utc":
            used = _historical_uses(
                packet,
                game,
                None,
                ["league_kickoff_interval_days", "kickoff_interval_days"],
                contributions,
            )
        elif key in ("goals", "half"):
            feature = "goals" if key == "goals" else "half_goals"
            for side in SIDES:
                used.update(_historical_uses(packet, game, side, [feature], contributions))
        conflict = (
            key == "kickoff_utc"
            and game["score_status"] == "ambiguous_kickoff"
            or key == "goals"
            and game["score_status"] in ("conflict", "ambiguous_kickoff")
            or key == "half"
            and bool(game.get("half_conflict"))
        )
        yield _row(
            "整场",
            label,
            period,
            _match_cell(original, key),
            observed,
            current,
            _display_use(
                contributions,
                current,
                used,
                "仅用于核对赛况"
                if not used and key in ("league", "home", "away", "venue")
                else None,
            ),
            "没有截至截点可核实的记录",
            conflict=conflict,
        )


def _stat_features(statistics, key, current):
    if current is None:
        return []
    provider = current["provider"]
    suffix = "_mean_reported_pct" if key in PERCENT else ""
    features = [f"{key}{suffix}.{provider}"]
    for rate, numerator, denominator in RATE_COMPONENTS:
        if key not in (numerator, denominator):
            continue
        success, tries = statistics.get(numerator), statistics.get(denominator)
        if (
            success
            and tries
            and success["provider"] == tries["provider"]
            and 0 <= success["value"] <= tries["value"]
        ):
            features.append(f"{rate}.{provider}")
    return features


def _historical_rows(packet, game, contributions):
    yield from _fixture_rows(packet, game, contributions)
    for side in SIDES:
        statistics = game["statistics"][side]
        archived = game.get("statistics_archived", {}).get(side, {})
        web = game.get("statistics_web", {}).get(side, {})
        apif = game.get("statistics_apif", {}).get(side, {})
        for key, label in METRICS.items():
            current = statistics.get(key)
            used = _historical_uses(
                packet, game, side, _stat_features(statistics, key, current), contributions
            )
            yield _row(
                f"{SIDE[side]} {game[side]}",
                label,
                "上半场" if key == "first_half_corners" else "90 分钟",
                archived.get(key),
                [*apif.get(key, []), *web.get(key, [])],
                current,
                _display_use(contributions, current, used),
                "没有截至截点且符合时段及指标定义的统计",
            )


def historical_supplements(packet, contributions):
    """One filled measurement per historical game/side/field, not per model feature."""
    totals = {source: {"added": 0, "used": 0} for source in ("apif", "web")}
    for game in packet["games"].values():
        archived = game.get("archived") or {}
        for key, feature in (("goals", "goals"), ("half", "half_goals")):
            current = _match_cell(game, key)
            if current and current.get("url") and archived.get(key) is None:
                totals["web"]["added"] += 1
                totals["web"]["used"] += any(
                    _historical_uses(packet, game, side, [feature], contributions) for side in SIDES
                )
        for side in SIDES:
            stats = game["statistics"][side]
            for key, current in stats.items():
                if not current or not current.get("url") or game["statistics_archived"][side][key]:
                    continue
                source = "apif" if current.get("source_method") == "apif_api" else "web"
                totals[source]["added"] += 1
                totals[source]["used"] += bool(
                    _historical_uses(
                        packet, game, side, _stat_features(stats, key, current), contributions
                    )
                )
    return totals


def _context_rows(packet, contributions):
    target = packet["target"]
    for side in SIDES:
        original = packet.get("context_archived", {}).get(side, {})
        web = packet.get("context_web", {}).get(side, {})
        final = packet.get("context", {}).get(side, {})
        for key, label in CONTEXT.items():
            current = final.get(key)
            used = _model_uses(contributions, side, [f"context.{key}"])
            yield _row(
                f"{SIDE[side]} {target[side]}",
                label,
                "目标场赛前",
                original.get(key),
                web.get(key, []),
                current,
                _display_use(contributions, current, used),
                "没有截至截点可核实的赛前公告",
            )


def _group_players(records):
    players = defaultdict(list)
    for item in records:
        value = PLAYER_STATES.get(item["state"], item["state"])
        players[item["side"], item["player"].casefold()].append(dict(item, value=value))
    return players


def _player_rows(packet, contributions):
    players = _group_players(packet.get("players", ()))
    archived = _group_players(packet.get("players_archived", ()))
    web = _group_players(packet.get("players_web", packet.get("players", ())))
    for key in sorted(players.keys() | archived.keys() | web.keys()):
        side, _ = key
        items = players[key]
        original = archived[key][0] if archived[key] else None
        states = {item["state"] for item in items}
        current = items[0] if len(states) == 1 else None
        names = []
        if current:
            name = f"reported_players.{current['state']}"
            names = [
                name,
                *(f"{name}.{item['position']}" for item in items if item.get("position")),
            ]
        used = _model_uses(contributions, side, names)
        displayed = (current or original) if len(states) < 2 else None
        record = (items or web[key] or archived[key])[0]
        yield _row(
            f"{SIDE[side]} {packet['target'][side]}",
            record["player"],
            "目标场赛前",
            original,
            web[key],
            displayed,
            _display_use(contributions, displayed, used),
            "没有截至截点可核实的球员公告",
            conflict=(len(states) > 1),
        )


def _context_summary(packet, contributions):
    target = packet["target"]
    for side in SIDES:
        subject = f"{SIDE[side]} {_md(target[side])}"
        keys = packet["recent"][side]
        if keys and target.get("kickoff_utc"):
            prior = packet["games"][keys[0]]
            if prior["score_status"] != "ambiguous_kickoff":
                interval = instant(target["kickoff_utc"]) - instant(prior["kickoff_utc"])
                names = ["league_kickoff_interval_days", "kickoff_interval_days"]
                used = _model_uses(contributions, side, names)
                yield (
                    f"- {subject}两场同联赛开球间隔为 {interval.total_seconds() / 86400:.2f} 天"
                    f"（{'已入模' if used else '本次未入模'}）。"
                )
        seen = {item["state"] for item in packet.get("players", ()) if item["side"] == side}
        unavailable = [label for state, label in PLAYER_STATES.items() if state not in seen]
        if unavailable:
            yield f"- {subject}缺少可核实的球员级资料，涉及{'、'.join(unavailable)}。"


def render_audit(packet, feature_contributions=None):
    contributions = feature_contributions or {}
    target = packet["target"]
    lines = [
        "# 赛前资料逐场对照",
        "",
        f"{_md(target['league'])} · {_md(target['home'])} 对 {_md(target['away'])}"
        f" · {_md(target['match_id'])}。资料截至北京时间 {_beijing(packet['cutoff_utc'])}。",
        "",
    ]
    for side in SIDES:
        count = len(packet["recent"][side])
        detail = ""
        if count < 10:
            reason = packet.get("history_shortfalls", {}).get(side) or "可核实的同联赛记录不足十场"
            detail = f"，{_md(reason)}"
        lines.append(f"- {SIDE[side]} {_md(target[side])} {count}/10 场{detail}。")
    for game in packet["games"].values():
        ranks = []
        for side in SIDES:
            keys = packet["recent"][side]
            if game["match_id"] in keys:
                rank = keys.index(game["match_id"]) + 1
                ranks.append(f"{SIDE[side]} {_md(target[side])} 近况第 {rank} 场")
        lines.extend(
            [
                "",
                f"## {_md(game['league'])} · {_md(game['home'])} 对 {_md(game['away'])}",
                "",
                f"比赛 {_md(game['match_id'])} · 北京时间 {_beijing(game['kickoff_utc'])}。",
                " · ".join(ranks),
                _searches(packet, game["match_id"]),
                "",
                HEADER,
                SEPARATOR,
            ]
        )
        lines.extend(_historical_rows(packet, game, contributions))
    lines.extend(["", "## 本场赛前情况", "", _searches(packet, target["match_id"]), ""])
    lines.extend(_context_summary(packet, contributions))
    lines.extend(["", HEADER, SEPARATOR])
    lines.extend(_context_rows(packet, contributions))
    lines.extend(_player_rows(packet, contributions))
    for item in packet.get("notes", ()):
        lines.append(
            _row(
                f"{SIDE[item['side']]} {target[item['side']]}",
                TOPICS.get(item["topic"], item["topic"]),
                "目标场赛前",
                None,
                [dict(item, value=item["quote"])],
                dict(item, value=item["quote"]),
                "否（文字说明）",
                "没有截至截点可核实的资料",
            )
        )
    return "\n".join(lines) + "\n"
