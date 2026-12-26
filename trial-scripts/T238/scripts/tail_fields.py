"""存档清单里补采那条记录：打出和「要不要重写技术行包」有关的几个字段。只读。
用法 tail_fields.py <feed_manifest.json>"""
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
t = m["collection"]["stats_tail"]
print("字段数", len(t))
for k in ("requests", "downloaded_files", "reused_files", "context_updates", "inserted", "rejected_rows",
          "checkpoints_committed", "saved_requests", "saved_fixtures", "tail_stop", "status", "release_tag"):
    v = t.get(k, "<没有>")
    print(k, "=", (json.dumps(v, ensure_ascii=False)[:160]))
p = t.get("people", {})
print("people:", {k: p[k] for k in p if not isinstance(p[k], (dict, list))})
idn = t.get("identity", {})
print("identity:", {k: (idn[k] if not isinstance(idn[k], (dict, list)) else f"<{type(idn[k]).__name__} {len(idn[k])}>") for k in idn})
print("pregame_import:", json.dumps(t.get("pregame_import", "<没有>"), ensure_ascii=False)[:200])
print("fixture_batch:", json.dumps(t.get("fixture_batch", "<没有>"), ensure_ascii=False)[:200])
