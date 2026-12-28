"""把 sfchist.py 的结果印成一行一个：写法＝库里的队（接口英文名）票数／出现次数。用法：python3 -I histlist.py <hist.json> <认队清单 apif_identity_matches.csv> <类：正式|临时|多|无>"""
import collections, csv, json, sys
csv.field_size_limit(10 ** 8); D = json.load(open(sys.argv[1], encoding='utf-8')); EN = collections.defaultdict(collections.Counter)
for r in csv.DictReader(open(sys.argv[2], encoding='utf-8', newline='')):
    EN[r['home_provider_id']][r['home']] += 1; EN[r['away_provider_id']][r['away']] += 1
def show(n): return n + ('（' + EN[n[10:]].most_common(1)[0][0] + '）' if n.startswith('apif:team:') and EN.get(n[10:]) else '')
want = sys.argv[3]; L = []
for n, o in D.items():
    k = o['votes']; c = '无' if not k else '多' if len(k) > 1 else ('正式' if ':' not in next(iter(k)) else '临时')
    if c == want: L.append((n, o, k))
L.sort(key=lambda x: -x[1]['count'])
print(len(L)); print('；'.join('%s＝%s %s／%d' % (n, '、'.join(show(x).replace('apif:team:', '') for x in k), '、'.join(map(str, k.values())), o['count']) if k else '%s %d（%s，%s）' % (n, o['count'], '、'.join(str(l) for l, _ in o['leagues'][:2]), o['years'][0] + '–' + o['years'][-1]) for n, o, k in L))
