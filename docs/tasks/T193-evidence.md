# T193 出处表：积分表要新加的 127 季

T193 任务单（`docs/tasks/T193-seasons-and-league-tables.md`）范围第 4 条要给 `data/model/league_zones.json` 新加 127 季。
开发环境不联网，所以由 Claude 备好这张表（任务单「几条总规矩」的「证据」一条）：每季一行，写明要填的数和这一季的出处。

- Codex 照表填。表里的数和库里数出来的对不上，在 PR 里列出来，由 Claude 再查。
- 已有的 15 条（英超、西甲、意甲、德甲、法甲的 2425–2627）不改，不在这张表里。
- 出处都是 2026-12-13、12-14 用只读的网页工具读的维基百科（英文为主，中超降级的规定读的是中文条目）。正在踢的季，积分表的标注更新到哪天，写在说明里。

## 每一栏怎么填

- **队数**：照任务单范围第 4 条的表。**轮数**一律是「队数 × 2 − 2」（双循环）。`regular_only` 一律填 false（任务单范围第 4 条，红线），表里不再列。
- **出处**：填进 `evidence`。用这一季的英文维基条目；说明里另外引了别的条目（中文条目、欧冠、解放者杯、亚冠条目），可以一起填进去。
- 所有的数都照**这一季开季以前定好的规程**填。开季以后才发生的事（行政降级、执照、解散、禁赛、扣分、欧足联重新平衡名额）一律不改名额，说明里写了的，只是记一笔。

### 顶级联赛：欧战、亚冠、南美解放者杯的名额

- `europe_slots`：只凭联赛名次就一定拿到资格的名次数。不算欧战表现名额，不算杯赛名额往下顺。
- `europe_ceiling`：最好的情况下还能拿到资格的最后一个名次。算进去的有五样：
  1. **杯赛名额往下顺**：国内杯赛冠军（巴甲还有巴西杯亚军）已经凭联赛名次拿到资格时，名额给下一个名次。
  2. **欧战表现名额**（European Performance Spot）：从 2024–25 欧战起，每年上一季欧战成绩最好的两个国家各多一个欧冠联赛阶段名额。跨年联赛从 2324 季算，自然年联赛（挪超、瑞超）从 2023 季算。开季时谁都可能拿到，所以凡是参加欧足联赛事的联赛，上限都加 1。
     - 出处：https://en.wikipedia.org/wiki/2024%E2%80%9325_UEFA_Champions_League ，原文：The two associations who obtained the most coefficient points in the 2023–24 season each had one European Performance Spot into the league phase.
     - 2027–28 欧冠条目写明照旧。
     - 名额给「排在欧冠名额后面的下一个名次」：原文没有这一句，是照 2024–25 的实际例子推的（多特蒙德、博洛尼亚都是联赛第 5 名进欧冠）。见文末存疑第 1 条。
  3. **联赛自己办的欧战附加赛**：荷甲第 4–7 名或 5–8 名，算进上限。
  4. **南美解放者杯卫冕冠军**：卫冕冠军已凭名次拿到资格时，名额给下一个名次。
     - 出处：https://en.wikipedia.org/wiki/Copa_Libertadores ，原文：if the title holders qualify for the tournament through their domestic performance（……）an additional entry is granted to the next eligible team.
  5. **南美杯冠军**已凭国内赛事成绩获得解放者杯资格时，空出的名额给巴甲排名最高、尚未入围的球队。
     - [2024 年巴甲规程第 1 款原文转载](https://www.netvasco.com.br/n/349074/g6-do-brasileiro-pode-virar-g9-veja-os-cenarios)同时列出解放者杯和南美杯冠军。
     - [2021 年前 6 名最多顺至第 9 名](https://mais.opovo.com.br/colunistas/fernando-graziani/2021/09/23/como-o-g-6-pode-virar-g-9-na-serie-a-e-deixar-fortaleza-e-ceara-ainda-mais-perto-de-competicoes-internacionais.html)，[2026 年前 5 名最多顺至第 9 名](https://www.netvasco.com.br/n/395884/zona-de-classificacao-do-brasileiro-para-a-libertadores-pode-virar-g9-veja-cenarios)。2022、2023、2025、2027 年的递补规则照这几年的写法推算。
- 不算的：
  - 欧冠、欧联冠军凭冠军身份拿到的名额，和由此「重新平衡」让别人从资格赛升进正赛（不改变哪几个名次有资格）；
  - 亚冠卫冕冠军顶掉本国联赛最后一个名额（只会让名额变少）；
  - 海湾俱乐部杯（不是亚足联的赛事）。
- 亚冠：亚冠、亚冠精英（含附加赛、预选赛）和亚冠二级都算。
- `relegation_slots`：降级名额，含降级附加赛名额。

### 二级联赛：升级名额

- 任务单定的写法：`europe_slots` 填直接升级名额，`europe_ceiling` 填升级附加赛的最后一个名次，`relegation_slots` 填降级名额（含附加赛）。
- **B 队、预备队不能升级**（葡甲、德丙、荷乙）：它们占了升级区时，名额往下顺，道理和顶级联赛的杯赛名额往下顺一样。`europe_ceiling` 按最好的情况（这些队都在升级区里）往下加，每季有几支就加几。
  - 葡甲：葡甲条目原文 The B teams cannot be promoted to Liga Portugal；往下顺的例子是 2015–16 季，波尔图 B 拿第一，原文：Chaves and Feirense finished in the second and third places, respectively, securing promotion.
  - 德丙：3. Liga 条目原文 The teams which are not reserve teams of Bundesliga teams among the 20 teams in the league compete for promotion。往下顺的例子是 2022–23 季：弗赖堡二队第 2，升级的是第 1、3 名，第 4 名打附加赛。
- **荷乙**：阶段冠军排在任何名次都能进升级附加赛，青年队（Jong）不能升级，所以任何名次都有可能，填程序允许的最大值 19（`europe_ceiling` 要小于「队数 − 降级名额」= 20）。荷乙不降级，填 0（任务单）。
- **日乙**：拿不到 J1 执照的球队不能进附加赛，但名额**不**往下顺，上限不加。J2 League 条目原文：they are not allowed in the playoffs and will not be replaced by other clubs。

## 检查

程序读积分表时有一条检查：`europe_slots ≤ europe_ceiling < 队数 − relegation_slots`，出处必须是 https 链接。
加上任务单的队数，127 季逐条查过：缺 0，错 0。

## 127 季

### 英超

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 20 | 38 | 5 | 7 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Premier_League | 欧冠 1–4、欧联 5；足总杯冠军（欧联）、联赛杯冠军（欧协联附加赛）已凭名次拿到资格时名额往下顺，最低到第 7 名（这一季利物浦两杯都拿，第 6、7 名补上）；18–20 降级 |
| 2223 | 20 | 38 | 5 | 7 | 3 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Premier_League | 同上；曼城（足总杯）、曼联（联赛杯）都已凭名次拿到资格，第 6、7 名补上；18–20 降级 |
| 2324 | 20 | 38 | 5 | 8 | 3 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Premier_League | 欧冠 1–4、欧联 5；两杯名额往下顺到第 7 名，再加欧战表现名额到第 8 名（这一季英格兰没拿到，欧冠仍是 1–4）；18–20 降级 |

### 西甲

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 20 | 38 | 6 | 7 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_La_Liga | 欧冠 1–4、欧联 5、欧协联 6；国王杯冠军（欧联）已凭名次拿到资格时名额往下顺（这一季贝蒂斯第 5 拿杯，第 6、7 名补上）；18–20 降级 |
| 2223 | 20 | 38 | 6 | 7 | 3 | https://en.wikipedia.org/wiki/2022%E2%80%9323_La_Liga | 同上；皇马（第 2）拿国王杯，欧联顺到第 6、欧协联顺到第 7；塞维利亚凭欧联冠军进欧冠，不占联赛名次；18–20 降级 |
| 2324 | 20 | 38 | 6 | 8 | 3 | https://en.wikipedia.org/wiki/2023%E2%80%9324_La_Liga | 同上，加欧战表现名额到第 8 名；毕尔巴鄂竞技（第 5）拿国王杯，第 6、7 名补上；18–20 降级 |

### 意甲

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 20 | 38 | 6 | 7 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Serie_A | 欧冠 1–4、欧联 5、欧协联 6；意大利杯冠军（欧联）已凭名次拿到资格时名额往下顺（这一季国际米兰第 2 拿杯，第 6、7 名补上）；18–20 降级 |
| 2223 | 20 | 38 | 6 | 7 | 3 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Serie_A | 同上；国际米兰（第 3）拿意大利杯，第 6、7 名补上；尤文图斯后来被欧足联禁赛是开季以后的事，不改名额；第 17、18 名同分加赛定谁降级，降级仍是 3 个（18–20） |
| 2324 | 20 | 38 | 6 | 8 | 3 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Serie_A | 欧冠 1–4、欧联 5、欧协联 6，加欧战表现名额（这一季意大利拿到，欧冠 1–5）；尤文图斯拿意大利杯，名额顺到第 7、8 名；18–20 降级 |

### 德甲

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 18 | 34 | 6 | 7 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Bundesliga | 欧冠 1–4、欧联 5、欧协联 6；德国杯冠军（欧联）已凭名次拿到资格时名额往下顺（这一季莱比锡第 4 拿杯，第 6、7 名补上）；法兰克福凭欧联冠军进欧冠，不占联赛名次；17–18 降级、16 打升降级附加赛 |
| 2223 | 18 | 34 | 6 | 7 | 3 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Bundesliga | 同上；莱比锡（第 3）拿德国杯，第 6、7 名补上；17–18 降级、16 打附加赛 |
| 2324 | 18 | 34 | 6 | 8 | 3 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Bundesliga | 同上，加欧战表现名额（这一季德国拿到，欧冠 1–5）；勒沃库森拿德国杯，名额顺到第 7、8 名；17–18 降级、16 打附加赛 |

### 法甲

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 20 | 38 | 5 | 6 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Ligue_1 | 欧冠 1–2 小组赛、3 资格赛，欧联 4，欧协联 5；法国杯冠军（欧联）已凭名次拿到资格时名额往下顺到第 6 名（这一季南特第 9 拿杯，没往下顺；往下顺的写法见 2324 那季）；19–20 降级、18 打附加赛 |
| 2223 | 20 | 38 | 5 | 6 | 4 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Ligue_1 | 名额同上（法国杯冠军图卢兹第 13，没往下顺）；法甲下一季减到 18 队，这一季 17–20 直接降级、不打附加赛 |
| 2324 | 18 | 34 | 6 | 8 | 3 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Ligue_1 | 欧冠 1–3 联赛阶段、4 资格赛，欧联 5，欧协联 6；巴黎（第 1）拿法国杯，欧联顺到第 6、欧协联顺到第 7，再加欧战表现名额到第 8 名；17–18 降级、16 打附加赛 |

### 英冠

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 24 | 46 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_EFL_Championship | 1–2 直接升级，3–6 打升级附加赛，22–24 降级 |
| 2223 | 24 | 46 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2022%E2%80%9323_EFL_Championship | 1–2 直接升级，3–6 打升级附加赛，22–24 降级 |
| 2324 | 24 | 46 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2023%E2%80%9324_EFL_Championship | 1–2 直接升级，3–6 打升级附加赛，22–24 降级 |
| 2425 | 24 | 46 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2024%E2%80%9325_EFL_Championship | 1–2 直接升级，3–6 打升级附加赛，22–24 降级 |
| 2526 | 24 | 46 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2025%E2%80%9326_EFL_Championship | 1–2 直接升级，3–6 打升级附加赛，22–24 降级；南安普顿后来被取消附加赛资格是赛后的事，不改名额 |
| 2627 | 24 | 46 | 2 | 8 | 3 | https://en.wikipedia.org/wiki/2026%E2%80%9327_EFL_Championship | 进行中：1–2 直接升级，升级附加赛扩成 6 队（3–4 名进半决赛，5–8 名打四分之一决赛；条目导语原文：This is the first season following the expansion of the post season play-offs from four teams to six）；22–24 降级 |

### 英甲

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 24 | 46 | 2 | 6 | 4 | https://en.wikipedia.org/wiki/2021%E2%80%9322_EFL_League_One | 1–2 直接升级，3–6 打升级附加赛，21–24 降级 |
| 2223 | 24 | 46 | 2 | 6 | 4 | https://en.wikipedia.org/wiki/2022%E2%80%9323_EFL_League_One | 1–2 直接升级，3–6 打升级附加赛，21–24 降级 |
| 2324 | 24 | 46 | 2 | 6 | 4 | https://en.wikipedia.org/wiki/2023%E2%80%9324_EFL_League_One | 1–2 直接升级，3–6 打升级附加赛，21–24 降级 |
| 2425 | 24 | 46 | 2 | 6 | 4 | https://en.wikipedia.org/wiki/2024%E2%80%9325_EFL_League_One | 1–2 直接升级，3–6 打升级附加赛，21–24 降级 |
| 2526 | 24 | 46 | 2 | 6 | 4 | https://en.wikipedia.org/wiki/2025%E2%80%9326_EFL_League_One | 1–2 直接升级，3–6 打升级附加赛，21–24 降级 |
| 2627 | 24 | 46 | 2 | 6 | 4 | https://en.wikipedia.org/wiki/2026%E2%80%9327_EFL_League_One | 进行中：1–2 直接升级，3–6 打升级附加赛（条目没写这一季附加赛改制）；21–24 降级 |

### 德乙

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 18 | 34 | 2 | 3 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_2._Bundesliga | 1–2 直接升级，3 和德甲第 16 名打附加赛；16 和德丙第 3 名打附加赛，17–18 直接降级 |
| 2223 | 18 | 34 | 2 | 3 | 3 | https://en.wikipedia.org/wiki/2022%E2%80%9323_2._Bundesliga | 1–2 直接升级，3 和德甲第 16 名打附加赛；16 和德丙第 3 名打附加赛，17–18 直接降级 |
| 2324 | 18 | 34 | 2 | 3 | 3 | https://en.wikipedia.org/wiki/2023%E2%80%9324_2._Bundesliga | 1–2 直接升级，3 和德甲第 16 名打附加赛；16 和德丙第 3 名打附加赛，17–18 直接降级 |
| 2425 | 18 | 34 | 2 | 3 | 3 | https://en.wikipedia.org/wiki/2024%E2%80%9325_2._Bundesliga | 1–2 直接升级，3 和德甲第 16 名打附加赛；16 和德丙第 3 名打附加赛，17–18 直接降级 |
| 2526 | 18 | 34 | 2 | 3 | 3 | https://en.wikipedia.org/wiki/2025%E2%80%9326_2._Bundesliga | 1–2 直接升级，3 和德甲第 16 名打附加赛；16 和德丙第 3 名打附加赛，17–18 直接降级 |
| 2627 | 18 | 34 | 2 | 3 | 3 | https://en.wikipedia.org/wiki/2026%E2%80%9327_2._Bundesliga | 进行中：1–2 直接升级，3 和德甲第 16 名打附加赛；16 和德丙第 3 名打附加赛，17–18 直接降级 |

### 德丙

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2223 | 20 | 38 | 2 | 5 | 4 | https://en.wikipedia.org/wiki/2022%E2%80%9323_3._Liga | 1–2 直接升级，3 和德乙第 16 名打附加赛，17–20 降级；这一季的预备队是多特蒙德二队、弗赖堡二队，预备队不能升级，名额往下顺（3. Liga 条目原文：The teams which are not reserve teams of Bundesliga teams among the 20 teams in the league compete for promotion），最好情况预备队都在前三，上限按预备队个数往下加；这一季第 2 名就是弗赖堡二队，实际升级的是第 1、3 名，第 4 名打附加赛 |
| 2324 | 20 | 38 | 2 | 5 | 4 | https://en.wikipedia.org/wiki/2023%E2%80%9324_3._Liga | 1–2 直接升级，3 和德乙第 16 名打附加赛，17–20 降级；这一季的预备队是多特蒙德二队、弗赖堡二队，预备队不能升级，名额往下顺（3. Liga 条目原文：The teams which are not reserve teams of Bundesliga teams among the 20 teams in the league compete for promotion），最好情况预备队都在前三，上限按预备队个数往下加 |
| 2425 | 20 | 38 | 2 | 6 | 4 | https://en.wikipedia.org/wiki/2024%E2%80%9325_3._Liga | 1–2 直接升级，3 和德乙第 16 名打附加赛，17–20 降级；这一季的预备队是多特蒙德二队、汉诺威二队、斯图加特二队，预备队不能升级，名额往下顺（3. Liga 条目原文：The teams which are not reserve teams of Bundesliga teams among the 20 teams in the league compete for promotion），最好情况预备队都在前三，上限按预备队个数往下加 |
| 2526 | 20 | 38 | 2 | 5 | 4 | https://en.wikipedia.org/wiki/2025%E2%80%9326_3._Liga | 1–2 直接升级，3 和德乙第 16 名打附加赛，17–20 降级；这一季的预备队是霍芬海姆二队、斯图加特二队，预备队不能升级，名额往下顺（3. Liga 条目原文：The teams which are not reserve teams of Bundesliga teams among the 20 teams in the league compete for promotion），最好情况预备队都在前三，上限按预备队个数往下加；1860 慕尼黑（第 8）没拿到执照被降级、第 17 名保级，是赛后的事，不改名额 |
| 2627 | 20 | 38 | 2 | 5 | 4 | https://en.wikipedia.org/wiki/2026%E2%80%9327_3._Liga | 进行中（积分表更新到 2026-12-13）：1–2 直接升级，3 和德乙第 16 名打附加赛，17–20 降级；预备队（霍芬海姆二队、斯图加特二队）不能升级，名额往下顺（3. Liga 条目原文：The teams which are not reserve teams of Bundesliga teams among the 20 teams in the league compete for promotion），最好情况两支预备队都在前三，上限到第 5 名 |

### 法乙

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 20 | 38 | 2 | 5 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Ligue_2 | 1–2 直接升级，3–5 打升级附加赛（赢家和法甲第 18 名打）；18 和第三级第 3 名打降级附加赛，19–20 直接降级 |
| 2223 | 20 | 38 | 2 | 2 | 4 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Ligue_2 | 法甲下一季减到 18 队，这一季只升 2 个、没有升级附加赛（页面原文：there were no play-offs held after the end of the regular season）；降 4 个（17–20）；索肖（第 9）被行政降级、第 17 名保级，是赛后的事，不改名额 |
| 2324 | 20 | 38 | 2 | 5 | 4 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Ligue_2 | 1–2 直接升级，3–5 和法甲第 16 名打附加赛；法乙下一季减到 18 队，最后 4 名降级（页面原文：The four last teams were relegated）；波尔多（第 12）被降级是赛后的事 |
| 2425 | 18 | 34 | 2 | 5 | 3 | https://en.wikipedia.org/wiki/2024%E2%80%9325_Ligue_2 | 1–2 直接升级，3–5 打升级附加赛；16 和第三级第 3 名打降级附加赛，17–18 直接降级；阿雅克修（第 12）、马蒂格（第 17）被行政降级是赛后的事 |
| 2526 | 18 | 34 | 2 | 5 | 3 | https://en.wikipedia.org/wiki/2025%E2%80%9326_Ligue_2 | 同上：1–2 直接升级，3（半决赛起）、4–5（四分之一决赛起）打升级附加赛；16 打降级附加赛，17–18 直接降级 |
| 2627 | 18 | 34 | 2 | 5 | 3 | https://en.wikipedia.org/wiki/2026%E2%80%9327_Ligue_2 | 进行中：1–2 直接升级，3 进升级附加赛半决赛、4–5 进四分之一决赛；16 打降级附加赛，17–18 降级 |

### 荷甲

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 18 | 34 | 3 | 8 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Eredivisie | 欧冠 1 小组赛、2 第三轮资格赛，欧协联 3（第三轮资格赛），4–7 打欧战附加赛（联赛自己办）；荷兰杯冠军（欧联附加赛）已凭名次拿到资格时名额往下顺一位，附加赛顺到第 8 名（积分表注释：杯赛冠军 PSV 凭名次进欧冠，名额给第 3 名；积分表第 4 名欧协联、5–8 打附加赛）；16 打升降级附加赛，17–18 降级 |
| 2223 | 18 | 34 | 3 | 8 | 3 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Eredivisie | 名额同上；积分表第 3 名欧联附加赛、第 4 名欧协联、5–8 打欧战附加赛（杯赛冠军的名额往下顺了一位）；16 打升降级附加赛，17–18 降级 |
| 2324 | 18 | 34 | 4 | 10 | 3 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Eredivisie | 欧冠 1–2 联赛阶段、3 第三轮资格赛，欧联 4（第二轮资格赛），5–8 打欧战附加赛；荷兰杯冠军（欧联联赛阶段）已凭名次拿到资格时名额往下顺一位，再加欧战表现名额，最远到第 10 名（积分表注释：杯赛冠军费耶诺德凭名次进欧冠，第 4 名进欧联联赛阶段、第 5 名欧联资格赛、6–9 打附加赛）；16 打升降级附加赛，17–18 降级；维特斯被扣 18 分照积分表 |
| 2425 | 18 | 34 | 4 | 10 | 3 | https://en.wikipedia.org/wiki/2024%E2%80%9325_Eredivisie | 名额同上；杯赛冠军前进之鹰第 7（积分表标欧联联赛阶段），附加赛是 5–6、8–9 名；欧战表现名额按开季时的规矩算进上限；16 打升降级附加赛，17–18 降级 |
| 2526 | 18 | 34 | 4 | 10 | 3 | https://en.wikipedia.org/wiki/2025%E2%80%9326_Eredivisie | 名额同上；积分表第 7 名以荷兰杯冠军身份进欧联联赛阶段，附加赛是 5–6、8–9 名；16 打升降级附加赛，17–18 降级 |
| 2627 | 18 | 34 | 3 | 9 | 3 | https://en.wikipedia.org/wiki/2026%E2%80%9327_Eredivisie | 进行中（积分表更新到 2026-12-13）：欧冠 1 联赛阶段、2 第三轮资格赛，欧联 3（第二轮资格赛），4–7 打欧战附加赛；杯赛冠军的名额往下顺一位、再加欧战表现名额，最远到第 9 名；16 打升降级附加赛，17–18 降级 |

### 荷乙

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 20 | 38 | 2 | 19 | 0 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Eerste_Divisie | 1–2 直接升级，升级附加赛 6 个名额（这一季 3–6、8–9 名，第 7 名是青年队）；阶段冠军可以排在任何名次，青年队（Jong）不能升级、名额往下顺（积分表原文：Reserve teams are not eligible to be promoted），最好情况任何名次都可能进附加赛，填程序允许的最大值 19；荷乙不降级，填 0（任务单；积分表没有名次标降级） |
| 2223 | 20 | 38 | 2 | 19 | 0 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Eerste_Divisie | 1–2 直接升级，升级附加赛 6 个名额（这一季 3–8 名）；阶段冠军可以排在任何名次，青年队（Jong）不能升级、名额往下顺（积分表原文：Reserve teams are not eligible to be promoted），最好情况任何名次都可能进附加赛，填程序允许的最大值 19；荷乙不降级，填 0（任务单；积分表没有名次标降级） |
| 2324 | 20 | 38 | 2 | 19 | 0 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Eerste_Divisie | 1–2 直接升级，升级附加赛 6 个名额（这一季 3–8 名）；阶段冠军可以排在任何名次，青年队（Jong）不能升级、名额往下顺（积分表原文：Reserve teams are not eligible to be promoted），最好情况任何名次都可能进附加赛，填程序允许的最大值 19；荷乙不降级，填 0（任务单；积分表没有名次标降级） |
| 2425 | 20 | 38 | 2 | 19 | 0 | https://en.wikipedia.org/wiki/2024%E2%80%9325_Eerste_Divisie | 1–2 直接升级，升级附加赛 6 个名额（这一季 3–7、9 名）；阶段冠军可以排在任何名次，青年队（Jong）不能升级、名额往下顺（积分表原文：Reserve teams are not eligible to be promoted），最好情况任何名次都可能进附加赛，填程序允许的最大值 19；荷乙不降级，填 0（任务单；积分表没有名次标降级） |
| 2526 | 20 | 38 | 2 | 19 | 0 | https://en.wikipedia.org/wiki/2025%E2%80%9326_Eerste_Divisie | 1–2 直接升级，升级附加赛 6 个名额（这一季 3–4 名进四分之一决赛，5–6、8–9 名打第一轮，第 7 名是青年队）；阶段冠军可以排在任何名次，青年队（Jong）不能升级、名额往下顺（积分表原文：Reserve teams are not eligible to be promoted），最好情况任何名次都可能进附加赛，填程序允许的最大值 19；荷乙不降级，填 0（任务单；积分表没有名次标降级） |
| 2627 | 20 | 38 | 2 | 19 | 0 | https://en.wikipedia.org/wiki/2026%E2%80%9327_Eerste_Divisie | 进行中（积分表更新到 2026-12-11）：1–2 直接升级，升级附加赛 6 个名额（现在是 3–7、9 名，第 8 名是青年队）；阶段冠军可以排在任何名次，青年队（Jong）不能升级、名额往下顺（积分表原文：Reserve teams are not eligible to be promoted），最好情况任何名次都可能进附加赛，填程序允许的最大值 19；荷乙不降级，填 0（任务单；积分表没有名次标降级） |

### 葡超

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 18 | 34 | 5 | 6 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Primeira_Liga | 欧冠 1–2 小组赛、3 第三轮资格赛，欧协联 4（第三轮资格赛）、5（第二轮资格赛）；葡萄牙杯冠军（欧联小组赛）已凭名次拿到资格时名额往下顺到第 6 名（积分表注释：杯赛冠军波尔图凭名次进欧冠，第 4 名进欧联、欧协联顺到第 5、6 名）；16 打降级附加赛，17–18 降级 |
| 2223 | 18 | 34 | 5 | 6 | 3 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Primeira_Liga | 名额同上；积分表同样是第 4 名欧联、第 5、6 名欧协联（杯赛冠军的名额往下顺了一位，这一季积分表没有注释）；16 打降级附加赛，17–18 降级 |
| 2324 | 18 | 34 | 4 | 6 | 3 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Primeira_Liga | 欧冠 1 联赛阶段、2 第三轮资格赛，欧联 3（第二轮资格赛），欧协联 4；葡萄牙杯冠军（欧联联赛阶段）已凭名次拿到资格时名额往下顺一位，再加欧战表现名额，最远到第 6 名（这一季杯赛冠军波尔图第 3，欧联资格赛顺到第 4、欧协联顺到第 5；本菲卡因欧联冠军亚特兰大的名额从资格赛升进联赛阶段，不算）；16 打降级附加赛，17–18 降级 |
| 2425 | 18 | 34 | 4 | 6 | 3 | https://en.wikipedia.org/wiki/2024%E2%80%9325_Primeira_Liga | 名额同上；杯赛冠军体育在前两名，欧联联赛阶段名额给第 3 名（积分表注释），往下顺到第 5 名；欧战表现名额按开季时的规矩算进上限；16 打降级附加赛，17 降级，18 博阿维斯塔另被行政降级 |
| 2526 | 18 | 34 | 4 | 6 | 3 | https://en.wikipedia.org/wiki/2025%E2%80%9326_Primeira_Liga | 积分表：欧冠 1–2 联赛阶段，欧联 3（第二轮资格赛），欧协联 4；杯赛名额和欧战表现名额同上，最远到第 6 名（积分表没有杯赛注释）；16 打降级附加赛，17–18 降级 |
| 2627 | 18 | 34 | 5 | 7 | 3 | https://en.wikipedia.org/wiki/2026%E2%80%9327_Primeira_Liga | 进行中（积分表更新到 2026-12-13）：欧冠 1–2 联赛阶段、3 第三轮资格赛，欧联 4（第二轮资格赛），欧协联 5；积分表注释写明杯赛冠军在前三／前四／前五时名额往下顺，最远到第 6 名，再加欧战表现名额到第 7 名；16 打降级附加赛，17–18 降级 |

### 葡甲

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 18 | 34 | 2 | 5 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Liga_Portugal_2 | 1–2 直接升级，3 和葡超第 16 名打附加赛；16 和第三级第 3 名打降级附加赛，17–18 直接降级；这一季的 B 队是本菲卡 B、波尔图 B，B 队不能升级，名额往下顺（葡甲条目原文：The B teams cannot be promoted to Liga Portugal；2015–16 季的例子，原文：Chaves and Feirense finished in the second and third places, respectively, securing promotion），最好情况 B 队都在前三，上限按 B 队个数往下加 |
| 2223 | 18 | 34 | 2 | 5 | 3 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Liga_Portugal_2 | 1–2 直接升级，3 和葡超第 16 名打附加赛；16 和第三级第 3 名打降级附加赛，17–18 直接降级；这一季的 B 队是本菲卡 B、波尔图 B，B 队不能升级，名额往下顺（葡甲条目原文：The B teams cannot be promoted to Liga Portugal；2015–16 季的例子，原文：Chaves and Feirense finished in the second and third places, respectively, securing promotion），最好情况 B 队都在前三，上限按 B 队个数往下加 |
| 2324 | 18 | 34 | 2 | 5 | 3 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Liga_Portugal_2 | 1–2 直接升级，3 和葡超第 16 名打附加赛；16 和第三级第 3 名打降级附加赛，17–18 直接降级；这一季的 B 队是本菲卡 B、波尔图 B，B 队不能升级，名额往下顺（葡甲条目原文：The B teams cannot be promoted to Liga Portugal；2015–16 季的例子，原文：Chaves and Feirense finished in the second and third places, respectively, securing promotion），最好情况 B 队都在前三，上限按 B 队个数往下加 |
| 2425 | 18 | 34 | 2 | 5 | 3 | https://en.wikipedia.org/wiki/2024%E2%80%9325_Liga_Portugal_2 | 1–2 直接升级，3 和葡超第 16 名打附加赛；16 和第三级第 3 名打降级附加赛，17–18 直接降级；这一季的 B 队是本菲卡 B、波尔图 B，B 队不能升级，名额往下顺（葡甲条目原文：The B teams cannot be promoted to Liga Portugal；2015–16 季的例子，原文：Chaves and Feirense finished in the second and third places, respectively, securing promotion），最好情况 B 队都在前三，上限按 B 队个数往下加；第 17 名奥利维伦斯因博阿维斯塔没注册而保级，是赛后的事，不改名额 |
| 2526 | 18 | 34 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2025%E2%80%9326_Liga_Portugal_2 | 1–2 直接升级，3 和葡超第 16 名打附加赛；16 和第三级第 3 名打降级附加赛，17–18 直接降级；这一季的 B 队是体育 B、本菲卡 B、波尔图 B，B 队不能升级，名额往下顺（葡甲条目原文：The B teams cannot be promoted to Liga Portugal；2015–16 季的例子，原文：Chaves and Feirense finished in the second and third places, respectively, securing promotion），最好情况 B 队都在前三，上限按 B 队个数往下加 |
| 2627 | 18 | 34 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2026%E2%80%9327_Liga_Portugal_2 | 进行中（积分表更新到 2026-12-12）：1–2 直接升级，3 和葡超第 16 名打附加赛；16 打降级附加赛，17–18 降级；B 队（体育 B、本菲卡 B、波尔图 B）不能升级，名额往下顺（葡甲条目原文：The B teams cannot be promoted to Liga Portugal），最好情况三支 B 队都在前三，上限到第 6 名 |

### 俄超

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 16 | 30 | 4 | 5 | 4 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Russian_Premier_League | 开季时的规矩，用欧足联禁赛以前的积分表模板（版本 https://en.wikipedia.org/w/index.php?oldid=1060136586 ，2022-02-26 还是这一版）：欧冠 1 小组赛、2 第三轮资格赛，欧协联 3（第三轮资格赛）、4（第二轮资格赛）；国内杯冠军另有欧战名额，已凭名次拿到资格时名额往下顺到第 5 名；13–14 和甲级打降级附加赛，15–16 降级。欧足联 2022-02-28 起禁赛是开季以后的事，不改名额（任务单：2122 用开季时的规矩）；禁赛以后这一季剩下的比赛，表里照旧当有名额算（一季只有一套名额） |
| 2223 | 16 | 30 | 0 | 0 | 4 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Russian_Premier_League | 欧足联 2022-02-28 起禁赛，这一季开季以前就知道，没有欧战名额，填 0（任务单）；13–14 和甲级打降级附加赛，15–16 直接降级 |
| 2324 | 16 | 30 | 0 | 0 | 4 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Russian_Premier_League | 欧足联 2022-02-28 起禁赛，这一季开季以前就知道，没有欧战名额，填 0（任务单）；13–14 和甲级打降级附加赛，15–16 直接降级 |
| 2425 | 16 | 30 | 0 | 0 | 4 | https://en.wikipedia.org/wiki/2024%E2%80%9325_Russian_Premier_League | 欧足联 2022-02-28 起禁赛，这一季开季以前就知道，没有欧战名额，填 0（任务单）；13–14 和甲级打降级附加赛，15–16 直接降级；希姆基（第 12）被行政降级是赛后的事，不改名额 |
| 2526 | 16 | 30 | 0 | 0 | 4 | https://en.wikipedia.org/wiki/2025%E2%80%9326_Russian_Premier_League | 欧足联 2022-02-28 起禁赛，这一季开季以前就知道，没有欧战名额，填 0（任务单）；13–14 和甲级打降级附加赛，15–16 直接降级 |
| 2627 | 16 | 30 | 0 | 0 | 4 | https://en.wikipedia.org/wiki/2026%E2%80%9327_Russian_Premier_League | 欧足联 2022-02-28 起禁赛，这一季开季以前就知道，没有欧战名额，填 0（任务单）；13–14 和甲级打降级附加赛，15–16 直接降级 |

### 沙职

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2122 | 16 | 30 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2021%E2%80%9322_Saudi_Pro_League | 开季时（2021-08）的分法，照 2022 亚冠（用 2020–21 赛季）：冠军、亚军、国王杯冠军进小组赛，第 3 名打附加赛；国王杯冠军已凭名次拿到资格时名额往下顺到第 4 名；14–16 降级。亚足联改成跨年赛制是开季以后的事（2022 亚冠条目引注日期 2022-02-25），这一季最后只有联赛冠军新月和国王杯冠军费哈进了 2023–24 亚冠，不改名额 |
| 2223 | 16 | 30 | 2 | 3 | 2 | https://en.wikipedia.org/wiki/2022%E2%80%9323_Saudi_Pro_League | 2023–24 亚冠（跨年赛制第一季）用 2021–22、2022–23 两季：2022–23 季冠军进小组赛、亚军打附加赛；国王杯名额往下顺最远到第 3 名（积分表注释写第 3 名新月以 2022–23 国王杯冠军身份进小组赛，2023–24 亚冠条目写新月是 2021–22 联赛冠军；两种写法上限都按第 3 名算，偏大）；沙职下一季扩到 18 队，这一季只降 15–16 两个 |
| 2324 | 18 | 34 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2023%E2%80%9324_Saudi_Pro_League | 2024–25 亚冠精英：冠军、亚军进联赛阶段，国王杯冠军进联赛阶段，第 3 名进亚冠二级；新月包揽联赛和国王杯，杯赛名额给第 3 名、亚冠二级顺到第 4 名（2024–25 亚冠精英条目原文：the spot reserved for the King's Cup winners was transferred to the third placed team）；第 6 名的海湾俱乐部杯不算；16–18 降级 |
| 2425 | 18 | 34 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2024%E2%80%9325_Saudi_Pro_League | 2025–26 亚冠精英：1–3 名进联赛阶段，国王杯冠军进亚冠二级；国王杯冠军伊蒂哈德已凭名次拿到资格，亚冠二级给第 3 名（积分表注释原文：was passed to the third-placed team）；卫冕冠军阿赫利（第 5）按亚足联规矩顶掉第 3 名的精英名额，这条只会让名额变少，不算；第 6 名海湾俱乐部杯不算；16–18 降级 |
| 2526 | 18 | 34 | 5 | 6 | 3 | https://en.wikipedia.org/wiki/2025%E2%80%9326_Saudi_Pro_League | 2026–27 亚冠精英：1–3 名进联赛阶段、4–5 名打预选赛（卫冕冠军阿赫利本身第 3，第 4 名直接进联赛阶段），国王杯冠军进亚冠二级；国王杯冠军新月已凭名次拿到资格，亚冠二级给第 6 名（积分表注释原文：was passed to the sixth-placed team）；7–8 名海湾俱乐部杯不算；16–18 降级 |
| 2627 | 18 | 34 | 5 | 6 | 3 | https://en.wikipedia.org/wiki/2026%E2%80%9327_Saudi_Pro_League | 进行中（积分表更新到 2026-12-12）：2027–28 亚冠精英给沙特 3 个联赛阶段、2 个预选赛名额（2027–28 亚冠精英条目），积分表 1–3、4–5 名照此标；第 6 名标亚冠二级（是国王杯名额往下顺还是联赛名额，原文没写，两种情况上限都是第 6 名）；7–8 名海湾俱乐部杯不算；16–18 降级 |

### 中超

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2022 | 18 | 34 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2022_Chinese_Super_League | 2023–24 亚冠：冠军、足协杯冠军进小组赛，第 2、3 名打附加赛；足协杯冠军已凭名次拿到资格时名额往下顺到第 4 名（积分表：第 2 名以足协杯冠军身份进小组赛，3–4 名打附加赛）；降 3 个（16–18），中文条目 https://zh.wikipedia.org/wiki/2022%E5%B9%B4%E4%B8%AD%E5%9B%BD%E8%B6%B3%E7%90%83%E8%B6%85%E7%BA%A7%E8%81%94%E8%B5%9B 原文：本赛季实行“升3降3”政策，即中超最后三名降级至2023年中甲联赛；第 15 名广州城赛后解散，是赛后的事，不改名额 |
| 2023 | 16 | 30 | 3 | 4 | 2 | https://en.wikipedia.org/wiki/2023_Chinese_Super_League | 2024–25 亚冠精英：冠军进联赛阶段、亚军打附加赛，第 3 名进亚冠二级，足协杯冠军进联赛阶段（这一季申花第 5 拿杯）；足协杯冠军在前三时名额往下顺到第 4 名；降 2 个（15–16），中文条目 https://zh.wikipedia.org/wiki/2023%E5%B9%B4%E4%B8%AD%E5%9B%BD%E8%B6%B3%E7%90%83%E8%B6%85%E7%BA%A7%E8%81%94%E8%B5%9B 原文：本赛季恢复“升二降二”，即联赛最后两名直接降入下赛季中甲联赛；降级的大连人、深圳赛后解散，是赛后的事 |
| 2024 | 16 | 30 | 3 | 4 | 2 | https://en.wikipedia.org/wiki/2024_Chinese_Super_League | 2025–26 亚冠精英：名额同上；海港包揽联赛和足协杯，杯赛名额往下顺（2025–26 亚冠精英条目原文：the spot reserved for the Chinese FA Cup winners was transferred），积分表 1–2 联赛阶段、3 附加赛、4 亚冠二级；降 2 个（15–16），中文条目 https://zh.wikipedia.org/wiki/2024%E5%B9%B4%E4%B8%AD%E5%9B%BD%E8%B6%B3%E7%90%83%E8%B6%85%E7%BA%A7%E8%81%94%E8%B5%9B 原文：本赛季赛制与升降级制度…与2023年联赛完全相同；积分表只有第 16 名标降级、第 15 名没标，第 13 名沧州雄狮标解散，原文没写原因，都是赛后的事，不改名额 |
| 2025 | 16 | 30 | 2 | 3 | 2 | https://en.wikipedia.org/wiki/2025_Chinese_Super_League | 2026–27 亚冠精英：冠军和足协杯冠军进联赛阶段，第 2 名进亚冠二级（这一季足协杯冠军国安第 4）；足协杯冠军在前两名时名额往下顺到第 3 名；15–16 降级 |
| 2026 | 16 | 30 | 2 | 3 | 2 | https://en.wikipedia.org/wiki/2026_Chinese_Super_League | 2027–28 亚冠精英：名额同上（这一季足协杯冠军海港第 5）；15–16 降级；九支球队开季被扣分，照积分表 |

### 日职

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 20 | 38 | 3 | 4 | 4 | https://en.wikipedia.org/wiki/2021_J1_League | 2022 亚冠：冠军、亚军、天皇杯冠军进小组赛，第 3 名打附加赛；天皇杯冠军已凭名次拿到资格时名额往下顺到第 4 名（这一季浦和第 6 拿杯）；日职下一季减到 18 队，17–20 直接降级、不打附加赛 |
| 2022 | 18 | 34 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2022_J1_League | 2023–24 亚冠：冠军、亚军进小组赛，第 3 名打附加赛，天皇杯冠军进小组赛（这一季是乙级的甲府）；天皇杯冠军在前三时名额往下顺到第 4 名；浦和（第 9）以亚冠冠军身份顶掉第 3 名的名额（积分表注释），这条只会让名额变少，不算；16 打升降级附加赛，17–18 降级 |
| 2023 | 18 | 34 | 3 | 4 | 1 | https://en.wikipedia.org/wiki/2023_J1_League | 2024–25 亚冠精英：冠军、亚军进联赛阶段，第 3 名进亚冠二级，天皇杯冠军进联赛阶段（这一季川崎第 8）；天皇杯冠军在前三时名额往下顺到第 4 名；日职下一季扩到 20 队，这一季只降第 18 名 |
| 2024 | 20 | 38 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2024_J1_League | 名额同上；神户包揽联赛和天皇杯，杯赛名额给第 3 名、第 3 名的亚冠二级给第 4 名（积分表注释原文：was passed to the third-placed team / was passed to the fourth-placed team）；18–20 降级 |
| 2025 | 20 | 38 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2025_J1_League | 2026–27 亚冠精英：1–3 名，天皇杯冠军进亚冠二级（这一季町田第 6）；天皇杯冠军在前三时名额往下顺到第 4 名；百年构想联赛两个决赛队另占精英名额、亚冠二级冠军大阪钢巴另占名额，都不看这张积分表的名次，不算；18–20 降级 |
| 2627 | 20 | 38 | 5 | 6 | 3 | https://en.wikipedia.org/wiki/2026%E2%80%9327_J1_League | 进行中（积分表更新到 2026-12-06）：2027–28 亚冠精英给日本 3 个联赛阶段、2 个预选赛名额（2027–28 亚冠精英条目），第 4、5 名打预选赛；亚冠二级名额（天皇杯冠军往下顺还是联赛名额，原文没写）最好情况到第 6 名；18–20 降级 |

### 日乙

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 22 | 42 | 2 | 2 | 4 | https://en.wikipedia.org/wiki/2021_J2_League | 日职下一季减到 18 队，这一季只升 2 个、不打升级附加赛；降 4 个到 J3（19–22） |
| 2022 | 22 | 42 | 2 | 6 | 2 | https://en.wikipedia.org/wiki/2022_J2_League | 1–2 直接升级，3–6 打升级附加赛（赢家再和日职第 16 名打）；21–22 降级 |
| 2023 | 22 | 42 | 2 | 6 | 2 | https://en.wikipedia.org/wiki/2023_J2_League | 1–2 直接升级，3–6 打升级附加赛（赢家直接升级，日职下一季扩到 20 队）；21–22 降级 |
| 2024 | 20 | 38 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2024_J2_League | 1–2 直接升级，3–6 打升级附加赛（赢家直接升级）；18–20 降级 |
| 2025 | 20 | 38 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2025_J2_League | 1–2 直接升级，3–6 打升级附加赛（赢家直接升级）；18–20 降级 |
| 2627 | 20 | 38 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2026%E2%80%9327_J2_League | 进行中：1–2 直接升级，3–6 打升级附加赛（3 对 6、4 对 5，决赛赢家升级）；18–20 降到 J3；拿不到 J1 执照的球队不能进附加赛、名额不往下顺（J2 League 条目原文：they are not allowed in the playoffs and will not be replaced by other clubs），上限不加 |

### 挪超

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 16 | 30 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2021_Eliteserien | 欧冠 1（第一轮资格赛），欧协联 2–3（第二轮资格赛）；挪威杯冠军另有欧协联名额，已凭名次拿到资格时名额往下顺到第 4 名（积分表注释原文：the last European spot was passed down to the fourth placed team）；14 打降级附加赛，15–16 降级 |
| 2022 | 16 | 30 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2022_Eliteserien | 欧冠 1（第二轮资格赛），欧协联 2–3；杯赛名额往下顺最远到第 4 名；14 打降级附加赛，15–16 降级 |
| 2023 | 16 | 30 | 3 | 5 | 3 | https://en.wikipedia.org/wiki/2023_Eliteserien | 名额同上，再加欧战表现名额（2024–25 欧战起，日历年联赛从 2023 季算），最远到第 5 名（这一季挪威杯冠军莫尔德第 5，进欧联第二轮资格赛）；14 打降级附加赛，15–16 降级 |
| 2024 | 16 | 30 | 4 | 6 | 3 | https://en.wikipedia.org/wiki/2024_Eliteserien | 欧冠 1（附加赛轮）、2（第二轮资格赛），欧协联 3–4；挪威杯冠军（欧联）已凭名次拿到资格时名额往下顺，再加欧战表现名额，最远到第 6 名（这一季杯赛冠军腓特烈斯塔第 6）；14 打降级附加赛，15–16 降级 |
| 2025 | 16 | 30 | 4 | 6 | 3 | https://en.wikipedia.org/wiki/2025_Eliteserien | 积分表：欧冠 1–2（第 2 名因欧足联重新平衡进联赛路线第三轮资格赛），欧联 3，欧协联 4；挪威杯冠军是甲级的利勒斯特罗姆；杯赛名额、欧战表现名额同上，最远到第 6 名；14 打降级附加赛，15–16 降级 |
| 2026 | 16 | 30 | 4 | 6 | 3 | https://en.wikipedia.org/wiki/2026_Eliteserien | 欧冠 1–2，欧协联 3–4；杯赛名额、欧战表现名额同上，最远到第 6 名（积分表杯赛那一行还没启用）；14 打降级附加赛，15–16 降级 |

### 瑞超

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 16 | 30 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2021_Allsvenskan | 欧冠 1（第一轮资格赛），欧协联 2–3；瑞典杯冠军（欧协联）已凭名次拿到资格时名额往下顺到第 4 名（积分表注释：杯赛冠军马尔默第 1，原文 the last Conference League second qualifying round spot was passed to the fourth-placed team）；14 打降级附加赛，15–16 降级 |
| 2022 | 16 | 30 | 3 | 4 | 3 | https://en.wikipedia.org/wiki/2022_Allsvenskan | 名额同上（杯赛冠军哈肯第 1，名额顺到第 4 名，积分表注释）；14 打降级附加赛，15–16 降级 |
| 2023 | 16 | 30 | 3 | 5 | 3 | https://en.wikipedia.org/wiki/2023_Allsvenskan | 欧冠 1，欧协联 2–3，瑞典杯冠军进欧联（这一季马尔默第 1 拿杯，欧联给第 2、欧协联顺到第 4，积分表注释）；再加欧战表现名额，最远到第 5 名；14 打降级附加赛，15–16 降级 |
| 2024 | 16 | 30 | 3 | 5 | 3 | https://en.wikipedia.org/wiki/2024_Allsvenskan | 名额同上（杯赛冠军哈肯第 8，进欧联第一轮资格赛）；最远到第 5 名；14 打降级附加赛，15–16 降级 |
| 2025 | 16 | 30 | 3 | 5 | 3 | https://en.wikipedia.org/wiki/2025_Allsvenskan | 名额同上（杯赛冠军米耶尔比第 1，欧联给第 2、欧协联顺到第 4，积分表注释）；最远到第 5 名；14 打降级附加赛，15–16 降级 |
| 2026 | 16 | 30 | 3 | 5 | 3 | https://en.wikipedia.org/wiki/2026_Allsvenskan | 名额同上（欧冠 1，欧协联 2–3；积分表杯赛那一行还没启用）；最远到第 5 名；14 打降级附加赛，15–16 降级 |

### 挪甲

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 16 | 30 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2021_Norwegian_First_Division | 1–2 直接升级，3–6 打升级附加赛（赢家和挪超第 14 名打）；14 打降级附加赛，15–16 直接降级 |
| 2022 | 16 | 30 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2022_Norwegian_First_Division | 1–2 直接升级，3–6 打升级附加赛（赢家和挪超第 14 名打）；14 打降级附加赛，15–16 直接降级 |
| 2023 | 16 | 30 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2023_Norwegian_First_Division | 1–2 直接升级，3–6 打升级附加赛（赢家和挪超第 14 名打）；14 打降级附加赛，15–16 直接降级 |
| 2024 | 16 | 30 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2024_Norwegian_First_Division | 1–2 直接升级，3–6 打升级附加赛（赢家和挪超第 14 名打）；14 打降级附加赛，15–16 直接降级 |
| 2025 | 16 | 30 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2025_Norwegian_First_Division | 1–2 直接升级，3–6 打升级附加赛（赢家和挪超第 14 名打）；14 打降级附加赛，15–16 直接降级 |
| 2026 | 16 | 30 | 2 | 6 | 3 | https://en.wikipedia.org/wiki/2026_Norwegian_First_Division | 1–2 直接升级，3–6 打升级附加赛（赢家和挪超第 14 名打）；14 打降级附加赛，15–16 直接降级 |

### 瑞典超甲

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 16 | 30 | 2 | 3 | 4 | https://en.wikipedia.org/wiki/2021_Superettan | 1–2 直接升级，3 和瑞超第 14 名打附加赛；13–14 和第三级打降级附加赛，15–16 直接降级 |
| 2022 | 16 | 30 | 2 | 3 | 4 | https://en.wikipedia.org/wiki/2022_Superettan | 1–2 直接升级，3 和瑞超第 14 名打附加赛；13–14 和第三级打降级附加赛，15–16 直接降级；条目「球队」一节写成前三直接升级，和积分表、下一季瑞超条目对不上，照积分表（实际升级的是第 1、2 名，第 3 名厄斯特打附加赛） |
| 2023 | 16 | 30 | 2 | 3 | 4 | https://en.wikipedia.org/wiki/2023_Superettan | 1–2 直接升级，3 和瑞超第 14 名打附加赛；13–14 和第三级打降级附加赛，15–16 直接降级 |
| 2024 | 16 | 30 | 2 | 3 | 4 | https://en.wikipedia.org/wiki/2024_Superettan | 1–2 直接升级，3 和瑞超第 14 名打附加赛；13–14 和第三级打降级附加赛，15–16 直接降级 |
| 2025 | 16 | 30 | 2 | 3 | 4 | https://en.wikipedia.org/wiki/2025_Superettan | 1–2 直接升级，3 和瑞超第 14 名打附加赛；13–14 和第三级打降级附加赛，15–16 直接降级 |
| 2026 | 16 | 30 | 2 | 4 | 4 | https://en.wikipedia.org/wiki/2026_Superettan | 这一季已踢完：1–2 直接升级，3–4 打升级附加赛（积分表：Qualification for the Allsvenskan play-off）；13–14 和第三级打降级附加赛，15–16 降级 |

### 巴甲

| 季 | 队数 | 轮数 | europe_slots | europe_ceiling | relegation_slots | 出处 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 20 | 38 | 6 | 9 | 4 | https://en.wikipedia.org/wiki/2021_Campeonato_Brasileiro_S%C3%A9rie_A | 解放者杯 1–4 小组赛、5–6 第二阶段；巴西杯冠军（小组赛）和解放者杯卫冕冠军已凭名次拿到资格时各往下顺一位，最远到第 9 名（解放者杯条目原文：an additional entry is granted to the next eligible team；这一季米内罗竞技第 1 拿巴西杯、帕尔梅拉斯第 3 是卫冕冠军，积分表 1–6 小组赛、7–8 第二阶段）；南美杯冠军已凭名次拿到资格时也往下顺一位；17–20 降级 |
| 2022 | 20 | 38 | 6 | 9 | 4 | https://en.wikipedia.org/wiki/2022_Campeonato_Brasileiro_S%C3%A9rie_A | 名额同上；弗拉门戈（第 5）同时拿解放者杯和巴西杯，巴西杯名额给联赛排名最高、还没拿到资格的球队（积分表注释原文：was passed over to the league's best placed team not already qualified），积分表 1–6 小组赛、7–8 第二阶段；南美杯冠军已凭名次拿到资格时也往下顺一位；17–20 降级 |
| 2023 | 20 | 38 | 6 | 9 | 4 | https://en.wikipedia.org/wiki/2023_Campeonato_Brasileiro_S%C3%A9rie_A | 名额同上；巴西杯冠军圣保罗第 11、卫冕冠军弗鲁米嫩塞第 7，都没往下顺，积分表 1–4 小组赛、5–6 第二阶段；南美杯冠军已凭名次拿到资格时也往下顺一位；17–20 降级 |
| 2024 | 20 | 38 | 6 | 9 | 4 | https://en.wikipedia.org/wiki/2024_Campeonato_Brasileiro_S%C3%A9rie_A | 名额同上；博塔弗戈（第 1）拿解放者杯、弗拉门戈（第 3）拿巴西杯，往下顺两位，积分表 1–6 小组赛、7–8 第二阶段；南美杯冠军已凭名次拿到资格时也往下顺一位；17–20 降级 |
| 2025 | 20 | 38 | 6 | 9 | 4 | https://en.wikipedia.org/wiki/2025_Campeonato_Brasileiro_S%C3%A9rie_A | 名额同上；弗拉门戈以解放者杯冠军身份进（联赛名次在前六），往下顺一位，积分表 1–5 小组赛、6–7 第二阶段；巴西杯冠军科林蒂安第 13；南美杯冠军已凭名次拿到资格时也往下顺一位；17–20 降级 |
| 2026 | 20 | 38 | 5 | 9 | 4 | https://en.wikipedia.org/wiki/2026_Campeonato_Brasileiro_S%C3%A9rie_A | 2027 解放者杯给巴西联赛 1–5 名，巴西杯冠军和亚军各有名额；帕尔梅拉斯同时是解放者杯冠军和巴西杯冠军，巴西杯亚军格雷米奥（第 16）拿小组赛名额，第二阶段名额给联赛排名最高、还没拿到资格的球队（积分表注释），积分表 1–5 小组赛、6–7 第二阶段；最好情况巴西杯冠军、亚军和卫冕冠军都在前列、各往下顺一位，最远到第 9 名；南美杯冠军已凭名次拿到资格时也往下顺一位；17–20 降级 |

## 存疑和拿不准的地方

照填不会让程序出错（检查全过），但下面这些数不是每一个都有原文直接写明，审查时请看一眼。

1. **欧战表现名额给谁**：原文只写「两个国家各多一个欧冠联赛阶段名额」，没写给联赛第几名。表里照 2024–25 的实际例子（多特蒙德、博洛尼亚都是联赛第 5 名）当成「排在欧冠名额后面的下一个名次」，上限加 1。
2. **欧冠、欧联冠军的名额不算**：卫冕冠军凭冠军身份进欧冠，有时让别的球队从资格赛升进正赛（例如葡超 2324 本菲卡）。哪几个名次有资格不变，所以不改名额。
3. **二级联赛的 B 队、预备队往下顺**：任务单写「`europe_ceiling` 填升级附加赛的最后一个名次」，表里理解成「最好的情况下还能进升级附加赛的最后一个名次」。这和顶级联赛杯赛名额往下顺是同一个道理。
   - 葡甲条目没有「名额往下顺」的原话，依据是「B 队不能升级」和 2015–16 季的实际例子。
   - 德丙条目同样没有原话，依据是「只有不是预备队的球队争升级」和 2022–23 季的实际例子。
4. **荷乙填 19**：阶段冠军排在任何名次都能进附加赛，填了程序允许的最大值。荷乙的球队因此很少被当成「没有升级可争」。
5. **英甲 2627**：英冠 2627 的附加赛从 4 队扩成 6 队（条目原话）。英甲条目没写改制，积分表只给第 3–6 名标附加赛，所以照旧填 6。如果英甲其实也扩了，上限应是 8。
6. **巴甲**。南美杯冠军已凭名次拿到解放者杯资格时也往下顺一位，找到原文了，算。2021–2025 年前 6 名最多再顺 3 位，2026 年起前 5 名最多再顺 4 位（含巴西杯亚军），上限都是 9。
7. **沙职 2122**：开季（2021-08）时亚冠还是按自然年办；亚足联改成跨年办，是开季以后的事（2022 亚冠条目引注的日期是 2022-02-25）。表里照开季时的分法填。这一季最后只有两支球队进了 2023–24 亚冠。
8. **沙职 2223**：两个条目说法不一样。积分表注释说第 3 名新月是以国王杯冠军身份进的，2023–24 亚冠条目说新月是 2021–22 联赛冠军。两种说法的上限都是第 3 名，按 3 填。
9. **沙职、日职 2627**：都还在踢。名额照 2027–28 亚冠精英条目给两国的分法（3 个联赛阶段 + 2 个预选赛）。第 6 名的亚冠二级是国王杯、天皇杯的名额往下顺，还是联赛自己的名额，原文没写；两种情况上限都是第 6 名。
10. **中超 2024**：规定是「最后两名降级」，降级填 2。积分表上只有第 16 名标降级，第 15 名梅州没标，第 13 名沧州雄狮标解散，原文没写原因；都是赛后的事，不改名额。英文条目的历年球队表写沧州在中超到 2025，和中文条目的「解散」对不上，没有查清。
11. **中超 2022**：规定是「升 3 降 3」，降级填 3。第 15 名广州城、第 16 名武汉长江赛后解散，第 18 名河北退出，都是赛后的事。
12. **日职 2022**：浦和（第 9）以亚冠冠军身份顶掉第 3 名的名额（积分表注释）。这只会让名额变少，不算。
13. **日职 2025**：百年构想联赛的两个决赛队、亚冠二级冠军大阪钢巴另占名额，都不看联赛名次，不算。
14. **挪超 2025**：积分表第 2 名因欧足联重新平衡进了联赛路线的第三轮资格赛，第 3 名标欧联第二轮资格赛。照开季时的规程，名额不改。
15. **俄超 2122**：开季时还有欧战名额，照开季时的规程填。2022-02-28 禁赛以后，这一季剩下的比赛照旧当有名额算（任务单：一季只有一套名额）。
16. **正在踢的季**（说明里写了「进行中」的）：名额照开季时的规程填。积分表上的标注更新到哪天写在说明里；以后发生的事不改表。
