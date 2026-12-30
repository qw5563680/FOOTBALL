# T268 新模型三处：各联赛分高低，杯赛的主场不再学反，进球总数不再猜得太极端

## 来源

- **各联赛分高低**：T236 把这一层做成了默认关着的开关，正式量过（[#541](https://github.com/qw5563680/FOOTBALL/pull/541) ），「进不进新模型」一直留着等所有者定，就是 T236「以后要补」里的 T236-2。本单接它。所有者 12-26 01:08–01:09（语音，服务器抄件）说过为什么要有这一层：「他原本是在英冠的联赛的排第一，啊，升到了英超的联赛，那肯定不可能会是排第一的。两个水平本来就不一样。」「模型必须具备有去审查呃不同能力的球队比赛，」
- **杯赛的主场学反了**：审查窗口 12-29 06:15 查杯赛时发现的。Claude 接着量了十几种改法，结果在附一。
- **进球总数猜得太极端**：Claude 12-29 上午查「新模型有没有哪几层收得太紧」，把猜错的地方拆成几份，查出来的。审查窗口另写一套程序，拿每天那个模型、23 个月的老比赛复核，结论一样（附一）。
- **所有者还没点头。** 要问的就一句：这三处进新模型、放进大考里考，行不行。点头了才交给 Codex。正式模型（现在每天报的那个）要不要也开，是另外一件，本单不开，以后单独问。

**它帮我们比赔率多知道什么**：不给模型加新东西，是把学歪的地方扳正。庄家不会以为拜仁去踢业余队是因为「德国杯的主场吃亏」；我们的模型现在就是这么以为的。

## 大白话

1. **毛病一：不知道联赛有高低。** 模型给每支队打一个分，所有队放在一起比，没踢过的队都当成中等。英冠第一名升上英超，它照样当成很强；德国的业余队，它当成中等队。
2. **毛病二：杯赛的主场学反了。** 德国杯头两轮，业余队总在自己主场踢德甲队，老是输。模型分不清「这队弱」和「德国杯的主场吃亏」，就学成了后一种：现在它以为德国杯主队进球要打七四折、西班牙国王杯打六九折。前几轮看着没事，到了后几轮两支德甲队碰上，它照样扣主队的分。罗马杯赛主场踢维罗纳反过来，它给得太多。
3. **毛病三：进球总数猜得太极端。** 模型给每支队两个分：会不会进球、会不会丢球，各学各的。于是它以为有的队场场大比分，有的队场场闷平。真实里，各队差得多的是强弱，一场一共进几个差得很少。它猜得比同赛事平均高最多的那十分之一场，平均猜 3.85 个，真的只进了 3.41 个；低最多的那十分之一，猜 2.34 个，真的有 2.57 个。
4. **改法一**（T236 已经写好，关着）：一支队的分 ＝ 它那个联赛的水平 ＋ 它自己比联赛平均强多少，两样一起从比分里学。
5. **改法二**（新加，十几行）：每个赛事学自己的主场，但是往大家的平均靠。踢得多、看得准的联赛几乎不动；场次少、对手又不对等的杯赛，被拉回正常。学术上叫分层收缩，和现在给球队打分时「没把握就往中间靠」是同一个办法。
6. **改法三**（新加，十来行）：强弱照旧学；「这支队的比赛进球多不多」单独往中间靠，靠得紧一些。踢得多、确实不一样的队照样学得出来，五大联赛没有变差。
7. **开多大，大考自己挑**：三处都从「开着」起步，关着也是候选，关着明显更准就关掉。最后的报告里各有一行「用／不用」差多少。
8. **每天的预测一个数不变**：正式模型还是老的五个参数，走老的那段程序。毛病三正式模型一样有，本单不动它（「以后要补」）。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（Claude 拿附二的参考改法一张一张试过）：
   - 贴在主干 `344f80f0` 上、贴在「主干＋马上要装的八张」上、贴在主干和 #562、#563、#564、#566、#572、#573、#575、#577、#578、#579、#580、#582、#583、#585、#586 各自合起来的样子上，都不撞。T260、T265、T267 的参考改法也叠得上。
   - **T264**（`t164_replay.py` 引入那几行）、**T263-1**（`t182_selection_audit.py` 那张对照表）各撞一处，都是挨着加行。谁后合并，谁先把主干合进来、两边都留。Claude 把 T264、T263-1 的参考改法各和本单的叠在一起，跑过两边的新测试，都过。
2. **数法**：下面的「差」都是每场对数损失，改后减改前，负数是更准；方括号是按周整块重抽样的 95% 范围，和大考用的是同一套。「比分」是大考挑参数用的那个 31 档。
3. **实现者拿不拿得到数据**：新测试都是现造的小样本。真库上的数由核对窗口核。

## 现状（主干 `344f80f0`，行号用 `grep -n` 取的）

1. `model.py` 第 525–592 行 `_fit_strength`：每个赛事一项进球多少、一项主场（第 544 行），两项都**没有约束**（第 568 行只罚球队的攻防）。第 621–692 行 `_fit_level_strength`（T236）多一层联赛水平，主场那一项一样没有约束。
2. 学出来的主场，拿数据 `872a2f0f`（12-29 06:32）、截到 12-29 07:00 算的（不带技术数据），主队进球的倍数：

   | 赛事 | 倍数 | 赛事 | 倍数 |
   | --- | --- | --- | --- |
   | 挪威杯 | 0.48 | 意大利杯 | 1.61 |
   | 西国王杯 | 0.69 | 日天皇杯 | 1.72 |
   | 法国杯、瑞典杯 | 0.71 | 英社区盾 | 2.40 |
   | 德国杯 | 0.74 | 法超杯 | 2.53 |

   联赛都在 1.08 到 1.40 之间。低的那几个，头几轮总是弱队在主场；高的那几个，总是强队在主场，或者一共没踢几场。
3. 新模型用不上 T236 那一层：`fit`、`fit_pair` 的 `level_sd` 是单独的参数（第 1020、1036 行），`prepare_fold`（`t164_context.py` 第 442 行）和大考（`t164_replay.py` 第 790 行）都不传。
4. 库里没见过的队，`GoalPricing.predict_score_matrix`（第 849 行）会用它那个赛事的联赛水平，`t157_model.py` 第 78–79 行、`formal.py` 第 128–129 行还是当 0。
5. 参数只认五个键：正式的参数文件（`daily.py` 第 57、146 行）、新模型的版本文件（`version_parameters.py` 第 31、118 行）。
6. 球队的攻、防各自按 0.3 往 0 收，两样互不相干（`model.py` 第 568 行、第 621–692 行同一处）。拆开看，等于「攻防之和的一半」（这支队的比赛进球多不多）和「攻防之差的一半」（强不强）用了一样的宽度，都是 0.3÷√2＝0.21。老比赛里：猜的强弱每差 1，真的差 0.94；猜的总数每差 1，真的只差 0.66（附一）。
7. 大考挑基础参数：`selection.py` 第 20–46 行，一个坐标一个坐标挑，相差不到 0.0005 取离起点最近的；新模型的格子在 `t164_selection.py` 第 17–20 行。

## 范围

### 甲、拟合（`model.py`）

- 新加 `LevelParameters`，是 `Parameters` 的子类，多三个数：`level_sd`（联赛水平那一层的宽度）、`home_sd`（各赛事主场往平均收的宽度）、`open_sd`（一支队「攻防之和的一半」的宽度）。**0 就是关。** 默认 0.5、0.1、0.1，是大考起步用的数。`Parameters` 自己一个字不改，还是五个。
- `fit`、`fit_pair` 不传 `level_sd` 时，用参数里带的；传了，照传的（`level_trial` 在用）。
- `_fit_level_strength` 多一个 `home_sd`：目标函数加一项 ½·`home_sd`⁻²·Σ（各赛事的主场 − 它们的平均）²。平均本身不约束。
- 再多一个 `open_sd`：目标函数加一项 ½·κ·Σ（攻＋防）²，κ＝（`open_sd`⁻² − 2·`shrink`⁻²）÷4。攻、防是球队自己的偏差，不含联赛水平。这样「攻防之和的一半」的宽度正好是 `open_sd`，「攻防之差的一半」还是 `shrink`÷√2，一点不变。它是**代替**原来那一份，不是在上面再加一道；`open_sd` 比 0.21 宽时 κ 是负的，也照算，解还是唯一的。
- 三个数各开各的，只开一个也要能跑。不开 `level_sd` 时没有联赛那一层，分组和各组水平都是空的。
- 三个都是 0，走 `_fit_strength`，那个函数一个字不动。

### 乙、没见过的队，三处用同一个数（`t157_model.py`、`formal.py`）

- 照 `predict_score_matrix`：这场的赛事有自己的联赛水平，就用它；没有，用 0。「没见过」的记号照旧。

### 丙、大考怎么挑（`selection.py`、`t164_selection.py`、`t164_replay.py`、`t182_selection_audit.py`、`t164_report.py`）

- 完整口径的格子后面加三样：`level_sd` 取 0、0.15、0.3、0.5、0.9（T236 定的那五档）；`home_sd` 取 0、0.05、0.1、0.2；`open_sd` 取 0、0.05、0.1、0.15。起点是 `LevelParameters()`。老口径一个字不变。
- 挑的规矩不改：还是比分 31 档的损失，相差不到 0.0005 取离起点最近的。
- 顶到边要写出来：`level_sd` 选中 0.15 或 0.9，`home_sd` 选中 0.05 或 0.2，`open_sd` 选中 0.05 或 0.15。选中 0 不算顶边，「用／不用」那张表会写。
- 「用／不用」那张表加三行：「联赛水平分层」「各赛事主场往平均收」「各队开放程度往平均收」，写法照换帅折扣、换季折扣那两行。
- 报告里「重新选长期实力的五个参数」改成「八个参数」（只改完整口径那一句）。

### 丁、版本文件（`version_parameters.py`）

- 完整口径的版本文件，参数可以是五个，也可以是八个；三个新键少一个都不收。老口径只收五个。读出来时照键的多少给对应的类。

### 戊、文档

- `docs/ARCHITECTURE.md` 的「T236 联赛水平分层」一节：写上新模型从参数里带、主场往平均收和开放程度往平均收是怎么一回事、正式模型三样都不开；完整版选参那一句加这三样。

## 不做

- **正式模型不开。** 不改 `daily.py`、`data/model/` 下任何文件、`absence_replay.py` 里大考拿来对照的那一组参数。大考的对照 `t148-v1` 必须还是每天在跑的那个。
- 不做「同一个联赛的两队在杯赛碰上，就照联赛的主场算」。试过（附一），收 0.1 以后再加它，分不出更好，多一条规矩、多几十行程序。
- 不给每个赛事的「进球多少」也加约束。试过，联赛的比分反而差一点点。
- 不分赛事定 `open_sd`，不收「联赛水平」那一层的攻防之和，不动「拉开程度」那个数。都试过，见附一。
- 不按球队分主场强弱，不动中立场，不动近况、动力、球员那几样。
- 不在挑参数那一段（2025-08 到 2026-06）和留出那一段（2026-07 起）上试任何东西；附一的数全部取自 2025-08 以前。
- 报告里不加新表。T236「以后要补」写过「最终报告固定加英超、欧冠两行和升降级那张表」，查过以后改成这样：报告本来就一个赛事一节（`t164_report.py` 第 159–161、379 行），英超、欧冠都在里面；国内杯赛合起来一行、刚升降级的球队一行，考完由 Claude 拿 `predictions.jsonl` 另算（每行带着 `level_change`）。
- 赔率不进模型；不发请求；不改数据库。

## 怎么交

- 分支 `codex/T268-level-and-home`；PR 标题 `【AI交接】T268: 新模型给联赛分高低，杯赛主场和进球总数往平均收`。一个 PR。
- **所有者点头以后开工**，从最新的主干开。附二是参考改法，附三是测试，可以照搬，也可以写得更简单；验收照本单。
- 不动工作流文件，DeepSeek 能合。合并后派一班 `operation=predict`（正式预测要和改前一样）。`t164-pre` 试算走老口径，碰不到这三样，不用派。
- 能整张退：不写新文件、不改存档、不改参数文件。
- **要在大考试跑（T245）以前装好**，试跑和真跑中间不许变。
- **数据补齐以后，起点再量一遍；规矩现在就定死。** 0.5、0.1、0.1 是拿眼下这份库挑的，5,521 场国内杯赛里有 4,844 场至少一队没有联赛记录。会改老比赛的还有几样：队名大单（T237-3）、各国联赛的比分（T197-2）、接口写错的名单（T261-1）、升降级附加赛那一栏（T264）、中立场和东道主的名单。装上以后，这些队大多会连上，学出来的会变。所以这几样**都**装完、大考试跑以前，量一次就够，免得量完又变。核对窗口拿 `trial-scripts/T268/` 的脚本，用同样的老比赛（2023-01 到 2025-07）把 `home_sd` 0.05、0.1、0.2，`level_sd` 0.3、0.5、0.9 和 `open_sd` 0.05、0.1、0.15 再量一遍（一次只动一样，别的两样用默认的）。挑法：看「全部」那一行（去掉女子东亚锦标赛 18 场）的比分 31 档损失，最小的就是新起点；和现在的起点差不到 0.0005，不动。变了，Claude 开一张只改这三个默认数的小单。不看挑参数那一段，也不看留出那一段。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附三的测试全过；老测试一条不用改。要动老测试，在 PR 里逐条说明为什么。
2. 下面几样各有测试：三个都是 0，和正式模型逐位相同；`level_sd` 从参数里带和单独传，逐位相同；弱队总在主场的杯赛，不收时学成吃亏，收了以后和联赛差不多；收的是往平均、不是往 0；开了 `open_sd`，各队的攻防之和收窄、攻防之差几乎不动；`open_sd` 是代替原来那一份，填 0.3÷√2 和不开是同一个解；导数对、解是最小的；没见过的队三处同一个数；挑参数从开着起步、明显更差才关；版本文件五个、八个键各认各的。
3. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、整库（核对窗口合并前做，断网）

1. **正式预测**：最新那一批，改前改后逐字节一样；`t148-v1`、参数指纹 `e37857b8…` 不变。
2. **新模型真的开了**：拿最新的存档、截到当时，照完整口径和默认的八个参数准备一折。贴：分了几组；附一那几个杯赛和五大联赛的主场倍数；各队「攻防之和的一半」「攻防之差的一半」散开多少，改前改后；正在卖、或者 30 天以内要踢的国内杯赛，两队都有联赛记录的，改前改后各报多少（只看差多少，不看谁对谁错）。
3. **用时和内存**：同一折，五个参数和八个参数各多久。Claude 在本机量的：前两样一起开，准备一折从 30 秒左右变成 38 秒左右（十几个老周次各量一遍，取中间那个数），内存没多；第三样每次拟合再多 0.2 秒。推的：T245 量过，大考挑基础参数一周要 77 到 184 秒（31 个候选）；加了这三样是 44 个候选，每个多三四秒，一周多三分钟上下，49 周一共多两个半小时上下，走接力那一段。「用／不用」多三对，一周多五六分钟，十台机器分，每台多半小时上下。接力那一段多出来的超过四个小时，停下来报给 Claude。
4. **独立重算**：抽 20 场，另写一套求解（不看 PR 的写法），每个概率最多差 0.0001。
5. 整套测试没过的 0。

### 丙、合并以后（Claude）

- 确认运行成功，正式模型的版本、参数指纹不变，该报的每场都报了，和上一班同场比没有因为这张单变的。回执。
- 大考报告出来以后：选中哪一档、有没有顶边、「用／不用」差多少，讲给所有者。

## 以后要补

- **正式模型要不要也改**：毛病三它一样有，毛病一、二也有。改了就是一个新版本，成绩从头数（`docs/PROMOTION-PROTOCOL.md` 第 7 节），大考拿来对照的也得跟着换。它过一个多月就要让位，所以先不动，大考以后单独问所有者；所有者想早改，就单独排一件。
- **很多杯赛球队还没有联赛记录**：附一的 5,521 场国内杯赛里，两队都没有的 3,774 场。各国低级别联赛（T197-2）、队名大单（T237-3）装上以后，它们会分到自己的联赛，照「怎么交」最后一条再量一遍。
- **下一届世预赛南美区开踢以前**，再看一次它的主场（附一）：那边主场是真的强，被收平了。眼下不碍事，库里最后一场是 2025-09-09，留出那一段一场都没有。
- **八月的杯赛**，「最后踢的那个联赛」是上一季的：刚升、刚降的队，头几场还算在老联赛里，踢上几场就过来了。照 T236 定的 400 天，没另改。
- **杯赛、欧战里只有一边查得到球员出场记录的比赛，底子是不是还把那一边估低**：量「知道真首发能好多少」的时候看见的（审查窗口 2026-12-30，2024 年 1 月到 2025 年 7 月，底子照本单）。这样的比赛 478 场，其中不是联赛的 312 场；这 312 场里，光告诉模型「这边有、那边没有」，胜平负就准 0.0134、比分准 0.0150，好处不是首发带来的。可那两格带着「谁后来晋级了」的影子，不能让非联赛自己学；同样只告诉「有没有」，换成借联赛学到的数，就没有好处了（胜平负差了 0.0001、比分差了 0.0004）。本单、低级别联赛（T197-2）、队名大单（T237-3）都装上以后，拿同一批比赛再看一眼，还有剩的再单独写。脚本在 `trial-scripts/LATE/review-window/`。
- **英超最近两个赛季**：T236 正式量的时候，分层让英超 2025-26 赛季差了一点（每场 +0.006），前三个赛季是变准的，五个赛季合起来更准。大考以后按赛季再看一眼，照实讲。

## 附一：写单时试过的（Claude，2026-12-29；全部断网）

### 前两处：各联赛分高低，主场往平均收

**怎么量的**：和 T236 参考块同一个路子。2023-01 到 2025-07，每月 1 号截一次、往后猜当月，31 个月 35,480 场；只用截点前已经知道的比分，不带技术数据和伤停；数据提交 `6e72847bc60d15d3c8b71191329874c2b8f78502`（12-29 05:59）。训练里没有一行晚于截点。「现在」＝正式模型那五个参数、不分层。每格前一个数是胜平负、后一个是比分 31 档，都是每场损失的差，负数＝更准；方括号是按周整块重抽样的 95% 范围。

| 哪些比赛 | 场 | 只加联赛分层（0.5） | 再加主场往平均收（0.1） |
| --- | ---: | --- | --- |
| 全部 | 35,480 | −0.0065 [−0.0079, −0.0052]／−0.0088 [−0.0107, −0.0070] | −0.0086 [−0.0113, −0.0062]／−0.0107 [−0.0137, −0.0079] |
| 联赛 | 24,660 | −0.0025 [−0.0033, −0.0016]／−0.0043 [−0.0054, −0.0033] | −0.0025 [−0.0034, −0.0016]／−0.0039 [−0.0051, −0.0029] |
| 其中五大联赛 | 4,571 | −0.0027 [−0.0048, −0.0005]／−0.0056 [−0.0081, −0.0029] | −0.0026 [−0.0048, −0.0004]／−0.0050 [−0.0075, −0.0023] |
| 三个欧战 | 1,856 | −0.0176 [−0.0244, −0.0110]／−0.0142 [−0.0233, −0.0054] | −0.0187 [−0.0261, −0.0114]／−0.0149 [−0.0242, −0.0058] |
| 国家队 | 1,923 | −0.0084 [−0.0140, −0.0031]／−0.0097 [−0.0175, −0.0023] | −0.0096 [−0.0158, −0.0035]／−0.0095 [−0.0182, −0.0015] |
| **国内杯赛** | 5,521 | −0.0179 [−0.0245, −0.0119]／−0.0251 [−0.0349, −0.0160] | −0.0218 [−0.0293, −0.0150]／−0.0291 [−0.0404, −0.0187] |
| 其中两队同一个联赛 | 489 | −0.0240 [−0.0376, −0.0113]／−0.0409 [−0.0589, −0.0221] | −0.0345 [−0.0534, −0.0162]／−0.0573 [−0.0810, −0.0328] |
| 其中两队不同联赛 | 188 | −0.0463 [−0.0764, −0.0201]／−0.0417 [−0.0800, −0.0060] | −0.0555 [−0.0922, −0.0240]／−0.0506 [−0.0964, −0.0098] |

- **主队每 100 场赢几场**：同一个联赛的两队在杯赛碰上，真的赢 45.6，现在算 42.0，只加分层 42.7，再加主场往平均收 44.0。不同联赛的，真的 37.2，现在 34.7，改后 36.1。法国杯真的 29，现在 26，改后 29；德国杯真的 35，现在 20，改后 27；意大利杯真的 54，现在 65，改后 61。日天皇杯真的 61，现在 63，改后 56，这一个收过头了一点。
- **学出来的主场倍数**（截到 2025-07-01）：德国杯 0.76 → 1.08，西国王杯 0.64 → 1.04，意大利杯 1.52 → 1.27，日天皇杯 1.71 → 1.48，法国杯 0.73 → 0.82，挪威杯 0.46 → 0.67；英超 1.17、德甲 1.22 不变，西甲 1.29 → 1.27，别的联赛最多动 0.02。
- **上表「全部」那一行，第二列比第一列多出来的 0.0020，一大半来自一个小赛事**：2023-12 的女子东亚锦标赛 18 场，它的主场倍数只从加权 3 场里学，学成了 0.10。去掉这 18 场，「主场往平均收」给全部比赛带来的是 −0.0009／−0.0006。
- **收了以后变坏的赛事**：50 场以上的 65 个赛事一个一个看过（审查窗口先看的，Claude 拿自己的数重算，一样）。真变坏的只有世预赛南美区 80 场，胜平负每场 +0.040 [+0.004, +0.073]：主队每 100 场真的赢 53.8，只分层算 54.7，收了算 45.6。日职、英足总杯、欧洲杯也在坏的一侧，每场只差 0.0003 到 0.006。明显变好的是挪威杯（−0.032）、德国杯（−0.019）。

**带技术数据再量一遍**：本机一份带技术数据的旧库（数据到 12-06 前后），2023-12、2024-03、08、10、12、2025-01、02、04 八个月 9,772 场，训练里 1.0 万到 1.8 万场有技术数据。

| 哪些比赛 | 场 | 加联赛分层 | 在它上面再加主场往平均收 |
| --- | ---: | --- | --- |
| 全部 | 9,772 | −0.0074 [−0.0113, −0.0041]／−0.0094 [−0.0146, −0.0051] | −0.0049／−0.0054（多半来自女子东亚锦标赛；去掉它和国内杯赛是 −0.0007／−0.0008） |
| 联赛 | 6,687 | −0.0009／−0.0028 [−0.0050, −0.0006] | −0.0002／+0.0001 |
| 国内杯赛 | 1,711 | −0.0256／−0.0289 | −0.0005 [−0.0035, +0.0018]／−0.0011 [−0.0071, +0.0032] |
| 其中两队同一个联赛 | 155 | −0.0336／−0.0675 | −0.0074 [−0.0252, +0.0093]／−0.0122 |

方向一样；场次少，第二列多半分不清是不是真的更准。

**新模型本身，在老周次上走一遍**：上面两张表量的是「长期实力」那一层。新模型在它上面还有近况、动力、技术数据、球员好几层，会不会把好处吃掉？拿带参考改法的程序，照大考那样一周一折地走：14 个老周次（2024-08-26、2024-09-23、2024-10-28、2024-12-02、2024-12-16、2025-01-06、2025-01-13、2025-02-03、2025-02-24、2025-03-31、2025-04-21、2025-05-12、2025-06-16、2025-07-07）3,898 场，两个候选都用挑参数的起点。每格是两样都开减现在，前胜平负、后比分 31 档，负数＝更准。

| 哪些比赛 | 场 | 候选 a | 候选 b | 候选 b，近况、动力、对手修正全开 |
| --- | ---: | --- | --- | --- |
| 全部 | 3,898 | −0.0153／−0.0222 | −0.0087 [−0.0142, −0.0045]／−0.0131 [−0.0196, −0.0074] | −0.0090／−0.0141 |
| 联赛 | 2,847 | −0.0030／−0.0076 | −0.0016 [−0.0037, +0.0005]／−0.0043 [−0.0069, −0.0018] | −0.0017／−0.0050 |
| 其中五大联赛 | 626 | −0.0051／−0.0148 | −0.0028 [−0.0078, +0.0029]／−0.0078 [−0.0127, −0.0022] | −0.0032／−0.0083 |
| **国内杯赛** | 742 | −0.0508／−0.0550 | −0.0309 [−0.0528, −0.0102]／−0.0370 [−0.0611, −0.0103] | −0.0315／−0.0391 |
| 其中两队都有联赛记录的 | 144 | −0.0628／−0.0778 | −0.0579 [−0.1036, −0.0082]／−0.0797 [−0.1206, −0.0329] | −0.0603／−0.0854 |
| 三个欧战 | 104 | −0.0286／−0.0452 | −0.0052 [−0.0313, +0.0171]／−0.0032 [−0.0437, +0.0442] | −0.0058／−0.0040 |

好处没有被吃掉。候选 b 每场三个概率里动得最多的那个，平均动 3.2 个点，九成场次在 8.1 个点以内。**这些周是手挑的**，特意多挑了杯赛多的周，所以「全部」那一行比平常偏大；只用来看方向，不拿来挑参数。场次太少没列的：国家队 34 场。

**前两处试过、没选的**（同样 31 个月；都是和「分层 0.5＋主场收 0.1」比，正数＝不如它）：

| 做法 | 结果 |
| --- | --- |
| 不分层，只把主场往平均收 | 全部 +0.0058／+0.0083，国内杯赛 +0.0152／+0.0209。两样要一起 |
| 主场不收；同一个联赛的两队在杯赛碰上，照联赛的主场算 | 国内杯赛 +0.0033／+0.0023；只看那 489 场是 −0.0015／−0.0022，分不出来 |
| 收了 0.1，再加上面那一条 | 国内杯赛 −0.0001／−0.0007，分不出来 |
| 每个赛事的「进球多少」也往平均收 | 国内杯赛 −0.0003／−0.0006，联赛 +0.0002／+0.0009 |
| 只收联赛以外的赛事 | 国内杯赛一样，联赛 +0.0002／+0.0002 |
| 收得更紧（0.05） | 那 489 场 −0.0034／−0.0045，国内杯赛合起来 +0.0025／+0.0051：总由强队主场的那几个收过头 |
| 收得更松（0.2） | 国内杯赛 +0.0016／+0.0011，联赛 0.0000／−0.0002 |
| 分层开到 0.9 | 全部 +0.0001／+0.0002；国家队的比分 +0.0040，联赛的比分 −0.0005 |

起点定 0.5 和 0.1 就是照这张表来的。连「现在」在内一共比了 23 种，挑一种来报数，会偏好看一点；到底值多少，看大考。

**别人怎么说**：van Ours 和 van Tuijl（2024）拿荷兰 2004-05 到 2022-23 的 317 场职业队杯赛，和同样两队同一季的联赛比：主队赢 44% 对 47%，照赔率算主场便宜都是 0.07，结论是杯赛和联赛的主场差不多大（Tinbergen Institute Discussion Paper 2024-044/V，<https://papers.tinbergen.nl/24044.pdf> ）。和这里的假设一致。

### 第三处：进球总数猜得太极端

**怎么量的**：每月 1 号截一次、往后猜当月，2023-01 到 2025-07 共 31 个月 35,476 场；用本机一份带技术数据的旧库（数据到 12-06 前后），所以比上面少 4 场。只看长期实力那一层，底子是本单前两处都开。

**怎么查出来的**：把猜的进球拆成三份，再拿真的进球去对，猜得刚好的话每份的系数都该是 1。「开放」＝两队合起来，比这个赛事平常多进还是少进几个；「悬殊」＝两队差得越多、总数越大的那一份；「赛事之间」＝这个赛事一般进几个。

| 哪些比赛 | 场 | 开放 | 悬殊 | 赛事之间 |
| --- | ---: | --- | --- | --- |
| 全部 | 35,476 | **0.46 ± 0.03** | 0.89 ± 0.04 | 0.93 ± 0.04 |
| 联赛 | 24,656 | **0.51 ± 0.03** | 0.99 ± 0.08 | 0.96 ± 0.05 |
| 国内杯赛 | 5,521 | **0.39 ± 0.05** | 0.86 ± 0.08 | 0.72 ± 0.07 |

就是「开放」这一份散得太开，散了一倍。审查窗口另写一套程序，拿每天那个模型、23 个月 26,631 场复核：总数那一半 0.49 ± 0.03，强弱那一半 1.01 ± 0.02，一样；它还分出来，五大联赛是 0.82 ± 0.09，比别的赛事准得多，提醒不能一刀切。

**改了以后**：每格前一个数是比分 31 档，后一个是总进球 8 档，都是每场损失的差（改后减「前两处都开」），负数＝更准；方括号是比分的 95% 范围。胜平负几乎不动：全部比赛在哪一档都不超过 ±0.0001。

| 哪些比赛 | 场 | 0.15 | **0.1** | 0.07 | 0.05 |
| --- | ---: | --- | --- | --- | --- |
| 全部 | 35,476 | −0.0029 [−0.0035, −0.0024]／−0.0030 | −0.0047 [−0.0057, −0.0037]／−0.0048 | −0.0049 [−0.0063, −0.0035]／−0.0050 | −0.0041 [−0.0058, −0.0025]／−0.0042 |
| 联赛 | 24,656 | −0.0018 [−0.0022, −0.0015]／−0.0019 | −0.0035 [−0.0043, −0.0027]／−0.0036 | −0.0039 [−0.0052, −0.0026]／−0.0040 | −0.0032 [−0.0048, −0.0016]／−0.0032 |
| 其中五大联赛 | 4,571 | −0.0006 [−0.0012, 0.0000]／−0.0005 | −0.0007 [−0.0022, +0.0010]／−0.0005 | +0.0005 [−0.0022, +0.0031]／+0.0008 | +0.0026 [−0.0010, +0.0061]／+0.0031 |
| 国内杯赛 | 5,521 | −0.0077 [−0.0095, −0.0055]／−0.0077 | −0.0110 [−0.0147, −0.0073]／−0.0110 | −0.0115 [−0.0159, −0.0066]／−0.0116 | −0.0113 [−0.0164, −0.0056]／−0.0114 |
| 三个欧战 | 1,856 | −0.0031 [−0.0067, +0.0001]／−0.0032 | −0.0041 [−0.0103, +0.0018]／−0.0042 | −0.0036 [−0.0113, +0.0041]／−0.0037 | −0.0028 [−0.0116, +0.0059]／−0.0029 |
| 国家队 | 1,923 | −0.0024 [−0.0059, +0.0006]／−0.0026 | −0.0017 [−0.0086, +0.0049]／−0.0022 | +0.0008 [−0.0081, +0.0095]／0.0000 | +0.0031 [−0.0069, +0.0132]／+0.0022 |

- **「五大联赛」没有变差**，因为它是在学的时候往中间靠：一支队踢得多、数据又全，就学得出自己的样子；没踢几场的，才靠得多。审查窗口担心的一刀切（学完再把总数乘 0.5）会让五大联赛的比分差 0.0022。
- **它猜得比同赛事平均高最多的那十分之一场**：现在平均猜 3.85 个，真的 3.41 个；改后猜 3.65，真的 3.43。低最多的那十分之一：现在猜 2.34，真的 2.57；改后猜 2.50，真的 2.56。
- 定 0.1，不定 0.07：两档在全部比赛上只差 0.0002，0.07 起五大联赛开始变差。31 个月里 30 个月是变准的（差的那个月是 2024-07，+0.0026）。

**新模型本身，在老周次上走一遍**（和上面第二张大表同一种走法，14 个老周次 3,898 场；每格是改后减「前两处都开」）：

| 哪些比赛 | 场 | 候选 b | 候选 b，近况、动力、对手修正全开 |
| --- | ---: | --- | --- |
| 全部 | 3,898 | −0.0005／−0.0050 [−0.0077, −0.0021]／−0.0054 | −0.0004／−0.0055 [−0.0081, −0.0027]／−0.0061 |
| 联赛 | 2,847 | −0.0004／−0.0038 [−0.0063, −0.0019]／−0.0042 | −0.0004／−0.0044 [−0.0069, −0.0027]／−0.0049 |
| 其中五大联赛 | 626 | −0.0001／−0.0017 [−0.0063, +0.0028]／−0.0019 | +0.0003／−0.0017 [−0.0062, +0.0026]／−0.0024 |
| 国内杯赛 | 742 | −0.0008／−0.0126 [−0.0207, −0.0016]／−0.0133 | −0.0007／−0.0123 [−0.0202, −0.0015]／−0.0132 |
| 三个欧战 | 104 | +0.0005／+0.0181 [−0.0179, +0.0449]／+0.0165 | +0.0001／+0.0171 [−0.0188, +0.0435]／+0.0157 |

- 方向和上面一样。14 周里 11 周变准；变差的三周是 2024-09-23（+0.0003）、2025-04-21（+0.0023）、2025-07-07（+0.0169，103 场）。最后那一周差在 4 场女子东亚锦标赛和 8 场欧罗巴资格赛上（两样加起来就比整周多出来的还多），那一周的联赛 58 场是变准的。「三个欧战」那一行变差也是差在这一周的资格赛，场次太少，说不准；上面 31 个月 1,856 场欧战是变准的（−0.0041）。
- 每场猜的总进球平均动 0.098 个，九成在 0.219 个以内，最多 1.06 个。
- 再收到 0.07，和 0.1 分不大出来：全部比赛的比分差 −0.0007 [−0.0018, +0.0004]（候选 b）、−0.0011 [−0.0022, −0.0001]（全开那一档）；五大联赛 −0.0005 [−0.0038, +0.0029]。长期实力那一层上 0.07 起五大联赛开始变差，照旧定 0.1；0.05、0.15 都在大考的候选里。
- 「近况」拆成「和」「差」两栏，没有另外的好处：都收 0.1 的时候，比分差 +0.0005 [−0.0006, +0.0016]（候选 b）、−0.0002 [−0.0013, +0.0007]（全开那一档）。
- 这 14 周是手挑的，只看方向，不拿来挑参数。

**别人怎么说**：Heuer 和 Rubner（2009）量德甲 1995-96 到 2007-08：把运气扣掉以后，各队每场净胜球的方差是 0.22，各队每场「进球加丢球」的方差只有 0.03，攻强的队守得也强，相关 0.71；英超的相关是 0.85，样子一样；原话说各队的总进球只差 "only a few percent"（arXiv:0803.0614v4，表 II）。照他们的数折算（Claude 折的），强弱的宽度约 0.16，开放的宽度约 0.06。0.3÷√2＝0.21 对强弱还过得去，对开放太宽。

**一起试过、没选的**（同样 31 个月，都是和「只收 0.1」比，正数＝不如它；胜平负一栏，后面几栏是比分 31 档）：

| 做法 | 胜平负，全部 | 全部 | 联赛 | 五大联赛 | 国内杯赛 |
| --- | --- | --- | --- | --- | --- |
| 「联赛水平」那一层的「攻防之和」也单独收，宽度 0.1 | +0.0002 [0.0000, +0.0003] | −0.0004 [−0.0008, +0.0002] | +0.0003 [0.0000, +0.0006] | +0.0003 [−0.0002, +0.0009] | −0.0024 [−0.0041, −0.0006] |
| 同上，宽度 0.2 | +0.0001 [0.0000, +0.0002] | −0.0002 [−0.0005, +0.0001] | +0.0002 [0.0000, +0.0003] | +0.0002 [−0.0001, +0.0004] | −0.0013 [−0.0023, −0.0003] |
| 「拉开程度」那个数只拉强弱，不拉总数（审查窗口提的），加在 0.1 上面 | **+0.0004 [+0.0001, +0.0007]** | −0.0008 [−0.0017, +0.0002] | −0.0001 [−0.0010, +0.0007] | +0.0009 [−0.0004, +0.0022] | −0.0045 [−0.0081, −0.0007] |
| 不收 0.1，只用上一条 | +0.0003 [0.0000, +0.0006] | +0.0013 [+0.0003, +0.0024] | +0.0015 [+0.0007, +0.0024] | +0.0001 [−0.0014, +0.0015] | +0.0016 [−0.0024, +0.0055] |

- 头两行只有国内杯赛好一点，联赛反而差一点点，合起来不到大考认的 0.0005，不值得多一个数。
- 第三行比分好一点，但是胜平负变差，差得清清楚楚，不要。
- 「近况」那一层把「攻」「防」两栏拆成「和」「差」两栏、各学各的：在新模型上试的，数写在上面那张表底下，看不出另外的好处，也不做。

### 参考改法和脚本

**参考改法本身**：新测试 19 条全过；碰得到的 62 份测试文件 771 条，没过的 0，老测试一条没改；`ruff check`、`ruff format --check` 都过。故意改坏 49 处，46 处被抓到；另外 3 处改了也不影响结果（没开分层时多分一次用不上的组；求解的两把尺子，只影响快慢）。T264、T263-1 的参考改法各和它叠在一起，连同两边的新测试和 T236 的测试跑过（62 条、74 条），都过。整套测试没跑。

**用时**：核对窗口 12-26 在整库上量过 T236 那一层（#541 评论 8092850748）：一次拟合，不开 1.55 秒，0.5 是 4.95 秒，0.9 是 6.78 秒。前两样一起开，本机量的在 2.8 到 7.5 秒之间，不开 0.8 到 1.5 秒；再开第三样，同一折各跑一遍是 3.1 秒变 3.3 秒。

脚本在试做脚本分支 `trial-scripts/T268/`：`home4.py` 到 `home8.py`（前两处的几趟量法）、`sum7.py` 和 `sum8.py`（汇总）、`now.py`（现在学成什么样）、`try_full.py`（新模型本身）、`mut.py`（故意改坏）；第三处在 `open/` 下：`parts.py`（把猜错的拆成三份）、`open1.py` 和 `open2.py`（31 个月）、`new1.py`（新模型本身）、`sum.py`（汇总）、`remeasure.py`（装上以后再量一遍起点，「怎么交」最后一条用它）。

## 附二：参考改法

底子是主干 `344f80f0`，`git apply` 贴得上。照它做、改得更简单都行，验收看行为。SHA-256 `4c84cd5aea2ad8c4671cafea37c6014df40f7eedc09d71982c88b11bbe35aae7`，451 行。

```diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 34542a5..098a4b3 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -3449,11 +3449,18 @@ dates 模式逐份读取各日期原件自己的 sidecar 抓取时间；均作
 `imported_utc` 继续使用本次证据执行截点。前者记录原始观察，后者记录本次实际重放，不能互相替代。
 检查端、数据库结构及证据核对规则不变；全部重放只在临时副本执行。
 
-## T236 联赛水平分层（默认关）
+## T236 联赛水平分层、T268 主场和开放程度往平均收（正式模型不开）
 
-进球定价的 `fit` 和 `fit_pair` 接受单独的 `level_sd`，默认值为 0，沿用原来的球队拟合和 500 步上限。
-它不进正式参数文件，每日预测和新模型都没有打开它。宽度为正时，球队攻、防各由组的水平和球队自己的偏差相加，
-前者按 `level_sd`、后者按 `shrink` 向零收缩，一起求解，最多 3,000 步。赛事进球水平和主场优势仍单独估计。
+进球定价的 `fit` 和 `fit_pair` 接受单独的 `level_sd`，不传时用参数里带的。正式模型的五个参数里没有它，
+照旧走原来的球队拟合和 500 步上限。宽度为正时，球队攻、防各由组的水平和球队自己的偏差相加，
+前者按 `level_sd`、后者按 `shrink` 向零收缩，一起求解，最多 3,000 步。赛事进球水平仍单独估计。
+
+完整版的参数类 `LevelParameters` 多三个宽度：`level_sd` 默认 0.5，`home_sd` 和 `open_sd` 默认 0.1，
+0 表示关闭，由选参窗口挑选。三个都是 0 时，结果和正式模型逐位相同。
+`home_sd` 把各赛事的主场优势往它们的平均收缩，平均本身不受约束。杯赛前几轮常由弱队主场，
+只看那几场分不出是主队弱还是主场吃亏。
+`open_sd` 是球队自己的攻防之和一半的宽度，说的是这支队的比赛进球多不多。只用 `shrink` 时它和攻防之差的一半
+一样宽，都是 `shrink` 除以根号二，而真实里各队差得多的是强弱。开了以后它按 `open_sd` 收缩，攻防之差的宽度不变。
 
 每折只从截点前可见的训练行分组。取最近 400 天踢得最多的国内联赛，场数相同取最近踢过的。
 这段时间没有国内联赛时，取最后踢过的国内联赛。从没踢过国内联赛的队取踢得最多的赛事，并列也取最近的。
@@ -3654,7 +3661,8 @@ GitHub 每小时的请求额度是**整个仓库共用**的。每次自己还原
 赛事名和球队名要和库里一字不差，对不上的规则不起作用也不报错；体检第 9 项会报对不上的。
 
 完整版修正层沿用所选半衰期、换帅与换季折扣。教练证据不足为未知，单列指示并不降权。
-杯赛归类同时接受登记赛事的全名与库存简称，未知分类及缺轮次单列。选参按原窗口，只为完整版加 1095 和 1460 天候选。
+杯赛归类同时接受登记赛事的全名与库存简称，未知分类及缺轮次单列。选参按原窗口，只为完整版加 1095 和 1460 天候选，
+以及联赛水平分层、主场往平均收、开放程度往平均收的宽度。
 最终报告记录数据提交及前提证据，在选参窗逐项对比覆盖和用／不用的四种得分。旧版路径保留既有默认参数和特征口径。
 
 回放和每日计算共用 `t164_context.prepare_fold`。同级别近况沿 T157 的 6、10、15、20 场窗口，
diff --git a/src/zucai/predict/goal_pricing/formal.py b/src/zucai/predict/goal_pricing/formal.py
index db0cf8c..500692a 100644
--- a/src/zucai/predict/goal_pricing/formal.py
+++ b/src/zucai/predict/goal_pricing/formal.py
@@ -123,10 +123,11 @@ def _team_strengths(row, model, mean_attack, mean_defense):
         "method": "goal_pricing_relative_to_fitted_average",
         "fitted_teams": len(model.team_index),
     }
+    unseen = model.group_strengths.get(row["league"], (0.0, 0.0))
     for side in ("home", "away"):
         index = model.team_index.get(row[f"{side}_id"])
-        attack = float(model.attack[index]) if index is not None else 0.0
-        defense = float(model.defense[index]) if index is not None else 0.0
+        attack = float(model.attack[index]) if index is not None else unseen[0]
+        defense = float(model.defense[index]) if index is not None else unseen[1]
         fields[f"{side}_attack_index"] = 100 * exp(attack - mean_attack)
         fields[f"{side}_defence_index"] = 100 * exp(mean_defense - defense)
         fields[f"{side}_expected_goals"] = row[f"expected_{side}_goals"]
diff --git a/src/zucai/predict/goal_pricing/model.py b/src/zucai/predict/goal_pricing/model.py
index 1557df1..dbf7729 100644
--- a/src/zucai/predict/goal_pricing/model.py
+++ b/src/zucai/predict/goal_pricing/model.py
@@ -70,6 +70,28 @@ class Parameters:
             raise ValueError("进球定价参数无效")
 
 
+@dataclass(frozen=True)
+class LevelParameters(Parameters):
+    """The full version adds three pulls toward a shared level. Zero switches one off.
+
+    The formal model keeps the five fields above, so its files and numbers stay as they are.
+    """
+
+    level_sd: float = 0.5
+    home_sd: float = 0.1
+    open_sd: float = 0.1
+
+    def __post_init__(self):
+        super().__post_init__()
+        widths = (self.level_sd, self.home_sd, self.open_sd)
+        if not np.isfinite(widths).all() or min(widths) < 0:
+            raise ValueError("进球定价参数无效")
+
+
+def read_parameters(values):
+    return (LevelParameters if "level_sd" in values else Parameters)(**values)
+
+
 def _finite(value):
     if isinstance(value, (int, float, np.number)) and np.isfinite(value):
         return float(value)
@@ -618,9 +640,21 @@ def _level_groups(data):
     return {team: group(i) for team, i in data.team_index.items()}
 
 
-def _fit_level_strength(data, parameters, weights, level_sd, *, minimize=minimize):
-    """Fit team deviations and group means jointly, with independent Gaussian priors."""
-    groups = _level_groups(data)
+def _fit_level_strength(
+    data, parameters, weights, level_sd, home_sd=0.0, open_sd=0.0, *, minimize=minimize
+):
+    """Fit team deviations and group means jointly, with independent Gaussian priors.
+
+    With home_sd, each competition's home advantage is pulled toward their common mean.
+    In a cup the weaker side often hosts, so its own few matches cannot tell a weak host
+    from a home disadvantage.
+
+    With open_sd, the mean of a team's attack and defense has that width of its own. It
+    says how many goals the team's matches see, and teams differ in it far less than in
+    strength. The width of half their difference stays shrink / sqrt(2).
+    """
+    # Without the group layer every team shares one group that the bounds hold at zero.
+    groups = _level_groups(data) if level_sd else dict.fromkeys(data.team_index, "")
     names = sorted(set(groups.values()))
     index = {name: i for i, name in enumerate(names)}
     n, g, k = len(groups), len(names), len(data.league_index)
@@ -630,7 +664,10 @@ def _fit_level_strength(data, parameters, weights, level_sd, *, minimize=minimiz
     attacks, defenses, leagues, at_home = data.attack, data.defense, data.leagues, data.home
     goal = mix_targets(data.actual, data.earned, parameters.mix).T.ravel()
     stop = 2 * (n + g)
-    penalty = np.repeat([parameters.shrink**-2, level_sd**-2], [2 * n, 2 * g])
+    group_penalty = level_sd**-2 if level_sd else 1.0
+    penalty = np.repeat([parameters.shrink**-2, group_penalty], [2 * n, 2 * g])
+    home_penalty = home_sd**-2 if home_sd else 0.0
+    open_penalty = (open_sd**-2 - 2 * parameters.shrink**-2) / 4 if open_sd else 0.0
     weight_sum = weights.sum()
     means = np.bincount(leagues, weights=weights * goal) / np.bincount(leagues, weights=weights)
     initial = np.r_[np.zeros(stop), np.log(np.maximum(means, 1e-5)), np.zeros(k)]
@@ -664,6 +701,8 @@ def _fit_level_strength(data, parameters, weights, level_sd, *, minimize=minimiz
 
     curvature = coordinate_sums(weights * np.exp(log_rates(initial)))
     curvature[:stop] += penalty
+    curvature[: 2 * n] += open_penalty
+    curvature[stop + k :] += home_penalty
     scales = np.sqrt(weight_sum / np.maximum(curvature, 1e-12))
 
     def likelihood(x):
@@ -671,12 +710,21 @@ def _fit_level_strength(data, parameters, weights, level_sd, *, minimize=minimiz
         log_rate = log_rates(x)
         rates = np.exp(log_rate)
         prior = penalty * x[:stop]
-        loss = (weights @ (rates - goal * log_rate) + 0.5 * (prior @ x[:stop])) / weight_sum
+        gap = x[stop + k :] - x[stop + k :].mean()
+        both = x[:n] + x[n : 2 * n]
+        loss = weights @ (rates - goal * log_rate) + 0.5 * (prior @ x[:stop])
+        loss += 0.5 * home_penalty * (gap @ gap) + 0.5 * open_penalty * (both @ both)
         gradient = coordinate_sums(weights * (rates - goal))
         gradient[:stop] += prior
-        return loss, gradient * scales / weight_sum
-
-    bounds = np.array([(-6, 6)] * stop + [(-14, 5)] * k + [(-6, 6)] * k)
+        gradient[stop + k :] += home_penalty * gap
+        gradient[:n] += open_penalty * both
+        gradient[n : 2 * n] += open_penalty * both
+        return loss / weight_sum, gradient * scales / weight_sum
+
+    group_bounds = (-6, 6) if level_sd else (0, 0)
+    bounds = np.array(
+        [(-6, 6)] * (2 * n) + [group_bounds] * (2 * g) + [(-14, 5)] * k + [(-6, 6)] * k
+    )
     result = minimize(
         likelihood,
         initial / scales,
@@ -689,7 +737,8 @@ def _fit_level_strength(data, parameters, weights, level_sd, *, minimize=minimiz
         raise ValueError(f"球队攻防拟合失败：{result.message}")
     x = result.x * scales
     levels = {name: (float(x[2 * n + i]), float(x[2 * n + g + i])) for name, i in index.items()}
-    return (*totals(x), x[stop : stop + k], x[stop + k :], log_rates(x)), groups, levels
+    strengths = (*totals(x), x[stop : stop + k], x[stop + k :], log_rates(x))
+    return (strengths, groups, levels) if level_sd else (strengths, {}, {})
 
 
 def _adjust_log_rates(log_rates, log_level, dispersion):
@@ -942,8 +991,12 @@ def _fit(
     level_sd,
     on_strength_iterations=None,
 ):
+    if level_sd is None:
+        level_sd = getattr(parameters, "level_sd", 0.0)
     if not np.isfinite(level_sd) or level_sd < 0:
         raise ValueError("联赛水平宽度须为非负有限数")
+    home_sd = getattr(parameters, "home_sd", 0.0)
+    open_sd = getattr(parameters, "open_sd", 0.0)
     if isinstance(rows, PreparedHistory):
         data = rows
         if data.cutoff != utc(cutoff):
@@ -962,9 +1015,9 @@ def _fit(
             return result
 
         options["minimize"] = record
-    if level_sd:
+    if level_sd or home_sd or open_sd:
         strengths, groups, levels = _fit_level_strength(
-            data, parameters, weights, level_sd, **options
+            data, parameters, weights, level_sd, home_sd, open_sd, **options
         )
     else:
         strengths = _fit_strength(data, parameters, weights, **options)
@@ -1017,7 +1070,7 @@ def fit(
     *,
     earned=None,
     coach_changes=None,
-    level_sd=0.0,
+    level_sd=None,
     on_strength_iterations=None,
 ):
     baseline, _ = _fit(
@@ -1033,7 +1086,7 @@ def fit(
     return baseline
 
 
-def fit_pair(rows, cutoff, parameters, *, earned=None, coach_changes=None, level_sd=0.0):
+def fit_pair(rows, cutoff, parameters, *, earned=None, coach_changes=None, level_sd=None):
     """Fit T142 and the fixed-penalty absence candidate with shared team strength."""
     baseline, absences = _fit(
         rows,
diff --git a/src/zucai/predict/goal_pricing/selection.py b/src/zucai/predict/goal_pricing/selection.py
index 2da374d..15abf6a 100644
--- a/src/zucai/predict/goal_pricing/selection.py
+++ b/src/zucai/predict/goal_pricing/selection.py
@@ -4,7 +4,7 @@ import logging
 import math
 from dataclasses import asdict, replace
 
-from zucai.predict.goal_pricing.model import Parameters
+from zucai.predict.goal_pricing.model import LevelParameters, Parameters
 
 LOG = logging.getLogger(__name__)
 COORDINATES = (
@@ -18,7 +18,9 @@ TOLERANCE = 0.0005
 
 
 def select_parameters(score_candidates, *, coordinates=COORDINATES):
-    start = current = Parameters()
+    # The full version starts with its three extra pulls on. They go only when clearly worse.
+    names = {name for name, _ in coordinates}
+    start = current = LevelParameters() if "level_sd" in names else Parameters()
     trials = []
     for index, (name, values) in enumerate((*coordinates, coordinates[0]), start=1):
         LOG.info("T142 选参第 %d 轮 %s，比较 %d 个值", index, name, len(values))
diff --git a/src/zucai/predict/goal_pricing/t157_model.py b/src/zucai/predict/goal_pricing/t157_model.py
index 2a8a2a3..f06f122 100644
--- a/src/zucai/predict/goal_pricing/t157_model.py
+++ b/src/zucai/predict/goal_pricing/t157_model.py
@@ -75,8 +75,10 @@ def _current_baseline(model, fixture):
         level, advantage = model.log_league_rates[league], model.home_advantage[league]
     home = model.team_index.get(fixture["home_id"])
     away = model.team_index.get(fixture["away_id"])
-    attacks = np.array([model.attack[team] if team is not None else 0.0 for team in (home, away)])
-    defenses = np.array([model.defense[team] if team is not None else 0.0 for team in (away, home)])
+    # A team without history takes its competition's group level, as in GoalPricing.
+    unseen = model.group_strengths.get(fixture["league"], (0.0, 0.0))
+    attacks = np.array([model.attack[i] if i is not None else unseen[0] for i in (home, away)])
+    defenses = np.array([model.defense[i] if i is not None else unseen[1] for i in (away, home)])
     strength = attacks + defenses
     competition = np.array([level, level])
     baseline = level + attacks + defenses
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 54e08a2..cb077d3 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -50,9 +50,9 @@ from zucai.predict.goal_pricing.model import (
     FULL_METRIC_PROFILE,
     LEGACY_METRIC_PROFILE,
     AbsenceFitError,
-    Parameters,
     fit_pair,
     prepare,
+    read_parameters,
 )
 from zucai.predict.goal_pricing.neutral_venues import CONFIG as NEUTRAL_VENUES_PATH
 from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
@@ -1092,7 +1092,7 @@ class Replay:
         return [week for week in folds if not _same_team_ablation(first, week[0], trial)]
 
     def shard(self, phase, choice, end, window, feature):
-        parameters = Parameters(**choice["parameters"])
+        parameters = read_parameters(choice["parameters"])
         variants = {key: self.trial_type(**item) for key, item in choice["candidates"].items()}
         primary = choice["primary"]
         trial = variants[primary]
@@ -1526,7 +1526,7 @@ def run(
         def publish(choice, digest):
             nonlocal data_comparisons
             selected = choice["candidates"][choice["primary"]]
-            parameters = Parameters(**choice["parameters"])
+            parameters = read_parameters(choice["parameters"])
             trial = worker.trial_type(**selected)
             document = dict(
                 schema_version=1,
diff --git a/src/zucai/predict/goal_pricing/t164_report.py b/src/zucai/predict/goal_pricing/t164_report.py
index a0c7e36..53f4bac 100644
--- a/src/zucai/predict/goal_pricing/t164_report.py
+++ b/src/zucai/predict/goal_pricing/t164_report.py
@@ -308,7 +308,7 @@ def render(summary, manifest):
         "",
         f"只用选参窗口挑出 `{primary}`。选定文件 SHA256 `{manifest['selection_sha256']}`。",
         (
-            "`t164-base` 用完整球队指标计算应得进球，并重新选长期实力的五个参数。"
+            "`t164-base` 用完整球队指标计算应得进球，并重新选长期实力的八个参数。"
             "近况窗口与球员分量从两个完整版候选开始计入。"
             if manifest.get("metric_profile") == FULL_METRIC_PROFILE
             else "`t164-base` 沿用 t148-v1 的计算，只重新选长期实力的五个参数。"
diff --git a/src/zucai/predict/goal_pricing/t164_selection.py b/src/zucai/predict/goal_pricing/t164_selection.py
index b29609d..d015b4c 100644
--- a/src/zucai/predict/goal_pricing/t164_selection.py
+++ b/src/zucai/predict/goal_pricing/t164_selection.py
@@ -17,6 +17,9 @@ VARIANTS = ("t164-a", "t164-b")
 FULL_BASE_COORDINATES = (
     ("half_life_days", (*COORDINATES[0][1], 1095, 1460)),
     *COORDINATES[1:],
+    ("level_sd", (0.0, 0.15, 0.3, 0.5, 0.9)),
+    ("home_sd", (0.0, 0.05, 0.1, 0.2)),
+    ("open_sd", (0.0, 0.05, 0.1, 0.15)),
 )
 
 # Each coordinate is evaluated on the same selection matches and frozen once.
@@ -102,9 +105,19 @@ def choose_candidate(selected, losses):
 
 
 def selection_edges(parameters):
-    fields = {"half_life_days", "coach_discount", "season_discount"}
-    return [
-        dict(parameter=field, value=getattr(parameters, field))
-        for field, candidates in FULL_BASE_COORDINATES
-        if field in fields and getattr(parameters, field) in (min(candidates), max(candidates))
-    ]
+    fields = {
+        "half_life_days",
+        "coach_discount",
+        "season_discount",
+        "level_sd",
+        "home_sd",
+        "open_sd",
+    }
+    edges = []
+    for field, candidates in FULL_BASE_COORDINATES:
+        # A width of zero means switched off. The comparison table shows that case.
+        used = [value for value in candidates if value]
+        value = getattr(parameters, field)
+        if field in fields and value in (min(used), max(used)):
+            edges.append(dict(parameter=field, value=value))
+    return edges
diff --git a/src/zucai/predict/goal_pricing/t182_selection_audit.py b/src/zucai/predict/goal_pricing/t182_selection_audit.py
index e5cf2ec..bd259f3 100644
--- a/src/zucai/predict/goal_pricing/t182_selection_audit.py
+++ b/src/zucai/predict/goal_pricing/t182_selection_audit.py
@@ -27,6 +27,9 @@ _MISSING_EVIDENCE = {
     "strict_training_weighted_absence": "缺可知时间早于训练截点的补录伤停名单",
     "coach_discount": "缺能确认换帅并定位折扣范围的教练历史",
     "season_discount": "缺截点前可用的旧赛季赛果",
+    "level_sd": "缺截点前可用的历史赛果",
+    "home_sd": "缺截点前可用的历史赛果",
+    "open_sd": "缺截点前可用的历史赛果",
     "half_life": "缺截点前可用的历史赛果",
 }
 
@@ -111,17 +114,21 @@ def comparison_plan(parameters, trial, base_trials, *, neutral_empty):
             replace(weighted, captured_training_only=True),
             False,
         )
-    for key, label in (("coach_discount", "换帅折扣"), ("season_discount", "换季折扣")):
-        scores = _last_round_scores(base_trials, key)
+    for key, label, off in (
+        ("coach_discount", "换帅折扣", 1.0),
+        ("season_discount", "换季折扣", 1.0),
+        ("level_sd", "联赛水平分层", 0.0),
+        ("home_sd", "各赛事主场往平均收", 0.0),
+        ("open_sd", "各队开放程度往平均收", 0.0),
+    ):
+        scores = {n: loss for n, loss in _last_round_scores(base_trials, key).items() if n != off}
         active = getattr(parameters, key)
-        tested = (
-            active if active != 1 else min((n for n in scores if n != 1), key=scores.__getitem__)
-        )
+        tested = active if active != off else min(scores, key=scores.__getitem__)
         result[key] = Comparison(
             f"{label}（{tested:g}／关闭）",
             replace(chosen, parameters=replace(parameters, **{key: tested})),
-            replace(chosen, parameters=replace(parameters, **{key: 1.0})),
-            active != 1,
+            replace(chosen, parameters=replace(parameters, **{key: off})),
+            active != off,
         )
     scores = _last_round_scores(base_trials, "half_life_days")
     for days in FULL_BASE_COORDINATES[0][1]:
@@ -193,6 +200,9 @@ def _availability(target, inputs, training, neutral_venues):
         "strict_training_weighted_absence": backfilled_training,
         "coach_discount": bool(teams & changed_teams),
         "season_discount": bool(teams & previous_season),
+        "level_sd": bool(teams & clubs),
+        "home_sd": bool(teams & clubs),
+        "open_sd": bool(teams & clubs),
         "half_life": bool(teams & clubs),
     }
 
diff --git a/src/zucai/predict/goal_pricing/version_parameters.py b/src/zucai/predict/goal_pricing/version_parameters.py
index 8731a8c..c0d13b7 100644
--- a/src/zucai/predict/goal_pricing/version_parameters.py
+++ b/src/zucai/predict/goal_pricing/version_parameters.py
@@ -11,7 +11,7 @@ from zucai.predict.goal_pricing.model import (
     FULL_METRIC_PROFILE,
     LEGACY_METRIC_PROFILE,
     METRIC_PROFILES,
-    Parameters,
+    read_parameters,
 )
 
 DIRECTORY = Path(__file__).resolve().parents[4] / "data/model"
@@ -29,6 +29,7 @@ TRIAL_FIELDS = {
     "player_half_life_days",
 }
 PARAMETER_FIELDS = {"half_life_days", "mix", "shrink", "season_discount", "coach_discount"}
+LEVEL_FIELDS = {"level_sd", "home_sd", "open_sd"}
 FIELDS = {
     "schema_version",
     "algorithm_family",
@@ -76,6 +77,9 @@ def validate_version_parameters(document, expected_version=None):
     if document.get("metric_profile", LEGACY_METRIC_PROFILE) not in METRIC_PROFILES:
         raise ValueError("未知的版本指标清单")
     trial, params = document["selected_configuration"], document["parameters"]
+    parameter_fields = [PARAMETER_FIELDS]
+    if document.get("metric_profile") == FULL_METRIC_PROFILE:
+        parameter_fields.append(PARAMETER_FIELDS | LEVEL_FIELDS)
     if (
         type(document["schema_version"]) is not int
         or document["schema_version"] != 1
@@ -115,7 +119,7 @@ def validate_version_parameters(document, expected_version=None):
         or trial["player_half_life_days"] not in (90, 180, 365)
         or not isinstance(document["weights"], dict)
         or not isinstance(params, dict)
-        or params.keys() != PARAMETER_FIELDS
+        or params.keys() not in parameter_fields
         or any(type(value) not in (int, float) for value in params.values())
         or not isinstance(document["data_commit"], str)
         or re.fullmatch(r"[0-9a-f]{40}", document["data_commit"]) is None
@@ -125,7 +129,7 @@ def validate_version_parameters(document, expected_version=None):
         or re.fullmatch(r"[0-9a-f]{64}", document["selection_sha256"]) is None
     ):
         raise ValueError("版本参数的版本、选定配置或出处无效")
-    Parameters(**params)
+    read_parameters(params)
     return document
 
 
@@ -144,7 +148,7 @@ class VersionParameters:
 
     @property
     def parameters(self):
-        return Parameters(**self.document["parameters"])
+        return read_parameters(self.document["parameters"])
 
     @property
     def metric_profile(self):
```

## 附三：参考测试 `tests/test_t268_level_and_home.py`

SHA-256 `27c8f72759cdc09c910dd802813edfc058aad04290b48934fcf327207d116ee6`，336 行。

```python
"""T268: the full version's three extra pulls. Synthetic fixtures only, no prices."""

from dataclasses import asdict, replace

import numpy as np
import pandas as pd
import pytest

from zucai.predict.goal_pricing import model
from zucai.predict.goal_pricing.formal import _team_strengths
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters, Parameters
from zucai.predict.goal_pricing.selection import COORDINATES, select_parameters
from zucai.predict.goal_pricing.t157_model import _current_baseline
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES, selection_edges
from zucai.predict.goal_pricing.t182_selection_audit import comparison_plan
from zucai.predict.goal_pricing.version_parameters import (
    read_version_parameters,
    validate_version_parameters,
    write_version_parameters,
)

CUT = pd.Timestamp("2026-08-01T12:00Z")
FORMAL = Parameters(half_life_days=730)
OFF = LevelParameters(half_life_days=730, level_sd=0.0, home_sd=0.0, open_sd=0.0)


def _game(league, home, away, age, score):
    kickoff = CUT - pd.Timedelta(days=age)
    return dict(
        league=league,
        home_id=home,
        away_id=away,
        kickoff_utc=kickoff,
        available_utc=kickoff + pd.Timedelta(hours=2),
        home_goals=int(score[0]),
        away_goals=int(score[1]),
        ht_home_goals=int(score[0]) // 2,
        ht_away_goals=int(score[1]) // 2,
    )


@pytest.fixture(scope="module")
def rows():
    """Two divisions with a normal home advantage and a cup that amateurs always host."""
    rng = np.random.default_rng(268)
    result = []
    for league, start in (("德甲", 0), ("德乙", 12)):
        for home in range(12):
            for away in range(12):
                if home != away:
                    gap = 0.03 * (away - home)
                    goals = rng.poisson(np.exp([0.4 + gap, 0.15 - gap]))
                    age = 60 + home * 12 + away
                    result.append(_game(league, start + home, start + away, age, goals))
    for i in range(30):
        goals = rng.poisson([0.5, 3.5])
        result.append(_game("德国杯", 100 + i, i % 24, 30 + i % 3, goals))
    for i in range(6):
        goals = rng.poisson([1.6, 1.1])
        result.append(_game("德国杯", i, 11 - i, 20 + i, goals))
    return result


def _home(fitted, league):
    return fitted.home_advantage[fitted.league_index[league]]


def _numbers(fitted):
    return [
        values.tobytes()
        for values in (
            fitted.attack,
            fitted.defense,
            fitted.log_league_rates,
            fitted.home_advantage,
        )
    ]


def test_formal_parameters_keep_five_fields_and_widths_must_be_valid():
    five = dict(half_life_days=730, mix=0.5, shrink=0.3, season_discount=1.0, coach_discount=1.0)
    assert model.read_parameters(five) == Parameters(**five)
    assert asdict(model.read_parameters(five)) == five
    eight = five | dict(level_sd=0.3, home_sd=0.0, open_sd=0.05)
    assert model.read_parameters(eight) == LevelParameters(**eight)
    assert asdict(model.read_parameters(eight)) == eight
    nan = float("nan")
    for wrong in (dict(level_sd=-0.1), dict(home_sd=nan), dict(open_sd=nan), dict(open_sd=-1)):
        with pytest.raises(ValueError, match="参数无效"):
            LevelParameters(**wrong)
    with pytest.raises(ValueError, match="参数无效"):
        LevelParameters(half_life_days=0)


def test_all_widths_zero_reproduce_the_formal_model_bit_for_bit(rows):
    data = model.prepare(rows, CUT)
    formal, off = model.fit(data, CUT, FORMAL), model.fit(data, CUT, OFF)
    assert _numbers(formal) == _numbers(off)
    assert not off.team_groups and not off.group_strengths
    for fixture in rows[:20] + rows[-20:]:
        assert formal.predict(fixture) == off.predict(fixture)


def test_level_width_in_the_parameters_equals_the_separate_switch(rows):
    data = model.prepare(rows, CUT)
    switch = model.fit(data, CUT, FORMAL, level_sd=0.5)
    inside = model.fit(data, CUT, replace(OFF, level_sd=0.5))
    assert _numbers(switch) == _numbers(inside)
    assert switch.team_groups == inside.team_groups and inside.group_strengths
    # An explicit switch still wins, zero included. The offline T236 trial relies on it.
    closed = model.fit(data, CUT, replace(OFF, level_sd=0.5), level_sd=0.0)
    assert _numbers(closed) == _numbers(model.fit(data, CUT, FORMAL)) and not closed.team_groups


def test_cup_hosted_by_the_weaker_side_no_longer_learns_a_home_disadvantage(rows):
    data = model.prepare(rows, CUT)
    free, pulled = (
        model.fit(data, CUT, replace(OFF, level_sd=0.5, home_sd=width)) for width in (0.0, 0.1)
    )
    assert _home(free, "德国杯") < -0.3 < 0.2 < _home(pulled, "德国杯")
    for league in ("德甲", "德乙"):
        assert abs(_home(pulled, league) - _home(free, league)) < 0.06

    def chance(fitted, league):
        fixture = dict(league=league, home_id=3, away_id=8)
        return fitted.predict(fixture)["probabilities"]["had"]["h"]

    # The same two clubs in the cup, against their own league match as the yardstick.
    assert chance(free, "德国杯") < chance(free, "德甲") - 0.2
    assert chance(pulled, "德国杯") == pytest.approx(chance(pulled, "德甲"), abs=0.02)


def test_home_pull_also_works_without_the_group_layer(rows):
    data = model.prepare(rows, CUT)
    pulled = model.fit(data, CUT, replace(OFF, home_sd=0.1))
    assert _home(pulled, "德国杯") > _home(model.fit(data, CUT, FORMAL), "德国杯") + 1
    assert not pulled.team_groups and not pulled.group_strengths


def test_pull_goes_to_the_common_mean_and_not_to_zero(rows):
    data = model.prepare(rows, CUT)
    tight = model.fit(data, CUT, replace(OFF, level_sd=0.5, home_sd=1e-3)).home_advantage
    assert np.ptp(tight) < 2e-3
    assert 0.1 < tight.mean() < 0.4
    wide = model.fit(data, CUT, replace(OFF, level_sd=0.5, home_sd=1e3)).home_advantage
    free = model.fit(data, CUT, replace(OFF, level_sd=0.5)).home_advantage
    np.testing.assert_allclose(wide, free, atol=1e-4, rtol=0)


def _halves(fitted):
    """How open a team's games are, and how strong it is."""
    return (fitted.attack + fitted.defense) / 2, (fitted.attack - fitted.defense) / 2


@pytest.mark.parametrize("level", [0.0, 0.5])
def test_openness_is_pulled_in_while_strength_stays(rows, level):
    data = model.prepare(rows, CUT)
    base = replace(OFF, level_sd=level, home_sd=0.1)
    free, pulled = (model.fit(data, CUT, replace(base, open_sd=width)) for width in (0.0, 0.05))
    # Nobody in the synthetic leagues is more open than the others. What the free fit finds is luck.
    clubs = [data.team_index[team] for team in range(24)]
    for offset in (clubs[:12], clubs[12:]):
        loose, tight = (np.std(_halves(fitted)[0][offset]) for fitted in (free, pulled))
        assert tight < 0.4 * loose
        loose, tight = (np.std(_halves(fitted)[1][offset]) for fitted in (free, pulled))
        assert tight == pytest.approx(loose, rel=0.08)

    def expected(fitted):
        games = [fitted.predict(row) for row in rows[:132]]
        return np.array([[g["expected_home_goals"], g["expected_away_goals"]] for g in games])

    before, after = expected(free), expected(pulled)
    assert np.std(after.sum(axis=1)) < 0.6 * np.std(before.sum(axis=1))
    assert after.sum() == pytest.approx(before.sum(), rel=0.01)


def test_openness_width_replaces_the_shared_prior_instead_of_adding_to_it(rows):
    data = model.prepare(rows, CUT)
    # Two independent priors of width 0.3 already leave the mean of the pair 0.3 / sqrt(2) wide.
    same = model.fit(data, CUT, replace(OFF, open_sd=0.3 / np.sqrt(2)))
    formal = model.fit(data, CUT, FORMAL)
    np.testing.assert_allclose(same.attack, formal.attack, atol=2e-5, rtol=0)
    np.testing.assert_allclose(same.defense, formal.defense, atol=2e-5, rtol=0)
    assert not same.team_groups and not same.group_strengths
    wide, narrow = (
        np.std(_halves(model.fit(data, CUT, replace(OFF, open_sd=width)))[0])
        for width in (0.5, 0.1)
    )
    assert narrow < np.std(_halves(formal)[0]) < wide


@pytest.mark.parametrize(("level", "openness"), [(0.0, 0.1), (0.5, 0.0), (0.5, 0.1), (0.5, 0.4)])
def test_solution_is_a_minimum_of_the_written_objective(rows, level, openness):
    data = model.prepare(rows, CUT)
    params = replace(OFF, level_sd=level, home_sd=0.1, open_sd=openness)
    weights = np.tile(model.training_weights(rows, CUT, params, {}), 2)
    seen = {}

    def record(function, start, **options):
        seen["function"], seen["bounds"] = function, options["bounds"]
        seen["result"] = model.minimize(function, start, **options)
        return seen["result"]

    model._fit_level_strength(data, params, weights, level, 0.1, openness, minimize=record)
    x, function = seen["result"].x, seen["function"]
    free = seen["bounds"][:, 0] < seen["bounds"][:, 1]
    assert free.all() == bool(level)
    rng = np.random.default_rng(268)
    for _ in range(20):
        step = rng.normal(size=len(x)) * free
        assert function(x + 1e-3 * step)[0] > seen["result"].fun < function(x - 1e-3 * step)[0]
        far, small = x + 0.1 * step, 1e-4 * rng.normal(size=len(x)) * free
        slope = (function(far + small)[0] - function(far - small)[0]) / 2
        assert slope == pytest.approx(function(far)[1] @ small, rel=1e-4, abs=1e-10)


def test_unseen_team_takes_the_same_group_level_in_all_three_readers(rows):
    fitted = model.fit(model.prepare(rows, CUT), CUT, LevelParameters(half_life_days=730))
    level = fitted.group_strengths["德乙"]
    assert level != (0.0, 0.0)
    for league, expected in (("德乙", level), ("没练过的杯赛", (0.0, 0.0))):
        for home, away in ((999, 14), (14, 999)):
            fixture = dict(league=league, home_id=home, away_id=away)
            rate, _, _, logs = _current_baseline(fitted, fixture)
            grid = model.score_matrix(
                *np.exp(logs),
                league_mean=np.exp(rate),
                dispersion=fitted.dispersion,
                rho=fitted.rho,
            )
            np.testing.assert_allclose(grid, fitted.predict_score_matrix(fixture), atol=1e-12)
            row = dict(fixture, expected_home_goals=1.0, expected_away_goals=1.0)
            shown = _team_strengths(row, fitted, 0.0, 0.0)
            side = "home" if home == 999 else "away"
            assert shown[f"{side}_default_strength"]
            assert shown[f"{side}_attack_index"] == pytest.approx(100 * np.exp(expected[0]))
            assert shown[f"{side}_defence_index"] == pytest.approx(100 * np.exp(-expected[1]))


def test_full_search_starts_with_all_pulls_on_and_drops_them_only_when_clearly_worse():
    names = [name for name, _ in FULL_BASE_COORDINATES]
    assert names == [*(name for name, _ in COORDINATES), "level_sd", "home_sd", "open_sd"]
    chosen, trials = select_parameters(
        lambda candidates: [0.0] * len(candidates), coordinates=FULL_BASE_COORDINATES
    )
    assert chosen == LevelParameters()
    assert [row["coordinate"] for row in trials][-8:] == ["half_life_days"] * 8
    assert all(asdict(chosen).keys() == row["parameters"].keys() for row in trials)

    def without(margin):
        return select_parameters(
            lambda candidates: [
                -margin * [item.level_sd, item.home_sd, item.open_sd].count(0)
                for item in candidates
            ],
            coordinates=FULL_BASE_COORDINATES,
        )[0]

    assert without(0.0004) == LevelParameters()
    assert without(0.0006) == LevelParameters(level_sd=0.0, home_sd=0.0, open_sd=0.0)
    five, _ = select_parameters(lambda candidates: [0.0] * len(candidates))
    assert five == Parameters()


def test_edges_name_the_widest_and_tightest_width_but_not_the_off_state():
    def edges(**changes):
        found = selection_edges(LevelParameters(**changes))
        return {row["parameter"]: row["value"] for row in found if row["parameter"].endswith("_sd")}

    assert edges() == edges(level_sd=0.0, home_sd=0.0, open_sd=0.0) == {}
    for picked in (
        dict(level_sd=0.9, home_sd=0.05, open_sd=0.15),
        dict(level_sd=0.15, home_sd=0.2, open_sd=0.05),
    ):
        assert edges(**picked) == picked


@pytest.mark.parametrize(
    ("chosen", "tested"),
    [
        (LevelParameters(), (0.5, 0.1, 0.1)),
        (LevelParameters(level_sd=0.0, home_sd=0.0, open_sd=0.0), (0.9, 0.05, 0.15)),
    ],
)
def test_report_compares_each_pull_with_the_same_model_without_it(chosen, tested):
    _, trials = select_parameters(
        lambda candidates: [-item.level_sd + item.home_sd - item.open_sd for item in candidates],
        coordinates=FULL_BASE_COORDINATES,
    )
    trial = Trial("t164-a", 10, True, 3, "both", "expected", 10, use_absence_counts=False)
    plan = comparison_plan(chosen, trial, trials, neutral_empty=True)
    for key, width in zip(("level_sd", "home_sd", "open_sd"), tested, strict=True):
        pair = plan[key]
        assert pair.enabled == bool(getattr(chosen, key))
        assert pair.use.parameters == replace(chosen, **{key: width})
        assert pair.without.parameters == replace(chosen, **{key: 0.0})
        assert pair.use.trial == pair.without.trial == trial


def _version(profile, parameters):
    document = dict(
        schema_version=1,
        algorithm_family="goal-pricing",
        model_version="t164-v99",
        selected_configuration=dict(
            variant="t164-a",
            shrinkage=10,
            opponent_adjusted=True,
            motivation=0,
            form_mode="both",
            personnel_mode="weighted",
            regularization=10,
            player_shrinkage_matches=5,
            player_half_life_days=180,
        ),
        weights={},
        parameters=parameters,
        data_commit="a" * 40,
        source_pr="synthetic",
        selection_sha256="b" * 64,
    )
    return document | (dict(metric_profile=profile) if profile else {})


def test_version_file_carries_the_widths_only_in_the_full_version(tmp_path):
    eight, five = asdict(LevelParameters()), asdict(Parameters())
    path = tmp_path / "version.json"
    write_version_parameters(path, _version(FULL_METRIC_PROFILE, eight))
    assert read_version_parameters("t164-v99", path=path).parameters == LevelParameters()
    for profile in (None, FULL_METRIC_PROFILE):
        assert validate_version_parameters(_version(profile, five))["parameters"] == five
    half = {key: value for key, value in eight.items() if key != "open_sd"}
    for profile, wrong in ((None, eight), (FULL_METRIC_PROFILE, half), (None, half)):
        with pytest.raises(ValueError, match="版本参数"):
            validate_version_parameters(_version(profile, wrong))
```
