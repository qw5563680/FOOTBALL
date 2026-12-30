# T269 新模型外面那一步：近况修正之后不再把差距多拉一遍（加一个开关，大考头一轮自己挑）

## 来源

- 小毛病清单 C141。Claude 12-29 一组一组查新模型外面那一步（近况、积分榜、两边的动力、缺阵）「学没学进去」，发现换一种学法这几样才显出用处；审查窗口拿另一套程序、19 个月 21,047 场老比赛复核，量出大头来自一处：出预测时把差距又拉开了一遍。12-30 Claude 读程序找到了原因（下面「现状」），审查窗口把拉开的大小从 0.9 到 1.5 试了 11 档，提了落法（加开关）和参考改法。两边的数在附一。
- **所有者 2026-12-31 00:38 点头了**（足球项目频道的卡片，点了允许）：「新模型里看球队最近踢得怎样那一层，算出来的数又被多放大了一遍，改成算出多大就用多大。写好、审过、每天的预测没变，就自己合。用不用，大考拿数据定。」
- 正式模型（现在每天报的 `t148-v1`）没有外面这一步，本单碰不到它。

**它帮我们比赔率多知道什么**：不给模型加新东西。近况、动力、缺阵这几样修正，现在是放大了四分之一再用的；改完，学出来多大就用多大。

## 大白话

1. **新模型算一场球分两步。** 里面一步：照两队长期的强弱，算出各自大概进几个球。它自己算出来的强弱差距偏小，所以另学了一个「拉开」的数（现在 1.25 上下）：把两队和联赛平均的差距放大四分之一。
2. **外面一步**：在里面那一步的数上，按近况、动力、缺阵再做修正。修正多大，是拿老比赛学出来的。
3. **毛病：学的时候和用的时候不是同一个式子。** 外面那一步学修正时，用的是里面「还没拉开」的数；到出预测时，却把「里面的数＋修正」整个再拉开 1.25 倍。修正是照「不拉」学出来的，学完差距已经合适了，再拉一遍就过头：强队被说得更强，大比分被说得更多。
4. **量出来差多少**（都是 2025-08 以前的老比赛，附一）。新模型有两个候选，大考从里面挑一个：
   - 候选 `t164-b`（现在后台陪跑的那个）：不拉这一遍，比分每场准 0.006 到 0.010，总进球准 0.006 上下；胜平负，Claude 的 14 周分不出好坏，审查窗口的 19 个月是准 0.002。平均主胜（每 100 场）：审查窗口 21,047 场，现在的做法报 44.7，不拉报 42.9，真的 42.9；Claude 的 14 周 3,898 场，现在报 44.3，不拉报 42.6，真的 43.6——场少，一边多报 0.7、一边少报 1.0，分不出哪边更近。
   - 候选 `t164-a`（底只用联赛水平和主场，强弱自己学）：吃亏更多。不拉这一遍，胜平负每场准 0.007 到 0.009，比分准 0.025 上下，总进球准 0.015；Claude 的 14 周里比分周周都是不拉更准，审查窗口的 19 个月里月月都是。这一处不改就去大考，等于没给它公平考。
5. **改法**：给候选加一个开关「近况修正之后还拉不拉开」。开着＝现在的做法；关掉＝修正之后的数原样拿去算比分。学修正的那一步不看这个开关，两边用同一套学出来的数。**大考挑参数的头一轮先定这个开关**（两个候选各定各的），后面挑近况、动力、缺阵，都在定下来的那一边挑。关掉没有明显更准，就保持开着。
6. **为什么做成开关，不直接改掉**：每天后台陪跑的 `t164-pre`，冻着的参数文件选的就是这个候选。直接改，它每天的数从合并那天起悄悄变了，版本名却没变。做成开关、默认开着，老参数文件照旧，一个数不变；新模型要不要关，由大考拿数据定。
7. **每天的预测一个数不变**：正式模型没有外面这一步；`t164-pre` 照旧当「开着」。
8. 外面那一步没学出修正的比赛（那一类比赛老比赛太少），照旧走里面那一步自己的算法，不动。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（Claude 拿附二的参考改法一张一张试过，主干 `b3e3e8c4`）：
   - 开着的 PR #497、#572、#578、#579、#580、#583、#585、#586、#589、#590，没有一张动本单这几个程序文件和测试文件（查的是各 PR 的文件清单）；`docs/ARCHITECTURE.md` 有八张也动（#572、#578、#579、#580、#583、#585、#586、#590），各在各的段落，本单只在讲 `t164_model.Trial` 配置的那一段加一句，谁后合并谁先把主干合进来。
   - **T268**（附二）改同四个文件：`t164_selection.py`、`t164_replay.py`、`t182_selection_audit.py`、`version_parameters.py`，都是挨着加行，两份参考改法叠着贴得上。本单排在 T268 合并以后开工，免得两边同时改。
   - **T263-1**（附一）撞四处：`t164_model.py` 第 70 行、`t164_replay.py` 第 404 行、`version_parameters.py` 第 84 行、`tests/test_t164_replay.py` 第 41 行，都是「候选多一个可有可无的字段」。谁后合并，谁先把主干合进来、两边都留。
   - T264、T259 的参考改法和本单叠得上；T260、T267、T216-2、T261-1 不动这几个文件。
2. **数法**：下面的「差」都是每场对数损失，前者减后者，负数是前者更准；方括号是 95% 范围，Claude 和审查窗口算法不一样，附一开头写着。「比分」是大考挑参数用的那个 31 档（`t164_replay.py` 第 491–495 行）。体检命令数的是「采回来 → 存进库 → 模型读到 → 用上」各多少；本单不动这四步，体检的数一个都不该变（验收乙第 5 条）。
3. **实现者拿不拿得到数据**：新测试都是现造的小样本和主干上已有的 `data/model/goal_pricing_t164-pre.json`。真库上的数由核对窗口核。

## 现状（主干 `b3e3e8c4`，行号用 `grep -n` 取的）

- 里面那一步的「拉开」：`model.py` 第 695 行 `_adjust_log_rates`（联赛平均 ＋ 拉开 ×（自己的数 − 联赛平均））；第 704 行 `_fit_score_shape` 拿里面那一步自己的数学出拉开多大；第 745 行 `score_matrix` 出比分表时先拉开。
- 外面那一步学修正：`t164_model.py` 第 554 行 `fit`（第 555 行按整个候选配置记学出来的结果），底取自 `t157_model.py` 第 69 行 `_current_baseline`（注释写明是「拉开以前」的数）；式子在 `t157_model.py` 第 258 行。
  - 候选 `t164-b`：截距、强弱的系数、缺阵加成都钉死 0（第 245 行），底的系数固定是 1，只学近况、动力、缺阵那几样。
  - 候选 `t164-a`：底只有联赛水平和主场（`t164_model.py` 第 566 行），强弱的系数自己学（`t157_model.py` 第 247、249 行）。
- 外面那一步出预测：`t164_model.py` 第 705–710 行，把「底＋修正」交给 `score_matrix`，`dispersion=self.baseline.dispersion`（第 708 行）——整个再拉开一遍。两个候选都走这一行。
- 外面那一步没学出修正时（`part is None`），走 `self.baseline.predict_score_matrix(row)`，是里面那一步自己的整条路，学和用是一致的。
- 挑参数：`t164_selection.py` 第 24 行 `AXES`，一轮定一样，头一轮现在是近况的算法；第 84 行并列时取排在前面的；比的是比分那一科。老口径（`t164-pre` 那一种）的选拔在 `t164_replay.py` 第 406 行另有一段固定值。
- 参数文件：`version_parameters.py` 第 87 行，候选的字段除了 `use_absence_counts` 以外必须正好是那一组。`data/model/goal_pricing_t164-pre.json` 选的是 `t164-b`，没有新开关。
- 冻着的老对照 `t157-b`：`t157_model.py` 第 560–566 行是同一种写法。它是大考里拿来对照的，本单不动。

## 范围

### 甲、候选多一个开关（`t164_model.py`）

1. `Trial` 加 `widen: bool = True`，放在 `use_absence_counts` 后面；不是布尔值就报「候选配置无效」。
2. 第 708 行：`widen` 为真照旧用 `self.baseline.dispersion`，为假用 `1.0`。别的一字不动：`rho`、`part is None` 那条路、输出里的字段都不变。
3. 学的那一步（`fit`，第 554–555 行）不看开关：开关真、假共用同一次学出来的系数，不多学一遍。（Claude 在本机看到候选 `t164-a` 学一遍要 40 到 181 秒，头一轮不该为这个开关多花这一份。）

### 乙、大考头一轮先定它（`t164_selection.py`、`t164_replay.py`）

1. `AXES` 最前面加 `("widen", (True, False))`。顺序是真在前：并列或者好不过容差（0.0005）就保持现在的做法。
2. 两个候选各定各的（`tune_trials` 本来就是这样）。
3. 老口径的选拔（`t164_replay.py` 第 406 行那一段）把 `widen` 固定成真，和 `personnel_mode` 固定成 `weighted` 一个办法。

### 丙、参数文件（`version_parameters.py`）

`selected_configuration` 里可以有 `widen`，必须是布尔值；没有就当真。主干上那份 `goal_pricing_t164-pre.json` 不改，照旧读得进。

### 丁、报告里有一行「用／不用」（`t182_selection_audit.py`）

对照表多一项「近况修正之后不再把差距拉开」：用＝开关为假，不用＝开关为真，别的都照选中的配置；`enabled` 是「选中的配置关没关」。两边共用同一次学出来的系数，不多准备一折。大考报告的「各项资料用／不用」那张表里自动多出这一行。

### 戊、文档

`docs/ARCHITECTURE.md` 讲 `t164_model.Trial` 配置的那一段（第 3712、3729 行一带）补一句这个开关：老参数文件没有、当真；新一次大考头一轮定。

## 不做

- **不加第三个候选，不改 `t164-a`、`t164-b` 的定义。** `VARIANTS`、`choose_candidate`、`exam_extras.py`、`t164_report.py` 第 104、366 行都不动。加候选要动这些只认两个名字的地方，还要把每一轮多走一遍。
- **不改学的那一步怎么学**（`t157_model.py` 的 `_fit_correction`、`_training_baseline`；`t164_model.py` 的 `fit` 只改「开关真假记成同一份」这一处）。另一种改法「底改用里面拉开以后的数，学和出预测都这样」量过，比本单的改法差：比分每场差 0.003 到 0.005，总进球差 0.003 上下，胜平负差 0.000 到 0.001（附一），所以不做。
- 不动里面那一步怎么学「拉开」（`model.py` 的 `_fit_score_shape`），不动里面那一步自己出预测的路（`predict_score_matrix`）；外面没学出修正的比赛照旧走它。
- **不动冻着的老对照 `t157-b`**（`t157_model.py` 第 566 行）。它是大考里拿来对照的，改了对照就不是原来那个了。
- 不试 1.0 以外的档，不分赛事各定一个。审查窗口都走过（附一第二节）：11 档里最低点就在 1.0；联赛、别的比赛各挑一个，比分只多准 0.0002，不值得。
- 不做「季初另学一套」那种学法（写单前量过的第三个候选）。
- 正式模型不动：不改 `daily.py`、`data/model/` 下任何文件。
- 不在挑参数那一段（2025-08 到 2026-06）和留出那一段（2026-07 起）上试任何东西；附一的数全部取自 2025-08 以前。
- 赔率不进模型；不发请求；不改数据库。

## 怎么交

- 分支 `codex/T269-outer-width`；PR 标题 `【AI交接】T269: 新模型近况修正之后不再把差距多拉一遍（开关，大考头一轮定）`。一个 PR。
- 所有者点过头了（见「来源」）。T268 12-31 02:01 已经合进主干，从最新的主干开（两张改同四个文件）。附二是参考改法（带测试），可以照搬，也可以写得更简单；验收照本单。
- T263-1 后合并的话，由它先把主干合进来；本单后合并，就由本单先合。两边的字段都留。
- 不动工作流文件，DeepSeek 能合。合并后派一班 `operation=predict`（正式预测、后台那份 `t164-pre` 都要和改前一样）。
- 能整张退：不写新文件、不改存档、不改参数文件。
- **要在大考试跑（T245）以前装好**，试跑和真跑中间不许变。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附二带的测试全过。老测试只许动两处：`tests/test_t164_replay.py`、`tests/test_t164_selection.py` 里那两个假的候选各加一个 `widen` 字段。要动别的，在 PR 里逐条说明为什么。
2. 下面几样各有测试：
   - 开关为假，换一个「拉开」不一样的里层，比分表一个数不变；开关为真，会变。两个候选都测。
   - 开关真、假共用同一次学的结果（`fit` 返回的是同一个东西）。
   - 选拔头一轮就是这个开关，头一轮四个候选（两个候选各真、假）；关掉明显更准就选关，一样准就保持开着；后面几轮都在定下来的那一边挑。
   - 主干那份 `goal_pricing_t164-pre.json` 不改就读得进，读出来开关是真；参数文件里写 `widen: false` 通得过；写成 0、字符串、空值报错。
   - 对照表里那一项：用是假、不用是真，两边共用一次学的结果。
   - 走真的那条选拔路（`freeze_then_replay`，不是直接调 `tune_trials`）：大考口径头一轮试真、假两档，老口径只试真。
   - 开关只管「拉开」：开关为假时换一个 `rho`，比分表照样会变。
   - 外面没学出修正的比赛（比如只有联赛老比赛时来一场欧冠），开关真、假出的一模一样。
3. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、整库（核对窗口合并前做，断网）

1. **正式预测**：最新那一批，改前改后逐字节一样；`t148-v1`、参数指纹 `e37857b8…` 不变。
2. **后台那份 `t164-pre`**：同一批，改前改后逐字节一样（开关默认真）。
3. **开关为假真的生效**：周次写死 2024-08-26（Claude 用的那一周，460 场；用手上的整库，写明是哪一份），拿试做脚本 `trial-scripts/T269/try_w.py` 在 PR 头上出两个候选各开着、关掉四份。判过不过只看两样：开着的两份和主干出的逐场一样；关掉以后，**两个候选的平均主胜都低下来**（Claude 这一周：`t164-b` 43.5 → 42.0，`t164-a` 43.1 → 41.7，真的主胜 42.6），没低算没过。比分那一科把四个平均损失贴出来（Claude 这一周：`t164-b` 2.9955 → 2.9885，`t164-a` 3.0189 → 2.9942），和这几个数差得多就查原因，**不拿它判过没过**：单看一周，比分那一科靠运气会反（Claude 的 14 周里 `t164-b` 有 3 周是反的；审查窗口满 100 场的 79 周里 17 周是反的），平均主胜则是 82 周周周都低下来。库不是同一份，逐场的数不要求和 Claude 的一样。
4. **用时**：同一折，头一轮多打两个候选的分，多用多久；贴数。Claude 在本机看到的：系数学好以后，同一折里多出一个候选的预测是 1 到 5 秒。
5. 体检命令（`python -m zucai.predict.goal_pricing.health_check`）改前改后输出一样。
6. 整套测试没过的 0。

### 丙、合并以后（Claude）

- 确认运行成功；正式模型的版本、参数指纹不变，该报的每场都报了，和上一班同场比没有因为这张单变的。回执。
- 大考报告出来以后：两个候选的开关各选了哪一边、头一轮四个数各多少、「用／不用」那一行差多少，讲给所有者。

## 以后要补

- **里面那个「拉开」的数本身偏大，本单没动。** 审查窗口查的（附一第二节）：它是在里面那一步见过赛果的比赛上学的，19 个月平均 1.257；换成没见过赛果的底去学，只有 1.113。这也是上面那「另一种改法」更差的原因。本单只去掉外面多拉的那一遍；里面这个数要不要单修，等 T268 装上以后量了再问。
- **五大联赛的主胜还是猜高一截**，是里面那一步带来的（审查窗口那 21,047 场里的五大 2,652 场：里面那一步自己报 45.1，`t164-b` 现在报 45.2，关掉开关报 43.5，真的 41.5）。和上一条是同一件事，一起量。五大的胜平负，关掉开关看不出变差，也看不出变好（附一）。
- **T263-1 的五样**（场上那些人的分、替补席和红牌、阵型、录像裁判、缺的人平时踢多少）都是在现在的做法下量的。本单装上以后，五样都要在新做法下重看一遍，再定各自的写法；审查窗口在量「关掉开关以后各值多少」，数出来补进 T263-1 的单子。
- 新模型后台那份（`t164-pre`）一直是「开着」的老做法，它的数不代表大考以后的新模型。
- 数据补齐以后（队名大单、各国联赛比分、接口写错的名单）不用另量：开关由大考自己挑。

## 附一：写单时量过的（全部断网，只用 2025-08 以前的比赛）

数法都一样：每场对数损失的差，前者减后者，负数＝前者更准。三科是胜平负、比分 31 档、总进球 8 档。方括号是 95% 范围：Claude 的是按周整块重抽样 2,000 次；审查窗口的是把每场的差按周归堆、算标准误再乘 1.96（不是重抽样）。

### 一、Claude 的 14 个老周次（真程序，3,898 场）

**怎么量的**：和 T268 附一最后一张表同一套——同一份带技术数据的旧库（任务单窗口机器上 12-13 还原的那一份，6,150,815,744 字节，数据到 12 月上旬）、同 14 个周一（2024-08-26、2024-09-23、2024-10-28、2024-12-02、2024-12-16、2025-01-06、2025-01-13、2025-02-03、2025-02-24、2025-03-31、2025-04-21、2025-05-12、2025-06-16、2025-07-07）、照大考那样一周一折。长期实力用 T268 的三样（0.5／0.1／0.1），两个候选都用挑参数的起点；「全开」是近况两种都看、对手修正开、动力开到 3 档。程序是量的时候的草稿（主干加 T268 的参考改法，再手改出预测那一行），**不要照它写**；它和本单参考改法出的数对过，见第三节。

- 「现在」＝主干的做法（修正之后再拉开一遍）。
- 「关掉」＝本单开关为假：修正之后的数原样拿去算比分。
- 「另一种改法」＝底改用里面拉开以后的数，学和出预测都这样，上面不再拉。只对 `t164-b` 做了。

**全部：3,898 场，14 周**

| 谁减谁 | 胜平负 | 比分 | 总进球 | 比分变准的周 |
| --- | --- | --- | --- | --- |
| b 关掉 减 b 现在 | +0.0006 [−0.0014, +0.0026] | −0.0061 [−0.0099, −0.0024] | −0.0056 [−0.0088, −0.0028] | 11/14 |
| b 关掉（全开） 减 b 现在（全开） | −0.0006 [−0.0027, +0.0015] | −0.0084 [−0.0125, −0.0045] | −0.0065 [−0.0100, −0.0033] | 11/14 |
| a 关掉 减 a 现在 | −0.0069 [−0.0099, −0.0040] | −0.0253 [−0.0313, −0.0207] | −0.0154 [−0.0206, −0.0118] | 14/14 |
| a 关掉（全开） 减 a 现在（全开） | −0.0066 [−0.0094, −0.0037] | −0.0242 [−0.0296, −0.0201] | −0.0146 [−0.0195, −0.0111] | 14/14 |
| 另一种改法 减 b 关掉 | +0.0004 [−0.0008, +0.0016] | +0.0032 [+0.0006, +0.0059] | +0.0029 [+0.0006, +0.0053] | 4/14 |
| 另一种改法（全开） 减 b 关掉（全开） | +0.0012 [+0.0003, +0.0021] | +0.0038 [+0.0021, +0.0053] | +0.0024 [+0.0009, +0.0041] | 2/14 |
| a 关掉 减 b 关掉 | +0.0009 [−0.0012, +0.0033] | +0.0059 [+0.0023, +0.0102] | +0.0052 [+0.0020, +0.0085] | 2/14 |
| a 关掉（全开） 减 b 关掉（全开） | +0.0015 [−0.0008, +0.0038] | +0.0066 [+0.0028, +0.0111] | +0.0056 [+0.0019, +0.0094] | 3/14 |
| b 关掉 减 里面那一步 | −0.0025 [−0.0042, −0.0009] | −0.0058 [−0.0093, −0.0026] | −0.0037 [−0.0067, −0.0004] | 11/14 |
| a 关掉 减 里面那一步 | −0.0016 [−0.0040, +0.0011] | +0.0001 [−0.0049, +0.0058] | +0.0015 [−0.0033, +0.0068] | 8/14 |

平均主胜（百分点）：里面那一步 44.2、b 现在 44.3、b 关掉 42.6、a 现在 44.1、a 关掉 42.5、另一种改法 44.2；真的 43.6。

**五大联赛：626 场，12 周**

| 谁减谁 | 胜平负 | 比分 | 总进球 | 比分变准的周 |
| --- | --- | --- | --- | --- |
| b 关掉 减 b 现在 | +0.0035 [−0.0042, +0.0109] | −0.0106 [−0.0260, +0.0043] | −0.0088 [−0.0190, +0.0007] | 6/12 |
| b 关掉（全开） 减 b 现在（全开） | +0.0015 [−0.0065, +0.0095] | −0.0132 [−0.0295, +0.0026] | −0.0092 [−0.0201, +0.0011] | 7/12 |
| a 关掉 减 a 现在 | −0.0004 [−0.0088, +0.0080] | −0.0191 [−0.0358, −0.0027] | −0.0116 [−0.0229, −0.0012] | 9/12 |
| a 关掉（全开） 减 a 现在（全开） | −0.0003 [−0.0088, +0.0080] | −0.0176 [−0.0344, −0.0011] | −0.0103 [−0.0217, +0.0001] | 9/12 |
| 另一种改法 减 b 关掉 | +0.0024 [−0.0019, +0.0065] | +0.0064 [−0.0009, +0.0135] | +0.0008 [−0.0037, +0.0059] | 2/12 |
| 另一种改法（全开） 减 b 关掉（全开） | +0.0018 [−0.0017, +0.0054] | +0.0056 [+0.0010, +0.0099] | +0.0001 [−0.0021, +0.0023] | 2/12 |
| a 关掉 减 b 关掉 | −0.0019 [−0.0057, +0.0019] | +0.0012 [−0.0042, +0.0057] | +0.0008 [−0.0032, +0.0049] | 4/12 |
| a 关掉（全开） 减 b 关掉（全开） | −0.0014 [−0.0037, +0.0009] | +0.0018 [−0.0018, +0.0052] | +0.0015 [−0.0017, +0.0048] | 4/12 |
| b 关掉 减 里面那一步 | −0.0097 [−0.0153, −0.0046] | −0.0104 [−0.0175, −0.0040] | +0.0014 [−0.0037, +0.0063] | 9/12 |
| a 关掉 减 里面那一步 | −0.0116 [−0.0173, −0.0067] | −0.0092 [−0.0185, −0.0006] | +0.0022 [−0.0058, +0.0104] | 7/12 |

平均主胜（百分点）：里面那一步 44.8、b 现在 44.9、b 关掉 43.3、a 现在 44.8、a 关掉 43.2、另一种改法 44.9；真的 42.5。

表里 a、b 就是 `t164-a`、`t164-b`。

读法：

- `t164-b` 关掉：比分、总进球都变准，范围不跨 0；胜平负分不出好坏。全开以后一样。
- `t164-a` 关掉：三科都变准，14 周里周周比分都更准；比分上的幅度是 `t164-b` 的三到四倍。
- 「另一种改法」比「关掉」差：比分、总进球的范围都不跨 0；胜平负在全开的时候也差。所以不做。
- `t164-b` 关掉以后三科都比「里面那一步」准：外面这几样修正是有用的，以前是被多拉的那一遍盖住了。`t164-a` 关掉以后只和里面那一步打平，比 `t164-b` 关掉差（比分每场 0.006）；两个候选谁好，由大考定。
- 平均主胜：这 14 周现在的做法多报 0.7，关掉少报 1.0，分不出哪边更近（审查窗口算的：3,898 场的平均主胜，正常晃动就有 0.8）；它的 19 个月是关掉正好对上（第二节）。
- 五大联赛只有 626 场：`t164-b` 关掉，三科的范围都跨 0，看不出好坏；`t164-a` 关掉，比分变准（范围不跨 0），总进球多半也是。

里面那一步学出来的「拉开」，这 14 周在 1.242 到 1.253 之间。「比分变准的周」那一列数的是比分那一科每周的平均差小于 0 的周数；五大联赛有 2 周没有比赛。

### 二、审查窗口的 19 个月（另一套程序，21,047 场；数是它的，Claude 没重算）

2024-01 到 2025-07，每月 1 号重学一遍底数，T268 的三样、730 天、近况这几样全带上；库是它那边赛果到 12-23、技术数据到 12-27 的一份。它的四份脚本（`asof.py`、`base_q268.py`、`stack6.py`、`six_sum.py`）原样放在试做脚本分支 `trial-scripts/T269/review-window/`。

| 谁减谁 | 全部 21,047 场（胜平负／比分／总进球） | 五大联赛 2,652 场 |
| --- | --- | --- |
| `t164-b` 关掉 减 现在 | −0.0024 [−0.0039, −0.0010]／−0.0099 [−0.0122, −0.0076]／−0.0067 | −0.0024 [−0.0067, +0.0019]／−0.0138 [−0.0209, −0.0066]／−0.0073 [−0.0117, −0.0029] |
| `t164-a` 关掉 减 现在 | −0.0091 [−0.0110, −0.0072]／−0.0264 [−0.0300, −0.0228]／−0.0150 | −0.0046 [−0.0092, −0.0001]／−0.0183／−0.0084 |
| 另一种改法 减 `t164-b` 关掉 | +0.0014 [+0.0004, +0.0024]／+0.0047 [+0.0033, +0.0060]／+0.0026 | +0.0018 [−0.0000, +0.0036]／+0.0050／+0.0008 |
| `t164-a` 关掉 减 `t164-b` 关掉 | +0.0009 [−0.0002, +0.0020]／+0.0063／+0.0053 | −0.0010 [−0.0019, −0.0002]／+0.0008／+0.0006 |

- `t164-a` 关掉以后变准的月份：胜平负 18 个、比分 19 个、总进球 19 个（一共 19 个月）。
- 平均主胜（每 100 场）：`t164-b` 现在 44.7，关掉 42.9，真的 42.9。五大联赛：现在 45.2，关掉 43.5，真的 41.5，里面那一步自己报 45.1。
- 五大联赛的胜平负按联赛看（关掉 减 现在）：德甲 −0.0148、法甲 −0.0068、英超 +0.0013、意甲 +0.0019、西甲 +0.0031，每一个的范围都跨 0。
- 把拉开的大小从 0.9 到 1.5 试了 11 档，贴出来的是 0.9 到 1.3 这 9 档（比分那一科，和 1.0 比，万分之一，正数＝更差）：

  | 档 | 0.9 | 0.95 | 1.0 | 1.05 | 1.1 | 1.15 | 1.2 | 1.25 | 1.3 |
  | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
  | 全部 | +21 | +7 | 0 | +2 | +12 | +30 | +57 | +93 | +138 |
  | 联赛 | +10 | +2 | 0 | +5 | +18 | +38 | +66 | +101 | +144 |
  | 五大联赛 | +17 | +4 | 0 | +6 | +21 | +47 | +82 | +128 | +185 |
  | 不是联赛的 | +46 | +18 | 0 | −7 | −3 | +11 | +38 | +75 | +125 |

  联赛取 1.0、别的取 1.05，逐月挑着用，比分只多准 0.0002 [−0.0004, +0.0001]，不值得分开。
- 头一轮先定开关为什么要紧：近况这几样「全带上」比「不带」，在现在的做法下只值 −0.0016／+0.0018，关掉以后值 −0.0057／−0.0074（它给的两个数，照它一贯的顺序是胜平负、比分）。先挑近况再定开关，会挑歪。
- 另一种改法为什么差：里面那个「拉开」是在它见过赛果的比赛上学的，19 个月平均 1.257；换成没见过赛果的底去学，只有 1.113。

### 三、参考改法和草稿对过（Claude）

第一节的数是在草稿上量的，不是在附二的参考改法上。所以另做了一遍对数：拿「主干 `b3e3e8c4` ＋ T268 附二 ＋ 本单附二」这棵树，用试做脚本 `try_w.py`（开关是程序里真的那个），走 2024-08-26 那一周 460 场。

- 两个候选开着的、关掉的，各带一份全开的，一共 8 份；每一份的三样概率、比分损失、总进球损失，和草稿在同一周出的逐场比，**最多差 0**（一个数都不差）。里面那一步也是 0。
- 开着的那四份（两个候选，各带一份全开的），再和「主干 `b3e3e8c4` ＋ T268 附二」——没装本单改法——那棵树出的逐场比，也是**最多差 0**：开关默认开着，一个数不变。
- 这一周：`t164-b` 开着平均主胜 43.5、关掉 42.0（真的 42.6），比分损失 2.9955 → 2.9885；`t164-a` 开着 43.1、关掉 41.7，比分损失 3.0189 → 2.9942。
- 开关真、假共用一次学的结果：`t164-a` 开着那份用了 182 秒（里面是学的时间），关掉那份 0.3 秒。
- 候选 `t164-a` 学一遍：头一周 181 秒，后面 13 周 40 到 56 秒；全开的 53 到 70 秒。系数学好以后，同一折里多出一份预测 1 到 5 秒。

### 四、没试过的

- 整套 `pytest -q` 没在参考改法上跑完；跑过的是直接用到这几个文件的 24 个测试文件（326 条里过了 315 条；没过的 11 条在没改过的主干上同样不过，见附二）。
- 没在整库上出过每天那两份预测的「改前改后逐字节比」（验收乙第 1、2 条），那是核对窗口的事。
- 没量过大考头一轮多花多少机器时间（验收乙第 4 条）。
- 挑参数那一段和留出那一段一场没碰。

## 附二：参考改法（审查窗口写的 168 行，Claude 加了三处，审查窗口又补了三样测试；主干 `b3e3e8c4` 上贴得上）

- 审查窗口的 168 行（SHA-256 `c881500733e8bdb4183c44783baef45e1d9ad28a2333b0f09321b8f3f62963da`）：开关、出预测那一行、选拔头一轮、老口径固定成真、参数文件、`tests/test_t269_width.py` 头两条测试、两个老测试各加一个字段。
- Claude 加的三处：`t182_selection_audit.py` 对照表那一项；`fit` 里「开关真假记成同一份」那一行；`tests/test_t269_width.py` 后两条测试（对照表那一项；开关关掉以后换一个「拉开」不一样的里层比分表不变、开着会变，两个候选都测，顺带验开关真假共用一次学的结果）。
- 审查窗口又补的三样测试（86 行，SHA-256 `aef57feff5895ae1a0dc2376b7761600d70883a544b78399340af68b186c36e1`，只动 `tests/test_t269_width.py`）：走真的 `freeze_then_replay`，大考口径头一轮试真、假两档，老口径只试真；开关为假时换一个 `rho` 比分表照样变；外面没学出修正的比赛开关真假出的一样。它拿前一版故意改坏 19 处，拦住 14 处；没拦住的里面有一处会让本单白做（把大考口径也固定成「开着」，测试照样全过），补完这三样就拦得住。这三样只动测试文件，程序那几个文件和 Claude 对数时用的（附一第三节）一字不差。
- 整份 315 行，SHA-256 `f1d27a45813a96f27cd3899e8b5b6aaf768671409b4ccf6c9f09b21dd8513e9d`（把下面代码块里的内容原样存成文件、末尾带一个换行，算出来就是这个数）。8 个文件，加 188 行、减 9 行。`docs/ARCHITECTURE.md` 那一句没带，要自己写。
- Claude 在本机试过的（断网，主干 `b3e3e8c4` 的整树副本）：`ruff check src tests`、`ruff format --check src tests` 都过；直接用到这几个文件的 24 个测试文件 326 条，过 315 条，没过的 11 条（`tests/test_t151_absences.py` 2 条、`tests/test_t203_kickoff.py` 9 条）在没改过的主干上同样不过，是本机不让测试里 `git commit`，和本单没关系。整套 `pytest -q` 没跑完过。
- 可以照搬，也可以写得更简单；验收照本单，不照这份改法。

```diff
diff --git a/src/zucai/predict/goal_pricing/t164_model.py b/src/zucai/predict/goal_pricing/t164_model.py
index c9fb1fa..4c570f3 100644
--- a/src/zucai/predict/goal_pricing/t164_model.py
+++ b/src/zucai/predict/goal_pricing/t164_model.py
@@ -70,6 +70,8 @@ class Trial:
     player_half_life_days: int = 180
     # Pre-T150 frozen configurations have no switch and retain their original design.
     use_absence_counts: bool = True
+    # Pre-T269 configurations have no switch either. They widened every gap a second time.
+    widen: bool = True
 
     def __post_init__(self):
         if (
@@ -82,6 +84,7 @@ class Trial:
             or self.form_mode not in FORM_MODES
             or self.personnel_mode not in PERSONNEL_MODES
             or type(self.use_absence_counts) is not bool
+            or type(self.widen) is not bool
             or (self.use_absence_counts and self.personnel_mode == "expected")
             or (not self.use_absence_counts and self.personnel_mode == "count")
             or type(self.regularization) not in (int, float)
@@ -552,6 +555,8 @@ class CandidateFold(FormCandidateFold):
         )
 
     def fit(self, trial):
+        # The switch only changes how fitted rates are priced. Both settings share one fit.
+        trial = replace(trial, widen=True)
         if trial not in self._fit:
             form, shortages, league, references = self._training_form(trial)
             features = np.column_stack(
@@ -705,7 +710,8 @@ class CandidateFold(FormCandidateFold):
                 matrix = score_matrix(
                     *rates,
                     league_mean=np.exp(level),
-                    dispersion=self.baseline.dispersion,
+                    # The recent-form layer has already set the gap between the two teams.
+                    dispersion=self.baseline.dispersion if trial.widen else 1.0,
                     rho=self.baseline.rho,
                 )
             yield matrix, domestic, entry, part
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 54e08a2..0990690 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -404,13 +404,8 @@ def freeze_then_replay(
         lambda subset: replay.score_base(folds, subset), **base_options
     )
     # Earlier replay profiles have no position evidence. Preserve their frozen design.
-    axes = (
-        AXES
-        if full
-        else tuple(
-            (key, ("weighted",) if key == "personnel_mode" else choices) for key, choices in AXES
-        )
-    )
+    fixed = {} if full else {"personnel_mode": ("weighted",), "widen": (True,)}
+    axes = tuple((key, fixed.get(key, choices)) for key, choices in AXES)
     selected, losses, rounds = tune_trials(
         replay.trial_type,
         lambda subset: replay.score_candidates(folds, parameters, subset),
diff --git a/src/zucai/predict/goal_pricing/t164_selection.py b/src/zucai/predict/goal_pricing/t164_selection.py
index b29609d..ed6fc5c 100644
--- a/src/zucai/predict/goal_pricing/t164_selection.py
+++ b/src/zucai/predict/goal_pricing/t164_selection.py
@@ -22,6 +22,8 @@ FULL_BASE_COORDINATES = (
 # Each coordinate is evaluated on the same selection matches and frozen once.
 # The owner fixes the mode before form, motivation and player tuning begin.
 AXES = (
+    # First, so that every later choice is made at the width it will be used with.
+    ("widen", (True, False)),
     ("form_mode", ("goals", "earned", "both")),
     ("shrinkage", (10, 6, 3)),
     ("opponent_adjusted", (False, True)),
diff --git a/src/zucai/predict/goal_pricing/t182_selection_audit.py b/src/zucai/predict/goal_pricing/t182_selection_audit.py
index e5cf2ec..1504bde 100644
--- a/src/zucai/predict/goal_pricing/t182_selection_audit.py
+++ b/src/zucai/predict/goal_pricing/t182_selection_audit.py
@@ -22,6 +22,7 @@ _MISSING_EVIDENCE = {
     "standings": "缺当时的积分形势或已登记的赛制分区",
     "cup_status": "缺当时可核实的欧战或杯赛进度",
     "opponent_adjusted": "缺可以用于修正的同级别近况",
+    "outer_width": "这一场没有走近况修正那一层",
     "neutral_venue": "缺这批比赛适用的已批准中立场条目",
     "strict_training_absence": "缺可知时间早于训练截点的补录伤停名单",
     "strict_training_weighted_absence": "缺可知时间早于训练截点的补录伤停名单",
@@ -91,6 +92,12 @@ def comparison_plan(parameters, trial, base_trials, *, neutral_empty):
         replace(chosen, trial=replace(trial, opponent_adjusted=False)),
         trial.opponent_adjusted,
     )
+    result["outer_width"] = Comparison(
+        "近况修正之后不再把差距拉开",
+        replace(chosen, trial=replace(trial, widen=False)),
+        replace(chosen, trial=replace(trial, widen=True)),
+        not trial.widen,
+    )
     neutral_control = chosen if neutral_empty else replace(chosen, use_neutral_venues=False)
     result["neutral_venue"] = Comparison("中立场", chosen, neutral_control, not neutral_empty)
     count_only = trial.personnel_mode == "count"
@@ -188,6 +195,8 @@ def _availability(target, inputs, training, neutral_venues):
             for side in SIDES
             for window in inputs["form"][side]["windows"].values()
         ),
+        # Both arms share one fit. Matches without a fitted correction come out identical.
+        "outer_width": True,
         "neutral_venue": neutral_venues.classify(target) is not None,
         "strict_training_absence": backfilled_training,
         "strict_training_weighted_absence": backfilled_training,
diff --git a/src/zucai/predict/goal_pricing/version_parameters.py b/src/zucai/predict/goal_pricing/version_parameters.py
index 8731a8c..a0627f6 100644
--- a/src/zucai/predict/goal_pricing/version_parameters.py
+++ b/src/zucai/predict/goal_pricing/version_parameters.py
@@ -84,7 +84,8 @@ def validate_version_parameters(document, expected_version=None):
         or VERSION.fullmatch(document["model_version"]) is None
         or (expected_version is not None and document["model_version"] != expected_version)
         or not isinstance(trial, dict)
-        or trial.keys() - {"use_absence_counts"} != TRIAL_FIELDS
+        or trial.keys() - {"use_absence_counts", "widen"} != TRIAL_FIELDS
+        or type(trial.get("widen", True)) is not bool
         or (
             "use_absence_counts" in trial
             and (
diff --git a/tests/test_t164_replay.py b/tests/test_t164_replay.py
index f254a14..7580d4e 100644
--- a/tests/test_t164_replay.py
+++ b/tests/test_t164_replay.py
@@ -41,6 +41,7 @@ class Trial:
     player_shrinkage_matches: int
     player_half_life_days: int
     use_absence_counts: bool = True
+    widen: bool = True
 
 
 def _fixture(mid, kickoff):
diff --git a/tests/test_t164_selection.py b/tests/test_t164_selection.py
index 6fe2fec..0c25b90 100644
--- a/tests/test_t164_selection.py
+++ b/tests/test_t164_selection.py
@@ -26,6 +26,7 @@ class Trial:
     player_shrinkage_matches: int
     player_half_life_days: int
     use_absence_counts: bool = True
+    widen: bool = True
 
 
 def test_fixed_sections_do_not_reuse_selection_rows():
diff --git a/tests/test_t269_width.py b/tests/test_t269_width.py
new file mode 100644
index 0000000..41caa2f
--- /dev/null
+++ b/tests/test_t269_width.py
@@ -0,0 +1,164 @@
+"""T269: the recent-form layer already sets the gap. The selection may keep it as it is."""
+
+import json
+from dataclasses import asdict, replace
+from datetime import UTC, datetime, timedelta
+from pathlib import Path
+
+import pytest
+
+from test_t157_model import _row
+from test_t164_model import Corpus, Personnel
+from zucai.predict.goal_pricing.absence_replay import BASELINE
+from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
+from zucai.predict.goal_pricing.model import (
+    FULL_METRIC_PROFILE,
+    LEGACY_METRIC_PROFILE,
+    fit,
+)
+from zucai.predict.goal_pricing.selection import select_parameters
+from zucai.predict.goal_pricing.t164_model import VARIANTS, CandidateFold, Trial
+from zucai.predict.goal_pricing.t164_replay import freeze_then_replay
+from zucai.predict.goal_pricing.t164_selection import (
+    AXES,
+    FULL_BASE_COORDINATES,
+    choose_candidate,
+    tune_trials,
+)
+from zucai.predict.goal_pricing.t182_selection_audit import comparison_plan
+from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory
+from zucai.predict.goal_pricing.version_parameters import validate_version_parameters
+
+FROZEN = Path("data/model/goal_pricing_t164-pre.json")
+
+
+def test_width_is_settled_before_every_other_choice():
+    assert AXES[0] == ("widen", (True, False))
+    asked = []
+
+    def score(trials):
+        asked.append(trials)
+        # Every other choice helps only at the plain width, as it did on old matches.
+        return [
+            3
+            - 0.007 * (not t.widen)
+            - 0.003 * (t.form_mode == "both" and not t.widen)
+            - 0.001 * (t.variant == "t164-b")
+            for t in trials
+        ]
+
+    chosen, losses, rounds = tune_trials(Trial, score)
+    assert {(t.variant, t.widen) for t in asked[0]} == {
+        (name, widen) for name in ("t164-a", "t164-b") for widen in (True, False)
+    }
+    assert all(not t.widen and t.form_mode == "both" for t in chosen.values())
+    assert choose_candidate(chosen, losses) == "t164-b"
+    assert [r["trials"][0]["config"]["widen"] for r in rounds if r["coordinate"] == "widen"] == [
+        True,
+        True,
+    ]
+    # Nothing gained: the present way stays.
+    chosen, _, _ = tune_trials(Trial, lambda trials: [3.0] * len(trials))
+    assert all(t.widen for t in chosen.values())
+
+
+@pytest.mark.parametrize(
+    ("profile", "tried"), [(FULL_METRIC_PROFILE, [True, False]), (LEGACY_METRIC_PROFILE, [True])]
+)
+def test_the_real_selection_tries_both_settings_and_old_profiles_only_the_present(
+    tmp_path, profile, tried
+):
+    class Replay:
+        trial_type = Trial
+        metric_profile = profile
+
+        def prepare_technical(self):
+            return {}
+
+        def fixtures(self, start, end):
+            return [dict(match_id="one", kickoff_utc=start + timedelta(days=1))]
+
+        def score_base(self, folds, candidates):
+            return [3.0] * len(candidates)
+
+        def score_candidates(self, folds, parameters, candidates):
+            return [3.0 - 0.007 * (not t.widen) for t in candidates]
+
+    end = datetime(2026, 12, 6, tzinfo=UTC)
+    selected, _, _ = freeze_then_replay(Replay(), tmp_path, end, select_only=True)
+    first = selected["candidate_rounds"][:2]
+    assert [r["coordinate"] for r in first] == ["widen", "widen"]
+    assert all([t["config"]["widen"] for t in r["trials"]] == tried for r in first)
+    assert {c["widen"] for c in selected["candidates"].values()} == {tried[-1]}
+
+
+def test_files_frozen_before_the_switch_keep_the_present_way():
+    document = json.loads(FROZEN.read_text(encoding="utf-8"))
+    trial = Trial(**document["selected_configuration"])
+    assert trial.widen is True and "widen" not in document["selected_configuration"]
+    validate_version_parameters(document)
+    chosen = {**document["selected_configuration"], "widen": False}
+    validate_version_parameters({**document, "selected_configuration": chosen})
+    for wrong in (0, "false", None):
+        with pytest.raises(ValueError):
+            validate_version_parameters(
+                {**document, "selected_configuration": {**chosen, "widen": wrong}}
+            )
+        with pytest.raises(ValueError):
+            replace(trial, widen=wrong)
+    assert asdict(replace(trial, widen=False))["widen"] is False
+
+
+def test_the_selection_audit_shows_the_switch_both_ways_on_one_fit():
+    parameters, history = select_parameters(
+        lambda candidates: [p.half_life_days for p in candidates],
+        coordinates=FULL_BASE_COORDINATES,
+    )
+    for widen in (True, False):
+        trial = Trial("t164-b", 10, True, 3, "both", "lineup", 10, widen=widen)
+        pair = comparison_plan(parameters, trial, history, neutral_empty=True)["outer_width"]
+        assert (pair.use.trial.widen, pair.without.trial.widen) == (False, True)
+        assert pair.enabled is (not widen)
+        assert pair.use.fit_key() == pair.without.fit_key()
+        assert replace(pair.use.trial, widen=True) == replace(pair.without.trial, widen=True)
+
+
+@pytest.mark.parametrize("variant", VARIANTS)
+def test_switched_off_the_fitted_rates_are_priced_as_they_are(variant):
+    past = [_row(i) for i in range(24)]
+    target = _row(25)
+    cutoff = target["kickoff_utc"] - timedelta(hours=5)
+    history = TechnicalFormHistory(past, Corpus())
+    baseline = fit(past, cutoff, BASELINE)
+    trial = Trial(variant, 6, False, 0, "goals", "lineup", 3)
+
+    def folded(model):
+        return CandidateFold(
+            past,
+            model,
+            cutoff,
+            MotivationSchedule([], {}),
+            {},
+            technical=history,
+            personnel=Personnel(),
+        )
+
+    def price(model, widen, match=target):
+        return folded(model).predict(replace(trial, widen=widen), [match])[0]
+
+    wider = replace(baseline, dispersion=baseline.dispersion * 1.5)
+    kept, plain = price(baseline, True), price(baseline, False)
+    # One fit serves both. Only the last step differs.
+    assert kept["t164_fit"] == plain["t164_fit"] and plain["t164_fit"]["form_ratios"]
+    fold = folded(baseline)
+    assert fold.fit(replace(trial, widen=False)) is fold.fit(trial)
+    assert kept["score_matrix"] != plain["score_matrix"]
+    assert price(wider, True)["score_matrix"] != kept["score_matrix"]
+    assert price(wider, False)["score_matrix"] == plain["score_matrix"]
+    # The low-score adjustment is not part of the switch.
+    lower = replace(baseline, rho=baseline.rho - 0.05)
+    assert price(lower, False)["score_matrix"] != plain["score_matrix"]
+    # No cup match to learn from: the inner layer answers alone, whatever the switch says.
+    cup = dict(target, league="欧冠")
+    alone = [price(baseline, widen, cup) for widen in (True, False)]
+    assert alone[0] == alone[1] and "fallback" in alone[0]["t164_fit"]
```
