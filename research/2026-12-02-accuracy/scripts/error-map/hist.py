"""Error map on walk-forward backtests (2024-07..2026-11) vs publisher closing odds."""
import glob
import json
import os
import sys
from collections import Counter, defaultdict

sys.path.append("/home/user/FOOTBALL/src")
sys.path.insert(0, "/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad/wf4/error-map/scripts")
from lib import WORK, History, calib, comp_type_fine, ll, parse, table, boot_mean_ci  # noqa: E402
from zucai.predict.seasons import season_bounds  # noqa: E402

H = History()
recs = []
skipped = Counter()
DOM = ["英超","西甲","意甲","德甲","法甲","荷甲","葡超","巴甲","英冠","法乙","美职","日职","瑞超","挪超","芬超"]
for path in [WORK + "/wfrun/" + x + ".jsonl" for x in DOM]:
    lg = os.path.basename(path)[:-6]
    for line in open(path):
        r = json.loads(line)
        if r.get("evaluation") not in (None, "backtest"):
            skipped["evaluation:" + str(r.get("evaluation"))] += 1
        if not r.get("closing"):
            skipped[lg + ":no_closing"] += 1
            continue
        row = H.match.get(r["match_id"])
        if not row:
            skipped["no_db_row"] += 1
            continue
        ko = parse(row[4])
        home, away = row[2], row[3]
        s = r["season"]
        rec = dict(match_id=r["match_id"], league=lg, season=s, kickoff=ko, m_p=r["probabilities"], k_p=r["closing"],
                   actual=r["actual"], prior=r.get("unknown_team_prior"), week=ko.isocalendar()[:2])
        try:
            lo, hi = season_bounds(s, lg)
            lo = lo.to_pydatetime()
            rec["season_games_min"] = min(H.count(home, ko, league=lg, after=lo), H.count(away, ko, league=lg, after=lo))
            # previous season
            if lg in ("瑞超", "挪超", "芬超", "美职", "巴甲", "韩职") or (lg == "日职" and s.isdigit() and len(s) == 4 and s.startswith("20")):
                prev = str(int(s) - 1)
            elif lg == "日职" and s == "2026T":
                prev = "2025"
            elif lg == "日职" and s == "2627":
                prev = "2025"  # 2026T had no promotion
            else:
                a = int(s[:2]) - 1
                prev = f"{a:02d}{(a+1)%100:02d}"
            plo, phi = season_bounds(prev, lg)
            plo, phi = plo.to_pydatetime(), phi.to_pydatetime()
            hp = H.count(home, phi, league=lg, after=plo)
            ap = H.count(away, phi, league=lg, after=plo)
            rec["promoted"] = hp == 0 or ap == 0
            rec["prev_counts"] = (hp, ap)
        except Exception as exc:  # noqa: BLE001
            skipped["season_err:" + lg + ":" + str(exc)[:40]] += 1
        rec["histlg365_min"] = min(H.count(home, ko, 365, league=lg), H.count(away, ko, 365, league=lg))
        rec["m_ll"] = ll(rec["m_p"], rec["actual"])
        rec["k_ll"] = ll(rec["k_p"], rec["actual"])
        recs.append(rec)

print("records", len(recs), dict(skipped))
print(Counter(r["league"] for r in recs))
print(Counter(r["season"] for r in recs))
tot = sum(r["m_ll"] - r["k_ll"] for r in recs)
d = [r["m_ll"] - r["k_ll"] for r in recs]
print(f"overall model {sum(r['m_ll'] for r in recs)/len(recs):.4f} closing {sum(r['k_ll'] for r in recs)/len(recs):.4f} diff {tot/len(recs):+.4f} sum {tot:+.1f}")
print("iid", boot_mean_ci(d), "week-cluster", boot_mean_ci(d, [r["week"] for r in recs]))

tables = {}


def emit(name, t):
    print(t[0]); print(); tables[name] = t[1]


wk = lambda r: r["week"]  # noqa: E731
emit("tier", table(recs, lambda r: comp_type_fine(r["league"]), "联赛层级", cluster=wk))
emit("league", table(recs, lambda r: r["league"], "联赛", cluster=wk))
emit("season", table(recs, lambda r: r["season"], "赛季", cluster=wk))


def stage(n):
    if n is None:
        return "未知"
    return "第1-5轮" if n < 5 else "第6-10轮" if n < 10 else "第11-20轮" if n < 20 else "第21轮以后"

emit("stage", table(recs, lambda r: stage(r.get("season_games_min")), "赛季阶段（两队本季已赛场次较少一方+1）",
                    order=["第1-5轮", "第6-10轮", "第11-20轮", "第21轮以后", "未知"], cluster=wk))
emit("promoted", table(recs, lambda r: "含升级/新入球队" if r.get("promoted") else ("无" if "promoted" in r else "无法判定"),
                       "升级球队", cluster=wk))
emit("promoted_stage", table(recs, lambda r: ("含升级" if r.get("promoted") else "无升级") + "·" + ("前10轮" if (r.get("season_games_min") or 0) < 10 else "10轮后"),
                             "升级球队×赛季阶段", order=["含升级·前10轮", "含升级·10轮后", "无升级·前10轮", "无升级·10轮后"], cluster=wk))
emit("prior", table(recs, lambda r: "用了未知球队先验" if r.get("prior") else "未用", "模型是否对某队用了未知球队先验", cluster=wk))


def hb(n):
    return "<10" if n < 10 else "10-19" if n < 20 else "20-29" if n < 30 else ">=30"

emit("hist", table(recs, lambda r: hb(r["histlg365_min"]), "两队近365天同联赛场数（较少一方）", order=["<10", "10-19", "20-29", ">=30"], cluster=wk))


def fav_bucket(p):
    m = max(p)
    return "<0.45" if m < 0.45 else "0.45-0.60" if m < 0.60 else "0.60-0.70" if m < 0.70 else ">=0.70"

order_f = ["<0.45", "0.45-0.60", "0.60-0.70", ">=0.70"]
emit("fav_mkt", table(recs, lambda r: fav_bucket(r["k_p"]), "强弱悬殊（收盘热门概率）", order=order_f, cluster=wk))
emit("fav_model", table(recs, lambda r: fav_bucket(r["m_p"]), "强弱悬殊（模型热门概率）", order=order_f, cluster=wk))
emit("draw", table(recs, lambda r: "平局" if r["actual"] == 1 else "非平局", "赛果：平局与非平局", cluster=wk))


def fav_outcome(r):
    f = max(range(3), key=lambda i: r["k_p"][i])
    if r["actual"] == f:
        return "收盘热门赢"
    if r["actual"] == 1:
        return "平局"
    return "收盘冷门方赢"

emit("favout", table(recs, fav_outcome, "赛果相对收盘热门", order=["收盘热门赢", "平局", "收盘冷门方赢"], cluster=wk))


def dis(r):
    x = max(abs(a - b) for a, b in zip(r["m_p"], r["k_p"]))
    return "<=0.05" if x <= 0.05 else "0.05-0.10" if x <= 0.10 else "0.10-0.20" if x <= 0.20 else ">0.20"

emit("dis", table(recs, dis, "模型与收盘概率分歧", order=["<=0.05", "0.05-0.10", "0.10-0.20", ">0.20"], cluster=wk))

print(calib(recs, "m_p", "校准：模型（历史回测）")[0])
print(calib(recs, "k_p", "校准：收盘（同一样本）")[0])
print(calib(recs, "m_p", "校准：模型 平局细分", edges=(0, 0.18, 0.21, 0.24, 0.27, 0.30, 0.33, 1.01))[0])
print(calib(recs, "k_p", "校准：收盘 平局细分", edges=(0, 0.18, 0.21, 0.24, 0.27, 0.30, 0.33, 1.01))[0])

# draw summary per league
print("league | n | model mean pD | closing mean pD | actual draw | model-actual | closing-actual")
byl = defaultdict(list)
for r in recs:
    byl[r["league"]].append(r)
for lg, rs in sorted(byl.items(), key=lambda x: -len(x[1])):
    n = len(rs)
    md = sum(r["m_p"][1] for r in rs) / n
    kd = sum(r["k_p"][1] for r in rs) / n
    ad = sum(1 for r in rs if r["actual"] == 1) / n
    print(f"{lg} | {n} | {md:.3f} | {kd:.3f} | {ad:.3f} | {md-ad:+.3f} | {kd-ad:+.3f}")
n = len(recs)
print("ALL", n, sum(r["m_p"][1] for r in recs) / n, sum(r["k_p"][1] for r in recs) / n, sum(1 for r in recs if r["actual"] == 1) / n)

# favourite-probability calibration: model vs closing on closing favourite
print("closing-fav bucket | n | closing fav p | model p same side | actual")
for lo, hi in ((0, 0.45), (0.45, 0.6), (0.6, 0.7), (0.7, 1.01)):
    rs = [r for r in recs if lo <= max(r["k_p"]) < hi]
    f = [max(range(3), key=lambda i: r["k_p"][i]) for r in rs]
    print(lo, hi, len(rs), round(sum(r["k_p"][i] for r, i in zip(rs, f)) / len(rs), 3),
          round(sum(r["m_p"][i] for r, i in zip(rs, f)) / len(rs), 3), round(sum(1 for r, i in zip(rs, f) if r["actual"] == i) / len(rs), 3))
print("model-fav bucket | n | model fav p | closing p same side | actual")
for lo, hi in ((0, 0.45), (0.45, 0.6), (0.6, 0.7), (0.7, 1.01)):
    rs = [r for r in recs if lo <= max(r["m_p"]) < hi]
    f = [max(range(3), key=lambda i: r["m_p"][i]) for r in rs]
    print(lo, hi, len(rs), round(sum(r["m_p"][i] for r, i in zip(rs, f)) / len(rs), 3),
          round(sum(r["k_p"][i] for r, i in zip(rs, f)) / len(rs), 3), round(sum(1 for r, i in zip(rs, f) if r["actual"] == i) / len(rs), 3))

json.dump({k: {str(g): v for g, v in t.items()} for k, t in tables.items()}, open(WORK + "/hist_tables.json", "w"), ensure_ascii=False, indent=1)
json.dump([{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()} for r in recs], open(WORK + "/hist_recs.json", "w"), ensure_ascii=False, default=str)
