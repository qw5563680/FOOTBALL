"""库里踢完的比赛，有几场能补出裁判名字：季页原件＋对照行里存着的那一段原件，两处合起来。
用法：python3 -I db2.py <pages.jsonl> <matches.jsonl> <apif_fixture_index.jsonl> <从哪天起>"""
import collections, json, sys
P = {str(r[0]): r[8] for r in (json.loads(l) for l in open(sys.argv[1], encoding='utf-8'))}
ix, name = {}, {}
for l in open(sys.argv[3], encoding='utf-8'):
    r = json.loads(l); n = str(r[0]); ix[r[3]] = n
    try: v = ((json.loads(r[18]).get('fixture') or {}).get('fixture') or {}).get('referee')
    except Exception: v = None
    if v and v.strip(): name[n] = v.strip()
for n, v in P.items():
    if v: name[n] = v
since = sys.argv[4]; seen = {}; none = collections.Counter()
for l in open(sys.argv[2], encoding='utf-8'):
    r = json.loads(l)
    if r[7] != 'finished' or r[5][:10] < since: continue
    n = r[0][5:] if r[0].startswith('apif:') else ix.get(r[0])
    if n is None: none[r[2]] += 1; continue
    seen.setdefault(n, r[2])                                              # 一个接口编号只数一场
tot, have = collections.Counter(seen.values()), collections.Counter(v for n, v in seen.items() if n in name)
A, B = sum(tot.values()), sum(have.values()); print('自', since, '接口有编号的', A, '有裁判名字', B, '%.1f%%' % (100 * B / A), '赛事', len(tot), '；没有接口编号的行', sum(none.values()), none.most_common(6))
rows = sorted(((tot[k] - have[k], tot[k], have[k], k) for k in tot), reverse=True)
print('缺得最多：', '；'.join('%s 缺 %d/%d' % (k, m, a) for m, a, b, k in rows[:16]))
big = ('英超', '西甲', '意甲', '德甲', '法甲', '荷甲', '葡超', '欧冠', '欧国联', '欧罗巴', '欧协联', '日职', '韩职', '瑞超', '挪超', '芬超', '美职', '沙职', '澳超', '德乙', '英甲', '荷乙')
print('在卖的联赛：', '；'.join('%s %d/%d' % (k, have[k], tot[k]) for k in big if tot[k]))
E = {'国际友谊赛', '英足总杯', '葡萄牙杯', '挪威杯', '法国杯', '韩国杯', '西国王杯', '日天皇杯', '荷兰杯', '瑞典杯'}
a = sum(v for k, v in tot.items() if k not in E); b = sum(v for k, v in have.items() if k not in E); print('去掉这十项（友谊赛和国内杯赛）', a, b, '%.1f%%' % (100 * b / a))
