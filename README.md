## 回放资料与复算

保留 T142 的静态基线 `c3f58d000842114987f2f59fea5907d1a7fa2ecd`，基线库 SHA256 `e04a697b3cf0739b84780631a17130f3901c328825594da3d434417047eec40e`。
只把经哈希核验的 10 份欧冠／欧联伤停赛季页重放到副本，保留原抓取时间和未关联记录。技术指标、赛果、赛程、球队身份、赔率原表均使用原基线。
原件来自 [Actions 47342830163](https://github.com/qw5563680/FOOTBALL/actions/runs/47342830163) 与
[数据提交 c17262a0](https://github.com/qw5563680/FOOTBALL/commit/c17262a0ed1ad6d4834e8f0d66caa49fcc1468b8)。
[原件 Release](https://github.com/qw5563680/FOOTBALL/releases/tag/stats-raw-202612) 中
`stats-raw-47342830163-1.zip` 的 SHA256 为 `a419c0ee5d8962cac44192c4df66b39b7d0aacab73c73bfcbf748a0f63ac0001`。
追加名单的库副本 SHA256 为 `4832db312a84d0b35c1bb19d0569c28645d597de90941dadc61082c6006b69ad`。

| 赛事 | 原件球员行 | 库内新版本 | 安全关联球员行 | 关联比赛 | 留出参考，偏乐观 | 严格赛前 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 欧冠 | 7,396 | 6,646 | 4,310 | 485 | 65/85 | 0/85 |
| 欧联 | 7,462 | 6,379 | 218 | 18 | 10/156 | 0/156 |
| 合计 | 14,858 | 13,025 | 4,528 | 503 | 75/241 | 0/241 |

参考，偏乐观的覆盖缺口按原样保留。欧冠 16 场缺已验比赛索引、4 场未出现在选用的名单页。欧联 146 场缺已验比赛索引。
最后一个 UTC 周训练截点在欧冠 588 场里有 469 场可知名单，欧联 4,512 场里有 4 场。
这 75 场均来自事后补录，因此只出现在「参考，偏乐观」表。

```bash
TZ=Asia/Shanghai PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src \
  python -m zucai.predict.goal_pricing.absence_replay --db /path/to/frozen/snapshot.db \
    --out /path/to/new-run --as-of 2026-12-03T14:02:48.093454+00:00 --reference
```

留出评估前先写入 `fixed-parameters.json` 及哈希。主逐场文件 `predictions.jsonl` 使用严格赛前口径。
显式开启 `--reference` 后，`reference-optimistic.jsonl` 单独记录「参考，偏乐观」的逐场结果。
`summary.json` 记录各组损失和样本数，`manifest.json` 记录输入哈希，`SHA256SUMS` 校验包内文件。
逐场结果使用 90 分钟加补时的赛果。留出窗按北京时间 2026-07-01 00:00 开始，拟合仍沿用 T142 的 UTC 截点，
评分区间按开球所在 UTC 周重抽样。严格表允许使用开球前采集的最后一页，日常预测通常更早。

技术行副本的重建脚本见包内 `reproduction/prepare_snapshot.py`。三个参数为 T142 原始快照、伤停原件目录、新的副本目录。
原件目录下把 ZIP 解压到 `originals/`，将 `c17262a0` 的 `state/audit/injuries_ingest_audit.csv` 保存为 `official-audit.csv`。
原有证据仍在 [更正前的只读存证](https://github.com/qw5563680/FOOTBALL/tree/9abcbded3e9c3ba436dd00deb01b70c1293db10e)。

## 本版核对

严格判定按 [#344 修订任务单](https://github.com/qw5563680/FOOTBALL/blob/d39d2c70f9694847df65d202adef524ae1beb7b2/docs/tasks/T148-goal-pricing-absence-count.md)。
模型、读数和汇总代码见 `713929966ced79b6ee1aa8d4ca12714fa96c6e59`。分别读取只含严格文件、再附上参考文件时，
严格表与全量严格口径的汇总完全相同。6,437 场严格预测均通过名单来源和开球时间核对，171 场至少一侧有赛前名单。
所有 6,437 场的 T142 基线比分矩阵、预期进球和四项概率与原产物逐字节一致。独立重算 200 场零差异，其中 4 场有实际赛前名单。
原 T142 结果见 [历史回放](https://github.com/qw5563680/FOOTBALL/tree/431327cf0b01235a01b7329211efa6d446e5b5aa)。

`archive.sha256` 核对压缩包，解压至新目录后运行 `sha256sum -c SHA256SUMS` 校验文件。
