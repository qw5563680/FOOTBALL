# T275 新模型认平局：联赛两个数、两回合的第二场一个数（加一个开关，大考自己挑）

## 来源

- 所有者 2026-12-31 在「足球项目」聊天里说的（语音，服务器抄来的原话，可能有听错的字）：
  - 00:43「比分呢就是天天就是选平局，比分就没怎么中过，胜平负呢又不看重平局，」
  - 00:45「你要那些比赛确实具备平局的，对吧？容易出平局的你才选平，不是盲目的去选平，明白吗？」「要以数据说话，要以你的模型预测去去说，而不是说为了选平而平。」
  - 01:30「反正你要把这个平局意识加上就行。」
- 落到哪里，是频道 01:33 转来的：加进新模型，怎么加由 Claude 和审查窗口定；日报的平局写法、「29」那条线、比分写法都不动；每天的预测现在不动。
- 照 `AGENTS.md`「自动往下走」（所有者 12-30 17:45 点头）：单子审过进了主干就让 Codex 写，不用再问。用不用，由大考拿数据定；换上新模型那天照旧请所有者点头。

**它帮我们比赔率多知道什么**：没有多知道什么，是把自己少报的补上。有收盘赔率的联赛老比赛 7,951 场，真平 25.44%，赔率报 25.46%，新模型现在报 24.45%，少一个百分点；改完报 25.43%。

## 大白话

1. **新模型现在怎么算平局**：先算两队各进几个球，再摊成一张比分表，把 0:0、1:1、2:2 这些格子加起来就是平局的机会。另有一个小修正管 0:0、1:0、0:1、1:1 这四格，所有赛事共用一个数，学出来只有 −0.01 到 −0.02，等于没有。
2. **毛病一：联赛的 2:2 往上，报少了。** 2023-07 到 2025-07 的 19,707 场联赛，一格一格对：0:0、1:1 报得准；2:2 真出 1,150 场，只报 981 场；3:3、4:4 也报少。每个半年都是这样，不是哪一阵子碰巧。
3. **毛病二：两回合的第二场，头一场分出了胜负的，平局报多了。** 565 场，报 24.7%，真平 19.3%。道理也通：总比分落后的一边非攻不可，平了等于输。新模型现在不知道这一场是第二回合，也不知道头一场几比几。
4. **改法**：多学三个数。联赛两个：0:0 和 1:1 合用一个，2:2 往上合用一个；两回合的第二场（头一场分出了胜负的）一个。只动比分表里平局那几格，动完整张表照旧加起来是 100%，主胜、客胜按原来的比例让。三个数都是拿老比赛学的，近的比赛算得重，再往「不改」拉一点。
5. **准了多少，照实写**（2024-01 到 2025-07，每个月只拿以前的比赛学，考下一个月）：
   - 联赛的平局，总数报对了：真平 25.58%，改前报 24.55%，改后报 25.54%。比分那一科准了一点，不像是运气；胜平负每场准多少，几乎没动。
   - 两回合的第二场：真平 19.71%，改前报 24.36%，改后报 20.51%。只有 421 场，方向对，准多少看不出是不是运气。
6. **它不会让「看好平局」变多。** 14,719 场联赛，首选是平局的从 0 场变成 4 场。因为平局再容易出，也就三成出头，主胜或者客胜总有一个更大。变的是**哪些比赛容易平，报得更实**：平局报到 29% 以上的联赛，从 725 场变成 1,743 场，这 1,743 场报的是平 523 场，真平了 520 场。
7. **做成开关，从「开着」起步**：所有者要加的，所以大考先开着，挑参数的最后一轮拿关掉的比一遍，关掉明显更准才关。别的项目是「加上明显更准才加」，这一项反过来，写在明处。
8. **每天的预测一个数不变**：正式模型没有这一步；后台陪跑的 `t164-pre`，参数文件里没有这个开关，当「关着」。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（12-31 拿附二、附三在主干 `ec9b4acf` 加 T269 的参考改法上，和开着的 PR、等着写的单子逐张试合过）：
   - **T269** 改同五个程序文件：`t164_model.py`、`t164_selection.py`、`t164_replay.py`、`t182_selection_audit.py`、`version_parameters.py`。本单接在它后面写，附二就是套在它的参考改法上的。
   - **T263-1、T263-2**：和本单撞的是 `t164_model.py`、`t164_replay.py`、`version_parameters.py`、`tests/test_t164_replay.py`，这四个文件它们和 T269 本来就撞，本单没有添新的。谁后合并，谁先把主干合进来、两边的字段都留。
   - 本单放在 `fit` 里的那几行，用的是 `part.changes(...)` 算出来的数，不管前面修正分几段学，T263-1 装上以后不用改。
   - T259 改 `t164_model.py`、`t164_replay.py` 里别的几行，程序和测试都叠得上；`docs/ARCHITECTURE.md` 那一段它自己和现在的主干已经对不上，和本单无关。#603、#605 不撞；#599、#592、#579 撞的是它们自己和主干的老地方，本单没有添新的。
2. **数法**：下面的「差」都是每 100 场的对数损失，改后减改前，负数是更准；方括号是按周重抽 3,000 遍的 95% 范围。「比分」是大考挑参数用的那个 31 档。体检命令数的是「采回来 → 存进库 → 模型读到 → 用上」各多少，本单不动这四步，体检的数一个都不该变。
3. **实现者拿不拿得到数据**：测试都是现造的小样本，加主干上已有的 `data/model/goal_pricing_t164-pre.json`。真库上的数归核对窗口核。

## 现状（主干 `ec9b4acf`，行号用 `grep -n` 取的；T269 装上以后，它改的那几个文件会往下挪几行）

- 比分表：`model.py` 第 794 行 `score_matrix`，0 到 9 个球，两边各自照进球数摊开；小修正 `rho` 只动四格（第 803–806 行），整张表归一以后，这四格的加减正好抵消。`rho` 在第 753 行 `_fit_score_shape` 里学，所有赛事共用一个。
- 新模型出表：`t164_model.py` 第 674 行 `_matrices`。外面那一步学出了修正的，第 705 行交给 `score_matrix`；没学出来的（`part is None`，第 697 行），走里面那一步自己的整条路。
- 学修正：`t164_model.py` 第 554 行 `fit`，联赛、非联赛各学一套（第 587 行）；底和权重取自 `t157_model.py` 第 477 行 `_training_baseline`（两年半衰期，主、客交替排）。
- 赛程那 25 列里有休息、下一场、积分榜、杯赛还在不在，**没有**「这是两回合的第二场」，也没有头一场的比分。
- 轮次名：`known_schedule.py` 第 122 行 `read_schedule_rounds` 从库里读，第 412 行 `rounds` 给出每一场的名字，竞彩那一行也带得到。
- 挑参数：`t164_selection.py` 第 27 行 `AXES`，一轮定一样，每一样从头一档起步，别的档要好过 0.0005 才换（第 87 行）。老口径（`t164-pre` 那一种）在 `t164_replay.py` 第 406–413 行另有固定值。
- 参数文件：`version_parameters.py` 第 91 行，除了 `use_absence_counts`（和 T269 的 `widen`），字段必须正好是那一组。

## 范围

### 甲、三个数怎么学、怎么用（新文件 `t275_draws.py`，参考在附二）

1. **用**：联赛的比分表，0:0、1:1 两格乘 e 的「低比分那个数」次方，2:2 往上八格乘 e 的「高比分那个数」次方；认出来是「头一场分出了胜负的第二场」（不是联赛），十格平局一起乘 e 的「第二场那个数」次方；然后整张表重新归一。别的比赛原样返回，一个数不动。
2. **学**：放在外面那一步学完修正之后。拿这一折里已经知道赛果的全部比赛，用同一套修正算出每场的进球数，再照出预测时同一张表（同一个「拉开」、同一个 `rho`）算出平局本来报多少，和真的平局比，解出三个数。权重就是外面那一步的权重（两年半衰期）。加一个固定的力度 20 往零拉，事先定死，不挑。
3. **每一档「拉开」各学各的**：T269 的开关真、假，出的表不一样，缺多少平局也不一样，要分开学。
4. **两回合的第二场怎么认**，五样都要满足：
   - 不是联赛；
   - 同一个赛事、同一个轮次名，两场主客倒过来；
   - 轮次名不是「横杠加数字」那种编号轮（「Group A - 3」），也不是友谊赛（「Friendlies 1」）；没有轮次名的不认；
   - 头一场在前 40 天以内踢的；有两场都合的，取近的那一场；
   - 头一场的赛果在这一次预测的截点以前就知道，而且分出了胜负。头一场打平的，不动。
5. 联赛里认不出「第二场」这件事；联赛永远只用联赛那两个数。
6. 没有老比赛可学的（比如只有联赛、没有两回合的），那个数就是零，等于不改。

### 乙、候选多一个开关（`t164_model.py`）

1. `Trial` 加 `draws: bool = False`，放在 `widen` 后面；不是布尔值就报「候选配置无效」。
2. `fit` 不看这个开关，开、关共用同一次学出来的修正，不多学一遍。
3. 开着的时候，`_matrices` 出完表再乘；`part is None` 那条路不动。
4. 开着的时候，证据里多两样，关着时一个字都不多：`t164_fit` 里的 `draw_factors`（三个数）；`t164_inputs` 里的 `decided_first_leg`（头一场的编号、主队进球、客队进球），只有认出来的那几场有。

### 丙、大考最后一轮定它（`t164_selection.py`、`t164_replay.py`）

1. `AXES` 最后面加 `("draws", (True, False))`。真在前：从开着起步，关掉要好过 0.0005 才关。
2. 两个候选各定各的。
3. 老口径固定成假。

### 丁、参数文件（`version_parameters.py`）

`selected_configuration` 里可以有 `draws`，必须是布尔值；没有就当假。主干上那份 `goal_pricing_t164-pre.json` 不改，照旧读得进。

### 戊、报告里有一行「用／不用」（`t182_selection_audit.py`）

对照表多一项「平局另外学的三个数」：用＝开，不用＝关，别的都照选中的配置；`enabled` 是「选中的配置开没开」。覆盖的是联赛，加上认出来的第二场；别的比赛写原因「这一场不是联赛，也不是头一场分出了胜负的两回合第二场」。

### 己、文档

`docs/ARCHITECTURE.md` 讲 `t164_model.Trial` 配置的那一段补一句这个开关：老参数文件没有、当假；大考最后一轮定；三个数每一折现学，不写进参数文件。

## 不做

- **不改首选怎么挑**，不给「容易平的比赛」加分让它当首选。首选照旧是机会最大的那一个。
- **日报一个字不动**：平局的写法、「29」那条线、比分写法，照频道 01:33 转来的，先不动。
- **国内杯赛的单场、欧战联赛阶段、国家队，不学平局的数。** 试过给非联赛加一个总的，看不出更准，总进球还差了一点（附一第四节）。这几类里还有 230 场老比赛的 90 分钟比分是错的或者查不到（T261 的名单），名单装上再量。
- 不分联赛各学一个，不看「两队近来爱不爱平」「积分榜上要不要抢分」这些。后面几样逐样试过，没有一样更准（附一第五节）。
- 不动 `rho`、不动 `score_matrix`、不动外面那一步怎么学修正；不动冻着的老对照 `t157-b`。
- 正式模型不动：不改 `daily.py`、`data/model/` 下任何文件。它也有毛病一，先不改。
- 不在挑参数那一段（2025-08 到 2026-06）和留出那一段（2026-07 起）上试任何东西；附一的数全部取自 2025-08 以前。
- 赔率不进模型；不发请求；不改数据库。

## 怎么交

- 分支 `codex/T275-draws`；PR 标题 `【AI交接】T275: 新模型认平局（三个数，开关，大考自己挑）`。一个 PR。
- 排在 **T269 合并以后**，从最新的主干开，还是写 T269 的那个窗口接着写。附二、附三是参考改法和测试，可以照搬，也可以写得更简单；验收照本单。
- 不动工作流文件，不动 `data/`，DeepSeek 能合。合并后派一班 `operation=predict`（正式预测、后台那份 `t164-pre` 都要和改前一样），可以和挨着合的共用一班。
- 能整张退：不写新存档、不改参数文件。
- **要在大考试跑（T245）以前装好**，试跑和真跑中间不许变。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附三的测试全过。老测试只许动两处：`tests/test_t164_replay.py`、`tests/test_t164_selection.py` 里那两个假的候选各加一个 `draws` 字段。要动别的，在 PR 里逐条说明为什么。
2. 下面几样各有测试（附三都有）：
   - 学的时候算的「平局本来报多少」，和 `score_matrix` 出的表一格不差（十种「拉开」和 `rho` 的搭配）。
   - 三个数只动平局那几格，别的比分彼此的比例不变；整张表加起来是 1；认不出来的比赛原样返回。
   - 造一批知道答案的数据，学得回来；比赛很少时，学出来的数很小。
   - 第二场的五样条件，一样一样地破坏，都不认；编号轮、友谊赛、没有轮次名的不认；轮次名来自库里的也认；有两场时取近的。
   - 开、关共用同一次学的修正；关着时，表和证据和没有这个开关时一样；两个候选、「拉开」真假都测。
   - 截点以后才知道的赛果、要考的那一批比赛自己的赛果，换成别的数，三个数和预测都不变。
   - 选拔最后一轮就是它，从开着起步，一样准就留着，关掉明显更准才关；走真的那条选拔路（`freeze_then_replay`），老口径只试关着的。
   - 主干那份 `goal_pricing_t164-pre.json` 不改就读得进，读出来是关着；写 `draws: true` 通得过；写成 0、字符串、空值报错。
   - 对照表里那一项，联赛和认出来的第二场算有覆盖，别的写原因。
3. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、整库（核对窗口合并前做，断网）

1. **正式预测**：最新那一批，改前改后逐字节一样；`t148-v1`、参数指纹 `e37857b8…` 不变。
2. **后台那份 `t164-pre`**：同一批，改前改后逐字节一样。
3. **开关真的生效**：周次写死 2024-08-26（460 场；用手上的整库，写明是哪一份），拿 `trial-scripts/T275/try275b.py` 在合并前的主干和 PR 头上各跑一遍，再拿 `cmp275.py` 比。两边的 `OMP_NUM_THREADS` 要写成同一个数（Claude 用的是 3；不写，最后几位数会不一样，最多差十万分之二，那不是程序的错）。库里没有 `match_rounds` 表的，轮次名从数据分支的 `state/match_rounds.jsonl` 补，脚本第四个参数就是它。过不过看四样：
   - 关着的四份（简、全两种配置，「拉开」真、假）和主干出的**逐字节一样**；
   - 开着时，联赛那两个数是正的，第二场那个数是负的；
   - 开着时，联赛的平局都变多，认出来的第二场都变少，**别的比赛一个数不变**；
   - 训练里认出来的第二场，在两千场上下（只认出几场、几十场，是轮次名没读进来，先补轮次名）。

   Claude 这一周的数在附一第八节，库不是同一份的，逐场的数不要求一样；差得多就查原因。这一周准不准不拿来判，一周说明不了什么。
4. **用时、内存**：同一折，开着比关着多用多久，贴数。Claude 在本机：头一个开着的候选多 2 秒，后面的看不出多；内存没有多。
5. 体检命令（`python -m zucai.predict.goal_pricing.health_check`）改前改后输出一样。
6. 整套测试没过的 0。

### 丙、合并以后（Claude）

- 确认运行成功；正式模型的版本、参数指纹不变，该报的每场都报了，和上一班同场比没有因为这张单变的。回执。
- 大考报告出来以后：两个候选的开关各选了哪一边、最后一轮的数各多少、「用／不用」那一行差多少，加上 T274 那两节里平局报得准不准，讲给所有者。

## 以后要补

- **杯赛单场、国家队的平局**：T261 的名单（334 场，另外请所有者批）装上以后再量一遍。现在量到的：国内杯赛 4,687 场真平 21.5%、报 22.5%，国家队 1,579 场真平 25.8%、报 23.3%（附一第四节），都还在运气能解释的边上。
- **头一场打平的第二场**：178 场，真平 30.3%、报 25.0%，看着报少了，场数太少，先不学；老比赛补齐以后再看。
- **正式模型 `t148-v1` 也有毛病一**，本单不动它。新模型换上去就没有这件事了。
- **日报怎么写平局**：照频道 12-31 01:33 转来的，先不动，记进任务表的埋点。

## 附一 量过的数（只用 2025-08 以前的比赛）

**第一节 怎么量的。** 每个月初把新模型重新学一遍（T268 的三处、T269 的写法都照着来，和 T269 单子里那张表是同一批底子），拿以前的比赛学，算后一个月。三个数也一样，只拿那个月以前的比赛学。准多少，考的是 2024-01 到 2025-07 的 21,021 场（联赛 14,719、别的 6,302）；平局报多还是报少，从 2023-07 数起。杯赛的 90 分钟比分照 T261 的名单草稿：查得到的换成对的，查不到的不拿来学、不拿来考。赔率只拿来对照，不进任何一步。脚本在 `claude/trial-scripts-vu4wzz` 分支的 `trial-scripts/T275/`。

**第二节 联赛，一格一格对**（真出几场／报了几场）：

| 时间 | 场 | 0:0 | 1:1 | 2:2 | 3:3 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2023 下半年 | 4,988 | 356／359 | 566／576 | **285／243** | 50／49 |
| 2024 上半年 | 4,796 | 316／334 | 590／553 | **282／238** | 68／49 |
| 2024 下半年 | 4,701 | 328／320 | 526／537 | **285／237** | 52／50 |
| 2025 上半年 | 4,868 | 308／333 | 573／558 | **274／245** | 54／51 |
| 2025-07 | 354 | 18／24 | 42／41 | **24／18** | 4／4 |
| 合计 | 19,707 | 1,326／1,371 | 2,297／2,265 | **1,150／981** | 228／202 |

4:4 真出 27 场、报 25 场。平局一共真出 5,029 场、报 4,845 场，少的 184 场里，2:2 一格占 169 场。

**第三节 改了以后准多少**（每 100 场的差，改后减改前，负数是更准）：

| 改哪一样 | 考的场数 | 胜平负 | 比分 | 总进球 |
| --- | ---: | ---: | ---: | ---: |
| **联赛两个数（本单）** | 14,719 | −0.029（−0.068, +0.005） | **−0.068（−0.113, −0.029）** | +0.021（−0.002, +0.044） |
| 联赛只用一个数 | 14,719 | −0.026（−0.065, +0.009） | 同左 | +0.044（+0.020, +0.068） |
| **第二场一个数（本单）**，认出来的那几场 | 421 | −0.535（−1.317, +0.370） | 同左 | −0.192（−0.721, +0.377） |
| 同上，摊到全部非联赛 | 6,302 | −0.036（−0.093, +0.024） | 同左 | −0.013（−0.051, +0.024） |

- 只用一个数时，比分差多少和胜平负差多少是同一个数，所以写「同左」。
- 联赛用两个数，不用一个：比分多准一倍多，总进球也不吃亏。总进球那一科，两个数看不出变差，一个数是真的变差。
- 学出来的数（低比分、高比分、第二场）：2024-01 是 0.033、0.081、−0.253；2024-07 是 0.038、0.098、−0.229；2025-01 是 0.037、0.113、−0.217；2025-07 是 0.030、0.113、−0.247。一年半里没有乱跳。
- 比分准的那 0.068，摊到每场约 0.0007，和大考挑参数的门槛 0.0005 差不多大。让它「加上明显更准才加」，加不加就看运气了；所以从开着起步，和 T263-1 那几样一个办法。

**第四节 非联赛别的比赛，为什么不学。**

- 非联赛全加一个总的：6,302 场，胜平负 +0.002（−0.080, +0.088），总进球 +0.032（−0.018, +0.080），看不出好处。总的一个再加第二场一个：胜平负 −0.023（−0.122, +0.077），比只加第二场的还差一点。
- 各类比赛报多还是报少（2023-07 到 2025-07，赛事照程序自己的分法，除了第二场）：国内杯赛 4,687 场真平 21.5%、报 22.5%（±1.2）；欧战 1,337 场 21.3%、23.6%（±2.2）；国家队 1,579 场 25.8%、23.3%（±2.2）；别的（解放者杯、亚冠、中北美冠这些）1,140 场 21.8%、23.6%（±2.4）。一类报多、一类报少，都在运气的边上，而且 T261 的名单还没装。

**第五节 试过、没有用的**（联赛 14,719 场，胜平负每 100 场和现在比）。都是在「一个数」上再加：

| 再加什么 | 差多少 |
| --- | ---: |
| 只有一个数 | −0.023（−0.064, +0.015） |
| 加上「报得越高改得越多」 | −0.019（−0.060, +0.018） |
| 再加两队多接近、总进球多少 | −0.028（−0.083, +0.021） |
| 再加积分榜、要不要抢分 | +0.032（−0.037, +0.095） |
| 再加下一场、休息几天 | +0.043（−0.057, +0.133） |
| 再加杯赛还在不在 | −0.002（−0.060, +0.050） |
| 再加缺人 | −0.030（−0.100, +0.036） |
| 再加两队自己近来平几成 | −0.006（−0.054, +0.039） |
| 再加这个联赛近来平几成 | +0.003（−0.044, +0.048） |
| 再加认识这两队多少 | −0.003（−0.043, +0.034） |

没有一样比「只有一个数」明显更准。（这张表量得早，没有往「不改」拉的那点力度，和第三节差一点点。）

**第六节 首选、29% 那条线、和赔率比**（改前、改后从同一份底子出）：

| 联赛 14,719 场，真平 25.58% | 改前 | 改后 |
| --- | ---: | ---: |
| 报的平局 | 24.55% | 25.54% |
| 首选是平局 | 0 场 | 4 场（中 1） |
| 首选中了 | 7,216 场 | 7,215 场 |
| 报平 29% 以上 | 725 场，报 216.5、真平 239 | 1,743 场，报 523.2、真平 520 |
| 报平 30% 以上 | 237 场，报 72.9、真平 84 | 715 场，报 220.6、真平 235 |

- 一场联赛的平局机会多 0.20 到 1.28 个百分点，平均 0.99；主胜、客胜里动得多的那个最多少 0.87。最高的一场报到 35%。
- 半年一段（真平／改前／改后）：2024 上 26.31／24.60／25.53，2024 下 25.51／24.52／25.53，2025-01 到 07 是 24.97／24.53／25.55。
- 有收盘平均赔率的 7,951 场，每 100 场比赔率多亏多少：光看「平不平」，改前 0.229（0.082, 0.380），改后 0.202（0.070, 0.334）；胜平负，改前 1.929，改后 1.902。和赔率的差距，绝大部分不在平局上。

**第七节 两回合的第二场。** 2023-07 到 2025-07 认出 565 场（头一场分出了胜负的）：

- 半年一段（真平／报）：18.1／25.6（144 场）、22.4／23.9（107）、21.0／25.3（162）、15.9／23.4（126）、2025-07 是 19.2／25.3（26）。
- 头一场差一个球 310 场 20.0／24.9；差两个以上 255 场 18.4／24.5，两种差不多，合用一个数。
- 一格一格看（真出／报）：0:0 30／40.6，1:1 51／65.6，2:2 23／27.3，3:3 5／5.3，格格都少，所以十格一起乘。
- 按赛事：欧协联 256 场 18.0／25.3，欧罗巴 86 场 19.8／24.6，中北美冠 35 场 14.3／23.4，巴西杯 40 场 22.5／26.5；解放者杯 41 场 29.3／25.3、欧冠 29 场 24.1／21.8 看不出，场数少。
- 头一场打平的 178 场是 30.3／25.0（±6.8），场数太少，先不学。

**第八节 整库走一周**（2024-08-26 起那一周，460 场；只看程序对不对，不看准不准）。库是 12-10 还原的那一份（6,150,815,744 字节），轮次名另从数据分支补（库里自己认得 11,261 场，补上以后 148,853 场，两边没有一场不一致）；`OMP_NUM_THREADS=3`；本机 4 核、16 GB。

| 配置 | 「拉开」 | 关着，和没有开关的底子比 | 开着，动了的 | 最多动 | 平局平均 | 首选换了 | 三个数（低比分、高比分、第二场） |
| --- | --- | --- | ---: | ---: | --- | ---: | --- |
| 简 | 真 | 逐字节一样 | 302 场 | 3.44 点 | 23.24 → 24.21 | 0 | 0.102、0.104、−0.172 |
| 简 | 假 | 逐字节一样 | 302 场 | 4.66 点 | 24.29 → 24.55 | 0 | 0.033、0.081、−0.237 |
| 全 | 真 | 逐字节一样 | 302 场 | 3.42 点 | 23.18 → 24.30 | 1 | 0.111、0.131、−0.171 |
| 全 | 假 | 逐字节一样 | 302 场 | 4.64 点 | 24.25 → 24.61 | 0 | 0.038、0.100、−0.236 |

- 「简」是现在 `t164-pre` 那种少的一套，「全」是近况、积分榜、两边的动力都带上。「点」是每 100 场里的一场。
- 动了的 302 场：274 场联赛，平局全变多，最多动 2.55 点；28 场是认出来的两回合第二场，平局全变少，动得最多的一场在这里头。别的 158 场（杯赛 147、欧战 9、国家队 2）一个数没动。
- 这一折的训练里，不是联赛的 38,707 场，认出 2,014 场「头一场分出了胜负的第二场」。
- 学的时候算的「平局本来报多少」和 `score_matrix` 出的表，抽 3,000 场逐场对，差不超过 0.0000000000000002。
- 用时：头一个开着的候选多 2.3 秒，后面每个 0.4 秒，和关着的一样；最多占内存 6,898 MB，没有多。

## 附二 参考改法

套在 T269 的参考改法上（T269 合进去以后，照它真正合进去的样子对一下上下文）。SHA-256 `7c6d88ccf3f6ac6a550e7681a15c706e2d00ae51d8ddabded8d967a49cd9e734`。

````diff
diff --git a/src/zucai/predict/goal_pricing/t164_model.py b/src/zucai/predict/goal_pricing/t164_model.py
index 4c570f3..a752604 100644
--- a/src/zucai/predict/goal_pricing/t164_model.py
+++ b/src/zucai/predict/goal_pricing/t164_model.py
@@ -1,7 +1,8 @@
 """Full, point-in-time goal-pricing candidates shared by replay and daily inference."""
 
 from collections import OrderedDict
-from dataclasses import dataclass, replace
+from dataclasses import asdict, dataclass, replace
+from functools import cached_property
 
 import numpy as np
 import pandas as pd
@@ -19,6 +20,7 @@ from zucai.predict.goal_pricing.t157_model import (
 from zucai.predict.goal_pricing.t157_model import (
     CandidateFold as FormCandidateFold,
 )
+from zucai.predict.goal_pricing.t275_draws import DrawHistory
 
 VARIANTS = ("t164-a", "t164-b")
 FORM_MODES = ("goals", "earned", "both")
@@ -72,6 +74,8 @@ class Trial:
     use_absence_counts: bool = True
     # Pre-T269 configurations have no switch either. They widened every gap a second time.
     widen: bool = True
+    # Nor do pre-T275 ones: they leave the table's draws as they come.
+    draws: bool = False
 
     def __post_init__(self):
         if (
@@ -85,6 +89,7 @@ class Trial:
             or self.personnel_mode not in PERSONNEL_MODES
             or type(self.use_absence_counts) is not bool
             or type(self.widen) is not bool
+            or type(self.draws) is not bool
             or (self.use_absence_counts and self.personnel_mode == "expected")
             or (not self.use_absence_counts and self.personnel_mode == "count")
             or type(self.regularization) not in (int, float)
@@ -338,6 +343,7 @@ class CandidateFold(FormCandidateFold):
         )
         self._target_batch_full = None
         self._target_inputs = {}
+        self._training_rates, self._draw_factors = {}, {}
 
     def _training_form(self, trial):
         key = (trial.shrinkage, trial.opponent_adjusted)
@@ -555,8 +561,8 @@ class CandidateFold(FormCandidateFold):
         )
 
     def fit(self, trial):
-        # The switch only changes how fitted rates are priced. Both settings share one fit.
-        trial = replace(trial, widen=True)
+        # The switches only change how fitted rates are priced. Every setting shares one fit.
+        trial = replace(trial, widen=True, draws=False)
         if trial not in self._fit:
             form, shortages, league, references = self._training_form(trial)
             features = np.column_stack(
@@ -592,8 +598,37 @@ class CandidateFold(FormCandidateFold):
                 for domestic, pick in ((True, league), (False, ~league))
                 if pick.any()
             }
+            rates = offset.copy()
+            for domestic, part in self._fit[trial].items():
+                pick = league == domestic
+                rates[pick] += part.changes(features[pick], strength[pick], shortages[pick])
+            self._training_rates[trial] = np.clip(rates, -40, 35).reshape(-1, 2), league[::2]
         return self._fit[trial]
 
+    @cached_property
+    def _draw_history(self):
+        *_, weights, truth = self._training_baseline()
+        return DrawHistory(
+            self.rows,
+            truth.reshape(-1, 2),
+            weights[::2],
+            [_current_baseline(self.baseline, row)[0] for row in self.rows],
+            self.official,
+            self.schedule,
+        )
+
+    def draw_factors(self, trial):
+        if trial not in self._draw_factors:
+            self.fit(trial)
+            rates, league = self._training_rates[replace(trial, widen=True, draws=False)]
+            self._draw_factors[trial] = self._draw_history.factors(
+                rates,
+                league,
+                dispersion=self.baseline.dispersion if trial.widen else 1.0,
+                rho=self.baseline.rho,
+            )
+        return self._draw_factors[trial]
+
     def _trial_receipt(self, trial, part):
         if part is None:
             return {"fallback": "no_training_for_scope"}
@@ -604,7 +639,7 @@ class CandidateFold(FormCandidateFold):
             if self.full_profile
             else _PERSONNEL_FIELDS[trial.personnel_mode]
         )
-        return {
+        receipt = {
             "baseline_offset_coefficient": int(trial.variant == "t164-b"),
             "form_ratios": {
                 name: part.slopes[width * i : width * (i + 1)].tolist()
@@ -626,6 +661,9 @@ class CandidateFold(FormCandidateFold):
                 )
             ),
         }
+        if trial.draws:
+            receipt["draw_factors"] = asdict(self.draw_factors(trial))
+        return receipt
 
     def coefficients(self, trial):
         return {
@@ -678,6 +716,7 @@ class CandidateFold(FormCandidateFold):
 
     def _matrices(self, trial, targets, *, retain_evidence=False, use_absences=True):
         fitted = self.fit(trial)
+        draws = self.draw_factors(trial) if trial.draws else None
         inputs = self._inputs(trial, targets, all_evidence=retain_evidence)
         for row, entry in zip(targets, inputs, strict=True):
             at = min(self.cutoff, utc(row["kickoff_utc"]))
@@ -714,6 +753,12 @@ class CandidateFold(FormCandidateFold):
                     dispersion=self.baseline.dispersion if trial.widen else 1.0,
                     rho=self.baseline.rho,
                 )
+                if draws is not None:
+                    first = None if domestic else self._draw_history.decided_first_leg(row, at)
+                    matrix = draws.apply(matrix, domestic, first is not None)
+                    if first is not None:
+                        fields = ("match_id", "home_goals", "away_goals")
+                        entry = {**entry, "decided_first_leg": {k: first[k] for k in fields}}
             yield matrix, domestic, entry, part
 
     def predict(self, trial, targets, *, use_absences=True):
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 422acbb..289a57c 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -404,7 +404,7 @@ def freeze_then_replay(
         lambda subset: replay.score_base(folds, subset), **base_options
     )
     # Earlier replay profiles have no position evidence. Preserve their frozen design.
-    fixed = {} if full else {"personnel_mode": ("weighted",), "widen": (True,)}
+    fixed = {} if full else dict(personnel_mode=("weighted",), widen=(True,), draws=(False,))
     axes = tuple((key, fixed.get(key, choices)) for key, choices in AXES)
     selected, losses, rounds = tune_trials(
         replay.trial_type,
diff --git a/src/zucai/predict/goal_pricing/t164_selection.py b/src/zucai/predict/goal_pricing/t164_selection.py
index f4c8568..0324a3c 100644
--- a/src/zucai/predict/goal_pricing/t164_selection.py
+++ b/src/zucai/predict/goal_pricing/t164_selection.py
@@ -35,6 +35,8 @@ AXES = (
     ("regularization", (10, 3, 1)),
     ("player_shrinkage_matches", (5, 10, 3)),
     ("player_half_life_days", (180, 90, 365)),
+    # The owner asked for it, so it starts switched on and leaves only when it does harm.
+    ("draws", (True, False)),
 )
 
 
diff --git a/src/zucai/predict/goal_pricing/t182_selection_audit.py b/src/zucai/predict/goal_pricing/t182_selection_audit.py
index 5881a91..db2404d 100644
--- a/src/zucai/predict/goal_pricing/t182_selection_audit.py
+++ b/src/zucai/predict/goal_pricing/t182_selection_audit.py
@@ -23,6 +23,7 @@ _MISSING_EVIDENCE = {
     "cup_status": "缺当时可核实的欧战或杯赛进度",
     "opponent_adjusted": "缺可以用于修正的同级别近况",
     "outer_width": "这一场没有走近况修正那一层",
+    "draws": "这一场不是联赛，也不是头一场分出了胜负的两回合第二场",
     "neutral_venue": "缺这批比赛适用的已批准中立场条目",
     "strict_training_absence": "缺可知时间早于训练截点的补录伤停名单",
     "strict_training_weighted_absence": "缺可知时间早于训练截点的补录伤停名单",
@@ -101,6 +102,12 @@ def comparison_plan(parameters, trial, base_trials, *, neutral_empty):
         replace(chosen, trial=replace(trial, widen=True)),
         not trial.widen,
     )
+    result["draws"] = Comparison(
+        "平局另外学的三个数",
+        replace(chosen, trial=replace(trial, draws=True)),
+        replace(chosen, trial=replace(trial, draws=False)),
+        trial.draws,
+    )
     neutral_control = chosen if neutral_empty else replace(chosen, use_neutral_venues=False)
     result["neutral_venue"] = Comparison("中立场", chosen, neutral_control, not neutral_empty)
     count_only = trial.personnel_mode == "count"
@@ -204,6 +211,7 @@ def _availability(target, inputs, training, neutral_venues):
         ),
         # Both arms share one fit. Matches without a fitted correction come out identical.
         "outer_width": True,
+        "draws": inputs["form"].get("kind") == "league" or "decided_first_leg" in inputs,
         "neutral_venue": neutral_venues.classify(target) is not None,
         "strict_training_absence": backfilled_training,
         "strict_training_weighted_absence": backfilled_training,
diff --git a/src/zucai/predict/goal_pricing/t275_draws.py b/src/zucai/predict/goal_pricing/t275_draws.py
new file mode 100644
index 0000000..914a48a
--- /dev/null
+++ b/src/zucai/predict/goal_pricing/t275_draws.py
@@ -0,0 +1,126 @@
+"""Draws that the new model's own score table misses (T275).
+
+Two goal rates make the table. On known league matches it prices 0:0 and 1:1 well, but too few
+of 2:2 and higher. The second match of a tie whose first match had a winner ends level less
+often than it says. Both gaps are learned from known results, after every other correction.
+"""
+
+import re
+from collections import defaultdict
+from dataclasses import dataclass
+
+import numpy as np
+import pandas as pd
+
+from zucai.predict.base import utc
+from zucai.predict.goal_pricing.model import (
+    _LOG_FACTORIALS,
+    _SCORE_VALUES,
+    _adjust_log_rates,
+    _rho_interval,
+)
+
+RIDGE = 20.0  # A mild pull toward "no change", fixed in advance.
+TIE_DAYS = pd.Timedelta(days=40)
+_LOW = _SCORE_VALUES <= 1
+_NO_TIE = re.compile(r"-\s*\d+\s*$|friendl")  # "Group A - 3", "League Stage - 5", "Friendlies 1".
+
+
+@dataclass(frozen=True, slots=True)
+class DrawFactors:
+    """Log factors on the table's diagonal; zero leaves the table as it is."""
+
+    low: float  # League matches, 0:0 and 1:1.
+    high: float  # League matches, 2:2 and above.
+    tie: float  # The second match of a tie whose first match had a winner.
+
+    def apply(self, matrix, domestic, decided):
+        if domestic:
+            factors = np.where(_LOW, self.low, self.high)
+        elif decided:
+            factors = np.full(len(_SCORE_VALUES), self.tie)
+        else:
+            return matrix
+        matrix = matrix.copy()
+        matrix[_SCORE_VALUES, _SCORE_VALUES] *= np.exp(factors)
+        return matrix / matrix.sum()
+
+
+def draw_shares(log_rates, levels, *, dispersion, rho):
+    """The chances of 0:0 or 1:1, and of 2:2 and above, that ``score_matrix`` gives each match."""
+    logs = _adjust_log_rates(log_rates, np.asarray(levels)[:, None], dispersion)
+    home, away = np.exp(logs).T
+    rho = np.clip(rho, *_rho_interval(home, away))
+    both = home * away
+    cells = np.exp(logs[:, :, None] * _SCORE_VALUES - _LOG_FACTORIALS)
+    # The four adjusted cells cancel out in the total of the 0-9 table.
+    total = cells.sum(axis=2).prod(axis=1)
+    low = 1 - both * rho + both * (1 - rho)
+    high = (cells[:, 0] * cells[:, 1])[:, ~_LOW].sum(axis=1)
+    return np.column_stack((low, high)) / total[:, None]
+
+
+def _fit(shares, hits, weights):
+    """Weighted maximum likelihood for one factor per column; every other score keeps one."""
+    factors = np.zeros(shares.shape[1])
+    observed, rest = weights @ hits, 1 - shares.sum(axis=1)
+    for _ in range(100):
+        raised = shares * np.exp(factors)
+        expected = raised / (rest + raised.sum(axis=1))[:, None]
+        gradient = observed - weights @ expected - RIDGE * factors
+        curvature = np.diag(weights @ expected + RIDGE) - expected.T @ (expected * weights[:, None])
+        step = np.linalg.solve(curvature, gradient)
+        factors = factors + step
+        if np.abs(step).max() < 1e-10:
+            return factors
+    raise ValueError("平局修正没有学出稳定的数")
+
+
+class DrawHistory:
+    """What every configuration at one cutoff shares: known results and decided ties."""
+
+    def __init__(self, rows, goals, weights, levels, known_results, schedule):
+        self._goals, self._weights, self._levels = goals, weights, levels
+        self._schedule, self._rounds = schedule, schedule.rounds
+        self._games = defaultdict(list)
+        for row in known_results:
+            if label := self._label(row):
+                key = (schedule.competition(row["league"]), label, row["home_id"], row["away_id"])
+                self._games[key].append(row)
+        self._decided = np.asarray(
+            [self.decided_first_leg(row, row["kickoff_utc"]) is not None for row in rows]
+        )
+
+    def _label(self, row):
+        label = (row.get("round_name") or self._rounds.get(row["match_id"]) or "").strip().lower()
+        return None if _NO_TIE.search(label) else label
+
+    def decided_first_leg(self, row, at):
+        """The first match of this tie when it had a winner and was known before ``at``."""
+        if not (label := self._label(row)):
+            return None
+        kickoff, league = utc(row["kickoff_utc"]), self._schedule.competition(row["league"])
+        games = [
+            game
+            for game in self._games.get((league, label, row["away_id"], row["home_id"]), ())
+            if kickoff - TIE_DAYS <= utc(game["kickoff_utc"]) < kickoff
+            and utc(game["available_utc"]) < at
+        ]
+        if not games:
+            return None
+        first = max(games, key=lambda game: utc(game["kickoff_utc"]))
+        return first if first["home_goals"] != first["away_goals"] else None
+
+    def factors(self, log_rates, domestic, *, dispersion, rho):
+        """Learn from known matches how many draws tables made from these rates miss."""
+        shares = draw_shares(log_rates, self._levels, dispersion=dispersion, rho=rho)
+        drawn, low = self._goals[:, 0] == self._goals[:, 1], self._goals.max(axis=1) <= 1
+        hits = np.column_stack((drawn & low, drawn & ~low)).astype(float)
+        tie = self._decided & ~domestic
+        league = _fit(shares[domestic], hits[domestic], self._weights[domestic])
+        second = _fit(
+            shares[tie].sum(axis=1, keepdims=True),
+            hits[tie].sum(axis=1, keepdims=True),
+            self._weights[tie],
+        )
+        return DrawFactors(*league.tolist(), *second.tolist())
diff --git a/src/zucai/predict/goal_pricing/version_parameters.py b/src/zucai/predict/goal_pricing/version_parameters.py
index 686320d..983525a 100644
--- a/src/zucai/predict/goal_pricing/version_parameters.py
+++ b/src/zucai/predict/goal_pricing/version_parameters.py
@@ -88,8 +88,9 @@ def validate_version_parameters(document, expected_version=None):
         or VERSION.fullmatch(document["model_version"]) is None
         or (expected_version is not None and document["model_version"] != expected_version)
         or not isinstance(trial, dict)
-        or trial.keys() - {"use_absence_counts", "widen"} != TRIAL_FIELDS
+        or trial.keys() - {"use_absence_counts", "widen", "draws"} != TRIAL_FIELDS
         or type(trial.get("widen", True)) is not bool
+        or type(trial.get("draws", False)) is not bool
         or (
             "use_absence_counts" in trial
             and (
````

## 附三 测试

新文件，存成 `tests/test_t275_draws.py`。SHA-256 `c6fc4448d1ad25a8bd63c163c311fbc7b6c165eb382bdb6c64f4a1c433e71abf`。

````python
"""T275: draws the score table misses are learned from known results, and only there."""

import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from test_t157_model import _row
from test_t157_motivation import match, result
from test_t164_model import Corpus, Personnel
from zucai.predict.base import utc
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.model import (
    FULL_METRIC_PROFILE,
    LEGACY_METRIC_PROFILE,
    fit,
    score_matrix,
)
from zucai.predict.goal_pricing.selection import select_parameters
from zucai.predict.goal_pricing.t164_model import VARIANTS, CandidateFold, Trial
from zucai.predict.goal_pricing.t164_replay import freeze_then_replay
from zucai.predict.goal_pricing.t164_selection import AXES, FULL_BASE_COORDINATES, tune_trials
from zucai.predict.goal_pricing.t182_selection_audit import comparison_plan
from zucai.predict.goal_pricing.t275_draws import (
    RIDGE,
    DrawFactors,
    DrawHistory,
    _fit,
    draw_shares,
)
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory
from zucai.predict.goal_pricing.version_parameters import validate_version_parameters

FROZEN = Path("data/model/goal_pricing_t164-pre.json")
FACTORS = DrawFactors(low=0.03, high=0.12, tie=-0.25)


@pytest.mark.parametrize("dispersion", [1.0, 1.25])
@pytest.mark.parametrize("rho", [-0.02, 0.0, 0.05, -3.0, 3.0])
def test_shares_are_the_tables_own_diagonal(dispersion, rho):
    rates = np.log(np.random.default_rng(275).uniform(0.05, 5, (60, 2)))
    levels = np.log(np.linspace(0.9, 1.9, len(rates)))
    shares = draw_shares(rates, levels, dispersion=dispersion, rho=rho)
    for pair, level, share in zip(rates, levels, shares, strict=True):
        table = score_matrix(
            *np.exp(pair), league_mean=np.exp(level), dispersion=dispersion, rho=rho
        )
        diagonal = np.diag(table)
        assert share == pytest.approx([diagonal[:2].sum(), diagonal[2:].sum()], abs=1e-12)


def test_factors_move_the_diagonal_and_keep_every_other_score_in_proportion():
    table = score_matrix(1.6, 1.1, league_mean=1.3, dispersion=1.0, rho=-0.015)
    before, off = table.copy(), ~np.eye(10, dtype=bool)
    for domestic, decided, expected in (
        (True, False, [0.03, 0.03, *[0.12] * 8]),
        (True, True, [0.03, 0.03, *[0.12] * 8]),  # A league match never follows the tie rule.
        (False, True, [-0.25] * 10),
    ):
        moved = FACTORS.apply(table, domestic, decided)
        assert moved.sum() == pytest.approx(1)
        kept = moved[off] / table[off]
        assert np.ptp(kept) < 1e-12
        assert np.log(np.diag(moved) / np.diag(table) / kept[0]) == pytest.approx(expected)
        assert np.array_equal(table, before)
    assert FACTORS.apply(table, False, False) is table
    assert DrawFactors(0.0, 0.0, 0.0).apply(table, True, False) == pytest.approx(table)


def test_known_factors_are_recovered_and_little_evidence_moves_little():
    rng = np.random.default_rng(9)
    shares = np.column_stack((rng.uniform(0.12, 0.25, 4000), rng.uniform(0.02, 0.1, 4000)))
    truth = np.array([0.04, 0.15])
    raised = shares * np.exp(truth)
    observed = raised / (1 - shares.sum(axis=1) + raised.sum(axis=1))[:, None]
    assert _fit(shares, observed, np.full(4000, 1e5)) == pytest.approx(truth, abs=1e-4)
    few = _fit(shares[:40], observed[:40], np.ones(40))
    assert (np.abs(few) < np.abs(truth) / 2).all() and (few > 0).all() and RIDGE == 20
    assert _fit(np.empty((0, 2)), np.empty((0, 2)), np.empty(0)).tolist() == [0, 0]


CUP, ROUND = "欧协联", "3rd Qualifying Round"


def _history(first, *, extra=(), schedule=None):
    known = [first, *extra]
    schedule = schedule or MotivationSchedule([], {})
    return DrawHistory([], np.empty((0, 2)), np.empty(0), [], known, schedule)


def test_only_a_decided_first_match_known_in_time_counts():
    second = match("second", 13, CUP, 1, 2, ROUND)
    at = utc(second["kickoff_utc"])
    first = result(match("first", 6, CUP, 2, 1, ROUND), 2, 1)
    assert _history(first).decided_first_leg(second, at)["match_id"] == "first"
    for name, other, clock in (
        ("a drawn first match", {**first, "home_goals": 1}, at),
        ("the same side at home twice", {**first, "home_id": 1, "away_id": 2}, at),
        ("another round", {**first, "round_name": "2nd Qualifying Round"}, at),
        ("another competition", {**first, "league": "欧罗巴"}, at),
        ("over forty days before", {**first, "kickoff_utc": at - timedelta(days=41)}, at),
        ("the result came too late", {**first, "available_utc": at}, at),
        ("a forecast made before it", first, utc(first["available_utc"])),
        ("the match itself", {**second, **first, "match_id": "second"} | second, at),
    ):
        assert _history(other).decided_first_leg(second, clock) is None, name
    assert _history({**first, "kickoff_utc": at - timedelta(days=40)}).decided_first_leg(second, at)


def test_numbered_rounds_friendlies_and_matches_without_a_round_are_no_ties():
    for label in (
        "Group Stage - 3",
        "Group B - 4",
        "League Stage - 5",
        "Regular Season - 7",
        "Friendlies 1",
        "World: Friendly International",
        None,
    ):
        first = result(match("first", 6, CUP, 2, 1, label), 2, 1)
        second = match("second", 13, CUP, 1, 2, label)
        assert _history(first).decided_first_leg(second, utc(second["kickoff_utc"])) is None
    # Rows usually carry no round themselves. The schedule's stored one serves both.
    first, second = result(match("first", 6, CUP, 2, 1), 0, 3), match("second", 13, CUP, 1, 2)
    rounds = {"first": ROUND, "second": ROUND.upper()}
    stored = _history(first, schedule=MotivationSchedule([first, second], {}, rounds))
    assert stored.decided_first_leg(second, utc(second["kickoff_utc"]))["away_goals"] == 3


def test_the_latest_of_two_first_matches_decides():
    old = result(match("old", 3, CUP, 2, 1, ROUND), 4, 0)
    late = result(match("late", 6, CUP, 2, 1, ROUND), 1, 1)
    second = match("second", 13, CUP, 1, 2, ROUND)
    at = utc(second["kickoff_utc"])
    assert _history(old, extra=[late]).decided_first_leg(second, at) is None
    late["home_goals"] = 2
    assert _history(old, extra=[late]).decided_first_leg(second, at)["match_id"] == "late"


def _cup(index, *, home, away, days, goals, label=ROUND):
    row = _row(0, datetime(2025, 8, 1, tzinfo=UTC) + timedelta(days=days))
    return {
        **row,
        "match_id": f"cup:{index}",
        "league": CUP,
        "home_id": home,
        "away_id": away,
        "home_goals": goals[0],
        "away_goals": goals[1],
        "round_name": label,
    }


# Every pair of cup matches is one tie: the first is decided, the second never level.
TIES = [
    _cup(2 * i + leg, home=1 + (i + leg) % 2, away=2 - (i + leg) % 2, days=8 * i + leg, goals=goals)
    for i in range(8)
    for leg, goals in enumerate(((2, 1), (3, 1)))
]
LEVEL = [
    {**_row(i), "home_goals": 2, "away_goals": 2} if i % 3 == 0 else _row(i) for i in range(24)
]


def _fold(rows, cutoff, **changes):
    baseline = replace(fit(rows, cutoff, BASELINE), **changes)
    return CandidateFold(
        rows,
        baseline,
        cutoff,
        MotivationSchedule([], {}),
        {},
        technical=TechnicalFormHistory(rows, Corpus()),
        personnel=Personnel(),
    )


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("widen", [True, False])
def test_the_switch_only_reshapes_draws_after_one_shared_fit(variant, widen):
    target = _row(25)
    cutoff = target["kickoff_utc"] - timedelta(hours=5)
    second = _cup(99, home=2, away=1, days=74.5, goals=(0, 0))
    first = _cup(98, home=1, away=2, days=70, goals=(1, 0))
    single = {**second, "match_id": "cup:100", "round_name": "Final"}
    fold = _fold([*LEVEL, *TIES, first], cutoff)
    off = Trial(variant, 6, False, 0, "goals", "lineup", 3, widen=widen)
    on = replace(off, draws=True)
    targets = [target, second, single]
    plain, drawn = fold.predict(off, targets), fold.predict(on, targets)
    assert fold.fit(on) is fold.fit(off)
    factors = fold.draw_factors(on)
    # A third of these league matches ended 2:2, and no second match of a tie was level.
    assert factors.high > 0 > factors.tie
    for before, after, domestic, decided in zip(
        plain, drawn, (True, False, False), (False, True, False), strict=True
    ):
        expected = factors.apply(np.asarray(before["score_matrix"]), domestic, decided)
        assert np.asarray(after["score_matrix"]) == pytest.approx(expected, abs=1e-15)
        receipt = after["t164_fit"].pop("draw_factors")
        assert receipt == asdict(factors) and after["t164_fit"] == before["t164_fit"]
        leg = after["t164_inputs"].pop("decided_first_leg", None)
        assert leg == (
            {"match_id": "cup:98", "home_goals": 1, "away_goals": 0} if decided else None
        )
        assert after["t164_inputs"] == before["t164_inputs"]
    assert plain[2] == drawn[2]  # An ordinary cup match keeps its table.
    # What these factors correct is the table as it is priced, so each width learns its own.
    assert factors != fold.draw_factors(replace(on, widen=not widen))


def test_nothing_from_the_target_or_the_future_teaches_the_factors():
    target, trial = _row(25), Trial("t164-b", 6, False, 0, "goals", "lineup", 3, draws=True)
    cutoff = target["kickoff_utc"] - timedelta(hours=5)
    past = [*LEVEL, *TIES]
    later = [{**_row(i), "home_goals": 5, "away_goals": 5} for i in range(25, 40)]
    baseline = fit(past, cutoff, BASELINE)

    def factors(rows, official=None):
        return CandidateFold(
            rows,
            baseline,
            cutoff,
            MotivationSchedule([], {}),
            {},
            official=official,
            technical=TechnicalFormHistory(past, Corpus()),
            personnel=Personnel(),
        ).draw_factors(trial)

    learned = factors(past)
    assert learned == factors([*past, *later]) == factors(past, official=[*past, *later])
    # Without a cup match there is nothing to learn for ties, and the league factors stand alone.
    assert factors(LEVEL).tie == 0
    assert (factors(LEVEL).low, factors(LEVEL).high) == (learned.low, learned.high)


def test_the_selection_asks_last_and_drops_it_only_for_harm():
    assert AXES[-1] == ("draws", (True, False))
    for harm, kept in ((0.0004, True), (0.0006, False)):
        chosen, _, rounds = tune_trials(Trial, lambda ts, h=harm: [3 + h * t.draws for t in ts])
        assert all(trial.draws is kept for trial in chosen.values())
        assert [r["coordinate"] for r in rounds[-2:]] == ["draws", "draws"]


@pytest.mark.parametrize(
    ("profile", "tried"),
    [(FULL_METRIC_PROFILE, [True, False]), (LEGACY_METRIC_PROFILE, [False])],
)
def test_the_real_selection_tries_both_and_old_profiles_only_without(tmp_path, profile, tried):
    class Replay:
        trial_type = Trial
        metric_profile = profile

        def prepare_technical(self):
            return {}

        def fixtures(self, start, end):
            return [dict(match_id="one", kickoff_utc=start + timedelta(days=1))]

        def score_base(self, folds, candidates):
            return [3.0] * len(candidates)

        def score_candidates(self, folds, parameters, candidates):
            return [3.0] * len(candidates)

    end = datetime(2026, 12, 6, tzinfo=UTC)
    selected, _, _ = freeze_then_replay(Replay(), tmp_path, end, select_only=True)
    last = selected["candidate_rounds"][-2:]
    assert [r["coordinate"] for r in last] == ["draws", "draws"]
    assert all([t["config"]["draws"] for t in r["trials"]] == tried for r in last)
    assert {c["draws"] for c in selected["candidates"].values()} == {tried[0]}


def test_files_frozen_before_the_switch_stay_without_it():
    document = json.loads(FROZEN.read_text(encoding="utf-8"))
    trial = Trial(**document["selected_configuration"])
    assert trial.draws is False and "draws" not in document["selected_configuration"]
    validate_version_parameters(document)
    chosen = {**document["selected_configuration"], "draws": True}
    validate_version_parameters({**document, "selected_configuration": chosen})
    for wrong in (1, "true", None):
        with pytest.raises(ValueError):
            validate_version_parameters(
                {**document, "selected_configuration": {**chosen, "draws": wrong}}
            )
        with pytest.raises(ValueError):
            replace(trial, draws=wrong)


def test_the_selection_audit_shows_the_table_with_and_without():
    parameters, history = select_parameters(
        lambda candidates: [p.half_life_days for p in candidates],
        coordinates=FULL_BASE_COORDINATES,
    )
    for draws in (True, False):
        trial = Trial("t164-b", 10, True, 3, "both", "lineup", 10, draws=draws)
        pair = comparison_plan(parameters, trial, history, neutral_empty=True)["draws"]
        assert (pair.use.trial.draws, pair.without.trial.draws) == (True, False)
        assert pair.enabled is draws and pair.use.fit_key() == pair.without.fit_key()
        assert replace(pair.use.trial, draws=False) == pair.without.trial
````

老测试里两个假的候选各加一个字段。SHA-256 `90c66ed466518beadd03523c52f5929ddbd76ce65f22e0bfde5dd4b8e65a0f6b`。

````diff
diff --git a/tests/test_t164_replay.py b/tests/test_t164_replay.py
index 7580d4e..108a03a 100644
--- a/tests/test_t164_replay.py
+++ b/tests/test_t164_replay.py
@@ -42,6 +42,7 @@ class Trial:
     player_half_life_days: int
     use_absence_counts: bool = True
     widen: bool = True
+    draws: bool = False
 
 
 def _fixture(mid, kickoff):
diff --git a/tests/test_t164_selection.py b/tests/test_t164_selection.py
index 0c25b90..6c0492e 100644
--- a/tests/test_t164_selection.py
+++ b/tests/test_t164_selection.py
@@ -27,6 +27,7 @@ class Trial:
     player_half_life_days: int
     use_absence_counts: bool = True
     widen: bool = True
+    draws: bool = False
 
 
 def test_fixed_sections_do_not_reuse_selection_rows():
````
