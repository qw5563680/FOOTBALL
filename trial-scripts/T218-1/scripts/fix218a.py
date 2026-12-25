# T218-1 草稿改几处（每处必须正好出现一次）
import sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
def rep(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a[:60])
    s = s.replace(a, b)
rep("   - T215-1 改 `api_common.py`（`ApiGame` 加点球一格）、`api_football.py`、`apif_ingest.py`、`match_rounds.py`、`round_backfill.py`、`round_archive.py`、`models.py`；T210-3 改",
    "   - T215-1 改 `api_common.py`（`ApiGame` 加点球一格）、`api_football.py`、`apif_ingest.py`、`round_backfill.py`、`models.py`；T210-3 改")
rep("- 不改「现在是哪一季」那几处：`stats_schedule.py` 第 170、171、699 行，`stats_link.py` 第 190、267 行，`cloud_fixture_batch_probe.py`，`season_refresh.py`。",
    "- 不改「现在是哪一季」那三处：`stats_schedule.py` 第 170、171、699 行。`stats_link.py` 第 190、267 行也不改：那是七个大联赛的比赛清单，赛季本来就取自页上，再按固定规矩核一遍。")
rep("   - 加一条测试守住：扫 `src/zucai` 里所有 `technical_season(` 的调用，除了下面「不做」里列的几处，都要带上比赛。",
    "   - 加一条测试守住：扫 `src/zucai` 里所有 `technical_season(` 的调用，除了 `stats_schedule.py` 第 699 行（问的是现在是哪一季），都要带上比赛。")
rep("   - **存档第 2 版**：`round_archive.py` 的清单写 `version: 2`，列里多 `season`；第 1 版照旧能读，读进来赛季是空的。",
    "   - **存档第 2 版**：`round_archive.py` 的清单写 `version: 2`，列里多 `season`；第 1 版照旧能读，读进来赛季是空的（`identity_gate_evidence.py` 第 184 行读冻结证据也走这个函数）。")
rep("   - 剩下「赛季不在范围」60 场：亚洲杯 36（2027 赛季，元旦起进范围），欧国联 24（第 5 条）。",
    "   - 剩下「赛季不在范围」60 场：亚洲杯 36（2027 赛季；照代码读，2027 年元旦起自己进范围，没试过），欧国联 24（第 5 条）。")
rep("   - 赛前首发：合并后头一场原来猜不出赛季、已经批准采集的比赛，看它走得通。",
    "   - 赛前首发：合并后头一场竞彩在售、原来猜不出赛季的比赛，看它走得通。")
open(p, "w", encoding="utf-8").write(s); print(len(s), "字")
