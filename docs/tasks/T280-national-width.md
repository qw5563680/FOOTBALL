# T280 新模型：国家队自己一个宽度，强弱差得大、踢得又少，不再照俱乐部那样往中间靠

## 来源

- 所有者 2026-12-31 19:31 在「足球项目」频道说的（服务器抄来的原话）：「告诉经理和审查，前两样办，裁判再量」。「前两样」里的头一样，是频道当天 17:57 讲给所有者听的「国家队：差距放开，再补二十个国家队赛事的老比赛」。本单只做「差距放开」；补老比赛是 T279，另一张单。
- 怎么发现的：12 月 6 日那次重算里，每天在用的那个模型，108 场国家队的比赛每 100 场比赔率多错 6.9（95% 范围 2.5 到 10.6），1,123 场联赛只多错 1.9。Claude 12-31 顺着往里查，找到的就是这一处；审查窗口另写一套量过，方向一样。
- 照 `AGENTS.md`「自动往下走」：单子审过、进了主干就让 Codex 写。用不用，由大考拿数据定。

**它帮我们比赔率多知道什么**：没有多知道什么，是把压得太平的扳回来。庄家不会因为一支国家队一年只踢几场，就把强队当成中等队；我们的模型现在就是这么做的。

## 大白话

1. **模型怎么看一支队**：给每支队打两个分，会不会进球、会不会丢球。踢得少、看不准的，分数往中间靠。靠多紧由一个宽度管，现在所有队共用一个，是照俱乐部联赛定的。
2. **国家队不一样**。强弱差得大：赢四个球以上的，国家队的比赛有 10.9%，联赛只有 5.5%（2023-08 到 2025-07）。踢得又少：库里一支国家队一年中间数 3 场，联赛的队 34 场。踢得越少靠得越紧，强队就报低，弱队就报高。
3. **改法**：国家队自己用一个宽度，起步 0.6，是俱乐部那个（0.3）的两倍。只换这一个数，别的学法一样不改。
4. **谁算国家队**：截点前看得到的比赛里，一半以上是国家队的赛事。成年、青年、女子都算。接口的「国际友谊赛」里混进来几家俱乐部，各踢过一场，还照俱乐部算。
5. **「这支队的比赛进球多不多」那一半不放宽**：那一半由 T268 的 `open_sd` 管，国家队也照旧。放宽的只是强弱。
6. **准了多少**（真程序，2024-01 到 2025-07，每个月只拿以前的比赛学，考下一个月；国家队 1,365 场）：
   - 大考拿来挑宽度的是里面那一层（还没算近况、缺人）：胜平负每 100 场少错 1.04，比分少错 2.16；首选对的从 736 场到 756 场。
   - 最后报出来的，两个候选不一样。`t164-b`：胜平负少错 1.36，比分少错 2.82，733 场到 762 场。`t164-a`：少错 0.64 和 1.07，范围跨过 0，说不准；745 场到 765 场。
   - 不是每样国家队的比赛都准了：欧国联、世预赛欧洲区准得最稳；国际友谊赛（530 场，最多的一样）看不出变化；非洲杯、世预赛南美区反而差了。各样的数在附一。
   - 动多少（最后报出来的，主胜、平、客胜里动得最多的那个）：国家队的比赛平均 4.3 个点（`t164-b`）、5.2 个点（`t164-a`），最多 28.0、30.1；杯赛、欧战和国家队合用外面那一层，跟着动，平均 0.26、0.86，最多 3.99、3.53，`t164-a` 顺带准了一点，`t164-b` 看不出变化；联赛的外面那一层是另学的，碰不到。
7. **宽度多大，大考自己挑**：0、0.4、0.6、0.8 四档，从 0.6 起步。0 就是和俱乐部一样宽。报告里多一行「用／不用」。
8. **每天的预测一个数不变**：正式模型还是老的五个参数，走老的那段程序。它也有这个毛病，本单不动它。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（12-31 21:50 拿附二在主干 `bf649758` 上，和等着写的单子、开着的 PR 逐张试合过）：T263-2、T282、T283、T284 的参考改法，#625（头 `b3e91c65`）、#626（头 `ddc1ea0e`），都不撞。T276 没有参考改法，照单子它改的是成绩单、测试那几个文件，不碰本单的。
2. **数法**：下面的「差」都是每 100 场的对数损失，改后减改前，负数是更准；括号里是按周整块重抽 2,000 遍的 95% 范围。「比分」是大考挑参数用的那个 31 档。体检命令数的是「采回来 → 存进库 → 模型读到 → 用上」各多少，本单不动这四步，体检的数一个都不该变。
3. **实现者拿不拿得到数据**：新测试都是现造的小样本。真库上的数由核对窗口核。

## 现状（主干 `bf649758`，行号用 `grep -n` 取的）

1. `model.py` 第 75 行 `LevelParameters`：完整版比正式的五个参数多三个宽度，`level_sd`、`home_sd`、`open_sd`。
2. `model.py` 第 657 行 `_fit_level_strength`：第 682 行，每支队的攻、防都按同一个 `shrink`（0.3）往零收；第 684 行 `open_penalty` 是一个数，所有队共用。第 1035 行，三个宽度都是 0 才走老的 `_fit_strength`。
3. `same_level_form.py` 第 74 行 `competition_kind`：「国家队」这一类只收成年男子的赛事；青年、女子的赛事都归在「别的」里。登记表 `data/identity_categories.json` 里，凡是国家队的赛事，类别都以 `national/` 开头：现在 25 个，成年男子 15、女子 4、青年和 23 岁以下 6。
4. 大考挑基础参数的格子在 `t164_selection.py` 第 17–23 行，「顶到边」在第 131 行 `selection_edges`；「用／不用」的对照在 `t182_selection_audit.py` 第 143–160 行，哪些场算进那一行在第 199 行的 `_availability`（`open_sd` 那一样是第 255 行）；版本文件认哪几个键，在 `version_parameters.py` 第 33–34 行；报告里「八个参数」那句在 `t164_report.py` 第 424 行。

## 范围

### 甲、拟合（`model.py`）

- `LevelParameters` 多一个数 `national_sd`，默认 0.6，0 就是「和俱乐部一样宽」。和另外三个一起查：负数、不是数、无穷大都报「进球定价参数无效」。`Parameters` 自己一个字不改，还是五个。
- `_fit_level_strength` 多收一个 `national_sd`：国家队自己的攻、防，用 `national_sd` **代替** `shrink`，不是在上面再加一道；别的队照旧。
- `open_sd` 照原来的式子 κ＝（`open_sd`⁻² − 2·w⁻²）÷4，w 换成那支队自己的宽度。这样国家队「攻防之和的一半」的宽度还是 `open_sd`，放宽的只是「攻防之差的一半」。
- 哪几支算国家队：截点前看得到的比赛，国家队赛事的场数**超过一半**的。正好一半不算。
- 只开 `national_sd`、别的三个都是 0，也要能跑。四个都是 0，走 `_fit_strength`，那个函数一个字不动。

### 乙、哪些赛事是国家队的（`same_level_form.py`）

- 新加一个判断，满足一样就算：`competition_kind` 说是「国家队」；或者这个赛事在登记表里的类别以 `national/` 开头。`competition_kind` 自己不改。
- 不许另写一份赛事名单：以后登记新的国家队赛事（T279），程序自己跟着认。

### 丙、大考怎么挑、报告怎么写

- `t164_selection.py`：完整口径的格子最后面加 `national_sd`，取 0、0.4、0.6、0.8。老口径一个字不变。
- 顶到边要写出来：选中 0.4 或 0.8。选中 0 不算顶边。
- `t182_selection_audit.py`：「用／不用」那张表加一行「国家队之间的差距另外放宽」，写法照 `open_sd` 那一行。这一行数场数时，只算国家队的赛事里、至少一队有历史的。
- `t164_report.py`：完整口径那句「八个参数」改成「九个参数」。

### 丁、版本文件（`version_parameters.py`）

- 完整口径的版本文件，参数可以是五个，也可以是九个；四个新键少一个都不收。老口径只收五个。主干上现在没有八个键的版本文件，不用管老的八个。

### 戊、文档

- `docs/ARCHITECTURE.md`：「T236 联赛水平分层、T268…」那一节写上这个宽度、谁算国家队、正式模型不开；完整版选参那一句加上它。

## 不做

- **正式模型不开**：不改 `daily.py`、`formal.py`、`data/model/` 下任何文件，也不改大考拿来对照的那一组参数。
- **不给国家队另外学「拉开多少」「强弱系数」，也不另学一套近况修正**。都试过（附一第三节），合起来不比只换一个宽度好，程序多得多。
- 不分成年、青年、女子各用一个宽度：青年、女子一共一百多场，挑不出来。
- 不动国家队比赛的主场、中立场（那是中立场名单的事，另外请所有者批）。
- 不登记新赛事、不补老比赛（T279）。
- 不在挑参数那一段（2025-08 到 2026-06）和留出那一段（2026-07 起）上试任何东西；附一的数全部取自 2025-08 以前。
- 赔率不进模型；不发请求；不改数据库；不改日报。

## 怎么交

- 分支 `codex/T280-national-width`；PR 标题 `【AI交接】T280: 新模型里国家队自己一个宽度`。一个 PR，从最新的主干开。附二是参考改法，连测试在一起，可以照搬，也可以写得更简单；验收照本单。
- 不动工作流文件、不动 `data/`，能整张退：不写新存档，不改参数文件。核对窗口写了「可以合并、每天的预测没变」，DeepSeek 审过就能合。
- 合并后跟一班 `operation=predict`，可以和挨着合的共用一班。
- **要在大考试跑以前装好；别在试跑和真跑中间合并。**
- **起点以后再量一遍**：T268「怎么交」最后一条说过，数据补齐以后三个宽度重量一次，`national_sd` 那天一起量（0.4、0.6、0.8），挑法照那一条。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附二的新测试（`tests/test_t280_national_width.py`）全过。老测试只许动 `tests/test_t268_level_and_home.py`：把「八个参数」改成九个、「全关」多写一个 `national_sd=0.0`、格子的名单多一个。要动别的，在 PR 里逐条说明为什么。
2. 下面几样各有测试（附二都有）：
   - 没有国家队的一批比赛，开着、关着逐位相同；四个都是 0，和正式模型逐位相同。
   - 造一批强弱差得大的国家队：开了以后散得更开，离真的强弱更近，俱乐部的强弱几乎不动（最多 0.002）。
   - 是代替、不是再加一道：全是国家队时，`national_sd` 填 0.5 和 `shrink` 填 0.5 是同一个解。「攻防之和的一半」没有跟着放宽。
   - 解是写的那个式子的最小值，导数对得上（`level_sd`、`open_sd` 三种搭配）。
   - 一支俱乐部踢了一场国际友谊赛，还算俱乐部；正好一半的不算国家队。
   - 成年、青年、女子的国家队赛事都认，竞彩写的「国际赛」、麒麟杯也认；俱世界杯、解放者杯、没登记过的不认。
   - 大考从 0.6 起步，关掉明显更准（超过 0.0005）才关；顶边写哪两档；对照表那一行两边只差这一个数；数场数只数国家队的比赛。
   - 版本文件缺了 `national_sd` 不收。
3. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、整库（核对窗口合并前做，断网）

1. **正式预测**：最新那一批，改前改后逐字节一样；`t148-v1`、参数指纹 `e37857b8…` 不变。
2. **后台那份 `t164-pre`**：同一批，改前改后逐字节一样（它是五个参数，走老的那段）。
3. **新宽度真的开了**：拿最新的存档、截到当时，照完整口径和默认的九个参数学一遍，再把 `national_sd` 换成 0 学一遍，贴：
   - 认成国家队的有几支，里面的俱乐部，应当只有库里一共就一场、还是国际友谊赛的那种（12-30 的库 6 支）；踢过国家队赛事、没认成国家队的是哪几支（应当都是只踢过一两场国际友谊赛的俱乐部）；
   - 踢过十场以上的国家队，强弱散开多少，前后各多少（应当变大）；
   - 正在卖、或者 30 天以内要踢的比赛，前后各报多少：国家队的列出来，别的只写最多动多少。只看差多少，不看谁对谁错。
   Claude 在 12-10 那份库上的数在附一第四节，库不一样，不要求数相同，方向和大小说得通就行。
4. **用时、内存**：学一遍各多久。Claude 在本机：3.20 秒变成 3.54 秒，内存没有多。推的：大考挑基础参数那一段每周多三个候选，多十来秒；「用／不用」多一对，一周多两分钟上下，十台机器分。整场多出来的超过一个小时，停下来报给 Claude。
5. **独立重算**：抽 20 场国家队的比赛，另写一套求解（不看 PR 的写法），每个概率最多差 0.0001。
6. 体检命令（`python -m zucai.predict.goal_pricing.health_check`）改前改后输出一样。
7. 整套测试没过的 0。

### 丙、合并以后（Claude）

- 确认运行成功，正式模型的版本、参数指纹不变，该报的每场都报了，和上一班同场比没有因为这张单变的。回执。
- 大考报告出来以后：选中哪一档、有没有顶边、「用／不用」差多少、国家队的比赛比以前准了多少，讲给所有者。

## 以后要补

- **二十个国家队赛事的老比赛补进来以后**（T279），国家队踢得多了，宽度的起点照「怎么交」最后一条再量一遍。
- **`t164-a` 把国家队的强队报高了，放宽以后更高一点**（附一第二节末尾那张表）：它看好、报到七成五以上的，不放宽时 236 场，报 86.2、真赢 79.7；放宽到 0.6，317 场，报 86.7、真赢 78.2。`t164-b` 没有这个毛病（204 场，报 84.1、真赢 82.8）。推的原因：`t164-a` 另有一个「强弱系数」，杯赛、欧战、国家队合用一个，照杯赛放大到 1.4 倍上下，用在国家队身上就过了头。大考要是挑中 `t164-a`，先看国家队那一节强队报高了多少，再定要不要给国家队单开一个（附一第三节试过：国家队能再准 0.7｜1.5，杯赛、欧战要赔进去 0.2｜0.8，合起来比分不如现在这样）。
- **正式模型 `t148-v1` 也有这个毛病**，本单不动它，换上新模型就没有了。
- **非洲杯、世预赛南美区这两样，放宽以后反而差了**（附一第一节，各五十来场）。场数太少，看不出是碰巧还是真的；大考报告里国家队那一类单独有一节，考完再看一眼。

## 附一 量过的数（Claude，2026-12-31，全部断网，只用 2025-08 以前的比赛）

### 第一节 里面那一层（大考挑宽度，看的就是这一层）

真程序：12-10 那份库（`4dcbb82a719fa51fd736bd6bd72d78e27f4b3ce1`，带技术数据），完整口径、默认的九个参数，每月 1 号截一次，只拿以前的比赛学，考当月；2024-01 到 2025-07，一共 21,130 场。每格是每 100 场比「和俱乐部一样宽」（0）多错多少，负数是更准。

| 哪些比赛 | 场数 | 宽 0 时每场的损失 胜平负｜比分 | 宽 | 胜平负 | 比分 | 首选对的 |
| --- | --- | --- | --- | --- | --- | --- |
| 国家队，全部 | 1,365 | 0.9496｜2.8238 | 0.4 | −0.75（−1.19 到 −0.38） | −1.47（−2.16 到 −0.85） | 736 → 744 |
| 国家队，全部 | 1,365 | 0.9496｜2.8238 | 0.6 | −1.04（−2.03 到 −0.17） | −2.16（−3.76 到 −0.70） | 736 → 756 |
| 国家队，全部 | 1,365 | 0.9496｜2.8238 | 0.8 | −0.83（−2.17 到 +0.40） | −1.89（−4.07 到 +0.13） | 736 → 760 |
| 其中成年男子 | 1,207 | 0.9368｜2.7799 | 0.4 | −0.61（−1.01 到 −0.27） | −1.26（−1.85 到 −0.72） | 660 → 665 |
| 其中成年男子 | 1,207 | 0.9368｜2.7799 | 0.6 | −0.73（−1.64 到 +0.09） | −1.70（−3.02 到 −0.48） | 660 → 673 |
| 其中成年男子 | 1,207 | 0.9368｜2.7799 | 0.8 | −0.49（−1.77 到 +0.63） | −1.42（−3.17 到 +0.23） | 660 → 676 |
| 其中青年 | 126 | 1.0241｜3.0785 | 0.6 | −1.53（−5.43 到 +2.25） | −1.01（−5.17 到 +4.51） | 60 → 64 |
| 其中女子 | 32 | 1.1392｜3.4770 | 0.6 | −10.90（−19.76 到 −1.78） | −24.24（−64.73 到 −8.68） | 16 → 19 |
| 联赛 | 14,738 | 1.0264｜2.9005 | 0.6 | −0.03（−0.04 到 −0.02） | −0.06（−0.08 到 −0.04） | 7,125 → 7,122 |
| 国内杯赛 | 3,122 | 0.9621｜3.0123 | 0.6 | +0.01（−0.02 到 +0.04） | −0.08（−0.13 到 −0.02） | 1,686 → 1,684 |
| 欧战 | 1,167 | 0.9723｜2.9438 | 0.6 | −0.02（−0.07 到 +0.03） | −0.07（−0.15 到 +0.00） | 646 → 647 |
| 全部比赛 | 21,130 | 1.0073｜2.9154 | 0.4 | −0.06（−0.08 到 −0.03） | −0.12（−0.17 到 −0.07） | 10,590 → 10,597 |
| 全部比赛 | 21,130 | 1.0073｜2.9154 | 0.6 | −0.09（−0.14 到 −0.03） | −0.20（−0.30 到 −0.11） | 10,590 → 10,606 |
| 全部比赛 | 21,130 | 1.0073｜2.9154 | 0.8 | −0.08（−0.16 到 +0.00） | −0.21（−0.34 到 −0.09） | 10,590 → 10,609 |

各样比赛，宽 0.6 对 0（40 场以上的）：

| 赛事 | 场数 | 胜平负 | 比分 | 首选对的 |
| --- | --- | --- | --- | --- |
| 国际友谊赛 | 530 | +0.38（−1.76 到 +1.84） | −0.61（−4.31 到 +1.67） | 282 → 286 |
| 欧国联 | 186 | −2.47（−3.20 到 −1.74） | −3.22（−4.13 到 −2.29） | 104 → 108 |
| 世预赛亚洲区 | 161 | −1.63（−3.60 到 +0.86） | −5.37（−9.81 到 −0.37） | 101 → 100 |
| 非洲杯 | 52 | +3.22（+1.51 到 +4.04） | +4.49（+1.27 到 +7.96） | 19 → 19 |
| 亚洲杯 | 51 | −1.87（−5.03 到 +4.05） | +0.84（−4.33 到 +9.35） | 24 → 27 |
| 欧洲杯 | 51 | −2.31（−5.17 到 −0.83） | −4.08（−6.61 到 −1.91） | 23 → 24 |
| 世预赛南美区 | 50 | +4.21（+1.43 到 +7.07） | +3.92（−1.13 到 +7.68） | 24 → 23 |
| 世预赛欧洲区 | 48 | −3.97（−4.53 到 −3.40） | −3.09（−5.86 到 −0.32） | 38 → 38 |

五十场上下的那几样，范围窄不等于看准了：一共就几个比赛周，重抽也抽不出多少花样。

### 第二节 外面那一层（最后报出来的）

同一份库、同样逐月往后考。里面那一层照第一节学，外面那一层照程序的学法接着学（近况 48 列、赛程和积分 25 列；**没带**缺人、首发那几列、T263-1 加的五样、T275 的平局修正）。只有「不是联赛」的 6,327 场：联赛的外面那一层是另学的，碰不到。

| 候选 | 哪些比赛 | 场数 | 宽 0 时每场的损失 胜平负｜比分 | 宽 | 胜平负 | 比分 | 首选对的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `t164-b` | 国家队 | 1,365 | 0.9483｜2.8229 | 0.4 | −0.80（−1.09 到 −0.57） | −1.58（−2.04 到 −1.18） | 733 → 743 |
| `t164-b` | 国家队 | 1,365 | 0.9483｜2.8229 | 0.6 | −1.36（−2.03 到 −0.79） | −2.82（−3.95 到 −1.84） | 733 → 762 |
| `t164-b` | 国家队 | 1,365 | 0.9483｜2.8229 | 0.8 | −1.38（−2.29 到 −0.58） | −3.02（−4.53 到 −1.65） | 733 → 767 |
| `t164-b` | 杯赛、欧战这些 | 4,962 | 0.9663｜2.9761 | 0.4 | +0.01（−0.01 到 +0.02） | +0.00（−0.02 到 +0.02） | 2,718 → 2,715 |
| `t164-b` | 杯赛、欧战这些 | 4,962 | 0.9663｜2.9761 | 0.6 | +0.01（−0.01 到 +0.04） | +0.01（−0.03 到 +0.05） | 2,718 → 2,713 |
| `t164-b` | 杯赛、欧战这些 | 4,962 | 0.9663｜2.9761 | 0.8 | +0.02（−0.01 到 +0.05） | +0.02（−0.03 到 +0.07） | 2,718 → 2,710 |
| `t164-a` | 国家队 | 1,365 | 0.9512｜2.8296 | 0.4 | −0.57（−1.06 到 −0.15） | −0.97（−1.70 到 −0.37） | 745 → 752 |
| `t164-a` | 国家队 | 1,365 | 0.9512｜2.8296 | 0.6 | −0.64（−1.70 到 +0.34） | −1.07（−2.76 到 +0.44） | 745 → 765 |
| `t164-a` | 国家队 | 1,365 | 0.9512｜2.8296 | 0.8 | −0.30（−1.70 到 +1.06） | −0.51（−2.68 到 +1.56） | 745 → 771 |
| `t164-a` | 杯赛、欧战这些 | 4,962 | 0.9678｜2.9947 | 0.4 | −0.07（−0.10 到 −0.04） | −0.32（−0.38 到 −0.27） | 2,698 → 2,699 |
| `t164-a` | 杯赛、欧战这些 | 4,962 | 0.9678｜2.9947 | 0.6 | −0.16（−0.24 到 −0.09） | −0.77（−0.91 到 −0.64） | 2,698 → 2,704 |
| `t164-a` | 杯赛、欧战这些 | 4,962 | 0.9678｜2.9947 | 0.8 | −0.21（−0.31 到 −0.11） | −1.02（−1.21 到 −0.85） | 2,698 → 2,708 |

各样比赛，宽 0.6 对 0：

| 候选 | 赛事 | 场数 | 胜平负 | 比分 | 首选对的 |
| --- | --- | --- | --- | --- | --- |
| `t164-b` | 国际友谊赛 | 530 | −0.22（−1.96 到 +1.01） | −1.47（−4.35 到 +0.36） | 282 → 287 |
| `t164-b` | 欧国联 | 186 | −1.80（−2.21 到 −1.44） | −2.66（−3.76 到 −2.22） | 103 → 112 |
| `t164-b` | 世预赛亚洲区 | 161 | −1.86（−3.27 到 +0.16） | −5.67（−10.39 到 −0.27） | 101 → 100 |
| `t164-b` | 非洲杯 | 52 | +2.01（+0.13 到 +3.15） | +2.57（+0.51 到 +3.66） | 19 → 20 |
| `t164-b` | 亚洲杯 | 51 | −2.66（−7.78 到 +1.85） | −1.86（−8.37 到 +3.71） | 24 → 28 |
| `t164-b` | 欧洲杯 | 51 | −1.81（−3.88 到 −0.17） | −2.76（−5.04 到 −0.88） | 23 → 23 |
| `t164-b` | 世预赛南美区 | 50 | +1.48（+0.73 到 +2.22） | +1.12（−0.47 到 +2.41） | 22 → 22 |
| `t164-b` | 世预赛欧洲区 | 48 | −3.73（−4.76 到 −2.71） | −4.91（−4.91 到 −4.91） | 38 → 38 |
| `t164-a` | 国际友谊赛 | 530 | +0.99（−1.33 到 +2.92） | +0.48（−3.12 到 +3.49） | 286 → 289 |
| `t164-a` | 欧国联 | 186 | −2.49（−3.42 到 −1.71） | −3.08（−3.69 到 −2.48） | 110 → 115 |
| `t164-a` | 世预赛亚洲区 | 161 | −0.01（−1.20 到 +1.80） | −1.27（−5.63 到 +3.37） | 100 → 100 |
| `t164-a` | 非洲杯 | 52 | +3.61（+0.73 到 +5.27） | +4.80（+1.81 到 +6.06） | 19 → 19 |
| `t164-a` | 亚洲杯 | 51 | −1.16（−7.74 到 +4.56） | +2.78（−5.97 到 +8.70） | 23 → 28 |
| `t164-a` | 欧洲杯 | 51 | −3.48（−7.54 到 +0.25） | −5.97（−10.24 到 −2.01） | 23 → 24 |
| `t164-a` | 世预赛南美区 | 50 | +3.23（+1.84 到 +4.71） | +3.38（+0.69 到 +5.83） | 22 → 22 |
| `t164-a` | 世预赛欧洲区 | 48 | −3.29（−3.50 到 −3.08） | −2.05（−2.23 到 −1.88） | 38 → 38 |

宽 0.6 对 0，每场动多少（主胜、平、客胜里动得最多的那个，个点）：`t164-b` 国家队平均 4.29、最多 28.0，133 场超过 10 个点；杯赛、欧战这些平均 0.26、最多 3.99。`t164-a` 国家队平均 5.24、最多 30.1，198 场超过 10 个点；杯赛、欧战这些平均 0.86、最多 3.53。

国家队的比赛，它看好的那一边（主胜、客胜里大的那个）报多少、真赢多少，单位百分点，写成「报／真」：

| 候选 | 宽 | 全部 1,365 场 | 报五成五到六成五的 | 报六成五到七成五的 | 报七成五以上的 |
| --- | --- | --- | --- | --- | --- |
| `t164-b` | 0 | 54.3／53.7 | 272 场，59.6／57.4 | 145 场，69.5／73.1 | 148 场，83.2／85.8 |
| `t164-b` | 0.6 | 56.6／55.8 | 256 场，60.0／55.9 | 178 场，69.4／69.1 | 204 场，84.1／82.8 |
| `t164-a` | 0 | 57.8／54.4 | 222 场，60.0／55.0 | 196 场，69.5／65.3 | 236 场，86.2／79.7 |
| `t164-a` | 0.6 | 60.6／56.0 | 217 场，59.7／49.8 | 205 场，69.9／62.0 | 317 场，86.7／78.2 |

### 第三节 试过没要的

这几样是另写的一份小程序量的：国家队的比赛单独学里面那一层，外面那一层和第二节一样学。它量「只换宽度」和真程序差不多（`t164-b` −1.42｜−2.87，真程序 −1.36｜−2.82），拿来比几种写法够用。都是宽 0.6 对 0，每格胜平负｜比分：

| 写法 | 国家队 1,365 场 | 杯赛、欧战这些 4,962 场 | 合起来 6,327 场 |
| --- | --- | --- | --- |
| `t164-b`，只换宽度（**要的就是这个**） | −1.42｜−2.87 | +0.01｜+0.01 | −0.30｜−0.61 |
| `t164-b`，国家队另学一套近况修正 | −1.39｜−2.99 | −0.01｜−0.01 | −0.31｜−0.65 |
| `t164-a`，只换宽度（**要的就是这个**） | −0.70｜−1.07 | −0.16｜−0.74 | −0.27｜−0.81 |
| `t164-a`，国家队另学一套近况修正和强弱系数 | −1.44｜−2.55 | +0.02｜+0.08 | −0.30｜−0.49 |
| `t164-a`，国家队的强弱多一个系数 | −1.32｜−2.61 | +0.03｜+0.10 | −0.26｜−0.49 |

`t164-b` 另学一套，差不出什么；`t164-a` 另学一套或多一个系数，国家队更准，可杯赛、欧战赔进去，合起来比分反而不如只换宽度。所以只换宽度。

### 第四节 真库上的样子

12-10 那份库，截到 2025-08-01，117,701 场、6,068 支队：

- 认成国家队的 519 支，没有一支踢过别的赛事；7,739 场国家队的比赛（国际友谊赛 2,488、世预赛亚洲区 673、欧国联 658、世预赛欧洲区 583、欧洲杯 477 …）。
- 踢过国家队赛事、没认成国家队的 3 支，都是俱乐部，各踢过一场国际友谊赛（接口编号 385、64、996）。
- 踢过十场以上的国家队 303 支，强弱散开的标准差：宽 0 时 0.267，0.4 时 0.317，0.6 时 0.391，0.8 时 0.438；「比赛进球多不多」那一半 0.076 → 0.073（0.6）。别的队 2,486 支，0.250 和 0.086，一直没变。
- 最强的几支，宽 0：阿根廷 0.71、巴西 0.67、西班牙 0.67、法国 0.63；宽 0.6：阿根廷 0.86、西班牙 0.83、巴西 0.83、法国 0.78。圣马力诺 −0.76 → −0.84。
- 国际友谊赛的主场优势 1.333 → 1.269，世预赛欧洲区 1.171 没变。
- 学一遍用时（12-21 那份库、截到 2025-06-01、117,025 场、一个线程）：宽 0 时 3.20 秒，0.4 时 3.37，0.6 时 3.54，0.8 时 3.53。

## 附二 参考改法，连测试

在主干 `bf649758e96969ea6e74c6048819dcd1dfca6a9b` 上 `git apply` 直接贴得上，贴完整棵树是 `d1c5746132a14fc30b7a2dc186e032e82a327ad5`。SHA-256 `e8c665daa7396624a111136d21dd6d0ac5b1e214aeb4307b73b7eafe7c96457e`，627 行。改坏 25 处，测试一处不漏。

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 4b289e6..1f82c4c 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -3630,18 +3630,21 @@ dates 模式逐份读取各日期原件自己的 sidecar 抓取时间；均作
 `imported_utc` 继续使用本次证据执行截点。前者记录原始观察，后者记录本次实际重放，不能互相替代。
 检查端、数据库结构及证据核对规则不变；全部重放只在临时副本执行。
 
-## T236 联赛水平分层、T268 主场和开放程度往平均收（正式模型不开）
+## T236 联赛水平分层、T268 主场和开放程度往平均收、T280 国家队另外放宽（正式模型不开）
 
 进球定价的 `fit` 和 `fit_pair` 接受单独的 `level_sd`，不传时用参数里带的。正式模型的五个参数里没有它，
 照旧走原来的球队拟合和 500 步上限。宽度为正时，球队攻、防各由组的水平和球队自己的偏差相加，
 前者按 `level_sd`、后者按 `shrink` 向零收缩，一起求解，最多 3,000 步。赛事进球水平仍单独估计。
 
-完整版的参数类 `LevelParameters` 多三个宽度：`level_sd` 默认 0.5，`home_sd` 和 `open_sd` 默认 0.1，
-0 表示关闭，由选参窗口挑选。三个都是 0 时，结果和正式模型逐位相同。
+完整版的参数类 `LevelParameters` 多四个宽度：`level_sd` 默认 0.5，`home_sd` 和 `open_sd` 默认 0.1，
+`national_sd` 默认 0.6。0 表示关闭，由选参窗口挑选。四个都是 0 时，结果和正式模型逐位相同。
 `home_sd` 把各赛事的主场优势往它们的平均收缩，平均本身不受约束。杯赛前几轮常由弱队主场，
 只看那几场分不出是主队弱还是主场吃亏。
 `open_sd` 是球队自己的攻防之和一半的宽度，说的是这支队的比赛进球多不多。只用 `shrink` 时它和攻防之差的一半
 一样宽，都是 `shrink` 除以根号二，而真实里各队差得多的是强弱。开了以后它按 `open_sd` 收缩，攻防之差的宽度不变。
+`national_sd` 是国家队自己的宽度，用来代替 `shrink`，青年队和女子队也算。国家队之间差得比俱乐部大，一年又踢不了几场，
+照 `shrink` 收缩会把差距压小。截点前看得到的比赛里，国家队赛事超过一半的队才算国家队。
+接口的国际友谊赛里有零星几场是俱乐部的，那几家仍按 `shrink`。
 
 无论是否启用分层，升降级附加赛都参与两队攻防强弱的拟合，进球水平和主场优势另记一栏。
 预测这类比赛时仍用原联赛的水平，正式预测的赛事名单中不加这一栏。
@@ -3877,7 +3880,7 @@ T261-1 读取历史时，首发名单和球员统计按接口比赛编号分别
 
 完整版修正层沿用所选半衰期、换帅与换季折扣。教练证据不足为未知，单列指示并不降权。
 杯赛归类同时接受登记赛事的全名与库存简称，未知分类及缺轮次单列。选参按原窗口，只为完整版加 1095 和 1460 天候选，
-以及联赛水平分层、主场往平均收、开放程度往平均收的宽度。
+以及联赛水平分层、主场往平均收、开放程度往平均收和国家队自己的宽度。
 最终报告记录数据提交及前提证据，在选参窗逐项对比覆盖和用／不用的四种得分。旧版路径保留既有默认参数和特征口径。
 
 回放和每日计算共用 `t164_context.prepare_fold`。同级别近况沿 T157 的 6、10、15、20 场窗口，
diff --git a/src/zucai/predict/goal_pricing/model.py b/src/zucai/predict/goal_pricing/model.py
index 1344738..62b4b43 100644
--- a/src/zucai/predict/goal_pricing/model.py
+++ b/src/zucai/predict/goal_pricing/model.py
@@ -75,16 +75,20 @@ class Parameters:
 class LevelParameters(Parameters):
     """The full version adds three pulls toward a shared level. Zero switches one off.
 
+    National sides get a width of their own in place of shrink: they lie much further apart
+    than clubs and play far fewer matches. Zero gives them the same width as the clubs.
+
     The formal model keeps the five fields above, so its files and numbers stay as they are.
     """
 
     level_sd: float = 0.5
     home_sd: float = 0.1
     open_sd: float = 0.1
+    national_sd: float = 0.6
 
     def __post_init__(self):
         super().__post_init__()
-        widths = (self.level_sd, self.home_sd, self.open_sd)
+        widths = (self.level_sd, self.home_sd, self.open_sd, self.national_sd)
         if not np.isfinite(widths).all() or min(widths) < 0:
             raise ValueError("进球定价参数无效")
 
@@ -654,8 +658,30 @@ def _level_groups(data):
     return {team: group(i) for team, i in data.team_index.items()}
 
 
+def _national_sides(data):
+    """Mark the teams that mostly play between national sides.
+
+    The provider files a few matches of a club among the friendlies. That club stays a club.
+    """
+    from zucai.predict.goal_pricing.same_level_form import between_national_sides
+
+    leagues = sorted(data.league_index, key=data.league_index.get)
+    national = np.array([between_national_sides(league) for league in leagues])
+    # Every match has one row for each side's attack, so it counts once for either team.
+    games = np.bincount(data.attack, minlength=len(data.team_index))
+    return 2 * np.bincount(data.attack, national[data.leagues], len(games)) > games
+
+
 def _fit_level_strength(
-    data, parameters, weights, level_sd, home_sd=0.0, open_sd=0.0, *, minimize=minimize
+    data,
+    parameters,
+    weights,
+    level_sd,
+    home_sd=0.0,
+    open_sd=0.0,
+    national_sd=0.0,
+    *,
+    minimize=minimize,
 ):
     """Fit team deviations and group means jointly, with independent Gaussian priors.
 
@@ -666,6 +692,8 @@ def _fit_level_strength(
     With open_sd, the mean of a team's attack and defense has that width of its own. It
     says how many goals the team's matches see, and teams differ in it far less than in
     strength. The width of half their difference stays shrink / sqrt(2).
+
+    With national_sd, the deviations of national sides have that width instead of shrink.
     """
     # Without the group layer every team shares one group that the bounds hold at zero.
     groups = _level_groups(data) if level_sd else dict.fromkeys(data.team_index, "")
@@ -679,9 +707,12 @@ def _fit_level_strength(
     goal = mix_targets(data.actual, data.earned, parameters.mix).T.ravel()
     stop = 2 * (n + g)
     group_penalty = level_sd**-2 if level_sd else 1.0
-    penalty = np.repeat([parameters.shrink**-2, group_penalty], [2 * n, 2 * g])
+    own = np.full(n, parameters.shrink**-2)
+    if national_sd:
+        own[_national_sides(data)] = national_sd**-2
+    penalty = np.r_[own, own, np.full(2 * g, group_penalty)]
     home_penalty = home_sd**-2 if home_sd else 0.0
-    open_penalty = (open_sd**-2 - 2 * parameters.shrink**-2) / 4 if open_sd else 0.0
+    open_penalty = (open_sd**-2 - 2 * own) / 4 if open_sd else np.zeros(n)
     weight_sum = weights.sum()
     means = np.bincount(leagues, weights=weights * goal) / np.bincount(leagues, weights=weights)
     initial = np.r_[np.zeros(stop), np.log(np.maximum(means, 1e-5)), np.zeros(k)]
@@ -715,7 +746,7 @@ def _fit_level_strength(
 
     curvature = coordinate_sums(weights * np.exp(log_rates(initial)))
     curvature[:stop] += penalty
-    curvature[: 2 * n] += open_penalty
+    curvature[: 2 * n] += np.tile(open_penalty, 2)
     curvature[stop + k :] += home_penalty
     scales = np.sqrt(weight_sum / np.maximum(curvature, 1e-12))
 
@@ -726,13 +757,14 @@ def _fit_level_strength(
         prior = penalty * x[:stop]
         gap = x[stop + k :] - x[stop + k :].mean()
         both = x[:n] + x[n : 2 * n]
+        pull = open_penalty * both
         loss = weights @ (rates - goal * log_rate) + 0.5 * (prior @ x[:stop])
-        loss += 0.5 * home_penalty * (gap @ gap) + 0.5 * open_penalty * (both @ both)
+        loss += 0.5 * home_penalty * (gap @ gap) + 0.5 * (pull @ both)
         gradient = coordinate_sums(weights * (rates - goal))
         gradient[:stop] += prior
         gradient[stop + k :] += home_penalty * gap
-        gradient[:n] += open_penalty * both
-        gradient[n : 2 * n] += open_penalty * both
+        gradient[:n] += pull
+        gradient[n : 2 * n] += pull
         return loss / weight_sum, gradient * scales / weight_sum
 
     group_bounds = (-6, 6) if level_sd else (0, 0)
@@ -1014,6 +1046,7 @@ def _fit(
         raise ValueError("联赛水平宽度须为非负有限数")
     home_sd = getattr(parameters, "home_sd", 0.0)
     open_sd = getattr(parameters, "open_sd", 0.0)
+    national_sd = getattr(parameters, "national_sd", 0.0)
     if isinstance(rows, PreparedHistory):
         data = rows
         if data.cutoff != utc(cutoff):
@@ -1032,9 +1065,9 @@ def _fit(
             return result
 
         options["minimize"] = record
-    if level_sd or home_sd or open_sd:
+    if level_sd or home_sd or open_sd or national_sd:
         strengths, groups, levels = _fit_level_strength(
-            data, parameters, weights, level_sd, home_sd, open_sd, **options
+            data, parameters, weights, level_sd, home_sd, open_sd, national_sd, **options
         )
     else:
         strengths = _fit_strength(data, parameters, weights, **options)
diff --git a/src/zucai/predict/goal_pricing/same_level_form.py b/src/zucai/predict/goal_pricing/same_level_form.py
index 0854cca..115698a 100644
--- a/src/zucai/predict/goal_pricing/same_level_form.py
+++ b/src/zucai/predict/goal_pricing/same_level_form.py
@@ -76,6 +76,17 @@ def competition_kind(league):
     return _competition_kinds().get(league, "other")
 
 
+@cache
+def _registered_national_leagues():
+    rows = load_categories(load_registry()).values()
+    return frozenset(row["league"] for row in rows if row["category"].startswith("national/"))
+
+
+def between_national_sides(league):
+    """Senior, youth and women's sides alike. competition_kind only knows the senior men's."""
+    return competition_kind(league) == "national" or league in _registered_national_leagues()
+
+
 @lru_cache(maxsize=32768)
 def _season_window(day, league):
     current = season_for(pd.Timestamp(day * _DAY_NS, unit="ns", tz="UTC"), league)
diff --git a/src/zucai/predict/goal_pricing/selection.py b/src/zucai/predict/goal_pricing/selection.py
index 15abf6a..d2ac94c 100644
--- a/src/zucai/predict/goal_pricing/selection.py
+++ b/src/zucai/predict/goal_pricing/selection.py
@@ -18,7 +18,7 @@ TOLERANCE = 0.0005
 
 
 def select_parameters(score_candidates, *, coordinates=COORDINATES):
-    # The full version starts with its three extra pulls on. They go only when clearly worse.
+    # The full version starts with its extra widths on. They go only when clearly worse.
     names = {name for name, _ in coordinates}
     start = current = LevelParameters() if "level_sd" in names else Parameters()
     trials = []
diff --git a/src/zucai/predict/goal_pricing/t164_report.py b/src/zucai/predict/goal_pricing/t164_report.py
index 7de1497..ef5eb60 100644
--- a/src/zucai/predict/goal_pricing/t164_report.py
+++ b/src/zucai/predict/goal_pricing/t164_report.py
@@ -421,7 +421,7 @@ def render(summary, manifest):
         "",
         f"只用选参窗口挑出 `{primary}`。选定文件 SHA256 `{manifest['selection_sha256']}`。",
         (
-            "`t164-base` 用完整球队指标计算应得进球，并重新选长期实力的八个参数。"
+            "`t164-base` 用完整球队指标计算应得进球，并重新选长期实力的九个参数。"
             "近况窗口与球员分量从两个完整版候选开始计入。"
             if manifest.get("metric_profile") == FULL_METRIC_PROFILE
             else "`t164-base` 沿用 t148-v1 的计算，只重新选长期实力的五个参数。"
diff --git a/src/zucai/predict/goal_pricing/t164_selection.py b/src/zucai/predict/goal_pricing/t164_selection.py
index 1ab6c04..6955bf5 100644
--- a/src/zucai/predict/goal_pricing/t164_selection.py
+++ b/src/zucai/predict/goal_pricing/t164_selection.py
@@ -20,6 +20,7 @@ FULL_BASE_COORDINATES = (
     ("level_sd", (0.0, 0.15, 0.3, 0.5, 0.9)),
     ("home_sd", (0.0, 0.05, 0.1, 0.2)),
     ("open_sd", (0.0, 0.05, 0.1, 0.15)),
+    ("national_sd", (0.0, 0.4, 0.6, 0.8)),
 )
 
 # Each coordinate is evaluated on the same selection matches and frozen once.
@@ -136,6 +137,7 @@ def selection_edges(parameters):
         "level_sd",
         "home_sd",
         "open_sd",
+        "national_sd",
     }
     edges = []
     for field, candidates in FULL_BASE_COORDINATES:
diff --git a/src/zucai/predict/goal_pricing/t182_selection_audit.py b/src/zucai/predict/goal_pricing/t182_selection_audit.py
index ca8d2ec..03ece87 100644
--- a/src/zucai/predict/goal_pricing/t182_selection_audit.py
+++ b/src/zucai/predict/goal_pricing/t182_selection_audit.py
@@ -8,6 +8,7 @@ from zucai.predict.goal_pricing.model import (
     Parameters,
     _known_coach_changes,
 )
+from zucai.predict.goal_pricing.same_level_form import between_national_sides
 from zucai.predict.goal_pricing.t164_model import Trial
 from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES
 from zucai.predict.seasons import season_bounds, season_for
@@ -32,6 +33,7 @@ _MISSING_EVIDENCE = {
     "level_sd": "缺截点前可用的历史赛果",
     "home_sd": "缺截点前可用的历史赛果",
     "open_sd": "缺截点前可用的历史赛果",
+    "national_sd": "不是国家队的比赛，或缺截点前可用的历史赛果",
     "half_life": "缺截点前可用的历史赛果",
     "roster": "缺至少三场看得清的首发，没法猜",
     "on_pitch": "缺至少三场看得清的首发，没法和近来比",
@@ -146,6 +148,7 @@ def comparison_plan(parameters, trial, base_trials, *, neutral_empty):
         ("level_sd", "联赛水平分层", 0.0),
         ("home_sd", "各赛事主场往平均收", 0.0),
         ("open_sd", "各队开放程度往平均收", 0.0),
+        ("national_sd", "国家队之间的差距另外放宽", 0.0),
     ):
         scores = {n: loss for n, loss in _last_round_scores(base_trials, key).items() if n != off}
         active = getattr(parameters, key)
@@ -253,6 +256,7 @@ def _availability(target, inputs, training, neutral_venues):
         "level_sd": bool(teams & clubs),
         "home_sd": bool(teams & clubs),
         "open_sd": bool(teams & clubs),
+        "national_sd": bool(teams & clubs) and between_national_sides(target["league"]),
         "half_life": bool(teams & clubs),
     }
 
diff --git a/src/zucai/predict/goal_pricing/version_parameters.py b/src/zucai/predict/goal_pricing/version_parameters.py
index 1eda25c..0ff197f 100644
--- a/src/zucai/predict/goal_pricing/version_parameters.py
+++ b/src/zucai/predict/goal_pricing/version_parameters.py
@@ -31,7 +31,7 @@ TRIAL_FIELDS = {
     "player_half_life_days",
 }
 PARAMETER_FIELDS = {"half_life_days", "mix", "shrink", "season_discount", "coach_discount"}
-LEVEL_FIELDS = {"level_sd", "home_sd", "open_sd"}
+LEVEL_FIELDS = {"level_sd", "home_sd", "open_sd", "national_sd"}
 FIELDS = {
     "schema_version",
     "algorithm_family",
diff --git a/tests/test_t268_level_and_home.py b/tests/test_t268_level_and_home.py
index c7c575b..506f147 100644
--- a/tests/test_t268_level_and_home.py
+++ b/tests/test_t268_level_and_home.py
@@ -22,7 +22,7 @@ from zucai.predict.goal_pricing.version_parameters import (
 
 CUT = pd.Timestamp("2026-08-01T12:00Z")
 FORMAL = Parameters(half_life_days=730)
-OFF = LevelParameters(half_life_days=730, level_sd=0.0, home_sd=0.0, open_sd=0.0)
+OFF = LevelParameters(half_life_days=730, level_sd=0.0, home_sd=0.0, open_sd=0.0, national_sd=0.0)
 
 
 def _game(league, home, away, age, score):
@@ -82,9 +82,9 @@ def test_formal_parameters_keep_five_fields_and_widths_must_be_valid():
     five = dict(half_life_days=730, mix=0.5, shrink=0.3, season_discount=1.0, coach_discount=1.0)
     assert model.read_parameters(five) == Parameters(**five)
     assert asdict(model.read_parameters(five)) == five
-    eight = five | dict(level_sd=0.3, home_sd=0.0, open_sd=0.05)
-    assert model.read_parameters(eight) == LevelParameters(**eight)
-    assert asdict(model.read_parameters(eight)) == eight
+    nine = five | dict(level_sd=0.3, home_sd=0.0, open_sd=0.05, national_sd=0.0)
+    assert model.read_parameters(nine) == LevelParameters(**nine)
+    assert asdict(model.read_parameters(nine)) == nine
     nan = float("nan")
     for wrong in (dict(level_sd=-0.1), dict(home_sd=nan), dict(open_sd=nan), dict(open_sd=-1)):
         with pytest.raises(ValueError, match="参数无效"):
@@ -240,7 +240,8 @@ def test_unseen_team_takes_the_same_group_level_in_all_three_readers(rows):
 
 def test_full_search_starts_with_all_pulls_on_and_drops_them_only_when_clearly_worse():
     names = [name for name, _ in FULL_BASE_COORDINATES]
-    assert names == [*(name for name, _ in COORDINATES), "level_sd", "home_sd", "open_sd"]
+    widths = ["level_sd", "home_sd", "open_sd", "national_sd"]
+    assert names == [*(name for name, _ in COORDINATES), *widths]
     chosen, trials = select_parameters(
         lambda candidates: [0.0] * len(candidates), coordinates=FULL_BASE_COORDINATES
     )
@@ -324,13 +325,13 @@ def _version(profile, parameters):
 
 
 def test_version_file_carries_the_widths_only_in_the_full_version(tmp_path):
-    eight, five = asdict(LevelParameters()), asdict(Parameters())
+    nine, five = asdict(LevelParameters()), asdict(Parameters())
     path = tmp_path / "version.json"
-    write_version_parameters(path, _version(FULL_METRIC_PROFILE, eight))
+    write_version_parameters(path, _version(FULL_METRIC_PROFILE, nine))
     assert read_version_parameters("t164-v99", path=path).parameters == LevelParameters()
     for profile in (None, FULL_METRIC_PROFILE):
         assert validate_version_parameters(_version(profile, five))["parameters"] == five
-    half = {key: value for key, value in eight.items() if key != "open_sd"}
-    for profile, wrong in ((None, eight), (FULL_METRIC_PROFILE, half), (None, half)):
+    half = {key: value for key, value in nine.items() if key != "open_sd"}
+    for profile, wrong in ((None, nine), (FULL_METRIC_PROFILE, half), (None, half)):
         with pytest.raises(ValueError, match="版本参数"):
             validate_version_parameters(_version(profile, wrong))
diff --git a/tests/test_t280_national_width.py b/tests/test_t280_national_width.py
new file mode 100644
index 0000000..bc5f50f
--- /dev/null
+++ b/tests/test_t280_national_width.py
@@ -0,0 +1,283 @@
+"""T280: national sides get a width of their own. Synthetic fixtures only, no prices."""
+
+from dataclasses import asdict, replace
+
+import numpy as np
+import pandas as pd
+import pytest
+
+from zucai.predict.goal_pricing import model
+from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters, Parameters
+from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
+from zucai.predict.goal_pricing.same_level_form import between_national_sides
+from zucai.predict.goal_pricing.selection import select_parameters
+from zucai.predict.goal_pricing.t164_model import Trial
+from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES, selection_edges
+from zucai.predict.goal_pricing.t182_selection_audit import _availability, comparison_plan
+from zucai.predict.goal_pricing.version_parameters import validate_version_parameters
+
+CUT = pd.Timestamp("2026-08-01T12:00Z")
+FORMAL = Parameters(half_life_days=730)
+SAME = LevelParameters(half_life_days=730, national_sd=0.0)
+APART = replace(SAME, national_sd=0.6)
+NATIONS = range(100, 116)
+# Nations lie far apart: the first side scores about four times as often as an even match gives.
+STRENGTH = dict(zip(NATIONS, np.linspace(1.5, -1.5, len(NATIONS)), strict=True))
+
+
+def _game(league, home, away, age, score):
+    kickoff = CUT - pd.Timedelta(days=age)
+    return dict(
+        league=league,
+        home_id=home,
+        away_id=away,
+        kickoff_utc=kickoff,
+        available_utc=kickoff + pd.Timedelta(hours=2),
+        home_goals=int(score[0]),
+        away_goals=int(score[1]),
+        ht_home_goals=int(score[0]) // 2,
+        ht_away_goals=int(score[1]) // 2,
+    )
+
+
+@pytest.fixture(scope="module")
+def clubs():
+    rng = np.random.default_rng(280)
+    result = []
+    for home in range(12):
+        for away in range(12):
+            if home != away:
+                gap = 0.03 * (away - home)
+                goals = rng.poisson(np.exp([0.4 + gap, 0.15 - gap]))
+                result.append(_game("德甲", home, away, 60 + home * 12 + away, goals))
+    return result
+
+
+@pytest.fixture(scope="module")
+def nations():
+    """Every side meets eight others."""
+    rng = np.random.default_rng(280)
+    result = []
+    for step in range(1, 5):
+        for i, home in enumerate(NATIONS):
+            away = NATIONS[(i + 3 * step) % len(NATIONS)]
+            gap = (STRENGTH[home] - STRENGTH[away]) / 2
+            goals = rng.poisson(np.exp([0.35 + gap, 0.1 - gap]))
+            league = ("世预赛欧洲区", "国际友谊赛")[step % 2]
+            result.append(_game(league, home, away, 30 + 40 * step + i, goals))
+    return result
+
+
+def _numbers(fitted):
+    return [
+        values.tobytes()
+        for values in (
+            fitted.attack,
+            fitted.defense,
+            fitted.log_league_rates,
+            fitted.home_advantage,
+        )
+    ]
+
+
+def _strength(fitted, teams):
+    """Attack counts goals scored and defense goals let in, so strength is half the difference."""
+    offset = [fitted.team_index[team] for team in teams]
+    return (fitted.attack[offset] - fitted.defense[offset]) / 2
+
+
+def test_width_must_be_valid_and_starts_wider_than_the_clubs():
+    assert LevelParameters().national_sd == 0.6 > LevelParameters().shrink
+    assert "national_sd" not in asdict(Parameters())
+    for wrong in (-0.1, float("nan"), float("inf")):
+        with pytest.raises(ValueError, match="参数无效"):
+            LevelParameters(national_sd=wrong)
+
+
+@pytest.mark.parametrize(
+    ("league", "expected"),
+    [
+        ("世界杯", True),
+        ("国际友谊赛", True),
+        ("国际赛", True),
+        ("麒麟杯", True),
+        ("欧锦赛21", True),
+        ("亚运男足", True),
+        ("奥运女足", True),
+        ("女亚洲杯", True),
+        ("英超", False),
+        ("德国杯", False),
+        ("欧冠", False),
+        ("俱世界杯", False),
+        ("解放者杯", False),
+        (model.PROMOTION_PLAYOFFS, False),
+        ("没登记过的赛事", False),
+    ],
+)
+def test_every_competition_between_national_sides_counts_whatever_age_or_sex(league, expected):
+    assert between_national_sides(league) is expected
+
+
+def test_no_national_side_leaves_every_number_untouched(clubs):
+    data = model.prepare(clubs, CUT)
+    assert _numbers(model.fit(data, CUT, SAME)) == _numbers(model.fit(data, CUT, APART))
+
+
+def test_national_sides_come_out_further_apart_and_nearer_the_truth(clubs, nations):
+    data = model.prepare(clubs + nations, CUT)
+    same, apart = (model.fit(data, CUT, params) for params in (SAME, APART))
+    truth = np.array([STRENGTH[team] for team in NATIONS]) / 2
+    before, after = _strength(same, NATIONS), _strength(apart, NATIONS)
+    assert np.std(after) > 1.3 * np.std(before)
+    assert np.abs(after - truth).mean() < 0.9 * np.abs(before - truth).mean()
+    fixture = dict(league="世预赛欧洲区", home_id=NATIONS[0], away_id=NATIONS[-1])
+    chance = [fitted.predict(fixture)["probabilities"]["had"]["h"] for fitted in (same, apart)]
+    assert chance[1] > chance[0]
+    # The clubs share nothing with them except the common mean of the home advantages.
+    np.testing.assert_allclose(
+        _strength(apart, range(12)), _strength(same, range(12)), atol=2e-3, rtol=0
+    )
+
+
+def test_openness_of_national_sides_is_still_held_by_open_sd(clubs, nations):
+    data = model.prepare(clubs + nations, CUT)
+    same, apart = (model.fit(data, CUT, params) for params in (SAME, APART))
+    offset = [data.team_index[team] for team in NATIONS]
+    before, after = (
+        np.std((fitted.attack[offset] + fitted.defense[offset]) / 2) for fitted in (same, apart)
+    )
+    assert after < 1.25 * before
+
+
+def test_club_in_a_friendly_stays_a_club(clubs, nations):
+    guest = _game("国际友谊赛", 3, NATIONS[0], 15, (1, 2))
+    data = model.prepare([*clubs, *nations, guest], CUT)
+    marked = model._national_sides(data)
+    assert {team for team, i in data.team_index.items() if marked[i]} == set(NATIONS)
+    # Exactly half is not most of its matches.
+    even = [_game("德甲", 50, 0, 20, (0, 0)), _game("国际友谊赛", 50, NATIONS[1], 10, (0, 0))]
+    data = model.prepare([*clubs, *nations, *even], CUT)
+    assert not model._national_sides(data)[data.team_index[50]]
+
+
+def test_width_also_works_with_every_other_pull_off(clubs, nations):
+    data = model.prepare(clubs + nations, CUT)
+    off = replace(SAME, level_sd=0.0, home_sd=0.0, open_sd=0.0)
+    formal, alone = (model.fit(data, CUT, p) for p in (FORMAL, replace(off, national_sd=0.6)))
+    assert _numbers(formal) == _numbers(model.fit(data, CUT, off))
+    assert not alone.team_groups and not alone.group_strengths
+    assert np.std(_strength(alone, NATIONS)) > 1.3 * np.std(_strength(formal, NATIONS))
+    np.testing.assert_allclose(
+        _strength(alone, range(12)), _strength(formal, range(12)), atol=1e-4, rtol=0
+    )
+
+
+def test_width_replaces_shrink_instead_of_adding_to_it(nations):
+    data = model.prepare(nations, CUT)
+    # With nobody but national sides, their width is simply the shrink of the whole fit.
+    inside = model.fit(data, CUT, replace(SAME, national_sd=0.5))
+    whole = model.fit(data, CUT, replace(SAME, shrink=0.5))
+    assert _numbers(inside) == _numbers(whole)
+
+
+@pytest.mark.parametrize(("level", "openness"), [(0.0, 0.0), (0.5, 0.1), (0.5, 0.7)])
+def test_solution_is_a_minimum_of_the_written_objective(clubs, nations, level, openness):
+    rows = clubs + nations
+    data = model.prepare(rows, CUT)
+    params = replace(APART, level_sd=level, open_sd=openness)
+    weights = np.tile(model.training_weights(rows, CUT, params, {}), 2)
+    seen = {}
+
+    def record(function, start, **options):
+        seen["function"], seen["bounds"] = function, options["bounds"]
+        seen["result"] = model.minimize(function, start, **options)
+        return seen["result"]
+
+    model._fit_level_strength(data, params, weights, level, 0.1, openness, 0.6, minimize=record)
+    x, function = seen["result"].x, seen["function"]
+    free = seen["bounds"][:, 0] < seen["bounds"][:, 1]
+    rng = np.random.default_rng(280)
+    for _ in range(20):
+        step = rng.normal(size=len(x)) * free
+        assert function(x + 1e-3 * step)[0] > seen["result"].fun < function(x - 1e-3 * step)[0]
+        far, small = x + 0.1 * step, 1e-4 * rng.normal(size=len(x)) * free
+        slope = (function(far + small)[0] - function(far - small)[0]) / 2
+        assert slope == pytest.approx(function(far)[1] @ small, rel=1e-4, abs=1e-10)
+
+
+def test_search_starts_with_the_width_on_and_drops_it_only_when_clearly_worse():
+    assert dict(FULL_BASE_COORDINATES)["national_sd"] == (0.0, 0.4, 0.6, 0.8)
+
+    def chosen(margin):
+        return select_parameters(
+            lambda candidates: [-margin * (item.national_sd == 0) for item in candidates],
+            coordinates=FULL_BASE_COORDINATES,
+        )[0]
+
+    assert chosen(0.0) == chosen(0.0004) == LevelParameters()
+    assert chosen(0.0006) == LevelParameters(national_sd=0.0)
+
+
+@pytest.mark.parametrize(("width", "edge"), [(0.0, False), (0.4, True), (0.6, False), (0.8, True)])
+def test_edges_name_the_narrowest_and_widest_width_but_not_the_off_state(width, edge):
+    found = selection_edges(LevelParameters(national_sd=width))
+    assert ("national_sd" in {row["parameter"] for row in found}) is edge
+
+
+@pytest.mark.parametrize(("chosen", "tested"), [(0.6, 0.6), (0.8, 0.8), (0.0, 0.4)])
+def test_report_compares_the_width_with_the_same_model_without_it(chosen, tested):
+    parameters = LevelParameters(national_sd=chosen)
+    _, trials = select_parameters(
+        lambda candidates: [abs(item.national_sd - 0.4) for item in candidates],
+        coordinates=FULL_BASE_COORDINATES,
+    )
+    trial = Trial("t164-a", 10, True, 3, "both", "expected", 10, use_absence_counts=False)
+    pair = comparison_plan(parameters, trial, trials, neutral_empty=True)["national_sd"]
+    assert pair.label == f"国家队之间的差距另外放宽（{tested:g}／关闭）"
+    assert pair.enabled == bool(chosen)
+    assert pair.use.parameters == replace(parameters, national_sd=tested)
+    assert pair.without.parameters == replace(parameters, national_sd=0.0)
+    assert pair.use.trial == pair.without.trial == trial
+
+
+@pytest.mark.parametrize(
+    ("league", "teams", "expected"),
+    [("亚洲杯", (1, 9), True), ("亚洲杯", (8, 9), False), ("英超", (1, 9), False)],
+)
+def test_report_counts_only_national_matches_with_history(league, teams, expected):
+    form = {side: {"windows": {}} for side in ("home", "away")}
+    inputs = dict(personnel={}, motivation={}, absence={}, form=form)
+    target = _game(league, *teams, -1, (0, 0))
+    found = _availability(target, inputs, ({1, 2}, set(), set(), set()), NeutralVenues())
+    assert found["national_sd"] is expected
+    assert found["level_sd"] is (1 in teams)
+
+
+def test_version_file_needs_the_width_with_the_other_three():
+    nine = asdict(LevelParameters())
+    document = dict(
+        schema_version=1,
+        algorithm_family="goal-pricing",
+        model_version="t164-v99",
+        metric_profile=FULL_METRIC_PROFILE,
+        selected_configuration=dict(
+            variant="t164-a",
+            shrinkage=10,
+            opponent_adjusted=True,
+            motivation=0,
+            form_mode="both",
+            personnel_mode="weighted",
+            regularization=10,
+            player_shrinkage_matches=5,
+            player_half_life_days=180,
+        ),
+        weights={},
+        parameters=nine,
+        data_commit="a" * 40,
+        source_pr="synthetic",
+        selection_sha256="b" * 64,
+    )
+    assert validate_version_parameters(document)["parameters"] == nine
+    eight = {key: value for key, value in nine.items() if key != "national_sd"}
+    with pytest.raises(ValueError, match="版本参数"):
+        validate_version_parameters(document | dict(parameters=eight))
````
