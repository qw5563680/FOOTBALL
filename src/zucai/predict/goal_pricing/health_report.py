"""Stable Chinese views of full-model diagnostics and numeric changes."""

from collections import Counter

from zucai.predict.goal_pricing.same_level_form import WINDOWS

LABELS = {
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
    "postgame": "开球后首发",
    "absence": "伤停",
    "standings": "积分形势",
    "form": "近况",
    "next_match": "下一场",
    "neutral": "中立场",
    "matches": "训练场数",
    "reference_only": "只作参考",
    "absence_home": "主队伤停",
    "absence_away": "客队伤停",
    "years": "年份",
    "training": "训练",
    "archive": "库内",
    "targets": "目标",
    "target_counts": "目标队次",
    "training_matches": "训练场数",
    "red_lines": "红线",
    "duplicates": "重复",
    "teams": "球队",
    "coaches": "教练",
    "features": "特征",
    "reasons": "原因",
    "missing": "空值数",
    "missing_fraction": "空值比例",
    "count": "总数",
    "reconciliation": "对账",
}


def _flatten(data, prefix=()):
    if isinstance(data, dict):
        for key, value in data.items():
            yield from _flatten(value, (*prefix, key))
    elif isinstance(data, list):
        for i, value in enumerate(data):
            if isinstance(value, dict) and "match_id" in value:
                key = value["match_id"] + " " + value.get("side", "")
                yield from _flatten(value, (*prefix, key.strip()))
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
            label = " / ".join(LABELS.get(part, part) for part in key)
            rows.append(f"| {label} | {left.get(key, '—')} | {right.get(key, '—')} |")
    return "\n".join(rows) + "\n"


def _counts(values):
    return "，".join(f"{LABELS.get(k, k)} {v}" for k, v in sorted(values.items())) or "无"


def _funnel(doc):
    lines = [
        "## 2 采集、挂接、训练和目标",
        "",
        "原始页按库内比赛数，训练按截点可见的同场记录。"
        "目标按本批队次统计，技术档位、事件和球员指最近 20 场窗口内有该类记录，可同时命中多档。"
        "中立场只计明确标记。赛前首发训练栏要求有可核实的 11 人名单。横线表示该阶段不适用。",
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
                    "reference_only",
                }
                else "—"
            )
            lines.append(f"| {year} | {LABELS[key]} | {a} | {b} | {c} | {d} |")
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
        lines.append(f"- {LABELS.get(name, name)} {_counts(counts)}")
    return lines


def render(doc):
    audit = doc["red_lines"]
    archive = doc["archive"]
    lines = ["# 新模型输入体检", ""]
    if audit["violations"]:
        lines.extend([f"**红线违规 {audit['violations']}，请检查第 4 项。**", ""])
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
            lines.append(f"| {year} | {key} | {v['missing']} / {v['count']} | {ratio} |")
    for code, label in (("empty", "全年空值"), ("constant", "全年常数")):
        for year, values in sorted(doc["features"].items()):
            names = [k for k, v in sorted(values.items()) if v["state"] == code]
            lines.extend(["", f"{year} {label} " + ("、".join(names) or "无")])
    lines.extend(["", "仅核对有完整记录的场次或队次。", ""])
    for key, v in sorted(doc["reconciliation"].items()):
        lines.append(f"- {key} 可比 {v['checked']}，差异 {v.get('different', 0)}")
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
            f"涉及赛果 {teams['matches']} 场，有球队统计 {teams['technical']} 场。"
            f"连仅有事件或阵容的也计入，共 {teams['any_detail']} 场。",
            "",
            "技术行球队不在双方中 " + _counts(archive["incorrect_teams"]) + "。",
            "",
        ]
    )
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
                "按赛事 " + _counts(group["by_league"]),
                "",
                "其中身份临时 " + _counts(group["temporary_by_league"]),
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
            f"{cell['count']} 人 {cell['source']} {cell['captured']}"
            if cell["listed"]
            else cell["reason"]
        )
        upcoming = (row["next_match"] or {}).get("match_id", "—")
        rank = (row["standings"] or {}).get("rank", "—")
        lines.append(
            f"| {row['match_id']} | {row['side']} {row['team']} | {windows} | {roster} | "
            f"{row['coach']} | {upcoming} | {rank} | {'有' if row['lineup'] else '—'} |"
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
            "排除 " + _counts(doc["excluded"]),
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
        for row in doc["paths"]["matches"]:
            lines.append(
                f"- {row['match_id']} 概率最大差 {row['max_difference']:.12g}，差异字段 "
                + ("、".join(row["different_fields"]) or "无")
            )
    return "\n".join(lines) + "\n"
