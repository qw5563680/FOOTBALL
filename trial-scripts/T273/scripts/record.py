"""T273 写单时的数数脚本（只读、不联网）。用法：python3 -I record.py <放 scored.jsonl、markets.jsonl、daily_picks.jsonl、forecasts/ 的目录>
规则：只数竞彩场次（jc:）里正式发出去的预测；同一场留开球前最后一版；按开球时间的北京月份分。"""
import datetime as dt, json, sys
from collections import Counter, defaultdict
from pathlib import Path
D = Path(sys.argv[1]); BJ = dt.timezone(dt.timedelta(hours=8))
load = lambda n: [json.loads(l) for l in (D / n).read_text(encoding="utf-8").splitlines() if l.strip()]
inst = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
top = lambda p: max("hda", key=lambda k: p[k])
formal = [r for r in load("scored.jsonl") if r.get("validation_status") != "experimental_unadopted"]
jc = [r for r in formal if r["match_id"].startswith("jc:")]
last = {}
for r in sorted(jc, key=lambda r: inst(r["generated_utc"])):
    assert inst(r["generated_utc"]) < inst(r["kickoff_utc"])
    last[r["match_id"]] = r
other = {r["record_id"]: r for r in load("markets.jsonl")}
month = lambda r: inst(r["kickoff_utc"]).astimezone(BJ).strftime("%Y-%m")
print("正式", len(formal), "竞彩行", len(jc), "竞彩场", len(last), "不是竞彩的场", len({r["match_id"] for r in formal} - set(last)))
groups = defaultdict(list)
for r in last.values(): groups[month(r)].append(r)
for m in sorted(groups):
    rows = groups[m]; hit = lambda r: top(r["model_probabilities"]) == r["actual"]
    print("==", m, "场", len(rows), "猜中", sum(map(hit, rows)), "每场都报主胜", sum(r["actual"] == "h" for r in rows),
          "打平", sum(r["actual"] == "d" for r in rows), "首选报平", sum(top(r["model_probabilities"]) == "d" for r in rows))
    for name in sorted({r["model_name"] for r in rows}):
        x = [r for r in rows if r["model_name"] == name]; print("   模型", name, len(x), sum(map(hit, x)))
    p = [r for r in rows if (r.get("market") or {}).get("probabilities")]; o = lambda r: top(r["market"]["probabilities"])
    print("   有赔率", len(p), "我们", sum(map(hit, p)), "赔率", sum(o(r) == r["actual"] for r in p))
    d = [r for r in p if o(r) != top(r["model_probabilities"])]
    print("   看法不一样", len(d), "我们对", sum(map(hit, d)), "赔率对", sum(o(r) == r["actual"] for r in d))
    for lo, hi in ((.6, 2), (.5, .6), (0, .5)):
        x = [r for r in rows if lo <= max(r["model_probabilities"].values()) < hi]
        print("   把握", lo, "场", len(x), "该中 %.1f" % sum(max(r["model_probabilities"].values()) for r in x), "真中", sum(map(hit, x)))
    for f in ("score", "total_goals", "half_full_time"):
        x = [b for r in rows if (b := (other.get(r["record_id"]) or {}).get(f))]
        print("   ", f, len(x), "猜中", sum(b["model_hit"] for b in x), "闭眼", sum(b["baseline_hit"] for b in x), "前五", sum(b.get("top_five_hit", False) for b in x))
    by = defaultdict(list)
    for r in rows: by[r["league"]].append(r)
    print("   赛事", len(by), [(k, len(v), sum(map(hit, v))) for k, v in sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:8]])
print("缺 markets 行", sum(r["record_id"] not in other for r in last.values()))
print("挑的", Counter((r["sale_day"][:7], r["kind"], (r["settlement"] or {}).get("status")) for r in load("daily_picks.jsonl")))
names = {}
miss = 0
for r in last.values():
    f = D / r["forecast_path"]
    if not f.is_file(): miss += 1; continue
    if f not in names: names[f] = {x["match_id"]: x for x in json.loads(f.read_text(encoding="utf-8"))["predictions"]}
    if r["match_id"] not in names[f] or not names[f][r["match_id"]].get("home"): miss += 1
print("找不到队名的", miss)
