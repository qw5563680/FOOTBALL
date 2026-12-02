"""Shared helpers for the error-map study (read-only; offline data only)."""
import bisect
import json
import math
import random
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone

BASE = "/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad"
WORK = BASE + "/wf4/error-map"
DB = WORK + "/zucai.db"
OUT = ("h", "d", "a")

COMP = {
    "欧国联": "国家队",
    "欧冠": "洲际俱乐部",
    "欧罗巴": "洲际俱乐部",
    "欧协联": "洲际俱乐部",
}
SECOND_TIER = {"英冠", "法乙", "德乙", "荷乙"}
EURO_TOP = {"英超", "西甲", "意甲", "德甲", "法甲", "荷甲", "葡超"}
CALENDAR = {"瑞超", "挪超", "芬超", "美职", "巴甲", "韩职"}


def comp_type(league):
    if league in COMP:
        return COMP[league]
    return "国内联赛"


def comp_type_fine(league):
    if league in COMP:
        return COMP[league]
    if league in EURO_TOP:
        return "国内联赛-欧洲顶级"
    if league in SECOND_TIER:
        return "国内联赛-欧洲次级"
    return "国内联赛-欧洲以外/北欧"


def parse(ts):
    ts = ts.replace("Z", "+00:00")
    d = datetime.fromisoformat(ts)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def ll(p, k):
    return -math.log(max(p[k], 1e-15))


def brier(p, k):
    return sum((p[i] - (1.0 if i == k else 0.0)) ** 2 for i in range(3))


def boot_mean_ci(vals, clusters=None, reps=2000, seed=3301):
    """95% percentile CI of the mean; cluster bootstrap if clusters given."""
    if not vals:
        return (float("nan"), float("nan"))
    rnd = random.Random(seed)
    if clusters is None:
        n = len(vals)
        means = []
        for _ in range(reps):
            s = 0.0
            for _ in range(n):
                s += vals[rnd.randrange(n)]
            means.append(s / n)
    else:
        groups = defaultdict(list)
        for v, c in zip(vals, clusters):
            groups[c].append(v)
        keys = list(groups)
        sums = [sum(groups[k]) for k in keys]
        cnts = [len(groups[k]) for k in keys]
        g = len(keys)
        means = []
        for _ in range(reps):
            s = 0.0
            c = 0
            for _ in range(g):
                j = rnd.randrange(g)
                s += sums[j]
                c += cnts[j]
            means.append(s / c)
    means.sort()
    return (means[int(0.025 * reps)], means[int(0.975 * reps) - 1])


def boot_sum_share_ci(vals, mask, reps=2000, seed=3301):
    """CI of share = sum(vals[mask]) / sum(vals) under iid match bootstrap."""
    rnd = random.Random(seed)
    n = len(vals)
    shares = []
    for _ in range(reps):
        tot = 0.0
        sub = 0.0
        for _ in range(n):
            j = rnd.randrange(n)
            tot += vals[j]
            if mask[j]:
                sub += vals[j]
        if tot > 0:
            shares.append(sub / tot)
    shares.sort()
    m = len(shares)
    return (shares[int(0.025 * m)], shares[int(0.975 * m) - 1])


def table(rows, key, title, order=None, cluster=None, show_share=True, min_n=1, reps=1000):
    """rows: dicts with m_ll, k_ll (market), m_p, k_p, actual."""
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    total = sum(r["m_ll"] - r["k_ll"] for r in rows)
    keys = order or sorted(groups, key=lambda g: -len(groups[g]))
    lines = [f"### {title}  (N={len(rows)}, 总差合计 {total:+.2f})"]
    lines.append("| 类别 | 场数 | 模型LL | 市场LL | 差(模型-市场) | 95%区间 | 差合计 | 占总差 | 模型命中 | 市场命中 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    out = {}
    for g in keys:
        rs = groups.get(g, [])
        if len(rs) < min_n:
            continue
        d = [r["m_ll"] - r["k_ll"] for r in rs]
        cl = [cluster(r) for r in rs] if cluster else None
        lo, hi = boot_mean_ci(d, cl, reps=reps)
        mll = sum(r["m_ll"] for r in rs) / len(rs)
        kll = sum(r["k_ll"] for r in rs) / len(rs)
        mh = sum(1 for r in rs if max(range(3), key=lambda i: r["m_p"][i]) == r["actual"]) / len(rs)
        kh = sum(1 for r in rs if max(range(3), key=lambda i: r["k_p"][i]) == r["actual"]) / len(rs)
        s = sum(d)
        share = s / total if total else float("nan")
        lines.append(
            f"| {g} | {len(rs)} | {mll:.4f} | {kll:.4f} | {s/len(rs):+.4f} | [{lo:+.4f}, {hi:+.4f}] | {s:+.2f} | {share*100:.0f}% | {mh*100:.1f}% | {kh*100:.1f}% |"
        )
        out[g] = dict(n=len(rs), model_ll=mll, market_ll=kll, diff=s / len(rs), lo=lo, hi=hi, sum=s, share=share, mhit=mh, khit=kh)
    return "\n".join(lines), out


def calib(rows, prob_key, title, edges=(0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.01)):
    lines = [f"### {title}"]
    res = {}
    for oi, o in enumerate(OUT):
        lines.append(f"结果 {o}: | 区间 | 场数 | 平均预测 | 实际频率 | 差(实际-预测) |")
        for lo, hi in zip(edges[:-1], edges[1:]):
            rs = [r for r in rows if lo <= r[prob_key][oi] < hi]
            if not rs:
                continue
            mp = sum(r[prob_key][oi] for r in rs) / len(rs)
            af = sum(1 for r in rs if r["actual"] == oi) / len(rs)
            se = math.sqrt(max(mp * (1 - mp), 1e-9) / len(rs))
            lines.append(f"  [{lo:.2f},{hi:.2f}) n={len(rs)} pred={mp:.3f} act={af:.3f} diff={af-mp:+.3f} (±{1.96*se:.3f})")
            res[(o, lo)] = (len(rs), mp, af)
        tot_p = sum(r[prob_key][oi] for r in rows) / len(rows)
        tot_a = sum(1 for r in rows if r["actual"] == oi) / len(rows)
        lines.append(f"  合计 n={len(rows)} 平均预测 {tot_p:.3f} 实际 {tot_a:.3f} 差 {tot_a-tot_p:+.3f}")
    return "\n".join(lines), res


class History:
    """Deduplicated finished-match history per team from the offline DB."""

    def __init__(self, db=DB):
        c = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
        q = (
            "select m.match_id, m.source, m.league, m.home_team_id, m.away_team_id, m.kickoff_utc, m.counterpart_id "
            "from matches m join results r on r.match_id = m.match_id"
        )
        seen = set()
        self.by_team = defaultdict(list)  # team -> sorted list of (kickoff, league)
        self.by_team_league = defaultdict(list)
        for mid, src, lg, h, a, ko, cp in c.execute(q):
            d = parse(ko)
            key = (d.date().isoformat(), h, a)
            if key in seen:
                continue
            seen.add(key)
            for t in (h, a):
                self.by_team[t].append(d)
                self.by_team_league[(t, lg)].append(d)
        for v in self.by_team.values():
            v.sort()
        for v in self.by_team_league.values():
            v.sort()
        self.match = {}
        for row in c.execute("select match_id, league, home_team_id, away_team_id, kickoff_utc, counterpart_id, source from matches"):
            self.match[row[0]] = row
        self.team_name = dict(c.execute("select id, name from teams"))
        c.close()

    def count(self, team, before, days=None, league=None, after=None):
        arr = self.by_team_league.get((team, league), []) if league else self.by_team.get(team, [])
        hi = bisect.bisect_left(arr, before)
        if after is not None:
            lo = bisect.bisect_left(arr, after)
        elif days is not None:
            lo = bisect.bisect_left(arr, before - timedelta(days=days))
        else:
            lo = 0
        return max(0, hi - lo)
