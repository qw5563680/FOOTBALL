# T284 八处小毛病：报告的词、开奖对照、名单检查、改期记录、月战绩、测试串味

## 来源

- 小毛病清单 C30、C51（后一半）、A2（T74 第 2、3 条）、C115、C161；上线前要做完的第 21 件（手工补进积分表的主客）；埋点「手动开启检查碰到竞彩的比赛会卡住」（T220 留下的）；审查窗口看 #600 时提的三处（评论 8224483991）。都是「上线前修」或者顺手的小处，一张做完。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

## 大白话

1. **旧模型顶班那天，两份报告给同一场写了两个词。** 日报写「正式预测」，十四场报告写「可用（旧规，考核中）」或者「P2 实验」。改成照日报的写。
2. **500 网有两期把销售额写成 0，我们记成「不一致」。** 其实是它没填。单列一栏，不算不一致。
3. **手工补进积分表的比赛，主客写反了没人会发现。** 加一道检查，体检报告里写「主客可能写反」。
4. **已经关联的球队改了名、旧名没留下，整个数据导出会停在一句看不出是谁的话上。** 报错写明是哪一条、哪个名字，补测试守着「改名要留旧名」。
5. **手动的「开启检查」碰到竞彩卖过的比赛会说对不上。** 同一场的比分只记在竞彩那一行，另一行还是未赛。让它认得。
6. **改期记录里「原件在哪」写的是机器上的临时文件夹。** 只留原件自己的位置。
7. **有几条测试会弄脏后面的测试**，自动检查分组一变就可能红。挡住。
8. **每月战绩表**：存档坏了一份，整张表都不更新；表旧了几天，日报还写「到现在」。各改一处，另补一条测试。

每天的预测一个数不变，不问接口，不花钱。

## 怎么交

- 做的人：Codex，哪个窗口先空哪个做。分支 `codex/T284-small-fixes`，一个 PR，标题 `【AI交接】T284: 八处小毛病，报告的词、对照、检查和测试`。
- 审查：DeepSeek；合并前核对：核对窗口。不改工作流文件，不碰 `data/`，能整个退回。
- 要改的文件：`src/zucai/` 下面八个：`report/sfc.py`、`sfc_draws.py`、`predict/goal_pricing/manual_lists.py`、`fd_stats_links.py`、`identity_gate_evidence.py`、`kickoff_moves.py`、`scoreboard/monthly_sfc.py`、`scoreboard/monthly_render.py`；`docs/ARCHITECTURE.md` 五处；旧测试三份（见范围第 9 条）；新测试 `tests/test_t284_small_fixes.py`。
- 合并以后不单独派确认运行：出预测的程序没动。有挨着合的，跟那一班共用；没有，就看头一班定时的链（验收丙）。
- 随时可以做。大考的试跑和真跑中间别合。

## 现状（主干 `dc488b2365ea3a664544ee17a013a581ac0061a1`）

| 处 | 现在怎么样 | 碰上过几回 |
| --- | --- | --- |
| 1 | `report/sfc.py` 第 812 行照抄存着的词。日报（`forecast_coverage.py` 第 343 行 `_pool_label`）只给国内杯赛那几个合练池子留「P2 实验」，别的写「正式预测」 | 存着的 576 份十四场报告全重出了一遍。旧模型顶班、有概率的 6 份（26178 期三班，26181、26183、26185 期各一班）一共 74 场，71 场的词和当天日报不一样：56 场写「可用（旧规，考核中）」，15 场写「P2 实验」，日报都写「正式预测」 |
| 2 | `sfc_draws.py` 第 919 行 `report` 把 500 网的 0 和别的数一样比 | 两处，都是销售额：26187 期任九，官方 21,465,214、500 网 0，三次重读用完了；26189 期 14 场，官方 18,334,562、500 网 0。对照过的 51 期里，两边都有数、数又不一样的一处都没有 |
| 3 | `manual_lists.py` 第 145 行，补进表的一律写「补进表」 | 现有四条（中超 2022 两场，法乙 2023–24、2025–26 各一场）都对；写反了没有东西会报 |
| 4 | `fd_stats_links.py` 第 127 行报错只有「FD 正式别名未唯一映射到既有规范球队」一句 | 没碰上过。现在 322 条关联、644 个名字，每一个都和库里的名字一样；要改成中文名的 56 家（T237-3）一条都没碰到 |
| 5 | `identity_gate_evidence.py` 第 255 行 `outcome` 要同一场的两行状态、比分都一样 | 竞彩和接口的 400 对里拒 364 对，竞彩和 football-data.org 的 377 对里拒 374 对，football-data.co.uk 和 football-data.org 的 291 对里拒 16 对。这道检查只在手动开一项赛事的每天采集时跑，每天的运行不跑它 |
| 6 | `kickoff_moves.py` 第 101 行原样存；去文件夹的那一步只有第 283 行一个地方走 | 28 行记录里 18 行带着机器上的临时文件夹（`apif_schedule` 16、`apif_result` 2），最近一行是 12-31 03:54（世界时）。没有程序读这一格，按哈希一样找得到原件 |
| 7 | 云端的命令会把环境变量 `ZUCAI_DB` 指到自己的库，用完不还回去；`tests/test_t215_shootout_points.py` 第 74 行直接改了整份文件共用的样本 | 14 份老测试、45 条留下过 `ZUCAI_DB`；共用样本那一条，弄红过别的测试（#609 和 #611 叠起来那次） |
| 8 | `scoreboard/monthly_sfc.py` 第 171 行只接一种错；`monthly_render.py` 的日报小节不看表是哪一天的 | 眼下存档都读得出来，没碰上过 |

- 第 1 处原先记成「没存标签的场次，两边默认的词不一样」，只看到 26185 期那 6 场，不对：词都存着，是日报照规矩（T116、T121）不写它。改完这 74 场和当天日报一场不差，别的 570 份报告一个字节不变。
- 第 2 处原先还想让程序照「销售额×64%÷中奖注数」算哪边对。两处都是 0，一看就知道是没填，不用算。真碰上两边都有数又不一样的，再说（见「以后要补」）。
- 数是拿数据分支 `10d768dd6f03668a42b7541c78508d7bd07237f5`（第 623 班）数的；第 3 处另拿 12-21 的库（数据 `0e54b370`）用真程序跑过。

## 范围（参考改法见附一、附二，可以直接用）

1. **十四场报告的词**：旧模型顶班的班次，国内杯赛的合练池子写「P2 实验」，别的写「正式预测」，和日报一样。新模型出的班照旧写「实验」；没写是哪个模型出的老存档，照旧写存着的词。日报不动，已经发出去的报告不重写。
2. **500 网没给销售额**：14 场、任九两个销售额，500 网写 0、官方大于 0，报告里另列「500网没给销售额」，不进「500网差异」和「500网不一致期数」。注数、奖金、奖池写 0 照旧算不一致。**重读的规矩一个字不改**：没给的照样隔满 24 小时重读、最多三次。
3. **手工补进的比赛**：补进表的一场，算上它，这两队同样的主客比反过来多两场或更多，写「补进表了，可这两队同样的主客比反过来多两场，主客可能写反」，算要处理。只在体检报告里报，日志里提一句，不挡预测、不改积分表。
4. **关联的球队改名**：报错写明是哪一条关联、哪个名字；严不严一点不变。`docs/ARCHITECTURE.md` 写清现有几处改名都留着旧名。
5. **开启检查**：同一场的两行，一行完赛有比分、另一行未赛没比分，算同一场，用完赛那一行的状态和比分。赛事、主客、开球差三小时以内照旧要对上；取消的、两行都有比分却不一样的、两行都没比分状态又不同的，照旧拒。
6. **改期记录**：去文件夹这一步挪进 `move_kickoff`，所有写入来源都走，只走一遍。备用来源和十四场那张表传来的是网址，不是文件，网址原样留。老的 18 行不改。
7. **测试串味**：`tests/conftest.py` 加一个每条测试都用的夹具，测试完把环境变量还原；`test_t215_shootout_points.py` 那一条先抄一份样本再改。
8. **每月战绩表**：十四场存档读不出来，只丢十四场那一块；日报那一小节，表比日报旧一天以上时不写「到现在」，加一句「这张表只数到北京时间 ……，后面的还没数进去」。
9. **测试**：新文件照附二。旧测试只许改三份：`tests/conftest.py`（加夹具）、`tests/test_t215_shootout_points.py` 一行、`tests/test_t273_monthly.py` 加两行（回看时不许写月表）。

## 不做

- 不动日报里别的字；平局、比分那几句（所有者 12-31 说过不动）更不碰。
- 不改 500 网什么时候重读、一班读几页。
- 不改积分表怎么建，不改 `data/` 里的任何名单。
- 不放宽开启检查的别的条件。库里还有 23 对会拒，都是竞彩写「国际赛」、接口写「国际友谊赛」的国家队比赛；它早就开着，用不上这道检查。
- 不碰模型、赔率；BET 保持禁用；开发环境不发真实请求。
- 每月战绩表提前建了下个月的那一页，归 T276 第 8 条，不在这里做。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**：T283、T282 的参考补丁和本单，谁先谁后都贴得上（Claude 试过）；#609、#614 并好主干的参考树上也贴得上，只有 `docs/ARCHITECTURE.md` 是同一份、不在同几行。T276 动 `scoreboard/monthly.py`，本单动的是旁边两份；T237-2、T237-4 乙、T259、T225-1、T263-2 都不动上面这八个程序文件。
2. **数法**：「对」是按库里互相指着的两行数的（`matches` 的 `counterpart_id`），一场有三行的算一对。
3. **实现者拿不拿得到数据**：测试用现有的样本就够。

## 验收标准

**甲、Codex 交审时**

1. `tests/test_t284_small_fixes.py`、`tests/test_t273_monthly.py`、`tests/test_t215_shootout_points.py` 三份一起，贴改前、改后各一遍。Claude 跑的：改完 70 条全过；程序没改、只换测试的时候 25 条不过（新测试要用的 `_model_label` 主干上没有，先放了一个照老写法的顶着，不然整份读不进来）。
2. 旧测试除了范围第 9 条那三份，一条不改、全过。整套看自动检查；`ruff check src tests`、`ruff format --check src tests` 不报错。

**乙、合并前核对（核对窗口，断网）**

1. 整套测试没过的 0。
2. 把参考改法逐处改坏，每一种都有测试抓住。Claude 改坏 38 种，全抓住了，脚本 `trial-scripts/T284/breaks.py`。
3. 真数据上改前改后各跑一遍，脚本 `trial-scripts/T284/real.py`、`hands.py`、`rerender.py`、`words.py`。用上面写的那两份数据，数要和下表一样；用别的，写明是哪一份。

   | | 改前 | 改后 |
   | --- | --- | --- |
   | 存着的 576 份十四场报告重出一遍（`rerender.py`，再拿 `words.py` 和当天日报比） | 旧模型顶班、有概率的 74 场，71 场的词和日报不一样 | 74 场全一样；变的只有这 6 份，而且只变最后那一格的词，别的 570 份逐字节一样 |
   | 500 网对照 | 不一致 2 期（26187、26189） | 不一致 0 期，「500网没给销售额」2 期；核对 51 期、重读 3 次和 2 次不变 |
   | 手工名单那一节（12-21 的库） | 25 条，要处理 0 | 一样；把补进表的四条主客对调，四条都报「主客可能写反」 |
   | 开启检查，竞彩和接口 | 拒 364、过 36 | 拒 23、过 377 |
   | 竞彩和 football-data.org | 拒 374、过 3 | 拒 0、过 377 |
   | football-data.co.uk 和 football-data.org | 拒 16、过 275 | 拒 0、过 291 |
   | 接口和 football-data.co.uk | 拒 2、过 2,525（那两场美职比分真的不一样） | 一样 |

4. 最新一批拿改前改后的程序各出一遍：正式预测、后台那份 `t164-pre` 逐字节一样；日报、每月战绩表、最新一期的十四场报告也逐字节一样。写明「每天的预测没变」。
5. 不用整个体检重跑：体检里只有手工名单那一节的程序动了，上表第三行就是它。

**丙、合并以后（Claude）**

1. 头一班定时的链照常跑完，日报、十四场报告的词照旧是「实验」。
2. `sfc/draws-state.json` 里「500网不一致期数」是 0，「500网没给销售额」列着 26187、26189（26189 重读读到了数就不列）。
3. 头一行新的改期记录，「原件在哪」不带机器上的文件夹。看到 01-20 还没有新的，写明「没碰上」，不挡回执。

## 以后要补

- 500 网和官方两边都有数、数又不一样：到现在一回没有。真碰上，再让程序照「销售额×64%÷中奖注数」算哪边对。
- 手工补进的比赛，要等这两队另一场也踢完才看得出写没写反；头一回合补错的，这道检查看不见，还是靠写的时候留原件链接。
- 旧模型再顶班的那一天，看一眼两份报告的词是不是一样。

## 试过的（Claude，全部断网）

- 整套测试照自动检查分的六组跑：10,536 条过、22 条跳过，没有不过的。之后程序又改了一行（第 6 处网址原样留），新测试里多放了两组样本（「可用（旧规，考核中）」那个词、改期记录里的网址），三份测试另跑过，70 条全过。
- 会留下 `ZUCAI_DB` 的那 14 份老测试，每条跑完看一眼环境变量：装上夹具以前 45 条留下，装上以后 0 条。
- 去文件夹那一步走两遍会把原件位置弄丢（`stats-raw-….zip#…` 那一种只剩文件名），所以赛程那条路上原来那一处要拿掉；附二 `test_schedule_page_keeps_its_place_in_the_archive` 守着。
- 网址不留的话，备用来源那个网址会存成空的，和「没有原件」分不开（审查窗口看出来的）；附二 `test_every_writer_stores_the_page_without_its_folder` 最后两组样本守着这一处和空着的那一处。
- 没试过：旧模型真的再顶一回班（只拿存下的文件重出了报告）；真的开一项赛事的每天采集。

## 附一：程序、文档和三份旧测试的参考改法（主干 `dc488b2365ea3a664544ee17a013a581ac0061a1`；围栏里的内容连同末尾那个换行，SHA-256 `f8f68834635696bba44ea9f56da290a5dd17a537feceafc1d12a13470e4429b8`）

附一、附二一起贴上去，树是 `1dd2ef028af8737ebbdee2e6674877e26489c3cd`。

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 5380986..d2ec6b5 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -8,6 +8,7 @@
 时间或市场字段越界时先写报告再以非零码退出。加 `--paths` 才分别拟合每日与回放路径，`--compare` 只读两份结果，不重新拟合。
 第 9 项「手写名单与积分榜」（T213，`predict.goal_pricing.manual_lists`，JSON 键 `hand_lists`）列出按队名对的三份手写名单
 （官方调整、分区名单、中立场表）里对不上的条目，以及积分榜哪一季从哪一场停表、恢复没有、哪一季没成过表。
+补进表的一场，算上它，这两队同样的主客比反过来多两场或更多，写「主客可能写反」，算要处理。
 有要处理的就在报告最上面加粗写出条数；退出码不变，仍只看红线。建表和这一项共用同一次 `TableCensus`，不另建一遍积分表。
 
 ## T226 判罚比赛的两份赛果
@@ -434,7 +435,8 @@ sync/apis 汇总当前日常状态时不计历史回填的 partial，回填本
 其它赛事仍须具有完整竞争窗口，不能把坏行静默删掉后声称唯一。
 
 `identity_daily_gate` 读取固定归档和正式别名，球队分母仍为官方12个月窗口；比赛分母为库内当季竞彩与此前暂缓/疑似接口比赛，
-已核实的同场关联只算一次，目录从未入库的比赛单列说明。赛季界线验证归档 `/leagues` 原件；不能用年份猜测跨年赛季。
+已核实的同场关联只算一次，目录从未入库的比赛单列说明。
+同一场有两行、比分只存在完赛的那一行时，另一行还是未赛也算同一场，用完赛那一行的状态和比分；赛事、主客、开球差三小时以内照旧要对上，取消或比分不同照旧拒绝。赛季界线验证归档 `/leagues` 原件；不能用年份猜测跨年赛季。
 当季重放、最近30个完整北京时间日（或有真实分母的等量样本）、风险逐项处置、二次0新增、导出恢复证据分别检查。
 12完整月的固定目录与最近30日的官方窗口独立核对：后者可通过 `recent_replay.official_originals`
 提供逐日官方原件及 sidecar，复用已有URL、分页、字典、比赛和球队ID校验；不扩写旧12月窗口。
@@ -650,7 +652,7 @@ T160 允许在同一批准条目内加可选的 `other_jc_names` 字符串数组
 接口和 football-data.org 每一场在自己的保存点内先核身份和整页同队同窗冲突，再改期、核新时间的候选。后续核不过，撤销本场改动。
 
 `match_kickoff_moves` 用 `(match_id, seq)` 作主键，按场从 1 递增。每笔保留前后开球和状态、写入来源、采集时刻、原件哈希和位置、是否执行及拒绝原因、
-跟随的接口编号和释放的竞彩认领列表。没有原件时原件字段留空。比赛编号不设外键，备用行换成正式编号后历史留在原编号下。旧库或冻结库缺表视为无记录，不补旧账。
+跟随的接口编号和释放的竞彩认领列表。没有原件时原件字段留空。原件位置由 `move_kickoff` 统一去掉采集机器上的文件夹，所有写入来源一样。比赛编号不设外键，备用行换成正式编号后历史留在原编号下。旧库或冻结库缺表视为无记录，不补旧账。
 
 同来源编号、赛事和有方向的两队编号都一致，未赛或取消、没有比分、自己没有指向别处，才考虑超过三小时的改期。
 来页须晚于上次核对。完赛可改，开球前采到的 `NS` 或 `TIMED` 可改，时间未定或进行中不改。
@@ -892,6 +894,10 @@ div/season/league、原件开球、原始主客名称与规范球队 ID、真实
 已有明确 jc→fd counterpart 在历史和日常路径均可复用；额外关联只用正式 approved/auto_verified
 别名、同联赛/同向主客 ID、三小时窗口及双向唯一检查，反向、歧义或同窗冲突拒绝并审计。
 
+已关联的球队改名，旧名必须留作别名，不然每次导出都会在核对这张表时停下，报错写明是哪条关联、哪个名字。
+现有的改名都留着：`identity_canonical` 的 `canonical-apply` 留下原名和竞彩编号，`stats_identity.reconcile_fd_aliases` 把英文名改成中文名时留下英文名；
+`apif_scoped_reconcile` 只改国家队，国家队不会出现在这张表里。
+
 该索引不加入 `STATS_COLUMNS`/`ROW_TABLES`，不改变既有技术数据 v1/v2/v3 的行快照。
 feeds 将可选 `state/fd_stats_links.jsonl` 列入文件哈希及独立版本化描述，恢复时先装入并验证
 全部身份/别名/原件观察，再验证和恢复技术行；writer 与 archive 共用同一关联验证。
@@ -3106,7 +3112,7 @@ T114 将 HTTP 200 且 `success: true`、`errorCode: "0"`、`value` 为空对象
 - `sfc/draws-state.json` 记录各年份文件的 SHA256 和行数、已连续读到的期号、23001 所在页的检查结果、待公布期、暂停情况、500 网核对队列、最近一班统计和离线报告。读取前核对年份文件集合、哈希和行数。
 - 重读同一期有变动时保留原行，把两次来源、时间和差异追加到 `sfc/draws-audit.jsonl`。500 网的逐项核对另写 `sfc/draws-check.jsonl`，队名写法差异单列。
 - 500 网最后一次完整核对有不一致时，隔满 24 小时优先重读，最多重读 3 次。旧的不一致期没有时间记录时可立即重读。每班仍共用 2 页限额及原有的间隔、robots 和暂停规则。
-- `draws-state.json` 的 `check.rechecks` 按期记重读请求次数和下次可读时间。重读没读全也用掉一次，只在 `incomplete` 留原因，不进首次核对队列。读全后追加一行，对上即停。报告按不同期号计数，只用每期最后一行判差异，`500网重读次数` 只数该期首行之后读全的次数。
+- `draws-state.json` 的 `check.rechecks` 按期记重读请求次数和下次可读时间。重读没读全也用掉一次，只在 `incomplete` 留原因，不进首次核对队列。读全后追加一行，对上即停。500 网的销售额写 0、官方有数，是它没给：报告另列在「500网没给销售额」，不算不一致，照样重读。报告按不同期号计数，只用每期最后一行判差异，`500网重读次数` 只数该期首行之后读全的次数。
 
 文件为 UTF-8，每行以 LF 结束，先写临时文件再替换。原件由 `RawStore` 留在采集电脑。
 离线报告单列 2023 年以来的期数、缺期原因、自检差异数和官方采集状态。是否连续读到 23001 看从首页逐页补到的位置，单独找到 23001 所在页不算补齐。
diff --git a/src/zucai/fd_stats_links.py b/src/zucai/fd_stats_links.py
index 3289124..1956824 100644
--- a/src/zucai/fd_stats_links.py
+++ b/src/zucai/fd_stats_links.py
@@ -120,11 +120,19 @@ class _TeamRows(list):
         return found
 
 
+class _NameLost(ValueError):
+    """An approved name that no longer leads to exactly one stored team."""
+
+    def __init__(self, name):
+        super().__init__("FD 正式别名未唯一映射到既有规范球队")
+        self.name = name
+
+
 def _canonical_fd_team(teams, entry):
     name = _formal(entry)
     candidates = teams.spelled.get(name.casefold(), ())
     if len(candidates) != 1 or candidates[0]["name"].startswith(("fd:", "fdorg:", "apif:")):
-        raise ValueError("FD 正式别名未唯一映射到既有规范球队")
+        raise _NameLost(entry["canonical"])
     # A separate historical English name is not a provider fixture ID binding.
     # The league-scoped formal canonical name supplies the identity evidence.
     return candidates[0]["id"]
@@ -323,6 +331,9 @@ def _validate_link(link, teams, matches):
             captured_utc=link["captured_utc"],
         ):
             raise ValueError("FD 关联初始原件证据缺失")
+    except _NameLost as exc:
+        # The whole export stops here, so the message must lead to the renamed team.
+        raise ValueError(f"{exc}：关联 {link['provider_fixture_id']} 的「{exc.name}」") from exc
     except (KeyError, TypeError, AttributeError, json.JSONDecodeError) as exc:
         raise ValueError("FD 关联证据缺失或格式无效") from exc
     return link
diff --git a/src/zucai/identity_gate_evidence.py b/src/zucai/identity_gate_evidence.py
index 8b4619e..c55caae 100644
--- a/src/zucai/identity_gate_evidence.py
+++ b/src/zucai/identity_gate_evidence.py
@@ -253,6 +253,7 @@ def held_inventory(root, section):
 
 
 def outcome(state, mid):
+    """The stored row and score of one fixture, whichever of its source rows holds them."""
     owners = [
         r
         for r in state["matches"].values()
@@ -260,13 +261,21 @@ def outcome(state, mid):
     ]
     if len({r["source"] for r in owners}) != len(owners):
         raise ValueError("non_unique replay fixture relation")
+    results = {r["match_id"]: state["results"].get(r["match_id"]) for r in owners}
+    played = next((r for r in owners if r["status"] == "finished" and results[r["match_id"]]), None)
+    for i, row in enumerate(owners):
+        # A match on sale keeps its score on the lottery row alone (T220). The other row of the
+        # pair stays as it was before kickoff, so it follows the played one.
+        if played and row["status"] == "scheduled" and not results[row["match_id"]]:
+            owners[i] = dict(row, status="finished")
+            results[row["match_id"]] = results[played["match_id"]]
     for other in owners[1:]:
         first = owners[0]
 
         def utc(value):
             return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=UTC)
 
-        scores = [state["results"].get(r["match_id"]) for r in (first, other)]
+        scores = [results[r["match_id"]] for r in (first, other)]
         if (
             any(
                 first.get(k) != other.get(k)
@@ -282,7 +291,7 @@ def outcome(state, mid):
     if not owners:
         return None
     row = {k: v for k, v in owners[0].items() if k != "row_number"}
-    result = state["results"].get(row["match_id"])
+    result = results[row["match_id"]]
     return row, {k: v for k, v in result.items() if k != "row_number"} if result else None
 
 
diff --git a/src/zucai/kickoff_moves.py b/src/zucai/kickoff_moves.py
index 9d2cd62..d8c4ec0 100644
--- a/src/zucai/kickoff_moves.py
+++ b/src/zucai/kickoff_moves.py
@@ -98,7 +98,7 @@ def move_kickoff(
         writer=writer,
         captured_utc=captured,
         raw_sha256=raw_sha256 or "",
-        raw_location=raw_location or "",
+        raw_location=_archived_location(raw_location or ""),
         applied=int(not (refused or refusal)),
         reason=REFUSAL if refused else refusal,
         moved_index_fixtures=[],
@@ -136,7 +136,8 @@ def move_kickoff(
 def _archived_location(location):
     """Keep a stable member name, never a runner's temporary directory."""
     path = str(location).replace("\\", "/")
-    if path.startswith("release:"):
+    # The lottery backup and the 14-match list have a web address instead of a stored page.
+    if path.startswith(("release:", "http://", "https://")):
         return path
     if "state/catalogue/" in path:
         return "state/catalogue/" + path.split("state/catalogue/", 1)[1]
@@ -280,7 +281,7 @@ def schedule_observation(
         writer="reschedule_replay" if replay and not link_only else f"{source}_schedule",
         captured_utc=seen,
         raw_sha256=raw_sha256,
-        raw_location=_archived_location(raw_location),
+        raw_location=raw_location,
         status_only=cancelled,
         refusal=refusal,
         released_claims=[] if refusal else [claim.match_id for claim in releases],
diff --git a/src/zucai/predict/goal_pricing/manual_lists.py b/src/zucai/predict/goal_pricing/manual_lists.py
index 91bf937..51d4539 100644
--- a/src/zucai/predict/goal_pricing/manual_lists.py
+++ b/src/zucai/predict/goal_pricing/manual_lists.py
@@ -26,6 +26,7 @@ OUTCOMES = {
     "ruling_by_id": (OK, "按编号找到改判"),
     "ruling_by_names": (OK, "按主客队名和开球时刻找到改判"),
     "added": (OK, "补进表"),
+    "added_turned": (PROBLEM, "补进表了，可这两队同样的主客比反过来多两场，主客可能写反"),
     "points_applied": (OK, "加扣分用上了"),
     "not_effective": (LISTED, "未生效（生效时刻在截点以后）"),
     "season_empty": (PROBLEM, "本季截点前一场比赛也没有"),
@@ -49,6 +50,7 @@ _ACTIONS = {
     "ruling_by_names": "改判",
     "names_differ": "改判",
     "added": "加进表",
+    "added_turned": "加进表",
     "name_not_unique": "队名未唯一对上",
     "season_empty": "队名未唯一对上",
 }
@@ -142,7 +144,10 @@ def _rulings(zone, active, audit, games, aliases, clubs, *, ended, results):
                 differs = by_id and written != named
                 outcome = "names_differ" if differs else f"ruling_by_{'id' if by_id else 'names'}"
             elif home is not None and away is not None and home != away:
-                outcome = "added"
+                played = Counter((g.home, g.away) for g in results.values())
+                # Every format gives both clubs about as many home games against each other.
+                turned = played[home, away] - played[away, home] >= 2
+                outcome = "added_turned" if turned else "added"
                 row.update(home_id=home, away_id=away)
             else:
                 outcome = "name_not_unique"
diff --git a/src/zucai/report/sfc.py b/src/zucai/report/sfc.py
index 4dba8e6..861566b 100644
--- a/src/zucai/report/sfc.py
+++ b/src/zucai/report/sfc.py
@@ -42,7 +42,7 @@ from zucai.predict.model_definitions import (
     legacy_definition_compatible,
     validate_definition_metadata,
 )
-from zucai.predict.pooled import model_targets
+from zucai.predict.pooled import POOL, POOL_FITTING_METHOD, model_targets
 from zucai.prediction_disclosure import (
     prior_disclosure,
     prior_export_label,
@@ -558,6 +558,18 @@ def _row_reason(row, default, *, export=False):
     return "；".join(part for part in (reason, note, pending_label(row)) if part)
 
 
+def _model_label(row, batch):
+    """When the old model steps in, say what the daily digest says (see its _pool_label)."""
+    label = row.get("p2_label") or "P2 实验"
+    if batch.get("formal_model") in (None, GOAL_PRICING):
+        return label
+    definition = row.get("model_definition") or {}
+    cup_pool = (
+        definition.get("fitting_method") == POOL_FITTING_METHOD and definition.get("league") != POOL
+    )
+    return label if cup_pool and label == "P2 实验" else "正式预测"
+
+
 def unconfirmed_mapping_status(row):
     """Keep a disclosed mapping gap visible without exposing unpublished probabilities."""
     reason = row.get("reason") or ""
@@ -809,7 +821,7 @@ def _markdown(report):
             *[_percent(p.get(k)) for k in "hda"],
             OPTIONS.get(r["top_outcome"], "—"),
             "+".join(OPTIONS[k] for k in r["selection"]) if r["selection"] else "—",
-            _row_reason(r, r.get("p2_label") or "P2 实验"),
+            _row_reason(r, _model_label(r, batch)),
         ]
         lines.append("|" + "|".join(_md(c) for c in columns) + "|")
     if note := prior_footnote(rows):
diff --git a/src/zucai/scoreboard/monthly_render.py b/src/zucai/scoreboard/monthly_render.py
index b788553..7966474 100644
--- a/src/zucai/scoreboard/monthly_render.py
+++ b/src/zucai/scoreboard/monthly_render.py
@@ -47,9 +47,9 @@ def _plans(block):
     return "。".join(parts)
 
 
-def _brief(data, month="", *, short=False):
+def _brief(data, month="", *, short=False, late=False):
     market = data["market"]
-    label = f"{month}到现在，" if month and not short else f"{month}，" if month else ""
+    label = f"{month}到现在，" if month and not (short or late) else f"{month}，" if month else ""
     start = f"- {label}报了 {data['count']} 场，胜平负猜中 {data['hits']} 场"
     prices = (
         f"有赔率可比的 {market['count']} 场里，我们猜中 {market['hits']} 场，"
@@ -78,14 +78,17 @@ def section(archive, at, repository):
             or instant(doc["as_of_utc"]) > instant(at)
         ):
             return []
+        late = instant(at) - instant(doc["as_of_utc"]) > timedelta(days=1)
         first = instant(at).astimezone(BEIJING).date().replace(day=1)
         lines = []
         for day in (first, first - timedelta(days=1)):
             data = doc["months"].get(day.strftime("%Y-%m"))
             if data:
-                lines.extend(_brief(data, f"{day.month} 月", short=day != first))
+                lines.extend(_brief(data, f"{day.month} 月", short=day != first, late=late))
         if not lines:
             return []
+        if late:
+            lines.append(f"- 这张表只数到北京时间 {_when(doc['as_of_utc'])}，后面的还没数进去。")
         link = _link("scoreboard/monthly.md", repository).replace(
             "[scoreboard/monthly.md]", "[整张表]", 1
         )
diff --git a/src/zucai/scoreboard/monthly_sfc.py b/src/zucai/scoreboard/monthly_sfc.py
index ab86b42..9d14ea4 100644
--- a/src/zucai/scoreboard/monthly_sfc.py
+++ b/src/zucai/scoreboard/monthly_sfc.py
@@ -168,7 +168,7 @@ def collect(archive):
             if row:
                 month = instant(row["sale_end_utc"]).astimezone(BEIJING).strftime("%Y-%m")
                 groups[month].append(row)
-    except _Unreadable:
+    except (OSError, ValueError, KeyError, TypeError, AttributeError):
         LOG.exception("每月战绩的冻结报告校验失败，保留其他各项")
         return None, {}
     return groups, hashes
diff --git a/src/zucai/sfc_draws.py b/src/zucai/sfc_draws.py
index 8aef0a2..0388d83 100644
--- a/src/zucai/sfc_draws.py
+++ b/src/zucai/sfc_draws.py
@@ -669,6 +669,16 @@ def _differences(check):
     return {k: v for k, v in check["fields"].items() if v["status"] == "不一致"}
 
 
+def _not_given(key, field):
+    """500.com prints 0 for sales it never filled in. That does not speak against the original."""
+    if key not in ("14场销售额", "任九销售额"):
+        return False
+    try:
+        return _number(field["check"]) == 0 and bool(_number(field["official"]))
+    except InvalidOperation:
+        return False
+
+
 def _recheck_state(attempts):
     return {
         "attempts": attempts,
@@ -922,7 +932,11 @@ def report(archive, *, database=None):
     settled, cancelled, roster, names, unchecked = _local_checks(data)
     failures = {k: errors for k, r in sorted(rows.items()) if (errors := _self_check(r))}
     checks, rereads = _check_history(data.folder)
-    differences = {key: bad for key, row in checks.items() if (bad := _differences(row))}
+    differences, blanks = {}, {}
+    for key, row in checks.items():
+        for name, field in _differences(row).items():
+            kind = blanks if _not_given(name, field) else differences
+            kind.setdefault(key, {})[name] = field
     teams = {
         match[side]
         for row in rows.values()
@@ -973,6 +987,7 @@ def report(archive, *, database=None):
         "500网重读次数": rereads,
         "500网不一致期数": len(differences),
         "500网差异": differences,
+        "500网没给销售额": blanks,
         "不同队名数": len(teams),
     }
     if legacy:
diff --git a/tests/conftest.py b/tests/conftest.py
index ceb3a5d..acc2690 100644
--- a/tests/conftest.py
+++ b/tests/conftest.py
@@ -1,4 +1,6 @@
+import os
 from pathlib import Path
+from unittest import mock
 
 import pytest
 import responses
@@ -11,6 +13,14 @@ def forbid_live_http():
         yield
 
 
+@pytest.fixture(autouse=True)
+def own_environment():
+    """The cloud commands point ZUCAI_DB at their own database and leave it so; the next
+    test must not read that file."""
+    with mock.patch.dict(os.environ):
+        yield
+
+
 @pytest.fixture(autouse=True, scope="session")
 def old_model_pointer(tmp_path_factory):
     """Tests written for the old model must not change with the committed formal-model
diff --git a/tests/test_t215_shootout_points.py b/tests/test_t215_shootout_points.py
index 8b2a960..487d8e3 100644
--- a/tests/test_t215_shootout_points.py
+++ b/tests/test_t215_shootout_points.py
@@ -71,7 +71,7 @@ def test_late_draw_rebuilds_in_kickoff_order_and_census_uses_the_same_clock():
 
 
 def test_motivation_cache_waits_for_penalties_and_separates_revisions():
-    rows = [*GAMES[:2], shootout(), GAMES[3], match(6, 1, 2)]
+    rows = [dict(row) for row in (*GAMES[:2], shootout(), GAMES[3], match(6, 1, 2))]
     for row in rows:
         for name in ("kickoff_utc", "available_utc"):
             row[name] = utc(row[name])
diff --git a/tests/test_t273_monthly.py b/tests/test_t273_monthly.py
index 974750a..f5632ab 100644
--- a/tests/test_t273_monthly.py
+++ b/tests/test_t273_monthly.py
@@ -305,6 +305,8 @@ def test_replay_and_failed_publication_keep_last_record(scoreboard_archive, monk
     command.run(root)
     original = _outputs(root)
     assert len(original) >= 3
+    command.run(root, replay_days=1)
+    assert _outputs(root) == original
     replace = Path.replace
 
     def fail(source, target):
````

## 附二：新测试 `tests/test_t284_small_fixes.py`（整份；SHA-256 `9550aee982206afb55c7ec36e555881ada431434e42a0a45bfbf35d041804e4b`）

````python
"""T284: eight small fixes. No request, no forecast changes."""

import copy
import json
import os
import sqlite3
from dataclasses import replace
from datetime import timedelta

import pytest

import test_apif_ingest as apif
import test_t215_shootout_points as shootouts
from test_fd_stats_links import FD_ID, ingest, mutate
from test_fd_stats_links import setup as setup
from test_sfc_report import build
from test_sfc_report import complete_issue as complete_issue
from test_t191_sfc_draws_collect import FULL, ITEMS, page, seed_complete
from test_t191_sfc_draws_collect import replay as replay
from test_t213_hand_lists import result, ruled, season, section
from test_t273_monthly import AT, _books, _draw, _draws, _freeze, _game
from zucai import sfc_draws as draws
from zucai.db import get_engine, init_db, session_scope, upsert_match
from zucai.fd_stats_links import validate_fd_links
from zucai.forecast_coverage import _pool_label
from zucai.formal_model import DIXON_COLES, GOAL_PRICING
from zucai.identity_gate_evidence import outcome
from zucai.models import MatchKickoffMove, Team
from zucai.predict.pooled import POOL, POOL_FITTING_METHOD
from zucai.report.sfc import _markdown, _model_label
from zucai.scoreboard import monthly, monthly_render
from zucai.sources.apif_ingest import import_apif_games


# 1. The lottery report and the daily digest use one word for a standby forecast.
@pytest.mark.parametrize(
    "pool, method, label, word",
    [
        ("英格兰杯赛", POOL_FITTING_METHOD, "P2 实验", "P2 实验"),
        ("英格兰杯赛", POOL_FITTING_METHOD, "P2 可用", "正式预测"),
        (POOL, POOL_FITTING_METHOD, "P2 实验", "正式预测"),
        ("英超", "penaltyblog_slsqp", "P2 实验", "正式预测"),
        ("英超", "penaltyblog_slsqp", "可用（旧规，考核中）", "正式预测"),
    ],
)
def test_both_reports_name_a_standby_forecast_alike(complete_issue, pool, method, label, word):
    forecast = dict(
        formal_model=DIXON_COLES,
        p2_label=label,
        model_definition=dict(league=pool, fitting_method=method),
        metadata=dict(pooled=method == POOL_FITTING_METHOD),
    )
    digest = {}
    _pool_label(digest, forecast)
    assert (digest.get("p2_label") or "正式预测") == word
    report = build(*complete_issue)
    report["forecast_batch"].update(formal_model=DIXON_COLES, formal_model_version=None)
    for row in report["rows"]:
        row.update({k: forecast[k] for k in ("p2_label", "model_definition")})
    lines = [line for line in _markdown(report).decode().splitlines() if line.startswith("|1|")]
    assert len(lines) == 1 and lines[0].endswith(f"|{word}|")


def test_new_model_and_older_batches_keep_their_stored_word():
    assert _model_label(dict(p2_label="实验"), dict(formal_model=GOAL_PRICING)) == "实验"
    assert _model_label(dict(p2_label="P2 实验"), {}) == "P2 实验"
    assert _model_label({}, {}) == "P2 实验"


# 2. Zero sales on the other site mean that it never filled them in.
@pytest.mark.parametrize("count", [b"1129", b"1130"])
def test_zero_sales_are_listed_apart_and_still_read_again(replay, count):
    folder = seed_complete(replay)
    (folder / "settled.jsonl").write_text('{"issue_no":"26178","rows":[]}\n')
    replay.pages[1] = page(1, ITEMS, total=len(ITEMS))
    empty = FULL.replace("19,886,438元".encode("gb18030"), "0元".encode("gb18030"))
    assert empty != FULL
    replay.checks["26178"] = empty.replace(b"1129", count)
    assert replay.run()["last_run"]["check"] == 1
    report = draws.report(replay.root)
    differs = count != b"1129"
    assert report["500网不一致期数"] == int(differs)
    assert [*report["500网差异"].get("26178", {})] == ["任九注数"] * differs
    assert [*report["500网没给销售额"]["26178"]] == ["任九销售额"]
    replay.sleep(86400)
    replay.checks["26178"] = FULL
    assert replay.run()["last_run"]["check"] == 1
    report = draws.report(replay.root)
    assert report["500网差异"] == report["500网没给销售额"] == {}


@pytest.mark.parametrize(
    "key, official, check, blank",
    [
        ("任九销售额", "21,465,214", "0", True),
        ("14场销售额", "18,334,562", "0", True),
        ("任九销售额", "21,465,214", "21,465,215", False),
        ("任九销售额", "0", "21,465,214", False),
        ("任九销售额", None, "0", False),
        ("任九销售额", "21,465,214", None, False),
        ("任九销售额", "21,465,214", "—", False),
        ("任九注数", "8,887", "0", False),
        ("奖池余额", "8,887", "0", False),
    ],
)
def test_only_missing_sales_count_as_not_given(key, official, check, blank):
    assert draws._not_given(key, dict(official=official, check=check)) is blank


# 3. A hand-entered result with its sides turned.
@pytest.mark.parametrize(
    "sides, answer", [(("乙", "甲"), ("added", "ok")), (("甲", "乙"), ("added_turned", "problem"))]
)
def test_added_result_on_the_wrong_ground_is_reported(sides, answer):
    # 乙 has played away to 甲 but not at home: the missing match is 乙 against 甲.
    rows = season("中超", 2025, [(1, 2), (2, 3), (3, 1), (3, 2), (1, 3)])
    zones = {("中超", "2025"): ruled(result("fd:forfeit", *sides, "2025-05-01T12:00Z"))}
    report = section(rows, zones)
    (entry,) = report["adjustments"]
    assert (entry["outcome"], entry["status"]) == answer
    assert report["problem_counts"]["adjustments"] == int(answer[1] == "problem")
    # With only one meeting so far nothing can be said.
    (entry,) = section(rows[1:], zones)["adjustments"]
    assert entry["outcome"] == "added"


# 4. A renamed club keeps its links through its old name; a lost name is spelled out.
def test_renamed_linked_club_needs_its_old_name(setup):
    database, _, _ = setup
    assert ingest(setup) == {"inserted": 16, "rejected": 0}

    def check(name, aliases, *, third=()):
        for row in ((name, json.dumps(aliases), 1), ("第三队", json.dumps(third), 3)):
            mutate(database, "UPDATE teams SET name=?, aliases=? WHERE id=?", row)
        with sqlite3.connect(database) as db:
            validate_fd_links(db)

    check("新名", ["主队"])
    for aliases, third in (([], []), (["主队"], ["主队"])):
        with pytest.raises(ValueError, match="FD 正式别名未唯一映射到既有规范球队") as caught:
            check("新名", aliases, third=third)
        assert str(caught.value).endswith(f"：关联 {FD_ID} 的「主队」")


# 5. One match, two rows, the score on one of them.
def _pair(lottery="finished", provider="scheduled", scores=(("jc:20", 2, 1),), **changes):
    row = dict(
        match_id="jc:20",
        source="jc",
        league="测试联赛",
        home_team_id=1,
        away_team_id=2,
        kickoff_utc="2026-10-20T12:00:00Z",
        status=lottery,
        counterpart_id="apif:10",
    )
    other = dict(row, match_id="apif:10", source="apif", status=provider, counterpart_id=None)
    other.update(changes)
    return dict(
        matches={r["match_id"]: r for r in (row, other)},
        results={m: dict(match_id=m, home_goals=h, away_goals=a) for m, h, a in scores},
    )


def test_unplayed_copy_follows_the_row_with_the_score():
    state = _pair()
    untouched = copy.deepcopy(state)
    row, score = outcome(state, "apif:10")
    assert (row["match_id"], row["status"]) == ("apif:10", "finished")
    assert (score["home_goals"], score["away_goals"]) == (2, 1)
    assert state == untouched
    mirrored = _pair("scheduled", "finished", (("apif:10", 2, 1),))
    assert outcome(mirrored, "apif:10") == (row, dict(score, match_id="apif:10"))
    before = outcome(_pair("scheduled", "scheduled", ()), "apif:10")
    assert before[0]["status"] == "scheduled" and before[1] is None


@pytest.mark.parametrize(
    "state",
    [
        _pair(provider="cancelled"),
        _pair(provider="finished"),
        _pair(provider="finished", scores=(("jc:20", 2, 1), ("apif:10", 1, 1))),
        _pair(scores=(("jc:20", 2, 1), ("apif:10", 2, 1))),
        _pair(scores=()),
        _pair(league="别的赛事"),
        _pair(home_team_id=2, away_team_id=1),
        _pair(kickoff_utc="2026-10-20T15:00:01Z"),
    ],
)
def test_real_contradictions_stay_refused(state):
    with pytest.raises(ValueError, match="contradictory replay fixture owners"):
        outcome(state, "apif:10")


# 6. A moved kickoff names its page, never the folder of the machine that read it.
@pytest.mark.parametrize(
    "location, stored",
    [
        ("/tmp/job/raw/api-football/2026-12-31/page.json", "api-football/2026-12-31/page.json"),
        ("X:\\job\\raw\\sporttery\\2026-12-31\\page.json", "page.json"),
        ("release:pack/a.zip#api-football/2026-12-31/page.json",) * 2,
        ("https://trade.500.com/jczq/",) * 2,
        ("", ""),
    ],
)
def test_every_writer_stores_the_page_without_its_folder(tmp_path, monkeypatch, location, stored):
    monkeypatch.delenv("GITHUB_RUN_ID", raising=False)
    engine = get_engine(tmp_path / "feeds.db")
    init_db(engine)
    fields = dict(source="apif", league="英超", status="scheduled", writer="apif_schedule")
    with session_scope(engine) as session:
        session.add_all([Team(id=1, name="主队", aliases=[]), Team(id=2, name="客队", aliases=[])])
        session.flush()
        for day in ("2026-12-30", "2026-12-31"):
            upsert_match(
                session,
                match_id="apif:10",
                home_team_id=1,
                away_team_id=2,
                kickoff_utc=f"{day}T12:00:00Z",
                captured_utc="2026-12-29T00:00:00Z",
                raw_location=location,
                **fields,
            )
        (move,) = session.query(MatchKickoffMove)
        assert move.raw_location == stored
    engine.dispose()


@pytest.mark.parametrize(
    "job, stored",
    [
        ("apis", "stats-raw-7-2.zip#api-football/2026-12-31/page.json"),
        ("collect", "state/catalogue/7-2/backfill/api-football/2026-12-31/page.json"),
    ],
)
def test_schedule_page_keeps_its_place_in_the_archive(tmp_path, monkeypatch, job, stored):
    for name, value in dict(ID="7", ATTEMPT="2").items():
        monkeypatch.setenv(f"GITHUB_RUN_{name}", value)
    monkeypatch.setenv("GITHUB_JOB", job)
    engine = get_engine(tmp_path / "feeds.db")
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all(Team(name=n) for n in ("北港", "东岸", "南川", "西山"))
        for days in (0, 1):
            game = apif.game(status="NS", full=None, half=None)
            import_apif_games(
                session,
                [replace(game, kickoff_utc=apif.WHEN + timedelta(days=days))],
                seen=apif.WHEN - timedelta(hours=9 - days),
                assume=None,
                aliases=apif.SAMPLE["aliases"],
                origin_sha256="a" * 64,
                origin_location="/tmp/job/raw/api-football/2026-12-31/page.json",
            )
        (move,) = session.query(MatchKickoffMove)
        assert (move.writer, move.raw_location) == ("apif_schedule", stored)
    engine.dispose()


# 7. No test leaves something behind for the next one.
@pytest.mark.parametrize("turn", [1, 2])
def test_database_setting_does_not_reach_the_next_test(turn):
    assert os.environ.get("ZUCAI_DB") != "left-behind.db"
    os.environ["ZUCAI_DB"] = "left-behind.db"


def test_shared_standings_sample_stays_as_written():
    before = copy.deepcopy(shootouts.GAMES)
    shootouts.test_motivation_cache_waits_for_penalties_and_separates_revisions()
    assert shootouts.GAMES == before


# 8. The monthly page loses one block at most and never calls old numbers current.
@pytest.mark.parametrize("damage", ["cut", "no clock", "no list", "no report"])
def test_one_damaged_lottery_report_costs_only_its_own_section(tmp_path, damage):
    _books(tmp_path, [_game(1)])
    folder = _freeze(tmp_path, "26161")
    _draws(tmp_path, _draw("26161"))
    manifest = folder / "manifest.json"
    text = manifest.read_text()
    if damage == "no report":
        (folder / "sfc.json").unlink()
    else:
        manifest.write_text(
            {
                "cut": text[:-20],
                "no clock": text.replace('"generated_utc"', '"generated"'),
                "no list": "[]",
            }[damage]
        )
    monthly.update(tmp_path, [], AT)
    data = json.loads((tmp_path / "scoreboard/monthly.json").read_bytes())["months"]["2026-12"]
    assert data["count"] == 1 and "sfc" not in data


@pytest.mark.parametrize("hours, late", [(24, False), (25, True)])
def test_digest_says_how_far_an_old_monthly_page_counted(tmp_path, hours, late):
    _books(tmp_path, [_game(1)])
    monthly.update(tmp_path, [], AT)
    text = "\n".join(monthly_render.section(tmp_path, AT + timedelta(hours=hours), None))
    assert ("12 月到现在，报了 1 场" in text) is not late
    assert ("- 这张表只数到北京时间 2026-12-03 11:00，后面的还没数进去。" in text) is late
````
