# T245 最后一次回放拆开算：先在一台机器上选好参数，再按周分给几台机器，最后拼起来

## 来源

- 所有者 2026-12-27 01:56 在任务单窗口回「量一遍 行」：先量一遍最后那次回放要多久。核对窗口量了（量法＝任务表 #228 评论 8099556286），05:58 报：没量完，跑到「留出」头一周整机内存到 14,040 MB，过了事先定的 14 GB 那条线。
- 所有者 12-21 定「全部修完再上线」；最后一次回放是换新模型前的最后一步（任务表「上线前必须做完」第 29 件）。照现在的程序跑不完，这一步就过不去。
- 办法是审查窗口 12-27 提的（按周拆开、几台 GitHub 机器一起算），下面「现状」里的程序行 Claude 都对过主干；写明「审查窗口读出来的」的几条，Claude 只对了行号和那几行的意思，没跑。
- 审查窗口 12-27 17:24 又试好一个省内存的改法（附三）。核对窗口 12-27 21:06 在整库上量完：16 GB 的机器装得下了，对过的几率和老程序一个字节不差；它写明成绩一个数都没看。数在下面「量到的和推的」。
- 审查窗口 12-27 21:26 指出：几十份各自还原整库，会把 GitHub 每小时的次数用光、挤停每天的预测。改成只还原一次，见范围乙第 4、5 条。
- 所有者 2026-12-27 22:52 选了拆开算（足球项目频道，语音，问的是「一摞卷子分给 10 个人同时改，还是一个人改 6 小时换下一个」）：「那肯定是十台一起跑啊。」
- **开工要等所有者说「做 T245」。**

## 大白话

最后那次大考有两个难处，本单一起解决：

- **装不下。** 照现在的程序，16 GB 内存的机器跑到留出头一周就不够了。换一种先后次序来算（附三），整库上量过，装得下了。
- **太慢。** 一台机器从头跑到尾约要两天半（推的）。改成三步：

1. 一台机器先把参数选好、锁住。
2. 剩下的分给几台机器同时算，每台只算自己那一份。比赛库只还原一次，压成一个文件发给大家：几十台各自去取的话，会把每天出预测那条路要用的次数抢光。
3. 最后一台把各份的结果收齐、对一遍、出报告。

另外夹带两件和回放无关的小事（范围丁）：删掉一个没用了的试用工作流，采集电脑的说明书补两句。因为删工作流也要所有者自己点合并，放在一起只用点一次。

用的是 GitHub 给公开仓库免费用的标准机器。模型、选参的规矩、抽查的规矩一个字不动；同一台机器上、两边都带续跑目录时，拆开算再拼和一口气算，八个数据文件要逐字节相同（哪八个见验收甲）。

## 怎么交

- 做的人：Codex。分支 `codex/T245-replay-shards`，一个 PR，标题 `【AI交接】T245: 最后一次回放拆开算`。
- 改的文件：`src/zucai/predict/goal_pricing/t164_replay.py`、新加一个工作流文件（名字 Codex 定，下面叫「回放工作流」）、写还原回执的小步骤（放哪 Codex 定）、对应的测试、`README.md`、`docs/ARCHITECTURE.md`；范围丁那两件的四个文件和 `docs/RUNNER.md`。**不动** `.github/workflows/football-feeds.yml`。
- 新加了工作流文件，DeepSeek 合并不了，要所有者自己点合并。
- 合并以后不派每天那条链的确认运行（本单不碰每天出预测那条路）。合并以后由核对窗口照「验收丁」派回放工作流试跑。
- 可以整个退回：退回以后回放还是原来的一口气跑法，内存照旧不够。
- 开工不等别的单。本单只做「能拆开算」这件工具；最后一次回放本身要等数据补齐，不在本单里跑。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**（Claude 12-27 对着各 PR 的文件清单查的）：`t164_replay.py`、`replay.py`、`t150_absences.py` 开着的 PR 没有一张动。T226（还没开工）也要改 `t164_replay.py`：审查窗口拿它的参考改动和附三合过，不冲突，合完跑了 44 项测试全过；谁后合并谁先把主干并进来。本单只读不改的两个文件有人动：#542 动 `src/zucai/t110_absence_pages.py`，草稿 #388 动 `t164_context.py`。T244（12-27 晚转给了 Codex）要改 `football-feeds.yml` 和 `docs/RUNNER.md`：前一个本单不动，后一个本单加两句，谁后合并谁先把主干并进来。
2. **单子里的数和程序自己出的数是不是同一种数法**：本单没有要对的预测数。体检（`python -m zucai.predict.goal_pricing.health_check`）各节的数一个都不许变，因为本单不动读数据的路。回放的产出照「验收丙」逐字节比。
3. **实现者拿不拿得到同一份数据**：整库 7.5 GB，Codex 用手上裁小的副本做和测，PR 里写明是哪一份（库的指纹）。整库上的试跑归核对窗口和 GitHub 机器（验收丙、丁）。

## 现状（主干 `c4d8997ad9ac72d2d465fdc90bfa95c4a37cb4ed`；`t164_replay.py` 到 `8e3a4964de8e70b42ff2fe08d99a0c8515ec0fb5` 一个字没变，Claude 12-27 比过）

**程序是怎么走的（Claude 读的）**

1. 入口 `python -m zucai.predict.goal_pricing.t164_replay`（第 1241–1270 行），已经有 `--workers`、`--checkpoint`。主干上没有任何工作流跑它（只有 `README.md` 第 169 行提到）。
2. 先后顺序（`freeze_then_replay` 第 170–255 行，`run` 第 1026–1238 行）：
   - 基准选参（`_base_week`，第 565 行）；
   - 候选打分（`_candidate_week`，第 592 行），一轮接一轮，后一轮看前一轮的结果；
   - 写 `selection.json`、算它的 SHA（第 222–228 行）；
   - 验伤停力度（第 229–230 行调 `audit_strength`，`t150_absences.py` 第 108–119 行：留出开始以后每月一折，加拜仁那场一折）；
   - 写 `t164-base.json`（第 232–240 行）和 `selection.sha256`（第 241–242 行）；
   - 定系数（`version_weights`，第 681–690 行）和选参明细（`_selection_data_week`，第 629–638 行）；
   - 留出和全新窗口（`compare` 第 806–835 行调 `_holdout_week`），抽到的场次做抽查（`_verify_fold`，第 646–679 行）；
   - 汇总、算区间、出报告、写清单；收尾再对一遍输入有没有变（第 1235–1236 行）。
3. 续跑目录（`Checkpoint` 第 127–167 行，`_weeks` 第 502–518 行）：上面四段带「week」的，每算完一周存一份（先写临时文件再改名）；重开时存过的周直接读。目录里的 `input.json` 和这一次的输入差一个字节就拒绝（「T164 续跑的输入、代码或回放设定已改变」）。
4. `input.json` 里认的东西（第 885–909 行）：库文件的 SHA、归档清单和技术进度的 SHA、库旁边三样状态文件的 SHA、还原回执的 SHA（第 900 行）、T157 选参文件的 SHA（第 901 行）、给了数据前提回执的话还有它的 SHA（第 884 行）、代码提交号和文件指纹、`sys.version` 整串、numpy／scipy／pandas／SQLAlchemy 的版本，加数据提交号、截止时刻、模型版本（第 1123–1127 行）。
5. 不进续跑目录、每次从头走都要重算的：开头准备、验伤停力度那几折、定系数那一折、汇总、算区间、出报告。
6. 抽查抽哪些场：在留出和全新窗口的**全部场次**里，用固定种子（第 93 行 `AUDIT_SEED`）抽 200 场（`replay.py` 第 37 行 `AUDIT_SIZE`），再按先后分到各周（第 806–823 行）；哪一周一场都没分到，那一周就不抽查（第 778 行）。抽查那两份现在是同时在内存里的（核对窗口读程序读的），附三改成一份一份来。
7. **现算的一周和从续跑目录读回来的一周，字节不一样**（审查窗口 12-27 在仓库测试用的小库上试出来的）：每场的近况按「近 6 场、近 20 场」存，现算时 6 和 20 是数字，读回来变成文字；写 `predictions.jsonl` 时按键排序，数字排成 6、20，文字排成 20、6。值一个不差。所以今天带续跑目录跑，中途接过的和没接过的，这个文件的字节就不同。
8. **回放还要三份文件，主干上都没有现成的：**
   - `--t157-selection`：程序钉死它的 SHA-256 必须是 `867e9503ac019029ebee67b8334bed313dab1747e054f06e62d124bace094f33`（第 90 行）。文件不在主干、也不在数据分支，在分支 `data/t157-offline-acceptance-20261206`（提交 `c73a55ad78fed6582fb3b75ec5b05396c687cf57`）的 `acceptance/2026-12-06-t157/selection.json`，6,714 字节；Claude 下下来对过，SHA 一样。
   - `--reconstruction`（还原回执，必给）：程序拿它对数据提交号、归档清单的 SHA、库的 SHA、库旁边状态文件的 SHA（第 914–925 行）。`src/` 里没有任何程序写它（Claude 搜过）；12-06 那回是手工做的（审查窗口说的）。
   - `--data-readiness`（数据前提回执，可不给）：样子是 `data_commit` 加 `confirmations` 两个键（第 928–938 行）。也没有程序写它。
   - 这三份的 SHA 都在 `input.json` 里，所以各台用的必须是**同一份**；各写各的，差一个字节续跑目录就对不上。`--as-of`、`--version`、`--source-pr` 三段也必须一样。
9. **产物里有两处每次跑都不一样**：`manifest.json` 的 `elapsed_seconds`（第 1216 行）、`README.md` 的「实际耗时 … 秒」（`t164_report.py` 第 393 行）；`SHA256SUMS` 跟着变。
10. **程序没有「只跑几周」的入口。** `run` 一开就是整个选参窗口加留出、全新窗口。到现在用的「三周短回放」是 #498 上的外挂脚本（评论 7919340185），绕开了 `run`，不走验力度、定系数、汇总、出报告。
11. **`selection.json` 里有每次都重算的数**：开头按月初拟合的系数（第 175 行算、第 209 行写进去）。审查窗口在小库上试：换一种 CPU 的算法路子，93 个数里 6 个差在最后一位。所以换一台机器重写这份文件，可能和自己锁的那份对不上。
12. **仓库里没有锁定的包版本。** `pyproject.toml` 第 15–17 行只写下限，没有锁文件。第 582 班（12-27）预测那一步实际装的是 numpy 2.5.5、pandas 3.1.2、scipy 1.18.1、SQLAlchemy 2.1.10，CPython 3.12.16（Claude 读的日志）；12-06 那回是 numpy 2.5.4、pandas 3.1.1（审查窗口说的）。跑一天，中间哪个包一更新，`input.json` 就对不上。
13. **`input.json` 还认代码**：提交号（第 902–904 行）和 `src/zucai` 每个程序文件的指纹（第 905 行）。算到一半主干合进任何一张单、换了提交，前面算的续跑目录全部作废。
14. **完整版从来没有从头到尾跑过。** 版本名不是 `t164-pre` 才走完整版（第 1061 行）；12-06 那回是 `t164-pre`，老口径，不验力度、不出选参明细。全部测试里没有一条调 `t164_replay.run`（Claude 搜过）。Codex 12-16 在整库上只跑到基准那一段（#434 评论 7745155717，它自己写「留出、多组对照的耗时和峰值还没实测」）。真跑到最后一步才出错的话，改一行程序，照第 13 条前面几十小时全作废。审查窗口 12-27 在测试用的小库上把完整版从头到尾试通了（`tests/test_t212_cache_order.py` 里那个小库，归档用数据 `da7b288d` 的真清单和真进度文件，版本 `t164-v1`，断网）：11 个文件全出齐，带不带续跑目录、接着跑、老口径都跑完。它换掉了几处才跑得起来：选参和留出的起止日、提交号、拜仁那场换成小库里的一场、「出错待核」那一段给空数、「伤停力度是零就停」那道关改成只记不停（小库的力度就是零，`t150_absences.py` 第 103 行照原样会停）。整库、真的归档还原、真的拜仁那场，没人试过。
15. **验力度那几步要读归档里别的东西**：`forecast_manifest.json` 和 `forecasts/2026-12-19/50069885477-1`（`t150_absences.py` 第 40–48 行）、`feed_manifest.json` 和游标文件（第 122–135 行）。归档只带几个文件夹不行，要那个数据提交的整份。
16. **留出窗口各周轻重差得多**：从 2026-07-01 起（`replay.py` 第 35 行），头三周只有 80、92、115 场，最重的是 08-31 那一周 538 场（审查窗口数的）。只试头几周，看不出内存和用时。
17. **搬运工会自己搬附件**（T217，已在主干）：两天以前的运行附件，不分哪条工作流、认不认得种类，都整个搬进 Release（`artifact_originals.py` 第 285–297 行；T217 单子第 154 行「认不出的新种类：默认整个搬」）。

**量到的和推的（核对窗口 12-27；机器 4 核、16 GB；整库，数据提交 `0e717f58e270b83a0e87faa23a043c80952aaaaf`）**

老程序，三周短回放、1 个进程：

| 段 | 10-18 | 10-25 | 11-01 |
| --- | --- | --- | --- |
| 基准选参（秒） | 184 | 77 | 92 |
| 候选打分，2 个候选（秒） | 1,142 | 74 | 83 |
| 选参明细（秒） | 1,818 | 1,664 | 1,654 |
| 留出 | 跑了 4,510 秒没跑完，停 | 没跑 | 没跑 |

- 开头准备 326 秒。程序自己的内存峰值：基准 6,677 → 候选 9,029 → 选参明细 10,500 MB，停的时候约 13,200 MB；整机最高 14,040 MB。
- 推的，不是量的：选参窗口约 49 周、留出加全新窗口约 26 周；基准加候选约 15 到 20 小时，选参明细每周约 1,700 秒、一共约 23 小时。
- 审查窗口 12-27 在小库上试的（断网，私有副本，主干 `c4d8997a`；仓库测试里带首发、伤停的那个小库，三周）：头一个进程选参，续跑目录复制三份，三个新进程各算一周（选参明细加留出，每场都抽查），合起来再收尾。收尾重算了 0 周；选参得分、选参明细、明细汇总、系数文件和一口气跑的逐字节相同；`predictions.jsonl` 值相同、字节不同（现状第 7 条）；加上「范围甲第 8 条」那一行以后，六个文件全部逐字节相同。整库、真的 GitHub 机器、接力、不同 CPU，它都没试。

省内存的新程序（附三那份改动打在 `c4d8997a` 上，同一份整库；断网，一次一个进程，计算库单线程，机器 15.7 GiB）：

| 跑什么 | 秒 | 进程最高 MB | 整机最高 MB |
| --- | --- | --- | --- |
| 留出 10-18，不含去掉四样（新开的进程，头一周） | 1,268／1,336（两遍） | 8,644 | 9,411 |
| 同一周的抽查，7 场 | 2,133／2,325（两遍） | 11,015 | 11,812 |
| 接着算留出 10-25，不抽查 | 118 | 10,221 | 11,038 |
| 去掉一样（`fouls`），10-18 | 1,139 | 8,363 | 9,142 |
| 接着去掉同一样，10-25 | 66 | 8,280 | 9,073 |
| 老程序去掉同一样，10-25 | 1,114 | 8,066 | 8,819 |

- 一样不一样：去掉 `fouls` 的 10-25 那一周，新老程序 411 场一个字节不差。抽查 7 场，对不上的 0，截点以后的数用了 0。
- 每个进程头一周贵，同一个月后面的周便宜。抽查每周都从空缓存算起，一周约 37 分钟，省不下来，但能分给几台机器。
- 推的：留出加全新窗口 26 周，一台机器 20 到 23 小时，其中抽查约 16 小时（核对窗口）。整轮一台机器从头跑到尾 58 到 66 小时（Claude 把上面几段加起来的）。
- **没量到的**：跨月那一周多少秒、内存多涨多少；前面几段跑完、在同一个进程里接着算留出，内存会不会更高（这次是新开进程直接算留出）；GitHub 机器上的任何一个数。前两样归验收丙第 4 条，后一样归验收丁。
- 跨月那一周，审查窗口 12-27 拿小一号的库量过（1,526 MB，新程序，一个进程接着算三周，没带去掉一样）：头一周 174.6 秒，同一个月的下一周 17.1 秒，跨进 11 月的那一周 26.4 秒；内存没涨（2,244 → 2,231 MB）。整库的还没量。
- 开头和收尾那几步，审查窗口 12-27 在同一个小一号的库上量了，推到整库乘 7.5（同一周两边比出来的：174.6 秒对 1,268／1,336 秒）：

| 步 | 小一号的库（秒） | 推到整库 |
| --- | --- | --- |
| 开头按月拟合 12 个月 | 103.5 | 约 13 分钟 |
| 验伤停力度（6 个月初，加拜仁那场） | 208.6，头一个月占一半 | 约 26 分钟 |
| 定系数那一折 | 14.9 | 约 2 分钟 |
| 汇总、算区间（7,781 场） | 37 | 一样 |

- 汇总会把 `predictions.jsonl` 里全部场次一次读进内存（`t164_report.py` 第 49–58、125–128 行）。审查窗口拿 7,781 场、530 MB 的仿真明细量：多占 1,711 MB，算完就放。照上面不带抽查那一行（整机 9,411 MB）加上去，约 11 GB。
- 同一份数据、同一个程序提交，还原两遍，库一个字节不差：核对窗口核 #498 时和 Codex 各在自己的机器上还原一遍，都是 6,693,752,832 字节、SHA-256 `851d0653d79af5e9e911e71aab030ef11084ebbdd61ce537e56d38f4e848c219`（评论 8084824389 第一节）。换了程序提交就会不同（同一条第三节：多建了几张空表）。选参接力靠的就是这一条。

**GitHub 机器（Claude 12-27 读的 GitHub 说明书）**

- 公开仓库的标准 Linux 机器：4 核、16 GB 内存、14 GB 盘（说明书的保底数），「free and unlimited on public repositories」。私有仓库的标准机器只有 2 核、8 GB。**所以本单的办法靠仓库一直公开。**
- 实际的盘比保底大得多：第 582 班预测那一步开头空着 87.87 GB，还原完整库以后还剩 78.91 GB，还原用了 467 秒（Claude 读的日志里「资源记录」那几行；审查窗口另看了第 565、578 班，说空 86 到 92 GB、还原 8 到 9 分钟）。盘放得下，可还原的次数不够分，见下一条。
- **GitHub 每小时让问 5,000 次，整个仓库共用，不是一台机器一份。** 还原一次整库约 1,100 次（要还原整库的那几个作业，第 580 到 583 班各自一共问了 1,073 到 1,111 次，几乎全花在还原上——这半句是推的）。Claude 12-27 读的日志，第 583 班：采集那个作业收尾剩 3,884 次，出预测那个作业自己用了 1,089 次、收尾剩 2,761 次，两边写的恢复时间是同一秒（12:40:05）。第 581 班也一样：3,910 减到 2,713，恢复时间都是 01:25:04。每天那条链一班就要还原两次（约 2,200 次），剩到 25 次就停（`github_api.py` 第 246–260 行）。所以一个小时里最多再容得下一两次还原；十台一起还原，每天的预测就出不来。
- 搬运工早有现成的规矩：动手以前问一次还剩几次（问余量不花次数，`artifact_github.py` 第 123–131 行），给每天那条链留够两次还原的（`restore_reserve`，第 57–68 行），不够就不动。
- `ubuntu-latest` 现在实际是 `ubuntu-26.04`（第 582 班日志第 17 行），每天那条链就跑在它上面。
- 一个任务最多 6 小时；免费版同时最多 20 个任务；一次运行的矩阵最多 256 个任务。大号机器对公开仓库也收钱，本单不用。

**五处坑（第 2、3 处是审查窗口读程序读出来的，没跑；第 1、4、5 处有现成的证据）**

1. **伤停凭证少了不报错。** 库旁边那一批凭证读不到就当没有，不停也不提示（`src/zucai/t110_absence_pages.py` 第 50–55 行）；`input.json` 不认凭证本身。哪一台少放了，算出来是错的，拼的时候照样收。核对窗口核 #498 时真踩过（评论 8084824389：「伤停凭证没放对，球员那部分空转，两种算法出了一样的分」）。审查窗口 12-27 在小库上也试了：拿走那份凭证，程序照跑、不报错，99 份预测（场次 × 版本）里 36 份变了，`input.json` 认的指纹一模一样。
2. **选参那一段也过 6 小时。** 基准加候选推约 15 到 20 小时，要分几棒接着算；每棒都得是同一种机器、同一个 Python，不然 `input.json` 对不上。
3. **先锁后开不能破。** 现在是参数锁好、验过力度、写下 SHA，才打开留出。拆开以后也得这样。
4. **不同的机器，最后一位数可能不一样。** #498 合并后核对（评论 8094765830）：同一份数据在 GitHub 的机器和核对窗口的机器上各算一遍，几率 3,180 个数一个不差，但有 92 个中间数差在最后一位，最多 2.8e-17。那一回只是一步预测；回放里拟合是一步步逼近的，最后一位会被放大。审查窗口 12-27 在小库上试：同一台机器、同一份库，只把 OpenBLAS 的路子从 SkylakeX 换成 Haswell，或者只关掉 numpy 的 AVX-512，几率最多差 1.5e-8，预期进球最多差 4e-8；整数、文字、命中一个没变。真换一台机器差多少，没人试过。
5. **几十份各自还原整库，会把每天的预测挤停。** 数在上面「GitHub 机器」第 3 条。

## 范围

### 甲、程序（`t164_replay.py`；别的文件能不动就不动）

**最先做的一步，排在所有改动前面**：在没改过的主干上，用小样本、`t164-v99` 这样的版本名（不是 `t164-pre` 就走完整版；`version_parameters.py` 第 18 行认任何编号），把完整版 `run` 从头跑到出齐全部文件，写成测试留下（参考见附四：5 项，没改过的主干上应当 3 过 2 不过，不过的是新做法那两项）。多一项不过，先把错贴在 PR 上、停下来等定，不往下做（现状第 14 条）。小样本上要换掉的那几处（窗口起止、拜仁那场、出错待核、力度是零那道关）只许在测试里换；**程序里那道关不许放宽**。

1. **「只选参」**：从头算到写完 `selection.json`、验完力度、写完 `t164-base.json` 和 `selection.sha256` 就停，不开留出。这三份一起往下传。带续跑目录；中途被掐掉以后重开能接着算。
2. **「只算这几周」**：给定已经锁好的 `selection.json` 和 `selection.sha256`、段名（选参明细、去掉一样、留出，三段里的一段）、哪几周；「去掉一样」还要给是哪一样（四样照 `t164_replay.py` 的 `TEAM_ABLATIONS`）：
   - 先对 `selection.json` 的 SHA，不一样就停；以后只读这一份，**不重写**；
   - 只算指定的那几周，结果写进续跑目录，名字和现在一口气跑时写的一样；
   - 不走验伤停力度、定系数、汇总、出报告；
   - 留出的抽查名单照现状第 6 条在全部场次里抽，再取自己那几周的，不许按自己那几周另抽。
   - 留出那几份里不带去掉四样的四列；四列由收尾那台从「去掉一样」那几份里取来，贴进 `predictions.jsonl`（附三就是这样贴的）。
3. **收尾**：续跑目录里各周都齐了以后，走原来的 `run` 出全部产物。
   - 加一个严格开关：打开时，基准、候选、选参明细、去掉一样、留出**五段**都只许读、不许现算，缺一周就停并写明是哪一段、哪一周；日志写明每段续上了几周、现算了几周。「还没有任何球队技术数据的那几周」本来就不算去掉一样（第 347 行起 `_same_team_ablation`），不能当成缺。
   - 收尾也直接读锁好的 `selection.json`、`t164-base.json`、`selection.sha256`，**不重写**（见现状第 11 条）；拿续跑目录里的得分再选一遍，选出来的参数、候选、主候选要和锁好的一样，不一样就停。
4. **开算以前验凭证**（三种跑法都要；拆开算的各份不走正式的还原步骤，这一道更不能省）：照库旁边 `stats_rows_manifest.json` 里 `injury_receipts` 列的，逐份对存在、大小和 `sha256`；缺一份或对不上就停，写明是哪一份。并把「凭证逐份核过、一共几份」写进续跑目录的 `input.json`：加在 `run` 第 1126 行那个字典里，不加进 `_snapshot`（`tests/test_t196_rules.py` 第 246–270 行拿空清单调它，加在里面旧测试就得改）。清单里没有这一栏时当 0 份，不报错。这样没核过的那台交上来的续跑目录，拼的时候对不上、会被拒。
5. **每台一份小回执**（文件名 Codex 定）：CPU 型号、Python 版本、`input.json` 的 SHA、`selection.json` 的 SHA、算了哪几周、每周多少秒、程序自己的内存峰值和整机最高、盘最少剩多少，两个指令集开关实际用的值（乙第 2 条）、四个包的版本，再加「不是空转」的三样数（看得到多少场、有人数的伤停多少队次、球员多少行）。三样数各台都按同一个截点数（回放截止那一刻），不按自己那几周数。收尾那台把各台的三样数和 SHA 跟自己的比，对不上就停。
6. **省内存，四处**（附三；审查窗口在小库、中等库上试过，核对窗口在整库上量过，见现状）：
   - 去掉四样那四遍，从「每周做四遍」改成「一样走完所有的周，扔掉，再换下一样」；
   - 去掉四样也用上按特征存的那份缓存（主干上不许用，第 475 行）；
   - 抽查那两份一份一份来，做完一份收一份；
   - 旧模型对照用完就放，不跟着整周占内存。
   - 要求：产出逐字节不变；抽查那两份照旧从空缓存算起；同一刻最多一份主折加一份复本；缓存里同一刻只有一套（去掉的是同一样）。抽查的规则、场次、种子不动。
7. `Checkpoint` 认输入的规矩只许加严（第 4 条那一处），不许放宽；不改种子、抽查场数、选参的任何规则。
8. **现算的和读回来的写成一样的字节**：`_weeks` 存完一周以后，从刚存的那个文件读回来再往下传（第 516–517 行后面加一行，审查窗口试过的写法见文末）。不带续跑目录的老跑法不受影响，产物和今天逐字节相同。带续跑目录的，`predictions.jsonl` 里「近 6 场、近 20 场」两个键的先后会和不带的不一样（值一样），这是已知的，写进文档。
9. **试跑开关**：每段从第几周起、连着算几周，都由参数给（不是只能取头几周，见现状第 16 条）。试跑的版本名用 `t164-v99`：用 `t164-pre` 走的是老口径、等于没试到；用 `t164-v1` 的话，试跑出的参数文件和以后真的那份同名。不给参数文件加「试跑」标记（`version_parameters.py` 第 32–42、72 行，字段一个不许多）。在 `Replay.fixtures`（第 404–405 行）一处裁就够（审查窗口读的；Codex 可以换地方，但只许一处）。开关和周数写进 `input.json`，试跑和真跑的续跑目录互相用不了；清单里的状态（第 1213 行）试跑时写「试跑」。试跑只为看跑不跑得通、用时、内存、字节：**试跑的成绩不看、不报、不贴**，留出的分不能提前看。
10. **还原回执由程序写**：照第 914–925 行要的那几样（数据提交号、归档清单的 SHA、库的 SHA、库旁边各状态文件的 SHA）从还原好的库写一份；里面不放时间、不放路径，同一份数据写两遍逐字节相同。要能单独对着一个现成的库文件和它旁边的文件跑（裁小的库也要另写一份），不能只长在还原那一步里。

### 乙、回放工作流（新文件）

1. 只能手动派（`workflow_dispatch`），不设定时。所有任务只读（`permissions: contents: read`），不写数据分支，不用仓库里存的任何密钥，不联网取体育数据。
   - **只派一次，四步在同一次运行里接着走**（后一步等前一步，见第 4 条）。同一次运行用的是同一个提交；段和段之间传附件不用另加权限。不做「另派一次接着上一次算」：取另一次运行的附件要多给一样权限（`actions: read`，审查窗口读的 GitHub 说明书）。
   - 哪一份没算完或中途坏了，用 GitHub 的「只重跑失败的任务」，提交不变。附件的名字带上是第几次运行，重跑时不撞名。
   - 派的时候填的，除了第 5 条那几样，还有两样：
     - **每棒限时**：默认 5 小时 15 分，试跑可以填短。
     - **第一次让哪一份停下**：只在试跑开关打开时认，默认空着。填了哪一份，那一份在 `github.run_attempt` 是 1 时报错退出，第 2 次照常算（12-28 改：看的是「和还原那一台是不是同一次」，见补正一第 1 条）；真跑填了就拒绝开跑。没有它，重跑时输入一样，坏的还是坏，验收丁第 1 条做不成。
   - 程序用哪个代码提交：派的时候填，检出的就是它（工作流文件来自派的那个分支，程序来自填的提交号）；日志和小回执里都印出来。
2. 机器写死 `ubuntu-26.04`（不写 `ubuntu-latest`；和每天那条链现在实际用的一样）。Python 钉到三位版本号，numpy、scipy、pandas、SQLAlchemy 四个包的版本号直接写在回放工作流里（照 Codex 开工时每天那条链实际装的写，PR 里写明）。每台都设两个指令集开关：`OPENBLAS_CORETYPE=Haswell`、`NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR"`（审查窗口在 numpy 2.5 上试过的名字；老名字 `AVX512F` 那一串在它那儿等于没关），日志里要印出来证明真的生效了。每个任务的时间上限留在 6 小时以内。
3. 自己一个并发组，不和每天那条链、补采共用；同时最多开 10 台，给每天那条链留位置（审查窗口算的：免费版一共只能同时跑 20 个任务，每天那条链、补采、赛前盯首发平时占 3 到 4 个，Codex 推一次代码要 8 个）。每份几周在派的时候填，默认这样分：
   - 选参明细 4 周一份，约 13 份；去掉一样，一样一份、走完全部周，4 份；留出连抽查 2 周一份，约 13 份。一共 30 份上下，10 台同时开，三拨。
   - 为什么这么小：GitHub 的机器快慢能差一倍（T250 单子里写了），照现状的秒数翻一倍，每一份还要在 5 小时 15 分以内。推的：选参明细 4 周约 2 小时多；留出连抽查 2 周、按中间跨一次月算约 2 小时多；去掉一样 26 周、六个月，约 2 小时多。
   - 「去掉一样」要是跨月涨内存涨得多、六个月放不下，就把一样再按周拆开，不用改程序。
4. 四步：
   - **选参**：一台，接力。每棒外面套限时（第 1 条填的那个数），到点掐掉，照样把续跑目录传上去，下一棒接着算；最后一棒交出锁好的 `selection.json`、`t164-base.json`、`selection.sha256`。棒数先写够（推 15 到 20 小时，机器慢一倍就是 30 到 40 小时，写 9 棒），前面算完了，后面的自动跳过。到点掐掉那一步不算失败；程序自己出错的照样算失败，两样要分得开。每一棒开头要白花半小时上下（12-16 那回停下再接，约 30 分钟才出头一个新结果，#434 评论 7745155717），限时别定得太短；哪一棒一个新结果都没多出来，就算失败，写明「限时太短」，后面的棒不再接。
   - **限时从这个任务开始那一刻算**：等次数、还原、开头准备都在里面；拆开算的各份、收尾也一样。从程序开跑才算的话，前面等久了会撞上 GitHub 的 6 小时，整个任务被掐，连续跑目录都传不上去。
   - **还原一次库**：一台，选参锁好以后才跑（附件只留 1 天，早跑了会过期）。照第 5 条还原整库，对过还原回执；把库文件、库旁边还原出来的全部文件、一张清单（每个文件的大小和 SHA-256）压成一个文件，存成这一次运行的附件，**只留 1 天**。压法 Codex 定。审查窗口在小库上试：1,526 MB 用 zstd 第 3 级压成 94 MB，压 1.1 秒，解开连对指纹 1.8 秒；整库它推几百 MB、一两分钟，没试过。
   - **拆开算**：拿到锁好的那三份、下到库的附件才开跑。选参明细、去掉一样、留出照第 3 条的份数分；一份里是挨着的几周，同一个月的尽量放一起（跨月那一周贵）。没算完的照样把算完的几周交上来，剩下的可以只重派那一份。
   - **收尾**：一台，拿齐全部小份和小回执，开严格开关走一遍，产物整包和整个续跑目录都存成运行附件（保存期设到最长）。
     - 同一周交了两份的（坏过、重跑过的那一份）：字节一样才收，不一样就停下，写明是哪一周。
     - 内存：对比和选参明细是一周一周流着读的（第 637–640、835–861 行，审查窗口读的）；汇总那一步把全部场次一次读进来，约多占 1.7 GB，推下来整机约 11 GB，装得下（见现状）。推的时间一个多小时，碰不到 6 小时。
5. 库和别的输入怎么带：
   - 归档：检出那个数据提交的整份，不能只取几个文件夹（现状第 15 条）。
   - 库，两种来法：
     - **自己还原**的只有两处：选参的每一棒（一棒接一棒，不会撞在一起）、「还原一次库」那一台。照同一个数据提交、走正式的还原步骤；它会逐份对伤停凭证的字节（`injuries_archive.py` 第 99、103 行，Claude 读的）。
     - **下附件**：拆开算的各份、收尾那台。下来先照清单逐个对 SHA-256，再走甲第 4 条，不向 GitHub 还原。
     - 附件过期了才重跑的那一份（比如隔天重跑坏掉的）：自己还原。几份一起重跑时要一份一份还原，不许同时（只管重跑，头一回照旧 10 台，见补正一第 1 条）；怎么排 Codex 定，PR 里写明。
   - **还原以前先问余量**（凡是自己还原的都要）：
     - 问一次还剩几次；给每天那条链留够两次还原的（用搬运工的 `restore_reserve`，不另写一套），再够自己这一次，才动手；不够就等到恢复那一刻再问。
     - 还原那一步把 `ZUCAI_GITHUB_RESERVE` 设成留给每天那条链的那个数（`stats_release.py` 第 223 行每次请求都看它）。真碰到底线，停的是这边，不是每天那条链；停了等到恢复再重来，最多重来两次，再不行就失败、写明白。
     - 问不到余量，当作不够，隔几分钟再问。
     - 等次数一共最多等 2 小时（问不到的那几回也算在里面），过了就失败、写明白。
     - 每次还原前后各剩几次，写进日志。
   - 还原回执：头一台（选参第一棒）照甲第 10 条写一份，往后各台都用这一份，和锁好的三份一起往下传；各台的库对不上它，程序自己会停（第 914–925 行）。
   - T157 选参文件：从分支 `data/t157-offline-acceptance-20261206` 取，取来先对 SHA（现状第 8 条）。
   - 数据前提回执：做成可填可不填的一项（试跑不给），给了就每一步用同一份。最后一次回放一定要给，见「以后要补」。
   - 数据提交号、代码提交号、`--as-of`、`--version`、`--source-pr`、试跑开关：派的时候填一次，每一步用同一套。
6. 每台的日志里写明：CPU 型号、内存和盘的最高占用、每周用时；下附件、还原的，各写前后剩几次。
7. **附件怎么留**（长期存放靠搬运工，本单不另做搬的任务，见现状第 17 条）：
   - 整库的附件只许有「还原一次库」那一个，真跑、试跑都只留 1 天。搬运工只搬两天以前的，碰不到它。库里的东西本来就在公开的 Release 里，没有多露什么。
   - 中间的附件（接力传的续跑目录、各份交上来的结果）：真跑留 3 天，试跑留 1 天，跟着试跑开关定。不留 2 天：搬运工搬的是两天以前的，正好撞上过期，哪个附件下不来，那一天的整天不打包、那一趟变红（`artifact_originals.py` 第 237–241 行）。留 3 天的会被搬运工顺手多存一份，多占点地方，不坏事。试跑的附件全部 1 天，过期就从 GitHub 的清单里消失，搬运工不会搬（审查窗口 12-27 拉过全部 3,532 个附件，标着过期的 0 个）。
   - 只有真跑时收尾那台的产物整包和续跑目录，保存期设最长；两天以后搬运工把它们搬进 Release。搬运工那几天会报一行「新种类」，是预期的。
   - 过期是从那一份传上去算的，不是从「坏了」算的：哪一份坏了要在三天之内重跑完，不然最早传的那几份过期、得重算。这一句写进「怎么派」。

### 丙、文档（回放那一半）

- `README.md`：新选项各补一行用法。
- `docs/ARCHITECTURE.md`：写清四步怎么接、续跑目录和库怎么传、靠仓库公开这个前提、次数是全仓库共用的。
- 「最后一次回放怎么派」的步骤（放哪 Codex 定）：库定稿 → 派一次（填数据提交号、代码提交号等）→ 盯着，坏了的那一份最好当天重跑（库的附件只留 1 天），最晚三天之内 → 两天以后看搬运工搬没搬 → 取产物。写明：**真跑用的代码提交号，就是试跑通过的那一个；换了提交，先重新试跑。**

### 丁、顺手带的两件（和回放无关）

1. **删掉试用的定时工作流**（T165-1）：它只为看「定时明写按 UTC」管不管用，12-10 有了结论：不管用（#374 评论 7579103184）。原定由 T165-2 删；T165-2 要所有者点头才开工，没有人点过头，它就一直空跑：到 12-27 22:02 跑了 100 次，11 次红（Claude 数的）。删四处：
   - `.github/workflows/schedule-timezone-probe.yml`；
   - `tests/test_t165_schedule_timezone_probe.py`；
   - `docs/ARCHITECTURE.md` 第 461 行那一句（主干 `8e3a4964`）；
   - `scripts/ci_test_timings.json` 里这份测试的那一行。
2. **采集电脑的说明书补两句**：`docs/RUNNER.md`「方式 A」最后一段（第 43–44 行）后面加一段：「重启监听以前先看两样：桌面上有没有已经开着的黑窗口，有一个就够，开第二个只会反复报已有会话，关掉正在干活的那一个会让那一班的竞彩步骤作废（2026-12-27 第 584 班）；电脑靠代理软件上网的，代理软件开着没有，没开就连不上 GitHub（2026 年 12 月里有 6 回）。」6 回是审查窗口翻日志数的。

## 不做

- 不动模型、选参规则、抽查规则、种子、抽查场数。
- 不省「选参明细每周准备 16 次、预测 20 次」「抽查每周两份、都从空缓存算起」这两处的时间（现在最花时间的两处），以后要省另出单。
- 不租机器，不用收钱的大号机器。
- 不动 `football-feeds.yml`、每天那条链、数据分支、正式参数文件；除了范围丁删的那一个，别的工作流文件都不动。
- 不给正式的定时加时区（T165-2 不做）。
- 不在本单跑最后一次回放本身，不换模型。

## 验收标准

**甲、Codex 交审时**（用离线样本；改前改后贴在 PR 上）

| 项 | 要看到 |
| --- | --- |
| 完整版走通 | 没改过的主干上，小样本、版本名 `t164-v99`，`run` 从头跑到出齐全部文件（附四：3 过 2 不过）；改完 5 项全过；测试留在仓库里 |
| 拆开再拼 | 小样本上：只选参 → 选参明细、留出各拆成三份，去掉一样拆成四份 → 收尾，和一口气跑（也带续跑目录）的比：`selection.json`、`selection.sha256`、`t164-base.json`、`goal_pricing_<版本>.json`、`predictions.jsonl`、`references.jsonl`、`coefficients.jsonl`、`summary.json` 八个逐字节相同；`manifest.json` 去掉 `elapsed_seconds`、`README.md` 去掉「实际耗时」那一行以后相同；`SHA256SUMS` 不比 |
| 老跑法（省内存那四处也靠这一行验） | 不带续跑目录时，八个数据文件和改之前逐字节相同；`manifest.json` 去掉 `elapsed_seconds`、`code_commit`、`code_files_sha256`，`README.md` 去掉「实际耗时」那一行以后相同（后两样程序一改就变，审查窗口试出来的） |
| 接力 | 选参中途掐掉、重开，产物和不掐的照上一行的比法相同；算完以后再派一棒，自动跳过；一棒没有新结果，算失败 |
| 先锁后开 | 没有 `selection.sha256`、或 SHA 对不上时，「只算这几周」不开算 |
| 凭证 | 少一份、大小不对、SHA 不对，三种都停，并写明是哪一份（库是下附件来的也一样）；没核过凭证的续跑目录，收尾时被拒 |
| 抽查名单 | 拆开以后各台抽查的场次合起来，和一口气跑的 200 场是同一批 |
| 严格开关 | 五段里任哪一段缺一周，收尾都停下并写明是哪一段、哪一周；本来就不算「去掉一样」的那几周不算缺 |
| 同一周两份 | 字节一样的收下；改掉一个字节，收尾停下并写明是哪一周 |
| 不重写 | 收尾前后 `selection.json` 的字节不变；把续跑目录里一个得分改掉，收尾重选对不上、停下 |
| 试跑开关 | 试跑的续跑目录拿去真跑被拒，反过来也被拒；清单里写「试跑」；真跑填了「第一次让哪一份停下」，拒绝开跑 |
| 还原回执 | 同一份库写两遍逐字节相同；库换一份，程序拒收 |
| 小回执 | 三样数或 SHA 对不上时收尾停下；三样数各份按同一个截点数、互相相等 |
| 工作流 | 测试读工作流文件：所有任务只读；限时从任务开始那一刻算；整库的附件只有「还原一次库」那一个、留 1 天；别的中间附件真跑 3 天、试跑 1 天 |
| 次数 | 测试（假的 GitHub，不联网）：余量够，马上还原；不够，等到恢复再问；问不到，当作不够；等满 2 小时就失败；还原到一半碰到底线，等恢复再来，两次以后失败。下到附件的那几份，一次还原的请求都不发。附件里少一个文件、或 SHA 不对，停下写明是哪一个 |
| 旧测试 | 用到回放的 8 份测试文件一条不用改、全过（`tests/test_t164_daily.py`、`test_t164_replay.py`、`test_t182_full_features.py`、`test_t182_selection_audit.py`、`test_t184_full_history.py`、`test_t189_cache_bytes.py`、`test_t196_rules.py`、`test_t212_cache_order.py`） |
| 体检 | 各节的数改前改后一样 |
| 顺手带的两件 | 那四处都没了，仓库里再搜不到 `schedule-timezone-probe`（`docs/tasks/` 里的老任务单除外）；别的工作流文件一个字没变；`docs/RUNNER.md` 只多那一段 |

**乙、DeepSeek 审查**：照 Claude 贴在 PR 上的清单。重点：没动选参和抽查的规则；`Checkpoint` 认输入的规矩没放宽；工作流全部只读、不用仓库里存的密钥、机器和 Python 写死、只派一次；还原整库的只有选参那几棒和「还原一次库」，动手以前都问了余量。

**丙、核对窗口合并前核**（同一台机器，断网）

1. 用裁小的库（核对窗口核 #498 时用过的那一份：3,228,581,888 字节，SHA-256 `a663439a90cc78b5821c68485893882d3f1efdc4c9c6b05e5b0d7f51fc74db62`，从数据提交 `3e27d7ccd5b99473cdf25257ebfd25bd9b195599` 裁的，见 #498 评论 8084824389 第二节；整库一口气跑内存不够），归档配同一个数据提交的整份，版本名用 `t164-v99`，试跑开关每段连着三周：带续跑目录一口气跑一遍；再照「只选参 → 拆开 → 收尾」跑一遍。两边照验收甲「拆开再拼」那一行的比法相同。
   - 另拿没改过的主干、不带续跑目录跑一遍，和改完的（也不带）比：八个数据文件逐字节相同。
   - 裁小的库走完整版，没人试过的两样（审查窗口列的）：力度那道关在裁小的库上过不过；伤停凭证那个文件夹在不在裁小的库旁边。真停在力度那道关，核对窗口照附四的做法用外挂脚本把它换成「只记不停」来比，程序不动，结论里写明；凭证不在就先照正式的还原步骤取齐。
   - 裁小的库要另写一份还原回执（范围甲第 10 条）。
2. 故意拿掉一份伤停凭证：停，写明是哪一份。
3. 整套测试和体检：没过的 0，体检的数不变。
4. 整库上照「只算这几周」跑两份：留出连抽查 2 周，中间跨一次月；去掉一样 3 周，中间也跨一次月。整机内存都不过 14 GB。报出：跨月那一周多少秒、内存多涨多少；去掉一样照这个涨法推到六个月，放不放得下。
5. 丙、丁都只报跑没跑通、用时、内存、字节一样不一样，不报成绩。

**丁、合并以后在 GitHub 机器上试跑**（核对窗口派，Claude 核；等数据进库以后再派，见补正一第 3 条）

1. 整库、版本名 `t164-v99`、试跑开关每段连着三周（留出那一段要含最重的 08-31 那一周），派一次、四步接着走完。选参那一段的「每棒限时」填短一点，自然分成两棒，接得上（照现状推，三周的选参连还原一个多小时；填多少派的时候定，一棒下来没有新结果就是太短，填长一点重派）。
   - 填「第一次让哪一份停下」，让一份坏掉，再用「只重跑失败的任务」重跑：前面成功的各份附件还取得到，提交号没变，收尾走得通。这一条 GitHub 上到底行不行，写单时没人试过。
2. 每台的小回执齐：内存整机最高在 14 GB 以下，盘没满，每个任务在 6 小时以内。贴出每次还原的库的 SHA-256，几次都要一样。试跑的附件（连整库那一个）一天后过期，搬运工没有搬它们。
   - **次数**：贴出每次还原、每次下附件前后各剩几次。下附件应当不花这 5,000 次（审查窗口照 GitHub 的说明推的，没试过）；花了就停下来另定。同一段时间里每天那条链的日志，没有一次因为次数不够停下。
3. 跨机器比（整库；裁小的库没有路送上 GitHub 的机器）：核对窗口拿这次试跑锁好的三份，自己照同一个数据提交、同一个程序提交还原整库（指纹先对上），在自己的机器上照「只算这几周」各算一点：选参明细 1 周、去掉一样 1 样 3 周、留出连抽查 1 周（08-31 那一周）。Python 和四个包的版本、两个指令集开关和回放工作流一样。照现状那两张表推，约两小时。
   - 和 GitHub 交上来的同名的周文件逐个比（文件名只跟参数和场次有关，对得上，审查窗口读的）。试跑的附件只留 1 天，当天下、当天比。
   - 先看是不是逐字节相同。不是的话，下面这些要一个不差：每一行「用上了／没用／没数据」、场数、命中数；几率和得分差不超过 1e-6。差在哪些数、最大多少，列出来；只报一样不一样和差多少，不报成绩本身。
   - 选参那一段不另外比：两边用的是同一份锁好的参数。
4. 验伤停力度、算区间、出报告各用了多少秒，报出来（整库没量过，推的见现状）。
5. 照量到的数推一遍：真跑约 49 周加约 26 周，每份几周、一共几份、多久算完，写在 PR 上。试跑只有三周，收尾的内存要另加全部场次那约 1.7 GB，再看过不过 14 GB。默认的分法不合适，改派的时候填的数，不改程序。

**戊、回执**：丁过了，Claude 在 PR 上发验收回执。丁有一条不过，不发，照实告诉所有者卡在哪。

## 以后要补（记进任务表）

- 次数是整个仓库共用的：以后不管什么活，要几台一起还原整库，都得先算次数（每小时 5,000 次，还原一次约 1,100 次）。
- 靠仓库一直公开：仓库要是改成私有，标准机器只有 2 核 8 GB，这个办法就不行了，要另想。
- 最后一次回放本身：数据补齐以后照「怎么派」的步骤跑。产物怎么留，到时候照 12-06 那回的老办法定：证据放单独一个分支（那回是 `data/t164-preliminary-20261206`，文件夹 `acceptance/2026-12-06-t164-preliminary/`，30 个文件），报告和参数文件进主干（`reports/` 只放说明和指纹清单）。
- 数据前提回执（`--data-readiness`）最后一次回放**一定要给**：不给的话，报告开头「前提」那张表有 5 行写「待核」（`t182_report_data.py` 第 194–198 行；六项见第 12–19 行）。由 Claude 写，每一项写满不满足和证据，开跑以前备好，每一步用同一份。
- 「结束方式不明」那四项要都是 0 才能开跑（T164 单子第 227 行）；数据 `c489c518` 上还是事件 5、技术统计 5（Claude 12-27 读的 `state/stats_coverage.json`）。不归本单，记在任务表第 29 件。
- 所有者 12-14 同意的「单选命中率」小表（T164 单子第 26、236–241 行）程序里还没有。另出的小单是 T247（已在主干）：只读回放出的 `predictions.jsonl` 和 `references.jsonl` 来算，回放跑完再跑，不动回放程序、不挡开跑。（`summary.json` 里四个玩法已经各有一个命中率，审查窗口看的；算的是 `t157_replay.py` 第 271–281 行的 `_measure`，`t164_report.py` 第 80 行用。它并列时取排在前面的、每一对各用各的场数、没有区间，和单子要的不是一回事。）
- 真跑完两天以后，Claude 看搬运工有没有把收尾那台的两个附件搬进 Release，对大小和 SHA，记进任务表；T242-3 从那里取 180 期的逐场概率。
- 两处最花时间的没动（见「不做」）：选参明细每周约 1,700 秒，抽查每周约 2,100 到 2,300 秒。整轮还是要一天上下，机器慢一倍就要两天多（Claude 照上面的数推的），返工一轮就再来一遍。
- 不同机器差最后一位：回放工作流里把两个指令集开关定死了，真换一台机器还差不差，要到验收丁才知道；差得超过 1e-6 就停下来另想办法。每天那条链不设这两个开关，本单不动它，所以每天算的和回放算的可能差在小数点后七八位（审查窗口试出来的量级），要不要对齐以后再定。选参要是换了机器，选出来的参数还一样不一样，丁不比（只比拆开算的那几段）；续跑的各棒靠 `input.json` 和两个开关守着。
- 包的版本只在回放工作流里钉死；每天那条链还是装当时最新的，仓库没有锁文件。要不要全仓库锁版本，另议。

## 和别的单子的关系

- T242-3（十四场、任九复式要新模型概率的那一半）要的「挑参数那 180 期的逐场概率」：续跑目录里就有，不用另出单、不用另改程序。选参明细那一段每周存的是逐场的（`_selection_data_week`，第 601–627 行）；T242 单子第 148 行已经写了「开跑时带上这个文件夹、跑完存好」。审查窗口在小库上拿它和留出那一段同一版、同一场的概率比过，9 场一字不差。本单要保证的是两件：收尾那台把整个续跑目录存成附件（乙第 4 条）；正式那一次跑完，搬到长期存放的地方（乙第 7 条）。
- T217 搬运工（已在主干）：本单靠它把真跑的两个附件搬进 Release，不改它。
- T251（搬运工的总数，12-27 晚转给了 Codex）：最好排在最后一次回放前面装上。回放一下子多出几十个只留 1 天、3 天的附件，成批过期，GitHub 报的总数更容易慢半拍，搬运工会整趟停。不挡本单，也不挡回放。
- T244（12-27 晚转给了 Codex）：改 `football-feeds.yml`，本单不动这个文件，谁先谁后都行。
- #542（T218-1）、草稿 #388（T170）：各动一个本单只读不改的文件，不撞。

## 补正一（2026-12-28，Claude）：四处

1. **「一台一台来」只管重跑，不管头一回**。审查窗口看 [#565](https://github.com/qw5563680/FOOTBALL/pull/565) 时查出来的：GitHub「只重跑失败的任务」会把整次运行的次数加 1。前面选参、还原哪一步坏过、重跑过一次，后面那三十份头一回开跑时次数已经是 2；照「次数是 1 才 10 台一起」判，三十份就变成一台一台跑，要好几天。改成看「这一次是不是还原那一台成功的那一次」：是，10 台一起；不是（附件可能过期了、要自己还原），一台一台来。「第一次让哪一份停下」照同一个办法认。
2. **真跑多两样检查**：版本名是 `t164-v99`（只给试跑用）、或者没给数据前提回执，都拒绝开跑。
3. **试跑排在数据后面**：英冠、巴甲、法乙（[T256](T256-three-leagues-api-details.md)）和要补的国内联赛（T197-2）的数据都进库以后再派。库会变大，现在整机最高已经到 11.8 GB（核对窗口量的），用小库试出来的内存作不了数。
4. **抽查开始以前，先放掉刚算完的那一份**（审查窗口找到、试过的）：抽查要自己从头搭两份新的，用不到留出那一份，今天却一直占着。`_holdout_week` 里 `if checked:` 那一段先放掉，再去抽查；算法不动。它在两份小一点的库上量：进程最高 1,697 → 1,468 MB、4,579 → 3,814 MB（两边都贴了 [T260](T260-shared-history-facts.md)），四份产出逐字节一样，用时没变。整库是核对窗口 12-28 量的（数据提交 `0e717f58`，留出 10-18 那一周 382 场，加抽查 7 场，也贴着 T260）：进程最高 7,148 → 6,311 MB，整机 7,987 → 7,145 MB，三份明细逐字节一样，抽查对不上 0；它那时同时在干别的，用时不作准。
5. 给 Codex 的原话和参考补丁在 [#565 的评论](https://github.com/qw5563680/FOOTBALL/pull/565#issuecomment-8128747509)。

## 附：写单时查过的

- 程序行：上面各条写的行号，Claude 12-27 用 `git show c4d8997a:<文件>` 对过。
- GitHub 说明书三页（12-27 下的）：机器规格、上限、计费。脚本和页面的指纹交核对窗口时一起给。
- 第 582 班（运行 51986644313）预测那一步的日志：机器镜像、盘、装的包、Python 版本，Claude 12-27 读的。
- T157 选参文件：Claude 下下来算过 SHA-256。
- 审查窗口 12-27 在仓库测试用的小库上试过的（Claude 没重试）：拆三份再拼、那一行改法、拿走凭证、换指令集路子。整库、真的 GitHub 机器、接力、真换一台机器，都没人试过。整库压成附件、下附件花不花次数，也没人试过。
- 省内存那四处：审查窗口试的（小库、中等库；它报：和开着的 9 个 PR 都不冲突，故意改坏 16 处全抓到），核对窗口在整库上量的。Claude 只对了 SHA-256、逐行读过，没跑。
- 没试过的：拆开算、接力、严格开关、工作流、还原回执、凭证那道锁，一行都没写过；用时凡写「约」「推」的都是推的。

## 附二：审查窗口试过的那一行（给 Codex 当参考，不用照抄）

`t164_replay.py` 的 `_weeks`，现在第 515–518 行那一段改成：

```python
                value = next(measured)
                if path is not None:
                    self.checkpoint.save(path, value)
                    # A fresh week and a resumed one must leave the same bytes.
                    value = json.loads(path.read_bytes())
                yield value
```

它说：在小库上，一口气跑（带续跑目录）和拆开拼的六个文件全部逐字节相同；相关的 5 个测试文件 34 项全过，旧测试一行没动。和附三合在一起也试过，续跑和现算的八个文件逐字节相同。整套测试没跑。

## 附三：审查窗口试过的省内存改动（给 Codex 当参考，不用照抄）

只动 `src/zucai/predict/goal_pricing/t164_replay.py`，打在主干 `c4d8997a` 上。9,448 字节，SHA-256 `87e36f84309e3299f4ebcc68fd948cbf8147b23c896ca3d60641bae19f84d6f8`。

它报：中等库（七个联赛、1.5 GB、三周、抽 6 场）进程最高 3,299 → 2,430 MB，1,407 → 1,177 秒，三份逐场文件和抽查结果逐字节相同；用到回放的 8 份老测试 103 项全过。

```diff
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 81a97a7..a7c333b 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -1,6 +1,7 @@
 """Freeze T164 selection and replay both variants without writing the formal model."""
 
 import argparse
+import gc
 import hashlib
 import json
 import logging
@@ -472,7 +473,7 @@ class Replay:
         from zucai.predict.goal_pricing.t164_context import prepare_fold
 
         features = None
-        if corpus is None and not excluded_team_features:
+        if corpus is None:
             features = self.feature_cache
             if sum(map(len, features.values())) >= MAX_FEATURE_CACHE_ENTRIES:
                 if self.metric_profile == FULL_METRIC_PROFILE:
@@ -647,35 +648,36 @@ class Replay:
         visibility = (
             {"inclusive_absences": True} if self.metric_profile == FULL_METRIC_PROFILE else {}
         )
-        cropped = self.corpus.truncated(cutoff, **visibility)
-        known_schedule = self.schedule.truncated(cutoff)
-        changed = _changed_truth(self.corpus, cutoff)
         subset = [batch[i] for i in sample]
-        cut = self._new_fold(
-            cutoff,
-            params,
-            corpus=cropped,
-            schedule=known_schedule,
-            cache={},
+
+        def rebuild(fixtures, view, mismatches, **options):
+            context = self._new_fold(cutoff, params, cache={}, **options)
+            targets = context.targets(fixtures)
+            audit["used_after_cutoff"] += future_rows_used(context.history, cutoff)
+            audit["used_after_cutoff"] += self._target_future_use(targets, cutoff)
+            for name, trial in variants.items():
+                rebuilt = context.fold.predict(trial, targets)
+                for index, row in zip(sample, rebuilt, strict=True):
+                    if _json(view(row)) != _json(view(observed[name][index])):
+                        audit[mismatches].append([batch[index]["match_id"], name])
+
+        # Each copy carries a whole fold with its own monthly fits. Two at once do not fit.
+        rebuild(
+            subset,
+            lambda row: row,
+            "truncation_mismatches",
+            corpus=self.corpus.truncated(cutoff, **visibility),
+            schedule=self.schedule.truncated(cutoff),
             players=self._player_history().truncated(cutoff, **visibility),
         )
-        regenerated_targets = cut.targets(subset)
-        jobs = self._new_fold(cutoff, params, corpus=changed, cache={})
-        outcome_changed = [dict(row, **dict.fromkeys(ACTUAL_FIELDS, 7)) for row in subset]
-        changed_targets = jobs.targets(outcome_changed)
-        audit["used_after_cutoff"] += future_rows_used(cut.history, cutoff)
-        audit["used_after_cutoff"] += self._target_future_use(regenerated_targets, cutoff)
-        audit["used_after_cutoff"] += future_rows_used(jobs.history, cutoff)
-        audit["used_after_cutoff"] += self._target_future_use(changed_targets, cutoff)
-        for name, trial in variants.items():
-            regenerated = cut.fold.predict(trial, regenerated_targets)
-            outputs = jobs.fold.predict(trial, changed_targets)
-            for index, rebuilt, changed_row in zip(sample, regenerated, outputs, strict=True):
-                key = [batch[index]["match_id"], name]
-                if _json(rebuilt) != _json(observed[name][index]):
-                    audit["truncation_mismatches"].append(key)
-                if _json(_inputs(changed_row)) != _json(_inputs(observed[name][index])):
-                    audit["outcome_mismatches"].append(key)
+        gc.collect()
+        rebuild(
+            [dict(row, **dict.fromkeys(ACTUAL_FIELDS, 7)) for row in subset],
+            _inputs,
+            "outcome_mismatches",
+            corpus=_changed_truth(self.corpus, cutoff),
+        )
+        gc.collect()
         audit["sample"].extend(batch[i]["match_id"] for i in sample)
 
     def version_weights(self, parameters, trial):
@@ -689,8 +691,8 @@ class Replay:
             weights["monthly_cutoff_utc"] = context.receipts["monthly_cutoff_utc"]
         return weights
 
-    def _holdout_week(self, week, parameters, variants, primary):
-        cutoff, batch, checked = week
+    def _former_predictions(self, cutoff, batch, parameters):
+        """Predict with the former models. Nothing of their folds outlives this call."""
         rows, targets, prepared = self._old_fold(cutoff, batch)
         _, old = fit_pair(prepared, cutoff, BASELINE)
         t157 = T157Fold(
@@ -705,14 +707,34 @@ class Replay:
             "t148-v1": [old.predict(t) for t in targets],
             "t157-b": t157.predict(self.t157_trial, targets),
         }
-        context = self._new_fold(cutoff, parameters)
-        current_targets = context.targets(batch)
-        if self.metric_profile == FULL_METRIC_PROFILE:
-            predictions["t164-base"] = [context.baseline.predict(t) for t in current_targets]
-        else:
+        if self.metric_profile != FULL_METRIC_PROFILE:
             _, base = fit_pair(prepared, cutoff, parameters)
             predictions["t164-base"] = [base.predict(t) for t in targets]
-        targets = current_targets
+        return predictions
+
+    def _keep_caches(self, excluded):
+        """Hold the monthly fits and training features of one set of metrics at a time."""
+        for cache in (self.component_cache, self.feature_cache):
+            for key in [key for key in cache if key[2] != excluded]:
+                del cache[key]
+        # Folds sit in reference cycles through their own lru_caches.
+        gc.collect()
+
+    def _ablation_week(self, week, parameters, trial, feature):
+        """Score one week without one team metric. The other weeks reuse its fits."""
+        cutoff, batch = week
+        self._keep_caches((feature,))
+        masked = self._new_fold(cutoff, parameters, excluded_team_features=(feature,))
+        return masked.fold.probabilities(trial, masked.targets(batch))
+
+    def _holdout_week(self, week, parameters, variants, primary):
+        cutoff, batch, checked = week
+        predictions = self._former_predictions(cutoff, batch, parameters)
+        self._keep_caches(())
+        context = self._new_fold(cutoff, parameters)
+        targets = context.targets(batch)
+        if self.metric_profile == FULL_METRIC_PROFILE:
+            predictions["t164-base"] = [context.baseline.predict(t) for t in targets]
         coefficients = []
         for name, trial in variants.items():
             predictions[name] = context.fold.predict(trial, targets)
@@ -743,15 +765,6 @@ class Replay:
             receipt = next(entry for entry in coefficients if entry["variant"] == primary)
             receipt["expected_lineup_models"] = context.personnel.expected.receipts()
         same_team_inputs = _same_team_ablation(self.corpus.first_team_technical_utc, cutoff, trial)
-        for feature in TEAM_ABLATIONS:
-            if same_team_inputs:
-                probabilities = [prediction["probabilities"] for prediction in predictions[primary]]
-            else:
-                masked = self._new_fold(cutoff, parameters, excluded_team_features=(feature,))
-                probabilities = masked.fold.probabilities(trial, masked.targets(batch))
-            predictions[f"team_without_{feature}"] = [
-                {"probabilities": item} for item in probabilities
-            ]
         audit = dict(
             sample=[],
             truncation_mismatches=[],
@@ -832,12 +845,31 @@ class Replay:
             ):
                 comparisons = Comparisons(session)
                 markets = comparisons.markets(fixtures)
+                # One feature through all its weeks, so only one set of monthly fits is held.
+                first = self.corpus.first_team_technical_utc
+                trial = variants[primary]
+                weeks = [week for week in folds if not _same_team_ablation(first, week[0], trial)]
+                ablations = {
+                    feature: {
+                        cutoff: probabilities
+                        for (cutoff, _), probabilities in zip(
+                            weeks,
+                            self._weeks("_ablation_week", weeks, parameters, trial, feature),
+                            strict=True,
+                        )
+                    }
+                    for feature in TEAM_ABLATIONS
+                }
                 result = self._weeks("_holdout_week", jobs, parameters, variants, primary)
                 offset = 0
                 for (cutoff, _, _), (rows, terms, week_audit) in zip(jobs, result, strict=True):
                     blind = comparisons.blind(cutoff)
-                    for row in rows:
+                    for index, row in enumerate(rows):
                         key = row["match_id"]
+                        full = row["predictions"][primary]["probabilities"]
+                        for feature, scored in ablations.items():
+                            item = scored[cutoff][index] if cutoff in scored else full
+                            row["predictions"][f"team_without_{feature}"] = {"probabilities": item}
                         models.write(_json(row))
                         references.write(
                             _json(
```

## 附四：审查窗口写的完整版测试（给 Codex 当参考，不用照抄）

5 项。13,319 字节，SHA-256 `ce5bc598f296fdb5ec87bd0bcf7bdc720b2ab135bc8030c6ea8f4816716e5aac`。它报：没改过的主干上 3 过 2 不过（不过的是「一次一套、一次一份」和「每一样等于单独算」那两项，新做法才有），加上附三以后 5 项全过。Claude 没跑，只对过 SHA-256、逐行读过。

只在测试里换了几处：选参和留出的起止日、拜仁那场、力度那道关（照真的判，判词记下来，不停；测试还查它真的说了话）、T157 选参文件的 SHA，并给小库补上回放要去掉的那四样指标。提交号走真的 git，「出错待核」走真的程序。第二条测试要等范围甲第 8 条那一行加上以后，`predictions.jsonl` 才能改成逐字节比。

```python
"""The complete t164_replay.run, formal profile, on the small offline library."""

import gc
import json
import sys
from copy import deepcopy
from hashlib import sha256
from weakref import ref

import pytest
from sqlalchemy import inspect, select

from test_injuries_storage import injury_database as injury_database
from test_t212_cache_order import archive as archive
from zucai.db import get_engine, session_scope
from zucai.models import MatchStat
from zucai.predict.base import utc
from zucai.predict.goal_pricing import t150_absences, t164_replay
from zucai.stats_audit import audit_files

VERSION = "t164-v99"
DATA_COMMIT = "a" * 40
WINDOWS = dict(
    SELECTION_START=utc("2024-09-16T00:00Z"),
    HOLDOUT_START=utc("2024-10-01T00:00Z"),
    FRESH_START=utc("2024-10-07T00:00Z"),
)
DATA = (
    "predictions.jsonl",
    "references.jsonl",
    "coefficients.jsonl",
    "selection.json",
    "selection.sha256",
    "t164-base.json",
    f"goal_pricing_{VERSION}.json",
    "summary.json",
)


def _digest(path):
    return sha256(path.read_bytes()).hexdigest()


def _save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _frozen():
    def side(name, players):
        records = [
            dict(match_id="fd:target", side=name, player_name=f"缺{key}", player_id=str(key))
            | dict(status="确定缺阵", reason="伤", source="apif", source_date=None, run_id="1-1")
            | dict(evidence=dict(raw_location="x", raw_sha256="0" * 64))
            | dict(collected_utc="2024-09-10T09:00:00+00:00")
            for key in players
        ]
        return dict(
            status="已列出",
            reason_code=None,
            missing_n=len(records),
            questionable_n=0,
            records=records,
        )

    return {"fd:target": dict(home=side("home", (10, 12)), away=side("away", (51,)))}


def _add_ablated_metrics(database):
    """Give every side with stored statistics the four metrics that the replay leaves out."""
    engine = get_engine(database)
    with session_scope(engine) as session:
        kept = {(row.match_id, row.side): row for row in session.scalars(select(MatchStat))}
        fields = [column.key for column in inspect(MatchStat).columns if column.key != "id"]
        for number, ((_, side), row) in enumerate(sorted(kept.items()), 1):
            for offset, key in enumerate(t164_replay.TEAM_ABLATIONS, 1):
                value = float(number * offset % 7)
                changes = dict(stat_key=key, record_key=f"{side}:{key}", unit="count")
                values = {name: getattr(row, name) for name in fields} | changes
                session.add(MatchStat(**values | dict(raw_value=value, value=value)))
    engine.dispose()


@pytest.fixture
def inputs(archive, tmp_path, monkeypatch):
    """Everything replaced here belongs to the sample. The program itself stays untouched."""
    _add_ablated_metrics(archive)
    loaded = [
        module
        for name, module in list(sys.modules.items())
        if name.startswith("zucai.predict.goal_pricing.t1") and module is not None
    ]
    for name, start in WINDOWS.items():
        for module in loaded:
            if hasattr(module, name):
                monkeypatch.setattr(module, name, start)
    monkeypatch.setattr(t150_absences, "EXAMPLE", "fd:target")
    monkeypatch.setattr(
        t150_absences, "read_example", lambda _: (utc("2024-09-10T11:00Z"), _frozen())
    )
    # The sample has too few rows for a strength above zero. Record the verdict, never relax it.
    verdicts = []

    def verdict(latest, sample, *, real=t150_absences.check_strength):
        try:
            real(latest, sample)
        except ValueError as error:
            verdicts.append(str(error))

    monkeypatch.setattr(t150_absences, "check_strength", verdict)

    source = tmp_path / "archive"
    count = dict.fromkeys(("statistics", "events", "lineups", "players"), 0)
    part = dict(fixtures=0, collected=count, pending=0, review_pending_by_endpoint=count)
    progress = dict(observed_utc="2024-10-14T00:00:00Z", current=part, history=part)
    coverage = source / "state/stats_coverage.json"
    _save(coverage, dict(rows=[], fixture_progress=progress, direct_unknown_period=count))
    _save(
        source / "feed_manifest.json",
        dict(
            created_utc="2024-10-14T00:00:00Z",
            files={"state/stats_coverage.json": _digest(coverage)},
            collection=dict(stats=dict(stats_progress=progress)),
        ),
    )
    trial = dict(variant="t157-b", shrinkage=10, opponent_adjusted=False, motivation=0)
    selection = tmp_path / "t157-selection.json"
    _save(selection, dict(selected={"t157-b": trial}))
    monkeypatch.setattr(t164_replay, "T157_SELECTION_SHA", _digest(selection))

    base = archive.parent
    ingest = base / "state/audit/stats_ingest_audit.csv"
    sidecars = (
        base / "state/stats_rows_manifest.json",
        base / "state/audit/injuries_ingest_audit.csv",
        *(audit_files(ingest) or [ingest]),
    )
    receipt = tmp_path / "reconstruction.json"
    _save(
        receipt,
        dict(
            data_commit=DATA_COMMIT,
            manifest_sha256=_digest(source / "feed_manifest.json"),
            database=dict(sha256=_digest(archive)),
            sidecars={
                path.relative_to(base).as_posix(): dict(sha256=_digest(path)) for path in sidecars
            },
        ),
    )

    def replay(name, **options):
        out = tmp_path / name
        t164_replay.run(
            archive,
            source,
            out,
            data_commit=DATA_COMMIT,
            source_pr="T245",
            t157_selection=selection,
            reconstruction=receipt,
            version=VERSION,
            **options,
        )
        return out

    replay.verdicts = verdicts
    return replay


def _rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_full_replay_writes_every_product_and_repeats_byte_for_byte(inputs, tmp_path):
    first, second = inputs("first"), inputs("second")
    assert {path.name for path in first.iterdir()} == {
        *DATA,
        "manifest.json",
        "README.md",
        "SHA256SUMS",
    }
    assert {name: _digest(first / name) for name in DATA} == {
        name: _digest(second / name) for name in DATA
    }
    receipts = [json.loads((path / "manifest.json").read_bytes()) for path in (first, second)]
    for receipt in receipts:
        assert receipt.pop("elapsed_seconds") > 0
    assert receipts[0] == receipts[1]
    reports = [(path / "README.md").read_text(encoding="utf-8") for path in (first, second)]
    kept = [[x for x in text.splitlines() if "实际耗时" not in x] for text in reports]
    assert kept[0] == kept[1] and len(kept[0]) + 1 == len(reports[0].splitlines())
    windows = json.loads((first / "summary.json").read_bytes())["blocks"]
    assert all(windows[name]["n"] for name in ("holdout", "fresh"))
    # The real gate must still speak on this sample: nothing above relaxed it.
    assert len(inputs.verdicts) == 2 and all("力度" in text for text in inputs.verdicts)


def test_checkpoint_keeps_the_values_of_an_uninterrupted_replay(inputs, tmp_path):
    whole = inputs("whole")
    saved = tmp_path / "saved"
    fresh, resumed = inputs("fresh", checkpoint=saved), inputs("resumed", checkpoint=saved)
    for out in (fresh, resumed):
        for name in DATA:
            if name == "predictions.jsonl":
                assert _rows(out / name) == _rows(whole / name)
            else:
                assert (out / name).read_bytes() == (whole / name).read_bytes(), name


def test_comparison_holds_one_set_of_fits_and_one_copy_at_a_time(inputs, monkeypatch):
    prepare, compare = t164_replay.Replay._new_fold, t164_replay.Replay.compare
    folds, alive, held, copies = [], [], [], []

    def comparing(self, *arguments):
        # Selection is over. Only the folds and fits of the comparison count below.
        folds.clear(), alive.clear(), held.clear(), copies.clear()
        return compare(self, *arguments)

    def former(*arguments, build=t164_replay.T157Fold, **options):
        fold = build(*arguments, **options)
        folds.append(ref(fold.form))
        return fold

    def counted(self, cutoff, parameters, **options):
        if "corpus" in options:
            results = options["corpus"]._results
            later = results.loc[results.kickoff_utc >= cutoff, "home_goals"]
            copies.append((dict(options["cache"]), sorted(set(later))))
        fold = prepare(self, cutoff, parameters, **options)
        folds.append(ref(fold.technical))
        alive.append(sum(item() is not None for item in folds))
        held.append(
            {key[2] for cache in (self.component_cache, self.feature_cache) for key in cache}
        )
        return fold

    monkeypatch.setattr(t164_replay.Replay, "compare", comparing)
    monkeypatch.setattr(t164_replay.Replay, "_new_fold", counted)
    monkeypatch.setattr(t164_replay, "T157Fold", former)
    # The recent form of a fold is a reference cycle through its own lru_cache.
    # Only a collection that the program asks for may free it here.
    gc.disable()
    try:
        inputs("counted")
    finally:
        gc.enable()
    # The week itself and one of its two rebuilt copies.
    assert max(alive) == 2
    assert all(len(names) == 1 for names in held)
    # Every feature goes through all weeks before the next one starts.
    order = [names for names in (tuple(*names) for names in held) if names]
    assert order == [(name,) for name in t164_replay.TEAM_ABLATIONS for _ in range(2)]
    # Both copies start from nothing remembered: one without later scores, one with wrong ones.
    assert copies == [({}, []), ({}, [7])] * 2


def test_each_ablation_equals_a_fold_prepared_on_its_own(inputs, monkeypatch):
    # Goals alone would win on this sample, and then no team metric is read at all.
    def both(trial_type, score, *, axes, real=t164_replay.tune_trials):
        axes = [(key, ("both",) if key == "form_mode" else choices) for key, choices in axes]
        return real(trial_type, score, axes=tuple(axes))

    monkeypatch.setattr(t164_replay, "tune_trials", both)
    shared, own = t164_replay.Replay._ablation_week, {}

    def alone(self, week, parameters, trial, feature):
        cutoff, batch = week
        options = dict(corpus=self.corpus, cache={}, excluded_team_features=(feature,))
        fold = self._new_fold(cutoff, parameters, **options)
        expected = fold.fold.probabilities(trial, fold.targets(batch))
        scored = shared(self, week, parameters, trial, feature)
        for index, (row, item, other) in enumerate(zip(batch, scored, expected, strict=True)):
            assert t164_replay._json(item) == t164_replay._json(other)
            # A week of this sample repeats one pairing. Mark each match to see where it lands.
            item["had"]["h"] -= index * 1e-6
            item["had"]["a"] += index * 1e-6
            own[row["match_id"], f"team_without_{feature}"] = json.loads(t164_replay._json(item))
        return scored

    monkeypatch.setattr(t164_replay.Replay, "_ablation_week", alone)
    out = inputs("shared")
    names = [f"team_without_{feature}" for feature in t164_replay.TEAM_ABLATIONS]
    kept = {
        (row["match_id"], name): row["predictions"][name]["probabilities"]
        for row in _rows(out / "predictions.jsonl")
        for name in names
    }
    assert kept == own
    # The sample tells all four apart, so a mixed-up column cannot pass unnoticed.
    columns = [[item for (_, name), item in kept.items() if name == wanted] for wanted in names]
    assert all(a != b for i, a in enumerate(columns) for b in columns[:i])


def test_audit_still_reports_what_either_copy_disagrees_with(inputs, monkeypatch):
    verify = t164_replay.Replay._verify_fold
    changed = []

    def tampered(self, cutoff, batch, params, variants, observed, sample, audit):
        index, name = sample[0], sorted(variants)[-1]
        row = deepcopy(observed[name][index])
        observed = dict(observed, **{name: [*observed[name]]})
        observed[name][index] = row
        if not changed:
            # A probability alone concerns the truncated copy.
            row["expected_home_goals"] += 1e-9
        else:
            # An input concerns both copies.
            t164_replay._inputs(row)["absence"]["home"]["known"] = "改过"
        changed.append([batch[index]["match_id"], name])
        return verify(self, cutoff, batch, params, variants, observed, sample, audit)

    monkeypatch.setattr(t164_replay.Replay, "_verify_fold", tampered)
    monkeypatch.setattr(t164_replay, "future_rows_used", lambda *_: 1)
    monkeypatch.setattr(t164_replay, "_full_target_future_use", lambda *_: 10)
    audit = json.loads((inputs("tampered") / "manifest.json").read_bytes())["audit"]
    assert len(changed) == 2 and audit["checked"] == len(audit["sample"]) > 2
    assert audit["truncation_mismatches"] == changed
    assert audit["outcome_mismatches"] == changed[1:]
    # The week itself and both of its copies, in both weeks.
    assert audit["used_after_cutoff"] == 2 * 3 * (1 + 10)
```
