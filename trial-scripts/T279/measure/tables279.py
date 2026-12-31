"""附一的表，全从 real279.pkl 算，不手抄。用法：tables279.py <real279.pkl> <table.npz> <库> <出口.md>"""
import pickle, sqlite3, sys, numpy as np
Z = pickle.load(open(sys.argv[1], "rb")); info, I, O = Z["info"], Z["inner"], Z["outer"]; T = np.load(sys.argv[2]); con = sqlite3.connect(f"file:{sys.argv[3]}?mode=ro&immutable=1", uri=True)
name = dict(con.execute("select id,name from teams")); nat = np.array([i[2] for i in info]); kind = np.array([i[3] for i in info]); near = np.array([i[4] for i in info]); wk = np.array([i[5] for i in info]); lg = np.array([i[1] for i in info]); key = {i[0]: n for n, i in enumerate(info)}
ids = T["match"].astype(str); ix = np.array([key[ids[i]] for i in Z["order"]])
def gap(a, b, m, w, j):
    rng = np.random.default_rng(3301); u, inv = np.unique(w[m], return_inverse=True); pick = rng.integers(0, len(u), (2000, len(u))); d = 100 * (a[m, j] - b[m, j]); s, c = np.bincount(inv, d), np.bincount(inv); q = s[pick].sum(1) / c[pick].sum(1)
    return f"{d.mean():+.2f}（{np.quantile(q, .025):+.2f} 到 {np.quantile(q, .975):+.2f}）".replace("-", "−")
def cells(a, b, m, w): top = 100 * np.abs(a[m, 3:6] - b[m, 3:6]).max(1); return f"{gap(a, b, m, w, 0)} | {gap(a, b, m, w, 1)} | {int(b[m, 2].sum())} → {int(a[m, 2].sum())} | {top.mean():.2f}、{top.max():.1f}"
out = []; say = out.append
layers = [("里面那一层", I, np.arange(len(info))), ("最后报的 `t164-b`", {w: O["乙", w] for w in I}, ix), ("最后报的 `t164-a`", {w: O["甲", w] for w in I}, ix)]
def masks(j):
    n, t, k = nat[j], near[j], kind[j]
    return [("国家队的比赛", n), ("踢过这 22 个赛事的俱乐部", ~n & (t > 0)), ("其中联赛", ~n & (t > 0) & (k == "league")), ("其中国内杯赛", ~n & (t > 0) & (k == "cup")), ("其中解放者杯、亚冠这些", ~n & (t > 0) & ~np.isin(k, ["league", "cup"])), ("别的俱乐部", ~n & (t == 0))]
for title, L, j in layers:
    say(f"**{title}**，两样都学减都不学：\n"); say("| 哪些比赛 | 场数 | 胜平负 | 比分 | 首选对的 | 动几个点（平均、最多） |"); say("|---|---:|---|---|---|---|")
    for g, m in masks(j): say(f"| {g} | {int(m.sum()):,} | {cells(L['都学'], L['都不学'], m, wk[j])} |")
    say("")
say("**分开学**（每 100 场，胜平负；比分）：\n"); say("| 哪一层 | 国家队的比赛，只加国家队那 20 个 | 踢过的俱乐部，只加俱乐部那 22 个 |"); say("|---|---|---|")
for title, L, j in layers:
    m1, m2 = masks(j)[0][1], masks(j)[1][1]; say(f"| {title} | {gap(L['不学俱乐部'], L['都不学'], m1, wk[j], 0)}；{gap(L['不学俱乐部'], L['都不学'], m1, wk[j], 1)} | {gap(L['不学国家队'], L['都不学'], m2, wk[j], 0)}；{gap(L['不学国家队'], L['都不学'], m2, wk[j], 1)} |")
say("\n**国家队分赛事**（两样都学减都不学，30 场以上的；`t164-b`、`t164-a` 的胜平负，每 100 场）：\n"); say("| 赛事 | 场数 | `t164-b` | `t164-a` | 首选对的（`t164-b`） |"); say("|---|---:|---|---|---|")
b, a = layers[1][1], layers[2][1]; rows = []
for g in sorted(set(lg[ix][nat[ix]])):
    m = nat[ix] & (lg[ix] == g); rows.append((int(m.sum()), g, m))
for n, g, m in sorted(rows, reverse=True, key=lambda r: r[0]):
    if n >= 30: say(f"| {g} | {n} | {gap(b['都学'], b['都不学'], m, wk[ix], 0)} | {gap(a['都学'], a['都不学'], m, wk[ix], 0)} | {int(b['都不学'][m, 2].sum())} → {int(b['都学'][m, 2].sum())} |")
small = sum(n for n, g, m in rows if n < 30); say(f"\n30 场以下的 {sum(n < 30 for n, *_ in rows)} 个赛事，一共 {small} 场，没列。")
top = 100 * np.abs(I["都学"][:, 3:6] - I["都不学"][:, 3:6]).max(1); far = ~nat & (near == 0) & (top > 2)
def sides(i): return [name[t].startswith("apif:") for t in con.execute("select home_team_id,away_team_id from matches where match_id=?", (info[i][0],)).fetchone()]
s = [sides(i) for i in np.flatnonzero(far)]; say(f"\n别的俱乐部动 2 个点以上的 {int(far.sum())} 场（里面那一层）：俱世界杯 {int((lg[far] == '俱世界杯').sum())} 场，两队都是临时身份的 {sum(all(x) for x in s)} 场，至少一队是的 {sum(any(x) for x in s)} 场；剩下的 {int((~nat & (near == 0) & (top <= 2)).sum()):,} 场平均动 {top[~nat & (near == 0) & (top <= 2)].mean():.2f} 个点。")
open(sys.argv[4], "w", encoding="utf-8").write("\n".join(out) + "\n"); print("\n".join(out))
