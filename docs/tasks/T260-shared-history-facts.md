# T260 读历史省内存：一样的字、一样的时间只存一份

## 来源

- 审查窗口 2026-12-28 09:41、10:39 给的：照现在的程序，国内联赛的数据补进来以后，大考那台机器装不下（见 [T197](T197-domestic-leagues-of-cup-teams.md) 补正二第四节）。它试出一个改法，连补丁和测试一起给了，就是附一、附二。
- Claude 读了补丁和它改的几段程序，在主干加 #563 的副本上装过，跑了新测试、照着弄坏了 12 处（见「写单时试做过的」）。带数据的整库上的那几样，是核对窗口 12-28 跑的。
- **所有者 2026-12-28 21:44 同意开工**：看过卡片、点了允许的话里有「大考的程序先改省内存。同意这样补，让 Codex 开工。」「都不包括合并和安装，那些另外问。」（整段见 [T197-2](T197-2-domestic-leagues-backfill.md)「来源」）。#563 合并以后，「做 T260」那一段贴给 Codex 就开始。

## 大白话

- 模型每次读历史，要把库里十几万场比赛搬进内存。同一页里的几十行，每一行都各带一份一模一样的来源、编号、时间、指纹。一样的东西，存了几十遍。
- 十几万场里，有首发的四万三千场、有事件的四万五千场，都不到三分之一。什么都没有的那些，也一场做了一张「空白表」。
- 改法：一样的只存一份，别处都指过去；没有技术数据的比赛共用一张空白表。怎么算、用什么参数、选哪些比赛，一样不动，算出来的数一个不差。
- 为什么要赶在前面做：大考最重的一周现在用 11.8 GB，机器一共 16 GB，刚好够。接着要补英冠、巴甲、法乙和国内联赛，比赛要多六成，不先省下来就装不下。
- 它帮我们比赔率多知道什么：它自己不多知道什么；没有它，国内联赛和升班马的历史就进不了大考。

## 怎么交

- 分支 `codex/T260-shared-history-facts`，从最新的主干开；一个 PR，标题 `【AI交接】T260: 读历史省内存，一样的字和时间只存一份`。
- **等 #563（T226）合并以后开工**：它改过 `history.py` 的同一段，附一就是照装好它以后的主干做的。
- 不动工作流文件，DeepSeek 能合。每天的正式预测也读这份历史，所以合并以后核对窗口派一班 `operation=predict` 确认。
- 可以整个退，退了只是多占内存。
- **什么时候装好**：T197-2 的数据进库以前，T245 的试跑以前。试跑和真跑之间不动它。

## 现状（主干 `b8ae2be3` 加 #563 的头 `bb062cbf` 试合出来的树；行号是 `grep -n` 取的）

重复的地方一共五处，前四处在 `src/zucai/predict/goal_pricing/history.py`，第五处在同一个文件夹的 `t164_players.py`：

1. `_read_observations`（第 274–344 行）：库里一行做成一条 `_Observation`。每一行都现做一个采集时间（第 306 行）、两个可用时间（第 328、329 行），来源、编号、键、主客、值各带一份，带出处的再加一个七格的快照（第 330–338 行）。一页几十行，这些几乎全一样。
2. `_read_event_pages`（第 415–437 行）：同一页事件隔几天采一次，没变的话每次都存一份一样的键名单（第 436 行）。
3. `_known_results`（第 722 行）：每场比赛从表里取出来，又带一份自己的编号、赛事、开球时间；赛程表 `self._fixtures` 里已经有一份。
4. `view`（第 1001–1011 行）：每一场都走一遍 `_add_technical`，没有技术数据的也做一套空的；没有缺阵名单的，每场也各做一份「不知道」。
5. `_read_lineup_captures`（第 432–490 行）：一次采集存一份场次编号、指纹、原件位置和首发名单里的球员编号（第 481–488 行）。

正式模型每天出预测、新模型每天试算、大考，读的都是这份历史。

## 量到的（12-28；一个进程，进程最高）

| 库、跑什么（没写的都是留出 10-18 那一周，不抽查） | 现在 | 改完 |
|---|---:|---:|
| 一半技术数据（3,263 场有首发，共 13,811 场） | 1,404 MB | 960 MB |
| 中等库（6,526／13,811 场） | 1,988 MB | 1,272 MB |
| 中等库加别的全部比赛（6,526／159,004 场） | 4,628 MB | 3,265 MB |
| **整库**（数据提交 `0e717f58`，那一周 382 场） | 8,659 MB | 5,329 MB |
| 整库，同一周加抽查 7 场 | 10,995 MB | 7,148 MB |
| 整库，每天的正式预测（第 581 班那一批，三天 12 场） | 3,364 MB | 1,544 MB |
| 整库，每天试算新模型（同上） | 6,200 MB | 4,369 MB |

- 前三行是审查窗口量的：三个逐场文件（预测、对照、系数）改前改后逐字节一样，时间没变慢。
- 整库那四行是核对窗口量的，程序的底子是 12-27 的主干 `c4d8997a`。四行依次——整机最高：9,495 → 6,174、11,797 → 7,987、4,204 → 2,372、7,007 → 5,119 MB；用时：1,338 → 1,170、3,661 → 3,160、244 → 180、952 → 833 秒。
- **算出来的一个数不差**：大考的三个逐场文件（抽查和不抽查两遍）、每天的预测和投影 6 个文件、新模型试算的 3 份附件，老新都逐字节一样；抽查对不上的 0 场，截点以后的数用了 0 个。
- 每天正式模型那条路，两份库上各算 15 场，除了用时一个字不差；最大那份库读历史和计算那一段从 1,983 降到 1,404 MB。
- **推的，不是量的**（审查窗口照整库实测重推）：两批国内联赛都补完，留出约 10 GB。抽查那一段还有另一处省法，在 [T245 补正一](T245-replay-shards.md) 第 4 条（12-28 整库量过，又省一成二）：两样都装上，进程 11.4 到 11.8 GB，**整机 12.3 到 12.8 GB**，离丁那条 14 GB 的线还有一格多；只装本单，整机 13.8 到 14.3 GB，正好踩线。两样都不装，留出 17 GB、抽查 21 GB 多。

## 范围

1. `_read_observations`：一次读取里，同样的采集时间、同样的两个可用时间、同样的来源／编号／键／主客、同样的值、同样的快照，只留一份。
2. `_read_event_pages`：一样的键名单只留一份。
3. `_known_results`：编号、来源、赛事、开球时间、主客，和赛程表里一样的就指过去，不一样的照旧用自己的。
4. `view`：一场的技术数据、事件、教练哪样都没有的，共用一张空白表；没有缺阵名单的，同一种原因共用一格「不知道」。
5. `_read_lineup_captures`：场次编号、指纹、原件位置、球员编号，一样的只留一份。
6. 新测试一份，见附二。

**共用只限在一次读取里，不许做成整个进程共用。** 审查窗口第一版就是整个进程共用一格「没有名单」，有一个老测试往里面写东西，后面 13 个测试跟着错。附二里有一条测试专门守着这个。

参考改法是附一（两个文件，加 66 行、去 36 行），不是必须照抄，做到上面六条就行。

## 不做

- 不改怎么算、用什么参数、选哪些比赛、一场算哪几行。
- 不改存档、库表、读库的语句。
- 不换数的类型（比如改成短一半的小数）：换了就不能保证一个数不差。
- 不动 T245 那四处省内存的（在 `t164_replay.py`，#565）。
- 不动工作流文件，不动几道时间的顶。

## 验收标准

甲、测试（Codex）

1. `pytest -q` 全绿；`ruff check src tests`、`ruff format --check src tests` 通过。PR 里贴 `git diff --stat`，程序只动 `history.py`、`t164_players.py` 两个文件。
2. 新测试先在没改的主干上跑一遍，附二那 7 条全不过；改完全过。两遍的输出都贴上。
3. 照着弄坏下面八处，每处写明哪条测试抓到：空白表做成整个进程共用；有事件页的也当空白；有教练页的也当空白；完整口径漏看全套统计；两种「没有名单」的原因混成一种；有名单的也共用；两个可用时间写成同一个；快照漏了主客。
4. 体检命令 `python -m zucai.predict.goal_pricing.health_check` 改前改后各跑一遍，**一个数都不许变**。拿不到整库就用手上的副本，写明是哪一份（带库的指纹）。现在的数（核对窗口 12-28，数据提交 `c658f2f9`、主干 `b8ae2be3`）：事件采到 45,215、训练读到 43,714；首发 42,734、看教练那一栏 42,414；球员数据 31,800、31,084；红线 0。

乙、整库比（核对窗口，合并前；断网，同一台机器，一次一个进程）

整库三样 12-28 已经量过，都过（见「量到的」），底子是 12-27 的主干。合并前换成**试合出来的那棵树**（带上 #563、#565；#565 没合并就把它一起试合），再走一遍短的，抽查那一样不用再跑：

| 跑什么 | 要看到 |
|---|---|
| 留出 10-18 那一周，不抽查 | 三个逐场文件老新逐字节一样；内存最高比改前低 |
| 每天出预测那条路，当天在卖的全部比赛，正式模型和新模型试算各一遍 | 逐场那一段除了用时逐字节一样；内存最高比改前低 |

用时照实记；慢了一成以上，先查清为什么再往下。大考的成绩一概不看、不报。

丙、合并后（核对窗口派一班 `operation=predict`，Claude 核）

1. 正式模型还是 `t148-v1`，参数指纹和前一班一样；在卖的比赛场场有预测；日志里没有还原或读历史的报错。
2. 出预测那一步的用时照实记。

丁、国内联赛补进来以前（写进 T197-2 的单子，核对窗口量）：在试合出来的库副本上，把乙那三样再量一遍。整机最高过了 14 GB 就停下来，告诉所有者，不悄悄少补。

## 以后要补

- 没有。丁那一步量下来还装不下，再另开单子。

## 和别的单子的关系

- #563（T226）：改同一段，它先。
- #565（T245）：它省的是大考自己那四处，在 `t164_replay.py`，和本单不撞；两样叠起来用。
- T248：也改 `_read_observations` 开头那几行。谁后做，谁先合一次主干、把两处对上。
- T215-2、T216-1：也改 `history.py`，不是同一段；谁后交谁先合一次主干。
- T247、T249、T254、T256：不动这两个文件。

## 写单时试做过的

- 数都是审查窗口的：主干 `b8ae2be3` 加当时开着的 11 个 PR，相关的 96 个测试文件 1,252 条全过；照着弄坏 18 处，处处抓到；把训练行每一格都改成「一写就报错」，相关的 1,245 条测试全过，说明程序自己从来不往里写。整套没跑。
- Claude 12-28 在主干加 #563 的副本上（断网）：附二 7 条，没改时全不过，装上附一全过；`ruff` 过。照着弄坏 12 处：附二抓到 10 处；「两个可用时间写成同一个」由老测试 `tests/test_t142_history.py` 抓到；「不一样的也换成赛程表的」没有测试抓得到——今天这两边总是一样的，那一句「一样才换」是保险。
- 没试的：装好 #563、#565 以后的整库（归验收乙）；「去掉一样」那四格；GitHub 的机器；每天那条链真跑一班。

### 附一：参考改法（审查窗口写的）

186 行、8424 字节，SHA-256 `68dc2316162f06b6b3a6346e39e1e4fa12e245afd4d7d3b75016bf084fb0193b`（末尾一个换行）。底子是装好 #563 以后的主干。

```diff
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index 30e0a98..674e187 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -299,45 +299,56 @@ def _read_observations(
     ).where(*conditions)
     if require_regular_time:
         query = query.where(model.eligible_90.is_(True), model.extra_time_included.is_(False))
+    # Every row of a page repeats its texts and clocks: keep one object of each.
+    texts, clocks = {}, {}
     for row in session.execute(query.execution_options(yield_per=4096)):
         match = fixtures[row.match_id]
         if row.team_id != match[f"{row.side}_id"]:
             continue
-        kickoff, captured = match["kickoff_utc"], utc(row.captured_utc)
+        kickoff, captured = match["kickoff_utc"], clocks.get(row.captured_utc)
+        if captured is None:
+            captured = clocks[row.captured_utc] = utc(row.captured_utc)
         # Team lineups may genuinely have been observed before kickoff.
         if model is not MatchLineup and captured <= kickoff:
             continue
         value = decode(row)
         if value is None:
             continue
-        assumption = dict(
-            kickoff=kickoff,
-            captured=captured,
-            available=row.available_utc,
-            basis=row.availability_basis,
+        assumption = kickoff, captured, row.available_utc, row.availability_basis
+        known = clocks.get(assumption)
+        if known is None:
+            known = clocks[assumption] = tuple(
+                effective_technical_time(*assumption, policy=policy) for policy in POLICIES
+            )
+        provider, fixture_id, key, side = (
+            texts.setdefault(text, text)
+            for text in (row.provider, row.provider_fixture_id, row.record_key, row.side)
         )
+        value = texts.setdefault(value, value)
+        snapshot = None
+        if stat_provenance:
+            snapshot = (
+                row.match_id,
+                provider,
+                fixture_id,
+                side,
+                row.endpoint,
+                captured,
+                row.raw_sha256,
+            )
+            snapshot = texts.setdefault(snapshot, snapshot)
         by_match[row.match_id].append(
             _Observation(
                 captured=captured,
                 version=row.version,
-                provider=row.provider,
-                fixture_id=row.provider_fixture_id,
-                key=row.record_key,
-                side=row.side,
+                provider=provider,
+                fixture_id=fixture_id,
+                key=key,
+                side=side,
                 value=value,
-                conservative=effective_technical_time(**assumption),
-                three_hours=effective_technical_time(**assumption, policy=THREE_HOURS),
-                snapshot=(
-                    row.match_id,
-                    row.provider,
-                    row.provider_fixture_id,
-                    row.side,
-                    row.endpoint,
-                    captured,
-                    row.raw_sha256,
-                )
-                if stat_provenance
-                else None,
+                conservative=known[0],
+                three_hours=known[1],
+                snapshot=snapshot,
                 missing_reason=row.missing_reason if stat_provenance else None,
             )
         )
@@ -414,6 +425,7 @@ def _events_by_side(rows):
 
 def _read_event_pages(root):
     pages = defaultdict(list)
+    members = {}
     if root is None:
         return pages
     for row in iter_audit(root / AUDIT_FILE):
@@ -433,7 +445,8 @@ def _read_event_pages(root):
             or not all(isinstance(key, str) for key in keys)
         ):
             continue
-        pages[row["provider_fixture_id"]].append((captured, frozenset(keys)))
+        keys = frozenset(keys)
+        pages[row["provider_fixture_id"]].append((captured, members.setdefault(keys, keys)))
     return dict(pages)
 
 
@@ -720,6 +733,11 @@ class HistoryCorpus:
         rulings = {}
         selected = []
         for row in visible.to_dict("records"):
+            # The fixture table already holds these texts and clocks: do not keep a second copy.
+            fixture = self._fixtures.get(row["match_id"], row)
+            for field in ("match_id", "source", "league", "kickoff_utc", "home", "away"):
+                if fixture.get(field) == row[field]:
+                    row[field] = fixture[field]
             members = groups.get(row["match_id"], (row["match_id"],))
             # A link can predate the listed source's score. The link alone proves no ruling.
             if row["match_id"] in entries:
@@ -996,19 +1014,27 @@ class HistoryCorpus:
         earned_feature_names(extended=extended_technical, metric_profile=metric_profile)
         cutoff = utc(as_of)
         rows = self._known_results(cutoff)
-        if metric_profile == FULL_METRIC_PROFILE:
+        full_profile = metric_profile == FULL_METRIC_PROFILE
+        if full_profile:
             rows = _full_training_rows(rows)
+        options = dict(extended_technical=extended_technical, metric_profile=metric_profile)
+        observed = [self._statistics, self._events]
+        observed += [self._full_statistics, self._full_coaches] if full_profile else [self._coaches]
+        # Most rows have no technical page and no list; those share one read-only blank.
+        blank, unknown = {"member_ids": ()}, {}
+        self._add_technical(blank, cutoff, policy, **options)
+        del blank["member_ids"]
         for row in rows:
-            self._add_technical(
-                row,
-                cutoff,
-                policy,
-                extended_technical=extended_technical,
-                metric_profile=metric_profile,
-            )
+            if any(member in pages for member in row["member_ids"] for pages in observed):
+                self._add_technical(row, cutoff, policy, **options)
+            else:
+                row.update(blank)
             if self._absences is not None:
                 archive = self._absence_reader(metric_profile)
-                row.update(archive.cells(row, cutoff, mode="training"))
+                cells = archive.cells(row, cutoff, mode="training")
+                if cells["home_absence"]["source"] is None:
+                    cells = unknown.setdefault(cells["home_absence"]["reason"], cells)
+                row.update(cells)
         if not with_schedule:
             return rows
         schedule = self._calendar(rows, cutoff, policy, metric_profile)
diff --git a/src/zucai/predict/goal_pricing/t164_players.py b/src/zucai/predict/goal_pricing/t164_players.py
index 42f58c8..524376a 100644
--- a/src/zucai/predict/goal_pricing/t164_players.py
+++ b/src/zucai/predict/goal_pricing/t164_players.py
@@ -431,6 +431,7 @@ class _LineupCapture:
 
 def _read_lineup_captures(path, records, fixtures):
     captures = defaultdict(list)
+    shared = {}
     clocks, kickoffs = defaultdict(list), defaultdict(set)
     for (match, side), rows in records.items():
         for row in rows:
@@ -459,7 +460,10 @@ def _read_lineup_captures(path, records, fixtures):
             ids = [key.removeprefix(prefix) for key in keys if key.startswith(prefix)]
             if any(not player.isascii() or not player.isdecimal() for player in ids):
                 continue
-            fixture, sha256 = row["provider_fixture_id"], row["raw_sha256"]
+            fixture, sha256, location = (
+                shared.setdefault(row[field], row[field])
+                for field in ("provider_fixture_id", "raw_sha256", "raw_location")
+            )
             starts = kickoffs[fixture]
             kickoff = next(iter(starts)) if len(starts) == 1 else None
             clocks_for_capture = clocks.get((fixture, side, captured, sha256))
@@ -483,8 +487,8 @@ def _read_lineup_captures(path, records, fixtures):
                     effective,
                     kickoff,
                     sha256,
-                    row["raw_location"],
-                    tuple(sorted(int(player) for player in ids)),
+                    location,
+                    tuple(sorted(shared.setdefault(int(player), int(player)) for player in ids)),
                 )
             )
     return captures
```

### 附二：测试（审查窗口写的，整份是新文件 `tests/test_history_repeats.py`）

137 行、5969 字节，SHA-256 `ad9de72bca84783dca1ec027ae78281f016c4eb32595ebcd6d765f1373de5a2b`（末尾一个换行）。

```python
"""A long history repeats its facts: each one is kept once, and no number changes."""

import json

import pandas as pd
import pytest

from test_t142_history import KICKOFF, _coach, _event, _fixture, _stat
from test_t142_history import db_session as db_session
from zucai.models import MatchStat
from zucai.predict.goal_pricing import absence_history, history, t164_players
from zucai.stats_audit import AUDIT_FIELDS

AT = KICKOFF + pd.Timedelta(days=60)
PROFILES = (
    {},
    dict(extended_technical=True),
    dict(extended_technical=True, metric_profile=history.FULL_METRIC_PROFILE),
)


@pytest.fixture
def corpus(db_session):
    games = [
        _fixture(db_session, f"apif:{n}", kickoff=KICKOFF + pd.Timedelta(days=4 * n))
        for n in range(1, 8)
    ]
    for side in ("home", "away"):
        _stat(db_session, games[0], "shots", side, 3, 9)
        _stat(db_session, games[0], "corners", side, 3, 9)
        _coach(db_session, games[1], side, 3, 77)
        _event(db_session, games[2], side, side, 3, "Card", "Red Card", 60)
        _stat(db_session, games[3], "offsides", side, 3, None)
    for row in db_session.new:
        if isinstance(row, MatchStat):
            row.raw_sha256 = "a" * 64  # one page, many rows
    db_session.flush()
    return history.HistoryCorpus(db_session)


def _one(values):
    return len({id(value) for value in values}) == 1


def test_a_page_keeps_one_object_of_each_text_clock_and_value(corpus):
    rows = corpus._statistics["apif:1"]
    assert len(rows) == 4
    for field in ("captured", "provider", "fixture_id", "conservative", "three_hours"):
        assert _one(getattr(row, field) for row in rows), field
    shots = [row for row in rows if row.key.endswith("shots")]
    assert [row.value for row in shots] == [("shots", 9.0)] * 2 and _one(r.value for r in shots)
    full = corpus._full_statistics["apif:1"]
    assert _one(row.snapshot for row in full if row.side == "home")
    assert {row.side for row in full} == {row.snapshot[3] for row in full} == {"home", "away"}


def test_a_result_row_points_at_the_texts_and_clock_of_its_fixture(corpus):
    rows = corpus.view(AT)
    assert len(rows) == 7
    for row in rows:
        fixture = corpus._fixtures[row["match_id"]]
        for field in ("match_id", "source", "league", "kickoff_utc"):
            assert row[field] is fixture[field], field


@pytest.mark.parametrize("options", PROFILES)
def test_games_without_a_page_share_one_blank_and_read_like_the_long_way(corpus, options):
    rows = {row["match_id"]: row for row in corpus.view(AT, with_schedule=False, **options)}
    for row in rows.values():
        long_way = dict(member_ids=row["member_ids"])
        corpus._add_technical(long_way, AT, history.CONSERVATIVE, **options)
        assert {key: row[key] for key in long_way} == long_way
    assert rows["apif:1"]["home_stats"] == {"shots": 9.0, "corners": 9.0}
    assert [rows[f"apif:{n}"]["home_coach_id"] for n in (1, 2, 3)] == [None, 77, None]
    assert rows["apif:3"]["home_events"]["red_minutes"] == (60,)
    if options == PROFILES[-1]:
        assert rows["apif:4"]["team_blank_counts"]["offsides"]["missing"] == 2
    for key in ("home_stats", "away_stats", "home_events", "away_events"):
        assert rows["apif:5"][key] == {}
        assert rows["apif:5"][key] is rows["apif:6"][key] is rows["apif:7"][key], key


class _Lists:
    """Two games have a real list; the others have none, for two different reasons."""

    def cells(self, row, cutoff, *, mode):
        assert mode == "training"
        game = int(row["match_id"].removeprefix("apif:"))
        if game > 2:
            return absence_history._unknown("no_page" if game % 2 else "index_missing")
        return {
            f"{side}_absence": absence_history._cell(count=game, source="backfilled")
            for side in history._SIDES
        }


def test_games_without_a_list_share_their_cells_inside_one_reading_only(corpus):
    corpus._absences = _Lists()
    first, second = ({row["match_id"]: row for row in corpus.view(AT)} for _ in range(2))
    for row in first.values():
        expected = corpus._absences.cells(row, AT, mode="training")
        assert {key: row[key] for key in expected} == expected
    for key in ("home_absence", "away_absence"):
        assert first["apif:3"][key] is first["apif:5"][key] is first["apif:7"][key]
        assert first["apif:4"][key] is first["apif:6"][key]
    # A caller that writes into its own rows cannot reach the next reading.
    first["apif:3"]["home_absence"]["listed"] = True
    first["apif:5"]["home_stats"]["shots"] = 1.0
    assert not second["apif:3"]["home_absence"]["listed"]
    assert second["apif:5"]["home_stats"] == {}


def test_captures_of_an_unchanged_page_share_their_members(tmp_path):
    base = dict.fromkeys(AUDIT_FIELDS, "") | dict(
        provider_fixture_id="100",
        outcome="ingested",
        raw_sha256="a" * 64,
        raw_location="fixture://page",
    )
    lineup = json.dumps(dict(valid_keys=["home:team", "home:start:4242", "home:start:777"]))
    events = json.dumps(dict(record_keys=["home:60", "away:75"], rejected=0))
    rows = [
        base | dict(captured_utc=f"2024-09-10T1{hour}:00:00Z", endpoint=endpoint, detail=detail)
        for hour in range(2)
        for endpoint, detail in (("lineups", lineup), ("events", events))
    ]
    audit = tmp_path / history.AUDIT_FILE
    audit.parent.mkdir(parents=True)
    pd.DataFrame(rows, columns=AUDIT_FIELDS).to_csv(audit, index=False)

    captures = t164_players._read_lineup_captures(audit, {}, {})["100", "home"]
    assert [row.starters for row in captures] == [(777, 4242)] * 2
    assert _one(row.starters[1] for row in captures)
    assert _one(row.sha256 for row in captures) and _one(row.location for row in captures)
    pages = history._read_event_pages(tmp_path)["100"]
    assert [keys for _, keys in pages] == [{"home:60", "away:75"}] * 2
    assert _one(keys for _, keys in pages)
```
