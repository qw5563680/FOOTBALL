# T304 大考里「看谁转走了」：同一个人同一个答案只算一遍

## 来源

- 任务表埋点里 12-24 那一条（[#498](https://github.com/qw5563680/FOOTBALL/pull/498)，T212）：新模型每算一周慢一成左右，慢在猜首发，「另开一张小单把猜首发调快」，排在最后一次回放之前。这一张是那张小单的头一块。写单以前先量过：核对窗口 2027-01-03 00:00 把用时贴在 [#228 的评论 8310741448](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8310741448)（主干 `3121ffa9ad65b2f531fd1688faeff04378a83036`，数据 `cade92fb610a4e2b10daf85d51a00bceb4c7b715` 还原的整库，断网，一台 4 核机器）。下面的秒数都是它量的，Claude 没重量。
- 量出来和原来想的不一样，照实写：
  - **每天的 `t164-pre` 试算一回都不猜首发**（它的配置按缺几个人算）。猜首发只有大考用的完整版才走。所以这一张省的是大考的时间，不是每天那条链的时间。
  - 完整版（七样附加项全开）出一批 38 场共 1,397.6 秒，猜首发合起来 328.8 秒，占 23.5%。猜首发里最大的两块是「写每队的依据」121.4 秒、「看谁转走了」72.9 秒。
  - 「看谁转走了」（`TransferHistory.gone`）叫了 298,401 次，底下 `_last_move` 叫了 6,651,340 次；开着函数统计量的那一遍里，`_last_move` 连里头叫的占 118.2 秒（那一遍猜首发一共 558.6 秒，比真跑慢，只看比例）。
- 它帮我们比赔率多知道什么：**不多知道什么。** 这一张一个数都不改，只让大考少等一点。

## 大白话

大考里给每支队猜首发的时候，要先问「这几个人里谁已经转走了」。现在每问一次，程序都把这个人的转会记录从头翻一遍。同一个人、同一家俱乐部，只要中间没有新的转会消息进来，答案是不会变的。这一张让程序把答案记住：消息没变就直接用，消息变了才重翻。算出来的东西一个字都不许变。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T304-last-move-memo`，一个 PR，标题 `【AI交接】T304: 大考里看谁转走了，同一个答案只算一遍`。
- **今天的主干上就能开工，不用等别的 PR。**
- 审查：DeepSeek；合并前核对：核对窗口。不改任何存下来的东西，能整个退回。
- 要改的文件两个：`src/zucai/predict/goal_pricing/t263_transfers.py`（只动 `TransferHistory`），新测试文件 `tests/test_t304_last_move_memo.py`。要动别的文件，在 PR 里写明为什么。附一是参考改法，可以直接用；和附一不一样的地方在 PR 里写明为什么。
- 合并以后跟一班 `operation=daily`，能和挨着合的共用（每天那条链会读转会名单、引这个文件；核对窗口量的是它不猜首发，走不走 `_last_move` 没单独量，所以照「改到那条路」的办）。
- **大考的试跑和真跑中间别合。**

## 现状（行号照主干 `3121ffa9ad65b2f531fd1688faeff04378a83036`）

1. `src/zucai/predict/goal_pricing/t263_transfers.py` 第 144–160 行 `_last_move(player, club, at)`：每叫一次，先在整张名单里找到这个人的那几行（第 150 行 `np.searchsorted`），切出来转成列表（第 152 行 `.tolist()`），留下 `at` 以前就知道的行（每行第 5 个数是「哪一刻起知道」，比的是严格小于），再按转会那一天一组一组看，得出这个人在这家俱乐部最后一次进出：哪一天、是来还是走、从哪来。返回的是一个三元组或者空。
2. 谁叫它：只有同一个文件里两处。`gone`（第 168 行起，第 181 行）给每个「离开过这家俱乐部、又在最近比赛名单上」的人叫一次；`evidence`（第 195 行起，第 211 行）给每个新来的人叫一次。再往外，叫这两个函数的有两处：`t164_expected_lineup.py` 第 544 行（`_gone`）和第 750 行（`evidence`）；体检那条路 `health_inputs.py` 第 458–459 行（`_transfers`）。（2027-01-03 更正：头一版写「别处没有」，漏了体检那一处，DeepSeek 审 [#688](https://github.com/qw5563680/FOOTBALL/pull/688) 时查出来的；做法和验收不变，验收乙第 4 条本来就核体检。）
3. 名单装进来以后不再变：`_moves`、`_men` 只在 `_load`（第 99 行起）里赋值。`truncated`（第 137 行起）切一份「某一刻以前就知道的」副本，也是走 `_load` 重新装。`src/zucai/predict/goal_pricing` 下面没有把这个对象整个复制或者序列化的地方（`git grep` 查过 `pickle`、`deepcopy`、`__getstate__`、`__reduce__`，一处没有）。
4. 所以同一个人、同一家俱乐部，答案只跟着「`at` 以前这个人有几行已经知道」变：两条消息之间的任何一刻来问，留下来的行是同一批，答案也是同一个。这就是能记住的道理。

## 范围

1. `_last_move` 记住答案。每个 `TransferHistory` 对象自己记自己的：
   - 一个人的那几行只切一次、转一次列表；同时把这几行「哪一刻起知道」排好序存着。
   - 答案按（人，俱乐部，`at` 以前这个人有几行已经知道）记。数「有几行」用 `bisect_left`：正好在某一行「知道」的那一刻来问，那一行**不算**已经知道，和现在第 152 行的严格小于是一回事。
   - 记下来的答案就是原来那段逐行看的程序算出来的，那段程序一个字不改，只是挪成一个单独的函数。
2. 切出来的副本（`truncated`）不许用原件记下的答案，原件也不许用副本的。最简单的做法是把两个记东西的字典放在 `_load` 里建。
3. 名单里没有的人照旧返回空，不报错。
4. 别的函数（`gone`、`_movers`、`evidence`、`_played_before`、`read`、`_load` 里别的行）这一张**可以不动**。Codex 量过以后觉得同一个文件里还有能照同样道理记住的（比如 `_movers`），可以一起做，条件是：每加一处，都有一条「新旧两种算法在随机名单上逐个对答案」的测试，都写进 PR 的「和附一不一样的地方」。

## 不做

- 不改任何算出来的数：首发猜的谁、依据里的每一个数、回执、日志里的数，改前改后逐字节一样。
- 不动 `t164_expected_lineup.py`、`t263_on_pitch.py`、`t164_context.py`、`t164_players.py`、`t164_replay.py`（后面四张在审的大考单子正改着其中几个）。「写每队的依据」那 121.4 秒、「出当天的数」那 675 秒，等核对窗口再往下拆了另出单。
- 不开多进程，不加新的依赖，不用会跨对象共用的全局缓存（`functools.lru_cache`、`cache` 挂在方法上都算）。
- 不动 `tests/test_t263_transfers.py`（[#676](https://github.com/qw5563680/FOOTBALL/pull/676) 正改着它）。新测试自己带造数据的小函数，不从那个文件里引。
- 不碰赔率，不动工作流文件和 `data/`。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会和别的单子改到同一个文件**：在审的五张（#647、#676、#679、#681、#687）Claude 01-03 零点过后用接口列过文件，没有一张动 `t263_transfers.py`；动 `tests/test_t263_transfers.py` 的只有 #676，所以新测试不碰它、也不引它。
2. **数法**：上面的秒数有两种。带秒表真跑的（1,397.6、328.8、72.9、121.4）是实数；开着函数统计的（558.6、118.2、次数）比真跑慢，只能看比例和次数。两种别混着比。
3. **实现者拿不拿得到同一份数据**：对不对只靠合成的小名单就能验（附一的测试就是）。快了多少要整库才量得出：Codex 手上有副本就量，写明是哪一份；没有就写「没量」，由核对窗口在验收乙量。

## 验收标准

### 甲、交审以前（Codex）

1. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。老测试一条不改。
2. 新测试至少有这三条（附一里就是这三条），先在没改的主干上只放测试跑一遍，把没过的输出贴出来：
   - 随机造 20 份名单（有晚到的消息、同一天好几行、同一刻知道好几行、名单里没有的人），每一份把每个人、每家俱乐部、每一条消息前后（早一个钟头、早一纳秒、正好、晚一纳秒、晚一个钟头）都问到，打乱次序问三遍，每一个答案都和「改以前那段程序」当场重算的一样。
   - 两条消息之间问四回，只真算一回；消息多了一条再问，才多算一回；换一家俱乐部问，另算。
   - 原件先问热了，切一份早一点的副本来问同一个问题，答案是副本自己的；回头再问原件，答案还是原来的。
3. 把改法逐处改坏，至少五处，每一处写明是哪条测试抓住的。要有这几样：记的时候不带俱乐部；不带「已经知道几行」；正好在那一刻来问也算知道（`bisect_right`）；「哪一刻起知道」不排序；副本和原件共用答案。
4. PR 里写两个数：整库上「看谁转走了」那一段改前改后各多少秒（手上有副本才量，写明哪一份）；多占多少内存（同上）。

### 乙、合并以前（核对窗口，断网；能和别的一起核）

1. 和量用时那一回同一份整库、同一批 38 场、同一个完整版：改前改后各出一遍，**预测、依据、回执逐字节一样**。
2. 「看谁转走了」那一段和整批各用了多少秒，改前改后各写一个数。**少不到三成也不算不过**，照实写，Claude 看值不值得留。
3. 程序最多占多少内存，改前改后各写一个数。多出来超过 200 MB 就停下来说（[#681](https://github.com/qw5563680/FOOTBALL/pull/681) 那一张正在给大考省内存）。
4. 当天那一批正式预测、`t164-pre` 改前改后各出一遍，逐字节一样；体检改前改后一个数不差。
5. 对得上，在 PR 上写「可以合并」「每天的预测没变」。

### 丙、合并以后（Claude 收）

- 跟的那一班 `operation=daily` 成功，预测出齐，正式模型和参数指纹没变。回执里写核对窗口量出来的前后秒数。
- 任务表埋点里 12-24 那一条补一句：转会这一块做完了，快了多少（核对窗口量的数）；「写每队的依据」「出当天的数」等再拆。

## 以后要补（同时记在任务表 #228 的埋点）

1. **猜首发剩下的大头没动**：「写每队的依据」121.4 秒（场上打得好坏、转会的依据在这里算）、「候选人备特征」31.1 秒。等后面四张在审的大考单子进了主干，再看要不要出单。
2. **完整版最大的一块是「出当天的数」675 秒（48%）**，这一回没往下拆。核对窗口说再跑半个钟头能拆，Claude 在任务表上请它拆；拆出来再定出不出单。
3. **记下来的答案会占内存**：一个人问过几种情形就记几条，整场大考下来有多少条，这一张靠验收乙量。要是量出来多，就给它加一个顶（比如换折的时候清掉）。

## 试过的

Claude 01-03 凌晨在主干 `3121ffa9ad65b2f531fd1688faeff04378a83036` 的副本上断网试的，只用合成数据，没碰整库：

- 附一装得上，合出来的树 `0d22f27cb65f4f1e2f5ae21f8040ccdd9a813f09`。`ruff check src tests`、`ruff format --check src tests` 都过。
- 新测试 3 条全过。只放测试、不放程序：败 1 条（只算一回那条，主干上没有那个单独的函数），过 2 条（另两条比的就是改以前的算法，主干上本来就该过；它们管的是改了以后别走样）。
- 提到转会、猜首发的测试文件 17 份（连新的那一份）一起跑：340 条全过。整套测试写单时还在跑，结果记在任务表给 Codex 的那一行。
- 改坏五处，每一处都被抓住：

  | 改坏的 | 哪条测试抓住 |
  | --- | --- |
  | 记的时候不带俱乐部 | 三条都败 |
  | 不带「已经知道几行」 | 逐个对答案那条、只算一回那条 |
  | 正好在那一刻来问也算知道 | 逐个对答案那条、只算一回那条 |
  | 「哪一刻起知道」不排序 | 逐个对答案那条 |
  | 副本和原件共用答案 | 三条都败 |

- **没试的**：整库上快了多少、多占多少内存（Claude 不跑整库，归核对窗口）；记住以后每次还要花的那一点查字典的时间有没有把省下的吃掉，也要整库才看得出。

## 附一 参考改法（Claude 写的；2 个文件，加 143 减 2；177 行，SHA-256 `01a6c3cca06187970b97712df0ddf9c1f80462caa6e8eb7ec063b5270f0446aa`，含末尾换行；贴在主干 `3121ffa9ad65b2f531fd1688faeff04378a83036` 上）

```diff
diff --git a/src/zucai/predict/goal_pricing/t263_transfers.py b/src/zucai/predict/goal_pricing/t263_transfers.py
index cfe4d3e..ddd815f 100644
--- a/src/zucai/predict/goal_pricing/t263_transfers.py
+++ b/src/zucai/predict/goal_pricing/t263_transfers.py
@@ -5,6 +5,7 @@ known: the day after the transfer date, or later when the project saw it later.
 """
 
 import sqlite3
+from bisect import bisect_left
 from collections import Counter, defaultdict
 from contextlib import closing
 from functools import cache
@@ -103,6 +104,8 @@ class TransferHistory:
             self._teams[number].append(team)
         self._moves = moves
         self._men = moves[:, 0].copy()
+        # T304: each man's rows are read once, and an answer is kept for as long as it holds.
+        self._rows, self._answers = {}, {}
         self._leavers, self._newcomers = (
             table[np.lexsort(table.T[::-1])].T.copy()
             for table in (moves[moves[:, column] > 0][:, [column, 1, 0]] for column in (2, 3))
@@ -147,9 +150,21 @@ class TransferHistory:
         His rows of one day are one move. A club he both joins and leaves that day is a stop
         on the way. Two destinations say that he left, not where he plays.
         """
-        begin, end = np.searchsorted(self._men, (player, player + 1))
+        if player not in self._rows:
+            begin, end = np.searchsorted(self._men, (player, player + 1))
+            rows = self._moves[begin:end].tolist()
+            self._rows[player] = rows, sorted(row[4] for row in rows)
+        rows, known = self._rows[player]
+        # Between two moments at which a row of his became known, nothing he is asked changes.
+        key = player, club, bisect_left(known, at)
+        if key not in self._answers:
+            self._answers[key] = self._scan(rows, club, at)
+        return self._answers[key]
+
+    @staticmethod
+    def _scan(rows, club, at):
         last = None
-        rows = (row for row in self._moves[begin:end].tolist() if row[4] < at)
+        rows = (row for row in rows if row[4] < at)
         for day, group in groupby(rows, key=itemgetter(1)):
             origins, targets = map(set, zip(*(row[2:4] for row in group), strict=True))
             left, joined = origins - targets - {0}, targets - origins - {0}
diff --git a/tests/test_t304_last_move_memo.py b/tests/test_t304_last_move_memo.py
new file mode 100644
index 0000000..86bcf3b
--- /dev/null
+++ b/tests/test_t304_last_move_memo.py
@@ -0,0 +1,126 @@
+"""T304: a man's last move is worked out once for as long as the answer holds."""
+
+from datetime import timedelta
+from itertools import groupby
+from operator import itemgetter
+from random import Random
+
+import numpy as np
+
+from zucai.predict.base import utc
+from zucai.predict.goal_pricing.t263_transfers import TransferHistory
+
+NUMBERS = ((1, 100), (2, 200), (3, 200))
+CLUBS = (100, 200, 300, 400)
+DAYS = [f"2024-0{month}-{day:02d}" for month in range(1, 7) for day in (1, 9, 17, 25)]
+HOUR = 3600 * 10**9
+
+
+def move(player, date, origin, target, *, known=None):
+    """One stored row. It is known the day after the move unless the test says otherwise."""
+    known = known or (utc(f"{date}T00:00Z") + timedelta(days=1)).isoformat()
+    return player, date, origin, target, known, 0
+
+
+def plain(history, player, club, at):
+    """The scan as it stood before T304, every time from the stored rows."""
+    begin, end = np.searchsorted(history._men, (player, player + 1))
+    last = None
+    rows = (row for row in history._moves[begin:end].tolist() if row[4] < at)
+    for day, group in groupby(rows, key=itemgetter(1)):
+        origins, targets = map(set, zip(*(row[2:4] for row in group), strict=True))
+        left, joined = origins - targets - {0}, targets - origins - {0}
+        if club in left:
+            last = day, False, None
+        elif joined == {club}:
+            last = day, True, min(left) if len(left) == 1 else None
+    return last
+
+
+def _list(seed):
+    """Moves with everything that makes the order matter: late news, shared days, shared hours."""
+    random = Random(seed)
+    stamps = [
+        f"2024-0{month}-{day:02d}T{hour:02d}:00:00Z"
+        for month in (2, 4, 7)
+        for day in (3, 20)
+        for hour in (0, 12)
+    ]
+    rows = []
+    for player in range(1, 9):
+        for _ in range(random.randint(0, 9)):
+            origin, target = random.choice((0, *CLUBS)), random.choice((0, *CLUBS))
+            known = random.choice((None, None, *stamps))
+            rows.append(
+                move(player, random.choice(DAYS), origin or None, target or None, known=known)
+            )
+    random.shuffle(rows)
+    return rows
+
+
+def _moments(history):
+    known = sorted(set(history._moves[:, 4].tolist()))
+    return sorted(
+        {at + step for at in known for step in (-HOUR, -1, 0, 1, HOUR)} | {0, known[-1] * 2}
+    )
+
+
+def test_every_answer_is_the_plain_scan_whatever_was_asked_before():
+    for seed in range(20):
+        history = TransferHistory(_list(seed), NUMBERS)
+        questions = [
+            (player, club, at)
+            for player in range(0, 10)  # Two of them are not on the list at all.
+            for club in (*CLUBS, 500)
+            for at in _moments(history)
+        ]
+        for order in range(3):
+            Random(seed * 10 + order).shuffle(questions)
+            for player, club, at in questions:
+                assert history._last_move(player, club, at) == plain(history, player, club, at), (
+                    seed,
+                    player,
+                    club,
+                    at,
+                )
+
+
+def test_an_answer_is_worked_out_once_until_more_is_known(monkeypatch):
+    early, late = utc("2024-03-02T00:00Z").value, utc("2024-05-02T00:00Z").value
+    history = TransferHistory(
+        [move(7, "2024-03-01", 100, 200), move(7, "2024-05-01", 200, 300)], NUMBERS
+    )
+    scans = []
+    scan = TransferHistory._scan
+    monkeypatch.setattr(
+        TransferHistory, "_scan", staticmethod(lambda *args: scans.append(args[1:]) or scan(*args))
+    )
+    day = utc("2024-03-01T00:00Z").value // (24 * HOUR)
+    for at in (
+        early + 1,
+        early + HOUR,
+        late - HOUR,
+        late,
+    ):  # A row known at ``late`` is not yet known.
+        assert history._last_move(7, 200, at) == (day, True, 100)
+    assert len(scans) == 1
+    assert history._last_move(7, 200, late + 1)[1] is False and len(scans) == 2
+    assert history._last_move(7, 100, late + 1) == (day, False, None) and len(scans) == 3
+    assert history._last_move(7, 200, early) is None and len(scans) == 4
+    for at in (early + 1, late, late + 1, early):
+        history._last_move(7, 200, at)
+    assert len(scans) == 4
+
+
+def test_a_cut_copy_never_borrows_an_answer():
+    late = utc("2024-05-02T00:00Z").value
+    history = TransferHistory(
+        [move(7, "2024-03-01", 100, 200), move(7, "2024-05-01", 200, 300)], NUMBERS
+    )
+    after = history._last_move(7, 200, late + HOUR)
+    assert after[1] is False
+    cut = history.truncated("2024-04-01T00:00Z")
+    assert cut._last_move(7, 200, late + HOUR)[1] is True
+    assert cut._last_move(7, 300, late + HOUR) is None
+    assert history._last_move(7, 200, late + HOUR) == after
+    assert history._last_move(7, 300, late + HOUR)[1] is True
```
