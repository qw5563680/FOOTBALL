# T228 断一次线不算完：补采、查排队、发日报，断了再问

## 来源

- T227「不做」第 6 条：「发日报、看门狗、补采查排队三处本单不动。要不要一起修由所有者定；定了另出一张小单（T228）」。
- 任务表 #228 小毛病清单 C35（采集里只发一次、不重试的地方）、C46（补采断一次线，整趟就停），都标着「上线前修」。
- 所有者 12-24 03:12 说同一类毛病（那一次说的是 #509）：「GitHub 偶尔出一下错，程序不重试，整趟停下变红。请改成读的时候隔几秒再试两三次。」
- 改法和测试是审查窗口 12-27 写好、试过的（附一、附二，给 Codex 当参考）。写着「审查窗口」的数是它的；写着「Claude」的是我自己对过的。
- **开工要等所有者说「做 T228」。**

## 大白话

网络偶尔断一下很平常，隔几秒再问一次就好。程序里有三处只问一次，断一下就当成失败：

1. **夜里补数据**：20 场一批去问，断一次，整趟就停了，剩下的时间白等。真出过两回。
2. **补数据前后看「有没有别的班在排队」**：断一次，就当成问不出来，这一趟不补，或者补到一半收工。没出过。
3. **发日报**：断一次，日报没贴上去，要等下一班。出过一回。

改成：断了等几秒再问，最多两三遍。会改东西的请求小心办：派运行的只发一次（没回音不等于没派成，重发会多派一班）；发日报的，每次重来先看一眼上一次是不是其实贴上了。

## 怎么交

- 做的人：Codex。分支 `codex/T228-ask-again-when-dropped`，一个 PR，标题 `【AI交接】T228: 断一次线不算完，补采、查排队、发日报断了再问`。
- **排在 T243 后面开工**：两张都改 `src/zucai/sources/api_football.py` 里「网络请求失败」那一句（T243 在它后面加 `finally`，本单换掉它抛的错），从 T243 合并以后的主干开分支。
- 审查：DeepSeek，不改工作流文件，它能合并。合并前核对：核对窗口。
- 要改的文件：`src/zucai/stats_batch.py`、`src/zucai/sources/api_football.py`、`src/zucai/watchdog.py`、`src/zucai/digest_notify.py`、`docs/ARCHITECTURE.md` 三句；新测试 `tests/test_t228_single_requests.py`，旧测试改两条（见范围第 5 条）。
- 合并后派一班整条链确认（`operation=daily`）：发日报在那条链上，补采和查排队在它后面那一趟里。
- 不改存下来的任何东西，**能整个退回**。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会和别的单子改到同一个文件**（Claude 12-27 查的）：
   - `stats_batch.py`：T210-4 补充二、T248、T254 也改，都不在第 967–976 行这一段。
   - `api_football.py`：#542 只加一行，不在这里；T243 撞这一句，所以排在它后面。
   - `watchdog.py`、`digest_notify.py`：开着的 PR、写好没开工的单子都不改。
   - 审查窗口试过：参考补丁接在 #558、#550、#551、#554、#545、#542 和 T250、T253 的附件后面都贴得上。
2. **数法**：「出过几回」是审查窗口翻 12-01 以来的运行日志数的：接口采集 184 班、竞彩 172 班、补采 204 趟（真采了的 126 趟）、自动检查 176 次。
3. **实现者拿不拿得到同一份数据**：测试全用假回答，不用真数据。体检的数：不碰模型和模型读的数据，不用列。

## 现状（主干 `8e3a4964de8e70b42ff2fe08d99a0c8515ec0fb5`）

| 处 | 断一次会怎样 | 真出过 |
| --- | --- | --- |
| 补采 20 场一批（`stats_batch.py` 第 968 行） | 整趟停（第 996–999 行，`collection_failed`），后面的人员、往年都不采 | 2 回：第 46 趟（运行 48354670733，12-10 01:27）、第 183 趟（51698926849，12-25）。两回都在亚马逊的机器上、刚存完一遍之后，就是 T243 修的那条闲连接 |
| 查排队（`watchdog.py` 第 145 行，`urlopen` 一次、最多等 10 秒） | 补采开工前断了：这一趟不采；采到一半断了：整趟停（`queue_unavailable`，`stats_tail.py` 第 64–68 行）；看门狗断了：这一档不管 | 0 回。可每问一遍要发 8 个请求（`stats_tail.py` 第 14、15 行，两个工作流各四种状态），每采 50 次问一遍 |
| 发日报（`digest_notify.py` 第 88–100 行） | 这一班红，日报没贴上，要等下一班或者手动补 | 1 回：12-06 01:24，GitHub 回 500（47540949460） |

- 补采那一处，T243 治的是根子（闲久了换一条新的线）；本单管的是万一还断。
- 查排队用的是看门狗那个 `GitHub` 对象（`stats_tail.py` 第 12 行引进来的），改一处，看门狗、补采开工前、补采中途三处都有。
- 别处「只发一次」的审查窗口逐处看过，不用改：每天的接口采集和 fdorg（0 回，下一班照问，不丢东西）；周一 football-data 那 15 份（0 回）；体彩官网（断线和 5 开头的已经会重试）；500 网（T233 修过）；澳客、14 场开奖、上网查伤停（规矩就是限次）；GitHub 长期库（T227 修过，之后 8 回超时、1 回断线都重试成了）；工作流里派班的三处（0 回失败，失败会红，看得见）。

## 范围（参考改法见附一，可以直接用）

1. **补采 20 场一批**：连接断了，当场再问一次，两次都计额度。第二次还断，照旧收工，`collection_failed` 不变。接口答了、答的是拒绝或者坏数据的，不在此列，一个字不改。
   - 为了分得出「断了」和「答了但不对」，`api_football.py` 那一句改抛一个新的错 `ApifConnectionError`（还是 `LocalValidationError` 的一种，别处接的地方不用改）。接在 T243 后面改的话，T243 加的 `finally` 留着。
2. **查排队、看门狗**（`watchdog.py` 的 `GitHub.request`）：读的请求，断线、没读全、回 5 开头的，等 2、5 秒再问，最多三遍。回 4 开头的不再问。**派运行的请求只发一次。**
   - 只用标准库：看门狗不装依赖。
   - 每再问一次记一行日志，不写令牌、不写网址。
3. **发日报**（`digest_notify.py`）：连不上或者回 5 开头的，等 5、20 秒，整个从头再来，最多三遍。每一遍都先找当天那条评论，已经贴上的不再贴。4 开头的和限流不重来。
4. **文档**（`docs/ARCHITECTURE.md`）三句：
   - 第 753 行「限流仍结束本班」那一句后面：「20 场一批的请求没有回答时当场再问一次，两次都计额度；第二次仍没有回答才结束本班。」
   - 第 2643 行那一句（「…本次通知仍记失败。」）后面：「连不上 GitHub 或它回 5xx 时，等 5、20 秒从头再来，最多三遍；每遍先找当天的评论，已贴上的不再贴。4xx 和限流不重来。」
   - 第 457–458 行那一段后面：「读取运行列表断线、没读全或回 5xx 时，等 2、5 秒再问，最多三遍；派班请求只发一次。」
5. **测试**：新文件照附二（21 条）。旧测试只许改两条，都是把「断一次就停、只发 1 次」改成「断两次才停、发 2 次」：
   - `tests/test_t173_tail_queue.py` 的 `test_whole_batch_connection_failure_still_stops_before_people_and_history`；
   - `tests/test_t167_tail_collection.py` 的 `test_transport_and_quota_errors_do_not_use_the_three_response_attempts`，只有断线那一种从 1 次变 2 次。

## 不做

- 不改每次等多久算断（接口 30 秒，查排队 10 秒，发日报 30 秒），不改额度怎么记、限速、作业的时限。
- 不改补采一场一场问、问人员那两种（断一次只丢那一次，不停整趟）。
- 不改派运行的那一处，不改看门狗几点查、补采放行的规矩。
- 不改日报的内容，不改失败回执的格式。每断一遍照旧写一份失败回执；没有程序读它，多一份不影响什么。
- 不改工作流文件；不碰模型、赔率；BET 保持禁用；开发环境不发真实请求。

## 验收标准

**甲、Codex 交审时**

1. 新测试贴改前、改后各一遍：没改的主干上 21 条里 14 条不过、7 条过，改完全过（审查窗口跑出来的）。
2. 旧测试除了范围第 5 条那两条，一条不改、全过。整套测试看 CI；`ruff check`、`ruff format --check` 不报错。
3. PR 里写明：接在 T243 后面时那一句最后长什么样。

**乙、合并前核对（核对窗口，断网）**

1. 整套测试没过的 0。
2. 把附一逐处改坏（去掉再问、多问一遍、4 开头的也再问、派运行也再问、发日报不先找旧评论……），每一种都有测试抓住。审查窗口改坏 16 种，全抓住了。

**丙、合并以后**：派一班 `daily`。整条链成功，日报贴上去、只有一条当天的评论；它后面那趟补采照常开工、收工的原因照常写。那几天真碰上断线，日志里看得到「再问」那一行，没碰上的写明「没碰上」，不挡回执。

## 没试过的

- 真的断线（测试里的断线都是假装的）。
- 发新评论断了、其实贴上了，可 5 秒以后去找还找不到它：会贴出第二条。没见过这种延迟，也没试过。
- 看门狗那个任务限 5 分钟：一次检查七到九个请求，要是每个都断两次才答，会超时。超了等于这一次没查，和现在断一次的结果一样。

## 附一：参考改法（审查窗口写的，给 Codex 当参考，不用照抄）

178 行、7,705 字节，SHA-256 `6e77f41af1b4e80a33ce0e2bfc2ca681f3ae5aee06c2f565f504b3cb8f609445`。对着主干 `c045bda1` 出的；在 `8e3a4964` 上也贴得上（Claude 试贴的）。接在 T243 后面时 `api_football.py` 那一句要手改。

```diff
diff --git a/src/zucai/digest_notify.py b/src/zucai/digest_notify.py
index f159774..cdbffe5 100644
--- a/src/zucai/digest_notify.py
+++ b/src/zucai/digest_notify.py
@@ -6,6 +6,7 @@ import json
 import logging
 import os
 import re
+import time
 from contextlib import contextmanager
 from datetime import UTC, date, datetime, timedelta
 from pathlib import Path
@@ -28,6 +29,7 @@ OVERVIEW_START = "<!-- zucai-daily-overview:start -->"
 OVERVIEW_END = "<!-- zucai-daily-overview:end -->"
 GITHUB_BODY_LIMIT = 65536
 COMMENT_LIMIT_NOTICE = "本期日报全文超过单条评论上限。"
+DELIVERY_WAITS = (5, 20)
 
 
 def validate_repository(repository):
@@ -35,6 +37,10 @@ def validate_repository(repository):
         raise ValueError("无效 GitHub owner/repository")
 
 
+class GitHubUnanswered(ValueError):
+    """No HTTP answer arrived, so the operation may still have been accepted."""
+
+
 class GitHubFailure(ValueError):
     def __init__(self, response, message=None, *, graphql=False):
         error = diagnose(response, graphql=graphql)
@@ -95,7 +101,7 @@ class _GitHub:
                 graphql=graphql,
             )
         except requests.RequestException:
-            raise ValueError("GitHub 请求失败；未输出响应或凭证") from None
+            raise GitHubUnanswered("GitHub 请求失败；未输出响应或凭证") from None
         if not 200 <= response.status_code < 300:
             raise GitHubFailure(response, graphql=graphql)
         try:
@@ -574,6 +580,18 @@ def publish(body, repository, *, now=None, history_root=None, report_day=None, v
     return issue["number"], comment_id
 
 
+def _deliver(send):
+    """Repeat the whole delivery, which first finds what an unanswered attempt posted."""
+    for wait in (*DELIVERY_WAITS, None):
+        try:
+            return send()
+        except (GitHubFailure, GitHubUnanswered) as exc:
+            if wait is None or (isinstance(exc, GitHubFailure) and exc.status < 500):
+                raise
+            LOG.warning("日报通知中断（%s），%d 秒后从头再来", exc, wait)
+            time.sleep(wait)
+
+
 def main(argv=None):
     parser = argparse.ArgumentParser(description=__doc__)
     source = parser.add_mutually_exclusive_group(required=True)
@@ -588,15 +606,14 @@ def main(argv=None):
         if args.date:
             if not args.version or not args.history_root:
                 parser.error("--date 需要 --version 和 --history-root")
-            redeliver(args.history_root, args.date, args.version, args.repository or "")
+            _deliver(
+                lambda: redeliver(args.history_root, args.date, args.version, args.repository or "")
+            )
             return 0
         if args.version:
             parser.error("--version 需要 --date")
-        publish(
-            args.file.read_text(encoding="utf-8"),
-            args.repository or "",
-            history_root=args.history_root,
-        )
+        body = args.file.read_text(encoding="utf-8")
+        _deliver(lambda: publish(body, args.repository or "", history_root=args.history_root))
     except (ValueError, OSError, KeyError, TypeError, GitHubRateLimited) as exc:
         LOG.error("摘要通知流程未完成：%s", exc)
         return 1
diff --git a/src/zucai/sources/api_football.py b/src/zucai/sources/api_football.py
index 516d5cd..5eec02f 100644
--- a/src/zucai/sources/api_football.py
+++ b/src/zucai/sources/api_football.py
@@ -59,6 +59,10 @@ class ApifResponseError(LocalValidationError):
     """Only safely archived plan/access error text may be included in cloud summaries."""
 
 
+class ApifConnectionError(LocalValidationError):
+    """No HTTP answer arrived; the request is still charged locally."""
+
+
 def check_api_errors(doc, raw):
     if isinstance(doc, dict) and doc.get("errors") in ([], {}):
         return
@@ -214,7 +218,7 @@ class ApiFootball(Source[ApiGame]):
                     url, headers={"x-apisports-key": token}, allow_redirects=False, timeout=30
                 )
             except (requests.RequestException, OSError):
-                raise LocalValidationError("API-Football 网络请求失败，已计入本地配额") from None
+                raise ApifConnectionError("API-Football 网络请求失败，已计入本地配额") from None
             seen = datetime.now(UTC)
             safe = (
                 response.url == url
diff --git a/src/zucai/stats_batch.py b/src/zucai/stats_batch.py
index bef6ea1..e1d8e00 100644
--- a/src/zucai/stats_batch.py
+++ b/src/zucai/stats_batch.py
@@ -19,6 +19,7 @@ from zucai.cloud_apis import failure_reason
 from zucai.cloud_feeds import MANIFEST, archive_info, daily_collection, digest, export_feeds
 from zucai.fixture_batch import MAX_FIXTURES
 from zucai.sources.api_common import LocalValidationError
+from zucai.sources.api_football import ApifConnectionError
 from zucai.sources.apif_quota import QuotaExceeded
 from zucai.sources.apif_stats import instant, parse_endpoint
 from zucai.sources.base import RawStore, _atomic_write
@@ -965,7 +966,15 @@ def collect_batch(
             path = provenance = None
             rejected_response = False
             try:
-                path = source.fetch_finished_fixtures(ids, confirmed_charge=fixture_batch_charge)
+                try:
+                    path = source.fetch_finished_fixtures(
+                        ids, confirmed_charge=fixture_batch_charge
+                    )
+                except ApifConnectionError:
+                    # One dropped connection must not end the collection. A second one does.
+                    path = source.fetch_finished_fixtures(
+                        ids, confirmed_charge=fixture_batch_charge
+                    )
                 members, problems, provenance = read_batch(
                     path,
                     ids,
diff --git a/src/zucai/watchdog.py b/src/zucai/watchdog.py
index a4566a3..6205956 100644
--- a/src/zucai/watchdog.py
+++ b/src/zucai/watchdog.py
@@ -3,8 +3,10 @@
 import json
 import logging
 import os
+import time
 from dataclasses import dataclass
 from datetime import UTC, datetime
+from http.client import HTTPException
 from pathlib import Path
 from urllib.error import HTTPError
 from urllib.parse import urlencode
@@ -13,6 +15,7 @@ from urllib.request import Request, urlopen
 LOG = logging.getLogger(__name__)
 SLOTS = (2, 7, 9)
 ACTIVE = ("queued", "in_progress", "pending", "requested", "waiting")
+READ_WAITS = (2, 5)
 DAILY_MARKER = "Identify manual daily chain"
 GATE_RUN_TITLE = "Football feed deadline gate"
 EARLY_CHAIN_TITLE = "Football feed early scheduled chain"
@@ -142,8 +145,19 @@ class GitHub:
                 "X-GitHub-Api-Version": "2022-11-28",
             },
         )
-        with urlopen(request, timeout=10) as response:
-            payload = response.read()
+        # A dispatch can be accepted without an answer. Only reads are safe to repeat.
+        for wait in (*(READ_WAITS if body is None else ()), None):
+            try:
+                with urlopen(request, timeout=10) as response:
+                    payload = response.read()
+                break
+            except (OSError, HTTPException) as exc:
+                if wait is None or (isinstance(exc, HTTPError) and exc.code < 500):
+                    if isinstance(exc, OSError):
+                        raise
+                    raise OSError("GitHub 响应没读全") from exc
+                LOG.warning("GitHub 读取遇到 %s，%d 秒后重试", type(exc).__name__, wait)
+                time.sleep(wait)
         return json.loads(payload) if payload else None
 
     def listing(self, path, key, **query):
```

## 附二：参考测试（审查窗口写的，给 Codex 当参考，不用照抄）

234 行、10,039 字节，SHA-256 `06a445a97620ce4f01cc95a9f2fa2ef48f7688179991795b116b7b7dacac482a`。前两段是旧测试要改的两条，后面是新文件（198 行，单独存成文件的 SHA-256 是 `c0187d44d8c05995cda22a8ad408b77373ac3c000ce851d4162dda83c642a488`）。

```diff
diff --git a/tests/test_t167_tail_collection.py b/tests/test_t167_tail_collection.py
index c511827..61ad2ef 100644
--- a/tests/test_t167_tail_collection.py
+++ b/tests/test_t167_tail_collection.py
@@ -187,7 +187,9 @@ def test_transport_and_quota_errors_do_not_use_the_three_response_attempts(batch
     }
     with responses.RequestsMock() as http:
         _register(http, fixture, **options[failure])
-        assert _tail(batch, "transport", NOW + timedelta(hours=1))["requests"] == 1
+        report = _tail(batch, "transport", NOW + timedelta(hours=1))
+        # Only a dropped connection is asked once more; an answered refusal is not.
+        assert report["requests"] == (2 if failure == "connection" else 1)
     entry, held = _receipt(archive)
     assert not held and entry["attempts"] == 2 and entry["response_errors"] == 1
     assert (entry["raw_location"], entry["reason"]) == (before["raw_location"], before["reason"])
diff --git a/tests/test_t173_tail_queue.py b/tests/test_t173_tail_queue.py
index b5fb90b..dc77082 100644
--- a/tests/test_t173_tail_queue.py
+++ b/tests/test_t173_tail_queue.py
@@ -314,8 +314,8 @@ def test_whole_batch_connection_failure_still_stops_before_people_and_history(ba
     with responses.RequestsMock() as http:
         _register(http, current, transport=ConnectionError("offline whole-batch disconnect"))
         result = _run(batch, "batch-transport-stop-unchanged", bundled=True)
-        assert calls(http) == [("fixtures", {"ids": ["104"]})]
-        assert result["requests"] == 1 and result["tail_stop"] == "collection_failed"
+        assert calls(http) == [("fixtures", {"ids": ["104"]})] * 2
+        assert result["requests"] == 2 and result["tail_stop"] == "collection_failed"
     assert not result.get("people")
     assert result["stats_progress"]["history"]["pending"] == 3
     receipt, held = _receipt(archive)
diff --git a/tests/test_t228_single_requests.py b/tests/test_t228_single_requests.py
new file mode 100644
index 0000000..edec8cb
--- /dev/null
+++ b/tests/test_t228_single_requests.py
@@ -0,0 +1,198 @@
+"""One dropped connection must not cost a whole top-up, check or daily report."""
+
+import io
+import json
+import logging
+import time
+from datetime import UTC, datetime
+from http.client import IncompleteRead
+from urllib.error import HTTPError, URLError
+
+import pytest
+import responses
+from requests import ConnectionError
+
+from test_digest_notify import FIXTURE, ROOT, pinned
+from test_stats_batch import NOW
+from test_stats_batch import batch as batch
+from test_t141_people_tail import calls, register_people
+from test_t167_tail_collection import _receipt, _register
+from test_t173_tail_queue import _people_calls, _run, _seed
+from test_t173_tail_queue import one_team as one_team
+from zucai import digest_notify, watchdog
+from zucai.digest_notify import API, DISCLAIMER, _day
+from zucai.stats_tail import TailBudget, queue_waiting
+
+
+def http_error(code):
+    return HTTPError("https://api.github.com/", code, "details", None, None)
+
+
+@pytest.fixture
+def github(monkeypatch):
+    """Answer each real urlopen call from a script; collect the calls and the waits."""
+
+    def start(*script):
+        script, seen, waits = list(script), [], []
+
+        def urlopen(request, timeout):
+            assert timeout == 10
+            seen.append((request.get_method(), request.full_url))
+            answer = script.pop(0)
+            if isinstance(answer, Exception):
+                raise answer
+            return io.BytesIO(json.dumps(answer).encode())
+
+        monkeypatch.setattr(watchdog, "urlopen", urlopen)
+        monkeypatch.setattr(time, "sleep", waits.append)
+        return watchdog.GitHub("example/repo", "offline-token"), seen, waits
+
+    return start
+
+
+@pytest.mark.parametrize(
+    ("failures", "waits"),
+    [
+        ([URLError("offline disconnect")], [2]),
+        ([TimeoutError("offline timeout"), http_error(502)], [2, 5]),
+        ([IncompleteRead(b"half")], [2]),
+    ],
+)
+def test_an_unanswered_read_is_asked_again(github, caplog, failures, waits):
+    client, seen, waited = github(*failures, {"id": 7})
+    with caplog.at_level(logging.WARNING):
+        assert client.request(client.workflow) == {"id": 7}
+    assert waited == waits and len(seen) == len(failures) + 1 and len(set(seen)) == 1
+    assert caplog.text.count("GitHub 读取遇到") == len(failures)
+    assert "offline-token" not in caplog.text
+
+
+@pytest.mark.parametrize("last", [URLError("offline"), http_error(503), IncompleteRead(b"half")])
+def test_a_read_that_never_answers_still_fails(github, last):
+    client, seen, waited = github(URLError("first"), URLError("second"), last)
+    with pytest.raises(OSError):
+        client.request(client.workflow)
+    assert len(seen) == 3 and waited == [2, 5]
+
+
+@pytest.mark.parametrize("code", [403, 404, 429])
+def test_a_refusal_is_not_asked_again(github, code):
+    client, seen, waited = github(http_error(code))
+    with pytest.raises(HTTPError) as error:
+        client.request(client.workflow)
+    assert error.value.code == code and len(seen) == 1 and not waited
+
+
+@pytest.mark.parametrize("failure", [URLError("offline"), http_error(502), TimeoutError()])
+def test_a_dispatch_is_sent_once_even_without_an_answer(github, failure):
+    client, seen, waited = github(failure)
+    with pytest.raises(OSError):
+        client.dispatch({"operation": "daily"})
+    assert [method for method, _ in seen] == ["POST"] and not waited
+
+
+def test_one_dropped_queue_question_does_not_stop_the_tail(github):
+    empty = {"workflow_runs": [], "total_count": 0}
+    client, seen, waited = github(URLError("offline disconnect"), *[empty] * 8)
+    budget = TailBudget(NOW, lambda: queue_waiting(client, 1))
+    assert budget.check(NOW, 0, 5_000) is None
+    assert len(seen) == 9 and waited == [2]
+    client, seen, waited = github(*[URLError("offline")] * 3)
+    budget = TailBudget(NOW, lambda: queue_waiting(client, 1))
+    assert budget.check(NOW, 0, 5_000) == "queue_unavailable"
+    assert len(seen) == 3
+
+
+@pytest.mark.parametrize("dropped", [1, 2])
+def test_one_dropped_batch_request_does_not_stop_the_tail(batch, one_team, dropped):
+    _, archive, _, _ = batch
+    current, history = _seed(batch)
+    first = ("fixtures", {"ids": ["104"]})
+    rest = ("fixtures", {"ids": ["105-103-102"]})
+    with responses.RequestsMock(assert_all_requests_are_fired=dropped == 1) as http:
+        for _ in range(dropped):
+            _register(http, current, transport=ConnectionError("offline disconnect"))
+        _register(http, current)
+        register_people(http, (47,))
+        _register(http, *history)
+        result = _run(batch, f"dropped-{dropped}", bundled=True)
+        if dropped == 1:
+            assert calls(http) == [first, first, *_people_calls(), rest]
+        else:
+            assert calls(http) == [first, first]
+        assert result["requests"] == len(http.calls)
+    assert result.get("tail_stop") == (None if dropped == 1 else "collection_failed")
+    receipt, held = _receipt(archive)
+    assert receipt["outcome"] == ("ok" if dropped == 1 else "error") and not held
+
+
+@pytest.fixture
+def report(tmp_path, monkeypatch):
+    """Post today's report through main; GitHub keeps what it accepted."""
+    for name, value in {
+        "GITHUB_ACTIONS": "true",
+        "GITHUB_EVENT_NAME": "workflow_dispatch",
+        "GITHUB_TOKEN": "offline-token",
+    }.items():
+        monkeypatch.setenv(name, value)
+    waits = []
+    monkeypatch.setattr(time, "sleep", waits.append)
+    today = _day(datetime.now(UTC))
+    body = f"{DISCLAIMER}\n<!-- zucai-daily:{today} -->\n摘要\n"
+    path = tmp_path / "latest.md"
+    path.write_text(body, encoding="utf-8")
+    issue = dict(FIXTURE["issue"], title=f"每日报告 {today:%Y-%m}")
+    comments, posts = [], []
+
+    def start(*answers):
+        answers = list(answers)
+
+        def post(request):
+            posts.append(json.loads(request.body)["body"])
+            status, accepted = answers.pop(0)
+            if accepted:
+                comments.append(dict(FIXTURE["comment"], body=body))
+            if status is None:
+                raise ConnectionError("offline disconnect")
+            answer = comments[-1] if status == 201 else {"message": "details"}
+            return status, {}, json.dumps(answer)
+
+        responses.get(ROOT + "/issues", json=[issue])
+        responses.add_callback(
+            responses.GET,
+            ROOT + "/issues/101/comments",
+            callback=lambda _: (200, {}, json.dumps(comments)),
+        )
+        responses.add_callback(responses.POST, ROOT + "/issues/101/comments", callback=post)
+        responses.patch(ROOT + "/issues/101", json=issue)
+        responses.post(API + "/graphql", json=pinned([issue["node_id"]]))
+        code = digest_notify.main(["--file", str(path), "--repository", FIXTURE["repository"]])
+        return code, posts, comments, waits
+
+    return start
+
+
+@pytest.mark.parametrize(
+    ("answers", "sent", "waits"),
+    [
+        ([(500, False), (201, True)], 2, [5]),
+        ([(None, False), (502, False), (201, True)], 3, [5, 20]),
+        # The comment exists although its answer was lost: found, never posted twice.
+        ([(500, True)], 1, [5]),
+        ([(None, True)], 1, [5]),
+    ],
+)
+@responses.activate
+def test_an_unanswered_report_is_delivered_once(report, answers, sent, waits):
+    code, posts, comments, waited = report(*answers)
+    assert code == 0 and len(posts) == sent and len(comments) == 1 and waited == waits
+
+
+@pytest.mark.parametrize(
+    ("answers", "sent", "waits"),
+    [([(403, False)], 1, []), ([(500, False)] * 3, 3, [5, 20])],
+)
+@responses.activate
+def test_a_refused_or_unreachable_report_still_fails(report, answers, sent, waits):
+    code, posts, comments, waited = report(*answers)
+    assert code == 1 and len(posts) == sent and not comments and waited == waits
```
