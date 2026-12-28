"""T258 附一那张表：1,468 场旧比赛、131 个竞彩日。挑法和排法照单子写的（配对的先后照 daily_picks.choose）。只读，不联网。
用法：python3 -I value_ticket.py <exam_ref.py> <slim.json> <feeds.db> <jcres.json>"""
import sys
src = open(sys.argv[1], encoding="utf-8").read(); sys.argv = sys.argv[1:]
exec(src.split("# —— 第一科")[0]); exec("def show" + src.split("def show", 1)[1].split("def flat")[0])
back = lambda r, x: r["sp"][x] if r["res"] == x else 0.0
def top(p):
    b = max(p.values()); s = [x for x in "hda" if p[x] == b]; return s[0] if len(s) == 1 else None
def legs(day, line, sure, sides=("h", "d", "a")):
    L = []
    for r in days[day]:
        for x in sides:
            if line(r, x): L.append((sure(r, x), r, x)); break
    return sorted(L, key=lambda v: (-v[0], v[1]["id"]))
def run(name, line, sure):
    S, D, so, do, n, eS, eD = [], [], [], [], 0, [0, 0], [0, 0]
    for d in sorted(days):
        L = legs(d, line, sure); n += len(L); one = next((v for v in L if v[1]["one"]), None)
        if one:
            S.append((d, back(*one[1:]))); so.append(one[1]["sp"][one[2]])
            for i, f in enumerate((M, P)): eS[i] += f(*one[1:])
        pair = next(((a, b) for i, a in enumerate(L) for b in L[i + 1:] if not a[1]["teams"] & b[1]["teams"]), None)
        if pair:
            D.append((d, back(*pair[0][1:]) * back(*pair[1][1:]))); do.append(pair[0][1]["sp"][pair[0][2]] * pair[1][1]["sp"][pair[1][2]])
            for i, f in enumerate((M, P)): eD[i] += f(*pair[0][1:]) * f(*pair[1][1:])
    avg = lambda v: sum(v) / len(v) if v else 0
    print(f"\n{name}：够格 {n} 场"); show("单关", S); show("二串一", D); print(f"    平均赔率 单关 {avg(so):.2f}，二串一 {avg(do):.2f}；空着 单关 {len(days) - len(S)} 天，二串一 {len(days) - len(D)} 天；该中几次（我们／赔率） 单关 {eS[0]:.1f}／{eS[1]:.1f}，二串一 {eD[0]:.1f}／{eD[1]:.1f}")
M, P = (lambda r, x: r["model"][x]), (lambda r, x: r["price"][x])
fav = lambda r, x: x == top(r["model"])
ahead = lambda g: (lambda r, x: fav(r, x) and round(M(r, x) - P(r, x), 9) >= g)
run("本单：我们最看好的，比赔率高 10 个点以上", ahead(.10), M)
for g in (.05, .08, .12, .15): run(f"同一条线换成 {100 * g:.0f} 个点", ahead(g), M)
run("只照模型：最看好的，不管赔率", fav, M)
run("只照赔率：赔率最看好的", lambda r, x: x == top(r["price"]), P)
run("两边都看好、都过半（上一稿）", lambda r, x: fav(r, x) and x == top(r["price"]) and min(M(r, x), P(r, x)) >= .5, lambda r, x: min(M(r, x), P(r, x)))
q = [(r, x) for r in rows for x in "hda" if ahead(.10)(r, x)]
print("\n10 个点够格的", len(q), "场：我们说 %.1f，赔率说 %.1f，真赢 %.1f；每场买一注每 100 收回 %.1f" % tuple(100 * sum(v) / len(q) for v in zip(*[(M(r, x), P(r, x), r["res"] == x, back(r, x)) for r, x in q])))
near = [(r["id"], x, round(M(r, x) - P(r, x), 5), r["one"]) for r in rows for x in "hda" if fav(r, x) and .098 <= M(r, x) - P(r, x) < .102]
print("  贴着线的", near)
print("  开单关的", sum(r["one"] for r, x in q), "；分在", len({d for d in days for r in days[d] if r["one"] and any(ahead(.10)(r, x) for x in "hda")}), "天")
