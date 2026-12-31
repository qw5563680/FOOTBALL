"""在装好 T279 甲那一份程序、队名两份名单的仓库副本上，把 42 个国际赛事照「都批了」装一遍（只改副本，不碰仓库）：
类别改成批准；国家队的批准多写上它在新赛事里踢过的那几项；编号写错的 8 场挡住。用法：install42.py <仓库副本> <rows616.jsonl（探测那 107 页的摘要）>"""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
W, ROWS = Path(sys.argv[1]), Path(sys.argv[2])
read = lambda p: json.loads((W / p).read_text(encoding="utf-8"))
def write(p, value): (W / p).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
routes = read("data/league_map.json")["providers"]["apif"]
new = {k: v for k, v in routes.items() if v.get("history_only") and v["config"]["api_country"] == "World"}; assert len(new) == 42
nations_only = {k for k, v in new.items() if v.get("identity_national")}; assert len(nations_only) == 20
categories = read("data/identity_categories.json"); done = next(v for v in categories["competitions"].values() if v["status"] == "approved")
for code in new:
    row = categories["competitions"][code]; assert row["status"] in ("proposed", "approved")  # 队名第二份那一档把待批的类别全改成了批准
    row.update(status="approved", review_url=done["review_url"], owner_approval=done["owner_approval"])
write("data/identity_categories.json", categories)
played, names = defaultdict(set), {}
for line in ROWS.read_text(encoding="utf-8").splitlines():
    r = json.loads(line)
    if str(r[1]) in nations_only and r[4] >= 2023:
        for number, name in ((r[7], r[8]), (r[9], r[10])): played[str(number)].add(new[str(r[1])]["config"]["league"]); names[str(number)] = name
doc = read("data/api_football/nations_senior_approvals.json"); grown = Counter(); approved = set()
for entry in doc["senior_approvals"]:
    number = entry["provider_team_id"]; approved.add(number); more = played.get(number, set()) - set(entry["binding_scope"]["leagues"])
    if more: entry["binding_scope"]["leagues"] = sorted({*entry["binding_scope"]["leagues"], *more}); grown["批准名单里的国家队"] += 1; grown["　写上几项"] += len(more)
write("data/api_football/nations_senior_approvals.json", doc)
aliases = read("data/team_aliases/api_football.json")
for number, entry in aliases["欧国联"].items():
    approved.add(number); more = played.get(number, set()) - set(entry["binding_scope"]["leagues"])
    if more: entry["binding_scope"]["leagues"] += sorted(more); grown["欧洲那张表里的国家队"] += 1; grown["　写上几项"] += len(more); print("  欧洲：", entry["canonical"], sorted(more))
write("data/team_aliases/api_football.json", aliases)
left = {n: names[n] for n in played if n not in approved}
print(dict(grown), "；这 20 项里踢过的国家队", len(played), "支，有批准的", len(played) - len(left), "支，没有的", len(left), "支（用一个临时身份，跨赛事是同一支）")
bad = {("非洲冠军联赛", "104"): ["1239850", "1239851"], ("非洲冠军联赛", "18919"): ["1239842", "1239843"], ("非洲联合会杯", "5370"): ["1469815", "1469834"], ("非洲冠军联赛", "6424"): ["1619057", "1619083"]}
out = read("data/api_football/identity_exclusions.json"); shape = out["exclusions"][-1]
for (league, number), matches in bad.items(): out["exclusions"].append(dict(shape, league=league, team_id=number, match_ids=[f"apif:{m}" for m in matches], reason=f"接口编号 {number} 在{league}名下的这 {len(matches)} 场是另一支队"))
write("data/api_football/identity_exclusions.json", out); print("挡住", sum(map(len, bad.values())), "场")
