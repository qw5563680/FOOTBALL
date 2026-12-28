"""往期开奖队名表（T242-2）第二版：正式名照「改名＋建队」全装上以后的写。写法和正式名（或库里的别名）一样的不用登记。
用法：python3 -I mk_hist2.py <hist_2004.json> <d2> <drafts> <仓库> <out.json> <清单.md>"""
import collections, json, sys
hp, d, dr, repo, out, md = sys.argv[1:]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8')); K = lambda s: ''.join(s.split())
D = J(hp); REN = {en: e['canonical'] for v in J(dr + '/final/1_football_data_co_uk_add.json').values() for en, e in v.items()}
names = {}
for i, n, a in L(d + '/teams.jsonl'): names[n] = {K(x) for x in [n, *(a if isinstance(a, list) else json.loads(a or '[]'))] if x}
for en, cn in REN.items(): names.setdefault(cn, set()).update(names.pop(en) | {K(cn)})
by = {}
api = J(repo + '/data/team_aliases/api_football.json')
for v in api.values():
    for q, e in v.items():
        if isinstance(e, dict) and e.get('status') in ('approved', 'auto_verified'): by[q] = REN.get(e['canonical'], e['canonical'])
for v in J(dr + '/final/2_api_football_add.json').values():
    for q, e in v.items(): assert by.setdefault(q, e['canonical']) == e['canonical'], q
for e in J(repo + '/data/api_football/nations_senior_approvals.json')['senior_approvals'] + J(dr + '/official/nations_official.json'): by.setdefault(e['provider_team_id'], e['canonical'])
new = {x['canonical'] for x in J(dr + '/final/2_first_teams.json')['decisions']} | {e['canonical'] for e in J(dr + '/official/nations_official.json')}
for n in new: names.setdefault(n, set()).add(K(n))
CN5 = {'BSC Young Boys': '年轻人', 'Antwerp': '安特卫普', 'Shakhtar Donetsk': '顿涅茨克矿工', 'Qarabag': '卡拉巴赫', 'Pafos': '帕福斯'}
SHORT = {'比森阿泰尔': '比森'}   # 同一行还印着简称，程序拿简称就认得
tab = {}; same = []; prov = []; none = []
for n, o in sorted(D.items(), key=lambda x: (-x[1]['count'], x[0])):
    if not o['votes']:
        lg0 = (o['leagues'] or [[None]])[0][0]; hit = [x for x, v in names.items() if K(n) in v or (n in SHORT and K(SHORT[n]) in v)] if lg0 else []
        (same.append((n, hit[0], 0)) if len(hit) == 1 else none.append((n, o))); continue
    votes = collections.Counter(); ev = collections.defaultdict(list)
    for c, k in o['votes'].items():
        f = by.get(c[10:], c) if c.startswith('apif:team:') else CN5.get(c, REN.get(c, c)); votes[f] += k; ev[f] += o['evidence'][c]
    c, k = votes.most_common(1)[0]
    if sum(votes.values()) - k > max(1, k // 50): raise SystemExit(f'{n} 证据不一致：{votes}')
    if ':' in c: prov.append((n, c, k, o)); continue
    assert c in names, c
    if K(n) in names[c]: same.append((n, c, k)); continue
    own = [x for x, v in names.items() if K(n) in v]; assert not own, (n, c, own)
    E = sorted(ev[c], key=lambda e: e['date']); pick = [E[0]] + ([E[len(E) // 2]] if len(E) > 2 else []) + ([E[-1]] if len(E) > 1 else [])
    tab[n] = dict(canonical=c, status='proposed', matches=k, occurrences=o['count'], evidence=pick)
open(out, 'w', encoding='utf-8').write(json.dumps(dict(version=1, names=tab), ensure_ascii=False, indent=1) + '\n')
one = [n for n, e in tab.items() if e['matches'] == 1]; han = lambda s: any('\u3400' <= x <= '\u9fff' for x in s)
with open(md, 'w', encoding='utf-8') as w:
    w.write(f"# 往期开奖记录里认不出的队名（2004 年起）：要登记的 {len(tab)} 个\n\n写法＝球队正式名（对上几场／出现几次）。正式名照改名、建队都装上以后的写。\n\n" + '；'.join(f"{n}＝{e['canonical']}（{e['matches']}／{e['occurrences']}）" for n, e in tab.items()))
    w.write(f"\n\n只有一场证据的 {len(one)} 个：" + '、'.join(f"{n}＝{tab[n]['canonical']}" for n in one) + f"\n\n## 不用登记的 {len(same)} 个：改名、建队装上以后，写法和正式名一样\n\n" + '、'.join(n + ('（同一行还印着简称「%s」，程序靠简称认得；库里没有那一场，登记不了）' % SHORT[n] if n in SHORT else '') for n, c, k in same))
    w.write(f"\n\n## 还只有临时编号的 {len(prov)} 个（少年队、女足国家队）\n\n" + '；'.join(f"{n}＝{c[10:]}（{k}／{o['count']}）" for n, c, k, o in prov) + f"\n\n## 没有对上的 {len(none)} 个（照实列着，不猜）：2019 年 7、8 月有 27 期官方记录坏了（19086 到 19112），主队那一列整期印成同一个简称，也没有日期；别的是 2023 年女足世界杯、亚运男足的国家队，库里没有这些比赛\n\n" + '；'.join(f"{n}（{o['count']} 次）" for n, o in none) + '\n')
print('要登记', len(tab), '其中一场证据', len(one), '；不用登记', len(same), '；还是临时', len(prov), [n for n, *_ in prov], '；没证据', len(none), '；正式名没有中文的', [(n, e['canonical']) for n, e in tab.items() if not han(e['canonical'])])
