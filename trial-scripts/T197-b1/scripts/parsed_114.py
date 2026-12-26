"""用主干自己的 parse_apif_catalogue 规整目录原件，看指定赛事各季的起止。用法 parsed_114.py <apif-raw.json> <编号> [编号…]"""
import sys
from zucai.cloud_catalogue import parse_apif_catalogue
out = parse_apif_catalogue(open(sys.argv[1], "rb").read())
rows = out["leagues"] if isinstance(out, dict) and "leagues" in out else out
print(type(out).__name__, list(out)[:6] if isinstance(out, dict) else len(out))
for r in rows:
    if str(r.get("league_id", r.get("id"))) in sys.argv[2:]:
        print(r.get("league_id", r.get("id")), r.get("name"), [(s["year"], s.get("start_date"), s.get("end_date")) for s in r["seasons"] if s["year"] >= 2025])
