# T263-4 上下半场分开的数放进新模型

## 来源

- 所有者 2026-12-28 21:18 同意开工的那一包里就有这一样：「上下半场分开的数据另要问接口五六天，也放这一版」，见 [T263](T263-in-store-inputs-for-new-model.md)。所有者 12-29 说过「同意采上下半场，告诉经理和审查」，采的那一半是 T75-2（[#585](https://github.com/qw5563680/FOOTBALL/pull/585)，12-30 装上）。
- 做法、参考改法、测试、量出来的数都是审查窗口的：[#228 的评论 8281329595](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8281329595)（怎么算）、[评论 8285390364](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8285390364)（附一）、[评论 8285390861](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8285390861)（附二）。Claude 核了两份的指纹、在今天的主干上贴得上、树对得上、新测试和格式检查过，和九个开着的 PR 逐个试合不撞（见「写单时查过的三样」）。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：同样是全场 15 脚射门，有的队多半在上半场打出来，有的队多半在下半场。上半场比分还没怎么牵着比赛走，那时打出来的机会可能更能说明本事。新模型现在只看全场总数，分不出来。有没有用，大考说了算。

每天的预测一个数不变（正式模型 `t148-v1` 和 `t164-pre` 都不读这一样）；不多问接口，不花钱，不碰 `data/`，不改表，不改工作流文件，不加开关。

## 大白话

1. 库里已经有一部分比赛「上半场、下半场各打了几脚门、几个角球……」的数（T75-2 每天拿用不完的次数在补，从新往老问）。
2. 这一张让新模型读它：每场球，上半场、下半场各当成一整场，用同一把「机会值多少球」的尺子各量一遍，看这支队是上半场打得多，还是下半场打得多。
3. 下半场的机会本来就比上半场多，所以要**先减掉同一个赛事最近一年的平均**。不减的话，有数的队和没数的队会因此差开，差的只是「采没采到」。
4. 每队看最近 20 场同级别比赛，合成两个数：自己这边、对手那边。没有数的队是 0，等于「和别人一样」。
5. 放在新模型附加项的最后一样，名字 `halves`。大考里自己占一轮，**用不用由大考定**。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T263-4-halves`，一个 PR，标题 `【AI交接】T263-4: 新模型加上下半场`。
- **今天的主干上就能开工，不用等别的 PR。**
- 审查：DeepSeek；合并前核对：核对窗口；合并前量一遍：审查窗口（验收丙）。不改工作流文件、不碰 `data/`、不改表，**能整个退回**。
- 要改的文件 21 个，加 852 减 40，一半多是测试。参考改法分两份：附一是程序和文档（14 个文件），附二是测试（7 个文件），**两份一起装**，可以直接用；和参考不一样的地方在 PR 里写明为什么。
- 合并以后跟一班 `operation=predict` 确认、一次 `t164-pre` 试算，能和挨着合的共用。
- **要在大考的试跑以前装好；试跑和真跑中间别合。**

## 现状（主干 `11240c4c220971c98b0b978b95f0b6354cb82876`）

1. `src/zucai/predict/goal_pricing/version_parameters.py` 第 21 行：新模型的附加项现在七样（`roster`、`on_pitch`、`shape`、`video`、`absent_minutes`、`transfers`、`referee`）。
2. 上下半场的数存在数据分支 `state/half_statistics/`，一个月一份（`YYYY-MM.jsonl`）。数据提交 `9976ecf76ed8d05716ccb1fb0057a1d6ec93f04e` 上有 8 份（2026-05 到 2026-12）。读它的函数是 `src/zucai/stats_halves.py` 第 123 行的 `read_halves`；**新模型现在不读。**
3. 补采还在走：审查窗口 01-02 00:19 写的是还剩 18,520 场没问，从新往老问，推的是 1 月 6 日前后才问到 2024-25 那一季（它数的，Claude 没重数）。
4. 每天那条路：`src/zucai/cloud_predict.py` 第 1557–1570 行把裁判那十二个文件放到技术库旁边，少一份就整批不用、日志写一句、预测照出。上下半场的月份文件现在不放。
5. 大考还原：`src/zucai/predict/goal_pricing/t245_restore.py` 第 40 行带裁判的文件，第 164 行「一个裁判都没有就停」。上下半场现在不带。
6. 体检（`health_report.py` 第 950–951 行「新加的几样」那一节）没有上下半场的行。

体检有关的数：这一张只在「新加的几样」那一节多一张小表（按年数训练比赛里有上下半场分开的数的有几场），**别的每一项都不该变**。写单时 Claude 没有跑整库体检（那是核对窗口的活）；改前这张小表不存在，改后的数由核对窗口在验收乙里贴出来。

## 范围

1. 新文件 `src/zucai/predict/goal_pricing/t263_halves.py`：
   - 读 `state/half_statistics/` 里「有数」的那些。某一项半边没有，两边都不用；牌和越位不用（那一页没发生的就空着，分不清是零还是没有）。
   - 上半场、下半场各当成一整场（次数乘二，百分比照旧），用当月那一份「机会折算成进球」的尺子各折一遍，看上半场折出来的比下半场多还是少。**有红牌的比赛不算。**
   - **再减掉同赛事最近一年的平均**（主队、客队分开；有 30 场以上才算）。
   - 每队看最近 20 场同级别比赛（和「近况」同一个窗口），加起来除以（场数＋10）。没有数的队是 0。
   - 两个量：自己这边、对手那边。
2. **什么时候算「知道了」**：照技术统计那一套。踢完七天内采到的，从采到那一刻起算；往回补的，从那场比赛之后的周一 12:00（UTC）起算；并且不早于那一场的赛果。截点以后才知道的一律看不见，大考审计那一段也查得出来。
3. 新模型附加项最后多一样 `halves`（`version_parameters.py`、`t164_model.py`、`t164_players.py`、`t164_context.py`、`t164_daily.py`、`t164_replay.py`）；大考里自己占一轮，选参明细多一行，审计多看一道（`t182_selection_audit.py`）。
4. 每天那条路把冻结清单列出的月份文件放到技术库旁边（`cloud_predict.py`、`technical.py`）：少一份、指纹不符、读不出来，整批不用，日志写一句「上下半场的数没有还原，要用它的版本这一班都当没有」，**预测照出**。
5. 大考还原（`t245_restore.py`）带上这些文件；一场有数的都没有就停下，写「这份存档里没有上下半场的数，大考不能跑」。
6. 体检「新加的几样」多一张小表，按年数有数的场次（`health_inputs.py`、`health_report.py`）。
7. `docs/ARCHITECTURE.md` 一节（附一里有）。
8. 测试：新的一份 `tests/test_t263_halves.py`（22 条）；老测试改六份，都是「把附加项一样一样数出来」的那种，多数一样。改了哪几条、为什么，在 PR 里逐条写明。

## 不做

- 不多问接口，不改补采的先后。
- 不动 `t148-v1`、`t164-pre`：每天的预测、日报、记分一个数不变。
- 不加开关。用不用由大考定，不由这一张定。
- 半全场那几格（玩法、记分）不改。
- 不碰赔率。
- **不看它在挑参数那一段（2025-08 到 2026-06）和留出那一段（2026-07 起）上准不准**；甲、乙只比指纹、只量用时和内存，丙只用 2025 年 8 月以前的比赛。
- 不为这一样另存中间结果到盘上。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**：两份参考改法贴在主干 `11240c4c220971c98b0b978b95f0b6354cb82876` 上，树是 `60c78dc9c4ec76317899caba1a5646f0241df8a0`（Claude 贴过，和审查窗口写的一样）。Claude 拿这棵树和开着的九个 PR 逐个试合：#642、#644、#647、#654、#659、#662、#668、#671、#672，**都不撞**。T294（大考再快一截，等 #659）也改 `t164_replay.py`、`t164_context.py`、`t245_restore.py`；审查窗口拿它的附一（装在 #659 上）试过，不撞（它试的，Claude 没重试）。**谁后交审，谁先把主干合进来。**
2. **数是不是同一种数法**：下面「试过的」里的指纹是审查窗口那个脚本印的（产物去掉带 `seconds` 的键以后的 SHA-256 前 16 位），用时是墙上的钟。体检那张小表数的是「训练比赛」里有数的，不是 `state/half_statistics/` 里的行数：后者还包括「问过、没有数」的和不在训练里的比赛，两个数对不上是正常的，PR 里写明各是多少。
3. **实现者拿不拿得到同一份数据**：测试只用 `data/fixtures/` 和测试里自己拼的小库，不联网。整库那一遍（验收乙）归核对窗口，真比赛那一遍（验收丙）归审查窗口。

## 验收标准

### 甲、交审以前（Codex）

1. 全套测试全过；`ruff check src tests`、`ruff format --check src tests` 过。
2. 新测试先在没改的主干上跑一遍（只放测试、不放程序），把输出贴出来：应当是不过的。
3. 把改法逐处改坏，至少十二处，每一处写明是哪条测试抓住的：减不减平均、够不够三十场、翻不翻倍、红牌的比赛、半边缺数、往回补的从周一起算、不早于赛果、截点当时、没数的队是零、少一份文件、指纹不符、大考没有数要停。
4. 老测试改了哪几条，逐条写明为什么。
5. PR 里贴：手上那份库，`t148-v1`、`t164-pre` 当天那一批改前改后的指纹（一字不差）；新模型带前七样、不带这一样，改前改后也一字不差。写明是哪一份库。

### 乙、合并以前（核对窗口，断网，整库）

1. 正式模型 `t148-v1`、`t164-pre` 当天那一批，改前改后逐字节一样。
2. 带上这一样走大考的一周：报用时和最高占的内存（审查窗口在五个联赛的库上量的是每一周多 1.9 秒、内存没多）。
3. 把月份文件弄坏三种（少一份、内容改一个字、整个文件夹没有）：每天那条路都只多一行日志，预测照出，和没弄坏时正式模型那一批逐字节一样。
4. 体检改前改后 `--compare`：只多「上下半场」那张小表，别的逐项一样；小表的数贴出来。
5. 对得上，在 PR 上写「可以合并」「每天的预测没变」。不看、不报准不准。

### 丙、合并以前（审查窗口，只用 2025 年 8 月以前的真比赛）

1. 数够了就量一遍（推的是 1 月 6 日前后），结果照实贴在 PR 上：有数的比赛多少场、量的是哪一段、看得出看不出变化。
2. 量出来是**算法有毛病**（比如有数的队和没数的队被无缘无故拉开），在这个 PR 里改好再合，不另开单返工。
3. 量出来**看不出变好、也看不出变差**：照合。所有者 12-26、12-28 定的是这几样都放进去、大考一样一样写明有没有用；12-31 裁判那一样量出来没差别，所有者定的也是「裁判还是要放」。
4. 量出来**明显变差**：先不合，Claude 用大白话讲给所有者，请所有者定。

### 丁、合并以后（Claude 收）

- 确认班成功；正式模型的版本、参数指纹不变，和上一班同场比没有因为这张单变的；日志里没有「上下半场的数没有还原」；多带这些月份文件花了几秒，从日志里读出来写上。
- 试算 `t164-pre` 和核对窗口合并前算的一样。回执。

## 以后要补（同时记在任务表 #228 的埋点）

- 补采问到 2024-25 那一季以前，新模型学的比赛里有数的只占一小部分。**大考开跑以前，请核对窗口再贴一次体检那张小表**，照实写明各年有数的有几场；太少的话，这一样在大考里量不出东西，报告里要照实写。
- 牌和越位这两项半场的数现在不用（空着分不清是零还是没有）。以后要是想用，得先让采集把「零」和「没有」分开存，没写单。
- 大考的内存：审查窗口在量（国内联赛的技术数据补齐以后，抽查那一步推算会过 14 GB），量实了另贴，不归这一张。

## 试过的

- 审查窗口：今天的主干装上两份，整套 11,084 条全过，`ruff` 两样过；新测试 22 条；52 处逐处改坏，处处抓住（在 `f2cbb7c1e6160bc3a958c056bacc085ac39d3b44`＋#655＋#659 上做的）。
- 审查窗口：第 630 班两批 14 场，改前改后的指纹一样：`t148-v1` 是 `d9ce661e80bb13f4`，`t164-pre` 是 `8018485fbbcd058c`；新模型带前七样、不带这一样也一样（`ca92f639c73fd8d8`）。
- 审查窗口：五个联赛的库（学 126,642 场），编了 3,038 场上下半场的假数，大考每一周多 1.9 秒，内存没多。**真比赛上有没有用，还没量**（验收丙）。
- Claude：两份的指纹对；贴在主干 `11240c4c…` 上，树 `60c78dc9c4ec76317899caba1a5646f0241df8a0`；新测试 22 条过；`ruff` 两样过；整套测试 Claude 自己那一遍的结果写在这张单子的 PR 正文里。上面审查窗口的指纹、用时，Claude 没重跑。

## 附一 参考改法：程序和文档（审查窗口写的；14 个文件，加 357 减 24；746 行，SHA-256 `fe2421a5c314d55ed8e90ea18959d01659deedcfa84e938a275c782e97c48b3e`，末尾留一个换行；贴在主干 `11240c4c220971c98b0b978b95f0b6354cb82876` 上）

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 1d370a9..c170d4f 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -4132,7 +4132,7 @@ Log Loss 差，负数代表带上后损失更低。区间按 UTC 周整块重抽
 
 ### T263-1 在场攻防、名单、阵型、录像裁判与缺阵分钟
 
-只有 `full-v1` 的 `expected` 可以在版本的 `selected_configuration.extras` 里按顺序选用本节的五项和后两节的转会、裁判。
+只有 `full-v1` 的 `expected` 可以在版本的 `selected_configuration.extras` 里按顺序选用本节的五项和后三节的转会、裁判、上下半场。
 每日预测和回放共用这些值，依据保存在 `t164_inputs.personnel.home/away.extras`。
 空清单沿用原来的两组独立拟合，输出省略 `extras`。接力的周文件按整份配置认，旧的半成品须重算。
 
@@ -4156,12 +4156,12 @@ Log Loss 差，负数代表带上后损失更低。区间按 UTC 周整块重抽
    写入 `usual_absent_minutes`，预测也减同一个值。本队多缺只能少进，对手多缺只能多进。
    没有名单、有分钟的比赛不足五场或去掉伤停时，两列对应的数值和可用标记归零。
 
-七项只要开一项，杯赛、欧战、国家队等非联赛组就沿用联赛组学到的八列系数和可用标记系数。
-八列分别为原来的首发攻防差、在场攻防分的本场减近期、缺阵分钟、裁判各两列，只取已启用的列。
+八项只要开一项，杯赛、欧战、国家队等非联赛组就沿用联赛组学到的十列系数和可用标记系数。
+十列分别为原来的首发攻防差、在场攻防分的本场减近期、缺阵分钟、裁判、上下半场各两列，只取已启用的列。
 先把这些贡献加到底数，再拟合其余列。没有联赛训练行就借零。比较猜首发的作用时关掉前六列，
 保留近期与平时的差。日报把三份影响合起来判断强弱，猜不出首发时仍可按缺阵分钟计入。
 
-完整版选参先全开，再按顺序各试一次去掉单项，最后一起去掉前四项和转会，保留缺阵分钟当时的选择。
+完整版选参先全开，再按顺序各试一次去掉单项，最后一起去掉前四项、转会和上下半场，保留缺阵分钟当时的选择。
 裁判一直开着，不试去掉。
 只在选参窗口的每场比分损失改善超过 0.0005 才去掉。最终报告逐项列覆盖、两种取法的四种得分和结论。
 体检第 10 节按年数替补、事件和能切段的比赛，列出月初拟合规模及可算缺阵分钟的队次和平均值。
@@ -4217,6 +4217,25 @@ Log Loss 差，负数代表带上后损失更低。区间按 UTC 周整块重抽
 体检第 10 节末尾按 UTC 年列场数、松紧的平均值和上下限。以前有可计的比赛、算出来恰好是 0 的也计入，
 有名字但没历史的不计。没有文件时说明原因。
 
+### T263-4 机会多出在上半场还是下半场
+
+`halves` 排在 `referee` 后面。只用 `state/half_statistics/` 里已经存下的页，不多问接口。
+
+- 每个半场都当成踢满一场：个数和进球翻倍，控球率这类百分比照旧。某一项有一个半场没数，两个半场都不用它。
+  黄牌、红牌、越位留空分不清是没有还是没写，也不用。再用当月的赚得进球拟合，各折成两队该进几个。
+- 一队的偏向是上半场的数除以下半场的数取对数，再减去同赛事那天以前 365 天同一边（主队或客队）的平均。
+  多数比赛下半场机会更多，不减平均，有数的场次多的队就会和没数的队差开。平均至少要有 30 场已知的比赛。
+  有红牌的比赛不算。
+- 在近况那二十场里，把有数的场次加起来除以场数加 10。只用当场开球前已知的比赛。一页的可知时刻和补采的技术数据
+  用同一套规则，也不早于赛果可知。
+- 学两个数，正负不限。`own_first_half` 是本队进攻的偏向，`other_first_half` 是对手防守时别人进攻的偏向。
+  没有数的队按 0 算，等于普通队，不另设标记。
+
+依据放在 `t164_inputs.halves.home/away`，写明用了几场、两个数和其中最晚一页的可知时刻，大考逐场核对它早于截点和开球。
+每天把冻结清单列出的月份文件放到技术库旁边，少一份、指纹不符、写入失败或读不出时整批都不用，只记日志，预测照出。
+大考还原时先读一遍，一场有数的都没有就停下。每份都记入还原底账。`expected_lineup_models.halves` 记录份数、
+有数的场数和这几份合起来的 SHA256。体检第 10 节按 UTC 年列有数的场数。
+
 ### T184 完整版训练样本与证据
 
 以下规则只适用于 `full-v1`。训练先按截点取得已核实的赛果，再按 UTC 开球时刻及有序主客队编号分组。
diff --git a/src/zucai/cloud_predict.py b/src/zucai/cloud_predict.py
index ba9dfda..433ee35 100644
--- a/src/zucai/cloud_predict.py
+++ b/src/zucai/cloud_predict.py
@@ -1507,6 +1507,7 @@ def record_experiment_unavailable(archive, run_id, production_state, *, reason):
 
 def _goal_pricing_technical_source(archive, run, directory, *, restore):
     from zucai.predict.goal_pricing.new_teams import PROVIDERS, SCORES
+    from zucai.predict.goal_pricing.t263_halves import HALF_FILE
     from zucai.predict.goal_pricing.t263_transfers import MANIFEST as TRANSFERS_MANIFEST
     from zucai.predict.goal_pricing.technical import TechnicalRestoreError
     from zucai.publication_history import git_read
@@ -1554,20 +1555,29 @@ def _goal_pricing_technical_source(archive, run, directory, *, restore):
                     _atomic_write(directory / TRANSFERS_MANIFEST, frozen_file(TRANSFERS_MANIFEST))
                 except (OSError, ValueError) as exc:
                     LOG.warning("转会名单没有还原，要用它的版本这一班出不来：%s", exc)
-            # All of them or none: half a record would change what a man is like.
-            written = []
-            try:
-                names = [key for name in REFEREES if (key := f"state/audit/{name}") in files]
-                if not names:
-                    raise ValueError("采集清单里没有")
-                (directory / "state/audit").mkdir(parents=True, exist_ok=True)
-                for key, raw in {key: frozen_file(key) for key in names}.items():
-                    _atomic_write(directory / key, raw)
-                    written.append(directory / key)
-            except (OSError, ValueError) as exc:
-                for path in written:
-                    path.unlink(missing_ok=True)
-                LOG.warning("裁判的名字没有还原，要用它的版本这一班都当普通裁判：%s", exc)
+            # All of them or none: half a record would change what a man or a side is like.
+            for names, missing in (
+                (
+                    [key for name in REFEREES if (key := f"state/audit/{name}") in files],
+                    "裁判的名字没有还原，要用它的版本这一班都当普通裁判：%s",
+                ),
+                (
+                    [key for key in sorted(files) if HALF_FILE.fullmatch(key)],
+                    "上下半场的数没有还原，要用它的版本这一班都当没有：%s",
+                ),
+            ):
+                written = []
+                try:
+                    if not names:
+                        raise ValueError("采集清单里没有")
+                    (directory / names[0]).parent.mkdir(parents=True, exist_ok=True)
+                    for key, raw in {key: frozen_file(key) for key in names}.items():
+                        _atomic_write(directory / key, raw)
+                        written.append(directory / key)
+                except (OSError, ValueError) as exc:
+                    for path in written:
+                        path.unlink(missing_ok=True)
+                    LOG.warning(missing, exc)
     except (KeyError, TypeError, ValueError, OSError) as exc:
         raise TechnicalRestoreError(
             "technical_data_invalid", str(exc), manifest_sha256=manifest_sha
diff --git a/src/zucai/predict/goal_pricing/health_inputs.py b/src/zucai/predict/goal_pricing/health_inputs.py
index ff42c69..7764771 100644
--- a/src/zucai/predict/goal_pricing/health_inputs.py
+++ b/src/zucai/predict/goal_pricing/health_inputs.py
@@ -425,6 +425,7 @@ def added_inputs(pitch, rows, cutoff):
         on_pitch=pitch.scores(month, known).receipt,
         absent_minutes=_absent_minutes(pitch.players, rows, cutoff),
         transfers=_transfers(pitch.players, rows, cutoff),
+        halves=_halves(pitch.players, rows, cutoff),
         referees=_referees(pitch, rows, cutoff),
     )
 
@@ -469,6 +470,20 @@ def _transfers(players, rows, cutoff):
     )
 
 
+def _halves(players, rows, cutoff):
+    """By year, the matches measured half by half by this cutoff."""
+    history = players.halves
+    if not history.receipt["files"]:
+        return dict(reason="库旁边没有上下半场的文件")
+    years = defaultdict(lambda: Counter(matches=0, with_halves=0))
+    for row in rows:
+        counts = years[str(row["kickoff_utc"].year)]
+        counts["matches"] += 1
+        page = history.page(players._members(row, cutoff), cutoff.value)
+        counts["with_halves"] += page is not None
+    return dict(years={year: dict(counts) for year, counts in years.items()})
+
+
 def _referees(pitch, rows, cutoff):
     """By year, the matches with a name, with one before the kickoff, and with a number."""
     history = pitch.players.referees
diff --git a/src/zucai/predict/goal_pricing/health_report.py b/src/zucai/predict/goal_pricing/health_report.py
index a30e9bc..88325a7 100644
--- a/src/zucai/predict/goal_pricing/health_report.py
+++ b/src/zucai/predict/goal_pricing/health_report.py
@@ -251,6 +251,8 @@ LABELS = {
     "transfers": "转会",
     "left": "平均走了几个踢满的人",
     "joined": "平均来了几个踢满的人",
+    "halves": "上下半场",
+    "with_halves": "有上下半场分开的数",
     "referees": "裁判",
     "men": "认出的裁判",
     "named": "写着裁判",
@@ -698,6 +700,25 @@ def _added(added):
     return lines
 
 
+def _halves(found):
+    if found is None:
+        return []  # A document from before this input.
+    if "reason" in found:
+        return ["", f"上下半场没数：{found['reason']}。"]
+    names = ("matches", "with_halves")
+    return [
+        "",
+        "训练比赛里，上下半场分开的数：",
+        "",
+        "| UTC 年 | " + " | ".join(map(_label, names)) + " |",
+        "|---|" + "---:|" * len(names),
+        *(
+            f"| {year} | " + " | ".join(str(counts[name]) for name in names) + " |"
+            for year, counts in sorted(found["years"].items())
+        ),
+    ]
+
+
 def _referees(found):
     if found is None:
         return []  # A document from before this input.
@@ -948,5 +969,6 @@ def render(doc):
     )
     lines.extend(_swapped(doc["swapped_pages"]))
     lines.extend(_added(doc["added_inputs"]))
+    lines.extend(_halves(doc["added_inputs"].get("halves")))
     lines.extend(_referees(doc["added_inputs"].get("referees")))
     return "\n".join(lines) + "\n"
diff --git a/src/zucai/predict/goal_pricing/t164_context.py b/src/zucai/predict/goal_pricing/t164_context.py
index fa2bba2..eb6bca1 100644
--- a/src/zucai/predict/goal_pricing/t164_context.py
+++ b/src/zucai/predict/goal_pricing/t164_context.py
@@ -22,6 +22,7 @@ from zucai.predict.goal_pricing.model import (
     fit_pair,
 )
 from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
+from zucai.predict.goal_pricing.t263_halves import Halves
 from zucai.predict.goal_pricing.t263_referees import Referees
 
 _SIDES = ("home", "away")
@@ -273,11 +274,17 @@ class PersonnelAdapter:
         """The men of this fold's training matches, for the names of its targets."""
         return Referees(self.players.referees, history, cutoff, self._pitch())
 
+    def halves(self, history, cutoff, form):
+        """How this fold's matches went half by half, in the windows of its recent form."""
+        return Halves(self.players.halves, history, cutoff, form, self.players._members)
+
     def receipts(self, extras):
         """What the chosen version read, for the exam and for the day's document."""
         receipt = self.expected.receipts()
         if "referee" in extras:
             receipt["referees"] = self.players.referees.receipt
+        if "halves" in extras:
+            receipt["halves"] = self.players.halves.receipt
         return receipt
 
     def lineups(
diff --git a/src/zucai/predict/goal_pricing/t164_daily.py b/src/zucai/predict/goal_pricing/t164_daily.py
index 205480f..06ba9ac 100644
--- a/src/zucai/predict/goal_pricing/t164_daily.py
+++ b/src/zucai/predict/goal_pricing/t164_daily.py
@@ -19,6 +19,7 @@ from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
 from zucai.predict.goal_pricing.national_targets import route_national_target
 from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
 from zucai.predict.goal_pricing.t164_context import DailySchedule, prepare_fold
+from zucai.predict.goal_pricing.t263_halves import HalfHistory
 from zucai.predict.goal_pricing.t263_referees import RefereeHistory
 from zucai.predict.goal_pricing.version_parameters import (
     VersionParameters,
@@ -251,6 +252,7 @@ def build_attachments(
     read_seconds = perf_counter() - started if measure else None
     contexts, documents, cache = {}, {}, {}
     referees = RefereeHistory.for_day(database) if "referee" in trial.extras else None
+    halves = HalfHistory.for_day(database) if "halves" in trial.extras else None
     checks = {}
     for batch in batches:
         cutoff = utc(batch["as_of_utc"])
@@ -275,6 +277,8 @@ def build_attachments(
             if referees is not None:
                 # The frozen pages are common to all batches. Each fold resolves names anew.
                 context.personnel.players.referees = referees
+            if halves is not None:
+                context.personnel.players.halves = halves
             if on_fitted is not None:
                 on_fitted(cutoff, context.history, context.baseline)
             contexts[cutoff] = context, perf_counter() - started if measure else None
diff --git a/src/zucai/predict/goal_pricing/t164_model.py b/src/zucai/predict/goal_pricing/t164_model.py
index 45005db..2ee9c52 100644
--- a/src/zucai/predict/goal_pricing/t164_model.py
+++ b/src/zucai/predict/goal_pricing/t164_model.py
@@ -106,10 +106,14 @@ _MINUTES = ("own_absent_minutes", "other_absent_minutes")
 # One number for both sides: what it does to all goals, and to those of the side at home.
 # It needs no flag. An unknown referee reads zero, and whether a page names him says nothing.
 _REFEREE = ("referee_goals", "referee_home")
+# How far each attack leans towards the first half, and how far those who meet this defense do.
+# They need no flag either. Without measured halves a side reads zero, like an even one.
+_HALVES = ("own_first_half", "other_first_half")
 # Who plays this match, who misses it and who referees it. Cups, European and national matches
 # with a roster are far too few to learn it from, so they borrow what the leagues teach.
 _LEAGUE_TAUGHT = {
     *_REFEREE,
+    *_HALVES,
     *_FULL_KNOWN,
     *_FULL_LINEUP_KNOWN,
     *_PERSONNEL_FIELDS["expected"],
@@ -262,6 +266,8 @@ def _full_personnel_fields(trial):
         free += tuple(name for name, sign in columns if not sign)
         signed = tuple(name for name, sign in columns if sign)
         free = _FULL_KNOWN + _FULL_LINEUP_KNOWN + free
+        if "halves" in trial.extras:
+            free = _HALVES + free
         if "referee" in trial.extras:
             free = _REFEREE + free
         return free, _PERSONNEL_FIELDS[mode] + signed
@@ -353,7 +359,16 @@ def _league_taught(trial):
     return [i - len(fields) for i, name in enumerate(fields) if name in _LEAGUE_TAUGHT]
 
 
-def _full_personnel_columns(trial, counts, evidence, *, use_absences, disabled, referee=(0.0, 0.0)):
+def _full_personnel_columns(
+    trial,
+    counts,
+    evidence,
+    *,
+    use_absences,
+    disabled,
+    referee=(0.0, 0.0),
+    halves=((0.0, 0.0), (0.0, 0.0)),
+):
     mode = trial.personnel_mode
     absent = trial.use_absence_counts and use_absences and "absence_count" not in disabled
     weighted = use_absences and not {"weighted_absence", "player_strength"} & disabled
@@ -386,6 +401,7 @@ def _full_personnel_columns(trial, counts, evidence, *, use_absences, disabled,
             rows.append(
                 [
                     *([strictness, -lean if i else lean] if "referee" in trial.extras else ()),
+                    *((halves[i][0], halves[1 - i][1]) if "halves" in trial.extras else ()),
                     *used,
                     *used,
                     *free,
@@ -588,8 +604,22 @@ class CandidateFold(FormCandidateFold):
         """Who refereed what, as known at this cutoff. Every trial reads the same answer."""
         return self.personnel.referees(self.rows, self.cutoff)
 
+    @cached_property
+    def halves(self):
+        """Who leaned towards the first half, as known at this cutoff and as of each match."""
+        return self.personnel.halves(self.rows, self.cutoff, self.form)
+
     def _personnel_columns(
-        self, trial, row, at, evidence, *, use_absences, training=False, strictness=0.0
+        self,
+        trial,
+        row,
+        at,
+        evidence,
+        *,
+        use_absences,
+        training=False,
+        strictness=0.0,
+        halves=((0.0, 0.0), (0.0, 0.0)),
     ):
         if self.full_profile:
             first, second = at_home(row)
@@ -600,6 +630,7 @@ class CandidateFold(FormCandidateFold):
                 use_absences=use_absences,
                 disabled=self.disabled_features,
                 referee=(strictness, strictness * (first - second)),
+                halves=halves,
             )
             if "absent_minutes" in trial.extras and not training:
                 columns, _ = _against_usual(trial, columns, self.usual_absent_minutes(trial))
@@ -698,7 +729,10 @@ class CandidateFold(FormCandidateFold):
             referees = np.zeros(len(self.rows))
             if "referee" in trial.extras:
                 referees = self.referees.training
-            for row, strictness in zip(self.rows, referees, strict=True):
+            halves = np.zeros((len(self.rows), 2, 2))
+            if "halves" in trial.extras:
+                halves = self.halves.training
+            for row, strictness, leans in zip(self.rows, referees, halves, strict=True):
                 at = utc(row["kickoff_utc"])
                 has_personnel = trial.personnel_mode != "count" and not (
                     first_possible is None or at < first_possible
@@ -731,6 +765,7 @@ class CandidateFold(FormCandidateFold):
                         use_absences=True,
                         training=True,
                         strictness=strictness,
+                        halves=leans,
                     )
                 )
             if "absent_minutes" in trial.extras:
@@ -894,6 +929,7 @@ class CandidateFold(FormCandidateFold):
             "roster" in trial.extras,
             "transfers" in trial.extras,
             "referee" in trial.extras,
+            "halves" in trial.extras,
             "absent_minutes" in trial.extras,
         )
         if key not in self._target_inputs:
@@ -910,6 +946,8 @@ class CandidateFold(FormCandidateFold):
                 entry = {"form": form, "motivation": motive, "personnel": people}
                 if "referee" in trial.extras:
                     entry["referee"] = self.referees.evidence(row)
+                if "halves" in trial.extras:
+                    entry["halves"] = self.halves.evidence(row)
                 if self.full_profile and all_evidence:
                     counts = _full_absence_counts(row, at, training=False)[0]
                     entry.update(
@@ -955,6 +993,12 @@ class CandidateFold(FormCandidateFold):
                         entry["personnel"],
                         use_absences=use_absences,
                         strictness=entry["referee"]["strictness"] if "referee" in entry else 0.0,
+                        halves=[
+                            (slot["attack"], slot["defense"])
+                            for slot in (entry["halves"][side] for side in SIDES)
+                        ]
+                        if "halves" in entry
+                        else ((0.0, 0.0), (0.0, 0.0)),
                     ),
                 )
             )
diff --git a/src/zucai/predict/goal_pricing/t164_players.py b/src/zucai/predict/goal_pricing/t164_players.py
index ce7dd84..51553fd 100644
--- a/src/zucai/predict/goal_pricing/t164_players.py
+++ b/src/zucai/predict/goal_pricing/t164_players.py
@@ -28,6 +28,7 @@ from zucai.predict.goal_pricing.history import (
     effective_technical_time,
 )
 from zucai.predict.goal_pricing.model import _visible
+from zucai.predict.goal_pricing.t263_halves import HalfHistory
 from zucai.predict.goal_pricing.t263_referees import RefereeHistory
 from zucai.predict.goal_pricing.t263_transfers import TransferHistory, TransfersMissing
 from zucai.stats_audit import iter_audit
@@ -763,6 +764,7 @@ class PlayerHistory:
         full_metrics=False,
         transfers=None,
         referees=RefereeHistory,
+        halves=HalfHistory,
     ):
         self._records = records
         self._fixtures = fixtures
@@ -777,6 +779,7 @@ class PlayerHistory:
         self._lineup_captures = lineup_captures
         self._read_transfers = transfers
         self._read_referees = referees
+        self._read_halves = halves
         self.full_metrics = full_metrics
         self.feature_names = FULL_PLAYER_FEATURES if full_metrics else PLAYER_FEATURES
         self._player_available = self._available_from(players_only=True)
@@ -799,6 +802,11 @@ class PlayerHistory:
         """Who refereed each match. Without the name files every referee is unknown."""
         return self._read_referees()
 
+    @cached_property
+    def halves(self):
+        """Each match half by half. Without the monthly files none has been measured."""
+        return self._read_halves()
+
     def _available_from(self, *, players_only):
         available = {}
         for (match, _), rows in self._records.items():
@@ -886,6 +894,7 @@ class PlayerHistory:
                     full_metrics=full_metrics,
                     transfers=partial(TransferHistory.read, path),
                     referees=partial(RefereeHistory.read, path),
+                    halves=partial(HalfHistory.read, path),
                 )
                 history.swapped_pages = tuple(sorted(turned))
                 return history
@@ -930,6 +939,7 @@ class PlayerHistory:
             full_metrics=self.full_metrics,
             transfers=lambda: self.transfers.truncated(at),
             referees=lambda: self.referees.truncated(at),
+            halves=lambda: self.halves.truncated(at),
         )
 
     def _members(self, target, cutoff):
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 34f120a..8418c02 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -582,6 +582,9 @@ def _actual_roster_future_use(predictions, targets, cutoff, *, full=False):
             seen = (_inputs(prediction).get("referee") or {}).get("captured_utc")
             if seen is not None and utc(seen) >= limit:
                 violations.add((target["match_id"], "referee", "captured_utc"))
+            for side, halves in (_inputs(prediction).get("halves") or {}).items():
+                if halves["latest_utc"] is not None and utc(halves["latest_utc"]) >= limit:
+                    violations.add((target["match_id"], side, "halves"))
     return len(violations)
 
 
diff --git a/src/zucai/predict/goal_pricing/t182_selection_audit.py b/src/zucai/predict/goal_pricing/t182_selection_audit.py
index b34b624..195117c 100644
--- a/src/zucai/predict/goal_pricing/t182_selection_audit.py
+++ b/src/zucai/predict/goal_pricing/t182_selection_audit.py
@@ -42,6 +42,7 @@ _MISSING_EVIDENCE = {
     "absent_minutes": "缺截点前已核对的赛前伤停名单，或最近十场里有上场时间的不到五场",
     "transfers": "转会名单里没有这两队，或最近十场里看得清首发的不到三场",
     "referee": "截点前、开球前的赛程页上没写裁判，或这个人以前没有数得出黄牌的比赛",
+    "halves": "两队最近二十场里，截点前没有一场有上下半场分开的数",
 }
 _EXTRA_LABELS = {
     "roster": "替补席和红牌停赛（只用来猜首发）",
@@ -51,6 +52,7 @@ _EXTRA_LABELS = {
     "absent_minutes": "缺的人平时踢多少分钟",
     "transfers": "谁转走了、谁转来了",
     "referee": "裁判平时黄牌多不多",
+    "halves": "机会多出在上半场还是下半场",
 }
 
 
@@ -227,6 +229,7 @@ def _availability(target, inputs, training, neutral_venues):
         "absent_minutes": any(values.get("absent_minutes") is not None for values in extras),
         "transfers": any(values.get("left_minutes") is not None for values in extras),
         "referee": bool((inputs.get("referee") or {}).get("matches")),
+        "halves": any(slot["matches"] for slot in (inputs.get("halves") or {}).values()),
         "absence_count": any(slot["known"] for slot in inputs["absence"].values()),
         "weighted_absence": weighted
         or any(
diff --git a/src/zucai/predict/goal_pricing/t245_restore.py b/src/zucai/predict/goal_pricing/t245_restore.py
index 639ceb4..295e6a4 100644
--- a/src/zucai/predict/goal_pricing/t245_restore.py
+++ b/src/zucai/predict/goal_pricing/t245_restore.py
@@ -19,8 +19,9 @@ import zstandard
 
 from zucai.artifact_github import restore_reserve
 from zucai.github_api import GitHubApi, GitHubRateLimited
-from zucai.predict.goal_pricing import t263_referees, t263_transfers
+from zucai.predict.goal_pricing import t263_halves, t263_referees, t263_transfers
 from zucai.stats_audit import audit_files
+from zucai.stats_halves import read_halves
 from zucai.stats_release import ReleaseStore, sha256
 
 LOG = logging.getLogger(__name__)
@@ -38,6 +39,7 @@ def sidecars(database):
             *(audit_files(ingest) or [ingest]),
             *t263_transfers.list_files(root),
             *t263_referees.list_files(root),
+            *t263_halves.list_files(root),
         )
     }
 
@@ -163,6 +165,8 @@ def _restore(archive, root, release):
     # Check every month before distributing the archive to the workers.
     if not sum(1 for _ in t263_referees.sightings(root)):
         raise ValueError("这份存档里没有裁判名字，大考不能跑")
+    if not any(row.outcome == "ok" for row in read_halves(root / t263_halves.FOLDER).values()):
+        raise ValueError("这份存档里没有上下半场的数，大考不能跑")
     restore_technical_database(
         source, root / "zucai.db", root / ROWS, release=release, transfers=False
     )
diff --git a/src/zucai/predict/goal_pricing/t263_halves.py b/src/zucai/predict/goal_pricing/t263_halves.py
new file mode 100644
index 0000000..0936599
--- /dev/null
+++ b/src/zucai/predict/goal_pricing/t263_halves.py
@@ -0,0 +1,179 @@
+"""T263-4. Whether a side creates its chances before the break or after it.
+
+The month's earned-goal regression prices each half as if it had lasted the whole match. The
+log ratio of the two prices is how far that attack leaned towards the first half. Most lean the
+other way, so the competition's mean of the year before is taken off. Before the break the score
+has steered the play less: equal full-match numbers may mean more for a side that earned them
+early. A side without measured halves reads zero, and so does one like the others.
+"""
+
+import hashlib
+import logging
+import re
+import sqlite3
+from contextlib import closing
+from copy import copy
+from pathlib import Path
+
+import numpy as np
+import pandas as pd
+
+from zucai.predict.base import utc
+from zucai.predict.goal_pricing.history import _dated
+from zucai.predict.goal_pricing.model import TEAM_BLANK_METRICS
+from zucai.predict.goal_pricing.same_level_form import competition_kind
+from zucai.predict.goal_pricing.t263_referees import above_average
+from zucai.sources.apif_stats import STAT_TYPES
+from zucai.stats_halves import read_halves
+
+# Set before the first trial, which may only use matches from before August 2025.
+PRIOR_MATCHES = 10
+FOLDER = Path("state/half_statistics")
+HALF_FILE = re.compile(r"state/half_statistics/[0-9]{4}-(?:0[1-9]|1[0-2])\.jsonl")
+_SIDES = ("home", "away")
+
+
+def list_files(root):
+    """The files a copy of this archive must carry. Older archives have none."""
+    return tuple(sorted((Path(root) / FOLDER).glob("*.jsonl")))
+
+
+def _as_matches(row):
+    """Both halves of one page as two rows of technical numbers, doubled where they count."""
+    halves = ({}, {})
+    for side, pair in zip(
+        _SIDES,
+        ((row.home_first, row.home_second), (row.away_first, row.away_second)),
+        strict=True,
+    ):
+        stats = ({}, {})
+        for (key, unit), first, second in zip(STAT_TYPES.values(), *pair, strict=True):
+            # The page leaves a card or an offside that never happened blank, like one it lacks.
+            if first is None or second is None or key in TEAM_BLANK_METRICS:
+                continue
+            for values, value in zip(stats, (first, second), strict=True):
+                values[key] = value if unit == "%" else 2 * value
+        if not stats[0]:
+            return None
+        tier = "xg" if "expected_goals" in stats[0] else "api"
+        for half, values in zip(halves, stats, strict=True):
+            half.update({"stat_tier": tier, f"{side}_stats": values, f"{side}_stat_tier": tier})
+    return halves
+
+
+class HalfHistory:
+    """Every measured match by its provider's number, with the moment its halves may be used."""
+
+    def __init__(self, pages=(), fixtures=None, files=()):
+        """pages: {fixture number: (clock, first half, second half)}. fixtures: {match: number}."""
+        self._pages, self._fixtures = dict(pages), fixtures or {}
+        digest = hashlib.sha256(b"".join(path.read_bytes() for path in files)).hexdigest()
+        self.receipt = dict(files=len(files), matches=len(self._pages), sha256=digest)
+
+    @classmethod
+    def for_day(cls, database):
+        """Only daily inference may continue if a verified file turns out to be unreadable."""
+        try:
+            return cls.read(database)
+        except (OSError, ValueError, OverflowError) as exc:
+            logging.getLogger(__name__).warning(
+                "上下半场的数没有还原，要用它的版本这一班都当没有：%s", exc
+            )
+            return cls()
+
+    @classmethod
+    def read(cls, database):
+        """The halves beside this database. An archive without them has measured none."""
+        path = Path(database).resolve(strict=True)
+        pages = {}
+        for number, row in read_halves(path.parent / FOLDER).items():
+            if row.outcome == "ok" and (halves := _as_matches(row)) is not None:
+                pages[str(number)] = (_dated(utc(row.kickoff), utc(row.captured)).value, *halves)
+        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
+            fixtures = dict(
+                db.execute(
+                    "SELECT DISTINCT match_id, provider_fixture_id FROM match_stats"
+                    " WHERE provider = 'apif'"
+                )
+            )
+        return cls(pages, fixtures, list_files(path.parent))
+
+    def truncated(self, cutoff):
+        """Independently remove what was not known yet, for replay cutoff audits."""
+        past, limit = copy(self), utc(cutoff).value
+        past._pages = {number: page for number, page in self._pages.items() if page[0] < limit}
+        return past
+
+    def page(self, members, limit):
+        """The one measured page of this match known before a moment."""
+        numbers = {self._fixtures[member] for member in members if member in self._fixtures}
+        page = self._pages.get(numbers.pop()) if len(numbers) == 1 else None
+        return page if page is not None and page[0] < limit else None
+
+
+class Halves:
+    """One fold's measured matches, and how far each side had leaned by any moment."""
+
+    def __init__(self, history, rows, cutoff, form, members):
+        self.cutoff, self.form = utc(cutoff), form
+        found = []
+        for index, row in enumerate(rows):
+            events = [row.get(f"{side}_events") or {} for side in _SIDES]
+            if any((event.get("red_fraction") or 0) > 0 for event in events):
+                continue  # Eleven against ten after the card says nothing about the break.
+            page = history.page(members(row, self.cutoff), self.cutoff.value)
+            if page is not None:
+                found.append((index, page))
+        self._leans, self._first = {}, None
+        if found:
+            earned = form.earned_at(self.cutoff)
+            first, second = (
+                np.log(earned.targets([page[half] for _, page in found], require_technical=True))
+                for half in (1, 2)
+            )
+            played = [rows[index] for index, _ in found]
+            leagues = np.array([row["league"] for row in played], dtype=object)
+            kickoffs = np.array([utc(row["kickoff_utc"]).value for row in played])
+            # A page never counts before its own result does.
+            known = [utc(row["available_utc"]).value for row in played]
+            clocks = np.maximum([page[0] for _, page in found], known)
+            usual = [above_average(leagues, kickoffs, lean, clocks) for lean in (first - second).T]
+            for row, clock, home, away in zip(played, clocks.tolist(), *usual, strict=True):
+                if np.isfinite(home) and np.isfinite(away):
+                    self._leans[row["match_id"]] = (clock, float(home), float(away))
+        if self._leans:
+            self._first = min(clock for clock, *_ in self._leans.values())
+        self.training = np.zeros((len(rows), 2, 2))
+        for index, row in enumerate(rows if self._leans else ()):
+            at = utc(row["kickoff_utc"]).value
+            if at > self._first:
+                self.training[index] = [self._side(row, side, at)[1:3] for side in _SIDES]
+
+    def _side(self, row, side, at):
+        """Measured matches among the last twenty at its level, both leans and the newest clock."""
+        team, kind = row[f"{side}_id"], competition_kind(row["league"])
+        kickoff = utc(row["kickoff_utc"]).value
+        league = row["league"]
+        if kind not in {"league", "national"}:
+            league = self.form._domestic_level(team, kickoff, at)
+        games = self.form._window(team, league, kind == "national", kickoff, at) if league else ()
+        count, own, other, latest = 0, 0.0, 0.0, None
+        for game in games:
+            clock, home, away = self._leans.get(game.match_id, (at, 0.0, 0.0))
+            if clock < at:
+                count += 1
+                mine, theirs = (home, away) if team == game.home else (away, home)
+                own, other = own + mine, other + theirs
+                latest = clock if latest is None else max(latest, clock)
+        shrink = count + PRIOR_MATCHES
+        return count, own / shrink, other / shrink, latest
+
+    def evidence(self, target):
+        """What a forecast of this match may use, for both sides."""
+        at = min(self.cutoff, utc(target["kickoff_utc"])).value
+        result = {}
+        for side in _SIDES:
+            count, own, other, latest = self._side(target, side, at)
+            latest = None if latest is None else pd.Timestamp(latest, tz="UTC").isoformat()
+            result[side] = dict(matches=count, attack=own, defense=other, latest_utc=latest)
+        return result
diff --git a/src/zucai/predict/goal_pricing/technical.py b/src/zucai/predict/goal_pricing/technical.py
index fe9f70c..eac8f8d 100644
--- a/src/zucai/predict/goal_pricing/technical.py
+++ b/src/zucai/predict/goal_pricing/technical.py
@@ -12,7 +12,7 @@ from dataclasses import dataclass
 from pathlib import Path
 from tempfile import TemporaryDirectory
 
-from zucai.predict.goal_pricing import t263_transfers
+from zucai.predict.goal_pricing import t263_halves, t263_transfers
 from zucai.referees import FILES as REFEREES
 from zucai.stats_archive import (
     INDEX_FILE,
@@ -255,6 +255,10 @@ def main(argv=None):
                 audit = stage / "state/audit" / source.relative_to(directory)
                 audit.parent.mkdir(parents=True, exist_ok=True)
                 shutil.copyfile(source, audit)
+        for source in t263_halves.list_files(args.manifest.parent.parent):
+            half = stage / t263_halves.FOLDER / source.name
+            half.parent.mkdir(parents=True, exist_ok=True)
+            shutil.copyfile(source, half)
         people = args.manifest.parent / Path(t263_transfers.MANIFEST).name
         if people.exists():
             (stage / "state").mkdir(exist_ok=True)
diff --git a/src/zucai/predict/goal_pricing/version_parameters.py b/src/zucai/predict/goal_pricing/version_parameters.py
index 4ff6a0a..c80aacf 100644
--- a/src/zucai/predict/goal_pricing/version_parameters.py
+++ b/src/zucai/predict/goal_pricing/version_parameters.py
@@ -18,7 +18,16 @@ DIRECTORY = Path(__file__).resolve().parents[4] / "data/model"
 VERSION = re.compile(r"t164-(?:pre|v[1-9][0-9]*)")
 OWNER_PERSONNEL_MODE = "expected"
 # Inputs added by T263, always written in this order.
-EXTRAS = ("roster", "on_pitch", "shape", "video", "absent_minutes", "transfers", "referee")
+EXTRAS = (
+    "roster",
+    "on_pitch",
+    "shape",
+    "video",
+    "absent_minutes",
+    "transfers",
+    "referee",
+    "halves",
+)
 TRIAL_FIELDS = {
     "variant",
     "shrinkage",
````

## 附二 参考改法：测试（审查窗口写的；7 个文件，加 495 减 16；656 行，SHA-256 `80ac55205ef925335eaa16dd9e3d23d49851ad1913eddd9cce39575caad84d57`，末尾留一个换行；和附一一起装，两份都装好的树是 `60c78dc9c4ec76317899caba1a5646f0241df8a0`）

````diff
diff --git a/tests/test_t164_daily.py b/tests/test_t164_daily.py
index 163e79b..e2aff80 100644
--- a/tests/test_t164_daily.py
+++ b/tests/test_t164_daily.py
@@ -75,7 +75,7 @@ def test_daily_full_version_uses_replay_inference_and_freezes_all_current_inputs
     if version != "t164-pre":
         fields.update(("absence", "coach", "neutral_venue"))
     if version == "t164-v4":
-        fields.add("referee")
+        fields.update(("referee", "halves"))
     assert row["status"] == "predicted" and row["t164_inputs"].keys() == fields
     assert row["model_version"] == version
     if guessed:
@@ -84,9 +84,9 @@ def test_daily_full_version_uses_replay_inference_and_freezes_all_current_inputs
         receipt = doc["expected_lineup_models"]
         if version == "t164-v4":
             assert receipt["transfers"] == {"sha256": shard["sha256"], "rows": shard["rows"]}
-            assert receipt["referees"]["files"] == 0
+            assert receipt["referees"]["files"] == receipt["halves"]["files"] == 0
         else:
-            assert not {"transfers", "referees"} & receipt.keys()
+            assert not {"transfers", "referees", "halves"} & receipt.keys()
         assert len(receipt["fields"]) == (26 if version == "t164-v4" else 20)
         assert len(receipt["months"][slot["month"]]["groups"]) == 4
     for values in next(
@@ -359,16 +359,21 @@ def test_bad_report_does_not_poison_next_batch_at_same_cutoff(daily_database, mo
     assert "problem_counts" in docs["next"]["hand_lists"]
 
 
-def test_unreadable_referees_leave_the_day_on_the_requested_version(
-    daily_database, tmp_path, caplog
+@pytest.mark.parametrize("extra", ["referee", "halves"])
+def test_an_unreadable_file_leaves_the_day_on_the_requested_version(
+    daily_database, tmp_path, caplog, extra
 ):
+    from test_t263_halves import NOTHING, write_halves
     from test_t263_strictness import UNKNOWN, write_referees
-    from zucai.referees import FILES
 
+    receipt, unknown, write, message = dict(
+        referee=("referees", UNKNOWN, write_referees, "裁判的名字没有还原"),
+        halves=("halves", NOTHING, write_halves, "上下半场的数没有还原"),
+    )[extra]
     version = "t164-v4"
     params = dict(selected_document(), model_version=version, metric_profile=FULL_METRIC_PROFILE)
     params["selected_configuration"].update(
-        personnel_mode="expected", use_absence_counts=False, extras=["referee"]
+        personnel_mode="expected", use_absence_counts=False, extras=[extra]
     )
     path = tmp_path / f"goal_pricing_{version}.json"
     write_version_parameters(path, params)
@@ -377,7 +382,7 @@ def test_unreadable_referees_leave_the_day_on_the_requested_version(
     shell = _shell(engine)
     engine.dispose()
 
-    def build():
+    def build(files=0):
         batches, docs = formal.build_formal_batches(
             daily_database,
             [shell],
@@ -391,14 +396,17 @@ def test_unreadable_referees_leave_the_day_on_the_requested_version(
         )
         batch, doc = batches[shell["batch_id"]], docs[shell["batch_id"]]
         assert batch["formal_model_version"] == version
-        assert doc["expected_lineup_models"]["referees"]["files"] == 0
+        assert doc["expected_lineup_models"][receipt]["files"] == files
         row = next(row for row in batch["predictions"] if row["match_id"] == KNOWN)
-        assert row["status"] == "predicted" and row["t164_inputs"]["referee"] == UNKNOWN
+        assert row["status"] == "predicted" and row["t164_inputs"][extra] == unknown
         return row["score_matrix"]
 
     missing = build()
-    [good] = write_referees(daily_database.parent)
-    (good.parent / FILES[0]).write_bytes(b"broken csv")
+    [path] = write(daily_database.parent)
+    good = path.read_bytes()
+    path.write_bytes(b"broken file")
     caplog.clear()
     assert build() == missing
-    assert caplog.text.count("裁判的名字没有还原") == 1
+    assert caplog.text.count(message) == 1
+    path.write_bytes(good)
+    assert build(files=1) == missing
diff --git a/tests/test_t245_replay_workflow.py b/tests/test_t245_replay_workflow.py
index 87e70e0..fa216e3 100644
--- a/tests/test_t245_replay_workflow.py
+++ b/tests/test_t245_replay_workflow.py
@@ -331,6 +331,7 @@ def test_two_cold_restores_and_one_transfer_share_the_same_proof(
     """Use both production restore steps with a local T38 Release, including a capture."""
     import test_t142_history as history
     from test_injuries_archive import LocalRelease, ingest, publish
+    from test_t263_halves import write_halves
     from test_t263_strictness import write_referees
     from zucai.cloud_feeds import export_feeds
     from zucai.db import get_engine, session_scope
@@ -348,6 +349,7 @@ def test_two_cold_restores_and_one_transfer_share_the_same_proof(
     publish(db, tmp_path / "assets", release)
     (db.parent / AUDIT_FILE).write_text(",".join(AUDIT_FIELDS) + "\n", encoding="utf-8")
     write_referees(db.parent)
+    write_halves(db.parent)
     archive = tmp_path / "archive"
     export_feeds(db, archive, date(2024, 9, 9), "offline")
 
diff --git a/tests/test_t263_absent_minutes.py b/tests/test_t263_absent_minutes.py
index 13f84be..2c6032f 100644
--- a/tests/test_t263_absent_minutes.py
+++ b/tests/test_t263_absent_minutes.py
@@ -19,6 +19,7 @@ from zucai.predict.goal_pricing.version_parameters import EXTRAS
 NOW = utc("2025-03-01T00:00:00Z")
 FOUR = "roster", "on_pitch", "shape", "video"
 FIVE = (*FOUR, "absent_minutes")
+PEOPLE = (*FIVE, "transfers")
 TAUGHT = {
     "absence_own_known",
     "absence_other_known",
@@ -36,6 +37,8 @@ TAUGHT = {
     "other_absent_minutes",
     "referee_goals",
     "referee_home",
+    "own_first_half",
+    "other_first_half",
 }
 
 
@@ -139,7 +142,7 @@ def listed_fold(monkeypatch):
 
 
 def test_only_more_or_fewer_than_the_usual_training_side_counts(listed_fold):
-    fold, trial, usual = listed_fold, _trial(EXTRAS[:-1]), 3.5 / 3
+    fold, trial, usual = listed_fold, _trial(PEOPLE), 3.5 / 3
     kept = _named(trial, fold._training_personnel(trial))
     expected_rows = [
         [1, usual - 2, 1, 0.5 - usual],
@@ -204,7 +207,7 @@ def _same(one, other):
     assert (one.intercept, one.reference) == (other.intercept, other.reference)
 
 
-@pytest.mark.parametrize("extras", [EXTRAS, EXTRAS[:-1], FOUR, ("shape",)])
+@pytest.mark.parametrize("extras", [EXTRAS, PEOPLE, FOUR, ("shape",)])
 def test_the_other_half_borrows_what_leagues_learn_about_who_plays(extras):
     trial, league = _trial(extras), np.arange(6000) % 2 == 0
     fields = sum(model._full_personnel_fields(trial), ())
diff --git a/tests/test_t263_halves.py b/tests/test_t263_halves.py
new file mode 100644
index 0000000..329c65a
--- /dev/null
+++ b/tests/test_t263_halves.py
@@ -0,0 +1,463 @@
+"""T263-4: chances before the break and after it. Made-up numbers only."""
+
+import json
+from datetime import timedelta
+from hashlib import sha256
+from types import SimpleNamespace
+
+import numpy as np
+import pytest
+
+from test_injuries_storage import injury_database as injury_database
+from test_t147_goal_pricing_daily import technical_case as technical_case
+from test_t263_on_pitch import _small_fold, _trial, _write
+from test_t263_strictness import write_referees
+from test_train_output_t16 import training_db as training_db
+from zucai import cloud_predict
+from zucai.predict.base import utc
+from zucai.predict.goal_pricing import health_report, t263_halves, technical
+from zucai.predict.goal_pricing import t164_model as model
+from zucai.predict.goal_pricing import t182_selection_audit as audit
+from zucai.predict.goal_pricing.same_level_form import FormHistory
+from zucai.predict.goal_pricing.t164_players import PlayerHistory
+from zucai.predict.goal_pricing.t164_replay import _actual_roster_future_use
+from zucai.predict.goal_pricing.t263_halves import (
+    FOLDER,
+    HalfHistory,
+    Halves,
+    _as_matches,
+    list_files,
+)
+from zucai.predict.goal_pricing.version_parameters import EXTRAS
+from zucai.sources.apif_stats import STAT_TYPES
+from zucai.stats_halves import HalfRow
+
+NOW = utc("2024-12-02T00:00:00Z")  # A Monday.
+DAY, HOUR = timedelta(days=1), timedelta(hours=1)
+BEFORE = EXTRAS[:-1]
+KEYS = [key for key, _ in STAT_TYPES.values()]
+NOTHING = {
+    side: dict(matches=0, attack=0.0, defense=0.0, latest_utc=None) for side in ("home", "away")
+}
+
+
+def _page(number, kickoff, home, away, *, captured=None, outcome="ok"):
+    """One stored line. home, away: what each side did before the break and after it."""
+    vectors = [[half.get(key) for key in KEYS] for side in (home, away) for half in side]
+    return HalfRow(
+        *(number, 39, 2024, 1, 2, kickoff.isoformat(), outcome, 1),
+        (captured or kickoff + 3 * HOUR).isoformat(),
+        *("a" * 64, "release/page.json"),
+        *(vectors if outcome == "ok" else [[]] * 4),
+        "",
+    )
+
+
+def _seen(matches, attack, defense, days):
+    """What one side reads when its newest counted match was so many days before NOW."""
+    newest = (NOW - days * DAY + 3 * HOUR).isoformat()
+    attack, defense = pytest.approx(attack), pytest.approx(defense)
+    return dict(matches=matches, attack=attack, defense=defense, latest_utc=newest)
+
+
+def _shots(first, second):
+    return dict(shots=first), dict(shots=second)
+
+
+def write_halves(root, *pages):
+    """Put monthly files beside a database."""
+    (root / FOLDER).mkdir(parents=True, exist_ok=True)
+    pages = pages or [_page(999, utc("2024-08-20T12:00Z"), _shots(5, 4), _shots(3, 6))]
+    for month in {page.month for page in pages}:
+        lines = [json.dumps(list(page)) for page in sorted(pages) if page.month == month]
+        (root / FOLDER / f"{month}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
+    return list_files(root)
+
+
+def _match(number, days, home=1, away=2, *, league="英超", red=0.0):
+    kickoff = NOW - days * DAY
+    return dict(
+        match_id=f"apif:{number}",
+        league=league,
+        kickoff_utc=kickoff,
+        available_utc=kickoff + 2 * HOUR,
+        home_id=home,
+        away_id=away,
+        home_goals=1,
+        away_goals=0,
+        home_events=dict(red_fraction=red),
+    )
+
+
+def _halves(rows, leans, *, cutoff=NOW, late=(), usual=False):
+    """Price ten doubled shots as one log goal. leans: {number: (home, away)} in shots.
+
+    usual: take the competition's mean off as in a forecast. Otherwise leave every lean alone.
+    """
+    kickoffs = {row["match_id"]: row["kickoff_utc"] for row in rows}
+    pages = {}
+    for number, sides in leans.items():
+        kickoff = kickoffs[f"apif:{number}"]
+        first, second = _as_matches(_page(number, kickoff, *(_shots(9 + x, 9) for x in sides)))
+        clock = kickoff + (9 * DAY if number in late else 3 * HOUR)
+        pages[number] = (clock.value, first, second)
+
+    def targets(rows, *, require_technical):
+        assert require_technical
+        return np.exp(
+            [[row[f"{side}_stats"]["shots"] / 10 for side in ("home", "away")] for row in rows]
+        )
+
+    form = FormHistory(rows)
+    form.earned_at = lambda at: SimpleNamespace(targets=targets)
+    history = HalfHistory(pages, {match: int(match[5:]) for match in kickoffs})
+    with pytest.MonkeyPatch.context() as patch:
+        if not usual:
+            patch.setattr(t263_halves, "above_average", lambda leagues, at, leans, known: leans)
+        return Halves(history, rows, cutoff, form, lambda row, at: (row["match_id"],))
+
+
+def _season(team=1, n=25, *, first=1, league="英超"):
+    """One match a week, always at home and each time against somebody else."""
+    return [
+        _match(first + i, 7 * (n - i), home=team, away=100 + first + i, league=league)
+        for i in range(n)
+    ]
+
+
+def test_each_half_is_priced_as_a_whole_match():
+    home = (
+        dict(shots=6, possession=60, expected_goals=0.4, corners=3, yellow_cards=1, saves=2),
+        dict(shots=5, possession=40, expected_goals=0.9, corners=None, yellow_cards=2, saves=0),
+    )
+    away = dict(shots=1, expected_goals=0.1), dict(shots=2)
+    first, second = _as_matches(_page(1, NOW, home, away))
+    # Counts double, percentages do not. What one half lacks cannot tell the halves apart,
+    # and a blank card may be none or may be missing.
+    assert first["home_stats"] == dict(shots=12, possession=60, expected_goals=0.8, saves=4)
+    assert second["home_stats"] == dict(shots=10, possession=40, expected_goals=1.8, saves=0)
+    assert (first["away_stats"], second["away_stats"]) == (dict(shots=2), dict(shots=4))
+    assert first["home_stat_tier"] == second["home_stat_tier"] == "xg"
+    assert first["away_stat_tier"] == second["away_stat_tier"] == "api"
+    assert _as_matches(_page(1, NOW, home, ({}, dict(shots=3)))) is None
+
+
+def test_leans_of_both_sides_shrink_towards_none():
+    rows = [_match(1, 30), _match(2, 20, home=3, away=1), _match(3, 10, home=1, away=4)]
+    halves = _halves(rows, {1: (4, -1), 2: (2, 5), 3: (0, 0)})
+    # One more shot before the break is two more in a whole match, a fifth of a log goal.
+    found = halves.evidence(_match(9, -1, home=1, away=3))
+    assert found["home"] == _seen(3, (4 + 5 + 0) / 5 / 13, (-1 + 2 + 0) / 5 / 13, 10)
+    assert found["away"] == _seen(1, 2 / 5 / 11, 5 / 5 / 11, 20)
+    # Each training match reads what was known before its own kickoff.
+    np.testing.assert_allclose(halves.training[0], 0)
+    np.testing.assert_allclose(halves.training[1], [[0, 0], [4 / 5 / 11, -1 / 5 / 11]])
+    np.testing.assert_allclose(halves.training[2], [[9 / 5 / 12, 1 / 5 / 12], [0, 0]])
+    assert halves.evidence(_match(9, -1, home=7, away=8)) == NOTHING
+
+
+def test_the_window_is_that_of_recent_form():
+    rows = [*_season(), _match(90, 3, home=1, away=2, league="英足总杯")]
+    halves = _halves(rows, {n: (n, 0) for n in (*range(1, 26), 90)})
+    expected = _seen(20, sum(range(6, 26)) / 5 / 30, 0, 7)
+    assert halves.evidence(_match(99, -1))["home"] == expected
+    # A cup match reads the same league matches, and the one in the cup never counts.
+    assert halves.evidence(_match(99, -1, league="英足总杯"))["home"] == expected
+    # Matches nobody asked about keep their places.
+    halves = _halves(rows, {n: (n, 0) for n in (1, 2, 24, 25)})
+    assert halves.evidence(_match(99, -1))["home"] == _seen(2, 49 / 5 / 12, 0, 7)
+
+
+def test_a_red_card_says_nothing_about_the_break():
+    rows = [_match(1, 20, red=0.4), _match(2, 10)]
+    halves = _halves(rows, {1: (9, 0), 2: (3, 0)})
+    assert halves.evidence(_match(9, -1))["home"]["matches"] == 1
+    assert halves.evidence(_match(9, -1))["home"]["attack"] == pytest.approx(3 / 5 / 11)
+
+
+def _others(n=40, *, days=300, league="英超"):
+    """Matches of other teams, one a day."""
+    return [_match(500 + i, days - i, 700 + 2 * i, 701 + 2 * i, league=league) for i in range(n)]
+
+
+@pytest.mark.parametrize(
+    "n,days,result,counts",
+    [(30, 300, 2, True), (29, 300, 2, False), (30, 390, 2, False), (30, 300, 298 * 24, False)],
+)
+def test_leans_are_taken_against_the_mean_of_the_year(n, days, result, counts):
+    rows = [*_others(n, days=days), _match(1, 10), _match(2, 5)]
+    # Even a page that came early waits for the result of its match.
+    rows[0]["available_utc"] = rows[0]["kickoff_utc"] + result * HOUR
+    leans = {500 + i: (-4, -3 + 2 * (i % 2)) for i in range(n)} | {1: (1, 0)}
+    found = _halves(rows, leans, usual=True).evidence(_match(9, -1))["home"]
+    # Each side has its own mean: hosts lean four shots to the second half, visitors two.
+    assert found == (_seen(1, 5 / 5 / 11, 2 / 5 / 11, 10) if counts else NOTHING["home"])
+    # The mean of one competition says nothing about another.
+    other = [*_others(n, days=days, league="西甲"), _match(1, 10), _match(2, 5)]
+    assert _halves(other, leans, usual=True).evidence(_match(9, -1)) == NOTHING
+
+
+def _plain_side(rows, leans, known, team, at):
+    """One side's numbers, counted match by match."""
+
+    def above(row):
+        kickoff, i = row["kickoff_utc"], row["match_id"]
+        usual = [
+            leans[other["match_id"]]
+            for other in rows
+            if known.get(other["match_id"], NOW) < kickoff
+            and other["league"] == row["league"]
+            and kickoff - 365 * DAY <= other["kickoff_utc"]
+        ]
+        if len(usual) < 30 or known.get(i, NOW) >= at:
+            return None
+        return [leans[i][k] - sum(lean[k] for lean in usual) / len(usual) for k in (0, 1)]
+
+    games = [r for r in rows if team in (r["home_id"], r["away_id"]) and r["available_utc"] < at]
+    found = [(team == row["home_id"], above(row)) for row in games[-20:]]
+    found = [pair if home else pair[::-1] for home, pair in found if pair is not None]
+    return [len(found), *(sum(pair[k] for pair in found) / 5 / (len(found) + 10) for k in (0, 1))]
+
+
+def test_numbers_match_a_plain_count():
+    rng = np.random.default_rng(5)
+    rows = [_match(n, 130 - n, *rng.choice(6, 2, replace=False) + 1) for n in range(1, 121)]
+    leans = {n: tuple(rng.integers(-6, 7, 2).tolist()) for n in range(1, 121) if n % 4}
+    late = {n for n in leans if n % 5 == 0}
+    halves = _halves(rows, leans, late=late, usual=True)
+    by_match = {f"apif:{n}": lean for n, lean in leans.items()}
+    known = {
+        row["match_id"]: row["kickoff_utc"] + (9 * DAY if n in late else 3 * HOUR)
+        for n, row in enumerate(rows, 1)
+        if n in leans
+    }
+    sides = ("home", "away")
+    for row, found in zip(rows, halves.training, strict=True):
+        at = row["kickoff_utc"]
+        plain = [_plain_side(rows, by_match, known, row[f"{side}_id"], at)[1:] for side in sides]
+        np.testing.assert_allclose(found, plain, atol=1e-12)
+    assert np.count_nonzero(halves.training) > 200
+    found = halves.evidence(_match(999, -1, 1, 2))
+    plain = [_plain_side(rows, by_match, known, team, NOW) for team in (1, 2)]
+    numbers = [[found[side][name] for name in ("matches", "attack", "defense")] for side in sides]
+    np.testing.assert_allclose(numbers, plain, atol=1e-12)
+    assert found["home"]["matches"] > 10
+
+
+def test_halves_wait_for_their_clock_even_in_training():
+    rows = [_match(1, 20), _match(2, 15), _match(3, 10), _match(4, 5)]
+    halves = _halves(rows, {1: (5, 0), 4: (7, 0)}, late={1, 4})
+    attack = halves.training[:, 0, 0]
+    np.testing.assert_allclose(attack, [0, 0, 1 / 11, 1 / 11])
+    assert halves.evidence(_match(9, -1))["home"]["matches"] == 1
+    # A target that kicks off before the cutoff reads no later than its kickoff.
+    assert halves.evidence(_match(9, 12))["home"]["matches"] == 0
+    assert halves.evidence(_match(9, 11))["home"]["matches"] == 0
+    assert halves.evidence(_match(9, 10.9))["home"]["matches"] == 1
+
+
+def test_the_past_answers_the_same_without_what_came_later():
+    rng = np.random.default_rng(4)
+    rows = [_match(n, 200 - 2 * n, *rng.choice(6, 2, replace=False) + 1) for n in range(1, 100)]
+    leans = {n: tuple(rng.integers(-4, 5, 2).tolist()) for n in range(1, 100) if n % 3}
+    late = {n for n in leans if n % 5 == 0}
+    whole = _halves(rows, leans, late=late)
+    cutoff = NOW - 60 * DAY
+    past = [row for row in rows if row["available_utc"] < cutoff]
+    known = {n: x for n, x in leans.items() if rows[n - 1] in past}
+    then = _halves(past, known, cutoff=cutoff, late=late)
+    np.testing.assert_array_equal(whole.training[: len(past)], then.training)
+    for home, away in ((1, 2), (3, 4), (5, 6)):
+        target = _match(999, 60, home, away)
+        assert whole.evidence(target) == then.evidence(target)
+    history = HalfHistory({n: ((NOW + n * DAY).value, {}, {}) for n in range(5)})
+    assert [*history.truncated(NOW + 3 * DAY)._pages] == [0, 1, 2] and len(history._pages) == 5
+
+
+def test_halves_are_read_beside_the_database_each_with_its_clock(injury_database, caplog):
+    root = injury_database.parent
+    counts = [dict(type=name, value=4) for name in STAT_TYPES if name == "Total Shots"]
+    teams = [dict(team=dict(id=team), statistics=counts) for team in (1, 3)]
+    _write(injury_database, "statistics", "103", teams, "2024-08-22T09:00:00Z")
+    kickoff = utc("2024-08-21T19:00Z")  # A Wednesday.
+    pages = [
+        _page(103, kickoff, _shots(5, 4), _shots(3, 6)),
+        _page(2, kickoff, _shots(1, 1), _shots(1, 1), captured=kickoff + 30 * DAY),
+        _page(3, kickoff, (), (), outcome="none"),
+    ]
+    assert not HalfHistory.read(injury_database)._pages
+    [path] = write_halves(root, *pages)
+    history = HalfHistory.read(injury_database)
+    assert history.receipt == dict(files=1, matches=2, sha256=sha256(path.read_bytes()).hexdigest())
+    early, late = (history._pages[number][0] for number in ("103", "2"))
+    assert early == (kickoff + 3 * HOUR).value
+    assert late == utc("2024-08-26T12:00Z").value
+    assert history.page(("fd:older", "fd:unknown"), early + 1)[1]["home_stats"] == dict(shots=10)
+    assert history.page(("fd:older",), early) is None and history.page((), early + 1) is None
+    players = PlayerHistory.read(injury_database, full_metrics=True)
+    assert [*players.halves._pages] == ["2", "103"]
+    assert [*players.truncated(utc("2024-08-23T00:00Z")).halves._pages] == ["103"]
+    # Two numbers of one match cannot both be right.
+    assert history.page(("fd:older",), early + 1) and not HalfHistory(
+        {1: (0, {}, {}), 2: (0, {}, {})}, {"a": 1, "b": 2}
+    ).page(("a", "b"), 1)
+    path.write_text("[1]\n", encoding="utf-8")
+    with pytest.raises(ValueError, match="列数"):
+        HalfHistory.read(injury_database)
+    assert not caplog.text and not HalfHistory.for_day(injury_database)._pages
+    assert caplog.text.count("上下半场的数没有还原") == 1
+
+
+def test_columns_take_the_attack_of_one_side_and_the_defense_of_the_other():
+    trial, sides = _trial(("roster", "halves")), dict(home={}, away={})
+    names = sum(model._full_personnel_fields(trial), ())
+    assert names[:2] == ("own_first_half", "other_first_half") == model._HALVES
+    assert names[2:] == sum(model._full_personnel_fields(_trial(("roster",))), ())
+    # Cups have too few matches to learn it from.
+    assert {-len(names), 1 - len(names)} <= {*model._league_taught(trial)}
+    fold = object.__new__(model.CandidateFold)
+    fold.full_profile, fold.disabled_features = True, set()
+    row, leans = dict(match_id="x", kickoff_utc=NOW), ((0.1, 0.2), (0.3, 0.4))
+    options = dict(use_absences=True, halves=leans)
+    found = fold._personnel_columns(trial, row, NOW, sides, **options)
+    assert [side[:2] for side in found] == [[0.1, 0.4], [0.3, 0.2]]
+    plain = fold._personnel_columns(_trial(("roster",)), row, NOW, sides, **options)
+    assert plain == [side[2:] for side in found]
+
+
+def test_only_a_version_that_reads_halves_is_moved_by_them(injury_database, monkeypatch):
+    context, target = _small_fold(injury_database)
+    fold, targets = context.fold, [target]
+    with monkeypatch.context() as guard:
+        guard.setattr(t263_halves, "read_halves", lambda *args: pytest.fail("not this version"))
+        before = fold.predict(_trial(BEFORE), targets)
+    unknown = fold.inputs(_trial(), targets)[0]
+    assert unknown["halves"] == NOTHING and not fold.halves.training.any()
+    training = np.linspace(-1, 1, 4 * len(fold.rows)).reshape(-1, 2, 2)
+    found = {side: _seen(5, 0.3, -0.2, 9) | dict(attack=0.3, defense=-0.2) for side in NOTHING}
+    fold.halves = SimpleNamespace(training=training, evidence=lambda row: found)
+    fold._fit.clear(), fold._personnel_arrays.clear(), fold._target_inputs.clear()
+    assert fold.predict(_trial(BEFORE), targets) == before
+    assert "halves" not in json.dumps(before, default=str)
+    known = fold.inputs(_trial(), targets)[0]
+    assert known.pop("halves") == found and unknown.pop("halves") == NOTHING
+    assert known == unknown == fold.inputs(_trial(BEFORE), targets)[0]
+    arrays = {extras: fold._training_personnel(_trial(extras)) for extras in (BEFORE, EXTRAS)}
+    # The referee's two columns come first, and both sides of a match follow each other.
+    np.testing.assert_array_equal(np.delete(arrays[EXTRAS], [2, 3], axis=1), arrays[BEFORE])
+    np.testing.assert_array_equal(arrays[EXTRAS][::2, 2:4], training[:, [0, 1], [0, 1]])
+    np.testing.assert_array_equal(arrays[EXTRAS][1::2, 2:4], training[:, [1, 0], [0, 1]])
+    read, columns = [], fold._personnel_columns
+    monkeypatch.setattr(
+        fold,
+        "_personnel_columns",
+        lambda *args, **options: read.append(options["halves"]) or columns(*args, **options),
+    )
+    fold._target_inputs.clear()
+    fold.predict(_trial(), targets)
+    assert read and all(leans == [(0.3, -0.2)] * 2 for leans in read)
+    assert context.personnel.receipts(EXTRAS)["halves"]["files"] == 0
+    assert "halves" not in context.personnel.receipts(BEFORE)
+
+
+def test_a_page_from_after_the_forecast_is_counted_as_a_violation():
+    target = _match(9, -1)
+    for newest, wrong in ((NOW - HOUR, 0), (NOW, 1), (NOW + DAY, 1), (None, 0)):
+        halves = NOTHING | dict(away=NOTHING["away"] | dict(latest_utc=newest and str(newest)))
+        prediction = dict(t164_inputs=dict(personnel={}, absence={}, halves=halves))
+        assert _actual_roster_future_use([[prediction]], [target], NOW, full=True) == wrong
+
+
+def test_the_exam_knows_which_matches_had_halves():
+    side = dict(windows={})
+    inputs = dict(personnel={}, absence={}, motivation={}, form=dict(home=side, away=side))
+    venues, training = SimpleNamespace(classify=lambda row: None), [set()] * 4
+    for halves, known in ((NOTHING, False), (NOTHING | dict(away=_seen(1, 0, 0, 9)), True)):
+        found = audit._availability(_match(9, -1), inputs | dict(halves=halves), training, venues)
+        assert found["halves"] is known
+    assert {*EXTRAS} <= {*audit._EXTRA_LABELS} & {*audit._MISSING_EVIDENCE}
+
+
+@pytest.mark.parametrize("broken", [None, "one file", "no files"])
+def test_a_day_takes_all_months_of_its_own_commit_or_none(broken, tmp_path, monkeypatch, caplog):
+    from zucai import publication_history
+    from zucai.stats_archive import ROWS_MANIFEST
+
+    months = {f"{FOLDER.as_posix()}/2024-{month}.jsonl": month.encode() for month in ("08", "09")}
+    kept = {ROWS_MANIFEST: b"pinned technical rows", f"{FOLDER.as_posix()}/packages.json": b"{}"}
+    kept |= months if broken != "no files" else {}
+    feed = json.dumps(dict(files={key: sha256(raw).hexdigest() for key, raw in kept.items()}))
+    commit = "a" * 40
+    frozen = {f"{commit}:{key}": raw for key, raw in kept.items()}
+    frozen[f"{commit}:feed_manifest.json"] = feed.encode()
+    if broken == "one file":
+        frozen[f"{commit}:{FOLDER.as_posix()}/2024-09.jsonl"] = b"something else"
+    run = {"feed_snapshot": {"commit": commit}}
+    run["feed_manifest_sha256"] = sha256(feed.encode()).hexdigest()
+    monkeypatch.setattr(
+        publication_history, "git_read", lambda root, command, *args: frozen.get(args[0])
+    )
+    manifest, digest = cloud_predict._goal_pricing_technical_source(
+        None, run, tmp_path, restore=True
+    )
+    assert sha256(manifest.read_bytes()).hexdigest() == digest
+    found = {(FOLDER / path.name).as_posix(): path.read_bytes() for path in list_files(tmp_path)}
+    assert found == ({} if broken else months)
+    assert caplog.text.count("上下半场的数没有还原") == int(bool(broken))
+
+
+def test_restore_command_takes_the_months_along(technical_case, tmp_path):
+    frozen, manifest, release, _ = technical_case
+    write_halves(manifest.parents[1])
+    out = tmp_path / "restored"
+    options = {"database": frozen, "manifest": manifest, "shard-cache": release.root, "out": out}
+    assert not technical.main([f"--{name}={value}" for name, value in options.items()])
+    assert [path.name for path in list_files(out)] == ["2024-08.jsonl"]
+
+
+def test_an_exam_records_the_months_it_read_and_needs_some(tmp_path, monkeypatch):
+    from zucai import cloud_feeds
+    from zucai.predict.goal_pricing import t245_restore
+
+    (tmp_path / "state/audit").mkdir(parents=True)
+    for name in (t245_restore.ROWS, "state/audit/injuries_ingest_audit.csv"):
+        (tmp_path / name).write_text(name, encoding="utf-8")
+    (tmp_path / "state/audit/stats_ingest_audit.csv").write_text("x", encoding="utf-8")
+    write_referees(tmp_path)
+    monkeypatch.setattr(cloud_feeds, "restore_feeds", lambda archive, source: None)
+    monkeypatch.setattr(technical, "restore_technical_database", lambda *a, **kw: pytest.fail())
+    # Nor will a month in which the provider had no halves to give.
+    unanswered = _page(999, utc("2024-08-20T12:00Z"), (), (), outcome="none")
+    for months in (lambda: None, lambda: write_halves(tmp_path, unanswered)):
+        months()
+        with pytest.raises(ValueError, match="没有上下半场的数"):
+            t245_restore._restore(None, tmp_path, None)
+    [path] = write_halves(tmp_path)
+    key = (FOLDER / path.name).as_posix()
+    found = t245_restore.sidecars(tmp_path / "zucai.db")
+    assert found[key] == sha256(path.read_bytes()).hexdigest()
+
+
+def test_health_check_counts_measured_matches_by_year(injury_database, tmp_path):
+    from test_t185_health_check import _past_players, _run, _seal
+
+    _past_players(injury_database)
+    _seal(injury_database)
+    counts = [dict(type=name, value=4) for name in STAT_TYPES if name == "Total Shots"]
+    teams = [dict(team=dict(id=team), statistics=counts) for team in (1, 3)]
+    _write(injury_database, "statistics", "103", teams, "2024-08-22T09:00:00Z")
+    found = _run(injury_database, tmp_path / "before")["added_inputs"]["halves"]
+    text = (tmp_path / "before/health.md").read_text(encoding="utf-8")
+    assert f"\n上下半场没数：{found['reason']}。\n" in text
+    write_halves(
+        injury_database.parent,
+        _page(103, utc("2024-08-21T19:00Z"), _shots(5, 4), _shots(3, 6)),
+    )
+    found = _run(injury_database, tmp_path / "after")["added_inputs"]["halves"]
+    assert found["years"]["2024"]["with_halves"] == 1
+    text = (tmp_path / "after/health.md").read_text(encoding="utf-8")
+    matches = found["years"]["2024"]["matches"]
+    assert (
+        f"| UTC 年 | 场数 | 有上下半场分开的数 |\n|---|---:|---:|\n| 2024 | {matches} | 1 |" in text
+    )
+    assert health_report._halves(None) == []  # A document from before this input.
diff --git a/tests/test_t263_on_pitch.py b/tests/test_t263_on_pitch.py
index 0387402..49dd099 100644
--- a/tests/test_t263_on_pitch.py
+++ b/tests/test_t263_on_pitch.py
@@ -491,6 +491,7 @@ def test_comparison_takes_each_input_out_alone():
         absent_minutes=(("roster", "shape", "absent_minutes"), ("roster", "shape")),
         transfers=(("roster", "shape", "transfers"), ("roster", "shape")),
         referee=(("roster", "shape", "referee"), ("roster", "shape")),
+        halves=(("roster", "shape", "halves"), ("roster", "shape")),
     )
     assert [item for item in EXTRAS if plan[item].enabled] == ["roster", "shape"]
 
diff --git a/tests/test_t263_strictness.py b/tests/test_t263_strictness.py
index d810679..94611bd 100644
--- a/tests/test_t263_strictness.py
+++ b/tests/test_t263_strictness.py
@@ -40,7 +40,7 @@ from zucai.referees import FILES, store_referees
 
 NOW = utc("2024-09-02T00:00:00Z")  # A Monday.
 DAY, HOUR = timedelta(days=1), timedelta(hours=1)
-BEFORE = EXTRAS[:-1]
+BEFORE = tuple(item for item in EXTRAS if item != "referee")
 UNKNOWN = dict(name=None, captured_utc=None, matches=0, strictness=0.0)
 OLIVER = "M. Oliver, England"
 
diff --git a/tests/test_t263_transfers.py b/tests/test_t263_transfers.py
index ac5f39c..c4367f7 100644
--- a/tests/test_t263_transfers.py
+++ b/tests/test_t263_transfers.py
@@ -570,6 +570,7 @@ def test_an_exam_records_the_list_it_read(tmp_path):
 
 
 def test_an_exam_stops_when_its_list_cannot_be_fetched(tmp_path, monkeypatch):
+    from test_t263_halves import write_halves
     from test_t263_strictness import write_referees
     from zucai import cloud_feeds
     from zucai.predict.goal_pricing import t245_restore
@@ -581,6 +582,7 @@ def test_an_exam_stops_when_its_list_cannot_be_fetched(tmp_path, monkeypatch):
     def feeds(archive, source):
         source.write_bytes(b"")
         write_referees(source.parent)
+        write_halves(source.parent)
         if archive == kept:
             (source.parent / MANIFEST).write_bytes((archive / MANIFEST).read_bytes())
 
````
