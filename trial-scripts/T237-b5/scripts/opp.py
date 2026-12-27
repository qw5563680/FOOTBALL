"""错号的比赛登记排除以后，对手那边是不是正式球队（整场冻住，对手也跟着留在临时身份名下）。只读。
用法：python3 -I opp.py <数据文件夹> <api_football.json> <草稿文件夹> <赛事/编号=场次逗号隔开 …>"""
import json, os, sys
d, al, dr = sys.argv[1:4]
A = json.load(open(al, encoding='utf-8')); formal = {}
def add(D):
    for lg, ent in D.items():
        if isinstance(ent, dict):
            for k, e in ent.items():
                if isinstance(e, dict) and e.get('canonical') and e.get('status') in ('approved', 'auto_verified', 'proposed'): formal.setdefault(k, set()).add(e['canonical'])
add(A)
for r, _, fs in os.walk(dr):
    for f in fs:
        if f.startswith('entr') and f.endswith('.json'):
            x = json.load(open(os.path.join(r, f), encoding='utf-8'))
            if isinstance(x, dict): add(x)
T = {r[0]: r[1] for r in map(json.loads, open(d + '/teams.jsonl', encoding='utf-8'))}
M = {r[0]: r for r in map(json.loads, open(d + '/matches.jsonl', encoding='utf-8'))}
for a in sys.argv[4:]:
    g, ms = a.split('='); lg, pid = g.split('/')
    f, n, miss = [], 0, []
    for m in ms.split(','):
        r = M.get('apif:' + m)
        if r is None: miss.append(m); continue
        n += 1; names = [T[r[3]], T[r[4]]]
        o = [x for x in names if x != 'apif:team:' + pid]
        for x in o:
            k = x.replace('apif:team:', '')
            if not x.startswith('apif:team:'): f.append((m, r[5][:10], x + '（已经是正式队）'))
            elif k in formal: f.append((m, r[5][:10], '%s %s（正式名，这一场还在临时身份）' % (k, '/'.join(sorted(formal[k])))))
    print(g, '库里', n, '场；没进库', miss, '；这个编号的正式名', sorted(formal.get(pid, ())), '；对手有正式名的', len(f))
    for x in f: print('    ', *x)
