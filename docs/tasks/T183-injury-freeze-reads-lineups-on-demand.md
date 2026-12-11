# T183 急修：冻结伤停时不再把整张首发表读进内存（每天预测停了）

## 来源

2026-12-11 凌晨连着三班没出预测（`AGENTS.md`「模型放第一位」：只有会让每天预测停掉的故障才能插队；「问题一次找全、一次修好」的例外：每天预测出不来，照旧马上修）。

| 班 | 运行 | 「出预测」那一步 |
| --- | --- | --- |
| 定时迟到那班 | [48601812396](https://github.com/qw5563680/FOOTBALL/actions/runs/48601812396) | 跑到 17 分钟，机器收到关机信号 |
| Claude 补派 | [48621022785](https://github.com/qw5563680/FOOTBALL/actions/runs/48621022785) | 跑了 69 分钟，机器失联，日志没留下 |
| Claude 再补派 | [48644966835](https://github.com/qw5563680/FOOTBALL/actions/runs/48644966835) | 跑到 20 分钟被关，同一步 |

这一步平时 12–21 分钟。程序从上一班成功（12-10 北京 20:13，运行 48535204612）到现在没改过，主干只合并了文档。

## 原因（Claude 断网量的，已验证）

`src/zucai/features/injuries.py` 第 117–121 行（主干 `7f49f0a3`），`InjuryFeatures.__init__`：

```python
self.lineups = [
    row
    for row in _read_rows(session, MatchLineup, tables)
    if row["provider"] == "apif" and row["endpoint"] == "lineups"
]
```

`_read_rows`（第 47–50 行）不带条件把整张 `match_lineups` 读成字典列表，读完才筛。每天冻结伤停名单（`predict/goal_pricing/formal.py` `_capture_absences` → `parlay/archive.py` 第 46 行）都要走这里。

- 这张表这几天随补数据提速猛涨（数据分支 `state/stats_rows_manifest.json` 的 `counts.match_lineups`，UTC）：12-08 12:59 346,037 → 12-09 20:14 1,085,476 → 12-10 02:26 1,756,801 → 12-10 19:26 2,667,967（其中 `lineups` 1,625,139 行、`players` 1,032,806 行，按 12-10 17:01 的库）。
- 实测每 20 万行约 1.32–1.46 GB（读 20 万行 1.46 GB、40 万行 2.78 GB），267 万行约 17.6 GB。GitHub 的机器内存 16 GB。
- 读完以后真正用到的只有目标比赛两队「上一场」的首发：一批 18 场只查 18 场比赛的行。

## 怎么交

一个 PR。所有者 12-11 06:25 左右（北京时间）回「Claude 修」，点名 Claude 做；走 `claude/*` 分支，交 DeepSeek 独立审查。因为是急修，任务单和改动放在同一个 PR，DeepSeek 一并审。

| 分支 | PR 标题 | 什么时候合并 |
| --- | --- | --- |
| `claude/clever-ride-vu4wzz` | `【AI交接】T183: 冻结伤停时首发按场读，不再整表进内存` | 审查通过、所有者授权后马上合并；排在 #410、#411 前面。#410 也改 `features/injuries.py`，本单合并后 #410 合并主干 |

## 范围

1. **首发行按场读。** `InjuryFeatures` 不再在构造时读整张 `match_lineups`。`_starters` 用到某场比赛的首发时才查那一场：条件 `provider = 'apif'`、`endpoint = 'lineups'`、`provider_fixture_id = 这一场`，按 `id` 升序（和整表顺序读出来的先后一致），同一场只查一次（查过的留着）。表里现成的唯一约束 `(provider, provider_fixture_id, endpoint, record_key, version)` 就是这条查询用的索引，不加索引、不改表。
2. **结果一个字不变。** 冻结出来的伤停名单、上一场首发的证据、原因码，和改之前逐项相同。`InjuryFeatures` 的三处调用（`parlay/archive.py` 第 46 行、`predict/experiments/injury_command.py` 第 368 行、`prematch/history.py` 第 232 行）都不用改调用方式。
3. **同类一起查。** 逐个确认仓库里没有别处直接用 `InjuryFeatures.lineups` 或 `lineup_groups`；`_read_rows` 读的另外三张表（`matches`、`apif_fixture_index`、`match_injuries`）这次不改，在 PR 描述里写明各自现在的行数和占用，够不够用到补数据补完。
4. **测试（只用离线样本）。**
   - 现有伤停测试全过，不改断言。
   - 加一条：样本库上，按场读和原来整表读，`build()` 的结果逐项相同（含一场比赛有多次采集、同一球员多版本的情形）。
   - 加一条：构造 `InjuryFeatures` 并冻结一批比赛的过程中，发给 `match_lineups` 的查询每一条都带 `provider_fixture_id` 条件（用 SQLAlchemy 的事件钩子数），以后有人改回整表读会被这条测试拦住。

## 不做

- 不改模型、参数、冻结伤停的规矩（哪份名单算数、时间怎么卡）。`t142-v1`／`t148-v1` 的预测一个字节不变。
- 不改 `match_lineups` 的表结构，不加索引，不动数据分支，不停补数据。
- 不动 #410、#411 的内容。
- 新模型那条路（`t164_players` 读 `players` 行，演练时整步约 7.9 GB；单独量的，原来写的 8.9 GB 偏大）不在本单；换上新模型之前另行处理，记进任务表清单。

## 验收标准

1. 自动检查全过；`ruff check src tests`、`ruff format --check src tests` 不报错。
2. 合并前 Claude 断网核对，结果贴在 PR 上：
   - 用 12-10 17:01 UTC 的库副本和三批真实输入（`2026-12-11/48535204612-1`、`2026-12-11/48508432230-1`、`2026-12-12/48535204612-1`），新程序冻结出来的伤停名单与线上 `absences.json` 逐项相同（`model_used` 是出预测时才填的，除外）；
   - 同三批用新程序冻结的名单去出 `t148-v1` 预测，与同一个库上主干程序、线上名单出的预测逐字节相同；
   - 冻结这一步的内存峰值和用时（改法试验：约 2.8 GB、每批约 13 秒）。
3. 合并后的确认运行（所有者点头合并即同意跑这一次）：整条链成功，「出预测」那一步回到 25 分钟以内，每场都有预测，14 场 26182 期 14/14，模型版本和参数哈希不变。Claude 在 PR 上发回执。
