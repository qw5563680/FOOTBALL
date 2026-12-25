"""模型读伤停时，一场比赛算哪个赛季：哪些赛事走固定规矩、哪些看日期表；窗口挪了以后，俄超已存伤停的比赛还认不认得。
断网、只读。用法：model_scope.py <程序根> <还原的库 feeds.db> <伤停分片目录>"""
import io
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import zstandard

sys.path.insert(0, sys.argv[1] + "/src")
from zucai import stats_scope as S  # noqa: E402
from zucai.features import injuries as F  # noqa: E402

pages = F.InjuryPages([], [])
routes = F._catalogue_injury_routes()
names = ["丹超", "俄超", "德甲", "意甲", "挪超", "欧冠", "欧罗巴", "法甲", "澳超", "瑞超", "美职", "英超", "荷甲", "西甲"]
print("每天问伤停的 14 项里，模型认赛季走固定规矩的：", [n for n in names if n in pages.injury_leagues],
      "；看日期表的：", [n for n in names if n not in pages.injury_leagues and n in routes])
print("看日期表的赛事一共", len([n for n in routes if n not in pages.injury_leagues]), "项")

# 俄超已存伤停的比赛（真数据）
matches = set()
for path in sorted(Path(sys.argv[3]).glob("*.jsonl.zst")):
    with zstandard.open(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            item = json.loads(line)
            if item["table"] != "match_injuries":
                continue
            row = dict(zip(item["columns"], item["row"]))
            if row["league"] == "俄超" and row["match_id"]:
                matches.add(row["match_id"])
db = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro&immutable=1", uri=True)
games = [dict(match_id=m, league=l, kickoff_utc=k) for m, l, k in db.execute(
    "select match_id, league, kickoff_utc from matches where match_id in (%s)" % ",".join("?" * len(matches)), sorted(matches))]
print("俄超已存伤停的比赛", len(games), "场，开球", min(g["kickoff_utc"] for g in games)[:10], "到", max(g["kickoff_utc"] for g in games)[:10])


def count(label, table):
    reader = F.InjuryPages([], [], table) if "table" in F.InjuryPages.__init__.__code__.co_varnames else F.InjuryPages([], [])
    got = Counter(reader._strict_scope(g, catalogue_scope=True) for g in games)
    print(label, "→ 认得赛季的", sum(v for k, v in got.items() if k), "场，认不得的", got.get(None, 0), "场")


base = S._catalogue(S.CATALOGUE_PATH)
count("日期表不变", None)
moved = json.loads(json.dumps(base))
moved["season_windows"]["235"]["2026"] = ["2026-09-01", moved["season_windows"]["235"]["2026"][1]]
if hasattr(S, "season_table"):
    count("俄超 2026 的窗口头一天挪到 2026-09-01（试改版，把表传进去）", moved)
else:
    real = S._catalogue
    S._catalogue = lambda path: moved
    count("俄超 2026 的窗口头一天挪到 2026-09-01（主干，换掉它读的表）", None)
    S._catalogue = real
