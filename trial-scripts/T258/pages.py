"""把存着的官方赛果页合成一张表（一场一行，按 matchId 不重）。只读，不联网。
用法：python3 -I pages.py <存着 state/catalogue/43539673769-1/jc 和 state/catalogue/supplement/jc 的目录…> -o <输出.json>（superseded 里的旧页不读）"""
import json, pathlib, sys
i = sys.argv.index("-o"); roots, out = sys.argv[1:i], sys.argv[i + 1]
rows, same = {}, 0
for path in sorted(p for root in roots for p in pathlib.Path(root).rglob("*-p*.json") if not p.name.endswith(".meta.json") and "superseded" not in p.parts):
    for r in json.loads(path.read_text(encoding="utf-8"))["value"]["matchResult"]:
        if r["matchId"] in rows:
            same += 1
            assert rows[r["matchId"]] == r, (r["matchId"], path)
        rows[r["matchId"]] = r
json.dump([rows[k] for k in sorted(rows)], open(out, "w"), ensure_ascii=False); print(len(rows), "场，重复的", same)
