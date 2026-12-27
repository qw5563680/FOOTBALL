# T247 最终报告里的「单选命中率」小表：从回放的产物算，三行用同一批比赛

## 来源

- 所有者 2026-12-14 同意（讨论窗口 12-14 晚转达，T164 单子第 26 行）：T164 最终报告和换上后的大白话成绩单，加两行「胜平负单选命中率」「比分单选命中率」（每场只取概率最高的一个，平局照算），新模型、t148-v1、竞彩赔率各一行；只作展示，不参与选参。写法在 T164 单子第 236–241 行，验收在第 316 行。
- 2026-12-27 审查窗口翻出来：这张小表程序里还没有，任务表上也漏记了（小毛病清单 C110）。所以单拿出来写这一张，赶在最后一次回放的报告出来以前做完。
- 这张单不是新要求，是把 T164 单子里所有者同意过的那一条做出来。数法以 T164 第 236–241 行为准，本单只写明落在程序哪里、怎么交。
- 所有者同意的那一条里还有「换上后的大白话成绩单」：照 T164 第 318 行，那是换上以后一天内 Claude 发给所有者的那一张，单选命中率两项的数直接取最终报告「两块合在一起」那一块、写明场数。所以这张表做出来，那一张就有数可取，不用另出单。它不是每周成绩单。

## 大白话

- 报告里现在只有「概率准不准」（Log Loss），没有「每场只猜一个，猜中几成」。所有者要看后一种，胜平负一行、比分一行。
- 新模型、t148-v1、竞彩赔率三家用同一批比赛来比（三家都有这一玩法概率的那些场），不然场数不一样没法比。
- 赔率常有两项一样低的（比如主胜、客胜赔率相同）。这种场不能总算给排在前面的那一项，按并列的项数平分。
- 只是给人看的数，挑参数、挑候选都不看它。
- 这张表的场数不多：三家都有这一玩法概率的比赛才进表，而竞彩报价是 11 月起才有的（审查窗口在 12-06 那份初步回放上数的：6,518 场里有报价的只有 405 场，全在 6 个星期里）。到最后一次回放时会再多几百场（Claude 估的）。讲给所有者时先说这一句，免得他以为漏了比赛。

## 怎么交

- 分支 `codex/T247-single-pick-table`，一个 PR，标题 `【AI交接】T247: 最终报告加单选命中率小表`。
- 要改的文件：`src/zucai/predict/goal_pricing/t164_report.py`、`tests/test_t164_report.py`、`README.md`（加一行用法）、`docs/ARCHITECTURE.md`（T164 报告那一段加一句）。别的文件不该动；要动先在 PR 里说明。参考实现和测试在附一、附二（审查窗口写的，在主干上跑过），可以照用。
- 不改流程文件，DeepSeek 审过可以合并。不改每天出预测那条路，**合并后不派确认运行**。
- 合并前核对归核对窗口（验收标准第 3 条）。
- 退得回去：只多一个报告里的小表和一个只读的命令。
- 和 T245 的先后：要么赶在 T245 试跑以前合并（最后一次回放的报告里直接带这张表），要么等真跑完再合并（用范围第 3 条的命令对着跑完的产物另算一份）。**别在试跑和真跑中间合并**：真跑用的是试跑通过的那个提交，中间主干换了就得重新试跑。哪一种都不挡开跑。

## 写单时查过的三样

1. **几张单会不会改到同一个文件**（主干 `c4d8997a`，对着开着的 PR 的文件清单查的）：#542、#545、#546、#548、#549、#550、#551、#388 都不改 `t164_report.py`、`tests/test_t164_report.py`、`t157_replay.py`、`evaluation.py`。T245（草稿）改的是 `t164_replay.py` 和新流程文件，不改这两个文件；它调 `summarize`、`render` 的那几行（`t164_replay.py` 第 1188–1190、1226 行）本单不用它改。
2. **数法是不是同一种**：不是，所以才要这张单。现在程序里的「命中」（`t157_replay.py` 第 271–281 行 `_measure`）并列时取排在前面的那一项，每一对比较各用各的场数；T164 第 239、240 行要的是并列平分、三行同一批比赛。本单的表另算，不改 `_measure`（它的结果在 2.5 的各张表和 `summary.json` 里，改了那些数会跟着变）。
3. **实现者拿不拿得到数据**：测试只用构造的几场，不用库。核对窗口另拿 12-06 初步回放存着的产物跑一遍命令（位置和 SHA256 在 `reports/t164-full-model/README.md` 第 433–465 行）。

本单不动新模型和它读的数据，体检命令的数不受影响，不贴。

## 现状（主干 `c4d8997a`，Claude 读程序得出的，没跑）

1. 报告怎么出：`t164_replay.py` 第 1188–1190 行调 `t164_report.summarize(predictions.jsonl, references.jsonl, primary=…)`，结果存 `summary.json`；第 1226 行调 `render` 写 `README.md`。
2. `summarize`（`t164_report.py` 第 125–165 行）把留出以后的比赛分三块：`holdout`（留出）、`fresh`（全新，`FRESH_START`＝2026-12-05 起）、`combined`（合计）。全新一块不满 `MIN_FRESH`＝300 场不给区间（第 155 行）。
3. 每场每家的分数由 `_marks`（第 72–85 行）算，用的是 `_measure`：`max(choices, key=…) == actual`，几项一样大时取 `BUCKETS` 里排在前面的（胜平负的顺序是主胜、平、客胜）。
4. 配对比较 `_comparison`（`t157_replay.py` 第 330–339 行）一次只拿选中的候选和一家比，各用「两边都有」的场；区间 `_paired`（`evaluation.py` 第 244–264 行）现在只用来给 Log Loss 的差，按 UTC 周整块重抽样 2,000 次、种子 3301（`BOOTSTRAP`，第 26 行）。它只取每家那一对数的第一个相减（第 248 行），周数不到 2 不给区间（第 253 行）；所以把「损失」换成「这一场猜中几分之几」就能直接用，不用另写重抽样。
5. `render` 的表（第 172–185 行 `_paired_rows`）只印 Log Loss。`summary.json` 里每一对的 `left`、`right` 带着 `top_accuracy`，可那是第 3、4 条的数法，报告里也没印。
6. 竞彩赔率在 `references.jsonl` 每场的 `comparisons["market"]`，按玩法给去抽水以后的概率。真产物里 `market` 这个键每场都在，没有报价的场值是 null（`t164_replay.py` 第 846 行 `market=markets.get(key)`）；有报价的也可以只有其中几样玩法。12-06 那份初步回放（审查窗口数的）：6,518 场里 null 6,113 场，四样玩法都有 385 场，缺胜平负 18 场，只有比分和总进球 2 场。`_marks` 第 82 行这几种都跳过；现成测试 `tests/test_t164_report.py` 第 58–73 行只有「没有这个键」那一种，没有 null 的。t148-v1 在 `predictions.jsonl` 每场的 `predictions["t148-v1"]`。
7. 现成测试 `tests/test_t164_report.py` 3 条（第 39、58、76 行），没有一条碰命中率。
8. 最后一次回放里每场 `predictions` 的键（`t164_replay.py` 第 704–752 行）：`t148-v1`、`t157-b`、`t164-base`、`t164-a`、`t164-b`、`window_goals_only`、`without_absences` 和几样 `team_without_…`。「新模型」取 `summary.json` 的 `selected`（`t164_report.py` 第 151 行）。`summary.json` 只有 `t164_replay.py` 和 `render` 读（第 1188–1226 行），没有哪里按「键一个不多一个不少」校验它，加一个键不会卡住别处。
9. **每周成绩单已经有「首选命中率」一列**（`scoreboard/weekly_render.py` 第 105–118 行，四个玩法、每个来源一行；换上以后「正式模型」那一行就是新模型，留在后台接着算的那一份在「旧模型（后台）」那一行——`weekly.py` 第 246–263 行；记着「上一任」的班次，这一行读的是 `goal_pricing_previous` 那份附件里带伤停的那一套——`weekly.py` 第 176–189 行；T164 单子第 213、215 行写明换上时上一任就是 `t148-v1`）。它的数法和本单这张表有两处不一样：并列取排在前面的（`scoreboard/weekly_metrics.py` 第 91 行、`scoreboard/markets.py` 第 71–72 行）；每行各用各的场数（表里写着场数）。本单不改它，见「不做」和「以后要补」（小毛病清单 C117）。

## 范围

1. **算**（`t164_report.py`；参考实现见附一，名字可以改）：对三块（留出、全新、合计）各算一次，玩法只算 `had`（胜平负）和 `crs`（比分 31 档）两样，三行是选中的候选（`primary`）、`t148-v1`、`market`。
   - 进表的比赛：这一玩法有赛果档（`actual_buckets`），而且三家都有这一玩法的概率。三行场数一定一样，写出来。
   - 每场每家：找出概率最大的那几项（存着的数完全相等才算并列，不设容差）。赛果在这几项里，这一场算猜中 1 ÷ 并列项数；不在，算 0。并列项数大于 1 的，这一家的「并列场数」加 1。
   - 平局照算：赛果是平局的场照样进表；最大的是平局（或平局的比分）就取平局。
   - 每行给：场数、猜中（各场相加，可以带小数）、命中率＝猜中 ÷ 场数、并列场数。
   - 两个差：选中的候选减 `t148-v1`、选中的候选减 `market`，各场猜中之差的平均（报告里写成百分点）。区间直接用 `evaluation._paired`（现状第 4 条），不另写重抽样：同一批比赛按 UTC 周整块重抽样，用 `BOOTSTRAP` 的次数和种子，取 2.5% 和 97.5% 两个分位。哪一块给区间，和这一块在第 155 行的开关一样（全新一块不满 300 场只报点值；300 数的是这一块全部比赛，不是进表的那些）；周数不到 2 的不给。
   - 这一玩法一场进表的都没有，三行场数写 0、别的写空，不报错。
2. **进报告**：`summarize` 的结果里加一个键（参考实现叫 `single_pick`），`summary.json` 跟着多这一块；别的键一个字不变。`render` 在 2.5 的表后面加一张小表，表头用大白话：范围、玩法、来源、场数、猜中、命中率、并列场数、新模型减它（百分点）、95% 区间。差和区间一个方向：都是新模型减这一家，正数表示新模型猜中得多；新模型自己那一行这两格写「—」。表上面写明数法（每场只取概率最高的一项；并列平分；三行同一批比赛；差的方向；只作展示）。`summary` 里没有这个键的旧产物，`render` 照旧能出报告、不印这张表。
3. **对着已经跑完的产物另算**：`python -m zucai.predict.goal_pricing.t164_report <产物目录> --out <另一个文件夹>`，读目录里的 `predictions.jsonl`、`references.jsonl` 和 `summary.json`（只取 `selected`），把这张表的数（`single_pick.json`）和印好的小表（`single_pick.md`）写进 `--out` 指的文件夹；不往屏幕上打印（项目规矩：不用 `print`）。
   - `--out` 就是产物目录、或者在产物目录里面的，拒绝。参考实现是新建这个文件夹，已经有了就停、不覆盖。
   - 两个大文件一行一行读，不整份读进内存（审查窗口在 12-06 那份上量的：一行一行读 5.9 秒、230 MB；整份读 17 秒、1.1 GB）。
   - 不改产物目录里任何一个文件（`SHA256SUMS` 还对得上）。`README.md` 快速开始加一行用法。
   - 这条命令只对着已经跑完、出产物时过了 `summarize` 那几道检查的目录用；参考实现没有重做那几道检查（球队输出里没有市场字段、没有选参期的比赛）。本单不要求重做。
   - 两个文件的比赛编号对不齐（哪一边多出来一场都算），报错停下、不出表、不建 `--out` 的文件夹，报的话和 `summarize` 第 130 行那一句一样。参考实现里对照多出来的报这一句，预测多出来的报的是 `KeyError`，Codex 改成同一句。
4. **只作展示**：选参、挑候选的程序（`t164_selection.py`、`selection.py`、`t164_replay.py` 里选参那几段）不读这张表、不调这个函数。
5. **测试**（只用构造的比赛，加在 `tests/test_t164_report.py`）：
   - 平局：赛果平、三家最大的都是平 → 都算猜中；赛果平、最大的是主胜 → 没中。
   - 并列平分：赔率主胜、客胜一样大，赛果主胜 → 赔率这一场猜中 0.5、并列场数 1；赛果平 → 0。比分玩法三项并列各一条。
   - 没有竞彩赔率的场不进表：`market` 是 null 的（真产物就是这样，现状第 6 条）一条，只报了比分、没报胜平负的一条，三行场数都少这一场；只缺 t148-v1 的场同样不进。
   - 三行场数一样；猜中、命中率和手算一样（写出手算的数）。
   - 留出、合计给区间，全新不满 300 场不给；同样的输入算两遍，区间一模一样。
   - `summarize` 别的键和加这张表以前一样（拿现成 3 条测试的输入对）；旧的 `summary`（没有这个键）`render` 照出。
   - 范围第 3 条的命令：对着临时目录跑通，出的数和 `summarize` 里那一块一样，目录里的文件一个没变；`--out` 放在产物目录里被拒。
   - 同一条命令，比赛编号对不齐：对照里多一场、预测里多一场各一例，都报那一句、`--out` 的文件夹没建出来（附二没有这一条，Codex 补）。
   - 审查窗口拿附二试过：故意改坏 8 处（并列算给第一个、并列算整场、每家各用各的场、差减反、全新也给区间、不数并列、许写进产物目录、旧产物也硬印这张表），每一处都有测试报错。Codex 换了写法的，这 8 处同样要拦得住。
   - 现成 3 条测试不许改断言。

## 不做

- 不改 `_measure`、`_comparison`、`_paired` 和 2.5 现有各张表的数。
- 不算总进球、半全场的单选命中率（所有者要的是胜平负、比分两行）。
- 不改每周成绩单（现状第 9 条）：T164 说的「换上后的大白话成绩单」不是它（T164 第 318 行）。
- 不让这张表参与选参、挑候选、过关判断。
- 不跑回放，不看、不贴最后一次回放留出那一段的成绩（T245 的规矩）。
- 赔率只在这张对照表里用，不进球队模型。

## 验收标准

1. 范围第 5 条的测试全过；`pytest -q` 全绿（以 PR 头提交的自动检查为准）；`ruff check src tests`、`ruff format --check src tests` 过。
2. DeepSeek 对照范围第 1 条逐句看数法：进表的比赛、并列平分、三行同一批、区间的开关；看「不做」每一条守住了没有（`git diff` 里选参那几个文件没有改动）。
3. 核对窗口：拿 12-06 初步回放存着的 `predictions.jsonl`、`references.jsonl`、`summary.json`（数据分支 `data/t164-preliminary-20261206`，提交 `e20d300f`，`acceptance/2026-12-06-t164-preliminary/`，先解压、对 SHA256）跑范围第 3 条的命令两遍：跑得通；每一块每个玩法三行场数一样；两遍输出逐字节一样；产物目录的文件没变。进表的场数应当是胜平负 385（留出 363、全新 22）、比分 405（留出 382、全新 23）；并列场数两家模型都是 0，赔率胜平负 1、比分 31（审查窗口数的；核对窗口照着对，对不上的照实写）。另拿其中一块手算核一个玩法：核对窗口自己写十来行脚本照范围第 1 条数一遍，和命令的输出比——不用审查窗口的脚本，也不调 PR 里的函数，才算第二双眼睛。这一步只看程序对不对：只比一样不一样，命中率的数不贴、不拿来比高低。
4. 合并以后不发回执（没有正式运行可验收）；最后一次回放的报告出来时，Claude 在那一次的验收里看这张表在不在、三行场数一样、并列场数写了（T164 第 316 行），再照 T164 第 317 行用逐场预测和对照资料重算、逐格对上。换上以后那张大白话成绩单的单选命中率两项，数取这张表「合计」一块（T164 第 318 行）。

## 以后要补

- 每周成绩单的「首选命中率」并列时取排在前面的、每行各用各的场数，和这张表的数法不一样（现状第 9 条）。其中闭眼基线胜平负三项都是三分之一（`scoreboard/score.py` 第 377 行），全并列，照 `weekly_metrics.py` 第 157 行的写法等于「每场都猜主胜」的命中率。审查窗口拿 12-25 那期成绩单对过（`scoreboard/weekly/2026-12-25.json` 和 `state/odds/2026-12.jsonl`，数据提交 `6da67482`）：闭眼基线 194 场，算猜中的正好是主胜的那 83 场；赔率最低有并列的，胜平负 183 场里 1 场、比分 194 场里 14 场，卡上这 377 个「中没中」全等于「并列取排在前面那一项」算出来的，0 个不一样。这不是 T164 那一条要的东西；记进小毛病清单，改不改另议。

## 和别的单子的关系

- T164：本单做的是它第 236–241 行。T164 第 316 行的验收照旧，在最后一次回放时看。
- T245：见「怎么交」最后一条。T245 比老跑法、新跑法的产物时，两边用同一个提交，这张表在两边一样，不影响那一项。
- T182（数据前提回执）、T243、T246、T210-4：不碰同一批文件。

## 审查窗口试过的（12-27，主干 `c4d8997a`，断网；都是它报的，Claude 没跑）

- 附一＋附二：`tests/test_t164_report.py` 9 条全过（现成 3 条的断言一个字没改，新加 6 条）；相邻的 `test_t182_report_data`、`test_t184_full_history`、`test_t150_absences` 一起 42 条过；T245 附三那条「整套回放小样」也过（完整版那条路带着这张表走完）。整套测试没跑。
- 12-06 初步回放的产物上，命令跑两遍逐字节一样，产物目录 3 个文件没变；`summarize` 别的键和主干逐项一样，多出来的那一块和命令出的一样。
- 它另写了一份不用项目代码的重数脚本（分数用精确分数、自己抽样），六格的场数、猜中、命中率、并列、差、区间全对上。成绩的数它没看、没贴，只比了一样不一样。

Claude 对过的：两段补丁按下面的 SHA-256 取到、对着主干 `c4d8997a` 的两个文件打得上；打上以后 `ruff check`、`ruff format --check` 过；补丁全文读过；上面「现状」里的行号都在主干上对过。

## 附一：参考实现（审查窗口写的；对着主干 `c4d8997a`；196 行、8,353 字节，SHA-256 `1ed7d6d464b99be8304ea8b959c9e4773dc02947430c15ff8f5731937431c2e5`）

```diff
diff --git a/src/zucai/predict/goal_pricing/t164_report.py b/src/zucai/predict/goal_pricing/t164_report.py
index a0c7e36..45ead0f 100644
--- a/src/zucai/predict/goal_pricing/t164_report.py
+++ b/src/zucai/predict/goal_pricing/t164_report.py
@@ -1,11 +1,14 @@
 """Paired T164 evidence report. Price comparisons are read separately from team output."""
 
+import argparse
 import json
 from collections import defaultdict
 from datetime import timedelta
+from math import fsum
+from pathlib import Path
 
 from zucai.predict.base import utc
-from zucai.predict.goal_pricing.evaluation import BOOTSTRAP, BUCKETS, actual_buckets
+from zucai.predict.goal_pricing.evaluation import BOOTSTRAP, BUCKETS, _paired, actual_buckets
 from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
 from zucai.predict.goal_pricing.t150_report import absence_summary, render_absences
 from zucai.predict.goal_pricing.t157_replay import MARKET_NAMES, _comparison, _measure
@@ -27,6 +30,8 @@ GROUP_NAMES = {
     "other_leagues": "无技术数据的赛事",
 }
 LABELS = {"blind": "闭眼基线", "market": "竞彩赔率"}
+PICK_POOLS = ("had", "crs")
+PICK_REFERENCES = ("t148-v1", "market")
 MARKET_FIELDS = {
     "market",
     "odds",
@@ -85,6 +90,71 @@ def _marks(row, references):
     }
 
 
+def _pick(probabilities, actual):
+    """Share one hit equally among the choices tied for the highest probability."""
+    best = max(probabilities.values())
+    tied = [choice for choice, p in probabilities.items() if p == best]
+    return (1 / len(tied) if actual in tied else 0.0), len(tied) > 1
+
+
+def _pick_marks(row, references, selected):
+    """Score a pool only where all three sources give it, so every line has the same games."""
+    sources = {
+        name: row["predictions"].get(name, {}).get("probabilities")
+        for name in (selected, "t148-v1")
+    }
+    sources["market"] = references.get("market")
+    return {
+        pool: {name: _pick(p[pool], actual) for name, p in sources.items()}
+        for pool, actual in actual_buckets(row).items()
+        if pool in PICK_POOLS and all(p and p.get(pool) for p in sources.values())
+    }
+
+
+def _pick_table(games, selected, *, intervals):
+    n = len(games)
+    sources = {}
+    for name in (selected, *PICK_REFERENCES):
+        hits = fsum(marks[name][0] for _, marks in games)
+        sources[name] = dict(
+            hits=hits,
+            accuracy=hits / n if n else None,
+            ties=sum(marks[name][1] for _, marks in games),
+        )
+    differences = {
+        name: _paired(
+            [(week, {"model": marks[selected], "reference": marks[name]}) for week, marks in games],
+            "reference",
+            intervals=intervals,
+        )
+        for name in PICK_REFERENCES
+    }
+    return dict(n=n, sources=sources, differences=differences)
+
+
+def _single_pick(rows, selected):
+    """Display only: how often the most probable choice came true, on one set of games."""
+    sizes = dict.fromkeys(BLOCK_NAMES, 0)
+    games = {name: {pool: [] for pool in PICK_POOLS} for name in BLOCK_NAMES}
+    for row, references in rows:
+        kickoff = utc(row["kickoff_utc"])
+        week = kickoff.date() - timedelta(days=kickoff.date().weekday())
+        marks = _pick_marks(row, references, selected)
+        for name in ("holdout" if kickoff < utc(FRESH_START) else "fresh", "combined"):
+            sizes[name] += 1
+            for pool, scores in marks.items():
+                games[name][pool].append((week, scores))
+    return {
+        name: {
+            pool: _pick_table(
+                items, selected, intervals=name != "fresh" or sizes[name] >= MIN_FRESH
+            )
+            for pool, items in pools.items()
+        }
+        for name, pools in games.items()
+    }
+
+
 def _table(rows, selected, references, intervals):
     return {
         pool: {
@@ -159,6 +229,10 @@ def summarize(predictions, references, *, primary):
         by_league={
             name: _block(rows, primary, intervals=False) for name, rows in sorted(leagues.items())
         },
+        single_pick=_single_pick(
+            ((row, comparison_rows[key]["comparisons"]) for key, row in model_rows.items()),
+            primary,
+        ),
     )
     if coverage := _roster_coverage(model_rows.values(), primary):
         report["roster_coverage"] = coverage
@@ -185,6 +259,39 @@ def _paired_rows(section, left, lines):
             )
 
 
+def _pick_lines(report, selected):
+    lines = [
+        "",
+        "## 每场只猜一个，猜中几成（只作展示，不参与选参）",
+        "",
+        "每场取概率最高的一项，平局照算；几项并列最高时，这一场按并列的项数平分。",
+        "三家用同一批比赛（三家都有这一玩法概率的）。最后两列是新模型减这一家、单位是百分点，正数表示新模型猜中得多。",
+        "",
+        "| 范围 | 玩法 | 来源 | 场数 | 猜中 | 命中率 | 并列场数 | 新模型减它 | 95% 区间 |",
+        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
+    ]
+    for block, pools in report.items():
+        for pool, result in pools.items():
+            for name, row in result["sources"].items():
+                pair = result["differences"].get(name, {})
+                gap, interval = pair.get("difference"), pair.get("interval")
+                cells = (
+                    BLOCK_NAMES[block],
+                    MARKET_NAMES[pool],
+                    f"新模型 {selected}" if name == selected else LABELS.get(name, name),
+                    f"{result['n']:,}",
+                    f"{row['hits']:.2f}",
+                    "—" if row["accuracy"] is None else f"{row['accuracy']:.1%}",
+                    str(row["ties"]),
+                    "—" if gap is None else f"{gap * 100:+.1f}",
+                    "—"
+                    if interval is None
+                    else "[{:+.1f}, {:+.1f}]".format(*(100 * edge for edge in interval)),
+                )
+                lines.append("| " + " | ".join(cells) + " |")
+    return lines
+
+
 def _cell(value):
     return str(value).replace("|", r"\|").replace("\r", " ").replace("\n", " ")
 
@@ -367,6 +474,8 @@ def render(summary, manifest):
         _paired_rows(section["secondary"], secondary, lines)
         _paired_rows(section["parameter_only"], "t164-base", lines)
         _paired_rows(section["ablation"], primary, lines)
+    if "single_pick" in summary:
+        lines.extend(_pick_lines(summary["single_pick"], primary))
     lines.extend(
         (
             "",
@@ -415,3 +524,34 @@ def render(summary, manifest):
         lines.append(f"- `{name}` 的 SHA256 为 `{digest}`。")
     lines.append("")
     return "\n".join(lines)
+
+
+def _finished_run(folder):
+    """Read a finished run line by line. None of its files change."""
+    with (folder / "references.jsonl").open(encoding="utf-8") as stream:
+        references = {row["match_id"]: row["comparisons"] for row in map(json.loads, stream)}
+    with (folder / "predictions.jsonl").open(encoding="utf-8") as stream:
+        for row in map(json.loads, stream):
+            yield row, references.pop(row["match_id"])
+    if references:
+        raise ValueError("球队回放与独立对照没有按相同比赛编号对齐")
+
+
+def main(argv=None):
+    parser = argparse.ArgumentParser(description="Single-pick table of a finished T164 replay")
+    parser.add_argument("folder", type=Path)
+    parser.add_argument("--out", type=Path, required=True)
+    args = parser.parse_args(argv)
+    if args.folder.resolve() in (args.out.resolve(), *args.out.resolve().parents):
+        parser.error("--out 不能放在产物目录里")
+    selected = json.loads((args.folder / "summary.json").read_bytes())["selected"]
+    report = _single_pick(_finished_run(args.folder), selected)
+    args.out.mkdir(parents=True)
+    text = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
+    (args.out / "single_pick.json").write_text(text + "\n", encoding="utf-8", newline="\n")
+    table = "\n".join(_pick_lines(report, selected)).strip() + "\n"
+    (args.out / "single_pick.md").write_text(table, encoding="utf-8", newline="\n")
+
+
+if __name__ == "__main__":
+    main()
```

## 附二：参考测试（审查窗口写的；168 行、7,280 字节，SHA-256 `02461ab215825c5138fcb7cc5b5cf063246723e7815d7ae3b35a7535dca04388`）

```diff
diff --git a/tests/test_t164_report.py b/tests/test_t164_report.py
index ebf8b76..aa6b7bc 100644
--- a/tests/test_t164_report.py
+++ b/tests/test_t164_report.py
@@ -1,9 +1,11 @@
+import json
 from pathlib import Path
 
 import pytest
 
+from zucai.predict.goal_pricing.evaluation import BUCKETS
 from zucai.predict.goal_pricing.replay import _json
-from zucai.predict.goal_pricing.t164_report import summarize
+from zucai.predict.goal_pricing.t164_report import main, render, summarize
 
 
 def _row(key, day, *, with_lineup=False):
@@ -81,3 +83,150 @@ def test_market_fields_in_nested_model_receipt_are_rejected(tmp_path):
     _write(references, [{"match_id": "candidate", "comparisons": {}}])
     with pytest.raises(ValueError, match="市场字段"):
         summarize(models, references, primary="t164-a")
+
+
+NOV, DEC = "2026-11-{:02}T12:00:00+00:00", "2026-12-{:02}T12:00:00+00:00"
+MANIFEST = dict(
+    status="初步",
+    data_background=dict(coverage_text="缺口", delay_text="晚登记"),
+    selection_sha256="0" * 64,
+    data_commit="1" * 40,
+    database_sha256="2" * 64,
+    elapsed_seconds=1.0,
+)
+
+
+def _had(*values):
+    return {"had": dict(zip("hda", values, strict=True))}
+
+
+def _crs(*best):
+    choices = BUCKETS["crs"]
+    rest = (1 - 0.2 * len(best)) / (len(choices) - len(best))
+    return {"crs": {choice: 0.2 if choice in best else rest for choice in choices}}
+
+
+def _pick_run(folder, games):
+    """Each game: day, score, new model, t148-v1, market (None where a source has nothing)."""
+    folder.mkdir()
+    models, references = [], []
+    for number, (day, (home, away), new, old, market) in enumerate(games):
+        row = _row(f"apif:{number}", day)
+        row["actual"] = {"home_goals": home, "away_goals": away}
+        row["predictions"] = {
+            name: {"probabilities": value}
+            for name, value in {"t164-a": new, "t148-v1": old}.items()
+            if value is not None
+        }
+        models.append(row)
+        references.append({"match_id": row["match_id"], "comparisons": {"market": market}})
+    _write(folder / "predictions.jsonl", models)
+    _write(folder / "references.jsonl", references)
+    return folder / "predictions.jsonl", folder / "references.jsonl"
+
+
+def _picks(folder, games):
+    return summarize(*_pick_run(folder, games), primary="t164-a")["single_pick"]
+
+
+def test_single_pick_counts_draws_and_shares_ties(tmp_path):
+    draw, home, both = _had(0.3, 0.4, 0.3), _had(0.5, 0.3, 0.2), _had(0.4, 0.2, 0.4)
+    table = _picks(
+        tmp_path / "run",
+        [
+            (NOV.format(3), (1, 1), draw, home, both),  # 1, 0, 0 of a match
+            (NOV.format(4), (2, 0), home, draw, both),  # 1, 0, 1/2
+            (NOV.format(11), (0, 1), home, both, draw),  # 0, 1/2, 0
+        ],
+    )["holdout"]["had"]
+    assert table["n"] == 3
+    assert {k: (v["hits"], v["ties"]) for k, v in table["sources"].items()} == {
+        "t164-a": (2, 0),
+        "t148-v1": (0.5, 1),
+        "market": (0.5, 2),
+    }
+    assert table["sources"]["t164-a"]["accuracy"] == pytest.approx(2 / 3)
+    for pair in table["differences"].values():
+        assert pair["difference"] == pytest.approx(1.5 / 3)
+        assert pair["n"] == 3 and pair["blocks"] == 2
+
+
+def test_single_pick_scores_share_three_way_ties_and_other_scores(tmp_path):
+    three, other = _crs("1:0", "1:1", "0:1"), _crs("胜其他")
+    table = _picks(
+        tmp_path / "run",
+        [
+            (NOV.format(3), (1, 0), _crs("1:0"), three, three),
+            (NOV.format(4), (7, 0), other, three, other),
+        ],
+    )["combined"]["crs"]
+    assert table["sources"]["t164-a"]["hits"] == 2
+    assert table["sources"]["t148-v1"]["hits"] == pytest.approx(1 / 3)
+    assert table["sources"]["market"]["hits"] == pytest.approx(4 / 3)
+    assert [row["ties"] for row in table["sources"].values()] == [0, 2, 1]
+
+
+def test_single_pick_lines_use_the_same_games(tmp_path):
+    a, both = _had(0.5, 0.3, 0.2), {**_had(0.5, 0.3, 0.2), **_crs("1:0")}
+    table = _picks(
+        tmp_path / "run",
+        [
+            (NOV.format(3), (1, 0), both, both, both),
+            (NOV.format(4), (1, 0), both, both, None),  # no quote
+            (NOV.format(5), (1, 0), both, None, both),  # no t148-v1
+            (NOV.format(6), (1, 0), both, both, _crs("1:0")),  # only the score pool is quoted
+            (NOV.format(7), (1, 0), both, a, both),
+        ],
+    )
+    assert (table["holdout"]["had"]["n"], table["holdout"]["crs"]["n"]) == (2, 2)
+    for pool, matches in (("had", 2), ("crs", 2)):
+        sources = table["combined"][pool]["sources"].values()
+        assert [row["hits"] for row in sources] == [matches] * 3
+    empty = table["fresh"]["had"]
+    assert empty["n"] == 0
+    assert all(row == dict(hits=0, accuracy=None, ties=0) for row in empty["sources"].values())
+    assert all(pair["difference"] is None for pair in empty["differences"].values())
+
+
+def test_single_pick_intervals_follow_the_block_and_repeat(tmp_path):
+    home, away = _had(0.6, 0.2, 0.2), _had(0.2, 0.2, 0.6)
+    games = [
+        (day.format(n), (1, 0) if n % 3 else (0, 1), home, away, away)
+        for day, days in ((NOV, range(2, 30)), (DEC, range(5, 20)))
+        for n in days
+    ]
+    first = _picks(tmp_path / "one", games)
+    assert first == _picks(tmp_path / "two", games)
+    for name in ("holdout", "combined"):
+        pair = first[name]["had"]["differences"]["market"]
+        low, high = pair["interval"]
+        assert 0 < low <= pair["difference"] <= high
+    fresh = first["fresh"]["had"]["differences"]["market"]
+    assert fresh["difference"] > 0 and fresh["interval"] is None
+
+
+def test_single_pick_is_shown_apart_and_old_summaries_still_print(tmp_path):
+    home = _had(0.5, 0.3, 0.2)
+    games = [(NOV.format(n), (1, 0), home, _had(0.2, 0.3, 0.5), home) for n in (3, 10)]
+    summary = summarize(*_pick_run(tmp_path / "run", games), primary="t164-a")
+    text = render(summary, MANIFEST)
+    start, stop = text.index("\n## 每场只猜一个"), text.index("\n## 分组")
+    assert "| 留出 | 胜平负 | t148-v1 | 2 | 0.00 | 0.0% | 0 | +100.0 | [+100.0, +100.0] |" in text
+    del summary["single_pick"]
+    assert render(summary, MANIFEST) == text[:start] + text[stop:]
+
+
+def test_single_pick_command_leaves_the_finished_run_alone(tmp_path):
+    home = _had(0.5, 0.3, 0.2)
+    games = [(NOV.format(n), (1, 0), home, home, home) for n in (3, 10)]
+    summary = summarize(*_pick_run(tmp_path / "run", games), primary="t164-a")
+    (tmp_path / "run/summary.json").write_text(json.dumps(dict(selected="t164-a")))
+    before = {path.name: path.read_bytes() for path in (tmp_path / "run").iterdir()}
+    main([str(tmp_path / "run"), "--out", str(tmp_path / "table")])
+    assert json.loads((tmp_path / "table/single_pick.json").read_bytes()) == summary["single_pick"]
+    assert "| 合计 | 胜平负 | 竞彩赔率 | 2 |" in (tmp_path / "table/single_pick.md").read_text(
+        "utf-8"
+    )
+    with pytest.raises(SystemExit):
+        main([str(tmp_path / "run"), "--out", str(tmp_path / "run/table")])
+    assert {path.name: path.read_bytes() for path in (tmp_path / "run").iterdir()} == before
```
