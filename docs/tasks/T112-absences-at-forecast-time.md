# T112 接口伤停接到预测那一刻：日报新增「赛前缺阵一览」，逐场写明模型算没算

来源：所有者 2026-12-01 指示（联网搜新闻和伤病补给模型）。定稿方案见 `docs/research/2026-12-01-prematch-facts-mainline.md`，本单是主线第一步。
分支 `codex/T112-absences-at-forecast-time`，PR 标题 `【AI交接】T112: …`。

## 现状（main `d1011eb8`，数据分支 `a95c8618`）

- 付费接口的伤停每个北京日采一次（11 个联赛）。库里赛前抓到 2,526 条（最早一次入库抓取 2026-11-05T17:41:37Z），历史回填 101,698 条。
- **预测时一次也没用上。** 每日链路里唯一读严格口径伤停特征的地方是纸面串关（`parlay/archive.py` 的 `capture_injuries`）。
  数据分支 `forecasts/*/*/parlay_sd.json` 从 2026-11-06 到 12-01 共 1,282 次「批次×比赛」观察，两侧 `confirmed_injured_out` 全部为空。按侧统计的原因：
  - `fixture_identity_missing` 1,758 —— 成因 1：`InjuryFeatures._index` 要求 `apif_fixture_index` 里已有本场，而在售比赛的索引行通常开球当天才建立
    （中位是开球前 3.6 小时，144 场里 33 场至今没有）。
  - `capture_receipt_missing` 528 —— 成因 3（读代码推断，未复现）：`experimental_archive.freeze_parallel` 把库复制到临时目录 `data/experiment.db`
    后恢复行表，回执被装到库旁的 `state/injuries_captures/`，但 `state/audit/injuries_ingest_audit.csv` 没有被复制过去，`InjuryFeatures` 读到的整页清单为空。
  - `no_verified_list_before_cutoff` 278 —— 不是 `InjuryFeatures` 给出的原因码，是纸面串关的兜底值：该批 `capture_injuries` 对这场没有产出，
    多半是实验阶段失败或没跑到恢复行表那一步。待查。
  - 成因 2：伤停行入库时还没有索引，就以空身份入库（`match_id`、`team_id`、`side` 全空），快照的 `unresolved` 里记 `fixture_index_missing`，
    整场按 `unresolved_injury_identity` 作废。生产上被成因 1 挡在前面，还没出现过。回执里 18,060 条 `unresolved` 的原因全部是 `fixture_index_missing`。
- **读取时对号可行**（Claude 12-01 用数据分支的审计、索引、比赛表和 Release 上 156 份整页回执、六联赛 2026 赛季的行分片模拟）：
  英超、西甲、意甲、德甲、法甲、荷甲（下称六联赛）11-06 至 12-01 在售并有赛前预测的 123 场，最后一份赛前批次按下面第 2 条的规则能对上 91 场
  （两侧都列出 79 场），歧义命中 0，开球时间差全部为 0；接口球队编号与库内球队编号 297 对，两个方向都是一对一。
  这 91 场里，现有路径能直接用的只有 25 场（截点前有索引且行身份完整）；截点前有索引但行身份为空 31 场；截点前没有索引 35 场。
  伤停页龄（截点减整页采集时间）中位 16.6 小时。
- 回执里每个接口场次的条目只有 `row_id`、`record_key`、`raw_sha256`、`version`、`outcome`，接口球队编号和开球时间要回查 `match_injuries` 的行（行里都有）。
  带身份的行里，`match_id` 有时是同组的 fd/fdorg 编号（25 场里 9 场）。
- 每日整页每个联赛只有当季一个接口赛季。
- 日报从未展示过伤停名单。纸面串关不按伤停人数选腿，伤停只进诊断原因和 `injury_coverage` 分层标签。

## 范围

1. **先复现，再修。** 用离线样本按 `freeze_parallel` 的目录结构搭隔离库，复现 `fixture_identity_missing`、`capture_receipt_missing`、`unresolved_injury_identity` 各一例，
   在 PR 里写明成因是否与上面一致；不一致以实际为准。另查清 278 个 `no_verified_list_before_cutoff` 来自哪些批次、什么原因，写进 PR。
2. **读取时对号（不改采集）。** 严格口径下加一条身份路径：
   - 本场的接口联赛号取 API-Football 联赛配置（伤停采集读的同一份）里本场联赛对应的编号；接口赛季用 `zucai.stats_link.provider_season(开球时间, 接口联赛号)` 算出。
     配置里没有该联赛 → 原因码 `no_injury_source_for_league`。
   - 用 `apif_fixture_index` 里采集时间早于截点的全部行，建立「接口球队编号 → 库内球队编号」的对应。一个编号对到多个的球队视为未决，不用。
   - 在该联赛该赛季「截点前最新整页」里，一个接口场次同时满足下面三条才认定为本场：该场次条目对应的伤停行里出现的每一个接口球队编号都能对应到本场的主队或客队；
     行的 `fixture_kickoff_utc` 与本场开球时间相差不超过 3 小时（与 `_index` 现有容差一致）；只有这一个接口场次满足。
   - 主客按球队编号定。行自己的 `match_id`、`team_id`、`side` 为空时按上面的结果补齐（只在读取结果里，不回写库）。
     行自带身份时，用 `InjuryFeatures` 的比赛分组判断：`match_id` 与本场不在同一组，或 `team_id`、`side` 与读取时确定的不一致 → 整场不取，原因码 `read_time_identity_conflict`。
     fd/fdorg 与竞彩同组的编号算一致。
   - 已有索引行、且页内本场条目身份完整的比赛，沿用原路径（身份路径写 `index`）。已有索引行但条目身份为空的，用索引行给出的接口场次号取页内条目，
     再按上面的规则补身份（写 `index+read_time`）。没有索引行的，按上面的规则找接口场次（写 `read_time`）。两条路径对到不同接口场次时不取。
   - `unresolved` 里原因只有 `fixture_index_missing` 的条目，可以由读取时对号消解；含 `player_id_missing`、`unknown_injury_type`、`fixture_index_mismatch`、
     `provider_team_id_not_in_fixture` 的，整场仍不取。
   - 命中多于一个接口场次、条目里出现第三支球队，整场不取。每种不取都有具体原因码。不用球队名、球员名，不做任何相似匹配。
3. **采集清单到位。** 实验阶段恢复行表之后，把数据分支检出里的 `state/audit/injuries_ingest_audit.csv` 复制到隔离库旁的 `state/audit/`（回执已由恢复步骤装好）。
4. **其余口径不变。** 只取采集时间早于该批截点的整页，且只取其中最新一页；页不完整、同日内容冲突、球员编号为空、同一球员状态歧义，整场不取并给原因；
   回填行在严格口径下不算赛前已知；缺失不填 0。
5. **每侧状态。** `已列出`（该侧至少一条记录）、`页内有本场但未列出该队`、`页内没有本场`、`未取得`（附原因码）。后三种的人数一律为空，不写 0。
6. **冻结件。** 每个预测批次写一份 `forecasts/<开球日>/<run>/absences.json`：每场、主客两侧的状态、逐人记录、确定缺阵人数、存疑人数、
   所用整页的采集时间与原件哈希和位置、该批截点、身份路径、`model_used: false`。已存在不覆盖。
   - 登记进预测清单（`forecast_archive` 的运行文件白名单）和发布回执（`forecast_publication.candidates` 的附件前缀表），使「何时发布」可以核对。
   - 读取结果与纸面串关的伤停证据一起写到 production-state（照 `parlay-injuries.json` 的做法），实验阶段失败、超时后的 `experiment-unavailable` 路径
     也从这份文件写出 `absences.json`。
   - 行表恢复失败、根本没有读取结果时，仍然写 `absences.json`：每场两侧都写「未取得」，原因码 `rows_restore_failed`。写入失败只影响这一份文件。
7. **缺阵记录格式 v1。** 在 `docs/ARCHITECTURE.md` 写明，T109、T113 按同一格式读写：
   - 逐人记录：比赛编号、主客、球员名、球员编号（可空）、状态（`确定缺阵`、`存疑`、`复出可用`）、原因、来源（`apif` 或 `web`）、
     出处（接口：原件哈希与位置；联网：网址列表）、来源日期（可空）、采集时间、运行号。
   - 仅 `web` 记录另有：`quote`（来源原句）、`provenance`（`annotation`、`snippet_name`、`none`）、`freshness`（`ok`、`unverified`）。
     只有 `provenance` 不是 `none` 且 `freshness` 为 `ok` 的记录计入人数。
   - 每侧汇总：状态与两类人数。接口用第 5 条的四种状态；联网用 `已列出`（至少一条计入人数的记录）、`来源未提及`、`未取得：<T109 状态码>`。
   - 文件级：整场状态（联网用 T109 的状态码）；联网文件可另有 `lineups` 数组（来源提及首发的原句与出处，不算逐人记录）。
   - 字段是白名单：除以上字段，出现任何其他字段（包括价格、概率、预测一类）即整份拒收。
8. **两处同源。** 纸面串关的伤停证据与本单的冻结件用同一份读取结果，同一批同一场不得一处有人数、另一处写未知。
   伤停开始出数后，`parlay_sd.json` 里的诊断原因和 `injury_coverage` 分层标签会跟着变，选腿结果不得改变；在 PR 里列出变化的字段。
9. **日报。** 「今日与明日预测」之后新增一节「赛前缺阵一览」，放在独立模块里。照 `web_research` 节的做法，`daily_digest.py` 只加两处：
   节函数调用；把所读冻结件的路径与哈希写进渲染回执的 `inputs`（键名 `absences`，没有冻结件时不加这个键）。
   - 每场一行：竞彩编号、对阵、主队缺阵名单、客队缺阵名单、存疑人数、来源与采集时间（北京时间，并写距截点多久）、球队模型是否计入。
     每队最多列 8 人，超出写「等 N 人」。没有名单写「未取得：<大白话原因>」，不写 0。最后一栏本单一律写「未计入（正式模型不读伤停）」。
   - 节首一句汇总：N 场中接口取得 a 场，联网取得 b 场（整场状态 `ok` 且至少一侧已列出），未取得 c 场（按原因分列）。
   - 只读冻结件：`absences.json`，以及 `web_research/facts/` 下的 `<运行号>.json`（存在才读，不读 `.raw.json`），联网记录只取采集时间早于该批截点、
     且采集时间晚于 T109 配置文件里每日开关打开时刻的；联网行标「联网，来源提及」。同一场接口已列出的一侧只展示接口来源。
   - 没有任何冻结件时本节不出现，日报与渲染回执逐字节不变。
10. `README.md`、`docs/ARCHITECTURE.md`（新冻结件、格式 v1、身份路径）同步。

允许改动：`src/zucai/features/injuries.py`、`src/zucai/absences.py`（新）、`src/zucai/experimental_archive.py`、
`src/zucai/cloud_predict.py`（限于 `on_restored`、实验阶段附件写入、`record_experiment_unavailable` 一带）、`src/zucai/parlay/archive.py`、
`src/zucai/forecast_archive.py`、`src/zucai/forecast_publication.py`、`src/zucai/digest_absences.py`（新）、`src/zucai/daily_digest.py`（两处）、
`tests/`、`data/fixtures/`、上述文档。文件名可按现有惯例调整，在 PR 里写明。

## 不做

- 不改采集：采集节奏、请求量、索引建立时机都不动；不动 `stats_batch.py`、`stats_schedule.py`、`cloud_stats.py`、`sources/apif_stats.py`、`stats_storage.py`。
  伤停每班采、提前建索引另写小单，排在 T107 之后。
- 不改工作流文件，不改发布脚本。
- 不把伤停送进正式模型或任何实验模型（那是 T113）；正式预测逐字节不变。
- 不做名字匹配；不用回填的历史伤停冒充赛前已知；不把缺失当成 0 人缺阵。
- 不翻译球员名，不估球员重要程度，不请求首发名单。
- 不改纸面串关的选腿规则。
- 丹超、瑞超、挪超、美职、澳超、欧罗巴、欧冠不另做修补：规则对所有联赛一律适用，对不上的照实写原因。
- 开发环境不发真实请求，测试只用 `data/fixtures/` 离线样本。

## 失败标准（事前写明）

- 合并后连续 3 个有六联赛比赛的比赛日，六联赛在售比赛「最后一份赛前批次」里至少一侧有名单的比例低于 30% → 没有达到目的，
  Claude 报所有者，查清之前不开 T113。
- 正式预测、其他实验附件或日报其余部分因本改动失败或内容改变 → 回退本改动。
- 抽查发现日报名单与采集回执有任何一人不一致 → 该节停用到修复为止。

## 验收标准

写给 Claude。

1. 离线：`fixture_identity_missing`、`capture_receipt_missing`、`unresolved_injury_identity` 三份样本，改动前各得到对应原因码，改动后各得到两侧名单。
   `no_verified_list_before_cutoff` 只要求 PR 写明来源；实验阶段失败的批次改动后仍写明原因，不出人数。
2. 离线：没有索引行、条目身份为空的在售比赛，读取时对上本场，身份路径 `read_time`；有索引行但条目身份为空的，身份路径 `index+read_time`；
   行带同组 fdorg 编号的比赛不被误判为冲突。
3. 离线反例，各有具体原因码：接口球队编号对应不唯一；同一页两个接口场次都满足；开球时间差 4 小时；行自带身份与读取时确定的不在同一组；
   `unresolved` 含 `player_id_missing`。五种都不取。
4. 离线：采集时间晚于截点的整页不被使用；回填行不被使用；一侧未列出时该侧人数为空而不是 0。
5. 离线：`absences.json` 写入失败或中途抛错时，`forecast.json`、`experimental.json` 逐字节不变；实验阶段超时后，`absences.json` 与 `parlay_sd.json` 的人数一致；
   行表恢复失败时 `absences.json` 两侧都是 `rows_restore_failed`；没有冻结件时日报与渲染回执逐字节不变。
6. 离线：日报三种行（两侧都有名单、一侧未列出、该赛事无来源）渲染正确；超过 8 人截短并保留人数；
   带白名单外字段的 `web` 记录被拒收；`provenance` 为 `none` 的记录不计人数；采集时间晚于截点的 `web` 记录不展示。
7. 离线：同一份样本上，冻结件与 `parlay_sd.json` 的人数一致；选腿结果与改动前相同。
8. 合并后第一班有实验阶段的正式运行：数据分支出现 `forecasts/<日>/<run>/absences.json`，发布回执里有它；
   `parlay_sd.json` 的 `confirmed_injured_out` 第一次出现非空值；数据分支 `daily/<日>.md` 全文出现新节，渲染回执的 `inputs` 里有 `absences`
   （Issue 评论超长被缩短时，不要求评论里出现本节）；正式预测、三栏、爆冷、任九、14 场、账户与上一班口径一致。
9. 从日报抽 3 场，把名单与该页的采集回执（Release 附件）逐人核对，完全一致。
10. 连续 7 天逐日记录六联赛在售比赛「最后一份赛前批次」里至少一侧有名单、两侧都有名单的比例，伤停页龄的中位数，各原因码的场次数。
    参考：Claude 12-01 的模拟在同一口径下是 74% 与 64%（91/123、79/123）。明显低于这个数时写明差在哪个原因码；触发「失败标准」第一条才停。
11. `reports/` 新增不超过 200 KB。

## 交审时请列出

改动的文件、建议审查者重跑的测试文件、三种原因码各自的复现结论、278 个兜底值的来源、`parlay_sd.json` 里会变化的字段。

## 和其他任务单能不能同时做

- 与 T108（#296）同改 `cloud_predict.py` 和 `daily_digest.py`，与 #292（T106）同改 `cloud_predict.py` 和 `docs/ARCHITECTURE.md`：**排在 T108 合并之后开工**，
  开工时以最新 main 为底。
- 与 T110、T109 没有文件重叠。T109 按本单第 7 条的格式落盘，只靠这段文字约定，不依赖本单的代码。
- 本单改到每日链路（实验阶段和日报），合并后先跑一班正式运行确认，再合并下一个。T113 依赖本单验收通过。
