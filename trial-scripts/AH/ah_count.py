"""亚洲让球试算（只看现在正式的 t148-v1；大考以前别的模型不许算）。只读，不联网。口径写死在这里，先定后算。
用法：python3 -I ah_count.py <仓库> <12-06 回放产物的数据提交> <读对场用的数据提交> <联赛表文件夹>
概率：12-06 那次回放里 t148-v1 每场的比分矩阵（每周一北京 08:00 的截点，比每天出的早）。
赔率：football-data 本赛季九个联赛的表：早一点的（AHh、Avg/Max…AHH/AHA）和收盘的（AHCh、AvgC/MaxC/B365C/BFEC…）。
让球＝加在主队进球上；带 0.25、0.75 的拆成两半，各押相邻的半球／整球；整球打平退本。
觉得划算＝每投 1 块，照我们自己的概率算收回来 ≥ 门槛。一场两边最多买一边（收回大的那边）。
"""
import collections, csv, datetime as dt, io, json, pathlib, random, re, subprocess, sys
import zstandard
repo, replay, state, folder = sys.argv[1:5]
MODEL, SEED, DRAWS = "t148-v1", 3301, 2000
CODES = {"E0", "E1", "SP1", "I1", "D1", "F1", "F2", "N1", "P1"}
git = lambda sha, path: subprocess.run(["git", "-C", repo, "cat-file", "blob", f"{sha}:{path}"], check=True, capture_output=True).stdout
slug = lambda s: re.sub("[^a-z0-9]+", "-", s.lower()).strip("-")
M, pair = {}, collections.defaultdict(list)
for line in git(state, "state/matches.jsonl").splitlines():
    r = json.loads(line)
    if isinstance(r, list): M[r[0]] = r
day = lambda s: dt.date.fromisoformat(s[:10])
G = {}
raw = io.BytesIO(git(replay, "acceptance/2026-12-06-t164-preliminary/predictions.jsonl.zst"))
for line in io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(raw), encoding="utf-8"):
    d = json.loads(line); p = d["predictions"].get(MODEL)
    if p and d["match_id"] in M:
        r = M[d["match_id"]]; G[d["match_id"]] = dict(grid=p["score_matrix"], h=d["actual"]["home_goals"], a=d["actual"]["away_goals"], day=day(r[5]))
        pair[r[3], r[4]].append(d["match_id"])
LEAGUE = dict(E0="英超", E1="英冠", SP1="西甲", I1="意甲", D1="德甲", F1="法甲", F2="法乙", N1="荷甲", P1="葡超")
names, english, lost = collections.defaultdict(set), collections.defaultdict(set), collections.Counter()
for line in git(state, "state/teams.jsonl").splitlines():
    t = json.loads(line)
    if isinstance(t, list):
        for x in [t[1], *(json.loads(t[2]) if isinstance(t[2], str) else t[2] or [])]: names[x.casefold()].add(t[0])
for line in git(state, "state/fd_stats_links.jsonl").splitlines():
    t = json.loads(line)
    if isinstance(t, dict):
        for lg, v in json.loads(t["aliases"]).items():
            for n, x in v.items(): english[lg, n].add(x["canonical"])
def team(code, name):
    return {i for c in english[LEAGUE[code], name] or {name} for i in names.get(c.casefold(), ())}
note, rows = collections.Counter(), []
for f in sorted(pathlib.Path(folder).glob("*-2627_*.csv")):
    code = f.name.split("-")[0]
    if code not in CODES: continue
    for r in csv.DictReader(io.StringIO(f.read_text(encoding="utf-8-sig", errors="replace"))):
        if not r.get("HomeTeam") or not r.get("FTHG"): continue
        note["表里踢完的"] += 1
        d = dt.datetime.strptime(r["Date"], "%d/%m/%Y").date()
        m = M.get(f"fd:{code}:{d:%Y%m%d}:{slug(r['HomeTeam'])}:{slug(r['AwayTeam'])}")
        ids = [(m[3], m[4])] if m else [(h, a) for h in team(code, r["HomeTeam"]) for a in team(code, r["AwayTeam"])]
        if not ids: note["队名没对上"] += 1; lost[code, r["HomeTeam"] if not team(code, r["HomeTeam"]) else r["AwayTeam"]] += 1; continue
        hit = [i for key in ids for i in pair.get(key, []) if abs((G[i]["day"] - d).days) <= 2]
        if len(hit) != 1: note["回放里没有（开赛在回放范围以外）"] += 1; continue
        g = G[hit[0]]
        if (g["h"], g["a"]) != (int(r["FTHG"]), int(r["FTAG"])): note["比分不一样"] += 1; continue
        rows.append(dict(r, code=code, day=d.isoformat(), g=g))
print(dict(note), "对上", len(rows), collections.Counter(r["code"] for r in rows).most_common(), min(r["day"] for r in rows), max(r["day"] for r in rows), "队名没对上的", dict(lost))
def parts(line):  # 0.25、0.75 拆两半
    q = round(line * 4); return [q / 4] if q % 2 == 0 else [(q - 1) / 4, (q + 1) / 4]
def back(margin, line, price):  # 押「加上 line 以后赢」，每投 1 收回多少
    v = [price if margin + x > 1e-9 else 1.0 if abs(margin + x) < 1e-9 else 0.0 for x in parts(line)]; return sum(v) / len(v)
def expect(grid, side, line, price):
    s = 0.0
    for h, row in enumerate(grid):
        for a, p in enumerate(row):
            if p: s += p * back(h - a if side == "h" else a - h, line if side == "h" else -line, price)
    return s
def show(name, bets):
    if not bets: print(f"  {name}：0 注"); return
    by = collections.defaultdict(lambda: [0, 0.0])
    for d, v, _ in bets: by[d][0] += 1; by[d][1] += v
    cells = [by[d] for d in sorted(by)]; rnd = random.Random(SEED); draws = []
    for _ in range(DRAWS):
        s = [rnd.choice(cells) for _ in cells]; draws.append(sum(x[1] for x in s) / sum(x[0] for x in s))
    draws.sort(); w = sum(v > 1 for _, v, _ in bets); l = sum(v < 1 for _, v, _ in bets)
    print(f"  {name}：{len(bets)} 注，赢 {w} 平本 {len(bets) - w - l} 输 {l}，每 100 收回 {100 * sum(v for _, v, _ in bets) / len(bets):.1f}（{100 * draws[int(DRAWS * .025)]:.0f}—{100 * draws[int(DRAWS * .975) - 1]:.0f}），自己以为 {100 * sum(e for _, _, e in bets) / len(bets):.1f}")
for title, line, h, a in (("收盘 平均价", "AHCh", "AvgCAHH", "AvgCAHA"), ("收盘 最高价", "AHCh", "MaxCAHH", "MaxCAHA"), ("收盘 必发交易所（没扣佣金）", "AHCh", "BFECAHH", "BFECAHA"), ("早一点 平均价", "AHh", "AvgAHH", "AvgAHA"), ("早一点 最高价", "AHh", "MaxAHH", "MaxAHA")):
    full = [(r, float(r[line]), float(r[h]), float(r[a])) for r in rows if r.get(line) and r.get(h) and r.get(a)]
    margin = lambda r: r["g"]["h"] - r["g"]["a"]
    print(title, "有盘口的", len(full), "场；两边价钱合起来返还 %.1f" % (100 * sum(1 / (1 / x + 1 / y) for _, _, x, y in full) / len(full)))
    show("闭着眼全押主", [(r["day"], back(margin(r), l, x), 0) for r, l, x, _ in full]); show("闭着眼全押客", [(r["day"], back(-margin(r), -l, y), 0) for r, l, _, y in full])
    both = []
    for r, l, x, y in full:
        e = max((expect(r["g"]["grid"], "h", l, x), "h"), (expect(r["g"]["grid"], "a", l, y), "a"))
        v = back(margin(r), l, x) if e[1] == "h" else back(-margin(r), -l, y); both.append((r["day"], v, e[0]))
    show("每场都押我们看好的那边", both)
    for t in (1.0, 1.05, 1.10, 1.15, 1.20): show(f"我们自己算收回 ≥ {t * 100:.0f} 才押", [b for b in both if b[2] >= t])
