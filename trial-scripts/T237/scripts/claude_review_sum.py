"""数认队清单 apif_identity_review.csv：按节、按原因、按赛事（组数、场数）。只读。"""
import csv, sys, collections, pathlib
d = pathlib.Path(sys.argv[1])
rows = list(csv.DictReader((d / "apif_identity_review.csv").open(encoding="utf-8-sig", newline="")))
print("组数", len(rows), "场数合计", sum(int(r["count"] or 0) for r in rows), "接口队号去重", len({r["provider_team_id"] for r in rows}))
sec = collections.defaultdict(lambda: [0, 0, set()])
for r in rows:
    k = (r["section"], r["reason"])
    sec[k][0] += 1; sec[k][1] += int(r["count"] or 0); sec[k][2].add(r["provider_team_id"])
print("== 按节／原因：组数 场数 队号数")
for k, v in sorted(sec.items(), key=lambda kv: -kv[1][0]):
    print(f"  {k[0]:<14}{k[1]:<28} {v[0]:>4} {v[1]:>6} {len(v[2]):>4}")
by = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
for r in rows:
    c = by[r["section"]][r["league"]]; c[0] += 1; c[1] += int(r["count"] or 0)
for s, leagues in by.items():
    items = sorted(leagues.items(), key=lambda kv: -kv[1][0])
    print(f"== 节 {s}：{len(items)} 个赛事")
    print("  " + "；".join(f"{l} {v[0]}组{v[1]}场" for l, v in items[:45]) + (" …" if len(items) > 45 else ""))
