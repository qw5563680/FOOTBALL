# T274 大考报告多两节：平局报得准不准；联赛、国内杯赛、欧战、国家队分开看

来源：

- 所有者 2026-12-31 凌晨的话（语音转的文字，经足球项目频道带来，服务器原样抄件）：00:43:18「我要的是全部。」（频道问的是，平局要不要连首选一起管，还是只在十四场、单关里抓）；
  00:45:09「你要那些比赛确实具备平局的，对吧？容易出平局的你才选平，不是盲目的去选平，明白吗？／要以数据说话，要以你的模型预测去去说，而不是说为了选平而平。」
- 每周外部检查，第 8 块第 4 条（12-31 00:56 所有者让转给 Claude 和审查窗口）：大考报告没有把平局单独拿出来看，也没有把各类赛事分开和赔率比。Claude 对着主干 `bc3055cd` 查过，说得对：
  `t164_report.py` 的分组表只和 `t148-v1` 比，没有赔率那一列，也没有运气范围；没有一处单独数平局。
- 12-31 06:35 各类赛事那张表多三列（真平几场、两家各自预计平几场）：审查窗口在 #606 评论 8233273683 提的，改法是它写的。[T275](T275-draws-in-the-new-model.md) 改的就是各类比赛的平局，考完在这张表上看它灵不灵。
- 开工照 AGENTS.md「自动往下走」的「写」：只给考完以后的报告加两节，不碰模型、考法、每天的预测。

**它帮我们比赔率多知道什么**：它自己不给模型加东西。它量两件事：新模型认不认得出哪些场容易平；新模型是在哪一类比赛上比赔率差、差多少。下一张单子该修哪一类，看它。

分支 `codex/T274-exam-draws-and-kinds`；PR 标题 `【AI交接】T274: 大考报告加平局、各类赛事两节`。

## 大白话

- **平局**：我们每一场都会报「平」有多大机会。这一节看报得准不准：先每场只问一句「平不平」，看新模型、现在的模型、赔率谁猜得准；再把我们说「容易平」的那些场拿出来，数一数真平了几场。
- **各类赛事**：把联赛、国内杯赛、欧战、国家队拆开，每一类单独和现在的模型比、和赔率比。总成绩好，不等于每一类都好。
- 只写进考完以后的那份补充报告（T257 那一份），给所有者看。不改考法，不改过没过的线，不拿来挑参数、挑候选。

## 现状（主干 `bc3055cd`）

- T257 的命令 `exam_extras` 已经把每一场对好了：回放里各家的胜平负概率、真赛果、竞彩停售前最后的赔率、收盘平均价。两节都从它手上的数算，不多读一个文件，不重跑大考。
- `predictions.jsonl` 每一场带着赛事名（`league`）。分哪一类，用现成的 `same_level_form.competition_kind`，和新模型自己分「同级近况」用的是同一套，不另写一份。
- 12-06 那次回放 6,518 场里：联赛 4,069、国内杯赛 1,146、国家队 554、欧战 512、别的 237（青年赛、亚冠、解放者杯、亚运会这些）。「别的」也单列一行，不丢掉。

## 范围

只改 `src/zucai/predict/goal_pricing/exam_extras.py`，命令和参数一个不变，写出来的三个文件还是那三个：

1. **平局，谁更会认**：每场只分「平」「不平」两样，按各家报的机会取负对数扣分，前一家减后一家，乘 100 写成每百场的差。三对：新模型减 `t148-v1`（回放全部比赛）；新模型减赔率、`t148-v1` 减赔率（对上竞彩的比赛）。
   每行写场数、真平几场、两家各自预计平几场、差、运气范围。
2. **平局，挑出来的场次**：竞彩和收盘平均价（参考）各一套。
   - 过线：这一家自己报的平局机会到了 27、28、29、30 的，各几场、真平几场、自己预计几场、赔率预计几场，同样这些场照它最看好的那一样猜能中几场。各家都列，赔率也列。到不到线照 `round(机会, 15) >= 线`。
   - **只有过 29 那一行下结论**，写「明显」线，算法就是 T257 的 `_skill`：照赔率的机会，纯靠运气平这么多场的可能不到二十分之一。别的三条线只供参考。
   - 一样多场：每家各挑自己报得最高的二十分之一（四舍五入；一样高的按 `match_id` 从小到大，照字符串比），比真平了几场。两两相减，运气范围照 T257 的 `_compare`。
3. **各类赛事**：联赛、国内杯赛、欧战、国家队、别的，五行，三对同上。每场按胜平负的赛果取负对数扣分，差的写法和第 1 条一样。另写两家首选各中几场，并列的平分；再写真平几场、两家各自预计平几场。
4. 运气范围都用 T257 的 `_interval`：按天整块重抽 2,000 次、种子 3301。竞彩按竞彩日，全部比赛按开球的北京日期。
5. 两节排在 T257 那两科后面。T257 原来的字和数一个不变。
6. **文档**：`README.md` 那一行用法、`docs/ARCHITECTURE.md` 那一句，照附一。

## 看到什么算什么（考前写死，出了数不许改）

| 看哪个数 | 怎么读 |
| --- | --- |
| 平局头一张表，新模型那两行 | 运气范围整个在 0 以下：新模型更会认平局。有 0：分不出，不许说成更会。整个在 0 以上：不如它 |
| 过 29，竞彩那把尺子 | 到了明显线：挑出来的平局看得出本事。没到线、比赔率自己算的多：看不出来。不比它多：不如赔率。**不许另挑一条好看的线来说** |
| 一样多场，减赔率 | 范围整个在 0 以上：比赔率会挑。有 0：分不出。整个在 0 以下：不如赔率 |
| 各类赛事每一行 | 和头一条一样读。一共十五行，碰巧有一行过线不稀奇，只当线索；真要改哪一类，另写单子，拿 2025-08 以前的老比赛量过再说 |

- 这两节不当过没过的线，不用来挑参数、挑候选（T164「不做」第 2 条）。
- 现在这个模型的底子（下面验收的表）：平不平，赔率更准；过 29 的 65 场真平 23 场，赔率预计 19.5 场，线是 27 场，看不出本事；五类里联赛、国家队、别的都是赔率更准。新模型要是也这样，就照直写。

## 不做

- 不改大考的程序、选参、候选、门槛；不改日报、每天的预测。平局在日报上怎么写、线画在哪，照频道 12-31 01:33 转来的，先不动。
- 不加「把近况全部拿掉」那一行：最终报告已经有外面那一层整个不要的 `t164-base`。
- 不加战意、球员单独开关的成绩：挑参数那一段本来就一样一样开关过（T182 的对照表）；放到留出那一段再拆一遍，容易照着结果回头挑。
- 不用赔率做任何输入；不下注；不联网。

## 写单时查过的三样

1. **会不会改到同一个文件**：开着的 #572、#579、#592、#599、#601、#603、#604、#388、#497 都不改 `exam_extras.py`。T270 只引用它的 `_models`、`_interval`，本单这两个不动。T269 写明不改它。
   `README.md`、`docs/ARCHITECTURE.md` 后合的一张先把主干合进来。
2. **数法一不一样**：过线那几行的「明显」、一样多场的运气范围，直接用 T257 的函数。首选并列平分，和 T247 一样。扣分的差是每场负对数的平均差乘 100，和大考报告里的每场扣分是同一种数，只是乘了 100。
3. **拿不拿得到数据**：测试只用现造的几场。整份回放由核对窗口跑。

本单不动新模型和它读的数据，体检命令不用跑。

## 验收标准

**甲、离线（Codex 交审时贴结果）**：附二的测试全过；`tests/test_t257_exam_extras.py` 一个字不改、全过；`pytest -q` 全绿；`ruff check src tests`、`ruff format --check src tests` 通过。

**乙、写给核对窗口（合并前）**：拿 12-06 那次回放存着的产物（数据分支提交 `e20d300ffa95cf30873565f0f6d90b2ef0101fc4`，`acceptance/2026-12-06-t164-preliminary/`）、存着的官方赛果页、数据提交 `0e54b370` 那份库，**只算 `t148-v1`**：

1. 主干和 PR 各跑一遍：`exam_extras.json` 里 `models`、`coverage`、`upsets`、`blind`、`picks` 几样一样，`exam_extras.md` 在「## 平局」以前的字一个不差。
2. PR 跑两遍，三个文件逐字节一样。
3. 和下表一样。Claude 用附一跑出来，又拿另写的一份脚本逐格对过，没有不一样的。

| 平不平 | 场数 | 真平 | 前一家预计 | 后一家预计 | 每百场扣分差（运气范围） |
| --- | ---: | ---: | ---: | ---: | --- |
| `t148-v1` 减赔率 | 1,468 | 348 | 348.1 | 350.6 | +0.7（+0.3 到 +1.0） |

| 挑出来的场次：场数／真平／自己预计／赔率预计／首选猜中 | 竞彩 | 收盘平均价（参考） |
| --- | --- | --- |
| 全部 | 1,468／348 | 2,272／556 |
| 过 27，`t148-v1` | 235／71／66.8／67.0／101.0 | 346／85／97.6／97.0／150.0 |
| 过 27，赔率 | 395／120／116.8／116.8／174.5 | 610／171／174.5／174.5／267.0 |
| 过 28，`t148-v1` | 130／39／38.0／38.1／52.0 | 168／45／48.8／48.3／70.0 |
| 过 28，赔率 | 301／98／91.0／91.0／132.5 | 373／115／109.3／109.3／153.5 |
| 过 29，`t148-v1`（两边的线都是 27） | 65／23／19.5／19.5／26.0 | 68／19／20.4／20.0／31.0 |
| 过 29，赔率 | 213／73／66.0／66.0／88.0 | 190／56／57.2／57.2／79.5 |
| 过 30，`t148-v1` | 25／12／7.8／7.5／9.0 | 26／3／8.1／7.6／15.0 |
| 过 30，赔率 | 151／51／47.8／47.8／63.0 | 81／25／25.2／25.2／32.5 |
| 一样多场，`t148-v1` | 73／25／21.8／21.8／29.0 | 114／30／33.6／33.0／50.0 |
| 一样多场，赔率 | 73／21／24.0／24.0／34.0 | 114／38／35.0／35.0／46.5 |
| 一样多场，`t148-v1` 减赔率（运气范围） | 4（−6 到 14） | −8（−22 到 5） |

| 赛事，`t148-v1` 减赔率 | 场数 | 首选猜中，两家 | 真平 | 预计平，两家 | 每百场扣分差（运气范围） |
| --- | ---: | --- | ---: | --- | --- |
| 联赛 | 1,123 | 586.0、602.0 | 283 | 267.4、270.5 | +1.9（+0.8 到 +3.0） |
| 国内杯赛 | 67 | 39.0、44.5 | 11 | 15.7、16.5 | +2.2（−5.1 到 +10.0） |
| 欧战 | 117 | 69.0、73.0 | 16 | 26.4、25.5 | +4.0（−1.8 到 +10.2） |
| 国家队 | 108 | 61.0、64.0 | 24 | 26.3、25.7 | +6.9（+2.5 到 +10.6） |
| 别的 | 53 | 24.0、31.0 | 14 | 12.3、12.4 | +23.1（+8.8 到 +42.0） |

写结论时照旧写明「每天的预测没变」：这条命令每天出预测的那条路不调用，拿主干和 PR 的 `git diff` 看一眼改了哪几个文件就能写。

**丙、大考以后**：核对窗口跑这条命令时一起出来；Claude 照「看到什么算什么」逐行核，讲给所有者听。

## 怎么交

- 随时能开工，别的都不等。大考出报告以前做完就行。
- 附一是参考改法，可以照搬，也可以写得更简单；验收照本单。别的文件不该动，要动先在 PR 里说明。
- DeepSeek 可以合并；不动工作流文件；不改每天出预测那条路，**合并后不派确认运行**。能整张退：只是一条命令。
- 和 T245、T257、T270 一样：要么在大考试跑以前合并，要么等真跑完再合并，**别在试跑和真跑中间合并**。

## 以后要补

- 过 29 这条线，是 Claude 12-31 拿 2024-01 到 2025-07 的老比赛和本赛季到 12-06 的比赛量过以后提的，只用在这一节报告里。日报的平局写法，所有者 12-31 说先不动；要是在大考以前日报定了别的线，这里的 `DRAW_LINE` 跟着改成同一条，大考以后不改。
- 换上新模型以后，每月战绩表（T273）要不要也加「平局报准了几场」，等日报上平局怎么写定了一起办。
- 「别的」那一类现在差得最多（亚冠 27 场、亚运会 14 场、解放者杯 12 场，场数少）。原因没查，记在小毛病清单里。

## 试做

- 参考改法和测试：附一 SHA-256 `4d33f59dc35785349a94c49559d40868e927f5b0d6cdb00405390db8d0267533`，附二 SHA-256 `437fbbfbb2fba86c1bda4558ac5e6b0949d8286433b0143c3f920571ce20dc0f`。两份测试一共 30 条全过，`ruff` 两样都过。
- 12-06 回放只留 `t148-v1` 一家来试，别的模型的数一眼没看。一遍不到 3 秒。12-31 03:32 把附一、附二贴在主干 `ec9b4acf` 上又试了一遍：贴得上，30 条测试全过，照数据提交 `0e54b370` 那份库出来的三个文件和上面验收的数一字不差。06:35 加了三列，贴在主干 `515ea696` 上再试：30 条全过；`exam_extras.json` 除了那三列一个数没变，`matches.jsonl` 逐字节一样，另写的那份脚本把新三列也逐格对过。
- 脚本在试做脚本分支 `claude/trial-scripts-vu4wzz` 的 `trial-scripts/T274/`：`slim_replay.py`（瘦身）、`check274.py`（另写一遍逐格对）。

## 附一 参考改法

程序、`README.md`、`docs/ARCHITECTURE.md` 三处，对着主干 `515ea696`。

````diff
diff --git a/README.md b/README.md
index cdb5f80..0f27ac4 100644
--- a/README.md
+++ b/README.md
@@ -162,7 +162,7 @@ PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
 
 加 `--reference <已发布的goal_pricing.json>` 可核对技术清单、恢复行数和概率，并带回原用时和生成时刻以比较整份附件。
 
-T257 用 `python -m zucai.predict.goal_pricing.exam_extras <产物目录> --archive <数据分支检出目录> --database <feeds.db> --out <新文件夹>` 离线核算抓冷门、单关和二串一，默认只算 `t148-v1`，正式大考完成后才可加 `--model t164-v1` 同场比较。
+T257、T274 用 `python -m zucai.predict.goal_pricing.exam_extras <产物目录> --archive <数据分支检出目录> --database <feeds.db> --out <新文件夹>` 离线核算抓冷门、单关和二串一、平局、各类赛事，默认只算 `t148-v1`，正式大考完成后才可加 `--model t164-v1` 同场比较。
 
 T148 比较同一场比赛有无缺阵人数时的概率：`PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m zucai.predict.goal_pricing.absence_replay --db <静态库> --out <新目录> --as-of <UTC截点>`。
 
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 38bd779..c76181e 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -3815,6 +3815,8 @@ T261-1 读取历史时，首发名单和球员统计按接口比赛编号分别
 有数且分量绝对值小于 0.001 时标「数据说没用」。 [字段口径与对账](DATA_SOURCES.md#t179-api-football-技术统计空值的口径)
 
 T257 的 `exam_extras` 只读已完成的回放、官方赛果页和静态库，按竞彩日核算抓冷门、单关和二串一，另按开球的北京日期用收盘平均价复核冷门，结果只供赛后对照，不参与选参、挑候选或记账。
+T274 在同一份报告末尾加平局和各类赛事两节。平局比较各家只问平不平的扣分、过线和一样多场时的真平数。
+各类赛事按 `competition_kind` 分成联赛、国内杯赛、欧战、国家队、别的，各自与 `t148-v1`、竞彩赔率比扣分。
 
 历史技术和球员行共用 t148-v1 的 `effective_technical_time` 保守口径。补采或赛后超过七天取得的行，
 按赛后下一个周一 12:00 UTC 计。赛后七天内采集的行取实际采集与可核发布时间中较晚的时间。
diff --git a/src/zucai/predict/goal_pricing/exam_extras.py b/src/zucai/predict/goal_pricing/exam_extras.py
index 798ad87..f52bd03 100644
--- a/src/zucai/predict/goal_pricing/exam_extras.py
+++ b/src/zucai/predict/goal_pricing/exam_extras.py
@@ -1,4 +1,4 @@
-"""Read-only, post-replay upset and single/two-leg comparisons (T257)."""
+"""Read-only, post-replay comparisons: upsets and picks (T257), draws and kinds (T274)."""
 
 import argparse
 import json
@@ -13,6 +13,7 @@ from itertools import combinations, product
 from pathlib import Path
 
 from zucai import daily_picks
+from zucai.predict.goal_pricing.same_level_form import competition_kind
 from zucai.scoreboard.score import OUTCOMES, instant, outcome
 from zucai.sources.sporttery import BEIJING
 
@@ -21,6 +22,15 @@ FINAL = "t164-v1"
 MARKET = "market"
 SEED, DRAWS = 3301, 2_000
 VALUE = 1.05
+# Fixed before the exam. Only DRAW_LINE gets a verdict, the others are printed for reference.
+DRAW_LINES, DRAW_LINE = (0.27, 0.28, 0.29, 0.30), 0.29
+KINDS = {
+    "league": "联赛",
+    "cup": "国内杯赛",
+    "uefa": "欧战",
+    "national": "国家队",
+    "other": "别的",
+}
 
 
 @dataclass(frozen=True)
@@ -30,6 +40,7 @@ class Forecast:
     score: str
     result: str
     models: dict
+    league: str
 
 
 @dataclass(frozen=True)
@@ -45,6 +56,7 @@ class Game:
     away: str = ""
     single_open: bool = False
     known: bool = False
+    league: str = ""
 
     @property
     def favourite(self):
@@ -98,6 +110,7 @@ def _forecasts(folder, models):
                 f"{actual['home_goals']}:{actual['away_goals']}",
                 outcome(actual),
                 probabilities,
+                row.get("league", ""),
             )
     if not forecasts:
         raise ValueError("回放没有比赛")
@@ -228,6 +241,7 @@ def _jc_games(db, forecasts, fixtures, pairs, official):
             probabilities={**g.models, MARKET: _market(odds)},
             single_open=str(row.get("bettingSingle")) == "1",
             known=all(t in first and first[t] < g.cutoff for t in (h, a)),
+            league=g.league,
         )
     games = sorted(games.values(), key=lambda g: (g.day, g.match_id))
     coverage = dict(
@@ -318,11 +332,19 @@ def _tally(games):
     )
 
 
-def _compare(hot, picks, left, right):
+def _upset(game):
+    return game.result != game.favourite
+
+
+def _drawn(game):
+    return game.result == "d"
+
+
+def _compare(hot, picks, left, right, caught=_upset):
     by_day = dict.fromkeys((g.day for g in hot), 0)
     for source, sign in ((left, 1), (right, -1)):
         for g in picks[source]:
-            by_day[g.day] += sign * (g.result != g.favourite)
+            by_day[g.day] += sign * caught(g)
     overlap = {g.match_id for g in picks[left]} & {g.match_id for g in picks[right]}
     interval = _interval(by_day, sum) if picks[left] else None
     rival = "赔率" if right == MARKET else right
@@ -377,6 +399,130 @@ def _upsets(games, models):
     )
 
 
+def _first_choice(scores, result):
+    """Equal first choices share one hit, as in the single-pick table (T247)."""
+    best = max(scores.values())
+    return (scores[result] == best) / sum(x == best for x in scores.values())
+
+
+def _called(games, source, way):
+    """One row: were the games this source called likeliest to be drawn really drawn?"""
+    return dict(
+        source=source,
+        way=way,
+        matches=len(games),
+        draws=sum(map(_drawn, games)),
+        expected_own=math.fsum(g.probabilities[source]["d"] for g in games),
+        expected_market=math.fsum(g.probabilities[MARKET]["d"] for g in games),
+        first_choice=math.fsum(_first_choice(g.probabilities[source], g.result) for g in games),
+    )
+
+
+def _draws(games, models):
+    sources = (*models, MARKET)
+    lines = []
+    for line in DRAW_LINES:
+        for name in sources:
+            over = [g for g in games if round(g.probabilities[name]["d"], 15) >= line]
+            row = _called(over, name, line)
+            if line == DRAW_LINE and name != MARKET:
+                chances = [g.probabilities[MARKET]["d"] for g in over]
+                row.update(_skill(row["draws"], chances, row["expected_own"]))
+            lines.append(row)
+    count = round(len(games) / 20)
+    picks = {
+        name: sorted(games, key=lambda g: (-g.probabilities[name]["d"], g.match_id))[:count]
+        for name in sources
+    }
+    return dict(
+        matches=len(games),
+        days=len({g.day for g in games}),
+        draws=sum(map(_drawn, games)),
+        lines=lines,
+        equal=[_called(picks[name], name, "equal") for name in sources],
+        comparisons=[_compare(games, picks, a, b, _drawn) for a, b in combinations(sources, 2)],
+    )
+
+
+def _pairs(forecasts, games, models):
+    """The daily model on every replayed game, the odds where a last official price exists."""
+    if len(models) > 1:
+        yield (
+            models[0],
+            BASELINE,
+            [
+                (g.league, g.kickoff, g.models[models[0]], g.models[BASELINE], g.result)
+                for _, g in sorted(forecasts.items())
+            ],
+        )
+    for name in models:
+        yield (
+            name,
+            MARKET,
+            [
+                (g.league, g.day, g.probabilities[name], g.probabilities[MARKET], g.result)
+                for g in games
+            ],
+        )
+
+
+def _loss_gap(rows):
+    """Left minus right log loss per 100 games, resampled by complete days."""
+    days = defaultdict(list)
+    for day, left, right, result in rows:
+        gap = math.log(max(right[result], 1e-15)) - math.log(max(left[result], 1e-15))
+        days[day].append(gap)
+    totals = {day: (math.fsum(gaps), len(gaps)) for day, gaps in days.items()}
+    return dict(
+        matches=len(rows),
+        difference=_per_100(totals.values()) if rows else None,
+        interval=_interval(totals, _per_100),
+    )
+
+
+def _drawn_or_not(scores):
+    return {True: scores["d"], False: scores["h"] + scores["a"]}
+
+
+def _by_pair(forecasts, games, models):
+    """Who tells draws from the rest better, then every kind of competition on its own."""
+    senses, kinds = [], []
+    for left, right, rows in _pairs(forecasts, games, models):
+        two_way = [
+            (day, _drawn_or_not(a), _drawn_or_not(b), result == "d")
+            for _, day, a, b, result in rows
+        ]
+        senses.append(
+            dict(
+                left=left,
+                right=right,
+                draws=sum(row[3] for row in two_way),
+                expected=[math.fsum(row[side][True] for row in two_way) for side in (1, 2)],
+                **_loss_gap(two_way),
+            )
+        )
+        split = defaultdict(list)
+        for league, *row in rows:
+            split[competition_kind(league)].append(row)
+        for kind in KINDS:
+            part = split[kind]
+            kinds.append(
+                dict(
+                    kind=kind,
+                    left=left,
+                    right=right,
+                    hits=[
+                        math.fsum(_first_choice(row[side], row[3]) for row in part)
+                        for side in (1, 2)
+                    ],
+                    draws=sum(row[3] == "d" for row in part),
+                    expected=[math.fsum(row[side]["d"] for row in part) for side in (1, 2)],
+                    **_loss_gap(part),
+                )
+            )
+    return senses, kinds
+
+
 def _mean_return(games):
     if not games:
         return None
@@ -518,7 +664,7 @@ def _return_verdict(row, blind):
     return "强一点，还是赔" if paid > blind else "不如闭着眼"
 
 
-def _report(games, coverage, reference, models):
+def _report(games, coverage, reference, models, forecasts):
     blind = _blind(games)
     picks = {name: _picks(games, name) for name in (*models, MARKET)}
     for rows in picks.values():
@@ -530,6 +676,7 @@ def _report(games, coverage, reference, models):
             else:
                 baseline = "single"
             row["verdict"] = _return_verdict(row, blind[baseline])
+    senses, kinds = _by_pair(forecasts, games, models)
     return dict(
         models=models,
         coverage=coverage,
@@ -539,6 +686,8 @@ def _report(games, coverage, reference, models):
         upsets=dict(jc=_upsets(games, models), closing=_upsets(reference, models)),
         blind=blind,
         picks=picks,
+        draws=dict(jc=_draws(games, models), closing=_draws(reference, models), senses=senses),
+        kinds=kinds,
     )
 
 
@@ -631,6 +780,94 @@ def _pick_lines(report):
             )
 
 
+def _gap(row):
+    """The loss gap with its range, and the reading fixed before the exam."""
+    if not row["matches"]:
+        return "—", "没有样本"
+    low, high = row["interval"]
+    left, right = _label(row["left"]), _label(row["right"])
+    verdict = f"{left}更准" if high < 0 else f"{right}更准" if low > 0 else "分不出"
+    return f"{row['difference']:+.1f}（{low:+.1f} 到 {high:+.1f}）", verdict
+
+
+def _draw_lines(report):
+    yield "## 平局"
+    yield ""
+    yield "先看谁更会认平局。每场只问平不平，按各家报的机会扣分，报得越离谱扣得越多。"
+    yield "差是前一家减后一家，按一百场算，负数是前一家更准。"
+    yield "和现在的模型比，用回放的全部比赛。和赔率比，只用有竞彩停售前赔率的比赛。"
+    yield ""
+    yield (
+        "| 前一家 | 后一家 | 场数 | 真平 | 前一家预计 | 后一家预计 |"
+        " 每百场扣分差（运气范围） | 怎么看 |"
+    )
+    yield "| --- | --- | ---: | ---: | ---: | ---: | --- | --- |"
+    for row in report["draws"]["senses"]:
+        gap, verdict = _gap(row)
+        yield (
+            f"| {_label(row['left'])} | {_label(row['right'])} | {row['matches']} | "
+            f"{row['draws']} | {_number(row['expected'][0])} | {_number(row['expected'][1])} | "
+            f"{gap} | {verdict} |"
+        )
+    yield ""
+    yield "再看挑出来的场次。过线，指这一家自己报的平局机会到了这个数。"
+    yield "一样多场，指每家各挑自己最看平的二十分之一，挑中的场数相减，看谁多。"
+    yield "首选猜中，指同样这些场照它最看好的那一样猜，并列就平分。明显线同上。"
+    yield f"只有过 {100 * DRAW_LINE:.0f} 那一行下结论，别的线只供参考。"
+    yield ""
+    yield (
+        "| 尺子 | 挑法 | 来源 | 场数 | 真平 | 自己预计 | 赔率预计 | 首选猜中 | 明显线 | 怎么看 |"
+    )
+    yield "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |"
+    for key, title in (("jc", "竞彩"), ("closing", "收盘平均价（参考）")):
+        a = report["draws"][key]
+        yield (
+            f"| {title} | 全部 | — | {a['matches']} | {a['draws']} | — | — | — | — |"
+            f" 共 {a['days']} 天 |"
+        )
+        for row in a["lines"]:
+            yield (
+                f"| {title} | 过 {100 * row['way']:.0f} | {_label(row['source'])} | "
+                f"{row['matches']} | {row['draws']} | {_number(row['expected_own'])} | "
+                f"{_number(row['expected_market'])} | {_number(row['first_choice'])} | "
+                f"{row.get('threshold') or '—'} | {row.get('skill', '只供参考')} |"
+            )
+        for row in a["equal"]:
+            notes = [
+                f"减{_label(pair['right'])} {pair['difference']}"
+                f"（{_span(pair['interval'])}），{pair['verdict']}"
+                for pair in a["comparisons"]
+                if pair["left"] == row["source"]
+            ]
+            yield (
+                f"| {title} | 一样多场 | {_label(row['source'])} | {row['matches']} | "
+                f"{row['draws']} | {_number(row['expected_own'])} | "
+                f"{_number(row['expected_market'])} | {_number(row['first_choice'])} | — | "
+                f"{'。'.join(notes) or '—'} |"
+            )
+
+
+def _kind_lines(report):
+    yield "## 分开看各类赛事"
+    yield ""
+    yield "每场按胜平负的赛果扣分，差的读法和上面一样。首选并列就平分。"
+    yield "这里行数多，碰巧有一行过线不稀奇。场数少的多半分不出。只当线索，不算过没过。"
+    yield ""
+    yield (
+        "| 赛事 | 前一家 | 后一家 | 场数 | 前一家首选猜中 | 后一家首选猜中 |"
+        " 真平 | 前一家预计平 | 后一家预计平 | 每百场扣分差（运气范围） | 怎么看 |"
+    )
+    yield "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |"
+    for row in report["kinds"]:
+        gap, verdict = _gap(row)
+        yield (
+            f"| {KINDS[row['kind']]} | {_label(row['left'])} | {_label(row['right'])} | "
+            f"{row['matches']} | {_number(row['hits'][0])} | {_number(row['hits'][1])} | "
+            f"{row['draws']} | {_number(row['expected'][0])} | {_number(row['expected'][1])} | "
+            f"{gap} | {verdict} |"
+        )
+
+
 def _render(report):
     c = report["coverage"]
     mean = "—" if c["mean_return"] is None else f"{c['mean_return']:.4f}"
@@ -655,6 +892,10 @@ def _render(report):
             "",
             *_pick_lines(report),
             "",
+            *_draw_lines(report),
+            "",
+            *_kind_lines(report),
+            "",
         ]
     )
 
@@ -664,7 +905,9 @@ def _json(data):
 
 
 def main(argv=None):
-    parser = argparse.ArgumentParser(description="大考赛后对照，抓冷门和单关、二串一")
+    parser = argparse.ArgumentParser(
+        description="大考赛后对照，抓冷门、单关和二串一、平局、各类赛事"
+    )
     parser.add_argument("folder", type=Path)
     parser.add_argument("--archive", type=Path, required=True)
     parser.add_argument("--database", type=Path, required=True)
@@ -688,7 +931,7 @@ def main(argv=None):
         fixtures, pairs, twins = _match_index(db, forecasts)
         games, coverage = _jc_games(db, forecasts, fixtures, pairs, _official(args.archive))
         reference = list(_closing_games(db, forecasts, fixtures, twins))
-    report = _report(games, coverage, reference, models)
+    report = _report(games, coverage, reference, models, forecasts)
     out.mkdir(parents=True)
     (out / "exam_extras.json").write_text(_json(report), encoding="utf-8", newline="\n")
     (out / "exam_extras.md").write_text(_render(report), encoding="utf-8", newline="\n")
````

## 附二 测试

存成 `tests/test_t274_draws_and_kinds.py`。

````python
"""T274: draws and kinds of competitions, on synthetic finished games only."""

import json
import math
from datetime import date

import pytest

from zucai.predict.goal_pricing import exam_extras as exam

NEW, OLD = "t164-b", "t148-v1"
FLAT = dict(h=0.4, d=0.25, a=0.35)


def _scores(draw, home=None):
    home = (1 - draw) * 0.6 if home is None else home
    return dict(h=home, d=draw, a=1 - draw - home)


def _game(key, new, old=None, odds=(2, 4, 4), result="h", day="2026-08-01", league="英超"):
    prices = dict(zip("hda", odds, strict=True))
    return exam.Game(
        match_id=key,
        day=day,
        odds=prices,
        probabilities={
            NEW: _scores(new),
            OLD: _scores(new if old is None else old),
            "market": exam._market(prices),
        },
        result=result,
        league=league,
    )


def _forecast(league, new, old, result="h", day=date(2026, 8, 1)):
    return exam.Forecast(day, None, "", result, {NEW: new, OLD: old}, league)


def _row(table, source, way):
    (row,) = [r for r in table["lines"] if r["source"] == source and r["way"] == way]
    return row


def test_lines_are_inclusive_fixed_and_only_one_gets_a_verdict():
    assert exam.DRAW_LINES == (0.27, 0.28, 0.29, 0.30) and exam.DRAW_LINE == 0.29
    games = [
        _game("1", 0.29, result="d"),
        _game("2", 0.1 + 0.19),  # 0.29000000000000004
        _game("3", 0.28999999999999998, result="d"),
        _game("4", 0.2899),
        _game("5", 0.30, result="d"),
    ]
    table = exam._draws(games, (NEW,))
    assert (table["matches"], table["days"], table["draws"]) == (5, 1, 3)
    assert [_row(table, NEW, w)["matches"] for w in exam.DRAW_LINES] == [5, 5, 4, 1]
    main = _row(table, NEW, 0.29)
    assert main["draws"] == 3
    assert main["expected_own"] == pytest.approx(1.17)
    assert main["expected_market"] == pytest.approx(1.0)  # four games at 25%
    assert main["threshold"] == 4 and main["skill"] == "多中了一些，仍看不出本事"
    # The odds are at 25% on every game, so no line of theirs is reached.
    assert all(_row(table, "market", w)["matches"] == 0 for w in exam.DRAW_LINES)
    judged = [(r["source"], r["way"]) for r in table["lines"] if "skill" in r]
    assert judged == [(NEW, 0.29)]


def test_first_choice_on_the_called_games_splits_ties():
    games = [
        _game("1", 0.3, result="h"),  # home 0.42 is the first choice
        _game("2", 0.4, result="d"),  # draw 0.40 beats home 0.36
    ]
    assert _row(exam._draws(games, (NEW,)), NEW, 0.30)["first_choice"] == 2
    assert exam._first_choice(dict(h=0.4, d=0.4, a=0.2), "d") == 0.5
    assert exam._first_choice(dict(h=0.4, d=0.4, a=0.2), "a") == 0
    # The odds share a first choice too: 2.5 on both the draw and the away team.
    tied = exam._draws([_game("1", 0.3, odds=(5, 2.5, 2.5), result="d")], (NEW,))
    assert _row(tied, "market", 0.30)["first_choice"] == 0.5


def test_equal_numbers_break_ties_by_id_and_resample_every_day():
    # Twenty games on two days, one twentieth is one game each.
    games = [_game(f"{i:02d}", 0.25, 0.25, day="2026-08-02") for i in range(17)]
    games += [
        _game("90", 0.33, 0.2, result="d"),
        _game("9", 0.33, 0.2),  # "9" sorts before "90"
        _game("a", 0.2, 0.2, odds=(4, 2, 4), result="d"),
    ]
    table = exam._draws(games, (NEW, OLD))
    assert table == exam._draws(games[::-1], (NEW, OLD))
    new, old, market = table["equal"]
    assert [row["matches"] for row in (new, old, market)] == [1, 1, 1]
    assert (new["draws"], old["draws"], market["draws"]) == (0, 0, 1)
    assert market["expected_own"] == market["expected_market"] == pytest.approx(0.5)
    by_name = {(c["left"], c["right"]): c for c in table["comparisons"]}
    assert set(by_name) == {(NEW, OLD), (NEW, "market"), (OLD, "market")}
    pair = by_name[NEW, "market"]
    # The odds caught one on 1 August. 2 August has no pick but is still resampled.
    assert pair["difference"] == -1 and pair["interval"] == [-2, 0]
    assert pair["overlap"] == 0 and pair["verdict"] == "分不出谁强"
    assert by_name[NEW, OLD]["difference"] == 0


def test_draw_or_not_is_scored_apart_from_which_side_wins():
    # Same draw chance, opposite sides. Draws cannot be told apart, the result can.
    left, right = _scores(0.3, home=0.6), _scores(0.3, home=0.1)
    forecasts = {
        "1": _forecast("英超", left, right),
        "2": _forecast("英超", left, right, "d", date(2026, 8, 2)),
    }
    senses, kinds = exam._by_pair(forecasts, [], (NEW, OLD))
    assert [(r["left"], r["right"]) for r in senses] == [
        (NEW, OLD),
        (NEW, "market"),
        (OLD, "market"),
    ]
    assert senses[0]["matches"] == 2 and senses[0]["draws"] == 1
    assert senses[0]["expected"] == pytest.approx([0.6, 0.6])
    assert senses[0]["difference"] == pytest.approx(0)
    assert senses[1]["matches"] == 0 and senses[1]["interval"] is None
    league = kinds[0]
    assert (league["kind"], league["matches"], league["hits"]) == ("league", 2, [1, 0])
    assert league["draws"] == 1 and league["expected"] == pytest.approx([0.6, 0.6])
    # Only the home win separates them: ln(0.1) - ln(0.6), over two games.
    assert league["difference"] == pytest.approx(100 * math.log(0.1 / 0.6) / 2)
    assert league["interval"] == pytest.approx([100 * math.log(0.1 / 0.6), 0])


def test_negative_gap_means_the_left_source_is_better_and_days_stay_whole():
    good, bad = _scores(0.4), _scores(0.2)
    rows = [
        ("d1", good, bad, "d"),
        ("d1", good, bad, "d"),
        ("d2", good, bad, "d"),
    ]
    gap = exam._loss_gap(rows)
    assert gap["matches"] == 3
    assert gap["difference"] == pytest.approx(-100 * math.log(2))
    assert gap["interval"] == pytest.approx([-100 * math.log(2)] * 2)
    named = dict(left=NEW, right="market", **gap)
    assert exam._gap(named) == ("-69.3（-69.3 到 -69.3）", f"{NEW}更准")
    assert exam._gap({**named, "interval": [-1, 1]})[1] == "分不出"
    assert exam._gap({**named, "interval": [-1, 0]})[1] == "分不出"
    assert exam._gap({**named, "interval": [0.1, 1]})[1] == "赔率更准"
    assert exam._gap({**named, "matches": 0, "interval": None}) == ("—", "没有样本")


def test_zero_chance_is_finite():
    gap = exam._loss_gap([("d1", dict(h=1, d=0, a=0), FLAT, "d")])
    assert math.isfinite(gap["difference"]) and gap["difference"] > 3000


def test_every_kind_is_counted_once_and_named():
    leagues = dict(英超="league", 德国杯="cup", 欧冠="uefa", 欧国联="national", 亚冠精英="other")
    forecasts = {k: _forecast(k, _scores(0.3), _scores(0.2)) for k in [*leagues, ""]}
    games = [_game(k, 0.3, league=k) for k in leagues]
    _, rows = exam._by_pair(forecasts, games, (NEW, OLD))
    assert [row["kind"] for row in rows] == [*exam.KINDS] * 3
    counted = {(r["left"], r["right"], r["kind"]): r["matches"] for r in rows}
    for kind in exam.KINDS:
        # A row without a competition name lands in the last kind and stays visible.
        assert counted[NEW, OLD, kind] == (2 if kind == "other" else 1)
        assert counted[NEW, "market", kind] == counted[OLD, "market", kind] == 1
    single, _ = exam._by_pair(forecasts, games, (OLD,))
    assert [(r["left"], r["right"]) for r in single] == [(OLD, "market")]


def test_report_keeps_the_earlier_parts_first_and_prints_every_new_row():
    games = [
        _game("1", 0.3, 0.27, result="d"),
        _game("2", 0.2, 0.31, day="2026-08-02", league="欧国联"),
    ]
    forecasts = {
        g.match_id: _forecast(
            g.league,
            g.probabilities[NEW],
            g.probabilities[OLD],
            g.result,
            date.fromisoformat(g.day),
        )
        for g in games
    }
    coverage = dict(
        **dict.fromkeys(("official", "not_paid", "no_odds", "unmatched", "ambiguous"), 0),
        score_mismatch=0,
        start="2026-08-01",
        end="2026-08-02",
        forecasts=2,
        matched=2,
        unmatched_by_league={},
        days=2,
        single_open=0,
        unknown=0,
        mean_return=0.9,
    )
    report = exam._report(games, coverage, [], (NEW, OLD), forecasts)
    json.loads(exam._json(report))
    text = exam._render(report)
    heads = [line for line in text.splitlines() if line.startswith("## ")]
    assert heads == ["## 抓冷门", "## 单关、二串一", "## 平局", "## 分开看各类赛事"]
    draws, kinds = text.split("## 平局")[1].split("## 分开看各类赛事")
    rows = [line for line in draws.splitlines() if line.startswith("| ") and "---" not in line]
    # Three pairs, then per ruler one total, 4 lines x 3 sources and 3 equal-number rows.
    assert len(rows) == 1 + 3 + 1 + 2 * (1 + 12 + 3)
    widths = {line.count("|") for line in rows[:4]}, {line.count("|") for line in rows[4:]}
    assert widths == ({9}, {11})
    rows = [line for line in kinds.splitlines() if line.startswith("| ") and "---" not in line]
    assert len(rows) == 1 + 3 * 5 and {line.count("|") for line in rows} == {12}
    assert sum("没有样本" in line for line in rows) == 9
    assert "market" not in text
````
