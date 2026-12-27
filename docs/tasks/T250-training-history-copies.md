# T250 旧模型越练越慢：选训练行时，别每查一格就把几千条对照整份抄一遍

## 来源

- 小毛病清单 C31 里剩下的那一样：旧模型（dixon-coles）从 2026-12-18 晚上起一下子变慢，后台那一步到今天每一班都没练完。
- 原因和改法是审查窗口 2026-12-27 找到、在整库的赛果那一部分上试出来的（当天 18:47 又补了第三处）。Claude 对过主干的程序行号，从两班的日志里重数了用时，读完参考改法，在主干副本上装过、过了 `ruff`，没有执行。
- 新模型上线前修好：正式模型哪天出不来，当天的预测就靠旧模型现练一遍。

## 大白话

- 旧模型现在是替补。12-18 变慢以前，它把 29 个赛事练完要 18 分钟；12-22 那回真顶班，练了 50 分钟，赶上了；照今天两班的日志推，要 70 分钟以上，碰上慢的机器还要久。出预测那一步一共只给 110 分钟，前面还要还原数据、先让正式模型试。再慢下去，真要它顶班那天就来不及，那一班没有预测。
- 慢的不是算，是抄。程序把「哪两行是同一场」的对照（几千条）挂在数据表身上；用的那个库，每查一格都把挂着的东西整份抄一遍。对照越多，抄的次数越多，每次也越厚。
- 改法：先把行抄成普通的小本子，再查小本子；一场一场、一支队一支队取小块的那两段，改成一遍数完。选出来的比赛、练出来的模型一个数都不变。
- 每天给所有者的预测不变：正式模型不走这几段程序。

## 怎么交

- 分支 `codex/T250-training-history-copies`，从最新的主干开；一个 PR，标题 `【AI交接】T250: 旧模型选训练行时不再把几千条对照整份抄一遍`。
- 先做 T246（急修），再做本单。
- 不动工作流文件，DeepSeek 能合。合并后核对窗口派一班 `operation=predict` 确认就够：旧模型后台就在出预测那个作业里；这一种运行不进采集电脑（竞彩那一步照 `football-feeds.yml` 第 1561 行跳过），采集电脑开没开都能跑。它照样要拿写数据那把锁（第 59 行），派之前看队列，空着才派。
- 可以整个退，退了就是回到慢的老样子。

## 现状（主干 `e44777c7`；`predict/pooled.py`、`predict/dixon_coles.py`、`cloud_predict.py` 和 `c4d8997a` 上是同一份）

1. 读历史的时候，`predict/backtest.py` 第 244–279 行把已经核实的同场对照（`verified_result_links`）、没定的重叠、跨天的决定这些名单都挂在表的 `attrs` 上。
2. 有三段程序一条一条地查这张表、一小块一小块地取。pandas 每取一格、每取一小块，都把整份 `attrs` 抄一遍（审查窗口量的：抄一次芬超 4 毫秒、瑞超 6 毫秒、美职 14 毫秒）：
   - `predict/pooled.py` 的 `_linked_groups`（第 142–229 行）：第 182 行 `indexed.loc[…]` 每个指针查一次；第 205–210 行 `indexed.at[…]` 每条对照查一两次。
   - `predict/pooled.py` 的 `select_training_history`（第 360–389 行）：第 372–379 行，同一场有几行的，每一场 `groupby` 取一小块出来比比分。
   - `predict/dixon_coles.py` 的 `fit`，第 208–221 行（只有合起来练的 9 个赛事走：欧战、德国杯、意大利杯、英格兰杯赛、西班牙杯赛、日联赛杯、韩国杯、亚冠精英，加上欧国联——它在 `data/model/params.json` 里没写，是 `predict/parameters.py` 第 65–79 行跑的时候换上的）：数每支球队在各赛事踢了几场，`groupby` 一支队取一小块。
3. 每练一个赛事，前两段要跑好几回（每个截点一回），第三段每拟合一次跑一回。没有对照的英超、西甲一点不慢；慢的是接口有老历史的瑞超、挪超、日职、芬超、美职，和用到它们的合池（日联赛杯、亚冠精英、欧战）。
4. 日志里的用时（Claude 照「训练成功」那几行的时刻减出来的，秒）：

   | 班 | 机器在哪 | 英冠 | 瑞超 | 挪超 | 日职 | 芬超 | 到顶时 |
   | --- | --- | --- | --- | --- | --- | --- | --- |
   | 第 582 班（12-27 03:13 到顶） | canadaeast | 11 | 241 | 348 | 477 | 102 | 练完 14 个，美职练了 276 秒没练完 |
   | 第 583 班（12-27 13:13 到顶） | eastus2 | 21 | 462 | 663 | 练了 285 秒没练完 | 没轮到 | 练完 11 个 |

   变慢以前最后跑完的那一班（第 504 班，12-18 19:25）：29 个一共 1,073 秒（英冠 11、瑞超 20、挪超 25、日职 15、芬超 6、美职 46、欧战 661）。
5. 谁会走到这三段：旧模型（顶班 `cloud_predict.py` 第 214–282 行、后台陪跑）、射正和 xG 两条实验线（`experiments/shots_fit.py` 第 105 行）、跨联赛评分那条实验线（`experiments/global_rating_runtime.py` 第 91 行）、并队那一步的核对（`identity_gate_evidence.py` 第 213–229 行）、几份回测。**正式模型和新模型每天出预测不走**：`goal_pricing/history.py` 第 35 行只从 `pooled.py` 引了 `SOURCES`、`_known_training_history`、`source_eligible_history` 三样，本单都不改。最后一次回放（`t164_replay.py`）也不走；最早那版回放（`goal_pricing/replay.py`）里的旧模型对照走。
   第三段除了上面这些，凡是合起来练旧模型的地方都走；存下来的那本表（`team_training_leagues`）只在旧模型自己出预测时读（同一个文件第 343–344 行）。
6. 几道时间的顶：后台陪跑 1,495 秒（`scripts/publish-football-experiments.sh` 第 136–137 行）；顶班没有自己的顶，靠出预测那一步的 110 分钟（`football-feeds.yml` 第 1134 行）和整个作业的 130 分钟（第 1099 行）。

## 范围

1. `_linked_groups`：开头把行抄成一本普通的字典（比赛编号 → 那一行），第 182 行和第 205–210 行改成查字典，不再查 `indexed`。
2. `select_training_history`：第 372–379 行改成按集合算一遍（每一场有几种比分、有没有竞彩或 football-data 的行），不再一场一场取小块。
3. `DixonColes.fit`：第 208–221 行改成数「球队＋联赛」的普通计数，不再一支队一支队取小块。存进模型的那本表照旧：球队、联赛都按先后排好，数是普通整数。
4. 选出来的行、行的先后、写在 `attrs` 里的名单（`unresolved_score_conflict_rows` 这些）和报错的话，和改以前一样。
5. 新测试一份（参考 `tests/test_training_history_scales.py`，6 条）：数「抄了几遍」，5 场和 40 场要一样多，6 支队和 12 支队也要一样多；另外 4 条钉住老测试没钉住的地方（见验收甲第 2 条）。

参考改法是附一，两个程序文件（`pooled.py` +14 −16，`dixon_coles.py` +9 −14）加一份测试（115 行）；不是必须照抄，做到上面五条就行。

## 不做

- 不改旧模型怎么算、用什么参数、选哪些比赛。
- 不动几道时间的顶，不动工作流文件。
- 同样会抄整份对照、可是不值得动的两处不动（用时是审查窗口量的）：`predict/pooled.py` 的 `legacy_linked_representatives` 第 277 行，欧战读库时走一次、3.6 秒，别的赛事 0 秒；`source_result_quarantine.py` 第 300、308 行，要有跨天的决定才走，那份决定（`t68-cross-day.json`）现在是空的，0 秒。
- 不动正式模型、新模型和它们读的数据，所以不用跑体检命令。
- 欧战那一块练得久是真的在算（见「以后要补」），这次不动。

## 会跟着变的一样（先说明，不算出岔子）

旧模型后台跑得完的那些班，跟在它后面、等它结果的几条实验线（射正、xG、跨联赛评分）会恢复出数；12-18 晚上起它们每一场都写「未生成」，原因就是旧模型超时。赶上慢的机器，后台那一步还是会到顶（见验收丙第 2 条），那一班照旧写「未生成」。它们照现在的规矩另存、另计分，不进日报；去留由所有者定，不在本单。那一步自己有 30 分钟的计算上限（`football-feeds.yml` 第 1183 行），不会把整班拖长。

## 验收标准

甲、测试（Codex）
1. `pytest -q` 全绿；`ruff check src tests`、`ruff format --check src tests` 通过。PR 里贴 `git diff --stat`，程序只动 `predict/pooled.py`、`predict/dixon_coles.py` 两个文件。
2. 新测试钉住五样：抄的遍数和比赛多少无关；合起来练的时候，抄的遍数和球队多少无关，存进去的那本表先后和数的类型照旧；没有赛果的接口锚点放在对照的哪一边都不多给身份（两条）；只有客队进球不一样也算比分打架、要放一边；老读法（`legacy_source_policy`）遇到两种比分照旧留那一行代表。把新测试先拿到没改的主干上跑：6 条里前两样那 2 条不过，另外 4 条过。
3. 故意把三段各改坏一处，写明新测试或老测试抓得到。

乙、整库比对（核对窗口，合并前，断网）
1. 下面 8 个赛事，改前改后各练一遍 `train()`：美职、日职、瑞超、挪超、芬超、日联赛杯、亚冠精英、英超。每一次拟合的队数、行数、步数、最后的值一样；模型文件里的内容逐项一样（存进去的参数文件路径除外）。（日联赛杯、亚冠精英是合起来练的，第三段靠它们验。）别的 21 个审查窗口在赛果那一部分上比过，全一样，不用重跑。
2. 当天的正式预测，逐场那一段逐字节相同。
3. 改后的树上让正式模型故意出错，走一遍真顶班：29 个赛事练完一共多少秒、有没有预测。审查窗口那台机器上改后 29 个合计 2,376 秒，没走过真顶班那条路。
4. 每个赛事改前改后各多少秒，列成表贴在 PR 上。

丙、合并后（核对窗口派一班 `predict`，Claude 核）
1. **过不过看这一条**：瑞超、挪超、日职、芬超、美职，每一个的用时都不到改以前的四分之一。机器快慢能差一倍，所以拿同一班英冠的用时当尺子（英冠没有对照，这次改动不影响它；上面两班瑞超都是英冠的 22 倍、挪超都是 32 倍，尺子稳；变慢以前英冠也是 11 秒）：

   | 用时是同一班英冠的几倍 | 瑞超 | 挪超 | 日职 | 芬超 | 美职 |
   | --- | --- | --- | --- | --- | --- |
   | 变慢以前（第 504 班，12-18） | 1.8 | 2.3 | 1.4 | 0.5 | 4.2 |
   | 改以前（第 582 班） | 22 | 32 | 43 | 9 | 25 倍时到顶，没练完 |
   | 改以后不超过 | 5.5 | 8 | 11 | 2.3 | 15 |
   | 审查窗口那台机器，改以后 | 3.4 | 4.7 | 6.5 | 1.8 | 11.7 |

   当班没轮到的，下一班再看。
2. 后台那一步练完几个、停在哪个赛事、各多少秒，照实记，不当过不过的线。照审查窗口的数推（Claude 推的），快的机器约 1,200 到 1,450 秒，赶得上 1,495 秒的顶；慢的机器约 2,400 到 2,700 秒，赶不上，差在欧战，那是真的在算（第 504 班那会儿欧战也要 661 秒）。
3. 第 1 条连着两班不过，才停下来查。
4. 正式预测的模型、参数指纹和前一班一样；日报没有多出奇怪的行。

## 以后要补（记进任务表）

- **欧战还要二十来分钟**（审查窗口那台机器上改后 1,321 秒，占 29 个合计的一多半）：是真算得久，近 8 周那 4 次回看各要 5 分钟上下。提速会改到小数点后很远的数，本单不动。真顶班要是还嫌慢，先看这一块。

## 和别的单子的关系

- **会不会改到同一个文件**：开着的 11 张 PR（#388、#497、#542、#545、#546、#548、#550、#551、#553、#554、#555）没有一张动这两个文件（Claude 12-27 18:55 对过文件清单）；审查窗口拿改法和 #388、#497 以外的 9 张各试合过，没有冲突。写好没开工的 T210-4、T226、T243、T245、T247、T248、T249 也都不动它们。
- T226 补正一、T237 补充三引了 `pooled.py` 第 314–331 行（T237-2 要读第 327 行记下的 `unverified_source_rows`）：本单不动那几行，装上以后往上挪 2 行。
- T246：两张互不影响，T246 先做；要是哪天真碰上它说的那种毛病，顶班的就是旧模型。

## 附：审查窗口试出来的（数都是它的，Claude 没跑）

- 数据：整库的赛果那一部分；它自己的机器；`train()` 一个赛事一个赛事跑，秒：

  | 赛事 | 改前 | 改后 | 赛事 | 改前 | 改后 |
  | --- | --- | --- | --- | --- | --- |
  | 美职 | 2,474 | 131 | 挪超 | 556 | 53 |
  | 欧战 | 1,719 | 1,321 | 瑞超 | 401 | 38 |
  | 日职 | 846 | 73 | 芬超 | 168 | 21 |
  | 亚冠精英 | 775 | 72 | 其余 21 个（减出来的） | 625 | 628 |
  | 日联赛杯 | 605 | 39 | **29 个合计** | **8,169** | **2,376** |

- 29 个赛事每一次拟合（队数、行数、步数、最后的值）都一样；存下来的模型，除了参数文件放在哪个文件夹那一项，没有一处不同。
- 新测试 6 条：没改的主干上 2 条不过、4 条过；改完全过。故意改坏 13 处（`pooled.py` 8 处、`dixon_coles.py` 5 处）都抓得到。
- 整套测试 9,279 过、0 没过、1 跳过（底子是主干 `c4d8997a` 加 T246 那处修法）。
- 没试的：带技术数据的整库、GitHub 的机器、真顶班一次。

### 附一：参考改法（审查窗口写的、试过的；Claude 只读、对过指纹，在主干副本上装过、过了 `ruff format`、`ruff check`，没有执行）

229 行、10,558 字节，SHA-256 `2814a46d0c15d5a70f1cb2e4f4d3ea514f0e2785506559eb782f17ec41698f24`（末尾一个换行）。两个程序文件（`pooled.py` +14 −16，`dixon_coles.py` +9 −14），新文件 `tests/test_training_history_scales.py` 115 行（装上以后它的 SHA-256 是 `36c21cd39241eb79dcc30e3a2a7723bb1d8d525a3d718dfeda5bc1477c758257`）。

```diff
diff --git a/src/zucai/predict/dixon_coles.py b/src/zucai/predict/dixon_coles.py
index 7c03d5f..02a929e 100644
--- a/src/zucai/predict/dixon_coles.py
+++ b/src/zucai/predict/dixon_coles.py
@@ -1,6 +1,7 @@
 """Dixon–Coles wrapper for penaltyblog 1.13.1 (MIT)."""
 
 import pickle
+from collections import Counter
 from collections.abc import Mapping
 from copy import deepcopy
 from datetime import datetime
@@ -205,20 +206,14 @@ class DixonColes(Model):
             self.training_league_scope = sorted(
                 set(history.attrs.get("training_leagues", self.training_leagues))
             )
-            appearances = pd.concat(
-                [
-                    eligible[["league", "home"]].rename(columns={"home": "team"}),
-                    eligible[["league", "away"]].rename(columns={"away": "team"}),
-                ],
-                ignore_index=True,
-            )
-            self.team_training_leagues = {
-                team: {
-                    league: int(count)
-                    for league, count in group.league.value_counts().sort_index().items()
-                }
-                for team, group in appearances.groupby("team", sort=True)
-            }
+            # Count plain pairs: pandas copies the frame's whole attrs for every team's piece.
+            appearances = Counter()
+            for side in ("home", "away"):
+                appearances.update(zip(eligible[side], eligible.league, strict=True))
+            self.team_training_leagues = {}
+            for team, league in sorted(appearances):
+                leagues = self.team_training_leagues.setdefault(team, {})
+                leagues[league] = appearances[team, league]
         # sources is the selected corpus, including sources without eligible rows.
         self.sources = sources
         self.training_source_counts = {
diff --git a/src/zucai/predict/pooled.py b/src/zucai/predict/pooled.py
index 5ceceed..cb5a633 100644
--- a/src/zucai/predict/pooled.py
+++ b/src/zucai/predict/pooled.py
@@ -150,7 +150,8 @@ def _linked_groups(frame, *, as_of=None):
             key = parent[key]
         return key
 
-    indexed = frame.set_index("match_id")
+    # Plain rows: pandas copies the frame's whole attrs (every link) on each lookup.
+    by_id = {row.match_id: row for row in frame.itertuples()}
     edges = list(frame.attrs.get("verified_result_links", []))
     timed_pairs = {frozenset(edge[:2]) for edge in edges if len(edge) == 3}
     legacy = frame.attrs.get("legacy_source_policy", False)
@@ -172,14 +173,14 @@ def _linked_groups(frame, *, as_of=None):
             edges.extend(attached)
             reached.update(key for edge in attached for key in edge)
             pending = [edge for edge in pending if edge not in attached]
-    for row in () if legacy else frame.itertuples():
-        if row.counterpart_id not in indexed.index:
+    for row in () if legacy else by_id.values():
+        if row.counterpart_id not in by_id:
             continue
         if frozenset((row.match_id, row.counterpart_id)) in timed_pairs:
             # Complete T63 proofs are validated by their own loader and obey
             # their recorded cutoff below; a legacy pointer adds no authority.
             continue
-        other = indexed.loc[row.counterpart_id]
+        other = by_id[row.counterpart_id]
         if row.source == "apif" and other.source == "fd":
             if (row.match_id, row.counterpart_id) not in frame.attrs.get(
                 "verified_apif_fd_links", ()
@@ -204,10 +205,7 @@ def _linked_groups(frame, *, as_of=None):
         # Its existing endpoint supplies the league, never historical link timing.
         added_anchor = any(
             key.split(":", 1)[0] in {"apif", "fdorg"} for key in (left, right)
-        ) and any(
-            key in indexed.index and indexed.at[key, "league"] in strict_leagues
-            for key in (left, right)
-        )
+        ) and any(key in by_id and by_id[key].league in strict_leagues for key in (left, right))
         if (
             len(edge) == 2
             and not legacy
@@ -369,14 +367,14 @@ def select_training_history(frame, as_of):
     if linked:
         withheld = set()
         entities = eligible.match_id.map(groups)
-        repeated = eligible.loc[entities.duplicated(keep=False)]
-        for _, rows in repeated.groupby(entities, sort=False):
-            if (
-                not frame.attrs.get("legacy_source_policy")
-                and len(rows[["home_goals", "away_goals"]].drop_duplicates()) > 1
-                and not (rows.source.isin(("jc", "fd")).any())
-            ):
-                withheld.update(rows.match_id)
+        if not frame.attrs.get("legacy_source_policy"):
+            scores, official = defaultdict(set), set()
+            for entity, row in zip(entities, eligible.itertuples(), strict=True):
+                scores[entity].add((row.home_goals, row.away_goals))
+                if row.source in ("jc", "fd"):
+                    official.add(entity)
+            split = {entity for entity, found in scores.items() if len(found) > 1} - official
+            withheld.update(eligible.loc[entities.isin(split), "match_id"])
         eligible = eligible.loc[~eligible.match_id.isin(withheld)].copy()
         eligible.attrs["unresolved_score_conflict_rows"] = sorted(withheld)
         if not frame.attrs.get("legacy_source_policy"):
diff --git a/tests/test_training_history_scales.py b/tests/test_training_history_scales.py
new file mode 100644
index 0000000..872333b
--- /dev/null
+++ b/tests/test_training_history_scales.py
@@ -0,0 +1,115 @@
+"""Choosing the training rows must not copy every stored link once per match or per team."""
+
+from itertools import permutations
+
+import pandas as pd
+import pytest
+
+from zucai.predict.dixon_coles import DixonColes
+from zucai.predict.pooled import select_training_history
+
+CUTOFF = pd.Timestamp("2026-12-01T00:00:00Z")
+
+
+class Links(list):
+    """Stands in for the stored links and counts how often pandas copies them."""
+
+    copies = 0
+
+    def __deepcopy__(self, memo):
+        Links.copies += 1
+        return self
+
+
+def _season(matches):
+    rows, links = [], []
+    for number in range(matches):
+        kickoff = CUTOFF - pd.Timedelta(days=2 * matches + 10 - 2 * number)
+        game = dict(
+            league="芬超",
+            home=f"主{number}",
+            away=f"客{number}",
+            kickoff_utc=kickoff,
+            available_utc=kickoff + pd.Timedelta(hours=3),
+            available_source="captured",
+            home_goals=1,
+            away_goals=0,
+            provider_identity_verified=True,
+            identity_verified_utc=kickoff + pd.Timedelta(hours=1),
+        )
+        keys = [f"{source}:{number}" for source in ("jc", "fd", "apif", "fdorg")]
+        for key, counterpart in zip(keys, (keys[1], None, None, None), strict=True):
+            row = dict(match_id=key, source=key.split(":")[0], counterpart_id=counterpart)
+            rows.append(game | row)
+        seen = (kickoff + pd.Timedelta(hours=4)).isoformat()
+        links += [(keys[2], keys[1], seen), (keys[3], keys[2], seen), (keys[0], keys[1])]
+    frame = pd.DataFrame(rows)
+    frame.attrs.update(linked_source_selection=True, verified_result_links=Links(links))
+    return frame
+
+
+def test_the_links_are_not_copied_once_per_match():
+    counts = []
+    for matches in (5, 40):
+        frame = _season(matches)
+        Links.copies = 0
+        selected = select_training_history(frame, CUTOFF)
+        counts.append(Links.copies)
+        assert selected.match_id.tolist() == [f"jc:{number}" for number in range(matches)]
+    assert counts[0] == counts[1]
+
+
+def test_the_links_are_not_copied_once_per_team_of_a_pooled_fit():
+    counts = []
+    for teams in (6, 12):
+        rows = []
+        for number, (home, away) in enumerate(permutations([f"队{i:02}" for i in range(teams)], 2)):
+            kickoff = CUTOFF - pd.Timedelta(days=3 + number % 90)
+            game = dict(match_id=f"jc:{number}", source="jc", league=("英超", "欧冠")[number % 2])
+            game |= dict(home=home, away=away, kickoff_utc=kickoff, home_goals=number * 7 % 4)
+            game |= dict(available_utc=kickoff + pd.Timedelta(hours=3), away_goals=number * 5 % 3)
+            rows.append(game)
+        frame = pd.DataFrame(rows).sample(frac=1, random_state=1)
+        frame.attrs["verified_result_links"] = Links()
+        Links.copies = 0
+        model = DixonColes(pooled=True).fit(frame, as_of=CUTOFF)
+        counts.append(Links.copies)
+        leagues = model.team_training_leagues
+        # The stored model keeps teams and leagues in order, so its bytes stay the same.
+        assert list(leagues) == sorted(model.teams)
+        assert {tuple(row) for row in leagues.values()} == {("欧冠", "英超")}
+        assert {type(count) for row in leagues.values() for count in row.values()} == {int}
+    assert counts[0] == counts[1]
+
+
+def _pick(*sources, **changes):
+    """One match as told by the given sources, with goals changed per source."""
+    frame = _season(1)
+    frame = frame.loc[frame.source.isin(sources)].copy()
+    frame["counterpart_id"] = None
+    links, known = frame.attrs["verified_result_links"], set(frame.match_id)
+    frame.attrs["verified_result_links"] = [edge for edge in links if set(edge[:2]) <= known]
+    for source, away_goals in changes.items():
+        frame.loc[frame.source.eq(source), "away_goals"] = away_goals
+    return frame
+
+
+@pytest.mark.parametrize("anchor_first", [False, True])
+def test_an_anchor_without_a_result_adds_no_authority_on_either_side(anchor_first):
+    frame = _pick("jc", "fd")
+    edges = [("fd:0", "apif:anchor"), ("jc:0", "apif:anchor")]
+    frame.attrs["verified_result_links"] = [edge[::-1] if anchor_first else edge for edge in edges]
+    with pytest.raises(ValueError, match="重复|重叠"):
+        select_training_history(frame, CUTOFF)
+
+
+def test_scores_that_differ_only_for_the_away_side_are_withheld():
+    selected = select_training_history(_pick("apif", "fdorg", apif=2), CUTOFF)
+    assert selected.empty
+    assert selected.attrs["unresolved_score_conflict_rows"] == ["apif:0", "fdorg:0"]
+
+
+def test_the_legacy_policy_keeps_its_representative_despite_two_scores():
+    frame = _pick("apif", "fdorg", apif=2)
+    frame.attrs["legacy_source_policy"] = True
+    assert select_training_history(frame, CUTOFF).match_id.tolist() == ["fdorg:0"]
```
