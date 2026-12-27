# T251 搬运工：GitHub 的附件总数没跟上时，别整趟停下

## 来源

- 小毛病清单 C120。2026-12-27 15:47（北京时间）那一次搬家（第 25 次，运行 `52077115429`）头一回变红，一个附件都没搬。
- 原因是审查窗口当天查到、量了两回的；Claude 对过那一次的日志和程序，自己又量了一回（见「现状」第 4 条）。改法是 Claude 写的，审查窗口补了一个小口子、试过（见附一）。
- 新模型上线前修好：原件没搬进长期库，到期就没了，以后没法回头查。

## 大白话

- 搬运工每次开工先清点：GitHub 说一共有几个附件，它就一页一页列出来数，两个数一样才搬。对不上就重数，三遍都对不上，这一趟就停。
- 毛病在 GitHub 那个「一共有几个」。附件到期，清单里马上就没了，可总数要晚十几分钟才减下来。搬运工正好在这十几分钟里开工，三遍都对不上，就红一次。
- 东西没丢，下一次自己会好。可 12-30 到 01-02 每天有 186 到 330 个附件到期，会常碰上；红多了，真出事的那一次就容易看漏。
- 改法：总数比列出来的多、又只多一点点的时候，看两遍列出来的是不是一模一样。一模一样，就照列出来的搬，在日志里写一句。别的对不上，照旧停。

## 怎么交

- 分支 `codex/T251-artifact-total-lag`，从最新的主干开；一个 PR，标题 `【AI交接】T251: GitHub 的附件总数没跟上时，搬运工照两遍一样的清单搬`。
- 不动工作流文件，DeepSeek 能合。合并后不用派确认运行：搬运工每次补采跑完自己起，用的就是当时的主干。
- 可以整个退，退了就是回到偶尔红一次的老样子。

## 写单时查过的三样

1. **会不会和别的单子改到同一个文件**：本单改 `src/zucai/artifact_github.py`、`tests/test_artifact_originals.py`、`docs/ARCHITECTURE.md` 一句。前两个，开着的 PR 和没开工的单子都不改（12-27 晚查的）；`docs/ARCHITECTURE.md` 有几个 PR 也改，各改各的一节。
2. **数法**：「几个附件」一律是 `actions/artifacts` 接口给的，测试分片（`ci-test-shard-*`）也算在里面，和程序自己数的一样。
3. **拿不拿得到数据**：公开仓库的附件清单谁都能读；测试只用离线的假 GitHub，不联网。

本单不碰库、不碰采集、不碰预测，体检命令不用跑。

## 现状（主干 `e44777c7`）

1. `src/zucai/artifact_github.py` 第 198–220 行 `_artifact_listing`：一页一页列，记下第一页报的总数；翻页中间总数变了、编号重了，或者列完个数和总数不一样，都当没数成。哪一页不满 100 个，就算列完了（第 218 行）：老程序这么写没事，因为后面还要和总数对。
2. 第 222–228 行 `artifacts`：没数成就重来，三遍都不成，报「Actions 附件列表连续三次不一致，不能封存日期」。这一趟就到这里，一个都不搬。
3. 第 25 次的日志：07:47:53、07:48:01、07:48:09（UTC）三遍都是「分页不一致」，然后「原件搬家完成 0 个附件」，退出码 1。前面 24 次都是绿的。
4. GitHub 的总数晚多久（都是只读清点）：

   | 谁量的 | 什么时候 | 到期几个 | 总数多几个 | 多久才对上 |
   | --- | --- | --- | --- | --- |
   | 审查窗口 | 12-27 15:49 起 | 没记 | 1 个（3,432 对 3,431） | 14 分钟左右 |
   | 审查窗口 | 12-27 17:07 起 | 6 个 | 1 到 4 个 | 17 分钟左右 |
   | Claude | 12-27 18:38 到 19:18 | 两批：5 个、6 个 | 2 到 6 个 | 两批各约 13 分钟、11 分钟（从头一次对不上算起） |

   Claude 那 40 分钟里一分钟数一遍，40 遍有 24 遍总数比列出来的多：不是偶尔碰上，到期多的时候一半以上的时间都对不上。总数不是到期一个减一个，是过十来分钟一起补上。两位都没见过没到期的附件从清单里少掉。
   重号见过两回（19:16、19:17）：翻页翻到一半有新附件传上来，后面的往后挤一格，同一个列了两遍，总数也在这一遍中间加了 1。程序照旧当没数成、重数，这一条不改。
5. 往后几天到期几个（Claude 12-27 18:36 照清单里写的到期时间数的，北京时间换算前的 UTC 日子）：12-28 有 96 个，12-29 有 98 个，12-30 有 186 个，12-31 有 318 个，01-01 有 330 个，01-02 有 228 个。绝大多数是测试分片（留 7 天，`.github/workflows/ci.yml` 第 72 行）。任意 30 分钟里最多到期 48 个。
6. 清单是从新到旧排的（同一份清单里编号从大到小，Claude 验过）。哪一页真的没给全，缺的是最老的那一头；那些天早就封好了。
7. 同类查过：别处还有三个地方读 GitHub 的总数，读的都是运行，不是附件，没有到期这回事，不改。
   - `watchdog.py` 第 157 行：每天几次的保险检查，176 次一次没红过。
   - `stats_tail.py` 第 127 行：只拿总数来决定翻不翻下一页。
   - `digest_watchdog.py` 第 76 行：对不上时，日报那一行写「未能读取」，不停。

## 范围

1. 一遍列完，总数比列出来的**多**、多的不到 100 个（不到一页）：先记下这一遍列出来的编号，重列一遍。
2. 有两遍列出来的编号一模一样，就照列出来的往下搬，日志写一行警告：总数多几个、两遍一样。
3. 翻到一页空的（或者已经列够总数）才算列完；一页不满 100 个，接着往下翻。不然中间哪一页少给一行，两遍又都这样，更老的几页就整个没翻，还不报错（审查窗口造了一例，真的会这样；实际还没碰上过）。总数没跟上的时候，为这个多问一次。
4. 别的照旧：翻页中间总数变了、编号重了、总数比列出来的**少**、多出 100 个以上，都当没数成；最多还是三遍（12-28 加：第 2、3 遍开列以前各等 30 秒，见补正一），三遍不成还是报错、一个都不搬。
5. `docs/ARCHITECTURE.md` 第 1045 行「附件分页总数变化、缺项或编号重复时从第一页重列，最多列三遍」后面补一句，把上面三条讲清。

参考改法是附一，参考测试是附二；不是必须照抄，做到上面五条就行。

## 不做

- 不改搬哪些、怎么打包、哪天封存、留给每天那条链多少次数。
- 不靠干等：等总数对上要十几分钟，到期多的那几天一批接一批，等不完（补正一那 30 秒等的不是这个）。
- 不改测试分片留几天（那要改工作流文件）。

## 会跟着变的一样（先说明，不算出岔子）

`tests/test_artifact_originals.py` 第 508 行 `test_incomplete_actions_listing_never_seals_a_day` 现在写的是「总数 2、列出 1，三遍都这样，就不搬」。本单以后这正是要放行的那一种，这个测试要换掉：换成附二里的三种（总数比列出来的少；少了整整一页；三遍列出来的各不一样），这三种照旧不搬。放宽的只有一种：总数多出不到 100 个、两遍列出来的一模一样。

## 验收标准

**甲、交审时（Codex 贴在 PR 上）**

1. 附二的六种情形都有测试：放行的一种（两遍一样）、不放行的三种；「头一遍漏了一行、后面两遍补回来」，漏的那一行要在封好的那一天里；「中间一页少给一行」，后面几页的照样要翻到。
2. 把附二的测试放到没改过的主干上跑一遍，贴结果：应当只有 3 条不过、72 条过。不过的是 `test_expired_artifacts_still_in_the_total_do_not_stop_the_sweep`、`test_short_page_in_the_middle_does_not_hide_the_older_pages`、`test_row_skipped_while_paging_is_not_lost`。
3. 老测试除了上面换掉的那一条，一条不改、全过。

**乙、合并前（核对窗口）**

1. PR 头上跑 `tests/test_artifact_originals.py`，全过。
2. 拿真的附件清单只读走一遍新的 `artifacts()`：列出来的编号和直接问 GitHub 的一样。碰巧遇上总数没跟上最好，没遇上照实写。

**丙、合并后（Claude）**

1. 从合并后的下一次搬家看到 2027-01-02 那天最后一次，每一次都不因为「分页不一致」变红。合并得晚、看不满 10 次的，往后看满 10 次。三遍列出来的真的各不一样，才照旧红，这一种不算没修好（审查窗口照到期时刻推过：到期最多的 01-01，每次千分之 4 到 9），回执里写明是哪一次。
2. 日志里出现新警告的那几次，把当次封好的那几天一班一班去问（`actions/runs/<编号>/artifacts`），附件一个不少都在 `index.json` 里（测试分片除外）。一次都没碰上，回执里照实写「没碰上」。

## 以后要补

没有。留一个说清楚的小口子：GitHub 要是真把某个还在的附件藏起来、两遍都不给，这一天就会少封一个。它以后冒出来的时候，`src/zucai/artifact_originals.py` 第 291 行照旧报错变红。附件留 90 天，时间够；可现在没有往已经封好的那一天里补一个的办法（那一行只报错、「禁止覆盖」），真碰上要另写。

## 和别的单子的关系

- 和谁都不撞，什么时候做都行；排在急修 T246 后面。
- T217（原件搬家）补正一第 4 条写的是「列附件清单的时候，有人新传了附件，或者有附件到期，不马上报错：重列两三遍还对不上再报」。本单是把「有附件到期」这一种补全，那一条的意思没变。

## 补正一（2026-12-28，Claude）：第 2、3 遍开列以前各等 30 秒

1. **为什么**。核对窗口拿真清单走新程序（[它的结论](https://github.com/qw5563680/FOOTBALL/pull/560#issuecomment-8129121750)）：总数没跟上的那十来分钟，4 回都照常列出来。剩一个几秒钟的小口子：十几分钟以后总数开始往下减，一秒减一个，这几秒里每一页报的总数都不一样，这一遍不算。三遍挨着列、中间不等，六七秒就用完；它量的 6 回里有 1 回三遍都赶上，还是报了错。
2. **改什么**。`artifacts()` 第 2、3 遍开列以前各等 30 秒，第 1 遍不等。到期最多的那半个钟头有 48 个，大约要减一分钟，等两回够了。别的一样不动。
3. **测试**。整个测试文件都不真等；加一条「总数正往下减，等一回就对上」。`docs/ARCHITECTURE.md` 那一句写上「等 30 秒」。
4. 给 Codex 的原话和参考补丁在 [#560 的评论](https://github.com/qw5563680/FOOTBALL/pull/560#issuecomment-8129396711)。附一、附二是没有这 30 秒的老样子，以本条为准。
5. **日子**：新的头 12-29 晚上还没审完，就照老的头 `31d2cbf6` 先合，不耽误 12-30 起那几天。

## 附一：参考改法（Claude 写的，审查窗口补了「翻到空页才算完」；离线试过）

33 行、1,733 字节，SHA-256 `af365d257723cf07c75626cd9fb0372e68f6378d3927663e9c4c243c3c7a9294`。底子是主干 `e44777c7` 的 `src/zucai/artifact_github.py`。

```diff
--- a/src/zucai/artifact_github.py
+++ b/src/zucai/artifact_github.py
@@ -215,15 +215,25 @@ class OriginalsStore(ReleaseStore):
                 if key in rows:
                     return None
                 rows[key] = row
-            if len(batch) < 100 or len(rows) >= expected:
-                return rows.values() if len(rows) == expected else None
+            # The total can be too high, so a short page alone does not prove the end.
+            if not batch or len(rows) >= expected:
+                surplus = expected - len(rows)
+                return (rows, surplus) if 0 <= surplus < 100 else None
             page += 1
 
     def artifacts(self):
+        # Expired artifacts leave the pages at once, but GitHub's total can lag by
+        # about 20 minutes. Trust a short listing only if a second pass repeats it.
+        previous = None
         for attempt in range(3):
-            rows = self._artifact_listing()
-            if rows is not None:
-                return [r for r in rows if not r["name"].startswith("ci-test-shard-")]
+            listing = self._artifact_listing()
+            if listing is not None:
+                rows, surplus = listing
+                if not surplus or rows.keys() == previous:
+                    if surplus:
+                        LOG.warning("附件总数比列出来的多 %d 个，两遍列出来的一样，照搬", surplus)
+                    return [r for r in rows.values() if not r["name"].startswith("ci-test-shard-")]
+                previous = rows.keys()
             LOG.warning("第 %d 次清点 Actions 附件时分页不一致", attempt + 1)
         raise ValueError("Actions 附件列表连续三次不一致，不能封存日期")
 
```

## 附二：参考测试（同上）

72 行、2,966 字节，SHA-256 `e278a87ae4d4e009832e1902423e72d319020e45ef8a81cbc33a2dfcfe4c973a`。底子是主干 `e44777c7` 的 `tests/test_artifact_originals.py`。

```diff
--- a/tests/test_artifact_originals.py
+++ b/tests/test_artifact_originals.py
@@ -505,20 +505,62 @@ def test_cli_bad_public_copy_exits_red(monkeypatch):
     assert service.uploads == [MONDAY, SUMS]
 
 
-def test_incomplete_actions_listing_never_seals_a_day():
-    service = Service(artifact(1))
-    original = service.request
+def relist(service, *passes):
+    """Serve one (total, visible ids) pair per listing pass."""
+    original, left, current = service.request, list(passes), []
 
-    def truncated(method, url, **kwargs):
+    def request(method, url, **kwargs):
         response = original(method, url, **kwargs)
         if url.endswith("/actions/artifacts"):
-            response._content = json.dumps(dict(response.json(), total_count=2)).encode()
+            if kwargs["params"]["page"] == 1:
+                current[:] = left.pop(0)
+            total, ids = current
+            rows = [a for a in response.json()["artifacts"] if a["id"] in ids]
+            response._content = json.dumps(dict(total_count=total, artifacts=rows)).encode()
         return response
 
-    service.request = truncated
+    service.request = request
+    return left
+
+
+@pytest.mark.parametrize(
+    "passes",
+    [
+        [(0, {1, 2, 3})] * 3,  # fewer than listed
+        [(103, {1, 2, 3})] * 3,  # at least one page is missing
+        [(3, {2, 3}), (3, {1, 3}), (3, {1, 2})],  # no two passes agree
+    ],
+)
+def test_incomplete_actions_listing_never_seals_a_day(passes):
+    service = Service(artifact(1), artifact(2), artifact(3))
+    left = relist(service, *passes)
     report = service.sweep()
     assert report.errors and not service.downloads and not service.uploads
-    assert service.calls.count("/repos/offline/football/actions/artifacts") == 3
+    assert not left
+
+
+def test_expired_artifacts_still_in_the_total_do_not_stop_the_sweep(caplog):
+    service = Service(artifact(1), artifact(2))
+    left = relist(service, (5, {1, 2}), (4, {1, 2}))
+    report = service.sweep()
+    assert not report.errors and report.moved == 2 and not left
+    assert [a["id"] for a in service.index()["artifacts"]] == [1, 2]
+    assert "附件总数比列出来的多 2 个" in caplog.text
+
+
+def test_short_page_in_the_middle_does_not_hide_the_older_pages():
+    shards = [dict(artifact(1000 - n), name=f"ci-test-shard-{n}") for n in range(105)]
+    service = Service(*shards, artifact(1))
+    left = relist(service, *[(106, {a["id"] for a in service.rows} - {1000})] * 2)
+    assert service.sweep().moved == 1 and not left
+    assert [a["id"] for a in service.index()["artifacts"]] == [1]
+
+
+def test_row_skipped_while_paging_is_not_lost():
+    service = Service(artifact(1), artifact(2))
+    left = relist(service, (3, {1}), (3, {1, 2}), (3, {1, 2}))
+    assert service.sweep().moved == 2 and not left
+    assert [a["id"] for a in service.index()["artifacts"]] == [1, 2]
 
 
 @pytest.mark.parametrize("status", github.ACTIVE)
```

试过的结果（审查窗口，断网，只跑这一个测试文件）：装上附一、附二 75 条全过；故意改坏 10 处，每处都有测试抓到。新的 `artifacts()` 在真的附件清单上只读走过一遍，总数 3,444、列出 3,444，照常认了；「总数没跟上」那一种，真清单上还没碰着试。整套测试：审查窗口在「主干 `c4d8997a`＋T246 那处修法」的私人副本上，把附一、附二和另一份不相干的改法一起装上跑过，9,289 过、0 不过、1 跳过；交审时 Codex 照旧自己跑。
