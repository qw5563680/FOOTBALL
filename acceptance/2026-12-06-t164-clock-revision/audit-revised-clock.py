"""Count raw archived identities at selection cutoffs using the exact t148 helper."""
import json
import sqlite3
from collections import Counter
from pathlib import Path

import pandas as pd

from zucai.predict.goal_pricing.history import effective_technical_time

database = Path("/dev/shm/t164-input/restored/feeds.db")
db = sqlite3.connect(database.as_uri()+"?mode=ro&immutable=1", uri=True)
cuts = tuple(pd.Timestamp(value, tz="UTC") for value in ("2025-07-27 23:59:59","2026-01-01","2026-06-30 23:59:59"))
datasets = [
    ("team_stats", "match_stats", ""),
    ("events", "match_events", ""),
    ("player_stats", "match_lineups", " AND t.role='player_stats'"),
    ("historical_starters", "match_lineups", " AND t.role='start'"),
]
out = {}
for name, table, condition in datasets:
    match_sets = {cut: (set(), set()) for cut in cuts}
    counts = {cut: (Counter(), Counter()) for cut in cuts}
    first = None
    query = (
        f"SELECT t.match_id, m.kickoff_utc, t.captured_utc, t.available_utc, t.availability_basis"
        f" FROM {table} AS t JOIN matches AS m USING(match_id)"
        " WHERE t.eligible_90=1 AND t.extra_time_included=0"
    ) + condition
    for match, kickoff, captured, available, basis in db.execute(query):
        kickoff, captured = pd.Timestamp(kickoff), pd.Timestamp(captured)
        if name != "historical_starters" and captured <= kickoff:
            continue
        seen = effective_technical_time(kickoff, captured, available, basis)
        if seen is None:
            continue
        first = seen if first is None else min(seen, first)
        for cut in cuts:
            if kickoff < cut and seen < cut:
                match_sets[cut][0].add(match)
                counts[cut][0][basis] += 1
                if captured < cut:
                    match_sets[cut][1].add(match)
                    counts[cut][1][basis] += 1
    out[name] = {
        "earliest_effective_evidence_utc": first.isoformat() if first else None,
        "cutoffs": {
            cut.isoformat(): {
                "conservative_raw_games":len(match_sets[cut][0]),
                "old_real_clock_raw_games":len(match_sets[cut][1]),
                "conservative_rows_by_original_basis":counts[cut][0],
                "old_real_clock_rows_by_original_basis":counts[cut][1],
            } for cut in cuts
        },
    }
out["actual_pregame_start_rows"] = db.execute(
    "SELECT count(*) FROM match_lineups AS t JOIN matches AS m USING(match_id) "
    "WHERE t.role='start' AND t.captured_before_kickoff=1 AND t.captured_utc<m.kickoff_utc"
).fetchone()[0]
out["data_commit"] = "a5e8d8bdfb42581cba960bd9bf2fa9bf008533dd"
out["coverage_unit"] = "raw archived rows / match IDs before canonical result and model validation"
print(json.dumps(out, ensure_ascii=False, indent=2))
