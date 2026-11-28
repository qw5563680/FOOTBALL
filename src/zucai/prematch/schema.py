"""Allowlisted regular-time football facts shared by collection, replay and the model."""

import hashlib
import json
import math
import re
from datetime import UTC

from zucai.sources.apif_stats import instant

SIDES = ("home", "away")
METRICS = {
    "attacks": "进攻次数",
    "dangerous_attacks": "危险进攻次数",
    "possession": "控球率",
    "shots": "总射门",
    "shots_on_target": "射正",
    "shots_off_target": "射偏（不含封堵）",
    "shots_blocked": "本队射门被封堵",
    "shots_inside_box": "禁区内射门",
    "shots_outside_box": "禁区外射门",
    "big_chances": "绝佳机会",
    "big_chances_missed": "错失绝佳机会",
    "expected_goals": "xG",
    "non_penalty_xg": "非点球xG",
    "passes": "传球次数",
    "passes_accurate": "成功传球",
    "pass_accuracy": "传球成功率",
    "key_passes": "关键传球",
    "long_balls": "长传次数",
    "long_ball_accuracy": "长传成功率",
    "crosses": "传中次数",
    "cross_accuracy": "传中成功率",
    "dribbles": "过人尝试",
    "dribbles_won": "成功过人",
    "dribble_accuracy": "过人成功率",
    "possessions_lost": "丢失球权",
    "one_on_ones_won": "1对1成功（不可用全部对抗代替）",
    "tackles": "抢断次数",
    "tackles_won": "成功抢断",
    "tackle_accuracy": "抢断成功率",
    "interceptions": "拦截",
    "clearances": "解围",
    "saves": "扑救",
    "corners": "全场角球",
    "first_half_corners": "上半场角球",
    "offsides": "越位",
    "fouls": "犯规",
    "free_kicks": "获得的任意球",
    "yellow_cards": "黄牌",
    "red_cards": "红牌",
}
CONTEXT = {
    "missing_n": "确认缺阵总人数",
    "questionable_n": "存疑总人数",
    "missing_last_starters_n": "上场首发中确认缺阵人数",
    "suspended_n": "适用本场的停赛人数",
    "confirmed_starter_changes": "本场官宣首发相对上场实际首发的更换人数",
    "expected_rotation_n": "有具体赛前出处的预计轮换人数",
    "ineligible_n": "本场不具备注册或参赛资格的人数",
    "neutral_venue": "核实中立场为1、非中立场为0",
    "official_matches_prior_7d": "开球前七日踢完的正式比赛数",
    "extra_time_matches_prior_10d": "开球前十日踢过加时的正式比赛数",
}
NOTE_TOPICS = {"tactics", "venue", "travel", "schedule", "coach", "eligibility", "lineup"}
IDENTITY = ("match_id", "league", "home", "away", "kickoff_utc")
PERCENT = {k for k in METRICS if k.endswith("accuracy")} | {"possession"}
XG = {"expected_goals", "non_penalty_xg"}


def stamp(value):
    return instant(value).astimezone(UTC).isoformat()


def encoded(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def sha(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def fixture(row):
    return {k: stamp(row[k]) if k == "kickoff_utc" else row[k] for k in IDENTITY}


def physical(row):
    return (row["league"], row["home"], row["away"], stamp(row["kickoff_utc"]))


def numeric(key, value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        return False
    if key in PERCENT:
        return value <= 100
    if key == "neutral_venue":
        return value in (0, 1)
    if key in ("confirmed_starter_changes", "missing_last_starters_n", "expected_rotation_n"):
        return value.is_integer() and value <= 11 if isinstance(value, float) else value <= 11
    return key in XG or int(value) == value


def formal(league):
    return (
        isinstance(league, str)
        and bool(league.strip())
        and not re.search(r"(?<![a-z])u[ -]?(?:1[5-9]|2[0-3])(?![0-9])", league.casefold())
        and not any(
            part in league.casefold()
            for part in (
                "友谊",
                "热身",
                "青年",
                "预备",
                "friendly",
                "friendlies",
                "youth",
                "reserve",
                "u-21",
                "u21",
            )
        )
        and league != "国际赛"
    )


def cell(value, provider, **evidence):
    return {"value": value, "provider": provider, **evidence}


def slots(fields):
    return {key: None for key in fields}
