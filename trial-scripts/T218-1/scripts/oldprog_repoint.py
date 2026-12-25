"""主干程序自己的存档检查 check_injuries：接口 1570410 改指向以前、以后各跑一遍（只读、断网）。
参数：主干目录 改前的库 改指向以后的库 伤停分片目录。"""
import io
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1] + "/src")
import zstandard  # noqa: E402
from zucai.stats_archive import check_injuries  # noqa: E402

rows, cols = [], None
for path in sorted(Path(sys.argv[4]).glob("*.jsonl.zst")):
    with path.open("rb") as fh:
        for line in io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(fh), encoding="utf-8"):
            if '"1570410"' not in line:
                continue
            doc = json.loads(line)
            row = dict(zip(doc["columns"], doc["row"], strict=True))
            if doc["table"] == "match_injuries" and str(row["provider_fixture_id"]) == "1570410":
                cols = doc["columns"]
                rows.append(row)
print("1570410 的伤停行", len(rows), "挂在", sorted({r["match_id"] for r in rows}, key=str))


class Quiet:
    def __getattr__(self, name):
        return lambda *a, **k: None


for name, path in (("改指向以前", sys.argv[2]), ("改指向以后", sys.argv[3])):
    src = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
    db = sqlite3.connect(":memory:")
    for table in ("teams", "matches", "apif_fixture_index", "match_injuries"):
        db.execute(src.execute("select sql from sqlite_master where type='table' and name=?", (table,)).fetchone()[0])
        if table != "match_injuries":
            data = src.execute(f"select * from {table}").fetchall()
            db.executemany(f"insert into {table} values ({','.join('?' * len(data[0]))})", data)
    db.executemany(
        f"insert into match_injuries ({','.join(cols)}) values ({','.join('?' * len(cols))})",
        [[r[c] if not isinstance(r[c], (dict, list)) else json.dumps(r[c], ensure_ascii=False) for c in cols] for r in rows],
    )
    try:
        check_injuries(db)
        print(name, "→ 过")
    except Exception as exc:  # noqa: BLE001
        print(name, "→", type(exc).__name__, str(exc)[:300])
