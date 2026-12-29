"""把队名草稿照「先改名、再建队、再按批过的条目并」在内存库里装一遍，看程序对剩下的每一组怎么判。只读草稿和存档，断网。
用法：PYTHONPATH=<仓库>/src python -B after_install.py <drafts> <d2> <仓库> <out.json>"""
import collections, copy, json, sqlite3, sys
dr, d, repo, outp = sys.argv[1:5]
O = lambda p: json.load(open(p, encoding='utf-8')); J = lambda p: O(dr + '/' + p); L = lambda n: (json.loads(x) for x in open(d + '/' + n, encoding='utf-8'))
from zucai import identity_clubs as ic
from zucai.sources.apif_identity_guard import excluded_matches, load_exclusions, EXCLUSIONS_PATH
from zucai.sources.fd_ingest import normalize_team, _canonical
from zucai.sources import apif_identity_guard as guard
import pathlib, tempfile
# 排除单＝主干 4 条＋要装的 19 条
base = O(repo + '/data/api_football/identity_exclusions.json'); X = []; sample = base['exclusions'][0]
sample = base['exclusions'][0]
for x in X:
    y = dict(x); y.update(status='approved', approved_by='qw5563680', approved_utc=sample['approved_utc'], approval_pr=sample['approval_pr']); base['exclusions'].append({k: y[k] for k in ('league', 'team_id', 'reason', 'evidence', 'status', 'approved_by', 'approved_utc', 'approval_pr', 'match_ids') if k in y})
tmp = pathlib.Path(tempfile.mkdtemp()) / 'x.json'; tmp.write_text(json.dumps(base, ensure_ascii=False), encoding='utf-8'); guard.EXCLUSIONS_PATH = tmp; excl = guard.load_exclusions()
# T256 第三步要一起批的：三个赛事的类别、女王巡游的例外（证据先用占位文件）
import hashlib, shutil
from zucai import identity_categories as cats
CP = None
if '--无类别' not in sys.argv:
    cj = O(repo + '/data/identity_categories.json')
    for code, lg in (('40', '英冠'), ('62', '法乙'), ('71', '巴甲')): cj['competitions'][code] = dict(cj['competitions']['39'], league=lg)
    CP = tmp.parent / 'categories.json'; CP.write_text(json.dumps(cj, ensure_ascii=False), encoding='utf-8')
    rv = tmp.parent / 'identity_reviews'; shutil.copytree(repo + '/data/identity_reviews/evidence', rv / 'evidence'); ev = rv / 'evidence' / 'qpr.json'; ev.write_text('{}')
    ex0 = O(repo + '/data/identity_reviews/t68-team-categories.json'); old = ex0['exceptions'][0]
    ex0['exceptions'].append(dict(old, competition_id='40', official_team_id='55', provider_team_id='72', allowed_labels=['女王巡游'], evidence=[dict(path='evidence/qpr.json', sha256=hashlib.sha256(b'{}').hexdigest(), observed_utc=old['evidence'][0]['observed_utc'])]))
    (rv / 't68-team-categories.json').write_text(json.dumps(ex0, ensure_ascii=False), encoding='utf-8'); cats.EXCEPTIONS = rv / 't68-team-categories.json'
teams = {r[0]: [r[1], json.loads(r[2]) if isinstance(r[2], str) else (r[2] or [])] for r in L('teams.jsonl')}
M = [list(r) for r in L('matches.jsonl')]
names = {}
def index():
    names.clear()
    for i, (n, a) in teams.items():
        if ':team:' in n: continue
        for s in (n, *a):
            if ':' not in s: names.setdefault(normalize_team(s).casefold(), set()).add(i)
index(); find = lambda s: names.get(normalize_team(s).casefold(), set())
# 一、改名
FD = J('final/1_football_data_co_uk_add.json'); seen = {}; moved = 0
for lg, v in FD.items():
    for en, e in v.items():
        if en in seen: continue
        seen[en] = 1; old = find(en); assert len(old) == 1, (en, old); old = next(iter(old)); new = find(e['canonical']) - {old}
        if not new: teams[old][1].append(teams[old][0]); teams[old][0] = e['canonical']
        else:
            new = next(iter(new)); teams[new][1] += [teams[old][0], *teams[old][1]]
            for r in M:
                for k in (3, 4):
                    if r[k] == old: r[k] = new; moved += 1
            del teams[old]
        index()
print('改名', len(seen), '其中并进已有的球队，挪了', moved, '队场')
# 二、对照表
A = O(repo + '/data/team_aliases/api_football.json')
for c in J('final/2_api_football_change.json'):
    q = c.get('team_id') or c.get('provider_team_id') or c.get('id'); assert A[c['league']][str(q)]['canonical'] == c['old'], c; A[c['league']][str(q)]['canonical'] = c['new']
for lg, v in J('final/2_api_football_add.json').items():
    for q, e in v.items():
        e = copy.deepcopy(e); e['status'] = 'approved'; A.setdefault(lg, {})[q] = e
# 三、建队、国家队
new = 10001
for x in J('final/2_first_teams.json')['decisions']:
    assert not find(x['canonical']), x; teams[new] = [x['canonical'], []]; new += 1
index(); prov = {n[10:]: i for i, (n, a) in teams.items() if n.startswith('apif:team:')}
for e in J('official/nations_official.json'): teams[prov.pop(e['provider_team_id'])][0] = e['canonical']
index()
# 四、按批过的条目并；排除单先挡
def exclude(): return excluded_matches({i: (n, a) for i, (n, a) in teams.items()}, [(r[0], r[2], r[3], r[4]) for r in M if r[1] == 'apif'], excl)
ex = exclude(); n = 0; by = collections.defaultdict(list)
for r in M: by[r[2]].append(r)
miss = []
for lg, v in A.items():
    for q in v:
        c = _canonical(A, lg, q)
        if not c: continue
        own = find(c)
        if len(own) != 1: miss.append((lg, q, c, sorted(own))); continue
        own = next(iter(own)); mark = 'apif:%s:team:%s' % (lg, q)
        if mark not in teams[own][1]: teams[own][1].append(mark)
        p = prov.get(q)
        if p:
            for r in by[lg]:
                if r[1] == 'apif' and r[0] not in ex:
                    for k in (3, 4):
                        if r[k] == p: r[k] = own; n += 1
print('按条目并了', n, '队场；找不到唯一球队的条目', len(miss), miss[:8]); print('排除的比赛', len(ex))
# 五、让程序判：联赛里的自动并，直到不变
round_ = 0; total = collections.Counter(); groups = 0
while True:
    db = sqlite3.connect(':memory:'); db.execute('CREATE TABLE matches(match_id,source,league,home_team_id,away_team_id,kickoff_utc,status,counterpart_id)'); db.execute('CREATE TABLE teams(id,name,aliases)')
    db.executemany('INSERT INTO matches VALUES(?,?,?,?,?,?,?,?)', [(r[0], r[1], r[2], r[3], r[4], r[5], r[7], r[10]) for r in M]); db.executemany('INSERT INTO teams VALUES(?,?,?)', [(i, n, json.dumps(a, ensure_ascii=False)) for i, (n, a) in teams.items()])
    idx = ic.ClubIndex(db, 'apif', A, excluded=set(ex), categories_path=CP); auto = [(k, r) for k, r in idx.decisions.items() if r['section'] == 'automatic']; round_ += 1
    print('第', round_, '遍', dict(collections.Counter(r['section'] for r in idx.decisions.values())))
    if not auto: break
    groups += len(auto)
    for (lg, q), r in auto:
        p, own = prov[q], r['canonical_team_row_id']; teams[own][1] += ['apif:%s:team:%s' % (lg, q), 't209:apif:%s:team:%s' % (lg, q)]
        for g in by[lg]:
            if g[1] == 'apif' and g[0] not in ex:
                for k in (3, 4):
                    if g[k] == p: g[k] = own; total[lg] += 1
print('联赛里程序自己并的（队场）', dict(total))
S = collections.defaultdict(lambda: [0, set()]); rows = []
for (lg, q), r in idx.decisions.items():
    mid = {m['match_id'] for m in r['matches']}; key = (r['section'], r['reason']); S[key][0] += 1; S[key][1] |= mid
    rows.append(dict(section=r['section'], reason=r['reason'], league=lg, id=q, name=r.get('canonical'), matches=len(mid), clash=r.get('clash'), hours=r.get('closest_hours'), close=r.get('closest_matches')))
for k, (a, b) in sorted(S.items(), key=lambda x: -x[1][0]): print(k, a, '组', len(b), '场')
json.dump(dict(automatic_groups=groups, automatic_team_matches=sum(total.values()), left_distinct_matches=len(set().union(*(b for _, b in S.values()))) if S else 0, rows=rows), open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)

# 杯赛等批的那一批也照「同一个编号认作同一支」并上（第二份名单），再把整张表存下来
more = 0
for (lg, q), r in idx.decisions.items():
    if r['section'] != 'cup_wait' or q not in prov: continue
    p, own = prov[q], r['canonical_team_row_id']
    for g in by[lg]:
        if g[1] == 'apif' and g[0] not in ex:
            for k in (3, 4):
                if g[k] == p: g[k] = own; more += 1
print('杯赛那一批再并', more, '队场')
json.dump(dict(teams={i: n for i, (n, a) in teams.items()}, matches=M, excluded=sorted(ex)), open(outp + '.state.json', 'w', encoding='utf-8'), ensure_ascii=False)
