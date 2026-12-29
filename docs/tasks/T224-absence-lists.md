# T224 缺阵名单：接口有的，都拿回来

## 来源

- 所有者 12-28 21:18 点头开工的「新模型先加哪些数据」里头一样：**谁缺阵**。当时给所有者看的是：「还要补一点的：谁缺阵、谁首发、裁判是谁。有四十来个赛事接口不给缺阵，只能空着。」这四十来个赛事的名字随后也列了，说明白了不是补齐，只是把接口有的都拿回来。点的是开工，不包括合并、安装，也不包括花钱；这一张要问的次数都在现在的套餐里。
- [T263](T263-in-store-inputs-for-new-model.md) 那张「点名的每一样落在哪里」的表，头一行「往年缺的几十个赛季另外补问」，就是这一张。

## 大白话

- 接口一个赛事、一个赛季给一整页「谁缺阵」，问一次拿一页。登记过的赛事里，能拿的还差 39 页；以后新加的国内联赛还有 42 页。
- 39 页里有 24 页，现在的程序就能问。
- 葡超、日职、中超、韩职、欧协联去年那一季，**接口有，我们的程序以前把它们整个记成「没有」，没去问**。改一行就能问，只问 5 次。
- **拿回来的几乎都是往年的名单**，用处是让模型把「少了主力差多少」学得更准：现在只有十来个赛事的名单可学。今天的比赛谁缺阵，这一张帮不上多少：眼下这一季接口给名单的，新添的只有三个：英冠、英甲（跟着 T256、T218-2 来），以后再加上土超（跟着 T197-2 来）；葡超、日职、中超、韩职、欧协联这一季接口不给，照旧靠联网查的那一份（T143）。
- 它帮我们比赔率多知道什么：缺一个主力，这支队到底差多少。

## 还差哪些、怎么拿

| 怎么拿 | 几页 | 哪些 |
| --- | ---: | --- |
| **甲、现在就能问** | 24 | 俄超 2022、2023、2024、2025；世预赛欧洲区 2024；世界杯 2026；下面 18 个赛事的 2025：解放者杯、亚冠精英、英甲、英联赛杯、英社区盾、德乙、德丙、德国杯、德超杯、荷乙、日乙、日天皇杯、挪甲、瑞典超甲、芬超、韩职K2、沙职、欧超杯 |
| **乙、程序先放开，再问** | 5 | 葡超、日职、中超、韩职、欧协联 2025 |
| **丙、跟着 T256 第二步** | 9 | 英冠 2023、2024、2025、2026；法乙 2023、2025；巴甲 2024、2025、2026 |
| **丁、跟着 T218-2** | 1 | 英甲 2026：11 月的目录写没有，12-26 的目录写有了。每周自己重读目录以后会自己问 |
| **戊、跟着 T197-2 第五步** | 42 | 新加的国内联赛里，有球队统计的 65 个赛事，39 个有名单；只有土超从 2023 到眼下这一季都有，别的都只有 2025 那一季。那一步只会问眼下的赛季，往年的要另派一次 |

年份照接口的叫法：跨年的联赛，2025 就是 2025-26 那一季。

**乙为什么被拦着**：11 月 4 日试问的时候（T30），这五个联赛问的是 2022、2024、2026 三个赛季，都是空的，就把它们所有赛季都记成「不给」。接口自己的目录写着 2025 有，那一季当时没问。12 月 12 日又探过一回，2025 五个都有：日职 347 条、中超 140、韩职 137、葡超 77、欧协联 2；2023 五个都空，和目录一样（`state/audit/apif_stats_probes.csv`，运行 48934894008）。那条规矩去掉、照目录逐季问就行：别的赛季目录都写着没有，照旧不问。欧协联那一页只有 2 条，拿回来几乎没有用，照实写。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**：
   - [T218-2](T218-2-weekly-season-directory.md) 早写了要拿掉同一条规矩、重写同一条测试。**由这一张先做**，那一张的补正三改了口：装它的时候主干上已经没有那一条，就不再动。万一那一张先合，这一张的范围一只剩第 2 条、第 4 条和新加的测试。
   - #572 也改 `tests/test_t139_stats_scope.py` 一行，不是同一行，贴得上。
   - **#579 和附一在 `docs/DATA_SOURCES.md` 第 1441 行那里真撞**：它把那一段的头一句改了。谁后合并谁并主干，两边的字都留。
   - `src/zucai/stats_availability.py` 没有别的单子动。
2. **数法**：上表照数据提交 `9956d7bfe3d9f9520ddf2793d1838e60e117d551`（12-29 13:47）和主干 `344f80f0467649a6bebaf7774aeef5025809ee9f` 的程序，把登记过的技术数据赛事、2022 到 2026 每一季，拿程序自己的 `due`、`unsupported` 过了一遍（脚本 `trial-scripts/T224/sim.py`）。丙照 #572 的程序数，丁、戊对的是 12-26 的目录。
   没算在里面的两个：英冠 2022（目录写有；那一季的赛程页没要，拿回来也挂不上比赛）；2027 年 21 岁以下欧锦赛预选赛（目录写有；这个赛事没登记）。
3. **实现者拿不拿得到同一份数据**：测试只用仓库里的目录，不用真库。

## 范围

### 一、程序（乙，Codex 做）

1. `data/api_football/stats_coverage.json`：去掉 `injuries` 那一条（五个联赛、全部赛季）。球员页的三条不动。
2. `src/zucai/stats_availability.py`：去掉汇总里写死的两格，`empty_interface_leagues` 和 `empty_interface_basis`。程序里没有别处读它们；欧冠、欧罗巴早就有名单，那份名单本来就不准了。
3. `tests/test_t139_stats_scope.py`：原来那条「日职 2025 不许问」改成「日职 2024 不许问，因为目录写没有」；新加一条：五个联赛 2022 到 2026，只有 2025 能问。
4. `docs/DATA_SOURCES.md` 两处照实改。

### 二、问（核对窗口派）

三次都是 `operation=stats-backfill`、`endpoints=injuries`、`resume=true`。**每一次都要所有者先开口说问**：它往库里加东西，每天的正式预测跟着动，拿回来的又退不回去（`AGENTS.md`：所有者没开口，不触发会改数据的运行）。第二次、第三次可以写进那一次请所有者点头合并的话里一起问。派之前、派之后都看队列；有合并等着确认的时候不派，等那一班确认完。

| 哪一次 | 什么时候 | `leagues` | `seasons` | `max_requests` | 该发几次 |
| --- | --- | --- | --- | ---: | ---: |
| 第一次（甲） | 所有者说「问」以后。不等这一张的程序；放在下一轮合并装完、确认完以后，单独问一句 | `1,13,17,32,41,48,79,80,81,89,99,102,104,114,235,244,293,307,528,529,531` | `2022-2026` | 40 | 25：24 页新的，外加俄超 2026 再问一遍（每天那一步已经在问，记法不一样，多问一次不碍事） |
| 第二次（乙） | 所有者说「问」，并且下面那个 PR 合并、确认完以后 | `94,98,169,292,848` | `2025` | 10 | 5 |
| 第三次（戊） | 所有者说「问」，并且 T197-2 第五步的数据 PR 合并、确认完以后 | `42,106,128,136,141,144,172,179,197,203,207,210,218,239,252,261,262,265,270,274,283,288,301,305,315,318,327,332,333,345,357,365,371,373,383,389,404,406,479` | `2023-2026` | 60 | 42 上下（那时候每天那一步可能已经问过几页，派以前拿脚本再数一遍） |

## 不做

- 不改名单怎么进模型。老比赛事后补回来的名单，照现在的规矩只当训练，不当「当时就知道」；大考里另有一节只给看（[T259](T259-later-absence-row.md)）。
- 不给每天的运行加请求：每天那一步只问眼下的赛季；这五个联赛眼下的赛季目录写着没有，照旧不问。
- 接口从来没有的四十来个赛事，不找别的来源。

## 怎么交

- 分支 `codex/T224-absence-lists`；PR 标题 `【AI交接】T224: 缺阵名单，照接口的目录逐季问`。一个 PR，不等别的单子。**开工要等所有者点头**：先用大白话讲，和 T263-1 一起问。
- 不改工作流文件，DeepSeek 能合。合并后派一班 `operation=daily`。
- **程序能整张退，名单退不回去**：退了程序只是以后不问；已经问回来的名单留在库里，正式模型从那一班起一直拿它学。所以每一次问都要所有者先开口。
- **每次问完，每天的正式预测都会动一点**：正式模型学「少几个人」，用的是所有有名单的老比赛。动多少，问之前量不了，但不会大：现在这一层平均只让主胜动 0.25 个点，最多 0.84 个点（审查窗口 12-29 数的，12-06 以来 184 场）。审查窗口又照占多少训练权重推了一个数：有名单的比赛现在占 9.4% 上下，第一次再添 8.1%（4,914 场），第二次再添 2.6%（1,567 场），都按整季都有名单算，是上限；这一层会变成现在的 1.7 倍、1.9 倍上下，每场主胜再动 0.2 个点左右，最多 0.6 个点上下。是推的，没量过。每次问完，核对窗口拿前后两班的同场比一次，单场超过 0.5 个点的列给 Claude。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附一的测试过；`pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。
2. 除了范围一之 3 写的那一条，老测试一条不用改。

### 乙、合并前（核对窗口）

1. 拿最新存档断网数：第二次那一组参数，程序要问的正好是 5 页；第一次那一组和上表一样，已经问过的不算。
2. 每天那一步要问哪几页，改前改后一样。

### 丙、问完以后（Claude）

1. 每一页：回了几条、几场，挂上几场，没挂上的为什么。空页照实写「目录写有，实际没给」。
2. 有名单的比赛多了几场，按赛事列；训练里有名单的行占几成。
3. 同场比较的结果；确认运行正常；发回执。

## 以后要补

- 目录以后哪一季从「没有」变成「有」：T218-2 装上以后，每周自己重读目录，会自己问。
- 2021 年以前的不问：技术数据从 2022 年起收。
- **杯赛头一回有名单，新模型容易学歪**：这批里有解放者杯、亚冠精英、德国杯这些头一回有名单的杯赛。杯赛的名单少，让它们自己学「少了主力差多少」，个别场会一下子动十几个点。[T263-1](T263-in-store-inputs-for-new-model.md) 的第五样让杯赛借联赛学到的数，要赶在大考以前和这批名单一起在。

## 附一：参考改法

底子是主干 `344f80f0467649a6bebaf7774aeef5025809ee9f`，`git apply` 直接贴得上。原文 77 行，SHA-256：

`20ecc2bf59698c9bb848e9050a048b51672e22ff4ab4a16a04d90885cd525316`

`ruff check`、`ruff format --check` 通过。新测试 5 条；碰得到缺阵名单的 84 份测试文件一共 1,455 条，没过的 0。

```diff
diff --git a/data/api_football/stats_coverage.json b/data/api_football/stats_coverage.json
index 7418078..8911164 100644
--- a/data/api_football/stats_coverage.json
+++ b/data/api_football/stats_coverage.json
@@ -3,7 +3,6 @@
   "unsupported": [
     {"endpoint": "fixtures/players", "leagues": [3, 848], "seasons": "all", "stage": "qualification"},
     {"endpoint": "fixtures/players", "leagues": [244], "seasons": [2022, 2024], "stage": "all"},
-    {"endpoint": "fixtures/players", "leagues": [292], "seasons": [2024], "stage": "all"},
-    {"endpoint": "injuries", "leagues": [98, 292, 169, 94, 848], "seasons": "all", "stage": "all"}
+    {"endpoint": "fixtures/players", "leagues": [292], "seasons": [2024], "stage": "all"}
   ]
 }
diff --git a/docs/DATA_SOURCES.md b/docs/DATA_SOURCES.md
index eb3ce96..c642b23 100644
--- a/docs/DATA_SOURCES.md
+++ b/docs/DATA_SOURCES.md
@@ -1175,7 +1175,7 @@ Actions 按赛事×季×端点汇总抽样数、有效响应数、有效率、
 | `fixtures/events` | 54/54 联赛季 + 欧战联赛阶段有数据：`time.elapsed/extra`、`type`（Goal / Card / subst / Var，偶见 null）、`detail`、team、player、assist。场外的牌可给负分钟，见下文 T223 |
 | `fixtures/lineups` | 全部有数据：formation、coach、startXI / substitutes（player.id/name/number/pos/grid）；赛后抓取不证明赛前已知 |
 | `fixtures/players` | 国内 15 联赛有（games.minutes/rating/position、shots、passes、tackles、duels、dribbles、fouls、cards、penalty）；欧罗巴 / 欧协联**联赛阶段有、资格赛没有**；芬超 2022/2024、韩职 2024 为空 |
-| `injuries?league&season` | 每季一页 200–6000 条，`player.type`（Missing Fixture / Questionable）、`player.reason`、`fixture.id/date`、team；日职、韩职、中超、葡超、欧协联三季为空 |
+| `injuries?league&season` | 每季一页 200–6000 条，`player.type`（Missing Fixture / Questionable）、`player.reason`、`fixture.id/date`、team；日职、韩职、中超、葡超、欧协联三季为空（问的是 2022、2024、2026；接口目录写着 2025 有，T224 起照目录逐季问） |
 | 欧战资格赛 | statistics 为空或仅牌数、players 为空；联赛阶段完整（欧罗巴 AC米兰–本菲卡 xG 0.96 / 0.64） |
 | 欧冠（apif 联赛 2） | 本任务只读元数据（coverage 全 true），联赛阶段未探测 |
 
@@ -1441,7 +1441,7 @@ T139 使用已存档的 API-Football `/leagues` 全量目录，原件路径为
 仓库的 `data/api_football/season_coverage.json` 是登记赛事各供应商赛季的裁剪结果，本版 SHA256 为
 `c9df7a7f96b023a3861b8b3f659533dd3de31596f973a61134b55d94456bcb35`。重建命令及原始证据见[覆盖表说明](../data/api_football/README.md)。
 T219 每日采集和日报后补采按场批量请求时，同场四项只看实际权限拒绝。独立作业和每日班的赛前首发也一样。
-T30 实测名单、目录标「不提供」、同赛事同季同端点连续 10 场「实测为空」只拦手动逐项补采。伤停仍单独按原名单和目录筛选。
+T30 实测名单、目录标「不提供」、同赛事同季同端点连续 10 场「实测为空」只拦手动逐项补采。伤停照目录逐季筛选（T224 起；原来五个联赛整个不问）。
 首发中只有球队信息、没有首发和替补两栏表示没给阵容。有首发而无替补栏时按替补 0 人读取。
 有替补栏却无首发栏，或任一栏不是名单时，整份拒收并记审计。赛前采全仍须双方各有 11 名首发。
 技术采集继续沿用既有路径、robots 证据、限速与正式凭据使用规则。
diff --git a/src/zucai/stats_availability.py b/src/zucai/stats_availability.py
index 615e59f..e167b57 100644
--- a/src/zucai/stats_availability.py
+++ b/src/zucai/stats_availability.py
@@ -58,8 +58,6 @@ def annotate_coverage(coverage, database):
             captured_rows=sum(r["captured_rows"] for r in injury_groups),
             backfilled_rows=sum(r["backfilled_rows"] for r in injury_groups),
             rows=injury_groups,
-            empty_interface_leagues=["日职", "韩职", "中超", "葡超", "欧冠", "欧罗巴", "欧协联"],
-            empty_interface_basis="DATA_SOURCES T30/T38 已归档实测；非本次新增探测",
         )
     coverage["availability_basis_counts"] = dict(sorted(totals.items()))
     coverage["availability_rows"] = [
diff --git a/tests/test_t139_stats_scope.py b/tests/test_t139_stats_scope.py
index 8073a9e..2623297 100644
--- a/tests/test_t139_stats_scope.py
+++ b/tests/test_t139_stats_scope.py
@@ -45,8 +45,8 @@ def test_new_injury_scope_and_legacy_detail_request(tmp_path, monkeypatch):
         source.fetch("injuries", league_id=79, season=2025)
         # T30's established technical route remains available despite the historical catalogue flag.
         source.fetch("statistics", league_id=244, season=2024, fixture_id="102")
-        with pytest.raises(ValueError, match="T30 实测 unsupported"):
-            source.fetch("injuries", league_id=98, season=2025)
+        with pytest.raises(ValueError, match="目录标注不提供"):
+            source.fetch("injuries", league_id=98, season=2024)
         assert len(http.calls) == source.request_count == 2
 
 
@@ -60,6 +60,13 @@ def test_catalogue_keeps_season_ranges_and_t30_rules_separate():
     assert unsupported_reason(3, 2025, "players", round_name="League Stage") is None
 
 
+@pytest.mark.parametrize("league_id", [94, 98, 169, 292, 848])
+def test_absence_pages_follow_the_catalogue_season_by_season(league_id):
+    # T30 only asked 2022, 2024 and 2026; the provider's own list has 2025.
+    asked = {year: unsupported_reason(league_id, year, "injuries") for year in range(2022, 2027)}
+    assert asked == dict.fromkeys(range(2022, 2027), "目录标注不提供") | {2025: None}
+
+
 def test_tail_preflight_rechecks_after_pacing_without_charging(tmp_path, monkeypatch):
     source, clock, runtime = client(tmp_path, monkeypatch)
     cutoff = clock.now() + timedelta(seconds=20)
```
