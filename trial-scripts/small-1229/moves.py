"""只读：两份数据提交之间，比赛表里开球变了的，和改期记录逐条对。用法：python3 -I moves.py <仓库> <早的提交> <晚的提交>"""
import json, subprocess, sys
repo, a, b = sys.argv[1:4]
def rows(c, p):
    o = subprocess.run(["git", "-C", repo, "cat-file", "blob", f"{c}:{p}"], capture_output=True)
    return [json.loads(l) for l in o.stdout.decode().splitlines() if l] if o.returncode == 0 else []
A = {r[0]: r for r in rows(a, "state/matches.jsonl")}; B = {r[0]: r for r in rows(b, "state/matches.jsonl")}
T = {r[0]: r[1] for r in rows(b, "state/teams.jsonl")}; M = rows(b, "state/match_kickoff_moves.jsonl")
ch = {k: (A[k][5], B[k][5]) for k in A if k in B and A[k][5] != B[k][5]}
gone = [k for k in A if k not in B]; new = [k for k in B if k not in A]
print("早", len(A), "晚", len(B), "新增", len(new), "少了", len(gone), "开球变了", len(ch), "改期记录", len(M), "applied", {str(r[10]): sum(1 for x in M if x[10] == r[10]) for r in M})
print("变了没记的", [(k, *v) for k, v in ch.items() if k not in {r[0] for r in M}][:20]); print("记了没变的", [r[0] for r in M if r[0] not in ch])
for r in M:
    m = B.get(r[0]); print(r[0], m[2], T.get(m[3]), "–", T.get(m[4]), r[2][5:16], "→", r[3][5:16], r[6], "applied", r[10], r[11], "清单跟着改", len(r[12]), len(r[13]))
