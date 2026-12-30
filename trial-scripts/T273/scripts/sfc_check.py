"""用项目自己的 grade / payout / pick_nine_multi_plan 再算一遍，并核对场次顺序。只读。"""
import json, subprocess, sys
from collections import defaultdict
R, D, OUT = sys.argv[1:4]; sys.path.insert(0, R + "/src")
from zucai.report.sfc import pick_nine_multi_plan
from zucai.sfc_backcalc import _ticket, grade, payout
show = lambda n: json.loads(subprocess.run(["git", "-C", R, "show", f"{D}:{n}"], check=True, capture_output=True).stdout)
draws = {x["issue_no"]: x for x in map(json.loads, subprocess.run(["git", "-C", R, "show", f"{D}:sfc/draws-2026.jsonl"], check=True, capture_output=True).stdout.decode().splitlines())}
M = {"3": "h", "1": "d", "0": "a", "*": "*"}; T = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
for row in json.load(open(OUT)):
    r = show(row["path"]); d = draws.get(row["issue"])
    v = (r["source"].get("official_verification") or {}); conf = [x for x in v.get("differences", ()) if x.get("status") == "conflict"]
    unmatched = [x["seq"] for x in r["rows"] if not x.get("matched_identity")]
    if not d: print(row["issue"], "还没开奖"); continue
    same = diff = 0; odd = []
    for x, m in zip(r["rows"], d["matches"]):
        assert x["seq"] == m["seq"]
        i = m.get("infohub_match_id")
        if i and str(x.get("match_id", "")).startswith("jc:"):
            if x["match_id"] == f"jc:{i}": same += 1
            else: diff += 1; odd.append((x["seq"], x["home"], x["away"], m["home_short"], m["away_short"]))
        else:
            nm = lambda s: "".join(str(s).split())
            if not (nm(x["home"])[:2] == nm(m["home_short"])[:2] or nm(x["away"])[:2] == nm(m["away_short"])[:2]): odd.append((x["seq"], x["home"], x["away"], m["home_short"], m["away_short"]))
    res = "".join(M[c] for c in d["result"].split()); line = []
    for game, legs in (("sfc", [{"seq": i + 1, "outcomes": s} for i, s in enumerate(r["combo"]["selections"])] if r.get("combo") else None), ("nine", (pick_nine_multi_plan(r) or {}).get("selections") if "pick_nine_max_lines" in r else None)):
        if not legs: line.append(f"{game} 没有方案"); continue
        n, first, second = grade(_ticket(legs), res, game); p = payout(d, game, first, second)
        k = T[(row["month"], game)]; k[0] += 1; k[1] += 2 * n; k[2] += first > 0; k[3] += p["published_gross"]; k[4] += p["published_net"]
        line.append(f"{game} {n} 注 中{first}/{second} 回 {p['published_gross']}")
    print(row["issue"], "编号同", same, "编号不同", diff, "名字要看", odd, "没认上队的场", unmatched, "冲突", len(conf), "｜", "；".join(line))
for k in sorted(T): print(k, T[k])
