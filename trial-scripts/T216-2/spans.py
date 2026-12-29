"""杯赛、欧战：存下来的赛季和照日期猜的差多少；每一届的起止；两届有没有重叠。用法：spans.py <仓库> <数据提交> <出口.json>（只读）"""
import collections, json, subprocess, sys
from zucai.predict.goal_pricing import known_schedule as ks
from zucai.predict.base import utc
repo, sha, out = sys.argv[1:4]
def lines(n):
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/{n}.jsonl"], stdout=subprocess.PIPE, text=True, encoding="utf-8")
    for x in p.stdout: yield json.loads(x)
M = {r[0]: r for r in lines("matches")}
S = collections.defaultdict(set); L = collections.defaultdict(set); via = collections.Counter()
for r in lines("match_rounds"):
    if r[8] is not None: S[r[0]].add(r[8])
    if r[3]: L[r[0]].add(r[3])
    via[r[1], r[5], r[8] is not None] += 1
print(via)
kinds, names = ks._verified_competitions()
rows = collections.defaultdict(list); none = collections.Counter(); total = collections.Counter(); multi = 0
for m, r in M.items():
    lg = names.get(r[2], r[2]); k = kinds.get(r[2])
    if k not in ("cup", "uefa", "tournament"): continue
    total[lg] += 1
    s = S.get(m)
    if not s: none[lg, r[1]] += 1; continue
    if len(s) > 1: multi += 1; continue
    rows[lg].append((utc(r[5]), next(iter(s)), m, r[1], r[7]))
cal = {names.get(n, n) for n in ks._CALENDAR_CUPS}
def guess(t, lg): return str(t.year) if lg in cal else ks._cup_season(t, lg)
res = {}
print("两种赛季都有", multi, "没有赛季的", none.most_common(30))
for lg, xs in sorted(rows.items()):
    by = collections.defaultdict(list)
    for t, s, m, src, st in xs: by[s].append((t, m, st))
    # 照日期猜的和存的对不上：同一届里被猜成两个的
    bad = 0; spans = []
    for s, g in sorted(by.items()):
        g.sort(); c = collections.Counter(guess(t, lg) for t, _, _ in g); main = c.most_common(1)[0][0]; bad += sum(c.values()) - c[main]
        spans.append((s, str(g[0][0])[:10], str(g[-1][0])[:10], len(g), dict(c)))
    over = [(a[0], b[0], b[1], a[2]) for a, b in zip(spans, spans[1:]) if b[1] <= a[2]]
    clash = collections.defaultdict(set)
    for s, _, _, _, c in spans:
        for g_, n in c.items(): clash[g_].add(s)
    two = {g_: sorted(v) for g_, v in clash.items() if len(v) > 1}
    res[lg] = dict(kind=kinds[lg], total=total[lg], stored=len(xs), wrong=bad, spans=spans, overlap=over, one_guess_two_editions=two)
json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False)
for lg, r in sorted(res.items(), key=lambda x: -x[1]["wrong"]):
    print(lg, r["kind"], "场", r["total"], "有赛季", r["stored"], "猜错", r["wrong"], "重叠", r["overlap"][:4], "一个猜法两届", list(r["one_guess_two_editions"].items())[:3])
