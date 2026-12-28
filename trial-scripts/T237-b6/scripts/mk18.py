"""C118：15 个赛事里、有一边还是接口临时身份就不拿来学的那 18 支。出两份草稿：本赛事的对照条目、建队清单条目（格式照 #554 的 identity_first_teams.py）。只读。
用法：python3 -I mk18.py <venues.jsonl> <数据文件夹> <league_map.json> <hist_2004.json> <数据提交号> <out 文件夹>"""
import collections, hashlib, json, sys
venues, d, lmap, hist, commit, outd = sys.argv[1:7]
V = [json.loads(l) for l in open(venues, encoding='utf-8')]
T = {r[1]: r[0] for r in (json.loads(l) for l in open(d + '/teams.jsonl', encoding='utf-8'))}
D = json.load(open(hist, encoding='utf-8')); manifest = hashlib.sha256(open(d + '/feed_manifest.json', 'rb').read()).hexdigest()
CODE = {'芬超': 244, '日职': 98, '瑞超': 113, '挪超': 103, '美职': 253}
# 编号 → 正式名（有官方印过中文名的写中文名；没有的写英文名）、说明
W = {'芬超': {1170: ('PS Kemi Kings', ''), 1171: ('JJK', ''), 2243: ('MyPa', ''), 1173: ('PK-35 Vantaa', '和 10669（PK-35，在 111 条里）是两个编号，各建各的，不凭名字并。'), 2081: ('KPV Kokkola', '')},
     '日职': {304: ('松本山雅', '官方中文名：2021 年 6 月那一期 14 场的开奖公告印过。')},
     '瑞超': {812: ('Falkenbergs FF', '2026 年瑞典超甲第二，2027 年回瑞超；要赶在那以前建好。'), 764: ('Jonkopings Sodra', ''), 765: ('AFC Eskilstuna', '接口写的是老名字 Vasby United；2017、2019 年在瑞超踢的是 AFC Eskilstuna，主场就是埃斯基尔斯图纳的 Tunavallen。'), 813: ('Gefle IF', ''), 368: ('Dalkurd FF', ''), 369: ('Trelleborg', ''), 6706: ('Utsikten', ''), 2175: ('IK Brage', '')},
     '挪超': {758: ('Sogndal', ''), 322: ('Ranheim', '')},
     '美职': {8007: ('Whitecaps', '和库里的温哥华（1603，2016 年起）是同一家、接口换过号；并成一支的话温哥华的美职比赛全都不进训练，所以另建一支、登记「同一家、换过号、不并」。'), 13173: ('Chivas USA', '')}}
taken = {n.casefold() for n in T}; ent = {}; dec = []
for lg, ids in W.items():
    for i, (canon, note) in ids.items():
        ms = [r for r in V if r[1] == CODE[lg] and i in (r[5], r[7])]; nm = collections.Counter(r[6] if r[5] == i else r[8] for r in ms).most_common(1)[0][0]
        row = T['apif:team:%d' % i]; assert canon.casefold() not in taken, canon
        ev = dict(kind='archived_league_seasons', data_commit=commit, archive_manifest_sha256=manifest, provisional_team_row_id=row, matches_in_league=len(ms), seasons=sorted({r[2] for r in ms}), first=min(r[4] for r in ms)[:10], last=max(r[4] for r in ms)[:10], home_grounds=[list(x) for x in collections.Counter(r[9] for r in ms if r[5] == i and r[9]).most_common(3)], other_competitions={str(k): v for k, v in collections.Counter(r[1] for r in V if i in (r[5], r[7]) and r[1] != CODE[lg]).items()})
        if note: ev['note'] = note
        evs = [ev]
        if i == 304:
            nmcn = D['松本山雅']['evidence']['apif:team:304']; evs.append(dict(kind='official_draw_record_name', printed_name='松本山雅', matches=nmcn, note='中国体育彩票 14 场胜负彩往期开奖记录里印的名字；对手、日期、同一边、比分都对得上。'))
        ent.setdefault(lg, {})[str(i)] = dict(binding_scope=dict(category='club/men/senior/first', leagues=[lg]), canonical=canon, name=nm, status='proposed', evidence=evs)
        dec.append(dict(action='create_first_team', provider='apif', provider_team_id=str(i), competition_id=str(CODE[lg]), category='club/men/senior/first', canonical=canon, status='proposed', evidence=evs))
for name, body in (('entries_c118.json', ent), ('first_teams_c118.json', dict(version=1, decisions=dec))):
    s = json.dumps(body, ensure_ascii=False, indent=2) + '\n'; open(outd + '/' + name, 'w', encoding='utf-8').write(s); print(name, len(s.encode()), hashlib.sha256(s.encode()).hexdigest())
print(len(dec), '场', sum(x['evidence'][0]['matches_in_league'] for x in dec))
