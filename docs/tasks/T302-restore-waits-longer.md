# T302 取技术附件遇到 GitHub 一时出错：多等几分钟再放弃

## 来源

- 核对窗口 01-02 10:20 报的：试算第 646 班（运行 53231183261，主干 `6058a17c14e9c7959b9fbe44fb71bf86493d605d`）失败，是 GitHub 那一头一时出错，不是程序改坏、也不是数据坏。Claude 读了那一班 `trial` 的日志，对得上（见「现状」第 2 条）。
- T227（`docs/tasks/T227-release-retry-and-cause.md`）12-24 定的是「等 2、5、10 秒再试，最多再试三次」。这一回 GitHub 连着出错超过 17 秒，三次都试完了还没好。
- 所有者 12-10：「遇到问题要一次性修复好，不要碰到一个问题修一个问题，到后面只会累计越来越多的问题」。同类的地方查过的、没查的，写在「写单时查过的三样」和「以后要补」。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。
- 审查窗口 01-02 10:29 看过这张单子（#682 的评论 8296842203），指出照原来的字写、出预测那条路一轮都不会多等，并给了一份小改法（附一，只管「范围」第 1–4 条的主干，别的要 Codex 补）。

**它帮我们比赔率多知道什么**：不多知道。它管的是「当天的预测由该出的那个模型出」：取技术附件那一步失败，这一班新模型就不算，由顶班的模型出预测（T188 定的）。GitHub 出错十几秒，就换了一个模型出当天的预测，不值。

GitHub 正常的时候，每天的预测一个数不变、运行时间不变；不问体育数据的接口，不花钱，不碰 `data/`，不改表，不改工作流文件。

## 大白话

1. 技术数据存在 GitHub 的长期附件库里，一个月几个库，一共上千份小文件。每天出预测那一步、每次补采开头、大考每台机器开头，都要把它们取回来（下面叫「还原」）；存技术数据之前也要先取回上一版。
2. 取的时候先走公开地址，几份一起取；哪一份取不到，余下的改走接口一份一份取。接口取一份遇到出错，等 2、5、10 秒各再试一次，还不行，这一次还原就算失败。
3. 还原失败的后果：出预测那一步，新模型这一班不算，顶班的模型出预测；补采那一次白跑；试算那一班失败。
4. 01-02 09:48 那一回是试算。试算用的是不带凭证的那一种库，几份一起取失败以后，一份一份取的还是公开地址：先失败一次，又连回三次 500，17 秒以后放弃。三分钟以前，同一批文件核对窗口从公开地址全取下来过，指纹都对——GitHub 只是坏了一小会儿。正式那一班一份一份取走的是接口，等法一样。
5. 改成：一份文件照现在的办法试完还是不行，而且原因是 GitHub 那一头出错（5 开头的错误码）或者连不上、断线，就再等 30 秒、60 秒、120 秒各再取一轮；一次还原里这样多花的时间加起来不超过 5 分钟。还不行，照现在的办法放弃，原因码不变。
6. 文件不存在、没权限、请求次数碰到底线、取回来的内容和清单对不上，照旧马上放弃，不多等。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T302-restore-waits-longer`，一个 PR，标题 `【AI交接】T302: 取技术附件遇到 GitHub 一时出错，多等几分钟再放弃`。
- **今天的主干上就能开工，不用等别的 PR。**
- 审查：DeepSeek；合并前核对：核对窗口。不改任何存下来的东西，能整个退回。
- 要改的文件：`src/zucai/stats_release.py`（只动 `fetch` 和它要用的常数、日志、一个小函数）、`src/zucai/stats_people_rows.py`（第 121 行那一处）、新测试文件 `tests/test_t302_restore_waits_longer.py`、`tests/test_t153_technical_callers.py`（只改一条，见验收甲第 1 条）、`docs/ARCHITECTURE.md` 一两句。要动别的文件，在 PR 里写明为什么。附一是参考改法，可以直接用，也可以不用；和附一不一样的地方在 PR 里写明为什么。
- 合并以后跟一班 `operation=daily`（出预测那一步的还原、存技术数据那一步都走这里），能和挨着合的共用。
- **大考的试跑和真跑中间别合。**

## 现状（主干 `6058a17c14e9c7959b9fbe44fb71bf86493d605d`）

1. 程序（`src/zucai/stats_release.py`）：
   - 第 33 行 `RETRY_WAITS = (2, 5, 10)`。第 229 行起的 `_request`：GET 遇到连不上、断线或者 5 开头的错误码，照这三个数等了再试，一共问四次。
   - 第 584 行起的 `public_ahead`：公开地址几份一起取；头一份取不到或者内容不对，就关掉这条路（第 607 行那句日志），余下的交回去。
   - 第 644 行起的 `fetch(release, assets)`：先 `public_ahead`，余下的在第 662 行 `release.download(tag, name, dest)` 一份一份取；抛什么错就原样往外抛，不再试。
   - 取技术附件都走 `fetch`：`src/zucai/stats_rows.py` 第 217 行起的 `_download_shards`，调它的是第 466 行起的 `restore_rows`（各处的还原）和第 570 行起的 `publish_rows`（存之前先取回上一版）；还有 `src/zucai/injuries_archive.py` 第 105 行（伤停存档）。出预测那一步、试算、大考每台机器开头（`src/zucai/predict/goal_pricing/t245_restore.py` 第 156 行起）都是 `technical.restore_technical_database` 再到 `restore_rows`。
   - **出预测、试算、大考交给 `fetch` 的不是库本身**，是外面包的一层 `_ReleaseReader`（`src/zucai/predict/goal_pricing/technical.py` 第 105 行起）：它的 `download` 把 `OSError`、`RuntimeError`、`ValueError` 都换成 `TechnicalRestoreError`（第 48 行，是一种 `ValueError`）再抛，真正的原因在 `__cause__` 里。
   - 转会名单不走 `fetch`：`src/zucai/stats_people_rows.py` 第 121 行直接 `release.download`。出预测、大考还原完都要取它（`technical.py` 第 183 行起的 `stage_transfers`）。审查窗口查的：取不到只记一行警告，可是要用它的版本这一班出不来。Claude 只对了第 121 行。
   - 出预测那一步的还原在 `src/zucai/job_technical.py`：第 33–37 行，试算用公开地址那一种库（`PublicAssets`），正式用带凭证的 `ReleaseStore`；第 73 行起的 `prepare` 用 `src/zucai/run_resources.py` 第 20 行的 `RESTORE_SECONDS = 20 * 60` 掐时间，超时记 `technical_restore_timeout`，别的失败记 `technical_restore_failed`（第 102、105 行）。
2. 第 646 班 `trial` 的日志（作业 164844410621，时间是 UTC）：
   - 01:48:37.009 `公开地址取附件失败（ReleaseHttpError），余下的改走接口逐个取`
   - 01:48:37.180、01:48:39.345、01:48:44.511 三行 `GitHub 读取遇到 HTTP 500，2／5／10 秒后重试`（试算用的是 `PublicAssets`，这三次问的还是公开地址）
   - 01:48:54.811 `技术库还原失败（technical_restore_failed）无法取得清单所列的技术附件 stats-raw-202701/stats-rows-league-f26ddaa2-2024-fc60ba9efeea6007.jsonl.zst`
   - 01:48:55.076 `资源记录 |技术统计还原|69.605|…`：这一次还原一共只用了 70 秒，离 20 分钟的时限远得很。
   - 01:48:55.105 `新模型本班未生成（technical_restore_failed），尝试配置的顶班模型`；02:14:42 `RuntimeError: 试算未完成（technical_restore_failed）`。
3. 核对窗口的数（Claude 没重数）：12-20 以来，存档里正式那一班因为这个原因由顶班模型出预测的有 2 批。T227 的「现状」里记过补采开头还原失败 2 次（第 149、171 次）。

## 范围

1. `fetch` 里第 662 行那一处：一份文件 `release.download` 抛出来的是「GitHub 那一头出错」，就等一阵再取这一份，依次等 30、60、120 秒，最多多取三轮。等的秒数写成 `stats_release.py` 里的一个常数。
   - 「GitHub 那一头出错」指：`ReleaseHttpError` 而且状态码是 5 开头，或者别的 `requests.RequestException`（连不上、断线、等回答超时）。
   - **既看抛出来的错，也看它的 `__cause__`**：两个里有一个是上面那种就多等（出预测那条路的错外面包了一层 `TechnicalRestoreError`，见「现状」）。最后抛出去的还是原来那个错，原因码、提示语不变。
2. 时间有顶：一次 `fetch`（一次还原）里，从头一回进到「多等」算起，过了 5 分钟就不再开新的一轮，把最后那个错原样抛出去。5 分钟写成常数。一份文件多等以后取到了，后面的文件照常取；后面的文件再出错，用的是这 5 分钟里剩下的时间。
3. 别的错不多等，原样抛：4 开头的错误码（文件不存在、没权限、请求次数到了底线）、`ReleaseRejectedError`、清单里没有这份、内容和清单对不上、本地读写出错。外面包了一层的，照它 `__cause__` 是哪一种算。
4. 多等以前，这一份取了一半的文件要删掉（现在第 664 行已经删，别丢了）；多取回来的文件照旧由调用的地方核大小和 SHA256。
5. 日志：每多等一回写一行，点名哪个库哪份文件、这一回的原因（错误类名，有状态码带状态码）、等几秒、第几轮；多等以后取到了写一行「取到了，多等了几轮、一共多等多少秒」；到顶放弃写一行。原来 T227 那几行日志照旧。
6. 公开地址那一种库（试算用的）和带凭证的那一种都要管到：它们的 `download` 都从第 662 行走。用本地缓存当库的（`technical._LocalRelease`）不会抛这两种错，不受影响。
7. 转会名单那一处（`stats_people_rows.py` 第 121 行）改成走 `fetch`，同样多等。它外面有自己 3 分钟的时限（`job_technical.py` 的 `TRANSFER_SECONDS`），不改；到了时限照现在的办法处理。
8. `docs/ARCHITECTURE.md` 里讲还原重试的那一段补一两句。

## 不做

- 不改 `RETRY_WAITS`、`_request`、`_download_asset`、`public_ahead`：别的读写（列库、列清单、传附件、建库、取原件包）等多久，这一张不动。
- 不改传附件那一头（`upload`，第 492 行起）。
- 不改 20 分钟的还原时限，不改失败以后谁顶班，不改原因码，不改日报上那句「技术统计未取回」。
- 公开地址关掉以后不再回头试公开地址。
- 不碰赔率，不碰模型，不动工作流文件和 `data/`。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：开着的 #642、#647、#654、#675、#676、#679、#681 里，没有一张改 `src/zucai/stats_release.py`、`src/zucai/stats_people_rows.py`、`tests/test_t153_technical_callers.py`（Claude 01-02 10:35 对着各 PR 的改动文件查的；#676 改的是 `predict/goal_pricing/technical.py`，这一张不碰）。`docs/ARCHITECTURE.md` 好几张都改，段不同，谁后合谁先把主干合进来。T301 不碰这个文件。
2. **数是不是同一种数法**：「现状」第 2 条是运行日志原文；第 3 条的两个数是核对窗口和 T227 数的，数法各见出处，Claude 没重数。这一张不出新的统计数。
3. **实现者拿不拿得到同一份数据**：测试全用假回答（`responses`），不联网、不真等（把 `time.sleep` 和钟换成假的）。第 646 班的日志仓库是公开的，用运行编号取得到。

**体检的数**：这一张不改任何数据的内容和读法，体检命令（`python -m zucai.predict.goal_pricing.health_check`）的输出一项都不许变，所以不列「改前的数」。

## 验收标准

### 甲、交审以前（Codex）

1. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。**老测试只有一条要改**：`tests/test_t153_technical_callers.py` 第 220 行起的 `test_technical_restore_logs_the_release_failure_before_translation`，它走的就是出预测那条路，断言只等 `[2, 5, 10]`；做对了它一定会败，**它不败说明没做对**。改的只是等的秒数和日志行数；原因码、提示语、目的地没留下文件这几样照旧。别的一条不改（特别是 `tests/test_t283_download_ahead.py`、`tests/test_t227_release_retry.py`、`tests/test_stats_release.py`）；非改不可的，在 PR 里一条一条写明为什么。
2. 新测试至少有这几条，先在没改的主干上跑一遍（只放测试、不放程序），把没过的输出贴出来：
   - 接口连回四次 500 以后，再过一轮就好了：文件取到，等的秒数是 2、5、10、30，内容对。
   - 一直 500：等的是 2、5、10、30、2、5、10、60、2、5、10、120、2、5、10，然后抛 `ReleaseHttpError`；经 `technical.restore_technical_database` 走一遍，原因码还是 `technical_restore_failed`，目的地没留下半个库。
   - **经 `technical.restore_technical_database`，先出错、多等一轮以后取到，库还原成功**（光看最后的原因码，不多等也能过，所以要有这一条）。
   - 转会名单那一处：出错、多等一轮以后取到。
   - 连不上（`requests.ConnectionError`）、等回答超时（`requests.ReadTimeout`）同样多等。
   - 404、403、清单里没有这份、内容和清单对不上：一轮都不多等。
   - 5 分钟的顶：假钟走过 5 分钟以后不再开新的一轮。
   - 头一份多等以后取到，后面的文件照常；后面再出错，只用剩下的时间。
   - 公开地址那一种库（试算那条路）：公开地址坏了、改走它自己的 `download` 还是坏，同样多等。
   - 多等以前半个文件删了；缓存目录里不留半个文件。
   - 日志那三种各有一条断言。
3. 把改法逐处改坏，至少七处，每一处写明是哪条测试抓住的。要有这几样：不看 `__cause__`、4 开头的也多等了、没有 5 分钟的顶、多等的秒数错了、半个文件没删、多等以后没接着取后面的文件、公开地址那一种库没管到。
4. PR 里写一张时间账：GitHub 一直回 500、一直连不上、一直等到超时，这三种情况下一次还原最坏各多花多久（照程序里的常数算），和 20 分钟的时限比。

### 乙、合并以前（核对窗口，断网；能和别的一起核）

1. 同一份整库、同一份存档，改前改后各还原一遍（走本地缓存那一条路就行）：还原出来的库**逐字节一样**，用的时间差不多。
2. 体检命令改前改后各跑一遍，输出一项不差。
3. 当天那一批正式预测、`t164-pre` 改前改后各出一遍，**逐字节一样**。
4. 对得上，在 PR 上写「可以合并」「每天的预测没变」。

### 丙、合并以后（Claude 收）

- 跟的那一班 `operation=daily` 成功，出预测那一步的还原和存技术数据那一步都成功，日志里没有「多等」那几行（那一班 GitHub 要是真出了错，就看多等以后取到没有，照实写）。回执。
- 往后哪一班真碰上了，把日志那几行记在任务表的埋点里：多等了几轮、取到没有。攒够三回，回头看 30、60、120 秒和 5 分钟合不合适。

## 以后要补（同时记在任务表 #228 的埋点）

- **传附件那一头**（`upload`，第 492 行起）遇到出错同样只等 2、5、10 秒。T227 的「现状」记过一次（第 125 次补采，12-18，`ARCHIVE_UPLOAD_FAILED`）。传失败的后果是这一班的数据没存上去，要不要也多等、怎么和「先重看库里现状再接着走」配起来，Claude 没查，另出单。
- 别的读（列库、列清单、取原件包、取模型包）遇到 GitHub 出错多久放弃、放弃的后果各是什么，Claude 没逐处查。
- 公开地址关掉以后不再回头试：GitHub 的接口坏着、公开地址先好了的情况，这一张接不住。

## 试过的

- 审查窗口（#682 的评论 8296842203）：照这张单子原来的字面写了一份，库直接交给 `fetch` 会等 30、60、120；经过 `_ReleaseReader` 那一层，一轮都没等就抛了。所以有「范围」第 1 条看 `__cause__` 那一句。它拿假的库试了附一 13 种情形，都对（它的数，Claude 没重做）。
- Claude 01-02 10:35：附一贴在主干 `6058a17c14e9c7959b9fbe44fb71bf86493d605d` 上，树是 `17a32765ef850badc0abf12893a85f8ad844b9d5`；副本上断网跑 `tests/test_t283_download_ahead.py`、`tests/test_t153_technical_callers.py`、`tests/test_t227_release_retry.py`、`tests/test_stats_release.py`：122 条过，败 1 条，就是验收甲第 1 条点名的那一条。没跑整套测试。

## 附一 参考改法（审查窗口写的；1 个文件，58 行，SHA-256 `66e7e3e69f6a541af5fc1919ee147de2d2a7210a634ca9bf04e32a10be6b91ae`，含末尾换行；贴在主干 `6058a17c14e9c7959b9fbe44fb71bf86493d605d` 上）

只有「范围」第 1–4 条的主干。**没有的**：转会名单那一处（第 7 条）、日志里「一共多等多少秒」和「到顶放弃」那两样（第 5 条）、测试、文档、那条老测试的改动。

```diff
diff --git a/src/zucai/stats_release.py b/src/zucai/stats_release.py
index 5147f27..529e333 100644
--- a/src/zucai/stats_release.py
+++ b/src/zucai/stats_release.py
@@ -31,6 +31,9 @@ MAX_RELEASE_NUMBER = 99
 # Seconds between attempts after transport errors or HTTP 5xx.
 # The separate GitHub rate handler repeats only an explicit rejection.
 RETRY_WAITS = (2, 5, 10)
+# GitHub may be down for longer than that. A whole restore is worth a few minutes more.
+OUTAGE_WAITS = (30, 60, 120)
+OUTAGE_SECONDS = 5 * 60
 IDLE_RECONNECT = 60
 # A restore reads over a thousand small files. Six connections took a fifth of the time of one.
 DOWNLOAD_WORKERS = 6
@@ -657,15 +660,38 @@ def fetch(release, assets):
                 yield assets[index][2]
             else:
                 return
+    until = None
     for tag, name, dest, _ in assets:
-        try:
-            release.download(tag, name, dest)
-        except Exception:
-            Path(dest).unlink(missing_ok=True)
-            raise
+        for number, wait in enumerate((*OUTAGE_WAITS, None), 1):
+            try:
+                release.download(tag, name, dest)
+                break
+            except Exception as exc:
+                Path(dest).unlink(missing_ok=True)
+                outage = _outage(exc)
+                until = until or time.monotonic() + OUTAGE_SECONDS
+                if wait is None or outage is None or time.monotonic() >= until:
+                    raise
+                LOG.warning(
+                    "%s/%s 还是取不到（%s），%d 秒后再取，第 %d 轮", tag, name, outage, wait, number
+                )
+            time.sleep(wait)
+        if number > 1:
+            LOG.info("%s/%s 取到了，多等了 %d 轮", tag, name, number - 1)
         yield dest
 
 
+def _outage(error):
+    """Why GitHub itself could not answer, or None. The technical reader wraps the cause."""
+    for cause in (error, error.__cause__):
+        if isinstance(cause, ReleaseHttpError) and cause.status_code < 500:
+            return None
+        if isinstance(cause, requests.RequestException):
+            status = getattr(cause, "status_code", None)
+            return f"HTTP {status}" if status else type(cause).__name__
+    return None
+
+
 def publish_raw(raw_root, out, *, release, tag, run_id):
     """ZIP originals and sidecars; an empty source produces no archive or checksum."""
     validate_tag(tag)
```
