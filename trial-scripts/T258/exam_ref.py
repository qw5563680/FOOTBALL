"""T257 参考数法：大考加两科（抓冷门；单关、二串一）。只读，不联网。口径写死在这里，先定后算。
用法：python3 -I exam_ref.py <逐场概率.json> <feeds.db> <官方赛果页合并.json> [模型名]
逐场概率：[{id, k, h, a, <模型>: {had: {h,d,a}}}]。模型名默认 t148-v1；大考以前别的模型不许算。
对场：官方页的主队全称／简称、客队全称／简称，和库里 teams.name／aliases 一字不差；同主客；开球的北京日期和官方比赛日相差不超过 2 天；只对上唯一一场才算。
竞彩日：从场次编号的「周几」推，取不晚于官方比赛日的最近那一天（和竞彩清单 business_date 对过 711 场，全一样）。
赔率＝官方赛果页上停售前最后一个胜平负固定奖金；赔率自己的概率＝倒数除以三项倒数之和。
"""
import collections, datetime as dt, json, random, sqlite3, sys
slim, db, res = sys.argv[1:4]; MODEL = sys.argv[4] if len(sys.argv) > 4 else "t148-v1"
START, FLOOR, HALF, VALUE, HOT, SHARE, SEED, DRAWS = "2026-07-01", 1.20, .5, 1.05, .5, .2, 3301, 2000
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
names = collections.defaultdict(set)
for i, n, al in con.execute("select id,name,aliases from teams"):
    for x in [n, *json.loads(al or "[]")]: names[x].add(i)
M = {r[0]: r for r in con.execute("select match_id,home_team_id,away_team_id,kickoff_utc from matches")}
G = {g["id"]: g for g in json.load(open(slim)) if g.get(MODEL)}
idx = collections.defaultdict(list)
beijing = lambda k: (dt.datetime.fromisoformat(k.replace("Z", "+00:00")) + dt.timedelta(hours=8)).date()
for i in G:
    if i in M: idx[M[i][1], M[i][2]].append((beijing(M[i][3]), i))
def sale_day(r):
    d = dt.date.fromisoformat(r["matchDate"]); return d - dt.timedelta((d.weekday() - "一二三四五六日".index(r["matchNumStr"][1])) % 7)
rows, note, unmatched = [], collections.Counter(), collections.Counter()
for r in sorted(json.load(open(res)), key=lambda r: r["matchId"]):
    if r["matchDate"] < START: continue
    note["官方比赛"] += 1
    if r["poolStatus"] != "Payout" or not all(r[x] for x in "hda") or r["winFlag"] not in tuple("HDA"): note["没开奖或没赔率"] += 1; continue
    H = names[r["allHomeTeam"]] | names[r["homeTeam"]]; A = names[r["allAwayTeam"]] | names[r["awayTeam"]]; d = dt.date.fromisoformat(r["matchDate"])
    hit = {i for h in H for a in A for k, i in idx.get((h, a), []) if abs((k - d).days) <= 2}
    if len(hit) != 1: note["没对上"] += 1; unmatched[r["leagueNameAbbr"]] += 1; continue
    g = G[hit.pop()]; sp = {x: float(r[x]) for x in "hda"}; s = sum(1 / v for v in sp.values())
    if r["sectionsNo999"] != f'{g["h"]}:{g["a"]}': note["比分不一样"] += 1; continue
    rows.append(dict(id=g["id"], n=r["matchId"], day=sale_day(r).isoformat(), sp=sp, price={x: 1 / sp[x] / s for x in "hda"}, model={x: g[MODEL]["had"][x] for x in "hda"},
        res=r["winFlag"].lower(), one=str(r["bettingSingle"]) == "1", back=1 / s, teams={M[g["id"]][1], M[g["id"]][2]}))
days = collections.defaultdict(list)
for r in rows: days[r["day"]].append(r)
print(dict(note), "对上", len(rows), "竞彩日", len(days), "开单关", sum(r["one"] for r in rows), "平均返还 %.4f" % (sum(r["back"] for r in rows) / len(rows)))
print("没对上的赛事", unmatched.most_common(12))
top = lambda p: [x for x in "hda" if p[x] == max(p.values())]
# —— 第一科 抓冷门。尺子：竞彩停售前最后一个赔率；另拿库里存的收盘平均价当参考尺子
fav = lambda r: max("ha", key=lambda x: r["price"][x]); up = lambda r: r["res"] != fav(r); big = lambda r: r["res"] not in (fav(r), "d"); cnt = lambda f, c: sum(map(f, c))
def upsets(title, rows):
    hot = [r for r in rows if r["price"][fav(r)] > HOT]; n = round(len(hot) * SHARE); pick = lambda key: sorted(hot, key=lambda r: (key(r), r["id"]))[:n]
    print(f"{title}：{len(rows)} 场里一边倒 {len(hot)} 场，冷 {cnt(up, hot)}（大冷 {cnt(big, hot)}），赔率自己算该冷 {sum(1 - r['price'][fav(r)] for r in hot):.1f}")
    a, b = pick(lambda r: r["model"][fav(r)]), pick(lambda r: r["price"][fav(r)])
    print(f"  第一样 各报 {n} 场：{MODEL} 抓到 {cnt(up, a)}（大冷 {cnt(big, a)}），赔率抓到 {cnt(up, b)}（大冷 {cnt(big, b)}），两边一样的 {len({r['id'] for r in a} & {r['id'] for r in b})}，闭着眼 {n * cnt(up, hot) / len(hot):.1f}")
    c = pick(lambda r: r["model"][fav(r)] - r["price"][fav(r)]); q = [1 - r["price"][fav(r)] for r in c]; dist = [1.0]
    for p in q: dist = [(dist[k] if k < len(dist) else 0) * (1 - p) + (dist[k - 1] * p if k else 0) for k in range(len(dist) + 1)]
    need = next(k for k in range(n + 2) if sum(dist[k:]) <= .05)
    print(f"  第二样 {n} 场：真冷 {cnt(up, c)}（大冷 {cnt(big, c)}），赔率自己算 {sum(q):.1f}，要到 {need} 场才算明显；{MODEL} 自己算 {sum(1 - r['model'][fav(r)] for r in c):.1f}")
upsets("竞彩赔率", rows)
closing = {m: (h, d, a) for m, h, d, a in con.execute("select match_id,h,d,a from closing_odds where bookmaker='Avg' and pool='had'")}
twin = collections.defaultdict(list)  # 同一场在库里的另一行（counterpart_id，两个方向都认）
for m, c in con.execute("select match_id,counterpart_id from matches where counterpart_id is not null"): twin[m].append(c); twin[c].append(m)
other = []
for g in G.values():
    q = next((closing[m] for m in [g["id"], *sorted(twin[g["id"]])] if m in closing and all(closing[m])), None)
    if q:
        inv = [1 / float(x) for x in q]; other.append(dict(id=g["id"], price=dict(zip("hda", (x / sum(inv) for x in inv))), model={x: g[MODEL]["had"][x] for x in "hda"}, res="h" if g["h"] > g["a"] else "a" if g["h"] < g["a"] else "d"))
upsets("收盘平均价（参考）", other)
# —— 第二科 单关、二串一。每一注投 1；并列最高的平分
def show(name, bets):  # bets: [(竞彩日, 收回)]
    if not bets: print(f"  {name}：0 注"); return
    by = collections.defaultdict(lambda: [0, 0.0])
    for d, v in bets: by[d][0] += 1; by[d][1] += v
    cells = [by[d] for d in sorted(by)]; rnd = random.Random(SEED); draws = []
    for _ in range(DRAWS):
        s = [rnd.choice(cells) for _ in cells]; draws.append(sum(x[1] for x in s) / sum(x[0] for x in s))
    draws.sort(); print(f"  {name}：{len(bets):,} 注，中 {sum(v > 0 for _, v in bets):,}，每 100 收回 {100 * sum(v for _, v in bets) / len(bets):.1f}（{100 * draws[int(DRAWS * .025)]:.0f}—{100 * draws[int(DRAWS * .975) - 1]:.0f}），有注的 {len(by)} 天")
def flat(r, who): t = top(r[who]); return sum(r["sp"][x] for x in t if x == r["res"]) / len(t)
single = lambda r, x: r["sp"][x] if r["res"] == x else 0.0
for who, label in (("model", MODEL), ("price", "赔率")):
    print(label)
    show("① 每场买首选", [(r["day"], flat(r, who)) for r in rows]); show("① 只算开单关的", [(r["day"], flat(r, who)) for r in rows if r["one"]])
    if who == "model":
        value = [(r, x) for r in rows for x in [max("hda", key=lambda x: r["model"][x] * r["sp"][x])] if r["model"][x] * r["sp"][x] > VALUE]
        show("② 觉得划算才买", [(r["day"], single(r, x)) for r, x in value]); show("② 只算开单关的", [(r["day"], single(r, x)) for r, x in value if r["one"]])
    two, pairs = [], []
    for d in sorted(days):
        L = sorted(((r[who][t[0]], r, t[0]) for r in days[d] for t in [top(r[who])] if len(t) == 1), key=lambda v: (-v[0], v[1]["id"]))
        back = [single(r, x) for _, r, x in L]
        if len(L) > 1: two.append((d, back[0] * back[1]))
        pairs += [(d, back[i] * back[j]) for i in range(len(L)) for j in range(i)]
    show("③ 每天最有把握的两场串一组", two); show("③ 当天两两全串", pairs)
    if who == "model":
        S, D, blank1, blank2 = [], [], 0, 0
        for d in sorted(days):
            L = []
            for r in days[d]:
                m, p = top(r["model"]), top(r["price"])
                if len(m) == len(p) == 1 and m == p and r["sp"][m[0]] >= FLOOR and min(r["model"][m[0]], r["price"][m[0]]) >= HALF: L.append((min(r["model"][m[0]], r["price"][m[0]]), r, m[0]))
            L.sort(key=lambda v: (-v[0], v[1]["id"])); one = next((v for v in L if v[1]["one"]), None)
            if one: S.append((d, single(one[1], one[2])))
            pair = next(((L[i], L[j]) for j in range(1, len(L)) for i in range(j) if not L[i][1]["teams"] & L[j][1]["teams"]), None)
            if pair: D.append((d, single(*pair[0][1:]) * single(*pair[1][1:])))
        show("④ 日报那种：单关", S); show("④ 日报那种：二串一", D); print(f"  ④ 空着的：单关 {len(days) - len(S)} 天，二串一 {len(days) - len(D)} 天，一共 {len(days)} 天")
print(f"闭着眼买：单关 {100 * sum(r['back'] for r in rows) / len(rows):.1f}，开单关的 {100 * sum(r['back'] for r in rows if r['one']) / sum(r['one'] for r in rows):.1f}，二串一约 {100 * (sum(r['back'] for r in rows) / len(rows)) ** 2:.1f}")
