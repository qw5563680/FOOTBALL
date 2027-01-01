# T293 补八条测试：四处写对了、一直没人守着的地方

## 来源

- 审查窗口在 #579、#592、#603、#619 的复核里陆续写过「下回顺手带上」的几条测试，后来没人带上。01-01 18:45 它把八条写成了一份参考改法（[#228 的评论 8279217665](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8279217665)）。「逐处弄坏、处处抓住」是审查窗口试的，我没重试；我核过的写在「试过的」。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它守住四处已经写对的地方，以后有人改程序改坏了，测试当场拦下来：补老比赛从哪一年排起、新模型什么时候才算知道一条数据（不用开球以后才知道的）、同一场两个来源写的赛季打架怎么办、学平局那几个数用哪一种进球。

只动测试，一行程序不改；每天的预测一个数不变；不问接口，不花钱，不碰 `data/`，不改表，不改工作流文件。

## 大白话

这四处程序是对的，只是没有测试看着。没有测试看着的地方，下回别的单子改到旁边，改坏了没人知道。这张单只加测试：

| 守哪一处 | 放在哪 |
| --- | --- |
| 国内、国际那批「只当历史」的赛事，往年从 2023 年起排，不会多排十几年（补比分那两班要用到） | `tests/test_t61_catalogue_backfill.py` 加 1 条 |
| 开球那一刻采的技术数据不算赛果；赛前一天采的首发要认；当周补采的，按下一个周一才算知道 | 新文件 `tests/test_history_clocks.py`，3 个测试函数，其中 1 个带两组数，合起来 4 条 |
| 同一场两个来源写的赛季不一样，当没写；老库没有「赛季」这一列也读得进 | `tests/test_t216_cup_editions.py` 加 2 条 |
| 新模型学平局那几个数，用修正过的进球；一边进十个以上按九个算 | `tests/test_t275_draws.py` 加 1 条新的，1 条老的加五行 |

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T293-guard-tests`，一个 PR，标题 `【AI交接】T293: 补八条测试，守住四处没人守着的地方`。
- 审查：DeepSeek；核对窗口对着头提交写一句（只有测试，每天的预测没变）。能整个退回。
- 只许改 `tests/` 下面这四份文件。**程序一行不改**：要是哪一条测试在主干上过不了，那是查出了真毛病，停下来在 PR 里写明是哪一条、怎么败的，不要为了过测试去改程序。
- 合并以后不用跟确认运行（碰不到每天出预测那条路）。填空档的小单；大考的试跑和真跑中间别合。

## 范围（参考改法见附一，可以直接用）

1. 照上面那张表加八条测试，四份文件。
2. 每一条都要真能拦住：交审时对每一处各做一回「把程序那一处临时改坏 → 这条测试败 → 改回去」，把改坏的那一行和败的那条测试名贴在 PR 里（一处一行就够）。改坏只在自己机器上试，不提交。
3. 老测试不删、不跳过、不放宽；`tests/test_t275_draws.py` 里那条老的只加断言。

## 不做

- 不改程序、不改文档、不改 `data/`。
- 不顺手整理这四份测试文件里别的测试。
- T237-1b 那四处没测试的（任务表埋点 12-27 那一行）不在这张里：那四处是哪四处、补没补过，我另查，查清了另挂。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会和别的单子改到同一个文件**：审查窗口说和开着的 #642、#644、#647、#654、#655、#659、#660、#661、#662 都不撞（它的话，我没重试）。T291、T292 的参考改法里的测试是另外的新文件，和这四份不重。
2. **数法**：「八条」是八件要守的事；pytest 数出来的条数不一样（带参数的一个函数算几条）。这四份文件贴完以后一共 97 条，全过。
3. **实现者拿不拿得到同一份数据**：只用测试里现造的小库，拿得到。

## 验收标准

### 甲、交审以前（Codex）

1. `python -X utf8 -m pytest tests/test_t61_catalogue_backfill.py tests/test_history_clocks.py tests/test_t216_cup_editions.py tests/test_t275_draws.py` 全过（Linux 上是 97 条）；全套测试以头提交的自动检查为准；`ruff check src tests`、`ruff format --check src tests` 过。
2. `git diff --name-only 主干 头提交` 只有那四份测试文件。
3. 范围第 2 条那张「改坏哪一行 → 哪条测试败」的表贴在 PR 里。
4. PR 里写明和参考改法不一样的地方、为什么。

### 乙、合并以前（核对窗口）

- 对着头提交看一眼只动了 `tests/`，写「可以合并」「每天的预测没变」。不用跑整库。

### 丙、合并以后（Claude 收）

- 只有测试，没有正式运行可收；合并后头一次主干的自动检查全绿就算结项，不发运行类回执。

## 以后要补

- T237-1b 那四处没测试的，另查另挂（见「不做」）。

## 试过的

- 审查窗口（它的数，我没重跑）：把守着的八处程序逐处弄坏，处处抓住。
- 我（01-01 18:51，断网，草稿副本）：附一的 SHA-256 对得上；在主干 `3b54f920f7e61e6e522b009fda7f1c2c0262d84b` 上贴完的树是 `135b5ce1757e7ee57798805041abfec9888e257d`（和审查窗口写的一样）；`ruff check`、`ruff format --check` 过；四份测试文件 97 条全过。
- 我没试的：逐处弄坏；全套测试。

## 附一 参考改法（审查窗口写的；4 个文件，加 70 减 1；118 行，SHA-256 `99996f829fa0f0c678ce9ffceced71c9b7a83baf95ce2176a03d9549c20a991f`，末尾留一个换行）

在主干 `3b54f920f7e61e6e522b009fda7f1c2c0262d84b` 上 `git apply` 贴得上。

````diff
diff --git a/tests/test_history_clocks.py b/tests/test_history_clocks.py
new file mode 100644
index 0000000..83c44e5
--- /dev/null
+++ b/tests/test_history_clocks.py
@@ -0,0 +1,34 @@
+"""开球那一刻采的、赛前那份首发、当周补采的，各按自己的规矩算「什么时候知道」。"""
+
+import pandas as pd
+import pytest
+
+from test_t142_history import KICKOFF, _coach, _fixture, _stat
+from test_t142_history import db_session as db_session
+from zucai.predict.goal_pricing import history
+
+
+@pytest.mark.parametrize("hours,kept", [(0, False), (1, True)])
+def test_statistics_taken_at_kickoff_are_not_a_result(db_session, hours, kept):
+    game = _fixture(db_session, "apif:1", kickoff=KICKOFF)
+    _stat(db_session, game, "shots", "home", hours, 9)
+    db_session.flush()
+    assert bool(history.HistoryCorpus(db_session)._statistics.get("apif:1")) is kept
+
+
+def test_a_lineup_taken_on_the_day_before_kickoff_is_read(db_session):
+    game = _fixture(db_session, "apif:1", kickoff=KICKOFF)
+    _coach(db_session, game, "home", -1, 77)
+    db_session.flush()
+    assert [row.value for row in history.HistoryCorpus(db_session)._coaches["apif:1"]] == [77]
+
+
+def test_one_clock_two_origins(db_session):
+    game = _fixture(db_session, "apif:1", kickoff=KICKOFF)
+    _stat(db_session, game, "shots", "home", 30, 9)
+    _stat(db_session, game, "corners", "home", 30, 4, basis="backfilled")
+    db_session.flush()
+    rows = {row.key: row for row in history.HistoryCorpus(db_session)._statistics["apif:1"]}
+    seen, monday = (rows[f"home:{key}"].conservative for key in ("shots", "corners"))
+    assert seen == KICKOFF + pd.Timedelta(hours=30)
+    assert monday == history.effective_technical_time(KICKOFF, seen, seen, "backfilled") > seen
diff --git a/tests/test_t216_cup_editions.py b/tests/test_t216_cup_editions.py
index 7c8d83f..6a56c7e 100644
--- a/tests/test_t216_cup_editions.py
+++ b/tests/test_t216_cup_editions.py
@@ -1,7 +1,7 @@
 """T216-2: cup progress follows the stored edition, and a match already called off is not next."""
 
 import pytest
-from sqlalchemy import create_engine
+from sqlalchemy import create_engine, text, update
 from sqlalchemy.orm import Session
 
 from zucai.models import Base, Match, MatchRound, Result, Team
@@ -236,6 +236,19 @@ def test_the_season_is_read_for_the_schedule_only(rounds, season):
     assert not {"season", "status"} & set(results.columns)
 
 
+def test_two_sources_that_disagree_give_no_season():
+    with stored(True) as session:
+        assert history._read_seasons(session) == {"apif:1": 2026}
+        session.execute(update(MatchRound).values(season=2025).filter_by(provider="fdorg"))
+        assert history._read_seasons(session) == {}
+
+
+def test_a_library_from_before_the_season_column_still_reads():
+    with stored(True) as session:
+        session.execute(text("ALTER TABLE match_rounds DROP COLUMN season"))
+        assert history._read_fixtures(session)["apif:1"]["season"] is None
+
+
 ROW = tie("2027-01-02", ME, OTHER, "Regular Season - 24", cup="英超")
 SOON = tie(
     "2027-01-09",
diff --git a/tests/test_t275_draws.py b/tests/test_t275_draws.py
index ff31449..debe279 100644
--- a/tests/test_t275_draws.py
+++ b/tests/test_t275_draws.py
@@ -125,6 +125,11 @@ def test_known_shapes_are_recovered_and_little_evidence_moves_little():
     few = _fit_shape(every, goals, seen / 10)
     assert (np.abs(few) < np.array(truth) / 2).all()
     assert _fit_shape(np.empty((0, 10, 10)), np.empty((0, 2)), np.empty(0)).tolist() == [0, 0]
+    # The table ends at nine goals. One 0:12 teaches what a 0:9 does.
+    scores = np.ones((2, 30, 2))
+    scores[:, 0] = [[0, 9], [0, 12]]
+    nine, twelve = (_fit_shape(tables, goals, np.ones(30)) for goals in scores)
+    assert nine[1] > 0 and np.array_equal(nine, twelve)
 
 
 def test_every_kind_learns_from_its_own_matches_only():
@@ -463,3 +468,12 @@ def test_training_tables_stay_finite_at_both_ends_of_the_clipped_rates():
         assert table == pytest.approx(expected, abs=1e-12)
         diagonal = np.diag(expected)
         assert share == pytest.approx([diagonal[:2].sum(), diagonal[2:].sum()], abs=1e-12)
+
+
+def test_the_factors_are_learned_on_the_corrected_goals_not_on_the_base():
+    fold = _fold([*LEVEL, *TIES], _row(25)["kickoff_utc"] - timedelta(hours=5))
+    trials = [Trial("t164-b", shrinkage, False, 0, "goals", "lineup", 3) for shrinkage in (3, 10)]
+    for trial in trials:
+        fold.fit(trial)
+    # Both start from one base. Only the fitted corrections can tell the two apart.
+    assert not np.array_equal(*(fold._training_rates[trial] for trial in trials))
diff --git a/tests/test_t61_catalogue_backfill.py b/tests/test_t61_catalogue_backfill.py
index d7b3acd..3c16cfd 100644
--- a/tests/test_t61_catalogue_backfill.py
+++ b/tests/test_t61_catalogue_backfill.py
@@ -194,3 +194,11 @@ def test_fdorg_hard_limit_counts_retry_and_can_replay_later(environment, tmp_pat
         assert report["status"] == "partial"
         assert report["requests"] == len(http.calls) == 1
         assert report["inserted"] == 0
+
+
+def test_history_only_seasons_start_in_2023_without_any_bound(tmp_path):
+    catalogue(tmp_path)
+    registry = load_registry()
+    registry["providers"]["apif"]["292"]["history_only"] = True
+    plan = catalogue_scopes(tmp_path, "apif", "292", registry=registry)
+    assert [s[1]["season"] for s in plan["scopes"]] == [2024]
````
