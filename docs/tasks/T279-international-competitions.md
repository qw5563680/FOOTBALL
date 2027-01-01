# T279 国际赛事的老比赛补进来给新模型学：国家队 20 个、俱乐部 22 个

## 来源

- 所有者 2026-12-31 19:31 在「足球项目」频道说的（服务器抄来的原话）：「告诉经理和审查，前两样办，裁判再量」。「前两样」是频道当天 17:57 讲给所有者听的：国家队「差距放开，再补二十个国家队赛事的老比赛」；俱乐部的 22 个国际比赛「南美杯、非洲冠军联赛、美墨联赛杯这些，一起补」。「差距放开」是 [T280](T280-national-width.md)，本单做剩下的。
- **这一句点的只有写程序。**同一条里写明了：「真把老比赛补进库那天，补进去就退不回来，还要再请你点一次。」
- 这 42 个赛事 12-31 已经照 [T272](T272-ask-world-competitions-once.md) 问过一遍接口（第 616 班，107 页），只存了原件，没进库。
- **01-01 改了一处。**国内 241 个赛事（[T197-2](T197-2-domestic-leagues-backfill.md)）的单子原来写的是：一进库，现在每天在用的模型当天就跟着学。真拿老比赛量过，现在的模型学了反而更差，欧罗巴、欧协联差得最多；新模型学了更准（数在 T197-2「学了会怎样」一节）。所以那 241 个和这 42 个用同一条规矩：**只给新模型学，不拿来考。**补哪些、什么时候补，没变；真补那天照样再请所有者点，把这一处改动一起讲。

**它帮我们比赔率多知道什么**：非洲、中北美、东南亚、大洋洲的国家队，库里只有友谊赛和大赛那几场；预选赛、地区杯赛踢成什么样，庄家看得到，我们看不到。南美杯、非洲冠军联赛、美墨联赛杯也一样。

## 大白话

1. **补多少**：2023 年起踢完的 4,618 场，国家队 1,550 场、151 支队，俱乐部 3,068 场、704 支队。
2. **每天的预测一个数不变**，装上不变，将来真补进库也不变：现在每天在用的那个模型读不到它们，只有新模型读。国内那 241 个从此也一样。补进去那天照样在副本上逐场比过再说。
3. **只拿来学，不拿来考。**大考的题是「库里踢完的比赛每场考一道」，照程序自己的挑法，现在挑参数那一段 13,547 道、留出那一段 8,064 道（审查窗口拿 12-31 的库数的）。国内 241 个赛事和这 42 个一进库，两段各多 26,188 道、14,046 道，六成多的题变成没人给我们报价的小联赛，挑出来的参数就是照小联赛挑的。所以补进来的都不出题；竞彩也卖的场次照考。
4. **用不用，大考拿数据定。**国家队一个开关、俱乐部一个开关，一开始都开着；关掉以后明显更准，才关。报告里多两行「用／不用」。国内那 241 个不设开关：老比赛上量过，新模型学了更准，一直学。
5. **准了多少**（真程序，2024-01 到 2025-07，每个月只拿以前的比赛学，考下一个月）：
   - **国家队 1,365 场**：最后报出来的，胜平负每 100 场少错 0.66（候选 `t164-b`）、0.79（`t164-a`），两个的范围都不跨 0；比分少错 0.66、0.31，后一个说不准。准得最多的是金杯赛、非洲杯、国际友谊赛，正是这批资料补的那些队；欧国联、欧洲杯看不出变化。
   - **在那 22 个赛事里踢过的俱乐部 2,139 场**：比分少错 0.69、0.94，范围不跨 0；胜平负少错 0.32、0.25，还差一点，说不准。
   - **别的俱乐部 17,542 场**：不好不坏，平均动 0.1 到 0.2 个点。
   - **首选对的场数几乎没变**（国家队 762 → 764、765 → 770；踢过的俱乐部 1,091 → 1,095、1,090 → 1,095）：好处在概率报得更贴近真的，不在多对几场。
   - 长什么样（里面那一层）：2025-05-31 友谊赛格林纳达 2:0 安圭拉，不学时主胜报 37%，学了报 97%。也有学反的：2025-03-25 柬埔寨 1:2 阿鲁巴，客胜从 60% 变成 19%。
6. **真补的时候**：问接口 108 次，不另花钱；以后正在踢的那几季，每周一晚上再问十八次上下。补进去的比赛退不了，但是开关关得掉：关了新模型就读不到。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（01-01 拿附二、附三和开着的 PR 逐张试合过，底是主干 `536666b1`）：两张都和 #629、#632、#636、#637、#638、#639 并得过，甲和 #640 也并得过。甲不等谁；乙改的地方和 T280 是同几处，已经照 #640 交上来的程序改好，**等 #640 进主干以后再开**。
   - 老测试里有一处串味：`test_t215_shootout_points.py` 把共用的样本改坏了，和它分在一组的 `test_t229_playoffs.py` 跟着有一条不过。新测试文件一多，分组一变就会碰上。#636 修的就是它，带上那两个文件就全过；#636 还没进主干的话，碰上了在 PR 里写明是这一条，不算本单的。
2. **数法**：下面的「差」都是每 100 场的对数损失，学了减没学，负数是更准；括号里是按周整块重抽 2,000 遍的 95% 范围。「比分」是大考挑参数用的那个 31 档。体检命令数的是「采回来 → 存进库 → 模型读到 → 用上」各多少：两个 PR 装上时一个数不变，真补进库以后才变。
3. **实现者拿不拿得到数据**：新测试都是现造的小样本。生成登记要用两份目录原件，都在数据分支上：`state/catalogue/43562856462-1/apif-raw.json`（SHA-256 `173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a`）、`state/catalogue/51867779286-1/apif-raw.json`（`3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f`）。

## 怎么交（一张单，两个 PR，前后四步）

| 步 | 谁做 | 做什么 | 什么时候 |
|---|---|---|---|
| 一 | Codex，PR 甲 | 登记 42 个赛事；补进来的赛事（国内 241 个也算）谁读得到、不出考题、归哪一类；认队那一步认得新赛事的轮次名字。装上以后什么都不会自己动 | 现在就能写 |
| 二 | Codex，PR 乙 | 大考的两个开关 | T280（#640）、PR 甲都进主干以后 |
| 三 | Claude，数据 PR（和 T197-2 第四步合成一个） | 42 个赛事的类别改「批准」；批过的国家队，把它踢过的新赛事写进批准的范围（83 支、204 处）；程序自己认不下来的 19 组俱乐部编号逐条登记；接口记错队的 8 场挡住（附一第三、四节） | 队名大单（T237-3）装上以后重数一遍，请所有者批 |
| 四 | 核对窗口，一班回填 | 真补：`operation=backfill`、`source=apif`、`options={"catalogue":true,"from_season":2023,"to_season":2027}`、`max_requests=150`、`resume=true`、`leagues` 填生成脚本打印的 42 个编号，108 次请求。**派以前先看 54 支国家队归并完没有**（[T237](T237-team-names-all-at-once.md) 补充六第 14 条那一班）：没归并就补，1,059 场会被拒收（附一第二节） | **当天再请所有者点一次** |

- **甲**：分支 `codex/T279-1-international-competitions`，标题 `【AI交接】T279-1: 国际赛事 42 个登记，补进来的只给新模型学`。动 `data/`，**只审**，请所有者自己点合并。合并后跟一班 `operation=daily`，可以和挨着合的共用一班。还没真补以前能整张退；真补以后不能退，一退，每天在用的模型就读得到那些比赛了。
  - 请所有者点的时候一起讲这三句：国内 241 个、国际 42 个，补进来的都只给新模型学，每天的预测不动；只拿来学，不拿来考；真补进去以后，每周一晚上多问接口十八次上下。
- **T197-2 第四步（国内 241 个赛事真补）以前，甲一定要先装好**，不然每天的预测会变差，大考的题也混进去了。
- **乙**：分支 `codex/T279-2-exam-switches`，标题 `【AI交接】T279-2: 国际赛事学不学，大考自己挑`。只改程序，能整张退；核对窗口写了「可以合并、每天的预测没变」，DeepSeek 审过就能合。合并后跟一班 `operation=predict`，可以共用。
- **两个都要在大考试跑以前装好；别在试跑和真跑中间合并。**

## 现状（主干 `536666b1`，行号用 `grep -n` 取的；第 8 条是 #640 那棵树上的）

1. **一导进库，每天的预测就会动。** `predict/goal_pricing/history.py` 第 1258 行 `view`：库里踢完的比赛，哪个版本来都给，正式模型也学。国内 241 个、这 42 个都一样。
2. **考题没有按赛事筛。** `t164_replay.py` 第 168 行 `_questions` 拿的是 `history.py` 第 1302 行 `matches` 给的全部比赛。
3. **登记成「只当历史学」（`history_only`）的杯赛，一律当国内杯赛。** `known_schedule.py` 第 73 行、`same_level_form.py` 第 65–70 行。南美杯和国家队的预选赛都会归错。
4. **批过的国家队，批准里只许写 15 个赛事。** `nations.py` 第 127 行、`sources/apif_national_identity.py` 第 24 行和第 84 行。写不进去，它在新赛事里就另建一个临时身份，变成两支队。
5. **成年国家队赛事的清单**在 `data/model/national_team_training.json`。这 20 个不写进去，旧国家队模型会当成「这个编号也踢别的赛事」的反证（`predict/national_teams.py` 第 78 行起），把批过的国家队挡掉。
6. **T272 的探测清单** `data/api_football/world_season_pages.json`：登记过的赛事还留在上面，探测整趟报错（`cloud_season_pages_probe.py` 第 99 行）。
7. **认队那一步看不懂新赛事的轮次名字。** `identity_cups.py` 第 50 行 `cup_stage`：美墨联赛杯只写 `Group Stage`，后面没有第几轮；非洲冠军联赛写 `Regular season - 1`；南美杯写 `Qualification Round 1`。看不懂的，日报「球队身份要人看」就天天列出来：现在列 8 支，补进去以后是 48 支，教会了是 9 支（审查窗口 01-01 数的，[评论 8262014731](https://github.com/qw5563680/FOOTBALL/pull/630#issuecomment-8262014731) ）。
8. **大考**（#640 装上以后）：完整口径的参数类 `LevelParameters` 在 `model.py` 第 76 行；格子在 `t164_selection.py` 第 17–24 行；每周算一批参数是 `t164_replay.py` 第 785 行 `_base_week`，一周只读一份历史；「用／不用」的对照在 `t182_selection_audit.py` 第 81 行 `comparison_plan`、第 264 行 `measure_arms`；版本文件认哪几个键在 `version_parameters.py` 第 34 行。

## 范围

### 甲、登记，谁读得到（PR 甲）

1. **登记表** `data/league_map.json` 加 42 条，照 T197-2 那 241 条的写法：`verified`、`import`、`groups` 写 `["B"]`、`daily` 假、`backfill` 真、`technical` 假、`history_only` 真。国家队写 `identity_national`；俱乐部写所属足联 `identity_confederation`；三个几家足联混着踢的（阿拉伯俱乐部冠军杯 768、欧美俱乐部挑战赛 1024、世俱杯附加赛 1186）不写。中文名照附二那个脚本里的，都没和现有的赛事重名。用脚本从 12-26 那份目录原件生成，脚本一起交，重跑一遍一字不差，并且打印第四步要填的 `leagues`。
2. **`history_only` 多一层意思**：原来是「只当历史学」，现在是「只当历史学，只给完整版（新模型）学，不出考题」。登记表不加新开关，国内那 241 条一个字不改，`league_registry.py` 不动。
3. **类别** `data/identity_categories.json` 加 42 条，先写 `proposed`：国家队 `national/men/senior/standard`，俱乐部 `club/men/senior/first`。
4. **覆盖表** `data/api_football/season_coverage.json` 用现成的脚本拿两份原件重新生成。老的 326 个赛事一个字不变。
5. **谁读得到**，收在一个小文件里，三处读比赛的地方都用它：
   - `history_only` 的赛事（国内 241 个、这 42 个），只有完整口径（`full-v1`）读得到；`view` 的老口径、`MotivationSchedule` 不是完整口径时，都去掉。所以正式模型、`t164-pre` 和回放里的老对照，学的、休息天数、赛程疏密，一个数都不变。
   - 这些赛事都不出考题：`matches` 去掉。
   - 只去「光有接口那一行」的。同一场还有竞彩或别的来源的，照读、照考。
6. **归类**：国家队 20 个和「世预赛亚洲区」一样；俱乐部 22 个和「解放者杯」一样（赛程里算国际赛事，近况里算别的）。国内杯赛的归类不变。
7. **国家队**：20 个写进 `national_team_training.json` 的 `other_senior_competitions`；逐队批准允许写整张成年国家队清单里的赛事；欧洲那张表能带过去的赛事加上波罗的海杯（849）、欧美杯（913）。都只是「允许写」，本单不改任何一支队的批准。
8. `world_season_pages.json` 改成 `[]`。
9. **轮次名字**（只改 `src/zucai/identity_cups.py`，只管认队，不碰预测、不碰大考；审查窗口写的参考改法，附二里带着）：
   - 带编号的：南美杯 `Qualification Round 1`、非洲冠军联赛 `Regular season - 1`、非洲联合会杯 `Caf Confederation Cup - 1`、大洋洲冠军联赛 `Ofc Champions League - 1`；
   - 只此一家的：大洋洲冠军联赛 `Preliminary`、阿联酋卡塔尔超级杯 `Qatar - Final`、中美洲俱乐部杯 `Play-In Round`；
   - 只写 `Group Stage`、`Leaders Group`、`Challengers Group` 的算小组赛；五种写法的三四名决赛和半决赛算同一级（输了半决赛的队还要再踢一场，不算「淘汰了又出现」）。
10. **文档**：`README.md`、`docs/ARCHITECTURE.md`、`docs/DATA_SOURCES.md`、`docs/SEASON_REFRESH.md`、`data/api_football/README.md`（覆盖表的个数和指纹）。

### 乙、大考的两个开关（PR 乙）

1. `LevelParameters` 多两个真假值：`extra_nations`（补进来的国家队赛事学不学）、`extra_clubs`（补进来的俱乐部国际赛事学不学），默认都学；不是真假值就报「进球定价参数无效」。正式模型那五个参数一个字不改。哪些赛事归哪个开关，照登记表认（`history_only`、接口的国家写 `World` 的；写了 `identity_national` 的归国家队，别的归俱乐部），不许另写名单。国内 241 个哪个开关都不归，一直学。
2. 开关关掉，那一组的比赛就不进学习用的历史，和没补过一样。赛程表照旧。
3. 格子最后面加这两样，各取「学、不学」，从「学」起步。不算顶边。
4. **一周里几个参数要的历史不一样时，按历史分组**：一份历史读一遍，算完这一组再读下一组，两份不许同时放在内存里。交回去的次序照问的次序。
5. 「用／不用」那张表加两行「新补的国家队赛事」「新补的俱乐部国际赛事」。只算两队里至少一队在那一组赛事里踢过的场次（主场、客场踢过都算）。
6. 版本文件：完整口径的参数可以是五个，也可以是十一个；两个开关只收真假，别的只收数字。
7. 报告里写死的「九个参数」改成程序自己数，以后再加参数不会写错；`docs/ARCHITECTURE.md` 写上这两个开关。

## 不做

- **不派回填、不批类别、不改任何一支队的批准**：那是第三、四步。
- 不问技术数据、首发、事件（目录说有事件的 106 页，先记着，见「以后要补」）。
- 不补 2023 年以前的季；女足、青年队、运动会、热身杯赛不登记。
- 不改正式模型；不改国家队的宽度（T280）；不动中立场名单。
- 不给国内 241 个赛事加「学不学」的开关：2025-08 以前的 28,419 场量过，新模型里面那一层学了，每 100 场胜平负少错 0.16（0.04 到 0.27）、比分少错 0.26（0.09 到 0.43）；多一个开关，大考每周就要多读一份历史。
- 不在挑参数那一段（2025-08 到 2026-06）和留出那一段（2026-07 起）上试任何东西；附一的数全部取自 2025-08 以前。
- 赔率不进模型；不发请求；不改数据库结构；不改日报；不动工作流文件。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附二、附三的新测试全过：`tests/test_t279_international_competitions.py`（PR 甲）、`tests/test_t279_exam_switches.py`（PR 乙）。
2. 老测试只许动这几条：PR 甲动 `test_t197_domestic_leagues.py`、`test_t272_world_season_pages.py`、`test_t65_daily_scope.py`、`test_t65_reviewed_routes.py`，都是钉着登记名单的，另外 `test_t237_cup_identity.py` 加十组轮次的样本；PR 乙动 `test_t268_level_and_home.py`，九个参数改成十一个。要动别的，在 PR 里逐条说明为什么。
3. PR 甲贴出重新生成以后三个文件的 SHA-256（在主干 `536666b1` 上应当是下面这样；主干上这几个文件变过，就写明是照哪个主干生成的）：
   - `data/league_map.json`：`8eecef5ac59ac7ff2eb9fb0de0bfb415b777c84f0970b86a40b7cfe70824ec5c`
   - `data/identity_categories.json`：`715b8bc2b75c9e7afc27afc8c8c80812f174f8ed0f892a3f757dd93ad2217601`
   - `data/api_football/season_coverage.json`：`edba685ef247088d0cb0be87d39569ea42c14a1006c555e8f24d329e2db0f585`
   脚本打印的 42 个编号、108 季也贴上。
4. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、整库（核对窗口合并前做，断网）

**PR 甲**

1. 正式预测、`t164-pre`，同一批改前改后逐字节一样；正式模型的版本、参数指纹不变。体检命令改前改后输出一样。
2. 今晚的补采照副本排一遍：这 42 个赛事一次请求都没有（没补过的季不刷新、技术数据不问）。
3. **把那 107 页真装进库的副本**（第 616 班的原件，Release `stats-raw-202612-10` 的 `stats-raw-52862888945-1.zip`，SHA-256 `a86aee277e2f8568296e6e113191da09fb64695803e64da380b2e0b826fb8d50`；装的办法见 `trial-scripts/T279/`），再比：
   - 正式预测、`t164-pre` 装前装后逐字节一样；有不一样的，照第 4 条那两种逐场说清；
   - 完整口径读得到它们：学的场数多出来几场、和装进去的场数差多少、为什么差；
   - 大考的题数，装前装后一样；
   - 拒收几场、各是什么原因；有没有新的「两场挨得太近」。
   Claude 拿今天的库试装的数在附一第二节。
4. **国内那 908 页也这样比一遍**：T197-2 第三步已经有装好两份队名大单、908 页的副本。拿装了本 PR 的程序，在「两份名单、没装 908 页」和「装了 908 页」两份库上各出一遍，正式预测、`t164-pre` 应当逐字节一样，大考的题数也一样。有不一样的，逐场说清是哪一种：认队变了（多认出一支，或者两场挨得太近不敢认了）；竞彩也卖的场次多了接口那一行赛果。别的原因都算不过。

**PR 乙**

5. 正式预测、`t164-pre` 逐字节一样。
6. 在装好 107 页的副本上，截到当时，两个开关全开、关一个、全关各学一遍，贴：各学了多少场；正在卖的比赛前后各报多少，最多动多少。只看差多少，不看谁对谁错。没装 107 页的库上，四种写法应当逐位相同。
7. **用时、内存**：大考挑参数那一段，一周多读两份历史；「用／不用」那张表，一周多准备两折。各多几秒、最多多少内存，照实写。Claude 在本机（四个核都占着）：一份历史头一回读 40 秒，以后每多读一份 12 秒，学一遍 6 秒。推的：挑参数多两轮，每轮每周多二十秒上下；「用／不用」多两对，一周多四分钟上下，十台机器分。整场多出来的超过一个小时，停下来报给 Claude。
8. 整套测试没过的 0（老测试串味那一条除外）。

### 丙、合并以后（Claude）

- 两次确认运行成功；每天的预测没有因为这两张变的；晚上的补采一次没问这 42 个赛事。各发一条回执。
- 第四步真补完：场数和 12-31 存的原件对得上（踢完的季一样，正在踢的季只会多）；挡住的 8 场没挂到那几支队名下；登记的 19 组都落在正式球队上；每天的预测没变；日报「球队身份要人看」多出来几支、各是谁；体检里「模型读到」多了多少。回执。
- 大考报告出来以后：两个开关各选了什么、「用／不用」差多少，讲给所有者。

## 以后要补

- **中立场**：这些赛事很多是一个地方集中踢（金杯赛预选赛、中亚杯、阿拉伯杯），名单里还没有它们，现在会当成有主场。写中立场名单时一起补（★61）。
- **事件、首发**：目录说 107 页里有事件的 106 页、有首发的 96 页、有球队统计的 30 页。新模型上线以后再看要不要问。
- **国家队的宽度、三个起步宽度**：补进库以后照 T268「怎么交」最后一条重量一次。
- **轮次名字**：接口以后换了写法，程序又会认不得，那几支照旧留给人看；积多了再教。
- **没有正式名字的球队**（国家队 71 支、俱乐部 571 支）照接口编号各有一个临时身份，跨赛事是同一支，学起来不碍事；竞彩哪天卖到它们，再照老规矩请所有者批名字。
- 2023 年以前的季；剩下 102 个「世界」类赛事（女足、青年、运动会、热身赛）。

## 附一：量过的数（Claude，断网、只读）

### 一、学了准多少

真程序（T280 的参考改法加附二、附三），12-10 的整库，2024-01 到 2025-07 每个月 1 号截一次，拿以前的比赛学，考当月的。补的 4,618 场盖在只读库的上面，算踢完三小时以后知道，和回填进来的一样。都是学了减没学，每 100 场，负数是更准。

**里面那一层**，两样都学减都不学：

| 哪些比赛 | 场数 | 胜平负 | 比分 | 首选对的 | 动几个点（平均、最多） |
|---|---:|---|---|---|---|
| 国家队的比赛 | 1,365 | −0.73（−1.44 到 −0.14） | −0.51（−1.27 到 +0.31） | 760 → 765 | 2.29、60.4 |
| 踢过这 22 个赛事的俱乐部 | 2,148 | −0.28（−0.71 到 +0.16） | −0.61（−1.36 到 +0.04） | 1086 → 1090 | 2.00、45.1 |
| 其中联赛 | 1,449 | −0.12（−0.26 到 +0.01） | +0.03（−0.19 到 +0.25） | 717 → 718 | 0.89、6.1 |
| 其中国内杯赛 | 129 | −0.32（−4.12 到 +2.81） | −2.75（−9.94 到 +1.62） | 69 → 69 | 3.69、42.0 |
| 其中解放者杯、亚冠这些 | 570 | −0.67（−2.11 到 +0.71） | −1.77（−4.11 到 +0.67） | 300 → 303 | 4.46、45.1 |
| 别的俱乐部 | 17,616 | +0.01（−0.01 到 +0.03） | −0.00（−0.03 到 +0.03） | 8806 → 8799 | 0.16、27.1 |

**最后报的 `t164-b`**，两样都学减都不学：

| 哪些比赛 | 场数 | 胜平负 | 比分 | 首选对的 | 动几个点（平均、最多） |
|---|---:|---|---|---|---|
| 国家队的比赛 | 1,365 | −0.66（−1.27 到 −0.18） | −0.66（−1.28 到 −0.03） | 762 → 764 | 1.93、54.8 |
| 踢过这 22 个赛事的俱乐部 | 2,139 | −0.32（−0.68 到 +0.01） | −0.69（−1.25 到 −0.14） | 1091 → 1095 | 1.60、38.8 |
| 其中联赛 | 1,446 | −0.12（−0.23 到 −0.02） | −0.12（−0.27 到 +0.03） | 724 → 725 | 0.65、5.1 |
| 其中国内杯赛 | 123 | −0.52（−3.89 到 +2.00） | −2.07（−7.94 到 +1.74） | 67 → 67 | 3.12、34.6 |
| 其中解放者杯、亚冠这些 | 570 | −0.79（−1.92 到 +0.29） | −1.83（−3.69 到 +0.04） | 300 → 303 | 3.67、38.8 |
| 别的俱乐部 | 17,542 | +0.01（−0.01 到 +0.02） | +0.02（−0.00 到 +0.04） | 8828 → 8833 | 0.11、23.8 |

**最后报的 `t164-a`**，两样都学减都不学：

| 哪些比赛 | 场数 | 胜平负 | 比分 | 首选对的 | 动几个点（平均、最多） |
|---|---:|---|---|---|---|
| 国家队的比赛 | 1,365 | −0.79（−1.58 到 −0.14） | −0.31（−1.18 到 +0.63） | 765 → 770 | 2.49、64.1 |
| 踢过这 22 个赛事的俱乐部 | 2,139 | −0.25（−0.77 到 +0.24） | −0.94（−1.73 到 −0.19） | 1090 → 1095 | 2.02、52.2 |
| 其中联赛 | 1,446 | −0.13（−0.24 到 −0.03） | −0.13（−0.28 到 +0.01） | 715 → 716 | 0.65、5.0 |
| 其中国内杯赛 | 123 | −0.21（−4.54 到 +3.65） | −3.42（−12.18 到 +2.12） | 67 → 68 | 4.06、48.8 |
| 其中解放者杯、亚冠这些 | 570 | −0.55（−2.21 到 +1.05） | −2.48（−5.26 到 +0.31） | 308 → 311 | 5.05、52.2 |
| 别的俱乐部 | 17,542 | +0.01（−0.01 到 +0.03） | −0.04（−0.09 到 +0.01） | 8758 → 8758 | 0.16、30.1 |

**分开学**（每 100 场，胜平负；比分）：

| 哪一层 | 国家队的比赛，只加国家队那 20 个 | 踢过的俱乐部，只加俱乐部那 22 个 |
|---|---|---|
| 里面那一层 | −0.79（−1.52 到 −0.20）；−0.63（−1.40 到 +0.19） | −0.27（−0.71 到 +0.16）；−0.58（−1.34 到 +0.07） |
| 最后报的 `t164-b` | −0.66（−1.28 到 −0.18）；−0.65（−1.28 到 −0.01） | −0.33（−0.68 到 +0.00）；−0.69（−1.25 到 −0.15） |
| 最后报的 `t164-a` | −0.84（−1.65 到 −0.18）；−0.56（−1.43 到 +0.39） | −0.25（−0.77 到 +0.25）；−0.93（−1.72 到 −0.17） |

**国家队分赛事**（两样都学减都不学，30 场以上的；`t164-b`、`t164-a` 的胜平负，每 100 场）：

| 赛事 | 场数 | `t164-b` | `t164-a` | 首选对的（`t164-b`） |
|---|---:|---|---|---|
| 国际友谊赛 | 530 | −1.14（−2.73 到 −0.02） | −1.30（−3.27 到 +0.27） | 287 → 287 |
| 欧国联 | 186 | +0.10（−0.16 到 +0.30） | +0.18（−0.18 到 +0.48） | 112 → 113 |
| 世预赛亚洲区 | 161 | −0.03（−0.70 到 +0.75） | +0.25（−0.76 到 +1.41） | 100 → 99 |
| 非洲杯 | 52 | −2.61（−3.20 到 −0.73） | −3.55（−4.52 到 −0.80） | 20 → 22 |
| 亚洲杯 | 51 | −0.35（−1.35 到 +1.20） | −0.40（−1.85 到 +2.03） | 28 → 28 |
| 欧洲杯 | 51 | +0.07（+0.04 到 +0.09） | +0.08（+0.05 到 +0.13） | 23 → 22 |
| 世预赛南美区 | 50 | −0.34（−0.46 到 −0.21） | −0.36（−0.55 到 −0.16） | 22 → 22 |
| 世预赛欧洲区 | 48 | −0.37（−1.17 到 +0.12） | −0.37（−1.57 到 +0.41） | 38 → 38 |
| 亚洲杯23 | 32 | +0.01（−0.29 到 +0.11） | −0.08（−0.34 到 +0.09） | 19 → 19 |
| 奥运男足 | 32 | +0.49（−2.54 到 +2.73） | +0.08（−4.34 到 +3.24） | 13 → 14 |
| 美洲杯 | 32 | +0.47（−0.00 到 +1.24） | +0.60（−0.16 到 +1.47） | 17 → 17 |
| U20亚洲杯 | 31 | −0.01（−0.13 到 +0.46） | +0.23（−0.08 到 +1.27） | 16 → 16 |
| 欧锦赛21 | 31 | +0.27（−0.18 到 +0.57） | +0.30（−0.26 到 +0.78） | 17 → 16 |
| 金杯赛 | 31 | −5.71（−6.61 到 −1.03） | −8.62（−10.06 到 −1.10） | 19 → 20 |

30 场以下的 4 个赛事，一共 47 场，没列。

别的俱乐部动 2 个点以上的 37 场（里面那一层）：俱世界杯 24 场，两队都是临时身份的 32 场，至少一队是的 37 场；剩下的 17,579 场平均动 0.14 个点。

照实说三条：

- 外面那一层的近况、休息天数，还是没补这些比赛时算的列，所以上面只量到强弱这一头；近况变了多少没量。
- 队名大单当时还没装。装上以后临时身份少了，「别的俱乐部」会动得更少。
- 只看了 2025-08 以前。挑参数、留出那两段一眼没看。

### 二、107 页在今天的库上真装一遍（01-01 重装，换掉原来空库上那一遍）

库是数据提交 `54511f32`（第 630 班）还原出来的，没带技术数据。先装队名大单的两份名单，照每天那条链并一趟队，再照 T237 补充六第 14 条把 54 支国家队归并一趟；然后把 42 个赛事照「都批了」装上，挡住第四节那 8 场，走程序真正的回填入口（`collect_catalogue_backfill`），原件从第 616 班的包里拿。

- 问接口 0 次，196 秒。2023 年起的 103 页、4,815 场，进库 4,797 场：踢完的 4,617、没踢的 134、取消和延期的 46。
- 没进的 18 场都该挡：判罚和弃权 16 场（接口不给正常比分）；半场比分比全场还大 1 场（`1245117`，接口写错）；踢到一半停掉 1 场。
- **54 支国家队没先归并的话，另外还要拒收 1,059 场**（「库内没有获批规范队名的唯一既有行」）。头一遍就是漏了这一趟，补上以后一场不拒。所以真补以前一定先归并。
- 疑似重复 0 场，扣住 0 场。
- 认队（赛事 × 编号）：国家队 383 组，199 组落在正式球队上，184 组本来就没批过名字；俱乐部 881 组，146 组落在正式球队上，715 组没有正式名字，1 组是第四节挡住的，剩下 19 组有正式名字、程序自己认不下来。

### 三、要逐条登记的 19 组（第三步，数据 PR）

编号在别的赛事里都有正式名字（队名大单那两份也算上），只是这个赛事里程序不敢自己认。轮次名字教会以前是 30 组。

- **这个赛事没有登记足联**，13 组：世俱杯附加赛（1186）洛杉矶 1616（1 场）；欧美俱乐部挑战赛（1024）德尔瓦耶 1153（1 场）、塞维利亚 536（1 场）；阿拉伯俱乐部冠军杯（768）鲁警察 28571（5 场）、阿布联 2875（8 场）、多哈萨德 2895（4 场）、利雅新月 2932（6 场）、吉达联合 2938（4 场）、利雅胜利 2939（6 场）、利雅青年 2940（9 场）、穆哈拉格 5488（4 场）、卡萨布兰卡热爱 968（3 场）、突尼斯希望 980（3 场）。
- **名下有美国、加拿大两个国家**，3 组：美墨联赛杯（772）多伦多 1601（5 场）、温哥华 1603（9 场）、蒙特利尔 1614（8 场）。
- **程序当成淘汰了又出现**，2 组：美墨联赛杯（772）达拉斯 1597（9 场）、休斯敦 1600（10 场）。
- **两场比赛只隔 47.5 小时**，1 组：南美杯（11）克鲁塞罗 135（19 场；2024-10-24 踢南美杯，10-26 踢巴甲）。

登记以前逐条再核一遍对手和主场；队名大单真装上以后在当天的库上重数一遍，以那天的为准。

### 四、接口记错队的 8 场（第三步，数据 PR）

| 赛事、哪一季 | 接口写的编号 | 比赛 | 真踢的是谁 | 公开报道 |
|---|---|---|---|---|
| 非洲冠军联赛 2024 | 104（圣旺红星，法国） | `1239850`、`1239851`，对马里的 Djoliba | 中非的 Red Star（班吉） | [FotMob](https://www.fotmob.com/en-GB/matches/djoliba-ac-vs-red-star-de-bangui/hquqmm5s) ：Djoliba AC vs Red Star de Bangui，2024-08-25，巴马科 |
| 非洲冠军联赛 2024 | 18919（加拿大的 Victoria United） | `1239842`、`1239843`，对加纳的 Samartex | 喀麦隆的 Victoria United | [非洲足联](https://www.cafonline.com/caf-champions-league/news/202425-totalenergies-champions-league-first-preliminary-round-fixtures-results/) ：Samartex (Ghana) 1 - 0 Victoria United (Cameroon)，两回合 2-0 |
| 非洲联合会杯 2025 | 5370（坦桑尼亚的 Young Africans） | `1469815`、`1469834`，对斯威士兰的 Royal Leopards | 纳米比亚的 Young African，主场借在博茨瓦纳的弗朗西斯敦 | [Windhoek Express](https://www.we.com.na/sport-wrap-main/francistown-sheltering-namibian-football2025-08-21167768) ：Young African Football Club … in Francistown, Botswana |
| 非洲冠军联赛 2026 | 6424（多哥的 ASC Kara） | `1619057`、`1619083`，对科特迪瓦的 ASEC Mimosas | 多哥的另一支，ASKO Kara；接口自己写着 6424 那两天还在踢非洲联合会杯 | [Africa Soccer](https://africasoccer.com/asec-mimosas-rally-to-beat-asko-kara-and-reach-caf-champions-league-second-preliminary-round/) ：ASEC Mimosas rally to beat ASKO Kara，头一回合 1-1 |

四页都是 01-01 逐页打开看过的，日期、对手和接口的原件对得上。

同一套查法（主场不对、国家不对、同一天踢两场）把 107 页全过了一遍，2023 年起的就这 8 场。`identity_exclusions.json` 里照原来的格式登记，请所有者批。

### 五、参考改法试过什么（01-01 第二版，底是主干 `536666b1`）

- PR 甲：新测试 18 条；整套测试照自动检查分的六组跑，10,717 条过、22 条跳过、没有不过的。故意改坏 25 处，处处有测试抓到。
- PR 乙：贴在「主干＋甲＋#640 的头 `53c44907`」上；新测试 18 条；整套测试 10,772 条过、22 条跳过、1 条不过，就是「写单时查过的三样」第 1 条说的老测试串味（带上 #636 那两个文件，那一组就全过）。故意改坏 23 处，处处有测试抓到。
- `ruff check`、`ruff format --check` 都过。107 页在今天的库上真装过（第二节）。
- **没试过的**：带技术数据的整库上，每天的预测、`t164-pre`、体检改前改后逐字节比（验收乙第 1、3、4、5 条）；大考真跑一周的用时、内存（乙第 7 条）。归核对窗口。
- 脚本和怎么跑在试做脚本分支 `claude/trial-scripts-vu4wzz` 的 `trial-scripts/T279/`。

## 附二：PR 甲的参考改法

写法可以不同，验收照「验收标准」。照它写就这么用（在主干 `536666b1` 上；两份目录原件在数据分支上，「写单时查过的三样」第 3 条写了是哪两份）：

```bash
git apply 附二.patch
printf '[]\n' > data/api_football/world_season_pages.json
python scripts/generate-t279-international-competitions.py 51867779286-1的原件.json
python scripts/generate-apif-season-coverage.py 43562856462-1的原件.json 51867779286-1的原件.json
```

出来的整棵树是 `bf1d4cb7b656afebd69e9a71dd7c049f6b71ec42`，Claude 照着走过一遍。补丁 SHA-256 `790aa5d5e111aa18922fe446e7f7494119a6d90d81ed683bc15a7cecce759f43`，不含 `league_map.json`、`identity_categories.json`、`season_coverage.json`、`world_season_pages.json`，那四个文件由上面后三行写出来。

````diff
diff --git a/README.md b/README.md
index 9c0d02d..28a8305 100644
--- a/README.md
+++ b/README.md
@@ -662,9 +662,10 @@ API 单源、单窗口或单日期失败时继续其他采集并标记 `partial`
 手动回填沿用按端点采集的顺序 `statistics → events → lineups → players`，之后再处理伤停。
 
 [T197-2](docs/tasks/T197-2-domestic-leagues-backfill.md) 第一步登记两批 241 个国内赛事（99 个联赛、142 个杯赛）。
-它们只供学习历史，类别待批，暂不问技术数据，未回填前也不刷新。登记不会自动下载或导入比赛。
+它们只供完整版模型学习历史，正式模型读不到，也不出考题。类别待批，暂不问技术数据，未回填前也不刷新。登记不会自动下载或导入比赛。
 [离线生成登记和覆盖表](data/api_football/README.md)后，须按任务单另行探测、核对并批准球队编号，才能手动回填 2023 年起的整季比分。
 补过的季按[每周刷新规则](docs/SEASON_REFRESH.md)排在原有赛事后面。
+T279 用同样的办法另登记 42 个国际赛事（国家队 20 个、俱乐部 22 个）。
 
 T139 的逐场请求覆盖 [登记表](data/league_map.json) 中允许采集技术数据的已导入赛事。
 T256 把英冠、法乙、巴甲加入原有 19 个赛事的逐场范围。对上已有比赛后，按接口编号取首发、球员、事件和技术统计。
diff --git a/data/api_football/README.md b/data/api_football/README.md
index 5d3d9b2..10259de 100644
--- a/data/api_football/README.md
+++ b/data/api_football/README.md
@@ -8,14 +8,14 @@
 `test_legacy_provider_values_and_modes_remain_exact` 检查原有路由配置与注册表相同，
 所有新增候选均保持禁止每日/回填。
 
-## T139 / T197-2 赛季覆盖表
+## T139 / T197-2 / T279 赛季覆盖表
 
 `season_coverage.json` 按登记表的 `history_only` 分别读取两份已归档的 API-Football `/leagues` 完整响应。
 
 | 赛事 | 目录原件 | 文件内的指纹字段 | 原件 SHA-256 |
 | --- | --- | --- | --- |
 | 原有 85 个，`history_only` 省略或为假 | [2026-11-14](https://github.com/qw5563680/FOOTBALL/blob/47964b47275876b00438a114fc34be38fc8d1ec1/state/catalogue/43562856462-1/apif-raw.json) | `source_sha256` | `173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a` |
-| 新增 241 个，`history_only=true` | [2026-12-26](https://github.com/qw5563680/FOOTBALL/blob/47964b47275876b00438a114fc34be38fc8d1ec1/state/catalogue/51867779286-1/apif-raw.json) | `history_source_sha256` | `3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f` |
+| T197-2 新增 241 个、T279 新增 42 个，`history_only=true` | [2026-12-26](https://github.com/qw5563680/FOOTBALL/blob/47964b47275876b00438a114fc34be38fc8d1ec1/state/catalogue/51867779286-1/apif-raw.json) | `history_source_sha256` | `3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f` |
 
 每个已核实登记赛事的赛季只保留 `statistics`、`events`、`lineups`、`players`、`injuries`
 五个供给标志。赛季起止日单列，供无索引的接口比赛核对所属赛季。归属有多个候选时由既有证据确认。
@@ -25,15 +25,16 @@
 
 同年重复记录取开始较早的一条并记录选择，起止倒置的季只保留供给标志。
 仅对 `history_only` 赛事，目录标为 `current` 的季沿用上一年为真的供给标志。
-第一步新增的 241 个赛事仍为 `technical=false`，覆盖标志不代表已授权采集。
+这 283 个赛事都是 `technical=false`，覆盖标志不代表已授权采集。
 
-在项目根目录运行下面两条命令。`FEEDS` 指向数据分支的本地副本。第一条命令用 12 月原件生成新增登记和待批类别，
-列出第四步两班所需的 `leagues`。第二条按 11 月、12 月的顺序传入两份原件，重建覆盖表。
+在项目根目录运行下面三条命令。`FEEDS` 指向数据分支的本地副本。前两条用 12 月原件生成国内、国际赛事的登记和待批类别，
+列出手动回填所需的 `leagues`。第三条按 11 月、12 月的顺序传入两份原件，重建覆盖表。
 这里只生成本地配置，不派探测或回填。
 
 ```bash
 PYTHONPATH=src python scripts/generate-t197-domestic-leagues.py "$FEEDS/state/catalogue/51867779286-1/apif-raw.json"
+PYTHONPATH=src python scripts/generate-t279-international-competitions.py "$FEEDS/state/catalogue/51867779286-1/apif-raw.json"
 PYTHONPATH=src python scripts/generate-apif-season-coverage.py "$FEEDS/state/catalogue/43562856462-1/apif-raw.json" "$FEEDS/state/catalogue/51867779286-1/apif-raw.json"
 ```
 
-当前产物包含 326 个赛事、3,090 个赛季，其中 3,086 季有有效起止日。SHA-256 为 `b361391286c804e9ce412f9a2d3ffc47012549f47b6f8a4d7387f4358f15bb92`。
+当前产物包含 368 个赛事、3,269 个赛季，其中 3,264 季有有效起止日。SHA-256 为 `edba685ef247088d0cb0be87d39569ea42c14a1006c555e8f24d329e2db0f585`。
diff --git a/data/model/national_team_training.json b/data/model/national_team_training.json
index 129abb3..8dba51f 100644
--- a/data/model/national_team_training.json
+++ b/data/model/national_team_training.json
@@ -17,5 +17,27 @@
     "960": {"league": "欧预赛", "official": true},
     "1222": {"league": "国际足联系列赛", "official": false}
   },
-  "other_senior_competitions": {"916": "麒麟杯"}
+  "other_senior_competitions": {
+    "24": "东南亚锦标赛",
+    "25": "海湾杯",
+    "28": "南亚锦标赛",
+    "29": "世预赛非洲区",
+    "31": "世预赛中北美区",
+    "33": "世预赛大洋洲区",
+    "35": "亚洲杯预选赛",
+    "36": "非洲杯预选赛",
+    "536": "中北美国家联赛",
+    "806": "大洋洲国家杯",
+    "849": "波罗的海杯",
+    "858": "金杯赛预选赛",
+    "859": "南部非洲杯",
+    "860": "阿拉伯杯",
+    "913": "欧美杯",
+    "916": "麒麟杯",
+    "1008": "中亚杯",
+    "1038": "泰王杯",
+    "1169": "东亚锦预选赛",
+    "1207": "中北美系列赛",
+    "1247": "国际足联东盟杯"
+  }
 }
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index c205323..89bb34f 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -1423,6 +1423,22 @@ feeds 清单按物理文件逐一记录哈希。打包、恢复、试恢复和
 `same_level_form` 和 `known_schedule` 按成年男子一线队类别和接口赛事类型区分联赛与杯赛。
 原有赛事的归类和正式模型的旧分季规则保持原样，目录没有级别证据，不据此判断升降级。
 
+### T279 只当历史学的赛事，只给完整版学习
+
+`scripts/generate-t279-international-competitions.py` 从同一份 12 月 26 日目录登记 42 个国际赛事，
+国家队 20 个、俱乐部 22 个，类别待批。每条都开着 `history_only`，和 T197-2 的 241 个国内赛事一样。
+
+`predict.goal_pricing.learned_competitions` 按这个开关去掉比赛，283 个赛事同一套规矩：
+
+- 只有完整版读得到。正式模型、`t164-pre` 和回放里的旧对照读历史、排赛程时都不带，休息天数和赛程疏密也不变。
+  旧模型不分联赛高低，低级别的老比赛补进去会让它变差，量过的数在 [T197-2 单子](tasks/T197-2-domestic-leagues-backfill.md)。
+- 只供学习。`HistoryCorpus.matches` 不带它们，回放、选参都不出题。
+- 同一场另有竞彩等来源的一行时照常读、照常出题。
+
+归类和总表里已有的同类赛事一样。国家队赛事按成年国家队算。俱乐部赛事在赛程里算国际赛事，在近况里算其他，和解放者杯相同。
+20 个国家队赛事写进 `national_team_training.json` 的 `other_senior_competitions`，旧国家队模型不拿来训练，也不当成类别冲突。
+国家队的逐队批准可以列这些赛事。欧国联沿用身份的目标赛事增加波罗的海杯和欧美杯，仍以条目自己列出的为准。
+
 ### T139 近期采集和每日链结束后续采
 
 `stats_scope.py` 先核对登记表的 `technical` 开关，再按已核实导入赛事和旧范围判断是否允许请求。
@@ -3807,6 +3823,7 @@ T112 的接口附件按项目赛事和供应商赛季查覆盖目录，并以实
 完整口径的选参、留出和「拿掉一样」在按周切片前共用同一份题目。同一场只考一遍，
 开球时间、主客队和比分都相同的记录优先留竞彩行，保留同场编号。比分冲突、按训练规则判为主客写反的都不考。
 赛事名照每天出预测的写法，竞彩国家队比赛有可靠对照时按对应赛事计算。旧口径不变。
+登记为 `history_only` 的赛事两种口径都不考，竞彩也卖的场次照考。
 
 1. **接力选参。** 最多九棒依次执行。第一棒核对 T157 选参文件，写一份不含时间和绝对路径的还原回执。
    各棒自己按同一数据提交还原库，传递同一份回执、T157 文件、可选的数据前提回执和续跑目录。
diff --git a/docs/DATA_SOURCES.md b/docs/DATA_SOURCES.md
index b566d8a..0cef160 100644
--- a/docs/DATA_SOURCES.md
+++ b/docs/DATA_SOURCES.md
@@ -1123,6 +1123,8 @@ World 还包括青年、女足和热身赛等，这次只问所有者同意的
 任一项不合就停。原来的 World 跳过行保留，追加行标 `listed: true`，与原有页共用请求上限和续跑回执。
 `summary.json` 的 `counts.listed` 分列非空成功页（`complete`）、空页（`empty`）、失败页（`failed`）和待问页（`pending`），
 复用页按原件内容归入前两项。合并和派这趟探路前须获所有者同意，派前还要确认按编号提问的清单为空。
+这 107 页 12 月 31 日问完，原件在 Release `stats-raw-202612-10` 的 `stats-raw-52862888945-1.zip`。T279 登记这 42 个赛事后，清单改为空的 `[]`，
+以后和国内赛事一样按登记排，从 2023 季起每季一页，问过的页复用。
 
 每班把安全原件及元数据合成一个 ZIP，附校验文件，存入按月选择的 `stats-raw-YYYYMM` Release，
 回执追加到 `state/audit/apif_season_pages_assets.csv`。数据分支的 `state/catalogue/<运行号>/season-pages/` 仅保留
@@ -1296,7 +1298,7 @@ Actions 按赛事×季×端点汇总抽样数、有效响应数、有效率、
 
 日报后的补采在本季、球队资料和往年任务之后，向 `fixtures/statistics?fixture=<编号>&half=true` 每场问一次。
 范围为当班选中的技术赛事，从 2024 赛季起，只问已完赛的比赛。按接口比赛编号取最后一次采到的全场统计，只看这一份，所有行都须为 90 分钟口径且至少一项有数。
-不含加时、点球、口径未知及登记为 `history_only` 的赛事（T197-2 两批国内联赛）。沿用补采限速和停止条件，半场这一步给其他任务留 2,500 次。
+不含加时、点球、口径未知及登记为 `history_only` 的赛事（T197-2 两批国内赛事、T279 国际赛事）。沿用补采限速和停止条件，半场这一步给其他任务留 2,500 次。
 同份回答内校验两半与全场，对不上的只空那一队那一项的两半，一场超过 3 项才因合计不符整场不用。
 按开球 UTC 月份存入 `state/half_statistics/`，复问和停问规则见《架构》的 T75-2 段落。
 
@@ -1571,10 +1573,10 @@ Den Haag → 海牙 保留 PR #49 的批准；[PR #56 审批评论](https://gith
 
 T139 的原有 85 个赛事沿用 11 月 14 日存档的 API-Football `/leagues` 全量目录
 `state/catalogue/43562856462-1/apif-raw.json`，SHA256 为 `173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a`。
-只有 T197-2 新增的 241 个 `history_only` 赛事使用 12 月 26 日存档的目录
+只有 T197-2 新增的 241 个国内赛事和 T279 新增的 42 个国际赛事（都是 `history_only`）使用 12 月 26 日存档的目录
 `state/catalogue/51867779286-1/apif-raw.json`，SHA256 为 `3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f`。
 仓库的 `data/api_football/season_coverage.json` 是登记赛事各供应商赛季的裁剪结果，本版 SHA256 为
-`b361391286c804e9ce412f9a2d3ffc47012549f47b6f8a4d7387f4358f15bb92`。重建命令及原始证据见[覆盖表说明](../data/api_football/README.md)。
+`edba685ef247088d0cb0be87d39569ea42c14a1006c555e8f24d329e2db0f585`。重建命令及原始证据见[覆盖表说明](../data/api_football/README.md)。
 逐场请求须先通过赛事范围检查，`technical=false` 的赛事即使有覆盖也先不问。
 T219 每日采集和日报后补采按场批量请求时，同场四项只看实际权限拒绝。独立作业和每日班的赛前首发也一样。
 T30 实测名单、目录标「不提供」、同赛事同季同端点连续 10 场「实测为空」只拦手动逐项补采。T224 起伤停照目录逐季筛选，取消日职、韩职、中超、葡超、欧协联跨赛季的排除规则。
diff --git a/docs/SEASON_REFRESH.md b/docs/SEASON_REFRESH.md
index 7abae1d..6841323 100644
--- a/docs/SEASON_REFRESH.md
+++ b/docs/SEASON_REFRESH.md
@@ -8,7 +8,7 @@
 
 在上述窗口内，目录最新季入选。更早的赛季只有原件仍含 TBD、NS、1H、HT、2H、ET、BT、P、SUSP、INT、LIVE 或 PST 才入选。无原件的旧季没有未完赛证明。按手动完成记录和刷新进度指向的原件元数据 fetched_at_utc 选最新，失败和没变的检查时间不替代原件时间。
 
-T197-2 登记的 `history_only` 赛事从 2023 季起排手动回填。未获批准前不可派回填。
+T197-2、T279 登记的 `history_only` 赛事从 2023 季起排手动回填。未获批准前不可派回填。
 自动刷新还须在手动回填或刷新进度中找到当季可核验的原件，只有探测附件的季仍算「还没补过」。
 满足上面的当季条件后，取最近一次已经到达的北京时间周一 20:00 为界。上次成功时间早于这条线才问。
 原件采集时间和成功检查时间取较晚者，没变也算成功，失败不顺延一周。周一晚没刷完，下班接着刷。
diff --git a/scripts/generate-t279-international-competitions.py b/scripts/generate-t279-international-competitions.py
new file mode 100644
index 0000000..0f2e0b5
--- /dev/null
+++ b/scripts/generate-t279-international-competitions.py
@@ -0,0 +1,158 @@
+"""Reproduce the T279 registration of 42 competitions between countries, offline."""
+
+import argparse
+import hashlib
+import json
+import logging
+from pathlib import Path
+
+from zucai.identity_categories import PATH, load_categories
+from zucai.league_registry import REGISTRY_PATH, load_registry
+from zucai.national_team_scope import SCOPE_PATH
+
+LOG = logging.getLogger(__name__)
+CATALOGUE = "state/catalogue/51867779286-1/apif-raw.json"
+SHA256 = "3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f"
+NATIONS = {
+    "24": "东南亚锦标赛",
+    "25": "海湾杯",
+    "28": "南亚锦标赛",
+    "29": "世预赛非洲区",
+    "31": "世预赛中北美区",
+    "33": "世预赛大洋洲区",
+    "35": "亚洲杯预选赛",
+    "36": "非洲杯预选赛",
+    "536": "中北美国家联赛",
+    "806": "大洋洲国家杯",
+    "849": "波罗的海杯",
+    "858": "金杯赛预选赛",
+    "859": "南部非洲杯",
+    "860": "阿拉伯杯",
+    "913": "欧美杯",
+    "1008": "中亚杯",
+    "1038": "泰王杯",
+    "1169": "东亚锦预选赛",
+    "1207": "中北美系列赛",
+    "1247": "国际足联东盟杯",
+}
+# A club's country must belong to the federation, unless the cup mixes federations.
+CLUBS = {
+    "CONMEBOL": {"11": "南美杯", "541": "南美优胜者杯"},
+    "CAF": {
+        "12": "非洲冠军联赛",
+        "20": "非洲联合会杯",
+        "533": "非洲超级杯",
+        "869": "东中非俱乐部杯",
+        "1043": "非洲足球联赛",
+    },
+    "CONCACAF": {
+        "534": "加勒比俱乐部盾",
+        "772": "美墨联赛杯",
+        "856": "加勒比俱乐部锦标赛",
+        "885": "美墨冠军杯",
+        "1028": "中美洲俱乐部杯",
+    },
+    "OFC": {"27": "大洋洲冠军联赛", "1214": "大洋洲职业联赛"},
+    "AFC": {
+        "1089": "阿联酋卡塔尔超级盾",
+        "1123": "阿联酋卡塔尔超级杯",
+        "1129": "东盟俱乐部锦标赛",
+        "1132": "亚洲挑战联赛",
+        "1162": "海湾冠军联赛",
+    },
+    None: {"768": "阿拉伯俱乐部冠军杯", "1024": "欧美俱乐部挑战赛", "1186": "世俱杯附加赛"},
+}
+
+
+def _entries(item, code, name, **geography):
+    league, country = item["league"], item["country"]["name"]
+    if country != "World" or league["type"] != "Cup":
+        raise ValueError(f"{code} 在目录里不是国际赛事")
+    route = dict(
+        status="verified",
+        mode="import",
+        groups=["B"],
+        relevant=True,
+        daily=False,
+        backfill=True,
+        technical=False,
+        history_only=True,
+        **geography,
+        config=dict(
+            league=name,
+            api_name=league["name"],
+            api_country=country,
+            api_type=league["type"],
+            seasons_available=[],
+            catalogue_seasons=sorted({s["year"] for s in item["seasons"]}),
+        ),
+        access_status="unverified",
+    )
+    national = "identity_national" in geography
+    category = dict(
+        league=name,
+        category="national/men/senior/standard" if national else "club/men/senior/first",
+        status="proposed",
+    )
+    return route, category
+
+
+def generate(raw, registry, categories):
+    if hashlib.sha256(raw).hexdigest() != SHA256:
+        raise ValueError("T279 目录原件指纹不符")
+    index = {
+        str(row["league"]["id"]): (i, row) for i, row in enumerate(json.loads(raw)["response"])
+    }
+    wanted = [(code, name, {"identity_national": True}) for code, name in NATIONS.items()]
+    for federation, clubs in CLUBS.items():
+        geography = {"identity_confederation": federation} if federation else {}
+        wanted.extend((code, name, geography) for code, name in clubs.items())
+    routes = registry["providers"]["apif"]
+    taken = {row["config"]["league"]: code for code, row in routes.items()}
+    for code, name, geography in sorted(wanted, key=lambda row: int(row[0])):
+        i, item = index[code]
+        route, category = _entries(item, code, name, **geography)
+        proof = dict(path=CATALOGUE, sha256=SHA256, pointer=f"/response/{i}")
+        route["evidence"] = [
+            dict(
+                kind="apif_raw_catalogue",
+                **proof,
+                claim="目录核对赛事、国家、类型与赛季。访问权限另核。",
+            )
+        ]
+        category["evidence"] = [dict(**proof, claim="T279 国际赛事，成年男子类别待批。")]
+        if (
+            taken.setdefault(name, code) != code
+            or routes.setdefault(code, route) != route
+            or categories.setdefault(code, category) != category
+        ):
+            raise ValueError(f"{code} 已有其他登记或审批，不能覆盖")
+
+
+def main():
+    parser = argparse.ArgumentParser(description=__doc__)
+    parser.add_argument("archive", type=Path)
+    parser.add_argument("--registry", type=Path, default=REGISTRY_PATH)
+    parser.add_argument("--categories", type=Path, default=PATH)
+    options = parser.parse_args()
+    logging.basicConfig(level=logging.INFO, format="%(message)s")
+    registry = load_registry(options.registry)
+    categories = json.loads(options.categories.read_bytes())
+    senior = json.loads(SCOPE_PATH.read_bytes())["other_senior_competitions"]
+    if NATIONS.items() - senior.items():
+        raise ValueError("先把 20 个国家队赛事写进成年男子国家队赛事清单")
+    generate(options.archive.read_bytes(), registry, categories["competitions"])
+    for path, value in ((options.registry, registry), (options.categories, categories)):
+        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
+    load_categories(load_registry(options.registry), options.categories)
+    codes = sorted((*NATIONS, *(code for clubs in CLUBS.values() for code in clubs)), key=int)
+    count = sum(
+        2023 <= year <= 2027
+        for code in codes
+        for year in registry["providers"]["apif"][code]["config"]["catalogue_seasons"]
+    )
+    LOG.info("%d 个赛事、%d 季，leagues=%s", len(codes), count, ",".join(codes))
+
+
+if __name__ == "__main__":
+    main()
diff --git a/src/zucai/identity_cups.py b/src/zucai/identity_cups.py
index 453a0d2..920ad14 100644
--- a/src/zucai/identity_cups.py
+++ b/src/zucai/identity_cups.py
@@ -31,8 +31,15 @@ _NUMBERED = {
     "日联赛杯": (r"1st round - (\d+)", 30, True),
     "亚冠乙": (r"qualification round - (\d+)", 0, True),
     "解放者杯": (r"qualification round (\d+)", 0, False),
+    "南美杯": (r"qualification round (\d+)", 0, False),
+    "非洲冠军联赛": (r"regular season - (\d+)", 50, True),
+    "非洲联合会杯": (r"caf confederation cup - (\d+)", 50, True),
+    "大洋洲冠军联赛": (r"ofc champions league - (\d+)", 50, True),
 }
 _KNOCKOUT = {
+    "大洋洲冠军联赛": {"preliminary": 0},
+    "阿联酋卡塔尔超级杯": {"qatar - final": 206},
+    "中美洲俱乐部杯": {"play-in round": 100},
     "英锦标赛": {
         "sectional quarter-finals": 90,
         "sectional semi-finals": 91,
@@ -47,6 +54,13 @@ _KNOCKOUT = {
 }
 
 
+# Some pages name the stage alone. The third-place match is played by the two beaten semi-finalists.
+_GROUPS = frozenset({"group stage", "leaders group", "challengers group"})
+_THIRD_PLACE = frozenset(
+    {"3rd place final", "3rd place", "third place", "match for 3rd place", "third runner"}
+)
+
+
 def cup_stage(league, label):
     rank = _round_order(label)
     name = label.strip().lower() if label else ""
@@ -56,6 +70,10 @@ def cup_stage(league, label):
         pattern, base, group = _NUMBERED[league]
         if found := re.fullmatch(pattern, name):
             return base + int(found[1]), group
+    if name in _GROUPS:
+        return 50, True
+    if name in _THIRD_PLACE:
+        return 205, False
     return _KNOCKOUT.get(league, {}).get(name), False
 
 
diff --git a/src/zucai/nations.py b/src/zucai/nations.py
index a38e0ff..ae16da6 100644
--- a/src/zucai/nations.py
+++ b/src/zucai/nations.py
@@ -6,7 +6,7 @@ from collections import defaultdict
 from datetime import date, timedelta
 from functools import lru_cache
 
-from zucai.national_team_scope import senior_competitions
+from zucai.national_team_scope import classified_senior_leagues
 from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
 from zucai.sources.base import _atomic_write
 from zucai.sources.football_data import CONFIG_ROOT, read_json
@@ -124,7 +124,7 @@ def senior_approval_records():
         groups, {entry["canonical"] for entry in current_europe.values()}
     )
     verified, held = {}, {}
-    senior = set(senior_competitions().values())
+    senior = classified_senior_leagues()
     for key, entries in groups.items():
         entry = entries[0]
         scope = entry.get("binding_scope")
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index c26c079..09a7ab8 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -36,6 +36,7 @@ from zucai.predict.goal_pricing.absence_history import (
     TARGET_MODES,
     AbsenceHistory,
 )
+from zucai.predict.goal_pricing.learned_competitions import learn_only, without
 from zucai.predict.goal_pricing.model import (
     FULL_METRIC_PROFILE,
     LEGACY_METRIC_PROFILE,
@@ -1264,14 +1265,16 @@ class HistoryCorpus:
         extended_technical=False,
         metric_profile=LEGACY_METRIC_PROFILE,
     ):
-        """One representative label per verified component, known strictly before as_of."""
+        """One representative label per verified component, known strictly before as_of.
+
+        Only the full version reads the competitions registered with history_only.
+        """
         _check_policy(policy)
         earned_feature_names(extended=extended_technical, metric_profile=metric_profile)
         cutoff = utc(as_of)
         rows = self._known_results(cutoff)
         full_profile = metric_profile == FULL_METRIC_PROFILE
-        if full_profile:
-            rows = _full_training_rows(rows)
+        rows = _full_training_rows(rows) if full_profile else without(rows, learn_only())
         options = dict(extended_technical=extended_technical, metric_profile=metric_profile)
         observed = [self._statistics, self._events]
         observed += [self._full_statistics, self._full_coaches] if full_profile else [self._coaches]
@@ -1303,7 +1306,8 @@ class HistoryCorpus:
         """Select scored fixtures for a replay horizon without using their labels in targets."""
         _check_policy(policy)
         lower, upper = utc(since), utc(as_of)
-        rows = [row for row in self._known_results(upper) if row["kickoff_utc"] >= lower]
+        rows = without(self._known_results(upper), learn_only())
+        rows = [row for row in rows if row["kickoff_utc"] >= lower]
         for row in rows:
             self._add_technical(row, upper, policy)
         return rows
diff --git a/src/zucai/predict/goal_pricing/known_schedule.py b/src/zucai/predict/goal_pricing/known_schedule.py
index fa6c839..e073e42 100644
--- a/src/zucai/predict/goal_pricing/known_schedule.py
+++ b/src/zucai/predict/goal_pricing/known_schedule.py
@@ -16,6 +16,7 @@ from zucai.league_registry import load_registry
 from zucai.models import ApifFixtureIndex, MatchRound
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing.league_standings import league_round
+from zucai.predict.goal_pricing.learned_competitions import learn_only, without
 from zucai.predict.seasons import season_for
 
 _EIGHT_DAYS = pd.Timedelta(days=8)
@@ -43,6 +44,13 @@ _AUTUMN_CUPS = {"日联赛杯", "日天皇杯", "日本天皇杯"}
 _AUTUMN_START = utc("2026-07-01T00:00Z")
 
 
+def _cup_kind(entry):
+    """Cups between countries are filed like the ones the master table already lists."""
+    if entry.get("identity_national"):
+        return "national"
+    return "tournament" if entry["config"].get("api_country") == "World" else "cup"
+
+
 @cache
 def _competition_kinds():
     register = load_registry()
@@ -70,7 +78,7 @@ def _competition_kinds():
             and entry["status"] == "verified"
             and config.get("api_type") == "Cup"
         ):
-            kinds.setdefault(config["league"], "cup")
+            kinds.setdefault(config["league"], _cup_kind(entry))
         elif entry["status"] == "verified" and config["league"] in {"丹超", "中超"}:
             kinds.setdefault(config["league"], "league")
     kinds.update({league: "uefa" for league in _UEFA})
@@ -255,7 +263,7 @@ class _Fixture:
 
 def _schedule_groups(fixtures, rounds, names):
     pairs = defaultdict(list)
-    for row in fixtures.values() if isinstance(fixtures, Mapping) else fixtures:
+    for row in fixtures:
         label = row.get("round_name") or rounds.get(row["match_id"])
         kickoff, checked = utc(row["kickoff_utc"]), row.get("result_checked_utc")
         f = _Fixture(
@@ -348,7 +356,10 @@ class MotivationSchedule:
         self._autumn_cups = {self.competition(name) for name in _AUTUMN_CUPS}
         self._stored_editions = full_profile
         self._unknown_kind = "unknown" if full_profile else "other"
-        canonical, self._aliases = _schedule_groups(fixtures, rounds or {}, self._competition_names)
+        rows = fixtures.values() if isinstance(fixtures, Mapping) else fixtures
+        if not full_profile:
+            rows = without(rows, learn_only())
+        canonical, self._aliases = _schedule_groups(rows, rounds or {}, self._competition_names)
         members = _season_members(canonical, zones)
         seen, paired = defaultdict(set), set()
         approved = []
diff --git a/src/zucai/predict/goal_pricing/learned_competitions.py b/src/zucai/predict/goal_pricing/learned_competitions.py
new file mode 100644
index 0000000..cb3b930
--- /dev/null
+++ b/src/zucai/predict/goal_pricing/learned_competitions.py
@@ -0,0 +1,28 @@
+"""Competitions imported for their old results alone: who learns from them, who is asked."""
+
+from functools import cache
+
+from zucai.league_registry import load_registry
+
+
+@cache
+def learn_only():
+    """Registered with ``history_only``. Only the full version reads them and no replay asks.
+
+    The older versions rate every league alike, so thousands of old matches from lower leagues
+    would make their forecasts worse. Importing them has to move none of those numbers.
+    """
+    routes = load_registry()["providers"]["apif"].values()
+    return frozenset(route["config"]["league"] for route in routes if route.get("history_only"))
+
+
+def without(rows, leagues):
+    """Leave out what API-Football alone reports about these leagues. A match on sale stays."""
+    if not leagues:
+        return rows
+    return [
+        row
+        for row in rows
+        if row["league"] not in leagues
+        or any(not key.startswith("apif:") for key in row.get("member_ids", (row["match_id"],)))
+    ]
diff --git a/src/zucai/predict/goal_pricing/same_level_form.py b/src/zucai/predict/goal_pricing/same_level_form.py
index 0854cca..9de9acc 100644
--- a/src/zucai/predict/goal_pricing/same_level_form.py
+++ b/src/zucai/predict/goal_pricing/same_level_form.py
@@ -64,10 +64,14 @@ def _competition_kinds():
     for code, entry in registry["providers"]["apif"].items():
         if not entry.get("history_only") or entry["status"] != "verified":
             continue
-        if categories.get(code, {}).get("category") == "club/men/senior/first":
-            config = entry["config"]
-            if config["api_type"] in {"League", "Cup"}:
-                kinds.setdefault(config["league"], config["api_type"].lower())
+        config = entry["config"]
+        # Cups between countries stay with "other", like the ones the master table lists.
+        if (
+            categories.get(code, {}).get("category") == "club/men/senior/first"
+            and config["api_type"] in {"League", "Cup"}
+            and config.get("api_country") != "World"
+        ):
+            kinds.setdefault(config["league"], config["api_type"].lower())
     return kinds
 
 
diff --git a/src/zucai/sources/apif_national_identity.py b/src/zucai/sources/apif_national_identity.py
index 59ec0f3..cd25763 100644
--- a/src/zucai/sources/apif_national_identity.py
+++ b/src/zucai/sources/apif_national_identity.py
@@ -10,7 +10,6 @@ from zucai.national_team_scope import (
     RENAMED_NATIONAL_PREFIX,
     classified_senior_competitions,
     jc_national_competitions,
-    senior_competitions,
 )
 from zucai.nations import (
     LEAGUE,
@@ -21,7 +20,7 @@ from zucai.nations import (
 )
 from zucai.sources.teams import normalize_team
 
-TARGET_CODES = (1, 4, 10, 32, 960, 1222)
+TARGET_CODES = (1, 4, 10, 32, 849, 913, 960, 1222)
 CATEGORY = SENIOR_CATEGORY
 
 
@@ -81,7 +80,7 @@ def scoped_national_aliases(aliases, source_sha, *, decisions=None):
     }
     if not origins and not direct:
         return new_senior_aliases(aliases, decisions=decisions)
-    senior = senior_competitions()
+    senior = classified_senior_competitions()
     effective = dict(aliases)
     bindings = set()
     for code in TARGET_CODES:
diff --git a/tests/test_t197_domestic_leagues.py b/tests/test_t197_domestic_leagues.py
index d8508de..bda0a3d 100644
--- a/tests/test_t197_domestic_leagues.py
+++ b/tests/test_t197_domestic_leagues.py
@@ -35,7 +35,7 @@ def registered():
     return {
         code: entry
         for code, entry in load_registry()["providers"]["apif"].items()
-        if entry.get("history_only")
+        if entry.get("history_only") and entry["config"]["api_country"] != "World"
     }
 
 
diff --git a/tests/test_t237_cup_identity.py b/tests/test_t237_cup_identity.py
index cb17c93..93281ae 100644
--- a/tests/test_t237_cup_identity.py
+++ b/tests/test_t237_cup_identity.py
@@ -47,6 +47,27 @@ def test_identity_only_rounds(league, label, rank, group):
     assert cup_stage("英锦标赛", "Group Stage - 10") == (60, True)
 
 
+@pytest.mark.parametrize(
+    ("league", "label", "stage"),
+    [
+        ("南美杯", "Qualification Round 1", (1, False)),
+        ("非洲冠军联赛", "Regular season - 6", (56, True)),
+        ("非洲联合会杯", "Caf Confederation Cup - 6", (56, True)),
+        ("大洋洲冠军联赛", "Ofc Champions League - 3", (53, True)),
+        ("大洋洲冠军联赛", "Preliminary", (0, False)),
+        ("阿联酋卡塔尔超级杯", "Qatar - Final", (206, False)),
+        ("中美洲俱乐部杯", "Play-In Round", (100, False)),
+        ("美墨联赛杯", "Group Stage", (50, True)),
+        ("大洋洲职业联赛", "Leaders Group", (50, True)),
+        ("美墨联赛杯", "Third place", (205, False)),
+    ],
+)
+def test_rounds_of_the_competitions_between_countries(league, label, stage):
+    from zucai.identity_cups import cup_stage
+
+    assert cup_stage(league, label) == stage
+
+
 def _game(offset, label, **kwargs):
     return apif.game(
         **(
diff --git a/tests/test_t272_world_season_pages.py b/tests/test_t272_world_season_pages.py
index 3a0ab8b..12f9fc7 100644
--- a/tests/test_t272_world_season_pages.py
+++ b/tests/test_t272_world_season_pages.py
@@ -24,17 +24,8 @@ from zucai import cloud_season_pages_probe as probe
 from zucai.cloud_feeds import MANIFEST
 
 
-def test_approved_list_matches_appendix_one():
-    entries = json.loads((ROOT / "data/api_football/world_season_pages.json").read_bytes())
-    assert len(entries) == len({row["league_id"] for row in entries}) == 42
-    assert sum(len(row["seasons"]) for row in entries) == 107
-    assert all(row["seasons"] == sorted(set(row["seasons"])) for row in entries)
-    assert 2026 in next(r["seasons"] for r in entries if r["league_id"] == 11)
-    draft = json.dumps(entries, ensure_ascii=False, indent=2).encode()
-    assert (
-        sha256(draft).hexdigest()
-        == "8d5af4cf3ea906fa0aa3e423410235c0000485529d2127473d972c7f78b4b739"
-    )
+def test_nothing_is_left_on_the_list_once_t279_registered_all_42():
+    assert json.loads((ROOT / "data/api_football/world_season_pages.json").read_bytes()) == []
 
 
 def listed(*years, code=9001):
diff --git a/tests/test_t279_international_competitions.py b/tests/test_t279_international_competitions.py
new file mode 100644
index 0000000..3424643
--- /dev/null
+++ b/tests/test_t279_international_competitions.py
@@ -0,0 +1,219 @@
+"""T279 step one: 42 competitions between countries; the full version alone learns. Offline."""
+
+import hashlib
+import json
+from collections import Counter
+
+import pandas as pd
+import pytest
+
+from test_t142_history import KICKOFF, _fixture
+from test_t142_history import db_session as db_session
+from test_t156_national_identity import approvals as approvals
+from zucai import nations
+from zucai.identity_categories import load_categories
+from zucai.league_registry import load_registry
+from zucai.national_team_scope import classified_senior_competitions, senior_competitions
+from zucai.predict.goal_pricing import history, known_schedule, same_level_form
+from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
+from zucai.predict.goal_pricing.learned_competitions import learn_only
+from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LEGACY_METRIC_PROFILE
+from zucai.predict.seasons import season_bounds, season_for
+from zucai.result_source_links import record_result_link
+from zucai.sources import apif_scoped_reconcile as scoped
+from zucai.sources.apif_national_identity import scoped_national_aliases
+from zucai.stats_scope import CATALOGUE_PATH, TECHNICAL_LEAGUES
+
+DAY = pd.Timedelta(days=1)
+LATER = KICKOFF + 60 * DAY
+FULL = dict(extended_technical=True, metric_profile=FULL_METRIC_PROFILE)
+
+
+@pytest.fixture(scope="module")
+def registered():
+    return {
+        code: entry
+        for code, entry in load_registry()["providers"]["apif"].items()
+        if entry.get("history_only") and entry["config"]["api_country"] == "World"
+    }
+
+
+def test_42_competitions_between_countries_wait_for_their_category(registered):
+    categories, senior = load_categories(load_registry()), classified_senior_competitions()
+    nations_only = {code for code, entry in registered.items() if entry.get("identity_national")}
+    assert (len(registered), len(nations_only)) == (42, 20)
+    ids = ",".join(sorted(registered, key=int))
+    assert (
+        hashlib.sha256(ids.encode()).hexdigest()
+        == "3bf066b30e0658ae6b4b822e8847f20ab0f3097850cca4949110059ce9402acd"
+    )
+    assert (
+        sum(y >= 2023 for e in registered.values() for y in e["config"]["catalogue_seasons"]) == 108
+    )
+    for code, entry in registered.items():
+        config, national = entry["config"], code in nations_only
+        assert (entry["status"], entry["mode"], entry["groups"]) == ("verified", "import", ["B"])
+        assert entry["backfill"] and not entry["daily"]
+        assert entry["technical"] is False and int(code) not in TECHNICAL_LEAGUES
+        assert config["api_type"] == "Cup"
+        assert categories[code]["status"] == "proposed"
+        assert categories[code]["category"] == (
+            "national/men/senior/standard" if national else "club/men/senior/first"
+        )
+        assert (senior.get(int(code)) == config["league"]) is national
+        assert int(code) not in senior_competitions()
+    federations = Counter(
+        entry.get("identity_confederation")
+        for code, entry in registered.items()
+        if code not in nations_only
+    )
+    assert federations == {"AFC": 5, "CAF": 5, "CONCACAF": 5, "CONMEBOL": 2, "OFC": 2, None: 3}
+
+
+def test_their_names_are_not_used_by_anything_else(registered):
+    registry = load_registry()
+    names = Counter(
+        entry["config"]["league"]
+        for routes in registry["providers"].values()
+        for entry in routes.values()
+    )
+    names.update({row["project_name"] for row in registry["competitions"]})
+    assert all(names[entry["config"]["league"]] == 1 for entry in registered.values())
+
+
+def test_they_are_filed_like_the_old_competitions_of_the_same_sort(registered):
+    schedule_kinds = known_schedule._verified_competitions()[0]
+    for entry in registered.values():
+        old = "世预赛亚洲区" if entry.get("identity_national") else "解放者杯"
+        league = entry["config"]["league"]
+        assert schedule_kinds[league] == schedule_kinds[old]
+        assert same_level_form.competition_kind(league) == same_level_form.competition_kind(old)
+    # Cups inside one country keep their own kind.
+    assert schedule_kinds["比利时杯"] == same_level_form.competition_kind("比利时杯") == "cup"
+
+
+def test_every_season_of_theirs_can_be_told_apart(registered):
+    windows = json.loads(CATALOGUE_PATH.read_bytes())["season_windows"]
+    for code, entry in registered.items():
+        league = entry["config"]["league"]
+        for year in map(str, entry["config"]["catalogue_seasons"]):
+            low, high = season_bounds(year, league)
+            last = high - pd.Timedelta(nanoseconds=1)
+            assert season_for(low, league) == season_for(last, league) == year
+            if year in windows[code]:
+                assert low == pd.Timestamp(windows[code][year][0], tz="UTC")
+
+
+def _ids(rows):
+    return [row["match_id"] for row in rows]
+
+
+# 英乙 and 比利时杯 are two of the 241 domestic competitions of T197-2: the same rule.
+LEARNED = ["南美杯", "泰王杯", "英乙", "比利时杯"]
+
+
+def test_all_283_follow_one_rule(registered):
+    assert len(learn_only()) == 241 + 42
+    international = {entry["config"]["league"] for entry in registered.values()}
+    assert international | set(LEARNED) <= learn_only()
+    assert learn_only().isdisjoint({"英冠", "解放者杯", "欧国联", "友谊赛"})
+
+
+@pytest.mark.parametrize("league", LEARNED)
+def test_only_the_full_version_learns_from_them(db_session, league):
+    _fixture(db_session, "apif:1", league="解放者杯")
+    _fixture(db_session, "apif:2", KICKOFF + 7 * DAY, league=league)
+    # A match on sale is a forecast somebody gets, so every version keeps learning from it.
+    _fixture(db_session, "jc:3", KICKOFF + 14 * DAY, league=league)
+    corpus = history.HistoryCorpus(db_session)
+    for source in (corpus, corpus.truncated(LATER)):
+        assert _ids(source.view(LATER)) == ["apif:1", "jc:3"]
+        assert _ids(source.view(LATER, **FULL)) == ["apif:1", "apif:2", "jc:3"]
+
+
+def test_no_replay_asks_about_competitions_nobody_gets_a_forecast_for(db_session):
+    _fixture(db_session, "apif:1", league="解放者杯")
+    _fixture(db_session, "apif:2", KICKOFF + 7 * DAY, league="英乙")
+    _fixture(db_session, "apif:3", KICKOFF + 14 * DAY, league="南美杯")
+    _fixture(db_session, "jc:4", KICKOFF + 21 * DAY, league="南美杯")
+    corpus = history.HistoryCorpus(db_session)
+    assert _ids(corpus.matches(KICKOFF, LATER)) == ["apif:1", "jc:4"]
+
+
+def test_match_on_sale_keeps_the_result_its_provider_copy_brings(db_session):
+    provider = _fixture(db_session, "apif:1", league="南美杯")
+    sold = _fixture(db_session, "jc:2", league="南美杯")
+    record_result_link(db_session, provider, sold, KICKOFF + pd.Timedelta(hours=4))
+    corpus = history.HistoryCorpus(db_session)
+    for rows in (corpus.view(LATER), corpus.matches(KICKOFF, LATER)):
+        [row] = rows
+        assert set(row["member_ids"]) == {"apif:1", "jc:2"}
+
+
+@pytest.mark.parametrize("league", LEARNED)
+def test_importing_them_moves_nothing_the_older_versions_read(db_session, league):
+    _fixture(db_session, "apif:1", league="解放者杯")
+    target = dict(match_id="jc:9", league="解放者杯", kickoff_utc=LATER, home_id=11, away_id=12)
+
+    def read(profile):
+        corpus = history.HistoryCorpus(db_session)
+        full = profile == FULL_METRIC_PROFILE
+        rows = corpus.view(LATER, metric_profile=profile, extended_technical=full)
+        [asked] = corpus.targets(LATER, [target], metric_profile=profile)
+        return repr(rows), asked["home_context"]
+
+    legacy, full = read(LEGACY_METRIC_PROFILE), read(FULL_METRIC_PROFILE)
+    _fixture(db_session, "apif:2", LATER - 3 * DAY, league=league)
+    assert read(LEGACY_METRIC_PROFILE) == legacy
+    rows, context = read(FULL_METRIC_PROFILE)
+    assert "apif:2" in rows and "apif:2" not in full[0]
+    assert (context["rest_days"], context["recent14"]) == (3, 1)
+    assert (full[1]["rest_days"], full[1]["recent14"]) == (60, 0)
+
+
+@pytest.mark.parametrize(
+    ("league", "label", "kind"),
+    [("南美杯", "Group Stage - 1", "other"), ("比利时杯", "Quarter-finals", "cup")],
+)
+def test_next_match_there_is_known_to_the_full_version_alone(league, label, kind):
+    def game(key, day, home, away, league, label):
+        return dict(
+            match_id=key,
+            kickoff_utc=KICKOFF + day * DAY,
+            league=league,
+            home_id=home,
+            away_id=away,
+            round_name=label,
+        )
+
+    now = game("jc:1", 0, 11, 12, "巴甲", "Regular Season - 20")
+    following = game("apif:2", 3, 11, 13, league, label)
+
+    def known(row, *, full):
+        schedule = MotivationSchedule((now, row), {}, full_profile=full)
+        return schedule.next_match(now, "home", KICKOFF - DAY)
+
+    seen = known(following, full=True)
+    assert (seen["match_id"], seen["kind"], seen["days"]) == ("apif:2", kind, 3)
+    assert known(following, full=False) is None
+    # Once it is on sale the older versions see it as well.
+    assert known(dict(following, match_id="jc:2"), full=False)["match_id"] == "jc:2"
+
+
+@pytest.mark.committed_team_aliases
+def test_approval_may_name_them_so_the_nation_is_not_stored_twice(approvals):
+    """Without it a nation gets a provisional second team in each of the 20."""
+    approvals[0]["binding_scope"]["leagues"].append("泰王杯")
+    approvals[1]["binding_scope"]["leagues"].append("南美杯")
+    accepted, held = nations.senior_approval_records()
+    assert set(accepted) == {approvals[0]["provider_team_id"]}
+    assert set(held) == {approvals[1]["provider_team_id"]}
+    aliases = json.loads(scoped.ALIASES.read_bytes())
+    _, bindings = scoped_national_aliases(aliases, "0" * 64)
+    assert ("泰王杯", approvals[0]["provider_team_id"]) in bindings
+    assert not {league for league, _ in bindings} & {"波罗的海杯", "欧美杯"}
+    # The table of European teams may name the two that Europeans play in.
+    key, entry = next(iter(aliases["欧国联"].items()))
+    entry["binding_scope"]["leagues"] += ["波罗的海杯", "欧美杯"]
+    _, wider = scoped_national_aliases(aliases, "0" * 64)
+    assert wider - bindings == {("波罗的海杯", key), ("欧美杯", key)}
diff --git a/tests/test_t65_daily_scope.py b/tests/test_t65_daily_scope.py
index de87866..bcff3ea 100644
--- a/tests/test_t65_daily_scope.py
+++ b/tests/test_t65_daily_scope.py
@@ -90,7 +90,7 @@ def test_reviewed_history_routes_do_not_enter_the_daily_request_plan():
     assert daily_codes("apif") == DAILY_CODES + OPENED_CODES
     backfill = provider_entries("apif", purpose="backfill")
     history = {k for k, v in backfill.items() if v.get("history_only")}
-    assert len(history) == 241 and not history.intersection(DAILY_CODES + NEW_CODES)
+    assert len(history) == 241 + 42 and not history.intersection(DAILY_CODES + NEW_CODES)
     assert backfill.keys() - history == set(DAILY_CODES + NEW_CODES)
     for purpose in ("daily", "backfill"):
         assert not PENDING_CODES & provider_entries("apif", purpose=purpose).keys()
diff --git a/tests/test_t65_reviewed_routes.py b/tests/test_t65_reviewed_routes.py
index 6ce7d4c..c8e88c4 100644
--- a/tests/test_t65_reviewed_routes.py
+++ b/tests/test_t65_reviewed_routes.py
@@ -70,7 +70,7 @@ def test_reviewed_ids_enter_only_backfill_without_inventing_access():
     for purpose, added in (("daily", OPENED_IDS), ("backfill", APPROVED_IDS)):
         routes = provider_entries("apif", purpose=purpose)
         history = {k for k, v in routes.items() if v.get("history_only")}
-        assert len(history) == (241 if purpose == "backfill" else 0)
+        assert len(history) == (241 + 42 if purpose == "backfill" else 0)
         assert routes.keys() - legacy.keys() == added | history
         assert not (UNREVIEWED_IDS | INDEX_ONLY_IDS) & routes.keys()
     assert APPROVED_IDS & set(daily_codes("apif")) == OPENED_IDS
````

## 附三：PR 乙的参考改法

贴在「主干 `536666b1`＋附二＋#640 的头 `53c44907`」上（那棵树是 `08b48454a39814e58f4cfaa584787de45390e729`），出来的树是 `aa8f7993680128045374cbca8d3b8653cf043132`。补丁 SHA-256 `7e2e6c0259480ed7b1eed339b3fb17b3d85750b6c3c9219a785d09594b776c39`。#640 真进主干的时候要是又改过，以主干为准，照范围乙改。

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index d217b1c..aba2749 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -3691,6 +3691,10 @@ dates 模式逐份读取各日期原件自己的 sidecar 抓取时间；均作
 除了原有的国家队赛事，登记类别以 `national/` 开头的赛事也算。恰好一半仍按 `shrink`。
 如果一家俱乐部在截点前只看得到一场国际友谊赛，这一场就占了全部，暂按国家队算。联赛记录补进来后按同一规则重判。
 
+T279 再加两个开关，`extra_nations` 管补进来的国家队赛事，`extra_clubs` 管补进来的俱乐部国际赛事，默认都学，由选参窗口挑选。
+关掉一个，这一组的比赛就不进学习用的历史，竞彩也卖的照留，赛程表照旧。选参时按读到的历史分组，算完一组再读下一组。
+T197-2 的国内赛事没有开关，新模型一直学。
+
 无论是否启用分层，升降级附加赛都参与两队攻防强弱的拟合，进球水平和主场优势另记一栏。
 预测这类比赛时仍用原联赛的水平，正式预测的赛事名单中不加这一栏。
 
@@ -3928,7 +3932,7 @@ T261-1 读取历史时，首发名单和球员统计按接口比赛编号分别
 
 完整版修正层沿用所选半衰期、换帅与换季折扣。教练证据不足为未知，单列指示并不降权。
 杯赛归类同时接受登记赛事的全名与库存简称，未知分类及缺轮次单列。选参按原窗口，只为完整版加 1095 和 1460 天候选，
-以及联赛水平分层、主场往平均收、开放程度往平均收和国家队自己的宽度。
+以及联赛水平分层、主场往平均收、开放程度往平均收、国家队自己的宽度，和 T279 的两个开关。
 国家队宽度从 0.6 起步，比较 0、0.4、0.6、0.8 四档。关闭比最佳开启档的每场比分损失低超过 0.0005 才关，选到 0.4 或 0.8 记为顶边。
 最终报告记录数据提交及前提证据，在选参窗逐项对比覆盖和用／不用的四种得分。旧版路径保留既有默认参数和特征口径。
 
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index 09a7ab8..9b68780 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -1264,17 +1264,20 @@ class HistoryCorpus:
         with_schedule=True,
         extended_technical=False,
         metric_profile=LEGACY_METRIC_PROFILE,
+        left_out=frozenset(),
     ):
         """One representative label per verified component, known strictly before as_of.
 
-        Only the full version reads the competitions registered with history_only.
+        Only the full version reads the competitions registered with history_only. It does
+        without the leagues in left_out.
         """
         _check_policy(policy)
         earned_feature_names(extended=extended_technical, metric_profile=metric_profile)
         cutoff = utc(as_of)
-        rows = self._known_results(cutoff)
         full_profile = metric_profile == FULL_METRIC_PROFILE
-        rows = _full_training_rows(rows) if full_profile else without(rows, learn_only())
+        rows = without(self._known_results(cutoff), left_out if full_profile else learn_only())
+        if full_profile:
+            rows = _full_training_rows(rows)
         options = dict(extended_technical=extended_technical, metric_profile=metric_profile)
         observed = [self._statistics, self._events]
         observed += [self._full_statistics, self._full_coaches] if full_profile else [self._coaches]
diff --git a/src/zucai/predict/goal_pricing/learned_competitions.py b/src/zucai/predict/goal_pricing/learned_competitions.py
index cb3b930..24be585 100644
--- a/src/zucai/predict/goal_pricing/learned_competitions.py
+++ b/src/zucai/predict/goal_pricing/learned_competitions.py
@@ -5,6 +5,12 @@ from functools import cache
 from zucai.league_registry import load_registry
 
 
+@cache
+def _routes():
+    routes = load_registry()["providers"]["apif"].values()
+    return tuple(route for route in routes if route.get("history_only"))
+
+
 @cache
 def learn_only():
     """Registered with ``history_only``. Only the full version reads them and no replay asks.
@@ -12,8 +18,29 @@ def learn_only():
     The older versions rate every league alike, so thousands of old matches from lower leagues
     would make their forecasts worse. Importing them has to move none of those numbers.
     """
-    routes = load_registry()["providers"]["apif"].values()
-    return frozenset(route["config"]["league"] for route in routes if route.get("history_only"))
+    return frozenset(route["config"]["league"] for route in _routes())
+
+
+@cache
+def extra_competitions():
+    """Those between countries (T279), under the switch the exam turns. Domestic ones stay on."""
+    extra = {"extra_nations": set(), "extra_clubs": set()}
+    for route in _routes():
+        if route["config"]["api_country"] == "World":
+            switch = "extra_nations" if route.get("identity_national") else "extra_clubs"
+            extra[switch].add(route["config"]["league"])
+    return {switch: frozenset(leagues) for switch, leagues in extra.items()}
+
+
+def switched_off(parameters):
+    """The competitions one configuration of the full version does without."""
+    return frozenset().union(
+        *(
+            leagues
+            for switch, leagues in extra_competitions().items()
+            if not getattr(parameters, switch, True)
+        )
+    )
 
 
 def without(rows, leagues):
diff --git a/src/zucai/predict/goal_pricing/model.py b/src/zucai/predict/goal_pricing/model.py
index 1335b55..84938d2 100644
--- a/src/zucai/predict/goal_pricing/model.py
+++ b/src/zucai/predict/goal_pricing/model.py
@@ -79,6 +79,9 @@ class LevelParameters(Parameters):
     National sides get a width of their own in place of shrink: they lie much further apart
     than clubs and play far fewer matches. Zero gives them the same width as the clubs.
 
+    The last two say whether to learn from the competitions between countries added by T279,
+    those of national sides and those of clubs.
+
     The formal model keeps the five fields above, so its files and numbers stay as they are.
     """
 
@@ -86,13 +89,16 @@ class LevelParameters(Parameters):
     home_sd: float = 0.1
     open_sd: float = 0.1
     national_sd: float = 0.6
+    extra_nations: bool = True
+    extra_clubs: bool = True
 
     def __post_init__(self):
         super().__post_init__()
         widths = (self.level_sd, self.home_sd, self.open_sd, self.national_sd)
+        switches = (self.extra_nations, self.extra_clubs)
         if any(
             not isinstance(w, Real) or isinstance(w, bool) or not 0 <= w < np.inf for w in widths
-        ):
+        ) or any(type(switch) is not bool for switch in switches):
             raise ValueError("进球定价参数无效")
 
 
diff --git a/src/zucai/predict/goal_pricing/t164_context.py b/src/zucai/predict/goal_pricing/t164_context.py
index 2873faa..697b54a 100644
--- a/src/zucai/predict/goal_pricing/t164_context.py
+++ b/src/zucai/predict/goal_pricing/t164_context.py
@@ -14,6 +14,7 @@ from zucai.predict.base import utc
 from zucai.predict.goal_pricing.absence_history import BACKFILL_SOURCES
 from zucai.predict.goal_pricing.daily import _target_absences
 from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
+from zucai.predict.goal_pricing.learned_competitions import switched_off
 from zucai.predict.goal_pricing.model import (
     _EXTRA_TEAM_FEATURES,
     FULL_METRIC_PROFILE,
@@ -27,10 +28,14 @@ _SIDES = ("home", "away")
 _INCLUSIVE = pd.Timedelta(nanoseconds=1)
 
 
-def full_history(corpus, cutoff, *, neutral_venues, captured_training_only=False):
+def full_history(
+    corpus, cutoff, *, neutral_venues, captured_training_only=False, left_out=frozenset()
+):
     """Use T148 training availability, with a pregame-only comparison arm."""
     cutoff = utc(cutoff)
-    rows = corpus.view(cutoff, extended_technical=True, metric_profile=FULL_METRIC_PROFILE)
+    rows = corpus.view(
+        cutoff, extended_technical=True, metric_profile=FULL_METRIC_PROFILE, left_out=left_out
+    )
     for row in rows:
         for side in _SIDES:
             key = f"{side}_absence"
@@ -473,7 +478,11 @@ def prepare_fold(
     if full_metrics:
         venues = neutral_venues if neutral_venues is not None else NeutralVenues.read()
         history = full_history(
-            corpus, cutoff, neutral_venues=venues, captured_training_only=captured_training_only
+            corpus,
+            cutoff,
+            neutral_venues=venues,
+            captured_training_only=captured_training_only,
+            left_out=switched_off(parameters),
         )
     else:
         venues = None
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 9d7e4a6..9b80a45 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -50,6 +50,7 @@ from zucai.predict.goal_pricing.league_standings import (
     ZONES_PATH,
     read_league_zones,
 )
+from zucai.predict.goal_pricing.learned_competitions import switched_off
 from zucai.predict.goal_pricing.model import (
     FULL_METRIC_PROFILE,
     LEGACY_METRIC_PROFILE,
@@ -783,11 +784,21 @@ class Replay:
         return self.executor.map(_fold_job, repeat(method), repeat(args), folds)
 
     def _base_week(self, week, params):
+        scores = {}
+        for left_out in dict.fromkeys(map(switched_off, params)):
+            # Every group reads a history of its own. Two of them never sit in memory at once.
+            group = [each for each in params if switched_off(each) == left_out]
+            scores.update(zip(group, self._base_scores(week, group, left_out), strict=True))
+        return [scores[each] for each in params]
+
+    def _base_scores(self, week, params, left_out):
         cutoff, batch = week
         if self.metric_profile == FULL_METRIC_PROFILE:
             from zucai.predict.goal_pricing.t164_context import full_history, full_targets
 
-            rows = full_history(self.corpus, cutoff, neutral_venues=self.neutral_venues)
+            rows = full_history(
+                self.corpus, cutoff, neutral_venues=self.neutral_venues, left_out=left_out
+            )
             targets = full_targets(
                 self.corpus, cutoff, batch, history=rows, neutral_venues=self.neutral_venues
             )
diff --git a/src/zucai/predict/goal_pricing/t164_report.py b/src/zucai/predict/goal_pricing/t164_report.py
index ef5eb60..f8a39b1 100644
--- a/src/zucai/predict/goal_pricing/t164_report.py
+++ b/src/zucai/predict/goal_pricing/t164_report.py
@@ -3,13 +3,14 @@
 import argparse
 import json
 from collections import defaultdict
+from dataclasses import fields
 from datetime import timedelta
 from math import fsum
 from pathlib import Path
 
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing.evaluation import BOOTSTRAP, BUCKETS, _paired, actual_buckets
-from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
+from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters
 from zucai.predict.goal_pricing.t150_report import absence_summary, render_absences
 from zucai.predict.goal_pricing.t157_replay import MARKET_NAMES, _comparison, _measure
 from zucai.predict.goal_pricing.t164_selection import FRESH_START, HOLDOUT_START, VARIANTS
@@ -421,7 +422,8 @@ def render(summary, manifest):
         "",
         f"只用选参窗口挑出 `{primary}`。选定文件 SHA256 `{manifest['selection_sha256']}`。",
         (
-            "`t164-base` 用完整球队指标计算应得进球，并重新选长期实力的九个参数。"
+            "`t164-base` 用完整球队指标计算应得进球，"
+            f"并重新选长期实力的 {len(fields(LevelParameters))} 个参数。"
             "近况窗口与球员分量从两个完整版候选开始计入。"
             if manifest.get("metric_profile") == FULL_METRIC_PROFILE
             else "`t164-base` 沿用 t148-v1 的计算，只重新选长期实力的五个参数。"
diff --git a/src/zucai/predict/goal_pricing/t164_selection.py b/src/zucai/predict/goal_pricing/t164_selection.py
index 6955bf5..c50c57a 100644
--- a/src/zucai/predict/goal_pricing/t164_selection.py
+++ b/src/zucai/predict/goal_pricing/t164_selection.py
@@ -21,6 +21,8 @@ FULL_BASE_COORDINATES = (
     ("home_sd", (0.0, 0.05, 0.1, 0.2)),
     ("open_sd", (0.0, 0.05, 0.1, 0.15)),
     ("national_sd", (0.0, 0.4, 0.6, 0.8)),
+    ("extra_nations", (True, False)),
+    ("extra_clubs", (True, False)),
 )
 
 # Each coordinate is evaluated on the same selection matches and frozen once.
diff --git a/src/zucai/predict/goal_pricing/t182_selection_audit.py b/src/zucai/predict/goal_pricing/t182_selection_audit.py
index 03ece87..28d919a 100644
--- a/src/zucai/predict/goal_pricing/t182_selection_audit.py
+++ b/src/zucai/predict/goal_pricing/t182_selection_audit.py
@@ -4,6 +4,7 @@ from dataclasses import dataclass, replace
 
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing.absence_history import BACKFILL_SOURCES
+from zucai.predict.goal_pricing.learned_competitions import extra_competitions
 from zucai.predict.goal_pricing.model import (
     Parameters,
     _known_coach_changes,
@@ -34,6 +35,8 @@ _MISSING_EVIDENCE = {
     "home_sd": "缺截点前可用的历史赛果",
     "open_sd": "缺截点前可用的历史赛果",
     "national_sd": "不是国家队的比赛，或缺截点前可用的历史赛果",
+    "extra_nations": "两队都没在新补的国家队赛事里踢过",
+    "extra_clubs": "两队都没在新补的俱乐部国际赛事里踢过",
     "half_life": "缺截点前可用的历史赛果",
     "roster": "缺至少三场看得清的首发，没法猜",
     "on_pitch": "缺至少三场看得清的首发，没法和近来比",
@@ -159,6 +162,14 @@ def comparison_plan(parameters, trial, base_trials, *, neutral_empty):
             replace(chosen, parameters=replace(parameters, **{key: off})),
             active != off,
         )
+    for key, label in (
+        ("extra_nations", "新补的国家队赛事"),
+        ("extra_clubs", "新补的俱乐部国际赛事"),
+    ):
+        use, without = (
+            replace(chosen, parameters=replace(parameters, **{key: read})) for read in (True, False)
+        )
+        result[key] = Comparison(label, use, without, getattr(parameters, key))
     if trial.personnel_mode == "expected":
         for item, label in _EXTRA_LABELS.items():
             pair = [
@@ -199,6 +210,14 @@ def _training_coverage(history, cutoff):
     return clubs, previous_season, backfilled_absences, changed_teams
 
 
+def _seen_in_extras(history):
+    """Teams with a match in the competitions T279 added, under the switch that reads them."""
+    return {
+        switch: {row[f"{side}_id"] for row in history if row["league"] in leagues for side in SIDES}
+        for switch, leagues in extra_competitions().items()
+    }
+
+
 def _availability(target, inputs, training, neutral_venues):
     teams = {target[f"{side}_id"] for side in SIDES}
     clubs, previous_season, backfilled_absences, changed_teams = training
@@ -269,6 +288,7 @@ def measure_arms(prepare, batch, arms, neutral_venues, *, training_absence_count
         context = prepare(group[0])
         targets = context.targets(batch)
         training = _training_coverage(context.history, context.cutoff)
+        seen = _seen_in_extras(context.history)
         for arm in group:
             predictions = context.fold.predict(arm.trial, targets)
             if training_absence_counts is not None and arm in training_absence_counts:
@@ -278,13 +298,10 @@ def measure_arms(prepare, batch, arms, neutral_venues, *, training_absence_count
             evidence = []
             for target, prediction in zip(targets, predictions, strict=True):
                 inputs = prediction["t164_inputs"]
-                evidence.append(
-                    (
-                        prediction["probabilities"],
-                        _availability(target, inputs, training, neutral_venues),
-                        inputs["personnel"],
-                    )
-                )
+                sides = {target[f"{side}_id"] for side in SIDES}
+                covered = _availability(target, inputs, training, neutral_venues)
+                covered |= {switch: not sides.isdisjoint(teams) for switch, teams in seen.items()}
+                evidence.append((prediction["probabilities"], covered, inputs["personnel"]))
             yield arm, evidence
 
 
diff --git a/src/zucai/predict/goal_pricing/version_parameters.py b/src/zucai/predict/goal_pricing/version_parameters.py
index 0ff197f..2831be9 100644
--- a/src/zucai/predict/goal_pricing/version_parameters.py
+++ b/src/zucai/predict/goal_pricing/version_parameters.py
@@ -31,7 +31,8 @@ TRIAL_FIELDS = {
     "player_half_life_days",
 }
 PARAMETER_FIELDS = {"half_life_days", "mix", "shrink", "season_discount", "coach_discount"}
-LEVEL_FIELDS = {"level_sd", "home_sd", "open_sd", "national_sd"}
+SWITCH_FIELDS = {"extra_nations", "extra_clubs"}
+LEVEL_FIELDS = {"level_sd", "home_sd", "open_sd", "national_sd", *SWITCH_FIELDS}
 FIELDS = {
     "schema_version",
     "algorithm_family",
@@ -127,7 +128,10 @@ def validate_version_parameters(document, expected_version=None):
         or not isinstance(document["weights"], dict)
         or not isinstance(params, dict)
         or params.keys() not in parameter_fields
-        or any(type(value) not in (int, float) for value in params.values())
+        or any(
+            type(value) not in ((bool,) if field in SWITCH_FIELDS else (int, float))
+            for field, value in params.items()
+        )
         or not isinstance(document["data_commit"], str)
         or re.fullmatch(r"[0-9a-f]{40}", document["data_commit"]) is None
         or not isinstance(document["source_pr"], str)
diff --git a/tests/test_t268_level_and_home.py b/tests/test_t268_level_and_home.py
index 506f147..e6e86c8 100644
--- a/tests/test_t268_level_and_home.py
+++ b/tests/test_t268_level_and_home.py
@@ -82,9 +82,10 @@ def test_formal_parameters_keep_five_fields_and_widths_must_be_valid():
     five = dict(half_life_days=730, mix=0.5, shrink=0.3, season_discount=1.0, coach_discount=1.0)
     assert model.read_parameters(five) == Parameters(**five)
     assert asdict(model.read_parameters(five)) == five
-    nine = five | dict(level_sd=0.3, home_sd=0.0, open_sd=0.05, national_sd=0.0)
-    assert model.read_parameters(nine) == LevelParameters(**nine)
-    assert asdict(model.read_parameters(nine)) == nine
+    widths = dict(level_sd=0.3, home_sd=0.0, open_sd=0.05, national_sd=0.0)
+    eleven = five | widths | dict(extra_nations=False, extra_clubs=True)
+    assert model.read_parameters(eleven) == LevelParameters(**eleven)
+    assert asdict(model.read_parameters(eleven)) == eleven
     nan = float("nan")
     for wrong in (dict(level_sd=-0.1), dict(home_sd=nan), dict(open_sd=nan), dict(open_sd=-1)):
         with pytest.raises(ValueError, match="参数无效"):
@@ -241,7 +242,8 @@ def test_unseen_team_takes_the_same_group_level_in_all_three_readers(rows):
 def test_full_search_starts_with_all_pulls_on_and_drops_them_only_when_clearly_worse():
     names = [name for name, _ in FULL_BASE_COORDINATES]
     widths = ["level_sd", "home_sd", "open_sd", "national_sd"]
-    assert names == [*(name for name, _ in COORDINATES), *widths]
+    switches = ["extra_nations", "extra_clubs"]
+    assert names == [*(name for name, _ in COORDINATES), *widths, *switches]
     chosen, trials = select_parameters(
         lambda candidates: [0.0] * len(candidates), coordinates=FULL_BASE_COORDINATES
     )
diff --git a/tests/test_t279_exam_switches.py b/tests/test_t279_exam_switches.py
new file mode 100644
index 0000000..80f9704
--- /dev/null
+++ b/tests/test_t279_exam_switches.py
@@ -0,0 +1,258 @@
+"""T279 step two: the exam decides whether the added competitions are worth learning from."""
+
+from dataclasses import asdict, replace
+from datetime import timedelta
+from types import SimpleNamespace
+
+import pytest
+
+from test_injuries_storage import ingest
+from test_injuries_storage import injury_database as injury_database
+from test_t110_absence_pages import _seal
+from test_t142_history import KICKOFF, _fixture
+from test_t142_history import db_session as db_session
+from test_t148_absence_history import _finish
+from test_t164_players import _past_players
+from test_t268_level_and_home import _version
+from zucai.db import get_engine, session_scope
+from zucai.models import Match, Result
+from zucai.predict.base import utc
+from zucai.predict.goal_pricing import history, t164_context, t164_replay
+from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
+from zucai.predict.goal_pricing.learned_competitions import (
+    extra_competitions,
+    learn_only,
+    switched_off,
+)
+from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters, Parameters
+from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
+from zucai.predict.goal_pricing.selection import select_parameters
+from zucai.predict.goal_pricing.t164_model import Trial
+from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES
+from zucai.predict.goal_pricing.t182_selection_audit import comparison_plan, measure_arms
+from zucai.predict.goal_pricing.version_parameters import validate_version_parameters
+
+CLUBS, NATIONS, DOMESTIC = "南美杯", "泰王杯", "英乙"
+BOTH = LevelParameters()
+NO_CLUBS, NO_NATIONS = replace(BOTH, extra_clubs=False), replace(BOTH, extra_nations=False)
+NEITHER = replace(BOTH, extra_clubs=False, extra_nations=False)
+FULL = dict(extended_technical=True, metric_profile=FULL_METRIC_PROFILE)
+MONDAY = utc("2024-09-16T12:00:01Z")
+
+
+def _leagues(rows):
+    return {row["league"] for row in rows}
+
+
+def test_both_groups_are_read_unless_a_switch_says_no():
+    extra = extra_competitions()
+    assert {switch: len(leagues) for switch, leagues in extra.items()} == dict(
+        extra_nations=20, extra_clubs=22
+    )
+    assert CLUBS in extra["extra_clubs"] and NATIONS in extra["extra_nations"]
+    assert switched_off(BOTH) == switched_off(Parameters()) == frozenset()
+    assert switched_off(NO_CLUBS) == extra["extra_clubs"]
+    assert switched_off(NO_NATIONS) == extra["extra_nations"]
+    # The 241 domestic ones have no switch: the full version always learns from them.
+    assert switched_off(NEITHER) < learn_only()
+    assert DOMESTIC in learn_only() - switched_off(NEITHER)
+    assert len(learn_only() - switched_off(NEITHER)) == 241
+
+
+@pytest.mark.parametrize("field", ["extra_nations", "extra_clubs"])
+@pytest.mark.parametrize("wrong", [0, 1, 1.0, None, "no"])
+def test_switches_are_true_or_false_and_belong_to_the_full_version(field, wrong):
+    assert field not in asdict(Parameters())
+    with pytest.raises(ValueError, match="参数无效"):
+        LevelParameters(**{field: wrong})
+
+
+def test_left_out_leagues_leave_only_the_full_version(db_session):
+    _fixture(db_session, "apif:1", league="解放者杯")
+    _fixture(db_session, "apif:2", KICKOFF + timedelta(days=7), league=CLUBS)
+    _fixture(db_session, "apif:3", KICKOFF + timedelta(days=14), league=NATIONS)
+    _fixture(db_session, "jc:4", KICKOFF + timedelta(days=21), league=CLUBS)
+    _fixture(db_session, "apif:5", KICKOFF + timedelta(days=28), league=DOMESTIC)
+    corpus, at = history.HistoryCorpus(db_session), KICKOFF + timedelta(days=60)
+
+    def read(parameters, **options):
+        left_out = switched_off(parameters)
+        rows = [
+            [row["match_id"] for row in source.view(at, left_out=left_out, **options)]
+            for source in (corpus, corpus.truncated(at))
+        ]
+        assert rows[0] == rows[1]
+        return rows[0]
+
+    assert read(BOTH, **FULL) == ["apif:1", "apif:2", "apif:3", "jc:4", "apif:5"]
+    assert read(NO_CLUBS, **FULL) == ["apif:1", "apif:3", "jc:4", "apif:5"]
+    assert read(NO_NATIONS, **FULL) == ["apif:1", "apif:2", "jc:4", "apif:5"]
+    assert read(NEITHER, **FULL) == ["apif:1", "jc:4", "apif:5"]
+    # The older versions never read them, whatever is asked for.
+    assert read(BOTH) == read(NEITHER) == ["apif:1", "jc:4"]
+
+
+@pytest.fixture
+def archive(injury_database):
+    """One club side and one national side turn up in the added competitions."""
+    _past_players(injury_database)
+    ingest(injury_database, daily=False, captured="2026-12-04T08:00:00Z")
+    _finish(injury_database)
+    engine = get_engine(injury_database)
+    try:
+        with session_scope(engine) as session:
+            for key, league, teams, goals in (
+                ("apif:900001", CLUBS, (1, 3), (7, 0)),
+                ("apif:900002", NATIONS, (2, 3), (0, 6)),
+            ):
+                kickoff = utc("2024-08-28T18:00:00Z")
+                session.add(
+                    Match(
+                        match_id=key,
+                        source="apif",
+                        league=league,
+                        home_team_id=teams[0],
+                        away_team_id=teams[1],
+                        kickoff_utc=kickoff,
+                        status="finished",
+                    )
+                )
+                session.flush()
+                session.add(
+                    Result(
+                        match_id=key,
+                        home_goals=goals[0],
+                        away_goals=goals[1],
+                        available_utc=kickoff + timedelta(hours=3),
+                        available_source="captured",
+                    )
+                )
+    finally:
+        engine.dispose()
+    _seal(injury_database)
+    return injury_database
+
+
+@pytest.fixture
+def worker(archive):
+    corpus = history.load_corpus(archive, with_absences=True)
+    schedule = MotivationSchedule(corpus._fixtures, {}, {}, full_profile=True)
+    return t164_replay.Replay(
+        corpus,
+        archive,
+        schedule,
+        {},
+        None,
+        metric_profile=FULL_METRIC_PROFILE,
+        neutral_venues=NeutralVenues(),
+    )
+
+
+def test_every_fold_learns_what_its_parameters_say(worker, monkeypatch):
+    read = {}
+    fit_pair = t164_replay.fit_pair
+
+    def watch(inputs, cutoff, parameters, **options):
+        read[parameters] = set(inputs.league_index)
+        return fit_pair(inputs, cutoff, parameters, **options)
+
+    monkeypatch.setattr(t164_replay, "fit_pair", watch)
+    target = worker.corpus.fixture("fd:target") | dict(home_goals=2, away_goals=1)
+    asked = [NO_CLUBS, BOTH, NEITHER, NO_NATIONS, replace(BOTH, shrink=0.5)]
+    scores = worker._base_week((MONDAY, [target]), asked)
+    expected = [{NATIONS}, {CLUBS, NATIONS}, set(), {CLUBS}, {CLUBS, NATIONS}]
+    assert [read[each] & {CLUBS, NATIONS} for each in asked] == expected
+    # One by one gives the same numbers, in the order asked for.
+    assert scores == [worker._base_week((MONDAY, [target]), [each])[0] for each in asked]
+    assert len(set(scores)) == len(scores)
+    for each, leagues in zip(asked[:4], expected, strict=False):
+        assert _leagues(worker._new_fold(MONDAY, each).history) & {CLUBS, NATIONS} == leagues
+
+
+def test_each_history_is_read_once_and_let_go_before_the_next(monkeypatch):
+    alive, calls = [], []
+
+    def full_history(corpus, cutoff, *, neutral_venues, left_out):
+        assert not alive
+        alive.append(left_out)
+        calls.append(left_out)
+        return SimpleNamespace(left_out=left_out)
+
+    def base_scores(self, week, params, left_out):
+        rows = t164_context.full_history(None, week[0], neutral_venues=None, left_out=left_out)
+        assert all(switched_off(each) == rows.left_out for each in params)
+        alive.pop()
+        return [hash(each) for each in params]
+
+    monkeypatch.setattr(t164_context, "full_history", full_history)
+    monkeypatch.setattr(t164_replay.Replay, "_base_scores", base_scores)
+    replay = object.__new__(t164_replay.Replay)
+    slower = replace(NO_CLUBS, half_life_days=1460)
+    asked = [BOTH, NO_CLUBS, NO_NATIONS, slower]
+    assert replay._base_week((MONDAY, []), asked) == [hash(each) for each in asked]
+    assert calls == [switched_off(each) for each in asked[:3]]
+    # The old versions and every other coordinate still need a single reading.
+    calls.clear()
+    replay._base_week((MONDAY, []), [Parameters(), Parameters(half_life_days=365)])
+    assert calls == [frozenset()]
+
+
+def test_search_starts_with_both_and_drops_one_only_when_clearly_better_without():
+    def chosen(margin):
+        return select_parameters(
+            lambda candidates: [margin * item.extra_clubs for item in candidates],
+            coordinates=FULL_BASE_COORDINATES,
+        )[0]
+
+    assert chosen(0.0) == chosen(0.0004) == BOTH
+    assert chosen(0.0006) == NO_CLUBS
+
+
+def test_version_file_carries_eleven_and_checks_the_kind_of_each():
+    eleven = asdict(NO_NATIONS)
+    accepted = validate_version_parameters(_version(FULL_METRIC_PROFILE, eleven))
+    assert accepted["parameters"] == eleven
+    nine = {key: value for key, value in eleven.items() if not key.startswith("extra_")}
+    for wrong in (
+        nine,
+        eleven | dict(extra_clubs=1),
+        eleven | dict(extra_nations=None),
+        eleven | dict(level_sd=True),
+    ):
+        with pytest.raises(ValueError, match="版本参数"):
+            validate_version_parameters(_version(FULL_METRIC_PROFILE, wrong))
+
+
+@pytest.mark.parametrize("chosen", [BOTH, NO_CLUBS])
+def test_report_sets_each_group_against_doing_without_it(worker, chosen):
+    trial = Trial("t164-b", 10, False, 0, "both", "weighted", 10)
+    _, trials = select_parameters(
+        lambda candidates: [0.0] * len(candidates), coordinates=FULL_BASE_COORDINATES
+    )
+    plan = comparison_plan(chosen, trial, trials, neutral_empty=True)
+    rows = {key: plan[key] for key in ("extra_nations", "extra_clubs")}
+    assert [row.label for row in rows.values()] == ["新补的国家队赛事", "新补的俱乐部国际赛事"]
+    for key, row in rows.items():
+        assert row.enabled is getattr(chosen, key)
+        assert row.use.parameters == replace(chosen, **{key: True})
+        assert row.without.parameters == replace(chosen, **{key: False})
+        assert row.use.fit_key() != row.without.fit_key()
+        assert row.use.trial == row.without.trial == trial
+
+    def prepare(arm):
+        return worker._new_fold(MONDAY, arm.parameters)
+
+    targets = [
+        dict(match_id=f"jc:{key}", league="英超", kickoff_utc=MONDAY + timedelta(days=1), **sides)
+        for key, sides in (
+            ("both", dict(home_id=1, away_id=2)),
+            ("club", dict(home_id=1, away_id=4)),
+            ("guest", dict(home_id=4, away_id=3)),
+            ("nobody", dict(home_id=4, away_id=5)),
+        )
+    ]
+    arm = rows["extra_clubs"].use
+    [(_, evidence)] = measure_arms(prepare, targets, [arm], NeutralVenues())
+    # Team 3 only ever played there as the visitor. That counts as well.
+    assert [covered["extra_clubs"] for _, covered, _ in evidence] == [True, True, True, False]
+    assert [covered["extra_nations"] for _, covered, _ in evidence] == [True, False, True, False]
````
