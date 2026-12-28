# T226 判出来的比分不当真比赛：积分表照算，别处当这一场没踢

## 来源

- 任务表 [#228](https://github.com/qw5563680/FOOTBALL/issues/228) 「上线前必须做完」第 9 件的另一半。
- `docs/tasks/T196-split-and-conference-tables.md`「现状」第 7 条末尾：「反过来的一种，不归本单：库里把判的比分当成真比赛存了……这件改的是模型读的数据，Claude 和『逐季对官方积分榜』一起另提。」
- 所有者 12-21：数据补齐全了再上线。

## 大白话

- 有些比赛根本没踢，或者踢到一半停了，官方直接判一方 3:0 胜。
- 项目自己的规矩早就有：判的比分不算真踢出来的赛果。接口标明「这是判的」的比赛，程序整场不收（`sources/apif_ingest.py` 第 276–277 行）。
- 毛病在接口有时不标，照「踢完了」给一个 3:0。库里就把它当真比赛存了，模型拿它学进球、算近期状态。
  - 例子：中超 2022 最后两轮 6 场弃权（`apif:927042`、`apif:927044`、`apif:927045`、`apif:927047`、`apif:927053`、`apif:927059`）。
- 粗筛了一遍：库里 150,956 场有赛果的比赛里，50 场像这样。里面有真踢出来的（例如 2022-06-01 意大利 0:3 阿根廷，只是来源没给半场比分），所以要一场一场查证据，不能照粗筛直接拿掉。
- 12-23 一场一场查完了出处（#228 评论 7976347423）：确实是判的 35 场，真踢出来的 15 场，查不到 0 场。判的 35 场里，27 场根本没踢，5 场踢到一半中止，3 场是踢完以后改判的（场上比分 1:1、1:0、0:1）。
- 做法：一张所有者批过的清单。清单上的比赛，积分表照旧算进去（官方就是这么记分的），别的地方按「没踢、没踢满就停、踢完改判」三种分开读（补正一第 4 款）。库里的行一个字不动。
- 这张单只做「读这张清单的程序」，清单先是空的。条目由 Claude 备证据、所有者批了以后另外提交。

## 怎么交

- 分支 `codex/T226-awarded-scores`，PR 标题 `【AI交接】T226: 判出来的比分不当真比赛`。Codex 做，DeepSeek 审，核对窗口合并前核（验收第 2 条）。
- **开工顺序**：排在 T215-1、T223 合并之后（三张都改 `predict/goal_pricing/history.py`；这两张已经合并，现在排在 #546 合并以后，见补正一第 15 款）。和 T225 互不影响，可以同时做。
- **确认运行**：要派一班（改到每天出预测那条路）。清单是空的，预测应当一个字节不变。
- **合并以后能不能只退代码**：能。清单是空的时候退回去没有差别；清单有了条目以后退代码，那些比赛又被当成真比赛，回到现在的样子，不会坏。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（对着实际调用的地方查的）：
   - 模型读训练用的赛果只有一处：`predict/goal_pricing/history.py` 的 `load_corpus`（第 1097 行）→ `HistoryCorpus` → `_read_results`（第 127 行起，第 140 行只读「已结束」的比赛）。每天的预测（`daily.py`、`t164_daily.py`）、回放（`replay.py`、`t157_replay.py`、`t164_replay.py`、`absence_replay.py`）、球员那一块（`t164_players.py`）都从这里读。
   - `history.py`：T215-1（第 152 行一带，给每一行带上点球胜负）、T223（`_events_by_side`，第 387 行一带）也改。所以排在 T215-1、T223 之后。
   - `league_standings.py`：T215-1 也改。本单尽量不动它（积分表照旧读库里的比分）；真要动，同样排在 T215-1 之后。
   - `t157_model.py`：开着的 #498（T212）改它，T215-1 也改（第 37–47 行一带）。本单要是动到它（把清单交给积分表的那一处，第 325 行一带），排在 #498 和 T215-1 都合并以后。
2. **数法**：「有赛果的比赛」是库里 `results` 表的行数。粗筛的规矩见「现状」第 2 条。
3. **实现者拿不拿得到数据**：粗筛用的是数据分支还原的库（不要技术数据行），Codex 拿得到。带技术数据的库 Codex 没有，体检归核对窗口。

## 现状（主干 `18974cf1`，数据 `data/football-feeds@0e54b370` 还原的库；Claude 12-23 断网、只读）

1. **程序现在的规矩**：接口状态是 `AWD`、`WO` 的比赛，入库时报「AWD/WO 判罚比分不作为常规时间赛果」，整场不收。数据分支存着的接口赛程原件里这样的有 12 场，库里一场都没有（T225「现状」第 3 条）。
2. **粗筛**：全场 3:0 或 0:3、没有半场比分，并且同一来源、同一赛事、同一年的比赛（至少 20 场）九成以上有半场比分。
   - 一共 50 场：接口来的 49 场，football-data 来的 1 场（法乙 2022-04-22 南锡 0:3 Quevilly Rouen）。
   - 在配积分表的联赛里 13 场：中超 2022 6、俄超 2020 2、芬超 2013 和 2014 各 1、瑞典超甲 2017 1、挪甲 2023 1、法乙 2022 1。
   - 别的赛事 37 场：国际友谊赛 7、世预赛亚洲区 6、西国王杯 5、欧协联 3、欧国联 3、欧罗巴 3、欧锦赛 21 岁以下 2、意大利杯 2，荷兰杯、瑞典杯、挪威杯、葡萄牙杯、法国杯、非洲杯各 1。
   - 2021 年以来的 22 场。
   - 这 50 场现在没有一场在官方调整清单（`league_adjustments.json`）里。
   - 12-23 查完出处：判的 35 场（没踢 27、踢到一半中止 5、踢完改判 3），真踢的 15 场。出处一个后台帮手上网找的，Claude 抽查了 14 场的 22 条原话，都对得上；其余 36 场没有逐条打开。
   - 和 T196 写的数不一样：T196 当时粗查写的是「2016 年以来约 29 场」，那次的脚本没有留。这次照上面写明的规矩数，2016 年以来是 44 场；把「九成」收紧到九成五是 31 场。两次不是同一个数法，以这次留了脚本的为准。
3. **粗筛筛不到的**：判的不是 3:0 的；来源给了半场比分的；那个赛事那一年本来就大多没有半场比分的。这些靠 T225 的对积分榜也看不出来（积分表上它们是对的）。照实写在这里，不装作找全了。
4. **模型怎么用这些比赛**：和别的比赛一样——学进攻防守的强弱、算近期状态、算赛程疏密；配表的联赛里也进积分表。进积分表是对的，别的都不对。

## 范围

1. **清单文件** `data/model/awarded_results.json`，先是空的：`{"schema_version": 1, "matches": []}`。一条的样子（另加一项 `kind`「哪一种」，见补正一第 2 款）：
   - `match_id`、`league`、`kickoff_utc`、`home`、`away`、`home_goals`、`away_goals`：照库里那一行写；
   - `ruling`：一句话，谁判的、哪天、为什么；
   - `evidence`：出处的网址，至少一条；
   - `approved_by`、`approved_utc`、`approval_pr`：所有者批准的记录。
   - 读法从严：多一项、少一项、格式不对、同一场写两遍，整份报错（照 `league_standings.py` 读 `league_adjustments.json` 的做法）。
2. **生效的条件**：清单上的 `match_id` 在库里、是「已结束」、全场比分和清单写的一样，才生效（补正一第 3 款又加了一种不生效的原因、同一场别的来源的行跟着走）。
   - 库里没有这一场、比分不一样、不是「已结束」：这一条不生效，不报错，体检里列出来。
3. **生效以后**（凡是经 `load_corpus` 读数据的地方都一样：正式模型、新模型，每天、回放、体检；分三种，以补正一第 4 款那张表为准，下面写的是「根本没踢」那一种）：
   - 积分表：照旧把这一场按库里的比分算进去。
   - 别的一切：当这一场没踢。包括学强弱、近期状态、同档次状态、技术数据的状态、休息天数和赛程疏密、球员上场记录。
   - 不看时间早晚：这一场从头到尾都不算。它不带进任何截点以后才知道的东西（只是少用一场）。
4. **指纹**：清单文件的 SHA256 记进现在记 `league_adjustments_sha256` 的那些地方（回放报告等），新加一项，原有各项不变。
5. **体检**（`health_check`）加一行：清单几条、生效几条；没生效的逐条列出原因。
6. **测试**（离线样本，合成的标「合成」）：
   - 清单是空的：语料、积分表、预测和改之前逐项相同。
   - 清单有一条生效的：这一场不在学强弱用的行里，近期状态和休息天数里也没有它；积分表每个时间点和改之前相同。
   - 三种不生效（库里没有、比分不一样、不是已结束）：语料不变，体检列出原因。
   - 清单格式不对：报错。
7. **文档**：`docs/ARCHITECTURE.md` 写新文件和这条规矩；`docs/DATA_SOURCES.md` 在接口那一节写「接口没标明、其实是判出来的比分，靠这张清单」。

## 不做

- 不改库里的行，不改入库的规矩（`AWD`、`WO` 照旧不收）。
- 不填清单的条目。
- 不动 `league_adjustments.json` 的读法和现有 13 条。
- 不碰不经 `load_corpus` 的老读法（`features/build.py`、`predict/backtest.py`、`predict/national_teams.py`、`predict/experiments/`）：它们是早先的模型和实验线，不在上线那条路上。
- 红线照旧：赔率不进来；不用截点以后的数据；开发环境不发真实请求；BET 禁用。

## 验收标准

1. **测试（Codex）**：范围第 6 条全过；原有测试一个字不改全过；`pytest -q`、`ruff check src tests` 全绿。
2. **合并前核对（核对窗口，断网，用带技术数据的库）**：
   - 清单是空的：体检输出除了新加的一行，逐字相同；同一截点的一次试算，预测文件逐字节相同。
   - 临时放进中超 2022 那 6 场（只在核对里用，不提交）：6 条都生效；学强弱用的比赛少 6 场，别的赛事的行一行不变；中超 2022 积分表每个时间点和不放清单时逐项相同；指纹变了。
   - 把其中一条的比分改错：这一条不生效、体检列出，别的 5 条照常。
3. **合并后验收（Claude，用正式运行）**：确认运行整班成功；模型版本和参数指纹不变；每场预测和上一班同样输入下应当相同（清单是空的）；体检那一行写「清单 0 条」。
4. **清单提交以后的下一班**：体检写「清单 N 条、生效 N 条」；Claude 抽 5 条对着库看确实不在语料里。

## 以后要补（记进任务表）

- 没有为赶进度先放下的。
- **清单的条目**（Claude）：粗筛的 50 场出处 12-23 查完了（判的 35、真踢的 15、查不到 0，见 #228 评论 7976347423）。讲给所有者；所有者批了「确实是判的」35 场（现在是 45 场、分三种，见补正一第 1、16 款），本单合并以后开数据 PR。T225 对积分榜时碰到的同类也并进来。
- **踢完以后改判的 3 场**（2013、2014 年芬超各 1 场，2015 年世预赛亚洲区 1 场；现在是 4 场，程序三种都做，怎么算等批名单时定，见补正一第 6 款）：照本单的做法也是「当这一场没踢」，会少用 3 场真比赛。要不要改成「按场上比分学」（清单多写场上比分、程序多一步），等所有者定；定了「当没踢」就记进任务表的埋点。
- **粗筛筛不到的**（「现状」第 3 条）：没有办法自动找全。以后碰到一条记一条，走同一张清单。

## 和别的单子的关系

- **T225**：管官方改判、扣分让积分表不对的那一头；本单管判出来的比分被当成真比赛的这一头。互不影响。
- **T215-1、T223**：都改 `history.py`，本单排在它们后面。
- **T196**：它定了「库里的比分不改，只有积分表照官方算」；本单照这条做，没有改它。

## 附：写单时试做过的

- 只读、断网，Python 3.13；数据分支 `0e54b37079f6b4bda11d38418ec3cdddcb983bdc` 还原的库（216,887,296 字节，SHA256 `1960db8d071bebd7c9597da4087d28038645e4a68b71a4a2bceab4fc2d05a318`）。
- 脚本一个：粗筛（`awarded_like.py`），50 场的清单存成了 JSON。
- **没试过的**：读清单的程序没写；「当这一场没踢」对预测差多少没量（要带技术数据的库，归核对窗口）；都写进了验收和「以后要补」。
- 12-23 补：50 场的出处查完了（帮手的原始结果 `agent_out.json`、抽查脚本 `spot_check.py`、清单脚本 `list.py`、`names.py`、`named.py`、`mkcomment.py`）。
- 脚本和数据单子交出去以后发给核对窗口。

## 补正一（2026-12-27）：不只是「判的」——三种比赛分开读；清单多一项「哪一种」

Claude 写。起因：12-26 审查窗口又查出 10 场（小毛病清单 C75），都是原来的粗筛（3:0、没有半场比分）筛不到的；12-27 它在数据 `6da67482` 上重数，Claude 把这 10 场的出处逐个取回网页看了。原单把清单上的比赛一律当「没踢」读，这对「没踢满就停」和「踢完以后改判」两种不对，也装不下这 10 场。所以开工前补这一条，免得做完再返工。上面正文里和本条不一样的地方，以本条为准。

审查窗口照本条在主干 `c4d8997a` 上写了一份参考改法和测试，在它断网的真库上跑过（数在第 10 款，都是它的数）。原文是附一（程序）、附二（测试）、附三（#546 合并以后才装得上的那一行和它的测试）：是参考，不是必须照抄；和本条对不上的地方以本条为准，做不到就停下来在 PR 里说明。附一、附二 Claude 取出来对过指纹、在主干的副本上装过、过了 `ruff format`、`ruff check`，通读过，没有执行。

1. **现在的底数**（数据 `6da67482`，审查窗口数的；出处看到哪一步见第 13 款）：
   - 原来那 50 场都在、都是「已结束」、日期和比分没变；照同一条规矩今天再筛还是这 50 场（有赛果的比赛从 150,956 涨到 154,905）。有 3 场因为并队换了球队编号，不碍事。
   - 要进清单的从 35 场变成 **45 场**，分三种：
     - **根本没踢**（没开球就判）：27 场。
     - **没踢满就停**（停了以后官方判给一方，或者官方定「停的时候的比分算数」）：14 场＝原来的 5 场＋新的 9 场。
     - **踢完以后改判**：4 场＝原来的 3 场＋德甲 2024-12-14 柏林联合－波鸿（`fd:D1:20241214:union-berlin:bochum`，踢完 1:1，2025-01-09 判 0:2，库里存的是 0:2）。
   - 45 场里杯赛 6 场、欧战 6 场，一共 12 场：`apif:541063`、`apif:591150`、`apif:635812`（欧罗巴），`apif:787897`、`apif:1209259`、`apif:1209260`（欧协联），`apif:625720`、`apif:644879`（意大利杯），`apif:241698`（瑞典杯），`apif:800334`（挪威杯），`apif:1318799`（法国杯），`apif:559804`（德国杯）。
   - 新的 10 场：`apif:559804`、`fd:P1:20211127:belenenses:benfica`、`fd:D1:20220318:bochum:m-gladbach`、`apif:879440`、`fd:F2:20230602:bordeaux:rodez`、`apif:980629`、`fd:D1:20241214:union-berlin:bochum`、`fd:F1:20250316:montpellier:st-etienne`、`fd:F1:20260517:nantes:toulouse`、`apif:1543830`。
2. **清单多一项 `kind`（范围第 1 条）**，每条必写，只许三个值：
   - `not_played`：根本没踢；
   - `abandoned`：没踢满就停；
   - `overturned`：踢完以后改判。这一种还要写 `played_home_goals`、`played_away_goals`（场上踢出来的全场比分，非负整数），`evidence` 里要有一条写明场上比分的出处。
   - 整份报错的情形多这几种：`kind` 是别的值；`overturned` 少写场上比分；另两种多写了场上比分；比分不是非负整数；`overturned` 的场上比分和判的比分一样。
   - `ruling` 那一格照实写：是官方判的，写谁判的、哪天、为什么；官方只是让停时的比分算数的，写「某日停在第几分钟，官方定停时比分算数」；没查到的，可以写「没踢满就停，没查到有谁判过」。
3. **生效的条件（范围第 2 条）**：
   - 还是拿 `home_goals`、`away_goals` 和库里那一行的全场比分比；`played_*` 不参加比对。库里存的是停时比分的（例如 `apif:879440` 存的是 1:1），清单就写 1:1。
   - **不生效多一种原因**：「有一边球队没认下来，本来就不拿来学」。接口来的比赛，有一边还是临时身份的，程序本来就不学它（`predict/pooled.py` 第 314–331 行）；清单对它不用起作用，体检照样列出来。今天正好一场：`apif:522418`（芬超 2013）。那支队有了正式身份，这一条自己就生效。
   - **同一场别的来源的那几行跟着清单走**：照主队、客队、开球时间认，连没连上「同一场」的证明都算。今天这 45 场都只有一行；以后的比赛多数有两三行（竞彩、football-data、接口），只拿掉清单上那一个编号的话，别的来源那一行会顶上来照样被学进去。
4. **生效以后（范围第 3 条改成按三种分）**：

   | | 积分表；杯赛走到哪一轮、出没出局 | 学强弱、近期状态、同档次状态、技术数据的状态、球员数据 | 休息天数、赛程疏密 | 回放和选参时拿它当考题 |
   | --- | --- | --- | --- | --- |
   | `not_played` | 照库里的比分算 | 不用 | 不算这一场 | 不拿 |
   | `abandoned` | 照库里的比分算 | 不用 | **照算**（人是真上过场的） | 不拿 |
   | `overturned` | 照库里的比分（判的）算 | **照常用，全场比分用 `played_*`** | 照算 | 照常拿，对的是场上比分 |

   - 也就是程序里有两份赛果行：**学习用的一份**（照上表拿掉，或者换成场上比分）和**官方那一份**（照库里的比分，一场不少）。
   - **拿掉的地方在 `_known_results`**（`history.py` 第 643 行），不在 `_read_results`：`_known_results` 那里已经把同一场的几行认成一场了，在它前面拿只拿得掉一个编号。强弱、近期状态、技术数据、球员数据、考题（第 945 行 `matches()`）用的都是它出来的行，这一处拿掉，这几样一起没了。
   - **要读官方那一份的地方**（审查窗口在参考改法里逐处改过、试过；漏一处，体检和每周对账就会报出假的差）：
     - `t157_model.py` 第 325 行积分表、第 329 行杯赛走到哪一轮（原单只写了积分表）。杯赛这一处不留的话：官方判的结果照样决定谁晋级，这一场一拿掉，程序会以为这支队停在上一轮，同一轮别家一踢，就把它写成「已经出局」。
     - 同一个文件第 400 行：存下来重用的特征，认新旧的那把钥匙也要按官方那一份算。只按学习那一份算，清单变了会拿旧特征接着用，而且看不出来。
     - 建一折的四处：`t157_replay.py` 第 133、171 行，`t164_context.py` 第 454 行，`t164_replay.py` 第 696 行；中间 `t164_model.py` 的 `CandidateFold` 往下传。
     - 体检自己建的那张表：`health_check.py` 第 355 行（`TableCensus`）。`truncated()`（`history.py` 第 959 行，裁到某个截点的那份语料）也要把清单带过去。
     - **#546 合并以后**，每天附件里的积分榜停表（`t164_daily.py` 的 `_hand_lists`，#546 头提交上的第 178 行）也要读官方那一份。附一里没有这一行（主干上还没有这个函数）；改法和它的测试在附三，只能装在 #546 合并以后的主干上。
     - **T225-1** 每周对官方积分榜用的也是「新模型自己读出来的表」（T225 单子第 207 行）：本单和 T225-1 谁后交审，谁把这一处补上。
     - 不用动的（审查窗口看过）：`manual_lists.py` 第 436 行（没给现成的表才自己建，现有两个调用处都给了）；`known_schedule.py` 第 442 行（全仓没有人调用）。
   - **`abandoned` 的休息天数和赛程疏密照算**：只在建日程的两处（`history.py` 第 938、1048 行）把这种比赛加回去，别处照样不用它。加回去以前，这一行要先带上教练那几格（先过一遍 `_add_technical`），不然「新教练头五场」会数错（审查窗口试出来的，附二里有这条测试）。猜首发那一块（`t164_expected_lineup.py`）自己按「上一场有首发数据的比赛」算休息，不动。
   - **`overturned` 学的时候**：全场比分用 `played_*`，半场比分当没有（库里那份半场比分是跟着判的那份走的，说不清是哪一份的）。
   - **截点**：这一场的赛果行在某个截点还看不见的时候，清单对那个截点不起作用，和别的比赛一样；清单不带进任何截点以后才知道的东西。
   - 库里的行一个字不动。
5. **同一场两张清单都有的**：积分表先照旧——有官方调整清单（`league_adjustments.json`）的 `kind: result` 条目就按它，没有就按库里的比分；本清单管的是积分表以外的地方。两张清单互不拦。
   - 眼下就有一场：`apif:879440`（德丙 2023-04-23 兹维考－埃森），库里是停时的 1:1，官方判 0:2。本清单照库里写 1:1；积分表那一头要在官方调整清单里记一条 0:2（归 T225-2，Claude 备证据、所有者批），本单不填。
6. **踢完以后改判的 4 场怎么算，不挡开工**：程序三种都做。这 4 场在清单里写哪一种，等请所有者批 45 场名单那一步一起定：
   - 乙：写 `overturned`——模型照场上的真比分学，积分表照判的算（Claude 和审查窗口都建议这个）；
   - 甲：写 `abandoned`——不学、不当考题、休息照算；会少用 4 场真比赛，选了就记进任务表的埋点。
7. **指纹（范围第 4 条）**：
   - `t157_replay.py` 的 `manifest.json` 新加 `awarded_results_sha256`；回放中途清单变了，和别的输入变了一样报错（第 623、679、703 行那三处各加一项）。
   - `t164_replay.py` 的 `_snapshot`（第 870 行）在 `code_files_sha256` 里单写一行 `data/model/awarded_results.json`。别塞进第 879 行那个循环：老测试 `tests/test_t196_rules.py` 的 `test_replay_fingerprints_and_mid_run_change` 会把源码目录挪走，塞进去它就断（审查窗口试出来的）。
8. **体检（范围第 5 条）**：
   - 报告里一段：「清单 N 条，生效 M 条。」，没生效的逐条写比赛编号和原因。原因四种，原话：「库里没有这一场」「这一场不是已结束」「比分和库里不一样」「有一边球队没认下来，本来就不拿来学」。
   - **体检的 JSON 里要有数字**：体检的「改前改后对比表」只认数字（`health_report.py` 第 249–263 行 `_flatten`），只存逐条的文字，对比表里看不出清单变没变。所以 JSON 里记：清单几条、生效几条、三种各几条，外加逐条（附一里的键是 `entries`、`effective`、`kinds`、`items`，对比表用的中文名也加了）。键名写进 `docs/ARCHITECTURE.md`。
   - **头一次对比会多出 5 行**：改之前的体检没有这个键，对比表里多出 5 行「— → 0」。那是新加的数字，不是别的数变了；第 11 款「清单空着」那一步对体检时不算差异。
9. **测试（范围第 6 条加；离线样本，合成的标「合成」）**：以附二那 26 条、附三那一条为底，至少盖住下面这些。
   - 清单是空的：语料、官方那一份、积分表和改之前逐项相同（官方那一份就是原来那份行，不另抄）。
   - 三种各一条生效的，对着第 4 款的表逐格看：在不在学强弱用的行里（`overturned` 在，比分是场上的、半场比分没有）；休息天数、赛程疏密里有没有它（`not_played` 没有，另两种有）；是不是考题；官方那一份和不放清单时相同、积分表每个时间点相同。
   - `abandoned` 那一场正好是新教练的头一场：后面各场的教练那几格和不放清单时相同。
   - 赛果行在截点以后才看得见：清单对那个截点不起作用；裁出来的语料和整份语料读出来的一样。
   - 杯赛（合成）：某队 16 强踢过，8 强那一场是清单上的（它输了），同一轮别家照踢。三种各试一遍：问这支队「出没出局」，答的和不放清单时一样。
   - 同一场别的来源的行（一行连上了、一行没连上）：学习用的一份里都没有；官方那一份里是判的比分。
   - 四种不生效（库里没有、不是已结束、比分不一样、有一边没认下来），外加一条照常生效的作对照：语料只少生效的那一场，体检逐条写出原因。
   - 清单格式不对的十几种（多一项、少一项、出处不是网址、文字是空的、`kind` 写错、`overturned` 少写场上比分、比分是布尔值或负数、时间没带时区、同一场写两遍、`overturned` 两个比分一样、整份结构不对）：整份报错。
   - 存下来重用的特征跟着官方那一份走：官方那一份变了，特征重算；没变，照旧重用。
   - T157、T164 每一折、体检：建积分表、建杯赛进度的地方拿到的都是官方那一份（清单上的那一场在里面、是判的比分）；T157 的 `manifest.json`、T164 的凭证里有清单的指纹；回放中途清单变了报错。
   - 体检 JSON 里那几个数字，对比表里看得见「清单 0 → N」；`not_played`、`abandoned` 多写了场上比分，整份报错（这两条在附二）。#546 合并以后，每天附件里的积分榜停表读的是官方那一份（附三；把那一行改回去，这条测试就不过）。
   - 原有测试一个字不改全过。
10. **审查窗口试的结果**（它的数；它那份断网的真库赛果到 12-23，清单放 45 场；带技术数据的大库没试）：
    - 生效 44 条；没生效的 1 条是 `apif:522418`。
    - 学习用的行 144,112 → 144,071，少 41（没踢 27、没踢满 14）；3 场换成场上比分；没有多出来的。
    - 积分表 178 个赛季逐项相同（不把官方那一份还回去会变 9 个赛季）；杯赛走到哪一轮 22,526 格相同（不还回去会变 50 格）。
    - 日程那三格只在有「没踢」比赛的队身上变；只有「没踢满」比赛的队，变了 0 格。
    - 选参那一段的考题 13,566 → 13,564，少的是法甲南特－图卢兹、国际友谊赛丹麦－乌克兰。
    - 每个截点多 3 秒上下；清单空着不多花时间。
    - 小样本整条回放：清单空着，八份数据文件和主干逐字节相同；放 5 场合成的，跑完和断点续跑一样，独立抽查全对，截点以后的数据 0。
    - 第二版：新测试 25 条，故意改坏 28 处，全抓到；整套测试 9,298 过、0 不过、1 跳过（底子是主干加 T246 那处改法）。
    - 第三版（加了体检的数字和一条格式测试，26 条；就是附一、附二）：和体检、本单有关的 10 个测试文件 189 条全过；整套 9,299 过、0 不过、1 跳过（底子同上；附三那一条要 #546 在才跑得了，不在这个数里）。附三：主干加 #546 加附一、附二、附三都装上，本单的测试 27 条，连每天附件、体检、手写名单三个测试文件一共 57 条过；把那一行改回去，新加的那一条就不过。
    - 和没合的九张 PR（#542、#545、#546、#548—#553）、T243、T246、T247、T248、T210-4 的两份参考补丁逐个试合，都没有冲突。
    - 没试的：带技术数据的大库；每天的预测变多少；清单条目；文档。
11. **合并前核对（验收第 2 条加；核对窗口，断网，带技术数据的库）**：
    - 原单那三步照做（清单空着逐字相同；放中超 2022 那 6 场；改错一条）。清单空着那一步，体检多出的 5 行「— → 0」不算差异（第 8 款）。
    - 再把 45 场整份放一次（照 Claude 给的草稿，只在核对里用，不提交；踢完改判那 4 场照乙写 `overturned`）：生效几条、没生效的逐条原因；学习用的行少了哪几场逐场列出来，`overturned` 的逐场写出换成了什么比分；别的行一行不变；选参、留出、全新三段的考题各少几场。
    - 配了积分表的联赛，积分表每个时间点和不放清单时逐项相同；那 12 场杯赛、欧战两边的球队，「走到哪一轮、出没出局」每个时间点和不放清单时逐项相同。
    - 每个截点多花几秒。
    - 这 45 场放进去以后，每天的预测变多少，量出来写在 PR 上；Claude 讲给所有者，再请他批名单。
12. **「不做」加两句**：
    - 不动盲猜基准读库的那一处（`evaluation.py` 第 73–111 行 `_fd_results`）：它直接读库、只作对比；审查窗口数过，近三年 14,330 场里只有 3 场在名单上。
    - 「不做」第 3 条的「现有 13 条」现在是 17 条，意思不变：现有的一条都不动。
13. **出处看到哪一步**（照实写）：原来 50 场的出处是帮手找的，Claude 抽查过 14 场；新的 10 场 Claude 12-27 逐个取回网页看了：9 场取到了说这件事的网页（4 场是德国足协的判决公告，2 场是法国职业联盟的纪律决定，3 场是新闻报道），比利时－瑞典那场欧足联的网页两次都没取到、看的是维基百科上的说法；丹麦－乌克兰那场只看到「第 65 分钟停了」，没查到官方决定；葡超 Belenenses－本菲卡看的是当天的报道，联盟最后那份决定没找。请所有者批名单以前这三处再补。
14. **行号挪了**（主干 `c4d8997a`）：`history.py` 的 `_read_results` 在第 128 行（单子写 127），`load_corpus` 在第 1099 行（单子写 1097），`_events_by_side` 在第 368 行（单子写 387 一带）；第 140 行、`sources/apif_ingest.py` 第 276–277 行、`t157_model.py` 第 325 行没变。
15. **顺序**：
    - 排在 **#546（T214）合并以后**开工：本单要改它加的那一行（第 4 款）。
    - 「和别的单子的关系」里说排在 T215-1、T223 后面：两张都已经合并（#506、#529）。
    - 和 **T248** 都改 `history.py`（T248 改第 286–296 行 `_read_observations` 一带，本单改第 24 行、第 177–240 行、第 555–572 行、第 643–720 行和第 938、971、1048 行）：两张谁后交审，谁先把主干并进来。
    - 合并以后要一班 `daily` 确认运行；清单空着，能整个退回。
16. **「以后要补」跟着改**：
    - 第 3 条（踢完改判的 3 场等所有者定）改成本条第 6 款：4 场，程序三种都做，批名单时定甲乙；选甲才记埋点。
    - 清单的条目从「35 场」改成「45 场」；讲给所有者、请他批的时候说成「官方判的，或者没踢满就停的」，不说成「都是判的」。
    - 加一条：判的比分从比赛当天就算进积分表，实际上要晚几天才判。这是老做法（T196 定的「积分表照官方算」就是这样读的），本单不改；记一句，以后要改另出单。
    - 加一条：`apif:879440` 在官方调整清单里记 0:2（T225-2）。
    - 加一条：`apif:522418` 等队名大单把那一家补上以后自己生效；清单里照样写它。
    - 加一条（12-28）：同一场在库里有几行的，清单写最早有比分的那一行的编号；写了晚的那一行，中间那一段时间里这一条不生效（审查窗口查的）。

### 附一：参考改法（审查窗口写的；对主干 `c4d8997a`，`git apply` 能装上）

519 行、23,223 字节，SHA-256 `2136d386ae3738541d586c2f2d66cddc3f64872511d95c08307687f627c15f00`（末尾一个换行）。改 8 个程序文件、加 1 个新程序文件、加 1 个空清单文件。

````diff
diff --git a/data/model/awarded_results.json b/data/model/awarded_results.json
new file mode 100644
index 0000000..96fb482
--- /dev/null
+++ b/data/model/awarded_results.json
@@ -0,0 +1,4 @@
+{
+  "schema_version": 1,
+  "matches": []
+}
diff --git a/src/zucai/predict/goal_pricing/awarded_results.py b/src/zucai/predict/goal_pricing/awarded_results.py
new file mode 100644
index 0000000..0fb1e87
--- /dev/null
+++ b/src/zucai/predict/goal_pricing/awarded_results.py
@@ -0,0 +1,104 @@
+"""Owner-approved matches whose archived score was ruled or never played to the end."""
+
+import json
+from collections import Counter
+from dataclasses import dataclass, replace
+from pathlib import Path
+
+from zucai.predict.goal_pricing.league_standings import _sources, _text, _timestamp
+
+PATH = Path(__file__).resolve().parents[4] / "data/model/awarded_results.json"
+KINDS = ("not_played", "abandoned", "overturned")
+_SCORE = ("home_goals", "away_goals")
+_PLAYED = ("played_home_goals", "played_away_goals")
+_TEXT = ("match_id", "league", "home", "away", "ruling", "approved_by", "approval_pr")
+_FIELDS = {*_TEXT, *_SCORE, "kind", "kickoff_utc", "evidence", "approved_utc"}
+
+
+@dataclass(frozen=True, slots=True)
+class Awarded:
+    match_id: str
+    kind: str
+    score: tuple[int, int]
+    played: tuple[int, int] | None = None
+    # Why an entry has no effect on this archive. None means that it applies.
+    reason: str | None = None
+
+    def learned(self, row):
+        """What strength, form and scoring may see of this match, if anything."""
+        if self.kind != "overturned":
+            return None
+        half = dict(ht_home_goals=None, ht_away_goals=None)
+        return dict(row, home_goals=self.played[0], away_goals=self.played[1], **half)
+
+    def official(self, row):
+        """What standings and cup progress count."""
+        return dict(row, home_goals=self.score[0], away_goals=self.score[1])
+
+
+def _goals(entry, names):
+    values = tuple(entry[name] for name in names)
+    if any(type(n) is not int or n < 0 for n in values):
+        raise ValueError(f"判罚清单比分无效：{entry['match_id']}")
+    return values
+
+
+def _entry(entry):
+    kind = entry.get("kind") if isinstance(entry, dict) else None
+    if kind not in KINDS:
+        raise ValueError("判罚清单类型无效")
+    if set(entry) != _FIELDS | (set(_PLAYED) if kind == "overturned" else set()):
+        raise ValueError("判罚清单字段缺失或多余")
+    if not all(_text(entry[name]) for name in _TEXT) or not _sources(entry["evidence"]):
+        raise ValueError("判罚清单文字或出处无效")
+    _timestamp(entry["kickoff_utc"])
+    _timestamp(entry["approved_utc"])
+    score = _goals(entry, _SCORE)
+    played = _goals(entry, _PLAYED) if kind == "overturned" else None
+    if played == score:
+        raise ValueError(f"踢完改判的两个比分不能一样：{entry['match_id']}")
+    return Awarded(entry["match_id"], kind, score, played)
+
+
+def read_awarded_results(path=None):
+    value = json.loads(Path(path or PATH).read_bytes())
+    if (
+        not isinstance(value, dict)
+        or set(value) != {"schema_version", "matches"}
+        or value["schema_version"] != 1
+        or not isinstance(value["matches"], list)
+    ):
+        raise ValueError("判罚清单版本或结构无效")
+    entries = [_entry(item) for item in value["matches"]]
+    repeated = [key for key, n in Counter(item.match_id for item in entries).items() if n > 1]
+    if repeated:
+        raise ValueError(f"判罚清单同一场写了两遍：{repeated}")
+    return tuple(entries)
+
+
+def bind(entries, stored, usable):
+    """Compare the list with the archive: `stored` maps a match to its status and score."""
+    bound = []
+    for entry in entries:
+        status, score = stored.get(entry.match_id, (None, None))
+        reason = None
+        if status is None:
+            reason = "库里没有这一场"
+        elif status != "finished":
+            reason = "这一场不是已结束"
+        elif score != entry.score:
+            reason = "比分和库里不一样"
+        elif entry.match_id not in usable:
+            reason = "有一边球队没认下来，本来就不拿来学"
+        bound.append(replace(entry, reason=reason))
+    return tuple(bound)
+
+
+def summary(entries):
+    """What the health check records. Its comparison table reads the numbers only."""
+    return dict(
+        entries=len(entries),
+        effective=sum(entry.reason is None for entry in entries),
+        kinds={kind: sum(entry.kind == kind for entry in entries) for kind in KINDS},
+        items=[dict(match=e.match_id, kind=e.kind, reason=e.reason) for e in entries],
+    )
diff --git a/src/zucai/predict/goal_pricing/health_check.py b/src/zucai/predict/goal_pricing/health_check.py
index 6b1f978..1c3d13a 100644
--- a/src/zucai/predict/goal_pricing/health_check.py
+++ b/src/zucai/predict/goal_pricing/health_check.py
@@ -30,6 +30,7 @@ from zucai.predict.goal_pricing import (
     t164_context,
     t164_daily,
 )
+from zucai.predict.goal_pricing.awarded_results import summary as awarded_summary
 from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
 from zucai.predict.goal_pricing.league_standings import read_league_zones
 from zucai.predict.goal_pricing.model import _ABSENCE_LIMIT, FULL_METRIC_PROFILE
@@ -352,7 +353,8 @@ def inspect_inputs(database, batch_dir, parameters, *, paths=False):
             )
         with _measure(times, "hand_lists"):
             # One census serves both the standings reads below and section 9.
-            tables = manual_lists.TableCensus(rows, zones, schedule.rounds, cutoff=cutoff)
+            official = corpus.official_results(cutoff, rows)
+            tables = manual_lists.TableCensus(official, zones, schedule.rounds, cutoff=cutoff)
             hand_lists = manual_lists.inspect_hand_lists(
                 rows, prepared, zones, schedule.rounds, venues, cutoff, census=tables
             )
@@ -365,6 +367,7 @@ def inspect_inputs(database, batch_dir, parameters, *, paths=False):
                 prepared, form, schedule, tables, trial, census.audit
             )
         size = len(rows)
+        awarded = awarded_summary(corpus.awarded)
         del form, tables, schedule
         if not paths:
             del corpus
@@ -408,6 +411,7 @@ def inspect_inputs(database, batch_dir, parameters, *, paths=False):
         resources=dict(seconds=times, peak_bytes=_peak()),
         paths=comparisons,
         hand_lists=hand_lists,
+        awarded_results=awarded,
     )
 
 
diff --git a/src/zucai/predict/goal_pricing/health_report.py b/src/zucai/predict/goal_pricing/health_report.py
index 2da7916..3d7400c 100644
--- a/src/zucai/predict/goal_pricing/health_report.py
+++ b/src/zucai/predict/goal_pricing/health_report.py
@@ -189,6 +189,13 @@ LABELS = {
     "max_difference": "概率最大差",
     "over_tolerance": "超出容差的场数",
     "hand_lists": "手写名单与积分榜",
+    "awarded_results": "判出来的比分清单",
+    "entries": "清单条数",
+    "effective": "生效条数",
+    "kinds": "按种类",
+    "not_played": "没踢",
+    "abandoned": "没踢满",
+    "overturned": "踢完改判",
     "problems": "要处理条数",
     "problem_counts": "各项要处理条数",
     "adjustments": "官方调整",
@@ -500,6 +507,17 @@ def _hand_lists(lists):
     return lines
 
 
+def _awarded(awarded):
+    idle = [row for row in awarded["items"] if row["reason"] is not None]
+    return [
+        "",
+        "### 判出来的比分",
+        "",
+        f"清单 {awarded['entries']} 条，生效 {awarded['effective']} 条。",
+        *(f"- 没生效：{row['match']}，{row['reason']}。" for row in idle),
+    ]
+
+
 def render(doc):
     audit = doc["red_lines"]
     archive = doc["archive"]
@@ -712,5 +730,5 @@ def render(doc):
                 lines.append(
                     f"  - 人数超过 {_ABSENCE_LIMIT}：{row['match_id']} {_label(side)}，原数 {raw}"
                 )
-    lines.extend(["", *_hand_lists(lists)])
+    lines.extend(["", *_hand_lists(lists), *_awarded(doc["awarded_results"])])
     return "\n".join(lines) + "\n"
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index 1065f67..f14b6e7 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -24,6 +24,7 @@ from zucai.predict.goal_pricing.absence_history import (
     TARGET_MODES,
     AbsenceHistory,
 )
+from zucai.predict.goal_pricing.awarded_results import bind, read_awarded_results
 from zucai.predict.goal_pricing.model import (
     FULL_METRIC_PROFILE,
     LEGACY_METRIC_PROFILE,
@@ -176,6 +177,17 @@ def _read_results(session, fixtures, links):
     return source_eligible_history(frame)
 
 
+def _read_awarded(session, results):
+    entries = read_awarded_results()
+    if not entries:
+        return ()
+    query = select(Match.match_id, Match.status, Result.home_goals, Result.away_goals)
+    query = query.outerjoin(Result, Result.match_id == Match.match_id)
+    query = query.where(Match.match_id.in_([entry.match_id for entry in entries]))
+    stored = {key: (status, (*score,)) for key, status, *score in session.execute(query)}
+    return bind(entries, stored, set() if results.empty else set(results.match_id))
+
+
 def _read_links(session, fixtures):
     # Keep each proof's original time, as verified_match_groups does on the live path.
     timed = [(left, right, utc(seen)) for left, right, seen in load_result_links(session)]
@@ -225,6 +237,10 @@ def _groups(fixtures, links, cutoff):
     return groups
 
 
+def _same_match(row):
+    return row["home_id"], row["away_id"], row["kickoff_utc"]
+
+
 def _stat_value(row):
     if (
         row.value is None
@@ -555,6 +571,7 @@ class HistoryCorpus:
         self._fixtures = fixtures
         self._links = _read_links(session, fixtures)
         self._results = _read_results(session, fixtures, self._links)
+        self.awarded = _read_awarded(session, self._results)
         self._statistics = _read_observations(
             session,
             fixtures,
@@ -641,6 +658,60 @@ class HistoryCorpus:
         return _known_training_history(source, cutoff)
 
     def _known_results(self, cutoff):
+        """Results to learn from and to score. A ruling is not one of them."""
+        rows = self._published_results(cutoff)
+        awarded = self._awarded_rows(rows)
+        if not awarded:
+            return rows
+        entries = {_same_match(row): entry for row, entry in awarded}
+        learned = []
+        for row in rows:
+            entry = entries.get(_same_match(row))
+            row = row if entry is None else entry.learned(row)
+            if row is not None:
+                learned.append(row)
+        return learned
+
+    def _awarded_rows(self, rows):
+        """Pair a published row with its entry, whichever linked source represents the match."""
+        entries = {entry.match_id: entry for entry in self.awarded if entry.reason is None}
+        if not entries:
+            return []
+        named = ((row, [key for key in row["member_ids"] if key in entries]) for row in rows)
+        return [(row, entries[keys[0]]) for row, keys in named if keys]
+
+    def _published_awards(self, cutoff):
+        listed = [entry.match_id for entry in self.awarded if entry.reason is None]
+        return self._awarded_rows(self._published_results(cutoff, listed)) if listed else []
+
+    def official_results(self, cutoff, rows):
+        """Standings and cup progress count a ruling, even for a match nobody finished."""
+        awarded = self._published_awards(utc(cutoff))
+        if not awarded:
+            return rows
+        listed = {_same_match(row) for row, _ in awarded}
+        return [
+            *(row for row in rows if _same_match(row) not in listed),
+            *(entry.official(row) for row, entry in awarded),
+        ]
+
+    def _calendar(self, rows, cutoff, policy, metric_profile):
+        """An abandoned match teaches no strength, but both teams did play that day."""
+        full_profile = metric_profile == FULL_METRIC_PROFILE
+        abandoned = [
+            row for row, entry in self._published_awards(cutoff) if entry.kind == "abandoned"
+        ]
+        for row in abandoned:
+            self._add_technical(
+                row,
+                cutoff,
+                policy,
+                extended_technical=full_profile,
+                metric_profile=metric_profile,
+            )
+        return _Schedule([*rows, *abandoned], full_profile=full_profile)
+
+    def _published_results(self, cutoff, only=None):
         visible = self._eligible_results(cutoff)
         if visible.empty:
             return []
@@ -648,6 +719,9 @@ class HistoryCorpus:
         if visible.attrs.get("pending_fd_identity_overlaps"):
             representatives = {key: groups.get(key, (key,))[0] for key in visible.match_id}
             visible = exclude_pending_fd_overlaps(visible, groups=representatives, as_of=cutoff)
+        if only is not None:
+            members = {member for key in only for member in groups.get(key, (key,))}
+            visible = visible[visible.match_id.isin(members)]
         available = defaultdict(list)
         selected = []
         for row in visible.to_dict("records"):
@@ -935,7 +1009,7 @@ class HistoryCorpus:
                 row.update(archive.cells(row, cutoff, mode="training"))
         if not with_schedule:
             return rows
-        schedule = _Schedule(rows, full_profile=metric_profile == FULL_METRIC_PROFILE)
+        schedule = self._calendar(rows, cutoff, policy, metric_profile)
         for row in rows:
             schedule.advance(row["kickoff_utc"])
             for side in _SIDES:
@@ -969,6 +1043,7 @@ class HistoryCorpus:
             key: dict(row) for key, row in self._fixtures.items() if row["kickoff_utc"] < cutoff
         }
         cropped._results = self._eligible_results(cutoff).copy(deep=True)
+        cropped.awarded = self.awarded
         provenance = cropped._results.attrs
         if provenance.get("pending_fd_identity_overlaps"):
             retained = set(cropped._results.match_id)
@@ -1045,7 +1120,7 @@ class HistoryCorpus:
             if history is None
             else history
         )
-        schedule = _Schedule(known, full_profile=full_profile)
+        schedule = self._calendar(known, at, policy, metric_profile)
         entries = list(enumerate(fixtures))
         targets = [None] * len(entries)
         for index, row in sorted(entries, key=lambda pair: pair[1]["kickoff_utc"]):
diff --git a/src/zucai/predict/goal_pricing/t157_model.py b/src/zucai/predict/goal_pricing/t157_model.py
index 280dff7..cd97010 100644
--- a/src/zucai/predict/goal_pricing/t157_model.py
+++ b/src/zucai/predict/goal_pricing/t157_model.py
@@ -281,6 +281,7 @@ class CandidateFold:
         training_parameters=None,
         full_context=False,
         disabled_features=(),
+        official=None,
     ):
         self.cutoff = utc(cutoff)
         self.rows = sorted(
@@ -288,6 +289,9 @@ class CandidateFold:
         )
         if not self.rows or baseline.cutoff != self.cutoff:
             raise ValueError("T157 需要同一截点的 t148-v1 和已知赛果")
+        # Standings and cup progress count rulings that nothing else may learn from.
+        plain = official is None or official is rows
+        self.official = self.rows if plain else _visible(official, self.cutoff)
         self.baseline = baseline
         self.schedule = schedule
         self.zones = zones
@@ -322,11 +326,11 @@ class CandidateFold:
                 )
             if stage >= 2:
                 if self._tables is None:
-                    self._tables = LeagueTables(self.rows, self.zones, self.schedule.rounds)
+                    self._tables = LeagueTables(self.official, self.zones, self.schedule.rounds)
                 context["standings"] = self._tables.context(fixture, side, cutoff)
             if stage >= 3:
                 if self._cup_history is None:
-                    self._cup_history = CupResultHistory(self.rows, self.schedule)
+                    self._cup_history = CupResultHistory(self.official, self.schedule)
                 context["cup_status"] = self._cup_history.context(fixture, side, cutoff)
         return result
 
@@ -397,7 +401,7 @@ class CandidateFold:
         if self._context_arrays is None or self._context_arrays.shape[1] < width:
             values = []
             if self.feature_cache is not None and stage and self._history_hashes is None:
-                self._history_hashes = _timed_hashes(self.rows)
+                self._history_hashes = _timed_hashes(self.official)
             for row in self.rows:
                 values.extend(self._training_motivation(row, stage))
             self._context_arrays = np.asarray(values)
diff --git a/src/zucai/predict/goal_pricing/t157_replay.py b/src/zucai/predict/goal_pricing/t157_replay.py
index 6431383..dd76de2 100644
--- a/src/zucai/predict/goal_pricing/t157_replay.py
+++ b/src/zucai/predict/goal_pricing/t157_replay.py
@@ -131,7 +131,13 @@ class Replay:
         self.used_after_cutoff += _target_future_use(targets, cutoff)
         _, baseline = fit_pair(rows, cutoff, BASELINE, earned=earned)
         fold = CandidateFold(
-            rows, baseline, cutoff, self.schedule, self.zones, feature_cache=self.feature_cache
+            rows,
+            baseline,
+            cutoff,
+            self.schedule,
+            self.zones,
+            feature_cache=self.feature_cache,
+            official=self.corpus.official_results(cutoff, rows),
         )
         return fold, baseline, targets
 
@@ -168,7 +174,14 @@ class Replay:
         changed_rows = changed.view(cutoff)
         changed_batch = [dict(row, **dict.fromkeys(ACTUAL_FIELDS, 7)) for row in chosen]
         changed_targets = _ordered_targets(changed, cutoff, changed_batch, changed_rows)
-        changed_fold = CandidateFold(changed_rows, baseline, cutoff, self.schedule, self.zones)
+        changed_fold = CandidateFold(
+            changed_rows,
+            baseline,
+            cutoff,
+            self.schedule,
+            self.zones,
+            official=changed.official_results(cutoff, changed_rows),
+        )
         self.used_after_cutoff += future_rows_used(changed_rows, cutoff)
         self.used_after_cutoff += _target_future_use(changed_targets, cutoff)
 
@@ -596,6 +609,7 @@ def run(
     fixture=False,
 ):
     """Keep both candidates on identical cutoffs and make selection immutable before holdout."""
+    from zucai.predict.goal_pricing.awarded_results import PATH as AWARDED_PATH
     from zucai.predict.goal_pricing.known_schedule import (
         MotivationSchedule,
         conditional_schedule_audit,
@@ -621,6 +635,7 @@ def run(
         raise ValueError("T157 完整回放须使用已保存的伤停采集回执和技术分片清单")
     zones_sha = _digest(ZONES_PATH)
     adjustments_sha = _digest(ADJUSTMENTS_PATH)
+    awarded_sha = _digest(AWARDED_PATH)
     baseline = _fixed_parameters(BASELINE_FILE)
     zones = read_league_zones()
     corpus = load_corpus(database, with_absences=True)
@@ -677,6 +692,7 @@ def run(
                 selection_sha256=selection_sha,
                 league_zones_sha256=zones_sha,
                 league_adjustments_sha256=adjustments_sha,
+                awarded_results_sha256=awarded_sha,
                 holdout_start_utc=boundary.isoformat(),
                 as_of_utc=end.isoformat(),
                 last_beijing_day=last_day.isoformat(),
@@ -701,6 +717,7 @@ def run(
                 _snapshot_inputs(database) != source
                 or _digest(ZONES_PATH) != zones_sha
                 or _digest(ADJUSTMENTS_PATH) != adjustments_sha
+                or _digest(AWARDED_PATH) != awarded_sha
             ):
                 raise ValueError("T157 离线回放期间的输入发生变化")
             stage.rename(out)
diff --git a/src/zucai/predict/goal_pricing/t164_context.py b/src/zucai/predict/goal_pricing/t164_context.py
index 11750ff..fac0c51 100644
--- a/src/zucai/predict/goal_pricing/t164_context.py
+++ b/src/zucai/predict/goal_pricing/t164_context.py
@@ -464,6 +464,7 @@ def prepare_fold(
         full_profile=full_metrics,
         captured_training_only=captured_training_only,
         disabled_features=disabled_features if full_metrics else (),
+        official=corpus.official_results(cutoff, history),
     )
     technical_count = int(
         np.isfinite(earned.targets(history, require_technical=True)).any(axis=1).sum()
diff --git a/src/zucai/predict/goal_pricing/t164_model.py b/src/zucai/predict/goal_pricing/t164_model.py
index e68aa01..c9fb1fa 100644
--- a/src/zucai/predict/goal_pricing/t164_model.py
+++ b/src/zucai/predict/goal_pricing/t164_model.py
@@ -306,6 +306,7 @@ class CandidateFold(FormCandidateFold):
         full_profile=False,
         captured_training_only=False,
         disabled_features=(),
+        official=None,
     ):
         super().__init__(
             rows,
@@ -318,6 +319,7 @@ class CandidateFold(FormCandidateFold):
             training_parameters=training_parameters,
             full_context=full_profile,
             disabled_features=disabled_features,
+            official=official,
         )
         self.full_profile = full_profile
         self.captured_training_only = captured_training_only
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 81a97a7..261e1ea 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -29,6 +29,7 @@ from zucai.predict.base import utc
 from zucai.predict.derive import crs
 from zucai.predict.experiments.evaluate import fold_cutoff
 from zucai.predict.goal_pricing.absence_replay import BASELINE, BASELINE_FILE, AbsenceReplay
+from zucai.predict.goal_pricing.awarded_results import PATH as AWARDED_PATH
 from zucai.predict.goal_pricing.evaluation import Comparisons, actual_buckets
 from zucai.predict.goal_pricing.history import future_rows_used, load_corpus
 from zucai.predict.goal_pricing.known_schedule import (
@@ -700,6 +701,7 @@ class Replay:
             self.legacy_schedule,
             self.zones,
             feature_cache=self.legacy_feature_cache,
+            official=self.corpus.official_results(cutoff, rows),
         )
         predictions = {
             "t148-v1": [old.predict(t) for t in targets],
@@ -878,6 +880,7 @@ def _snapshot(database, archive, t157_selection, reconstruction, *, full=False,
     }
     for path in (BASELINE_FILE, ZONES_PATH, ADJUSTMENTS_PATH):
         files[path.relative_to(SOURCE_ROOT).as_posix()] = _digest(path)
+    files["data/model/awarded_results.json"] = _digest(AWARDED_PATH)
     if full:
         for path in (NEUTRAL_VENUES_PATH, REGISTRY_PATH):
             files[path.relative_to(SOURCE_ROOT).as_posix()] = _digest(path)
````

### 附二：参考测试（审查窗口写的；新文件 `tests/test_t226_awarded_results.py`，全是合成样本、离线）

补丁 440 行、19,082 字节，SHA-256 `f579365ccd56b0541334f76480b6473c45aa2ec5a9f4d83bf893a3f63f56c0b4`；装出来的测试文件 434 行、18,446 字节，SHA-256 `b24fb6c4b4fd878934eea64878b8918fa8d4a6d30365965dda09035337593d1e`。26 条。

````diff
diff --git a/tests/test_t226_awarded_results.py b/tests/test_t226_awarded_results.py
new file mode 100644
index 0000000..3770d5a
--- /dev/null
+++ b/tests/test_t226_awarded_results.py
@@ -0,0 +1,434 @@
+"""Synthetic, offline: a ruled score counts in the standings and is learned nowhere."""
+
+import json
+from hashlib import sha256
+
+import pandas as pd
+import pytest
+from sqlalchemy import create_engine
+from sqlalchemy.orm import Session
+
+import test_t142_history
+from test_t147_goal_pricing_daily import BATCH
+from test_t185_health_check import PARAMETERS
+from test_train_output_t16 import training_db as training_db
+from zucai.models import Base, Match, Result, Team
+from zucai.predict.goal_pricing import (
+    awarded_results,
+    health_check,
+    history,
+    t157_model,
+    t157_replay,
+    t164_replay,
+)
+from zucai.predict.goal_pricing.absence_replay import ACTUAL_FIELDS, BASELINE
+from zucai.predict.goal_pricing.health_report import _awarded, changes, render
+from zucai.predict.goal_pricing.known_schedule import CupResultHistory, MotivationSchedule
+from zucai.predict.goal_pricing.league_standings import LeagueTables, LeagueZone
+from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, Parameters, fit
+from zucai.predict.goal_pricing.replay import _folds
+from zucai.predict.goal_pricing.t157_replay import _changed_truth
+from zucai.result_source_links import record_result_link
+
+LEAGUE, CUP = "德乙", "德国杯"
+# Next match, standings and cup progress are all switched on.
+EVERY_STAGE = 3
+ZONE = {(LEAGUE, "2627"): LeagueZone(4, 6, 1, 1, True, ("https://example.com/rules",))}
+START, CUTOFF = pd.Timestamp("2026-09-01T00:00Z"), pd.Timestamp("2026-09-20T00:00Z")
+ENTRY = dict(
+    league=LEAGUE,
+    kickoff_utc="2026-09-04T12:00:00Z",
+    home="甲",
+    away="乙",
+    home_goals=0,
+    away_goals=3,
+    ruling="合成：赛会判的",
+    evidence=["https://example.com/ruling"],
+    approved_by="所有者",
+    approved_utc="2026-09-10T00:00:00Z",
+    approval_pr="https://example.com/pr/1",
+)
+
+
+def entry(key, kind, score=(0, 3), **changes):
+    played = dict(played_home_goals=1, played_away_goals=1) if kind == "overturned" else {}
+    goals = dict(home_goals=score[0], away_goals=score[1])
+    return {**ENTRY, **goals, **played, "match_id": key, "kind": kind, **changes}
+
+
+@pytest.fixture
+def listed(tmp_path, monkeypatch):
+    path = tmp_path / "awarded.json"
+    monkeypatch.setattr(awarded_results, "PATH", path)
+
+    def write(*entries):
+        document = {"schema_version": 1, "matches": list(entries)}
+        path.write_text(json.dumps(document), encoding="utf-8")
+
+    write()
+    return write
+
+
+@pytest.fixture
+def world():
+    """Four clubs. Each kind of match is followed by one ordinary game of both clubs."""
+    engine = create_engine("sqlite://")
+    Base.metadata.create_all(engine)
+    with Session(engine) as session:
+        session.add_all(Team(id=n, name=name, aliases=[]) for n, name in enumerate("甲乙丙丁", 1))
+        session.flush()
+
+        def game(key, day, home, away, goals, *, league=LEAGUE, hour=12, half=(None, None)):
+            kickoff = pd.Timestamp(f"2026-09-{day:02}T{hour:02}:00Z")
+            match = Match(
+                match_id=key,
+                source=key.split(":")[0],
+                league=league,
+                home_team_id=home,
+                away_team_id=away,
+                kickoff_utc=kickoff,
+                status="finished" if goals else "scheduled",
+            )
+            session.add(match)
+            session.flush()
+            if goals:
+                known = kickoff + pd.Timedelta(hours=3)
+                scores = dict(zip(ACTUAL_FIELDS, (*goals, *half), strict=True))
+                session.add(
+                    Result(match_id=key, **scores, available_utc=known, available_source="captured")
+                )
+                session.flush()
+            return match
+
+        session.game = game
+        game("fd:1", 1, 1, 2, (1, 0))
+        game("fd:2", 1, 3, 4, (2, 2))
+        game("fd:ruled", 4, 1, 2, (0, 3), half=(0, 2))
+        game("fd:3", 8, 1, 3, (1, 1))
+        game("fd:4", 8, 2, 4, (2, 0))
+        yield session
+    engine.dispose()
+
+
+def contexts(rows):
+    return {(r["match_id"], s): r[f"{s}_context"] for r in rows for s in ("home", "away")}
+
+
+def learned(rows):
+    return {row["match_id"]: tuple(row[name] for name in ACTUAL_FIELDS[:2]) for row in rows}
+
+
+def view(corpus, at=CUTOFF):
+    return corpus.view(at, extended_technical=True, metric_profile=FULL_METRIC_PROFILE)
+
+
+def test_committed_list_is_readable_and_an_empty_one_changes_nothing(world, listed):
+    assert isinstance(awarded_results.read_awarded_results(awarded_results.PATH), tuple)
+    corpus = history.HistoryCorpus(world)
+    rows = view(corpus)
+    assert corpus.awarded == ()
+    assert corpus.official_results(CUTOFF, rows) is rows
+    assert learned(rows)["fd:ruled"] == (0, 3)
+    assert _awarded(awarded_results.summary(())) == [
+        "",
+        "### 判出来的比分",
+        "",
+        "清单 0 条，生效 0 条。",
+    ]
+
+
+@pytest.mark.parametrize("kind", awarded_results.KINDS)
+def test_each_kind_is_read_as_written(world, listed, kind):
+    before = history.HistoryCorpus(world)
+    plain, old = view(before), before.matches(START, CUTOFF)
+    target = dict(before.fixture("fd:3"), match_id="new", kickoff_utc="2026-09-21T12:00Z")
+    (old_target,) = before.targets(CUTOFF, [target], metric_profile=FULL_METRIC_PROFILE)
+    listed(entry("fd:ruled", kind))
+    corpus = history.HistoryCorpus(world)
+    rows, scored = view(corpus), corpus.matches(START, CUTOFF)
+    (new_target,) = corpus.targets(
+        CUTOFF, [target], history=rows, metric_profile=FULL_METRIC_PROFILE
+    )
+    expected = learned(plain)
+    if kind == "overturned":
+        expected["fd:ruled"] = (1, 1)
+        (row,) = (row for row in rows if row["match_id"] == "fd:ruled")
+        # The archived half-time score belongs to the ruling, or to nobody knows what.
+        assert row["ht_home_goals"] is row["ht_away_goals"] is None
+    else:
+        del expected["fd:ruled"]
+    assert learned(rows) == learned(scored) == expected
+    assert {row["match_id"] for row in old} == {"fd:1", "fd:2", "fd:3", "fd:4", "fd:ruled"}
+
+    kept = {key: value for key, value in contexts(plain).items() if key[0] in expected}
+    if kind == "not_played":
+        assert (old_target["home_context"]["season_games"], new_target["home_context"]) == (
+            3,
+            dict(old_target["home_context"], season_games=2, recent14=1),
+        )
+        rest = {key: value["rest_days"] for key, value in contexts(rows).items()}
+        assert (rest["fd:3", "home"], rest["fd:4", "home"], rest["fd:3", "away"]) == (7, 7, 7)
+        assert kept["fd:3", "home"]["rest_days"] == 4
+    else:
+        assert (contexts(rows), new_target) == (kept, old_target)
+
+    official = corpus.official_results(CUTOFF, rows)
+    assert learned(official) == learned(plain)
+    assert LeagueTables(official, ZONE)._checkpoints == LeagueTables(plain, ZONE)._checkpoints
+    assert LeagueTables(rows, ZONE)._checkpoints != LeagueTables(plain, ZONE)._checkpoints
+
+
+def test_an_abandoned_match_keeps_the_coach_who_was_there(world, listed, monkeypatch):
+    monkeypatch.setattr(test_t142_history, "TEAMS", (1, 4))
+    for number in range(6):
+        game = world.game(f"apif:{number}", 9 + number, 1, 4, (1, 0))
+        test_t142_history._coach(world, game, "home", 3, 7 if number < 2 else 8)
+    world.flush()
+    before = contexts(view(history.HistoryCorpus(world)))
+    listed(entry("apif:2", "abandoned", (1, 0)))
+    after = contexts(view(history.HistoryCorpus(world)))
+    # The new coach's first match is the abandoned one: his five games still start there.
+    assert before["apif:3", "home"]["coach_state"] == "changed"
+    assert after == {key: value for key, value in before.items() if key[0] != "apif:2"}
+
+
+def test_a_ruling_known_later_than_the_cutoff_is_not_read(world, listed):
+    listed(entry("fd:ruled", "abandoned"))
+    corpus = history.HistoryCorpus(world)
+    for hour, size in ((15, 2), (16, 3)):
+        at = pd.Timestamp(f"2026-09-04T{hour}:00Z")
+        rows = view(corpus, at)
+        assert set(learned(rows)) == {"fd:1", "fd:2"}
+        assert len(corpus.official_results(at, rows)) == size
+        cropped = corpus.truncated(at)
+        assert view(cropped, at) == rows
+        assert cropped.official_results(at, rows) == corpus.official_results(at, rows)
+    changed = _changed_truth(corpus, pd.Timestamp("2026-09-04T00:00Z"))
+    assert set(learned(view(changed))) == {"fd:1", "fd:2", "fd:3", "fd:4"}
+
+
+def test_a_cup_tie_nobody_finished_still_puts_the_loser_out(world, listed):
+    rounds = {"fd:q": "Quarter-finals", "fd:e": "Round of 16", "fd:s": "Semi-finals"}
+    world.game("fd:e", 2, 1, 4, (2, 0), league=CUP)
+    world.game("fd:q", 10, 1, 3, (0, 3), league=CUP)
+    world.game("fd:s", 14, 3, 2, (1, 0), league=CUP)
+    before = history.HistoryCorpus(world)
+    schedule = MotivationSchedule(before._fixtures, ZONE, rounds)
+    target = dict(before.fixture("fd:3"), match_id="new", kickoff_utc=CUTOFF)
+
+    def state(rows):
+        return CupResultHistory(rows, schedule).context(target, "home", CUTOFF)["domestic_cup"]
+
+    out = state(view(before))
+    assert out == 0
+    for kind in awarded_results.KINDS:
+        listed(entry("fd:q", kind))
+        corpus = history.HistoryCorpus(world)
+        assert state(corpus.official_results(CUTOFF, view(corpus))) == out
+
+
+def test_other_copies_of_the_match_follow_the_ruling(world, listed):
+    ruled = world.game("apif:ruled", 6, 1, 2, (0, 3))
+    linked = world.game("jc:copy", 6, 1, 2, (1, 1))
+    record_result_link(world, ruled, linked, pd.Timestamp("2026-09-07T00:00Z"))
+    world.game("fdorg:unlinked", 6, 1, 2, (1, 1))
+    world.flush()
+    plain = {"fd:1", "fd:2", "fd:3", "fd:4", "fd:ruled"}
+    assert set(learned(history.HistoryCorpus(world).matches(START, CUTOFF))) == {
+        *plain,
+        "jc:copy",
+        "fdorg:unlinked",
+    }
+    for kind in ("not_played", "abandoned"):
+        listed(entry("apif:ruled", kind))
+        corpus = history.HistoryCorpus(world)
+        rows = view(corpus)
+        assert set(learned(rows)) == plain
+        official = learned(corpus.official_results(CUTOFF, rows))
+        assert {k: v for k, v in official.items() if k not in plain} == {"jc:copy": (0, 3)}
+
+
+def test_entries_that_do_not_fit_the_archive_have_no_effect_and_say_why(world, listed):
+    world.game("fd:later", 25, 1, 2, None)
+    world.game("apif:provisional", 9, 3, 4, (0, 3), league="芬超")
+    before = view(history.HistoryCorpus(world))
+    listed(
+        entry("fd:none", "not_played"),
+        entry("fd:later", "not_played"),
+        entry("fd:ruled", "abandoned", (3, 0)),
+        entry("apif:provisional", "not_played"),
+        entry("fd:4", "not_played", (2, 0)),
+    )
+    corpus = history.HistoryCorpus(world)
+    reasons = {item.match_id: item.reason for item in corpus.awarded}
+    assert reasons == {
+        "fd:none": "库里没有这一场",
+        "fd:later": "这一场不是已结束",
+        "fd:ruled": "比分和库里不一样",
+        "apif:provisional": "有一边球队没认下来，本来就不拿来学",
+        "fd:4": None,
+    }
+    assert learned(view(corpus)) == {
+        key: value for key, value in learned(before).items() if key != "fd:4"
+    }
+    lines = _awarded(awarded_results.summary(corpus.awarded))
+    assert lines[3] == "清单 5 条，生效 1 条。"
+    assert lines[4:] == [f"- 没生效：{k}，{v}。" for k, v in reasons.items() if v]
+
+
+@pytest.mark.parametrize(
+    ("change", "message"),
+    [
+        (dict(extra=1), "字段"),
+        (dict(evidence=None), "出处"),
+        (dict(evidence=["not a link"]), "出处"),
+        (dict(ruling=" "), "文字"),
+        (dict(kind="walkover"), "类型"),
+        (dict(kind="overturned"), "字段"),
+        (dict(played_home_goals=1, played_away_goals=1), "字段"),
+        (dict(home_goals=True), "比分"),
+        (dict(away_goals=-1), "比分"),
+        (dict(kickoff_utc="2026-09-04T12:00:00"), None),
+        (dict(approved_utc="yesterday"), None),
+    ],
+)
+def test_a_malformed_entry_refuses_the_whole_list(listed, change, message):
+    listed(entry("fd:1", "abandoned"), {**entry("fd:2", "not_played"), **change})
+    with pytest.raises(ValueError, match=message):
+        awarded_results.read_awarded_results()
+
+
+def test_duplicates_missing_fields_and_other_structures_are_refused(listed, tmp_path):
+    short = entry("fd:1", "abandoned")
+    del short["approval_pr"]
+    same = entry("fd:1", "overturned", played_home_goals=0, played_away_goals=3)
+    for bad in ((short,), (same,), (entry("fd:1", "abandoned"), entry("fd:1", "not_played"))):
+        listed(*bad)
+        with pytest.raises(ValueError):
+            awarded_results.read_awarded_results()
+    other = tmp_path / "other.json"
+    for value in ([], {"matches": []}, {"schema_version": 2, "matches": []}):
+        other.write_text(json.dumps(value))
+        with pytest.raises(ValueError, match="版本或结构"):
+            awarded_results.read_awarded_results(other)
+
+
+def test_reused_training_features_follow_the_official_rows(world):
+    rows = view(history.HistoryCorpus(world))
+    base = fit(rows, CUTOFF, BASELINE)
+    schedule = MotivationSchedule(history.HistoryCorpus(world)._fixtures, ZONE)
+    cache = {}
+
+    def features(official, **options):
+        fold = t157_model.CandidateFold(
+            rows, base, CUTOFF, schedule, ZONE, official=official, **options
+        )
+        fold.prepare_motivation(EVERY_STAGE)
+        return fold._context_arrays.tolist()
+
+    other = [dict(row, home_goals=9) if row["match_id"] == "fd:ruled" else row for row in rows]
+    late = dict(rows[0], match_id="late", home_id=2, away_id=1, available_utc=CUTOFF)
+    fold = t157_model.CandidateFold(rows, base, CUTOFF, schedule, ZONE, official=[*rows, late])
+    assert fold.official == rows
+    first = features(rows, feature_cache=cache)
+    assert first == features(None) == features([*rows, late])
+    assert features(other, feature_cache=cache) == features(other) != first
+
+
+@pytest.fixture
+def ruled(training_db, listed, monkeypatch):
+    """List one early match of the small library and note who gets to see its ruling."""
+    corpus = history.load_corpus(training_db)
+    first = corpus.matches("2026-01-01T00:00Z", "2026-12-01T00:00Z")[0]
+    key, score = first["match_id"], (first["home_goals"], first["away_goals"])
+    listed(entry(key, "abandoned", score, league=first["league"]))
+    seen = set()
+
+    def note(reader, rows):
+        def build(self, *args, _original=reader.__init__, **kwargs):
+            _original(self, *args, **kwargs)
+            if given := rows(self, *args):
+                seen.add((type(self).__name__, learned(given).get(key)))
+
+        monkeypatch.setattr(reader, "__init__", build)
+
+    note(LeagueTables, lambda _, rows, *__: rows)
+    note(CupResultHistory, lambda _, rows, *__: rows)
+    note(t157_model.CandidateFold, lambda fold, *_: fold.official)
+    return lambda *names: seen == {(name, score) for name in names}
+
+
+def test_every_t157_fold_counts_the_ruling_and_records_the_list(
+    training_db, tmp_path, ruled, monkeypatch
+):
+    windows = dict(
+        selection_start="2026-09-24T00:00Z",
+        selection_end="2026-10-04T00:00Z",
+        holdout_start="2026-10-05T00:00Z",
+        as_of="2026-10-16T00:00Z",
+        fixture=True,
+    )
+    t157_replay.run(training_db, tmp_path / "out", **windows)
+    assert ruled("CandidateFold", "LeagueTables", "CupResultHistory")
+    manifest = json.loads((tmp_path / "out/manifest.json").read_bytes())
+    path = awarded_results.PATH
+    assert manifest["awarded_results_sha256"] == sha256(path.read_bytes()).hexdigest()
+
+    def changed(*args, render=t157_replay.render, **kwargs):
+        path.write_bytes(path.read_bytes() + b" ")
+        return render(*args, **kwargs)
+
+    monkeypatch.setattr(t157_replay, "render", changed)
+    with pytest.raises(ValueError, match="输入发生变化"):
+        t157_replay.run(training_db, tmp_path / "invalid", **windows)
+
+
+def test_every_t164_fold_counts_the_ruling(training_db, tmp_path, ruled):
+    corpus = history.load_corpus(training_db, with_absences=True)
+    replay = t164_replay.Replay(
+        corpus,
+        training_db,
+        MotivationSchedule(corpus._fixtures, {}),
+        {},
+        t157_model.Trial("t157-b", 10, False, EVERY_STAGE),
+        metric_profile=FULL_METRIC_PROFILE,
+    )
+    trial = replay.trial_type("t164-a", 10, False, EVERY_STAGE, "both", "lineup", 10)
+    folds = _folds(corpus.matches("2026-10-05T00:00Z", "2026-10-15T00:00Z"))
+    audit = replay.compare(folds, Parameters(), {"t164-a": trial}, "t164-a", tmp_path)
+    assert audit["checked"] and audit["used_after_cutoff"] == 0
+    assert audit["truncation_mismatches"] == audit["outcome_mismatches"] == []
+    assert ruled("CandidateFold", "LeagueTables", "CupResultHistory")
+
+
+def test_the_t164_receipt_carries_the_list(training_db, tmp_path, monkeypatch):
+    for name in (
+        "feed_manifest.json",
+        "state/stats_coverage.json",
+        "state/stats_rows_manifest.json",
+        "state/audit/injuries_ingest_audit.csv",
+        "state/audit/stats_ingest_audit.csv",
+    ):
+        (tmp_path / name).parent.mkdir(exist_ok=True, parents=True)
+        (tmp_path / name).write_bytes(b"{}")
+    monkeypatch.setattr(t164_replay.subprocess, "check_output", lambda *_, **__: "test")
+    receipt = tmp_path / "feed_manifest.json"
+    files = t164_replay._snapshot(training_db, tmp_path, receipt, receipt)["code_files_sha256"]
+    committed = awarded_results.PATH.read_bytes()
+    assert files["data/model/awarded_results.json"] == sha256(committed).hexdigest()
+
+
+def test_the_health_check_counts_the_ruling_and_lists_it(training_db, tmp_path, ruled):
+    (tmp_path / "forecast.json").write_text(json.dumps(BATCH), encoding="utf-8")
+    document = health_check.inspect_inputs(training_db, tmp_path, PARAMETERS, paths=False)
+    assert ruled("TableCensus")
+    awarded = document["awarded_results"]
+    assert [row["reason"] for row in awarded["items"]] == [None]
+    assert "清单 1 条，生效 1 条。" in render(document)
+    # The table of a run before and after the list was filled shows the change.
+    empty = dict(document, awarded_results=awarded_results.summary(()))
+    assert changes(empty, document).splitlines()[2:] == [
+        "| 判出来的比分清单 / 生效条数 | 0 | 1 |",
+        "| 判出来的比分清单 / 清单条数 | 0 | 1 |",
+        "| 判出来的比分清单 / 按种类 / 没踢满 | 0 | 1 |",
+    ]
````

### 附三：#546 合并以后的那一行和它的测试（审查窗口写的；只能装在 #546 和附一、附二都在的树上）

49 行、2,287 字节，SHA-256 `0eee43446e2f4d5b9fa8cb7de4d8835bd8d1a7bdcb325518747e61d7a6e3cd7f`（末尾一个换行）。改 `t164_daily.py` 一行（#546 头提交上的第 178 行），测试文件加一条（装完 27 条）。

````diff
diff --git a/src/zucai/predict/goal_pricing/t164_daily.py b/src/zucai/predict/goal_pricing/t164_daily.py
index d348e96..0fb8c3f 100644
--- a/src/zucai/predict/goal_pricing/t164_daily.py
+++ b/src/zucai/predict/goal_pricing/t164_daily.py
@@ -175,7 +175,7 @@ def _hand_lists(context, targets, zones, checks, batch_id):
                 venues = NeutralVenues.read()
             # Grouped rounds are rebuilt on access. Reuse the fold's map across batches.
             rounds = context.fold.schedule.rounds
-            census = manual_lists.TableCensus(context.history, zones, rounds, cutoff=cutoff)
+            census = manual_lists.TableCensus(context.fold.official, zones, rounds, cutoff=cutoff)
             checks[cutoff] = census, venues, rounds
         if isinstance(checks[cutoff], str):
             raise ValueError(checks[cutoff])
diff --git a/tests/test_t226_awarded_results.py b/tests/test_t226_awarded_results.py
index 3770d5a..1dc321a 100644
--- a/tests/test_t226_awarded_results.py
+++ b/tests/test_t226_awarded_results.py
@@ -2,6 +2,7 @@
 
 import json
 from hashlib import sha256
+from types import SimpleNamespace
 
 import pandas as pd
 import pytest
@@ -19,6 +20,7 @@ from zucai.predict.goal_pricing import (
     history,
     t157_model,
     t157_replay,
+    t164_daily,
     t164_replay,
 )
 from zucai.predict.goal_pricing.absence_replay import ACTUAL_FIELDS, BASELINE
@@ -432,3 +434,15 @@ def test_the_health_check_counts_the_ruling_and_lists_it(training_db, tmp_path,
         "| 判出来的比分清单 / 清单条数 | 0 | 1 |",
         "| 判出来的比分清单 / 按种类 / 没踢满 | 0 | 1 |",
     ]
+
+
+def test_the_daily_attachment_counts_the_ruling(monkeypatch):
+    seen = []
+    fold = SimpleNamespace(official="official", schedule=SimpleNamespace(rounds={}))
+    context = SimpleNamespace(cutoff=CUTOFF, history="learned", neutral_venues={}, fold=fold)
+    lists = t164_daily.manual_lists
+    monkeypatch.setattr(lists, "TableCensus", lambda rows, *_, **__: seen.append(rows))
+    monkeypatch.setattr(lists, "inspect_hand_lists", lambda *_, **__: {})
+    monkeypatch.setattr(t164_daily, "_check_hand_lists", lambda report: [])
+    assert t164_daily._hand_lists(context, [], {}, {}, "batch") == {}
+    assert seen == ["official"]
````
