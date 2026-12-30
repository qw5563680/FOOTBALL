# T277 大考里看得到补得晚的老比赛：照「踢完以后下一个周一就知道了」算

## 来源

- 小毛病清单 C40。审查窗口 2026-12-25 数出来的，Claude 12-31 拿 12-10 的整库重数（附一）。
- **所有者 2026-12-31 03:32 定的**（频道转达，服务器抄下的原话）：「告诉经理和审查，行，大考里也让它看得到」。问的是：日职、美职、挪超、瑞超、芬超有一大批老比赛是十一月、十二月才补进库的，大考里当它们「踢完以后下一个周一就知道了」，行不行。问的时候写明了：每天的预测一个数不动，不花钱，不多问接口，能整个退，大考以前装好。
- 用的尺子不是新的：[T164](T164-full-model-and-base-data.md) 第 7 条（所有者 12-06 同意）定过，补采来的历史技术数据和球员数据就照这一条算。这张单把漏掉的两样补上：**晚到的赛果**，和**晚到的「这两行是同一场」的证明**。
- 同一件事在 [T202](T202-identity-retry-stored-originals.md) 第 369 行、[T271](T271-stored-pages-champions-league-and-playoffs.md) 第 131 行都记过「等 C40 一起定」。

**它帮我们比赔率多知道什么**：不给模型加新东西。改的是考法：现在考的是一个少看了三四千场老比赛的模型，和换上以后每天用的那个不一样；改完，考的就是要用的那一个。

## 大白话

1. **每天出预测**，模型把库里踢完的比赛全拿来学，什么时候补进库的都算。
2. **大考**是假装回到过去：从 2025 年 8 月起一个星期一个星期地重新猜，每个星期只许用「那时候已经知道的」。程序拿「我们哪天存进库」当「哪天知道」。
3. **毛病**：这五个联赛有一大批老比赛（多半是 2012 到 2020 年的，还有日职今年 2 到 6 月的 200 来场），是十一月以后才从接口补进来的。大考考到十月，程序还当它们没踢过。
4. **技术统计也跟着丢**：同一场比赛在库里常有两行，一行是 football-data 的，一行是接口的；射门、首发、教练都挂在接口那一行上。「这两行是同一场」这句证明也是十一月以后才写的，证明没生效，那一场就等于没有统计。
5. **改法**：踢完七天以后才存进来的赛果和证明，大考里当作「踢完以后下一个周一（世界时）中午十二点就知道了」。七天以内存进来的，照真的时间。这和补采的射门、球员数据用的是同一把尺子。
6. **不算偷看答案**：都是早踢完、早公开的比赛，只是我们存得晚。每个星期要考的比赛，开球都在那个星期一以后；它们的结果最早也要到再下一个星期一才看得到。
7. **只有大考这样读**。每天出预测、后台陪跑的那一份、体检，一个数不变。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（12-31 04:54 拿附二的参考改法写成一个临时提交，和下面每一个试着并过，主干 `3a74fbc4`；后来只进了一张文档 PR 和 #592，06:28 拿新主干又试了一遍，一样）：
   - 开着的 PR：#607（T237-1）、#579（T197-2）和本单都不撞（#579 自己和主干撞的那六个文件，没有本单的）；#592（T260）已经进了主干，附二照样贴得上。#599（T264）05:40 并过主干的新头，和本单也不撞。
   - [T237-4 甲](T237-4-new-teams.md)（新队让程序自己认）和本单撞 `history.py`：两张都给 `HistoryCorpus.__init__`、`load_corpus` 加一个开关，还都改了读赛果、读证明前后那几行。后写的那一张两个开关都留，先后不影响结果。最好同一个窗口接着写。
   - 还没写的单子（拿各自的参考改法试的）：T269、T275、T263-1、T263-2 加上本单都不多撞。T259、T215-2 也动这几个文件，没有逐行试；谁后合并，谁先把主干合进来。
2. **数法**：「读得到」＝程序自己在那个截点读出来、拿去训练的比赛（`HistoryCorpus.view`），不是库里的行数；同一场的几行算一场。「有统计」分三档（有预期进球／有射门这些／只有 football-data 的射门），照新模型的读法。体检命令只数「今天」这一个截点，今天什么都知道，所以体检的数一个都不该变（验收乙第 3 条），本单要变的数另用附一的脚本数。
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

### 丁、文档

`docs/ARCHITECTURE.md`：讲回放读法的那一段（第 3717 行「最后一次回放怎么派」一带）补三句：大考怎么算晚到的赛果和证明；只有完整版回放这样读；每天的路不变。

## 不做

- **每天的路一个字不动**：`daily.py`、`t164_daily.py`、`health_check.py`、`t150_*`、`cloud_predict.py` 都不传这个开关。每天出预测的截点就是当天，全都已经知道，用不着。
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
- 和 T269、T275、T263-1 不用排先后；谁后合并，谁先把主干合进来。
- 不动工作流文件、不动 `data/`，每天的预测不变：审完、核对窗口写了「可以合并」和「每天的预测没变」，DeepSeek 自己合。
- 它改到每天那条路也要用的两个文件（开关关着），合并后派一班 `operation=predict` 确认，可以和别的几张共用。
- 能整张退：不写新文件、不改存档。
- **要在大考试跑（T245）以前装好**；试跑和真跑中间不许装、不许退。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附三的测试全过；老测试一条都不改。
2. 下面几样各有测试：
   - 接口来的老比赛，身份晚核实的、赛果晚采到的，各一条：开关关着，核实那天以前看不到；开着，下一个周一 12:00 UTC 那一刻还看不到，过了一微秒看得到，读出来的比分和关着、到今天读到的一样。
   - 晚到的同场证明：开着，周一以后同一场的两行合成一场，统计、教练读得到；周一以前还是两场。球员那边一样（`PlayerHistory`）。
   - 七天以内知道的（正好七天也算），开着关着一个字不差。
   - 竞彩行有 football-data 同一场的，开着关着都是开球后三小时读得到；没有的，开着按周一。
   - `cross_day_decisions` 晚的改、早的不改。
   - 截出来的那份（`truncated`）读出来和原来那份一样，没有截点以后的行。
   - 完整版回放两处都开、`t164-pre` 两处都不开；报告那句话和 `dated_late` 都在，老版本一字不差。
   - 整个 `src/` 里提到 `date_late` 的只有三个文件；默认值都是假。
3. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、整库（核对窗口合并前做，断网）

1. **正式预测**：最新那一批，改前改后逐字节一样；`t148-v1`、参数指纹 `e37857b8…` 不变。
2. **后台那份 `t164-pre`**：同一批，改前改后逐字节一样。
3. **体检命令**（`python -m zucai.predict.goal_pricing.health_check`）改前改后一个数不变。
4. **该变的变了**：拿 `trial-scripts/T277/count277.py` 在 PR 头上，关着、开着各数五个截点，`cmp277.py` 比。用的是附一写明的那份库，数要和附一逐个对上；用别的库，写明是哪一份，看两样：关着的数和主干上数的一样；开着以后，两周以前踢的比赛里「看不到的」「统计档位低的」「少首发的」「少教练的」都是 0，「用了以后的」是 0。
5. **考题**：`list277.py`。附一那份库：挑参数 13,565 → 13,745 题，留出 6,694 → 6,693 题，多出来的、没有了的和附一一样。
6. **用时和内存**：上面几趟贴出来。Claude 的数在附一；读库、读球员多出来的不该超过一成，内存不该超过 300 MB。
7. 整套测试没过的 0。

### 丙、合并以后（Claude）

- 确认运行成功；正式模型的版本、参数指纹不变，和上一班同场比没有因为这张单变的。回执。
- 大考报告出来以后：看那句话里的 N、M 和当时那份库对得上；这五个联赛的考题数讲给所有者。

## 以后要补

- 本单没有留下要补的。装上以后，再晚补进来的老比赛（T197-2 的国内联赛杯赛、T271 的附加赛）自动照这条算，不用另改。
- 大考里还有一样是「那时候其实不知道」的：接口后来改正过的比分，用的是改正以后的。每天也是这样，不归本单。

## 试做

- 附二 SHA-256 `dc9f5a049bf1e36f79729b0a4777a803bc9458521762b89d66afadb454e2fd58`，附三 SHA-256 `43f809e9d5155b8a45bbd55ea6eac3c38aa8bd0d2cd9ede64916b08bcdcad1b2`。
- 附三 12 条全过。读比赛、读球员、大考、可用时间相关的老测试 56 份、869 条，一条没改，没过 0。`ruff` 两样都过。
- 贴在主干 `515ea696` 上又跑了一遍附三、T260 的测试、整套小回放（逐字节重跑那一条）和 `test_t142_history.py`：40 条全过。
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
- 这份库和今天的不一样，核对窗口拿别的库数，数会多一些；看法写在验收乙第 4、5 条。

**第四节 每天那条路没动**：改前改后的程序各读一遍同一份库，赛果、关联、两个截点上每天那套读法和新模型那套读法、球员那两套，十一个指纹逐个一样（`same277.py`）。

**第五节 新模型的数会动多大**（`try277.py`、`size277.py`；两个星期，只看大小，不看准不准）。胜平负三个里动得最多的那个，按百分点算：

| 那一周 | 要考的场 | 训练用的场 | 全部：平均／最多 | 五个联赛：场数、平均 | 别的：平均／最多 | 首选换了 |
| --- | ---: | --- | --- | --- | --- | ---: |
| 2024-08-26 | 460 | 101,565 → 105,158 | 0.19 到 0.20／5.36 | 47 场，1.30 到 1.34 | 0.06 到 0.07／2.54 | 1 |
| 2026-04-06 | 343 | 125,080 → 128,745 | 0.13 到 0.22／5.33 | 44 场，0.86 到 1.34 | 0.03 到 0.07／0.67 | 1 到 4 |

「到」是因为各看了三样：里面那一步、大考挑参数的起点、全打开的那一套。动得最多的两场都是美职。

**第六节 用时和内存**：读库 81 → 86 秒，读球员 95 → 98 秒，五个截点数完整个进程最高 5,714 → 5,738 MB；试两个星期全程 1,119 → 1,126 秒，最高 7,912 → 8,011 MB。

**第七节 审查窗口 12-25 数的**（今天看得到的有统计的训练比赛／大考看得到的）：日职 1,168／0，芬超 171／0，美职 1,195／999，挪超 591／463，瑞超 598／462。那时候的库和数法和上面不完全一样，方向一样。

## 附二 参考改法

对着主干 `515ea696`（`cf820a3f`、`3a74fbc4` 上也贴得上）。

````diff
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index 2459ed14e..6229645ed 100644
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
@@ -265,6 +270,36 @@ def _read_links(session, fixtures):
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
+    for row in results.attrs.get("cross_day_decisions", ()):
+        kickoff = max(fixtures[key]["kickoff_utc"] for key in row["match_ids"])
+        row["effective_utc"] = _dated(kickoff, utc(row["effective_utc"])).isoformat()
+    return results, rows.league.value_counts().to_dict()
+
+
 def _groups(fixtures, links, cutoff):
     groups = {}
     for left, right, known in links:
@@ -624,7 +659,7 @@ def _full_training_rows(rows):
 class HistoryCorpus:
     """One offline archive scan with independent training and target-time views."""
 
-    def __init__(self, session, *, with_absences=False, absence_root=None):
+    def __init__(self, session, *, with_absences=False, absence_root=None, date_late=False):
         fixtures = _read_fixtures(session)
         team_names = dict(session.execute(select(Team.id, Team.name)).all())
         entries, stored = _read_awarded(session)
@@ -636,6 +671,12 @@ class HistoryCorpus:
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
@@ -1258,15 +1299,24 @@ class HistoryCorpus:
         return [dict(row, **archive.cells(row, cutoff, mode=mode)) for row in targets]
 
 
-def load_corpus(database, *, with_absences=False):
-    """Open the existing archive as an immutable read-only SQLite file."""
+def load_corpus(database, *, with_absences=False, date_late=False):
+    """Open the existing archive as an immutable read-only SQLite file.
+
+    Only the final replay passes date_late. Its early cutoffs then read the old matches that
+    every daily run reads, although this archive stored them months later.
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
````

## 附三 测试

存成 `tests/test_t277_late_history.py`。

````python
"""T277: the final replay reads old matches that were stored late. The daily run is untouched."""

import json
from pathlib import Path

import pandas as pd
import pytest

import test_t245_full_replay as full_replay
from test_injuries_storage import injury_database as injury_database
from test_t142_history import KICKOFF, TEAMS, _coach, _fixture, _stat
from test_t142_history import db_session as db_session
from test_t164_players import _past_players
from test_t212_cache_order import archive as archive
from test_t245_full_replay import inputs as inputs
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result, Team
from zucai.predict.goal_pricing import history, t164_replay
from zucai.predict.goal_pricing.t164_players import PlayerHistory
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
def test_only_the_final_replay_asks_for_it(inputs, monkeypatch, version, asked):
    seen = {}

    def corpus(database, **options):
        seen.update(options)
        raise _Read

    monkeypatch.setattr(full_replay, "VERSION", version)
    monkeypatch.setattr(t164_replay, "load_corpus", corpus)
    with pytest.raises(_Read):
        inputs("stopped")
    assert seen == dict(with_absences=True, date_late=asked)

    worker = object.__new__(t164_replay.Replay)
    worker.database, worker._players = "x", None
    worker.metric_profile = (
        t164_replay.FULL_METRIC_PROFILE if asked else t164_replay.LEGACY_METRIC_PROFILE
    )
    monkeypatch.setattr(PlayerHistory, "read", lambda database, **options: options)
    assert worker._player_history() == dict(with_absences=True, full_metrics=asked, date_late=asked)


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


def test_daily_code_never_mentions_the_switch():
    source = Path(history.__file__).parents[2]
    users = {p.name for p in source.rglob("*.py") if "date_late" in p.read_text(encoding="utf-8")}
    assert users == {"history.py", "t164_players.py", "t164_replay.py"}
    assert history.load_corpus.__kwdefaults__["date_late"] is False
    assert PlayerHistory.read.__func__.__kwdefaults__["date_late"] is False
````
