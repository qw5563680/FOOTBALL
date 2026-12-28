"""310 个「库里只有临时行、官方印过中文名」的编号：该写哪个中文名、和现有队名撞不撞、三边（竞彩、14 场、我们自己的草稿）说法一不一样。只读。
用法：PYTHONPATH=<仓库>/src python3 -B names310.py <union.json> <d2> <drafts 文件夹> <hist_2004.json> <out.json>"""
import collections, glob, json, sys
from zucai.sources.teams import normalize_team
up, d, dr, hp, outp = sys.argv[1:6]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
own = collections.defaultdict(set); T = {}
for i, n, a in L('teams.jsonl'):
    T[i] = n
    for x in (n, *json.loads(a)):
        try: own[normalize_team(x).casefold()].add(i)
        except ValueError: pass
new = {}
for f in glob.glob(dr + '/**/entr*.json', recursive=True):
    D = J(f)
    if isinstance(D, dict):
        for es in D.values():
            if isinstance(es, dict):
                for p, x in es.items():
                    if isinstance(x, dict) and x.get('canonical'): new.setdefault(x['canonical'].casefold(), set()).add(p)
H = J(hp); out = []; seen = collections.defaultdict(list)
def last(k): return max((m.get('date', '') for ms in H[k]['evidence'].values() for m in ms), default='')
for o in J(up):
    if o['drafted'] or not o['row']: continue
    pr = sorted(o['printed'], key=lambda z: (-z[1], z[0])); raw = o['jc_short'] or pr[0][0]; name = normalize_team(raw)
    also = [n for n in dict.fromkeys([o['jc_full'], *[z[0] for z in pr]]) if n and normalize_team(n) != name]
    clash = [(T[i], i) for i in own.get(name.casefold(), ()) if i != o['row']]; dclash = sorted(new.get(name.casefold(), ()))
    ac = {n: [(T[i], i) for i in own.get(normalize_team(n).casefold(), ()) if i != o['row']] for n in also}; ac = {k: v for k, v in ac.items() if v}
    out.append(dict(o, name=name, raw=raw, also=also, clash=clash, dclash=dclash, also_clash=ac)); seen[name.casefold()].append(o['pid'])
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('编号', len(out)); print('名字和库里别的行撞', [(x['pid'], x['name'], x['clash'], x['stored']) for x in out if x['clash']]); print('和草稿撞', [(x['pid'], x['name'], x['dclash']) for x in out if x['dclash']])
print('别名和库里别的行撞', [(x['pid'], x['name'], x['also_clash']) for x in out if x['also_clash']]); print('两个编号同一个名字', {k: v for k, v in seen.items() if len(v) > 1})
print('去掉 FC 以后变了的', [(x['pid'], x['raw'], x['name']) for x in out if x['raw'] != x['name']])
print('竞彩卖过的俱乐部'); print('；'.join('%s %s%s' % (x['pid'], x['name'], '（也写 ' + '、'.join(x['also']) + '）' if x['also'] else '') for x in out if x['jc_short'] and not x['national']))
print('只有 14 场印过的俱乐部'); print('；'.join('%s %s %d 场%s' % (x['pid'], x['name'], max(z[1] for z in x['printed']), '（也写 ' + '、'.join(x['also']) + '）' if x['also'] else '') for x in out if not x['jc_short'] and not x['national']))
print('国家队'); print('；'.join('%s %s%s %s' % (x['pid'], x['name'], '（也写 ' + '、'.join(x['also']) + '）' if x['also'] else '', '竞彩' if x['jc_short'] else '14 场 %d' % max(z[1] for z in x['printed'])) for x in out if x['national']))
