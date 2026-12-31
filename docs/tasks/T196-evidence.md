# T196 出处表：分段、分区、固定场数联赛的 37 季

T196 任务单（`docs/tasks/T196-split-and-conference-tables.md`）范围第 5 条要给 `data/model/league_zones.json` 加 37 条：
韩职 6、芬超 6、丹超 6、韩职K2 6、澳超 6、美职 6、日职 1（`2026T`）。
开发环境不联网，所以由 Claude 备好这张表（任务单「几条总规矩」的「证据」一条）：每季一行，写明要填的数和这一季的出处。

- Codex 照表填。表里的数和库里数出来的对不上，在 PR 里列出来，由 Claude 再查。
- 日职 `2026T` 这一条当时先不填，等所有者定（文末存疑第 1 条）；2026-12-31 由 T215-2（#611）填上了。其余 36 条照填。
- 出处都是 2026-12-20 用只读的网页工具读的维基百科（英文条目；日职另读了日文条目）。
- 这个网页工具每页只原样读到前 4 万字左右，后面的是工具自己概括的。所以表里的数分两种：
  - 原样读到的，说明里引了原文；
  - 概括出来的，凡是两处说法对不上、或者只有一处说法的，都记在文末「存疑和拿不准的地方」，不猜。
- 正在踢的季（丹超 2627、澳超 2627），读到哪天写在说明里。

## 每一栏怎么填

字段名照任务单范围第 1 条的建议写法；Codex 换了名字的，照 `docs/LEAGUE_TABLES.md` 对应。

- **固定场数**（韩职K2、澳超）：`rounds` 填每队常规赛场数。
- **分段**（韩职、芬超、丹超）：
  - `after`：分段前每队踢几场；
  - `groups`：上区、下区各几队；
  - `group_rounds`：分段后上区、下区每队各再踢几场；
  - `rounds`：`after` 加 `group_rounds` 里大的那个；
  - `tiebreak`：分区那一刻积分相同时往下比什么，照这一季条目里「排名办法」的顺序，只取「净胜球」「进球数」两样。
    - 韩职：先比进球数，再比净胜球。条目原文的顺序：Points；Goals scored；Goal difference；Wins；Head-to-head。
    - 芬超、丹超：先比净胜球，再比进球数。条目原文的顺序：Points；Goal difference；Goals scored。
- **分区**（美职、日职）：
  - `members`：每个区的球队名单，见各联赛一节；
  - `leader`：美职填 `league`（常规赛全联盟第一拿支持者盾），日职 `2026T` 填 `conference`（两个区的第 1 名踢总决赛）；
  - `rounds`：每队常规赛场数。
- `regular_only`：照任务单范围第 4 条，美职、芬超各季填 true，其余填 false，表里不再列。
- **出处**：填进 `evidence`。每季第一条是这一季的联赛条目；韩职、芬超、丹超另附下一年亚冠、欧协联的条目（名额是对着它核的）；美职另附这一年季后赛的条目。
- 所有的数都照**这一季开季以前定好的规程**填。开季以后才发生的事不改名额，说明里写了的，只是记一笔。

### 名额

- **顶级联赛（韩职、芬超、丹超）**：照 T193 出处表（`docs/tasks/T193-evidence.md`）「顶级联赛」一节的写法。
  - `europe_slots`：只凭联赛名次就一定拿到资格的名次数。不算杯赛名额往下顺，不算欧战表现名额。
  - `europe_ceiling`：最好的情况下还能拿到资格的最后一个名次。算进去的：
    1. 杯赛名额往下顺；
    2. 联赛自己办的欧战附加赛（芬超 2022–2024、丹超）；
    3. 欧战表现名额：T193 的统一写法是「凡是参加欧足联赛事的联赛，上限都加 1」，自然年联赛从 2023 季算。芬超 2023–2026 照加；丹超加不动（见丹超一节）。
    4. **韩职另有一样**：金泉尚武是军队球队，不能踢亚足联的赛事。它在 K1 的那几季（2022、2024、2025、2026），它排进名额区时名额往下顺，上限加 1。道理和 T193 里「B 队不能升级，名额往下顺」一样。2021、2023 两季它在 K2，不加。
  - 亚冠：亚冠、亚冠精英（含附加赛、预选赛）和亚冠二级都算（T193 的写法）。
  - `relegation_slots`：降级名额，含升降级附加赛名额。
- **二级联赛（韩职K2）**：`europe_slots` 填直接升级名额，`europe_ceiling` 填升级附加赛的最后一个名次，`relegation_slots` 照规程填，不降级填 0。
- **有季后赛、不升降级的（美职、澳超）**：`europe_slots` 填直接进季后赛正赛的名次，`europe_ceiling` 填能踢季后赛任何一场的最后一个名次，`relegation_slots` 填 0。美职按每个区算。
- **日职 `2026T`**：照任务单范围第 1 条单独那一段，资格只给两个区的第 1 名，三项都填 0。

## 检查

照任务单范围第 1 条「读入时的校验」逐条查过 37 季，缺 0，错 0：

- `europe_slots ≤ europe_ceiling < 队数 − relegation_slots`；
- 出处都是 https 链接；
- 分段：`groups` 加起来等于队数；`rounds` 等于 `after` 加 `group_rounds` 里大的那个；`after` 能被「队数 − 1」整除；`group_rounds` 各能被「本区队数 − 1」整除；
- 固定场数：`rounds` 不少于「队数 − 1」；
- 分区：名单人数加起来等于队数；`europe_ceiling` 小于最小那个区的队数。

队数、每队场数和任务单「现状」第 2 条那张表（Claude 从库里数的）逐季对过，全部相同。

## 37 季

### 韩职（分段）

| 季 | 队数 | after | groups | group_rounds | rounds | tiebreak | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 12 | 33 | 6、6 | 5、5 | 38 | 进球数、净胜球 | 3 | 4 | 2 | https://en.wikipedia.org/wiki/2021_K_League_1 ； https://en.wikipedia.org/wiki/2022_AFC_Champions_League | 亚冠：冠军、足协杯冠军直接进小组赛，第 2、3 名打附加赛；足协杯冠军已在前 3 名时名额顺到第 4 名（这一季杯赛冠军是 K2 的全南，没有往下顺）。降级：第 12 名直接降，第 11 名打升降级附加赛 |
| 2022 | 12 | 33 | 6、6 | 5、5 | 38 | 进球数、净胜球 | 3 | 5 | 3 | https://en.wikipedia.org/wiki/2022_K_League_1 ； https://en.wikipedia.org/wiki/2023%E2%80%9324_AFC_Champions_League | 亚冠：冠军、足协杯冠军、第 2 名进小组赛，第 3 名打附加赛；这一季全北第 2 又拿杯，第 3 名进小组赛、第 4 名打附加赛。金泉尚武（军队球队，不能踢亚足联赛事）这一季在 K1，再往下顺 1 名。降级：第 12 名直接降，第 10、11 名打升降级附加赛 |
| 2023 | 12 | 33 | 6、6 | 5、5 | 38 | 进球数、净胜球 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2023_K_League_1 ； https://en.wikipedia.org/wiki/2024%E2%80%9325_AFC_Champions_League_Elite | 亚冠精英：冠军、足协杯冠军；另有亚冠精英附加赛、亚冠二级各 1 个按名次给。这一季浦项第 2 又拿杯，第 3 名光州进亚冠精英，第 4 名全北进亚冠二级。金泉尚武这一季在 K2。降级同上 |
| 2024 | 12 | 33 | 6、6 | 5、5 | 38 | 进球数、净胜球 | 3 | 5 | 3 | https://en.wikipedia.org/wiki/2024_K_League_1 ； https://en.wikipedia.org/wiki/2025%E2%80%9326_AFC_Champions_League_Elite | 亚冠精英：冠军、第 2、第 3 名；足协杯（这一年改叫韩国杯）冠军进亚冠二级。这一季金泉尚武第 3，名额顺给第 4 名首尔；杯赛冠军浦项第 6，没有往下顺。上限 = 3 + 金泉 1 + 杯赛 1。降级同上 |
| 2025 | 12 | 33 | 6、6 | 5、5 | 38 | 进球数、净胜球 | 4 | 6 | 3 | https://en.wikipedia.org/wiki/2025_K_League_1 ； https://en.wikipedia.org/wiki/2026%E2%80%9327_AFC_Champions_League_Elite | 亚冠精英：冠军、第 2、第 3 名进联赛阶段，第 4 名打预选赛；韩国杯冠军进亚冠二级。这一季金泉尚武第 3、全北联赛杯赛都拿，名额一路顺到第 6 名（第 4 浦项进联赛阶段，第 5 江原打预选赛，第 6 首尔进亚冠二级）。降级同上 |
| 2026 | 12 | 33 | 6、6 | 5、5 | 38 | 进球数、净胜球 | 4 | 6 | 1 | https://en.wikipedia.org/wiki/2026_K_League_1 ； https://en.wikipedia.org/wiki/2027%E2%80%9328_AFC_Champions_League_Elite | 亚冠精英：冠军、第 2、第 3 名进联赛阶段，第 4 名打预选赛；2026–27 韩国杯冠军进亚冠二级。金泉尚武仍在 K1。降级：这一季特殊，见存疑第 3 条 |

- 条目里每一季都写明：12 队先踢 33 轮，然后分 Final A（前 6 名）、Final B（后 6 名），各再踢 5 轮。
- 「积分带入」这一句在读到的条目里没有原文，见存疑第 7 条。
- 出处里实际的上下区（英文原名，Codex 自查「分区那一刻的上下区」时对这张表；不是名次顺序的已注明）：

| 季 | 上区（Final A） | 下区（Final B） |
| --- | --- | --- |
| 2021 | Jeonbuk Hyundai Motors、Ulsan Hyundai、Daegu FC、Jeju United、Suwon FC、Suwon Samsung Bluewings | Gangwon FC、Gwangju FC、Incheon United、Pohang Steelers、Seongnam FC、FC Seoul |
| 2022 | Ulsan Hyundai、Jeonbuk Hyundai Motors、Pohang Steelers、Incheon United、Jeju United、Gangwon FC | Suwon FC、Daegu FC、FC Seoul、Suwon Samsung Bluewings、Gimcheon Sangmu、Seongnam FC |
| 2023 | Ulsan Hyundai、Pohang Steelers、Gwangju FC、Jeonbuk Hyundai Motors、Incheon United、Daegu FC | FC Seoul、Daejeon Hana Citizen、Jeju United、Gangwon FC、Suwon FC、Suwon Samsung Bluewings |
| 2024 | Ulsan HD、Gangwon FC、Gimcheon Sangmu、FC Seoul、Suwon FC、Pohang Steelers | Jeju United、Daejeon Hana Citizen、Gwangju FC、Jeonbuk Hyundai Motors、Daegu FC、Incheon United |
| 2025 | Jeonbuk Hyundai Motors、Daejeon Hana Citizen、Gimcheon Sangmu、Pohang Steelers、Gangwon FC、FC Seoul | Gwangju FC、FC Anyang、Ulsan HD、Suwon FC、Jeju SK、Daegu FC |
| 2026 | FC Seoul、Daejeon Hana Citizen、Ulsan HD、Gangwon FC、Jeonbuk Hyundai Motors、Incheon United | Jeju SK、FC Anyang、Pohang Steelers、Gimcheon Sangmu、Bucheon FC 1995、Gwangju FC |

  - 2023 这一行是照最终积分表的名次推的（前 6 名、后 6 名），条目里没有单独列分区名单。

### 芬超（分段）

| 季 | 队数 | after | groups | group_rounds | rounds | tiebreak | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 12 | 22 | 6、6 | 5、5 | 27 | 净胜球、进球数 | 3 | 4 | 2 | https://en.wikipedia.org/wiki/2021_Veikkausliiga ； https://en.wikipedia.org/wiki/2022%E2%80%9323_UEFA_Europa_Conference_League | 欧冠：冠军；欧协联：第 2、3 名和芬兰杯冠军。这一季没有踢欧战附加赛。库奥皮奥第 2 又拿杯，名额顺给第 4 名国际图尔库。降级：第 12 名直接降，第 11 名打升降级附加赛 |
| 2022 | 12 | 22 | 6、6 | 5、5 | 27 | 净胜球、进球数 | 2 | 8 | 2 | https://en.wikipedia.org/wiki/2022_Veikkausliiga ； https://en.wikipedia.org/wiki/2023%E2%80%9324_UEFA_Europa_Conference_League | 欧冠：冠军；欧协联：第 2 名、芬兰杯冠军、欧战附加赛冠军。附加赛本来是第 3–7 名；杯赛冠军已在前 2 名时，第 3 名直接拿名额，附加赛改成第 4–8 名（这一季就是：库奥皮奥第 2 又拿杯）。降级：第 12 名直接降，第 11 名打升降级附加赛 |
| 2023 | 12 | 22 | 6、6 | 5、5 | 27 | 净胜球、进球数 | 2 | 9 | 2 | https://en.wikipedia.org/wiki/2023_Veikkausliiga ； https://en.wikipedia.org/wiki/2024%E2%80%9325_UEFA_Conference_League | 同 2022；这一季杯赛冠军伊尔韦斯在下区，附加赛是第 3–7 名，第 3 名直接进附加赛决赛。上限 = 杯赛往下顺时的第 8 名，再加欧战表现名额 1（T193 的统一写法，见存疑第 5 条）。降级：第 12 名直接降，第 11 名打升降级附加赛 |
| 2024 | 12 | 22 | 6、6 | 5、5 | 27 | 净胜球、进球数 | 2 | 9 | 2 | https://en.wikipedia.org/wiki/2024_Veikkausliiga ； https://en.wikipedia.org/wiki/2025%E2%80%9326_UEFA_Conference_League | 同 2023；这一季库奥皮奥联赛杯赛都拿，第 3 名直接拿名额，附加赛是第 4–8 名。降级：第 12 名直接降，第 11 名打升降级附加赛 |
| 2025 | 12 | 22 | 6、6 | 10、5 | 32 | 净胜球、进球数 | 3 | 5 | 2 | https://en.wikipedia.org/wiki/2025_Veikkausliiga ； https://en.wikipedia.org/wiki/2026%E2%80%9327_UEFA_Conference_League | 欧战附加赛取消（2024 年 11 月底宣布）。欧冠：冠军；欧协联：第 2、3 名和芬兰杯冠军。上限 = 杯赛往下顺到第 4 名，再加欧战表现名额 1。降级：第 12 名直接降，第 11 名打升降级附加赛 |
| 2026 | 12 | 22 | 6、6 | 10、5 | 32 | 净胜球、进球数 | 3 | 5 | 2 | https://en.wikipedia.org/wiki/2026_Veikkausliiga ； https://en.wikipedia.org/wiki/2027%E2%80%9328_UEFA_Conference_League | 同 2025；这一季国际图尔库联赛杯赛都拿，杯赛名额往下顺。降级：第 12 名直接降，第 11 名打升降级附加赛 |

- 联赛条目原文（赛制一节）：
  - After 22 rounds (each team had played against each other twice), the last six teams will play a single relegation round
  - teams in both groups play five further matches（到 2024 季）
  - the six best teams continue to a double championship round, totalling 32 matches（2025 季起）
  - Veikkausliiga Europa Play-offs were played after the season to decide the one remaining European qualifying spot（2019–2024）；it was announced the Europa Play-offs would be abolished for the 2025
  - At the end of the season, the last team is relegated to Ykkönen；the second last team plays a two-leg play-off
- 联赛条目的地址：https://en.wikipedia.org/wiki/Veikkausliiga （会转到 Jalkapalloliiga，条目开头写着联赛 1992–2026 年叫 Veikkausliiga）。
- 分段时积分带入（各季条目）。
- 2022 季：库里按场上比分分区和官方对不上，是芬兰足协改判了一场（AC奥卢对国际图尔库），任务单「现状」第 6、7 条已写。照官方结果 AC奥卢在下区，下表就是官方的分区。这一季的英文条目里没读到改判的文字，改判的出处归官方调整清单，另提。
- 出处里实际的上下区（英文原名）：

| 季 | 上区 | 下区 |
| --- | --- | --- |
| 2021 | HJK、KuPS、SJK、Inter Turku、Ilves、HIFK | FC Lahti、FC Haka、FC Honka、IFK Mariehamn、AC Oulu、KTP |
| 2022 | HJK、KuPS、FC Honka、FC Haka、Inter Turku、SJK | AC Oulu、VPS、Ilves、IFK Mariehamn、FC Lahti、HIFK |
| 2023 | HJK、KuPS、VPS、SJK、FC Honka、Inter Turku | AC Oulu、Ilves、FC Haka、FC Lahti、IFK Mariehamn、KTP |
| 2024 | KuPS、Ilves、HJK、SJK、VPS、FC Haka | Inter Turku、IF Gnistan、AC Oulu、IFK Mariehamn、FC Lahti、EIF |
| 2025 | KuPS、Inter Turku、Ilves、SJK、HJK、IF Gnistan | FF Jaro、IFK Mariehamn、VPS、AC Oulu、KTP、FC Haka |
| 2026 | Inter Turku、HJK、KuPS、AC Oulu、IF Gnistan、VPS | FC Lahti、Ilves、TPS、SJK、FF Jaro、IFK Mariehamn |

### 丹超（分段）

| 季 | 队数 | after | groups | group_rounds | rounds | tiebreak | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 12 | 22 | 6、6 | 10、10 | 32 | 净胜球、进球数 | 3 | 7 | 2 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Danish_Superliga ； https://en.wikipedia.org/wiki/2022%E2%80%9323_UEFA_Europa_Conference_League | 欧冠：第 1、2 名；欧联：丹麦杯冠军；欧协联：第 3 名，另 1 个由附加赛定（上区第 4 名对下区第 1 名，也就是总第 7 名）。这一季中日德兰第 2 又拿杯，第 3 名锡尔克堡进欧联，第 4 名直接进欧协联，附加赛是第 5 名对第 7 名。上限一直是 7：附加赛最远只到总第 7 名（下区第 1 名），欧战表现名额也推不过去。降级：第 11、12 名直接降 |
| 2223 | 12 | 22 | 6、6 | 10、10 | 32 | 净胜球、进球数 | 2 | 7 | 2 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Danish_Superliga ； https://en.wikipedia.org/wiki/2023%E2%80%9324_UEFA_Europa_Conference_League | 丹麦的欧战排名掉到第 18，名额变少。欧冠：冠军；欧协联：第 2 名、丹麦杯冠军，另 1 个由附加赛定（上区第 3 名对总第 7 名）。这一季哥本哈根联赛杯赛都拿，第 3 名直接拿名额，附加赛是第 4 名对第 7 名。上限一直是 7：附加赛最远只到总第 7 名（下区第 1 名），欧战表现名额也推不过去。降级：第 11、12 名直接降 |
| 2324 | 12 | 22 | 6、6 | 10、10 | 32 | 净胜球、进球数 | 2 | 7 | 2 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Danish_Superliga ； https://en.wikipedia.org/wiki/2024%E2%80%9325_UEFA_Conference_League | 欧冠：冠军；欧联：丹麦杯冠军；欧协联：第 2 名，另 1 个由附加赛定（上区第 3 名对总第 7 名）。这一季杯赛冠军锡尔克堡不在前 2 名，没有往下顺。上限一直是 7：附加赛最远只到总第 7 名（下区第 1 名），欧战表现名额也推不过去。降级：第 11、12 名直接降 |
| 2425 | 12 | 22 | 6、6 | 10、10 | 32 | 净胜球、进球数 | 2 | 7 | 2 | https://en.wikipedia.org/wiki/2024%E2%80%9325_Danish_Superliga ； https://en.wikipedia.org/wiki/2025%E2%80%9326_UEFA_Conference_League | 同 2324；这一季哥本哈根联赛杯赛都拿，第 2 名进欧联，第 3 名直接进欧协联，附加赛是第 4 名对第 7 名。上限一直是 7：附加赛最远只到总第 7 名（下区第 1 名），欧战表现名额也推不过去。降级：第 11、12 名直接降 |
| 2526 | 12 | 22 | 6、6 | 10、10 | 32 | 净胜球、进球数 | 2 | 7 | 2 | https://en.wikipedia.org/wiki/2025%E2%80%9326_Danish_Superliga ； https://en.wikipedia.org/wiki/2026%E2%80%9327_UEFA_Conference_League | 同 2324；这一季中日德兰第 2 又拿杯，第 3 名直接进欧协联，附加赛是第 4 名对第 7 名。上限一直是 7：附加赛最远只到总第 7 名（下区第 1 名），欧战表现名额也推不过去。降级：第 11、12 名直接降 |
| 2627 | 12 | 22 | 6、6 | 10、10 | 32 | 净胜球、进球数 | 3 | 7 | 2 | https://en.wikipedia.org/wiki/2026%E2%80%9327_Danish_Superliga ； https://en.wikipedia.org/wiki/2027%E2%80%9328_UEFA_Conference_League | 丹麦的欧战排名回到第 13，名额变多。欧冠：第 1、2 名；欧联：丹麦杯冠军；欧协联：第 3 名，另 1 个由附加赛定。这一季还在踢（读到的积分表是 17 轮），见存疑第 8 条。上限一直是 7：附加赛最远只到总第 7 名（下区第 1 名），欧战表现名额也推不过去。降级：第 11、12 名直接降 |

- 各季条目原文：Points and goals carried over in full from the regular season.（分段时积分、进球都带入）
- 联赛条目（https://en.wikipedia.org/wiki/Danish_Superliga ）原文：If the winner of the Danish Cup finishes in the top three, the match will instead involve the fourth-place team.
- 欧战附加赛是一场定胜负：下区第 1 名（总第 7 名）对上区的一支队。上区出哪一名，随杯赛冠军排第几变：2122 季是第 5 名，2223、2425、2526 三季是第 4 名，2324 季是第 3 名。
- 出处里实际的上下区（英文原名，不全是名次顺序）：

| 季 | 上区 | 下区 |
| --- | --- | --- |
| 2122 | Copenhagen、Midtjylland、Silkeborg、Brøndby、AaB、Randers | Viborg、Vejle、SønderjyskE、AGF、Nordsjælland、OB |
| 2223 | Copenhagen、Nordsjælland、Viborg、AGF、Randers、Brøndby | Midtjylland、OB、Silkeborg、Lyngby、Horsens、AaB |
| 2324 | Midtjylland、Brøndby、Copenhagen、Nordsjælland、AGF、Silkeborg | Randers、Viborg、Vejle、Lyngby、OB、Hvidovre |
| 2425 | Copenhagen、Midtjylland、Brøndby、Randers、Nordsjælland、AGF | Silkeborg、Viborg、Sønderjyske、Vejle、Lyngby、AaB |
| 2526 | AGF、Midtjylland、Nordsjælland、Brøndby、Viborg、Sønderjyske | Copenhagen、OB、Silkeborg、Randers、Fredericia、Vejle |
| 2627 | 还没分区（读到的积分表是 17 轮） | — |

### 韩职K2（固定场数）

| 季 | 队数 | rounds | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 10 | 36 | 1 | 4 | 0 | https://en.wikipedia.org/wiki/2021_K_League_2 | 冠军直接升级；第 2–4 名打升级附加赛。不降级 |
| 2022 | 11 | 40 | 1 | 5 | 0 | https://en.wikipedia.org/wiki/2022_K_League_2 | 冠军直接升级；第 2 名对 K1 第 11 名，第 3–5 名先打附加赛、胜者对 K1 第 10 名。不降级 |
| 2023 | 13 | 36 | 1 | 5 | 0 | https://en.wikipedia.org/wiki/2023_K_League_2 | 同 2022 |
| 2024 | 13 | 36 | 1 | 5 | 0 | https://en.wikipedia.org/wiki/2024_K_League_2 | 同 2022 |
| 2025 | 14 | 39 | 1 | 5 | 0 | https://en.wikipedia.org/wiki/2025_K_League_2 | 同 2022 |
| 2026 | 17 | 32 | 2 | 6 | 1 | https://en.wikipedia.org/wiki/2026_K_League_2 | K1 下一年扩到 14 队：第 1、2 名直接升级，第 3–6 名打升级附加赛。这一季起规程里有「K2 最后一名对 K3 冠军」的升降级附加赛，降级填 1，见存疑第 4 条 |

- 2026 季条目原文：The champions and runners-up were promoted to the K League 1；The number of participating teams increased from 14 to 17 this season.
- 排名办法和韩职相同（先进球数、后净胜球）；固定场数的联赛不用填 `tiebreak`。

### 澳超（固定场数）

| 季 | 队数 | rounds | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 12 | 26 | 6 | 6 | 0 | https://en.wikipedia.org/wiki/2021%E2%80%9322_A-League_Men | 季后赛：前 6 名进；第 1、2 名直接进半决赛，第 3–6 名先踢淘汰赛。照任务单的写法 6 个名次都算「直接进季后赛正赛」，见存疑第 6 条。不升降级 |
| 2223 | 12 | 26 | 6 | 6 | 0 | https://en.wikipedia.org/wiki/2022%E2%80%9323_A-League_Men | 季后赛：前 6 名进；第 1、2 名直接进半决赛，第 3–6 名先踢淘汰赛。照任务单的写法 6 个名次都算「直接进季后赛正赛」，见存疑第 6 条。不升降级 |
| 2324 | 12 | 27 | 6 | 6 | 0 | https://en.wikipedia.org/wiki/2023%E2%80%9324_A-League_Men | 季后赛：前 6 名进；第 1、2 名直接进半决赛，第 3–6 名先踢淘汰赛。照任务单的写法 6 个名次都算「直接进季后赛正赛」，见存疑第 6 条。不升降级 |
| 2425 | 13 | 26 | 6 | 6 | 0 | https://en.wikipedia.org/wiki/2024%E2%80%9325_A-League_Men | 季后赛：前 6 名进；第 1、2 名直接进半决赛，第 3–6 名先踢淘汰赛。照任务单的写法 6 个名次都算「直接进季后赛正赛」，见存疑第 6 条。不升降级。奥克兰FC 这一季加入，13 队 |
| 2526 | 12 | 26 | 6 | 6 | 0 | https://en.wikipedia.org/wiki/2025%E2%80%9326_A-League_Men | 季后赛：前 6 名进；第 1、2 名直接进半决赛，第 3–6 名先踢淘汰赛。照任务单的写法 6 个名次都算「直接进季后赛正赛」，见存疑第 6 条。不升降级。西部联这一季被取消参赛资格，回到 12 队 |
| 2627 | 12 | 26 | 6 | 6 | 0 | https://en.wikipedia.org/wiki/2026%E2%80%9327_A-League_Men | 季后赛：前 6 名进；第 1、2 名直接进半决赛，第 3–6 名先踢淘汰赛。照任务单的写法 6 个名次都算「直接进季后赛正赛」，见存疑第 6 条。不升降级。这一季还在踢（读到的积分表更新到 2026-12-19） |

- 惠灵顿凤凰、奥克兰FC 是新西兰的球队，不能拿亚足联的名额。本表的名额填的是季后赛，不受影响。

### 美职（分区）

| 季 | 队数 | 各区队数 | rounds | leader | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 27 | 14、13 | 34 | `league` | 7 | 7 | 0 | https://en.wikipedia.org/wiki/2021_Major_League_Soccer_season ； https://en.wikipedia.org/wiki/2021_MLS_Cup_playoffs | 季后赛每区前 7 名进，第 1 名首轮轮空；没有外卡赛。奥斯汀这一季加入（西部）。常规赛全联盟第一拿支持者盾。不升降级 |
| 2022 | 28 | 14、14 | 34 | `league` | 7 | 7 | 0 | https://en.wikipedia.org/wiki/2022_Major_League_Soccer_season ； https://en.wikipedia.org/wiki/2022_MLS_Cup_playoffs | 同 2021。夏洛特这一季加入（东部），纳什维尔换到西部。常规赛全联盟第一拿支持者盾。不升降级 |
| 2023 | 29 | 15、14 | 34 | `league` | 7 | 9 | 0 | https://en.wikipedia.org/wiki/2023_Major_League_Soccer_season ； https://en.wikipedia.org/wiki/2023_MLS_Cup_playoffs | 季后赛每区前 7 名直接进首轮，第 8、9 名打外卡赛。圣路易城这一季加入（西部），纳什维尔回到东部。常规赛全联盟第一拿支持者盾。不升降级 |
| 2024 | 29 | 15、14 | 34 | `league` | 7 | 9 | 0 | https://en.wikipedia.org/wiki/2024_Major_League_Soccer_season ； https://en.wikipedia.org/wiki/2024_MLS_Cup_playoffs | 同 2023。常规赛全联盟第一拿支持者盾。不升降级 |
| 2025 | 30 | 15、15 | 34 | `league` | 7 | 9 | 0 | https://en.wikipedia.org/wiki/2025_Major_League_Soccer_season ； https://en.wikipedia.org/wiki/2025_MLS_Cup_playoffs | 同 2023。圣迭戈这一季加入（西部）。常规赛全联盟第一拿支持者盾。不升降级 |
| 2026 | 30 | 15、15 | 34 | `league` | 7 | 9 | 0 | https://en.wikipedia.org/wiki/2026_Major_League_Soccer_season ； https://en.wikipedia.org/wiki/2026_MLS_Cup_playoffs | 同 2023。常规赛全联盟第一拿支持者盾。不升降级 |

- 每个区的名单（项目中文队名，照任务单「现状」第 2 条；和各季条目的分区积分榜逐队对过，相同）：

| 季 | 东部 | 西部 |
| --- | --- | --- |
| 2021 | 亚特联、芝加哥、辛辛那提、哥伦布、华盛顿、迈国际、蒙特利尔、纳什维尔、新英格兰、纽约城、纽约红牛、奥兰多、费城、多伦多（14） | 奥斯汀、科罗拉多、达拉斯、休斯敦、洛城银河、洛杉矶、明尼苏达、波特兰、盐湖城、圣何塞、西雅图、堪萨斯城、温哥华（13） |
| 2022 | 亚特联、夏洛特、芝加哥、辛辛那提、哥伦布、华盛顿、迈国际、蒙特利尔、新英格兰、纽约城、纽约红牛、奥兰多、费城、多伦多（14） | 奥斯汀、科罗拉多、达拉斯、休斯敦、洛城银河、洛杉矶、明尼苏达、波特兰、盐湖城、圣何塞、西雅图、堪萨斯城、温哥华、纳什维尔（14） |
| 2023 | 亚特联、夏洛特、芝加哥、辛辛那提、哥伦布、华盛顿、迈国际、蒙特利尔、纳什维尔、新英格兰、纽约城、纽约红牛、奥兰多、费城、多伦多（15） | 奥斯汀、科罗拉多、达拉斯、休斯敦、洛城银河、洛杉矶、明尼苏达、波特兰、盐湖城、圣何塞、西雅图、堪萨斯城、圣路易城、温哥华（14） |
| 2024 | 亚特联、夏洛特、芝加哥、辛辛那提、哥伦布、华盛顿、迈国际、蒙特利尔、纳什维尔、新英格兰、纽约城、纽约红牛、奥兰多、费城、多伦多（15） | 奥斯汀、科罗拉多、达拉斯、休斯敦、洛城银河、洛杉矶、明尼苏达、波特兰、盐湖城、圣何塞、西雅图、堪萨斯城、圣路易城、温哥华（14） |
| 2025 | 亚特联、夏洛特、芝加哥、辛辛那提、哥伦布、华盛顿、迈国际、蒙特利尔、纳什维尔、新英格兰、纽约城、纽约红牛、奥兰多、费城、多伦多（15） | 奥斯汀、科罗拉多、达拉斯、休斯敦、洛城银河、洛杉矶、明尼苏达、波特兰、盐湖城、圣迭戈、圣何塞、西雅图、堪萨斯城、圣路易城、温哥华（15） |
| 2026 | 亚特联、夏洛特、芝加哥、辛辛那提、哥伦布、华盛顿、迈国际、蒙特利尔、纳什维尔、新英格兰、纽约城、纽约红牛、奥兰多、费城、多伦多（15） | 奥斯汀、科罗拉多、达拉斯、休斯敦、洛城银河、洛杉矶、明尼苏达、波特兰、盐湖城、圣迭戈、圣何塞、西雅图、堪萨斯城、圣路易城、温哥华（15） |

- 中文队名对的英文原名（Claude 对的，Codex 照库里的名字核）：
  - 东部：亚特联 Atlanta United FC；夏洛特 Charlotte FC；芝加哥 Chicago Fire FC；辛辛那提 FC Cincinnati；哥伦布 Columbus Crew；华盛顿 D.C. United；迈国际 Inter Miami CF；蒙特利尔 CF Montréal；纳什维尔 Nashville SC；新英格兰 New England Revolution；纽约城 New York City FC；纽约红牛 New York Red Bulls；奥兰多 Orlando City SC；费城 Philadelphia Union；多伦多 Toronto FC。
  - 西部：奥斯汀 Austin FC；科罗拉多 Colorado Rapids；达拉斯 FC Dallas；休斯敦 Houston Dynamo FC；洛城银河 LA Galaxy；洛杉矶 Los Angeles FC；明尼苏达 Minnesota United FC；波特兰 Portland Timbers；盐湖城 Real Salt Lake；圣迭戈 San Diego FC；圣何塞 San Jose Earthquakes；西雅图 Seattle Sounders FC；堪萨斯城 Sporting Kansas City；圣路易城 St. Louis City SC；温哥华 Vancouver Whitecaps FC。

### 日职 2026 特别赛季（分区）

| 季 | 队数 | 各区队数 | rounds | leader | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026T | 20 | 10、10 | 18 | `conference` | 0 | 0 | 0 | https://en.wikipedia.org/wiki/J1_100_Year_Vision_League | 东西两区各 10 队，区内双循环 18 场；之后两区同名次的球队踢两回合名次赛。亚冠精英名额只给冠军和亚军，也就是两个区的第 1 名，所以名额照任务单填 0。不升降级。这一条当时先不填，2026-12-31 由 T215-2 填上了，见存疑第 1 条 |

- 名单（项目中文队名，照任务单「现状」第 2 条；和条目的分区名单逐队对过，相同）：
  - 东区：东京、东京绿茵、千叶市原、川崎前锋、柏太阳神、横滨水手、水户蜀葵、浦和红钻、町田泽维、鹿岛鹿角；
  - 西区：京都、冈山绿雉、名古屋鲸、大阪樱花、大阪钢巴、广岛三箭、神户胜利、福冈黄蜂、长崎航海、清水鼓动。
- 另读了日文条目：https://ja.wikipedia.org/wiki/J%E3%83%AA%E3%83%BC%E3%82%B0%E7%99%BE%E5%B9%B4%E6%A7%8B%E6%83%B3%E3%83%AA%E3%83%BC%E3%82%B0 。

## 存疑和拿不准的地方

1. **日职 `2026T` 的积分算法和别的联赛不一样，当时先不填；2026-12-31 由 T215-2（#611）填上了**，点球赢 2 分、输 1 分写在配置里。下面是当时的记录。
   - 这个特别赛季 90 分钟打平要踢点球大战：90 分钟赢 3 分，点球赢 2 分，点球输 1 分，90 分钟输 0 分。
     - 英文条目原文：the winners of the shoot-out receive two points and the losers receive one point
     - 日文条目原文：90分での勝利：3点；PK戦での勝利：2点；PK戦での敗戦：1点；90分での敗戦：0点
   - 库里只存 90 分钟的比分（`docs/ARCHITECTURE.md`：`home_goals`／`away_goals` 是「常规时间含补时，加时及点球分开处理」），没有存点球大战谁赢。照现在「赢 3 平 1 负 0」建出来的表，和官方积分榜对不上。
   - 怎么办要所有者定（不建这一季的表，还是先让程序读到点球大战谁赢）。定之前 Codex 不填这一条；T196 的其余 36 条不受影响。
   - 亚冠名额：英文条目说冠军、亚军都进亚冠精英联赛阶段；日文条目说冠军进联赛阶段、亚军打预选赛。两种说法下名额都只给两个区的第 1 名，填的数不变。
   - 12-22 补：所有者 12-20 18:29 定这次先不配、后面再补（T196 第 15 行）；12-21 21:44 改成上线前做完。点球胜负存进库归 T215-1，这一季配表归 T215-2，见 [T215](T215-shootouts-and-j1-special-season.md)。
2. **韩职各季的降级名额**：2021 季「第 12 名直接降、第 11 名打附加赛」，2022 季起「第 12 名直接降、第 10、11 名打附加赛」，是工具概括的，各季条目里没有原样读到规程原文。和大家熟知的「1+2」升降级办法（2022 年起）对得上。
3. **韩职 2026 的降级填 1，拿不准。** K1 在 2027 年扩到 14 队。
   - 条目原文：Starting with the 2027 season, K League 1 will feature 14 clubs.
   - 金泉尚武不管排第几都降级（和军队的协议到期）；最后一名只在金泉尚武不是最后一名时才打升降级附加赛。条目原文：which can only be held if Gimcheon Sangmu doesn't finish the season last at the table
   - 所以凭名次有降级危险的只有最后一名（打附加赛），填 1。金泉尚武的降级不是凭名次，没有算进去。另一种读法是 2（把金泉尚武那一个也算上）。
4. **韩职K2 2026 的降级填 1，拿不准。** 这一季规程里新加了「K2 最后一名对 K3 冠军」的升降级附加赛，所以照开季前的规程填 1。实际上这场附加赛没有踢（K3 的球队都没拿到执照），那是开季以后的事。条目里这一段是工具概括的，没有原文。另一种读法是 0。
5. **芬超 2023–2026 的上限加了欧战表现名额 1**（2023、2024 季填 9，2025、2026 季填 5）。这是照 T193 的统一写法加的。芬兰实际上几乎拿不到这个名额（要整个国家当季欧战成绩排欧洲前两名）。不加的话是 8、8、4、4。
6. **澳超的 `europe_slots` 填 6，另一种读法是 2。** 前 6 名都进季后赛（finals series），第 1、2 名首轮轮空直接进半决赛。照任务单「直接进季后赛正赛的名次」，淘汰赛（elimination finals）就是季后赛第一轮，不是外卡赛，所以填 6。如果把「首轮轮空」才算「直接进」，就是 2。`europe_ceiling` 两种读法都是 6。
7. **韩职分段时积分带入**：读到的条目里没有这一句原文。任务单「现状」第 2 条写的是「积分带入」，和库里的积分榜对得上（Claude 12-13 模拟过）。丹超、芬超的条目里有原文。
8. **丹超 2627、澳超 2627 还在踢。** 丹超 2627 的降级名额条目里没有原样读到（积分表第 11、12 名之间有一条「降入甲级」的标注，第 12 名那一行被截断），照前五季填 2。丹超 2627 的欧战名额是照 2027–28 欧冠、欧协联条目的名额分配办法推的（丹麦排第 13：冠军进欧冠附加赛，第 2 名进欧冠第二轮资格赛，第 3 名进欧协联），球队那一栏还是空的。
9. **欧战、亚冠条目里的球队名单大多是工具概括的**（页面太长，名单在 4 万字以后）。原样读到的是各国名额数和分配办法那几段。概括和原文对不上的有三处，都不影响表里的数：
   - 2023–24 欧联条目里没读到丹麦的球队（丹超 2223 那一季丹麦排第 18，照分配办法本来就没有欧联名额，杯赛冠军进欧协联，和表里的写法一致）；
   - 2025–26 欧联条目里概括出「伊尔韦斯以第 2 名身份进欧联」，和原文「芬兰欧联基本名额 0」对不上。照 2024 季条目，是库奥皮奥联赛杯赛都拿、杯赛冠军的名额顺给了第 2 名；
   - 2027–28 欧协联条目里概括出「AC奥卢以第 4 名身份参赛」，原文的分配办法里芬兰没有第 4 名这一路（这一季国际图尔库联赛杯赛都拿，名额往下顺）。
10. **2023 季韩职的亚冠名额，两个条目说法不一样**：亚冠精英条目和亚冠二级条目对「第 3 名、第 4 名各进哪一级」写法不同。两种说法下有资格的都是前 4 名里的球队（杯赛冠军浦项排第 2），表里填的 3 和 4 不变。
11. **芬超 2021 季没有踢欧战附加赛**：这一季条目里是这样概括的；联赛条目的原文却写附加赛「2019–2024」年都有。2022–23 欧协联条目里芬兰的三支队标的是杯赛冠军、第 3 名、第 4 名，没有「附加赛冠军」，和「没有踢」对得上。如果这一季其实踢了，`europe_slots` 是 2、`europe_ceiling` 是 8。
