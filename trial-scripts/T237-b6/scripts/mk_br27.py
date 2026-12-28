"""巴甲 2027 要升上来、库里还没有正式名的 2 支：本联赛和巴西杯的批准条目、建队清单条目（格式照 #554 的 identity_first_teams.py）。
用法：python3 -I mk_br27.py <venues.jsonl> <探路 rows.jsonl> <数据文件夹 d2> <数据提交号> <探路数据提交号> <out 文件夹>"""
import collections, hashlib, json, sys
vp, rp, d, commit, pcommit, outd = sys.argv[1:7]; L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8'))
T = {r[1]: r[0] for r in L(d + '/teams.jsonl')}; sha = hashlib.sha256(open(d + '/feed_manifest.json', 'rb').read()).hexdigest(); taken = {n.casefold() for n in T}
W = {7834: ('Novorizontino', '巴乙 2026 第 1 名，直接升上来'), 142: ('Vila Nova', '巴乙 2026 第 3 名，附加赛 1:1、2:0 赢 Atletico Goianiense 升上来')}
V = [v for v in L(vp) if v[1] == 73 and (v[5] in W or v[7] in W)]; R = [r for r in L(rp) if r[1] == 72 and (r[7] in W or r[9] in W)]
ent = {}; dec = []
for i, (canon, how) in W.items():
    assert canon.casefold() not in taken; row = T['apif:team:%d' % i]; ms = [v for v in V if i in (v[5], v[7])]; rs = [r for r in R if i in (r[7], r[9])]
    nm = {r[8] if r[7] == i else r[10] for r in rs} | {v[6] if v[5] == i else v[8] for v in ms}; assert nm == {canon}, nm
    ev = dict(kind='archived_league_seasons', data_commit=commit, archive_manifest_sha256=sha, provisional_team_row_id=row, matches_in_league=len(ms), seasons=sorted({v[2] for v in ms}), first=min(v[4] for v in ms)[:10], last=max(v[4] for v in ms)[:10], home_grounds=[list(x) for x in collections.Counter(r[11] for r in rs if r[7] == i and r[11]).most_common(3)],
              second_tier=dict(competition='巴乙（接口 72）', season=2026, matches=len(rs), data_commit=pcommit, archive='state/catalogue/52181937697-1/season-pages'), note=how + '；2027 年 1 月底开始踢巴甲，竞彩卖巴甲。没有官方印过的中文名，先写英文名；竞彩第一次卖它、印出中文名以后再改名请批。')
    for lg in ('巴西杯', '巴甲'):
        ent.setdefault(lg, {})[str(i)] = dict(binding_scope=dict(category='club/men/senior/first', leagues=[lg]), canonical=canon, name=canon, status='proposed', evidence=[ev])
    dec.append(dict(action='create_first_team', provider='apif', provider_team_id=str(i), competition_id='73', category='club/men/senior/first', canonical=canon, status='proposed', evidence=[ev]))
    print(i, canon, '巴西杯', len(ms), '巴乙', len(rs), ev['home_grounds'][:2])
for name, body in (('entries_br27.json', ent), ('first_teams_br27.json', dict(version=1, decisions=dec))):
    s = json.dumps(body, ensure_ascii=False, indent=2) + '\n'; open(outd + '/' + name, 'w', encoding='utf-8').write(s); print(name, len(s.encode()), hashlib.sha256(s.encode()).hexdigest())
