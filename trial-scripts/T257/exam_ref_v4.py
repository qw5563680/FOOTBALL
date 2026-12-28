"""T257 参考数法：大考加两科（抓冷门；单关、二串一）。只读，不联网。口径写死在这里，先定后算。
用法：python3 -I exam_ref.py <逐场概率.json> <feeds.db> <官方赛果页合并.json> [模型名]
逐场概率（slim.py 出的）：[{id, k 开球, c 截点, h, a, <模型>: {had: {h,d,a}}}]。模型名默认 t148-v1；大考以前别的模型不许算。
官方比赛：只数比赛日落在产物头一场到最后一场（开球的北京日期）之间的。
对场：官方页的主队全称／简称、客队全称／简称，和库里 teams.name／aliases 一字不差；同主客；开球的北京日期和官方比赛日相差不超过 2 天；只对上唯一一场才算。
竞彩日：从场次编号的「周几」推，取不晚于官方比赛日的最近那一天（和竞彩清单 business_date 对过 711 场，全一样）。
赔率＝官方赛果页上停售前最后一个胜平负固定奖金；赔率自己的概率＝倒数除以三项倒数之和。
"""
import collections, datetime as dt, json, random, sqlite3, sys
slim, db, res = sys.argv[1:4]; MODEL = sys.argv[4] if len(sys.argv) > 4 else "t148-v1"
AHEAD, VALUE, HOT, SHARE, SEED, DRAWS = .10, 1.05, .5, .2, 3301, 2000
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
START, END = (f(beijing(g["k"]) for g in G.values()).isoformat() for f in (min, max))
# 程序不认识的队＝截点以前，库里还没有一场知道赛果的比赛（results.available_utc 早于截点）。正式预测那时用默认实力，T258 不挑
first = {}
for h, a, k in con.execute("select m.home_team_id,m.away_team_id,r.available_utc from matches m join results r on r.match_id=m.match_id where r.available_utc is not null"):
    k = dt.datetime.fromisoformat(k.replace("Z", "+00:00")); k = k if k.tzinfo else k.replace(tzinfo=dt.timezone.utc)
    for t in (h, a): first[t] = min(first.get(t, k), k)
def known(g):
    cut = dt.datetime.fromisoformat(g["c"].replace("Z", "+00:00")); return all(t in first and first[t] < cut for t in M[g["id"]][1:3])
def sale_day(r):
    d = dt.date.fromisoformat(r["matchDate"]); return d - dt.timedelta((d.weekday() - "一二三四五六日".index(r["matchNumStr"][1])) % 7)
rows, note, unmatched = [], collections.Counter(), collections.Counter()
for r in sorted(json.load(open(res)), key=lambda r: r["matchId"]):
    if not START <= r["matchDate"] <= END: continue
    note["官方比赛"] += 1
    if r["poolStatus"] != "Payout" or not all(r[x] for x in "hda") or r["winFlag"] not in tuple("HDA"): note["没开奖或没赔率"] += 1; continue
    H = names[r["allHomeTeam"]] | names[r["homeTeam"]]; A = names[r["allAwayTeam"]] | names[r["awayTeam"]]; d = dt.date.fromisoformat(r["matchDate"])
    hit = {i for h in H for a in A for k, i in idx.get((h, a), []) if abs((k - d).days) <= 2}
    if len(hit) != 1: note["没对上"] += 1; unmatched[r["leagueNameAbbr"]] += 1; continue
    g = G[hit.pop()]; sp = {x: float(r[x]) for x in "hda"}; s = sum(1 / v for v in sp.values())
    if r["sectionsNo999"] != f'{g["h"]}:{g["a"]}': note["比分不一样"] += 1; continue
    rows.append(dict(id=g["id"], n=r["matchId"], day=sale_day(r).isoformat(), sp=sp, price={x: 1 / sp[x] / s for x in "hda"}, model={x: g[MODEL]["had"][x] for x in "hda"},
        res=r["winFlag"].lower(), one=str(r["bettingSingle"]) == "1", known=known(g), back=1 / s, teams={M[g["id"]][1], M[g["id"]][2]}))
days = collections.defaultdict(list)
for r in rows: days[r["day"]].append(r)
print(dict(note), "对上", len(rows), "竞彩日", len(days), "开单关", sum(r["one"] for r in rows), "有不认识的队", sum(not r["known"] for r in rows), "平均返还 %.4f" % (sum(r["back"] for r in rows) / len(rows)), START, "到", END)
print("没对上的赛事", unmatched.most_common(12))
top = lambda p: [x for x in "hda" if p[x] == max(p.values())]
# —— 第一科 抓冷门。尺子：竞彩停售前最后一个赔率；另拿库里存的收盘平均价当参考尺子
fav = lambda r: max("ha", key=lambda x: r["price"][x]); up = lambda r: r["res"] != fav(r); big = lambda r: r["res"] not in (fav(r), "d"); cnt = lambda f, c: sum(map(f, c))
def line(chances):  # 照赔率的概率，纯靠运气到这么多场的机会不到二十分之一的最小场数
    dist = [1.0]
    for p in chances: dist = [(dist[k] if k < len(dist) else 0) * (1 - p) + (dist[k - 1] * p if k else 0) for k in range(len(dist) + 1)]
    return next(k for k in range(len(dist) + 1) if sum(dist[k:]) <= .05)
def upsets(title, rows):
    hot = [r for r in rows if r["price"][fav(r)] > HOT]; n = round(len(hot) * SHARE); pick = lambda key: sorted(hot, key=lambda r: (key(r), r["id"]))[:n]
    print(f"{title}：{len(rows)} 场里一边倒 {len(hot)} 场，冷 {cnt(up, hot)}（大冷 {cnt(big, hot)}），赔率自己算该冷 {sum(1 - r['price'][fav(r)] for r in hot):.1f}")
    a, b = pick(lambda r: r["model"][fav(r)]), pick(lambda r: r["price"][fav(r)])
    print(f"  第一样 各报 {n} 场：{MODEL} 抓到 {cnt(up, a)}（大冷 {cnt(big, a)}），赔率抓到 {cnt(up, b)}（大冷 {cnt(big, b)}），两边一样的 {len({r['id'] for r in a} & {r['id'] for r in b})}，闭着眼 {n * cnt(up, hot) / len(hot):.1f}")
    # 第一样的运气范围：两家报的场定住不动，按天整天重抽样，看「模型抓到的减赔率抓到的」
    per = collections.defaultdict(int)
    for r in hot: per[r["day"]] += 0
    for picked, sign in ((a, 1), (b, -1)):
        for r in picked: per[r["day"]] += sign * up(r)
    cells = [per[d] for d in sorted(per)]; rnd = random.Random(SEED); draws = sorted(sum(rnd.choice(cells) for _ in cells) for _ in range(DRAWS))
    print(f"  第一样 模型减赔率 {sum(cells)}（{draws[int(DRAWS * .025)]}—{draws[int(DRAWS * .975) - 1]}），{len(cells)} 天")
    c = pick(lambda r: r["model"][fav(r)] - r["price"][fav(r)]); q = [1 - r["price"][fav(r)] for r in c]; need = line(q)
    print(f"  第二样 {n} 场：真冷 {cnt(up, c)}（大冷 {cnt(big, c)}），赔率自己算 {sum(q):.1f}，要到 {need} 场才算明显；{MODEL} 自己算 {sum(1 - r['model'][fav(r)] for r in c):.1f}")
upsets("竞彩赔率", rows)
closing = {m: (h, d, a) for m, h, d, a in con.execute("select match_id,h,d,a from closing_odds where bookmaker='Avg' and pool='had'")}
twin = collections.defaultdict(list)  # 同一场在库里的另一行（counterpart_id，两个方向都认）
for m, c in con.execute("select match_id,counterpart_id from matches where counterpart_id is not null"): twin[m].append(c); twin[c].append(m)
other = []
for g in G.values():
    q = next((closing[m] for m in [g["id"], *sorted(twin[g["id"]])] if m in closing and all(closing[m])), None)
    if q:
        inv = [1 / float(x) for x in q]; other.append(dict(id=g["id"], day=beijing(M[g["id"]][3]).isoformat(), price=dict(zip("hda", (x / sum(inv) for x in inv))), model={x: g[MODEL]["had"][x] for x in "hda"}, res="h" if g["h"] > g["a"] else "a" if g["h"] < g["a"] else "d"))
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
        L = sorted(days[d], key=lambda r: (-max(r[who].values()), r["id"])); back = [flat(r, who) for r in L]
        if len(L) > 1: two.append((d, back[0] * back[1]))
        pairs += [(d, back[i] * back[j]) for i in range(len(L)) for j in range(i)]
    show("③ 每天最有把握的两场串一组", two); show("③ 当天两两全串", pairs)
    if who == "model":
        S, D, E = [], [], []
        for d in sorted(days):
            L = []
            for r in days[d]:
                m = top(r["model"])
                if len(m) == 1 and r["known"] and round(r["model"][m[0]] - r["price"][m[0]], 15) >= AHEAD: L.append((r["model"][m[0]], r, m[0]))
            L.sort(key=lambda v: (-v[0], v[1]["id"])); E += [(d, *v) for v in L]; one = next((v for v in L if v[1]["one"]), None)
            if one: S.append((d, single(one[1], one[2])))
            pair = next(((a, b) for i, a in enumerate(L) for b in L[i + 1:] if not a[1]["teams"] & b[1]["teams"]), None)
            if pair: D.append((d, single(*pair[0][1:]) * single(*pair[1][1:])))
        show("④ 日报那种：单关", S); show("④ 日报那种：二串一", D); print(f"  ④ 空着的：单关 {len(days) - len(S)} 天，二串一 {len(days) - len(D)} 天，一共 {len(days)} 天")
        q = [r["price"][x] for _, _, r, x in E]; print(f"⑤ 够格的每一场：{len(E)} 场，{MODEL} 以为中 {sum(p for _, p, _, _ in E):.1f}，赔率以为 {sum(q):.1f}，真中 {sum(r['res'] == x for _, _, r, x in E)}，要到 {line(q)} 场才算明显")
        show("⑤ 每一场都算一注", [(d, single(r, x)) for d, _, r, x in E])
print(f"闭着眼买：单关 {100 * sum(r['back'] for r in rows) / len(rows):.1f}，开单关的 {100 * sum(r['back'] for r in rows if r['one']) / sum(r['one'] for r in rows):.1f}，二串一约 {100 * (sum(r['back'] for r in rows) / len(rows)) ** 2:.1f}")
