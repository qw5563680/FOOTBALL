# T192 比赛「第几轮」采回来就存进库，旧比赛从存档原件补上（「离下一场几天」读得到）

## 来源

- 所有者 2026-12-13（讨论窗口转达）：「全部修完再上线」。这是体检（T185）查出的 14 件里的第 3 件「积分形势、离下一场几天大多读不到」的前一半；后一半（赛季认对、积分表补齐）是 T193，分段和分区联赛是 T196。
- `AGENTS.md`「问题一次找全、一次修好」「体检的数跟着任务单走」。

## 怎么交

一个 PR，由 Codex 做。照 `AGENTS.md`「体检的数跟着任务单走」：交审时把下面「现状」里的数改前、改后各贴一遍（体检命令 T185 合并前，照本单「数法」数）。

| 分支 | PR 标题 | 什么时候开工、合并 |
| --- | --- | --- |
| `codex/T192-round-labels` | `【AI交接】T192: 比赛轮次存进库，旧比赛从存档原件补上` | **等 #418（T186）和 T200 合并后开工**：T186 和本单都改 `src/zucai/sources/apif_ingest.py` 和 `src/zucai/cloud_feeds.py`，T200 和本单都改 `src/zucai/sources/fdorg_ingest.py`（见下面第一条）。本单的数是在主干 `c69ab21c`（已含 #416）加 #417 上量的（见「数法」），交审贴数时这两张也应已合并；没合并就照实写用的是哪一版。合并照所有者 12-13 定的「一次合并一个」，本单动每天那条路（采集、入库、存档），合并后先跑一班确认，再合并下一个 |

写单时查过的三样（`AGENTS.md`）：

- **会不会改到同一个文件**（对着程序里实际调用的地方查的，主干 `c69ab21c`）：
  - 本单要动的程序文件：
    - 采回来：`src/zucai/sources/api_common.py`（`ApiGame`）、`src/zucai/sources/api_football.py`（`parse`）、`src/zucai/sources/football_data_org.py`（`_game`）。
    - 存进库：`src/zucai/models.py`（新表）、`src/zucai/sources/apif_ingest.py`（`import_apif_games`）、`src/zucai/sources/fdorg_ingest.py`（`import_fdorg_games`）。
    - 跟数据分支走：`src/zucai/cloud_feeds.py`（`TABLES`、`restore_feeds`、导出）。
    - 补旧的：新文件（建议 `src/zucai/round_labels.py`）和命令行入口（`cloud_feeds.py` 或 `cli.py`）。
    - 模型读到：`src/zucai/predict/goal_pricing/known_schedule.py`（`read_schedule_rounds`）。
    - 文档：`docs/ARCHITECTURE.md`（数据模型）、`docs/DATA_SOURCES.md`（两个接口的轮次字段）、`README.md`（新命令一行）。
  - 各处调用：
    - `ApiGame(` 只在 `api_football.py` 第 511 行和 `football_data_org.py` 第 464 行建；新字段加在最后、默认空，别处不用改。
    - `import_apif_games` 在 `sources/apif_command.py` 第 173 行、`identity_gate_evidence.py` 第 426、548 行、`identity_gate_evidence_gen.py` 第 161 行调用；`import_fdorg_games` 在 `sources/fdorg_command.py` 第 327 行调用。
    - `read_schedule_rounds` 在 `t164_daily.py` 第 142 行（每天）、`t164_replay.py` 第 1046 行（回放）、`t157_replay.py` 第 626 行调用；#417（T185）的体检命令 `health_check.py` 第 273 行也调用。四处都只用它的返回值（比赛编号 → 轮次文字），本单不改返回的样子。
  - 和开着的 PR 比：
    - #418（T186）改 `apif_ingest.py` 第 586 行（`_persist` 里 `apply_result` 多传一个参数）和 `cloud_feeds.py` 第 1690 行，所以本单等它合并后开工。
    - #416（T184）12-13 已合并：它改的是 `predict/goal_pricing/` 下 `history.py`、`model.py`、`t164_*` 等，没动 `known_schedule.py`；上面的行号已照合并后的主干。
    - #417（T185）只加 `health_*.py`，本单不改它们，它数出来的数会变（这正是本单要的）。
    - T189（任务单已随 #420 合并，代码还没开工）只动 `predict/goal_pricing/` 的回放认名单和技术数据折算、`features/injuries.py`；T190 只动竞彩、14 场那一块。都不撞。
    - T193（赛季、积分表）不改本单的任何文件，可以同时做。
    - T200（fdorg 防重复那道关，任务单随 #421 提交，代码还没开工）改 `fdorg_ingest.py` 的 `_link_target()`；本单改同一个文件的 `import_fdorg_games`，所以本单等它合并后开工。
  - T194（只补采的赛事，当季比分每天刷新）、T197（补没采的国内联赛）都不改 `apif_ingest.py`，只调用它入库，不撞。
- **数法**：
  - 「下一场」「积分形势」用体检命令（T185）的两行：训练行每一边，`next_match` 不为空、`standings` 不为空；按开球年份，2023 年起。
  - Claude 写单时，在主干 `c69ab21c`（已含 #416）加 #417 上跑（程序用本地合起来的 `09fdf250`，没有推；它的 `src`、`tests`、`data`、`scripts` 和 `c69ab21c` 加 #417（`44340f41`）逐字节相同）同一条体检命令（断网、库只读）。「改后」也是这条命令，只是把存档原件里的轮次加进 `read_schedule_rounds` 的返回值再跑（补丁附在本单最后）。所以这些数和体检输出是同一种数法。
  - 「杯赛进程」（`CupResultHistory.context` 的 `europe`、`domestic_cup` 不为空）体检命令不数，本单另数：同一版程序、同一个截点、同一批训练比赛，逐边调用（脚本附在本单最后）。
- **数据**：
  - 「乙库」：数据分支（`data/football-feeds`）提交 `41f9868f9b3f451e28654355305b1a5ae72544dc` 还原出的库，体检输出里库的指纹 `f873ba01c889`，截点 2026-12-10T12:14:18Z。
  - 存档原件：同一提交的 `state/catalogue/*/backfill/api-football/*/fixtures_*.json`，1,470 个。
  - Codex 还原不了这一份就用手上的副本，PR 里写明是哪一份（数据提交号、库指纹），贴改前、改后的变化。和本单逐项对数，由 Claude 在合并前核对时用同一份数据做。

## 几条总规矩

- **模型不动**：模型的输入怎么算、怎么用、参数，一样都不改。本单只让「离下一场几天」「杯赛进程」本来就该读到的场次读得到。赔率和任何市场信息照旧不进模型。
- **不用截点之后的数据**：轮次是赛程表上开赛前就公布的。本单不让任何比分、结果提前被看到。
- **只存不猜**：接口给什么就存什么原文。认不出的写法照样存，读的时候当「不知道」，不当成常规轮。
- **不多发请求**：补旧的只读数据分支里已经存着的原件，0 请求；每天采集的请求一个不加。

## 现状（主干 `c69ab21c`；数都是 Claude 在乙库上断网量的）

### 1. 轮次在入库那一步丢了

- API-Football 每场比赛都带 `league.round`，比如 `Regular Season - 12`、`Quarter-finals`、`Promotion Play-offs - Final`。
  `ApiGame`（`api_common.py` 第 25–38 行）没有这一栏，`parse`（`api_football.py` 第 510–525 行）建 `ApiGame` 时也没带。
- football-data.org 的 `stage`（比如 `REGULAR_SEASON`、`LAST_16`）和 `matchday`（第几轮）在 `_game`（`football_data_org.py` 第 451–477 行）里也丢了。
- 模型读轮次只有一个来源：`read_schedule_rounds`（`known_schedule.py` 第 96–110 行）从 `apif_fixture_index` 的证据里取。
  那张表只收「技术数据对上了的比赛」，乙库 14,005 行（fd 12,344、竞彩 776、fdorg 649、接口 236）。
  **库里 119,363 场接口比赛，只有 236 场读得到轮次。**

### 2. 存档原件里有，0 请求就能补

- 数据分支里存着接口补采的原件：乙库同一提交 1,470 个，全部读得开，带轮次的比赛 127,361 场。同一场在两份原件里写法不一样的：0 场。
- 库里 119,363 场接口比赛，**118,551 场能从这里补上轮次**；812 场原件里没有（多半是欧国联：2023 年以后 322 场）。按开球年份：

  | 年份 | 库里接口比赛 | 原件里有轮次 | 原件里没有 |
  | --- | --- | --- | --- |
  | 2023 | 8,998 | 8,994 | 4 |
  | 2024 | 8,848 | 8,690 | 158 |
  | 2025 | 9,288 | 9,260 | 28 |
  | 2026 | 9,176 | 9,052 | 124 |
  | 2027（已排的赛程） | 1,871 | 1,847 | 24 |
  | 2022 年及以前 | 81,182 | 80,708 | 474 |
- football-data.org 的原件数据分支里没存（Actions 附件只留 90 天），它的旧比赛补不上。
  以后每天采到的比赛，存进库时就把轮次存上；未来的比赛每天都会重采，所以合并后第一班起，未来几天的 football-data.org 比赛就有轮次。

### 3. 读不到轮次的后果（体检两行，乙库）

「下一场」只认能证明是联赛常规轮（或杯赛中间没别的同项比赛）的比赛。没有轮次的联赛比赛证明不了，所以：

| 年份 | 训练边 | 读到「下一场」：改前 | 补上轮次后（本单） | 「杯赛进程·欧战」改前 → 后 | 「杯赛进程·国内杯」改前 → 后 |
| --- | --- | --- | --- | --- | --- |
| 2023 | 28,824 | 6,343 | 13,239 | 2,527 → 2,735 | 9,240 → 13,225 |
| 2024 | 28,212 | 6,128 | 12,469 | 3,067 → 3,210 | 8,951 → 12,741 |
| 2025 | 29,228 | 6,177 | 12,748 | 3,328 → 3,504 | 9,411 → 13,567 |
| 2026 | 25,574 | 5,895 | 11,899 | 3,227 → 3,385 | 6,522 → 9,271 |

- 「下一场」改前、改后都是体检命令的输出（改后用附在最后的补丁）。训练比赛 138,079 场，是 #416 合并以后的数（#416 改了训练场次；合并前的主干 `fc1b535c` 是 138,099）。
- 「积分形势」本单不变（0／1,540／3,376／3,106），它要等 T193 把赛季认对、积分表补齐。
- 变化最大的联赛（2023 年起四年合计，读到「下一场」的边，改前 → 补上轮次后）：
  英甲 779 → 3,848，日乙 192 → 2,299，荷乙 13 → 2,276，德丙 35 → 2,245，沙职 5 → 1,725，葡甲 101 → 1,679，韩职K2 96 → 1,611，德乙 90 → 1,530，挪甲 263 → 1,510，中超 46 → 1,471，瑞典超甲 70 → 1,458，俄超 0 → 1,325，韩职 211 → 1,311，澳超 29 → 913。
  英冠、法乙、巴甲、瑞超、挪超、日职、美职几乎不变：它们的比赛大多来自 football-data.co.uk，那里本来就没有轮次，要靠 T193 的积分表（「常规轮没踢满前，没写轮次的比赛当常规轮」）。
- 12-10 那一批 36 个目标边（欧罗巴、欧协联、澳超的比赛），改前 13 个读到「下一场」；补上存档原件的轮次后 16 个，多出的是澳超的阿德莱德、珀斯、墨尔本城（下一场是接口的澳超比赛）。剩下 20 个逐边查过：
  - 4 个（本菲卡、霍芬海姆、勒沃库森、弗赖堡）的下一场是 football-data.org 的葡超、德甲比赛，轮次在入库时丢了；德甲在积分表里写的是「可能有附加赛」（`regular_only` 为 false），没轮次就不认。本单合并后，每天重采的 football-data.org 比赛会带上轮次，这 4 个要等合并后的正式运行才看得到（见验收第 3 条）。
  - 14 个的国内联赛还没采（亚拉腊、克里特、索菲亚列夫斯基、萨迪纳摩、萨尔茨堡、布斯巴达、比亚韦、安德莱、格风暴、帕纳辛纳、圣吉联合、贝西克塔、比尔森、圣图尔登），8 天内库里没有它们的比赛，归 T197；其中帕纳辛纳、圣图尔登还没有接口身份（队名待所有者批）。
  - 1 个（托林斯）的国内联赛葡甲采了，12-14 有一场葡甲比赛，但记在同一个接口编号（4799）的另一个身份下。T186 把同一编号的身份并成一个以后读得到；葡甲只补采、不每天采，比分停在 11 月上旬，归 T194。
  - 1 个（麦克阿瑟）的下一场在 10 天后，超出「8 天内」的窗口，本来就该是空。

## 范围

1. **采回来就存**：
   - `ApiGame` 最后加一栏轮次原文（默认空）。接口存 `league.round` 原文；football-data.org 存 `stage` 和 `matchday` 原值，不在这一步改写。
   - 两个 `parse` 遇到这一栏缺失或不是文字时，照样出这场比赛，轮次记空。不许因为轮次让整场或整批失败。
2. **存进库**：新表，建议叫 `match_rounds`，每场比赛一行：
   - `match_id`（主键，对 `matches`）、`provider`（`apif`／`fdorg`）、`round_label`（接口原文；football-data.org 是 `stage`）、`matchday`（football-data.org 的轮次数字，没有写空）、`captured_utc`（这个值第一次采到的时刻）、`source_sha256`（来自哪份原件）。
   - 只给存进了 `matches` 的比赛存。比赛进不进库、怎么进库的规矩一条不改。
   - 同一场再采一次、值没变：不重写（`captured_utc` 不动）。值变了：存新值，并在 `state/audit/match_rounds_changes.csv` 记一行（比赛、旧值、新值、时刻、原件）。
   - `import_apif_games`、`import_fdorg_games` 的每一处调用（见上面「各处调用」）都要存。补采（backfill）走的也是这两个函数，同样存。
3. **跟着数据分支走**：
   - `cloud_feeds.TABLES` 白名单加这张表，导出成 `state/match_rounds.jsonl`，还原时逐行读回、行数校验，和别的表一样进清单。
   - 旧存档（没有这张表）照常还原，表为空，不报错。
4. **旧比赛从存档原件补上（0 请求）**：
   - 新命令（`README.md` 快速开始补一行用法）：读数据分支里已存的接口补采原件（`state/catalogue/*/backfill/api-football/*/fixtures_*.json`），给库里还没有轮次的接口比赛补上。
   - 只补库里有的比赛；已有的不改。同一场在几份原件里写法不一样：不补，记进清单。读不开的原件：跳过，记进清单。
   - 每天那一班入库之后自动跑一次。读过的原件按路径和 SHA256 记在 `state/match_rounds_sources.json`，下次只读新原件。第一次补完的用时写在 PR 上。
5. **模型读到**：
   - `read_schedule_rounds` 先读 `apif_fixture_index` 证据里的轮次（照旧），再读新表；两边都有、写法不一样的，记一条警告，用 `apif_fixture_index` 的。
   - football-data.org 的值转成和接口一样的写法：
     - `REGULAR_SEASON` 加第 N 轮 → `Regular Season - N`；
     - 其他 `stage` 按代码里一张固定对照表转，至少包括 `LEAGUE_STAGE`、`GROUP_STAGE`、`PLAYOFFS`、`PLAYOFF_ROUND_1`、`PLAYOFF_ROUND_2`、`LAST_32`、`LAST_16`、`QUARTER_FINALS`、`SEMI_FINALS`、`THIRD_PLACE`、`FINAL`；
     - 联赛的附加赛（`PLAYOFFS` 等）转成 `league_round` 认作「赛后阶段」的写法；
     - 对照表外的值原样返回（`league_round` 当「不知道」）。
   - 返回的样子（比赛编号 → 轮次文字）不变，四处调用都不用改。
6. **文档**：
   - `docs/ARCHITECTURE.md`「数据模型」加这张表、两个状态文件和补旧命令；
   - `docs/DATA_SOURCES.md` 写清两个接口的轮次字段、我们存什么、football-data.org 旧比赛补不上的原因。

## 不做

- 不改「离下一场几天」「积分形势」「杯赛进程」怎么算，也不改模型怎么用它们、参数（T157、T164 定的）。
- 不改赛季规则、不加积分表、不改「赛后阶段」的认法（都是 T193）。分段、分区联赛（美职、澳超、韩职、韩职K2、丹超、芬超）的积分形势是 T196。
- 不并球队身份（T186、第 8-2 步队名对照）；不补没采的国内联赛（T197）；不刷新只补采的赛事停住的比分（T194）。
- 不发请求；每天采集请求的范围和次数不变。football-data.org 的旧比赛不为补轮次去重采。
- 改期比赛的「下一场」用的是库里最后定下的开球时间，不是截点那一刻的赛程。T157 起就这样，本单不改，已记进任务表。

## 验收标准

1. **测试（Codex，只用 `data/fixtures/` 的离线样本）**：
   - 接口原件里的 `league.round`、football-data.org 的 `stage`／`matchday` 进新表。轮次缺失或格式不对时，比赛照常进库，轮次为空。
   - 同一场再采一次、值不变：表不变；值变了：存新值并记一行变更。
   - 导出 → 还原：行数、内容逐行相同；旧存档（没有这张表）照常还原。
   - 补旧命令：
     - 用裁剪过的原件样本，补上的场数对；
     - 跑第二遍什么都不变；
     - 同一场两份原件写法不同：不补、记下来；
     - 读过的原件不重读；
     - 测试里没有任何网络调用。
   - `read_schedule_rounds`：football-data.org 每种 `stage` 按对照表转；对照表外原样；两边都有轮次时用 `apif_fixture_index` 的。
   - `pytest -q`、`ruff check src tests` 全绿。
2. **合并前核对（Claude，乙库，断网，同一条命令）**——该变的：
   - 补旧命令跑完，新表接口行 **118,551**；
   - 原件里写法冲突 **0**，读不开 **0**；
   - 体检「下一场」逐年 **13,239／12,469／12,748／11,899**，12-10 那一批 36 边里 **16**；
   - 「杯赛进程」逐年和「现状」第 3 条的表相同；
   - 有差的逐条说得清。

   不许变的：
   - 训练比赛 138,079 场，训练边逐年 28,824／28,212／29,228／25,574；
   - 「积分形势」逐年 0／1,540／3,376／3,106；
   - 体检其他各行（阵容、伤停、技术数据、身份、红线检查）逐项不变；
   - `matches`、`results`、`odds` 等原有表逐行不变；
   - 正式模型（t148）在乙库上给 12-10 那一批的预测逐场逐格不变（它不读轮次）。
3. **合并后验收（Claude，用正式运行）**：合并后第一班正式运行：
   - 整班成功，每场有预测，正式模型和版本不变；
   - 数据分支里有 `state/match_rounds.jsonl`，行数不少于 118,551，加上当天新采的；
   - 当天采到的 football-data.org 比赛都有轮次；
   - 用合并后的库跑体检，「下一场」逐年不少于第 2 条的数；
   - 当班目标里，下一场是已存轮次的联赛比赛的边，都读到「下一场」（逐场列出读不到的和原因）。

## 和别的单子的关系

- 等 #418（T186）合并后开工；本单的数是在主干 `c69ab21c`（已含 #416，T184）加 #417（T185）上量的。
- T193（赛季认对、积分表补齐）可以同时做，不改同一批文件。两张都合并后，「积分形势」的数见 T193。
- T194（只补采的赛事，当季比分每天刷新）、T197（补没采的国内联赛）：不改本单的文件，可以同时做，合并先后不限。
  - 本单先合并：它们刷新或新采进来的比赛，进库时就照本单存轮次。
  - 它们先合并：它们存下的原件和手动回填的原件同一个格式、同一个目录，本单的补旧命令照样从原件补上轮次。
- T196（分段、分区联赛的积分形势）在 T193 之后。
- 新模型最后一次回放（T164-4）要等本单和 T193、T196 都合并后再跑。

## 附：Claude 量「改后」用的断网补丁和脚本

都在断网、库只读下跑（`unshare -rmn`，库目录只读挂载）。程序是本地合起来的 `09fdf250`，它的 `src`、`tests`、`data`、`scripts` 和主干 `c69ab21c` 加 #417（`44340f41`）逐字节相同。

1. 从存档原件取轮次（乙库那一提交的 `state/catalogue/*/backfill/api-football/*/fixtures_*.json`，1,470 个，127,361 场带轮次，写法冲突 0）：

   ```python
   labels = {}
   for path in sorted(glob.glob(os.path.join(arc, "state/catalogue/*/backfill/api-football/*/fixtures_*.json"))):
       for item in json.load(open(path, "rb")).get("response") or ():
           fid = item.get("fixture", {}).get("id")
           lab = item.get("league", {}).get("round")
           if fid is not None and isinstance(lab, str) and lab.strip():
               old = labels.setdefault(str(fid), lab.strip())
               if old != lab.strip():
                   raise SystemExit(f"conflict {fid}")
   ```

2. 体检命令「改后」那一遍：只把上面的轮次补进 `read_schedule_rounds` 的返回值（已有的不改），其余照原样跑 `python -m zucai.predict.goal_pricing.health_check`：

   ```python
   original_rounds = known_schedule.read_schedule_rounds

   def read_schedule_rounds(session):
       rounds = dict(original_rounds(session))
       for fid, label in raw.items():
           rounds.setdefault(f"apif:{fid}", label)
       return rounds

   known_schedule.read_schedule_rounds = read_schedule_rounds
   ```

3. 「杯赛进程」逐边数（同一版程序、同一个截点 2026-12-10T12:14:18Z、同一批训练比赛 138,079 场；改后同样用第 1 步的轮次）：

   ```python
   rows = t164_context.full_history(corpus, CUTOFF, neutral_venues=NeutralVenues.read())
   schedule = MotivationSchedule(corpus._fixtures, read_league_zones(), rounds, full_profile=True)
   cups = CupResultHistory(rows, schedule)
   for row in rows:
       if row["kickoff_utc"].year < 2023:
           continue
       for side in ("home", "away"):
           cup = cups.context(row, side, row["kickoff_utc"])
           europe += cup["europe"] is not None
           domestic += cup["domestic_cup"] is not None
   ```
