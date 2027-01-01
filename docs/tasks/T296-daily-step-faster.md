# T296 新模型每天那一步调快：能备一次的只备一次

## 来源

- 审查窗口 01-01 读程序、在副本上量出来的：新模型每天从读库到出预测只给 35 分钟，现在还够，把后来加的七样全开、再补进九万多场老比赛以后就悬了。它写了参考改法和 20 条测试（[#228 的评论 8282144334](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8282144334)、[评论 8282410697](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8282410697)，整份在附一）。下面的做法、量出来的数都是它的；Claude 核了指纹、贴得上、测试和格式检查过。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它保的是「新模型那天真的由新模型出」：算过了 35 分钟，那一班就由上一个模型顶上，新模型多知道的那些（首发、伤停、裁判……）这一班就白备了。大考每一周也要走同一段，跟着省。

每天的预测一个数不变，大考的成绩一个数不变；不问接口，不花钱，不碰 `data/`，不改表，不改工作流文件。

## 大白话

1. 新模型每天那一步：读库 → 按每个月初取一遍「那个时刻看得到的老比赛」重学一遍（一天四十多回）→ 出预测。一共只给 35 分钟，超了由上一个模型顶上。
2. **读库时，现在每场比赛都把两队的所有比赛翻一遍找「三小时内还有没有别的比赛」。** 改成各队的比赛先排好，二分去找。
3. **每回取老比赛，现在十五万多行从头整理一遍，可是其中十三万多行一旦知道比分就再也不变。** 这些只备一次，到了截点抄一份给出去；另外那两万行（有关联、身份待核、有判罚、竞彩行写着对应比赛的）照老办法每回现挑。
4. **杯赛「第几轮」那几个词，现在反复从头认。** 认过的记住。
5. 学「机会值多少球」时，没有技术数据的比赛本来就不读，先筛掉，不再逐场转时间。

算法一个字不动，只动「怎么省着算」。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T296-daily-step-faster`，一个 PR，标题 `【AI交接】T296: 新模型每天那一步调快：能备一次的只备一次`。
- **今天的主干上就能开工，不用等别的 PR。**
- 审查：DeepSeek；合并前核对：核对窗口。能整个退回。
- 要改的文件：`src/zucai/predict/goal_pricing/history.py`、`known_schedule.py`、`model.py`，`src/zucai/source_result_quarantine.py`，一份新测试 `tests/test_history_single_rows.py`，`docs/ARCHITECTURE.md` 一段。参考改法在附一，可以直接用；和附一不一样的地方在 PR 里写明为什么。
- **附一之外请多改一个数**（审查窗口试过）：新测试里 `_event(db_session, alone, 2, "away", 3, "Goal", "Penalty", 20)` 的 `3` 改成 `30`。改了以后 20 条照过，还多抓住一种改坏的（见验收甲第 2 条）。
- 合并以后跟一班 `operation=predict` 确认、一次 `t164-pre` 试算，能和挨着合的共用。
- **大考的试跑和真跑中间别合。**

## 现状（行号照主干 `43d06d7abedf81f4947649ed625d5a771e751167`）

1. `src/zucai/cloud_predict.py` 第 76、77 行：新模型一共 45 分钟（`MODEL_SECONDS`），给上一个模型留 10 分钟（`PREVIOUS_SECONDS`）；第 625 行：有上一个模型时，新模型自己只有 35 分钟。超了，那一批由上一个模型顶上，批里记 `formal_fallback_reason`。
2. `src/zucai/source_result_quarantine.py` 第 16 行起 `_legacy_fd_identity_overlaps`：每读一回库都走；正式模型、大考、往季对数读库时也走。
3. `src/zucai/predict/goal_pricing/history.py` 第 774 行 `HistoryCorpus`，第 1258 行 `view`：每个截点把全部赛果行重新挑一遍、技术数据重取一遍。
4. `src/zucai/predict/goal_pricing/known_schedule.py` 第 196 行 `_round_order`：同样的词每回从头认。
5. `src/zucai/predict/goal_pricing/model.py` 第 297 行 `fit_earned_goals`：第 307 行把所有行都过一遍 `_visible`，没有技术数据的行后面并不读。
6. 审查窗口量的（它那台机器；库：全部比赛，加英超、西甲、德甲、挪超、欧冠五个赛事的技术数据，**不是整库**；两版都先带上 #659；两版同时开跑；**只比指纹、只量用时和内存，没看准不准**）：

   | | 改前 | 改后 |
   | --- | ---: | ---: |
   | 新模型每天那一步，七样全开，14 场真比赛 | 791 秒 | 455 秒 |
   | 读一回库 | 70 秒 | 26 秒 |
   | 取一遍某个时刻看得到的老比赛，60 遍合计 | 617 秒 | 322 秒 |
   | 七样全开那一步最高占的内存 | 3,461 MB | 3,607 MB |

   14 场的产物逐字节一样。60 遍（2023-05 起每个月初，再加几个老口径的月初和 6 个带赛程的截点）逐场逐格比，一格不差。
7. 审查窗口查存档：12 月已经有 3 班因为算过了头、由上一个模型顶上（`formal_fallback_reason` 是 `goal_pricing_deadline`，12-09、12-12、12-15 凌晨那三班；那时候的时限是多少它没查）。这一条 Claude 没重查。
8. 它估的、整库上没量过的：现在上线用的那一版整库十几分钟；七样全开是 1.57 倍；再补进九万多场老比赛，四十分钟上下，就超了。**这几个数归验收乙去量。**

体检有关的数：这一张不动算法、不动读到哪些数据，体检每一项都不该变（验收乙第 3 条）。写单时 Claude 没有跑整库体检（那是核对窗口的活）。

## 范围

1. `source_result_quarantine.py`：找「三小时内还有没有别的比赛」，各队的比赛先按开球时间排好，二分去找；开球时间每场只转一次。挑出来的结果和现在一样。
2. `history.py`，`HistoryCorpus.view` 这一条路：
   - 没有赛果关联、没有待核身份、没有判罚，竞彩行也没写着对应比赛的行（「单独站着的行」）只备一次，到了截点抄一份给出去；其余的行照老路每个截点重新挑。
   - 一场比赛的技术数据，记着上次取出来的和它管到的前后两个时刻；中间没有新记录可知就直接用，有就重取。
   - 「同一场记了两行」只在六小时以内又碰上的两队里找。
   - 整张表挂着的附注，改成用到的那一步才挂上去。
3. `known_schedule.py`：认「第几轮」的结果记住。
4. `model.py`，`fit_earned_goals`：没有技术数据的比赛先筛掉。
5. `docs/ARCHITECTURE.md` 加一段（附一里有），写明下面这一条：
   - **给出去的行还是各自一份，可以改；行里的统计、事件、教练那几张小表现在几遍共用一份，只能读。** 审查窗口搜过，现在没有一处往里写。以后谁往里写，会把别的截点也改了。
6. `fd_replay_restored` 这个记号现在只有照老路走的行才有。读它的只有 `pooled.py`、`backtest.py`，各读各的表，不经过这里（审查窗口查的）；请在 PR 里再确认一遍。
7. 新测试一份（附一里有，20 条），管上面第 1–4 条。

## 不做

- 不动算法：挑哪些行、怎么学、怎么出预测，一个字不改；产物逐字节不变。
- 不改 35 分钟这个时限，不改超时以后谁顶上。
- 不碰赔率；不看这一张改前改后在选参、留出、全新三段比赛上准不准（只比指纹，只量用时和内存）。
- 不改工作流文件，不换机器。
- 改完以后剩下的大头（猜首发、读球员档案、每个月初重学一遍「机会值多少球」、积分表）这一张不动（见「以后要补」）。
- 不为了省时间把中间结果存到盘上。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：附一贴在主干 `43d06d7a…` 上，树是 `405ef4150c6420d45cbe849be7c33faa0a07ff82`（Claude 贴过，和审查窗口写的一样）。审查窗口拿它和 #642、#644、#647、#654、#659、#660、#662、#664、#667、#668 两两试合过，都不撞（它试的，Claude 没重试）。T294（大考再快一截，还没开工）改的是 `t164_replay.py`、`t164_context.py`、`t245_restore.py`，不是同一批文件；它「以后要补」里说的「每一轮每一周还要重建一遍老比赛」，走的就是这一张调快的 `view`，这一张合了那一处自然跟着快，T294 不用等它。
2. **数是不是同一种数法**：「指纹」用附二脚本印的那一个（产物去掉带 `seconds` 的键以后的 SHA-256 前 16 位）；用时是墙上的钟，写明机器几核、旁边有没有别的在跑。正式模型当天那一批，照核对窗口平常的比法（逐字节）。
3. **实现者拿不拿得到同一份数据**：测试只用 `data/fixtures/` 和测试里自己拼的小库，不联网。整库那一遍（验收乙）归核对窗口。

## 验收标准

### 甲、交审以前（Codex）

1. 新测试 20 条全过（带上「怎么交」里那一个数的改动）。
2. 把改法逐处改坏，每一种都有测试抓住。审查窗口改坏 41 样，抓住 38 样；把 `3` 改成 `30` 以后再多抓住一样。剩下两样改了也出不了错，不用补：「只问判罚」时多给一份没人用的单子；去掉「先排好开球先后」那一步（库里的索引本来就按开球先后给）。
3. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。老测试一条不改；要改，逐条写明为什么。
4. PR 里贴：手上那份库，改前改后各跑一遍附二的脚本，场数、指纹、用时、内存（写明是哪一份库、机器几核）。**指纹一字不差。** 范围第 6 条确认的结果也写上。

### 乙、合并以前（核对窗口，断网，整库）

1. 正式模型 `t148-v1`、`t164-pre` 当天那一批，改前改后逐字节一样。
2. 附二的脚本（七样全开）改前改后各跑一遍：场数、指纹一样；**报各自多少秒、最高占多少内存**。这两个秒数就是「离 35 分钟还有多远」，照实写，超了也照实写。
3. 体检改前改后 `--compare`：逐项一样。
4. 对得上，在 PR 上写「可以合并」「每天的预测没变」。不看、不报准不准。

### 丙、合并以后（Claude 收）

- 确认班成功；正式模型的版本、参数指纹不变，和上一班同场比没有因为这张单变的；新模型那一步的用时从日志里读出来，和合并前几班对着写。
- 试算 `t164-pre` 和核对窗口合并前算的一样。回执。

## 以后要补（同时记在任务表 #228 的埋点）

- 改完以后剩下的大头是猜首发、读球员档案、每个月初重学一遍「机会值多少球」、积分表。整库上要是还嫌慢，下一步从这几样里挑；没写单，能省多少没量。
- 九万多场老比赛（T197-2）补进来以后，七样全开要多少秒，到时候请核对窗口在整库上再量一回；超了 35 分钟要在换上新模型以前解决。
- 小表共用只读这一条（范围第 5 条）现在靠文档和搜一遍管着，没有测试拦「往里写」。

## 试过的

- 审查窗口（断网，副本）：「现状」第 6 条的用时、内存、逐字节和逐格比；整套测试（主干 `0b46987633e804e36c7cb28d8ca11b2813023cac`＋附一）11,041 条全过；新测试 20 条；改坏 41 样抓住 38 样；和十张开着的 PR 两两试合。
- Claude（01-01 22:11，副本，断网）：附一 535 行，SHA-256 对得上；贴在主干 `43d06d7abedf81f4947649ed625d5a771e751167` 上，树是 `405ef4150c6420d45cbe849be7c33faa0a07ff82`，和审查窗口写的一样；6 个文件，加 374 减 31；`ruff check src tests`、`ruff format --check src tests` 过；`tests/test_history_single_rows.py`、`tests/test_history_repeats.py`、`tests/test_t63_fd_identity_quarantine.py`、`tests/test_t63_quarantine_boundaries.py`、`tests/test_t277_late_history.py` 五份 66 条全过；对了「现状」里的行号。用时、内存、逐字节、改坏那一遍、整套测试 Claude 没重做；附二的脚本 Claude 没跑过。

## 附一 参考改法（审查窗口写的；6 个文件，加 374 减 31；535 行，SHA-256 `8a176bebf515b2f6e1166790bb1845d8567d8657ad53392792359559e6f6afde`，末尾留一个换行；贴在主干 `43d06d7abedf81f4947649ed625d5a771e751167` 上）

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index a26442a..aaa3196 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -3943,6 +3943,11 @@ T261-1 读取历史时，首发名单和球员统计按接口比赛编号分别
 整页回执按上面的人在纠正后两边的归属来认，即使重复采回旧页、没有新增行也一样。
 教练所在的 `team` 行保持原样。
 
+`HistoryCorpus.view` 每次按截点取看得到的老比赛，单独站着的行只备一次。没有赛果关联、没有待核身份、
+没有判罚，竞彩行也没写着对应比赛的，只等自己的比分可知，到了截点抄一份给出去。
+其余的行仍按截点逐场重新挑。技术数据按同场成员、时钟和指标版本记着上一次取出的结果和它管到的前后两个时刻，
+中间没有新记录可知就直接用。给出去的行可以改，里面的统计、事件和教练小表是共用的，只读。
+
 换边前两边各自编号，模型和体检都从截点前可见的球员记录里先取后采到的，同一时刻再比版本号。
 完整指标口径按各球员选中的记录累加，一队不足 800 分钟就不读这队的球员统计。
 恰好 800 分钟照读，另一队独立判断。早期试验口径不设这道门槛。
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index c26c079..39505f9 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -9,6 +9,7 @@ from collections import defaultdict, deque
 from copy import copy
 from dataclasses import dataclass, replace
 from functools import cached_property, lru_cache
+from itertools import pairwise
 from math import isfinite
 from pathlib import Path
 
@@ -735,10 +736,26 @@ class _Schedule:
         return context
 
 
+def _met_again(rows):
+    """Where the same two teams stand again, in either order, within the hours looked at below."""
+    days, found = defaultdict(list), set()
+    for index, row in enumerate(rows):
+        teams = frozenset((row["home_id"], row["away_id"]))
+        days[teams].append((row["kickoff_utc"].value, index))
+    for meetings in days.values():
+        meetings.sort()
+        for (earlier, left), (later, right) in pairwise(meetings):
+            if later - earlier <= 2 * _3_HOURS.value:
+                found.update((left, right))
+    return found
+
+
 def _full_training_rows(rows):
     """Resolve same-score observations only after both scores are known at the fold."""
+    # Nearly every match stands alone: only these can share a group or be taken out below.
+    doubled = _met_again(rows)
     groups = defaultdict(list)
-    for row in rows:
+    for row in (rows[index] for index in sorted(doubled)):
         groups[row["home_id"], row["away_id"], row["kickoff_utc"]].append(row)
     excluded = set()
     previous = defaultdict(deque)
@@ -751,7 +768,7 @@ def _full_training_rows(rows):
                 excluded.update(((away, home, other), (home, away, kickoff)))
         previous[home, away].append(kickoff)
 
-    selected = []
+    selected = [row for index, row in enumerate(rows) if index not in doubled]
     for key, group in groups.items():
         if key in excluded:
             continue
@@ -895,10 +912,43 @@ class HistoryCorpus:
         self._event_page_loader = lambda: _read_event_pages(absence_root)
         self._absences = AbsenceHistory.read(session, root=absence_root) if with_absences else None
 
-    def _eligible_results(self, cutoff):
-        if self._results.empty:
-            return self._results
-        source = self._results
+    @cached_property
+    def _split_results(self):
+        """The rows that stand alone, each with its clock, the frame of all others, and its notes.
+
+        A link, an open identity question, a ruling or a football-data counterpart
+        makes a row depend on the cutoff. Any other row only waits for its own score.
+        """
+        results, tied = self._results, {entry.match_id for entry in self.awarded}
+        if results.empty:
+            return [], results, {}
+        # pandas copies these long lists at every step: hand them over where they are read.
+        notes = {key: value for key, value in results.attrs.items() if isinstance(value, list)}
+        overlaps = notes.get("pending_fd_identity_overlaps", ())
+        tied.update(key for left, right, _ in self._links for key in (left, right))
+        tied.update(row[key] for row in overlaps for key in ("match_id", "fd_candidate_id"))
+        results = results.copy(deep=False)
+        results.attrs = {key: value for key, value in results.attrs.items() if key not in notes}
+        dependent = results.match_id.isin(tied)
+        dependent |= results.source.eq("jc") & results.counterpart_id.notna()
+        alone = results[~dependent & (results.available_utc > results.kickoff_utc)]
+        rows = [self._shared(row) for row in alone.to_dict("records")]
+        for row in rows:
+            row["member_ids"] = (row["match_id"],)
+        return [(row["available_utc"].value, row) for row in rows], results[dependent], notes
+
+    def _shared(self, row):
+        """Point at the texts and clocks of the fixture table: do not keep a second copy."""
+        fixture = self._fixtures.get(row["match_id"], row)
+        for field in ("match_id", "source", "league", "kickoff_utc", "home", "away"):
+            if fixture.get(field) == row[field]:
+                row[field] = fixture[field]
+        return row
+
+    def _eligible_results(self, cutoff, source=None):
+        source = self._results if source is None else source
+        if source.empty:
+            return source
         # T126 may be absent during development. The formal replay is gated upstream.
         restore = getattr(availability, "restore_fd_counterpart_availability", None)
         if restore is not None:
@@ -956,25 +1006,25 @@ class HistoryCorpus:
         entries = {e.match_id: e for e in self.awarded if e.reason is None and e.score is not None}
         if awards_only and not entries:
             return [], []
-        visible = self._eligible_results(cutoff)
-        if visible.empty:
+        alone, rest, notes = self._split_results
+        at = utc(cutoff).value
+        selected = [] if awards_only else [dict(row) for clock, row in alone if clock < at]
+        visible = self._eligible_results(cutoff, rest)
+        if visible.empty and not selected:
             return [], []
         groups = _groups(self._fixtures, self._links, cutoff)
-        if visible.attrs.get("pending_fd_identity_overlaps"):
+        if notes.get("pending_fd_identity_overlaps"):
             representatives = {key: groups.get(key, (key,))[0] for key in visible.match_id}
+            visible.attrs = notes
             visible = exclude_pending_fd_overlaps(visible, groups=representatives, as_of=cutoff)
+            visible.attrs = {}
         if awards_only:
             members = {member for key in entries for member in groups.get(key, (key,))}
             visible = visible[visible.match_id.isin(members)]
         available = defaultdict(list)
         rulings = {}
-        selected = []
         for row in visible.to_dict("records"):
-            # The fixture table already holds these texts and clocks: do not keep a second copy.
-            fixture = self._fixtures.get(row["match_id"], row)
-            for field in ("match_id", "source", "league", "kickoff_utc", "home", "away"):
-                if fixture.get(field) == row[field]:
-                    row[field] = fixture[field]
+            self._shared(row)
             members = groups.get(row["match_id"], (row["match_id"],))
             # A link can predate the listed source's score. The link alone proves no ruling.
             if row["match_id"] in entries:
@@ -1079,6 +1129,45 @@ class HistoryCorpus:
         census_times.extend(seen for _, seen in api)
         return tuple(selected.values()), census, max(census_times, default=None)
 
+    @cached_property
+    def _kept_technical(self):
+        return {}
+
+    def _technical(self, members, cutoff, policy, **options):
+        """_add_technical for a row of these matches. Every reading shares it: never write to it.
+
+        It can change only when one of their records becomes known. Most matches have
+        long passed the last one, so a later cutoff finds the same.
+        """
+        key = members, policy, tuple(options.values())
+        since, until, fields = self._kept_technical.get(key, (0, 0, None))
+        at = cutoff.value
+        if fields is None or not since < at <= until:
+            clocks = self._technical_clocks(members, policy, options["metric_profile"])
+            index = bisect_left(clocks, at)
+            since = clocks[index - 1] if index else pd.Timestamp.min.value
+            until = clocks[index] if index < len(clocks) else pd.Timestamp.max.value
+            fields = {"member_ids": members}
+            self._add_technical(fields, cutoff, policy, **options)
+            del fields["member_ids"]
+            self._kept_technical[key] = since, until, fields
+        return fields
+
+    def _technical_clocks(self, members, policy, metric_profile):
+        """When each record of these matches becomes known, in order."""
+        observed = [self._statistics, self._events]
+        if metric_profile == FULL_METRIC_PROFILE:
+            observed += [self._full_statistics, self._full_coaches]
+        else:
+            observed.append(self._coaches)
+        items = [item for pages in observed for key in members for item in pages.get(key, ())]
+        clocks = {getattr(item, policy) for item in items} - {None}
+        if metric_profile == FULL_METRIC_PROFILE:
+            fixtures = {event.fixture_id for key in members for event in self._events.get(key, ())}
+            pages = (page for key in fixtures for page in self._event_pages.get(key, ()))
+            clocks.update(stamp for stamp, _ in pages)
+        return sorted(clock.value for clock in clocks)
+
     def _add_technical(
         self, row, cutoff, policy, *, extended_technical=False, metric_profile=LEGACY_METRIC_PROFILE
     ):
@@ -1281,7 +1370,7 @@ class HistoryCorpus:
         del blank["member_ids"]
         for row in rows:
             if any(member in pages for member in row["member_ids"] for pages in observed):
-                self._add_technical(row, cutoff, policy, **options)
+                row.update(self._technical(row["member_ids"], cutoff, policy, **options))
             else:
                 row.update(blank)
             if self._absences is not None:
diff --git a/src/zucai/predict/goal_pricing/known_schedule.py b/src/zucai/predict/goal_pricing/known_schedule.py
index fa6c839..576d89a 100644
--- a/src/zucai/predict/goal_pricing/known_schedule.py
+++ b/src/zucai/predict/goal_pricing/known_schedule.py
@@ -193,6 +193,7 @@ _SECTION_GROUP = re.compile(r"(?:group )?(?:north|south)(?:ern)?\s*-\s*(\d+)")
 _REPLAY = re.compile(r"\s+replays?$")
 
 
+@cache
 def _round_order(label):
     rank = _original_order(label)
     if rank is not None or not isinstance(label, str):
diff --git a/src/zucai/predict/goal_pricing/model.py b/src/zucai/predict/goal_pricing/model.py
index 1335b55..74e933d 100644
--- a/src/zucai/predict/goal_pricing/model.py
+++ b/src/zucai/predict/goal_pricing/model.py
@@ -304,7 +304,16 @@ def fit_earned_goals(rows, cutoff=None, *, extended=False, metric_profile=LEGACY
         else None
     )
     at = None if cutoff is None else utc(cutoff)
-    rows = rows if at is None else _visible(rows, at)
+    if at is not None:
+        # Most matches have no technical page, and nothing below reads them.
+        rows = _visible(
+            (
+                row
+                for row in rows
+                if row.get("stat_tier", "none") in STAT_TIERS or row.get("team_blank_counts")
+            ),
+            at,
+        )
     for row in rows:
         if blank_counts is not None:
             seen = row.get("team_blank_available_utc")
diff --git a/src/zucai/source_result_quarantine.py b/src/zucai/source_result_quarantine.py
index 42f25ab..2dfd219 100644
--- a/src/zucai/source_result_quarantine.py
+++ b/src/zucai/source_result_quarantine.py
@@ -1,5 +1,6 @@
 """Quarantine unresolved source overlaps without inferring identity or rewriting results."""
 
+from bisect import bisect_left
 from collections import defaultdict
 from datetime import timedelta
 from itertools import chain
@@ -24,28 +25,31 @@ def _legacy_fd_identity_overlaps(session, frame, identities, links):
         return []
     matches = list(session.scalars(select(Match).where(Match.league.in_(set(added.league)))))
     teams = {team.id: team for team in session.scalars(select(Team))}
-    by_team, claims = defaultdict(dict), defaultdict(set)
+    by_team, claims = defaultdict(list), defaultdict(set)
     proven = {key for edge in links for key in edge[:2]}
-    for row in matches:
+    kickoffs = {row.match_id: instant(row.kickoff_utc) for row in matches}
+
+    def kickoff(row):
+        return kickoffs[row.match_id]
+
+    for row in sorted(matches, key=kickoff):
         for team in (row.home_team_id, row.away_team_id):
-            by_team[row.league, team][row.match_id] = row
+            by_team[row.league, team].append(row)
     for match_id, counterpart in session.execute(
         select(Match.match_id, Match.counterpart_id).where(Match.counterpart_id.is_not(None))
     ):
         claims[counterpart].add(match_id)
 
     def neighbors(row):
-        candidates = {
-            **by_team[row.league, row.home_team_id],
-            **by_team[row.league, row.away_team_id],
-        }
-        when = instant(row.kickoff_utc)
-        return [
-            other
-            for other in candidates.values()
-            if other.match_id != row.match_id
-            and abs(instant(other.kickoff_utc) - when) <= timedelta(hours=3)
-        ]
+        found, hours = {}, timedelta(hours=3)
+        for team in (row.home_team_id, row.away_team_id):
+            games = by_team[row.league, team]
+            for other in games[bisect_left(games, kickoff(row) - hours, key=kickoff) :]:
+                if kickoff(other) > kickoff(row) + hours:
+                    break
+                found[other.match_id] = other
+        del found[row.match_id]
+        return list(found.values())
 
     wanted = set(added.match_id) & set(identities)
     pending = []
diff --git a/tests/test_history_single_rows.py b/tests/test_history_single_rows.py
new file mode 100644
index 0000000..ace39b9
--- /dev/null
+++ b/tests/test_history_single_rows.py
@@ -0,0 +1,235 @@
+"""What a reading prepares once gives each row what the long way gives, at every moment."""
+
+import random
+from copy import copy
+
+import pandas as pd
+import pytest
+from sqlalchemy import select
+
+from test_history_repeats import PROFILES
+from test_t63_fd_identity_quarantine import CHECKED
+from test_t63_fd_identity_quarantine import db as db
+from test_t142_history import KICKOFF, _coach, _event, _fixture, _stat
+from test_t142_history import db_session as db_session
+from zucai import source_result_quarantine
+from zucai.db import session_scope
+from zucai.models import Match
+from zucai.predict.availability import FD_REPLAY_RESTORED
+from zucai.predict.goal_pricing import history
+from zucai.result_source_links import record_result_link
+
+HOUR, TICK = pd.Timedelta(hours=1), pd.Timedelta(nanoseconds=1)
+END = KICKOFF + 2000 * HOUR
+
+
+@pytest.fixture
+def corpus(db_session):
+    def game(key, hour, known=3, *, turned=False, **kwargs):
+        kickoff = KICKOFF + hour * HOUR
+        match = _fixture(db_session, key, kickoff, available=kickoff + known * HOUR, **kwargs)
+        if turned:
+            match.home_team_id, match.away_team_id = match.away_team_id, match.home_team_id
+        return match
+
+    # One match in three sources. The proof for the third arrives after twelve hours.
+    fd = game("fd:E0:one", 0)
+    jc = game("jc:one", 0, counterpart=fd.match_id)
+    record_result_link(db_session, game("apif:1", 0), jc, KICKOFF + 12 * HOUR)
+    _stat(db_session, fd, "shots", "home", 20, 8, provider="fd")
+    _stat(db_session, db_session.get(Match, "apif:1"), "shots", "home", 30, 7)
+    # Its score was read twenty days late. The football-data clock brings it back.
+    game("jc:late", 100, 480, counterpart="fd:gone")
+    # One match alone: a correction, an event page that loses a row, and a coach.
+    alone = game("apif:2", 200)
+    for hours, value, version in ((3, 9, 1), (150, 11, 2)):
+        _stat(db_session, alone, "shots", "home", hours, value, version=version)
+    _stat(db_session, alone, "offsides", "away", 4, None)
+    _event(db_session, alone, 1, "home", 3, "Card", "Red Card", 60)
+    _event(db_session, alone, 2, "away", 3, "Goal", "Penalty", 20)
+    _coach(db_session, alone, "home", 5, 77)
+    game("apif:3", 300)
+    # Booked twice without a proof: the same score, and two different ones.
+    game("fd:E0:two", 400)
+    _coach(db_session, game("apif:4", 400, 9), "away", 48, 55)
+    game("fd:E0:three", 800)
+    game("apif:5", 800, goals=(0, 0))
+    # Turned round within six hours, and one second later than that.
+    game("apif:6", 500)
+    game("apif:7", 506, turned=True)
+    game("apif:8", 600)
+    game("apif:9", 606 + 1 / 3600, turned=True)
+    # A score known before the match is none.
+    game("apif:10", 700, -1)
+    game("apif:11", 710, 0)
+    db_session.flush()
+    corpus = history.HistoryCorpus(db_session)
+    first, second = (KICKOFF + hour * HOUR for hour in (203, 260))
+    corpus.__dict__["_event_pages"] = {
+        "2": [(first, frozenset({"event:1", "event:2"})), (second, frozenset({"event:2"}))]
+    }
+    return corpus
+
+
+def _long_way(corpus):
+    """Every row chosen anew and every page read anew, as if nothing had been prepared."""
+    twin = copy(corpus)
+    twin.__dict__["_split_results"] = [], corpus._results, corpus._results.attrs
+
+    def technical(members, cutoff, policy, **options):
+        row = {"member_ids": members}
+        corpus._add_technical(row, cutoff, policy, **options)
+        return row
+
+    twin._technical = technical
+    return twin
+
+
+def _moments(corpus):
+    """Each clock of the archive, and the instant at which it counts."""
+    pages = (corpus._statistics, corpus._full_statistics, corpus._events, corpus._full_coaches)
+    records = [item for page in pages for items in page.values() for item in items]
+    clocks = {getattr(item, policy) for item in records for policy in history.POLICIES}
+    clocks |= {stamp for page in corpus._event_pages.values() for stamp, _ in page}
+    clocks |= {
+        clock for name in ("kickoff_utc", "available_utc") for clock in corpus._results[name]
+    }
+    clocks |= {known for *_, known in corpus._links} | {END}
+    return sorted(at for clock in clocks if clock is not None for at in (clock, clock + TICK))
+
+
+def _text(rows):
+    # Only other modules read this mark, and only from frames of their own.
+    return [repr({k: v for k, v in row.items() if k != FD_REPLAY_RESTORED}) for row in rows]
+
+
+@pytest.mark.parametrize("options", PROFILES)
+@pytest.mark.parametrize("policy", history.POLICIES)
+def test_every_moment_in_any_order_reads_like_the_long_way(corpus, options, policy):
+    long_way, moments = _long_way(corpus), _moments(corpus)
+    expected = {at: _text(long_way.view(at, policy=policy, **options)) for at in moments}
+    shuffled = random.Random(1).sample(moments, len(moments))
+    for at in (*moments, *reversed(moments), *shuffled):
+        assert _text(corpus.view(at, policy=policy, **options)) == expected[at], at
+
+
+def test_no_reading_borrows_a_page_from_another_kind_of_reading(corpus):
+    long_way = _long_way(corpus)
+    for at in (KICKOFF + 260 * HOUR, END):
+        for policy in history.POLICIES:
+            for options in PROFILES:
+                rows = corpus.view(at, policy=policy, **options)
+                assert _text(rows) == _text(long_way.view(at, policy=policy, **options))
+
+
+def test_the_world_above_holds_what_it_promises(corpus):
+    alone, rest, _ = corpus._split_results
+    assert set(rest.match_id) == {"fd:E0:one", "jc:one", "apif:1", "jc:late"}
+    assert len(alone) == len(corpus._results) - len(rest) - 2
+    rows = {row["match_id"]: row for row in corpus.view(END, **PROFILES[-1])}
+    assert set(rows) == {"jc:one", "jc:late", "apif:2", "apif:3", "fd:E0:two", "apif:8", "apif:9"}
+    assert rows["fd:E0:two"]["member_ids"] == ("apif:4", "fd:E0:two")
+    assert rows["fd:E0:two"]["away_coach_id"] == 55
+    assert rows["apif:2"]["home_stats"]["shots"] == 11
+    assert rows["apif:2"]["home_events"]["red_minutes"] == ()
+
+
+@pytest.mark.parametrize("hours, lost", [(0, True), (6, True), (6 + 1 / 3600, False)])
+@pytest.mark.parametrize("turned", [False, True])
+def test_only_matches_of_two_teams_within_six_hours_are_compared(
+    corpus, monkeypatch, hours, lost, turned
+):
+    row = dict(home_id=1, away_id=2, kickoff_utc=KICKOFF, source="fd", available_utc=END)
+    row.update(match_id="fd:a", member_ids=("fd:a",), home_goals=1, away_goals=0)
+    other = dict(row, match_id="fd:b", member_ids=("fd:b",), kickoff_utc=KICKOFF + hours * HOUR)
+    other["home_goals"] = 2
+    if turned:
+        other["home_id"], other["away_id"] = 2, 1
+    strangers = [dict(row, match_id=f"fd:{n}", home_id=n) for n in (3, 4)]
+    expected = {"fd:3", "fd:4"} | (set() if lost and (turned or not hours) else {"fd:a", "fd:b"})
+    rows = [row, *strangers, other]
+    quick = history._full_training_rows([dict(row) for row in rows])
+    assert {row["match_id"] for row in quick} == expected
+    monkeypatch.setattr(history, "_met_again", lambda rows: set(range(len(rows))))
+    assert history._full_training_rows([dict(row) for row in rows]) == quick
+
+
+def test_a_page_is_read_again_only_when_one_of_its_records_becomes_known(corpus, monkeypatch):
+    read, add = [], history.HistoryCorpus._add_technical
+
+    def counted(self, row, *args, **options):
+        read.append(row["member_ids"])
+        return add(self, row, *args, **options)
+
+    monkeypatch.setattr(history.HistoryCorpus, "_add_technical", counted)
+    full = PROFILES[-1]
+    first = {row["match_id"]: row for row in corpus.view(END, **full)}
+    # The first reading tries one blank row, and the three matches with a page.
+    assert sorted(read) == [
+        (),
+        ("apif:1", "fd:E0:one", "jc:one"),
+        ("apif:2",),
+        ("apif:4", "fd:E0:two"),
+    ]
+    read.clear()
+    second = {row["match_id"]: row for row in corpus.view(END + 9000 * HOUR, **full)}
+    assert read == [()]
+    for key in ("jc:one", "apif:2", "fd:E0:two"):
+        assert first[key]["home_stats"] is second[key]["home_stats"]
+    # Before the correction this is another page. The other matches had no page yet, or the same.
+    corpus.view(KICKOFF + 300 * HOUR, **full)
+    assert read == [(), (), ("apif:2",)]
+
+
+def test_a_caller_that_writes_into_its_rows_cannot_reach_the_next_reading(corpus):
+    options = dict(with_schedule=False, **PROFILES[-1])
+    before = _text(corpus.view(END, **options))
+    for row in corpus.view(END, **options):
+        row.update(promotion_playoff=True, home_goals=99, member_ids=())
+    assert _text(corpus.view(END, **options)) == before
+
+
+@pytest.mark.parametrize("answer", [None, "different_match", "same_match"])
+def test_open_identity_questions_are_answered_like_the_long_way(db, answer):
+    with session_scope(db) as session:
+        corpus = history.HistoryCorpus(session)
+        notes, decided = corpus._results.attrs, CHECKED + HOUR
+        sides = [
+            (row["match_id"], row["fd_candidate_id"])
+            for row in notes["pending_fd_identity_overlaps"]
+        ]
+        assert {key for pair in sides for key in pair} <= set(corpus._split_results[1].match_id)
+        del corpus.__dict__["_split_results"]
+        if answer is not None:
+            decision = dict(decision=answer, decision_id="one", effective_utc=decided)
+            notes["cross_day_decisions"] = [dict(decision, match_ids=sides[0])]
+        long_way = _long_way(corpus)
+        for at in (*_moments(corpus), decided, decided + TICK):
+            assert _text(corpus.view(at)) == _text(long_way.view(at)), at
+        both = set(sides[0]) <= {row["match_id"] for row in corpus.view(decided + TICK)}
+        assert both is (answer == "different_match")
+
+
+def test_the_search_for_overlaps_reads_each_kickoff_once(db, monkeypatch):
+    read, instant = [], source_result_quarantine.instant
+
+    def counted(value):
+        read.append(value)
+        return instant(value)
+
+    with session_scope(db) as session:
+        frame = history.HistoryCorpus(session)._results
+        for n, old in enumerate(list(session.scalars(select(Match))) * 3):
+            # The archive holds them in any order: these earlier games are stored last.
+            fields = {column.name: getattr(old, column.name) for column in old.__table__.columns}
+            kickoff = pd.Timestamp(old.kickoff_utc) - pd.Timedelta(days=20 + n)
+            fields.update(match_id=f"fd:{n}", source="fd", kickoff_utc=kickoff.isoformat())
+            session.add(Match(**fields))
+        session.flush()
+        matches = list(session.scalars(select(Match)))
+        monkeypatch.setattr(source_result_quarantine, "instant", counted)
+        pending = source_result_quarantine._legacy_fd_identity_overlaps(
+            session, frame, dict.fromkeys(row.match_id for row in matches), []
+        )
+    assert {row["match_id"] for row in pending} == {"apif:1490585", "apif:1490596"}
+    assert len(read) == len(matches)
````

## 附二 量「七样全开」的脚本（审查窗口写的；77 行，SHA-256 `684b9503a555ac2a2e33261746d0210a75db62c17af47d396955b9c7ead1a2d4`，末尾留一个换行）

在要量的那棵树里断网跑：`PYTHONPATH=src python seven.py <仓库目录> <库文件> <出口.json>`。它从 `<仓库目录>` 里读数据分支 `bbdab5bf44597d0ee2ba04572e2c9085160a51a5` 上第 630 班（`53008500972-1`）那两天的预测批，所以那个提交要先取到本地。只印场数、指纹、用时、内存，不看得分。

````python
"""seven.py <仓库目录> <库文件> <出口.json>：第 630 班那 14 场，照每天那条路用「七样全开」的完整版算一遍。

在要量的那棵树里跑：PYTHONPATH=src python seven.py …。断网。不看得分，只印场数、指纹、用时、内存。"""
import hashlib
import json
import logging
import resource
import subprocess
import sys
import time
from pathlib import Path

from zucai.predict.base import utc
from zucai.predict.goal_pricing import formal
from zucai.predict.goal_pricing.technical import TechnicalInputs
from zucai.predict.goal_pricing.version_parameters import EXTRAS

logging.basicConfig(level=logging.WARNING)
repo, db, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
DATA, RUN = "bbdab5bf44597d0ee2ba04572e2c9085160a51a5", "53008500972-1"


def show(path):
    command = ["git", "-C", repo, "show", f"{DATA}:{path}"]
    return json.loads(subprocess.run(command, capture_output=True, check=True).stdout)


folders = [f"forecasts/{day}/{RUN}" for day in ("2027-01-01", "2027-01-02")]
batches = [show(f"{folder}/forecast.json") for folder in folders]
absences = {
    batch["batch_id"]: show(f"{folder}/absences.json")
    for folder, batch in zip(folders, batches, strict=True)
}
tables = ("match_stats", "match_lineups", "match_events", "match_injuries")
technical = TechnicalInputs("0" * 64, "0" * 64, dict.fromkeys(tables, 10**8))
document = json.loads(Path("data/model/goal_pricing_t164-pre.json").read_bytes())
document.update(model_version="t164-v1", metric_profile="full-v1")
document["parameters"].update(level_sd=0.5, home_sd=0.1, open_sd=0.1, national_sd=0.6)
document["selected_configuration"].update(
    personnel_mode="expected",
    use_absence_counts=False,
    widen=True,
    draws=True,
    motivation=3,
    extras=list(EXTRAS),
)
parameters = dict(
    document=document,
    sha256=hashlib.sha256(json.dumps(document, sort_keys=True).encode()).hexdigest(),
)


def clean(value):
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items() if "seconds" not in str(k)}
    return [clean(item) for item in value] if isinstance(value, list) else value


start = time.time()
done, documents = formal.build_formal_batches(
    db,
    batches,
    RUN,
    technical=technical,
    code_sha="a" * 40,
    requested_version="t164-v1",
    generated_utc=utc(batches[0]["as_of_utc"]),
    absences=absences,
    version_parameters=parameters,
)
seconds = round(time.time() - start)
result = clean(dict(batches=done, docs=documents))
raw = json.dumps(result, sort_keys=True, ensure_ascii=False).encode()
rows = [row for batch in result["batches"].values() for row in batch["predictions"]]
print(sum(row.get("status") == "predicted" for row in rows), "场，指纹", hashlib.sha256(raw).hexdigest()[:16])
print(seconds, "秒，内存", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "MB")
out.write_bytes(raw)
````
