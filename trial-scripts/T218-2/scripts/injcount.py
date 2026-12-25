# 存着的伤停行，按赛事、赛季、场次数；再数「开球前就采到」的场次；看目录标志是不是说「不给」
# 用法：injcount.py <main> <shards 文件夹>
import json, sys, io, glob
from collections import Counter, defaultdict
main, folder = sys.argv[1:3]
sys.path.insert(0, main + "/src")
import zstandard
from zucai.stats_scope import unsupported_reason
from zucai.league_registry import provider_entries
names = {k: v["config"]["league"] for k, v in provider_entries("apif").items()}
codes = {v: k for k, v in names.items()}
rows = Counter(); fx = defaultdict(set); early = defaultdict(set); first = {}; last = {}; tables = Counter(); shown = False
bound = defaultdict(set)
for path in glob.glob(folder + "/*.zst"):
    data = zstandard.ZstdDecompressor().stream_reader(open(path, "rb"))
    for line in io.TextIOWrapper(data, encoding="utf-8"):
        if '"match_injuries"' not in line[:60]:
            tables["别的表"] += 1; continue
        d = json.loads(line); r = dict(zip(d["columns"], d["row"])); tables[d["table"]] += 1
        if not shown: print("列", d["columns"]); shown = True
        k = (codes.get(r["league"], "0"), r["provider_season"])
        rows[k] += 1; f = r["provider_fixture_id"]; fx[k].add(f)
        if r.get("match_id"): bound[k].add(f)
        if r["captured_utc"] < r["fixture_kickoff_utc"]: early[k].add(f)
        last[k] = max(last.get(k, ""), r["captured_utc"]); first[k] = min(first.get(k, "9"), r["captured_utc"])
print("行", tables)
print("赛事 赛季 行 场 挂上比赛的场 开球前采到的场 最早采到 最近采到 程序现在认不认")
for k in sorted(rows, key=lambda k: (int(k[0]), k[1])):
    print(k[0], names.get(k[0]), k[1], rows[k], len(fx[k]), len(bound[k]), len(early[k]), first[k][:10], last[k][:10], unsupported_reason(int(k[0]), k[1], "injuries") or "认")
