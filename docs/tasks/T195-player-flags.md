# T195 球员的「替补」「队长」标记：接口没填好时不当成 0

## 来源

- 所有者 2026-12-13（讨论窗口转达）说「全部修完再上线」。体检（T185）查出 14 件，第 5 件是「球员标记读错」，由本单修。
- 依据：`AGENTS.md`「问题一次找全、一次修好」和「体检的数跟着任务单走」。

## 怎么交

一个 PR，由 Codex 做。照 `AGENTS.md`「体检的数跟着任务单走」，交审时把下面「现状」里的数，改前、改后各贴一遍。

| 分支 | PR 标题 | 什么时候开工、合并 |
| --- | --- | --- |
| `codex/T195-player-flags` | `【AI交接】T195: 替补和队长标记没填好时不当成 0` | **现在可以开工**（照 `AGENTS.md`「不空等」）：本单的程序只改 `t164_players.py`；T189 范围第 9 条原说也可能改它（第 406–410、985 行），可 #422（T189）到头提交 `cc4e61d4` 为止没改这个文件（T184 已于 12-13 随 #416 合并）。合并照所有者 12-13 定的「一次合并一个」。本单只动新版本，每天的正式预测不变（怎么比见验收第 2 条） |

写单时查过三样（`AGENTS.md` 要求）：

- **会不会改到同一个文件**（对着程序里实际调用的地方查；行号照主干 `c69ab21c`（已含 #416）；体检命令的行号照 #417（`44340f41`）。12-14 对现在的主干 `612279cc` 核过：本单引用的程序文件 #423 一个都没改，体检命令的文件和 `44340f41` 逐字节相同，行号都不变；两份文档 #417、#423 都加过段落，文档的行号两个提交都写）：
  - 本单要动的文件：`src/zucai/predict/goal_pricing/t164_players.py` 和它的测试 `tests/test_t164_players.py`；文档里的两句（范围第 6 条）：
    - `docs/ARCHITECTURE.md` 第 2954 行（现在的主干 `612279cc` 上是第 2978 行）：「评分、门将挽救的进球、是否替补和是否队长沿用原口径，扑救和扑出点球仍只计门将。」
    - `docs/DATA_SOURCES.md` 第 1246 行（`612279cc` 上是第 1262 行）：「评分、门将挽救的进球、是否替补和是否队长按各自原口径读取。」

    两句说的都是新版本（`full-v1`）怎么读，本单改完就不对了，要跟着改。这两个标记的中文名在 `t178_coefficients.py` 第 63–64 行，意思不变，不用改。
  - 读球员这两个标记的地方都在 `PlayerHistory._match_appearances`（第 764 行）之后。它只在新版本（`full_metrics` 为真）时整理空值（第 766 行），旧版本原样返回。调用它的五处，三处只有新版本走、跟着改，两处只有旧版本走、不改：
    - 跟着改（新版本）：
      - `t164_players.py` 第 775 行 `blank_counts`（空值统计；第 770–771 行，不是新版本直接报错）；
      - 第 810 行 `_prepare_match`（新版本每场的球员合计，下面接着第 814–815 行用首发名单）。新版本的拟合（第 871 行）和每个球员的历史均值（第 1159 行，再经第 919 行 `_add_batch`）都经第 787 行 `_match_data` 从这里取；
      - `health_inputs.py` 第 310 行（体检命令数「读到的值」）。本单改在 `_match_appearances` 里，体检命令跟着读到改后的值，不用改体检的文件。
    - 不改（只有旧版本 `t164-pre` 走，`full_metrics` 为假）：
      - 第 875 行（`fit` 的旧版本分支）；
      - 第 1170 行（`_squads` 的旧版本分支，接着第 1173、1175 行调第 948 行的 `_add`，第 1176–1181 行用首发名单）。

      本单只在 `full_metrics` 为真时改，这两处读到的值一个都不变（`t164-pre` 不许变）。
  - 和开着的 PR、写好的单子比：
    - #416（T184）改过 `t164_players.py`，12-13 已合并，上面的行号已照合并后的主干；
    - #422（T189）到头提交 `cc4e61d4` 为止不碰 `t164_players.py`（T189 范围第 9 条原说可能改第 406–410、985 行）：本单不用等它，现在可以开工。#422 后面的提交要是也改了这个文件，后合并的那一个先把主干合进来，再交核对。#422 要是先合并，Claude 合并前核对时先用合并后的主干重跑改前那一遍：和本单的数相同就照本单对；不同就写明差在哪、为什么，改后的数按同样的差别对；
    - #417（T185，12-14 凌晨已合并）只加 `health_*.py`；#423（T190，12-14 凌晨已合并）不碰 `t164_players.py`；开着的 #418（T186）、#388（T170），写好的 T187、T188、T191、T192、T193、T194、T196、T197、T198、T199、T200 都不碰 `t164_players.py`；
    - 那两份文档别的单也改，改的是别的段：`docs/ARCHITECTURE.md`（#418、#388、#422、T187、T188、T192、T198、T199）、`docs/DATA_SOURCES.md`（#418、T187、T191-1、T192、T197-1、T198）。本单只改上面那两句，后合并的那一张先把主干合进来、两边都留下，再交审。
- **数法**：
  - 体检命令（T185，#417）有两行正好是这两个标记：「读到的值」里的 `player.substitute`、`player.captain`，按开球年份数**每个上场球员**（训练行里模型读到的），各给「有几个、几个是空的」。
    改前的数和改后的数，都是在 `09fdf250` 上跑同一条命令；改后那一遍是把本单的规矩先打在程序上再跑的。所以这两行的数和体检输出是同一种数法。12-14 Claude 用现在的主干 `612279cc` 在同一个乙库、同一批目标上重跑了改前那一遍：除了用时和内存，每一项都和 `09fdf250` 那一遍相同。
  - 体检命令不按「边」（一场比赛的一方）数。「现状」第 1 条那张按边数的表是 Claude 的断网脚本数的（附在文末），数的是库里每个有球员数据的边（每个球员取最新一版、上场 1–120 分钟，和模型读的规矩相同），不按截点挡；所以它和体检的数不是同一种数法，只用来说明毛病在哪里、有多大。
- **数据**：
  - 乙库：数据分支提交 `41f9868f9b3f451e28654355305b1a5ae72544dc` 还原的库，指纹 `f873ba01c889`，截点 2026-12-10T12:14:18Z；
  - 那一批：`forecasts/2026-12-11/48535204612-1`。
  - Codex 拿不到这一份，就用手上的副本，写明是哪一份。两样都没有（还原不了、手上也没有副本，像 12-13 的 #418「当前云执行机不可用」），就交离线测试和只读命令，PR 里写明，真数由 Claude 合并前核对时补上。和本单逐项对数，由 Claude 在合并前核对时用这一份做。

## 一条总规矩：只动新版本

- 每天的正式模型（`t142-v1`，带伤停的一套 `t148-v1`）**算出来的每一场都不许变**；初步版 `t164-pre`（旧口径，`LEGACY_METRIC_PROFILE`）同样不许变（输出文件里带程序版本和生成时间，比法见验收第 2 条）。
- 只改新版本（`FULL_METRIC_PROFILE`）读这两个标记的规矩。模型的算法、参数、别的球员指标一样不改。
- 不发请求，不重新抓数据：首发名单本来就在库里（和比分、球员数据同一次抓回来），本单只是改用它。

## 现状（数都是 Claude 在乙库上断网量的）

### 1. 接口的「替补」「队长」两个标记，最近几个月大量没填好

- 接口给每个上场球员两个标记：「是不是替补上场」「是不是队长」。没填好的时候，替补标记全是「不是替补」，队长一个都没标。
- 只看「上场 1–120 分钟」的球员（模型就读这些），按边数（脚本附在文末）：

  | 年份 | 有球员数据的边 | 标「不是替补」的超过 11 人 | 其中有首发名单（11 人） | 其中没有首发名单 | 一个队长都没标 |
  | --- | --- | --- | --- | --- | --- |
  | 2023 | 8,930 | 0 | 0 | 0 | 31 |
  | 2024 | 14,480 | 0 | 0 | 0 | 81 |
  | 2025 | 14,576 | 0 | 0 | 0 | 46 |
  | 2026 | 13,028 | 1,949 | 1,890 | 59 | 1,974 |

  - 一场比赛首发只有 11 人，「不是替补」超过 11 人就一定是标错了。1,949 边里有 1,887 边是一个替补都没标，62 边是标了一部分。
  - 2026 年按月：2–7 月每月 9–24 边；8 月 190 边（这个月有球员数据的边的 14%），9 月 154（14%），10 月 479（29%），11 月 780（61%），12 月 276（73%）。
  - 越近的比赛越多，正是模型最看重的那一段。
- **原因**：比赛刚踢完就去抓，接口这两个标记往往还没填好；隔几天再抓，一部分会补上，一部分一直不补。
  - 8–12 月的边按「最新一版是开球后多久抓的」分：6 小时内抓的 135 边里 107 边没填好；6–24 小时 293 边里 268 边；1–3 天 146 边里 117 边；3–14 天 325 边里 193 边；14 天以后 4,853 边里 1,121 边。
  - 抓过不止一版的边：第一版没填好、最新一版填好了的 390 边；两版都没填好的 344 边；第一版好、最新一版反而没填好的 15 边。
- **现在模型怎么读**：没填好的标记被当成 0 读进去。
  - 「这一边几个替补上场」：没填好的边算成 0 个（实际一般 3–5 个）；每个替补上场的球员都被当成首发。
  - 「这一边有没有队长」：没标的边算成 0 个队长；每个人的「当队长的比例」被拉低。
  - 这两个数进新版本的两处：一边的合计（拟合用，`_team_vector` 第 338–351 行）；每个球员的历史均值（`_add_batch` 第 919 行、`_scores` 第 969 行；预测时按首发名单把球员加起来）。第 948 行的 `_add` 只有旧版本走。
  - 首发是谁这件事不受影响：有首发名单时，模型本来就用首发名单（新版本第 815 行；旧版本第 1177–1181 行）。

### 2. 体检读到的值（乙库，`09fdf250`，改前）

- 两行都一个空的都没有：没填好的标记被当成 0 读进去，不是「不知道」。

  | 年份 | 上场球员人次（两行相同） | `player.substitute` 空的 | `player.captain` 空的 |
  | --- | --- | --- | --- |
  | 2023 | 133,716 | 0 | 0 |
  | 2024 | 217,260 | 0 | 0 |
  | 2025 | 219,718 | 0 | 0 |
  | 2026 | 183,464 | 0 | 0 |

## 范围

1. **替补标记**：在 `PlayerHistory._match_appearances` 里，只对新版本（`full_metrics` 为真）每一边（这样上面列的新版本三处跟着改，旧版本两处不变）：
   - 这一边上场 1–120 分钟的球员里，标「不是替补」的超过 11 人，就认定这一边的替补标记没填好；
   - 没填好、这一边有首发名单（`_lineup` 给出 11 人，读法和时间点和第 814 行相同）：在首发名单里的记「不是替补」（0），不在的记「替补上场」（1）；
   - 没填好、这一边没有首发名单：这一边每个人的替补标记都记「不知道」（空值，不是 0）；
   - 标「不是替补」正好 11 人或者不到 11 人的边，照旧，不改。
2. **队长标记**：对新版本每一边，上场的球员里一个队长都没标，这一边每个人的队长标记都记「不知道」（空值，不是 0）。标了队长的边照旧。
3. **「不知道」怎么算**：照现有的空值规矩，不另立：
   - 一边的合计：有一个人是「不知道」，这一边这一项就是空的（第 348–350 行本来就这样）；拟合时空的不参与（`_fit_ridge` 本来就这样）；
   - 球员的历史均值：「不知道」的那一场不算进这一项的分子和分母（新版本走的 `_add_batch` 第 925–927 行本来就这样）。
4. **`starter` 跟着改**：替补标记按首发名单改了的，`_Appearance.starter` 也照首发名单改；记「不知道」的，`starter` 记「否」。（有首发名单时首发本来就取名单，这一条只是让两处说法一致。）
5. **测试**（只用 `data/fixtures/` 的离线样本）：
   - 一边 14 人上场、全标「不是替补」、有 11 人首发名单：3 人记替补、11 人记首发；一边的替补合计是 3；
   - 同样的一边、没有首发名单：14 人的替补标记都是空的，这一边的替补合计是空的；
   - 一边 14 人、标对了（11 个「不是替补」、3 个「替补」）：一个值都不变；
   - 一边 11 人上场、全标「不是替补」（没换人）：一个值都不变；
   - 一边一个队长都没标：每人的队长标记是空的，这一边的队长合计是空的；标了一个队长的边不变；
   - 旧版本（`t164-pre`）读同一份样本，读到的每个值都不变；
   - 原有测试全过；`pytest -q`、`ruff check src tests` 全绿。
6. **文档**：「写单时查过三样」列的那两句，改成新版本照本单的规矩读、旧版本照旧。例如 `docs/ARCHITECTURE.md` 那句改成：
   「评分、门将挽救的进球沿用原口径，扑救和扑出点球仍只计门将。是否替补上场：一边上场 1–120 分钟的球员里标『不是替补』的超过 11 人，视为没填好，有 11 人首发名单就按名单定，没有名单这一边记缺失。是否队长：一边一个都没标，这一边记缺失。`legacy`（含 `t164-pre`）仍按原口径读。」
   `docs/DATA_SOURCES.md` 那句照同样的意思改，写明这是接口没填好，库里存的原值不改。两份文档别的段落不动。

## 不做

- 不重新抓、不补抓这两个标记，不加请求：首发名单已经在库里，够用。接口过几天会不会补上，不归本单。
- 不从别处推队长：接口的首发名单不带队长，推不出来，就记「不知道」。
- 标「不是替补」正好 11 人、或者不到 11 人的边不改（2023–2026 年不到 11 人的边分别是 43、24、51、12 边，可能是首发球员的数据缺了一行，不能说明标记错了）。
- 不改首发名单的读法、不改「首发是谁」的取法（有名单用名单）。
- 不改模型的算法和参数、不改别的球员指标、不改旧版本和正式模型。
- 不改体检命令的文件（它跟着读到改后的值）；文档只改范围第 6 条那两句。

## 验收标准

1. **测试（Codex，只用 `data/fixtures/` 的离线样本）**：范围第 5 条全部；`pytest -q`、`ruff check src tests` 全绿；范围第 6 条的两句文档改了，别的段落没动。
2. **合并前核对（Claude，乙库，断网，体检命令）**：

   该变的：
   - 体检「读到的值」两行（`player.substitute`、`player.captain`），逐年和下表「改后」相同：

   | 年份 | 上场球员人次（两行相同，改前改后都不变） | `player.substitute` 空的：改前 → 改后 | `player.captain` 空的：改前 → 改后 |
   | --- | --- | --- | --- |
   | 2023 | 133,716 | 0 → 0 | 0 → 454 |
   | 2024 | 217,260 | 0 → 0 | 0 → 1,122 |
   | 2025 | 219,718 | 0 → 0 | 0 → 580 |
   | 2026 | 183,464 | 0 → 398 | 0 → 23,645 |

   体检输出里除了这 8 个数（和跟着变的「空的比例」），别的一个都不变（Claude 把改前、改后两份体检输出逐项比过，只有这几处不同）。

   - 按边数（体检命令不按边数，用 Claude 的断网脚本：在体检命令跑同一份训练行时，数 `_match_appearances` 给出的每一边，同一边只算一次），逐年和下表「改后」相同：

   | 年份 | 模型读到的边 | 替补按首发名单改：改前 → 改后 | 替补记「不知道」（没有首发名单）：改前 → 改后 | 队长记「不知道」：改前 → 改后 |
   | --- | --- | --- | --- | --- |
   | 2023 | 8,730 | 0 → 0 | 0 → 0 | 0 → 31 |
   | 2024 | 14,132 | 0 → 0 | 0 → 0 | 0 → 77 |
   | 2025 | 14,236 | 0 → 0 | 0 → 0 | 0 → 40 |
   | 2026 | 11,852 | 0 → 1,493 | 0 → 28 | 0 → 1,531 |

   这张表和「现状」第 1 条的表数法不同：「现状」数的是库里所有带球员数据的边（2026 年 13,028 边，标错的 1,949 边，其中有首发名单 1,890、没有 59；没标队长 1,974）；
   这张表只数模型训练时真正读到的边（截点以前、进了训练行的比赛，同一边只算一次），所以小一些。合并前核对和合并后验收都用这张表的数法。

   不许变的：
   - 体检其他各行逐项相同：训练行数、训练边数、各项输入的「读得到／读不到」、别的球员指标、阵容、伤停、技术数据、身份、红线检查；
   - 库逐字节不变；
   - 每天的正式预测：同一个库、同一批、同一个运行号，改前、改后各跑一遍正式预测程序（断网），批次文件里除了 `code_sha`（程序版本）、`generated_utc`（生成时间）和用时字段，每一场逐字段相同；参数哈希不变；
   - 初步版 `t164-pre`：同一个库、同一批、同一个运行号，改前、改后各跑一遍，输出里除了 `code_sha`、`generated_utc` 和用时字段，逐字段相同。

   新版本的输出会变（这是本单要的）：在同一批上跑一遍新版本每天的程序，PR 里贴逐场变化最大的 10 场；Claude 核对时用同一份数据、PR 的程序重跑，这 10 场逐场相差不超过 1e-6（概率和预期进球）。
   不用 1e-9 的原因：两台机器上算，最后一位可能不同；新版本的拟合是迭代求解、到一定精度就停（`model.py` 球队攻防 `gtol` 1e-8、比分分布 `xtol` 1e-7），末位的差别会被带大。
   #422（T189）核对时量到：程序只改了一处算法、模型的输入只差第 16 位（最多 8.9e-16），新版本的预测最多差 1.1e-7（预期进球）、2e-8（概率）。1e-6 比这大 10 倍，又远小于日报显示的位数。超过 1e-6 的逐场列出，Claude 在核对机器上用主干和 PR 各跑一遍查原因。
3. **合并后验收（Claude，用正式运行）**：合并后第一班正式运行：
   - 整班成功，每场有预测，正式模型和版本、参数哈希不变；
   - 用这一班的库跑体检命令，两行的「空的」逐年和第 2 条表里的「改后」比，列出每一处变化，逐条说明原因（新抓的比赛会添上空的；重新抓到的球员页补上了标记，空的会变少；进训练的比赛跟着新的截点变）；说不出原因的算没过；
   - 用这一班的库跑一遍第 2 条的按边脚本：「标『不是替补』超过 11 人、替补合计还是 0」的边，一边都没有。

## 和别的单子的关系

- 现在可以开工：#422（T189）到 `cc4e61d4` 为止不碰 `t164_players.py`（T184 已随 #416 合并）；#422 后面的提交要是也改了这个文件，后合并的那一个先把主干合进来，再交核对。
- 新模型最后一次回放（T164-4）要等本单合并后再跑。
- 和 T192、T193、T194、T196 不改同一个程序文件，开工后可以同时做；T192 也改那两份文档，改的是别的段（见「写单时查过三样」）。

## 附：Claude 数「按边」那张表用的断网改法和计数

下面是 Claude 断网核对用的改法模拟和按边计数（打在体检命令外面，不改程序文件）。合并前核对：主干打上这段改法、Codex 的分支不打，各跑一遍，把 `_match_appearances` 给出的每一边（每人的「替补」「队长」两个值和 `starter`）逐边逐人比，应当全部相同；按边的个数用主干那一遍数，和上表「改后」相同。

```python
SUB, CAP = tp._INDICATOR_COLUMNS          # tp = zucai.predict.goal_pricing.t164_players
original_match_appearances = tp.PlayerHistory._match_appearances
seen_sides = {}                            # 年份 -> 种类 -> 边的集合；同一边只算一次

def _note(kind, year, key):
    seen_sides.setdefault(year, {}).setdefault(kind, set()).add(key)

def _fixed_side(history, members, side, cutoff, squad, year):
    if not history.full_metrics or not squad:
        return squad
    key = (repr(members), side)
    _note("sides", year, key)
    if sum(1 for p in squad if p.starter) > 11:          # 标「不是替补」超过 11 人
        lineup = history._lineup(members, side, cutoff)
        starters = set(lineup.players) if lineup else None
        _note("sub_from_lineup" if lineup else "sub_unknown", year, key)
    else:
        starters = False
    no_captain = not any(p.per90[CAP] == 1 for p in squad)
    if no_captain:
        _note("captain_unknown", year, key)
    if starters is False and not no_captain:
        return squad
    fixed = []
    for p in squad:
        values = array("d", p.per90)
        starter = p.starter
        if starters is None:                               # 没有首发名单：不知道
            values[SUB] = float("nan")
            starter = False
        elif starters is not False:                        # 按首发名单
            starter = p.player in starters
            values[SUB] = 0.0 if starter else 1.0
        if no_captain:
            values[CAP] = float("nan")
        fixed.append(replace(p, per90=values, starter=starter))
    return tuple(fixed)

def _match_appearances(self, members, kickoff, cutoff, *, counts=None):
    sides = original_match_appearances(self, members, kickoff, cutoff, counts=counts)
    year = str(kickoff)[:4]
    return tuple(_fixed_side(self, members, side, cutoff, squad, year)
                 for side, squad in zip(tp.SIDES, sides, strict=True))

tp.PlayerHistory._match_appearances = _match_appearances
# 然后照常跑体检命令（断网、库只读）；结束时按年份写出每种边的个数。
```

合并后验收用同一段计数（去掉改法那几行，只数 `_match_appearances` 给出的边）：「标『不是替补』超过 11 人」的边应当一边都没有。

「现状」第 1 条那张表（库里所有带球员数据的边）用的脚本：

```python
"""subflag5.py <db>: sides with player stats (players who played 0<min<=120, latest version per player), by kickoff year
and, for 2026, by month: flags provably wrong (more than 11 flagged not-substitute), of which with/without an 11-man
starting lineup in storage, and sides with no captain flagged. Offline, read-only."""
import sqlite3, sys, json, collections
con = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
kick = dict(con.execute("select match_id, kickoff_utc from matches where kickoff_utc >= '2023-01-01'"))
start = collections.defaultdict(set)
for fx, side, pid in con.execute("""select provider_fixture_id, side, player_id from (
  select provider_fixture_id, side, role, player_id, row_number() over (partition by provider_fixture_id, side, role, player_id order by version desc, captured_utc desc) rn
  from match_lineups where endpoint='lineups' and role='start') where rn=1"""):
    start[(fx, side)].add(pid)
q = """select provider_fixture_id, side, value, match_id from (
  select provider_fixture_id, side, player_id, value, match_id,
         row_number() over (partition by provider_fixture_id, side, player_id order by version desc, captured_utc desc) rn
  from match_lineups where endpoint='players' and role='player_stats') where rn=1"""
sides = collections.defaultdict(lambda: [0, 0, 0, None])
for fx, side, value, mid in con.execute(q):
    if mid not in kick:
        continue
    try:
        g = json.loads(value)["statistics"][0].get("games") or {}
    except Exception:
        continue
    if not (0 < (g.get("minutes") or 0) <= 120):
        continue
    s = sides[(fx, side)]
    s[0] += 1; s[1] += g.get("substitute") is False; s[2] += g.get("captain") is True; s[3] = kick[mid][:7]
res = collections.defaultdict(collections.Counter)
for key, (n, nf, caps, ym) in sides.items():
    for k in (ym[:4], ym if ym.startswith("2026") else None):
        if k is None:
            continue
        c = res[k]; c["sides"] += 1
        if nf > 11:
            c["wrong"] += 1
            c["wrong_with_xi" if len(start.get(key, ())) == 11 else "wrong_no_xi"] += 1
        if caps == 0:
            c["no_captain"] += 1
for k in sorted(res):
    print(k, dict(res[k]))
```
