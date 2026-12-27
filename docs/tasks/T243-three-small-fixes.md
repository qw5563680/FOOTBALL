# T243 三处小毛病一张单：停售后日报的 14 场选号、闲连接（GitHub 卡两分钟、数据接口白问一次）、伤停名单两个键的先后

## 来源

- 三处都记在任务表 #228 的小毛病清单（评论 7971858441）「上线前修」一栏：C91、C92、C25。
- 所有者定过的规矩：「全部修完再上线」「遇到问题要一次性修复好，不要碰到一个问题修一个问题，到后面只会累计越来越多的问题」。本单所有者还没看过：先讲，他说看懂了、再说「做 T243」才开工。
- C91、C92 是审查窗口看出来的（12-26、12-27），C25 是早先核对时记下的。Claude 12-27 对着主干 `c4d8997a` 的程序和日志逐处核过；审查窗口 12-27 又在它自己的副本上把三处的改法真做了一遍（参考改法见文末「附二」）。12-27 下午审查窗口又查出 C92 在数据接口那条线上也有，并进第 2 处（见那一处「数据接口那一条线」，参考改法见「附三」）。哪些是 Claude 自己试的、哪些是审查窗口试的、哪些只是读程序，各处写明。
- `AGENTS.md`：「问题一次找全、一次修好」。三处各自的同类都查了，写在各处「同类」里；没放进本单的见「不做」。

## 大白话

1. **停售以后再出的日报，把这一期按时发出去的选号换掉了（C91）**：14 场那一段本来写着每场选什么、任九怎么买、「已确认赶上停售」；停售以后再出一份日报，这一段变成 14 行「无冻结概率」「无法确认赶上停售」。预测、存档、记分都没事，是日报这一处比名单时多比了一格「这一场已截止」。改成：停售以后不比这一格。
2. **补采每存一遍数据，有一次去 GitHub 取东西卡满 120 秒才重来（C92）**：卡住的是「把自己上一遍刚传上去的文件再下回来核对」那一步；那条连接闲了四五分钟，再用就卡住（为什么卡是推断，没证实）。两手都改：刚传上去的文件在本机留一份，不用再下；闲了超过 60 秒的连接不再用，换一条新的。问数据接口的那条连接是同一个毛病：存一遍的工夫它也闲着，在亚马逊的机器上存完以后头一次问接口就断：断在人员页是白问一次（算一次额度，那一页晚一天才重问），断在比赛页是整趟补采当场停（12-25 第 183 次补采就这样早停了）；同样改成闲过 60 秒先换新的。
3. **伤停名单文件里两个键谁先谁后，没定种子时是随机的（C25）**：线上正常的班次是稳的；我们自己断网重跑、没定种子的时候，同样的内容写出来的字节会不一样，核对时没法逐字节比。改成照字母排好再写。线上存的文件一个字不变。

这三处都不改模型、不改预测的数。

## 怎么交

- 分支 `codex/T243-three-small-fixes`，标题 `【AI交接】T243: 三处小毛病（停售后日报的 14 场选号、闲连接、伤停名单字段先后）`。
- 开工：本单合并进主干、所有者说「做 T243」。不用等别的单。
- 一张单一个 PR，**一处一个提交**（提交说明里写是哪一处；第 2 处的 GitHub 那条线和数据接口那条线放一个提交或者分成两个都行），测试跟着各自那一处的提交走。
- 做的时候发现范围要变、或者哪一处做不到：停下来在 PR 里说明，由所有者定。
- 交审时把「验收标准」甲那张表填好贴在 PR 上，一处一行；哪一处没有证据，那一处不算过。
- 合并前核对归核对窗口（验收丙）。不改工作流文件，DeepSeek 能合并。
- **合并以后要派一班确认运行**（`operation=daily`，核对窗口派，派之前、派之后都看队列）：第 3 处在出预测那一步里，第 2 处在每天那条链采技术数据那一步和补采里，第 1 处在出日报那一步里。
- 能不能退回：能整张退回。三处都不改存进去的东西的样子：第 3 处写出来的先后和线上现在存的一样；校验是照「有哪些键」比的（`absences.py` 第 110–111 行 `value.keys() == fields`），不看先后。
- 改的文件：`src/zucai/sfc_digest.py`、`src/zucai/stats_release.py`、`src/zucai/stats_rows.py`、`src/zucai/stats_people_rows.py`、`src/zucai/sources/api_football.py`（只加「闲过 60 秒换连接」那十来行）、`src/zucai/absences.py`（只改第 420 行）、对应的测试、`docs/ARCHITECTURE.md`（写到的地方跟着改）。不加命令行子命令，不改表结构，不改工作流文件。`docs/tasks/` 下的任务单 Codex 一个字不用动。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会和别的单子改到同一个文件**：开着的 #542、#545、#546、#548、#549、#550、#551、#388（草稿）里，没有一张动 `sfc_digest.py`、`report/sfc.py`、`stats_release.py`、`stats_rows.py`、`absences.py` 和下面点到名的那几份测试（Claude 12-27 对着各 PR 的文件清单查的）；`stats_people_rows.py` 只有草稿 #388 也改，谁后合并谁先把主干并进来。#548（T238）只动 `stats_batch.py`，本单不碰它。`t164_daily.py`（#546 和草稿 #388 在改）本单不碰。`sources/api_football.py` #542 也改：它在这个文件里只加一行（加在第 526 行后面，`ApiGame(...)` 里填 `season`；另一行加在 `sources/api_common.py` 第 41 行后面），离本单动的第 95–130、195–217 行远；审查窗口把附二、附三（新版）叠着和 #542 的头 `b68a6a54`、#548 的头各试合一遍，合得上（树 `818ea6e1ed96e056a2704aafe9c4e609fd5746b5`、`3f7af22a0685f62719bf64fc9a16106df52cd8a4`，它的话）；附三换测试文件以前，它和另外几张开着的（#545、#546、#549、#550、#551、#552、#553）也各合过一遍，干净（程序那一段两版一字不差）。#542 合并以后把主干并进来一次。`docs/ARCHITECTURE.md` 有 #542、#545、#546、#548、#549、#550、#388 也改，后交审的先把主干并进来。写好没开工的单子：T244（工作流和它的测试）、T237-1b（并队那几份）、T225-1（体检、积分榜、工作流）都不碰这几份。
2. **单子里的数和程序自己出的数是不是同一种数法**：本单没有要对的数。体检（`python -m zucai.predict.goal_pricing.health_check`）各节的数**一个都不许变**：第 3 处动的 `absences.py` 在新模型读数据的那条路上，但写出来的文件和线上现在存的逐字节一样。本单不改体检程序；核对窗口比出「每天出预测那一步的产出，主干和 PR 头逐字节相同」（验收丙第 3 条），体检读到的东西就一样，不另跑体检。
3. **实现者拿不拿得到同一份数据**：三处的测试都只用假数据，不用还原库。第 1 处核对用的旧日报和冻结报告都在数据分支的归档里，核对窗口和审查窗口都拿得到。

## 第 1 处：停售以后日报的 14 场那一段（C91）

**现状**（主干 `c4d8997a`）

- `src/zucai/sfc_digest.py` 的 `_issue_lines`（第 325 行起）第 348–353 行：`requires_frozen_lineup(issue, check, end, now)` 为真时，只留下「报告里的名单」和「刚抓到的名单」一样的冻结报告。两边都调 `fixture_lineup(...)`、用默认的 `include_state=True`，也就是把每一场「已截止」（`source_ended`）那一格也比进去（`report/sfc.py` 第 577–598 行，那一格在第 595 行）。
- `requires_frozen_lineup`（`report/sfc.py` 第 601–610 行）三种情形为真：名单来自澳客；有官方核对记录；停售前名单里有欧国联的场次。
- 停售以后，来源那边把场次标成已截止（`sources/sfc.py` 第 736、859 行写这一格），停售前冻结的报告里这一格都是「没截止」，一份报告都对不上，这一段就写成「无冻结概率」「无法确认赶上停售」「本期不展示任九复式」。
- 例子：12-26 23:38 那份日报（#287 评论 8071987744），26189 期 22:30 停售，14 行都是「无冻结概率」（Claude 看过这份日报）。审查窗口的数（Claude 没重算）：最近 34 天里，每天最后一份日报有 4 天这样（12-20、12-21、12-22、12-26）；它在副本上把这一格整个去掉试过，选号、任九、「已确认赶上停售」都回来。
- 别处早就不比这一格：记分板 `scoreboard/sfc.py` 第 143–144 行、日报里结算那几行 `sfc_digest.py` 第 594、601 行，都写着 `include_state=False`。这是 T87（提交 `23259c6fb`）定的；测试 `tests/test_t87_pick_nine_settlement.py` 第 152–173 行钉着：换了主队不认，只是标成已截止照认。所以今天是同一期、同一份报告，记分板认、结算那几行认，14 场那一段不认。
- 停售以前比这一格是有用的：`report/sfc.py` 第 330–338 行，欧国联的场次停售前就标成结束的，那一场的赛前预测作废。所以不能把这一格整个去掉。

**同类**：`fixture_lineup` 全仓 6 处调用（`scoreboard/sfc.py` 第 143、144 行，`sfc_digest.py` 第 350、352、594、601 行），用默认值的只有第 350、352 行这一对。别处没有。

**要改成**

1. 停售以后，第 350、352 行比名单时不比「已截止」那一格（`include_state=False`）；场序、主队、客队、开球时间这些照比。「停售以后」＝第 334 行那个 `end` 有值，并且 `_timestamp(end) <= now`。
2. 停售以前、或者没有停售时间：和现在一模一样（照比这一格）。
3. `requires_frozen_lineup`、`fixture_lineup`、记分板、结算那几行都不动。同一个函数里别的条件（来源是不是同一家、正式模型对不对、官方对阵冲突、是不是截止前发布）一个不动。
4. 新加测试（名字 Codex 定），四种情形：
   - a. 停售以后，当前名单 14 场都标成已截止、冻结报告里都没标：这一段有每场的选号、有任九复式、写「已确认赶上停售」，没有「无冻结概率」。
   - b. 停售以后，当前名单换了一支主队：和现在一样不展示，写的字和现在一样。
   - c. 停售以前，当前名单有一场标成已截止、冻结报告里没标：和现在一样不展示。
   - d. 没有停售时间：和现在一样。
5. 现有测试一条不用改、全过。和这一处有关的：`tests/test_t87_pick_nine_settlement.py`、`tests/test_sfc_report.py`、`tests/test_t52_digest.py`、`tests/test_sfc_publication.py`、`tests/test_sfc_mapping_disclosure.py`、`tests/test_sfc_daily.py`、`tests/test_t122_sfc_publication.py`、`tests/test_t106_placeholder_coverage.py`。Claude 12-26 把「整个去掉这一格」的改法放进主干的副本，断网跑了全套测试：没过的清单和没改的主干逐行一样（都是 Claude 沙箱环境的事），也就是没有哪条现有测试钉着「停售以后也要比这一格」。本单这个只管停售以后的改法，Claude 没试；审查窗口 12-27 在副本上做了（它试的）：12-20、12-21、12-22、12-26 四天停售以后那一班，14 场「无冻结概率」变成 0 场；12-26 停售以前那一班，改前改后一字不差；和这一处有关的测试文件全过、一条没改；整套没跑。

## 第 2 处：闲连接——GitHub 那条卡满 120 秒、数据接口那条白问一次（C92）

**现状**（主干 `c4d8997a`）

- `src/zucai/stats_release.py` 的 `ReleaseStore`：第 187 行建一个 `requests.Session()`，从头用到尾。第 193–240 行 `_request`：每次请求 `timeout=120`（第 213 行）；只有 GET 会重试，隔 2、5、10 秒（第 28、219 行）；不是 GET 的不重试（第 218 行的注释：POST 可能已经成功了）；重试那行日志在第 232 行。子类 `artifact_github.OriginalsStore`（第 97 行）、`job_technical._PublicAttachments`（第 31 行）走的是同一个 `_request`。
- 证据：补采第 197 次（运行 51934804463 的 `collect` 任务 160571907864，日志里 `Region: us-west-2`）。Claude 12-27 重新下了这份日志数的：「GitHub 读取遇到 ReadTimeout，2 秒后重试」8 行；其中 7 行都出在一遍 `publish_rows` 结束之后正好 124 秒（那几遍 `publish_rows` 各用 272–279 秒），另 1 行出在第二遍 `publish_rows` 开始之后 327 秒。同一份日志里「API-Football 网络请求失败」0 行——这不说明数据接口那条线没事：这种失败日志里不印，只进清单的计数，见下面「数据接口那一条线」。早上第 193 次（机器在 centralus）的日志里一行超时都没有。
- 推断（审查窗口的，没证实）：那条连接闲了几分钟，中间的网络设备悄悄把它断了，程序不知道、接着用，就等满 120 秒。Claude 看到的和它对得上：卡的都是闲了四分半钟以上之后的头一次请求。审查窗口 12-27 在本机搭了个假服务（连接闲久了就悄悄不理人）试过（它试的，超时缩成 2 秒）：主干卡到超时、写一行 `ReadTimeout`；加了「闲过 60 秒先换连接」以后一次不卡。
- 卡住的是哪个请求（审查窗口 12-27 找到的；程序那几行 Claude 对过，「存三遍」是它试的）：每存一遍，都要把上一遍的分片拿来核「旧行没丢」。人员档在 `stats_people_rows.py` 第 220 行（`_verify_previous` → 第 110–122 行 `_read_rows`：缓存 `shard_cache` 里没有就从 GitHub 下），技术数据行包在 `stats_rows.py` 第 597 行（`_download_shards`，第 226–229 行同样）。可上一遍传完以后（`stats_people_rows.py` 第 226 行、`stats_rows.py` 第 632 行）没往缓存里放，所以每一遍都把自己刚传上去的文件再下回来。它拿测试里的假 Release 存了三遍、每遍都有新行：第 2、3 遍人员档各下回 3 份、行包各下回 1 份；真归档里人员档三份一共 37.7 MB（它的数）。和日志对得上：7 行超时出在 `publish_rows` 结束后三四秒那次人员档下载上，另 1 行出在第二遍 `publish_rows` 里那次行包下载上；上传从来没卡过。
- 更坏的情形（读程序得出的，没碰到过）：闲了以后的头一次请求要是上传或者改名（不是 GET），不重试，等满 120 秒就整步失败。
- T238（#548）装上以后，补采两遍之间要隔 15 分钟，闲的时间更长。

**同类**：全仓从头用到尾的 `requests.Session()` 有三处：`stats_release.py` 第 187 行（本处）、`sources/api_football.py` 第 95 行（数据接口，每次 30 秒超时；12-27 下午查出同样的毛病，补进本单，见下面「数据接口那一条线」）、`sources/okooo_sfc.py` 第 60 行（一班里只用一小会儿，没有证据，本单不动，见「不做」）。「刚传上去又下回来」的同类：审查窗口说每一遍存档只有这一类读取（它拿假 Release 存三遍数的），Claude 没另查。

**要改成**

1. `ReleaseStore._request` 发请求以前看一眼：要去的这个主机（`api.github.com`、上传的、下载的，各算各的），上一次请求结束到现在超过 60 秒，就不再用旧连接，换新的再发。60 写成模块里一个常数；钟要能在测试里换掉。头一次请求不算闲。
2. 换的时候记一行 INFO 日志，写明闲了多少秒（比如「GitHub 连接闲置 281 秒，换新连接」），合并以后好对。
3. 做法 Codex 定。参考：`requests.Session.close()` 会清掉连接池（所有主机的），session 还能接着用、下一次请求自己建新连接。Claude 在 requests 2.34.2 上连本机的小服务试过：关之前两次请求走同一条连接，关之后换了一条新的，新的接着复用。审查窗口头一版只记一个时间、不分主机；它后来在本机搭了三个假主机（接口、上传、附件；闲久了就不理人）对比（它试的）：照补采存一遍的真顺序，两种记法都不卡；上传一直没停、另外两个主机闲久了再去下载时，只记一个时间的还是卡，分主机记的不卡。所以本单要分主机记（文末参考改法第二版就是分主机的）。
4. **刚传上去的分片在缓存里留一份**：`publish_people_rows`（`stats_people_rows.py` 第 226 行）和 `publish_rows`（`stats_rows.py` 第 632 行）每传完一个分片，要是给了 `shard_cache`，就在里面留一份，名字照读的那一边认的 `<sha256>.jsonl.zst`；已经有了就不动；没给 `shard_cache` 的和现在一样。硬链接还是复制 Codex 定，但缓存和产出目录不在同一个盘时也要行。读的那一边一个字不动：缓存里的文件照样要对大小和 SHA-256（`stats_people_rows.py` 第 121 行、`stats_rows.py` 第 229 行），上传时 GitHub 回的指纹本来也比过（`stats_release.py` 第 514–520 行），所以核旧行没有放松。产出的清单、分片名字、指纹和现在逐字节相同。
5. 不动的：120 秒超时、2／5／10 秒重试、只有 GET 重试、`self._api.request` 那一层额度记账、请求头和令牌的处理、`_PublicAttachments` 的 `trust_env`。
6. 新加测试（换连接的并进 `tests/test_t227_release_retry.py` 或另开一份，留缓存的放哪 Codex 定）：
   - a. 两次请求隔 59 秒：不换。
   - b. 隔 61 秒：先换、后发，日志有那一行。
   - c. 头一次请求：不换。
   - d. 甲主机一直在用、乙主机闲了 61 秒：去乙主机之前换。
   - e. GET 和不是 GET 的都一样。
   - f. 用假 Release 存三遍、每遍都有新行：第 2、3 遍一份分片都不用下载（人员档、行包都算）；没给 `shard_cache` 时和现在一样。
   - 现有的 `tests/test_stats_release.py`、`tests/test_t227_release_retry.py`、`tests/test_t217_shootout_packages.py`、`tests/test_t168_model_packaging_workflow.py`、`tests/test_t153_technical_callers.py`、`tests/test_t143_pregame.py`、`tests/test_stats_batch.py` 一条不用改、全过；用到 `publish_rows`（主干上 23 份测试文件）、`publish_people_rows`（3 份）的现有测试同样。
7. `docs/ARCHITECTURE.md` 第 1009 行讲重试的那一段后面补一句这条规矩。

**数据接口那一条线（12-27 下午补进来；审查窗口查出来的）**

现状（主干 `c4d8997a`）

- `sources/api_football.py` 第 95 行建一个 `requests.Session()`，一次补采从头用到尾。补采用的 `StatsClient`（`stats_client.py` 第 72 行）是 `ApiFootball` 的子类，发请求走的是同一个 `_send`（第 195 行起）。第 212–217 行：请求失败就报「API-Football 网络请求失败，已计入本地配额」，算 1 次额度，不重试。
- 证据（审查窗口 12-27 把存过两遍以上的补采全数了一遍，一共 12 次；每次读它最后一遍存的清单 `feed_manifest.json` 的 `collection.stats_tail`，机器在哪照日志第 8 行 `Region:`。带 * 的三次 Claude 自己又读了一遍清单和日志，一样）：

  | 在哪家的机器 | 补采（存了几遍） | 存完以后头一次请求 | 断了 |
  | --- | --- | --- | --- |
  | 亚马逊 `us-west-2` | 第 177 次（19）、183 次（2）*、197 次（8）* | 26 次 | 26 次 |
  | Azure | 第 154 次（2）、168 次（8）、170 次（3）、175 次（31）、176 次（7）、181 次（15）、184 次（6）、193 次（15）、203 次（30）* | 108 次 | 0 次 |

  「存完以后头一次请求」＝存的遍数减一。第 183 次断的是比赛整批页，另外 25 次断的是人员页。各次最后一份清单的数据提交：177 `539fb212`、183 `cd2c2b76`、197 `47774571`、154 `194910b6`、168 `ffd184f9`、170 `24c2b6a5`、175 `74fda78c`、176 `f5ee5972`、181 `e65a2990`、184 `128cc45b`、193 `59b257c7`、203 `6da67482`。
- 多常见（审查窗口数的）：第 140 次以后跑过 4 分钟以上的补采 43 次，42 次有日志，落在亚马逊机器上的 8 次（第 141、142、150、162、177、183、185、197 次），差不多五次里一次。
- 亚马逊机器上每存完一遍就断一次，Azure 上一次都没有。核对窗口拿第 197 次存下的回答演练时看到的也是「每存完一遍，头一次人员页请求连接失败」（它的话，#548 评论 8113438420）。清单里只有个数、没有原因。
- **这种失败日志里不印**：第 197 次 `collect` 的日志里「网络请求失败」0 行，清单里 `people.error` 是 7。第四稿照日志写过「数据接口 0 次失败」，是量法不对。以后数这个只看清单。
- 代价分两种：
  - 断在人员页：白费 1 次额度，那支队那一样要隔天再问（`stats_people_queue.py` 第 156–163 行 `Attempt.due`：头一次失败隔 1 天，接着再失败隔 2 天、4 天，最多 7 天）。
  - 断在比赛整批页（20 场一批）：**整趟补采当场停**（`stats_batch.py` 第 996–999 行，`tail_stop` 记 `collection_failed`）。真出过：第 183 次补采（`51698926849`，12-25，亚马逊 `us-west-2`），头一遍存完（北京 09:32 推上去）紧跟着的第 51 次请求断了，整趟停掉（清单里 `requests` 51、`tail_stop` `collection_failed`，Claude 读过）；审查窗口算的是离到点还有 46 分钟。清单 C46 记的唯一那一次就是它。
  - T238（#548）装上以后存的遍数少了，断的次数跟着少，但不会没有：落在亚马逊机器上、又正在补比赛页的那一趟，还是存完头一遍就停。

要改成

8. `ApiFootball._send` 每次发请求以前看离上一次用这条连接多久：超过 60 秒，先把旧连接关掉再发，记一行 INFO「接口连接闲置 N 秒，换新连接」。60 写成这个模块自己的常数；钟要能在测试里换掉；头一次请求不算闲；**失败的那一次也算「用过」**。
9. **第 212–217 行失败以后怎么办一个字不动**：照旧当场报错、算 1 次额度、不重试（重试是清单 C46 的事，见「不做」）。额度记账、限速、请求头、30 秒超时都不动。
10. session 是外面传进来、还包了一层的（`cloud_catalogue_backfill.py` 第 201–209 行 `_Session`，`__getattr__` 把 `close` 转给里面那个）照样要行。
11. 新加测试（参考「附三」里的 `tests/test_api_football_idle.py`）：
    - g. 正好隔 60 秒：不换；隔 61 秒：先关、后发。
    - h. 刚失败过的那一次算「用过」：离上一次成功已经超过 60 秒、离那次失败只有几秒的请求，不换连接；失败那次照旧报「已计入本地配额」、算进请求数。
    - i. 拿 `StatsClient` 走一遍：闲 30 秒不换、闲 500 秒换，日志正好一行「接口连接闲置 500 秒，换新连接」。
    - 用到这个客户端的现有测试一条不用改、全过（审查窗口把 76 份这样的测试文件连新的一起跑过：1,319 过、0 不过，那一轮是测试文件换成三条以前跑的，程序那一段没变；整套没单跑）。

## 第 3 处：伤停名单 `evidence` 两个键的先后（C25）

**现状**（主干 `c4d8997a`）

- `src/zucai/absences.py` 第 29–30 行：`PAGE_FIELDS` 是个集合，`APIF_EVIDENCE = PAGE_FIELDS - {"collected_utc"}` 也是集合；第 420 行照集合的先后拼每条缺阵记录的 `evidence`。集合里是字符串，先后跟着 Python 启动时的种子走。存档照字典的先后原样写盘（`forecast_archive.py` 第 59 行，没有排序）。
- 线上正常的班次是稳的：这一份是算新模型的那个子进程拼的（`predict/goal_pricing/formal.py` 第 322 行），那个子进程定死了种子 0（`cloud_predict.py` 第 446 行），拼出来总是 `raw_location` 在前。审查窗口数过 12-24 到 12-27 的 63 份 `absences.json`（它的数）：带出处的 42 份，先后全是 `raw_location`、`raw_sha256`。Claude 看了第 582 班的三份：带出处的两份（41 条、27 条）也都是这个先后。
- 主进程里还有一条后备的路（`cloud_predict.py` 第 1188–1203 行，子进程没交回这一份时才走），主进程没定种子。这是读程序得出的，没碰到过。
- 我们自己断网重跑、没带 `PYTHONHASHSEED` 的时候看得见：Claude 12-27 试过（只导入、不读库），种子 0、4、5 是 `raw_location` 在前，种子 1、2、3 是 `raw_sha256` 在前。这时候两遍跑出来的 `absences.json` 没法逐字节比（T203 第 56 行就为它写过「按解析后的内容比，或者两遍用同一个种子」）。
- 不影响预测；线上存档的指纹也不受影响（小毛病清单 C25 那一行原来写「存档指纹对不上」，不准，Claude 改）。

**同类**（Claude 读主干看到的同一种写法；都没放进本单，见「以后要补」）

- `predict/goal_pricing/t164_daily.py` 第 90–96 行：`fields` 是集合，照它的先后往每一行里加键。Claude 试过这个集合的先后随种子变；它也在定了种子 0 的那个子进程里跑，线上是稳的。
- `predict/goal_pricing/t164_expected_lineup.py` 第 228 行、`predict/goal_pricing/t164_players.py` 第 858 行：先后跟着集合走，带不带得进存档没查。

**要改成**

1. `absences.py` 第 420 行：照字母排好再拼（`sorted(APIF_EVIDENCE)`），也就是 `raw_location` 在前、`raw_sha256` 在后，和线上现在存的一样。**只改这一行**。第 30 行 `APIF_EVIDENCE` 不要改成排好的列表或者元组：第 110–111 行 `_record_keys` 是 `value.keys() == fields`，第 590 行拿它和键比相等，换成元组就永远不等，每一份伤停附件都核不过。
2. 新加一条测试：`evidence` 的键先后是 `raw_location`、`raw_sha256`，换种子也一样（直接断言先后，或者两个种子不同的子进程各拼一次、字节相同，Codex 定）。现有测试一条不用改、全过（用到 `make_apif_document` 的有 `tests/test_t112_digest_absences.py`、`tests/test_t148_goal_pricing_daily.py`、`tests/test_t148_injury_scope.py`、`tests/test_t149_goal_pricing_formal.py`、`tests/test_t151_absences.py`、`tests/test_t152_digest_wording.py`、`tests/test_t203_kickoff.py`）。
3. 不回头改已经存进归档的旧文件。

## 不做

- **C86（日报「××那班技术数据没存上」那句存上了也不消）**：要改 `stats_batch.py`，T238（#548）正在大改这个文件，等它合并以后另出。
- **C30（两份报告默认的标签词不一样）**：和 C31（顶班的旧模型）一起办。
- **C99（查「Windows 步骤脚本只许 ASCII」的旧测试，同名步骤只查到一段）**、**盘快满了写进日报**：都要等 T244 合并，它会动同一份测试、盘还剩多少也要靠它量出来。
- **`sources/okooo_sfc.py` 的连接**：一班里只用一小会儿，没有证据说它也卡，不动。
- **数据接口请求失败以后重试**（清单 C46：`sources/api_football.py` 第 212–217 行不重试、`stats_batch.py` 第 989–998 行把整趟停掉、老测试 `tests/test_t173_tail_queue.py` 的 `test_whole_batch_connection_failure_still_stops_before_people_and_history` 钉着这个做法）：本单不动，另出单。
- 不改 120 秒超时，不改重试几次、隔多久。
- 不回头改已经存进归档的旧文件。
- 不改 `requires_frozen_lineup`、记分板、结算。
- **「换两个种子各跑一遍每天出预测那一步、全部产出逐字节比」这个找全的办法，本单不做**：线上算这些文件的子进程定死了种子，换种子只在我们自己重跑时才有差别；为它专门跑两遍整步不值。记进「以后要补」。

## 验收标准

### 甲 Codex 交审时填（贴在 PR 上）

| 处 | 提交号 | 新加的测试（文件、名字） | 证据 |
| --- | --- | --- | --- |
| 1（C91） | | 四种情形各一条 | 四条都过；点到名的八份现有测试没改、全过 |
| 2（C92） | | GitHub 那条线六种情形（a–f）各一条；数据接口那条线三条（g–i） | 九条都过；点到名的七份、用到 `publish_rows`、`publish_people_rows` 的和用到接口客户端的现有测试没改、全过 |
| 3（C25） | | 键的先后固定 | 新测试过；点到名的七份现有测试没改、全过；只改了第 420 行 |

另贴：`pytest -q` 和 `ruff check src tests`、`ruff format --check src tests` 的实际输出。

### 乙 DeepSeek 审查

照 PR 上任务单窗口贴的清单一条一条跑，输出原样贴出来。重点：第 1 处停售以前的行为一个字没变；第 2 处没动超时和重试、读缓存的那一边没动，数据接口那条线第 212–217 行失败以后怎么办没动；第 3 处只改了第 420 行、第 30 行还是集合；三处都没碰「不做」里的东西。

### 丙 核对窗口合并前核对

1. 第 1 处：拿 12-20、12-21、12-22、12-26 四天各自最后一份日报当时的归档，在 PR 头上重出日报（审查窗口 12-26 在副本上这样试过；怎么重出的写在核对结论里）：14 场那一段有选号、有任九、写「已确认赶上停售」，选号和那一期停售前最后一份日报逐场相同；日报别的段落和主干出的逐字节相同。
2. 第 1 处：另挑两天「最后一份日报出在停售以前」的，PR 头和主干出的日报逐字节相同。
3. 第 3 处：照平时比主干和 PR 头的办法（同一份库、同一批目标、同一个种子 0），每天出预测那一步的全部产出逐字节相同。
4. 第 2 处：断网演练一次——塞一个假钟，让连接「闲」过 60 秒，看到换连接那一行日志、请求照常发出去；GitHub 那条线和数据接口那条线各做一次。真连的效果只能合并以后看（戊）。
5. 第 2 处：同一份库在主干和 PR 头上各存一遍，产出的清单、分片名字和指纹一样。

### 丁 合并

- 三处都过、DeepSeek 没有没解决的「必须修」、核对窗口说可以、所有者点头。有一处没过就不合并。

### 戊 合并以后（Claude 核）

1. 确认运行那一班：六步的结论照实写；正式模型还是 `t148-v1`、参数指纹和上一班一样；这一班每一批的 `absences.json` 里 `evidence` 都是 `raw_location` 在前（和以前一样）。
2. 第 1 处：合并后头一份「出在某一期停售以后、还带着这一期 14 场那一段」的日报，那一段有选号、有任九、写「已确认赶上停售」。那几天没有这样的班次，就照实写等到了哪天。
3. 第 2 处：合并后的补采日志里，有「GitHub 连接闲置…换新连接」的行，没有「一遍存档结束后 124 秒」那种超时行；数据接口那条线：日志里有「接口连接闲置…换新连接」的行，那一次补采最后一遍的清单里 `collection.stats_tail.people.error` 为 0，或者有几次就照实写几次、各是什么（这种失败日志里不印，只看清单；不能再是「存的遍数减一」），`tail_stop` 不能是存完一遍紧跟着的 `collection_failed`。要等到至少有一次补采落在 `us-west-2` 的机器上才算数（机器在哪照日志第 8 行 `Region:` 写）；等到之前先发「Claude 验收」写明还差这一条，等到了再发回执。
4. 第 2 处要是留了缓存、换了连接还照样卡：说明推断不对，这一处不算修好，照实告诉所有者、重新查，不发「已完成」。

## 以后要补

- **为省事先放下的一件（记进任务表「埋点」）**：第 3 处的同类没有一次找全。`t164_daily.py` 第 90–96 行、`t164_expected_lineup.py` 第 228 行、`t164_players.py` 第 858 行这几处同样的写法没改；「换两个种子各跑一遍」的找全办法没做。留下的问题：我们自己重跑、没定种子的时候，新模型的附件里也可能有先后对不上的地方。怎么补：核对窗口下一次本来就要跑每天那条路的核对时，顺手换一个种子多跑一遍、逐字节比，有差别再出小单；`t164_daily.py` 那一处等 #546 合并后顺手改。上线前补完。
- 第 2 处「连接闲久了被悄悄断掉」是推断；12-27 下午审查窗口把存过两遍以上的 12 次补采全数了：数据接口那条线断不断只跟机器在哪家有关（亚马逊 26 次里断 26 次，Azure 108 次里 0 次）；中间到底是哪一段把连接断掉的，还是推断。留缓存那一手不靠这个推断（那个请求不发了）；换连接那一手管不管用，两条线都要等合并后的日志和清单（戊第 3、4 条）。
- T203 第 56 行那句「`absences.json` 的字节顺序会随种子变」，本单合并以后就过时了；T203 已经结项，不回头改，这里注一笔。

## 和别的单子的关系

- T87（任九复式）：定了「已截止是正常的收场标记，不算名单变了」，本单第 1 处把停售以后的日报也改成照这一条。
- T82：官方对阵冲突时不展示、原因怎么写，本单不动。
- T227：GitHub 读取的重试，本单不动重试，只在发请求以前加一道「闲久了换连接」。
- T238（#548）：补采两遍之间隔 15 分钟，闲连接更容易碰上；它新加的日志行「补采存档 段名 秒」可以用来对第 2 处修没修好。两张单不改同一个文件，谁先合并都行。要知道的一件：#548 装上、本单还没装的时候，落在亚马逊机器上又正在补比赛页的补采，存完头一遍就停（等于只干 15 分钟）；T238 验收里「满 45 分钟的补采」碰上这种班量不成，换一班量，不算它的错。本单最好赶在 T197 那一大批补采开始以前装好。
- T218-1（#542）：也改 `sources/api_football.py`（只加一行），#542 合并以后把主干并进来一次。
- 清单 C46（数据接口请求失败不重试）：它记的唯一那一次（第 183 次补采）根子是闲连接，本单修；「不重试」这件事本身本单不动，照旧另出单。
- T214（#546）：改 `t164_daily.py`，本单不碰这个文件。
- T170（草稿 #388）：也改 `stats_people_rows.py`，谁后合并谁先把主干并进来。
- T244：C99 和「盘快满了写进日报」等它。

## 附：写单时试做过的（脚本和数据交核对窗口）

- `seed_order.py`：断网、只导入，种子 0–5 各跑一次，打印 `evidence` 的键先后和 `t164_daily` 那个集合的先后。结果：`evidence` 两种先后都出现；那个集合 8 个名字，每个种子先后都不一样。
- `session_close_try.py`：断网，在本机起一个小服务，看 `requests.Session.close()` 前后是不是换了连接（requests 2.34.2）。结果见第 2 处「要改成」第 3 条。
- 第 197 次补采 `collect` 任务的日志（104,933 字节，SHA-256 `6776a92d863dafe9e4ba8d17ba5080e55ea011c1836ed1e1ff27bf94e6f508e9`）：数那 8 行超时各自离上一行多少秒。
- 12-26 的全套测试对比（第 1 处「整个去掉这一格」的改法）：主干副本和改过的副本，没过的清单逐行一样。
- 第 582 班三天的 `absences.json`（数据提交 `535c8f14`）：数 `evidence` 的键先后。
- 第 197、203 次补采最后一遍的 `feed_manifest.json`（数据提交 `477745711231d2c07435f1d21218156055fba1ad`、`6da674826387de62e407eb6a70cd3be887013a7f`）：读 `collection.stats_tail` 的 `checkpoints_committed` 和 `people`；两次 `collect` 日志第 8 行的 `Region:`。
- Claude 没试过的：第 1 处本单的改法；第 2 处的改法（只试了 `close()` 本身）；整套测试；体检。
- 审查窗口 12-27 的参考改法：原文在下面「附二」「附三」。Claude 对过 SHA-256、读过；12-27 下午把两份叠着套到主干 `c4d8997a` 的副本上，都装得上，附三动的两个文件 `ruff format`、`ruff check` 不报错。没有跑测试。附三后来换成三条测试的新版（12-27 14:34），同样对过指纹、叠着装过、`ruff` 过。第 183 次补采的清单（数据提交 `cd2c2b76bcd91e03bdfe6411ae1ffec280ebf871`）和日志 Claude 也读过。

## 附二：审查窗口的参考改法（第二版；给 Codex 当参考，不用照抄）

它在主干 `c4d8997a` 的副本上做的，五个文件，加 41 行、减 12 行；这段原文的 SHA-256 是 `77af89058e7c0966a6a321be6b9e6f62384de624cd3c10f8ddc4868eeb8b23a6`（末尾一个换行）。它说跑过和这几处有关的 94 份测试文件、1,494 条全过，旧测试一条没改，`ruff` 不报错；整套没跑，真连 GitHub 没试。它试出来的结果写在各处「现状」「要改成」里。留缓存那一处它用的是硬链接；本单另要求缓存和产出目录不在同一个盘时也要行（第 2 处「要改成」第 4 条）。

```diff
diff --git a/src/zucai/absences.py b/src/zucai/absences.py
index 5aad2e5..8f83d99 100644
--- a/src/zucai/absences.py
+++ b/src/zucai/absences.py
@@ -417,7 +417,7 @@ def _apif_side(match_id, side, features, page, run_id, default_reason):
             "status": APIF_STATUS[row["injury_type"]],
             "reason": row.get("reason"),
             "source": "apif",
-            "evidence": {key: page[key] for key in APIF_EVIDENCE},
+            "evidence": {key: page[key] for key in sorted(APIF_EVIDENCE)},
             "source_date": None,
             "collected_utc": page["collected_utc"],
             "run_id": run_id,
diff --git a/src/zucai/sfc_digest.py b/src/zucai/sfc_digest.py
index 4356f72..01987d8 100644
--- a/src/zucai/sfc_digest.py
+++ b/src/zucai/sfc_digest.py
@@ -347,9 +347,13 @@ def _issue_lines(
     ]
     source_choices = choices
     if requires_frozen_lineup(issue, check, end, now):
-        current = fixture_lineup(issue["snapshot"])
+        # Once the sale has closed, a match flagged as ended is not a lineup change.
+        open_sale = not end or _timestamp(end) > now
+        current = fixture_lineup(issue["snapshot"], include_state=open_sale)
         choices = [
-            (path, report) for path, report in choices if fixture_lineup(report["rows"]) == current
+            (path, report)
+            for path, report in choices
+            if fixture_lineup(report["rows"], include_state=open_sale) == current
         ]
     awaiting_formal = False
     if formal_model is not None and (not end or _timestamp(end) > now):
diff --git a/src/zucai/stats_people_rows.py b/src/zucai/stats_people_rows.py
index d3ee244..9c64748 100644
--- a/src/zucai/stats_people_rows.py
+++ b/src/zucai/stats_people_rows.py
@@ -15,6 +15,7 @@ from zucai.sources.base import _atomic_write
 from zucai.stats_archive import validate_asset
 from zucai.stats_people_store import PEOPLE_COLUMNS, migrate_people
 from zucai.stats_release import (
+    keep_uploaded,
     sha256,
     upload_checksums,
     upload_verified,
@@ -224,6 +225,7 @@ def publish_people_rows(database, out, *, release, tag, run_id, raw_archives=(),
                 pending.append((table, columns, target, count, sha))
         for table, columns, target, count, sha in pending:
             asset = upload_verified(release, tag, target)
+            keep_uploaded(shard_cache, asset, target)
             block["shards"][table] = dict(
                 asset, columns=list(columns), rows=count, content_sha256=sha
             )
diff --git a/src/zucai/stats_release.py b/src/zucai/stats_release.py
index 15d14b8..c33bc19 100644
--- a/src/zucai/stats_release.py
+++ b/src/zucai/stats_release.py
@@ -26,6 +26,7 @@ MAX_RELEASE_NUMBER = 99
 # Seconds between attempts after transport errors or HTTP 5xx.
 # The separate GitHub rate handler repeats only an explicit rejection.
 RETRY_WAITS = (2, 5, 10)
+IDLE_RECONNECT = 60
 NAME = r"[A-Za-z0-9][A-Za-z0-9_.-]*"
 GITHUB_HOSTS = {"api.github.com", "uploads.github.com"}
 LOG = logging.getLogger(__name__)
@@ -80,6 +81,16 @@ def upload_verified(release, tag, path):
     return want
 
 
+def keep_uploaded(shard_cache, asset, path):
+    """Leave a just-uploaded shard where the next checkpoint looks before downloading."""
+    if shard_cache is None:
+        return
+    kept = Path(shard_cache) / f"{asset['sha256']}.jsonl.zst"
+    if not kept.exists():
+        kept.parent.mkdir(parents=True, exist_ok=True)
+        kept.hardlink_to(path)
+
+
 def upload_checksums(release, tag, out, run_id, assets, *, kind="rows"):
     validate_tag(tag)
     validate_name(run_id)
@@ -185,6 +196,7 @@ class ReleaseStore:
         self.repository = repository
         self.token = token if token is not None else os.environ.get("GITHUB_TOKEN")
         self.session = session or requests.Session()
+        self._last_request = {}
         self.base = f"https://api.github.com/repos/{repository}"
         self._api = api if api is not None else GitHubApi()
         self._releases = {}
@@ -204,15 +216,24 @@ class ReleaseStore:
         headers.setdefault("Authorization", None)
 
         def send():
-            return self.session.request(
-                method,
-                url,
-                headers=headers,
-                auth=(),
-                allow_redirects=False,
-                timeout=120,
-                **kwargs,
-            )
+            # Some runners drop an idle connection without a reset. Reusing it hangs until timeout.
+            last = self._last_request.get(parsed.hostname)
+            idle = 0 if last is None else time.monotonic() - last
+            if idle > IDLE_RECONNECT:
+                LOG.info("GitHub 连接闲置 %d 秒，换新连接", idle)
+                self.session.close()
+            try:
+                return self.session.request(
+                    method,
+                    url,
+                    headers=headers,
+                    auth=(),
+                    allow_redirects=False,
+                    timeout=120,
+                    **kwargs,
+                )
+            finally:
+                self._last_request[parsed.hostname] = time.monotonic()
 
         # Each GET hop (including a signed redirect) has one shared retry budget.
         # A POST may already have succeeded. Only the caller can reconcile it.
diff --git a/src/zucai/stats_rows.py b/src/zucai/stats_rows.py
index 68009b8..6a53f1c 100644
--- a/src/zucai/stats_rows.py
+++ b/src/zucai/stats_rows.py
@@ -34,6 +34,7 @@ from zucai.stats_direct import direct_row_season
 from zucai.stats_failures import SCOPED_AUDIT, ScopedIdentityRedirectError
 from zucai.stats_identity import approved_fd_merges, verify_fd_redirect
 from zucai.stats_release import (
+    keep_uploaded,
     sha256,
     upload_checksums,
     upload_verified,
@@ -630,6 +631,7 @@ def publish_rows(
                 target = out / name
                 os.replace(compressed, target)
                 asset = upload_verified(release, tag, target)
+                keep_uploaded(shard_cache, asset, target)
                 asset.update(metadata)
             shards.append(asset)
         receipts = publish_receipts(database.parent, previous, release, tag)
```

## 附三：审查窗口的参考改法（数据接口那条线，第二版；给 Codex 当参考，不用照抄）

它在主干 `c4d8997a` 的副本上做的：`src/zucai/sources/api_football.py` 加 13 行、不删；新文件 `tests/test_api_football_idle.py`（68 行、2,653 字节，SHA-256 `45490eb9e5da4af4843f4ab88040369cba386f0759257d3231a281d98687c72b`，三条测试，对上面的 g、h、i）。这段原文 128 行、5,176 字节，SHA-256 是 `32f855b41e8c0f7af74e02b317ee152ab00f3d31849fdf01d17e39a9b850bf84`（末尾一个换行）。它说：新测试和 `tests/test_api_football.py`、`tests/test_stats_client.py` 一起 31 过；故意改坏 6 处，6 处都被抓到；`ruff` 两样过；用到这个客户端的 76 份老测试那一轮（1,319 过、0 不过）是测试文件换成三条以前跑的，程序那一段没变，没重跑；整套没单跑；它另在本机真造了一条「闲 2 秒就被中间悄悄忘掉」的连接试过，老写法第三次请求卡到超时，新写法四次全通；亚马逊机器上真断的那一下要等合并以后头一次落在 `us-west-2` 的补采。失败那一段（第 212–217 行）它没碰。Claude 取出来对过指纹，和附二叠着套到主干的副本上装得上、没有偏移，`ruff` 两样不报错，程序那一段和上一版一字不差；没跑。

```diff
diff --git a/src/zucai/sources/api_football.py b/src/zucai/sources/api_football.py
index 516d5cd..23c96f1 100644
--- a/src/zucai/sources/api_football.py
+++ b/src/zucai/sources/api_football.py
@@ -2,8 +2,10 @@
 
 import hashlib
 import json
+import logging
 import os
 import re
+import time
 from collections import Counter
 from datetime import UTC, datetime
 from datetime import date as Date
@@ -20,7 +22,10 @@ from zucai.sources.base import RateLimiter, RawStore, Source, _atomic_write
 from zucai.sources.football_data import CONFIG_ROOT
 from zucai.sources.football_data_org import _goals, _id, _team, safe_json_for_archive
 
+LOG = logging.getLogger(__name__)
 API = "https://v3.football.api-sports.io"
+# Seconds without a request after which the open connection is not trusted any more.
+IDLE_RECONNECT = 60
 LEAGUES = CONFIG_ROOT / "api_football/leagues.json"
 APIF_LEAGUE_IDS = frozenset(
     int(code)
@@ -122,6 +127,7 @@ class ApiFootball(Source[ApiGame]):
         self._drop_status_sha256 = None
         self.limiter = self.limiter if min_interval is None else RateLimiter(min_interval)
         self.request_count = 0
+        self._last_sent = None
         self.rejected = []
         self.pages = []
 
@@ -209,12 +215,19 @@ class ApiFootball(Source[ApiGame]):
             self.request_count += 1
             if recheck_run_id is not None:
                 self.drop_status_requests += 1
+            # Some runners drop an idle connection, and the next request on it is lost.
+            idle = 0 if self._last_sent is None else time.monotonic() - self._last_sent
+            if idle > IDLE_RECONNECT:
+                LOG.info("接口连接闲置 %d 秒，换新连接", idle)
+                self.session.close()
             try:
                 response = self.session.get(
                     url, headers={"x-apisports-key": token}, allow_redirects=False, timeout=30
                 )
             except (requests.RequestException, OSError):
                 raise LocalValidationError("API-Football 网络请求失败，已计入本地配额") from None
+            finally:
+                self._last_sent = time.monotonic()
             seen = datetime.now(UTC)
             safe = (
                 response.url == url
diff --git a/tests/test_api_football_idle.py b/tests/test_api_football_idle.py
new file mode 100644
index 0000000..a72fc75
--- /dev/null
+++ b/tests/test_api_football_idle.py
@@ -0,0 +1,68 @@
+"""A connection left idle by a long save is replaced, so the next page is not lost."""
+
+from types import SimpleNamespace
+
+import pytest
+import requests
+
+from test_api_football import ROOT, source, transport
+from zucai.sources import api_football
+from zucai.sources.base import RawStore
+from zucai.stats_client import StatsClient
+
+
+@pytest.fixture
+def line(monkeypatch):
+    """A session that records what happens on it, and a clock moved by hand."""
+    session = transport(monkeypatch, [(ROOT / "synthetic_season.json").read_bytes()] * 3)
+    session.hooks, clock, order, get = {}, [1000.0], [], session.get
+    monkeypatch.setattr(api_football, "time", SimpleNamespace(monotonic=lambda: clock[0]))
+    monkeypatch.setattr(session, "close", lambda: order.append("close"))
+
+    def send(url, **kwargs):
+        order.append("get")
+        clock[0] += 3
+        return get(url, **kwargs)
+
+    monkeypatch.setattr(session, "get", send)
+    return SimpleNamespace(session=session, clock=clock, order=order)
+
+
+def test_idle_connection_is_replaced_before_the_next_request(line, tmp_path):
+    client = source(tmp_path, session=line.session, min_interval=0)
+    for wait in (0, api_football.IDLE_RECONNECT, api_football.IDLE_RECONNECT + 1):
+        line.clock[0] += wait
+        client.fetch_raw(league_id=98, season=2024)
+    assert line.order == ["get", "get", "close", "get"]
+
+
+def test_a_failed_request_counts_as_the_last_use(line, tmp_path, monkeypatch):
+    def fail(url, **kwargs):
+        line.clock[0] += 30
+        raise requests.ConnectionError("dropped")
+
+    client = source(tmp_path, session=line.session, min_interval=0)
+    client.fetch_raw(league_id=98, season=2024)
+    line.clock[0] += 40
+    with monkeypatch.context() as patch:
+        patch.setattr(line.session, "get", fail)
+        with pytest.raises(ValueError, match="已计入本地配额"):
+            client.fetch_raw(league_id=98, season=2024)
+    line.clock[0] += 5
+    client.fetch_raw(league_id=98, season=2024)
+    assert client.request_count == 3 and line.order == ["get", "get"]
+
+
+def test_the_technical_collector_follows_the_same_rule(line, tmp_path, caplog):
+    client = StatsClient(
+        store=RawStore(tmp_path / "raw"),
+        quota_path=tmp_path / "state/quota.json",
+        session=line.session,
+        sleep=lambda seconds: None,
+    )
+    with caplog.at_level("INFO", logger=api_football.__name__):
+        for wait in (0, 30, 500):
+            line.clock[0] += wait
+            client.fetch_raw(league_id=98, season=2024)
+    assert line.order == ["get", "get", "close", "get"]
+    assert caplog.messages == ["接口连接闲置 500 秒，换新连接"]
```
