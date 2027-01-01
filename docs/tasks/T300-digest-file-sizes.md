# T300 数据分支上哪个文件快到上限，日报写一行

## 来源

- 任务表 #228「为赶进度先放下的」里 12-23 写 T222 时记的那一条：数据分支上有文件快到上限时，日报不提醒，只写在运行日志里，没人看就漏。定的是「上线前做完」，单子一直没写。
- 做法、参考改法、测试是 Claude 01-02 写的（附一），在主干的草稿副本上断网跑过；没有在整库、真存档上跑过。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它管的是「数据存得上去」：数据分支上单个文件过了 95 MB，那一班的数据整个存不上去（`scripts/publish-football-feeds.sh` 发布前拦住），当天的预测也就发不出来。现在快到线只在运行日志里提一句。

每天的预测一个数不变；今天的日报一个字不变（今天没有文件到线，见「现状」）；不问接口，不花钱，不碰 `data/`，不改表，不改工作流文件。

## 大白话

1. 每天的数据都存在仓库的数据分支上。那里一个文件不能太大：过了 50 MB，发布那一步在运行日志里提醒一句；过了 95 MB，发布那一步直接拦住，这一班的数据全都存不上去。
2. 提醒只写在运行日志里，平常没人翻。哪个文件悄悄长到 95 MB，头一个知道的办法是「那一班坏了」。
3. 改成：日报每次生成的时候，把数据分支上的文件大小数一遍；到了 95 MB 的五分之四（76 MB）的，在日报上写一行，点名是哪个文件、多大。没有这样的文件就不写。
4. 今天最大的文件是 62.9 MB，没到 76 MB，所以这一张装上以后日报照旧，一个字不多。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T300-digest-file-sizes`，一个 PR，标题 `【AI交接】T300: 数据分支上哪个文件快到上限，日报写一行`。
- **今天的主干上就能开工，不用等别的 PR。**
- 审查：DeepSeek；合并前核对：核对窗口，能和别的一起核。能整个退回。
- 要改的文件 4 个（加 101 减 1）：新文件 `src/zucai/digest_sizes.py`、`src/zucai/daily_digest.py`（两行）、新测试 `tests/test_digest_sizes.py`、`docs/ARCHITECTURE.md` 三句。参考改法在附一，可以直接用；和附一不一样的地方在 PR 里写明为什么。
- 只改日报：合并以后跟一次 `operation=digest` 就行，能和挨着合的共用，不跑整条链。
- **大考的试跑和真跑中间别合。**

## 现状（主干 `e3c3df2fcb2d3e960c7b5e5560e019b1f181726b`）

1. `src/zucai/archive_sizes.py` 第 10–11 行：`WARN_BYTES = 50_000_000`、`BLOCK_BYTES = 95_000_000`。`scripts/publish-football-feeds.sh` 第 11–25 行发布前调它：只看**这一次改过的**文件，过 50 MB 的往运行日志和运行小结里写一句，过 95 MB 的返回失败、不发布。
2. 日报（`src/zucai/daily_digest.py` 的 `generate`）不读这些。日报那个活把数据分支整个检出在 `cloud-data`（`.github/workflows/football-feeds.yml` 的 `digest`，`fetch-depth: 0`），文件都在手边。
3. 数据分支今天的样子（提交 `dcfc110f248e86cbb8e16d7fcb7762ddf984b368`，01-02 03:09 存的；Claude 用 GitHub 的目录接口数的，22,627 个文件一共 2.4 GB）：

| 文件 | 大小 | 说明 |
| --- | ---: | --- |
| `state/audit/stats_ingest_audit.csv` | 62,881,919 字节（62.9 MB） | 12-07 以后没再改过，后来的都写进 `state/audit/stats_ingest_audit/` 下面 40 MB 一份的分片 |
| `state/apif_fixture_index.jsonl` | 41,708,126 字节（41.7 MB） | 还在长：12-15 是 28.0 MB，12-25 是 32.3 MB，12-31 是 32.5 MB，01-01 接上英冠、巴甲、法乙以后 41.7 MB（T256 写单时估的就是 41.4 MB）。21,514 行，一行 1,939 字节上下 |
| 分片 `state/audit/stats_ingest_audit/00000N.csv` | 每份 40.0 MB 封顶 | 不会再长 |
| `state/audit/apif_identity_matches.csv` | 26.8 MB | 每场只留整季页最新那一行（T197-2 范围第 9 条，随 #579 装上了），页变了不再加行；T197-2 补完估到 42 MB 上下（审查窗口推的） |
| `state/match_rounds.jsonl` | 24.5 MB | T197-2 补完估到 37 MB |
| `state/matches.jsonl` | 21.6 MB | T197-2 补完估到 34 MB |

   过 50 MB 的 1 个，过 76 MB 的 0 个。

## 范围

1. 新文件 `src/zucai/digest_sizes.py`，一个函数 `size_lines(archive)`：把存档目录里每个普通文件的大小数一遍，到了 `BLOCK_BYTES` 五分之四（`NEAR_BYTES`，76,000,000 字节）的，拼成一行返回；没有就返回空。
   - 上限的数从 `archive_sizes.BLOCK_BYTES` 来，不另写一个数；哪天那条线改了，这里跟着走。
   - 顶层的 `.git` 不进去数（里面的包文件不是数据文件）；别处叫 `.git` 的照数。符号链接不数。
   - 一行里大的在前；每个文件写路径和大小（十进制的 MB，一位小数）。路径照 `archive_sizes.py` 的写法放进 `<code>`，过一遍 `html.escape`。
   - 那一行的话：`数据分支有 N 个文件快到 95 MB 的上限，过了这一班的数据就存不上去：<code>路径</code> 76.0 MB；…。`
2. `daily_digest.py` 的 `generate` 里，把这一行放在「采集归档 UTC…记分板截点 UTC…」那一行后面、「缺失状态不推断为成功」前面。（放这里是试过的：放在「采集状态」那一行后面会和 #654 撞，放在积分榜那一行后面、把 `import` 放在文件顶上排好的位置会和 #642 撞。）
3. `docs/ARCHITECTURE.md`「T25 每日摘要与 Issue 推送」一节加三句。
4. 测试 `tests/test_digest_sizes.py` 5 条（附一里有）：差一个字节不写；到线的写、大的在前、路径转义；只有顶层的 `.git` 不数；符号链接不数；日报里只多这一行、别的行一样。大文件用「空洞文件」造，不真写几十 MB。

## 不做

- 不改发布前那道拦截（50 MB 提醒、95 MB 拦住照旧），不改哪条线。
- 不搬、不拆任何文件。62.9 MB 那一份旧的、41.7 MB 那一份还在长的，怎么处置不在这一张（见「以后要补」）。
- 不改日报别的行；不碰平局、比分那几处的写法。
- 不碰赔率；不看这一张改前改后准不准。
- 50 MB 到 76 MB 之间的不在日报上写（今天有 1 个，12-07 以后没动过；写了就是天天一行没用的话）。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：附一贴在主干 `e3c3df2fcb2d3e960c7b5e5560e019b1f181726b` 上，树是 `08b180bda8964983b1ddccd9f493f03fff1e0be7`。Claude 拿这棵树和开着的九个 PR 逐个试合：#642、#644、#654、#662、#668、#671、#672、#675、#676（草稿），再加 T294 的参考改法，**都不撞**。`daily_digest.py` 同时被 #642、#654、#668 改，所以附一那两行的位置是挑过的（范围第 2 条）；**想挪位置，先照这三张试合一遍**。#647（草稿）不改这四个文件。
2. **数是不是同一种数法**：大小是文件自己的字节数（和发布前那道拦截数的是同一个数），MB 是十进制（95 MB 就是 95,000,000 字节）。「现状」那张表是从 GitHub 的目录接口读的，和在检出的目录里数出来的应当一样；核对窗口在真存档上再对一遍。
3. **实现者拿不拿得到同一份数据**：测试只用测试里自己造的文件和 `tests/test_daily_digest.py` 里现成的小存档，不联网。真存档那一遍归核对窗口。

## 验收标准

### 甲、交审以前（Codex）

1. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。老测试一条不改（`tests/test_daily_digest.py` 那三份「期望的日报」一个字节不变）。
2. 新测试先在没改的主干上跑一遍（只放测试、不放程序），把没过的输出贴出来。
3. 把改法逐处改坏，至少六处，每一处写明是哪条测试抓住的。要有这几样：门槛差一个字节、顶层 `.git` 也数了、别处的 `.git` 也跳了、符号链接也数了、小的排在前、路径没转义、没接进日报。
4. PR 里写明：在你手上那份存档目录上跑 `size_lines`，返回的是什么、最大的三个文件各多大、是哪一份存档（提交号）。

### 乙、合并以前（核对窗口，断网；能和别的一起核）

1. 最近一班的真存档（整个数据分支检出，带 `.git`）：日报改前改后各出一遍，**逐字节一样**（今天没有文件到 76 MB）。
2. 同一份存档里放一个 76 MB 以上的空洞文件再出一遍：只多那一行，别的行一样；`.git` 里的包文件没被点名。
3. 数一遍存档里最大的五个文件，和「现状」那张表对；`size_lines` 在两万五千个文件上用了多久，写一句。
4. 对得上，在 PR 上写「可以合并」「每天的预测没变」。每天的预测不经过这里。

### 丙、合并以后（Claude 收）

- 跟的那一次 `operation=digest` 成功；日报里没有这一行（那时候要是真有文件到了 76 MB，就有这一行，文件和大小对得上）。回执。

## 以后要补（同时记在任务表 #228 的埋点）

- **`state/apif_fixture_index.jsonl`（41.7 MB，还在长）**：一行将近 2 KB，是把接口的原件整段存在 `evidence` 里。T197-2 照「从接口导入」走不往这里加行（T197-2 第 67 行），所以大批补老比赛不会顶到线；可它每接一个带技术数据的联赛就长一截。要不要照审计文件那样拆成分片，另量另出单。这一张装上以后，它到 76 MB 日报会喊。
- `state/audit/stats_ingest_audit.csv`（62.9 MB，12-07 以后没动）：读它的地方有十来处，是不是还都要它，另查。
- `state/audit/apif_round_sources.csv`（今天 5.9 MB，审查窗口数的）每变一页加一行（T197-2 第 198 行记过要搬），这一张不搬。
- 埋点里原来写的「Claude 每周一看一次文件大小」，这一张装上以后不用了。
- 整套测试写单时没跑（Claude 只跑了日报那五份测试文件 106 条），归验收甲。

## 试过的

- Claude：附一贴在主干 `e3c3df2f…` 上，树 `08b180bda8964983b1ddccd9f493f03fff1e0be7`；`tests/test_digest_sizes.py` 5 条过；连 `tests/test_daily_digest.py`、`tests/test_digest_horizon.py`、`tests/test_digest_odds.py`、`tests/test_digest_catalog_availability.py` 一共 106 条过；`ruff check src tests examples`、`ruff format --check src tests` 过。
- 位置试过三种（范围第 2 条）：前两种各和一张开着的 PR 撞，第三种九张都不撞。
- 没做的：没在真存档上跑；没逐处改坏；整套测试没跑。

## 附一 参考改法（Claude 写的；4 个文件，加 101 减 1；143 行，SHA-256 `071668f2293854dd38846cd60e8780a8be503a702ff5b7e64d10a1b551e5e6ad`，末尾留一个换行；贴在主干 `e3c3df2fcb2d3e960c7b5e5560e019b1f181726b` 上）

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index a2df155..b02bc43 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -2871,6 +2871,9 @@ F 账本与记分板在同一发布事务内写入，失败恢复旧字节；同
 拒绝符号链接。T39 同时写 `daily/<北京日>/<run>.md|json` 不可覆盖版本，含生成UTC、输入哈希、
 本日更新序号、上一版引用与每账户待结 record_id / 最早腿开球 / 发报时分类；写失败一起恢复旧字节。
 同run但不同输入或时刻另加内容后缀，相同输入重复生成字节一致；禁止倒退当日已有版本。
+T300 起摘要另数一遍归档目录里每个普通文件的大小（顶层 `.git` 和符号链接不算）：到了发布拦截线
+（`archive_sizes.BLOCK_BYTES`，95 MB）五分之四的，在「记分板截点」那一行后面写一行，列出路径和大小，大的在前；
+没有这样的文件就不写，摘要别的字节不变。
 旧冻结文件与清单不改；daily目录仍由数据分支 Git 保存。
 
 T258 在「预测覆盖明细」前加第一个大标题「今天挑的单关和二串一（只记账，不下注）」。
diff --git a/src/zucai/daily_digest.py b/src/zucai/daily_digest.py
index 9684416..5e714a8 100644
--- a/src/zucai/daily_digest.py
+++ b/src/zucai/daily_digest.py
@@ -9,7 +9,7 @@ from datetime import UTC, datetime, timedelta
 from pathlib import Path
 from statistics import fmean
 
-from zucai import daily_picks
+from zucai import daily_picks, digest_sizes
 from zucai.api_missed_dates import MISSED_DATES_FILE, missed_date_lines
 from zucai.apif_budget import utc_stamp
 from zucai.archive_originals import scan as scan_originals
@@ -1171,6 +1171,7 @@ def generate(
         *filter(None, [standings_digest(archive, at)]),
         f"采集归档 UTC：{_text(feed.get('created_utc'))}；"
         f"记分板截点 UTC：{_text((summary or {}).get('as_of_utc'))}。",
+        *digest_sizes.size_lines(archive),
         "缺失状态不推断为成功；以下均为已归档快照，不代表实时信息。",
         *daily_picks.section(archive, at, selection),
         *monthly_render.section(archive, at, repository),
diff --git a/src/zucai/digest_sizes.py b/src/zucai/digest_sizes.py
new file mode 100644
index 0000000..afe17d2
--- /dev/null
+++ b/src/zucai/digest_sizes.py
@@ -0,0 +1,33 @@
+"""One digest line for data-branch files that are close to the publish size limit."""
+
+import html
+import os
+from pathlib import Path
+
+from zucai.archive_sizes import BLOCK_BYTES
+
+NEAR_BYTES = BLOCK_BYTES * 4 // 5
+
+
+def size_lines(archive):
+    """Name every regular file at or above four fifths of the limit that blocks publishing."""
+    root = Path(archive)
+    near = []
+    for folder, names, files in os.walk(root):
+        if Path(folder) == root and ".git" in names:
+            names.remove(".git")
+        for name in files:
+            path = Path(folder, name)
+            if path.is_symlink():
+                continue
+            size = path.stat().st_size
+            if size >= NEAR_BYTES:
+                near.append((-size, path.relative_to(root).as_posix()))
+    if not near:
+        return []
+    listed = "；".join(
+        f"<code>{html.escape(key)}</code> {-size / 1e6:.1f} MB" for size, key in sorted(near)
+    )
+    limit = BLOCK_BYTES // 1_000_000
+    head = f"数据分支有 {len(near)} 个文件快到 {limit} MB 的上限，过了这一班的数据就存不上去："
+    return [f"{head}{listed}。"]
diff --git a/tests/test_digest_sizes.py b/tests/test_digest_sizes.py
new file mode 100644
index 0000000..0c77094
--- /dev/null
+++ b/tests/test_digest_sizes.py
@@ -0,0 +1,63 @@
+"""T300: the digest names data-branch files that are close to the publish size limit."""
+
+import os
+from datetime import UTC, datetime
+
+from test_daily_digest import digest_archive as digest_archive
+from zucai.archive_sizes import BLOCK_BYTES
+from zucai.daily_digest import generate
+from zucai.digest_sizes import NEAR_BYTES, size_lines
+
+NOW = datetime(2026, 11, 3, 10, tzinfo=UTC)
+
+
+def sparse(path, size):
+    path.parent.mkdir(parents=True, exist_ok=True)
+    path.touch()
+    os.truncate(path, size)
+
+
+def test_nothing_is_said_below_four_fifths_of_the_limit(tmp_path):
+    assert NEAR_BYTES == 76_000_000 and BLOCK_BYTES == 95_000_000
+    sparse(tmp_path / "state" / "a.jsonl", NEAR_BYTES - 1)
+    assert size_lines(tmp_path) == []
+
+
+def test_near_files_are_named_largest_first_with_their_size(tmp_path):
+    sparse(tmp_path / "state" / "a.jsonl", NEAR_BYTES)
+    sparse(tmp_path / "state" / "audit" / "b_&c.csv", 90_000_000)
+    sparse(tmp_path / "small.csv", 10)
+    assert size_lines(tmp_path) == [
+        "数据分支有 2 个文件快到 95 MB 的上限，过了这一班的数据就存不上去："
+        "<code>state/audit/b_&amp;c.csv</code> 90.0 MB；<code>state/a.jsonl</code> 76.0 MB。"
+    ]
+
+
+def test_only_the_git_folder_at_the_top_is_left_out(tmp_path):
+    sparse(tmp_path / ".git" / "objects" / "pack.bin", 90_000_000)
+    assert size_lines(tmp_path) == []
+    sparse(tmp_path / "state" / ".git" / "kept.bin", NEAR_BYTES)
+    assert size_lines(tmp_path) == [
+        "数据分支有 1 个文件快到 95 MB 的上限，过了这一班的数据就存不上去："
+        "<code>state/.git/kept.bin</code> 76.0 MB。"
+    ]
+
+
+def test_a_link_to_a_large_file_is_not_counted(tmp_path):
+    sparse(tmp_path / "outside.bin", 90_000_000)
+    archive = tmp_path / "archive"
+    archive.mkdir()
+    (archive / "link.bin").symlink_to(tmp_path / "outside.bin")
+    assert size_lines(archive) == []
+
+
+def test_digest_carries_the_line_only_when_a_file_is_near(digest_archive, tmp_path):
+    before = generate(digest_archive, tmp_path / "one", now=NOW, run_id="offline-1").read_text()
+    assert "快到 95 MB 的上限" not in before
+    sparse(digest_archive / "extra" / "near.bin", NEAR_BYTES)
+    after = generate(digest_archive, tmp_path / "two", now=NOW, run_id="offline-1").read_text()
+    line = (
+        "数据分支有 1 个文件快到 95 MB 的上限，过了这一班的数据就存不上去："
+        "<code>extra/near.bin</code> 76.0 MB。"
+    )
+    assert [x for x in after.splitlines() if x not in before.splitlines()] == [line]
````
