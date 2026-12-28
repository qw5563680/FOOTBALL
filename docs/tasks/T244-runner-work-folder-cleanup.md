# T244 急修：采集电脑上每一班留下的文件夹，用完自己删

## 来源

- 2026-12-27 02:29（北京时间，下同）第 582 班（运行 `51986644313`）竞彩那一步失败（任务 `160745006879`）。日志第 319 行：剩余空间 11 MB；还原存档时报 `database or disk is full`（Claude 读的日志）。前两班（第 580、581 班）这一步成功，日志里没有空间不足的字样（Claude 查的）。
- 所有者 12-27（电话窗口带来，系统照录）：02:39「还有更好的方案吗？我那个电脑的内存本来就不大」；02:40「以后数据多了，那个家里的那台电脑是不是会放不下？你得考虑这个问题啊。」；02:44「…家里的那台台式电脑作为服务器采集的，d盘只有。五百个 G，但是应该用了很多了…但是得让经理想一个完美的方案。…」。02:44 在 Claude 窗口直接说今晚不在那台电脑旁边，清不了。
- 审查窗口 12-27 02:32、02:48、02:50 的数和建议、核对窗口 02:41 的数（都是数据；下面标「审查窗口量的」「核对窗口数的」的是它们的，**Claude 没重量**）。审查窗口 03:40、03:54 对两稿的回话（头一次要补 5 条、3 处数要改、一版参考写法；第二次再改 4 处）已经并进来；哪些是它查的、哪些 Claude 自己对过，下面逐处写明。
- 规矩：`AGENTS.md`「每天的预测出不来或者出错，照旧马上修，不等凑齐」。盘不清，每一班竞彩那一步都失败：新开售的比赛、官方赛果、赔率记录、十四场新一期的名单都进不来（已经在库里的比赛预测照出）。
- **开工要等所有者说「做 T244」。**

## 大白话

- 家里那台采集电脑，每一班都在自己盘上新建一个文件夹，下一份库来用。用完从来不删，一班一个，把 D 盘攒满了。
- 改成三件：每一班开头先把以前留下的清掉；收尾把自己这一班的删掉；每一班在日志里记一行「盘还剩多少」，不够就直接停下、用中文说清楚。
- 删这些文件夹不丢数据：采回来的东西每一班都传到 GitHub 了。只有「没传上去」的那几班留着不删；传上去了、但数据没发布成功的那一班，多留 7 天再删。

## 怎么交

- 实现：Codex。分支 `codex/T244-runner-work-folder-cleanup`，PR 标题 `【AI交接】T244: 采集电脑每班的工作文件夹用完就删`。
- 审查：DeepSeek。合并前核对：核对窗口（验收第 2 条）。
- **改流程文件，DeepSeek 的令牌合并不了，要所有者自己点合并。**
- 合并后要确认：核对窗口派一班 `operation=sync`（只跑竞彩那一步；派之前、派之后都看队列），Claude 照验收第 3 条看日志、发回执。所有者那时候还没手动清盘的话，这一班就是头一次自己清的那一班。
- 不排队、不等凑齐。没装上以前，每跑成一班还是多留一个文件夹。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会和别的单子改到同一个文件**：开着的 #542、#545、#546、#548、#549、#550、#551、#497、#388 都不改 `.github/workflows/football-feeds.yml`、`docs/RUNNER.md`（Claude 12-27 查了各自的文件清单；#551 只改探路的三个文件；#542 改的是另一个流程文件 `football-pregame-lineups.yml`）。`README.md`：#548、#549、#388 也改，都不在第 568–570 行。`docs/ARCHITECTURE.md`：#542、#545、#546、#548、#549、#550、#388 也改，都不在第 1662 行；#497、#551 不改。没开工的单子里，T225-1 也改 `football-feeds.yml`，改的是 `apis`、`scoreboard` 两个任务（T225 第 305 行）；本单只改 `sporttery`、`jc-catalogue` 两个任务。同一个文件不同段，后交审的先把主干并进来。
2. **数法**：本单不改任何数据，也不改采什么、存什么。体检命令不走这一步，这是急修（`AGENTS.md`「体检的数跟着任务单走」末尾的例外），没有先跑体检。
3. **实现者拿不拿得到同一份数据**：测试只用临时目录里现造的文件夹。那台电脑上现在有多少个文件夹、多大，谁都看不到，要等装上以后头一班的日志（验收第 3 条）。

## 现状（主干 `c4d8997ad9ac72d2d465fdc90bfa95c4a37cb4ed`；除写明的以外是 Claude 读流程文件得出的，没在那台电脑上看过）

1. 在那台电脑上跑的任务有五个：`sporttery`（第 1557–1634 行，每天每一班都跑）、`jc-catalogue`（第 649–763 行，手动探测才跑），还有三个手动探测 `okooo-public-probe`、`backup-source-probe`、`sfc-draws-probe`（第 498 行起，用的是系统临时目录 `$RUNNER_TEMP`）。
2. `sporttery`：第 1565 行 `WORK_DIR: work-sporttery-<运行号>-<第几次>`；第 1567–1575 行检出代码到 `app`、检出数据分支到 `cloud-data`（`fetch-depth: 0`，整段历史）；第 1600 行 `mkdir "$WORK_DIR"`，在里面还原库、采集；第 1608–1626 行两步上传附件（恢复包 `if: always()`，原件 `if: !cancelled()`，两步都是 `if-no-files-found: ignore`）。**没有哪一步删这个文件夹。** `jc-catalogue` 同样：第 654 行 `WORK_DIR: work-jc-catalogue-…`，第 732 行 `mkdir`，第 744–755 行一步上传，不删。
3. 一班留下多大：最近几天约 1 GB（审查窗口量的第 581 班附件：`state` 8,076 个文件 817 MB，加库 229 MB；核对窗口在数据 `0e717f58` 上用程序自己的还原量的是库 229,400,576 字节、`state` 569 MB），早先小得多（审查窗口量的数据分支 `state`：11-08 是 84 MB、11-18 是 324 MB、12-08 是 414 MB、12-22 是 943 MB）。建过文件夹的一共 290 班（竞彩 278、目录探测 12；审查窗口用接口逐班查的），它估加起来 170–200 GB、185 万个文件上下（估的）；近 7 天 43 个（它数的）。**D 盘 500 GB 不全是这些文件夹占的，清完能空出多少现在说不准。** 其中真要从家里抓的只有 28 个文件、1.03 MB（审查窗口量的）。
4. `README.md` 第 568–570 行写着：自建运行器的 `work-sporttery-<run>-<attempt>/publication-recovery/`「仍保留本地副本」。当时是有意留的（附件上传也可能失败）；留法是整个文件夹都不删。`docs/RUNNER.md` 第 101 行另写着「采集机上的待核对现场留存到审查完成」（说的是发布被原件保护拒绝的那种班）。
5. 哪几班的本地文件夹里有 GitHub 上没有的东西（Claude 12-27 用接口看了下面 4 班每一步的结论）：**第 198 班**（运行 `44282122691`）数据发布成功、两步上传都失败，原件只在那台电脑上；**第 520 班**（`50502997101`）发布成功、原件传上去了，只有恢复包那一步上传失败。第 126 班（`42950468933`）、第 201 班（`44350174789`）停在「Set up job」，文件夹没建过。另外 286 班的原件附件都还在 GitHub 上、没过期；第 86、305、582 班停在还原那一步，什么都没采到（这一句是审查窗口查的）。
6. 盘满时的表现：还原到一半报错，临时目录还删不掉（日志里有 `PermissionError: [WinError 32]`，文件被占用）。预测那一步不等竞彩成功（第 1096–1097 行，第 582 班就是这样往下跑的）；日报那一步会收到竞彩这一步的结果（第 1380、1386 行 `--jc-sync-status`）；第 582 班的日报照实写了一行「竞彩同步失败（run 51986644313），还有 15 场已开球未核对；失败阶段未记录。…」，每一批预测下面有「本批预测已标记竞彩数据未确认更新，不能视为本次最新采集数据。」（Claude 读的，#287 评论 `8099690904`）。
7. 管着这两个任务的现有测试都是按步骤标题找的，不按第几步：`tests/test_early_schedule_workflow.py` 第 247–255 行、`tests/test_publish_recovery.py` 第 90–99 行、`tests/test_stats_workflow.py` 第 427–432 行。加步骤、给上传步骤加 `id` 不会碰到它们（Claude 读的，没跑）。
8. **中文和编码**：这台电脑自带的 PowerShell 读步骤脚本按系统的老编码读，不按 UTF-8。主干已有测试拦着：`tests/test_t91_github_api_workflow.py` 第 125–141 行 `test_powershell_step_scripts_are_ascii_only`（流程文件里 `shell: powershell`、用 `run: |` 写的步骤，脚本正文只许有 ASCII 字符；同名的步骤它只查到一段，见范围第 5 条）；现成的写法在第 1627–1634 行「Summarize GitHub API calls」：中文放 `env:`，脚本里只引用。审查窗口试过：带中文的一行按 936 编码交给 PowerShell 的语法检查，直接报 `TerminatorExpectedAtEndOfString`（它试的）。另外，这台电脑上程序往日志里打的中文现在是乱码（Claude 看的第 581 班竞彩日志第 303–307 行）。

## 范围

`sporttery` 和 `jc-catalogue` 两个任务各加两步，写在流程文件里（`shell: powershell`、`run: |`，不靠仓库里的文件，这样换一台机器也管用）。两个任务共用同一个工作目录，清的规矩一样。

**脚本正文只许有 ASCII 字符**，要打的中文句子都放在 `env:` 里（现状第 8 条）；脚本第一行先把输出编码设成 UTF-8（`[Console]::OutputEncoding`；照日志乱码推的，没在这台电脑自带的 PowerShell 上试过；没有控制台时这一行自己会报错，要包住，见第 3 条）。几个数（5、20、7、10）和要留的运行号也放 `env:`，测试改大改小就能试。

1. **开头清旧的**：放在任务的第一步，在两步检出之前（检出也要写盘）。只看工作目录下名字正好是 `work-sporttery-<数字>-<数字>` 或 `work-jc-catalogue-<数字>-<数字>` 的文件夹，别的一概不碰（`app`、`cloud-data`、名字不合规的、文件都不碰）。逐个照下面办：
   - 就是这一班自己的名字：不碰。是链接（不是真文件夹）：不碰。
   - 运行号是 `42950468933`、`44282122691`、`44350174789`、`50502997101` 的：留（现状第 5 条：真有东西的是第 198、520 班；另外两个没建过文件夹，留在名单里没坏处）。
   - 旁边有「没传上去」记号：留。
   - 旁边有「传好了」记号（第 2 条放的）：删，文件夹删掉以后再删记号。
   - 没有记号的（本单以前留下的、数据没发布成功的、机器半路断电的）：最后改动时间在 7 天以前的删，7 天以内的留。
   - 删不掉（文件被占用）不算失败：记下名字，下一班再删。
   - **限时**：从最旧的删起，清旧的最多用 10 分钟，到点没清完的留给下一班。所有者要是没先手动清，头一班要删的可能有两百多个；`sporttery` 整个任务只有 60 分钟，算预测的那一步在等它。
   - 记号是放在文件夹**旁边**的空文件，名字是文件夹名加后缀，不放在文件夹里面（放里面，删到一半可能先把记号删了）。
2. **收尾处理自己的**：放在上传附件的步骤后面，`if: always()`、`continue-on-error: true`。上传附件的步骤加 `id`（`sporttery` 两步，`jc-catalogue` 一步），发布数据的步骤也要有 `id`（`sporttery` 的已有 `id: publish_jc`），看它们的 `outcome`：
   - 上传有一步没成功（失败，或者任务被取消、超时，那一步没跑）：不删，放「没传上去」记号，日志里点名这一班的文件夹留下了。这种文件夹以后一直留着，每一班开头那一行都点它的名，删不删由人定。
   - 上传都成功、发布那一步没成功（失败，或者前面出错没跑到）：不删、不放记号，照「没有记号的留 7 天」走，日志里说一句。附件里已经有同一份原件和恢复包，7 天是多留的余量。
   - 上传都成功、发布也成功：放「传好了」记号，删整个文件夹，再删记号。删不掉重试几次，还删不掉就留着记号，由下一班开头清。
   - 文件夹本来就不存在（前面的步骤没走到）：什么都不做。
3. **量盘、记两行、不够就停**：第 1 条清完以后量工作目录所在的盘还剩多少。
   - 日志和运行摘要里各记一行中文：找到几个、删了几个、留了几个（点名，只写文件夹名，不写完整路径）、清之前和之后各剩多少 GB、`cloud-data` 文件夹有多大。
   - 日志里另打一行只有英文和数字的同样内容（例如 `T244 found=3 deleted=2 kept=1 free_before_gb=0.0 free_after_gb=212.4 cloud_data_gb=6.1`）。验收看这一行，中文那行万一还是乱码也不耽误。
   - 量 `cloud-data` 要把隐藏的也算上（`-Force`；`.git` 在 Windows 上是隐藏的，不带就漏掉最大的那一块——审查窗口试的）；量不出来就写「量不了」。
   - 剩下不到 5 GB：这一步失败，打一行「采集电脑的盘只剩 X GB，不够跑这一班（至少要 5 GB），请清理这台电脑的盘」。剩下不到 20 GB：照常往下跑，另打一行 `::warning::`。
   - **除了「不到 5 GB」这一种，这一步自己出什么错都不许让任务变红**：整段包起来，出错只打一行警告，照常往下跑。GitHub 的运行器会在 PowerShell 步骤的脚本前面加一行 `$ErrorActionPreference = 'stop'`，后面加一行 `if ((Test-Path -LiteralPath variable:\LASTEXITCODE)) { exit $LASTEXITCODE }`（运行器源码 `ScriptHandlerHelpers.cs` 第 60–63 行，`powershell`、`pwsh` 两种都一样；审查窗口先查的，Claude 12-27 读过源码 main 分支），随便一个小错都会让这一步失败。
   - **脚本里不调外部命令**（`cmd /c rd`、`robocopy` 这一类）：外部命令的退出码不是 0 时，运行器后加的那一行会把它原样带出去，外面包了 `try` 也照样变红（审查窗口用 PowerShell 7.7.1 试的，退出码 3 原样带出来；Claude 没试）。非用不可，就在脚本末尾把 `$LASTEXITCODE` 清成 0，并在 PR 里说明。
   - 5、20、7、10 这四个数 Codex 觉得不合适，在 PR 里说明。
4. 文档：`README.md` 第 568–570 行那一句改成现在的做法；`docs/ARCHITECTURE.md` 第 1662 行后面加一句；`docs/RUNNER.md` 第 101 行「待核对现场留存到审查完成」改成现在的留法（附件传好的留 7 天，没传上去的一直留），并加一节「磁盘」：盘上有哪三样（`app`、`cloud-data`、`work-…`）、哪些会自己清、哪几班留着、两种记号各是什么意思、盘不够时日志怎么说、手动清的时候哪些能删哪些不能删。
5. 测试：
   - 流程文件的样子：两个任务的第一步都是清旧的，排在所有 `uses: actions/checkout` 前面；收尾那一步在上传步骤后面，带 `if: always()` 和 `continue-on-error: true`；上传、发布步骤有 `id`。别的任务一行没动（最上面 `env:` 多一行，见补正一）。四段新脚本（两个任务各两段）的正文各查一次，全是 ASCII，按任务取，不按步骤名取。**不能靠现有的 `test_powershell_step_scripts_are_ascii_only`**（`tests/test_t91_github_api_workflow.py` 第 137–141 行）：它把脚本按步骤名放进字典（第 139 行），两个任务的步骤同名时只留文件里靠后的那一个。主干上 12 段 PowerShell 脚本只有 7 个名字，它实际只查到 7 段（Claude 照它的取法数的，12 段现在都是 ASCII）；审查窗口试过：中文塞进 `jc-catalogue` 那一段，那个文件 11 条全过、没拦住，塞进 `sporttery` 那一段才拦住。那条旧测试本单不改（记进小毛病清单）；新步骤照 `run: |` 的写法写。
   - 两段脚本真的跑一遍（临时目录里造文件夹）。那台电脑用的是 Windows 自带的 PowerShell（`shell: powershell`；Win10、Win11 自带的是 5.1 版，这台是哪一版没看过）；自动检查跑在 `ubuntu-latest`（`ci.yml` 第 8、19、78 行），审查窗口查的机器清单里有 PowerShell 7（`pwsh`），Codex 先确认。写法要两边都认，不用 7 才有的语法。要有的例子：第 1 条的每一种各一例；链接不碰；名字不合规的四样（`work-other-1-1`、`work-sporttery-abc-1`、`app`、`cloud-data`）不碰；里面有只读文件的文件夹也删得掉；限时设成 0 分钟时一个不删；不到 5 GB 时退出码不是 0、有那两行；中途出错只打警告、退出码是 0；收尾的四种各一例。
   - 本机没有 `pwsh` 时这一类测试怎么办，Codex 在 PR 里写明，不许整个跳过不说。Windows 自带的那一版没法在自动检查里测，装上以后头一班看日志（验收第 3 条）。
   - 现有测试一条不改。

## 不做

- 不改采集做什么、存什么、发布脚本、附件怎么传、保留几天。
- 不动 `app`、`cloud-data` 两个文件夹，不改 `fetch-depth: 0`（发布脚本 `scripts/publish-football-feeds.sh` 第 151–183 行要先 fetch 再 rebase，历史拉浅了行不行没人试过）。
- 不删范围第 1 条那 4 个运行号的文件夹（有就留）。第 198 班的原件要不要从那台电脑上救上来，不在本单（见「以后要补」）。
- 不动另外三个探测任务（它们用系统临时目录）。
- 不把采集那一步瘦成「家里只抓网页」，不加第二台机器（见「以后要补」）。
- 不改日报的文字。
- 不在那台电脑上装任何东西，不要所有者改电脑上的设置。

## 验收标准

1. **测试（Codex）**：范围第 5 条都在；`pytest -q` 全绿；`ruff check src tests`、`ruff format --check src tests` 通过。PR 里贴 `git diff --stat`，并写明流程文件只动了 `jc-catalogue`、`sporttery` 两段，加上最上面 `env:` 的一行（补正一）。
2. **合并前核对（核对窗口，所有者说「核」）**：整套测试；逐行看流程文件的 diff 只在这两个任务里，加上最上面 `env:` 的一行；能跑 `pwsh` 就把两段脚本那一类测试跑一遍，跑不了写明；流程文件里新加的脚本正文全是 ASCII 字符。
3. **合并后（Claude 看真机器的日志，连看三班）**：
   - 头一班：清旧的那一步有那一行英文数字的，写着找到几个、删了几个、留了几个、前后各剩多少 GB（中文那一行读得出来最好；是乱码就记进小毛病清单另修，不算没过）；这一班竞彩那一步成功、数据发布成功；收尾那一步删了自己的文件夹。所有者要是没先手动清，头一班 10 分钟可能清不完：看的是「删了几个」大于 0、剩余空间变多，往后几班接着清，清到只剩该留的。
   - 第二、第三班：开头那一行里，上一班没有留下文件夹（或者只剩 7 天以内的旧文件夹，数目只减不增）；剩余空间不再一班比一班少 1 GB 上下。
   - 头一班起不来（盘满到连第一步都跑不了，这一种没人试过）：照实告诉所有者，请他手动删一次，再看下一班。
   - `jc-catalogue` 那两步平时不跑，只有下次有人派目录探测时才跑得到：到时候照头一班的看法看一次日志；在那以前回执里写明这一半还没在真机器上见过。
4. 回退：整个 PR 可以退，退了就是回到不清的老样子。

## 以后要补（埋点，记进任务表）

- **盘快满了提前写进日报**：本单只在运行页写警告、不够时直接停（日报照现在的写法显示竞彩那一步没成功）。要在日报开头多一行「盘快满了」，得改日报程序，不放进这张急修；并进下一张小修单（T243）还是另出一张，写 T243 时定。**上线前做完。**
- **`cloud-data` 整段历史越来越大**：本单只量、不改。数据分支检出 11-19 是 1.55 GB、12-26 是 2.20 GB（审查窗口量的）；那台电脑上连历史一共多大没人量过。看了头几班量到的数再定。
- **采集那一步瘦成只抓网页**：把还原库、对账、存档挪到 GitHub 的机器上，家里那台一班只抓 28 个文件。改动大，另写单，要先量、先设计。
- **第二台采集机器（云服务器）**：要花钱，所有者定；定了另写步骤。
- **另外三个探测任务**：它们用的系统临时目录，照 GitHub 文档是每个任务开头和结尾都清空（审查窗口查的），没在那台电脑上看过；头几班的剩余空间要是对不上，再查。
- **第 198 班的原件**：只在那台电脑上（那个文件夹还在的话）。要不要救上来，要动所有者的电脑，另问他。
- **那台电脑自带的 PowerShell 上没试过的一样**：输出编码那一行管不管用。头几班的日志里看，不对就另修。（路径太长删不掉这一样不用担心：审查窗口数的，第 581 班附件 8,104 个文件里，连那台电脑上的前缀算上，整条路径最长 242 个字符，`work-jc-catalogue-…` 的再长 3 个，都不到 Windows 的 260；Claude 没重数。）

## 附：写单时试做过的

- Claude 没有试做。这里没有 PowerShell，下面的脚本 Claude 一行没跑过，只读过。
- 读过、对过的：第 582、581 班竞彩任务的日志；主干 `c4d8997a` 的 `.github/workflows/football-feeds.yml` 第 498–560、649–763、1096–1097、1380–1386、1557–1634 行；`README.md` 第 566–570 行；`docs/ARCHITECTURE.md` 第 1657–1663 行；`docs/RUNNER.md`；现状第 7、8 条那四处测试；第 126、198、201、520 班每一步的结论（接口）。

## 附：参考写法（审查窗口写的，是数据；Codex 可以不用）

- 审查窗口说的（它的数，Claude 没跑）：两个任务各加两步，流程文件只加 144 行；在主干的副本上，读流程文件的测试 1,255 条全过、1 条跳过，现有测试一条没改；两段脚本用 PowerShell 7.7.1 在假文件夹上试过（六种各一例、名字不合规的四样、链接、只读文件、盘不够退出码 1、限时 0 分钟一个不删、收尾四种）；**没在 Windows 自带的 5.1 上试过**。
- 要打的句子都从 `env:` 来（`SAY_…`），`KEEP_RUNS`、`CLEAN_MINUTES`、`KEEP_DAYS`、`STOP_GB`、`WARN_GB` 也是；收尾的 `UPLOADED`＝上传步骤的 `outcome` 都是 `success`，`PUBLISHED`＝发布步骤的 `outcome`。
- Claude 读下来要 Codex 留意的：范围第 3 条要的那一行英文数字的，参考写法里没有；开头那段第 1 行（设输出编码）和第 30 行（`Say` 记一行）都在 `try` 外面：没有控制台时设编码会报错，写运行摘要也可能报错，两处都会让整步变红，和范围第 3 条对不上，要各自包住（第 1 行是审查窗口自己指出的；收尾那段有 `continue-on-error`，不要紧）；没有记号的文件夹删到一半，改动时间会变新，要再等 7 天（能接受，写进文档）；`-cnotmatch` 没匹配上才 `continue`，匹配上了 `$Matches` 才有值，改写时别把顺序弄反。

开头那一步（32 行，SHA-256 `b063e4e8b5b2102e35fea77b5d6802f5880f1360e0e49452fa7980f9b93a0f21`，Claude 对过）：

```powershell
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$root = (Get-Location).Path
function Get-FreeGB { [math]::Round(([IO.DriveInfo][IO.Path]::GetPathRoot($root)).AvailableFreeSpace / 1GB, 1) }
function Say($text) { Write-Output $text; $text | Out-File -FilePath $env:GITHUB_STEP_SUMMARY -Encoding utf8 -Append }
$before = Get-FreeGB; $found = 0; $gone = 0; $left = @(); $size = $env:SAY_UNKNOWN
try {
  $keep = $env:KEEP_RUNS -split ' '
  $until = (Get-Date).AddMinutes([double]$env:CLEAN_MINUTES)
  $old = (Get-Date).AddDays(-[double]$env:KEEP_DAYS)
  foreach ($folder in @(Get-ChildItem -LiteralPath $root -Directory -Force | Sort-Object LastWriteTime)) {
    if ($folder.Name -cnotmatch '^work-(sporttery|jc-catalogue)-([0-9]+)-[0-9]+$' -or $folder.Name -eq $env:WORK_DIR) { continue }
    if ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
    $found++; $run = $Matches[2]; $mark = $folder.FullName
    $drop = $keep -notcontains $run -and -not (Test-Path -LiteralPath "$mark.keep") -and ((Test-Path -LiteralPath "$mark.uploaded") -or $folder.LastWriteTime -lt $old)
    if ($drop -and (Get-Date) -lt $until) {
      try {
        Remove-Item -LiteralPath $folder.FullName -Recurse -Force
        if (Test-Path -LiteralPath "$mark.uploaded") { Remove-Item -LiteralPath "$mark.uploaded" -Force }
        $gone++; continue
      } catch { }
    }
    $left += $folder.Name
  }
  $data = Join-Path $root 'cloud-data'
  if (Test-Path -LiteralPath $data) {
    $size = [math]::Round((Get-ChildItem -LiteralPath $data -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum / 1GB, 1)
  }
} catch { Write-Output ('::warning::' + ($env:SAY_ERROR -f $_.Exception.Message)) }
$free = Get-FreeGB
Say ($env:SAY_LINE -f $found, $gone, $left.Count, ($left -join ' '), $before, $free, $size)
if ($free -lt [double]$env:STOP_GB) { $text = $env:SAY_STOP -f $free, $env:STOP_GB; Say $text; Write-Output "::error::$text"; exit 1 }
if ($free -lt [double]$env:WARN_GB) { $text = $env:SAY_LOW -f $free; Say $text; Write-Output "::warning::$text" }
```

收尾那一步（13 行，SHA-256 `dd8b3782d8b07d428f2c5a9e69ab4772af6cfb8d1e38fd5ad93b16cb38393250`，Claude 对过）：

```powershell
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$mark = Join-Path (Get-Location).Path $env:WORK_DIR
if (-not (Test-Path -LiteralPath $mark)) { exit 0 }
if ($env:UPLOADED -ne 'true') {
  Set-Content -LiteralPath "$mark.keep" -Value 'upload failed'
  Write-Output ('::warning::' + ($env:SAY_KEPT -f $env:WORK_DIR)); exit 0
}
if ($env:PUBLISHED -ne 'success') { Write-Output ('::warning::' + ($env:SAY_LATER -f $env:WORK_DIR)); exit 0 }
Set-Content -LiteralPath "$mark.uploaded" -Value 'ok'
foreach ($try in 1..3) {
  try { Remove-Item -LiteralPath $mark -Recurse -Force; Remove-Item -LiteralPath "$mark.uploaded" -Force; exit 0 } catch { Start-Sleep -Seconds 5 }
}
Write-Output ('::warning::' + ($env:SAY_NEXT -f $env:WORK_DIR))
```

## 补正一（2026-12-28，Claude）：流程文件最上面多写一行，让步骤脚本不靠电脑上的设置也跑得起来

1. **为什么**。第 588 班（运行 `52138532649`）竞彩那一步停在第 5 步，日志写着 `running scripts is disabled on this system`：那台电脑自带的 PowerShell 不许跑脚本文件，步骤一个都起不来。所有者 12-28 01:37 在电脑上改了设置；可那是跟着 Windows 账号走的，换账号、重装、换机器都会丢。
2. **改什么**。`football-feeds.yml` 最上面的 `env:` 加一行 `PSExecutionPolicyPreference: RemoteSigned`，配一句英文注释。它只管流程里起的 PowerShell，不改电脑上的设置；GitHub 自己的机器上没有影响。
3. **测试**：跑脚本的测试从流程文件里读出这一行、带着它跑，再加一条断言它等于 `RemoteSigned`。`docs/RUNNER.md`「软件与首次注册」第 1 条后面加一句。
4. 给 Codex 的原话在 [#561 的评论](https://github.com/qw5563680/FOOTBALL/pull/561#issuecomment-8126575893)。
5. 验收第 1、2 条里「只动两段」的说法已经就地改了。验收第 3 条照旧：连看三班。
