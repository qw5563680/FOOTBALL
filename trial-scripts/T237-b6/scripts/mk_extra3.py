"""换过编号的一支：伊拉克警察队（鲁警察）。5242 是 2020 到 2026-02 亚冠精英用的，今季接口把 5242 给了苏丹的一支队，伊拉克联赛和亚冠乙改用 28571。只写草稿。
用法：python3 -I mk_extra3.py <venues.jsonl> <第589班 teams.json> <公开网页原文 .raw> <取到的时间 UTC> <d2> <drafts> <数据提交> <out>"""
import datetime as dt, hashlib, json, re, sys
v, tp, raw, seen, d, dr, c, outp = sys.argv[1:]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda n: (json.loads(x) for x in open(d + '/' + n, encoding='utf-8'))
T = {r[1]: r[0] for r in L('teams.jsonl')}; old = J(dr + '/official/entries_official.json')['亚冠精英']['5242']; G = [json.loads(l) for l in open(v, encoding='utf-8')]
g = sorted((r for r in G if 28571 in (r[5], r[7])), key=lambda r: r[4]); o = sorted((r for r in G if 5242 in (r[5], r[7])), key=lambda r: r[4]); assert {r[1] for r in g} == {18} and {r[1] for r in o} == {17} and o[-1][4] < g[0][4]
text = open(raw, encoding='utf-8').read(); lines = text.split('\n'); page = []; cur = None
for i, l in enumerate(lines, 1):
    if re.search(r'\{\{(#invoke:)?[Ff]ootball ?box', l): cur = [i]
    if cur is not None: cur.append(l)
    if cur is not None and l.strip() == '}}':
        s = '\n'.join(cur[1:]); f = lambda k: (re.search(r'\|\s*%s\s*=\s*(.*)' % k, s) or [None, ''])[1]
        m = re.search(r'\|(\d{4})\|(\d+)\|(\d+)', f('date')); k = re.search(r'(\d+)[–-](\d+)', f('score'))
        if m and k and 'Al-Shorta SC' in s: page.append(('%s-%02d-%02d' % (m[1], int(m[2]), int(m[3])), 'home' if 'Al-Shorta SC' in f('team1') else 'away', int(k[1]), int(k[2]), cur[0]))
        cur = None
ft = [r for r in g if r[11] == 'FT']; mine = [(r[4][:10], 'home' if r[5] == 28571 else 'away', r[12], r[13]) for r in ft]; assert mine == [p[:4] for p in page] and len(mine) == 6, (mine, page)
today = {q: J(tp)[q] for q in ('5242', '28571')}
e = dict(binding_scope=dict(category='club/men/senior/first', leagues=['亚冠乙']), canonical='鲁警察', name='Al Shorta', status='proposed', evidence=[dict(kind='same_club_new_provider_id', data_commit=c, archive_manifest_sha256=old['evidence'][0]['archive_manifest_sha256'], provisional_team_row_id=str(T['apif:team:28571']), matches_in_league=len(g), first_kickoff=g[0][4][:10], last_kickoff=g[-1][4][:10], other_provider_team_id='5242', other_last_kickoff=o[-1][4][:10], leagues_this_season=today, home_grounds=sorted({r[9] + '，' + r[10] for r in g if r[5] == 28571})), dict(kind='public_page', url='https://en.wikipedia.org/wiki/2026%E2%80%9327_AFC_Champions_League_Two_group_stage?action=raw', fetched_utc=seen, sha256=hashlib.sha256(open(raw, 'rb').read()).hexdigest(), says='Al-Shorta SC（伊拉克）小组赛 6 场，日期、主客、比分和接口 28571 的 6 场逐场一样', lines=[p[4] for p in page], fixtures=['apif:%d' % r[0] for r in ft])])
json.dump({'亚冠乙': {'28571': e}}, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); print(json.dumps(e, ensure_ascii=False))
