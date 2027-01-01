"""比两份 people.py 的结果：今天认得的行，后来还认不认得、归的是不是同一支。用法：pcmp.py <前.json> <后.json> <后的库> [合并对照：前的库]"""
import collections, json, sqlite3, sys
a, b = (json.load(open(p, encoding="utf-8"))["detail"] for p in sys.argv[1:3])
db = sqlite3.connect(f"file:{sys.argv[3]}?mode=ro&immutable=1", uri=True)
name = lambda t: (db.execute("select name from teams where id=?", (t,)).fetchone() or ["（没有这一行）"])[0]
trans, lost, moved = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
for key, outs in a.items():
    table, prefix, pid, old = key.split("|")
    after = b.get(key, {})
    for o, n in outs.items():
        cur, code = o.split("|")
        if code != "认得": continue
        same = after.get(o, 0)
        trans["还认得、同一支"] += min(n, same)
        if same < n:
            rest = {k: v for k, v in after.items() if k != o}
            for k, v in rest.items():
                c2, code2 = k.split("|")
                if code2 == "认得": trans["还认得、换了一支"] += v; moved[pid, cur, c2][table] += v
                else: trans["不认得了：" + code2] += v; lost[pid, cur, code2][table] += v
print(dict(trans))
print("不认得了的编号", len({k[0] for k in lost}), "个；换了一支的编号", len({k[0] for k in moved}), "个")
for (pid, cur, code), c in sorted(lost.items(), key=lambda x: -sum(x[1].values()))[:int(sys.argv[4]) if len(sys.argv) > 4 else 12]:
    print("   丢", pid, cur, name(int(cur)), code, dict(c))
for (pid, cur, c2), c in sorted(moved.items(), key=lambda x: -sum(x[1].values()))[:12]:
    print("   换", pid, cur, "→", c2, name(int(c2)), dict(c))
new = collections.Counter()
for key, outs in b.items():
    for o, n in outs.items():
        if o.endswith("|认得") and not any(k.endswith("|认得") for k in a.get(key, {})): new[key.split("|")[0]] += n
print("原来不认得、现在认得的行", dict(new))
amb = collections.Counter()
for key, outs in b.items():
    for o, n in outs.items():
        if o.endswith("ambiguous_team_owner"): amb[key.split("|")[2]] += n
print("说不清归谁的编号", len(amb), "个：", amb.most_common(12))
