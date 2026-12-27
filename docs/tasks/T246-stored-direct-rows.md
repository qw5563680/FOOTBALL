# T246 急修：已经存着的直连技术数据，比赛后来一改（取消、中止、延期、比分撤了），整份存档还原不了，每天的预测出不来

## 来源

- 审查窗口 2026-12-27 早上（北京时间，下同）核 T210-4 时撞见，分三次报给 Claude（是数据）：07:41 报第一种踩法和一行改法；07:58 报第二种踩法、说那一行改法不够；08:12 前后把试定的改法、参考测试和试的结果发来；08:40 把本单草稿从头对了一遍，给参考测试补了两步（附二是补过的）。下面标「审查窗口试的」「它的数」的是它的，**Claude 没跑**。
- Claude 自己做的（只读、只做不执行的试合并，没跑项目程序）：
  - 读了主干 `c4d8997ad9ac72d2d465fdc90bfa95c4a37cb4ed` 的 `src/zucai/stats_direct.py` 第 125–139、214–271、283–365 行，`stats_storage.py` 第 500–587 行，`stats_archive.py` 第 196–230 行，`cloud_feeds.py` 第 310–322 行，`round_archive.py`，`sources/results.py` 第 93–110、399–402 行，`sources/apif_ingest.py` 第 53、62–64、566–574 行，`sources/fdorg_ingest.py` 第 38–44 行，`predict/goal_pricing/history.py` 第 137–141、290–293 行，`predict/goal_pricing/t164_players.py` 第 758–762、815–820、1381 行，`stats_progress.py` 第 38–44 行，`stats_people_report.py` 第 63 行。
  - 把本单要改的三样（「附一」的改法、「附二」的测试、范围第 3 条那两句）在本地拼成一个不推的提交，和开着的每一张 PR 的头各试合并一遍，结果见「写单时查过的三样」第 1 条。
  - 在主干和开着的每一张 PR 的头上搜了那句报错原文，只有 `stats_direct.py` 自己那一处，没有测试钉着它。
  - 参考测试只读、对了指纹，没跑；只拿 `ruff format` 照 100 字一行看过它，不用改。
- 规矩：`AGENTS.md`「只有会让每天预测停掉的故障才能插队」「每天的预测出不来或者出错，照旧马上修，不等凑齐」。这件现在还没出事，可一旦踩到，以后每一班都出不来，不改程序好不了。所以本单不排队、不并进 T243、不等 T210-4。
- 所有者：12-27 07:46 Claude 讲过第一种踩法，07:59 发了更正（修法要换、那一问先撤）。**开工要等他说「做 T246」。**

## 大白话

- 技术数据（射门、角球、首发这些）有一路叫「直连」：程序拿着比赛编号直接去问接口，问到了存进库。
- 存档对这一路有一道核对：这些数据只许挂在三种比赛上——踢完的；还没踢、开球前存的首发；没标踢完、但连着竞彩那边比分的。
- 毛病出在：这道核对不只在数据进库时做一次，**每一班还原存档时都对着比赛「现在」的样子重做一遍**。可比赛存完以后还会变：
  - 首发存了，比赛到点临时延期或取消；
  - 比赛踢完、数据存了，接口事后把这场改成中止或取消（库里跟着标「取消」、删掉比分）；
  - 连着竞彩比分的那种，竞彩后来把比分作废了。
- 一变，核对就说整份技术数据存档不对，还原不出来。出预测那一步拿不到技术数据，正式模型这一班出不来；下一班、再下一班都卡在同一处，直到改程序。
- 改成：比赛状态只在数据进库那一刻核一次。存进去以后比赛再怎么改，已经存的数据留着、照样认；存档和还原只核「是不是接口来源的比赛、两队和编号对不对、时段对不对」。走清单的那一路和伤停名单本来就是这个规矩。
- 已经存着的数据一行不动：装上以后，同一份存档照样还原。

## 怎么交

- 实现：Codex。分支 `codex/T246-stored-direct-rows`，PR 标题 `【AI交接】T246: 已存的直连技术数据，比赛后来改了状态照样认`。
- 审查：DeepSeek。合并前核对：核对窗口（验收第 2 条）。
- 只改 `src/zucai/stats_direct.py` 一处（主干第 332–341 行），加一个测试文件，`docs/ARCHITECTURE.md` 加两句。不改工作流文件，DeepSeek 可以合并。
- **退不退得回去**：库里还没有下面这种比赛以前，可以整个退回。一旦有了一场——挂着直连的技术数据（赛前首发除外）、现在却既没标踢完也没连着比分；或者挂着直连的赛前首发、现在却标了取消（或者开球挪到了采首发那一刻以前、挪进了下一个赛季）——老程序就还原不了这份库，不能整个退回了；没带本单改动的老分支，也不要再派会还原技术数据的运行。
- 改到每天出预测那条路也用的核对，合并后要派一班整条链确认（`operation=daily`，核对窗口派，派之前、派之后都看队列）。采集电脑的盘还没清，竞彩那一步这几班都会失败，不算本单的；本单只看出预测那一步。
- **期限：尽快。** 范围见现状第 5 条。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会和别的单改到同一个文件**：
   - 开着的 PR 里只有 #542（T218-1）改 `stats_direct.py`，它不碰第 329–341 行。Claude 把本单要改的三样拼成本地提交（不推；树 `de731a4230408fa066326339e70af3b84c281587`，`docs/ARCHITECTURE.md` 那两句试的是接在第 1232 行后面另起两行），和 #542、#545、#546、#548、#549、#550、#551、#552 的头各试合并一遍，都不冲突；#542 的头和它已有的两道审核照旧作数。#388（草稿）和主干本来就有 6 处冲突，没有一处在这个文件里。
   - 没开工的单子里，T210-4（含补充二草稿）、T243、T244、T245 都不改这个文件。
   - 那句报错原文「直连技术数据分片缺少接口来源的已完赛比赛」在主干和上面每一张 PR 的头上都只出现在 `stats_direct.py` 自己这一处，改了不会碰翻现成的测试。
2. **数法**：本单的「过、不过」是存档检查和还原自己的结果。现状第 5 条的场数是审查窗口在数据提交 `0b4e3e62d7e6fd5f67abce08cb483d65c0f5c555`（12-27 07:09）上数的：317 个技术行分片全读（怎么算「一场」是它的数法，Claude 没重数）。它说这一份的比赛清单和技术行清单跟 `da7b288d0d01107f93b8d64619fdb71ec6b321cf`（04:23）逐字一样。
3. **实现者拿不拿得到同一份数据**：测试只用仓库里现成测试的小库。验收第 2 条用的整库在公开的数据分支和 Release 附件里，由核对窗口还原。
- **体检的数**：这是急修（`AGENTS.md`「体检的数跟着任务单走」末尾的例外），Claude 没有先跑体检命令。本单不改任何一行数据；今天整库里挂在取消比赛上的直连统计、事件、首发是 0 行（审查窗口数的），所以体检改前改后应当一个数都不变，核对窗口核的时候对一下。

## 现状（主干 `c4d8997a`）

1. **哪一道核对**：`stats_direct.py` 第 329 行起 `DirectArchiveIdentity.validate(row)`，第 332–341 行：比赛不存在、不是接口来源，或者三样都不是（`match.status == "finished"`、`_pregame_row(row, match)`、`self._linked_finished(match)`），就报「直连技术数据分片缺少接口来源的已完赛比赛」。`stats_archive.py` 第 226 行起用它，技术数据的导出检查和还原都对**每一行**直连数据过这一道。
2. **进库时另有一道**：第 258–271 行 `validate_direct_row`，同样三种才收，报的是「直连技术数据须附着已完赛的 API-Football 场次」。这一道本单不动。
3. **存完以后谁会改比赛**：接口页把 `PST`、`CANC`、`ABD` 都记成取消（`sources/apif_ingest.py` 第 53、62–64 行）；标取消时库里有比分的，删比分（`sources/results.py` 第 399–402 行）；football-data.org 的延期、取消同样记取消（`sources/fdorg_ingest.py` 第 42–43 行）；竞彩退票（`sources/results.py` 第 93–110 行）和 500 网只动自己的行，可竞彩那一行一作废，连着它比分的接口那一行也踩到。
4. **为什么当班不报、下一步才报**：每天采比赛那一步的库里没有技术数据行，它存档时只查库的结构和「标踢完的都有比分」（`cloud_feeds.py` 第 310–322 行，第 322 行 `check_stats(db, rows=False)`），所以照样存得进去；到出预测那一步和补采还原技术数据时才报，原因码 `technical_data_invalid`。存档已经带着这场比赛的新状态，所以以后每一班都报。
5. **范围**（审查窗口的数，数据提交 `0b4e3e62`）：库里现在挂着直连技术数据的比赛有 33,658 场（踢完的 33,397，未赛但连着比分的 261），哪一场被改了都会踩到。到今天还没出过事：整库里挂在取消比赛上的直连统计、事件、首发是 0 行（伤停有 5 行，在 `jc:2041868` 上，伤停本来就许）。存着的原件里见过：11-28 踢的两场第二天从 `FT` 变成 `ABD`（接口编号 1581987、1596564，都不在我们收的赛事里）；荷乙 `apif:1551903`（11-27）到点才延期。直连存赛前首发这一路 12-27 下午起有比赛在走（当天竞彩卖的两场澳超）。
6. **审查窗口试的**（小库、断网、用程序自己的函数照一天的顺序走：存 → 发布 → 采比赛读到新状态 → 存档 → 还原；整库和线上没试）：

   | 变法 | 没改的主干 | 改了以后 |
   | --- | --- | --- |
   | 存了赛前首发的、踢完有数据的，走各种状态和挪时间，一共 158 种 | 36 种还原报错 | 0 |
   | 未赛但连着竞彩比分的：自己那一行取消、竞彩比分作废、竞彩开球改 4 小时、对应那一行没了 | 4 种都报错 | 0 |
   | 中止以后定了新日子（10 天后、下一季）；赛前首发存了以后挪到下一季，或者开球其实早了 2 小时 | 4 种都报错 | 0 |
   | 踢完 → 中止 → 又踢完 → 取消 → 又踢完，一步一步存、还原 | 第一步就报错 | 全过 |
   | 有取消的比赛带着数据时，下一趟补采 | 没试 | 正常收工，多问 0 次 |

7. **同类的别处**（Claude 读的）：走清单的那一路不看比赛状态（`stats_archive.py` 第 205–227 行）；轮次和点球大战的存档只查比赛在不在（`round_archive.py` 第 140 行）；改期记录只查记录自己的字段；`check_db` 查的「标踢完的都有比分」靠标取消时删比分一直成立。看比赛现在状态、又会被后来的改动翻掉的，只有本单这一处。同一个文件里还有一道也看状态：存赛前首发进库时的 `validate_pregame_context`（第 214–242 行，第 220 行），它只在进库那一刻查，查不过由 `stats_storage.py` 第 536–587 行接住、记一行拒收（「赛前首发留待重读」，满 72 小时记「赛前首发满72小时拒收」），不会让整班停下（Claude 读的，没试）。存档自检里还有一道对着比赛现在样子查的：`validate_apif_fd_links`（`cloud_feeds.py` 第 319–321 行调；审查窗口说管着 2,055 场连着 football-data 的接口比赛），它看两队和开球、不看状态，取消、作废惹不到它；开球改出 3 小时或者换了队的，读进来那一步先挡下了（这一句是审查窗口读的，没试；Claude 只对过那个文件里没有「status」这个词）。
8. **读的那一头不会多算**（前三样 Claude 对过行号，其余是审查窗口读的、试的）：训练名单只收踢完、有比分的（`predict/goal_pricing/history.py` 第 139–140 行）；日报的覆盖率只数踢完或连着比分的（`stats_progress.py` 第 40 行）；教练名单排除取消的（`stats_people_report.py` 第 63 行）；球员历史从训练名单出发找比赛。体检「库里有几场」不看状态，照旧把它数进去，不多不少。小库上：取消的时候训练里没有它，改回踢完就又有了。

## 范围

1. `src/zucai/stats_direct.py` 第 332–341 行照「附一」改：存档和还原这一道不再看比赛状态，只剩「比赛存在、是接口来源」；报错的话改成「直连技术数据分片缺少接口来源的比赛」。它下面的几道（两队和编号、赛季、和索引行对不对得上、同一原件的时段）一个字不动。`_linked_finished`（第 315 行还在用）、`_pregame_row`（进库那一道还在用）都留着。
2. 测试：新文件 `tests/test_t246_stored_direct_rows.py`，参考「附二」（审查窗口写的、跑过的，可以直接用；有改动在 PR 里写明改了什么、为什么）。要盖住：
   - 存了直连的赛前首发，比赛被接口改成 `PST`、`CANC`、`ABD`：照每天那一步的做法（只还原比赛库、读进一页、再存档）走完，还原通过，比赛是取消，首发一行不少。
   - 踢完、存了直连数据，接口改成 `PST`、`CANC`、`ABD`：还原通过，数据一行不少；接口又改回踢完、比分回来：还原通过，数据一行不少；再作废一次，然后接口回到未赛、开球改到十天以后：每一步都还原通过，数据一行不少。
   - 未赛但连着竞彩比分的，竞彩那一行比分作废、标取消：还原通过，数据一行不少。
   - 进库那一道照旧：未赛、取消的比赛上新进一行直连统计，照旧报「须附着已完赛」。
   - 上面「定了新日子」那两步参考测试里已有（`test_finished_match_is_voided_reinstated_and_rescheduled`）。首发那一项没接「定新日子」：参考测试用的是挪超的小库，今天的程序不收它的新日子（报「既有付费行的身份或开球与观察不符」，那一行停在取消），那是 T210-4 要修的，不在本单。
   - 参考测试 9 项在没改的主干上 7 项不过、2 项过（过的就是「进库那一道照旧」的两项），不过的 7 项都报现状第 1 条那一句；改完 9 项全过。
3. `docs/ARCHITECTURE.md` 第 1232 行那一段后面加两句：「比赛状态只在入库那一刻核一次：须已完赛、已连上比分，或是开球前收到的首发。入库以后比赛改成取消、延期、中止，改了日子，或者连着的比分撤了，已存的行照样留着；归档和恢复只核赛事来源、主客编号和时段，不看比赛状态。」

## 不做

- 不改进库那一道（`validate_direct_row`、`stats_storage.py` 里的同类判断），不改 `_pregame_row`、`direct_context`，不改走清单的那一路，不改伤停。
- 不改比赛怎么标取消、怎么删比分，不改赛前首发怎么盯、怎么问。
- 不改已经存着的任何一行，不重发存档，不加表，不加命令，不改工作流文件。
- 不管「旧数据还挂在改了日子的比赛上」（见「以后要补」第 2 条），不管「结束方式不明的比赛又被取消」（归 T210-4 补充二）。
- 不发接口请求；不用赔率或任何市场信息；BET 保持禁用。

## 验收标准

1. **测试和格式**：范围第 2 条的测试在没改的主干上该不过的不过、改完全过；`pytest -q` 全绿；`ruff check src tests`、`ruff format --check src tests` 不报错。Codex 交审时贴改前、改后各跑一遍的结果。
2. **合并前核对（核对窗口）**，都断网：
   - 整库（核的时候最新的数据提交，写明提交号和库的 SHA-256）：主干和本 PR 各做一遍技术数据的导出检查和还原，都通过，还原出来的各张技术数据表行数一样；体检命令两边的数一个不变。
   - 在整库的副本上造一场：挑一场踢完、挂着直连数据的比赛，照参考测试里 `_daily` 的做法（只还原比赛库 → 用程序自己的 `import_apif_games` 读进一页把它改成 `ABD` → 再存档），然后还原技术数据。主干报现状第 1 条那一句；本 PR 通过，这一场的技术数据一行不少，别的场一行不变。未赛但连着竞彩比分的 261 场里也挑一场，把竞彩那一行作废，同样走一遍。
   - 整套测试。
3. **合并以后（Claude 核）**：确认运行出预测那一步成功，正式模型还是 `t148-v1`，技术数据的发布和还原都通过；日报照常。竞彩那一步要是还因为盘满失败，不算本单的。
4. **等机会的一条**：真碰上头一场（「怎么交」里「退不退得回去」说的那种比赛），Claude 看那一班和下一班的还原通过、预测照出，在 PR 上补一句。记进任务表。

## 以后要补（记进任务表）

1. 验收第 4 条：真碰上头一场再看一次。
2. **旧数据还挂在改了日子的比赛上**（新模型上线前修，另出单，小毛病清单 C116）：比赛延期、中止以后定了新日子，原来存的数据还挂在这一场上，补采也不再去问新的。审查窗口在小库上试的：欧冠 201 存了数据 → `ABD` → 回到未赛、改到十天后 → 踢完 3:0，踢完当天、8 天后、40 天后各跑一次补采，三次都没再问这一场，老的 36 行统计、6 行首发一行没动。分两半：
   - 甲、首发：会读到老的。新模型读首发不看采集时间离开球多久（`t164_players.py` 第 815–820 行 `_lineup`；赛前首发在第 1381 行读），采首发那一路也不再问新的。踢完以后存的首发同样没有这一道（审查窗口只读了程序，小库每边只有 1 个首发，试不出来）。
   - 乙、统计、事件、球员数据：老的不会被拿来用——采集时间要晚于现在的开球才用（`history.py` 第 292 行、`t164_players.py` 第 761 行；审查窗口在小库上读出来 0 条）；可新的也不问，这一场等于没有技术数据。
   - 修法方向（审查窗口的建议，没试）：开球改了、而存着的数据采集时间早于新开球的，把这一场的补采记号改回「待问」；首发加一条「采集时间比现在的开球早 3 小时以上的不算」。
   - 走清单的那一路今天就是这样；本单装上以后，直连这一路从「整班停掉」变成和它一样。
3. 结束方式不明的那几场（现在只有东孟加拉那 5 场）要是又被取消，补采那一步不报错，只会一直记「身份不符」、数一直挂着（审查窗口的话）。归 T210-4 补充二。
4. 顶班的老模型慢（清单 C31）是另一件，不在本单。

## 和别的单子的关系

- **#542（T218-1，还没合并）**：不撞行，不用动。本单先合：#542 装上以后走直连这一路的杯赛更多，先把毛病修了再装。
- **T210-4**：它会把取消的比赛改回未赛、让接口自己那一行「延期标取消」，都是本单这处毛病的踩法。本单要先于 T210-4 合并。
- **本单合并以后才从老主干开出来的分支**：核对窗口拿整库核别的 PR 时，用「主干＋那张 PR」的试合并，别单用老的头。
- **T243、T244、T245**：不相干。

## 附一：参考改法（审查窗口试定的；主干 `c4d8997a` 的 `src/zucai/stats_direct.py` 第 332–341 行）

```diff
-        if (
-            match is None
-            or match.source != "apif"
-            or not (
-                match.status == "finished"
-                or _pregame_row(row, match)
-                or self._linked_finished(match)
-            )
-        ):
-            raise ValueError("直连技术数据分片缺少接口来源的已完赛比赛")
+        # Status is checked once, when a row enters the database (validate_direct_row).
+        # A saved row stays true after its match is voided, moved or loses its linked score.
+        if match is None or match.source != "apif":
+            raise ValueError("直连技术数据分片缺少接口来源的比赛")
```

## 附二：参考测试 `tests/test_t246_stored_direct_rows.py`（审查窗口写的、跑的）

- 204 行、8,269 字节，SHA-256 `03dff0b744b37b2db25ce4116516b7587359c6a353462f5db4dbf62f2aaf32e1`（文件末尾带一个换行）。Claude 只读、对过指纹，没跑。
- 它怎么跑的：存成上面那个文件名，在仓库根目录 `PYTHONPATH=src:tests python -m pytest -q tests/test_t246_stored_direct_rows.py`，断网。用的小库是现成测试里的两个：挪超 `apif:1494796`（`lineup_database`）、欧冠 `apif:201`（`direct_batch`）。
- 它的结果：没改的主干 7 项不过、2 项过，不过的都报现状第 1 条那一句；改了以后 9 项全过；在主干加本单改法、再和 #542、#545、#548 各试合并出来的树上各跑一遍，也都 9 项过。整套测试它跑的是头一版（201 行、少走「再作废、定新日子」两步的那份）：主干 `c4d8997a` 加这处改法加那 9 项，断网，9,282 项过、没过 0、跳过 1（一直跳过的那 1 项），`ruff` 两样都过；这一版它单独跑过，没再跑整套。整库它没跑，留给核对窗口。

```python
"""Rows that were valid when stored must not block every later restore of the archive."""

import sqlite3
from datetime import timedelta
from types import SimpleNamespace

import pytest

from test_stats_batch import NOW as BATCH_NOW
from test_stats_batch import batch as batch
from test_stats_direct_period import _collect
from test_stats_direct_period import direct_batch as direct_batch
from test_stats_rows import LocalRelease
from test_t139_missing_player_id import FIXTURE_ID, _fixture
from test_t139_missing_player_id import lineup_database as lineup_database
from test_t143_pregame import KICK, RAW
from test_t143_pregame import observe as observe
from test_t211_pregame_routes import IDS, NOW, direct, no_index
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result
from zucai.pregame_import import import_pending
from zucai.result_source_links import record_result_link
from zucai.sources.api_common import ApiGame
from zucai.sources.apif_ingest import import_apif_games
from zucai.sources.apif_stats import instant
from zucai.stats_direct import validate_direct_row
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_schema import STATS_COLUMNS

VOID = ("PST", "CANC", "ABD")
APPROVED = dict(
    status="approved",
    approved_by="offline",
    approved_utc="2026-11-01T00:00:00Z",
    approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1",
)


def _daily(archive, path, league, fixture, names, ids, status, seen, score=None, kickoff=None):
    """The daily collection has no technical rows: restore feeds, read one page, save."""
    restore_feeds(archive, path)
    with sqlite3.connect(path) as db:
        (stamp,) = db.execute(
            "SELECT kickoff_utc FROM matches WHERE match_id=?", (f"apif:{fixture}",)
        ).fetchone()
    game = ApiGame(
        "apif",
        fixture,
        "X",
        league,
        kickoff or instant(stamp),
        status,
        *names,
        *ids,
        score,
        score,
        "regular" if score else "missing",
    )
    engine = get_engine(path)
    with session_scope(engine) as session:
        report = import_apif_games(
            session,
            [game],
            seen=seen,
            assume=None,
            aliases={
                league: {
                    str(n): dict(APPROVED, name=x, canonical=x)
                    for n, x in zip(ids, names, strict=True)
                }
            },
            retain_results=True,
            origin_sha256="a" * 64,
        )
    engine.dispose()
    export_feeds(path, archive, seen.date(), "daily")
    return [row["outcome"] for row in report["outcomes"]]


def _restore(archive, path, release, match):
    restore_feeds(archive, path)
    restore_rows(path, archive, release=release)
    with sqlite3.connect(path) as db:
        (status,) = db.execute("SELECT status FROM matches WHERE match_id=?", (match,)).fetchone()
        return status, *(
            db.execute(f"SELECT count(*) FROM {table} WHERE match_id=?", (match,)).fetchone()[0]
            for table in ("match_stats", "match_lineups")
        )


@pytest.mark.parametrize("status", VOID)
def test_called_off_after_the_lineup_was_stored(tmp_path, lineup_database, observe, status):
    no_index(lineup_database, "scheduled")
    observe(45, RAW, games=[direct()])
    assert import_pending(lineup_database, observe.release, {}, NOW)["inserted"] == 39
    release = LocalRelease(tmp_path / "parts")
    publish_rows(
        lineup_database, tmp_path / "out", release=release, tag="stats-raw-202611", run_id="one"
    )
    archive = tmp_path / "archive"
    export_feeds(lineup_database, archive, NOW.date(), "one")
    match = f"apif:{FIXTURE_ID}"
    assert _restore(archive, tmp_path / "a/feeds.db", release, match) == ("scheduled", 0, 39)

    names = [_fixture()["teams"][side]["name"] for side in ("home", "away")]
    outcome = _daily(
        archive,
        tmp_path / "b/feeds.db",
        "挪超",
        int(FIXTURE_ID),
        names,
        IDS,
        status,
        KICK + timedelta(hours=3),
    )
    assert outcome == ["cancelled"]
    assert _restore(archive, tmp_path / "c/feeds.db", release, match) == ("cancelled", 0, 39)


@pytest.mark.parametrize("status", VOID)
def test_finished_match_is_voided_reinstated_and_rescheduled(direct_batch, tmp_path, status):
    (database, archive, release, _), _ = direct_batch
    _collect(direct_batch)
    before = _restore(archive, tmp_path / "a/feeds.db", release, "apif:201")
    assert before[0] == "finished" and min(before[1:]) > 0

    with sqlite3.connect(database) as db:
        names = [
            db.execute("SELECT name FROM teams WHERE id=?", (n,)).fetchone()[0] for n in (1, 2)
        ]
    new_date = BATCH_NOW + timedelta(days=10)
    for hours, answer, outcome, score, kickoff, stored in (
        (1, status, "cancelled", None, None, "cancelled"),
        (2, "FT", "corrected", (2, 0), None, "finished"),
        (3, status, "cancelled", None, None, "cancelled"),
        (4, "NS", "updated", None, new_date, "scheduled"),
    ):
        path = tmp_path / f"b{hours}/feeds.db"
        seen = BATCH_NOW + timedelta(hours=hours)
        page = (archive, path, "欧冠", 201, names, (1, 2), answer, seen, score)
        assert _daily(*page, kickoff=kickoff) == [outcome]
        with sqlite3.connect(path) as db:
            query = "SELECT home_goals,away_goals FROM results WHERE match_id='apif:201'"
            assert db.execute(query).fetchone() == score
        after = _restore(archive, tmp_path / f"c{hours}/feeds.db", release, "apif:201")
        assert after == (stored, *before[1:])


def test_linked_score_is_withdrawn_after_the_statistics(direct_batch, tmp_path):
    (database, archive, release, _), _ = direct_batch
    _collect(direct_batch)
    engine = get_engine(database)
    with session_scope(engine) as session:
        own = session.get(Match, "apif:201")
        fields = {k: getattr(own, k) for k in ("league", "home_team_id", "away_team_id")}
        sale = Match(
            match_id="jc:900",
            source="jc",
            jc_num="周三001",
            kickoff_utc=instant(own.kickoff_utc),
            status="finished",
            **fields,
        )
        session.add(sale)
        session.flush()
        session.add(Result(match_id="jc:900", home_goals=1, away_goals=0))
        session.flush()
        assert record_result_link(session, own, sale, BATCH_NOW)
        session.delete(session.get(Result, "apif:201"))
        own.status = "scheduled"
    engine.dispose()
    export_feeds(database, archive, BATCH_NOW.date(), "linked")
    before = _restore(archive, tmp_path / "a/feeds.db", release, "apif:201")
    assert before[0] == "scheduled" and min(before[1:]) > 0

    path = tmp_path / "b/feeds.db"
    restore_feeds(archive, path)
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM results WHERE match_id='jc:900'")
        db.execute("UPDATE matches SET status='cancelled' WHERE match_id='jc:900'")
    export_feeds(path, archive, BATCH_NOW.date(), "withdrawn")
    assert _restore(archive, tmp_path / "c/feeds.db", release, "apif:201") == before


@pytest.mark.parametrize("status", ["scheduled", "cancelled"])
def test_new_rows_still_need_a_finished_match(direct_batch, status):
    (database, *_), _ = direct_batch
    _collect(direct_batch)
    columns = STATS_COLUMNS["match_stats"]
    with sqlite3.connect(database) as db:
        values = db.execute(
            f"SELECT {','.join(columns)} FROM match_stats WHERE match_id='apif:201' LIMIT 1"
        ).fetchone()
    row = dict(zip(columns, values, strict=True))
    engine = get_engine(database)
    with session_scope(engine) as session:
        match = session.get(Match, "apif:201")
        validate_direct_row(session, row, match=match)
        stored = {k: getattr(match, k) for k in ("match_id", "source", "league", "kickoff_utc")}
        stored.update(home_team_id=match.home_team_id, away_team_id=match.away_team_id)
        with pytest.raises(ValueError, match="须附着已完赛"):
            validate_direct_row(session, row, match=SimpleNamespace(**stored, status=status))
    engine.dispose()
```
