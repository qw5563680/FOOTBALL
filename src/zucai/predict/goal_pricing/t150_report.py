"""Strict pregame samples and the read-only T150 replay and scorecard tables."""

from collections import Counter
from datetime import timedelta
from math import expm1

from zucai.predict.base import utc
from zucai.predict.goal_pricing.evaluation import BUCKETS, _paired
from zucai.predict.goal_pricing.t150_lineup_report import render_example, render_quality

# Frozen comparison printed in the T150 task, never an input to fitting or selection.
_PREVIOUS = {
    184: "0.803 / 0.0942 / 0.0415",
    502: "0.803 / 0.0607 / 0.0307",
    19617: "0.782 / 0.0909 / 0.0430",
    1157: "0.680 / 0.0422 / 0.0248",
    497: "0.563 / 0.0070 / −0.0083",
    203376: "0.408 / 0.0043 / −0.0087",
    181812: "0.290 / 0.0286 / 0.0154",
    161897: "0.151 / 0.0165 / 0.0080",
}


_WINDOWS = (("holdout", "留出"), ("fresh", "全新"), ("combined", "合计"))


def strict_prediction(prediction):
    # Only a cutoff-visible, strictly pre-kickoff capture can set this target flag.
    slots = (prediction.get("t164_inputs") or {}).get("absence", {})
    return any(cell["known"] for cell in slots.values())


def _pair(observations, *, minimum):
    rows = [(week, {"model": left, "reference": right}) for week, left, right in observations]
    return _paired(rows, "reference", intervals=len({week for week, _ in rows}) >= minimum)


def absence_summary(blocks, primary):
    summary, coverage, teams = {}, Counter(), Counter()
    for name, rows in blocks.items():
        strict = [
            (row, week, scores)
            for row, week, scores in rows
            if strict_prediction(row["predictions"][primary])
        ]
        summary[name] = dict(
            n=len(strict),
            weeks=len({week for _, week, _ in strict}),
            pools={
                pool: _pair(
                    (
                        (week, pool_scores[primary], pool_scores["without_absences"])
                        for _, week, scores in strict
                        if primary in (pool_scores := scores.get(pool, {}))
                        and "without_absences" in pool_scores
                    ),
                    minimum=2,
                )
                for pool in BUCKETS
            },
        )
        if name != "combined":
            continue
        for row, _, _ in strict:
            teams.update(map(str, row["team_ids"]))
            inputs = row["predictions"][primary]["t164_inputs"]
            for side, flag in inputs["absence"].items():
                slot = inputs["personnel"][side]
                if "expected_lineup" in slot:
                    continue
                if slot["absence_attack"] is None or slot["absence_defense"] is None:
                    coverage["empty_sides"] += 1
                    coverage["listed_empty"] += int(flag["known"])
                for player in slot["absence_players"] or ():
                    coverage["players"] += 1
                    coverage[player["strength_basis"]] += 1
    result = dict(blocks=summary, coverage=dict(coverage), team_matches=dict(teams))
    if any("later_absences" in row["predictions"] for row, _, _ in blocks["combined"]):
        result["later"] = later_summary(blocks, primary)
    if any("later_referees" in row["predictions"] for row, _, _ in blocks["combined"]):
        result["referees"] = dict(
            blocks={name: _referee_counts(rows, primary) for name, rows in blocks.items()},
            later=later_summary(blocks, primary, "later_referees"),
        )
    return result


def _referee_counts(rows, primary):
    seen = [row["predictions"][primary]["t164_inputs"]["referee"] for row, _, _ in rows]
    return dict(
        matches=len(seen),
        named=sum(referee["name"] is not None for referee in seen),
        measured=sum(referee["matches"] > 0 for referee in seen),
    )


def later_summary(blocks, primary, shown="later_absences"):
    """Compare a display-only row on the matches whose page was found after the cutoff."""
    summary = {}
    for name, rows in blocks.items():
        used = [
            (week, scores)
            for row, week, scores in rows
            if (row["predictions"].get(shown) or {}).get("used")
        ]
        summary[name] = dict(
            n=len(used),
            weeks=len({week for week, _ in used}),
            pools={
                pool: _pair(
                    (
                        (week, scores[pool][shown], scores[pool][primary])
                        for week, scores in used
                        if {shown, primary} <= scores.get(pool, {}).keys()
                    ),
                    minimum=2,
                )
                for pool in BUCKETS
            },
        )
    return summary


def weekly_impact(rows, switched):
    strict = [
        row for row in rows if row.get("strict_absences") and utc(row["generated_utc"]) >= switched
    ]
    pools = {}
    for pool in BUCKETS:
        observations = []
        for row in strict:
            left, right = (
                row["scores"][key].get(pool) for key in ("with_absences", "without_absences")
            )
            if left is not None and right is not None:
                day = utc(row["kickoff_utc"]).date()
                observations.append(
                    (day - timedelta(days=day.weekday()), (left["log_loss"],), (right["log_loss"],))
                )
        pools[pool] = _pair(observations, minimum=4)
    return dict(start_utc=switched.isoformat(), n=len(strict), pools=pools)


def pair_text(pair):
    delta = "—" if pair["difference"] is None else f"{pair['difference']:+.5f}"
    if pair["interval"]:
        low, high = pair["interval"]
        delta += f"（95% 区间 [{low:+.5f}, {high:+.5f}]）"
    return f"{pair['n']} 场 / {pair['blocks']} 周，{delta}"


def _num(value):
    if value is None:
        return "—"
    return f"{value:.6g}" if 0 < abs(value) < 1e-6 else f"{value:.6f}"


def _example(sample, commit):
    config = "、".join(f"`{key}={value}`" for key, value in sample["configuration"].items())
    yield "### 拜仁 VS 不来梅（jc:2043538）"
    yield ""
    yield f"冻结批次 50069885477-1，截点 {sample['cutoff_utc']}，数据提交 {commit}。"
    yield (
        "对照为 12 月 18 日核对窗口在 41dbcf2d 上按 t164-pre 旧读法的试算。"
        "本次训练可用补采名单，无出场记录按零计，其他人的分量照常相加。"
        "数据提交、读法和配置都会影响差值。旧试算没列出的数用 — 表示。"
    )
    yield ""
    yield f"本次选定配置为 {config}。"
    yield ""
    yield "| 球队 | 球员（编号） | 出场占比 / 进攻分 / 防守分 | 旧试算同三项 |"
    yield "| --- | --- | --- | --- |"
    for team, name, old in (("home", "拜仁", "0.3445 / 0.1465"), ("away", "不来梅", "空")):
        side = sample["sides"][team]
        for p in side["players"]:
            previous = _PREVIOUS.get(p["player_id"], "—")
            values = " / ".join(_num(p[key]) for key in ("minutes_share", "attack", "defense"))
            label = p["name"].replace("|", "｜")
            yield f"| {name} | {label}（{p['player_id']}） | {values} | {previous} |"
        yield (
            f"| {name} | 合计（进攻 / 防守） | "
            f"{_num(side['attack'])} / {_num(side['defense'])} | {old} |"
        )
    yield ""
    yield "| 项目 | 本次 | 旧试算 |"
    yield "| --- | --- | --- |"
    yield f"| 训练场数 | {sample['matches']} | 138907 |"
    training = sample["training"]
    yield (
        "| 训练可算分量的球队场次（赛前 / 补采） | "
        f"{training['captured']} / {training['backfilled']} | — |"
    )
    yield f"| 球员分球队样本 | {sample['n_sides']} | 47448 |"
    for scope, label, old in (
        ("league", "联赛", "0.2375 / 0.2605"),
        ("nonleague", "非联赛", "0 / 3.488"),
    ):
        weights = sample["personnel"].get(scope, {})
        values = " / ".join(
            _num(weights.get(key)) for key in ("weighted_own_attack", "weighted_other_defense")
        )
        yield f"| {label}力度（本队进攻 / 对手防守） | {values} | {old} |"
    for key, label, old in (
        ("without_absences", "关掉伤停", "4.507 / 0.870"),
        ("with_absences", "带伤停", "4.091 / 0.914"),
    ):
        values = " / ".join(_num(sample["sides"][team][key]) for team in ("home", "away"))
        yield f"| {label}预期进球（拜仁 / 不来梅） | {values} | {old} |"
    yield ""


def _later_table(later, names):
    yield ""
    yield "| 窗口 | 玩法 | 场数 / UTC 周数，每场差和 95% 区间 |"
    yield "| --- | --- | --- |"
    for key, label in _WINDOWS:
        block = later[key]
        for pool, pair in block["pools"].items():
            yield (
                f"| {label}（{block['n']} 场 / {block['weeks']} 周） | "
                f"{names[pool]} | {pair_text(pair)} |"
            )


def _referees(result, weights, names):
    """How often a page names the man in time, what he is worth, and the display-only row."""
    yield ""
    yield "### 裁判"
    yield ""
    for key, label in _WINDOWS:
        block = result["blocks"][key]
        yield (
            f"- {label} {block['matches']} 场：截点前、开球前的页上写着裁判的 {block['named']} 场，"
            f"其中这个人以前的黄牌数得出的 {block['measured']} 场。其余都按普通裁判算。"
        )
    goals, home = (100 * expm1(weights.get(key, 0)) for key in ("referee_goals", "referee_home"))
    yield ""
    yield (
        "最后一个月初联赛组学到的：一个裁判平均每场比同赛事多给一张黄牌（场次少的已经往平均收），"
        f"两队进球各变 {goals:+.1f}%，主场那一边再变 {home:+.1f}%，客场那一边反过来。"
    )
    yield ""
    yield "### 只给看、不算数：后来才写上的裁判也用上"
    yield ""
    yield (
        "正式成绩只认截点前、开球前的页上写着的裁判。"
        "这里仅重算当时没写、后来才写上的比赛，黄牌照样只数截点前的。"
        "结果不算数，不参与选参或挑候选。"
        "每场差用补上裁判后的 Log Loss 减去正式值，负数表示损失降低。"
    )
    yield from _later_table(result["later"], names)


def render_absences(result, commit):
    # Loaded here, not at the top: the replay module needs the optional model engine, and
    # the scoreboard and the daily digest load this file in jobs that do not install it.
    from zucai.predict.goal_pricing.t157_replay import MARKET_NAMES

    mode = result["example"]["configuration"]["personnel_mode"]
    expected = mode == "expected"
    yield "## 猜首发" if expected else "## 伤停"
    yield ""
    if expected:
        yield "按 expected 猜首发，比较攻防与平时的差。人数和缺阵球员分量不再单独计入。"
        yield ""
        yield from render_quality(result["quality"])
    else:
        yield "伤停读法由所有者指定，按 weighted 看主力，人数两项不进回归。"
        yield ""
    yield "### 每月初学到的力度"
    yield ""
    yield "赛前和补采两列数的是训练中有名单且能算出分量的球队场次，两组共用同一批样本。"
    yield ""
    yield "| 月初（UTC） | 球员分球队样本 | 赛前 | 补采 | 分组 | 各项系数 |"
    yield "| --- | ---: | ---: | ---: | --- | --- |"
    for row in result["monthly"]:
        training = row["training"]
        for scope, label in (("league", "联赛"), ("nonleague", "非联赛")):
            weights = row["personnel"].get(scope, {})
            terms = "，".join(f"{key} {_num(value)}" for key, value in weights.items())
            yield (
                f"| {row['cutoff_utc'][:10]} | {row['n_sides']} | {training['captured']} | "
                f"{training['backfilled']} | {label} | {terms or '无训练样本'} |"
            )
    latest = result["monthly"][-1]["personnel"]["league"]
    yield ""
    for key, others, meaning in (
        (
            f"{mode}_own_attack",
            ("own_today_attack", "own_absent_minutes"),
            "本队首发进攻变化不直接影响本队进球"
            if expected
            else "本队缺阵的进攻分不会直接扣减本队进球",
        ),
        (
            f"{mode}_other_defense",
            ("other_today_defense", "other_absent_minutes"),
            "对手首发防守变化不直接影响本队进球"
            if expected
            else "对手缺阵的防守分不会直接增加本队进球",
        ),
    ):
        if latest[key] == 0 and not any(latest.get(name, 0) for name in others):
            yield f"最后一个月初联赛组 {key} 为 0，{meaning}。"
    yield ""
    yield "### 伤停带上减不带"
    yield ""
    yield (
        "只配对至少一侧有截点前可见且开球前采到名单的比赛。"
        "每场 Log Loss 差为负表示带伤停损失更低，不设过关线。"
    )
    yield ""
    yield "| 窗口 | 玩法 | 场数 / UTC 周数，每场差和 95% 区间 | 说明 |"
    yield "| --- | --- | --- | --- |"
    for key, label in _WINDOWS:
        block = result["blocks"][key]
        for pool, pair in block["pools"].items():
            note = "周数不够，区间不可靠" if pair["blocks"] < 12 else ""
            yield (
                f"| {label}（{block['n']} 场 / {block['weeks']} 周） | "
                f"{MARKET_NAMES[pool]} | {pair_text(pair)} | {note} |"
            )
    if later := result.get("later"):
        yield ""
        yield "### 只给看、不算数：后来才有的名单也用上"
        yield ""
        yield (
            "正式成绩只认周一截点前拿到的名单。这里仅重算当时两队都没有名单、后来才有的比赛。"
            "名单里可能有开球后才确认缺阵的人，成绩会偏乐观。结果不算数，不参与选参或挑候选。"
            "每场差用换名单后的 Log Loss 减去正式值，负数表示损失降低。"
        )
        yield from _later_table(later, MARKET_NAMES)
    if referees := result.get("referees"):
        yield from _referees(referees, latest, MARKET_NAMES)
    if not expected:
        c = Counter(result["coverage"])
        yield ""
        yield (
            f"严格表共缺阵 {c['players']} 人次，出场占比和球员分都量到 {c['measured']}，"
            f"无出场记录 {c['no_observed_minutes_share']}，按位置平均补 {c['position_mean']}，"
            f"按球队平均补 {c['team_mean']}。"
            f"无法补分 {c['strength_unavailable']} 人次。"
            f"整侧合计记空 {c['empty_sides']} 个球队场次，其中有名单的 {c['listed_empty']} 个。"
        )
        yield ""
    counts = result["review"]["counts"]
    yield (
        f"本赛季出错待核的球队统计 {counts['statistics']} 场、比赛事件 {counts['events']} 场、"
        f"首发 {counts['lineups']} 场、球员数据 {counts['players']} 场。"
    )
    yield ""
    yield "| 球员数据待核最多的球队（前 20） | 待核场数 | 严格表场数 |"
    yield "| --- | ---: | ---: |"
    affected = 0
    for team in result["review"]["teams"]:
        n = result["team_matches"].get(str(team["team_id"]), 0)
        affected += n
        yield f"| {team['name']} | {team['errors']} | {n} |"
    yield ""
    n = 2 * result["blocks"]["combined"]["n"]
    reach = (
        f"这些球队在严格表占 {affected}/{n} 个球队场次（{affected / n:.1%}）。"
        if n
        else "严格表暂无比赛。"
    )
    yield (
        reach + "缺少整场球员数据会让出场占比少一场依据，常用球员的占比可能偏高或偏低。"
        "这是可能波及的范围，无法由待核场数推算偏差大小。"
    )
    yield ""
    yield from (render_example if expected else _example)(result["example"], commit)
