"""T221 试算：旧判法和新判法各出一遍「首发」那句。只读，不联网。
用法：t221_try.py <主干目录> <数据分支目录> <stats_coverage.json 或 -> <报告时刻 或 -> <北京日 或 ->"""
import json, sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

main, arc, state_file, at_text, day_text = sys.argv[1:6]
sys.path.insert(0, main + "/src")
from zucai import pregame_coverage as pc
from zucai.pregame_schedule import COVERAGE, _catalog, checked, sale_ids
from zucai.pregame_lineups import END_MINUTES, START_MINUTES, day_tag
from zucai.sources.apif_stats import instant
from zucai.sources.sporttery import BEIJING

arc = Path(arc)
feed = json.loads((arc / "feed_manifest.json").read_bytes())
at = instant(feed["created_utc"]) if at_text == "-" else instant(at_text)
raw = checked(arc, feed, COVERAGE).read_bytes() if state_file == "-" else Path(state_file).read_bytes()
state = json.loads(raw)["pregame_lineups"]
catalog = list(_catalog(arc, feed))
PENDING = "还不能判"


def new(rows):
    """按单子的先后重判：采到 → 没批准 → 还不能判 → 其余照旧。"""
    listed = instant(state.get("listed_utc") or state["observed_utc"])
    out = {}
    for key, row in rows.items():
        row = dict(row)
        kick = instant(row["kickoff_utc"])
        if row["category"] not in (pc.FULL, pc.UNAPPROVED):
            if at < kick:
                row.update(category=PENDING, reason="还没开球")
            elif row["route"] and listed < kick:
                row.update(category=PENDING, reason="开球以后还没再看过首发附件库")
        out[key] = row
    return out


def show(title, rows):
    c = Counter(r["category"] for r in rows.values())
    print(" ", title, len(rows), "场", dict(c))
    return c


days = [date.fromisoformat(day_text)] if day_text != "-" else [at.astimezone(BEIJING).date() - timedelta(days=1)]
print("报告时刻", at.isoformat(), "最近一次看附件库（老状态用 observed_utc）", state.get("listed_utc") or state["observed_utc"])
for day in days:
    keys = sale_ids(catalog, at, day=day)
    old = pc.classify_sales(arc, feed, catalog, state, at, keys)
    print(day)
    show("现在", old)
    fresh = new(old)
    show("改后", fresh)
    for key in sorted(old):
        a, b = old[key], fresh[key]
        if a["category"] != b["category"] or b["category"] != pc.FULL:
            print("   ", key, a["jc_num"], a["league"], a["kickoff_utc"][:16], a["category"], "→", b["category"], "（" + b["reason"] + "）")
