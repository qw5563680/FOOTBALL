## 回放资料与复算

保留 T142 的静态基线 `c3f58d000842114987f2f59fea5907d1a7fa2ecd`，基线库 SHA256 `e04a697b3cf0739b84780631a17130f3901c328825594da3d434417047eec40e`。
只把经哈希核验的 10 份欧冠／欧联伤停赛季页重放到副本，保留原抓取时间和未关联记录。技术指标、赛果、赛程、球队身份、赔率原表均使用原基线。
原件来自 [Actions 47342830163](https://github.com/qw5563680/FOOTBALL/actions/runs/47342830163) 与
[数据提交 c17262a0](https://github.com/qw5563680/FOOTBALL/commit/c17262a0ed1ad6d4834e8f0d66caa49fcc1468b8)。
[原件 Release](https://github.com/qw5563680/FOOTBALL/releases/tag/stats-raw-202612) 中
`stats-raw-47342830163-1.zip` 的 SHA256 为 `a419c0ee5d8962cac44192c4df66b39b7d0aacab73c73bfcbf748a0f63ac0001`。
追加名单的库副本 SHA256 为 `4832db312a84d0b35c1bb19d0569c28645d597de90941dadc61082c6006b69ad`。

| 赛事 | 原件球员行 | 库内新版本 | 安全关联球员行 | 关联比赛 | 留出至少一侧有名单 | 严格赛前 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 欧冠 | 7,396 | 6,646 | 4,310 | 485 | 65/85 | 0/85 |
| 欧联 | 7,462 | 6,379 | 218 | 18 | 10/156 | 0/156 |
| 合计 | 14,858 | 13,025 | 4,528 | 503 | 75/241 | 0/241 |

留出缺口按原样保留。欧冠 16 场缺已验比赛索引、4 场未出现在选用的名单页。欧联 146 场缺已验比赛索引。
最后一个 UTC 周训练截点在欧冠 588 场里有 469 场可知名单，欧联 4,512 场里有 4 场。
研究主表的这 75 场都用事后才采到的名单，无法证明其内容在赛前已知。

```bash
TZ=Asia/Shanghai PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=src \
  python -m zucai.predict.goal_pricing.absence_replay --db /path/to/frozen/snapshot.db \
    --out /path/to/new-run --as-of 2026-12-03T14:02:48.093454+00:00
```

输出 `selection.json` 与先于留出产生的校验码、逐场 `predictions.jsonl`、各组损失与样本数
`summary.json`、输入摘要 `manifest.json` 和 `SHA256SUMS`。逐场结果使用 90 分钟加补时赛果。
正式回放以北京时间 2026-07-01 00:00 切分，训练与评估的周折使用 UTC。严格表用开球前已有的真实名单和固定周拟合结果。

## 回放校验

逐场计算在 `5363db3f7d88a0f2d3781863d3ae2f450e87bac2` 的计算路径上完成。
`b045eca13a0e190e009ba5484136451f3f59ee86` 将统计区间按实际开球 UTC 周汇总。
冻结的选参文件和逐场预测原字节保留。完整运行耗时 42 分 58 秒。
现有 T142 对照取 [原回放证据](https://github.com/qw5563680/FOOTBALL/tree/431327cf0b01235a01b7329211efa6d446e5b5aa)。
6,437 场的 T142 比分矩阵、两队预期进球和四类概率序列化后逐字节相同，见包内
`reproduction/t142-parity.json`。200 场独立截点重算结果相同，进入训练的超时记录为 0。

包内 `reproduction/prepare_snapshot.py` 的三个参数为 T142 原始快照路径、伤停原件目录、待创建的副本目录。
原件目录下用 `originals/` 保存 ZIP 的解压内容。以 `c17262a0` 的
`state/audit/injuries_ingest_audit.csv` 保存为同目录 `official-audit.csv`。两次复建数据库和证据清单的字节完全一致。
`archive.sha256` 校验整个压缩包。解压至新目录后，`sha256sum -c SHA256SUMS` 校验每个文件。
