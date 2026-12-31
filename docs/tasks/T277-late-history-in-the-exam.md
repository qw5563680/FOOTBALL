# T277 大考里看得到补得晚的老比赛：照「踢完以后下一个周一就知道了」算

## 来源

- 小毛病清单 C40。审查窗口 2026-12-25 数出来的，Claude 12-31 拿 12-10 的整库重数（附一）。
- **所有者 2026-12-31 03:32 定的**（频道转达，服务器抄下的原话）：「告诉经理和审查，行，大考里也让它看得到」。问的是：日职、美职、挪超、瑞超、芬超有一大批老比赛是十一月、十二月才补进库的，大考里当它们「踢完以后下一个周一就知道了」，行不行。问的时候写明了：每天的预测一个数不动，不花钱，不多问接口，能整个退，大考以前装好。
- 用的尺子不是新的：[T164](T164-full-model-and-base-data.md) 第 7 条（所有者 12-06 同意）定过，补采来的历史技术数据和球员数据就照这一条算。这张单把漏掉的两样补上：**晚到的赛果**，和**晚到的「这两行是同一场」的证明**。
- 审查窗口 12-31 07:55 问出来的一样（#608 评论 8238613924）：换上新模型以后，每天那条路要不要也这样读。要，一起写进来了（大白话第 7 条、范围丁）。
- 12-31 10:15 审查窗口看 #611 时查出来的一样（#611 的评论 8241576858，Claude 同一个早上也看到了）：[T215-2](T215-shootouts-and-j1-special-season.md) 给历史行加了点球胜负和它看得到的时刻，那个时刻也要照本单这把尺子改，不改的话日职 2026 上半年那张积分榜会算错。补在大白话第 9 条、范围甲第 2 条、验收乙第 8 条，附二、附三跟着换了。
- 同一件事在 [T202](T202-identity-retry-stored-originals.md) 第 369 行、[T271](T271-stored-pages-champions-league-and-playoffs.md) 第 131 行都记过「等 C40 一起定」。

**它帮我们比赔率多知道什么**：不给模型加新东西。改的是考法：现在考的是一个少看了三四千场老比赛的模型，和换上以后每天用的那个不一样；改完，考的就是要用的那一个。

## 大白话

1. **每天出预测**，模型把库里踢完的比赛全拿来学，什么时候补进库的都算。
2. **大考**是假装回到过去：从 2025 年 8 月起一个星期一个星期地重新猜，每个星期只许用「那时候已经知道的」。程序拿「我们哪天存进库」当「哪天知道」。
3. **毛病**：这五个联赛有一大批老比赛（多半是 2012 到 2020 年的，还有日职今年 2 到 6 月的 200 来场），是十一月以后才从接口补进来的。大考考到十月，程序还当它们没踢过。
4. **技术统计也跟着丢**：同一场比赛在库里常有两行，一行是 football-data 的，一行是接口的；射门、首发、教练都挂在接口那一行上。「这两行是同一场」这句证明也是十一月以后才写的，证明没生效，那一场就等于没有统计。
5. **改法**：踢完七天以后才存进来的赛果和证明，大考里当作「踢完以后下一个周一（世界时）中午十二点就知道了」。七天以内存进来的，照真的时间。这和补采的射门、球员数据用的是同一把尺子。
6. **不算偷看答案**：都是早踢完、早公开的比赛，只是我们存得晚。每个星期要考的比赛，开球都在那个星期一以后；它们的结果最早也要到再下一个星期一才看得到。
7. **新模型的完整版到哪儿都这样读**：大考、换上以后每天出预测、体检，三处一个读法。现在每天出的（`t148-v1`）、后台陪跑的（`t164-pre`）照旧，一个数不变。
8. **换上以后每天那条路为什么也要**：比赛今天全都读得到，一场不变。可每场老比赛身上记着「那时候休息了几天、近 14 天踢了几场、本季第几场」，是按那场开球时知道的赛果数的，照旧读，有一万来场数得不全。大考学的是补齐了的，每天学的是缺着的，考的和用的就差一点。
9. **点球胜负也照这把尺子**：日职 2026 年上半年踢平了要比点球，赢的拿两分、输的拿一分。那 51 场的点球也是十一月以后才采到的。只把比分的时间改早、不改点球的，这 51 场就一直不算进积分榜，榜照样排得出来，数是错的：审查窗口量过，300 个队次读到的榜全错。一起改，340 个队次全对。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（12-31 08:23 拿附二、附三写成一个临时提交，和下面每一个试着并过，主干 `515ea696`）：
   - 开着的 PR：#599（T264）、#607（T237-1）、#579（T197-2）和本单都不撞；#609（T263-1）撞 `health_check.py` 一处，两边都改了读球员那一行，都留就行。
   - [T237-4 甲](T237-4-new-teams.md)（新队让程序自己认）和本单撞 `history.py`、`t164_daily.py`、`health_check.py`：两张都给 `HistoryCorpus.__init__`、`load_corpus` 加一个开关、在同样几处传开关，还都改了读赛果、读证明前后那几行。后写的那一张两个开关都留，先后不影响结果。最好同一个窗口接着写。
   - 还没写的单子（拿各自的参考改法试的）：T269、T275、T263-2 加上本单都不多撞。T215-2（#611）和本单不撞，先后都行（12-31 试并过，见范围甲第 2 条）。T259 也动这几个文件，没有逐行试；谁后合并，谁先把主干合进来。
2. **数法**：「读得到」＝程序自己在那个截点读出来、拿去训练的比赛（`HistoryCorpus.view`），不是库里的行数；同一场的几行算一场。「有统计」分三档（有预期进球／有射门这些／只有 football-data 的射门），照新模型的读法。体检命令读的是完整版的读法，这张单让它跟着变：哪些数该变、哪些不许变，写在验收乙第 3 条和附一第七节。五个截点各读得到多少，体检命令不数，另用附一的脚本数。
3. **实现者拿不拿得到数据**：新测试都是现造的小样本。真库上的数由核对窗口拿 `trial-scripts/T277/` 的脚本核。

## 现状（主干 `515ea696`，行号用 `grep -n` 取的）

- 尺子：`predict/goal_pricing/history.py` 第 73 行 `effective_technical_time`：采到的时间比开球晚过七天，就按开球以后下一个周一 12:00 UTC 算；没过七天照真的时间。统计、事件、首发、球员、缺阵名单的补采都已经这样读。
- 赛果：第 150 行 `_read_results`，第 199 行交给 `predict/pooled.py` 第 312 行 `source_eligible_history`。`data/model/apif_history_training.json` 里标了「照实际采到的时间算」的 15 个联赛，接口来的赛果按哪天采到、哪天核实了两队身份算知道，取晚的那个。竞彩、football-data 的赛果按各自存的时间。
- 同场证明：第 238 行 `_read_links`，带时间的证明按写下的那天算知道；第 268 行 `_groups` 在每个截点丢掉还不知道的证明。`t164_players.py` 第 844 行球员那边读的是同一份。
- 这些证明全部是 2026-11-14 以后写的；这五个联赛接口那边的球队身份是 11、12 月核实的。所以大考 11 月以前的每一个截点，既看不到接口补来的老比赛，也看不到挂在它们身上的统计。
- 大考在哪里读：`t164_replay.py` 第 1448 行 `load_corpus`，第 688 行 `_player_history`。`full`（第 1425 行）是「不是 `t164-pre`」。
- 大考报告里现在有一句「回放到这些赛果真正可知之前无法使用它们，近况资料因此偏少」（第 1325 行）。

## 范围

### 甲、`predict/goal_pricing/history.py`：加一个开关 `date_late`，默认关

1. `load_corpus(database, *, with_absences=False, date_late=False)`、`HistoryCorpus.__init__(…, date_late=False)`。
2. 开着的时候，读完赛果和证明以后改两样时间，用的就是 `effective_technical_time`：
   - **赛果**：`available_utc` 比开球晚过七天的，改成开球以后下一个周一 12:00 UTC。没有时间的（空的）照旧是空的，不补。
   - **证明**：带时间的证明，写下的时间比两行里晚的那个开球再晚过七天的，照样改。没带时间的老证明不动。
   - **点球胜负**：历史行里有 `penalties_available_utc` 这一栏的（#611 加的），也照这一条改，再和这一场比分的时间取晚的那个。没有点球的还是空的。#611 还没进主干时没有这一栏，这几行什么都不做。
3. **竞彩行里已经有 football-data 同一场的（`counterpart_id` 是 `fd:` 开头），赛果时间不改**：T126 早就给它们定了自己的钟（开球后三小时），比周一早，改了反而看到得晚。
4. 「同一场记在两天」的人工判定（`cross_day_decisions`）也照这条改生效时间。今天那张表是空的，写上是免得以后漏。
5. 改了几场、几条要数出来：`HistoryCorpus.dated_late`＝`{"results": {赛事: 场数}, "proofs": 条数}`；开关关着是 `None`。
6. `truncated()` 不用改：它从已经改过时间的行里截，截出来的那份读出来要一样（测试钉住）。

### 乙、`predict/goal_pricing/t164_players.py`

`PlayerHistory.read(…, date_late=False)`；开着时证明照甲第 2 条改，和 `history.py` 用同一个函数。

### 丙、`predict/goal_pricing/t164_replay.py`

1. 第 1448 行、第 688 行两处都传 `date_late=`「是不是完整版」。大考试跑、真跑、分段跑（`t164-v1` 这一类）都开；`t164-pre` 不开。
2. 大考里拿来对照的 `t148-v1`、`t157-b` 读的是同一份 `corpus`，跟着一起看得到——几家用的老比赛一样，才比得公平。
3. 报告：开着的时候，第 1325 行那半句换成「这样晚到的赛果和同场证明，回放里和补采的技术数据一样，按随后周一 12:00 UTC 可知计，全库共改了 N 场赛果、M 条证明。」；`manifest.json` 的 `data_background` 多一格 `dated_late`。没开的时候，文字和字段和今天一字不差。

### 丁、换上以后每天那条路、体检：和大考一个读法

1. `t164_daily.py` 第 241 行 `load_corpus`：完整版（`config.metric_profile` 是 `FULL_METRIC_PROFILE`）传 `date_late=True`；`t164-pre` 传假，读法照旧。
2. `t164_context.prepare_fold` 里完整版自己去读球员的那一处（第 420 行）、`health_check.py` 读库和读球员两处（第 332、376 行），都传 `date_late=True`。
3. 不这样改差多少，审查窗口量过（12-28 那版库，`t164-pre` 那份参数，1,151 对对阵）：训练 144,131 场里 10,897 场的休息天数、近 14 天场数、本季第几场不一样，胜平负最多差 0.26 个百分点，平均 0.02，首选 0 换。很小，可是现在改只有几行，等换上那天再改，就是考完以后又动程序。体检的 `--paths` 拿每天那条路和大考那条路逐个数比，两边读法不一样，它就会一直报差别。

### 戊、文档

`docs/ARCHITECTURE.md`：讲回放读法的那一段（第 3717 行「最后一次回放怎么派」一带）补三句：大考怎么算晚到的赛果和证明；只有完整版这样读，大考、换上以后每天、体检三处一样；现在每天的路不变。

## 不做

- **现在每天的预测一个数不动**：`daily.py`、`t150_*`、`cloud_predict.py` 不碰；`t164_daily.py` 跑 `t164-pre` 时照旧读法。
- 不改库、不改存档里的时间。时间只在大考的内存里改。
- `t164-pre`、`t157_replay.py`、`replay.py`、`level_trial.py`、`absence_replay.py` 照旧读法，免得老结果对不上。
- 不改尺子本身：还是七天、还是下一个周一 12:00 UTC。不另给赛果定一把更早的（比如开球后三小时）。
- 不动 T126 那条竞彩的钟。不动 `pooled.py`。
- 不管判改（T226）、接口写错的名单（T261）：它们有自己的生效规矩。
- 赔率不进模型；不发请求；不改数据库。
- 写单、开发、核对都不看新模型在挑参数那一段（2025-08 到 2026-06）和留出那一段（2026-07 起）的成绩；只数场数、题数、用时、两边差多大。

## 怎么交

- 分支 `codex/T277-late-history`；PR 标题 `【AI交接】T277: 大考里看得到补得晚的老比赛（照「下一个周一就知道」算）`。一个 PR，从最新的主干开。
- 附二是参考改法，附三是测试，都可以照搬，也可以写得更简单；验收照本单。
- 和 T269、T275、T263-1、T215-2 不用排先后；谁后合并，谁先把主干合进来。
- 不动工作流文件、不动 `data/`，每天的预测不变：审完、核对窗口写了「可以合并」和「每天的预测没变」，DeepSeek 自己合。
- 它改到每天那条路也要用的几个文件（现在跑的两个版本，开关都关着），合并后派一班 `operation=predict`、一次 `trial`（`{"version":"t164-pre"}`）确认，可以和别的几张共用。
- 能整张退：不写新文件、不改存档。
- **要在大考试跑（T245）以前装好**；试跑和真跑中间不许装、不许退。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附三的测试全过；老测试只改附二末尾那一处（`tests/test_t185_health_check.py` 的一个日期），别的一条都不改。
2. 下面几样各有测试：
   - 接口来的老比赛，身份晚核实的、赛果晚采到的，各一条：开关关着，核实那天以前看不到；开着，下一个周一 12:00 UTC 那一刻还看不到，过了一微秒看得到，读出来的比分和关着、到今天读到的一样。
   - 晚到的同场证明：开着，周一以后同一场的两行合成一场，统计、教练读得到；周一以前还是两场。球员那边一样（`PlayerHistory`）。
   - 七天以内知道的（正好七天也算），开着关着一个字不差。
   - 竞彩行有 football-data 同一场的，开着关着都是开球后三小时读得到；没有的，开着按周一。
   - `cross_day_decisions` 晚的改、早的不改。
   - 点球：比分早、点球晚的，点球按周一；两样都晚的，都按周一；没有点球的还是空的；竞彩行有 football-data 同一场的，比分的钟不改，点球也不早于它。
   - 截出来的那份（`truncated`）读出来和原来那份一样，没有截点以后的行。
   - 完整版：大考读库、读球员，每天那条路读库、读球员，四处都开；`t164-pre` 都不开；报告那句话和 `dated_late` 都在，老版本一字不差。
   - 整个 `src/` 里提到 `date_late` 的只有六个文件（`history.py`、`t164_players.py`、`t164_replay.py`、`t164_context.py`、`t164_daily.py`、`health_check.py`），没有 `daily.py`；默认值都是假。
3. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、整库（核对窗口合并前做，断网）

1. **正式预测**：最新那一批，改前改后逐字节一样；`t148-v1`、参数指纹 `e37857b8…` 不变。
2. **后台那份 `t164-pre`**：同一批，改前改后逐字节一样。
3. **体检命令**（`python -m zucai.predict.goal_pricing.health_check`）改前改后各跑一遍，`--compare` 比。用附一写明的那份库、第七节写明的那一批，变了的数要和第七节一样：
   - **该变的只有五样**：每年「近况」够不够场数；「休息天数」空着的；2026 年教练换没换；积分榜停在半路的那几条、跟着的 2026 年积分形势；2026 年「缺阵名单挂上了、比赛却不在训练里」的。
   - **别的一个数不许变**：训练 138,079 场、库里各项数、红线（违规 0）、要预测的那几场、同场重复、进球两种数法对账、首发、球员、缺阵。
4. **该变的变了**：拿 `trial-scripts/T277/count277.py` 在 PR 头上，关着、开着各数五个截点，`cmp277.py` 比。用的是附一写明的那份库，数要和附一逐个对上；用别的库，写明是哪一份，看两样：关着的数和主干上数的一样；开着以后，两周以前踢的比赛里「看不到的」「统计档位低的」「少首发的」「少教练的」都是 0，「用了以后的」是 0。
5. **考题**：`list277.py`。附一那份库：挑参数 13,565 → 13,745 题，留出 6,694 → 6,693 题，多出来的、没有了的和附一一样。
6. **用时和内存**：上面几趟贴出来。Claude 的数在附一；读库、读球员多出来的不该超过一成，内存不该超过 300 MB。
7. 整套测试没过的 0。
8. **日职 2026 上半年的积分榜**（本单和 #611 谁后合并，谁那张核这一条）：完整版的读法里，开球前读得到积分榜的是 340 个队次（17 轮，每轮 20 队），每一队的场数、分数和直接从比分、点球数出来的一样。附一那份 12-10 的库里没有点球，要换新的库量，写明是哪一份。

### 丙、合并以后（Claude）

- 确认运行成功；正式模型的版本、参数指纹不变，和上一班同场比没有因为这张单变的。回执。
- 大考报告出来以后：看那句话里的 N、M 和当时那份库对得上；这五个联赛的考题数讲给所有者。

## 以后要补

- 本单没有留下要补的。装上以后，再晚补进来的老比赛（T197-2 的国内联赛杯赛、T271 的附加赛）自动照这条算，不用另改。
- 大考里还有一样是「那时候其实不知道」的：接口后来改正过的比分，用的是改正以后的。每天也是这样，不归本单。

## 试做

- 附二 SHA-256 `0657dad247beca1f7acc0d59b0e73cc58548f2b7013ee147280a0f5d8df8d3ba`，附三 SHA-256 `01f8664bc7496f047221410541a36545e4d14f7faed4e5fcb27d5a3ca3847cc2`；对着主干 `70830dd6`，`git apply` 直接装得上。主干进了 #610 以后（`60d7e214`）也直接装得上，和 #612 不撞。
- 附三 14 条全过；叠上 #611 也全过，审查窗口给的那两例（真走一遍读点球）一起过。凡是碰到大考、完整版每天那条路、体检、读历史、读球员的测试，连附三一共 73 份、1,189 条，全过。`ruff` 两样都过。
- **老测试要改一处**，写在附二末尾：`tests/test_t185_health_check.py` 里「截点以后才知道的赛果不许用」那一行，赛果时间原来写的是踢完三个月，照新读法早就算知道了，测不到它要测的；改成踢完五天半、截点以后。别的老测试一条不动。
- 故意改坏十处传开关的地方（每天那条路、大考、体检、默认值），十处都有测试抓得到。审查窗口拿头一版改坏十五处读法，抓到十三处，另两处改了没有实际差别。点球那几行另外改坏三处（整段拿掉、不和比分取晚的、直接用比分的时间），都抓到。
- 脚本在试做脚本分支 `claude/trial-scripts-vu4wzz` 的 `trial-scripts/T277/`：`count277.py`、`cmp277.py`（五个截点）、`list277.py`（考题）、`same277.py`（每天那条路的指纹）、`try277.py`、`size277.py`（试两个星期，只看大小）。

## 附一 改前改后的数（Claude 12-31 量的）

**库**：12-10 还原的那一份整库，带全部技术数据和缺阵名单，6,150,815,744 字节，赛果到 2026-12-10 00:59（世界时）。断网。主干 `73111dc6` 上的程序，改前是原样，改后加附二；后来的主干（`515ea696`）只多了 #605、#592 和文档，附二照样贴得上，改的行一个字不差。

**第一节 五个截点，各读得到多少**（改前 → 改后；`count277.py`、`cmp277.py`）：

| 截点 | 读得到的比赛 | 有预期进球的 | 有射门这些的 | 有教练 | 有首发球员 | 有缺阵名单 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2025-08-04 | 114,438 → 118,031 | 7,301 → 7,303 | 8,982 = | 21,464 → 21,466 | 21,823 → 21,825 | 7,823 → 7,825 |
| 2026-01-05 | 121,824 → 125,417 | 9,579 → 9,581 | 10,365 = | 25,711 → 25,713 | 26,522 → 26,524 | 9,123 → 9,125 |
| 2026-06-29 | 127,615 → 131,388 | 12,449 → 12,762 | 11,152 → 11,207 | 29,764 → 30,142 | 30,776 → 31,186 | 10,800 → 10,802 |
| 2026-10-05 | 131,411 → 135,327 | 13,415 → 13,946 | 11,478 → 11,556 | 31,687 → 32,292 | 32,844 → 33,491 | 11,464 → 11,485 |
| 2026-12-10 | 138,065 = | 15,178 = | 11,678 = | 33,790 = | 35,358 = | 12,306 = |

- 只有 football-data 射门的那一档（5,100／5,526／5,959／6,108／6,203）一个不变。
- 「用了以后才知道的」五个截点、改前改后都是 0。
- 最后一个截点就是那份库的当天：改前改后一样。每天出预测走的就是这一种，所以不受影响。

**第二节 两个星期以前踢的比赛里，到 12-10 知道、那个截点却不知道的**：

| 截点 | 看不到的 | 统计档位低的 | 少首发球员的 | 少教练的 |
| --- | --- | --- | --- | --- |
| 2025-08-04、2026-01-05，改前 | 3,593：美职 1,732、日职 920、挪超 414、瑞超 380、芬超 147 | 0 | 0 | 0 |
| 2026-06-29，改前 | 3,773：同上，日职多到 1,100 | 230：美职 101、挪超 67、瑞超 62 | 228 | 221 |
| 2026-10-05，改前 | 3,867：同上，另有欧冠 17、欧罗巴 12、沙职 11、韩职 9、解放者杯 8、亚冠精英 7、亚运男足 6、英联赛杯 5、意大利杯 3 | 446：美职 184、瑞超 134、挪超 128 | 440 | 429 |
| 五个截点，**改后** | **0** | **0** | **0** | **0** |

2026-10-05 那个截点，改后有 7 场「国际友谊赛」不见了，同时多出 7 场「国际赛」：两行认成了同一场，按来源的先后只留一行。

**第三节 大考的考题**（`list277.py`）：

| 段 | 改前 | 改后 | 差在哪 |
| --- | ---: | ---: | --- |
| 挑参数那一段 | 13,565 | 13,745 | 多 180 场，都是日职，2026-02-06 到 06-06 |
| 留出那一段 | 6,694 | 6,693 | 少 1 场：`apif:1636324`（欧罗巴，雷恩 0:0 奥林匹亚，2026-11-04）和竞彩那一行认成了同一场，不再考两遍 |

- 改了时间的赛果 4,694 场：美职 1,989、日职 1,107、挪超 567、瑞超 547、芬超 149，这五个 4,359 场；别的 28 个赛事 335 场，最多的是欧国联 52、欧冠 49、欧罗巴 32。改了时间的同场证明 832 条。
- **核对要用这份 12-10 的库**，换一版数会大得多：审查窗口拿同一份程序在 12-28 那版库上数，改了时间的赛果 17,847 场、证明 9,310 条。多出来的，有的是后来才补进来的老比赛，有的是并队名以后重新核过身份、时间跟着往后挪的。往后每补一批、每并一次还会多，所以要赶在大考试跑以前装上。

**第四节 现在每天那条路没动**：改前改后的程序各读一遍同一份库，赛果、关联、两个截点上每天那套读法和新模型那套读法、球员那两套，十一个指纹逐个一样（`same277.py`；那以后读法一个字没改，只多了几处传开关）。

**第五节 新模型的数会动多大**（`try277.py`、`size277.py`；两个星期，只看大小，不看准不准）。胜平负三个里动得最多的那个，按百分点算：

| 那一周 | 要考的场 | 训练用的场 | 全部：平均／最多 | 五个联赛：场数、平均 | 别的：平均／最多 | 首选换了 |
| --- | ---: | --- | --- | --- | --- | ---: |
| 2024-08-26 | 460 | 101,565 → 105,158 | 0.19 到 0.20／5.36 | 47 场，1.30 到 1.34 | 0.06 到 0.07／2.54 | 1 |
| 2026-04-06 | 343 | 125,080 → 128,745 | 0.13 到 0.22／5.33 | 44 场，0.86 到 1.34 | 0.03 到 0.07／0.67 | 1 到 4 |

「到」是因为各看了三样：里面那一步、大考挑参数的起点、全打开的那一套。动得最多的两场都是美职。

**第六节 用时和内存**：读库 81 → 86 秒，读球员 95 → 98 秒，五个截点数完整个进程最高 5,714 → 5,738 MB；试两个星期全程 1,119 → 1,126 秒，最高 7,912 → 8,011 MB。

**第七节 体检命令，改前改后**（同一份库；`forecasts/2026-12-11/48467487299-1` 那一批，截点 2026-12-10 04:25（世界时），参数 `goal_pricing_t164-pre.json`；改前是主干 `cf820a3f`，改后是主干 `515ea696` 加附二，中间只多一个 #592，它不改数）。训练都是 138,079 场，红线违规都是 0。变了的只有下面这些，都按队次数（一场两队）：

| 比赛年份 | 有近况的 | 休息天数空着的 |
| --- | ---: | ---: |
| 2012 | 4,388 → 4,980 | 1,003 → 630 |
| 2013 | 4,281 → 4,829 | 536 → 192 |
| 2014 | 4,511 → 5,159 | 687 → 338 |
| 2015 | 4,907 → 5,577 | 687 → 283 |
| 2016 | 8,653 → 9,714 | 1,405 → 794 |
| 2017 | 10,243 → 11,315 | 1,023 → 401 |
| 2018 | 10,546 → 11,798 | 941 → 325 |
| 2019 | 10,847 → 12,010 | 1,260 → 669 |
| 2020 | 8,194 → 9,215 | 797 → 280 |
| 2021 | 18,458 → 18,517 | 441 → 415 |
| 2026 | 21,075 → 21,164 | 354 → 325 |

- 2026 年近况多出来的 89 队次：日职 74、日乙 11、日联赛杯 4。教练没换的 18,049 → 18,101，换了的 3,196 → 3,149，不知道的 4,329 → 4,324。缺阵名单挂上了、比赛却不在训练里的 132 → 109。
- 积分榜停在半路的 8 条 → 6 条。美职 2023、韩职 2026 那两条没有了：本来要等到 11 月写下一行才接着排，照新读法那一行早就知道了。
- **2026 年有积分榜的 16,220 → 16,160 队次，少了 60**：澳超多 12、韩职多 8，美职少 2，**日乙少 78**（148 → 70）。日乙那条是这样来的：9 月 5 日山形山神对甲府风林，赛果 11 月 1 日才存；这一行记在竞彩的「甲府风林」名下，接口的那一行是另一支队，一个联赛多出一支队，程序就把榜停了。照新读法 9 月 7 日就知道这一场，榜也就早停八周。这是队名没并的毛病，不是读法的毛病：甲府风林（接口编号 308）在 [T237](T237-team-names-all-at-once.md) 的队名大单里，并了就不停。
- 上面这份库里没有点球，也没有 #611。换成带点球的库、两张都装上，2026 年有积分榜的改后那个数还要多日职的 340 队次（审查窗口量的）。

**第八节 审查窗口 12-25 数的**（今天看得到的有统计的训练比赛／大考看得到的）：日职 1,168／0，芬超 171／0，美职 1,195／999，挪超 591／463，瑞超 598／462。那时候的库和数法和上面不完全一样，方向一样。

## 附二 参考改法

对着主干 `70830dd6`。

````diff
diff --git a/src/zucai/predict/goal_pricing/health_check.py b/src/zucai/predict/goal_pricing/health_check.py
index a6e075215..ba8a8adfe 100644
--- a/src/zucai/predict/goal_pricing/health_check.py
+++ b/src/zucai/predict/goal_pricing/health_check.py
@@ -329,7 +329,7 @@ def inspect_inputs(database, batch_dir, parameters, *, paths=False):
         archive = health_archive.inventory(db, database, cutoff, linked_inputs)
     with reads.observe():
         with _measure(times, "corpus"):
-            corpus = history.load_corpus(database, with_absences=True)
+            corpus = history.load_corpus(database, with_absences=True, date_late=True)
             venues = NeutralVenues.read()
             zones = read_league_zones()
             engine = _read_session(database)
@@ -373,7 +373,9 @@ def inspect_inputs(database, batch_dir, parameters, *, paths=False):
             del corpus
         gc.collect()
         with _measure(times, "players"):
-            players = PlayerHistory.read(database, with_absences=False, full_metrics=True)
+            players = PlayerHistory.read(
+                database, with_absences=False, full_metrics=True, date_late=True
+            )
             census.player_inputs(players, rows, prepared, targets)
             turned = Counter(role for _, role in players.swapped_pages)
         training = census.summary(rows, linked_inputs, archive["years"])
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index 2459ed14e..936f99180 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -85,6 +85,11 @@ def effective_technical_time(kickoff, captured, available, basis, *, policy=CONS
     return max(captured, utc(available)) if available is not None else None
 
 
+def _dated(kickoff, known):
+    """A fact stored more than seven days late counts as known like back-filled statistics."""
+    return effective_technical_time(kickoff, known, known, "captured")
+
+
 @dataclass(frozen=True, slots=True)
 class _Observation:
     captured: pd.Timestamp
@@ -265,6 +270,43 @@ def _read_links(session, fixtures):
     return [(left, right, None) for left, right in sorted(legacy)] + timed
 
 
+def _date_links(fixtures, links):
+    """Date late same-match proofs. Without its proof a provider row lends no statistics."""
+    return [
+        (
+            left,
+            right,
+            known and _dated(max(fixtures[key]["kickoff_utc"] for key in (left, right)), known),
+        )
+        for left, right, known in links
+    ]
+
+
+def _date_results(fixtures, results):
+    """Date late results and late rulings on one match booked twice. Count them by league."""
+    if results.empty:
+        return results, {}
+    results = results.copy()
+    late = results.available_utc - results.kickoff_utc > _7_DAYS
+    # T126 already gives lottery rows with a football-data counterpart a clock of their own.
+    late &= ~(results.source.eq("jc") & results.counterpart_id.str.startswith("fd:", na=False))
+    rows = results.loc[late]
+    results.loc[late, "available_utc"] = [
+        _dated(row.kickoff_utc, row.available_utc) for row in rows.itertuples()
+    ]
+    if "penalties_available_utc" in results:
+        # A shootout belongs to its match. It cannot stay hidden for months after the score.
+        known = results.penalties_available_utc.notna()
+        results.loc[known, "penalties_available_utc"] = [
+            max(row.available_utc, _dated(row.kickoff_utc, row.penalties_available_utc))
+            for row in results.loc[known].itertuples()
+        ]
+    for row in results.attrs.get("cross_day_decisions", ()):
+        kickoff = max(fixtures[key]["kickoff_utc"] for key in row["match_ids"])
+        row["effective_utc"] = _dated(kickoff, utc(row["effective_utc"])).isoformat()
+    return results, rows.league.value_counts().to_dict()
+
+
 def _groups(fixtures, links, cutoff):
     groups = {}
     for left, right, known in links:
@@ -624,7 +666,7 @@ def _full_training_rows(rows):
 class HistoryCorpus:
     """One offline archive scan with independent training and target-time views."""
 
-    def __init__(self, session, *, with_absences=False, absence_root=None):
+    def __init__(self, session, *, with_absences=False, absence_root=None, date_late=False):
         fixtures = _read_fixtures(session)
         team_names = dict(session.execute(select(Team.id, Team.name)).all())
         entries, stored = _read_awarded(session)
@@ -636,6 +678,12 @@ class HistoryCorpus:
         self._fixtures = fixtures
         self._links = _read_links(session, fixtures)
         self._results = _read_results(session, fixtures, self._links)
+        self.dated_late = None
+        if date_late:
+            links, self._links = self._links, _date_links(fixtures, self._links)
+            self._results, leagues = _date_results(fixtures, self._results)
+            proofs = sum(old != new for old, new in zip(links, self._links, strict=True))
+            self.dated_late = dict(results=leagues, proofs=proofs)
         usable = set(self._results.match_id) if entries and not self._results.empty else set()
         self.awarded = awarded_results.bind(entries, stored, usable)
         unread = awarded_results.unread_pages(listed)
@@ -1258,15 +1306,24 @@ class HistoryCorpus:
         return [dict(row, **archive.cells(row, cutoff, mode=mode)) for row in targets]
 
 
-def load_corpus(database, *, with_absences=False):
-    """Open the existing archive as an immutable read-only SQLite file."""
+def load_corpus(database, *, with_absences=False, date_late=False):
+    """Open the existing archive as an immutable read-only SQLite file.
+
+    Only the full version passes date_late. An early week, in the replay or in the training
+    rows of a daily run, then reads the old matches that this archive stored months later.
+    """
     path = Path(database).resolve(strict=True)
     uri = path.as_uri() + "?mode=ro&immutable=1"
     engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
     try:
         with Session(engine) as session:
             session.connection().exec_driver_sql("PRAGMA query_only=ON")
-            return HistoryCorpus(session, with_absences=with_absences, absence_root=path.parent)
+            return HistoryCorpus(
+                session,
+                with_absences=with_absences,
+                absence_root=path.parent,
+                date_late=date_late,
+            )
     finally:
         engine.dispose()
 
diff --git a/src/zucai/predict/goal_pricing/t164_context.py b/src/zucai/predict/goal_pricing/t164_context.py
index fac0c519d..47fc84c49 100644
--- a/src/zucai/predict/goal_pricing/t164_context.py
+++ b/src/zucai/predict/goal_pricing/t164_context.py
@@ -417,7 +417,9 @@ def prepare_fold(
     if full_metrics and players is None:
         if database is None:
             raise ValueError("T164 准备截点需要只读球员数据来源")
-        players = PlayerHistory.read(database, with_absences=True, full_metrics=True)
+        players = PlayerHistory.read(
+            database, with_absences=True, full_metrics=True, date_late=True
+        )
     if full_metrics:
         key += (players.cache_token,)
     cache = shared.setdefault(key, {})
diff --git a/src/zucai/predict/goal_pricing/t164_daily.py b/src/zucai/predict/goal_pricing/t164_daily.py
index 0fb8c3f73..186eaa242 100644
--- a/src/zucai/predict/goal_pricing/t164_daily.py
+++ b/src/zucai/predict/goal_pricing/t164_daily.py
@@ -238,7 +238,8 @@ def build_attachments(
     )
     trial = Trial(**config.trial)
     started = perf_counter()
-    corpus = load_corpus(Path(database), with_absences=True)
+    full = config.metric_profile == FULL_METRIC_PROFILE
+    corpus = load_corpus(Path(database), with_absences=True, date_late=full)
     zones = read_league_zones()
     engine = _read_session(Path(database).resolve())
     try:
@@ -262,7 +263,7 @@ def build_attachments(
                     zones,
                     rounds,
                     cutoff=cutoff,
-                    full_profile=config.metric_profile == FULL_METRIC_PROFILE,
+                    full_profile=full,
                 ),
                 zones=zones,
                 database=database,
diff --git a/src/zucai/predict/goal_pricing/t164_players.py b/src/zucai/predict/goal_pricing/t164_players.py
index 70cb9304e..f82336b56 100644
--- a/src/zucai/predict/goal_pricing/t164_players.py
+++ b/src/zucai/predict/goal_pricing/t164_players.py
@@ -21,6 +21,7 @@ from zucai.predict.goal_pricing import awarded_results
 from zucai.predict.goal_pricing.absence_history import SIDES, AbsenceHistory
 from zucai.predict.goal_pricing.history import (
     CONSERVATIVE,
+    _date_links,
     _read_awarded,
     _read_fixtures,
     _read_links,
@@ -810,7 +811,7 @@ class PlayerHistory:
         return self._known(rows, cutoff, players_only=False)
 
     @classmethod
-    def read(cls, database, *, with_absences=True, full_metrics=False):
+    def read(cls, database, *, with_absences=True, full_metrics=False, date_late=False):
         path = Path(database).resolve(strict=True)
         uri = path.as_uri() + "?mode=ro&immutable=1"
         engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
@@ -838,10 +839,11 @@ class PlayerHistory:
                     path.parent / "state/audit/stats_ingest_audit.csv", records, fixtures
                 )
                 turned = _turn_swapped(records, _read_booked(session), captures)
+                links = _read_links(session, fixtures)
                 history = cls(
                     records,
                     fixtures,
-                    _read_links(session, fixtures),
+                    _date_links(fixtures, links) if date_late else links,
                     absences,
                     captures,
                     full_metrics=full_metrics,
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index cb077d3f5..0805bfef0 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -689,10 +689,9 @@ class Replay:
         from zucai.predict.goal_pricing.t164_players import PlayerHistory
 
         if self._players is None:
+            full = self.metric_profile == FULL_METRIC_PROFILE
             self._players = PlayerHistory.read(
-                self.database,
-                with_absences=True,
-                full_metrics=self.metric_profile == FULL_METRIC_PROFILE,
+                self.database, with_absences=True, full_metrics=full, date_late=full
             )
         return self._players
 
@@ -1250,7 +1249,7 @@ def _read_confirmations(path, data_commit):
     return document["confirmations"]
 
 
-def _background(database, archive, manifest):
+def _background(database, archive, manifest, dated=None):
     coverage = json.loads((archive / "state/stats_coverage.json").read_bytes())
     latest = max(
         (
@@ -1319,10 +1318,16 @@ def _background(database, archive, manifest):
         engine.dispose()
     amount = sum(count for _, count in delayed)
     top = "、".join(f"{name} {count:,} 条" for name, count in delayed[:6])
+    late = "回放到这些赛果真正可知之前无法使用它们，近况资料因此偏少。"
+    if dated is not None:
+        late = (
+            "这样晚到的赛果和同场证明，回放里和补采的技术数据一样，按随后周一 12:00 UTC 可知计，"
+            f"全库共改了 {sum(dated['results'].values()):,} 场赛果、{dated['proofs']:,} 条证明。"
+        )
     text = (
         f"这份归档里，9、10 月的竞彩比赛有 {jc_batch:,} 条赛果到北京时间 11 月 1 日才可见。"
         f"从 2026-03-03 UTC 起至固定归档，赛果晚于开球七天以上才可见的共有 {amount:,} 条。"
-        f"前几名为 {top or '无'}。回放到这些赛果真正可知之前无法使用它们，近况资料因此偏少。"
+        f"前几名为 {top or '无'}。{late}"
     )
     return dict(
         coverage_text=coverage_text,
@@ -1332,6 +1337,7 @@ def _background(database, archive, manifest):
         delayed_rows=amount,
         delayed_by_league=dict(delayed),
         september_october_jc_rows_visible_nov1=jc_batch,
+        **({} if dated is None else {"dated_late": dated}),
     )
 
 
@@ -1445,7 +1451,7 @@ def run(
         raise ValueError("回放截止不能晚于固定归档")
     provenance = json.loads(t157_selection.read_bytes())
     t157 = T157Trial(**provenance["selected"]["t157-b"])
-    corpus = load_corpus(database, with_absences=True)
+    corpus = load_corpus(database, with_absences=True, date_late=full)
     zones = read_league_zones()
     engine = _read_session(database)
     try:
@@ -1624,7 +1630,7 @@ def run(
             if trial
             else ("初步（数据没补全）" if version == "t164-pre" else "最终回放"),
             bet_allowed=False,
-            data_background=_background(database, archive, manifest),
+            data_background=_background(database, archive, manifest, corpus.dated_late),
             elapsed_seconds=monotonic() - started,
             workers=workers,
             audit=audit,
diff --git a/tests/test_t185_health_check.py b/tests/test_t185_health_check.py
index ac3d619a0..62dd98158 100644
--- a/tests/test_t185_health_check.py
+++ b/tests/test_t185_health_check.py
@@ -151,11 +151,12 @@ def test_archive_counts_and_stable_output(injury_database, tmp_path, capsys):
         duplicate = _fixture(session, "jc:dup", kickoff=utc("2024-09-02T12:00:01Z"), league="英超")
         duplicate.home_team_id = 4
         duplicate.away_team_id = 2
+        # Known after the cutoff. More than a week would count from the next Monday.
         _fixture(
             session,
             "fd:future",
             kickoff=utc("2024-09-06T12:00Z"),
-            available=utc("2024-12-12T00:00Z"),
+            available=utc("2024-09-12T00:00Z"),
         ).home_team_id = 3
         session.add(
             Result(
````

## 附三 测试

存成 `tests/test_t277_late_history.py`。

````python
"""T277: the full version reads old matches that were stored late. Older versions do not."""

import json
from pathlib import Path

import pandas as pd
import pytest

import test_t245_full_replay as full_replay
from test_injuries_storage import injury_database as injury_database
from test_t142_history import KICKOFF, TEAMS, _coach, _fixture, _stat
from test_t142_history import db_session as db_session
from test_t164_players import _past_players
from test_t164_version_parameters import selected_document
from test_t185_health_check import _run as run_health_check
from test_t212_cache_order import archive as archive
from test_t245_full_replay import inputs as inputs
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result, Team
from zucai.predict.goal_pricing import history, t164_context, t164_daily, t164_replay
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.version_parameters import write_version_parameters
from zucai.result_source_identity import record_result_identity
from zucai.result_source_links import record_result_link

MONDAY = pd.Timestamp("2026-08-10T12:00Z")  # KICKOFF is the Tuesday before.
INSTANT = pd.Timedelta(microseconds=1)
WEEK = pd.Timedelta(days=7)
LATE = pd.Timedelta(days=120)


def _corpora(session):
    session.flush()
    return history.HistoryCorpus(session), history.HistoryCorpus(session, date_late=True)


def _ids(corpus, at):
    return [row["match_id"] for row in corpus.view(at)]


@pytest.mark.parametrize("cause", ["identity", "result"])
def test_match_known_months_later_counts_from_the_next_monday(db_session, cause):
    late = dict(identity=KICKOFF + LATE, result=KICKOFF + pd.Timedelta(hours=4))
    for team in TEAMS:
        db_session.get(Team, team).aliases = [f"apif:美职:team:{team}"]
    match = _fixture(
        db_session,
        "apif:12",
        league="美职",
        available=KICKOFF + LATE if cause == "result" else None,
    )
    record_result_identity(db_session, match, late[cause])
    plain, dated = _corpora(db_session)
    assert _ids(plain, KICKOFF + LATE) == [] and _ids(plain, KICKOFF + LATE + INSTANT) != []
    assert _ids(dated, MONDAY) == [] and _ids(dated, MONDAY + INSTANT) == [match.match_id]
    [then], [today] = dated.view(MONDAY + INSTANT), plain.view(KICKOFF + LATE + INSTANT)
    assert (then["home_goals"], then["away_goals"]) == (today["home_goals"], today["away_goals"])
    assert plain.dated_late is None and dated.dated_late == dict(results={"美职": 1}, proofs=0)


def test_late_proof_lends_technical_rows_from_the_same_monday(db_session):
    fd, api = _fixture(db_session, "fd:E0:one"), _fixture(db_session, "apif:172")
    record_result_link(db_session, api, fd, KICKOFF + LATE)
    _stat(db_session, api, "expected_goals", "home", 24 * 200, 1.3)
    _coach(db_session, api, "away", 24 * 200, 55)
    plain, dated = _corpora(db_session)
    # Without its proof the provider row stays a match of its own.
    assert len(plain.view(MONDAY + INSTANT)) == len(dated.view(MONDAY)) == 2
    [row] = dated.view(MONDAY + INSTANT)
    assert row["member_ids"] == (api.match_id, fd.match_id)
    assert row["home_stats"] == {"expected_goals": 1.3} and row["away_coach_id"] == 55
    [today] = plain.view(KICKOFF + LATE + INSTANT)
    assert {k: v for k, v in row.items() if "utc" not in k} == {
        k: v for k, v in today.items() if "utc" not in k
    }
    assert dated.dated_late == dict(results={}, proofs=1)


def test_rows_known_within_a_week_keep_their_own_time(db_session):
    fd = _fixture(db_session, "fd:E0:one", available=KICKOFF + WEEK)
    api = _fixture(db_session, "apif:172")
    record_result_link(db_session, api, fd, KICKOFF + WEEK)
    later = _fixture(db_session, "fd:E0:two", KICKOFF + pd.Timedelta(days=1))
    plain, dated = _corpora(db_session)
    assert dated.dated_late == dict(results={}, proofs=0)
    pd.testing.assert_frame_equal(plain._results, dated._results)
    assert plain._links == dated._links
    for at in (KICKOFF + WEEK, KICKOFF + WEEK + INSTANT, MONDAY + INSTANT):
        assert plain.view(at) == dated.view(at)
    assert later.match_id in _ids(dated, KICKOFF + pd.Timedelta(days=2))


def test_lottery_rows_with_an_fd_counterpart_keep_their_older_clock(db_session):
    # T126 lets them count from three hours after kickoff, before that Monday.
    _fixture(db_session, "jc:one", available=KICKOFF + LATE, counterpart="fd:E0:gone")
    _fixture(db_session, "jc:two", KICKOFF + pd.Timedelta(days=1), available=KICKOFF + LATE)
    plain, dated = _corpora(db_session)
    early = KICKOFF + pd.Timedelta(hours=4)
    assert _ids(plain, early) == _ids(dated, early) == ["jc:one"]
    assert _ids(plain, MONDAY + INSTANT) == ["jc:one"]
    assert _ids(dated, MONDAY + INSTANT) == ["jc:one", "jc:two"]
    assert dated.dated_late["results"] == {"离线赛事": 1}


def test_a_late_shootout_is_dated_like_its_score(db_session):
    # T215-2 adds this clock to the rows. Here it is set by hand.
    soon, late = KICKOFF + pd.Timedelta(days=2), KICKOFF + LATE
    clocks = {
        "fd:1": (soon, soon),
        "fd:2": (soon, late),
        "fd:3": (late, late),
        "fd:4": (late, None),
        "jc:5": (late, late),
    }
    for key, (score, _) in clocks.items():
        counterpart = "fd:E0:gone" if key == "jc:5" else None
        _fixture(db_session, key, available=score, counterpart=counterpart)
    db_session.flush()
    corpus = history.HistoryCorpus(db_session)
    shootouts = [clocks[key][1] for key in corpus._results.match_id]
    rows = corpus._results.assign(penalties_available_utc=pd.Series(shootouts, dtype=object))
    dated, _ = history._date_results(corpus._fixtures, rows)
    found = {row.match_id: row for row in dated.itertuples()}
    assert {key: row.available_utc for key, row in found.items()} == {
        "fd:1": soon,
        "fd:2": soon,
        "fd:3": MONDAY,
        "fd:4": MONDAY,
        "jc:5": late,  # T126 has its own clock for this row.
    }
    assert {key: row.penalties_available_utc for key, row in found.items()} == {
        "fd:1": soon,
        "fd:2": MONDAY,
        "fd:3": MONDAY,
        "fd:4": None,
        "jc:5": late,
    }
    assert rows.penalties_available_utc.tolist() == shootouts


def test_late_ruling_on_one_match_booked_twice_moves_with_its_matches(db_session):
    first = _fixture(db_session, "apif:1")
    second = _fixture(db_session, "apif:2", KICKOFF + pd.Timedelta(days=1))
    db_session.flush()
    corpus = history.HistoryCorpus(db_session)
    pair = dict(match_ids=[first.match_id, second.match_id], decision="same", decision_id="x")
    late, soon = (KICKOFF + LATE).isoformat(), (KICKOFF + pd.Timedelta(days=3)).isoformat()
    corpus._results.attrs["cross_day_decisions"] = [
        dict(pair, effective_utc=late),
        dict(pair, effective_utc=soon),
    ]
    results, _ = history._date_results(corpus._fixtures, corpus._results)
    rulings = results.attrs["cross_day_decisions"]
    assert [pd.Timestamp(row["effective_utc"]) for row in rulings] == [MONDAY, pd.Timestamp(soon)]


def test_pruned_copy_reads_the_same_and_nothing_from_the_future(db_session):
    fd, api = _fixture(db_session, "fd:E0:one"), _fixture(db_session, "apif:172")
    record_result_link(db_session, api, fd, KICKOFF + LATE)
    _stat(db_session, api, "shots", "home", 24 * 200, 5)
    _fixture(db_session, "fd:E0:two", KICKOFF + pd.Timedelta(days=5), available=KICKOFF + LATE)
    _, dated = _corpora(db_session)
    for cutoff in (MONDAY, MONDAY + INSTANT, KICKOFF + LATE):
        rows = dated.view(cutoff)
        assert dated.truncated(cutoff).view(cutoff) == rows
        assert history.future_rows_used(rows, cutoff) == 0


def test_players_reach_the_old_match_through_a_late_proof(injury_database):
    _past_players(injury_database)  # The page of this match is stored with fd:older.
    kickoff = pd.Timestamp("2024-08-20T12:00Z")
    engine = get_engine(injury_database)
    try:
        with session_scope(engine) as session:
            old = session.get(Match, "fd:older")
            twin = Match(
                match_id="fdorg:55",
                source="fdorg",
                league=old.league,
                home_team_id=old.home_team_id,
                away_team_id=old.away_team_id,
                kickoff_utc=old.kickoff_utc,
                status="finished",
            )
            session.add(twin)
            session.flush()
            record_result_link(session, twin, old, kickoff + LATE)
    finally:
        engine.dispose()
    monday = pd.Timestamp("2024-08-26T12:00Z")
    plain = PlayerHistory.read(injury_database, full_metrics=True)
    dated = PlayerHistory.read(injury_database, full_metrics=True, date_late=True)
    row = dict(plain._fixtures["fdorg:55"], match_id="fdorg:55")
    assert plain._members(row, kickoff + LATE) == ("fdorg:55",)
    assert dated._members(row, monday) == ("fdorg:55",)
    for history_, at in ((dated, monday + INSTANT), (plain, kickoff + LATE + INSTANT)):
        assert history_._members(row, at) == ("fd:older", "fdorg:55")
        assert len(history_._appearances(("fd:older", "fdorg:55"), "home", kickoff, at)) == 11
    assert dated.truncated(monday)._members(row, monday) == ("fdorg:55",)


class _Read(Exception):
    pass


@pytest.mark.parametrize("version, asked", [("t164-v99", True), ("t164-pre", False)])
def test_only_the_full_version_asks_for_it(inputs, monkeypatch, tmp_path, version, asked):
    seen = []

    def read(database, **options):
        seen.append(options)
        raise _Read

    # The replay and the daily run of one version read the same history.
    monkeypatch.setattr(full_replay, "VERSION", version)
    monkeypatch.setattr(t164_replay, "load_corpus", read)
    monkeypatch.setattr(t164_daily, "load_corpus", read)
    with pytest.raises(_Read):
        inputs("stopped")
    profile = t164_replay.FULL_METRIC_PROFILE if asked else t164_replay.LEGACY_METRIC_PROFILE
    chosen = dict(selected_document(), model_version=version)
    write_version_parameters(
        tmp_path / "chosen.json", chosen | ({"metric_profile": profile} if asked else {})
    )
    with pytest.raises(_Read):
        t164_daily.build_attachments(
            "unused",
            [],
            "1-1",
            code_sha="a" * 40,
            formal_seconds=None,
            technical=None,
            requested_version=version,
            params_path=tmp_path / "chosen.json",
        )
    assert seen == [dict(with_absences=True, date_late=asked)] * 2

    monkeypatch.setattr(PlayerHistory, "read", read)
    worker = object.__new__(t164_replay.Replay)
    worker.database, worker._players, worker.metric_profile = "unused", None, profile
    with pytest.raises(_Read):
        worker._player_history()
    players = dict(with_absences=True, full_metrics=asked, date_late=asked)
    assert seen.pop() == players
    if asked:
        with pytest.raises(_Read):
            t164_context.prepare_fold(
                None,
                MONDAY,
                parameters=None,
                schedule=None,
                zones=None,
                database="unused",
                metric_profile=profile,
            )
        assert seen.pop() == players


def test_health_check_reads_like_the_full_version(injury_database, monkeypatch, tmp_path):
    seen = []

    def watch(owner, name):
        real = getattr(owner, name)

        def read(*args, **options):
            seen.append((name, options.get("date_late")))
            return real(*args, **options)

        monkeypatch.setattr(owner, name, read)

    watch(history, "load_corpus")
    watch(PlayerHistory, "read")
    run_health_check(injury_database, tmp_path)
    assert seen == [("load_corpus", True), ("read", True)]


def test_final_replay_says_what_it_moved(inputs, archive):
    engine = get_engine(archive)
    try:
        with session_scope(engine) as session:
            moved = session.query(Result).filter(Result.match_id == "fd:older").one_or_none()
            assert moved is None or moved.available_utc
    finally:
        engine.dispose()
    out = inputs("told")
    background = json.loads((out / "manifest.json").read_bytes())["data_background"]
    assert set(background["dated_late"]) == {"results", "proofs"}
    assert "按随后周一 12:00 UTC 可知计" in background["delay_text"]
    assert "回放到这些赛果真正可知之前无法使用它们" not in background["delay_text"]
    assert background["delay_text"] in (out / "README.md").read_text(encoding="utf-8")


def test_the_formal_daily_forecast_never_mentions_the_switch():
    source = Path(history.__file__).parents[2]
    users = {p.name for p in source.rglob("*.py") if "date_late" in p.read_text(encoding="utf-8")}
    assert users == {
        "history.py",
        "t164_context.py",
        "t164_daily.py",
        "t164_players.py",
        "t164_replay.py",
        "health_check.py",
    }
    assert history.load_corpus.__kwdefaults__["date_late"] is False
    assert PlayerHistory.read.__func__.__kwdefaults__["date_late"] is False
````
