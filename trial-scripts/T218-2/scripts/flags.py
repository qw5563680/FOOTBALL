# 赛季日期表：每项登记赛事最后一季到哪天、伤停标志逐季、开季时标志是不是全 False
# 用法：flags.py <main> <arc>
import json, sys, hashlib
from collections import Counter, defaultdict
main, arc = sys.argv[1:3]
sys.path.insert(0, main + "/src")
from zucai.stats_scope import crop_catalogue, CATALOGUE_PATH, LEGACY_INJURY_LEAGUES, TECHNICAL_LEAGUES, INJURY_INDEX_SEASONS
from zucai.league_registry import provider_entries
raw = open(arc + "/state/catalogue/43562856462-1/apif-raw.json", "rb").read()
reg = provider_entries("apif")
new = crop_catalogue(raw, reg)
old = json.load(open(CATALOGUE_PATH, encoding="utf-8"))
print("现在的登记", len(reg), "表里", len(old["leagues"]), "重做", len(new["leagues"]))
same = all(new["leagues"].get(k) == v and new["season_windows"].get(k) == old["season_windows"][k] for k, v in old["leagues"].items())
print("用 11-14 原件重做，和仓库那张表的 82 项一样", same, "source", new["source_sha256"] == old["source_sha256"])
names = {k: v["config"]["league"] for k, v in reg.items()}
print("\n每天采的赛事：最后一季、起止、伤停标志（往前 4 季）")
for k in sorted(reg, key=int):
    e = reg[k]
    if k not in old["leagues"] or not e["daily"]: continue
    w = old["season_windows"][k]; f = old["leagues"][k]; last = max(w, key=int)
    print(k, names[k], last, w[last], "伤停", {y: f[y]["injuries"] for y in sorted(f, key=int)[-4:]}, "老名单" if int(k) in LEGACY_INJURY_LEAGUES else "", "技术" if int(k) in TECHNICAL_LEAGUES else "")
print("\n开季晚于 2026-11-14 的季（目录那天还没开始）")
for k in sorted(old["season_windows"], key=int):
    for y, (a, b) in old["season_windows"][k].items():
        if a > "2026-11-14": print(k, names[k], y, a, b, old["leagues"][k][y])
print("\n全部 1251 项里，开季晚于 11-14 的季：标志")
c = Counter(); ex = []
for r in json.loads(raw)["response"]:
    for s in r["seasons"]:
        if s["start"] > "2026-11-14":
            fx = s["coverage"]["fixtures"]; t = (fx["events"], fx["lineups"], fx["statistics_fixtures"], fx["statistics_players"], s["coverage"]["injuries"]); c[t] += 1; ex.append((r["league"]["name"], s["year"], s["start"], t))
print(c); print(ex[:12])
print("\n刚开季不到 30 天的季（10-15 到 11-14 开始）：标志")
c = Counter()
for r in json.loads(raw)["response"]:
    for s in r["seasons"]:
        if "2026-10-15" <= s["start"] <= "2026-11-14":
            fx = s["coverage"]["fixtures"]; c[(fx["events"], fx["lineups"], fx["statistics_fixtures"], fx["statistics_players"], s["coverage"]["injuries"])] += 1
print(c)
print("\n登记赛事里 2025 给伤停、2026 标不给")
for k, f in old["leagues"].items():
    ys = sorted(f, key=int)
    if len(ys) > 1 and f[ys[-2]]["injuries"] and not f[ys[-1]]["injuries"]: print(k, names[k], ys[-2], ys[-1], old["season_windows"][k][ys[-1]])
