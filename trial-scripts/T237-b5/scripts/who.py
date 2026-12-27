"""几场比赛在库里记在谁名下：python3 -I who.py <d> <比赛编号>…"""
import json, sys
d = sys.argv[1]; T = {r[0]: r[1] for r in map(json.loads, open(d + '/teams.jsonl', encoding='utf-8'))}; S = {r[0]: r for r in map(json.loads, open(d + '/results.jsonl', encoding='utf-8'))}
want = set(sys.argv[2:])
for r in map(json.loads, open(d + '/matches.jsonl', encoding='utf-8')):
    if r[0] in want: s = S.get(r[0]); print(r[0], r[2], r[5][:16], r[3], T[r[3]], f"{s[1]}:{s[2]}" if s else '-', r[4], T[r[4]], r[7], r[10] or '')
