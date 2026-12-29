# T267 每天多问几天赛程，让新模型看得见「下一场」

来源：核对窗口 2026-12-29 05:14（北京时间）核 #573 时提的；审查窗口 05:54 另量了一遍，两边对上。写单时所有者还没听过这一件，**开工要等所有者点头**。
[T157](T157-same-level-form-and-motivation-stage1.md) 第 20 行早就写过「大联赛的未来赛程只有几天」，后面一直没有单子接。

**大白话**：新模型会看一支队下一场是什么——三天以后要踢欧冠，这一场就可能轮换。大考读的是踢完以后的历史，下一场几乎都知道；可每天出预测的时候，英超这些联赛我们只往后采 3 天，多半不知道。等于考试时手上多一份资料，真用的时候没有，考分就虚高了。改法很小：每天多问一次往后第 4 到第 12 天的赛程。

**它帮我们比赔率多知道什么**：什么都不多。赔率里本来就有赛程密不密；这张单只让新模型每天看到的，和它考试时看到的一样。

分支 `codex/T267-look-ahead`；PR 标题 `【AI交接】T267: 每天多问几天赛程，新模型看得见下一场`。

## 现状（主干 `344f80f0`）

1. `src/zucai/predict/goal_pricing/known_schedule.py` 第 388 行 `next_match`：只看这一场开球以后 8 天以内、已经确定要踢的下一场。`t157_model.py` 第 147–155 行把它变成每队 6 个数；战意开到第 1 档以上才用。现在的试算版本 `t164-pre` 是 0 档，**今天没有一个数读它**；最后那次大考会自己挑开不开。
2. 十个大赛事（英超、英冠、西甲、意甲、德甲、法甲、荷甲、葡超、巴甲、欧冠）的赛程来自 football-data.org。`src/zucai/cloud_apis.py` 第 271 行每班只问前后各 3 天（流程文件第 294 行的默认）；`src/zucai/sources/fdorg_command.py` 第 59–70 行照它排窗口。
3. **差多少**（Claude 量的）。拿 12-13、12-16、12-19、12-22、12-25 五份当天的存档，数开球前 48 小时以内的竞彩比赛，一场两队算两边：

   | 赛事 | 一共几边 | 当天知道 | 事后知道 | 往后问到 12 天的话 |
   | --- | --- | --- | --- | --- |
   | 英超 | 36 | 9 | 35 | 35 |
   | 意甲 | 18 | 6 | 6 | 6 |
   | 德甲 | 16 | 4 | 4 | 4 |
   | 西甲 | 10 | 3 | 4 | 3 |
   | 葡超 | 8 | 4 | 7 | 7 |
   | 荷甲、法甲 | 10 | 2 | 3 | 2 |
   | 别的九个（杯赛、挪超、澳超这些） | 28 | 18 | 18 | 18 |
   | 合计 | 126 | 46 | 77 | 75 |

   前两份存档还好，是因为 12-09 有一趟手动运行（[第 421 班](https://github.com/qw5563680/FOOTBALL/actions/runs/48277584547) ）把赛程问到了 12-23。只看后三份：78 边，当天知道 10 边，事后 39 边。
   剩下 2 边是杯赛当时还没存（西国王杯 12-17、法国杯 12-20），不归本单。
4. 别的赛程项没有这个毛病：审查窗口拿 12-25 的存档和今天的库对过 75 场，休息几天、赛程密度、赛季第几场、积分、杯赛还在不在，全一样，只有「下一场」不一样。
5. **竞彩近 150 天卖过的赛事，我一个个看过库里排到多远**：从接口来的（日职、澳超、荷乙、德乙、沙职、欧罗巴、欧国联、各国杯赛……）都有整季或者到下一轮；只有上面十个和法乙没有。法乙见「以后要补」。

## 范围

1. **`src/zucai/sources/fdorg_command.py`**：`_requests` 多一个可以不给的参数 `ahead`。给了，就在原来的窗口后面，从第 `days+1` 天接着排到第 `ahead` 天，照旧一段不超过 10 天。不给，和现在一个字不差。`ahead` 必须是大于 `days` 的整数。
2. **`src/zucai/cloud_apis.py`**：常量 `FDORG_AHEAD = 12`。`collect_apis` 里 `days` 在 1 到 11 之间时带上它；`days` 是 0（手动只问当天）时不带。
   - **原来那一次请求的网址一个字不变**，另外多问一次。这样老原件照旧能重放，老测试也还守着原来的窗口。
   - 新的那一份原件旁边的说明（`.meta.json`）多记一项 `window_ahead`，重放时照它复原窗口；老原件没有这一项，照旧重放。
   - 往后那一次问不成：这一趟 fdorg 记「部分成功」，原来窗口问到的照存，**不记待补日期**（以后的日子没有「补」这回事），也不挡后面的步骤。
3. **文档**：`docs/DATA_SOURCES.md` 第 763 行后面加两行。

为什么是 12 天：预测最远出到第 3 天，下一场看 8 天以内，加起来 11 天，多留 1 天。

## 不做

- 不改大考怎么读「下一场」，不改 `known_schedule.py`、新模型和正式模型的任何一行。
- 不改接口那几天的问法（`apif` 的前两天到今天），不改往前看的 3 天。
- 不碰赔率；不加新来源；不换套餐。football-data.org 免费档，每班从问 1 次变成问 2 次，一天六次上下，两次之间隔 6 秒。
- 不给法乙另找赛程。

## 验收标准

甲（交审，Codex）：
1. 附三的新测试全过；附二里改的老测试只动「多了一次请求」这一样，别的断言一条不改。
2. 不带 `ahead` 时，`_requests` 对任何参数排出来的窗口和主干一样（老测试守着）。
3. 整套测试没过的 0；`ruff check`、`ruff format --check` 过。

乙（审查，DeepSeek）：原来那一次请求的网址有没有变；以后的窗口问不成会不会记出待补日期、会不会挡住别的来源；老原件还能不能重放。

丙（合并前核对，核对窗口）：在最新存档的副本上，PR 头和主干各出一次正式预测，逐字节一样（本单不改读法，这里只看没碰坏）。

丁（合并以后，Claude）：派一班 `operation=daily` 确认，看：
- 采数据那一步 fdorg 问了 2 次、成功；存进了往后第 4 天以外的比赛（冬歇期少，看实际）。
- 正式模型名字、版本、参数指纹不变，每场在售的竞彩比赛都有预测。
- 七天以后拿同一个脚本（`trial-scripts/T267/known3.py`）重数：当天知道的，应当不少于事后知道的九成（今天是六成；法乙不算在里面）。
- `state/audit/fdorg_rejected_rows.csv` 没有一下子多出一大批。

**能整个退回**：退回以后只是少问一次；已经存下的赛程照旧由每天那个窗口更新。

## 怎么排

- **开工**：所有者点头就能写，不用等别的 PR。改的两个程序文件里，`cloud_apis.py` 只有 #577 也改，两边不在一处（Claude 试并过，和现在开着的十六张都不撞）。
- **合并要等 #573 和 #578 都装上以后**：存得越靠前，「同一场的另一份」就越多，#573 没装时会被当成下一场；开球改了日子的要靠 #578 跟着改。
- 要在最后那次大考以前装好。**来不及的话**，大考和每天都把「下一场」这一项关掉（程序里现成的开关 `disabled_features=("next_match",)`），不许一边开一边关。

## 看过、不挡的

- **多存的赛程会不会动到现在的预测**：不会。Claude 拿 12-19、12-22 两份存档各多放 51 场以后的比赛，正式模型和新模型读出来的历史行（138,974、139,762 行）和要预测的那几场，一行不差。
- **存得早，日子会不会变**：第 421 班问到的往后第 4 到第 14 天 103 场，到 12-29 开球时间一场没变；55 场后来竞彩卖了，全连上了，开球时间一分不差；48 场竞彩没卖，也都有了比分。
- 推到 12 天以外的比赛，老那一行会留在原来的日子。现在也一样，只是现在最多早 3 天存。这种由 #578 的规矩管；真碰上的那支队，那几天「下一场」会看错。

## 以后要补

- **法乙**：只有踢完以后的比分表，没有往后的赛程，每天都不知道下一场，大考里却知道。竞彩近 150 天卖了 11 场，占得很小。等 [T256](T256-three-leagues-api-details.md) 装上、接口的整季页进来以后，再看能不能从那里读。
- 大考报告里写一句：法乙的「下一场」考试知道、每天不知道。

## 附一：写单时试过的（Claude，2026-12-29；断网，在主干的干净副本上）

- 附二、附三装上以后：新测试 14 条过；和采集有关的 38 份测试文件 942 条全过；`ruff` 过。
- 故意改坏 9 处（往后只看 10 天、手动只问当天的也多问、没多问、没记下往后几天、少一天、中间漏一天、比窗口短也放过、不查类型、老原件也当多看了），9 处都被测试抓到。
- 叠在主干加 #562、#563、#564、#566、#573、#575、#577、#582、#578 上面再跑一遍（比上面多了读赛程、新模型那些测试）：58 份测试文件 1,321 条，全过。
- 没试的：真请求（要等装上以后头一班）；整套测试没跑。
- 脚本在试做脚本分支 `trial-scripts/T267/`：`known3.py`（当天知道几边）、`page_fate.py`（早存的后来怎么样了）、`same_rows.py`（两个模型读的行变没变）、`ahead_by_league.py`（每个赛事排到多远）、`mut.py`。用的数据提交写在那里的说明里。

## 附二：程序和文档的参考改法

从主干 `344f80f0` 起，`git apply` 贴得上。SHA-256 `ba33896244cdc7f0c0eeed4921b515bd5900f99974fc64134125883a82a01b77`，116 行。Codex 可以照用，也可以写得更好；验收标准不变。

```diff
diff --git a/docs/DATA_SOURCES.md b/docs/DATA_SOURCES.md
index eb3ce96..6043354 100644
--- a/docs/DATA_SOURCES.md
+++ b/docs/DATA_SOURCES.md
@@ -761,6 +761,8 @@ T192 将每场的 `stage` 原文和有效的整数 `matchday` 分开存入 `matc
 - `utcDate` 为 UTC ISO；`dateTo` **排他**。真实接口单次日期跨度最多 **10 天**，超出返回 HTTP 400 `Specified period must not exceed 10 days.`。
   `--days N` 的 `2N+1` 天自动拆成不超过 10 天的连续窗口，端点无重叠/无空档；如 UTC 2026-11-02 的 `--days 7` 为 `[2026-10-26,2026-11-05)`、`[2026-11-05,2026-11-10)`。
   每窗单独归档与提交；`--raw-file` 一次回放一窗，按原 `--days` 规划验证 URL、HTTP、SHA256。新增 sidecar 字段 `window_anchor_date` 保留起算 UTC 日期，采集跨午夜时仍可复原原窗口。
+  每天那条链（`cloud_apis.collect_apis`）除了照旧的窗口，另问一次往后第 4 到第 12 天（T267，`FDORG_AHEAD`）：预测最远出到第 3 天，模型要看每支队 8 天以内的下一场。
+  原来那个窗口的网址一个字不变；另问那一份的 sidecar 多一个 `window_ahead`，重放时照它复原窗口。以后的窗口问不成，只把这一趟记成部分成功，不记待补日期。手动 `--days 0` 只问当天。
 - 正常限速每 6 秒一次，429 按 `X-RequestCounter-Reset` 秒数等待后只重试一次；缺头默认 60 秒，非法重置值直接失败。
   **最大允许等待 900 秒（15 分钟）**，超过直接报错退出，不等待或提前重试，已归档响应保留。
 - `FINISHED` 的常规时间取 `fullTime`；`duration=EXTRA_TIME/PENALTY_SHOOTOUT` 必须取 `regularTime`，不得把加时或点球比分当 90 分钟，也不反推。
diff --git a/src/zucai/cloud_apis.py b/src/zucai/cloud_apis.py
index 4fc78f5..59edf85 100644
--- a/src/zucai/cloud_apis.py
+++ b/src/zucai/cloud_apis.py
@@ -31,6 +31,9 @@ from zucai.stats_schedule import FD_CODES
 
 LOG = logging.getLogger(__name__)
 COMPETITION_CODES = ",".join(daily_codes("fdorg"))
+# A forecast looks up to three days out, and reads each side's next match within eight days
+# of that one. The usual window stops at three, so the days after it are asked for as well.
+FDORG_AHEAD = 12
 _DEFAULT_FD_LEAGUES = LEAGUES_PATH
 _REQUEST_ADDRESS = re.compile(r"(?i)https?://[^\s<>\"']+|\?[^\s<>\"')\]}]+")
 _SECRET_FIELD = re.compile(
@@ -268,8 +271,9 @@ def collect_apis(database: Path, now, days=3, slot="auto", *, run_id=None):
     source = None
     try:
         source = FootballDataOrg(store=RawStore(raw))
+        ahead = FDORG_AHEAD if 0 < days < FDORG_AHEAD else None
         scopes = _requests(
-            COMPETITION_CODES, None, days, None, False, today, provider_config("fdorg")
+            COMPETITION_CODES, None, days, None, False, today, provider_config("fdorg"), ahead
         )
         for scope in scopes:
             start, end = (date.fromisoformat(scope[key]) for key in ("date_from", "date_to"))
@@ -281,6 +285,8 @@ def collect_apis(database: Path, now, days=3, slot="auto", *, run_id=None):
                 path = source.fetch_raw(**scope)
                 meta = source.store.load_metadata(path)
                 meta["window_anchor_date"] = today.isoformat()
+                if ahead is not None:
+                    meta["window_ahead"] = ahead
                 _atomic_write(
                     path.with_suffix(path.suffix + ".meta.json"), json.dumps(meta).encode()
                 )
diff --git a/src/zucai/sources/fdorg_command.py b/src/zucai/sources/fdorg_command.py
index b8e4bee..0920c6a 100644
--- a/src/zucai/sources/fdorg_command.py
+++ b/src/zucai/sources/fdorg_command.py
@@ -30,7 +30,7 @@ _DEFAULT_COMPETITIONS = COMPETITIONS
 ALIASES = CONFIG_ROOT / "team_aliases/football_data_org.json"
 
 
-def _requests(competition, seasons, days, assume, finished_only, today, competitions):
+def _requests(competition, seasons, days, assume, finished_only, today, competitions, ahead=None):
     codes = [code.strip() for code in competition.split(",")]
     if (
         not codes
@@ -56,18 +56,27 @@ def _requests(competition, seasons, days, assume, finished_only, today, competit
         raise ValueError("--days 同时采集赛程和赛果，只允许 captured；假设和状态筛选仅用于赛季")
     if type(days) is not int or days < 0:
         raise ValueError("--days 须为非负整数")
+    if ahead is not None and (type(ahead) is not int or ahead <= days):
+        raise ValueError("往后多看的天数须为大于 --days 的整数")
     try:
-        start = today - timedelta(days=days)
         end = today + timedelta(days=days + 1)  # v4 excludes dateTo
+        spans = [(today - timedelta(days=days), end)]
+        if ahead is not None:  # Asked for on their own, so the usual window keeps its URL.
+            spans.append((end, today + timedelta(days=ahead + 1)))
     except OverflowError as exc:
         raise ValueError("--days 日期范围溢出") from exc
     windows = []
-    while start < end:
-        stop = start + timedelta(days=min(10, (end - start).days))
-        windows.append(
-            dict(competition=",".join(codes), date_from=start.isoformat(), date_to=stop.isoformat())
-        )
-        start = stop
+    for start, end in spans:
+        while start < end:
+            stop = start + timedelta(days=min(10, (end - start).days))
+            windows.append(
+                dict(
+                    competition=",".join(codes),
+                    date_from=start.isoformat(),
+                    date_to=stop.isoformat(),
+                )
+            )
+            start = stop
     return windows
 
 
@@ -242,15 +251,18 @@ def fetch_fdorg(
     today = (
         _capture_time(replay_meta).date() if replay_meta is not None else datetime.now(UTC).date()
     )
+    ahead = None
     if replay_meta is not None and days is not None and "window_anchor_date" in replay_meta:
-        anchor = replay_meta["window_anchor_date"]
+        anchor, ahead = replay_meta["window_anchor_date"], replay_meta.get("window_ahead")
         try:
             today = date.fromisoformat(anchor)
         except (ValueError, TypeError):
             raise ValueError("归档窗口起算日期无效") from None
         if today.isoformat() != anchor or today > _capture_time(replay_meta).date():
             raise ValueError("归档窗口起算日期无效或晚于采集日期")
-    scopes = _requests(competition, seasons, days, assume, finished_only, today, competitions)
+    scopes = _requests(
+        competition, seasons, days, assume, finished_only, today, competitions, ahead
+    )
     if path is not None and days is None and len(scopes) != 1:
         raise ValueError("一次只可重放一个已归档的赛季查询")
     source = FootballDataOrg(store=RawStore(raw_root), competitions=competitions)
```

## 附三：测试

改老测试的部分（`tests/test_cloud_apis.py`、`tests/test_cloud_cups.py`），SHA-256 `024d49dfe71fbfe1862e15605d6f9e2fdab64c52ccdef3ddd7ed4811c2716215`，113 行：

```diff
diff --git a/tests/test_cloud_apis.py b/tests/test_cloud_apis.py
index d0c472c..c9603bb 100644
--- a/tests/test_cloud_apis.py
+++ b/tests/test_cloud_apis.py
@@ -128,6 +128,8 @@ def mock_apis(
     paid=False,
     empty_fdorg=False,
     apif_days=3,
+    ahead=(),
+    fail_ahead=False,
 ):
     if fd:
         api.add(
@@ -155,6 +157,23 @@ def mock_apis(
             )
         ],
     )
+    api.add(
+        responses.GET,
+        "https://api.football-data.org/v4/matches",
+        status=403 if fail_fdorg or fail_ahead else 200,
+        json={"message": "denied"}
+        if fail_fdorg or fail_ahead
+        else {"resultSet": {"count": len(ahead)}, "matches": list(ahead)},
+        match=[
+            responses.matchers.query_param_matcher(
+                {
+                    "competitions": "PL,ELC,PD,SA,BL1,FL1,DED,PPL,BSA,CL",
+                    "dateFrom": (CLOCK.date() + timedelta(days=4)).isoformat(),
+                    "dateTo": (CLOCK.date() + timedelta(days=13)).isoformat(),
+                }
+            )
+        ],
+    )
     for offset in range(apif_days):
         day = (CLOCK - timedelta(days=offset)).date().isoformat()
         doc = json.loads((FIXTURES / "apif.json").read_bytes())
@@ -215,7 +234,7 @@ def test_full_chain_restores_three_sources_closing_prices_and_reuses_quota(
     assert all(meta["collection"][key] == value for key, value in prior_sources.items())
     assert meta["collection"]["apif"]["run_id"] == "first"
     assert meta["collection"]["apif"]["requests"] == 3
-    assert meta["collection"]["fdorg"]["requests"] == 1
+    assert meta["collection"]["fdorg"]["requests"] == 2
     assert meta["collection"]["fd"]["inserted"] == 1
     assert meta["collection"]["fd"]["downloaded_files"] == 1
     assert "requests" not in meta["collection"]["fd"]
@@ -442,6 +461,7 @@ def test_later_fdorg_window_failure_preserves_first_window_and_other_sources(
         for start, end, fail in [
             ("2026-10-26", "2026-11-05", False),
             ("2026-11-05", "2026-11-10", True),
+            ("2026-11-10", "2026-11-15", False),
         ]:
             doc = (
                 {"message": "denied"}
@@ -472,7 +492,7 @@ def test_later_fdorg_window_failure_preserves_first_window_and_other_sources(
     meta = archive_info(environment)
     assert meta["collection_status"] == "partial"
     assert meta["collection"]["fdorg"]["inserted"] == 1
-    assert meta["collection"]["fdorg"]["requests"] == 2
+    assert meta["collection"]["fdorg"]["requests"] == 3
     assert meta["sources"]["fdorg"]["counts"]["results"] == 1
     assert meta["sources"]["apif"]["counts"]["results"] == 7
     assert meta["collection"]["apif"]["requests"] == 7
@@ -520,7 +540,7 @@ def test_fdorg_credential_reason_is_bounded(environment, tmp_path, monkeypatch,
         work = run_apis(tmp_path, monkeypatch, environment, "credentials-" + kind, slot="late")
     report = archive_info(environment)["collection"]["fdorg"]
     reason = "环境凭据含非法字符" if kind == "invalid" else "环境凭据变量未设置/为空"
-    assert report["errors"] == ["2026-10-30: " + reason]
+    assert report["errors"] == [f"{day}: {reason}" for day in ("2026-10-30", "2026-11-06")]
     assert report["requests"] == 0
     assert reason in (work / "summary.md").read_text()
     assert reason in caplog.text
diff --git a/tests/test_cloud_cups.py b/tests/test_cloud_cups.py
index 9d32886..e0683c9 100644
--- a/tests/test_cloud_cups.py
+++ b/tests/test_cloud_cups.py
@@ -359,7 +359,7 @@ def test_all_seasons_are_resolved_before_first_import(environment, tmp_path, mon
         ).fetchone() == (0,)
 
 
-def test_daily_cups_share_existing_one_fdorg_and_three_apif_requests(
+def test_daily_cups_share_the_two_fdorg_and_three_apif_requests(
     environment,
     tmp_path,
     monkeypatch,
@@ -383,6 +383,15 @@ def test_daily_cups_share_existing_one_fdorg_and_three_apif_requests(
             json=doc,
             match=[responses.matchers.query_param_matcher(doc["filters"])],
         )
+        api.get(
+            "https://api.football-data.org/v4/matches",
+            json={"resultSet": {"count": 0}, "matches": []},
+            match=[
+                responses.matchers.query_param_matcher(
+                    doc["filters"] | {"dateFrom": "2026-11-06", "dateTo": "2026-11-15"}
+                )
+            ],
+        )
         for offset in range(3):
             day = (CLOCK - timedelta(days=offset)).date().isoformat()
             stamp = datetime.fromisoformat(day + "T00:00:00+00:00")
@@ -405,9 +414,9 @@ def test_daily_cups_share_existing_one_fdorg_and_three_apif_requests(
                 match=[responses.matchers.query_param_matcher({"date": day})],
             )
         work = run_apis(tmp_path, monkeypatch, environment, "daily-cups", slot="late")
-        assert len(api.calls) == 4
+        assert len(api.calls) == 5
     report = archive_info(environment)["collection"]
-    assert report["fdorg"]["requests"] == 1 and report["apif"]["requests"] == 3
+    assert report["fdorg"]["requests"] == 2 and report["apif"]["requests"] == 3
     assert report["fdorg"]["cups"]["欧冠"]["matches_added"] == 1
     assert report["apif"]["cups"]["欧罗巴"]["matches_added"] == 3
     assert report["apif"]["cups"]["欧协联"]["matches_added"] == 3
```

新文件 `tests/test_t267_look_ahead.py`，SHA-256 `e29b47298f61b9d845edfb470fed97f1f3d422fc66df644e8cd3737e54973459`，154 行：

```python
"""T267: the daily schedule reaches past the forecast days, so a side's next match is known."""

import json
import sqlite3
from datetime import date, timedelta

import pandas as pd
import pytest
import responses

from test_cloud_apis import CLOCK, FIXTURES, mock_apis, run_apis
from test_cloud_apis import environment as environment
from zucai.api_missed_dates import read_missed_dates
from zucai.cloud_apis import COMPETITION_CODES, FDORG_AHEAD
from zucai.cloud_feeds import archive_info
from zucai.predict.goal_pricing import known_schedule
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.sources.fdorg_command import _requests, fetch_fdorg

DAY = CLOCK.date()


def game(number, kickoff, matchday):
    """The same two clubs as the finished sample, still to be played."""
    [match] = json.loads((FIXTURES / "fdorg.json").read_bytes())["matches"]
    empty = {"home": None, "away": None}
    return match | {
        "id": number,
        "utcDate": kickoff,
        "status": "TIMED",
        "stage": "REGULAR_SEASON",
        "matchday": matchday,
        "score": {"duration": "REGULAR", "fullTime": empty, "halfTime": empty},
    }


@pytest.mark.parametrize(
    "days,ahead,expected",
    [
        (3, None, [(-3, 4)]),
        (3, 12, [(-3, 4), (4, 13)]),
        (3, 15, [(-3, 4), (4, 14), (14, 16)]),
        (7, 12, [(-7, 3), (3, 8), (8, 13)]),
    ],
)
def test_days_after_the_usual_window_are_asked_for_on_their_own(days, ahead, expected):
    scopes = _requests("PL", None, days, None, False, DAY, {"PL": {}}, ahead)
    shift = [
        tuple((date.fromisoformat(scope[key]) - DAY).days for key in ("date_from", "date_to"))
        for scope in scopes
    ]
    assert shift == expected


@pytest.mark.parametrize("ahead", [3, 2, "12", True, 12.0])
def test_look_ahead_has_to_reach_past_the_usual_window(ahead):
    with pytest.raises(ValueError, match="往后多看"):
        _requests("PL", None, 3, None, False, DAY, {"PL": {}}, ahead)


def test_the_reach_covers_the_last_forecast_day_and_the_next_match():
    assert known_schedule._EIGHT_DAYS == pd.Timedelta(days=8)
    assert FDORG_AHEAD >= 3 + known_schedule._EIGHT_DAYS.days


@pytest.mark.parametrize("known", [True, False])
def test_daily_run_knows_the_next_match_of_a_game_not_played_yet(
    environment, tmp_path, monkeypatch, known
):
    later = [game(990003, "2026-11-11T20:00:00Z", 12)] if known else []
    with responses.RequestsMock() as api:
        mock_apis(api, ahead=later)
        work = run_apis(tmp_path, monkeypatch, environment, "ahead")
    report = archive_info(environment)["collection"]["fdorg"]
    assert report["status"] == "complete" and report["requests"] == 2
    assert report["inserted"] == 1 + known
    database = work / "data/zucai.db"
    with sqlite3.connect(database) as con:
        stored = con.execute(
            "select match_id, status, substr(kickoff_utc, 1, 16) from matches "
            "where source='fdorg' order by match_id"
        ).fetchall()
        teams = con.execute(
            "select home_team_id, away_team_id from matches where match_id='fdorg:990001'"
        ).fetchone()
    assert stored == [("fdorg:990001", "finished", "2026-11-01T18:00")] + (
        [("fdorg:990003", "scheduled", "2026-11-11T20:00")] if known else []
    )
    corpus = load_corpus(database)
    schedule = known_schedule.MotivationSchedule(
        corpus._fixtures,
        read_league_zones(),
        {"fdorg:990003": "Regular Season - 12"},
        full_profile=True,
    )
    # A game two days out, as a forecast would ask about it.
    target = dict(
        match_id="target",
        league="英超",
        kickoff_utc=pd.Timestamp("2026-11-04T20:00:00Z"),
        home_id=teams[0],
        away_id=teams[1],
    )
    for side in ("home", "away"):
        upcoming = schedule.next_match(target, side, pd.Timestamp(CLOCK))
        if known:
            assert upcoming["match_id"] == "fdorg:990003" and upcoming["days"] == 7
        else:
            assert upcoming is None


def test_failed_look_ahead_leaves_the_usual_window_and_no_missed_date(
    environment, tmp_path, monkeypatch
):
    with responses.RequestsMock() as api:
        mock_apis(api, fail_ahead=True)
        work = run_apis(tmp_path, monkeypatch, environment, "ahead-down")
    report = archive_info(environment)["collection"]["fdorg"]
    assert report["status"] == "partial" and report["inserted"] == 1
    assert [error.split(":")[0] for error in report["errors"]] == ["2026-11-06"]
    assert read_missed_dates(work / "data") == {}
    assert archive_info(environment)["collection"]["apif"]["status"] == "complete"


def test_both_stored_pages_can_be_read_again(environment, tmp_path, monkeypatch):
    with responses.RequestsMock() as api:
        mock_apis(api, ahead=[game(990003, "2026-11-11T20:00:00Z", 12)])
        work = run_apis(tmp_path, monkeypatch, environment, "ahead-replay")
    pages = {
        json.loads(path.read_bytes())["url"].split("dateFrom=")[1][:10]: path
        for path in (work / "data/raw/football-data-org").rglob("*.meta.json")
    }
    assert sorted(pages) == ["2026-10-30", "2026-11-06"]

    def again(day, name="again", **change):
        path = pages[day]
        meta = json.loads(path.read_bytes()) | change
        path.write_text(json.dumps({key: value for key, value in meta.items() if value != "drop"}))
        return fetch_fdorg(
            competition=COMPETITION_CODES,
            days=3,
            raw_file=path.with_name(path.name.removesuffix(".meta.json")),
            db=tmp_path / name / "zucai.db",
            audit_dir=tmp_path / name,
        )

    assert again("2026-10-30")["inserted"] == again("2026-11-06")["inserted"] == 1
    # Pages stored before this change have no such field and keep reading as they did.
    assert again("2026-10-30", "older", window_ahead="drop")["inserted"] == 1
    with pytest.raises(ValueError, match="请求窗口"):
        again("2026-11-06", "older", window_ahead="drop")
    with pytest.raises(ValueError, match="往后多看"):
        again("2026-11-06", "bad", window_ahead=(DAY - timedelta(days=1)).isoformat())
```
