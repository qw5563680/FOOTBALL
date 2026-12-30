# T216 新模型的赛程里，同一场比赛只算一场

## 来源

- T215 写单时查出来的同类毛病（`docs/tasks/T215-shootouts-and-j1-special-season.md` 第 153–160 行），当时写明「另写 T216」。T210-3 第 188 行、T210-4 第 245 行、T230 第 193 行、T229 第 241 行也都指到这里，逐条回话见「和别的单子的关系」。
- 所有者 2026-12-21 定的：为赶进度先放下的事，都要在新模型上线前做完。
- 拆成两段。**本单先写 T216-1，现在就能开工**；T216-2（杯赛按存下的赛季分届）要用 T218-1 存下的赛季，等 #542 合并以后另写，要做的事先列在后面。
- **开工要等所有者说「做 T216-1」。**

## 大白话

- 新模型算一场球，会看两队「下一场」是哪天、什么比赛：三天后就有欧战的，这一场多半会轮换。
- 同一场比赛，库里常常存了两三份：接口一份、football-data 一份、竞彩一份。几份写的开球时间不一定一样，差几分钟、差一小时，美职有差整整一天的。日历那一步只认「开球时间一模一样」的是同一场，于是出三种错：
  1. 「下一场」指到了自己：这一场的另一份，写的时间晚一点。
  2. 「下一场」空着：下一场存了两份，有一份的对手还没认出来，程序以为同一时刻有两场，干脆不认。
  3. 「下一场」指到一场早就作废的：赛程重排以后，旧的那一份还留在日历上。
- 改成：几份是同一场的，日历里只算一场；同一时刻的两份不再互相挡；已经被别的场次替掉的作废场次，不算。
- 每天出的预测现在不看日历，一个数不变。试算用的那一版新模型，这一项的分量是 0，几率也不变，只有附件里「下一场」那一格会变。可最后一次回放要重新挑分量，所以要赶在回放以前装好。

## 怎么交

- 实现：Codex。分支 `codex/T216-1-one-match-once`，从最新的主干开；一个 PR，标题 `【AI交接】T216-1: 新模型的赛程里，同一场比赛只算一场`。
- 只改 `src/zucai/predict/goal_pricing/known_schedule.py`、`src/zucai/predict/goal_pricing/history.py`、`docs/ARCHITECTURE.md` 一句，加新测试 `tests/test_t216_one_match_once.py`。
- 审查：DeepSeek，不改工作流文件，它能合并。合并前核对：核对窗口（验收乙）。
- 合并后派一班 `operation=predict`（`history.py` 改的那两个函数，每天的正式预测也走）；另派一班试算（`trial`，`t164-pre`）。和 T215-2 挨着合并的话，两张合用一班试算。碰上定时的那一班，拿它当确认也行。
- 不改存进库、存档的任何东西，**能整个退回**。
- 期限：最后一次回放真跑（T245）以前合并、确认完。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（12-27 晚对着各 PR 的文件清单和没开工的单子查的）：
   - `known_schedule.py`：开着的 PR、写好没开工的单子都不改。
   - `history.py`：开着的 PR 都不改。没开工的 T226（第 24、176–187、225–237、555–572、641 行起、935、969、1045 行）、T215-2（第 128–176 行，主要在第 152 行）、T248（第 286–293 行）都改；本单改第 110–121 行，再在第 147 行后面加一行。段落不一样，谁后交审谁先把主干合进来。审查窗口在附一上面逐个试贴了 T226、T248、T254、T228、T249、T247、T245、T243、T239 的参考补丁，都贴得上。
   - `docs/ARCHITECTURE.md`：好几张都改，本单只改第 3400 行那一句。
2. **数法**：附三数的是每一个训练边（一场球两边各一个）的「下一场」，截点取这一场自己的开球，和体检「下一场」那一行同一个取法（`health_inputs.py` 第 294–295 行）。附三多做一件事：把「有下一场」再分成「别的比赛、同一场的另一份、取消了的」，体检分不出来。
3. **实现者拿不拿得到数据**：测试只用现造的小赛程，不联网。整库的数归核对窗口。

## 现状（主干 `8e3a4964de8e70b42ff2fe08d99a0c8515ec0fb5`；`known_schedule.py`、`history.py` 和 Claude 量数用的 `4b617552` 一个字不差）

1. **怎么算同一场**：`known_schedule.py` 第 235–249 行 `_schedule_groups`，按「赛事、开球时间、主队、客队」四样完全一样才并成一场（第 241 行）。
2. **下一场怎么找**：第 388–413 行 `next_match`，从这一场自己的开球往后看 8 天，取头一场「当时已经排定」的。同一时刻有两场排定的，就回「不知道」（第 399–400 行）。
3. **什么算「当时已经排定」**：联赛看轮次文字，没写轮次的看「两队这一季踢的场数还没满」（第 287–306 行，场数在第 285、306 行数）；杯赛、欧战看中间有没有同一赛事的别的比赛（第 369–376 行）。规矩是 T157 定的（T157 单子第 50–52 行），本单不改规矩，只改「同一场存了几份」时怎么数。
4. **取消了的也算数**：第 273 行的说明写着有意不看比赛状态。读赛程的 `history.py` 第 102–125 行也没有读状态。
5. **量出来有多少**（Claude 用附三数的；数据提交 `0e54b3705c`〔12-22 05:41〕的库，截点 2026-12-22T23:00Z，训练行 139,754 场、279,508 个边；「改了以后」是附一的补丁）：

   | 每一个边的「下一场」 | 主干 | 改了以后 |
   | --- | --- | --- |
   | 是别的比赛 | 150,036 | 150,339 |
   | 是同一场的另一份 | 66 | 12 |
   | 是取消了的场次 | 329 | 134 |
   | 空：同一时刻存了两份 | 27 | 0 |
   | 空：别的原因 | 129,050 | 129,023 |

   - 「同一场的另一份」66 个：22 个差 3 小时以内（美职 16，日职、挪超、瑞超各 2；T215 数到的就是这 22 个），44 个差 23 到 24 小时，全是美职（football-data 那一份和接口那一份差了一天，比分一样）。
   - 「同一时刻存了两份」27 个，按存了两份的那一场在哪个赛事数：美职 16、挪超 6、瑞超 4、日职 1。
   - 一共 360 个边变：取消了的 → 别的比赛 163，空 → 别的比赛 75，另一份 → 别的比赛 38，取消了的 → 空 32，同一时刻两份的空 → 别的比赛 27，另一份 → 空 16，别的比赛 → 另一场别的比赛 9。
   - 审查窗口拿新两天的一份库也数了一遍（159,004 场，截点 2026-12-24T00:00Z，训练行 144,131 场、288,262 个边）：别的比赛 156,069 → 156,353，同一场的另一份 92 → 0，取消了的 390 → 139，同一时刻存了两份 0 → 0，空 131,711 → 131,770；一共 346 个边变，三个指纹改前改后一样。「另一份 → 空」的 29 个它逐个查过，都该空：下一场在 8 天以后、三十天内没有比赛，或者美职附加赛的对阵当时还没定。
6. **改完还剩的**，都说得出原因：
   - 12 个「同一场的另一份」：全是美职 2021 到 2024，差 23 到 24 小时，接口那一份的对手还是临时身份（堪萨斯城、华盛顿、亚特兰大、蒙特利尔、奥斯汀、夏洛特）。名字并上以后，本单的规矩自己就认得出：审查窗口那份新两天的库里，这几支已经有正式名字，剩 0 个。
   - 134 个「取消了的」：没有别的场次替它的（英甲 2019-20 赛季 56、荷乙 17、葡甲 15，都是疫情停赛那一季；英甲 2026-27 赛季 12；别的零散）。照 T157 的意思留着：当时确实排在那里。
7. **不许变的**（Claude 用主干和补丁各跑一遍比过，全部一样）：训练行（指纹 `2cb7154b891dc5ca`）、积分表每一格（`a566f8a8cdd3247e`）、杯赛进度每一格（`3a5f57d3222ce5fd`）。
8. **谁会读到**：新模型的日历在四个文件里建：`t164_replay.py` 第 1088–1090 行、`t164_daily.py` 第 260 行、`health_check.py` 第 205、219、344 行、`t157_replay.py` 第 631 行。正式模型 `t148-v1` 不读；试算用的 `t164-pre` 选中的战意档是 0（`data/model/goal_pricing_t164-pre.json` 的 `selected_configuration.motivation`），几率用不上，只在附件里列出来。

## 范围（参考改法见附一，可以直接用；改了什么、为什么，在 PR 里写明）

1. **同一场只算一场**（`_schedule_groups`）。同一赛事、同主队、同客队的几份，下面两种算同一场：
   - 开球时间一样（和现在一样）；
   - 开球相差不超过 1 天、来源各不相同、写了的轮次也不打架。同一个来源不会把一场球列两遍，所以同一来源的两份照旧算两场。
   - 合起来的这一场，开球取最早那一份的。几份里有一份没取消，就算没取消。
   - 1 天是量出来的：同赛事、同主客、相差 1 天以内的对子里，没有一对是真的两场；超过 1 天的有真两场（美职 2020 年同主客隔 3 天踢两场）。
2. **自己不算自己的下一场，同一时刻的两份不互相挡**（`next_match`、`_first_of_cup`）：
   - 截点再往前收一步：不晚于这一场几份里最早的开球。杯赛进度（`CupResultHistory.context`）用同一个截点，免得杯赛往后多看一场。
   - 同一时刻、同一赛事又碰上一份的，是同一场（有一份的对手没认出来），留头一份。不同赛事的，照旧回「不知道」。
   - 数「踢了几场」改成数「几个不同的开球时刻」，两份不再顶掉一轮。
3. **被别的场次替掉的作废场次不算**（只管联赛）：取消了的场次最后再看。两队里有一队这一季没取消的场次已经满了，或者每队主客各踢一场的联赛里，同一个主客对阵另有一场没取消的，它就是旧的那一份，不当成「已经排定」。
   - 它还留在日历的索引里，只是没有资格当下一场（`tests/test_t196_standings.py` 第 216 行一带钉着这一点）。
   - 没有别的场次替它的，照旧算。
4. **读比赛状态**：`history.py` `_read_fixtures` 多读一列 `Match.status`，只给上面第 3 条用。`_read_results` 建出表来马上去掉这一列，训练行、正式模型读到的一列不多。
   - 新模型读球员也用这个函数（`t164_players.py` 第 665 行），只按编号取球队、开球，多一列不影响；交给预测的那一份（`history.py` 第 954–957 行 `fixture`）只挑固定的几样，状态带不出去。
5. **文档**：`docs/ARCHITECTURE.md` 第 3400 行「下一场只看本场后 8 天以内。」后面加三句：「同一场存了几份的只算一场：同一赛事、主客相同、来源不同、开球相差不超过 1 天、轮次不矛盾。同一时刻同一赛事的两份是同一场。联赛里取消了的场次，已有别的场次替它的不算。」
6. **测试**：新文件 `tests/test_t216_one_match_once.py`（附二，18 条）。现成的测试一条不改。

## 不做

- 不改「什么算当时已经排定」的规矩（T157 单子第 50–52 行），不改往后看 8 天。
- 回放用的是库里最后定下的开球时间，不是截点那一刻的赛程：T157 起就这样，T192 单子第 253 行写明了。本单读的取消状态也是库里最后的样子，跟它同一个道理，不另外补「当时知不知道」。
- 不改训练怎么把几份认成一场（`history.py` 的 `_groups`），不改积分表，不改杯赛进度怎么分届（T216-2）。
- 不并球队、不改队名（T237）；不改库里任何一行；不发接口请求；不用赔率或任何市场信息；BET 保持禁用。

## 验收标准

**甲、交审时（Codex）**

1. 新测试贴改前、改后各一遍：没改的主干上 18 条里 14 条不过、4 条过（过的里头三条是「两份该算两场」那一组），改完 18 条全过。前 14 条 Claude 试过，后 4 条是审查窗口补的，18 条合起来是它跑的。它把附一故意改坏 22 种，18 条合起来都抓得住。
2. 下面这些现成的测试一条不改、全过（Claude 用附一试过，都过）：`test_t157_motivation.py`、`test_t196_standings.py`、`test_t196_rules.py`、`test_t182_selection_audit.py`、`test_t182_full_features.py`、`test_t164_daily.py`、`test_t164_model.py`、`test_t164_players.py`、`test_t164_replay.py`、`test_t192_round_labels.py`、`test_t193_league_audit.py`、`test_t184_full_history.py`、`test_t185_health_check.py`、`test_t212_cache_order.py`、`test_t189_cache_bytes.py`、`test_t142_history.py`、`test_t147_goal_pricing_daily.py`、`test_t150_expected.py`、`test_t150_lineup_speed.py`、`test_t179_team_blanks.py`、`test_t181_fixture_links.py`。
3. 整套测试看 CI；`ruff check src tests`、`ruff format --check src tests` 不报错。

**乙、合并前核对（核对窗口，断网，当时最新的数据，写明提交号）**

1. 附三在主干和本 PR 各跑一遍，再比一遍：训练行、积分表、杯赛进度三个指纹一样；「同一时刻存了两份」变成 0；「同一场的另一份」剩下的逐个看，都是对手还是临时身份的；「取消了的」剩下的都没有别的场次替它。数和现状第 5 条差得多的，写明为什么（数据新了几天，会差一点）。
2. 体检各跑一遍（改前的数和改后的一起贴在 PR 上）：只有「下一场」和它下面的「天数」「类型」「缺的原因」会变，增加的条数和附三「有下一场」增加的一样；别的行一个数不变。
3. 正式预测（`t148-v1`）逐字节不变（除了时间和库的指纹）；试算 `t164-pre` 的几率逐字节不变，附件里只有「下一场」那一格变。
4. 整套测试。

**丙、合并以后（核对窗口派，Claude 核）**

1. `operation=predict` 那一班成功，正式模型还是 `t148-v1`，每一批都出预测。
2. 试算那一班成功，附件里的「下一场」没有一格是自己。

## 以后要补（记进任务表）

- **T216-2**（见下一节），新模型上线前做完。
- 改完还剩的 12 个美职的：新两天的库里已经是 0；T237-3 并完名字再跑一遍附三，还应当是 0。写进 T237-5 整库验收。
- 库里还有 `apif:128190` 这一场认错了身份（T237 单子第 430 行记着的那一例），它的「下一场」差了 27 小时，归那边拆。

## T216-2 要做的（等 #542 合并以后另写，这里先记全）

**2026-12-29 写成了单独一张：[T216-2](T216-2-cup-editions.md)，做法和数都以那边为准。** 第 1、2、4 条照做；第 3 条查过，补了几乎没有用、还会撞上 T237-1 的一条测试，不补，理由在那边「现状」第 6 条。

1. 杯赛进度按存下的赛季分届，不再靠日期猜。日期猜错的：2023 年以来挪威杯、瑞典杯 136 场，影响 113,948 个训练边里的 779 个（T218-1 单子第 184 行）；2020 年夏天拖期踢完的杯赛 43 场（韩国杯 20、日联赛杯 17、英足总杯 3，葡萄牙杯、法国杯、德国杯各 1），加上当年 8 月的欧冠、欧罗巴。
2. 有几个杯赛改成跨年踢了：挪威杯（2025-08 到 2026-05）、日联赛杯（2026-09 到 2027-03）、日天皇杯（决赛在元旦）。`known_schedule.py` 第 37 行一带还写着它们一年一届，现在的结果是「不知道」，不是错的（审查窗口读程序得的，没跑）。
3. 读不出的几种轮次写法（T237 单子第 307、361 行）：英锦标赛 `Sectional …`，日联赛杯 `1st Round - N`，亚冠精英 `League Phase West/East - N`、`Ranking of second-placed teams - N`，亚冠乙 `Zonal …`、`Inter-zonal …`，`Qualification Round - N`，解放者杯 `Qualification Round N`。
4. 每天跑的时候，截点以前就知道延期、还没定新日子的比赛，现在照旧当下一场（12-22 的库里要踢的比赛有 3 行这样，都是英甲）。改的时候，每天算和回放要用同一条规矩。

## 和别的单子的关系

- **T215-2**：不用排先后，只是 `history.py` 里改的地方挨着，谁后交审谁合一次主干。T215 单子第 10、62 行写着本单多半要改 `t157_model.py`：不用改。第 160 行想的「用训练那一份关联来并」也没用：按主客、日子、来源、轮次就认得出，省掉「关联什么时候得知」那一套。
- **T226**：改判、弃赛的比赛怎么算日程由它定（补正一第 4 款），本单不碰。
- **T254**：它把 2020 年七个联赛拖期的 200 场算回上一季，日历照赛季数场数，那年夏天的边会跟着变一点。两张谁先都行；核对时主干和 PR 用同一份程序底子比，就不受影响。
- **T245**：本单赶在最后一次回放真跑以前合并；别夹在试跑和真跑中间。
- **T210-3 第 188 行、T210-4 第 245 行**（问和赛果关联有没有关系）：日历不看赛果关联，没有关系。只有 `fdorg:567352` 那一行写着过时的日子，让 2 个边（葡超国民那两边）隔几天数错，T210-4 改那一行时一起好。
- **T230 第 157、193 行**（认成一场、接口那一行一直写着未赛的 138 对）：同一时刻、同主客，日历里本来就是一场，不是取消的，不受影响。
- **T229 第 241 行**（日职 2022 年前三场附加赛存在两个赛事名下）：日历里没有一个边受影响。可训练里它们各算了两遍：`apif:968235`、`apif:968236`、`apif:970054` 和 football-data 那三行。归小毛病清单 C64 那张单。
- **T192 第 253 行、T157 第 50–52 行**：照旧有效。

## 附一：参考改法

- 对着主干 `4b6175523efba82afb43e333163fd8615d1458b8` 出的补丁，在 `8e3a4964` 上照样贴得上，211 行、9,643 字节，SHA-256 `c3e8a61377d5f38a849b2b7662243164060ee14e92bccb04453ccab8dcb18076`（文件末尾带一个换行）。`ruff format`、`ruff check` 都过。
- Claude 写的、试过的。整套测试是审查窗口跑的（主干 `8e3a4964` 加附一和附二的前 14 条）：9,340 过，0 没过，1 跳过。

```diff
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index 1065f67..0a96234 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -110,6 +110,7 @@ def _read_fixtures(session):
         Match.kickoff_utc,
         Match.counterpart_id,
         Match.result_checked_utc,
+        Match.status,
     )
     for row in session.execute(query):
         matches[row.match_id] = dict(
@@ -121,6 +122,7 @@ def _read_fixtures(session):
             kickoff_utc=utc(row.kickoff_utc),
             counterpart_id=row.counterpart_id,
             result_checked_utc=row.result_checked_utc,
+            status=row.status,
         )
     return matches
 
@@ -145,6 +147,7 @@ def _read_results(session, fixtures, links):
     )
     if frame.empty:
         return frame
+    frame = frame.drop(columns="status")  # Only the schedule reads it.
     for name in ("kickoff_utc", "available_utc"):
         frame[name] = pd.to_datetime(frame[name], utc=True, format="ISO8601")
     for name in ("ht_home_goals", "ht_away_goals"):
diff --git a/src/zucai/predict/goal_pricing/known_schedule.py b/src/zucai/predict/goal_pricing/known_schedule.py
index dced6c7..2eefabb 100644
--- a/src/zucai/predict/goal_pricing/known_schedule.py
+++ b/src/zucai/predict/goal_pricing/known_schedule.py
@@ -18,6 +18,7 @@ from zucai.predict.goal_pricing.league_standings import league_round
 from zucai.predict.seasons import season_for
 
 _EIGHT_DAYS = pd.Timedelta(days=8)
+_ONE_DAY = pd.Timedelta(days=1)
 _UEFA = {"欧冠", "欧罗巴", "欧协联", "欧超杯", "欧洲超级杯"}
 _DRAW_KINDS = {"uefa", "cup", "tournament"}
 _PHASE_ROUND = re.compile(
@@ -222,6 +223,8 @@ class _Fixture:
     home: int
     away: int
     round_name: str | None
+    source: str | None = None
+    cancelled: bool = False
     proof: str | None = None
 
     @property
@@ -237,18 +240,48 @@ def _schedule_groups(fixtures, rounds, names):
     for row in fixtures.values() if isinstance(fixtures, Mapping) else fixtures:
         label = row.get("round_name") or rounds.get(row["match_id"])
         kickoff = utc(row["kickoff_utc"])
-        f = _Fixture(row["match_id"], kickoff, row["league"], row["home_id"], row["away_id"], label)
-        pairs[(names.get(f.league, f.league), f.kickoff, f.home, f.away)].append(f)
+        f = _Fixture(
+            row["match_id"],
+            kickoff,
+            row["league"],
+            row["home_id"],
+            row["away_id"],
+            label,
+            source=row.get("source"),
+            cancelled=row.get("status") == "cancelled",
+        )
+        pairs[(names.get(f.league, f.league), f.home, f.away)].append(f)
     canonical, aliases = [], {}
-    for members in pairs.values():
+    for members in _games(pairs.values()):
         labels = {f.round_name for f in members if f.round_name}
         label = "conflicting archived rounds" if len(labels) > 1 else next(iter(labels), None)
-        first = replace(min(members, key=_Fixture.key), round_name=label)
+        first = replace(members[0], round_name=label, cancelled=all(f.cancelled for f in members))
         canonical.append(first)
         aliases.update({f.match_id: first.match_id for f in members})
     return sorted(canonical, key=_Fixture.key), aliases
 
 
+def _same_game(game, fixture):
+    """Two sources can disagree about the day of a game, but no source lists it twice."""
+    apart = fixture.kickoff - game[0].kickoff
+    labels = {f.round_name for f in (*game, fixture)} - {None}
+    return not apart or (
+        apart <= _ONE_DAY and len(labels) < 2 and all(f.source != fixture.source for f in game)
+    )
+
+
+def _games(pairs):
+    for rows in pairs:
+        rows.sort(key=_Fixture.key)
+        game = rows[:1]
+        for fixture in rows[1:]:
+            if not _same_game(game, fixture):
+                yield game
+                game = []
+            game.append(fixture)
+        yield game
+
+
 def _season_members(fixtures, zones):
     """Infer entrants from the canonical schedule, including cancellations, never scores."""
     counts = defaultdict(Counter)
@@ -270,7 +303,10 @@ def _season_members(fixtures, zones):
 
 
 class MotivationSchedule:
-    """Schedule identities only, intentionally ignoring results, prices and status fields."""
+    """Schedule identities only, intentionally ignoring results and prices.
+
+    The status is read for one thing: a cancelled league entry that another one replaced.
+    """
 
     def __init__(self, fixtures, zones, rounds=None, *, full_profile=False):
         self._zones = zones
@@ -282,30 +318,40 @@ class MotivationSchedule:
         self._unknown_kind = "unknown" if full_profile else "other"
         canonical, self._aliases = _schedule_groups(fixtures, rounds or {}, self._competition_names)
         members = _season_members(canonical, zones)
-        seen = defaultdict(int)
+        seen, paired = defaultdict(set), set()
         approved = []
-        for fixture in canonical:
+        # Cancelled entries last: by then the games that count are all known.
+        for fixture in sorted(canonical, key=lambda f: f.cancelled):
             if self.kind(fixture.league) == "league":
                 league = fixture.league
                 season = season_for(fixture.kickoff, league)
                 zone = zones.get((league, season))
                 round_ok = league_round(fixture.round_name, zone.round_limit if zone else None)
                 club_keys = tuple((league, season, team) for team in fixture.sides)
+                pairing = league, season, *fixture.sides
+                if not fixture.cancelled:
+                    paired.add(pairing)
+                elif zone and (
+                    any(len(seen[key]) >= zone.rounds for key in club_keys)
+                    or (pairing in paired and zone.rounds == 2 * (zone.teams - 1))
+                ):
+                    round_ok = False  # Replaced: a club's season, or this pairing, is complete.
                 if round_ok is True:
                     fixture = replace(fixture, proof="regular_round")
                 elif (
-                    fixture.round_name is None
+                    round_ok is not False
+                    and fixture.round_name is None
                     and zone
                     and zone.regular_only
                     and members.get((league, season), frozenset()).issuperset(fixture.sides)
-                    and all(seen[key] < (zone.after or zone.rounds) for key in club_keys)
+                    and all(len(seen[key]) < (zone.after or zone.rounds) for key in club_keys)
                 ):
                     fixture = replace(fixture, proof="fixed_round_robin")
-                if fixture.proof is not None:
-                    for key in club_keys:
-                        seen[key] += 1
+                if fixture.proof is not None and not fixture.cancelled:
+                    for key in club_keys:  # Two rows at one instant are one game.
+                        seen[key].add(fixture.kickoff)
             approved.append(fixture)
-        self._index(approved)
+        self._index(sorted(approved, key=_Fixture.key))
 
     def kind(self, league):
         if league in self._zone_leagues:
@@ -369,11 +415,7 @@ class MotivationSchedule:
     def _first_of_cup(self, fixture, cutoff, team):
         stamps, rows = self._draws[team, self.competition(fixture.league)]
         index = bisect_left(stamps, cutoff)
-        return (
-            index < len(rows)
-            and rows[index] == fixture
-            and (index + 1 == len(rows) or rows[index + 1].kickoff != fixture.kickoff)
-        )
+        return index < len(rows) and rows[index].kickoff == fixture.kickoff
 
     def _proof(self, fixture, cutoff):
         kind = self.kind(fixture.league)
@@ -385,9 +427,15 @@ class MotivationSchedule:
             return "no_intervening_same_competition"
         return None
 
+    def clock(self, row, cutoff):
+        """The cutoff, never later than the earliest kickoff stored for the row's own game."""
+        at = min(utc(cutoff), utc(row["kickoff_utc"]))
+        own = self._row_fixture(row["match_id"])
+        return min(at, own.kickoff) if own else at
+
     def next_match(self, row, side, cutoff, *, domestic_league=None):
         kickoff = utc(row["kickoff_utc"])
-        at = min(utc(cutoff), kickoff)
+        at = self.clock(row, cutoff)
         stamps, fixtures = self._teams.get(row[f"{side}_id"], ((), ()))
         lower, upper = bisect_right(stamps, kickoff), bisect_right(stamps, kickoff + _EIGHT_DAYS)
         home_league = domestic_league or row["league"]
@@ -397,6 +445,8 @@ class MotivationSchedule:
                 break
             if proof := self._proof(fixture, at):
                 if earliest is not None:
+                    if self.competition(earliest.league) == self.competition(fixture.league):
+                        continue  # One game stored twice, once with an unnamed opponent.
                     return None  # Ambiguous simultaneously scheduled matches.
                 earliest = fixture
                 kind = self.kind(fixture.league)
@@ -511,7 +561,7 @@ class CupResultHistory:
 
     def context(self, row, side, cutoff):
         kickoff = utc(row["kickoff_utc"])
-        at = min(kickoff, utc(cutoff))
+        at = self.schedule.clock(row, cutoff)
         team = row[f"{side}_id"]
         leagues = set(self._leagues.get(team, ())) | set(self.schedule._cup_leagues.get(team, ()))
         statuses = defaultdict(list)
```

## 附二：参考测试 `tests/test_t216_one_match_once.py`

- 183 行、7,840 字节，SHA-256 `3af6f313666a353c7d5a7a6f43740e86cb92b9f29c88a8d70eb55f1e84a71a90`（文件末尾带一个换行）。前 14 条 Claude 写的，后 4 条审查窗口补的。
- 怎么跑：存成上面那个文件名，在仓库根目录 `PYTHONPATH=src:tests python -m pytest -q tests/test_t216_one_match_once.py`，断网。

```python
"""One game stored in several rows is one game in the calendar the new model reads."""

from dataclasses import replace

import pandas as pd
import pytest

from test_t142_history import KICKOFF, _fixture, db_session  # noqa: F401
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.known_schedule import CupResultHistory, MotivationSchedule
from zucai.predict.goal_pricing.league_standings import LeagueZone

KEY = ("测试联赛", "2627")
ONCE = LeagueZone(4, 6, 1, 1, True, ("https://example.org/2627",))
UNNAMED = 99
EARLY = "2026-08-31T12:00Z"


def game(key, day, home, away, label=None, *, hour=12, source="apif", league=KEY[0], status=None):
    return dict(
        match_id=key,
        source=source,
        league=league,
        home_id=home,
        away_id=away,
        kickoff_utc=f"2026-09-{day:02}T{hour:02}:00Z",
        round_name=label and f"Regular Season - {label}",
        status=status or "scheduled",
    )


def upcoming(rows, row, side="home", zone=ONCE, at=EARLY):
    found = MotivationSchedule(rows, {KEY: zone}, full_profile=True).next_match(row, side, at)
    return found and found["match_id"]


@pytest.mark.parametrize("hours", [1, 24])
@pytest.mark.parametrize("side", ["home", "away"])
def test_the_other_copy_of_a_game_is_not_its_next_match(hours, side):
    first = game("fd:1", 1, 1, 2, source="fd")
    copy = game("apif:1", 1 + hours // 24, 1, 2, 1, hour=12 + hours % 24)
    then = [game("apif:2", 6, 1, 3, 2), game("apif:3", 6, 4, 2, 2)]
    expected = "apif:2" if side == "home" else "apif:3"
    for row in (first, copy):
        assert upcoming([first, copy, *then], row, side) == expected


@pytest.mark.parametrize(
    "change",
    [
        dict(source="apif"),
        dict(round_name="Regular Season - 2"),
        dict(kickoff_utc="2026-09-02T13:00Z"),
    ],
)
def test_two_rows_of_one_source_or_two_rounds_or_further_apart_stay_two_games(change):
    first = game("a", 1, 1, 2, 1)
    second = dict(game("b", 2, 1, 2, source="fd"), **change)
    second["round_name"] = second["round_name"] or "Regular Season - 1"
    assert upcoming([first, second], first) == "b"


def test_two_copies_of_the_next_game_do_not_hide_it():
    row = game("fd:1", 1, 1, 2, source="fd")
    copies = [game("apif:2", 5, 1, 3, 2), game("apif:3", 5, 1, UNNAMED, 2)]
    assert upcoming([row, *copies], row) == "apif:2"
    # A second competition at the same instant still leaves the next match unknown.
    cup = game("cup", 5, 1, 4, league="欧冠")
    assert upcoming([row, copies[0], cup], row) is None


def test_a_copy_with_an_unnamed_opponent_does_not_fill_the_season():
    sides = [(1, 2), (1, 3), (1, 4), (2, 1), (3, 1), (4, 1)]
    played = [game(f"fd:{i}", 3 * i, h, a, source="fd") for i, (h, a) in enumerate(sides, 1)]
    copies = [
        game(f"apif:{i}", 3 * i, *(UNNAMED if t != 1 else 1 for t in pair), label=i)
        for i, pair in enumerate(sides[:3], 1)
    ]
    others = [game("fd:x", 1, 2, 3, source="fd"), game("fd:y", 1, 3, 4, source="fd")]
    rows = [*played, *copies, *others]
    assert upcoming(rows, played[4], "away") == "fd:6"


def test_a_copy_stored_earlier_does_not_let_the_cup_look_ahead():
    copy = game("apif:1", 1, 1, 2, league="德国杯", hour=11)
    row = game("fd:1", 1, 1, 2, league="德国杯", source="fd")
    later = game("apif:2", 4, 1, 3, league="德国杯")
    schedule = MotivationSchedule([copy, row, later], {}, full_profile=True)
    at = row["kickoff_utc"]
    assert schedule.next_match(row, "home", at) is None
    assert schedule.truncated(at).next_match(row, "home", at) is None
    assert CupResultHistory([], schedule).context(row, "home", at)["domestic_cup"] == 1
    assert schedule.clock(row, at).hour == 11
    assert schedule.clock(row, EARLY).day == 31


def season(sides=((1, 2), (3, 1), (1, 4), (2, 1), (1, 3), (4, 1))):
    return [game(f"g{i}", 3 * i, h, a, i) for i, (h, a) in enumerate(sides, 1)]


def test_a_cancelled_entry_is_ignored_once_the_season_is_full_without_it():
    rows = season()
    old = game("old", 7, UNNAMED, 1, 6, status="cancelled")
    assert upcoming([*rows, old], rows[1], "away") == "g3"
    # One game short of a season: nothing has replaced the cancelled one.
    assert upcoming([*rows[:-1], old], rows[1], "away") == "old"
    assert upcoming([*rows, dict(old, status="scheduled")], rows[1], "away") == "old"


def test_a_cancelled_entry_is_ignored_once_the_pairing_has_another_game():
    row, old = game("row", 1, 1, 2, 1), game("jc:1", 4, 1, 3, status="cancelled", source="jc")
    again = game("jc:2", 20, 1, 3, source="jc")
    roster = [game("r1", 2, 2, 4, 1), game("r2", 2, 4, 3, 1)]
    assert upcoming([row, old, *roster], row) == "jc:1"
    assert upcoming([row, old, again, *roster], row) is None
    # Where clubs meet more than once at home, the other game may be another round.
    twice = replace(ONCE, rounds=12)
    assert upcoming([row, old, again, *roster], row, zone=twice) == "jc:1"


def test_a_played_copy_keeps_the_game_when_the_other_row_is_cancelled():
    row = game("row", 1, 1, 2, 1)
    rows = [*season()[2:], game("jc:1", 4, 1, 3, status="cancelled", source="jc"), row]
    rows.append(game("apif:1", 4, 1, 3, 2))
    schedule = MotivationSchedule(rows, {KEY: ONCE}, full_profile=True)
    assert not schedule._row_fixture("jc:1").cancelled
    assert schedule.next_match(row, "home", EARLY)["kickoff_utc"].startswith("2026-09-04")


def test_only_the_calendar_sees_the_status(db_session):  # noqa: F811
    _fixture(db_session, "fd:1")
    _fixture(db_session, "fd:2", KICKOFF + pd.Timedelta(days=9)).status = "scheduled"
    db_session.flush()
    corpus = HistoryCorpus(db_session)
    assert {key: row["status"] for key, row in corpus._fixtures.items()} == {
        "fd:1": "finished",
        "fd:2": "scheduled",
    }
    assert "status" not in corpus._results
    assert "status" not in corpus.fixture("fd:1")


def test_two_copies_of_a_cup_draw_do_not_hide_it():
    row = game("fd:1", 1, 1, 2, source="fd")
    copies = [
        game("apif:2", 5, 1, 3, league="德国杯"),
        game("apif:3", 5, 1, UNNAMED, league="德国杯"),
    ]
    assert upcoming([row, *copies], row) == "apif:2"


def test_the_day_is_counted_from_the_earliest_copy():
    copies = [game(f"{s}:1", day, 1, 2, source=s) for day, s in enumerate(("fd", "apif", "jc"), 1)]
    copies = [dict(row, round_name="Regular Season - 1") for row in copies]
    assert upcoming(copies, copies[0]) == "jc:1"


def test_a_cancelled_entry_never_fills_the_season():
    rows = season()
    first = game("old1", 2, UNNAMED, 1, 6, status="cancelled")
    second = game("old2", 7, UNNAMED, 1, 6, status="cancelled")
    assert upcoming([*rows[:-1], first, second], rows[1], "away") == "old2"


def test_cup_results_after_the_earliest_copy_stay_unknown():
    row, copy = game("fd:1", 1, 1, 2, 1, source="fd"), game("apif:1", 2, 1, 2, 1)

    def known(key, day, sides, stage):
        cup = game(key, day, *sides, league="德国杯", hour=6)
        seen = f"2026-09-{day:02}T18:00Z"
        return dict(
            cup, round_name=stage, available_utc=seen, kickoff_utc=f"2026-09-{day:02}T06:00Z"
        )

    out = dict(known("cup:1", 1, (1, 5), "Round of 16"), kickoff_utc="2026-08-20T12:00Z")
    out["available_utc"] = "2026-08-20T20:00Z"
    later = known("cup:2", 1, (3, 4), "Quarter-finals")
    schedule = MotivationSchedule([row, copy, out, later], {KEY: ONCE}, full_profile=True)
    cups = CupResultHistory([out, later], schedule)
    assert cups.context(copy, "home", "2026-09-02T12:00Z")["domestic_cup"] is None
    alone = MotivationSchedule([copy, out, later], {KEY: ONCE}, full_profile=True)
    status = CupResultHistory([out, later], alone).context(copy, "home", "2026-09-02T12:00Z")
    assert status["domestic_cup"] == 0
```

## 附三：数数的程序（只给核对用，不放进仓库）

- 108 行、4,874 字节，SHA-256 `37e05d9c9c7d7616e9e531f81d574201d395ea70bb1c11d48628be69c9450235`。只读、断网。库要先还原好；截点写当天数据的时刻。
- 在主干的代码目录里数一遍，在本 PR 的代码目录里数一遍，再比：

```bash
PYTHONPATH=src python -B count_calendar.py 数 <库> 2026-12-22T23:00Z <输出.json>
```

```bash
python -B count_calendar.py 比 <主干.json> <本PR.json>
```

- 库里存的开球、比分、状态照原样读，不改一个字。Claude 这台机器上，一份库数一遍一分半钟左右。

```python
"""只读、断网：数新模型赛程里「下一场」指到哪里。用法：
python -B count_calendar.py 数 <库> <截点> <输出.json>
python -B count_calendar.py 比 <主干.json> <本PR.json>
"""

import hashlib
import json
import sys
from bisect import bisect_right
from collections import Counter
from pathlib import Path


def digest(items):
    h = hashlib.sha256()
    for item in items:
        h.update(repr(item).encode())
    return h.hexdigest()[:16]


def count(database, cutoff, output):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from zucai.models import Match, Result
    from zucai.predict.base import utc
    from zucai.predict.goal_pricing import history
    from zucai.predict.goal_pricing import known_schedule as ks
    from zucai.predict.goal_pricing.league_standings import LeagueTables, read_league_zones
    from zucai.predict.goal_pricing.replay import _read_session
    from zucai.predict.seasons import season_for

    corpus = history.load_corpus(Path(database), with_absences=False)
    rows = corpus._known_results(utc(cutoff))
    with Session(_read_session(Path(database))) as session:
        rounds = ks.read_schedule_rounds(session)
        status = dict(session.execute(select(Match.match_id, Match.status)).all())
        goals = select(Result.match_id, Result.home_goals, Result.away_goals)
        score = {key: (home, away) for key, home, away in session.execute(goals)}
    zones, fixtures = read_league_zones(), corpus._fixtures
    schedule = ks.MotivationSchedule(fixtures, zones, rounds, full_profile=True)
    tables = LeagueTables(rows, zones, schedule.rounds)
    cups = ks.CupResultHistory(rows, schedule)
    edges, tally, standings, progress = {}, Counter(), [], []
    for row in rows:
        kickoff = row["kickoff_utc"]
        for side in ("home", "away"):
            standings.append(tables.context(row, side, kickoff))
            progress.append(cups.context(row, side, kickoff))
            hit = schedule.next_match(row, side, kickoff)
            if hit is None:
                stamps, games = schedule._teams.get(row[side + "_id"], ((), ()))
                window = slice(
                    bisect_right(stamps, kickoff), bisect_right(stamps, kickoff + ks._EIGHT_DAYS)
                )
                proven = [g.kickoff for g in games[window] if schedule._proof(g, kickoff)]
                kind = "空，同一时刻两场" if len(proven) > 1 and proven[0] == proven[1] else "空"
            else:
                game = fixtures[hit["match_id"]]
                copy = (
                    hit["days"] <= 1.01
                    and game["league"] == row["league"]
                    and game[side + "_id"] == row[side + "_id"]
                    and score.get(hit["match_id"]) == (row["home_goals"], row["away_goals"])
                )
                members = (
                    [k for k, v in schedule._aliases.items() if v == hit["match_id"]]
                    if (status[hit["match_id"]] == "cancelled")
                    else [hit["match_id"]]
                )
                gone = all(status[key] == "cancelled" for key in members)
                kind = "同一场的另一份" if copy else "取消了的" if gone else "别的比赛"
            tally[kind] += 1
            where = fixtures[hit["match_id"]] if hit else row
            season = season_for(where["kickoff_utc"], where["league"])
            edges[f"{row['match_id']}|{side}"] = (
                kind,
                hit and hit["match_id"],
                where["league"],
                season,
            )
    result = dict(
        训练行=len(rows),
        训练行指纹=digest(sorted(r.items()) for r in rows),
        积分表指纹=digest(standings),
        杯赛进度指纹=digest(progress),
        边=len(edges),
        有下一场=sum(value[1] is not None for value in edges.values()),
        分类=dict(tally),
    )
    Path(output).write_text(json.dumps(dict(result=result, edges=edges), ensure_ascii=False))
    print(json.dumps(result, ensure_ascii=False, indent=1))


def compare(before, after):
    left, right = (json.loads(Path(p).read_text())["edges"] for p in (before, after))
    assert left.keys() == right.keys()
    changed = {key: (left[key], right[key]) for key in left if left[key][1] != right[key][1]}
    print("变了", len(changed), "条边")
    for (old, new), n in Counter((a[0], b[0]) for a, b in changed.values()).most_common():
        print(f"  {n:4d}  {old} → {new}")
    for name in ("同一场的另一份", "取消了的"):
        left_over = Counter((v[2], v[3]) for v in right.values() if v[0] == name)
        print("改后还剩", name, sum(left_over.values()), left_over.most_common())


if __name__ == "__main__":
    count(*sys.argv[2:]) if sys.argv[1] == "数" else compare(*sys.argv[2:])
```
