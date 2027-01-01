# T297 清单里的队改了名：建过的不再拦

## 来源

- 任务表 #228 埋点里 12-27 记下的一条：「清单里的队以后改了名、接口又来一行临时身份，这种没管……真碰上，全量并队会整个停下报错。」
- 审查窗口 01-01 读程序、拿合成数据跑过，给了分法（[#228 的评论 8282144334](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8282144334) 第二段）：清单里的名字和「赛事＋编号」指着同一支队，就是建过了，跳过；指着两支，照旧停。Claude 照这个分法试改、补了测试（附一）。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它保的是「认队」这条路不因为一支队改了名就整个停：全量并队一停，新冒出来的临时身份并不回正式球队，那支队新踢的比赛就记在一个空壳名下，新模型读它的近况、首发、伤停时就少了这几场。

每天的预测一个数不变（全量并队不在每天那条链里）；不问接口，不花钱，不碰 `data/`，不改表，不改工作流文件。

## 大白话

1. 所有者批过一张「建正式球队」的清单（306 支）。全量并队开头照清单建队：库里有这支队的临时身份（`apif:team:编号`）才动手。
2. 建好以后，这支队以后可能改名：比如清单上先用英文名建的，后来批了中文名，库里那一行改叫中文名，英文名留作别名。
3. 再后来，接口在别的赛事里又给了这支队一行临时身份。下一次全量并队走到清单这一条：
   - 清单上的名字找到的是那一行，可它现在不叫这个名字了 → 程序当成「名字被别的队占了」，**整次停下、回滚**。
4. 其实这三样指着的是同一行：清单上的名字、这个赛事对照表里的名字、这个赛事的编号绑定。这就是「早就建好了」，没有什么可建的，也没有什么可拦的。
5. 改法：三样落在同一行，跳过这一条，接着往下走（后面照老规矩把临时身份并回去）。少一样，照旧整次停。

现在碰不上：第 640 班以后清单 306 支的名字和库里一字不差（审查窗口数的）。清单里用英文名建的有 19 支（Claude 照主干上的清单数的，比如 Whitecaps、Sogndal、Trelleborg、Vila Nova），哪天竞彩开卖它们的比赛、照通知定了中文名，就会走到这一步。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T297-renamed-list-teams`，一个 PR，标题 `【AI交接】T297: 清单里的队改了名，建过的不再拦`。
- **今天的主干上就能开工，不用等别的 PR。**
- 审查：DeepSeek；合并前核对：核对窗口。能整个退回。
- 要改的文件：`src/zucai/identity_first_teams.py`、`tests/test_t237_first_teams.py`、`docs/ARCHITECTURE.md` 一句。参考改法在附一，可以直接用；和附一不一样的地方在 PR 里写明为什么。
- 合并以后不用跟确认班：每天那条链不走这里。
- **大考的试跑和真跑中间别合。**

## 现状（行号照主干 `d6008ce293c6683893652c97b91706dfb02d212b`）

1. `src/zucai/identity_first_teams.py` `create_first_teams`：
   - 第 73–80 行：这个赛事、这个编号的对照要是批过的，**对照里的规范名要和清单上的一字不差**，类别要对；不然报「一线队建档与已批准的赛事对照不符」。
   - 第 81–84 行：`existing` 是清单上的名字找到的那一行（名字或别名），`bound` 是 `apif:赛事:team:编号` 绑着的那一行。`existing` 不叫清单上这个名字，或者 `bound` 不是 `existing`，报「一线队建档规范名或来源编号已被占用」。
2. 正式球队怎么改名，两条路都是只改那一行的名字、**旧名留作别名**，行号、比赛、绑定不动：
   - 竞彩开卖以后照通知定名：`src/zucai/identity_canonical.py` 第 1024–1025 行，把这一行改成官方名。**清单上的队真会走到的是这一条**（审查窗口指出的）。
   - football-data 名字表那一条：`src/zucai/stats_identity.py` 第 547–551 行。清单 306 支没有一支在那张表里，今天碰不到（审查窗口查的）。
3. Claude 拿测试里的合成小库试的（主干，断网；先照清单建好「合成甲」，再改动，再放一行临时身份带一场比赛，跑全量并队）：

   | 情形 | 主干 | 附一 |
   | --- | --- | --- |
   | 库里改了名、旧名留着；清单、对照表都还是旧名 | **停**「已被占用」 | 过，临时身份并回去，比赛挪过去 1 场 |
   | 库里改了名、旧名留着；对照表也换了新名；清单还是旧名 | **停**「对照不符」 | 过，同上 |
   | 库里改了名、旧名没留；对照表新名；清单旧名 | 停 | 停 |
   | 库里改了名、旧名留着；对照表的名字指着另一支队 | 停 | 停 |
   | 清单、对照表都换了新名；库里那一行还叫旧名 | 停 | 停 |
   | 没改名，又来一行临时身份 | 过，并回去 | 过，并回去（一样） |
   | 库里改了名、旧名留着；没有新的临时身份 | 过，什么都不动 | 过，什么都不动（一样） |

   停的时候库一个字节不变；过的再跑一遍什么都不动。
4. 审查窗口数的（Claude 没重数）：清单里已经有 6 支又冒出了临时身份：群马温泉 756、枥木SC 315（日天皇杯）、水原 2756（韩国杯）、塞帕汉 2744（亚冠精英）、埃里温乌拉尔图 2276（国际友谊赛）、费尔干纳纳夫兹 4217（亚冠乙）。它们没改名，今天的主干上过得去。这 6 行临时身份名下的比赛是批准排除过的，或者国别、类别不符，**本来就不许并回去，会一直留着**（审查窗口查的）；所以这 6 支里哪一支一改名，主干的全量并队当场就停，不用等接口再来新的。这一张最先保的就是它们。

体检有关的数：这一张不动每天那条路，不动库，体检每一项都不该变。

## 范围

1. `create_first_teams`：库里有这支队的临时身份时，先看三样是不是落在同一行：清单上的规范名找到的行、这个赛事对照里的规范名找到的行、`apif:赛事:team:编号` 绑着的行。三样是同一行（并且真有这一行），这一条算建好了，跳过，不建、不报错。
2. 其余一律照旧：没绑过的，对照里的规范名还要和清单一字不差；名字被别的队占着、编号绑在别的队上，照旧整次停、整次回滚。
3. 对照要是批过的、类别要对，这两样在跳过以前照查。
4. `docs/ARCHITECTURE.md`「存量同源身份合并」那一节加一句（附一里有）。
5. 测试：两条过的、三条照旧停的（附一里有）；老测试一条不改。

## 不做

- **不凭队名认队。** 认的是编号绑定；名字只拿来核对是不是同一行。
- 不改清单，不改对照表，不碰 `data/`；不替谁改名。
- 「清单、对照表都换了新名，库里那一行还叫旧名」照旧停：这种是改名没走完，采集那一步自己也会停（`apif_ingest.py` 第 197 行「来源球队ID的规范身份发生变化」），要先把名改完。
- 不动每天的采集、并队（`cloud_stats daily`）、体彩队名那几条路。
- 不碰赔率；不看准不准。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：调 `create_first_teams` 的只有 `src/zucai/sources/apif_reconcile.py` 第 474 行一处；测试只有 `tests/test_t237_first_teams.py` 一份碰它。附一贴在主干 `d6008ce2…` 上，和开着的 #642、#644、#647、#654、#659、#662、#667、#668、#669 两两试合都不撞（Claude 试的；#497、#388 两张老的和主干本来就撞，不算）。
2. **数是不是同一种数法**：「过／停」看全量并队这一次是不是抛错、库文件字节变没变；并了几支、挪了几场用并队自己报的 `merged_teams`、`deleted_teams`、`rekeyed_matches`。
3. **实现者拿不拿得到同一份数据**：测试只用测试里自己拼的小库，不联网。整库那一遍（验收乙）归核对窗口。

## 验收标准

### 甲、交审以前（Codex）

1. `tests/test_t237_first_teams.py` 全过：老的 29 条一条不改，新的 5 条。
2. 把那个条件逐样改坏，每一样都有测试抓住（Claude 试过四样，都抓住了）：去掉「真有这一行」→ 建队那几条老测试不过；去掉「清单名字找到的就是绑着的那一行」→「旧名没留」那条不过；去掉「对照里的名字也指着这一行」→「指着另一支」那条不过；跳过改成不跳 → 两条「过的」不过。
3. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。
4. PR 里贴上面那张表的七种情形改前改后各是过还是停。

### 乙、合并以前（核对窗口，断网，整库副本）

1. 全量并队（`cloud_feeds reconcile`，照 `docs/ARCHITECTURE.md` 那一节）在同一份库上改前改后各跑一遍：报的数、跑完的库逐字节一样（今天清单里没有改了名的，这一张不该让任何东西变）。
2. 在副本上假装改名，两种都跑（审查窗口在第 640 班以后的整库副本上都跑过，结果就是下面写的）：
   - ①「现状」第 4 条那 6 支里挑一支（比如塞帕汉 2744），把库里那一行改个名、旧名留作别名：改前整次停、库不变；改后过，**它那一行临时身份照旧留着**（本来就不许并），跑完的库和没改名时跑完的比，只差改了名的那一行。
   - ② 挑一支没有临时行的（比如 Whitecaps 8007）改名、旧名留作别名，再从它名下拆一场（`apif:253504`，中北美冠）挂到新造的 `apif:team:8007` 上：改前整次停、库不变；改后并回去 1 支、挪 1 场，跑完的库和「只改了名、没拆过」的一模一样；再跑一遍什么都不动。
3. 正式模型 `t148-v1`、`t164-pre` 当天那一批，改前改后逐字节一样。
4. 对得上，在 PR 上写「可以合并」「每天的预测没变」。不看、不报准不准。

### 丙、合并以后（Claude 收）

- 合并后主干头一次自动检查全绿就结项；不用跟确认班，不发运行回执。
- 任务表埋点那一条（12-27，清单里的队改了名）改成「做完了」。

## 以后要补（同时记在任务表 #228 的埋点）

- 「清单、对照表都换了新名，库里那一行还叫旧名」这一种这张不管，照旧停。审查窗口 01-01 22:18 给了办法和参考改法（[#228 的评论 8283013384](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8283013384)）：清单那一条多写一格旧名，所有者连旧名一起批，程序把库里那一行改成新名、旧名留作别名。它和这一张改的是同一个函数，又和 #642 撞一行，所以排在这一张和 #642 都进主干以后另出一张。
- 两张管的不是同一种：这一张管「库里先改了名、清单没动」，那一张管「清单先换了名、库里没动」。Claude 拿那份改法跑过「现状」第 3 条那张表：头两种它照旧停。所以两张都要。
- 全量并队平时不跑。下一次要跑以前，照旧先看一眼清单里有没有改了名的。

## 试过的

- 审查窗口 22:36 看过这张单子（[#670 的评论 8283335005](https://github.com/qw5563680/FOOTBALL/pull/670#issuecomment-8283335005)）：改法和测试没毛病；它另改坏三样（对照没批准也放过、对照名不符不拦、对照里的名字只看有没有）也都被抓住；整库没改名的时候跑一遍，20 张表一行不变。验收乙第 2 条和「现状」第 2 条照它说的改了。
- 审查窗口（合成数据，断网）：今天的主干上，改了名、旧名留作别名、没有新临时身份的过；再来一行临时身份，对照表还是旧名的停在第 84 行，对照表换了新名的停在第 80 行。分法是它提的。
- Claude（01-01 22:21，副本，断网）：附一贴在主干 `d6008ce293c6683893652c97b91706dfb02d212b` 上，树是 `28db5a4f122024e59a56ed4b99b4f9660e46d3b3`；3 个文件，加 83 减 1；`ruff check src tests`、`ruff format --check src tests` 过；`tests/test_t237_first_teams.py` 34 条全过；「现状」第 3 条那张表七种情形主干和附一各跑一遍；改坏四样都有测试抓住。全套测试 Claude 没跑；整库上没试过（那是验收乙）。
- Claude 先前试过一个更省事的改法（编号已经绑着、清单名字找不到行时就不建也不停），**不对**：它分不清「绑在改了名的同一支上」和「绑在别的队上」，老测试 `test_conflict_stops_whole_list[binding]` 不过。没用。

## 附一 参考改法（Claude 照审查窗口的分法试改的；3 个文件，加 83 减 1；122 行，SHA-256 `204df501384bb4d19ce5334e1698034c732c2ceef1cbb9032f531f6028fc0fbe`，末尾留一个换行；贴在主干 `d6008ce293c6683893652c97b91706dfb02d212b` 上）

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index ad3d6c9..8ef49fe 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -2121,6 +2121,7 @@ T237-1b 在全量并队开头建一线队。所有者逐队批准规范名后，
 
 只为库里仍有该 `apif:team:<编号>` 临时行的球队补建。该赛事、编号的正式对照须已批准，规范名与清单一致。
 同名正式行不重建。批准无效、清单重号或重名、别名或本赛事绑定被其他球队占用时，整次回滚。
+清单里的队建好以后改了名、旧名留作别名的（T297）：清单上的规范名、本赛事对照的规范名、本赛事的编号绑定三样落在同一行，算已经建好，不重建也不报错；少一样照旧整次回滚。
 在同一事务中先插入空别名的球队行，再建查询索引。建队不绑定编号、不搬比赛，两个来源仍各按原有对照和并队检查处理。
 本次有新建时，`collection.apif.created_first_teams` 记录支数。
 
diff --git a/src/zucai/identity_first_teams.py b/src/zucai/identity_first_teams.py
index 753490e..87e1765 100644
--- a/src/zucai/identity_first_teams.py
+++ b/src/zucai/identity_first_teams.py
@@ -74,12 +74,23 @@ def create_first_teams(session, path, aliases):
         if (
             not isinstance(entry, dict)
             or entry.get("status") != "approved"
-            or entry.get("canonical") != name
             or entry.get("binding_scope", {}).get("category", row["category"]) != row["category"]
         ):
             raise ValueError(f"一线队建档与已批准的赛事对照不符：{league}/{key}")
+        canonical = entry.get("canonical")
         existing = lookup.one(name)
         bound = lookup.one(f"apif:{league}:team:{key}")
+        if (
+            bound is not None
+            and bound is existing
+            and isinstance(canonical, str)
+            and lookup.one(canonical) is bound
+        ):
+            # Created earlier and renamed since. The approved name, the competition's own
+            # name and the provider ID still meet in one row: there is nothing to create.
+            continue
+        if canonical != name:
+            raise ValueError(f"一线队建档与已批准的赛事对照不符：{league}/{key}")
         if (existing and existing.name != name) or (bound and bound is not existing):
             raise ValueError(f"一线队建档规范名或来源编号已被占用：{name}")
         if existing is None:
diff --git a/tests/test_t237_first_teams.py b/tests/test_t237_first_teams.py
index 6be262b..8344ad6 100644
--- a/tests/test_t237_first_teams.py
+++ b/tests/test_t237_first_teams.py
@@ -232,6 +232,76 @@ def test_missing_approved_id_cannot_create_from_same_label_or_other_source(team_
     assert _snapshot(db) == before
 
 
+RENAMED = "合成新名"
+
+
+def _competition_names(name):
+    for path, key in ((apif_reconcile.ALIASES, "91001"), (apif_reconcile.FDORG_ALIASES, "92001")):
+        aliases = json.loads(path.read_bytes())
+        aliases["欧冠"][key]["canonical"] = name
+        _write(path, aliases)
+
+
+def _created_renamed_and_seen_again(team_archive, *, keep_old_name=True):
+    """The approved team exists, took a new name later, and its provider ID turns up bare again."""
+    db, install = team_archive
+    install(FIRST)
+    apif_reconcile.reconcile(db, "first")
+    with sqlite3.connect(db) as con:
+        tid, aliases = con.execute("SELECT id,aliases FROM teams WHERE name='合成甲'").fetchone()
+        labels = json.loads(aliases) + ["合成甲"] * keep_old_name
+        con.execute(
+            "UPDATE teams SET name=?,aliases=? WHERE id=?", (RENAMED, json.dumps(labels), tid)
+        )
+        con.execute("INSERT INTO teams VALUES(9,'apif:team:91001','[]')")
+        con.execute(
+            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
+            "kickoff_utc,status) VALUES('apif:77','apif','欧冠',9,1,"
+            "'2025-04-02T12:00:00Z','scheduled')"
+        )
+    return db, tid
+
+
+@pytest.mark.parametrize("competition_name", ["合成甲", RENAMED])
+def test_renamed_first_team_is_not_created_again_and_takes_the_bare_row(
+    team_archive, competition_name
+):
+    db, tid = _created_renamed_and_seen_again(team_archive)
+    _competition_names(competition_name)
+    report = apif_reconcile.reconcile(db, "renamed")
+    assert not report.get("created_first_teams")
+    assert report["merged_teams"] == report["deleted_teams"] == report["rekeyed_matches"] == 1
+    teams, matches = _snapshot(db)
+    assert [(i, n) for i, n, _ in teams if i in (tid, 9) or n == "合成甲"] == [(tid, RENAMED)]
+    assert ("apif:77", tid, 1) in matches
+    again = apif_reconcile.reconcile(db, "again")
+    assert again["merged_teams"] == again["rekeyed_matches"] == 0
+    assert _snapshot(db) == (teams, matches)
+
+
+@pytest.mark.parametrize(
+    "broken", ["old name dropped", "competition names another", "row not renamed"]
+)
+def test_rename_that_does_not_meet_in_one_row_stops_whole_list(team_archive, broken):
+    db, install = team_archive
+    if broken == "row not renamed":
+        install(FIRST)
+        apif_reconcile.reconcile(db, "first")
+        with sqlite3.connect(db) as con:
+            con.execute("INSERT INTO teams VALUES(9,'apif:team:91001','[]')")
+        _competition_names(RENAMED)
+        install(dict(FIRST, canonical=RENAMED))
+    else:
+        db, _ = _created_renamed_and_seen_again(
+            team_archive, keep_old_name=broken != "old name dropped"
+        )
+        _competition_names(RENAMED if broken == "old name dropped" else "合成对手")
+    before = db.read_bytes()
+    with pytest.raises(ValueError, match="不符|占用"):
+        apif_reconcile.reconcile(db, "broken")
+    assert db.read_bytes() == before
+
+
 @pytest.mark.parametrize("name", ["合成 B", "合成女", "合成 U21"])
 def test_creation_vetoes_category_marker_even_when_approved_names_match(team_archive, name):
     db, install = team_archive
````
