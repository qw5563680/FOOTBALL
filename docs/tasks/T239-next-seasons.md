# T239 明年的新赛季：积分表配置提前配好

## 来源

- 小毛病清单 C79（审查窗口 12-26 翻出来的，Claude 核过）。T225 第 7 小节也记着这一件，写明「配置本身另出单」，就是本单。
- 各联赛 2027 的规程是 Claude 12-26、12-27 查的公开网页，写在 [T239 出处表](T239-evidence.md)。行号对过主干 `e44777c7`。附一、附二 Claude 在主干的副本里断网试过。
- 按「上线前修」排，不插队。**开工要等所有者说「做 T239」。** 最早一个联赛（巴甲）2027-01-27 开踢，第一批 **01-20 以前**合并。

## 大白话

- 新模型看一场球，会算「这场对两队有多要紧」：争冠、争欧战名额、保级。这要先有积分榜。
- 积分榜怎么算，得有一张说明书：这个联赛这一季几支队、踢几轮、前几名有好处、最后几名降级。说明书是一季一季手写的。
- 中超、巴甲这样按自然年踢的联赛有 10 个，说明书只写到 2026。过了元旦，它们的新赛季没有说明书，程序就当「不知道」。
- 这张单先把已经公布规程的两个（巴甲、美职）写上。另外 8 个的规程还没公布，不猜，写清等什么、哪天以前补。再把「以后每年怎么加」定成规矩。

## 怎么交

- 实现：Codex。分支 `codex/T239-next-seasons`，从最新的主干开；一个 PR，标题 `【AI交接】T239: 2027 新赛季的积分表配置，第一批（巴甲、美职）`。
- 只动一份配置、一份文档和测试，不动程序、不动工作流文件，DeepSeek 能合，能整个退。
- 合并后**不派确认运行**：正式模型不读这份配置，眼下要预测的比赛里也没有这两季的。看下一班定时的就行。

## 写单时查过的三样

1. **会不会和别的单子改到同一个文件**：`data/model/league_zones.json` 只有 T215-2 也改（日职那一块，不挨着）。`docs/LEAGUE_TABLES.md`：T215-2 改第 22 行和「暂不配表的赛季」，[#546](https://github.com/qw5563680/FOOTBALL/pull/546) 在第 161 行后面加一行。`tests/test_t193_seasons.py`、`tests/test_t225_standings_probe.py`：T215-2 也改（见它的补正一第 4 条），T225-1 可能也动后一份。都是谁后合谁先把主干合进来。T225 单子里几处写「178 季」，指的是配置里的全部季：本单以后是 180 季，T215-2 再加一季是 181 季。
2. **数法**：一「季」就是配置里一个联赛的一个赛季名。
3. **拿不拿得到数据**：只用仓库里的文件，不联网、不用库。

## 现状（主干 `e44777c7`）

1. 配置 30 个联赛、178 季。中超、挪超、瑞超、挪甲、瑞典超甲、巴甲、韩职、芬超、韩职K2、美职这 10 个最新只到 2026；另外 20 个到 2627。`season_for`（`src/zucai/predict/seasons.py` 第 80 行）从 2027-01-01 起把这 10 个都算成 2027 赛季（Claude 试过）。
2. 没有配置就不建表：`src/zucai/predict/goal_pricing/league_standings.py` 第 695–699 行直接返回空，`t157_model.py` 第 156–162 行按「没有这一项」给数。不报错，预测照出，只是新一季少了这一项（读程序得出的）。
3. 谁读这份配置：新模型的附件（`t164_daily.py` 第 140 行；上线以前只在试算里算，每天那一班不算它）、体检（`health_check.py` 第 333 行）、两套回放（`t157_replay.py` 第 625 行、`t164_replay.py` 第 1081 行）、积分榜探路（`src/zucai/cloud_standings_probe.py` 第 65–95 行）。正式模型 `t148-v1` 不读，**每天的正式预测一个字不变**。新模型最后用不用积分榜，看最后一次回放选中哪一档。
4. 晚装几轮，差得不大：三项压力都乘着「这一季踢了几成」（第 321–325 行），头几轮接近 0。可新赛季一直不配，就一直没有。
5. 五条老测试写死了季数，加一季就不过（Claude 加上两季跑过，读这份配置的 25 个测试文件里只有这五条不过）：
   - `tests/test_t193_seasons.py` 第 107、108 行（`test_all_configured_seasons_have_valid_rules_and_sources`）；
   - `tests/test_t225_standings_probe.py` 第 105、109 行（`test_fixed_plan_is_exactly_configured_league_seasons`）、第 151 行（`test_every_requested_year_covers_the_season_and_offers_standings`）、第 170 行（`test_readback_resume_and_restore`）、第 417、420、424、425 行（`test_whole_plan_and_second_run_without_another_sports_request`）。
   - 第 151 行那条还拿一份 2026 年 11 月的接口目录样本，核每一季接口都有积分榜。样本里没有 2027 的季，所以 2027 年起的季不进这条。

## 范围

1. **配置**（`data/model/league_zones.json`）：照出处表「已经有出处的」加两季，`巴甲` `2027`、`美职` `2027`。字段的先后照同一个联赛 2026 那一季，文件的写法不变（缩进两格、中文不转码、末尾一个换行）。别的季一个字不动。
2. **新测试**照附二：
   - 配置里 2027 年起的季和出处表逐行相同，少一行、多一季、一个数不一样都不过；
   - 美职两个区的名单和 2026 一样；
   - 每一季拿合成的比分走一遍：每支队都踢过，表就建得出来；差一队没踢过，还没有表。
3. **老测试**只放宽上面五条里写死的季数，照附一。2021 到 2627 那 178 季照旧写死、照旧逐季核。
4. **文档**（`docs/LEAGUE_TABLES.md`）照附一：季数那一句、「无轮次」那一句、新加一节「每年加新赛季」。

参考改法是附一，参考测试是附二；不是必须照抄，做到上面四条就行。

## 后面几批（不在这个 PR 里）

| 批 | 联赛 | 最早开踢 | 最晚哪天装好 |
| --- | --- | --- | --- |
| 二 | 中超、韩职、韩职K2、挪超 | 02-26 | 02-20 |
| 三 | 芬超、挪甲、瑞超、瑞典超甲 | 04-02 | 03-28 |
| 四 | 跨年踢的 20 个联赛的 2728 季，加上改成跨年的美职 | 7 月中 | 07-05 |

- 每一批都一样：Claude 先把出处写进出处表，再照表加配置；第二、三批测试不用再改。到了日子规程还没公布的，那一个联赛单独往后放，不拖别的。
- **每一批多看一步：升上来的球队认不认得。** 开踢以前把升级的队列出来，哪几支库里没有、哪几支几个来源的名字没连上，交给队名那条线（T237）。没连上就是两支队：football-data 没登记过的名字，程序自己会建一支英文名的队（`src/zucai/sources/fd_ingest.py` 第 134–141 行），竞彩开售用的是中文名。积分表里多出一队，就停表，报「球队数超限」。瑞超的 812 已经在 T237 补充三里。
- **第四批要改一条测试**：积分榜探路一趟最多问 200 次（`cloud_standings_probe.py` 第 351、362 行，流程文件第 230–232 行）。第二、三批加完是 189 季（算上日职 `2026T`），第四批加完是 210 季，`test_whole_plan_and_second_run_without_another_sports_request` 一趟问不完，就不过了（审查窗口拿 208 季试过）。上限不用动，动了要改流程文件；真跑的时候已经取过的季接着用、不重问，也碰不到上限（读程序得出的，第 225–239、249 行）。把那条测试改成分两趟问完就行。
- 每一批由谁来提 PR，到时候请所有者定。
- **美职从 2027 年 7 月起改成跨年**：现在的赛季规则把它当自然年（`seasons.py` 第 12–26 行、`src/zucai/stats_link.py` 第 28–35 行），不改的话 7 月以后的比赛会和上半年的短赛季算成同一季。要等接口的目录列出 2027–28 那一季叫 2027 还是 2028（日职叫结束那年，日乙叫开始那年，猜不得），再另外出单，2027-07-01 以前装好。探路那张表按开始那年取年份（`cloud_standings_probe.py` 第 75 行），美职的 2728 会和 2027 撞成同一年，那张单里一起改。旧模型用的老规则冻结，不动。

## 不做

- 不改算积分榜的办法，不动别的季，不动 `league_adjustments.json`。
- 不配日职 `2026T`（归 T215-2）。
- 不另做「这一季没配」的提醒：T225-1 每周那份文件和日报那一行已经写了要报（T225 第 248、262 行，照 [#555](https://github.com/qw5563680/FOOTBALL/pull/555) 里的行号）。T225-1 装上以前，靠上面那张日子表和任务表。
- 接口把赛事改了名，整季刷新会停：归 T218-2 第 2 条。芬超改叫 Jalkapalloliiga 以后，要请所有者批准改 `data/api_football/leagues.json` 里登记的名字。

## 验收标准

甲、交审时（Codex）
1. 附二先在没改配置的主干上跑一遍（出处表已经在主干上）：4 条都不过；改了以后全过。
2. `pytest -q` 全绿；`ruff check src tests`、`ruff format --check src tests` 通过。PR 里贴 `git diff --stat`：一份配置、一份文档、两个老测试、一个新测试，没有别的。
3. 贴一句：配置里 2021 到 2627 那 178 季，改前改后逐季相同。

乙、合并前（核对窗口，断网）
1. 配置逐字段对出处表，出处表的两行对它写的网页。
2. 同一份库、同一个截点（2027-01-01 以前），体检 `--compare` 差 0 行；一批正式预测逐字节相同。

丙、合并后（Claude）
1. 下一班定时的：预测照出，日报照出。新模型上线以前每天不算，合并以后头一次试算（别的单子派的）顺带看一眼它的附件照出，不为本单另派。
2. 回执照下一班定时的发。巴甲第 2 轮踢完以后（2 月初）再看一眼体检第 9 项：没有停表，表建出来了，是 20 支队。专门看两支库里没有过的升班马：Novorizontino、Vila Nova（审查窗口在 6,701 支队里、Claude 在 12-22 早上的库里都没找到；另两支升班马 Juventude、Fortaleza 库里有）。这一眼记在任务表上。

## 以后要补（记进任务表）

- 第二、三、四批，和美职改跨年那张单，日子照上面。
- 以后每年 12 月、6 月各备一次下一季的出处，也写进任务表。
- **巴甲 01-27 开踢以前**，把 Novorizontino、Vila Nova 交给队名那条线：几个来源的名字先连上，免得一支队记成两支。
- 金泉尚武 2027 归联盟直管，可能改名：竞彩和接口出现新队名时，要留意是不是它。

## 试过的结果（Claude，断网，主干 `e44777c7` 的副本）

- 加上两季：读这份配置的 25 个测试文件里，不过的只有「现状」第 5 条那五条，照附一放宽以后全过；附二 4 条全过。
- 故意写错 7 处（名额、轮数、榜首算法、多配一季没出处的中超、两个区换一队、「无轮次」、出处），每一处都有一条测试抓到。
- 真库、整套测试是审查窗口跑的（12-27）：附二在没改的主干上 4 条全不过，装上附一全过；整套 9,277 过、0 不过、1 跳过（底子是主干加 T246 那处改法）；同一份库（数据 `da7b288d`，159,062 场，没带技术数据）、第 583 班那一批，体检改前改后 `--compare` 差 0 行。元旦以后体检会给美职 2027 多列 30 条「还没过赛季边界，名单上有、还没出现」，算「列出」、不算「要处理」（`manual_lists.py` 第 305–323 行），开踢以后自己没了。

## 附一：参考改法（197 行、8,771 字节，SHA-256 `7530b747428d904846a97b80893636f900987b31b4f470e7ab8ed4adf61cd638`，主干 `e44777c7` 上装得上）

```diff
diff --git a/data/model/league_zones.json b/data/model/league_zones.json
index a2c9d96..25e77d3 100644
--- a/data/model/league_zones.json
+++ b/data/model/league_zones.json
@@ -1624,6 +1624,17 @@
         "evidence": [
           "https://en.wikipedia.org/wiki/2026_Campeonato_Brasileiro_S%C3%A9rie_A"
         ]
+      },
+      "2027": {
+        "teams": 20,
+        "rounds": 38,
+        "europe_slots": 5,
+        "relegation_slots": 4,
+        "regular_only": true,
+        "europe_ceiling": 8,
+        "evidence": [
+          "https://en.wikipedia.org/wiki/2027_Campeonato_Brasileiro_S%C3%A9rie_A"
+        ]
       }
     },
     "韩职": {
@@ -2541,6 +2552,56 @@
           "https://en.wikipedia.org/wiki/2026_Major_League_Soccer_season",
           "https://en.wikipedia.org/wiki/2026_MLS_Cup_playoffs"
         ]
+      },
+      "2027": {
+        "teams": 30,
+        "rounds": 14,
+        "format": "conferences",
+        "leader": "league",
+        "members": [
+          [
+            "亚特联",
+            "夏洛特",
+            "芝加哥",
+            "辛辛那提",
+            "哥伦布",
+            "华盛顿",
+            "迈国际",
+            "蒙特利尔",
+            "纳什维尔",
+            "新英格兰",
+            "纽约城",
+            "纽约红牛",
+            "奥兰多",
+            "费城",
+            "多伦多"
+          ],
+          [
+            "奥斯汀",
+            "科罗拉多",
+            "达拉斯",
+            "休斯敦",
+            "洛城银河",
+            "洛杉矶",
+            "明尼苏达",
+            "波特兰",
+            "盐湖城",
+            "圣迭戈",
+            "圣何塞",
+            "西雅图",
+            "堪萨斯城",
+            "圣路易城",
+            "温哥华"
+          ]
+        ],
+        "europe_slots": 8,
+        "relegation_slots": 0,
+        "regular_only": true,
+        "europe_ceiling": 8,
+        "evidence": [
+          "https://en.wikipedia.org/wiki/2027_Major_League_Soccer_season",
+          "https://www.mlssoccer.com/news/2027-mls-sprint-season-what-to-know"
+        ]
       }
     }
   }
diff --git a/docs/LEAGUE_TABLES.md b/docs/LEAGUE_TABLES.md
index f64641c..ea17edb 100644
--- a/docs/LEAGUE_TABLES.md
+++ b/docs/LEAGUE_TABLES.md
@@ -19,9 +19,10 @@
 
 ## 如何读配置
 
-[积分配置](../data/model/league_zones.json) 覆盖 30 个联赛、178 季。双循环 142 季的依据见
+[积分配置](../data/model/league_zones.json) 覆盖 30 个联赛，2021 至 2627 共 178 季。双循环 142 季的依据见
 [T193 出处表](tasks/T193-evidence.md)及原有 15 季的配置。另有 36 季按
-[T196 出处表](tasks/T196-evidence.md)逐季填写。只用开季前已确定的规程，不能拿杯赛冠军、
+[T196 出处表](tasks/T196-evidence.md)逐季填写。2027 年起的季照
+[T239 出处表](tasks/T239-evidence.md)加。只用开季前已确定的规程，不能拿杯赛冠军、
 赛季末排名或开季后才公布的决定倒填名额。
 
 | 字段 | 含义 |
@@ -97,6 +98,16 @@ Conference League Play-offs - Final 等仍排除。
 `teams` 支。出现的球队不足时不给无轮次证明。一个俱乐部的不同身份分别计数，不在此处合并。
 本次新增的季仅美职和芬超开启无轮次证明。另开启英超、西甲、意甲、德甲、法甲、荷甲、葡超的 2122，
 英冠、法乙的 2122 至 2627，日职的 2021 至 2025 和 2627，挪超、瑞超、巴甲的 2021 至 2026，共 43 季。
+2027 年起的季看 T239 出处表「无轮次」那一栏。
+
+## 每年加新赛季
+
+配置一季一季手写。新的一季没配，那个联赛就不建表，积分形势按没有数据算。
+
+- 按自然年踢的联赛（中超、挪超、瑞超、挪甲、瑞典超甲、巴甲、韩职、芬超、韩职K2）从上一年 12 月起备下一季。
+- 跨年踢的联赛从 6 月起备下一季。美职 2027 年 7 月起也改成跨年。
+- 都在那个联赛开踢以前配好。先把出处一季一行写进 [T239 出处表](tasks/T239-evidence.md)，再照表加配置，测试逐行核对。
+  规程没公布的不猜，留在那张表「还没配的」里等。
 
 ## 官方调整清单
 
diff --git a/tests/test_t193_seasons.py b/tests/test_t193_seasons.py
index 85e0a2a..3874afa 100644
--- a/tests/test_t193_seasons.py
+++ b/tests/test_t193_seasons.py
@@ -104,8 +104,10 @@ def test_round_classification(labels, expected):
 
 def test_all_configured_seasons_have_valid_rules_and_sources():
     zones = read_league_zones()
-    assert len(zones) == 15 + 127 + 36
-    assert sum(z.format is None for z in zones.values()) == 15 + 127
+    # 2027 年起的季由 T239 的出处表和它自己的测试管。
+    first = [z for key, z in zones.items() if seasons.season_bounds(*key[::-1])[0].year < 2027]
+    assert len(first) == 15 + 127 + 36
+    assert sum(z.format is None for z in first) == 15 + 127
     for (league, season), zone in zones.items():
         low, high = seasons.season_bounds(season, league)
         assert low < high and seasons.season_for(low, league) == season
diff --git a/tests/test_t225_standings_probe.py b/tests/test_t225_standings_probe.py
index b12032f..eec522e 100644
--- a/tests/test_t225_standings_probe.py
+++ b/tests/test_t225_standings_probe.py
@@ -102,11 +102,11 @@ def env(tmp_path, monkeypatch):
 def test_fixed_plan_is_exactly_configured_league_seasons():
     rows = probe.season_plan()
     zones = json.loads(probe.ZONES.read_bytes())["leagues"]
-    assert len(rows) == 178 and len(probe.LEAGUES) == 30
+    assert len(rows) == sum(map(len, zones.values())) and len(probe.LEAGUES) == 30
     assert {(r["league"], r["season"]) for r in rows} == {
         (name, season) for name, seasons in zones.items() for season in seasons
     }
-    assert len({(r["league_id"], r["year"]) for r in rows}) == 178
+    assert len({(r["league_id"], r["year"]) for r in rows}) == len(rows)
     assert {r["league_id"] for r in rows} == {
         39,
         40,
@@ -147,7 +147,10 @@ def test_fixed_plan_is_exactly_configured_league_seasons():
 def test_every_requested_year_covers_the_season_and_offers_standings():
     catalogue = json.loads((FIXTURES / "t225/catalogue-seasons.json").read_bytes())
     assert catalogue["columns"] == ["year", "start", "end", "coverage.standings"]
-    rows = probe.season_plan()
+    # 目录样本是 2026 年 11 月的原件，没有 2027 年起的季。
+    rows = [
+        r for r in probe.season_plan() if season_bounds(r["season"], r["league"])[0].year < 2027
+    ]
     assert len(rows) == 178
     assert set(catalogue["leagues"]) == {str(r["league_id"]) for r in rows}
     for row in rows:
@@ -167,7 +170,7 @@ def test_readback_resume_and_restore(env, tmp_path):
         http.get(FIRST, body=body("single"))
         report = env.run("one", "--max-requests", "1")
         assert report["requests"] == len(http.calls) == 1
-        assert report["counts"] == {"complete": 1, "pending": 177}
+        assert report["counts"] == {"complete": 1, "pending": len(probe.season_plan()) - 1}
         first = report["seasons"][0]
         assert all("max_requests" in r["reason"] for r in report["seasons"][1:])
         assert first["table_count"] == 1
@@ -391,6 +394,7 @@ def test_no_overrides(env, args):
 
 def test_whole_plan_and_second_run_without_another_sports_request(env):
     leagues = {code: (country, name) for code, country, name in probe.LEAGUES.values()}
+    total = len(probe.season_plan())
     requested = []
 
     def reply(request):
@@ -414,15 +418,15 @@ def test_whole_plan_and_second_run_without_another_sports_request(env):
             "GET", re.compile(r"^https://v3\.football\.api-sports\.io/standings\?"), callback=reply
         )
         report = env.run("all")
-        assert report["requests"] == len(set(requested)) == 178
+        assert report["requests"] == len(set(requested)) == total
         assert (98, 2027) in requested and (98, 2026) not in requested
         assert (99, 2026) in requested
-        assert report["counts"] == {"complete": 178}
+        assert report["counts"] == {"complete": total}
         assert env.summary.stat().st_size < 1024 * 1024
         assert "美职 2026 253 USA Major League Soccer" in env.summary.read_text()
         again = env.run("allagain")
-        assert again["requests"] == 0 and again["counts"] == {"reused": 178}
-        assert len(http.calls) == 178 and len(env.release.downloads) == 2
+        assert again["requests"] == 0 and again["counts"] == {"reused": total}
+        assert len(http.calls) == total and len(env.release.downloads) == 2
 
 
 def test_recheck_each_member_and_rebuild_from_originals(env):
```

## 附二：参考测试 `tests/test_t239_new_seasons.py`（92 行、3,880 字节，SHA-256 `e54f9bb56c4483c4245b80bdb3dae0469cdf40d449806a2f46f8f1ccbeb0207b`）

```python
"""2027 年起的新赛季（T239）：配置和出处表逐行相同，开踢以后建得出积分表。"""

from itertools import pairwise
from pathlib import Path

import pandas as pd
import pytest

from zucai.predict.goal_pricing.league_standings import LeagueTables, read_league_zones
from zucai.predict.seasons import season_bounds

SHEET = Path(__file__).resolve().parents[1] / "docs/tasks/T239-evidence.md"
FORMATS = {"双循环": None, "固定场数": "fixed", "分段": "split", "分区": "conferences"}


def _sheet():
    lines = SHEET.read_text(encoding="utf-8").splitlines()
    rows = [[cell.strip() for cell in line.split("|")[1:-1]] for line in lines]
    return [row for row in rows if len(row) == 11 and row[1].isdigit()]


def test_new_seasons_equal_the_evidence_sheet():
    zones = read_league_zones()
    rows = _sheet()
    assert sorted((row[0], row[1]) for row in rows) == sorted(
        (league, season)
        for league, season in zones
        if season_bounds(season, league)[0].year >= 2027
    )
    for league, season, *numbers, regular_only, evidence, _ in rows:
        zone = zones[league, season]
        teams, rounds, layout, slots, ceiling, relegation = numbers
        assert (zone.teams, zone.rounds) == (int(teams), int(rounds))
        assert zone.format == FORMATS[layout]
        assert (zone.europe_slots, zone.europe_ceiling) == (int(slots), int(ceiling))
        assert zone.relegation_slots == int(relegation)
        assert zone.regular_only is {"是": True, "否": False}[regular_only]
        assert zone.evidence == tuple(url.strip() for url in evidence.split("；"))


def test_short_american_season_keeps_the_two_conferences():
    zones = read_league_zones()
    assert zones["美职", "2027"].members == zones["美职", "2026"].members
    assert zones["美职", "2027"].leader == "league"


@pytest.mark.parametrize("row", _sheet(), ids=lambda row: "-".join(row[:2]))
def test_table_forms_as_soon_as_every_team_has_played(row):
    league, season = row[:2]
    zone = read_league_zones()[league, season]
    start, end = season_bounds(season, league)
    groups = zone.members or (tuple(f"合成{i}队" for i in range(1, zone.teams + 1)),)
    ids = {name: i for i, name in enumerate((n for group in groups for n in group), 1)}
    games = []
    for group in groups:
        for day, (home, away) in enumerate(pairwise(group), 60):
            kickoff = start + pd.Timedelta(days=day)
            games.append(
                dict(
                    match_id=f"apif:{ids[home]}",
                    league=league,
                    kickoff_utc=kickoff,
                    available_utc=kickoff + pd.Timedelta(hours=3),
                    round_name=f"Regular Season - {day - 59}",
                    home=home,
                    away=away,
                    home_id=ids[home],
                    away_id=ids[away],
                    home_goals=1,
                    away_goals=0,
                )
            )
    first, third = groups[0][0], groups[0][2]
    kickoff = start + pd.Timedelta(days=120)
    assert kickoff < end
    target = dict(
        match_id="apif:9999",
        league=league,
        kickoff_utc=kickoff,
        round_name="Regular Season - 5",
        home_id=ids[first],
        away_id=ids[third],
    )
    tables = LeagueTables(games, {(league, season): zone})
    for side, played in (("home", 1), ("away", 2)):
        value = tables.context(target, side, kickoff)
        assert (value["played"], value["remaining"]) == (played, zone.rounds - played)
        assert value["season_progress"] == played / zone.rounds
        assert (value["relegation_pressure"] is None) is (zone.relegation_slots == 0)
    # 差一队没踢过就还没有表。
    tables = LeagueTables(games[:-1], {(league, season): zone})
    assert tables.context(target, "home", kickoff) is None
```
