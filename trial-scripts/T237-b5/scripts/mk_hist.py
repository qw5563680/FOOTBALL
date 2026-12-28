"""把 sfchist.py 找到的证据写成往期开奖队名表的草稿（只收指到正式球队的；每个写法留最早、中间、最近三场证据，matches 是一共对上几场）。
用法：python3 -I mk_hist.py <hist_2004.json> <teams.jsonl> <out.json> <清单.md> [认队清单 apif_identity_matches.csv]"""
import collections, csv, json, sys
D = json.load(open(sys.argv[1], encoding='utf-8')); T = {json.loads(l)[1] for l in open(sys.argv[2], encoding='utf-8')}; csv.field_size_limit(10 ** 8)
EN = collections.defaultdict(collections.Counter)
if len(sys.argv) > 5:
    for r in csv.DictReader(open(sys.argv[5], encoding='utf-8', newline='')): EN[r['home_provider_id']][r['home']] += 1; EN[r['away_provider_id']][r['away']] += 1
names = {}; prov = []; none = []; later = []
for n, o in sorted(D.items(), key=lambda x: (-x[1]['count'], x[0])):
    if not o['votes']: none.append((n, o)); continue
    c = max(o['votes'], key=o['votes'].get); k = o['votes'][c]
    if sum(o['votes'].values()) - k > max(1, k // 50): raise SystemExit(f'{n} 证据不一致：{o["votes"]}')
    if ':' in c: prov.append((n, c, k, o)); continue
    E = o['evidence'][c]; pick = [E[0]] + ([E[len(E) // 2]] if len(E) > 2 else []) + ([E[-1]] if len(E) > 1 else [])
    names[n] = dict(canonical=c, status='proposed', matches=k, occurrences=o['count'], evidence=pick)
    if c not in T: names[n]['needs'] = '#497 新建的正式球队'; later.append(n)
json.dump(dict(version=1, names=names), open(sys.argv[3], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
one = [n for n, e in names.items() if e['matches'] == 1]
with open(sys.argv[4], 'w', encoding='utf-8') as w:
    w.write(f"# 往期开奖记录里认不出的队名：找到了是谁的 {len(names)} 个\n\n写法＝库里的队（对上几场／出现几次）\n\n" + '；'.join(f"{n}＝{e['canonical']}（{e['matches']}／{e['occurrences']}）" for n, e in names.items()))
    w.write(f"\n\n只有一场证据的 {len(one)} 个：" + '、'.join(one) + f"\n\n要等 #497 先建正式球队的 {len(later)} 个：" + '、'.join(later))
    w.write(f"\n\n## 对得上、可库里还只有临时编号的 {len(prov)} 个（要先建正式球队）\n\n" + '；'.join(f"{n}＝{c[10:]} {EN[c[10:]].most_common(1)[0][0] if EN.get(c[10:]) else ''}（{k}／{o['count']}）" for n, c, k, o in prov))
    w.write(f"\n\n## 找不到证据的 {len(none)} 个（照实列着，不猜）\n\n" + '；'.join(f"{n}（{o['count']} 次）" for n, o in none) + '\n')
print('正式', len(names), '其中一场证据', len(one), '等 #497', later, '临时', len(prov), '没证据', len(none))
