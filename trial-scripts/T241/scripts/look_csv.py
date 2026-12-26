"""T241 写单用：看几张并队审计表的列和头一行，再查「记着的旧行号现在还在球队表里」的，名字对不对得上。只读。
用法 look_csv.py <teams.jsonl> <audit 目录>"""
import csv, json, sys, os, collections
teams = {}
for l in open(sys.argv[1], encoding="utf-8"):
    if l.strip():
        r = json.loads(l); teams[r[0]] = (r[1], r[2] if len(r) > 2 else [])
d = sys.argv[2]
for name in ("fd_identity_merges.csv", "apif_identity_merges.csv", "apif_scoped_identity_merges.csv", "fdorg_identity_merges.csv", "jc_canonical_identities.csv", "jc_identity_merges.csv", "apif_provider_only_identities.csv"):
    with open(os.path.join(d, name), encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f); rows = list(rd)
    print("==", name, len(rows), "行；列：", rd.fieldnames)
    print("   头一行：", {k: (v[:40] if isinstance(v, str) else v) for k, v in rows[0].items()})
    if "provisional_team_row_id" in rd.fieldnames:
        alive = [r for r in rows if r["provisional_team_row_id"].isdigit() and int(r["provisional_team_row_id"]) in teams]
        kinds = collections.Counter()
        ex = []
        for r in alive:
            cur = teams[int(r["provisional_team_row_id"])][0]
            cand = [r.get(k, "") for k in ("provisional_name", "source_name", "team_name", "name", "canonical", "canonical_name")]
            prov = "apif:team:" + r.get("team_id", "") if r.get("team_id") else None
            if cur in cand: kinds["现名和表里记的某个名字一样"] += 1
            elif prov and cur == prov: kinds["现名＝apif:team:<接口队号>"] += 1
            elif cur.startswith("apif:team:"): kinds["现名是别的占位名"] += 1; ex.append((r["provisional_team_row_id"], cur, cand, r.get("team_id")))
            else: kinds["现名是别的名字"] += 1; ex.append((r["provisional_team_row_id"], cur, cand, r.get("team_id")))
        print("   旧行号现在还在球队表的", len(alive), "行：", dict(kinds))
        for e in ex[:6]: print("      ", e)
