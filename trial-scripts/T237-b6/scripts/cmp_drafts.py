"""试装文件和我手上的草稿逐条比。用法：python3 -I cmp_drafts.py <装好的仓库副本> <主干仓库> <drafts>"""
import json, sys
x, repo, dr = sys.argv[1:4]
J = lambda p: json.load(open(p, encoding='utf-8'))
def flat(d): return {(l, k): (e.get('canonical'), e.get('name')) for l, v in d.items() if isinstance(v, dict) for k, e in v.items() if isinstance(e, dict)}
def show(tag, a, b):
    print(tag, len(a), len(b), '一样' if a == b else '不一样', '只在试装', sorted(a.items() - b.items() if isinstance(a, dict) else a - b)[:12], '只在草稿', sorted(b.items() - a.items() if isinstance(b, dict) else b - a)[:12])
A = lambda r, n: flat(J(r + '/data/team_aliases/' + n))
def new(n): a, b = A(x, n), A(repo, n); return {k: v for k, v in a.items() if b.get(k) != v}
want = flat(J(dr + '/final/2_api_football_add.json'))
for c in J(dr + '/final/2_api_football_change.json'): want[c['league'], str(c['provider_team_id'])] = (c['new'], c['name'])
show('接口', new('api_football.json'), want)
fd = flat(J(dr + '/final/1_football_data_co_uk_add.json')); show('football-data', {k: v[0] for k, v in new('football_data_co_uk.json').items()}, {k: v[0] for k, v in fd.items()})
show('football-data.org', new('football_data_org.json'), flat(J(dr + '/official/fdorg_497.json')))
show('竞彩简称', {k: v[0] for k, v in new('sporttery.json').items()}, {k: v[0] for k, v in flat(J(dr + '/jcalias/sporttery_add.json')).items()})
f = lambda p: {(r['provider_team_id'], r['canonical'], r['category']) for r in J(p)['decisions']}
show('建队', f(x + '/data/identity_reviews/t237-first-team-approvals.json'), f(dr + '/final/2_first_teams.json'))
g = lambda rows: {(r['provider_team_id'], r['name'], r['canonical'], tuple(sorted(r['binding_scope']['leagues'])), tuple(sorted(r.get('other_jc_names', [])))) for r in rows}
old = g(J(repo + '/data/api_football/nations_senior_approvals.json')['senior_approvals'])
show('国家队', g(J(x + '/data/api_football/nations_senior_approvals.json')['senior_approvals']) - old, g(J(dr + '/official/nations_official.json')))
h = lambda rows: {(r['league'], r['team_id'], tuple(sorted(r.get('match_ids') or []))) for r in rows}
show('排除', h(J(x + '/data/api_football/identity_exclusions.json')['exclusions']) - h(J(repo + '/data/api_football/identity_exclusions.json')['exclusions']), h(J(dr + '/c20/exclusions_new.json') + [J(dr + '/c20/exclusion_toku_v2.json')] + J(dr + '/c20/exclusions_names.json')))
