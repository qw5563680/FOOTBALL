# T253 周一录 football-data：球队表和比赛表只读一次

## 来源

- 小毛病清单 C47 的前一半。每个周一（按 UTC 算）的头一班要下载 football-data 的 15 份成绩单，接口采集那一步 2026-12-14 用了 88.6 分钟（第 463 班），12-21 用了 131.0 分钟（第 535 班），上限是 180 分钟（两个数 Claude 照 GitHub 的记录算的）。审查窗口照涨速估：2027 年 2 月中旬前后会碰到上限。碰到上限那一班，预测照出，可那一班的接口数据发不出来（12-14 第 462 班就是这样，那时候上限是 60 分钟）。
- 原因、改法、试做都是审查窗口 12-27 做的；行号 Claude 对过主干，附一、附二 Claude 读过、过了代码风格检查，没有自己跑。
- 按「上线前修」排，不插队。**开工要等所有者说「做 T253」。**

## 大白话

- 每个周一，程序从 football-data 下载 15 份成绩单，三千一百多场（审查窗口数的 12-21 那 15 份），一场一场录进库。
- 现在每录一场，都把全部 6,700 支球队的名册从头翻一遍找人；碰上连着竞彩的，又把 15.9 万场比赛的总表从头读一遍。名册和总表越来越厚，录得就越来越慢。
- 改成：开工先翻一遍、记在手边，后面直接查。录进去的东西一个字不变。

## 怎么交

- 实现：Codex。分支 `codex/T253-fd-read-once`，从最新的主干开；一个 PR，标题 `【AI交接】T253: 周一录 football-data，球队表和比赛表只读一次`。
- 不动工作流文件，DeepSeek 能合。不改库的格式，能整个退。
- 合并后派一班 `operation=daily` 确认（核对窗口派、盯；派之前、派之后都看队列）。平日那班不下载这些成绩单，只能看「还原、存档照旧，预测一个字不变」。**提速要等装上以后头一个周一的那班才看得到**，回执等那一班。

## 写单时查过的三样

1. **会不会和别的单子改到同一个文件**：本单改 `src/zucai/fd_stats_links.py`、`src/zucai/sources/fd_ingest.py`、`src/zucai/stats_storage.py`，加一个新测试文件。开着的 PR 都不改这三个文件（12-27 晚查的）。没开工的单子里，T248 也改 `stats_storage.py`，不是同一段：谁后合谁先把主干合进来。
2. **数法**：下面的秒数是审查窗口在自己机器上量的，只用来比快慢；「几张表一样」是把旧程序、新程序录完的两个库逐张表比。
3. **拿不拿得到数据**：测试只用现成的小样本和临时小库，不联网。整库的对比要真下载的原件，核对窗口做。

## 现状（主干 `e44777c7`）

慢在同一张表反复从头读，一共三处：

1. **录赛果**：`src/zucai/sources/fd_ingest.py` 第 83–94 行 `_lookup`、第 116–121 行 `_team` 里查别名归谁：每场的每个队名，都把整张球队表读一遍、把每支球队的每个写法整理一遍。
2. **录技术统计**：`src/zucai/stats_storage.py` 第 706 行，`ingest_fd` 开头已经读好一份全部球队和全部比赛；可每遇到一场连着竞彩的，`store_rows` 第 272 行又整个重读一遍。
3. **查对照**：`src/zucai/fd_stats_links.py` 第 108–120 行 `_canonical_fd_team`：每查一个队，把所有球队的所有写法重新整理一遍。第 334 行 `validate_fd_links` 也走这里，而它每一班每一步的还原和存档都要跑：现在 286 条对照要 13.8 秒，对照一周多三十几条，会一直涨。

## 范围

三处都是「读一次、记住」，规矩和报错的话一个字不改：

1. **录赛果**：一份成绩单只读一次球队表。这份成绩单自己新加了球队、新挂了别名，就补记进去；哪一行被拒收、撤回了，把记住的扔掉重读（撤回的那一行可能新建过球队）。
2. **录技术统计**：把 `ingest_fd` 开头读好的那一份传给 `store_rows`，不重读。别的地方调用 `store_rows`，照老样子自己读。
3. **查对照**：所有球队的写法只整理一次，后面直接查。
4. 配不上的照旧不配；两支球队同一个写法照旧报「存在歧义」；有一支球队的写法整理不了（只剩「FC」这种），照旧每一行都拒收。
5. 新测试照附二。**老测试一条不改。**

参考改法是附一，参考测试是附二；不是必须照抄，做到上面五条就行。

## 不做

- 不改认队的规矩、配对的规矩、报错的话，不改存什么，不改库的格式。
- 不改每周下载几份、哪天下载，不动 180 分钟的上限。
- C47 的后一半（每一班还原技术数据还要十来分钟）不在这里，另外出单。
- 别处还有同样「为一个名字读一遍全表」的写法，这次不动（见「以后要补」）。

## 验收标准

甲、交审时（Codex）
1. 附二的 11 条先在没改的主干上跑一遍：3 条不过（`test_result_import_reads_the_teams_once_per_file`、`test_statistics_import_reads_teams_and_matches_once_per_file`、`test_link_check_spells_each_team_once`，专管「不许越读越多」的那三条）、8 条过；改了以后全过。
2. `pytest -q` 全绿；`ruff check src tests`、`ruff format --check src tests` 通过。PR 里贴 `git diff --stat`：三个程序文件、一个新测试文件，没有别的。

乙、合并前（核对窗口，断网，整库）
1. 同一台机器、同一份真库，用最近一个周一真下载的 15 份原件，旧程序和新程序各录一整遍：每一张表逐行一样，写出来的审计文件一样（`unmatched_teams.csv` 里「头一次看到」的钟点除外）。
2. 录赛果、录技术统计两段，各自都快 5 倍以上。写倍数，不写秒数：GitHub 的机器快慢能差一倍。
3. 体检 `--compare` 差 0 行；当天一批正式预测逐场相同。

丙、合并后（核对窗口派一班 `operation=daily`；Claude 核）
1. 每一步照旧，还原、存档成功，预测照出。
2. 装上以后头一个周一的那班：接口采集那一步用了多久、比 12-21 的 131.0 分钟和装上之前最近一个周一短多少，写进回执。

## 以后要补（记进任务表）

- GitHub 机器上的真实用时、带全部技术数据的大库，写单时都没试过（审查窗口用的离线库里技术数据只有一小部分）。
- 同样的写法还有六处，平时一次只查几个、不碍事，这次没动：`sources/teams.py` 第 51–67 行、`sources/sfc.py` 第 50 行、`sources/apif_ingest.py` 第 88 行、`sources/fdorg_ingest.py` 第 67 行、`sources/jc_identity.py` 第 123 行、`sources/sporttery_aliases.py` 第 112、119 行。哪天一次要查很多个，照本单的办法改。

## 试过的结果（审查窗口，断网；Claude 没重跑）

12-21 那班真下载的 15 份原件，旧程序和新程序各跑一整遍：

| | 旧 | 新 |
| --- | ---: | ---: |
| 录赛果，15 份 | 1,721 秒 | 168 秒 |
| 录技术统计，9 份 | 1,565 秒 | 93 秒 |
| 查一遍对照（286 条） | 13.8 秒 | 5.6 秒 |

- 二十多张表、写出来的文件、函数的返回值全一样；唯一不同的是 `unmatched_teams.csv` 里「头一次看到」的钟点。
- 附二 11 条：没改的主干 3 条不过、8 条过；改了全过。故意改坏 19 处，每一处都有测试抓到。
- 整套测试（和 T246 的修法、T251 的附一附二一起装在 `c4d8997a` 上）：9,289 过、0 不过、1 跳过。
- 和开着的九个 PR 逐个试合都合得上；T248、T210-4、T243、T249、T226、T250 的参考补丁也都还装得上。
- 线上能省多少是推的：第 535 班那 131 分钟里，这两段约 40 分钟和 30 分钟，照上面的倍数会降到几分钟，整步一小时出头。没在 GitHub 上量过。

## 附一：参考改法（274 行、12,026 字节，SHA-256 `ae618adcb7a1987360a3f621f38d65ee2da24c1f35bbd51fe6ed1bfed2088398`，主干 `e44777c7` 上装得上）

```diff
diff --git a/src/zucai/fd_stats_links.py b/src/zucai/fd_stats_links.py
index 0f99c7b..d51ea11 100644
--- a/src/zucai/fd_stats_links.py
+++ b/src/zucai/fd_stats_links.py
@@ -4,7 +4,9 @@ import hashlib
 import json
 import math
 import re
+from collections import defaultdict
 from datetime import timedelta
+from functools import cached_property
 from types import SimpleNamespace
 
 from sqlalchemy import select
@@ -105,14 +107,22 @@ def _formal(entry):
     return normalize_team(name)
 
 
+class _TeamRows(list):
+    """Team rows whose spellings are read once, not again for each side of each match."""
+
+    @cached_property
+    def spelled(self):
+        found = defaultdict(list)
+        for team in self:
+            labels = (team["name"], *team["aliases"])
+            for key in {normalize_team(label).casefold() for label in labels}:
+                found[key].append(team)
+        return found
+
+
 def _canonical_fd_team(teams, entry):
     name = _formal(entry)
-    candidates = [
-        t
-        for t in teams
-        if normalize_team(t["name"]).casefold() == name.casefold()
-        or name.casefold() in {normalize_team(a).casefold() for a in t["aliases"]}
-    ]
+    candidates = teams.spelled.get(name.casefold(), ())
     if len(candidates) != 1 or candidates[0]["name"].startswith(("fd:", "fdorg:", "apif:")):
         raise ValueError("FD 正式别名未唯一映射到既有规范球队")
     # A separate historical English name is not a provider fixture ID binding.
@@ -216,7 +226,9 @@ def _attach_result_groups(db, matches):
 
 
 def _session_context(session):
-    teams = [_model_dict(t, ("id", "name", "aliases")) for t in session.scalars(select(Team))]
+    teams = _TeamRows(
+        _model_dict(t, ("id", "name", "aliases")) for t in session.scalars(select(Team))
+    )
     matches = [
         _model_dict(
             m,
@@ -346,7 +358,7 @@ def validate_fd_links(db):
     links = rows("fd_stats_links", FD_LINK_COLUMNS)
     if not links:
         return {}
-    teams = rows("teams", ("id", "name", "aliases"))
+    teams = _TeamRows(rows("teams", ("id", "name", "aliases")))
     for team in teams:
         try:
             team["aliases"] = json.loads(team["aliases"])
diff --git a/src/zucai/sources/fd_ingest.py b/src/zucai/sources/fd_ingest.py
index 800b31b..5b83e1b 100644
--- a/src/zucai/sources/fd_ingest.py
+++ b/src/zucai/sources/fd_ingest.py
@@ -6,6 +6,7 @@ import logging
 import math
 import re
 import unicodedata
+from collections import defaultdict
 from datetime import UTC, datetime, timedelta
 from pathlib import Path
 
@@ -80,21 +81,50 @@ def _canonical(aliases, league, raw):
     return normalize_team(entry["canonical"])
 
 
-def _lookup(session, canonical):
-    if canonical is None:
-        return None
-    found = [
-        t
-        for t in session.scalars(select(Team))
-        if t.name.casefold() == canonical.casefold()
-        or canonical.casefold() in {normalize_team(a).casefold() for a in t.aliases}
-    ]
-    if len(found) > 1:
-        raise ValueError(f"规范队名存在歧义：{canonical}")
-    return found[0] if found else None
-
-
-def _team(session, raw, canonical, league, *, borrowed=False):
+class _TeamNames:
+    """Who owns each spelling. One read per file; every match used to read all teams again."""
+
+    def __init__(self, session):
+        self.session = session
+        self.forget()
+
+    def forget(self):
+        """Read the table again next time: a rejected row has undone its own changes."""
+        self.names = self.aliases = None
+
+    def _read(self):
+        if self.names is None:
+            self.names, self.aliases = defaultdict(set), defaultdict(set)
+            try:
+                for row in self.session.execute(select(Team.id, Team.name, Team.aliases)):
+                    self.remember(row)
+            except ValueError:
+                self.forget()
+                raise
+
+    def remember(self, team):
+        """This import only ever adds teams and aliases."""
+        if self.names is not None:
+            self.names[team.name.casefold()].add(team.id)
+            for alias in team.aliases:
+                self.aliases[normalize_team(alias).casefold()].add(team.id)
+
+    def find(self, canonical):
+        if canonical is None:
+            return None
+        self._read()
+        key = canonical.casefold()
+        found = self.names.get(key, set()) | self.aliases.get(key, set())
+        if len(found) > 1:
+            raise ValueError(f"规范队名存在歧义：{canonical}")
+        return self.session.get(Team, found.pop()) if found else None
+
+    def alias_owners(self, raw):
+        self._read()
+        return self.aliases.get(normalize_team(raw).casefold(), set())
+
+
+def _team(session, raw, canonical, league, names, *, borrowed=False):
     if canonical is not None:
         team = upsert_team(session, canonical, "fd")
         other = session.scalar(select(Team).where(Team.name == normalize_team(raw)))
@@ -113,13 +143,7 @@ def _team(session, raw, canonical, league, *, borrowed=False):
         )
         if collision:
             raise ValueError(f"{raw}已有独立球队身份，须先人工核对后合并")
-        owners = [
-            t
-            for t in session.scalars(select(Team))
-            if t.id != team.id
-            and normalize_team(raw).casefold() in {normalize_team(a).casefold() for a in t.aliases}
-        ]
-        if owners:
+        if names.alias_owners(raw) - {team.id}:
             raise ValueError(f"{raw}的现有全局别名指向另一球队")
         if raw != team.name and raw not in team.aliases:
             team.aliases.append(raw)
@@ -130,6 +154,7 @@ def _team(session, raw, canonical, league, *, borrowed=False):
             if marker not in team.aliases:
                 team.aliases.append(marker)
         session.flush()
+        names.remember(team)
         return team
     # Proposed/unlisted names must not activate an unrelated global alias.
     name = normalize_team(raw)
@@ -138,6 +163,7 @@ def _team(session, raw, canonical, league, *, borrowed=False):
         team = Team(name=name, aliases=[])
         session.add(team)
         session.flush()
+        names.remember(team)
     return team
 
 
@@ -187,7 +213,7 @@ def _closing(session, key, groups):
     return count
 
 
-def _capture_identities(session, games, aliases, leagues, seen):
+def _capture_identities(session, games, aliases, leagues, seen, names):
     """Read-only FD candidates, including later rows that could otherwise lose by order."""
     identities, known = {}, {}
     for game in games:
@@ -200,7 +226,7 @@ def _capture_identities(session, games, aliases, leagues, seen):
                 lookup = (canonical, normalize_team(raw))
                 if lookup not in known:
                     team = (
-                        _lookup(session, canonical)
+                        names.find(canonical)
                         if canonical is not None
                         else session.scalar(select(Team).where(Team.name == normalize_team(raw)))
                     )
@@ -222,7 +248,8 @@ def import_fd_games(session, games, *, seen, assume, aliases, leagues, raw_locat
 
     formal = aliases
     aliases = capture_aliases(session, games, aliases, leagues, seen)
-    incoming = _capture_identities(session, games, aliases, leagues, seen)
+    team_names = _TeamNames(session)
+    incoming = _capture_identities(session, games, aliases, leagues, seen, team_names)
     counts = dict.fromkeys(COUNT_KEYS, 0)
     rejected, suspected, links, outcomes, unmatched = [], [], [], [], set()
     apif_links = []
@@ -245,7 +272,7 @@ def import_fd_games(session, games, *, seen, assume, aliases, leagues, raw_locat
                     name is not None and raw not in formal.get(league, {})
                     for raw, name in zip((game.home_raw, game.away_raw), names, strict=True)
                 ]
-                known = [_lookup(session, name) for name in names]
+                known = [team_names.find(name) for name in names]
                 official = list(
                     session.scalars(
                         select(Match).where(
@@ -267,8 +294,10 @@ def import_fd_games(session, games, *, seen, assume, aliases, leagues, raw_locat
                     match = matches[0]
                     if session.get(Match, key) is not None:
                         raise ValueError("已有fd场次后来出现官方重复，须核对存量关联")
-                    _team(session, game.home_raw, names[0], league, borrowed=borrowed[0])
-                    _team(session, game.away_raw, names[1], league, borrowed=borrowed[1])
+                    for raw, name, automatic in zip(
+                        (game.home_raw, game.away_raw), names, borrowed, strict=True
+                    ):
+                        _team(session, raw, name, league, team_names, borrowed=automatic)
                     if match.counterpart_id is None:
                         match.counterpart_id = key
                     closing_groups = _closing(session, match.match_id, game.closing)
@@ -292,7 +321,7 @@ def import_fd_games(session, games, *, seen, assume, aliases, leagues, raw_locat
                     counts["suspected_duplicates"] += 1
                     continue
                 teams = [
-                    _team(session, raw, name, league, borrowed=automatic)
+                    _team(session, raw, name, league, team_names, borrowed=automatic)
                     for raw, name, automatic in zip(
                         (game.home_raw, game.away_raw), names, borrowed, strict=True
                     )
@@ -389,9 +418,11 @@ def import_fd_games(session, games, *, seen, assume, aliases, leagues, raw_locat
                     )
                 outcomes.append(dict(audit, match_id=key, outcome=outcome))
         except CounterpartConflict as exc:
+            team_names.forget()
             counts["suspected_duplicates"] += 1
             suspected.append(dict(audit, candidates=exc.candidates, reason=str(exc)))
         except (ValueError, KeyError, TypeError, IntegrityError) as exc:
+            team_names.forget()
             counts["rejected_rows"] += 1
             rejected.append(dict(audit, reason=str(exc)))
     return dict(
diff --git a/src/zucai/stats_storage.py b/src/zucai/stats_storage.py
index f2f00d0..eca1c9d 100644
--- a/src/zucai/stats_storage.py
+++ b/src/zucai/stats_storage.py
@@ -213,7 +213,7 @@ def _validate_direct_period(session, periods, fixture_id, raw_sha256, period):
         raise ValueError("同一场直连技术数据原件的统计时段矛盾")
 
 
-def store_rows(session, rows, metadata, *, clocks=None, daily=False):
+def store_rows(session, rows, metadata, *, clocks=None, daily=False, context=None):
     """Append corrections per logical record; never mutate an earlier observation."""
     inserted = 0
     validated_links = {}
@@ -269,7 +269,7 @@ def store_rows(session, rows, metadata, *, clocks=None, daily=False):
             link = session.get(FdStatsLink, row["provider_fixture_id"])
             if link is not None:
                 if link.provider_fixture_id not in validated_links:
-                    teams, matches = _session_context(session)
+                    teams, matches = context or _session_context(session)
                     validated_links[link.provider_fixture_id] = _validate_link(
                         _model_dict(link, FD_LINK_COLUMNS), teams, matches
                     )
@@ -769,7 +769,7 @@ def ingest_fd(
                 )
                 for row in game.statistics
             ]
-            added = store_rows(session, rows, meta, clocks=clocks, daily=daily)
+            added = store_rows(session, rows, meta, clocks=clocks, daily=daily, context=context)
             inserted += added
             receipts.append(
                 dict(receipt, outcome="ingested", reason="", detail=_receipt_detail(rows, added))
```

## 附二：参考测试 `tests/test_fd_import_scales.py`（225 行、8,922 字节，SHA-256 `959f18bf8d79a6bb9267e46da3889f122a330b4061c531db86e56a457121587b`）

```python
"""A weekly football-data file reads the team and match tables once, however many rows it has."""

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import timedelta

import pytest
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from test_fd_ingest import DELAY, SEEN, WHEN, aliases, sample
from test_fd_ingest import fd_db as fd_db
from test_fd_stats_links import formal, mutate, save_raw
from test_fd_stats_links import ingest as ingest_statistics
from test_fd_stats_links import setup as setup
from zucai import fd_stats_links
from zucai.db import get_engine, session_scope
from zucai.models import Match, Team
from zucai.sources import fd_ingest
from zucai.sources.fd_counterpart import CounterpartConflict


@contextmanager
def whole_table_reads():
    """Count statements that read every team or every match."""
    seen = []

    def note(connection, cursor, statement, *rest):
        if re.search(r"FROM (teams|matches)\s*$", statement):
            seen.append(statement)

    event.listen(Engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", note)


def import_results(session, games, mapping):
    leagues = {"E0": {"league": "英超"}, "E1": {"league": "英冠"}}
    return fd_ingest.import_fd_games(
        session, games, seen=SEEN, assume=DELAY, aliases=mapping, leagues=leagues
    )


def test_result_import_reads_the_teams_once_per_file(fd_db):
    reads = []
    with session_scope(fd_db) as session:
        for first, count in ((0, 2), (2, 6)):
            games = [
                sample(kickoff_utc=WHEN + timedelta(days=7 * n))
                for n in range(first, first + count)
            ]
            with whole_table_reads() as seen:
                assert import_results(session, games, aliases())["inserted"] == count
            reads.append(len(seen))
    assert reads[0] == reads[1]


@pytest.mark.parametrize("first_row", ["kept", "rejected", "conflict"])
def test_spelling_belongs_to_the_team_that_kept_it(fd_db, monkeypatch, first_row):
    # Both leagues write "Home FC", for two different teams.
    mapping = aliases()
    mapping["英冠"] = {
        "Home FC": {"canonical": "另一方", "status": "approved"},
        "Away": {"canonical": "客方", "status": "approved"},
    }
    games = [sample(), sample(div_code="E1", kickoff_utc=WHEN + timedelta(days=7))]
    real = fd_ingest.apif_candidate

    def conflict(session, match, **known):
        if match.league == "英超":
            raise CounterpartConflict("合成冲突", [])
        return real(session, match, **known)

    if first_row == "conflict":
        monkeypatch.setattr(fd_ingest, "apif_candidate", conflict)
    with session_scope(fd_db) as session:
        if first_row == "rejected":
            session.connection().exec_driver_sql(
                "CREATE TRIGGER reject_one BEFORE INSERT ON results "
                "WHEN NEW.match_id LIKE 'fd:E0:%' "
                "BEGIN SELECT RAISE(ABORT, 'fixture rejection'); END"
            )
        result = import_results(session, games, mapping)
        owners = [t.name for t in session.scalars(select(Team)) if "Home FC" in t.aliases]
    assert result["inserted"] == 1
    assert owners == ["主方" if first_row == "kept" else "另一方"]
    if first_row == "conflict":
        assert result["suspected_duplicates"] == 1 and result["rejected_rows"] == 0
    else:
        reason = {"kept": "全局别名指向另一球队", "rejected": "fixture rejection"}[first_row]
        assert [reason in row["reason"] for row in result["rejected"]] == [True]


def test_team_added_by_a_rejected_row_is_forgotten(fd_db):
    mapping = aliases()
    mapping["英超"]["Home FC"]["canonical"] = "新方"
    with session_scope(fd_db) as session:
        session.connection().exec_driver_sql(
            "CREATE TRIGGER reject_one BEFORE INSERT ON results "
            "WHEN NEW.match_id LIKE '%:20260901:%' "
            "BEGIN SELECT RAISE(ABORT, 'fixture rejection'); END"
        )
        games = [sample(), sample(kickoff_utc=WHEN + timedelta(days=7))]
        result = import_results(session, games, mapping)
        assert result["inserted"] == result["rejected_rows"] == 1
        added = session.scalars(select(Team).where(Team.name == "新方")).all()
        assert [t.id for t in added] == [session.scalar(select(Match)).home_team_id]


@pytest.mark.parametrize("name", ["主方", "主方 FC"])
def test_spelling_of_two_teams_is_refused(fd_db, name):
    with session_scope(fd_db) as session:
        other = session.scalar(select(Team).where(Team.name == "另一方"))
        other.aliases.append(name)
        result = import_results(session, [sample()], aliases())
        assert result["inserted"] == 0 and result["rejected_rows"] == 1
        assert "规范队名存在歧义：主方" in result["rejected"][0]["reason"]


def test_team_added_by_an_earlier_row_counts_for_later_ones(fd_db):
    mapping = {"英冠": {"Second": {"canonical": "First", "status": "approved"}}}
    games = [
        sample(home_raw="First"),
        sample(div_code="E1", home_raw="Second", kickoff_utc=WHEN + timedelta(days=7)),
    ]
    with session_scope(fd_db) as session:
        other = session.scalar(select(Team).where(Team.name == "另一方"))
        other.aliases.append("First")
        result = import_results(session, games, mapping)
        assert result["inserted"] == result["rejected_rows"] == 1
        assert "规范队名存在歧义：First" in result["rejected"][0]["reason"]


def test_unreadable_spelling_refuses_every_row(fd_db):
    with session_scope(fd_db) as session:
        other = session.scalar(select(Team).where(Team.name == "另一方"))
        other.aliases.append("FC")
        games = [sample(), sample(kickoff_utc=WHEN + timedelta(days=7))]
        result = import_results(session, games, aliases())
        assert result["inserted"] == 0
        assert [row["reason"] for row in result["rejected"]] == ["队名不能为空"] * 2


@pytest.fixture
def statistics(setup, tmp_path):
    """Eight lottery matches, their football-data rows and the approved names."""
    database, raw, path = setup
    header, row = raw.read_bytes().decode().splitlines()[:2]
    names, rows = {"英超": {}}, []
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.query(Match).delete()
        for n in range(8):
            home, away = 10 + 2 * n, 11 + 2 * n
            session.add_all(
                [
                    Team(id=home, name=f"主{n}", aliases=[f"主{n} FC"] * (n % 2)),
                    Team(id=away, name=f"客{n}", aliases=[f"别名{n}"]),
                ]
            )
            session.flush()
            session.add(
                Match(
                    match_id=f"jc:{n}",
                    source="jc",
                    league="英超",
                    home_team_id=home,
                    away_team_id=away,
                    kickoff_utc="2024-10-01T19:00:00Z",
                    status="finished",
                )
            )
            names["英超"] |= {f"Home{n}": formal(f"主{n}"), f"Away{n}": formal(f"别名{n}")}
            rows.append(row.replace("Home,Away", f"Home{n},Away{n}"))
    engine.dispose()
    path.write_text(json.dumps(names))

    def run(count, **change):
        text = "\n".join([header, *rows[:count]]) + "\n"
        return ingest_statistics((database, save_raw(tmp_path, text.encode(), **change), path))

    return database, run


def test_statistics_import_reads_teams_and_matches_once_per_file(statistics):
    _, run = statistics
    assert run(8)["inserted"] == 8 * 16
    reads = []
    for day, count in ((5, 2), (6, 8)):
        with whole_table_reads() as seen:
            assert run(count, capture=f"2026-11-0{day}T12:00:00Z")["rejected"] == 0
        reads.append(len(seen))
    assert reads[0] == reads[1]


def test_link_check_spells_each_team_once(statistics, monkeypatch):
    database, run = statistics
    run(8)
    calls = []
    real = fd_stats_links.normalize_team

    def count(name):
        calls.append(name)
        return real(name)

    monkeypatch.setattr(fd_stats_links, "normalize_team", count)
    seen = []
    for left in (8, 2):
        mutate(
            database,
            "DELETE FROM fd_stats_links WHERE rowid NOT IN "
            "(SELECT rowid FROM fd_stats_links ORDER BY rowid LIMIT ?)",
            (left,),
        )
        calls.clear()
        with sqlite3.connect(database) as db:
            assert len(fd_stats_links.validate_fd_links(db)) == left
            teams = db.execute("SELECT COUNT(*) FROM teams").fetchone()[0]
        seen.append(len(calls))
    # Six more links may cost a few spellings each, not another pass over every team.
    assert seen[0] - seen[1] < 2 * teams
```
