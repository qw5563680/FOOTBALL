# T248 比赛改了日子重踢：上一回采的首发和数据不算这一回的，补采重新去问

## 来源

- 小毛病清单 C116（2026-12-27 审查窗口核急修 T246 时读程序、在小库上试出来的）；T246 单子「以后要补」第 2 条指到这里，写的是「新模型上线前修，另出单」。
- 所有者 2026-12-21 定的两条：为赶进度先放下的事都要记上；这些事都要在上线前做完。本单就是把 T246 放下的那一件做掉。
- 照「问题一次找全、一次修好」：同一个毛病在采、存、读三段一共 6 处，一张单一起改。

## 大白话

- 一场比赛踢完、技术数据和首发都采过（踢到一半中止的，只采过赛前首发），后来这一场被作废、改到以后再踢。现在程序有三处跟不上（审查窗口在主干上用小库试出来的）：
  1. 补采当它「已经采全」，再也不会去问第二回的数据。
  2. 就算问回来，和上一回一样的那些数不重写，还挂着上一回的采集时间；新回答里空着的格，还会拿上一回的数补上。
  3. 上一回的首发照样当成这一回的「赛前首发」，新模型读首发没有「隔了多久」这一条。
- 改成一条规矩：**采集时间比「现在的开球时间」早 3 小时以上的，是上一回的，不算这一回的。** 采、存、读 6 处都用这一条。旧行一行不删、不改。
- 今天库里一场这样的都没有（审查窗口数的，见现状第 7 条），是防以后的。

## 怎么交

- 分支 `codex/T248-rearranged-match`，一个 PR，标题 `【AI交接】T248: 比赛改期重踢，上一回采的数据不算这一回的`。
- 要改的文件：`src/zucai/stats_match_identity.py`、`src/zucai/stats_schedule.py`、`src/zucai/stats_batch.py`、`src/zucai/stats_storage.py`、`src/zucai/pregame_import.py`、`src/zucai/predict/goal_pricing/history.py`、`src/zucai/predict/goal_pricing/t164_players.py`，新测试 `tests/test_rearranged_match.py`，`docs/ARCHITECTURE.md`（技术数据那一节加一句这条规矩）。别的文件不该动；要动先在 PR 里说明。参考改法和测试在附一、附二（审查窗口写的，在小库上试通），可以照用。
- **开工条件**：T246 的程序 PR、#542（T218-1）、#548（T238）都合并以后，从那时的主干开分支。
  - 测试要用 T246 测试文件里的 `_daily`、`_restore`；
  - #542 也改 `stats_schedule.py`，#548 也改 `stats_batch.py`。
- 和 T210-4 的先后：T210-4 补充二也在 `stats_batch.py` 的 `collect_batch` 里加一步（主干第 1532 行后面），本单加在第 1552 行后面，挨得近。两张单谁后交审，谁先把主干并进来一次。
- 不改流程文件、不改表结构，DeepSeek 审过可以合并。
- **合并后要派一班 `operation=daily` 确认**（第 4 处 `history.py` 正式模型也读——审查窗口说的）。
- 退得回去（审查窗口在小库上试过）：用带补丁的程序走完「采过 → 作废 → 重踢 → 再采」，把存下来的存档交给没带补丁的程序（主干加 T246 的修法），恢复成功、读得到第二回的数；接着跑一次每天入库、一趟补采、重新发布，再恢复，统计 72 行、首发 12 行一行没变。
- 合并前核对归核对窗口（验收标准第 3 条）。
- 和最后一次回放（T245）的先后：本单改了新模型读数据的两处。最好赶在 T245 试跑以前合并，回放和上线读的是同一套；来不及就等真跑完再合并，**别夹在试跑和真跑中间**（真跑用的是试跑通过的那个提交）。不管哪一种，换上新模型以前要装好。

## 写单时查过的三样

1. **几张单会不会改到同一个文件**（主干 `c4d8997a`，对着开着的 PR 的文件清单查的）：
   - `stats_schedule.py`：#542 也改；`stats_batch.py`：#548、T210-4 补充二也改——见「怎么交」。
   - 另外五个程序文件，#542、#545、#546、#548、#549、#550、#551、#388 都不改；T243、T245、T246、T247 的草稿也不改。
   - `docs/ARCHITECTURE.md` 好几张都改，照常并主干。
   - 附二的测试借用了现成测试里的帮手（`tests/test_stats_batch.py`、`tests/test_stats_direct_period.py`、`tests/test_t139_missing_player_id.py`、`tests/test_t143_pregame.py`、`tests/test_t211_pregame_routes.py` 和 T246 的测试文件）。T243 也要改其中两个（`test_stats_batch.py`、`test_t143_pregame.py`），谁后交审谁把整套测试再跑一遍。
   - 审查窗口把附一和 #542、#545、#546、#548、#550、T246 各试合并一次，都不冲突；把 #542、#548、#545、#550、T246 和它全合在一起，相关的 274 条测试过（它的数）。和 T210-4 补充二的两段补丁叠在一起（底是主干加 T246 的修法）：git 自动合上、没有冲突，相关的 1,425 条测试全过，整套没跑（它试的）。叠起来以后那一段的先后是：首发附件入库 → 换队 → 时段复查 → 被拒行重排 → 改期重排。
2. **数法是不是同一种**：本单动到新模型读的数据，照规矩体检的数要跟着单子走。整库在 Claude 这边放不下，体检命令（`python -m zucai.predict.goal_pricing.health_check`）写单时没跑。审查窗口在真数据上数过受影响的是 0 行，所以要求是：**体检每一项改前改后都不许变**；改前的数由核对窗口合并前在当时的主干上现跑一遍贴出来（验收标准第 3 条）。底数不写死在单子里：最近一次体检是 #545 合并前那次（PR 评论 8099796794，数据 `0e717f58`、主干 `f24847db`，8,794 个数改前改后一个不差——核对窗口的数），可 #542 合并以后体检里 `match_rounds` 的列清单会从 4 列变成 7 列，总数也跟着那一批有几场走、每次不一样（审查窗口说的）。
3. **实现者拿不拿得到数据**：测试只用现成测试里的小库和离线样本。真数据那几项归核对窗口。

## 现状（主干 `c4d8997a`；行号 Claude 对过；「会怎样」是审查窗口在小库上试的，Claude 没跑）

1. **问不问**：`stats_schedule.py` 第 332–349 行 `due()`，一个采集单位记成 `ok`、`unsupported`、`missed` 就不再问（第 338 行）；开球后来改没改，它不看。
2. **存不存**：`stats_storage.py` 第 290–310 行 `store_rows`，新回答和库里最新那一版比：一样就跳过（第 307–310 行），所以留下的还是上一回的采集时间；新回答里空着的，拿上一版的补上（第 306、311–314 行）。
3. **赛前首发算不算采齐**：`pregame_import.py` 第 166–200 行 `complete_lineups`，只要求采集时间早于「现在的」开球（第 174、189 行），早多久都算。
4. **正式模型和新模型读球队那一半**：`predict/goal_pricing/history.py` 第 286–293 行 `_read_observations`，统计、事件只读开球以后采的（第 292 行）；首发表里的行（教练、首发球队行）开球前采的也读，早多久都读。
5. **新模型读球员那一半**：`predict/goal_pricing/t164_players.py` 第 193–199 行 `_decode`，首发、球员数据行不看采集时间离开球多久。
6. **3 小时这个数**：`stats_match_identity.py` 第 17 行 `WINDOW = timedelta(hours=3)`，现成的「同一场」窗口；本单沿用，不新造一个数。
7. **今天有多少**（审查窗口数的）：真数据行（数据提交 `0b4e3e62`）受影响 0 行；真请求记录（数据提交 `6da67482`）320 个文件、194,481 条，其中问过的 167,185 条，照本单要清空重排的 0 条。库里 37 份赛前首发，都是开球前 9.8 到 29.9 分钟采的。
8. T246 单子「以后要补」第 2 条写的那个例子（欧冠 201：存了数据 → 中止 → 改到十天后 → 踢完 3:0，三次补采都没再问）就是这个毛病；附二的测试把它做成了固定的一条。

## 范围

1. **规矩本身**（`stats_match_identity.py`）：一个函数，采集时间早于「现在的开球时间减 3 小时」的，就是上一回的。3 小时用现成的 `WINDOW`。下面 5 处都调它，不各写各的。
2. **重新排队**（`stats_schedule.py` 新函数，`stats_batch.py` 的 `collect_batch` 每趟在排队以前调一次，接在 `requeue_rejected_rows` 后面）：技术数据那几种页（`DETAILS`）的采集单位，最后一次去问的时间属于上一回的，把这条记录清空、改回待问，原因写 `KICKOFF_MOVED`（这个码只留在采集记录里，不进日报：日报印的是运行报告里另一套固定的原因码，`daily_digest.py` 第 677 行；不用给它加中文说法）；这一趟清了几条写进运行报告（参考改法的键是 `moved_fixture_units`）。重问走原来的排队和次数上限，不另加请求。
3. **存**（`stats_storage.py` `store_rows`）：库里最新那一版是上一回采的，新回答一律另存一版：不和旧的比，也不拿旧的补空。「更早采的回答不能盖过更晚采的」那一道（第 292–293 行）照旧。
4. **赛前首发算不算采齐**（`pregame_import.py` `complete_lineups`）：上一回的首发行、上一回的采集记录都不算，赛前首发那条线会再去采。
5. **读球队那一半**（`history.py` `_read_observations`）：首发表里的行，采集时间不晚于「开球减 3 小时」的不读。统计、事件照旧只读开球以后采的。
6. **读球员那一半**（`t164_players.py` `_decode`）：上一回的首发、球员数据行不读。
7. **旧行一行不删、不改**；不动存档的格式和版本。
8. **测试**（附二，4 条）：改期重踢以后会再问一次、问回来的每一行都另存一版并且是新的采集时间、空着的格不拿上一回的补、模型两处读到的都是新的、再跑一趟不会又问；新回答到以前，模型读不到旧行；赛前首发挪 2 小时还算、挪 2 天不算。审查窗口试过：主干上 3 条不过、照附一改完全过；6 处逐一拆掉，每一处都有测试报错。Codex 换了写法的，6 处同样要各有测试拦得住。
9. **文档**：`docs/ARCHITECTURE.md` 技术数据那一节写明这条规矩和它用在哪 6 处。

## 不做

- 不删、不改已经存着的行。
- 不改 3 小时这个数，不按赛事分别定。
- 伤停不在本单里，也不用改（审查窗口在小库上试过）：比赛挪后 10 天，有索引、没索引两种挂法各试三种情形，每天出预测那条路和新模型那条路结果一样——新的一页里有这一场，只用新名单；新的一页里没有这一场，当作没有名单，不回头用旧的（现成测试 `tests/test_t210_page_clock.py` 第 127 行也钉着这一条）；10 天里一页新的都没采到，才会用旧的那一页，这不是改期才有的，哪一场都一样。
- 每天那条链自己的赛前首发，上一回记成「没赶上」（`missed`）的不重问：真正采赛前首发的是每 10 分钟那条线，它不看这条记录（审查窗口说的）。
- 不发新种类的请求，不改补采的次数上限。
- 不动比赛行、改期记录（T210-3、T210-4 管）。

## 验收标准

1. 附二的测试（或等价的）全过；`pytest -q` 全绿（以 PR 头提交的自动检查为准）；`ruff check src tests`、`ruff format --check src tests` 过。
2. DeepSeek：对照范围第 1–6 条逐处看；规矩只有一个定义、5 处都调它；`git diff` 里没有删行、改行的语句（旧行不动）；第 3 条里「更早的不能盖过更晚的」那一道还在；「不做」每一条守住了没有。
3. 核对窗口（合并前，断网）：
   - 写明用的是哪一份数据（数据提交号、库的 SHA-256）。在这份真数据上数：受影响的技术数据行几行、要清空重排的请求记录几条。审查窗口数的是 0 和 0（现状第 7 条）；对不上的照实写、逐条列出来。
   - 每天出预测那一步，主干和 PR 各跑一遍，输出逐字节比。0 行受影响，应当一个数不变；变了就停下来，由 Claude 讲给所有者。
   - 体检命令在主干和 PR 上各跑一遍，逐项比，应当每一项都一样。两边的输出贴在 PR 上。
   - 在库的副本上造一场：挑一场采过数据的比赛，把开球往后挪 10 天（只改那一格）。① 拿真的请求记录调一次重排函数：清掉的正好是那一场问过的那几样（一般是统计、事件、首发、球员 4 条），别的一条不动；② 用新模型读球员、读球队的那两个函数读这个库：那一场的旧首发、旧球员行一行都读不到。不用跑整趟补采。
4. 合并后的确认运行（核对窗口派、盯；Claude 核结果、发回执）：一班 `operation=daily`，出预测那一步成功、正式模型版本和参数没变；和上一班比，没有因为本单多出来或少掉的比赛。采集电脑的盘要是还没清好，竞彩那一步失败不算本单的。

## 以后要补（记进任务表）

- 新回答到以前的那几个小时，赛前数据表、覆盖数、体检里还会显示上一回的（审查窗口说的）。只影响给人看的数，模型那两处已经不读。真碰上头一场时看一眼要不要改。

## 和别的单子的关系

- T246：本单排在它后面（测试用到它的测试文件）。T246 单子「以后要补」第 2 条由本单做掉。
- #542、#548：先合并，本单从那以后的主干开分支。
- T210-4：见「怎么交」。两张单管的不是一回事：T210-4 让比赛那一行跟着接口改日子；本单管改了日子以后，原来采的数据怎么算。
- T245、T247：见「怎么交」最后一条。

## 审查窗口试过的（12-27，主干 `c4d8997a` 加 T246 的修法，断网；都是它报的，Claude 没跑）

- 附二 4 条新测试：主干上 3 条不过，照附一改完全过；6 处逐一拆掉，每一处都有测试报错。
- 整套测试 9,286 过、1 跳过、0 不过。
- 试合并和真数据上的数：见「写单时查过的三样」第 1 条、现状第 7 条。

Claude 对过的：两段补丁按下面的 SHA-256 取到，对着主干 `c4d8997a` 的 7 个文件打得上；打上以后 `ruff check`、`ruff format --check` 过；补丁全文读过；「现状」里的行号都在主干上对过。

## 附一：参考改法（审查窗口写的；对着主干 `c4d8997a`；166 行、7,701 字节，SHA-256 `25a038e8ab7977f08ca1b62776eb815ccbe3fa468616f364c64fce820f76da0b`）

```diff
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index 1065f67c3..a2b356a1b 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -288,8 +288,8 @@ def _read_observations(
         if row.team_id != match[f"{row.side}_id"]:
             continue
         kickoff, captured = match["kickoff_utc"], utc(row.captured_utc)
-        # Team lineups may genuinely have been observed before kickoff.
-        if model is not MatchLineup and captured <= kickoff:
+        # Team lineups may genuinely have been observed shortly before kickoff.
+        if captured <= (kickoff - _3_HOURS if model is MatchLineup else kickoff):
             continue
         value = decode(row)
         if value is None:
diff --git a/src/zucai/predict/goal_pricing/t164_players.py b/src/zucai/predict/goal_pricing/t164_players.py
index 42f58c83f..bdfb6b7e5 100644
--- a/src/zucai/predict/goal_pricing/t164_players.py
+++ b/src/zucai/predict/goal_pricing/t164_players.py
@@ -26,7 +26,7 @@ from zucai.predict.goal_pricing.history import (
 )
 from zucai.predict.goal_pricing.model import _visible
 from zucai.stats_audit import iter_audit
-from zucai.stats_match_identity import matches_provider_fixture
+from zucai.stats_match_identity import earlier_edition, matches_provider_fixture
 
 # Order is part of the coefficient diagnostics. Only these documented inputs
 # are read from the nested player record.
@@ -194,6 +194,8 @@ def _decode(row, *, full_metrics=False):
     if row.role == "start" and (type(row.player_id) is not int or row.player_id <= 0):
         return None
     captured = _capture_time(row.captured_utc)
+    if earlier_edition(captured, _capture_time(row.kickoff_utc)):
+        return None
     published = _capture_time(row.available_utc) if row.available_utc else None
     available = max(captured, published) if published is not None else captured
     effective = _historical_time(row.kickoff_utc, captured, published, row.availability_basis)
diff --git a/src/zucai/pregame_import.py b/src/zucai/pregame_import.py
index 796f0a269..12b118aee 100644
--- a/src/zucai/pregame_import.py
+++ b/src/zucai/pregame_import.py
@@ -16,6 +16,7 @@ from zucai.sources.api_football import API
 from zucai.sources.apif_stats import instant
 from zucai.sources.base import RawStore
 from zucai.stats_audit import AUDIT_FILE, iter_audit
+from zucai.stats_match_identity import earlier_edition
 from zucai.stats_release import sha256
 from zucai.stats_storage import ingest_apif, ingest_direct_lineup
 
@@ -174,6 +175,8 @@ def complete_lineups(db, database):
         AND l.captured_before_kickoff=1 AND l.captured_utc<m.kickoff_utc
         AND l.team_id=CASE l.side WHEN 'home' THEN m.home_team_id ELSE m.away_team_id END
     """):
+        if earlier_edition(stamp, kickoff):
+            continue
         kickoffs[fixture] = instant(kickoff)
         times = starters[fixture]
         stamp = instant(stamp)
@@ -186,7 +189,7 @@ def complete_lineups(db, database):
         if key not in starters or row["endpoint"] != "lineups" or row["outcome"] != "ingested":
             continue
         captured = instant(row["captured_utc"])
-        if captured >= kickoffs[key]:
+        if captured >= kickoffs[key] or earlier_edition(captured, kickoffs[key]):
             continue
         detail = json.loads(row["detail"])
         keys = set(detail.get("valid_keys", []))
diff --git a/src/zucai/stats_batch.py b/src/zucai/stats_batch.py
index 9dc497d11..7e0379e0c 100644
--- a/src/zucai/stats_batch.py
+++ b/src/zucai/stats_batch.py
@@ -63,6 +63,7 @@ from zucai.stats_schedule import (
     migrate_review_errors,
     record,
     requeue_batch_exclusions,
+    requeue_moved_fixtures,
     requeue_rejected_rows,
     resume_units,
     unsupported,
@@ -1550,6 +1551,10 @@ def collect_batch(
                     audit_path, now, rejected_rows=rejected_rows
                 )
                 requeue_rejected_rows(cursor, rejected_rows)
+            with sqlite3.connect(staged) as db:
+                kickoffs = dict(db.execute("SELECT match_id,kickoff_utc FROM matches"))
+            if moved := requeue_moved_fixtures(cursor, kickoffs):
+                report["moved_fixture_units"] = moved
             if xg_leagues:
                 complete_xg = _complete_xg(staged)
                 # Reopen old `ok` statistics before queue ordering, so missing
diff --git a/src/zucai/stats_match_identity.py b/src/zucai/stats_match_identity.py
index 6b4e60d40..77eb44d12 100644
--- a/src/zucai/stats_match_identity.py
+++ b/src/zucai/stats_match_identity.py
@@ -17,6 +17,11 @@ from zucai.sources.apif_stats import instant
 WINDOW = timedelta(hours=3)
 
 
+def earlier_edition(captured, kickoff):
+    """The match was re-arranged after this capture, which saw another edition of it."""
+    return instant(captured) < instant(kickoff) - WINDOW
+
+
 def matches_provider_fixture(members, fixture_id):
     """A retained APIF match is also an explicit claim to its provider fixture ID."""
     return all(
diff --git a/src/zucai/stats_schedule.py b/src/zucai/stats_schedule.py
index 72b645661..1d7f349e4 100644
--- a/src/zucai/stats_schedule.py
+++ b/src/zucai/stats_schedule.py
@@ -34,6 +34,7 @@ from zucai.stats_direct import technical_season as _technical_season
 from zucai.stats_failures import REASON_CODES, archive_failure_code, reason_label
 from zucai.stats_link import CALENDAR_LEAGUES, provider_season
 from zucai.stats_match_identity import (
+    earlier_edition,
     linked_completed_matches,
     matches_provider_fixture,
     verified_match_groups,
@@ -483,6 +484,26 @@ def requeue_rejected_rows(cursor, rejected_rows):
     return changed
 
 
+def requeue_moved_fixtures(cursor, kickoffs):
+    """Start again where every attempt so far saw an earlier edition of the match."""
+    changed = 0
+    for entry in cursor["records"].values():
+        row, last = entry["unit"], entry.get("last_attempt_utc")
+        kickoff = kickoffs.get(row.get("match_id"))
+        if row["endpoint"] in DETAILS and last and kickoff and earlier_edition(last, kickoff):
+            entry.clear()
+            entry.update(
+                unit=row,
+                outcome="pending",
+                reason="KICKOFF_MOVED",
+                attempts=0,
+                received=False,
+                rejected_rows=0,
+            )
+            changed += 1
+    return changed
+
+
 def unsupported(row, cursor, context=None, *, permission_only=False):
     if scope_key(row) in cursor["unsupported"]:
         return cursor["unsupported"][scope_key(row)]
diff --git a/src/zucai/stats_storage.py b/src/zucai/stats_storage.py
index f2f00d0bc..ca49b918b 100644
--- a/src/zucai/stats_storage.py
+++ b/src/zucai/stats_storage.py
@@ -62,7 +62,7 @@ from zucai.stats_direct import (
     validate_direct_row,
     validate_pregame_context,
 )
-from zucai.stats_match_identity import has_current_linked_score
+from zucai.stats_match_identity import earlier_edition, has_current_linked_score
 from zucai.stats_schema import migrate_stats
 from zucai.stats_scope import DETAILS
 
@@ -291,6 +291,7 @@ def store_rows(session, rows, metadata, *, clocks=None, daily=False):
         if old is not None:
             if instant(metadata["captured_utc"]) < instant(old.captured_utc):
                 continue  # An older previously unseen snapshot cannot supersede a later capture.
+        if old is not None and not earlier_edition(old.captured_utc, match.kickoff_utc):
             same_entity = row["team_id"] == old.team_id
             if model is MatchEvent:
                 same_entity = same_entity and all(
```

## 附二：参考测试（审查窗口写的；171 行、7,346 字节，SHA-256 `1cf8149b2e66dbe68ed8f003c41f41c7d65e7232c6c607c1a179f846e6752801`）

```diff
diff --git a/tests/test_rearranged_match.py b/tests/test_rearranged_match.py
new file mode 100644
index 000000000..90cabd566
--- /dev/null
+++ b/tests/test_rearranged_match.py
@@ -0,0 +1,165 @@
+"""A match played again on another day must not reuse what was captured the first time."""
+
+import json
+import sqlite3
+from copy import deepcopy
+from datetime import UTC, datetime, timedelta
+
+import pytest
+import responses
+
+from test_stats_batch import NOW as FIRST
+from test_stats_batch import batch as batch
+from test_stats_direct_period import direct_batch as direct_batch
+from test_t139_missing_player_id import FIXTURE_ID
+from test_t139_missing_player_id import lineup_database as lineup_database
+from test_t143_pregame import KICK, RAW
+from test_t143_pregame import observe as observe
+from test_t211_pregame_routes import NOW, direct, no_index
+from test_t246_stored_direct_rows import _daily, _restore
+from zucai.cloud_feeds import export_feeds, restore_feeds
+from zucai.db import get_engine, session_scope
+from zucai.predict.goal_pricing.history import HistoryCorpus
+from zucai.predict.goal_pricing.t164_players import PlayerHistory
+from zucai.pregame_import import complete_lineups, import_pending
+from zucai.sources.api_football import API
+from zucai.sources.apif_stats import instant
+from zucai.stats_batch import collect_batch
+from zucai.stats_schedule import plan
+from zucai.stats_scope import DETAILS
+
+PLAYED = datetime(2026, 11, 1, 19, tzinfo=UTC)
+AGAIN = PLAYED + timedelta(days=10)
+
+
+def _top_up(box, path, now, *, second=False):
+    archive, release, client, sample = box
+    asked = []
+
+    def reply(request):
+        ids = request.params["ids"].split("-")
+        asked.extend(ids)
+        data = deepcopy(sample)
+        data["response"] = [r for r in data["response"] if str(r["fixture"]["id"]) in ids]
+        for row in data["response"]:
+            if row["fixture"]["id"] == 201:
+                row["league"]["season"] = 2026
+                row["fixture"]["date"] = (AGAIN if second else PLAYED).isoformat()
+            if second:  # One new value and one blank; the others equal the first edition's.
+                home, away = (side["statistics"][0] for side in row["statistics"])
+                home["value"], away["value"] = 11, None
+        data.update(parameters={"ids": "-".join(ids)}, results=len(data["response"]))
+        return 200, {}, json.dumps(data)
+
+    client.clock[0] = now
+    restore_feeds(archive, path)
+    with responses.RequestsMock(assert_all_requests_are_fired=False) as http:
+        http.add_callback(responses.GET, API + "/fixtures", callback=reply)
+        report = collect_batch(
+            path,
+            archive,
+            plan("2", "2025,2026", ",".join(DETAILS), now),
+            release=release,
+            run_id=now.strftime("run-%d-%H"),
+            now=now,
+            daily=True,
+            client_factory=client,
+            fixture_batch_charge=1,
+        )
+    assert not report.get("archive_failed"), report
+    return asked
+
+
+@pytest.fixture
+def played_again(direct_batch, tmp_path):
+    """Stored after the first kickoff, then abandoned, re-arranged and finished anew."""
+    (database, archive, release, client), sample = direct_batch
+    with sqlite3.connect(database) as db:
+        stamp = PLAYED.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
+        db.execute("UPDATE matches SET kickoff_utc=? WHERE match_id='apif:201'", (stamp,))
+    export_feeds(database, archive, FIRST.date(), "temporary")
+    box = archive, release, client, sample
+    assert "201" in _top_up(box, tmp_path / "first/feeds.db", FIRST)
+    with sqlite3.connect(database) as db:
+        names = [
+            db.execute("SELECT name FROM teams WHERE id=?", (n,)).fetchone()[0] for n in (1, 2)
+        ]
+    for step, (status, kickoff, score, seen) in enumerate(
+        (
+            ("ABD", None, None, FIRST + timedelta(hours=6)),
+            ("NS", AGAIN, None, FIRST + timedelta(days=1)),
+            ("FT", None, (3, 0), AGAIN + timedelta(hours=4)),
+        )
+    ):
+        page = archive, tmp_path / f"day{step}/feeds.db", "欧冠", 201, names, (1, 2), status, seen
+        _daily(*page, score, kickoff=kickoff)
+    return box
+
+
+def _latest(path):
+    with sqlite3.connect(path) as db:
+        return {
+            (table, side, key): (value, captured)
+            for table in ("match_stats", "match_events", "match_lineups")
+            for side, key, value, captured in db.execute(
+                f"SELECT side,record_key,raw_value,captured_utc FROM {table} "
+                "WHERE match_id='apif:201' ORDER BY version"
+            )
+        }
+
+
+def test_second_edition_is_asked_and_read_on_its_own(played_again, tmp_path):
+    archive, release, *_ = played_again
+    _restore(archive, tmp_path / "a/feeds.db", release, "apif:201")
+    first = _latest(tmp_path / "a/feeds.db")
+    now = AGAIN + timedelta(hours=6)
+    assert _top_up(played_again, tmp_path / "b/feeds.db", now, second=True) == ["201"]
+    path = tmp_path / "c/feeds.db"
+    _restore(archive, path, release, "apif:201")
+    second = _latest(path)
+    assert second.keys() == first.keys()
+    assert all(instant(seen) == now for _, seen in second.values())
+    blanks = {k for k, (value, _) in second.items() if value in (None, "null")}
+    assert blanks - {k for k, (value, _) in first.items() if value in (None, "null")}
+
+    engine = get_engine(path)
+    with session_scope(engine) as session:
+        corpus = HistoryCorpus(session)
+        for used in (corpus._statistics, corpus._coaches):
+            assert used["apif:201"]
+            assert {item.captured for item in used["apif:201"]} == {now}
+    engine.dispose()
+    players = PlayerHistory.read(path, with_absences=False, full_metrics=True)
+    for side in ("home", "away"):
+        assert {row.captured for row in players._records["apif:201", side]} == {now}
+
+    assert not _top_up(played_again, tmp_path / "d/feeds.db", now + timedelta(hours=8))
+
+
+def test_old_rows_are_not_read_before_the_new_answer(played_again, tmp_path):
+    archive, release, *_ = played_again
+    path = tmp_path / "a/feeds.db"
+    _restore(archive, path, release, "apif:201")
+    players = PlayerHistory.read(path, with_absences=False, full_metrics=True)
+    assert not [
+        row for key, rows in players._records.items() if key[0] == "apif:201" for row in rows
+    ]
+    engine = get_engine(path)
+    with session_scope(engine) as session:
+        assert not HistoryCorpus(session)._coaches["apif:201"]
+    engine.dispose()
+
+
+@pytest.mark.parametrize(
+    ("moved", "kept"), [(timedelta(hours=2), True), (timedelta(days=2), False)]
+)
+def test_pregame_lineup_counts_only_near_its_kickoff(lineup_database, observe, moved, kept):
+    no_index(lineup_database, "scheduled")
+    observe(45, RAW, games=[direct()])
+    import_pending(lineup_database, observe.release, {}, NOW)
+    with sqlite3.connect(lineup_database) as db:
+        assert FIXTURE_ID in complete_lineups(db, lineup_database)
+        stamp = (KICK + moved).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
+        db.execute("UPDATE matches SET kickoff_utc=?", (stamp,))
+        db.commit()
+        assert (FIXTURE_ID in complete_lineups(db, lineup_database)) is kept
```
