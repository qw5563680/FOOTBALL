# T298 名单自查少喊三条假的：附加赛自己带着轮次的，算「照常」

## 来源

- 审查窗口 01-02 读试算日志查出来的，做法、参考改法、测试都是它的：[#228 的评论 8286396233](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8286396233)（整份在附一）。Claude 核了指纹、在今天的主干上贴得上、树对得上、碰到这一段的测试和格式检查过，日志里那四条 Claude 自己读过（见「现状」）。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它管的是「名单自查喊的都是真的」：换上新模型以后，日报每天会写一行「手写名单与积分榜要处理 N 条」，体检最上面也加粗写。天天喊假的，真有事就没人看了。

每天的预测一个数不变；积分榜怎么算一个字不改；不问接口，不花钱，不碰 `data/`，不改表，不改工作流文件。

## 大白话

1. 积分榜不该算附加赛。有些附加赛库里认不出来，所以有一份手写名单，一场一场写明「这一场挡在表外」（[T229](T229-playoffs-out-of-league-table.md)）。
2. 体检有一项自查：名单上每一条，在库里找不找得到它要挡的那一场。找不到、赛季又已经踢完，就喊「要处理」。
3. 01-01 夜里的补采把芬超三场附加赛的接口原件重新采进了库，这回**自己带着轮次**（写着「保级附加赛」）。积分榜照轮次本来就不收它们，名单上那三条没东西可挡了，自查就当成「没找到」，喊了三条。
4. **积分榜没错**，错的是自查少认一种情形。改成：这一场在库里、自己带着轮次、照轮次本来就不进表，算「照常」。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T298-playoff-round-self-check`，一个 PR，标题 `【AI交接】T298: 名单自查少喊三条假的，附加赛自己带着轮次的算照常`。
- **今天的主干上就能开工，不用等别的 PR。**
- 审查：DeepSeek；合并前核对：核对窗口，能和别的一起核。能整个退回。
- 要改的文件 3 个（加 70 减 5）：`src/zucai/predict/goal_pricing/manual_lists.py`、`tests/test_t229_playoffs.py`、`docs/LEAGUE_TABLES.md`。参考改法在附一，可以直接用；和附一不一样的地方在 PR 里写明为什么。
- 合并以后不用单独派确认班；下一班里看一眼日志那一行就行。
- **大考的试跑和真跑中间别合。**

## 现状（主干 `11240c4c220971c98b0b978b95f0b6354cb82876`）

1. `src/zucai/predict/goal_pricing/manual_lists.py` 第 22–25 行：附加赛那一种名单，自查现在认四种结果——按编号找到不进表、按主客队名和开球时刻找到不进表（这两种算照常）；还没过赛季边界、要挡的还没出现（只列）；已过赛季边界、要挡的这一场在本季比赛里没找到（要处理）。
2. 第 73–83 行 `_playoff_outcome`：没找到要挡的那一场（`game is None`），赛季已经结束就是「没找到」。它不知道那一场其实在库里、只是照轮次已经被挡在表外。
3. 试算 `t164-pre`（运行 53166151619，01-02 00:58）日志里写「手写名单与积分榜有 4 条要处理」，Claude 读过那一行，四条是：
   - 芬超 2021 两场（`fd:FIN:20211103:rovaniemi:ac-oulu`、`fd:FIN:20211107:ac-oulu:rovaniemi`）、芬超 2026 一场（`fd:FIN:20261021:pk-35:jaro`），都是「已过赛季边界，要挡的这一场在本季比赛里没找到」。
   - 韩职 2026 一条停表（10-31 停、11-01 恢复；照 [T213](T213-health-check-name-lists-and-table-stops.md) 停过的表全算要处理）。**这一条不归这一张。**
4. 审查窗口查的（Claude 没重查）：上两次试算（运行 53037235828、53069455330）是 2 条；多出来的三条是 01-01 22:40 那趟补采把这三场的接口原件重试进库以后才有的；拿数据 `9976ecf76ed8d05716ccb1fb0057a1d6ec93f04e` 重算，芬超 2021 年 12 队各 27 场，2026 年 12 队 27 或 32 场，这三场都没混进表。

体检有关的数（审查窗口在数据 `9976ecf7…` 上跑的，Claude 没跑整库体检）：手写名单那一节里的「官方调整清单」一共 25 条（加扣分 6、改判和补进表 7、附加赛 12；附加赛那 12 条里 9 条按编号找到、3 条喊没找到），**改前 3 条要处理，改后 0 条，别的 22 条一样**；积分榜停表那 1 条不变。别的每一项都不该变。

## 范围

1. `manual_lists.py`：附加赛名单的自查多认一种「照常」：**这一场自己带着轮次，本来就不进表**（`playoff_by_round`）。
   - 按编号认，或者按主客队名加开球时刻认（和现在那两种认法是同一套）。
   - 只有这一场**在截点以前已经知道**、而且它的轮次确实被这一季的表挡在外面，才算。截点那一刻才知道的不算。
   - 轮次写在比赛那一行上的、另存在旁边的，都认。
   - 名单上写的队名和那一场对不上的，照旧算「没找到」；同名的另一支队、没带轮次的，照旧。
2. **只动自查，积分榜怎么算一个字不改**；表里各队的场数改前改后一样（附一的测试里有一条专门查这个）。
3. `docs/LEAGUE_TABLES.md` 那一句「附加赛照常的两种结果」改成三种。
4. 测试：`tests/test_t229_playoffs.py` 加 6 条（附一里有）。

## 不做

- 不改 `data/model/league_adjustments.json`：名单上那三条留着，不碍事；哪天库里那一场又没了轮次，它们还用得上。
- 不改积分榜怎么算，不改哪些轮次进表。
- 不改「停过的表全算要处理」（T213 定的）。韩职 2026 那一条照旧会喊，见「以后要补」。
- 不碰赔率；不看这一张改前改后准不准。
- 不动日报那一行怎么写（那一行在 #668 里，还没进主干）。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：附一贴在主干 `11240c4c220971c98b0b978b95f0b6354cb82876` 上，树是 `cea00762497b0e33600e8d58e7769bdf7b231fba`（Claude 贴过，和审查窗口写的一样）。Claude 拿这棵树和开着的九个 PR 逐个试合：#642、#644、#647、#654、#659、#662、#668、#671、#672，都不撞；和 T263-4（#673 的单子）的参考改法那棵树也不撞。#668 也读 `manual_lists.py` 出的结果，但改的不是这个文件。
2. **数是不是同一种数法**：日志那一行数的是「要处理」的总条数（名单三种加积分榜停表）；体检那一节分开数。这一张只让附加赛名单那一种少 3 条，总数从 4 变 1。PR 里两个数都写，写明是哪一份数据。
3. **实现者拿不拿得到同一份数据**：测试只用测试里自己拼的小库，不联网。整库那一遍归核对窗口。

## 验收标准

### 甲、交审以前（Codex）

1. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。老测试一条不改。
2. 新测试先在没改的主干上跑一遍（只放测试、不放程序），把没过的输出贴出来。
3. 把改法逐处改坏，至少八处，每一处写明是哪条测试抓住的（审查窗口改坏 13 处，处处抓住）。要有这几样：不看「截点以前已知」、不看轮次是不是真被挡在外面、队名对不上也放过、同名另一支队也放过、只认写在行上的轮次、把积分榜的场数改了。
4. PR 里写明：手上那份库，改前改后「要处理」各几条，是哪一份库。

### 乙、合并以前（核对窗口，断网，整库；能和别的一起核）

1. 正式模型 `t148-v1` 当天那一批，改前改后逐字节一样。
2. `t164-pre` 当天那一批：除了 `hand_lists` 那一节，别的逐字节一样；`hand_lists` 里那三条还在，行数不变，只是结果从「没找到」变成「自己带着轮次」；`problems` 从 4 变 1，`problem_counts` 里 `adjustments` 从 3 变 0。
3. 体检改前改后 `--compare`：只差附加赛名单那三条的结果（要处理 3 → 0，条数不少），别的逐项一样。
4. 对得上，在 PR 上写「可以合并」「每天的预测没变」。

### 丙、合并以后（Claude 收）

- 下一班的日志里，那一行的条数少了 3（只剩积分榜停表那一条，或者当时真有的别的）；正式模型的版本、参数指纹不变。回执。

## 以后要补（同时记在任务表 #228 的埋点）

- **韩职 2026 那一条停表**（10-31 停、11-01 就恢复了）照 T213 会一直算「要处理」。换上新模型以后，日报会天天写「积分榜 1」。审查窗口的建议：等 #668 进主干以后，让日报那一行只数还没恢复的和七天里恢复的；体检不改。没写单，等 #668 进了再写。
- 日职 2022 年、韩职 2026 年名单上那几场附加赛，接口哪天补来轮次，也会走到这一张加的这一种，不用再改。
- 整套测试写单时没跑（审查窗口和 Claude 都只跑了碰到这一段的），归验收甲。

## 试过的

- 审查窗口：同一份数据上「官方调整清单」改前 25 条里 3 条要处理，改后 0 条，别的 22 条一样；碰到这一段的测试 15 份 265 条全过，`ruff` 两样过；逐处改坏 13 处，处处抓住；只改注释的对照照过。
- Claude：附一的指纹对；贴在主干上树 `cea00762497b0e33600e8d58e7769bdf7b231fba`；`tests/test_t229_playoffs.py` 22 条过；提到 `manual_lists`、`TableCensus` 的测试 7 份 106 条过；`ruff` 两样过；试算日志那四条读过。整库上的数 Claude 没跑。

## 附一 参考改法（审查窗口写的；3 个文件，加 70 减 5；163 行，SHA-256 `f687468f1471b7e21aabd8fdc4334fcc345bfb2ed1923d11dd41dd74b39b8e28`，末尾留一个换行；贴在主干 `11240c4c220971c98b0b978b95f0b6354cb82876` 上）

````diff
diff --git a/docs/LEAGUE_TABLES.md b/docs/LEAGUE_TABLES.md
index e90d465..3dbc907 100644
--- a/docs/LEAGUE_TABLES.md
+++ b/docs/LEAGUE_TABLES.md
@@ -189,7 +189,7 @@ JSON 列出各季球队、场数、与上限的差额、分段时的分区（0 
   - 只列：未生效（生效时刻在截点以后）。
   - 要处理：本季截点前一场比赛也没有；队名在本季没有唯一对上；按编号找到了，但写的主客队名和库里那场不一样（写反也算）；
     加扣分的队不在表里。
-  - 附加赛照常的两种结果是「按编号找到，不进表」和「按主客队名和开球时刻找到，不进表」。
+  - 附加赛照常的三种结果是「按编号找到，不进表」「按主客队名和开球时刻找到，不进表」和「这一场自己带着轮次，本来就不进表」。
     「还没过赛季边界，要挡的这一场还没出现」只列出。
     「已过赛季边界，要挡的这一场在本季比赛里没找到」和「挡掉以后表里的队场数不够」都要处理。
     后一项只在过了赛季边界后检查这场比赛中仍在表内的球队，以免误挡正赛。
diff --git a/src/zucai/predict/goal_pricing/manual_lists.py b/src/zucai/predict/goal_pricing/manual_lists.py
index bc79366..8cbd851 100644
--- a/src/zucai/predict/goal_pricing/manual_lists.py
+++ b/src/zucai/predict/goal_pricing/manual_lists.py
@@ -45,6 +45,7 @@ OUTCOMES = {
     "fixture_matched": (OK, "单场规则对上了"),
     "fixture_absent": (PROBLEM, "日期在截点以前，没有一场对得上"),
     "fixture_pending": (LISTED, "日期在截点以后，目标里还没有"),
+    "playoff_by_round": (OK, "这一场自己带着轮次，本来就不进表"),
 }
 _ACTIONS = {
     "ruling_by_id": "改判",
@@ -70,7 +71,9 @@ def _failed(results, error):
     return _sides(game) if game else None
 
 
-def _playoff_outcome(zone, game, by_id, written, clubs, ended):
+def _playoff_outcome(zone, game, by_id, by_round, written, clubs, ended):
+    if game is None and by_round:
+        return "playoff_by_round"
     if game is None:
         return "playoff_missing" if ended else "playoff_pending"
     if by_id and written != (game.home_name, game.away_name):
@@ -83,7 +86,7 @@ def _playoff_outcome(zone, game, by_id, written, clubs, ended):
     return "playoff_by_id" if by_id else "playoff_by_names"
 
 
-def _rulings(zone, active, audit, games, aliases, clubs, *, ended, results):
+def _rulings(zone, active, audit, games, aliases, clubs, *, ended, results, outside=()):
     """Classify every list entry from the same lookups that the table builder makes."""
     owners = _owners(games)
     unique = _unique(owners)
@@ -123,8 +126,9 @@ def _rulings(zone, active, audit, games, aliases, clubs, *, ended, results):
             if original is not None:
                 row["found"] = dict(match=original.match_id, **_sides(original))
             if change.kind == "playoff":
+                by_round = change.match_id in outside or (*written, change.kickoff_utc) in outside
                 outcome = (
-                    _playoff_outcome(zone, original, by_id, written, clubs, ended)
+                    _playoff_outcome(zone, original, by_id, by_round, written, clubs, ended)
                     if games
                     else "season_empty"
                 )
@@ -182,11 +186,31 @@ class TableCensus(LeagueTables):
         self.details = {}
         self.notes = {}
         self.cutoff = cutoff
+        rows = list(rows)
+        self.outside = self._outside(rows, zones, rounds or {})
         super().__init__(rows, zones, rounds)
         for key, zone in zones.items():
             if key not in self.details and zone.adjustments:
                 self._inspect(key, zone, [], [], [])
 
+    def _outside(self, rows, zones, rounds):
+        """Known fixtures that their own round keeps out of a table with listed play-offs."""
+        listed = {
+            k for k, zone in zones.items() if any(a.kind == "playoff" for a in zone.adjustments)
+        }
+        leagues = {league for league, _ in listed}
+        found = defaultdict(set)
+        for row in rows:
+            if row["league"] not in leagues or row.get("available_utc") is None:
+                continue
+            kickoff = utc(row["kickoff_utc"])
+            key = row["league"], season_for(kickoff, row["league"])
+            label = row.get("round_name") or rounds.get(row["match_id"])
+            known = self.cutoff is None or utc(row["available_utc"]) < self.cutoff
+            if key in listed and known and not zones[key].accepts(label):
+                found[key] |= {row["match_id"], (row.get("home"), row.get("away"), kickoff)}
+        return found
+
     def _build_checkpoints(self, rows, zone):
         stamps, states = super()._build_checkpoints(rows, zone)
         first = rows[0][2]
@@ -249,7 +273,15 @@ class TableCensus(LeagueTables):
                 item["in_table"] = item["team_id"] in table.clubs
         ended = self.cutoff is None or season_bounds(key[1], key[0])[1] <= self.cutoff
         rulings = _rulings(
-            zone, active, audit, games, aliases, table.clubs, ended=ended, results=results
+            zone,
+            active,
+            audit,
+            games,
+            aliases,
+            table.clubs,
+            ended=ended,
+            results=results,
+            outside=self.outside[key],
         )
         for a in zone.adjustments:
             if a in active:
diff --git a/tests/test_t229_playoffs.py b/tests/test_t229_playoffs.py
index e7c31b7..a47f641 100644
--- a/tests/test_t229_playoffs.py
+++ b/tests/test_t229_playoffs.py
@@ -147,6 +147,10 @@ SEASON = ("中超", "2025")
 BOUNDARY = season_bounds(SEASON[1], SEASON[0])[1]
 ROWS = season(*SEASON)
 EXTRA = game("extra", "中超", "2025-03-08", 1, 4)
+# The provider's own copy arrives later. Its round alone keeps it out of the table.
+LABELLED = dict(EXTRA, match_id="late", round_name="Relegation Round")
+# A second club of the same name: the rule finds nobody, and the game stays in the table.
+TWIN = dict(ROWS[1], match_id="twin", home_id=9, home=EXTRA["home"])
 
 
 def with_rule(row, **override):
@@ -174,6 +178,24 @@ def with_rule(row, **override):
         (ROWS, with_rule(ROWS[2]), utc("2025-03-10T00:00Z"), "playoff_by_id", "ok"),
         ([*ROWS, EXTRA], with_rule(EXTRA, home="错名"), BOUNDARY, "names_differ", "problem"),
         ([], with_rule(EXTRA), BOUNDARY, "season_empty", "problem"),
+        ([*ROWS, LABELLED], with_rule(EXTRA), BOUNDARY, "playoff_by_round", "ok"),
+        ([*ROWS, LABELLED], with_rule(LABELLED, home="错名"), BOUNDARY, "playoff_by_round", "ok"),
+        ([*ROWS, LABELLED], with_rule(EXTRA, home="错名"), BOUNDARY, "playoff_missing", "problem"),
+        (
+            [*ROWS, TWIN, dict(EXTRA, match_id="late")],
+            with_rule(EXTRA),
+            BOUNDARY,
+            "playoff_missing",
+            "problem",
+        ),
+        # At the very moment of its result it is not known yet.
+        (
+            [*ROWS, LABELLED],
+            with_rule(EXTRA),
+            utc(EXTRA["available_utc"]),
+            "playoff_pending",
+            "listed",
+        ),
     ],
 )
 def test_playoff_health_report(rows, zones, cutoff, outcome, status):
@@ -187,6 +209,17 @@ def test_playoff_health_report(rows, zones, cutoff, outcome, status):
     assert manual_lists.OUTCOMES[outcome][1] in text
 
 
+def test_round_kept_beside_the_row_says_the_same_and_leaves_the_table_alone():
+    rows, zones = [*ROWS, dict(LABELLED, round_name=None)], with_rule(EXTRA)
+    census = TableCensus(iter(rows), zones, {"late": "Relegation Round"}, cutoff=BOUNDARY)
+    [entry] = census.notes[SEASON]["rulings"]
+    assert (entry["outcome"], entry["match"]) == ("playoff_by_round", "extra")
+    assert census.played == TableCensus(ROWS, {SEASON: ZONE}, cutoff=BOUNDARY).played
+    # Without any round the rule itself is still needed.
+    [entry] = TableCensus(rows, zones, cutoff=BOUNDARY).notes[SEASON]["rulings"]
+    assert entry["outcome"] == "playoff_by_names"
+
+
 def test_playoff_self_check_rejects_a_different_audit_decision(monkeypatch):
     adjust = manual_lists._adjust
 
````
