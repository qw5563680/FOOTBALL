"""T237-3：库里还写着英文名、官方早就印过中文名的 51 支正式球队 → football-data 对照表的改名条目草稿（照 11-19 第二批、第三批的老办法：`reconcile_fd_aliases` 原地改名，编号、比赛、绑定都不动）。
证据：14 场胜负彩往期开奖记录（2004 年起）和竞彩官方赛果页（2025-11 起）里，这个中文名对应的比赛，日期、主客、比分、对手都是这支队。只读。
用法：PYTHONPATH=<仓库>/src python3 -B mk_zh50.py <eng2zh.json> <hist_2004.json> <jc_ids.json> <jcres.json> <d2> <数据提交号> <out 文件夹>"""
import collections, hashlib, json, os, sys
from zucai.sources.teams import normalize_team
ep, hp, ip, jp, d, commit, outd = sys.argv[1:8]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
FIX = {'格拉纳达CF': ('格拉纳达', '官方印的是「格拉纳达CF」，CF 是「足球俱乐部」的缩写，去掉。')}
ONE = {'Honka': '官方只印过一次：第 23086 期，2023-07-13 欧协联资格赛 托博尔 2:1 洪卡；接口那一场（1036989）日期、主客、比分都一样。'}
H = J(hp); pid = {o['pid']: o for o in J(ip) if o['pid']}; T = {r[0]: r[1] for r in L('teams.jsonl')}; by = {n: i for i, n in T.items()}; raw = {}
import csv
for r in csv.DictReader(open(d + '/fd_unmatched_teams.csv', encoding='utf-8')): raw.setdefault(r['normalized'], set()).add(r['raw_name'])
RES = collections.defaultdict(list)
for r in J(jp):
    if r['sectionsNo999'] and ':' in r['sectionsNo999']: RES[r['homeTeamId']].append(r); RES[r['awayTeamId']].append(r)
ent = collections.defaultdict(dict); ev = []; rows = []
for o in J(ep):
    if not o['name'] or o['already']: continue
    n, name = o['english'], o['name']; note = ''
    if name in FIX: name, note = FIX[name]
    assert normalize_team(name) == name and name not in by, name
    keys = {n} | {'apif:team:%d' % p for p in o['ids']}; W = []; other = []
    for k, v in H.items():
        if normalize_team(k) not in (o['name'], name) and not (o['printed'] and k == o['printed'][0][1]): continue
        for who, ms in v['evidence'].items(): (W if who in keys else other).extend(dict(m, printed_name=k, stored_as=who) for m in ms)
    jc = [pid[p] for p in o['ids'] if p in pid and pid[p]['short'] and normalize_team(pid[p]['short']) == name]; games = []
    for x in jc:
        for r in RES[x['jc']]: games.append(dict(official_match_id=str(r['matchId']), date=r['matchDate'], league=r['leagueNameAbbr'], home=r['homeTeam'], away=r['awayTeam'], score=r['sectionsNo999']))
    assert W or jc, n; assert len(W) >= 2 or (jc and jc[0]['same'] >= 2) or (n in ONE and len(W) == 1), (n, len(W)); note = note or ONE.get(n, ''); assert len(other) * 10 <= len(W) or not W, (n, len(W), other)
    r0 = raw.get(n, {n}); assert r0 == {n}, (n, r0)
    for lg in o['fd_leagues']: ent[lg][n] = dict(canonical=name, evidence_note='官方中文名见 data/identity_reviews/evidence/fd-names-batch4.json', status='proposed')
    W.sort(key=lambda m: m['date'], reverse=True)
    ev.append(dict(english=n, canonical=name, project_team_id=o['row'], provider_team_ids=o['ids'], fd_leagues=o['fd_leagues'], stored_matches=o['sources'], official_team_ids=[str(x['jc']) for x in jc], result_pages=dict(same=sum(x['same'] for x in jc), differ=sum(x['differ'] for x in jc), matches=games[:6]) if jc else None, draw_records=dict(matches=len(W), first=W[-1]['date'], last=W[0]['date'], printed=dict(collections.Counter(m['printed_name'] for m in W)), sample=W[:4]) if W else None, contrary=len(other), **(dict(note=note) if note else {})))
    rows.append((n, name, '、'.join(o['fd_leagues']), sum(o['sources'].values()), '竞彩' if jc else '14 场', (ev[-1]['result_pages'] or {}).get('same') or len(W), (W[0]['date'][:4] if W else '2026')))
for f, body in (('fd_names_50.json', {k: dict(sorted(v.items())) for k, v in sorted(ent.items())}), ('fd-names-batch4.json', dict(schema_version=1, data_commit=commit, archive_manifest_sha256=hashlib.sha256(open(d + '/feed_manifest.json', 'rb').read()).hexdigest(), sources=['中国体育彩票 14 场胜负彩往期开奖记录（数据分支 sfc/draws-*.jsonl）', '竞彩官方赛果页（数据分支 state/catalogue/**/jc/）'], teams=ev))):
    s = json.dumps(body, ensure_ascii=False, indent=2) + '\n'; open(outd + '/' + f, 'w', encoding='utf-8').write(s); print(f, len(s.encode()), hashlib.sha256(s.encode()).hexdigest())
print(len(rows), '支', sum(map(len, ent.values())), '条', {k: len(v) for k, v in ent.items()}); print('只有两三场见证的', [(r[0], r[1], r[5]) for r in rows if r[5] <= 3]); print('有反例的', [(e['english'], e['contrary']) for e in ev if e['contrary']])
print('有接口编号的', sum(bool(e['provider_team_ids']) for e in ev)); print('；'.join('%s %s（%s，%s %d）' % (r[0], r[1], r[2], r[4], r[5]) for r in rows))
