# 造一份「更新的目录」（不是真的，只为试程序）：在 11-14 原件上改几处
# 用法：mkdir_synth.py <11-14 的 apif-raw.json> <输出 json> [bad]
import json, sys
doc = json.loads(open(sys.argv[1], "rb").read())
rows = {r["league"]["id"]: r for r in doc["response"]}
def season(code, year): return next(s for s in rows[code]["seasons"] if s["year"] == year)
def add(code, year, start, end, like):
    base = json.loads(json.dumps(season(code, like))); base.update(year=year, start=start, end=end, current=False)
    cov = base["coverage"]
    for k in cov["fixtures"]: cov["fixtures"][k] = False
    for k in cov:
        if k != "fixtures": cov[k] = False
    rows[code]["seasons"].append(base)
if len(sys.argv) > 3 and sys.argv[3] == "older":
    # 更早的一份：欧冠只排到 02-10；德国杯、意大利杯名字照旧，结束日往后挪了
    season(2, 2026)["end"] = "2027-02-10"
    season(81, 2026)["end"] = "2027-05-22"
    season(137, 2026)["end"] = "2027-05-12"
    open(sys.argv[2], "w", encoding="utf-8").write(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    print("写好（更早的一份）", len(doc["response"]))
    sys.exit(0)
season(2, 2026)["end"] = "2027-02-24"          # 欧冠排出附加赛
season(3, 2026)["end"] = "2027-02-25"          # 欧罗巴
season(45, 2026)["end"] = "2027-02-13"         # 英足总杯
season(94, 2026)["coverage"]["injuries"] = True  # 葡超开始给伤停
add(104, 2027, "2027-03-29", "2027-11-07", 2026)  # 挪甲新一季
add(73, 2027, "2027-02-17", "2027-04-21", 2026)   # 巴西杯新一季
rows[81]["league"]["name"] = "DFB Pokal Neu"      # 德国杯改名
doc["response"] = [r for r in doc["response"] if r["league"]["id"] != 137]  # 意大利杯不见了
doc["results"] = len(doc["response"])
if len(sys.argv) > 3: season(39, 2026)["coverage"]["injuries"] = None  # 英超有一季的开关不是真假值
open(sys.argv[2], "w", encoding="utf-8").write(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
print("写好", len(doc["response"]))
