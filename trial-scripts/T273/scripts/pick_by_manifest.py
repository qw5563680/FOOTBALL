"""只读每版的 manifest.json，照 generated_utc 挑停售前最后一版，和 sfc_month.py 挑的比。只读。"""
import json, re, subprocess, sys
from collections import defaultdict
from datetime import datetime
R, D, OUT = sys.argv[1:4]; at = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
names = subprocess.run(["git", "-C", R, "ls-tree", "-r", "-l", D, "sfc/"], check=True, capture_output=True).stdout.decode().splitlines()
by = defaultdict(list); size = 0
p = subprocess.Popen(["git", "-C", R, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
for l in names:
    meta, n = l.split("\t"); m = re.fullmatch(r"sfc/(\d{5})/history/([^/]+)/manifest\.json", n)
    if not m: continue
    p.stdin.write(f"{D}:{n}\n".encode()); p.stdin.flush(); k = int(p.stdout.readline().split()[2]); r = json.loads(p.stdout.read(k + 1)); size += k
    if r.get("sale_state") == "published_before_deadline" and r.get("publication_evidence") and at(r["published_utc"]) < at(r["sale_end_utc"]): by[m[1]].append((at(r["generated_utc"]), n.replace("manifest.json", "sfc.json")))
mine = {x["issue"]: x["path"] for x in json.load(open(OUT))}
got = {i: max(v)[1] for i, v in by.items()}
print(f"清单共 {size/1e6:.2f} MB；合条件的期 {len(got)}；和我挑的不一样的：", {i: (got.get(i), mine.get(i)) for i in set(got) | set(mine) if got.get(i) != mine.get(i)})
for g, n in sorted(by["26165"]): print(g.isoformat(), n)
