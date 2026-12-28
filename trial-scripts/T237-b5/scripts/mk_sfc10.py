"""14 场还认不得的 10 个简称：批准条目草稿（500 网球队编号＋印出来的字 → 库里的队），证据＝哪一期第几场、库里同一时间同一对手的那一场。
用法：python3 -I mk_sfc10.py <state/sfc 目录> <数据文件夹> <数据提交号> <out.json>"""
import hashlib, json, os, sys
folder, d, commit, outp = sys.argv[1:5]; T = {r[0]: r[1] for r in map(json.loads, open(d + '/teams.jsonl', encoding='utf-8'))}
M = [json.loads(l) for l in open(d + '/matches.jsonl', encoding='utf-8')]; R = {json.loads(l)[0]: json.loads(l)[1:3] for l in open(d + '/results.jsonl', encoding='utf-8')}
W = {'96': ('sfc.json', '欧国联', '阿尔巴', '阿尔巴尼亚', ('26163', 3)), '97': ('sfc.json', '欧国联', '北爱', '北爱尔兰', ('26165', 11)),
     '2553': ('sfc_clubs.json', '欧协联', '红星', '贝红星', ('26185', 5)), '1096': ('sfc_clubs.json', '欧协联', '中日兰', '中日德兰', ('26185', 8)), '1295': ('sfc_clubs.json', '欧协联', '海杜克', '斯海杜克', ('26185', 8)),
     '2504': ('sfc_clubs.json', '欧协联', '帕福斯', 'Pafos', ('26185', 10)), '855': (None, '欧协联', '哈茨', 'apif:team:254', ('26185', 10)), '5760': (None, '欧协联', '巴战士', 'apif:team:3364', ('26185', 4)), '8706': (None, '欧协联', '里加FC', 'apif:team:10124', ('26185', 4)),
     '120': (None, '友谊赛', '马来', '马来西亚', ('26164', 1))}
WHY = {'2504': '等 #497 先建正式球队 Pafos（接口 3403）', '855': '库里只有接口临时编号 254（Heart Of Midlothian），要先建正式球队', '5760': '库里只有接口临时编号 3364（Borac Banja Luka），要先建正式球队', '8706': '库里只有接口临时编号 10124（Riga），要先建正式球队', '120': '国家队的简称表 sfc.json 现在只管欧国联，友谊赛没有地方登记'}
ALT = {'Pafos': {'Pafos', 'apif:team:3403', 'fdorg:team:11034'}, '贝红星': {'贝红星', 'apif:team:598', 'fdorg:team:7283'}, '中日德兰': {'中日德兰', 'apif:team:397'}, '斯海杜克': {'斯海杜克', 'apif:team:608'}}
out = []
for pid, (table, lg, lab, canon, (issue, seq)) in W.items():
    p = f'{folder}/{issue}.json'; raw = open(p, 'rb').read(); s = next(x for x in json.loads(raw)['issue']['snapshot'] if x['seq'] == seq)
    side = 'home' if str(s['provider_home_id']) == pid else 'away'; assert s[side] == lab and str(s[f'provider_{side}_id']) == pid, (pid, s)
    ok = ALT.get(canon, {canon}); hit = [r for r in M if r[5][:16] == s['kickoff_utc'][:16] and T[r[3 if side == 'home' else 4]] in ok]
    out.append(dict(table=table, league=lg, provider_id=pid, label=lab, canonical=canon, status='proposed', blocked_by=WHY.get(pid), evidence=dict(archive_commit=commit, sfc_state=f'state/sfc/{issue}.json', sfc_state_sha256=hashlib.sha256(raw).hexdigest(), sfc_fixture_id=s['fixture_id'], seq=seq, side=side, printed=f"{s['home']} 对 {s['away']}", kickoff_utc=s['kickoff_utc'], same_match_in_database=[dict(match_id=r[0], league=r[2], home=T[r[3]], away=T[r[4]], score=R.get(r[0])) for r in hit])))
    print(pid, lab, '→', canon, '｜', f"{s['home']} 对 {s['away']}", s['kickoff_utc'][:16], '｜', [(r[0], T[r[3]], T[r[4]], R.get(r[0])) for r in hit], '｜', WHY.get(pid) or '')
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
