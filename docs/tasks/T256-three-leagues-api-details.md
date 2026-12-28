# T256 英冠、巴甲、法乙：首发、球员、事件、技术统计、伤停一次接上

## 来源

- 任务表 #228 第 17 件里先拆出来的三个联赛（上线总表第 48 项，上线前必须做完）。所有者 2026-12-21：「不管是杯赛、联赛，都要把所有的数据补齐全了，再重新上线」；12-28 02:25：「按部就班地做吧，不要为了着急上线随便乱做」。
- 早先写过、一直没做完的三处，这三个联赛的部分都归本单：T68 第八节第 11 项（`docs/tasks/T68-new-competition-team-identity.md` 第 257–267 行）、T99（第 17–21、59–61 行）、T211 的 T211-3（第 287–293 行；麒麟杯 916、欧锦预21 850 还留在那里）。
- **开工要等所有者说「做 T256」。**

## 大白话

英冠、巴甲、法乙，竞彩 9 月到现在卖了 114 场。比分我们都有；谁首发、谁受伤、谁进的球、机会好不好（xG），库里一行没有。英冠、法乙另外有 football-data 给的射门、角球、犯规、黄牌这几项，巴甲连这个也没有。
不是接口没有，是这三个联赛一直只登记成「候选」，没人接着办。

这张单把它们接上。比分和赛程照旧用原来的来源，一场也不从接口导入；另外问接口要首发、球员、事件、技术统计和伤停，挂到库里已有的比赛上。2023 赛季到现在踢完的 4,567 场，一共大约问 250 次。

它帮我们比赔率多知道什么：谁不上、谁首发、机会好不好。现在这三个联赛，模型一样都看不见。

## 怎么交（四步，一步接一步）

| 步 | 谁 | 做什么 |
| --- | --- | --- |
| 一 | Codex | 程序 PR：登记、读法、赛季表、测试、文档。DeepSeek 审、核对窗口核，合并以后派一班 `operation=daily` |
| 二 | 核对窗口 | 派一次 `operation=stats-backfill`，只问 21 次：12 份整季赛程页、9 份整季伤停页 |
| 三 | Claude | 把球队编号认全，73 条（12-28 都认出来、写好了），**并进 T237-3 那张队名大单，请所有者一次批完**（所有者 12-26 01:21：「等大单一起补。」）；同一张表里还有三条赛事类别、一条女王巡游的例外（「现状」四之 5、6） |
| 四 | 程序自己 | T237-3 的数据装上以后，下一班补采拿存下来的页把比赛重新连上，再问大约 230 次，把 4,567 场补齐。Claude 验收 |

- 第一步：分支 `codex/T256-three-leagues-details`，一个 PR，标题 `【AI交接】T256: 英冠、巴甲、法乙接上接口的首发、球员、事件、技术统计和伤停`。不改工作流文件，DeepSeek 可以合并。
- **先后：可以先开工，排在 #542（T218-1）后面合并**，合并前先把主干并进来：两张都改 `stats_link.py`、`stats_schedule.py` 开头的引入那几行，要手工合一下。
- 第二步的填法：`operation=stats-backfill`、`leagues=40,62,71`、`seasons=2023-2026`、`endpoints=index,injuries`、`max_requests=30`、`resume=true`。派之前、派之后都看队列。
  这一次会改数据，要所有者点头：在说合并的那一句里一起要（例如「合并 #N，合并以后派一班确认，再派一次只问 21 次的补采」）。不用等名字，第一步确认完就能派。
- **合并以后不能整张退回**，要停怎么停见「出了问题怎么停」。
- 期限：四步都走完，才轮到最后一次回放的试跑（T245 验收丁）。试跑要拿带着这些数据的库量内存。T237-3 真赶不上试跑，这七十来条才单独先请批一次，请的时候讲明白为什么先走。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会和别的单子改到同一个文件**（Claude 12-28 查的）：
   - 开着的 PR 逐张试合过（主干 `b8ae2be37ae91b2fbcfe5b95bbc2cf4620856b1a` 加附一、附二）：#545、#554、#559、#560、#561、#562、#563、#564、#565、#566 都合得上；#542 只有上面说的两处引入行要手工合。审查窗口 12-28 又把主干、开着的十一张和本单叠在一起试过：冲突还是只有那两处，手工合完整套测试 9,546 条全过。
   - 写好还没开工的：T248 也改 `stats_schedule.py`，不在同一处；T218-2 要重新生成赛季表、也改 `stats_scope.py`，排在本单后面，重新生成的时候自然带上这三个联赛；T197-2 以后也改登记表。
   - `README.md`、`docs/ARCHITECTURE.md`、`docs/DATA_SOURCES.md` 好几张单都改，不在同几行。
2. **数法**：同一联赛、同样两队、开球相差不超过 3 小时的几行只算一场。英冠、法乙按跨年的赛季算（2026＝2026-27），巴甲按公历年。数是 Claude 用自己的脚本在数据提交 `caa3600d1fde44bb9aa7785b62271109f7d25db3` 上数的（`trial-scripts/T256/count256.py`），体检命令没有按联赛分的这一格。
3. **实现者拿不拿得到同一份数据**：测试全用现造的小样本；赛季表用数据分支上 **11 月存的那份**目录原件离线生成（附一写了路径和指纹）；不要用 12-26 那份，程序会停在「API-Football 目录赛季起止时间无效：114/2026」（Claude、审查窗口都试过）。整库上的数归核对窗口（验收丙）。

## 现状（主干 `b8ae2be3`；数据提交 `caa3600d`）

**一、库里有什么、没什么**

| 联赛 | 接口编号 | 2023 | 2024 | 2025 | 2026 | 踢完合计 | 竞彩 9 月起卖过 | 库里的技术数据 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 英冠 | 40 | 552 | 552 | 552 | 266 | 1,922 | 61 | 只有 football-data 的射门、射正、角球、犯规、黄牌、红牌 |
| 法乙 | 62 | 379 | 306 | 305 | 135 | 1,125 | 11 | 同上 |
| 巴甲 | 71 | 380 | 380 | 380 | 380 | 1,520 | 42 | 没有 |

- 接口比赛的索引（`state/apif_fixture_index.jsonl`）一共 16,456 行，这三个联赛 0 行；首发、球员、事件、伤停也都是 0 行。
- 竞彩 9 月起一共卖了 1,468 场、41 个赛事，英冠排第 7、巴甲第 13、法乙第 31。

**二、为什么没有**

1. 登记表 `data/league_map.json` 里这三项（第 2205、2259、2315 行）是 `candidate`，每天采、补采都关着。
2. 决定「哪些联赛建索引、逐场问」的是 `src/zucai/stats_scope.py` 第 11–13 行那 19 个编号，没有它们。
3. 每天采的「按日期的整页赛程」里本来就带着它们的比赛。11 月到 12-26 存下来的页里，踢完的有 209 场（英冠 120、法乙 38、巴甲 51），一场也没用上。

**三、接口说自己有**：接口的赛事目录里（11 月、12-26 存的两份都看过，写得一样），三个联赛 2021 到 2026 每一季都标着有事件、首发、球员、技术统计；伤停是英冠 2021–2026、法乙 2023 和 2025、巴甲 2024–2026。标着有不等于每一场都有。

**四、球队编号**

1. 2023 赛季起出场过的有 98 支（英冠 36、法乙 33、巴甲 29）。今天的对照表能直接用的 25 支；27 支批过、可是只限在别的赛事里用（`binding_scope`）；46 支没有编号。
2. 现在这个赛季的 62 支，Claude 拿存下来的每日赛程页全认出来了，没发请求。规矩：同一联赛、开球时刻一模一样、同一边；一支接口球队的每一场都落在同一支库里的球队上，两边互相唯一。和现有对照表 0 处冲突；209 场都落在库里已有的比赛上，199 场比分一样、0 场不一样，另外 10 场当时还没录比分。
3. 另外 36 支只在 2023–2025 赛季出场过：14 支已经能用；另外 22 支 12-28 也认出来了，不用等第二步：同一个编号在别的联赛、杯赛里就是这支队；其中 20 支还对过主场是同一座、两家来源的赛季不重叠（波尔多、谢周三没有对主场）。第二步的赛程页存下来以后，再拿每个编号的每一场和库里对一遍（开球、主客、对手、比分），对不上的停下来，不装。
4. 所以第三步请所有者批的是 73 条（英冠 24、法乙 20、巴甲 29），都写好了，都只限本联赛用。
5. **光批名字还不够，三条赛事类别要一起批。** `data/identity_categories.json` 给 82 个赛事登记了类别（「成年男足俱乐部一线队」这一类），没有 40、62、71。杯赛认队的时候，来源联赛没有批准的类别，这条名字就不算数。
   审查窗口在真库的副本上量过：只加 51 条名字，日报「球队身份要人看」从 287 支涨到 312 支，多出来的 25 支（英足总杯、法国杯这些）就卡在「查不到同编号的生效来源对照及获批类别」，T237-1 装上也下不去；三条类别（`club/men/senior/first`）也登记上，就和别的队一样只等 T237-1。
6. **女王巡游（接口 72、库里 75）要登一条例外。** 名字里有个「女」字，`src/zucai/identity_binding.py` 第 110 行当成女足：英冠里连得上，英足总杯、英联赛杯会被「队名标记与获批类别冲突」挡住。照威廉二世、利雅青年的老办法，在 `data/identity_reviews/t68-team-categories.json` 登记一条，和名字一起请批：`competition_id` 40、`provider_team_id` 72、`official_team_id` **55**、`allowed_labels` 写「女王巡游」。
   `official_team_id` 填的是**竞彩的队号，不是库里的行号**（官方赛果页上它一直是 55；老的两条也一样：威廉二世填 257、库里是 234，利雅青年填 1228、库里是 136）。审查窗口照这四个值在真库的副本上试过（51 条名字、三条类别都装着）：英足总杯、英联赛杯那两组从「队名标记与获批类别冲突」变成「杯赛等轮次」，另外 407 组一组不变。

**五、试过的**（Claude 12-28 离线试的，都没联网）

1. 附一、附二装在主干的草稿目录里：旧测试有 12 条因为写死了数不过，照附二改完都过；用到这几块的 197 份测试文件，改完都过，对照表再加上那 51 条也都过；新测试 8 条（第二步真走的那条路 3 条是审查窗口补的），主干上 7 条不过、1 条过，改完全过。审查窗口把改的地方逐处弄坏了 11 处，每一处都有测试抓得到。
2. 拿 12-21 那份库的副本走了一遍对场，赛程页用存下来的每日页拼的。不加队名，连上 10 场；加上那 51 条，连上 197 场，还有 12 场英冠是那份旧库里还没有的比赛。197 场的四样都排进了要问的队伍。别的联赛的索引，和主干自己走一遍的结果一行不差。
   审查窗口 12-28 又拿数据提交 `caa3600d` 的存档搭了一份真库走了一遍：不加队名 10 场；加上 51 条，209 场全连上（英冠 120、法乙 38、巴甲 51）；别的联赛的索引 16,456 行、比赛、比分、球队三张表，一行不差。
3. 第二步那一次，程序自己排出来正好 12 份赛程页、9 份伤停页（法乙 2024、2026 和巴甲 2023 的伤停，目录标着没有，不问）。
4. 第四步的「重新连上」，审查窗口在真库的副本上照补采那条路试过：先不加名字存三份整季页（连上 10 场，199 场记成「身份临时」），再加上 51 条，程序自己从附件包里读回原件重连，199 场全连上，没有缺原件，用了 151 秒；接着再跑一遍，什么都没重做。
   进补采队伍的是 197 场，另外 12 场不是漏：10 场库里还没有比分，2 场开球不到 48 小时、归每天那一批问。万一没连上，把第二步再派一次就行。

## 范围（第一步，Codex）

1. **登记**（`data/league_map.json`，附一）：40、62、71 三项改成 `verified`、`mode: index_only`、`index_only: true`，和欧冠 2 一个走法；`daily`、`backfill` 照旧关着。总表第 6、13、19 行（`master-006`、`master-013`、`master-019`）的接口映射写上编号。
2. **哪些联赛建索引、逐场问**（`src/zucai/stats_scope.py` 第 11–13 行）：加上这三个编号。
3. **巴甲按公历年算赛季**（`src/zucai/stats_link.py` 第 28 行）：加上 71。
4. **读登记表，不读旧的那份**：`stats_link.py` 第 168 行、`stats_context.py` 第 117 行、`stats_schedule.py` 第 508 行现在读 `data/api_football/leagues.json`，改成 `provider_config("apif")`。那份旧文件的说明写着「不能在此添加新赛事来开启采集」，不往里加。
5. **手动的队名核验照旧不收这三个**（`src/zucai/cloud_identity_probe.py` 第 64–65 行）：原来是因为没登记才不收，登记以后要写明白。
6. **赛季表**（`data/api_football/season_coverage.json`）：用现在那张表自己的那份原件（11 月存的）重新生成，多出这三个联赛（路径、命令、指纹在附一）。
7. `src/zucai/sources/api_football.py` 第 172 行那句错误提示，字跟着改。
8. **测试**：旧测试 9 份照附二上半改写死的数；新测试一份（附二下半）。
9. **文档**，把「七桥接＋欧冠 2」这一类的话改成现在的样子（主干的行号）：
   - `README.md` 第 33–34、618、620、768、815、1414 行；
   - `docs/ARCHITECTURE.md` 第 203（「40/62/71/850/916 仍是禁用候选」）、865–866、963 行；
   - `docs/DATA_SOURCES.md` 第 250、351、614–619、1111–1112、1300–1301、1359 行；
   - `data/api_football/README.md` 第 19、28 行。

## 不做

- 不从接口导入这三个联赛的比赛、赛程、比分（T99 第 78 行不变），训练用的比赛和比分还是原来那些。
- 不走 T99 第 59–61 行写的 `operation=identity`：它要另外再问一遍整季页，和第二步存下来的是同一种页。
- 不补 2022 赛季和更早的（见「以后要补」）。
- 不改模型、积分表配置、日报；不改「老的 11 个伤停赛事」那份名单，这三个联赛的伤停照赛季表里的标记问。
- 不用赔率。

## 顺带会变的（写明，不用另做）

- 这三个联赛在售的比赛，建上索引以后，开赛前也会去取官方首发；日报「接口这一路没批准」就只剩麒麟杯、欧锦预21。
- 第二步到第四步之间，日报「接口比赛未对上 N 场」会一下子多出大约 5,000 场：整季页存进来了、队名还没批。队名批了会下去大半，还剩四百六十场上下：英冠 264 场、法乙 171 场还没踢，库里没有这些行（审查窗口数的），再加每季的附加赛；踢完、进了库，一场一场自己连上。早就接好的七个联赛今天也是这样。
- 教练、名单、转会三样每周轮一遍，多 62 支队，约 190 次请求；每天的伤停多问英冠、巴甲两份。
- 手动的技术统计探测，默认范围从 19 个联赛变成 22 个，默认次数从 344 变成 401。
- 库会变大，不到 1 GB（照审查窗口量的「四样齐的每千场 0.19 GB」估的）。接口比赛的索引文件从 32.4 MB 涨到大约 41.4 MB（每场约 2 KB，审查窗口量的），离 50 MB 的提醒线不远。
- 名字要是等不及、单独先走（T237-1 还没装上），日报「球队身份要人看」会先涨二十来支（「现状」四之 5），T237-1 装上才下来；跟着 T237-3 一起装就没有这一段。
- **每天的预测会动**：正式模型 `t148-v1` 读过往比赛的技术统计和缺阵人数，这三个联赛从没有变成有。动多少，数据进来以前没法量；进来以后由核对窗口量（验收丁第 4 条），量出来讲给所有者，只量、不拦。讲这张单的时候先把这一句告诉所有者。

## 验收标准

**甲、Codex 交审时**（贴在 PR 上）

| 项 | 要看到 |
| --- | --- |
| 新测试 | `tests/test_t256_index_only_leagues.py` 8 条：没改过的主干上 7 条不过、1 条过，改完全过 |
| 旧测试 | 只改附二上半那几处，别的一条不改、全过 |
| 赛季表 | 85 个赛事、886 个赛季，SHA-256 `fe079f4afdb6872f1ac1d5cebde28408c3bea9e3a3178ffdebdc7fa63db018b5`；和旧表比，原有 82 个赛事一格不变 |
| 登记表 | 和旧表比，只有三项接口登记、总表三行变了 |
| 整套测试 | 没过的 0；`ruff check`、`ruff format --check` 都过 |

**乙、DeepSeek 审查**：照 Claude 贴在 PR 上的清单。

**丙、核对窗口合并前核**（整库，断网）

1. 同一份库，改前改后各出一遍预测：**正式预测那份文件逐字节相同**（这时候新数据还没进来）；缺阵那份文件里，只许这三个联赛的原因从「该联赛没有接口伤停来源」变成「接口比赛身份缺失」，别的一个字不变。体检改前改后差 0 行。
2. 拿 PR 的头提交，用真库和存下来的每日页再走一遍对场（`trial-scripts/T256/try_link.py`）：加上那 51 条队名，209 场全连上；别的联赛的索引，和主干自己走一遍的结果一行不差（`idxdiff.py`）。
3. 第二步那一次，程序排出来是 12 份赛程页、9 份伤停页。
4. 整套测试没过的 0。

**丁、合并以后**

1. **第一步那班 `daily`**：整条链照常走完，预测的正式模型还是 `t148-v1`。两队名字都已经能用的那几场会先连上（试走时是 10 场）。
2. **第二步**（Claude 核）：正好 21 次请求；12 份赛程页都是单页、完整；每个联赛每季有几场、和库里对得上几场，列成一张表；9 份伤停页各多少行。
3. **第四步**（Claude 核，这是本单最后的验收）：
   - 2023 赛季起踢完的每一场，连上了接口编号没有。没连上的逐场写原因；超过 20 场就先停下来查，不往下走（只数库里踢完的 4,567 场这一批，附加赛、还没踢的不算）。（对照：早就接好的英超、西甲、意甲、德甲、法甲、荷甲、葡超，2023 赛季起踢完的 8,122 场里只有 2 场没连上，Claude 数的。）
   - 首发、球员、事件、技术统计，每个联赛每季各有几场；缺的要有接口自己的空回答作证。
   - 接口页上的比分和库里的比一遍，不一样的逐场列出来。只报告，不改库。
   - 别的联赛的索引和技术数据一行不少。
4. **每天的预测动了多少**（核对窗口量）：同一天的比赛，拿数据进来以前、以后两份库各出一遍，写明这三个联赛每场最多动多少、首选变了几场，别的联赛动没动。

## 出了问题怎么停

- **不能整张退回。** 伤停存进来以后，只要有一场改过期（开球挪了 3 小时以上），旧程序读回存档时就拦下来，整条链停。Claude 12-28 拿小样本试过：没改期的读得回，改过期的旧程序报「伤停身份、版本或可知时间校验失败」。
- 要停，只去掉 `stats_scope.py` 加的那一行：不再建索引、不再问。已经存的照样读得回，同一个小样本试过。

## 以后要补（记进任务表）

- 2022 赛季和更早的：和 T219 第 121 行那个没定的问题一起定。
- 法乙没有赛程来源：football-data 只在周一给上周的比分，竞彩没卖的场次开球前库里没有。和 T197-2 一起定。
- 以后接国内联赛（T197-2）不要走本单这条「只建索引」的路：两万五千场会把索引文件顶到 95 MB 的拦截线，照普通赛事导入就不占（审查窗口算的）。
- 附加赛：英冠升级附加赛、法乙附加赛，接口的整季页上有，库里没有这些比赛（上线总表第 37 项）。
- 巴甲 2027：新升上来的 Novorizontino、Vila Nova 不在库里，名字 01-27 以前接上；2027 赛季的伤停要等 T218-2 更新赛季表。

## 附一：程序和登记（Claude 写的，给 Codex 当参考，不用照抄）

程序，144 行、6,844 字节，SHA-256 `5ec923fa47408f3ed8f306bd4898efe59ef2c10c26011ddf45c07f988bd9ff1a`。

```diff
diff --git a/src/zucai/cloud_identity_probe.py b/src/zucai/cloud_identity_probe.py
index cf468c7..c669b86 100644
--- a/src/zucai/cloud_identity_probe.py
+++ b/src/zucai/cloud_identity_probe.py
@@ -19,8 +19,8 @@ from zucai.sources.base import RawStore
 from zucai.sources.football_data import read_json
 
 # T68 第八节第 11 项：库里有 fd 历史、但没有接口比赛的联赛，纳入历史赛季身份核验。
-# 其中 39/140/135/78/61/88/94 本就在已核准的 identity-only 范围内；40/62/71 尚未进入
-# provider_config，在登记之前集合不改变任何行为（identity_codes 只在显式给出且已配置时放行）。
+# 其中 39/140/135/78/61/88/94 本就在已核准的 identity-only 范围内；40/62/71 登记为只建索引
+# （T256），这里照旧不放行：队名对照用存档的赛季页离线核，不走这条手动核验。
 HISTORICAL_IDENTITY_LEAGUE_IDS = {
     "39",
     "140",
@@ -62,7 +62,11 @@ def identity_codes(codes=None):
         configured = read_json(LEAGUES)
         allowed = {str(code) for code in APIF_IDENTITY_LEAGUE_IDS}
     if codes is not None:
-        allowed = allowed | {code for code in historical if code in configured}
+        allowed = allowed | {
+            code
+            for code in historical
+            if code in configured and not configured[code].get("index_only")
+        }
     selected = sorted(allowed) if codes is None else codes.split(",")
     if (
         not selected
diff --git a/src/zucai/sources/api_football.py b/src/zucai/sources/api_football.py
index 516d5cd..4cc748d 100644
--- a/src/zucai/sources/api_football.py
+++ b/src/zucai/sources/api_football.py
@@ -169,7 +169,9 @@ class ApiFootball(Source[ApiGame]):
             or type(season) is not int
             or not 2022 <= season <= datetime.now(UTC).year
         ):
-            raise LocalValidationError("索引请求仅限七个桥接联赛和欧冠，以及 2022 起的已开始赛季")
+            raise LocalValidationError(
+                "索引请求仅限登记为桥接或只建索引的联赛，以及 2022 起的已开始赛季"
+            )
         return {"league": str(league_id), "season": str(season)}
 
     def fetch_index_raw(self, *, league_id, season) -> Path:
diff --git a/src/zucai/stats_context.py b/src/zucai/stats_context.py
index 6c25597..b3171d1 100644
--- a/src/zucai/stats_context.py
+++ b/src/zucai/stats_context.py
@@ -11,8 +11,8 @@ from sqlalchemy import select
 
 from zucai.fixture_batch import batch_parameters
 from zucai.injuries_identity import KICKOFF_TOLERANCE
+from zucai.league_registry import provider_config
 from zucai.models import ApifFixtureIndex, Match
-from zucai.sources.api_football import LEAGUES
 from zucai.sources.apif_stats import envelope, fixture_identity, instant
 from zucai.sources.football_data import CONFIG_ROOT, read_json
 from zucai.stats_client import ALLOWED_LEAGUES
@@ -114,7 +114,7 @@ def refresh_context(
     """Return context updates and skipped technical batch pages, in that order."""
     batch_pages_skipped = 0
     aliases = read_json(CONFIG_ROOT / "team_aliases/api_football.json")
-    config = read_json(LEAGUES)
+    config = provider_config("apif")
     paths = sorted((Path(raw_root) / "api-football").rglob("*.json"))
     pages = []
     for path in paths:
diff --git a/src/zucai/stats_link.py b/src/zucai/stats_link.py
index 48eb232..9e08bbb 100644
--- a/src/zucai/stats_link.py
+++ b/src/zucai/stats_link.py
@@ -6,16 +6,16 @@ from collections import Counter, defaultdict
 
 from sqlalchemy import select
 
+from zucai.league_registry import provider_config
 from zucai.models import ApifFixtureIndex, Match, MatchEvent, MatchLineup, MatchStat, Result
 from zucai.predict.base import SFC_FIXTURE_SOURCE
-from zucai.sources.api_football import APIF_INDEX_LEAGUE_IDS, LEAGUES
+from zucai.sources.api_football import APIF_INDEX_LEAGUE_IDS
 from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
 from zucai.sources.apif_identity_guard import load_exclusions, matching_exclusions
 from zucai.sources.apif_ingest import _Teams
 from zucai.sources.apif_reconcile import _formal_entry
 from zucai.sources.apif_stats import PARSER_VERSION, envelope, fixture_identity, instant
 from zucai.sources.fd_ingest import normalize_team
-from zucai.sources.football_data import read_json
 from zucai.stats_match_identity import (
     MatchWindows,
     has_bound_team,
@@ -25,7 +25,7 @@ from zucai.stats_match_identity import (
 )
 
 INDEX_REQUEST_LEAGUES = APIF_INDEX_LEAGUE_IDS
-CALENDAR_LEAGUES = {292, 113, 103, 244, 253, 169}
+CALENDAR_LEAGUES = {292, 113, 103, 244, 253, 169, 71}
 REPOINT_REASONS = {"repointed_cancelled_target", "repointed_list_fixture"}
 SOURCE_PRIORITY = {"jc": 0, "fd": 1, "fdorg": 2, "apif": 3}
 
@@ -165,7 +165,7 @@ def link_fixtures(
 ):
     from zucai.injuries_identity import KICKOFF_TOLERANCE
 
-    config = read_json(LEAGUES) if config is None else config
+    config = provider_config("apif") if config is None else config
     if str(league_id) not in config:
         raise ValueError("索引联赛未配置")
     league = config[str(league_id)]["league"]
diff --git a/src/zucai/stats_schedule.py b/src/zucai/stats_schedule.py
index 72b6456..fb4868d 100644
--- a/src/zucai/stats_schedule.py
+++ b/src/zucai/stats_schedule.py
@@ -12,9 +12,9 @@ from pathlib import Path
 from sqlalchemy import func, select, tuple_
 
 from zucai.db import get_engine, session_scope
-from zucai.league_registry import provider_entries
+from zucai.league_registry import provider_config, provider_entries
 from zucai.models import ApifFixtureIndex, Match, Odds
-from zucai.sources.api_football import APIF_INDEX_LEAGUE_IDS, LEAGUES
+from zucai.sources.api_football import APIF_INDEX_LEAGUE_IDS
 from zucai.sources.apif_stats import instant
 from zucai.sources.football_data import LEAGUES_PATH, read_json
 from zucai.sources.sporttery import BEIJING
@@ -505,7 +505,7 @@ def unsupported(row, cursor, context=None, *, permission_only=False):
 
 
 def index_units(selection):
-    leagues = read_json(LEAGUES)
+    leagues = provider_config("apif")
     if "index" in selection["endpoints"]:
         for lid in selection["leagues"]:
             if lid in APIF_INDEX_LEAGUE_IDS:
diff --git a/src/zucai/stats_scope.py b/src/zucai/stats_scope.py
index 09d59b9..71af82d 100644
--- a/src/zucai/stats_scope.py
+++ b/src/zucai/stats_scope.py
@@ -10,6 +10,7 @@ from zucai.sources.football_data import CONFIG_ROOT, read_json
 
 LEGACY_DETAIL_LEAGUES = frozenset(
     {2, 3, 848, 98, 292, 188, 113, 103, 244, 119, 253, 169, 39, 140, 135, 78, 61, 88, 94}
+    | {40, 62, 71}  # T256: index-only leagues, scores stay with football-data
 )
 LEGACY_INJURY_LEAGUES = frozenset({39, 140, 135, 78, 61, 88, 119, 113, 103, 253, 188})
 INJURY_INDEX_SEASONS = {
```

登记表，255 行、11,444 字节，SHA-256 `0b78c161400d27dc45ecb8f8ec05a0c996cc0dd759ab3b2e8a8f033c497366fc`。

```diff
diff --git a/data/league_map.json b/data/league_map.json
index cb77ccb..51de7ed 100644
--- a/data/league_map.json
+++ b/data/league_map.json
@@ -2203,8 +2203,8 @@
         ]
       },
       "40": {
-        "status": "candidate",
-        "mode": "import",
+        "status": "verified",
+        "mode": "index_only",
         "groups": [
           "A"
         ],
@@ -2234,7 +2234,9 @@
             2024,
             2025,
             2026
-          ]
+          ],
+          "index_only": true,
+          "notes": "T256：只用接口的赛程页建比赛索引，好把首发、球员、事件、技术统计和伤停挂到已有的比赛上；比分、赛程照旧用原来的来源，不从接口导入比赛。"
         },
         "evidence": [
           {
@@ -2252,13 +2254,24 @@
             "data_commit": "e5848e5d7de83a0cd024fa3e03e08cf6db6c7ee4",
             "pointer": "/value/leagueList/16",
             "claim": "Project import key is the exact official abbreviation 英冠; raw API English name stays in api_name. Official row boundaries remain separately pending where stated."
+          },
+          {
+            "kind": "stored_fixture_identity",
+            "claim": "All 120 finished fixtures of league 40 on the archived date pages (kickoffs 2026-11-03 to 2026-12-26) fall on the stored 英冠 match with the same kickoff instant and the same home and away teams; every score already stored agrees.",
+            "source": "docs/tasks/T256-three-leagues-api-details.md"
+          },
+          {
+            "kind": "task_scope",
+            "claim": "T256 opens the fixture index and technical details only; scores and schedules keep their existing sources.",
+            "source": "docs/tasks/T256-three-leagues-api-details.md"
           }
         ],
+        "verified_scope": "index_and_technical_details_only",
         "access_status": "unverified"
       },
       "62": {
-        "status": "candidate",
-        "mode": "import",
+        "status": "verified",
+        "mode": "index_only",
         "groups": [
           "A",
           "B"
@@ -2290,7 +2303,9 @@
             2024,
             2025,
             2026
-          ]
+          ],
+          "index_only": true,
+          "notes": "T256：只用接口的赛程页建比赛索引，好把首发、球员、事件、技术统计和伤停挂到已有的比赛上；比分、赛程照旧用原来的来源，不从接口导入比赛。"
         },
         "evidence": [
           {
@@ -2308,13 +2323,24 @@
             "data_commit": "e5848e5d7de83a0cd024fa3e03e08cf6db6c7ee4",
             "pointer": "/value/leagueList/70",
             "claim": "Project import key is the exact official abbreviation 法乙; raw API English name stays in api_name. Official row boundaries remain separately pending where stated."
+          },
+          {
+            "kind": "stored_fixture_identity",
+            "claim": "All 38 finished fixtures of league 62 on the archived date pages (kickoffs 2026-11-02 to 2026-12-14) fall on the stored 法乙 match with the same kickoff instant and the same home and away teams; every score already stored agrees.",
+            "source": "docs/tasks/T256-three-leagues-api-details.md"
+          },
+          {
+            "kind": "task_scope",
+            "claim": "T256 opens the fixture index and technical details only; scores and schedules keep their existing sources.",
+            "source": "docs/tasks/T256-three-leagues-api-details.md"
           }
         ],
+        "verified_scope": "index_and_technical_details_only",
         "access_status": "unverified"
       },
       "71": {
-        "status": "candidate",
-        "mode": "import",
+        "status": "verified",
+        "mode": "index_only",
         "groups": [
           "A"
         ],
@@ -2345,7 +2371,9 @@
             2024,
             2025,
             2026
-          ]
+          ],
+          "index_only": true,
+          "notes": "T256：只用接口的赛程页建比赛索引，好把首发、球员、事件、技术统计和伤停挂到已有的比赛上；比分、赛程照旧用原来的来源，不从接口导入比赛。"
         },
         "evidence": [
           {
@@ -2363,8 +2391,19 @@
             "data_commit": "e5848e5d7de83a0cd024fa3e03e08cf6db6c7ee4",
             "pointer": "/value/leagueList/5",
             "claim": "Project import key is the exact official abbreviation 巴甲; raw API English name stays in api_name. Official row boundaries remain separately pending where stated."
+          },
+          {
+            "kind": "stored_fixture_identity",
+            "claim": "All 51 finished fixtures of league 71 on the archived date pages (kickoffs 2026-11-02 to 2026-12-03) fall on the stored 巴甲 match with the same kickoff instant and the same home and away teams; every score already stored agrees.",
+            "source": "docs/tasks/T256-three-leagues-api-details.md"
+          },
+          {
+            "kind": "task_scope",
+            "claim": "T256 opens the fixture index and technical details only; scores and schedules keep their existing sources.",
+            "source": "docs/tasks/T256-three-leagues-api-details.md"
           }
         ],
+        "verified_scope": "index_and_technical_details_only",
         "access_status": "unverified"
       },
       "79": {
@@ -8343,9 +8382,23 @@
       "mappings": [
         {
           "provider": "apif",
-          "code": null,
-          "status": "candidate",
-          "evidence": []
+          "code": "40",
+          "status": "verified",
+          "evidence": [
+            {
+              "kind": "apif_raw_catalogue",
+              "path": "state/catalogue/43539439430-1/apif-raw.json",
+              "sha256": "173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a",
+              "data_commit": "e5848e5d7de83a0cd024fa3e03e08cf6db6c7ee4",
+              "pointer": "/response/37",
+              "claim": "Manually selected identity; name/country/type and the complete season-year list are copied exactly from this raw entry. Catalogue visibility is not access permission."
+            },
+            {
+              "kind": "stored_fixture_identity",
+              "claim": "All 120 finished fixtures of league 40 on the archived date pages (kickoffs 2026-11-03 to 2026-12-26) fall on the stored 英冠 match with the same kickoff instant and the same home and away teams; every score already stored agrees.",
+              "source": "docs/tasks/T256-three-leagues-api-details.md"
+            }
+          ]
         },
         {
           "provider": "fdorg",
@@ -8481,13 +8534,13 @@
         ]
       },
       "api_catalogue_proposal": {
-        "status": "candidate",
-        "review_status": "pending",
+        "status": "verified",
+        "review_status": "verified",
         "searched_names": [
           "英冠",
           "Championship"
         ],
-        "reason": "真实目录名称、国家与赛事类型支持此人工候选；赛季年份逐项保留原件值。需审查者核对身份；目录不证明赛程/赛果下载权限。",
+        "reason": "T256：目录里的名称、国家、类型对上，存下来的每日赛程页又逐场对上库里的比赛；目录年份仍不是账号权限。",
         "entries": [
           {
             "code": "40",
@@ -9860,9 +9913,23 @@
       "mappings": [
         {
           "provider": "apif",
-          "code": null,
-          "status": "candidate",
-          "evidence": []
+          "code": "62",
+          "status": "verified",
+          "evidence": [
+            {
+              "kind": "apif_raw_catalogue",
+              "path": "state/catalogue/43539439430-1/apif-raw.json",
+              "sha256": "173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a",
+              "data_commit": "e5848e5d7de83a0cd024fa3e03e08cf6db6c7ee4",
+              "pointer": "/response/2",
+              "claim": "Manually selected identity; name/country/type and the complete season-year list are copied exactly from this raw entry. Catalogue visibility is not access permission."
+            },
+            {
+              "kind": "stored_fixture_identity",
+              "claim": "All 38 finished fixtures of league 62 on the archived date pages (kickoffs 2026-11-02 to 2026-12-14) fall on the stored 法乙 match with the same kickoff instant and the same home and away teams; every score already stored agrees.",
+              "source": "docs/tasks/T256-three-leagues-api-details.md"
+            }
+          ]
         },
         {
           "provider": "fdorg",
@@ -10024,14 +10091,14 @@
         ]
       },
       "api_catalogue_proposal": {
-        "status": "candidate",
-        "review_status": "pending",
+        "status": "verified",
+        "review_status": "verified",
         "searched_names": [
           "法乙",
           "法甲",
           "Ligue 2"
         ],
-        "reason": "真实目录名称、国家与赛事类型支持此人工候选；赛季年份逐项保留原件值。需审查者核对身份；目录不证明赛程/赛果下载权限。",
+        "reason": "T256：目录里的名称、国家、类型对上，存下来的每日赛程页又逐场对上库里的比赛；目录年份仍不是账号权限。",
         "entries": [
           {
             "code": "62",
@@ -11141,9 +11208,23 @@
       "mappings": [
         {
           "provider": "apif",
-          "code": null,
-          "status": "candidate",
-          "evidence": []
+          "code": "71",
+          "status": "verified",
+          "evidence": [
+            {
+              "kind": "apif_raw_catalogue",
+              "path": "state/catalogue/43539439430-1/apif-raw.json",
+              "sha256": "173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a",
+              "data_commit": "e5848e5d7de83a0cd024fa3e03e08cf6db6c7ee4",
+              "pointer": "/response/5",
+              "claim": "Manually selected identity; name/country/type and the complete season-year list are copied exactly from this raw entry. Catalogue visibility is not access permission."
+            },
+            {
+              "kind": "stored_fixture_identity",
+              "claim": "All 51 finished fixtures of league 71 on the archived date pages (kickoffs 2026-11-02 to 2026-12-03) fall on the stored 巴甲 match with the same kickoff instant and the same home and away teams; every score already stored agrees.",
+              "source": "docs/tasks/T256-three-leagues-api-details.md"
+            }
+          ]
         },
         {
           "provider": "fdorg",
@@ -11279,13 +11360,13 @@
         ]
       },
       "api_catalogue_proposal": {
-        "status": "candidate",
-        "review_status": "pending",
+        "status": "verified",
+        "review_status": "verified",
         "searched_names": [
           "巴甲",
           "Serie A"
         ],
-        "reason": "真实目录名称、国家与赛事类型支持此人工候选；赛季年份逐项保留原件值。需审查者核对身份；目录不证明赛程/赛果下载权限。",
+        "reason": "T256：目录里的名称、国家、类型对上，存下来的每日赛程页又逐场对上库里的比赛；目录年份仍不是账号权限。",
         "entries": [
           {
             "code": "71",
```

赛季表不贴，用这条命令生成。原件在数据分支 `state/catalogue/43562856462-1/apif-raw.json`，SHA-256 `173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a`，和现在那张表用的是同一份：

```bash
PYTHONPATH=src python scripts/generate-apif-season-coverage.py /path/to/apif-raw.json
```

## 附二：测试（同上）

旧测试，178 行、9,069 字节，SHA-256 `290e54bb266242bf4a6bc26e3391ccf3a4c858f23653ac47e552be0545b6c770`。

```diff
diff --git a/tests/test_cloud_stats_probe.py b/tests/test_cloud_stats_probe.py
index c686673..f0ccc8e 100644
--- a/tests/test_cloud_stats_probe.py
+++ b/tests/test_cloud_stats_probe.py
@@ -20,8 +20,8 @@ def test_complete_default_scope_fits_500_request_budget():
     from zucai.cloud_stats_probe import DEFAULT_PER_SCOPE, stats_plan
 
     plan = stats_plan(None, None, DEFAULT_PER_SCOPE, NOW)
-    assert plan["per_scope"] == 1 and plan["request_budget"] == 344
-    assert len(plan["leagues"]) == 19 and len(plan["scopes"]) == 54
+    assert plan["per_scope"] == 1 and plan["request_budget"] == 401
+    assert len(plan["leagues"]) == 22 and len(plan["scopes"]) == 63
 
 
 @pytest.fixture
diff --git a/tests/test_stats_command.py b/tests/test_stats_command.py
index 642ca57..1ca073e 100644
--- a/tests/test_stats_command.py
+++ b/tests/test_stats_command.py
@@ -135,7 +135,7 @@ def test_index_fetch_blocked_locally_before_client_creation(tmp_path, monkeypatc
 def test_index_only_never_enters_normal_or_identity_importer(tmp_path):
     config = read_json(LEAGUES)
     assert config["2"]["index_only"] is True
-    assert INDEX_REQUEST_LEAGUES == {2, 39, 140, 135, 78, 61, 88, 94}
+    assert INDEX_REQUEST_LEAGUES == {2, 39, 140, 135, 78, 61, 88, 94, 40, 62, 71}
     for identity in (False, True):
         client = ApiFootball(
             leagues=config, quota_path=tmp_path / "quota.json", identity_only=identity
diff --git a/tests/test_stats_schedule.py b/tests/test_stats_schedule.py
index d0abc7e..8fd2929 100644
--- a/tests/test_stats_schedule.py
+++ b/tests/test_stats_schedule.py
@@ -39,7 +39,7 @@ def test_scope_order_and_three_entry_paths():
         ("E0", "2425"),
     ]
     assert len(list(fd_units(plan("E0,E1", "2024", "fd", NOW)))) == 2
-    assert len(list(index_units(plan(None, None, "index", NOW)))) == 40
+    assert len(list(index_units(plan(None, None, "index", NOW)))) == 55
 
 
 @pytest.mark.parametrize(
@@ -83,7 +83,7 @@ def test_unsupported_scope_and_qualification_only():
     assert unsupported(item, cursor) == "权限错误待人工复核"
     items = list(injury_units(plan(None, "2024", "injuries", NOW)))
     enabled = {row["league_id"] for row in items if unsupported(row, empty_cursor()) is None}
-    assert enabled == INJURY_LEAGUES | {2, 3, 32, 235}
+    assert enabled == INJURY_LEAGUES | {2, 3, 32, 40, 71, 235}
 
 
 def test_coverage_preserves_missing_and_zero_and_failed_not_valid():
@@ -305,7 +305,7 @@ def test_started_jpn_provider_season_is_scoped_without_future_other_requests(dai
     default = plan(None, None, "index,fd,statistics", now)
     assert default["seasons"] == [2022, 2023, 2024, 2025, 2026]
     assert default["league_seasons"]["98"] == [2022, 2023, 2024, 2025, 2026, 2027]
-    assert len(list(index_units(default))) == 40
+    assert len(list(index_units(default))) == 55
     assert len(list(fd_units(default))) == 45
     assert all(row["season"] <= 2026 for row in index_units(default))
     assert all(row["season"] <= 2026 for row in fd_units(default))
@@ -346,7 +346,7 @@ def test_daily_injuries_use_each_leagues_current_provider_season_only():
     assert len(list(injury_units(selection))) == 10
     all_daily = list(injury_units(plan(None, None, "injuries", now), now=now))
     enabled = {row["league_id"] for row in all_daily if unsupported(row, empty_cursor()) is None}
-    assert enabled == INJURY_LEAGUES | {2, 3, 235}
+    assert enabled == INJURY_LEAGUES | {2, 3, 40, 235}
     calendar = {103, 113, 253}
     assert all(
         row["season"] == (2027 if row["league_id"] in calendar else 2026)
diff --git a/tests/test_t139_stats_scope.py b/tests/test_t139_stats_scope.py
index 8073a9e..71975d4 100644
--- a/tests/test_t139_stats_scope.py
+++ b/tests/test_t139_stats_scope.py
@@ -30,7 +30,7 @@ def test_catalogue_false_candidate_and_unknown_routes_do_not_request(tmp_path, m
     with responses.RequestsMock() as http:
         with pytest.raises(ValueError, match="目录标注不提供"):
             source.fetch("statistics", league_id=102, season=2025, fixture_id="102")
-        for league_id in (40, 999999):
+        for league_id in (916, 999999):
             with pytest.raises(ValueError, match="技术请求联赛季超出允许范围"):
                 source.fetch("statistics", league_id=league_id, season=2025, fixture_id="102")
         assert len(http.calls) == source.request_count == 0
diff --git a/tests/test_t211_pregame_routes.py b/tests/test_t211_pregame_routes.py
index 83de1c1..a780188 100644
--- a/tests/test_t211_pregame_routes.py
+++ b/tests/test_t211_pregame_routes.py
@@ -84,7 +84,7 @@ def test_index_wins_over_direct(tmp_path):
     [
         ([None, IDS[1]], "挪超", "身份没对上"),
         ([IDS[0], IDS[0]], "挪超", "身份没对上"),
-        (IDS, "英冠", "接口这一路没批准"),
+        (IDS, "麒麟杯", "接口这一路没批准"),
     ],
 )
 def test_refuse_wrong_team_or_scope(tmp_path, numbers, league, reason):
@@ -555,7 +555,7 @@ def test_unsettled_sales_use_one_rule_in_digest_and_report(tmp_path):
 
 
 def test_unapproved_is_known_even_before_kickoff(tmp_path):
-    feed = projection(tmp_path, link="forward", league="英冠")
+    feed = projection(tmp_path, link="forward", league="麒麟杯")
     state = {"listed_utc": NOW.isoformat(), "asked": {FIXTURE_ID: CUTOFF.isoformat()}}
     for key in ("jc:1", "jc:4"):
         assert (
diff --git a/tests/test_t61_registry.py b/tests/test_t61_registry.py
index 4a72e8d..ed9e474 100644
--- a/tests/test_t61_registry.py
+++ b/tests/test_t61_registry.py
@@ -94,7 +94,7 @@ def test_legacy_provider_values_and_modes_remain_exact():
         94,
     }
     assert provider_ids("apif", "identity_only") == set()
-    assert provider_ids("apif", "index_only") == {2}
+    assert provider_ids("apif", "index_only") == {2, 40, 62, 71}
     assert provider_ids("apif", "nations") == {5}
     assert registry["providers"]["apif"]["2"]["access_status"] == "unverified"
     assert registry["providers"]["apif"]["2"]["verified_scope"] == "legacy_index_route_only"
diff --git a/tests/test_t61_technical_scope.py b/tests/test_t61_technical_scope.py
index 2f6fd48..5f9057b 100644
--- a/tests/test_t61_technical_scope.py
+++ b/tests/test_t61_technical_scope.py
@@ -17,7 +17,7 @@ assert 1001 not in ALLOWED_LEAGUES
 assert 1001 not in ALLOWED
 selection = plan(None, '2025', 'injuries', datetime(2026, 11, 14, tzinfo=UTC))
 list(injury_units(selection))
-assert len(ALLOWED_LEAGUES) == 19
+assert len(ALLOWED_LEAGUES) == 22
 """
     result = subprocess.run(
         [sys.executable, "-c", code],
diff --git a/tests/test_t65_daily_scope.py b/tests/test_t65_daily_scope.py
index bf292e7..c568151 100644
--- a/tests/test_t65_daily_scope.py
+++ b/tests/test_t65_daily_scope.py
@@ -26,7 +26,7 @@ NEW_CODES = (
     "73 294 96 547 556 529 528 105 526 115 17 13 15 18 531 1168 16 32 30 34 "
     "37 10 1 6 4 7 9 22 960 1222 23 480 532 524 490 38 897 803 965 1245 1188"
 ).split()
-PENDING_CODES = {"40", "62", "71", "850", "916"}
+PENDING_CODES = {"40", "62", "71", "850", "916"}  # 40, 62 and 71 are index-only (T256)
 CAPTURED = datetime(2026, 11, 3, tzinfo=UTC)
 
 
diff --git a/tests/test_t65_reviewed_routes.py b/tests/test_t65_reviewed_routes.py
index 8332adb..0614f5e 100644
--- a/tests/test_t65_reviewed_routes.py
+++ b/tests/test_t65_reviewed_routes.py
@@ -16,7 +16,9 @@ APPROVED_IDS = frozenset(
     "73 294 96 547 556 529 528 105 526 115 17 13 15 18 531 1168 16 32 30 34 37 "
     "10 1 6 4 7 9 22 960 1222 23 480 532 524 490 38 897 803 965 1245 1188".split()
 )
-UNREVIEWED_IDS = frozenset("40 62 71 850 916".split())
+UNREVIEWED_IDS = frozenset("850 916".split())
+# T256: fixture index and technical details only, never an importer.
+INDEX_ONLY_IDS = frozenset("40 62 71".split())
 # T68 opens reviewed routes one by one: opening check ready_for_review plus owner approval.
 OPENED_IDS = frozenset({"79", "89", "307"})
 
@@ -68,7 +70,7 @@ def test_reviewed_ids_enter_only_backfill_without_inventing_access():
     for purpose, added in (("daily", OPENED_IDS), ("backfill", APPROVED_IDS)):
         routes = provider_entries("apif", purpose=purpose)
         assert routes.keys() - legacy.keys() == added
-        assert not UNREVIEWED_IDS & routes.keys()
+        assert not (UNREVIEWED_IDS | INDEX_ONLY_IDS) & routes.keys()
     assert APPROVED_IDS & set(daily_codes("apif")) == OPENED_IDS
     for code in APPROVED_IDS:
         route = registry["providers"]["apif"][code]
@@ -83,6 +85,11 @@ def test_reviewed_ids_enter_only_backfill_without_inventing_access():
         route = registry["providers"]["apif"][code]
         assert route["status"] == "candidate"
         assert route["daily"] is False and route["backfill"] is False
+    for code in INDEX_ONLY_IDS:
+        route = registry["providers"]["apif"][code]
+        assert (route["status"], route["mode"]) == ("verified", "index_only")
+        assert route["config"]["index_only"] is True
+        assert route["daily"] is False and route["backfill"] is False
 
 
 @pytest.mark.parametrize(
```

新测试 `tests/test_t256_index_only_leagues.py`，192 行、6,605 字节，SHA-256 `61ae037b0424ecc6e0fb726529e084a057664e9c54233ca36dd0ab392803f36b`。

```python
"""T256: 英冠, 法乙 and 巴甲 get fixture links and technical details, never imported matches."""

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from zucai.cloud_identity_probe import identity_codes
from zucai.db import get_engine, init_db, session_scope
from zucai.league_registry import provider_entries
from zucai.models import ApifFixtureIndex, Match, Result, Team
from zucai.sources.api_football import ApiFootball
from zucai.sources.base import RawStore
from zucai.stats_context import refresh_context
from zucai.stats_schedule import (
    empty_cursor,
    index_units,
    injury_units,
    match_units,
    plan,
    unsupported,
)
from zucai.stats_storage import link_archive

NOW = datetime(2026, 12, 28, 6, tzinfo=UTC)
CODES = {"40", "62", "71"}


def approved(name):
    return dict(
        name=name,
        canonical=name,
        status="approved",
        binding_scope=dict(leagues=["英冠", "法乙", "巴甲"], category="club/men/senior/first"),
        evidence=[dict(kind="offline_test")],
        approved_by="offline-test",
        approved_utc="2026-12-28T00:00:00Z",
        approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1",
    )


def season_page(league_id, kickoff):
    row = dict(
        fixture=dict(
            id=9001,
            date=kickoff,
            timestamp=int(datetime.fromisoformat(kickoff).timestamp()),
            status=dict(short="FT"),
        ),
        league=dict(id=league_id, season=2026, round="Regular Season - 5"),
        teams=dict(home=dict(id=11, name="Home"), away=dict(id=12, name="Away")),
    )
    return dict(
        get="fixtures",
        parameters=dict(league=str(league_id), season="2026"),
        errors=[],
        results=1,
        paging=dict(current=1, total=1),
        response=[row],
    )


def stored_match(tmp_path, league, kickoff):
    """One finished match from another source, and names approved for its two provider IDs."""
    aliases = tmp_path / "config/team_aliases/api_football.json"
    aliases.parent.mkdir(parents=True)
    aliases.write_text(json.dumps({league: {"11": approved("主队"), "12": approved("客队")}}))
    database = tmp_path / "feeds.db"
    engine = get_engine(database)
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all([Team(id=1, name="主队", aliases=[]), Team(id=2, name="客队", aliases=[])])
        session.flush()
        session.add(
            Match(
                match_id="fd:own-1",
                source="fd",
                league=league,
                home_team_id=1,
                away_team_id=2,
                kickoff_utc=kickoff,
                status="finished",
            )
        )
        session.flush()
        session.add(Result(match_id="fd:own-1", home_goals=2, away_goals=1))
    return database, engine, aliases


def save_season_page(tmp_path, league_id, kickoff):
    return RawStore(tmp_path / "raw").save(
        "api-football",
        "fixtures",
        json.dumps(season_page(league_id, kickoff)).encode(),
        "json",
        captured_at=NOW,
        url=f"https://v3.football.api-sports.io/fixtures?league={league_id}&season=2026",
        status_code=200,
    )


LEAGUES = [
    (40, "英冠", "2026-12-12T15:00:00+00:00"),
    (62, "法乙", "2026-12-14T19:45:00+00:00"),
    # A calendar-year season: February still belongs to 2026.
    (71, "巴甲", "2026-02-04T22:00:00+00:00"),
]


@pytest.mark.parametrize("league_id,league,kickoff", LEAGUES)
def test_season_page_links_the_stored_match_and_queues_every_detail(
    tmp_path, monkeypatch, league_id, league, kickoff
):
    database, engine, _ = stored_match(tmp_path, league, kickoff)
    monkeypatch.setattr("zucai.stats_context.CONFIG_ROOT", tmp_path / "config")
    save_season_page(tmp_path, league_id, kickoff)

    assert refresh_context(database, tmp_path / "raw", lambda path: "fixture://" + path.name) == (
        1,
        0,
    )
    with session_scope(engine) as session:
        row = session.scalars(select(ApifFixtureIndex)).one()
        assert (row.match_id, row.league, row.provider_league_id, row.season) == (
            "fd:own-1",
            league,
            league_id,
            2026,
        )
        assert session.scalars(select(Match.match_id)).all() == ["fd:own-1"]
    engine.dispose()
    selection = plan(None, None, None, NOW)
    queued = [
        (item["league_id"], item["fixture_id"], item["endpoint"])
        for item, _ in match_units(
            database, selection, NOW, daily=True, phase="tail", batch_order=True
        )
    ]
    details = ("statistics", "events", "lineups", "players")
    assert queued == [(league_id, "9001", key) for key in details]


@pytest.mark.parametrize("league_id,league,kickoff", LEAGUES)
def test_backfill_run_links_its_season_page_too(tmp_path, league_id, league, kickoff):
    """The one-off backfill takes link_archive, which is given no league table."""
    database, engine, aliases = stored_match(tmp_path, league, kickoff)
    engine.dispose()
    page = save_season_page(tmp_path, league_id, kickoff)
    assert link_archive(
        database,
        page,
        league_id=league_id,
        season=2026,
        aliases_path=aliases,
        raw_location="release:test/page.zip#page.json",
    ) == dict(linked=1, unchanged=0, rejected=0)


def test_scores_and_schedules_never_come_from_this_provider(tmp_path):
    for purpose in ("daily", "backfill"):
        assert not CODES & provider_entries("apif", purpose=purpose).keys()
    for identity in (False, True):
        client = ApiFootball(quota_path=tmp_path / "quota.json", identity_only=identity)
        assert not CODES & client.leagues.keys()
        client.session.close()
    for code in sorted(CODES):
        with pytest.raises(ValueError, match="identity 仅支持"):
            identity_codes(code)


def test_first_backfill_is_twelve_season_pages_and_nine_injury_seasons():
    selection = plan("40,62,71", "2023-2026", "index,injuries", NOW)
    assert [(row["league_id"], row["season"]) for row in index_units(selection)] == [
        (league_id, season) for league_id in (40, 62, 71) for season in range(2023, 2027)
    ]
    asked = [
        (row["league_id"], row["season"])
        for row in injury_units(selection)
        if unsupported(row, empty_cursor()) is None
    ]
    assert asked == [
        (40, 2023),
        (40, 2024),
        (40, 2025),
        (40, 2026),
        (62, 2023),
        (62, 2025),
        (71, 2024),
        (71, 2025),
        (71, 2026),
    ]
```
