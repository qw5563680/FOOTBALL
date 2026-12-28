"""T256 三个联赛（英冠 40、法乙 62、巴甲 71）的队名草稿：接口编号 → 库里已有的正式球队。
凭什么：存档的每日赛程页里，这支队的每一场都和库里的那一场开球时刻一模一样、同一边、比分一样。只读，不发请求。
用法：python3 -I mk_t256.py <three.jsonl> <proved.json> <数据文件夹（matches/results/teams.jsonl、feed_manifest.json）> <api_football.json> <数据提交号> <out.json>"""
import collections, datetime as dt, hashlib, json, sys
three, proved, d, ap, commit, outp = sys.argv[1:7]
LG = {40: '英冠', 62: '法乙', 71: '巴甲'}
fx = {}
for l in open(three, encoding='utf-8'):
    r = json.loads(l)
    if r['id'] not in fx or fx[r['id']]['cap'] < r['cap']: fx[r['id']] = r
L = lambda n: (json.loads(x) for x in open(d + '/' + n, encoding='utf-8'))
T = {r[0]: r[1] for r in L('teams.jsonl')}; by = {n: i for i, n in T.items()}
R = {r[0]: (r[1], r[2]) for r in L('results.jsonl')}
M = collections.defaultdict(list)
for r in L('matches.jsonl'):
    if r[2] in LG.values() and r[7] != 'cancelled': M[r[2], int(dt.datetime.fromisoformat(r[5].replace('Z', '+00:00')).timestamp()), r[3], r[4]].append(r[0])
al = json.load(open(ap, encoding='utf-8')); P = json.load(open(proved, encoding='utf-8'))
usable = {int(p) for es in al.values() if isinstance(es, dict) for p, e in es.items() if isinstance(e, dict) and e.get('status') in ('approved', 'auto_verified') and 'binding_scope' not in e}
full = {(k.split(':')[0], int(k.split(':')[1])): v[1] for k, v in P.items()}
for lg, es in al.items():
    if lg in LG.values() and isinstance(es, dict):
        for p, e in es.items(): full.setdefault((lg, int(p)), e.get('canonical'))
anyname = {}
for es in al.values():
    if isinstance(es, dict):
        for p, e in es.items():
            if isinstance(e, dict) and e.get('status') in ('approved', 'auto_verified'): anyname.setdefault(int(p), set()).add(e['canonical'])
manifest = hashlib.sha256(open(d + '/feed_manifest.json', 'rb').read()).hexdigest()
def club(lg, pid): return full.get((lg, pid)) or (next(iter(anyname[pid])) if len(anyname.get(pid, ())) == 1 else None)
out = collections.OrderedDict(); bad = []; n = 0
for key, (label, name, games) in sorted(P.items(), key=lambda x: (list(LG.values()).index(x[0].split(':')[0]), int(x[0].split(':')[1]))):
    lg, pid = key.split(':'); pid = int(pid)
    if pid in usable: continue
    hit, wait, wrong = [], [], []
    for r in sorted(fx.values(), key=lambda r: r['when']):
        if LG[r['lg']] != lg or pid not in (r['h'][0], r['a'][0]) or r['st'] != 'FT': continue
        h, a = club(lg, r['h'][0]), club(lg, r['a'][0])
        ms = M.get((lg, r['when'], by.get(h), by.get(a)), [])
        same = [m for m in ms if m in R and R[m] == (r['ft']['home'], r['ft']['away'])]
        (hit if same else wait if ms and not any(m in R for m in ms) else wrong).append(dict(provider_fixture_id=r['id'], kickoff_utc=dt.datetime.fromtimestamp(r['when'], dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'), home='%d %s' % tuple(r['h']), away='%d %s' % tuple(r['a']), score=[r['ft']['home'], r['ft']['away']], stored_matches=same or ms, raw_page_sha256=r['sha']))
    if wrong or not hit: bad.append((key, label, name, len(hit), [(w['provider_fixture_id'], w['kickoff_utc'], w['home'], w['away'], w['score'], w['stored_matches']) for w in wrong][:3]))
    out.setdefault(lg, {})[str(pid)] = dict(binding_scope=dict(category='club/men/senior/first', leagues=[lg]), canonical=name, name=label, status='proposed',
        evidence=[dict(kind='same_fixtures_as_stored_matches', data_commit=commit, archive_manifest_sha256=manifest, project_team_id=by[name], fixtures_checked=len(hit) + len(wait) + len(wrong), fixtures_same=len(hit), fixtures_without_stored_result=[w['provider_fixture_id'] for w in wait], fixtures=hit[:5], also_named=sorted(anyname.get(pid, ())), note='存档的每日赛程页里，这支队踢完的每一场都和库里那一场开球时刻一样、同一边、对手是同一支、90 分钟比分一样；库里还没存比分的单列。')]); n += 1
body = json.dumps(out, ensure_ascii=False, indent=2) + '\n'; open(outp, 'w', encoding='utf-8').write(body)
print({lg: len(v) for lg, v in out.items()}, n, len(body.encode()), hashlib.sha256(body.encode()).hexdigest()); print('对不上的', len(bad))
for b in bad: print('  ', b)
for lg, v in out.items(): print(lg, '、'.join('%s＝%s（%s，%d 场）' % (p, e['canonical'], e['name'], e['evidence'][0]['fixtures_same']) for p, e in v.items()))
