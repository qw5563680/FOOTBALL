# T249 换正式模型那天：开球前报过的比赛，清单和日报照样认

来源：小毛病清单 C65。所有者 2026-12-25 晚（语音）：「要上线先修。必须上线前修。」
原因、参考改法、测试和改前改后的数，是审查窗口 12-27 在存着的清单和日报上试出来的（数据提交 `91f41a813fd28724884f39719fd397bdc300a861`）。
Claude 对着主干 `c4d8997a` 把下面写到的每一处程序读过；2026-12-29 又对着主干 `01827be8` 把行号重对了一遍，三份参考补丁都贴得上，`ruff` 两样不报错，附二、附三的 27 条测试在它上面全过。

## 所有者定过的一件

T151 范围第 2 条定过：「新模型写『未生成』的比赛照实写原因，不出现旧模型的数」，来自所有者的原话「我只要一个模型，不要两个模型」。
本单在这上面开一处小口：**换模型那一刻已经开球的竞彩比赛**，清单和日报写开球前真发出去的那一份，并写明是哪个模型发的。还没开球的照旧只认新模型。

所有者 2026-12-29 定了（足球项目频道带来，服务器抄件）：

- 00:51:01（语音）：「那你不是应该用旧用新模型的把旧模型的给覆盖掉才是对的吗？可以啊，就按这个走呗。」
- 03:27:21（打字）：「新的盖掉旧的，就这么定」。频道 03:25 给看的全文是：「换新模型那天，还没开踢的比赛，新模型重新算，盖掉旧的；已经开踢的改不了，日报里照旧写着，注明是旧模型报的。……就这么定，行吗？」

前半句（没开踢的由新模型重报、盖掉旧的）现在的程序就是这样做的：每一班都把没开球的比赛重报一遍，日报只写本班正式模型的，记分认开球前最后发出去的那一份。后半句（已经开踢的照旧写着、注明）就是本单要修的。
**定的是做法。开工照旧另外问。**

## 大白话

- 每一班出预测都写一份「覆盖清单」：该报的比赛报了没有。日报的「预测覆盖明细」和「竞彩销售日」两张表跟着它和各班的预测写。
- 毛病：换正式模型的那一班（新模型这一班算不出来、由旧模型顶班的也算），程序只认「和这一班同一个模型」报过的。上一个模型开球前明明报过的比赛，这时候已经开球、这一班的模型没法再报，就被写成「没报」。
- 真出过一回：12-05 换上进球定价那天，存着的清单里 3 行（两场比赛）。那天最后一版日报写着「切尔西 VS 利物浦……未预测：原因未查明」，同一份日报往下翻，旧模型那一栏里明明有这场的 32.52% / 25.71% / 41.76%。
- 新模型换上那天会再来一回。审查窗口数的：周六晚上那种班次，23 场里最多有 15 场是靠前面几班报的；不修的话，那天的日报会有十几场写「未预测」。
- 预测本身、记分都没错，错的是清单和日报的写法。

## 怎么交

- 分支 `codex/T249-started-before-switch`，从当时最新的主干开；一个 PR，标题 `【AI交接】T249: 换正式模型那天，开球前报过的比赛照样认`。
- 两处各一个提交：第 1 处（清单和日报认开球前发出去的那一份）、第 2 处（比较正式模型时不看「上一任」）。**两处要在同一个 PR 里一起装，不拆开**（原因见第 2 处）。
- 改的文件（照参考补丁）：第 1 处 `src/zucai/forecast_coverage.py`、`digest_context.py`、`daily_digest.py`、`digest_display.py`、`digest_coverage.py`、`digest_views.py`、`docs/ARCHITECTURE.md`，新测试 `tests/test_started_before_switch.py`；第 2 处 `src/zucai/formal_model.py`、`forecast_archive.py`，新测试 `tests/test_standby_is_no_switch.py`。
- 文末三份是参考改法和参考测试，可以照搬，也可以另写；验收照本单。
- 不改工作流文件，DeepSeek 能合。合并后派一班 `daily` 确认（改到每天出预测那条路：清单在出预测那一步写，日报在出日报那一步写）。
- 能整个退：清单行只多一个键 `formal_by`，老程序读清单不查多出来的键（主干 `forecast_coverage.py` 第 693–713 行；审查窗口拿主干读过一份带这个键的）。
- **要在新模型换上以前装好、确认完。**
- 换上那天（写给 T164 最后一步）：换的那一班尽量排在当天头一场开球以前，这样已经开踢的一场都没有；万一新模型那一班算不出来，现在的模型先顶上、日报写明，下一班再盖掉。

## 现状（主干 `01827be8`）

1. `forecast_coverage.py` `build_coverage` 第 580–582 行：以前各班报过的行，只有 `frozen_formal_model(row) == formal`（和本班同一个正式模型）才进候选。别的模型报过的直接丢掉。
2. `daily_digest.py` 第 931–938 行：换过模型、或者有进球定价的批次时，`current_batches` 只留正式模型和本班一样的；第 1160 行传给竞彩销售日那张表的 `current_latest` 只从这些批次来。
3. `forecast_coverage.py` `latest_coverage` 第 849–880 行：日报读清单时把「开球前已发布」再核一遍；第 858 行要求进球定价的行出自本班模型的运行（`path in formal_paths`）。
4. `docs/ARCHITECTURE.md` 第 2283 行写的就是「同一正式模型曾发布的有效赛前预测可以消除这一行缺口」。
5. 存着的清单里中的 3 行（审查窗口照今天的规矩把 192 份清单、6,796 行重算了一遍，和存着的 0 行不同；照新规矩重算正好这 3 行变。数是它的；数据提交 `91f41a81` 上一共 292 班，后面 192 班才有清单）：

| 班（北京时间） | 比赛 | 存着的写法 | 改后 |
| --- | --- | --- | --- |
| 47511429046（12-05 19:33，旧模型顶班） | 日乙 札幌冈萨–新潟天鹅 `jc:2043249` | 该赛事尚未配置模型或模型池 | 44.18 / 26.23 / 29.59，进球定价 t148-v1，12-05 07:18 冻结、07:19:53 发布 |
| 47512992994（同日，旧模型顶班） | 同上 | 同上 | 同上 |
| 47522188288（12-05 21:28，换回来） | 英超 切尔西–利物浦 `jc:2043252` | 预测截点时已开赛 | 32.52 / 25.71 / 41.76，旧模型，12-05 20:24 冻结、20:25:21 发布（20:30 开球） |

6. 日报上的样子（Claude 读的；数据分支提交 `d46942357e4ea3f88d95d840ffcf2d38e256d8ad` 上的 `daily/2026-12-05/47522188288-1.md`）：第 49 行（预测覆盖明细）「周六005……切尔西 VS 利物浦 | 未生成 | — | 预测截点时已开赛」；第 93 行「应有 23 场、已预测 22 场、缺 1 场。」；第 102 行（竞彩销售日）「未预测：原因未查明（无同期跳过或冻结原因记录）」；第 411 行（旧模型那一栏）同一场 32.52% / 25.71% / 41.76%。
7. 记分不受影响（审查窗口读的）：记分读冻结的预测文件，不读这份清单。

## 范围

### 第 1 处：清单和日报认开球前发出去的那一份

规矩（清单和日报同一条）：

1. 只管竞彩（清单的 `jc`、`jc_previous`，日报的「预测覆盖明细」里竞彩那些行和「竞彩销售日」表）。14 场不动。
2. 只有「写清单那一刻这场已经开球、本班模型又没有有效的赛前预测」才用别的模型发的那一份。还没开球的照旧只认本班模型：等它报，或者照实写它不报的原因。
3. 那一份要过现在认正式预测的全部条件（`_formal`，第 146–167 行）：赛前模式、状态是已预测、行里的模型名和版本就是它自己那一班的正式模型、球队和联赛对得上、有发布时间而且在开球以前。回放、试跑、后台附件、没发布的、开球以后才发布的，都不算。
4. 有几份时取最后发出去的那一份。
5. 本班模型在那一份以后、开球以前另有赛前记录的（比如写了不报的原因），以本班模型的为准，不用旧的那一份。
6. 用了的要写明是谁发的：清单行加 `formal_by`（`formal_model`、`formal_model_version`，有上一任时带 `previous_model_version`）；日报两张表在状态后面加一句「；开球前由进球定价 t148-v1 发布」，旧模型（没有版本号）写「；开球前由旧模型发布」。
7. 日报读清单再核证据那一步（第 849–880 行）认带 `formal_by` 的行；证据不够、退回去另找的时候把 `formal_by` 拿掉。
8. 存着的旧清单、旧日报不重写；没有 `formal_by` 的清单照旧读。
9. `docs/ARCHITECTURE.md` 第 2284 行后面补上这条规矩。

### 第 2 处：比较正式模型时不看「上一任」（同类，必须和第 1 处一起装）

现状（主干 `01827be8`）

- `formal_model.py` 第 18–24 行 `FormalModel` 比较时连 `previous_version`（上一任）一起比。T164 第 213 行定了新模型换上时指针里要写上一任。换上以后，下面三种都会被当成「不是同一个模型」：
  - **旧模型（dixon-coles）顶班**：这一班的记录里带上一任，它自己报的行里不带（第 147–154 行 `formal_row_context` 对旧模型只写顶班原因）。连着顶两班时，上一班报过、这时已经开球的，写成「未生成」。
  - **上一任 t148-v1 顶班**：它换上之前当正式模型时报的行不带上一任，也认不出。
  - **只是在指针里加上或者拿掉上一任、版本没变**：日报重新挂 7 天「X 月 X 日起，日报里的预测来自新模型」，前面各班报过的全不算。
- 现在指针里没有上一任，所以还没发生过；新模型换上以后，头一回顶班就会碰到。
- 审查窗口 12-27 拿 `build_coverage` 试的（一场一小时前开球、开球前报过；数是它的）：

  | | 主干 | 只装第 1 处 | 两处都装 |
  | --- | --- | --- | --- |
  | 旧模型顶班，上一班也是旧模型顶班报的 | 未生成 | 算报了，但误写「开球前由旧模型发布」 | 算报了，不带那句 |
  | t148-v1 顶班，换上之前 t148-v1 自己报的 | 未生成 | 算报了，但误写「开球前由进球定价 t148-v1 发布」 | 算报了，不带那句 |

  所以两处要一起装：只装第 1 处，自己报的会被写成别人报的。

要改成

- `previous_version` 不参加比较。存档核对那一处（`forecast_archive.py` 第 392 行）照旧连上一任一起比，一点不放松（改成比 `.fields()`）。
- 用这个比较的地方一共八处。下面是审查窗口的结论（第 581、124 行它试过，别的是读程序）；Codex 在 PR 上逐处确认，和这里不一样的写明：
  - `forecast_coverage.py` 第 581、807 行：同上表，改后都认。第 812 行：只管进球定价，t148-v1 顶班时认得出换上之前自己那些班。第 774 行：比的是两边班的记录，旧模型连着顶两班本来就认；t148-v1 顶班会把换上之前的清单也算进候选，但取的是最新那一份，结果不变。
  - `daily_digest.py` 第 936 行、`sfc_digest.py` 第 359 行：比的是批次自己的记录（带上一任），旧模型连着顶两班本来就认；t148-v1 顶班改后认得出换上之前自己的。
  - `digest_context.py` 第 124 行：顶班的批次前半句就跳过，没差别；只有指针加上、拿掉上一任时有差别。
  - `forecast_archive.py` 第 392 行：照旧连上一任一起比。

## 不做

- 还没开球的比赛，不拿旧模型的数顶上（T151 那一条照旧）。
- 14 场、复盘、缺阵一览、记分、每周成绩单不动。
- 不改指针文件怎么读、不改顶班的先后、不改预测文件。
- 存着的旧清单、旧日报不重写。
- 顶班那一班自己发过更新的数、而本班模型早先也有一份的，仍写本班模型自己那一份（见「以后要补」）。
- T235 修过的那一处（清单 C48）不动。

## 验收标准

这张单不动新模型读的数据，体检的数不用带。

甲、离线（Codex 贴在 PR 上）

1. 两份新测试全过（参考测试：`tests/test_started_before_switch.py` 23 条、`tests/test_standby_is_no_switch.py` 4 条）。把第 1 处那份测试里两个新函数的 import 和直接测它们的两条去掉，拿到没改的主干上跑：应当是 9 条不过、12 条过（不过的是要修的；过的是「不该算的照旧不算」）。结果贴出来。
2. 六种「不该算」各有一条测试：回放模式、没有发布时间、开球以后才发布、球队对不上、状态不是已预测、行里的版本不是它那一班的正式模型。
3. 「还没开球的照旧只认本班模型」「本班模型后来另写过原因的以它为准」「跨过零点那一班开球的不算缺口」各有一条。
4. 有一条从头走到尾：旧模型出预测 → 换模型 → 出日报，日报两张表里已开球那场有数、带「开球前由……发布」，没开球那场没有这句，「应有 2 场、已预测 2 场、缺 0 场」。
5. 第 2 处的测试四条：只加上、只拿掉上一任不算换模型；上一任顶班认得出换上之前自己报的；旧模型顶班认得出上一班顶班时报的；存档核对那一处照旧分得出来。拿到没改的主干上跑：应当 3 条不过、1 条过。
6. 整套测试全过，`ruff check src tests`、`ruff format --check src tests` 不报错。

乙、拿存着的清单和日报重算（核对窗口，合并前；脚本在脚本分支 `trial-scripts/T249/c65_recount.py`，审查窗口写的，`lists`、`reports`、`one` 三种用法，主干和 PR 各跑一遍再比）

1. 用当时最新的数据分支，把存着的每一份清单用程序自己的函数重算：没改的主干重算出来和存着的 0 行不同；本 PR 重算只有上面表里那 3 行变，变成表里写的数，别的一行不变。当时一共多少份、多少行照实写。
2. 日报的竞彩销售日那一段，每一班重生成一遍：没改的主干和当时发的一字不差；本 PR 只有那 3 班的这一段变。12-05 最后一版变成「应有 23 场、已预测 23 场、缺 0 场」，周六005 那一行有数、带「开球前由旧模型发布」。
3. 按现在的指向（进球定价 t148-v1，没有上一任）在副本上跑一班：清单、日报、预测文件和没改的主干逐字节一样。
4. 拿没改的主干读一份带 `formal_by` 的清单、出一份日报：读得过、不报错（「能整个退」）。

丙、合并后（Claude）

1. 确认运行那一班：预测照出，正式模型和参数指纹和上一班一样，日报两张表的写法和上一班一样（现在没有换模型，不该有「开球前由……发布」）。
2. 新模型换上那天再看一回：那一班已经开球的竞彩比赛，两张表里有数、带「开球前由进球定价 t148-v1 发布」，竞彩销售日「缺 0 场」（真缺的另算）。这一条要等到换上那天，回执分两次发。

## 以后要补（为赶进度先放下的）

- 顶班那一班自己发过更新的数、本班模型早先也有一份的，日报仍写本班模型那一份。例（审查窗口的数）：12-05 桑坦德–拉科，日报写 43.33%，最后发出去的是顶班的 46.91%。照「只认正式模型」不算错，但和「最后发出去的」不是一回事。上线前定要不要改。
- 14 场没动：现在停售在头一场开球以前，碰不上；规则变了要回头看。
- 12-05 那 3 行在存着的旧清单、旧日报里还是老样子，不回头改。
- **换模型那一班的一个边角**（审查窗口 12-29 看 #586 时造得出来）：新模型的数已经算好、还没发出去，这时有一场开了球。新模型那一行算发晚了，不算数；旧模型那一行，因为新模型已经有过赛前记录，也不拿来用，日报就写「未生成」。不改程序，**换的那天挑前后一小时没有竞彩比赛开球的时候换**。
- 两处程序是对的、但没有测试守着，谁再动 `forecast_coverage.py` 谁顺手补上：这一班的批次里没有这一场、而它还没开球；证据文件是别的模型的。

## 和别的单子的关系

- T151：本单是它范围第 2 条的一处例外（所有者 2026-12-29 定的，见最前面）。T164 第 213–216 行（上一任、顶班先后、指针没变时逐字节相同）不动；第 2 处修的是第 213、214 行装上以后才碰得到的。
- T235（#537，已合并）改过 `forecast_coverage.py` 别处（清单 C48），不冲突。
- `daily_digest.py`：T225-1、T218-2 各加一行，T237-4 那两处调用不动；同一个文件不同段，后交审的先把主干并进来。
- 开着的 PR：Claude 12-29 把三份参考补丁叠在主干 `01827be8` 上，和开着的 #562 到 #566、#572、#573、#575、#577 到 #580、#582 各试合一遍，都不撞（没执行）。#388（草稿）和主干本来就有 6 个文件冲突，都不是本单的文件；它也改 `digest_views.py`、`forecast_archive.py`、`formal_model.py`，不同段。审查窗口另试过和 T243 的参考补丁叠着也干净（它的话）。
- `docs/ARCHITECTURE.md` 好几张 PR 都改，照旧后交审的并主干。

## 附

三份都是审查窗口 12-27 写的，基于主干 `c4d8997a`。它的数：整套（主干 ＋ T246 的修法 ＋ 这三份）9,297 过、0 不过、1 跳过；`ruff` 两样过；第 1 处故意改坏 16 处、第 2 处改坏 3 处，都被新测试抓到；附三的测试后来由 1 条换成 4 条（和五个相关的测试文件一起 56 过），整套那一次是换之前跑的，程序没变，没重跑；没在整库上跑整条链，没联网。
Claude 取出来对过指纹，叠到主干副本上都装得上、没有偏移，`ruff` 两样不报错，通读过，没跑。

### 附一：第 1 处的程序和文档（参考改法）

7 个文件，加 92 行、删 9 行。补丁原文 242 行、10,194 字节，SHA-256 `8a1beacff4b8f39e872c28208ad03dda04ca6bbc982bad88a585d67f54e4d81a`。

```diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 492a8bb..bf534b4 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -2230,6 +2230,9 @@ T190 对前一销售日列出、北京跨日后在截点仍未开球且本班没
 在 `coverage.json` 的 `jc_previous` 按原销售日保留明细，计入 `gaps`，不增加今、明两张竞彩表的行数。
 如果比赛在截点之后、写清单时或之前开球，同一正式模型曾发布的有效赛前预测可以消除这一行缺口。
 写清单时尚未开球的前一销售日比赛仍只看本班。发布前、提交前重写清单时按各次写入时间判断。
+换过正式模型（包括顶班）以后，写清单时已经开球、本班模型又没有有效赛前预测的竞彩场次，用开球前最后发出去的那一份，
+行里的 `formal_by` 写明是哪个模型发的，日报的覆盖表和竞彩销售日表在状态后面写「开球前由……发布」。
+本班模型在那以后、开球以前另写过排除原因的，仍写那个原因。还没开球的比赛只认本班模型。
 没有这些缺口的旧文件仍可直接读取。未入库的暂停行以同一套只读身份查询区分缺球队与入库异常。
 
 T94 在每个预测 run 的第一天目录独立冻结 `coverage.json`。文件随 `forecast_manifest.json`
diff --git a/src/zucai/daily_digest.py b/src/zucai/daily_digest.py
index 46d90c5..7afc500 100644
--- a/src/zucai/daily_digest.py
+++ b/src/zucai/daily_digest.py
@@ -18,6 +18,7 @@ from zucai.digest_context import (
     archived_matches,
     archived_sfc_issues,
     audit_rows,
+    earlier_model_rows,
     formal_report_context,
     frozen_exclusions,
     frozen_rows,
@@ -1155,7 +1156,7 @@ def generate(
         *jc_sales_day_section(
             sales_catalog,
             skipped,
-            current_latest,
+            current_latest | earlier_model_rows(latest, current_latest, exclusions, formal_batch),
             exclusions,
             today,
             window=window,
diff --git a/src/zucai/digest_context.py b/src/zucai/digest_context.py
index 02661df..7c81ba2 100644
--- a/src/zucai/digest_context.py
+++ b/src/zucai/digest_context.py
@@ -107,6 +107,22 @@ def frozen_rows(batches, matches, now, *, forecast_hashes=None, publications=Non
     return latest, observations
 
 
+def earlier_model_rows(latest, current, exclusions, batch):
+    """Matches under way before this model's batch keep the last word sent out for them."""
+    if not batch:
+        return {}
+    frozen = instant(batch["generated_utc"])
+    return {
+        key: dict(row, formal_by=frozen_formal_model(row).fields())
+        for key, row in latest.items()
+        if key not in current
+        and instant(row["kickoff_utc"]) <= frozen
+        and not (
+            key in exclusions and instant(row["as_of_utc"]) < instant(exclusions[key]["as_of_utc"])
+        )
+    }
+
+
 def formal_report_context(batches, publications, now):
     """Determine switches from published prematch freezes visible to this edition."""
     visible = []
diff --git a/src/zucai/digest_coverage.py b/src/zucai/digest_coverage.py
index 10ee2a8..e9dae55 100644
--- a/src/zucai/digest_coverage.py
+++ b/src/zucai/digest_coverage.py
@@ -1,6 +1,14 @@
 """Display the frozen forecast coverage list outside all selection tables."""
 
-from zucai.digest_display import BEIJING, _instant, _link, _match, _number, _text
+from zucai.digest_display import (
+    BEIJING,
+    _formal_by,
+    _instant,
+    _link,
+    _match,
+    _number,
+    _text,
+)
 from zucai.forecast_coverage import coverage_summary
 
 
@@ -67,7 +75,7 @@ def sections(coverage, repository, *, formal_only=False):
                 )
                 status, formal, probabilities, gap = "正式预测", "—", "—", "—"
                 if row["formal"]:
-                    status = _text(row.get("p2_label") or status)
+                    status = _text(row.get("p2_label") or status) + _formal_by(row)
                     if row.get("jc_sale_status") == "not_yet_on_sale":
                         status += "；竞彩未开售"
                     formal = _ordered_probabilities(row.get("formal_probabilities"))
diff --git a/src/zucai/digest_display.py b/src/zucai/digest_display.py
index 559e295..7bbcb74 100644
--- a/src/zucai/digest_display.py
+++ b/src/zucai/digest_display.py
@@ -33,6 +33,15 @@ def _number(value, places=4, *, percent=False):
     return f"{value * 100 if percent else value:.{places}f}" + ("%" if percent else "")
 
 
+def _formal_by(row):
+    """Name the model that sent out a started match, when it is not this batch's own."""
+    by = row.get("formal_by")
+    if not by:
+        return ""
+    version = by["formal_model_version"]
+    return f"；开球前由{f'进球定价 {_text(version)} ' if version else '旧模型'}发布"
+
+
 def _probabilities(row):
     values = row.get("model_probabilities") or {}
     return " / ".join(_number(values.get(key), 2, percent=True) for key in "hda")
diff --git a/src/zucai/digest_views.py b/src/zucai/digest_views.py
index bd77870..e8be5b1 100644
--- a/src/zucai/digest_views.py
+++ b/src/zucai/digest_views.py
@@ -15,7 +15,16 @@ from zucai.digest_context import (
     settled_since,
     week_start,
 )
-from zucai.digest_display import BEIJING, _instant, _link, _match, _number, _probabilities, _text
+from zucai.digest_display import (
+    BEIJING,
+    _formal_by,
+    _instant,
+    _link,
+    _match,
+    _number,
+    _probabilities,
+    _text,
+)
 from zucai.digest_odds import batch_odds_lines, collection_lines, odds_time, same_collection_attempt
 from zucai.formal_model import DIXON_COLES, GOAL_PRICING, frozen_formal_model
 from zucai.market_blend import MODEL_NAME as BLEND_MODEL_NAME
@@ -249,6 +258,7 @@ def jc_sales_day_section(
             timestamp = prediction["generated_utc"]
             probability, generated = _probabilities(prediction), _local(timestamp)
             status = "可用" if prediction.get("p2_ready") is True else "实验"
+            status += _formal_by(prediction)
             if note := prior_label(prediction):
                 status += f"；{_text(note)}"
             upset = upset_cell(prediction)
diff --git a/src/zucai/forecast_coverage.py b/src/zucai/forecast_coverage.py
index ce814c9..3abb1d4 100644
--- a/src/zucai/forecast_coverage.py
+++ b/src/zucai/forecast_coverage.py
@@ -167,6 +167,21 @@ def _formal(candidates, identity, kickoff, generated, scope):
     )
 
 
+def _earlier_model(rows, earlier, identity, kickoff, generated):
+    """For a match already under way, the last word sent out, by the model then in charge."""
+    if kickoff is None or kickoff > generated:
+        return None
+    sent = _formal(earlier, identity, kickoff, generated, "jc")
+    if sent is None or any(
+        row["mode"] == "prematch"
+        and instant(sent["as_of_utc"]) < instant(row["as_of_utc"])
+        and instant(row["generated_utc"]) < kickoff
+        for row in rows
+    ):
+        return None
+    return dict(sent, formal_by=frozen_formal_model(sent).fields())
+
+
 def _placeholder_candidate(session, row):
     """Disclose a possible missing identity without using it as a match binding."""
     if row.get("kickoff_basis") == "placeholder" or not row.get("kickoff_utc"):
@@ -326,6 +341,8 @@ def _missing_reason(session, row, match, identity, skipped, exclusion, configure
 
 
 def _pool_label(row, forecast):
+    if by := forecast.get("formal_by"):
+        row["formal_by"] = by
     if forecast.get("jc_sale_status") == "not_yet_on_sale":
         row["jc_sale_status"] = forecast["jc_sale_status"]
     else:
@@ -346,7 +363,17 @@ def _pool_label(row, forecast):
 
 
 def _row(
-    session, source, scope, candidates, skipped, configured, generated, history, api, sale_end=None
+    session,
+    source,
+    scope,
+    candidates,
+    skipped,
+    configured,
+    generated,
+    history,
+    api,
+    sale_end=None,
+    earlier=(),
 ):
     match_id = source.get("match_id") or None
     gap = source.get("jc_backup_gap")
@@ -363,7 +390,9 @@ def _row(
         db_kickoff = instant(identity["kickoff_utc"])
         kickoff = min(kickoff, db_kickoff) if kickoff else db_kickoff
     rows = candidates.get(match_id, ())
-    formal = _formal(rows, identity, kickoff, generated, scope)
+    formal = _formal(rows, identity, kickoff, generated, scope) or _earlier_model(
+        rows, earlier, identity, kickoff, generated
+    )
     league = identity["league"] if identity else source.get("league") or None
     if league and scope == "sfc":
         league = _league_key(league)
@@ -577,9 +606,10 @@ def build_coverage(
                 }
             )
     current = {key: list(rows) for key, rows in candidates.items()}
+    earlier = defaultdict(list)
     for row in previous_rows:
-        if frozen_formal_model(row) == formal:
-            candidates[row["match_id"]].append(row)
+        rows = candidates if frozen_formal_model(row) == formal else earlier
+        rows[row["match_id"]].append(row)
     history = historical_baseline(session, as_of)
     api = _api_history(session, as_of, configured_leagues)
     skipped = {
@@ -611,6 +641,7 @@ def build_coverage(
             generated,
             history,
             api,
+            earlier=earlier.get(row["match_id"], ()),
         )
         if day == yesterday:
             kickoff = instant(entry["kickoff_utc"])
@@ -855,8 +886,13 @@ def latest_coverage(
                         and kickoff
                         and sent <= now
                         and sent < min(kickoff, original)
-                        and (selected.name != GOAL_PRICING or path in formal_paths)
+                        and (
+                            selected.name != GOAL_PRICING
+                            or path in formal_paths
+                            or "formal_by" in row
+                        )
                     ):
+                        row.pop("formal_by", None)
                         alternative = _formal(
                             candidates.get(row["match_id"], ()),
                             row["identity"],
```

### 附二：第 1 处的测试（参考测试）

新文件 `tests/test_started_before_switch.py`，207 行。补丁原文 213 行、9,001 字节，SHA-256 `5c187e5a55dc6305435e4bff2e03b344e8ac4c8c1a936d067288e2ffc5fc4a55`。

```diff
diff --git a/tests/test_started_before_switch.py b/tests/test_started_before_switch.py
new file mode 100644
index 0000000..65038b6
--- /dev/null
+++ b/tests/test_started_before_switch.py
@@ -0,0 +1,207 @@
+"""After a model switch, matches already under way keep the last word sent out for them."""
+
+from datetime import datetime, timedelta
+
+import pytest
+
+from sfc_publication_support import prepare_remote
+from test_cloud_predict import NOW
+from test_cloud_predict import scheduled_archive as scheduled_archive
+from test_digest_review_regressions import install
+from test_stats_rows import LocalRelease
+from test_t94_coverage import _catalog
+from test_t147_goal_pricing_publication import _add_release_technical_rows
+from test_t149_formal_execution import _confirm
+from test_t190_schedule import AT, FIX, KEY, _prior
+from test_t190_schedule import seeded as seeded
+from zucai import cloud_predict, daily_digest
+from zucai.db import session_scope
+from zucai.digest_context import earlier_model_rows
+from zucai.digest_display import _formal_by, _probabilities
+from zucai.forecast_coverage import build_coverage, read_coverage
+from zucai.frozen_models import load_frozen_batch
+from zucai.models import Match
+from zucai.sources.sporttery import SportteryCalculator, utc_stamp
+
+OLD = {"formal_model": "goal-pricing", "formal_model_version": "t148-v1"}
+SENT = {**OLD, "model_name": "goal-pricing", "model_version": "t148-v1"}
+PROBABILITIES = {"h": 0.5, "d": 0.3, "a": 0.2}
+
+
+@pytest.fixture(params=[{}, {**OLD, "formal_model_version": "t164-v1"}], ids=["fallback", "switch"])
+def coverage(request, seeded):
+    """The list of a run whose formal model is not the one that sent the earlier row."""
+    engine, _, _ = seeded
+    feed = SportteryCalculator()
+    feed.parse(FIX.read_bytes(), captured=AT)
+    listing = next(row for row in feed.catalog if row["match_id"] == KEY)
+
+    def build(kickoff, *previous, day_after=False):
+        as_of = AT + timedelta(hours=1) if day_after else AT
+        stamp = utc_stamp(kickoff)
+        fixture = dict(listing, source="jc", kickoff_utc=stamp)
+        batch = dict(
+            request.param,
+            as_of_utc=as_of.isoformat(),
+            generated_utc=(as_of + timedelta(minutes=10)).isoformat(),
+            mode="prematch",
+            models=[{"prediction_leagues": ["德乙"]}],
+            predictions=[dict(fixture, status="excluded", reason="预测截点时已开赛")],
+        )
+        with session_scope(engine) as session:
+            if session.get(Match, KEY) is None:
+                _prior(session)
+                session.flush()
+            match = session.get(Match, KEY)
+            match.home_team_id, match.kickoff_utc = 1, stamp
+            session.flush()
+            return build_coverage(
+                session,
+                run_id="after",
+                as_of=as_of,
+                generated=batch["generated_utc"],
+                catalog=[fixture],
+                skipped=[],
+                schedule={},
+                batches=[batch],
+                configured_leagues={"德乙"},
+                previous_rows=[_said(fixture, **row) for row in previous],
+            )
+
+    build.own = request.param
+    return build
+
+
+def _said(fixture, *, hours=5, **changes):
+    at = _at(-hours)
+    row = dict(fixture, status="predicted", mode="prematch", model_probabilities=PROBABILITIES)
+    row.update(SENT, as_of_utc=at, generated_utc=at, published_utc=at, forecast_path="before")
+    return {**row, **changes}
+
+
+def _only(document):
+    [row] = document["jc"]["2026-11-06"]
+    return row
+
+
+def test_started_match_counts_with_the_name_of_the_model_that_sent_it(coverage):
+    kickoff = AT - timedelta(hours=1)
+    assert not _only(coverage(kickoff))["formal"]
+    document = coverage(kickoff, {})
+    row = _only(document)
+    assert row["formal"] and row["formal_probabilities"] == PROBABILITIES
+    assert row["formal_by"] == OLD and row["formal_forecast_path"] == "before"
+    assert not document["gaps"]
+
+
+@pytest.mark.parametrize(
+    "change",
+    [
+        {"mode": "replay"},
+        {"published_utc": None},
+        {"published_utc": AT.isoformat()},
+        {"home": "另一队"},
+        {"status": "excluded", "reason": "缺少同来源同联赛的模型"},
+        {"model_version": "t164-pre"},
+    ],
+)
+def test_only_a_formal_row_published_before_kickoff_counts(coverage, change):
+    kickoff = AT - timedelta(hours=1)
+    assert coverage(kickoff, change) == coverage(kickoff)
+
+
+def test_match_still_to_start_waits_for_the_current_model(coverage):
+    kickoff = AT + timedelta(minutes=11)
+    document = coverage(kickoff, {})
+    assert document == coverage(kickoff) and document["gaps"]
+    assert _only(coverage(AT + timedelta(minutes=10), {}))["formal"]
+
+
+def test_later_exclusion_by_the_current_model_stands(coverage):
+    kickoff = AT - timedelta(hours=1)
+    # Rows of the original model carry no model fields in the archive.
+    model = coverage.own or {"formal_model": "dixon-coles", "formal_model_version": None}
+    own = dict(model, status="excluded", reason="缺少同来源同联赛的模型")
+    assert not _only(coverage(kickoff, {}, dict(own, hours=3)))["formal"]
+    assert _only(coverage(kickoff, {}, dict(own, hours=7)))["formal"]
+
+
+def test_kickoff_during_the_run_past_midnight_is_no_gap(coverage):
+    kickoff = AT + timedelta(hours=1, minutes=5)
+    assert coverage(kickoff, day_after=True)["gaps"]
+    document = coverage(kickoff, {}, day_after=True)
+    assert not document["gaps"] and "jc_previous" not in document
+
+
+def test_report_fills_only_what_the_current_model_never_spoke_on():
+    def row(kickoff, said=-5):
+        return dict(SENT, kickoff_utc=_at(kickoff), as_of_utc=_at(said))
+
+    latest = {"started": row(0), "waiting": row(1), "own": row(-1), "later": row(-1)}
+    latest["before"] = row(-1)
+    said = {"later": {"as_of_utc": _at(-4)}, "before": {"as_of_utc": _at(-6)}}
+    found = earlier_model_rows(latest, {"own": {}}, said, {"generated_utc": _at(0)})
+    assert set(found) == {"started", "before"}
+    assert all(row["formal_by"] == OLD for row in found.values())
+    assert not earlier_model_rows(latest, {}, {}, {})
+
+
+def _at(hours):
+    return (AT + timedelta(hours=hours)).isoformat()
+
+
+def test_report_after_a_switch(scheduled_archive, tmp_path, monkeypatch):
+    archive, params = scheduled_archive
+    release = LocalRelease(tmp_path / "release")
+    _add_release_technical_rows(archive, tmp_path, release)
+    install(archive, _catalog("jc:t17-today", "jc:t17-tomorrow"))
+    prepare_remote(archive, (NOW - timedelta(minutes=1)).isoformat())
+    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
+    clock = NOW
+    monkeypatch.setattr(cloud_predict, "_now", lambda: clock)
+    worker = cloud_predict._goal_worker
+    monkeypatch.setattr(
+        cloud_predict,
+        "_goal_worker",
+        lambda directory, request, timeout: worker(
+            directory, dict(request, generated_utc=clock.isoformat()), timeout
+        ),
+    )
+
+    def publish(run_id, pointer):
+        run = cloud_predict.run(
+            archive,
+            params,
+            run_id,
+            formal_model=pointer,
+            production_state=tmp_path / run_id,
+            technical_cache=release.root,
+        )
+        _confirm(archive, clock + timedelta(seconds=2))
+        batches = [load_frozen_batch(archive, entry) for entry in run["forecasts"].values()]
+        return run, {row["match_id"]: row for batch in batches for row in batch["predictions"]}
+
+    _, before = publish("before", "dixon-coles")
+    clock = datetime.fromisoformat("2026-11-03T14:30:00+00:00")
+    run, after = publish("after", "goal-pricing:t142-v1")
+    assert after["jc:t17-today"]["status"] == "excluded"
+    [today] = [r for r in read_coverage(archive, run)["jc"]["2026-11-03"] if r["home"] == "A"]
+    assert today["formal_by"] == {"formal_model": "dixon-coles", "formal_model_version": None}
+
+    text = daily_digest.generate(
+        archive, tmp_path / "digest", now=clock + timedelta(seconds=3), run_id="after"
+    ).read_text()
+    for name in ("竞彩销售日 2026-11-03", "预测覆盖明细"):
+        lines = text.split("## " + name, 1)[1].split("\n## ", 1)[0].splitlines()
+        started = next(line for line in lines if "A VS B" in line)
+        assert _probabilities(before["jc:t17-today"]) in started
+        assert "开球前由旧模型发布" in started
+        waiting = next(line for line in lines if "C VS D" in line)
+        assert _probabilities(after["jc:t17-tomorrow"]) in waiting
+        assert "发布" not in waiting
+    assert "应有 2 场、已预测 2 场、缺 0 场。" in text
+
+
+def test_label_names_the_version():
+    assert _formal_by({"formal_by": OLD}) == "；开球前由进球定价 t148-v1 发布"
+    assert _formal_by({}) == ""
```

### 附三：第 2 处的程序和测试（参考改法；接在附一后面打）

2 个文件各改一处，新文件 `tests/test_standby_is_no_switch.py` 53 行、4 条测试。补丁原文 95 行、3,956 字节，SHA-256 `323f92798574f8045adabad71e2ea15b28560ec2654b029006374f3f981afbfd`。

```diff
diff --git a/src/zucai/forecast_archive.py b/src/zucai/forecast_archive.py
index c408fa1..b2526b1 100644
--- a/src/zucai/forecast_archive.py
+++ b/src/zucai/forecast_archive.py
@@ -389,7 +389,7 @@ def _verify_run_content(
             forecast["generated_utc"],
         ):
             raise ValueError("预测批次与清单不符")
-        if frozen_formal_model(batch) != formal:
+        if frozen_formal_model(batch).fields() != formal.fields():
             raise ValueError("预测批次正式模型与运行清单不符")
         if formal.name == GOAL_PRICING:
             path = forecast["goal_pricing_path"]
diff --git a/src/zucai/formal_model.py b/src/zucai/formal_model.py
index d656c9f..c0b7240 100644
--- a/src/zucai/formal_model.py
+++ b/src/zucai/formal_model.py
@@ -5,7 +5,7 @@ import json
 import os
 import re
 import sys
-from dataclasses import dataclass
+from dataclasses import dataclass, field
 from datetime import date
 from pathlib import Path
 
@@ -20,7 +20,8 @@ class FormalModel:
     name: str
     version: str | None
     configuration_error: str | None = None
-    previous_version: str | None = None
+    # Naming or dropping a standby does not make this another model.
+    previous_version: str | None = field(default=None, compare=False)
     parameter_documents: dict | None = None
 
     def fields(self):
diff --git a/tests/test_standby_is_no_switch.py b/tests/test_standby_is_no_switch.py
new file mode 100644
index 0000000..bc9f079
--- /dev/null
+++ b/tests/test_standby_is_no_switch.py
@@ -0,0 +1,53 @@
+"""Naming or dropping the standby in the pointer is not a change of the formal model."""
+
+from datetime import timedelta
+
+import pytest
+
+from test_t190_schedule import AT
+from zucai import forecast_archive
+from zucai.digest_context import formal_report_context
+from zucai.formal_model import formal_row_context, frozen_formal_model
+
+NEW = {"formal_model": "goal-pricing", "formal_model_version": "t164-v1"}
+STANDBY = {"previous_model_version": "t148-v1", "formal_fallback_reason": "goal_pricing_failed"}
+
+
+def test_only_the_name_and_version_make_a_switch():
+    batches, receipts = [], {}
+    for day, standby in enumerate((None, "t148-v1", None)):
+        stamp = (AT + timedelta(days=day)).isoformat()
+        batch = dict(NEW, mode="prematch", generated_utc=stamp)
+        if standby:
+            batch["previous_model_version"] = standby
+        batches.append((str(day), batch))
+        receipts[str(day)] = {"published_utc": stamp}
+    current, (released, model) = formal_report_context(batches, receipts, AT + timedelta(days=9))
+    assert current is batches[-1][1]
+    assert released == AT and model.version == "t164-v1"
+    kept = frozen_formal_model(batches[1][1])
+    assert kept == model and kept.fields()["previous_model_version"] == "t148-v1"
+
+
+@pytest.mark.parametrize(
+    "stand_in, earlier",
+    [
+        (dict(NEW, formal_model_version="t148-v1"), dict(NEW, formal_model_version="t148-v1")),
+        ({"formal_model": "dixon-coles", "formal_model_version": None}, {}),
+    ],
+    ids=["previous", "original"],
+)
+def test_a_stand_in_knows_the_rows_it_sent_out_before(stand_in, earlier):
+    batch = {**stand_in, **STANDBY}
+    # Rows sent out before a standby was named, and by an earlier stand-in run.
+    for row in (earlier, formal_row_context(batch)):
+        assert frozen_formal_model(row) == frozen_formal_model(batch)
+
+
+def test_the_archive_still_compares_the_standby(monkeypatch, tmp_path):
+    entry = {"batch_id": "one", "generated_utc": AT.isoformat()}
+    run = {**NEW, "previous_model_version": "t148-v1", "leagues": {}}
+    run["forecasts"] = {"2026-11-06": dict(entry, path="one")}
+    monkeypatch.setattr(forecast_archive, "load_batch", lambda *a, **k: {**entry, **NEW})
+    with pytest.raises(ValueError, match="正式模型与运行清单不符"):
+        forecast_archive._verify_run_content(tmp_path, {}, run)
```
