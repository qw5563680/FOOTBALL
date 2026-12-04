# T145 联网查缺阵挪到出预测之前：当班查到的，当班日报就能看到

来源：所有者 2026-12-04 经讨论窗口转来的需求单，原话：«我想要今天把这个功能做好，然后把报告里面的数据重新跑一下»、«联网搜索的伤停数据不进模型吗»。
Claude 当天把方案用大白话发给所有者，所有者在 Claude 窗口回「开工」。属于新模型统一计划（`docs/tasks/PLAN-new-model.md`）「联网搜索」一节。

## 现状（main `0ace4f0`；第 375 班 = 运行 47285340805）

- **联网查缺阵排在出预测之后。** `.github/workflows/football-feeds.yml` 每日链路的先后是 `apis → sporttery → predict → web-research → scoreboard → digest`；
  `web-research` 作业写着 `needs: [predict]`，并且要求预测成功、发布确认之后才跑。
- **日报只展示出预测之前查到的。** `src/zucai/digest_absences.py` 的 `_web` 只取「开启时间 < 采集时间 < 该场预测截点」的联网记录（T112 第 9 条）。
  两条合在一起：每一班查到的记录都晚于当班截点，要到下一班日报才出现。第 375 班查了 6 场、全部成功，当班日报写的是「联网取得 0 场」。
- **以后模型也用不上最新的。** 新模型第二版（T143）要用联网查到的缺阵和首发，模型能用的信息必须在出预测之前就查到。按现在的先后，开赛前最后一班查到的内容没有任何一次预测用得上。
- **采集本身不需要预测结果。** `src/zucai/web_facts.py` 选场只读已核实的竞彩在售和身份快照（`select_candidates` 的说明：independently of forecasts）；
  作业里「Collect prematch absence and lineup facts」一步的参数只有归档、配置文件和运行号。
- **实测耗时。** 第 375 班 `web-research` 作业从 07:58:37Z 到 08:00:31Z，共 2 分钟：检出数据分支 45 秒、安装 23 秒、采集 39 秒（6 场）、发布 2 秒。
  上午的试跑（运行 47273522816）10 场，采集 38 秒。采集一步的上限是 9 分钟，批次自己的上限是 8 分钟。
- **不能和预测同时跑。** 预测作业的实验阶段要求远端数据分支头等于刚发布的正式提交（`scripts/publish-football-experiments.sh`）；
  预测作业跑着的时候别的作业往数据分支推送，当班实验线就不启动（T109 任务单「现状」一节写过）。
- **同一个作业里还有 T70 的旧联网研究线。** 它需要当班预测的运行号（`--forecast-run-id`），每日开关（仓库变量 `FOOTBALL_WEB_RESEARCH_ENABLED`）是关的。

## 范围

1. **把事实采集挪到 `sporttery` 之后、`predict` 之前，串行。** 在 `.github/workflows/football-feeds.yml` 里把「Collect prematch absence and lineup facts」、
   「Publish frozen facts evidence」和对应的产物上传挪进一个排在 `predict` 之前的作业（作业名由实现者定，下文叫「事实采集作业」）。
   每日链路改成 `apis → sporttery → 事实采集 → predict → web-research（只剩 T70）→ scoreboard → digest`。
2. **预测不看事实采集的结果。** `predict` 把事实采集作业加进 `needs`，只为排先后；`predict` 的运行条件不引用它的结果。
   事实采集成功、失败、超时、被跳过，预测都照常跑。事实采集在每日链路里保持 `continue-on-error`，它失败不把整班标成失败。
3. **什么时候跑。** 每日链路里：只在 `main`、定时班或 `operation=daily`、并且这一班会出预测时跑（`schedule-gate` 的提前班判断与 `predict` 相同）。
   不再要求「预测成功、发布确认」。竞彩同步失败时照样跑：选场只用归档里已核实的在售快照，和现在一样。
   实现约定：GitHub 默认在 `needs` 里的作业失败时跳过下游作业，条件里带状态函数才会照常判断。事实采集作业的条件照 `predict` 现在的写法以 `!cancelled()` 开头，
   不引用 `needs.sporttery.result`；`needs.apis.result != 'failure'` 这一条与 `predict` 保持一致。
4. **手动试跑不变。** `operation=web-research` 且 `options` 里 `mode: facts` 时仍只跑事实采集，仍受 `max_matches`（不超过 10）和 `facts_max_cost` 限制；
   不带 `mode` 时仍只跑 T70 那一步。手动试跑落在哪个作业由实现者定，对外的触发方法和产物位置不变。
5. **时间上限。** 采集一步的 9 分钟上限不变；事实采集作业总上限不超过 14 分钟。原 `web-research` 作业的上限按它剩下的步骤相应调小。
6. **T70 的旧联网研究线位置不动**，仍在预测之后，仍然关闭。事实采集不再和它共用一个作业，所以「T70 失败时另开一个工作区再采事实」那一段不再需要，
   事实采集直接从刚检出的数据分支开始。
7. **`scoreboard`、`digest` 的先后不变**：仍在预测和 T70 作业之后。它们的运行条件不因为事实采集的结果而改变。
8. **测试和文档同步。** `tests/test_t109_facts_workflow.py` 等钉住作业结构的测试跟着改；`README.md`、`docs/ARCHITECTURE.md`「T109 赛前联网事实」一节写明新的先后和原因；
   `docs/tasks/PLAN-new-model.md`「联网搜索」一节已由本任务单的 PR 补了一行，实现者不用再改。

## 不做

- 不改 `src/zucai/web_facts.py` 的选场、到期重查、花费规则，不改提示词；每班最多 20 场、每天上限 1 美元不动。
- 不改日报代码和展示规则（仍是「开启时间 < 采集时间 < 该场预测截点」）。挪位置之后当班记录自然早于当班截点，不需要改日报。
- 不让任何模型读联网记录。进模型是 T143 的事，前提是 T109 的第二组门槛过关。
- 不和预测并行；不新增班次；不加开赛前的小班（首发名单一般开赛前一小时才公布，三班都赶不上，这是另一个需求）。
- 不改质量报表：`web_facts_quality` 只评估已经开球的比赛，不受先后影响。
- 开发环境不发真实请求；测试只用离线样本。

## 验收标准

1. 离线（工作流结构）：每日链路里事实采集作业的 `needs` 含 `sporttery`，`predict` 的 `needs` 含事实采集作业；`predict` 的条件表达式里不出现事实采集作业的结果。
   把事实采集的结果分别设成成功、失败、跳过，其余条件满足时 `predict` 的条件都为真。
2. 离线：每日链路下事实采集的条件不再引用 `needs.predict`，也不引用 `needs.sporttery.result`；把 `sporttery` 的结果设成失败，其余条件满足时事实采集的条件为真；非 `main`、`operation` 不是 `daily` 的手动操作（`apis`、`predict`、`scoreboard`、`digest` 等）不触发事实采集。
3. 离线：手动 `operation=web-research`：`mode: facts` 只跑事实采集一步并带上 `--manual --max-matches --max-cost`；不带 `mode` 只跑 T70 一步。
4. 离线：事实采集一步的命令行参数与改动前相同（每日：`--archive`、`--config app/data/web_facts.json`、`--run-id`）；没有新记录时不发布。
5. 离线：`data/web_facts.json` 的开关设为关闭时，事实采集一步不发请求、不写文件（沿用 T109 的测试）。
6. 写给 Claude（合并后第一班正式运行，以正式产出为准）：
   - 事实采集作业在 `predict` 开始之前结束；记下它的用时。
   - `predict` 成功，模型数、各模型训练场数、预测与上一班口径一致；当班实验线照常生成。
   - 当班联网记录的采集时间都早于当班预测截点；当班日报「赛前缺阵一览」里出现当班运行号采到的联网行。当班没有到期要查的比赛时照实写，顺延到下一班核对。
   - 从整班开始到正式预测发布的用时，比前三班的中位数多出不超过 10 分钟。
   - 当天联网花费在每天上限以内。
7. 任何一条对不上 → 不发回执，Claude 在聊天窗口告诉所有者差在哪里；出问题只退回本单，先后恢复原样。

## 和其他任务单能不能同时做

改 `.github/workflows/football-feeds.yml`。#333（T140）、#334（T139）也改这个文件：**排在这两个合并之后开工**，从合并后的主干拉分支。
与 T146 不改同一批程序文件（T146 不碰工作流），可以同时做；两张都会改 `docs/ARCHITECTURE.md`，各改各的一节。与 T142、T138 互不影响。
