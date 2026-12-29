import subprocess, sys
from pathlib import Path
tree, runner = Path(sys.argv[1]), sys.argv[2]
P = tree/'src/zucai/daily_picks.py'; V = tree/'src/zucai/digest_views.py'
CASES = [
 (P, "every.get(day.isoformat()), {} if today else why)", "every.get(day.isoformat()), why)"),
 (P, "looked = why and not", "looked = not"),
 (P, 'entries += [(f"{EVERY}:{leg[\'match_id\']}", EVERY, [leg]) for leg in legs]', 'entries += [(f"{day}:{leg[\'match_id\']}", EVERY, [leg]) for leg in legs]'),
 (P, 'rows.sort(key=lambda row: (instant(row["legs"][0]["kickoff_utc"]), row["record_id"]))', 'rows.sort(key=lambda row: row["record_id"])'),
 (V, 'star = "★ " if row["match_id"] in marked else ""', 'star = "★ " if row["match_id"] not in marked else ""'),
 (V, "return [*lines, *_goal_table(rows, batch, frozen_rows, checked_at, marked)]", "return [*lines, *_goal_table(rows, batch, frozen_rows, checked_at)]"),
]
for i,(f,a,b) in enumerate(CASES,1):
    old = f.read_text(encoding='utf-8'); assert old.count(a)==1,(i,old.count(a))
    f.write_text(old.replace(a,b),encoding='utf-8')
    try:
        r = subprocess.run(['bash',runner,str(tree),'tests/test_t258_daily_picks.py'],capture_output=True,text=True,stdin=subprocess.DEVNULL,timeout=120)
        print(i, "拦住" if 'failed' in r.stdout else "漏了")
    finally: f.write_text(old,encoding='utf-8')
