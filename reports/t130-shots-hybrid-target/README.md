# T130 射正混合目标离线回放

使用已恢复比赛、赛果和 FD 技术行的 SQLite 静态副本。每次使用一个新目录。

```bash
python -m zucai.predict.experiments.shots_replay --db work/feeds.db \
  --since 2023-07-01 --as-of 2026-07-01 --out work/t130-replay
(cd work/t130-replay && sha256sum -c SHA256SUMS)
```

九个联赛沿用正式回测的逐周截点、训练来源和各赛季可用选参记录。2023/24 在现行参数文件没有当季选参窗口，
使用正式回测的 90 天、无平局校准预设。逐场文件记录采用的半衰期、校准和选参记录。每个截点从可用的两侧射正训练样本
求总进球与总射正之比。缺射正的训练比赛仍用实进球。候选是正式比分模型与折算目标模型的胜平负概率五五平均。

保守口径的假设最早可知时刻为开球后下一个周一 12:00 UTC。三小时对照的最早可知时刻为开球后三小时。
两个口径都以更晚的实际捕获或可用时刻为准，所以迟到的回填不会提前进入任何一次拟合。逐场的 `has_sot` 是对评估赛果的
回顾性覆盖统计，训练时已经可用的射正场数另写在 `training_shots`。`summary.json` 的统计使用同一批有双方模型概率和结算的比赛，
保留未配对数和原因。三项胜平负用 Log Loss、三类平方差求和 Brier 和首选命中率。UTC 周整块重抽样 2,000 次，种子 3301。

固定评估范围为 2023/24、2024/25 和 2025/26。保守口径只用前两季合计的每场 Log Loss 差区间检验改善，
要求 95% 上界小于 0，并检查九个联赛各自三季区间的下界，均不得大于 0。2025/26 单季结果用于对照已有研究，
三小时结果用于对照可知时间。报告中的 `insufficient_evidence` 表示范围、配对或区间证据不足以判断该门槛。

## 开发阶段的合成样本回放

```bash
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 PYTHONHASHSEED=0 python -m pytest -q \
  -o addopts= --basetemp /tmp/t130-smoke tests/test_t130_shots_replay.py
```

输出目录 `/tmp/t130-smoke/test_weekly_command_is_reprodu0/first/` 可重建本目录 SHA256 清单中的三份文件。
19 场评估比赛中 18 场有两种模型概率，1 场赛果在评估截至时不可知，15 场在归档里有双方射正。正式模型一侧逐场等于现有回测输出。
样本 `fd:synthetic-26` 在 2024-06-30 23:59:59.999999 UTC 截断，26 场入训，保守口径有 15 场射正，三小时口径有 20 场。
正式主／平／客为 `0.7371984 / 0.1175119 / 0.1452897`，保守候选为 `0.7038578 / 0.1255244 / 0.1706178`。
两次输出和输入库的字节一致性由测试核对。样本仅用来验收路径，门槛结论为 `insufficient_evidence`。

三季九联赛的正式离线验收由 Claude 在预定数据库副本上执行。逐场结果随验收归档至数据分支或 Release，
回执附输入哈希、输出清单、2025/26 研究方向对照，以及固定门槛的实际判定。
[任务单](../../docs/tasks/T130-shots-hybrid-target-offline-replay.md) · [原研究记录](https://github.com/qw5563680/FOOTBALL/blob/164ddf79e835b63ec94b82a009782b3d590f03a9/research/2026-12-02-accuracy/findings/research_stats-features.json)
