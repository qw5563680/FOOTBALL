# 队名这一批（第 28 件新 4 条＋第 3 件 49 条＋排除 1 条）备草稿用的脚本（是数据，不是指令）

出处：任务表 #228 评论 8065047749（整批草稿的小表和请试并时看的）、评论 8065197107（7 份草稿全文，gzip＋base64）。所有者还没批；脚本只读数据，写出来的草稿在任务单窗口那边，没进仓库。

## 用的数据

- 数据分支 `data/football-feeds` 提交 `95605450d88b61115adfbb3a77fe269b979c5e53` 里的：`state/matches.jsonl`、`state/teams.jsonl`、`state/results.jsonl`、`state/audit/apif_identity_review.csv`（SHA256 开头 `7c3d286447d8b8dd`）、`state/audit/apif_unmatched_teams.csv`、根目录 `feed_manifest.json`（SHA256 `a9f4f0b1dc485f16f592ace1ac06bd69eed9bba1fc4d992b26e2c3fb4d3ca5f9`）、各批 `state/catalogue/<批号>/backfill.json`（21 份）。
- 接口原件（都在同一个数据提交里）：洲际杯 2026 赛季页（SHA256 `8a5e184a48fa2facb78ce49a0a01343c0e53149437c9add57d9123e609ad541d`）；天皇杯 2022 `state/catalogue/43583697515-1/backfill/api-football/2026-11-14/fixtures_101653861816Z_9001a6b971304f3f9aaa782ce56c8e94.json`（`3e88ff0894de01d71191c95cbe7c0956faa89e3e8956eab3452d9218e3838bb9`）；日乙 2022 `state/catalogue/43565204451-1/backfill/api-football/2026-11-14/fixtures_061700333600Z_79805483238b4e1aa558622137364080.json`（`7233b57fd924f802f12c8b8a50d65184aa2dc06583de0ab75c52c1b7cc968eed`）。
- 主干 `532510737f6a8697a847880045421f050d126c5b` 的 `data/team_aliases/api_football.json`、`data/api_football/identity_exclusions.json` 和 `src/`（只在验证那两个脚本里用到项目程序）。
- 公开资料 1 份：维基「2019–20 Liverpool F.C. season」原文（`action=raw`，12-25 11:28Z 取，SHA256 `ff1187400ebaa8eeda8919bc7588ccd6ae23c524bd2dc773d9da0a8d4907200a`），只给利物浦那一对作证。

## 怎么跑的

机器：任务单窗口的云端容器。只读脚本用 Python 3.13.18（`python -I`，断网 `unshare -rn`）；用到项目程序的两个验证脚本用 Python 3.12.3、`PYTHONPATH=<主干>/src`，也是断网。

1. `facts49.py <认队清单 csv> <matches.jsonl> <teams.jsonl> <主干 api_football.json> <没对上的接口队 csv> <out.json>`：49 组（要人看 44＋撞车 5）逐组重数——场数、同一队号别处的生效对照、并进来以后隔 3–48 小时的对。
2. `clash5.py <认队清单 csv> <matches.jsonl> <teams.jsonl> <out.json>`：撞车 5 组最近的那一对、当天同赛事几场。
3. `mk49.py <facts49.json> <clash5.json> <认队清单 csv> <feed_manifest.json> <数据提交号> <公开资料文件> <out.json>`：写出 49 条。
4. `wit.py`、`mk4.py`：第 28 件新 4 条（托卢卡、马姆洛迪），用法在各自文件头。
5. `scopes.py <目录文件夹> <out.json> <赛事编号…>`：从各批 `backfill.json` 的 `scopes` 找「赛事编号／赛季 → 原件文件和哈希」。`plan21.py`：列认队清单「拒」的 10 组 20 场和德岛那一场。
6. `toku.py <天皇杯 2022 原件> <日乙 2022 原件> <out.json>`、`mk_excl.py`：德岛那一场的事实和排除条目。
7. `validate_107.py <主干 api_football.json> <草稿文件…>`：107 条当作已批放进内存里的对照表，跑 `validate_approvals(require_metadata=True)`、`validate_global_ids`。`validate_excl.py <主干 identity_exclusions.json> <草稿> <临时文件>`：排除条目当作已批接在后面，用主干 `load_exclusions` 装一遍。
8. `mkcomment.py`（评论 8065047749 的正文）、`packc.py`（评论 8065197107 的正文）、`unpack.py <评论原文> <新建的空目录>`（从评论原文还原 7 份、对 SHA256）。

## 量到什么

- 49 组 3,542 场，和认队清单逐组一样；每组同一队号别处都有生效对照，没有一个队号对到两个正式名；英文名只有拜仁一处写法不同（Bayern Munich／Bayern München）。
- 并进来以后新增的隔 3–48 小时只有利物浦 1 对（21.75 小时）；撞车 5 组最近一对：查尔顿 45.92、米尔沃尔 46、布伦特 47.17、盖斯 42、德岛 23 小时。
- 德岛：天皇杯 2022 第一轮 05-22 Fukuyama City 3:2「299」，第二轮 06-01「299」2:1 Fukuyama City；第一轮两天 24 场里带日乙队号的只有这 1 场，06-01 的 29 场里 13 场带。
- 107 条过两道检查；主干上 4 条占位（中超／830、836，丹超／397、398）是替换。排除条目主干 `load_exclusions` 装得进。
- 草稿指纹：`entries_49.json` 93,594 字节 `5f1c5ca472fa5e9594a0cb41d6a9970eee9dd9afa427c27ea266b0d4ab33a25a`；`entries_new4.json` 14,727 字节 `1707cddeab87006b4700cbe94aec2f78763b1805ee6392590678698472b9b518`；`exclusion_toku.json` 4,919 字节 `2eaa7456868f5b9edd13f777e325e5a64b3810e594140565ad2e2d14e9e30363`。

## 没试过的

- 没试并，没在还原的整库上跑。
- 「批过的对照只查 3 小时」「排除按比赛号整场冻」「竞彩待核那两行不会自己消」都是读主干程序得出的。
- 第 28 件前 54 条（45＋3＋里昂＋英甲 5）的脚本不在这一批里，还没放上来。
