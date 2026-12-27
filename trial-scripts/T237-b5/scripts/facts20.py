"""「要人看」的杯赛组逐组数事实：正式球队、场数、日期、英文名、别处的生效对照、并进来以后隔 3–48 小时的对（连同这个编号挂在临时身份名下的别的赛事一起看）。只读。
用法：python3 -I facts20.py <数据文件夹> <主干 api_football.json> <草稿文件夹> <proved.json> <组清单 txt：一行 赛事/编号> <out.json>"""
import collections, csv, glob, json, sys
from datetime import datetime
csv.field_size_limit(10 ** 8)
d, mainp, drafts, provedp, listp, outp = sys.argv[1:7]
ts = lambda s: datetime.strptime(s[:19], '%Y-%m-%dT%H:%M:%S')
load = lambda n: map(json.loads, open(d + '/' + n, encoding='utf-8'))
T = {r[0]: r[1] for r in load('teams.jsonl')}; row = {v: k for k, v in T.items()}
R = {r[0]: r[3] for r in load('match_rounds.jsonl')}
S = {r[0]: r for r in load('results.jsonl')}
by = collections.defaultdict(list)
for r in load('matches.jsonl'):
    by[r[3]].append(r); by[r[4]].append(r)
entries = collections.defaultdict(list)
for f, tag in [(mainp, '主干')] + [(p, '草稿') for p in sorted(glob.glob(drafts + '/u*/entr*.json'))]:
    for l, e in json.load(open(f, encoding='utf-8')).items():
        if isinstance(e, dict):
            for k, x in e.items():
                if isinstance(x, dict) and x.get('canonical') and (tag == '草稿' or x['status'] in ('approved', 'auto_verified')): entries[k].append((l, x['status'], x['canonical'], x.get('name'), tag))
for k, v in json.load(open(provedp, encoding='utf-8')).items(): entries[k.split(':')[1]].append((k.split(':')[0], 'T256 同场见证 %s 场' % v[2], v[1], v[0], 'T256'))
eng = {(r['league'], r['team_id']): r['english_name'] for r in csv.DictReader(open(d + '/apif_unmatched_teams.csv', encoding='utf-8', newline=''))}
review = {(r['league'], r['provider_team_id']): r for r in csv.DictReader(open(d + '/apif_identity_review.csv', encoding='utf-8', newline=''))}
out = []
for line in open(listp, encoding='utf-8'):
    line = line.strip()
    if not line: continue
    lg, pid = line.split('/'); e = entries[pid]; canon = sorted({x[2] for x in e}); assert len(canon) == 1, (line, canon)
    prov, proj = row['apif:team:' + pid], row[canon[0]]
    grp = [m for m in by[prov] if m[2] == lg]
    seq = sorted({m[0]: m for m in by[proj] + by[prov]}.values(), key=lambda m: (m[5], m[0])); near = []; dup = 0
    for a, b in zip(seq, seq[1:]):
        h = (ts(b[5]) - ts(a[5])).total_seconds() / 3600
        if h <= 3: dup += 1
        elif h < 48 and lg in (a[2], b[2]):
            near.append(dict(hours=round(h, 2), matches=[dict(match_id=m[0], league=m[2], kickoff_utc=m[5][:19] + 'Z', home=T[m[3]], away=T[m[4]], score=S[m[0]][1:3] if m[0] in S else None, status=m[7], round=R.get(m[0])) for m in (a, b)]))
    rv = review.get((lg, pid))
    out.append(dict(group=line, league=lg, pid=pid, canonical=canon[0], proj=proj, prov=prov, count=len(grp), statuses=dict(collections.Counter(m[7] for m in grp)), first=min(m[5] for m in grp)[:10], last=max(m[5] for m in grp)[:10],
                    english=eng.get((lg, pid)), elsewhere=e, review=rv and dict(section=rv['section'], reason=rv['reason'], count=int(rv['count']), closest_hours=rv['closest_hours'], closest_matches=rv['closest_matches']), same_match_twice=dup, near=near))
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
for x in out:
    print(x['group'], x['canonical'], x['count'], x['statuses'], x['first'], x['last'], x['english'], '｜别处', [(l, s, t) for l, s, c, n, t in x['elsewhere']], '｜清单', x['review'] and (x['review']['section'], x['review']['count']))
    for n in x['near']: print('     ', n['hours'], ' / '.join('%s %s %s %s %s %s [%s]' % (m['match_id'], m['league'], m['kickoff_utc'][:16], m['home'], m['score'] or m['status'], m['away'], m['round']) for m in n['matches']))
