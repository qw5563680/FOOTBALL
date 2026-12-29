import json, sys, zlib
from pathlib import Path
from zucai.sources.apif_stats import parse_half_statistics, STAT_TYPES
FIX = Path("data/fixtures/t75"); keys = [k for k, _ in STAT_TYPES.values()]
for case in json.loads((FIX / "README.json").read_bytes())["cases"]:
    raw = (FIX / case / "half.json").read_bytes(); fx = json.loads((FIX / case / "fixture.json").read_bytes())
    try: rows = parse_half_statistics(raw, fixture=fx, captured_utc="2026-11-18T18:13:39.714784Z")
    except ValueError as e: print(case, "拒", e); continue
    v = {(r["side"], r["period_basis"], r["stat_key"]): r["value"] for r in rows}
    line = json.dumps([int(fx["fixture"]["id"]), "ok" if rows else "none", "2026-11-18T18:13:39Z", "a" * 64, "release:stats-raw-202612-10/stats-raw-52339873034-1-cp-003.zip#api-football/2026-12-29/stats-statistics_171339123456Z_0123456789abcdef0123456789abcdef.json", *[[v.get((s, h, k)) for k in keys] for s in ("home", "away") for h in ("1h", "2h")]], separators=(",", ":"))
    print(case, fx["league"]["name"], fx["league"]["season"], "原件", len(raw), "行", len(rows), "一行", len(line)); print(line[-330:])
