"""几个编号的比赛逐场印出来（存档季页＋探路页，去重）。用法：python3 -I ids.py <venues.jsonl> <rows.jsonl> <编号,编号,…> [每个编号最多几行]"""
import json, sys
want = [int(x) for x in sys.argv[3].split(',')]; top = int(sys.argv[4]) if len(sys.argv) > 4 else 30; seen = {}; 
for l in open(sys.argv[1], encoding='utf-8'):
    r = json.loads(l)
    if r[5] in want or r[7] in want: seen[r[0]] = (r[4][:10], str(r[1]), r[2], r[3], r[5], r[6], r[12], r[13], r[7], r[8], r[9], r[10], r[11])
for l in open(sys.argv[2], encoding='utf-8'):
    r = json.loads(l)
    if (r[7] in want or r[9] in want) and r[0] not in seen: seen[r[0]] = (r[6][:10], '探' + str(r[1]) + r[3], r[4], r[5], r[7], r[8], r[14], r[15], r[9], r[10], r[11], r[12], r[13])
for w in want:
    L = sorted((v, k) for k, v in seen.items() if w in (v[4], v[8])); print('##', w, len(L))
    for v, k in (L if len(L) <= top else L[:top // 2] + L[-top // 2:]): print('  ', k, v[0], v[1], v[2], '|', v[3][:28], '|', v[4], v[5], v[6], ':', v[7], v[8], v[9], '|', v[10], '|', v[11], v[12])
