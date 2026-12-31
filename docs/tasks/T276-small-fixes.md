# T276 几处小修：一条碰运气会红的测试、周成绩单三处、战绩页一处、日报一处、补几条检查

## 来源

- 12-31 主干的自动检查红过两次：02:08 `232447b0`、18:27 `dc488b23`，都是同一条测试碰运气：报告里的时刻正好带着测试用的那个假赔率（第 1 条；18:27 那次是 2.10 撞上 `10:24:02.100427`）。红着的时候别的 PR 合不进、运行也派不出，所以这张单子提到最前。
- 所有者 12-30 让两家外部检查把项目从头查一遍，两家提的逐条拿原文核过，成立的小毛病归到这一张（第 2 到第 7 条）。
- 审查窗口审 #590、#600 时提的两处（第 8、第 9 条）；审 #621 时补的几条测试（第 10 条，12-31 16:15 加）。
- 开工照所有者 12-30 17:45 点头的做法。不花钱，不问接口，每天的预测不变。

**它帮我们比赔率多知道什么**：不多知道。它让成绩单说实话：「闭眼猜」那一行现在猜得太笨，显得我们比实际好。

## 现状和改法（主干 `70830dd6`，行号用 `grep -n` 取的）

1. **`tests/test_t266_odds_probe.py` 碰运气会红。** 第 43、44、46 行的假赔率是 1.93、1.97、2.10，第 420 行是 2.89；第 185、186、430 行查「这几个数没有漏进报告」。报告里有时刻，秒数正好是 41.97 这样的，就误报。改成整数部分不小于 60 的（例如 71.93、81.97、92.10、62.89），时刻里不会有；断言跟着换。只改这份测试。

2. **周成绩单里「闭眼基线」的胜平负猜得太笨。** `scoreboard/weekly_metrics.py` 第 149 行 `archived_scores`，胜平负拿「三样各三分之一」当闭眼猜；比分、总进球、半全场用的都是以前三年国内联赛各种结果出现的多少，大考用的也是后一种。改成一样的：记分时比分那一格已经存了 `outcome_log_loss_difference`（我们的胜平负损失减去三年频率的），闭眼基线的胜平负损失＝我们的损失减去它；命中照旧算「猜主胜」。没有这一格的，胜平负的闭眼基线留空，不退回三分之一。`render` 末尾那句「闭眼基线取原记分表成绩……」跟着写明是三年频率。已经发出去的老成绩单不重写。
   - 量过（第 614 班的记分，618 条都存着那一格；竞彩正式的 556 条）：我们 1.0039，三分之一 1.0986，三年频率 1.0743。领先从 0.095 变成 0.070，这才是真的。

3. **周成绩单头一张表，几行的场数不一样，看的人会直接比。** 例如我们 50 场、赔率 48 场。表下面加一句：场数不一样的两行不能直接比，同一批比赛的比较看下一张表。场数都一样就不写这一句。

4. **周成绩单「有进展／没有进展」说得太满。** `scoreboard/weekly_render.py` 第 31 行 `_progress` 拿本期一个数和上期一个数比大小，差一点点也说「有进展」。改成看本期的 95% 区间：上期那个数在区间外面，才写「比上期好」或「比上期差」；在里面，写「和上期比说不准，一周的起伏比这个差别大」。场次太少那句照旧。`tests/test_t144_weekly_scorecard.py` 里「差距缩小」那一条跟着改。

5. **每日两样：没挑出来的日子没有账。** `daily_picks.py` 只存最后一班的原因（`today`），过后数不出「看了几天、几天没挑」。`scoreboard/daily_picks.json` 加一格 `days`：销售日 → 有几场够格、没挑成的原因、几点看的；同一天后面的班盖掉前面的，别的日子不动。老文件没有这一格的照样读得动，从头一次写起往后记。**日报、战绩页的字一个不改。**

6. **没有一条检查守着「赔率不进球队模型」。** 加一份测试（`tests/test_t276_no_market_input.py`）：用 `ast` 走一遍 `src/zucai/predict/goal_pricing/`，从 `zucai.models` 拿 `Odds`、`ClosingOdds` 的只许有 `evaluation.py`（考试时拿来比）和 `formal.py`（预测算完以后才放在旁边对照）。`closing_odds` 这个表名现在有三处：`exam_extras.py`（大考拿来比）、`t164_report.py` 和 `version_parameters.py`（都是「不许出现」的名单）；[#618](https://github.com/qw5563680/FOOTBALL/pull/618) 进了主干以后多一处 `exam_handicap.py`（让球盘那一科，也是大考拿来比，只记账）；别的文件不许有。多一个文件就红，报出是哪一个、叫人先看 `AGENTS.md` 的「市场信息的使用」。

7. **日报一句理由带着英文。** `forecast_coverage.py` 第 336 行写「竞彩同步未收录（sell_status_not_1）」。五种都换成中文：`match_status_not_selling` 发布状态不是在售、`sell_status_not_1` 还没开卖、`no_fixed_odds` 没有固定奖金、`no_selling_fixed_pool` 没有在售的玩法、`no_valid_fixed_quotes` 报价不全。和第 211 行 `_skip_action` 用同一张表，别写两份。

8. **战绩页提前建了下个月。** 12-31 那一班写了一页 `scoreboard/monthly/2027-01.md`，头一句是「2027-01-01 至 2026-12-31」，里面全是 0。`scoreboard/monthly.py` 的 `build`：比截点那天的北京月份晚的月份先不列、不写页。

9. **「今天高出十个点的：没有。」这一句补两条测试**（程序是对的，只是没有测试守着）：顶班的旧模型出预测那天不写这一句；当天有够格的场次、单关和二串一都没挑成，也不写。放在 `tests/test_t258_daily_picks.py` 第 616 行那一条旁边。

10. **大考报告「平局」「各类赛事」那两节，补几条测试**（只动 `tests/test_t274_draws_and_kinds.py`，程序是对的）。审查窗口把 [#621](https://github.com/qw5563680/FOOTBALL/pull/621) 故意改坏 31 处，现在的测试拦住 22 处；照附一贴上，31 处全拦得住。**等 #621 进了主干再做**；交审时它还没进，这一条先不做，PR 里写明。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**：开着的 #579、#599、#607、#609、#611、#612 都不动上面这些文件。T237-2、T274 也不动。
2. **数法**：「闭眼基线」以后和大考说的是同一种猜法；数字不会一样，大考按每一周往前推三年，成绩单按每一场出预测那一刻往前推三年。
3. **实现者拿不拿得到数据**：测试用现有的样本就够。

## 不做

- 不改日报里平局、比分那几句话，不改大表，不加新的一节。
- 不重写发出去的成绩单，不改 `scored.jsonl`、`markets.jsonl` 里已经有的行。
- 不动 `src/zucai/predict/` 下面的程序，不动 `data/`、工作流文件。
- 不加「多少天没挑」的展示；要不要给所有者看，攒够一个月再说。

## 怎么交

- 分支 `codex/T276-small-fixes`；PR 标题 `【AI交接】T276: 几处小修，周成绩单的闭眼基线照大考的猜法`。一个 PR。随时可以做；12-31 晚起排在「哪个窗口空了哪个拿」最前面。
- 审完、核对窗口写了「可以合并」和「每天的预测没变」，DeepSeek 自己合。不用另派确认班，下一班每天的运行带着看；周成绩单等合并后的头一个星期五。能整张退。

## 验收标准

- **甲（Codex，离线）**：每一条各有测试，照上面写的数和字；第 2 条另测「没有那一格就留空」；第 5 条另测老文件读得动、同一天盖掉、别的日子不动；第 6 条在测试里临时放一个多出来的文件，看它真的会红；第 8 条测 12-31 晚上不列 1 月、1 月 1 日列。`pytest -q` 全绿，`ruff` 两样通过。
- **乙（核对窗口，断网）**：拿最新存档跑一遍记分板和日报，改前改后比：`scored.jsonl`、`markets.jsonl` 逐字节一样；`daily_picks.json` 只多 `days`；日报只有第 7 条那一处的字变（当天没有这种缺口就一个字不变）；拿 `weekly` 重算最近一张成绩单，只有上面第 2、3、4 条写的地方变。
- **丙（Claude）**：合并后头一班日报正常；头一个星期五的成绩单，拿记分文件自己重算胜平负的闭眼基线，对得上。回执。

## 以后要补

- 老库里没有点球那张表也读得动（审查窗口看 #611 时提的）：#611 进了主干，下一张改 `history.py` 的单子顺手加一条测试。
- 没挑出比赛的日子，今天以前的从数据分支的历史里能查出来，用到时再补。

## 附一：第 10 条的补丁（审查窗口写的，[评论 8247911234](https://github.com/qw5563680/FOOTBALL/pull/621#issuecomment-8247911234)；围栏里的内容连同末尾那个换行，SHA-256 `5f74e074f121eb065300806f79db0f8409ad0021a5424509c1dae75ee4c3e1fa`）

Claude 在 #621 并进主干 `fd4553c9` 的副本上贴过：贴得上，和 `tests/test_t257_exam_extras.py` 一起 31 条全过，`ruff` 两样过。

````diff
--- a/tests/test_t274_draws_and_kinds.py
+++ b/tests/test_t274_draws_and_kinds.py
@@ -6,6 +6,7 @@
 
 import pytest
 
+from test_t257_exam_extras import run as run
 from zucai.predict.goal_pricing import exam_extras as exam
 
 NEW, OLD = "t164-b", "t148-v1"
@@ -47,7 +48,7 @@
     games = [
         _game("1", 0.29, result="d"),
         _game("2", 0.1 + 0.19),  # 0.29000000000000004
-        _game("3", 0.28999999999999998, result="d"),
+        _game("3", 0.28999999999999992, result="d"),  # one step below 0.29
         _game("4", 0.2899),
         _game("5", 0.30, result="d"),
     ]
@@ -83,7 +84,7 @@
     games = [_game(f"{i:02d}", 0.25, 0.25, day="2026-08-02") for i in range(17)]
     games += [
         _game("90", 0.33, 0.2, result="d"),
-        _game("9", 0.33, 0.2),  # "9" sorts before "90"
+        _game("9", 0.33, 0.2, result="a"),  # "9" sorts before "90"; an upset, but no draw
         _game("a", 0.2, 0.2, odds=(4, 2, 4), result="d"),
     ]
     table = exam._draws(games, (NEW, OLD))
@@ -143,6 +144,9 @@
     assert exam._gap({**named, "interval": [-1, 0]})[1] == "分不出"
     assert exam._gap({**named, "interval": [0.1, 1]})[1] == "赔率更准"
     assert exam._gap({**named, "matches": 0, "interval": None}) == ("—", "没有样本")
+    # One better and one worse on the same day cancel, whichever days are drawn.
+    mixed = exam._loss_gap([("d1", good, bad, "d"), ("d1", bad, good, "d")])
+    assert mixed["interval"] == pytest.approx([0, 0])
 
 
 def test_zero_chance_is_finite():
@@ -154,7 +158,9 @@
     leagues = dict(英超="league", 德国杯="cup", 欧冠="uefa", 欧国联="national", 亚冠精英="other")
     forecasts = {k: _forecast(k, _scores(0.3), _scores(0.2)) for k in [*leagues, ""]}
     games = [_game(k, 0.3, league=k) for k in leagues]
-    _, rows = exam._by_pair(forecasts, games, (NEW, OLD))
+    senses, rows = exam._by_pair(forecasts, games, (NEW, OLD))
+    assert senses[0]["draws"] == 0 and senses[0]["expected"] == pytest.approx([1.8, 1.2])
+    assert rows[1]["draws"] == 0 and rows[1]["expected"] == pytest.approx([0.3, 0.2])
     assert [row["kind"] for row in rows] == [*exam.KINDS] * 3
     counted = {(r["left"], r["right"], r["kind"]): r["matches"] for r in rows}
     for kind in exam.KINDS:
@@ -208,3 +214,15 @@
     assert len(rows) == 1 + 3 * 5 and {line.count("|") for line in rows} == {12}
     assert sum("没有样本" in line for line in rows) == 9
     assert "market" not in text
+
+
+def test_command_takes_the_competition_name_from_the_replay(run, tmp_path):
+    path = tmp_path / "replay/predictions.jsonl"
+    rows = [json.loads(line) | {"league": "德国杯"} for line in path.read_bytes().splitlines()]
+    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
+    exam.main([*run, str(tmp_path / "out")])
+    report = json.loads((tmp_path / "out/exam_extras.json").read_bytes())
+    counted = {row["kind"]: row["matches"] for row in report["kinds"]}
+    assert counted == dict(league=0, cup=1, uefa=0, national=0, other=0)
+    # Three replayed games have an average closing price, only one was on official sale.
+    assert [report["draws"][key]["matches"] for key in ("jc", "closing")] == [1, 3]
````
