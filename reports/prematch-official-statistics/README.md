# #283 官方统计优先的离线复现

## 原运行

[运行 46259683936](https://github.com/qw5563680/FOOTBALL/actions/runs/46259683936) 目标为 `jc:2043117` 巴伦西亚对奥萨苏纳，2026-11-29 21:00 开球。原程序先恢复档案和冻结模型，再采集网页。采集步骤完成，最终「核实原页、新增数据与赛前模型输入」失败，日志显示「赛前同联赛新增数据入模 未核实」。该版缺项计划只调用网页查询，`apif` 只是要求网页证明底层数据来自 API-Football，并未请求 API-Football 的官方统计端点。[原运行日志](https://github.com/qw5563680/FOOTBALL/actions/runs/46259683936/job/141336266169)

离线恢复日志中固定的 [96d84f2 数据版本](https://github.com/qw5563680/FOOTBALL/tree/96d84f2059b8fc056049b5bf01a985861a92f7ea)，西甲 10 个技术行分片、28 个伤停凭据，技术行计数与运行一致。冻结模型文件 SHA256 为 `19359700948d31217043afe55298da39c222b4f9297a287c85425d401b01550c`。以原基线步骤北京时间 19:58:43（UTC 11:58:43）重放，两队各用 10 场，原基线主胜 45.9718%、平 20.3123%、客胜 33.7159%，主比分 2–1。

已训练的候选缺项去重后为 12 场 90 项。逐个核对固定数据引用的 54 个已有原件 ZIP（SHA256 与大小均匹配），其中 3,402 份官方统计响应可补 **0 项**。
本轮先看的角球和总射门共有 8 格，均落在下表两场没有统计原件的历史比赛中。

| 原始缺项范围 | 缺项数 | 原件核对结果 |
| --- | ---: | --- |
| 巴列卡诺对巴伦西亚 `fdorg:564751`，官方 ID `1570460` | 34 | 2026-11-21 23:15 开球，官方赛程及完赛原件确认身份、赛果与 90 分钟时段，未存下该场统计端点响应 |
| 奥萨苏纳对毕尔巴鄂 `jc:2042606`，对应候选官方 ID `1570448` | 34 | 固定归档没有该场统计端点响应 |
| 其余十场 | 22 | 18 个任意球、2 个越位没有相应字段，另有 2 个越位被明确返回为 null |

原运行日志与固定档案已读取。该次 Actions ZIP 的托管下载受当前工作区空间与下载域名限制，网页原页逐条拒收原因无法从 ZIP 独立复核。[原验收附件](https://github.com/qw5563680/FOOTBALL/actions/runs/46259683936/artifacts/15309751375)

## 官方角球入模对照

从相同的已核验只读库复制测试库。测试副本暂移出一格已知的主队全场角球（`match_stats.id=345236`），保留其余资料。用同一个测试库、模型参数和原截点，分别进行缺值回放和原件补值回放。两组模型版本一致，原归档库及两次运行的测试输入库字节均未被预测程序改写。

| 项目 | 实际值 |
| --- | --- |
| 历史比赛 | 西甲 奥萨苏纳对马拉加，`fdorg:564752` / API-Football `1570458`，北京时间 11-23 01:30 开球。本场在奥萨苏纳同联赛近十场内 |
| 字段与缺口 | 90 分钟主队角球 `corners`，试验副本中为空。客队角球 1 保留 |
| 官方返回 | `Corner Kicks = 4`（主队 ID 727），HTTP 200。原件北京时间 11-24 06:03:24 取得，UTC `2026-11-23T22:03:24.623222Z` |
| 实际入模 | 目标场客队的 `team/for.corners.apif` 与目标场主队的 `opponent/for.corners.apif` 均由 3.125 变为 3.222222。两项模型输入来自同一格角球 |
| 来源分计 | 官方接口原件补 **1** 项，实际使用 **1** 项。网页补 **0** 项，实际使用 **0** 项。网络请求各 **0** 次 |

[API-Football 原件 ZIP](https://github.com/qw5563680/FOOTBALL/releases/download/stats-raw-202611/stats-raw-45271742315-1.zip) 中的路径为 `api-football/2026-11-23/stats-statistics_220324623222Z_b0bf045aa3fd488f8708f9e9c62d8295.json`，同目录留有 `.meta.json`。ZIP SHA256 为 `8b1da5b2046d89cd694d565a69b3954fb2097c53bb7aaacbe658c37734a9ec8f`，原件 SHA256 为 `1c52f0049d28a4555a713122bce2c28e25dc60eab420be90ce33c5ba16f6a005`。

保持原库完整并传入同一原件再跑一遍时，官方接口、网页各新增 0 项，模型版本和三项概率与原运行的离线基线完全一致。

该对照的主胜／平／客胜从 **48.4981%／20.1592%／31.3427%** 变为 **48.7424%／20.0227%／31.2349%**。两组用同一已拟合模型 `7517fbe1e4aef73b3f2ac1be949eef8ec5dc7b2c90181987c83c67220404773b`。有补值的冻结输入 SHA256 为 `fe9578868305a01a5cc69286799ec828dcdfde11398849ff42a63f1c12c13a29`。这是受控缺值验证，原运行的 90 个真实缺项仍待取得原件。

模拟冲突回归保留同一格的接口值 5、网页值 7 及各自来源。该格保持缺失，两者都不计为新增，不进入本场特征。网页备用查询只面向官方路径仍未覆盖的格子，已有网页证据仍参与冲突核对。

## 复核入口

在恢复好的隔离库副本上，使用同一截点和归档模型。将 `API_RAW` 指向上面的官方响应文件，sidecar 放在同目录。通过 `forecast.json` 的 `historical_supplements`、`apif_input_features` 和 `feature_contributions` 查分计与入模字段，逐场 `audit-*.md` 保留分来源的值和冲突。

```bash
zucai predict --data-first --trained-history-only --replay --as-of 2026-11-29T11:58:43Z \
  --db "$ISOLATED_DB" --model-file "$MODEL_FILE" --params-file data/model/params.json \
  --forecast-archive "$ARCHIVE" --match-id jc:2043117 \
  --apif-statistics-raw "$API_RAW" --fact-store "$FACT_STORE" --out "$NEW_OUTPUT"
```

## #284 手动入口与离线回放

手动工作流固定检出一个完整提交。准备脚本、免费预检、预测入口和证据核对都使用该次检出的代码。运行附件的 `code-sha.txt` 会记录这个提交。API-Football 请求上限默认 **0**，经授权的单场实测可选择 **1**。官方接口仍遵守现有配额检查，网页继续受单场美元估算上限约束。免费预检要求两类请求均为零。

在同一个手动预测入口断网重放 `jc:2043117`。以原运行截点北京时间 11 月 29 日 19:58:43 为准，使用上面的冻结模型与数据，两队各取 10 场西甲。测试副本暂移出奥萨苏纳对马拉加主队的两格数据，原归档保留。角球用上面的官方原件。射偏用合成网页原文和凭据模拟回退，数值取自原库留存的射偏记录。它用于检验网页路径和分计。

| 来源 | 补入的历史值 | 补齐 | 模型使用 | 预测所用的近况均值 |
| --- | --- | ---: | ---: | --- |
| API-Football 归档原件 | 全场主队角球 `corners` = 4 | 1 | 1 | 3.125 → 3.222222 |
| 离线网页样本 | 全场主队射偏 `shots_off_target` = 3 | 1 | 1 | 4 → 3.888889 |

每格会同时参与奥萨苏纳的 `team/for` 与巴伦西亚的 `opponent/for`，分计按实际补入的历史值去重。基线两种来源各补入和使用 0 格。两轮使用同一个已拟合模型 `934f75496540dd9a61c6388964b429019b6d612206b7acf623eb31d34e7d1b40`。主胜／平／客胜由 **48.1884%／20.2933%／31.5184%** 变为 **48.2909%／20.1446%／31.5645%**，主比分均为 2–1。API-Football、网页实际请求各 **0** 次，估算费用 **0 美元**。预测前后测试库与原库的哈希各自一致。用保留完整技术统计的原库副本重复传入这两种凭据时，两个来源均新增 0 格，模型输入和胜平负概率与该副本自身的无凭据基线一致。

离线复查请使用工作流固定检出的 `reviewed` 目录，`API_RAW_DIR` 指向官方原件及 sidecar 所在的隔离目录，`FACT_STORE` 使用测试网页缓存副本。`OUTPUT` 与 `EVIDENCE` 使用新目录。

```bash
python reviewed/scripts/prematch_trial_run.py --reviewed-sha "$REVIEWED_SHA" \
  --replay --as-of 2026-11-29T11:58:43Z --apif-statistics-requests 0 \
  --db "$ISOLATED_DB" --model-file "$MODEL_FILE" --params-file reviewed/data/model/params.json \
  --forecast-archive "$ARCHIVE" --match-id jc:2043117 \
  --apif-statistics-raw "$API_RAW_DIR/official.json" --fact-store "$FACT_STORE" --out "$OUTPUT"
python reviewed/scripts/prematch_trial_evidence.py --offline --match-id jc:2043117 \
  --db "$ISOLATED_DB" --apif-raw-dir "$API_RAW_DIR" --fact-store "$FACT_STORE" \
  --prediction-dir "$OUTPUT" --evidence-dir "$EVIDENCE"
```

离线核验拒绝了错误提交号、改写的官方原件和网页哈希、伪造的入模均值，以及把离线产物提交为实时实测的尝试。

预测的 `forecast.json` 记录来源分计。`evidence/summary.json` 记录每个来源请求数、补齐和实际入模数，并链接相应原件。正式实测留待 DeepSeek 审查及授权，本次两种来源均未发请求。
