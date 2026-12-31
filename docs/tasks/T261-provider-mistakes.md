# T261 接口写错的比赛：库里不改，读的时候照名单来

## 来源

- 小毛病清单 C76（加时赛的球算进了 90 分钟的比分）；上线前剩的总表（[#228](https://github.com/qw5563680/FOOTBALL/issues/228) 评论 8126201253）第 32 件。12-28 傍晚并进来两条同类的：C77（球员页缺一截）、C130（两队的页写反了）。
- [T237](T237-team-names-all-at-once.md) 补充五第 3、4 条和补充六第 6、7、12 条说的「改挂」「逐场改正」那张单，就是这一张，不另出。
- 所有者 2026-12-21 21:44：「不管是杯赛、联赛，都要把所有的数据补齐全了，再重新上线。」
- **所有者 2026-12-28 21:22 同意开工**，看过卡片、点了允许的原文：「两百多场老比赛九十分钟的比分记错、一百六十多场首发名单两队写反，这一件（T261）同意让 Codex 开始写。只是开工；合并、安装、改哪些比赛的名单，都再来问我。」

## 大白话

- 接口给的比赛，有四种写错了：
  - **加时赛的球算进了 90 分钟。** 竞彩只算 90 分钟，模型学的也该是 90 分钟。例子：2024 年英联赛杯决赛，切尔西对利物浦，90 分钟 0:0，利物浦加时才进球；接口的「90 分钟比分」写的是 0:1，库里也就存了 0:1。
  - **记错了队。** 例子：阿联酋的 Al Wahda 踢的 21 场亚冠，接口全记在沙特的 Al Wehda 名下。
  - **两队的页写反了。** 例子：2026-02-03 英联赛杯半决赛，阿森纳 1:0 切尔西。接口的球员页把切尔西的人写在阿森纳名下，阿森纳的人写在切尔西名下。
  - **球员页缺一截。** 正常一队的上场分钟加起来 990；有的页停在半路，全队的分钟都停在同一分钟。
- 前两种的做法：库里一个字不改。[T226](T226-awarded-scores.md) 那张所有者批过的名单多收几种，模型读的时候照名单来：
  - 查得到 90 分钟比分的，学真的那个；
  - 查不到的，不学，只记「那天踢了一场」；
  - 记错队的，不再算到那支队头上，对手照学照算。
- 后两种程序自己认得出，不用名单：进球、吃牌的人都在对面的名单里，那一页就是写反了，读的时候两边换回来；一队的分钟加起来不到 800，那一队的那一页不读。以后再写错，也自动认。有 8 场程序认不出，写进名单，那一场的技术页整个不读。
- 它帮我们比赔率多知道什么：不添新东西，是把错的拿掉。老比赛教歪了的那一点，不再带进强弱里。
- 名单空着，每天的正式预测一个数不变（现在的正式模型不读首发、不读球员页）；换上新模型以后，猜首发、看球员那一块读得更准一点。哪天要退，代码、名单都能整个退。
- 还会有新的冒出来：进库时比分自己和自己对不上，当天记一笔，日报写一行。
- 另有一千来场光看存着的页分不清，照编号再问一次接口（五十几次）。

## 怎么交

两个 PR，都是 Codex 做、DeepSeek 审、核对窗口合并前核。两个改的不是同一批文件，可以同时做。

| | 做什么 | 分支 | PR 标题 | 什么时候开工 | 合并以后 |
|---|---|---|---|---|---|
| T261-1 | 名单多四种，读的时候照名单来；写反的页换回来，缺一截的不读 | `codex/T261-1-provider-mistakes` | `【AI交接】T261-1: 接口写错的比赛，读的时候照名单来` | [T226](T226-awarded-scores.md) 的程序（#563）合并以后 | 派一班 `operation=predict`；名单空着，预测一个字节不变 |
| T261-2 | 进库时记一笔、日报一行；照编号问 | `codex/T261-2-score-doubts` | `【AI交接】T261-2: 比分自己和自己对不上的当天记下来；分不清的照编号问` | 随时 | 派一班 `operation=daily`；以后所有者点头，核对窗口派一次探测 |

- 都能整个退回。T261-1 有了名单再退，那些场又照错的读，回到今天的样子，不会坏。
- **名单本身**由 Claude 出数据 PR：排在 T261-1、T261-2 的那次提问、队名大单（T237-3）后面，和 T226 的 45 场一起请所有者批一次。**最后那次回放开跑前要在主干上。**
- 和别的单子碰到的文件：`history.py`（T248、T215-2、T216-1、T260 也改），`t164_players.py`（T260 也改），`cloud_season_pages_probe.py`（T197-2 也改），`sources/api_football.py`（#542、#566、T228、T256 也改），`daily_digest.py`（T258、T249、T225-1 也改）。改的都不是同一处；谁后交审，谁先把主干并进来。

## 现状

数据是数据分支 `caa3600d`、`553af771`、`c658f2f9`，只读存档，没发请求。第 1、2、5 条的数是审查窗口数的，Claude 拿自己那份库逐场对过第 1 条（226 场都在库里、存的比分一样）；第 3 条的编号是 Claude 查出来的。

1. **加时的球算进 90 分钟：226 场。** 接口每场给三个数：90 分钟、加时、总比分。错的样子有五种：

   | | 接口写成什么样 | 场 | 算得出真的 | 算不出 |
   |---|---|---:|---:|---:|
   | 甲 | 标了加时，90 分钟那一栏等于总比分，分出了胜负 | 180 | 47 | 133 |
   | 乙 | 标「踢完」，加时那一栏却有球 | 10 | 10 | 0 |
   | 丙 | 90 分钟那一栏比总比分还大（两栏写反了） | 3 | 3 | 0 |
   | 丁 | 标「踢完」，看进球时间才知道是加时进的 | 25 | 25 | 0 |
   | 庚 | 标了加时、总比分平，90 分钟那一栏等于总比分，可是加时里两边都进了球 | 8 | 8 | 0 |
   | 合计 | | 226 | 93 | 133 |

   - 算得出的 93 场：65 场靠进球时间，17 场是一场定胜负、有一边没进球（90 分钟只能是 0:0），11 场拿总比分减加时那一栏。92 场的半场比分都不超过 90 分钟的比分，1 场本来就没有半场。
   - 2020 年到 2025 年 5 月，主队没进球、加时里输掉的，接口一律标成「踢完」。丁那一种就是这么来的。2025 年下半年以来只新出过 2 场，都是丙。
   - 涉及正式球队的不多：两边都有正式名字的 9 场，一边有的 14 场，其余 203 场两边都只有接口编号。
2. **还分不清的**：
   - 庚那一种的样子、没有进球记录：162 场（有进球记录的 65 场里错了 8 场，大约八场错一场；照这个算，还藏着二十来场）；
   - 丁那一种的样子、没有进球记录：1,089 场，其中 2022 赛季以前的 899 场从来没问过进球；
   - 甲算不出的 133 场里，85 场没问过。
   - 没问过的一共 85＋135＋899＝1,119 场，一次问 20 场，56 次。目录上这些赛事、这些季几乎都写着有进球记录。
3. **记错了队：97 场**（T237 补充五第 3 条、补充六第 6 条两张表一共 104 场，去掉没进库的 1 场、去掉登记了排除的 7 场，加上洛城银河那 1 场 `apif:128190`；其中 `apif:253594`、`apif:253595` 两边都错）。和上面那 226 场没有重的。都是老比赛。装完队名大单以后照那时候的库重出一遍（`wrong_list.py`）。
4. **T226 的程序（#563）现在怎么读名单**：`awarded_results.py` 收三种（没踢、没踢满、踢完改判）；`history.py` 的 `_known_results` 照名单换比分或者拿掉，`official_results` 留给积分表和杯赛轮次，`_calendar` 把「没踢满」的那天加回去。新加的前两种走的就是「踢完改判」「没踢满」这两条现成的路。
5. **记错队不能走那条路**：新模型的赛程和杯赛轮次（`known_schedule.py` 的 `MotivationSchedule`）直接拿比赛表，不经过名单；对手又是真踢了一场的，整场拿掉，对手也跟着少一场。所以改在读比赛表的那一处：把错的那一边换成一个谁也不是的编号，别处都不用动。

   审查窗口 12-28 把附一、附二的初稿贴在「主干＋#563 等十一张」上，在 `caa3600d` 的真库上跑过：
   - 名单空着：训练行 144,152，一行不变。
   - 放草稿名单 323 条：全生效。训练行 144,018，少的是查不到 90 分钟比分的 133 场，加上 `apif:128190`；名单以外的行，比分、球队一行没变。名单以外有 175 场的休息天数变了，场场都是记错的那几支队自己。2025 年 8 月以来的考题还是 21,510 场：2 场换比分，9 场换掉一边的对手。
   - 每天的预测：同一批 15 场，最多动 0.48 个百分点，别的不到 0.05，看好哪边一场没变。动得最多的是热刺对伯恩茅斯：2025-01-12 热刺在足总杯踢低级别的球队，90 分钟 0:0，加时进了三个，库里存成 90 分钟 0:3。
   - 大考那条路（中等库，留出里的一周 219 场，只拿改前改后互相比，没看成绩；量的时候没带缺阵名单，猜首发、缺阵那几格没参加）：一场没少；名单里两场动 5 到 9 个百分点，别的最多 2.6 个百分点。
   - 跑完照它的意见改了两处，附一、附二已经是改好的：积分表别拿名单里的比分盖别家的行；记错队的，技术数据两边都不用。上面这些数都是拿改好的这一版量的；体检里「进球对不上」还是 6 条，和没有名单时一样。
6. **技术数据按 90 分钟读的只有三处**：`history.py` 的 `_read_observations`（两套球队统计、事件、教练都走它），`t164_players.py` 的 `_read_records`（球员每 90 分钟的数），`prematch/history.py` 第 173 行（赛前资料里显示用的，不进预测）。丁那 25 场里 11 场有球队统计、20 场有首发，今天都标着「90 分钟、可以用」，其实是 120 分钟的数。
7. **日期差一天的 33 场美职不进名单**：同一场有 football-data 和接口两份，接口那份日期差一天。程序今天已经只学 football-data 那一份（`exclude_pending_fd_overlaps`，审查窗口逐对看过），日历归 T216-1。少的只是 23 场的技术数据，不值得多一种。

8. **两队的页写反了：166 场**（审查窗口 12-28 在整库 52,189 场上数的；Claude 翻了 `1410053`、`1498260` 两场的原件，对得上：该在自己队的人全在对面，教练没反）。三种，互不重复：

   | 哪一页反了 | 有这一页的场 | 反的 | 程序自己认得出 |
   |---|---:|---:|---:|
   | 首发名单 | 42,734 | 160 | 156 |
   | 球员页 | 31,800 | 3 | 2 |
   | 球队统计 | 34,551 | 3 | 认不出 |

   - 最多的是 2025 年 7、8 月（116 场），欧协联资格赛占 99 场；最晚一场是 2026-02-19。竞彩卖过的一场没有。
   - 进球、点球、红黄牌没写反：进球和同场名单逐条对，104,517 个对、1 个错；红牌 6,925 对 1 错。所以拿它们当准星。换人记录有 226 场也反着，没有程序读它，不管。乌龙球接口记在得分的那一队名下（全库 3,533 个都是），所以不拿它作证。
   - 影响：每天的正式预测不读首发、不读球员页，碰不到。新模型猜首发要看最近十场的名单：最重的那一周（2025-08-04 起）猜出首发的 159 队次里，15 队次差 1 到 3 个人。预测变多少还没量，合并前的核里给数。
9. **球员页缺一截：197 队次、122 场**（62,275 队次里，一队的分钟加起来有、但不到 800；审查窗口数的）。大多是全队的分钟停在同一分钟，或者首发里有人没有行、没写分钟。另有 68 队次一分钟都没写，今天读的时候已经整队丢掉。
   - 线为什么放在 800：九十分钟十一个人是 990，开场就罚下两个人还有 810。法甲 2025-08-24 洛里昂对雷恩（`fd:F1:20250824:lorient:rennes`），雷恩第 6、11 分钟各红一张，那一页是全的，加起来 827。
   - 读进去的样子：每 90 分钟的本事不歪，「上一场踢了多少」偏少，全队合计只有半场的量却拿全场的进球去配。

## 范围

### T261-1

1. **名单 `data/model/awarded_results.json` 多四种 `kind`**（`awarded_results.py`；`schema_version` 不变，主干上的名单照旧读得进）：

   | `kind` | 多写什么 | 学强弱、近期状态、考题 | 休息天数、赛程 | 积分表、杯赛轮次 | 球队统计、事件、球员数据 |
   |---|---|---|---|---|---|
   | `extra_time` 加时算进了比分 | `played_*`＝90 分钟的比分 | 用 90 分钟的比分；半场不动 | 照算 | 选中哪一行，就照那一行的（谁晋级看它） | 不用；首发、教练照用 |
   | `unknown_90` 90 分钟比分查不到 | — | 不用 | 照算 | 同上 | 不用；首发、教练照用 |
   | `wrong_team` 记错了队 | `wrong_sides`＝`["home"]`、`["away"]` 或者两边；不写比分 | 对手照学（对着一支没见过的队）；错的那支队当没有这一场 | 只算对手 | 同上；不算到错的那支队头上 | 两边都不用，首发也不用；对手的教练照用 |
   | `swapped_pages` 两队写反的页 | 不写比分、不写哪边 | 照学 | 照算 | 照算 | 不用，首发也不用；教练照用 |

   - `swapped_pages` 是附三加的，只给程序自己认不出的 8 场用：首发 `apif:1100324`、`apif:1100357`、`apif:1355041`、`apif:1364923`；球员页 `apif:1171089`；球队统计 `apif:1036608`、`apif:1189536`、`apif:1099022`。后 3 场的统计正式模型也读，名单装上那天每天的预测会动一点点（没量，都是 2023、2024 年的老比赛）。
   - 前两种也可以带 `wrong_sides`（一场又是比分不对、又记错了队：`apif:212855`，库里的 4:5 是点球大战的比分）。
   - 积分表、杯赛轮次：这几种没有谁改判过，选中的那一行是什么比分就是什么比分。`apif:1142091` 选中的是 football-data 那一行，本来就是对的 0:0，拿名单盖上去反而错成 0:2。
   - `home`、`away` 照库里那一行写，还没有正式名字的写 `apif:team:编号`。
   - 出处：这四种可以写网址，也可以写存档原件 `{"path": …, "sha256": …}`；原件在 Release 的 zip 里，路径写到 zip 里头那一层。原来三种照旧只收网址。`ruling` 那一格写怎么知道的（进球时间、总比分减加时、有一边没进球、主场和赛季页对不上……）。
2. **还算不算数**：
   - `extra_time`、`unknown_90` 照 T226 的四条原因。
   - `wrong_team` 只看两样：库里有没有这一场；那一边现在叫的还是不是名单里写的那支队。对不上就不生效，原因写「那一边已经不是清单里写的那支队」。比分、踢没踢完都不看（接口以后改了比分，这一条照样算数；没踢的也能写）。`swapped_pages` 只看库里有没有这一场。
3. **记错队的在读比赛表时就换掉**（`history.py`）：错的那一边换成谁也不是的编号（−1、−2……，一边一个），名字写成「原来的名字（记错了队）」。要在读赛果、连同一场、建赛程之前换。
4. **四种的球队统计、事件、球员数据都不读**（现状第 6 条前两处）。记错队的不能只留对手那一半：`apif:1477547` 错的那一边吃了一张红牌、进了一个球，只丢这一边，对手那边就读成「对方没有红牌」。今天记错队的里头有事件的只有 4 场小球队的比赛，少不了什么。
5. **体检**：那一段照样写「清单 N 条，生效 M 条」，四种各几条进对比表。
6. **测试**：附二、附四打底。名单空着，原有测试只改两处假数据，别的一个字不改全过：`tests/test_t178_player_metrics.py` 第 110 行 `43` 改 `83`，`tests/test_t179_player_blanks.py` 第 155 行 `45` 改 `75`——这两处的假球员每人只写了四十几分钟，一队加起来五百来分钟，照第 13 条整队不读（审查窗口查的是同样两处）。
7. **文档**：`docs/ARCHITECTURE.md` 写 T226 那一节加四种，球员那一节写「写反的换回来、不到 800 分钟的不读」；`docs/DATA_SOURCES.md` 接口那一节写「90 分钟比分有时含加时、编号有时记错队、两队的页有时写反」。

### 名单里再加 3 场：接口给同一场开了两个编号（12-29 补，程序不用另改）

所有者 12-29 03:28 让从头查一遍「同一场被当成两场」，两个窗口数出来的（[#228 评论 8163947910](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8163947910) ）。

| 多出来的那一份 | 真的那一份 | 现在怎么样 |
|---|---|---|
| `apif:1629882` 挪威杯，2026-08-22，2:3 | `apif:1629880`，08-21，2:3 | 学了两遍，大考也会考两遍 |
| `apif:1028664` 国际友谊赛 特立尼达和多巴哥–危地马拉，2023-06-12，1:0 | `apif:1035560`，06-11，1:0 | 学了两遍 |
| `apif:349614` 国际友谊赛 爱尔兰–卢森堡，2021-11-14，0:3 | `apif:651137` 世预赛欧洲区 卢森堡–爱尔兰，同一天，0:3 | 主客写反、比分也跟着反。两行都被读历史那一步拿掉，真的那一场一次也没学 |

- 写法用现成的：`kind` 写 `unknown_90`，`wrong_sides` 写 `["home", "away"]`。这样多出来的那一行不学、不占休息天数、不进赛程、大考不考；它在读历史去重以前就换成了两支谁也不是的队，所以主客写反的那一对，真的那一行也回来了。
- `ruling` 写「接口给同一场开了两个编号，留下 apif:……」；`evidence` 各一条写得出哪一天、谁主谁客的网址。
- 少写哪一半都不行：只写 `unknown_90`，赛程里还多一场；只写两边记错，比分还照学。附五是 4 条测试，套在附一到附四上全过，少写一半就不过。
- 还有 5 场友谊赛分不清是不是同一场，照旧学两遍（见「以后要补」）。

### T261-2

8. **进库时记一笔**：接口的一场踢完了，三个比分自己和自己对不上，就写进 `state/audit/apif_score_doubts.csv`：
   - 90 分钟那一栏有一边比总比分大；
   - 标了加时（`AET`），90 分钟那一栏等于总比分，并且不是 0:0；踢到点球的（`PEN`）不算，加时没进球的本来就两栏一样；
   - 标「踢完」，加时那一栏有球，90 分钟那一栏又等于总比分。
   - 一场只记一次：编号、比分、哪一条都没变就不再写（别照现在那张拒收表「换一份原件就多一行」）。写原件的哈希、三个比分、状态、轮次。
   - 比分照旧进库，不拦：拦了就得让这一场「没踢完」，晋级、赛程都跟着错；第二条里踢平的，八场有七场其实是对的。
9. **日报**：「异常与采集记录」里 apif 那一行，这一班新记了才加一句「比分对不上 N 场，待核」。Claude 看到就查，查清写进名单请所有者批。
10. **照编号问**：`data/api_football/fixture_questions.json`（先是空的）写着比赛编号；`probe_kind=season-pages` 先问这些（一次 20 个，照 `fixture_batch.batch_parameters`），再轮到原来的整季页。`max_requests` 照旧管总数，流程文件不改。原件照那条探测现在的办法只存进 Release，不进库；清单、附件回执照旧写。同一批编号问过、原件还核得上的，不再问。
11. **测试**：三种对不上各一场、对得上的一场（加时 0:0、标踢完没加时）；同一场再来一次不多写；编号文件空着，探测和今天一样；问编号时答案里多一场、少一场、没答，都写清楚。

### T261-1 不用名单的两样（参考改法是附三，叠在附一上面）

12. **两队的页写反了，读的时候换回来**（`t164_players.py`）：同一场里进球、吃牌的人，在自己队的那一页里一个都没有、在对面那一页里有，就是写反了，主客两边换过来。
    - 首发名单（`start`）、球员页（`player_stats`）分开认、分开换。首发名单在库里有两处——一行一行的首发、审计文件里「整页有谁」（`_read_lineup_captures`）——一起换。`team` 那一格不换：里头的教练是对的（能对的 278 个全对）。
    - 作证的只有进球和红黄牌。乌龙球不算，换人不算；自己队那一页里只要有一个作证的人，就不换。
    - 只拿那一页「算已知」的时候也已经知道的进球、吃牌来认，回放和每天走的一样。
    - **一页采过好几版的，照采到的先后一段一段认**（12-30 补，#598 照这样写的）：新的一版里有 6 个人以上换了边，才另起一段；一段只认一次，段里的几版一起换或者一起不换。接口先写反、后来自己改对的（`apif:1588858`），改对的那一版就不会再被调反。
    - 库里不改，存档不改。
13. **一队的分钟加起来不到 800，那一队的球员页不读**（`MIN_SIDE_MINUTES`）：看的是截点以前最新的那一页；只丢那一队，对手那一半照用。只管新模型（`full_metrics`），早先的试验线不动。
14. **体检**：多一行「两队写反、读的时候调过来的：首发名单 N 页，球员数据 N 页。」

## 不做

- 库里的行一个字不动；不改入库的规矩，不重新并队。
- 记错队的不改记到真正踢球的那支队。Claude 数过，那些队里装完大单也只有两支有正式名字，各 1 场老比赛（斯托克港 2020 年、LAFC 2019 年），改了也用不上多少。
- 不动 `prematch/history.py`、早先的模型和实验线（同 T226）。
- 名单的条目不在这两个 PR 里。
- 阵型跟着哪一边没法核（写反的页大多一个位置都没写），不动；今天的预测不读它，只有 T150 那份线下报告拿它对过。
- 红线照旧：赔率不进来；不用截点以后的数据；开发环境不发真实请求；BET 禁用。

## 验收标准

### 甲、T261-1

1. `pytest -q`、`ruff check src tests` 全绿；范围第 1～6、12～14 条逐条有测试。
2. **合并前核对（核对窗口，断网，带技术数据的整库）**：
   - 名单空着：同一批的正式预测逐字节一样；体检多四行「— → 0」和第 14 条那一行，球员数据那几行的数跟着第 13 条少一点。新模型的试算只差第 12、13 条带来的那一点：两样各量一遍（只换回写反的、只丢缺一截的），各写最多动几个百分点、动的是哪几场。拿当天那一批量，再挑一个考试周；量的那份库要读得到缺阵名单（体检训练那张表「伤停」一列不是 0），读不到，量出来的数不算。改前改后两边都要带上 [T254](T254-season-shots-notice.md) 第 4 处（新模型有一步没算到头）：不带，会冒出半个多点的假差别。审查窗口 12-28 在两个考试周上量过：02-16 那一周 304 场，两样一起装最多动 0.007 个百分点；12-07 那一周 282 场（两边都带上 T254 第 4 处），只换回写反的，`t164-a` 最多 0.26、`t164-b` 最多 0.53，都是欧冠维拉对巴黎圣日耳曼，是真的差别；再丢掉缺一截的，`t164-b` 最多再动 0.011。看好哪边两周都一场没变，正式版一个数没变。
   - 换回来的：首发名单 156 页、球员数据 2 页上下（`c658f2f9` 那份数据；首发的数是审查窗口拿整库的行包照同一条规则数的，整库真跑等这一步），逐场列出来，没认错一场；不读的 197 队次对得上。
   - 放 Claude 给的草稿名单（93＋133＋97＋8，再加上面那 3 场，一共 334 条，只在核对里用）：生效几条、没生效的逐条原因。名单以外的训练行一行不变；`extra_time` 的逐场写出换成了什么比分；`unknown_90` 的逐场不在；记错队的那几支队各少几场（审查窗口的数，各项赛事合起来：593 从 16 变 7，2937 从 236 变 215，8146 从 54 变 32）；对手一场不少，只有 `apif:128190` 的对手波特兰也少这一场（美职只学两边都认准了身份的；football-data 的美职从 2021 年才有，这一场没有第二份）。
   - 积分表逐项相同；杯赛轮次只在记错队的那几支队身上变。
   - 考题一场不少；2 场换比分（`apif:1477537`、`apif:1593527`，4:0 → 2:0），9 场换掉一边的对手。体检里「进球对不上」不多一条。
   - 每天的预测最多动多少（审查窗口那 15 场最多 0.48 个百分点），写在 PR 上，请所有者批名单时讲给他听。
3. **合并后（Claude）**：`operation=predict` 成功，正式模型、参数指纹不变，名单 0 条。

### 乙、T261-2

1. 测试全绿。
2. 核对窗口：拿存档的整季页重读一遍，三种对不上各多少场，和审查窗口数的说得通：第一种 3 场（丙）；第二种里分出胜负的 181 场（甲 180，加上查实没错的 `apif:253432`），踢平的 227 场（庚 8、分不清的 162、查实没错的 57），一共 408 场；第三种 10 场（乙）。同一份再读一遍，一行不多。
3. 合并后（Claude）：`operation=daily` 六步成功，预测照出，审计文件只有当天新见的。

### 丙、问完以后（所有者点头才问）

1. 56 次上下，请求数和附件回执对得上。
2. 照审查窗口的 `c76_count.py` 重数（12-28 那一版，SHA-256 `df5c549e1f412935092b5c1dbf554f19bdf37a70f98a08067f61e18543f63ee9`：`--pages` 指到新的 zip，页里自己带的进球也数）。能定的，写进名单；**问完还是没有进球记录的**：甲那 133 场里剩下的写 `unknown_90`；庚、丁那两种样子的照旧学库里的比分，场数写进「以后要补」。

### 丁、名单装上以后（Claude）

下一班体检写「清单 N 条、生效 N 条」；抽 5 条对着库看。

## 以后要补

- 问完还分不清的，留着库里的比分。
- 5 场友谊赛分不清是不是同一场开了两个编号：`apif:1012355`／`1012356`、`1486428`／`1486500`、`1486436`／`1486470`、`1491719`／`1491724`、`1528802`／`1536892`。两行都照学。
- 记错队的，真正踢球的那支队拿不到这一场。
- 开球前就存下的首发要是写反了，进球、吃牌晚到，那一页就一直不换（现在库里 0 页）。
- 接口把写反的球员页改回来，可换边的不到 6 个人，认不出是改回来的，照前一版读。没专门数过库里有几页，单子定的门槛就是 6 个人。
- 阵型、替补席要由 [T263-1](T263-in-store-inputs-for-new-model.md) 读进新模型：首发名单写反的 160 场，T261-1 装上以后读的时候连替补席一起调过来（附三的 `_turn_captures` 是整页互换）。两张先后不限，都要在最后那次回放的试跑以前装好。
- 库里、日报里显示的还是接口写的比分和队名。
- 进球时间才看得出来的那一种（丁），进库时看不出，靠每批数据下完再跑一遍 `c76_count.py`。
- 这种错今季还在出：第 589 班采的 889 个赛季页里，没进库的比赛有 6 场是第一种，跟着 T197-2 进来的有 1 场（`1645656`，赛事 500）。国内联赛那两批是手动补采进来的，对不上的只写进 `state/audit/apif_score_doubts.csv`，日报那一行不会提（12-29 改：照 #577 的程序，日报只说当天那一趟赛程同步里碰到的）；每批进完，Claude 自己去看那份文件（6 场、1 场是审查窗口数的，只看了各赛事最近一季）。

## 和别的单子的关系

- **T226（#563）**：同一张名单、同一条路，本单是往上加。
- **T237**：补充五第 2 条、补充六第 7 条登记的排除照旧登记，那几场不进本单的名单；补充五第 3 条那条小测试留着——编号有了正式名字、比赛并过去以后，名单里写的名字就对不上了。
- **T260**：都改读技术数据那一处，互不影响。
- **T245**：名单要在真跑以前定稿。

## 附一：T261-1 的参考改法

照「主干 `b8ae2be3` ＋ #563 的 `bb062cbf`」写的，`git apply` 得上（364 行，SHA-256 `21a2258566d285ee708d5d93bc8c9fdce7ed87a0ddf5d430654ef0a8281e5d97`）。#563 合并以后行号会变，照意思改，不必一字不差。

```diff
diff --git a/src/zucai/predict/goal_pricing/awarded_results.py b/src/zucai/predict/goal_pricing/awarded_results.py
index 6a52bcc..9267eac 100644
--- a/src/zucai/predict/goal_pricing/awarded_results.py
+++ b/src/zucai/predict/goal_pricing/awarded_results.py
@@ -1,6 +1,7 @@
-"""Owner-approved matches whose archived score was ruled or never played to the end."""
+"""Owner-approved matches whose archived row does not say what happened on the pitch."""
 
 import json
+import re
 from collections import Counter
 from dataclasses import dataclass, replace
 from pathlib import Path
@@ -9,6 +10,10 @@ from zucai.predict.goal_pricing.league_standings import _sources, _text, _timest
 
 PATH = Path(__file__).resolve().parents[4] / "data/model/awarded_results.json"
 KINDS = ("not_played", "abandoned", "overturned")
+# Nobody ruled anything here. The provider stored the match wrongly, and its row stays as it is.
+MISTAKES = ("extra_time", "unknown_90", "wrong_team")
+# These two are about the score. One of their sides can be booked wrongly as well.
+_SCORED = ("extra_time", "unknown_90")
 _SCORE = ("home_goals", "away_goals")
 _PLAYED = ("played_home_goals", "played_away_goals")
 _TEXT = ("match_id", "league", "home", "away", "ruling", "approved_by", "approval_pr")
@@ -19,20 +24,28 @@ _FIELDS = {*_TEXT, *_SCORE, "kind", "kickoff_utc", "evidence", "approved_utc"}
 class Awarded:
     match_id: str
     kind: str
-    score: tuple[int, int]
+    score: tuple[int, int] | None
     played: tuple[int, int] | None = None
+    # Sides booked to a club that did not play, each with the name that the archive gives it.
+    wrong: tuple[tuple[str, str], ...] = ()
     # Why an entry has no effect on this archive. None means that it applies.
     reason: str | None = None
 
     def learned(self, row):
         """What strength, form and scoring may see of this match, if anything."""
-        if self.kind != "overturned":
+        if self.played is None:
             return None
-        half = dict(ht_home_goals=None, ht_away_goals=None)
-        return dict(row, home_goals=self.played[0], away_goals=self.played[1], **half)
+        row = dict(row, home_goals=self.played[0], away_goals=self.played[1])
+        if self.kind == "overturned":
+            # The archived half-time score goes with the ruling. Extra time only comes after it.
+            row.update(ht_home_goals=None, ht_away_goals=None)
+        return row
 
     def official(self, row):
         """What standings and cup progress count."""
+        if self.kind in MISTAKES:
+            # Nobody ruled anything. The row chosen may be another source's, with the right score.
+            return row
         return dict(row, home_goals=self.score[0], away_goals=self.score[1])
 
 
@@ -43,21 +56,57 @@ def _goals(entry, names):
     return values
 
 
+def _fields(entry, kind):
+    if kind == "wrong_team":
+        # The score is right, and a match nobody played yet has none.
+        return (_FIELDS - set(_SCORE)) | {"wrong_sides"}
+    played = set(_PLAYED) if kind in ("overturned", "extra_time") else set()
+    return _FIELDS | played | ({"wrong_sides"} & set(entry) if kind in _SCORED else set())
+
+
+def _wrong_sides(entry):
+    sides = entry.get("wrong_sides", [])
+    if "wrong_sides" in entry and sides not in (["home"], ["away"], ["home", "away"]):
+        raise ValueError(f"记错了队的是哪一边没写对：{entry['match_id']}")
+    return tuple((side, entry[side]) for side in sides)
+
+
+def _original(item):
+    """A stored page proves a mistake of the provider better than any report on the web."""
+    return (
+        isinstance(item, dict)
+        and set(item) == {"path", "sha256"}
+        and _text(item["path"])
+        and isinstance(item["sha256"], str)
+        and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) is not None
+    )
+
+
+def _proved(evidence, kind):
+    if kind in KINDS:
+        return _sources(evidence)
+    return (
+        isinstance(evidence, list)
+        and evidence
+        and all(_original(item) or _sources([item]) for item in evidence)
+    )
+
+
 def _entry(entry):
     kind = entry.get("kind") if isinstance(entry, dict) else None
-    if kind not in KINDS:
+    if kind not in (*KINDS, *MISTAKES):
         raise ValueError("判罚清单类型无效")
-    if set(entry) != _FIELDS | (set(_PLAYED) if kind == "overturned" else set()):
+    if set(entry) != _fields(entry, kind):
         raise ValueError("判罚清单字段缺失或多余")
-    if not all(_text(entry[name]) for name in _TEXT) or not _sources(entry["evidence"]):
+    if not all(_text(entry[name]) for name in _TEXT) or not _proved(entry["evidence"], kind):
         raise ValueError("判罚清单文字或出处无效")
     _timestamp(entry["kickoff_utc"])
     _timestamp(entry["approved_utc"])
-    score = _goals(entry, _SCORE)
-    played = _goals(entry, _PLAYED) if kind == "overturned" else None
-    if played == score:
-        raise ValueError(f"踢完改判的两个比分不能一样：{entry['match_id']}")
-    return Awarded(entry["match_id"], kind, score, played)
+    score = _goals(entry, _SCORE) if _SCORE[0] in entry else None
+    played = _goals(entry, _PLAYED) if _PLAYED[0] in entry else None
+    if played is not None and played == score:
+        raise ValueError(f"两个比分不能一样：{entry['match_id']}")
+    return Awarded(entry["match_id"], kind, score, played, _wrong_sides(entry))
 
 
 def read_awarded_results(path=None):
@@ -77,29 +126,46 @@ def read_awarded_results(path=None):
     return tuple(entries)
 
 
-def bind(entries, stored, usable):
-    """Compare the list with the archive: `stored` maps a match to its status and score."""
+def bind(entries, stored, usable=None):
+    """Compare the list with the archive: `stored` has the status, score and clubs of a match.
+
+    `usable` names the matches that would be learned. Without it that reason is not checked.
+    """
     bound = []
     for entry in entries:
-        status, score = stored.get(entry.match_id, (None, None))
+        status, score, clubs = stored.get(entry.match_id, (None, None, None))
         reason = None
         if status is None:
             reason = "库里没有这一场"
+        elif any(clubs[side] != name for side, name in entry.wrong):
+            reason = "那一边已经不是清单里写的那支队"
+        elif entry.kind == "wrong_team":
+            pass
         elif status != "finished":
             reason = "这一场不是已结束"
         elif score != entry.score:
             reason = "比分和库里不一样"
-        elif entry.match_id not in usable:
+        elif usable is not None and entry.match_id not in usable:
             reason = "有一边球队没认下来，本来就不拿来学"
         bound.append(replace(entry, reason=reason))
     return tuple(bound)
 
 
+def unread_pages(entries):
+    """Matches whose technical pages must not be read as ninety minutes of both clubs.
+
+    With extra time the pages count two hours, although the provider calls them ninety minutes.
+    Half a page of a wrongly booked match is no better: a red card on the other side would
+    read as none.
+    """
+    return frozenset(e.match_id for e in entries if e.reason is None and e.kind in MISTAKES)
+
+
 def summary(entries):
     """What the health check records. Its comparison table reads the numbers only."""
     return dict(
         entries=len(entries),
         effective=sum(entry.reason is None for entry in entries),
-        kinds={kind: sum(entry.kind == kind for entry in entries) for kind in KINDS},
+        kinds={k: sum(entry.kind == k for entry in entries) for k in (*KINDS, *MISTAKES)},
         items=[dict(match=e.match_id, kind=e.kind, reason=e.reason) for e in entries],
     )
diff --git a/src/zucai/predict/goal_pricing/health_report.py b/src/zucai/predict/goal_pricing/health_report.py
index 3d7400c..31d430a 100644
--- a/src/zucai/predict/goal_pricing/health_report.py
+++ b/src/zucai/predict/goal_pricing/health_report.py
@@ -196,6 +196,9 @@ LABELS = {
     "not_played": "没踢",
     "abandoned": "没踢满",
     "overturned": "踢完改判",
+    "extra_time": "加时算进了比分",
+    "unknown_90": "九十分钟比分查不到",
+    "wrong_team": "记错了队",
     "problems": "要处理条数",
     "problem_counts": "各项要处理条数",
     "adjustments": "官方调整",
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index 30e0a98..ae954ac 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -13,7 +13,7 @@ from pathlib import Path
 
 import pandas as pd
 from sqlalchemy import create_engine, inspect, select
-from sqlalchemy.orm import Session
+from sqlalchemy.orm import Session, aliased
 
 from zucai.cross_day_decisions import load_decisions
 from zucai.models import Match, MatchEvent, MatchLineup, MatchStat, Result, Team
@@ -161,7 +161,7 @@ def _read_results(session, fixtures, links):
     def provider_identity_verified(row):
         pattern = re.compile(rf"{re.escape(row.source)}:{re.escape(row.league)}:team:[1-9][0-9]*")
         return all(
-            sum(bool(pattern.fullmatch(alias)) for alias in aliases[team]) == 1
+            sum(bool(pattern.fullmatch(alias)) for alias in aliases.get(team, ())) == 1
             for team in (row.home_id, row.away_id)
         )
 
@@ -177,15 +177,35 @@ def _read_results(session, fixtures, links):
     return source_eligible_history(frame)
 
 
-def _read_awarded(session, results):
+def _read_awarded(session):
+    """The approved list, and what the archive says about its matches."""
     entries = awarded_results.read_awarded_results()
     if not entries:
-        return ()
-    query = select(Match.match_id, Match.status, Result.home_goals, Result.away_goals)
+        return (), {}
+    home, away = aliased(Team), aliased(Team)
+    query = select(
+        Match.match_id, Match.status, home.name, away.name, Result.home_goals, Result.away_goals
+    )
+    query = query.join(home, home.id == Match.home_team_id)
+    query = query.join(away, away.id == Match.away_team_id)
     query = query.outerjoin(Result, Result.match_id == Match.match_id)
     query = query.where(Match.match_id.in_([entry.match_id for entry in entries]))
-    stored = {key: (status, (*score,)) for key, status, *score in session.execute(query)}
-    return awarded_results.bind(entries, stored, set() if results.empty else set(results.match_id))
+    return entries, {
+        key: (status, (*score,), dict(zip(_SIDES, (left, right), strict=True)))
+        for key, status, left, right, *score in session.execute(query)
+    }
+
+
+def _set_apart(fixtures, team_names, entries):
+    """Give a wrongly booked side an id of nobody, so that nothing counts for the club named.
+
+    The opponent did play that day. For the opponent the match stays what it was.
+    """
+    for entry in entries:
+        for side, name in entry.wrong if entry.reason is None else ():
+            stranger = min(0, *team_names) - 1
+            team_names[stranger] = f"{name}（记错了队）"
+            fixtures[entry.match_id][f"{side}_id"] = stranger
 
 
 def _read_links(session, fixtures):
@@ -565,13 +585,18 @@ class HistoryCorpus:
     def __init__(self, session, *, with_absences=False, absence_root=None):
         fixtures = _read_fixtures(session)
         team_names = dict(session.execute(select(Team.id, Team.name)).all())
+        entries, stored = _read_awarded(session)
+        listed = awarded_results.bind(entries, stored)
+        _set_apart(fixtures, team_names, listed)
         for fixture in fixtures.values():
             for side in _SIDES:
                 fixture[side] = team_names[fixture[f"{side}_id"]]
         self._fixtures = fixtures
         self._links = _read_links(session, fixtures)
         self._results = _read_results(session, fixtures, self._links)
-        self.awarded = _read_awarded(session, self._results)
+        usable = set() if self._results.empty else set(self._results.match_id)
+        self.awarded = awarded_results.bind(entries, stored, usable)
+        unread = awarded_results.unread_pages(listed)
         self._statistics = _read_observations(
             session,
             fixtures,
@@ -579,6 +604,7 @@ class HistoryCorpus:
             (MatchStat.stat_key, MatchStat.value),
             _stat_value,
             MatchStat.endpoint.in_(("csv", "statistics")),
+            MatchStat.match_id.not_in(unread),
         )
         bind = session.get_bind()
 
@@ -598,6 +624,7 @@ class HistoryCorpus:
                     _full_stat_value,
                     MatchStat.provider == "apif",
                     MatchStat.endpoint == "statistics",
+                    MatchStat.match_id.not_in(unread),
                     stat_provenance=True,
                 )
 
@@ -614,6 +641,7 @@ class HistoryCorpus:
             (MatchEvent.event_type, MatchEvent.detail, MatchEvent.elapsed, MatchEvent.extra),
             _event_value,
             MatchEvent.endpoint == "events",
+            MatchEvent.match_id.not_in(unread),
         )
         self._coaches = _read_observations(
             session,
@@ -686,10 +714,12 @@ class HistoryCorpus:
         ]
 
     def _calendar(self, rows, cutoff, policy, metric_profile):
-        """An abandoned match teaches no strength, but both teams did play that day."""
+        """A match without a usable score teaches no strength, but both teams did play that day."""
         full_profile = metric_profile == FULL_METRIC_PROFILE
         abandoned = [
-            row for row, entry in self._published_awards(cutoff) if entry.kind == "abandoned"
+            row
+            for row, entry in self._published_awards(cutoff)
+            if entry.kind in ("abandoned", "unknown_90")
         ]
         for row in abandoned:
             self._add_technical(
@@ -703,7 +733,7 @@ class HistoryCorpus:
 
     def _published_results(self, cutoff, *, awards_only=False):
         """Select one visible result per group and pair it with any visible ruling."""
-        entries = {entry.match_id: entry for entry in self.awarded if entry.reason is None}
+        entries = {e.match_id: e for e in self.awarded if e.reason is None and e.score is not None}
         if awards_only and not entries:
             return [], []
         visible = self._eligible_results(cutoff)
diff --git a/src/zucai/predict/goal_pricing/t164_players.py b/src/zucai/predict/goal_pricing/t164_players.py
index 42f58c8..7e72a49 100644
--- a/src/zucai/predict/goal_pricing/t164_players.py
+++ b/src/zucai/predict/goal_pricing/t164_players.py
@@ -17,9 +17,11 @@ from sqlalchemy.orm import Session
 
 from zucai.models import Match, MatchLineup
 from zucai.predict.base import utc
+from zucai.predict.goal_pricing import awarded_results
 from zucai.predict.goal_pricing.absence_history import SIDES, AbsenceHistory
 from zucai.predict.goal_pricing.history import (
     CONSERVATIVE,
+    _read_awarded,
     _read_fixtures,
     _read_links,
     effective_technical_time,
@@ -242,7 +244,7 @@ def _decode(row, *, full_metrics=False):
     )
 
 
-def _read_records(session, *, full_metrics=False):
+def _read_records(session, *, full_metrics=False, unread=()):
     records = defaultdict(list)
     if not inspect(session.connection()).has_table(MatchLineup.__tablename__):
         return records
@@ -276,6 +278,7 @@ def _read_records(session, *, full_metrics=False):
                     model.role == "player_stats",
                     model.eligible_90.is_(True),
                     model.extra_time_included.is_(False),
+                    model.match_id.not_in(unread),
                 ),
                 # Pregame lineups are attached to scheduled matches with
                 # period_basis=unknown. Their roster does not use a period.
@@ -663,7 +666,9 @@ class PlayerHistory:
                     else None
                 )
                 fixtures = _read_fixtures(session)
-                records = _read_records(session, full_metrics=full_metrics)
+                listed = awarded_results.bind(*_read_awarded(session))
+                unread = awarded_results.unread_pages(listed)
+                records = _read_records(session, full_metrics=full_metrics, unread=unread)
                 return cls(
                     records,
                     fixtures,
```

## 附二：T261-1 的参考测试

`tests/test_t261_provider_mistakes.py`（212 行，SHA-256 `17ecbb8d374bc539fed9129b9c5cbc12efa6da1f1f2fe96ea75e99325dfa866f`）。借 T226、T142、T164 三份测试里的小库，全是合成数据，不联网。

Claude 断网跑过：这 28 条全过；`test_t142*` 到 `test_t245*` 里和进球定价有关的 61 份旧测试一个字没改，全过；把附一故意改坏 25 处，连同 T226 那份测试，处处都有测试不过。审查窗口另跑过和进球定价、积分有关的 95 份，也全过（那时函数名还没改）。

```python
"""Synthetic, offline: what the provider stored wrongly is put right where it is read."""

import pandas as pd
import pytest

import test_t142_history
from test_injuries_storage import injury_database as injury_database
from test_t142_history import _coach, _event, _stat
from test_t164_players import _PAST, _lineup, _past_players
from test_t226_awarded_results import CUTOFF, START, contexts, entry, learned, view
from test_t226_awarded_results import listed as listed
from test_t226_awarded_results import world as world
from zucai.models import Match, Team
from zucai.predict.goal_pricing import awarded_results, history
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.result_source_links import record_result_link

RULED = "fd:ruled"
PAGE = dict(path="state/catalogue/1-1/backfill/45-2024.json", sha256="a" * 64)


def mistake(kind, score=(0, 3), **changes):
    ninety = dict(played_home_goals=0, played_away_goals=2) if kind == "extra_time" else {}
    return entry(RULED, kind, score, **{**ninety, "evidence": [PAGE], **changes})


def misbooked(key=RULED, sides=("away",), **changes):
    row = mistake("wrong_team", match_id=key, wrong_sides=list(sides), **changes)
    return {name: value for name, value in row.items() if name not in ("home_goals", "away_goals")}


def test_goals_of_extra_time_leave_the_score_that_is_learned(world, listed):
    plain = view(history.HistoryCorpus(world))
    listed(mistake("extra_time"))
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    # Rest days, the half-time score and every other row stay as they were.
    assert rows == [dict(r, away_goals=2) if r["match_id"] == RULED else r for r in plain]
    assert learned(corpus.matches(START, CUTOFF)) == learned(rows)
    # The tables and the cup rounds keep the archived score, which names the winner.
    assert learned(corpus.official_results(CUTOFF, rows)) == learned(plain)


def test_a_right_score_of_another_source_stays_official(world, listed):
    """Only the provider's copy is wrong, and the other source's row is the one that counts."""
    copy = world.game("apif:copy", 4, 1, 2, (0, 5))
    record_result_link(world, copy, world.get(Match, RULED), pd.Timestamp("2026-09-05T00:00Z"))
    plain = view(history.HistoryCorpus(world))
    listed(mistake("extra_time", (0, 5), match_id="apif:copy", played_away_goals=3))
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    assert [e.reason for e in corpus.awarded] == [None]
    assert learned(rows) == learned(plain) == learned(corpus.official_results(CUTOFF, rows))
    assert learned(rows)[RULED] == (0, 3) and "apif:copy" not in learned(rows)


def test_an_unknown_score_is_not_learned_but_the_day_counts(world, listed):
    plain = view(history.HistoryCorpus(world))
    listed(mistake("unknown_90"))
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    assert rows == [row for row in plain if row["match_id"] != RULED] != plain
    assert RULED not in learned(corpus.matches(START, CUTOFF))
    assert learned(corpus.official_results(CUTOFF, rows)) == learned(plain)


@pytest.mark.parametrize("kind", ["extra_time", "unknown_90"])
def test_pages_of_two_hours_are_not_read_as_ninety_minutes(world, listed, kind, monkeypatch):
    monkeypatch.setattr(test_t142_history, "TEAMS", (1, 2))
    for key, day in (("apif:cup", 6), ("apif:league", 10)):
        game = world.game(key, day, 1, 2, (0, 3))
        for side in ("home", "away"):
            _stat(world, game, "shots", side, 3, 9)
            _coach(world, game, side, 3, 7)
        _event(world, game, 1, "home", 3, "Goal", "Normal Goal", 20)
    world.flush()
    before = history.HistoryCorpus(world)
    listed(mistake(kind, match_id="apif:cup"))
    corpus = history.HistoryCorpus(world)
    for archive in ("_statistics", "_full_statistics", "_events"):
        old, new = (getattr(item, archive) for item in (before, corpus))
        assert "apif:cup" in old and new == {k: v for k, v in old.items() if k != "apif:cup"}
    # Who the coach was does not depend on how long they played.
    assert corpus._coaches == before._coaches


@pytest.mark.parametrize("kind", ["extra_time", "unknown_90"])
def test_players_of_two_hours_are_not_read_per_ninety_minutes(injury_database, listed, kind):
    _past_players(injury_database)
    _lineup(injury_database, _PAST, fixture="103", away=range(31, 42), away_team=3)
    before = PlayerHistory.read(injury_database)._records
    clubs = dict(match_id="fd:older", home="Synthetic Home", away="Synthetic Opponent A")
    ninety = dict(played_home_goals=0) if kind == "extra_time" else {}
    listed(mistake(kind, (1, 0), **clubs, **ninety, **({"played_away_goals": 0} if ninety else {})))
    after = PlayerHistory.read(injury_database)._records
    # The line-up stays. It does not count minutes.
    assert after == {k: [row for row in v if row.role != "player_stats"] for k, v in before.items()}
    assert after != before and all(after.values())


def test_half_a_page_is_not_read(world, listed, monkeypatch):
    """The stranger's red card must not turn into eleven men for the opponent."""
    monkeypatch.setattr(test_t142_history, "TEAMS", (1, 2))
    game = world.game("apif:cup", 6, 1, 2, (0, 3))
    for side in ("home", "away"):
        _stat(world, game, "shots", side, 3, 9)
    _event(world, game, 1, "away", 3, "Card", "Red Card", 20)
    world.flush()
    listed(misbooked("apif:cup"))
    corpus = history.HistoryCorpus(world)
    assert not any("apif:cup" in a for a in (corpus._statistics, corpus._events))
    (row,) = (r for r in view(corpus) if r["match_id"] == "apif:cup")
    assert row["home_stats"] == row["home_events"] == row["away_events"] == {}


def test_a_wrongly_booked_side_is_a_stranger_and_the_opponent_did_play(world, listed):
    before = history.HistoryCorpus(world)
    plain = view(before)
    # 乙 never played that match, whatever the archive says. 甲 did.
    listed(misbooked())
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    assert [e.reason for e in corpus.awarded] == [None]
    (row,) = (r for r in rows if r["match_id"] == RULED)
    assert (row["home_id"], row["away_id"], row["away"]) == (1, -1, "乙（记错了队）")
    assert learned(rows) == learned(plain) == learned(corpus.official_results(CUTOFF, rows))
    old, new = contexts(plain), contexts(rows)
    changed = {key for key in new if new[key] != old[key]}
    # Only 乙 loses that day: its next game is fd:4. 甲 plays on in fd:3 as before.
    assert changed == {(RULED, "away"), ("fd:4", "home")}
    assert (old["fd:4", "home"]["rest_days"], new["fd:4", "home"]["rest_days"]) == (4, 7)
    for source, teams in ((before, {1, 2}), (corpus, {1, -1})):
        games = MotivationSchedule(source._fixtures, {})._fixtures
        assert {team for f in games if f.match_id == RULED for team in f.sides} == teams


def test_both_sides_can_be_wrong_and_strangers_never_meet(world, listed):
    listed(misbooked(sides=("home", "away")), misbooked("fd:3", away="丙", sides=("away",)))
    corpus = history.HistoryCorpus(world)
    ids = {
        key: (corpus._fixtures[key]["home_id"], corpus._fixtures[key]["away_id"])
        for key in (RULED, "fd:3")
    }
    assert ids == {RULED: (-1, -2), "fd:3": (1, -3)}


def test_a_stranger_has_no_proven_identity(world, listed):
    """This league learns an API result only once both clubs are proven."""
    world.get(Team, 1).aliases = ["apif:美职:team:1"]
    world.game("apif:mls", 6, 1, 2, (0, 3), league="美职")
    listed(misbooked("apif:mls"))
    corpus = history.HistoryCorpus(world)
    assert corpus.fixture("apif:mls")["away_id"] == -1
    assert "apif:mls" not in learned(view(corpus))


def test_a_scheduled_match_has_no_score_to_compare(world, listed):
    world.game("apif:next", 25, 1, 2, None)
    listed(misbooked("apif:next"))
    corpus = history.HistoryCorpus(world)
    assert [e.reason for e in corpus.awarded] == [None]
    assert corpus.fixture("apif:next")["away_id"] == -1


def test_an_entry_stops_once_the_archive_names_another_club(world, listed):
    world.get(Team, 2).name = "乙二"
    world.flush()
    plain = view(history.HistoryCorpus(world))
    fourth = dict(match_id="fd:4", home="乙", away="丁", wrong_sides=["home"])
    listed(misbooked(), mistake("unknown_90", (2, 0), **fourth))
    corpus = history.HistoryCorpus(world)
    assert {e.reason for e in corpus.awarded} == {"那一边已经不是清单里写的那支队"}
    assert view(corpus) == plain


def test_an_unknown_score_can_belong_to_another_club_as_well(world, listed):
    listed(mistake("unknown_90", wrong_sides=["away"]))
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    assert RULED not in learned(rows)
    assert contexts(rows)["fd:4", "home"]["rest_days"] == 7
    assert contexts(rows)["fd:3", "home"]["rest_days"] == 4


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (mistake("extra_time", evidence=[]), "出处"),
        (mistake("extra_time", evidence=[dict(PAGE, sha256="a" * 63)]), "出处"),
        (mistake("extra_time", evidence=[dict(PAGE, path=" ")]), "出处"),
        (mistake("extra_time", evidence=[dict(path=PAGE["path"])]), "出处"),
        (mistake("extra_time", evidence=["not a link"]), "出处"),
        (mistake("extra_time", played_away_goals=3), "不能一样"),
        (mistake("unknown_90", played_home_goals=0, played_away_goals=0), "字段"),
        (mistake("wrong_team", wrong_sides=["away"]), "字段"),
        (entry(RULED, "abandoned", wrong_sides=["away"]), "字段"),
        (misbooked(sides=()), "哪一边"),
        (misbooked(sides=("away", "home")), "哪一边"),
        (misbooked(sides=("away", "away")), "哪一边"),
        (entry(RULED, "abandoned", evidence=[PAGE]), "出处"),
    ],
)
def test_a_malformed_entry_refuses_the_whole_list(listed, row, message):
    listed(row)
    with pytest.raises(ValueError, match=message):
        awarded_results.read_awarded_results()


def test_pages_and_links_both_prove_a_mistake(listed):
    listed(mistake("extra_time", evidence=[PAGE, "https://example.com/report"]), misbooked("fd:4"))
    assert [e.kind for e in awarded_results.read_awarded_results()] == ["extra_time", "wrong_team"]
```

## 附三：第 12～14 条和 `swapped_pages` 的参考改法

审查窗口写的，叠在附一上面：先 `git apply` 附一，再 `git apply` 这一份（279 行，SHA-256 `fc92c80eaa5f5bcf8221cbd774731dca0b53e5e52448f0e80a7a461551af12e2`）。和 T260 的省内存补丁谁先谁后都装得上（它试过三种次序，装出来是同一棵树）。

```diff
--- a/src/zucai/predict/goal_pricing/awarded_results.py
+++ b/src/zucai/predict/goal_pricing/awarded_results.py
@@ -11,7 +11,7 @@ from zucai.predict.goal_pricing.league_standings import _sources, _text, _timest
 PATH = Path(__file__).resolve().parents[4] / "data/model/awarded_results.json"
 KINDS = ("not_played", "abandoned", "overturned")
 # Nobody ruled anything here. The provider stored the match wrongly, and its row stays as it is.
-MISTAKES = ("extra_time", "unknown_90", "wrong_team")
+MISTAKES = ("extra_time", "unknown_90", "wrong_team", "swapped_pages")
 # These two are about the score. One of their sides can be booked wrongly as well.
 _SCORED = ("extra_time", "unknown_90")
 _SCORE = ("home_goals", "away_goals")
@@ -57,6 +57,9 @@ def _goals(entry, names):
 
 
 def _fields(entry, kind):
+    if kind == "swapped_pages":
+        # Clubs and score are right. Only what one of them did is stored under the other.
+        return _FIELDS - set(_SCORE)
     if kind == "wrong_team":
         # The score is right, and a match nobody played yet has none.
         return (_FIELDS - set(_SCORE)) | {"wrong_sides"}
@@ -139,7 +142,7 @@ def bind(entries, stored, usable=None):
             reason = "库里没有这一场"
         elif any(clubs[side] != name for side, name in entry.wrong):
             reason = "那一边已经不是清单里写的那支队"
-        elif entry.kind == "wrong_team":
+        elif entry.kind in ("wrong_team", "swapped_pages"):
             pass
         elif status != "finished":
             reason = "这一场不是已结束"
@@ -151,14 +154,14 @@ def bind(entries, stored, usable=None):
     return tuple(bound)
 
 
-def unread_pages(entries):
+def unread_pages(entries, kinds=MISTAKES):
     """Matches whose technical pages must not be read as ninety minutes of both clubs.
 
     With extra time the pages count two hours, although the provider calls them ninety minutes.
     Half a page of a wrongly booked match is no better: a red card on the other side would
     read as none.
     """
-    return frozenset(e.match_id for e in entries if e.reason is None and e.kind in MISTAKES)
+    return frozenset(e.match_id for e in entries if e.reason is None and e.kind in kinds)
 
 
 def summary(entries):
--- a/src/zucai/predict/goal_pricing/health_check.py
+++ b/src/zucai/predict/goal_pricing/health_check.py
@@ -375,6 +375,7 @@ def inspect_inputs(database, batch_dir, parameters, *, paths=False):
         with _measure(times, "players"):
             players = PlayerHistory.read(database, with_absences=False, full_metrics=True)
             census.player_inputs(players, rows, prepared, targets)
+            turned = Counter(role for _, role in players.swapped_pages)
         training = census.summary(rows, linked_inputs, archive["years"])
         del players, rows, linked_inputs, prepared
         gc.collect()
@@ -412,6 +413,7 @@ def inspect_inputs(database, batch_dir, parameters, *, paths=False):
         paths=comparisons,
         hand_lists=hand_lists,
         awarded_results=awarded,
+        swapped_pages=dict(xi=turned["start"], players=turned["player_stats"]),
     )
 
 
--- a/src/zucai/predict/goal_pricing/health_report.py
+++ b/src/zucai/predict/goal_pricing/health_report.py
@@ -199,6 +199,8 @@ LABELS = {
     "extra_time": "加时算进了比分",
     "unknown_90": "九十分钟比分查不到",
     "wrong_team": "记错了队",
+    "swapped_pages": "两队写反的页",
+    "xi": "首发名单",
     "problems": "要处理条数",
     "problem_counts": "各项要处理条数",
     "adjustments": "官方调整",
@@ -521,6 +523,13 @@ def _awarded(awarded):
     ]
 
 
+def _swapped(pages):
+    return [
+        "",
+        f"两队写反、读的时候调过来的：首发名单 {pages['xi']} 页，球员数据 {pages['players']} 页。",
+    ]
+
+
 def render(doc):
     audit = doc["red_lines"]
     archive = doc["archive"]
@@ -734,4 +743,5 @@ def render(doc):
                     f"  - 人数超过 {_ABSENCE_LIMIT}：{row['match_id']} {_label(side)}，原数 {raw}"
                 )
     lines.extend(["", *_hand_lists(lists), *_awarded(doc["awarded_results"])])
+    lines.extend(_swapped(doc["swapped_pages"]))
     return "\n".join(lines) + "\n"
--- a/src/zucai/predict/goal_pricing/t164_players.py
+++ b/src/zucai/predict/goal_pricing/t164_players.py
@@ -15,7 +15,7 @@ import pandas as pd
 from sqlalchemy import and_, create_engine, inspect, or_, select
 from sqlalchemy.orm import Session
 
-from zucai.models import Match, MatchLineup
+from zucai.models import Match, MatchEvent, MatchLineup
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing import awarded_results
 from zucai.predict.goal_pricing.absence_history import SIDES, AbsenceHistory
@@ -96,6 +96,8 @@ _POSITION = {
 _ZERO = (0.0, 0.0)
 _DAY = pd.Timedelta(days=1)
 _NANOSECOND = pd.Timedelta(nanoseconds=1)
+# Eleven players for ninety minutes make 990. Two of them sent off at kickoff still leave 810.
+MIN_SIDE_MINUTES = 800
 
 
 @lru_cache(maxsize=65536)
@@ -244,7 +246,7 @@ def _decode(row, *, full_metrics=False):
     )
 
 
-def _read_records(session, *, full_metrics=False, unread=()):
+def _read_records(session, *, full_metrics=False, unread=(), swapped=()):
     records = defaultdict(list)
     if not inspect(session.connection()).has_table(MatchLineup.__tablename__):
         return records
@@ -282,7 +284,11 @@ def _read_records(session, *, full_metrics=False, unread=()):
                 ),
                 # Pregame lineups are attached to scheduled matches with
                 # period_basis=unknown. Their roster does not use a period.
-                and_(model.endpoint == "lineups", model.role.in_(("start", "team"))),
+                and_(
+                    model.endpoint == "lineups",
+                    model.role.in_(("start", "team")),
+                    model.match_id.not_in(swapped),
+                ),
             ),
             or_(
                 and_(model.side == "home", model.team_id == Match.home_team_id),
@@ -297,6 +303,94 @@ def _read_records(session, *, full_metrics=False, unread=()):
     return records
 
 
+def _read_booked(session):
+    """Who scored or was carded for each side, and when that was known."""
+    booked = defaultdict(list)
+    model = MatchEvent
+    if not inspect(session.connection()).has_table(model.__tablename__):
+        return booked
+    query = (
+        select(
+            model.match_id,
+            model.side,
+            model.player_id,
+            model.captured_utc,
+            model.available_utc,
+            model.availability_basis,
+            Match.kickoff_utc,
+        )
+        .join(Match, Match.match_id == model.match_id)
+        .where(
+            model.provider == "apif",
+            model.endpoint == "events",
+            model.event_type.in_(("Goal", "Card")),
+            # An own goal is stored under the side that it counts for.
+            model.detail != "Own Goal",
+            model.side.in_(SIDES),
+            model.player_id > 0,
+        )
+    )
+    for row in session.execute(query):
+        published = _capture_time(row.available_utc) if row.available_utc else None
+        known = _historical_time(
+            row.kickoff_utc, _capture_time(row.captured_utc), published, row.availability_basis
+        )
+        booked[row.match_id].append((row.side, row.player_id, known))
+    return booked
+
+
+def _turn_swapped(records, booked):
+    """Give a page back to the clubs that its players belong to.
+
+    The provider sometimes stores the home squad under the away club and the other way round.
+    It books goals and cards of the same match correctly. A page is swapped when all of those
+    players that it lists stand on the other side. What was known later must not decide that.
+    """
+    turned = set()
+    for match, players in booked.items():
+        for role in ("start", "player_stats"):
+            squads = {
+                side: {
+                    row.player: row.effective
+                    for row in records.get((match, side), ())
+                    if row.role == role and row.effective is not None
+                }
+                for side in SIDES
+            }
+            own = other = 0
+            for side, player, known in players:
+                for name, squad in squads.items():
+                    if player in squad and known is not None and known <= squad[player]:
+                        own += name == side
+                        other += name != side
+            if other and not own:
+                pages = [
+                    [row for row in records.get((match, side), ()) if row.role == role]
+                    for side in SIDES
+                ]
+                for side, page in zip(SIDES, reversed(pages), strict=True):
+                    rest = [row for row in records.get((match, side), ()) if row.role != role]
+                    records[match, side] = rest + page
+                turned.add((match, role))
+    return turned
+
+
+def _turn_captures(captures, records, turned):
+    """The stored receipts of a swapped line-up name its players under the same wrong clubs."""
+    fixtures = {
+        row.fixture
+        for match, role in turned
+        if role == "start"
+        for side in SIDES
+        for row in records[match, side]
+        if row.role == "start"
+    }
+    for fixture in fixtures:
+        home, away = ((fixture, side) for side in SIDES)
+        captures[home], captures[away] = captures.get(away, []), captures.get(home, [])
+    return captures
+
+
 def _blank_census():
     return np.zeros((len(PLAYER_BLANK_METRICS), 3), dtype=np.int64)
 
@@ -603,6 +697,7 @@ class PlayerHistory:
         self.cache_token = object()
         self._revision_clocks = {}
         self._match_cache = {}
+        self.swapped_pages = ()
 
     def _available_from(self, *, players_only):
         available = {}
@@ -668,8 +763,12 @@ class PlayerHistory:
                 fixtures = _read_fixtures(session)
                 listed = awarded_results.bind(*_read_awarded(session))
                 unread = awarded_results.unread_pages(listed)
-                records = _read_records(session, full_metrics=full_metrics, unread=unread)
-                return cls(
+                swapped = awarded_results.unread_pages(listed, ("swapped_pages",))
+                records = _read_records(
+                    session, full_metrics=full_metrics, unread=unread, swapped=swapped
+                )
+                turned = _turn_swapped(records, _read_booked(session))
+                history = cls(
                     records,
                     fixtures,
                     _read_links(session, fixtures),
@@ -679,6 +778,9 @@ class PlayerHistory:
                     ),
                     full_metrics=full_metrics,
                 )
+                _turn_captures(history._lineup_captures, records, turned)
+                history.swapped_pages = tuple(sorted(turned))
+                return history
         finally:
             engine.dispose()
 
@@ -768,7 +870,11 @@ class PlayerHistory:
             old = versions.get(row.player)
             if old is None or (row.version, row.captured) > (old.version, old.captured):
                 versions[row.player] = row
-        return tuple(versions[player].appearance for player in sorted(versions))
+        squad = tuple(versions[player].appearance for player in sorted(versions))
+        if self.full_metrics and sum(p.minutes for p in squad) < MIN_SIDE_MINUTES:
+            # The page stopped halfway, or lists only some of those who played.
+            return ()
+        return squad
 
     def _match_appearances(self, members, kickoff, cutoff, *, counts=None):
         sides = tuple(self._appearances(members, side, kickoff, cutoff) for side in SIDES)
```

## 附四：第 12～14 条的参考测试

`tests/test_t261_swapped_pages.py`（167 行，SHA-256 `6b0c1739a4c7c42af6a0857df758b2b26bcaa4acc3fed55710a9e5302e5a66f3`）。同样是合成数据，不联网。

审查窗口故意改坏 18 处，全抓到（17 处这一份抓，1 处附二抓）。Claude 在自己那棵树上断网重跑：附二、附四和 T226、T164 球员那两份，一共 104 条全过；没装附三时，附四这 14 条一条都不过；别的旧测试跑了 77 份，全过，只有第 6 条说的两处假数据要改。审查窗口另跑了相关的 91 份（1,226 条），也全过；两边都还没跑整套。

```python
"""Synthetic, offline: pages stored under the wrong club, and pages that stopped halfway."""

import pytest

import test_t142_history
from test_injuries_storage import injury_database as injury_database
from test_t142_history import _event, _stat
from test_t164_players import _HOME, _lineup, _player, _store, _write_labels
from test_t226_awarded_results import learned, view
from test_t226_awarded_results import listed as listed
from test_t226_awarded_results import world as world
from test_t261_provider_mistakes import misbooked
from zucai.predict.base import utc
from zucai.predict.goal_pricing import awarded_results, history
from zucai.predict.goal_pricing.t164_players import PlayerHistory

KICKOFF, CUTOFF = utc("2024-08-20T12:00:00Z"), utc("2024-09-10T11:00:00Z")
PAGE, LATER = "2024-08-20T15:00:00Z", "2024-08-21T15:00:00Z"
# The past match of the synthetic archive: club 1 at home against club 3.
FIXTURE, MATCH, GUESTS = "103", "fd:older", range(31, 42)
SIDES = ("home", "away")


def event(team, player, kind="Goal", detail="Normal Goal"):
    return dict(
        time=dict(elapsed=20, extra=None),
        team=dict(id=team),
        player=dict(id=player),
        assist=dict(id=None),
        type=kind,
        detail=detail,
    )


def events(database, *items, captured=PAGE):
    _store(database, "events", FIXTURE, list(items), captured)


def players(database, home, away, *, minutes=90):
    def page(team, ids):
        return dict(team=dict(id=team), players=[_player(i, 1, minutes=minutes) for i in ids])

    _store(database, "players", FIXTURE, [page(1, home), page(3, away)], PAGE)


def lineups(database, home, away):
    _lineup(database, PAGE, fixture=FIXTURE, home=home, away=away, away_team=3)


def read(database, *, full_metrics=True):
    return PlayerHistory.read(database, full_metrics=full_metrics)


def squads(past, role):
    return [
        {row.player for row in past._records[MATCH, side] if row.role == role} for side in SIDES
    ]


@pytest.fixture
def archive(injury_database):
    _write_labels(injury_database)
    return injury_database


@pytest.mark.parametrize("role", ["start", "player_stats"])
def test_a_swapped_page_goes_back_to_its_clubs(archive, role):
    (lineups if role == "start" else players)(archive, GUESTS, _HOME)
    before = read(archive)
    assert squads(before, role) == [set(GUESTS), set(_HOME)] and before.swapped_pages == ()
    events(archive, event(1, _HOME[0]), event(3, GUESTS[4], "Card", "Yellow Card"))
    after = read(archive)
    assert squads(after, role) == [set(_HOME), set(GUESTS)]
    assert after.swapped_pages == ((MATCH, role),)


def test_the_stored_receipt_of_a_swapped_line_up_is_read_the_same_way(archive):
    lineups(archive, GUESTS, _HOME)
    events(archive, event(1, _HOME[0]))
    for past in (read(archive), read(archive).truncated(CUTOFF)):
        found = [past._lineup((MATCH,), side, CUTOFF) for side in SIDES]
        assert [set(item.players) for item in found] == [set(_HOME), set(GUESTS)]


def test_only_the_swapped_page_of_a_match_moves(archive):
    players(archive, GUESTS, _HOME)
    lineups(archive, _HOME, GUESTS)
    events(archive, event(1, _HOME[0]))
    past = read(archive)
    assert squads(past, "player_stats") == squads(past, "start") == [set(_HOME), set(GUESTS)]
    assert past.swapped_pages == ((MATCH, "player_stats"),)


@pytest.mark.parametrize(
    "items",
    [
        # One of them stands where the page puts him.
        [event(1, _HOME[0]), event(1, GUESTS[0])],
        # An own goal is stored under the side that it counts for, substitutions follow the page.
        [event(3, GUESTS[0], detail="Own Goal"), event(1, _HOME[1], "subst", "Substitution 1")],
        # Nobody on either list.
        [event(1, 999)],
    ],
)
def test_a_page_stays_without_clear_proof(archive, items):
    lineups(archive, GUESTS, _HOME)
    events(archive, *items)
    past = read(archive)
    assert squads(past, "start") == [set(GUESTS), set(_HOME)] and past.swapped_pages == ()


def test_goals_known_after_the_page_do_not_decide(archive):
    lineups(archive, GUESTS, _HOME)
    events(archive, event(1, _HOME[0]), captured=LATER)
    assert read(archive).swapped_pages == ()


def test_a_page_that_stopped_halfway_is_not_read(archive):
    players(archive, _HOME, GUESTS, minutes=31)
    for full, count in ((True, 0), (False, 11)):
        past = read(archive, full_metrics=full)
        assert [len(past._appearances((MATCH,), s, KICKOFF, CUTOFF)) for s in SIDES] == [count] * 2


def test_two_men_sent_off_leave_a_whole_page(archive):
    """Nine full matches stay. Eight do not, and the opponent's half of the page still counts."""
    players(archive, _HOME[:9], GUESTS[:8])
    past = read(archive)
    assert [len(past._appearances((MATCH,), s, KICKOFF, CUTOFF)) for s in SIDES] == [9, 0]


def swapped_entry(key):
    return {k: v for k, v in misbooked(key).items() if k != "wrong_sides"} | dict(
        kind="swapped_pages"
    )


def test_a_listed_match_keeps_its_score_and_loses_its_pages(world, listed, monkeypatch):
    monkeypatch.setattr(test_t142_history, "TEAMS", (1, 2))
    game = world.game("apif:cup", 6, 1, 2, (0, 3))
    for side in SIDES:
        _stat(world, game, "shots", side, 3, 9)
    _event(world, game, 1, "home", 3, "Card", "Red Card", 20)
    world.flush()
    plain = learned(view(history.HistoryCorpus(world)))
    listed(swapped_entry("apif:cup"))
    corpus = history.HistoryCorpus(world)
    assert [e.reason for e in corpus.awarded] == [None] and learned(view(corpus)) == plain
    assert not any("apif:cup" in a for a in (corpus._statistics, corpus._events))


def test_a_listed_match_shows_no_squad_at_all(archive, listed):
    """Nobody scored or was carded, so only the list can say that its pages are swapped."""
    lineups(archive, GUESTS, _HOME)
    players(archive, GUESTS, _HOME)
    assert squads(read(archive), "start") == [set(GUESTS), set(_HOME)]
    listed(swapped_entry(MATCH))
    past = read(archive)
    assert squads(past, "start") == squads(past, "player_stats") == [set(), set()]
    assert [past._lineup((MATCH,), side, CUTOFF) for side in SIDES] == [None, None]


@pytest.mark.parametrize("extra", [dict(wrong_sides=["home"]), dict(home_goals=0, away_goals=3)])
def test_such_an_entry_names_neither_a_side_nor_a_score(listed, extra):
    listed(swapped_entry("apif:cup") | extra)
    with pytest.raises(ValueError, match="字段"):
        awarded_results.read_awarded_results()
```

## 附五：同一场开了两个编号的测试（12-29 补）

`tests/test_t261_surplus_copy.py`（57 行，SHA-256 `ac6b942cb99adc11d2f9cc0472635c7a79796c3a29959fa648b238a37ce8d422`）。合成数据，不联网；套在附一到附四上跑过，4 条全过。

```python
"""Synthetic, offline: one match that the provider numbered twice counts once."""

import pandas as pd
import pytest

from test_t226_awarded_results import CUTOFF, contexts, entry, learned, view
from test_t226_awarded_results import listed as listed
from test_t226_awarded_results import world as world
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.history import _full_training_rows
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule

PAGE = dict(path="state/catalogue/1-1/backfill/45-2024.json", sha256="a" * 64)
NOBODY = ["home", "away"]


def surplus(key, score, **changes):
    return entry(key, "unknown_90", score, **{"evidence": [PAGE], "wrong_sides": NOBODY, **changes})


@pytest.mark.parametrize("day", [4, 5])
def test_a_second_number_for_one_match_leaves_no_trace(world, listed, day):
    plain = history.HistoryCorpus(world)
    before = view(plain)
    world.game("apif:copy", day, 1, 2, (0, 3), hour=13)
    twice = view(history.HistoryCorpus(world))
    assert "apif:copy" in learned(twice) and contexts(twice) != contexts(before)
    listed(surplus("apif:copy", (0, 3)))
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    assert [e.reason for e in corpus.awarded] == [None]
    assert rows == before and contexts(rows) == contexts(before)
    # The tables may keep the row, but under two clubs that are nobody.
    official = [row for row in corpus.official_results(CUTOFF, rows) if row["home_id"] > 0]
    assert learned(official) == learned(plain.official_results(CUTOFF, before))
    games = MotivationSchedule(corpus._fixtures, {})._fixtures
    assert not [f for f in games if f.match_id == "apif:copy" and {1, 2} & set(f.sides)]


def test_the_right_row_survives_when_its_copy_is_turned_round(world, listed):
    """Reversed twins at the same kickoff would both be dropped from the full history."""
    before = _full_training_rows(view(history.HistoryCorpus(world)))
    world.game("apif:turned", 4, 2, 1, (3, 0), hour=12)
    both = _full_training_rows(view(history.HistoryCorpus(world)))
    assert not {"fd:ruled", "apif:turned"} & set(learned(both))
    listed(surplus("apif:turned", (3, 0), home="乙", away="甲"))
    corpus = history.HistoryCorpus(world)
    assert [e.reason for e in corpus.awarded] == [None]
    assert _full_training_rows(view(corpus)) == before


def test_the_copy_is_not_asked_in_the_exam_either(world, listed):
    world.game("apif:copy", 5, 1, 2, (0, 3))
    listed(surplus("apif:copy", (0, 3)))
    corpus = history.HistoryCorpus(world)
    asked = corpus.matches(pd.Timestamp("2026-09-01T00:00Z"), CUTOFF)
    assert "apif:copy" not in {row["match_id"] for row in asked}
```
