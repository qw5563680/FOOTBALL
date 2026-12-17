# T192 比赛「第几轮」采回来就存进库，旧比赛从存档原件补上（「离下一场几天」「杯赛进程」读得到）

## 来源

- 所有者 2026-12-13（讨论窗口转达）：「全部修完再上线」。这是体检（T185）查出的 14 件里的第 3 件「积分形势、离下一场几天大多读不到」。分三块修：轮次存进库（「离下一场几天」）由本单修；赛季认对、积分表补齐（「积分形势」）是 T193；分段、分区联赛，以及没写轮次的比赛怎么算「已排定」，是 T196。
- `AGENTS.md`「问题一次找全、一次修好」「体检的数跟着任务单走」。
- 2026-12-14（北京时间）照 #421 的审查（评论 7678247231）改了这几处：
  - 必须修第 1 条：两个共用文件的先后；
  - 必须修第 6 条：关联到已有比赛的那些场，轮次存在哪个编号下；
  - 必须修第 7 条：新加的状态文件存不进数据分支；
  - 建议修里 T192 的三条：自动补旧挂在哪里；football-data.org 存两个值、带不带轮次号；「新表里还没有的」。
- 照「一次找全」，重量数的时候在同一条路上又查出两件，一并写进本单：
  - 杯赛有一批轮次文字，程序排不出先后（比如 `3rd Qualifying Round`、`Knockout Round Play-offs`、`1/128-finals`），补上轮次以后「杯赛进程」照样读不到。本单加一张固定对照表（范围第 6 条、现状第 4 条）。
  - 存档原件里还有一批比赛，和库里的 football-data／竞彩比赛像是同一场，但库里没有任何一处记下它们是同一场。本单不替它们认（「几条总规矩」最后一条、现状第 2 条）。

## 怎么交

一个 PR，由 Codex 做。照 `AGENTS.md`「体检的数跟着任务单走」：交审时把下面「现状」里的数改前、改后各贴一遍。

| 分支 | PR 标题 | 什么时候开工、合并 |
| --- | --- | --- |
| `codex/T192-round-labels` | `【AI交接】T192: 比赛轮次存进库，旧比赛从存档原件补上` | **可以开工**：#418（T186）12-14 已合并，T200（#426）12-15 已合并。12-16 Claude 在当天的主干 `5c2d5155` 上把「现状」的数重量了一遍，本单的数一个没变（见「数法」）。合并照所有者 12-13 定的「一次合并一个」：本单动每天那条路（采集、入库、存档），合并后先跑一班确认，各步成功再合并下一个 |

**12-16 补充**：Claude 合并前核对 #445 查出欧战附加赛新写法带出的判错，所有者当天定在 #445 里一起修。改什么、数是多少、怎么验，见文末「补充」一节；和前文不一致的地方以那一节为准。

**改同两个文件的先后**（T188、T191、T192、T197 四张单里这一段一字不差）：一次一个，前一张合并以后，后一张才开工。

| 文件 | 先后 |
| --- | --- |
| `.github/workflows/football-feeds.yml` | T191-1 → T188 → T197-1（T191-2 不改它，12-18 探测以后定） |
| `src/zucai/cloud_feeds.py` | #418（T186）→ T192 → T191-2 → T197-1 → #388（T170，新模型换上以后；合并主干时带上前面几张的改动） |

- T191-1 排第一个：所有者 12-13 定「#421 合并后，Codex 有空位就做」。它小，又最先能开工。T188 本来就要等 #418、#422 合并；那时 T191-1 还没合并的，T188 等它合并再开工。
- T191-2（12-18 照真实探测的结果定）：不改工作流文件；`cloud_feeds.py` 只在每天采名单那一支加一处调用（见 T191「T191-2」一节第 2 条），排在 T192 之后、T197-1 之前。排在 T197-1 前面的原因：最后一次回放（日程第 15 步）等 T191-2 把往期开奖记录采齐以后才开始（所有者 12-17 定），T197-1 12-18 还没开工。T191-2 不碰 `cloud_feeds.py` 的那些部分（新程序、测试、文档），单子合并就开工，不等 T192；`cloud_feeds.py` 那一处等 T192 合并、把主干合进分支以后再加。
- T194 不改这两个文件：存进数据分支的进度和摘要都用白名单里已有的文件名。
- T192 每天自动补轮次，挂在 `cloud_feeds.py` 每天采集里存档（第 1691 行 `export_feeds`）之前，不加 workflow 的步骤。
- T188 不改 `cloud_feeds.py`；同类清单查出来要改它的，写进 PR，由 Claude 记进任务表另排。

写单时查过的三样（`AGENTS.md`）：

- **会不会改到同一个文件**（对着程序里实际调用的地方查的；12-16 在主干 `5c2d5155` 上重查过，行号以这一版为准）：
  - 本单要动的程序文件：
    - 采回来：`src/zucai/sources/api_common.py`（`ApiGame`，第 25–38 行）、`src/zucai/sources/api_football.py`（`parse`，第 436 行起；建 `ApiGame` 在第 511 行）、`src/zucai/sources/football_data_org.py`（`_game`，第 451–477 行；建 `ApiGame` 在第 464 行）。
    - 存进库：`src/zucai/models.py`（新表）、`src/zucai/sources/apif_ingest.py`（`import_apif_games`，第 598 行起）、`src/zucai/sources/fdorg_ingest.py`（`import_fdorg_games`，第 470 行起）。
    - 跟数据分支走：`src/zucai/cloud_feeds.py`（`export_feeds`、`archive_info`、`restore_feeds`、`main()` 存档前那一段）。
    - 补旧的：新文件（建议 `src/zucai/round_labels.py`，存哪几行、补旧、读出都放这里）。
    - 模型读到：`src/zucai/predict/goal_pricing/known_schedule.py`（`read_schedule_rounds`，第 96–109 行；`_round_order`，第 116–122 行）。
    - 文档：`docs/ARCHITECTURE.md`（数据模型）、`docs/DATA_SOURCES.md`（两个接口的轮次字段）、`README.md`（新命令一行）。
  - 各处调用：
    - `ApiGame(` 只在 `api_football.py` 第 511 行和 `football_data_org.py` 第 464 行建；新字段加在最后、默认空，别处不用改。
    - `import_apif_games` 在 `sources/apif_command.py` 第 173 行、`identity_gate_evidence.py` 第 426、548 行、`identity_gate_evidence_gen.py` 第 161 行调用；`import_fdorg_games` 在 `sources/fdorg_command.py` 第 327 行调用。
    - `read_schedule_rounds` 在 `t164_daily.py` 第 142 行（每天）、`t164_replay.py` 第 1055 行（回放）、`t157_replay.py` 第 626 行、体检 `health_check.py` 第 273 行调用。四处都只用它的返回值（比赛编号 → 轮次文字），本单不改返回的样子。
    - `_round_order` 只在 `known_schedule.py` 自己的第 386、390 行用（`CupResultHistory._status`，判一支队在一项杯赛里是不是已出局）。
  - 和开着的 PR、别的单子比（12-16 重查）：
    - #418（T186，改 `apif_ingest.py`、`cloud_feeds.py`）12-14 已合并；T200（#426，改 `fdorg_ingest.py` 的 `_link_target()`，第 228 行）12-15 已合并。本单在合并了它们的主干上做，改同一个文件的 `import_fdorg_games`（第 470 行起）。
    - #388（T170）改 `cloud_feeds.py`，排在本单和 T197-1 之后（上面那张表）。
    - #422（T189）12-15 已合并，它改的程序文件和本单不重。
    - T193（#428，赛季、积分表）不改本单的程序文件，可以同时做；T196（分段、分区联赛）也改 `known_schedule.py`（`MotivationSchedule`），排在本单之后；T197-1 改 `cloud_feeds.py`，排在本单之后。
    - T194（#431）已合并，没改本单的文件。T187（#435）、T188、T191-1（#427）、T195（#430）、T198（#436）、T199（#434）、T201 不碰本单的程序文件。T202 只调用 `import_apif_games`、不改它（T202 第 57 行），本单合并以后，它重放进库的比赛一样存轮次。T203（#441）不改 `cloud_feeds.py`（T203 第 38 行）。
    - `api_common.py`、`api_football.py`、`football_data_org.py`、`models.py`、`apif_ingest.py`、`fdorg_ingest.py`、`known_schedule.py` 这几处，开着的 PR 都没改。
    - 三份文档好几张单都改：`docs/ARCHITECTURE.md`（#441、#436、#435、#434、#430、#388、T188、T201）、`docs/DATA_SOURCES.md`（#436、#435、#430、#427、T197-1）、`README.md`（#427、#388、T188）。各加各的段落，不另排先后：后合并的一张先合并主干、两边的段落都留下，再交审。
- **数法**：
  - 「下一场」「积分形势」用体检命令（T185）的两行：训练行每一边，`next_match` 不为空、`standings` 不为空；按开球年份，2023 年起。另数 12-10 那一批 36 个目标边。
  - 程序：本地合起来的 `09fdf250`，它的 `src`、`tests`、`data`、`scripts` 和主干 `0e271df6`（#417 合并）逐字节相同。12-14 的主干 `612279cc` 只多 #423（T190）：它改的是竞彩、14 场和日报那一块，`predict/goal_pricing/` 下只改了 `formal.py`（出预测时标「竞彩未开售」），体检读的训练、目标、轮次那几处一处没动。12-14 Claude 用当时的主干 `612279cc` 在同一个乙库、同一批目标上重跑了同一条体检命令（改前那一遍）：除了用时和内存，每一项都和 `09fdf250` 那一遍相同。
  - 12-16 开工前，Claude 用当天的主干 `5c2d5155`（#418、#422、T200 都已合并）在同一个乙库、同一批目标上，把改前、改后两遍体检和附 5 的「杯赛进程」、判没判错各重跑了一遍：
    - 本单的数一个没变：「下一场」「积分形势」、36 个目标边、「杯赛进程」三步、判错 0，都和下面「现状」的表相同；补丁前后体检输出变了的 128 项，变化和 12-13 那两遍逐项相同。
    - 体检输出另有两处和 12-13 不一样，改前、改后两遍一样，和本单无关：#418 让存档那一块按球队数的几样变多（全部比赛 20,020 → 22,251，有技术数据的 2,774 → 3,361，另多一栏「已批准、待生效」）；#422 给伤停表加了两列（`availability_basis`、`available_utc`）。Codex 贴改前、改后时，以交审那天的主干为准。
  - 「改后」也是同一条体检命令（断网、库只读），只是把附 2 算出的轮次加进 `read_schedule_rounds` 的返回值再跑（补丁附在最后）。所以这些数和体检输出是同一种数法。
  - 「杯赛进程」（`CupResultHistory.context` 的 `europe`、`domestic_cup` 不为空）体检命令不数，本单另数：同一版程序、同一个截点、同一批训练比赛，逐边调用（附 5）。「判没判错」用库里的真实赛程核对（附 5）。
- **数据**：
  - 「乙库」：数据分支（`data/football-feeds`）提交 `41f9868f9b3f451e28654355305b1a5ae72544dc` 还原出的库，体检输出里库的指纹 `f873ba01c889`，截点 2026-12-10T12:14:18Z。
  - 存档原件：同一提交的 `state/catalogue/*/backfill/api-football/*/fixtures_*.json`，1,470 个（连旁边的 `.meta.json` 共 136 MB）。
  - Codex 还原不了这一份，就用手上的副本，在 PR 里写明是哪一份（数据提交号、库指纹），贴改前、改后的变化。两样都没有（还原不了、手上也没有副本，像 12-13 的 #418「当前云执行机不可用」），就交离线测试和只读命令，PR 里写明，真数由 Claude 合并前核对时补上。和本单逐项对数，由 Claude 在合并前核对时用同一份数据做。

## 几条总规矩

- **模型不动**：模型的输入怎么算、怎么用、参数，一样都不改。本单只让「离下一场几天」「杯赛进程」本来就该读到的场次读得到。赔率和任何市场信息照旧不进模型。
- **不用截点之后的数据**：轮次是赛程表上开赛前就公布的。本单不让任何比分、结果提前被看到。
- **只存不猜**：接口给什么就存什么原文。认不出的写法照样存，读的时候当「不知道」，不当成常规轮。杯赛轮次的对照表只给现在排不出先后的写法补上位置，已经排得出的一个不改。
- **不多发请求**：补旧只读数据分支里已经存着的原件，0 请求；每天采集的请求一个不加。
- **不新认同一场**：一场比赛的轮次，只存到库里已经记下是同一场的那几行（范围第 2 条）。没有记下的，不按队名、开球时间去猜。

## 现状（数都是 Claude 在乙库上断网量的；12-16 在主干 `5c2d5155` 上重量过，本单的数一个没变，行号以这一版为准）

### 1. 轮次在入库那一步丢了

- API-Football 每场比赛都带 `league.round`，比如 `Regular Season - 12`、`Quarter-finals`、`Promotion Play-offs - Final`。
  `ApiGame`（`api_common.py` 第 25–38 行）没有这一栏，`parse` 建 `ApiGame` 时（`api_football.py` 第 511–525 行）也没带。
- football-data.org 的 `stage`（比如 `REGULAR_SEASON`、`LAST_16`）和 `matchday`（第几轮）在 `_game`（`football_data_org.py` 第 451–477 行）里也丢了。
- 模型读轮次只有一个来源：`read_schedule_rounds`（`known_schedule.py` 第 96–109 行）从 `apif_fixture_index` 的证据里取。
  那张表只收「技术数据对上了的比赛」，乙库 14,005 行（fd 12,344、竞彩 776、fdorg 649、接口 236）。
  **库里 119,363 场接口比赛，只有 236 场读得到轮次。**
- 接口或 football-data.org 的比赛关联到库里已有的竞彩、football-data 比赛时，存的是对方的编号（`apif_ingest.py` 第 734 行、`fdorg_ingest.py` 第 533 行，都是 `match_id = target.match_id`），库里没有 `apif:`／`fdorg:` 那一行。

### 2. 存档原件里有，0 请求就能补

- 数据分支里存着接口补采的原件：乙库同一提交 1,470 个，全部读得开，带轮次的比赛 127,361 场。同一场在两份原件里写法不一样的：0 场。
- 库里记下是同一场的地方有四处：比赛自己那一行；它的 `counterpart_id`；别的行的 `counterpart_id` 指向它；`result_source_links`（乙库 1,226 对：接口→football-data 564、接口→竞彩 203、fdorg→竞彩 282、fdorg→football-data 177）。
- 照范围第 2 条的规则，从原件能存进新表 **119,440 行**：

  | 怎么找到的 | 行数 |
  | --- | --- |
  | 接口比赛自己那一行 | 118,551 |
  | 竞彩比赛的 `counterpart_id` 指向这场接口比赛 | 223 |
  | 接口比赛的 `counterpart_id` 指向的 football-data 比赛 | 123 |
  | `result_source_links` 里配成一对的竞彩、football-data 比赛 | 543 |

  按来源：接口 118,551、竞彩 301、football-data 588（竞彩、football-data 这 889 行都是 2026 年的比赛）。一行对上两场不同的接口比赛：0；一行拿到两种写法：0。
- 库里 119,363 场接口比赛，118,551 场能补上；812 场原件里没有（多半是欧国联：2023 年以后 322 场）。按开球年份：

  | 年份 | 库里接口比赛 | 原件里有轮次 | 原件里没有 |
  | --- | --- | --- | --- |
  | 2023 | 8,998 | 8,994 | 4 |
  | 2024 | 8,848 | 8,690 | 158 |
  | 2025 | 9,288 | 9,260 | 28 |
  | 2026 | 9,176 | 9,052 | 124 |
  | 2027（已排的赛程） | 1,871 | 1,847 | 24 |
  | 2022 年及以前 | 81,182 | 80,708 | 474 |

- `apif_fixture_index` 里那 236 场接口比赛，226 场在原件里有轮次，照样存进新表（范围第 4 条「新表里还没有的」）。新表里的行有 878 行同时在 `apif_fixture_index` 里，写法 878 行都一样。
  读的时候两处合起来，132,567 场比赛读得到轮次（`apif_fixture_index` 14,005 场，新表另外多出 118,562 场）。
- **补不上、本单也不去认的**：按「同一联赛、两队身份都对上、开球差 3 小时以内、只有一个候选」去找，还有 1,742 场库里的 football-data／竞彩比赛像是原件里的某一场，但上面四处都没记。主要是：
  - 日职 975 场（football-data，2021–2026 年）、美职 2021 年 251 场、芬超 175 场、瑞超和挪超 2021 年各 110 场、竞彩日职 2026 年 28 场，其他 93 场；
  - 其中 164 场，接口入库时明确当作「疑似重复」挡下了（`state/audit/apif_suspected_duplicates.csv`：96 场「fd 候选身份不全、主客冲突或存在重复比赛」，68 场「jc 候选身份不全、主客冲突或存在重复比赛」）；
  - 其余的，是接口补采入库时认作 football-data 同一场、却没记下关联的：`apif_ingest.py` 第 733–741 行只给竞彩那一边写 `counterpart_id`，football-data 那一边什么都不记；乙库 9 次补采的摘要里，这样认的累计 3,658 次（同一场补采几次就记几次）。
  - 本单不替它们认同一场。它们的「下一场」和英冠、日职这些本来就没有轮次的 football-data 比赛一样，靠积分表写明「这一季只有常规轮」（`regular_only`：常规轮没踢满前，没写轮次的比赛当常规轮）：T193 新加的季一律填 false，这些季和美职、芬超都由 T196 填 true（T196 范围第 4 条）。合并以后，每天入库时认作同一场的，照范围第 2 条第 1 处存到对方编号下，不会再丢。
- football-data.org 的原件数据分支里没存（Actions 附件只留 90 天），它的旧比赛补不上。
  以后每天采到的比赛，存进库时就把轮次存上；未来的比赛每天都会重采，所以合并后第一班起，未来几天的 football-data.org 比赛就有轮次。

### 3. 读不到轮次的后果（体检两行，乙库）

「下一场」只认能证明是联赛常规轮（或杯赛中间没别的同项比赛）的比赛。没有轮次的联赛比赛证明不了，所以：

| 年份 | 训练边 | 读到「下一场」：改前 | 补上轮次后（本单） | 「杯赛进程·欧战」改前 → 补上轮次 → 加对照表 | 「杯赛进程·国内杯」改前 → 补上轮次 → 加对照表 |
| --- | --- | --- | --- | --- | --- |
| 2023 | 28,824 | 6,343 | 13,239 | 2,527 → 2,735 → 3,021 | 9,240 → 13,225 → 13,272 |
| 2024 | 28,212 | 6,128 | 12,469 | 3,067 → 3,210 → 3,497 | 8,951 → 12,741 → 12,935 |
| 2025 | 29,228 | 6,177 | 12,748 | 3,328 → 3,504 → 3,758 | 9,411 → 13,567 → 13,572 |
| 2026 | 25,574 | 5,895 | 12,007 | 3,227 → 3,385 → 3,555 | 6,522 → 9,271 → 9,476 |

- 「下一场」改前、改后都是体检命令的输出（改后用附 3 的补丁）。训练比赛 138,079 场。对照表（范围第 6 条）不碰「下一场」，只动「杯赛进程」。
- 「积分形势」本单不变（0／1,540／3,376／3,106），它要等 T193 把赛季认对、积分表补齐。
- 每个联赛读到「下一场」的边，改前、改后有没有变少：一个联赛都没有变少。
- 变化最大的联赛（2023 年起四年合计，读到「下一场」的边，改前 → 补上轮次后）：
  英甲 779 → 3,848，荷乙 13 → 2,308，德丙 35 → 2,245，日乙 192 → 2,299，沙职 5 → 1,743，葡甲 101 → 1,679，韩职K2 96 → 1,611，德乙 90 → 1,544，中超 46 → 1,471，瑞典超甲 70 → 1,458，俄超 0 → 1,325，挪甲 263 → 1,510，韩职 211 → 1,334，澳超 29 → 921。
  英冠（179 → 179）、法乙（0 → 0）、巴甲（317 → 317）、瑞超（948 → 954）、挪超（862 → 869）、美职（1,782 → 1,806）几乎不变，日职只多 292（392 → 684，共 2,844 边）：它们的比赛大多来自 football-data.co.uk，那里本来就没有轮次，要靠积分表写明「这一季只有常规轮」（`regular_only`）：T193 新加的季一律填 false，这些季由 T196 改成 true（T196 范围第 4 条）。
- 12-10 那一批 36 个目标边（欧罗巴、欧协联、澳超的比赛），改前 13 个读到「下一场」；补上轮次后 16 个，多出的是澳超的阿德莱德、珀斯、墨尔本城（下一场是接口的澳超比赛）。剩下 20 个逐边查过：
  - 4 个（本菲卡、霍芬海姆、勒沃库森、弗赖堡）的下一场是 football-data.org 的葡超、德甲比赛，轮次在入库时丢了；德甲在积分表里写的是「可能有附加赛」（`regular_only` 为 false），没轮次就不认。本单合并后，每天重采的 football-data.org 比赛会带上轮次，这 4 个要等合并后的正式运行才看得到（见验收第 3 条）。
  - 14 个的国内联赛还没采（亚拉腊、克里特、索菲亚列夫斯基、萨迪纳摩、萨尔茨堡、布斯巴达、比亚韦、安德莱、格风暴、帕纳辛纳、圣吉联合、贝西克塔、比尔森、圣图尔登），8 天内库里没有它们的比赛，归 T197；其中帕纳辛纳、圣图尔登还没有接口身份（队名待所有者批）。
  - 1 个（托林斯）的国内联赛葡甲采了，12-14 有一场葡甲比赛，但记在同一个接口编号（4799）的另一个身份下。T186 把同一编号的身份并成一个以后读得到；葡甲只补采、不每天采，比分停在 11 月上旬，归 T194。
  - 1 个（麦克阿瑟）的下一场在 10 天后，超出「8 天内」的窗口，本来就该是空。

### 4. 杯赛有一批轮次文字排不出先后

- 「杯赛进程」判一支队在一项杯赛里是不是已出局，靠 `_round_order`（`known_schedule.py` 第 116–122 行）给轮次排先后：
  - 小组／联赛阶段第 N 轮排 50＋N；`Round N`、`3rd Round` 排 N；`Play-offs` 100，十六强 203，八强 204，四强 205，决赛 206；
  - 其他写法一律「排不出」，这时程序当「不知道」（第 386–388 行）。
- 补上轮次以后（上面第 3 条），训练边（2023 年起）里「这项杯赛最后一场的轮次排不出先后」的：
  - 欧战 1,713 次、10 种写法：欧协联、欧罗巴的 `3rd Qualifying Round`（329、310 次）、`2nd Qualifying Round`（274、194 次），`Knockout Round Play-offs`（欧罗巴 197、欧冠 97、欧协联 75 次），欧协联的 `Playoff round` 127 次，等等；
  - 国内杯 1,045 次、28 种写法：英格兰足总杯 `1/128-finals` 368 次、`3rd Round Replays` 166 次，英锦标赛 `Northern - 3` 115 次，等等。
- 加上附 4 的对照表以后：
  - 这两类一次不剩；
  - 变的都是「不知道 → 已出局」：欧战 997 边、国内杯 451 边（上面第 3 条表里最后一步就是这个）；
  - 用库里的真实赛程核对（这支队同一项、同一季后来还踢不踢，附 5）：**判错 0**。
- 对照表第一版把 `Knockout Round Play-offs` 排在 100（和现有的 `Play-offs` 一样），核对出判错 36 边：
  - 欧罗巴小组赛第 6 轮 12 边、欧冠联赛阶段第 8 轮 8 边、欧协联小组赛第 6 轮 7 边、欧罗巴联赛阶段第 8 轮 6 边、欧协联联赛阶段第 6 轮 3 边；
  - 全是小组赛或联赛阶段踢完、直接进十六强的球队，在别的队踢附加赛那几天被当成出局了；
  - 例：阿森纳，欧罗巴 2022/23 小组第一，2023 年 2 月附加赛期间被判出局，其实 3 月 9 日踢十六强；利物浦，欧冠 2024/25 联赛阶段前八，2025 年 2 月被判出局，其实 3 月 5 日踢十六强。
  - 原因：第 389–397 行「最后一场在小组／联赛阶段（50–99），后面那一轮排在 100 以前，不算出局」那一段，管不到排 100 的附加赛。
  - 改排 99（落在这一段里，排在联赛阶段之后、十六强之前）以后为 0。代价是 29 边本来判对的出局（小组、联赛阶段就被淘汰的球队），在附加赛那几天变回「不知道」，十六强一开踢照样判出局。
  - `Playoff round`（欧协联正赛之前那一轮）排 100：判错 0。

## 范围

1. **采回来就存**（两个值）：
   - `ApiGame` 最后加两栏，默认都是空：
     - `round_label`：轮次文字。接口存 `league.round` 原文（去掉首尾空白）；football-data.org 存 `stage` 原值（比如 `REGULAR_SEASON`、`LAST_16`）。
     - `matchday`：第几轮的数字。football-data.org 存 `matchday`；接口没有这一项，记空。
   - 这一步不改写，原样存。
   - 两个 `parse` 遇到这两栏缺失或类型不对时，照样出这场比赛，轮次记空。不许因为轮次让整场或整批失败。
2. **存进库**：新表 `match_rounds`，一场比赛在一行里、按来源各存一条：
   - 栏目：
     - `match_id`（对 `matches`）和 `provider`（`apif`／`fdorg`）合起来是主键；
     - `provider_match_id`（`apif:<编号>`／`fdorg:<编号>`）、`round_label`、`matchday`；
     - `via`：怎么找到这一行的（`own_row`／`import_target`／`counterpart`／`points_here`／`result_link`，见下）；
     - `captured_utc`：这个值第一次采到的时刻；
     - `origin_sha256`：来自哪份原件。
   - 一场比赛存到哪几行，每天入库和补旧用同一个函数。存到库里已经记下是同一场的每一行，按这个次序找：
     1. 入库这一步定下的那一行：自己那一行（`own_row`），或者关联到的已有比赛（`import_target`，就是 `apif_ingest.py` 第 734 行、`fdorg_ingest.py` 第 533 行的 `match_id = target.match_id`）。补旧没有这一步，补旧时自己那一行在库里就算 `own_row`。
     2. 这场比赛自己那一行的 `counterpart_id` 指向的行（`counterpart`）。
     3. `counterpart_id` 指向这场比赛编号的行（`points_here`）。
     4. `result_source_links` 里和这场比赛编号配成一对的行，两个方向都查（`result_link`）。
   - 只存 `matches` 里有的行。上面四处都没记的，不存（「几条总规矩」最后一条）。
   - 同一行、同一来源只存一个比赛编号：已经存了别的编号，不覆盖，在审计里记一行（原因写「同一行两个编号」）。
   - 同一场再采一次、值没变：不重写（`captured_utc` 不动）。值变了：存新值，在审计里记一行（比赛、来源编号、旧值、新值、时刻、原件）。
   - 审计文件名照数据分支的白名单（`cloud_feeds.py` 第 120–127 行 `STATE_FILE` 里的 `audit/(?:jc|fd|fdorg|apif|sfc|stats|injuries)_[a-z_]+\.csv`）：
     - `state/audit/apif_round_changes.csv`
     - `state/audit/fdorg_round_changes.csv`
   - `import_apif_games`、`import_fdorg_games` 的每一处调用（见上面「各处调用」）都存。比赛进不进库、关联到哪一场的规矩，一条不改。
3. **跟着数据分支走**（照 `result_source_links` 的做法）：
   - 新表导出成 `state/match_rounds.jsonl`：
     - `export_feeds` 里加一个导出（照第 437 行 `export_result_links`）；
     - 清单里加一块（照第 556–557 行）；
     - `archive_info` 的白名单（第 573–581 行那个集合）加这个文件；
     - `restore_feeds` 里加一个还原（照第 729 行 `restore_result_links`），带行数和哈希校验；
     - 第 745–773 行那张「快照里没有就删」的清单，加上这个文件和本单的三个审计文件。
   - 不放进 `TABLES`（第 62 行）。旧存档没有这个文件时照常还原，表为空，不报错。
   - 三个审计文件（范围第 2 条两个、第 4 条一个）名字都符合 `STATE_FILE`，照现有的规矩存档时带走（第 499–512 行）、还原时放回（第 791–795 行）。
4. **旧比赛从存档原件补上（0 请求）**：
   - 新命令（`README.md` 快速开始补一行用法）：
     - 读数据分支里已存的接口补采原件（`state/catalogue/*/backfill/api-football/*/fixtures_*.json`）；
     - 照范围第 2 条第 2–4 处的规则存进新表。
   - 只补**新表里还没有的**行。`apif_fixture_index` 里已经有轮次的照样补：那 236 场接口比赛里有 226 场在原件里有轮次。新表里已有的不改。
   - 同一场在几份原件里写法不一样：不补，记进审计。读不开的原件：跳过，记进审计。
   - 每读完一份原件，在 `state/audit/apif_round_sources.csv` 记一行：路径、SHA256、读到几场、存了几行、跳过几场和原因、时刻。下次只读这里没记过的（路径加 SHA256）。
   - 自动入口：
     - 挂在 `cloud_feeds.py` `main()` 里存档（第 1691 行 `export_feeds`）之前，第 1687 行那段检查之前；
     - 这一处是 `cloud_feeds.py` 各个子命令共用的存档出口，每天采集经过这里；补技术数据那条路自己存档（`stats_batch.py` 第 1275 行调 `export_feeds`），不经过这里，原件补读等下一次每天采集时做（入库时存轮次那一条不受影响，见上面第 2 条）；
     - 没有新原件时不读文件、不写库；
     - 不加 workflow 的步骤。
   - 第一次补完的用时写在 PR 上（乙库那一份是 1,470 个原件）。
5. **模型读到**：
   - `read_schedule_rounds` 先读 `apif_fixture_index` 证据里的轮次（照旧），再读新表：先读 `apif` 那一条，后读 `fdorg` 那一条（先转写）。
   - 同一场前面已经有了，就不再取；后面那条写法不一样的，记一条警告。
   - football-data.org 的值转成接口的写法，用代码里一张固定的对照表：
     - `REGULAR_SEASON` 带轮次 N → `Regular Season - N`；没有 N → 原样（当「不知道」）；
     - `LEAGUE_STAGE` 带 N → `League Stage - N`，没有 N → `League Stage`；
     - `GROUP_STAGE` 带 N → `Group Stage - N`，没有 N → `Group Stage`（带号的写法 `known_schedule._PHASE_ROUND` 认得，排 50＋N）；
     - `PLAYOFFS` → `Knockout Round Play-offs`（联赛里 `league_round` 认作赛后阶段；欧冠照范围第 6 条排 99）；
     - `LAST_64` → `Round of 64`，`LAST_32` → `Round of 32`，`LAST_16` → `Round of 16`，`QUARTER_FINALS` → `Quarter-finals`，`SEMI_FINALS` → `Semi-finals`，`THIRD_PLACE` → `3rd Place Final`，`FINAL` → `Final`；
     - 对照表外的值原样返回，读的时候当「不知道」：比如 `PLAYOFF_ROUND_1`、`QUALIFICATION_ROUND_1` 这些我们采的赛事里没见过的，不去猜它是哪一轮。
   - 我们采的 football-data.org 赛事（`football_data_org.py` 第 25–36 行 `LEAGUE_CODES`）：英超、英冠、西甲、意甲、德甲、法甲、荷甲、葡超、巴甲、欧冠。
   - 返回的样子（比赛编号 → 轮次文字）不变，四处调用都不用改。
6. **杯赛轮次排先后**（`known_schedule._round_order`，第 116–122 行）：
   - 现在排不出先后的写法，照附 4 的固定对照表补上位置。现有的三条规则（`_PHASE_ROUND`、`_NUMBERED_ROUND`、`_KNOCKOUT`）照旧先查，已经排得出的一个不改。
   - 对照表写死在代码里，表外的写法照旧当「不知道」。
   - `Knockout Round Play-offs` 排 99：在小组／联赛阶段（51–58）之后、十六强（203）之前，正好落在第 389–397 行「不算出局」那一段里（现状第 4 条）。
   - 末尾带 ` Replay`／` Replays`（重赛）的，按去掉它以后的写法排。
   - 分区小组 `North - N`、`Southern - N`、`Group North - N` 这一类，排 50＋N（和 `_PHASE_ROUND` 一样）。
7. **文档**：
   - `docs/ARCHITECTURE.md`「数据模型」：加这张表、三个审计文件、补旧命令和自动入口；
   - `docs/DATA_SOURCES.md`：写清两个接口的轮次字段、我们存什么、football-data.org 旧比赛补不上的原因；
   - `README.md`：新命令一行。

## 不做

- 不改「离下一场几天」「积分形势」「杯赛进程」怎么算，也不改模型怎么用它们、参数（T157、T164 定的）。范围第 6 条只给排不出先后的轮次文字补上位置。
- 不新认同一场：不按队名、开球时间去猜；入库、关联的规矩一条不改（关联的事归 T186、T199、T200）。
- 不改赛季规则、不加积分表、不改「赛后阶段」的认法（都是 T193）。分段、分区联赛（美职、澳超、韩职、韩职K2、丹超、芬超）的积分形势是 T196。
- 不并球队身份（T186、第 8-2 步队名对照）；不补没采的国内联赛（T197）；不刷新只补采的赛事停住的比分（T194）。
- 不发请求；每天采集请求的范围和次数不变。football-data.org 的旧比赛不为补轮次去重采。
- 不加 workflow 的步骤。
- 改期比赛的「下一场」用的是库里最后定下的开球时间，不是截点那一刻的赛程。T157 起就这样，本单不改，已记进任务表。

## 验收标准

1. **测试（Codex，只用 `data/fixtures/` 的离线样本）**：
   - 采回来：接口原件里的 `league.round`、football-data.org 的 `stage`／`matchday` 进了 `ApiGame`。两栏缺失或类型不对时，比赛照常进库，轮次为空。
   - 存进库：
     - 自己那一行；入库时关联到的竞彩、football-data 比赛（接口、football-data.org 各一例）；
     - `counterpart_id` 两个方向；`result_source_links` 两个方向；
     - 只是队名、开球时间像、库里没记下关联的比赛：不存；
     - 同一场再采一次、值不变：表不变；值变了：存新值并记一行变更；同一行同一来源来了另一个编号：不覆盖，记一行。
   - 跟数据分支走：
     - 导出 → 还原：行数、内容逐行相同；`archive_info` 认这个文件；
     - 旧存档（没有这个文件）照常还原，表为空；
     - 三个审计文件存档时带走、还原时放回。
   - 补旧命令：
     - 用裁剪过的原件样本，补上的行数对，四种找法各有一例；
     - 跑第二遍什么都不变，也不读文件；
     - 同一场两份原件写法不同：不补、记下来；读不开的原件：跳过、记下来；
     - `apif_fixture_index` 里已有、新表里没有的：补上；
     - 自动入口在存档之前跑；没有新原件时不读文件；
     - 测试里没有任何网络调用。
   - `read_schedule_rounds`：
     - 先 `apif_fixture_index`，再接口，再 football-data.org；后面写法不同的记警告；
     - football-data.org 对照表每一项都转对，`LEAGUE_STAGE`、`GROUP_STAGE` 带号、不带号各一例，对照表外原样；
     - 返回的样子不变。
   - `_round_order`：
     - 附 4 对照表每一项排对，重赛、分区小组各一例，表外的写法还是「不知道」；
     - 现有的写法一个不变（至少：`Group A - 3`、`League Stage - 8`、`Round 3`、`3rd Round`、`Play-offs`、`Round of 16`、`Quarter-finals`、`Semi-finals`、`Final`）；
     - 一支队最后一场是 `League Stage - 8`：别的队后来踢 `Knockout Round Play-offs`，不算它出局；别的队后来踢 `Round of 16`，算它出局。
   - `pytest -q`、`ruff check src tests` 全绿。
2. **合并前核对（Claude，乙库，断网，同一条命令）**——该变的：
   - 补旧命令跑完，新表 **119,440 行**：自己那一行 118,551、竞彩指向接口 223、接口指向 football-data 123、`result_source_links` 543；按来源接口 118,551、竞彩 301、football-data 588；
   - 一行两个编号 **0**，原件写法冲突 **0**，读不开 **0**；库里接口比赛没轮次 **812**；
   - 跑第二遍：不读文件、表不变；
   - 体检「下一场」逐年 **13,239／12,469／12,748／12,007**（2023–2026），12-10 那一批 36 边里 **16**；
   - 「杯赛进程」逐年和「现状」第 3 条表里最后一步相同；真实赛程核对，判错的「已出局」**0**；
   - 有差的逐条说得清。

   不许变的：
   - 训练比赛 138,079 场，训练边逐年 28,824／28,212／29,228／25,574；
   - 「积分形势」逐年 0／1,540／3,376／3,106；
   - 体检其他各行（阵容、伤停、技术数据、身份、红线检查）逐项不变；
   - `matches`、`results`、`odds` 等原有表逐行不变；
   - 正式模型（t148）在乙库上给 12-10 那一批的预测逐场逐格不变（它不读轮次）。
3. **合并后验收（Claude，用正式运行）**：合并后第一班正式运行：
   - 整班成功，每场有预测，正式模型和版本不变；
   - 数据分支里有 `state/match_rounds.jsonl`，行数不少于 119,440，加上当天新采的；`state/audit/apif_round_sources.csv` 记了数据分支里全部接口补采原件；
   - 当天采到的 football-data.org 比赛都有轮次（自己那一行，或关联到的竞彩、football-data 比赛那一行）；
   - 下一班不再重读原件（`apif_round_sources.csv` 只多当天新存的原件）；
   - 用合并后的库跑体检，「下一场」逐年不少于第 2 条的数；
   - 当班目标里，下一场是已存轮次的联赛比赛的边，都读到「下一场」（逐场列出读不到的和原因；现状第 3 条那 4 个 football-data.org 的要在这里看到）。

## 和别的单子的关系

- 两个共用文件的先后，照「怎么交」那张表：`cloud_feeds.py` 本单排在 #418（T186，12-14 已合并）之后，T191-2、T197-1、#388（T170）在本单之后。
- T200（#426）改 `fdorg_ingest.py` 的 `_link_target()`，12-15 已合并；本单改同一个文件的 `import_fdorg_games`，在合并了它的主干上做。
- T193（赛季认对、积分表补齐）可以同时做，程序文件不重。两张都合并后，「积分形势」的数见 T193；现状第 2 条那批没记下关联的 football-data 比赛，「下一场」靠 T196（T193 新加的季一律填 false，T196 范围第 4 条把它们改成 true）。
- T194（#431，只补采的赛事，当季比分每天刷新）：不改本单的文件，12-14 已合并。它存下的原件和手动回填的原件同一个格式、同一个目录，本单的补旧命令照样从原件补上轮次。
- T196（分段、分区联赛的积分形势）也改 `known_schedule.py`，排在 T193 和本单之后。
- T197-1 改 `cloud_feeds.py`，排在本单之后；T197-2 补没采的国内联赛，进库时照本单存轮次。
- 新模型最后一次回放（T164-4）要等本单和 T193、T196 都合并后再跑。

## 附：Claude 量数用的断网脚本

都在断网、库只读下跑（`unshare -rn`，库目录只读挂载）。程序是本地合起来的 `09fdf250`（见「数法」）。

1. 从存档原件取轮次（乙库那一提交的 1,470 个原件，127,361 场带轮次，写法冲突 0）：

   ```python
   labels, origin, conflict = {}, {}, set()
   for path in sorted(glob.glob(os.path.join(arc, "state/catalogue/*/backfill/api-football/*/fixtures_*.json"))):
       data = open(path, "rb").read()
       for item in json.loads(data).get("response") or ():
           fid = (item.get("fixture") or {}).get("id")
           lab = (item.get("league") or {}).get("round")
           if fid is None or not isinstance(lab, str) or not lab.strip():
               continue
           if labels.setdefault(str(fid), lab.strip()) != lab.strip():
               conflict.add(str(fid))
           origin.setdefault(str(fid), hashlib.sha256(data).hexdigest())
   ```

2. 一场接口比赛存到哪几行（范围第 2 条第 2–4 处；乙库 119,440 行）：

   ```python
   rows = {m: (source, counterpart) for m, source, counterpart in db.execute(
       "select match_id, source, counterpart_id from matches")}
   points_here = defaultdict(set)          # counterpart_id -> 指向它的行
   for m, (source, counterpart) in rows.items():
       if counterpart:
           points_here[counterpart].add(m)
   links = defaultdict(set)                # result_source_links，两个方向
   for a, b in db.execute("select provider_match_id, counterpart_id from result_source_links"):
       links[a].add(b); links[b].add(a)
   table = defaultdict(dict)               # match_id -> 接口编号 -> (轮次, 怎么找到的)
   for fid, lab in labels.items():
       if fid in conflict:
           continue
       key, found = f"apif:{fid}", []
       if key in rows:
           found.append((key, "own_row"))
           if rows[key][1] in rows:
               found.append((rows[key][1], "counterpart"))
       found += [(m, "points_here") for m in points_here[key]]
       found += [(m, "result_link") for m in links[key] if m in rows]
       for m, via in found:
           table[m].setdefault(fid, (lab, via))
   two = [m for m, v in table.items() if len(v) > 1]     # 乙库 0
   ```

3. 体检命令「改后」那一遍：只把第 2 步的轮次补进 `read_schedule_rounds` 的返回值（已有的不改），其余照原样跑 `python -m zucai.predict.goal_pricing.health_check`：

   ```python
   original_rounds = known_schedule.read_schedule_rounds

   def read_schedule_rounds(session):
       rounds = dict(original_rounds(session))           # apif_fixture_index 的在前
       for match_id, found in table.items():
           (label, via), = found.values()
           rounds.setdefault(match_id, label)
       return rounds

   known_schedule.read_schedule_rounds = read_schedule_rounds
   ```

4. 杯赛轮次对照表（范围第 6 条；只在现有规则排不出时才查）：

   ```python
   TABLE = {
       "extra preliminary round": -7,
       "preliminary round": -6,
       "1st preliminary round": -6,
       "2nd preliminary round": -5,
       "1st round qualifying": -4,
       "2nd round qualifying": -3,
       "3rd round qualifying": -2,
       "4th round qualifying": -1,
       "1st qualifying round": 11,
       "2nd qualifying round": 12,
       "3rd qualifying round": 13,
       "playoff round": 100,
       "knockout round play-offs": 99,
       "1/256-finals": 198,
       "1/128-finals": 199,
       "32nd finals": 201,
       "32th finals": 201,
       "16th finals": 202,
       "8th finals": 203,
   }
   SECTION_GROUP = re.compile(r"(?:group )?(?:north|south)(?:ern)?\s*-\s*(\d+)")
   REPLAY = re.compile(r"\s+replays?$")

   def round_order(label):
       rank = _round_order(label)                        # 现有的三条规则先查
       if rank is not None or not isinstance(label, str):
           return rank
       base = REPLAY.sub("", label.strip().lower())
       if base in TABLE:
           return TABLE[base]
       if group := SECTION_GROUP.fullmatch(base):
           return 50 + int(group.group(1))
       return _round_order(base) if base != label.strip().lower() else None
   ```

   排序只要在同一项杯赛、同一季里前后对就行：英格兰足总杯的资格赛（−7 到 −1）排在正赛第 1 轮之前；欧战的资格赛（11–13）排在小组／联赛阶段（51–58）之前；`1/128-finals` 这一类按场数排在 `Round of 64`（201）前后。

5. 「杯赛进程」逐边数，和真实赛程核对（同一版程序、同一个截点 2026-12-10T12:14:18Z、同一批训练比赛 138,079 场；改后用第 2 步的轮次）：

   ```python
   rows = t164_context.full_history(corpus, CUTOFF, neutral_venues=NeutralVenues.read())
   schedule = MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True)
   cups = CupResultHistory(rows, schedule)
   for row in rows:
       if row["kickoff_utc"].year < 2023:
           continue
       for side in ("home", "away"):
           cup = cups.context(row, side, row["kickoff_utc"])
           europe += cup["europe"] is not None
           domestic += cup["domestic_cup"] is not None
   ```

   核对：同样的边，换上第 4 步的 `round_order` 再算一遍。凡是从「不知道」变成「已出局」的，查库里 `matches`（不算取消、腰斩的）：这支队在同一项杯赛、同一季，开球比这一边晚的还有没有比赛。有，就是判错。

## 补充（2026-12-16，Claude 合并前核对 #445 `0a5a463c` 之后）

和前文不一致的地方，以本节为准。Codex 等本节合并后，在 #445 上一次改完、重新交审；Claude 只重做本节验收写的那几项，其余各项这次已核过（[#445 评论 7768520945](https://github.com/qw5563680/FOOTBALL/pull/445#issuecomment-7768520945)），不重做。

### 为什么补

- 所有者 2026-12-16 19:26 前后（北京时间）在 Claude 窗口的原话：「补。修的时候只改新赛制欧战（联赛阶段后面那一轮附加赛）的判法，国内杯、老赛制欧联杯的「三十二强」照旧；改完照附 5 再核一遍，判错要 0，也写清有没有本来判对的变成「不知道」。」
- Claude 合并前核对 #445 时，把附 5 的真实赛程核对放宽到**改后判「已出局」的每一边**（不只核「加对照表」那一步变出来的），查出欧战判错 **16 边**，一个原因：
  - 欧战新赛制（联赛阶段前 8 名直接进十六强，第 9–24 名先踢一轮附加赛）的这一轮附加赛，接口 2024/25 赛季写 `Knockout Round Play-offs`，**2025/26 赛季起写 `Round of 32`**。
  - `Round of 32` 排 202，不在「最后一场在小组／联赛阶段、后面那一轮排在 100 以前，不算出局」那一段里（#445 的 `known_schedule.py` 第 470–478 行）。直接进十六强的球队，在别的队踢附加赛那几天就被判成「已出局」，直到十六强开踢。
- 这是本单写漏的，不在 Codex：
  - 现状第 4 条、验收第 2 条的「判错 0」只核了「加对照表」这一步（「不知道 → 已出局」的 997＋451 边），那一步确实是 0；
  - 补轮次这一步带出来的「已出局」、主干本来就判的「已出局」，写单时没有核；
  - Codex 照「不做」第 1 条没动「出局」的判法，并在 #445 的说明里自己报了其中 11 边。
- 每天的正式模型（t148）不读「杯赛进程」，不受影响。新模型读，照「全部修完再上线」在 #445 里一起修。

### 改前的数

- **数据、程序**：乙库（数据提交 `41f9868f9b3f451e28654355305b1a5ae72544dc`，库指纹 `f873ba01c889`，截点 2026-12-10T12:14:18Z）的副本，用 #445 的补旧命令补上轮次（119,440 行）；程序是 #445 的 `0a5a463c`；断网、库只读。
- **数法**：附 5 的脚本（逐边调 `CupResultHistory.context`，2023 年起的训练边），核对范围放宽到「改后判『已出局』的每一边」：这支队在同一项杯赛、同一季，开球比这一边晚的还有没有比赛（不算取消、腰斩的），有就是判错。体检命令（T185）不数「杯赛进程」，这组数不出自体检命令。
- **拿不拿得到**：Codex 在 #445 里已照同一个数据提交还原出库、数出同一组数（库指纹和乙库不同，数相同），可以照同一办法量；绝对数对不上时照「体检的数跟着任务单走」写明用的是哪一份。

欧战判「已出局」的边（2023 年起，合计 2,111）：

| 这一边的「已出局」是哪一步判出来的 | 边数 | 核对：对 | 核对：错 |
| --- | ---: | ---: | ---: |
| 主干（`b435017b`）本来就判出局 | 433 | 428 | **5** |
| 补上轮次以后新判出局 | 681 | 670 | **11** |
| 加对照表以后新判出局（本单原来只核了这一步） | 997 | 997 | 0 |
| 合计 | 2,111 | 2,095 | **16** |

判错的 16 边（开球都在 2026-02-20 到 02-22，最后一场都是联赛阶段最后一轮，后来都踢了十六强）：

| 赛事（2025/26） | 边数 | 球队 | 哪一步带出来的 |
| --- | ---: | --- | --- |
| 欧冠 | 5 | 拜仁、切尔西、里斯本竞技、曼城、巴萨 | 主干本来就错（这几场的轮次主干已经读得到） |
| 欧罗巴 | 8 | 维拉、贝蒂斯、布拉加、弗赖堡、里昂、罗马、波尔图、接口队号 397 的临时身份 | 补轮次带出来 |
| 欧协联 | 3 | 美因茨、巴列卡诺、斯特拉斯堡 | 补轮次带出来 |

国内杯判「已出局」15,131 边（补轮次 14,680、加对照表 451），核对脚本标出 2 边，人工核过都是判对的，不算判错：

- 两边都是挪威杯的同一支球队（接口队号 330 的临时身份）：2025-04-13 在一届挪威杯里 2:3 出局（`apif:1367210`，原件写的赛季是 2025）；同年 8 月起踢的是下一届（原件写的赛季是 2026）。
- 程序按开球年份给挪威杯分季，把同一个自然年里的两届算成了一季，核对脚本跟着程序的分季，所以标了出来。这件事不归本单（「不做」），已记进任务表另查。

### 补充的范围

**补 1. 新赛制欧战：联赛阶段之后、别的队踢的 `Round of 32`，当附加赛看，不算出局。**

只改 `CupResultHistory._status`（#445 的 `known_schedule.py` 第 460–479 行）里「别的队后来踢了更靠后的轮次，就算这支队出局」那一处比较。三个条件同时满足时，把别的队那一场当成排在 99 的附加赛来比（和 `Knockout Round Play-offs` 一样，落在「不算出局」那一段里）：

1. 赛事是欧战（代码里现成的 `_UEFA`）；
2. 这支队在这项赛事、这一季，截点前已知的最后一场，轮次是新赛制联赛阶段的写法：`League Stage - N`、`League Phase - N`（`_PHASE_ROUND` 里 `league (stage|phase)` 那一支；不分大小写）；
3. 别的队后来踢的那一场，轮次排在 202（`Round of 32`、`Last 32`）。

照所有者的话，别的一律照旧：

- 最后一场是老赛制小组赛（`Group A - 6`、`Group Stage - 6` 这一类）的，后面别的队踢 `Round of 32`，**照旧算出局**（欧罗巴 2020/21 以前那种真的三十二强：小组前两名都要踢，没踢的就是出局了）。
- 国内杯（`cup`）的 `Round of 32` 照旧，一处不改。
- `_round_order` 的返回值一个不改：`Round of 32` 还是排 202，`Knockout Round Play-offs` 还是 99，附 4 的对照表不动。
- 别的队后来踢十六强（203）及以后的，照旧算这支队出局。附加赛里输掉的球队（最后一场就是 `Round of 32`），十六强开踢后照旧判出局。
- 不按年份、赛季写死：按「最后一场是联赛阶段的写法」认新赛制。新赛制里联赛阶段之后没有真的三十二强，这个写法只可能是附加赛。
- 「不做」第 1 条（不改「杯赛进程」怎么算）只为这一处开例外，是所有者 12-16 定的；别处照旧不改。
- 只改这一个程序文件和它的测试（`tests/test_t192_round_labels.py`）。`docs/ARCHITECTURE.md` 里写到轮次排先后的那一段，补一句这条认法。

### 补充的验收

1. **测试（Codex，离线样本）**，在验收第 1 条 `_round_order` 那一段之外再加：
   - 欧战，一支队最后一场 `League Stage - 8`：别的队后来踢 `Round of 32`，不算它出局（结果是「不知道」）；别的队再后来踢 `Round of 16`，算它出局。`League Phase - 8`、欧协联的 `League Stage - 6` 各一例。
   - 欧战，一支队最后一场 `Group A - 6`：别的队后来踢 `Round of 32`，照旧算它出局。
   - 欧战，一支队最后一场 `Round of 32`（附加赛输了）：别的队后来踢 `Round of 16`，算它出局。
   - 国内杯，一支队最后一场排在 `Round of 32` 之前（比如 `Round of 64`）：别的队后来踢 `Round of 32`，照旧算它出局。
   - `_round_order("Round of 32")` 还是 202，`_round_order("Knockout Round Play-offs")` 还是 99。
   - `pytest -q`、`ruff check src tests` 全绿。
2. **交审（Codex）**：照上面「改前的数」的数法，把改前、改后各贴一遍（欧战逐年、判「已出局」的每一边的核对结果、变了的边）。
3. **合并前核对（Claude，乙库，断网，同一条命令）**。Claude 写本节时在 `0a5a463c` 上试打了同样的改动（附 6），量到的数如下，Codex 改完以后应当逐项相同：

   该变的：
   - 欧战判错的「已出局」**16 → 0**；
   - 变了的边一共 **53**，全部是欧战「已出局 → 不知道」，全部在 2026 年：
     - 16 边是上表判错的，改对了；
     - **37 边是本来判对的，变成了「不知道」**（所有者要写清的那一项）：12 支在联赛阶段就被淘汰的球队（比利亚雷亚尔、毕尔巴鄂、马赛、法兰克福、埃因霍温、阿贾克斯、前进之鹰、乌德勒支、那不勒斯、尼斯、费耶诺德、哥本哈根），开球在 2026-02-18 到 03-08 之间的比赛。那几天光看赛程分不出「直接晋级在歇着」和「已经淘汰」，程序照实当「不知道」；十六强一开踢（2026-03-10 起）照旧判出局。37 边里 25 边主干本来就判出局，12 边是补轮次以后才判的。和现状第 4 条把 `Knockout Round Play-offs` 排 99 时那 29 边是同一种代价。
   - 「杯赛进程」欧战逐年（2023–2026）：3,021／3,497／3,758／3,555 → 3,021／3,497／3,758／**3,502**；其中「已出局」493／546／522／550 → 493／546／522／**497**，「还在踢」2,528／2,951／3,236／3,005 不变。

   不许变的：
   - 2023、2024、2025 三年的欧战每一边；国内杯每一边（逐年 13,272／12,935／13,572／9,476，判「已出局」15,131 边，核对脚本标出的还是挪威杯那 2 边）；
   - 「加对照表」这一步的判错还是 0；
   - 验收第 2 条的其余各数：新表 119,440 行和四种找法、第二遍不读文件、「下一场」逐年 13,239／12,469／12,748／12,007 和 12-10 那一批 16 边、「积分形势」逐年、训练比赛和训练边；
   - 体检命令的输出和 `0a5a463c` 那一遍逐项相同（体检不数「杯赛进程」）；
   - 正式模型（t148）12-10 那一批的预测逐场逐格不变。

   Claude 只重做上面「该变的」和「杯赛进程」那几项，再跑一遍体检对比和 t148 预测对比。新提交除了 `known_schedule.py`、测试和文档还改了别的文件的，改到哪一块就重做哪一块。
4. **合并后验收**：照验收第 3 条，不加项。

### 补充的「不做」

- 不改 `_round_order`、附 4 的对照表；不改国内杯和老赛制欧战的判法。
- 不去分辨附加赛那几天「直接晋级」和「已经淘汰」的球队（那要读积分榜名次，不在本单）；那 37 边照实是「不知道」。
- 不改挪威杯按开球年份分季的规则（任务表另查）。
- 不改模型怎么用「杯赛进程」、参数。

### 附 6：Claude 试算用的改动（只为说明量数的办法，Codex 照「补充的范围」自己写）

```python
        league_phase = league in _UEFA and (last.round_name or "").strip().lower().startswith(
            "league "
        )
        for other in self._known((league, season), at):
            stage = _round_order(other.round_name)
            if league_phase and stage == 202:
                stage = 99
            if (
                last.kickoff < other.kickoff
                and stage is not None
                and latest_round < stage
                and not (50 <= latest_round < stage < 100)
            ):
                return 0
```
