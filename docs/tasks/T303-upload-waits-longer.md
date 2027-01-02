# T303 传技术附件遇到 GitHub 一时出错：多等几分钟再放弃

## 来源

- T302（`docs/tasks/T302-restore-waits-longer.md`，#683，01-02 进主干）管的是「取」。它的「以后要补」第一条写着：传附件那一头遇到出错同样只等 2、5、10 秒，Claude 没查，另出单。就是这一张。
- T227（`docs/tasks/T227-release-retry-and-cause.md`）「现状」记过一回真的：第 125 次补采（运行 50288857643，12-18 19:47 起），存了 7 个检查点以后传存档那一步出错，原因码 `ARCHIVE_UPLOAD_FAILED`。
- 所有者 12-10：「遇到问题要一次性修复好，不要碰到一个问题修一个问题，到后面只会累计越来越多的问题」。同一条路上查过的、没查的，写在「现状」「以后要补」。
- 所有者 01-02 19:13（足球项目频道转来，服务器抄下的原话）：「告诉经理，今晚就写单子」。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它管的是「采回来的数据存得上去」：传失败，这一批采回来的技术数据就没存上，补采那一批问过的接口次数白花，要再问一遍。GitHub 出错十几秒，不值。

GitHub 正常的时候，每天的预测一个数不变、运行时间不变；不问体育数据的接口，不花钱，不碰 `data/`，不改表，不改工作流文件。

## 大白话

1. 技术数据、球员档案、伤停回执、模型包、原始网页包，都存在 GitHub 的长期附件库里。往里存一份，程序先看库里的清单：已经有、大小和指纹都对，就认下不重传；没有，才传。
2. 传的时候断了线或者 GitHub 回 5 开头的错误码，现在等 2、5、10 秒，每次都重新看一遍清单再决定传不传，一共试四次。四次都不行，这一次存就算失败。
3. 存失败的后果：补采那一批的数据不提交，那一批问过的接口次数白花；每天那一班新采的技术数据要等下一班；模型包、伤停回执、原始网页包那几处各自报失败。
4. 改成：四次试完还是不行，而且原因是 GitHub 那一头出错（5 开头的错误码）或者连不上、断线、等回答超时，就再等 30 秒、60 秒、120 秒各再来一轮（每一轮还是先重看清单、再照原样试四次）。同一个库对象上，这样多花的时间从头一回多等算起不超过 5 分钟；多等以后传上去了，这 5 分钟重新算。
5. 被 GitHub 拒绝的（4 开头）、请求次数碰到底线的、库里有同名但内容不一样的（包括传到一半留下的空文件），照旧马上放弃，不多等、不覆盖、不删。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T303-upload-waits-longer`，一个 PR，标题 `【AI交接】T303: 传技术附件遇到 GitHub 一时出错，多等几分钟再放弃`。
- **今天的主干上就能开工，不用等别的 PR。**
- 审查：DeepSeek；合并前核对：核对窗口。不改任何存下来的东西，能整个退回。
- 要改的文件：`src/zucai/stats_release.py`（只动 `ReleaseStore.upload`，加一个记 5 分钟的成员）、新测试文件 `tests/test_t303_upload_waits_longer.py`、`tests/test_stats_release.py`、`tests/test_t227_release_retry.py`、`tests/test_artifact_originals.py` 各改一条（见验收甲第 1 条）、`docs/ARCHITECTURE.md` 讲长期库重试的那一段补一两句。要动别的文件，在 PR 里写明为什么。附一是参考改法，不是必须照抄，做到「范围」就行。
- 合并以后跟一班 `operation=daily`（存技术数据、存模型包都走这里），能和挨着合的共用。
- **大考的试跑和真跑中间别合。**

## 现状（主干 `817cf902d5e1f91c39aaafb7cf6abf6ac97b44b1`）

1. 程序（`src/zucai/stats_release.py`）：
   - 第 33 行 `RETRY_WAITS = (2, 5, 10)`；第 35、36 行是 T302 加的 `OUTAGE_WAITS = (30, 60, 120)`、`OUTAGE_SECONDS = 5 * 60`，现在只有第 647 行起的 `fetch` 用。
   - 第 495 行起的 `ReleaseStore.upload`：一圈最多四次，每次调第 518 行起的 `_upload_once`；只有传的那一下（POST）断线或者回 5 开头（`_UploadInterrupted`）才等 2、5、10 秒重来，四次用完把最后那个错抛出去。
   - `_upload_once`：先读库（没有就建，第 325 行起的 `_create_release`）、列清单；清单里有同名的，大小和 SHA256 都对就认下，不对就报「同名文件哈希冲突，禁止覆盖」；没有才传。传完没给指纹的，再取回来核一遍。
   - 读库、列清单、取回来核这几步是 GET，第 232 行起的 `_request` 自己等 2、5、10 秒试四次；四次都不行，错直接穿过 `upload` 抛出去，`upload` 那一圈不管它。
   - 第 706 行起的 `_outage`（T302 加的）：5 开头的 `ReleaseHttpError`、别的 `requests.RequestException` 算「GitHub 那一头出错」；`ReleaseRejectedError`、4 开头的不算。请求次数碰到底线是 `GitHubRateLimited`（`src/zucai/github_api.py` 第 118 行，是 `RuntimeError`），也不算。
2. 往 GitHub 传附件只有这一个口子：第 86 行起的 `upload_verified` 调 `release.upload`。调 `upload_verified` 的有 12 处（Claude 01-02 19:20 在主干上搜的）：
   - `stats_rows.py` 第 677 行（技术数据行包，每天那一班和补采都走）、`stats_people_rows.py` 第 228 行（球员档案）、`injuries_archive.py` 第 84 行（伤停回执）；
   - `model_packages.py` 第 279 行（模型包）、`experimental_archive.py` 第 274 行（实验线存档）、`predict/experiments/injury_command.py` 第 529 行；
   - `pregame_lineups.py` 第 90、236 行（开球前首发）、`artifact_originals.py` 第 200、201 行（原件搬家）；
   - `stats_release.py` 自己的第 122 行（校验清单）、第 749 行（原始网页包 `publish_raw`，几条探路命令也走它）。
   - 传失败以后，多数地方是把错往外抛、这一次存不算数。**有一处会接着传下一份**：原件搬家（`artifact_originals.py` 第 250 行）把这一天的失败记一笔，接着搬下一天，用的是同一个库对象（第 44 行起的 `BAD_ARCHIVE` 里有 `OSError`，连不上、5 开头都算在里面）。这一处是审查窗口 01-02 看出来的，Claude 写第一版时漏了。`experimental_archive.py` 整段包着一个 `except`，失败只记一笔，正式预测照留。开球前首发那两处再往外有没有别的兜着，Claude 没逐行跟，请在 PR 里确认（见验收甲第 4 条）。
   - 开球前首发还有一个 1 分钟的门（`pregame_lineups.py` 第 100–104 行）：登记那一份存上去超过 1 分钟，这一回就不问接口了（`LineupWindowMissed`）。多等一轮（前后一共 47 秒上下）还来得及，多等到第二轮就来不及。审查窗口看的后果：这一回算用掉一次，这一场隔 15 分钟再问，一场最多问 6 次；现在主干是这一轮失败、最多 5 分钟后下一轮重来。后果这半句 Claude 没逐行核。影响小，照样做，记进埋点。
   - 另有三个不碰 GitHub 的替身也有 `upload`：`artifact_packages.py` 第 112 行、`experimental_archive.py` 第 166 行、`stats_benchmark.py` 第 32 行。不受影响。
3. 补采传失败以后（`src/zucai/stats_batch.py` 第 1878–1896 行）：记「技术归档失败，该批数据库/游标未提交」，原因码照 `stats_failures.py` 第 108 行给 `ARCHIVE_UPLOAD_FAILED`。补采是满 15 分钟或 600 次请求存一遍（T238），所以一回失败最多白问一批。
4. 真碰上过几回：Claude 只知道 T227 记的那一回（第 125 次补采，12-18）。别的班次有没有，Claude 没逐班翻日志。

## 范围

1. `ReleaseStore.upload`：现在那一圈（四次）试完抛出来的错，要是「GitHub 那一头出错」（照 `_outage` 判），就等一阵再来一轮，依次等 30、60、120 秒，最多多来三轮。用 T302 的那两个常数，不另起。
   - 读库、建库、列清单、传完取回来核，这几步四次用完抛出来的 5 开头或者连不上，同样算，同样多等。
   - 每多来一轮，**先把这个库的清单缓存作废、重新列一遍**，再照原样走 `_upload_once`：到了的认下不重传，没到的重传，同名不同内容的照旧拒绝。
2. 时间有顶：同一个 `ReleaseStore` 上，从头一回进到「多等」算起，过了 5 分钟就不再开新的一轮，把最后那个错原样抛出去。等完一觉醒来已经过了 5 分钟，也不再传。
   - **哪一份传上去了，这 5 分钟就清掉**，下一回出错重新算。多等以后传上去的算，一次就传上去的也算。
   - 一直没有哪一份传上去，这 5 分钟不清：同一个库对象上后面再传，四次试完就抛，不再多等，直到有一份传上去为止。
   - 为什么不能只在「多等以后传上去」才清：原件搬家那一处，头一天等满 5 分钟没传上，后一天一次就传上去了，钟要是不清，一个钟头以后再出错就一轮都不多等了（审查窗口试出来的）。
3. 别的错不多等，原样抛：`ReleaseRejectedError`（4 开头）、`GitHubRateLimited`、「同名文件哈希冲突」、上传回执大小或指纹不符、本地读写出错。
4. 全程不发 DELETE。传到一半留下的同名空文件（GitHub 文档叫 `starter`）照旧拒绝、不删、不盖（T78、T227 定的）。
5. 日志：每多等一回写一行，点名哪个库哪份文件、这一回的原因（错误类名，有状态码带状态码）、等几秒、第几轮；多等以后传上去了写一行「传上去了，多等了几轮、一共多等多少秒」；到顶放弃写一行。日志里不许出现凭证和带签名的地址。T227 那几行日志照旧（每一轮四次用完各有一行「长期库传附件失败」）。
6. `docs/ARCHITECTURE.md` 补一两句。

## 不做

- 不改 `RETRY_WAITS`、`_request`、`_upload_once` 里认下、拒绝的规矩，不改 `fetch`（T302）。
- 不删、不盖库里任何已有的附件，包括传到一半留下的空文件。
- 别的读（看库的用量、挑月度库、列首发的日子、取原件包、取模型包）等多久，这一张不动。
- 不改原因码、不改失败以后各处怎么记、不改补采多久存一遍。
- 往数据分支推提交那一头（`git push`）不在这一张。
- 不碰赔率，不碰模型，不动工作流文件和 `data/`。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：开着的 #647、#676、#679、#681、#685 里，没有一张改 `src/zucai/stats_release.py`、`tests/test_stats_release.py`、`tests/test_t227_release_retry.py`、`tests/test_artifact_originals.py`（Claude 01-02 19:22、20:02 对着各 PR 的改动文件查的）。`docs/ARCHITECTURE.md` 五张都改，段不同，谁后合谁先把主干合进来。
2. **数是不是同一种数法**：这一张不出新的统计数。「现状」第 2 条的 12 处是在主干上搜 `upload_verified(` 数的，定义那一行不算。
3. **实现者拿不拿得到同一份数据**：测试全用假回答（`responses`），不联网、不真等（把 `stats_release` 里的 `time` 换成假钟，和 `tests/test_t302_restore_waits_longer.py` 一个办法）。

**体检的数**：这一张不改任何数据的内容和读法，体检命令（`python -m zucai.predict.goal_pricing.health_check`）的输出一项都不许变，所以不列「改前的数」。

## 验收标准

### 甲、交审以前（Codex）

1. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。**老测试只有三条要改**，都钉着「一直出错只等 `[2, 5, 10]`」，做对了它们一定会败，**它们不败说明没做对**：
   - `tests/test_stats_release.py` 的 `test_an_upload_that_keeps_failing_gives_up_with_the_network_error`（第 445 行起）；
   - `tests/test_t227_release_retry.py` 的 `test_upload_failure_keeps_final_http_error`（第 216 行起）里 503 那一种；
   - `tests/test_artifact_originals.py` 的 `test_bounded_retry_rechecks_uploads_and_counts_each_read_once`（第 757 行起）里 `[502-POST-4]` 那一种（审查窗口 01-02 跑出来的，Claude 第一版漏了）。
   - 改的只是等的秒数、请求的回数、「长期库传附件失败」那一行出现几回；最后抛的是哪个错、原因的字面照旧。别的老测试一条不改，特别是 `test_no_overwrite_or_delete_after_incomplete_upload`、`test_recheck_before_resending`、`test_reconcile_release_creation`。
2. 新测试至少有这几条（附一里有 19 条，管着前 11 样），先在没改的主干上只放测试跑一遍，把没过的输出贴出来：
   - 传的那一下连回四次 500／599／连不上／等回答超时，再过一轮就好了：等的是 2、5、10、30，一共传了 5 回，每回传的都是整份文件。
   - 四次 502 以后，等的那 30 秒里文件其实到了：重列清单认下，不再传。
   - 一直 503：等的是 2、5、10、30、2、5、10、60、2、5、10、120、2、5、10，然后抛 `ReleaseHttpError`，全程没有 DELETE。
   - 列清单连回四次 500：同样多等一轮，之后只传一回。
   - 传上去了、取回来核的时候连回四次 500：下一轮重列清单、重核，**不再传第二回**（不重列清单这一条会败）。
   - 400、403、404、422：一轮都不多等，只传一回。
   - 库里留着同名的空文件或者大小不对的文件：照旧报「同名文件哈希冲突」，等的只有 2，没有 DELETE。
   - 5 分钟的顶：头一份一直没传上去，同一个库对象上再传第二份，只等 2、5、10。
   - 多等以后传上去了，过一个钟头再出错，照样有完整的一轮。
   - 每一下都等到超时（每回 120 秒）：只多来一轮；等完一觉已经过了 5 分钟：不再传。
   - 头一份一直没传上，第二份一次就传上去了，过一个钟头第三份先坏四次再好：第三份照样多等一轮（等 2、5、10、30）。只在「多等以后传上去」才清钟的写法，这一条会败。
   - **附一没有、要你补的**：建库那一下连不上（这个月的库还没有）；经 `stats_rows.publish_rows` 走一遍，先出错、多等一轮以后存成功，清单和不出错时一样；经补采那条路一直出错，原因码还是 `ARCHIVE_UPLOAD_FAILED`。
   - 日志那三种各有一条断言，日志里没有凭证、没有 `https://`。
3. 把改法逐处改坏，至少八处，每一处写明是哪条测试抓住的。要有这几样：不重列清单、没有 5 分钟的顶、传上去以后不清钟、只在多等以后传上去才清钟、每次传都重新算 5 分钟、4 开头的也多等了、只多等一轮、等过头了还接着传。
4. PR 里写一张时间账，照程序里的常数算：GitHub 一直回 5 开头、一直连不上、一直等到超时，这三种情况下传一份文件最坏各多花多久；再对着用到它的每个作业的时限写一遍够不够（`.github/workflows/football-feeds.yml` 里各作业的 `timeout-minutes`，`.github/workflows/football-pregame-lineups.yml` 第 62 行的 350 分钟）。Claude 算的见「试过的」，请重算。再写明：一次运行里最坏会连着等几份（「现状」第 2 条那 12 处，各自传失败以后还会不会接着传别的）。
   - 时限更紧的四处也要写进去（审查窗口 01-02 点出来的；时限那一列 Claude 对过工作流文件，「看到的」那一列是审查窗口的话，Claude 没重核）：

     | 地方 | 时限 | 审查窗口看到的 |
     | --- | --- | --- |
     | `football-stats-tail.yml` 第 58 行（补采，第 125 次就坏在这里，传得最多） | 作业 270 分钟（第 72 行给程序的期限是 265 分钟） | 满 240 分钟停采，最后一次存只剩 30 分钟 |
     | `football-originals.yml` 第 25 行（原件搬家） | 作业 180 分钟 | 程序 165 分钟停，留 15 分钟收尾；每一下都等到超时那种最坏 17 分钟，不够 |
     | `football-feeds.yml` 第 490 行（每周取积分榜） | 这一步 10 分钟 | 01-01 真取那一回用了 190 秒；一直回 5 开头再加 278 秒，够；每一下都等到超时那种不够 |
     | `football-feeds.yml` 第 1613 行（存模型包） | 这一步 15 分钟，里面那条命令最多 895 秒 | 到点被掐，和传失败一样只记一笔 |

   - 不够的那几格不用改程序，在 PR 里写明白就行：真到那一步，是被时限掐掉，不是程序自己报失败。
   - GitHub 时好时坏的时候没有总的顶：每传上一份钟就清一次，下一份出错又有完整的 5 分钟。要每一份都连坏四次才碰得上，这一张不另加一道，写进时间账。
   - 次数账也写一笔：一份一直传不上，比现在多列 12 遍清单、多传 12 回；审查窗口算的是 827 份的库一遍清单要翻 9 页，最坏多花约 120 次 GitHub 接口次数（Claude 没重算）。

### 乙、合并以前（核对窗口，断网；能和别的一起核）

1. 演一回：假的 GitHub 传附件连着坏两轮、第三轮好。主干当场放弃；这一张等 30、60 秒以后存上去，存出来的清单和不出错时一样。
2. 同一份整库，`publish_rows` 往本地假库存一遍，改前改后：清单和每一份附件**逐字节一样**，用的时间差不多。
3. 当天那一批正式预测、`t164-pre` 改前改后各出一遍，**逐字节一样**。
4. 对得上，在 PR 上写「可以合并」「每天的预测没变」。

### 丙、合并以后（Claude 收）

- 跟的那一班 `operation=daily` 成功，存技术数据那一步、存模型包那一步都成功，日志里没有「还是传不上」那几行（那一班 GitHub 要是真出了错，就看多等以后传上去没有，照实写）。回执。
- 往后哪一班真碰上了，把日志那几行记在任务表的埋点里，和 T302 的记在一起：多等了几轮、传上去没有。攒够三回，回头看 30、60、120 秒和 5 分钟合不合适。
- 日志里出现「同名文件哈希冲突」的，照 T227 当天报所有者。

## 以后要补（同时记在任务表 #228 的埋点）

- 传到一半留在库里的同名空文件，程序照旧拒绝、不删。文件名带着内容指纹的那几种（技术数据行包、球员档案），留下一个空的就会一直挡着同样内容再传；没见过、没试过。**这种情况这一张帮不上**：等 2 秒就报冲突，不多等。审查窗口 01-02 数过 `stats-raw-202612`（827 份）、`stats-raw-202701`（353 份），这种空文件 0 个（它数的，Claude 没重数）；别的库没数。GitHub 文档写着这种空文件可以放心删，要不要让程序自己删，得所有者定，另出单。
- 别的读（看库的用量、挑月度库、列首发的日子、取原件包、取模型包）遇到 GitHub 出错多久放弃、放弃的后果各是什么，Claude 还是没逐处查。
- 往数据分支推提交那一头遇到 GitHub 出错怎么等，Claude 没查。
- 除了第 125 次补采，别的班次有没有传失败过，Claude 没逐班翻日志。
- 开球前首发那个 1 分钟的门（「现状」第 2 条）：哪一回因为多等错过了这一问，记一笔；多了再看要不要让那一处少等。
- 传上去了、回执断在半路（回 201 但内容不完整）：也算「GitHub 那一头出错」，多等 30 秒重列清单认下，不传第二回；现在主干是当场报错。审查窗口试过，Claude 没重试。真碰上了记一笔。

## 试过的

- 第一版（头提交 `6b0b9da3d68f2e19d9f1d08c325738e4b1411ab8`）审查窗口 01-02 19:40 看过（#686 的评论 8305993378），改了三处：老测试要改的是三条不是两条；5 分钟的钟改成哪一份传上去都清；时间账补四处更紧的时限。下面的数都是改完以后重跑的。
- Claude 01-02 19:51（副本，断网）：附一贴在主干 `817cf902d5e1f91c39aaafb7cf6abf6ac97b44b1` 上，树是 `bda6723e5da48d78b6ec5d37be840dc8d5884307`；`ruff check src tests`、`ruff format --check src tests` 过。
- 只放测试、不放程序：`tests/test_stats_release.py`、`tests/test_t227_release_retry.py`、`tests/test_t303_upload_waits_longer.py`、`tests/test_artifact_originals.py` 四份，败 16 条、过 166 条。败的是验收甲第 1 条点名的三条老测试，加新测试 19 条里的 13 条；新测试里不靠程序也过的 6 条，是「4 开头不多等」四条和「同名文件照旧拒绝」两条。
- 放上程序：`tests/` 下面提到 `stats_release`、`ReleaseStore`、`upload_verified` 的 46 份测试，960 条全过。
- 把附一改坏八处（验收甲第 3 条列的那八样），每一处都有新测试败。
- 时间账（Claude 照常数算的，没实测）：传一份文件，一直回 5 开头或者一直连不上，现在 17 秒放弃，改完多等 30、60、120 秒，一共多花 261 秒上下（前后 278 秒）；每一下都等到 120 秒超时，现在最坏 497 秒，改完只多来一轮，最坏 1,024 秒（17 分钟上下）。
- **没做的**：整库上的用时、真的 GitHub；`publish_rows`、补采那两条路多等以后的样子（留给验收甲第 2 条要补的那三条）。整套测试改完以后重跑，结果写在开单的 PR 上。

## 附一 参考改法（Claude 写的；5 个文件，加 303 减 6；366 行，SHA-256 `b26ba3ecb3cf67761e34c96298afe3cb6cf7dd1dbb3976ad1f0d90b9a3ee3fcb`，含末尾换行；贴在主干 `817cf902d5e1f91c39aaafb7cf6abf6ac97b44b1` 上）

```diff
diff --git a/src/zucai/stats_release.py b/src/zucai/stats_release.py
index bf96327..6ba700c 100644
--- a/src/zucai/stats_release.py
+++ b/src/zucai/stats_release.py
@@ -224,6 +224,7 @@ class ReleaseStore:
         self._api = api if api is not None else GitHubApi()
         self._releases = {}
         self._asset_index = {}
+        self._upload_until = None  # One outage budget until an upload gets through.
 
     def _patience(self):
         """Seconds to wait for an answer, and between attempts."""
@@ -497,6 +498,50 @@ class ReleaseStore:
         path = Path(path)
         _asset_tag(tag)
         validate_name(path.name)
+        started = None
+        for number, wait in enumerate((*OUTAGE_WAITS, None), 1):
+            try:
+                saved = self._upload(tag, path)
+                break
+            except Exception as exc:
+                outage = _outage(exc)
+                if outage is None:
+                    raise
+                now = time.monotonic()
+                if started is None:
+                    started = now
+                if self._upload_until is None:
+                    self._upload_until = now + OUTAGE_SECONDS
+                if wait is not None and now + wait < self._upload_until:
+                    LOG.warning(
+                        "%s/%s 还是传不上（%s），%d 秒后重查清单再传，第 %d 轮",
+                        tag,
+                        path.name,
+                        outage,
+                        wait,
+                        number,
+                    )
+                    time.sleep(wait)
+                    if time.monotonic() < self._upload_until:
+                        # The listing may predate a file that did arrive.
+                        release = self._releases.get(tag)
+                        if release is not None:
+                            self._asset_index.pop(int(release["id"]), None)
+                        continue
+                LOG.warning("%s/%s 多等已到上限，放弃（%s）", tag, path.name, outage)
+                raise
+        self._upload_until = None  # Any file getting through ends the outage.
+        if started is not None:
+            LOG.info(
+                "%s/%s 传上去了，多等了 %d 轮，一共多等 %.0f 秒",
+                tag,
+                path.name,
+                number - 1,
+                time.monotonic() - started,
+            )
+        return saved
+
+    def _upload(self, tag, path):
         with _ReleaseAction("传附件", f"{tag}/{path.name}") as action:
             for attempt, wait in enumerate((*RETRY_WAITS, None), 1):
                 action.attempts = attempt
diff --git a/tests/test_artifact_originals.py b/tests/test_artifact_originals.py
index 7a5b891..72508c0 100644
--- a/tests/test_artifact_originals.py
+++ b/tests/test_artifact_originals.py
@@ -771,7 +771,13 @@ def test_bounded_retry_rechecks_uploads_and_counts_each_read_once(
 
     service.request = failed
     assert service.sweep().errors
-    assert waits == [2, 5, 10][: attempts - 1]
+    # T303: an upload outage gets three more rounds.
+    again = (30, 60, 120) if (status, method) == (502, "POST") else ()
+    expected = [2, 5, 10][: attempts - 1]
+    for wait in again:
+        expected += [wait, 2, 5, 10]
+    assert waits == expected
+    attempts *= 1 + len(again)
     assert (
         sum(p.endswith("/zip" if method == "GET" else "/example") for p in service.calls)
         == attempts
diff --git a/tests/test_stats_release.py b/tests/test_stats_release.py
index 804e780..74bc03f 100644
--- a/tests/test_stats_release.py
+++ b/tests/test_stats_release.py
@@ -453,8 +453,9 @@ def test_an_upload_that_keeps_failing_gives_up_with_the_network_error(tmp_path,
     responses.post(upload, body=requests.ConnectionError("reset"))
     with pytest.raises(requests.ConnectionError) as caught:
         ReleaseStore("owner/repo", "t").upload("stats-raw-202611", path)
-    assert waits == list(RETRY_WAITS) and failure_reason(caught.value) == "网络请求失败"
-    assert sum(c.request.method == "POST" for c in responses.calls) == len(RETRY_WAITS) + 1
+    rounds = [*RETRY_WAITS, 30, *RETRY_WAITS, 60, *RETRY_WAITS, 120, *RETRY_WAITS]
+    assert waits == rounds and failure_reason(caught.value) == "网络请求失败"
+    assert sum(c.request.method == "POST" for c in responses.calls) == 4 * (len(RETRY_WAITS) + 1)
 
 
 @responses.activate
diff --git a/tests/test_t227_release_retry.py b/tests/test_t227_release_retry.py
index 932b704..f9ff85a 100644
--- a/tests/test_t227_release_retry.py
+++ b/tests/test_t227_release_retry.py
@@ -226,9 +226,17 @@ def test_upload_failure_keeps_final_http_error(status, store, file, waits, caplo
     if status == 503:
         assert type(caught.value) is ReleaseHttpError
         assert failure_reason(caught.value) == "Release HTTP 503: busy 4"
-    assert waits == list(RETRY_WAITS[: attempts - 1]) and len(responses.calls) == 1 + 2 * attempts
-    [line] = failures(caplog)
-    assert f"传附件失败：{TAG}/{NAME}" in line and f"HTTP {status}，共试 {attempts} 次" in line
+    # T303: an outage gets three more rounds, each listing again before sending.
+    rounds = 4 if status == 503 else 1
+    expected = [*RETRY_WAITS, 30, *RETRY_WAITS, 60, *RETRY_WAITS, 120, *RETRY_WAITS]
+    assert waits == (expected if status == 503 else [])
+    assert len(responses.calls) == 1 + 2 * attempts * rounds
+    lines = failures(caplog)
+    assert len(lines) == rounds
+    assert all(
+        f"传附件失败：{TAG}/{NAME}" in line and f"HTTP {status}，共试 {attempts} 次" in line
+        for line in lines
+    )
 
 
 @pytest.mark.parametrize("result", ["found", "absent", "race", "failure", "rejected"])
diff --git a/tests/test_t303_upload_waits_longer.py b/tests/test_t303_upload_waits_longer.py
new file mode 100644
index 0000000..1f41d7f
--- /dev/null
+++ b/tests/test_t303_upload_waits_longer.py
@@ -0,0 +1,237 @@
+"""T303: wait out a GitHub outage before giving up on a Release upload."""
+
+import logging
+
+import pytest
+import requests
+import responses
+
+from test_t227_release_retry import (
+    ASSET,
+    ASSETS,
+    BODY,
+    BY_TAG,
+    DOWNLOAD,
+    NAME,
+    RELEASE,
+    TAG,
+    TOKEN,
+    UPLOAD,
+)
+from test_t302_restore_waits_longer import FOUR_ROUNDS, Clock
+from zucai import stats_release
+from zucai.stats_release import ReleaseHttpError, ReleaseRejectedError, ReleaseStore
+
+
+@pytest.fixture
+def clock(monkeypatch):
+    clock = Clock()
+    monkeypatch.setattr(stats_release, "time", clock)
+    return clock
+
+
+@pytest.fixture
+def store():
+    return ReleaseStore("owner/repo", TOKEN)
+
+
+@pytest.fixture
+def file(tmp_path):
+    path = tmp_path / NAME
+    path.write_bytes(BODY)
+    return path
+
+
+def _start(listing=()):
+    responses.get(BY_TAG, json=RELEASE)
+    responses.get(ASSETS, json=list(listing))
+
+
+def _posts():
+    return [c for c in responses.calls if c.request.method == "POST"]
+
+
+@pytest.mark.parametrize("error", [500, 599, requests.ConnectionError, requests.ReadTimeout])
+@responses.activate
+def test_one_extra_round_sends_the_file(error, store, file, clock, caplog):
+    caplog.set_level(logging.INFO, logger="zucai.stats_release")
+    _start()
+    for _ in range(4):
+        if isinstance(error, int):
+            responses.post(UPLOAD, status=error)
+        else:
+            responses.post(UPLOAD, body=error("reset"))
+    responses.post(UPLOAD, status=201, json=ASSET)
+    assert store.upload(TAG, file)["size"] == len(BODY)
+    assert clock.waits == [2, 5, 10, 30] and len(_posts()) == 5
+    assert all(c.request.body == BODY for c in _posts())
+    assert (
+        f"{TAG}/{NAME} 还是传不上" in caplog.text and "30 秒后重查清单再传，第 1 轮" in caplog.text
+    )
+    assert f"{TAG}/{NAME} 传上去了，多等了 1 轮，一共多等 30 秒" in caplog.text
+    assert TOKEN not in caplog.text and "https://" not in caplog.text
+
+
+@responses.activate
+def test_a_file_that_arrived_during_the_wait_is_not_sent_again(store, file, clock):
+    _start()
+    for _ in range(4):
+        responses.post(UPLOAD, status=502)
+    for _ in range(3):
+        responses.get(ASSETS, json=[])
+    responses.get(ASSETS, json=[ASSET])
+    assert store.upload(TAG, file)["size"] == len(BODY)
+    assert clock.waits == [2, 5, 10, 30] and len(_posts()) == 4
+
+
+@responses.activate
+def test_three_extra_rounds_then_the_last_http_error(store, file, clock, caplog):
+    _start()
+    responses.post(UPLOAD, status=503, body="busy")
+    with pytest.raises(ReleaseHttpError) as caught:
+        store.upload(TAG, file)
+    assert type(caught.value) is ReleaseHttpError and caught.value.status_code == 503
+    assert clock.waits == FOUR_ROUNDS and len(_posts()) == 16
+    assert caplog.text.count("还是传不上") == 3
+    assert caplog.text.count(f"{TAG}/{NAME} 多等已到上限，放弃") == 1
+    assert not any(c.request.method == "DELETE" for c in responses.calls)
+
+
+@responses.activate
+def test_a_failing_listing_also_waits(store, file, clock):
+    responses.get(BY_TAG, json=RELEASE)
+    for _ in range(4):
+        responses.get(ASSETS, status=500)
+    responses.get(ASSETS, json=[])
+    responses.post(UPLOAD, status=201, json=ASSET)
+    assert store.upload(TAG, file)["size"] == len(BODY)
+    assert clock.waits == [2, 5, 10, 30] and len(_posts()) == 1
+
+
+@responses.activate
+def test_an_unverified_arrival_is_listed_again_not_sent_again(store, file, clock):
+    bare = {key: value for key, value in ASSET.items() if key != "digest"}
+    _start()
+    responses.post(UPLOAD, status=201, json=bare)
+    for _ in range(4):
+        responses.get(DOWNLOAD, status=500)
+    responses.get(ASSETS, json=[bare])
+    responses.get(DOWNLOAD, body=BODY)
+    assert store.upload(TAG, file)["size"] == len(BODY)
+    assert clock.waits == [2, 5, 10, 30] and len(_posts()) == 1
+
+
+@pytest.mark.parametrize("status", [400, 403, 404, 422])
+@responses.activate
+def test_a_refusal_never_starts_another_round(status, store, file, clock):
+    _start()
+    responses.post(UPLOAD, status=status)
+    with pytest.raises(ReleaseRejectedError):
+        store.upload(TAG, file)
+    assert clock.waits == [] and len(_posts()) == 1
+
+
+@pytest.mark.parametrize(
+    "left", [dict(size=0, digest=None, state="starter"), dict(size=1, state="uploaded")]
+)
+@responses.activate
+def test_a_half_arrived_file_stays_a_refusal(left, store, file, clock):
+    _start()
+    responses.post(UPLOAD, status=502)
+    responses.get(ASSETS, json=[ASSET | left])
+    with pytest.raises(ValueError, match="同名文件哈希冲突"):
+        store.upload(TAG, file)
+    assert clock.waits == [2] and len(_posts()) == 1
+    assert not any(c.request.method == "DELETE" for c in responses.calls)
+
+
+@responses.activate
+def test_the_window_is_shared_until_an_upload_gets_through(store, tmp_path, clock):
+    _start()
+    responses.post(UPLOAD, status=503)
+    first, second = tmp_path / "a.zst", tmp_path / "b.zst"
+    first.write_bytes(BODY)
+    second.write_bytes(BODY)
+    with pytest.raises(ReleaseHttpError):
+        store.upload(TAG, first)
+    assert clock.waits == FOUR_ROUNDS
+    clock.waits.clear()
+    clock.now += 300
+    with pytest.raises(ReleaseHttpError):
+        store.upload(TAG, second)
+    assert clock.waits == [2, 5, 10]
+
+
+@responses.activate
+def test_a_recovery_gives_the_next_outage_a_fresh_window(store, tmp_path, clock):
+    _start()
+    for _ in range(4):
+        responses.post(UPLOAD, status=503)
+    responses.post(UPLOAD, status=201, json=ASSET | {"name": "a.zst"})
+    first, second = tmp_path / "a.zst", tmp_path / "b.zst"
+    first.write_bytes(BODY)
+    second.write_bytes(BODY)
+    assert store.upload(TAG, first)["name"] == "a.zst"
+    clock.waits.clear()
+    clock.now += 3600
+    for _ in range(4):
+        responses.post(UPLOAD, status=503)
+    responses.post(UPLOAD, status=201, json=ASSET | {"name": "b.zst"})
+    assert store.upload(TAG, second)["name"] == "b.zst"
+    assert clock.waits == [2, 5, 10, 30]
+
+
+@responses.activate
+def test_any_upload_getting_through_ends_the_window(store, tmp_path, clock):
+    _start()
+    for _ in range(16):
+        responses.post(UPLOAD, status=503)
+    responses.post(UPLOAD, status=201, json=ASSET | {"name": "b.zst"})
+    for _ in range(4):
+        responses.post(UPLOAD, status=503)
+    responses.post(UPLOAD, status=201, json=ASSET | {"name": "c.zst"})
+    first, second, third = (tmp_path / name for name in ("a.zst", "b.zst", "c.zst"))
+    for path in (first, second, third):
+        path.write_bytes(BODY)
+    with pytest.raises(ReleaseHttpError):
+        store.upload(TAG, first)
+    assert clock.waits == FOUR_ROUNDS
+    clock.waits.clear()
+    # A file that goes straight through also ends the outage.
+    assert store.upload(TAG, second)["name"] == "b.zst"
+    assert clock.waits == []
+    clock.now += 3600
+    assert store.upload(TAG, third)["name"] == "c.zst"
+    assert clock.waits == [2, 5, 10, 30]
+
+
+@responses.activate
+def test_slow_timeouts_use_up_the_window(store, file, clock, monkeypatch):
+    _start()
+
+    def slow(request):
+        clock.now += 120
+        raise requests.ReadTimeout("slow")
+
+    responses.add_callback(responses.POST, UPLOAD, callback=slow)
+    with pytest.raises(requests.ReadTimeout):
+        store.upload(TAG, file)
+    # One extra round always starts; the second would overrun the five minutes.
+    assert clock.waits == [2, 5, 10, 30, 2, 5, 10] and len(_posts()) == 8
+
+
+@responses.activate
+def test_do_not_send_again_if_the_sleep_overruns_the_window(store, file, clock, monkeypatch):
+    _start()
+    responses.post(UPLOAD, status=503)
+    plain = clock.sleep
+
+    def oversleep(seconds):
+        plain(seconds)
+        if seconds == 30:
+            clock.now += 300
+
+    monkeypatch.setattr(clock, "sleep", oversleep)
+    with pytest.raises(ReleaseHttpError):
+        store.upload(TAG, file)
+    assert clock.waits == [2, 5, 10, 30] and len(_posts()) == 4
```
