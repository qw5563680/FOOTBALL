"""把几份排除条目草稿当作已批、接在主干排除清单后面，写到一个临时文件，用主干的 load_exclusions 装一遍；每一场都查得到、同组别的比赛不受影响。只读主干。
用法：PYTHONPATH=src python validate_excl20.py <主干 identity_exclusions.json> <认队清单 apif_identity_matches.csv> <临时文件> <草稿…>"""
import csv, json, sys
from pathlib import Path
from zucai.sources import apif_identity_guard as g
csv.field_size_limit(10 ** 8)
main = json.load(open(sys.argv[1], encoding='utf-8')); n0 = len(main['exclusions']); new = []
for p in sys.argv[4:]:
    d = json.load(open(p, encoding='utf-8')); new += d if isinstance(d, list) else [d]
for r in new:
    r = dict(r, status='approved', approved_by='qw5563680', approved_utc='2026-12-28T00:00:00Z', approval_pr='https://github.com/qw5563680/FOOTBALL/pull/1'); main['exclusions'].append(r)
tmp = Path(sys.argv[3]); tmp.write_text(json.dumps(main, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
g.EXCLUSIONS_PATH = tmp; ex = g.load_exclusions()
print('装得进去：主干', n0, '条，新', len(new), '条，一共', len(ex), '条')
rows = {}
for r in csv.DictReader(open(sys.argv[2], encoding='utf-8', newline='')):
    rows[r['league'], 'apif:' + r['provider_match_id'].replace('apif:', '')] = (r['home_provider_id'], r['away_provider_id'])
for x in new:
    lg, pid, ids = x['league'], x['team_id'], set(x['match_ids'])
    mine = {m: t for (l, m), t in rows.items() if l == lg and pid in t}
    hit = {m for m, t in mine.items() if any(e.team_id == pid for e in g.matching_exclusions(ex, lg, t, m))}
    print(' ', lg, pid, '登记', len(ids), '；这个编号在这项赛事的原件里一共', len(mine), '场；查得到排除的', len(hit), '；登记了却不在原件里的', sorted(ids - set(mine)), '；多挡的', sorted(hit - ids))
