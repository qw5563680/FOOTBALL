"""看一支队在一个杯赛里的场次（并队以后的编号）。用法：one_team.py <仓库> <数据提交> <杯赛> <接口编号,…> <从> <到>"""
import json, re, subprocess, sys
repo, sha, cup, numbers, lo, hi = sys.argv[1:7]
def lines(n):
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/{n}.jsonl"], stdout=subprocess.PIPE, text=True, encoding="utf-8")
    for x in p.stdout: yield json.loads(x)
T = {r[0]: r[1] for r in lines("teams")}; ids = set()
for r in lines("teams"):
    al = json.loads(r[2] or "[]") if isinstance(r[2], str) else (r[2] or [])
    for n in numbers.split(","):
        if r[1] == f"apif:team:{n}" or any(re.fullmatch(rf"(?:t209:)?apif:[^:]+:team:{n}", a) for a in al): ids.add(r[0])
R = {}
for r in lines("match_rounds"):
    if r[1] == "apif": R[r[0]] = (r[3], r[8])
S = {r[0]: r[1:3] for r in lines("results")}
for r in sorted(lines("matches"), key=lambda r: r[5]):
    if r[2] == cup and lo <= r[5] <= hi and (r[3] in ids or r[4] in ids or numbers == "全"): print(r[5][:16], T[r[3]], T[r[4]], S.get(r[0]), R.get(r[0]), r[0], r[7])
