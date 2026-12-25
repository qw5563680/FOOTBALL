"""用法：python3 -I zero.py <仓库目录> <数据分支提交>：竞彩比赛开球前，两队各有几场历史（每天看最后一班）"""
import collections, json, subprocess, sys
R, C = sys.argv[1:3]
git = lambda *a: subprocess.run(["git", "-C", R, *a], capture_output=True, text=True, check=True).stdout
days = collections.defaultdict(list)
for f in git("ls-tree", "-r", "--name-only", C, "--", "forecasts").split("\n"):
    if f.endswith("/goal_pricing.json"):
        days[f.split("/")[1]].append(f)
out = {}
for d in sorted(days):
    f = max(days[d], key=lambda x: int(x.split("/")[2].split("-")[0]))
    for p in json.loads(git("show", f"{C}:{f}")).get("predictions") or []:
        if p["match_id"].startswith("jc:"):
            t = p["training_matches"]
            out[p["match_id"]] = (d, p["league"], p["home"], p["away"], t["home"], t["away"])
few = {m: v for m, v in out.items() if min(v[4:]) < 10}
print("天", min(days), max(days), "竞彩", len(out), "有一队不到 10 场历史", len(few))
print(collections.Counter(v[1] for v in few.values()))
for m, v in sorted(few.items(), key=lambda x: x[1]): print(m, *v)
