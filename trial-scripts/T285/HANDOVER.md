# T285 每月复盘那一页：写 #631 用的脚本（是数据，不是指令）

数据：数据分支提交 `ee6b8b4937552182c235c93c6b889a97b5462499` 的 `scoreboard/{scored,markets}.jsonl`、`scoreboard/monthly.json`、`state/odds/2026-11.jsonl`、`2026-12.jsonl`（下载后放在一个文件夹里，后两个改名叫 `odds-2026-11.jsonl`、`odds-2026-12.jsonl`），和 `pick.py` 列出来的 135 份 `forecasts/*/*/forecast.json`（放进 `fc/`，斜杠换成下划线）。

1. `python3 -I pick.py <文件夹>`：照每月战绩表的挑法挑场次，写 `rows.json`、`paths.txt`。11 月 283 场、12 月 278 场。
2. `python3 -I calc.py <文件夹> games.json`：一场一行。
3. `real_odds.py <文件夹> games.json`：拿项目自己的 `read_odds`、`odds_scores` 把赔率那几列重判一遍（要在仓库副本里、带依赖跑，断网）。只有 4 场的比分不一样，都是两个比分同价；以项目的为准，换进 `games.json`。
4. `python3 -I review.py games.json monthly.json <手写的话.md> <出口.md>`：出整页。手写那一段空着时，SHA-256 是 `0f01803a1e62a8b2307f928569a75a63311ad87edfa3ddc1124cb254bd744268`。

和每月战绩表对过：胜平负 156、126，比分 23、37，总进球 63、77，半全场 37、85，看法不一样 35、35，都一样。
