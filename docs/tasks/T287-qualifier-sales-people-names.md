# T287 两处小修：竞彩卖「世预赛」整页存不进；球队改了官方名，人员记录照样归得上队

## 来源

- 审查窗口 01-01 量到的一处老毛病（[#228 的评论 8266521105](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8266521105) ）：竞彩把世界杯预选赛都卖成「世预赛」，程序不认这个叫法。改法和 7 条测试是它写的，Claude 照原样核过。
- Claude 01-01 装队名大单（T237-3）以前量到的一处（[#646 的评论 8269165282](https://github.com/qw5563680/FOOTBALL/pull/646#issuecomment-8269165282) 后半段）：球队改了官方名以后，人员记录（阵容名单、转会、教练）认不出是哪支队。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它让竞彩一卖世界杯预选赛，在售赛程不会整页存不进。

每天的预测一个数不变，不问接口，不花钱，不碰 `data/`。

## 大白话

1. **竞彩卖世界杯预选赛，赛事名只写「世预赛」；程序只认接口那边的四个叫法（世预赛亚洲区、南美区、欧洲区、洲际附加赛）。** 一页在售赛程里，只要有一场「世预赛」里有已经定过名的国家队（今天库里有 16 支，全是亚洲的：也门、伊拉克、伊朗、卡塔尔、印尼、叙利亚、吉尔吉斯、巴勒斯坦、朝鲜、沙特、泰国、科威特、约旦、越南、阿曼、阿联酋；队名大单第二张装上以后再多 54 支），整页一场都存不进，这一场停售以前每一趟都这样：新开售的比赛、新赔率全进不来。库里现在一场竞彩「世预赛」都没有，眼下碰不到；媒体写 2030 年世界杯亚洲区预选赛 2027-03-25 开踢（没拿官方的核），亚洲区开踢以前一定要装上。改两处：认「世预赛」这个叫法；对接口那一场的时候，「世预赛」对得上接口名以「世预赛」开头的赛事，对上以后预测用接口那一场的赛事名。只改头一处不够：存得进来，可是模型没学过「世预赛」这个名字，那一场出不了预测。
2. **球队改了官方名，人员记录认不出是哪支队。** 认队的时候，拿批准条目里写的队名去比球队现在的名字，球队留着的旧名不算。队名大单第一张（#646）把 56 家的英文名换成中文名；换完到第二张装上以前，31 家球队的 17,948 行次人员记录暂时归不上队，第二张装上就全回来。读这个归属的只有两条手工核对的命令（`python -m zucai.identity_people_check`、`python -m zucai.stats_people_report`），模型和每天的链都不读，所以不挡队名大单。改成旧名也算，以后再有球队改名就不会掉。

## 怎么交

- 做的人：Codex，**Football 开发1.1**。分支 `codex/T287-qualifier-sales-people-names`，一个 PR，标题 `【AI交接】T287: 竞彩「世预赛」存得进、对得上；球队改名以后人员记录照样归队`。
- 审查：DeepSeek；合并前核对：核对窗口。不改工作流文件，不碰 `data/`，能整个退回。
- 要改的文件：`src/zucai/national_team_scope.py`、`src/zucai/national_match_links.py`、`src/zucai/stats_people_identity.py`，`docs/ARCHITECTURE.md` 两处；新测试两份 `tests/test_t237_world_cup_sales.py`、`tests/test_t287_people_after_rename.py`。旧测试一条不改。
- 合并以后不单独派确认运行：库里没有竞彩「世预赛」，出预测的路上今天走不到这两处。有挨着合的，跟那一班共用；没有，就看头一班定时的链（验收丙）。
- 随时可以做，和开着的 PR 都不撞（见「写单时查过的三样」）。大考的试跑和真跑中间别合。

## 现状（主干 `60c030241c381b3e5184f54be2eedbded8122332`）

1. `src/zucai/national_team_scope.py` 第 52–54 行 `jc_national_competitions()` 是「国际赛」加接口那边各个国家队赛事的名字，没有「世预赛」。
2. `src/zucai/sources/sporttery_aliases.py` 第 99–106 行：已经定过名的成年男子国家队，出现在这张清单以外的赛事里，报「竞彩队名或赛事与已定名的成年男子国家队不符」。`src/zucai/sources/sporttery.py` 第 418 行起的 `save_schedule` 不接这个错，整页退回。
3. `src/zucai/national_match_links.py` 第 33–34 行 `compatible_national_league`：竞彩那边只认「国际赛」和跟接口一模一样的名字；见到「世预赛」，第 110 行报「国家队竞彩候选的主客或赛事不一致」。
4. `src/zucai/predict/goal_pricing/daily.py` 第 203 行：没学过的赛事名不出预测（`competition_not_in_training`）。`src/zucai/predict/goal_pricing/national_targets.py` 第 16 行也只认清单里的赛事名。所以竞彩那一场必须对上接口那一场。
5. `src/zucai/stats_people_identity.py` 第 287 行起的 `_valid_targets`，第 294 行 `labels = {name, jc[1]} if jc else {name}`：只有球队现在的名字（和竞彩定的名）算数，球队留着的旧名不算。
6. 十四场那边的名单（`src/zucai/sources/sporttery_aliases.py` 第 20 行）本来就有「世预赛」，不用改。

体检有关的数（01-01 04:52 的数据，Claude 数的）：库里竞彩「世预赛」0 场；接口「世预赛亚洲区」684 场、「世预赛南美区」270 场、「世预赛欧洲区」741 场、「世预赛洲际附加赛」14 场。改完这几个数不许变，体检别的数也一个不许变。

## 范围（参考改法见附一，可以直接用）

1. `jc_national_competitions()` 加「世预赛」。
2. `compatible_national_league`：接口那一场的赛事名以「世预赛」开头的，竞彩那边写「国际赛」「世预赛」或者跟接口一模一样，都算对得上；别的赛事照旧，只认「国际赛」和一模一样的名字。
3. `_valid_targets`：球队留着的旧名（`self.teams[current]` 的第二项）也算进 `labels`。
4. `docs/ARCHITECTURE.md` 两处各加一句，照附一。
5. 新测试两份照附一，一个字不改。旧测试一条不改。

## 不做

- 不改在售那一页「一场对不上、整页退回」的规矩（见「以后要补」）。
- 不改老并队记录怎么核（`src/zucai/stats_scoped_identity.py`）：只有技术行还带着老编号的时候才去核，01-01 把 331 个分片逐行数过，这样的行是 0。
- 不碰 `data/` 里的任何名单，不改十四场那边的名单。
- 不碰模型、赔率；BET 保持禁用；开发环境不发真实请求。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**：参考改法和开着的 #629、#639、#642、#644、#646、#647、#648、#497 各并一遍，都不撞（`git merge-tree`，01-01 上午）。`docs/ARCHITECTURE.md` 和几张是同一份，不在同几行。
2. **数法**：人员记录的「行次」，是一行里每一个带球队的位置算一次：阵容名单、教练各一个；转会的转出、转入各算一个。
3. **实现者拿不拿得到数据**：测试用现有的样本就够，不用新样本。

## 验收标准

**甲、Codex 交审时**

1. 两份新测试贴改前、改后各一遍。Claude 跑的：程序没改、只放新测试的时候，12 条里 6 条不过（「世预赛」3 条、人员 3 条）；改完 12 条全过，连着旁边两份旧测试 `tests/test_t155_people_identity.py`、`tests/test_t160_jc_national_spellings.py` 一共 56 条全过。
2. 旧测试一条不改、全过。整套看自动检查；`ruff check src tests`、`ruff format --check src tests` 不报错。
3. 照附一原样贴的话，整棵树是 `f03faf9feea938398fb9779b958eb4c44a571ac1`（只在主干 `60c03024` 上成立；主干动了就不用对这个数）。

**乙、合并前核对（核对窗口，断网）**

1. 整套测试没过的 0。
2. 当天一批拿改前改后的程序各出一遍：正式预测、后台那份 `t164-pre` 逐字节一样。写明「每天的预测没变」。
3. 体检改前改后逐项一样。
4. 副本上真走一遍在售赛程（审查窗口在主干 `19805e86` 上走过，数见它的评论）：

   | 一页里有 | 改前存进库 | 改后存进库 |
   | --- | --- | --- |
   | 一场英超 | 1 场 | 1 场 |
   | 同一场英超，加「世预赛」伊拉克对玻利维亚 | 0 场，报错退回 | 2 场 |
   | 同一场英超，加「国际赛」伊拉克对玻利维亚 | 2 场 | 2 场 |

   再把一场「世预赛」伊拉克对阿联酋从头走到尾（接口那一场放在「世预赛亚洲区」；接口先到、竞彩先到两种次序都走）：改后存进、对上接口那一场、拿「世预赛亚洲区」去算、照常出预测。

   库里带改名记号的国家队逐支走一遍（一页里放一场英超，再加一场「世预赛」这支队对日本）：改前每支都整页退回，改后每页都存进 2 场。审查窗口和 Claude 各在 01-01 的库上走过，16 支，数一样；脚本在 [#649 的评论 8269780692](https://github.com/qw5563680/FOOTBALL/pull/649#issuecomment-8269780692) 末尾。
5. 人员记录，拿程序自己的 `annotate_team_ownership` 数（脚本 `trial-scripts/T287/people.py`、`pcmp.py`）：今天的库，改前改后归属一行不变（Claude 数的是 222,822 行次认得）；「第一张改完名、第二张还没装」的副本上，改前 31 家球队 17,948 行次归不上（阵容名单 1,727、转会转出 8,281、转入 7,594、教练 346），改后 0。第二张要是已经装上了，这一条用 #646 合并前核对时留下的副本；没有副本就写明「没数」，不挡。

**丙、合并以后（Claude）**

1. 头一班定时的链照常跑完，正式预测的场数、模型版本照旧。
2. 竞彩头一回真卖「世预赛」的时候看一眼：存进了、对上接口那一场、出了预测。到回执那天还没碰上，就写明「还没碰上」，不挡回执。

## 以后要补

- **在售那一页，一场对不上就整页退回。** 开奖那一页是只丢那一场、写进日报（`ResultRowsRejected`）。在售这一页要不要也改成只丢那一场、写进日报，Claude 读完程序另写一张；改了以后，再冒出没见过的赛事名就不会整页停。记进小毛病清单。
- **老并队记录遇到改过名的球队。** 今天用不上（带老编号的技术行是 0）。规矩：并队以后、技术数据重新存好以前，不改这次并队用到的队名和条目；以后每张改名、并队的数据 PR，合并前照 `trial-scripts/T288/rowsdiff.py` 把分片数一遍，带老编号的行得是 0。
- 另外几处顺手的小毛病（十四场报告里一句容易看错的原因、日报里磁盘那一行、证据的先后次序、一条会弄脏别的测试的测试、「马来（友谊赛）」这个写法）还没核完，下一张小修再收。

## 试过的

- 「世预赛」那一处：审查窗口的改法（99 行，SHA-256 `be1a2265393a5e2b4a0ab2702a4da9c40234cf2a1699162a3992abc8f05b8a25`）Claude 照原样贴在主干 `60c03024` 上，整棵树是 `c712942421329fc80e724058850f88884e81c096`，和它写的一样；7 条测试主干上 3 条不过，改后全过。它量的另外几个数 Claude 没重数：存着的官方开奖原件里「世预赛」57 场（2025-11-14 到 2026-04-01）；一年里官方 5,188 场走一遍，今天的库会报错 3 场，队名大单装上以后 6 场。
- 「世预赛」逐支走一遍：审查窗口的脚本（上面那条评论末尾，62 行），Claude 01-01 在主干 `60c03024` 和贴了附一的副本上各跑一遍，库是 01-01 04:52 那份数据还原的，断网：16 支（名字同上），主干 16 页都报「竞彩队名或赛事与已定名的成年男子国家队不符」整页退回，改后 16 页都存进 2 场。「第二张装上以后再多 54 支」是名单上成年国家队的条数，没在装好的库上走过。
- 人员那一处：Claude 拿真的人员分片数的。今天认得 222,822 行次；第一张改完名、第二张没装的时候少 17,948 行次、31 家；两张都装上以后少 0、新认得 163,636 行次。照本单改了以后：今天的数一个不变，第一张改完名的时候少 0。
- 没试过的：整套测试（看自动检查）；体检；当天一批的预测改前改后（归核对窗口）。

## 附一 参考改法（程序、文档、两份新测试；214 行，SHA-256 `9b7205b93b046b74057418bec8a6ce26c8e9cbed60649ea49503ba5dd8843f7b`）

贴在主干 `60c030241c381b3e5184f54be2eedbded8122332` 上，整棵树是 `f03faf9feea938398fb9779b958eb4c44a571ac1`。

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 7c5d8f1bd..48a6638d3 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -554,6 +554,7 @@ T160 允许在同一批准条目内加可选的 `other_jc_names` 字符串数组
 明确选择该赛事的并队操作可把已有占位行原地改名，保留球队行号、比赛、赛果及技术数据。内部标记保留该行原有的 APIF 编号，
 供其他成年男子国家队赛事恢复既有技术数据。启用新的赛事关联仍需该赛事批准。之后竞彩成年男子国家队比赛可用完全相同的中文名复用该行。
 竞彩入库先查原有赛事别名表，再在 `jc_national_competitions()` 清单内精确查生效条目的备用写法。
+清单里有竞彩的两个统称：「国际赛」和「世预赛」（T287）。竞彩把世界杯预选赛各大洲的场次都卖成「世预赛」；对接口那一场时，「世预赛」只对得上接口名以「世预赛」开头的赛事，对上以后预测用接口那一场的赛事名。
 两种批准对照有冲突时拒绝入库。命中备用写法时，按竞彩直接使用规范名的流程查找球队，已有球队行则复用，缺少时用规范名新建。
 无对照时沿用原来的普通队名解析。
 赛程和官方赛果保留原始写法，备用写法不写入全局球队别名，也不加入待核新队名队列。
@@ -886,6 +887,7 @@ T59 不加数据库表。新增可选的归档目录
 采集时的本地球队行号是快照。T155 的 `people_as_of` 先按截点确定可见记录，再按供应商和球队编号从所读库的比赛与并队审计解析当前归属。
 转会的转出和转入两侧独立处理。解析需有明确批准、适用赛事和唯一的当前球队。有日期范围的批准还要覆盖人员记录的有效日期。
 本地行号变化时，需同时有按赛事并队、普通并队或竞彩定名的已执行审计。原行号、快照键、原件哈希和可知时间按原样返回。
+T287：批准条目和并队审计里写的队名，是当前球队的现名或它留着的旧名（别名）就算同一支。球队改官方名时旧名留在别名里，改名前后的人员记录归属不变。
 无法确认时，当前行号留空并列出原因码和中文说明。对照报告仍按供应商球队编号计数，附带按原因汇总的待核记录数。
 读取可使用库旁清单校验过哈希的 `state/team_aliases/api_football.json`。旧归档用同版本代码的批准表并以库内证据核实。
 复核历史截点时，用 `--aliases` 指定随该库冻结的批准表。对照报告记录所用批准表的来源和 SHA256。模型读取范围由各项模型任务单单独审批。
diff --git a/src/zucai/national_match_links.py b/src/zucai/national_match_links.py
index e2a2d42a4..12c4fb684 100644
--- a/src/zucai/national_match_links.py
+++ b/src/zucai/national_match_links.py
@@ -31,7 +31,9 @@ def _utc(value):
 
 
 def compatible_national_league(jc, apif):
-    return apif in senior_competitions().values() and jc in {"国际赛", apif}
+    # The lottery sells every World Cup qualifier under one label.
+    generic = {"国际赛", "世预赛"} if apif.startswith("世预赛") else {"国际赛"}
+    return apif in senior_competitions().values() and jc in {*generic, apif}
 
 
 def current_national_pair(jc, apif, *, sides=("home_team_id", "away_team_id"), fixtures=()):
diff --git a/src/zucai/national_team_scope.py b/src/zucai/national_team_scope.py
index e68076b6f..13fb19127 100644
--- a/src/zucai/national_team_scope.py
+++ b/src/zucai/national_team_scope.py
@@ -51,7 +51,7 @@ def official_competitions():
 
 def jc_national_competitions():
     """Exact JC labels, including the generic senior international sale category."""
-    return frozenset({"国际赛", *senior_competitions().values()})
+    return frozenset({"国际赛", "世预赛", *senior_competitions().values()})
 
 
 def classified_senior_leagues():
diff --git a/src/zucai/stats_people_identity.py b/src/zucai/stats_people_identity.py
index a16e2f55c..c10cc735b 100644
--- a/src/zucai/stats_people_identity.py
+++ b/src/zucai/stats_people_identity.py
@@ -289,9 +289,11 @@ class PeopleIdentity:
         allowed = False
         candidates = set()
         for (league, current), kickoffs in eligible.items():
-            name, _ = self.teams[current]
+            name, former = self.teams[current]
             jc = self._canonical_receipt(current, provider, league)
-            labels = {name, jc[1]} if jc else {name}
+            # A renamed club keeps its earlier names as aliases; approvals and
+            # merge receipts written before the rename still name the same row.
+            labels = {name, *former, jc[1]} if jc else {name, *former}
             absorbed = jc is not None and old == jc[0]
             ordinary = self.ordinary.get((league, provider, old))
             scoped = self.scoped.get((league, old, str(provider)))
diff --git a/tests/test_t237_world_cup_sales.py b/tests/test_t237_world_cup_sales.py
new file mode 100644
index 000000000..81a2db050
--- /dev/null
+++ b/tests/test_t237_world_cup_sales.py
@@ -0,0 +1,65 @@
+"""The lottery sells World Cup qualifiers of every confederation as 世预赛."""
+
+from dataclasses import replace
+
+import pytest
+from sqlalchemy import select
+
+from test_t54_jc_aliases import CAPTURED, KICKOFF, schedule
+from test_t54_jc_aliases import database as database
+from zucai.db import session_scope
+from zucai.models import Match, Team
+from zucai.national_match_links import compatible_national_league, national_jc_candidate
+from zucai.national_team_scope import RENAMED_NATIONAL_PREFIX
+from zucai.predict.goal_pricing.national_targets import route_national_target, valid_national_route
+from zucai.sources.sporttery import save_schedule
+
+PLAYED = "世预赛亚洲区"
+TEAMS = {"样本甲国": "990101", "样本乙国": "990102"}
+
+
+def test_a_qualifier_is_stored_beside_the_rest_and_finds_its_own_match(database):
+    home, away = TEAMS
+    with session_scope(database) as session:
+        teams = [
+            Team(name=name, aliases=[RENAMED_NATIONAL_PREFIX + key, f"apif:{PLAYED}:team:{key}"])
+            for name, key in TEAMS.items()
+        ]
+        session.add_all(teams)
+        session.flush()
+        ids = dict(home_team_id=teams[0].id, away_team_id=teams[1].id)
+        game = dict(source="apif", league=PLAYED, kickoff_utc=KICKOFF, status="scheduled")
+        session.add(Match(match_id="apif:237001", **ids, **game))
+    other = schedule(home="阿尔巴尼亚", match_id="jc:2042693")
+    sold = replace(schedule(home=home, league="世预赛"), away=away)
+    with session_scope(database) as session:
+        assert save_schedule(session, [other, sold], CAPTURED) == (2, 0)
+        target = national_jc_candidate(session, session.get(Match, "apif:237001"))
+        assert target.match_id == sold.match_id
+        target.counterpart_id = "apif:237001"
+        session.flush()
+        fields = ("match_id", "source", "league", "kickoff_utc", "status", "counterpart_id")
+        fixtures = {
+            row.match_id: {key: getattr(row, key) for key in fields}
+            | dict(home_id=row.home_team_id, away_id=row.away_team_id)
+            for row in session.scalars(select(Match))
+        }
+    # The model knows the competition by the name the interface match carries.
+    forecast, route = route_national_target(fixtures[sold.match_id], fixtures)
+    assert forecast["league"] == route["model_league"] == PLAYED
+    assert valid_national_route(sold.match_id, "世预赛", route)
+
+
+@pytest.mark.parametrize(
+    ("sold", "played", "same"),
+    [
+        ("世预赛", "世预赛南美区", True),
+        ("世预赛", "世预赛洲际附加赛", True),
+        ("国际赛", "世预赛亚洲区", True),
+        ("世预赛", "国际友谊赛", False),
+        ("世预赛", "亚洲杯", False),
+        ("欧预赛", "世预赛欧洲区", False),
+    ],
+)
+def test_the_label_stands_for_the_qualifiers_only(sold, played, same):
+    assert compatible_national_league(sold, played) is same
diff --git a/tests/test_t287_people_after_rename.py b/tests/test_t287_people_after_rename.py
new file mode 100644
index 000000000..72ed0d395
--- /dev/null
+++ b/tests/test_t287_people_after_rename.py
@@ -0,0 +1,71 @@
+"""T287: people rows keep their club after an owner-approved rename of that club."""
+
+import json
+import sqlite3
+
+import pytest
+
+from test_apif_reconcile import seed as ordinary_seed  # noqa: F401
+
+NEW = "合成甲官方名"
+RENAME = "https://github.com/qw5563680/FOOTBALL/pull/646"
+
+
+def _rename_team(db, team, *, keep_old_name=True):
+    """What the daily rename step does: new name, old name kept as an alias."""
+    with sqlite3.connect(db) as conn:
+        old, names = conn.execute("SELECT name,aliases FROM teams WHERE id=?", (team,)).fetchone()
+        names = [*json.loads(names), *([old] if keep_old_name else [])]
+        conn.execute(
+            "UPDATE teams SET name=?, aliases=? WHERE id=?",
+            (NEW, json.dumps(names, ensure_ascii=False), team),
+        )
+
+
+def _rename_entries(path, provider):
+    """One provider id carries one canonical name, so every entry follows the rename."""
+    aliases = json.loads(path.read_bytes())
+    entries = [league[str(provider)] for league in aliases.values() if str(provider) in league]
+    for entry in entries:
+        if entry.get("status") == "approved":
+            entry.update(canonical=NEW, approval_pr=[entry["approval_pr"], RENAME])
+    path.write_text(json.dumps(aliases, ensure_ascii=False))
+    return len(entries)
+
+
+def _people_case(request, old_row):
+    from test_t155_people_identity import _people, _snapshot, _start_ordinary, _teams
+
+    case = _start_ordinary(request.getfixturevalue("ordinary_seed"))
+    database, aliases, change, provider, old, new, other, other_old, other_new, league = case
+    audit = _people(
+        database,
+        provider=provider,
+        old=old if old_row else None,
+        second=other,
+        second_local=other_old,
+        league=league,
+    )
+    change(database, "t287")
+
+    def owners():
+        return _teams(_snapshot(database, audit, aliases)[0])
+
+    assert owners() == (new, other_new, new, new)
+    return database, aliases, provider, new, other_new, owners
+
+
+@pytest.mark.parametrize("entry_too", [False, True])
+@pytest.mark.parametrize("old_row", [True, False])
+def test_people_keep_their_club_after_rename(request, old_row, entry_too):
+    database, aliases, provider, new, other_new, owners = _people_case(request, old_row)
+    _rename_team(database, new)
+    if entry_too:
+        assert _rename_entries(aliases, provider) == 3
+    assert owners() == (new, other_new, new, new)
+
+
+def test_people_need_the_approved_name_among_the_club_names(request):
+    database, _, _, new, other_new, owners = _people_case(request, False)
+    _rename_team(database, new, keep_old_name=False)
+    assert owners() == (None, other_new, None, None)
````
