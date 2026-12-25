"""主干程序自己的存档检查 check_injuries：赛季日期表不动／动一下，各跑一遍（只读、断网）。
参数：主干目录 库 伤停分片目录 赛事中文名 接口赛事编号 赛季 [把这一季的开始日改成哪天]"""
import io
import json
import sqlite3
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, sys.argv[1] + "/src")
import zstandard  # noqa: E402
from zucai import stats_scope  # noqa: E402
from zucai.stats_archive import check_injuries  # noqa: E402

league, code, season = sys.argv[4], sys.argv[5], sys.argv[6]
rows, cols = [], None
for path in sorted(Path(sys.argv[3]).glob("*.jsonl.zst")):
    with path.open("rb") as fh:
        for line in io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(fh), encoding="utf-8"):
            if '"match_injuries"' not in line or league not in line:
                continue
            doc = json.loads(line)
            row = dict(zip(doc["columns"], doc["row"], strict=True))
            if row["league"] == league and row["match_id"]:
                cols = doc["columns"]
                rows.append(row)
src = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro&immutable=1", uri=True)
kick = dict(src.execute("select match_id,kickoff_utc from matches where league=?", (league,)))
days = sorted({kick[r["match_id"]][:10] for r in rows if r["match_id"] in kick})
print(league, "挂上比赛的伤停行", len(rows), "，比赛", len({r["match_id"] for r in rows}),
      "场，开球从", days[0], "到", days[-1], "；按赛季", dict(Counter(r["provider_season"] for r in rows)))
indexed = {r[0] for r in src.execute("select provider_fixture_id from apif_fixture_index")}
print("其中有索引行的比赛", len({r["match_id"] for r in rows if str(r["provider_fixture_id"]) in indexed}), "场")
table = json.loads(stats_scope.CATALOGUE_PATH.read_bytes())
print("代码里那张表：", code, season, "的窗口", table["season_windows"][code][season])


def run(name):
    db = sqlite3.connect(":memory:")
    for t in ("teams", "matches", "apif_fixture_index", "match_injuries"):
        db.execute(src.execute("select sql from sqlite_master where type='table' and name=?", (t,)).fetchone()[0])
        if t != "match_injuries":
            data = src.execute(f"select * from {t}").fetchall()
            db.executemany(f"insert into {t} values ({','.join('?' * len(data[0]))})", data)
    db.executemany(
        f"insert into match_injuries ({','.join(cols)}) values ({','.join('?' * len(cols))})",
        [[r[c] if not isinstance(r[c], (dict, list)) else json.dumps(r[c], ensure_ascii=False) for c in cols] for r in rows],
    )
    try:
        check_injuries(db)
        print(name, "→ 过")
    except Exception as exc:  # noqa: BLE001
        print(name, "→", type(exc).__name__, str(exc)[:260])


run("表不动")
if len(sys.argv) > 7:
    table["season_windows"][code][season][0] = sys.argv[7]
    moved = Path(tempfile.mkdtemp()) / "season_coverage.json"
    moved.write_text(json.dumps(table), encoding="utf-8")
    stats_scope.CATALOGUE_PATH = moved
    print("改后的表：", code, season, "的窗口", table["season_windows"][code][season])
    run("这一季的开始日往后挪")
