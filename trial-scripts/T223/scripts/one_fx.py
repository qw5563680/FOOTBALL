# 一场比赛在入库审计里的全部事件回执（只读）。用法：one_fx.py <审计主文件> <分片目录> <场次编号> [端点]
import csv, glob, itertools, sys
csv.field_size_limit(10**9)
files = [sys.argv[1]] + sorted(glob.glob(sys.argv[2] + "/*.csv")); fid = sys.argv[3]; ep = sys.argv[4] if len(sys.argv) > 4 else "events"
for p in files:
    for row in csv.DictReader(open(p, encoding="utf-8", newline="")):
        if row["provider_fixture_id"] == fid and row["endpoint"] == ep:
            d = row["detail"]
            print(p[-10:], "|", row["record_key"][:34], "|", row["outcome"], "|", row["reason"][:14], "|", (d[:70] + "…" + d[-60:]) if len(d) > 140 else d, "|", row["captured_utc"], "|", row["raw_sha256"][:10], "|", row["raw_location"][-70:])
print("ok")
