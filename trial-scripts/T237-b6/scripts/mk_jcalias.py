"""竞彩简称和库里正式名对不上的（同一支队，换个赛事就认不得的也算）→ data/team_aliases/sporttery.json 的草稿条目。每条带官方赛果页上的场次；库里存着同一场的，写上那一场的编号。只读。
用法：PYTHONPATH=<仓库>/src python3 -B mk_jcalias.py <jcres.json> <d2> <data/team_aliases/sporttery.json> <数据提交号> <out.json> <nations_official.json>"""
import collections, datetime as dt, json, sys
from zucai.sources.teams import normalize_team
from zucai.sources.sporttery_aliases import approved_canonical, load_aliases
jp, d, sp, commit, out, natp = sys.argv[1:]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8'))
CLUB = {'索列夫': '索菲亚列夫斯基', '阿拉木图': '阿拉木图凯拉特', '红色小鬼': '林肯红色小鬼'}
U23 = {'越南23': '越南亚', '乌兹别23': '乌兹别亚', '韩国23': '韩国亚', '伊朗23': '伊朗亚', '沙特23': '沙特亚', '吉尔吉23': '吉尔吉亚', '中国23': '中国亚', '泰国23': '泰国亚', '卡塔尔23': '卡塔尔亚', '阿联酋23': '阿联酋亚', '日本23': '日本亚'}
WANT = [(lg, s, c, 'competition') for s, c in CLUB.items() for lg in ('欧冠', '欧罗巴', '欧协联')] + [('世预赛', '列支敦', '列支敦士登', 'national_team')] + [('亚洲杯23', s, c, 'competition') for s, c in U23.items()]
NAT = [e for e in J(natp) if e.get('other_jc_names')]   # 国家队的备用写法只管「国际赛」和项目自己的赛事名，竞彩的「世预赛」不在里面 → 这里补上
WANT += [('世预赛', s, e['canonical'], 'national_team') for e in NAT for s in e['other_jc_names']]
WANT += [(lg, s, c, 'competition') for s, c in (('阿尔巴尼', '阿尔巴尼亚'), ('列支敦', '列支敦士登')) for lg in ('国际赛', '欧预赛')]   # 这两支没有备用写法那条路；「阿尔巴尼」还有一行空球队，不登记会悄悄落到那一行上
import importlib.util, os
here = os.path.dirname(os.path.abspath(__file__)); spec = importlib.util.spec_from_file_location('sources', os.path.join(here, 'sources.py')); src = importlib.util.module_from_spec(spec); spec.loader.exec_module(src)
# 同一支队在库里还有临时行：接口编号（U23 那 11 支的 13 条在 45 条少年队草稿里；阿拉木图凯拉特在 #497 里）
TWIN = {'越南23': ['apif:team:10964'], '乌兹别23': ['apif:team:10963'], '韩国23': ['apif:team:10177'], '伊朗23': ['apif:team:10937'], '沙特23': ['apif:team:10955'], '吉尔吉23': ['apif:team:10941'], '中国23': ['apif:team:10932'], '泰国23': ['apif:team:10960'], '卡塔尔23': ['apif:team:10954'], '阿联酋23': ['apif:team:10184'], '日本23': ['apif:team:10176'], '阿拉木图': ['fdorg:team:10601', 'apif:team:664']}
PAGE = {'索列夫': src.source('2026–27_UEFA_Champions_League_qualifying', 'Levski Sofia 2–0 Kairat（1–0、1–0）、Levski Sofia 0–4 AEK Athens（0–0、0–4），和竞彩卖的 8 月 11 日 0:1、8 月 19 日 0:0、8 月 27 日 4:0 一样', [1521, 1918])}
TWIN.update({s: ['apif:team:' + e['provider_team_id']] for e in NAT for s in e['other_jc_names']}); COMING = {e['canonical'] for e in NAT}
T = {t[0]: t for t in L(d + '/teams.jsonl')}; R = {t[1]: t[0] for t in T.values()}; SC = {r[0]: '%s:%s' % (r[1], r[2]) for r in L(d + '/results.jsonl')}
G = collections.defaultdict(list)
for m in L(d + '/matches.jsonl'):
    if m[1] != 'jc' and m[0] in SC:
        G[m[3]].append((m, 'home')); G[m[4]].append((m, 'away'))
RES = collections.defaultdict(list)
for r in J(jp):
    for s in ('home', 'away'): RES[r[s + 'Team']].append((r, s))
cur = load_aliases(sp); new = collections.defaultdict(dict)
for lg, short, canon, scope in WANT:
    have = approved_canonical(cur, lg, short)
    if have: assert have == canon; print('已有', lg, short, have); continue
    assert normalize_team(canon) == canon and (canon in R or canon in COMING), canon
    ev = []; n = 0; bad = []
    for r, s in RES[short]:
        n += 1; day = dt.date.fromisoformat(r['matchDate']); hit = [m for q in [canon, *TWIN.get(short, [])] if q in R for m, t in G[R[q]] if t == s and abs((dt.date.fromisoformat(m[5][:10]) - day).days) <= 1]
        same = [m for m in hit if SC[m[0]] == r['sectionsNo999']]
        if hit and not same: bad.append((r['matchDate'], r['sectionsNo999'], [(m[0], SC[m[0]]) for m in hit]))
        ev.append(dict(official_match_id=str(r['matchId']), date=r['matchDate'], league=r['leagueNameAbbr'], home=r['homeTeam'], away=r['awayTeam'], full_name=r['all' + s.capitalize() + 'Team'], score=r['sectionsNo999'], stored_match_id=same[0][0] if same else None, side=s))
    new[lg][short] = dict(canonical=canon, status='proposed', scope=scope, evidence=[dict(kind='official_result_page', data_commit=commit, canonical_team_row_id=R.get(canon) or R[TWIN[short][0]], official_team_id=str(RES[short][0][0][RES[short][0][1] + 'TeamId']) if RES[short] else None, matches=n, stored_same=sum(e['stored_match_id'] is not None for e in ev), sample=ev[:6])] + ([dict(kind='public_page', **PAGE[short])] if short in PAGE else []))
    print(lg, short, '→', canon, '官方场数', n, dict(collections.Counter(r['leagueNameAbbr'] for r, _ in RES[short])), '库里同一场同比分', sum(e['stored_match_id'] is not None for e in ev), '对不上', bad)
open(out, 'w', encoding='utf-8').write(json.dumps(new, ensure_ascii=False, indent=2) + '\n')
both = json.loads(json.dumps(cur))
for lg, v in new.items():
    for s, e in v.items(): both.setdefault(lg, {})[s] = dict(e, status='approved')
for lg, s, c, _ in WANT: assert approved_canonical(both, lg, s) == c, (lg, s)
print('装上以后每一条都查得到', sum(map(len, new.values())))
