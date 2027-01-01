# T290 大考调快：存着的中间结果别每回倒光重算

## 来源

- 任务表 #228 埋点 12-24 那一行（#498）：「另开一张小单把猜首发调快」，上线前做完，排在最后一次回放以前。从那以后大考又多了六样新东西，10-04 那一周在大考的机器上要 2,446 秒（核对窗口量的，#644 的评论 8274213982）。
- 审查窗口 01-01 量出慢的大头在哪（[#228 的评论 8275964095](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8275964095) ），又写了参考改法和 11 条测试（[评论 8276332171](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8276332171) ，整份在附一）。下面「现状」里的程序行号 Claude 在主干上逐行对过；用时的数是审查窗口量的，Claude 没重跑。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它让大考少干等：同样的题、同样的答案，少算十几到二十几个钟头（估的）。大考返工一轮就要从头再来一遍，省下来的是天数。

每天的预测一个数不变，大考的成绩一个数不变；不问接口，不花钱，不碰 `data/`，不改表。

## 大白话

1. 新模型每学一回，要给每一场老比赛算两样东西：球队近况、积分形势。算过的存着，下回对得上指纹就直接拿来用。
2. **存着的东西有个上限，15 万条，定得比学一回要存的还少。** 截到 2025-10-05 有 127,092 场老比赛，一回就要存 254,185 条。下一回开头一看超了，全倒掉，十几万场从头算。等于没存。
3. 还有两处小的：积分形势每场只留一格，「关掉某一样」的几组轮着算，互相把对方的顶掉；同一周里二十组各自把老比赛的表从头建一遍。改成：老比赛那一行照旧存全的，哪一组少哪一样，用的时候把那几列抹成 0；表一周里只建一次。
4. 这一张把三处都改掉。算法一个字不动，只动「怎么省着算」。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T290-replay-feature-cache`，一个 PR，标题 `【AI交接】T290: 大考调快：存着的中间结果不再每回倒光`。
- 审查：DeepSeek；合并前核对：核对窗口。不改工作流文件，不碰 `data/`，不改表，能整个退回。
- 要改的文件：`src/zucai/predict/goal_pricing/t164_replay.py`、`t164_context.py`、`t157_model.py`，一份新测试 `tests/test_exam_reuses_features.py`，`docs/ARCHITECTURE.md` 几句。参考改法在附一，可以直接用；范围第 2、5、6 条附一里没有，要自己补；和附一不一样的地方在 PR 里写明为什么。
- 合并以后跟一班 `operation=predict` 确认、一次 `t164-pre` 试算，能和挨着合的共用。
- **要排在最后那次大考以前装上。大考的试跑和真跑中间别合。**

## 现状（行号照主干 `3aa8aa0a64f7f183af909931efe6c7abbc6e9f45`；`58e25e71cf3fe6a5ebcb8c80c2fa7b1531c9c17f` 上这三个文件没变）

1. `src/zucai/predict/goal_pricing/t164_replay.py` 第 107 行 `MAX_FEATURE_CACHE_ENTRIES = 150_000`。第 728 行：每准备一个截点以前数一遍存了多少条，到了上限就清：完整版只留按人算的那一格（`personnel_lru`），别的全倒。倒的时候不记日志，所以一直没人看见。
2. 近况：`t157_model.py` 第 397–419 行，一场一条，带指纹（赛事、两队、开球、开球以前看得见的比赛的指纹），对不上才重算。
3. 积分形势：`t157_model.py` 第 446 行 `_training_motivation`，钥匙是第 471 行的 `("motivation", stage, 比赛编号)`，一场只有一格；指纹里带着 `self.disabled_features`（第 454 行）。两组关掉的东西不一样，后算的就把先算的顶掉，轮着来就谁也用不上。
4. 审查窗口量的（主干 `f2e0150c2b2590894d22167df0bdf8238efe2b61`，它那份库只有英超、西甲、德甲、挪超、欧冠五个赛事的技术数据；2025-10-05 那一周 225 场；「选参明细」二十组里挑了四组；只量用时）：

   | 组 | 今天的上限 | 上限放开 | 两边预测的指纹 |
   | --- | --- | --- | --- |
   | 不看杯赛处境 | 132.6 秒 | 103.7 秒 | 一样 |
   | 换教练打折 0.7 | 132.1 秒 | 104.9 秒 | 一样 |
   | 开季不放宽 | 133.8 秒 | 52.6 秒 | 一样 |

   前两组省得少，就是第 3 条那一处在顶。
5. 「选参明细」（`t164_replay.py` 第 860 行 `_selection_data_week`）同一周的二十组，学的老比赛绝大多数是同一批行，现在每组各建一遍，十秒上下一遍（审查窗口量的）。
6. **现在还没出大事的原因，和以后会出的事**：没选上「积分形势」的那几轮只存近况，127,000 到 145,000 条，刚好在上限底下。T197-2 那九万多场老比赛补进来以后，光近况就过线，每一轮、每一周都要从头算。
7. 每天那条路也走 `t157_model.py` 这两处，可它一班只学一回，碰不到上限。

体检有关的数：这一张不动算法、不动读数据，体检每一项都不该变（验收乙第 4 条）。

## 范围

1. **上限放到 1,000,000。** 审查窗口数的：今天一回要存 25 万到 29 万条，T197-2 那九万多场补进来以后 48 万条，一百万装得下；再往上放只多占内存。整库上到底存了多少条，核对窗口合并前量（验收乙第 2 条）；量出来超过五十万，停下来告诉 Claude。
2. **倒掉的时候记一行日志**（倒了多少条、上限是多少）。以后再碰上限，日志里看得见，不用再靠人量。
3. **「关掉某一样」的几组共用存着的那一行。** 老比赛那一行照旧存全的（指纹里不再带「关掉了哪几样」）；哪一组少哪一样，拼成大表以后把那几列抹成 0，和要预测的那一场一个样子。每天那条路不关任何一样，值不许变。
4. **「选参明细」同一周里老比赛的表只建一次**，二十组共用；换了「只用赛前名单」（`captured_training_only`）或者中立场名单才重建。
5. **顺手把同一类的查全**（所有者的规矩：一次找全）：大考那条路上所有「存着下回用」的地方（这一份、`personnel_lru`、`component_cache`、别的有的话也算），列一张表贴在 PR 里：上限多少、一周下来装了多少、满了怎么办。还有哪一处也是「定得比一回要装的还小」，一起改；拿不准的写出来，别硬改。
6. 新测试一份，管上面第 1–4 条（见验收甲）。`docs/ARCHITECTURE.md` 现在没写这个上限，加两三句：上限多少、满了怎么办、积分形势各存各的。

## 不做

- 不动算法：近况、积分形势怎么算，指纹里有什么，一个字不改。存着的只在指纹对得上的时候才用，这一条不许松。
- 不动每天的预测、正式模型、日报；不改挑参数的办法、大考怎么判分。
- 不碰赔率；不看这一张改前改后在选参、留出、全新三段比赛上准不准（只比指纹，只量用时和内存）。
- **猜首发那一步自己的提速不在这一张里**（`t164_players.py`、`t164_expected_lineup.py` 那一路）。见「以后要补」。
- 不为了省内存改成存到盘上；内存不够就停下来说（验收乙第 2 条）。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：#655（T263-3 乙，在审）改 `t164_replay.py`、`t164_context.py`；#647（T279-2，草稿）改 `t164_context.py`。审查窗口把附一在 #642、#644、#650、#654、#655 各自先合进去的树上都试贴过，贴得上。**#647 有一处要接**：它在 `t164_context.py` 里给 `full_history` 多传了 `left_out=switched_off(parameters)`，要把这一样也放进新写的 `choices = dict(...)` 里（少了它，「学不学国际赛事」那两组会拿错老比赛）；谁后合谁接，接的时候给新测试多加一组「不学国际比赛」。`t157_model.py` 没有别的开着的 PR 在改。交审以前并一次主干。
2. **数是不是同一种数法**：「存了多少条」就是第 728 行那个数法（各组字典的条数加起来）；「指纹」用大考自己算的那一个（逐场预测的指纹），不另造。
3. **实现者拿不拿得到同一份数据**：测试只用 `data/fixtures/` 和测试里自己拼的小库，不联网。整库那一遍（验收乙）归核对窗口。

## 验收标准

### 甲、交审以前（Codex）

1. 新测试全过，至少管住这几样：
   - 同一个截点连学两回，第二回老比赛的近况、积分形势一场也不重算；
   - 两组关掉的东西不一样，轮着算，后算的那一组一场也不重算；各组拼出来的大表，和不存、各算各的逐字节一样（关掉的那几列是 0，别的列一个数不差）；
   - 老比赛里有一场变了（比分、时间、看得见的时刻），指纹对不上的那几场照样重算，别的不重算；
   - 开着存和关掉存，算出来的逐字节一样；
   - 真到了上限：倒掉、记一行日志、结果不变；
   - 「选参明细」同一周二十组，老比赛的表只建一次；换了赛前名单那个开关或者中立场名单，重建。
2. 把改法逐处改坏（抹错列、少抹一样、指纹少一项、该重建的不重建），每一种都有测试抓住。审查窗口改坏 16 处抓住 15 处，漏的是「上限改回十五万」：测试里的库太小碰不到。范围第 2 条的日志那条测试要把它补上（拿一个小上限试）。
3. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。老测试要动的，逐条写明为什么。
4. PR 里贴：范围第 5 条那张表；手上那份库同一周改前改后的用时（写明是哪一份库，体检输出里带库的指纹）。

### 乙、合并以前（核对窗口，断网，整库）

1. 正式模型 `t148-v1`、`t164-pre` 当天那一批，改前改后逐字节一样。
2. 整库上「选参明细」走一周（二十组）：每一组改前改后的指纹一样；报改前改后的用时，程序和整机最高占多少内存，一周走完存了多少条。**整机超过 14 GB 就停，告诉 Claude。**
3. 接着再走一周：内存不比上一周高出一截（存的条数写明），日志里没有「倒掉」那一行。
4. 体检改前改后 `--compare`：逐项一样。
5. 对得上，在 PR 上写「可以合并」「每天的预测没变」。不看、不报准不准。

### 丙、合并以后（Claude 收）

- 确认班成功；正式模型的版本、参数指纹不变，和上一班同场比没有因为这张单变的。
- 试算 `t164-pre` 和核对窗口合并前算的一样。回执。

### 丁、大考

- 试跑里看日志：没有「倒掉」那一行；「选参明细」和候选接力每一周的用时，和装上以前的对着写，照实报省了多少。没省下来，写明卡在哪一段。

## 以后要补（同时记在任务表 #228 的埋点）

- 埋点 12-24 那一行说的是「猜首发慢一成」。这一张改的是另一处更大的；装上以后请核对窗口在整库上同一周再量一回，猜首发那一路还占多少。还慢，另出一张单；不慢了，那一行埋点才算了结。
- 上限放开以后内存会多占一些。T197-2 补完九万多场以后，请核对窗口再量一回存了多少条、占多少内存，过了五十万条就再出单。

## 试过的

- 审查窗口（断网，副本）：上面「现状」第 4、5 条的用时（那是只放开上限时量的）；四组的预测指纹改前改后一样。附一：新测试 11 条过；和这三个文件有关的 49 份测试文件 821 条过；`ruff` 过。整整一周二十组逐组的指纹它在跑；整库上的用时和内存它没有数，要核对窗口量。
- 换算是它估的，不是量的：「选参明细」一周二十组现在四十八分钟上下，三处都改以后十七到二十分钟，四十九周合起来省二十几个钟头（十台机器分着跑）；候选接力是一台机器一周接一周跑，只要有一个候选选上「积分形势」，后面十来轮合起来多等十二到十四个钟头。
- Claude（01-01 16:00，副本）：对了程序的行号（第 107、728 行；`t157_model.py` 第 397–419、446、454、471 行；第 860 行）；附一的 SHA-256 对得上，贴在主干 `3aa8aa0a64f7f183af909931efe6c7abbc6e9f45` 上是树 `bd8baba14a99358f14b7402c6cdc694601e13434`，贴在 `58e25e71cf3fe6a5ebcb8c80c2fa7b1531c9c17f` 上是树 `d6b9616f7f84d4c23231e67f0bc8c7acbb241b14`；`tests/test_exam_reuses_features.py` 11 条全过，`ruff check`、`ruff format --check` 过。别的测试、真数据、用时和内存 Claude 都没跑。

## 附一 参考改法（审查窗口写的；4 个文件：三个程序文件加 35 减 10，一份新测试 143 行；279 行，SHA-256 `085b77f2cfd91be7f1d468150c392678da876026a261ae8a6d80e6bba50a0757`）

围栏里的字原样存成一个文件，末尾留一个换行，指纹对上了在主干上 `git apply`。

````diff
diff --git a/src/zucai/predict/goal_pricing/t157_model.py b/src/zucai/predict/goal_pricing/t157_model.py
index 26af74e..26bb47b 100644
--- a/src/zucai/predict/goal_pricing/t157_model.py
+++ b/src/zucai/predict/goal_pricing/t157_model.py
@@ -33,6 +33,12 @@ _STANDINGS = (
     "relegation_pressure",
     "no_stakes",
 )
+# What each stage adds to a row of _context_features. An arm can do without any one of them.
+_SWITCHES = (
+    ("next_match", 2 + len(_KINDS)),
+    ("standings", 2 * len(_STANDINGS)),
+    ("cup_status", 4),
+)
 _RATIO_COLUMNS = 2 * len(WINDOWS)
 _FORM_COLUMNS = 4 * len(WINDOWS)
 _HISTORY_IDENTITY = (
@@ -431,9 +437,8 @@ class CandidateFold:
 
     def prepare_motivation(self, stage):
         """Build the widest required feature matrix just once for each replay week."""
-        width = 4 + int(self.full_context) + (6 if stage >= 1 else 0)
-        width += 2 * len(_STANDINGS) if stage >= 2 else 0
-        width += 4 if stage >= 3 else 0
+        start = 4 + int(self.full_context)
+        width = start + sum(size for _, size in _SWITCHES[:stage])
         if self._context_arrays is None or self._context_arrays.shape[1] < width:
             values = []
             if self.feature_cache is not None and stage and self._history_hashes is None:
@@ -441,17 +446,23 @@ class CandidateFold:
             for row in self.rows:
                 values.extend(self._training_motivation(row, stage))
             self._context_arrays = np.asarray(values)
+            for name, size in _SWITCHES:
+                if name in self.disabled_features:
+                    self._context_arrays[:, start : start + size] = 0.0
+                start += size
         return width
 
     def _training_motivation(self, row, stage):
+        """Whole rows, for arms without one of these inputs as well: they share the stored ones."""
         at = row["kickoff_utc"]
         if self.feature_cache is None or not stage:
-            return self._context_features(row, self._motivation(row, at, stage), stage)
+            return _context_features(
+                row, self._motivation(row, at, stage), stage, full=self.full_context
+            )
         times, prefixes = self._history_hashes
         identity = (
             self.schedule,
             self.zones,
-            self.disabled_features,
             row["league"],
             row["home_id"],
             row["away_id"],
@@ -472,7 +483,9 @@ class CandidateFold:
         prior = self.feature_cache.get(key)
         if prior is not None and identity == prior[0]:
             return prior[1]
-        values = np.asarray(self._context_features(row, self._motivation(row, at, stage), stage))
+        values = np.asarray(
+            _context_features(row, self._motivation(row, at, stage), stage, full=self.full_context)
+        )
         self.feature_cache[key] = (identity, values)
         return values
 
diff --git a/src/zucai/predict/goal_pricing/t164_context.py b/src/zucai/predict/goal_pricing/t164_context.py
index 6fa5738..ed999a9 100644
--- a/src/zucai/predict/goal_pricing/t164_context.py
+++ b/src/zucai/predict/goal_pricing/t164_context.py
@@ -446,7 +446,9 @@ def prepare_fold(
     neutral_venues=None,
     captured_training_only=False,
     disabled_features=(),
+    last_history=None,
 ):
+    """last_history: a list of its own for each cutoff, kept by folds that differ in more."""
     from zucai.predict.goal_pricing.t164_model import CandidateFold
     from zucai.predict.goal_pricing.t164_players import PlayerHistory
     from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory
@@ -474,9 +476,14 @@ def prepare_fold(
         feature_cache = feature_cache.setdefault(key, {})
     if full_metrics:
         venues = neutral_venues if neutral_venues is not None else NeutralVenues.read()
-        history = full_history(
-            corpus, cutoff, neutral_venues=venues, captured_training_only=captured_training_only
-        )
+        choices = dict(captured_training_only=captured_training_only)
+        kept = [] if last_history is None else last_history
+        # Folds only read these rows. Most arms of one week learn from the very same ones.
+        if not kept or kept[0] is not venues or kept[1] != choices:
+            kept.clear()
+            rows = full_history(corpus, cutoff, neutral_venues=venues, **choices)
+            kept.extend((venues, choices, rows))
+        history = kept[2]
     else:
         venues = None
         history = corpus.view(cutoff, extended_technical=True)
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 9d7e4a6..fbd087d 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -104,7 +104,10 @@ ACTUAL_FIELDS = ("home_goals", "away_goals", "ht_home_goals", "ht_away_goals")
 TEAM_ABLATIONS = ("fouls", "offsides", "saves", "goals_prevented")
 AUDIT_SEED = 164
 TECHNICAL_CLOCK = "t148-v1/conservative"
-MAX_FEATURE_CACHE_ENTRIES = 150_000
+# One fold stores its form and its motivation for every training match: 290,000 entries by now,
+# 480,000 with the domestic leagues. A limit below that empties the store before every fold, and
+# each round of the selection computes all of them again.
+MAX_FEATURE_CACHE_ENTRIES = 1_000_000
 SOURCE_ROOT = Path(__file__).resolve().parents[4]
 _PROCESS_REPLAY = None
 
@@ -859,6 +862,7 @@ class Replay:
 
     def _selection_data_week(self, week, plan, selected):
         cutoff, batch = week
+        last_history = []
 
         def prepare_arm(arm):
             return self._new_fold(
@@ -867,6 +871,7 @@ class Replay:
                 neutral_venues=self.neutral_venues if arm.use_neutral_venues else NeutralVenues(),
                 captured_training_only=arm.captured_training_only,
                 disabled_features=arm.disabled,
+                last_history=last_history,
             )
 
         comparison = plan.get("strict_training_weighted_absence", plan["strict_training_absence"])
diff --git a/tests/test_exam_reuses_features.py b/tests/test_exam_reuses_features.py
new file mode 100644
index 0000000..7fc3435
--- /dev/null
+++ b/tests/test_exam_reuses_features.py
@@ -0,0 +1,143 @@
+"""One week of the exam is fitted many times over. What the arms share is computed once."""
+
+from collections import Counter
+from dataclasses import replace
+from datetime import date
+
+import pytest
+
+from test_injuries_storage import injury_database as injury_database
+from test_t212_cache_order import FIRST, _folds, _worker
+from test_t212_cache_order import archive as archive
+from test_t263_transfers import write_transfers
+from zucai.predict.goal_pricing import t164_context, t164_replay
+from zucai.predict.goal_pricing.absence_replay import BASELINE
+from zucai.predict.goal_pricing.neutral_venues import NeutralVenues, _Edition
+from zucai.predict.goal_pricing.replay import _json
+from zucai.predict.goal_pricing.selection import select_parameters
+from zucai.predict.goal_pricing.t157_model import _STANDINGS
+from zucai.predict.goal_pricing.t164_model import CandidateFold, Trial
+from zucai.predict.goal_pricing.t164_replay import Replay
+from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES
+from zucai.predict.goal_pricing.t182_selection_audit import Arm, comparison_plan
+from zucai.predict.goal_pricing.version_parameters import EXTRAS
+
+TRIAL = Trial(
+    "t164-b", 10, False, 3, "earned", "expected", 10, use_absence_counts=False, extras=EXTRAS
+)
+OTHER = replace(BASELINE, half_life_days=365)
+INPUTS = ("next_match", "standings", "cup_status")
+
+
+@pytest.fixture
+def library(archive):
+    write_transfers(archive.parent)
+    return archive
+
+
+@pytest.fixture
+def computed(monkeypatch):
+    """Count the training rows whose form or motivation is really computed."""
+    seen = Counter()
+    for name in ("_form_for", "_motivation"):
+        original = getattr(CandidateFold, name)
+
+        def counted(self, *args, _name=name, _original=original, **kwargs):
+            seen[_name] += 1
+            return _original(self, *args, **kwargs)
+
+        monkeypatch.setattr(CandidateFold, name, counted)
+    return seen
+
+
+def _fit(replay, parameters=BASELINE, **options):
+    context = replay._new_fold(FIRST, parameters, **options)
+    return len(context.history), _json(context.coefficients(TRIAL))
+
+
+def test_the_next_arm_of_a_week_computes_no_training_row_again(library, computed, monkeypatch):
+    replay = _worker(library)
+    rows, first = _fit(replay)
+    assert computed == dict(_form_for=rows, _motivation=rows)
+    computed.clear()
+    _, other = _fit(replay, OTHER)
+    assert not computed and other != first
+    assert other == _fit(_worker(library), OTHER)[1]
+    # A store too small for one fold is emptied before each, and saves nothing.
+    monkeypatch.setattr(t164_replay, "MAX_FEATURE_CACHE_ENTRIES", rows)
+    computed.clear()
+    assert _fit(replay, OTHER)[1] == other
+    assert computed == dict(_form_for=rows, _motivation=rows)
+
+
+@pytest.mark.parametrize("stage", [1, 2, 3])
+@pytest.mark.parametrize("name", INPUTS)
+def test_arms_without_one_input_share_the_stored_rows(library, monkeypatch, name, stage):
+    known = dict(
+        next_match=dict(days=3, kind="uefa"),
+        standings=dict.fromkeys(_STANDINGS, 0.5),
+        cup_status=dict(europe=0.5, domestic_cup=0.5),
+    )
+    unknown = dict(next_match=None, standings=None, cup_status=dict(europe=None, domestic_cup=None))
+    context, asked = dict(home=known, away=unknown), []
+    monkeypatch.setattr(CandidateFold, "_motivation", lambda *args: asked.append(args) or context)
+    replay = _worker(library)
+
+    def prepare(*disabled, stored=True):
+        fold = replay._new_fold(FIRST, BASELINE, disabled_features=disabled).fold
+        if not stored:
+            fold.feature_cache = None
+        fold.prepare_motivation(stage)
+        # Training rows look like the targets, which are asked for without that input.
+        rows = [side for row in fold.rows for side in fold._context_features(row, context, stage)]
+        assert fold._context_arrays.tolist() == rows
+        return rows
+
+    without = prepare(name)
+    asked.clear()
+    whole = prepare()
+    assert prepare(name) == without
+    assert not asked, "Whoever comes first stores them whole"
+    assert prepare(name, stored=False) == without
+    assert (without != whole) == (stage > INPUTS.index(name))
+
+
+def test_arms_of_a_week_learn_from_one_set_of_rows(library, monkeypatch):
+    parameters, base_trials = select_parameters(
+        lambda candidates: [item.half_life_days for item in candidates],
+        coordinates=FULL_BASE_COORDINATES,
+    )
+    plan = comparison_plan(parameters, TRIAL, base_trials, neutral_empty=False)
+    names = ("cup_status", "neutral_venue", "strict_training_absence", "coach_discount")
+    plan = {name: plan[name] for name in names}
+    arms = {arm.fit_key() for pair in plan.values() for arm in (pair.use, pair.without)}
+    away_from_home = _Edition("2024", date(2024, 1, 1), date(2024, 12, 31), frozenset())
+    built, original = [], t164_context.full_history
+
+    def counted(*args, **kwargs):
+        rows = original(*args, **kwargs)
+        built.append((kwargs["captured_training_only"], rows, repr(rows)))
+        return rows
+
+    def measure():
+        replay = _worker(library)
+        replay.neutral_venues = NeutralVenues({"英超": (away_from_home,)})
+        chosen = Arm(parameters, TRIAL)
+        weeks = _folds(replay)[:2]
+        return [_json(replay._selection_data_week(week, plan, chosen)) for week in weeks]
+
+    monkeypatch.setattr(t164_context, "full_history", counted)
+    shared = measure()
+    # The chosen rows, those without the neutral list, pregame rosters only, the chosen again.
+    assert [captured_only for captured_only, _, _ in built] == [False, False, True, False] * 2
+    assert all(repr(rows) == before for _, rows, before in built), "A fold only reads them"
+
+    new_fold = Replay._new_fold
+    monkeypatch.setattr(
+        Replay,
+        "_new_fold",
+        lambda self, *args, last_history, **options: new_fold(self, *args, **options),
+    )
+    built.clear()
+    assert measure() == shared
+    assert len(built) == 2 * len(arms) == 10
````
