"""从回放产物的 predictions.jsonl（.zst 也行）里只取要用的几格，给 exam_ref.py 用。大考以前只许取 t148-v1。
用法：python slim.py <predictions.jsonl[.zst]> <输出.json> [模型名，默认 t148-v1]"""
import io, json, sys
src, out = sys.argv[1:3]; model = sys.argv[3] if len(sys.argv) > 3 else "t148-v1"
raw = open(src, "rb")
if src.endswith(".zst"):
    import zstandard
    raw = io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(raw))
rows = []
for line in io.TextIOWrapper(raw, encoding="utf-8"):
    r = json.loads(line); a = r["actual"]
    if model in r["predictions"]:
        rows.append({"id": r["match_id"], "k": r["kickoff_utc"], "c": r["cutoff_utc"], "lg": r["league"], "h": a["home_goals"], "a": a["away_goals"], model: {"had": r["predictions"][model]["probabilities"]["had"]}})
json.dump(rows, open(out, "w"), ensure_ascii=False); print(len(rows), "场")
