"""竞彩那场的结果写着「取消」的，jc_ids.py 不看；只在这种场次里出现过的球队补进来：按日期（北京）、同一赛事、对手已认得的编号，去接口的赛程里找，只有一场才认。
用法：python3 -I jc_cancelled.py <jcres.json> <venues.jsonl> <d2> <jc_ids.json> <names310.json> <jc_ids 新> <names 新>"""
import collections, datetime as dt, json, sys
jp, vp, d, ip, np, io, no = sys.argv[1:8]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8'))
LG = {'欧协联': 848, '欧罗巴': 3, '欧冠': 2, '亚冠精英': 17, '亚冠乙': 18, '解放者杯': 13}; I = J(ip); have = {x['jc']: x for x in I}; N = J(np)
T = {r[0]: r[1] for r in L(d + '/teams.jsonl')}; row = {n: i for i, n in T.items()}; M = collections.defaultdict(lambda: collections.Counter())
for r in L(d + '/matches.jsonl'):
    if r[7] != 'cancelled':
        for t in (r[3], r[4]): M[t][r[2]] += 1
V = collections.defaultdict(list)
for v in L(vp):
    if v[4] >= '2025-10-25': V[v[1]].append(v)
bj = lambda s: (dt.datetime.fromisoformat(s[:19]) + dt.timedelta(hours=8)).date().isoformat()
for r in J(jp):
    for a, b in (('home', 'away'), ('away', 'home')):
        q = r[a + 'TeamId']
        if q in have or not have.get(r[b + 'TeamId']) or not have[r[b + 'TeamId']]['pid']: continue
        opp = have[r[b + 'TeamId']]['pid']; hit = [v for v in V[LG[r['leagueNameAbbr']]] if bj(v[4]) == r['matchDate'] and v[7 if b == 'away' else 5] == opp]
        assert len(hit) == 1, (r, hit); v = hit[0]; p, en = (v[5], v[6]) if a == 'home' else (v[7], v[8]); s = r[a + 'Team']; f = r['all' + a.capitalize() + 'Team']
        w = dict(official_match_id=str(r['matchId']), date=r['matchDate'], league=r['leagueNameAbbr'], home=r['homeTeam'], away=r['awayTeam'], score='竞彩写着「%s」，没有比分可对' % r['sectionsNo999'], provider_match_id='apif:%d' % v[0], provider_score='%s:%s' % (v[12], v[13]))
        I.append(dict(jc=q, short=s, full=f, leagues={r['leagueNameAbbr']: 1}, pid=p, english=en, same=0, differ=0, cancelled=[w]))
        i = row['apif:team:%d' % p]; N.append(dict(pid=p, row=i, jc_short=s, jc_full=f, jc_leagues={r['leagueNameAbbr']: 1}, jc_same=0, printed=[], stored=dict(M[i]), games=sum(M[i].values()), national=False, drafted=False, name=s, raw=s)); print(s, f, p, en, dict(M[i]), w)
json.dump(I, open(io, 'w', encoding='utf-8'), ensure_ascii=False); json.dump(N, open(no, 'w', encoding='utf-8'), ensure_ascii=False); print(len(I), len(N))
