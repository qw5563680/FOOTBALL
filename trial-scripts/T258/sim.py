"""拿真出过的预测一班一班走一遍参考改法（只读、断网）。
用法：python sim.py <数据目录> <从哪天起> ；数据目录里有 fc/forecasts、data/jc_catalog_*.csv、data/results_jc.jsonl、data/matches_jc.jsonl、data/teams.jsonl"""
import collections, csv, glob, json, os, sys
from datetime import timedelta
from types import SimpleNamespace
from zucai import daily_picks as dp
from zucai.formal_model import formal_predictions, formal_row_context, frozen_formal_model
from zucai.scoreboard.score import instant
csv.field_size_limit(10**8)
root, start = sys.argv[1:3]
teams = {r[0]: r[1] for r in map(json.loads, open(root + '/data/teams.jsonl'))}
goals = {r[0]: r for r in map(json.loads, open(root + '/data/results_jc.jsonl'))}
results = {}
for m in map(json.loads, open(root + '/data/matches_jc.jsonl')):
    g = goals.get(m[0])
    results[m[0]] = dict(match_id=m[0], source=m[1], league=m[2], home=teams[m[3]], away=teams[m[4]], kickoff_utc=m[5], status=m[7],
        home_goals=g[1] if g else None, away_goals=g[2] if g else None, available_utc=g[5] if g else None, available_source=g[6] if g else None)
catalog = [r for p in sorted(glob.glob(root + '/data/jc_catalog_*.csv')) for r in csv.DictReader(open(p, encoding='utf-8'))]
runs = collections.defaultdict(list); when = {}; model = {}
for p in sorted(glob.glob(root + '/fc/forecasts/*/*/forecast.json')):
    b = json.load(open(p)); name = os.path.relpath(p, root + '/fc'); run = p.split('/')[-2]
    for r in formal_predictions(b):
        runs[run].append({**r, **formal_row_context(b), **{k: b[k] for k in ('batch_id', 'generated_utc', 'as_of_utc', 'mode')}, 'published_utc': b['generated_utc'], 'forecast_path': name, 'forecast_sha256': '0' * 64})
    g = instant(b['generated_utc'])
    if run not in when or g > when[run]: when[run] = g
    model[run] = frozen_formal_model(b)
ledger, seen, last = [], [], None
def show(at, state, mod):
    global last
    dp.read = lambda archive: (ledger, state)
    print('\n'.join(dp.section(None, at, mod)))
for run in sorted(runs, key=lambda r: when[r]):
    at = when[run] + timedelta(minutes=15); seen += runs[run]
    if at.astimezone(dp.BEIJING).date().isoformat() < start: continue
    recent = [r for r in seen if instant(r['generated_utc']) > at - timedelta(days=3)]
    rows = [r for r in catalog if r['captured_utc'] and instant(r['captured_utc']) <= at and instant(r['captured_utc']) > at - timedelta(days=9)]
    before = len(ledger)
    ledger, today = dp.advance(ledger, recent, rows, results, at)
    for r in ledger[before:]:
        print(at.astimezone(dp.BEIJING).strftime('%m-%d %H:%M'), run, r['kind'], ' ＋ '.join(f"{l['home']}-{l['away']} {l['selection']} {l['model_probability']:.3f}/{l['price_probability']:.3f} {l['sp']}" for l in r['legs']))
    if today: kept = today
    if any(x == at.astimezone(dp.BEIJING).strftime('%m-%d') for x in sys.argv[3:]): show(at, dict(today=kept, models=dp.summarize(ledger)), model[run])
    if '-v' in sys.argv: print(at.astimezone(dp.BEIJING).strftime('%m-%d %H:%M'), run, today)
at = at + timedelta(minutes=5)
state = dict(today=kept, models=dp.summarize(ledger))
print(json.dumps(state, ensure_ascii=False))
for r in ledger: print(r['sale_day'], r['kind'], (r['settlement'] or {}).get('status'), (r['settlement'] or {}).get('return_per_100'), (r['settlement'] or {}).get('settled_utc', '')[:16])
show(at, state, model[run])
json.dump(ledger, open(root + '/sim_ledger.json', 'w'), ensure_ascii=False)
