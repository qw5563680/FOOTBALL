# T292 每周成绩单到点没出的，哪一班都补得出来；往季对数不再虚惊

## 来源

- 小毛病清单 C57（每周成绩单只有周五那个定时班才出，定时一迟到、不来，这一期就没有）。
- 审查窗口 01-01 18:05 读程序、在真数据的副本上试过，写了参考改法和 17 条测试（[#228 的评论 8278563290](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8278563290)）。第二处（往季对数虚惊）是它 01-01 17:56 那份日报上头一回看到的。下面的用时、场数、季数是审查窗口量的，我没重量；我核过的写在「试过的」。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它让每周那张成绩单（四样各自和竞彩赔率、闭眼基线、正式模型比）每周都出得来、出的时候那一周已经过完；让日报里官方积分榜对数那一句不再因为并队喊「新冒出对不上」。

每天的预测一个数不变；不问接口，不花钱，不碰 `data/`，不改表，不改工作流文件。

## 大白话

1. **每周成绩单现在只有周五上午那个定时班才出。** 定时班迟到、没来，这一期就没有了。01-01 是周五，几班都是手动派的，到 18:05 还没有这一期。
2. **另一头也有毛病**：程序只看「今天是不是周五」，不看这一周过完没有。12-11 那一期是周五凌晨出的，离中午 12 点收口还差十个钟头，漏了 10 场，后来也没重出。
3. **改成**：每一班都要走的记分那一步，算完看一眼最近一个**过完的**周五有没有成绩单，没有就出。「过完」按周五 16:00（北京时间）算：12 点收口，再等四个钟头让最后几场踢完、采回来。当天没有班，下一班补。没出成只写日志，记分照样发布。
4. **往季对数虚惊**：日报里「往季新冒出 2 季对不上」其实是老毛病（英冠 22/23、25/26，官方扣过分的那几支、那几分），只是 #646 并了队、咱们这边的队号换了，程序把它当成新的。这一句会挂八天；第二张球队名单要并四百多支，还会再冒一回。改成只认官方那一边的队号，外加咱们这边有几支。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T292-weekly-card-due`，一个 PR，标题 `【AI交接】T292: 每周成绩单到点没出的补出来，往季对数不再虚惊`。
- 审查：DeepSeek；合并前核对：核对窗口。不改工作流文件，不碰 `data/`，不改表，能整个退回。
- 要改的文件：`src/zucai/scoreboard/command.py`、`src/zucai/scoreboard/weekly.py`、`src/zucai/standings_weekly.py`；`README.md`、`docs/ARCHITECTURE.md` 各一处；新测试 `tests/test_weekly_card_due.py`；`tests/test_t225_weekly_standings.py` 加几条。
- 合并以后跟一次 `operation=scoreboard`（只动记分和日报的，不跑整条链），能和挨着合的共用。
- 填空档的小单。大考的试跑和真跑中间别合。

## 现状（主干 `ebc1b225f7fd646d1bf87ef6b2f7ba7db4640d29`）

1. `.github/workflows/football-feeds.yml` 第 1501 到 1503 行：「Generate weekly scorecard for the first Friday slot」这一步只在定时 `40 2 * * *` 那一班跑。第 1474 行的输出 `weekly_scorecard` 本来就认两处给的路径：这一步的，和记分那一步（`steps.score`）的。**所以这张单不用动工作流文件。**
2. `src/zucai/scoreboard/command.py` 第 533 到 547 行：`--scheduled` 时只看北京时间今天是不是周五（第 537 行 `day.weekday() != 4`），是就出，不看这一周收口了没有；出完往 `GITHUB_OUTPUT` 写 `weekly_scorecard=`。
3. `src/zucai/scoreboard/weekly.py`：`_cutoff(day)`（第 82 行）是这一期的收口时刻，`_known_cards`（第 311 行）读已经出过的。
4. `src/zucai/standings_weekly.py` 第 139 到 142 行 `_signature`：认「这一季对不上的是不是老毛病」时，把官方那一边和咱们这一边的队号都算进去。咱们这边并了队、队号一换，就当成新的。

## 范围（参考改法见附一，可以直接用）

1. `weekly.py` 加一个「该出哪一期」的函数：最近一个过完的周五（周五 16:00 北京时间以后才算过完，以前就往前推一周）；这一期已经出过就返回空。
2. `command.py`：平常的记分（不带 `--as-of`、不带回放天数）算完以后问一下「该出哪一期」，有就出，照旧往 `GITHUB_OUTPUT` 写 `weekly_scorecard=`。**没出成只写一行日志，记分照样成功、照样发布。**
3. `--scheduled` 也改成问同一个函数（到点还没出的才出）；`--period-end`、`--reissue` 照旧。
4. `standings_weekly.py` 的 `_signature`：只认结论、官方那一边的队号、咱们这一边有几支。
5. `README.md`、`docs/ARCHITECTURE.md` 讲每周成绩单什么时候出的那两句照实改。
6. 测试：新文件管第 1–3 条（没到 16:00 不出、到了头一次记分出、出过不再出、当天没班下一班补、没出成记分照样成功、回放和指定时刻的记分不出）；`tests/test_t225_weekly_standings.py` 加「并队换了咱们的队号不算新的；官方那边换了、咱们这边支数变了算新的」。

## 不做

- 不改工作流文件（定时那一步留着，出过了它就不再出）。
- 不改成绩单里算什么、怎么比、样子；不重出 12-11 那一期（要不要重出另外问所有者）。
- 不改官方积分榜对数怎么比、差多少算对不上，只改「是不是老毛病」怎么认。
- 不动日报别的字，不动预测、账本。
- 01-01 这一期不用另派：还没有的话，这张装上以后头一次记分自己补出来（到 01-08 16:00 以前，「最近一个过完的周五」都是 01-01）。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会和别的单子改到同一个文件**：审查窗口试过，开着的 #642、#644、#647、#650、#654、#655、#658、#659、#660 各自先合进去，参考改法都贴得上（它的话，我没重试）。我对着主干查的：T289、T290、T291 三张单子都不碰 `scoreboard/`、`standings_weekly.py`。
2. **数法**：「一期」用期末那个周五的日期叫（`scoreboard/weekly/<期末日期>.md`）。「过完」= 北京时间周五 16:00 以后。
3. **实现者拿不拿得到同一份数据**：测试只用合成的小存档，拿得到。真存档上的试算归核对窗口。

## 验收标准

### 甲、交审以前（Codex）

1. `python -X utf8 -m pytest tests/test_weekly_card_due.py tests/test_t225_weekly_standings.py tests/test_t144_weekly_scorecard.py` 全过；全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。
2. `tests/test_t225_weekly_standings.py` 新加的头一条，不带第 4 条的改法必须失败；贴出来。
3. 老测试 `tests/test_t144_weekly_scorecard.py` 一条不改；要改，逐条写明为什么。
4. PR 里写明和参考改法不一样的地方、为什么。

### 乙、合并以前（核对窗口，断网，副本）

1. 拿一份没有最近那一期成绩单的存档副本，把时刻放在那个周五 16:00 以后，跑一次平常的记分：出了那一期；再跑一次：不再出。把时刻放在 16:00 以前：出的是上一期（上一期已经有就不出）。
2. 同一份存档、同一个时刻：记分别的产出（记分板、账本、明细）主干和这个头逐字节一样；只多成绩单那两个文件。
3. 成绩单出不成的时候（比如把它要读的一个文件拿走）：记分照样成功，日志里有那一行。
4. 拿 #646 前后两班真的对数结果（`scoreboard/standings/check.json`）过一遍：没有一季再被当成新的；另造一季官方那边真换了队的：照样算新的。
5. 每天的预测变没变，写明（应当没变：这两处都不在出预测那条路上）。对得上，在 PR 上写「可以合并」「每天的预测没变」。

### 丙、合并以后（Claude 收）

1. 确认的那一次记分成功；该出的那一期在数据分支 `scoreboard/weekly/` 里（`.md` 和同名 JSON 两个文件）；不该出的时候没多出。周五出的，当天日报顶上有那一行；别的日子补出来的，日报上没有（日报那一行只在周五给，T144 定的，这张单不改），只看那两个文件在不在。
2. 合并后头一个周五 16:00 以后的头一班：出了这一期，只出一次。
3. 日报里「往季新冒出…对不上」那一句没有再因为并队出现（第二张球队名单装上以后再看一眼）。

## 以后要补（同时记进任务表 #228 的埋点）

- 12-11 那一期漏了 10 场，没重出。要不要重出，问所有者。
- 01-01 这一期：不用另派，装上以后头一次记分自己补出来；就是丙第 1 条要看的那一期。

## 试过的

- 审查窗口（断网；数是审查窗口的，我没重跑）：`bbdab5bf` 那份存档的副本上出 2027-01-01 这一期用了 62 秒、最高 827 MB，再问一回就不出了；库里 2026 年周五 10 点以后开球的竞彩比赛只有 1 场；两班真的对数结果 180 季，没有一季再被当成新的；成绩单那一处改坏 14 种抓住 13 种，剩一种是等价的；碰到记分、日报的 132 份测试 2,082 条全过；附一在主干 `3b54f920f7e61e6e522b009fda7f1c2c0262d84b`（#650 进去以后）上也贴得上，树 `70c7c0c5e6a95fbfb0b0644de18597e1dac82850`。
- 我（01-01 18:07，断网，草稿副本）：附一的 SHA-256 对得上；在主干 `ebc1b225f7fd646d1bf87ef6b2f7ba7db4640d29` 上贴完的树是 `c55bfb704019f54b9284d36b71a559e8e78c648a`（和审查窗口写的一样）；`ruff check`、`ruff format --check` 过；甲 1 里三份测试文件 54 条全过；「现状」四条的行号对过。
- 我没试的：真存档上出成绩单；乙里那几样；全套测试。

## 附一 参考改法（审查窗口写的；7 个文件，加 204 减 13；321 行，SHA-256 `a30831ade37f263347fa84f7631d7f545f5ac11e9befbeea9416919b0a7e3704`，末尾留一个换行）

在主干 `ebc1b225f7fd646d1bf87ef6b2f7ba7db4640d29` 上 `git apply` 贴得上。

````diff
diff --git a/README.md b/README.md
index 9c0d02d..9b3ce75 100644
--- a/README.md
+++ b/README.md
@@ -918,7 +918,7 @@ T164-1 由审查者在合并后从 main 手动运行 Football cloud feeds，选
   即使任务成功且赛果更新到了今天，赛程失败也不能把旧赛程与旧赔率当作今日数据；旧归档无分阶段状态时沿用原判断。
 - `operation=scoreboard`：只用现有冻结预测和归档赛果计算记分板，不采集、不训练；`days` / `slot` 不影响此操作。
   早晚定时运行及手动 predict 后也会运行记分板；预测失败仍可结算旧批次，整个工作流取消时不运行。
-  北京时间周五 10:40 班次在记分后另出一次每周成绩单。`options={"weekly_end":"YYYY-MM-DD"}`
+  北京时间周五 16:00 以后头一次记分时另出每周成绩单，哪一班都行，当天没有班就下一班补出。`options={"weekly_end":"YYYY-MM-DD"}`
   只补出指定周五的成绩单，另加 `"weekly_reissue":true` 时把新版另存，原版保留。
 - `operation=digest`：只读取现有冻结预测和记分板，重新生成并推送北京当日摘要；采集、训练和记分板计算均跳过。
   `days` / `slot` 不影响此操作；早晚定时以及手动 predict / scoreboard 后自动推送。
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 8fe3e81..4407c16 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -847,7 +847,8 @@ T154 在暂存区恢复通过才能发布，磁盘写入失败即中止发布。
 `outcome_log_loss_difference`，缺这一项就留空，命中按猜主胜算。场数不齐时，先看同场比较。
 
 四个玩法共同场次的 Log Loss 差按北京比赛日整块重抽样 2,000 次，固定种子。不到 30 场时只报场数。
-每周五早班按当时的记分截点出 `scoreboard/weekly/<期末日期>.md` 和同名 JSON。JSON 记录同批次证据、
+北京时间每周五 16:00 以后头一次记分，按当时的记分截点出 `scoreboard/weekly/<期末日期>.md` 和同名 JSON，
+不论是定时还是手动的班。当天没有班，下一次记分补出。没出成只写日志，不影响记分。JSON 记录同批次证据、
 选用的报价时刻、冻结文件和场次清单哈希。重复运行保留已有版，重出另存 `-2`、`-3` 并保留旧版。
 上期正式模型与赔率的损失差从已有 JSON 读取，落在本期 95% 区间外才说比上期好或差。
 北京时间周五，成绩单发布后每班日报顶部都链接当天的成绩单。
diff --git a/src/zucai/scoreboard/command.py b/src/zucai/scoreboard/command.py
index efc029e..0cb7ff5 100644
--- a/src/zucai/scoreboard/command.py
+++ b/src/zucai/scoreboard/command.py
@@ -496,6 +496,16 @@ def run(archive: Path, *, as_of=None, replay_days=None):
     return summary
 
 
+def _weekly_card(archive, day, *, reissue=False):
+    from zucai.scoreboard import weekly
+
+    path = weekly.run(archive, day, reissue=reissue)
+    if output := os.environ.get("GITHUB_OUTPUT"):
+        relative = path.relative_to(archive.resolve()).as_posix()
+        with Path(output).open("a", encoding="utf-8") as stream:
+            stream.write(f"weekly_scorecard={relative}\n")
+
+
 def main():
     parser = argparse.ArgumentParser(description=__doc__)
     parser.add_argument("command", choices=["run", "weekly"])
@@ -508,7 +518,7 @@ def main():
     )
     weekly_date = parser.add_mutually_exclusive_group()
     weekly_date.add_argument("--period-end", help="每周成绩单的北京时间周五日期")
-    weekly_date.add_argument("--scheduled", action="store_true", help="周五早班出每周成绩单")
+    weekly_date.add_argument("--scheduled", action="store_true", help="到点还没出的那一期才出")
     parser.add_argument("--reissue", action="store_true", help="保留旧版，另存带序号的成绩单")
     parser.add_argument("--dispatch-options", help=argparse.SUPPRESS)
     args = parser.parse_args()
@@ -526,6 +536,13 @@ def main():
                 parser.error(str(exc))
         if day is None:
             run(args.archive, as_of=args.as_of, replay_days=args.replay_days)
+            if args.as_of is None and args.replay_days is None:
+                # The scores are stored by now. A card that fails is left to the next run.
+                try:
+                    if day := weekly.due(args.archive):
+                        _weekly_card(args.archive, day)
+                except Exception:
+                    LOG.exception("每周成绩单没出成，记分不受影响，下一次记分再出")
             return
     else:
         if args.dispatch_options is not None or not (args.period_end or args.scheduled):
@@ -533,8 +550,8 @@ def main():
         if args.scheduled:
             if args.reissue:
                 parser.error("--reissue 须指定 --period-end")
-            day = datetime.now(UTC).astimezone(weekly.BEIJING).date()
-            if day.weekday() != 4:
+            day = weekly.due(args.archive)
+            if day is None:
                 return
         else:
             try:
@@ -544,8 +561,4 @@ def main():
         reissue = args.reissue
     if args.as_of is not None or args.replay_days is not None:
         parser.error("weekly 使用现有记分截点，不接受 --as-of / --replay-days")
-    path = weekly.run(args.archive, day, reissue=reissue)
-    if output := os.environ.get("GITHUB_OUTPUT"):
-        relative = path.relative_to(args.archive.resolve()).as_posix()
-        with Path(output).open("a", encoding="utf-8") as stream:
-            stream.write(f"weekly_scorecard={relative}\n")
+    _weekly_card(args.archive, day, reissue=reissue)
diff --git a/src/zucai/scoreboard/weekly.py b/src/zucai/scoreboard/weekly.py
index fe1d7bb..1396492 100644
--- a/src/zucai/scoreboard/weekly.py
+++ b/src/zucai/scoreboard/weekly.py
@@ -43,6 +43,8 @@ from zucai.sources.sporttery import BEIJING
 LOG = logging.getLogger(__name__)
 DIRECTORY = "scoreboard/weekly"
 STEM = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})(?:-([2-9]|[1-9][0-9]+))?")
+# By then the last matches of the week are over and a run that scores has collected them.
+READY = timedelta(hours=4)
 
 
 def parse_day(value):
@@ -327,6 +329,16 @@ def _known_cards(root, day):
     return max_sequence, _read_card(root, key)
 
 
+def due(archive, now=None):
+    """Return the newest Friday whose week is over and still has no card, else None."""
+    now = instant(now or datetime.now(UTC))
+    day = now.astimezone(BEIJING).date()
+    day -= timedelta(days=(day.weekday() - 4) % 7)
+    if now < _cutoff(day) + READY:
+        day -= timedelta(days=7)
+    return None if _known_cards(_path(Path(archive), DIRECTORY), day)[0] else day
+
+
 def _read_card(root, stem):
     key = STEM.fullmatch(stem)
     if not key:
diff --git a/src/zucai/standings_weekly.py b/src/zucai/standings_weekly.py
index b5be8af..9ac225c 100644
--- a/src/zucai/standings_weekly.py
+++ b/src/zucai/standings_weekly.py
@@ -137,9 +137,8 @@ def model_tables(database, cutoff):
 
 
 def _signature(row):
-    return row["outcome"], *(
-        sorted(team["team_id"] for team in row[side]) for side in ("official", "ours")
-    )
+    # Our own numbers change when two records of one club are merged. The provider's stay.
+    return row["outcome"], sorted(team["team_id"] for team in row["official"]), len(row["ours"])
 
 
 def mark_history(report, previous, source, now):
diff --git a/tests/test_t225_weekly_standings.py b/tests/test_t225_weekly_standings.py
index b6f97b5..3081029 100644
--- a/tests/test_t225_weekly_standings.py
+++ b/tests/test_t225_weekly_standings.py
@@ -228,6 +228,31 @@ def test_weekly_digest_and_old_changes(tmp_path):
     assert not weekly.digest(tmp_path / "empty", now)
 
 
+@pytest.mark.parametrize(
+    "official,ours,known",
+    [
+        ([10], [5], True),  # Two records of the club are merged and our number changes.
+        ([12], [4], False),
+        ([10, 11], [4, 6], False),
+        ([10], [4, 6], False),
+    ],
+)
+def test_a_merged_club_is_no_new_difference_of_a_past_season(official, ours, known):
+    def past(official, ours):
+        sides = dict(official=official, ours=ours)
+        return result("只差积分", "2025") | {
+            side: [{"team_id": number} for number in numbers] for side, numbers in sides.items()
+        }
+
+    now = utc("2027-01-02T00:00Z")
+    source = report(page(A), at=now)
+    before, after = report(past([10], [4])), report(past(official, ours))
+    weekly.mark_history(before, None, source, now - timedelta(days=7))
+    weekly.mark_history(after, before, source, now)
+    (row,) = after["seasons"]
+    assert row["original"] is known and ("notice_utc" in row) is not known
+
+
 def test_workflow_steps_are_bounded_and_independent_of_first_friday():
     workflow = (Path(__file__).parents[1] / ".github/workflows/football-feeds.yml").read_text()
     apis = workflow.split("\n  apis:", 1)[1].split("      - name: Publish verified data")[0]
diff --git a/tests/test_weekly_card_due.py b/tests/test_weekly_card_due.py
new file mode 100644
index 0000000..ab3252b
--- /dev/null
+++ b/tests/test_weekly_card_due.py
@@ -0,0 +1,141 @@
+"""The week's card comes with the first scoring after the week is over, whichever run that is."""
+
+import hashlib
+import sys
+from datetime import UTC, datetime
+
+import pytest
+
+from test_t144_weekly_scorecard import FRIDAY, _files
+from test_t144_weekly_scorecard import weekly_archive as weekly_archive
+from zucai.scoreboard import command, weekly
+
+CARD = f"{weekly.DIRECTORY}/{FRIDAY}.md"
+
+
+@pytest.fixture
+def clock(monkeypatch):
+    """Stop the clock of both modules at a given UTC instant."""
+
+    def at(value):
+        class Stopped(datetime):
+            @classmethod
+            def now(cls, tz=None):
+                return cls.fromisoformat(value).replace(tzinfo=UTC).astimezone(tz)
+
+        for module in (command, weekly):
+            monkeypatch.setattr(module, "datetime", Stopped)
+
+    return at
+
+
+@pytest.fixture
+def scoreboard(weekly_archive, monkeypatch, tmp_path):
+    """Run the command as the workflow does and return the card it hands to the digest."""
+    archive, _ = weekly_archive
+    output = tmp_path / "github-output"
+    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
+
+    def call(*options):
+        output.write_text("")
+        monkeypatch.setattr(sys, "argv", ["scoreboard", *options, "--archive", str(archive)])
+        command.main()
+        return output.read_text().removeprefix("weekly_scorecard=").strip()
+
+    return call
+
+
+def made(archive, *days):
+    """Store an earlier card, with no more in it than the next one reads."""
+    root = archive / weekly.DIRECTORY
+    root.mkdir(parents=True, exist_ok=True)
+    empty = {"comparisons": {"formal_odds": {"difference": None}}}
+    for day in days:
+        text = b"card"
+        card = dict(
+            schema_version=1,
+            revision=1,
+            period_end_beijing=day,
+            period={"markets": dict.fromkeys(weekly.POOLS, empty)},
+            markdown_sha256=hashlib.sha256(text).hexdigest(),
+        )
+        weekly._write_pair(root, day, text, card)
+
+
+@pytest.mark.parametrize(
+    "now,cards,expected",
+    [
+        ("2026-11-06T07:59:59", ["2026-10-30"], None),
+        ("2026-11-06T08:00:00", ["2026-10-30"], FRIDAY),
+        ("2026-11-06T08:00:00", ["2026-10-30", FRIDAY], None),
+        # A slot of Thursday that GitHub starts at 01:15 on Friday in Beijing.
+        ("2026-11-05T17:15:00", ["2026-10-30"], None),
+        # No run on Friday: any later one makes up for it, until the next week is over.
+        ("2026-11-06T18:00:00", ["2026-10-30"], FRIDAY),
+        ("2026-11-09T04:00:00", [], FRIDAY),
+        ("2026-11-13T07:59:59", ["2026-10-30"], FRIDAY),
+        ("2026-11-13T08:00:00", [FRIDAY], "2026-11-13"),
+    ],
+)
+def test_the_newest_finished_week_without_a_card_is_due(tmp_path, now, cards, expected):
+    made(tmp_path, *cards)
+    found = weekly.due(tmp_path, now + "+00:00")
+    assert (found and found.isoformat()) == expected
+
+
+def test_the_first_scoring_after_the_week_makes_its_card_once(weekly_archive, scoreboard, clock):
+    archive, _ = weekly_archive
+    made(archive, "2026-10-30")
+    before = _files(archive / weekly.DIRECTORY)
+    clock("2026-11-06T05:10:00")
+    assert scoreboard("run") == ""
+    assert _files(archive / weekly.DIRECTORY) == before
+    clock("2026-11-06T10:30:00")
+    assert scoreboard("run", "--dispatch-options", '{"slot":"late"}') == CARD
+    stored = _files(archive / weekly.DIRECTORY)
+    assert {path.name for path in stored.keys() - before.keys()} == {
+        f"{FRIDAY}.md",
+        f"{FRIDAY}.json",
+    }
+    # Neither the next run nor the step for the scheduled slot makes another one.
+    clock("2026-11-06T14:00:00")
+    assert scoreboard("run") == scoreboard("weekly", "--scheduled") == ""
+    assert _files(archive / weekly.DIRECTORY) == stored
+
+
+def test_the_scheduled_slot_waits_for_the_end_of_the_week(weekly_archive, scoreboard, clock):
+    archive, _ = weekly_archive
+    made(archive, "2026-10-30")
+    clock("2026-11-05T18:24:00")  # 02:24 on Friday in Beijing.
+    assert scoreboard("weekly", "--scheduled") == ""
+    clock("2026-11-06T09:50:00")
+    assert scoreboard("weekly", "--scheduled") == CARD
+
+
+@pytest.mark.parametrize(
+    "options", [("--as-of", "2026-11-06T10:00:00+00:00"), ("--replay-days", "3")]
+)
+def test_looking_back_makes_no_card(weekly_archive, scoreboard, clock, monkeypatch, options):
+    monkeypatch.setattr(command, "run", lambda *args, **kwargs: None)
+    clock("2026-11-06T10:30:00")
+    assert scoreboard("run", *options) == ""
+    assert not (weekly_archive[0] / weekly.DIRECTORY).exists()
+
+
+def test_a_card_that_fails_leaves_the_scores_and_comes_with_the_next_run(
+    weekly_archive, scoreboard, clock, monkeypatch, caplog
+):
+    archive, _ = weekly_archive
+    clock("2026-11-06T10:30:00")
+    load = weekly._load
+
+    def broken(*args):
+        raise OSError("offline disk failure")
+
+    monkeypatch.setattr(weekly, "_load", broken)
+    assert scoreboard("run") == ""
+    assert "每周成绩单没出成" in caplog.text and "offline disk failure" in caplog.text
+    assert '"as_of_utc": "2026-11-06T10:30:00' in (archive / "scoreboard/summary.json").read_text()
+    assert not _files(archive / weekly.DIRECTORY)
+    monkeypatch.setattr(weekly, "_load", load)
+    assert scoreboard("run") == CARD
````
