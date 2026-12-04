# T142 进球定价模型回放

代码提供按时间选参、留出评估和逐场冻结输出。合成样本只用于流程验收；正式效果与过关结论以固定归档的全量回放为准。

正式回放使用任务单指定的数据分支 `c3f58d00` 的静态 SQLite 副本。先确认主分支已包含 T126，再运行以下命令。

```bash
python -m zucai.predict.goal_pricing.replay --db <静态库> --out <新目录> --as-of <UTC截点>
```

选参和留出窗口按北京时间的比赛日期划分，每周训练截点按 UTC。程序先写入 `selection.json` 并计算 SHA256，再读取独立的留出窗口。`report.md` 列出四项成绩和门槛，`summary.json` 保存完整的分组结果。`manifest.json`、`SHA256SUMS` 和逐场预测可用于独立复核。正式回放产物发布后在此附归档位置、哈希和实跑耗时。

[T142 任务单](../../docs/tasks/T142-goal-pricing-model-v1-offline-replay.md) · [T126 PR](https://github.com/qw5563680/FOOTBALL/pull/330)
