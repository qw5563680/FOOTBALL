"""每天那几班的原件里，开球以前采到的赛程页，裁判那一栏有没有字；按离开球多久、按赛事分。再看同一场开球后写的是不是同一个人。
用法：python3 -I pre.py <zip 目录> <league_map.json>"""
import collections, datetime as dt, glob, json, os, re, sys, unicodedata, zipfile
lm = json.load(open(sys.argv[2], encoding='utf-8'))['providers']['apif']; zh = {int(k): (v.get('config') or {}).get('league') or k for k, v in lm.items()}
T = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).replace(tzinfo=None)
pre, post = collections.defaultdict(dict), {}; pages = 0
for p in sorted(glob.glob(sys.argv[1] + '/*.zip')):
    z = zipfile.ZipFile(p)
    for n in z.namelist():
        m = re.search(r'api-football/(\d{4}-\d\d-\d\d)/fixtures_(\d{6})', n)
        if not m or n.endswith('.meta.json'): continue
        d = json.loads(z.read(n)); at = dt.datetime.strptime(m[1] + m[2], '%Y-%m-%d%H%M%S'); pages += 1
        for r in d.get('response') or []:
            f = r['fixture']; lid = r['league']['id']
            if lid not in zh: continue
            h = (T(f['date']) - at).total_seconds() / 3600; v = (f.get('referee') or '').strip()
            if f['status']['short'] in ('NS', 'TBD') and h > 0: pre[f['id'], lid][round(h, 1)] = v
            elif f['status']['short'] in ('FT', 'AET', 'PEN') and v: post[f['id']] = v
print('赛程页', pages, '开球前采到过的比赛', len(pre))
B = [(0, 3), (3, 12), (12, 24), (24, 48), (48, 96)]
for a, b in B:
    x = [any(v for h, v in q.items() if a < h <= b) for q in pre.values() if any(a < h <= b for h in q)]
    print('离开球 %d–%d 小时：有 %d/%d' % (a, b, sum(x), len(x)), '%.0f%%' % (100 * sum(x) / len(x)) if x else '')
L = collections.defaultdict(lambda: [0, 0])
for (i, lid), q in pre.items():
    w = {h: v for h, v in q.items() if 3 < h <= 24}
    if w: L[zh[lid]][0] += 1; L[zh[lid]][1] += bool(w[max(w)] or any(w.values()))
print('离开球 3–24 小时，按赛事：', '；'.join('%s %d/%d' % (k, b, a) for k, (a, b) in sorted(L.items(), key=lambda x: -x[1][0])[:45]))
def key(s): s = unicodedata.normalize('NFKD', s.split(',')[0]).encode('ascii', 'ignore').decode().lower().split(); return (s[0][0], s[-1]) if s else ()
same = diff = 0; ex = []
for (i, lid), q in pre.items():
    v = next((q[h] for h in sorted(q) if q[h] and h <= 24), None)
    if v and i in post:
        if key(v) == key(post[i]): same += 1
        else: diff += 1; ex.append((zh[lid], v, post[i]))
print('开球前后都有名字的：同一个人', same, '不一样', diff, ex[:5])
