"""Post-prediction starting XI validation. No labels enter the forecast inputs."""

import json
from collections import Counter, defaultdict

from zucai.predict.base import utc
from zucai.predict.goal_pricing.absence_history import SIDES
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.predict.goal_pricing.t164_expected_lineup import formation

LABELS = {
    "all": "全部",
    "known": "有名单",
    "unknown": "无名单",
    "captured": "赛前",
    "backfilled": "补采",
    "league": "联赛",
    "uefa": "欧战",
    "cup": "杯赛",
    "national": "国家队",
    "other": "其他",
}


class Quality:
    def __init__(self):
        self.coverage = Counter()
        self.hits = defaultdict(Counter)
        self.bins = [Counter() for _ in range(10)]
        self.returns = self.found = self.shapes = self.correct = 0
        self.squared = 0.0

    def add(self, league, info, actual, lines, *, source=None):
        known = info["roster_known"]
        if known:
            self.coverage[info["reason"] or info["source"]] += 1
        if info["source"] != "predicted" or len(actual) != 11:
            return
        truth = set(actual)
        xi = set(info["starters"])
        groups = ["all", competition_kind(league), "known" if known else "unknown"]
        if source and known:
            groups.append("captured" if source == "captured" else "backfilled")
        for group in groups:
            self.hits[group].update(
                n=1,
                expected=len(truth & xi),
                previous=len(truth.intersection(info["previous"])),
                without_missing=len(truth.intersection(info["without_missing"])),
            )
        returning = truth.intersection(info["returning"])
        self.returns += len(returning)
        self.found += len(returning & xi)
        if len(lines) == 11:
            self.shapes += 1
            self.correct += int(formation(lines.values()) == info["formation"])
        for p in info["candidates"]:
            prob = p["probability"]
            label = int(p["player_id"] in truth)
            self.bins[min(int(prob * 10), 9)].update(n=1, actual=label, probability=prob)
            self.squared += (label - prob) ** 2

    def summary(self):
        n = sum(b["n"] for b in self.bins)
        rate = sum(b["actual"] for b in self.bins) / n if n else None

        def mean(row, key):
            return row[key] / row["n"] if row["n"] else None

        return dict(
            coverage=dict(self.coverage),
            groups={
                k: dict(
                    n=row["n"],
                    **{
                        field: mean(row, field)
                        for field in ("expected", "previous", "without_missing")
                    },
                )
                for k, row in self.hits.items()
            },
            returns=[self.found, self.returns],
            formation=[self.correct, self.shapes],
            bins=[
                dict(n=b["n"], probability=mean(b, "probability"), actual=mean(b, "actual"))
                for b in self.bins
            ],
            n=n,
            brier=self.squared / n if n else None,
            constant=rate * (1 - rate) if n else None,
        )


def actual_lineup(players, row, side, end):
    members = players._members(row, end)
    lineup = players._lineup(members, side, end)
    apps = players._appearances(members, side, row["kickoff_utc"], end)
    xi = lineup.players if lineup else tuple(p.player for p in apps if p.starter)
    lines = {p.player: p.position for p in apps if p.player in xi and p.position}
    if lineup:
        lines.update(lineup.positions)
    return xi, lines


def replay_quality(worker, end, path, primary):
    """Open the labels only after model selection and all forecast writes."""
    # The weekly scorecard imports this module without the replay dependencies.
    from zucai.predict.goal_pricing.t164_selection import FRESH_START, HOLDOUT_START

    truth = {r["match_id"]: r for r in worker.fixtures(HOLDOUT_START, end)}
    reports = {key: Quality() for key in ("holdout", "fresh", "combined")}
    players = worker._player_history()
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            fixture = truth[row["match_id"]]
            block = "holdout" if fixture["kickoff_utc"] < utc(FRESH_START) else "fresh"
            slots = row["predictions"][primary]["t164_inputs"]["personnel"]
            for side in SIDES:
                actual, lines = actual_lineup(players, fixture, side, end)
                for name in (block, "combined"):
                    reports[name].add(row["league"], slots[side]["expected_lineup"], actual, lines)
    return {k: v.summary() for k, v in reports.items()}


def _number(value):
    return "—" if value is None else f"{value:.5f}"


def _ratio(pair):
    a, b = pair
    return f"{a}/{b}（{a / b:.1%}）" if b else "无样本"


def render_quality(summary):
    yield "只在实际首发完整且由程序猜出首发的同一批球队场次上比较。官方首发单列。"
    yield ""
    yield "| 窗口 | 范围 | 队次 | 猜对人数 | 照搬上一场 | 不去掉缺阵 |"
    yield "| --- | --- | ---: | ---: | ---: | ---: |"
    names = {"holdout": "留出", "fresh": "全新", "combined": "合计"}
    for key, item in summary.items():
        for group, label in LABELS.items():
            if row := item["groups"].get(group):
                yield (
                    f"| {names[key]} | {label} | {row['n']} | {row['expected']:.3f} | "
                    f"{row['previous']:.3f} | {row['without_missing']:.3f} |"
                )
    yield ""
    for key, item in summary.items():
        coverage = item["coverage"]
        detail = "、".join(
            f"{reason} {n}"
            for reason, n in sorted(coverage.items())
            if reason not in {"official", "predicted"}
        )
        yield (
            f"- {names[key]}伤好回来猜中 {_ratio(item['returns'])}，"
            f"阵型猜中 {_ratio(item['formation'])}。"
            f"有名单共 {sum(coverage.values())} 队次，猜出 {coverage.get('predicted', 0)}，"
            f"官方 {coverage.get('official', 0)}，猜不出分项为{detail or '零'}。"
            f"把握 Brier {_number(item['brier'])}，平均首发率基线 {_number(item['constant'])}。"
        )
    yield ""
    yield "| 窗口 | 把握区间 | 平均把握 | 实际首发率 | 人次 |"
    yield "| --- | --- | ---: | ---: | ---: |"
    for key, item in summary.items():
        for i, b in enumerate(item["bins"]):
            yield (
                f"| {names[key]} | {i / 10:.1f}–{(i + 1) / 10:.1f} | {_number(b['probability'])} | "
                f"{_number(b['actual'])} | {b['n']} |"
            )
    yield ""


def render_example(sample, commit):
    yield "### 拜仁 VS 不来梅（jc:2043538）"
    yield ""
    yield f"冻结批次 50069885477-1，截点 {sample['cutoff_utc']}，数据提交 {commit}。"
    yield ""
    for key, name in (("home", "拜仁"), ("away", "不来梅")):
        side = sample["sides"][key]
        info = side["lineup"]
        yield f"#### {name}"
        yield ""
        if info.get("candidates"):
            yield "| 候选人（编号） | 线 | 首发把握 |"
            yield "| --- | --- | ---: |"
            for p in sorted(info["candidates"], key=lambda p: (-p["probability"], p["player_id"]))[
                :15
            ]:
                label = (p["name"] or "未记录").replace("|", "｜")
                yield f"| {label}（{p['player_id']}） | {p['line']} | {p['probability']:.4f} |"
            yield ""
        if info["reason"]:
            yield f"猜不出首发（{info['reason']}）。"
        else:

            def people(field, info=info):
                return (
                    "、".join(
                        (info.get("names", {}).get(str(p)) or str(p)).replace("|", "｜")
                        for p in info.get(field, ())
                    )
                    or "无"
                )

            method = "官方" if info["source"] == "official" else "猜的"
            yield f"{method}首发 {info['formation']}，{people('starters')}。"
            yield (
                f"本来会首发但缺阵的是{people('would_start')}，顶上来的是{people('replacements')}。"
            )
        yield (
            f"相对平时进攻差 {_number(side['attack'])}，"
            f"防守差 {_number(side['defense'])}（负数表示变弱）。"
        )
        yield ""
    yield "对照取任务单「坑二」最终版读法试算（e09c2a3d，带人数项），两列均为主队 / 客队。"
    yield ""
    yield "| 预期进球 | 猜首发 | 看主力 |"
    yield "| --- | --- | --- |"
    for key, label, old in (
        ("without_absences", "不带", "4.554 / 0.873"),
        ("with_absences", "带上", "4.340 / 0.859"),
    ):
        goals = " / ".join(_number(sample["sides"][side][key]) for side in SIDES)
        yield f"| {label} | {goals} | {old} |"
    yield ""
