# 进度文件里某几场比赛四样各记成什么（只读）。用法：cur_fx.py <进度目录> <场次编号>...
import json, os, sys
cdir = sys.argv[1]; want = set(sys.argv[2:])
for name in sorted(os.listdir(cdir)):
    if not name.endswith(".json"): continue
    data = json.load(open(os.path.join(cdir, name), encoding="utf-8"))
    for k, e in (data.get("records") or data).items():
        p = k.split(":")
        if len(p) >= 6 and p[4] in want and isinstance(e, dict):
            print(p[4], p[3], p[5], "|", e.get("outcome"), "|", (e.get("reason") or "")[:40], "| 次数", e.get("attempts"), "| 答错", e.get("response_errors"), "| 挡行", e.get("rejected_rows"), "|", (e.get("last_attempt_utc") or "")[:16])
print("ok")
