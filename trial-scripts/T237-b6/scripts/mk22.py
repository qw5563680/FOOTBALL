"""T237-3（T256 用）：英冠、法乙、巴甲 2023 赛季起踢过、现在不在这三个联赛里的 22 支，本联赛的批准条目草稿。编号的证据照抄同一个编号在杯赛、下级联赛那几条草稿（主场＋赛季接得上），或者主干里别的赛事已批的那一条。
这三个联赛往年的赛程页还没存（T256 第二步才问），所以写明：第二步的页存下来以后，每个编号逐场和库里核一遍（开球、同一边、对手、比分），对不上就停。
用法：python3 -I mk22.py <数据文件夹 d2> <api_football.json> <drafts 文件夹> <venues.jsonl> <数据提交号> <out.json>"""
import collections, copy, glob, hashlib, json, sys
d, al, dr, vp, commit, outp = sys.argv[1:7]; L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8')); J = lambda p: json.load(open(p, encoding='utf-8')); sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
T = {r[0]: r[1] for r in L('teams.jsonl')}; by = {n: i for i, n in T.items()}; A = J(al); OK = ('approved', 'auto_verified')
free = {p for es in A.values() if isinstance(es, dict) for p, x in es.items() if isinstance(x, dict) and x.get('status') in OK and 'binding_scope' not in x}
src = {}; canon = {'Sheffield Weds': '谢周三'}
for tag, D in [('主干', A)] + [(f[len(dr) + 1:], J(f)) for f in ('%s/c43/entries_c43.json' % dr, '%s/c6/entries_c6.json' % dr, *sorted(glob.glob(dr + '/u7/entr*.json')))]:
    if not isinstance(D, dict): continue
    for lg, es in D.items():
        if isinstance(es, dict):
            for p, x in es.items():
                if isinstance(x, dict) and x.get('canonical') and p.isdigit() and (tag != '主干' or x.get('status') in OK): src.setdefault(x['canonical'], []).append((tag, lg, p, x))
EN = collections.defaultdict(collections.Counter)
for l in open(vp, encoding='utf-8'):
    v = json.loads(l); EN[str(v[5])][v[6]] += 1; EN[str(v[7])][v[8]] += 1
S = collections.defaultdict(list)
for r in L('matches.jsonl'):
    if r[2] in ('英冠', '法乙', '巴甲') and r[7] != 'cancelled':
        y, m = int(r[5][:4]), int(r[5][5:7]); s = y if r[2] == '巴甲' or m >= 7 else y - 1
        if s >= 2023:
            for t in (r[3], r[4]): S[r[2], t].append((s, r[5][:10]))
t256 = J(dr + '/t256/entries_t256.json'); out = {}
fdok = J('/home/user/FOOTBALL/data/team_aliases/football_data_co_uk.json'); names5 = J(dr + '/c43/fd_names_5.json')
for (lg, t), g in sorted(S.items()):
    n = T[t]; c = canon.get(n, n); got = src.get(c, []); ids = {p for _, _, p, _ in got}
    if ids & free or c in {x['canonical'] for x in t256.get(lg, {}).values()} or any(l == lg and tag == '主干' for tag, l, _, _ in got): continue
    ss = sorted({s for s, _ in g}); assert 2026 not in ss, (n, ss); assert len(ids) == 1, (n, ids); p = ids.pop()
    tag, l0, _, x0 = next((q for q in got if len(q[3]['evidence']) > 1 and q[3]['evidence'][-1]['kind'] == 'home_ground_and_seasons'), got[0])
    k = [q for _, q in g]
    ev = dict(kind='owner_reviewed_same_provider_id', data_commit=commit, archive_manifest_sha256=sha(d + '/feed_manifest.json'), project_team_id=str(by[c]), stored_matches_since_2023=len(g), seasons=ss, first_kickoff=min(k), last_kickoff=max(k),
              bound_elsewhere=[dict(basis='主干' if a == '主干' else '同一批草稿', league=l, name=x.get('name'), status=x.get('status')) for a, l, _, x in got],
              note=f'{c} 2023 赛季起踢过 {"、".join(map(str, ss))} 季的{lg}，现在不在；同一个编号 {p} 在「{"、".join(dict.fromkeys(l for _, l, _, _ in got))}」是这支队。{lg}往年的赛程页还没存，T256 第二步存下来以后，这个编号的每一场再和库里逐场核一遍，对不上就停。')
    e2 = [copy.deepcopy(e) for e in x0['evidence'] if e['kind'] == 'home_ground_and_seasons']
    out.setdefault(lg, {})[p] = dict(binding_scope={'category': 'club/men/senior/first', 'leagues': [lg]}, canonical=c, evidence=[ev, *e2], name=EN[p].most_common(1)[0][0] if EN[p] else x0.get('name'), status='proposed')
    print(lg, p, out[lg][p]['name'], '→', c, ss, len(g), [e['kind'] for e in out[lg][p]['evidence']])
b = json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + '\n'; open(outp, 'w', encoding='utf-8').write(b); print(sum(map(len, out.values())), '条', {k: len(v) for k, v in out.items()}, len(b.encode()), hashlib.sha256(b.encode()).hexdigest())
