"""T241 写单用：补数三样——fdorg 那 9 行的名字；竞彩并队回执 decision_json 里被并掉的行号；jc_identity_merges 的两列。只读。
用法 extra.py <teams.jsonl> <audit 目录>"""
import csv, json, sys, os, collections
teams = {}
for l in open(sys.argv[1], encoding="utf-8"):
    if l.strip():
        r = json.loads(l); teams[r[0]] = r[1]
d = sys.argv[2]
rows = list(csv.DictReader(open(os.path.join(d, "fdorg_identity_merges.csv"), encoding="utf-8", newline="")))
alive = [r for r in rows if int(r["provisional_team_row_id"]) in teams]
print("fdorg：旧行号还在库的", len(alive), "行；现名＝fdorg:team:<表里的 team_id> 的", sum(1 for r in alive if teams[int(r["provisional_team_row_id"])] == "fdorg:team:" + r["team_id"]))
rows = list(csv.DictReader(open(os.path.join(d, "fd_identity_merges.csv"), encoding="utf-8", newline="")))
alive = [r for r in rows if int(r["provisional_team_row_id"]) in teams]
print("fd：旧行号还在库的", len(alive), "行；现名＝表里的 team_id（来源队名）的", sum(1 for r in alive if teams[int(r["provisional_team_row_id"])] == r["team_id"]), "；现名＝canonical 的", sum(1 for r in alive if teams[int(r["provisional_team_row_id"])] == r["canonical"]))
rows = list(csv.DictReader(open(os.path.join(d, "jc_canonical_identities.csv"), encoding="utf-8", newline="")))
acts = collections.Counter(); absorbed = []
for r in rows:
    dec = json.loads(r["decision_json"]); acts[dec.get("action")] += 1
    if dec.get("absorb_project_team_id"): absorbed.append(int(dec["absorb_project_team_id"]))
print("竞彩并队回执", len(rows), "行；action 分布", dict(acts), "；被并掉的行号", len(absorbed), "个，最大", max(absorbed) if absorbed else None, "；现在又在库里的", sum(1 for a in absorbed if a in teams))
rows = list(csv.DictReader(open(os.path.join(d, "jc_identity_merges.csv"), encoding="utf-8", newline="")))
for r in rows: print("jc_identity_merges：previous", r["previous_team_id"], "在库" if int(r["previous_team_id"]) in teams else "不在库", teams.get(int(r["previous_team_id"])), "| canonical", r["canonical_team_id"], teams.get(int(r["canonical_team_id"])), "| 记的名字", r["canonical"], r["reason"])
