"""哪些俱乐部 2024-07-01 以后踢过比赛、却一场国内联赛都没有，带接口编号、卖过几场。读数据分支的 jsonl（不用还原库）。
国家队（类别 national/…）整个去掉；类别没登记的赛事按登记表认。用法：python3 -I clubs2.py <数据文件夹> <仓库 data 目录> <草稿条目，逗号隔开> <14 场目录 state/sfc> <out.json>"""
import collections, glob, json, sys
d, cfg, drafts, sfc, outp = sys.argv[1:6]; SINCE = '2024-07-01'
J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda p: map(json.loads, open(p, encoding='utf-8'))
reg = J(cfg + '/league_map.json'); cats = {v['league']: v['category'] for v in J(cfg + '/identity_categories.json')['competitions'].values()}
kinds = dict.fromkeys(('丹超', '中超', '德丙', '葡甲', '瑞典超甲', '挪甲', '韩职K2'), 'league')
for comp in reg['competitions']:
    n, cat = comp['project_name'], comp['master_fields']['赛事类型']
    if cat in ('欧洲联赛及升降级', '欧洲以外联赛及升降级') and '升降级附加赛' not in n: kinds[n] = 'league'
    elif cat == '国家队': kinds[n] = 'national'
    elif cat == '国内杯赛及超级杯': kinds[n] = 'cup'
    elif n in ('欧冠', '欧罗巴', '欧协联', '欧洲超级杯'): kinds[n] = 'uefa'
    if n in kinds:
        for m in comp['mappings']:
            e = reg['providers'][m['provider']].get(m['code'])
            if m['status'] == 'verified' and e and e['status'] == 'verified': kinds.setdefault(e['config']['league'], kinds[n])
for l, c in cats.items():
    if c.startswith('national/'): kinds[l] = 'national'
names = {}; pid = collections.defaultdict(set)
for i, n, al in L(d + '/teams.jsonl'):
    names[i] = n
    for x in (n, *json.loads(al)):
        if x and x.startswith('apif:') and ':team:' in x: pid[i].add(int(x.rsplit(':', 1)[1]))
byname = {n: i for i, n in names.items()}
for D in [J(cfg + '/team_aliases/api_football.json')] + [J(p) for p in drafts.split(',') if p]:
    for e in D.values():
        for p, v in e.items():
            if isinstance(v, dict) and v.get('canonical') in byname and v.get('status') in ('approved', 'auto_verified', 'proposed'): pid[byname[v['canonical']]].add(int(p))
# 同一个接口编号的几份身份（正式、临时）算一家：队名大单并完以后就是一份
root = {i: i for i in names}
def find(x):
    while root[x] != x: root[x] = root[root[x]]; x = root[x]
    return x
first = {}
for i in sorted(names, key=lambda i: (':' in names[i], i)):
    for p in pid[i]:
        if p in first: root[find(i)] = find(first[p])
        else: first[p] = i
allp = collections.defaultdict(set); best = {}
for i in names:
    allp[find(i)] |= pid[i]
    if find(i) not in best or (':' in best[find(i)] and ':' not in names[i]): best[find(i)] = names[i]
sold = {m['match_id'] for f in glob.glob(sfc + '/*.json') for m in J(f)['matches'] if m.get('match_id')}
play = collections.defaultdict(collections.Counter); sale = collections.Counter(); jcl = collections.defaultdict(collections.Counter)
for r in L(d + '/matches.jsonl'):
    mid, src, lg, h, a, k, st = r[0], r[1], r[2], r[3], r[4], r[5], r[7]
    if k < SINCE or st == 'cancelled': continue
    for t in (find(h), find(a)):
        play[t][lg] += 1
        if src == 'jc' or mid in sold: sale[t] += 1; jcl[t][lg] += 1
out = []
for t, G in play.items():
    ks = {kinds.get(l, 'other') for l in G}
    if 'league' in ks or ks <= {'national'}: continue
    out.append(dict(team=t, name=best[t], pids=sorted(allp[t]), on_sale=sale[t], sold_in=dict(jcl[t]), leagues=dict(G), kinds=sorted(ks)))
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False)
s = [o for o in out if o['on_sale']]
print('缺联赛的俱乐部', len(out), '其中在卖的', len(s), '在卖里没有接口编号的', [o['name'] for o in s if not o['pids']])
print(collections.Counter(k for o in out for k in o['kinds'])); print('没归类的赛事', collections.Counter(l for o in out for l in o['leagues'] if kinds.get(l, 'other') == 'other').most_common(20))
for o in sorted(s, key=lambda o: -o['on_sale']): print(o['on_sale'], o['name'], o['pids'], o['sold_in'])
