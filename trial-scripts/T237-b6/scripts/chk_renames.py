"""英文正式名换中文名的草稿（football-data 对照表的条目）过程序自己的规矩：approved_fd_merges 收不收、同一家在它踢过的每个 football-data 联赛都有条目、中文名没人占、原名对得上唯一一行。只读，审批字段只在内存里补。
用法：PYTHONPATH=<仓库>/src python3 -B chk_renames.py <d2> <草稿条目…（别的队名草稿，看中文名撞不撞）> -- <fd_names json…>"""
import collections, copy, json, sys
from zucai import stats_identity as si
from zucai.sources.teams import normalize_team
a = sys.argv[1:]; k = a.index('--'); d, other, new = a[0], a[1:k], a[k + 1:]
J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8'))
doc = copy.deepcopy(si.read_json(si.ALIASES_PATH)); before = len(si.approved_fd_merges()); n = 0; mine = collections.defaultdict(set)
for p in new:
    for lg, v in J(p).items():
        for en, e in v.items():
            old = doc.get(lg, {}).get(en); assert old is None or old.get('status') == 'proposed' or old.get('canonical') == e['canonical'], (lg, en, old)
            doc.setdefault(lg, {})[en] = dict(e, status='approved', approved_by='qw5563680', approved_utc='2026-12-28T00:00:00Z', approval_pr='https://github.com/qw5563680/FOOTBALL/pull/567'); n += 1; mine[en, e['canonical']].add(lg)
si.read_json = lambda p: doc
ok = si.approved_fd_merges(); print('原来', before, '条，加', n, '条，收下', len(ok))
for f in [getattr(si, x) for x in dir(si) if 'alias' in x and callable(getattr(si, x)) and x.startswith('validate')]: print(f.__name__, f())
T = {t[0]: t for t in L(d + '/teams.jsonl')}; own = collections.defaultdict(set)
for i, nm, al in T.values():
    for x in [nm, *(al if isinstance(al, list) else json.loads(al or '[]'))]: own[normalize_team(x).casefold()].add(i)
served = collections.defaultdict(collections.Counter); src = collections.defaultdict(collections.Counter)
for m in L(d + '/matches.jsonl'):
    for t in (m[3], m[4]):
        src[t][m[1]] += 1
        if m[1] == 'fd': served[t][m[2]] += 1
D = collections.defaultdict(set)
for p in other:
    for lg, v in J(p).items():
        for q, e in v.items(): D[e['canonical']].add(q)
bad = 0; games = 0
for (en, cn), lgs in sorted(mine.items()):
    r = own.get(normalize_team(en).casefold(), set()); t = next(iter(r)) if len(r) == 1 else None; msg = []
    if len(r) != 1 or T[t][1] != normalize_team(en): msg.append('原名对不上唯一一行 %s' % [(i, T[i][1]) for i in r])
    if own.get(cn.casefold()): msg.append('中文名库里有人占 %s' % [(i, T[i][1]) for i in own[cn.casefold()]])
    if normalize_team(cn) != cn: msg.append('中文名没归一')
    if t is not None and set(served[t]) - lgs: msg.append('还在没列的联赛里有 fd 比赛 %s' % dict((x, served[t][x]) for x in set(served[t]) - lgs))
    if cn in D: msg.append('别的草稿也用这个名 %s' % D[cn])
    games += sum(src[t].values()) if t is not None else 0
    if msg: bad += 1; print(en, cn, sorted(lgs), msg)
print('查了', len(mine), '家，有事的', bad, '家；名下比赛', games, '场')
