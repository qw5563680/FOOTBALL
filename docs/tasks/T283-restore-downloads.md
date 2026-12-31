# T283 还原技术数据提速：小文件六个一起下，同一场的主客编号只认一次

## 来源

- 小毛病清单 C47 第 ② 条（「上线前修」）：还原技术数据一直没到 T188 定的 435 秒那条线。12-31 Claude 顺着第 621 班的日志往下看，推算将近一半时间花在一个接一个下小文件上。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它让 T197-2 第五步（国内联赛约 4.9 万场的技术数据）补得进来：补完以后行数大约翻一倍，不先提速，还原一次估要 15 分钟上下，碰上慢的机器会超过 20 分钟的上限，那一班就只能拿旧模型顶。

## 大白话

首发、技术统计、进球换人、缺阵这些，存成了一千一百多个小文件。每天出预测以前，程序要先把它们一个一个搬回来，搬完一个才搬下一个，每搬一个都要先问一次 GitHub 的接口；搬回来再一行一行核对，一共六百多万行。

改两处：

1. **六个一起搬**，走公开的下载地址，不占接口的次数。哪一个搬不下来，就照老办法改走接口、一个一个搬。
2. **核对的时候，同一场比赛的主队、客队在接口里是几号，只查一次**，记下来用。现在是每一行都重查一遍。

核对的东西一样不少：每个文件的大小、指纹，每一行的身份，最后整库的条数和快照，都照旧。搬出来的库一个字节不变，每天的预测一个数不变。不问体育接口，不花钱。

## 怎么交

- 做的人：Codex，哪个窗口先空哪个做。分支 `codex/T283-restore-downloads`，一个 PR，标题 `【AI交接】T283: 还原技术数据提速，小文件六个一起下`。
- 审查：DeepSeek；合并前核对：核对窗口。不改工作流文件，不碰 `data/`，能整个退回。
- 要改的文件：`src/zucai/stats_release.py`、`stats_rows.py`、`injuries_archive.py`、`job_technical.py`、`stats_direct.py`、`docs/ARCHITECTURE.md` 两处；新测试 `tests/test_t283_download_ahead.py`。旧测试一条不改。
- 合并以后派一班确认运行（`operation=predict`，可以和别的共用）：还原这一步在每天出预测的路上。
- **要在 T197-2 第五步以前装好。** 和大考那几天的规矩一样：从试跑到真跑完，中间不合。

## 现状（主干 `fd4553c9feabd9b3ef22942de5f5c69e4f8da491`）

| 处 | 现在怎么做 |
| --- | --- |
| `stats_rows.py` 第 216 行 `_download_shards` | 照清单一片一片下，下完一片核大小和指纹，读进库，再下一片 |
| `injuries_archive.py` 第 88 行 `prepare_receipts` | 缺阵回执也是一份一份下 |
| `stats_release.py` 第 557 行 `ReleaseStore.download` | 每一份先走一次 GitHub 接口，再跳到真正的下载地址。一份一次，算进每小时 5,000 次，全仓库共用 |
| `job_technical.py` 第 31 行 `_PublicAttachments` | 只有试跑（`trial`）走公开地址，不占次数，也是一份一份下 |
| `stats_direct.py` 第 348 行 `DirectArchiveIdentity.validate` | 核每一行都从球队的别名里重认一遍主客两队的接口编号 |

**一、要下多少、用多久**（GitHub 上的数从日志里抄，一行「restore_rows 结束（成功），用时 … 秒」）

- 第 621 班（数据 `9b6fcaab`）：329 个分片（265.1 MB，6,257,098 行）加 777 份缺阵回执，一共 1,106 个小文件。
- 每天那条链最近八班：543.8 到 662.4 秒（第 611、612、614、615、617、619、620、621 班）。补采最近二十一趟（第 208 到 242 趟里进了采集那一步的）：533 到 837 秒。
- **试跑第 618 班读的是同样大小的一份，走公开地址、也是一份一份下：401.7 秒。** 光是不走接口就省两分多钟。
- 补采第 242 趟一共问了 1,647 次 GitHub 接口，一多半是还原下文件用的。

**二、每一段多少秒**（Claude 在自己的机器上拿 12-21 那份数据 `0e54b370` 断网量的：5,329,686 行，文件都在本机，只量搬回来以后的活）

| 段 | 秒 |
| --- | ---: |
| 缺阵回执 | 2.9 |
| 解压、逐行插进库 | 102.7 |
| 从库里重读一遍、逐行核对、算快照 | 134.7 |
| 一共 | 242.9 |

- 核对里最大的是首发那张表：2,955,787 行、39,363 场，86.4 秒；同一场的主客编号只认一次以后 75.0 秒。
- 下文件（同一台机器，从公开地址真下）：一条一条，每份 0.51 秒；六条一起，每份 0.09 秒。1,066 份，指纹全对。
- **照参考改法真走一遍**（12-21 那份，316 个分片加 610 份回执，926 份全从公开地址下，一次没问接口）：283.5 秒，内存最多 755 MB。主干的程序用本机现成的文件、一份不用下：247.9 秒。也就是说，六条一起下，只比一份不用下多了半分钟出头。**两遍的库逐字节一样**：6,927,441,920 字节，SHA-256 `259cb8d806113c35dc5dd2a5c85dd564be39826ce9bc2b7f5a4ba8e318b76554`。

**三、国内联赛补进来以后**（估的，没量过）：65 个赛事约 4.9 万场，行数最多再加六七百万，分片多两百来个。照上面的数推，现在的做法要 15 分钟上下；改完大约 10 分钟。

## 范围（参考改法见附一、附二，可以直接用）

1. **`stats_release.py`**
   - 加 `DOWNLOAD_WORKERS = 6`。
   - `job_technical.py` 里那个走公开地址的类搬到这里，叫 `PublicAssets`：不带凭据，不读环境变量里的代理和令牌。`job_technical.py` 照旧用原来的名字引它。
   - 加 `fetch(release, assets)`：给它一串「库、文件名、放哪儿」，照原来的次序，一个一个交出来，交出来时文件已经在那儿了。规矩：
     - 缺 6 个以内的，照旧一个一个走接口；测试里、本机文件夹那种假库，也照旧。
     - 多于 6 个：六条连接一起从公开地址下。正在下的和下好等用的合起来最多 12 个，盘上不多堆。
     - 有一个取不下来（先照 T227 等 2、5、10 秒重试），马上不再碰公开地址，它和后面的都改走接口、一个一个下，和现在一样。日志照实写（正在下的那几条各写一行，最多六行），只写错误的种类，不写地址。
     - 取到一半断了的，不许留下半截文件。
     - 中途停下来（指纹不对、别处报错），排着的不再下，连接都收掉。
     - 两条路都取不到时，报的错和现在一样，写得出是哪个文件。
2. **`stats_rows.py`、`injuries_archive.py`**：先列出缺哪些，交给 `fetch`；本机已有的照旧直接用，不重下。每一个的大小、SHA-256 照旧核；用完就删、有缓存就留，照旧；一个分片都没有的库照旧报错。
3. **`stats_direct.py`**：`DirectArchiveIdentity` 把每一场的主客接口编号记下来，`validate` 直接取。比赛那一行、球队表它本来就只读一次，所以不会记错。
4. **文档**：`docs/ARCHITECTURE.md` 在 T227 那一段后面加一段；「预留技术还原次数」那一段补一句：平时不占次数，预留留给公开地址取不到的时候。
5. **测试**：新文件照附二。

## 不做

- 不改存的格式、分片怎么切、上传和发布；不少核一样。
- 不改 20 分钟的上限、T245 等次数的规矩、搬家那一班的预留数。
- 不加新的依赖，不把核对拆成两个进程。
- 不碰模型、赔率；BET 保持禁用；开发环境不发体育接口的请求。

## 写单时查过的三样

1. **会不会改到同一个文件**：开着的 #497、#579、#599、#607、#609、#611、#612、#614、#615、#618、#619、#620、#621，拿参考改法一张一张试并，一处都不多撞（#609、#614 和主干自己撞的那几处不算）。
   **T263-2 也改 `job_technical.py`，撞在导入那一行和那个类**：后合的一张这样并：类删掉，`from zucai.stats_release import PublicAssets as _PublicAttachments` 留着，`ReleaseStore` 也留在导入里（T263-2 的 `_release` 要用），T263-2 别的一行不动。
2. **数法一不一样**：「还原多少秒」全用程序自己写的那一行，不用步骤的起止时刻。
3. **拿不拿得到同一份数据**：测试用现有的样本和假的回答就够。真的附件由核对窗口下（本项目自己仓库公开的附件，不是体育接口）。

本单不动模型，也不动模型读到的数，体检命令不用跑。

## 验收标准

**甲、Codex 交审时**

1. `tests/test_t283_download_ahead.py` 全过；旧测试一条不改。下面这几份和它一起贴结果：`tests/test_stats_command.py`、`tests/test_stats_release.py`、`tests/test_stats_rows.py`、`tests/test_injuries_archive.py`、`tests/test_t153_technical_callers.py`、`tests/test_t154_trial_restore.py`、`tests/test_t188_streaming.py`、`tests/test_t188_daily.py`。整套看自动检查；`ruff check src tests`、`ruff format --check src tests` 不报错。
2. PR 里写明：有没有哪一处为了提速少核了东西（应当没有）。

**乙、合并前核对（核对窗口）**

1. 拿最新一份存档，主干和 PR 各还原一遍：主干用本机的分片，PR 真的走公开地址下（只下本项目自己仓库公开的附件，不带凭据）。两边的库逐字节一样（要是 SQLite 自己排页不一样，就改成每张技术表逐行一样，写明）。库一样，预测就不会变，不用再跑预测。
2. 记下 PR 那一遍下文件用了多少秒、整个还原多少秒、内存最多多少；公开地址断掉的情形试一次（把第一份的地址改成取不到），看它改走接口、最后的库还是一样。
3. 整套测试没过的 0；把参考改法逐处改坏，每一种都有测试抓住（Claude 改坏 20 种，抓住 19 种，漏的那一种只是多往前取一格，取到的还是对的；脚本 `trial-scripts/T283/breaks.py`）。
4. 对着头提交写明「可以合并」「每天的预测没变」。

**丙、合并以后（Claude）**

1. 确认那一班：预测照常出，正式模型的版本、参数指纹和上一班一样；日志里「restore_rows 结束（成功）」那一行的秒数，和前八班的 543.8 到 662.4 秒对着写。没有「公开地址取附件失败」那一行；有的话照实写是哪种错、后来怎样。
2. 接着的头一趟补采：同一行的秒数，和前二十一趟的 533 到 837 秒对着写；「GitHub 接口调用」的次数，和第 242 趟的 1,647 次对着写。
3. 不设过关线，照实写省了几分钟。要是没省下来，写明卡在哪一段。

## 以后要补

- **行数翻一倍以后，搬回来以后的活（插库、核对）还是要十分钟上下，这张没动。** 还不够快的话，下一步是把核对拆成两个进程（首发那张表自己就占六成），另写单子。什么时候：T197-2 第五步问了头几批，看还原涨到多少秒再定。
- 搬家那一班（`football-originals.yml`）现在照「两次还原要用掉的次数」留着约 2,480 次不用。还原平时不占次数以后，这个预留可以调小。先放着，看一个月公开地址稳不稳。
- 存一遍（补采每 15 分钟一次、每天那条链末尾一次）里的 `publish_rows`、`export_feeds` 也跟着行数涨，这张没动，见 T238「以后要补」。

## 没试过的

- GitHub 的机器上能省几分钟，没量过：上面的数是在 Claude 自己的机器上量的。
- 公开地址一次开六条连接，GitHub 会不会嫌多：Claude 下 1,066 份、926 份各一遍，没碰上；试跑一直是一条一条下的，也没碰上。真嫌多了，程序会自己改走接口，只是慢回原来的样子。

## 附一：程序和文档的参考改法（主干 `fd4553c9`；围栏里的内容连同末尾那个换行，SHA-256 `9511787ef94e077d30a1eb9bf0454cbdb4e766bc208821c5e6e78ad8a19d9298`）

附一、附二一起贴上去，树是 `4569c90c4de6825b8a6181b7b6fb62a6883bcae5`。

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index d3c600689..bf392f99d 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -1117,6 +1117,11 @@ HTTP 500–599 共用一组等待，依次等 2、5、10 秒，最多问 4 次
 开始接收正文后断流则从附件原地址重新下载，各跳重新计数。清单里没有文件时直接报缺失，不重列。
 4xx 不按此规则重试，已确认的限流按 T91 处理。
 
+**还原时一次下六个（T283）**。一次还原要下一千多个小文件。缺的超过 6 个时，`stats_release.fetch` 从公开的下载地址
+同时取 6 个，照清单的次序交给还原，正在下的和下好等用的合起来最多 12 个。公开地址不带凭据，不占每小时的接口额度。
+有一个取不到（重试照 T227），余下的改走接口一个一个取。大小和 SHA256 照旧逐个核，半截的文件不留在缓存里。
+缺 6 个以内的照旧走接口。逐行核对时，同一场比赛的主客接口编号只认一次。
+
 长期库按主机分别计时，数据接口按客户端计时。上一次请求结束后闲置超过 60 秒，下一次发送前先关闭旧连接池并记下闲置秒数，失败的请求也计时。
 指定 `shard_cache` 时，技术数据行包和人员档的分片上传核验通过后按 `<sha256>.jsonl.zst` 留在缓存中，已有文件保留。
 优先用硬链接，跨盘时复制。下一遍存档核对旧行时仍检查分片大小和 SHA256。
@@ -1146,7 +1151,8 @@ Actions 保留 raw/state/stats_assets 90 天。T217 另存其中的原件。采
 只读抓取 `data/football-feeds` 最新一版的文件名及 `state/stats_rows_manifest.json`。
 一次冷还原要下载每个 `row_shards` 分片和每个 `injury_receipts` 回执，按两张清单涉及的不同
 `tag` 各查一次库、各列完附件。每库有 n 个附件时需 `n // 100 + 1` 页，正好整百也要查最后一页。
-按两次冷还原预留 `ZUCAI_GITHUB_RESERVE`。列完库前先按每库最多 1,000 个附件保护余量，
+按两次冷还原预留 `ZUCAI_GITHUB_RESERVE`。T283 起还原平时走公开地址，这份预留留给公开地址取不到的时候。
+列完库前先按每库最多 1,000 个附件保护余量，
 随后按实际页数计算，上传前计入本批新增的附件。每小时总数本身不够时提示所有者决定。
 本轮剩余次数不足就正常收尾。开工前、每个日包开始前，以及处理完有新增文件的附件或遇到坏包后，
 分别查 `football-feeds.yml` 和 `football-stats-tail.yml` 各自最近 100 次运行，
diff --git a/src/zucai/injuries_archive.py b/src/zucai/injuries_archive.py
index 75fca1341..55f4a955f 100644
--- a/src/zucai/injuries_archive.py
+++ b/src/zucai/injuries_archive.py
@@ -8,7 +8,7 @@ import shutil
 from pathlib import Path
 
 from zucai.sources.base import _atomic_write
-from zucai.stats_release import sha256, upload_verified
+from zucai.stats_release import fetch, sha256, upload_verified
 
 RECEIPTS = "state/injuries_captures"
 
@@ -88,7 +88,7 @@ def publish_receipts(directory, previous, release, tag):
 def prepare_receipts(directory, block, stage, release):
     from zucai.injuries_storage import capture_receipt_paths
 
-    prepared = []
+    prepared, missing = [], []
     check_published(directory, block)
     capture_stage = stage / "capture-validation"
     for asset in block.get("injury_receipts", []):
@@ -99,7 +99,9 @@ def prepare_receipts(directory, block, stage, release):
             verify_bytes(path, asset["sha256"], asset["size"])
             shutil.copyfile(path, staged)
             continue
-        release.download(asset["tag"], asset["name"], staged)
+        missing.append((asset, path, staged))
+    downloads = fetch(release, [(a["tag"], a["name"], staged) for a, _, staged in missing])
+    for (asset, path, staged), _ in zip(missing, downloads, strict=True):
         verify_bytes(staged, asset["sha256"], asset["size"])
         prepared.append((path, staged))
     audit_name = "state/audit/injuries_ingest_audit.csv"
diff --git a/src/zucai/job_technical.py b/src/zucai/job_technical.py
index aa49551c5..42451e3b2 100644
--- a/src/zucai/job_technical.py
+++ b/src/zucai/job_technical.py
@@ -15,7 +15,8 @@ from zucai.predict.goal_pricing.technical import TechnicalRestoreError
 from zucai.run_resources import MemoryExceeded, supervise
 from zucai.sources.base import _atomic_write
 from zucai.stats_archive import ROWS_MANIFEST
-from zucai.stats_release import ReleaseStore, sha256, validate_name, validate_tag
+from zucai.stats_release import PublicAssets as _PublicAttachments
+from zucai.stats_release import sha256
 
 LOG = logging.getLogger(__name__)
 
@@ -28,23 +29,6 @@ def _identity(run):
     return {key: run[key] for key in ("run_id", "database_sha256", "feed_manifest_sha256")}
 
 
-class _PublicAttachments(ReleaseStore):
-    """Trial has no secrets. Fetch the same assets without the REST inventory quota."""
-
-    def __init__(self):
-        super().__init__(token="")
-        self.session.trust_env = False
-
-    def _asset_url(self, asset):
-        tag, name = asset
-        validate_tag(tag)
-        validate_name(name)
-        return f"https://github.com/{self.repository}/releases/download/{tag}/{name}"
-
-    def download(self, tag, name, dest):
-        return self._download_asset((tag, name), dest)
-
-
 def _restore(root):
     from zucai.cloud_predict import _goal_pricing_technical_source
 
@@ -58,6 +42,7 @@ def _restore(root):
     if release is None and (
         os.getenv("ZUCAI_OPERATION") == "trial" or os.getenv("GITHUB_JOB") == "trial"
     ):
+        # Trial has no secrets: every file comes from its public address.
         release = _PublicAttachments()
     db = root / "restored.db"
     inputs = technical.restore_technical_database(
diff --git a/src/zucai/stats_direct.py b/src/zucai/stats_direct.py
index 39c5552ce..d4cf0a03c 100644
--- a/src/zucai/stats_direct.py
+++ b/src/zucai/stats_direct.py
@@ -307,6 +307,7 @@ class DirectArchiveIdentity:
         self.indexes = {}
         self.periods = {}
         self.linked_finished = {}
+        self.sides = {}  # Millions of rows share tens of thousands of matches.
 
     def _match(self, match_id):
         if match_id not in self.matches:
@@ -353,7 +354,9 @@ class DirectArchiveIdentity:
         if match is None or match.source != "apif":
             raise ValueError("直连技术数据分片缺少接口来源的比赛")
         team_ids = match.home_team_id, match.away_team_id
-        sides = self.teams.sides(*team_ids, match.league)
+        if match_id not in self.sides:
+            self.sides[match_id] = self.teams.sides(*team_ids, match.league)
+        sides = self.sides[match_id]
         _check_row(
             row,
             _DIRECT_FIXTURE.fullmatch(match_id),
diff --git a/src/zucai/stats_release.py b/src/zucai/stats_release.py
index 49d5d2429..a9c57a85c 100644
--- a/src/zucai/stats_release.py
+++ b/src/zucai/stats_release.py
@@ -8,9 +8,13 @@ import re
 import shutil
 import time
 import zipfile
+from collections import deque
+from concurrent.futures import ThreadPoolExecutor
+from contextlib import closing
 from dataclasses import dataclass
 from pathlib import Path
 from tempfile import TemporaryDirectory
+from threading import Event, local
 from urllib.parse import quote, urlparse
 
 import requests
@@ -28,6 +32,8 @@ MAX_RELEASE_NUMBER = 99
 # The separate GitHub rate handler repeats only an explicit rejection.
 RETRY_WAITS = (2, 5, 10)
 IDLE_RECONNECT = 60
+# A restore reads over a thousand small files. Six connections took a fifth of the time of one.
+DOWNLOAD_WORKERS = 6
 NAME = r"[A-Za-z0-9][A-Za-z0-9_.-]*"
 GITHUB_HOSTS = {"api.github.com", "uploads.github.com"}
 LOG = logging.getLogger(__name__)
@@ -565,6 +571,73 @@ class ReleaseStore:
                 raise ValueError(f"Release asset 缺失：{tag}/{name}")
             return self._download_asset(assets[name], dest)
 
+    def public_ahead(self, assets):
+        """Save public copies in order, a few at a time. Yield False where the API is still needed.
+
+        These addresses take no credentials and spend no hourly quota. The first file that cannot
+        be read turns them off, so the caller fetches the rest as it always did.
+        """
+        threads, off = local(), Event()
+
+        def save(tag, name, dest):
+            if off.is_set():
+                return False
+            if not hasattr(threads, "store"):
+                threads.store = PublicAssets(self.repository)
+            try:
+                threads.store.download(tag, name, dest)
+            except (OSError, ValueError) as exc:
+                off.set()
+                Path(dest).unlink(missing_ok=True)  # A shard cache must never keep half a file.
+                LOG.warning("公开地址取附件失败（%s），余下的改走接口逐个取", type(exc).__name__)
+                return False
+            return True
+
+        with ThreadPoolExecutor(DOWNLOAD_WORKERS) as pool:
+            waiting = deque()
+            try:
+                for asset in assets:
+                    waiting.append(pool.submit(save, *asset))
+                    if len(waiting) == 2 * DOWNLOAD_WORKERS:
+                        yield waiting.popleft().result()
+                while waiting:
+                    yield waiting.popleft().result()
+            finally:
+                for task in waiting:
+                    task.cancel()
+
+
+class PublicAssets(ReleaseStore):
+    """Read a public repository's assets by address, without credentials or the REST quota."""
+
+    def __init__(self, repository=None):
+        super().__init__(repository, token="")
+        self.session.trust_env = False
+
+    def _asset_url(self, asset):
+        tag, name = asset
+        validate_tag(tag)
+        validate_name(name)
+        return f"https://github.com/{self.repository}/releases/download/{tag}/{name}"
+
+    def download(self, tag, name, dest):
+        return self._download_asset((tag, name), dest)
+
+
+def fetch(release, assets):
+    """Yield each (tag, name, destination) once its file is there, in the given order."""
+    store = getattr(release, "release", release)  # The technical reader wraps a store.
+    if len(assets) <= DOWNLOAD_WORKERS or not isinstance(store, ReleaseStore):
+        for tag, name, dest in assets:
+            release.download(tag, name, dest)
+            yield dest
+        return
+    with closing(store.public_ahead(assets)) as saved:
+        for (tag, name, dest), done in zip(assets, saved, strict=True):
+            if not done:
+                release.download(tag, name, dest)
+            yield dest
+
 
 def publish_raw(raw_root, out, *, release, tag, run_id):
     """ZIP originals and sidecars; an empty source produces no archive or checksum."""
diff --git a/src/zucai/stats_rows.py b/src/zucai/stats_rows.py
index 4065bf0d7..ef0b2d830 100644
--- a/src/zucai/stats_rows.py
+++ b/src/zucai/stats_rows.py
@@ -34,6 +34,7 @@ from zucai.stats_direct import direct_row_season
 from zucai.stats_failures import SCOPED_AUDIT, ScopedIdentityRedirectError
 from zucai.stats_identity import approved_fd_merges, verify_fd_redirect
 from zucai.stats_release import (
+    fetch,
     keep_uploaded,
     sha256,
     upload_checksums,
@@ -217,22 +218,29 @@ def _download_shards(block, directory, release, tag=None, *, shard_cache=None, d
     cache = Path(shard_cache) if shard_cache is not None else None
     if cache is not None:
         cache.mkdir(parents=True, exist_ok=True)
-    found = False
-    for shard in block["row_shards"]:
-        if tag is not None and shard["tag"] != tag:
-            continue
-        found = True
+    shards = [
+        (shard, (cache or directory) / f"{shard['sha256']}.jsonl.zst")
+        for shard in block["row_shards"]
+        if tag is None or shard["tag"] == tag
+    ]
+    missing = [
+        (shard["tag"], shard["name"], compressed)
+        for shard, compressed in shards
+        if cache is None or not compressed.exists()
+    ]
+    wanted = {compressed for _, _, compressed in missing}
+    downloads = fetch(release, missing)
+    for shard, compressed in shards:
         if diagnostics is not None:
             diagnostics["asset"] = (shard["tag"], shard["name"])
-        compressed = (cache or directory) / f"{shard['sha256']}.jsonl.zst"
-        if cache is None or not compressed.exists():
-            release.download(shard["tag"], shard["name"], compressed)
+        if compressed in wanted:
+            next(downloads)
         if compressed.stat().st_size != shard["size"] or sha256(compressed) != shard["sha256"]:
             raise ValueError("技术数据分片 SHA256 或大小校验失败")
         yield shard, _read_shard(compressed, shard, diagnostics)
         if cache is None:
             compressed.unlink()
-    if tag is not None and not found:
+    if tag is not None and not shards:
         raise ValueError(f"技术数据清单没有 Release {tag}")
     if diagnostics is not None:
         diagnostics.pop("asset", None)
````

## 附二：新测试 `tests/test_t283_download_ahead.py`（整份；SHA-256 `43fcce1bf0bf998942ac6aa02d326528676abdcd37d3d4f0e860cb84609e3b0b`）

````python
"""T283: a restore reads its many small files several at a time, or exactly as it did before."""

import gzip
import hashlib
import json
import re
import sqlite3
import threading
from contextlib import closing

import pytest
import requests
import responses

from test_stats_rows import rows
from test_t188_streaming import _split
from test_t188_streaming import archive as archive
from zucai.injuries_archive import prepare_receipts
from zucai.predict.goal_pricing import technical
from zucai.stats_direct import DirectArchiveIdentity, direct_parser_version
from zucai.stats_release import DOWNLOAD_WORKERS, PublicAssets, ReleaseStore, fetch, sha256
from zucai.stats_rows import restore_rows

TAG = "stats-raw-202612"
API = "https://api.github.com/repos/owner/repo/releases"
PUBLIC = "https://github.com/owner/repo/releases/download"
TOKEN = "github-private-test-token"


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr("zucai.stats_release.time.sleep", lambda seconds: None)
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    return ReleaseStore("owner/repo")


def _assets(folder, count):
    return [(TAG, f"{i}.gz", folder / f"{i}.gz") for i in range(count)]


def _public(answer):
    def callback(request):
        assert request.headers.get("Authorization") is None
        return answer(int(re.search(r"/(\d+)\.gz$", request.url)[1]))

    responses.add_callback(responses.GET, re.compile(re.escape(PUBLIC)), callback=callback)


def _api(count):
    responses.get(f"{API}/tags/{TAG}", json={"id": 1, "tag_name": TAG})
    responses.get(f"{API}/1/assets", json=[{"id": i, "name": f"{i}.gz"} for i in range(count)])
    for i in range(count):
        responses.get(f"{API}/assets/{i}", body=f"api {i}")


def _hosts():
    return [call.request.url.split("/")[2] for call in responses.calls]


@responses.activate
def test_many_files_are_open_at_once_and_arrive_in_order_without_credentials(store, tmp_path):
    together = threading.Barrier(DOWNLOAD_WORKERS, timeout=20)

    def answer(number):
        if number < DOWNLOAD_WORKERS:
            together.wait()  # Passes only when this many requests are open at the same time.
        return 200, {}, f"public {number}"

    _public(answer)
    assets, seen = _assets(tmp_path, 20), []
    for dest in fetch(store, assets):
        assert dest.read_text() == f"public {len(seen)}"
        seen.append(dest)
    assert seen == [dest for _, _, dest in assets]
    assert _hosts() == ["github.com"] * 20
    assert PublicAssets(store.repository).token == ""


@responses.activate
def test_a_handful_of_files_still_uses_the_ordinary_route(store, tmp_path):
    _api(DOWNLOAD_WORKERS)
    files = fetch(store, _assets(tmp_path, DOWNLOAD_WORKERS))
    assert [dest.read_text() for dest in files] == [f"api {i}" for i in range(DOWNLOAD_WORKERS)]
    assert set(_hosts()) == {"api.github.com"}


@pytest.mark.parametrize("broken", [0, 9])
@pytest.mark.parametrize("failure", [404, 503, "connection"])
@responses.activate
def test_first_unreadable_public_file_sends_the_rest_through_the_api(
    store, tmp_path, caplog, broken, failure
):
    def answer(number):
        if number != broken:
            return 200, {}, f"public {number}"
        if failure == "connection":
            raise requests.ConnectionError("refused")
        return failure, {}, "no"

    _public(answer)
    _api(40)
    read = [dest.read_text() for dest in fetch(store, _assets(tmp_path, 40))]
    late = broken + 2 * DOWNLOAD_WORKERS
    assert read[:broken] == [f"public {i}" for i in range(broken)]
    assert read[broken] == f"api {broken}"
    assert read[late:] == [f"api {i}" for i in range(late, 40)]
    assert [text.split()[1] for text in read] == [str(i) for i in range(40)]
    assert "公开地址取附件失败" in caplog.text
    assert TOKEN not in caplog.text and "https://" not in caplog.text


@responses.activate
def test_no_public_access_costs_one_round_of_retries_then_reads_as_before(store, tmp_path):
    _api(60)
    read = [dest.read_text() for dest in fetch(store, _assets(tmp_path, 60))]
    assert read == [f"api {i}" for i in range(60)]
    assert _hosts().count("github.com") <= 4 * DOWNLOAD_WORKERS
    assert _hosts().count("api.github.com") == 62


@responses.activate
def test_only_a_few_files_are_read_ahead_of_the_one_in_use(store, tmp_path):
    _public(lambda number: (200, {}, "public"))
    files = fetch(store, _assets(tmp_path, 100))
    next(files)
    for _ in range(50):
        if len(responses.calls) > 2 * DOWNLOAD_WORKERS:
            break
        threading.Event().wait(0.01)
    assert len(responses.calls) == 2 * DOWNLOAD_WORKERS
    files.close()


@responses.activate
def test_stopping_early_drops_the_queue_and_ends_the_threads(store, tmp_path):
    stopped = threading.Event()

    def answer(number):
        if number > 1:
            stopped.wait(20)
        return 200, {}, "public"

    _public(answer)
    before = threading.active_count()
    files = fetch(store, _assets(tmp_path, 100))
    next(files)
    next(files)
    timer = threading.Timer(0.3, stopped.set)
    timer.start()
    files.close()
    timer.join()
    assert threading.active_count() == before
    assert len(responses.calls) <= 2 + DOWNLOAD_WORKERS


def test_a_failed_public_copy_leaves_no_half_file_in_the_cache(store, tmp_path, monkeypatch):
    def download(self, tag, name, dest):
        dest.write_text("half" if name == "5.gz" else "whole")
        if name == "5.gz":
            raise requests.ConnectionError("cut off")

    monkeypatch.setattr(PublicAssets, "download", download)
    files = fetch(store, _assets(tmp_path, 20))
    next(files)
    files.close()
    assert not (tmp_path / "5.gz").exists()
    assert {path.read_text() for path in tmp_path.iterdir()} == {"whole"}


@responses.activate
def test_technical_reader_still_names_the_file_that_neither_route_has(store, tmp_path):
    _public(lambda number: (404, {}, "") if number == 7 else (200, {}, "public"))
    _api(7)
    reader = technical._ReleaseReader(store, "a" * 64)
    with pytest.raises(technical.TechnicalRestoreError, match=f"{TAG}/7.gz") as caught:
        list(fetch(reader, _assets(tmp_path, 8)))
    assert caught.value.reason_code == "technical_restore_failed"


@pytest.mark.parametrize("damage", [False, True])
@responses.activate
def test_restore_from_public_files_equals_the_local_one_and_still_checks_hashes(
    archive, store, tmp_path, monkeypatch, damage
):
    database, block, local = archive
    _split(database, block, local)
    monkeypatch.setattr("zucai.stats_release.DOWNLOAD_WORKERS", 2)
    for number, shard in enumerate(block["row_shards"]):
        body = (local.root / shard["tag"] / shard["name"]).read_bytes()
        responses.get(
            f"{PUBLIC}/{shard['tag']}/{shard['name']}",
            body=b"x" + body[1:] if damage and number == 2 else body,
        )
    before = sha256(database)
    if damage:
        with pytest.raises(ValueError, match="SHA256"):
            restore_rows(database, release=store)
        assert sha256(database) == before
        return
    assert restore_rows(database, release=store)["match_stats"] == 3
    public = rows(database)
    assert len(public) == 3 and set(_hosts()) == {"github.com"}
    # A second pass compares every stored value with the same files read locally.
    assert restore_rows(database, release=local)["match_stats"] == 0
    assert rows(database) == public


def test_a_library_without_shards_is_still_an_error(archive, store):
    database, _, _ = archive
    with pytest.raises(ValueError, match="技术数据清单没有 Release"):
        restore_rows(database, release=store, tag="stats-raw-209901")


@responses.activate
def test_absence_receipts_are_read_together_and_kept_ones_are_not_read_again(store, tmp_path):
    receipts = []
    for number in range(9):
        doc = {"receipt_version": "t38-injury-capture-v3", "number": number}
        data = gzip.compress(json.dumps(doc).encode(), mtime=0)
        digest = hashlib.sha256(data).hexdigest()
        asset = dict(tag=TAG, name=f"{digest}.json.gz", sha256=digest, size=len(data))
        asset["relative_path"] = f"state/injuries_captures/{asset['name']}"
        receipts.append((asset, data))
        if number == 4:
            kept = tmp_path / "data" / asset["relative_path"]
            kept.parent.mkdir(parents=True)
            kept.write_bytes(data)
        else:
            responses.get(f"{PUBLIC}/{TAG}/{asset['name']}", body=data)
    block = {"injury_receipts": [asset for asset, _ in receipts]}
    prepared = prepare_receipts(tmp_path / "data", block, tmp_path / "stage", store)
    assert [(path.name, staged.read_bytes()) for path, staged in prepared] == [
        (asset["name"], data) for i, (asset, data) in enumerate(receipts) if i != 4
    ]
    assert _hosts() == ["github.com"] * 8


def test_each_match_looks_up_its_own_two_provider_numbers_once():
    def row(fixture, side, team, number):
        return dict(
            provider="apif",
            provider_fixture_id=fixture,
            match_id=f"apif:{fixture}",
            side=side,
            team_id=team,
            provider_team_id=number,
            parser_version=direct_parser_version({"league": {"season": 2026}}, "test-v1"),
            period_basis="90",
            eligible_90=True,
            extra_time_included=False,
            raw_sha256="a" * 64,
        )

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE teams (id, name, aliases)")
        db.execute(
            "CREATE TABLE matches "
            "(match_id, source, league, home_team_id, away_team_id, kickoff_utc, status)"
        )
        db.execute(
            "CREATE TABLE apif_fixture_index (provider_fixture_id, league, season, "
            "home_provider_id, away_provider_id, kickoff_utc)"
        )
        db.executemany(
            "INSERT INTO teams VALUES (?,?,?)",
            [(i, f"team {i}", json.dumps([f"apif:英超:team:{i * 10}"])) for i in range(1, 5)],
        )
        db.executemany(
            "INSERT INTO matches VALUES (?,'apif','英超',?,?,'2026-12-01T20:00:00Z','finished')",
            [("apif:71", 1, 2), ("apif:72", 3, 4)],
        )
        identity = DirectArchiveIdentity(db)
        look, asked = identity.teams.sides, []
        identity.teams.sides = lambda *teams: asked.append(teams) or look(*teams)
        for _ in range(3):
            identity.validate(row("71", "home", 1, 10))
            identity.validate(row("72", "home", 3, 30))
            identity.validate(row("71", "away", 2, 20))
            identity.validate(row("72", "away", 4, 40))
        assert asked == [(1, 2, "英超"), (3, 4, "英超")]
        with pytest.raises(ValueError, match="主客身份"):
            identity.validate(row("72", "away", 4, 20))
````
