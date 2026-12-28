"""14 场今天还没对上的场次：每一边的简称（500 网球队编号＋印出来的字）现在有没有批过的简称、或者就是库里的队名／别名。只读。
用法：PYTHONPATH=src python sfc43.py <数据文件夹> <state/sfc 目录>"""
import collections, glob, json, sys
from zucai.sfc_club_names import _table, club_name
from zucai.sources.teams import normalize_team
d, folder = sys.argv[1:3]
names = collections.defaultdict(set)
for i, n, al in map(json.loads, open(d + '/teams.jsonl', encoding='utf-8')):
    for x in (n, *json.loads(al)):
        if x: names[x].add(n)
bylabel = collections.defaultdict(set)
for (lg, pid), e in _table().items(): bylabel[pid].add((lg, e['label'], e['canonical']))
miss = collections.OrderedDict(); ok = 0; full = 0
for f in sorted(glob.glob(folder + '/*.json')):
    doc = json.load(open(f, encoding='utf-8')); have = {m['seq'] for m in doc['matches']}
    for s in doc['issue']['snapshot']:
        if s['seq'] in have: continue
        res = []
        for side in ('home', 'away'):
            lab, pid = s[side], s.get('provider_' + side + '_id'); c = club_name(s['league'], pid, lab, across_competitions=True) or club_name({'亚冠杯': '亚冠精英', '意杯': '意大利杯'}.get(s['league'], s['league']), pid, lab, across_competitions=True)
            n = normalize_team(lab)
            hit = c or (sorted(names.get(n, ()))[0] if names.get(n) else None)
            res.append(hit)
            if not hit: miss.setdefault((pid, lab), []).append((doc['issue']['issue_no'], s['seq'], s['league'], side, s['away' if side == 'home' else 'home'], s['kickoff_utc'][:10], sorted(bylabel.get(str(pid), ()))))
        full += all(res)
        print(doc['issue']['issue_no'], s['seq'], s['league'], s['home'], '→', res[0], '｜', s['away'], '→', res[1])
print('两边现在都认得的场', full); print('还认不得的（编号、简称）', len(miss))
for k, v in miss.items(): print(k, v)
