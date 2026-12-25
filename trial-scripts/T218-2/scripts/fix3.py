# 第三批改正（每处必须正好出现一次）。用法：fix3.py <单子>
import sys
from pathlib import Path

p = Path(sys.argv[1])
t = p.read_text(encoding="utf-8")
pairs = [
    ("  - 登记的 82 项赛事里，57 项在表上的最新一季已经踢完。新一季接口那边有了，表上没有，整季的比分和赛程就一直不去读——表上没有的赛季，程序永远排不到。",
     "  - 登记的 82 项赛事里，57 项在表上的最新一季已经踢完。接口那边哪天有了新一季，表上也不会有，整季的比分和赛程就一直不去读——表上没有的赛季，程序永远排不到。"),
    ("数据分支上存的那份原件，只有整季比分那一步排计划时读（`season_refresh.py` 第 208 行 → `cloud_catalogue_backfill.catalogue_scopes`），再就是几样手动操作。",
     "数据分支上存的那份原件，自动跑的程序里只有整季比分那一步排计划时读（`season_refresh.py` 第 208 行 → `cloud_catalogue_backfill.catalogue_scopes`）；其余读它、读指针的，都是手动的探测和开启检查。"),
    ("把日职、韩职、中超、葡超、欧协联的伤停「所有赛季」都挡了（11 月探测时是空的），写着「待人工复核」，没有人复核过。目录上这 5 项的伤停，2022 到 2024、2026 都是「不给」，只有 2025 写「给」。",
     "把日职、韩职、中超、葡超、欧协联的伤停「所有赛季」都挡了，写着「待人工复核」，没有人复核过。它的依据是 11-04 的探测：探了 2022、2024、2026 三季，都是空的；2025 季当时没探。目录上这 5 项的伤停，2022 到 2024、2026 都是「不给」，只有 2025 写「给」。"),
    ("#501（T210-1）改 `absence_history.py`；T210-3 改 `features/injuries.py` 第 302、398 行和 `injuries_identity.py`；T210-2 改 `stats_archive.py`。都排在本单前面。",
     "#501（T210-1）改 `absence_history.py`；T210-2 改 `stats_archive.py` 的 `_check_direct_injuries`（第 340–392 行，和本单改的是同一个函数）；T210-3 改 `features/injuries.py` 第 302、398 行、`stats_archive.py`、`injuries_identity.py`。都排在本单前面。"),
    ("   - **读指针的每一处都读得了新指针**：`cloud_catalogue._previous_pointers`、`cloud_jc_catalogue._previous_pointers`、`cloud_season_pages_probe.season_plan`、`identity_retry_plan._proofs`、`identity_gate_inventory.season_windows`。",
     "   - **读指针、读进度表的每一处都读得了**：指针——`cloud_catalogue._previous_pointers`、`cloud_jc_catalogue._previous_pointers`、`cloud_season_pages_probe.season_plan`、`cloud_catalogue_backfill._catalogue`、`identity_gate_inventory.season_windows`；进度表——`identity_retry_plan._proofs`。"),
]
for old, new in pairs:
    n = t.count(old)
    assert n == 1, (n, old[:40])
    t = t.replace(old, new)
p.write_text(t, encoding="utf-8")
print("ok", len(pairs))
