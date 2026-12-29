# T259 大考报告多一节：当时没有、后来才有的缺阵名单也用上（只给看、不算数）

## 来源

- **正式成绩的规矩不动**：伤停、停赛名单，大考只认周一截点以前真拿到的（T164 单子第 159 行）。
- 麻烦在：照这条规矩考，缺阵这一样几乎没机会上场。拿 12-06 那份库数，大考留出那一段（2026-07-01 到 12-06）6,633 场里，截点以前就有名单的只有 72 场；1,395 场是后来才有的；5,166 场到现在也没有。考分看不出它帮了多少。
- 办法是审查窗口和 Claude 2026-12-28 23:37 商量定的：正式成绩照旧；另加一节，把后来才有的名单也用上再算一遍，写明「不算数」。
- 开工：所有者 2026-12-28 21:18 同意把「谁缺阵」这一批数据放进新模型、大考一起考；Claude 那时答应，报告里每一样都写明有没有用、差多少。这一节就是给「谁缺阵」用的，不另加数据，也不动预测。交给 Codex 以前，频道先跟所有者说一声；所有者不同意就不做。

**它帮我们比赔率多知道什么**：不加新东西，只让报告说得清「知道谁缺阵」到底值多少。

## 大白话

1. 大考是拿老比赛考新模型：每周一早上 8 点以后的事，一律当作不知道。
2. 谁缺阵的名单，我们到 2026 年 11 月下旬才开始天天在开赛前存。所以考 7 月到 11 月的比赛时，几乎每一场都是「不知道谁缺阵」。
3. 有一千多场，名单是后来补上的。拿它们再考一遍，就看得出「要是当时知道谁缺阵，能准多少」。
4. 但是后来补的名单里，有开赛以后才定下来的人，等于偷看了一点答案，分数会偏好看。所以**单独一节，写明不算数**：不进正式成绩，不拿来挑参数、挑模型。
5. 每天的预测不变，正式模型不变。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（Claude 拿附二的参考改法一张一张试过）：贴在主干 `344f80f0` 上，贴在主干和开着的 #562、#563、#564、#566、#572、#573、#575、#577、#578、#579、#580、#582、#583、#584、#585、#586 各自合起来的样子上，都不撞；和 T260、T263-1、T264、T267、T268 的参考改法也叠得上。
2. **数法**：「截点以前就有」照程序自己的读法（两队里有一队的名单读得到就算）。「后来才有」包括三种：截点以后、开球以前采到的；赛后七天内采到的；更晚才补的。
3. **实现者拿不拿得到数据**：新测试都用仓库里现成的小样。整库上的由核对窗口核。

## 现状（主干 `344f80f0`，行号用 `grep -n` 取的）

1. 名单怎么读：`absence_history.py` 的 `_picked`（第 554–592 行）。训练可以用补来的，要预测的那一场只认截点以前采到的。早就有一种「允许事后补录」的读法（第 33 行 `OPTIMISTIC_REFERENCE`），现在只有 T148 那张老参考表在用；它不收「赛后七天内采到的」那一种（第 586 行只给训练用）。
2. 要预测的那一场，哪怕行里带了补来的名单，`t164_model.py` 的 `_full_absence_counts`（第 192–214 行）还会再挡一道。
3. 大考一周一周算：`t164_replay.py` 的 `_holdout_week`（第 981 行起），已经有一行「关掉伤停」（第 1008 行 `without_absences`）。
4. 报告里已经有一节「伤停带上减不带」，只配对截点以前真有名单的那些场（`t150_report.py` 的 `absence_summary`，第 34–73 行）。**所以「真拿到名单的那些场单独比」不用再做。**

## 范围

### 甲、把后来的名单找出来（`absence_history.py`、`t164_context.py`）

- `AbsenceHistory` 加一个 `later_players`：照第 33 行那种读法取人和人数；完整口径下也收「赛后七天内采到的」。老口径的读法一个字不变。
- `PreparedFold` 加一个 `later_absences(targets)`：正式那份一队都没有名单、后来又找得到的那几场，各抄一份，换上后来的名单，打上记号；别的场不动。返回「第几场 → 那一份」。

### 乙、只有打了记号的才放行（`t164_model.py`）

- `_full_absence_counts` 对要预测的那一场，行里有这个记号才收后来的名单；没有记号照旧挡。训练那一头不听这个记号。

### 丙、大考多存一行（`t164_replay.py`）

- 完整口径的留出周，主候选算完以后再算一遍换了名单的那几场，逐场存成 `later_absences`：四个玩法的概率、两队预计进球、`used`（这一场有没有换名单）。没换的场，照抄主候选的数，`used` 是假。
- 它不进选参、不进候选、不进「截点以后的数据用了几条」那一项核对（它本来就是故意用的，另起一节写明）。
- 老口径（`t164-pre`、`t157` 那几个）不多这一行。

### 丁、报告多一节（`t150_report.py`）

- 标题写「只给看、不算数：后来才有的名单也用上」，放在「伤停带上减不带」后面。先写一段话说清楚是什么、为什么偏好看，再一张表：留出、全新、合计三个窗口，四个玩法各一行，只比换了名单的那些场，差＝换了名单 − 正式那一份，带场数、周数、95% 范围。
- 老的产物里没有这一行，就不出这一节，别的内容一个字不变。

### 戊、文档

- `docs/ARCHITECTURE.md` 「T182 完整版的数据口径」那一节加两句。

## 不做

- **不改正式成绩、选参、候选怎么挑。** 第一条就是 T164 第 159 行，照旧。
- 不改每天的预测，不改日报、记分板。
- 不把「后来才有的首发」也这样算一遍：猜首发猜得准不准，报告另有一节。
- 裁判的名字也是这样（很多是赛后才写上的）：等 T263-3 写的时候，那张单照这一节的写法另加，本单不碰。
- 赔率不进模型；不发请求；不改数据库。

## 怎么交

- 分支 `codex/T259-later-absence-row`；PR 标题 `【AI交接】T259: 大考报告多一节，后来才有的缺阵名单只给看、不算数`。一个 PR。从最新的主干开。
- 附二是参考改法，附三是测试，可以照搬，也可以写得更简单；验收照本单。
- 不动工作流文件，DeepSeek 能合。合并后**不用派确认运行**：每天出预测那条路没有改到（`_full_absence_counts` 多的那一格，只有大考打了记号才走得到；核对窗口合并前核一遍正式预测逐字节不变）。
- 能整张退。
- **要在大考试跑（T245）以前装好**，试跑和真跑中间不许变。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附三的测试全过；老测试只有附二里带的那一处（`tests/test_t164_replay.py` 加一行），别的一条不用改。
2. 下面几样各有测试：三种来路的名单都找得到；没有记号的同一份名单照旧被挡；训练不听记号；正式预测算完这一行以后再算一遍，逐字节不变；当时就有名单、或者一直没有名单的场不动；整个小回放里，只换一场名单，别的场和那一场的正式数一个都不变，「截点以后的数据用了几条」还是 0；报告的差是「换了 − 正式」、只数换了的场；老产物不多出这一节。
3. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、整库（核对窗口合并前做，断网）

1. 每天那条路的正式预测，改前改后逐字节一样。
2. 拿大考留出那一段里**任意一周**，改前改后各算一遍：去掉新加的那一行，逐场产物逐字节一样。贴：多用几秒、多占多少内存、这一周换了几场。**不看、不报这一行准不准，正式那几行也一样。**
3. 数一遍：留出那一段，截点前就有、后来才有、一直没有各几场（附一的脚本，换成最新的库）。

### 丙、合并以后（Claude）

- 纯属大考用的程序，没有正式运行可看：核过、合并就发回执，写明「大考报告出来再看一次」。大考报告出来以后，把这一节连同「不算数」三个字一起讲给所有者。

## 以后要补

- 「后来才有」的名单里，开赛后才定下来的人占多少，没有逐场量过。T110 查过一次：平均每场多 0.31 人；审查窗口另抽过一百个名字，7 个是后来加的，5 到 6 个后来没了。
- 每天开赛前存名单，从 11 月下旬才开始。存够半年以后，拿真拿到的名单重考一次，就不用看这一节了。

## 附一：写单时数过、试过的（Claude，2026-12-29；全部断网）

**有几场**（一份带技术数据的旧库，数据到 2026-12-06 前后；照程序自己的读法，周一 08:00 截点；没看对错）：

| 月份 | 截点前就有 | 后来才有 | 一直没有 |
| --- | ---: | ---: | ---: |
| 2026-07 | 0 | 78 | 488 |
| 2026-08 | 0 | 280 | 1,288 |
| 2026-09 | 0 | 325 | 1,311 |
| 2026-10 | 0 | 394 | 1,274 |
| 2026-11 | 53 | 272 | 721 |
| 2026-12（到 6 日） | 19 | 46 | 84 |
| 合计 | 72 | 1,395 | 5,166 |

后来才有的 1,395 场里：截点以后、开球以前采到的 178 场，赛后七天内采到的 1,077 场，更晚才补的 140 场；一共 2,684 个队次、10,019 个人。最多的是美职 147、西甲 136、意甲 126、荷甲 124、瑞超 114、俄超 103、英超 103。数据补齐以后（往年缺阵还要再问四十来次）会变多。

**在真库上出了几遍**（同一份旧库；拿 2025-08 以前手挑的 12 个老周次，离大考那两段远远的，一共 3,657 场，换了名单的 817 场）：

- 多用多少：主候选一周 45 到 50 秒，多出来的这一行 0.2 到 0.3 秒，内存不多占。拿其中三周，算完这一行以后把正式那几行再算一遍，都一样。
- 动多少：换了名单的场，主胜平均只动 0.25 个点；联赛里最多 1.82，欧战里最多 4.55。
- 准不准（只是粗看，不定任何事；差＝换了名单 − 没换，正数是变差，± 后面是标准误）：胜平负 +0.0001 ± 0.0004，31 档比分 +0.0012 ± 0.0005。拆开看，「有名单」那两个记号占 +0.0007，缺的人有多强那一项占 +0.0005。那几周真进的球比猜的少（2.89 对 3.06 个），那两个记号又把猜的往上推了 0.02 个，比分就显得变差；另拿 16 个月 18,197 场量，猜的平均只多 0.055 个，不是整个偏高。
- 主胜只动 0.25 个点，说明新模型现在对「谁缺阵」反应很小。是缺人本来就没多大影响，还是程序把这一项收得太紧，Claude 另外在查，查清了另写；不影响本单。

**参考改法**：新测试 7 条全过（审查窗口补过：正式那一行没被盖掉，也核）；老测试 `tests/test_t164_replay.py` 现成那条里加了一行，核「完整口径多这一行，老口径没有」；碰得到的 62 份测试文件 935 条，没过的 0；故意改坏 18 处，全抓到；`ruff` 两样都过。整个小回放（仓库测试里那个小库）改前改后各跑一遍：选参、系数、版本文件逐字节一样；逐场产物、小结去掉新加的那一样以后完全一样；报告只多出这一节。整套测试 Claude 没跑；审查窗口把这一份和 T264、T267、T268 的参考改法叠在要装的那些上跑过，9,932 条全过。

脚本在试做脚本分支 `trial-scripts/T259/`：`count_later.py`（数有几场）、`try_later.py`（多用多久）、`mut.py`（故意改坏）；`trial-scripts/T259-b2/`：`effect.py`、`sum.py`（12 个老周次、拆开看）、`bias.py`（猜的总进球偏不偏）、新的 `mut.py`。

## 附二：参考改法

底子是主干 `344f80f0`，`git apply` 贴得上。SHA-256 `5c06e9838e0b495632c57866ba03a65c47cb831fd89e6088c886d644dec71055`，192 行。

```diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 34542a5..ffdf4e6 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -3642,6 +3642,8 @@ GitHub 每小时的请求额度是**整个仓库共用**的。每次自己还原
 使用事后补录名单学到的伤停分量可能偏乐观，报告另列训练只用赛前名单
 的同窗对照，并按训练折区分按球员计算时读到的赛前、事后补录名单队次。
 复盘的按周截点保持不变，周截点后至开球前新增的名单不会进入该周目标预测。
+留出和全新窗口逐场另存一行 `later_absences`：截点前没有名单、后来才采到或赛后才补上的比赛，换上那份名单
+再算一遍，别的场照抄主候选。它只进报告「只给看、不算数」那一节，不参与选参、挑候选、截点核对和任何一行正式成绩。
 
 球员次数按实际上场时间折算为每 90 分钟，`rating`、`substitute`、`captain` 保留原量纲。
 `passes.accuracy` 依据 T178 已归档的同场批量和单项对照作为传准次数。缺实力分的人员先使用截点前同位置均值，
diff --git a/src/zucai/predict/goal_pricing/absence_history.py b/src/zucai/predict/goal_pricing/absence_history.py
index 6eb978d..851fc6a 100644
--- a/src/zucai/predict/goal_pricing/absence_history.py
+++ b/src/zucai/predict/goal_pricing/absence_history.py
@@ -583,9 +583,9 @@ class AbsenceHistory:
         if backfill is not None and (mode == OPTIMISTIC_REFERENCE or backfill.available < cutoff):
             if failed_capture is None or backfill.reason not in {"unusable", "fixture_absent"}:
                 return backfill, "backfilled", None
-        if self.full_profile and mode == "training":
+        if self.full_profile and backfill_allowed:
             daily = self.daily_backfills.get(fixture)
-            if daily is not None and daily.available < cutoff:
+            if daily is not None and (mode == OPTIMISTIC_REFERENCE or daily.available < cutoff):
                 return daily, "daily_backfilled", None
         if failed_capture is not None:
             return failed_capture
@@ -659,6 +659,11 @@ class AbsenceHistory:
         obs, cells = self._lookup(row, cutoff, "cutoff")
         return (obs.player_ids if obs is not None else UNKNOWN_COUNTS), cells
 
+    def later_players(self, row, cutoff):
+        """Display only: the roster as it is known today, even if it was filled in later."""
+        obs, cells = self._lookup(row, cutoff, OPTIMISTIC_REFERENCE)
+        return (obs.player_ids if obs is not None else UNKNOWN_COUNTS), cells
+
     def training_players(self, row, cutoff, *, captured_only=False):
         """Read player IDs on the same strict availability clock as training counts."""
         index, reason = self._index(row, target=False)
diff --git a/src/zucai/predict/goal_pricing/t150_report.py b/src/zucai/predict/goal_pricing/t150_report.py
index 589cb3c..0b0ab9d 100644
--- a/src/zucai/predict/goal_pricing/t150_report.py
+++ b/src/zucai/predict/goal_pricing/t150_report.py
@@ -70,7 +70,37 @@ def absence_summary(blocks, primary):
                 for player in slot["absence_players"] or ():
                     coverage["players"] += 1
                     coverage[player["strength_basis"]] += 1
-    return dict(blocks=summary, coverage=dict(coverage), team_matches=dict(teams))
+    result = dict(blocks=summary, coverage=dict(coverage), team_matches=dict(teams))
+    if any("later_absences" in row["predictions"] for row, _, _ in blocks["combined"]):
+        result["later"] = later_summary(blocks, primary)
+    return result
+
+
+def later_summary(blocks, primary):
+    """Compare the display-only row on the matches whose roster was found after the cutoff."""
+    summary = {}
+    for name, rows in blocks.items():
+        used = [
+            (week, scores)
+            for row, week, scores in rows
+            if (row["predictions"].get("later_absences") or {}).get("used")
+        ]
+        summary[name] = dict(
+            n=len(used),
+            weeks=len({week for week, _ in used}),
+            pools={
+                pool: _pair(
+                    (
+                        (week, scores[pool]["later_absences"], scores[pool][primary])
+                        for week, scores in used
+                        if {"later_absences", primary} <= scores.get(pool, {}).keys()
+                    ),
+                    minimum=2,
+                )
+                for pool in BUCKETS
+            },
+        )
+    return summary
 
 
 def weekly_impact(rows, switched):
@@ -228,6 +258,25 @@ def render_absences(result, commit):
                 f"| {label}（{block['n']} 场 / {block['weeks']} 周） | "
                 f"{MARKET_NAMES[pool]} | {pair_text(pair)} | {note} |"
             )
+    if later := result.get("later"):
+        yield ""
+        yield "### 只给看、不算数：后来才有的名单也用上"
+        yield ""
+        yield (
+            "上面的成绩只认周一截点以前真拿到的名单。这里把当时没有名单、后来才采到或赛后才补上的比赛"
+            "另算一遍，和正式那一份比。后来的名单里有开赛后才定下来的人，偏好看，"
+            "不算数，也没拿去挑参数、挑候选。"
+        )
+        yield ""
+        yield "| 窗口 | 玩法 | 场数 / UTC 周数，每场差和 95% 区间 |"
+        yield "| --- | --- | --- |"
+        for key, label in (("holdout", "留出"), ("fresh", "全新"), ("combined", "合计")):
+            block = later[key]
+            for pool, pair in block["pools"].items():
+                yield (
+                    f"| {label}（{block['n']} 场 / {block['weeks']} 周） | "
+                    f"{MARKET_NAMES[pool]} | {pair_text(pair)} |"
+                )
     if not expected:
         c = Counter(result["coverage"])
         yield ""
diff --git a/src/zucai/predict/goal_pricing/t164_context.py b/src/zucai/predict/goal_pricing/t164_context.py
index fac0c51..5a77921 100644
--- a/src/zucai/predict/goal_pricing/t164_context.py
+++ b/src/zucai/predict/goal_pricing/t164_context.py
@@ -362,6 +362,19 @@ class PreparedFold:
             weights["team_blank_counts"] = earned.blank_counts
         return weights
 
+    def later_absences(self, targets):
+        """Display only: give the targets without a roster the one that was found later."""
+        absences = self.personnel.players._absences
+        result = {}
+        for index, target in enumerate(targets):
+            if any((target.get(f"{side}_absence") or {}).get("listed") for side in _SIDES):
+                continue
+            rosters, cells = absences.later_players(target, self.cutoff)
+            if any(roster is not None for roster in rosters):
+                roster = dict(zip(_SIDES, rosters, strict=True))
+                result[index] = dict(target, **cells, absence_roster=roster, later_absences=True)
+        return result
+
     def targets(self, batch, *, frozen_absences=None):
         """Use identities only from callers, enriching them at this one cutoff."""
         if self.neutral_venues is not None:
diff --git a/src/zucai/predict/goal_pricing/t164_model.py b/src/zucai/predict/goal_pricing/t164_model.py
index c9fb1fa..7820df4 100644
--- a/src/zucai/predict/goal_pricing/t164_model.py
+++ b/src/zucai/predict/goal_pricing/t164_model.py
@@ -204,6 +204,8 @@ def _full_absence_counts(row, at, *, training):
         source = item.get("source")
         if training and source in BACKFILL_SOURCES:
             usable = known < at
+        elif not training and row.get("later_absences"):
+            usable = True
         elif source != "captured" or pd.isna(stamp):
             continue
         else:
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 54e08a2..fc89c88 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -1014,6 +1014,25 @@ class Replay:
             }
             for prediction in context.fold.predict(trial, targets, use_absences=False)
         ]
+        if self.metric_profile == FULL_METRIC_PROFILE:
+            # Display only. Every other prediction above keeps the rosters seen by the cutoff.
+            later = context.later_absences(targets)
+            changed = context.fold.predict(trial, list(later.values())) if later else []
+            rows = [dict(row, used=False) for row in predictions[primary]]
+            for index, row in zip(later, changed, strict=True):
+                rows[index] = dict(row, used=True)
+            predictions["later_absences"] = [
+                {
+                    key: row[key]
+                    for key in (
+                        "probabilities",
+                        "expected_home_goals",
+                        "expected_away_goals",
+                        "used",
+                    )
+                }
+                for row in rows
+            ]
         if trial.personnel_mode == "expected" and context.personnel.expected is not None:
             receipt = next(entry for entry in coefficients if entry["variant"] == primary)
             receipt["expected_lineup_models"] = context.personnel.expected.receipts()
diff --git a/tests/test_t164_replay.py b/tests/test_t164_replay.py
index f254a14..02dcc36 100644
--- a/tests/test_t164_replay.py
+++ b/tests/test_t164_replay.py
@@ -191,7 +191,9 @@ def test_real_shared_replay_compares_ablations_and_regenerates_sample(
     assert not audit["truncation_mismatches"] and not audit["outcome_mismatches"]
     assert audit["conditional_schedule_safe"] and audit["used_after_cutoff"] == 0
     assert len(audit["team_ablation_reused_cutoffs_utc"]) == len(_folds(fixtures))
-    assert "team_without_goals_prevented" in (tmp_path / "predictions.jsonl").read_text()
+    predictions = (tmp_path / "predictions.jsonl").read_text()
+    assert "team_without_goals_prevented" in predictions
+    assert ("later_absences" in predictions) == (profile == FULL_METRIC_PROFILE)
     assert "team_without_" not in (tmp_path / "references.jsonl").read_text()
     assert (_digest(BASELINE_FILE), _digest(training_db)) == (formal_hash, database_hash)
 
```

## 附三：参考测试 `tests/test_t259_later_absences.py`

SHA-256 `6444f5c28f2e39fff0df299b3b66caf264330d975b04486574fec27debb19d2b`，170 行。

```python
"""Rosters found after the exam's cutoff get a row of their own. They never touch the score."""

import json

import pytest

from test_injuries_storage import ingest
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _seal
from test_t148_absence_history import _finish
from test_t164_players import _BACKFILL_CAPTURE, _TARGET, _past_players
from test_t164_report import _row, _write
from test_t184_full_history import _context
from test_t212_cache_order import archive as archive
from test_t245_full_replay import _rows
from test_t245_full_replay import inputs as inputs
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.absence_history import AbsenceHistory
from zucai.predict.goal_pricing.replay import _json
from zucai.predict.goal_pricing.t150_report import later_summary
from zucai.predict.goal_pricing.t164_model import CandidateFold, Trial, _full_absence_counts
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.t164_report import summarize

# The page of the sample library was captured on 09-09 at 10:00, for a kickoff on 09-10 at 12:00.
EXAM = utc("2024-09-09T08:00:00Z")
SEEN = utc("2024-09-09T10:05:00Z")
AFTER_MATCH = "2024-09-11T12:00:00Z"
TRIALS = [
    Trial("t164-b", 10, False, 0, "goals", mode, 10, use_absence_counts=False)
    for mode in ("weighted", "expected")
]


def _fold(database, at):
    _finish(database)
    _seal(database)
    corpus = history.load_corpus(database, with_absences=True)
    context = _context(corpus, PlayerHistory.read(database, full_metrics=True), at)
    return context, context.targets([corpus.fixture(_TARGET)])


@pytest.mark.parametrize(
    "source,page",
    [
        ("captured", {}),
        ("daily_backfilled", dict(captured=AFTER_MATCH)),
        ("backfilled", dict(daily=False, captured=_BACKFILL_CAPTURE)),
    ],
)
def test_later_roster_reaches_only_the_flagged_copy(injury_database, source, page):
    _past_players(injury_database)
    ingest(injury_database, **page)
    context, targets = _fold(injury_database, EXAM)
    official = [_json(context.fold.predict(trial, targets)) for trial in TRIALS]
    assert not targets[0]["home_absence"]["listed"]

    [(index, later)] = context.later_absences(targets).items()
    assert index == 0 and later["home_absence"]["source"] == source
    assert later["absence_roster"] == {"home": (10, 12), "away": (20,)}
    for trial in TRIALS:
        [known] = context.fold.inputs(trial, [later])
        assert known["absence"]["home"] == dict(known=True, missing_n=2)
        assert known["absence"]["away"] == dict(known=True, missing_n=1)
        assert known["personnel"]["home"]["absence_players_n"] == 2
    # Only the flag opens the door. The same roster without it is refused, as before.
    closed = {key: value for key, value in later.items() if key != "later_absences"}
    for row in (targets[0], closed):
        for trial in TRIALS:
            [refused] = context.fold.inputs(trial, [row])
            assert refused["absence"]["home"] == dict(known=False, missing_n=None)
            assert refused["personnel"]["home"]["absence_players_n"] is None
    # The training clock does not listen to the flag either.
    counts = _full_absence_counts(later, EXAM, training=True)[0]
    assert all(value != value for value in counts)
    # Everything official stays where it was.
    assert [_json(context.fold.predict(trial, targets)) for trial in TRIALS] == official
    assert not any("later_absences" in row for row in (*targets, *context.history))


@pytest.mark.parametrize("stored", [True, False])
def test_nothing_changes_when_the_roster_was_seen_or_never_found(injury_database, stored):
    _past_players(injury_database)
    if stored:
        ingest(injury_database)
        ingest(injury_database, daily=False, captured=_BACKFILL_CAPTURE)
    context, targets = _fold(injury_database, SEEN)
    assert targets[0]["home_absence"]["listed"] is stored
    assert context.later_absences(targets) == {}


def test_full_replay_keeps_the_row_apart(inputs, monkeypatch):
    plain = inputs("plain")
    before = _rows(plain / "predictions.jsonl")
    # Not the first match of its week, so a row written to the wrong place shows.
    wanted = next(
        row["match_id"]
        for left, row in zip(before, before[1:], strict=False)
        if left["cutoff_utc"] == row["cutoff_utc"]
    )

    def found(self, row, cutoff, real=AbsenceHistory.later_players):
        rosters, cells = real(self, row, cutoff)
        if row["match_id"] != wanted:
            return rosters, cells
        cell = dict(listed=True, source="backfilled", available_utc=utc("2024-12-01T00:00Z"))
        cells = dict(home_absence=dict(cell, missing_n=2), away_absence=dict(cell, missing_n=1))
        return ((10, 12), (20,)), cells

    # The sample library learns nothing from rosters. Give the second answer a face of its own.
    shown = dict(h=0.5, d=0.3, a=0.2)

    def predict(self, trial, targets, real=CandidateFold.predict, **options):
        answers = real(self, trial, targets, **options)
        for target, answer in zip(targets, answers, strict=True):
            if target.get("later_absences"):
                answer["probabilities"] = dict(answer["probabilities"], had=shown)
        return answers

    monkeypatch.setattr(AbsenceHistory, "later_players", found)
    monkeypatch.setattr(CandidateFold, "predict", predict)
    rows = {row["match_id"]: row for row in _rows(inputs("found") / "predictions.jsonl")}
    primary = json.loads((plain / "selection.json").read_bytes())["primary"]
    for old in before:
        new = rows.pop(old["match_id"])
        own = new["predictions"].pop("later_absences")
        assert own.keys() == {
            "probabilities",
            "expected_home_goals",
            "expected_away_goals",
            "used",
        }
        assert own["used"] is (old["match_id"] == wanted)
        official = new["predictions"][primary]["probabilities"]
        assert own["probabilities"] == (dict(official, had=shown) if own["used"] else official)
        assert official["had"] != shown
        # Not one official number moves when a later roster turns up.
        assert not old["predictions"].pop("later_absences")["used"]
        assert old == new
    assert not rows
    text = (plain.parent / "found/README.md").read_text(encoding="utf-8")
    assert "### 只给看、不算数：后来才有的名单也用上" in text
    assert "| 合计（1 场 / 1 周） | 胜平负 | 1 场 / 1 周，" in text
    receipt = json.loads((plain.parent / "found/manifest.json").read_bytes())
    assert receipt["audit"]["used_after_cutoff"] == 0


def test_only_the_matches_with_a_later_roster_are_compared(tmp_path):
    days = ("2026-11-02", "2026-11-09", "2026-11-16")
    rows = [_row(f"test:{day}", f"{day}T12:00:00+00:00") for day in days]
    for row, used in zip(rows, (True, True, False), strict=True):
        chance = dict(had=dict(h=0.6, d=0.3, a=0.1))
        row["predictions"]["later_absences"] = dict(probabilities=chance, used=used)
    models, references = tmp_path / "predictions.jsonl", tmp_path / "references.jsonl"
    _write(references, [dict(match_id=row["match_id"], comparisons={}) for row in rows])

    def report():
        _write(models, rows)
        return summarize(models, references, primary="t164-a")

    later = report()["absences"]["later"]
    pair = later["combined"]["pools"]["had"]
    assert (later["combined"]["n"], later["combined"]["weeks"], pair["n"]) == (2, 2, 2)
    # Later minus official, so a roster that helps gives a negative number: ln 0.5 - ln 0.6.
    assert pair["difference"] == pytest.approx(-0.1823215567939546)
    for row in rows:
        del row["predictions"]["later_absences"]
    assert "later" not in report()["absences"]
    assert later_summary({"combined": []}, "t164-a")["combined"]["n"] == 0
```
