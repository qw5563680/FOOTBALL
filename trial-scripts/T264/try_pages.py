"""把自动认附加赛的规矩，拿 241 个国内赛事的本季真赛季页试一遍：会不会把正赛认成附加赛。只读，断网。
用法：try_pages.py <a.zip> <batch.json>"""
import collections, json, sys, zipfile
import pandas as pd
from zucai.predict.goal_pricing import promotion_playoffs as pp
from zucai.predict.goal_pricing.league_standings import league_round
z = zipfile.ZipFile(sys.argv[1]); batch = {r["code"]: r for r in json.load(open(sys.argv[2], encoding="utf-8"))}
pp.competition_kind = lambda league: league.split("|")[0]
rows, late, labels, pages = [], [], collections.defaultdict(collections.Counter), 0
for name in z.namelist():
    if not name.endswith(".json") or name.endswith(".meta.json"): continue
    d = json.loads(z.read(name)); code = int(d["parameters"]["league"])
    if code not in batch: continue
    pages += 1; b = batch[code]; kind = "league" if b["kind"] == "联赛" else "cup"
    for f in d["response"]:
        if f["fixture"]["status"]["short"] not in ("FT", "AET", "PEN"): continue
        key = f"apif:{f['fixture']['id']}"; lab = f["league"]["round"]
        if league_round(lab) is False: late.append(key)
        labels[code][(lab or "", league_round(lab))] += 1
        rows.append(dict(match_id=key, member_ids=(key,), league=f"{kind}|{code}|{b['country']}|{b['name']}", home_id=f["teams"]["home"]["id"], away_id=f["teams"]["away"]["id"],
            home=f["teams"]["home"]["name"], away=f["teams"]["away"]["name"], label=lab, kickoff_utc=pd.Timestamp(f["fixture"]["date"])))
pp.PromotionPlayoffs(late).mark(rows)
hit = [r for r in rows if r.get("promotion_playoff")]
print("页", pages, "踢完", len(rows), "带附加赛样子标签", len(late), "认出", len(hit))
by = collections.defaultdict(list)
for r in hit: by[r["league"]].append(r)
for lg, v in sorted(by.items(), key=lambda x: -len(x[1])):
    total = sum(r["league"] == lg for r in rows)
    print(f"{lg}：{len(v)}/{total} 标签 {dict(collections.Counter(r['label'] for r in v).most_common(5))}")
    for r in v[:3]: print("     ", str(r["kickoff_utc"])[:10], r["home"], "–", r["away"], r["label"])
print("没标签的场", sum(not r["label"] for r in rows), "认不出是正赛还是附加赛的标签", sum(c for lab in labels.values() for (l, k), c in lab.items() if l and k is None))
unk = collections.Counter(); 
for code, lab in labels.items():
    for (l, k), c in lab.items():
        if l and k is None and batch[code]["kind"] == "联赛": unk[batch[code]["country"], batch[code]["name"], l.rsplit(" - ", 1)[0]] += c
for k, c in unk.most_common(25): print("   ?", k, c)
