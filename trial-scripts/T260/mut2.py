import pathlib, subprocess, sys
x, run = pathlib.Path(sys.argv[1]), sys.argv[2]; H = x / 'src/zucai/predict/goal_pricing/history.py'
M = [('没弄坏', "THREE_HOURS", "THREE_HOURS"), ('可用时间串了口径', "                three_hours=known[1],", "                three_hours=known[0],"), ('不一样的也换成赛程表的', "                if fixture.get(field) == row[field]:\n                    row[field] = fixture[field]", "                if field in fixture:\n                    row[field] = fixture[field]")]
for name, a, b in M:
    old = H.read_text(encoding='utf-8'); s = old.replace(a, b); H.write_text(s, encoding='utf-8')
    try: r = subprocess.run([run, str(x), '-n', '3', 'tests/test_t142_history.py', 'tests/test_t148_absence_history.py', 'tests/test_t184_full_history.py', 'tests/test_t226_awarded_results.py', 'tests/test_t182_full_features.py', 'tests/test_t203_kickoff.py'], capture_output=True, text=True)
    finally: H.write_text(old, encoding='utf-8')
    print(name, r.stdout.strip().splitlines()[-1][:200], [l.split('::')[-1][:90] for l in r.stdout.splitlines() if l.startswith('FAILED')][:4], flush=True)
