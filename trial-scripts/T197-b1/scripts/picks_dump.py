"""照补正一的规矩，把每个赛事取哪一季、挑不挑、怎么取的，一行一个写出来（按编号排）。用主干自己的 parse_apif_catalogue、load_registry、_skip。只读、断网。
用法 picks_dump.py <apif-raw.json> <apif-meta.json> <出文件>
每行：编号<TAB>取的年份（没有写 -）<TAB>不挑的原因（要问的写 ask）<TAB>怎么取的（flag＝标着当季且已开踢；multi＝几季标当季里已开踢的最新一季；prev＝当季没开踢取上一季；keep＝当季没开踢、前面没有季；none＝没有当季）"""
import json, sys
from datetime import date
from zucai.cloud_catalogue import parse_apif_catalogue
from zucai.cloud_season_pages_probe import _skip
from zucai.league_registry import load_registry
raw = open(sys.argv[1], "rb").read(); meta = json.load(open(sys.argv[2], encoding="utf-8"))
ref = date.fromisoformat(meta["fetched_at_utc"][:10])
leagues = parse_apif_catalogue(raw)["leagues"]; registered = load_registry()["providers"]["apif"]
rows = {str(r["league"]["id"]): r for r in json.loads(raw)["response"]}
EN = {"已登记": "registered", "World": "world", "没有当季": "no_current", "当季太老": "too_old"}
def ok(s):
    try: return date.fromisoformat(s["start"]) <= ref
    except (TypeError, ValueError): return False
def rule(r):
    fl = sorted({s["year"] for s in r["seasons"] if s.get("current") is True})
    if not fl: return None, "none"
    st = [y for y in fl if any(s["year"] == y and ok(s) for s in r["seasons"])]
    if st: return max(st), "flag" if len(fl) == 1 else "multi"
    prev = [s["year"] for s in r["seasons"] if s["year"] < min(fl)]
    return (max(prev), "prev") if prev else (min(fl), "keep")
lines = []
for lg in sorted(leagues, key=lambda g: int(g["id"])):
    y, how = rule(rows[lg["id"]]); skip = _skip(lg["id"], lg["country"], y, registered)
    lines.append(f'{lg["id"]}\t{y if y is not None else "-"}\t{EN[skip] if skip else "ask"}\t{how}')
open(sys.argv[3], "w", encoding="utf-8").write("\n".join(lines) + "\n")
print(len(lines), "行")
