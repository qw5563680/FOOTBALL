# T282 补采不白占位子：快到下一档不放行，后面有人等马上让

## 来源

- 审查窗口 12-31 看出来的两处：任务表 #228 的评论 8234912306（让路让得太晚）、#615 的评论 8244250276（放行放得太松）。小毛病清单 C154，「上线前修」（小）。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

## 大白话

往库里写东西，一回只能一班写，别的排队等。日报出完以后补数据的那一趟（补采），有两种情形占着位子、一条都没问：

1. **快到下一档了还放它进来。** 它开工先要解包，十三到十七分钟；离下一档只剩 20 分钟又得收工。所以离下一档三十来分钟才开工的，一条也问不了。
2. **后面已经有人排队，它也要先解包、理一遍**，真要问的时候才看见有人等，让出来。

改成：离下一档 40 分钟以内就不放行；开工头一件事先看一眼有没有人排队，有就马上走。它没做的事，后面那一趟会全做一遍，不丢东西。

每天的预测一个数不变，不多问接口，不花钱。

## 怎么交

- 做的人：Codex，哪个窗口先空哪个做。分支 `codex/T282-tail-slots`，一个 PR，标题 `【AI交接】T282: 补采不白占位子`。
- 审查：DeepSeek；合并前核对：核对窗口。不改工作流文件，不碰 `data/`，能整个退回。
- 要改的文件：`src/zucai/stats_tail.py`、`src/zucai/cloud_stats.py`、`docs/ARCHITECTURE.md` 两处；新测试 `tests/test_t282_tail_slots.py`，旧测试改两条（见范围第 4 条）。
- **和别的单子撞不撞**（Claude 拿参考补丁试的）：T228（#615）也改 `docs/ARCHITECTURE.md`，不在同几行，谁先谁后都贴得上；T278 也改 `cloud_stats.py`，不在同几行，它的参考补丁接在本单后面贴得上。
- 合并以后不用单独派确认运行：不在出预测那条路上。`cloud_stats.py` 每天的链里也用（`daily` 那条命令，步骤不变），头一班定时的链顺带看一眼它照常跑完；补采看后面头几趟（验收丙）。

## 现状（主干 `60d7e21441f4d335c2470c50a7417f4c79132249`）

| 处 | 现在怎么做 | 白占过几回 |
| --- | --- | --- |
| 放行（`stats_tail.py` 第 252–264 行 `admit`） | 离下一档 20 分钟以上就放行 | 最近 60 趟里 2 趟：12-25 17:17（运行 51761611762，占了 18.6 分钟）、12-31 10:07（52883769524，23.5 分钟） |
| 让路（`cloud_stats.py` 第 197–208 行） | 先还原库，后面每一步动手前才看排队 | 12-11 以来 12 趟，合起来占了 272 分钟：运行 48873293756、49486008415、49890430889、50783770364、51642728975、51776415228、51986862958、52140461921、52286212735、52577353333、52734118201、52817269005 |

- 这 14 趟的日志里都写着「请求 0」。哪几趟是审查窗口找出来的；占了几分钟、请求是不是 0，Claude 照 GitHub 上的起止时刻和日志又数了一遍，一样。
- 从开工到能问头一条要多久，Claude 量了三趟：13、16、17 分钟（运行 52834592442、52883769524、52817269005），其中还原技术数据占 10、11、13 分钟。加上离下一档 20 分钟就收工，离下一档 33 到 37 分钟才开工的都问不了，所以取 40 分钟。

## 范围（参考改法见附一、附二，可以直接用）

1. **放行**：`admit` 里两处「离下一档 20 分钟」改成 40 分钟，写成一个有名字的数；没放行时的那句话改成「距下一班不超过 40 分钟」。
2. **让路**：补采（`tail`）开工，先看一次排队，再还原库。
   - 后面有写数据的运行在等：马上结束，算成功，请求 0；步骤的状态照写，摘要里写「结束状态：有其他数据写入在排队」，日志写一行。不还原库，不开附件库，不发布。
   - 查不出来（断线、回错）：照常往下走，和现在一样，由后面每一步自己停。
   - 到点、满 240 分钟、额度不够：这一步不管，照旧由后面停。
   - 每天那条链里的采集（`daily`）和手动补（`backfill`）一步不变。
3. **文档**：`docs/ARCHITECTURE.md` 说放行那一句、说停止条件第 4 条那一处。
4. **测试**：新文件照附二（2 条）。旧测试只许改两条：
   - `tests/test_t172_tail_admission.py` 的 `test_clock_is_checked_after_source_completion_and_other_writers_block`：时刻换成 40 分钟那条线，再加一句「差一秒就放行」；
   - `tests/test_t141_people_tail.py` 的 `test_normal_entry_only_enables_people_in_tail`：它那个假客户端不会答排队，加一行。

## 不做

- 不改「离下一档 20 分钟就不再问」那条线，不改 240 分钟、1,000 次、每 50 次看一回排队。
- 不改谁先谁后的排队规矩，不改工作流文件，不改看门狗几点查。
- 不碰模型、赔率；BET 保持禁用；开发环境不发真实请求。

## 验收标准

**甲、Codex 交审时**

1. `tests/test_t282_tail_slots.py` 和 `tests/test_t172_tail_admission.py` 贴改前、改后各一遍：换成新测试、程序没改的时候 34 条里 3 条不过，改完全过（Claude 跑的）。
2. 旧测试除了范围第 4 条那两条，一条不改、全过。整套看自动检查；`ruff check src tests`、`ruff format --check src tests` 不报错。

**乙、合并前核对（核对窗口，断网）**

1. 整套测试没过的 0。
2. 把参考改法逐处改坏，每一种都有测试抓住。Claude 改坏 8 种，全抓住了：放行改回 20 分钟；放行改成 41 分钟；开工不看排队；查不出来也走人；先解包再看排队；让出来却记成失败；让出来不写状态；摘要不写原因。脚本 `trial-scripts/T282/breaks.py`。
3. 写明「每天的预测没变」：改的两个程序文件不在出预测那条路上；每天采集用的 `daily` 那条命令，步骤和先后不变。

**丙、合并以后（Claude）**

1. 头一回两趟补采挨着：前面那趟几分钟内让出来，日志里有「技术数据没有开始：有其他数据写入在排队」；后面那趟照常问。
2. 头一回离下一档不到 40 分钟：放行检查写「距下一班不超过 40 分钟」，没有开工。
3. 平常那一趟：照常开工、照常问，收工的原因照写；合并以后头一班定时的链，采集技术数据那一步照常跑完。前两样看到 01-20 还没碰上，写明「没碰上」，不挡回执。

## 以后要补

- 补采离下一档 20 分钟就收工，可 GitHub 的定时班常常晚几个钟头才来（小毛病清单 C45），中间那段空着没用上。眼下卡住的是每天能问多少次，不是时间：第 236 趟就是问到给别的任务预留的 2,500 次才停的。哪天变成时间不够用，再单独商量。

## 没试过的

- 真的在 GitHub 上让出来（测试里的排队是假装的）。
- 整套测试：Claude 只跑了和补采有关的 34 份、628 条，全过。

## 附一：程序和文档的参考改法（主干 `60d7e214`；围栏里的内容连同末尾那个换行，SHA-256 `cbbeb703a1af655ef8785dc10164011787c03f4eb3314292a4c3a0dc93eddcb5`）

让路那一段是审查窗口写的（评论 8234912306），放行那一段是 Claude 照它的意思写的。附一、附二一起贴上去，树是 `8fbdff4beccc8784cfe8fe1b404fb610983db918`。

```diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 767353f..bde6a97 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -1377,7 +1377,8 @@ T181 按正式球队编号核对跨来源同场证据，同赛事、主客方向
 
 手动入口先从 GitHub 核实源运行属于本仓库、每日工作流和 `main`，且原始 `actor` 为 `github-actions[bot]`。
 源运行尚未结束时最多等 10 分钟，查询间隔至少 15 秒。摘要记录查询次数，到时仍未结束则不放行。
-两个入口都要求整条链符合原有规则并确实跑过日报，距下一定时班超过 20 分钟，且没有其他写数据运行排队。
+两个入口都要求整条链符合原有规则并确实跑过日报，距下一定时班超过 40 分钟，且没有其他写数据运行排队。
+解包要 13 到 17 分钟，距下一定时班 20 分钟又要停止提问，再晚放行几乎问不了，只占着写入的位子。
 入口按源运行的原始 `actor` 分流。同一源运行号和同一次 attempt 最多放行一次。手动入口的采集只接受本次补采尝试的放行结果。
 采集仍单独进入 `write-football-feed-data`，`queue: max` 保留其他已在等待的写入。技术表结构和保存点数据格式不变。
 补采只处理较早场次。每批从检查排队、准备发出第一次请求时计时，满 15 分钟或 600 次请求，先到为准，在响应处理完成后保存。
@@ -1396,6 +1397,7 @@ T181 按正式球队编号核对跨来源同场证据，同赛事、主客方向
 2. 已运行 240 分钟，工作流任务上限 270 分钟。
 3. 当天剩余 API-Football 配额不足 1,000 次。
 4. 每个小批次开始前检查排队。检测到其他数据写入等待或无法核实队列时停止。
+   采集步骤开工先查一次，已有其他写入等待就立即结束，不解包也不发布，由排在后面的运行接着做。查不出来照常往下走。
 5. HTTP 429、现有请求限额或配额等原有停止条件。
 
 续采复用 `stats-backfill` 的恢复、Release 校验与分支发布。补采状态属于独立运行，已结束的每日链的结果和发布时间持续可追溯。
diff --git a/src/zucai/cloud_stats.py b/src/zucai/cloud_stats.py
index efcc91f..fc9be63 100644
--- a/src/zucai/cloud_stats.py
+++ b/src/zucai/cloud_stats.py
@@ -194,8 +194,6 @@ def main(argv=None):
         selection = plan(args.leagues, args.seasons, endpoints, now)
         if args.command == "daily" and "index" in selection["endpoints"]:
             raise ValueError("daily 不额外请求索引页；fd 只复用本次已下载文件")
-        if not args.db.exists():
-            restore_feeds(args.archive, args.db)
         budget = None
         if args.command == "tail":
             if not set(selection["endpoints"]) <= set(defaults["tail"].split(",")):
@@ -206,6 +204,20 @@ def main(argv=None):
             budget = TailBudget(
                 datetime.fromtimestamp(started, UTC), lambda: queue_waiting(client, run_id)
             )
+            if budget.before_batch(datetime.now(UTC), 1_000) == "queued":
+                # The run behind can do all of this. Unpacking first would hold it up for nothing.
+                report = {
+                    "status": "complete",
+                    "requests": 0,
+                    "mode": "tail",
+                    "tail_stop": "queued",
+                }
+                write_outputs(report)
+                write_summary(report)
+                LOG.info("技术数据没有开始：%s", STOP_LABELS["queued"])
+                return 0
+        if not args.db.exists():
+            restore_feeds(args.archive, args.db)
         release = ReleaseStore()
         charge = (
             confirmed_fixture_charge()
diff --git a/src/zucai/stats_tail.py b/src/zucai/stats_tail.py
index 77f8dda..11d2897 100644
--- a/src/zucai/stats_tail.py
+++ b/src/zucai/stats_tail.py
@@ -18,6 +18,9 @@ ADMISSION_MARKER = "Record accepted tail admission"
 DISPATCH_WAIT = 600
 POLL_INTERVAL = 15
 CHECKPOINT_REQUESTS = 600
+# Unpacking takes 13 to 17 minutes and questions stop 20 minutes before the next daily slot.
+# A tail admitted later than this asks next to nothing and only keeps other writers waiting.
+ADMISSION_MARGIN = timedelta(minutes=40)
 CHECKPOINT_INTERVAL = timedelta(minutes=15)
 STOP_LABELS = {
     "next_daily": "距下一班不到 20 分钟",
@@ -251,9 +254,9 @@ def admit(client, event_name, event, repository, run_id, *, clock, monotonic, sl
 
     try:
         now = clock()
-        deadline = next_daily(now) - timedelta(minutes=20)
+        deadline = next_daily(now) - ADMISSION_MARGIN
         if now >= deadline:
-            return False, "距下一班不超过 20 分钟", polls
+            return False, "距下一班不超过 40 分钟", polls
         if not daily_source(client, {"workflow_run": source}):
             return False, "来源不是已跑过日报的整条每日链", polls
         if event_name == "workflow_dispatch" and _already_admitted(client, source):
@@ -261,7 +264,7 @@ def admit(client, event_name, event, repository, run_id, *, clock, monotonic, sl
         if queue_waiting(client, run_id):
             return False, STOP_LABELS["queued"], polls
         if clock() >= deadline:
-            return False, "距下一班不超过 20 分钟", polls
+            return False, "距下一班不超过 40 分钟", polls
     except (OSError, ValueError, KeyError, TypeError):
         return False, "无法核实每日链或排队状态，未安排补采", polls
     return True, "已核实整条每日链完成，允许补采", polls
```

## 附二：测试（算法同上，SHA-256 `62efc581efca913c84df949dc0bda33f23815232354707891072d2ee526342a1`）

```diff
diff --git a/tests/test_t141_people_tail.py b/tests/test_t141_people_tail.py
index b5d4e24..426d873 100644
--- a/tests/test_t141_people_tail.py
+++ b/tests/test_t141_people_tail.py
@@ -335,6 +335,7 @@ def test_normal_entry_only_enables_people_in_tail(batch, monkeypatch, command, e
     monkeypatch.setenv("GITHUB_RUN_ID", "123")
     monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
     monkeypatch.setattr(cloud_stats, "actions_client", lambda: object())
+    monkeypatch.setattr(cloud_stats, "queue_waiting", lambda client, run_id: False)
     monkeypatch.setattr(cloud_stats, "ReleaseStore", lambda: release)
     # The archive is already restored. Routing uses a local dependency.
     monkeypatch.setattr(
diff --git a/tests/test_t172_tail_admission.py b/tests/test_t172_tail_admission.py
index 8fd8ff7..00cea0e 100644
--- a/tests/test_t172_tail_admission.py
+++ b/tests/test_t172_tail_admission.py
@@ -163,8 +163,11 @@ def test_ineligible_daily_source_is_rejected(changes, digest, manual):
 
 def test_clock_is_checked_after_source_completion_and_other_writers_block():
     client = _Actions(statuses=["in_progress", "completed"])
-    clock = _Clock(datetime(2026, 12, 8, 2, 19, 45, tzinfo=UTC))
-    assert _admit(client, clock=clock) == (False, "距下一班不超过 20 分钟", 2)
+    clock = _Clock(datetime(2026, 12, 8, 1, 59, 45, tzinfo=UTC))
+    assert _admit(client, clock=clock) == (False, "距下一班不超过 40 分钟", 2)
+    client = _Actions(statuses=["in_progress", "completed"])
+    clock = _Clock(datetime(2026, 12, 8, 1, 59, 44, tzinfo=UTC))
+    assert _admit(client, clock=clock) == (True, "已核实整条每日链完成，允许补采", 2)
     client = _Actions()
     client.waiting = [{"id": 321}]
     assert _admit(client) == (False, "有其他数据写入在排队", 1)
diff --git a/tests/test_t282_tail_slots.py b/tests/test_t282_tail_slots.py
new file mode 100644
index 0000000..ac1b9b2
--- /dev/null
+++ b/tests/test_t282_tail_slots.py
@@ -0,0 +1,53 @@
+"""A tail with another write waiting behind it must leave before unpacking anything."""
+
+import json
+
+import pytest
+
+from zucai import cloud_stats
+
+
+def _start(monkeypatch, tmp_path, waiting):
+    steps = []
+    for name, value in (
+        ("GITHUB_ACTIONS", "true"),
+        ("GITHUB_EVENT_NAME", "workflow_run"),
+        ("GITHUB_RUN_ID", "235"),
+        ("GITHUB_REF", "refs/heads/main"),
+        ("GITHUB_OUTPUT", str(tmp_path / "output")),
+        ("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md")),
+    ):
+        monkeypatch.setenv(name, value)
+
+    def queue_waiting(client, run_id):
+        steps.append(("queue", run_id))
+        return waiting(len(steps))
+
+    def restore(archive, database):
+        steps.append("restore")
+        raise ValueError("local fixture: the test ends here")
+
+    monkeypatch.setattr(cloud_stats, "actions_client", object)
+    monkeypatch.setattr(cloud_stats, "queue_waiting", queue_waiting)
+    monkeypatch.setattr(cloud_stats, "restore_feeds", restore)
+    monkeypatch.setattr(cloud_stats, "ReleaseStore", lambda: pytest.fail("附件库不该打开"))
+    argv = ["tail", "--archive", "missing", "--db", str(tmp_path / "new.db"), "--run-id", "235-1"]
+    return cloud_stats.main(argv), steps
+
+
+def test_a_waiting_write_ends_the_tail_before_it_unpacks_anything(monkeypatch, tmp_path):
+    code, steps = _start(monkeypatch, tmp_path, lambda _: True)
+    assert (code, steps) == (0, [("queue", 235)])
+    assert (tmp_path / "output").read_text(encoding="utf-8") == (
+        f"status=complete\nreason_codes={json.dumps([])}\n"
+    )
+    summary = (tmp_path / "summary.md").read_text(encoding="utf-8")
+    assert "API 请求 0" in summary and "结束状态：有其他数据写入在排队" in summary
+
+
+def test_an_empty_or_unreadable_queue_changes_nothing(monkeypatch, tmp_path):
+    def unreadable(_):
+        raise OSError("local fixture: no answer")
+
+    for waiting in (lambda _: False, unreadable):
+        assert _start(monkeypatch, tmp_path, waiting) == (1, [("queue", 235), "restore"])
```
