"""装进内存库试并以后还落到「要人看」的两条：博塔弗戈（接口 120）在俱世界杯、国际足联洲际杯。只写草稿。
用法：python3 -I mk_extra2.py <d2> <drafts> <数据提交> <out>"""
import hashlib, json, sys
d, dr, c, outp = sys.argv[1:]; L = lambda n: (json.loads(x) for x in open(d + '/' + n, encoding='utf-8'))
T = {r[0]: r[1] for r in L('teams.jsonl')}; by = {n: i for i, n in T.items()}; res = {r[0]: r[1:3] for r in L('results.jsonl')} if __import__('os').path.exists(d + '/results.jsonl') else {}
src = json.load(open(dr + '/t256/entries_t256.json', encoding='utf-8'))['巴甲']['120']; row = by['apif:team:120']; own = by['博塔弗戈']; A = {}
for lg in ('俱世界杯', '国际足联洲际杯'):
    g = sorted((r for r in L('matches.jsonl') if r[2] == lg and row in (r[3], r[4])), key=lambda r: r[5]); assert g and all(r[1] == 'apif' for r in g)
    A[lg] = {'120': dict(binding_scope=dict(category='club/men/senior/first', leagues=[lg]), canonical='博塔弗戈', name='Botafogo', status='proposed', evidence=[dict(kind='owner_reviewed_same_provider_id', data_commit=c, archive_manifest_sha256=src['evidence'][0]['archive_manifest_sha256'], project_team_id=str(own), provisional_team_row_id=str(row), matches_in_league=len(g), first_kickoff=g[0][5][:10], last_kickoff=g[-1][5][:10], matches=[r[0] for r in g], bound_elsewhere=[dict(league='巴甲', name='Botafogo', status='proposed', matches=5, note='同一批一起批')], note='同一个接口队号 120 在巴甲已有五场和库里逐场一样（里约的博塔弗戈）。本赛事 %d 场都是这家：%s。程序自己不认的原因：需人工核，目标赛事未登记国家或足联。' % (len(g), '2024 年 12 月以解放者杯冠军出场' if lg != '俱世界杯' else '2025 年 6 月以 2024 年解放者杯冠军出场'))])}
json.dump(A, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); print(json.dumps(A, ensure_ascii=False)[:1500])
