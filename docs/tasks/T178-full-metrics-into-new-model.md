# T178 指标补全：没用上的球队指标和球员指标放进新模型（T164 最后一次回放之前）

## 来源

所有者 12-09 夜里让 Claude 把各个接口能抓到的指标列出来，看完把四组指标贴回来问：

> 为什么这些指标不全部都用？

Claude 12-10 北京 00:44 照实回答：没用上的那些，不是检验过发现没用，而是当初写任务单（T142、T164）时照常见做法挑了一批，剩下的没有逐项检验过；统一计划里所有者定的第 4 条是「所有数据一起算两队的预期进球，各项分量从数据里学」，照这句话应当都放进去让数据定。所有者回（Claude 12-10 北京 00:50 前后收到）：

> 加。纯重复的指标不加；不用两种都试，直接把全的指标加进去。

本单照这句话写。

Claude 写第一版时，自己把球员数据里的五样（进球、助攻、丢球、罚进点球、是否队长）划成「先不加」，12-10 北京 01:00 请所有者定。所有者 01:08 前后回：

> 你没有说服我为什么要这样做

Claude 重新读了程序，撤回这个提议：五样都照所有者的原话加进去。当时的理由有一处说重了，实际情况和要留意的地方写在「现状」第三节。

## 怎么交

一个 PR，由 Codex 做。

| 分支 | PR 标题 | 什么时候合并 |
| --- | --- | --- |
| `codex/T178-full-metrics` | `【AI交接】T178: 没用上的球队和球员指标放进新模型` | 现在就能开工。要在 T164-4（最后一次回放并换上）开始回放之前合并；合并时正式指针不动 |

## 现状（主干 `fcd61522`）

### 一、球队单场技术统计：库里 20 项，新模型用 13 项

- 库里每场每队的技术统计（`match_stats` 表，`stat_key`）一共 20 项，字典在 `docs/DATA_SOURCES.md`「T31 技术数据字段字典」：
  `shots_on_target`、`shots_off_target`、`shots`、`shots_blocked`、`shots_inside_box`、`shots_outside_box`、`fouls`、`corners`、`offsides`、`possession`、`yellow_cards`、`red_cards`、`saves`、`passes`、`passes_accurate`、`pass_accuracy`、`expected_goals`、`goals_prevented`、`free_kicks`，以及只有 football-data.co.uk 才有的 `free_kicks_conceded`。
- `src/zucai/predict/goal_pricing/model.py` 第 17 行 `EARNED_FEATURES`：算「按场面该进几个球」（应得进球）用的 12 个量。其中 9 个来自技术统计（`expected_goals`、`shots_on_target`、`shots_inside_box`、`shots`、`shots_outside_box`、`shots_blocked`、`corners`、`possession`、`pass_accuracy`），3 个来自比赛事件（点球进球数、本队少一人踢了多久、对手少一人踢了多久）。正式模型 t148-v1 用的就是这 12 个。
- 同一文件第 31 行 `_EXTRA_TEAM_FEATURES`：T164 另加的 4 项（`fouls`、`offsides`、`saves`、`goals_prevented`），只在 `extended=True` 时用（`technical_form.py` 第 117 行、`t164_context.py`）。
- 读库的一侧不挑项：`history.py` 第 486 行 `_add_technical()` 把这场比赛能看到的每一项都放进 `home_stats` / `away_stats`。所以没用上的项已经在手边，只是 `_side_features()`（`model.py` 第 120 行）没有取。
- 没用上的 7 项：`shots_off_target`、`yellow_cards`、`red_cards`、`passes`、`passes_accurate`、`free_kicks`、`free_kicks_conceded`。

### 二、球员单场数据：接口给 33 项，新模型读 14 项

- `src/zucai/predict/goal_pricing/t164_players.py` 第 31 行 `_PLAYER_FIELDS`：新模型给球员打分读的 14 项（评分、射门、射正、关键传球、过人成功、被犯规、越位、抢断、拦截、封堵、对抗成功、犯规、门将扑救、门将挽救的进球），另用上场时间折成每 90 分钟的值。
- 球员原始记录整份存在 `match_lineups` 表 `role=player_stats` 的行里。离线样本 `data/fixtures/t164-backfill/47639144775-1.observed.json` 里一名球员的记录是这样的：

  ```json
  {"cards": {"red": 0, "yellow": 0}, "dribbles": {"attempts": 0, "past": null, "success": 0},
   "duels": {"total": 7, "won": 4}, "fouls": {"committed": 0, "drawn": 1},
   "games": {"captain": false, "minutes": 90, "number": 23, "position": "D", "rating": "6.34", "substitute": false},
   "goals": {"assists": 0, "conceded": null, "saves": 0, "total": 0}, "offsides": 0,
   "passes": {"accuracy": "35", "key": 0, "total": 50},
   "penalty": {"commited": null, "missed": null, "saved": null, "scored": 0, "won": null},
   "shots": {"on": 0, "total": 0}, "tackles": {"blocks": 0, "interceptions": 0, "total": 2}}
  ```

- 没读的项：`goals.total`、`goals.assists`、`goals.conceded`、`passes.total`、`passes.accuracy`、`duels.total`、`dribbles.attempts`、`dribbles.past`、`cards.yellow`、`cards.red`、`penalty.won`、`penalty.commited`（接口原文就是这个拼法）、`penalty.scored`、`penalty.missed`、`penalty.saved`，以及 `games.captain`、`games.substitute`、`games.number`。

### 三、球员打分是怎么学出来的（五样加进去以后要留意什么）

- `t164_players.py` 第 580 行 `PlayerHistory.fit()`：把每场比赛一支队上场球员的各项数据按上场时间合计起来，去拟合**同一场比赛**这支队的进球和丢球，进攻、防守各学一组分量。拟合的目标是「实际进球和应得进球各占一半」（第 600 到 603 行）。
- 学到的分量用在哪：拿球员**以前**比赛的数据乘上分量，得出他的分，再去估以后的比赛（伤停缺了多少实力、首发强多少）。所以把球员进球放进去不算用了截点之后的数据，不碰红线。
- 要留意的一点：一支队上场球员的进球加起来，就是这支队这一场的进球（乌龙球除外）。所以「球员进球」这一项的分量，大半是这层算术关系定出来的（目标里实际进球占一半，它大约就拿走这一半），不是「检验出来它预测得准」。丢球、罚进点球、助攻同理。别的指标照旧去解释目标里的另一半（应得进球）。
- 加进去以后好还是坏，没有跑过，不知道。有一道保险：T164-4 最后一次回放里，「只数伤停人数／按球员分量／按球员分量加首发实力差」三选一，按回放里谁预测得准来定（T164 任务单 2.2 节）。球员的分变差了，就选不上，结果和现在一样（初步报告里选上的就是「只数伤停人数」）。
- 「是否队长」：每支队每场正好一个队长，合计起来几乎每场都是 1。`_fit_ridge()` 对每场都一样的列给的分量就是 0（第 260 到 261 行），加进去没有坏处，也起不了作用。队长真正的用处在「队长缺阵」，那属于伤停那一块，不在本单。
- 更正规的做法是拿球员以前的数据去拟合以后的比赛，这样「进球」的分量才是检验出来的。那要改拟合办法，是另一件事；最终报告出来以后看球员这一块有没有起作用，再和所有者商量要不要做。

## 范围

1. **球队层面加 5 项。** T164 这一族版本算应得进球时，在现有 16 个量之外再加：`yellow_cards`（黄牌）、`red_cards`（红牌张数）、`passes`（传球总数）、`free_kicks`（任意球）、`free_kicks_conceded`（被判任意球，只有 football-data.co.uk 那一档有）。
   - 缺的照现在的办法处理：没有这一项就是「缺」，不补 0；某一档数据整列都没有这一项时，这一项在那一档不起作用。
   - `red_cards` 和现有的「少一人踢了多久」不是一回事（后者来自比赛事件，覆盖面不同），两样都留。
2. **球员层面加 17 项。** 球员打分在现有 14 项之外再加，全部照现有办法折成每 90 分钟的值：
   - `passes.total`（传球总数）
   - `passes.accuracy`（传球成功数。**需验证**：样本里 50 次传球对应 `"35"`，看着是成功次数不是百分比。Codex 用 `data/fixtures/` 里已有的离线样本统计「这一项不大于传球总数」的比例，结论写进 PR 和 `docs/DATA_SOURCES.md`；确认是次数就按次数算，样本定不了就停下来在 PR 里说明）
   - `duels.total`（对抗总数）
   - `dribbles.attempts`（过人尝试）
   - `dribbles.past`（被过）
   - `cards.yellow`（黄牌）
   - `cards.red`（红牌）
   - `penalty.won`（造点）
   - `penalty.commited`（送点）
   - `penalty.missed`（罚丢点球）
   - `penalty.saved`（扑出点球，只对门将算，和现有的扑救一个处理办法）
   - `games.substitute`（是否替补上场：替补上场记 1，首发记 0；一支队合计起来就是这一场用了几个替补）
   - `games.captain`（是否队长：是记 1，不是记 0）
   - `goals.total`（进球）
   - `goals.assists`（助攻）
   - `goals.conceded`（丢球）
   - `penalty.scored`（罚进点球）
   - 接口给的是空（`null`）就是「缺」，不补 0。
3. **全清单直接用，不设两套。** T164-4 最后一次回放的选参、对比、最终版本 `t164-v1` 都用加全以后的清单。不把旧清单当候选，不做「加之前／加之后」两套对比。
4. **分量照旧由数据定。** 球队层面和球员层面各自现有的带收缩的拟合办法、收缩常数的候选值都不改；没用的项由收缩压到接近 0，不手工删、不人工定权重。
5. **用哪一套清单写进版本参数文件。** `data/model/goal_pricing_<版本名>.json` 里写明这个版本用的是哪一套指标清单（字段名由 Codex 定，写进 `docs/ARCHITECTURE.md`）。
   - 没有这一项的旧文件（现有的 `goal_pricing_t164-pre.json`）按原来的清单算，结果一个字节都不变。
   - `validate_version_parameters()` 两种文件都要认；清单名不认识就报配置错误。
6. **报告里列出每一项的分量。** 回放报告的生成程序加一张表（T164-4 的最终报告会用到）：球队层面按数据档（`xg` / `api` / `fd`）、球员层面按进攻和防守，列出每一项的中文名和学到的分量（现有的 `EarnedGoals.coefficients`、球员回归的 `coefficients` 已有这些数）。分量绝对值小于 0.001 的标「数据说没用」。球员的进球、助攻、丢球、罚进点球四行加一句备注：「这一项和球队当场进球是算术关系，分量不全是检验出来的」。
7. **守门测试。** 加一条测试把「不加」的清单和理由钉住：
   - 纯重复、不加：球队的 `shots_off_target`（等于总射门 − 射正 − 被封堵）、`passes_accurate`（等于传球总数 × 传球成功率）。
   - 不是比赛指标、不加：`games.number`（球衣号码；所有者的清单里也没有这一项）。
   - 测试断言这些项不在清单里；以后谁想加，得先改任务单。
8. **文档。** `docs/ARCHITECTURE.md` 写明两套清单各有哪些项、版本参数文件的新字段；`docs/DATA_SOURCES.md` 补 `passes.accuracy` 的口径。

## 不做

- 不改正式模型 t148-v1、t142-v1 和演练版本 t164-pre 的任何结果；不动正式指针；不做最后一次回放（那是 T164-4）。
- 不加纯重复的项、不加球衣号码（清单见范围第 7 条）。
- 不改球员打分的拟合办法（拟合目标、同一场对同一场的做法都不动）。
- 不做「旧清单／新清单」两套对比，不把旧清单当候选。
- 不人工给任何一项定权重，不手工删项；不改收缩办法和收缩常数的候选值。
- 不新增请求，不改采集和入库：要用的项都已经在库里。
- 不碰伤停、首发、换帅折扣、「看多久」的候选值（这些另有安排）。
- 不用赔率、收盘价或任何市场信息；不用截点之后的数据；BET 保持禁用；开发环境不发真实请求，测试只用 `data/fixtures/` 里的离线样本。

## 验收标准

1. **测试（离线，Codex）**
   - 球队层面：构造样本里新加的 5 项读得进来；缺的是「缺」不是 0；只有 football-data.co.uk 那一档有 `free_kicks_conceded`。
   - 球员层面：构造样本里新加的 17 项读得进来，折成每 90 分钟的值与手算一致；`null` 是「缺」不是 0；`penalty.saved` 只对门将算；一支队 `games.substitute` 的合计等于这一场替补上场的人数；每场都一样的列（比如队长合计恒为 1）拟合不报错，分量为 0。
   - 版本参数文件：没有清单字段的旧文件照旧通过校验并按旧清单算；写了新清单的文件按新清单算；清单名不认识报配置错误。
   - t148-v1 的回放与主干逐字节相同；`t164-pre` 在现有测试里的结果逐字节不变。
   - 范围第 7 条的守门测试。
   - `pytest -q` 全绿，`ruff check src tests` 通过。
   - PR 里写明 `passes.accuracy` 的核实结论和样本数。
2. **合并前核对（Claude，断网，数据分支副本）**
   - 用全清单在最近一个月初各拟合一次球队层面和球员层面：能跑通，每一项的分量都是有限的数，没有读赔率字段，用到截点之后数据的行数为 0；用时记下来，和旧清单的用时比一比。
   - 把范围第 6 条那张表按这一次拟合打出来，贴在 PR 上（只为看得见，不作为选参依据）。
   - 最近两个真实批次：主干代码和 PR 代码各算一遍正式模型（t148-v1）和 `t164-pre`，结果逐字节相同。
   - 结果写在 PR 上。
3. **合并后验收（Claude）**
   - 合并后的下一班正式运行各步成功，`goal_pricing.json` 的模型版本、参数哈希和合并前那一班相同（正式预测没被本单改动）。
   - 本单的真实效果在 T164-4 的最终报告里看：报告带范围第 6 条那张表。

## 和别的单子的关系

- **T164-4（最后一次回放并换上）排在本单之后**：最后一次回放要用加全以后的清单，本单合并以前不开始回放。
- 和 T170（#388，转会进新模型）都会碰 `src/zucai/predict/goal_pricing/` 下的文件。#388 现在停着等人员数据，可以同时做；后合并的一方先合并主干。
- 伤停对不上比赛、一个人没数据整队伤停作废、换帅折扣重新检验、「看多久」加长这几样，Claude 另行请所有者定，定了另写任务单；本单不等它们，它们也不等本单。
