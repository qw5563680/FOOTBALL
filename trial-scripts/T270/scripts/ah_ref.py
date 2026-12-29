"""T270 参考算法：大考以后「让球盘」这一科怎么考。考法写死在这里，先定后算。只读，不联网。只看 --model 指的那一个模型。
用法：python -I ah_ref.py <仓库> <回放产物的数据提交> <回放产物的路径> <库> <联赛表文件夹> [模型名，默认 t148-v1]

一、认场：表里一行 → 库里一场 → 回放里一场。
  ① 库里有这一行自己的编号（fd:联赛:日期:主:客）就是它；② 没有，就在同一联赛、开球日前后一天、库里存着收盘胜平负价的比赛里，
  找「库里存的每一家收盘价都和表里这一行一模一样」的；恰好一场才算。零场、多场不猜。不看队名。
  回放里的那一场＝库里这一场，或者库里记的它的对应场；恰好一场、比分和表里一样才算。
二、押法：让球加在主队进球上；带 0.25、0.75 的拆两半，各押相邻的两条线；整球打平退本。
  用早一点的那份平均价（AHh、AvgAHH、AvgAHA）。照模型自己的比分表算每投 1 收回多少，两边取大的那边；过 1.05 才押（大于，和 T257 一样），一场只押一边；两边一样大押主队。
三、三样数：
  甲 每投 100 收回多少；范围＝按北京时间的开球日整天重抽 2,000 次（种子 3301），取第 50 和倒数第 51 个。
  乙 照收盘值多少：收盘那一刻的公道机会——两队进球各是一个泊松数、互不相干；总数 T 由收盘「大小 2.5」平均价去抽水定；
     两队之差 s 由收盘让球盘口和两边平均价定（两边乘同一个系数以后都不赔不赚）。一注的值＝记下的早价 × 赢的份 ＋ 退本的份。不看赛果。
  丙 谁估得准：收盘是半球盘的场，估「主队赢盘」的对数损失，模型、盘口（两边倒数按比例去抽水）、对半猜各一个；
     另写「模型减盘口」和它的范围（整天重抽，同上）。"""
import collections, csv, datetime as dt, io, json, math, pathlib, random, re, sqlite3, subprocess, sys
import zstandard
repo, commit, path, db, folder = sys.argv[1:6]
MODEL = sys.argv[6] if len(sys.argv) > 6 else "t148-v1"
SEED, DRAWS, VALUE, N = 3301, 2000, 1.05, 16
LEAGUE = {"E0": "英超", "E1": "英冠", "SP1": "西甲", "I1": "意甲", "D1": "德甲", "F1": "法甲", "F2": "法乙", "N1": "荷甲", "P1": "葡超"}
BJ = dt.timezone(dt.timedelta(hours=8))
slug = lambda s: re.sub("[^a-z0-9]+", "-", s.lower()).strip("-")
# 回放
F = {}
raw = io.BytesIO(subprocess.run(["git", "-C", repo, "cat-file", "blob", f"{commit}:{path}"], check=True, capture_output=True).stdout)
for line in io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(raw), encoding="utf-8"):
    d = json.loads(line); p = d["predictions"].get(MODEL)
    if p and "score_matrix" in p:
        F[d["match_id"]] = (p["score_matrix"], d["actual"]["home_goals"], d["actual"]["away_goals"],
                            dt.datetime.fromisoformat(d["kickoff_utc"].replace("Z", "+00:00")).astimezone(BJ).date().isoformat())
# 库
con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
known, twins = set(), collections.defaultdict(set)
by_day = collections.defaultdict(list); stored = collections.defaultdict(dict)
for m, b, h, d, a in con.execute("SELECT match_id, bookmaker, h, d, a FROM closing_odds WHERE pool = 'had'"): stored[m][b] = (h, d, a)
for m, league, k, twin in con.execute("SELECT match_id, league, kickoff_utc, counterpart_id FROM matches"):
    known.add(m)
    if m in stored: by_day[league, k[:10]].append(m)
    if twin: twins[m].add(twin); twins[twin].add(m)
# 表
def parts(line):
    q = round(line * 4); return [q / 4] if q % 2 == 0 else [(q - 1) / 4, (q + 1) / 4]
def back(margin, line, price):
    v = [price if margin + x > 1e-9 else 1.0 if abs(margin + x) < 1e-9 else 0.0 for x in parts(line)]; return sum(v) / len(v)
def expect(grid, side, line, price):
    return math.fsum(p * back(h - a if side == "h" else a - h, line if side == "h" else -line, price) for h, row in enumerate(grid) for a, p in enumerate(row) if p)
num = lambda r, *k: [float(r[x]) if r.get(x) not in (None, "") else None for x in k]
note, rows = collections.Counter(), []
for f in sorted(pathlib.Path(folder).glob("*.csv")):
    code = f.name.split("-")[0]
    if code not in LEAGUE: continue
    for r in csv.DictReader(io.StringIO(f.read_text(encoding="utf-8-sig", errors="replace"))):
        if not r.get("HomeTeam") or not r.get("FTHG"): continue
        note["表里踢完的"] += 1; day = dt.datetime.strptime(r["Date"], "%d/%m/%Y").date()
        key = f"fd:{code}:{day:%Y%m%d}:{slug(r['HomeTeam'])}:{slug(r['AwayTeam'])}"
        if key in known: hit = [key]
        else:
            price = {}
            for book in ("PS", "B365", "Avg", "Max"):
                v = num(r, *(f"{book}C{x}" for x in "HDA"))
                if None not in v: price[book] = tuple(v)
            near = [m for off in (-1, 0, 1) for m in by_day.get((LEAGUE[code], (day + dt.timedelta(days=off)).isoformat()), ())]
            hit = [m for m in near if price and set(stored[m]) <= set(price) and all(price[b] == v for b, v in stored[m].items())]
        if len(hit) != 1: note["库里认不回（零场）" if not hit else "库里认不回（多场）"] += 1; continue
        games = sorted({k for k in (hit[0], *twins.get(hit[0], ())) if k in F})
        if len(games) != 1: note["回放里没有这一场" if not games else "回放里对上不止一场"] += 1; continue
        g = F[games[0]]
        if (g[1], g[2]) != (int(r["FTHG"]), int(r["FTAG"])): note["比分不一样"] += 1; continue
        note["对上"] += 1; rows.append((r, g, code))
print(MODEL, dict(note), collections.Counter(c for _, _, c in rows).most_common(), min(g[3] for _, g, _ in rows), max(g[3] for _, g, _ in rows))
def interval(by, stat):
    cells = [by[d] for d in sorted(by)]; rng = random.Random(SEED)
    draws = sorted(stat([rng.choice(cells) for _ in cells]) for _ in range(DRAWS)); return draws[DRAWS // 40], draws[-1 - DRAWS // 40]
per100 = lambda cells: 100 * math.fsum(t for t, _ in cells) / sum(n for _, n in cells)
def show(name, bets):
    if not bets: print(f"  {name}：0 注"); return
    by = collections.defaultdict(lambda: [0.0, 0])
    for d, v in bets: by[d][0] += v; by[d][1] += 1
    lo, hi = interval(by, per100)
    print(f"  {name}：{len(bets)} 注 {len(by)} 天，{per100(by.values()):.1f}（{lo:.1f}—{hi:.1f}）")
# 乙 的公道机会
def pois(m): return [math.exp(-m) * m ** k / math.factorial(k) for k in range(N)]
def grid_of(s, t):
    a, b = pois((t + s) / 2), pois((t - s) / 2); return [[x * y for y in b] for x in a]
def split(g, side, line):
    w = r = 0.0; ps = parts(line if side == "h" else -line)
    for h, row in enumerate(g):
        for a, p in enumerate(row):
            m = h - a if side == "h" else a - h
            for x in ps:
                if m + x > 1e-9: w += p
                elif abs(m + x) < 1e-9: r += p
    return w / len(ps), r / len(ps)
def solve(f, lo, hi):
    a, b = f(lo), f(hi)
    if a * b > 0: return None
    for _ in range(60):
        mid = (lo + hi) / 2
        if (f(mid) > 0) == (a > 0): lo = mid
        else: hi = mid
    return (lo + hi) / 2
def closing(line, ph, pa, over, under):
    q = (1 / over) / (1 / over + 1 / under)
    t = solve(lambda t: 1 - sum(math.exp(-t) * t ** k / math.factorial(k) for k in range(3)) - q, 0.3, 8.0)
    if t is None: return None
    def gap(s):
        g = grid_of(s, t); (wh, rh), (wa, ra) = split(g, "h", line), split(g, "a", line); return (1 - rh) / (ph * wh) - (1 - ra) / (pa * wa)
    s = solve(gap, -t + 0.02, t - 0.02)
    return None if s is None else grid_of(s, t)
for title, cols in (("早一点的平均价", ("AHh", "AvgAHH", "AvgAHA")), ("收盘平均价（对照）", ("AHCh", "AvgCAHH", "AvgCAHA"))):
    full = [(r, g, v) for r, g, _ in rows if None not in (v := num(r, *cols))]
    print(f"甲 {title}：有盘口的 {len(full)} 场，两边价钱合起来返还 {100 * sum(1 / (1 / x + 1 / y) for _, _, (_, x, y) in full) / len(full):.1f}")
    show("闭着眼全押主", [(g[3], back(g[1] - g[2], l, x)) for _, g, (l, x, _) in full]); show("闭着眼全押客", [(g[3], back(g[2] - g[1], -l, y)) for _, g, (l, _, y) in full])
    both = []
    for r, g, (l, x, y) in full:
        e, side = max((expect(g[0], "h", l, x), "h"), (expect(g[0], "a", l, y), "a"))
        both.append((g[3], back(g[1] - g[2], l, x) if side == "h" else back(g[2] - g[1], -l, y), e, side, r, l, x, y))
    show("每场都押看好的那边", [(d, v) for d, v, *_ in both]); picked = [b for b in both if b[2] > VALUE]; show("自己算收回过 105 才押", [(d, v) for d, v, *_ in picked])
    if cols[0] == "AHh":
        vals, blind, lack = [], [], 0
        for d, v, e, side, r, l, x, y in both:
            c = num(r, "AHCh", "AvgCAHH", "AvgCAHA", "AvgC>2.5", "AvgC<2.5"); g = None if None in c else closing(*c)
            if g is None: lack += 1; continue
            val = {s: p * split(g, s, l)[0] + split(g, s, l)[1] for s, p in (("h", x), ("a", y))}
            blind.append((d, (val["h"] + val["a"]) / 2))
            if e > VALUE: vals.append((d, val[side]))
        print(f"乙 照收盘值（缺收盘价或解不出的 {lack} 场不算）"); show("闭着眼两边各半注", blind); show("自己算收回过 105 才押的那些", vals)
        # 第二版加：同样这些注（挑哪些注照旧用平均价定，不重挑），换成当时最高的那家价（MaxAHH、MaxAHA）
        top = [(d, v, e, side, r, l, mx) for d, v, e, side, r, l, x, y in both if None not in (mx := num(r, "MaxAHH", "MaxAHA"))]
        print(f"甲乙 换成最高价：有最高价的 {len(top)} 场，两边价钱合起来返还 {100 * sum(1 / (1 / mx[0] + 1 / mx[1]) for *_, mx in top) / len(top):.1f}")
        won = lambda g, side, l, price: back(g[1] - g[2], l, price) if side == "h" else back(g[2] - g[1], -l, price)
        G = {id(r): g for r, g, _ in rows}
        show("甲 自己算收回过 105 才押的那些，按最高价结", [(d, won(G[id(r)], side, l, mx[0] if side == "h" else mx[1])) for d, v, e, side, r, l, mx in top if e > VALUE])
        tv, tb = [], []
        for d, v, e, side, r, l, mx in top:
            c = num(r, "AHCh", "AvgCAHH", "AvgCAHA", "AvgC>2.5", "AvgC<2.5"); g = None if None in c else closing(*c)
            if g is None: continue
            val = {s: p * split(g, s, l)[0] + split(g, s, l)[1] for s, p in (("h", mx[0]), ("a", mx[1]))}
            tb.append((d, (val["h"] + val["a"]) / 2))
            if e > VALUE: tv.append((d, val[side]))
        show("乙 闭着眼两边各半注，按最高价", tb); show("乙 自己算收回过 105 才押的那些，按最高价", tv)
n = 0; ll = [0.0, 0.0, 0.0]; gap_by = collections.defaultdict(lambda: [0.0, 0])
for r, g, _ in rows:
    v = num(r, "AHCh", "AvgCAHH", "AvgCAHA")
    if None in v or abs(v[0] * 2 - round(v[0] * 2)) > 1e-9 or round(v[0] * 2) % 2 == 0: continue
    ours = math.fsum(p for h, row in enumerate(g[0]) for a, p in enumerate(row) if h - a + v[0] > 0); price = (1 / v[1]) / (1 / v[1] + 1 / v[2]); y = g[1] - g[2] + v[0] > 0; n += 1
    ours = min(max(ours, 1e-12), 1 - 1e-12)
    for i, p in enumerate((ours, price, .5)): ll[i] -= math.log(p if y else 1 - p)
    gap_by[g[3]][0] += math.log(price if y else 1 - price) - math.log(ours if y else 1 - ours); gap_by[g[3]][1] += 1
lo, hi = interval(gap_by, lambda cells: math.fsum(x for x, _ in cells) / sum(k for _, k in cells))
print(f"丙 模型减盘口 {(ll[0] - ll[1]) / n:+.4f}（{lo:+.4f} 到 {hi:+.4f}），{len(gap_by)} 天；比分表各格加起来最小 {min(sum(map(sum, g[0])) for _, g, _ in rows):.6f} 最大 {max(sum(map(sum, g[0])) for _, g, _ in rows):.6f}")
print(f"丙 收盘是半球盘的 {n} 场，估主队赢盘的对数损失（小的好）：模型 {ll[0] / n:.4f}，盘口 {ll[1] / n:.4f}，对半猜 {ll[2] / n:.4f}")
