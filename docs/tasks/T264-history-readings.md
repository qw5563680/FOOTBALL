# T264 读历史的三处小修，大考里同一场只考一遍

## 来源

- 任务表「上线前必须做完」第 36、37、52 件；第四处是审查窗口 2026-12-29 03:25 查出来的。
- **升降级附加赛**：所有者 12-24 22:01 定过，这一条也要在上线以前弄好（审查窗口转；T229「以后要补」第 1 条）。做法所有者 2026-12-29 00:48:29 选了（打字，足球项目频道带来，服务器抄件）：「附加赛选乙，告诉经理和审查」。乙讲的是：两队谁强谁弱照学，进球多少另外记一本账，不算进那个联赛里。
- **同一场考两遍**：所有者 2026-12-29 03:26:45（语音，同上）：「会被考两遍，那就改啊，有问题就得改啊，怎么又重新算啊？」
- **名单上的客队才是东道主的 588 场**：所有者 12-18 17:36 选「甲」，先都按中立写；当时记了埋点，说好上线以前补。这张补的是程序。名单另走：写全以后给所有者看一次，批了才起作用。
- **从头数了一遍**：所有者 12-29 03:28 让「从头查一遍」同一场被当成两场的，两个窗口各数一遍，对得上，结果在 [#228 评论 8163947910](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8163947910) 。每天的预测、记分一场都没有；要改程序的只有大考这一处，就是下面的第四处。别的（训练里学了两遍的 8 场、漏掉的 1 场）靠队名大单和 T261 的名单收，不在本单。
- 上面几句定的是做法。**开工以前照旧先讲给所有者听，点头了才交给 Codex。**

**它帮我们比赔率多知道什么**：这张不给模型加新东西，是把学歪的几处扳正：没少人的当成少人，两级联赛混着算进球，主场的便宜给错了边，同一道题算两遍。赔率不犯这几样错，我们先别输在这里。

## 大白话

1. **教练吃红牌，不算少一个人。** 2026-11-22 德甲，奥格斯堡 3 比 1 美因茨，第 43 分钟奥格斯堡的教练被罚下。接口把它写成一张没有球员编号的红牌，程序就以为奥格斯堡少一个人踢了半场多。改成：没有编号的红牌，名字和当场首发页上的教练对得上，就不算少人。库里这样的，写单时（数据到 12-06）一共 15 场，到 12-26 是 17 场。
2. **升降级附加赛，另外记一栏。** 例如 2026 年 5 月埃森和菲尔特那两场，是德丙的队和德乙的队抢一个德乙名额，库里记成德乙的比赛。改成：两支队谁强谁弱照学；进球多少、主场占多少便宜，记在「升降级附加赛」那一栏，不再算进德乙。哪几场是附加赛，程序照接口写的轮次名自己认，以后每年新踢的也自己认。
3. **名单上写在后面的队，有时候才是东道主。** 例如 2026 年世界杯土耳其对美国，在美国踢，名单上美国写在后面。现在的程序只认「中立」和「不是中立」两种，东道主写在后面时，主场的便宜反而给了写在前面的土耳其。改成三种：前面的队在主场、后面的队在主场、中立。**名单现在是空的，装上以后这一条一个数都不动**，等名单批了才起作用。
4. **大考里同一场只考一遍。** 2026-09-24 中国对马尔代夫，库里存了两行：接口一行（国际友谊赛）、竞彩一行（国际赛）。大考把两行都当成题，而且竞彩那一行还按「国际赛」考，和每天真报出去的算法不一样。改成：一场只考竞彩那一行，赛事照每天出预测的写法换成「国际友谊赛」。

前两处会动正式预测，动得很小（见附一）；第三处现在不动；第四处只动大考，每天的预测一个数不变。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**：
   - `history.py`：#563（等它合）、#573、T248、T215-2、T260、T261-1、T263-1 都改。Claude 试过：和 #562、#564、#566、#572、#573、#575、#577 到 #580 各自合都不撞；T260 的参考改法叠得上。T261-1、T263-1 的参考改法各有一两处贴不上（`history.py` 引入那几行、`HistoryCorpus.__init__`），谁后交审谁手工合。
   - `t164_replay.py` 的 `Replay.fixtures`：#565 改过，已经在主干里；下面的参考改法是照它改过的样子写的。T268 的参考改法也改这个文件，和本单只在引入那几行挨着，谁后合并谁两边都留；T259 的改别的地方，不撞。
   - `model.py`、`t157_model.py`、`same_level_form.py`、`technical_form.py`、`neutral_venues.py`、`formal.py`：T215-2 改 `t157_model.py` 别的行，#579 改 `same_level_form.py` 别的行，不撞。
2. **数法**：下面说的「场」，同一场在库里有几行的算一场。
3. **实现者拿不拿得到数据**：新测试都是现造的小库，不用真库。整库的数由核对窗口核。

## 现状（主干 `344f80f0`）

1. `history.py` 第 385 行：红牌不看有没有球员编号，都算那一边少一个人。教练那一行存着：首发页上 `role` 是 `team` 的那一行，`value["coach"]["name"]`。
2. `model.py` 第 479、486 行：每个联赛一栏进球水平、一栏主场优势，照比赛的赛事名分栏。附加赛记的是上一级联赛的名字。T229 只管它不进积分表。
3. `neutral_venues.py` 第 110–121 行 `classify`：届次规则里有东道主参赛，不分写在前面还是后面，都答「不是中立」，主场优势就给了写在前面的队（`model.py` 第 487、871 行，`t157_model.py` 第 83 行，`same_level_form.py` 第 254–259 行，`technical_form.py` 第 189 行）。单场规则只能写「中立」。
4. `t164_replay.py` 第 637–638 行（`Replay.fixtures`）：大考的题直接取 `corpus.matches`，一行一题。训练那一头早就去过重（`history.py` 第 510 行 `_full_training_rows`，T184 第 6 件）；T184 第 169 行写着「目标比赛照旧一场一行」，实际不是。每天出预测时，竞彩的「国际赛」会先换成对上的那个赛事（`national_targets.route_national_target`），大考没有这一步。
5. 拿数据分支 `41bed3c2`（12-29 02:17 存的）数的：
   - 升降级附加赛 162 场（逐场核过的名单，T229 补正二），152 场在训练里。
   - 大考的题（照程序的问法 `corpus.matches`，两段的起止用程序自己的常数，北京时间 2025-08-01、2026-07-01 零点；数据 `872a2f0f`）：挑参数那一段 13,566 道，没有重的；留出那一段到 12-29 08:00（北京时间）7,876 道，17 场占了两行，全是竞彩卖过的国家队友谊赛。另有 205 场哪一段都不考（日职 200、芬超 2、瑞超 2、国际友谊赛 1）：开球在前一段，比分是后来才采到的，照 T202 第 369 行的规矩那时候不算知道，本单不改。T210-4（#578）装上以后，会变成 23 场（审查窗口数的）。

## 范围

### 甲、教练的红牌（`history.py`）

- 读库时把「没有球员编号的红牌、第二张黄牌」找出来，名字照现成的 `coach_name_key` 化简，和**同一场、同一边**首发页上的教练比；对得上的记下是哪一行、哪一版。
- 这几行读出来时，「哪种牌」写成空的，**行还留着**：整页事件少一行，这一页就算不完整、整页都不能用了。
- 有球员编号的、没写名字的、对不上教练的，照旧算少一人。

### 乙、升降级附加赛（新文件 `promotion_playoffs.py`，`history.py`、`model.py`、`formal.py`）

- **怎么认**：两样，满足一样就是。
  1. 赛事是联赛；接口写的轮次名是常规赛以外的（用现成的 `league_round`，和积分表认的一样）；而且两支队里至少有一支，开球以前 330 天里没在这个联赛踢过普通比赛。
  2. `data/model/league_adjustments.json` 里写着 `playoff` 的那几场（T229 的名单，人核过、所有者批过的）。
- 只读那份名单里 `playoff` 的条目，**不走积分表的校验**：积分表的名单写错一处，积分表自己会报，不许把每天的正式预测带停。
- 认出来的那一行加一个记号，赛事名一个字不改。`model.prepare` 分栏时，带记号的归「升降级附加赛」这一栏；攻防强弱照旧一起学。
- 正式模型写进预测文件的赛事名单（`prediction_leagues`）不带这一栏，它不是一个赛事。
- **要预测的那一场**要是附加赛，照旧按它那个联赛的水平出数，和今天一样。
- **名单里加 8 场（附五）**：芬超 6 场、韩职 2 场，库里没有轮次名，程序自己认不出来。Claude 一场一场对过百科和新闻。所有者说开工的那一句里一起批；**没批就不加，别的照做**。批了就原样加在 `league_adjustments.json` 末尾（排法照文件里原来的），`docs/LEAGUE_TABLES.md` 那句「现有 17 条」改成 25 条，后面写一句这 8 条是什么、哪天批的。这样它们也不再算进芬超、韩职那几季的积分表。

### 丙、三种主场（`neutral_venues.py`、`model.py`、`t157_model.py`、`same_level_form.py`、`technical_form.py`、`t164_model.py`、`manual_lists.py`）

- 单场规则加一个可写可不写的 `host`，必须是两队之一。写了，就是那支队在自己主场；没写，中立。
- 届次规则：东道主写在前面，前面的队在主场；写在后面，后面的队在主场；两支都是东道主，照名单写在前面的那一支；都不是，中立。
- 每一处用到主场的地方都分三种：算强弱时谁得主场优势、打底的预测、近况里「主队平均进几个、客队平均进几个」、按技术数据算的近况。
- 名单还是空的，这一处装上以后，新旧模型的数一个不动。

### 丁、大考一场只考一遍（`t164_replay.py`）

- `Replay.fixtures`：只在完整口径时，先照训练那条规矩去重（`_full_training_rows`：同开球、同主客、同比分的留一行，竞彩优先；比分不一样的、主客写反的两行都不考），再照每天出预测的写法换赛事名（`route_national_target`）。放在按片切周以前，挑参数、留出、「拿掉一样」都走这一处。
- 老的回放（T157、T148 那几条）一个字不变。

### 戊、体检（`health_check.py`、`health_inputs.py`、`health_report.py`）

- 逐年那张表加两行：「名单上的客队是东道主」「升降级附加赛」。手写名单那一节，写了东道主的单场也写出「东道主 某某」。

### 己、文档

- `docs/ARCHITECTURE.md` 讲 `neutral_venues.json` 那一段：单场规则可以写 `host`，三种主场，两支都是东道主时怎么算。讲进球水平的地方加一句附加赛另记一栏。大考那一段加一句：同一场只考一遍，竞彩那一行优先，赛事照每天出预测的写法。
- `docs/LEAGUE_TABLES.md` 讲 `playoff` 那一条和「被挡掉的比赛还在库里，照旧进训练」那一句：补上「两队强弱照学，进球水平和主场优势另记一栏」。

## 不做

- **23 个「两个人共用一个球员编号」的，不改**（任务表第 62 件，原来打算一起修）。量过：完整的技术库里，第二个人只进过 29 份首发、26 行球员数据、97 行替补；审查窗口拿大考的一周 282 场改前改后各算一遍，一个字节不差。真要改，入库记录、事件里的编号都得跟着换，动的地方比它值得的多。
- **`neutral_venues.json` 不动**：588 场东道主另走数据 PR，备好证据、所有者批。`league_adjustments.json` 只加附五那 8 场，原来的 17 条一个字不动。
- 不改上下半场份额、赛季、近况的窗口、积分表。
- 不改接口自己数错的球队红牌数（只见到一例：丹超 `1549072`，把教练那张算进了球队的红牌数）。
- 赔率不进模型；不发新的请求；不改数据库。

## 怎么交

- 分支 `codex/T264-history-readings`；PR 标题 `【AI交接】T264: 读历史的三处小修，大考同一场只考一遍`。一个 PR。
- **#563 合并以后开工**（#565 已经在主干里）。附二是参考改法，附三、附四是测试，可以照搬，也可以另写；验收照本单。
- 不动工作流文件，DeepSeek 能合。合并后派两班：一班 `operation=predict`，一班 `operation=trial`（`options` 填 `{"version":"t164-pre"}`）。
- 能整张退：不写新文件、不改存档。
- 要在大考试跑（T245）以前装好。
- **和 T263-1 谁后合并，谁多改一行**：它的 `t263_on_pitch.py` 里 `fit_scores` 也有一份主场优势，写的是「一律给名单上的主队」，要改成照 `at_home` 给。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附三、附四的测试全过；老测试只改两处（附二末尾两份：一处是东道主写在后面时多一个记号，一处是给替身写明是老口径）。要动别的老测试，在 PR 里逐条说明为什么。
2. 下面几样各有测试：教练的牌不算少人，场上球员没编号的照算，另一边教练同名的不算数；附加赛两场都认（去的那场和回的那场），330 天的边界，常规赛后面的争冠组、保级组不认，积分表名单别处写错不影响正式模型读库；三种主场在四处的数和「把主客写反再算一遍」一样；同一场两行只考竞彩那一行、比分不一样的不考、老口径不变。
3. 名单空着、没有附加赛、没有教练红牌的小库上，改前改后所有预测逐字节一样。
4. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、整库（核对窗口合并前做，断网）

1. **正式预测**：最新那一批，改前改后每场每个概率最多差多少、几场变了。Claude 和审查窗口量过的都在 0.5 个百分点以内。**超过 1 个百分点就停下来报给 Claude。**
2. **附加赛认了几场**：体检逐年那张表，拿数据 `41bed3c2` 是 144 场（2019 年 3、2020 年 10、2021 年 11、2022 年 30、2023 年 20、2024 年 22、2025 年 24、2026 年 24）；照赛事是瑞典超甲 28、韩职 20、俄超 20、德乙 14、瑞超 12、葡甲 10、挪甲 10、挪超 9、芬超 8、中超 6、日职 5、荷乙 2。加上附五那 8 场是 152 场（芬超 14、韩职 22；2021 年 13、2022 年 33、2026 年 27）。体检第 9 项里，这 8 条都是「按编号找到，不进表」。**名单（162 场）以外的应当是 0 场。** 用更新的数据，多出来的逐场看是不是真附加赛。
3. **教练的牌**：认出来的逐场列，名字和当场教练对得上；六个真球员一个没被当成教练（`1289337`、`1515264`、`1556516`、`1646793`、`1019321`、`981593`）。
4. **大考的题**：留出那一段，改前改后各多少道、去掉的逐场列，应当全是占两行的那一类；竞彩「国际赛」换了赛事名的几行。挑参数那一段一道不少、一个字不变。
5. **新模型**：同一周两个候选改前改后最多差多少，换首选几场。只看差多少，不看命中。
6. 名单空着时，三种主场那一处拿掉、装上，预测逐字节一样。
7. 体检、整套测试没过的 0。用时、内存和改前差不多。

### 丙、合并以后（Claude）

1. 两班都成，该报的每场都报了，正式模型的版本和参数指纹不变；和上一班比，变了的每场不超过 1 个百分点，写得出是哪一处带来的。
2. 预测文件里的赛事名单没有「升降级附加赛」。

## 以后要补

- 162 场附加赛里还有 10 场，球队没认上、不在训练里；队名大单（T237-3）装上以后进了训练，它们有轮次名，程序自己认。附五里首尔衣恋写的是临时名字 `apif:team:2749`，哪天给它定了中文名，照 `docs/LEAGUE_TABLES.md` 的规矩一起改。
- **588 场东道主**写进 `neutral_venues.json`：和中立场那张名单一起，给所有者看一次，大考以前。
- **大考里还会考两遍的 4 场**：国际足联洲际杯 3 场（`jc:2043360`、`jc:2043449`、`jc:2043490`），接口那一行的球队还是临时名字，队名大单装上以后就只剩一行；挪威杯 1 场（`apif:1629880` 和 `apif:1629882`），接口自己给了两个编号，照赛程表 08-21 那个是真的，08-22 那个写进 T261 的名单。
- **重数**：#578、队名大单（T237-3）、每一批国内联赛（T197-2）装上以后各数一遍，大考以前最后数一遍（脚本在试做脚本分支 `trial-scripts/T264/`）。
- 教练的牌漏一场：解放者杯 `1527880`，两页上名字的先后写反了，对不上，照旧算少一人。
- 主场便宜给对了边，近况里「联赛平均主队进几个」还是把中立场的比赛照名单算进去，和现在一样，没动。

## 附一：写单时试过的（Claude，2026-12-28 到 12-29；全部断网）

**参考改法本身**（底子：主干 `344f80f0` 加 #563）：两份新测试 33 条，连同改过的两份老测试一共 53 条，全过；碰得到的 97 份测试文件 1,190 条，没过的 0；`ruff check`、`ruff format --check` 都过。故意改坏 60 处，58 处被测试抓到；另外 2 处改了也不影响结果（多查几行没用的首发页、多打一遍用不上的记号）。和现在开着的 #562、#564、#566、#572、#573、#575、#577、#578、#579、#580、#582、#583 一张一张往上叠，都没有冲突。整套测试没跑。

**一周真数**：带全部技术数据的库副本（数据到 12-06 前后），2026-11-30 那一周 156 场，三个模型各算一遍。拿每场胜平负三个几率比，写的是「变得最多的一场／平均」，单位是百分点。只看差多少，没看谁对谁错。

| 只开哪一样 | 现在的正式模型 | 新模型候选 `t164-a` | 新模型候选 `t164-b` | 换了首选的 |
| --- | --- | --- | --- | --- |
| 教练的牌 | 0.05／0.001 | 0.30／0.004 | 0.28／0.004 | 0 |
| 附加赛另记一栏 | 0.13／0.019 | 0.23／0.028 | 0.14／0.020 | 0 |
| 两样一起 | 0.13／0.020 | 0.32／0.031 | 0.29／0.023 | 0 |

- 名单空着，三种主场那一处一个数不动。拿中立场表的草稿（**没写东道主**）放进去试，最多变 2.2 个百分点，换首选 1 场；**写上东道主以后变多少还没量成**，等名单请批以前补量。
- 一周、一种样子大约 18 分钟，内存 7.2 GB，改前改后一样。
- 脚本在试做脚本分支 `trial-scripts/T264/`：`try_t264.py`（一周变多少）、`cmp_effect.py`、`mini_marks.py`（附加赛认了几场）、`mini_exam.py`（大考的题少了哪几道）、`count_coach.py`（教练的牌）、`mutate264.py`。

## 附二：参考改法

底子是主干加 #563，`git apply` 贴得上。照它做、改得更简单都行，验收看行为。SHA-256 `133519c750f096c17817d8d82f09905d7acb1b1b2bdcdbfa27d15289cf62f785`，669 行（末尾两份是老测试各改一行）。

```diff
diff --git a/src/zucai/predict/goal_pricing/formal.py b/src/zucai/predict/goal_pricing/formal.py
index db0cf8c..363587a 100644
--- a/src/zucai/predict/goal_pricing/formal.py
+++ b/src/zucai/predict/goal_pricing/formal.py
@@ -17,7 +17,7 @@ from zucai.forecast_kickoff import REASONS
 from zucai.models import Match, Odds
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing import MODEL_NAME, MODEL_VERSION, daily
-from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
+from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, PROMOTION_PLAYOFFS
 from zucai.predict.goal_pricing.technical import (
     TechnicalRestoreError,
     _LocalRelease,
@@ -104,7 +104,7 @@ def _model_metadata(document, history, model, version):
         "league": FORMAL_TRAINING_KEY,
         "sources": sorted(sources),
         "training_source_counts": dict(sources),
-        "prediction_leagues": sorted(model.league_index),
+        "prediction_leagues": sorted(model.league_index.keys() - {PROMOTION_PLAYOFFS}),
         "model_as_of_utc": document["as_of_utc"],
         "training_games": document["training_matches"],
         "last_available_utc": max(row["available_utc"] for row in history).isoformat(),
diff --git a/src/zucai/predict/goal_pricing/health_check.py b/src/zucai/predict/goal_pricing/health_check.py
index 1c3d13a..1e35e93 100644
--- a/src/zucai/predict/goal_pricing/health_check.py
+++ b/src/zucai/predict/goal_pricing/health_check.py
@@ -289,6 +289,7 @@ def _counts(targets):
         counts = years[str(row["year"])]
         counts["sides"] += 1
         counts["reference_only"] += int(row["reference_only"])
+        counts["away_ground"] += int(row["away_ground"])
         if not row["absence"]["listed"]:
             counts["absence." + str(row["absence"]["reason"])] += 1
         for key, visible in dict(
diff --git a/src/zucai/predict/goal_pricing/health_inputs.py b/src/zucai/predict/goal_pricing/health_inputs.py
index 4994b20..12ddc47 100644
--- a/src/zucai/predict/goal_pricing/health_inputs.py
+++ b/src/zucai/predict/goal_pricing/health_inputs.py
@@ -252,6 +252,8 @@ class Census:
                     self.comparisons["goals"]["different"] += 1
             self.seen(row, "neutral", row.get("neutral_venue"), "not_marked_neutral")
             census["neutral_venue"].add(row.get("neutral_venue", False))
+            for key in ("away_ground", "promotion_playoff"):
+                counts[key] += bool(row.get(key))
             form = forms.features(
                 row,
                 kickoff,
@@ -432,6 +434,7 @@ def target_rows(rows, form_history, schedule, tables, trial, audit):
                     next_match=upcoming,
                     lineup=None,
                     neutral=bool(row.get("neutral_venue")),
+                    away_ground=bool(row.get("away_ground")),
                     reference_only=entry["reference_only"],
                     windows={
                         str(n): dict(
diff --git a/src/zucai/predict/goal_pricing/health_report.py b/src/zucai/predict/goal_pricing/health_report.py
index 3d7400c..fe72c20 100644
--- a/src/zucai/predict/goal_pricing/health_report.py
+++ b/src/zucai/predict/goal_pricing/health_report.py
@@ -37,6 +37,8 @@ LABELS = {
     "form": "近况",
     "next_match": "下一场",
     "neutral": "中立场",
+    "away_ground": "名单上的客队是东道主",
+    "promotion_playoff": "升降级附加赛",
     "matches": "场数",
     "rows": "行数",
     "sides": "队次",
@@ -295,7 +297,9 @@ def _funnel(doc):
         "",
         "原始页按库内比赛数，训练按截点可见的同场记录。"
         "目标按本批队次统计，技术档位、事件和球员指最近 20 场窗口内有该类记录，可同时命中多档。"
-        "中立场只计明确标记。赛前首发训练栏要求有可核实的 11 人名单。横线表示该阶段不适用。",
+        "中立场只计明确标记，名单上的客队是东道主的另算一行。"
+        "升降级附加赛只教两队强弱，进球水平和主场优势另记一栏。"
+        "赛前首发训练栏要求有可核实的 11 人名单。横线表示该阶段不适用。",
         "",
         "| UTC 年 | 项目 | 采到 | 挂上 | 训练读到 | 目标读到 |",
         "|---|---|---:|---:|---:|---:|",
@@ -328,6 +332,8 @@ def _funnel(doc):
             "form",
             "reference_only",
             "neutral",
+            "away_ground",
+            "promotion_playoff",
         ):
             captured = key in {
                 "stats",
@@ -362,6 +368,7 @@ def _funnel(doc):
                     "next_match",
                     "coach",
                     "neutral",
+                    "away_ground",
                     "reference_only",
                 }
                 else "—"
@@ -456,12 +463,12 @@ def _hand_lists(lists):
                 f"{row['league']} {row['edition']}"
                 f"（{row['start_beijing']} 至 {row['end_beijing']}）"
             )
-            if "name" in row:
-                subject += f" 东道主 {row['name']}"
         else:
             subject = f"{row['league'] or '不限赛事'} {row['date_beijing']} " + "对".join(
                 row["teams"]
             )
+        if "name" in row:
+            subject += f" 东道主 {row['name']}"
         lines.append(f"- {_outcome(row)}。{subject}")
     if not venues["items"]:
         lines.append("没有规则，没有要处理的。")
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index 30e0a98..8c49f4e 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -12,7 +12,7 @@ from math import isfinite
 from pathlib import Path
 
 import pandas as pd
-from sqlalchemy import create_engine, inspect, select
+from sqlalchemy import create_engine, func, inspect, select
 from sqlalchemy.orm import Session
 
 from zucai.cross_day_decisions import load_decisions
@@ -33,6 +33,7 @@ from zucai.predict.goal_pricing.model import (
     earned_feature_names,
     same_coach,
 )
+from zucai.predict.goal_pricing.promotion_playoffs import PromotionPlayoffs
 from zucai.predict.pooled import SOURCES, _known_training_history, source_eligible_history
 from zucai.predict.seasons import season_bounds, season_for
 from zucai.predict.training_sources import actual_result_leagues
@@ -48,6 +49,7 @@ CONSERVATIVE = "conservative"
 THREE_HOURS = "three_hours"
 POLICIES = (CONSERVATIVE, THREE_HOURS)
 _SIDES = ("home", "away")
+_RED_CARDS = ("red card", "second yellow card", "yellow red card")
 _SOURCE_RANK = {source: rank for rank, source in enumerate(SOURCES)}
 _7_DAYS = pd.Timedelta(days=7)
 _14_DAYS = pd.Timedelta(days=14)
@@ -259,6 +261,40 @@ def _event_value(row):
     return row.event_type, row.detail or "", row.elapsed, row.extra
 
 
+def _coach_cards(session):
+    """The provider also books coaches: no player number, and eleven stay on the pitch."""
+    tables = inspect(session.connection())
+    if not all(tables.has_table(model.__tablename__) for model in (MatchEvent, MatchLineup)):
+        return frozenset()
+    cards = {}
+    query = select(
+        MatchEvent.provider_fixture_id,
+        MatchEvent.side,
+        MatchEvent.record_key,
+        MatchEvent.version,
+        MatchEvent.value,
+    ).where(
+        MatchEvent.event_type == "Card",
+        MatchEvent.player_id.is_(None),
+        func.lower(MatchEvent.detail).in_(_RED_CARDS),
+    )
+    for *card, value in session.execute(query):
+        player = value.get("player") if isinstance(value, dict) else None
+        name = coach_name_key(player.get("name")) if isinstance(player, dict) else ""
+        if name:
+            cards[tuple(card)] = name
+    names = defaultdict(set)
+    query = select(MatchLineup.provider_fixture_id, MatchLineup.side, MatchLineup.value).where(
+        MatchLineup.role == "team",
+        MatchLineup.provider_fixture_id.in_({fixture for fixture, *_ in cards}),
+    )
+    for fixture, side, value in session.execute(query):
+        coach = value.get("coach") if isinstance(value, dict) else None
+        if isinstance(coach, dict):
+            names[fixture, side].add(coach_name_key(coach.get("name")))
+    return frozenset(card for card, name in cards.items() if name in names[card[:2]])
+
+
 def _coach_value(row):
     coach = row.value.get("coach") if isinstance(row.value, dict) else None
     coach_id = coach.get("id") if isinstance(coach, dict) else None
@@ -398,7 +434,7 @@ def _events_by_side(rows):
             detail = detail.casefold()
             penalties += kind == "Goal" and detail == "penalty"
             own_goals += kind == "Goal" and detail == "own goal"
-            if kind == "Card" and detail in ("red card", "second yellow card", "yellow red card"):
+            if kind == "Card" and detail in _RED_CARDS:
                 if elapsed is None:
                     unknown_red_time = True
                 else:
@@ -572,6 +608,7 @@ class HistoryCorpus:
         self._links = _read_links(session, fixtures)
         self._results = _read_results(session, fixtures, self._links)
         self.awarded = _read_awarded(session, self._results)
+        self._playoffs = PromotionPlayoffs.read(session)
         self._statistics = _read_observations(
             session,
             fixtures,
@@ -607,12 +644,20 @@ class HistoryCorpus:
                 return read(reader)
 
         self._full_statistics_loader = load_full_statistics
+        coach_cards = _coach_cards(session)
+
+        def event_value(row):
+            kind, detail, *when = _event_value(row)
+            # The row stays: a complete page is unfit for use when one of its rows is gone.
+            card = row.provider_fixture_id, row.side, row.record_key, row.version
+            return kind, "" if card in coach_cards else detail, *when
+
         self._events = _read_observations(
             session,
             fixtures,
             MatchEvent,
             (MatchEvent.event_type, MatchEvent.detail, MatchEvent.elapsed, MatchEvent.extra),
-            _event_value,
+            event_value,
             MatchEvent.endpoint == "events",
         )
         self._coaches = _read_observations(
@@ -738,6 +783,8 @@ class HistoryCorpus:
                 continue
             best = min(rows, key=lambda row: (_SOURCE_RANK.get(row["source"], 99), row["match_id"]))
             selected.append(best)
+        if not awards_only:
+            self._playoffs.mark(selected)
         selected.sort(key=lambda row: (row["kickoff_utc"], row["match_id"]))
         if not rulings:
             return selected, []
@@ -1046,6 +1093,7 @@ class HistoryCorpus:
         }
         cropped._results = self._eligible_results(cutoff).copy(deep=True)
         cropped.awarded = self.awarded
+        cropped._playoffs = self._playoffs
         provenance = cropped._results.attrs
         if provenance.get("pending_fd_identity_overlaps"):
             retained = set(cropped._results.match_id)
diff --git a/src/zucai/predict/goal_pricing/manual_lists.py b/src/zucai/predict/goal_pricing/manual_lists.py
index 8a96c7b..91bf937 100644
--- a/src/zucai/predict/goal_pricing/manual_lists.py
+++ b/src/zucai/predict/goal_pricing/manual_lists.py
@@ -377,15 +377,12 @@ def _venues(rows, targets, venues, cutoff):
                 if day < today
                 else "fixture_pending"
             )
-            items.append(
-                _item(
-                    outcome,
-                    rule="fixture",
-                    league=league,
-                    date_beijing=day.isoformat(),
-                    teams=sorted(sides),
-                )
+            place = dict(
+                rule="fixture", league=league, date_beijing=day.isoformat(), teams=sorted(sides)
             )
+            if (league, day, sides) in venues.hosts:
+                place["name"] = venues.hosts[league, day, sides]
+            items.append(_item(outcome, **place))
     return dict(editions=editions, fixtures=len(venues.fixtures), items=items)
 
 
diff --git a/src/zucai/predict/goal_pricing/model.py b/src/zucai/predict/goal_pricing/model.py
index 1557df1..b334cbf 100644
--- a/src/zucai/predict/goal_pricing/model.py
+++ b/src/zucai/predict/goal_pricing/model.py
@@ -35,6 +35,7 @@ LEGACY_METRIC_PROFILE = "legacy"
 FULL_METRIC_PROFILE = "full-v1"
 METRIC_PROFILES = (LEGACY_METRIC_PROFILE, FULL_METRIC_PROFILE)
 TEAM_BLANK_METRICS = ("yellow_cards", "red_cards", "offsides")
+PROMOTION_PLAYOFFS = "升降级附加赛"
 STAT_TIERS = ("xg", "api", "fd")
 _EARNED_RIDGE = (1, 3, 10)
 _ABSENCE_FEATURES = ("own", "opponent")
@@ -466,6 +467,19 @@ def _valid_share(report):
     return report if report and 0 < report["share"] < 1 else None
 
 
+def _rate_column(row):
+    """A promotion play-off joins two divisions: neither league's scoring level learns from it."""
+    return PROMOTION_PLAYOFFS if row.get("promotion_playoff") else row["league"]
+
+
+def at_home(row):
+    """Which listed side plays on its own ground: the first, the second or neither."""
+    if row.get("neutral_venue", False):
+        return False, False
+    away = bool(row.get("away_ground", False))
+    return not away, away
+
+
 def prepare(rows, cutoff, *, earned=None, coach_changes=None):
     """Materialize compact numerical arrays once for a weekly cutoff."""
     cutoff = utc(cutoff)
@@ -476,15 +490,15 @@ def prepare(rows, cutoff, *, earned=None, coach_changes=None):
     if not np.isfinite(actual).all() or (actual < 0).any() or (actual % 1).any():
         raise ValueError("进球定价训练要求有效的常规时间比分")
     teams = sorted({row[f"{side}_id"] for row in rows for side in ("home", "away")})
-    league_names = sorted({row["league"] for row in rows})
+    league_names = sorted({_rate_column(row) for row in rows})
     team_index = {team: index for index, team in enumerate(teams)}
     league_index = {league: index for index, league in enumerate(league_names)}
     home = np.array([team_index[r["home_id"]] for r in rows])
     away = np.array([team_index[r["away_id"]] for r in rows])
     if (home == away).any():
         raise ValueError("进球定价训练要求不同的主客队身份")
-    league = np.array([league_index[r["league"]] for r in rows])
-    venues = np.array([not r.get("neutral_venue", False) for r in rows], dtype=float)
+    league = np.array([league_index[_rate_column(r)] for r in rows])
+    grounds = np.array([at_home(r) for r in rows], dtype=float)
     # Flatten sides in home block / away block order for indexed likelihoods.
     context = np.asarray([_context_values(r) for r in rows]).transpose(1, 0, 2).reshape(-1, 4)
     absences = None
@@ -510,7 +524,7 @@ def prepare(rows, cutoff, *, earned=None, coach_changes=None):
         np.r_[home, away],
         np.r_[away, home],
         np.tile(league, 2),
-        np.r_[venues, np.zeros(len(rows))],
+        grounds.T.ravel(),
         actual,
         earned.targets(rows),
         weight_inputs,
@@ -868,8 +882,11 @@ class GoalPricing:
             + strength(self.attack, away_id, fallback[0])
             + strength(self.defense, home_id, fallback[1])
         )
-        if not fixture.get("neutral_venue", False):
+        first, second = at_home(fixture)
+        if first:
             base_home += advantage
+        elif second:
+            base_away += advantage
         logs = [base_home, base_away] + self.match_factors.linear(_context_values(fixture))
         if self.absence_factors is not None:
             adjustment = self.absence_factors.adjustment(_absence_values(fixture))
diff --git a/src/zucai/predict/goal_pricing/neutral_venues.py b/src/zucai/predict/goal_pricing/neutral_venues.py
index 23cfc41..f2c72f9 100644
--- a/src/zucai/predict/goal_pricing/neutral_venues.py
+++ b/src/zucai/predict/goal_pricing/neutral_venues.py
@@ -36,6 +36,11 @@ def _unique_object(pairs):
     return fields
 
 
+def _ground(row, hosts):
+    # Two hosts in one match: the listed home side keeps the advantage.
+    return next((side for side in ("home", "away") if row[side] in hosts), "neutral")
+
+
 @dataclass(frozen=True)
 class _Edition:
     edition: str
@@ -48,6 +53,7 @@ class _Edition:
 class NeutralVenues:
     editions: dict[str, tuple[_Edition, ...]] = field(default_factory=dict)
     fixtures: frozenset[tuple[str | None, date, frozenset[str]]] = frozenset()
+    hosts: dict[tuple[str | None, date, frozenset[str]], str] = field(default_factory=dict)
 
     @classmethod
     def read(cls, path=None):
@@ -91,9 +97,9 @@ class NeutralVenues:
             ):
                 raise ValueError("中立场届次重复、日期区间重叠或东道主配置无效")
             editions[league].append(edition)
-        fixtures = set()
+        fixtures, venues = set(), {}
         for entry in document["fixtures"]:
-            if not isinstance(entry, dict) or set(entry) - {"league"} != {
+            if not isinstance(entry, dict) or set(entry) - {"league", "host"} != {
                 "date_beijing",
                 "home",
                 "away",
@@ -105,24 +111,35 @@ class NeutralVenues:
             if len(sides) != 2 or key in fixtures:
                 raise ValueError("中立场单场规则重复或两支球队相同")
             fixtures.add(key)
-        return cls({name: tuple(items) for name, items in editions.items()}, frozenset(fixtures))
+            if "host" in entry:
+                if entry["host"] not in sides:
+                    raise ValueError("中立场单场规则的东道主须是两队之一")
+                venues[key] = entry["host"]
+        return cls(
+            {name: tuple(items) for name, items in editions.items()}, frozenset(fixtures), venues
+        )
 
     def classify(self, row):
-        """Return the approved venue flag or None when no rule covers this match."""
+        """Say who plays at home: "home", "away", "neutral", or None without a rule."""
         league = row.get("league")
         editions = self.editions.get(league, ())
         if (not editions and not self.fixtures) or not row.get("home") or not row.get("away"):
             return None
         sides = frozenset((row["home"], row["away"]))
         day = instant(row["kickoff_utc"]).astimezone(BEIJING).date()
-        if (league, day, sides) in self.fixtures or (None, day, sides) in self.fixtures:
-            return True
+        for rule in ((league, day, sides), (None, day, sides)):
+            if rule in self.fixtures:
+                return _ground(row, {self.hosts[rule]} if rule in self.hosts else ())
         edition = next((item for item in editions if item.starts <= day <= item.ends), None)
-        return sides.isdisjoint(edition.hosts) if edition else None
+        return _ground(row, edition.hosts) if edition else None
 
     def apply(self, row):
         """Return the original row when no approved rule changes its venue flag."""
-        neutral = self.classify(row)
-        if neutral is None or bool(row.get("neutral_venue", False)) == neutral:
+        ground = self.classify(row)
+        if ground is None:
             return row
-        return dict(row, neutral_venue=neutral)
+        if bool(row.get("neutral_venue", False)) != (ground == "neutral"):
+            row = dict(row, neutral_venue=ground == "neutral")
+        if bool(row.get("away_ground", False)) != (ground == "away"):
+            row = dict(row, away_ground=ground == "away")
+        return row
diff --git a/src/zucai/predict/goal_pricing/promotion_playoffs.py b/src/zucai/predict/goal_pricing/promotion_playoffs.py
new file mode 100644
index 0000000..9995753
--- /dev/null
+++ b/src/zucai/predict/goal_pricing/promotion_playoffs.py
@@ -0,0 +1,63 @@
+"""Promotion play-offs that the archive files under the upper league.
+
+A play-off joins two divisions. Both teams' strength learns from it. The upper league's scoring
+level and home advantage do not.
+"""
+
+import json
+from bisect import bisect_left
+from collections import defaultdict
+
+import pandas as pd
+
+from zucai.predict.goal_pricing.known_schedule import read_schedule_rounds
+from zucai.predict.goal_pricing.league_standings import ADJUSTMENTS_PATH, league_round
+from zucai.predict.goal_pricing.same_level_form import competition_kind
+
+_YEAR = pd.Timedelta(days=330)
+
+
+class PromotionPlayoffs:
+    """Which matches are play-offs is settled before kickoff, so no cutoff applies to a label."""
+
+    def __init__(self, late_rounds=(), listed=()):
+        self.late_rounds, self.listed = frozenset(late_rounds), frozenset(listed)
+
+    @classmethod
+    def read(cls, session, path=ADJUSTMENTS_PATH):
+        rounds = read_schedule_rounds(session)
+        # Files without any round: a person wrote down which matches were play-offs. The league
+        # tables check these entries. The formal model must not stop at a table's other mistakes.
+        entries = json.loads(path.read_bytes())["adjustments"]
+        return cls(
+            (key for key, label in rounds.items() if league_round(label) is False),
+            (entry["match_id"] for entry in entries if entry["kind"] == "playoff"),
+        )
+
+    def mark(self, rows):
+        """In place. One team has played no ordinary match in this league for a year."""
+        late, ordinary = [], defaultdict(list)
+        for row in rows:
+            if competition_kind(row["league"]) != "league":
+                continue
+            if not self.listed.isdisjoint(row["member_ids"]):
+                row["promotion_playoff"] = True
+            elif not self.late_rounds.isdisjoint(row["member_ids"]):
+                late.append(row)
+            else:
+                for side in ("home_id", "away_id"):
+                    ordinary[row["league"], row[side]].append(row["kickoff_utc"])
+        for days in ordinary.values():
+            days.sort()
+
+        def belongs(league, team, kickoff):
+            days = ordinary.get((league, team), ())
+            first = bisect_left(days, kickoff - _YEAR)
+            return first < len(days) and days[first] < kickoff
+
+        for row in late:
+            if not all(
+                belongs(row["league"], row[side], row["kickoff_utc"])
+                for side in ("home_id", "away_id")
+            ):
+                row["promotion_playoff"] = True
diff --git a/src/zucai/predict/goal_pricing/same_level_form.py b/src/zucai/predict/goal_pricing/same_level_form.py
index 7b73d32..6fae112 100644
--- a/src/zucai/predict/goal_pricing/same_level_form.py
+++ b/src/zucai/predict/goal_pricing/same_level_form.py
@@ -87,6 +87,11 @@ class _Game:
     scored_home: int
     scored_away: int
     neutral: bool
+    away_ground: bool = False
+
+    @property
+    def host(self):
+        return self.away if self.away_ground else self.home
 
     def side(self, team):
         if team == self.home:
@@ -116,8 +121,9 @@ class _VenueMeans:
     def __init__(self, games):
         games = sorted(games, key=lambda game: game.known)
         self.times = [game.known for game in games]
-        self.home = list(accumulate(game.scored_home for game in games))
-        self.away = list(accumulate(game.scored_away for game in games))
+        scored = [game.side(game.host)[1:] for game in games]
+        self.home = list(accumulate(goals for goals, _ in scored))
+        self.away = list(accumulate(goals for _, goals in scored))
 
     def as_of(self, cutoff):
         count = bisect_left(self.times, cutoff)
@@ -164,6 +170,7 @@ class FormHistory:
                     int(row["home_goals"]),
                     int(row["away_goals"]),
                     bool(row.get("neutral_venue", False)),
+                    bool(row.get("away_ground", False)),
                 )
             )
 
@@ -256,7 +263,7 @@ class FormHistory:
         home, away = self._means(game.league, game.season, cutoff)
         if game.neutral:
             return ((home + away) / 2,) * 2
-        return (home, away) if team == game.home else (away, home)
+        return (home, away) if team == game.host else (away, home)
 
     def _opponent_raw(self, team, league, national, kickoff, shrink):
         games = self._window(team, league, national, kickoff, kickoff)
diff --git a/src/zucai/predict/goal_pricing/t157_model.py b/src/zucai/predict/goal_pricing/t157_model.py
index cd97010..ba33083 100644
--- a/src/zucai/predict/goal_pricing/t157_model.py
+++ b/src/zucai/predict/goal_pricing/t157_model.py
@@ -16,6 +16,7 @@ from zucai.predict.goal_pricing.model import (
     _context_values,
     _known_coach_changes,
     _visible,
+    at_home,
     score_matrix,
     training_weights,
 )
@@ -80,9 +81,10 @@ def _current_baseline(model, fixture):
     strength = attacks + defenses
     competition = np.array([level, level])
     baseline = level + attacks + defenses
-    if not fixture.get("neutral_venue", False):
-        competition[0] += advantage
-        baseline[0] += advantage
+    for side, own_ground in enumerate(at_home(fixture)):
+        if own_ground:
+            competition[side] += advantage
+            baseline[side] += advantage
     adjustment = (
         model.absence_factors.adjustment(_absence_values(fixture))
         if model.absence_factors is not None
diff --git a/src/zucai/predict/goal_pricing/t164_model.py b/src/zucai/predict/goal_pricing/t164_model.py
index c9fb1fa..51bf3cb 100644
--- a/src/zucai/predict/goal_pricing/t164_model.py
+++ b/src/zucai/predict/goal_pricing/t164_model.py
@@ -664,6 +664,8 @@ class CandidateFold(FormCandidateFold):
                         },
                         neutral_venue=bool(row.get("neutral_venue")),
                     )
+                    if row.get("away_ground"):
+                        entry["away_ground"] = True
                 rows.append(entry)
             self._target_inputs[key] = rows
         return self._target_inputs[key]
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 54e08a2..03d261a 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -35,7 +35,11 @@ from zucai.predict.experiments.evaluate import fold_cutoff
 from zucai.predict.goal_pricing import awarded_results
 from zucai.predict.goal_pricing.absence_replay import BASELINE, BASELINE_FILE, AbsenceReplay
 from zucai.predict.goal_pricing.evaluation import Comparisons, actual_buckets
-from zucai.predict.goal_pricing.history import future_rows_used, load_corpus
+from zucai.predict.goal_pricing.history import (
+    _full_training_rows,
+    future_rows_used,
+    load_corpus,
+)
 from zucai.predict.goal_pricing.known_schedule import (
     MotivationSchedule,
     conditional_schedule_audit,
@@ -54,6 +58,7 @@ from zucai.predict.goal_pricing.model import (
     fit_pair,
     prepare,
 )
+from zucai.predict.goal_pricing.national_targets import route_national_target
 from zucai.predict.goal_pricing.neutral_venues import CONFIG as NEUTRAL_VENUES_PATH
 from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
 from zucai.predict.goal_pricing.replay import AUDIT_SIZE, _digest, _folds, _json, _read_session
@@ -158,10 +163,17 @@ def read_lock(directory):
     return choice, digest
 
 
+def _questions(corpus, rows):
+    """Ask each real match once, under the competition its daily forecast uses."""
+    questions = []
+    for row in _full_training_rows(rows):
+        target, _ = route_national_target(corpus.fixture(row["match_id"]), corpus._fixtures)
+        questions.append(dict(row, league=target["league"]))
+    return questions
+
+
 def _visible(worker, cutoff):
     # Count only the common, time-filtered input. Do not open or score an evaluation fold.
-    from zucai.predict.goal_pricing.history import _full_training_rows
-
     rows = worker.corpus._known_results(cutoff)
     if worker.metric_profile == FULL_METRIC_PROFILE:
         rows = _full_training_rows(rows)
@@ -637,6 +649,8 @@ class Replay:
 
     def fixtures(self, start, end):
         rows = self.corpus.matches(start, end)
+        if self.metric_profile == FULL_METRIC_PROFILE:
+            rows = _questions(self.corpus, rows)
         if self.trial_weeks:
             window = 0 if start == SELECTION_START else 1
             weeks = _slice(_folds(rows), *self.trial_weeks[window])
diff --git a/src/zucai/predict/goal_pricing/technical_form.py b/src/zucai/predict/goal_pricing/technical_form.py
index 7a0d8ba..21151d1 100644
--- a/src/zucai/predict/goal_pricing/technical_form.py
+++ b/src/zucai/predict/goal_pricing/technical_form.py
@@ -51,6 +51,8 @@ class _EarnedSeason:
                 _observed, pair = reading
                 if pair is None and previous[2] == 0:
                     continue
+                if pair is not None and games_by_id[match_id].away_ground:
+                    pair = pair[::-1]
                 current = (*pair, 1) if pair is not None else (0.0, 0.0, 0)
                 changes.append((time, *(v - old for v, old in zip(current, previous, strict=True))))
                 previous = current
@@ -188,6 +190,8 @@ class TechnicalFormHistory(FormHistory):
                 continue
             if game.neutral:
                 means = ((means[0] + means[1]) / 2,) * 2
+            elif game.away_ground:
+                means = means[::-1]
             opponent = game.away
             if team != game.home:
                 pair, means, opponent = pair[::-1], means[::-1], game.home
diff --git a/tests/test_t182_neutral_venues.py b/tests/test_t182_neutral_venues.py
index debd590..11257be 100644
--- a/tests/test_t182_neutral_venues.py
+++ b/tests/test_t182_neutral_venues.py
@@ -36,7 +36,7 @@ def test_only_confirmed_edition_and_fixture_are_neutral(tmp_path):
     edition = dict(TARGET, away="非主办球队")
     assert rules.apply(edition) == dict(edition, neutral_venue=True)
     host = dict(TARGET, away="东道主二", neutral_venue=True)
-    assert rules.apply(host) == dict(host, neutral_venue=False)
+    assert rules.apply(host) == dict(host, neutral_venue=False, away_ground=True)
     scoped = dict(TARGET, league="示例超级杯", home="客队", away="主队")
     assert rules.apply(scoped) == dict(scoped, neutral_venue=True)
     other = dict(TARGET, kickoff_utc="2026-07-12T16:00:00+00:00")
diff --git a/tests/test_t245_full_replay.py b/tests/test_t245_full_replay.py
index 2ce9848..44507f8 100644
--- a/tests/test_t245_full_replay.py
+++ b/tests/test_t245_full_replay.py
@@ -542,6 +542,7 @@ def test_global_sample_before_slicing_and_identity_ablations(monkeypatch):
     monkeypatch.setattr(t164_replay, "HOLDOUT_START", utc("2024-10-01T00:00Z"))
     worker = object.__new__(t164_replay.Replay)
     worker.corpus = SimpleNamespace(matches=lambda *_: rows, first_team_technical_utc=None)
+    worker.metric_profile = t164_replay.LEGACY_METRIC_PROFILE
     worker.trial_type = Trial
     worker.trial_weeks = None
     args = dict(
```

## 附三：参考测试 `tests/test_t264_small_readings.py`

SHA-256 `05d0dec84e187f77e4169f662f28ba14e366a40984e5dce935646f3a558af398`，438 行。

```python
"""T264: play-offs keep out of a league's scoring level, the real host gets home, and the
exam asks every match once."""

import json
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from test_t147_goal_pricing_daily import daily_database as daily_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_t185_health_check import _run
from test_t213_hand_lists import game, section
from test_train_output_t16 import training_db as training_db
from zucai.models import Base, Match, MatchRound, Result, Team
from zucai.predict.goal_pricing import formal, health_report, history, model, t157_model
from zucai.predict.goal_pricing.national_targets import route_national_target
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.promotion_playoffs import PromotionPlayoffs
from zucai.predict.goal_pricing.same_level_form import FormHistory, competition_kind
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory

START = pd.Timestamp("2025-04-01T10:00Z")
CUTOFF = pd.Timestamp("2026-12-01T00:00Z")
LEAGUE = "葡甲"


def _row(key, home, away, days, *, league=LEAGUE, members=None):
    return dict(
        match_id=key,
        league=league,
        home_id=home,
        away_id=away,
        kickoff_utc=START + timedelta(days=days),
        member_ids=members or (key,),
    )


def _marked(rows, late=(), listed=()):
    PromotionPlayoffs(late, listed).mark(rows)
    return [row["match_id"] for row in rows if row.get("promotion_playoff")]


def test_a_late_round_is_a_play_off_when_one_team_never_played_in_the_league():
    season = [_row(f"s{n}", *pair, n) for n, pair in enumerate(((1, 2), (2, 3), (3, 1)))]
    final, crossing = _row("final", 1, 2, 200), _row("down", 3, 9, 200)
    return_leg = _row("back", 9, 3, 204)
    lower = _row("lower", 8, 9, 190)
    rows = [*season, lower, final, crossing, return_leg]
    late = ("final", "down", "back", "lower")
    assert _marked(rows, late) == ["lower", "down", "back"]
    # Without the label a stranger may just as well be a new name for a club of this league.
    assert _marked([dict(row) for row in rows if "promotion_playoff" not in row]) == []


def test_a_team_belongs_to_the_league_for_330_days_after_its_last_ordinary_match():
    for days, marked in ((330, []), (331, ["late"])):
        rows = [_row("a", 1, 2, 0), _row("late", 1, 2, days)]
        assert _marked(rows, ["late"]) == marked
    # The rows may come in any order.
    rows = [_row("late", 1, 2, 331), _row("b", 1, 2, 100), _row("a", 1, 2, 0)]
    assert _marked(rows, ["late"]) == []
    # The ordinary matches of the next season come later and prove nothing.
    rows = [_row("late", 1, 2, 0), _row("a", 1, 2, 30)]
    assert _marked(rows, ["late"]) == ["late"]


def test_any_copy_carries_the_label_and_only_leagues_count():
    copies = [
        _row("jc:1", 1, 9, 0, members=("fd:1", "jc:1")),
        _row("cup", 1, 9, 9, league="瑞典杯"),
    ]
    assert _marked(copies, ["fd:1", "cup"]) == ["jc:1"]


def test_a_written_down_play_off_needs_no_label_and_proves_no_membership():
    rows = [_row("jc:1", 1, 9, 0, members=("fd:1", "jc:1")), _row("next", 1, 9, 4)]
    assert _marked(rows, ["next"], ["fd:1"]) == ["jc:1", "next"]


def _stored(session):
    session.add_all(Team(id=number, name=f"球队{number}") for number in (11, 12, 13, 14))
    session.flush()
    games = (
        ("apif:1", 11, 12, 0, "Regular Season - 1"),
        ("fd:SWE:2", 11, 13, 200, None),
        ("jc:2", 11, 13, 200, None),
        ("apif:3", 11, 12, 210, "Regular Season - 2"),
        ("apif:4", 13, 12, 220, "Relegation Round"),
        ("apif:5", 14, 12, 230, "Apertura - 3"),
    )
    for key, home, away, days, label in games:
        kickoff = START + timedelta(days=days)
        pair = dict(home_team_id=home, away_team_id=away, status="finished")
        twin = dict(counterpart_id="fd:SWE:2") if key == "jc:2" else {}
        source = key.split(":")[0]
        session.add(
            Match(match_id=key, source=source, league=LEAGUE, kickoff_utc=kickoff, **pair, **twin)
        )
        session.flush()
        known = dict(available_utc=kickoff + timedelta(hours=3), available_source="captured")
        session.add(Result(match_id=key, home_goals=2, away_goals=1, **known))
        if label:
            session.add(
                MatchRound(
                    match_id=key,
                    provider="apif",
                    provider_match_id=key,
                    round_label=label,
                    via="own_row",
                    captured_utc=CUTOFF,
                )
            )
    session.flush()


@pytest.fixture
def corpus():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        _stored(session)
        yield history.HistoryCorpus(session)
    engine.dispose()


def test_the_archive_marks_a_play_off_and_keeps_its_league(corpus):
    # Team 13 did play here before the play-off, but no label or list says what that match was.
    # A label that names no stage says nothing either: team 14 may be new in this league.
    assert not any(row.get("promotion_playoff") for row in corpus.view(CUTOFF))
    corpus._playoffs = PromotionPlayoffs(corpus._playoffs.late_rounds, ["fd:SWE:2"])
    for view in (corpus, corpus.truncated(CUTOFF)):
        rows = view.view(CUTOFF)
        assert {row["league"] for row in rows} == {LEAGUE} and len(rows) == 5
        marked = [row["match_id"] for row in rows if row.get("promotion_playoff")]
        assert marked == ["jc:2", "apif:4"]


def test_the_shipped_adjustments_name_the_play_offs_without_a_round():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        playoffs = PromotionPlayoffs.read(session)
    engine.dispose()
    assert "fd:JPN:20221113:kyoto:kumamoto" in playoffs.listed and not playoffs.late_rounds
    assert competition_kind(model.PROMOTION_PLAYOFFS) != "league"


# Team 9 plays nowhere else: beaten three nil at home and away by two teams of the upper league.
TIES = ((1, 9, 3, 0), (9, 1, 0, 3), (2, 9, 3, 0), (9, 2, 0, 3), (3, 4, 1, 1), (4, 3, 1, 1))


def _season(extra=(), count=120, **mark):
    rng = np.random.default_rng(264)
    games = [
        (*(rng.choice(8, 2, replace=False) + 1), *rng.poisson((1.6, 1.0))) for _ in range(count)
    ]
    rows = []
    for index, (home, away, *goals) in enumerate([*games, *extra]):
        kickoff = START + timedelta(hours=12 * index)
        row = dict(home_id=int(home), away_id=int(away), kickoff_utc=kickoff, league="英超")
        row.update(match_id=str(index), available_utc=kickoff + timedelta(hours=3))
        row.update(home_goals=int(goals[0]), away_goals=int(goals[1]))
        rows.append(row | mark if index >= len(games) else row)
    return rows


def test_only_the_scoring_column_of_a_play_off_differs():
    together, separate = (
        model.prepare(_season(TIES, promotion_playoff=mark), CUTOFF) for mark in (False, True)
    )
    names = list(separate.league_index)
    column = [names[index] for index in separate.leagues]
    assert column == ([*["英超"] * 120, *[model.PROMOTION_PLAYOFFS] * len(TIES)]) * 2
    assert together.half_samples.keys() == separate.half_samples.keys() == {"英超"}
    assert together.team_index == separate.team_index
    for field in ("attack", "defense", "home", "actual", "earned", "context"):
        np.testing.assert_array_equal(getattr(together, field), getattr(separate, field))
    for left, right in zip(together.weight_inputs, separate.weight_inputs, strict=True):
        np.testing.assert_array_equal(left, right)


def test_a_play_off_teaches_strength_but_no_league_its_scoring_level():
    plain, learned, separate = (
        model.fit(rows, CUTOFF, model.Parameters())
        for rows in (_season(), _season(TIES), _season(TIES, promotion_playoff=True))
    )

    def level(fitted):
        column = fitted.league_index["英超"]
        return fitted.log_league_rates[column], fitted.home_advantage[column]

    def moved(fitted):
        return np.abs(np.subtract(level(fitted), level(plain)))

    assert set(learned.league_index) == {"英超"}
    assert set(separate.league_index) == {"英超", model.PROMOTION_PLAYOFFS}
    assert (moved(separate) < moved(learned)).all(), (moved(separate), moved(learned))
    win = [
        fitted.predict(dict(league="英超", home_id=1, away_id=9))["probabilities"]["had"]["h"]
        for fitted in (plain, learned, separate)
    ]
    assert win[0] < min(win[1:]), win
    # The published forecast names leagues only.
    record = dict(source="fd", available_source="captured", available_utc=START)
    published = formal._model_metadata(defaultdict(str), [record], separate, "t148-v1")
    assert published["prediction_leagues"] == ["英超"]


RULES = dict(
    version=1,
    editions=[
        dict(
            league="欧洲杯",
            edition="2024",
            start_beijing="2024-06-15",
            end_beijing="2024-07-15",
            hosts=["德国", "瑞士"],
        )
    ],
    fixtures=[
        dict(date_beijing="2025-04-01", home="甲", away="乙"),
        dict(date_beijing="2025-04-02", home="甲", away="乙", host="乙"),
        dict(date_beijing="2025-04-03", home="甲", away="乙", league="瑞超", host="甲"),
    ],
)


def _rules(tmp_path, document=RULES):
    path = tmp_path / "venues.json"
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return NeutralVenues.read(path)


def _game(day, home="甲", away="乙", league="瑞超", **extra):
    return dict(league=league, home=home, away=away, kickoff_utc=f"{day}T10:00:00Z", **extra)


def test_a_rule_says_who_plays_at_home_whichever_way_the_match_is_listed(tmp_path):
    rules = _rules(tmp_path)
    cases = (
        (_game("2025-04-01"), "neutral"),
        (_game("2025-04-02"), "away"),
        (_game("2025-04-02", "乙", "甲"), "home"),
        (_game("2025-04-03"), "home"),
        (_game("2025-04-03", league="挪超"), None),
        (_game("2024-06-20", "法国", "荷兰", "欧洲杯"), "neutral"),
        (_game("2024-06-20", "法国", "德国", "欧洲杯"), "away"),
        (_game("2024-06-20", "瑞士", "德国", "欧洲杯"), "home"),
        (_game("2024-08-20", "法国", "德国", "欧洲杯"), None),
    )
    for row, ground in cases:
        assert rules.classify(row) == ground
        flags = dict(neutral={"neutral_venue": True}, away={"away_ground": True}).get(ground, {})
        assert rules.apply(row) == {**row, **flags}
    # A flag that an earlier rule left behind does not survive.
    stale = _game("2025-04-02", neutral_venue=True)
    assert rules.apply(stale) == dict(stale, neutral_venue=False, away_ground=True)
    stale = _game("2025-04-03", away_ground=True)
    assert rules.apply(stale) == dict(stale, away_ground=False)
    for host in ("丙", "", None):
        with pytest.raises(ValueError):
            _rules(tmp_path, dict(RULES, fixtures=[dict(RULES["fixtures"][0], host=host)]))


def _turned(row):
    """The same match, listed the other way round and marked as played at the away side's."""
    swap = dict(home_id="away_id", away_id="home_id", home_goals="away_goals")
    swap["away_goals"] = "home_goals"
    return dict({key: row[swap.get(key, key)] for key in row}, away_ground=True)


def test_a_match_listed_the_wrong_way_round_teaches_the_same():
    rows = _season(count=160)
    turned = [_turned(row) if index % 3 == 0 else row for index, row in enumerate(rows)]
    wrong = [dict(row, away_ground=False) for row in turned]
    right, same, other = (
        model.fit(games, CUTOFF, model.Parameters()) for games in (rows, turned, wrong)
    )
    for field in ("attack", "defense", "log_league_rates", "home_advantage"):
        np.testing.assert_allclose(getattr(right, field), getattr(same, field), atol=1e-5)
    assert abs(other.home_advantage[0] - right.home_advantage[0]) > 0.05

    fixture = dict(league="英超", home_id=1, away_id=2)
    listed, away = right.predict(fixture), right.predict(dict(fixture, away_ground=True))
    flipped = dict(fixture, home_id=2, away_id=1)
    np.testing.assert_allclose(
        away["score_matrix"], np.transpose(right.predict(flipped)["score_matrix"])
    )
    had = [result["probabilities"]["had"]["h"] for result in (listed, away)]
    neutral = right.predict(dict(fixture, neutral_venue=True))["probabilities"]["had"]["h"]
    assert had[0] > neutral > had[1]

    turned, plain = (
        t157_model._current_baseline(right, row)[1:]
        for row in (dict(fixture, away_ground=True), flipped)
    )
    np.testing.assert_allclose(turned, [values[::-1] for values in plain])


class _Earned:
    """Every match has its earned goals ready, listed side by listed side."""

    def targets(self, rows, *, require_technical):
        return np.array([row["pair"] for row in rows]).reshape(-1, 2)

    def technical_revisions(self, row):
        stats = dict.fromkeys(("home_stats", "away_stats"), {"expected_goals": 1})
        pair = row["home_goals"] + 0.5, row["away_goals"] + 0.25 + row["home_goals"] / 8
        if row.get("away_ground"):
            pair = row["home_goals"] + 0.25 + row["away_goals"] / 8, row["away_goals"] + 0.5
        return [(pd.Timestamp(row["available_utc"]).value, dict(stats, pair=pair, stat_tier="xg"))]


@pytest.mark.parametrize("technical", [False, True])
def test_recent_form_expects_goals_from_the_side_that_really_played_at_home(technical):
    def history_of(games):
        if not technical:
            return FormHistory(games)
        months = pd.date_range("2025-04-01", periods=6, freq="MS", tz="UTC")
        return TechnicalFormHistory(
            games, _Earned(), earned_models=dict.fromkeys(months, _Earned())
        )

    rows = _season(count=160)
    turned = [_turned(row) if index % 3 == 0 else row for index, row in enumerate(rows)]
    wrong = [dict(row, away_ground=False) for row in turned]
    at = START + timedelta(days=90)
    target = dict(league="英超", home_id=1, away_id=2, kickoff_utc=at, match_id="next")
    right, same, other = (
        history_of(games).features(target, at, opponent_adjusted=True)
        for games in (rows, turned, wrong)
    )
    assert right == same and right != other
    if technical:
        ratios = [form["home"]["windows"][6]["earned_attack_ratio"] for form in (right, other)]
        assert ratios[0] != ratios[1]


def test_the_hand_list_report_names_the_real_host():
    hosted, neutral = (("友谊赛", date(2025, 3, day), frozenset("甲丙")) for day in (5, 6))
    venues = NeutralVenues(fixtures=frozenset((hosted, neutral)), hosts={hosted: "丙"})
    report = section([game("friendly", "友谊赛", "2025-03-05", 1, 3)], {}, venues=venues)
    assert [row.get("name") for row in report["venues"]["items"]] == ["丙", None]
    lines = health_report._hand_lists(report)
    assert [line.split("。")[1] for line in lines if "友谊赛 2025-03-" in line] == [
        "友谊赛 2025-03-05 丙对甲 东道主 丙",
        "友谊赛 2025-03-06 丙对甲",
    ]


def test_the_health_check_counts_real_hosts_and_play_offs(daily_database, tmp_path, monkeypatch):
    before = _run(daily_database, tmp_path / "before")
    corpus = history.load_corpus(daily_database)
    row = corpus.view(pd.Timestamp(before["as_of_utc"]))[-1]
    day = (row["kickoff_utc"] + timedelta(hours=8)).date()
    rule = row["league"], day, frozenset((row["home"], row["away"]))
    target = before["targets"][:2]
    [league] = {side["league"] for side in target}
    away = next(side["team"] for side in target if side["side"] == "away")
    day = (pd.Timestamp(target[0]["kickoff_utc"]) + timedelta(hours=8)).date()
    ahead = league, day, frozenset(side["team"] for side in target)
    hosts = {rule: row["away"], ahead: away}
    venues = NeutralVenues(fixtures=frozenset(hosts), hosts=hosts)
    monkeypatch.setattr(NeutralVenues, "read", lambda: venues)
    marks = PromotionPlayoffs((), [row["match_id"]])
    monkeypatch.setattr(PromotionPlayoffs, "read", lambda session: marks)
    after = _run(daily_database, tmp_path / "after")
    years = before["training"]["years"], after["training"]["years"]
    for key in ("away_ground", "promotion_playoff"):
        assert [sum(year[key] for year in doc.values()) for doc in years] == [0, 1]
        assert years[1][str(row["kickoff_utc"].year)][key] == 1
    assert [side["away_ground"] for side in after["targets"]] == [True, True, False, False]
    text = (tmp_path / "after" / "health.md").read_text(encoding="utf-8")
    year = row["kickoff_utc"].year
    assert f"| {year} | 名单上的客队是东道主 | — | — | 1 | 2 |" in text
    assert f"| {year} | 升降级附加赛 | — | — | 1 | — |" in text


def test_the_exam_asks_a_match_with_two_rows_once_and_as_the_daily_forecast_does():
    friendly, sold = "国际友谊赛", "国际赛"
    games = (
        ("apif:7", friendly, 21, 22, 0, (2, 0), None),
        ("jc:7", sold, 21, 22, 0, (2, 0), "apif:7"),
        ("apif:8", friendly, 21, 23, 3, (1, 1), None),
        ("jc:8", sold, 21, 23, 3, (1, 0), "apif:8"),  # nobody knows which score is right
        ("jc:9", sold, 23, 22, 6, (0, 0), None),
        ("apif:10", friendly, 22, 21, 9, (0, 3), None),
    )
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(
            Team(id=n, name=name) for n, name in ((21, "中国"), (22, "日本"), (23, "韩国"))
        )
        session.flush()
        for key, league, home, away, days, goals, twin in games:
            kickoff = START + timedelta(days=days)
            session.add(
                Match(
                    match_id=key,
                    source=key.split(":")[0],
                    league=league,
                    home_team_id=home,
                    away_team_id=away,
                    kickoff_utc=kickoff,
                    status="finished",
                    counterpart_id=twin,
                )
            )
            session.flush()
            known = dict(available_utc=kickoff + timedelta(hours=3), available_source="captured")
            session.add(Result(match_id=key, home_goals=goals[0], away_goals=goals[1], **known))
        session.flush()
        corpus = history.HistoryCorpus(session)
    engine.dispose()
    exam = Replay(corpus, None, None, {}, None, metric_profile=model.FULL_METRIC_PROFILE)
    asked = exam.fixtures(START, CUTOFF)
    assert [(row["match_id"], row["league"], row["member_ids"]) for row in asked] == [
        ("jc:7", friendly, ("apif:7", "jc:7")),
        ("jc:9", sold, ("jc:9",)),
        ("apif:10", friendly, ("apif:10",)),
    ]
    targets = corpus.targets(START, asked)
    daily = [
        route_national_target(corpus.fixture(row["match_id"]), corpus._fixtures)[0] for row in asked
    ]
    assert [row["league"] for row in targets] == [row["league"] for row in daily]
    # Replays of older models stay byte for byte.
    old = Replay(corpus, None, None, {}, None).fixtures(START, CUTOFF)
    assert [(row["match_id"], row["league"]) for row in old] == [
        (key, league) for key, league, *_ in games
    ]
```

## 附四：参考测试 `tests/test_t264_coach_cards.py`

SHA-256 `799240c8319fd4c608e1bcdc8e46c92ba3bfac1dd64682d89d4976a82668c693`，123 行。

```python
"""A booked coach leaves eleven players on the pitch; an unnumbered player does not."""

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai.models import Base, Match, MatchEvent, MatchLineup, Result, Team
from zucai.predict.goal_pricing import history

TEAMS = (11, 12)
KICKOFF = pd.Timestamp("2026-08-04T10:00Z")
CUTOFF = KICKOFF + pd.Timedelta(days=1)
PAGE = dict(
    provider="apif",
    provider_fixture_id="1",
    match_id="apif:1",
    period_basis="90",
    extra_time_included=False,
    eligible_90=True,
    available_utc=KICKOFF + pd.Timedelta(hours=3),
    availability_basis="captured",
    captured_utc=KICKOFF + pd.Timedelta(hours=3),
    raw_sha256="0" * 64,
    raw_location="offline:fixture",
    parser_version="synthetic-t264",
    version=1,
)


def _row(kind, key, side, value, **fields):
    team = TEAMS[side == "away"]
    return kind(
        **PAGE, record_key=key, side=side, team_id=team, raw_value=value, value=value, **fields
    )


def _card(key, side, name, *, number=None, detail="Red Card", elapsed=45):
    value = {"player": {"id": number, "name": name}}
    fields = dict(endpoint="events", event_type="Card", detail=detail, elapsed=elapsed)
    return _row(MatchEvent, key, side, value, player_id=number, **fields)


def _events(*cards, home_coach="B. Svensson", away_coach="A. Ferreira"):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(Team(id=number, name=f"球队{number}") for number in TEAMS)
        session.flush()
        session.add(
            Match(
                match_id="apif:1",
                source="apif",
                league="离线赛事",
                home_team_id=TEAMS[0],
                away_team_id=TEAMS[1],
                kickoff_utc=KICKOFF,
                status="finished",
            )
        )
        session.flush()
        score = dict(home_goals=1, away_goals=1, available_source="captured")
        session.add(Result(match_id="apif:1", available_utc=PAGE["available_utc"], **score))
        for side, name in (("home", home_coach), ("away", away_coach)):
            coach = {"coach": {"id": 7, "name": name}}
            fields = dict(endpoint="lineups", role="team", captured_before_kickoff=False)
            session.add(_row(MatchLineup, f"{side}:team", side, coach, **fields))
        session.add_all(cards)
        session.flush()
        [row] = history.HistoryCorpus(session).view(CUTOFF)
    engine.dispose()
    return row["home_events"], row["away_events"]


@pytest.mark.parametrize("name", ["B. Svensson", "Bo Svensson", "bo svénsson"])
@pytest.mark.parametrize("detail", ["Red Card", "Second Yellow card", "Yellow Red Card"])
def test_a_booked_coach_leaves_eleven_players(name, detail):
    home, away = _events(_card("a", "home", name, detail=detail))
    assert home == dict(penalties=0, own_goals=0, red_minutes=(), red_fraction=0.0)
    assert away["red_fraction"] == 0.0


@pytest.mark.parametrize(
    "card",
    [
        _card("a", "home", "Wyldson"),
        _card("a", "home", None),
        _card("a", "home", "A. Ferreira"),
        _card("a", "home", "B. Svensson", number=9),
    ],
    ids=["another name", "no name", "the other side's coach", "a player with a number"],
)
def test_every_other_red_card_still_leaves_ten(card):
    home, _ = _events(card)
    assert home["red_minutes"] == (45,) and home["red_fraction"] == 0.5


@pytest.mark.parametrize("name", ["B. Svensson", None])
def test_a_coach_without_a_name_clears_nobody(name):
    home, _ = _events(_card("a", "home", name), home_coach=None)
    assert home["red_fraction"] == 0.5


def test_the_rest_of_the_page_still_counts():
    cards = _card("a", "home", "Bo Svensson", elapsed=30), _card("b", "home", "J. Lee", number=5)
    home, _ = _events(*cards)
    assert home["red_minutes"] == (45,) and home["red_fraction"] == 0.5


def test_only_red_cards_are_looked_up(monkeypatch):
    found, read = [], history._coach_cards
    monkeypatch.setattr(history, "_coach_cards", lambda session: found.append(read(session)) or ())
    _events(
        _card("a", "home", "B. Svensson", detail="Yellow Card"), _card("b", "home", "B. Svensson")
    )
    assert [card[2] for card in found[0]] == ["b"]


def test_a_database_without_these_tables_has_no_booked_coach():
    engine = create_engine("sqlite://")
    with Session(engine) as session:
        assert history._coach_cards(session) == frozenset()
    engine.dispose()
```

## 附五：名单里加的 8 场附加赛（12-29 备好，**等所有者批**）

队名、开球时刻照库里的写。项目自己的读法收得下；放进参考改法的副本，拿数据 `41bed3c2` 数，8 场全认出来，一共 152 场；读这份名单的 7 个测试文件 131 条全过；体检第 9 项那一步在同一份数据上跑过，8 条都是「按编号找到，不进表」。比分只写在说明里，和库里存的一样（韩职第二回合存的是九十分钟 1:1）。

```json
[
  {"league": "芬超", "season": "2021", "kind": "playoff", "evidence": ["https://en.wikipedia.org/wiki/2021_Veikkausliiga"], "note": "2021 年芬超升降级附加赛第一回合：第二级的罗瓦涅米 2-1 芬超第 11 名 AC奥卢。不是芬超联赛的比赛；football-data 的芬兰文件把它和联赛放在一起，没有轮次。", "match_id": "fd:FIN:20211103:rovaniemi:ac-oulu", "home": "Rovaniemi", "away": "AC奥卢", "kickoff_utc": "2021-11-03T16:30:00Z"},
  {"league": "芬超", "season": "2021", "kind": "playoff", "evidence": ["https://en.wikipedia.org/wiki/2021_Veikkausliiga"], "note": "2021 年芬超升降级附加赛第二回合：AC奥卢 2-0 罗瓦涅米，总分 3-2 留在芬超。不是芬超联赛的比赛；football-data 的芬兰文件把它和联赛放在一起，没有轮次。", "match_id": "fd:FIN:20211107:ac-oulu:rovaniemi", "home": "AC奥卢", "away": "Rovaniemi", "kickoff_utc": "2021-11-07T14:00:00Z"},
  {"league": "芬超", "season": "2022", "kind": "playoff", "evidence": ["https://en.wikipedia.org/wiki/2022_Veikkausliiga"], "note": "2022 年芬兰第二级的升级附加赛决赛：第二名 TPS图尔 4-0 第三名雅罗，胜者去打升降级附加赛。两队都不是芬超球队；football-data 的芬兰文件把它和联赛放在一起，没有轮次。", "match_id": "fd:FIN:20221017:tps:jaro", "home": "TPS图尔", "away": "雅罗", "kickoff_utc": "2022-10-17T15:30:00Z"},
  {"league": "芬超", "season": "2022", "kind": "playoff", "evidence": ["https://en.wikipedia.org/wiki/2022_Veikkausliiga"], "note": "2022 年芬超升降级附加赛第一回合：第二级的 TPS图尔 1-1 芬超第 11 名拉赫蒂。不是芬超联赛的比赛；football-data 的芬兰文件把它和联赛放在一起，没有轮次。", "match_id": "fd:FIN:20221020:tps:lahti", "home": "TPS图尔", "away": "拉赫蒂", "kickoff_utc": "2022-10-20T15:30:00Z"},
  {"league": "芬超", "season": "2022", "kind": "playoff", "evidence": ["https://en.wikipedia.org/wiki/2022_Veikkausliiga"], "note": "2022 年芬超升降级附加赛第二回合：拉赫蒂 2-1 TPS图尔，总分 3-2 留在芬超。不是芬超联赛的比赛；football-data 的芬兰文件把它和联赛放在一起，没有轮次。", "match_id": "fd:FIN:20221023:lahti:tps", "home": "拉赫蒂", "away": "TPS图尔", "kickoff_utc": "2022-10-23T14:00:00Z"},
  {"league": "芬超", "season": "2026", "kind": "playoff", "evidence": ["https://www.flashscore.com/news/soccer-veikkausliiga-all-square-after-first-leg-as-pk-35-and-jaro-fight-for-place-in-veikkausliiga/0Is9wNfJ/", "https://en.wikipedia.org/wiki/2026_Veikkausliiga"], "note": "2026 年芬超升降级附加赛第一回合：第二级的 PK-35 1-1 芬超第 11 名雅罗。不是芬超联赛的比赛；football-data 的芬兰文件把它和联赛放在一起，没有轮次。", "match_id": "fd:FIN:20261021:pk-35:jaro", "home": "PK-35", "away": "雅罗", "kickoff_utc": "2026-10-21T15:30:00Z"},
  {"league": "韩职", "season": "2026", "kind": "playoff", "evidence": ["https://www.koreatimes.co.kr/sports/20261210/opening-leg-of-k-league-promotion-playoffs-ends-in-draw"], "note": "2026 年韩职升降级附加赛第一回合：韩职K2 第 3 名首尔衣恋 1-1 韩职最后一名光州。不是韩职联赛的比赛；库里没有轮次名。", "match_id": "apif:1654424", "home": "apif:team:2749", "away": "光州", "kickoff_utc": "2026-12-09T10:00:00Z"},
  {"league": "韩职", "season": "2026", "kind": "playoff", "evidence": ["https://www.koreatimes.co.kr/sports/20261212/gwangju-fc-staying-put-in-k-league-1-for-27-after-winning-playoffs"], "note": "2026 年韩职升降级附加赛第二回合：九十分钟 1-1，加时光州 2-1 胜，总分 3-2 留在韩职。不是韩职联赛的比赛；库里没有轮次名。", "match_id": "apif:1654425", "home": "光州", "away": "apif:team:2749", "kickoff_utc": "2026-12-12T05:00:00Z"}
]
```
