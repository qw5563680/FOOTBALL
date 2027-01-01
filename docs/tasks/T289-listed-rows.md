# T289 竞彩在售那一页：一场存不进，只丢那一场

## 来源

- T287 单子「以后要补」第一条：在售赛程一场对不上就整页退回，「Claude 读完程序另写一张」。就是这一张。
- 审查窗口 01-01 读程序、在真数据上试过，写了参考改法和 9 条测试（[#228 的评论 8275431275](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8275431275) ；前一条 [8274468328](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8274468328) 讲了为什么）。下面「现状」里的行号 Claude 在主干上逐行对过；真数据上的那几个数是审查窗口量的，Claude 没重跑。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它让竞彩在售那一页有一场存不进的时候，别的几十场照样存得进、照样出预测，日报写明丢的是哪一场。

平常日子每天的预测一个数不变；不问接口，不花钱，不碰 `data/`，不改表。

## 大白话

1. **现在：在售那一页里只要有一场存不进，整页都退回。** 这一班的在售名单和新赔率全都没有，日报里只剩一句「赛程更新失败：ValueError」，看不出是哪一场、为什么。#652（T287）堵掉的「世预赛」就是这一种，可是别的几种还在。
2. **改成：一场存不进，只丢那一场。** 连它的报价、它记进候选队名和备用写法的那几笔一起退掉；别的场次照存。日报头上写一句，是哪一场、为什么。
3. 同一页里暂停销售的场次早就是这样（记一笔、接着存下一场），开奖那一页也是只丢那一场；这一张把在售的场次改成和它们一样。
4. 整页一场都存不进，照旧整页退回、记失败：那是页的事，不是哪一场的事。

## 怎么交

- 做的人：Codex，**Football Agent 1.1**。分支 `codex/T289-listed-rows`，一个 PR，标题 `【AI交接】T289: 竞彩在售页一场存不进只丢那一场`。
- 审查：DeepSeek；合并前核对：核对窗口。不改工作流文件，不碰 `data/`，不改表，能整个退回。
- 要改的文件：`src/zucai/sources/sporttery.py`、`src/zucai/cloud_feeds.py`、`src/zucai/digest_views.py`，`docs/ARCHITECTURE.md` 一段；新测试 `tests/test_jc_listed_rows.py`；老测试 `tests/test_t190_schedule.py` 改一条。
- 合并以后跟一班整条链（`operation=daily`）确认，能和挨着合的共用。
- 随时可以做。大考的试跑和真跑中间别合。

## 现状（主干 `3aa8aa0a64f7f183af909931efe6c7abbc6e9f45`）

1. `src/zucai/sources/sporttery.py` 第 539 行 `fetch_schedule`：第 571 行起在一个 `candidate_transaction` 里把在售的场次整批交给第 418 行的 `save_schedule`。里面任何一场报错都往外抛，整批退回。
2. `src/zucai/cloud_feeds.py` 第 974 行：接到就记 `赛程更新失败：ValueError`，这一班 `schedule_status` 是失败；`src/zucai/digest_views.py` 第 1267 行日报写「赛程更新失败」。
3. 一场就能让整页退回的地方：
   - `src/zucai/sources/sporttery_aliases.py` 第 84 行（核准别名和国家队备用写法撞了）、第 96 行（一个规范队名对上几支队）、第 106 行（已定名的成年男子国家队出现在没见过的赛事名里）；
   - `src/zucai/sources/sporttery.py` 第 375 行（同一时刻两种报价）、第 497 行（主客队和库里那一场对不上）；
   - `src/zucai/db.py` 第 165 行（和补存的那一场可能重复）。
4. 同一页里暂停销售的行：存不进就记进 `paused_skipped`，接着存下一场。开奖那一页：只丢那一场（`ResultRowsRejected`）。
5. 审查窗口拿库逐场重存过：11 月起在售页上印过的 591 场，今天的主干 0 场报错；#646、#650 装上的每一步也都是 0 场。所以这一张**不急**，防的是以后。

体检有关的数：这一张不动新模型、不动它读的数据的读法；平常日子没有存不进的场次，体检每一项都不该变（验收乙第 3 条）。

## 范围（参考改法见附一，可以直接用）

1. `sporttery.py`：在售的场次**一场一个保存点**（`session.begin_nested()`）。存不进的那一场，连它的报价、候选队名、备用写法记录、500 网备用对账一起退，别的照存。
2. 接的错和开奖页一样，只有 `ValueError` 和 `IntegrityError`。别的错（盘坏了、库锁了）照旧整页退。
3. **整页一场都存不进，照旧整页退回、记失败。**
4. 丢的那一场记在 `collection.jc.schedule_rejected`：比赛编号、竞彩编号、赛事、两队、开球、原因。`cloud_feeds.py` 的 `collect_jc` 把它带出来。
5. 日报头部写一句（`digest_views.py` 的 `header_lines`），样子是：「本次竞彩在售名单有 1 场没存进库，新赔率也没有，别的场次照常：周五012 伊拉克 对 玻利维亚（世预赛），竞彩队名或赛事与已定名的成年男子国家队不符。」没有丢的就不写。
6. **不算采集出错**：`schedule_status` 还是 `complete`，`errors` 不加。理由（审查窗口读的，Claude 对过第一处的行号）：往 `errors` 里加字，`src/zucai/sfc_draws.py` 第 756 行那道关会让往期开奖那一班停读；改 `schedule_status`，`web_facts.py`、`web_research_targets.py`、`cloud_predict.py` 都会当这一班名单没更新。
7. `docs/ARCHITECTURE.md` 加一段说清上面几条。
8. 测试：新文件 `tests/test_jc_listed_rows.py`（四种存不进、整页都存不进、盘坏、备用对账、日报那句、没事不写）；`tests/test_t190_schedule.py` 里写着「有一场不符就整页报错」的那一条，改成「丢那一场、别的留」。

## 不做

- 不改暂停销售的行、开奖页、十四场那边的存法。
- 不改哪些情况算「存不进」，只改存不进以后丢多少。
- **新名字的候选名单自己对不上**（`sporttery_aliases.py` 第 171 行「竞彩简称候选对应多个球队身份」，是整批存完以后才查的）**照旧整页退**。今天名单里 23 个名字的队号都对得上，没碰上过（审查窗口查的）。见「以后要补」。
- 不动日报别的字，不动预测、记分、账本。
- Claude 攒着的别的小修不并进来，另出单。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：#642（T237-4 乙，开着，等所有者点）也改 `sporttery.py`、`cloud_feeds.py`、`docs/ARCHITECTURE.md`；#654、#655 也改 `docs/ARCHITECTURE.md`。审查窗口把参考改法在 #642、#644、#646、#650、#652、#654 各自合进去以后的树上都试贴过，贴得上。谁后合谁把两边都留下；交审以前并一次主干。`digest_views.py`、`tests/test_t190_schedule.py` 没有别的开着的 PR 在改。
2. **数是不是同一种数法**：「丢了几场」按竞彩比赛编号数，一场算一场；日报那一句里的场数就是 `schedule_rejected` 的条数。`collection.jc` 里存进库的场数、报价数还是原来的数法，不含丢的那一场。
3. **实现者拿不拿得到同一份数据**：测试只用 `data/fixtures/` 和测试里自己拼的页，不联网。真数据那一遍（验收乙）归核对窗口，用数据分支上存着的在售页。

## 验收标准

### 甲、交审以前（Codex）

1. 新测试全过；`tests/test_t190_schedule.py` 全过；全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。
2. 一页里夹一场存不进的：别的场次和报价都存进了；丢的那一场在库里没有留下新的比赛、报价、候选队名、备用写法记录。
3. 整页都存不进：和现在一样整页退回、记失败。
4. 不是 `ValueError`、`IntegrityError` 的错：和现在一样整页退回。
5. 没有丢的：`collection.jc` 里没有 `schedule_rejected` 这一项，日报一个字不多。
6. PR 里贴：改了哪些文件、和附一不一样的地方各是为什么。

### 乙、合并以前（核对窗口，断网，副本）

1. 拿数据分支上存着的一批在售比赛拼成一页（审查窗口用的是 12-26 到 12-30 开球的 43 场），**不夹**存不进的：主干和 PR 存进去的比赛、报价、改期、候选名单逐项一样。
2. 同一页中间**夹一场**主干存不进的：主干整页退回；PR 别的场次和报价都在，和第 1 条不夹时一样，丢的那一场写明了编号和原因。
3. 当天那一批：正式模型和 `t164-pre` 的预测逐字节一样；体检逐项一样。
4. 日报：没有丢的时候和主干逐字一样；有丢的时候只多那一句。
5. 对得上，在 PR 上写「可以合并」「每天的预测没变」。

### 丙、合并以后（Claude 收）

- 确认的那一班成功；`collection.jc` 里 `schedule_status` 是 `complete`，平常日子没有 `schedule_rejected`；当天的预测照常出。
- 头一回真有一场被丢下的那一班，看日报那一句写得对不对、别的场次出没出预测。回执先发前一条，这一条等碰上了补一句。

## 以后要补（同时记进任务表 #228 的埋点）

- 新名字的候选名单自己对不上时还是整页退（见「不做」）。队名两张大单装完、并完队以后，审查窗口再拿库看一遍有没有会碰上的；有，另出单改成只丢那一场。
- 丢下的那一场当天没有预测。要不要在日报正文里也列一行「在售但没存进」，等真碰上了看所有者要不要，先不做。

## 试过的

- 审查窗口（断网，副本，数据 `bbdab5bf`）：43 场在售比赛拼成一页，不夹时主干和参考改法都是 43 场、129 条报价；夹一场「世预赛」伊拉克对玻利维亚（当时的主干存不进的那种），主干整页退回、0 场，参考改法 43 场、129 条报价，丢的那一场写明了。球队、比赛、报价、改期、候选名单合起来的指纹，参考改法夹不夹那一场都和主干不夹时一样。
- 审查窗口：故意改坏 21 处抓住 20 处，漏的一处是「没丢也写一个空名单」，不碍事；和这一页有关的 74 份测试文件 2,056 条过（`test_t190_schedule.py` 那一条改完再跑过）。
- Claude（01-01 15:15，副本）：附一的 SHA-256 对得上；贴在主干 `3aa8aa0a64f7f183af909931efe6c7abbc6e9f45` 上是树 `48eaaaecf85e3997523781531499324fc6f85718`；`tests/test_jc_listed_rows.py`、`tests/test_t190_schedule.py` 两份 23 条全过。全套测试、真数据那一遍 Claude 没跑。
- 注意：#652 进主干以后，「世预赛」那一种已经存得进了。核对窗口夹的那一场要换一种现在还存不进的（比如主客队和库里那一场对不上的，第 497 行）。

## 附一 参考改法（审查窗口写的；6 个文件，加 333 减 14；446 行，SHA-256 `76be19b49bcd3a50b2be0d0706f5709358a538a0d87a3ed4aefc4a70ff0090a5`）

围栏里的字原样存成一个文件，末尾留一个换行，指纹对上了在主干上 `git apply`。

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 1805a1a..e798eac 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -3174,6 +3174,11 @@ T190 对官方 `Selling/2` 的未开球赛程，按在售行的核准别名、
 `jc_sale_status: "not_yet_on_sale"`，旧模型后台及新来源候选沿用同场标记。日报标「竞彩未开售」，
 模型照常计分，无赔率不做市场对照或融合，纸面账户及串关均不接收。已见在售记录的场次不加字段。
 
+官方 `Selling/1` 的在售行一场一个保存点。哪一场存不进（队名对不上、同一时刻两种报价、和库里那场的主客队不符等），
+只退回这一场和它的报价、候选队名、备用写法记录，别的场次照存。丢下的记在 `collection.jc.schedule_rejected`
+（比赛编号、竞彩编号、赛事、两队、开球、原因），日报头部写明是哪一场、为什么。这不算采集出错，`errors` 不加，
+`schedule_status` 仍是 `complete`。整页一场都存不进，照旧整页退回、记失败。
+
 T114 将 HTTP 200 且 `success: true`、`errorCode: "0"`、`value` 为空对象或仅含
 `vtoolsConfig` 的赛程应答记为官方当前没有在售名单。归档保存 `collection.jc.official_empty_roster=true`、
 `schedule_status=complete` 和场数 0，`schedule_updated_utc` 记本次官方接口读取时刻。日报说明
diff --git a/src/zucai/cloud_feeds.py b/src/zucai/cloud_feeds.py
index c04b53b..ab26a50 100644
--- a/src/zucai/cloud_feeds.py
+++ b/src/zucai/cloud_feeds.py
@@ -966,6 +966,9 @@ def collect_jc(
         result["schedule_updated_utc"] = metadata["captured_utc"]
         if metadata.get("official_empty_roster"):
             result["official_empty_roster"] = True
+        if metadata.get("schedule_rejected"):
+            # The page itself was read. What it lost is named here, not counted as an error.
+            result["schedule_rejected"] = metadata["schedule_rejected"]
         if metadata.get("backup_reconciliations"):
             result["_backup_reconciliations"] = metadata["backup_reconciliations"]
     except (RequestException, ValueError, KeyError, TypeError) as exc:
diff --git a/src/zucai/digest_views.py b/src/zucai/digest_views.py
index cd59652..0203487 100644
--- a/src/zucai/digest_views.py
+++ b/src/zucai/digest_views.py
@@ -1234,19 +1234,25 @@ def header_lines(
     results_failed = jc.get("results_status") == "failed" or "results" in failed_stages
     run = jc.get("run_id")
     checked = jc.get("schedule_updated_utc")
-    if (
-        not schedule_failed
-        and jc.get("official_empty_roster") is True
-        and checked
-        and _instant(checked) <= now
-    ):
+    if not schedule_failed and checked and _instant(checked) <= now:
         current = (
             jc_sync_status != "skipped"
             and jc_publish_status == "success"
             and same_collection_attempt(run, run_id, jc_sync_run_id)
         )
         label = "本次" if current else "归档最近一次"
-        lines.append(f"{label}竞彩官方当前没有在售名单。")
+        if jc.get("official_empty_roster") is True:
+            lines.append(f"{label}竞彩官方当前没有在售名单。")
+        if rejected := jc.get("schedule_rejected"):
+            lines.append(
+                f"{label}竞彩在售名单有 {len(rejected)} 场没存进库，新赔率也没有，别的场次照常："
+                + "；".join(
+                    f"{_text(row['jc_num'])} {_text(row['home'])} 对 {_text(row['away'])}"
+                    f"（{_text(row['league'])}），{_text(row['reason'])}"
+                    for row in rejected
+                )
+                + "。"
+            )
     backup = collection.get("jc_backup") or {}
     backup_lines = _backup_header_lines(
         backup,
diff --git a/src/zucai/sources/sporttery.py b/src/zucai/sources/sporttery.py
index d26e13d..c7bda64 100644
--- a/src/zucai/sources/sporttery.py
+++ b/src/zucai/sources/sporttery.py
@@ -14,6 +14,7 @@ from pathlib import Path
 
 from sqlalchemy import func, select
 from sqlalchemy.dialects.sqlite import insert
+from sqlalchemy.exc import IntegrityError
 from sqlalchemy.orm import Session
 
 from zucai.db import get_engine, init_db, upsert_match
@@ -536,6 +537,48 @@ def save_schedule(
     return matches, quotes
 
 
+def _save_listed(session, games, captured, *, candidates, uses, reconciled, **options):
+    """A listed match that cannot be stored costs itself and its prices, not the whole page."""
+    aliases = load_aliases()
+    matches = quotes = 0
+    rejected = []
+    for game in games:
+        notes = [], [], []
+        try:
+            with session.begin_nested():
+                saved, added = save_schedule(
+                    session,
+                    [game],
+                    captured,
+                    aliases=aliases,
+                    alias_candidates=notes[0],
+                    other_name_uses=notes[1],
+                    backup_reconciled=notes[2],
+                    **options,
+                )
+        except (ValueError, IntegrityError) as exc:
+            if len(rejected) + 1 == len(games):
+                raise  # Nothing on the page fits: that is the page, not one of its matches.
+            LOGGER.warning("%s 在售但没存进：%s", game.match_id, exc)
+            rejected.append(
+                dict(
+                    match_id=game.match_id,
+                    jc_num=game.jc_num,
+                    league=game.league,
+                    home=game.home,
+                    away=game.away,
+                    kickoff_utc=utc_stamp(game.kickoff_utc),
+                    reason=str(exc) if isinstance(exc, ValueError) else type(exc).__name__,
+                )
+            )
+            continue
+        for kept, new in zip((candidates, uses, reconciled), notes, strict=True):
+            kept.extend(new)
+        matches += saved
+        quotes += added
+    return matches, quotes, rejected
+
+
 def fetch_schedule(
     number_date: date | None = None,
     *,
@@ -569,14 +612,14 @@ def fetch_schedule(
         save_schedule_audit(Path(engine.url.database).parent / "state/audit", feed)
         init_db(engine)
         with candidate_transaction(engine, run_id=run_id) as (session, candidates, uses):
-            matches, quotes = save_schedule(
+            matches, quotes, rejected = _save_listed(
                 session,
                 games,
                 captured,
-                alias_candidates=candidates,
-                other_name_uses=uses,
+                candidates=candidates,
+                uses=uses,
+                reconciled=reconciled,
                 backup_fixtures=backup_fixtures,
-                backup_reconciled=reconciled,
                 **original,
             )
             saved, _ = save_schedule(
@@ -602,6 +645,8 @@ def fetch_schedule(
         metadata["captured_utc"] = utc_stamp(captured)
         if feed.official_empty_roster:
             metadata["official_empty_roster"] = True
+        if rejected:
+            metadata["schedule_rejected"] = rejected
         counts = dict(paused_rows=len(paused), paused_saved=saved, paused_skipped=dict(skipped))
         metadata.update(counts)
         # The sync stage forwards only its reconciliation payload to collect_backup.
diff --git a/tests/test_jc_listed_rows.py b/tests/test_jc_listed_rows.py
new file mode 100644
index 0000000..12d8a80
--- /dev/null
+++ b/tests/test_jc_listed_rows.py
@@ -0,0 +1,258 @@
+"""A listed match that cannot be stored costs itself, never the page it stands on."""
+
+import json
+from datetime import UTC, date, datetime, timedelta
+from pathlib import Path
+
+import pytest
+import responses
+from sqlalchemy import func, select
+from sqlalchemy.exc import IntegrityError
+
+from zucai import cloud_feeds
+from zucai.db import get_engine, init_db, session_scope, upsert_match
+from zucai.digest_views import header_lines
+from zucai.models import Match, Odds, Team
+from zucai.sources import sporttery
+from zucai.sources.base import RawStore
+
+PAGE = Path(__file__).parents[1] / "data/fixtures/t39/jc_catalog_12.json"
+CAPTURED = datetime(2026, 11, 4, 3, 30, tzinfo=UTC)
+BAD = "jc:3900005"
+KICKOFF = datetime(2026, 11, 4, 19, tzinfo=UTC)
+RUN = "765432100-1"
+
+
+@pytest.fixture
+def database(tmp_path, monkeypatch):
+    monkeypatch.chdir(tmp_path)
+    path = tmp_path / "data/zucai.db"
+    monkeypatch.setenv("ZUCAI_DB", str(path))
+    save = RawStore.save_response
+    monkeypatch.setattr(
+        RawStore, "save_response", lambda self, *args: save(self, *args, captured_at=CAPTURED)
+    )
+    monkeypatch.setattr(cloud_feeds, "fetch_results", lambda *args, **kwargs: None)
+    engine = get_engine(path)
+    init_db(engine)
+    yield engine
+    engine.dispose()
+
+
+@pytest.fixture
+def fetch():
+    def run(body=None, **options):
+        metadata = {}
+        with responses.RequestsMock() as api:
+            api.get(
+                sporttery.API + "getMatchCalculatorV1.qry",
+                body=PAGE.read_bytes() if body is None else json.dumps(body).encode(),
+            )
+            return sporttery.fetch_schedule(metadata=metadata, **options), metadata
+
+    return run
+
+
+def store(session, home, away, *, kickoff=KICKOFF):
+    teams = Team(name=home, aliases=[]), Team(name=away, aliases=[])
+    session.add_all(teams)
+    session.flush()
+    upsert_match(
+        session,
+        writer="test_schedule",
+        captured_utc="2026-11-04T00:00:00Z",
+        match_id=BAD,
+        source="jc",
+        league="合成测试联赛",
+        home_team_id=teams[0].id,
+        away_team_id=teams[1].id,
+        kickoff_utc=kickoff,
+        jc_num="周三005",
+        status="scheduled",
+    )
+
+
+def spoil(engine, monkeypatch, kind):
+    """Make the fifth listed match of the page impossible to store in one particular way."""
+    if kind == "two_owners":
+        approved = {"合成测试联赛": {"样本主队005": {"status": "approved", "canonical": "甲城"}}}
+        monkeypatch.setattr(sporttery, "load_aliases", lambda: approved)
+        with session_scope(engine) as session:
+            session.add_all([Team(name="甲城", aliases=[]), Team(name="乙城", aliases=["甲城"])])
+        return "竞彩规范队名存在多个既有身份：甲城"
+    if kind == "other_teams":
+        with session_scope(engine) as session:
+            store(session, "别的主队", "别的客队")
+        return f"{BAD} 在售场次与原有主客队身份不符"
+    if kind == "two_prices":
+        with session_scope(engine) as session:
+            store(session, "样本主队005", "样本客队005")
+            for choice, price in (("H", 1.5), ("D", 4.0), ("A", 6.0)):
+                session.add(
+                    Odds(
+                        match_id=BAD,
+                        pool="had",
+                        line=0,
+                        selection=choice,
+                        price=price,
+                        snapshot_utc=CAPTURED,
+                    )
+                )
+        return f"{BAD} 同一时刻出现互相矛盾的报价"
+    upsert = sporttery.upsert_match
+
+    def refuse(session, **values):
+        upsert(session, **values)
+        if values["match_id"] == BAD:
+            raise IntegrityError("INSERT INTO matches", {}, Exception("UNIQUE constraint"))
+
+    monkeypatch.setattr(sporttery, "upsert_match", refuse)
+    return "IntegrityError"
+
+
+def counts(engine):
+    with session_scope(engine) as session:
+        prices = dict(
+            session.execute(select(Odds.match_id, func.count()).group_by(Odds.match_id)).all()
+        )
+        return set(session.scalars(select(Match.match_id))), prices
+
+
+@pytest.mark.parametrize("kind", ["two_owners", "other_teams", "two_prices", "constraint"])
+def test_one_bad_listed_match_costs_only_itself(database, monkeypatch, fetch, kind):
+    reason = spoil(database, monkeypatch, kind)
+    matches, prices = counts(database)
+
+    (saved, quotes), metadata = fetch(run_id=RUN)
+
+    assert (saved, quotes) == (9, 27)
+    assert metadata["schedule_rejected"] == [
+        {
+            "match_id": BAD,
+            "jc_num": "周三005",
+            "league": "合成测试联赛",
+            "home": "样本主队005",
+            "away": "样本客队005",
+            "kickoff_utc": "2026-11-04T19:00:00.000000Z",
+            "reason": reason,
+        }
+    ]
+    after, priced = counts(database)
+    assert len(after - {BAD}) == 9 and (BAD in after) == (BAD in matches)
+    assert priced.pop(BAD, 0) == prices.get(BAD, 0), "Its own earlier prices stay as they were"
+    assert set(priced.values()) == {3} and len(priced) == 9
+    with session_scope(database) as session:
+        names = set(session.scalars(select(Team.name)))
+    if kind != "two_prices":
+        assert not names & {"样本主队005", "样本客队005"}, "Its new teams go with it"
+    queue = Path(database.url.database).parent / "state/alias_candidates/jc.json"
+    waiting = json.loads(queue.read_bytes())["合成测试联赛"]
+    assert len(waiting) == 18 and not {"样本主队005", "样本客队005"} & set(waiting)
+
+
+def test_a_page_where_nothing_fits_still_fails_as_a_whole(database, monkeypatch, fetch):
+    body = json.loads(PAGE.read_bytes())
+    day = body["value"]["matchInfoList"][0]
+    day["subMatchList"] = [r for r in day["subMatchList"] if r["matchId"] in (3900005, 3900012)]
+    assert len(day["subMatchList"]) == 2, "One listed match and one closed"
+    spoil(database, monkeypatch, "other_teams")
+    with pytest.raises(ValueError, match="身份不符"):
+        fetch(body)
+
+    def refuse(*args, **kwargs):
+        raise ValueError("格式变了")
+
+    monkeypatch.setattr(sporttery, "resolve_teams", refuse)
+    with pytest.raises(ValueError, match="格式变了"):
+        fetch()
+    assert counts(database)[0] == {BAD}
+
+
+def test_a_broken_disk_is_not_one_bad_match(database, monkeypatch, fetch):
+    upsert = sporttery.upsert_match
+
+    def fail(session, **values):
+        if values["match_id"] == BAD:
+            raise OSError("offline disk failure")
+        upsert(session, **values)
+
+    monkeypatch.setattr(sporttery, "upsert_match", fail)
+    with pytest.raises(OSError, match="offline disk failure"):
+        fetch()
+    assert counts(database) == (set(), {})
+
+
+def test_its_backup_row_is_not_reported_as_replaced(database, monkeypatch, fetch):
+    """The event is collected before the prices are written, so it has to go back with them."""
+    spoil(database, monkeypatch, "two_prices")
+    with session_scope(database) as session:
+        match = session.get(Match, BAD)
+        proof = dict(
+            url="https://trade.500.com/jczq/",
+            observed_utc="2026-11-04T01:00:00.000000Z",
+            kickoff_utc=match.kickoff_utc,
+            home_team_id=match.home_team_id,
+            away_team_id=match.away_team_id,
+            league=match.league,
+            jc_num=match.jc_num,
+            raw_sha256="0" * 64,
+        )
+    _, metadata = fetch(backup_fixtures={BAD: proof})
+    assert [row["match_id"] for row in metadata["schedule_rejected"]] == [BAD]
+    assert metadata["backup_reconciliations"]["events"] == []
+
+
+def collected(engine, fetch_body=None):
+    with responses.RequestsMock() as api:
+        api.get(
+            sporttery.API + "getMatchCalculatorV1.qry",
+            body=PAGE.read_bytes() if fetch_body is None else fetch_body,
+        )
+        jc, complete = cloud_feeds.collect_jc(
+            Path(engine.url.database),
+            {"through_beijing": "2026-11-04"},
+            date(2026, 11, 4),
+            1,
+            run_id=RUN,
+        )
+    assert complete
+    return jc | {"run_id": RUN}
+
+
+def header(jc, *, at=CAPTURED + timedelta(minutes=5), run=RUN):
+    return "\n".join(
+        header_lines(
+            {"collection": {"jc": jc}},
+            {},
+            {},
+            at,
+            run_id=run,
+            jc_sync_status="success",
+            jc_sync_run_id=run.rsplit("-", 1)[0],
+            jc_publish_status="success",
+        )
+    )
+
+
+def test_the_report_names_the_lost_match_and_the_page_counts_as_read(database, monkeypatch):
+    spoil(database, monkeypatch, "other_teams")
+    jc = collected(database)
+    # Not an error of the official site: nothing that waits for a healthy site may stop.
+    assert jc["status"] == jc["schedule_status"] == "complete"
+    assert jc["errors"] == jc["failed_stages"] == []
+    assert jc["schedule_updated_utc"] == "2026-11-04T03:30:00.000000Z"
+    assert (jc["schedule_matches"], jc["odds_snapshots"]) == (9, 27)
+    line = (
+        "竞彩在售名单有 1 场没存进库，新赔率也没有，别的场次照常："
+        f"周三005 样本主队005 对 样本客队005（合成测试联赛），{BAD} 在售场次与原有主客队身份不符。"
+    )
+    assert "本次" + line in header(jc).splitlines()
+    assert "归档最近一次" + line in header(jc, run="765432100-2").splitlines()
+    assert "没存进库" not in header(jc | {"schedule_status": "failed"})
+    assert "没存进库" not in header(jc, at=CAPTURED - timedelta(minutes=5))
+
+
+def test_a_page_without_trouble_says_nothing(database):
+    jc = collected(database)
+    assert "schedule_rejected" not in jc and jc["schedule_matches"] == 10
+    assert "没存进库" not in header(jc)
diff --git a/tests/test_t190_schedule.py b/tests/test_t190_schedule.py
index ce5ac6a..5b48fc1 100644
--- a/tests/test_t190_schedule.py
+++ b/tests/test_t190_schedule.py
@@ -174,7 +174,7 @@ def test_national_approved_alias_and_alternative_do_not_record_use(seeded, monke
         assert session.get(Team, 1).aliases == session.get(Team, 2).aliases == []
 
 
-def test_identity_mismatch_still_raises_only_for_offered_matches(seeded, monkeypatch):
+def test_identity_mismatch_is_counted_when_paused_and_named_when_offered(seeded, monkeypatch):
     engine, _, _ = seeded
     with session_scope(engine) as session:
         _prior(session)
@@ -183,8 +183,10 @@ def test_identity_mismatch_still_raises_only_for_offered_matches(seeded, monkeyp
         _, meta = _fetch(_body())
     assert meta["paused_skipped"] == {"identity_mismatch": 1, "unknown_team": 1}
     capture_at(monkeypatch, AT + timedelta(minutes=5))
-    with pytest.raises(ValueError, match="在售场次与原有主客队身份不符"):
-        _fetch(_body(selling=True))
+    (saved, _), meta = _fetch(_body(selling=True))
+    assert saved == 1, "The other offered match is kept"
+    (lost,) = meta["schedule_rejected"]
+    assert lost["match_id"] == KEY and lost["reason"].endswith("在售场次与原有主客队身份不符")
     with session_scope(engine) as session:
         assert session.get(Match, KEY).home_team_id == 3
 
````
