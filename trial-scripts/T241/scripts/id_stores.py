"""T241 写单用：数据分支上各处记着的球队行号，最大多少、有几个已经不在球队表里。只读。
用法 id_stores.py <teams.jsonl> <stats_rows_manifest.json> <数据目录（audit/、alias_candidates/）>"""
import csv, json, sys, os, re
teams = {}
for l in open(sys.argv[1], encoding="utf-8"):
    if l.strip():
        r = json.loads(l); teams[r[0]] = r[1]
mx = max(teams); print("球队", len(teams), "支，最大编号", mx)
def report(tag, ids):
    ids = [int(i) for i in ids if str(i).strip().lstrip("-").isdigit()]
    if not ids: print("  ", tag, "没有数"); return
    s = set(ids); gone = sorted(i for i in s if i not in teams)
    print("  ", tag, "：", len(ids), "个值，", len(s), "个不同编号，最大", max(s), "；已不在球队表的", len(gone), "个", ("，其中最大 %d" % gone[-1]) if gone else "", "；大过球队表最大号的", sum(1 for i in s if i > mx), "个")
man = json.load(open(sys.argv[2], encoding="utf-8"))
print("stats_rows_manifest.json")
for key in ("identity_redirects", "scoped_identity_redirects"):
    rows = man.get(key, [])
    for col in sorted({k for r in rows for k in r if "team_id" in k or "row_id" in k}):
        report(key + "." + col, [r.get(col) for r in rows if r.get(col) is not None])
d = sys.argv[3]
for sub in ("audit", "alias_candidates"):
    for name in sorted(os.listdir(os.path.join(d, sub))):
        p = os.path.join(d, sub, name)
        if name.endswith(".csv"):
            with open(p, encoding="utf-8", newline="") as f:
                rd = csv.DictReader(f); rows = list(rd); cols = rd.fieldnames or []
            print(sub + "/" + name, len(rows), "行；列", len(cols), "个")
            for col in cols:
                if re.search(r"team.*id|row_id|project_team", col) and not re.search(r"provider|apif_team|source_team|fd_team|official", col):
                    report(col, [r[col] for r in rows if r.get(col)])
            others = [c for c in cols if re.search(r"id", c) and not re.search(r"team.*id|row_id|project_team", c)]
            print("   别的带 id 的列（没数）：", others[:12])
        else:
            doc = json.load(open(p, encoding="utf-8"))
            found = []
            def walk(o, path=""):
                if isinstance(o, dict):
                    for k, v in o.items():
                        if k in ("team_id", "team_ids", "project_team_id", "team_row_id"):
                            found.extend(v if isinstance(v, list) else [v])
                        walk(v, path + "/" + k)
                elif isinstance(o, list):
                    for v in o: walk(v, path)
            walk(doc)
            print(sub + "/" + name, "顶层", type(doc).__name__, (sorted(doc.keys())[:8] if isinstance(doc, dict) else len(doc)))
            report("team_id 一类的键", [x for x in found if x is not None])
