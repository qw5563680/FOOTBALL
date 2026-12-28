"""football-data 的英文名和接口编号是不是同一支：两边的国内联赛有没有同一季都在踢（该没有）；合起来以后有没有隔不到 48 小时的两场。
用法：python3 -I fdpair.py <fd43.json> <matches.jsonl> <results.jsonl> <out.json>"""
import collections, datetime as dt, json, sys
F = json.load(open(sys.argv[1], encoding='utf-8')); M = [json.loads(l) for l in open(sys.argv[2], encoding='utf-8')]; R = {json.loads(l)[0]: json.loads(l)[1:3] for l in open(sys.argv[3], encoding='utf-8')}
LEAGUE = {'英甲', '英冠', '英超', '法乙', '法甲', '巴甲', '日乙', '日职'}; CAL = {'巴甲', '日乙', '日职'}
by = collections.defaultdict(list)
for r in M:
    if r[7] != 'cancelled': by[r[3]].append(r); by[r[4]].append(r)
D = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')); out = {}
for f in F:
    rows = {k: [r for i in {f[k]} - {None} for r in by[i]] for k in ('fd_row', 'provisional_row', 'formal_row')}
    if not rows['provisional_row'] and not rows['formal_row']: continue
    def season(r): y, m = int(r[5][:4]), int(r[5][5:7]); return y if r[2] in CAL or m >= 7 else y - 1
    S = {k: {(season(r)) for r in v if r[2] in LEAGUE and (k != 'fd_row' or r[1] == 'fd')} for k, v in rows.items()}
    both = S['fd_row'] & (S['provisional_row'] | S['formal_row'])
    L = sorted({r[0]: r for k in rows for r in rows[k]}.values(), key=lambda r: r[5]); near = []
    fd = {r[0] for r in rows['fd_row']}
    for a, b in zip(L, L[1:]):
        h = (D(b[5]) - D(a[5])).total_seconds() / 3600
        if h < 48 and (a[0] in fd) != (b[0] in fd): near.append((round(h, 1), a[0], a[2], a[5][:16], R.get(a[0]), b[0], b[2], b[5][:16], R.get(b[0])))
    out[f['english']] = dict(fd_seasons=sorted(S['fd_row']), other_seasons=sorted(S['provisional_row'] | S['formal_row']), both=sorted(both), near=near, counts={k: len(v) for k, v in rows.items()})
    print(f['english'], 'football-data 的季', sorted(S['fd_row']), '接口联赛的季', sorted(S['provisional_row'] | S['formal_row']), '两边都有的季', sorted(both), '隔不到 48 小时', near)
json.dump(out, open(sys.argv[4], 'w', encoding='utf-8'), ensure_ascii=False)
