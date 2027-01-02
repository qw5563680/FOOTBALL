# T299 清单先换了新名：库里那一行跟着改

## 来源

- [T297](T297-renamed-list-teams.md)「以后要补」第一条留下的：清单、对照表都换了新名，库里那一行还叫旧名，全量并队照旧整次停。
- 审查窗口给的办法和参考改法：道理在 [#228 的评论 8283013384](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8283013384)，改法是 01-02 重贴的那一份（[#228 的评论 8294687350](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8294687350)，头一份作废）。Claude 照它写单，附一就是它的改法，一字没动。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它保的是「认队」这条路：哪天所有者给清单里的一支队批了新名，全量并队不会因为库里还叫旧名就整个停下。全量并队一停，新冒出来的临时身份并不回正式球队，那支队新踢的比赛记在空壳名下，新模型读它的近况、首发、伤停就少了这几场。

每天的预测一个数不变；不问接口，不花钱，不碰 `data/`，不改表，不改工作流文件。**现在没有哪支队真要改名**，这一张是先把路修好。

## 大白话

1. 所有者批过一张「建正式球队」的清单（306 支），在 `data/identity_reviews/t237-first-team-approvals.json`。
2. 哪天要给其中一支队换个名（比如英文名换成中文名），做法是改清单和对照表里的名字，请所有者批。可库里那一行还叫旧名。
3. 下一次全量并队走到这一条：清单上的新名在库里找不到，编号绑着的那一行又叫别的名字 → 程序分不出「就是这支队，只是还叫旧名」和「编号绑在别的队上了」，**整次停下、回滚**。
4. 改法：清单那一条多写一格 `former_names`（旧名），**所有者连旧名一起批**。编号绑着的那一行，名字正好写在这一格里，就是这支队：把这一行改成新名，旧名留作别名，编号、比赛都不动。
5. 绑着的那一行叫的名字不在这一格里，照旧整次停。**程序不猜名字**，只认所有者写明的旧名。

T297 管的是另一头：库里先改了名、清单没动。两张都要（T297「以后要补」第二条）。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T299-list-rename-first`，一个 PR，标题 `【AI交接】T299: 清单先换了新名，库里那一行跟着改`。
- **要等 [#642](https://github.com/qw5563680/FOOTBALL/pull/642) 进主干才开工**：两张都改 `src/zucai/sources/apif_reconcile.py` 里 `if not merged and not …` 那一处上下几行。任务表那一行挂了「能」才算能开工。
- 审查：DeepSeek；合并前核对：核对窗口，能和别的一起核。能整个退回。
- 要改的文件四个：`src/zucai/identity_first_teams.py`、`src/zucai/sources/apif_reconcile.py`、`tests/test_t237_first_teams.py`、`docs/ARCHITECTURE.md`。参考改法在附一，可以直接用；和附一不一样的地方在 PR 里写明为什么。
- 合并以后不用跟确认班：每天那条链不走建队这一段（见「现状」第 3 条）。
- **大考的试跑和真跑中间别合。**

## 现状（行号照主干 `48189e141a5be78111d95576736edc265957fa48`；`apif_reconcile.py` 的行号是合进 #642 以后的）

1. `src/zucai/identity_first_teams.py` `create_first_teams`（第 47 行起）：
   - 第 71–72 行：库里没有这支队的临时身份（`apif:team:编号`）就跳过这一条。
   - 第 80–91 行（T297 加的）：清单上的名字、这个赛事对照里的名字、`apif:赛事:team:编号` 的绑定，三样落在同一行，算早就建好了，跳过。
   - 第 92–95 行：对照里的名字和清单不一样，报「对照不符」；清单上的名字找到的行不叫这个名字，或者编号绑着别的行，报「规范名或来源编号已被占用」。**清单先换名就停在这里**：新名在库里没有，编号却绑着叫旧名的那一行。
   - 第 100 行：返回新建了几支（一个数）。
2. 读这张清单的只有一处：`src/zucai/sources/apif_reconcile.py` 第 499 行（全量并队开头，`_preview`、`_daily` 都没给的时候）。返回的数不是 0 就记进 `report["created_first_teams"]`（第 501 行）；第 909 行拿它判断这一回要不要整个回滚。
3. 每天那条链（`_daily`）不走第 499 行，报告里没有这个数，第 909 行照今天的样子走。
4. 清单的格式检查在 `_approved`（第 17 行起）：今天不认识 `former_names` 这一格，写了也当没有。
5. 审查窗口试过的（断网，第 640 班以后的真库副本；Claude 没重跑）：拿塞帕汉（接口 2744，清单建的档，现在正好又有一行临时身份）假装改名，清单和接口对照表一起改。主干的程序停在「一线队建档规范名或来源编号已被占用」，库没动；附一：改名 1 支，21 张表里只有它那一行变了（名字、多一个别名），再跑一遍什么都不变。

体检有关的数：这一张不动每天那条路，不动库，体检每一项都不该变。

## 范围

1. 清单每一条可以多一格 `former_names`：一串旧名，不改名的不用写。格式不对（不是一串、里面有空的、不是规范写法）照「一线队建档批准、类别或规范名无效」整次停。
2. 清单里所有的名字（规范名加旧名）互相不许重：一条里自己重、两条之间重，都照「一线队建档编号或规范名重复」整次停。
3. `apif:赛事:team:编号` 绑着的那一行，现在的名字写在这一条的 `former_names` 里：
   - 清单上的新名在库里还没有，或者找到的就是这一行 → 把这一行改成新名，旧名留作别名（原来别名里有新名的，拿掉那一个，不留重的）。编号、名下的比赛、别的别名都不动。
   - **库里有没有这支队的临时身份都改**（今天没有临时身份的那一条是直接跳过的）。
   - 新名已经是别的队的名字或别名 → 照旧「已被占用」，整次停。
   - 这个赛事的对照要批过、类别要对、对照里的规范名要和清单上的新名一字不差，不然照旧「对照不符」，整次停。
4. 绑着的那一行叫的名字不在 `former_names` 里：和今天一样，一个字不变（T297 那一段照走，该停的照停）。
5. `create_first_teams` 改成返回两个数：新建几支、改名几支。`apif_reconcile.reconcile` 有新建记 `created_first_teams`，有改名记 `renamed_first_teams`；两样都没有、也没有并队的，照今天那样整个回滚。
6. `docs/ARCHITECTURE.md`「T237-1b」那一节：表里加 `former_names` 一行，正文加一句改名的规矩，最后一句改成两个数。

## 不做

- **不凭队名认队，不猜名字。** 认的是编号绑定；旧名只认所有者在清单里写明的。
- **不改清单，不改对照表，不碰 `data/`，不替谁改名。** 真给哪支队写上 `former_names`，是一张数据 PR，要所有者批。
- 不动每天的采集、每天的并队（`cloud_stats daily`）、体彩队名那几条路；`apif_ingest.py` 第 197 行、`fdorg_ingest.py` 第 136 行「来源球队ID的规范身份发生变化」那两处不动（见「以后要补」第 1 条）。
- 不管清单以外的正式球队（以前就有的那些不在清单里）。
- 不碰赔率；不看准不准。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：调 `create_first_teams` 的只有 `apif_reconcile.py` 一处；读这张清单的也只有这一处（`git grep` 过 `src`）。Claude 01-02 12:20 把附一贴在「主干 `48189e141a5be78111d95576736edc265957fa48` 合进 #642」上，再和开着的每一张试着并：#647、#654、#676、#679、#681、#683 都不撞。和 #642 撞一处，所以排在它后面。
2. **数法**：没有新的统计数。`renamed_first_teams` 数的是这一回改了名的行数；没有改名时报告里没有这一格，和 `created_first_teams` 一个规矩。
3. **实现者拿不拿得到数据**：测试全是现造的合成小库（`tests/test_t237_first_teams.py` 里的 `team_archive`）。真库上的由核对窗口核。

## 验收标准

### 甲、交审以前（Codex）

1. `tests/test_t237_first_teams.py` 全过。老测试只许因为「返回两个数」改，别的断言一条不动；`test_conflict_stops_whole_list[binding]` 一个字不改。
2. 新测试至少有这几样（附一都有）：有临时身份、没有临时身份各改名成功，再跑一遍什么都不变；旧名没写在 `former_names` 里的照旧停；新名是别的队的名字或别名的停；旧名、新名在清单另一条里出现的停；`former_names` 格式不对的停；库里早就改好名的那一行不再动。停的时候库逐字节不变。
3. 只带测试、不带程序改动，新测试不过（Claude 在附一上试的：`tests/test_t237_first_teams.py` 48 条里 11 条不过、37 条过；带上程序 48 条全过）。PR 里贴这一条的输出。
4. 把程序逐处改坏，每一处都有测试抓住，PR 里列出来改了哪几处、各由哪一条抓住（审查窗口改坏过 16 处，全被抓住；Claude 没重做）。至少要有：不看 `former_names` 就改名；新名撞了别的队也改；旧名没留作别名；没有临时身份就不改；改了名不记数，于是整个回滚。
5. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。

### 乙、合并以前（核对窗口，断网，整库副本）

1. 全量并队在同一份库上改前改后各跑一遍：报的数、跑完的库逐字节一样（今天清单里一条 `former_names` 都没有，这一张不该让任何东西变）。
2. 在副本上假装改名（照「现状」第 5 条审查窗口的做法，清单和对照表一起改，清单写上 `former_names`）：改前整次停、库不变；改后改名 1 支，只有它那一行变了（名字、多一个别名）；再跑一遍什么都不变。
3. 正式模型 `t148-v1`、`t164-pre` 当天那一批，改前改后逐字节一样。
4. 对得上，在 PR 上写「可以合并」「每天的预测没变」。不看、不报准不准。

### 丙、合并以后（Claude 收）

- 合并后主干头一次自动检查全绿就结项；不用跟确认班，不发运行回执。
- 任务表埋点里 T297 留的那一条改成「程序做完了，真改名那天的几样还留着」。

## 以后要补（同时记在任务表 #228 的埋点）

真给一支队改名那天，下面几样要一起办；**先在副本上把整条路走一遍，再请所有者批**：

1. **次序**（审查窗口查过、拿合成小库试过，[#684 的评论 8298849878](https://github.com/qw5563680/FOOTBALL/pull/684#issuecomment-8298849878)；Claude 对过那几行程序）：清单、对照表换了新名以后，到下一次全量并队以前，库里那一行还叫旧名。这一段里每天的采集**不会整批停**，只是这支队的比赛一场一场被拒收：`src/zucai/sources/apif_ingest.py` 第 197 行报「来源球队ID的规范身份发生变化」，同一个文件第 901 行按一场接住、记成拒收，别的比赛照收。football-data.org 那边有一模一样的一处（`src/zucai/sources/fdorg_ingest.py` 第 136 行）。
   - 所以真改名那天：**名单那张数据 PR 一进主干，下一班定时采集以前就派一次全量并队**（它是手动派的，不会自己跑）。中间隔了一班，这支队那一班的新赛程、新比分进不来，日报上多几场「拒收」；别的队不受影响。
   - 拒收的那几场，改完名以后会不会自己补回来，没查。真改名以前先在副本上走「改名单 → 每天采集 → 全量并队」整一遍，正好看这个；补不回来就先出单子。
2. 新名要所有者批；同一支队在接口、football-data.org、football-data、竞彩几张对照表里的名字一起改（审查窗口列的）。
3. 竞彩认队的回执里写着旧名的，补一张新的（T287 记过的那一条）。
4. 全量并队以后、技术数据还没重新存过以前，不改名（老规矩）。
5. 这个办法只管清单建档的 306 支；以前就有的正式球队不在清单里，另说。

## 试过的

- Claude 01-02 12:20（断网，合成小库）：附一贴在「主干 `48189e141a5be78111d95576736edc265957fa48` 合进 #642（头 `1e8516b0518b679e5b3044f460368fe3e7a276b2`）」的树 `2fb8c2aa8de73e2729ec9af2bc09ac8e4962f2cf` 上，贴得上，树是 `170185aaa70d929193ca0c0f08c4b95091a988ba`。`tests/test_t237_first_teams.py`、`tests/test_t237_daily_merge.py` 两份 54 条全过；把两个程序文件换回去，前一份 11 条不过。
- 审查窗口（它的数，Claude 没重跑）：13 份有关的测试文件 305 条全过，`ruff` 两样都过；改坏 16 处全被抓住；真库副本上假装改名的结果见「现状」第 5 条。

## 附一 参考改法（审查窗口写的；4 个文件，加 124 减 19；275 行，SHA-256 `139dcf67b2a4ae60b0b77d3f96616f732744c2972aad7c73772687d031592c9a`，含末尾换行；贴在主干合进 #642 以后的树上）

```diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 9170c72cdb..e2aeab8951 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -2175,12 +2175,14 @@ T237-1b 在全量并队开头建一线队。所有者逐队批准规范名后，
 | `category`、`canonical` | 赛事已批准的成年俱乐部一线队类别（如 `club/men/senior/first`）和所有者定的规范名 |
 | `status`、`approved_by`、`approved_utc` | `approved`、`qw5563680`、带 UTC 偏移且不在将来的批准时间 |
 | `approval_pr`、`review_url` | 本仓库记录批准和审查的 PR 链接 |
+| `former_names`（改过名才写） | 这支队在库里用过的旧名，所有者连旧名一起批。不能和清单里任何一个名字重复 |
 
 只为库里仍有该 `apif:team:<编号>` 临时行的球队补建。该赛事、编号的正式对照须已批准，规范名与清单一致。
 同名正式行不重建。批准无效、清单重号或重名、别名或本赛事绑定被其他球队占用时，整次回滚。
 清单里的队建好以后改了名、旧名留作别名的（T297）：清单上的规范名、本赛事对照的规范名、本赛事的编号绑定三样落在同一行，算已经建好，不重建也不报错；少一样照旧整次回滚。
+清单先换了新名、库里还叫旧名的：本赛事编号绑定的那一行，现在的名字写在 `former_names` 里，就把这一行改成新名、旧名留作别名，编号和比赛都不动，有没有临时行都一样。清单和赛事对照的新名须一致；新名已是别队的名字或别名，照旧整次回滚。
 在同一事务中先插入空别名的球队行，再建查询索引。建队不绑定编号、不搬比赛，两个来源仍各按原有对照和并队检查处理。
-本次有新建时，`collection.apif.created_first_teams` 记录支数。
+本次有新建、有改名时，`collection.apif` 的 `created_first_teams`、`renamed_first_teams` 各记支数。
 
 `apif_reconcile` 遍历 `apif:team:<正整数>` 和 `fdorg:team:<正整数>` 临时行及其有比赛的每个联赛。
 T29 的合并授权只来自各自正式文件 api_football.json / football_data_org.json 中的 active 别名：
diff --git a/src/zucai/identity_first_teams.py b/src/zucai/identity_first_teams.py
index 87e17654c0..a93537af1a 100644
--- a/src/zucai/identity_first_teams.py
+++ b/src/zucai/identity_first_teams.py
@@ -1,4 +1,4 @@
-"""Create empty first-team rows in the full reconcile transaction. Never bind a source."""
+"""Create or rename first-team rows in the full reconcile transaction. Never bind a source."""
 
 import re
 from datetime import UTC, datetime
@@ -20,6 +20,7 @@ def _approved(row, categories):
     validate_approvals({"creation": {"1": row}}, require_metadata=True)
     name, key = row.get("canonical"), row.get("provider_team_id")
     code, category = row.get("competition_id"), row.get("category")
+    former = row.get("former_names", [])
     if (
         row.get("action") != "create_first_team"
         or row.get("provider") != "apif"
@@ -39,6 +40,8 @@ def _approved(row, categories):
         or normalize_team(name) != name
         or ":" in name
         or _category_veto(name, category)
+        or not isinstance(former, list)
+        or any(not isinstance(old, str) or not old or normalize_team(old) != old for old in former)
     ):
         raise ValueError("一线队建档批准、类别或规范名无效")
     return key, name, categories[code]["league"]
@@ -54,21 +57,25 @@ def create_first_teams(session, path, aliases):
     ):
         raise ValueError("一线队建档清单格式无效")
     if not document["decisions"]:
-        return 0
+        return 0, 0
 
     categories = load_categories(load_registry())
     lookup = _Teams(session, {})
-    ids, names, pending = set(), set(), []
+    ids, names, pending, renamed = set(), set(), [], []
     for row in document["decisions"]:
         key, name, league = _approved(row, categories)
-        if key in ids or name.casefold() in names:
+        former = row.get("former_names", [])
+        labels = [label.casefold() for label in (name, *former)]
+        if key in ids or names.intersection(labels) or len(set(labels)) < len(labels):
             raise ValueError("一线队建档编号或规范名重复")
         ids.add(key)
-        names.add(name.casefold())
+        names.update(labels)
         # A decision is for this stored provider ID only. Never recreate a retired row.
         temporary = f"apif:team:{key}"
         source = lookup.one(temporary)
-        if source is None or source.name != temporary:
+        bound = lookup.one(f"apif:{league}:team:{key}")
+        old_name = bound is not None and bound.name in former
+        if not old_name and (source is None or source.name != temporary):
             continue
         entry = aliases.get(league, {}).get(key, {})
         if (
@@ -79,7 +86,10 @@ def create_first_teams(session, path, aliases):
             raise ValueError(f"一线队建档与已批准的赛事对照不符：{league}/{key}")
         canonical = entry.get("canonical")
         existing = lookup.one(name)
-        bound = lookup.one(f"apif:{league}:team:{key}")
+        if old_name and canonical == name and (existing is None or existing is bound):
+            # This very club got another name. Its row keeps the ID, and the old name as an alias.
+            renamed.append((bound, name))
+            continue
         if (
             bound is not None
             and bound is existing
@@ -95,6 +105,9 @@ def create_first_teams(session, path, aliases):
             raise ValueError(f"一线队建档规范名或来源编号已被占用：{name}")
         if existing is None:
             pending.append(Team(name=name, aliases=[]))
+    for team, name in renamed:
+        team.aliases = [*(alias for alias in team.aliases if alias != name), team.name]
+        team.name = name
     session.add_all(pending)
     session.flush()
-    return len(pending)
+    return len(pending), len(renamed)
diff --git a/src/zucai/sources/apif_reconcile.py b/src/zucai/sources/apif_reconcile.py
index 0cd60b536e..d6e37caa76 100644
--- a/src/zucai/sources/apif_reconcile.py
+++ b/src/zucai/sources/apif_reconcile.py
@@ -46,6 +46,7 @@ from zucai.sources.football_data_org import COMPETITIONS_PATH
 
 LOG = logging.getLogger(__name__)
 FIRST_TEAM_APPROVALS = CONFIG_ROOT / "identity_reviews/t237-first-team-approvals.json"
+FIRST_TEAM_COUNTS = ("created_first_teams", "renamed_first_teams")
 _DEFAULT_CONFIG_PATHS = {"apif": APIF_LEAGUES, "fdorg": COMPETITIONS_PATH}
 FIELDS = (
     "run_id",
@@ -496,9 +497,10 @@ def reconcile(database, run_id, *, allow_legacy_reuse=False, _preview=None, _dai
             if _preview is None and _daily is None:
                 report["coverage_before"] = _coverage(session)
                 # Flush before the provider lookups and the raw SQLite club index take snapshots.
-                created = create_first_teams(session, FIRST_TEAM_APPROVALS, formal["apif"])
-                if created:
-                    report["created_first_teams"] = created
+                counts = create_first_teams(session, FIRST_TEAM_APPROVALS, formal["apif"])
+                for field, count in zip(FIRST_TEAM_COUNTS, counts, strict=True):
+                    if count:
+                        report[field] = count
             excluded = excluded_database_matches(session, exclusions)
             provisional = [
                 t
@@ -906,7 +908,7 @@ def reconcile(database, run_id, *, allow_legacy_reuse=False, _preview=None, _dai
                                 evidence, ensure_ascii=False, sort_keys=True
                             )
                 report["failed_groups"] = list(waiting.values())
-            if not merged and not report.get("created_first_teams"):
+            if not merged and not any(report.get(field) for field in FIRST_TEAM_COUNTS):
                 # A rejected savepoint must not increment SQLite's change counter.
                 session.rollback()
             for provider, rows in audits.items():
diff --git a/tests/test_t237_first_teams.py b/tests/test_t237_first_teams.py
index 8344ad6010..d47d25bae2 100644
--- a/tests/test_t237_first_teams.py
+++ b/tests/test_t237_first_teams.py
@@ -170,6 +170,9 @@ def test_empty_list_keeps_missing_canonical_guard(team_archive):
         {"provider_team_id": "91002"},
         {"competition_id": "3"},
         {"provider": "fdorg"},
+        {"former_names": "合成旧名"},
+        {"former_names": [""]},
+        {"former_names": ["合成旧名队"]},
     ],
 )
 def test_invalid_or_unapproved_does_not_create_or_move(team_archive, change):
@@ -233,6 +236,7 @@ def test_missing_approved_id_cannot_create_from_same_label_or_other_source(team_
 
 
 RENAMED = "合成新名"
+APPROVED_RENAME = dict(FIRST, canonical=RENAMED, former_names=["合成甲"])
 
 
 def _competition_names(name):
@@ -242,6 +246,16 @@ def _competition_names(name):
         _write(path, aliases)
 
 
+def _seen_again(con):
+    """The team's provider ID turns up bare, with one match."""
+    con.execute("INSERT INTO teams VALUES(9,'apif:team:91001','[]')")
+    con.execute(
+        "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
+        "kickoff_utc,status) VALUES('apif:77','apif','欧冠',9,1,"
+        "'2025-04-02T12:00:00Z','scheduled')"
+    )
+
+
 def _created_renamed_and_seen_again(team_archive, *, keep_old_name=True):
     """The approved team exists, took a new name later, and its provider ID turns up bare again."""
     db, install = team_archive
@@ -253,12 +267,7 @@ def _created_renamed_and_seen_again(team_archive, *, keep_old_name=True):
         con.execute(
             "UPDATE teams SET name=?,aliases=? WHERE id=?", (RENAMED, json.dumps(labels), tid)
         )
-        con.execute("INSERT INTO teams VALUES(9,'apif:team:91001','[]')")
-        con.execute(
-            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
-            "kickoff_utc,status) VALUES('apif:77','apif','欧冠',9,1,"
-            "'2025-04-02T12:00:00Z','scheduled')"
-        )
+        _seen_again(con)
     return db, tid
 
 
@@ -302,6 +311,85 @@ def test_rename_that_does_not_meet_in_one_row_stops_whole_list(team_archive, bro
     assert db.read_bytes() == before
 
 
+def _approved_rename(team_archive, *, bare, alias=False):
+    """The list and the competition's names changed first. The stored row still has the old name."""
+    db, install = team_archive
+    install(FIRST)
+    apif_reconcile.reconcile(db, "first")
+    with sqlite3.connect(db) as con:
+        tid, labels = con.execute("SELECT id,aliases FROM teams WHERE name='合成甲'").fetchone()
+        if alias:
+            labels = json.dumps([*json.loads(labels), RENAMED])
+            con.execute("UPDATE teams SET aliases=? WHERE id=?", (labels, tid))
+        if bare:
+            _seen_again(con)
+    _competition_names(RENAMED)
+    install(APPROVED_RENAME)
+    return db, install, tid
+
+
+@pytest.mark.parametrize("bare", [True, False])
+@pytest.mark.parametrize("alias", [True, False])
+def test_an_approved_new_name_goes_to_the_same_row(team_archive, bare, alias):
+    db, _, tid = _approved_rename(team_archive, bare=bare, alias=alias)
+    before = _snapshot(db)
+    report = apif_reconcile.reconcile(db, "rename")
+    assert report["renamed_first_teams"] == 1 and "created_first_teams" not in report
+    assert report["merged_teams"] == bare
+    teams, matches = _snapshot(db)
+    assert matches == [(key, tid if home == 9 else home, away) for key, home, away in before[1]]
+    changed = [row for row in teams if row not in before[0]]
+    assert [(i, name) for i, name, _ in changed] == [(tid, RENAMED)]
+    labels = json.loads(changed[0][2])
+    assert {"合成甲", "apif:欧冠:team:91001"} <= set(labels) and RENAMED not in labels
+    assert not {"合成甲", "apif:team:91001"} & {name for _, name, _ in teams}
+    again = apif_reconcile.reconcile(db, "again")
+    assert "renamed_first_teams" not in again and _snapshot(db) == (teams, matches)
+
+
+@pytest.mark.parametrize(
+    "case, reason",
+    [
+        ("not listed", "占用"),
+        ("taken", "占用"),
+        ("another entry after", "重复"),
+        ("another entry before", "重复"),
+        ("both", "重复"),
+        ("names differ", "不符"),
+    ],
+)
+def test_a_new_name_is_never_guessed(team_archive, case, reason):
+    db, install, _ = _approved_rename(team_archive, bare=True)
+    another = dict(FIRST, provider_team_id="91003")
+    if case == "not listed":
+        install(dict(APPROVED_RENAME, former_names=["合成别名"]))
+    elif case == "another entry after":
+        install(APPROVED_RENAME, another)
+    elif case == "another entry before":
+        install(another, APPROVED_RENAME)
+    elif case == "both":
+        install(dict(APPROVED_RENAME, former_names=["合成甲", RENAMED]))
+    elif case == "names differ":
+        _competition_names("合成甲")
+    else:
+        with sqlite3.connect(db) as con:
+            con.execute("UPDATE teams SET name=? WHERE id=1", (RENAMED,))
+    before = db.read_bytes()
+    with pytest.raises(ValueError, match=reason):
+        apif_reconcile.reconcile(db, "broken")
+    assert db.read_bytes() == before
+
+
+def test_row_renamed_before_the_list_is_left_alone(team_archive):
+    db, tid = _created_renamed_and_seen_again(team_archive)
+    _competition_names(RENAMED)
+    team_archive[1](APPROVED_RENAME)
+    report = apif_reconcile.reconcile(db, "both")
+    assert not report.keys() & set(apif_reconcile.FIRST_TEAM_COUNTS)
+    assert report["merged_teams"] == report["rekeyed_matches"] == 1
+    assert [name for i, name, _ in _snapshot(db)[0] if i in (tid, 9)] == [RENAMED]
+
+
 @pytest.mark.parametrize("name", ["合成 B", "合成女", "合成 U21"])
 def test_creation_vetoes_category_marker_even_when_approved_names_match(team_archive, name):
     db, install = team_archive
```
