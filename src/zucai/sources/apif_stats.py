"""Pure T31 endpoint parsers. No acquisition, identity creation or model features."""

import copy
import json
import math
import re
from collections import Counter
from datetime import UTC, datetime

PARSER_VERSION = "t31.1"
HALF_PARSER_VERSION = "t75.1"
HALVES = (("1h", "statistics_1h"), ("2h", "statistics_2h"))
XG_HALF_TOLERANCE = 0.02
LINEUP_SKIP_COUNTS = {"start": "skipped_start", "bench": "skipped_bench"}
STAT_TYPES = {
    "Shots on Goal": ("shots_on_target", "count"),
    "Shots off Goal": ("shots_off_target", "count"),
    "Total Shots": ("shots", "count"),
    "Blocked Shots": ("shots_blocked", "count"),
    "Shots insidebox": ("shots_inside_box", "count"),
    "Shots outsidebox": ("shots_outside_box", "count"),
    "Fouls": ("fouls", "count"),
    "Corner Kicks": ("corners", "count"),
    "Offsides": ("offsides", "count"),
    "Ball Possession": ("possession", "%"),
    "Yellow Cards": ("yellow_cards", "count"),
    "Red Cards": ("red_cards", "count"),
    "Goalkeeper Saves": ("saves", "count"),
    "Total passes": ("passes", "count"),
    "Passes accurate": ("passes_accurate", "count"),
    "Passes %": ("pass_accuracy", "%"),
    "expected_goals": ("expected_goals", "goals"),
    "goals_prevented": ("goals_prevented", "goals"),
    "Free Kicks": ("free_kicks", "count"),
}


def instant(value):
    result = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(result, datetime) or result.utcoffset() is None:
        raise ValueError("技术数据时间须含时区")
    return result.astimezone(UTC)


def identifier(value, *, nullable=False):
    if nullable and value is None:
        return None
    if type(value) is not int or value <= 0:
        raise ValueError("供应商 ID 须为正整数")
    return value


def envelope(raw, endpoint, parameters):
    data = json.loads(raw) if isinstance(raw, (bytes, str)) else raw
    if not isinstance(data, dict) or data.get("get") != endpoint:
        raise ValueError("响应 get 与端点不符")
    if data.get("errors") not in ([], {}):
        raise ValueError("响应 errors 非空或缺失")
    actual = data.get("parameters")
    if not isinstance(actual, dict) or any(
        str(actual.get(k)) != str(v) for k, v in parameters.items()
    ):
        raise ValueError("响应 fixture / league / season 与请求不符")
    rows = data.get("response")
    if (
        not isinstance(rows, list)
        or any(not isinstance(row, dict) for row in rows)
        or type(data.get("results")) is not int
        or data["results"] != len(rows)
        or data.get("paging") != {"current": 1, "total": 1}
    ):
        raise ValueError("响应条数、分页或结构不完整")
    return rows


def number(raw, *, unit="count", negative=False):
    if raw is None:
        return None, "null"
    if raw == "":
        return None, "empty"
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
        return None, "invalid_value"
    value = raw.strip() if isinstance(raw, str) else raw
    if unit == "%" and isinstance(value, str) and value.endswith("%"):
        value = value[:-1]
    try:
        value = float(value)
    except (ValueError, TypeError):
        return None, "invalid_value"
    if not math.isfinite(value) or (value < 0 and not negative) or (unit == "%" and value > 100):
        return None, "invalid_value"
    return value, None


def fixture_identity(fixture):
    try:
        info, league, teams = fixture["fixture"], fixture["league"], fixture["teams"]
        identity = {
            "provider_fixture_id": str(identifier(info["id"])),
            "provider_league_id": identifier(league["id"]),
            "season": identifier(league["season"]),
            "kickoff_utc": instant(info["date"]),
            "status": info["status"]["short"],
            "home_provider_id": identifier(teams["home"]["id"]),
            "away_provider_id": identifier(teams["away"]["id"]),
        }
        if identity["home_provider_id"] == identity["away_provider_id"]:
            raise ValueError("供应商主客相同")
        if "timestamp" in info and info["timestamp"] != identity["kickoff_utc"].timestamp():
            raise ValueError("fixture 开球时间字段矛盾")
        return identity
    except (KeyError, TypeError) as exc:
        raise ValueError("fixture 身份字段不完整") from exc


def period_for_status(status):
    period = (
        "90" if status == "FT" else "incl_extra_time" if status in ("AET", "PEN") else "unknown"
    )
    return dict(
        period_basis=period,
        extra_time_included=period == "incl_extra_time",
        eligible_90=period == "90",
    )


def _common(identity, side, endpoint):
    return dict(
        provider="apif",
        provider_fixture_id=identity["provider_fixture_id"],
        endpoint=endpoint,
        provider_team_id=identity[f"{side}_provider_id"],
        side=side,
        parser_version=PARSER_VERSION,
        missing_reason=None,
        **period_for_status(identity["status"]),
    )


def _side(row, identity):
    team_id = identifier(row.get("team", {}).get("id"))
    for side in ("home", "away"):
        if team_id == identity[f"{side}_provider_id"]:
            return side
    raise ValueError("端点球队 ID 不属于 fixture 主客")


def _statistics(rows, identity, field="statistics"):
    teams = {}
    for row in rows:
        side = _side(row, identity)
        if side in teams or not isinstance(row.get(field), list):
            raise ValueError("statistics 球队重复或字段结构无效")
        values = {}
        for stat in row[field]:
            if (
                not isinstance(stat, dict)
                or not isinstance(stat.get("type"), str)
                or "value" not in stat
            ):
                raise ValueError("statistics type/value 不完整")
            if stat["type"] in values:
                raise ValueError("statistics type 重复")
            values[stat["type"]] = stat["value"]
        teams[side] = values
    result = []
    for side in ("home", "away"):
        values = teams.get(side, {})
        for label, (key, unit) in STAT_TYPES.items():
            if label == "Free Kicks" and label not in values:
                continue
            raw = values.get(label)
            value, missing = number(raw, unit=unit, negative=key == "goals_prevented")
            if label not in values:
                missing = "not_provided"
            if key == "expected_goals" and value is None:
                missing = (
                    "not_provided_before_2024" if identity["season"] < 2024 else "not_provided"
                )
            result.append(
                dict(
                    **_common(identity, side, "statistics"),
                    record_key=f"{side}:{key}",
                    stat_key=key,
                    raw_value=raw,
                    value=value,
                    unit=unit,
                )
            )
            result[-1]["missing_reason"] = missing
    return result


def parse_half_statistics(raw, *, fixture, captured_utc, mismatched=None):
    """First/second-half rows of a `half=true` response; [] when the provider has none.

    The full-time group in the same response is only the check: integer counts and xG
    must add up to it, otherwise the whole response is refused. Nulls stay null.
    A caller that hands in a list keeps the response: an item whose halves do not add
    up is named there and loses both halves, on that side only.
    """
    identity = fixture_identity(fixture)
    instant(captured_utc)
    rows = envelope(
        raw, "fixtures/statistics", {"fixture": identity["provider_fixture_id"], "half": "true"}
    )
    present = [isinstance(row.get(field), list) for row in rows for _, field in HALVES]
    if not any(present):
        return []
    if len(rows) != 2 or not all(present):
        raise ValueError("半场统计只覆盖部分球队或部分时段")
    if identity["status"] != "FT":
        raise ValueError("非 90 分钟完赛的半场口径未核实，不入库")
    full = {(row["side"], row["stat_key"]): row for row in _statistics(rows, identity)}
    halves = {
        half: {(row["side"], row["stat_key"]): row for row in _statistics(rows, identity, field)}
        for half, field in HALVES
    }
    for key, whole in full.items():
        first, second = halves["1h"].get(key), halves["2h"].get(key)
        if first is None or second is None:
            continue
        values = (first["value"], second["value"], whole["value"])
        if any(value is None for value in values):
            continue
        difference = abs(values[0] + values[1] - values[2])
        if (whole["unit"] == "count" and difference != 0) or (
            key[1] == "expected_goals" and difference > XG_HALF_TOLERANCE + 1e-9
        ):
            if mismatched is None:
                raise ValueError(f"{key[0]}:{key[1]} 上下半场相加不等于全场")
            mismatched.append(":".join(key))
            for row in (first, second):
                row.update(value=None, missing_reason="halves_do_not_add_up")
    result = []
    for half, _ in HALVES:
        for row in halves[half].values():
            row.update(
                endpoint="statistics_half",
                record_key=f"{half}:{row['record_key']}",
                period_basis=half,
                extra_time_included=False,
                eligible_90=False,
                parser_version=HALF_PARSER_VERSION,
            )
            result.append(row)
    return result


def _events(rows, identity, skipped, *, offset=0):
    result = []
    for index, raw in enumerate(rows, start=offset):
        side = _side(raw, identity)
        clock = raw.get("time", {})
        elapsed, extra = clock.get("elapsed"), clock.get("extra")
        if elapsed is not None and type(elapsed) is not int:
            raise ValueError("事件分钟须为整数或 null")
        outside = elapsed is not None and elapsed < 0
        if (outside and raw.get("type") != "Card") or (
            extra is not None and (type(extra) is not int or extra < 0)
        ):
            raise ValueError("只有牌的分钟可以为负，补时须为非负整数或 null")
        if "type" in raw and raw["type"] is None:
            if skipped is not None:
                skipped.append(
                    dict(
                        record_key=f"event:{index}",
                        reason="事件没有类型",
                        comments=raw.get("comments"),
                    )
                )
            continue
        if not isinstance(raw.get("type"), str) or not raw["type"].strip():
            raise ValueError("事件 type 缺失")
        player, assist = raw.get("player") or {}, raw.get("assist") or {}
        value = copy.deepcopy(raw)
        value["total_minute"] = None if outside or elapsed is None else elapsed + (extra or 0)
        if outside:
            value["outside_play"] = True
        result.append(
            dict(
                **_common(identity, side, "events"),
                record_key=f"event:{index}",
                event_type=raw["type"],
                detail=raw.get("detail"),
                elapsed=elapsed,
                extra=extra,
                player_id=identifier(player.get("id"), nullable=True),
                assist_id=identifier(assist.get("id"), nullable=True),
                raw_value=raw,
                value=value,
            )
        )
    return result


def _numeric_tree(value):
    if isinstance(value, dict):
        return {k: _numeric_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_numeric_tree(v) for v in value]
    if isinstance(value, str) and re.fullmatch(r"-?\d+(?:\.\d+)?%?", value):
        return float(value.rstrip("%"))
    return value


def lineup_lists(row):
    """A team-only placeholder has no squad. Only the bench may be omitted."""
    if "startXI" not in row and "substitutes" not in row:
        return None
    starters, bench = row.get("startXI"), row.get("substitutes", [])
    if not isinstance(starters, list) or not isinstance(bench, list):
        raise ValueError("阵容名单字段缺失或格式无效")
    return starters, bench


def _rosters(rows, endpoint):
    """Count IDs across both teams before accepting even the first occurrence."""
    rosters, ids = [], Counter()
    for row in rows:
        if not isinstance(row.get("team"), dict):
            raise ValueError("阵容球队字段无效")
        if endpoint == "lineups":
            squad = lineup_lists(row)
            if squad is None:
                continue
            starters, bench = squad
            entries = [("start", player) for player in starters]
            entries.extend(("bench", player) for player in bench)
        else:
            if not isinstance(row.get("players"), list):
                raise ValueError("players 字段缺失")
            entries = [("player_stats", player) for player in row["players"]]
        for _, player in entries:
            if not isinstance(player, dict) or not isinstance(player.get("player"), dict):
                raise ValueError("球员名单条目结构无效")
            pid = player["player"].get("id")
            if type(pid) is int and pid > 0:
                ids[pid] += 1
        rosters.append((row, entries))
    return rosters, ids


def _lineups(rows, identity, endpoint, captured, skipped):
    result, omissions = [], []
    seen = set()
    rosters, ids = _rosters(rows, endpoint)
    for row, entries in rosters:
        side = _side(row, identity)
        if side in seen:
            raise ValueError("阵容球队重复")
        seen.add(side)
        common = dict(
            **_common(identity, side, endpoint),
            formation=row.get("formation"),
            captured_before_kickoff=captured < identity["kickoff_utc"],
            minutes=None,
            rating=None,
            position=None,
        )
        team_row, skip_counts = None, Counter()
        if endpoint == "lineups":
            meta = {k: row.get(k) for k in ("team", "coach", "formation")}
            team_row = dict(
                **common,
                record_key=f"{side}:team",
                role="team",
                player_id=None,
                raw_value=meta,
                value=meta,
            )
            result.append(team_row)
        for position, (role, player) in enumerate(entries, start=1):
            person = player["player"]
            pid = person.get("id")
            jersey = person.get("number")
            audit_role = role
            fields = common.copy()
            if endpoint == "players":
                stats = player.get("statistics")
                if (
                    not isinstance(stats, list)
                    or len(stats) > 1
                    or any(not isinstance(s, dict) for s in stats)
                ):
                    raise ValueError("球员 statistics 结构无法唯一解释")
                games = stats[0].get("games") or {} if stats else {}
                if not isinstance(games, dict):
                    raise ValueError("球员 statistics games 结构无效")
                if jersey is None:
                    jersey = games.get("number")
                substitute = games.get("substitute")
                audit_role = (
                    "bench" if substitute is True else "start" if substitute is False else "unknown"
                )
                fields.update(
                    minutes=number(games.get("minutes"))[0],
                    rating=number(games.get("rating"))[0],
                    position=games.get("position"),
                )
            else:
                fields["position"] = person.get("pos")
            missing = type(pid) is not int or pid <= 0
            if missing or ids[pid] > 1:
                skip_counts[role] += 1
                omission = dict(
                    record_key=f"{side}:{role}:skip:{position}",
                    side=side,
                    role=audit_role,
                    name=person.get("name"),
                    number=jersey,
                )
                if not missing:
                    omission.update(reason="球员编号重复", player_id=pid)
                omissions.append(omission)
                continue
            normalized = copy.deepcopy(player)
            if endpoint == "players":
                normalized["statistics"] = _numeric_tree(stats)
            result.append(
                dict(
                    **fields,
                    record_key=f"{side}:{role}:{pid}",
                    role=role,
                    player_id=pid,
                    raw_value=player,
                    value=normalized,
                )
            )
        if team_row is not None and skip_counts:
            team_row["value"] = dict(
                team_row["value"],
                **{field: skip_counts[role] for role, field in LINEUP_SKIP_COUNTS.items()},
            )
    if skipped is not None:
        skipped.extend(omissions)
    return result


def parse_endpoint(raw, *, endpoint, fixture, captured_utc, rejected=None, skipped=None):
    """Preserve source values; infer only documented units and status-based period."""
    if endpoint not in {"statistics", "events", "lineups", "players"}:
        raise ValueError("不支持的技术数据端点")
    identity = fixture_identity(fixture)
    captured = instant(captured_utc)
    rows = envelope(raw, f"fixtures/{endpoint}", {"fixture": identity["provider_fixture_id"]})
    if endpoint in {"lineups", "players"}:
        # A bad squad identity or structure rejects the full response, including skips.
        return _lineups(rows, identity, endpoint, captured, skipped)
    if rejected is not None:
        parsed = []
        teams = Counter(
            row.get("team", {}).get("id") for row in rows if isinstance(row.get("team"), dict)
        )
        for index, row in enumerate(rows):
            try:
                side = _side(row, identity)
                if endpoint != "events" and teams[identity[f"{side}_provider_id"]] != 1:
                    raise ValueError("同一球队出现多行")
                if endpoint == "statistics":
                    parsed.extend(r for r in _statistics([row], identity) if r["side"] == side)
                else:
                    parsed.extend(_events([row], identity, skipped, offset=index))
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                rejected.append({"row_number": index + 1, "reason": str(exc)})
        if endpoint == "statistics":
            absent = {
                side for side in ("home", "away") if identity[f"{side}_provider_id"] not in teams
            }
            parsed.extend(r for r in _statistics([], identity) if r["side"] in absent)
        return parsed
    if endpoint == "statistics":
        return _statistics(rows, identity)
    return _events(rows, identity, skipped)
