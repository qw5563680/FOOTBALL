# T263-3 裁判进新模型：甲先把名字存下来，乙再拿去算

## 来源

- 所有者 2026-12-31 20:05（频道转达，服务器抄下的原话）：「告诉经理和审查，裁判还是要放」。裁判本来就在 12-28 21:18 点过头的那一包里，见 [T263](T263-in-store-inputs-for-new-model.md)。
- 小毛病清单 C157：Claude 12-31 量过一种看法（同一个裁判吹的比赛，进球、主胜是不是偏多），16,784 场老比赛，和把裁判名字打乱没有差别，当时建议不放。审查窗口换了一种看法（一场比同赛事多给几张黄牌），22,309 场老比赛，看不出变好，也看不出变差，每场平均动不到 0.1 个点，照这个放稳当，见 [#228 的评论](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8253616103)。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：乙装上以后，新模型知道这场的裁判平时一场比同赛事多给几张黄牌；开球以前名字没出来的，照「不松不紧」算。甲自己不多知道，只把名字存成能查的样子。

## 大白话

裁判是谁，接口的赛程页上本来就写着。咱们的程序没读这一格，名字只躺在原样留底的文件里，要用就得把几百个留底的包翻一遍。分两步：

1. **甲（这一次写）**：每天问来的页，顺手把裁判的名字记下来；以前存着的三千多页也读一遍，把老比赛的名字补上。
2. **乙（下一次补进这张单子）**：拿名字去算这个裁判一场比别人多给几张黄牌，放进新模型。要等 [#629](https://github.com/qw5563680/FOOTBALL/pull/629)（新模型加转会）进主干。

甲不多问接口，不花钱，每天的预测一个数不变。

## 怎么交

| | 做什么 | 分支 | PR 标题 | 什么时候开工 | 合并以后 |
| --- | --- | --- | --- | --- | --- |
| **甲** | 把名字存下来 | `codex/T263-3-referee-names` | `【AI交接】T263-3 甲: 裁判的名字存下来` | 单子进主干就能 | 派一班 `operation=daily` 确认，可以和别的共用 |
| **乙** | 放进新模型 | `codex/T263-3-referee` | `【AI交接】T263-3: 新模型加裁判` | #629 和甲都进主干，乙的细则补进来 | 到时候写 |

- 审查：DeepSeek；合并前核对：核对窗口。甲不改工作流文件，不碰 `data/`，**能整个退回**：名字放在审计文件里，老程序还原、再导出时十三个文件原样带着（拿主干的程序试过）。
- 最好在补国内、国际那些老比赛（T197-2 第四步、T279 第四步）以前装上，问来的页当场就记。装晚了也不丢：那些页会存进留底，补旧那一步读得回来。
- 甲、乙都要在大考的试跑以前装好；试跑和真跑中间别合。

## 现状（主干 `862921632c01937fbff42d9e246bc87cd52d9ae0`，数据 `bbdab5bf44597d0ee2ba04572e2c9085160a51a5`）

- 赛程页每场有 `fixture.referee`，就是一段文字，没有编号。`sources/api_football.py` 第 489 行的 `parse` 没取它。
- 每天问来的页是全世界的，`parse` 只留 `daily_provider_config` 里那 15 个赛事（日职、韩职、澳超、瑞超、挪超、芬超、丹超、美职、中超、欧罗巴、欧协联、德乙、荷乙、沙职、欧国联）。五大联赛、荷甲、葡超、欧冠、英冠、法乙、巴甲的比赛不从这一页入库，可它们的裁判就写在这同一页上，多半开球以前就有：所以要照「登记了的赛事」记，不能照「这一页要入库的赛事」记（审查窗口 01-01 看出来的）。
- 存着的页在两处：存档里的整季页 860 页；长期附件库 253 个包里的 2,456 页。合起来 3,316 页、381,568 场次，写着名字的 223,898 场次，没写的 157,670 场次。去掉同一场的重复写法，存下来是 173,040 行、167,729 场，一共 9.0 MB，最大的一份 1.05 MB。多出来的大多是 T197-2 那 241 个赛事：登记了、页也存着，比赛还没导。
- 写法不统一：3,695 场前后不止一种，例如先写「M. Orellana」，第二天写「Manuel Jesus Orellana Cid, Spain」，再过一天又写回「M. Orellana」。
- 2023 年以来踢完的 63,939 行比赛（同一场几个来源各算一行），51,626 行有名字：

  | 有名字的 | 赛事 |
  | --- | --- |
  | 九成六以上 | 英超、西甲、德甲、意甲、法甲、荷甲、葡超、欧罗巴、欧协联、美职、日职、韩职、中超、澳超、沙职、解放者杯等 |
  | 九成上下 | 荷乙 91%，日乙 93%，韩职K2、挪甲 94%，英甲 95% |
  | 六成多到八成多 | 欧冠 88%，巴西杯 81%，日联赛杯 79%，瑞典杯 77%，西国王杯 69%，荷兰杯 68%，法国杯 66% |
  | 接口自己多半没写 | 英足总杯 17%，韩国杯 20%，挪威杯 26%，葡萄牙杯 28%，国际友谊赛 31%，日天皇杯 57% |
  | 库里还没有接口编号 | 巴甲 0，英冠 5%，法乙 8%：队名大单批了、T256 把编号问来以后，自己就有 |

- 开球以前有没有，看赛事：2026-11-15 到 12-30 踢完、有接口编号的 1,555 场，871 场开球以前就有名字。五大联赛、荷甲、葡超、欧冠、欧罗巴、欧协联、欧国联、德乙、德丙、葡甲、挪超几乎场场有（英超 80 场里 79 场，欧冠 34 场全有），日本、韩国、沙特、英甲几乎没有。

## 范围（甲；参考改法见附一、附二，可以直接用）

1. **新文件 `src/zucai/referees.py`**：存和读。
   - 十二份 `state/audit/apif_referees_jan.csv` 到 `apif_referees_dec.csv`，按开球那天（UTC）的月份分，不分年份。存档只认字母的文件名，不能带年月数字；分十二份，每天只重写一两份小的。
   - 三列：来源比赛编号、采集时刻（UTC，写到微秒）、页上的写法（空白收成一个空格，别的一个字不改）。同一场同一种写法只留头一次看到的时刻；写法变了另加一行，旧行不动。
   - `read_referees(folder)` 给出每场看到过的写法，先看到的在前；比赛改到别的月份时两份里都有行，读成一串。乙就用这一个。
2. **每天的页**：`sources/apif_command.py` 在记没认上的比分之后（第 201 行）调 `record_referees`，把这一页的原件给它。登记了的赛事都记，不只是从这一页入库的那 15 个。`ApiGame`、`parse` 不动。出错只写日志，比赛照常入库。
3. **新文件 `src/zucai/referee_backfill.py`**：把存着的页读一遍，每份内容只读一次。
   - 先读存档里的整季页；再照点球补旧列好的包清单（`apif_shootout_packages.csv`）和 `apif_fixture_index`，把长期附件库里接口的赛程页全读一遍，不只读给比赛定过轮次的那一页：同一天的页一班一班重问，名字多半是后来几页才写上的。
   - 取包只在 GitHub Actions 的 `apis` 作业里做，走公开地址，不带令牌，不占接口次数。每包最多 60 秒，合起来最多 5 分钟；没读完的、取不到的、取来和清单对不上的包，这一班跳过，下一班再取。
   - 看过的页记在 `state/audit/apif_referee_sources.csv`，列和 `apif_round_sources.csv` 一样。存档里没有配套采集记录的、和采集记录对不上的，还有读不开的页，也记一行，写明原因，不再读。一页里有几场写了名字、几场没写，都记数。
   - **只有一种再读一遍**：读的时候一场登记了的比赛都没有，后来那个赛事登记了、有比赛从它导进来。不然 T279 那 107 页会先被空读掉，登记以后名字就没了。
   - 整个补旧出错只写日志，当天那条链照常往下走。
4. **`cloud_feeds.py`**：导出前紧跟点球补旧（第 1888 行那一段）调一次；还原老存档时把这十三个文件一起清掉（第 834 行后面）。
5. **文档**：`docs/ARCHITECTURE.md`、`docs/DATA_SOURCES.md` 各加一段（附一里有）。
6. **测试**：新文件照附二。旧测试改两条：`tests/test_t68_evidence_generation.py` 的 `test_cloud_identity_evidence_entry_persists_only_small_artifacts`，它把「采集以后会多出来的登记文件」写死成两份，现在是三份；`tests/test_t217_shootout_packages.py` 里数下载次数的那一句，2 改成 3（点球取一次、裁判再取一次）。

## 不做（甲）

- 不把名字认成同一个人，不算黄牌，不进任何模型：那是乙。
- 不多问接口；不进数据库、不加表（加了表，旧程序读不了新存档，就不能整个退回了）。
- 不改名字的写法，不删旧写法。
- 不碰赔率；BET 保持禁用；开发环境不发体育接口的请求。

## 写单时查过的三样

1. **会不会改到同一个文件**：拿附一、附二叠在主干上，和开着的 #629、#636、#639、#640、#642、#644、#645 一张一张试并，都合得上。#642 也改 `cloud_feeds.py`，不是同一段。
2. **数法一不一样**：「场次」是一页里的一场，同一场在几页里出现就算几次；「行」是存下来的一行；「场」照接口比赛编号数。
3. **拿不拿得到同一份数据**：测试用现有的样本和假包就够。真补旧由核对窗口在副本上跑（只下本项目自己仓库公开的附件）。

体检命令不用跑：甲不动模型，也没有一处预测读这些文件。

## 验收标准（甲）

**甲一、Codex 交审时**

1. `tests/test_t263_referees.py` 全过（13 条）；下面这几份一起贴结果：`tests/test_t68_evidence_generation.py`、`tests/test_t217_shootout_packages.py`、`tests/test_t215_shootout_points.py`、`tests/test_apif_ingest.py`、`tests/test_cloud_feeds.py`、`tests/test_t237_new_teams.py`。整套看自动检查；`ruff check src tests`、`ruff format --check src tests` 不报错。
2. PR 里写明：和附一、附二不一样的地方，每处为什么；改过的旧测试只有「范围」第 6 条那两条。

**甲二、合并前核对（核对窗口）**

1. 拿最新一份存档还原，当天那一批的正式预测，主干和 PR 逐字节一样。
2. 在副本上真跑一遍补旧（只下本项目公开的附件）：数据 `bbdab5bf` 上是 3,316 页、223,898 场次有名字、173,040 行；换了更新的数据，多出来的说得清。再跑一遍，0 页、文件一个字节不变。
3. 随便挑五场，名字和采集时刻跟原件上写的一样。
4. 用主干的程序还原带着这十三个文件的存档、再导出：文件都在，一个字节不变（脚本 `trial-scripts/T263-3/store/old_carries.py`）。
5. 把参考改法逐处改坏，每一种都有测试抓住（审查窗口照这一版改坏 44 处，全抓住；Claude 的脚本 `trial-scripts/T263-3/store/breaks1.py` 是照头一版写的，35 处里还对得上 26 处）。
6. 对着头提交写明「可以合并」「每天的预测没变」。

**甲三、合并以后（Claude）**

1. 确认那一班：日志有「裁判名字补旧：… 页」，页数、行数和核对窗口的说得通；接口请求次数和平常一样；存档的文件清单里有这十三个文件；预测照常出，正式模型的版本、参数指纹不变。
2. 再下一班：补旧只读新来的页；当天的页上写了名字的比赛，当天就存下来。

## 没试过的

- GitHub 的机器上要多少秒，没量过；在审查窗口和 Claude 自己的机器上各跑过一遍，连下载 88 到 142 秒、内存最多 280 MB，数一个不差。五分钟的上限只在测试里用假钟试过：头一班读不完的，下一班接着读，所以头一两班的采集最多晚五分钟。
- 以后每班多取上一班那一包；107 页那么大的一包量过是 1.5 秒。
- 平常一天多花的时间：一张整季页（380 场）约 0.3 秒，一张当天的页约 0.02 秒，照这个推，每班多不到一分钟。

## 乙要做什么（细则等 #629 进主干再补）

怎么放才稳，审查窗口量过，照它的来（上面那条评论）：

- **一个数**：这个裁判以前一场比同一赛事多给几张黄牌。同一赛事的平均拿最近一年的，场数少的往零里收（除以「场数＋12」），只用截点以前踢完的比赛。黄牌先数比赛事件，没有事件的再用统计页。
- **学两样**：两边进球一起多还是少，主队那边多还是少。杯赛、欧战场次少，借联赛学出来的。
- 不知道是谁、头一回见的裁判，写 0，就是「不松不紧」。**不带「有没有名字」的标记**：带上以后，把名字打乱了也显得「有用」，是假的。
- 同一个人的几种写法先认成一个：同一个国家、名字头一个字母一样、姓对得上，从没在同一天吹过两场，只有一个人对得上才合。
- 要预测的那一场，只认开球前、截点前那一页上写着的名字；老比赛的名字是后来补的，和别的补采资料同一个钟。五大联赛、欧冠这些，自己那一行没有接口编号，要从 `apif_fixture_index` 找。
- 不放的：点球（个别场会动到 18 个点）；犯规（和黄牌是一回事）；这个裁判以前吹的比赛进球多不多、主队赢不赢、平不平（都是碰巧）。
- 大考每周一 08:00 切段，那时候有名字的比赛是 0 场，正式成绩里用不上。照 T259 的写法另加一行「只给看、不算数」，不另设「单独拿掉它」那一轮。报告照实写：程序学出来多大、开球前知道是谁吹的有几场、「不算数」那一行差多少。
- 量到的大小：22,309 场，一场平均动 0.08 个点，最多 0.75 个点，首选换 15 场（最近一年 11,064 场里）。
- 顺手带上 #625 漏的那条测试（[评论 8253470857](https://github.com/qw5563680/FOOTBALL/pull/625#issuecomment-8253470857)）。

## 以后要补

- 赛程页上的球场、城市，和裁判在同一格旁边，这张没取。要用的时候再说（中立场那张表现在用别的办法）。
- 接口自己多半没写裁判的那几个赛事（英足总杯、挪威杯这些），要从别处补得先问所有者，这张不补。

## 附一 甲的参考改法（程序、文档、改过的那两条旧测试；389 行，SHA-256 `75d63a1f6c032a53ab9730442626546dcdcff7e828ebaab34cc1e29cd7b733aa`）

照主干 `862921632c01937fbff42d9e246bc87cd52d9ae0` 做的，头一版是 Claude 写的，审查窗口 01-01 改成现在这样。存成 `one.patch` 以后 `git apply --index one.patch`；加上附二，整棵树是 `b316622f2d37c0e6542c2fa1d212875e4ff67e91`。主干往前走了、贴不上的，用 `git apply --3way`。

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index d3b2e34a73..cebdc4ca66 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -723,6 +723,24 @@ T218-1 在同一行加可空整数 `season`。接口页赛事和本行一致才
 
 非空表单独导出到 `state/match_shootouts.jsonl`，还原和身份核对都检查列、行数、SHA256 和外键。没有这块的旧存档还原为空表。**如需回退，只将 `cloud_feeds.EXPORT_SHOOTOUTS` 改为 `False`，保留读取逻辑，不能整单回退。** 等一整班成功导出不含这个文件和清单块的存档后，旧程序才能接手。
 
+### 裁判名字（T263-3 甲）
+
+`referees.py` 把赛程页里的 `fixture.referee` 存下来。只存，没有一处预测读它，也不多问接口。
+名字不进数据库，和没认上的比分一样放在 `state/audit/`，旧程序还原、再导出时原样带着，这一项可以整个退回。
+
+- `apif_referees_jan.csv` 到 `apif_referees_dec.csv` 十二份，按开球那天（UTC）的月份分，不分年份，每天只重写一两份小的。
+  三列是来源比赛编号、采集时刻（UTC）、页上的写法（空白收成一个空格）。同一场同一种写法只留头一次看到的时刻，
+  写法变了另加一行，旧行不动。比赛改到别的月份时两份里都有行，`read_referees` 读成一串，先看到的在前。
+- 每问来一页就记一页，直接读原件，登记了的赛事都记：五大联赛、欧冠不从这一页入库，可它们的裁判就写在这一页上。
+  放在记没认上的比分之后，出错只写日志，比赛照常入库。
+- 导出前紧跟点球补旧，把已经存着的页读一遍：先读存档里的整季页，再照点球补旧列好的包清单（`apif_shootout_packages.csv`）
+  和 `apif_fixture_index`，把长期附件库里的赛程页全读一遍。同一天的页一班一班重问，名字多半是后来几页才写上的，
+  所以不只读给比赛定过轮次的那一页。取包只在 GitHub Actions 的 `apis` 作业里做，走公开地址，每包最多 60 秒，
+  合起来最多 5 分钟，没读完的下一班接着读。
+- 读过的页记在 `apif_referee_sources.csv`，列和 `apif_round_sources.csv` 相同，同一份内容不读第二遍。
+  只有一种再读一遍：读的时候一场登记了的比赛都没有，后来那个赛事登记了、有比赛从它导进来。
+  没有配套采集记录、哈希对不上的页不用，也记在这里。
+
 ### T186、T209 球队身份与技术数据
 
 API-Football 和 football-data.org 各自按来源和球队编号认队，平台之间不互认数字。
diff --git a/docs/DATA_SOURCES.md b/docs/DATA_SOURCES.md
index b566d8a262..d34fa5bcb3 100644
--- a/docs/DATA_SOURCES.md
+++ b/docs/DATA_SOURCES.md
@@ -69,6 +69,19 @@ football-data.co.uk 只按归一后的原名查本来源其他联赛，国家取
   待核队名保留已有处置结论，认过或撤回的队即使不在待核名单上也另列。
   证据读写出错时记日志，保留原有预测路径。
 
+## T263-3 甲 裁判名字
+
+API-Football 赛程页每场带 `fixture.referee`，就是一段文字，没有编号。只取本来就要问的页和已经存着的页，不增加请求。
+
+- 写法不统一：同一场可以先后写成「M. Orellana」「Manuel Jesus Orellana Cid, Spain」，踢完又变回「M. Orellana」，
+  所以每种写法连同看到的时刻都留着，不改写、不合并。认成同一个人是模型那一步的事。
+- 开球以前有没有，看赛事。2026-11-15 到 12-30 踢完、有接口编号的 1,555 场，照留着的页看，871 场开球以前就有名字：
+  五大联赛、荷甲、葡超、欧冠、欧罗巴、欧协联、欧国联、德乙、德丙、葡甲、挪超几乎场场有，日本、韩国、沙特和英甲几乎没有。
+- 五大联赛、荷甲、葡超、欧冠、英冠、法乙、巴甲的赛果不从每天的页入库，名字照样从这一页上读。
+- 踢完以后，2023 年以来的比赛，五大联赛、荷甲、葡超九成六以上有名字；
+  英足总杯、韩国杯、挪威杯、葡萄牙杯不到三成，是接口自己没写。
+- 文件和补旧的做法见 [ARCHITECTURE.md](ARCHITECTURE.md)「裁判名字」。
+
 ## T109 DeepSeek 赛前事实
 
 T109 用同一 Chat Completions 接口的搜索工具。研究请求只挂 `deepseek_web_search`，补救请求只整理原文。
diff --git a/src/zucai/cloud_feeds.py b/src/zucai/cloud_feeds.py
index 10c3951ce6..c04b53b851 100644
--- a/src/zucai/cloud_feeds.py
+++ b/src/zucai/cloud_feeds.py
@@ -27,6 +27,9 @@ from zucai.fd_collection import FD_COLLECTION_FILE, read_fd_success
 from zucai.fd_stats_archive import export_fd_links, restore_fd_links, validate_fd_links_manifest
 from zucai.fd_stats_links import FD_LINK_FILE
 from zucai.kickoff_moves import MOVE_FILE, export_moves, restore_moves, validate_moves_manifest
+from zucai.referee_backfill import SOURCES as REFEREE_SOURCES
+from zucai.referee_backfill import backfill_referees
+from zucai.referees import FILES as REFEREE_FILES
 from zucai.result_source_identity import (
     RESULT_IDENTITY_FILE,
     export_result_identities,
@@ -832,6 +835,8 @@ def restore_feeds(archive: Path, dest: Path) -> dict:
             "state/audit/apif_score_doubts.csv",
             "state/audit/apif_unattached_scores.csv",
             "state/audit/fdorg_unattached_scores.csv",
+            *(f"state/audit/{name}" for name in REFEREE_FILES),
+            REFEREE_SOURCES,
             "state/audit/jc_new_teams.csv",
             "state/audit/apif_identity_guard.csv",
             "state/audit/apif_scoped_identity_merges.csv",
@@ -1888,6 +1893,7 @@ def main():
     shootouts = backfill_shootouts(
         target, known=verified_files, processed_at=processed_at, store=store
     )
+    backfill_referees(target, known=verified_files, processed_at=processed_at, store=store)
     if store is not None:
         LOG.info(
             "点球补旧读入新包 %d 个，合计补入 %d 行", shootouts["packages"], shootouts["inserted"]
diff --git a/src/zucai/referee_backfill.py b/src/zucai/referee_backfill.py
new file mode 100644
index 0000000000..7e77a8f695
--- /dev/null
+++ b/src/zucai/referee_backfill.py
@@ -0,0 +1,132 @@
+"""Read the referees' names once from every stored schedule page."""
+
+import hashlib
+import json
+import logging
+import sqlite3
+from collections import Counter, defaultdict
+from contextlib import closing
+from datetime import datetime
+from pathlib import Path
+from tempfile import TemporaryDirectory
+from time import monotonic
+from zipfile import BadZipFile, ZipFile
+
+from zucai.league_registry import provider_config
+from zucai.referees import page_referees, store_referees
+from zucai.round_backfill import _sources, capture, source_history, write_reports
+from zucai.shootout_backfill import PACKAGE_FIELDS
+from zucai.shootout_sources import PACKAGES, _Deadline, _remaining_time, _TimerUnavailable
+
+LOG = logging.getLogger(__name__)
+SOURCES = "state/audit/apif_referee_sources.csv"
+ALL_SECONDS = 5 * 60
+PACKAGE_SECONDS = 60
+
+
+def _names(report, raw, at, leagues):
+    """The registered competitions of one page. A page that cannot be read is not read again."""
+    try:
+        report["fixtures"], rows = page_referees(raw, at, leagues)
+    except (AttributeError, KeyError, OSError, OverflowError, TypeError, ValueError):
+        report["reasons"]["读不开"] += 1
+        return []
+    report["inserted"] = len(rows)
+    if blank := report["fixtures"] - len(rows):
+        report["reasons"]["没写裁判"] = blank
+    return rows
+
+
+def _packages(database, read, prior=()):
+    """Pages kept outside the archive: the shoot-out back-fill has listed those of every package.
+
+    All are read, not only the first page of a match: its referee is often written later."""
+    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as db:
+        index = db.execute(
+            "SELECT DISTINCT raw_sha256,raw_location FROM apif_fixture_index "
+            "WHERE raw_location LIKE 'release:%#%'"
+        )
+        places = {sha: place.removeprefix("release:") for sha, place in index}
+        rounds = db.execute("SELECT DISTINCT origin_sha256 FROM match_rounds WHERE provider='apif'")
+        ours = places.keys() | {sha for (sha,) in rounds}
+    for row in source_history(database.parent / PACKAGES, None, PACKAGE_FIELDS)[0]:
+        if row["provider"] == "apif":
+            places.setdefault(row["sha256"], f"{row['tag']}/{row['package']}#{row['path']}")
+    # No registered competition on the page, and matches taken from it since: registered later.
+    empty = {r["sha256"]: r["fixtures"] == "0" and r["reasons"] == "{}" for r in prior}
+    read = read - {sha for sha in ours if empty.get(sha)}
+    packages = defaultdict(list)
+    for sha, place in places.items():
+        if sha not in read:
+            packages[place.split("#")[0]].append((place, sha))
+    return sorted(packages.items())
+
+
+def _open(store, package, places, dest):
+    store.public(*package.split("/"), dest)
+    pages = []
+    with ZipFile(dest) as zipped:
+        for place, sha in places:
+            member = place.split("#", 1)[1]
+            raw, meta = zipped.read(member), json.loads(zipped.read(member + ".meta.json"))
+            if hashlib.sha256(raw).hexdigest() != sha or meta["sha256"] != sha:
+                raise ValueError("原件哈希不符")
+            pages.append((place, sha, raw, datetime.fromisoformat(meta["fetched_at_utc"])))
+    return pages
+
+
+def _released(database, read, prior, store):
+    deadline = monotonic() + ALL_SECONDS
+    with TemporaryDirectory(prefix="referees-") as folder:
+        dest = Path(folder) / "package.zip"
+        for package, places in _packages(database, read, prior):
+            try:
+                with _remaining_time(min(deadline, monotonic() + PACKAGE_SECONDS)):
+                    pages = _open(store, package, places, dest)
+            except _TimerUnavailable:
+                LOG.warning("裁判名字补旧无法限时，剩下的包下班再读")
+                return
+            except _Deadline:
+                LOG.warning("裁判名字补旧到时限了，%s 下班再读", package)
+                if monotonic() >= deadline:
+                    return
+            except (BadZipFile, KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
+                LOG.warning("裁判名字补旧跳过 %s，下班再读（%s）", package, type(exc).__name__)
+            else:
+                yield from pages
+            finally:
+                dest.unlink(missing_ok=True)
+
+
+def _backfill(database, known, processed_at, store):
+    root, path = database.parent, database.parent / SOURCES
+    prior, now = source_history(path, processed_at)
+    leagues, reports, rows = provider_config("apif"), [], []
+    for report, raw in _sources(root, prior, known, now):
+        at, sha = capture(root, report)
+        if sha != report["sha256"]:
+            report["reasons"]["采集记录不全"] += 1
+        else:
+            rows += _names(report, raw, datetime.fromisoformat(at), leagues)
+        reports.append(report)
+    read = {row["sha256"] for row in (*prior, *reports)}
+    for place, sha, raw, at in _released(database, read, prior, store) if store else ():
+        report = dict(path=place, sha256=sha, stamp="", fixtures=0, inserted=0, skipped=0)
+        report.update(reasons=Counter(), processed_utc=now, observations=[])
+        rows += _names(report, raw, at, leagues)
+        reports.append(report)
+    added = store_referees(path.parent, rows)
+    write_reports(path, prior, reports)
+    return dict(pages=len(reports), named=len(rows), added=added)
+
+
+def backfill_referees(database, *, known=None, processed_at=None, store=None):
+    """The archive's season pages, then those in the packages. Never stops the day's chain."""
+    try:
+        done = _backfill(Path(database).resolve(strict=True), known, processed_at, store)
+    except Exception as exc:
+        LOG.warning("裁判名字补旧没做完，下班再读：%s", exc)
+        return None
+    if done["pages"]:
+        LOG.info("裁判名字补旧：%(pages)d 页，写着名字的 %(named)d 场次，新记 %(added)d 行", done)
+    return done
diff --git a/src/zucai/referees.py b/src/zucai/referees.py
new file mode 100644
index 0000000000..9154487495
--- /dev/null
+++ b/src/zucai/referees.py
@@ -0,0 +1,90 @@
+"""Who referees a match, as each schedule page spelt it. Nothing here asks the API.
+
+The files lie among the audits, so an older program carries them along untouched and this
+part can be taken out again. One file per calendar month of the kickoff: a daily run then
+rewrites one or two small files, not the names of six years.
+"""
+
+import json
+import logging
+from collections import defaultdict
+from datetime import UTC, datetime
+from pathlib import Path
+
+from zucai.league_registry import provider_config
+from zucai.sources.apif_audit import _read, _write
+
+FIELDS = ("provider_match_id", "captured_utc", "referee")
+FILES = tuple(
+    f"apif_referees_{month}.csv"
+    for month in "jan feb mar apr may jun jul aug sep oct nov dec".split()
+)
+
+
+def _load(path):
+    return {
+        (int(row["provider_match_id"]), row["captured_utc"]): row["referee"]
+        for row in _read(path, FIELDS)
+    }
+
+
+def _changes(rows):
+    """The same spelling seen again says nothing new: keep the first time of each."""
+    kept, last = {}, None
+    for (number, at), name in sorted(rows.items()):
+        if last != (number, name):
+            kept[number, at] = name
+        last = number, name
+    return kept
+
+
+def read_referees(folder):
+    """{fixture number: ((capture time, name), ...)}, oldest first."""
+    rows, names = {}, defaultdict(list)
+    for file in FILES:  # A match put off to another month has rows in both.
+        rows |= _load(Path(folder) / file)
+    for (number, at), name in _changes(rows).items():
+        names[number].append((at, name))
+    return {number: tuple(seen) for number, seen in names.items()}
+
+
+def store_referees(folder, sightings):
+    """Merge (kickoff, fixture number, name, capture time) rows and count the new ones."""
+    months, added = defaultdict(dict), 0
+    for kickoff, number, name, at in sightings:
+        stamp = at.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
+        months[FILES[kickoff.astimezone(UTC).month - 1]][int(number), stamp] = name
+    for file, fresh in months.items():
+        path = Path(folder) / file
+        stored = _load(path)
+        rows = _changes(stored | fresh)
+        if rows != stored:
+            lines = (dict(zip(FIELDS, (*key, name), strict=True)) for key, name in rows.items())
+            _write(path, FIELDS, lines)
+        added += len(rows.keys() - stored.keys())
+    return added
+
+
+def page_referees(raw, seen, leagues):
+    """How many matches of these competitions are on the page, and what it says of them."""
+    count, named = 0, []
+    for row in json.loads(raw)["response"]:
+        if str(row["league"]["id"]) not in leagues:
+            continue
+        count, fixture = count + 1, row["fixture"]
+        name = fixture.get("referee")
+        if isinstance(name, str) and (name := " ".join(name.split())):
+            kickoff = datetime.fromtimestamp(fixture["timestamp"], UTC)
+            named.append((kickoff, int(fixture["id"]), name, seen))
+    return count, named
+
+
+def record_referees(folder, raw, seen):
+    """What one asked page says. Losing it must never stop the day's import.
+
+    A day's page holds every competition: the big leagues and the Champions League are
+    imported from elsewhere, but this is where their referees are written."""
+    try:
+        store_referees(folder, page_referees(raw, seen, provider_config("apif"))[1])
+    except Exception as exc:
+        logging.getLogger(__name__).warning("裁判名字这一页没记下：%s", exc)
diff --git a/src/zucai/sources/apif_command.py b/src/zucai/sources/apif_command.py
index d67d1eb332..ec7a068b16 100644
--- a/src/zucai/sources/apif_command.py
+++ b/src/zucai/sources/apif_command.py
@@ -10,6 +10,7 @@ from zucai.db import get_engine, init_db, session_scope
 from zucai.league_registry import daily_provider_config, provider_config
 from zucai.nations import LEAGUE as NATIONS_LEAGUE
 from zucai.nations import identities
+from zucai.referees import record_referees
 from zucai.sources.api_common import LocalValidationError
 from zucai.sources.api_football import LEAGUES, ApiFootball
 from zucai.sources.apif_aliases import validate_approvals
@@ -201,6 +202,7 @@ def fetch_apif(
                 audit_unattached_scores(
                     audit_dir, "apif", games, [*result["suspected"], *result["held"]], sha
                 )
+                record_referees(audit_dir, raw, seen)
                 _unmatched_teams(
                     Path(audit_dir) / "apif_unmatched_teams.csv", result["unmatched_names"], seen
                 )
diff --git a/tests/test_t217_shootout_packages.py b/tests/test_t217_shootout_packages.py
index b485bfc1f3..d0e6ec3128 100644
--- a/tests/test_t217_shootout_packages.py
+++ b/tests/test_t217_shootout_packages.py
@@ -335,7 +335,8 @@ def test_daily_apis_uses_only_public_release_and_cli_reuses_audit(db, tmp_path,
         http.get(f"https://github.com/offline/football/releases/download/{TAG}/{RAW}", body=zipfile)
         cloud_feeds.main()
         assert backfill_shootouts(target)["inserted"] == 0
-        assert len(http.calls) == 2
+        # The list once, the package twice: for the shoot-outs, then for the referees.
+        assert len(http.calls) == 3
         assert all("Authorization" not in call.request.headers for call in http.calls)
     meta = cloud_feeds.archive_info(archive)
     assert meta["match_shootouts"]["count"] == 1
diff --git a/tests/test_t68_evidence_generation.py b/tests/test_t68_evidence_generation.py
index 22cca0da73..4f159c3a1f 100644
--- a/tests/test_t68_evidence_generation.py
+++ b/tests/test_t68_evidence_generation.py
@@ -292,9 +292,11 @@ def test_cloud_identity_evidence_entry_persists_only_small_artifacts(  # noqa: F
     evidence_meta = json.loads((clean / "feed_manifest.json").read_bytes())
     record = evidence_meta["collection"]["identity_evidence"]
     assert record["status"] == "complete" and record["codes"] == ["98"]
-    # Both backfills record the fixture once. Its metadata stays in the
+    # All three backfills record the fixture once. Its metadata stays in the
     # catalogue as capture evidence, never as a second fixture response.
-    audits = ("state/audit/apif_round_sources.csv", "state/audit/apif_shootout_sources.csv")
+    audits = tuple(
+        f"state/audit/apif_{name}_sources.csv" for name in ("round", "shootout", "referee")
+    )
     rows = []
     for name in audits:
         with (clean / name).open(encoding="utf-8", newline="") as stream:
@@ -303,8 +305,8 @@ def test_cloud_identity_evidence_entry_persists_only_small_artifacts(  # noqa: F
         assert row["sha256"] == hashlib.sha256(before[row["path"]]).hexdigest()
         assert row["inserted"] == "0" and row["stamp"] == ""
         rows.append(row)
-    fixture, shootout = rows
-    assert shootout["path"] == fixture["path"]
+    fixture, shootout, referee = rows
+    assert shootout["path"] == fixture["path"] == referee["path"]
     metadata = fixture["path"] + ".meta.json"
     assert evidence_meta["files"][metadata] == hashlib.sha256(before[metadata]).hexdigest()
     assert datetime.fromisoformat(shootout["fetched_at_utc"]) == datetime.fromisoformat(
@@ -312,6 +314,7 @@ def test_cloud_identity_evidence_entry_persists_only_small_artifacts(  # noqa: F
     )
     assert json.loads(fixture["reasons"]) == {"缺编号或轮次": 1}
     assert json.loads(shootout["reasons"]) == {"无点球字段": 1}
+    assert json.loads(referee["reasons"]) == {"没写裁判": 1}
     # Nothing else changed outside the evidence directory and export artifacts.
     for p in clean.rglob("*"):
         if not p.is_file():
````

## 附二 甲的测试 `tests/test_t263_referees.py`（整份，439 行，SHA-256 `9050d2be2e6a21b65b51a20fff535c42d12fda79cb69edb647584562fcbee94b`）

````python
"""T263-3. Who referees a match: offline copies of schedule pages and of their packages."""

import csv
import hashlib
import io
import json
import re
import signal
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

import pytest
import requests
import responses

import test_apif_ingest as apif
from test_apif_ingest import db as db
from test_t217_shootout_packages import package_clock as package_clock
from zucai import cloud_feeds, referee_backfill
from zucai.db import session_scope
from zucai.match_rounds import write_csv
from zucai.referee_backfill import SOURCES, backfill_referees
from zucai.referees import FILES, read_referees, record_referees, store_referees
from zucai.shootout_backfill import PACKAGE_FIELDS
from zucai.shootout_sources import PACKAGES
from zucai.sources.api_football import API
from zucai.sources.apif_command import fetch_apif
from zucai.sources.base import RawStore

ROOT = Path(__file__).resolve().parents[1]
AUDIT = Path("state/audit")
TAG = "stats-raw-202612-9"
KICKOFF = datetime(2026, 10, 10, 14, tzinfo=UTC)
SEEN = datetime(2026, 10, 12, 10, tzinfo=UTC)
CLOCK = "2026-10-12T10:00:00.000000Z"


def row(number, referee, *, at=KICKOFF, league=98):
    return dict(
        fixture=dict(id=number, referee=referee, timestamp=int(at.timestamp())),
        league=dict(id=league),
    )


def page(*rows):
    body = json.dumps(dict(response=rows)).encode()
    return body, hashlib.sha256(body).hexdigest()


def meta(sha, at=SEEN):
    return json.dumps(dict(fetched_at_utc=at.isoformat(), sha256=sha))


def package(files, at=SEEN):
    stream = io.BytesIO()
    with ZipFile(stream, "w") as zipped:
        for name, (body, sha) in files.items():
            zipped.writestr(name, body)
            zipped.writestr(name + ".meta.json", meta(sha, at))
    return stream.getvalue()


class Store:
    def __init__(self, items):
        self.items, self.calls, self.late = items, [], set()

    def public(self, tag, name, dest):
        assert tag == TAG
        self.calls.append(name)
        if name in self.late:
            raise requests.Timeout
        dest.write_bytes(self.items[name])


def lines(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def names(folder=AUDIT):
    return {number: [name for _, name in seen] for number, seen in read_referees(folder).items()}


def remember(*, index=(), rounds=(), listed=()):
    """What the database and the shoot-out scan already know about pages kept in packages."""
    with sqlite3.connect("fixtures.db") as db:
        for number, (place, sha) in enumerate(index, 1):
            entry = dict(
                provider_fixture_id=str(number),
                provider="apif",
                endpoint="fixtures",
                match_id=f"fd:{number}",
                league="日职",
                provider_league_id=98,
                season=2026,
                kickoff_utc=CLOCK,
                home_provider_id=1,
                away_provider_id=2,
                home_team_id=1,
                away_team_id=2,
                captured_utc=CLOCK,
                availability_basis="backfilled",
                raw_sha256=sha,
                raw_location=place,
                parser_version="1",
                evidence="{}",
                version=1,
            )
            columns, marks = ",".join(entry), ",".join(f":{name}" for name in entry)
            db.execute(f"INSERT INTO apif_fixture_index ({columns}) VALUES ({marks})", entry)
        for number, sha in enumerate(rounds, 1):
            db.execute(
                "INSERT INTO match_rounds (match_id,provider,provider_match_id,round_label,via,"
                "captured_utc,origin_sha256) VALUES (?,'apif',?,'Round 1','own_row',?,?)",
                (f"apif:{number}", f"apif:{number}", CLOCK, sha),
            )
    if listed:
        blank = dict.fromkeys(PACKAGE_FIELDS, "")
        rows = [
            blank | dict(tag=TAG, package=name, path=member, sha256=sha, provider=(*who, "apif")[0])
            for name, member, sha, *who in listed
        ]
        write_csv(Path(PACKAGES), PACKAGE_FIELDS, rows)


def catalogue(name, body, sha, *, at=SEEN, sidecar=True):
    path = Path(f"state/catalogue/9-1/backfill/api-football/2026-10-12/fixtures_{name}.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    if sidecar:
        path.with_name(path.name + ".meta.json").write_text(meta(sha, at), "utf-8")
    return path


def test_the_daily_page_says_who_referees_and_when_it_was_known(tmp_path):
    samples = ROOT / "data/fixtures/t10"
    day = "2024-09-16"

    def fetch(captured, *written):
        document = json.loads((samples / "synthetic_season.json").read_bytes())
        games = document["response"][2:5]
        for game, name in zip(games, written, strict=True):
            game["fixture"]["referee"] = name
            game["fixture"]["status"]["short"] = "NS"
            empty = dict(home=None, away=None)
            game["goals"] = empty
            game["score"] = dict.fromkeys(game["score"], empty)
        # The day's page also shows the leagues we import from elsewhere, and all the others.
        for number, (league, name) in enumerate(elsewhere.items(), 990001):
            game = json.loads(json.dumps(games[0]))
            game["fixture"].update(id=number, referee=name)
            game["league"]["id"] = league
            games.append(game)
        document.update(results=len(games), response=games, parameters={"date": day})
        file = RawStore(tmp_path / "raw").save(
            "api-football",
            "fixtures",
            json.dumps(document).encode(),
            "json",
            captured_at=captured,
            url=f"{API}/fixtures?date={day}",
            status_code=200,
        )
        fetch_apif(
            date=day,
            raw_file=file,
            db=tmp_path / "zucai.db",
            aliases_path=samples / "synthetic_aliases.json",
            audit_dir=tmp_path / AUDIT,
            quota_path=tmp_path / "quota.json",
        )

    early, late = (datetime(2024, 9, n, 1, tzinfo=UTC) for n in (15, 17))
    elsewhere = {}
    fetch(early, None, "  R.   Jones ", "  ")
    [(number, seen)] = read_referees(tmp_path / AUDIT).items()
    assert seen == (("2024-09-15T01:00:00.000000Z", "R. Jones"),)
    elsewhere = {39: "M. Oliver", 2: "S. Marciniak", 40: None, 99999: "nobody we follow"}
    fetch(late, "A. Taylor", "Rob Jones, England", None)
    after = read_referees(tmp_path / AUDIT)
    assert after[number] == (*seen, ("2024-09-17T01:00:00.000000Z", "Rob Jones, England"))
    assert sorted(names(tmp_path / AUDIT).values()) == [
        ["A. Taylor"],
        ["M. Oliver"],
        ["R. Jones", "Rob Jones, England"],
        ["S. Marciniak"],
    ]
    assert after[990001] == (("2024-09-17T01:00:00.000000Z", "M. Oliver"),)
    assert [path.name for path in (tmp_path / AUDIT).glob("apif_referee*")] == [
        "apif_referees_sep.csv"
    ]


def test_a_spelling_is_kept_with_the_first_time_it_was_seen(tmp_path):
    def add(name, hours, kickoff=KICKOFF, number=7):
        seen = (SEEN + timedelta(hours=hours)).astimezone(cloud_feeds.BEIJING)
        return store_referees(tmp_path, [(kickoff, number, name, seen)])

    assert (add("A", 0, number=6), add("A", 0), add("B", 5), add("B", 6)) == (1, 1, 1, 0)
    before = (tmp_path / "apif_referees_oct.csv").read_bytes()
    assert add("A", 1) == 0 and (tmp_path / "apif_referees_oct.csv").read_bytes() == before
    # A page read late moves the first sighting back. It never adds a second one.
    assert add("B", 4) == 1
    assert read_referees(tmp_path)[7] == (
        ("2026-10-12T10:00:00.000000Z", "A"),
        ("2026-10-12T14:00:00.000000Z", "B"),
    )
    # Put off to November: rows in both files, one history.
    put_off = KICKOFF + timedelta(days=30)
    assert (add("B", 48, put_off), add("C", 72, put_off)) == (1, 1)
    assert names(tmp_path) == {6: ["A"], 7: ["A", "B", "C"]}
    assert len(lines(tmp_path / "apif_referees_nov.csv")) == 2
    # The month is the one of the kickoff in UTC, wherever the clock of the page stands.
    add("D", 0, datetime(2026, 12, 1, 7, tzinfo=cloud_feeds.BEIJING), 8)
    assert names(tmp_path)[8] == ["D"] and len(lines(tmp_path / "apif_referees_nov.csv")) == 3


def test_a_file_that_cannot_be_read_costs_the_names_and_nothing_else(tmp_path, caplog):
    path = tmp_path / "apif_referees_oct.csv"
    path.write_bytes(b"unexpected\n")
    record_referees(tmp_path, page(row(1, "A"))[0], SEEN)
    assert path.read_bytes() == b"unexpected\n" and caplog.text.count("没记下") == 1
    record_referees(tmp_path, b"{", SEEN)
    assert caplog.text.count("没记下") == 2


def test_every_stored_page_is_read_once(db, caplog):
    season, daily, detail, late, other = (
        page(row(1, "A"), row(2, None), row(3, "Z", league=99999)),
        page(row(1, "A, Japan"), row(4, " C  D ")),
        page(row(5, "E", at=KICKOFF + timedelta(days=60))),
        page(row(7, "F")),
        page(row(6, "written on a later page"), row(1, "A, Japan")),
    )
    catalogue("season", *season)
    catalogue("bare", *page(row(8, "no clock")), sidecar=False)
    catalogue("swapped", page(row(9, "not what was fetched"))[0], season[1])
    catalogue("broken", b"{", hashlib.sha256(b"{").hexdigest())
    store = Store(
        {
            "stats-raw-1.zip": package({"a/one.json": detail, "a/late.json": late}),
            "stats-raw-2.zip": package(
                {"raw/day.json": daily, "raw/other.json": other}, SEEN + timedelta(days=1)
            ),
            "stats-raw-3.zip": package({"raw/other.json": other}),
        }
    )
    remember(
        index=[
            (f"release:{TAG}/stats-raw-1.zip#a/one.json", detail[1]),
            (f"release:{TAG}/stats-raw-1.zip#a/late.json", late[1]),
            ("state/catalogue/9-1/backfill/api-football/old.json", "f" * 64),
        ],
        rounds=[season[1], daily[1]],
        listed=[
            ("stats-raw-2.zip", "raw/day.json", daily[1]),
            ("stats-raw-2.zip", "raw/other.json", other[1]),
            ("stats-raw-3.zip", "raw/other.json", other[1]),
            ("fdorg.zip", "football-data/day.json", "e" * 64, "fdorg"),
        ],
    )
    # Every other job reads the archive only. The next daily run goes on with the packages.
    assert backfill_referees("fixtures.db") == dict(pages=4, named=1, added=1)
    catalogue("late", *late)
    assert backfill_referees("fixtures.db", store=store) == dict(pages=4, named=6, added=5)
    assert store.calls == ["stats-raw-1.zip", "stats-raw-2.zip"] and not caplog.text
    assert names() == {
        1: ["A", "A, Japan"],
        4: ["C D"],
        5: ["E"],
        6: ["written on a later page"],
        7: ["F"],
    }
    assert read_referees(AUDIT)[1][0] == (CLOCK, "A")
    reports = {r["path"].rsplit("/", 1)[1]: r for r in lines(Path(SOURCES))}
    counts = ("fixtures", "inserted", "skipped", "reasons")
    assert {name: tuple(r[k] for k in counts) for name, r in reports.items()} == {
        "fixtures_bare.json": ("0", "0", "1", '{"采集记录不全": 1}'),
        "fixtures_swapped.json": ("0", "0", "1", '{"采集记录不全": 1}'),
        "fixtures_broken.json": ("0", "0", "0", '{"读不开": 1}'),
        "fixtures_season.json": ("2", "1", "1", '{"没写裁判": 1}'),
        "fixtures_late.json": ("1", "1", "0", "{}"),
        "one.json": ("1", "1", "0", "{}"),
        "day.json": ("2", "2", "0", "{}"),
        "other.json": ("2", "2", "0", "{}"),
    }
    kept = {path: path.read_bytes() for path in AUDIT.glob("apif_referee*")}
    assert backfill_referees("fixtures.db", store=store) == dict(pages=0, named=0, added=0)
    assert len(store.calls) == 2 and {p: p.read_bytes() for p in kept} == kept


def test_a_page_of_a_competition_registered_later_is_read_again(db, monkeypatch):
    cup, junk = page(row(1, "A", league=99999)), page(row(2, "B", league=99998))
    pages = cup, junk, (b"{", hashlib.sha256(b"{").hexdigest())
    files = {f"{n}.json": body for n, body in enumerate(pages)}
    store = Store({"stats-raw-1.zip": package(files)})
    remember(listed=[("stats-raw-1.zip", name, body[1]) for name, body in files.items()])
    done = [backfill_referees("fixtures.db", store=store) for _ in range(2)]
    assert [d["pages"] for d in done] == [3, 0] and names() == {}
    leagues = referee_backfill.provider_config("apif") | {"99999": {}}
    monkeypatch.setattr(referee_backfill, "provider_config", lambda provider: leagues)
    # Registered, but nothing imported from the page yet; then the import; then never again.
    assert backfill_referees("fixtures.db", store=store)["pages"] == 0
    remember(rounds=[cup[1], pages[2][1]])
    assert backfill_referees("fixtures.db", store=store) == dict(pages=1, named=1, added=1)
    assert backfill_referees("fixtures.db", store=store)["pages"] == 0 and names() == {1: ["A"]}
    assert len(store.calls) == 2


@pytest.mark.parametrize("body", ["another", "right"])
def test_a_package_that_does_not_come_or_does_not_match_is_asked_again(db, caplog, body):
    good, wrong, last = (page(row(n, name)) for n, name in ((1, "A"), (2, "B"), (3, "C")))
    # Either the page or its own note does not carry the hash that was written down.
    mixed = (good[0], wrong[1]) if body == "another" else (wrong[0], good[1])
    store = Store(
        {
            "stats-raw-1.zip": package({"p.json": good}),
            "stats-raw-2.zip": package({"p.json": mixed}),
            "stats-raw-3.zip": package({"p.json": last}),
        }
    )
    places = [f"release:{TAG}/stats-raw-{n}.zip#p.json" for n in (1, 2, 3)]
    remember(index=list(zip(places, (good[1], wrong[1], last[1]), strict=True)))
    store.late = {"stats-raw-1.zip"}
    assert backfill_referees("fixtures.db", store=store)["pages"] == 1 and names() == {3: ["C"]}
    for name, reason in (("stats-raw-1.zip", "Timeout"), ("stats-raw-2.zip", "ValueError")):
        assert f"{name}，下班再读（{reason}）" in caplog.text
    store.late, store.items["stats-raw-2.zip"] = set(), package({"p.json": wrong})
    assert backfill_referees("fixtures.db", store=store)["pages"] == 2
    assert names() == {1: ["A"], 2: ["B"], 3: ["C"]}
    assert store.calls == [f"stats-raw-{n}.zip" for n in (1, 2, 3, 1, 2)]


@pytest.mark.parametrize(
    "case,read,clock",
    [("one package", {0: ["A"], 2: ["C"]}, 100), ("all", {0: ["A"]}, 65), ("no timer", {}, 0)],
)
def test_the_downloads_have_a_time_limit(db, monkeypatch, package_clock, caplog, case, read, clock):
    pages = [page(row(n, "ABC"[n])) for n in range(3)]
    store = Store({f"stats-raw-{n}.zip": package({"p.json": p}) for n, p in enumerate(pages)})
    remember(index=[(f"release:{TAG}/stats-raw-{n}.zip#p.json", p[1]) for n, p in enumerate(pages)])
    public, handler = store.public, signal.getsignal(signal.SIGALRM)

    def slow(tag, name, dest):
        package_clock.advance(20)
        if name == "stats-raw-1.zip":
            for _ in range(400):
                package_clock.advance()
            pytest.fail("the alarm must end this download")
        public(tag, name, dest)

    with monkeypatch.context() as patch:
        patch.setattr(referee_backfill, "monotonic", lambda: package_clock.now)
        patch.setattr(store, "public", slow)
        if case == "all":
            patch.setattr(referee_backfill, "ALL_SECONDS", 65)
        if case == "no timer":
            patch.setattr(signal, "getitimer", lambda which: (30, 0))
        assert backfill_referees("fixtures.db", store=store)["pages"] == len(read)
    assert names() == read and package_clock.now == clock and package_clock.alarm is None
    assert signal.getsignal(signal.SIGALRM) == handler
    assert caplog.text.count("下班再读") == 1
    assert backfill_referees("fixtures.db", store=store)["pages"] == 3 - len(read)
    assert names() == {0: ["A"], 1: ["B"], 2: ["C"]}


def test_nothing_that_goes_wrong_here_stops_the_day(db, caplog):
    catalogue("season", *page(row(1, "A")))
    AUDIT.mkdir(parents=True, exist_ok=True)
    Path(SOURCES).write_bytes(b"unexpected\n")
    assert backfill_referees("fixtures.db") is None
    assert "没做完" in caplog.text and Path(SOURCES).read_bytes() == b"unexpected\n"


def test_the_archive_carries_the_names_and_an_older_one_clears_them(db):
    day = date(2026, 10, 12)
    cloud_feeds.export_feeds(Path("fixtures.db"), Path("old"), day, "before")
    everything = [
        (datetime(2026, month, 5, tzinfo=UTC), month, f"R{month}", SEEN) for month in range(1, 13)
    ]
    assert store_referees(AUDIT, everything) == 12
    catalogue("season", *page(row(20, "S")))
    backfill_referees("fixtures.db")
    files = [*(f"state/audit/{name}" for name in FILES), SOURCES]
    # The program that is replaced takes the same names: it only needs to carry them.
    assert all(re.fullmatch(cloud_feeds.STATE_FILE, name) for name in files)
    cloud_feeds.export_feeds(Path("fixtures.db"), Path("new"), day, "after")
    target = Path("restored/data/zucai.db")
    kept = cloud_feeds.restore_feeds(Path("new"), target)["files"]
    assert set(files) <= set(kept)
    assert read_referees(target.parent / AUDIT) == read_referees(AUDIT)
    assert backfill_referees(target, known=kept)["pages"] == 0
    cloud_feeds.restore_feeds(Path("old"), target)
    assert not [name for name in files if (target.parent / name).exists()]


def test_the_daily_command_reads_the_packages_with_the_public_store(db, tmp_path, monkeypatch):
    daily = page(row(1, "A"))
    member = "api-football/2026-10-12/fixtures_1.json"
    with session_scope(db) as session:
        apif.seed(session, "apif:1")
    remember(rounds=[daily[1]])
    archive, work = tmp_path / "archive", tmp_path / "work"
    cloud_feeds.export_feeds(Path("fixtures.db"), archive, SEEN.date(), "before")
    work.mkdir()
    monkeypatch.chdir(work)
    settings = dict(
        ZUCAI_DB=str(work / "data/zucai.db"),
        GITHUB_ACTIONS="true",
        GITHUB_JOB="apis",
        GITHUB_REPOSITORY="offline/football",
        GITHUB_STEP_SUMMARY=str(tmp_path / "summary"),
    )
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    report = dict(
        status="complete", inserted=0, linked_existing=0, requests=0, rejected_rows=0, errors=[]
    )
    monkeypatch.setattr("zucai.cloud_apis.collect_apis", lambda *a, **k: {"apif": report.copy()})
    monkeypatch.setattr(
        "sys.argv", ["cloud_feeds", "apis", "--archive", str(archive), "--run-id", "offline"]
    )
    data = package({member: daily})
    asset = dict(
        name="stats-raw-1.zip", size=len(data), digest="sha256:" + hashlib.sha256(data).hexdigest()
    )
    with responses.RequestsMock() as http:
        http.get(
            "https://api.github.com/repos/offline/football/releases",
            json=[dict(tag_name=TAG, assets=[asset])],
        )
        url = f"https://github.com/offline/football/releases/download/{TAG}/stats-raw-1.zip"
        http.get(url, body=data)
        cloud_feeds.main()
        assert [call.request.url for call in http.calls].count(url) == 2
    assert "state/audit/apif_referees_oct.csv" in cloud_feeds.archive_info(archive)["files"]
    assert names(archive / AUDIT) == {1: ["A"]}
````
