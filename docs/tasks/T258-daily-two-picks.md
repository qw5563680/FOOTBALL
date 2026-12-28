# T258 日报头一节：每天挑一场单关、一组二串一（只列出来记账，不下注）

来源：所有者 2026-12-28 的话（语音转的文字，经足球项目频道带来，服务器原样抄件）：

凌晨，要什么：

- 02:41:06：「而且我的目标是怎么说呢？二串一啊，或者单关啊为主要的资金，盈利」。
- 02:58:39：「还有一个最重要的东西就是我希望你能在那一天的比赛里面列出来二串一最稳妥的二串一，就是你说的布莱顿老板那个研究概率的那个事情，挑二串一，给我，」；02:58:43：「或者单关，」。
- 03:00:11：「可以啊，你可以每天把它放在日报里面，」（答的是频道 02:59 问的「我建议先每天列给你看，只记账、不下注，等新模型考过了再说。这样行吗？」）。
- 03:00:28：「因为之前旧的模型是有这个功能的，后面我改了一下之后呢，它就把这个取消掉了，就是二串一啊这个东西取消了。」

下午，怎么挑：

- 17:36:52：「一点四五以下的都不要。」随后取消，17:39:38：「就按照它的规律走，」；17:40:14：「行，按照这个改呗。」（频道转达：照布莱顿老板的做法，不设赔率下限，只挑我们算的赢面明显高过赔率的。）
- 17:46:41：「然后就按照审查的想法走呗。」（答的是频道 17:43 问的「用哪一条？」。频道转达：两条里他选了审查窗口那条，就是下面「范围」第 1 条；另一条是「过半、够本」，不用了。）

点头开工：

- 18:10:36：「同意，让 Codex 开工」（答的是频道 18:10 讲完挑法以后问的「同意让 Codex 照这张单子开工吗？」。频道讲了三样：先算自己的，算完才拿赔率来比；高出 10 个点以上才挑；**看长账——「每天记下我们以为能中几次、赔率觉得能中几次、真中了几次。」** 第三样照着写进了「范围」第 3、5 条。这句话只说开工，没说合并程序。）

以前的老功能是 T45 的「二串一候选（单选＋双选，纸面）」，2026-12-05 起按 T151「范围」第 6 条停了：新模型的标签是「实验」，不产生新的注单和候选。
**本单是那一条的例外**：只列出来、只记账，不进虚拟账户，不算进转正规程的场次，BET 保持禁用；老的那几本账和那一行提示都不动。
AGENTS.md「市场信息的使用」第 3 条写着日报只展示一个正式模型和竞彩赔率（只作对照）；本单拿赔率来挑列出哪几场，是所有者上面这几句话定的；怎么守红线是单子写的：不改概率、不合成新概率、单独一本账。规矩修订时，把「赔率可以拿来挑哪几场列出来，不改概率、不合成新概率、单独一本账」补在第 3 条后面（记在任务表「规矩待改」）。

**它帮我们比赔率多知道什么**：它自己不给模型加东西。它是一杆秤：每天当着所有者的面先写下来、踢完再记，我们说比赔率多知道的那十个点，到底是真本事还是瞎猜。

分支 `codex/T258-daily-two-picks`；PR 标题 `【AI交接】T258: 日报头一节每天挑一场单关和一组二串一，只记账不下注`。

## 现状（主干 `b8ae2be3`，数据分支 `e0a42a94`；数是写单时数的）

- 每一班出预测时，每场竞彩比赛的概率和当时最近一次采到的胜平负赔率已经冻在 `forecasts/<开球日>/<运行号>/forecast.json` 里（`model_probabilities`、`market`）。
  记分那一步（`src/zucai/scoreboard/command.py` 的 `run`）已经把它们、赛果和竞彩清单都读到手上。**本单不用新的数据，不发新的请求。**
- 能不能单买，看竞彩清单 `state/audit/jc_catalog/<月>.csv` 里胜平负（`poolCode` 是 `HAD`）那一栏的 **`bettingSingle`**，不看 `single`：
  停售以后 `single`、`allUp` 都会变成 0，`bettingSingle` 不变。和官方赛果页对过 141 场，两边都写 1 的 13 场、都写 0 的 122 场、对不上的 0 场，其余 6 场清单里没有胜平负。
- **开单关一阵多一阵少，最近很少。** 官方赛果页上有胜平负赔率的，一百场里开几场（按竞彩日的月份）：2025-11 到 2026-03 每月 25 到 32 场，5 月 8 场，8 月 34 场，10 月 14 场，11 月上半月 10 场。
  12 月到 12-28，清单里 241 场只有 14 场，分在 12 天，另外 16 天一场都没有，还多是强队碰强队（审查窗口从清单另数，一样）。所以单关那一行最近多数日子会空着，这不是程序的毛病。
- **「哪一天的比赛」按竞彩日分，不按开球那天的日期分。** 后半夜开球的比赛算在开卖那天。官方赛果页的 `matchDate` 写的是开球那天：5,188 场里 3,111 场比竞彩日晚一天。写单时按它分过一次，数错了，重算过。清单的 `business_date` 才是竞彩日。
- 竞彩每天 11:00 开卖，平日 22:00、周末 23:00 停售（清单 11 月、12 月每次采到的 `sellStatus` 就是这样变的）。
- 作废怎么算：比赛推迟超过 36 小时或取消，单场的退票，过关的那一场按赔率 1 算
  （[新浪彩票的说明](https://sports.sina.cn/lottery/2021-07-16/detail-ikqcfnca7177752.d.html) ，写单时打开看过；官方的条文在 [竞彩网「特殊情况」](https://www.sporttery.cn/help/2948.html) ，写单时只看到搜索摘要，说法一样）。
- 日报第一个 `## ` 大标题以前的那一段，发到 GitHub 评论放不下时会先被省掉；大标题下的内容按先后保留（`src/zucai/digest_notify.py` `_shortened_body`，第 194–219 行）。所以这一节要放成**第一个大标题**。

## 范围

新增一个模块 `src/zucai/daily_picks.py`，记分那一步写账、日报那一步读账；另外只在 `src/zucai/scoreboard/command.py`、`src/zucai/daily_digest.py` 各接上一处。

1. **挑哪些（挑法一定下来就不看结果改）。** 只看当天竞彩日的（按清单的 `business_date`，**不按开球日期**）、清单最新一条还写着在售的比赛，只看胜平负。一场比赛要同时满足：
   - 最新一班正式预测里有它，赛前已经发布，还没开球，也没有已知的赛果；用了默认实力的（程序不认识的队，`uses_unknown_team_prior`）不要，备用来源补进来的（`paper_fixture_allowed` 为假）不要；
   - 赔率是**当天**采到的（`snapshot_utc` 的北京日期等于竞彩日），来源是 `stored_had_snapshot`；
   - **只看模型自己最看好的那个结果**（三项里最大的那一项；并列第一的不要），**它的概率比赔率换算的概率高出 10 个百分点以上**（正好 10 个点可以）。赔率换算的概率先去掉竞彩抽的那一份：三个赔率各取倒数，再除以它们的和，就是 `score.py` 的 `frozen_market` 现成给的那个。
     赔率最看好的是不是同一边，不管；最看好的是平局也算。
   - 赔率多低、多高都行，**不设上下限**。（所有者 2026-11-06 给「单选＋双选」定过「1.20 以下不要」，见 T45 第 20 行，只管那条单选腿；12-28 下午他说过 1.45，随后取消了。）

   够格的按**模型的概率**从高往低排，一样高按比赛编号。凑不够就空着，不拿不够格的顶上。
   **单关**＝排在最前、`bettingSingle` 是 1 的那一场；**二串一**＝排在最前、`bettingAllup` 是 1 的两场，四支队各不相同。
2. **什么时候挑。** 记分那一步在北京时间 11:00 到 21:59 之间跑的时候挑；单关、二串一各挑一次，**挑好就不改**。这一班挑不出来的，当天后面的班再试。
   停售以后不挑，过了当天不补挑；`--as-of`、`--replay-days` 的回放只结账、不挑。正式模型没算出来、用旧模型顶班的那一班（`formal_fallback_reason`）不挑。
3. **记账。** `scoreboard/daily_picks.jsonl` 一行一次：竞彩日、单关还是二串一、挑法的名字 `own_favourite_10_points_above_price_v1`、几点挑的、哪个模型哪一版、
   每一场的对阵、开球时间、买哪边、赔率、模型和赔率各自的概率、赔率采集时间、是哪一份冻结预测（路径和 SHA256），以及结果。定下来的内容带 `decision_sha256`（照 `scoreboard/paper.py` 的 `decision_digest`），以后被改过就报错。
   `scoreboard/daily_picks.json` 是汇总：账本的 SHA256、今天挑没挑出来和为什么、每个模型版本各自挑了几次、出结果几次、中几次、**照我们的概率该中几次、照赔率的概率该中几次**（二串一按两场概率相乘；作废的那一场不算进去）、收回多少。
   两个文件自己存、自己校验，**不进** `scoreboard/summary.json` 的 `files`；这一步出任何错，只写运行日志，两个文件留上一次的，不影响记分板和日报（照 `web_research_score.update` 的做法）。
4. **结账。** 按比赛编号认，不要求开球时间没变过。踢完、比分在记分截点以前已知才算；两场里有一场没中就可以先结。
   取消的，等原定开球 36 小时以后才算作废；实际开球比原定晚 36 小时以上的也算作废。作废的那一场按赔率 1 算，两场都作废（或单关作废）退回 100。结过的不再改。
5. **日报。** 第一个大标题「今天挑的单关和二串一（只记账，不下注）」，放在「预测覆盖明细」前面，五行以内：
   - 单关一行、二串一一行：场次编号、对阵、买哪边、开球时间、赢面我们算几成、赔率算几成、赔率多少；二串一再写我们算两场都中有几成、合起来的赔率。几成用「六成三」这种写法，不用百分数。
     没挑出来的写原因：没采到在售比赛的赔率（春节停售那几天也走这一句）、没有开单关的、开了单关的里头没有一场够格、够格又能串的不到两场、顶班的旧模型出的预测。11 点以前只写「11 点开卖以后再挑」。
   - 昨天的两样中了没有。
   - 记账一行：现在这个模型从哪天起，单关、二串一各出了几次结果、**我们以为能中几次、赔率觉得能中几次、真中了几次**、每投 100 块收回多少，后面写明闭着眼买大约收回多少（单关 88、二串一 78）。换了模型版本就从头记，老的留在汇总文件里。
   - 挑法一行。
   账本还不存在时整节不出现；账本读不出来只写一行，不挡日报。全节不出现「推荐」「建议购买」。
6. **文档。** `docs/ARCHITECTURE.md` 的记分板一节（第 2312 行附近）和日报一节（第 2534 行附近）、`README.md` 的记分板一节各补一小段。没有表结构变化，没有新的子命令。

## 不做

- 不改任何模型、参数、概率；**赔率只在模型算完以后拿来比、挑哪几场列出来，不进球队模型的输入、先验、校准或选参**；不改冻结的预测文件。
- 不下注，不接任何投注；不进虚拟账户 A–F，不算进转正规程的场次；不动「二串一候选」「虚拟账户」两节和「市场参考榜」。
- 不补挑以前的日子：账从装上那天记起。
- 不挑让球、比分、总进球、半全场；不挑三串以上；不按结果回头调挑法（要改挑法，先问所有者，换一个挑法名字，从头记）。
- 不单独发消息，只写在日报里。

## 验收标准

**甲、离线（Codex 交审时贴结果）**

1. 挑：只看模型最看好的那个结果，比赔率换算的高 10 个百分点以上才挑，正好 10 个点可以、9 个点不要；和赔率看好的相反、最看好的是平局，都可以；按模型的概率从高往低。赔率 1.08 那种（赔率算八成五），模型要算到九成五才够格。并列第一的、不认识的队、备用来源的、已开球的、赔率是前一天的、没发布的、顶班的旧模型出的，各有一条用例，都不挑。北京时间后半夜 3 点开球、头一天开卖的，算在头一天（一条用例；按开球日期分的写法必须不过）。
2. 单关只取 `bettingSingle` 是 1 的；二串一两场四支队各不相同；清单最新一条不再是在售的比赛不挑。
3. 挑好以后，后面的班换了概率、换了赔率，那一行一个字不变；先只挑得出一样的，后面的班能把空着的另一样补上；11:00 以前、22:00 以后、回放（`--as-of`）都不挑。
4. 结账：两场都中、一场没中（另一场还没踢完也先结）、一场作废另一场中、两场都作废、推迟 24 小时照算、推迟 48 小时作废、取消了但还没到 36 小时先等着，各一条，钱数对得上手算；结过的再跑一遍不变。该中几次：两边各按自己的概率加起来，对得上手算；作废的那一场不算。
5. 账本被改过、文件坏了：记分板照常出，两个文件留原样，日报只多一行「账本读不出来」。
6. 日报：这一节是第一个大标题；去掉这一节，其余和主干逐字节相同；没有账本文件时整份日报和主干逐字节相同（老的 `expected_*.md` 不改）。
7. 记分那一步别的文件不变：`scoreboard/summary.json`、`scoreboard.md`、各本账里不出现这两个新文件的名字。
8. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。不改任何已有用例。

**乙、写给核对窗口（合并前）**

1. 用数据分支的副本断网跑：主干和 PR 各跑一遍 `python -m zucai.scoreboard run`、`python -m zucai.daily_digest`（时刻固定成同一个）。`scoreboard/` 里原来就有的文件逐字节相同；日报只多出这一节。
2. 拿真出过的预测一班一班走一遍（试做脚本 `sim.py`，用法见它的头几行）：2026-12-06 到 12-26 挑出来的和「附一」那 9 行相同；另一份不用本单代码、自己照规矩写的 `live_ahead.py` 也对得上（只有 12-10 那组不同：它没排掉不认识的队，中午就把弗赖堡–帕纳辛纳挑上了）。
3. 记分那一步多花的时间写下来（只读当月清单和已经在手上的预测，预计一两秒，没量过整班）。

**丙、写给 Claude（合并以后）**

1. 不另派确认运行（只动记分和日报）：看下一班 11 点以后的正式运行。日报第一节在；挑出来的两样和我用 `live_ahead.py` 照那一班的冻结预测另算的一样；写的开球时间都在日报发出以后。
2. 第二天：昨天那两样的结果和官方赛果一样，记账那行的数对得上手算。
3. 连着看三天都对，发回执。

## 怎么交

- 所有者点头以后随时可以开工，不等别的单子。DeepSeek 可以合并；不动工作流文件；不派确认运行。
- **能退**：退回以后两个文件留在数据分支上，没有程序读它们；再装上接着记，中间那几天空着。
- 和别的单子碰同一个文件的地方：`src/zucai/daily_digest.py`（T225-1、T218-2、T249、T237-4 也改，隔得远；本单只加一行引用、一行调用）；`src/zucai/scoreboard/command.py` 眼下只有本单；`docs/ARCHITECTURE.md` 多张单子都改，后合的一张先把主干合进来。
- T257（大考加考单关、二串一）直接用本单的挑法函数 `candidates`、`choose`，不另写一份。

## 以后要补

- **够格的每一场都数一遍，不只数挑中的那场。**（2026-12-29：所有者 03:32 要在日报上标出来，提前写成 [T265](T265-mark-every-match.md)，账一起记。） 光看挑出来的两样，要四个多月才分得清是我们准还是赔率准；够格的每一场都数，四十来天就分得清（审查窗口算的）。旧比赛上够格的 236 场：我们以为能中 119 场，赔率以为 80 场，真中 83 场。预测和赔率每天都冻着，随时能补算，所以本单不做；新模型换上满两个月时数一回，写进每周成绩单。那时要是改 `summarize` 的格式，得一起管已经存下的汇总：程序见汇总和账本对不上，就两份都不再写，账本从那天起停住。
- 单关老是空的：竞彩开单关的少，不是程序的毛病。所有者要是想看「不管能不能单买」的那一场，再加，不硬改挑法。
- 每周成绩单里加这两行，和「只看赔率挑」的同一天对照。本单先不做；大考那两科（T257）会用一千多场旧比赛先比出来，比一天记一笔快得多。大考也用这同一条线，考前定死，考完不改（频道讲过，所有者 2026-12-28 19:15:45 回：「行，定死不改」）。
- 新模型换上以后，二串一满 50 次有结果拿出来看一次（照旧比赛的疏密，约 100 天）：每投 100 收回比闭着眼买（88、78）还低，就在成绩单里照直写「还不如闭着眼买」，这一节留不留由所有者定。

## 附一：写单时试过的

脚本在试做脚本分支 `claude/trial-scripts-vu4wzz` 的 `trial-scripts/T258/`（提交 98df708c0b27ca1828810d351850b18e81a1d1f6）。数据分支 `e0a42a94`，主干 `b8ae2be3`，全部断网。

**旧比赛**：2026-07-01 到 11-18，1,468 场、131 个竞彩日；概率是现在的模型 `t148-v1` 的 12-06 回放，赔率是官方赛果页上停售前最后一个；没排掉不认识的队。后半夜开球的场次算前一天的竞彩日（官方页上只写比赛日，竞彩日按场次编号的「周几」推，和竞彩清单对过 711 场，全一样）。

| 挑法 | 单关：挑了／中／每投 100 收回 | 二串一：挑了／中／每投 100 收回 |
| --- | --- | --- |
| **我们最看好的，比赔率高 10 个点以上（本单）** | 47／16／99（56—141） | 65／13／105（54—164） |
| 同一条线，换成 5 个点 | 76／32／97（68—126） | 97／20／79（44—116） |
| 同一条线，换成 8 个点 | 62／24／103（68—138） | 85／19／104（64—150） |
| 同一条线，换成 12 个点 | 38／13／104（57—155） | 50／7／83（28—154） |
| 同一条线，换成 15 个点 | 26／9／104（49—167） | 28／4／98（13—203） |
| 只照模型：最看好的，不管赔率 | 119／70／106（88—125） | 120／53／78（62—95） |
| 只照赔率：赔率最看好的 | 118／72／96（82—109） | 120／71／94（79—109） |
| 两边都看好、都过半 | 57／38／95（76—113） | 96／56／93（77—109） |

括号里是按天重抽样 2,000 次的范围。几条线的差别都在运气里，所以**没有照结果去调线**：10 个点是所有者在两条线里选的。本单的挑法在这 131 天里，单关空 84 天，二串一空 66 天；挑中的赔率平均单关 2.85、二串一 8.32。

**照直说：现在这个模型还没有这个本事。** 够格的 236 场（主胜 176、平 1、客胜 59），我们说赢面平均 50.6%，赔率说 33.9%，真赢的是 35.2%：对的是赔率，不是我们。每场各买一注，每投 100 收回 94。挑出来的那些也一样：单关 47 次，我们以为能中 24 次，赔率觉得能中 16 次，真中 16 次；二串一 65 次，我们以为 19 次，赔率觉得 9 次，真中 13 次。所以这一节眼下只是记账，换上新模型以后，才看得出它说的「高出十个点」算不算数。

**真出过的预测（2026-12-06 起，`t148-v1`，照本单的规矩一班一班走）**：单关挑出 2 场中 1 场，每投 100 收回 84；二串一 7 组中 1 组，收回 66。场数少，只说明这杆秤能用，说明不了模型好坏。挑出来的 9 行（赢面：我们算的／赔率算的）：

| 几点挑的（北京） | 哪一样 | 场次、买哪边、赢面、赔率 |
| --- | --- | --- |
| 12-08 12:39 | 二串一 | 雅典AEK–加拉塔萨 主胜 0.449／0.331 2.65 ＋ 维拉–巴黎圣曼 主胜 0.388／0.237 3.71 |
| 12-09 16:27 | 二串一 | 埃因霍温–马竞 主胜 0.500／0.228 3.85 ＋ 贝蒂斯–科莫 主胜 0.461／0.354 2.48 |
| 12-10 18:07 | 二串一 | 安德莱–霍芬海姆 主胜 0.539／0.355 2.47 ＋ 里昂–圣吉联合 主胜 0.521／0.418 2.10 |
| 12-11 19:52 | 二串一 | 乌迪内斯–弗洛西诺 主胜 0.423／0.313 2.81 ＋ 埃尔切–塞维利亚 主胜 0.375／0.211 4.15 |
| 12-13 13:07 | 二串一 | 霍芬海姆–拜仁 客胜 0.710／0.552 1.59 ＋ 格罗宁根–费耶诺德 客胜 0.601／0.499 1.76 |
| 12-18 13:03 | 二串一 | 拜仁–不来梅 主胜 0.893／0.720 1.22 ＋ 尼斯–图卢兹 客胜 0.516／0.289 3.04 |
| 12-19 13:02 | 单关 | 利物浦–热刺 主胜 0.631／0.526 1.67 |
| 12-19 13:02 | 二串一 | 利物浦–热刺 主胜 0.631／0.526 1.67 ＋ 川崎前锋–柏太阳神 主胜 0.443／0.316 2.78 |
| 12-22 13:01 | 单关 | 国际米兰–拉齐奥 主胜 0.674／0.538 1.63 |

**参考改法跑过的**：新用例 49 条全过；碰到记分板和日报的 16 个老测试文件全过。上一稿的挑法跑过 105 个有关的老测试文件，也全过；这一稿只换了挑法那几行，没再跑那么多。没跑全量测试，没在数据分支整份副本上跑过。

## 附二：参考改法（程序）

从主干 `b8ae2be3` 起，`git apply` 打得上（`78403941` 上也打得上）。照它做、改得更简单都行，验收看行为。SHA256 `0f9da0e39f38debcce4a5ddb8ffdd9d31d03f8258c4cdbc186cb25f78f50447e`，443 行。

```diff
diff --git a/src/zucai/daily_digest.py b/src/zucai/daily_digest.py
index 46d90c5..1f2db86 100644
--- a/src/zucai/daily_digest.py
+++ b/src/zucai/daily_digest.py
@@ -9,6 +9,7 @@ from datetime import UTC, datetime, timedelta
 from pathlib import Path
 from statistics import fmean
 
+from zucai import daily_picks
 from zucai.api_missed_dates import MISSED_DATES_FILE, missed_date_lines
 from zucai.apif_budget import utc_stamp
 from zucai.archive_originals import scan as scan_originals
@@ -1150,6 +1151,7 @@ def generate(
         f"采集归档 UTC：{_text(feed.get('created_utc'))}；"
         f"记分板截点 UTC：{_text((summary or {}).get('as_of_utc'))}。",
         "缺失状态不推断为成功；以下均为已归档快照，不代表实时信息。",
+        *daily_picks.section(archive, at, selection),
         "",
         *coverage_lines,
         *jc_sales_day_section(
diff --git a/src/zucai/daily_picks.py b/src/zucai/daily_picks.py
new file mode 100644
index 0000000..884f69d
--- /dev/null
+++ b/src/zucai/daily_picks.py
@@ -0,0 +1,397 @@
+"""One single and one two-leg parlay a day where we rate our favourite above the price.
+
+A ledger only: picked once, settled, listed. Prices choose which matches are listed;
+they never reach a team model.
+"""
+
+import hashlib
+import json
+import logging
+import math
+from collections import defaultdict
+from datetime import timedelta
+from decimal import Decimal
+from pathlib import Path
+from tempfile import TemporaryDirectory
+
+from zucai.digest_context import audit_rows
+from zucai.forecast_archive import _path
+from zucai.prediction_disclosure import uses_unknown_team_prior
+from zucai.report.render import _md
+from zucai.scoreboard.paper import decision_digest, money, paper_fixture_allowed
+from zucai.scoreboard.score import OUTCOMES, frozen_market, instant, outcome, prematch_rows
+from zucai.sources.sporttery import BEIJING
+
+LOG = logging.getLogger(__name__)
+LEDGER = "scoreboard/daily_picks.jsonl"
+SUMMARY = "scoreboard/daily_picks.json"
+RULE = "own_favourite_10_points_above_price_v1"
+KINDS = {"single": "单关", "double": "二串一"}
+BLIND = {"single": 88, "double": 78}  # 闭着眼买，每投 100 大约收回多少（官方返还约八成八）
+OPEN_HOURS = range(11, 22)  # 竞彩每天 11:00 开卖，平日 22:00 停售；停售以后不再挑
+AHEAD = 0.10  # 我们算的赢面要比赔率算的高出十个百分点；赔率先去掉竞彩抽的那一份
+VOID_AFTER = timedelta(hours=36)  # 竞彩规则：推迟超过 36 小时或取消，这一场作废
+SIDES = {"h": "主胜", "d": "平", "a": "客胜"}
+WHY = {
+    "no_price": "今天没采到在售比赛的赔率，没挑。",
+    "fallback": "今天出预测的是顶班的旧模型，没挑。",
+    "no_single": "今天没有开单关的比赛。",
+    "none_single": "开了单关的比赛里，没有一场我们算的赢面高出赔率十个点，没挑。",
+    "none_double": "我们算的赢面高出赔率十个点、能串在一起的不到两场，没挑。",
+}
+
+
+def _favourite(probabilities):
+    best = max(probabilities.values())
+    top = [key for key in OUTCOMES if probabilities[key] == best]
+    return top[0] if len(top) == 1 else None
+
+
+def _on_sale(catalog, day):
+    """The latest official row of every match on this sale day, with its 胜平负 pool."""
+    matches = {}
+    for row in sorted(catalog or [], key=lambda r: instant(r["captured_utc"])):
+        if row["business_date"] == day.isoformat() and row["match_id"]:
+            matches.pop(row["match_id"], None)
+            if row["matchStatus"] != "Selling":
+                continue
+            pools = json.loads(row["poolList"]) if row.get("poolList") else []
+            had = [p for p in pools if str(p.get("poolCode", "")).lower() == "had"]
+            matches[row["match_id"]] = had[0] if len(had) == 1 else {}
+    return matches
+
+
+def _run_id(row):
+    return Path(row["forecast_path"]).parts[2]
+
+
+def candidates(forecasts, catalog, results, at):
+    """Legs the rule accepts, surest first, and why there may be none."""
+    day = at.astimezone(BEIJING).date()
+    on_sale = _on_sale(catalog, day)
+    rows = prematch_rows(forecasts, at)
+    newest = max(((instant(r["generated_utc"]), _run_id(r)) for r in rows), default=(None, None))[1]
+    rows = [r for r in rows if _run_id(r) == newest and r["match_id"] in on_sale]
+    if any(row.get("formal_fallback_reason") for row in rows):
+        return [], "fallback"
+    legs, priced = [], 0
+    for row in rows:
+        market = frozen_market(row)
+        known = results.get(row["match_id"], {}).get("available_utc")
+        if (
+            not market
+            or row["market"].get("source") != "stored_had_snapshot"
+            or instant(market["snapshot_utc"]).astimezone(BEIJING).date() != day
+            or instant(row["kickoff_utc"]) <= at
+            or known
+            and instant(known) <= at
+        ):
+            continue
+        priced += 1
+        side = _favourite(row["model_probabilities"])
+        if side is None or uses_unknown_team_prior(row) or not paper_fixture_allowed(row):
+            continue
+        pool = on_sale[row["match_id"]]
+        model, price = row["model_probabilities"][side], market["probabilities"][side]
+        if round(model - price, 9) < AHEAD:
+            continue
+        legs.append(
+            {
+                **{
+                    key: row[key]
+                    for key in ("match_id", "jc_num", "league", "home", "away", "kickoff_utc")
+                },
+                **{key: row[key] for key in ("batch_id", "forecast_path", "forecast_sha256")},
+                **{key: row[key] for key in ("model_name", "model_version", "generated_utc")},
+                "selection": side,
+                "sp": market["prices"][side],
+                "snapshot_utc": market["snapshot_utc"],
+                "model_probability": model,
+                "price_probability": price,
+                "single_open": str(pool.get("bettingSingle")) == "1",
+                "parlay_open": str(pool.get("bettingAllup")) == "1",
+            }
+        )
+    legs.sort(key=lambda leg: (-leg["model_probability"], leg["match_id"]))
+    return legs, None if priced else "no_price"
+
+
+def choose(legs):
+    """The surest single on open sale, and the surest pair of four different teams."""
+    single = [leg for leg in legs if leg["single_open"]][:1]
+    pool = [leg for leg in legs if leg["parlay_open"]]
+    double = next(
+        (
+            [first, second]
+            for index, first in enumerate(pool)
+            for second in pool[index + 1 :]
+            if len({first["home"], first["away"], second["home"], second["away"]}) == 4
+        ),
+        [],
+    )
+    return {"single": single, "double": double}
+
+
+def _leg_state(leg, results, at):
+    result = results.get(leg["match_id"])
+    if result is None:
+        return None
+    deadline = instant(leg["kickoff_utc"]) + VOID_AFTER
+    if result["status"] == "cancelled":
+        return "void" if at >= deadline else None
+    if (
+        result["status"] != "finished"
+        or any(type(result[key]) is not int for key in ("home_goals", "away_goals"))
+        or not result.get("available_utc")
+        or instant(result["available_utc"]) > at
+    ):
+        return None
+    if instant(result["kickoff_utc"]) > deadline:
+        return "void"
+    return "won" if outcome(result) == leg["selection"] else "lost"
+
+
+def settle(row, results, at):
+    """A void leg counts as price 1; both settled facts stay beside the frozen decision."""
+    states = [_leg_state(leg, results, at) for leg in row["legs"]]
+    if row["settlement"] or ("lost" not in states and None in states):
+        return
+    paid = Decimal(0 if "lost" in states else 100)
+    for leg, state in zip(row["legs"], states, strict=True):
+        if state == "won":
+            paid *= Decimal(str(leg["sp"]))
+    row["settlement"] = {
+        "status": "lost" if "lost" in states else "won" if "won" in states else "void",
+        "legs": states,
+        "return_per_100": money(paid),
+        "settled_utc": at.isoformat(),
+    }
+
+
+def advance(ledger, forecasts, catalog, results, at, *, pick=True):
+    """Settle old picks, then fill this sale day's empty places; a made pick never changes."""
+    at = instant(at)
+    ledger = json.loads(json.dumps(ledger))
+    if len({row["record_id"] for row in ledger}) != len(ledger):
+        raise ValueError("每日两样的账本含重复记录")
+    for row in ledger:
+        if row["decision_sha256"] != decision_digest(row):
+            raise ValueError("每日两样已定的内容被改过")
+        settle(row, results, at)
+    local = at.astimezone(BEIJING)
+    if not pick or local.hour not in OPEN_HOURS:
+        return ledger, None
+    day, made = local.date(), {row["record_id"] for row in ledger}
+    legs, reason = candidates(forecasts, catalog, results, at)
+    why = {}
+    for kind, chosen in choose(legs).items():
+        record = f"{day}:{kind}"
+        if record in made:
+            continue
+        if not chosen:
+            open_single = any(
+                str(pool.get("bettingSingle")) == "1" for pool in _on_sale(catalog, day).values()
+            )
+            empty = "no_single" if kind == "single" and not open_single else f"none_{kind}"
+            why[kind] = reason or empty
+            continue
+        row = {
+            "record_id": record,
+            "sale_day": day.isoformat(),
+            "kind": kind,
+            "rule": RULE,
+            "decided_utc": at.isoformat(),
+            **{key: chosen[0][key] for key in ("model_name", "model_version")},
+            "legs": chosen,
+            "settlement": None,
+        }
+        ledger.append({**row, "decision_sha256": decision_digest(row)})
+    return ledger, {"sale_day": day.isoformat(), "candidates": len(legs), "why": why}
+
+
+def _expected(rows, side):
+    """How many of these settled picks our model, or the price, expected to hit."""
+    return round(
+        sum(
+            math.prod(
+                leg[f"{side}_probability"]
+                for leg, state in zip(row["legs"], row["settlement"]["legs"], strict=True)
+                if state != "void"
+            )
+            for row in rows
+            if row["settlement"] and row["settlement"]["status"] != "void"
+        ),
+        2,
+    )
+
+
+def summarize(ledger):
+    """Counts per model version, so a new model starts its own line."""
+    groups = defaultdict(list)
+    for row in ledger:
+        groups[row["model_name"], row["model_version"], row["kind"]].append(row)
+    summary = defaultdict(lambda: defaultdict(dict))
+    for (name, version, kind), rows in groups.items():
+        states = [row["settlement"]["status"] for row in rows if row["settlement"]]
+        paid = [Decimal(str(r["settlement"]["return_per_100"])) for r in rows if r["settlement"]]
+        summary[name][version][kind] = {
+            "since": min(row["sale_day"] for row in rows),
+            "picked": len(rows),
+            "settled": len(states),
+            **{state: states.count(state) for state in ("won", "lost", "void")},
+            **{f"expected_{side}": _expected(rows, side) for side in ("model", "price")},
+            "return_per_100": money(sum(paid) / len(paid)) if paid else None,
+        }
+    return summary
+
+
+def read(archive):
+    ledger, summary = _path(archive, LEDGER), _path(archive, SUMMARY)
+    if not ledger.exists() and not summary.exists():
+        return [], None
+    raw, state = ledger.read_bytes(), json.loads(summary.read_bytes())
+    if hashlib.sha256(raw).hexdigest() != state["ledger_sha256"]:
+        raise ValueError("每日两样的账本 SHA256 不符")
+    return [json.loads(line) for line in raw.splitlines()], state
+
+
+def _write(archive, files):
+    before = {path: path.read_bytes() if path.exists() else None for path in files}
+    with TemporaryDirectory(prefix=".daily-picks-", dir=archive) as temporary:
+        try:
+            for path, raw in files.items():
+                staged = Path(temporary) / path.name
+                staged.write_bytes(raw)
+                staged.replace(path)
+        except OSError:
+            for path, raw in before.items():
+                path.unlink(missing_ok=True) if raw is None else path.write_bytes(raw)
+            raise
+
+
+def update(archive, feed, forecasts, results, at, *, pick=True):
+    """Never stops the scoreboard; a failure keeps the files of the last good run."""
+    try:
+        ledger, state = read(archive)
+        if not pick and not ledger:
+            return
+        catalog = audit_rows(archive, feed, "jc_catalog", at)
+        ledger, today = advance(ledger, forecasts, catalog, results, at, pick=pick)
+        raw = "".join(
+            json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"
+            for row in ledger
+        ).encode()
+        state = {
+            "schema_version": 1,
+            "as_of_utc": instant(at).isoformat(),
+            "bet_allowed": False,
+            "ledger_sha256": hashlib.sha256(raw).hexdigest(),
+            "today": today or (state or {}).get("today"),
+            "models": summarize(ledger),
+        }
+        text = json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
+        _write(
+            archive,
+            {_path(archive, LEDGER): raw, _path(archive, SUMMARY): (text + "\n").encode()},
+        )
+    except Exception:
+        LOG.exception("每日两样没算成，保留上一次的账本")
+
+
+def _share(value):
+    """六成三、六成、不到一成：所有者不看百分数。"""
+    tens, ones = divmod(int(Decimal(str(value)) * 100), 10)
+    digits = "零一二三四五六七八九十"
+    return digits[tens] + "成" + (digits[ones] if ones else "") if tens else "不到一成"
+
+
+def _leg_text(leg, *, short=False):
+    name = f"{_md(leg['home'])}–{_md(leg['away'])} {SIDES[leg['selection']]}"
+    if short:
+        return name
+    kickoff = instant(leg["kickoff_utc"]).astimezone(BEIJING).strftime("%m-%d %H:%M")
+    return (
+        f"{_md(leg['jc_num'])} {name}（{kickoff} 开球，"
+        f"赢面我们算{_share(leg['model_probability'])}、赔率算{_share(leg['price_probability'])}，"
+        f"赔率 {leg['sp']:.2f}）"
+    )
+
+
+def _today_line(kind, row, why):
+    if row is None:
+        return f"- {KINDS[kind]}：{WHY.get(why.get(kind), '今天没挑成。')}"
+    text = " ＋ ".join(_leg_text(leg) for leg in row["legs"])
+    if kind == "double":
+        together, price = Decimal(1), Decimal(1)
+        for leg in row["legs"]:
+            together *= Decimal(str(leg["model_probability"]))
+            price *= Decimal(str(leg["sp"]))
+        text += f"；两场都中才算中，合起来我们算{_share(together)}，赔率 {price:.2f}"
+    return f"- {KINDS[kind]}：{text}。"
+
+
+def _last_line(rows):
+    words = {"won": "中了", "lost": "没中", "void": "作废（延期或取消），不算", None: "还没出结果"}
+    parts = []
+    for kind, label in KINDS.items():
+        row = rows.get(kind)
+        parts.append(
+            f"{label} {'＋'.join(_leg_text(leg, short=True) for leg in row['legs'])}，"
+            f"{words[(row['settlement'] or {}).get('status')]}"
+            if row
+            else f"{label}没挑"
+        )
+    return "- 昨天的：" + "；".join(parts) + "。"
+
+
+def _ledger_line(models, model):
+    kinds = (models or {}).get(model.name, {}).get(model.version, {})
+    if not kinds:
+        return "- 记账：现在这个模型还没有记录。"
+    parts = []
+    for kind, label in KINDS.items():
+        row = kinds.get(kind)
+        if not row:
+            parts.append(f"{label}还没挑过")
+        elif not row["settled"]:
+            parts.append(f"{label}挑了 {row['picked']} 次，还没出结果")
+        else:
+            parts.append(
+                f"{label}出了结果的 {row['settled']} 次，"
+                f"我们以为能中 {row['expected_model']:.1f} 次，"
+                f"赔率觉得能中 {row['expected_price']:.1f} 次，真中 {row['won']} 次，"
+                f"每投 100 块收回 {row['return_per_100']:.0f} 块（闭着眼买大约 {BLIND[kind]}）"
+            )
+    since = min(row["since"] for row in kinds.values())
+    return f"- 记账（{since} 起）：" + "；".join(parts) + "。"
+
+
+def section(archive, at, model):
+    """The report's first chapter; a broken ledger costs one line, never the report."""
+    title = ["", "## 今天挑的单关和二串一（只记账，不下注）", ""]
+    try:
+        ledger, state = read(archive)
+        if state is None:
+            return []
+        local = instant(at).astimezone(BEIJING)
+        day, last = local.date(), state["today"] or {}
+        by_day = defaultdict(dict)
+        for row in ledger:
+            by_day[row["sale_day"]][row["kind"]] = row
+        today = by_day.get(day.isoformat(), {})
+        why = last["why"] if last.get("sale_day") == day.isoformat() else {}
+        lines = [
+            *(
+                ["- 今天的：11 点开卖以后再挑。"]
+                if local.hour < OPEN_HOURS.start
+                else [_today_line(kind, today.get(kind), why) for kind in KINDS]
+            ),
+            _last_line(by_day.get((day - timedelta(days=1)).isoformat(), {})),
+            _ledger_line(state["models"], model),
+            "- 挑法：只看我们自己最看好的那个结果，赢面比赔率算的高出十个点（一成）以上才挑，"
+            "够格的里头挑把握最大的；开卖以后挑一次就不改，没有就空着。",
+        ]
+        return [*title, *lines, ""]
+    except Exception:
+        LOG.exception("每日两样读不出来")
+        return [*title, "- 账本读不出来，原因见运行记录。", ""]
diff --git a/src/zucai/scoreboard/command.py b/src/zucai/scoreboard/command.py
index f561a73..0dde0c2 100644
--- a/src/zucai/scoreboard/command.py
+++ b/src/zucai/scoreboard/command.py
@@ -11,6 +11,7 @@ from pathlib import Path
 from tempfile import TemporaryDirectory
 
 from zucai.cloud_feeds import digest, restore_feeds
+from zucai.daily_picks import update as update_daily_picks
 from zucai.forecast_archive import _path, verify_forecasts
 from zucai.forecast_publication import publication_times
 from zucai.formal_model import DIXON_COLES, GOAL_PRICING, frozen_formal_model
@@ -452,6 +453,7 @@ def run(archive: Path, *, as_of=None, replay_days=None):
         blend_raw=blend_raw,
         history=history_updates,
     )
+    update_daily_picks(archive, feed, forecasts, results, at, pick=as_of is None)
     try:
         from zucai.web_research_score import update as update_web_research
 
```

## 附三：参考用例

SHA256 `3afaebb084618e0dd58e3c6611a6cd1ed2d3606c4f8095f90ac341e6c5c7a36d`，366 行。

```diff
diff --git a/tests/test_t258_daily_picks.py b/tests/test_t258_daily_picks.py
new file mode 100644
index 0000000..a45e422
--- /dev/null
+++ b/tests/test_t258_daily_picks.py
@@ -0,0 +1,360 @@
+"""One single and one two-leg parlay a day: when they are made, settled and shown."""
+
+import json
+import re
+from datetime import timedelta
+from types import SimpleNamespace
+
+import pytest
+
+from test_daily_digest import NOW as REPORT_TIME
+from test_daily_digest import digest_archive as digest_archive
+from test_scoreboard_command import files
+from test_scoreboard_command import scoreboard_archive as scoreboard_archive
+from test_scoreboard_score import NOW as OLD_CUTOFF
+from zucai import daily_picks
+from zucai.daily_digest import generate
+from zucai.scoreboard.command import run as score_archive
+from zucai.scoreboard.score import instant
+
+NOON = instant("2027-01-09T04:30:00Z")  # 北京时间 2027-01-09 12:30，周六
+MODEL = SimpleNamespace(name="goal-pricing", version="t164-v1")
+
+
+def match(number, model, prices, *, home=None, away=None, kickoff="2027-01-09T15:00:00Z", **extra):
+    snapshot = extra.pop("snapshot", "2027-01-09T03:20:00Z")
+    run = extra.pop("run", "9001-1")
+    generated = extra.pop("generated", "2027-01-09T04:10:00Z")
+    return {
+        "match_id": f"jc:{number}",
+        "source": "jc",
+        "jc_num": f"周六{number:03d}",
+        "league": "测试联赛",
+        "home": home or f"主{number}",
+        "away": away or f"客{number}",
+        "kickoff_utc": kickoff,
+        "status": "predicted",
+        "mode": "prematch",
+        "batch_id": f"{run}-2027-01-09",
+        "forecast_path": f"forecasts/2027-01-09/{run}/forecast.json",
+        "forecast_sha256": "a" * 64,
+        "generated_utc": generated,
+        "as_of_utc": generated,
+        "published_utc": generated,
+        "model_name": MODEL.name,
+        "model_version": MODEL.version,
+        "model_probabilities": dict(zip("hda", model, strict=True)),
+        "market": {
+            "source": "stored_had_snapshot",
+            "prices": dict(zip("hda", prices, strict=True)),
+            "snapshot_utc": snapshot,
+        },
+        "metadata": {"unknown_team_prior": False},
+        **extra,
+    }
+
+
+def sale(*numbers, single=(), captured="2027-01-09T03:20:00Z", status="Selling", day="2027-01-09"):
+    return [
+        {
+            "business_date": day,
+            "match_id": f"jc:{number}",
+            "matchStatus": status,
+            "captured_utc": captured,
+            "poolList": json.dumps(
+                [
+                    {"poolCode": "HHAD", "bettingSingle": 0, "bettingAllup": 1},
+                    {
+                        "poolCode": "HAD",
+                        "bettingSingle": int(number in single),
+                        "bettingAllup": 1,
+                    },
+                ]
+            ),
+        }
+        for number in numbers
+    ]
+
+
+HOME = (0.70, 0.20, 0.10)
+PRICES = (1.60, 3.6, 5.0)
+ROWS = [
+    match(1, (0.62, 0.22, 0.16), (1.90, 3.4, 3.7)),  # 赔率算 0.48，高出 14 个点
+    match(2, HOME, PRICES),  # 赔率算 0.57，高出 13 个点，把握最大
+    match(3, (0.20, 0.25, 0.55), PRICES),  # 看好的和赔率相反，高出 37 个点，把握最小
+    match(4, (0.66, 0.20, 0.14), (1.50, 3.9, 5.6)),  # 赔率算 0.61，只高出 5 个点
+]
+
+
+def advance(rows, catalog, *, at=NOON, ledger=(), results=None, **options):
+    return daily_picks.advance(list(ledger), rows, catalog, results or {}, at, **options)
+
+
+def picked(ledger):
+    return {r["record_id"]: [leg["match_id"] for leg in r["legs"]] for r in ledger}
+
+
+def test_picks_our_favourite_well_above_the_price_surest_first():
+    ledger, today = advance(ROWS, sale(1, 2, 3, 4, single=(1, 3, 4)))
+    assert picked(ledger) == {"2027-01-09:single": ["jc:1"], "2027-01-09:double": ["jc:2", "jc:1"]}
+    assert today == {"sale_day": "2027-01-09", "candidates": 3, "why": {}}
+    leg = ledger[0]["legs"][0]
+    assert (leg["selection"], leg["sp"], leg["model_probability"]) == ("h", 1.90, 0.62)
+    assert leg["price_probability"] == pytest.approx(0.4826, abs=1e-4)
+    only, _ = advance(ROWS[2:], sale(3, 4, single=(3, 4)))
+    assert [(x["match_id"], x["selection"]) for x in only[0]["legs"]] == [("jc:3", "a")]
+    assert ledger[0]["model_version"] == "t164-v1"
+    assert all(row["settlement"] is None for row in ledger)
+
+
+@pytest.mark.parametrize(
+    ("change", "kept"),
+    [
+        ({}, True),
+        ({"prices": (1.08, 8.5, 21.0)}, False),
+        ({"prices": (1.5, 3.9, 5.6)}, False),
+        ({"model": (0.60, 0.20, 0.20), "prices": (1.8, 3.6, 3.6)}, True),
+        ({"model": (0.59, 0.21, 0.20), "prices": (1.8, 3.6, 3.6)}, False),
+        ({"model": (0.45, 0.30, 0.25), "prices": (3.0, 3.3, 2.2)}, True),
+        ({"model": (0.30, 0.42, 0.28), "prices": (2.4, 3.2, 2.9)}, True),
+        ({"metadata": {"unknown_team_prior": True}}, False),
+        ({"jc_backup": True}, False),
+        ({"kickoff": "2027-01-09T04:20:00Z"}, False),
+        ({"snapshot": "2027-01-08T12:00:00Z"}, False),
+        ({"model": (0.4, 0.2, 0.4)}, False),
+        ({"published_utc": None}, False),
+        ({"formal_fallback_reason": "训练失败"}, False),
+    ],
+)
+def test_only_a_fresh_priced_unstarted_known_official_match_counts(change, kept):
+    change = dict(change)
+    row = match(7, change.pop("model", HOME), change.pop("prices", PRICES), **change)
+    ledger, _ = advance([row], sale(7, single=(7,)))
+    assert bool(ledger) is kept
+
+
+def test_ties_teams_and_withdrawn_matches():
+    rows = [match(n, HOME, PRICES) for n in (12, 11)]
+    rows.append(match(13, HOME, PRICES, home="主11"))
+    ledger, _ = advance(rows, sale(11, 12, 13, single=(12, 13)))
+    assert picked(ledger) == {
+        "2027-01-09:single": ["jc:12"],
+        "2027-01-09:double": ["jc:11", "jc:12"],
+    }
+    ledger, _ = advance([rows[1], rows[2]], sale(11, 13))
+    assert ledger == []  # 同一支队不能占两场
+    gone = sale(11, 12) + sale(11, status="Refund", captured="2027-01-09T04:00:00Z")
+    assert advance(rows, gone)[0] == []
+
+
+def test_a_match_after_midnight_belongs_to_the_day_it_was_sold():
+    rows = [match(n, HOME, PRICES, kickoff="2027-01-09T19:00:00Z") for n in (21, 22)]
+    ledger, _ = advance(rows, sale(21, 22, single=(21,)))  # 北京时间 01-10 03:00 开球，01-09 卖
+    assert picked(ledger) == {
+        "2027-01-09:single": ["jc:21"],
+        "2027-01-09:double": ["jc:21", "jc:22"],
+    }
+    assert advance(rows, sale(21, 22, single=(21,), day="2027-01-10"))[0] == []
+
+
+def test_a_pick_never_changes_and_an_empty_place_may_be_filled_later():
+    ledger, today = advance(ROWS[:1], sale(1, 2, single=(1,)))
+    assert picked(ledger) == {"2027-01-09:single": ["jc:1"]}
+    assert today["why"] == {"double": "none_double"}
+    frozen = json.dumps(ledger, sort_keys=True)
+    evening = NOON + timedelta(hours=7)
+    later = [
+        match(
+            1, (0.30, 0.20, 0.50), (3.0, 3.4, 2.1), run="9002-1", generated="2027-01-09T11:10:00Z"
+        ),
+        *(match(n, HOME, PRICES, run="9002-1", generated="2027-01-09T11:10:00Z") for n in (5, 6)),
+    ]
+    again, _ = advance(ROWS[:1] + later, sale(1, 5, 6, single=(1, 5)), at=evening, ledger=ledger)
+    assert json.dumps(again[:1], sort_keys=True) == frozen
+    assert picked(again)["2027-01-09:double"] == ["jc:5", "jc:6"]
+    changed = json.loads(json.dumps(again))
+    changed[0]["legs"][0]["sp"] = 9.9
+    with pytest.raises(ValueError, match="已定的内容被改过"):
+        advance([], [], at=evening, ledger=changed)
+
+
+@pytest.mark.parametrize("beijing", ["09T00:30", "09T10:59", "09T22:00", "09T23:30"])
+def test_nothing_is_picked_outside_the_selling_hours(beijing):
+    at = instant(f"2027-01-{beijing}:00+08:00")
+    row = match(1, HOME, PRICES, generated="2027-01-08T16:10:00Z")
+    row["market"]["snapshot_utc"] = "2027-01-08T16:05:00Z"
+    assert advance([row], sale(1, single=(1,)), at=at) == ([], None)
+
+
+@pytest.mark.parametrize(("rows", "catalog"), [([], sale(1, 2, single=(1,))), (ROWS, None)])
+def test_without_todays_prices_the_day_stays_empty(rows, catalog):
+    ledger, today = advance(rows, catalog)
+    assert ledger == [] and set(today["why"].values()) == {"no_price"}
+
+
+def test_no_single_on_open_sale_is_said_plainly():
+    ledger, today = advance(ROWS, sale(1, 2, 3, 4))
+    assert picked(ledger) == {"2027-01-09:double": ["jc:2", "jc:1"]}
+    assert today["why"] == {"single": "no_single"}
+
+
+def test_replay_settles_but_never_picks():
+    assert advance(ROWS, sale(1, 2, single=(1,)), pick=False) == ([], None)
+
+
+def result(home, away, *, status="finished", kickoff="2027-01-09T15:00:00Z", available=None):
+    return {
+        "status": status,
+        "home_goals": home,
+        "away_goals": away,
+        "kickoff_utc": kickoff,
+        "available_utc": available or "2027-01-09T17:00:00Z",
+    }
+
+
+CANCELLED = result(None, None, status="cancelled")
+
+
+@pytest.mark.parametrize(
+    ("first", "second", "hours", "status", "paid"),
+    [
+        (result(1, 0), result(2, 1), 13, "won", 304),
+        (result(1, 0), result(1, 1), 13, "lost", 0),
+        (result(0, 0), None, 13, "lost", 0),
+        (result(1, 0), None, 13, None, None),
+        (result(1, 0), result(2, 1, available="2027-01-10T09:00:00Z"), 13, None, None),
+        (result(1, 0), CANCELLED, 13, None, None),
+        (result(1, 0), CANCELLED, 60, "won", 190),
+        (CANCELLED, CANCELLED, 60, "void", 100),
+        (result(1, 0), result(0, 1, kickoff="2027-01-11T15:00:00Z"), 60, "won", 190),
+        (result(1, 0), result(2, 1, kickoff="2027-01-10T15:00:00Z"), 60, "won", 304),
+    ],
+)
+def test_settlement_follows_the_match_number_and_voids_like_the_official_rule(
+    first, second, hours, status, paid
+):
+    ledger, _ = advance(ROWS, sale(1, 2, 3, 4))
+    results = {key: value for key, value in (("jc:1", first), ("jc:2", second)) if value}
+    # 每场价钱：1.90 和 1.60
+    settled, _ = advance([], [], at=NOON + timedelta(hours=hours), ledger=ledger, results=results)
+    got = settled[0]["settlement"]
+    assert (got and got["status"]) == status
+    if status:
+        assert got["return_per_100"] == pytest.approx(paid, abs=0.011)
+        final, _ = advance([], [], at=NOON + timedelta(hours=90), ledger=settled, results={})
+        assert final[0]["settlement"] == got
+
+
+def test_counts_are_kept_per_model_version():
+    ledger, _ = advance(ROWS, sale(1, 2, 3, 4))
+    settled, _ = advance(
+        [],
+        [],
+        at=NOON + timedelta(hours=13),
+        ledger=ledger,
+        results={"jc:1": result(1, 0), "jc:2": result(2, 1)},
+    )
+    models = daily_picks.summarize(settled)
+    double = models["goal-pricing"]["t164-v1"]["double"]
+    assert (double["picked"], double["settled"], double["won"]) == (1, 1, 1)
+    assert (double["expected_model"], double["expected_price"]) == (0.43, 0.27)  # 0.70×0.62
+    other = SimpleNamespace(name="goal-pricing", version="t164-v2")
+    assert daily_picks._ledger_line(models, other) == "- 记账：现在这个模型还没有记录。"
+
+
+@pytest.mark.parametrize(("first", "hits"), [(result(1, 0), 0.62), (CANCELLED, 0)])
+def test_a_void_leg_is_not_counted_as_expected(first, hits):
+    ledger, _ = advance(ROWS, sale(1, 2, 3, 4))
+    late, results = NOON + timedelta(hours=60), {"jc:1": first, "jc:2": CANCELLED}
+    settled, _ = advance([], [], at=late, ledger=ledger, results=results)
+    row = daily_picks.summarize(settled)["goal-pricing"]["t164-v1"]["double"]
+    assert row["expected_model"] == hits
+
+
+def test_a_failure_keeps_the_last_good_files(tmp_path, monkeypatch):
+    archive = tmp_path / "archive"
+    (archive / "scoreboard").mkdir(parents=True)
+    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, 3, 4, single=(1,)))
+    daily_picks.update(archive, {}, ROWS, {}, NOON)
+    before = files(archive)
+    assert set(before) == {daily_picks.LEDGER, daily_picks.SUMMARY}
+    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: 1 / 0)
+    daily_picks.update(archive, {}, ROWS, {}, NOON)
+    assert files(archive) == before
+    (archive / daily_picks.LEDGER).write_bytes(b"{}\n")
+    broken = files(archive)
+    daily_picks.update(archive, {}, ROWS, {}, NOON)
+    assert files(archive) == broken
+    assert "账本读不出来" in "\n".join(daily_picks.section(archive, NOON, MODEL))
+
+
+def test_the_chapter_in_plain_words(tmp_path, monkeypatch):
+    archive = tmp_path / "archive"
+    (archive / "scoreboard").mkdir(parents=True)
+    assert daily_picks.section(archive, NOON, MODEL) == []
+    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, 3, 4, single=(1,)))
+    daily_picks.update(archive, {}, ROWS, {}, NOON)
+    text = "\n".join(daily_picks.section(archive, NOON, MODEL))
+    assert (
+        "- 单关：周六001 主1–客1 主胜"
+        "（01-09 23:00 开球，赢面我们算六成二、赔率算四成八，赔率 1.90）。" in text
+    )
+    assert "两场都中才算中，合起来我们算四成三，赔率 3.04。" in text
+    assert "- 昨天的：单关没挑；二串一没挑。" in text
+    assert "单关挑了 1 次，还没出结果" in text
+    assert "建议购买" not in text and "推荐" not in text and "%" not in text
+    results = {"jc:1": result(1, 0), "jc:2": result(1, 1)}
+    morning = NOON + timedelta(hours=20)
+    daily_picks.update(archive, {}, [], results, morning)
+    text = "\n".join(daily_picks.section(archive, morning, MODEL))
+    assert "- 今天的：11 点开卖以后再挑。" in text
+    assert "- 昨天的：单关 主1–客1 主胜，中了；二串一 主2–客2 主胜＋主1–客1 主胜，没中。" in text
+    assert (
+        "单关出了结果的 1 次，我们以为能中 0.6 次，赔率觉得能中 0.5 次，真中 1 次，"
+        "每投 100 块收回 190 块（闭着眼买大约 88）" in text
+    )
+
+
+def test_an_empty_place_says_why(tmp_path, monkeypatch):
+    archive = tmp_path / "archive"
+    (archive / "scoreboard").mkdir(parents=True)
+    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 4, single=(4,)))
+    daily_picks.update(archive, {}, ROWS, {}, NOON)
+    text = "\n".join(daily_picks.section(archive, NOON, MODEL))
+    assert "- 单关：开了单关的比赛里，没有一场我们算的赢面高出赔率十个点，没挑。" in text
+    assert "- 二串一：我们算的赢面高出赔率十个点、能串在一起的不到两场，没挑。" in text
+
+
+@pytest.mark.parametrize(
+    ("value", "text"),
+    [(0.63, "六成三"), (0.60, "六成"), (0.099, "不到一成"), (0.1, "一成"), (1, "十成")],
+)
+def test_share_in_tenths(value, text):
+    assert daily_picks._share(value) == text
+
+
+def test_scoreboard_run_keeps_the_picks_apart(scoreboard_archive):
+    score_archive(scoreboard_archive, as_of=OLD_CUTOFF)
+    own = {daily_picks.LEDGER, daily_picks.SUMMARY}
+    assert not own & set(files(scoreboard_archive))
+    score_archive(scoreboard_archive)
+    after = files(scoreboard_archive)
+    assert own <= set(after) and after[daily_picks.LEDGER] == b""
+    assert json.loads(after[daily_picks.SUMMARY])["models"] == {}
+    assert (
+        b"daily_picks" not in after["scoreboard/summary.json"] + after["scoreboard/scoreboard.md"]
+    )
+
+
+def test_the_chapter_comes_first_and_changes_nothing_else(digest_archive, tmp_path):
+    def report(name):
+        out = tmp_path / name
+        return generate(digest_archive, out, now=REPORT_TIME, run_id="offline-1").read_text()
+
+    plain = report("plain")
+    daily_picks.update(digest_archive, {"files": {}}, [], {}, REPORT_TIME)
+    text = report("picks")
+    title = "## 今天挑的单关和二串一（只记账，不下注）"
+    assert re.findall(r"(?m)^## .*$", text) == [title, *re.findall(r"(?m)^## .*$", plain)]
+    start = text.index("\n" + title)
+    assert text[:start] + text[text.index("\n## ", start + 5) :] == plain
```
