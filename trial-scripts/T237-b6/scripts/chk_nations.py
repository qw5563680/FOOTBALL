"""国家队批准草稿（nations_official.json）过程序自己的规矩：senior_approval_records 收不收、同一编号有没有在俱乐部／少年／女足赛事出现、名字和库里别的行撞不撞。只读，只在内存里补审批字段。
用法：PYTHONPATH=<仓库>/src python3 -B chk_nations.py <nations_official.json> <d2>"""
import collections, copy, json, sys
from zucai import nations
from zucai.national_team_scope import classified_senior_competitions, senior_competitions, jc_national_competitions
from zucai.sources.teams import normalize_team
new = json.load(open(sys.argv[1], encoding='utf-8')); d = sys.argv[2]; L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8'))
doc = copy.deepcopy(nations.senior_approval_document()); old = len(doc['senior_approvals'])
for e in new: doc['senior_approvals'].append(dict(e, status='approved', approved_by='qw5563680', approved_utc='2026-12-28T00:00:00Z', approval_pr='https://github.com/qw5563680/FOOTBALL/pull/567'))
nations.senior_approval_document = lambda: doc
ok, held = nations.senior_approval_records(); keys = {e['provider_team_id'] for e in new}
print('原有', old, '新加', len(new), '收', len(keys & set(ok)), '不收', {k: held[k] for k in keys if k in held}, '原有的里头不收', {k: v for k, v in held.items() if k not in keys})
print('训练用的成年赛事', sorted(senior_competitions().values()), '另外认得的成年赛事', sorted(set(classified_senior_competitions().values()) - set(senior_competitions().values())))
T = {t[0]: t for t in L(d + '/teams.jsonl')}; row = {}
for i, n, a in T.values():
    for x in [n, *(a if isinstance(a, list) else json.loads(a or '[]'))]:
        row.setdefault(x, set()).add(i)
senior = set(classified_senior_competitions().values()); codes = set(classified_senior_competitions()); con = collections.defaultdict(collections.Counter); allowed = jc_national_competitions() | senior; bad = collections.defaultdict(collections.Counter)
mine = {next(iter(row['apif:team:' + k])): k for k in keys if 'apif:team:' + k in row}; print('有临时行的', len(mine), '没有的', sorted(keys - set(mine.values())))
for m in L(d + '/matches.jsonl'):
    for t in (m[3], m[4]):
        if t in mine and m[2] not in allowed: bad[mine[t]][m[2]] += 1
        if t in mine and m[1] != 'apif': bad[mine[t]]['来源 ' + m[1]] += 1
for r in L(d + '/apif_fixture_index.jsonl'):
    for k in (str(r[8]), str(r[9])):
        if k in keys and int(r[5]) not in codes: con[k][r[4]] += 1
print('编号出现在别的赛事（索引）', {k: dict(v) for k, v in con.items()}); print('临时行出现在不许的赛事／来源', {k: dict(v) for k, v in bad.items()})
for e in new:
    c = e['canonical']; assert normalize_team(c) == c, c
    if c in row: print('库里已有同名行', e['provider_team_id'], c, [(i, T[i][1]) for i in row[c]])
