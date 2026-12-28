"""每个赛事用哪个月的 1 号分季：每一季整个落在同一个「从那天起的一年」里，而且一年只有一季。坏掉的季（起止倒着）不算。
用法：python3 -I seasons_strict.py batch.json"""
import collections, datetime as D, json, sys
F = D.date.fromisoformat
def months(S):
    good = []
    for m in range(1, 13):
        cell = []
        for s in S:
            y = lambda t: t.year if t.month >= m else t.year - 1
            a, z = F(s["start"]), F(s["end"])
            if y(a) != y(z): break
            cell.append(y(a))
        else:
            if len(cell) == len(set(cell)): good.append(m)
    return good
T = collections.defaultdict(list)
for r in json.load(open(sys.argv[1], encoding="utf-8")):
    S = [s for s in r["seasons"] if s["start"] <= s["end"]]
    ok = months(S); pick = next((m for m in (1, 7, 8, 6, 9, 2, 3, 4, 5, 10, 11, 12) if m in ok), None)
    T[pick, r["kind"]].append((r["code"], r["country"], r["name"], ok))
for k in sorted(T, key=str): print(k, len(T[k]), T[k] if len(T[k]) < 9 else "")
