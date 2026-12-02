"""Error map on production forecasts (scored.jsonl, dixon-coles rows)."""
import json
import sys
from collections import Counter

sys.path.append("/home/user/FOOTBALL/src")
sys.path.insert(0, "/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad/wf4/error-map/scripts")
from lib import BASE, WORK, OUT, History, calib, comp_type, comp_type_fine, ll, brier, parse, table, boot_mean_ci, boot_sum_share_ci  # noqa: E402
from zucai.predict.seasons import season_for  # noqa: E402

rows = [json.loads(l) for l in open(BASE + "/scored.jsonl")]
dc = [r for r in rows if r["model_name"] == "dixon-coles"]
# dedupe: latest generation before kickoff
best = {}
for r in dc:
    k = r["match_id"]
    if k not in best or r["generated_utc"] > best[k]["generated_utc"]:
        best[k] = r
dc = list(best.values())
H = History()

recs = []
for r in dc:
    mp = [r["model_probabilities"][o] for o in OUT]
    act = OUT.index(r["actual"])
    m = r.get("market") or {}
    kp = [m["probabilities"][o] for o in OUT] if m.get("probabilities") else None
    ko = parse(r["kickoff_utc"])
    row = H.match.get(r["match_id"])
    home = away = None
    if row:
        home, away = row[2], row[3]
    lg = r["league"]
    rec = dict(match_id=r["match_id"], league=lg, kickoff=ko, m_p=mp, k_p=kp, actual=act,
               day=ko.date().isoformat(), week=ko.isocalendar()[:2], home=home, away=away,
               prior=(r.get("prior_disclosure") or {}).get("used", False))
    if home is not None:
        rec["hist365_min"] = min(H.count(home, ko, 365), H.count(away, ko, 365))
        rec["histlg365_min"] = min(H.count(home, ko, 365, league=lg), H.count(away, ko, 365, league=lg))
        rec["histlg_all_min"] = min(H.count(home, ko, None, league=lg), H.count(away, ko, None, league=lg))
        s = season_for(ko, lg)
        # games already played this season in this league (deduped history)
        from zucai.predict.seasons import season_bounds
        lo, hi = season_bounds(s, lg)
        lo = lo.to_pydatetime()
        rec["season_games_min"] = min(H.count(home, ko, league=lg, after=lo), H.count(away, ko, league=lg, after=lo))
        # promoted / new to league: no league match in previous season
        try:
            prev = None
            if s.isdigit() and len(s) == 4 and lg not in ("日职",):
                if lg in ("瑞超", "挪超", "芬超", "美职", "巴甲", "韩职"):
                    prev = str(int(s) - 1)
                else:
                    a = int(s[:2]) - 1
                    prev = f"{a:02d}{(a+1)%100:02d}"
            elif lg == "日职":
                prev = "2025"
            if prev and comp_type(lg) == "国内联赛":
                plo, phi = season_bounds(prev, "日职" if lg == "日职" and prev == "2025" else lg)
                plo, phi = plo.to_pydatetime(), phi.to_pydatetime()
                hp = H.count(home, phi, league=lg, after=plo)
                ap = H.count(away, phi, league=lg, after=plo)
                rec["promoted"] = (hp == 0) or (ap == 0)
                rec["prev_counts"] = (hp, ap)
        except Exception as exc:  # noqa: BLE001
            rec["promoted_err"] = str(exc)
    recs.append(rec)

print("dedup matches", len(recs), "with market", sum(1 for r in recs if r["k_p"]))
print("db-linked", sum(1 for r in recs if r["home"] is not None))
for r in recs:
    r["m_ll"] = ll(r["m_p"], r["actual"])
    if r["k_p"]:
        r["k_ll"] = ll(r["k_p"], r["actual"])

pair = [r for r in recs if r["k_p"]]
tot = sum(r["m_ll"] - r["k_ll"] for r in pair)
print(f"paired n={len(pair)} model {sum(r['m_ll'] for r in pair)/len(pair):.4f} market {sum(r['k_ll'] for r in pair)/len(pair):.4f} diff {tot/len(pair):+.4f} sum {tot:+.2f}")
lo, hi = boot_mean_ci([r["m_ll"] - r["k_ll"] for r in pair])
print("iid CI", lo, hi)
lo, hi = boot_mean_ci([r["m_ll"] - r["k_ll"] for r in pair], [r["day"] for r in pair])
print("day-block CI", lo, hi)

out = []
def emit(t):
    print(t[0]); print(); out.append(t)

emit(table(pair, lambda r: comp_type(r["league"]), "赛事类型", order=["国内联赛", "洲际俱乐部", "国家队"]))
emit(table(pair, lambda r: comp_type_fine(r["league"]), "赛事类型（细分）"))
emit(table(pair, lambda r: r["league"], "联赛"))


def fav_bucket(p):
    m = max(p)
    return "<0.45" if m < 0.45 else "0.45-0.60" if m < 0.60 else "0.60-0.70" if m < 0.70 else ">=0.70"

order_f = ["<0.45", "0.45-0.60", "0.60-0.70", ">=0.70"]
emit(table(pair, lambda r: fav_bucket(r["k_p"]), "强弱悬殊（市场热门概率）", order=order_f))
emit(table(pair, lambda r: fav_bucket(r["m_p"]), "强弱悬殊（模型热门概率）", order=order_f))
emit(table(pair, lambda r: "平局" if r["actual"] == 1 else "非平局", "赛果：平局与非平局"))


def fav_outcome(r):
    f = max(range(3), key=lambda i: r["k_p"][i])
    if r["actual"] == f:
        return "市场热门赢"
    if r["actual"] == 1:
        return "平局"
    return "市场冷门方赢"

emit(table(pair, fav_outcome, "赛果相对市场热门", order=["市场热门赢", "平局", "市场冷门方赢"]))


def hist_bucket(n):
    if n is None:
        return "未知"
    return "<10" if n < 10 else "10-24" if n < 25 else "25-39" if n < 40 else ">=40"

emit(table(pair, lambda r: hist_bucket(r.get("hist365_min")), "两队近365天场数（较少一方，全部赛事）", order=["<10", "10-24", "25-39", ">=40", "未知"]))


def lg_hist_bucket(n):
    if n is None:
        return "未知"
    return "<10" if n < 10 else "10-29" if n < 30 else ">=30"

emit(table(pair, lambda r: lg_hist_bucket(r.get("histlg365_min")), "两队近365天同赛事场数（较少一方）", order=["<10", "10-29", ">=30", "未知"]))
dom = [r for r in pair if comp_type(r["league"]) == "国内联赛"]
emit(table(dom, lambda r: "升级/新入联赛" if r.get("promoted") else ("老牌" if "promoted" in r else "无法判定"), "国内联赛：升级球队参赛"))


def stage(n):
    if n is None:
        return "未知"
    return "前5轮" if n < 5 else "6-10轮" if n < 10 else "11轮以后"

emit(table(dom, lambda r: stage(r.get("season_games_min")), "国内联赛：赛季阶段（两队本季已赛较少一方）", order=["前5轮", "6-10轮", "11轮以后", "未知"]))


def dis(r):
    d = max(abs(a - b) for a, b in zip(r["m_p"], r["k_p"]))
    return "<=0.05" if d <= 0.05 else "0.05-0.10" if d <= 0.10 else "0.10-0.20" if d <= 0.20 else ">0.20"

emit(table(pair, dis, "模型与市场概率分歧（三项最大差）", order=["<=0.05", "0.05-0.10", "0.10-0.20", ">0.20"]))

# calibration
print(calib(pair, "m_p", "校准：模型（同场279→去重后配对样本）")[0])
print(calib(pair, "k_p", "校准：市场（同一样本）")[0])
print(calib(recs, "m_p", "校准：模型（全部去重样本）", edges=(0, 0.15, 0.2, 0.25, 0.3, 0.35, 1.01))[0])

# draw specific
for name, rs in (("all", recs), ("pair", pair)):
    md = sum(r["m_p"][1] for r in rs) / len(rs)
    ad = sum(1 for r in rs if r["actual"] == 1) / len(rs)
    print(name, "n", len(rs), "model mean p_draw", round(md, 4), "actual draw", round(ad, 4))
    if rs is pair:
        kd = sum(r["k_p"][1] for r in rs) / len(rs)
        print("  market mean p_draw", round(kd, 4))
        nd_m = sum(1 for r in rs if max(range(3), key=lambda i: r["m_p"][i]) == 1)
        nd_k = sum(1 for r in rs if max(range(3), key=lambda i: r["k_p"][i]) == 1)
        print("  draw as top pick model", nd_m, "market", nd_k)

json.dump([{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()} for r in recs],
          open(WORK + "/prod_recs.json", "w"), ensure_ascii=False, default=str)
print(Counter(r.get("promoted") for r in recs))
print([ (r["league"], r["match_id"], r.get("prev_counts")) for r in recs if r.get("promoted")])
