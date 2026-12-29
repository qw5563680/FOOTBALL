# T265 日报把高出十个点的每一场都标出来

来源：所有者 2026-12-29 03:32:39（语音转的文字，经足球项目频道带来，服务器原样抄件）：「关于这样的比赛场次得标出来，在日报上面体现。出来，」。
「这样的比赛」指我们算的赢面比赔率高出十个点以上的那些场次，就是 [T258](T258-daily-two-picks.md) 挑单关、二串一用的同一条线。
**这句话说的是要什么，没说开工；开工等所有者点头。**

T258 只列挑中的那两样。它的「以后要补」第一条写着：够格的每一场都数一遍，不只数挑中的那场。本单就是补这一条，顺带让所有者在日报上看得见。

**它帮我们比赔率多知道什么**：它自己不给模型加东西。它是同一杆秤，只是称得快：只记每天挑的那两样，要四个多月才分得清是我们准还是赔率准；够格的每一场都记，四十来天就分得清（审查窗口算的，T258 第 115 行）。

分支 `codex/T265-mark-every-match`；PR 标题 `【AI交接】T265: 日报把高出十个点的每一场都标出来`。

## 现状（主干 `344f80f0`）

- 挑法在 `src/zucai/daily_picks.py` 的 `candidates`（第 74 行起）：当天够格的每一场它都算出来了，`choose` 从里头挑一场单关、一组二串一，其余的没留下来，日报上也看不到。
- 12-06 到 12-28 中午真出过的预测，一班一班走一遍：23 天里 12 天有，一共 22 场。我们以为能中 10.9 场，赔率以为 7.7 场，真中 4 场（审查窗口算的，两份独立的算法一样）。
  T258 装上以后头一次挑是 12-29 11 点以后那一班，所以这 22 场账上一场都没有。
- 日报的大表「今日与明日预测」在 `src/zucai/digest_views.py` 的 `_goal_table`（第 480 行起），头一栏是竞彩编号。

## 范围

只动三个文件：`daily_picks.py`、`digest_views.py`、`daily_digest.py`（只多传一个参数），另改文档。**挑法、那条十个点的线、单关和二串一怎么挑，一个字不动。**

1. **记账。** 够格的每一场在同一本账 `scoreboard/daily_picks.jsonl` 里各记一行：`kind` 是 `every`，编号 `every:<比赛编号>`，内容和单关那一行一样（哪边、赔率、两边各算几成、是哪一份冻结预测）。
   一场只记头一次的数和价钱，后面的班只加新的场次，不改、不删；改了销售日也不再记第二次。和单关、二串一同时记，同样只在 11:00 到 21:59 之间记，顶班的旧模型不记，回放只结账。
2. **头一节。** 两样上面先写「今天高出十个点的 N 场（下面大表里打 ★ 的就是）：」，一场一行，按开球先后：编号、对阵、买哪边、几点开球、赢面我们算几成、赔率算几成、赔率多少。
   - 挑过、一场都没有：写「今天高出十个点的：没有。」。
   - 还没挑过、没采到赔率、顶班的模型：不写「没有」，由下面单关、二串一那两行说原因。
   - 刚装上那天，两样可能是老程序挑的，账上还没有 `every`：也不写「没有」。
   - 昨天有的，写一行每场中了没有。
   - 多一行「谁算得准：高出十个点的，出了结果的一共几场，我们以为能中几场，赔率觉得能中几场，真中几场。」作废的不算；换了模型版本从头数。
3. **大表。** 这些比赛的竞彩编号前面打「★ 」。大表本来就只列没开球的；过了零点还没开球的，星还在。账本读不出来就一颗都不打，日报照出。
4. **文档。** `docs/ARCHITECTURE.md` T258 那一段后面和 `README.md` 的日报头一节各补一两句。没有表结构变化，没有新的子命令。

## 不做

- 不改任何预测、参数、概率；赔率照旧只在模型算完以后拿来比、挑哪几场列出来，**不进球队模型**，不写进冻结的预测文件。
- 不下注，不进虚拟账户 A–F，不算进转正规程的场次；不写「推荐」「建议购买」。
- 不补记装上以前的日子；不改 `summarize` 的格式，不加 `why` 的新种类（加了，退回去的旧程序会整节读不出来）。
- 不列竞彩没开的比赛，不列让球、比分、总进球、半全场。
- 不单独发消息。

## 验收标准

**甲、离线（Codex 交审时贴结果）**

1. 够格的三场各记一行，同一场第二天再够格、换了概率换了价钱，都不再记；账里已有的行一个字节不变。
2. 头一节：按开球先后列；没有够格的写「没有」；没采到赔率、比赛已停售、今天还没挑过、刚装上那天，都不写「没有」。
3. 昨天那一行：中了、没中、还没出结果、作废各写得对；「谁算得准」照手算对得上，作废的不算，换了模型版本从头数。
4. 大表：带星和不带星的两份只差那几格，别的逐字节相同；账本坏了一颗星都不打，日报照出。
5. 没有账本文件时，整份日报和主干逐字节相同（老的 `expected_*.md` 不改）。`scoreboard/` 里除 `daily_picks.*` 以外的文件逐字节不变。
6. **退得回去**：新程序写的账，主干的程序接着读、接着结、接着挑，不报错；再换回新的也接得上。
7. T258 的老测试只改数账本的地方（参考测试里是一个小帮手函数和 7 条断言，账里多了 `every` 的行），挑法的断言一条不动。`pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

**乙、写给核对窗口（合并前）**

1. 数据分支副本上断网，主干和 PR 各跑一遍 `python -m zucai.scoreboard run`、`python -m zucai.daily_digest`，时刻固定成 11 点以后的同一个：`scoreboard/` 里只有 `daily_picks.*` 两个文件变；日报只变头一节和大表头一栏的星。
2. 拿 12-06 到 12-28 中午真出过的预测一班一班走一遍，数出来是 22 场、10.9、7.7、4。

**丙、写给 Claude（合并以后）**

1. 不另派确认运行（只动记分和日报）：看下一班 11 点以后的正式运行。列出来的场次，和 Claude 照那一班的冻结预测另算的一样；大表里的星一场不多、一场不少。
2. 第二天：昨天那几场的结果和官方赛果一样，「谁算得准」对得上手算。
3. 连着看三天都对，发回执。

## 怎么交

- 等所有者点头。和 [T249](T249-started-before-switch.md) 改的是同一批文件（`digest_views.py`、`daily_digest.py`）：写单时试过，两份参考补丁叠在一起不撞，可以同时写；谁后交审，谁先把主干合进来。
- DeepSeek 可以合并；不动流程文件；不派确认运行。能整个退：退回以后账本留着，旧程序照读。
- 别的单子也碰的地方：`daily_digest.py` 有 T225-1、T218-2、T237-4、#577，隔得远；`docs/ARCHITECTURE.md`、`README.md` 多张单子都改。

## 以后要补

- 每周成绩单里加「谁算得准」这一行，和同一天只看赔率挑的对照（T258「以后要补」第三条，本单仍不做）。
- 新模型换上满两个月时把这一行拿出来讲一次：我们以为能中的场数，和真中的差多少。
- 日报拆成两块（竞彩开的、竞彩没开的）：等 [T266](T266-ask-handicap-once.md) 问完、所有者看了答案再说。本单这一节将来就是头一块里的一部分，不用返工。

## 附一：写单时试过的

参考改法是审查窗口写的，Claude 补了「刚装上那天不写没有」一处和文档两句。全部断网，在主干 `344f80f0` 上：

- 新老测试 84 条全过，日报有关的 79 个测试文件（连 T258 那份）一共 968 条全过，`ruff` 两样都过。没跑全量测试。
- 故意改坏 6 处（记账、先后、打星、「没有」那两处），6 处都拦住。
- 审查窗口另跑过记分板、日报有关的 1,075 条，全过；故意改坏 12 处，全拦得住（在补那一处以前的版本上）；新旧程序来回换着读账本，没有报错。
- 没在数据分支的整份副本上跑过，那是乙的事。

## 附二：参考改法

从主干 `344f80f0` 起，`git apply` 贴得上。照它做、改得更简单都行，验收看行为。SHA256 `e5dc05c44de61abc8333e1b165ea5fe46e2bf11d22c147f7232e904a3af3e393`，220 行。

```diff
diff --git a/README.md b/README.md
index 615fd9d..efe4119 100644
--- a/README.md
+++ b/README.md
@@ -971,6 +971,7 @@ Actions 摘要第一行为「非购买建议 · BET 禁用 · P2 标签含义见
 **日报头一节（T258，只记账，不下注）**。北京时间每天 11:00 至 21:59，记分时从当天在售的竞彩胜平负中，
 最多挑一场单关和一组二串一。只看正式模型最看好的唯一结果，赢面比当天赔率去除抽水后高出至少 10 个百分点才入选。
 按模型赢面从高到低挑，单关须能单买，二串一须能过关且四队各异。挑定就不换，空位当天再试，回放只结账。
+够格的每一场也逐场列出、各记一笔（T265），下面大表里在编号前打 ★。
 日报按模型版本对照模型、赔率各自预计的命中次数和实际命中次数，并列出每 100 块收回多少。独立记账，不进模拟账户或转正统计。
 
 #### 每日并行实验（T34a）
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 98299f4..c8bdcbb 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -2365,6 +2365,8 @@ T258 在记分板发布后由 `daily_picks.py` 单独记账。北京时间 11:00
 `scoreboard/daily_picks.jsonl` 逐笔保存冻结预测路径和哈希、决定指纹及结算，
 `scoreboard/daily_picks.json` 保存账本哈希、当日空缺原因和分版本统计。两份文件独立校验，写失败保留原件，
 不列入 `summary.json` 的 `files`，不改 A–F、市场参考榜或转正计数。
+T265 起，够格的每一场另记一行 `kind=every`，编号 `every:<比赛编号>`，一场只记头一次的数和价钱，改了销售日也不再记。
+日报头一节逐场列出当天的，「今日与明日预测」大表在编号前打 ★；汇总里的 `every` 用来对照我们和赔率谁算得准。
 
 ## T55 预测发布时间与读取时重新选版
 
diff --git a/src/zucai/daily_digest.py b/src/zucai/daily_digest.py
index 1f2db86..74631fe 100644
--- a/src/zucai/daily_digest.py
+++ b/src/zucai/daily_digest.py
@@ -1177,6 +1177,7 @@ def generate(
             runs=(manifest or {}).get("runs", {}),
             catalog=catalog,
             sfc_issues=archived_sfc_issues(archive, feed, at),
+            marked=daily_picks.marked(archive, at),
         ),
         *absences_lines,
         *market_status_section(
diff --git a/src/zucai/daily_picks.py b/src/zucai/daily_picks.py
index a71fab5..dfe451a 100644
--- a/src/zucai/daily_picks.py
+++ b/src/zucai/daily_picks.py
@@ -1,4 +1,4 @@
-"""One single and one two-leg parlay a day where we rate our favourite above the price.
+"""Matches where we rate our favourite well above the price: all of them, one single, one double.
 
 A ledger only: picked once, settled, listed. Prices choose which matches are listed;
 they never reach a team model.
@@ -28,6 +28,7 @@ LEDGER = "scoreboard/daily_picks.jsonl"
 SUMMARY = "scoreboard/daily_picks.json"
 RULE = "own_favourite_10_points_above_price_v1"
 KINDS = {"single": "单关", "double": "二串一"}
+EVERY = "every"  # 够格的每一场，一场只记一次；光看挑的那两样，要好几年才分得清谁算得准
 BLIND = {"single": 88, "double": 78}  # 闭着眼买，每投 100 大约收回多少（官方返还约八成八）
 OPEN_HOURS = range(11, 22)  # 竞彩每天 11:00 开卖，平日 22:00 停售；停售以后不再挑
 AHEAD = 0.10  # 我们算的赢面要比赔率算的高出十个百分点；赔率先去掉竞彩抽的那一份
@@ -208,8 +209,9 @@ def advance(ledger, forecasts, catalog, results, at, *, pick=True, latest_run=No
     day, made = local.date(), {row["record_id"] for row in ledger}
     legs, reason = candidates(forecasts, catalog, results, at, latest_run=latest_run)
     why = {}
-    for kind, chosen in choose(legs).items():
-        record = f"{day}:{kind}"
+    entries = [(f"{day}:{kind}", kind, chosen) for kind, chosen in choose(legs).items()]
+    entries += [(f"{EVERY}:{leg['match_id']}", EVERY, [leg]) for leg in legs]
+    for record, kind, chosen in entries:
         if record in made:
             continue
         if not chosen:
@@ -388,6 +390,26 @@ def _today_line(kind, row, why):
     return f"- {KINDS[kind]}：{text}。"
 
 
+def _every_lines(rows, why):
+    """One line for each accepted match of this sale day."""
+    if not rows:  # 还没挑过、没有赔率、顶班的模型：下面两行会说，这里不能写成「没有」
+        looked = why and not {"no_price", "fallback"} & set(why.values())
+        return ["- 今天高出十个点的：没有。"] if looked else []
+    return [
+        f"- 今天高出十个点的 {len(rows)} 场（下面大表里打 ★ 的就是）：",
+        *(f"  - {_leg_text(row['legs'][0])}" for row in rows),
+    ]
+
+
+def _every_last_line(rows):
+    words = {"won": "中了", "lost": "没中", "void": "作废，不算", None: "还没出结果"}
+    parts = [
+        f"{_leg_text(row['legs'][0], short=True)}，{words[(row['settlement'] or {}).get('status')]}"
+        for row in rows
+    ]
+    return ["- 昨天高出十个点的：" + "；".join(parts) + "。"] if parts else []
+
+
 def _last_line(rows):
     words = {"won": "中了", "lost": "没中", "void": "作废（延期或取消），不算", None: "还没出结果"}
     parts = []
@@ -424,6 +446,30 @@ def _ledger_line(models, model):
     return f"- 记账（{since} 起）：" + "；".join(parts) + "。"
 
 
+def _claim_line(models, model):
+    """Every accepted match, so it takes months and not years to see whose number is right."""
+    row = (models or {}).get(model.name, {}).get(model.version, {}).get(EVERY)
+    if not row or not (played := row["won"] + row["lost"]):
+        return "- 谁算得准：高出十个点的，还没有一场出结果。"
+    return (
+        f"- 谁算得准：高出十个点的，出了结果的一共 {played} 场，"
+        f"我们以为能中 {row['expected_model']:.1f} 场，"
+        f"赔率觉得能中 {row['expected_price']:.1f} 场，真中 {row['won']} 场。"
+    )
+
+
+def marked(archive, at):
+    """Accepted matches, for the star in the big table (it only shows those not yet started)."""
+    try:
+        ledger, state = read(archive)
+        if state is None or instant(state["as_of_utc"]) > instant(at):
+            return set()
+        return {row["legs"][0]["match_id"] for row in ledger if row["kind"] == EVERY}
+    except Exception:
+        LOG.exception("每日两样读不出来，大表不打星")
+        return set()
+
+
 def section(archive, at, model):
     """The report's first chapter; a broken ledger costs one line, never the report."""
     title = ["", "## 今天挑的单关和二串一（只记账，不下注）", ""]
@@ -433,19 +479,31 @@ def section(archive, at, model):
             return []
         local = instant(at).astimezone(BEIJING)
         day, last = local.date(), state["today"] or {}
-        by_day = defaultdict(dict)
+        by_day, every = defaultdict(dict), defaultdict(list)
         for row in ledger:
-            by_day[row["sale_day"]][row["kind"]] = row
+            if row["kind"] == EVERY:
+                every[row["sale_day"]].append(row)
+            else:
+                by_day[row["sale_day"]][row["kind"]] = row
+        for rows in every.values():
+            rows.sort(key=lambda row: (instant(row["legs"][0]["kickoff_utc"]), row["record_id"]))
         today = by_day.get(day.isoformat(), {})
+        yesterday = (day - timedelta(days=1)).isoformat()
         why = last["why"] if last.get("sale_day") == day.isoformat() else {}
         lines = [
             *(
                 ["- 今天的：11 点开卖以后再挑。"]
                 if local.hour < OPEN_HOURS.start
-                else [_today_line(kind, today.get(kind), why) for kind in KINDS]
+                else [
+                    # 装上的那天，两样可能是老程序挑的：那时不能说「没有」
+                    *_every_lines(every.get(day.isoformat()), {} if today else why),
+                    *(_today_line(kind, today.get(kind), why) for kind in KINDS),
+                ]
             ),
-            _last_line(by_day.get((day - timedelta(days=1)).isoformat(), {})),
+            *_every_last_line(every.get(yesterday, ())),
+            _last_line(by_day.get(yesterday, {})),
             _ledger_line(state["models"], model),
+            _claim_line(state["models"], model),
             "- 挑法：只看我们自己最看好的那个结果，赢面比赔率算的高出十个点（一成）以上才挑，"
             "够格的里头挑把握最大的；开卖以后挑一次就不改，没有就空着。",
         ]
diff --git a/src/zucai/digest_views.py b/src/zucai/digest_views.py
index bd77870..90b7820 100644
--- a/src/zucai/digest_views.py
+++ b/src/zucai/digest_views.py
@@ -477,7 +477,7 @@ def _half_full(row):
     return f"{probs}；占比 {half['share']:.4f}（{tier}，{half['share_ht_matches']} 场）"
 
 
-def _goal_table(rows, batch, frozen_rows, checked_at):
+def _goal_table(rows, batch, frozen_rows, checked_at, marked=()):
     lines = [
         "| 竞彩编号 | 北京开球 | 联赛 / 对阵 | "
         f"进球定价（实验，{_text(batch['formal_model_version'])}）"
@@ -491,7 +491,8 @@ def _goal_table(rows, batch, frozen_rows, checked_at):
             matchup += f"；{JC_BACKUP_LABEL}"
         if row.get("jc_sale_status") == "not_yet_on_sale":
             matchup += "；竞彩未开售"
-        cells = [_text(row.get("jc_num")), _local(row["kickoff_utc"]), matchup]
+        star = "★ " if row["match_id"] in marked else ""
+        cells = [star + _text(row.get("jc_num")), _local(row["kickoff_utc"]), matchup]
         if row["status"] != "predicted":
             cells.extend([f"未生成（{_text(row.get('reason'))}）", "—", "—", "—"])
         else:
@@ -533,7 +534,9 @@ def _goal_table(rows, batch, frozen_rows, checked_at):
     return lines
 
 
-def _batch_section(path, batch, repository, now, matches, displayed_ids, runs, *, display_rows):
+def _batch_section(
+    path, batch, repository, now, matches, displayed_ids, runs, *, display_rows, marked=()
+):
     lines = []
     lines.extend(
         [
@@ -566,7 +569,7 @@ def _batch_section(path, batch, repository, now, matches, displayed_ids, runs, *
     if displayed_ids is not None:
         displayed_ids.update(row["match_id"] for row in rows)
     if goal_pricing:
-        return [*lines, *_goal_table(rows, batch, frozen_rows, checked_at)]
+        return [*lines, *_goal_table(rows, batch, frozen_rows, checked_at, marked)]
     has_half = any(row.get("half_full_time") for row in rows)
     lines.extend(
         [
@@ -650,6 +653,7 @@ def forecast_sections(
     latest=None,
     kickoffs=None,
     exclusions=None,
+    marked=(),
 ):
     now = now or datetime.combine(today, time.min, BEIJING)
     matches = matches or {}
@@ -735,6 +739,7 @@ def forecast_sections(
                     displayed_ids,
                     runs,
                     display_rows=rows,
+                    marked=marked,
                 )
             )
             shown.update(row["match_id"] for row in rows)
```

## 附三：参考测试（改 `tests/test_t258_daily_picks.py`）

SHA256 `aee47076df7491f8f6b552736d925b34055d5f08092953ef97de19443991d3bf`，185 行。

```diff
diff --git a/tests/test_t258_daily_picks.py b/tests/test_t258_daily_picks.py
index 407065a..5769a42 100644
--- a/tests/test_t258_daily_picks.py
+++ b/tests/test_t258_daily_picks.py
@@ -90,8 +90,9 @@ def advance(rows, catalog, *, at=NOON, ledger=(), results=None, **options):
     return daily_picks.advance(list(ledger), rows, catalog, results or {}, at, **options)
 
 
-def picked(ledger):
-    return {r["record_id"]: [leg["match_id"] for leg in r["legs"]] for r in ledger}
+def picked(ledger, kinds=tuple(daily_picks.KINDS)):
+    rows = [r for r in ledger if r["kind"] in kinds]
+    return {r["record_id"]: [leg["match_id"] for leg in r["legs"]] for r in rows}
 
 
 def test_picks_our_favourite_well_above_the_price_surest_first():
@@ -142,9 +143,9 @@ def test_ties_teams_and_withdrawn_matches():
         "2027-01-09:double": ["jc:11", "jc:12"],
     }
     ledger, _ = advance([rows[1], rows[2]], sale(11, 13))
-    assert ledger == []  # 同一支队不能占两场
+    assert picked(ledger) == {}  # 同一支队不能占两场
     gone = sale(11, 12) + sale(11, status="Refund", captured="2027-01-09T04:00:00Z")
-    assert advance(rows, gone)[0] == []
+    assert picked(advance(rows, gone)[0]) == {}
 
 
 def test_a_match_after_midnight_belongs_to_the_day_it_was_sold():
@@ -170,7 +171,7 @@ def test_a_pick_never_changes_and_an_empty_place_may_be_filled_later():
         *(match(n, HOME, PRICES, run="9002-1", generated="2027-01-09T11:10:00Z") for n in (5, 6)),
     ]
     again, _ = advance(ROWS[:1] + later, sale(1, 5, 6, single=(1, 5)), at=evening, ledger=ledger)
-    assert json.dumps(again[:1], sort_keys=True) == frozen
+    assert json.dumps(again[: len(ledger)], sort_keys=True) == frozen
     assert picked(again)["2027-01-09:double"] == ["jc:5", "jc:6"]
     changed = json.loads(json.dumps(again))
     changed[0]["legs"][0]["sp"] = 9.9
@@ -380,7 +381,7 @@ def test_latest_catalog_as_of_decision_uses_only_the_had_flags():
     ledger, _ = advance(ROWS, catalog)
     assert picked(ledger) == {"2027-01-09:single": ["jc:2"], "2027-01-09:double": ["jc:2", "jc:3"]}
     moved = sale(2, captured="2027-01-09T04:00:00Z", day="2027-01-10")
-    assert not advance(ROWS, moved + catalog)[0]
+    assert picked(advance(ROWS, moved + catalog)[0]) == {}
 
 
 @pytest.mark.parametrize("change", [{"published_utc": None}, {"status": "excluded"}])
@@ -513,10 +514,10 @@ def test_later_model_keeps_old_decision_bytes_and_starts_its_own_counts(tmp_path
     daily_picks.update(tmp_path, {}, new_rows, {}, NOON + timedelta(minutes=1))
     assert (tmp_path / daily_picks.LEDGER).read_bytes().startswith(original)
     ledger, state = daily_picks.read(tmp_path)
-    assert len(ledger) == 2
+    assert len(picked(ledger)) == 2
     versions = state["models"][MODEL.name]
-    assert set(versions[MODEL.version]) == {"single"}
-    assert set(versions["t164-v2"]) == {"double"}
+    assert set(versions[MODEL.version]) == {"single", "every"}
+    assert set(versions["t164-v2"]) == {"double", "every"}
 
 
 def test_a_later_ledger_is_invisible_to_an_earlier_report(tmp_path, monkeypatch):
@@ -548,3 +549,124 @@ def test_two_equal_favourites_are_no_favourite():
     # 主胜高出 11 个点，但和客胜并列第一
     row = match(1, (0.4, 0.2, 0.4), (3.2, 3.3, 2.1))
     assert not advance([row], sale(1, single=(1,)))[0]
+
+
+EVERY = (daily_picks.EVERY,)
+
+
+def test_every_accepted_match_is_kept_once_in_its_first_numbers():
+    ledger, _ = advance(ROWS, sale(1, 2, 3, 4))
+    assert picked(ledger, EVERY) == {f"every:jc:{n}": [f"jc:{n}"] for n in (2, 1, 3)}
+    evening = dict(run="9002-1", generated="2027-01-09T11:10:00Z")
+    moved = [match(1, (0.95, 0.03, 0.02), PRICES, **evening), match(5, HOME, PRICES, **evening)]
+    later, _ = advance(moved, sale(1, 5), at=NOON + timedelta(hours=7), ledger=ledger)
+    assert later[: len(ledger)] == ledger
+    assert list(picked(later[len(ledger) :], EVERY)) == ["every:jc:5"]
+    # 改了销售日，还是同一场，不再记第二次
+    tomorrow = [match(1, HOME, PRICES, generated="2027-01-10T04:10:00Z")]
+    tomorrow[0].update(kickoff_utc="2027-01-10T15:00:00Z")
+    tomorrow[0]["market"]["snapshot_utc"] = "2027-01-10T03:20:00Z"
+    on_sale = sale(1, day="2027-01-10", captured="2027-01-10T03:20:00Z")
+    again, today = advance(tomorrow, on_sale, at=NOON + timedelta(days=1), ledger=later)
+    assert today["candidates"] == 1 and again == later
+
+
+def test_whose_number_is_right_counts_only_matches_that_were_played():
+    ledger, _ = advance(ROWS, sale(1, 2, 3, 4))
+    results = {"jc:1": result(1, 0), "jc:2": result(0, 0), "jc:3": CANCELLED}
+    settled, _ = advance([], [], at=NOON + timedelta(hours=60), ledger=ledger, results=results)
+    models = daily_picks.summarize(settled)
+    row = models["goal-pricing"]["t164-v1"][daily_picks.EVERY]
+    assert (row["picked"], row["settled"], row["won"], row["lost"], row["void"]) == (3, 3, 1, 1, 1)
+    assert (row["expected_model"], row["expected_price"]) == (1.32, 1.05)  # 0.62 ＋ 0.70
+    assert daily_picks._claim_line(models, MODEL) == (
+        "- 谁算得准：高出十个点的，出了结果的一共 2 场，"
+        "我们以为能中 1.3 场，赔率觉得能中 1.1 场，真中 1 场。"
+    )
+    other = SimpleNamespace(name="goal-pricing", version="t164-v2")
+    assert "还没有一场出结果" in daily_picks._claim_line(models, other)
+
+
+def test_the_chapter_lists_every_match_by_kickoff(tmp_path, monkeypatch):
+    (tmp_path / "scoreboard").mkdir()
+    rows = [*ROWS, match(5, HOME, PRICES, kickoff="2027-01-09T12:00:00Z")]
+    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, 3, 4, 5))
+    daily_picks.update(tmp_path, {}, rows, {}, NOON)
+    lines = daily_picks.section(tmp_path, NOON, MODEL)
+    assert lines[3] == "- 今天高出十个点的 4 场（下面大表里打 ★ 的就是）："
+    assert [line[4:9] for line in lines[4:8]] == ["周六005", "周六001", "周六002", "周六003"]
+    assert lines[4] == (
+        "  - 周六005 主5–客5 主胜（01-09 20:00 开球，赢面我们算七成、赔率算五成六，赔率 1.60）"
+    )
+    assert lines[8].startswith("- 单关：") and "昨天高出十个点的" not in "\n".join(lines)
+    assert daily_picks.marked(tmp_path, NOON) == {"jc:1", "jc:2", "jc:3", "jc:5"}
+    assert daily_picks.marked(tmp_path, NOON - timedelta(seconds=1)) == set()
+    midnight = NOON + timedelta(hours=12)
+    assert daily_picks.marked(tmp_path, midnight) == {"jc:1", "jc:2", "jc:3", "jc:5"}
+    known = {"jc:5": result(2, 0, available="2027-01-09T14:00:00Z")}
+    daily_picks.update(tmp_path, {}, [], known, midnight)
+    text = "\n".join(daily_picks.section(tmp_path, midnight, MODEL))
+    assert "- 昨天高出十个点的：主5–客5 主胜，中了；主1–客1 主胜，还没出结果；" in text
+    assert "今天高出十个点的" not in text
+
+
+@pytest.mark.parametrize(
+    ("catalog", "said"), [(sale(4), True), (None, False), (sale(4, status="Refund"), False)]
+)
+def test_none_is_only_said_after_looking(tmp_path, monkeypatch, catalog, said):
+    (tmp_path / "scoreboard").mkdir()
+    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: catalog)
+    daily_picks.update(tmp_path, {}, ROWS, {}, NOON)
+    none = "- 今天高出十个点的：没有。"
+    assert (none in daily_picks.section(tmp_path, NOON, MODEL)) is said
+    lines = daily_picks.section(tmp_path, NOON + timedelta(days=1), MODEL)  # 今天还没挑过
+    assert "- 单关：今天没挑成。" in lines and none not in lines
+
+
+@pytest.mark.parametrize("why", [{}, {"double": "none_double"}])
+def test_the_day_it_is_installed_never_denies_a_pick_already_made(tmp_path, monkeypatch, why):
+    kept = set(daily_picks.KINDS) - set(why)
+    ledger, today = advance(ROWS, sale(1, 2, 3, 4, single=(1,)))
+    before = [row for row in ledger if row["kind"] in kept]
+    state = dict(as_of_utc=NOON.isoformat(), models=daily_picks.summarize(before))
+    state["today"] = {**today, "why": why}
+    monkeypatch.setattr(daily_picks, "read", lambda _archive: (before, state))
+    text = "\n".join(daily_picks.section(tmp_path, NOON, MODEL))
+    assert "- 单关：周六001" in text and "今天高出十个点的" not in text
+
+
+def test_the_big_table_puts_a_star_before_those_matches_only(digest_archive, tmp_path, monkeypatch):
+    from zucai import daily_digest
+    from zucai.digest_views import forecast_sections
+
+    row = {"status": "excluded", "reason": "样例", "league": "测试联赛", "forecast_path": "f"}
+    rows = [
+        {**row, "match_id": f"jc:{n}", "jc_num": f"周六{n:03d}", "home": "甲", "away": "乙"}
+        | {"kickoff_utc": "2027-01-09T15:00:00Z"}
+        for n in (1, 2)
+    ]
+    batch = {"batch_id": "b", "generated_utc": "2027-01-09T04:10:00Z", "predictions": rows}
+    batch.update(formal_model=MODEL.name, formal_model_version=MODEL.version)
+
+    def table(**options):
+        day, latest = NOON.date(), {row["match_id"]: row for row in rows}
+        batches = [(day.isoformat(), "f", batch)]
+        return forecast_sections(batches, day, "o/r", now=NOON, latest=latest, **options)
+
+    plain, stars = table(), table(marked={"jc:2"})
+    assert [a == b for a, b in zip(plain, stars, strict=True)].count(False) == 1
+    assert [x[:9] for x in stars if "周六" in x[:9]] == ["| 周六001 |", "| ★ 周六002"]
+
+    seen = []
+    monkeypatch.setattr(daily_picks, "marked", lambda *_args: {"jc:2"})
+    monkeypatch.setattr(
+        daily_digest, "_forecast_sections", lambda *_a, marked, **_k: seen.append(marked) or []
+    )
+    generate(digest_archive, tmp_path / "out", now=REPORT_TIME, run_id="offline-1")
+    assert seen == [{"jc:2"}]
+
+
+def test_a_broken_ledger_puts_no_star(tmp_path):
+    (tmp_path / "scoreboard").mkdir()
+    (tmp_path / daily_picks.LEDGER).write_bytes(b"{}\n")
+    assert daily_picks.marked(tmp_path, NOON) == set()
```
