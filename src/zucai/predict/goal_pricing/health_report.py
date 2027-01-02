"""Stable Chinese views of full-model diagnostics and numeric changes."""

from collections import Counter

from zucai.digest_absences import REASONS as ABSENCE_REASONS
from zucai.forecast_kickoff import REASONS as KICKOFF_REASONS
from zucai.predict.goal_pricing.manual_lists import LISTED, OUTCOMES, PROBLEM
from zucai.predict.goal_pricing.model import _ABSENCE_LIMIT
from zucai.predict.goal_pricing.same_level_form import WINDOWS
from zucai.predict.goal_pricing.t178_coefficients import PLAYER_LABELS, TEAM_LABELS

LABELS = {
    **ABSENCE_REASONS,
    **TEAM_LABELS,
    **{f"player.{name}": f"球员·{label}" for name, label in PLAYER_LABELS.items()},
    "schema_version": "格式版本",
    "trial": "模型设定",
    "motivation": "比赛动力档位",
    "player_half_life_days": "球员半衰期天数",
    "player_shrinkage_matches": "球员收缩场数",
    "regularization": "正则化强度",
    "shrinkage": "近况收缩场数",
    "stats": "技术统计",
    "xg": "预期进球档",
    "api": "接口档",
    "fd": "射门角球档",
    "none": "无技术统计",
    "players": "球员技术",
    "coach": "教练",
    "events": "事件",
    "lineup": "首发",
    "pregame": "赛前首发",
    "complete_pregame": "开球前采到完整官方首发的场数",
    "postgame": "开球后首发",
    "absence": "伤停",
    "standings": "积分形势",
    "form": "近况",
    "next_match": "下一场",
    "neutral": "中立场",
    "away_ground": "名单上的客队是东道主",
    "promotion_playoff": "升降级附加赛",
    "matches": "场数",
    "rows": "行数",
    "sides": "队次",
    "home": "主队",
    "away": "客队",
    "year": "年份",
    "team": "球队",
    "team_id": "球队编号",
    "technical_tiers": "技术档位",
    "event_pages": "有事件记录的场数",
    "windows": "近况窗口",
    "earned": "有应得进球的场数",
    "reference_only": "只作参考",
    "absence_home": "主队伤停",
    "absence_away": "客队伤停",
    "years": "年份",
    "training": "训练",
    "archive": "库内",
    "targets": "目标",
    "target_counts": "目标队次",
    "training_matches": "训练场数",
    "absence_reasons": "伤停原因",
    "listed": "有名单",
    "unknown": "未知",
    "None": "原因未记录",
    "captured": "赛前采集",
    "backfilled": "赛后补采",
    "daily_backfilled": "每日补采",
    "unusable": "名单不可用",
    "fixture_absent": "名单中没有本场",
    "no_usable_count": "缺阵人数不可用",
    "roster_not_visible": "截点前名单不可见",
    "missing_available_utc": "缺少可用时间",
    "unknown_availability_basis": "可用时间依据不明",
    "most_missing": "缺项最多的赛事",
    "unlinked": "原件未挂接",
    "linked_drops": "挂接后未单独进入训练",
    "no_match": "没有挂接比赛",
    "team_mismatch": "球队不匹配",
    "outside_training": "训练范围外",
    "not_pregame_xi": "不符合赛前首发条件",
    "different_tier_or_unavailable": "档位不同或不可用",
    "no_usable_input": "没有可用输入",
    "same_match": "同场合并",
    "no_visible_90_minute_stats": "缺少截点前可用的常规时间统计",
    "no_usable_page": "没有可用整页",
    "not_marked_neutral": "未标记为中立场",
    "no_unique_proven_schedule": "没有唯一可核实的赛程",
    "no_table_at_cutoff": "截点时没有积分榜",
    "no_coach_id": "缺少教练编号",
    "no_eligible_appearance": "没有符合条件的出场记录",
    "no_verified_pregame_xi": "缺少已核实的赛前首发",
    "missing_identity": "缺少比赛身份",
    "not_before_kickoff": "已到开球时间",
    **KICKOFF_REASONS,
    "competition_not_in_training": "训练中没有该赛事",
    "red_lines": "红线",
    "results": "赛果",
    "technical": "技术数据",
    "team_blanks": "球队统计空值",
    "after_cutoff": "训练越界",
    "target_after_cutoff": "目标越界",
    "monday_backfills": "按周一可知的补录",
    "official_lineups": "赛前确认首发队次",
    "violations": "违规数",
    "duplicates": "重复",
    "same_order": "同主客同日",
    "reversed": "主客对调",
    "teams": "球队",
    "crosscheck": "球队反查",
    "pending": "待核",
    "split_groups": "未并组",
    "classes": "分类",
    "blocked": "规矩挡着的原因",
    "manual": "要人看的原因",
    "friendly": "两场都是友谊赛",
    "under40": "不到40小时",
    "friendly40": "不到40小时且都是友谊赛",
    "distinct": "已证实分队的同名组",
    "bindings": "在用对照",
    "other_matches": "别的来源未取消的比赛",
    "unverified": "身份未核实而未参加训练",
    "split": "重号球队数",
    "split_matches": "重号涉及的全部比赛数",
    "automatic_pending": "程序自己认待并组数",
    "review": "要人看",
    "groups": "组数",
    "identities": "编号数",
    "approved_pending": "有批准仍有未排除存量的编号数",
    "temporary": "身份临时",
    "any_detail": "有统计、事件或阵容的场数",
    "by_year": "按年份",
    "by_league": "按赛事",
    "by_reason": "按原因",
    "temporary_by_league": "身份临时按赛事",
    "incorrect_teams": "技术行球队不在比赛双方中",
    "match_stats": "球队统计",
    "match_events": "比赛事件",
    "match_lineups": "阵容",
    "links": "接口登记",
    "unresolved": "未登记",
    "since_registered": "最后一条拒绝但后来已登记",
    "unlinked_injuries": "伤停未挂接",
    "coaches": "教练",
    "records": "记录数",
    "same_name_id_pairs": "同队同名不同编号对数",
    "transitions": "相邻两场编号变化次数",
    "same_name_transitions": "相邻两场同名换编号次数",
    "transitions_by_year": "按年统计编号变化次数",
    "same_name_by_year": "按年统计同名换编号次数",
    "coach_changed": "换帅",
    "coach_unchanged": "未换帅",
    "coach_unknown": "教练状态未知",
    "changed": "换帅",
    "unchanged": "未换帅",
    "features": "特征",
    "context": "场况",
    "rest_days": "休息天数",
    "recent14": "近14天场数",
    "season_games": "赛季场数",
    "new_coach_first_five": "新教练前五场",
    "coach_state": "教练状态",
    "own_goals": "乌龙球",
    "penalties": "点球",
    "missing_n": "缺阵人数",
    "official": "官方确认",
    "neutral_venue": "中立场",
    "attack_ratio": "进攻比率",
    "defense_ratio": "防守比率",
    "played": "已赛场数",
    "remaining": "剩余场数",
    "points": "积分",
    "rank": "排名",
    "gap_leader": "榜首分差",
    "gap_europe": "欧战区分差",
    "gap_relegation": "降级区分差",
    "season_progress": "赛季进度",
    "leader_pressure": "争冠压力",
    "europe_pressure": "欧战资格压力",
    "relegation_pressure": "保级压力",
    "mathematically_no_stakes": "理论上已无争夺目标",
    "no_stakes": "无争夺目标权重",
    "days": "间隔天数",
    "kind": "赛事类型",
    "reasons": "原因",
    "missing": "空值数",
    "missing_fraction": "空值比例",
    "count": "总数",
    "reconciliation": "对账",
    "unblocked_shots": "射门（不算被封堵的）",
    "goals": "进球",
    "checked": "可比数",
    "different": "差异数",
    "metadata": "基础信息",
    "corpus": "加载数据",
    "history": "历史比赛",
    "total": "合计",
    "paths": "每日与回放对照",
    "categories": "按原因分组",
    "reader_difference": "读法不同",
    "frozen_incomplete": "冻结时数据不全、后来补上",
    "other": "其他",
    "capped_counts": "封顶前人数",
    "max_difference": "概率最大差",
    "over_tolerance": "超出容差的场数",
    "hand_lists": "手写名单与积分榜",
    "official_standings": "对官方积分榜",
    "awarded_results": "判出来的比分清单",
    "entries": "清单条数",
    "effective": "生效条数",
    "kinds": "按种类",
    "not_played": "没踢",
    "abandoned": "没踢满",
    "overturned": "踢完改判",
    "extra_time": "加时算进了比分",
    "unknown_90": "九十分钟比分查不到",
    "wrong_team": "记错了队",
    "swapped_pages": "两队写反的页",
    "xi": "首发名单",
    "problems": "要处理条数",
    "problem_counts": "各项要处理条数",
    "adjustments": "官方调整",
    "conferences": "美职分区名单",
    "venues": "中立场表",
    "league_tables": "积分榜",
    "items": "逐条",
    "seasons": "赛季数",
    "editions": "届次规则数",
    "fixtures": "单场规则数",
    "stops": "停表",
    "never_formed": "没成过表",
    "found": "库里那场",
    "change": "加扣分",
    "home_id": "主队编号",
    "away_id": "客队编号",
    "actual_teams": "出现队数",
    "expected_teams": "配置队数",
    "most_played": "踢得最多的队已赛场数",
    "added_inputs": "新加的几样",
    "bench": "写了替补席的队次",
    "video": "有录像裁判记录的场数",
    "sent_off": "有球员编号的红牌",
    "stitched": "换人和进球拼得通的场数",
    "on_pitch": "在场攻防分",
    "stints": "段数",
    "goals_per_side": "一队一场的进球",
    "extra_man": "多一个人多进的球",
    "absent_minutes": "缺阵的人平时踢多少",
    "average": "平均缺几个踢满的人",
    "transfers": "转会",
    "left": "平均走了几个踢满的人",
    "joined": "平均来了几个踢满的人",
    "halves": "上下半场",
    "with_halves": "有上下半场分开的数",
    "referees": "裁判",
    "men": "认出的裁判",
    "named": "写着裁判",
    "early": "开球前就写着",
    "measured": "这个人以前的黄牌数得出",
    "lowest": "每场多给几张，最少",
    "mean": "平均",
    "highest": "最多",
}
_STATUS = {"ok": "照常", LISTED: "只列", PROBLEM: "要处理"}
_KINDS = {"result": "改判", "points": "加扣分", "playoff": "附加赛不进表"}


def _label(key):
    if key in LABELS:
        return LABELS[key]
    for suffix, description in (("_linked", "已挂接"), ("_missing", "缺失")):
        metric = key.removesuffix(suffix)
        if metric != key and metric in LABELS:
            return f"{LABELS[metric]}（{description}）"
    parts = key.split(".")
    if len(parts) == 3 and parts[0] == "form":
        return f"近{parts[1]}场·{LABELS.get(parts[2], parts[2])}"
    return "·".join(LABELS.get(part, part) for part in parts)


def _change_label(path):
    parts = []
    for index, name in enumerate(path):
        parent = path[index - 1] if index else None
        # Match identifiers and league names are data, even when they resemble a field.
        if parent in {"targets", "matches", "by_league", "temporary_by_league"} or (
            path[:2] == ("training", "most_missing") and index == 3
        ):
            parts.append(name)
        elif name == "matches" and path[0] == "training":
            parts.append("训练场数")
        elif name == "matches" and parent == "paths":
            parts.append("逐场")
        elif name == "count" and parent == "absence":
            parts.append("缺阵人数")
        else:
            parts.append(_label(name))
    return " / ".join(parts)


def _flatten(data, prefix=()):
    if isinstance(data, dict):
        for key, value in data.items():
            yield from _flatten(value, (*prefix, key))
    elif isinstance(data, list):
        for i, value in enumerate(data):
            if isinstance(value, dict) and "match_id" in value:
                path = (*prefix, value["match_id"])
                if "side" in value:
                    path = (*path, value["side"])
                yield from _flatten(value, path)
            elif isinstance(value, dict):
                yield from _flatten(value, (*prefix, str(i)))
    elif type(data) in (int, float):
        yield prefix, data


def changes(before, after):
    if before["schema_version"] != after["schema_version"]:
        raise ValueError("体检格式版本不一致")
    rows = ["| 项目 | 改前 | 改后 |", "| --- | ---: | ---: |"]
    left, right = map(lambda data: dict(_flatten(data)), (before, after))
    for key in sorted(left.keys() | right.keys()):
        if key[0] != "resources" and left.get(key) != right.get(key):
            label = _change_label(key)
            rows.append(f"| {label} | {left.get(key, '—')} | {right.get(key, '—')} |")
    return "\n".join(rows) + "\n"


def _counts(values, *, label=_label):
    return "，".join(f"{label(k)} {v}" for k, v in sorted(values.items())) or "无"


def _funnel(doc):
    lines = [
        "## 2 采集、挂接、训练和目标",
        "",
        "开球前采到完整官方首发（同一份回答，主客各 11 人）"
        f" {doc['archive'].get('complete_pregame', '—')} 场。",
        "",
        "原始页按库内比赛数，训练按截点可见的同场记录。"
        "目标按本批队次统计，技术档位、事件和球员指最近 20 场窗口内有该类记录，可同时命中多档。"
        "中立场只计明确标记，名单上的客队是东道主的另算一行。"
        "升降级附加赛只教两队强弱，进球水平和主场优势另记一栏。"
        "赛前首发训练栏要求有可核实的 11 人名单。横线表示该阶段不适用。",
        "",
        "| UTC 年 | 项目 | 采到 | 挂上 | 训练读到 | 目标读到 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    raw = doc["archive"]["years"]
    training = doc["training"]["years"]
    targets = doc["target_counts"]
    for year in sorted(set(raw) | set(training) | set(targets)):
        source = raw.get(year, {})
        train = training.get(year, {})
        batch = targets.get(year, {})
        for key in (
            "matches",
            "stats",
            "xg",
            "api",
            "fd",
            "none",
            "events",
            "coach",
            "players",
            "lineup",
            "pregame",
            "postgame",
            "absence",
            "absence_home",
            "absence_away",
            "standings",
            "next_match",
            "form",
            "reference_only",
            "neutral",
            "away_ground",
            "promotion_playoff",
        ):
            captured = key in {
                "stats",
                "xg",
                "api",
                "fd",
                "events",
                "coach",
                "players",
                "lineup",
                "pregame",
                "postgame",
                "absence",
            }
            a = source.get(key, 0) if captured else "—"
            b = source.get(key + "_linked", 0) if captured else "—"
            c = train.get(key, 0) if key not in {"postgame", "lineup"} else "—"
            d = (
                batch.get(key, 0)
                if key
                in {
                    "form",
                    "stats",
                    "xg",
                    "api",
                    "fd",
                    "players",
                    "events",
                    "pregame",
                    "absence",
                    "standings",
                    "next_match",
                    "coach",
                    "neutral",
                    "away_ground",
                    "reference_only",
                }
                else "—"
            )
            label = LABELS["training_matches" if key == "matches" else key]
            lines.append(f"| {year} | {label} | {a} | {b} | {c} | {d} |")
    for stage, label in (("unlinked", "原件未挂接"), ("linked_drops", "挂接后未单独进入训练")):
        lines.extend(["", label + "的原因按年份统计。", ""])
        for year, counts in sorted(doc["training"][stage].items()):
            lines.append(f"- {year} 年 {_counts(counts)}")
        if not doc["training"][stage]:
            lines.append("无")
    lines.extend(["", "训练行未读到的原因按年份统计。", ""])
    for year, reasons in sorted(doc["training"]["reasons"].items()):
        lines.append(f"- {year} 年 {_counts(reasons)}")
    lines.extend(["", "最近四年缺项最多的赛事，每项最多列 20 个。", ""])
    for name, counts in sorted(doc["training"]["most_missing"].items()):
        lines.append(f"- {_label(name)} {_counts(counts, label=str)}")
    return lines


def _team(name, number):
    return f"{name}（队号 {number}）"


def _game(row):
    """The stored game behind a reported row, with both names and numbers."""
    if "home_id" not in row:
        return ""
    return f"{_team(row['home'], row['home_id'])}对{_team(row['away'], row['away_id'])}"


def _outcome(row):
    return f"{_STATUS[row['status']]}：{OUTCOMES[row['outcome']][1]}"


def _official_standings(result):
    yield ""
    yield "### 对官方积分榜"
    yield ""
    if result is None:
        yield "没给官方表，没对。"
        return
    yield "，".join(f"{kind} {n} 季" for kind, n in sorted(result["counts"].items())) + "。"
    for item in result["unused"]:
        yield f"- 已查清条目用不上了：{item['league']} {item['season']}，{item['note']}。"
    for season in result["seasons"]:
        if season["outcome"] == "一样":
            continue
        yield f"- {season['league']} {season['season']}，{season['outcome']}。" + season.get(
            "reason", ""
        )
        if item := season.get("exception"):
            yield f"  - {item['note']}（{'、'.join(item['evidence'])}）"
        for side, label in (("official", "官方"), ("ours", "本库")):
            for row in season[side]:
                local = f"（库中 {row['local_name']}）" if side == "official" else ""
                yield (
                    f"  - {label} {row['name']}（{row['team_id']}）{local}，{row['played']} 场，"
                    f"{row['points']} 分，进 {row['goals_for']} 球，失 {row['goals_against']} 球。"
                )
        for i, diff in enumerate(season.get("point_differences", ())):
            yield (
                f"  - 官方 {season['official'][i]['name']} 减本库 {season['ours'][i]['name']}，"
                f"相差 {diff:+d} 分。"
            )


def _hand_lists(lists):
    counts = lists["problem_counts"]
    lines = [
        "## 9 手写名单与积分榜",
        "",
        f"要处理 {lists['problems']} 条：" + _counts(counts) + "。",
        "",
        f"### 官方调整（{len(lists['adjustments'])} 条）",
        "",
        "| 赛事 | 赛季 | 种类 | 比赛编号或队名 | 生效时刻 | 结果 |",
        "|---|---|---|---|---|---|",
    ]
    notes = []
    for row in lists["adjustments"]:
        subject = row["team"] if row["kind"] == "points" else row["match"]
        lines.append(
            f"| {row['league']} | {row['season']} | {_KINDS[row['kind']]} | {subject} | "
            f"{row.get('effective_utc', '不适用')} | {_outcome(row)} |"
        )
        if row["status"] != PROBLEM:
            continue
        written = (
            f"清单写的队名 {row['team']}"
            if row["kind"] == "points"
            else f"清单写的主队 {row['home']}、客队 {row['away']}"
        )
        if "found" in row:
            written += f"；库里那场 {row['found']['match']} 是{_game(row['found'])}"
        if "team_id" in row:
            written += f"；库里是队号 {row['team_id']}"
        for name, numbers in row.get("candidates", {}).items():
            found = "、".join(map(str, numbers)) or "没有"
            written += f"；本季叫 {name} 的队号 {found}"
        notes.append(f"- {row['league']} {row['season']} {subject}：{written}。")
    lines.extend(["", *(notes or ["要处理的：无。"])])

    groups = lists["conferences"]
    lines.extend(["", f"### 美职分区名单（查了 {groups['seasons']} 季）", ""])
    for row in groups["items"]:
        where = f"比赛 {row['match']}（{_game(row)}）的" if "match" in row else "名单上的"
        lines.append(f"- {_outcome(row)}。{row['league']} {row['season']} {where} {row['name']}")
    if not groups["items"]:
        lines.append("要处理的和只列的：无。")

    venues = lists["venues"]
    lines.extend(
        [
            "",
            f"### 中立场表（届次规则 {venues['editions']} 条，单场规则 {venues['fixtures']} 条）",
            "",
        ]
    )
    for row in venues["items"]:
        if row["rule"] == "edition":
            subject = (
                f"{row['league']} {row['edition']}"
                f"（{row['start_beijing']} 至 {row['end_beijing']}）"
            )
        else:
            subject = f"{row['league'] or '不限赛事'} {row['date_beijing']} " + "对".join(
                row["teams"]
            )
        if "name" in row:
            subject += f" 东道主 {row['name']}"
        lines.append(f"- {_outcome(row)}。{subject}")
    if not venues["items"]:
        lines.append("没有规则，没有要处理的。")

    tables = lists["league_tables"]
    lines.extend(
        [
            "",
            f"### 积分榜（查了 {tables['seasons']} 季）",
            "",
            f"停表 {len(tables['stops'])} 次，没成过表 {len(tables['never_formed'])} 季，"
            "全算要处理。停表和离线核对命令同一个数法。",
        ]
    )
    if tables["stops"]:
        lines.extend(
            [
                "",
                "| 赛事 | 赛季 | 停在哪个时间点 | 哪一场 | 原因 | 恢复 |",
                "|---|---|---|---|---|---|",
            ]
        )
    for row in tables["stops"]:
        game = f"{row['match']} {_game(row)}".strip() if row["match"] else "—"
        lines.append(
            f"| {row['league']} | {row['season']} | {row['at']} | {game} | {row['reason']} | "
            f"{row['restored'] or '没恢复'} |"
        )
    if tables["never_formed"]:
        lines.extend(
            [
                "",
                "| 赛事 | 赛季 | 出现队数 / 配置队数 | 最后一次出错的比赛 | 原因 |",
                "|---|---|---|---|---|",
            ]
        )
    for row in tables["never_formed"]:
        game = f"{row['match']} {_game(row)}".strip() if row["match"] else "—"
        lines.append(
            f"| {row['league']} | {row['season']} | {row['actual_teams']} / "
            f"{row['expected_teams']} | {game} | {row['reason']} |"
        )
    return lines


def _awarded(awarded):
    idle = [row for row in awarded["items"] if row["reason"] is not None]
    return [
        "",
        "### 判出来的比分",
        "",
        f"清单 {awarded['entries']} 条，生效 {awarded['effective']} 条。",
        *(f"- 没生效：{row['match']}，{row['reason']}。" for row in idle),
    ]


def _crosscheck_lines(teams):
    audit = teams["crosscheck"]
    groups = audit["split_groups"]
    yield f"重号未并共 {groups['total']} 组，按赛事和接口编号计。"
    reasons = {"规矩挡着": groups["blocked"], "要人看": groups["manual"]}
    for name, n in groups["classes"].items():
        yield f"- {name} {n} 组。"
        for reason, number in sorted(reasons.get(name, {}).items()):
            yield f"  - {reason} {number} 组。"
    yield ""
    p = audit["pending"]
    yield f"- 两支当一支待核，正式球队绑多个编号 {p['正式球队绑多个编号']} 支。"
    yield (
        f"- 开球相隔不到 48 小时 {p['相隔不到48小时']} 对，"
        f"其中两场都是友谊赛 {audit['friendly']} 对。"
        f"不到 40 小时 {audit['under40']} 对，其中两场都是友谊赛 {audit['friendly40']} 对。"
    )
    yield f"- 同一来源同场重复待核 {p['同场重复']} 对。"
    yield f"- 三小时内对手不同待核 {p['三小时内对手不同']} 对队号。"
    yield (
        f"- 别的来源有而接口在同赛事没有的待核 {p['别的来源有而接口没有']} 支，"
        "按赛事、来源、球队计。"
    )
    if audit["audit_present"]:
        yield f"- 接口编号跨国或跨洲待核 {p['跨国或跨洲']} 个。"
        yield (
            f"- 接口一队两号待核，同国同名不同号 {p['同国同名不同号']} 组，"
            f"已另扣有分队证据的 {audit['distinct']} 组。"
        )
        bindings = audit["bindings"]
        other = audit["other_matches"]
        yield (
            f"- 在用对照 {sum(bindings.values())} 条，{_counts(bindings)}。"
            f"对不上待核 {p['在用对照对不上']} 条，索引指向别队待核 {p['索引指向别队']} 条。"
        )
        yield (
            f"- 别的来源未取消 {sum(other.values())} 场，其中接口有该赛事 "
            f"{sum(other.values()) - other['接口没有该赛事']} 场。{_counts(other)}。"
            f"只有一队相同待核 {p['只有一队相同']} 场。"
        )
    else:
        yield "- 没有接口逐场审计，跨国跨洲、同国同名、在用对照与跨来源同场核对暂不能统计。"
    if "unverified" in teams:
        omitted = teams["unverified"]
        yield (
            f"- 接口比赛因一方身份未核实而未参加训练 {omitted['total']} 场。"
            f"按赛事分列为{_counts(omitted['by_league'])}。"
        )
    yield ""


def _swapped(pages):
    return [
        "",
        f"两队写反、读的时候调过来的：首发名单 {pages['xi']} 页，球员数据 {pages['players']} 页。",
    ]


def _added(added):
    names = ("bench", "event_pages", "video", "sent_off", "stitched")
    lines = [
        "",
        "## 10 替补席、红牌和在场时进几个丢几个",
        "",
        "| UTC 年 | " + " | ".join(map(_label, names)) + " |",
        "|---|" + "---:|" * len(names),
    ]
    for year, counts in sorted(added["years"].items()):
        cells = [str(counts.get(name, 0)) for name in names]
        if any(counts.values()):
            lines.append(f"| {year} | " + " | ".join(cells) + " |")
    lines.extend(["", f"{added['month_utc'][:7]} 用的在场攻防分 " + _counts(added["on_pitch"])])
    missing = added["absent_minutes"]
    if missing["sides"]:
        lines.extend(
            [
                "",
                f"有缺阵名单、最近十场里又有五场上场时间的 {missing['sides']} 队次，"
                f"平均缺 {missing['average']:.2f} 个踢满的人。",
            ]
        )
    moves = added["transfers"]
    if "reason" in moves:
        return [*lines, "", f"转会没数：{moves['reason']}。"]
    names = ("sides", "left", "joined")
    lines.extend(
        [
            "",
            f"转会名单 {moves['rows']} 条。名单里有这支队、最近半年又有三场看得清首发的：",
            "",
            "| UTC 年 | " + " | ".join(map(_label, names)) + " |",
            "|---|" + "---:|" * len(names),
        ]
    )
    for year, found in sorted(moves["years"].items()):
        lines.append(f"| {year} | {found['sides']} | {found['left']:.2f} | {found['joined']:.2f} |")
    return lines


def _halves(found):
    if found is None:
        return []  # A document from before this input.
    if "reason" in found:
        return ["", f"上下半场没数：{found['reason']}。"]
    names = ("matches", "with_halves")
    return [
        "",
        "训练比赛里，上下半场分开的数：",
        "",
        "| UTC 年 | " + " | ".join(map(_label, names)) + " |",
        "|---|" + "---:|" * len(names),
        *(
            f"| {year} | " + " | ".join(str(counts[name]) for name in names) + " |"
            for year, counts in sorted(found["years"].items())
        ),
    ]


def _referees(found):
    if found is None:
        return []  # A document from before this input.
    if "reason" in found:
        return ["", f"裁判没数：{found['reason']}。"]
    names = ("matches", "named", "early", "measured", "lowest", "mean", "highest")
    lines = [
        "",
        f"训练比赛里一共认出 {found['men']} 个裁判：",
        "",
        "| UTC 年 | " + " | ".join(map(_label, names)) + " |",
        "|---|" + "---:|" * len(names),
    ]
    for year, counts in sorted(found["years"].items()):
        cells = [
            "—" if value is None else f"{value:+.2f}" if isinstance(value, float) else str(value)
            for value in map(counts.get, names)
        ]
        lines.append(f"| {year} | " + " | ".join(cells) + " |")
    return lines


def render(doc):
    audit = doc["red_lines"]
    archive = doc["archive"]
    lines = ["# 新模型输入体检", ""]
    if audit["violations"]:
        lines.extend([f"**红线违规 {audit['violations']}，请检查第 4 项。**", ""])
    lists = doc["hand_lists"]
    comparison = doc.get("official_standings")
    if comparison is not None:
        counts = {**lists["problem_counts"], "official_standings": comparison["problems"]}
        lists = dict(lists, problem_counts=counts, problems=sum(counts.values()))
    lines.extend(
        [
            f"**手写名单和积分榜要处理 {lists['problems']} 条，请检查第 9 项。**"
            if lists["problems"]
            else "手写名单和积分榜：没有要处理的。",
            "",
        ]
    )
    lines.extend(
        [
            f"批次 {doc['batch_id']}，截点 {doc['as_of_utc']}。"
            f"训练 {doc['training_matches']} 场，目标 {len(doc['targets'])} 队次。",
            "",
            f"代码 `{doc['code_commit']}`，数据库 SHA256 `{doc['database_sha256']}`。",
            "",
            "## 1 读取清单",
            "",
            "数据库表 " + "、".join(sorted(doc["inventory"]["tables"])) + "。",
            "",
            "完整指标按读取可用性统计，是否进入所选配置由参数决定。",
            "",
            "、".join(doc["inventory"]["features"]),
            "",
            *_funnel(doc),
            "",
            "## 3 特征与对账",
            "",
            "| 年份 | 特征 | 缺失 / 分母 | 空值比例 |",
            "| --- | --- | ---: | ---: |",
        ]
    )
    for year, values in sorted(doc["features"].items()):
        for key, v in sorted(values.items()):
            ratio = f"{v['missing_fraction']:.2%}" if v["count"] else "—"
            lines.append(f"| {year} | {_label(key)} | {v['missing']} / {v['count']} | {ratio} |")
    for code, label in (("empty", "全年空值"), ("constant", "全年常数")):
        for year, values in sorted(doc["features"].items()):
            names = [_label(k) for k, v in sorted(values.items()) if v["state"] == code]
            lines.extend(["", f"{year} {label} " + ("、".join(names) or "无")])
    lines.extend(["", "仅核对有完整记录的场次或队次。", ""])
    for key, v in sorted(doc["reconciliation"].items()):
        lines.append(f"- {_label(key)} 可比 {v['checked']}，差异 {v.get('different', 0)}")
    lines.extend(
        [
            "",
            "## 4 时间与市场红线",
            "",
            f"- 各项最晚可知时间 {_counts(audit['latest_utc'])}",
            f"- 训练越界 {_counts(audit['after_cutoff'])}",
            f"- 目标越界 {_counts(audit['target_after_cutoff'])}",
            f"- 周一补录口径 {_counts(audit['monday_backfills'])}",
            f"- 赛前确认首发队次 {_counts(audit['official_lineups'])}",
            "- 市场字段 " + ("、".join(audit["market_fields"]) or "无"),
            "",
            "## 5 重复和身份",
            "",
            "同主客同日 "
            + str(doc["duplicates"]["same_order"]["count"])
            + " 对，主客对调 "
            + str(doc["duplicates"]["reversed"]["count"])
            + " 对。",
        ]
    )
    coaches = archive["coaches"]
    teams = archive["teams"]
    lines.extend(
        [
            "",
            f"教练 {coaches['records']} 条，同队同名不同编号 {coaches['same_name_id_pairs']} 对。"
            f"相邻两场编号变化 {coaches['transitions']} 次，其中"
            f"姓名相符 {coaches['same_name_transitions']} 次。",
            "",
            f"临时球队 {teams['temporary']} 个，重号 {teams['split']} 个。"
            f"本赛事有批准仍有未排除存量的编号 {teams['approved_pending']} 个。"
            f"涉及赛果 {teams['matches']} 场，有球队统计 {teams['technical']} 场。"
            f"连仅有事件或阵容的也计入，共 {teams['any_detail']} 场。",
            "",
            "技术行球队不在双方中 " + _counts(archive["incorrect_teams"]) + "。",
            "",
        ]
    )
    if "automatic_pending" in teams:
        lines.append(
            f"重号涉及全部比赛 {teams['split_matches']} 场。"
            f"程序自己认、尚未并队 {teams['automatic_pending']} 组。"
        )
        for reason, counts in sorted(teams["review"].items()):
            lines.append(
                f"- 要人看（{reason}）{counts['groups']} 组，{counts['identities']} 个编号。"
            )
        lines.append("")
    if "crosscheck" in teams:
        lines.extend(_crosscheck_lines(teams))
    for key, label in (("by_year", "年份"), ("by_league", "赛事")):
        lines.append(f"重号涉及的比赛按{label}分列，每项为有赛果场数 / 其中有技术场数。")
        lines.extend(
            [
                "",
                "，".join(
                    f"{name} {v['matches']}/{v['technical']}"
                    for name, v in sorted(teams[key].items())
                )
                or "无",
                "",
            ]
        )
    if not archive["links"]["audit_present"]:
        lines.extend(["未找到接口登记审计，以下登记数仅表示本次没有可统计的记录。", ""])
    for kind, label in (("unresolved", "未登记"), ("since_registered", "最后一条拒绝但后来已登记")):
        group = archive["links"][kind]
        lines.extend(
            [
                f"{label} {group['total']} 场，其中身份临时 {group['temporary']} 场。"
                + _counts(group["by_reason"]),
                "",
            ]
        )
        lines.extend(
            [
                "按赛事 " + _counts(group["by_league"], label=str),
                "",
                "其中身份临时 " + _counts(group["temporary_by_league"], label=str),
                "",
            ]
        )
    injuries = archive["unlinked_injuries"]
    lines.extend(
        [
            f"伤停未挂接 {injuries['matches']} 场、{injuries['rows']} 行。",
            "",
            "按赛事（场数 / 行数） "
            + (
                "，".join(
                    f"{k} {v['matches']}/{v['rows']}"
                    for k, v in sorted(injuries["by_league"].items())
                )
                or "无"
            ),
            "",
            "## 6 目标逐队",
            "",
            "| 比赛 | 球队 | 近况场数 / 有技术（6、10、15、20） | 伤停 | 教练 "
            "| 下一场 | 排名 | 首发 |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    for row in doc["targets"]:
        windows = "，".join(
            f"{w['count']}/{w['technical']}" for w in (row["windows"][str(n)] for n in WINDOWS)
        )
        cell = row["absence"]
        roster = (
            f"{cell['count']} 人 {_label(cell['source'] or 'unknown')} {cell['captured']}"
            if cell["listed"]
            else _label(cell["reason"] or "unknown")
        )
        upcoming = (row["next_match"] or {}).get("match_id", "—")
        rank = (row["standings"] or {}).get("rank", "—")
        lines.append(
            f"| {row['match_id']} | {_label(row['side'])} {row['team']} | {windows} | {roster} | "
            f"{_label(row['coach'])} | {upcoming} | {rank} | {'有' if row['lineup'] else '—'} |"
        )
    missing = Counter()
    for values in doc["target_counts"].values():
        missing.update(
            {k.removesuffix("_missing"): v for k, v in values.items() if k.endswith("_missing")}
        )
    lines.extend(
        [
            "",
            "目标缺项队次 " + _counts(missing),
            "",
            "排除 "
            + _counts(
                {match: _label(reason) for match, reason in doc["excluded"].items()}, label=str
            ),
            "",
            "## 7 资源",
            "",
            "各段耗时（秒） " + _counts(doc["resources"]["seconds"]),
            "",
            f"进程峰值 {doc['resources']['peak_bytes'] / 1e9:.3f} GB。",
            "",
            "## 8 每天与回放路径",
            "",
        ]
    )
    if doc["paths"] is None:
        lines.append("未启用 --paths。")
    else:
        paths = doc["paths"]
        lines.append("，".join(f"{_label(key)} {n} 场" for key, n in paths["categories"].items()))
        for row in paths["matches"]:
            category = _label(row["category"]) if row["category"] else "一致"
            reasons = "、".join(
                f"{_label(side)} {reason}" for side, reason in row["frozen_reasons"].items()
            )
            lines.append(
                f"- {row['match_id']} 概率最大差 {row['max_difference']:.12g}，差异字段 "
                + ("、".join(row["different_fields"]) or "无")
                + f"，{category}"
                + (f"（{reasons}）" if reasons else "")
            )
            for side, raw in row["capped_counts"].items():
                lines.append(
                    f"  - 人数超过 {_ABSENCE_LIMIT}：{row['match_id']} {_label(side)}，原数 {raw}"
                )
    lines.extend(
        [
            "",
            *_hand_lists(lists),
            *_official_standings(comparison),
            *_awarded(doc["awarded_results"]),
        ]
    )
    lines.extend(_swapped(doc["swapped_pages"]))
    lines.extend(_added(doc["added_inputs"]))
    lines.extend(_halves(doc["added_inputs"].get("halves")))
    lines.extend(_referees(doc["added_inputs"].get("referees")))
    return "\n".join(lines) + "\n"
