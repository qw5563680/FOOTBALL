# T216-2 新模型看杯赛进度，按一届一届分；已经知道延期的，不算下一场

## 来源

- T216 单子（`docs/tasks/T216-one-match-once.md`）「T216-2 要做的」那一节：等 #542 存下赛季以后另写。#542 12-28 进了主干、确认班也走完了，现在写。T254 第 142 行、T218-1 第 184 行、T237 第 309 行和第 363 行也指到这里，逐条回话见「和别的单子的关系」。
- 所有者 2026-12-21 定的：为赶进度先放下的事，都要在新模型上线前做完。
- **开工要等所有者说「做 T216-2」。**

## 大白话

- 新模型算一场球，会看两队「国内杯赛还在不在」「欧战还在不在」：还在的，联赛可能轮换。答案三种：还在、出局了、不知道。
- 现在有五处答得不对：
  1. **两届混在一起。** 程序照日子猜是哪一届。挪威杯 2026 那一届春天收尾，2027 那一届 8 月又开踢，日子都在 2026 年。维京就是这样：3 月输掉了上一届，9 月、10 月在新一届赢了两轮，下一轮 2027-02-28 的对手都排好了；等它在杯赛里的名字认出来（T237-1），程序会把它 10 月到 12 月的 14 场都写成「出局」。今天的库里，同样的错已经出在挪甲、瑞典超甲的 13 支队身上，55 个队次。瑞典杯、日本的两项杯赛也是跨年的。
  2. **踢完了还说不知道。** 纽卡斯尔 2023-02-26 联赛杯决赛输了，这一季什么杯都没有了，后面 15 场联赛一直写「不知道」。
  3. **一场超级杯挡住整个赛季。** 利物浦 2022 年 7 月踢过社区盾，联赛杯 12 月出局、足总杯 1 月出局，从 3 月 1 日起的 15 场联赛还写「不知道」：那一场社区盾一直算「说不清」。
  4. **已经知道延期、没定新日子的，还当下一场。** 今天的库里英甲有 5 场是这样，往后 14 天里有 7 个队次的「下一场」指着它们。
  5. **还没轮到它出场，就说它出局了。** 英超、英冠的队 1 月才踢足总杯。热刺 2026-12-03 那场写着「出局」，因为它联赛杯已经输了；足总杯那一项它还没出场，程序就当没有这一项。可它 2027-01-10 要踢足总杯第三轮。写着「出局」、后来在同一届里还踢了球的，连第 1 处的一起数，今天的库里一共 557 个队次，每年秋天都有。（这一处是审查窗口 12-29 找出来的。）
- 接口在每一场上写着是哪一届，12-28 起库里存下来了，照它分就对。
- 每天出的预测（`t148-v1`）不看这些，一个数不变。只有新模型看。
- 影响不大：28.9 万个队次里动 1,993 个（千分之七），杯赛里的队名并好以后（T237-1）动 3,922 个左右。可动的几乎都是说反了的，或者说得清却写着「不知道」的；说反的 557 个改完剩 7 个。国内联赛那两批（T197-2，再加一百多项杯赛）进来以后只会更多，所以赶在它们前面装。

## 怎么交

- 实现：Codex。分支 `codex/T216-2-cup-editions`，从最新的主干开；一个 PR，标题 `【AI交接】T216-2: 新模型看杯赛进度，按一届一届分`。
- **开工条件**：#573（T216-1）进了主干（改的是同一个文件的同几段），所有者说了「做 T216-2」。
- 只改 `src/zucai/predict/goal_pricing/known_schedule.py`、`src/zucai/predict/goal_pricing/history.py`、`docs/ARCHITECTURE.md` 几句，加新测试 `tests/test_t216_cup_editions.py`。
- 审查：DeepSeek，不改工作流文件，它能合并。合并前核对：核对窗口（验收乙）。
- 合并后派一班 `operation=predict`（每天的正式预测也走 `history.py` 那个函数），再派一班试算（`trial`，`{"version":"t164-pre"}`）。和 T264、T215-2 挨着合并的话，几张合用一班试算。碰上定时的那一班，拿它当确认也行。
- 不改存进库、存档的任何东西，**能整个退回**。
- 期限：T197-2 的比赛进库以前、最后一次回放真跑（T245）以前合并、确认完；别夹在试跑和真跑中间。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（12-29 对着各 PR 的头提交和没开工单子的参考补丁，拿本单的附一实际叠过）：
   - 叠在「主干 `344f80f0` 加八张等着装的 PR」上面，再合 #572、#578、#580、#583、#585、#586，都不冲突；#579 和那八张本来就冲突（两处文档、探测那一个文件），不是本单带来的。
   - 参考补丁 T260、T263-1、T264、T267、T268、T259、T237（国家队那一件）都贴得上。
   - **T261-1 只有一行撞上**：两张都改 `history.py` 第 19 行 `from zucai.models import …`。谁后交审谁合一次主干。
   - `docs/ARCHITECTURE.md`：好几张都改，本单只改 T157 那一节的两句。
2. **数法**：附三数的是每一个训练队次（一场球两边各一个），截点取这一场自己的开球，和 T216-1 的附三、体检同一个取法。体检不单列「杯赛、欧战还在不在」，看不出这一项，所以另给程序。
3. **实现者拿不拿得到数据**：测试只用现造的小赛程，不联网。整库的数归核对窗口。

## 现状（主干 `344f80f0` 加八张等着装的 PR，树 `86cb0043c9f5062d4cea77211e6ade097688c139`；行号都按这棵树的 `known_schedule.py`）

1. **怎么分届**：第 157–158 行 `_cup_season`、第 368–370 行 `cup_season`。第 39 行列着的几项（巴西杯、日联赛杯、日天皇杯、韩国杯、挪威杯）按自然年，别的按 7 月 1 日切。拿接口写的赛季一对，同一届照日子被切成两半的，小的那一半加起来 384 场：瑞典杯 178（944 场里；每年 5、6 月开新的一届）、欧罗巴 130（4,609；6 月底的资格赛 115，2020 年 8 月的收尾 15）、挪威杯 53（947；挪威杯 2026 年起秋天开踢，第二年春天收尾）、日天皇杯 8、日联赛杯 5、足总杯 3、巴西杯 2，德国杯、法国杯、葡萄牙杯、西国王杯、英锦标赛各 1。
2. **存下的赛季**：`match_rounds.season`（T218-1），接口行才有。杯赛、欧战里没有的：欧冠 695 场（football-data.org 不给，竞彩自己的也没有），英锦标赛 7、荷兰杯 4、巴西杯 2、法国杯 2（都是竞彩单独的行）。
3. **怎么判断**：第 501–589 行 `CupResultHistory`。有已经排定的下一轮 → 还在；同一届里别的队踢了更后面的轮次 → 出局；其余 → 不知道。规矩是 T157 单子第 57–59 行定的。几项杯赛合成一个答案（第 584–587 行）：有一项还在就是「还在」，每一项都出局才是「出局」，有一项说不清就是「不知道」。
   - 踢了决赛的两支队，后面没有更晚的轮次，永远是「不知道」。
   - 超级杯只有一场「Final」，踢过的队整个赛季都带着一项「不知道」，另外几项都出局了也合不出「出局」。
   - 一支队这一届还没踢过、也没排定的杯赛，第 579–582 行直接跳过，等于没有这一项。
4. **延期**：接口写延期（`PST`）的，库里状态是 `cancelled`，日子还是原来那一天。T216-1 只去掉「已经有别的场次替它」的（`superseded`），没定新日子的照旧当下一场。`matches.result_checked_utc` 记着最近一次看到这个状态是什么时候。
5. **量出来有多少**（Claude 用附三数的；数据提交 `872a2f0f39c07aa1e8a690bdc5e3577e39e240b2`〔12-29 06:32〕，截点 2026-12-28T22:30Z，训练行 144,281 场、288,562 个队次；「改了以后」是附一的补丁）：

   | | 现在 | 改了以后 | 名字并好以后（估的）：现在 → 改了以后 |
   | --- | ---: | ---: | --- |
   | 国内杯赛：还在 | 92,159 | 92,403 | 111,970 → 112,830 |
   | 国内杯赛：出局 | 29,638 | 30,180 | 40,473 → 40,355 |
   | 国内杯赛：不知道 | 166,765 | 165,979 | 136,119 → 135,377 |
   | 欧战：还在 | 22,951 | 22,966 | 23,752 → 23,770 |
   | 欧战：出局 | 3,958 | 4,019 | 4,926 → 5,008 |
   | 欧战：不知道 | 261,653 | 261,577 | 259,884 → 259,784 |

   - 一共动 1,993 个队次。国内杯赛 1,901 个：不知道 → 出局 1,127，出局 → 不知道 530，不知道 → 还在 189，出局 → 还在 55。欧战 100 个：不知道 → 出局 75，不知道 → 还在 11，出局 → 不知道 10，出局 → 还在 4。没有一个从「还在」变成别的。
   - 「出局 → 不知道」分三类：
     - 还没轮到出场的 493 个，后来真踢了：足总杯 379（英冠 242、英甲 73、英超 64），瑞典杯 111，英锦标赛 3。
     - 日乙 35 个（4 支队次季）：上一届踢过天皇杯，这一届后来没踢。写「不知道」少说了一点，不算错。
     - 上一季拖过来的 12 个，逐个看过，都对：皇家社会 2021 年 2 月两场（上一届国王杯的决赛拖到 4 月，它还在里面），狼队、曼联、法兰克福、赫塔费 2020 年秋天 10 场（那是上一季拖到 8 月才踢完的欧罗巴，新的一季它们没有踢或者还没开始）。
   - **说反了的**（写「出局」、后来在当时已经开踢的那一届里还踢了球，附三的 `refute.py`）：国内杯赛 557 → 7，剩的是 2011 年 3 支英甲队，上一届的比赛库里没有；欧战 11 → 5，4 个是 6 月底新一届刚开踢，1 个是莱比锡 2022 年 3 月，16 强那一轮它没有比赛，直接进了 8 强。
   - 「下一场」在训练队次里一个不变。每天那一趟，往后 14 天的 434 个队次里，指着延期比赛的 7 个变成 0 个。
   - 「名字并好以后」：在内存里把 271 支临时名字的杯赛队按接口编号并到联赛里的那一支，再数一遍，只是估的。
   - 把日程切到截点再读一遍（大考的独立复算就是这么切的），12 个截点 7,390 个队次，和不切的一个不差。
6. **读不出的轮次写法，不补，这一条到此为止**：国内杯赛里只剩两种，日联赛杯 2012、2013 的「1st Round - N」84 场，英锦标赛 2011 到 2015 的「Sectional …」80 场。Claude 试过认了它们：多出 733 个「不知道 → 出局」，全在 2011 到 2016 年，学分量的时候只剩不到百分之三的分量；别的一个不变。认队那一边（T237-1）又写着一条测试「`_round_order` 对这些写法照旧答不出」，现在改会撞上。读不出只会写「不知道」，不会写错。T216 单子列的亚冠精英、亚冠乙、解放者杯那几种，程序根本不记它们的进度（只记欧战和国内杯赛两类），写了也用不上。

## 范围（参考改法见附一，可以直接用；改了什么、为什么，在 PR 里写明）

1. **读赛季**（`history.py`）：`_read_fixtures` 给每一场多带一样 `season`，取自 `match_rounds.season`；没有那张表的老库照旧能读，全是空。`_read_results` 建出表来马上去掉这一列，训练行、正式模型读到的一列不多。
2. **一场属于哪一届**（`cup_edition`）：存着赛季的用存着的，没有的照日子。同一场存了几份的，用写了的那一份；几份写得不一样，当没有。
3. **一支队在某一天该看哪几届**（`_current`）：
   - 那一天所在的那一季（照日子，和现在一样）；
   - 那一季里已经有人踢过的别的届（两届重叠、新一届春天就开踢，都靠这一条）；
   - 它自己下一场杯赛所在的那一届，前提是那一场也在同一季里。
   - 上一季拖过来的那一届，决赛开球以后不再看。
4. **一届什么时候算完**（`cup_over`）：轮次写「Final」的那一场已经开球。完了以后，还在那一季里的队都是「出局」。决赛那一行写着取消、没有比分的也算（2022-05-01 挪威杯决赛就是这样，其实踢了）。
   - **超级杯**：一支队在这一届里只踢过决赛，踢完以后这一项不算数，既不说「出局」也不说「不知道」。
   - **还没轮到出场的国内杯赛**（`_yet_to_enter`）：上一届踢过、这一届已经有人踢完一场、它自己还没出场也没排定的，这一项记「不知道」，合起来就不会是「出局」。这一届决赛开球以后照上面那条算完。欧战不加这一条：上一季在欧罗巴，不等于这一季有资格。
5. **日本的两项杯赛**：2026-07-01 起跟着联赛改成秋天开、第二年春天完，按 7 月 1 日切。以前的照旧按自然年。
6. **已经知道延期的不当下一场**（`called_off`）：几份都写取消、并且都是截点以前看到的，跳过。每天算和回放用同一条规矩：回放的截点早于看到的时刻，照旧当它排在那里。
7. **只有完整口径用新规矩**（`full_profile=True`，也就是新模型和体检）。旧口径（`t157` 那几档、`t164-pre`）分届照旧，一个数不变；延期那一条两边都用。
8. **文档**：`docs/ARCHITECTURE.md` T157 那一节，「「还在」或「已出局」要求有确定的后续赛程或有足够的赛段证据，否则标为未知。」后面加：「杯赛和欧战照接口写的赛季一届一届分，没有写的照日期。一届的决赛开球以后，这一届就结束。只踢过决赛的超级杯不代表这一季的杯赛。上一届踢过、这一届已经开踢而自己还没出场的国内杯赛，记为未知。」「联赛里取消了的场次，已有别的场次替它的不算。」后面加：「截点以前已经看到取消或延期、没有新日子的，也不算下一场。」
9. **测试**：新文件 `tests/test_t216_cup_editions.py`（附二，37 条）。现成的测试一条不改。

## 不做

- 不改「还在、出局、不知道」三种答案本身的意思，不改往后看 8 天，不改「什么算当时已经排定」（T157 单子第 50–52、57–59 行）。
- 不给亚冠、解放者杯、国家队赛事加「还在不在」。T157 只定了欧战和国内杯赛两样，要加是另一件事，先问所有者。
- 不改积分表、不改训练怎么把几份认成一场；不改库里任何一行；不发接口请求；不用赔率或任何市场信息；BET 保持禁用。
- 欧冠没有存下的赛季，照日期分。库里的欧冠从 2023-24 赛季开始，全在当年 7 月到第二年 6 月里头，照日期分一场不错。以后要是补更早的（剩活总表第 49 件），接口那一份带着赛季进来。

## 验收标准

**甲、交审时（Codex）**

1. 新测试贴改前、改后各一遍：没改的底子上 37 条里 21 条不过、16 条过，改完全过。
2. 现成的测试一条不改、全过。`test_t157_motivation.py`、`test_t192_round_labels.py`、`test_t216_one_match_once.py`、`test_t226_awarded_results.py`、`test_t196_standings.py`、`test_t182_selection_audit.py`、`test_t193_league_audit.py`、`test_t185_health_check.py`、`test_t164_daily.py`、`test_t164_replay.py` 单独贴出来。
3. 整套测试看 CI；`ruff check src tests`、`ruff format --check src tests` 不报错。

**乙、合并前核对（核对窗口，断网，当时最新的数据，写明提交号）**

1. 附三的 `edges.py` 在主干和本 PR 各跑一遍，用 `diff.py` 比：没有一个从「还在」变成别的；「出局 → 不知道」的照现状第 5 条那三类分开数，别的逐个看，说得出为什么；`refute.py` 两边各跑一遍，说反了的从几百个降到十几个以内（国内杯赛、欧战加起来）；「下一场」训练队次一个不变；几类的个数和现状第 5 条差得多的，写明为什么（数据新了、队名并好了，会多一些）。
2. T216 单子的附三（`count_calendar.py`）两边各跑一遍：训练行、积分表两个指纹一样；「下一场」一个不变；杯赛进度的指纹会变。
3. 附三的 `cut.py`：切到截点再读，和不切的一个不差。附三的 `off.py`：往后 14 天指着延期、取消比赛的，是 0。
4. 正式预测（`t148-v1`）逐字节不变（除了时间和库的指纹）；试算 `t164-pre` 的几率逐字节不变，附件里只有「下一场」那一格可能变。
5. 体检各跑一遍：只有「下一场」那几行在要预测的比赛上可能变，别的一个数不变。
6. 整套测试。

**丙、合并以后（核对窗口派，Claude 核）**

1. `operation=predict` 那一班成功，正式模型还是 `t148-v1`，每一批都出预测。
2. 试算那一班成功；附件里的「下一场」没有一格指着已经写了延期的比赛。

## 以后要补（记进任务表）

- T197-2 的国内杯赛、T237-1 的队名装好以后，各把附三的 `spans.py`、`lab3.py` 再跑一遍：哪些杯赛的轮次写法读不出、各多少场，列出来。读不出只会写「不知道」，不会写错。
- 亚冠、解放者杯要不要也记「还在不在」：新模型换上以后再看。

## 和别的单子的关系

- **T216-1（#573）**：先装它。本单接着它的 `clock`、`superseded` 往下写。
- **T197-2**：第一批、第二批里一共 142 项国内杯赛。里头很多按自然年踢，第 39 行那张小表里没有它们，照日期分会在 7 月 1 日切成两半；有了存下的赛季就不会。所以本单排在它第 4 步（比赛进库）以前。
- **T237-1**：杯赛里的队认出来以后，国内杯赛「不知道」的队次从 16.6 万降到 13.5 万左右（上面那张表，估的），本单动的也跟着变多。两张谁先都行。
- **T254 第 142 行**：用「找空档」估过 2020 年拖期的杯赛 43 场分错了季。照接口写的赛季对，真错的是日联赛杯 5、足总杯 3、葡萄牙杯、法国杯、德国杯各 1，韩国杯一场不错；欧罗巴 2020 年 8 月的收尾也真的错。都包在现状第 1 条的 384 场里。欧冠那时候的比赛，库里没有。
- **T237 第 309、363 行**（几种轮次写法）：不补，理由在现状第 6 条。
- **T226**：一场没踢完、判了的杯赛，照它的规矩算赛果，本单不碰。
- **T261-1**：`history.py` 第 19 行撞一行，见上。
- **T267**：每天多问几天赛程以后，「下一场」看得更远；延期那一条照旧管用。

## 附一：参考改法

底子是「主干 `344f80f0` 加八张等着装的 PR」（树 `86cb0043`），`git apply` 贴得上。SHA-256 `1ce8292dea5f0972c4db8b28fe831492262d9d46deaad879412c4cd3901e98b8`，308 行。`ruff format`、`ruff check` 都过；碰得到的 96 份测试文件 1,302 条，没过的 0；故意弄坏 33 处，全抓到。整套测试没跑。

```diff
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index eac8d10..add085a 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -16,7 +16,7 @@ from sqlalchemy import create_engine, inspect, select
 from sqlalchemy.orm import Session
 
 from zucai.cross_day_decisions import load_decisions
-from zucai.models import Match, MatchEvent, MatchLineup, MatchStat, Result, Team
+from zucai.models import Match, MatchEvent, MatchLineup, MatchRound, MatchStat, Result, Team
 from zucai.predict import availability
 from zucai.predict.base import availability_sources, utc
 from zucai.predict.goal_pricing import awarded_results
@@ -100,8 +100,16 @@ class _Observation:
     missing_reason: str | None = None
 
 
+def _read_seasons(session):
+    """The provider's own season of a match; football-data.org pages state none."""
+    if not inspect(session.connection()).has_table(MatchRound.__tablename__):
+        return {}
+    query = select(MatchRound.match_id, MatchRound.season).where(MatchRound.season.is_not(None))
+    return dict(session.execute(query).all())
+
+
 def _read_fixtures(session):
-    matches = {}
+    matches, seasons = {}, _read_seasons(session)
     query = select(
         Match.match_id,
         Match.source,
@@ -124,6 +132,7 @@ def _read_fixtures(session):
             counterpart_id=row.counterpart_id,
             result_checked_utc=row.result_checked_utc,
             status=row.status,
+            season=seasons.get(row.match_id),
         )
     return matches
 
@@ -148,7 +157,7 @@ def _read_results(session, fixtures, links):
     )
     if frame.empty:
         return frame
-    frame = frame.drop(columns="status")  # Only the schedule reads it.
+    frame = frame.drop(columns=["status", "season"])  # Only the schedule reads them.
     for name in ("kickoff_utc", "available_utc"):
         frame[name] = pd.to_datetime(frame[name], utc=True, format="ISO8601")
     for name in ("ht_home_goals", "ht_away_goals"):
diff --git a/src/zucai/predict/goal_pricing/known_schedule.py b/src/zucai/predict/goal_pricing/known_schedule.py
index 5f056b7..d5dc2d9 100644
--- a/src/zucai/predict/goal_pricing/known_schedule.py
+++ b/src/zucai/predict/goal_pricing/known_schedule.py
@@ -34,9 +34,12 @@ _KNOCKOUT = (
     (r"round of 16|last 16", 203),
     (r"quarter[\s-]?finals?", 204),
     (r"semi[\s-]?finals?", 205),
-    (r"finals?", 206),
+    (r"finals?", _FINAL := 206),
 )
 _CALENDAR_CUPS = {"巴西杯", "日联赛杯", "日天皇杯", "日本天皇杯", "韩国杯", "挪威杯"}
+# Japan moved its leagues and cups to an autumn start; the first such editions began in August.
+_AUTUMN_CUPS = {"日联赛杯", "日天皇杯", "日本天皇杯"}
+_AUTUMN_START = utc("2026-07-01T00:00Z")
 
 
 @cache
@@ -228,6 +231,8 @@ class _Fixture:
     cancelled: bool = False
     superseded: bool = False
     proof: str | None = None
+    season: int | None = None
+    checked: pd.Timestamp | None = None
 
     @property
     def sides(self):
@@ -236,12 +241,16 @@ class _Fixture:
     def key(self):
         return self.kickoff, self.match_id
 
+    def called_off(self, at):
+        """Postponed without a new date, or cancelled, on a page already read by then."""
+        return self.cancelled and self.checked is not None and self.checked <= at
+
 
 def _schedule_groups(fixtures, rounds, names):
     pairs = defaultdict(list)
     for row in fixtures.values() if isinstance(fixtures, Mapping) else fixtures:
         label = row.get("round_name") or rounds.get(row["match_id"])
-        kickoff = utc(row["kickoff_utc"])
+        kickoff, checked = utc(row["kickoff_utc"]), row.get("result_checked_utc")
         f = _Fixture(
             row["match_id"],
             kickoff,
@@ -251,13 +260,23 @@ def _schedule_groups(fixtures, rounds, names):
             label,
             source=row.get("source"),
             cancelled=row.get("status") == "cancelled",
+            season=row.get("season"),
+            checked=None if checked is None else utc(checked),
         )
         pairs[(names.get(f.league, f.league), f.home, f.away)].append(f)
     canonical, aliases = [], {}
     for members in _games(pairs.values()):
         labels = {f.round_name for f in members if f.round_name}
         label = "conflicting archived rounds" if len(labels) > 1 else next(iter(labels), None)
-        first = replace(members[0], round_name=label, cancelled=all(f.cancelled for f in members))
+        seasons = {f.season for f in members} - {None}
+        checks = [f.checked for f in members]
+        first = replace(
+            members[0],
+            round_name=label,
+            cancelled=all(f.cancelled for f in members),
+            season=seasons.pop() if len(seasons) == 1 else None,
+            checked=None if None in checks else max(checks),
+        )
         canonical.append(first)
         aliases.update({f.match_id: first.match_id for f in members})
     return sorted(canonical, key=_Fixture.key), aliases
@@ -319,6 +338,8 @@ class MotivationSchedule:
             _verified_competitions() if full_profile else (_competition_kinds(), {})
         )
         self._calendar_cups = {self.competition(name) for name in _CALENDAR_CUPS}
+        self._autumn_cups = {self.competition(name) for name in _AUTUMN_CUPS}
+        self._stored_editions = full_profile
         self._unknown_kind = "unknown" if full_profile else "other"
         canonical, self._aliases = _schedule_groups(fixtures, rounds or {}, self._competition_names)
         members = _season_members(canonical, zones)
@@ -366,8 +387,20 @@ class MotivationSchedule:
         return self._competition_names.get(league, league)
 
     def cup_season(self, kickoff, league):
+        """The season a date falls in: a label, or its first year when editions are stored."""
         name = self.competition(league)
-        return str(kickoff.year) if name in self._calendar_cups else _cup_season(kickoff, name)
+        calendar = name in self._calendar_cups
+        if not self._stored_editions:
+            return str(kickoff.year) if calendar else _cup_season(kickoff, name)
+        if name in self._autumn_cups and kickoff >= _AUTUMN_START:
+            calendar = False
+        return kickoff.year - (not calendar and kickoff.month < 7)
+
+    def cup_edition(self, fixture):
+        """The provider's own season when it is stored, otherwise the one its date suggests."""
+        if self._stored_editions and fixture.season is not None:
+            return fixture.season
+        return self.cup_season(fixture.kickoff, fixture.league)
 
     def competition_coverage(self, fixtures, *, direct_matches=()):
         counts = Counter(row["league"] for row in fixtures.values())
@@ -393,6 +426,7 @@ class MotivationSchedule:
         self._fixtures = fixtures
         self._by_id = {f.match_id: f for f in fixtures}
         teams, draws, cup_leagues = defaultdict(list), defaultdict(list), defaultdict(set)
+        finals = defaultdict(list)
         for fixture in fixtures:
             league = self.competition(fixture.league)
             cup = self.kind(fixture.league) in _DRAW_KINDS
@@ -401,9 +435,12 @@ class MotivationSchedule:
                 if cup:
                     draws[team, league].append(fixture)
                     cup_leagues[team].add(league)
+            if self._stored_editions and cup and _round_order(fixture.round_name) == _FINAL:
+                finals[league, self.cup_edition(fixture)].append(fixture.kickoff)
         self._teams = {key: ([f.kickoff for f in rows], rows) for key, rows in teams.items()}
         self._draws = {key: ([f.kickoff for f in rows], rows) for key, rows in draws.items()}
         self._cup_leagues = cup_leagues
+        self._finals = {key: max(kickoffs) for key, kickoffs in finals.items()}
 
     def _row_fixture(self, match_id):
         return self._by_id.get(self._aliases.get(match_id, match_id))
@@ -447,7 +484,8 @@ class MotivationSchedule:
         for fixture in fixtures[lower:upper]:
             if earliest is not None and fixture.kickoff > earliest.kickoff:
                 break
-            if fixture.superseded:  # Even a frozen daily schedule cannot reinstate it.
+            # Even a frozen daily schedule cannot reinstate either of them.
+            if fixture.superseded or fixture.called_off(at):
                 continue
             if proof := self._proof(fixture, at):
                 if earliest is not None:
@@ -468,13 +506,19 @@ class MotivationSchedule:
                 }
         return result if earliest is not None else None
 
-    def known_future(self, team, league, season, cutoff):
+    def cup_over(self, league, edition, at):
+        """Nobody is left in an edition whose final has kicked off."""
+        final = self._finals.get((league, edition))
+        return final is not None and final < at
+
+    def next_draw(self, team, league, cutoff):
         stamps, rows = self._draws.get((team, league), ((), ()))
         index = bisect_left(stamps, cutoff)
-        if index == len(rows):
-            return None
-        first = rows[index]
-        if self.cup_season(first.kickoff, league) == season and self._proof(first, cutoff):
+        return rows[index] if index < len(rows) else None
+
+    def known_future(self, team, league, edition, cutoff):
+        first = self.next_draw(team, league, cutoff)
+        if first and self.cup_edition(first) == edition and self._proof(first, cutoff):
             return first
         return None
 
@@ -491,6 +535,8 @@ class MotivationSchedule:
         cropped._unknown_kind = self._unknown_kind
         cropped._competition_names = self._competition_names
         cropped._calendar_cups = self._calendar_cups
+        cropped._autumn_cups = self._autumn_cups
+        cropped._stored_editions = self._stored_editions
         cropped._index([f for f in self._fixtures if f.kickoff < cutoff or self._proof(f, cutoff)])
         return cropped
 
@@ -504,6 +550,7 @@ class CupResultHistory:
     def __init__(self, known_results, schedule):
         self.schedule = schedule
         events, teams = defaultdict(list), defaultdict(set)
+        self._editions = defaultdict(dict)  # When each edition was first seen in a season.
         for row in known_results:
             league = schedule.competition(row["league"])
             if schedule.kind(league) not in {"uefa", "cup"} or row.get("available_utc") is None:
@@ -519,11 +566,13 @@ class CupResultHistory:
                 )
             elif label != fixture.round_name:
                 fixture = replace(fixture, round_name=label)
-            season = schedule.cup_season(kickoff, league)
+            edition = schedule.cup_edition(fixture)
             known = max(available, kickoff)
-            events[league, season].append((known, fixture))
+            seen = self._editions[league, schedule.cup_season(kickoff, league)]
+            seen[edition] = min(known, seen.get(edition, known))
+            events[league, edition].append((known, fixture))
             for team in fixture.sides:
-                events[team, league, season].append((known, fixture))
+                events[team, league, edition].append((known, fixture))
                 teams[team].add(league)
         self._history = {}
         self._leagues = teams
@@ -535,10 +584,32 @@ class CupResultHistory:
         stamps, rows = self._history.get(key, ((), ()))
         return rows[: bisect_left(stamps, at)]
 
-    def _status(self, team, league, season, at):
-        if self.schedule.known_future(team, league, season, at) is not None:
+    def _current(self, team, league, kickoff, at):
+        """Editions of the season this date falls in; one from the last season ends at its final."""
+        season = self.schedule.cup_season(kickoff, league)
+        editions = {season}
+        editions.update(
+            e for e, seen in self._editions.get((league, season), {}).items() if seen < at
+        )
+        first = self.schedule.next_draw(team, league, at)
+        if first and self.schedule.cup_season(first.kickoff, league) == season:
+            editions.add(self.schedule.cup_edition(first))
+        return {e for e in editions if e == season or not self.schedule.cup_over(league, e, at)}
+
+    def _yet_to_enter(self, team, league, edition, at):
+        """The edition runs without a side of the last one: the FA Cup until January."""
+        return (
+            isinstance(edition, int)
+            and bool(self._known((league, edition), at))
+            and bool(self._known((team, league, edition - 1), at))
+        )
+
+    def _status(self, team, league, edition, at):
+        if self.schedule.known_future(team, league, edition, at) is not None:
             return 1
-        own = self._known((team, league, season), at)
+        if self.schedule.cup_over(league, edition, at):
+            return 0
+        own = self._known((team, league, edition), at)
         if not own:
             return None
         last = max(own, key=_Fixture.key)
@@ -551,7 +622,7 @@ class CupResultHistory:
             and label.startswith("league ")
             and _PHASE_ROUND.fullmatch(label) is not None
         )
-        for other in self._known((league, season), at):
+        for other in self._known((league, edition), at):
             stage = _round_order(other.round_name)
             if league_phase and stage == 202:
                 # After the UEFA league phase the top eight skip this play-off.
@@ -575,11 +646,18 @@ class CupResultHistory:
             kind = self.schedule.kind(league)
             if kind not in {"uefa", "cup"}:
                 continue
-            season = self.schedule.cup_season(kickoff, league)
-            if self._known((team, league, season), at) or self.schedule.known_future(
-                team, league, season, at
-            ):
-                statuses[kind].append(self._status(team, league, season, at))
+            for edition in self._current(team, league, kickoff, at):
+                own = self._known((team, league, edition), at)
+                if self.schedule.cup_over(league, edition, at) and all(
+                    _round_order(match.round_name) == _FINAL for match in own
+                ):
+                    continue  # A super cup already played says nothing about the other cups.
+                if (
+                    own
+                    or self.schedule.known_future(team, league, edition, at)
+                    or (kind == "cup" and self._yet_to_enter(team, league, edition, at))
+                ):
+                    statuses[kind].append(self._status(team, league, edition, at))
 
         def combine(states):
             if 1 in states:
```

## 附二：参考测试 `tests/test_t216_cup_editions.py`

SHA-256 `2269723a5046325406c5745a01882e651f6df1f9774bf62b8af769aef442dd56`，334 行。

```python
"""T216-2: cup progress follows the stored edition, and a match already called off is not next."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai.models import Base, Match, MatchRound, Result, Team
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.known_schedule import CupResultHistory, MotivationSchedule
from zucai.predict.goal_pricing.t164_context import DailySchedule

ME, OTHER, THIRD, FOURTH = 1, 2, 3, 4


def tie(day, home, away, stage, season=None, *, cup="挪威杯", **changes):
    row = dict(
        match_id=f"{cup}:{day}:{home}",
        source="apif",
        league=cup,
        kickoff_utc=f"{day}T12:00Z",
        available_utc=f"{day}T15:00Z",
        home_id=home,
        away_id=away,
        round_name=stage,
        season=season,
    )
    return {**row, **changes}


def progress(games, day, *, league="挪超", kind="domestic_cup", full=True, cut=False):
    """What is known on a league day of ME, before that day's kickoff."""
    row = tie(day, ME, 9, "Regular Season - 20", cup=league)
    schedule = MotivationSchedule([*games, row], {}, full_profile=full)
    if cut:
        schedule = schedule.truncated(row["kickoff_utc"])
    return CupResultHistory(games, schedule).context(row, "home", row["kickoff_utc"])[kind]


# Norway: the 2025 final was played in December, the 2026 cup had begun in August.
OUT_2025 = [
    tie("2025-06-18", OTHER, ME, "Round of 16", 2025),
    tie("2025-09-24", OTHER, THIRD, "Semi-finals", 2025),
]
IN_2026 = [
    tie("2025-08-27", 5, ME, "2nd Round", 2026),
    tie("2026-03-08", ME, 6, "Round of 16", 2026),
]
OUT_2026 = [
    tie("2025-08-27", 5, ME, "2nd Round", 2026),
    tie("2025-09-25", 5, 6, "3rd Round", 2026),
]


@pytest.mark.parametrize(
    "games, day, expected",
    [
        (OUT_2025, "2025-10-05", 0),
        ([*OUT_2025, *OUT_2026], "2025-10-05", 0),
        # Still in the new one: the draw for March is known, its date lies in the next year.
        ([*OUT_2025, *IN_2026], "2025-10-05", 1),
        # The new year changes nothing about who is left in the edition that is running.
        ([*OUT_2025, *OUT_2026, tie("2026-03-08", 5, 6, "Round of 16", 2026)], "2026-04-05", 0),
        # Nothing of 2026 was played yet: the edition of that number is the one to look at.
        (OUT_2026, "2026-02-18", 0),
        # Nor anything of the new edition: my own next tie shows that it exists.
        ([OUT_2025[0], IN_2026[0]], "2025-08-23", 1),
    ],
)
@pytest.mark.parametrize("cut", [False, True])
def test_two_editions_of_one_year_are_kept_apart(games, day, expected, cut):
    assert progress(games, day, cut=cut) == expected


def test_a_copy_without_a_season_takes_it_from_the_other():
    lottery = dict(
        OUT_2026[0], match_id="jc:1", source="jc", season=None, kickoff_utc="2025-08-27T11:00Z"
    )
    assert progress([lottery, *OUT_2026], "2026-02-18") == 0
    # Two different numbers for one match prove nothing; the date decides again.
    wrong = dict(lottery, season=2025)
    assert progress([wrong, *OUT_2026], "2026-02-18") is None


def test_a_first_round_in_spring_belongs_to_the_next_edition():
    """Sweden starts in May, before the previous final: a winner there is not out."""
    old = [
        tie("2024-08-21", OTHER, ME, "2nd Round", 2024, cup="瑞典杯"),
        tie("2025-05-29", THIRD, FOURTH, "Final", 2024, cup="瑞典杯"),
    ]
    won = tie("2025-05-20", 5, ME, "1st Round", 2025, cup="瑞典杯")
    assert progress([*old, won], "2025-06-14", league="瑞典超甲") is None
    assert progress([*old, won], "2025-06-14", league="瑞典超甲", full=False) == 0
    # Losing the second round in August settles it, whatever the calendar says.
    lost = tie("2025-08-20", OTHER, ME, "2nd Round", 2025, cup="瑞典杯")
    later = tie("2026-02-21", OTHER, THIRD, "Group Stage - 1", 2025, cup="瑞典杯")
    assert progress([*old, won, lost, later], "2026-04-04", league="瑞典超甲") == 0
    # Before anyone has played in the new edition, nobody is in it.
    third = tie("2024-10-30", OTHER, THIRD, "Round of 32", 2024, cup="瑞典杯")
    others = tie("2025-05-20", 5, 6, "1st Round", 2025, cup="瑞典杯")
    for day, state in (("2025-05-10", 0), ("2025-05-24", 1)):
        assert progress([old[0], third, others, lost], day, league="瑞典超甲") == state


def test_japanese_cups_now_run_over_the_new_year():
    games = [
        tie("2026-10-14", OTHER, ME, "Round of 32", 2026, cup="日联赛杯"),
        tie("2026-11-11", OTHER, THIRD, "Quarter-finals", 2026, cup="日联赛杯"),
    ]
    for cut in (False, True):  # No tie of 2027 was played yet.
        assert progress(games, "2026-12-05", league="日职", cut=cut) == 0
        assert progress(games, "2027-02-20", league="日职", cut=cut) == 0
    before = [
        tie("2025-05-21", OTHER, ME, "3rd Round", 2025, cup="日联赛杯"),
        tie("2025-09-03", OTHER, THIRD, "Quarter-finals", 2025, cup="日联赛杯"),
    ]
    assert progress(before, "2025-10-04", league="日职") == 0
    assert progress(before, "2026-03-07", league="日职") is None  # A new year, a new cup.


def test_the_next_season_is_not_pulled_forward():
    """An ordinary cup: in June nobody is in the edition that starts in August."""
    games = [
        tie("2025-04-26", OTHER, ME, "Semi-finals", 2024, cup="法国杯"),
        tie("2025-08-17", ME, 6, "1st Round", 2025, cup="法国杯"),
    ]
    assert progress(games, "2025-05-17", league="法甲") is None
    assert progress(games, "2025-07-05", league="法甲") == 1


def test_an_edition_is_over_for_everyone_once_its_final_kicked_off():
    final = tie("2025-03-16", ME, OTHER, "Final", 2024, cup="英联赛杯")
    semi = tie("2025-02-05", THIRD, ME, "Semi-finals", 2024, cup="英联赛杯")
    fa_cup = [
        tie("2025-01-11", OTHER, ME, "Round of 64", 2024, cup="英格兰足总杯"),
        tie("2025-02-08", OTHER, THIRD, "Round of 32", 2024, cup="英格兰足总杯"),
    ]
    assert progress([semi, final], "2025-03-08", league="英超") == 1
    assert progress([semi, final], "2025-04-05", league="英超") == 0
    assert progress([semi, final, *fa_cup], "2025-04-05", league="英超") == 0
    assert progress([semi, final], "2025-04-05", league="英超", full=False) is None
    # The provider's page may never get the score of a final that was played.
    lost = dict(final, status="cancelled", available_utc=None)
    assert progress([semi, lost], "2025-04-05", league="英超") == 0


def test_an_edition_that_ran_over_ends_at_its_final():
    """The European cups of 2019-20 were finished in August 2020, in the next season."""
    games = [
        tie("2020-02-20", OTHER, ME, "Round of 32", 2019, cup="欧罗巴"),
        tie("2020-08-10", OTHER, THIRD, "Quarter-finals", 2019, cup="欧罗巴"),
        tie("2020-08-21", OTHER, FOURTH, "Final", 2019, cup="欧罗巴"),
    ]
    assert progress(games, "2020-08-15", league="瑞超", kind="europe") == 0
    assert progress(games, "2020-09-20", league="瑞超", kind="europe") is None


@pytest.mark.parametrize(
    "cup, league, kind, main",
    [
        ("英格兰社区盾", "英超", "domestic_cup", "英格兰足总杯"),
        ("欧洲超级杯", "西甲", "europe", "欧罗巴"),
    ],
)
def test_a_super_cup_already_played_does_not_speak_for_the_season(cup, league, kind, main):
    shield = tie("2025-08-10", ME, OTHER, "Final", 2025, cup=cup)
    assert progress([shield], "2025-08-09", league=league, kind=kind) == 1
    assert progress([shield], "2025-08-23", league=league, kind=kind) is None
    out = [
        tie("2026-01-10", OTHER, ME, "Round of 64", 2025, cup=main),
        tie("2026-02-14", OTHER, THIRD, "Round of 32", 2025, cup=main),
    ]
    assert progress([shield, *out], "2026-03-07", league=league, kind=kind) == 0


def test_without_a_stored_season_the_date_decides_as_before():
    old = [
        tie("2024-10-30", OTHER, ME, "2nd Round", cup="德国杯"),
        tie("2025-02-05", OTHER, THIRD, "Quarter-finals", cup="德国杯"),
    ]
    assert progress(old, "2025-04-05", league="德甲") == 0
    assert progress(old, "2025-08-23", league="德甲") is None
    # Rows with and without the number meet in one edition.
    mixed = [old[0], dict(old[1], season=2024)]
    assert progress(mixed, "2025-04-05", league="德甲") == 0
    year = [
        tie("2025-04-30", OTHER, ME, "3rd Round", cup="巴西杯"),
        tie("2025-08-06", OTHER, THIRD, "Round of 16", 2025, cup="巴西杯"),
    ]
    assert progress(year, "2025-09-14", league="巴甲") == 0


def test_the_old_profile_reads_neither_the_number_nor_the_final():
    games = [*OUT_2025, *IN_2026]
    bare = [{key: value for key, value in game.items() if key != "season"} for game in games]
    for day in ("2025-10-05", "2026-04-05"):
        assert progress(games, day, full=False) == progress(bare, day, full=False)


def stored(rounds):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    if not rounds:
        MatchRound.__table__.drop(engine)
    session = Session(engine)
    session.add_all([Team(id=1, name="甲", aliases=[]), Team(id=2, name="乙", aliases=[])])
    session.flush()
    for key, day in (("apif:1", "2025-08-13"), ("fd:2", "2025-08-16")):
        row = dict(match_id=key, home_team_id=1, away_team_id=2, kickoff_utc=f"{day}T17:00:00Z")
        session.add(Match(**row, source=key.split(":")[0], league="挪威杯", status="finished"))
        session.flush()
        session.add(Result(match_id=key, home_goals=1, away_goals=0))
    if rounds:
        seen = dict(captured_utc="2025-08-14T00:00:00Z", via="own_row", round_label="1st Round")
        for provider, season in (("apif", 2026), ("fdorg", None)):
            session.add(
                MatchRound(
                    match_id="apif:1",
                    provider=provider,
                    provider_match_id="1",
                    season=season,
                    **seen,
                )
            )
    session.commit()
    return session


@pytest.mark.parametrize("rounds, season", [(True, 2026), (False, None)])
def test_the_season_is_read_for_the_schedule_only(rounds, season):
    with stored(rounds) as session:
        fixtures = history._read_fixtures(session)
        results = history._read_results(session, fixtures, [])
    assert fixtures["apif:1"]["season"] == season
    assert fixtures["fd:2"]["season"] is None
    assert len(results) == 2
    assert not {"season", "status"} & set(results.columns)


ROW = tie("2027-01-02", ME, OTHER, "Regular Season - 24", cup="英超")
SOON = tie(
    "2027-01-09",
    ME,
    THIRD,
    "Regular Season - 25",
    cup="英超",
    status="cancelled",
    result_checked_utc="2026-12-28T16:48Z",
)
AFTER = tie("2027-01-10", ME, FOURTH, "Regular Season - 26", cup="英超")


@pytest.mark.parametrize(
    "changes, at, found",
    [
        ({}, "2026-12-29T00:00Z", AFTER),
        ({}, "2026-12-28T16:48Z", AFTER),
        # Earlier that day nobody had read it: a replay must not know.
        ({}, "2026-12-28T16:00Z", SOON),
        ({"result_checked_utc": None}, "2026-12-29T00:00Z", SOON),
        ({"status": "scheduled"}, "2026-12-29T00:00Z", SOON),
    ],
)
@pytest.mark.parametrize("full", [False, True])
def test_a_match_known_to_be_called_off_is_not_next(changes, at, found, full):
    games = [ROW, {**SOON, **changes}, AFTER]
    replay = MotivationSchedule(games, {}, full_profile=full)
    daily = DailySchedule(games, {}, {}, cutoff=at, full_profile=full)
    for schedule in (replay, daily):
        assert schedule.next_match(ROW, "home", at)["match_id"] == found["match_id"]


def test_one_live_copy_keeps_the_match():
    """Two providers, one of them still showing the old day as postponed."""
    live = dict(
        SOON,
        match_id="jc:1",
        source="jc",
        status="scheduled",
        kickoff_utc="2027-01-09T15:00Z",
        result_checked_utc=None,
    )
    schedule = MotivationSchedule([ROW, SOON, live, AFTER], {}, full_profile=True)
    assert schedule.next_match(ROW, "home", "2026-12-29T00:00Z")["match_id"] == SOON["match_id"]
    # Nobody knows when the second one was read.
    blank = dict(live, status="cancelled")
    schedule = MotivationSchedule([ROW, SOON, blank, AFTER], {}, full_profile=True)
    assert schedule.next_match(ROW, "home", "2026-12-29T00:00Z")["match_id"] == SOON["match_id"]
    # Both say so, but the second was only read later.
    late = dict(live, status="cancelled", result_checked_utc="2026-12-30T00:00Z")
    schedule = MotivationSchedule([ROW, SOON, late, AFTER], {}, full_profile=True)
    for at, found in (("2026-12-29T00:00Z", SOON), ("2026-12-30T00:00Z", AFTER)):
        assert schedule.next_match(ROW, "home", at)["match_id"] == found["match_id"]


def test_a_cup_i_have_yet_to_enter_is_not_lost():
    """England's top sides join the FA Cup in January: losing the League Cup settles nothing."""
    lost = [
        tie("2025-08-26", OTHER, ME, "2nd Round", 2025, cup="英联赛杯"),
        tie("2025-09-23", OTHER, THIRD, "3rd Round", 2025, cup="英联赛杯"),
    ]
    last = tie("2025-01-11", ME, 7, "3rd Round", 2024, cup="英足总杯")
    early = tie("2025-08-16", 5, 6, "Preliminary Round", 2025, cup="英足总杯")
    later = tie("2025-10-11", 5, 6, "Preliminary Round", 2025, cup="英足总杯")
    final = tie("2026-05-16", 5, 6, "Final", 2025, cup="英足总杯")

    def state(*games, day="2025-10-05"):
        return progress([*lost, *games], day, league="英超")

    assert state(last, early) is None
    # Not in it last year, not begun by then, already decided: as before.
    older = tie("2024-01-06", ME, 7, "3rd Round", 2023, cup="英足总杯")
    assert state(older, early) == 0
    assert state(last, later) == 0
    assert state(last, early, final, day="2026-05-24") == 0
    # The old profile keeps its answer.
    trophy = [dict(game, league="英锦标赛") for game in (last, early)]
    for full, expected in ((True, None), (False, 0)):
        found = progress([*lost, *trophy], "2025-10-05", league="英甲", full=full)
        assert found == expected
    # Once I have played there, that edition speaks for itself.
    mine = tie("2026-01-10", ME, 8, "3rd Round", 2025, cup="英足总杯")
    after = tie("2026-02-14", 8, 9, "4th Round", 2025, cup="英足总杯")
    assert state(last, early, mine, after, day="2026-02-21") == 0


def test_european_cups_are_entered_by_right_not_by_waiting():
    """Out of the Champions League; the Europa League of last season is no ticket for this one."""
    games = [
        tie("2025-01-23", ME, 7, "League Stage - 7", 2024, cup="欧罗巴"),
        tie("2025-08-12", OTHER, ME, "3rd Qualifying Round", 2025, cup="欧冠"),
        tie("2025-08-19", OTHER, THIRD, "Play-offs", 2025, cup="欧冠"),
        tie("2025-08-21", 5, 6, "Play-offs", 2025, cup="欧罗巴"),
    ]
    assert progress(games, "2025-10-05", league="英超", kind="europe") == 0
```

## 附三：数数的程序（只给核对用，不放进仓库）

都在试做脚本分支 `trial-scripts/T216-2/`，只读、断网，直接从数据分支的一次提交拼一个内存小库：

- `edges.py`、`diff.py`：每个训练队次的「还在不在」和「下一场」，改前改后比；`edges_merged.py`：先在内存里把临时名字的杯赛队并好再数。
- `refute.py`：写着「出局」、后来同一届里还踢了球的有几个；`early.py`：「出局 → 不知道」的分类数。
- `cut.py`：切到截点再读，要一样；`off.py`：往后几天有几个「下一场」指着延期的比赛。
- `spans.py`、`lab3.py`：每一届的起止、照日子猜错几场、哪些轮次写法读不出；`one_team.py`：看一支队在一项杯赛里的每一场。
- `mut.py`：弄坏试验。
