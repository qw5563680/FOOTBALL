# T294 大考再快一截：挑底子那几轮备一次、分开算，底子模型一周只拟合一次

## 来源

- T290（[#659](https://github.com/qw5563680/FOOTBALL/pull/659)，在审）管的是「存着的中间结果别每回倒光」，没管挑底子那几轮。审查窗口 01-01 接着量，写了参考改法和 9 条测试（[#228 的评论 8280217039](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8280217039)，整份在附一）。下面的做法、量出来的数都是它的；Claude 核了指纹、贴得上、测试和格式检查过。
- 大考里「挑设置」那一段是一台机器一棒接一棒跑的（T245），别的段都分给十台了。这一段快一个钟头，大考就早一个钟头出来。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它让大考少干等：同样的题、同样的答案，挑底子那一段照小库上量的推，能从十二个钟头上下缩到三个钟头上下（推的，没真跑满）。大考返工一轮就要从头再来一遍，省下来的是天数。

每天的预测一个数不变，大考的成绩一个数不变；不问接口，不花钱，不碰 `data/`，不改表，不改工作流文件。

## 大白话

1. 大考开头要「挑设置」：先挑底子（十轮上下），再挑新模型的设置（十七轮上下）。每一轮都把四十九个周从头走一遍。
2. **挑底子时，每一轮换的只是拟合用的几个参数，老比赛的数组一个字都不变，可现在每一轮、每一周都重备一遍。** 改成备一次就留着，一周三十兆上下，到挑新模型设置时放掉。
3. **同一周里的几组参数现在排着队一组一组算，机器是四核，只用了一核。** 改成分给最多四个子进程一起算，按原来的顺序收结果。
4. **挑新模型设置时，各轮学的是同一批老比赛，底子模型却每一轮重新拟合。** 改成一周只拟合一次，后面各轮接着用。
5. 顺带堵一个口子：到点停这一棒的时候，现在只停主进程；有了子进程以后要连它们一起停，不然会留在机器上接着占内存。

算法一个字不动，只动「怎么省着算」。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T294-exam-base-rounds`，一个 PR，标题 `【AI交接】T294: 大考再快一截：底子那几轮备一次、分开算`。
- **开工要等 [#655](https://github.com/qw5563680/FOOTBALL/pull/655)（新模型加裁判）和 [#659](https://github.com/qw5563680/FOOTBALL/pull/659)（T290）都进了主干**：附一是贴在「主干＋这两张」上的，少一张贴不上。任务表那一行写「能」才开工。
- 审查：DeepSeek；合并前核对：核对窗口。能整个退回。
- 要改的文件：`src/zucai/predict/goal_pricing/t164_replay.py`、`t164_context.py`、`t245_restore.py`，一份新测试 `tests/test_exam_base_rounds.py`，`docs/ARCHITECTURE.md` 三句。参考改法在附一，可以直接用；和附一不一样的地方在 PR 里写明为什么。
- 合并以后跟一班 `operation=predict` 确认、一次 `t164-pre` 试算，能和挨着合的共用。
- **要排在最后那次大考以前装上。大考的试跑和真跑中间别合。**

## 现状（行号照「主干 `f2cbb7c1e6160bc3a958c056bacc085ac39d3b44` 合上 #655 的 `c96176c564780807a053f65fd285f7447f5ed957`、再合上 #659 的 `52c187f49373570086c11241213f69425c6200b9`」那棵树 `65e7b6e55a70d5ad43f5ab59486ee678388b2791`；两张真进主干以后行号可能挪，开工时再对一遍）

1. `t164_replay.py` 第 792 行 `_base_week`：每一轮、每一周都从头取老比赛、备数组（第 794–805 行），再在第 808 行的循环里一组参数一组参数地拟合、打分。备数组和参数没有关系。
2. 同一处：第 808 行是一个进程里排着队算的。接力那台机器只开一个工作进程（`workers == 1`），四个核用一个。
3. `t164_replay.py` 第 839 行 `_candidate_week`：每一轮都叫 `_new_fold`（第 717 行），里面 `t164_context.py` 第 453 行 `prepare_fold` 每回都在第 518 行把底子模型重新拟合一遍（`fit_pair`）。各轮学的行一样、参数一样，拟合出来的也一样。
4. `t245_restore.py` 第 383 行 `_monitor`：到点时第 394 行 `child.kill()` 只停它起的那一个进程。现在那个进程没有子进程，所以没出过事；范围第 2 条一加子进程，这里就会漏。
5. 审查窗口量的（它那台四核；库里技术数据只有英超、西甲、德甲、挪超、欧冠；同一份库、同一批周；**只比指纹、只量用时和内存，没看准不准**）：

   | | 现在 | 照附一改后 | 得分的指纹 |
   | --- | --- | --- | --- |
   | 挑底子四轮、六周（从 2025-09-28 起） | 824.7 秒（325.4、161.3、158.8、179.2） | 280.0 秒（191.7、25.9、24.3、38.1） | 都是 `47c85e134a71d143` |
   | 挑新模型设置四轮、三周 | 846.0 秒（381.9、123.3、176.9、163.9） | 785.9 秒（378.2、104.6、163.5、139.6） | 都是 `9825fc3502d6da6c` |

   头一轮要备数组，省得少；从第二轮起，一轮只要原来的六分之一到五分之一。头一行是在当时的主干加 T290 附一上量的，第二行是在主干加 #655、#659 上量的。老版本后三轮跑的时候旁边还有它另一个试跑，可能被拖慢了几秒。
6. 内存（同一份小库）：挑底子时主进程连子进程合起来多 0.4 GB；挑新模型设置时没多。整库上挑底子一个进程 6.7 GB（T245 量的）；分成四个子进程以后整库占多少，**没量过**，归验收乙。
7. 每天那条路不走这几处：`_base_week`、`_candidate_week`、`_monitor` 只在大考里用；`prepare_fold` 每天那条路不传新加的那个参数，照旧每回自己拟合。

体检有关的数：这一张不动算法、不动读数据，体检每一项都不该变（验收乙第 4 条）。

## 范围

1. **挑底子：每周的老比赛数组和要考的那几场备一次就留着。** 钥匙是「截点＋这一周每场比赛的编号（按顺序）」。挑新模型设置一开头就放掉，腾内存。
2. **挑底子：同一周的几组参数分给最多 4 个子进程算**（用分叉出来的子进程，直接读主进程的内存，不另拷一份），按原来的顺序收结果。只在这台机器只开一个工作进程的时候才分（`workers == 1`）；已经按周分给几个工作进程的时候不再分，免得两层叠起来。子进程里有一组拟合出了错，这一轮照旧停下来报错，不许吞掉。
3. **挑新模型设置：每周的底子模型只拟合一次**，按「截点＋整份参数」存，后面各轮接着用。`prepare_fold` 加一个可以不传的参数；不传就和现在一样。
4. **到点停这一棒时，连子进程一起停**：`_monitor` 起进程时另起一组，到点时停整组。**另请查清并在 PR 里写明**（这一条是 Claude 读附一时想到的，没试过）：这一棒不是自己到点、而是被外面取消或者机器收走的时候，另起的那一组进程会不会留下；会的话怎么收。
5. `docs/ARCHITECTURE.md` 讲接力的那一段加三句（附一里有）。
6. 新测试一份，管上面第 1–4 条（见验收甲）。

## 不做

- 不动算法：拟合、打分、挑哪一组，一个字不改；得分逐字节不变。
- 不动每天的预测、正式模型、日报；不改挑参数的办法、大考怎么判分、接力怎么交棒。
- 不碰赔率；不看这一张改前改后在选参、留出、全新三段比赛上准不准（只比指纹，只量用时和内存）。
- 不改工作流文件，不换机器，不加机器。
- 挑新模型设置每一轮每一周还要重建一遍老比赛、把存着的数重拼成学习用的大表，那是下一处能省的，要改存法，这一张不做（见「以后要补」）。
- 不为了省内存改成存到盘上；内存不够就停下来说（验收乙第 2 条）。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：附一贴在「主干＋#655＋#659」上；审查窗口说再合 #642、#644、#654、#660、#662、#663、#664 里哪一张都不撞（它试的，Claude 没重试）。**和 #647（T279-2，草稿，等 #644）撞 `t164_context.py`、`t164_replay.py` 两份，谁后合谁接，有一处接错了会算错**：#647 让挑底子的每一组自己决定学不学国际赛，`_base_week` 里一周就有了两份老比赛。这边存数组的钥匙只有「截点＋这一周的比赛」，接的时候要把「这一组不学哪些赛事」（#647 的 `left_out`）也放进钥匙里，不然两组会用到同一份数组。存底子模型的那一份是按整份参数分的，参数里本来就有那两个开关，不用动。**后合的那一张要带一条测试：同一周、两种历史，各自和单独算的一样。**
2. **数是不是同一种数法**：「指纹」用大考自己算的那一个（各轮得分的指纹），不另造；用时是墙上的钟，写明机器几核、旁边有没有别的在跑。
3. **实现者拿不拿得到同一份数据**：测试只用 `data/fixtures/` 和测试里自己拼的小库，不联网。整库那一遍（验收乙）归核对窗口。

## 验收标准

### 甲、交审以前（Codex）

1. 新测试全过，至少管住这几样：
   - 挑底子后面的轮，一周也不重备；
   - 分给 2 个、8 个子进程算，和一个进程算的逐字节一样，顺序不乱，进程数不超过 4；
   - 子进程里拟合出了错，这一轮停下来；
   - 挑新模型设置开始时，存着的数组已经放掉；
   - 挑新模型设置后面的轮，一周的底子模型也不重新拟合；参数不一样的不许混用；
   - 只开一个工作进程时才分子进程，开了两个就不分；
   - 到点停一棒以后，没有子进程留下。
2. 把改法逐处改坏，每一种都有测试抓住。审查窗口改坏十五处抓住十四处（只用一个进程、结果倒着收、进程数不封顶、钥匙里少了比赛或者少了截点、数组没存、没放掉、没打开多进程、两层都开、底子模型不按参数分、每回重算、没带上、只停主进程、不另起一组）；剩的一处（拟合不出伤停时给两份一样的）改了结果不变，不用补。
3. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。老测试一条不改；要改，逐条写明为什么。
4. PR 里贴：手上那份库挑底子四轮、挑新模型设置四轮，改前改后的用时和指纹（写明是哪一份库、哪几周、机器几核）。**指纹一字不差；挑底子四轮的用时不到原来的一半。** 范围第 4 条查到的也写上。

### 乙、合并以前（核对窗口，断网，整库）

1. 正式模型 `t148-v1`、`t164-pre` 当天那一批，改前改后逐字节一样。
2. 整库上挑底子两轮、挑新模型设置两轮（周数你定，写明）：改前改后各轮得分的指纹一样；报改前改后的用时；**主进程连子进程一起算**，报程序和整机最高占多少内存。**整机超过 14 GB 就停，告诉 Claude。**
3. 到点停一棒演练一回：停了以后机器上没有这一棒留下的进程。
4. 体检改前改后 `--compare`：逐项一样。
5. 对得上，在 PR 上写「可以合并」「每天的预测没变」。不看、不报准不准。

### 丙、合并以后（Claude 收）

- 确认班成功；正式模型的版本、参数指纹不变，和上一班同场比没有因为这张单变的。
- 试算 `t164-pre` 和核对窗口合并前算的一样。回执。

### 丁、大考

- 试跑里看日志：挑设置那一段每一棒走了几周、用了多久，和装上以前的对着写，照实报省了多少。没省下来，写明卡在哪一段。

## 以后要补（同时记在任务表 #228 的埋点）

- 挑新模型设置每一轮每一周还要重建一遍老比赛（小库上约 10 秒）、把存着的数重拼成学习用的大表再拟合（约 27 秒）。那是下一处能省的，要改存法，没写，能省多少也没量。
- T197-2 那九万多场老比赛补进来以后，每周存的数组会变大（四十九周现在约 1.4 GB，按场数推到 2.5 GB 上下，审查窗口推的）。补完以后请核对窗口在整库上再量一回内存。
- 和 #647 谁后合谁接（见「三样」第 1 条）。

## 试过的

- 审查窗口（断网，副本，四核）：「现状」第 5、6 条的用时、指纹、内存；新测试 9 条过；老测试一条没改；`ruff check`、`ruff format` 过；整套分六片跑，它写的时候前三片 5,478 条全过、后三片还在跑；改坏十五处抓住十四处。
- 换算是它推的，不是量的：真大考挑底子十轮上下，越往后越划算，整段能快四倍上下；挑新模型设置一轮一周省六秒上下，十七轮、四十九周合起来一个多钟头（小库上的数；整库拟合更慢，省得可能多些，没量过）。
- Claude（01-01 19:49，副本，断网）：附一的 SHA-256 对得上；「主干 `f2cbb7c1`＋#655＋#659」合出来的树是 `65e7b6e55a70d5ad43f5ab59486ee678388b2791`，贴上附一以后是 `22860b26b8890746a5d4074587331b944dd916dc`，和审查窗口写的一样；`ruff check`、`ruff format --check` 过；`tests/test_exam_base_rounds.py`、`tests/test_exam_reuses_features.py`、`tests/test_t245_full_replay.py`、`tests/test_t245_replay_workflow.py` 四份 60 条全过；每天那条路（`t164_daily.py` 第 259 行）和体检（`health_check.py` 第 204 行）叫 `prepare_fold` 时都不传新参数；对了「现状」里的行号。用时、内存、改坏那一遍 Claude 没重做。

## 附一 参考改法（审查窗口写的；5 个文件，加 212 减 16；357 行，SHA-256 `267f60bb1bb420cab05c0d018ab0acff2f4780fa601ee34e1037d3e5fa3e5928`，末尾留一个换行；贴在上面那棵树 `65e7b6e5…` 上）

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 1d370a9..92dab78 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -3867,6 +3867,9 @@ T112 的接口附件按项目赛事和供应商赛季查覆盖目录，并以实
    从作业第一步开始计时，检出、安装、等待次数、还原和计算都计入。到点仅保留原子写完的周文件。
    本棒有新周才接力，没有进展或程序自己报错则停。锁定选择、通过伤停力度检查、写齐
    `selection.json`、`t164-base.json`、`selection.sha256` 后跳过剩余各棒。
+   基准各轮只换拟合的参数，每周的历史数组和目标行备好一次就留着（每周约 30 MB），候选开始前放掉。
+   同一周的各组参数分给最多 4 个分叉出来的子进程算，按原顺序收结果，得分逐字节不变。
+   候选各轮学的是同一批行，每周的底子只拟合一次。到点时停的是本棒整组进程，不留下子进程。
 2. **还原一次供分片使用。** 选参完成后才重新还原、比对第一棒的回执，按实际周数列出分工。
    本机将库和同目录全部状态、审计及伤停凭证连同逐文件大小和 SHA-256 清单打入一个 zstd 压缩包。
    只有这台机器上传整库附件。冻结输入、分工表和选参续跑目录另传，方便库包过期后重跑。
diff --git a/src/zucai/predict/goal_pricing/t164_context.py b/src/zucai/predict/goal_pricing/t164_context.py
index fa2bba2..b739f66 100644
--- a/src/zucai/predict/goal_pricing/t164_context.py
+++ b/src/zucai/predict/goal_pricing/t164_context.py
@@ -467,8 +467,12 @@ def prepare_fold(
     captured_training_only=False,
     disabled_features=(),
     last_history=None,
+    base_fits=None,
 ):
-    """last_history: a list of its own for each cutoff, kept by folds that differ in more."""
+    """last_history: a list of its own for each cutoff, kept by folds that differ in more.
+
+    base_fits: the base pairs by cutoff and parameters, for folds that learn from equal rows.
+    """
     from zucai.predict.goal_pricing.t164_model import CandidateFold
     from zucai.predict.goal_pricing.t164_players import PlayerHistory
     from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory
@@ -514,10 +518,14 @@ def prepare_fold(
         personnel = PersonnelAdapter(corpus, players, technical, cache, venues)
         personnel.attach_snapshot_reader()
     earned = technical.earned_at(cutoff)
-    try:
-        without_absences, with_absences = fit_pair(history, cutoff, parameters, earned=earned)
-    except AbsenceFitError as exc:
-        without_absences, with_absences = exc.baseline, None
+    base_fits = {} if base_fits is None else base_fits
+    if (cutoff, parameters) not in base_fits:
+        try:
+            pair = fit_pair(history, cutoff, parameters, earned=earned)
+        except AbsenceFitError as exc:
+            pair = exc.baseline, None
+        base_fits[cutoff, parameters] = pair
+    without_absences, with_absences = base_fits[cutoff, parameters]
     baseline = with_absences or without_absences
     if players is None:
         if database is None:
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 34f120a..542b949 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -109,7 +109,10 @@ TECHNICAL_CLOCK = "t148-v1/conservative"
 # below one fold's own rows empties the store before every fold, which then computes them all again.
 MAX_FEATURE_CACHE_ENTRIES = 1_500_000
 SOURCE_ROOT = Path(__file__).resolve().parents[4]
+# One fit keeps one core busy and a relay machine has four.
+FIT_PROCESSES = 4
 _PROCESS_REPLAY = None
+_PROCESS_FIT = None
 
 
 def _init_worker(replay):
@@ -122,6 +125,32 @@ def _fold_job(method, arguments, week):
     return getattr(_PROCESS_REPLAY, method)(week, *arguments)
 
 
+def _init_fit(fit):
+    global _PROCESS_FIT
+    _PROCESS_FIT = fit
+    # A collection would write to, and so copy, every object shared with the parent.
+    gc.disable()
+    threadpool_limits(limits=1)
+
+
+def _fit_job(item):
+    return _PROCESS_FIT(item)
+
+
+def _spread(fit, items, processes):
+    """fit(item) for every item in order, in children that read this process's memory."""
+    processes = min(processes, len(items))
+    if processes < 2:
+        return [fit(item) for item in items]
+    with ProcessPoolExecutor(
+        max_workers=processes,
+        mp_context=get_context("fork"),
+        initializer=_init_fit,
+        initargs=(fit,),
+    ) as pool:
+        return list(pool.map(_fit_job, items))
+
+
 def _save(path, data):
     with path.open("xb") as stream:
         stream.write(_json(data))
@@ -645,7 +674,10 @@ class Replay:
         self.component_cache = {}
         self.feature_cache = {}
         self.legacy_feature_cache = {}
+        self.base_inputs = {}
+        self.base_fits = {}
         self.base_losses = {}
+        self.fit_processes = 1
         self.candidate_losses = {}
         self.executor = None
         self.checkpoint = None
@@ -789,8 +821,7 @@ class Replay:
             return (getattr(self, method)(week, *args) for week in folds)
         return self.executor.map(_fold_job, repeat(method), repeat(args), folds)
 
-    def _base_week(self, week, params):
-        cutoff, batch = week
+    def _base_arrays(self, cutoff, batch):
         if self.metric_profile == FULL_METRIC_PROFILE:
             from zucai.predict.goal_pricing.t164_context import full_history, full_targets
 
@@ -803,19 +834,27 @@ class Replay:
             inputs = prepare(rows, cutoff, earned=self._technical_history().earned_at(cutoff))
         else:
             _, targets, inputs = self._old_fold(cutoff, batch)
+        return targets, inputs
+
+    def _base_week(self, week, params):
+        cutoff, batch = week
+        # No base parameter changes the arrays, so a week serves every round: some 30 MB each.
+        key = (cutoff, tuple(row["match_id"] for row in batch))
+        if key not in self.base_inputs:
+            self.base_inputs[key] = self._base_arrays(cutoff, batch)
+        targets, inputs = self.base_inputs[key]
         realized = _known_picks(batch)
-        scores = []
-        for configuration in params:
+
+        def measure(configuration):
             try:
                 _, model = fit_pair(inputs, cutoff, configuration)
             except AbsenceFitError as exc:
                 if self.metric_profile != FULL_METRIC_PROFILE:
                     raise
                 model = exc.baseline
-            scores.append(
-                _score((crs(model.predict_score_matrix(target)) for target in targets), realized)
-            )
-        return scores
+            return _score((crs(model.predict_score_matrix(target)) for target in targets), realized)
+
+        return _spread(measure, params, self.fit_processes)
 
     def _loss_scope(self, folds):
         # On a fixed corpus the ordered fixtures and cutoffs determine the
@@ -839,7 +878,8 @@ class Replay:
     def _candidate_week(self, week, parameters, candidates):
         cutoff, batch = week
         realized = _known_picks(batch)
-        context = self._new_fold(cutoff, parameters)
+        # Every round learns from the same rows, so the base of a week is fitted once.
+        context = self._new_fold(cutoff, parameters, base_fits=self.base_fits)
         targets = context.targets(batch)
         return [
             _score(context.fold.score_probabilities(trial, targets), realized)
@@ -847,6 +887,7 @@ class Replay:
         ]
 
     def score_candidates(self, folds, parameters, candidates):
+        self.base_inputs.clear()  # The base rounds are over. Make room.
         first = self._player_history().first_player_observation
         latest = max(cutoff for cutoff, _ in folds)
         equivalent = [_player_trial(trial, first, latest) for trial in candidates]
@@ -1520,6 +1561,7 @@ def run(
         legacy_schedule=legacy_schedule,
     )
     worker.trial_weeks = trial
+    worker.fit_processes = FIT_PROCESSES if workers == 1 else 1
     full_receipt = {}
     if full:
         neutral = worker.neutral_venues
diff --git a/src/zucai/predict/goal_pricing/t245_restore.py b/src/zucai/predict/goal_pricing/t245_restore.py
index 639ceb4..834c639 100644
--- a/src/zucai/predict/goal_pricing/t245_restore.py
+++ b/src/zucai/predict/goal_pricing/t245_restore.py
@@ -6,6 +6,7 @@ import logging
 import os
 import re
 import shutil
+import signal
 import subprocess
 import sys
 import tarfile
@@ -384,14 +385,15 @@ def _monitor(command, deadline, peaks):
     """Only the parent's own timeout is a relay handoff. Never mask a child exit code."""
     from zucai.predict.goal_pricing.t164_replay import resources, update_resources
 
-    with subprocess.Popen(command) as child:
+    # Its own group, so that the children of a stopped leg stop with it.
+    with subprocess.Popen(command, start_new_session=True) as child:
         while True:
             update_resources(peaks, resources("."))
             remaining = deadline - time.time()
             if remaining <= 0:
                 if child.poll() is not None:
                     break
-                child.kill()
+                os.killpg(child.pid, signal.SIGKILL)
                 child.wait()
                 return False
             try:
diff --git a/tests/test_exam_base_rounds.py b/tests/test_exam_base_rounds.py
new file mode 100644
index 0000000..42b4b7e
--- /dev/null
+++ b/tests/test_exam_base_rounds.py
@@ -0,0 +1,141 @@
+"""The base rounds prepare a week once and fit its candidates side by side."""
+
+import sys
+import time
+from dataclasses import replace
+from datetime import timedelta
+from pathlib import Path
+from types import SimpleNamespace
+
+import pytest
+
+from test_injuries_storage import injury_database as injury_database
+from test_t212_cache_order import BASELINE, TRIALS, _folds, _worker
+from test_t212_cache_order import archive as archive
+from test_t245_full_replay import inputs as inputs
+from zucai.predict.goal_pricing import t164_context, t164_replay, t245_restore
+from zucai.predict.goal_pricing.model import LevelParameters
+
+ROUNDS = (
+    [replace(LevelParameters(), half_life_days=days) for days in (90, 365, 730)],
+    [replace(LevelParameters(), mix=mix) for mix in (0, 0.25, 0.5)],
+)
+
+
+def _scores(replay, weeks, rounds=ROUNDS):
+    return [replay.score_base(weeks, candidates) for candidates in rounds]
+
+
+def test_a_later_round_prepares_no_week_again(archive, monkeypatch):
+    expected = []
+    for candidates in ROUNDS:
+        fresh = _worker(archive)
+        expected += _scores(fresh, _folds(fresh), [candidates])
+
+    prepared, prepare = [], t164_replay.prepare
+    monkeypatch.setattr(
+        t164_replay,
+        "prepare",
+        lambda rows, cutoff, **options: prepared.append(cutoff) or prepare(rows, cutoff, **options),
+    )
+    replay = _worker(archive)
+    weeks = _folds(replay)
+    assert _scores(replay, weeks) == expected
+    assert prepared == [cutoff for cutoff, _ in weeks]
+    # Other matches on the same cut-off are other targets. An older cut-off has other rows.
+    cutoff, batch = weeks[0]
+    others = [(cutoff, batch[:1]), (cutoff - timedelta(days=7), batch)]
+    for week in others:
+        replay.score_base([week], ROUNDS[0])
+    assert prepared[len(weeks) :] == [at for at, _ in others]
+
+
+@pytest.mark.parametrize("processes", [2, 8])
+def test_children_score_like_the_parent(archive, processes, monkeypatch):
+    alone, spread = _worker(archive), _worker(archive)
+    spread.fit_processes = processes
+    started, pool = [], t164_replay.ProcessPoolExecutor
+    monkeypatch.setattr(
+        t164_replay,
+        "ProcessPoolExecutor",
+        lambda max_workers, **options: started.append(max_workers) or pool(max_workers, **options),
+    )
+    weeks = _folds(alone)
+    assert _scores(spread, weeks) == _scores(alone, weeks)
+    # Three candidates, then the two that the first round has not scored yet.
+    assert started == [min(processes, 3)] * len(weeks) + [2] * len(weeks)
+
+
+def test_a_failed_fit_in_a_child_stops_the_round(archive, monkeypatch):
+    replay = _worker(archive)
+    replay.fit_processes = 2
+
+    def broken(inputs, cutoff, parameters):
+        raise ValueError(f"no fit for {parameters.half_life_days}")
+
+    monkeypatch.setattr(t164_replay, "fit_pair", broken)
+    with pytest.raises(ValueError, match="no fit for 90"):
+        replay.score_base(_folds(replay), ROUNDS[0])
+
+
+def test_the_candidate_rounds_start_without_the_base_arrays(archive):
+    replay = _worker(archive)
+    weeks = _folds(replay)
+    replay.score_base(weeks, [BASELINE])
+    assert len(replay.base_inputs) == len(weeks)
+    replay.score_candidates(weeks, BASELINE, TRIALS)
+    assert not replay.base_inputs
+
+
+def test_a_later_candidate_round_fits_no_base_again(archive, monkeypatch):
+    alone = _worker(archive)
+    weeks = _folds(alone)
+    other = replace(LevelParameters(), mix=0.25)
+    jobs = [(BASELINE, TRIALS[:1]), (BASELINE, TRIALS[1:]), (other, TRIALS[:1])]
+    expected = []
+    for parameters, trials in jobs:
+        alone.base_fits.clear()
+        alone.candidate_losses.clear()
+        expected.append(alone.score_candidates(weeks, parameters, trials))
+
+    fitted, fit_pair = [], t164_context.fit_pair
+    monkeypatch.setattr(
+        t164_context,
+        "fit_pair",
+        lambda rows, cutoff, parameters, **options: (
+            fitted.append((cutoff, parameters)) or fit_pair(rows, cutoff, parameters, **options)
+        ),
+    )
+    replay = _worker(archive)
+    assert [replay.score_candidates(weeks, *job) for job in jobs] == expected
+    assert fitted == [(cutoff, used) for used in (BASELINE, other) for cutoff, _ in weeks]
+
+
+@pytest.mark.parametrize("options,processes", [({}, 4), (dict(workers=2), 1)])
+def test_a_replay_spreads_its_weeks_or_its_fits(inputs, monkeypatch, options, processes):
+    def stop(replay):
+        raise TimeoutError(replay.fit_processes)
+
+    monkeypatch.setattr(t164_replay.Replay, "prepare_technical", stop)
+    with pytest.raises(TimeoutError, match=f"^{processes}$"):
+        inputs("unused", **options)
+
+
+def test_a_stopped_leg_leaves_no_child_behind(tmp_path, monkeypatch):
+    note = tmp_path / "child"
+    program = (
+        "import subprocess, sys, time\n"
+        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
+        f"print(child.pid, file=open({str(note)!r}, 'w'), flush=True)\n"
+        "time.sleep(60)\n"
+    )
+    # The leg runs out of time as soon as its child is there.
+    clock = SimpleNamespace(time=lambda: 1 if note.exists() and note.read_text() else 0)
+    monkeypatch.setattr(t245_restore, "time", clock)
+    assert not t245_restore._monitor([sys.executable, "-c", program], 1, {})
+    child = Path(f"/proc/{note.read_text().strip()}/stat")
+    for _ in range(200):
+        if not child.exists() or child.read_text().rsplit(")", 1)[1].split()[0] == "Z":
+            return
+        time.sleep(0.05)
+    raise AssertionError("The child of a stopped leg is still running")
````
