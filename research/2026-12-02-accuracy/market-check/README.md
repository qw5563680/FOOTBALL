# 胜平负、比分、半全场：模型与竞彩赔率逐项对照（2026-12-02）

所有者问「比分、半全场的概率有没有统计过」，讨论窗口为此补查。只读，没有改动任何数据。

- 样本：`scoreboard/scored.jsonl` 里 11-02 至 11-30 已完赛的正式模型预测，按 match_id 去重，共 308 场。
- 模型概率：对应批次 `forecast.json` 冻结的 `score_matrix`、`half_full_time`、`model_probabilities`。
- 竞彩概率：离线库 a95c8618 里 `odds` 表的 crs、hafu、ttg 三个玩法。每场取批次生成时间之前的最后一次快照，按 1/赔率归一。只作对照。
- 脚本：`load.py` 收集数据，`analyze.py` 算命中与校准，`why.py` 拆到逐个比分和总进球，`goals.py` 比较每场预期进球。各脚本的输出在同名 `*_output.txt`。
