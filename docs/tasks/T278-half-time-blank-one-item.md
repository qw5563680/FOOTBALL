# T278 上下半场的技术统计：对不上的只空那一项，不再整场丢掉

## 来源

- [T75-2](T75-2-half-time-collection.md) 装上以后头一趟（第 236 趟补采，12-31 早上）问了 3,594 场，有 300 场整场没收。逐场和原件对过，写在 #585 的评论 8238183220。
- 那条评论里说「要不要改成只丢对不上的那一项，写 T263-4 的时候一起定」。提前写，是因为越往前丢得越多：9、10 月开球的一百场丢十四场，11、12 月的一百场丢不到两场；还有两万来场正在问，照现在的规矩还要再丢两三千场（照 9、10 月那个比例推的）。
- 开工照所有者 12-30 17:45 点头的做法：任务单写好、审查窗口看过、DeepSeek 审过进了主干的，直接挂「能」。不花钱，不多问接口，每天的预测不变。

**它帮我们比赔率多知道什么**：上半场强还是下半场强，数全一点。用不用得上，T263-4 量过、大考说了算。

## 大白话

1. 接口一页里给三份数：上半场、下半场、全场。现在的规矩是，只要有一项「上半场加下半场不等于全场」，这一场整场不要。
2. 头一趟丢的 300 场，243 场只有一项对不上，多半只差 1（封堵射门、扑救、射偏、射正最多）。同一场别的五六十个数都是好的，跟着一起丢了。
3. 改成：哪一队哪一项对不上，就把这一队这一项的上半场、下半场两格空着，写明空的是哪一项；别的照存。不猜、不凑。
4. 一场里超过三项对不上，照旧整场不要。3,594 场里只有 10 场，其中 7 场是踢完两周以内问的，接口自己还在改数。
5. 已经丢掉的，原件都在我们自己手里，补采时拿出来重读一遍就行，不用再问接口。拿真数据走过：300 场捡回来 290 场。
6. 每天的预测一个数不变：现在没有哪个模型读上下半场的数。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（12-31 拿附一、附二写成一个临时提交试并过，主干 `70830dd6`）：开着的 #579、#599、#607、#609、#610、#611、#612 都不撞。[T228](T228-ask-again-when-dropped.md) 也改 `stats_batch.py`，是第 19 行和第 965 行一带，离这里两百多行，参考改法叠得上。别的等着写的单子没提到这四个文件；T218-2 提到了，它还没开工。
2. **数法**：「一项」＝一队的一个统计项（每队 19 项）。「对不上」＝整数的项两半相加不等于同一页的全场，预期进球相加和全场差过 0.02，和现在一样。「场」＝接口的一个比赛编号。
3. **实现者拿不拿得到数据**：测试全用 `data/fixtures/t75/` 里的真实原件改出来的样本。真数据那一遍由核对窗口走（验收乙）。

## 现状（主干 `70830dd6`，行号用 `grep -n` 取的）

- `src/zucai/sources/apif_stats.py` 第 194 行 `parse_half_statistics`：第 228 行，一项对不上就抛错。离线入库的命令也用它。
- `src/zucai/stats_halves.py` 第 202 行 `_parse`：第 217 行接住这个错，整场记成 `refused`，四份数全空。第 72 行 `due`：开球满 14 天以后才问的、问过两遍的，`refused` 不再问。
- 原件在 Release 的附件里，`state/half_statistics/packages.json` 记了每一个包；`stats_fixture_repair.py` 第 34 行 `fixture_originals` 照位置取原件，取的时候核包的大小和指纹。
- `src/zucai/stats_batch.py` 第 1183 行 `collect_tail_halves`：补采最后一步；第 1487 行：这一批问过半场，才写月份文件。

头一趟那 300 场，对不上几项（Claude 拿原件数的）：

| 对不上几项 | 场 |
| ---: | ---: |
| 1 | 243 |
| 2 | 41 |
| 3 | 6 |
| 4 到 17 | 10 |

- 哪些项最多：封堵射门 78、扑救 60、射偏 50、射正 38、黄牌 33、禁区外射门 31、传球成功 28、禁区内射门 24、传球 23、越位 21、角球 12。
- 三项以内的 290 场，捡回来以后一场平均有 57.5 个数，本来就收下的那些一场平均 60.2 个。

## 范围

### 甲、解析（`sources/apif_stats.py`）

`parse_half_statistics` 加一个参数 `mismatched=None`：

1. 不传，和现在一字不差：一项对不上就抛错。离线入库的命令不传。
2. 传一个空清单进来：对不上的不抛错，把「哪一边:哪一项」（例如 `away:shots`）加进清单，这一边这一项的上半场、下半场都改成空，`missing_reason` 写 `halves_do_not_add_up`。另一边、别的项不动。
3. 比赛身份不对、只有一边有数、数值不合规这些，照旧抛错。

### 乙、判一页（`stats_halves.py` 的 `_parse`）

1. 常量 `MAX_MISMATCHED = 3`。
2. 三项以内：`ok`，说明写 `上下半场相加不等于全场，空着：home:shots、away:saves`。
3. 超过三项：`refused`，四份数全空，说明写 `上下半场相加不等于全场的有 N 项：……`，一项一项列出来。
4. 别的结果、别的说明不变。再问的规矩不变：`ok` 不再问；两周以内问的 `refused` 隔 7 天再问一次。

### 丙、老的重读一遍（`stats_halves.py` 加 `reread`，`stats_batch.py` 接上）

1. 补采走到半场这一步，先重读、再问新的。
2. 只重读「照老规矩、只因为一项对不上就 `refused`」的：说明的末尾正好是老程序写的那一句。别的原因、别的结果不动。
3. 原件照存的位置取，SHA-256 对上才用；取不到、对不上的不动那一行，记成「没读到」，下一趟再试。
4. 重读出来的结果换掉原来那一行；问过几次、什么时候采的、原件指纹和位置都不变。读过一次的不会再读。
5. 不发请求。

### 丁、存档和报告

1. 重读改过行，这一趟就要存，哪怕半场一场都没问。这时候不许把别的包记进 `packages.json`。
2. 补采报告加一格 `half_reread`：`ok`、`refused`、`unread` 各几场；没有要重读的，不写这一格。运行小结加一行。日报不加。

### 戊、文档

`docs/ARCHITECTURE.md` 的 T75-2 段落、`docs/DATA_SOURCES.md` 的「上下半场技术统计」一节跟着改，照附一。

## 不做

- 不改「两半相加要等于全场」这把尺子，也不改预期进球那个 0.02。不拿全场减一半去凑空着的那一半。
- `match_half_stats` 那张表和 `stats ingest-apif --endpoint statistics_half` 照旧：一项对不上，整场不收。
- 不多问接口；问哪些、先问哪些、什么时候停，都不变。
- 不进模型，不碰赔率；不动日报、`data/`、工作流文件。
- 上下半场那一页里的全场数，和库里存的那一份有时候不一样（见「以后要补」），这张不管。

## 怎么交

- 分支 `codex/T278-half-time-blank-one-item`；PR 标题 `【AI交接】T278: 上下半场对不上的只空那一项，老的拿原件重读`。一个 PR，从最新的主干开。随时可以开工，和 T228 最好同一个窗口接着做。
- 附一是参考改法，附二是测试，可以照搬，也可以写得更简单；验收照本单。
- 不动 `data/`、不动工作流文件、每天的预测不变：审完、核对窗口写了「可以合并」和「每天的预测没变」，DeepSeek 自己合。
- 碰不到出预测那一步，合并后不用另派确认班；看下一趟补采（验收丙）。
- 能整张退：存档的格式没变，老程序照样读得动新写的行。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附二的测试全过。老测试只改附二写明的两处（`tests/test_t75_2_halves.py`、`tests/test_t75_2_later_answers.py`：原来弄坏一项就该整场不要，现在要弄坏四项），别的一条不改。
2. 下面几样各有测试：只空那一队那一项，另一队、别的项一个数不变；三项照收、第四项整场不要；不传清单照旧抛错；重读只碰该碰的那几种行，指纹对不上的不动，问过几次和采到的时间不变，读过一次不再读；补采里先重读、只问下一场；半场没问、只重读，也存得下来，`packages.json` 不变；运行小结有那一行，没有重读就没有。
3. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、合并前（核对窗口，断网）

1. 拿最新存档里的 `state/half_statistics/` 和它的原件包走一遍重读（`trial-scripts/T278/real.py`，用法写在脚本头一行）。头一趟那份数据（提交 `8789c9e2`）：300 场 → 有数 290、照旧不用 10、没读到 0；别的行一个字不变；再读一遍什么都不变。换成更新的数据，写明是哪一份、各几场。
2. 最新那一批正式预测，改前改后逐字节一样。
3. 整套测试没过的 0。

### 丙、合并以后（Claude）

头一趟走到半场这一步的补采：小结那一行的数，和重读以前照老规矩 `refused` 的场数对得上；抽 20 场捡回来的，拿原件逐项对；这一趟问接口的次数没有因为重读变多。回执。

## 以后要补

- **两周以内问的页，过后数还会变**，现在 `ok` 的不再问。上下半场那一页里带着全场的数，和库里头一次存的那份比过（12-27 的库，两边都有的 740 场，1,480 队次）：踢完当天存的 344 队次，预期进球后来变了的有 276 队次，平均差 0.07 个球；存得满两周的 772 队次，变了 103，平均差 0.01。满两周再问一遍，一天多三十次上下（9 到 12 月有全场统计的比赛，一天平均三十场），上下半场和全场的数都能换成定下来的。它多问接口，换全场的数还会让每天的预测动一点（529 场量过，最多 0.37 个点，首选没有变的），所以另写一张、先问所有者。
- 怎么用进新模型：T263-4。空着的项照「没有」算，不当 0。

## 试做（Claude，断网、只读）

- 附一、附二对着主干 `70830dd6`，`git apply` 直接装得上，装完的树是 `c0e837ce975a285af754f74fbcbe47949b4769d7`；主干进了 #610 以后（`60d7e214`）也直接装得上。附一 SHA-256 `7c07af9cd2fa64f7fe1a011cabdfc7a5362c482d06a13776189a9e31890659e8`，附二 SHA-256 `5886af5f1252195817a9dc8b25afa270ed6e2058757ada771848a0adb7a7eaee`。
- 用到这四个程序文件的 82 份测试，1,505 条全过；`ruff` 两样都过。整套测试没跑，看 CI。
- 故意改坏 17 处（四项也收、三项就退、只空一半、写成 0、不写是哪一项、不核指纹、主客写反、只重读不存、别的包记成半场的……），处处有测试抓到。
- 真数据走一遍重读：300 场 0.2 秒，取了 7 个包；和我自己从原件数出来的「哪一场空哪几项」逐场一样。
- 脚本在试做脚本分支 `claude/trial-scripts-vu4wzz` 的 `trial-scripts/T278/`。

## 附一 参考改法

对着主干 `70830dd6`。

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 38bd779..fa60c72 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -848,11 +848,13 @@ T75 步骤 A 新增 `match_half_stats`（半场统计）。它不并入 `match_s
 每行 16 格，依次为接口的比赛、联赛、赛季、主队、客队五个整数，开球 UTC、结果、已问次数、采到 UTC、
 原件 SHA-256、原件位置、主队上半场、主队下半场、客队上半场、客队下半场、说明。
 `ok` 有数，四组各按 `sources/apif_stats.py` 的 `STAT_TYPES` 顺序存 19 项，缺项为 `null`，整数不带小数点。
-`none` 表示接口没给半场数据，`refused` 表示校验不符并附原因，`error` 表示请求失败或回答损坏。这三种结果的四组均为 `[]`。
+某队某一项两半相加不等于同一份回答的全场，只把这一队这一项的上下半场都记为 `null`，说明里写明是哪一队哪一项；别的项照存。
+`none` 表示接口没给半场数据，`refused` 表示这样的项超过 3 项，或者比赛身份、数值不对，说明附原因，`error` 表示请求失败或回答损坏。这三种结果的四组均为 `[]`。
 无法安全保留原件时，只有 `error` 可将哈希和位置同时记为 `null`。`packages.json` 按发布次序记录各原件包及其校验文件。
 半场请求与其他补采共用保存点，单采半场不重写技术行分片。模型和日报不读这些文件。
 
 补采从近到远问，余量到 2,500 次收工。首次在开球未满 14 天时得到 `none` 或 `refused`，隔 7 天再问一次。
+早先只因一项对不上就整场 `refused` 的旧行，补采先拿存下的原件重读一遍，不发请求，结果记进补采报告的 `half_reread`。
 `error` 每隔 7 天重试，合计最多三次。遇到无法解析的意外异常，单场记 `error` 和异常类型，继续问下一场。
 一趟内连着 20 场 `error` 就停问半场，已问的照存。补采报告记一条 `COLLECTION_FAILED`，`half_statistics.stop_reason` 为 `consecutive_errors`。其他结果会中断连续计数。
 同赛事同季满 14 天才问或已复问的样本至少 10 场且全为 `none`、全季没有 `ok`，
diff --git a/docs/DATA_SOURCES.md b/docs/DATA_SOURCES.md
index 296c764..a7509c1 100644
--- a/docs/DATA_SOURCES.md
+++ b/docs/DATA_SOURCES.md
@@ -1252,7 +1252,7 @@ Actions 按赛事×季×端点汇总抽样数、有效响应数、有效率、
 日报后的补采在本季、球队资料和往年任务之后，向 `fixtures/statistics?fixture=<编号>&half=true` 每场问一次。
 范围为当班选中的技术赛事，从 2024 赛季起，只问已完赛的比赛。按接口比赛编号取最后一次采到的全场统计，只看这一份，所有行都须为 90 分钟口径且至少一项有数。
 不含加时、点球、口径未知及登记为 `history_only` 的赛事（T197-2 两批国内联赛）。沿用补采限速和停止条件，半场这一步给其他任务留 2,500 次。
-同份回答内校验两半与全场，按开球 UTC 月份存入 `state/half_statistics/`，复问和停问规则见《架构》的 T75-2 段落。
+同份回答内校验两半与全场，对不上的只空那一队那一项，一场超过 3 项才整场不用；按开球 UTC 月份存入 `state/half_statistics/`，复问和停问规则见《架构》的 T75-2 段落。
 
 #### 审查者回填：半场统计覆盖范围（T75 第一段，2026-11-18，所有者批准上限 250 次，另批准补测 2023 赛季 40 次）
 
diff --git a/src/zucai/cloud_stats.py b/src/zucai/cloud_stats.py
index efcc91f..dc91727 100644
--- a/src/zucai/cloud_stats.py
+++ b/src/zucai/cloud_stats.py
@@ -93,6 +93,12 @@ def write_summary(report):
                     f"上下半场统计：这一趟问 {halves['requests']} 场，有数 {halves['ok']}，"
                     f"还剩 {halves['remaining']} 场。\n\n"
                 )
+            if again := report.get("half_reread"):
+                output.write(
+                    f"上下半场统计拿原件重读：有数 {again.get('ok', 0)} 场，"
+                    f"照旧不用 {again.get('refused', 0)} 场，"
+                    f"没读到 {again.get('unread', 0)} 场。\n\n"
+                )
         if (periods := report.get("period_relabel")) and not report.get("archive_failed"):
             by_status = periods["updated_by_status"]
             output.write(
diff --git a/src/zucai/sources/apif_stats.py b/src/zucai/sources/apif_stats.py
index 8cd4576..f425531 100644
--- a/src/zucai/sources/apif_stats.py
+++ b/src/zucai/sources/apif_stats.py
@@ -191,11 +191,13 @@ def _statistics(rows, identity, field="statistics"):
     return result
 
 
-def parse_half_statistics(raw, *, fixture, captured_utc):
+def parse_half_statistics(raw, *, fixture, captured_utc, mismatched=None):
     """First/second-half rows of a `half=true` response; [] when the provider has none.
 
     The full-time group in the same response is only the check: integer counts and xG
     must add up to it, otherwise the whole response is refused. Nulls stay null.
+    A caller that hands in a list keeps the response: an item whose halves do not add
+    up is named there and loses both halves, on that side only.
     """
     identity = fixture_identity(fixture)
     instant(captured_utc)
@@ -225,7 +227,11 @@ def parse_half_statistics(raw, *, fixture, captured_utc):
         if (whole["unit"] == "count" and difference != 0) or (
             key[1] == "expected_goals" and difference > XG_HALF_TOLERANCE + 1e-9
         ):
-            raise ValueError(f"{key[0]}:{key[1]} 上下半场相加不等于全场")
+            if mismatched is None:
+                raise ValueError(f"{key[0]}:{key[1]} 上下半场相加不等于全场")
+            mismatched.append(":".join(key))
+            for row in (first, second):
+                row.update(value=None, missing_reason="halves_do_not_add_up")
     result = []
     for half, _ in HALVES:
         for row in halves[half].values():
diff --git a/src/zucai/stats_batch.py b/src/zucai/stats_batch.py
index 0b89343..924ee46 100644
--- a/src/zucai/stats_batch.py
+++ b/src/zucai/stats_batch.py
@@ -1184,6 +1184,9 @@ def collect_batch(
             nonlocal stopped, half_store
             try:
                 half_store = stats_halves.HalfStore(staged.parent / stats_halves.DIRECTORY)
+                with fixture_originals(half_store.packages, release) as read_original:
+                    if counts := stats_halves.reread(half_store, read_original):
+                        report["half_reread"] = counts
                 through = frozen.get("snapshot", {}).get("max_ids", {}).get("match_stats") or 0
                 fixtures = stats_halves.eligible_fixtures(
                     staged, selection, now, through_id=through
@@ -1484,9 +1487,10 @@ def collect_batch(
                     )
                     if raw is not None:
                         raw_archives.append(raw)
-                if half_requests and half_store is not None:
+                if half_store is not None and (half_requests or half_store.changed):
+                    package = raw_archives[0] if half_requests and raw_archives else None
                     try:
-                        half_store.write(raw_archives[0] if raw_archives else None, install_halves)
+                        half_store.write(package, install_halves)
                     except Exception as exc:
                         half_issue(exc)
                 if match_or_fd or restored_scoped_snapshot or previous is None:
diff --git a/src/zucai/stats_halves.py b/src/zucai/stats_halves.py
index b0c09a0..f1c5682 100644
--- a/src/zucai/stats_halves.py
+++ b/src/zucai/stats_halves.py
@@ -1,5 +1,6 @@
 """Post-digest half statistics. One latest observation per API-Football fixture."""
 
+import hashlib
 import json
 import math
 import re
@@ -36,6 +37,10 @@ DIRECTORY = "state/half_statistics"
 MATURE = timedelta(days=14)
 RETRY = timedelta(days=7)
 OUTCOMES = ("ok", "none", "refused", "error")
+# A page with more items than this that do not add up mixes two states of the match.
+MAX_MISMATCHED = 3
+# How rows were refused while a single such item cost the whole match.
+OLD_REFUSAL = " 上下半场相加不等于全场"
 SIDES = (("home", "1h"), ("home", "2h"), ("away", "1h"), ("away", "2h"))
 
 
@@ -213,12 +218,18 @@ def _parse(raw, fixture, captured):
         isinstance(field, list) for field in fields
     ):
         return "error", empty, "半场统计不完整"
+    mismatched = []
     try:
-        parsed = parse_half_statistics(document, fixture=fixture, captured_utc=captured)
+        parsed = parse_half_statistics(
+            document, fixture=fixture, captured_utc=captured, mismatched=mismatched
+        )
     except ValueError as exc:
         return "refused", empty, str(exc)
     except (KeyError, TypeError, AttributeError, OverflowError):
         return "error", empty, "半场统计结构不完整"
+    names = "、".join(mismatched)
+    if len(mismatched) > MAX_MISMATCHED:
+        return "refused", empty, f"上下半场相加不等于全场的有 {len(mismatched)} 项：{names}"
     if not any(row["value"] is not None for row in parsed):
         return "none", empty, ""
     values = {(r["side"], r["period_basis"], r["stat_key"]): r["value"] for r in parsed}
@@ -226,7 +237,28 @@ def _parse(raw, fixture, captured):
         [_number(values.get((side, half, key))) for key, _ in STAT_TYPES.values()]
         for side, half in SIDES
     ]
-    return "ok", vectors, ""
+    return "ok", vectors, f"上下半场相加不等于全场，空着：{names}" if names else ""
+
+
+def reread(store, read):
+    """Judge pages the old rule refused once more, from their stored originals. Asks nothing."""
+    counts = Counter()
+    for row in list(store.rows.values()):
+        if row.outcome != "refused" or not row.reason.endswith(OLD_REFUSAL):
+            continue
+        original = read(row.location)
+        if original is None or hashlib.sha256(original[0]).hexdigest() != row.sha256:
+            counts["unread"] += 1
+            continue
+        fixture = {
+            "fixture": {"id": row.fixture, "date": row.kickoff, "status": {"short": "FT"}},
+            "league": {"id": row.league, "season": row.season},
+            "teams": {"home": {"id": row.home}, "away": {"id": row.away}},
+        }
+        known = (fixture, row.attempts, row.captured, row.sha256, row.location)
+        store.record(new := observation(*known, raw=original[0]))
+        counts[new.outcome] += 1
+    return dict(counts)
 
 
 def observation(fixture, attempts, captured, sha256, location, *, raw=None, error=""):
````

## 附二 测试

新文件 `tests/test_t278_half_items.py`，加两份老测试各一处。

````diff
diff --git a/tests/test_t278_half_items.py b/tests/test_t278_half_items.py
new file mode 100644
index 0000000..c9ec6b8
--- /dev/null
+++ b/tests/test_t278_half_items.py
@@ -0,0 +1,173 @@
+"""T278: an item whose halves do not add up is left blank. The rest of the page is kept."""
+
+import hashlib
+import json
+from datetime import timedelta
+
+import pytest
+import responses
+
+from test_stats_batch import NOW, register
+from test_stats_batch import batch as batch
+from test_t75_2_halves import sample
+from test_t75_2_tail import URL, answer, quota, tail
+from test_t75_2_tail import full as full
+from test_t75_half_statistics import CAPTURED, raw, set_stat
+from test_t167_tail_collection import _fixture
+from zucai.cloud_feeds import archive_info, export_feeds
+from zucai.cloud_stats import write_summary
+from zucai.sources.apif_stats import STAT_TYPES, instant
+from zucai.stats_halves import (
+    DIRECTORY,
+    MATURE,
+    OLD_REFUSAL,
+    RETRY,
+    HalfStore,
+    read_halves,
+    reread,
+)
+
+ITEMS = [key for key, _ in STAT_TYPES.values()]
+LABELS = "Total Shots", "Offsides", "Goalkeeper Saves", "Corner Kicks"
+
+
+def _off(document, labels, team=0):
+    """Give the first half of these items a number that cannot add up."""
+    for label in labels:
+        set_stat(document, "statistics_1h", label, 99, team)
+    return document
+
+
+def _doubted(items, off):
+    """The same page, with these places of one side's two halves left blank."""
+    return [None if ITEMS[place] in off else value for place, value in enumerate(items)]
+
+
+def test_only_the_item_that_does_not_add_up_is_left_blank():
+    plain = sample()
+    row = sample(document=_off(json.loads(raw("epl2026")), ["Total Shots"], team=1))
+    assert row.outcome == "ok"
+    assert row.reason == "上下半场相加不等于全场，空着：away:shots"
+    assert row.home_first == plain.home_first and row.home_second == plain.home_second
+    assert None not in (plain.away_first[2], plain.away_second[2]) and ITEMS[2] == "shots"
+    assert row.away_first == _doubted(plain.away_first, {"shots"})
+    assert row.away_second == _doubted(plain.away_second, {"shots"})
+    row.validate()
+    assert plain.outcome == "ok" and plain.reason == ""
+
+
+def test_three_items_may_go_and_a_fourth_refuses_the_page():
+    document = _off(json.loads(raw("epl2026")), LABELS[:2])
+    row = sample(document=_off(document, LABELS[2:3], team=1))
+    assert row.outcome == "ok"
+    assert row.reason.endswith("空着：home:shots、home:offsides、away:saves")
+    row = sample(document=_off(document, LABELS[3:], team=1))
+    assert row.outcome == "refused" and row[11:15] == ([], [], [], [])
+    assert row.reason == (
+        "上下半场相加不等于全场的有 4 项：home:shots、home:offsides、away:corners、away:saves"
+    )
+    assert not row.reason.endswith(OLD_REFUSAL)
+
+
+def _old(row, **changes):
+    """The row as it was kept while one such item cost the whole match."""
+    blank = dict(home_first=[], home_second=[], away_first=[], away_second=[])
+    reason = "away:shots" + OLD_REFUSAL
+    return row._replace(outcome="refused", reason=reason, **blank, **changes)
+
+
+def test_old_refusals_are_judged_again_from_their_originals(tmp_path):
+    late = (instant(CAPTURED) - MATURE).isoformat()
+    early = (instant(CAPTURED) - timedelta(days=3)).isoformat()
+    one = json.dumps(_off(json.loads(raw("epl2026")), LABELS[:1], team=1)).encode()
+    four = json.dumps(_off(json.loads(raw("epl2026")), LABELS)).encode()
+    pages, store = {}, HalfStore(tmp_path)
+
+    def keep(number, page, **changes):
+        document = json.loads(page)
+        document["parameters"]["fixture"] = str(number)
+        body = json.dumps(document).encode()
+        place = f"page-{number}"
+        pages[place] = body, {}
+        known = dict(fixture=number, location=place, sha256=hashlib.sha256(body).hexdigest())
+        store.record(row := _old(sample(), **known, kickoff=late)._replace(**changes))
+        return row
+
+    keep(1, one)
+    keep(2, four)
+    keep(3, one, kickoff=early)
+    keep(4, four, kickoff=early, attempts=2)
+    keep(9, four, kickoff=early)
+    other = keep(5, one, reason="半场统计只覆盖部分球队或部分时段")
+    gone, changed = keep(6, one), keep(7, one, sha256="0" * 64)
+    del pages["page-6"]
+    fine = sample()._replace(fixture=8)
+    store.record(fine)
+
+    assert reread(store, pages.get) == dict(ok=2, refused=3, unread=2)
+    assert store.rows[1].outcome == store.rows[3].outcome == "ok"
+    assert store.rows[1].reason == "上下半场相加不等于全场，空着：away:shots"
+    assert store.rows[1][:6] == _old(sample(), fixture=1, kickoff=late)[:6]
+    for number, attempts in ((2, 1), (4, 2), (9, 1)):
+        row = store.rows[number]
+        assert (row.outcome, row.attempts, row.captured) == ("refused", attempts, fine.captured)
+        assert "有 4 项" in row.reason
+    # Only a page that was asked early, and once, is asked again.
+    later = instant(CAPTURED) + RETRY
+    assert [n for n, row in sorted(store.rows.items()) if row.due(later)] == [9]
+    assert [store.rows[n] for n in (5, 6, 7, 8)] == [other, gone, changed, fine]
+    # Judged once. Only the pages that could not be read are tried again.
+    assert reread(store, pages.get) == dict(unread=2)
+
+
+@pytest.fixture
+def refused(full):
+    """Match 103 as the first tail left it: one item off, the whole page refused."""
+    db, archive, _, _ = full
+    with responses.RequestsMock() as http:
+        http.get(URL.format(103), json=_off(answer(103), ["Total Shots"], team=1))
+        assert tail(full, "first", limit=1)["requests"] == 1
+    path = db.parent / DIRECTORY / "2024-10.jsonl"
+    row = read_halves(path.parent)[103]
+    path.write_text(json.dumps(_old(row), ensure_ascii=False) + "\n")
+    export_feeds(db, archive, NOW.date(), "test")
+    return row
+
+
+def test_a_tail_rereads_the_original_and_asks_only_the_next_match(
+    full, refused, tmp_path, monkeypatch
+):
+    db, archive, _, _ = full
+    with responses.RequestsMock() as http:
+        http.get(URL.format(102), json=answer(102))
+        report = tail(full, "second")
+        assert [call.request.url for call in http.calls] == [URL.format(102)]
+    assert report["status"] == "complete" and report["half_reread"] == dict(ok=1)
+    assert report["half_statistics"]["ok"] == report["half_statistics"]["requests"] == 1
+    assert archive_info(archive)["collection"]["stats_tail"]["half_reread"] == dict(ok=1)
+    rows = read_halves(archive / DIRECTORY)
+    assert rows[103] == refused and rows[102].outcome == "ok"
+    assert (archive / DIRECTORY / "2024-10.jsonl").read_bytes() == (
+        db.parent / DIRECTORY / "2024-10.jsonl"
+    ).read_bytes()
+    path = tmp_path / "summary.md"
+    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
+    write_summary(report)
+    assert "拿原件重读：有数 1 场，照旧不用 0 场，没读到 0 场" in path.read_text()
+    with responses.RequestsMock() as http:
+        assert "half_reread" not in tail(full, "third") and not http.calls
+
+
+def test_a_reread_is_saved_without_a_half_time_request(full, refused):
+    db, archive, _, _ = full
+    _fixture(db, 104, 2026)
+    export_feeds(db, archive, NOW.date(), "newer")
+    quota(db, 2501)
+    packages = HalfStore(archive / DIRECTORY).packages
+    with responses.RequestsMock() as http:
+        register(http, 104)
+        report = tail(full, "other-work", people=False, seasons="2024-2026")
+        assert report["requests"] == len(http.calls) == 1
+    assert report["tail_stop"] == "halves_reserve" and report["half_reread"] == dict(ok=1)
+    store = HalfStore(archive / DIRECTORY)
+    assert store.rows == {103: refused} and store.packages == packages
diff --git a/tests/test_t75_2_halves.py b/tests/test_t75_2_halves.py
index b7035e7..3aff425 100644
--- a/tests/test_t75_2_halves.py
+++ b/tests/test_t75_2_halves.py
@@ -115,7 +115,9 @@ def test_reject_columns_or_filename(tmp_path, name, trim):
 
 def test_refused_sum_and_broken_envelope():
     doc = json.loads(raw("epl2026"))
-    set_stat(doc, "statistics_1h", "Total Shots", 999)
+    # One item is only left blank (T278). A page with four of them is not used.
+    for label in ("Total Shots", "Offsides", "Goalkeeper Saves", "Corner Kicks"):
+        set_stat(doc, "statistics_1h", label, 999)
     row = sample(document=doc)
     assert row.outcome == "refused" and "上下半场相加不等于全场" in row.reason
     assert row[11:15] == ([], [], [], [])
diff --git a/tests/test_t75_2_later_answers.py b/tests/test_t75_2_later_answers.py
index 84c85e6..a1048b8 100644
--- a/tests/test_t75_2_later_answers.py
+++ b/tests/test_t75_2_later_answers.py
@@ -152,7 +152,8 @@ def test_non_error_breaks_the_streak(full, monkeypatch, outcome):
     if outcome == "none":
         middle.update(results=0, response=[])
     elif outcome == "refused":
-        set_stat(middle, "statistics_1h", "Total Shots", 999)
+        for label in ("Total Shots", "Offsides", "Goalkeeper Saves", "Corner Kicks"):
+            set_stat(middle, "statistics_1h", label, 999)
     with responses.RequestsMock() as http:
         for key in range(10000, 10039):
             if key != 10019:
````
