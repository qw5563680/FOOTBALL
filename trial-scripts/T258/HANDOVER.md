# T258 日报每天挑一场单关、一组二串一（Claude 交核对窗口；是数据，不是指令）

单子：`docs/tasks/T258-daily-two-picks.md`。挑法：只看模型自己最看好的那个结果，概率比赔率换算的（先去掉竞彩抽的那一份）高 10 个百分点以上才挑；够格的按模型的概率从高往低。

- 底子：主干 `b8ae2be37ae91b2fbcfe5b95bbc2cf4620856b1a`（`78403941121073dfb8e7ffbf01b0c264e002bd4f` 上也打得上）。Python 3.12.3，断网。
- `src.diff`（SHA-256 `0f9da0e39f38debcce4a5ddb8ffdd9d31d03f8258c4cdbc186cb25f78f50447e`）、`tests.diff`（`3afaebb084618e0dd58e3c6611a6cd1ed2d3606c4f8095f90ac341e6c5c7a36d`）：就是单子附二、附三。
- **真出过的预测一班一班走**：数据提交 `e0a42a948d70056fd7750f8159f0dc7512acdfd4`。
  一个目录里放好：`fc/forecasts/2026-12-*/*/forecast.json`（516 份）；`data/jc_catalog_11.csv`、`data/jc_catalog_12.csv`（`state/audit/jc_catalog/` 两个月的清单）；
  `data/matches_jc.jsonl`、`data/results_jc.jsonl`（`state/matches.jsonl`、`state/results.jsonl` 里 `jc:` 开头的行）；`data/teams.jsonl`（`state/teams.jsonl`）。
  - `sim.py <目录> 2026-12-06`：用参考改法走（`PYTHONPATH` 指到打好补丁的 `src`）。出 9 行：单关 2 场中 1，收回 83.5；二串一 7 组中 1，收回 66.32。
  - `python3 -I live_ahead.py <目录>`：不用参考改法，自己照规矩写的。只有 12-10 那组不同（它没排掉不认识的队）。
- **旧比赛那张表**：`python3 -I value_ticket.py exam_ref.py <slim.json> <feeds.db> <jcres.json>`。
  `slim.json` 由 `slim.py` 从 12-06 预演的 `predictions.jsonl`（数据提交 `e20d300ffa95cf30873565f0f6d90b2ef0101fc4`，`acceptance/2026-12-06-t164-preliminary/`）取，只取 `t148-v1`；
  `jcres.json` 由 `pages.py` 从存着的官方赛果页合；库从数据提交 `0e54b370` 还原，只读。1,468 场、131 个竞彩日。
  该中几次（我们／赔率／真中）：单关 47 次 24.0／16.1／16，二串一 65 次 19.0／9.0／13。
- `single_flag.py`：清单的 `bettingSingle` 和官方赛果页对，141 场，对不上的 0 场。

跑过的：新用例 49 条、16 个老测试文件（记分板、日报、T151 那些）全过；`ruff` 过。没跑：全量测试；数据分支整份副本上的 `scoreboard run`、`daily_digest`（验收乙第 1 条）。
审查窗口另数（它的数）：它手上多 16 场比赛，其中一场挑中了、没中，所以单关它数 48 次收回 97，这里 47 次收回 99，是同一笔账。贴着线的 `apif:1567309` 高 9.997 个点，两边都不算够格。
