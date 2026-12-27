"""把 knock_all / entry_round / near_all 的输出只留「有正式名字、或在我们收的联赛里踢过」的编号。只读。
用法：python3 -I filter_ids.py <数据文件夹> <league_map.json> <主干 api_football.json> <草稿文件夹> <proved.json> <输出文件> <第几列是编号>"""
import csv, glob, json, sys
csv.field_size_limit(10 ** 8)
d, lm, main, drafts, proved, src, col = sys.argv[1:8]; col = int(col)
P = json.load(open(lm, encoding='utf-8'))['providers']['apif']
CUPS = {'45', '48', '66', '81', '90', '96', '102', '105', '115', '137', '143', '73', '294', '46', '101'}
country = {k: (v.get('identity_country') or (v.get('config') or {}).get('api_country') or (v.get('config') or {}).get('country')) for k, v in P.items()}
league = {}
for r in csv.DictReader(open(d + '/apif_identity_matches.csv', encoding='utf-8', newline='')):
    if r['league_id'] not in CUPS and country.get(r['league_id']) not in (None, 'World'):
        for p in (r['home_provider_id'], r['away_provider_id']): league.setdefault(p, set()).add(r['league'])
name = {}
for f in [main] + sorted(glob.glob(drafts + '/u*/entr*.json')):
    for l, e in json.load(open(f, encoding='utf-8')).items():
        if isinstance(e, dict):
            for k, x in e.items():
                if isinstance(x, dict) and x.get('canonical'): name.setdefault(k, x['canonical'])
pv = json.load(open(proved, encoding='utf-8'))
for k, x in (pv.items() if isinstance(pv, dict) else []):
    name.setdefault(str(k).split('/')[-1], str(x)[:40])
n = 0
for l in open(src, encoding='utf-8'):
    w = l.split()
    if len(w) <= col: continue
    p = w[col]
    if p in name or p in league:
        if any(g in l for g in ('[Northern - ', '[Southern - ')) or (w[0] == '日联赛杯' and '1st Round - ' in l): continue
        n += 1; print(('有名：' + name[p]) if p in name else ('联赛：' + '、'.join(sorted(league[p]))), '｜', l.rstrip()[:420])
print('留下', n)
