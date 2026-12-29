"""国家队赛事里，接口编号在别的赛事批过、在这个赛事还是临时身份的那些组：程序现在给什么原因（只读）。"""
import collections, json, sys
sys.path.insert(0, sys.argv[1] + "/dup")
from mini import build
from zucai.identity_inventory import inventory
repo, sha, out = sys.argv[2:5]
engine = build(repo, sha); raw = engine.raw_connection().driver_connection
inv = inventory(raw); clubs = inv.clubs
rows = []
for (league, pid), row in sorted(clubs.decisions.items()):
    loc = clubs.geography.by_league("apif", league)
    if loc is None or loc.kind != "national" and "national" not in str(row.get("target_category")): continue
    owners = clubs.owners.get(pid, {})
    kinds = sorted({clubs.categories[o][1]["category"] for o in clubs.aliases if pid in clubs.aliases[o] and o in clubs.categories})
    games = clubs.groups.get((league, pid), [])
    chk = clubs.check(pid, row["canonical_team_row_id"], games) if row.get("canonical_team_row_id") else {}
    rows.append(dict(league=league, pid=pid, section=row["section"], reason=row["reason"], canonical=row.get("canonical"), owners=len(owners), kinds=kinds,
        target=clubs.categories.get(league, (None, {}))[1].get("category") if league in clubs.categories else None, matches=len(games), clash=len(chk.get("clash") or []),
        first=min((g.kickoff for g in games), default=None), last=max((g.kickoff for g in games), default=None),
        active=pid in clubs.active, sources=[o for o in clubs.aliases if pid in clubs.aliases[o]]))
json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print("组", len(rows), "场", sum(r["matches"] for r in rows))
print(collections.Counter((r["section"], r["reason"]) for r in rows).most_common())
print(collections.Counter((r["league"], str(r["target"]), "|".join(r["kinds"])) for r in rows).most_common(40))
