# T189 最后一次回放之前，回放这一头的两件：认伤停名单补上「读的时候临时认球队」；跨折留用的数和重新算的一个字节不差

## 来源

T184（#416）合并前核对（[#416 上的核对评论](https://github.com/qw5563680/FOOTBALL/pull/416#issuecomment-7656775056)）有两条验收数没对上，本单把这两条修掉：

- **第 1 件（T184 验收第 1 条）**：乙库批次 `2026-12-13/48855537016-1`，新版本两条路带伤停时任务单要 19 场都对上，实测还是 14 场。没对上的 5 场，原因不是 T184 写的那一种：
  每天冻结伤停名单认比赛有**三条路**，T184 任务单第 1 件只写了其中一条（Claude 写单时漏了）。#416 照任务单补上了那一条；第三条路回放还没有。
- **第 2 件（T184 验收第 3 条）**：连续 3 折，开缓存和不开缓存任务单要「逐字节相同」，实测第 2、3 折只差浮点数最后一位（约 2e-16）。
  差的不是 #416 新做的按人算的缓存，是回放里原来就有的「近期状态」跨折留用：留下来的值和重新算的值，个别比赛会差最后一位。主干上本来就有，#416 照任务单让缓存不再每折清空以后才露出来。
  根子在「技术数据折算进球」是一个联赛赛季整批一起乘的，一批里多几行、少几行，个别行乘出来的最后一位就变；所以就算什么都不留用，整库和裁到截点的库之间也会差最后一位（回放自查 230 场里报 1 场，主干同样）。
- T182 第 1 条的规矩（已合并）：「目标比赛的伤停，每天的程序和回放的程序按同一个规矩取……同一班、同一批输入，每天的程序和回放的程序逐场预测相差不超过 1e-9」。第 1 件把这条规矩补齐。
- T157 第 6 节、T164 第 2.7 节的规矩（已合并）：「抽 200 场，把截点之后的数据全部删掉重算，预测逐字节相同」。最后一次回放要照这条自查；第 2 件保证这条自查不会因为最后一位报出假的不一致。
- 所有者 2026-12-10：「遇到问题要一次性修复好」；2026-12-12：「必须严谨，要把有问题的修完再上线，但是要在开发的过程中就得考虑问题，不要一直返工」。
- 所有者 2026-12-13（讨论窗口转达）：#416「先合并」，没对上的两条由本单补，并定了三条：
  1. 第 2 件要根治：同一场比赛的折算值，不许随这一批里有多少行而变；回放「不偷看」自查（`_verify_fold`）照旧按字节比，不加容差；
     真要放宽，先写明为什么不影响「不偷看」的证明，交所有者定。
  2. 写单前先把认伤停名单的地方全部列出来（每天冻结、回放、训练、体检命令 `--paths`），再定范围（见下面「认伤停名单的地方，全部列出来」）。
  3. 验收用全部存档批次逐场对（包括往期 205 场里靠第三条路认的 26 场），不只 12-13 那一批（见验收第 2 条）。

## 怎么交

一个 PR，由 Codex 做。照 `AGENTS.md`「体检的数跟着任务单走」：交审时把下面「现状」里的数改前、改后各贴一遍。

数据：本单的数用的是数据分支提交 `41f9868f9b3f451e28654355305b1a5ae72544dc`（乙库）和 `53508f3e`（甲库，已按 #410 重新关联伤停）的还原库，哪个数用哪个库写在「现状」里。
Codex 能还原这一份就用这一份；还原不了就用手上的副本，PR 里写明是哪一份（数据提交号、库文件 SHA256），贴改前、改后的变化——绝对数和本单对不上不要紧，要的是「该变的变了、该不变的没变」。
和本单逐项对数，由 Claude 在合并前核对时用同一份数据做。

| 分支 | PR 标题 | 什么时候合并 |
| --- | --- | --- |
| `codex/T189-replay-roster-and-cache-bytes` | `【AI交接】T189: 回放认名单补第三条路；跨折留用和重算逐字节相同` | **T184（#416）合并之后开工**：两张都要动 `src/zucai/predict/goal_pricing/absence_history.py`、`t164_replay.py`、`t164_report.py`、`t164_model.py`，不能同时做。和 T185（只加 `health_*.py`）、T186（只动入库那一头，不碰 `src/zucai/predict/` 和 `src/zucai/features/`）、T187（`stats_batch.py`、`stats_period_queue.py`）不改同一批文件，可以同时做。和 T170（#388）改同一批文件（`model.py`、`t164_model.py`、`t164_context.py`）：T170 照旧等 T164-4 换上之后。合并时正式指针不动 |

写单时查过的三样（`AGENTS.md`）：

- **会不会改到同一个文件**：见上表。`src/zucai/features/injuries.py` 现在被三处调用（`parlay/archive.py`、`prematch/history.py`、`predict/experiments/injury_command.py`），这三处和上面几张单都不相干。
- **数法**：
  - 第 1 件的「相差」是同一场比赛两条路比分表逐格的最大相差（Claude 的断网演练脚本）；体检命令 `--paths` 报的是概率的最大相差。两种数法「超过 1e-9 的场数」应当相同，差值本身不同。交审和核对都写明用的是哪一种。
  - 第 2 件的「结果相同」有两种数法，都要过：一种是每一折把全部目标比赛的输出（比分表、概率、输入、系数）整份算一个 SHA256，两种跑法的 SHA256 相同（Claude 的断网脚本）；
    一种是回放自己的自查（`t164_replay.py` `_verify_fold`）报的不一致场数（回放报告里「抽取 N 场，删除截点后证据后，有 M 个候选逐场结果不一致」那一句的 M）。
  - 第 1 件「全部存档逐场对」比的是模型拿到的伤停输入，不是预测。存档里每份冻结文件（数据分支 `forecasts/<业务日>/<班>/absences.json`）的每一场，都按这份文件的截点（`as_of_utc`）读两边：
    - 每天那一头照 `t164_daily` 的读法：`t164_context._full_frozen_absences` 喂冻结文件，人数和按人名单都从冻结文件来；这场在冻结文件里没有可用的页时，每天那条路本来就退回回放的读法，这一对算「相同」，单独计数；
    - 回放那一头照目标比赛的读法：`AbsenceHistory.read(..., with_players=True).full` 的 `cells(目标, 截点加 1 纳秒, mode="cutoff")` 取人数，`players(...)` 取球员编号（同场成员照 `PlayerHistory._members` 给）；
    - 每一边比三样：有没有名单、人数、球员编号（排好序）；分四类：相同、只有每天那条路有名单、只有回放有名单、两边都有但不同。
    - Claude 用的断网脚本附在文末，Codex 可以照用；回放那几个函数改了参数，照着改调用，数法不变。
- **数据**：乙库 Codex 在 #416 里已经还原过（数据提交相同）。甲库是 `53508f3e` 加 #410 的重新关联，Codex 还原不了时只用乙库。

## 一条总规矩：只动新版本

- 现在每天的正式模型（`t142-v1`，带伤停的一套 `t148-v1`）**一个字节都不许变**：每天的批次文件、回放结果、参数哈希 `e37857b877088593bcc246a29d4135f537577d0a164fcb0307511f14e0c36574` 都和主干相同。初步版 `t164-pre` 逐字节不变。
- **每天冻结的伤停名单一个字节都不许变**（`absences.json`）：规矩不改，只让回放也照这套规矩认。
- 第 1 件：训练语料一行都不变，这条路只用在新版本回放的**目标比赛**上。
- 第 2 件：只在新版本（`FULL_METRIC_PROFILE`）上改算法；新版本的数只许在最后几位上动（验收第 2 条写了线），不许因此多读或少读任何数据。

## 认伤停名单的地方，全部列出来（所有者 2026-12-13：先列全，再定范围）

照 #416 的头提交 `0fd9a14d` 逐处读的。「认比赛」指拿到一页伤停名单以后，认出页里哪一场是我们要的那一场。

| # | 哪一处 | 程序入口 | 认比赛走几条路 | 本单动不动 |
| --- | --- | --- | --- | --- |
| 1 | 每天冻结名单（`absences.json`，下面第 2、3 处都读它） | `cloud_predict.py` 第 943 行 → `parlay/archive.py` `capture_injury_views(catalogue_scope=True)` → `features/injuries.py` `InjuryFeatures.build(mode="strict")`（`_strict_snapshot`） | 三条：对照表（只认采集时间早于截点的行）、直接挂的、读的时候临时认 | **不动**，它是标准；回放照它补 |
| 2 | 正式模型带伤停那一套（`t148-v1`）每天的预测 | `daily.py` `_target_absences` 读冻结文件；冻结文件没给时 `formal.py` `_capture_absences` 调同一个 `capture_injury_views` | 和第 1 处同一份 | **不动**（旧版本一个字节不许变） |
| 3 | 新版本每天的预测 | `t164_daily.py` → `t164_context.full_targets(frozen_absences=…)` → `_full_frozen_absences`：人数和按人名单都用冻结文件；这场在冻结文件里没有可用的页（没有页；或者页的采集时间晚于截点，或者不早于开球）时，退回第 4 处的读法 | 有页时和第 1 处同一份；没页时同第 4 处 | **不动** |
| 4 | 新版本回放的目标比赛 | `t164_replay.py` → `full_targets(frozen_absences=None)` → `AbsenceHistory.full.cells(mode="cutoff")`；按人名单 `t164_players.py` 第 1268 行 `AbsenceHistory.players` | 两条：对照表（最新的，不按采集时间挡）或直接挂的；T184 加的「同赛事、同开球、同一对规范球队编号」。**没有第三条** | **补第三条（本单第 1 件）** |
| 5 | 回放的认法留痕 | `t164_replay.py` 第 270 行 `identity_receipt` | 和第 4 处同一段（`absence_history.py` `_index`） | **跟第 4 处一起改**（多一个标记，见范围第 4 条） |
| 6 | 回放「不偷看」自查 | `t164_replay.py` `_verify_fold`：裁到截点的库上用同一个读法重算 | 和第 4 处同一段 | **跟第 4 处一起改**；比法照旧按字节比 |
| 7 | 新版本训练行的伤停人数 | `history.py` 第 932 行 `cells(mode="training")`（新版本用 `.full`） | 两条，外加训练专用的补采页（T182 第 2 条） | **不动**，理由见下 |
| 8 | 新版本训练行的按人名单 | `t164_players.py` 第 1259 行 `training_players` | 同第 7 处 | **不动**，理由同第 7 处 |
| 9 | 体检命令 `--paths`（T185，#417，还没合并） | `health_check.py` `_compare_paths`：第 3 处（喂冻结文件）对第 4 处 | 比的就是第 3 处和第 4 处 | **不改它的文件**；本单合并后它报的「对不上」会变少，那是对的 |
| 10 | 旧版本的回放（`t142-v1`／`t148-v1`、`t164-pre`） | `t157_replay.py` 第 92 行、`absence_replay.py`、`replay.py`（读法 `_absence_reader` 给的是旧口径） | 两条（没有 T184 加的那一条） | **不动**（旧版本一个字节不许变） |
| 11 | 赛前事实实验线 | `prematch/history.py` 第 232 行 `InjuryFeatures.build`（不带 `catalogue_scope`） | 和第 1 处同一段程序，只管原来那几个有伤停来源的联赛 | **不动**：实验线，不是新模型 |
| 12 | 伤停实验命令（T38） | `predict/experiments/injury_command.py` 第 365 行 | `strict` 时同第 1 处；`backfill_replay` 时只认对照表 | **不动**：实验线，不是新模型 |

定下来的范围：

- **回放这一头（第 4、5、6 处）补第三条路**，规矩和第 1 处是同一段程序（范围第 2 条）。
- **第 1、2、3 处不动**：它们就是标准，每天冻结的名单一个字节不许变。
- **训练（第 7、8 处）不动**：
  - 量过：已踢完、回放认不出伤停来源比赛的 562 场（开球不早于 2026-11-05，截点 2026-12-10T12:14Z，乙库），用第 1 处的读法各读一遍，读到名单的是 **0 场**。训练行加上第三条路，一场也不会多认出来。
  - 比赛踢完以后会进对照表，第三条路要补的是「赛前还没进对照表」的那几场，只出现在目标比赛上。
  - 训练行取哪一页的规矩本来就和目标比赛不同（T182 第 2 条，可以用赛后补采的页），本单不碰。
  - 合并前核对时 Claude 用当时最新的库把「0 场」重量一遍（验收第 2 条）；不是 0 就停下来报所有者。
- **体检命令（第 9 处）**不改文件，合并后验收用它。
- **旧版本和实验线（第 10、11、12 处）不动**。

## 现状（#416 的提交 `0fd9a14d57de2ef628edc0eb1815f0904545acd3`，合并进主干后这几样相同；数字都是 Claude 断网量的）

### 第 1 件：每天的程序认名单有三条路，回放只有前两条

每天冻结名单（入口 `src/zucai/parlay/archive.py` 的 `capture_injury_views`，调 `src/zucai/features/injuries.py` 的 `InjuryFeatures.build(mode="strict", catalogue_scope=True)`，里面走 `_strict_snapshot`）：

1. **对照表**（冻结文件里记 `index`／`index+read_time`）：这场比赛在接口比赛对照表（`apif_fixture_index`）里有一行，而且这一行的采集时间早于截点（`_index`）。
2. **直接挂的**（`direct`）：伤停行本身已经挂在这场比赛上。
3. **读的时候临时认**（`read_time`）：上面两样都没有时（比赛还没进对照表），
   - 取这个联赛赛季每天采的页里、采集时间早于截点的最新一页（`_strict_scope`、`_capture_page`）；
   - 页里每支球队的接口编号，按「对照表里采集时间早于截点的行学到的对应」换成规范球队编号（`_known_team_bindings`）；
   - 页里两队都换得出、正好是目标比赛的两队、开球时间和目标比赛相差不超过 3 小时的比赛，恰好一场才算（`_read_time_candidates`、`_strict_fixture`）；
   - 换不出、一个接口编号对到两个规范编号、多出别的球队、找到两场，都算认不出，各有原因码。

回放（`src/zucai/predict/goal_pricing/absence_history.py`，`_index`）：

- 已核实的同场成员在对照表（最新的，不按采集时间挡）或直接挂的里有一行；
- T184 新加：同赛事、同开球时刻、同一对规范球队编号在对照表里恰好一行；
- **没有第三条路**。`_captures` 也只给对照表里有的比赛留名单，页里别的比赛读完就丢了。

### 第 1 件：量到的后果

两条路逐场对（新版本，同一个截点、同一批目标比赛，名单用正式运行存下来的那一份）：

| 批次（库） | 出预测的场数 | 带伤停相差不超过 1e-9 的场数 | 对不上的场次 |
| --- | --- | --- | --- |
| `2026-12-13/48855537016-1`（乙库，截点 2026-12-11T21:26Z） | 19 | **14** | `fdorg:558492`（0.00107）、`fdorg:564779`（0.00136）、`fdorg:564785`（0.00113）、`jc:2043420`（0.00109）、`jc:2043427`（0.00087）：意甲 3 场、西甲 2 场 |
| `2026-12-12/48855537016-1`（乙库，截点 2026-12-11T21:26Z） | 14 | **11** | `fdorg:564784`（0.00099）、`jc:2043409`（0.00097）、`jc:2043410`（0.00206）：西甲 2 场、意甲 1 场 |
| `2026-12-11/48535204612-1`（乙库，截点 2026-12-10T12:14Z） | 18 | 15 | `jc:2043352`、`jc:2043359`、`jc:2043390`：**反方向，不归本单**（见下） |
| `2026-12-11/48535204612-1`（甲库，名单按当时规矩重新冻结） | 18 | 18 | 无 |

- 12-13 那一批的 5 场：正式运行的冻结文件里 `identity_path` 都是 `read_time`（名单 2026-12-11 18:57Z 采到，两队各 3–7 人）；
  乙库里对应的接口比赛（1550233、1570489、1570484、1550229、1550232）不在对照表里，伤停行也没挂比赛；回放返回 `fixture_identity_missing`。
  不带伤停、或者两条路喂同一份冻结名单时，19 场最大相差 0。
- 反方向的 3 场（乙库 12-11 批）：当时每天的程序认不出球队（`read_time_team_identity_missing`），名单没用上；乙库是之后的库，对照表里已经有了这几场，回放读到了名单（全部存档里这一类共 10 场 47 对，见下一节）。
  这是 T184 范围第 2 条已经写明的事（回放用最新的对照表，报告里有那句话和场数），**本单不动**。
- 往期存档（177 份冻结文件、205 场，每场按最后一次冻结算）：`index` 69、`index+read_time` 44、`read_time` 26、`direct` 2、联赛没有伤停来源 58、`read_time_team_identity_missing` 5、`fixture_absent_from_capture` 1。
  `read_time` 按业务日：12-05 2 场、12-11 15 场、12-12 3 场、12-13 5 场、12-14 1 场。
- 比赛踢完以后这个缺口自己会合上：乙库 12-11 批里当时走 `read_time` 的 7 场、`index+read_time` 的 6 场，现在回放读到的名单和冻结文件全部一样。
  已踢完、回放认不出伤停来源比赛的 562 场（开球不早于 2026-11-05，截点 2026-12-10T12:14Z），让每天那条路自己的读法各读一遍，读到名单的 **0 场**。
- 所以：每天的预测不受影响；最后一次回放的目标比赛（都踢完了）量到的影响是 0 场。
  受影响的是「赛前同一批、两条路对一遍」这项检查（体检命令 `--paths`、换上之前的核对）：没进对照表的比赛每批会有几场对不上，真毛病混在里面看不出来。

### 第 1 件：全部存档逐场对（所有者 2026-12-13 定的验收口径）

数据：乙库（数据提交 `41f9868f`）和同一个提交里的存档：177 份冻结文件、61 班（业务日 2026-12-02 到 12-14），按「哪一班 × 哪一场」拆开是 1,874 对、205 场。程序：#416 的头提交 `0fd9a14d`。数法见「怎么交」。

| 结果 | 对数 | 场数（出现过就算） | 说明 |
| --- | --- | --- | --- |
| 两条路相同 | 1,793 | 196 | 其中 577 对：这场在冻结文件里没有可用的页，每天那条路本来就退回回放的读法 |
| 只有每天那条路有名单 | **24** | **9** | 本单第 1 件要修的。冻结文件里都是 `read_time`，回放返回 `fixture_identity_missing` |
| 只有回放有名单（反方向） | 47 | 10 | 不归本单，见下 |
| 两边都有名单，记下的人数不同 | 10 | 2 个编号，是同一场比赛 | 预测不受影响，不归本单，见下 |

（同一场比赛在不同班里结果可能不同，所以场数加起来多于 205。）

- 只有每天那条路有名单的 9 场（开球时间，对数）：`jc:2043409` 西甲（12-12 13:00Z，4 对）、`jc:2043410` 意甲（12-12 14:00Z，4 对）、`fdorg:564784` 西甲（12-12 15:15Z，2 对）、`fdorg:558492` 意甲（12-12 17:00Z，2 对）、`fdorg:564779` 西甲（12-12 17:30Z，2 对）、`jc:2043420` 意甲（12-12 19:45Z，4 对）、`fdorg:564785` 西甲（12-12 20:00Z，2 对）、`jc:2043427` 意甲（12-13 11:30Z，2 对）、`jc:2043437` 英超（12-13 16:30Z，2 对）。
  分在 10 班里：业务日 12-12、12-13 各 4 班（班号 `48766206276-1`、`48784709837-1`、`48849697669-1`、`48855537016-1`），12-14 两班（`48849697669-1`、`48855537016-1`）。
- 往期靠第三条路认的 26 场（按最后一次冻结算）：上面 9 场；另外 16 场两条路相同（回放在乙库里已经认得出这几场，读到的名单和冻结文件一样）；还有 1 场是下面「记下的人数不同」那一场。
- 反方向的 10 场（47 对）：冻结文件里是 `read_time_team_identity_missing`（当时认不出这两队），乙库里回放用后来的对照表认了出来。这场比赛在对照表里那一行的采集时间：
  - 开球以后才有：`jc:2043273` 澳超（12-06 06:00Z 开球，12-09 10:08Z 才有，13 对）、`jc:2043352` 欧罗巴（12-10 17:45Z 开球，12-11 10:44Z，10 对）、`jc:2043359` 欧罗巴（12-10 20:00Z 开球，12-11 10:44Z，10 对）、`jc:2043390` 澳超（12-11 08:40Z 开球，12-11 10:44Z，3 对）；
  - 开球以前有，只是早几班的冻结赶不上：`apif:1636216`、`apif:1636331`、`apif:1636284` 欧罗巴（12-10 00:36Z 才有，分别 1、6、1 对）；
  - 这场自己在对照表里没有行：`apif:1636271`（和 `jc:2043352` 是同一场，1 对）、`apif:1636237`（和 `jc:2043359` 是同一场，1 对）、`jc:2043407` 澳超（12-12 08:40Z 开球，1 对）。
  这一类是 T184 范围第 2 条定的做法（回放用最新的对照表，报告里写明场数），本单不动。每天那条路当时为什么认不出这几支球队、开球以前有没有别的认法，是采集和对照那一头的事，Claude 另查（见「和别的单子的关系」）。
- 记下的人数不同：`apif:1636209` 和 `jc:2043356`（欧罗巴，12-10 20:00Z，同一场比赛的两个编号，共 10 对）。客队 11 人：冻结文件记 11，回放记 10（`absence_history.py` 第 107 行 `_cell` 最多记 10）；两边 11 个球员编号相同。
  模型用人数时本来就最多按 10 算（`model.py` `_absence_count`，`_ABSENCE_LIMIT = 10`），按人算用的是球员编号，所以预测不受影响，只有记进输出的人数不同。本单不动。
- 改完以后应当是多少，写单时先量过：用每天那条路自己的程序（`capture_injury_views`，带 `catalogue_scope`），在乙库上按原来的截点把 177 份冻结文件全部重新冻结一遍。
  回放现在返回 `fixture_identity_missing`、冻结文件里又有可用页的共 27 对：拿重新冻结的结果当作回放走第三条路以后读到的（人数照回放的规矩最多记 10），其余各对照旧，再按上面的数法比：
  - 24 对「只有每天那条路有名单」全部变成相同。这 9 场重新冻结出来的名单，和存档里的冻结文件逐字节相同（只有记「正式模型用没用上」的 `model_used` 一格不同）；
  - 另外 3 对两边照旧都没有名单：`jc:2043263`（12-05 批 `47522188288-1`）、`jc:2043426`（12-13 批 `48849697669-1`、`48855537016-1`）；
  - 原来相同的 1,793 对、反方向 47 对、记下人数不同的 10 对，一对都不变。
  所以改完应当是：相同 **1,817** 对、只有每天那条路有名单 **0**、反方向 47、记下人数不同 10。

### 第 2 件：跨折留用的「近期状态」，和重新算的差浮点数最后一位

- 回放为了省时间，把上一折算过的训练比赛的「近期状态」留给下一折用（`t164_model.py` `_training_form`，键 `("full_form", (shrinkage, opponent_adjusted), match_id)`；这两支队此前的比赛没变就直接取上一折的值）。
- 「技术数据折算进球」是一个联赛赛季一批一起算的（`technical_form.py` `_EarnedSeason.__init__` 调 `model.py` `EarnedGoals.targets`，里面 `_Regression.linear` 是一次矩阵乘法：`(centered / self.scale) @ self.coefficients[1:]`）。
  一次矩阵乘法里，一行乘出来的最后一位，会随这一批总共有多少行而变：同一个环境里用随机数试过，矩阵后面多带几行，原来排在最后 3 行里的行会变，别的行不变，和线程数无关。
  折往后走，这个赛季的比赛变多，上一折排在末尾的那几场，折算值就可能和这一折差最后一位。留用的是上一折的值，重新算得到的是这一折的值。
- 量到的（乙库；除写明的以外都是 #416 的程序，一组 `weighted` 加一组 `lineup`）：

| 量的东西 | 现在的数 |
| --- | --- |
| 连续 3 折（截点 2026-11-15／11-22／11-29），两份缓存都开和都不开，每折输出的 SHA256 | 第 1 折相同；**第 2、3 折不同** |
| 第 2 折「近期状态」，留用的和重新算的（137,407 场训练比赛、274,814 个队次） | **1 个队次不同**：`jc:2042770`（日联赛杯，2026-11-15 08:00Z）客队那一行的 4 个数，差 2.2e-16 |
| 第 2 折按人算的输入，留用的和重新算的 | 逐个相同（#416 新做的那份缓存没有问题） |
| 第 2 折拟合出来的系数 | 最大相差 9.9e-17 |
| 第 2 折目标比赛的比分表（230 场） | `weighted` 9 场、`lineup` 4 场有格子不同，最大 6.9e-17；超过 1e-9 的 0 场 |
| 主干的程序、按人数那种设定、同样两折 | 同样只有 `jc:2042770` 这 1 个队次不同、同样差 2.2e-16（不是 #416 带来的） |
| 按人数那种设定，第 2 折（230 场目标比赛）：接在第 1 折后面算，和什么都不留用、单独算，两份输出按字节比 | **60 场不同**（都是洲际俱乐部赛事；52 场只差随输出记下来的拟合系数，8 场比分表和概率也差最后一位；最大 8.9e-16，超过 1e-9 的 0 场） |
| 回放「不偷看」自查（`_verify_fold`），按人数那种设定，同一折 230 场全部查：正路接在第 1 折后面算（留用上一折的「近期状态」） | 「删掉截点后数据重算」**61 场不一致**；「改赛果」0 场；用到截点之后数据的行数 0 |
| 同上，正路什么都不留用、单独算 | **1 场不一致**（`apif:1603082`，沙职，2026-11-28 14:20Z）；「改赛果」0 场；用到截点之后数据的行数 0 |
| 同上（正路什么都不留用、单独算），换成 `weighted`、`lineup` 两种设定 | 各 **1 场不一致**，就是 `apif:1603082`、同一个数（差 8.9e-16）；非数值的差别 0；用到截点之后数据的行数 0 |
| 主干的程序，同一折，正路什么都不留用、单独算 | 同样只有 `apif:1603082` 这 1 场、同一个数（差 8.9e-16）。直接量到的那一批：沙职 2627 赛季 2026-11 带预期进球数据的那一档，整库的矩阵 184 行，裁到截点 182 行（前 182 行逐行相同）；多出来的 2 行是 `apif:1603044`（2026-11-20 开球）要到 2026-11-23 12:00Z 才可知的技术数据，没有被读，但排在它前面的 `apif:1603074` 主、客两行乘出来的数差了最后一位（输入、系数逐项相同；整库矩阵只取前 182 行再乘，得到的正好是裁库的数） |

- 往下查到的那一个数：`jc:2042770` 的「近期状态」要用日职 2627 赛季在开球那一刻的赛季平均；这个平均在第 1 折（赛季里 140 场）和第 2 折（150 场）里差最后一位，窗口里各场自己的读数相同。直接量到的那一个数（主干的程序）：日职 2627 赛季 2026-11 这一批第 1 折 34 行、第 2 折 44 行，只有 `fd:JPN:20261108:chiba:mito` 客队那一行的折算值不同（差 1.1e-16）；它在第 1 折是最后一行，输入逐项相同，第 2 折的值和单独算的值相同。
- 为什么 #416 之前看不到：主干上按人算的输入和「近期状态」放在同一份缓存里，带按人算的设定时合起来超过 15 万条（`MAX_FEATURE_CACHE_ENTRIES`），每一折整份清空，「近期状态」每折都重算。
  #416 照 T184 第 3 件把按人算的输入挪到单独的一份（`personnel_lru`）、不再每折清空，「近期状态」这一份（13.7 万条）也就留了下来。按人数那种设定、只有一组「近期状态」参数时，主干上本来就是留用的。
- 所以：预测的数值不受影响（差在小数点后第 16 位）。受影响的是两样「按字节比」的检查：
  - T184 第 3 件要的「开不开缓存，回放结果逐字节相同」，现在达不到；
  - 回放自己的「不偷看」自查（`_verify_fold`，T157 第 6 节、T164 第 2.7 节）是拿正路上的结果和删掉截点后数据重算的结果按字节比的：留用上一折的值时，230 场里报 61 场不一致；什么都不留用也报 1 场（主干同样）。两种是同一个来由：一批里多几行、少几行，个别行乘出来的最后一位就变——留用上一折的值是一种「行数不同」，整库比裁库多出截点后才可知的行是另一种。「改赛果」那一项 0 场、用到截点之后数据的行数 0，没有偷看；但照现在这样跑最后一次回放，报告里「不一致」那个数不会是 0；
  - 一折的输出和这个进程之前算过哪几折有关（上表「60 场不同」）。最后一次回放是几个进程分着跑的，同一份输入跑两遍，输出文件的最后一位可能不一样（这一句照代码读的，没有拿多个进程实测）。

## 范围

### 第 1 件：回放补上「读的时候临时认球队」

1. **新版本回放的目标比赛，现有两条路都认不出时，照每天程序第三条路的规矩再认一次。**
   - 只在这些地方生效：新版本（`FULL_METRIC_PROFILE`）、目标比赛、按截点读（`cells(..., mode="cutoff")` 和 `players()`），并且 `_index` 返回的是 `fixture_identity_missing`。
     返回 `fixture_identity_ambiguous`、`fixture_identity_mismatch` 的照旧，不走这条路。
   - 规矩和每天的程序一字不差：
     - 取哪一页：这个联赛赛季每天采的页里，采集时间早于截点的最新一页；同一时刻两页内容不同，认不出；页用不了（不完整、空页、页里有比赛校验不过），认不出。
     - 球队怎么认：只用对照表里**采集时间早于这一折截点**的行学到的「接口球队编号 → 规范球队编号」；换不出、或者一个接口编号对到两个规范编号，认不出。
     - 认哪一场：页里两队都换得出、正好是目标比赛的两队、开球时间和目标比赛相差不超过 3 小时，恰好一场才算。
     - 名单怎么数：和回放现在读「对照表里有的比赛」完全一样（同样的整页校验、同样的人数算法、同样的球员编号）；页的采集时间必须早于开球，并且不晚于截点（T182 第 1 条，照现有 `cutoff` 读法）。
   - 认不出时照旧返回 `fixture_identity_missing`，原因码不新增、不改。
   - 不用球队名字、不做近似匹配、不放宽 3 小时。
2. **规矩只许有一份。**
   - 认页、认球队、认比赛、校验整页这几步，回放和每天的程序必须走**同一段程序**：回放直接调用每天那一段（`InjuryFeatures.build(mode="strict", catalogue_scope=True)` 或它里面的几段），或者把那几段**原样挪**到两边都能调用的地方。不许在回放这边照着另写一份。
   - 为此可以动 `src/zucai/features/injuries.py`，但只许原样挪动、不许改规矩；每天冻结的名单逐字节不变（验收第 2 条有三个真实批次的核对）。
   - 做不到（比如两边的数据结构对不上、挪动会改到每天的结果），停下来在 PR 里说明，由所有者定。
3. **内存和用时守住 T184 第 4 条的线。**
   - 回放连续 3 个周折、带一组 `weighted` 和一组 `lineup` 设定：内存峰值不超过 10 GB，不随折数往上涨（#416 核对时量到 开缓存整轮峰值 6.93 GB，每折跑完 6.62／6.60／6.60 GB；不开缓存峰值 7.12 GB）。
   - 每天那条路的用时和内存不因为本单变差（按人数 902 秒／6.62 GB、`weighted` 986 秒／6.68 GB、`lineup` 967 秒／6.74 GB，核对机器，批次 `2026-12-11/48535204612-1`）。
4. **报告里单独计数。**
   - T164 回放报告里 T184 加的那句「认比赛用的是最新的对照表……」后面多报一个数：目标比赛里靠「读的时候临时认」认出来的有多少场。
   - 每场目标比赛的认法留痕（`identity_receipt` 多一个标记），回放的核对文件里看得到。
5. **同类一起查。** PR 描述里写明：
   - 每天的程序读目标比赛别的输入（首发、球员、教练、赛程、技术数据），有没有哪一样也是「每天有一条路、回放没有」；逐样写结论。
   - `KICKOFF_TOLERANCE`（3 小时）现在在 `features/injuries.py` 和 `t110_absence_pages.py` 各写了一份：改成只留一份，或者写明为什么不用改。
   - 有就一起改，或者列出来说明为什么不用改。
6. **文档。** `docs/ARCHITECTURE.md` 里伤停名单读法那一段补上「回放也有第三条路，规矩和每天的程序同一份」。

### 第 2 件：跨折留用的数，和重新算的一个字节不差

7. **新版本上，一场比赛一个版本的「技术数据折算进球」，只由它自己那一行数据决定。**
   - 单独算、放进任意一批里算、排在这一批的任何位置，得到的数逐字节相同。
   - 只在新版本上改：折算模型的口径是 `FULL_METRIC_PROFILE`（`EarnedGoals.metric_profile`）时才走新的算法。
     现在调用 `EarnedGoals.targets` 的有五处：`technical_form.py` 第 29 行、`t164_context.py` 第 158、227、387 行、`model.py` 第 504 行（行号照 #416 的头提交 `0fd9a14d`）。
     `t164-pre` 也走 `technical_form.py` 那一段（口径是旧的），`t142-v1`／`t148-v1` 走 `model.py` 第 504 行：这两类一个字节不许动。
   - 做法由实现者定。核对机器上用随机数试过（没用项目的数据）：整批矩阵乘法（现在的写法）1,280 种行数组合里有 677 种会让别的行变；
     逐行相乘再相加（`np.einsum("ij,j->i", …)`、`(M * c).sum(axis=1)`、一行一行 `np.dot`）都是 0 种。这只是参考，实现者自己要在测试里证明。
   - 不许靠四舍五入、不许靠改比较办法、不许靠给「按字节比」加容差。
   - 真做不到、要放宽哪一处比法时：先停下来，在 PR 里写明放宽哪一处、为什么放宽以后「不偷看」的证明照样成立（截点之后的数据一行都没读、改赛果照样查得出来），交所有者定；所有者没点头，不许放宽。
8. **回放留用的和重新算的，逐字节相同；一折的结果和这个进程之前算过哪几折无关。**
   - 连续多折，带跨折缓存和每折全部重算，每一折全部目标比赛的输出逐字节相同。按人数、`weighted`、`lineup` 三种设定都要。
   - 同一折，不管这个进程之前把前面几折都算过、只算过其中一折、还是什么都没算过，输出逐字节相同。
     （最后一次回放是几个进程分着跑折的，`t164_replay.py` 第 1124 行 `ProcessPoolExecutor`，每个进程各留各的缓存，哪个进程接哪一折看当时谁空；照代码读的。
     所以现在同一份输入跑两遍，输出的最后一位可能不一样；中途停下再接着跑也一样。）
   - 回放自己的「不偷看」自查，不管缓存留不留用，不一致的场数都是 0。
   - 缓存照旧留用，不许靠每折清空来过：#416 做好的按人算那份缓存（`personnel_lru`）的规矩不动，命中数不变；
     第 2、3 折的用时不许退回去（#416 核对时留用是 46 秒／52 秒，全部重算是 732 秒／740 秒）。
9. **同类一起查。** PR 描述里逐处写结论：
   - 新版本里凡是「算出来以后被跨折留用、或者被拿去按字节比」的数，有没有哪一个会随同一批里别的行变。至少查这几处：
     `model.py` 里 `_Regression.linear` 的每一处调用（第 223、247、750、832 行）和 `_AbsenceFit.adjustment`（第 658–660 行）；
     `t164_players.py` 第 406–410、985 行；`technical_form.py`、`same_level_form.py`、`t164_model.py`、`t164_context.py`、`absence_history.py` 里别的整批运算。
   - 跨折留用的每一份缓存各写一句「留用的值为什么一定和重算的逐字节相同」：`full_form`、`personnel_lru`、
     组件缓存里的 `player_snapshot`／`player_rows`、按月拟合的折算模型（`earned_models`）、`_earned_season`、`_technical_opponent`。
   - 有就一起改，或者列出来说明为什么不用改。

## 不做

- 不改每天冻结名单的规矩和结果；不改采集、入库、对照这一头（T186、T187）。
- 不改回放「用最新的对照表认比赛」这条（T184 范围第 2 条）；反方向那 10 场（全部存档 47 对）不归本单。不改回放记人数最多记 10 的规矩（预测不受影响，见「现状」）。
- 不让训练行（`mode="training"`、`training_players`）走这条路（理由见「认伤停名单的地方，全部列出来」）；不改训练和目标比赛读名单的时间规矩（T182 第 1、2 条）。
- 不放宽回放「不偷看」自查的比法（照旧按字节比）；不给任何「按字节比」的检查加容差；不靠每折清空缓存来过。真要放宽，照范围第 7 条先写理由、交所有者定。
- 不改旧版本的回放和两条实验线（赛前事实、T38 伤停实验）的读法。
- 不改旧版本（`t142-v1`／`t148-v1`、`t164-pre`）的任何结果；不改正式指针；不出 `t164-v1` 的参数文件；不跑最后一次回放（那是 T164-4）。
- 不改体检命令（T185）的文件；它报的数会跟着变，那是对的。
- 不用赔率、收盘价或任何市场信息；目标比赛不用截点之后的数据；BET 保持禁用。开发环境不发真实请求，测试只用 `data/fixtures/` 里的离线样本。

## 验收标准

1. **测试（离线，Codex）**
   - 一场目标比赛不在对照表里、也没有直接挂的伤停行；截点前采的那一页里有它，两队的接口编号在截点前的对照表行里都学得到：新版本回放读到名单，人数和球员编号跟每天冻结的名单相同，两条路相差不超过 1e-9。
   - 下面每一种都读不到，返回 `fixture_identity_missing`，而且每天的程序在同样输入下也没取得名单（两边一起断言）：
     - 球队的对应只在截点**之后**采的对照表行里才有；
     - 一个接口球队编号对到两个规范编号；
     - 页里有两场都对得上；
     - 开球时间差 3 小时零 1 秒；
     - 那一页的采集时间晚于截点，或者晚于开球。
   - 现有两条路认得出的比赛，认到的还是原来那一场、读到的还是原来的名单。
   - 训练行（`mode="training"`、`training_players`）不走这条路：同样的输入，训练行照旧读不到。
   - 旧版本（`t148-v1`、`t164-pre`）读到的内容不变；每天冻结的名单在现有测试下逐字节不变。
   - 报告里多出来的那个数：构造一折，靠临时认认出来的目标比赛 1 场，报告里是 1。
   - 第 2 件，折算值不随批次变：同一行数据，单独算、放进行数从 1 到 64 的批里算、排在最前／中间／最后三行里算，逐字节相同。
     PR 里写明这条测试在改之前的程序上跑的结果（哪几种行数会失败）；Claude 合并前在核对机器上重跑一遍：改前失败、改后通过。
   - 第 2 件，留用和重算：构造连续三折、同一个联赛赛季每折多出几场带技术数据的比赛（其中要有「技术数据在这一折截点之后才可知」的比赛），带跨折缓存和每折重算，
     三折的全部输出逐字节相同（按人数、`weighted`、`lineup` 各一遍）；第 3 折在「前两折都算过／只算过第 1 折／什么都没算过」三种情况下输出逐字节相同；
     回放自查在缓存留用和不留用时都报 0。
   - `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。
2. **合并前核对（Claude，断网，数据分支副本）**，结果贴在 PR 上：
   - **该变的**：
     - **全部存档逐场对**（乙库和同一个提交里的 177 份冻结文件，1,874 对，数法见「怎么交」）：「只有每天那条路有名单」从 24 对（9 场）变成 **0**，这 24 对改后两边相同；「两条路相同」从 1,793 对变成 **1,817**。
     - 乙库批次 `2026-12-13/48855537016-1`：两条路带伤停相差不超过 1e-9 的场数从 14 变成 **19**；那 5 场回放读到的人数、球员编号和冻结文件相同。
     - 乙库批次 `2026-12-12/48855537016-1`：从 11 变成 **14**；那 3 场回放读到的人数、球员编号和冻结文件相同。
     - 第 2 件，乙库连续 3 折（截点 2026-11-15／11-22／11-29，一组 `weighted` 加一组 `lineup`）：两份缓存都开和都不开，每折输出的 SHA256 相同的折数从 1 变成 **3**。
     - 第 2 件，同样的第 2 折：「近期状态」留用的和重新算的，不同的队次从 1 变成 **0**；比分表有格子不同的场数从 9／4 变成 **0／0**。
     - 第 2 件，按人数那种设定、同样两折：不同的队次从 1 变成 **0**；第 2 折接在第 1 折后面算和单独算，输出字节不同的场数从 60 变成 **0**。
     - 第 2 件，回放自查（同一折 230 场全部查，按人数那种设定）：「删掉截点后数据重算」不一致的场数，正路留用上一折时从 61 变成 **0**，不留用时从 1 变成 **0**；
       `weighted`、`lineup` 两种设定、正路不留用时，各从 1 变成 **0**。「改赛果」还是 0 场，用到截点之后数据的行数还是 0。
     - 第 2 件，第 3 折（截点 2026-11-29，一组 `weighted` 加一组 `lineup`）换三种算法——这个进程前两折都算过、只算过第 1 折、什么都没算过——输出的 SHA256 三个相同。
       （现在：前两折都算过的和不带缓存单算的不同，见「现状」；「只算过第 1 折」这一种改前没有量，改后量。）
   - **不许变的**：
     - 全部存档逐场对：原来相同的 1,793 对，改后逐对还是相同（逐对比，不只比总数）；反方向还是那 47 对（10 场，逐场同「现状」）；记下人数不同的还是那 10 对。
     - 合并前核对时，Claude 再用当时最新的数据分支库，把到那时为止的全部存档按同一个数法对一遍：「只有每天那条路有名单」必须是 0；新出现的反方向逐场写明这场在对照表里那一行的采集时间。不是 0 就停下来逐场查原因，报所有者。
     - 乙库批次 `2026-12-11/48535204612-1`（正式运行存下来的名单）：还是 15／18，对不上的还是 `jc:2043352`、`jc:2043359`、`jc:2043390`。
     - 甲库同一批（重新冻结名单）：还是 18／18。
     - 上面每一批：原来对得上的场次，回放读到的名单一格不变；不带伤停、喂同一份冻结名单时最大相差还是 0。
     - 训练语料：乙库截点 2026-12-10T12:14Z，训练场数 138,079、伤停「有名单」的训练行主队 13,476、客队 13,522，都不变。
     - 历史比赛清点（甲库，截点 2026-12-10T17:30Z，2023-03 以后 54,285 场）：认得出的比赛和 T184 合并后相同；靠临时认新认出来的逐场列出（量到的预期是 0 场或极少）。
     - 每天冻结的名单：三个真实批次（`2026-12-11/48535204612-1`、`2026-12-12/48855537016-1`、`2026-12-13/48855537016-1`）主干和 PR 各重新冻结一遍，逐字节相同。
     - `t148-v1`：三个真实批次主干和 PR 逐字节相同；`t164-pre` 一个批次逐字节相同。
     - 第 2 件，新版本的预测：三个真实批次（上面三批）改前改后逐场相差不超过 1e-9（只许动最后几位）；超过的逐场列出并说明。
     - 第 2 件，缓存命中数：连续 3 折按人算的输入命中／没命中还是 53,426／53,426、107,019／171、107,419／267。
     - 第 2 件，用时：连续 3 折带缓存，第 1 折不超过 1,050 秒（现在 870 秒），第 2、3 折每折不超过 120 秒（现在 46／52 秒）。
   - 回放连续 3 折（一组 `weighted` 加一组 `lineup`）内存峰值达到范围第 3 条的线；每天那条路三种设定各量一次，用时比改前多出不超过 90 秒、内存峰值不超过 10 GB。
   - 按人算的两种算法（`weighted`、`lineup`）各对一批：两条路相差不超过 1e-9 的场数，和按人数时相同。
   - 没有读赔率字段；目标比赛用到截点之后数据的行数为 0；临时认用到的对照表行，采集时间全部早于截点（逐场列出最晚的一行）。
3. **合并后验收（Claude）**
   - 合并后下一班正式运行各步成功、每场都有预测，正式模型版本和参数哈希不变，冻结名单的写法没变。齐了发回执。
   - 合并后头三个有 `read_time` 比赛的批次，用体检命令 `--paths` 各对一遍：对不上的场次只剩反方向那一类（逐场写明原因）；这三班的冻结文件也按「全部存档逐场对」的数法对一遍，「只有每天那条路有名单」是 0。结果记任务表。

## 和别的单子的关系

- **T184（#416）**：本单第 1 件补它第 1 件漏掉的那条路，第 2 件补它第 3 件「开不开缓存逐字节相同」那一句；T184 任务单的更正见该单文末「更正（Claude，2026-12-12）」。本单在 #416 合并之后开工。
- **T185（体检命令）**：不改它的文件；合并后验收用它的 `--paths`。
- **每天那条路当时认不出球队（反方向那 10 场）**：不归本单。为什么对照表那一行来得晚（4 场在开球以后才有）、开球以前有没有别的认法，Claude 另查，查清后列进上线前要修完的清单，由所有者定。
- **T186、T187**：互不影响（不改同一批文件）。
- **最后一次回放（T164-4）**：所有者定的顺序是最后一批修完再跑；本单算最后一批里的一张。最后一次回放的报告里「抽 200 场……不一致」那一句必须是 0（T164 第 2.7 节已有）；本单第 2 件保证它不会因为留用缓存、或者因为整库比裁到截点的库多出几行而报出不一致。
- **T170（#388）**：照旧等 T164-4 换上之后。它也改 `model.py`、`t164_model.py`、`t164_context.py`，合并主干时要带上本单的改动；
  它验收里按字节比的两条（「四选一定成不用时，比分表和概率与 t164 逐字节相同」「独立截断副本上重算，输入逐字节不变」）同样靠本单第 2 件。

## 附：全部存档逐场对的脚本（Claude 写单时用的，断网、只读）

用法：`python -I roster_all.py <源码目录 src> <还原的库 zucai.db> <存档 forecasts 目录> <输出 json> [只看哪一批，可省]`。
在乙库和同一个提交的存档上跑完 137 秒，结果就是「现状」里那张表。它调的是回放和每天那条路实际调的函数；实现时这几个函数改了参数，照着改调用，数法不变。

```python
"""roster_all.py <src dir> <db> <forecasts dir> <out json> [batch filter substring]

Read-only, offline. For every archived frozen injury file (forecasts/<day>/<run>/absences.json) and every
match in it, compare the injury inputs of the two paths of the new model (FULL_METRIC_PROFILE):

  daily  : t164_context.full_targets(..., frozen_absences=frozen) -> the frozen file via
           t164_context._full_frozen_absences (counts and per-player roster), exactly as t164_daily does;
           when the frozen page is unusable the daily path falls back to the replay reader (same as replay).
  replay : AbsenceHistory(full).cells(row, cutoff+1ns, mode="cutoff") for counts (as full_targets) and
           AbsenceHistory(full).players(fixture, cutoff+1ns) with PlayerHistory._members for the roster
           (as t164_players for targets).

Per side: listed flag, missing_n, player-ID set. No model fit, no network.
"""

import collections
import glob
import json
import os
import sqlite3
import sys
from types import SimpleNamespace

src, db, arc, out = sys.argv[1:5]
only = sys.argv[5] if len(sys.argv) > 5 else None
sys.path.insert(0, src)

from pathlib import Path  # noqa: E402

import pandas as pd  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from zucai.predict.base import utc  # noqa: E402
from zucai.predict.goal_pricing.absence_history import SIDES, AbsenceHistory  # noqa: E402
from zucai.predict.goal_pricing.history import _read_fixtures, _read_links, load_corpus  # noqa: E402
from zucai.predict.goal_pricing.national_targets import route_national_target  # noqa: E402
from zucai.predict.goal_pricing.t164_context import _full_frozen_absences  # noqa: E402
from zucai.predict.goal_pricing.t164_players import PlayerHistory  # noqa: E402

NS = pd.Timedelta(nanoseconds=1)
path = Path(db).resolve(strict=True)
uri = path.as_uri() + "?mode=ro&immutable=1"
engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
with Session(engine) as session:
    session.connection().exec_driver_sql("PRAGMA query_only=ON")
    reader = AbsenceHistory.read(session, root=path.parent, with_players=True).full
    pfix = _read_fixtures(session)
    plinks = _read_links(session, pfix)
engine.dispose()
links = collections.defaultdict(list)
for left, right, seen in plinks:
    links[left].append((right, seen))
    links[right].append((left, seen))
members_of = SimpleNamespace(_fixtures=pfix, _links=links, full_metrics=True)
corpus = load_corpus(db, with_absences=False)
print("loaded", flush=True)


def norm_ids(value):
    if value is None:
        return None
    return tuple(sorted(int(x) for x in value))


rows, files = [], sorted(glob.glob(os.path.join(arc, "*", "*", "absences.json")))
if only:
    files = [f for f in files if only in f]
for f in files:
    doc = json.load(open(f, encoding="utf-8"))
    items = doc["matches"]
    items = list(items.values()) if isinstance(items, dict) else items
    cutoff = utc(doc["as_of_utc"])
    batch = f.split(os.sep + "forecasts" + os.sep)[1].rsplit(os.sep, 1)[0]
    for item in items:
        mid = item["match_id"]
        rec = dict(
            batch=batch,
            match_id=mid,
            as_of=doc["as_of_utc"],
            path=item.get("identity_path"),
            frozen_reasons={s: (item.get(s) or {}).get("reason_code") for s in SIDES},
            frozen_page=(item.get("page") or {}).get("collected_utc"),
        )
        fixture = corpus.fixture(mid)
        if fixture is None:
            rec["outcome"] = "not_in_corpus"
            rows.append(rec)
            continue
        target, _route = route_national_target(fixture, corpus._fixtures)
        target = dict(target, kickoff_utc=utc(target["kickoff_utc"]))
        rec.update(league=target["league"], kickoff=str(target["kickoff_utc"]))
        cells = reader.cells(target, cutoff + NS, mode="cutoff")
        members = PlayerHistory._members(members_of, target, cutoff)
        ids, pcells = reader.players(dict(target, member_ids=members), cutoff + NS)
        replay = {}
        for i, side in enumerate(SIDES):
            c = cells[f"{side}_absence"]
            replay[side] = (
                bool(c["listed"]),
                c["missing_n"],
                norm_ids(ids[i]) if c["listed"] else None,
            )
        rec["replay_reason"] = sorted({str(cells[f"{s}_absence"]["reason"]) for s in SIDES})
        rec["replay_players_listed"] = [bool(pcells[f"{s}_absence"]["listed"]) for s in SIDES]
        daily_target = _full_frozen_absences(dict(target, **cells), item, cutoff)
        if "absence_roster" not in daily_target:
            rec["daily_source"] = "replay_reader"  # frozen page unusable: daily path reads the same reader
            daily = replay
        else:
            rec["daily_source"] = "frozen"
            daily = {}
            for side in SIDES:
                c = daily_target[f"{side}_absence"]
                daily[side] = (
                    bool(c["listed"]),
                    c["missing_n"] if c["listed"] else None,
                    norm_ids(daily_target["absence_roster"][side]) if c["listed"] else None,
                )
        rec["daily"] = {s: list(daily[s]) for s in SIDES}
        rec["replay"] = {s: list(replay[s]) for s in SIDES}
        same = all(daily[s] == replay[s] for s in SIDES)
        if same:
            rec["outcome"] = "same"
        else:
            dl = any(daily[s][0] for s in SIDES)
            rl = any(replay[s][0] for s in SIDES)
            if dl and not rl:
                rec["outcome"] = "daily_only"
            elif rl and not dl:
                rec["outcome"] = "replay_only"
            else:
                rec["outcome"] = "both_listed_differ"
        rows.append(rec)

by_batch = collections.defaultdict(collections.Counter)
for r in rows:
    by_batch[r["batch"]][r["outcome"]] += 1
last = {}
for r in rows:
    if r["match_id"] not in last or last[r["match_id"]]["as_of"] <= r["as_of"]:
        last[r["match_id"]] = r
summary = dict(
    files=len(files),
    pairs=len(rows),
    outcomes=collections.Counter(r["outcome"] for r in rows),
    distinct_matches=len(last),
    distinct_outcomes=collections.Counter(r["outcome"] for r in last.values()),
    distinct_by_path=collections.Counter(f'{r["path"]}|{r["outcome"]}' for r in last.values()),
    pairs_by_path=collections.Counter(f'{r["path"]}|{r["outcome"]}' for r in rows),
)
print(json.dumps(summary, ensure_ascii=False, indent=1, default=str))
json.dump(
    dict(summary=summary, by_batch={k: dict(v) for k, v in by_batch.items()}, rows=rows),
    open(out, "w", encoding="utf-8"),
    ensure_ascii=False,
    indent=1,
    default=str,
)
```
