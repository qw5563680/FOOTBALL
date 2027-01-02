# T301 大考省内存：抽查单独成一段，学习那一步少拷几份大表

## 来源

- 大考每台机器整机内存不许过 14 GB（`docs/tasks/T245-replay-shards.md` 第 270、277 行）。核对窗口在整库上量过：留出一周 9.6 GB，连抽查 11.9 GB（[#644 的评论 8274213982](https://github.com/qw5563680/FOOTBALL/pull/644#issuecomment-8274213982)）；选参明细两周 11.3 GB（评论 8287977581）。这几个数是它量的，Claude 没重量。
- T197-2 第五步以后技术数据的行数大约翻一倍（`docs/tasks/T197-2-domestic-leagues-backfill.md` 第 32 行）。审查窗口推下来还要多 4 到 7 GB，**这是推的，没量**；真到那一步，14 GB 不够。
- 审查窗口 01-02 量了哪里占得多，写了参考改法和测试（[#228 的评论 8294686994](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8294686994)，整份在附一）。下面的做法、量出来的数都是它的；Claude 核了指纹、装得上装不上、和别的 PR 撞不撞，在副本上跑了有关的测试（见「试过的」）。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它管的是「大考跑得完」：内存超了，那一台机器就停，大考出不来。这一张先省一截；老比赛补完以后多半还得接着省（见「以后要补」）。

每天的预测一个数不变，大考的成绩一个数不变；不问接口，不花钱，不碰 `data/`，不改表，不改工作流文件。

## 大白话

1. 大考「留出」那一段，每算完一周，要紧接着「抽查」：从这一周里抽几场，把截点以后的数据藏起来、把赛果改掉，各重算一遍，看结果变不变（变了就是偷看了以后的数据）。重算要另建两套完整的模型。
2. **现在抽查是夹在每一周中间做的**：这一周用过的东西还占着内存，重算的两套又压上来，最高的那一下就在这里。
3. 改成：**这一份的几周先都算完、存好，再单独做抽查**。抽查开始前把用过的缓存倒掉，把空出来的内存真的还给系统（光倒不还，系统那边看着还是占着）。抽查拿存下来的逐场结果对照。
4. **学习那一步**（每一周、每个候选都要走，每天的新模型也走）：现在先把三张表横着拼成一张整表，再从里面挑行，挑完又除一遍，前后留着好几份整张的大表。改成只取自己要的行，就地除，少留几份。
5. 抽查的规矩、抽哪几场、种子，一个字不动。算法一个字不动，只动「什么时候做、内存怎么用」。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T301-exam-memory`，一个 PR，标题 `【AI交接】T301: 大考省内存：抽查单独成一段，学习那一步少拷几份表`。
- **今天的主干上就能开工，不用等别的 PR。**
- 审查：DeepSeek；合并前核对：核对窗口（整库；能和 #679 的整库活拼一回）。能整个退回。
- 要改的文件 7 个（加 215 减 38）：`src/zucai/predict/goal_pricing/t164_replay.py`、`t164_model.py`、`t157_model.py`、`t164_players.py`，新测试 `tests/test_fit_without_copies.py`，老测试 `tests/test_t245_full_replay.py`，`docs/ARCHITECTURE.md`。参考改法在附一，可以直接用；和附一不一样的地方在 PR 里写明为什么。
- **这一张动到了每天的新模型也走的那一步（学习）**。核对窗口要对着同一个头写「每天的预测没变」才能照「审完能合」走；没比过的不算。
- 合并以后跟一班 `operation=predict` 确认、一次 `t164-pre` 试算，能和挨着合的共用。
- **要排在最后那次大考以前装上。大考的试跑和真跑中间别合。**

## 现状（主干 `5aeaafa7a557bcec1aec7a07d0eba144df3d6be7`）

1. `t164_replay.py` 第 1004 行 `_holdout_week`：一周算完以后，第 1085–1091 行一带，抽到了场次就当场调 `_verify_fold`（第 920 行）重建两套模型。调之前只删了这一周的 `context`、做了一次 `gc.collect()`；三份缓存（`component_cache`、`feature_cache`、`legacy_feature_cache`）和球员那边备好的每场数据都还在。
2. `gc.collect()` 只把东西还给 Python 自己，不还给系统（glibc 不会自己还）。审查窗口在小库上量的：只倒不还，重算那一步 5,086 → 4,758 MB。
3. `t164_model.py` 第 763–790 行一带：`np.column_stack` 先拼出一张整表 `features`，再 `features[pick]` 挑行（又一份），`_fit_correction` 里 `features / scales` 再来一份。
4. `t157_model.py` 第 244 行 `_fit_correction`：`np.average(features**2, ...)` 先造一张和整表一样大的平方表。
5. 审查窗口量到的（**五个赛事的小库**，技术数据 83.5 万行；2026-10-04 那一周，抽查两场；程序自己占的，MB；Claude 没重量）：

| | 现在 | 改完 |
| --- | --- | --- |
| 算那一周，最高 | 4,313 | 3,871 |
| 抽查以前，还占着 | 3,534 | 2,593 |
| 抽查重算，最高（两折） | 5,086、4,836 | 4,103、4,006 |

   「抽查重算」改完那一格，是只改了抽查那一处时量的；两处都改的那一遍没量完（它的机器中途重启了），照理只会更低。**整库上省多少没量**，归验收乙。

## 范围

1. **抽查单独成一段**（`t164_replay.py`）：
   - `_holdout_week` 不再抽查，只算这一周、交回逐场结果。
   - 新的一段 `_audit_week`，名字「抽查」，排在「留出」后面。这一份的各周都算完、存好才开始；只给抽到了场次的周建活。
   - 抽查拿的是存下来的逐场结果里、抽到的那几场。抽哪几场、最多 200 场、种子 164、先在全部场次里抽再分到各份，都不动。
   - 分成几份跑的、一份跑完的，两条路都这样改。断了续跑，能从抽查那一段接着跑；收尾多读「抽查」这一段的周文件。
2. **抽查开始前腾内存**：三份缓存倒空；球员那边备好的每场数据放掉（`t164_players.py` 新加 `release_matches`）；做一次回收，再把空出来的内存还给系统（Linux 上调 `malloc_trim`，别的系统不调、不报错）。两套重算中间那一次回收也换成这个。
3. **对照的时候两边照同一个样子整理**：结果存成文件再读回来，数字当钥匙的会变成文字（近况窗口 6、10、15、20），次序也会不同。两边都先照存下来的样子整理再比，不许因此报「对不上」，也不许因此把真对不上的放过去。
4. **学习那一步少拷表**：
   - `t164_model.py`：三张表不先拼整张，按国内、国际各取自己的行拼（`_rows_of`）；算训练场次的进球率时再取一回。
   - `t157_model.py`：`_fit_correction` 加一个可以不传的参数 `spent`，调用的人说「这张表我不要了」才就地除；不传就和现在一样另起一份。算各列平方的平均时几列一批地算（`_mean_squares`），**得数要和整张一起算逐位相同**（一列一列算次序会变、得数会差最后一位，所以不许一列一列算）。老一层和新模型两处调用都传 `spent`，它们给的表都是挑行时新拷出来的。
   - 学习出来的每一个数、每一场的预测，逐字节不变。
5. `docs/ARCHITECTURE.md` 讲大考「按周计算」「严格收尾」那两段，照附一改三处。
6. 测试：新的一份 `tests/test_fit_without_copies.py`（4 条）；`tests/test_t245_full_replay.py` 改三条老测试（加 42 减 8）。老测试为什么要改，在 PR 里逐条写明。

## 不做

- 不动算法：拟合、打分、挑哪一组，一个字不改；每一场的预测、大考的得分逐字节不变。
- 不动抽查的规矩：抽哪几场、抽多少、种子、怎么算对不上。
- 不动每天的预测、正式模型、日报；不改大考怎么判分、接力怎么交棒、分几台机器。
- 不改 14 GB 这条线；不换机器，不加机器；不改工作流文件。
- 不把中间结果另存到盘上换内存。
- 不碰赔率；**不看这一张改前改后在选参、留出、全新三段比赛上准不准**，只比字节、只量内存和用时。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：附一贴在主干 `5aeaafa7a557bcec1aec7a07d0eba144df3d6be7` 上，树是 `313445af85aa7e05d8f30e2ea3a8ab87bd7a0d42`。Claude 拿这棵树和开着的九个 PR 逐个试合：#642、#647、#654、#668、#672、#675、#676、#678、#679，都不撞（审查窗口也试过，一样）。其中 #679（T294）、#647（T279-2）、#676（T263-4）也改 `t164_replay.py`，#676 也改 `t164_model.py`，改的不是同一处。**哪一张先进主干以后，这一张交审前把主干合进来，再跑一遍有关的测试。**
2. **数是不是同一种数法**：「现状」那张表是程序自己占的内存（小库）；大考的那条线、核对窗口的回执量的是整机最高。两种不能直接比，PR 和核对里写明是哪一种。「逐字节一样」比的是大考自己存下来的逐场结果文件和每天那条路的预测文件，不另造指纹。
3. **实现者拿不拿得到同一份数据**：测试只用 `data/fixtures/` 和测试里自己拼的小库，不联网。整库那一遍（验收乙）归核对窗口。

## 验收标准

### 甲、交审以前（Codex）

1. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。
2. 新测试先在没改的主干上跑一遍（只放测试、不放程序），把输出贴出来：应当是不过的。
3. 把改法逐处改坏，至少十处，每一处写明是哪条测试抓住的：抽查还夹在每周中间做；缓存没倒；球员那边没放；没还给系统；两边不照同一个样子整理；抽到的场次取错；没抽到的周也建了活；`spent` 没传却就地除了；平方一列一列算；挑行挑错。审查窗口改坏十一处抓住十处；没抓住的是「老一层调用时不传 `spent`」，数不变、只多占内存，可以不抓，PR 里写明就行。
4. 老测试改了哪三条，逐条写明为什么。
5. PR 里贴（写明是哪一份库、哪一周、机器几核）：
   - 手上那份库，留出一周连抽查，改前改后：逐场结果文件逐字节一样；抽查对不上的 0 场；内存三格（算那一周最高、抽查以前还占着、抽查重算最高），写明是程序自己占的还是整机的。
   - 每天那条路，`t148-v1`、`t164-pre` 当天那一批，改前改后逐字节一样。

### 乙、合并以前（核对窗口，断网，整库；能和 #679 的整库活拼一回）

1. 整库上照「只算这几周」跑留出连抽查 2 周（含最重的 08-31 那一周），改前改后各一遍：逐场结果逐字节一样；抽查对不上的 0 场；整机内存最高各是多少（改完应当更低，不过 14 GB）。没低下来，写明卡在哪一步。**再跑一遍选参明细 2 周**，改前改后只比字节、只量内存（它整库量过 11.3 GB，离线也近；学习那一步的改法它也走，省多少没人量过）。
2. **每天那条路**：`t148-v1`、`t164-pre` 当天那一批，改前改后逐字节一样。这一条过了才能写「每天的预测没变」。
3. 体检 `python -m zucai.predict.goal_pricing.health_check` 改前改后对比：差异 0 项。
4. 抽查那一段跑到一半停掉再续跑：接着抽查，结果和不停的一样。分成几份跑的那条路也走一遍。
5. 只报跑没跑通、字节一样不一样、内存、用时，不报成绩。

### 丙、合并以后（Claude 收）

- 确认班成功；正式模型的版本、参数指纹不变，和上一班同场比没有因为这张单变的。
- 试算 `t164-pre` 和核对窗口合并前算的一样。回执。

### 丁、大考

- 试跑里看每台机器的小回执：留出那一段整机内存最高多少，和装上以前量的对着写，照实报省了多少。

## 以后要补（同时记在任务表 #228 的埋点）

- T197-2 第五步补完（技术数据翻一倍上下）以后，请核对窗口在整库上把留出连抽查、选参明细各量一回内存；审查窗口推的是还要多 4 到 7 GB，没量。不够就接着省。
- 挑设置那几轮再快一截（审查窗口手上的另一份改法），要等 #679、#672 进主干，另出单。

## 试过的

- 审查窗口（断网，副本）：「现状」第 2、5 条的数；主干 `5aeaafa7a557bcec1aec7a07d0eba144df3d6be7` 上碰到这几个程序的 58 份测试 1,043 条全过；`ruff` 两样都过；学习那一步改坏 11 处抓住 10 处（没抓住的那一处见验收甲第 3 条）。**没做的**：整套测试没跑完；整库改前改后没跑；每天那条路改前改后没比。这三样都写进验收了。
- Claude（01-02 08:40 前后，副本，断网）：附一 518 行，SHA-256 对得上；贴在主干 `5aeaafa7a557bcec1aec7a07d0eba144df3d6be7` 上，树是 `313445af85aa7e05d8f30e2ea3a8ab87bd7a0d42`，和审查窗口写的一样；和九个开着的 PR 试合都不撞；`ruff check src tests examples`、`ruff format --check src tests` 过；`tests/test_fit_without_copies.py`、`tests/test_t245_full_replay.py`、`tests/test_exam_reuses_features.py`、`tests/test_t157_model.py` 四份 48 条全过。没有在整库上跑，没有量内存，没有跑整套测试，没有试着改坏。

## 附一 参考改法（审查窗口写的；7 个文件，加 215 减 38；518 行，SHA-256 `2807397691088197cbaa0bcf45ac727b1a7914040f42a3166399a6668c01b1a5`，含末尾换行；贴在主干 `5aeaafa7a557bcec1aec7a07d0eba144df3d6be7` 上）

```diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 52217a0bde..a3ae6e228f 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -3899,11 +3899,12 @@ T112 的接口附件按项目赛事和供应商赛季查覆盖目录，并以实
 3. **按周计算。** 分片先对整库包逐文件校验。所有跑法还要按技术清单逐一核对伤停凭证。
    分片核对冻结选择后只跑本份，不重新选参、验力度或出报告。选参明细按周分。四项球队统计各自
    先做完本项的周才换下一项，缓存只留当前一套。尚无可用统计、原算法直接沿用主候选的周不另算。
-   留出和全新窗口仍按原种子 164 在全部场次抽最多 200 场，再取分到本份的周。旧模型对照用完即放，
-   截断和改赛果两份抽查各自从空缓存开始，先释放一份再建立下一份。
+   留出和全新窗口仍按原种子 164 在全部场次抽最多 200 场，再取分到本份的周。旧模型对照用完即放。
+   抽查单独成一段，本份各周都算完、存好才开始：先倒掉留出用过的缓存，空出来的内存还给系统，再拿存下的逐场结果对照。
+   截断和改赛果两份各自从空缓存开始，先释放一份再建立下一份。
 4. **严格收尾。** 收齐各份及其重跑结果，同一周重复交回的文件必须逐字节相同。各机的 `input.json`
    和选择指纹必须相同。回执的场数、伤停人数已知的队次和球员行数也必须相同，三样都在回放截止时刻
-   按可见资料统计。基准、候选、选参明细、去掉一样、留出五段只读周文件。
+   按可见资料统计。基准、候选、选参明细、去掉一样、留出、抽查六段只读周文件。
    用已存得分重选并核对参数、候选、主候选和得分，保留原机锁定的月初拟合数和三份文件原字节。
    重新验力度、定系数、把四列贴回逐场文件、汇总并出报告。各机的 CPU、包版本、两项指令集设置、
    每周用时、内存和盘记录在续跑目录的 `receipts/`，中途接力的回执由锁定选择的最后一棒补上选择指纹。
diff --git a/src/zucai/predict/goal_pricing/t157_model.py b/src/zucai/predict/goal_pricing/t157_model.py
index 4f7e9efda8..9b93456de0 100644
--- a/src/zucai/predict/goal_pricing/t157_model.py
+++ b/src/zucai/predict/goal_pricing/t157_model.py
@@ -3,6 +3,7 @@
 import hashlib
 from bisect import bisect_left
 from dataclasses import dataclass
+from itertools import pairwise
 
 import numpy as np
 from scipy.optimize import minimize
@@ -241,6 +242,18 @@ def _minimize_to_rest(objective, bounds):
     return result
 
 
+def _mean_squares(features, weights, width=8):
+    """A few columns at a time. One alone would be added up in another order, so none is."""
+    columns = features.shape[1]
+    edges = [*range(0, max(columns - 1, 1), width), columns]
+    return np.concatenate(
+        [
+            np.average(features[:, left:right] ** 2, axis=0, weights=weights)
+            for left, right in pairwise(edges)
+        ]
+    )
+
+
 def _fit_correction(
     features,
     truth,
@@ -255,12 +268,16 @@ def _fit_correction(
     form_columns=_FORM_COLUMNS,
     regularization=1,
     positive_tail=0,
+    spent=False,
 ):
-    """Constrain A's full-window reference on the original feature scale."""
+    """Constrain A's full-window reference on the original feature scale.
+
+    spent: the caller needs these features no more, so their own memory takes the scaled ones.
+    """
     old_weight = weights / weights.sum()
-    scales = np.sqrt(np.average(features**2, axis=0, weights=old_weight))
+    scales = np.sqrt(_mean_squares(features, old_weight))
     scales[scales < 1e-6] = 1.0
-    scaled = features / scales
+    scaled = np.divide(features, scales, out=features if spent else None)
     ratio_scale = 1 / scales[:ratio_columns]
     ratios = scaled.shape[1]
     # The last coordinates are intercept, reference multiplier and shortage slope.
@@ -542,6 +559,7 @@ class CandidateFold:
                     shortages[pick],
                     variant=trial.variant,
                     league=domestic,
+                    spent=True,  # Picked rows are a copy.
                 )
                 for domestic, pick in ((True, league), (False, ~league))
                 if pick.any()
diff --git a/src/zucai/predict/goal_pricing/t164_model.py b/src/zucai/predict/goal_pricing/t164_model.py
index 45005dbd01..2abfa3ac2e 100644
--- a/src/zucai/predict/goal_pricing/t164_model.py
+++ b/src/zucai/predict/goal_pricing/t164_model.py
@@ -222,6 +222,17 @@ def _form_columns(values, families):
     return np.column_stack((*ratios, *counts, *unknown))
 
 
+def _rows_of(parts, pick):
+    """The picked rows of every part side by side, without all rows side by side before."""
+    rows = np.flatnonzero(pick)
+    table = np.empty((len(rows), sum(part.shape[1] for part in parts)))
+    left = 0
+    for part in parts:
+        table[:, left : left + part.shape[1]] = part[rows]
+        left += part.shape[1]
+    return table
+
+
 def _personnel_columns(mode, counts, evidence, *, use_absences):
     def known(value):
         return 0.0 if value is None or not np.isfinite(value) else float(value)
@@ -763,12 +774,10 @@ class CandidateFold(FormCandidateFold):
         trial = replace(trial, widen=True, draws=False)
         if trial not in self._fit:
             form, shortages, league, references = self._training_form(trial)
-            features = np.column_stack(
-                (
-                    form,
-                    self._training_context(trial.motivation, references),
-                    self._training_personnel(trial),
-                )
+            parts = (
+                form,
+                self._training_context(trial.motivation, references),
+                self._training_personnel(trial),
             )
             base, strength, offset, weights, truth = self._training_baseline()
             if trial.variant == "t164-a":
@@ -783,7 +792,7 @@ class CandidateFold(FormCandidateFold):
             for domestic, pick in ((True, league), (False, ~league)):
                 if not pick.any():
                     continue
-                design, start = features[pick], offset[pick]
+                design, start = _rows_of(parts, pick), offset[pick]
                 if borrows := bool(taught) and not domestic:
                     lent = fitted[True].slopes[taught] if fitted else np.zeros(len(taught))
                     start = start + design[:, taught] @ lent
@@ -800,6 +809,7 @@ class CandidateFold(FormCandidateFold):
                     ratio_columns=ratio_count,
                     form_columns=2 * ratio_count,
                     positive_tail=len(positive_personnel),
+                    spent=True,
                 )
                 if borrows:
                     part.slopes[taught] = lent
@@ -807,7 +817,8 @@ class CandidateFold(FormCandidateFold):
             rates = offset.copy()
             for domestic, part in fitted.items():
                 pick = league == domestic
-                rates[pick] += part.changes(features[pick], strength[pick], shortages[pick])
+                design = _rows_of(parts, pick)
+                rates[pick] += part.changes(design, strength[pick], shortages[pick])
             self._training_rates[trial] = np.clip(rates, -40, 35).reshape(-1, 2)
         return self._fit[trial]
 
diff --git a/src/zucai/predict/goal_pricing/t164_players.py b/src/zucai/predict/goal_pricing/t164_players.py
index ce7dd84a26..7c40af3661 100644
--- a/src/zucai/predict/goal_pricing/t164_players.py
+++ b/src/zucai/predict/goal_pricing/t164_players.py
@@ -1066,6 +1066,11 @@ class PlayerHistory:
             self._match_cache[key] = self._prepare_match(members, kickoff, at)
         return self._match_cache[key]
 
+    def release_matches(self):
+        """Let go of every prepared match. A later fold prepares what it needs again."""
+        self._revision_clocks.clear()
+        self._match_cache.clear()
+
     def _prepare_match(self, members, kickoff, at):
         census = _blank_census()
         appearances = self._match_appearances(members, kickoff, at, counts=census)
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 34f120aaa9..6d5c62c600 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -1,6 +1,7 @@
 """Freeze T164 selection and replay both variants without writing the formal model."""
 
 import argparse
+import ctypes
 import gc
 import hashlib
 import json
@@ -12,7 +13,7 @@ import shutil
 import subprocess
 import sys
 from concurrent.futures import ProcessPoolExecutor
-from contextlib import nullcontext
+from contextlib import nullcontext, suppress
 from dataclasses import asdict, is_dataclass, replace
 from importlib.metadata import version as package_version
 from itertools import repeat
@@ -139,12 +140,38 @@ def _job_key(value):
     return value
 
 
+def _give_memory_back():
+    """Collect what nobody uses any more and return it to the system, which glibc does not."""
+    gc.collect()
+    if sys.platform == "linux":
+        with suppress(AttributeError):
+            ctypes.CDLL(None).malloc_trim(0)
+
+
+def _as_saved(value):
+    """Exact bytes, with every key as text and in the order that a week's file gives back."""
+    return _json(json.loads(_json(value)))
+
+
+def _spot_checks(job, rows, names):
+    """The sampled matches of one finished week, with what they were given there."""
+    cutoff, batch, sample = job
+    if not sample:
+        return []
+    given = {
+        name: [row["predictions"][name] if i in sample else None for i, row in enumerate(rows)]
+        for name in names
+    }
+    return [(cutoff, batch, sample, given)]
+
+
 STAGES = {
     "_base_week": "基准",
     "_candidate_week": "候选",
     "_selection_data_week": "选参明细",
     "_ablation_week": "去掉一样",
     "_holdout_week": "留出",
+    "_audit_week": "抽查",
 }
 LOCK_FILES = ("selection.json", "t164-base.json", "selection.sha256")
 
@@ -931,7 +958,7 @@ class Replay:
             for name, trial in variants.items():
                 rebuilt = context.fold.predict(trial, targets)
                 for index, row in zip(sample, rebuilt, strict=True):
-                    if _json(view(row)) != _json(view(observed[name][index])):
+                    if _as_saved(view(row)) != _as_saved(view(observed[name][index])):
                         audit[mismatches].append([batch[index]["match_id"], name])
 
         # Each copy carries a whole fold with its own monthly fits. Two at once do not fit.
@@ -943,7 +970,7 @@ class Replay:
             schedule=self.schedule.truncated(cutoff),
             players=self._player_history().truncated(cutoff, **visibility),
         )
-        gc.collect()
+        _give_memory_back()
         rebuild(
             [dict(row, **dict.fromkeys(ACTUAL_FIELDS, 7)) for row in subset],
             _inputs,
@@ -1002,7 +1029,7 @@ class Replay:
         return masked.fold.probabilities(trial, masked.targets(batch))
 
     def _holdout_week(self, week, parameters, variants, primary):
-        cutoff, batch, checked = week
+        cutoff, batch, _ = week
         predictions = self._former_predictions(cutoff, batch, parameters)
         self._keep_caches(())
         context = self._new_fold(cutoff, parameters)
@@ -1062,9 +1089,6 @@ class Replay:
             receipt["expected_lineup_models"] = context.personnel.receipts(trial.extras)
         same_team_inputs = _same_team_ablation(self.corpus.first_team_technical_utc, cutoff, trial)
         audit = dict(
-            sample=[],
-            truncation_mismatches=[],
-            outcome_mismatches=[],
             used_after_cutoff=future_rows_used(context.history, cutoff)
             + self._target_future_use(targets, cutoff)
             + _actual_roster_future_use(
@@ -1084,11 +1108,6 @@ class Replay:
                 cutoff,
                 receipts=identities,
             )
-        if checked:
-            # The spot checks rebuild two whole folds of their own. Let go of this one first.
-            del context
-            gc.collect()
-            self._verify_fold(cutoff, batch, parameters, variants, predictions, checked, audit)
         evidence = []
         for index, fixture in enumerate(batch):
             row = {name: items[index] for name, items in predictions.items()}
@@ -1115,6 +1134,20 @@ class Replay:
                 evidence[-1]["identity_receipt"] = identities[index]
         return evidence, coefficients, audit
 
+    def _audit_week(self, week, parameters, variants, primary):
+        """Rebuild two whole folds of their own for the sampled matches of one week."""
+        cutoff, batch, sample, given = week
+        # They share nothing with the folds they check, so nothing of those has to stay.
+        for cache in (self.component_cache, self.feature_cache, self.legacy_feature_cache):
+            cache.clear()
+        self._player_history().release_matches()
+        _give_memory_back()
+        audit = dict(
+            sample=[], truncation_mismatches=[], outcome_mismatches=[], used_after_cutoff=0
+        )
+        self._verify_fold(cutoff, batch, parameters, variants, given, sample, audit)
+        return audit
+
     @staticmethod
     def _audit_jobs(folds):
         fixtures = [row for _, batch in folds for row in batch]
@@ -1150,7 +1183,13 @@ class Replay:
                 return [[cutoff.isoformat() for cutoff, _ in group] for group in (earlier, folds)]
             if phase == "holdout":
                 jobs = _slice(self._audit_jobs(folds), *window)
-                result = self._weeks("_holdout_week", jobs, parameters, variants, primary)
+                weeks = self._weeks("_holdout_week", jobs, parameters, variants, primary)
+                checks = [
+                    check
+                    for job, (rows, *_) in zip(jobs, weeks, strict=True)
+                    for check in _spot_checks(job, rows, variants)
+                ]
+                result = self._weeks("_audit_week", checks, parameters, variants, primary)
             else:
                 weeks = self._ablation_folds(_slice(folds, *window), trial)
                 result = self._weeks("_ablation_week", weeks, parameters, trial, feature)
@@ -1193,7 +1232,9 @@ class Replay:
                 }
                 result = self._weeks("_holdout_week", jobs, parameters, variants, primary)
                 offset = 0
-                for (cutoff, _, _), (rows, terms, week_audit) in zip(jobs, result, strict=True):
+                checks = []
+                for job, (rows, terms, week_audit) in zip(jobs, result, strict=True):
+                    cutoff = job[0]
                     blind = comparisons.blind(cutoff)
                     for index, row in enumerate(rows):
                         key = row["match_id"]
@@ -1211,8 +1252,7 @@ class Replay:
                             )
                         )
                     coefficients.writelines(_json(row) for row in terms)
-                    for key in ("sample", "truncation_mismatches", "outcome_mismatches"):
-                        audit[key].extend(week_audit[key])
+                    checks.extend(_spot_checks(job, rows, variants))
                     audit["used_after_cutoff"] += week_audit["used_after_cutoff"]
                     if "target_evidence" in week_audit:
                         totals = audit.setdefault("target_evidence", {})
@@ -1222,6 +1262,10 @@ class Replay:
                         audit["team_ablation_reused_cutoffs_utc"].append(cutoff.isoformat())
                     offset += len(rows)
                     LOG.info("T164 对比累计 %d/%d 场", offset, len(fixtures))
+                for found in self._weeks("_audit_week", checks, parameters, variants, primary):
+                    audit["used_after_cutoff"] += found["used_after_cutoff"]
+                    for key in ("sample", "truncation_mismatches", "outcome_mismatches"):
+                        audit[key].extend(found[key])
         finally:
             engine.dispose()
         audit.update(
diff --git a/tests/test_fit_without_copies.py b/tests/test_fit_without_copies.py
new file mode 100644
index 0000000000..c8b7809fbd
--- /dev/null
+++ b/tests/test_fit_without_copies.py
@@ -0,0 +1,64 @@
+"""The fit takes over the features it is given instead of copying them. Not one bit may move."""
+
+from dataclasses import astuple, replace
+
+import numpy as np
+import pytest
+
+from test_injuries_storage import injury_database as injury_database
+from test_t212_cache_order import BASELINE, FIRST, TRIALS, _worker
+from test_t212_cache_order import archive as archive
+from zucai.predict.goal_pricing.t157_model import _fit_correction, _mean_squares
+from zucai.predict.goal_pricing.t164_model import _rows_of
+
+
+def _table(columns, rows=3000):
+    rng = np.random.default_rng(columns)
+    return rng.normal(size=(rows, columns)) * rng.uniform(0, 3, columns), rng
+
+
+@pytest.mark.parametrize("columns", [1, 2, 7, 8, 9, 16, 17, 30])
+def test_squares_add_up_like_those_of_the_whole_table(columns):
+    table, rng = _table(columns)
+    weights = rng.random(len(table))
+    whole = np.average(table**2, axis=0, weights=weights)
+    assert _mean_squares(table, weights).tobytes() == whole.tobytes()
+
+
+def test_the_picked_rows_of_all_parts_stand_side_by_side():
+    parts, pick = [_table(columns, 50)[0] for columns in (3, 1, 4)], np.arange(50) % 3 == 1
+    assert _rows_of(parts, pick).tobytes() == np.column_stack(parts)[pick].tobytes()
+
+
+def test_only_spent_features_lend_their_memory_and_the_fit_is_the_same():
+    table, rng = _table(12)
+    rows = len(table)
+    others = (
+        rng.poisson(1.4, rows).astype(float),
+        rng.random(rows),
+        rng.normal(0.3, 0.2, rows),
+        rng.normal(size=rows),
+        rng.random(rows),
+    )
+    layout = dict(variant="t157-a", league=True, ratio_columns=4, form_columns=8, positive_tail=2)
+    given = table.copy()
+    kept = _fit_correction(table, *others, **layout)
+    assert table.tobytes() == given.tobytes()
+    spent = _fit_correction(table, *others, **layout, spent=True)
+    assert table.tobytes() != given.tobytes()
+    for found, expected in zip(astuple(spent), astuple(kept), strict=True):
+        assert np.asarray(found).tobytes() == np.asarray(expected).tobytes()
+
+
+def test_the_draws_learn_from_rates_of_the_features_as_they_were(archive):
+    fold = _worker(archive)._new_fold(FIRST, BASELINE).fold
+    trial = replace(TRIALS[0], widen=True, draws=False)
+    fitted = fold.fit(trial)
+    form, shortages, leagues, references = fold._training_form(trial)
+    context = fold._training_context(trial.motivation, references)
+    features = np.column_stack((form, context, fold._training_personnel(trial)))
+    _, strength, rates, *_ = fold._training_baseline()
+    for domestic, part in fitted.items():
+        changes = part.changes(features, strength, shortages)
+        rates = rates + np.where(leagues == domestic, changes, 0.0)
+    assert np.any(features) and np.allclose(fold._training_rates[trial].ravel(), rates, atol=1e-12)
diff --git a/tests/test_t245_full_replay.py b/tests/test_t245_full_replay.py
index c8de2f1946..a89c7090ea 100644
--- a/tests/test_t245_full_replay.py
+++ b/tests/test_t245_full_replay.py
@@ -215,15 +215,24 @@ def test_checkpoint_keeps_the_values_of_an_uninterrupted_replay(inputs, tmp_path
                 assert _rows(out / name) == _rows(whole / name)
             else:
                 assert (out / name).read_bytes() == (whole / name).read_bytes(), name
+    # The spot checks read a finished week from its file, where number keys have become text.
+    audits = [
+        json.loads((out / "manifest.json").read_bytes())["audit"] for out in (whole, fresh, resumed)
+    ]
+    assert audits[0] == audits[1] == audits[2] and audits[0]["checked"]
+    assert not audits[0]["truncation_mismatches"] + audits[0]["outcome_mismatches"]
 
 
 def test_comparison_holds_one_set_of_fits_and_one_copy_at_a_time(inputs, monkeypatch):
+    from types import SimpleNamespace
+
     prepare, compare = t164_replay.Replay._new_fold, t164_replay.Replay.compare
-    folds, alive, held, copies = [], [], [], []
+    folds, alive, held, copies, left, trims = [], [], [], [], [], []
+    system = SimpleNamespace(malloc_trim=trims.append)
 
     def comparing(self, *arguments):
         # Selection is over. Only the folds and fits of the comparison count below.
-        folds.clear(), alive.clear(), held.clear(), copies.clear()
+        folds.clear(), alive.clear(), held.clear(), copies.clear(), left.clear()
         return compare(self, *arguments)
 
     def former(*arguments, build=t164_replay.T157Fold, **options):
@@ -236,17 +245,24 @@ def test_comparison_holds_one_set_of_fits_and_one_copy_at_a_time(inputs, monkeyp
             results = options["corpus"]._results
             later = results.loc[results.kickoff_utc >= cutoff, "home_goals"]
             copies.append((dict(options["cache"]), sorted(set(later))))
+            stores = [self.component_cache, self.feature_cache, self.legacy_feature_cache]
+            if "players" in options:  # The other copy reads, and fills, the shared history.
+                history = self._player_history()
+                stores += [history._match_cache, history._revision_clocks]
+            left.append((len(held), sum(map(len, stores))))
         fold = prepare(self, cutoff, parameters, **options)
         folds.append(ref(fold.technical))
         alive.append(sum(item() is not None for item in folds))
-        held.append(
-            {key[2] for cache in (self.component_cache, self.feature_cache) for key in cache}
-        )
+        if "corpus" not in options:
+            held.append(
+                {key[2] for cache in (self.component_cache, self.feature_cache) for key in cache}
+            )
         return fold
 
     monkeypatch.setattr(t164_replay.Replay, "compare", comparing)
     monkeypatch.setattr(t164_replay.Replay, "_new_fold", counted)
     monkeypatch.setattr(t164_replay, "T157Fold", former)
+    monkeypatch.setattr(t164_replay, "ctypes", SimpleNamespace(CDLL=lambda _: system))
     # The recent form of a fold is a reference cycle through its own lru_cache.
     # Only a collection that the program asks for may free it here.
     gc.disable()
@@ -262,6 +278,10 @@ def test_comparison_holds_one_set_of_fits_and_one_copy_at_a_time(inputs, monkeyp
     assert order == [(name,) for name in t164_replay.TEAM_ABLATIONS for _ in range(2)]
     # Both copies start from nothing remembered: one without later scores, one with wrong ones.
     assert copies == [({}, []), ({}, [7])] * 2
+    # They wait for the last week, and by then the folds they check have left nothing behind.
+    assert left == [(len(held), 0)] * 4
+    # What they held goes back to the system before the first copy and before the second.
+    assert trims == ([0] * 4 if sys.platform == "linux" else [])
 
 
 def test_each_ablation_equals_a_fold_prepared_on_its_own(inputs, monkeypatch):
@@ -560,14 +580,23 @@ def test_global_sample_before_slicing_and_identity_ablations(monkeypatch):
         regularization=10,
     )
     choice = dict(parameters={}, candidates={"t164-a": args}, primary="t164-a")
-    seen = []
+    seen, checks = [], []
 
     def collect(method, folds, *args):
         if method == "_ablation_week":
             assert not folds
+        elif method == "_holdout_week":
+            return [
+                ([dict(predictions={"t164-a": row["match_id"]}) for row in week], [], {})
+                for _, week, _ in folds
+            ]
         else:
-            for _, week, sample in folds:
+            # A check gets its own matches, each with what the finished week says about it.
+            checks.append(len(folds))
+            for _, week, sample, given in folds:
                 seen.extend(week[i]["match_id"] for i in sample)
+                kept = {i: item for i, item in enumerate(given["t164-a"]) if item is not None}
+                assert kept == {i: week[i]["match_id"] for i in sample}
         return ()
 
     worker._weeks = collect
@@ -575,7 +604,12 @@ def test_global_sample_before_slicing_and_identity_ablations(monkeypatch):
     for number in (1, 2, 3):
         worker.shard("holdout", choice, end, (number, 1), None)
     expected = sorted(np.random.default_rng(164).choice(240, size=200, replace=False))
-    assert seen == [rows[key]["match_id"] for key in expected]
+    assert seen == [rows[key]["match_id"] for key in expected] and checks == [1, 1, 1]
+    # Two whole folds are rebuilt only for a week with a sampled match.
+    monkeypatch.setattr(t164_replay, "AUDIT_SIZE", 1)
+    for number in (1, 2, 3):
+        worker.shard("holdout", choice, end, (number, 1), None)
+    assert sorted(checks[3:]) == [0, 0, 1]
     worker.shard("ablation", choice, end, (1, 3), "saves")
     worker.trial_weeks = [[1, 1], [2, 1]]
     assert worker.fixtures(t164_replay.HOLDOUT_START, end) == rows[80:160]
```
