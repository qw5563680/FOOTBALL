# T237-4 甲 竞彩新冒出来的队：程序自己认，先拿它的老比赛算

## 来源

- [T237](T237-team-names-all-at-once.md) 第四部分（T237-4）第 3 条「哪儿都没批过的新队」。那一条单独成一张，就是本单；T237-4 剩下的几条归乙，写在 T237 的补充八。
- **所有者 2026-12-31 03:27 定的**（频道转达，服务器抄下的原话）：「告诉经理和审查，行，新队让程序自己认」。问的时候写给所有者的，就是本单要做到的：
  - 开球前拿四样去对：开球时间一样、对手是认得的、主客没反、只有一种对法。四样都对上，就先用它的老比赛来算。
  - 踢完比分也一样，才正式认成同一支队；比分不一样，马上撤掉。
  - 认了谁、凭哪一场认的、撤了谁，日报都写明。
  - 写好要装的时候，因为会动预测，再请所有者点一次合并。
- T237「还要所有者定的」第一件就此定了，做法在本单，不照那里的甲、乙、丙。

**它帮我们比赔率多知道什么**：一支队踢过的几十上百场老比赛。拿以前的比赛量过（附一第四节）：杯赛、欧战里认得一支队，欧战首选命中从每 100 场 48 场到 54 场。

## 大白话

1. 竞彩头一回卖一支队，票面上只有中文简称，程序不知道它是谁，就当成一支没踢过比赛的队来算。12-10 的帕纳辛纳就是这样：接口那边存着它 74 场老比赛，那天正式发出去的预测，存档里写着 0 场。
2. 改成：看接口那边同一分钟开球的比赛。对手我们早就认得，主客也对得上，那另一边就是它。照接口的编号，把那支队的老比赛拿来用。
3. **只看编号和比赛，不看名字。** 名字像不像都不算数。
4. **库里一个字不改。** 只是读的时候当成同一支。认错了只错这一班，下一班重新判；把这个程序拿掉，就和今天一模一样。
5. 踢完再对比分：一样，日报写「正式认下」；不一样，马上不认，日报写「撤了」。
6. 这一步自己出错，预测照出，和今天一样。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（12-31 08:23 拿附二、附三写成一个临时提交，和下面每一个试着并过）：
   - 主干 `515ea696`、#607（T237-1，头 `1bbbf2db`）、#579（T197-2，头 `70b1a0fc`）、#609（T263-1，头 `994886c9`）、T269、T275：不撞。
   - #599（T264）：撞 `history.py`。[T277](T277-late-history-in-the-exam.md)：撞 `history.py`、`t164_daily.py`、`health_check.py`。都是加开关、传开关，或者动了旁边几行。谁后合并，谁把两边都留下。
   - T263-2（转会，单子还没写完）：撞 `cloud_predict.py`，都往送到预测目录的那张文件单子里加东西，都留。
   - T237-4 乙和本单改同两个文件（`digest_aliases.py`、`cloud_feeds.py`）：甲进主干以后再写乙。
2. **数法**：「它有几场老比赛」＝预测存档里的 `training_matches`，就是那个截点上拿去训练的场数，同一场的两行算一场。倒回去看那张表数的是库里踢完的场数；帕纳辛纳（74）、圣图尔登（6）两种数法一样。
3. **实现者拿不拿得到数据**：附三的测试全是现造的小样本。真库上的数由核对窗口拿 `trial-scripts/T237/` 的脚本核；脚本要的老数据都在公开的数据分支上。

## 现状（主干 `515ea696`，行号用 `grep -n` 取的）

- 认不得的队，进模型时照它那个赛事组的平均水平算（`predict/goal_pricing/model.py` 第 898 行）。预测照出，日报写老比赛 0 场。
- 名字进「待核」队列 `state/alias_candidates/jc.json`；日报逐个写「从未处置，待审查者核对」（`digest_aliases.py` 第 69 行）。
- **踢完以后，接口的比分也进不了库**：同一个赛事里，竞彩那一队没绑上时，接口的那一场先存下的，后来的页判「候选身份不全」（`sources/apif_ingest.py` 第 451 行）；接口后存的，判「未绑定暂缓」（第 883 行）。两种都只记进清单（`sources/apif_command.py` 第 199–200 行；football-data.org 的是 `sources/fdorg_command.py` 第 353 行），清单里没有比分。
- 四样对上、再比分的办法，主干上已经有一份：T68 的「严格候选」，踢完才判，只出候选，批了才生效。照它批过的 253 条，没有一条后来被删、改名或降级；核对窗口 12-26 倒回去看了 1,146 次，配上 890 次，错 0 次（都在 T237 补充一第 7 条）。

## 范围

### 一、谁来判：新文件 `predict/goal_pricing/new_teams.py` 的 `recognise(session, scores)`

每一班从头判一遍，什么都不记。

1. **判哪些队**：竞彩卖过、身上没有任何接口编号、库里只有竞彩比赛的队。别的来源也有它比赛的，它有自己的老比赛，不归这里。竞彩的国家队赛事（`jc_national_competitions()`）里的队不判，照老规矩请批。
2. **一场算不算「对得上」**：接口或者 football-data.org 有一场**开球时间一模一样**的；它同一边的对手，和竞彩这场的对手挂着同一个编号。赛事名不用一样（竞彩写「杯赛」的也进得来）。`data/api_football/identity_exclusions.json` 里所有者登记过「不是这一支」的，不算。
3. 这支队所有的竞彩比赛一起看。对得上的几场必须指向同一个编号；那个编号挂着一支正式球队就认成它，没有就认成库里那支临时身份（`apif:team:<编号>`）。两家都对得上时用接口的。
4. 下面几种都不认，原因照写（写死的中文，日报直接用）：「接口那边没有对得上的一场」「对手也认不得」「几场比赛指向不同的编号」「这个编号挂着两支正式球队」「认出来的是自己的对手」「那支队前后两天还有别的比赛」「踢完比分对不上」「登记过不是同一支」「国家队赛事，照老规矩请批」。
5. 头一场认出来以后，后面的比赛接口那边暂时没有对得上的，也照样认。有一场踢完比分一样，就是「正式」；有一场不一样，整支不认，只要那一场还在库里就一直不认。

### 二、踢完的比分从哪来

两条入库命令在写上面那两种清单的地方，顺手把**只被一场竞彩比赛挡住**的那些场的 90 分钟比分记在 `state/audit/apif_unattached_scores.csv`、`state/audit/fdorg_unattached_scores.csv`：接口比赛编号、竞彩比赛编号、主队进球、客队进球、原件哈希。同一场后来的比分盖掉先前的，没变就不重写。**不多问接口，不改库。** 文件名要合 `cloud_feeds.STATE_FILE`（第 141 行）的写法，不合就不会存档；`restore_feeds`（第 749 行）的清理名单里也要加上。

### 三、预测怎么用

1. `HistoryCorpus.__init__`、`load_corpus` 加开关 `new_teams`，默认关。开着时，在球队显示名填好以后、读同场证明以前，把认出来的队在竞彩比赛里的编号换成它的老编号；**票面上的名字不换**。那一场两边都踢完、比分一样、赛事名也一样的，当成同一场，只算一次。
2. 开着的只有每天那条路：`daily.py` 两处（第 410、415 行）、`t164_daily.py`（第 241 行）、`health_check.py`（第 332 行）。大考和老的回放都不开。
3. **预测是在另一个目录里读库的**：每天那条路把库复制到 `technical/` 再读，旁边的文件不会自己跟过去。`cloud_predict._goal_pricing_technical_source`（第 1507 行）要把那两份比分清单一起放过去，照存档清单核哈希。漏了这一步，日报写「撤了」，预测却还在用。Claude 的参考改法头一稿就漏了，从头走一遍才看见；测试钉住。
4. 预测存档那一行多一格 `new_team`（哪一边、哪家的编号、原来的队号、换成的队号、凭哪一场、正式没正式），没有的不写这一格；读存档的检查跟着认这一格，而且要核它和这一行用的队号对得上。

### 四、日报怎么写

采集那一步收尾时（`cloud_feeds.py` 第 1794 行 `resolve_pending` 后面）把每一支判过的队写进 `state/audit/jc_new_teams.csv`（带上队名、赛事），每班重写。`digest_aliases.pending_name_lines` 原来写「从未处置，待审查者核对」的地方，换成程序的话。所有者那边批过、否过的写法不变。

1. **认了的、撤了的，一支都不漏**，在不在「待核」名单上都要写。在名单上的写在那一行（同一支队在两个赛事里都待核，两处都写），不在名单上的另起几行：「不在待核名单上、程序认过的队 1 支。」没认上、又不在名单上的，和今天一样不提。（审查窗口拿数据提交 `10d2fd39` 跑出来的：判 45 支，在名单上的只有 2 支；大宫松鼠认出来了，用上 611 场老比赛，不在名单上。）
2. **待核名单上已经有处置结论的**（重复、未决）：结论照写，后面接上程序认了谁、撤了谁；没认上的不接。
3. **清单是不是这一班的**：拿清单的班号，和存档里记着的采集那一班比（`feed_manifest.json` 的 `collection`，`apif`、`jc` 两格的 `run_id`）；对不上就不用它，还写原来那句。**不能和存档自己的班号比**：补采存档时，会把存档的班号换成补采的，这时候单派一班预测，日报会把认了的又写成「从未处置」。

- 先认：「程序先认成接口 617 号，拿它的老比赛算：12-11 01:45 客场对弗赖堡这一场，开球一样、对手认得、主客没反、只有一种对法；踢完再对比分」
- 正式：「程序认成接口 617 号（库里叫 帕纳辛奈科斯）：12-11 01:45 客场对弗赖堡，踢完比分也一样（1:2），正式认下」
- 撤：「程序不认接口 617 号：12-11 01:45 客场对弗赖堡，踢完比分对不上（竞彩 1:2，接口 0:2），先前认过的也撤了，不拿它的老比赛算；Claude 去查」
- 没认上：「程序没认上（对手也认不得），先当没有老比赛的队算」

（例子里的比分，和「库里叫」后面的名字，是编的，只看写法。）T237-4 第 1 条要的顶上那句总数、「第几天」、别的来路的新队，都归乙。

### 五、出错怎么办

判的那一步、写清单的那一步，里面出什么错都只写一行日志，预测照没有这个程序时出。

### 六、文档

`docs/ARCHITECTURE.md` 球队身份那一段写明：新队怎么认、正式认下是什么意思、存档多的那一格；`docs/DATA_SOURCES.md` 写明三份新清单文件。

**「正式认」是什么意思**：日报写明、预测照用。库里两份球队先不并（并了拆不开）。正式认下的，Claude 攒着，带证据放进下一张队名数据 PR，请所有者批，批了才在库里并成一份。

## 不做

- 不写库、不并队、不改 `data/team_aliases/` 里的对照表。对照表照旧只有所有者批过才进。
- 不比名字，不猜。开球时间差一分钟也不认。
- 不发新的接口请求；不改工作流文件；不改数据库；赔率不进模型。
- 不给这一场补缺阵名单、首发、技术统计（它们挂在接口那一行上，这支队的老比赛里的照用）。
- 大考不用它：大考里的老比赛早就认齐了。
- T237-4 别的几条，归乙。

## 怎么交

- 分支 `codex/T237-4-new-teams`；PR 标题 `【AI交接】T237-4 甲: 新队开球前程序自己认，先拿它的老比赛算`。一个 PR，从最新的主干开。
- 附二是参考改法，附三是测试，都可以照搬，也可以写得更简单；验收照本单。
- **会动预测，合并请所有者点**；DeepSeek 只审。
- 能整个退回：退了以后，库和对照表本来就没动过，数据分支上只剩三份没人读的清单。
- 合并后跑一班整条链（`operation=daily`）。
- 大考的试跑和真跑中间不合。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附三的测试全过。老测试只改一份：`tests/test_t148_goal_pricing_daily.py` 里两个替身函数各多收一个参数。
2. 这几样各有测试：
   - 四样差一样就不认，各写对原因；名字一样、编号对不上的不认，名字完全不同、四样对得上的认。
   - 比分一样变正式、不一样撤掉；接口的比分只在旁边那份清单里也一样。
   - 从真的接口页面走一遍：先有赛程、再来竞彩、踢完那一页进不了库、比分进清单、程序正式认。
   - 清单存得进存档、还原得出、送得到预测那个目录。
   - 所有者登记过的不认。
   - 整支队的比赛编号都换、票面名字不换；存档那一格真假都查得出。
   - 日报：认了的、撤了的一支不漏，不在待核名单上的也写，有处置结论的接在后面；补采把存档班号换掉以后照样写得出；不是这一班采集写的清单不用。
   - 这一步里头出错，预测照旧；打开开关的只有每天那条路和体检。
3. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、整库（核对窗口合并前做，断网）

1. **倒回去看**：`asof.py` 拿当时开球前最后一次数据，让程序自己判。12-03 以后竞彩新冒出来的 13 支，和附一第一节那张表逐支一样。
2. **认不认错**：`control.py` 把早就认得的队一支支假装认不得。认错必须是 0。
3. **预测动多少**：① 12-10 那份整库、`try_new.py`，两场动的数和附一第三节一样，别的一场不动；② 最新一批正式预测，改前改后比：两边都认得的比赛，动的只能是因为有新队踢完的比赛归到了老队名下，逐场写明；没有新队的那天，逐字节一样。
4. **体检命令**：附一第六节那份库、那一批，改前改后各跑一遍，变的数和附一第六节一样，别的一个不变。
5. 判一遍、写清单以后，库文件的 SHA-256 不变。
6. 用时、内存：判一遍在 1 秒上下。
7. 整套测试没过的 0。

### 丙、合并以后（Claude）

- 看头一班的日报和存档，那几行和库里的比赛逐条对。
- 往后两个星期，每冒出一支新队就对一次：认了谁、凭哪一场、踢完比分一不一样。都对得上发回执。

## 以后要补

- 库里两份球队先不并，等下一张队名数据 PR。这一层不挡别的：批了以后，这支队身上有了编号，程序自然不再判它。
- 认不出的三种：两边开球时间写得不一样；两支新队互相踢；竞彩先上架、接口后排出来的（那一场被「未绑定暂缓」挡在库外，倒回去看的 13 支里一支都没有）。照旧当没有老比赛的队算，日报写明，Claude 当天去查。
- 接口自己把编号写错的，四样和比分都拦不住（那一场本来就是同一场）。下一场编号不一样时程序会自己撤；在那以前靠 Claude 看日报，发现了登记进排除清单，请所有者批。
- 接口偶尔把加时进的球算进 90 分钟的比分（[T261](T261-provider-mistakes.md) 名单里那种，老比赛里一共 93 场）。碰上了，两边比分不一样，会把认对的撤掉；日报会写，Claude 查清楚，走队名数据 PR。
- 这一场自己的缺阵、首发、技术统计，要等库里并成一份才接得上。
- 同一场记在两个赛事名下的（竞彩写「杯赛」、接口写「中北美冠」），踢完以后照旧各算一场，和今天别的队一样；归清单 C64。

## 试做（Claude，12-31；断网，公开仓库里的数据）

- 附二（程序）SHA-256 `2ba64a6a59ac092ac9aa0c53aed8f17c01d32da982e94041cb4e12a98305b5a1`，附三（测试）SHA-256 `e26c93b17f397e316dd2679190a1c64d053d0612eb0edbec44049b3247a69137`；对着主干 `515ea696`，`git apply` 直接装得上，`ruff` 两样都过。附二改 10 份老程序、加 1 份新的（345 行）。
- 附三 34 条全过。和改动有关的测试文件 227 份、3,657 条，贴在主干 `515ea696` 上断网跑，没过的 0（那时候附三是 30 条）。日报那几条是审查窗口 07:39 查出来、写好改法的；Claude 照着并进来，改了一行标题，多管了一种「同一支队在两个赛事里都待核」，又跑了和日报、队名有关的 98 份、1,392 条，没过的 0。
- 故意改坏 38 处（开球差一点也算、主客不管、几个编号随便挑、比分不一样也不撤、比分清单不送过去、名单以外认了的不写这一类），一处一处跑新测试，处处都有测试变红。
- 附一的数，除了第四节，都是拿附二那份程序跑出来的；第一节另写了一份不用它的脚本，逐支一样。第四节用的是正式模型的底，把球队假装认不得，不经过这份程序。
- 没试的：另外那些不相干的测试；在正式机器上走一整条链。
- 脚本在试做脚本分支 `claude/trial-scripts-vu4wzz` 的 `trial-scripts/T237/t237-4/`。

## 附一 量过的数

**第一节 倒回去看**（12-03 以后竞彩新冒出来的 13 支，用当时开球前最后一次存下的数据）：**8 支开球前就认得出，和所有者后来批的编号逐个一样**。

| 新队 | 开球（世界时） | 开球前 | 接口编号 | 踢完的老比赛 |
| --- | --- | --- | ---: | ---: |
| 巴吞联 | 12-03 10:00 | 认得出 | 2769 | 29 |
| 帕纳辛纳 | 12-10 17:45 | 认得出 | 617 | 74 |
| 圣图尔登 | 12-10 20:00 | 认得出 | 735 | 6 |
| 红色小鬼 | 12-17 20:00 | 认得出 | 667 | 46 |
| 贝红星 | 12-17 20:00 | 认得出 | 598 | 62 |
| 阿拉木图 | 12-17 20:00 | 认得出 | 664 | 51 |
| 北西兰 | 12-17 20:00 | 认得出 | 398 | 545 |
| 根特 | 12-17 20:00 | 认得出 | 631 | 107 |
| 托卢卡 | 12-09 17:00 | 认不出：接口那一场当时还没存。12-17 那一版里正式认下 | 2281 | 12 |
| 马姆洛迪 | 12-12 17:00 | 竞彩这一场当时也还没存，没出预测。12-17 那一版里正式认下 | 2699 | 7 |
| 惠灵顿 | 12-13 08:00 | 认不出：两边开球时间差两小时 | — | — |
| 中日德兰、斯海杜克 | 12-17 20:00 | 认不出：它们两家互相踢，谁都不认得 | — | — |

程序自己跑的（`asof.py`，七次数据提交各判一遍，每遍 0.2 到 0.35 秒）和另写的一份脚本（`then.py`）逐支一样。它还多认出两支早先就排在「待核」里的日乙队：湘南海洋 284（445 场老比赛）、磐田喜悦 280（558 场），编号和对照表里「日职」批过的一样。

**第二节 认不认错**（12-21 那份库，数据提交 `0e54b370`；把早就认得的队假装认不得）：

- 一场一场判：认对 1,280 次，**认错 0 次**；接口那边没有对得上的一场 1,446 次（多半是接口没有那项赛事，或者竞彩先存、接口那一行被挡在外面）；对手也认不得 28 次。
- 按队判，440 支：认对 387 支，**认错 0 支**；没有对得上的 52 支；对手认不得 1 支。

**第三节 预测动多少**（12-10 那份整库，6,150,815,744 字节；正式模型的底、不带缺阵名单；截点 12-10 06:00 世界时；那两天 18 场竞彩比赛）：

| 比赛 | 新队有几场老比赛 | 主胜／平／客胜 |
| --- | --- | --- |
| 弗赖堡 对 **帕纳辛纳** | 0 → 74 | 74.1／16.5／9.5 → 60.4／21.9／17.8 |
| **圣图尔登** 对 阿贾克斯 | 0 → 6 | 20.3／20.5／59.2 → 33.9／24.8／41.4 |
| 另外 16 场 | — | 一个数没动 |

拿去训练的场数前后都是 138,099。

**第四节 认得一支队，值多少**（只用 2025-08 以前的比赛；2024-08 到 2025-07 每个月初把正式模型的底重新学一遍，考当月的杯赛、欧战、国家队、别的洲际比赛 3,679 场；两边原来都认得，每场把主队、客队各假装一次认不得）：

| 哪类 | 场 | 每场扣分，认不得 → 认得 | 每 100 场少扣（95% 范围） | 首选中 | 平均动几个点 |
| --- | ---: | --- | ---: | --- | ---: |
| 全部 | 3,679 | 1.0739 → 0.9977 | 7.62（6.99 到 8.23） | 47.6% → 51.2% | 13.2 |
| 欧战 | 809 | 1.0979 → 0.9764 | 12.15（10.56 到 13.69） | 48.1% → 53.8% | 16.9 |
| 国内杯赛 | 1,837 | 1.0714 → 1.0251 | 4.63（3.87 到 5.38） | 46.5% → 49.3% | 11.0 |
| 国家队（本单不判，列出来作比较） | 585 | 1.0514 → 0.9210 | 13.04（11.30 到 14.64） | 49.9% → 56.1% | 16.5 |
| 别的 | 448 | 1.0705 → 1.0243 | 4.61（3.12 到 6.20） | 47.7% → 48.4% | 11.7 |

不算国家队，照它有几场老比赛分：5 到 30 场，少扣 1.24（0.50 到 1.96）；30 到 100 场，5.23（3.65 到 6.82）；100 场以上，15.05（13.41 到 16.70）。老比赛越多，认得出越值；只有几场的，帮得上的有限。

**第五节 今天会认谁**（数据提交 `85c41e85`，12-31 04:33 那一版；库里竞彩认不出的 45 支）：认得出 3 支。托卢卡 2281、马姆洛迪 2699，正式；日乙的大宫松鼠 313，先认（接口那边它有 611 场）。三个编号和备好的队名大单一样。别的 42 支：34 支对手也认不得（多半是亚运会、英锦标赛的），8 支库里没有对得上的一场。眼下在卖的比赛一场都不受影响。

**第六节 体检命令，改前改后**（12-10 那份整库；预测批次 `forecasts/2026-12-11/48467487299-1`，截点 12-10 04:25 世界时，16 场；参数 `data/model/goal_pricing_t164-pre.json`；`OMP_NUM_THREADS=3`；改前是主干 `cf820a3f`，和 `515ea696` 只差 #592 的省内存）。9,365 个数里，除了提交号、用时、内存，只有这几个变了：

| 项目 | 改前 | 改后 |
| --- | ---: | ---: |
| 目标队次 / 2026 / 教练，知道 | 30 | 32 |
| 目标队次 / 2026 / 教练，缺 | 2 | 0 |
| 弗赖堡 对 帕纳辛纳，客队：队号、教练 | 7081、不知道 | 742、没换 |
| 圣图尔登 对 阿贾克斯，主队：队号、教练 | 7082、不知道 | 1011、换过 |

读库 74.5 秒、74.3 秒，看不出多；最多占内存 5.06、5.09 GB。

## 附二 参考改法（程序）

对着主干 `515ea696`，`git apply` 直接贴。文档那两处（范围六）没写在里面。

````diff
diff --git a/src/zucai/cloud_feeds.py b/src/zucai/cloud_feeds.py
index 251a65df0..207258a49 100644
--- a/src/zucai/cloud_feeds.py
+++ b/src/zucai/cloud_feeds.py
@@ -830,6 +830,9 @@ def restore_feeds(archive: Path, dest: Path) -> dict:
             RECEIPT_FILE,
             "state/audit/apif_results_crosscheck.csv",
             "state/audit/apif_score_doubts.csv",
+            "state/audit/apif_unattached_scores.csv",
+            "state/audit/fdorg_unattached_scores.csv",
+            "state/audit/jc_new_teams.csv",
             "state/audit/apif_identity_guard.csv",
             "state/audit/apif_scoped_identity_merges.csv",
             "state/audit/fdorg_identity_guard.csv",
@@ -1794,6 +1797,9 @@ def main():
         resolved = resolve_pending(target, args.run_id, recorded=datetime.now(UTC))
         if resolved:
             LOG.info("本次按既有获批证据自动出队 %d 条竞彩待核队名", resolved)
+        from zucai.predict.goal_pricing.new_teams import write_list
+
+        write_list(target, args.run_id)
         audit = audit_source_results(
             target, target.parent / "state/audit/apif_results_crosscheck.csv"
         )
diff --git a/src/zucai/cloud_predict.py b/src/zucai/cloud_predict.py
index c03c4ebac..47c15169a 100644
--- a/src/zucai/cloud_predict.py
+++ b/src/zucai/cloud_predict.py
@@ -1505,6 +1505,7 @@ def record_experiment_unavailable(archive, run_id, production_state, *, reason):
 
 
 def _goal_pricing_technical_source(archive, run, directory, *, restore):
+    from zucai.predict.goal_pricing.new_teams import PROVIDERS, SCORES
     from zucai.predict.goal_pricing.technical import TechnicalRestoreError
     from zucai.publication_history import git_read
     from zucai.stats_archive import ROWS_MANIFEST
@@ -1531,6 +1532,7 @@ def _goal_pricing_technical_source(archive, run, directory, *, restore):
                 *(key for key in sorted(files) if is_audit_file(key)),
                 "state/audit/injuries_ingest_audit.csv",
                 SCOPED_AUDIT,
+                *map(SCORES.format, PROVIDERS),
             ):
                 if key in files:
                     raw = git_read(archive, "show", f"{commit}:{key}")
diff --git a/src/zucai/digest_aliases.py b/src/zucai/digest_aliases.py
index ddc353640..583c9c49e 100644
--- a/src/zucai/digest_aliases.py
+++ b/src/zucai/digest_aliases.py
@@ -1,10 +1,13 @@
 """Read-only presentation of archived JC name candidates and resolutions."""
 
+import csv
+import io
 import json
 import re
 
-from zucai.digest_display import _text
+from zucai.digest_display import BEIJING, _text
 from zucai.forecast_archive import _path
+from zucai.predict.goal_pricing.new_teams import LIST, SCORE
 from zucai.scoreboard.score import instant
 from zucai.sources.sporttery_aliases import JC_OTHER_NAME_USES
 
@@ -34,13 +37,48 @@ def _resolution_reason(resolution):
     return reason
 
 
+def _program_step(row):
+    """What the program did with a new lottery team by itself, and by which match."""
+    if row["reason"] not in ("", SCORE):
+        return f"程序没认上（{row['reason']}），先当没有老比赛的队算"
+    source = "接口" if row["provider"] == "apif" else "football-data.org"
+    club = f"{source} {row['number']} 号"
+    if not re.match(r"(?:apif|fdorg):", row["borrowed_name"]):
+        club += f"（库里叫{_text(row['borrowed_name'])}）"
+    kickoff = instant(row["kickoff_utc"]).astimezone(BEIJING)
+    place = "主场" if row["side"] == "home" else "客场"
+    match = f"{kickoff:%m-%d %H:%M} {place}对{_text(row['rival'])}"
+    if row["reason"]:
+        return (
+            f"程序不认{club}：{match}，踢完比分对不上（竞彩 {row['score']}，"
+            f"接口 {row['provider_score']}），先前认过的也撤了，不拿它的老比赛算；Claude 去查"
+        )
+    if row["score"] and row["provider_score"]:
+        return f"程序认成{club}：{match}，踢完比分也一样（{row['score']}），正式认下"
+    return (
+        f"程序先认成{club}，拿它的老比赛算：{match}这一场，开球一样、对手认得、"
+        "主客没反、只有一种对法；踢完再对比分"
+    )
+
+
 def pending_name_lines(archive, feed, now, *, run_id=None):
     """List pending entries and the name decisions made in this collection."""
     path = "state/alias_candidates/jc.json"
     candidates = json.loads(_path(archive, path).read_bytes()) if path in feed["files"] else {}
     at = instant(now)
     feed_run = feed.get("run")
-    pending, resolved = [], []
+    program = {}
+    if LIST in feed["files"]:
+        text = _path(archive, LIST).read_text(encoding="utf-8")
+        # A later top-up changes the run of the feed, but reads no new matches.
+        collection = feed.get("collection", {})
+        runs = {part.get("run_id") for key in ("apif", "jc") if (part := collection.get(key))}
+        program = {
+            row["team_id"]: row
+            for row in csv.DictReader(io.StringIO(text, newline=""), strict=True)
+            if row["run_id"] in (runs or {feed_run})
+        }
+    pending, resolved, named = [], [], set()
     for league, names in sorted(candidates.items()):
         for name, entry in sorted(names.items()):
             observations = [
@@ -66,12 +104,26 @@ def pending_name_lines(archive, feed, now, *, run_id=None):
             )
             reviewed = review.get("recorded_utc")
             conclusion = review.get("conclusion") if reviewed and instant(reviewed) <= at else None
-            step = _REVIEW_STEPS.get(conclusion, "从未处置，待审查者核对")
+            team_id = str(entry.get("team_id"))
+            row = program.get(team_id)
+            named.add(team_id)
+            steps = [_REVIEW_STEPS[conclusion]] if conclusion in _REVIEW_STEPS else []
+            if row is not None and (not steps or row["reason"] in ("", SCORE)):
+                steps.append(_program_step(row))
+            step = "；".join(steps) or "从未处置，待审查者核对"
             pending.append(f"- {label}，首次比赛 {_text(first.get('match_id'))}：{step}。")
 
     lines = []
     if pending:
         lines += [f"竞彩待核新队名 {len(pending)} 个。", "", *pending, ""]
+    # Names outside the queue are forecast with the borrowed matches too, so say so.
+    others = [
+        f"- {_text(row['name'])}（{_text(row['league'])}）：{_program_step(row)}。"
+        for team_id, row in program.items()
+        if team_id not in named and row["reason"] in ("", SCORE)
+    ]
+    if others:
+        lines += [f"不在待核名单上、程序认过的队 {len(others)} 支。", "", *others, ""]
     if resolved:
         lines += [f"本班自动出队 {len(resolved)} 个。", "", *resolved, ""]
     if JC_OTHER_NAME_USES in feed["files"]:
diff --git a/src/zucai/predict/goal_pricing/daily.py b/src/zucai/predict/goal_pricing/daily.py
index 631831001..aa2c810ab 100644
--- a/src/zucai/predict/goal_pricing/daily.py
+++ b/src/zucai/predict/goal_pricing/daily.py
@@ -32,6 +32,8 @@ from zucai.predict.goal_pricing.national_targets import (
     route_national_target,
     valid_national_route,
 )
+from zucai.predict.goal_pricing.new_teams import FIELD as NEW_TEAM
+from zucai.predict.goal_pricing.new_teams import valid_evidence
 from zucai.predict.goal_pricing.technical import (
     TECHNICAL_RESTORE_REASONS,
     TechnicalRestoreError,
@@ -262,6 +264,8 @@ def _prediction_rows(
         }
         if national_route is not None:
             row[ROUTE] = national_route
+        if match_id in corpus.new_team_matches:
+            row[NEW_TEAM] = corpus.new_team_matches[match_id]
         predictions.append(row)
         if reason is None:
             targets.append((row, target))
@@ -407,12 +411,12 @@ def build_attachments(
     with_absences = absences is not None
     history_unavailable = False
     try:
-        corpus = load_corpus(database, with_absences=with_absences)
+        corpus = load_corpus(database, with_absences=with_absences, new_teams=True)
     except (OSError, KeyError, ValueError) as exc:
         if not with_absences:
             raise
         LOG.warning("进球定价训练伤缺证据不可用：%s", exc)
-        corpus = load_corpus(database)
+        corpus = load_corpus(database, new_teams=True)
         history_unavailable = True
     read = perf_counter() - started if measure else None
     fitted, earned, documents = {}, {}, {}
@@ -538,7 +542,7 @@ def _valid_row(row, cutoff, *, variant=False):
     fields = _ROW_FIELDS | {"absences"} if variant else _ROW_FIELDS
     version = ABSENCE_VERSION if variant else MODEL_VERSION
     if (
-        row.keys() - {ROUTE} != fields
+        row.keys() - {ROUTE, NEW_TEAM} != fields
         or not isinstance(row["match_id"], str)
         or not row["match_id"]
         or utc(row["as_of_utc"]) != cutoff
@@ -549,6 +553,7 @@ def _valid_row(row, cutoff, *, variant=False):
         or row["training_matches"].keys() != {"home", "away"}
         or row["uses_league_prior"].keys() != {"home", "away"}
         or (ROUTE in row and not valid_national_route(row["match_id"], row["league"], row[ROUTE]))
+        or (NEW_TEAM in row and not valid_evidence(row[NEW_TEAM], row))
     ):
         return False
     for side, count in row["training_matches"].items():
@@ -656,7 +661,7 @@ def _valid_variant(document, cutoff):
     return all(
         _valid_row(row, cutoff, variant=True)
         and all(row[key] == base[key] for key in common)
-        and row.get(ROUTE) == base.get(ROUTE)
+        and all(row.get(key) == base.get(key) for key in (ROUTE, NEW_TEAM))
         and (row["status"] != "predicted" or _valid_absence_effect(row, base, cutoff))
         for row, base in zip(rows, baseline, strict=True)
     )
diff --git a/src/zucai/predict/goal_pricing/health_check.py b/src/zucai/predict/goal_pricing/health_check.py
index a6e075215..b5e4119d4 100644
--- a/src/zucai/predict/goal_pricing/health_check.py
+++ b/src/zucai/predict/goal_pricing/health_check.py
@@ -329,7 +329,7 @@ def inspect_inputs(database, batch_dir, parameters, *, paths=False):
         archive = health_archive.inventory(db, database, cutoff, linked_inputs)
     with reads.observe():
         with _measure(times, "corpus"):
-            corpus = history.load_corpus(database, with_absences=True)
+            corpus = history.load_corpus(database, with_absences=True, new_teams=True)
             venues = NeutralVenues.read()
             zones = read_league_zones()
             engine = _read_session(database)
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index 2459ed14e..c1f79ac10 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -33,6 +33,7 @@ from zucai.predict.goal_pricing.model import (
     earned_feature_names,
     same_coach,
 )
+from zucai.predict.goal_pricing.new_teams import borrow_histories, proven_pairs, read_new_teams
 from zucai.predict.pooled import SOURCES, _known_training_history, source_eligible_history
 from zucai.predict.seasons import season_bounds, season_for
 from zucai.predict.training_sources import actual_result_leagues
@@ -624,7 +625,7 @@ def _full_training_rows(rows):
 class HistoryCorpus:
     """One offline archive scan with independent training and target-time views."""
 
-    def __init__(self, session, *, with_absences=False, absence_root=None):
+    def __init__(self, session, *, with_absences=False, absence_root=None, new_teams=False):
         fixtures = _read_fixtures(session)
         team_names = dict(session.execute(select(Team.id, Team.name)).all())
         entries, stored = _read_awarded(session)
@@ -633,8 +634,12 @@ class HistoryCorpus:
         for fixture in fixtures.values():
             for side in _SIDES:
                 fixture[side] = team_names[fixture[f"{side}_id"]]
+        # Matches keep the names the lottery printed. Only the ids below decide whose past counts.
+        self.new_teams = read_new_teams(session, absence_root) if new_teams else {}
+        self.new_team_matches = borrow_histories(fixtures, self.new_teams)
         self._fixtures = fixtures
         self._links = _read_links(session, fixtures)
+        self._links += proven_pairs(self.new_teams, fixtures, self._links)
         self._results = _read_results(session, fixtures, self._links)
         usable = set(self._results.match_id) if entries and not self._results.empty else set()
         self.awarded = awarded_results.bind(entries, stored, usable)
@@ -1258,7 +1263,7 @@ class HistoryCorpus:
         return [dict(row, **archive.cells(row, cutoff, mode=mode)) for row in targets]
 
 
-def load_corpus(database, *, with_absences=False):
+def load_corpus(database, *, with_absences=False, new_teams=False):
     """Open the existing archive as an immutable read-only SQLite file."""
     path = Path(database).resolve(strict=True)
     uri = path.as_uri() + "?mode=ro&immutable=1"
@@ -1266,7 +1271,12 @@ def load_corpus(database, *, with_absences=False):
     try:
         with Session(engine) as session:
             session.connection().exec_driver_sql("PRAGMA query_only=ON")
-            return HistoryCorpus(session, with_absences=with_absences, absence_root=path.parent)
+            return HistoryCorpus(
+                session,
+                with_absences=with_absences,
+                absence_root=path.parent,
+                new_teams=new_teams,
+            )
     finally:
         engine.dispose()
 
diff --git a/src/zucai/predict/goal_pricing/new_teams.py b/src/zucai/predict/goal_pricing/new_teams.py
new file mode 100644
index 000000000..3718cc5dc
--- /dev/null
+++ b/src/zucai/predict/goal_pricing/new_teams.py
@@ -0,0 +1,345 @@
+"""Read a lottery team nobody has recognised yet as the club a provider names in the same match.
+
+Only ids decide: one kickoff, an opponent both sources already share, the same side, and a
+single possible number. Names are never compared. Nothing is written to the database, so a
+wrong answer lasts one run and leaving this module out undoes everything.
+"""
+
+import csv
+import io
+import logging
+import re
+import sqlite3
+from collections import defaultdict
+from dataclasses import dataclass
+from pathlib import Path
+
+import pandas as pd
+from sqlalchemy import create_engine, select
+from sqlalchemy.orm import Session
+
+from zucai.models import Match, Result, Team
+from zucai.national_team_scope import jc_national_competitions
+from zucai.predict.base import utc
+from zucai.sources.apif_identity_guard import load_exclusions, matching_exclusions
+from zucai.sources.base import _atomic_write
+
+LOG = logging.getLogger(__name__)
+
+FIELD = "new_team"
+PROVIDERS = ("apif", "fdorg")
+SCORES = "state/audit/{}_unattached_scores.csv"
+LIST = "state/audit/jc_new_teams.csv"
+LIST_FIELDS = (
+    *("run_id", "team_id", "name", "league", "reason", "provider", "number", "borrowed_name"),
+    *("kickoff_utc", "side", "rival", "score", "provider_score"),
+)
+CLASH = pd.Timedelta(hours=48)
+_NUMBER = re.compile(r"(?:t209:)?(apif|fdorg):(?:[^:]+:)?team:([1-9][0-9]*)")
+_SIDES = {"home": "away", "away": "home"}
+
+NO_MATCH = "接口那边没有对得上的一场"
+NO_OPPONENT = "对手也认不得"
+VETOED = "登记过不是同一支"
+SEVERAL = "几场比赛指向不同的编号"
+SHARED = "这个编号挂着两支正式球队"
+ITSELF = "认出来的是自己的对手"
+CLASHED = "那支队前后两天还有别的比赛"
+SCORE = "踢完比分对不上"
+NATIONAL = "国家队赛事，照老规矩请批"
+
+
+@dataclass(frozen=True)
+class Witness:
+    """One match both sources store. A score is None until its source has reported it."""
+
+    match_id: str
+    provider_match_id: str
+    kickoff: pd.Timestamp
+    side: str
+    rival: str
+    score: tuple | None
+    provider_score: tuple | None
+
+    @property
+    def agrees(self):
+        return (
+            None if None in (self.score, self.provider_score) else self.score == self.provider_score
+        )
+
+
+@dataclass(frozen=True)
+class NewTeam:
+    """`reason` is None when the lottery team may be read as team `borrowed_id`."""
+
+    team_id: int
+    name: str
+    league: str
+    reason: str | None = None
+    provider: str | None = None
+    number: str | None = None
+    borrowed_id: int | None = None
+    witnesses: tuple[Witness, ...] = ()
+
+    @property
+    def confirmed(self):
+        return self.reason is None and any(witness.agrees for witness in self.witnesses)
+
+    def evidence(self, side):
+        first = self.witnesses[0]
+        return dict(
+            side=side,
+            provider=self.provider,
+            number=self.number,
+            team_id=self.team_id,
+            borrowed_team_id=self.borrowed_id,
+            witness=[first.match_id, first.provider_match_id],
+            confirmed=self.confirmed,
+        )
+
+
+def valid_evidence(value, row):
+    """Each entry must point at the id this row was forecast with."""
+    fields = {"side", "provider", "number", "team_id", "borrowed_team_id", "witness", "confirmed"}
+    return (
+        isinstance(value, list)
+        and 1 <= len(value) <= 2
+        and len({entry.get("side") for entry in value}) == len(value)
+        and row["match_id"].startswith("jc:")
+        and all(
+            entry.keys() == fields
+            and entry["side"] in _SIDES
+            and entry["provider"] in PROVIDERS
+            and re.fullmatch(r"[1-9][0-9]*", entry["number"]) is not None
+            and type(entry["team_id"]) is int
+            and entry["borrowed_team_id"] == row[f"{entry['side']}_id"] != entry["team_id"]
+            and [key.split(":")[0] for key in entry["witness"]] == ["jc", entry["provider"]]
+            and type(entry["confirmed"]) is bool
+            for entry in value
+        )
+    )
+
+
+def borrow_histories(fixtures, found):
+    """Point lottery matches at the recognised clubs. Return the evidence of each match."""
+    used = {}
+    for match_id, fixture in fixtures.items() if found else ():
+        for side in _SIDES:
+            team = found.get(fixture[f"{side}_id"])
+            if team is not None and team.reason is None:
+                fixture[f"{side}_id"] = team.borrowed_id
+                used.setdefault(match_id, []).append(team.evidence(side))
+    return used
+
+
+def proven_pairs(found, fixtures, links):
+    """Both stored rows of a finished witness are one match, so they must count once."""
+    taken = {key for left, right, _ in links for key in (left, right)}
+    pairs = []
+    for team in found.values():
+        for witness in team.witnesses if team.reason is None else ():
+            pair = witness.match_id, witness.provider_match_id
+            same = len({fixtures[key]["league"] for key in pair}) == 1
+            if witness.agrees and same and taken.isdisjoint(pair):
+                taken.update(pair)
+                pairs.append((*pair, None))
+    return pairs
+
+
+def read_scores(root):
+    """Final scores on provider pages that one unbound lottery team kept out of the database."""
+    scores = {}
+    for provider in PROVIDERS if root is not None else ():
+        path = Path(root) / SCORES.format(provider)
+        if path.exists():
+            with path.open(encoding="utf-8", newline="") as stream:
+                for row in csv.DictReader(stream, strict=True):
+                    key = f"{provider}:{row['provider_match_id']}"
+                    scores[key] = int(row["home_goals"]), int(row["away_goals"])
+    return scores
+
+
+def read_new_teams(session, root):
+    """An extra for the daily forecast. A failure here must leave the forecast as it was."""
+    try:
+        return recognise(session, read_scores(root))
+    except Exception:
+        LOG.exception("新队这一班没有认，预测照旧")
+        return {}
+
+
+def write_list(database, run_id):
+    """Say in the digest whom the program recognised, by which match, and whom it took back."""
+    database = Path(database).resolve()
+    root, uri = database.parent, database.as_uri() + "?mode=ro"
+    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
+    try:
+        with Session(engine) as session:
+            found = recognise(session, read_scores(root))
+            names = dict(session.execute(select(Team.id, Team.name)).all())
+        output = io.StringIO(newline="")
+        writer = csv.DictWriter(output, LIST_FIELDS)
+        writer.writeheader()
+        for team in found.values():
+            row = dict(
+                run_id=run_id,
+                team_id=team.team_id,
+                name=team.name,
+                league=team.league,
+                reason=team.reason,
+            )
+            if team.witnesses:
+                # The match that settled it: a wrong score first, then an equal one.
+                order = {False: 0, True: 1, None: 2}
+                witness = min(team.witnesses, key=lambda w: (order[w.agrees], w.kickoff))
+                row.update(
+                    provider=team.provider,
+                    number=team.number,
+                    borrowed_name=names[team.borrowed_id],
+                    kickoff_utc=witness.kickoff.isoformat(),
+                    side=witness.side,
+                    rival=witness.rival,
+                    score=_shown(witness.score),
+                    provider_score=_shown(witness.provider_score),
+                )
+            writer.writerow(row)
+        path = root / LIST
+        path.parent.mkdir(parents=True, exist_ok=True)
+        _atomic_write(path, output.getvalue().encode("utf-8"))
+    except Exception:
+        LOG.exception("新队清单这一班没写成，别的照旧")
+    finally:
+        engine.dispose()
+
+
+def _shown(score):
+    return None if score is None else f"{score[0]}:{score[1]}"
+
+
+def recognise(session, scores=None):
+    """Judge every lottery team that has no provider number and only lottery matches."""
+    names, numbers, owners = {}, {}, defaultdict(set)
+    for team, name, labels in session.execute(select(Team.id, Team.name, Team.aliases)):
+        names[team] = name
+        found = (_NUMBER.fullmatch(label) for label in (name, *(labels or ())))
+        numbers[team] = {match.groups() for match in found if match}
+        for number in numbers[team]:
+            owners[number].add(team)
+    fields = "match_id source league home_team_id away_team_id kickoff_utc counterpart_id".split()
+    query = select(
+        *(getattr(Match, name) for name in fields),
+        Match.status,
+        Result.home_goals,
+        Result.away_goals,
+    ).outerjoin(Result, Result.match_id == Match.match_id)
+    unknown = {
+        side
+        for sides in session.execute(
+            select(Match.home_team_id, Match.away_team_id).where(Match.source == "jc")
+        )
+        for side in sides
+        if not numbers[side]
+    }
+    games = defaultdict(list)
+    for row in session.execute(
+        query.where(Match.home_team_id.in_(unknown) | Match.away_team_id.in_(unknown))
+    ):
+        for team in unknown.intersection((row.home_team_id, row.away_team_id)):
+            games[team].append(row)
+    result, national, vetoes = {}, jc_national_competitions(), load_exclusions()
+    for team, rows in sorted(games.items()):
+        if any(row.source != "jc" for row in rows):
+            continue  # Known under its own name elsewhere. It has a history of its own.
+        rows.sort(key=lambda row: (row.kickoff_utc, row.match_id))
+        if any(row.league in national for row in rows):
+            result[team] = NewTeam(team, names[team], rows[-1].league, NATIONAL)
+        else:
+            result[team] = _judge(
+                session, query, team, rows, names, numbers, owners, scores or {}, vetoes
+            )
+    return result
+
+
+def _judge(session, query, team, rows, names, numbers, owners, scores, vetoes):
+    base = dict(team_id=team, name=names[team], league=rows[-1].league)
+    found, opponents, vetoed, seen = defaultdict(list), False, False, set()
+    for row in rows:
+        side = "home" if row.home_team_id == team else "away"
+        rival = getattr(row, f"{_SIDES[side]}_team_id")
+        seen.add(rival)
+        if not numbers[rival]:
+            continue
+        opponents = True
+        for other in session.execute(
+            query.where(Match.source.in_(PROVIDERS), Match.kickoff_utc == row.kickoff_utc)
+        ):
+            known = {n for n in numbers[rival] if n[0] == other.source}
+            if known & numbers[getattr(other, f"{_SIDES[side]}_team_id")]:
+                for provider, number in numbers[getattr(other, f"{side}_team_id")]:
+                    if provider != other.source:
+                        continue
+                    # The owner's list names provider matches booked on a wrong number.
+                    if provider == "apif" and any(
+                        matching_exclusions(vetoes, other.league, [number], other.match_id)
+                    ):
+                        vetoed = True
+                    else:
+                        found[provider, number].append((side, row, other))
+    if not found:
+        reason = VETOED if vetoed else NO_MATCH if opponents else NO_OPPONENT
+        return NewTeam(**base, reason=reason)
+    for provider in PROVIDERS:
+        candidates = [number for number in found if number[0] == provider]
+        if len(candidates) > 1:
+            return NewTeam(**base, reason=SEVERAL)
+        if not candidates:
+            continue
+        number = candidates[0]
+        formal = [t for t in owners[number] if not names[t].startswith(f"{provider}:")]
+        if len(formal) > 1:
+            return NewTeam(**base, reason=SHARED)
+        target = formal[0] if formal else min(owners[number])
+        witnesses = [
+            Witness(
+                row.match_id,
+                other.match_id,
+                utc(row.kickoff_utc),
+                side,
+                names[getattr(row, f"{_SIDES[side]}_team_id")],
+                _score(row),
+                _score(other) or scores.get(other.match_id),
+            )
+            for side, row, other in found[number]
+        ]
+        base.update(
+            provider=provider, number=number[1], borrowed_id=target, witnesses=tuple(witnesses)
+        )
+        if target in seen:
+            return NewTeam(**base, reason=ITSELF)
+        if any(witness.agrees is False for witness in witnesses):
+            return NewTeam(**base, reason=SCORE)
+        if _clash(session, query, target, witnesses):
+            return NewTeam(**base, reason=CLASHED)
+        return NewTeam(**base)
+    raise AssertionError("unreachable")
+
+
+def _score(row):
+    return None if row.home_goals is None else (row.home_goals, row.away_goals)
+
+
+def _clash(session, query, target, witnesses):
+    """A wrong number on the provider's page usually shows as two matches in two days."""
+    same = {key for w in witnesses for key in (w.match_id, w.provider_match_id)}
+    around = [
+        (utc(row.kickoff_utc), row)
+        for row in session.execute(
+            query.where((Match.home_team_id == target) | (Match.away_team_id == target))
+        )
+        if row.status != "cancelled"
+    ]
+    return any(
+        abs(at - witness.kickoff) < CLASH and same.isdisjoint((row.match_id, row.counterpart_id))
+        for witness in witnesses
+        for at, row in around
+    )
diff --git a/src/zucai/predict/goal_pricing/t164_daily.py b/src/zucai/predict/goal_pricing/t164_daily.py
index 0fb8c3f73..ab6cb8dca 100644
--- a/src/zucai/predict/goal_pricing/t164_daily.py
+++ b/src/zucai/predict/goal_pricing/t164_daily.py
@@ -238,7 +238,7 @@ def build_attachments(
     )
     trial = Trial(**config.trial)
     started = perf_counter()
-    corpus = load_corpus(Path(database), with_absences=True)
+    corpus = load_corpus(Path(database), with_absences=True, new_teams=True)
     zones = read_league_zones()
     engine = _read_session(Path(database).resolve())
     try:
diff --git a/src/zucai/sources/apif_audit.py b/src/zucai/sources/apif_audit.py
index 63153b256..8b96fd089 100644
--- a/src/zucai/sources/apif_audit.py
+++ b/src/zucai/sources/apif_audit.py
@@ -3,6 +3,7 @@
 import csv
 import io
 import json
+from pathlib import Path
 
 from zucai.sources.base import _atomic_write
 
@@ -119,3 +120,29 @@ def audit_cup_aliases(path, rows):
     writer.writerows(records.values())
     path.parent.mkdir(parents=True, exist_ok=True)
     _atomic_write(path, output.getvalue().encode("utf-8"))
+
+
+_SCORE_FIELDS = ("provider_match_id", "jc_match_id", "home_goals", "away_goals")
+
+
+def audit_unattached_scores(folder, provider, games, blocked, sha):
+    """Keep the newest 90-minute score of each match that one lottery match kept out."""
+    scores = {str(game.provider_match_id): game.full for game in games if game.full is not None}
+    rows = {}
+    for row in blocked:
+        key, candidates = str(row["provider_match_id"]), row["candidates"]
+        if key in scores and len(candidates) == 1 and candidates[0].startswith("jc:"):
+            values = map(str, (key, candidates[0], *scores[key]))
+            rows[key] = dict(zip(_SCORE_FIELDS, values, strict=True), raw_sha256=sha)
+    if not rows:
+        return
+    path = Path(folder) / f"{provider}_unattached_scores.csv"
+    fields = (*_SCORE_FIELDS, "raw_sha256")
+    records = {row["provider_match_id"]: row for row in _read(path, fields)}
+    changed = {
+        key: row
+        for key, row in rows.items()
+        if key not in records or any(records[key][name] != row[name] for name in _SCORE_FIELDS)
+    }
+    if changed:
+        _write(path, fields, (records | changed).values())
diff --git a/src/zucai/sources/apif_command.py b/src/zucai/sources/apif_command.py
index 14ac59ec2..d67d1eb33 100644
--- a/src/zucai/sources/apif_command.py
+++ b/src/zucai/sources/apif_command.py
@@ -14,7 +14,7 @@ from zucai.sources.api_common import LocalValidationError
 from zucai.sources.api_football import LEAGUES, ApiFootball
 from zucai.sources.apif_aliases import validate_approvals
 from zucai.sources.apif_audit import audit_apif as _audit
-from zucai.sources.apif_audit import audit_score_doubts
+from zucai.sources.apif_audit import audit_score_doubts, audit_unattached_scores
 from zucai.sources.apif_identity_guard import load_exclusions, write_guard_audit
 from zucai.sources.apif_ingest import COUNT_KEYS, import_apif_games
 from zucai.sources.apif_national_identity import scoped_national_aliases
@@ -198,6 +198,9 @@ def fetch_apif(
                 _audit(Path(audit_dir) / "apif_rejected_rows.csv", result["rejected"], sha)
                 _audit(Path(audit_dir) / "apif_suspected_duplicates.csv", result["suspected"], sha)
                 _audit(Path(audit_dir) / "apif_held_unbound.csv", result["held"], sha)
+                audit_unattached_scores(
+                    audit_dir, "apif", games, [*result["suspected"], *result["held"]], sha
+                )
                 _unmatched_teams(
                     Path(audit_dir) / "apif_unmatched_teams.csv", result["unmatched_names"], seen
                 )
diff --git a/src/zucai/sources/fdorg_command.py b/src/zucai/sources/fdorg_command.py
index 3dcd4800a..3f678c8ad 100644
--- a/src/zucai/sources/fdorg_command.py
+++ b/src/zucai/sources/fdorg_command.py
@@ -11,6 +11,7 @@ from urllib.parse import parse_qsl, urlsplit
 
 from zucai.db import get_engine, init_db, session_scope
 from zucai.league_registry import provider_config
+from zucai.sources.apif_audit import audit_unattached_scores
 from zucai.sources.base import RawStore, _atomic_write
 from zucai.sources.cup_identity import (
     CUP_IDENTITY_CONFLICT,
@@ -351,6 +352,7 @@ def fetch_fdorg(
             result["rejected_rows"] = len(result["rejected"])
             _audit(Path(audit_dir) / "fdorg_rejected_rows.csv", result["rejected"], sha)
             _audit(Path(audit_dir) / "fdorg_suspected_duplicates.csv", result["suspected"], sha)
+            audit_unattached_scores(audit_dir, "fdorg", games, result["suspected"], sha)
             for key in totals:
                 totals[key] += result[key]
             _unmatched_teams(
````

## 附三 测试

新文件 `tests/test_t237_new_teams.py`；老测试只改 `tests/test_t148_goal_pricing_daily.py` 里两个替身函数的参数。

````diff
diff --git a/tests/test_t148_goal_pricing_daily.py b/tests/test_t148_goal_pricing_daily.py
index 47bdb5efb..4bafb4584 100644
--- a/tests/test_t148_goal_pricing_daily.py
+++ b/tests/test_t148_goal_pricing_daily.py
@@ -37,8 +37,8 @@ def injected_roster_counts(daily_database, monkeypatch):
     simulated = replace(inputs, rows={**inputs.rows, "match_injuries": 1000})
     load = daily.load_corpus
 
-    def corpus_with_rosters(database, *, with_absences=False):
-        corpus = load(database)
+    def corpus_with_rosters(database, *, with_absences=False, new_teams=False):
+        corpus = load(database, new_teams=new_teams)
         if with_absences:
             view = corpus.view
 
@@ -127,10 +127,10 @@ def test_unreadable_training_receipts_leave_the_baseline_usable(daily_database,
     baseline = build_t142(daily_database)
     load = daily.load_corpus
 
-    def load_with_receipt_failure(database, *, with_absences=False):
+    def load_with_receipt_failure(database, *, with_absences=False, new_teams=False):
         if with_absences:
             raise OSError("离线名单凭证不可读")
-        return load(database)
+        return load(database, new_teams=new_teams)
 
     monkeypatch.setattr(daily, "load_corpus", load_with_receipt_failure)
     paired = _build(daily_database, technical.read_technical_inputs(daily_database), {})
diff --git a/tests/test_t237_new_teams.py b/tests/test_t237_new_teams.py
new file mode 100644
index 000000000..9dcbe945d
--- /dev/null
+++ b/tests/test_t237_new_teams.py
@@ -0,0 +1,606 @@
+"""T237-4: a lottery team nobody has recognised yet reads the history of the club it plays as."""
+
+import csv
+import hashlib
+import json
+import re
+from dataclasses import replace
+from datetime import UTC, datetime
+from pathlib import Path
+from types import SimpleNamespace
+
+import pandas as pd
+import pytest
+from sqlalchemy import create_engine, select
+from sqlalchemy.orm import Session
+
+from sfc_publication_support import git
+from test_t147_goal_pricing_daily import BATCH, RUN
+from test_t147_goal_pricing_daily import NEW_TEAM as FIRST_MATCH
+from test_t147_goal_pricing_daily import daily_database as daily_database
+from test_t147_goal_pricing_daily import technical_case as technical_case
+from test_t148_goal_pricing_daily import _build, _frozen_roster
+from test_t148_goal_pricing_daily import injected_roster_counts as injected_roster_counts
+from test_train_output_t16 import training_db as training_db
+from zucai.cloud_feeds import STATE_FILE
+from zucai.cloud_predict import _goal_pricing_technical_source
+from zucai.digest_aliases import pending_name_lines
+from zucai.models import Base, Match, Result, Team
+from zucai.predict.goal_pricing import daily, new_teams, technical
+from zucai.predict.goal_pricing.history import load_corpus
+from zucai.sources.api_football import API
+from zucai.sources.apif_audit import audit_unattached_scores
+from zucai.sources.apif_command import fetch_apif
+from zucai.sources.apif_identity_guard import Exclusion
+from zucai.sources.base import RawStore
+
+KICKOFF = pd.Timestamp("2026-12-10T17:45Z")
+CUP = "欧协联"
+KNOWN, NEW, STORED, FORMAL, OTHER = 1, 2, 3, 4, 5
+DAY = pd.Timedelta(days=1)
+
+
+def _match(session, key, home, away, kickoff=KICKOFF, *, score=None, league=CUP, status=None):
+    session.add(
+        Match(
+            match_id=key,
+            source=key.split(":")[0],
+            league=league,
+            home_team_id=home,
+            away_team_id=away,
+            kickoff_utc=kickoff,
+            status=status or ("finished" if score else "scheduled"),
+        )
+    )
+    session.flush()
+    if score:
+        session.add(
+            Result(
+                match_id=key,
+                home_goals=score[0],
+                away_goals=score[1],
+                available_utc=kickoff + pd.Timedelta(hours=3),
+                available_source="captured",
+            )
+        )
+
+
+@pytest.fixture
+def store(tmp_path):
+    path = tmp_path / "zucai.db"
+    engine = create_engine(f"sqlite:///{path}")
+    Base.metadata.create_all(engine)
+    with Session(engine) as session:
+        session.add_all(
+            [
+                Team(id=KNOWN, name="弗赖堡", aliases=[f"apif:{CUP}:team:160"]),
+                Team(id=NEW, name="帕纳辛纳", aliases=[]),
+                Team(id=STORED, name="apif:team:617", aliases=[]),
+                Team(id=OTHER, name="布兰", aliases=[f"apif:{CUP}:team:319"]),
+            ]
+        )
+        session.flush()
+        for week in range(1, 6):
+            _match(session, f"apif:{week}", STORED, OTHER, KICKOFF - 7 * week * DAY, score=(2, 1))
+        _match(session, "jc:900", KNOWN, NEW)
+        _match(session, "apif:900", KNOWN, STORED)
+        yield session, path
+    engine.dispose()
+
+
+def _judge(session):
+    session.commit()
+    return new_teams.recognise(session)[NEW]
+
+
+def _finish(session, key, score):
+    match = session.get(Match, key)
+    match.status = "finished"
+    session.add(
+        Result(
+            match_id=key,
+            home_goals=score[0],
+            away_goals=score[1],
+            available_utc=pd.Timestamp(match.kickoff_utc) + pd.Timedelta(hours=3),
+            available_source="captured",
+        )
+    )
+
+
+def test_new_team_reads_the_old_matches_before_its_first_kickoff(store):
+    session, path = store
+    found = _judge(session)
+    assert (found.reason, found.provider, found.number) == (None, "apif", "617")
+    assert found.borrowed_id == STORED and not found.confirmed
+    cutoff = KICKOFF - pd.Timedelta(hours=6)
+
+    plain, corpus = load_corpus(path), load_corpus(path, new_teams=True)
+    assert plain.fixture("jc:900")["away_id"] == NEW and plain.new_teams == {}
+    target = corpus.fixture("jc:900")
+    # Same club, but the match keeps the names the lottery printed.
+    assert (target["home_id"], target["away_id"]) == (KNOWN, STORED)
+    assert (target["home"], target["away"]) == ("弗赖堡", "帕纳辛纳")
+    old = [row for row in corpus.view(cutoff) if STORED in (row["home_id"], row["away_id"])]
+    assert len(old) == 5
+    # Nothing was written: leaving the switch out brings everything back.
+    session.expire_all()
+    assert session.get(Match, "jc:900").away_team_id == NEW
+    assert session.get(Team, NEW).aliases == []
+
+
+def test_approved_club_is_preferred_to_the_provisional_row(store):
+    session, _ = store
+    session.add(Team(id=FORMAL, name="帕纳辛奈科斯", aliases=["t209:apif:希腊超:team:617"]))
+    assert _judge(session).borrowed_id == FORMAL
+
+
+@pytest.mark.parametrize(
+    "case, reason",
+    [
+        ("another minute", new_teams.NO_MATCH),
+        ("sides turned", new_teams.NO_MATCH),
+        ("opponent unknown", new_teams.NO_OPPONENT),
+        ("two numbers", new_teams.SEVERAL),
+        ("two clubs", new_teams.SHARED),
+        ("its own opponent", new_teams.ITSELF),
+        ("busy the day before", new_teams.CLASHED),
+        ("national sides", new_teams.NATIONAL),
+    ],
+)
+def test_anything_short_of_the_four_checks_is_not_recognised(store, case, reason):
+    session, path = store
+    stored = session.get(Match, "apif:900")
+    if case == "another minute":
+        stored.kickoff_utc = KICKOFF + pd.Timedelta(minutes=1)
+    elif case == "sides turned":
+        stored.home_team_id, stored.away_team_id = STORED, KNOWN
+    elif case == "opponent unknown":
+        session.get(Team, KNOWN).aliases = []
+    elif case == "two numbers":
+        session.add(Team(id=FORMAL, name="apif:team:999", aliases=[]))
+        session.flush()
+        _match(session, "apif:901", KNOWN, FORMAL)
+    elif case == "two clubs":
+        session.add_all(
+            Team(id=20 + n, name=f"甲{n}", aliases=[f"apif:赛{n}:team:617"]) for n in range(2)
+        )
+    elif case == "its own opponent":
+        session.add(Team(id=FORMAL, name="奥林匹亚", aliases=["apif:希腊超:team:617"]))
+        session.flush()
+        _match(session, "jc:901", FORMAL, NEW, KICKOFF + 30 * DAY)
+    elif case == "national sides":
+        session.get(Match, "jc:900").league = "国际赛"
+    else:
+        _match(session, "apif:902", OTHER, STORED, KICKOFF - DAY)
+    assert _judge(session).reason == reason
+    assert load_corpus(path, new_teams=True).fixture("jc:900")["away_id"] == NEW
+
+
+@pytest.mark.parametrize("matches", [None, {"apif:900"}, {"apif:8"}])
+def test_the_owners_list_of_wrong_numbers_is_obeyed(store, monkeypatch, matches):
+    """Registering the provider's match (or the number in that competition) takes it back."""
+    session, path = store
+    ids = None if matches is None else frozenset(matches)
+    vetoes = {(CUP, "617"): Exclusion(CUP, "617", "不是这一支", ids)}
+    monkeypatch.setattr(new_teams, "load_exclusions", lambda: vetoes)
+    team = _judge(session)
+    away = load_corpus(path, new_teams=True).fixture("jc:900")["away_id"]
+    if matches == {"apif:8"}:
+        assert team.reason is None and team.number == "617" and away == STORED
+    else:
+        assert team.reason == new_teams.VETOED and team.borrowed_id is None and away == NEW
+
+
+def test_names_are_never_compared(store):
+    session, _ = store
+    session.add(Team(id=FORMAL, name="帕纳辛纳二队", aliases=[f"apif:{CUP}:team:618"]))
+    assert _judge(session).borrowed_id == STORED
+
+
+def test_equal_score_confirms_and_serves_later_matches_too(store):
+    session, path = store
+    _finish(session, "jc:900", (1, 2))
+    _finish(session, "apif:900", (1, 2))
+    session.add(Team(id=FORMAL, name="中日德兰", aliases=[]))
+    session.flush()
+    _match(session, "jc:910", FORMAL, NEW, KICKOFF + 7 * DAY)
+    found = _judge(session)
+    assert found.reason is None and found.confirmed
+
+    corpus = load_corpus(path, new_teams=True)
+    later = corpus.fixture("jc:910")  # The opponent is unknown here. The first match vouches.
+    assert (later["home_id"], later["away_id"]) == (FORMAL, STORED)
+    rows = corpus.view(KICKOFF + 6 * DAY)
+    assert sum(row["kickoff_utc"] == KICKOFF for row in rows) == 1
+    assert (
+        sum(row["kickoff_utc"] == KICKOFF for row in load_corpus(path).view(KICKOFF + 6 * DAY)) == 2
+    )
+
+
+def test_different_score_withdraws_it_for_good(store):
+    session, path = store
+    _finish(session, "jc:900", (1, 2))
+    _finish(session, "apif:900", (0, 2))
+    _match(session, "jc:910", OTHER, NEW, KICKOFF + 7 * DAY)
+    _match(session, "apif:910", OTHER, STORED, KICKOFF + 7 * DAY)
+    assert _judge(session).reason == new_teams.SCORE
+    corpus = load_corpus(path, new_teams=True)
+    assert {corpus.fixture(key)["away_id"] for key in ("jc:900", "jc:910")} == {NEW}
+
+
+def _page(home, away):
+    game = SimpleNamespace(provider_match_id=900, full=(home, away))
+    return [game], [dict(provider_match_id=900, candidates=["jc:900"])]
+
+
+def test_score_kept_beside_the_database_confirms_or_withdraws(store):
+    """The lottery's unbound team keeps the provider's own result out of the database."""
+    session, path = store
+    _finish(session, "jc:900", (2, 1))
+    session.commit()
+    assert not load_corpus(path, new_teams=True).new_teams[NEW].confirmed
+    for page, reason in (((2, 1), None), ((2, 2), new_teams.SCORE), ((2, 1), None)):
+        audit_unattached_scores(path.parent / "state/audit", "apif", *_page(*page), "sha")
+        corpus = load_corpus(path, new_teams=True)
+        found = corpus.new_teams[NEW]
+        assert (found.reason, found.confirmed) == (reason, reason is None)
+        assert corpus.fixture("jc:900")["away_id"] == (NEW if reason else STORED)
+
+
+def test_forecast_folder_receives_the_score_lists_of_its_own_feed(tmp_path):
+    """The forecast reads a copy of the database in a folder of its own."""
+    archive, folder = tmp_path / "archive", tmp_path / "technical"
+    files = {"state/stats_rows_manifest.json": b"{}\n"}
+    for number, provider in enumerate(new_teams.PROVIDERS, 1):
+        text = f"provider_match_id,jc_match_id,home_goals,away_goals\n9,jc:1,{number},0\n"
+        files[new_teams.SCORES.format(provider)] = text.encode()
+    assert all(re.fullmatch(STATE_FILE, key) for key in (*files, new_teams.LIST))
+    for key, body in files.items():
+        (archive / key).parent.mkdir(parents=True, exist_ok=True)
+        (archive / key).write_bytes(body)
+    shas = {key: hashlib.sha256(body).hexdigest() for key, body in files.items()}
+    feed = json.dumps({"files": shas}).encode()
+    (archive / "feed_manifest.json").write_bytes(feed)
+    git(archive, "init", "-b", "main")
+    git(archive, "config", "user.name", "Offline fixture")
+    git(archive, "config", "user.email", "offline@example.invalid")
+    git(archive, "add", ".")
+    git(archive, "commit", "-m", "Frozen feed")
+    run = {
+        "feed_snapshot": {"commit": git(archive, "rev-parse", "HEAD")},
+        "feed_manifest_sha256": hashlib.sha256(feed).hexdigest(),
+    }
+    _goal_pricing_technical_source(archive, run, folder, restore=True)
+    assert new_teams.read_scores(folder) == {"apif:9": (1, 0), "fdorg:9": (2, 0)}
+
+
+def test_real_pages_recognise_a_new_team_and_later_compare_the_score(tmp_path):
+    """The provider's schedule comes first, the lottery's match next, the final score last."""
+    samples = Path(__file__).resolve().parents[1] / "data/fixtures/t10"
+    aliases = tmp_path / "aliases.json"
+    known = json.loads((samples / "synthetic_aliases.json").read_bytes())["日职"]["551"]
+    aliases.write_text(json.dumps({"日职": {"551": known}}), "utf-8")
+    path, day = tmp_path / "zucai.db", "2024-09-16"
+
+    def page(captured, status, score):
+        document = json.loads((samples / "synthetic_season.json").read_bytes())
+        game = document["response"][3]
+        game["fixture"]["status"]["short"] = status
+        goals = dict(zip(("home", "away"), score, strict=True))
+        empty = dict(home=None, away=None)
+        game["goals"] = goals
+        game["score"].update(fulltime=goals, halftime=empty, extratime=empty)
+        document.update(results=1, response=[game], parameters={"date": day})
+        file = RawStore(tmp_path / "raw").save(
+            "api-football",
+            "fixtures",
+            json.dumps(document).encode(),
+            "json",
+            captured_at=datetime(2024, 9, captured, tzinfo=UTC),
+            url=f"{API}/fixtures?date={day}",
+            status_code=200,
+        )
+        return fetch_apif(
+            date=day,
+            raw_file=file,
+            db=path,
+            aliases_path=aliases,
+            audit_dir=tmp_path / "state/audit",
+            quota_path=tmp_path / "quota.json",
+        )
+
+    assert page(10, "NS", (None, None))["inserted"] == 1
+    engine = create_engine(f"sqlite:///{path}")
+    with Session(engine) as session:
+        stored = session.get(Match, "apif:9904")
+        club, kickoff = stored.away_team_id, pd.Timestamp("2024-09-16T08:00Z")
+        session.add(Team(id=99, name="新来的", aliases=[]))
+        session.flush()
+        _match(session, "jc:1", stored.home_team_id, 99, kickoff, league="日职")
+        session.commit()
+        before = load_corpus(path, new_teams=True)
+        assert before.new_teams[99].borrowed_id == club and not before.new_teams[99].confirmed
+        _finish(session, "jc:1", (2, 1))
+        session.commit()
+
+        result = page(17, "FT", (2, 1))
+        assert result["suspected_duplicates"] == 1
+        session.expire_all()
+        # The provider's own row still has no result. Only the list beside the database does.
+        assert session.get(Result, "apif:9904") is None
+    engine.dispose()
+    after = load_corpus(path, new_teams=True)
+    assert after.new_teams[99].confirmed
+    assert after.fixture("jc:1")["away_id"] == club
+
+
+def test_score_list_keeps_only_matches_one_lottery_match_kept_out(tmp_path):
+    games, blocked = _page(2, 1)
+    audit_unattached_scores(tmp_path, "apif", games, [], "a")
+    unplayed = [SimpleNamespace(provider_match_id=900, full=None)]
+    audit_unattached_scores(tmp_path, "apif", unplayed, blocked, "a")
+    for candidates in (["jc:900", "jc:901"], ["fd:1"], ["apif:7"], []):
+        other = [dict(blocked[0], candidates=candidates)]
+        audit_unattached_scores(tmp_path, "apif", games, other, "a")
+    assert not list(tmp_path.iterdir())
+
+    def read(provider="apif"):
+        with (tmp_path / f"{provider}_unattached_scores.csv").open(encoding="utf-8") as stream:
+            return list(csv.DictReader(stream))
+
+    row = dict(provider_match_id="900", jc_match_id="jc:900", home_goals="2", away_goals="1")
+    audit_unattached_scores(tmp_path, "apif", games, blocked, "first")
+    audit_unattached_scores(tmp_path, "fdorg", games, blocked, "other source")
+    audit_unattached_scores(tmp_path, "apif", games, blocked, "same score again")
+    assert read() == [dict(row, raw_sha256="first")]
+    audit_unattached_scores(tmp_path, "apif", *_page(2, 2), "corrected")
+    assert read() == [dict(row, away_goals="2", raw_sha256="corrected")]
+    assert read("fdorg") == [dict(row, raw_sha256="other source")]
+
+
+@pytest.mark.parametrize(
+    "broken",
+    [
+        "provider_match_id\n900\n",
+        "provider_match_id,home_goals,away_goals\n900,two,1\n",
+    ],
+)
+def test_a_failure_leaves_the_forecast_as_it_was(store, broken):
+    session, path = store
+    session.commit()
+    scores = path.parent / new_teams.SCORES.format("apif")
+    scores.parent.mkdir(parents=True)
+    scores.write_text(broken, "utf-8")
+    corpus = load_corpus(path, new_teams=True)
+    assert corpus.new_teams == {} and corpus.new_team_matches == {}
+    assert corpus.fixture("jc:900")["away_id"] == NEW
+    new_teams.write_list(path, "run-1")
+    assert not (path.parent / new_teams.LIST).exists()
+
+
+def _digest(path, *, run="run-1", **review):
+    entry = dict(
+        source="jc",
+        canonical=None,
+        status="pending",
+        team_id=NEW,
+        evidence=[dict(match_id="jc:900", side="away", captured_utc="2026-12-09T00:00:00Z")],
+        **review,
+    )
+    queue = "state/alias_candidates/jc.json"
+    (path.parent / queue).parent.mkdir(parents=True, exist_ok=True)
+    (path.parent / queue).write_text(json.dumps({CUP: {"帕纳辛纳": entry}}), "utf-8")
+    feed = dict(run=run, files={queue: "", new_teams.LIST: ""})
+    header, blank, line, *rest = pending_name_lines(path.parent, feed, "2026-12-12T00:00:00Z")
+    assert rest == [""]  # Named once.
+    assert (header, blank) == ("竞彩待核新队名 1 个。", "")
+    assert line.startswith("- 帕纳辛纳（欧协联），首次比赛 jc:900：")
+    return line.partition("jc:900：")[2]
+
+
+def test_digest_says_whom_the_program_recognised_and_whom_it_took_back(store):
+    session, path = store
+    session.commit()
+    new_teams.write_list(path, "run-1")
+    assert _digest(path) == (
+        "程序先认成接口 617 号，拿它的老比赛算：12-11 01:45 客场对弗赖堡这一场，"
+        "开球一样、对手认得、主客没反、只有一种对法；踢完再对比分。"
+    )
+    # Another run's list says nothing about today.
+    assert _digest(path, run="run-2") == "从未处置，待审查者核对。"
+
+    _finish(session, "jc:900", (1, 2))
+    _finish(session, "apif:900", (1, 2))
+    session.get(Team, STORED).name = "Panathinaikos"
+    session.get(Team, STORED).aliases = ["apif:希腊超:team:617"]
+    session.commit()
+    new_teams.write_list(path, "run-1")
+    assert _digest(path) == (
+        "程序认成接口 617 号（库里叫Panathinaikos）：12-11 01:45 客场对弗赖堡，"
+        "踢完比分也一样（1:2），正式认下。"
+    )
+
+    session.get(Result, "apif:900").home_goals = 0
+    session.commit()
+    new_teams.write_list(path, "run-1")
+    assert _digest(path) == (
+        "程序不认接口 617 号（库里叫Panathinaikos）：12-11 01:45 客场对弗赖堡，踢完比分对不上"
+        "（竞彩 1:2，接口 0:2），先前认过的也撤了，不拿它的老比赛算；Claude 去查。"
+    )
+
+    session.get(Match, "apif:900").kickoff_utc = KICKOFF + pd.Timedelta(hours=2)
+    session.commit()
+    new_teams.write_list(path, "run-1")
+    assert _digest(path) == ("程序没认上（接口那边没有对得上的一场），先当没有老比赛的队算。")
+
+
+def test_digest_also_names_recognised_teams_outside_the_queue(store):
+    session, path = store
+    session.commit()
+    new_teams.write_list(path, "run-1")
+
+    def lines(**feed):
+        return pending_name_lines(
+            path.parent, dict(files={new_teams.LIST: ""}) | feed, "2026-12-12T00:00:00Z"
+        )
+
+    expected = [
+        "不在待核名单上、程序认过的队 1 支。",
+        "",
+        "- 帕纳辛纳（欧协联）：程序先认成接口 617 号，拿它的老比赛算："
+        "12-11 01:45 客场对弗赖堡这一场，"
+        "开球一样、对手认得、主客没反、只有一种对法；踢完再对比分。",
+        "",
+    ]
+    assert lines(run="run-1") == expected
+    # A top-up after the collection changes the run of the feed only.
+    collection = {key: dict(run_id="run-1") for key in ("apif", "jc")}
+    assert lines(run="tail-1", collection=collection) == expected
+    # A list that a later collection failed to rewrite is not today's.
+    assert lines(run="tail-1", collection=dict(jc=dict(run_id="run-2"))) == []
+    _finish(session, "jc:900", (1, 2))
+    _finish(session, "apif:900", (0, 2))
+    session.commit()
+    new_teams.write_list(path, "run-1")
+    assert "程序不认接口 617 号" in lines(run="run-1")[2]
+    # Teams outside the queue were silent before. Only a use or a withdrawal needs a line.
+    session.get(Match, "apif:900").kickoff_utc = KICKOFF + pd.Timedelta(hours=2)
+    session.commit()
+    new_teams.write_list(path, "run-1")
+    assert lines(run="run-1") == []
+
+
+@pytest.mark.parametrize("conclusion", ["duplicate", "unresolved"])
+def test_a_reviewed_name_still_says_whose_history_was_used(store, conclusion):
+    session, path = store
+    session.commit()
+    new_teams.write_list(path, "run-1")
+    review = dict(conclusion=conclusion, recorded_utc="2026-12-10T00:00:00Z")
+    line = _digest(path, review=review)
+    assert line.startswith("处置结论") and "；程序先认成接口 617 号" in line
+    # Nobody's history was used, so the conclusion stands alone, as before.
+    session.get(Match, "apif:900").kickoff_utc = KICKOFF + pd.Timedelta(hours=2)
+    session.commit()
+    new_teams.write_list(path, "run-1")
+    line = _digest(path, review=review)
+    assert line.startswith("处置结论") and "程序" not in line
+
+
+def test_a_name_waiting_in_two_competitions_is_explained_in_both(store):
+    session, path = store
+    session.commit()
+    new_teams.write_list(path, "run-1")
+    _digest(path)
+    queue = "state/alias_candidates/jc.json"
+    names = json.loads((path.parent / queue).read_text("utf-8"))
+    (path.parent / queue).write_text(json.dumps(names | {"杯赛": names[CUP]}), "utf-8")
+    feed = dict(run="run-1", files={queue: "", new_teams.LIST: ""})
+    lines = pending_name_lines(path.parent, feed, "2026-12-12T00:00:00Z")
+    assert ["程序先认成接口 617 号" in line for line in lines] == [False, False, True, True, False]
+
+
+def test_only_teams_without_a_number_or_a_history_are_judged(store):
+    session, _ = store
+    session.commit()
+    assert set(new_teams.recognise(session)) == {NEW}
+    # A national side is stored under its own name and has matches of its own.
+    _match(session, "apif:950", NEW, OTHER, KICKOFF - 30 * DAY, score=(1, 0))
+    session.commit()
+    assert new_teams.recognise(session) == {}
+
+
+def test_forecast_says_whose_history_it_used(store):
+    session, path = store
+    session.commit()
+    corpus = load_corpus(path, new_teams=True)
+    row = dict(match_id="jc:900", home_id=KNOWN, away_id=STORED)
+    evidence = corpus.new_team_matches["jc:900"]
+    assert evidence == [
+        dict(
+            side="away",
+            provider="apif",
+            number="617",
+            team_id=NEW,
+            borrowed_team_id=STORED,
+            witness=["jc:900", "apif:900"],
+            confirmed=False,
+        )
+    ]
+    assert new_teams.valid_evidence(evidence, row)
+    for change in (
+        dict(borrowed_team_id=NEW),
+        dict(number="0"),
+        dict(side="home"),
+        dict(witness=["apif:900", "jc:900"]),
+        dict(confirmed=None),
+    ):
+        assert not new_teams.valid_evidence([{**evidence[0], **change}], row)
+    assert not new_teams.valid_evidence(evidence * 2, row)
+    assert not new_teams.valid_evidence([], row)
+
+
+@pytest.mark.parametrize("absences", ["none", "unreadable", "fitted"])
+def test_the_daily_forecast_reads_it_and_says_so(daily_database, monkeypatch, request, absences):
+    """The second attempt, without absences, must know the new team as well."""
+    engine = create_engine(f"sqlite:///{daily_database}")
+    with Session(engine) as session, session.begin():
+        first = session.get(Match, FIRST_MATCH)
+        home, club = (session.scalar(select(Team).where(Team.name == name)) for name in "AD")
+        home.aliases, club.aliases = ["apif:英超:team:1"], ["apif:英超:team:4"]
+        _match(session, "apif:900", home.id, club.id, first.kickoff_utc, league=first.league)
+        new, club = first.away_team_id, club.id
+    engine.dispose()
+    inputs, rosters = technical.read_technical_inputs(daily_database), {}
+    if absences == "fitted":
+        inputs = request.getfixturevalue("injected_roster_counts")
+        rosters = {BATCH["batch_id"]: _frozen_roster()}
+    elif absences == "unreadable":
+        load = daily.load_corpus
+
+        def without_absences(database, *, with_absences=False, **options):
+            if with_absences:
+                raise OSError("离线名单凭证不可读")
+            return load(database, **options)
+
+        monkeypatch.setattr(daily, "load_corpus", without_absences)
+    document = _build(daily_database, inputs, rosters)
+    rows = {row["match_id"]: row for row in document["predictions"]}
+    row = rows.pop(FIRST_MATCH)
+    assert row["away_id"] == club and row["training_matches"]["away"] > 0
+    assert row["uses_league_prior"] == {"home": False, "away": False}
+    (said,) = row["new_team"]
+    assert (said["team_id"], said["borrowed_team_id"], said["number"]) == (new, club, "4")
+    assert not any("new_team" in other for other in rows.values())
+    assert daily.validate_attachment(document, BATCH, RUN) == document
+    variants = {row["match_id"]: row for row in document["absence_variant"]["predictions"]}
+    assert bool(variants) == (absences == "fitted")
+    if variants:
+        assert variants[FIRST_MATCH]["new_team"] == [said]
+        variants[FIRST_MATCH]["new_team"] = [{**said, "confirmed": True}]
+    else:
+        said["borrowed_team_id"] = new
+    with pytest.raises(ValueError):
+        daily.validate_attachment(document, BATCH, RUN)
+
+
+def test_only_the_daily_forecast_and_the_health_check_ask_for_it():
+    """The exam knows every approved name already. Its questions must not move."""
+    folder = Path(new_teams.__file__).parent
+    users = {
+        path.name for path in folder.glob("*.py") if "new_teams=True" in path.read_text("utf-8")
+    }
+    assert users == {"daily.py", "t164_daily.py", "health_check.py"}
+
+
+def test_witness_already_linked_elsewhere_is_left_alone(store):
+    session, path = store
+    _finish(session, "jc:900", (1, 2))
+    _finish(session, "apif:900", (1, 2))
+    found = {NEW: _judge(session)}
+    fixtures = load_corpus(path)._fixtures
+    assert new_teams.proven_pairs(found, fixtures, []) == [("jc:900", "apif:900", None)]
+    assert new_teams.proven_pairs(found, fixtures, [("fd:1", "apif:900", None)]) == []
+    fixtures["jc:900"]["league"] = "杯赛"
+    assert new_teams.proven_pairs(found, fixtures, []) == []
+    withdrawn = {NEW: replace(found[NEW], reason=new_teams.SCORE)}
+    assert new_teams.proven_pairs(withdrawn, fixtures, []) == []
````
