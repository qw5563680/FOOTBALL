"""两份接口目录，登记的赛事差在哪。只读。用法：diff_cat.py <旧 apif-raw.json> <新 apif-raw.json> <league_map.json> <season_coverage.json>"""
import collections, datetime as dt, json, sys
old, new, reg, cov = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:5])
E = reg["providers"]["apif"]
def table(raw):
    out = {}
    for r in raw["response"]:
        c = str(r["league"]["id"]); S = collections.defaultdict(list)
        for s in r["seasons"]:
            f = s["coverage"]["fixtures"]
            S[s["year"]].append((s["start"], s["end"], dict(统计=f["statistics_fixtures"], 事件=f["events"], 首发=f["lineups"], 球员=f["statistics_players"], 伤停=s["coverage"]["injuries"])))
        out[c] = (r["league"]["name"], r["league"]["type"], S)
    return out
A, B = table(old), table(new); print("赛事", len(A), len(B), "登记", len(E))
name = lambda c: (E[c].get("config") or {}).get("league") or c
def scan(codes, title):
    print("==", title, len(codes)); add = gone = moved = flags = 0
    for c in codes:
        if c not in B: print("  新目录里没有", c, name(c)); continue
        if c not in A: print("  旧目录里没有", c, name(c)); continue
        if A[c][0] != B[c][0]: print("  改名", c, name(c), A[c][0], "→", B[c][0])
        for y in sorted(set(A[c][2]) | set(B[c][2])):
            a, b = A[c][2].get(y), B[c][2].get(y)
            if b and len(b) > 1: print("  同一年两份", c, name(c), y, [x[:2] for x in b])
            if b and any(x[0] > x[1] for x in b): print("  日期倒着", c, name(c), y, [x[:2] for x in b])
            if not a: add += 1; print("  多一季", c, name(c), y, b[0][:2]); continue
            if not b: gone += 1; print("  少一季", c, name(c), y, a[0][:2]); continue
            if a[0][:2] != b[0][:2]: moved += 1; print("  日期变", c, name(c), y, a[0][:2], "→", b[0][:2])
            d = [k + ("开" if b[0][2][k] else "关") for k in b[0][2] if a[0][2][k] != b[0][2][k]]
            if d: flags += 1; print("  开关变", c, name(c), y, " ".join(d))
    print("  合计 多", add, "少", gone, "日期变", moved, "开关变", flags)
scan(sorted(set(cov["leagues"]), key=int), "代码表里的赛事")
rest = [c for c in B if c in A and c not in cov["leagues"]]
print("别的赛事改名", [(c, A[c][0], B[c][0]) for c in rest if A[c][0] != B[c][0]])
print("新目录里全部日期倒着或同年两份的", [(c, B[c][0], y) for c in B for y, v in B[c][2].items() if len(v) > 1 or any(x[0] > x[1] for x in v)])
print("旧目录里的", [(c, A[c][0], y) for c in A for y, v in A[c][2].items() if len(v) > 1 or any(x[0] > x[1] for x in v)])
print("只在新", [c for c in B if c not in A], "只在旧", [c for c in A if c not in B])
