"""T237-3 的队名大单第三版：把最后要装的每一样汇成一份能逐条看的文件。只读草稿和存档；数都从草稿和存档里数，不手写。
用法：python3 -I mk_total3.py <drafts> <d2> <仓库> <after_install.json> <out.md>"""
import collections, glob, json, sys
dr, d, repo, repo_after, outp = sys.argv[1:6]
O = lambda p: json.load(open(p, encoding='utf-8')); J = lambda p: O(dr + '/' + p); L = lambda n: (json.loads(x) for x in open(d + '/' + n, encoding='utf-8'))
T = {r[0]: r[1] for r in L('teams.jsonl')}; by = {n: i for i, n in T.items()}; C = collections.Counter(); A = collections.Counter()
for r in L('matches.jsonl'):
    for t in (r[3], r[4]): C[r[2], t] += 1; A[t] += 1
FD = J('final/1_football_data_co_uk_add.json'); REN = {en: e['canonical'] for v in FD.values() for en, e in v.items()}; ADD = J('final/2_api_football_add.json'); DEC = J('final/2_first_teams.json')['decisions']; CH = J('final/2_api_football_change.json')
EV = {t['provider_team_id']: t for t in J('official/t237-official-names.json')['teams']}; 
for x in DEC:   # 官方开奖记录印过名字、证据写在自己条目里的（松本山雅）
    for v in ADD.values():
        e = v.get(x['provider_team_id']); w = [y for y in e['evidence'] if y['kind'] == 'official_draw_record_name'] if e else []
        if w and x['provider_team_id'] not in EV: EV[x['provider_team_id']] = dict(provider_name=e['name'], draw_records=dict(matches=len(w[0]['matches'])))
Z = {t['english']: t for t in J('zh50/fd-names-batch4.json')['teams']}
def seen(t):
    a = []; r = t.get('result_pages'); w = t.get('draw_records'); s = t.get('stored_matches'); s = s if isinstance(s, list) else None; g0 = t.get('public_page'); off = (r or {}).get('cancelled') or []; n = (r or {}).get('same', 0) + (w or {}).get('matches', 0) + len(s or ()) + (g0.get('matches', 2) if g0 else 0) + len(off)
    if r and r['same']: a.append('竞彩 %d' % r['same'])
    elif s: a.append('竞彩 %d' % len(s))
    if w: a.append('14 场 %d' % w['matches'])
    if off: a.append('竞彩卖过、没开奖 %d' % len(off))
    if g0: a.append('公开赛季页 %d' % g0.get('matches', 2))
    return '、'.join(a), n
sec = []
# 一、改名
rows = []
for lg, v in FD.items():
    for en, e in v.items(): rows.append((lg, en, e))
c5 = J('c43/fd_names_5.json'); five = {en for v in c5.values() for en in v}; g = collections.OrderedDict()
for lg, en, e in rows: g.setdefault(en, [e['canonical'], []])[1].append(lg)
sec += ['## 一、库里还写着英文名的，换成官方印的中文名（%d 家）' % len(g), '', '只换名字：比赛、编号、技术数据都不动，英文名留着当别名。11 月批过的 43 家就是这么换的。先单独装，跑一班。', '', '| 联赛 | 英文名 | 中文名 | 库里几场 | 官方在哪印过 |', '|---|---|---|---:|---|']
low = []
for en, (cn, lgs) in sorted(g.items()):
    if en in five: w = '库里已经有这个中文名的球队，两份并成一份'
    else:
        w, n = seen(Z[en])
        if n < 3: low.append('%s（%d 场）' % (cn, n))
    sec.append('| %s | %s | %s | %d | %s |' % ('、'.join(lgs), en, cn, A[by[en]] if en in by else 0, w))
sec += ['', '见证最少的：' + '、'.join(low) + '。别的都在三场以上。' if low else '', '']
# 二、建队
off = [x for x in DEC if x['provider_team_id'] in EV]; no = [x for x in DEC if x['provider_team_id'] not in EV]; P = collections.defaultdict(dict)
for lg, v in ADD.items():
    for q, e in v.items(): P[q][lg] = e
row = lambda q: by.get('apif:team:' + q)
def games(q): return sum(C[lg, row(q)] for lg in P[q]) if row(q) else 0
def where(q): return '、'.join('%s %d' % (lg, C[lg, row(q)]) for lg in sorted(P[q], key=lambda k: -C[k, row(q)]) if C[lg, row(q)]) if row(q) else '、'.join(P[q])
sec += ['## 二、新建正式球队，官方印过中文名（%d 支）' % len(off), '', '这些球队的比赛早就在库里，只是库里写的是接口编号，没有名字。竞彩一开卖它们，程序认不出，会另建一支没有历史的空队。名字照官方印的写：竞彩卖过的用竞彩的简称，没卖过的用 14 场开奖记录里的写法。', '', '| 编号 | 接口写的 | 正式名 | 在哪些赛事（几场） | 官方见证（几场） |', '|---:|---|---|---|---|']
one = []
for x in sorted(off, key=lambda x: -games(x['provider_team_id'])):
    q = x['provider_team_id']; w, n = seen(EV[q]); sec.append('| %s | %s | %s | %s | %s |' % (q, EV[q]['provider_name'], x['canonical'], where(q), w))
    if n < 2: one.append('%s（%s）' % (x['canonical'], EV[q]['provider_name']))
sec += ['', '**只有一场见证的 %d 支**，单独看一眼：' % len(one) + '、'.join(one) + '。', '']
sec += ['## 三、新建正式球队，官方没印过中文名（%d 支）' % len(no), '', '以前踢过这几个联赛，现在库里只有一个编号。不建，它们的比赛模型一场都不学。没有官方中文名的先写英文名，不自己起。', '', '| 编号 | 接口写的 | 写成 | 在哪些赛事（几场） |', '|---:|---|---|---|']
for x in sorted(no, key=lambda x: -games(x['provider_team_id'])):
    q = x['provider_team_id']; sec.append('| %s | %s | %s | %s |' % (q, next(iter(P[q].values()))['name'], x['canonical'], where(q)))
# 四、国家队
N = J('official/nations_official.json'); sec += ['', '## 四、成年国家队（%d 支）' % len(N), '', '写全名；竞彩印的短写法另外记着。', '', '| 编号 | 接口写的 | 正式名 | 竞彩的短写法 | 库里几场 | 官方见证（几场） |', '|---:|---|---|---|---:|---|']
one = []
for e in sorted(N, key=lambda e: -A[row(e['provider_team_id'])]):
    q = e['provider_team_id']; w, n = seen(EV[q]); sec.append('| %s | %s | %s | %s | %d | %s |' % (q, e['name'], e['canonical'], '、'.join(e.get('other_jc_names', [])) or '—', A[row(q)], w))
    if n < 2: one.append(e['canonical'])
sec += ['', '只有一场见证的：' + '、'.join(one) + '。', '']
# 五、并到已有的
def why(x):
    ev = x['evidence']; k = [e['kind'] for e in ev]; e = ev[0]
    if k[0] == 'owner_reviewed_fixture':
        n = len(e.get('witnesses', ())) or e.get('fixtures', 0); s = '和库里 %d 场对得上' % n
    elif k[0] == 'owner_reviewed_same_provider_id':
        b = [y['league'] for y in e.get('bound_elsewhere', ()) if y.get('league')]; s = '同一个编号，在「%s」已经是它' % '、'.join(dict.fromkeys(b[:2])) if b else '同一个编号'
    elif k[0] == 'same_fixtures_as_stored_matches': s = '%d 场和库里逐场一样' % e['fixtures_same']
    elif k[0] == 'archived_league_seasons': s = '联赛赛季对得上'
    elif k[0] == 'same_club_new_provider_id': s = '接口今年给它换的新编号（原来是 %s）：主场还在巴格达，踢完的 %d 场和公开赛程页逐场一样' % (e['other_provider_team_id'], len(ev[1]['fixtures']))
    else: s = k[0]
    more = {'clash_reviewed': '两场隔得近，查过公开记录，都是它', 'knockout_reviewed': '输了又出场，查过赛制，都是它', 'home_ground_and_seasons': '主场同一座，两家来源的赛季不重叠', 'same_match_in_both_sources': '同一场两家都存了，比分一样'}
    return s + ''.join('；' + more[z] for z in k[1:] if z in more)
made = {x['provider_team_id'] for x in DEC}; G = collections.OrderedDict(); n5 = 0; g5 = 0
for lg, v in ADD.items():
    for q, e in v.items():
        if q not in made: G.setdefault(lg, []).append((int(q), e)); n5 += 1
sec += ['## 五、同一支球队，在这个赛事里另外存了一份，并回去（%d 条）' % n5, '', '左边是接口编号，右边是库里已经有的正式球队。', '']
for lg, xs in G.items():
    sec += ['**%s**（%d）' % (lg, len(xs)), '', '| 编号 | 接口写的 | 并到 | 场 | 凭什么 |', '|---:|---|---|---:|---|']
    for q, e in sorted(xs, key=lambda y: y[0]):
        r = by.get('apif:team:%d' % q); k = C[lg, r] if r is not None else 0; k = k or e['evidence'][0].get('fixtures_checked', 0); g5 += k; sec.append('| %d | %s | %s | %s | %s |' % (q, e['name'], e['canonical'], k or '—', why(e)))
    sec.append('')
F5 = O(dr + '/official/fdorg_497.json')['欧冠']; sec += ['**football-data.org 的欧冠**（%d）：' % len(F5) + '、'.join('%s %s＝%s' % (q, e['name'], e['canonical']) for q, e in F5.items()) + '。', '']
sec += ['另有 %d 条批过的接口条目，正式名原来写的是英文，跟着第一类换成中文：' % len(CH) + '、'.join('%s %s＝%s' % (c['league'], c['old'], c['new']) for c in CH) + '。', '']
zero = [(lg, q, e['canonical']) for lg, v in ADD.items() for q, e in v.items() if q in made and not C[lg, by.get('apif:team:' + q)]]
sec += ['**先登记的 %d 条**：新建的球队里，这几支在下面的赛事还没有接口来的比赛（巴甲要等 2027 季开赛；欧冠的比赛现在用的是 football-data.org 那一份），编号先登记上：' % len(zero) + '、'.join('%s %s＝%s' % x for x in zero) + '。', '']
# 六、竞彩简称
S = J('jcalias/sporttery_add.json'); ns = sum(map(len, S.values())); sec += ['## 六、竞彩的简称（%d 条）' % ns, '', '竞彩印的简称和库里的正式名不一样，要登记；登记是按赛事分的，同一支队换个欧战也要登记。', '', '| 赛事 | 竞彩印的 | 正式名 | 官方赛果页几场 | 和库里同一场同比分 |', '|---|---|---|---:|---:|']
for lg, v in S.items():
    for s, e in v.items(): sec.append('| %s | %s | %s | %d | %s |' % (lg, s, e['canonical'], e['evidence'][0]['matches'], e['evidence'][0]['stored_same'] or ('公开赛程页' if len(e['evidence']) > 1 else 0)))
# 七、14 场
s10 = J('sfc10.json'); H = J('final/3_sfc_history.json')['names']; sec += ['', '## 七、14 场的队名', '', '现在卖的期次里，简称对不上的 %d 个：' % len(s10) + '；'.join('%s（%s）＝%s' % (x['label'], x['league'], x['canonical']) for x in s10) + '。', '', '2004 年起的开奖记录里，写法和正式名不一样的 %d 个（括号里是对得上几场）：' % len(H), '', '；'.join('%s＝%s（%d）' % (n, x['canonical'], x['matches']) for n, x in sorted(H.items(), key=lambda y: -y[1]['matches'])) + '。']
# 八、排除
X = J('c20/exclusions_new.json') + [J('c20/exclusion_toku_v2.json')] + J('c20/exclusions_names.json'); nx = len({i for x in X for i in x['match_ids']}); sec += ['', '## 八、接口把编号记错了的比赛，先挡住不让并（%d 条、%d 场）' % (len(X), nx), '', '| 赛事 | 编号 | 场 | 怎么回事 |', '|---|---:|---:|---|']
for x in X: sec.append('| %s | %s | %d | %s |' % (x['league'], x['team_id'], len(x['match_ids']), x['reason'].replace('|', '／')))
sec += ['', '## 九、名字一样、编号不同的（24 组），都不并', '', '接口给同一个名字发了两个以上的编号。查完：13 组是同一家换过编号，8 组是两家不同的队，3 组是编号记错。今天都不并：都是小球队，没有正式名字，不影响每天的预测。', ''] + open(dr + '/two24/two24.md', encoding='utf-8').read().rstrip('\n').split('\n')
LY = J('official/later_national_youth_women.json'); han = lambda s: any('\u3400' <= c <= '\u9fff' for c in s); have = {q for v in ADD.values() for q in v} | {e['provider_team_id'] for e in N}
api = O(repo + '/data/team_aliases/api_football.json'); have |= {q for v in api.values() for q, e in v.items() if isinstance(e, dict) and e.get('status') in ('approved', 'auto_verified')}
rest = [t for t in {t for (_, t) in C} if T[t].startswith('apif:team:') and T[t][10:] not in have]; eng = sorted(n for n in {t for t in T.values() if ':team:' not in t} if not han(n) and n not in REN)
AI = O(repo_after); refused = [r for r in AI['rows'] if r['section'] == 'rejected']; left = [r for r in AI['rows'] if r['section'] != 'rejected']; assert {r['section'] for r in left} <= {'cup_wait'}, 'unexpected section'; assert [(r['league'], r['name']) for r in refused] == [('国际友谊赛', '埃里温乌拉尔图')], refused
mids = AI['left_distinct_matches'] - 1; cl = [r for r in left if r['clash']]
sec += ['', '## 十、装完还剩什么（照实写）', '', '- 在内存库里照这份名单装过一遍（没动真库）：联赛里另外 %d 组（赛事 × 编号）程序自己就并了；杯赛、欧战、洲际赛里还有 %d 组、%d 场，等 T237-1 那个程序装上，一次认完；没有一组要人看（埃里温乌拉尔图和乌兹别克斯坦国家队踢过 1 场友谊赛，俱乐部不进国家队的比赛，那 1 场照规矩留着编号）。这 %d 组里，眼下有 %d 组两场隔不到 48 小时，都是 2027 年 1 月还没踢的比赛，赛会改期以后自然就好：%s。' % (AI['automatic_groups'], len(left), mids, len(left), len(cl), '、'.join('%s／%s' % (r['league'], r['name']) for r in cl)), '- 少年队、女足国家队 %d 支：官方印过名字，可是程序现在没有给它们建队的路，等另一件定了再办：' % len(LY) + '、'.join(x['canonical'] for x in LY) + '。', '- 库里 %d 家正式球队还是英文名：官方没印过中文名，不自己起：' % len(eng) + '、'.join(eng) + '。', '- 只有接口编号、没有正式名的还有 %d 支：竞彩这一年的赛果页、14 场 2004 年以来的开奖记录里，都没有它们的中文名；绝大多数是只在国内杯赛露过面的小球队。它们各自只有一份，不会算成两支。' % (len(rest) - len(LY))]
n1 = len(g); head = ['# 队名大单：一次请批的全部名单（草稿，第三版）', '', '数据提交 `c658f2f9046987afa2c62331ba1436976c3fd002`。每一条的详细证据在数据 PR 的对照表和证据文件里，这里一条一行。', '', '| 哪一类 | 多少 |', '|---|---:|', '| 一、英文名换成官方中文名 | %d 家 |' % n1, '| 二、新建正式球队（官方印过中文名） | %d 支 |' % len(off), '| 三、新建正式球队（没有官方中文名） | %d 支 |' % len(no), '| 四、成年国家队 | %d 支 |' % len(N), '| 五、同一支队存了两份，并回去 | %d 条 |' % n5, '| 六、竞彩的简称 | %d 条 |' % ns, '| 七、14 场的队名 | %d＋%d 个 |' % (len(s10), len(H)), '| 八、编号记错、先挡住 | %d 条 %d 场 |' % (len(X), nx), '| 九、都不并的 | 24 组 |', '']
t = '\n'.join(head + sec) + '\n'; open(outp, 'w', encoding='utf-8').write(t); print('字', len(t), '字节', len(t.encode())); print('\n'.join(head[6:]))
