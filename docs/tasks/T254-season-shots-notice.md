# T254 四处小毛病：2020 年拖期的赛季、体检的「总射门」、日报「没存上」那句、新模型有一步没算到头

## 来源

- 任务表 #228 小毛病清单的 C34、C39（同一件事记了两次）、C1、C86、C131，都标着「上线前修」。第 4 处（C131）是 12-28 加的，那时本单还没开工。
- 四处的改法和测试都是审查窗口写好、试过的（附一、附二、附三，12-27；附四，12-28；给 Codex 当参考）。下面写明「审查窗口」的数是它量的；写「Claude」的，是我自己对过的。
- **所有者 2026-12-28 19:38:29 同意开工**：「同意，让 Codex 修」（频道把这四处和 T216-1 并成五处一起问的）。当时说好的：任务单先给 DeepSeek 看过，Codex 再动手。这是同意开工，合并以前还要再问他。

## 大白话

1. **赛季切错。** 2020 年疫情，七个联赛把 2019-20 赛季拖到 7 月以后才踢完。程序一律按 7 月 1 日换季，把这 200 场算进了下一季，新模型看「本季踢了几场、是不是刚开季」就数错了。给这七个联赛加一季的例外，写法照中超 2021。
2. **体检的尺子错了。** 体检拿「每个球员的射门加起来」去对「球队总射门」，十次有九次对不上。不是数据错：接口给球员的射门不算被封堵的，球队的算。改成拿「总射门减去被封堵的」去对。
3. **日报的话不消。** 日报写「…那班技术数据一行没存上，下一班重试」，下一班明明存上了，这句还挂一整天。原因是存进去的行数加好以后又被 0 盖掉了。改成加起来，只动一行。
4. **有一步没算到头。** 新模型最后一步像拧水龙头，要拧到头。十几回里有一回没到头就停了，那一周的预测会偏半个多点。改成拧不动了才停。每天在用的正式版不走这一步。

## 怎么交

- 做的人：Codex。分支 `codex/T254-season-shots-notice`，一个 PR，标题 `【AI交接】T254: 2020 年拖期的赛季、体检的总射门、日报「没存上」那句、新模型算到头`。
- 审查：DeepSeek。合并前核对：核对窗口（验收丙）。
- 要改的文件：`src/zucai/predict/seasons.py`、`src/zucai/predict/goal_pricing/health_inputs.py`、`src/zucai/predict/goal_pricing/health_report.py`、`src/zucai/stats_batch.py`、`src/zucai/predict/goal_pricing/t157_model.py`、`docs/LEAGUE_TABLES.md`；新测试三份，旧测试两份各动一处。不改工作流文件，DeepSeek 可以合并。
- 合并后派一班整条链确认（`operation=daily`，核对窗口派，派之前、派之后都看队列）：第 3 处在每天采集那一步里。第 1、2、4 处不碰每天出预测那条路。
- 能整个退回：存档的格式一样没变。
- 期限：最后一次回放（T245）以前装好，第 1、4 处会改新模型练的数。第 4 处越早越好：不装，后面每一次拿新模型「改前改后比一比」（T261-1、T256、T237-3、T197-2）都可能冒出半个多点的假差别。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会和别的单子改到同一个文件**（Claude 12-27 查的）：
   - `stats_batch.py`：T210-4 补充二、T248、T228 也改，都不在这一行。谁后合并谁先把主干并进来。审查窗口在主干加七张开着的程序 PR 合在一起的树上试过，三份都装得上。
   - `health_report.py`：T226、T225-1、T237-1 也改，不在同一处。`health_inputs.py`：没有别的单子改。
   - `seasons.py`：开着的和写好的单子都不改；以后美职改跨年那张会改（T239 单子里写了）。
   - `t157_model.py`：T226（#563，第 283–404 行里的五小处）、T215-2（第 37–47、127–136、400 行）也改，都不在本单这一段（第 201–265 行的 `_fit_correction`）。附四在主干和 #563 上都打得上（审查窗口试的）。
   - `docs/LEAGUE_TABLES.md`：T215-2、T239 也改，不在第 9–12 行那张表里。本单在表里加一行，后面的行号都往下挪一行。
2. **数法**：200 场＝这七个联赛、开球在 2020-07-01 到下面表里「换季线」之间的行。体检改前的数是核对窗口用体检命令跑出来的，见「现状」第二节第 5 条。
3. **实现者拿不拿得到同一份数据**：测试全用现造的小样本。整库上的数归核对窗口（验收丙）。

## 现状（主干 `8e3a4964de8e70b42ff2fe08d99a0c8515ec0fb5`；要改的几个文件和 `4b617552` 一个字不差）

**一、2020 年拖期的赛季（C34、C39）**

1. 跨年的联赛一律按 7 月 1 日换季（`src/zucai/predict/seasons.py` 第 44 行）。例外只有日职、日乙、中超（第 45–64 行）。
2. 受影响的：

| 联赛 | 算错的场数 | 2019-20 最后一场（UTC） | 2020-21 头一场（UTC） | 换季线改到 |
| --- | --- | --- | --- | --- |
| 沙职 | 64 | 2020-09-09 17:35 | 2020-10-17 15:00 | 2020-10-01 |
| 俄超 | 44 | 2020-07-22 16:00 | 2020-08-08 13:00 | 2020-08-01 |
| 丹超 | 33 | 2020-07-29 18:00 | 2020-09-11 17:00 | 2020-08-01 |
| 澳超 | 32 | 2020-08-30 08:30 | 2020-12-28 08:05 | 2020-10-01 |
| 德丙 | 20 | 2020-07-04 12:00 | 2020-09-18 15:45 | 2020-08-01 |
| 英甲 | 5 | 2020-07-13 18:30 | 2020-09-12 14:00 | 2020-08-01 |
| 德乙 | 2 | 2020-07-11 16:15 | 2020-09-18 16:30 | 2020-08-01 |

   - 审查窗口照接口自己的赛季页逐场数的。Claude 在 12-22 早上那份库（数据提交 `0e54b370`）上重数，场数、头尾两场都一样，下一季的头一场都是第 1 轮。
   - 同类的查过了（Claude，同一份库）：跨年的联赛一共 178 季，逐季看 7 月 1 日以后的头一场是不是第 1 轮，不是的只有上面这 7 季；没有轮次标签的 54 季（英超、西甲、德甲这些）头一场都在 7 月 24 日以后。按公历年算的 12 个联赛没有哪一季拖过 1 月 1 日（中超 2021 已经有例外）。英超、西甲这些在库里从 2021-22 赛季才有，碰不上 2020 年。法乙 2020 年 3 月停了没再踢，7 月 1 日照旧是对的。
3. 影响（审查窗口量的，库是数据提交 `da7b288d` 的全部比赛 159,062 场，没带技术数据）：
   - 截点 2026-12-27，学习用的 144,125 场里，2,634 个队次的「本季已踢场数」变了，其中 580 个「赛季头 5 场」的记号变了，都在 2020-07 到 2021-02。
   - 拿留出里 10-18 那一周 342 场，改前改后一格一格比：正式版 `t148-v1` 一格不差；新模型的最终口径（以后 `t164-v1` 走的那条，不是 `t164-pre`）候选 t164-a 最多差 0.00015（芬超 PK-35 对雅罗，主胜），t164-b 最多差 0.00012。带上技术数据差多少，没量。
4. 积分表不受影响：这七个联赛的配置从 2021-22 赛季才开始（德丙从 2022-23 开始；`data/model/league_zones.json`，Claude 看的）。
5. 这和 T218-1（#542）不是一回事：那边管的是向接口要数据时填哪个赛季，这里管的是模型怎么数「本季」。

**二、体检的「总射门」（C1）**

1. 体检把首发和替补各人的射门加起来，和球队的 `shots` 比（`health_inputs.py` 第 30 行、第 143–154 行）。
2. 审查窗口从库里直接数的（不是体检自己出的数）：一份小一号的库（英超、西甲、德甲、意甲、法甲、英冠、欧冠，2021-08 以后；技术数据照数据提交 `0b4e3e62` 的清单），一场一边算一个队次，同一项有几版的取最大那版。比过 13,018 个队次，球员加起来等于总射门的只有 1,414 个；有「被封堵」的 13,016 个里，等于「总射门减被封堵」的有 12,412 个，另外 604 个差 1 到 11 次不等。
3. 体检 12-14 在第 460 班的数据上报的也是这样：总射门九成对不上；另抽 6,371 个队次，照「总射门减被封堵」对，对上的占 92%（#417 评论 7682536927）。
4. 只是体检自己的数，模型和预测不读它。
5. **改前的数**（核对窗口 12-27 21:33 用体检命令跑的整库：数据提交 `667b7acef6b90369bd5ac6dd05271c65417e22e4`，库的指纹 `7102624ee7fd3e3f` 开头，参数 `t164-pre`，程序是主干 `e44777c7`；从那时到现在，主干没动过体检）：

   | 球员加起来对球队 | 可比（队次） | 对不上 | 占 |
   | --- | --- | --- | --- |
   | 总射门 | 58,103 | 52,038 | 89.6% |
   | 射正 | 58,259 | 331 | 0.6% |
   | 传球 | 58,111 | 1,256 | 2.2% |
   | 黄牌 | 58,348 | 827 | 1.4% |
   | 红牌 | 58,348 | 95 | 0.2% |
   | 进球 | 43,615 | 75 | 0.2% |

   改完以后「总射门」那一行换掉，下面五行一个数不许变。

**三、日报「没存上」那句（C86）**

1. 真出过的：12-26 17:09 那一班存档校验失败，下一班存成功了，可 20:13 那一版日报还写着「API-Football 17:09 那班技术数据一行没存上…下一班重试」。
2. 原因（Claude 读的程序）：下一班先把开赛前的首发存进库，行数加进「新增」（`stats_batch.py` 第 1589 行）；往下走到第 1635 行 `report.update(cached)`，`ingest_captured_files` 回来的结果里总带着自己的「新增」（`stats_captured_fd.py` 第 27 行，这一班是 0），把前面加好的数盖掉了。第 228 行看「新增」是 0，就判成没补上，日报照旧写那句（`daily_digest.py` 第 614–637 行）。
3. 「拒收行数」也在那一行更新，可在它前面没有地方加过这个数，所以没有丢。

**四、新模型有一步没算到头（C131，审查窗口 12-28 查清；下面没写别人的数都是它量的）**

1. 新模型在正式版的底子上再加一层修正，联赛、杯赛各拟合一次：`t157_model.py` 的 `_fit_correction`（第 201–265 行），新模型在 `t164_model.py` 第 572 行调它。这一步用的是 scipy 默认的停法（第 258 行）。A 型（`t164-a`）的联赛那一份，倍数是「比例 × 各窗口比率之和」（第 239 行），两个数相乘，有平的地方，走到那里就当成到底了，其实还差得远。
2. 多久碰上一回：拿真数据截成 160 份，A 型联赛停早 9 回，进球率最多差百分之九；数据量和现在差不多的那几份差百分之二到三。12-07 那一周也碰上过一回（第 5 条），胜平负最多偏 0.66 个百分点。A 型的杯赛、B 型的两份各 160 回，一回没有。
3. 光把停法收紧（照正式版的 1e-12、1e-8）还漏一回。收紧、停下来以后从那里再走一趟，走不动了才算完，就都到底了：1,280 份真数据，进球率离真正的底最多差万分之二，没有一份报错。
4. 正式版 `t148-v1` 不走这一步，每天的预测一个数不变。它自己有五处小拟合也用默认停法，没有相乘的项，最多差 0.00003，不改。新模型上线以前只在试跑和回放里算，每天那条链不算它（Claude 读的程序：`formal.py` 第 231–235 行）。
5. 已经骗过一回人：审查窗口量 T261「写反的名单调回来」那条规矩时，12-07 那一周 282 场里，`t164-a` 的胜平负最多动了 0.66 个百分点（荷甲乌德勒支对福图纳），同一场 `t164-b` 一点没动。两边都带上附四再算一遍，这一场只剩 0.001 上下。真的差别还在：欧冠维拉对巴黎圣日耳曼，`t164-a` 0.26、`t164-b` 0.53，是写反的名单调回来带来的，和停早没有关系。
6. 多花的时间：每周三十种设置加起来十几秒，整个选参多十来分钟（审查窗口估的）。
7. Claude 12-28 断网重跑：附四的 5 条测试，没改过的主干上 4 条不过、1 条过，改完全过；碰到这一块的 14 份旧测试（115 条）全过。假样本上一趟最多走 154 步；真数据是审查窗口数的，1,288 份里一趟最多 209 步、算 243 回，5 份走了三趟，别的两趟。离 3,000 步的上限都很远。整套没跑。

## 范围

1. `seasons.py`：给上面七个联赛加 2019-20 这一季的例外（附一）。旧版本用的旧表 `_LEGACY_LEAGUE_SEASON_RULES` 一个字不动：`t142-v1`、`t148-v1`、`t164-pre` 数「本季已踢场数」照旧。
2. `docs/LEAGUE_TABLES.md` 第 9–12 行那张表加一行：俄超、丹超、德乙、德丙、英甲的 2019-20 季到 2020-08-01 00:00，沙职、澳超的到 2020-10-01 00:00；别的季照「其余联赛」那一行。
3. `health_inputs.py`、`health_report.py`：拿「总射门减被封堵」去对；两样缺一样就不比；报告里这一行叫「射门（不算被封堵的）」（附二）。
4. `stats_batch.py` 第 1635 行：「新增」改成相加（附三；那份参考是 #548 合并以前写的，行号小 58）。
5. `t157_model.py` 的 `_fit_correction`：停法收紧，停下来以后从停的地方再走一趟，再走也降不下去才算完（附四）。头一趟就失败的照样报错。要算的式子、上下限一个字不动。
6. 测试照附一到附四：新的三份 `tests/test_delayed_2020_season.py`、`tests/test_health_player_totals.py`、`tests/test_t157_fit_reaches_the_bottom.py`；旧的两份 `tests/test_t185_health_check.py` 改一处（那个小样本没有被封堵的数，现在不比了）、`tests/test_t143_pregame.py` 加一条。

## 不做

- 不动杯赛、洲际赛事按日期切赛季的写法（见「以后要补」）。
- 不动积分表的配置、正式模型、旧版本的赛季表。
- 不改日报那句话的字，也不改「哪一班算补上」的规矩。
- 第 4 处不换算法，不动正式版自己的拟合，不重选参数（`goal_pricing_t164-pre.json` 不动，最后一次回放会重选）。
- 不发接口请求，不用赔率。

## 验收标准

**甲、Codex 交审时**（改前改后贴在 PR 上）

| 项 | 要看到 |
| --- | --- |
| 赛季 | `test_delayed_2020_season.py` 10 条：没改过的主干上 8 条不过、2 条过，改完全过 |
| 体检射门 | `test_health_player_totals.py` 全过；`test_t185_health_check.py` 只改附二那一处，全过 |
| 日报那句 | `test_t143_pregame.py` 新加那一条：没改过的主干上不过（39 行变成 0），改完过；别的一条不改、全过 |
| 旧表没动 | 七个联赛用 `legacy=True` 问，答案和改前一样（附一的测试里有） |
| 算到头 | `test_t157_fit_reaches_the_bottom.py` 5 条：没改过的主干上 4 条不过、1 条过（头一趟就失败照样报错那条），改完全过 |
| 整套测试 | 没过的 0 |

**乙、DeepSeek 审查**：照 Claude 贴在 PR 上的清单。

**丙、核对窗口合并前核**（整库，断网）

1. 库里每一行比赛，拿改前、改后的 `season_for` 各问一遍（用新规则）：变了的只有上面那张表里的七个联赛，场数对得上；别的一行不变。
2. 正式版 `t148-v1` 拿同一批比赛改前改后各出一遍预测：逐字节相同。顶班的 `dixon-coles` 也比一遍（12-28 加）：它也读赛季规则（`command.py` 第 216 行、`parameters.py` 第 297 行），只是问得到的都是 24-25 赛季往后，应当也逐字节相同（审查窗口读程序得的，没跑过）。
3. 体检改前、改后各跑一遍（同一份库，写明数据提交）：「总射门」那一行没了，换成「射门（不算被封堵的）」，差异从九成上下降到一成以内，两边的可比、差异都贴出来；现状第二节第 5 条那张表里另外五行不变；「下一场」和它下面几行可能动一点（日历照赛季数两队踢满没有，2020 年夏天那 200 场算回上一季了）；别的不变，变了的逐个写明原因。
4. 第 4 处：拿 12-07 那一周的比赛，新模型的 `t164-a`、`t164-b` 改前改后各算一遍。写明各最多动几个百分点、动的是哪几场、多花几秒，没有一份报错。再照附四测试里 `to_the_end` 的写法换掉 `minimize`，从头拟合到底一遍，和改后的比，两队预期进球（`expected_home_goals`、`expected_away_goals`）最多差 0.001。只写差多少，不看哪个更准。
   - 多半看不到大的变化，那也算过：主干上不带 T261 的规矩时，这一周 `t164-a` 本来就没停早，改前改后最多动 0.006 个百分点、预期进球最多差 0.0005（审查窗口量的）。停早的例子看附四头一条测试那三个种子。
   - `t157-b` 那一行对照也走这一步，会跟着动 0.003 个百分点上下，不算毛病。
5. 整套测试没过的 0。

**丁、合并以后**：派一班 `daily`。整条链照常走完、预测的正式模型还是 `t148-v1`，Claude 发验收回执。第 4 处每天的链里用不到，看丙第 4 条就够，T245 的试跑还会再走一遍。第 3 处要等哪一天真有一班没存上，才看得到那句话消掉；没碰上不挡回执，写明「没碰上」。

## 以后要补（记进任务表）

- **杯赛、洲际赛事的赛季还是按日期切**（C39 后一半）：Claude 12-25 用「找空档」估的，2020 年拖期的杯赛有 43 场（韩国杯 20、日联赛杯 17、英足总杯 3、葡萄牙杯、法国杯、德国杯各 1）；欧冠、欧罗巴 2020 年 8 月的收尾也一样。归 T216-2：等 T218-1（#542）装上，改按接口自己给的赛季算。
- 射门剩下约 600 队次对不上，原因没查（审查窗口写明了）。
- 日报那句：没存上以后的下一批，要是真的一行都没得存，那句会挂到当天结束。

## 附一：赛季的例外和测试（审查窗口写的，给 Codex 当参考，不用照抄）

107 行、4,152 字节，SHA-256 `575c942b298388b3507e15271497c26991219eb8f617d9c08ca368d080825a13`。

```diff
diff --git a/src/zucai/predict/seasons.py b/src/zucai/predict/seasons.py
index a36c741..e3b0e00 100644
--- a/src/zucai/predict/seasons.py
+++ b/src/zucai/predict/seasons.py
@@ -47,6 +47,17 @@ _JPN_RULES = (
     SeasonRule("2026-01-01T00:00Z", label="2026T", complete_eligible=False),
     SeasonRule("2026-08-01T00:00Z", start_month=8),
 )
+
+
+def _late_finish(until):
+    """2019-20 stopped for the pandemic and ended after 1 July 2020; ``until`` precedes 2020-21."""
+    return (
+        SeasonRule(None, start_month=7),
+        SeasonRule("2019-07-01T00:00Z", label="1920"),
+        SeasonRule(until, start_month=7),
+    )
+
+
 _LEGACY_LEAGUE_SEASON_RULES = {
     "日职": _JPN_RULES,
     "JPN": _JPN_RULES,
@@ -61,6 +72,8 @@ LEAGUE_SEASON_RULES = {
         SeasonRule("2021-01-01T00:00Z", label="2021"),
         SeasonRule("2022-02-01T00:00Z"),
     ),
+    **dict.fromkeys(("俄超", "丹超", "德乙", "德丙", "英甲"), _late_finish("2020-08-01T00:00Z")),
+    **dict.fromkeys(("沙职", "澳超"), _late_finish("2020-10-01T00:00Z")),
 }
 
 
diff --git a/tests/test_delayed_2020_season.py b/tests/test_delayed_2020_season.py
new file mode 100644
index 0000000..5ed2bbf
--- /dev/null
+++ b/tests/test_delayed_2020_season.py
@@ -0,0 +1,70 @@
+"""Seven leagues finished 2019-20 after 1 July 2020; those matches belong to that season."""
+
+import pandas as pd
+import pytest
+
+from zucai.predict.goal_pricing.history import _Schedule
+from zucai.predict.seasons import next_season, season_bounds, season_for
+
+# Last match of 2019-20 and first match of 2020-21 on the provider's own season pages.
+DELAYED = {
+    "俄超": ("2020-07-22T16:00Z", "2020-08-08T13:00Z"),
+    "丹超": ("2020-07-29T18:00Z", "2020-09-11T17:00Z"),
+    "德乙": ("2020-07-11T16:15Z", "2020-09-18T16:30Z"),
+    "德丙": ("2020-07-04T12:00Z", "2020-09-18T15:45Z"),
+    "英甲": ("2020-07-13T18:30Z", "2020-09-12T14:00Z"),
+    "沙职": ("2020-09-09T17:35Z", "2020-10-17T15:00Z"),
+    "澳超": ("2020-08-30T08:30Z", "2020-12-28T08:05Z"),
+}
+
+
+def utc(value):
+    return pd.Timestamp(value).tz_convert("UTC")
+
+
+@pytest.mark.parametrize("league", DELAYED)
+def test_delayed_matches_stay_in_their_season(league):
+    last, first = DELAYED[league]
+    assert season_for("2019-06-30T23:59Z", league) == "1819"
+    assert season_for("2019-07-01T00:00Z", league) == "1920"
+    assert season_for(last, league) == "1920"
+    assert season_for(first, league) == "2021"
+    assert season_for("2021-07-01T00:00Z", league) == "2122"
+
+    start, end = season_bounds("1920", league)
+    assert start == utc("2019-07-01T00:00Z")
+    assert utc(last) < end <= utc(first)
+    assert season_bounds("1819", league) == (utc("2018-07-01T00:00Z"), start)
+    assert season_bounds("2021", league) == (end, utc("2021-07-01T00:00Z"))
+    assert next_season("1920", league) == "2021"
+
+
+def test_other_leagues_and_the_frozen_calendar_do_not_move():
+    # 法乙 stopped in March 2020 and never played on, so 1 July stays right for it.
+    assert season_for("2020-07-03T12:00Z", "法乙") == "2021"
+    for league in DELAYED:
+        assert season_for("2020-07-03T12:00Z", league, legacy=True) == "2021"
+        assert season_bounds("1920", league, legacy=True) == (
+            utc("2019-07-01T00:00Z"),
+            utc("2020-07-01T00:00Z"),
+        )
+
+
+@pytest.mark.parametrize("full_profile, expected", [(True, 0), (False, 6)])
+def test_the_new_season_starts_counting_from_zero(full_profile, expected):
+    delayed = pd.date_range("2020-07-02T17:00Z", periods=6, freq="3D")
+    rows = [
+        dict(
+            league="俄超",
+            home_id=1,
+            away_id=2,
+            kickoff_utc=kickoff,
+            available_utc=kickoff + pd.Timedelta(hours=2),
+        )
+        for kickoff in delayed
+    ]
+    target = dict(league="俄超", home_id=1, away_id=2, kickoff_utc=utc("2020-08-08T13:00Z"))
+    schedule = _Schedule(rows, full_profile=full_profile)
+    schedule.advance(target["kickoff_utc"])
+    for side in ("home", "away"):
+        assert schedule.context(target, side)["season_games"] == expected
```

## 附二：体检的射门和测试（审查窗口写的，给 Codex 当参考，不用照抄）

129 行、5,596 字节，SHA-256 `7bc2decf61e5976b5b727d0d6e9313af127c1482c1fe99df9a2c8ec07951d756`。

```diff
diff --git a/src/zucai/predict/goal_pricing/health_inputs.py b/src/zucai/predict/goal_pricing/health_inputs.py
index 4994b20..b0675a4 100644
--- a/src/zucai/predict/goal_pricing/health_inputs.py
+++ b/src/zucai/predict/goal_pricing/health_inputs.py
@@ -27,7 +27,7 @@ STANDINGS = (
     "relegation_pressure",
 )
 CONTEXT = ("rest_days", "recent14", "season_games", "new_coach_first_five", "coach_state")
-RECONCILE = ("shots", "shots_on_target", "passes", "yellow_cards", "red_cards")
+RECONCILE = ("unblocked_shots", "shots_on_target", "passes", "yellow_cards", "red_cards")
 
 
 class Values:
@@ -140,17 +140,26 @@ def _technical_audit(corpus, row, audit):
     return None
 
 
+def _team_total(stats, feature):
+    """The provider leaves blocked shots out of its player totals, but not out of the team's."""
+    if feature != "unblocked_shots":
+        return stats.get(feature)
+    shots, blocked = stats.get("shots"), stats.get("shots_blocked")
+    return None if shots is None or blocked is None else shots - blocked
+
+
 def _player_comparison(appearances, stats, comparisons):
     if len(appearances) < 11:
         return
     for feature in RECONCILE:
-        if stats.get(feature) is None:
+        total = _team_total(stats, feature)
+        if total is None:
             continue
-        i = FULL_PLAYER_FEATURES.index(feature)
+        i = FULL_PLAYER_FEATURES.index("shots" if feature == "unblocked_shots" else feature)
         values = [p.per90[i] * p.minutes / 90 for p in appearances]
         if all(map(isfinite, values)):
             comparisons[feature]["checked"] += 1
-            if abs(sum(values) - stats[feature]) > 1e-6:
+            if abs(sum(values) - total) > 1e-6:
                 comparisons[feature]["different"] += 1
 
 
diff --git a/src/zucai/predict/goal_pricing/health_report.py b/src/zucai/predict/goal_pricing/health_report.py
index 2da7916..58f70ab 100644
--- a/src/zucai/predict/goal_pricing/health_report.py
+++ b/src/zucai/predict/goal_pricing/health_report.py
@@ -173,6 +173,7 @@ LABELS = {
     "missing_fraction": "空值比例",
     "count": "总数",
     "reconciliation": "对账",
+    "unblocked_shots": "射门（不算被封堵的）",
     "goals": "进球",
     "checked": "可比数",
     "different": "差异数",
diff --git a/tests/test_health_player_totals.py b/tests/test_health_player_totals.py
new file mode 100644
index 0000000..c4bd482
--- /dev/null
+++ b/tests/test_health_player_totals.py
@@ -0,0 +1,54 @@
+"""The provider's player shots leave out blocked ones; its team total does not."""
+
+from collections import Counter, defaultdict
+from types import SimpleNamespace
+
+import pytest
+
+from zucai.predict.goal_pricing.health_inputs import _player_comparison
+from zucai.predict.goal_pricing.health_report import _label
+from zucai.predict.goal_pricing.t164_players import FULL_PLAYER_FEATURES
+
+
+def _squad(size=11, minutes=90.0, **totals):
+    """The first player took every shot and pass; the rate is per 90 minutes."""
+    first = dict.fromkeys(FULL_PLAYER_FEATURES, 0.0)
+    first.update({name: value * 90 / minutes for name, value in totals.items()})
+    rows = [first] + [dict.fromkeys(FULL_PLAYER_FEATURES, 0.0)] * (size - 1)
+    return [
+        SimpleNamespace(minutes=minutes, per90=[row[name] for name in FULL_PLAYER_FEATURES])
+        for row in rows
+    ]
+
+
+def _compare(squad, **stats):
+    result = defaultdict(Counter)
+    _player_comparison(squad, stats, result)
+    return {key: dict(value) for key, value in result.items()}
+
+
+@pytest.mark.parametrize("minutes", [90.0, 45.0])
+def test_player_shots_are_compared_without_the_blocked_ones(minutes):
+    squad = _squad(minutes=minutes, shots=9.0, shots_on_target=4.0)
+    same = _compare(squad, shots=13.0, shots_blocked=4.0, shots_on_target=4.0)
+    assert same == {"unblocked_shots": {"checked": 1}, "shots_on_target": {"checked": 1}}
+    wrong = _compare(squad, shots=14.0, shots_blocked=4.0, shots_on_target=5.0)
+    assert wrong == {
+        "unblocked_shots": {"checked": 1, "different": 1},
+        "shots_on_target": {"checked": 1, "different": 1},
+    }
+
+
+@pytest.mark.parametrize(
+    "stats", [dict(shots=13.0), dict(shots=13.0, shots_blocked=None), dict(shots_blocked=4.0), {}]
+)
+def test_shots_are_not_compared_when_one_part_is_missing(stats):
+    assert _compare(_squad(shots=9.0), **stats) == {}
+
+
+def test_a_short_squad_is_not_compared():
+    assert _compare(_squad(size=10, shots=9.0), shots=13.0, shots_blocked=4.0) == {}
+
+
+def test_the_report_says_which_shots_are_meant():
+    assert _label("unblocked_shots") == "射门（不算被封堵的）"
diff --git a/tests/test_t185_health_check.py b/tests/test_t185_health_check.py
index 7be2db0..ac3d619 100644
--- a/tests/test_t185_health_check.py
+++ b/tests/test_t185_health_check.py
@@ -206,7 +206,8 @@ def test_archive_counts_and_stable_output(injury_database, tmp_path, capsys):
     assert doc["training"]["unlinked"]["2024"]["absence.no_match"] == 1
     assert doc["training"]["linked_drops"]["2024"]["absence.no_usable_input"] == 1
     assert doc["reconciliation"]["goals"] == {"checked": 1, "different": 1}
-    assert doc["reconciliation"]["shots"] == {"checked": 1}
+    # No blocked shots on record here, so the team total cannot be compared with the players.
+    assert not {"shots", "unblocked_shots"} & doc["reconciliation"].keys()
     assert doc["red_lines"]["monday_backfills"]["stats"] == 1
     assert doc["target_counts"]["2024"]["players"] == 1
     assert doc["training"]["years"]["2024"]["players"] == 1
```

## 附三：日报那句和测试（审查窗口写的，给 Codex 当参考，不用照抄）

72 行、3,064 字节，SHA-256 `f82bc06f737fce622f5829f34b6e2bb020654d005cab01b3fad05fa6ad9f84af`。

```diff
diff --git a/src/zucai/stats_batch.py b/src/zucai/stats_batch.py
index 9dc497d..9ba0ddc 100644
--- a/src/zucai/stats_batch.py
+++ b/src/zucai/stats_batch.py
@@ -1574,7 +1574,8 @@ def collect_batch(
 
                 stage = "fd_raw"
                 cached = ingest_captured_files(staged, raw_root, selection, now, cursor, location)
-                report.update(cached)
+                # Lineups stored above already count as rows of this batch.
+                report.update(cached, inserted=report["inserted"] + cached["inserted"])
                 if fd_only and cursor.get("fd_weekly_keys"):
                     report["fd_saved"] = not cached.get("unavailable_files") and weekly_fd_saved(
                         cursor
diff --git a/tests/test_t143_pregame.py b/tests/test_t143_pregame.py
index 3a96828..b994606 100644
--- a/tests/test_t143_pregame.py
+++ b/tests/test_t143_pregame.py
@@ -453,6 +453,53 @@ def test_technical_batch_publishes_without_extra_api_requests(
         ).fetchone() == (22,)
 
 
+def test_lineups_saved_by_the_next_batch_clear_the_failure_notice(
+    lineup_database, observe, tmp_path, monkeypatch
+):
+    from zucai.cloud_feeds import archive_info, export_feeds
+    from zucai.stats_batch import collect_batch
+    from zucai.stats_schedule import plan
+
+    db = tmp_path / "data/feeds.db"
+    db.parent.mkdir()
+    lineup_database.rename(db)
+    archive = tmp_path / "archive"
+    now = KICK + timedelta(hours=4)
+    export_feeds(db, archive, now.date(), "initial")
+    observe(30)
+
+    def batch(run_id, minutes):
+        at = now + timedelta(minutes=minutes)
+        with responses.RequestsMock() as network:
+            report = collect_batch(
+                db,
+                archive,
+                plan("2", "2024", "lineups", at),
+                release=observe.release,
+                now=at,
+                run_id=run_id,
+                daily=True,
+                import_lineups=True,
+                client_factory=lambda **kw: StatsClient(**kw, now=lambda: at),
+            )
+            assert not network.calls
+        return report, archive_info(archive)["collection"]["stats"]["daily_archives"]["apif"]
+
+    def refuse(tag, path):
+        raise RuntimeError("offline upload refused")
+
+    with monkeypatch.context() as patch:
+        patch.setattr(observe.release, "upload", refuse)
+        lost, note = batch("daily-1", 0)
+    assert lost["archive_failed"] and not note["recovered"]
+    # The second batch asks the provider nothing: its only rows are the stored lineups.
+    saved, note = batch("daily-2", 30)
+    assert not saved.get("archive_failed"), saved.get("errors")
+    assert saved["requests"] == 0 and saved["pregame_import"]["inserted"] == 39
+    assert saved["inserted"] == note["inserted"] == 39
+    assert note["recovered"] and [f["run_id"] for f in note["failures"]] == ["daily-1"]
+
+
 def test_real_cap_and_conservative_accounting_for_interrupted_uploads(observe):
     tag = probe.day_tag(KICK)
     directory = observe.release.root / tag
```

## 附四：新模型算到头的改法和测试（审查窗口写的，给 Codex 当参考，不用照抄）

改法 45 行，SHA256 `4c31d02dcb79b1a09529e0c2fa983d7b8b1e76f1229f23c1aa971d701a31fe87`：

```diff
--- a/src/zucai/predict/goal_pricing/t157_model.py
+++ b/src/zucai/predict/goal_pricing/t157_model.py
@@ -198,6 +198,25 @@ class _Fit:
         }
 
 
+def _minimize_to_rest(objective, bounds):
+    """A's share times its ratio sum is flat in places, and one descent can stop there too early."""
+
+    def descend(start):
+        options = {"maxiter": 3000, "ftol": 1e-12, "gtol": 1e-8}
+        return minimize(
+            objective, start, method="L-BFGS-B", jac=True, bounds=bounds, options=options
+        )
+
+    result = descend(np.zeros(len(bounds)))
+    while result.success:
+        # At rest a fresh descent gains nothing. It may even report that it cannot move.
+        further = descend(result.x)
+        if not result.fun - further.fun > 1e-10:
+            break
+        result.x, result.fun = further.x, further.fun
+    return result
+
+
 def _fit_correction(
     features,
     truth,
@@ -220,7 +239,6 @@ def _fit_correction(
     scaled = features / scales
     ratio_scale = 1 / scales[:ratio_columns]
     ratios = scaled.shape[1]
-    zero = np.zeros(ratios + 3)
     # The last coordinates are intercept, reference multiplier and shortage slope.
     # A's league multiplier is a share of the window ratios' total raw slope.
     if variant == "t157-b":
@@ -255,7 +273,7 @@ def _fit_correction(
             (strength * shortage) @ residual + regularization * bonus,
         ]
 
-    result = minimize(objective, zero, method="L-BFGS-B", jac=True, bounds=[*bounds, *extra_bounds])
+    result = _minimize_to_rest(objective, [*bounds, *extra_bounds])
     if not result.success or not np.isfinite(result.fun):
         raise ValueError(f"T157 {variant} 泊松修正拟合失败：{result.message}")
     slopes = result.x[:ratios] / scales
```

新测试 `tests/test_t157_fit_reaches_the_bottom.py`，75 行，SHA256 `ba98c063a9c097be5cbc6f4de80a7a06de0e766b99f57fad4ebec207a219a332`：

```python
"""A's correction must not depend on where the optimizer happens to stop."""

import numpy as np
import pytest
from scipy.optimize import minimize

from zucai.predict.goal_pricing import t157_model


def _sample(seed, rows=1500, windows=16):
    rng = np.random.default_rng(seed)
    common = rng.normal(size=(rows, 1))
    ratios = 0.12 * (0.95 * common + 0.31 * rng.normal(size=(rows, windows)))
    counts = 0.12 * (0.9 * common + 0.44 * rng.normal(size=(rows, windows)))
    other = rng.normal(size=(rows, 5))
    personnel = abs(rng.normal(size=(rows, 2))) * 0.1
    strength = 0.25 * (0.8 * common[:, 0] + 0.6 * rng.normal(size=rows))
    shortage = rng.uniform(0, 1, rows)
    offset = np.log(1.35) + rng.normal(0, 0.25, rows)
    truth = rng.poisson(np.exp(offset + 0.5 * ratios.mean(axis=1) + 0.35 * strength)).astype(float)
    weights = rng.uniform(0.2, 1, rows)
    # The real window ratios vary far less than the other columns.
    features = np.c_[np.c_[ratios, counts] / 6, other, personnel]
    return features, truth, weights, offset, strength, shortage


def _changes(sample, variant="t157-a"):
    layout = dict(ratio_columns=16, form_columns=32, positive_tail=2)
    fit = t157_model._fit_correction(*sample, variant=variant, league=True, **layout)
    features, _, _, _, strength, shortage = sample
    return fit.changes(features, strength, shortage)


@pytest.mark.parametrize("seed", [4, 25, 59])
def test_the_fit_does_not_stop_on_a_flat_stretch(seed, monkeypatch):
    sample = _sample(seed)
    fitted = _changes(sample)

    def to_the_end(objective, start, options=None, **kwargs):
        options = {"maxiter": 20_000, "maxfun": 60_000, "ftol": 1e-16, "gtol": 1e-11}
        result = minimize(objective, start, options=options, **kwargs)
        for _ in range(4):
            result = minimize(objective, result.x, options=options, **kwargs)
        result.success = True
        return result

    monkeypatch.setattr(t157_model, "minimize", to_the_end)
    assert abs(fitted - _changes(sample)).max() < 0.001


def test_a_second_descent_that_cannot_move_keeps_the_first(monkeypatch):
    calls = []

    def stuck(objective, start, **kwargs):
        calls.append(start)
        result = minimize(objective, start, **kwargs)
        if len(calls) > 1:
            result.success, result.fun = False, np.nan
        return result

    expected = _changes(_sample(1), "t157-b")
    monkeypatch.setattr(t157_model, "minimize", stuck)
    np.testing.assert_allclose(_changes(_sample(1), "t157-b"), expected, atol=1e-5)
    assert len(calls) == 2


def test_a_failed_first_descent_is_an_error(monkeypatch):
    def failed(objective, start, **kwargs):
        result = minimize(objective, start, **kwargs)
        result.success = False
        return result

    monkeypatch.setattr(t157_model, "minimize", failed)
    with pytest.raises(ValueError, match="拟合失败"):
        _changes(_sample(1))
```
