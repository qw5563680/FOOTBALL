"""分不清的 162 场和「丁」的候选 1,089 场：哪几项赛事、哪几季，目录上写没写有进球事件。只读存档。
用法：python3 -I ask_cov.py <msg_1344.md> <d2> <season_coverage.json 或 apif-raw.json> <league_map.json>"""
import collections, json, re, sys
t = open(sys.argv[1], encoding='utf-8').read(); d = sys.argv[2]
L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
M = {r[0]: r for r in L('matches.jsonl')}; T = {r[0]: r[1] for r in L('teams.jsonl')}
def part(head):
    line = next(l for l in t.splitlines() if l.startswith(head)); return re.findall(r'\b(\d{5,7})\b', line.split('：', 1)[1])
P = {'分不清': part('分不清的 162 场'), '丁老': part('丁的候选｜2022 赛季以前'), '丁新': part('丁的候选｜2023 赛季起')}
raw = json.load(open(sys.argv[3], encoding='utf-8'))
cov = {(str(r['league']['id']), s['year']): s['coverage']['fixtures'].get('events') for r in raw['response'] for s in r['seasons']}
lm = json.load(open(sys.argv[4], encoding='utf-8'))
code = {e['config']['league']: c for c, e in lm['providers']['apif'].items() if e.get('config', {}).get('league')}
idx = {}
for r in L('apif_fixture_index.jsonl') if len(sys.argv) > 5 else []: idx[str(r[0])] = (str(r[5]), r[6])
for k, ids in P.items():
    c = collections.Counter(); years = collections.Counter(); miss = 0; formal = 0
    for i in ids:
        m = M.get('apif:' + i)
        if not m: miss += 1; continue
        y = int(m[5][:4]); mo = int(m[5][5:7]); cc = code.get(m[2]); s = [cov.get((cc, y)), cov.get((cc, y - 1))]
        ev = s[0] if mo >= 7 else (s[1] if s[1] is not None else s[0]); c[m[2], ev] += 1; years[y] += 1
        formal += any(':team:' not in T[x] for x in m[3:5])
    print(k, len(ids), '不在库', miss, '至少一边有正式名字', formal, '年', sorted(years.items())); print('  ', c.most_common(40))
