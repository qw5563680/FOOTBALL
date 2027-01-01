# T263 新模型加上库里现成的几样：在场时净胜几个球、替补席、红牌停赛、阵型、录像裁判、缺的人平时踢多少；转会；裁判

## 来源

- 所有者 12-26 02:38（语音，转来的）：「不是不是，先加上去。新模型。」02:18：「只要数据是正确的，没有问题的，我缺的字段，缺的东西都给我放进去新模型」。点名的八样和库里的现状：[#228](https://github.com/qw5563680/FOOTBALL/issues/228) 评论 8082676019。
- **所有者 2026-12-28 21:18 同意开工**：「行，开工。告诉经理跟审查。」答的是「新模型先加哪些数据」那一件：谁缺阵、谁首发、进球和换人的时间、黄牌、阵型和站位、转会、替补席、裁判，这一版就加，大考一起考；上下半场分开的数据另要问接口五六天，也放这一版。**这句只是开工，不含合并、安装、上线，也不含花钱。**
- 当时答应过所有者：每一样都放进去试，大考的报告一样一样写明有没有用、帮了多少；开工以前，单子先用大白话讲给所有者听，点头了才交给 Codex。

## 大白话

- 库里有几样东西，新模型一直没读：每场球的进球、换人、红牌在第几分钟；谁坐替补席；排几个后卫几个前锋；录像裁判取消了谁的进球。
- **最有用的是头一样。** 把每场球照换人、红牌切成一段一段，每一段都知道场上是哪二十二个人、两边各进了几个。把两年多的比赛放在一起算，扣掉队友和对手的影响，就知道**一个人在场上的时候，他那队多进几个、少丢几个**。一个不进球、不助攻的后腰，现在的球员分看不大出他的好；这样算看得出来。
- 猜出今天的首发以后，把十一个人的分加起来，和最近十场的首发比；最近十场再和更早的比（越早越不算数）。就知道今天这队比平时强还是弱。
- **替补席**：上一场连大名单都没进的人，这一场多半也不首发。**红牌**：上一场被罚下的，同一个赛事的下一场几乎都不首发。这两样只用来把首发猜得更准。
- **阵型**：最近三场比前面多排了还是少排了后卫、前锋。**录像裁判**：最近十场里被取消了几个进球。这两样粗试看不出多大用处，照说好的也放进去，留不留由大考说了算。
- **缺的人平时踢多少**（12-29 加的第五样）：新模型看缺阵，现在是先猜首发，再比球员的分。拿老比赛一试，几乎没起作用，缺三四个主力和没缺差不多。加一把尺子：缺的人平时踢得多就多算，踢得少就少算，替补也这样算。拿两千五百场老比赛试过，猜得更准一点。
- 它帮我们比赔率多知道什么：谁走了、谁伤了、谁连着几场没进名单，当天就折成「这队今天少进几个、多丢几个」。赔率里多半也有这层意思，帮不帮得上，大考说了算。
- 现在每天的正式预测一个数不变，这几样只有新模型读。哪天要退，程序能整个退掉。

## 所有者点的每一样，落在哪里

| 点名的 | 新模型现在 | 这回 |
|---|---|---|
| 谁缺阵 | 在用：名单 → 猜首发（T150），拿老比赛一试等于没看 | **T263-1「缺的人平时踢多少」**（范围第 11 条）；往年缺的几十个赛季另外补问（一个赛季一次，见 [T224](T224-absence-lists.md)）；已经转走的人不再猜他首发（T263-2） |
| 谁首发 | 在用：往年的首发 | 不变 |
| 进球、换人的时间 | 库里有，没读 | **T263-1「在场时净胜」** |
| 黄牌 | 在用：球队的黄牌张数、球员的黄牌（`full-v1`） | 不另加；累计黄牌停赛记在「以后要补」 |
| 谁助攻 | 在用：球员的助攻（`full-v1`） | 不另加 |
| 录像裁判改判 | 库里有，没读 | **T263-1** |
| 阵型和站位 | 站位在用（猜首发分门将、后卫、中场、前锋）；换没换阵型没读 | **T263-1** |
| 替补席 | 库里有，没读 | **T263-1**，只用来猜首发 |
| 转会 | 库里有，没读 | T263-2（把停着的 #388 里能用的搬过来） |
| 裁判 | 名字只在原样留底里 | T263-3 |
| 上下半场分开的数据 | 没采 | 先采、先存：[T75-2](T75-2-half-time-collection.md)；怎么用进模型：T263-4 |

## 怎么交

五个 PR（T263-3 拆成甲、乙两张），都是 Codex 做、DeepSeek 审、核对窗口合并前核。T263-1 的细则在本单，T263-2 的在 [T263-2-transfers.md](T263-2-transfers.md)（12-31 写好），T263-3 的在 [T263-3-referee.md](T263-3-referee.md)（01-01 写好甲）；T263-3 乙、T263-4 写好以后照所有者 12-30 17:45 点头的做法直接挂表：审查窗口看过、DeepSeek 审过进了主干，就写「能」。

| | 做什么 | 分支 | PR 标题 | 什么时候开工 | 合并以后 |
|---|---|---|---|---|---|
| T263-1 | 五样：替补席和红牌停赛、在场时净胜、阵型、录像裁判、缺的人平时踢多少 | `codex/T263-1-on-pitch` | `【AI交接】T263-1: 新模型加五样，在场时净胜、替补席和红牌停赛、阵型、录像裁判、缺的人平时踢多少` | [T226](T226-awarded-scores.md) 的程序（#563）和 [T245](T245-replay-shards.md) 的程序（#565）都合并以后：附一、附三贴得上，附二、附四跑得过（附二借了 #565 带来的小样） | 派一班 `operation=predict`，正式预测一个字节不变；再派一次试算（`operation=trial`，`{"version":"t164-pre"}`），结果也不变 |
| T263-2 | 转会 | `codex/T263-2-transfers` | `【AI交接】T263-2: 新模型加转会` | T263-1（#609）进了主干以后（要用它的「插口」）；细则见 [T263-2-transfers.md](T263-2-transfers.md) | 一班 `operation=predict`，一次试算 `t164-pre` |
| T263-3 | 裁判。甲把名字存下来，乙放进新模型 | 见 [T263-3-referee.md](T263-3-referee.md) | 见那张单子 | 甲：单子进主干就能。乙：#629 和甲都进主干以后 | 甲：一班 `operation=daily`，可以共用。乙：到时候写 |
| T263-4 | 上下半场分开的技术统计放进新模型 | `codex/T263-4-halves` | `【AI交接】T263-4: 新模型加上下半场` | 细则见 [T263-4-halves.md](T263-4-halves.md)（01-02 写好），单子进主干就能。程序先写；合并以前审查窗口拿 2025 年 8 月以前的真比赛量一遍（原来写的是「粗试过，再写细则」，01-02 改成先写程序、合并前量） | 一班 `operation=predict`，一次试算 `t164-pre` |

- **要在最后那次回放的试跑（T245 验收丁）以前全部装好**，试跑和真跑之间不动。
- T263-1 能整个退回：新文件一个，别的都是加开关；没有哪份存档会因为它变样子。
- 碰到同一批文件的单子：T260、T261-1、T264、T215-2 也等 #563，也改 `history.py`、`t164_players.py` 或体检那两份文件。谁后交审，谁先把主干合进来。Claude 拿参考补丁叠过，撞的只有三处，都是两边各加各的，都留下就对：
  - T260：`t164_players.py` 的 `_read_lineup_captures`，那边把首发编号换成共用的一份；替补席的编号照样走那一份。
  - T261-1：`health_check.py`、`health_report.py`，两边各在后面加一节、加几个字。首发名单两队写反的那 160 场，它装上以后连替补席一起调过来；它没装以前，这些场的阵型、替补席读的是对手的，切段时多半对不上、整场不用。两张都要在试跑以前装好。
  - T264：`history.py` 读比赛事件的那几行，那边把教练吃的红牌抹掉；这边多取两个球员编号。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**：见上。开着的 #562 到 #566、#572、#573、#575、#577 全叠在一起，附一照样直接贴得上（Claude 12-29 01:59 拿 `git merge-tree` 算的，主干 `01827be8`）；#578 自己要先合一次主干，没叠。
2. **数法**：「场」都是读法算完以后的一场（几个来源的同一场并成一场）。「队次」是一场两队各算一次。
3. **实现者拿不拿得到数据**：Codex 手上有还原好的完整技术库（数据 `0e54b370`，#577 的体检用的就是它）。体检的绝对数拿自己那一份对，写明是哪一份。

## 现状

程序：主干 `d46f188a` 上叠 #542、#545、#554、#562 到 #566、#573，再加附一（Claude 自己叠的；前三张后来都合进了主干）。库：数据分支 12-11 那份还原的完整技术库（比赛到 12-10 前后），断网、只读，Claude 数的。这几个数是存过的每一版都算；同一张页采过两次的算两次。

1. **事件**（`match_events`，只有接口那一路）：换人两头都有球员编号的 342,071 条；缺上场那个人的 389 条，缺下场的 1,372 条，两头都缺 234 条。红牌（含两黄变红）有编号的 6,525 条，没有的 279 条（多是教练、替补席上的人）。录像裁判记录 8,616 条，涉及 6,593 场。
2. **首发页**：35,406 场有首发，35,405 场写了替补席（719,645 人次；一人一场只算一次是 674,802）。入库记录（`stats_ingest_audit`）里本来就列着替补席的编号，读首发的时候顺手就有，不用多读库。
3. **拼得通**：先发十一人、换人、红牌、进球照分钟走一遍，人数、名字对得上，两边进球加起来又等于库里的 90 分钟比分，才算拼得通。照年份（UTC）数，截点 2026-12-10：

   | 年 | 写了替补席（队次） | 有事件记录（场） | 有录像裁判记录（场） | 有编号的红牌 | 拼得通（场） |
   |---|---:|---:|---:|---:|---:|
   | 2023 | 13,538 | 6,899 | 1,046 | 1,118 | 6,535 |
   | 2024 | 20,111 | 10,053 | 1,737 | 1,643 | 9,690 |
   | 2025 | 19,392 | 10,441 | 1,928 | 1,687 | 8,985 |
   | 2026 | 17,353 | 8,709 | 1,714 | 1,356 | 7,749 |

   2023 年以前一场都没有。拼不通的，2023、2024 年占 5.3%、3.6%，2025、2026 年占 13.9%、11.0%；3,143 场拼不通的里头，2,151 场是接口只给了事件、没给首发（国际友谊赛、挪威杯、英足总杯最多），874 场是换人缺编号（820 场缺下场的那个人，八百场在 2025 年以后），118 场是人数、名字或进球对不上。
4. **新模型现在读事件，只读两样**：点球进球、红牌后少一人踢了多久（`history.py` 的 `_events_by_side`）。首发页只读十一个首发。
5. **猜首发现在猜得多准**：最近十场里首发过的人里挑，平均十一个猜对八个（T150 的报告；Claude 另拿 2025 年 8 月以前的 17,752 队次数过，8.04 个）。
6. **每天的存档会查「没有缺阵名单」的比赛**：`daily.py` 的 `_valid_absence_effect`，两边都没有名单的一场，「带伤停」和「不带伤停」两份预测只要差一个数，那一天整份预测就不收。新加的东西碰到这一条，要当心（见范围第 5 条）。

## 范围（T263-1）

附一是 Claude 写好、试过的参考程序，附二是新测试。附三接着附一打：第五样，连同因为它要改的几处；附四是第五样的测试（附三里带着对附二的六处小改）。照着做，写法可以改；改了哪里、为什么，PR 里写明。

### 1. 插口：`Trial.extras`

- 新模型的一份配置多一格 `extras`，写用了哪几样，次序固定：`("roster", "on_pitch", "shape", "video", "absent_minutes")`，对应替补席和红牌停赛、在场时净胜、阵型、录像裁判、缺的人平时踢多少。以后转会、裁判接在后面。
- 只有「猜首发」这一档（`personnel_mode == "expected"`）能带；写错次序、写重、写了不认识的名字，报错。
- **老版本一个字节不变**：`t164-pre`、`t148-v1` 没有这一格，照旧按空的算；空的时候，写出来的文件里根本不出现 `extras` 这个字。版本参数文件多认一个可有可无的键 `extras`（清单，照上面的次序，只配 `full-v1` 加猜首发）。
- 一样都不带的时候，走的程序、算出来的数和今天一样。
- 回放接力时认「这一块算过没有」的那把钥匙（T245 的 `_job_key`）照旧用整份配置，会多出 `extras` 这一格：装以前算到一半的结果接不上，重算。装在试跑以前，碰不到。

### 2. 事件页怎么读（`t263_on_pitch.py` 的 `read_page`）

- 一场只读一页：截点以前看得到的、最新的一张完整的页，和现在算点球、红牌用的是同一张（`HistoryCorpus.event_page`）。页不完整、一场里两个来源对不上的，照现在的规矩不读。
- 只看 0 到 90 分钟。补时算在第 45、90 分钟；第 0 分钟当第 1 分钟；加时不看。
- 进球：`Goal`，去掉罚丢的点球；乌龙球库里本来就记在得利的那一边。
- 场上的人变：换人（下场的在 `player_id`，上场的在 `assist_id`）、红牌和两黄变红。
- 被取消的进球：录像裁判那几条里，说法以 `goal cancelled` 或 `goal disallowed` 开头的，算在那条记录写的那一边。

### 3. 切段（`cut_stints`）

- 从十一个首发走起，照分钟、补时、先换人后红牌、条目编号的次序，一条一条改场上的人；同一分钟里的进球算在这一分钟换人以前。
- 场上的人一变就切一段，记这一段多少分钟、两边各进几个、场上是谁。
- 换人的两个名字写反了，看谁在场就认得出来，照认。换人缺编号、上场的人已经在场、下场的人不在场，**整场不用**。红牌罚的人不在场上（教练、替补席），场上不变。
- 两边进球加起来不等于库里的 90 分钟比分，整场不用。

### 4. 在场攻防分（`fit_scores`）：每个月初算一次

- 每一段出两行：主队每 90 分钟进几个、客队每 90 分钟进几个。一行 = 一个公共的底 +（主队才有的）主场那一份 + 多一个人（少一个人）的那一份 + 本队场上每个人的进攻分 − 对手场上每个人的防守分。
- 每行的分量 = 分钟 ÷ 90 × 0.5 的（离月初的天数 ÷ 730）次方。
- 球员的分往 0 拉（岭回归，力度 1000），前三个公共的数只轻轻拉（1）。没见过的人算 0，也就是平均水平。
- 只用月初零点（UTC）以前看得到的比赛、页和比分，和这个月的球员分用同一批比赛。
- 从 0 开始解，解到剩下的误差可以不计；先算哪个月、比赛排什么次序，结果都一样。
- **730 天、1000 这两个数，是拿 2025 年 8 月以前的比赛定的，大考里不再挑。**

### 5. 每队四个数（`PitchScores.evidence`）

- 平时 = 月初以前看得到的、这队首发齐的每一场，十一人总分按 0.5 的（天数 ÷ 730）次方加权平均；首发齐的不到 8 场，这一项算没有。
- 近来 = 最近十场首发十一人总分的平均（就是猜首发用的那十场）；不到 3 场，算没有。
- 今天 = 猜出来的十一人（开赛前真拿到官方首发就用官方的）的总分。
- 进模型的是「近来 − 平时」「今天 − 近来」，进攻看本队，防守看对手。
- 四个系数只许往讲得通的方向走（自己的人变强，不会让自己少进），由历史比赛学。
- **这四个数，拿没拿到缺阵名单都算。** 没有名单，也照样猜得出十一个人（近来谁在踢、谁连着几场没进名单）。
- 每场本来就出两份预测：带伤停的、不带伤停的，日报拿两份的差来写「伤停影响多少」。不带伤停的那一份，「今天」换成**没有名单时会猜的那十一个人**（`nominal_attack`、`nominal_defense`）。所以两边都没有名单的比赛，两份一个数不差；有名单的，差的正好是名单带来的那一截。
- 只有比较「猜首发有没有用」的那一回，把「今天」那两个一起关掉；近来那两个不关。

### 6. 替补席和红牌停赛（`roster`）：只帮着猜首发

- 猜首发的十九样后面加六样：上一场坐替补席；上一场不在大名单；连着两场不在；连着三场不在；最近十场进了大名单的里头，首发占几成（越近越重）；同一个赛事的上一场被罚下。
- 首发页没写替补席的那一场，不猜他在不在大名单。
- 带这一样的，自己学一套把握；不带的，还是十九样、原来那一套，一个字节不变。
- 每天的附件和回放的底稿里，`expected_lineup_models.fields` 照实写二十五样，读回来的检查也认。

### 7. 阵型（`shape`）、录像裁判（`video`）

- 阵型两个数：最近三场首发的后卫平均人数减最近十场的，前锋也这样；十一个人的站位都清楚的不到 5 场，算没有。
- 录像裁判两个数：最近十场平均每场被取消几个进球，对手平均每场被取消几个。只在这个赛事最近一年见过录像裁判记录时才算；不到 5 场，算没有。
- 这两样系数正负都行，由历史比赛学。

### 8. 选参：**先全带上，一样一样拿掉试**

- 原来的几轮选参都带着五样走。最后加六轮：单独拿掉每一样各一轮；再把前四样一起拿掉一轮，「缺的人平时踢多少」不跟着拿（为什么，见第 11 条）。
- 拿掉以后每场比分的损失低出 0.0005 以上，才拿掉；不然留着（所有者要的是先放进去）。0.0005 和「差不多就取排在前面的」都是现成的规矩（T164 2.4）。
- 只看选参窗口。留出、全新两段不回头看。
- 只有完整版（`full-v1`）的回放走这六轮；老的写法一轮不多。

### 9. 报告、日报、体检

- 最终报告「各项数据在选参窗口的表现」那张表多五行，每样「用」「不用」的四种得分、盖住多少场、结论，照现有的写法。
- 「伤停力度是不是零」现在有三处在看：回放收尾的停止条件、报告里那句话、日报里那句话。在场的「今天 − 近来」也是缺阵带来的，三处都把它算进去，「缺的人平时踢多少」那两列也算；日报写「比平时弱／强」时，几份力度加在一起看。
- 体检多一节「10 替补席、红牌和在场时进几个丢几个」：上面「现状」第 3 条那张表，加上本月用了几场、几段、几个人，和缺阵那一行（第 11 条）。

### 10. 文档

- `docs/ARCHITECTURE.md`「T164 完整版模型」那一章加一节，写清这五样怎么读、怎么算、放在哪一格（第五样写明平常值从哪来、非联赛那一半借哪六列）；「T150-4 猜首发」那一节里写着「19 个输入」「20 个数」「不读阵型列」的地方，补上带 `roster` 时的样子。
- `README.md` 写新一轮伤停读法的那几段（第 182–191 行），补一句：带替补席和停赛时多六样。

### 11. 第五样：缺的人平时踢了几成时间（`absent_minutes`，12-29 加）

- **为什么加**：新模型现在看缺阵只有两列：先猜首发，再拿猜出来的十一个人和平时的首发比球员分。拿老比赛一试，等于没看：两边都有名单的 2,510 场里，带着它和不看缺阵比，胜平负一样准，比分还差一点点（见「试做」第 9 条）。球员分太粗，猜首发又错一两个人，两道一折，剩不下多少。换一把直接的尺子，同一批比赛上就看得出来了。
- **怎么算**（`minutes_evidence`）：名单上缺的人，在本队最近十场里一共踢了多少分钟（一人一场最多算 90），除以（90 × 那十场里有上场时间的场数），就是「缺了几个踢满的人」。最近十场和猜首发用的是同一批。有上场时间的不到 5 场，或者没有名单，算没有，写 0。
- **先减掉平常值**：谁家的名单上都会缺人。每一折的训练行里，有名单的那些边平均缺几个，现算，存在这一折里，回执写 `usual_absent_minutes`；猜的时候用同一个。进模型的是比平常多缺了几个、少缺了几个。
- **两列，系数只许往讲得通的方向走**：本队多缺，自己少进；对手多缺，自己多进。各带一个「知不知道」的记号。
- **名单照现在那两列的规矩**：截点以前看得到的才算。「不带伤停」的那一份里，这两列写 0；比较「猜首发有没有用」的那一回，它也一起关；它自己另有「用」「不用」一行。
- **杯赛、欧战、国家队那一半，借联赛学到的**：说「谁踢、谁不踢」的六列（现在那两列，「今天 − 近来」那两列，新的两列），连同各自的记号，不自己学，照抄联赛那一半学到的系数；先把它们加进底子，剩下的列再自己学。这一半有名单的比赛太少（现在只有欧冠），自己学会乱跳：2024-09-19 布雷斯特对格风暴，主胜 60.0，附一写成 44.5，光「有没有名单」那个记号就学出 −21%；借了以后 60.8。[T224](T224-absence-lists.md) 补问以后，二十来个赛事头一回有名单，不借更跳。
  - 五样里**带了任何一样就借**；一样都不带的版本照旧各学各的，一个字节不变。一折里一场联赛都没有，借来的写 0。
- **大考最后那一轮「一起拿掉」不带它**：挑参数那一段（2025 年 8 月到 2026 年 6 月）没有一份开赛前采到的名单，它在那里分不出好坏，不该因为另外四样一起不好就被带走。单独拿掉它的那一轮照旧。
- **日报**：换上新模型以后才看得到的那两句跟着改，换以前日报一个字不变。「比平时弱／强」把三份力度加在一起看；猜不出首发、但数得出缺多少时间的，写「只按缺的人平时踢多少时间计入」，不再写「缺阵没有计入」。
- **体检**：第 10 节后面多一行：有名单、又数得出上场时间的有几队次，平均缺几个踢满的人。为了数它，体检要多读一遍缺阵名单（审查窗口量的：多花 10 秒上下）。

## 不做

- 不动正式模型、不动每天的预测、不动日报的版式；不改表、不改采集、不发新的请求。
- 不碰赔率；不用截点以后的东西；这一场自己的实际首发、换人、进球，一个字都不拿来预测这一场。
- 不做累计黄牌停赛（各赛事几张停一场，规矩不一样，手上没有）。
- 不照阵型分配猜首发的名额、不把「最近在别的队露过面」的人剔掉、不看上上场的红牌：都试过，猜得更差或者没差别（见「试做」）。
- 不看这一批数在选参、留出、全新三段比赛上准不准。那是大考的事。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附二、附四的测试全过；全量测试、`ruff check`、`ruff format --check` 过。改到的老测试只有两份：`tests/test_t164_replay.py` 里那个假的配置多一格，`tests/test_t164_daily.py` 每天那条路多走一个五样都带的版本。别的老测试一条不改。
2. 一样都不带时，和改以前逐字节相同：`t164-pre`、完整版（猜首发）的预测、底稿、附件、`selection.json`。
3. 赔率、收盘价没有进来（现有的那条防误用测试照过）。
4. **两边都没有缺阵名单的比赛，「带伤停」「不带伤停」两份一个数不差**（附二 `test_a_match_without_rosters_is_the_same_match_with_absences_left_out`；要给够力度、猜得出首发才看得出来）。Claude 试做的头一版错在这里：真换上去，每天那份预测会整份不收。
5. 自己那份完整技术库上：体检命令改前、改后各跑一遍，`--compare` 只多第 10 节，别的一个数不变；贴出第 10 节，和「现状」第 3 条同一个量级；缺阵那一行，和审查窗口数的 6,627 队次、平均 0.97 个同一个量级。

### 乙、整库（核对窗口合并前做）

1. 现在两个版本改前、改后的预测逐字节相同：每天那条路算的 `t148-v1`，试算才算的 `t164-pre`。
2. 整库上，完整版带五样走一周（周一截点，跨一次月）：不报错；量用时，量程序和整机最高占多少内存。**整机超过 14 GB 就停，告诉 Claude。** 只报用时、内存、差别的大小，**不看、不报准不准**。
3. 同一周走两遍，结果逐字节相同。

### 丙、合并以后（Claude 收）

- 确认班 `operation=predict`：六步都成，正式模型还是原来那一版，竞彩场场有预测。
- 试算 `t164-pre`：和核对窗口合并前算的一样。

### 丁、大考

- 试跑（T245 验收丁）里带着五样走通。
- **选参那一段变长**：多十二个候选，推多六七个小时（T245 单子量过，两个候选一周约八十秒、约四十九周）。T245 写了 9 棒、每棒 5 小时 15 分；机器慢一倍的话不够。试跑量完再算，不够就加棒（改流程文件，要所有者自己点合并）。
- 最终报告那五行都在，照实写。

## 以后要补

- 累计黄牌停赛：要先有各赛事「几张停一场、什么时候清零」的规矩。
- 换人缺编号、名字对不上、进球和比分对不上的，整场没用上（2023、2024 年一百场里四五场，2025、2026 年十一到十四场）。
- 补时里的换人、进球都算在第 45、90 分钟，段的长短差几分钟。
- 在场攻防分里，主场那一份照名单上的主队加，没看中立场（中立场表现在是空的，一场都没有）。表填上以前，和「其实客队才有主场」那一处一起，在 T264 里改。
- 录像裁判收回的红牌 136 张，只有 2 张在页上还留着红牌，没去管它。
- 业内还有拿预期进球代替进球来算在场攻防分的做法（见「试做」第 1 条的论文）。逐脚射门的数据现有接口没有。
- 大考里「上一场」会慢一拍：大考的截点是每周一 08:00（北京时间），补采的老比赛要到周一 20:00 才算「知道」，所以周末刚踢完的那一场看不到；每天真出预测时看得到。替补席、停赛这两样，大考里多半显得比实际没用。
- 「缺的人平时踢多少」，大考分不出它好不好：挑参数那一段没有一份开赛前采到的名单。留下它，凭的是「试做」第 9 条。[T259](T259-later-absence-row.md) 那一节「后来才有的名单」看得到它，只给看、不算数。换上新模型以后，开赛前真采到名单的比赛攒够了，单独再数一遍。

## 试做（Claude，断网、只读；只看 2025 年 8 月 1 日以前的比赛，不拿来定留不留）

1. **办法从哪来**：业内管「在场时净胜」叫 plus–minus（加减分）。照的是下面几篇（只看了摘要和公开的那几页）：
   - Kharrat、López Peña、McHale，[Plus-minus player ratings for soccer](https://livrepository.liverpool.ac.uk/id/eprint/3063562) ，EJOR 283(2)，2020：按换人、红牌切段，岭回归，一人一个分；另有拿预期进球代替进球的一版。
   - Hvattum，Offensive and defensive plus–minus player ratings for soccer，Applied Sciences，2020：进攻、防守分开算。
   - Arntzen、Hvattum，[Predicting match outcomes in association football using team ratings and player ratings](https://himolde.brage.unit.no/himolde-xmlui/handle/11250/3036758) ，Statistical Modelling 21(5)，2021：球队实力差加上首发十一人的平均分差，比单用哪一样都准。
2. **两个数怎么定的**（730 天、1000）：拿 2025 年 8 月以前的 15,528 队次试的，看「近来 − 平时」「今天 − 近来」能多解释百分之几的进球差别（下表是进攻、防守分开算的；合成一个数的在 0.31% 到 0.38% 之间）：

   | 半衰期 \ 力度 | 100 | 300 | 1000 | 3000 |
   |---|---:|---:|---:|---:|
   | 365 天 | 0.28% | 0.33% | 0.35% | 0.35% |
   | **730 天** | 0.29% | 0.36% | **0.40%** | 0.41% |
   | 1460 天 | 0.29% | 0.38% | 0.42% | 0.44% |

   照实说：选的这一格不是最高的，最高的是 1460 天配 3000，差得很小（0.04 个百分点）。取 730 天，是因为所有者定过「以近期数据为主」，和正式模型算球队强弱用的 730 天一样；力度取 1000，不去贴着试过的边。
3. **猜首发**（17,752 队次，平均十一个里猜中几个）：

   | 看哪几样 | 猜中 | 有人刚被罚下的 1,292 队次 |
   |---|---:|---:|
   | 现在的十九样 | 8.043 | 7.591 |
   | 加替补席、不在名单那几样 | 8.111 | — |
   | 再加「上一场被罚下」 | **8.141** | **8.004** |

   常踢的人里，上一场被罚下的，同一个赛事下一场首发的只有 3.4%；没被罚下的 73.6%。
   试过、没用上的：把两个月内在别的队名单里露过面的剔掉（7.989，更差）；照阵型分名额（同一批队次上，8.101 变成 7.97～7.98）。
4. **放进新模型粗试八周**（2025-03-10 到 05-19 里挑的八个周一，2,341 场，用附一这一版跑的；每场的对数损失，越小越准）：

   | | 甲型 胜平负 | 甲型 进球 | 乙型 胜平负 | 乙型 进球 |
   |---|---:|---:|---:|---:|
   | 一样不带 | 1.00592 | 1.71623 | 0.99510 | 1.69315 |
   | 四样全带 | 1.00406 | 1.71379 | 0.99289 | 1.68954 |
   | 去掉「在场时净胜」 | 1.00583 | 1.71571 | 0.99429 | 1.69143 |
   | 去掉「替补席和红牌停赛」 | 1.00429 | 1.71383 | 0.99294 | 1.68960 |
   | 去掉「阵型」 | 1.00386 | 1.71363 | 0.99282 | 1.68960 |
   | 去掉「录像裁判」 | 1.00404 | 1.71364 | 0.99328 | 1.69003 |

   四样全带比一样不带，八周里七周（胜平负）、八周（进球）更好。好处几乎全来自「在场时净胜」：单独拿掉它，四个格子八周全变差。别的三样拿掉不拿掉，差的都在运气范围里。八周太短，**只说明方向，不算结论**，留不留由大考定。
5. **力度**（两周，2025-05-12、07-07，两个候选；用附一这一版重跑过）：联赛那一份，四样全带的时候，「近来 − 平时」的系数 0.66～0.94，「今天 − 近来」0～0.21；原来缺阵那一份从 0.04～0.25 变成 0.03～0.24，小了一点，没有归零。杯赛那一份场次少，系数跳得大（「近来 − 平时」0.37～2.38，「今天 − 近来」0～0.38），靠程序里原有的上下限（0～6）和收缩管着，没有另外处理。
6. **用时和内存**（302 场的一周，两个候选）：不带 288 秒，再带四样多 63 秒（用同一份底子），最高 7.2 GB。整库多读的那两样：事件页 102 MB、9 秒，切段 44 MB、8 秒；一个月初解一遍 1～3 秒。
7. **测试**：附二 45 项；连老的一共 64 份文件、948 项全过；故意改坏 89 处，全拦住。把附一、附二从这份单子里原样取出来，装到「主干 `01827be8`＋#563＋#565」的干净副本上，再跑附二和两份改到的老测试，69 项全过，`ruff` 过。整套测试没跑（Codex 跑）。

8. **审查窗口另查过一遍**（2026-12-29，它跑的，Claude 没重跑）：照「范围」的字自己另写了一份拼名单、切段，拿 38,150 场比：34,353 场切得一样，3,797 场两边都说不能用，0 场不一样。2025 年 8 月初那一次解方程，代回去最多差 1.9e-8（等号右边最大约 4 万）。被录像裁判取消的进球对得上的 2,514 个里，2,481 个记在进球被取消的那一队名下，33 个记反。另外故意改坏 28 处，附二全拦住。

9. **第五样（审查窗口试的，Claude 没重跑数，只看过程序、跑过测试）**：每个月初用当时以前的比赛把球队强弱重学一遍，外面那一层也用那份强弱学，再考那一个月；2024 年 1 月到 2025 年 7 月。下面都是和「完全不看缺阵」比，负数是变准（胜平负 / 比分的平均对数损失，方括号是 95% 的范围）：

   | 写法 | 两边都有名单的 2,510 场 | 其中欧冠 126 场 | 主胜平均动、最多动 | 没有名单的 18,297 场最多动 |
   |---|---|---|---:|---:|
   | 附一那样 | +0.0000 / +0.0019 [+0.0002, +0.0035] | +0.0031 / **+0.0326** [+0.0052, +0.0601] | 0.25、16.5 | 6.0 |
   | 加第五样，两半各学各的 | −0.0025 [−0.0040, −0.0010] / −0.0014 [−0.0041, +0.0014] | −0.0113 / +0.0216 [−0.0140, +0.0571] | 1.29、48.4 | 12.0 |
   | 加第五样，只有新两列借 | −0.0022 [−0.0035, −0.0009] / −0.0012 [−0.0038, +0.0013] | −0.0047 / +0.0244 [−0.0051, +0.0539] | 1.21、29.8 | 6.0 |
   | **加第五样，六列都借（附三）** | **−0.0024 [−0.0037, −0.0011] / −0.0029 [−0.0047, −0.0012]** | **−0.0091 [−0.0169, −0.0013] / −0.0091 [−0.0199, +0.0017]** | **1.13、13.7** | **2.8** |
   | 附一加借，没有第五样 | −0.0001 / +0.0003 | +0.0001 / +0.0013 | 0.14、4.2 | 1.6 |

   - 有名单的只有五大联赛和欧冠；五大那 2,384 场，附三是 −0.0020 [−0.0033, −0.0007] / −0.0026 [−0.0044, −0.0008]。杯赛、欧战、国家队全部 6,327 场，六列都借比附一：−0.0006 / −0.0015，都是变准。
   - 学出来的力道（联赛）：每多缺一个踢满的人，自己少进 1.3%，对面多进 3.3%。例子（主胜，不看缺阵 → 附三）：2025-01-10 多特对勒沃库森，多特缺 3.9 个，33.8 → 27.5，2:3 输了；反着的也有，2024-11-02 赫罗纳缺 4 个，65.2 → 58.8，4:3 赢了。
   - 平常值：2025-07-28 那一折 0.965 个。体检那一行，它数的是 6,627 队次、平均 0.97 个。
   - 23,298 人次的名单里，真上了场的只有 8 人次；约百分之七的名字是后来才添上的，所以开赛前采到的名单会比这里少一点人。
   - 不开第五样、一样都不带时，学出来的数、底稿、两份预测和附一逐字节一样（真库，2023-12-04 那个截点，一周 314 场）。故意改坏 52 处，全拦住。
   - Claude 在它那份上改的两处（带了任何一样就借；最后一轮不带第五样）和测试：见附三、附四。装在「主干 `344f80f0`＋#563＋附一」上，连附二、附四在内 57 份相关的测试文件、748 项全过（附二、附四两份 74 项），`ruff check`、`ruff format --check` 过；把这两处各改回去，测试都拦得住。整套测试没跑（Codex 跑）。

   **换了学法以后又量了一遍**（审查窗口 2026-12-30 跑的，Claude 没重跑）：[T269](T269-outer-layer-width.md) 要把外面那一层的 `widen` 改成假，怕第五样跟着不灵，所以五样重量一次。2024 年 1 月到 2025 年 7 月，每个月初重学，21,047 场；底子照 [T268](T268-level-and-cup-home.md)，近况和三样动力都带上。下面是两边都有名单的 2,551 场（五大 2,410、欧冠 141），都和「不看缺阵」比，数的写法同上：

   | 加了什么 | `widen` 为真（现在的做法） | `widen` 为假（T269 的做法） |
   |---|---|---|
   | 只有猜首发 | −0.0001 / −0.0002 | +0.0000 [−0.0001, +0.0001] / +0.0001 [−0.0002, +0.0004] |
   | 猜首发＋前四样 | −0.0001 / −0.0001 | −0.0000 [−0.0002, +0.0002] / +0.0002 [−0.0002, +0.0006] |
   | **五样全带（本单）** | −0.0030 / −0.0040 | **−0.0024 [−0.0037, −0.0012] / −0.0033 [−0.0050, −0.0015]** |
   | 只有第五样 | −0.0030 / −0.0042 | −0.0025 [−0.0037, −0.0012] / −0.0035 [−0.0052, −0.0018] |

   - 第五样在新做法下照样有用，**本单的写法不用改**。猜首发和前四样，两种做法下都看不出用处；留不留，照旧由大考那几轮单独拿掉来定。
   - 总进球那一科，四种都在 ±0.001 以内，看不出。没有名单的 18,496 场：`widen` 为假时四种都不超过 0.0001；为真时胜平负不超过 0.0001，比分和总进球最多差 0.0004。
   - 自己拼离线库的人留意：`match_injuries` 的 `id` 要照原来的留着。收据按这个编号认行，丢了编号，名单一张都认不出来，缺阵那几列全是 0，还不报错。「平常值」应当在 0.96 上下，是 0 就是拼坏了。正式的库是带着编号还原的，没有这个问题。

脚本放进试做脚本分支 `trial-scripts/T263/`。

## 附一：T263-1 的参考程序

照「主干 `01827be8` ＋ #563 的 `bb062cbf`」贴得上（1545 行，19 份文件，加 795 行、减 45 行，SHA-256 `5a094a5bc72469f36956731a84aa2f4deb601c10345db4e2dc7c8acc6ca769c4`），`git apply` 就行；直接贴在没有 #563 的主干上贴不上。最后两份是老测试的小改。附二借了 `tests/test_t245_full_replay.py` 的小样，#565 也合了才跑得过。

```diff
diff --git a/src/zucai/digest_absences.py b/src/zucai/digest_absences.py
index 13119cb..848db8c 100644
--- a/src/zucai/digest_absences.py
+++ b/src/zucai/digest_absences.py
@@ -314,9 +314,37 @@ def _weighted_side(label, players, roster, *, brief):
     return text
 
 
+def _lineup_change(slot, weights):
+    """Today's eleven against the usual one, as the fitted model weighs its two measures."""
+    changes = []
+    for axis, names in (
+        ("attack", ("expected_own_attack", "own_today_attack")),
+        ("defense", ("expected_other_defense", "other_today_defense")),
+    ):
+        change = slot[f"lineup_{axis}_delta"]
+        if names[1] in weights:
+            today = (slot.get("extras") or {}).get(f"today_{axis}")
+            terms = [
+                weights[name] * value
+                for name, value in zip(names, (change, today), strict=True)
+                if value is not None
+            ]
+            change = sum(terms) if terms else None
+        changes.append(change)
+    return changes
+
+
 def _expected_note(match):
     weights = match["t164_fit"].get("personnel", {})
-    zero = weights.get("expected_own_attack", 0) == weights.get("expected_other_defense", 0) == 0
+    zero = not any(
+        weights.get(name, 0)
+        for name in (
+            "expected_own_attack",
+            "expected_other_defense",
+            "own_today_attack",
+            "other_today_defense",
+        )
+    )
     parts, changes = [], []
     for side, label in (("home", "主队"), ("away", "客队")):
         impact = match["absences"][side]
@@ -350,7 +378,7 @@ def _expected_note(match):
             if info["would_start"]:
                 text += f"（{names('would_start')}），顶上来的是 {names('replacements')}"
             text += f"；猜的阵型 {info['formation']}"
-        attack, defense = slot["lineup_attack_delta"], slot["lineup_defense_delta"]
+        attack, defense = _lineup_change(slot, weights)
         if attack is None or defense is None:
             text += "，缺少实力对照，缺阵没有计入"
         elif attack == defense == 0:
diff --git a/src/zucai/predict/goal_pricing/health_check.py b/src/zucai/predict/goal_pricing/health_check.py
index 1c3d13a..008073c 100644
--- a/src/zucai/predict/goal_pricing/health_check.py
+++ b/src/zucai/predict/goal_pricing/health_check.py
@@ -39,6 +39,7 @@ from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
 from zucai.predict.goal_pricing.replay import _read_session
 from zucai.predict.goal_pricing.t164_model import Trial
 from zucai.predict.goal_pricing.t164_players import PlayerHistory
+from zucai.predict.goal_pricing.t263_on_pitch import PitchHistory
 from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory
 from zucai.predict.goal_pricing.version_parameters import read_version_parameters
 
@@ -369,12 +370,13 @@ def inspect_inputs(database, batch_dir, parameters, *, paths=False):
         size = len(rows)
         awarded = awarded_summary(corpus.awarded)
         del form, tables, schedule
-        if not paths:
-            del corpus
         gc.collect()
         with _measure(times, "players"):
             players = PlayerHistory.read(database, with_absences=False, full_metrics=True)
             census.player_inputs(players, rows, prepared, targets)
+            added = health_inputs.added_inputs(PitchHistory(corpus, players), rows, cutoff)
+        if not paths:
+            del corpus
         training = census.summary(rows, linked_inputs, archive["years"])
         del players, rows, linked_inputs, prepared
         gc.collect()
@@ -412,6 +414,7 @@ def inspect_inputs(database, batch_dir, parameters, *, paths=False):
         paths=comparisons,
         hand_lists=hand_lists,
         awarded_results=awarded,
+        added_inputs=added,
     )
 
 
diff --git a/src/zucai/predict/goal_pricing/health_inputs.py b/src/zucai/predict/goal_pricing/health_inputs.py
index 4994b20..2d10f58 100644
--- a/src/zucai/predict/goal_pricing/health_inputs.py
+++ b/src/zucai/predict/goal_pricing/health_inputs.py
@@ -129,7 +129,7 @@ def _technical_audit(corpus, row, audit):
         goals = Counter()
         for item, seen in events:
             audit.observe("events", seen, assumed=item.three_hours != item.conservative)
-            kind, detail, _, _ = item.value
+            kind, detail = item.value[:2]
             if kind == "Goal" and detail.lower() not in {
                 "missed penalty",
                 "cancelled goal",
@@ -393,6 +393,28 @@ class Census:
         }
 
 
+def added_inputs(pitch, rows, cutoff):
+    """What the inputs of T263 read by year, and the on-pitch scores of this month."""
+    years = defaultdict(Counter)
+    for row in rows:
+        counts = years[str(row["kickoff_utc"].year)]
+        members = pitch.players._members(row, cutoff)
+        for side in SIDES:
+            lineup = pitch.players._lineup(members, side, cutoff)
+            counts["bench"] += bool(lineup and lineup.bench)
+        page = pitch.page(members, cutoff)
+        if page is not None:
+            counts["event_pages"] += 1
+            counts["video"] += page.video
+            counts["sent_off"] += sum(map(len, page.sent_off))
+            counts["stitched"] += pitch.game(row, members, page, cutoff) is not None
+    month = cutoff.normalize().replace(day=1)
+    known = (row for row in rows if row["available_utc"] < month)
+    return dict(
+        years=years, month_utc=month.isoformat(), on_pitch=pitch.scores(month, known).receipt
+    )
+
+
 def target_rows(rows, form_history, schedule, tables, trial, audit):
     result = []
     for row in rows:
diff --git a/src/zucai/predict/goal_pricing/health_report.py b/src/zucai/predict/goal_pricing/health_report.py
index 3d7400c..4f75353 100644
--- a/src/zucai/predict/goal_pricing/health_report.py
+++ b/src/zucai/predict/goal_pricing/health_report.py
@@ -215,6 +215,15 @@ LABELS = {
     "actual_teams": "出现队数",
     "expected_teams": "配置队数",
     "most_played": "踢得最多的队已赛场数",
+    "added_inputs": "新加的几样",
+    "bench": "写了替补席的队次",
+    "video": "有录像裁判记录的场数",
+    "sent_off": "有球员编号的红牌",
+    "stitched": "换人和进球拼得通的场数",
+    "on_pitch": "在场攻防分",
+    "stints": "段数",
+    "goals_per_side": "一队一场的进球",
+    "extra_man": "多一个人多进的球",
 }
 _STATUS = {"ok": "照常", LISTED: "只列", PROBLEM: "要处理"}
 _KINDS = {"result": "改判", "points": "加扣分", "playoff": "附加赛不进表"}
@@ -518,6 +527,22 @@ def _awarded(awarded):
     ]
 
 
+def _added(added):
+    names = ("bench", "event_pages", "video", "sent_off", "stitched")
+    lines = [
+        "",
+        "## 10 替补席、红牌和在场时进几个丢几个",
+        "",
+        "| UTC 年 | " + " | ".join(map(_label, names)) + " |",
+        "|---|" + "---:|" * len(names),
+    ]
+    for year, counts in sorted(added["years"].items()):
+        cells = [str(counts.get(name, 0)) for name in names]
+        if any(counts.values()):
+            lines.append(f"| {year} | " + " | ".join(cells) + " |")
+    return [*lines, "", f"{added['month_utc'][:7]} 用的在场攻防分 " + _counts(added["on_pitch"])]
+
+
 def render(doc):
     audit = doc["red_lines"]
     archive = doc["archive"]
@@ -731,4 +756,5 @@ def render(doc):
                     f"  - 人数超过 {_ABSENCE_LIMIT}：{row['match_id']} {_label(side)}，原数 {raw}"
                 )
     lines.extend(["", *_hand_lists(lists), *_awarded(doc["awarded_results"])])
+    lines.extend(_added(doc["added_inputs"]))
     return "\n".join(lines) + "\n"
diff --git a/src/zucai/predict/goal_pricing/history.py b/src/zucai/predict/goal_pricing/history.py
index eac8d10..ba91e93 100644
--- a/src/zucai/predict/goal_pricing/history.py
+++ b/src/zucai/predict/goal_pricing/history.py
@@ -259,7 +259,7 @@ def _full_stat_value(row):
 
 
 def _event_value(row):
-    return row.event_type, row.detail or "", row.elapsed, row.extra
+    return row.event_type, row.detail or "", row.elapsed, row.extra, row.player_id, row.assist_id
 
 
 def _coach_value(row):
@@ -394,7 +394,7 @@ def _events_by_side(rows):
         for item, _ in rows:
             if item.side != side:
                 continue
-            kind, detail, elapsed, extra = item.value
+            kind, detail, elapsed, extra = item.value[:4]
             if kind == "Card" and elapsed is not None and elapsed < 0:
                 continue  # Outside play, including pages containing only these cards.
             has_play = True
@@ -614,7 +614,14 @@ class HistoryCorpus:
             session,
             fixtures,
             MatchEvent,
-            (MatchEvent.event_type, MatchEvent.detail, MatchEvent.elapsed, MatchEvent.extra),
+            (
+                MatchEvent.event_type,
+                MatchEvent.detail,
+                MatchEvent.elapsed,
+                MatchEvent.extra,
+                MatchEvent.player_id,
+                MatchEvent.assist_id,
+            ),
             _event_value,
             MatchEvent.endpoint == "events",
         )
@@ -760,6 +767,22 @@ class HistoryCorpus:
     def _event_pages(self):
         return self._event_page_loader()
 
+    def event_page(self, members, cutoff):
+        """The whole page the team statistics read, with the players' numbers."""
+        events = _select_provider(_latest(self._events, members, cutoff, CONSERVATIVE))
+        if events:
+            pages = self._event_pages.get(events[0][0].fixture_id, ())
+            events, _ = _whole_event_page(events, pages, cutoff)
+        return tuple(item for item, _ in events)
+
+    def event_clocks(self, members):
+        """Every moment from which event_page can answer differently for these matches."""
+        items = [item for member in members for item in self._events.get(member, ())]
+        clocks = {item.conservative for item in items if item.conservative is not None}
+        for fixture_id in {item.fixture_id for item in items}:
+            clocks.update(stamp for stamp, _ in self._event_pages.get(fixture_id, ()))
+        return clocks
+
     def _full_team_stats(self, members, cutoff, policy, numeric):
         latest = _latest(self._full_statistics, members, cutoff, policy)
         nonempty = {}
diff --git a/src/zucai/predict/goal_pricing/t150_absences.py b/src/zucai/predict/goal_pricing/t150_absences.py
index 87ea510..7a87edd 100644
--- a/src/zucai/predict/goal_pricing/t150_absences.py
+++ b/src/zucai/predict/goal_pricing/t150_absences.py
@@ -3,7 +3,6 @@
 import hashlib
 import json
 from collections import Counter
-from dataclasses import asdict
 
 import pandas as pd
 from sqlalchemy import select
@@ -13,7 +12,7 @@ from zucai.models import Match, Team
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing.national_targets import route_national_target
 from zucai.predict.goal_pricing.replay import _read_session
-from zucai.predict.goal_pricing.t164_selection import HOLDOUT_START
+from zucai.predict.goal_pricing.t164_selection import HOLDOUT_START, trial_values
 from zucai.predict.goal_pricing.version_parameters import OWNER_PERSONNEL_MODE
 from zucai.stats_cursor import CURSOR_FILE, cursor_files, is_cursor_file, load_cursor
 from zucai.stats_match_identity import verified_match_groups
@@ -91,7 +90,7 @@ def example(context, trial, frozen):
         **_fit(context, trial),
         match_id=EXAMPLE,
         sides=sides,
-        configuration=asdict(trial),
+        configuration=trial_values(trial),
         matches=len(context.history),
     )
 
@@ -99,7 +98,8 @@ def example(context, trial, frozen):
 def check_strength(latest, sample):
     weights = latest["personnel"].get("league", {})
     mode = "expected" if "expected_own_attack" in weights else "weighted"
-    if not any(weights.get(f"{mode}_{key}", 0) > 0 for key in ("own_attack", "other_defense")):
+    names = f"{mode}_own_attack", f"{mode}_other_defense", "own_today_attack", "other_today_defense"
+    if not any(weights.get(name, 0) > 0 for name in names):
         raise ValueError("最后月初联赛组伤停力度均为零或缺失，停止回放，交所有者决定")
     if all(side["with_absences"] == side["without_absences"] for side in sample["sides"].values()):
         raise ValueError("拜仁例子两队预期进球均未变化，停止回放，交所有者决定")
diff --git a/src/zucai/predict/goal_pricing/t150_report.py b/src/zucai/predict/goal_pricing/t150_report.py
index 589cb3c..ddc5950 100644
--- a/src/zucai/predict/goal_pricing/t150_report.py
+++ b/src/zucai/predict/goal_pricing/t150_report.py
@@ -194,21 +194,23 @@ def render_absences(result, commit):
             )
     latest = result["monthly"][-1]["personnel"]["league"]
     yield ""
-    for key, meaning in (
+    for key, today, meaning in (
         (
             f"{mode}_own_attack",
+            "own_today_attack",
             "本队首发进攻变化不直接影响本队进球"
             if expected
             else "本队缺阵的进攻分不会直接扣减本队进球",
         ),
         (
             f"{mode}_other_defense",
+            "other_today_defense",
             "对手首发防守变化不直接影响本队进球"
             if expected
             else "对手缺阵的防守分不会直接增加本队进球",
         ),
     ):
-        if latest[key] == 0:
+        if latest[key] == 0 and not latest.get(today, 0):
             yield f"最后一个月初联赛组 {key} 为 0，{meaning}。"
     yield ""
     yield "### 伤停带上减不带"
diff --git a/src/zucai/predict/goal_pricing/t164_context.py b/src/zucai/predict/goal_pricing/t164_context.py
index fac0c51..3646fe2 100644
--- a/src/zucai/predict/goal_pricing/t164_context.py
+++ b/src/zucai/predict/goal_pricing/t164_context.py
@@ -256,12 +256,30 @@ class PersonnelAdapter:
             self.cache["active_player_fit"] = fitted
         return fitted
 
+    def _pitch(self):
+        from zucai.predict.goal_pricing.t263_on_pitch import PitchHistory
+
+        # Pages and month-start scores belong to the archive, not to a fold or a trial.
+        if "pitch" not in self.cache:
+            self.cache["pitch"] = PitchHistory(self.corpus, self.players)
+        return self.cache["pitch"]
+
     def lineups(
-        self, history, expected_cutoff, regularization, half_life_days, shrinkage, captured
+        self,
+        history,
+        expected_cutoff,
+        regularization,
+        half_life_days,
+        shrinkage,
+        captured,
+        extras=(),
     ):
         from zucai.predict.goal_pricing.t164_expected_lineup import ExpectedLineups
 
+        roster = "roster" in extras
         key = ("expected", captured, half_life_days)
+        if extras:
+            key += (roster,)
         if key not in self._lineups:
             cache = self.cache.setdefault(key, {})
             positions = self.cache.setdefault(("positions", half_life_days), {})
@@ -291,6 +309,12 @@ class PersonnelAdapter:
                     positions[month] = squads.player_positions
                 return positions[month]
 
+            def scores_at(month):
+                return adapter._pitch().scores(month, adapter._snapshot(month)[0])
+
+            added = {}
+            if extras:
+                added = dict(roster=roster, pitch=self._pitch(), scores_at=scores_at)
             self._lineups[key] = ExpectedLineups(
                 self.players,
                 history,
@@ -299,6 +323,7 @@ class PersonnelAdapter:
                 cache,
                 positions,
                 captured_only=captured,
+                **added,
             )
         self.expected = self._lineups[key]
         return self.expected
@@ -312,6 +337,7 @@ class PersonnelAdapter:
         regularization,
         half_life_days,
         expected_cutoff=None,
+        extras=(),
         **kwargs,
     ):
         if expected_cutoff is not None:
@@ -322,6 +348,7 @@ class PersonnelAdapter:
                 half_life_days,
                 kwargs.get("shrinkage_minutes", 450),
                 kwargs.get("captured_training_only", False),
+                extras,
             )
             kwargs["expected"] = self.expected
             kwargs["lineup_cache"] = self.cache["expected", "squads"]
diff --git a/src/zucai/predict/goal_pricing/t164_daily.py b/src/zucai/predict/goal_pricing/t164_daily.py
index 0fb8c3f..f502d06 100644
--- a/src/zucai/predict/goal_pricing/t164_daily.py
+++ b/src/zucai/predict/goal_pricing/t164_daily.py
@@ -366,10 +366,12 @@ def validate_attachment(document, batch, run_id):
     ):
         from zucai.predict.goal_pricing.t164_expected_lineup import validate_models
 
+        trial = document["version_parameters"]["selected_configuration"]
         validate_models(
             legacy.pop("expected_lineup_models", None),
             document["predictions"],
             utc(document["as_of_utc"]),
+            roster="roster" in trial.get("extras", ()),
         )
     legacy.update(schema_version=2, model_version=daily.MODEL_VERSION)
     variant = document.get("absence_variant")
diff --git a/src/zucai/predict/goal_pricing/t164_expected_lineup.py b/src/zucai/predict/goal_pricing/t164_expected_lineup.py
index f137b35..a462204 100644
--- a/src/zucai/predict/goal_pricing/t164_expected_lineup.py
+++ b/src/zucai/predict/goal_pricing/t164_expected_lineup.py
@@ -15,6 +15,7 @@ from scipy.special import expit
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing.absence_history import SIDES
 from zucai.predict.goal_pricing.same_level_form import competition_kind
+from zucai.predict.goal_pricing.t263_on_pitch import shape_evidence, video_evidence
 
 START = utc("2023-01-01T00:00:00Z")
 FEATURES = (
@@ -38,6 +39,15 @@ FEATURES = (
     "line_F",
     "line_n",
 )
+# Only a trial with the "roster" input has these. Every other fit keeps the columns above.
+ROSTER_FEATURES = (
+    "bench_last",
+    "out_last",
+    "out_two",
+    "out_three",
+    "s_when_named",
+    "sent_off",
+)
 GROUPS = ("league", "uefa", "cup", "national_other")
 WEIGHTS = tuple(0.7**k for k in range(10))
 # Bit k means the game at distance k. Sum in exactly the original (newest
@@ -48,6 +58,10 @@ _WEIGHT_SUM = tuple(
 )
 
 
+def feature_names(roster):
+    return (*FEATURES, *ROSTER_FEATURES) if roster else FEATURES
+
+
 def model_group(league):
     kind = competition_kind(league)
     return kind if kind in GROUPS else "national_other"
@@ -62,6 +76,9 @@ class Game:
     minutes: dict
     missing: set
     names: dict | None = None
+    bench: tuple = ()
+    page: object = None
+    side: int = 0
 
     @property
     def starter_positions(self):
@@ -147,10 +164,51 @@ def candidates(games, kickoff, league, missing, positions):
     return result
 
 
+def _roster_columns(player, games, sent_off):
+    """Where a player was when he did not start. A page without a bench says nothing."""
+    played = bench = out = 0
+    for k, game in enumerate(games):
+        if player in game.starters:
+            played |= 1 << k
+        elif game.bench:
+            if player in game.bench:
+                bench |= 1 << k
+            else:
+                out |= 1 << k
+    named = _WEIGHT_SUM[played | bench]
+    return [
+        bool(bench & 1),
+        bool(out & 1),
+        out & 3 == 3,
+        out & 7 == 7,
+        _WEIGHT_SUM[played] / named if named else 0,
+        player in sent_off,
+    ]
+
+
+def _sent_off(games, league):
+    """A dismissal keeps a player out of the next match of the same competition only."""
+    for game in games:
+        if game.league == league:
+            return game.page.sent_off[game.side] if game.page is not None else ()
+    return ()
+
+
+def _pool(games, kickoff, league, missing, positions, roster):
+    pool = candidates(games, kickoff, league, missing, positions)
+    if not roster:
+        return pool
+    sent_off = _sent_off(games, league)
+    return {
+        player: (line, [*values, *_roster_columns(player, games, sent_off)])
+        for player, (line, values) in pool.items()
+    }
+
+
 def fit_logit(x, y):
     """Newton steps for summed binary cross entropy + ||slopes||² / 2."""
-    beta = np.zeros(len(FEATURES) + 1)
     design = np.column_stack((np.ones(len(y)), x))
+    beta = np.zeros(design.shape[1])
     penalty = np.eye(len(beta))
     penalty[0, 0] = 0
     for _ in range(100):
@@ -187,7 +245,16 @@ def formation(lines):
 
 
 def predict_lineup(
-    games, kickoff, league, missing, positions, beta, *, details=True, save_design=None
+    games,
+    kickoff,
+    league,
+    missing,
+    positions,
+    beta,
+    *,
+    details=True,
+    save_design=None,
+    roster=False,
 ):
     """Only the first selection goes into strength. The second is for display and scoring."""
     if not clear(games):
@@ -196,7 +263,7 @@ def predict_lineup(
         return dict(reason="学把握的样本不够")
 
     def rank(excluded):
-        pool = candidates(games, kickoff, league, excluded, positions)
+        pool = _pool(games, kickoff, league, excluded, positions, roster)
         if not pool:
             return []
         features = np.asarray([values for _, values in pool.values()], dtype=float)
@@ -261,14 +328,32 @@ class ExpectedLineups:
     features always look back from the sample's kickoff, never the label clock.
     """
 
+    roster = False
+    # Whole event pages and month-start scores, read only for the added inputs.
+    pitch = scores_at = None
+
     def __init__(
-        self, players, rows, cutoff, positions, cache, position_cache, *, captured_only=False
+        self,
+        players,
+        rows,
+        cutoff,
+        positions,
+        cache,
+        position_cache,
+        *,
+        captured_only=False,
+        roster=False,
+        pitch=None,
+        scores_at=None,
     ):
         self.players = players
         self.cutoff = cutoff
         self.positions = positions
         self.position_cache = position_cache
         self.captured_only = captured_only
+        if pitch is not None:
+            self.roster, self.pitch, self.scores_at = roster, pitch, scores_at
+            self.pitch_receipts = {}
         # A new read of the archive gets a new token, even for the same path.
         # Only roll forward. Leave old readers their own tables on a reset.
         scope = players.cache_token, captured_only
@@ -387,6 +472,8 @@ class ExpectedLineups:
             stamp = (row.get(f"{side}_absence") or {}).get("available_utc")
             if stamp is not None and not pd.isna(stamp):
                 stamps.add(utc(stamp))
+        if self.pitch is not None:
+            stamps.update(self.pitch.clocks(self.players._members(row, self.cutoff)))
         return sorted(t for t in stamps if first <= t < self.cutoff)
 
     def _read(self, ref, at):
@@ -397,6 +484,7 @@ class ExpectedLineups:
             missing, _ = self.players._absences.training_players(
                 dict(row, member_ids=members), at, captured_only=self.captured_only
             )
+            page = self.pitch.page(members, at) if self.pitch is not None else None
             games = {}
             for side, absent in zip(SIDES, missing, strict=True):
                 lineup = self.players._lineup(members, side, at)
@@ -414,6 +502,9 @@ class ExpectedLineups:
                     lines,
                     {p.player: p.minutes for p in apps},
                     set(absent or ()),
+                    bench=lineup.bench if lineup else (),
+                    page=page,
+                    side=SIDES.index(side),
                 )
             self.games[key] = games
         return self.games[key]
@@ -457,7 +548,8 @@ class ExpectedLineups:
         games = self.recent(team, kickoff)
         if not clear(games):
             return None
-        pool = candidates(games, kickoff, row["league"], missing, self.positions(month_of(kickoff)))
+        lines = self.positions(month_of(kickoff))
+        pool = _pool(games, kickoff, row["league"], missing, lines, self.roster)
         if not pool:
             return None
         return tuple(pool), np.asarray([values for _, values in pool.values()], dtype=float)
@@ -524,8 +616,8 @@ class ExpectedLineups:
         return self.models[until]
 
     def receipts(self):
-        return dict(
-            fields=["intercept", *FEATURES],
+        receipt = dict(
+            fields=["intercept", *feature_names(self.roster)],
             months={
                 month.isoformat(): dict(
                     cutoff_utc=min(month, self.cutoff).isoformat(), groups=self.models_at(month)
@@ -533,6 +625,9 @@ class ExpectedLineups:
                 for month in sorted(self.used)
             },
         )
+        if self.pitch is not None:
+            receipt["on_pitch"] = dict(sorted(self.pitch_receipts.items()))
+        return receipt
 
     def predict(self, target, team, at, missing, positions, *, details=True):
         games = self.recent(team, min(at, target["kickoff_utc"]), names=details)
@@ -569,6 +664,7 @@ class ExpectedLineups:
             beta,
             details=details,
             save_design=save_design if not details and at == kickoff else None,
+            roster=self.roster,
         )
         result.update(month=month.isoformat(), group=group)
         return result
@@ -608,7 +704,7 @@ class ExpectedLineups:
                 ]
                 if missing is not None:
                     attack, defense = expected["strength_delta"]
-        return dict(
+        slot = dict(
             expected_lineup=expected,
             lineup_official=lineup is not None,
             lineup_attack_delta=attack,
@@ -622,13 +718,32 @@ class ExpectedLineups:
             absence_players_n=len(missing) if missing is not None else None,
             absence_evidence=absence,
         )
+        if self.pitch is not None:
+            if recent is None:
+                recent = self.recent(team, min(at, target["kickoff_utc"]))
+            scores, usual = self.scores_at(squads.cutoff), squads.teams.get(team, ())
+            slot["extras"] = dict(
+                **scores.evidence(team, xi, recent, usual),
+                **shape_evidence(recent),
+                **video_evidence(recent, scores.video_leagues),
+            )
+            if details:
+                self.pitch_receipts[squads.cutoff.isoformat()] = scores.receipt
+                # The eleven without the roster. Predictions that leave absences out read it.
+                nominal = expected.get("without_missing", xi) if xi else xi
+                plain = scores.evidence(team, nominal, recent, usual)
+                slot["extras"].update(
+                    nominal_attack=plain["today_attack"], nominal_defense=plain["today_defense"]
+                )
+        return slot
 
 
-def validate_models(receipt, rows, cutoff):
+def validate_models(receipt, rows, cutoff, *, roster=False):
     predicted = [row for row in rows if row.get("status") == "predicted"]
     if not predicted and receipt is None:
         return
-    if not isinstance(receipt, dict) or receipt.get("fields") != ["intercept", *FEATURES]:
+    fields = ["intercept", *feature_names(roster)]
+    if not isinstance(receipt, dict) or receipt.get("fields") != fields:
         raise ValueError("猜首发把握模型字段缺失")
     months = receipt["months"]
     for month, entry in months.items():
@@ -640,10 +755,12 @@ def validate_models(receipt, rows, cutoff):
             if (
                 not 0 <= group["positive"] <= group["rows"]
                 or (group["positive"] >= 2000) != (beta is not None)
-                or (beta is not None and (len(beta) != 20 or not np.isfinite(beta).all()))
+                or (beta is not None and (len(beta) != len(fields) or not np.isfinite(beta).all()))
                 or (group["last_kickoff_utc"] and utc(group["last_kickoff_utc"]) >= at)
             ):
                 raise ValueError("猜首发把握模型样本或系数无效")
+    if any(utc(month) > cutoff for month in receipt.get("on_pitch", ())):
+        raise ValueError("在场攻防分的月份晚于截点")
     for row in predicted:
         for side in SIDES:
             info = row["t164_inputs"]["personnel"][side]["expected_lineup"]
diff --git a/src/zucai/predict/goal_pricing/t164_model.py b/src/zucai/predict/goal_pricing/t164_model.py
index c9fb1fa..2845969 100644
--- a/src/zucai/predict/goal_pricing/t164_model.py
+++ b/src/zucai/predict/goal_pricing/t164_model.py
@@ -1,5 +1,6 @@
 """Full, point-in-time goal-pricing candidates shared by replay and daily inference."""
 
+from array import array
 from collections import OrderedDict
 from dataclasses import dataclass, replace
 
@@ -19,6 +20,7 @@ from zucai.predict.goal_pricing.t157_model import (
 from zucai.predict.goal_pricing.t157_model import (
     CandidateFold as FormCandidateFold,
 )
+from zucai.predict.goal_pricing.version_parameters import EXTRAS
 
 VARIANTS = ("t164-a", "t164-b")
 FORM_MODES = ("goals", "earned", "both")
@@ -55,6 +57,33 @@ _FULL_KNOWN = ("absence_own_known", "absence_other_known")
 _FULL_UNSEEN = ("absence_own_unseen", "absence_other_unseen")
 _FULL_WEIGHTED_KNOWN = ("weighted_own_known", "weighted_other_known")
 _FULL_LINEUP_KNOWN = ("lineup_own_known", "lineup_other_known")
+# "roster" only helps to guess the eleven and has no column of its own.
+_EXTRA_VALUES = (
+    "recent_attack",
+    "recent_defense",
+    "today_attack",
+    "today_defense",
+    "defenders",
+    "forwards",
+    "cancelled_for",
+    "cancelled_against",
+)
+# Each entry reads one side's value: whose, which, and the sign that should raise own goals.
+_EXTRA_COLUMNS = {
+    "on_pitch": (
+        ("own", "recent_attack", 1),
+        ("other", "recent_defense", -1),
+        ("own", "today_attack", 1),
+        ("other", "today_defense", -1),
+    ),
+    "shape": (
+        ("own", "defenders", 0),
+        ("own", "forwards", 0),
+        ("other", "defenders", 0),
+        ("other", "forwards", 0),
+    ),
+    "video": (("own", "cancelled_for", 0), ("other", "cancelled_against", 0)),
+}
 
 
 @dataclass(frozen=True, slots=True)
@@ -70,8 +99,11 @@ class Trial:
     player_half_life_days: int = 180
     # Pre-T150 frozen configurations have no switch and retain their original design.
     use_absence_counts: bool = True
+    # Configurations frozen before T263 have none of these.
+    extras: tuple = ()
 
     def __post_init__(self):
+        object.__setattr__(self, "extras", tuple(self.extras))
         if (
             self.variant not in VARIANTS
             or type(self.shrinkage) is not int
@@ -90,6 +122,8 @@ class Trial:
             or self.player_shrinkage_matches not in PLAYER_SHRINKAGE_MATCHES
             or type(self.player_half_life_days) is not int
             or self.player_half_life_days not in PLAYER_HALF_LIFE_DAYS
+            or self.extras != tuple(item for item in EXTRAS if item in self.extras)
+            or (self.extras and self.personnel_mode != "expected")
         ):
             raise ValueError("T164 候选配置无效")
 
@@ -174,10 +208,19 @@ def _personnel_columns(mode, counts, evidence, *, use_absences):
     return output
 
 
+def _extra_columns(trial):
+    return tuple(column for item in trial.extras for column in _EXTRA_COLUMNS.get(item, ()))
+
+
 def _full_personnel_fields(trial):
+    """Flags and free values first, then the signals that may only push one way."""
     mode = trial.personnel_mode
     if mode == "expected":
-        return _FULL_KNOWN + _FULL_LINEUP_KNOWN, _PERSONNEL_FIELDS[mode]
+        columns = [(f"{who}_{name}", sign) for who, name, sign in _extra_columns(trial)]
+        free = tuple(f"{name}_known" for name, _ in columns)
+        free += tuple(name for name, sign in columns if not sign)
+        signed = tuple(name for name, sign in columns if sign)
+        return _FULL_KNOWN + _FULL_LINEUP_KNOWN + free, _PERSONNEL_FIELDS[mode] + signed
     unknown = _FULL_KNOWN
     if mode != "count":
         unknown += _FULL_UNSEEN + _FULL_WEIGHTED_KNOWN
@@ -214,6 +257,31 @@ def _full_absence_counts(row, at, *, training):
     return _absence_values(clean)
 
 
+def _extra_values(slot, absences=True):
+    values = slot.get("extras")
+    if isinstance(values, dict):
+        names = _EXTRA_VALUES
+        if not absences:
+            names = (name.replace("today", "nominal") for name in names)
+        return [np.nan if values[name] is None else values[name] for name in names]
+    return [np.nan] * len(_EXTRA_VALUES) if values is None else values
+
+
+def _full_extra_columns(columns, own, other, *, guessed, absences):
+    """This match's eleven needs a guess; the last ten elevens and matches do not."""
+    sides = {
+        who: dict(zip(_EXTRA_VALUES, _extra_values(slot, absences), strict=True))
+        for who, slot in (("own", own), ("other", other))
+    }
+    flags, free, signed = [], [], []
+    for who, name, sign in columns:
+        value = sides[who][name]
+        known = bool(np.isfinite(value)) and (guessed or not name.startswith("today"))
+        flags.append(float(known))
+        (signed if sign else free).append((sign or 1) * float(value) if known else 0.0)
+    return [*flags, *free], signed
+
+
 def _full_personnel_columns(trial, counts, evidence, *, use_absences, disabled):
     mode = trial.personnel_mode
     absent = trial.use_absence_counts and use_absences and "absence_count" not in disabled
@@ -230,8 +298,23 @@ def _full_personnel_columns(trial, counts, evidence, *, use_absences, disabled):
                 float(weighted and lineup and np.isfinite(count) and value is not None)
                 for count, value in zip(counts[i], values, strict=True)
             ]
+            # Without a roster both predictions read the same guess, so they stay identical.
+            free, signed = _full_extra_columns(
+                _extra_columns(trial),
+                own,
+                other,
+                guessed=lineup and "weighted_absence" not in disabled,
+                absences=use_absences,
+            )
             rows.append(
-                [*used, *used, values[0] if used[0] else 0.0, -values[1] if used[1] else 0.0]
+                [
+                    *used,
+                    *used,
+                    *free,
+                    values[0] if used[0] else 0.0,
+                    -values[1] if used[1] else 0.0,
+                    *signed,
+                ]
             )
         return rows
     signals = _personnel_columns(mode, counts, evidence, use_absences=weighted)
@@ -408,6 +491,8 @@ class CandidateFold(FormCandidateFold):
             roster.update(
                 expected_cutoff=self.cutoff, captured_training_only=self.captured_training_only
             )
+            if trial.extras:
+                roster["extras"] = trial.extras
         return self.personnel.features(
             row,
             at,
@@ -469,8 +554,11 @@ class CandidateFold(FormCandidateFold):
                     trial.player_half_life_days,
                     90 * trial.player_shrinkage_matches,
                     self.captured_training_only,
+                    trial.extras,
                 )
                 key += (reader.history_key(at),)
+                if trial.extras:
+                    key += ("extras", "roster" in trial.extras)
             if key in cache:
                 cache.move_to_end(key)
                 self.personnel_cache_hits += 1
@@ -490,6 +578,8 @@ class CandidateFold(FormCandidateFold):
                 "absence_players_n": slot.get("absence_players_n"),
                 "absence_evidence": {"source": (slot.get("absence_evidence") or {}).get("source")},
             }
+            if trial.extras:
+                compact[side]["extras"] = array("d", _extra_values(slot))
         month = None
         if expected and any(not x["lineup_official"] for x in evidence.values()):
             month = at.normalize().replace(day=1)
@@ -499,7 +589,12 @@ class CandidateFold(FormCandidateFold):
         return compact
 
     def _training_personnel(self, trial):
-        key = (trial.personnel_mode, trial.player_parameters, trial.use_absence_counts)
+        key = (
+            trial.personnel_mode,
+            trial.player_parameters,
+            trial.use_absence_counts,
+            trial.extras,
+        )
         if key not in self._personnel_arrays:
             values = []
             roster_counts = dict(captured=0, backfilled=0)
@@ -548,7 +643,12 @@ class CandidateFold(FormCandidateFold):
     def training_player_absence_counts(self, trial):
         """Return the counted roster sources for this fitted personnel configuration."""
         return self._training_player_absence_counts.get(
-            (trial.personnel_mode, trial.player_parameters, trial.use_absence_counts)
+            (
+                trial.personnel_mode,
+                trial.player_parameters,
+                trial.use_absence_counts,
+                trial.extras,
+            )
         )
 
     def fit(self, trial):
@@ -639,6 +739,8 @@ class CandidateFold(FormCandidateFold):
             3 if all_evidence else trial.motivation,
             all_evidence or trial.personnel_mode != "count",
             trial.personnel_mode == "expected",
+            bool(trial.extras),
+            "roster" in trial.extras,
         )
         if key not in self._target_inputs:
             rows = []
diff --git a/src/zucai/predict/goal_pricing/t164_players.py b/src/zucai/predict/goal_pricing/t164_players.py
index 42f58c8..ca1a1e7 100644
--- a/src/zucai/predict/goal_pricing/t164_players.py
+++ b/src/zucai/predict/goal_pricing/t164_players.py
@@ -427,6 +427,7 @@ class _LineupCapture:
     sha256: str
     location: str
     starters: tuple
+    bench: tuple = ()
 
 
 def _read_lineup_captures(path, records, fixtures):
@@ -459,6 +460,8 @@ def _read_lineup_captures(path, records, fixtures):
             ids = [key.removeprefix(prefix) for key in keys if key.startswith(prefix)]
             if any(not player.isascii() or not player.isdecimal() for player in ids):
                 continue
+            prefix = f"{side}:bench:"
+            bench = [key.removeprefix(prefix) for key in keys if key.startswith(prefix)]
             fixture, sha256 = row["provider_fixture_id"], row["raw_sha256"]
             starts = kickoffs[fixture]
             kickoff = next(iter(starts)) if len(starts) == 1 else None
@@ -485,6 +488,7 @@ def _read_lineup_captures(path, records, fixtures):
                     sha256,
                     row["raw_location"],
                     tuple(sorted(int(player) for player in ids)),
+                    tuple(sorted(int(player) for player in bench if player.isdecimal())),
                 )
             )
     return captures
@@ -504,6 +508,7 @@ class _Lineup:
     players: tuple
     evidence: dict
     positions: tuple = ()
+    bench: tuple = ()
 
 
 def _lineup_positions(rows, players, captured):
@@ -574,6 +579,7 @@ def _archived_lineup(rows, captures, cutoff, *, pregame, with_positions=False):
         capture.starters,
         _lineup_evidence(capture.starters, newest, capture.sha256, capture.location),
         _lineup_positions(rows, capture.starters, newest) if with_positions else (),
+        capture.bench,
     )
 
 
diff --git a/src/zucai/predict/goal_pricing/t164_replay.py b/src/zucai/predict/goal_pricing/t164_replay.py
index 54e08a2..0d6f887 100644
--- a/src/zucai/predict/goal_pricing/t164_replay.py
+++ b/src/zucai/predict/goal_pricing/t164_replay.py
@@ -74,6 +74,7 @@ from zucai.predict.goal_pricing.t164_report import (
 )
 from zucai.predict.goal_pricing.t164_selection import (
     AXES,
+    EXTRA_AXES,
     FRESH_START,
     FULL_BASE_COORDINATES,
     HOLDOUT_START,
@@ -81,6 +82,7 @@ from zucai.predict.goal_pricing.t164_selection import (
     assert_window,
     choose_candidate,
     selection_edges,
+    trial_values,
     tune_trials,
 )
 from zucai.predict.goal_pricing.t182_selection_audit import (
@@ -405,7 +407,7 @@ def freeze_then_replay(
     )
     # Earlier replay profiles have no position evidence. Preserve their frozen design.
     axes = (
-        AXES
+        (*AXES, *EXTRA_AXES)
         if full
         else tuple(
             (key, ("weighted",) if key == "personnel_mode" else choices) for key, choices in AXES
@@ -431,7 +433,7 @@ def freeze_then_replay(
         base_trials=base_trials,
         parameters=asdict(parameters),
         candidate_rounds=rounds,
-        candidates={name: asdict(trial) for name, trial in selected.items()},
+        candidates={name: trial_values(trial) for name, trial in selected.items()},
         candidate_losses={name: losses[trial] for name, trial in selected.items()},
         primary=primary,
     )
diff --git a/src/zucai/predict/goal_pricing/t164_selection.py b/src/zucai/predict/goal_pricing/t164_selection.py
index b29609d..bcec68d 100644
--- a/src/zucai/predict/goal_pricing/t164_selection.py
+++ b/src/zucai/predict/goal_pricing/t164_selection.py
@@ -8,7 +8,7 @@ from zucai.predict.base import utc
 from zucai.predict.goal_pricing.replay import HOLDOUT_START as _HOLDOUT_START
 from zucai.predict.goal_pricing.replay import SELECTION_START as _SELECTION_START
 from zucai.predict.goal_pricing.selection import COORDINATES, TOLERANCE
-from zucai.predict.goal_pricing.version_parameters import OWNER_PERSONNEL_MODE
+from zucai.predict.goal_pricing.version_parameters import EXTRAS, OWNER_PERSONNEL_MODE
 
 SELECTION_START = datetime.fromisoformat(_SELECTION_START).astimezone(UTC)
 HOLDOUT_START = datetime.fromisoformat(_HOLDOUT_START).astimezone(UTC)
@@ -31,6 +31,9 @@ AXES = (
     ("player_shrinkage_matches", (5, 10, 3)),
     ("player_half_life_days", (180, 90, 365)),
 )
+# The owner asked for these inputs, so every trial starts with all of them. Each is then
+# taken out alone, and at last all together. An input stays unless that is clearly better.
+EXTRA_AXES = (*(("extras", (item,)) for item in EXTRAS), ("extras", EXTRAS))
 
 
 def assert_window(rows, start, end):
@@ -59,18 +62,30 @@ def canonical_sections(rows, end):
     return windows
 
 
+def trial_values(trial):
+    """What files say about a trial. Those frozen before T263 never mention extras."""
+    values = asdict(trial)
+    if extras := values.pop("extras", ()):
+        values["extras"] = list(extras)
+    return values
+
+
+def _options(trial, coordinate, options):
+    if coordinate != "extras":
+        return tuple(replace(trial, **{coordinate: value}) for value in options)
+    kept = tuple(item for item in trial.extras if item not in options)
+    return tuple(dict.fromkeys((trial, replace(trial, extras=kept))))
+
+
 def tune_trials(trial_type, score_candidates, *, axes=AXES):
     """Return both frozen configurations, exact scores, and the rounds examined."""
     losses, rounds = {}, []
-    starts = {field: options[0] for field, options in axes}
+    starts = {field: EXTRAS if field == "extras" else options[0] for field, options in axes}
     current = {
         name: trial_type(variant=name, use_absence_counts=False, **starts) for name in VARIANTS
     }
     for coordinate, options in axes:
-        groups = {
-            name: tuple(replace(trial, **{coordinate: value}) for value in options)
-            for name, trial in current.items()
-        }
+        groups = {name: _options(trial, coordinate, options) for name, trial in current.items()}
         unseen = tuple(
             candidate for group in groups.values() for candidate in group if candidate not in losses
         )
@@ -87,7 +102,7 @@ def tune_trials(trial_type, score_candidates, *, axes=AXES):
                     candidate=name,
                     coordinate=coordinate,
                     trials=[
-                        dict(config=asdict(t), log_loss=losses[t], selected=t == winner)
+                        dict(config=trial_values(t), log_loss=losses[t], selected=t == winner)
                         for t in group
                     ],
                 )
diff --git a/src/zucai/predict/goal_pricing/t182_selection_audit.py b/src/zucai/predict/goal_pricing/t182_selection_audit.py
index e5cf2ec..c35079c 100644
--- a/src/zucai/predict/goal_pricing/t182_selection_audit.py
+++ b/src/zucai/predict/goal_pricing/t182_selection_audit.py
@@ -28,6 +28,16 @@ _MISSING_EVIDENCE = {
     "coach_discount": "缺能确认换帅并定位折扣范围的教练历史",
     "season_discount": "缺截点前可用的旧赛季赛果",
     "half_life": "缺截点前可用的历史赛果",
+    "roster": "缺至少三场看得清的首发，没法猜",
+    "on_pitch": "缺至少三场看得清的首发，没法和近来比",
+    "shape": "缺至少五场十一个人位置都全的首发",
+    "video": "缺至少五场事件记录，或这个赛事没有录像裁判的记录",
+}
+_EXTRA_LABELS = {
+    "roster": "替补席和红牌停赛（只用来猜首发）",
+    "on_pitch": "在场时进几个丢几个",
+    "shape": "阵型变化",
+    "video": "被录像裁判取消的进球",
 }
 
 
@@ -123,6 +133,14 @@ def comparison_plan(parameters, trial, base_trials, *, neutral_empty):
             replace(chosen, parameters=replace(parameters, **{key: 1.0})),
             active != 1,
         )
+    if trial.personnel_mode == "expected":
+        for item, label in _EXTRA_LABELS.items():
+            pair = [
+                replace(trial, extras=tuple(e for e in _EXTRA_LABELS if e in kept))
+                for kept in ({*trial.extras, item}, {*trial.extras} - {item})
+            ]
+            use, without = (replace(chosen, trial=each) for each in pair)
+            result[item] = Comparison(label, use, without, item in trial.extras)
     scores = _last_round_scores(base_trials, "half_life_days")
     for days in FULL_BASE_COORDINATES[0][1]:
         reference = min((n for n in scores if n != days), key=scores.__getitem__)
@@ -163,7 +181,19 @@ def _availability(target, inputs, training, neutral_venues):
     weighted = any((slot or {}).get("absence_attack") is not None for slot in personnel.values())
     lineup = any((slot or {}).get("lineup_attack_delta") is not None for slot in personnel.values())
     backfilled_training = bool(teams & backfilled_absences)
+    extras = [(slot or {}).get("extras") or {} for slot in personnel.values()]
     return {
+        "roster": any(
+            ((slot or {}).get("expected_lineup") or {}).get("source") == "predicted"
+            for slot in personnel.values()
+        ),
+        "on_pitch": any(
+            values.get(name) is not None
+            for values in extras
+            for name in ("recent_attack", "today_attack")
+        ),
+        "shape": any(values.get("defenders") is not None for values in extras),
+        "video": any(values.get("cancelled_for") is not None for values in extras),
         "absence_count": any(slot["known"] for slot in inputs["absence"].values()),
         "weighted_absence": weighted
         or any(
diff --git a/src/zucai/predict/goal_pricing/t263_on_pitch.py b/src/zucai/predict/goal_pricing/t263_on_pitch.py
new file mode 100644
index 0000000..bd888e8
--- /dev/null
+++ b/src/zucai/predict/goal_pricing/t263_on_pitch.py
@@ -0,0 +1,335 @@
+"""What happened while each player was on the pitch, known strictly before every month start."""
+
+from bisect import bisect_left
+from collections import Counter
+from dataclasses import dataclass
+from itertools import groupby
+from math import fsum
+from operator import itemgetter
+
+import numpy as np
+from scipy.sparse import csr_matrix
+
+from zucai.predict.goal_pricing.absence_history import SIDES
+
+# Fixed on fixtures before August 2025. A replay only switches the input on or off.
+HALF_LIFE_DAYS = 730
+RIDGE = 1000.0
+USUAL_MATCHES = 8
+RECENT_MATCHES = 3
+TEAM_MATCHES = 5
+VIDEO_DAYS = 365
+_DAY = 86400
+_DISMISSALS = ("red card", "second yellow card", "yellow red card")
+NOBODY = 0  # Comes on for a dismissed player. A substitution without a number has None.
+
+
+@dataclass(frozen=True, slots=True)
+class EventPage:
+    """One whole page: goals, changes of the men on the pitch, and what the referee took back."""
+
+    goals: tuple = ()  # (minute, side)
+    changes: tuple = ()  # (minute, side, off, on), in page order
+    sent_off: tuple = (frozenset(), frozenset())
+    cancelled: tuple = (0, 0)
+    video: bool = False
+    timed: bool = True
+
+
+@dataclass(frozen=True, slots=True)
+class Stints:
+    minutes: np.ndarray
+    goals: np.ndarray  # one column per side
+    men: np.ndarray  # eleven places per side; an empty place is zero
+
+
+def read_page(items):
+    """Keep the first ninety minutes. Stoppage time belongs to minute 45 or 90."""
+    if not items:
+        return None
+    goals, changes = [], []
+    sent_off, cancelled = (set(), set()), [0, 0]
+    video, timed = False, True
+    for item in items:
+        kind, detail, elapsed, extra, player, other = item.value
+        side, detail = SIDES.index(item.side), detail.casefold()
+        dismissal = kind == "Card" and detail in _DISMISSALS
+        if kind == "Var":
+            video = True
+            cancelled[side] += detail.startswith(("goal cancelled", "goal disallowed"))
+        elif dismissal and player is not None:
+            sent_off[side].add(player)
+        if not (kind in ("Goal", "subst") or dismissal):
+            continue
+        if elapsed is None:
+            timed = False
+            continue
+        if not 0 <= elapsed <= 90:
+            continue
+        minute = max(elapsed, 1)
+        if kind != "Goal":
+            # event:9 comes before event:10.
+            order = minute, extra or 0, dismissal, len(item.key), item.key
+            changes.append((order, (minute, side, player, NOBODY if dismissal else other)))
+        elif detail != "missed penalty":
+            goals.append((minute, side))
+    return EventPage(
+        tuple(sorted(goals)),
+        tuple(change for _, change in sorted(changes, key=itemgetter(0))),
+        tuple(map(frozenset, sent_off)),
+        tuple(cancelled),
+        video,
+        timed,
+    )
+
+
+def cut_stints(page, starters, score):
+    """Cut the match wherever its men change. None unless names and goals both add up."""
+    if page is None or not page.timed or any(len(set(xi)) != 11 for xi in starters):
+        return None
+    if tuple(sum(side == i for _, side in page.goals) for i in (0, 1)) != tuple(score):
+        return None
+    on = [set(xi) for xi in starters]
+    rows, before = [], 0
+    moments = [(minute, tuple(group)) for minute, group in groupby(page.changes, itemgetter(0))]
+    for minute, changes in (*moments, (90, ())):
+        if minute > before:
+            scored = [
+                sum(before < when <= minute and side == i for when, side in page.goals)
+                for i in (0, 1)
+            ]
+            men = [player for xi in on for player in (*sorted(xi), *[0] * (11 - len(xi)))]
+            rows.append((minute - before, scored, men))
+        before = minute
+        for _, side, off, new in changes:
+            xi = on[side]
+            if new == NOBODY:  # A coach or a man on the bench changes nothing.
+                xi.discard(off)
+            elif None in (off, new):
+                return None
+            elif off in xi and new not in xi:
+                xi.remove(off)
+                xi.add(new)
+            elif new in xi and off not in xi:  # Printed the other way round.
+                xi.remove(new)
+                xi.add(off)
+            else:
+                return None
+    minutes, goals, men = zip(*rows, strict=True)
+    return Stints(
+        np.asarray(minutes, dtype=float), np.asarray(goals, dtype=float), np.asarray(men, np.int32)
+    )
+
+
+def _solve(multiply, diagonal, target):
+    """Conjugate gradients from zero, so a fit never depends on which month came before."""
+    x = np.zeros_like(target)
+    residual = target.copy()
+    step = residual / diagonal
+    direction, size = step.copy(), residual @ step
+    goal = 1e-20 * size
+    for _ in range(500):
+        if size <= goal:
+            return x
+        image = multiply(direction)
+        length = size / (direction @ image)
+        x += length * direction
+        residual -= length * image
+        step = residual / diagonal
+        previous, size = size, residual @ step
+        direction = step + size / previous * direction
+    raise ArithmeticError("在场攻防分未收敛")
+
+
+def fit_scores(month, games):
+    """Ridge attack and defence per player, given who else was there and who had more men."""
+    minutes = np.concatenate([game.minutes for _, game in games])
+    goals = np.concatenate([game.goals for _, game in games])
+    men = np.concatenate([game.men for _, game in games])
+    ages = [(month - kickoff).total_seconds() / _DAY for kickoff, _ in games]
+    ages = np.repeat(ages, [len(game.minutes) for _, game in games])
+    weights = minutes / 90 * 0.5 ** (ages / HALF_LIFE_DAYS)
+    rates = goals * (90 / minutes)[:, None]
+    present = men > 0
+    players, columns = np.unique(men[present], return_inverse=True)
+    places = np.zeros(men.shape, dtype=np.int32)
+    places[present] = columns
+    n = len(players)
+
+    def incidence(half):
+        there = present[:, half]
+        ends = np.concatenate(([0], np.cumsum(there.sum(axis=1))))
+        return csr_matrix((np.ones(ends[-1]), places[:, half][there], ends), shape=(len(men), n))
+
+    home, away = incidence(slice(11)), incidence(slice(11, 22))
+    home_t, away_t = home.T.tocsr(), away.T.tocsr()
+    extra_men = (present[:, :11].sum(axis=1) - present[:, 11:].sum(axis=1)).astype(float)
+    ridge = np.concatenate(([1.0] * 3, np.full(2 * n, RIDGE)))
+
+    def forward(x):
+        attack, defense = x[3 : 3 + n], x[3 + n :]
+        lead = x[2] * extra_men
+        return (
+            x[0] + x[1] + lead + home @ attack - away @ defense,
+            x[0] - lead + away @ attack - home @ defense,
+        )
+
+    def backward(left, right):
+        return np.concatenate(
+            (
+                [left.sum() + right.sum(), left.sum(), extra_men @ (left - right)],
+                home_t @ left + away_t @ right,
+                -(away_t @ left + home_t @ right),
+            )
+        )
+
+    def multiply(x):
+        left, right = forward(x)
+        return backward(weights * left, weights * right) + ridge * x
+
+    played = home_t @ weights + away_t @ weights
+    total = weights.sum()
+    diagonal = ridge + np.concatenate(
+        ([2 * total, total, 2 * weights @ extra_men**2], played, played)
+    )
+    x = _solve(multiply, diagonal, backward(weights * rates[:, 0], weights * rates[:, 1]))
+    receipt = dict(
+        matches=len(games),
+        stints=len(men),
+        players=n,
+        goals_per_side=float(x[0]),
+        home=float(x[1]),
+        extra_man=float(x[2]),
+    )
+    return PitchScores(month, players, x[3 : 3 + n], x[3 + n :], receipt)
+
+
+class PitchScores:
+    """Scores frozen at one month start. A player nobody has seen yet counts as average."""
+
+    def __init__(self, month, players=(), attack=(), defense=(), receipt=None):
+        self.month = month
+        self.receipt = receipt or dict(matches=0, stints=0, players=0)
+        self.video_leagues = frozenset()
+        self._scores = {
+            int(player): (float(a), float(d))
+            for player, a, d in zip(players, attack, defense, strict=True)
+        }
+        self._usual = {}
+
+    def total(self, xi):
+        scores = [self._scores[player] for player in xi if player in self._scores]
+        return tuple(fsum(score[axis] for score in scores) for axis in (0, 1))
+
+    def mean(self, elevens, weights=None):
+        totals = [self.total(xi) for xi in elevens]
+        weights = [1.0] * len(totals) if weights is None else weights
+        size = fsum(weights)
+        return tuple(
+            fsum(w * total[axis] for w, total in zip(weights, totals, strict=True)) / size
+            for axis in (0, 1)
+        )
+
+    def usual(self, team, games):
+        """Two-year half-life over every eleven known at the month start."""
+        if team not in self._usual:
+            games = [game for game in games if len(game.starters) == 11]
+            weights = [
+                0.5 ** ((self.month - game.kickoff).total_seconds() / _DAY / HALF_LIFE_DAYS)
+                for game in games
+            ]
+            self._usual[team] = (
+                self.mean([game.starters for game in games], weights)
+                if len(games) >= USUAL_MATCHES
+                else None,
+                len(games),
+            )
+        return self._usual[team]
+
+    def evidence(self, team, xi, recent, games):
+        """How the last ten elevens differ from the usual one, and this one from the last ten."""
+        usual, n = self.usual(team, games)
+        latest = self.mean([game.starters for game in recent]) if recent else None
+        known = len(recent) >= RECENT_MATCHES
+        first = tuple(a - b for a, b in zip(latest, usual, strict=True)) if known and usual else ()
+        today = self.total(xi) if known and len(xi) == 11 else None
+        second = tuple(a - b for a, b in zip(today, latest, strict=True)) if today else ()
+        return dict(
+            zip(
+                ("recent_attack", "recent_defense", "today_attack", "today_defense"),
+                (*(first or (None, None)), *(second or (None, None))),
+                strict=True,
+            ),
+            usual_matches=n,
+        )
+
+
+class PitchHistory:
+    """Pages and month-start scores shared by every fold that reads the same archive."""
+
+    def __init__(self, corpus, players):
+        self.corpus, self.players = corpus, players
+        self._clocks, self._pages, self._games, self.months = {}, {}, {}, {}
+
+    def clocks(self, members):
+        if members not in self._clocks:
+            self._clocks[members] = sorted(self.corpus.event_clocks(members))
+        return self._clocks[members]
+
+    def page(self, members, at):
+        key = members, bisect_left(self.clocks(members), at)
+        if key not in self._pages:
+            self._pages[key] = read_page(self.corpus.event_page(members, at))
+        return self._pages[key]
+
+    def game(self, row, members, page, at):
+        """The match cut into stints, or None when its names or goals do not add up."""
+        teams = self.players._match_data(members, row["kickoff_utc"], at).teams
+        starters = tuple(match.starters for _, _, match in teams)
+        score = row["home_goals"], row["away_goals"]
+        key = members, bisect_left(self.clocks(members), at), starters, score
+        if key not in self._games:
+            self._games[key] = cut_stints(page, starters, score)
+        return self._games[key]
+
+    def scores(self, month, rows):
+        if month not in self.months:
+            games, leagues = [], set()
+            for row in rows:
+                members = self.players._members(row, month)
+                page = self.page(members, month)
+                if page is None:
+                    continue
+                kickoff = row["kickoff_utc"]
+                if page.video and (month - kickoff).total_seconds() < VIDEO_DAYS * _DAY:
+                    leagues.add(row["league"])
+                if (game := self.game(row, members, page, month)) is not None:
+                    games.append((kickoff, game))
+            scores = fit_scores(month, games) if games else PitchScores(month)
+            scores.video_leagues = frozenset(leagues)
+            self.months[month] = scores
+        return self.months[month]
+
+
+def shape_evidence(recent):
+    """Defenders and forwards in the last three elevens against the last ten."""
+    lines = [Counter(game.lines.values()) for game in recent if len(game.lines) == 11]
+    if len(lines) < TEAM_MATCHES:
+        return dict(defenders=None, forwards=None)
+    return {
+        name: float(np.mean([n[line] for n in lines[:3]]) - np.mean([n[line] for n in lines]))
+        for name, line in (("defenders", "D"), ("forwards", "F"))
+    }
+
+
+def video_evidence(recent, leagues):
+    """Goals taken back per match, only where the competition is known to use a video referee."""
+    rows = [
+        (game.page.cancelled[game.side], game.page.cancelled[1 - game.side])
+        for game in recent
+        if game.page is not None and game.league in leagues
+    ]
+    if len(rows) < TEAM_MATCHES:
+        return dict(cancelled_for=None, cancelled_against=None)
+    scored, conceded = np.mean(rows, axis=0)
+    return dict(cancelled_for=float(scored), cancelled_against=float(conceded))
diff --git a/src/zucai/predict/goal_pricing/version_parameters.py b/src/zucai/predict/goal_pricing/version_parameters.py
index 8731a8c..eaa0b01 100644
--- a/src/zucai/predict/goal_pricing/version_parameters.py
+++ b/src/zucai/predict/goal_pricing/version_parameters.py
@@ -17,6 +17,8 @@ from zucai.predict.goal_pricing.model import (
 DIRECTORY = Path(__file__).resolve().parents[4] / "data/model"
 VERSION = re.compile(r"t164-(?:pre|v[1-9][0-9]*)")
 OWNER_PERSONNEL_MODE = "expected"
+# Inputs added by T263, always written in this order.
+EXTRAS = ("roster", "on_pitch", "shape", "video")
 TRIAL_FIELDS = {
     "variant",
     "shrinkage",
@@ -84,7 +86,10 @@ def validate_version_parameters(document, expected_version=None):
         or VERSION.fullmatch(document["model_version"]) is None
         or (expected_version is not None and document["model_version"] != expected_version)
         or not isinstance(trial, dict)
-        or trial.keys() - {"use_absence_counts"} != TRIAL_FIELDS
+        or trial.keys() - {"use_absence_counts", "extras"} != TRIAL_FIELDS
+        or not isinstance(trial.get("extras", []), list)
+        or trial.get("extras", []) != [item for item in EXTRAS if item in trial.get("extras", [])]
+        or (trial.get("extras") and trial["personnel_mode"] != "expected")
         or (
             "use_absence_counts" in trial
             and (
diff --git a/tests/test_t164_daily.py b/tests/test_t164_daily.py
index 9274fae..9eafba6 100644
--- a/tests/test_t164_daily.py
+++ b/tests/test_t164_daily.py
@@ -27,20 +27,24 @@ from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LEGACY_METRIC_
 from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
 from zucai.predict.goal_pricing.t164_context import DailySchedule, prepare_fold
 from zucai.predict.goal_pricing.version_parameters import (
+    EXTRAS,
     read_version_parameters,
     write_version_parameters,
 )
 
 
-@pytest.mark.parametrize("version", ["t164-pre", "t164-v2", "t164-v3"])
+@pytest.mark.parametrize("version", ["t164-pre", "t164-v2", "t164-v3", "t164-v4"])
 def test_daily_full_version_uses_replay_inference_and_freezes_all_current_inputs(
     daily_database, tmp_path, version
 ):
     params = dict(selected_document(), model_version=version)
     if version != "t164-pre":
         params["metric_profile"] = FULL_METRIC_PROFILE
-    if version == "t164-v3":
+    guessed = version in ("t164-v3", "t164-v4")
+    if guessed:
         params["selected_configuration"].update(personnel_mode="expected", use_absence_counts=False)
+    if version == "t164-v4":
+        params["selected_configuration"]["extras"] = [*EXTRAS]
     path = tmp_path / f"goal_pricing_{version}.json"
     write_version_parameters(path, params)
     config = read_version_parameters(version, path=path)
@@ -70,11 +74,11 @@ def test_daily_full_version_uses_replay_inference_and_freezes_all_current_inputs
         fields.update(("absence", "coach", "neutral_venue"))
     assert row["status"] == "predicted" and row["t164_inputs"].keys() == fields
     assert row["model_version"] == version
-    if version == "t164-v3":
+    if guessed:
         slot = row["t164_inputs"]["personnel"]["home"]["expected_lineup"]
         assert slot["source"] == "unavailable" and slot["reason"] == "看得清的场不足"
         receipt = doc["expected_lineup_models"]
-        assert len(receipt["fields"]) == 20
+        assert len(receipt["fields"]) == (26 if version == "t164-v4" else 20)
         assert len(receipt["months"][slot["month"]]["groups"]) == 4
     for values in next(
         row for row in doc["absence_variant"]["predictions"] if row["match_id"] == KNOWN
@@ -123,7 +127,7 @@ def test_daily_full_version_uses_replay_inference_and_freezes_all_current_inputs
     assert repeat["hand_lists"] == doc["hand_lists"]
     predicted = {row["match_id"]: row for row in repeat["absence_variant"]["predictions"]}
     assert rebuilt
-    if version == "t164-v3":
+    if guessed:
         from zucai.predict.goal_pricing.history import load_corpus
         from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
         from zucai.predict.goal_pricing.t164_model import Trial
diff --git a/tests/test_t164_replay.py b/tests/test_t164_replay.py
index f254a14..0b0bfbd 100644
--- a/tests/test_t164_replay.py
+++ b/tests/test_t164_replay.py
@@ -41,6 +41,7 @@ class Trial:
     player_shrinkage_matches: int
     player_half_life_days: int
     use_absence_counts: bool = True
+    extras: tuple = ()
 
 
 def _fixture(mid, kickoff):
```

## 附二：T263-1 的新测试

`tests/test_t263_on_pitch.py`（871 行，SHA-256 `57043107c172fc08bd44bb9016b661a1646c05b1da2998d280ede15cda1cd678`）。全是合成的小库，不联网。

```python
"""T263-1: bench lists, dismissals, on-pitch scores, shape and video decisions."""

import json
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from test_injuries_storage import injury_database as injury_database
from test_t150_expected import _history, games
from test_t212_cache_order import archive as archive
from test_t245_full_replay import inputs as inputs
from zucai.predict.base import utc
from zucai.predict.goal_pricing import t164_expected_lineup as expected
from zucai.predict.goal_pricing import t164_model as model
from zucai.predict.goal_pricing import t164_selection as selection
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.t263_on_pitch import (
    HALF_LIFE_DAYS,
    RIDGE,
    EventPage,
    PitchScores,
    Stints,
    cut_stints,
    fit_scores,
    read_page,
    shape_evidence,
    video_evidence,
)
from zucai.predict.goal_pricing.version_parameters import EXTRAS
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore
from zucai.stats_storage import ingest_apif

NOW = utc("2025-03-01T00:00:00Z")
HOME, AWAY = tuple(range(1, 12)), tuple(range(21, 32))


def _item(kind, detail, minute, side="home", player=None, other=None, extra=None, key="a"):
    return SimpleNamespace(value=(kind, detail, minute, extra, player, other), side=side, key=key)


def _sub(minute, off, on, side="home", **kwargs):
    return _item("subst", "Substitution 1", minute, side, off, on, **kwargs)


def _goal(minute, side="home", detail="Normal Goal"):
    return _item("Goal", detail, minute, side)


def test_page_keeps_ninety_minutes_real_goals_and_every_dismissal():
    page = read_page(
        [
            _goal(90, "away"),
            _goal(20, "away", "Own Goal"),
            _goal(10),
            _goal(30, detail="Missed Penalty"),
            _goal(105),
            _item("Var", "Goal cancelled", 40),
            _item("Var", "Goal Disallowed - offside", 41, "away"),
            _item("Var", "Penalty confirmed", 42),
            _item("Card", "Yellow Card", 50, player=3),
            _item("Card", "Red Card", 70, player=5),
            _item("Card", "Second Yellow card", 118, "away", 25),
            _item("Card", "Red Card", 80),
            _sub(60, 1, 12),
        ]
    )
    assert page.goals == ((10, 0), (20, 1), (90, 1))
    assert page.changes == ((60, 0, 1, 12), (70, 0, 5, 0), (80, 0, None, 0))
    assert page.sent_off == (frozenset({5}), frozenset({25}))
    assert page.cancelled == (1, 1) and page.video and page.timed
    assert read_page([]) is None
    assert not read_page([_goal(None)]).timed
    assert not read_page([_goal(3)]).video
    assert read_page([_goal(0), _sub(0, 1, 12)]).goals == ((1, 0),)


def test_constants_are_those_fixed_before_august_2025():
    from zucai.predict.goal_pricing import t263_on_pitch as pitch

    fixed = pitch.HALF_LIFE_DAYS, pitch.RIDGE, pitch.USUAL_MATCHES
    fixed += pitch.RECENT_MATCHES, pitch.TEAM_MATCHES, pitch.VIDEO_DAYS
    assert fixed == (730, 1000, 8, 3, 5, 365)


def test_page_orders_changes_by_minute_stoppage_time_and_kind():
    red = _item("Card", "Red Card", 45, player=12, extra=2, key="event:1")
    subs = [_sub(45, off, off + 11, extra=2, key=f"event:{key}") for off, key in ((3, 10), (2, 9))]
    page = read_page([red, *subs, _sub(45, 1, 12, extra=1, key="event:20")])
    assert [change[2:] for change in page.changes] == [(1, 12), (2, 13), (3, 14), (12, 0)]


def test_stints_follow_the_men_and_count_a_goal_before_the_change_of_that_minute():
    page = read_page(
        [
            _goal(60),
            _sub(60, 1, 12),
            _item("Card", "Red Card", 75, "away", 21),
            _goal(80),
            _sub(90, 2, 13),
            _goal(90, "away"),
        ]
    )
    stints = cut_stints(page, (HOME, AWAY), (2, 1))
    assert stints.minutes.tolist() == [60, 15, 15]
    assert stints.goals.tolist() == [[1, 0], [0, 0], [1, 1]]
    first, second, third = (set(row[row > 0].tolist()) for row in stints.men)
    assert first == {*HOME, *AWAY}
    assert second == first - {1} | {12}
    assert third == second - {21} and (stints.men[2] == 0).sum() == 1
    assert (stints.men[2, 11:] == 0).any()


@pytest.mark.parametrize(
    "items,starters,score,usable",
    [
        ([_goal(5)], (HOME, AWAY), (1, 0), True),
        ([_goal(5)], (HOME, AWAY), (0, 0), False),
        ([_goal(5)], (HOME[1:], AWAY), (1, 0), False),
        ([_goal(5)], ((*HOME[1:], 2), AWAY), (1, 0), False),
        ([_goal(5), _goal(None, "away")], (HOME, AWAY), (1, 0), False),
        ([_goal(5), _sub(50, 12, 1)], (HOME, AWAY), (1, 0), True),  # Both names swapped.
        ([_goal(5), _sub(50, 12, 13)], (HOME, AWAY), (1, 0), False),
        ([_goal(5), _sub(50, 1, 2)], (HOME, AWAY), (1, 0), False),
        ([_goal(5), _sub(50, 1, None)], (HOME, AWAY), (1, 0), False),
        ([_goal(5), _sub(50, None, 12)], (HOME, AWAY), (1, 0), False),
        ([_goal(5), _item("Card", "Red Card", 50, player=40)], (HOME, AWAY), (1, 0), True),
    ],
)
def test_a_match_counts_only_when_names_and_goals_add_up(items, starters, score, usable):
    stints = cut_stints(read_page(items), starters, score)
    assert (stints is not None) == usable
    if usable:
        assert stints.minutes.sum() == 90
        assert (stints.men > 0).sum(axis=1).tolist() == [22] * len(stints.minutes)
    assert cut_stints(None, starters, score) is None


def _league(n=40, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        men = rng.choice(np.arange(1, 41), 22, replace=False).astype(np.int32)
        stints = np.stack([men, np.r_[men[:21], 0], np.r_[41 + i % 5, men[1:21], 0]])
        goals = rng.integers(0, 3, (3, 2)).astype(float)
        rows.append(
            (NOW - timedelta(days=7 * i + 1), Stints(np.array([50.0, 25, 15]), goals, stints))
        )
    return rows


def test_fit_equals_a_dense_ridge_and_ignores_the_order_of_the_matches():
    rows = _league()
    fitted = fit_scores(NOW, rows)
    players = sorted({int(p) for _, game in rows for p in game.men.ravel() if p})
    column = {player: k for k, player in enumerate(players)}
    n = len(players)
    design, target, weight = [], [], []
    for kickoff, game in rows:
        for minutes, goals, men in zip(game.minutes, game.goals, game.men, strict=True):
            sides = [[p for p in men[half] if p] for half in (slice(11), slice(11, 22))]
            for side, (own, other) in enumerate((sides, sides[::-1])):
                line = np.zeros(3 + 2 * n)
                line[:3] = 1, side == 0, len(own) - len(other)
                line[[3 + column[p] for p in own]] = 1
                line[[3 + n + column[p] for p in other]] = -1
                design.append(line)
                target.append(90 * goals[side] / minutes)
                age = (NOW - kickoff).days
                weight.append(minutes / 90 * 0.5 ** (age / HALF_LIFE_DAYS))
    design, target, weight = map(np.asarray, (design, target, weight))
    ridge = np.diag([1.0] * 3 + [RIDGE] * (2 * n))
    dense = np.linalg.solve(
        design.T @ (weight[:, None] * design) + ridge, design.T @ (weight * target)
    )
    got = [fitted.total([p]) for p in players]
    np.testing.assert_allclose(got, np.c_[dense[3 : 3 + n], dense[3 + n :]], rtol=0, atol=1e-9)
    assert fitted.receipt["goals_per_side"] == pytest.approx(dense[0], abs=1e-9)
    assert fitted.receipt["home"] == pytest.approx(dense[1], abs=1e-9)
    assert fitted.receipt["extra_man"] == pytest.approx(dense[2], abs=1e-9)
    assert (fitted.receipt["matches"], fitted.receipt["stints"]) == (40, 120)
    again = fit_scores(NOW, rows[::-1])
    np.testing.assert_allclose([again.total([p]) for p in players], got, rtol=0, atol=1e-12)
    assert fitted.total([players[0], 9999]) == fitted.total([players[0]])


def _scores():
    """Player p attacks p tenths and defends p twentieths better than average."""
    players = np.arange(1, 30)
    return PitchScores(NOW, players, players / 10, players / 20)


def _games(elevens, *, days=7, **kwargs):
    return [
        expected.Game(
            NOW - timedelta(days=days * k + 1), "德甲", tuple(xi), {}, {}, set(), **kwargs
        )
        for k, xi in enumerate(elevens)
    ]


def test_evidence_compares_today_with_the_last_ten_and_those_with_the_usual_eleven():
    usual = _games([HOME] * 8)
    recent = [game for game in _games([(*HOME[1:], 12)] * 3)]
    got = _scores().evidence(7, (*HOME[1:], 13), recent, usual)
    assert got == pytest.approx(
        dict(recent_attack=1.1, recent_defense=0.55, today_attack=0.1, today_defense=0.05)
        | dict(usual_matches=8)
    )
    few = _scores().evidence(7, HOME, recent, usual[:7])
    assert few["recent_attack"] is None and few["today_attack"] == pytest.approx(-1.1)
    assert few["usual_matches"] == 7
    for xi, rows in ((HOME[1:], recent), ((), recent), (HOME, recent[:2])):
        assert _scores().evidence(7, xi, rows, usual)["today_attack"] is None
    assert _scores().evidence(7, HOME, recent[:2], usual)["recent_attack"] is None
    assert _scores().evidence(7, HOME, [], usual)["recent_defense"] is None


def test_usual_eleven_halves_every_two_years_and_skips_incomplete_ones():
    old = _games([HOME] * 8, days=0)
    late = [replace(game, kickoff=NOW - timedelta(days=HALF_LIFE_DAYS)) for game in old]
    changed = [replace(game, starters=(*HOME[1:], 12)) for game in late]
    now = [replace(game, kickoff=NOW) for game in old]
    short = [replace(game, starters=HOME[1:]) for game in now]
    usual, n = _scores().usual(3, [*now, *changed, *short])
    assert n == 16
    assert usual[0] == pytest.approx(sum(HOME) / 10 + 1.1 / 3)


def test_shape_and_video_need_five_known_matches():
    back = dict(zip(HOME, "GDDDDDMMMFF", strict=True))
    front = dict(zip(HOME, "GDDDDMMMFFF", strict=True))
    rows = [SimpleNamespace(lines=front)] * 3 + [SimpleNamespace(lines=back)] * 2
    assert shape_evidence(rows) == pytest.approx(dict(defenders=-0.4, forwards=0.4))
    assert shape_evidence([*rows[:4], SimpleNamespace(lines={})]) == dict(
        defenders=None, forwards=None
    )
    page = EventPage(cancelled=(2, 1), video=True)
    clean = EventPage()
    seen = [SimpleNamespace(league="德甲", page=page, side=side) for side in (0, 0, 1)]
    seen += [SimpleNamespace(league="德甲", page=clean, side=0)] * 2
    assert video_evidence(seen, {"德甲"}) == dict(cancelled_for=1.0, cancelled_against=0.8)
    unknown = dict(cancelled_for=None, cancelled_against=None)
    assert video_evidence(seen, {"英超"}) == unknown
    assert (
        video_evidence([*seen[:4], SimpleNamespace(page=None, league="德甲")], {"德甲"}) == unknown
    )


def test_roster_columns_say_where_a_player_was_when_he_did_not_start():
    rows = [
        SimpleNamespace(starters={1}, bench=(2,)),
        SimpleNamespace(starters={2}, bench=()),  # A page without a bench says nothing.
        SimpleNamespace(starters={2, 3}, bench=(1, 4)),
    ]

    def columns(player, sent_off=()):
        return expected._roster_columns(player, rows, sent_off)

    assert columns(1) == pytest.approx([0, 0, 0, 0, 1 / 1.49, 0])
    assert columns(2) == pytest.approx([1, 0, 0, 0, 1.19 / 2.19, 0])
    assert columns(3) == pytest.approx([0, 1, 0, 0, 1, 0])
    assert columns(4, {4}) == pytest.approx([0, 1, 0, 0, 0, 1])
    rows[1].bench = (9,)
    assert columns(3) == pytest.approx([0, 1, 1, 0, 1, 0])
    assert columns(5) == pytest.approx([0, 1, 1, 1, 0, 0])


def test_a_dismissal_counts_in_the_next_match_of_that_competition_and_old_columns_stay():
    prior = games()
    prior[0].page = EventPage(sent_off=(frozenset({7}), frozenset()))
    prior[1].page = EventPage(sent_off=(frozenset({9}), frozenset({5})))
    prior[2].page = EventPage(sent_off=(frozenset({11}), frozenset()))

    def suspended(league, now=NOW):
        pool = expected._pool(prior, now, league, (), {}, True)
        return {player for player, (_, values) in pool.items() if values[24]}

    assert suspended("德甲") == {9}
    assert suspended("德国杯") == {7}
    assert suspended("欧冠") == set()
    prior[1].side = 1
    assert suspended("德甲") == {5}
    prior[1].page = None
    assert suspended("德甲") == set()
    for missing in ((), {4}):
        old = expected.candidates(prior, NOW, "德甲", missing, {14: "M"})
        assert expected._pool(prior, NOW, "德甲", missing, {14: "M"}, False) == old
        pool = expected._pool(prior, NOW, "德甲", missing, {14: "M"}, True)
        assert {p: (line, values[:19]) for p, (line, values) in pool.items()} == old
        assert {len(values) for _, values in pool.values()} == {25}


def test_guess_with_the_roster_has_its_own_fit_and_receipt():
    engine, target, positions = _history()
    engine.roster = True
    kickoff, month = target["kickoff_utc"], expected.month_of(target["kickoff_utc"])
    engine.predict(target, 1, kickoff, [], positions)
    receipt = engine.receipts()
    assert "on_pitch" not in receipt and receipt["fields"] == [
        "intercept",
        *expected.FEATURES,
        *expected.ROSTER_FEATURES,
    ]
    assert len(receipt["months"][month.isoformat()]["groups"]["league"]["coefficients"]) == 26
    info = dict(expected_lineup=dict(source="predicted", month=month.isoformat(), group="league"))
    rows = [dict(status="predicted", t164_inputs=dict(personnel=dict(home=info, away=info)))]
    expected.validate_models(receipt, rows, engine.cutoff, roster=True)
    with pytest.raises(ValueError, match="字段"):
        expected.validate_models(receipt, rows, engine.cutoff)
    receipt["on_pitch"] = {engine.cutoff.isoformat(): {}}
    expected.validate_models(receipt, rows, engine.cutoff, roster=True)
    receipt["on_pitch"] = {"2025-01-01T00:00:00+00:00": {}}
    with pytest.raises(ValueError, match="晚于截点"):
        expected.validate_models(receipt, rows, engine.cutoff, roster=True)
    plain = _history()[0]
    plain.predict(target, 1, kickoff, [], positions)
    with pytest.raises(ValueError, match="字段"):
        expected.validate_models(plain.receipts(), rows, plain.cutoff, roster=True)


def _trial(extras=EXTRAS, **kwargs):
    fields = dict(use_absence_counts=False, extras=extras) | kwargs
    return model.Trial("t164-b", 10, False, 0, "earned", "expected", 10, **fields)


def test_trials_name_known_inputs_once_in_order_and_only_with_a_guessed_eleven():
    assert _trial(list(EXTRAS)) == _trial() and hash(_trial(["shape"])) == hash(_trial(("shape",)))
    assert _trial(()) == model.Trial(
        "t164-b", 10, False, 0, "earned", "expected", 10, use_absence_counts=False
    )
    for extras in (("shape", "on_pitch"), ("shape", "shape"), ("odds",)):
        with pytest.raises(ValueError, match="候选配置"):
            _trial(extras)
    with pytest.raises(ValueError, match="候选配置"):
        model.Trial("t164-b", 10, False, 0, "earned", "lineup", 10, extras=("shape",))
    assert "extras" not in selection.trial_values(_trial(()))
    written = selection.trial_values(_trial(("video",)))
    assert written["extras"] == ["video"] and model.Trial(**written) == _trial(("video",))


def test_version_files_may_name_the_inputs():
    from test_t164_version_parameters import selected_document
    from zucai.predict.goal_pricing.version_parameters import validate_version_parameters

    def check(extras, mode="expected"):
        document = dict(
            selected_document(), model_version="t164-v1", metric_profile=FULL_METRIC_PROFILE
        )
        trial = document["selected_configuration"]
        trial.update(personnel_mode=mode, use_absence_counts=False, extras=extras)
        return validate_version_parameters(document)

    check([])
    check(["roster", "video"])
    check([], "weighted")
    for wrong in (["video", "roster"], ["odds"], ("roster",), ["roster", "roster"], "roster"):
        with pytest.raises(ValueError):
            check(wrong)
    with pytest.raises(ValueError):
        check(["roster"], "weighted")


def test_every_input_starts_in_and_leaves_only_when_clearly_better_without():
    axes = (*selection.AXES, *selection.EXTRA_AXES)

    def run(cost):
        seen = []

        def score(trials):
            seen.extend(trials)
            return [
                3 + sum(cost.get(item, 0) for item in trial.extras) + 0.01 * (trial.motivation != 1)
                for trial in trials
            ]

        winners, _, rounds = selection.tune_trials(model.Trial, score, axes=axes)
        assert len(seen) == len(set(seen))
        return {name: trial.extras for name, trial in winners.items()}, rounds

    kept, rounds = run({})
    assert kept == dict.fromkeys(selection.VARIANTS, EXTRAS)
    assert all(trial["config"]["extras"] == [*EXTRAS] for trial in rounds[0]["trials"])
    assert run({"shape": 0.0004})[0]["t164-b"] == EXTRAS
    assert run({"shape": 0.0006})[0]["t164-b"] == ("roster", "on_pitch", "video")
    assert run(dict.fromkeys(EXTRAS, 0.0004))[0]["t164-a"] == ()  # Together they cost enough.
    assert run(dict.fromkeys(EXTRAS, 0.01) | {"video": -0.01})[0]["t164-a"] == ("video",)


def test_columns_line_up_with_their_names_and_signed_signals_come_last():
    values = dict(
        recent_attack=1.0,
        recent_defense=2.0,
        today_attack=3.0,
        today_defense=4.0,
        defenders=5.0,
        forwards=6.0,
        cancelled_for=7.0,
        cancelled_against=8.0,
        nominal_attack=3.5,
        nominal_defense=4.0,
    )
    home = dict(lineup_attack_delta=0.1, lineup_defense_delta=0.2, extras=values)
    away = dict(
        lineup_attack_delta=0.3,
        lineup_defense_delta=0.4,
        extras={key: None if key == "today_defense" else 10 * v for key, v in values.items()},
    )

    def columns(trial, sides, counts=((1, 1), (1, 1)), **kwargs):
        options = dict(use_absences=True, disabled=set()) | kwargs
        flags, signals = model._full_personnel_fields(trial)
        rows = model._full_personnel_columns(trial, counts, sides, **options)
        assert all(len(row) == len(flags) + len(signals) for row in rows)
        assert signals[:2] == model._PERSONNEL_FIELDS["expected"]
        return [dict(zip((*flags, *signals), row, strict=True)) for row in rows], signals

    (own, other), signals = columns(_trial(), dict(home=home, away=away))
    assert signals[2:] == (
        "own_recent_attack",
        "other_recent_defense",
        "own_today_attack",
        "other_today_defense",
    )
    assert own["own_recent_attack"] == 1 and own["other_recent_defense"] == -20
    assert own["own_today_attack"] == 3
    assert own["other_today_defense"] == 0 and own["other_today_defense_known"] == 0
    assert other["other_today_defense"] == -4 and other["other_today_defense_known"] == 1
    assert (own["own_defenders"], own["other_forwards"]) == (5, 60)
    assert (own["own_cancelled_for"], own["other_cancelled_against"]) == (7, 80)
    # The guess counts without a roster too. Leaving absences out asks for the guess without one.
    unlisted = dict(counts=((np.nan, 1), (1, 1)))
    (own, _), _ = columns(_trial(), dict(home=home, away=away), **unlisted)
    assert own["own_today_attack"] == 3 and own["expected_own_attack"] == 0
    (own, _), _ = columns(_trial(), dict(home=home, away=away), use_absences=False)
    assert own["own_today_attack"] == 3.5 and own["own_today_attack_known"] == 1
    assert own["own_recent_attack"] == 1 and own["expected_own_attack"] == 0
    for switch in ("player_strength", "lineup_strength", "weighted_absence"):
        (own, _), _ = columns(_trial(), dict(home=home, away=away), disabled={switch})
        assert own["own_today_attack_known"] == own["own_today_attack"] == 0
        assert own["own_recent_attack"] == 1 and own["own_defenders"] == 5
    (own, _), _ = columns(_trial(), dict(home=dict(home, extras=None), away={}))
    assert own["own_recent_attack_known"] == 0 and own["other_forwards_known"] == 0
    plain = columns(_trial(()), dict(home=home, away=away))[0][0]
    assert columns(_trial(("roster",)), dict(home=home, away=away))[0][0] == plain
    assert tuple(plain) == (
        *model._FULL_KNOWN,
        *model._FULL_LINEUP_KNOWN,
        *model._PERSONNEL_FIELDS["expected"],
    )


def test_comparison_takes_each_input_out_alone():
    from zucai.predict.goal_pricing.selection import select_parameters
    from zucai.predict.goal_pricing.t182_selection_audit import comparison_plan

    parameters, base = select_parameters(
        lambda choices: [0.0] * len(choices), coordinates=selection.FULL_BASE_COORDINATES
    )
    plan = comparison_plan(parameters, _trial(("roster", "shape")), base, neutral_empty=True)
    pairs = {
        item: (plan[item].use.trial.extras, plan[item].without.trial.extras) for item in EXTRAS
    }
    assert pairs == dict(
        roster=(("roster", "shape"), ("shape",)),
        on_pitch=(("roster", "on_pitch", "shape"), ("roster", "shape")),
        shape=(("roster", "shape"), ("roster",)),
        video=(("roster", "shape", "video"), ("roster", "shape")),
    )
    assert [plan[item].enabled for item in EXTRAS] == [True, False, True, False]


def test_this_match_is_compared_at_the_month_start_and_before_kickoff():
    from zucai.predict.goal_pricing.t164_players import _Squads

    engine, target, positions = _history()
    at = target["kickoff_utc"]
    month = expected.month_of(at)
    scores, asked = _scores(), []
    page = EventPage(cancelled=(1, 0), video=True)
    scores.video_leagues = {"德甲"}
    engine.pitch = SimpleNamespace(clocks=lambda members: [], page=lambda members, when: page)
    engine.scores_at = lambda when: asked.append(when) or scores
    engine.pitch_receipts = {}
    squads = _Squads(
        {p: (0, 0) for p in positions},
        {1: _games([HOME] * 8)},
        month,
        180,
        10,
        rosters={},
        player_positions=positions,
    )
    slot = engine.evidence(target, 1, at, [2], None, squads, None, details=True)
    recent = engine.recent(1, at)
    assert len(recent) == 10 and max(game.kickoff for game in recent) < at
    last = np.mean([sum(game.starters) / 10 for game in recent])
    xi = slot["expected_lineup"]["starters"]
    assert 2 not in xi and len(xi) == 11
    extras = slot["extras"]
    assert extras["today_attack"] == pytest.approx(sum(xi) / 10 - last)
    assert extras["recent_defense"] == pytest.approx((last - sum(HOME) / 10) / 2)
    assert extras["usual_matches"] == 8 and extras["cancelled_for"] == 1
    assert extras["defenders"] == extras["forwards"] == 0
    assert asked == [month] and engine.receipts()["on_pitch"] == {month.isoformat(): scores.receipt}
    training = engine.evidence(target, 1, at, [2], None, squads, None, details=False)
    nominal = {name: extras.pop(name) for name in ("nominal_attack", "nominal_defense")}
    assert training["extras"] == extras and "extras" not in _history()[0].evidence(
        target, 1, at, [2], None, squads, None, details=True
    )
    # Predictions without absences read the eleven that nobody was taken out of.
    everyone = slot["expected_lineup"]["without_missing"]
    assert 2 in everyone
    assert nominal["nominal_attack"] == pytest.approx(sum(everyone) / 10 - last)
    free = engine.evidence(target, 1, at, None, None, squads, None, details=True)
    assert free["expected_lineup"]["starters"] == everyone
    assert free["extras"] == extras | nominal | dict(
        today_attack=nominal["nominal_attack"], today_defense=nominal["nominal_defense"]
    )
    # Nobody left to guess: neither prediction has an eleven, so nothing is adjusted.
    stuck = engine.evidence(target, 1, at, [1], None, squads, None, details=True)
    assert stuck["expected_lineup"]["reason"] and stuck["expected_lineup"]["without_missing"]
    assert stuck["extras"]["today_attack"] is None and stuck["extras"]["nominal_attack"] is None


def test_recent_matches_follow_the_clock_of_the_match_and_of_each_page():
    engine, target, positions = _history()
    row = engine.teams[1][250][0][1]
    at, team = row["kickoff_utc"], row["home_id"]
    late, page = at + timedelta(hours=1), EventPage(cancelled=(1, 0), video=True)
    engine.pitch = SimpleNamespace(
        clocks=lambda members: [late], page=lambda members, when: page if when > late else None
    )
    assert {game.page for game in engine.recent(team, at)} == {None}
    assert {game.page for game in engine.recent(team, at + timedelta(hours=2))} == {page}
    # An official eleven in the training rows never asks for the last ten matches itself.
    scores = _scores()
    engine.scores_at, engine.pitch_receipts = lambda when: scores, {}
    squads = SimpleNamespace(cutoff=expected.month_of(at), teams={}, lineup_strength=None)
    lineup = SimpleNamespace(players=HOME, positions=(), evidence={})
    slot = engine.evidence(row, team, at, None, lineup, squads, None, details=False)
    recent = scores.mean([game.starters for game in engine.recent(team, at)])
    assert slot["extras"]["today_attack"] == pytest.approx(sum(HOME) / 10 - recent[0])
    assert engine.pitch_receipts == {}


def _write(database, endpoint, fixture, response, captured):
    path = f"fixtures/{endpoint}"
    page = dict(get=path, parameters=dict(fixture=fixture), results=len(response), errors=[])
    page.update(response=response, paging=dict(current=1, total=1))
    raw = RawStore(database.parent / "raw").save(
        "api-football",
        endpoint,
        json.dumps(page).encode(),
        "json",
        captured_at=instant(captured),
        status_code=200,
        url=f"https://v3.football.api-sports.io/{path}?fixture={fixture}",
    )
    assert ingest_apif(database, raw, endpoint=endpoint, daily=True)["rejected"] == 0


def _lineups(home_bench):
    def side(team, starters, bench):
        return dict(
            team=dict(id=team),
            formation="4-3-3",
            startXI=[dict(player=dict(id=p, pos="F")) for p in starters],
            substitutes=[dict(player=dict(id=p, pos="F")) for p in bench],
        )

    return [side(1, range(10, 21), home_bench), side(3, range(31, 42), [])]


def _events(*rows):
    return [
        dict(
            time=dict(elapsed=minute, extra=None),
            team=dict(id=team),
            player=dict(id=player),
            assist=dict(id=other),
            type=kind,
            detail=detail,
        )
        for kind, detail, minute, team, player, other in rows
    ]


def test_archive_pages_follow_their_own_clocks(injury_database):
    from test_t164_players import _write_labels
    from zucai.predict.goal_pricing.health_inputs import added_inputs
    from zucai.predict.goal_pricing.history import load_corpus
    from zucai.predict.goal_pricing.t164_players import PlayerHistory
    from zucai.predict.goal_pricing.t263_on_pitch import PitchHistory
    from zucai.stats_audit import audit_files

    first, second, third = "2024-08-20T15:00:00Z", "2024-08-22T12:00:00Z", "2024-08-23T12:00:00Z"
    _write_labels(injury_database)
    goal, sub = ("Goal", "Normal Goal", 10, 1, 10, None), ("subst", "Substitution 1", 60, 1, 10, 60)
    red = ("Card", "Red Card", 80, 3, 31, None)
    moved = (*goal[:2], 20, *goal[3:])
    _write(injury_database, "lineups", "103", _lineups([60, 61]), first)
    _write(injury_database, "lineups", "103", _lineups([60, 63]), second)
    _write(injury_database, "events", "103", _events(goal, sub, red), first)
    _write(injury_database, "events", "103", _events(moved, sub, red), second)
    _write(injury_database, "events", "103", _events(moved, sub), third)  # The card was wrong.

    def read():
        corpus = load_corpus(injury_database)
        return PitchHistory(corpus, PlayerHistory.read(injury_database, full_metrics=True))

    pitch = read()
    row = pitch.corpus.fixture("fd:older")
    later = utc("2024-09-01T00:00:00Z")
    members = pitch.players._members(row, later)
    assert pitch.clocks(members) == [utc(first), utc(second), utc(third)]
    assert pitch.page(members, utc(first)) is None
    between = pitch.page(members, utc(second))
    assert between.goals == ((10, 0),) and between.sent_off[1] == {31}
    assert between.changes == ((60, 0, 10, 60), (80, 1, 31, 0))
    corrected = pitch.page(members, later)
    assert corrected.goals == ((20, 0),) and corrected.sent_off == (frozenset(), frozenset())
    assert corrected.changes == ((60, 0, 10, 60),)
    assert pitch.players._lineup(members, "home", utc(second)).bench == (60, 61)
    assert pitch.players._lineup(members, "home", later).bench == (60, 63)

    def rows(at):
        return pitch.corpus.view(
            at, with_schedule=False, extended_technical=True, metric_profile=FULL_METRIC_PROFILE
        )

    def fitted(at):
        return pitch.scores(at, rows(at)).receipt

    assert (fitted(utc(second))["matches"], fitted(utc(second))["stints"]) == (1, 3)
    assert fitted(later)["stints"] == 2
    assert fitted(utc(first)) == dict(matches=0, stints=0, players=0)

    cutoff = utc("2024-08-25T00:00:00Z")
    added = added_inputs(pitch, rows(cutoff), cutoff)
    assert {year: +counts for year, counts in added["years"].items()} == {
        "2024": dict(bench=1, event_pages=1, stitched=1)
    }
    assert added["month_utc"] == "2024-08-01T00:00:00+00:00" and added["on_pitch"]["matches"] == 0
    assert added_inputs(pitch, rows(later), later)["on_pitch"]["matches"] == 1
    unknown = [dict(row, available_utc=later) for row in rows(later)]
    assert added_inputs(read(), unknown, later)["on_pitch"]["matches"] == 0
    # Older archives have no whole-page receipts. Their rows still carry a clock each.
    for audit in audit_files(injury_database.parent / "state/audit/stats_ingest_audit.csv"):
        audit.unlink()
    assert read().clocks(members) == [utc(first), utc(second)]


def test_a_competition_uses_video_when_a_page_of_the_last_year_says_so(injury_database):
    from test_t164_players import _write_labels
    from zucai.predict.goal_pricing.health_inputs import added_inputs
    from zucai.predict.goal_pricing.history import load_corpus
    from zucai.predict.goal_pricing.t164_players import PlayerHistory
    from zucai.predict.goal_pricing.t263_on_pitch import PitchHistory

    _write_labels(injury_database)
    known = "2024-08-20T15:00:00Z"
    _write(injury_database, "lineups", "103", _lineups([60, 61]), known)
    page = _events(
        ("Var", "Goal cancelled", 30, 3, 31, None), ("Goal", "Normal Goal", 9, 1, 10, None)
    )
    _write(injury_database, "events", "103", [*page, *page[1:]], known)  # One goal too many.
    corpus = load_corpus(injury_database)
    pitch = PitchHistory(corpus, PlayerHistory.read(injury_database, full_metrics=True))
    for month, leagues in (("2024-09", {"英超"}), ("2025-08", {"英超"}), ("2025-09", set())):
        at = utc(month + "-01T00:00:00Z")
        scores = pitch.scores(at, corpus.view(at, extended_technical=True))
        assert scores.video_leagues == leagues and scores.receipt["matches"] == 0
        added = added_inputs(pitch, corpus.view(at, extended_technical=True), at)
        assert +added["years"]["2024"] == dict(bench=1, event_pages=1, video=1)


def test_health_report_lists_only_the_years_that_have_something():
    from zucai.predict.goal_pricing.health_report import _added

    years = {"2022": dict(bench=0), "2024": dict(bench=2, event_pages=1, stitched=1)}
    receipt = dict(matches=1, stints=2, players=24)
    text = "\n".join(
        _added(dict(years=years, month_utc="2024-09-01T00:00:00+00:00", on_pitch=receipt))
    )
    assert "2022" not in text and "| 2024 | 2 | 1 | 0 | 0 | 1 |" in text
    assert "2024-09 用的在场攻防分" in text


def _small_fold(injury_database, **kwargs):
    from test_t164_players import (
        _TARGET,
        BASELINE,
        MotivationSchedule,
        PlayerHistory,
        _past_players,
        load_corpus,
        prepare_fold,
    )

    _past_players(injury_database)
    corpus = load_corpus(injury_database, with_absences=True)
    context = prepare_fold(
        corpus,
        utc("2024-09-09T00:00:00Z"),
        parameters=BASELINE,
        schedule=MotivationSchedule(corpus._fixtures, {}, {}, full_profile=True),
        zones={},
        players=PlayerHistory.read(injury_database, full_metrics=True),
        metric_profile=FULL_METRIC_PROFILE,
        **kwargs,
    )
    return context, corpus.fixture(_TARGET)


def test_added_inputs_leave_everything_else_of_a_fold_alone(injury_database):
    cache = {}
    context, target = _small_fold(injury_database, component_cache=cache, feature_cache={})
    fold, trials = context.fold, [_trial(extras) for extras in ((), ("shape",), EXTRAS)]
    at, targets = context.cutoff, [target]
    plain = fold.inputs(trials[0], targets)[0]["personnel"]
    assert not any(isinstance(entry, dict) and "pitch" in entry for entry in cache.values())
    for trial in trials[1:]:
        slots = fold.inputs(trial, targets)[0]["personnel"]
        for side in ("home", "away"):
            names = {*model._EXTRA_VALUES, "usual_matches", "nominal_attack", "nominal_defense"}
            assert set(slots[side].pop("extras")) == names
        assert slots == plain
    readers = [
        context.personnel.lineups(fold.rows, at, 10, 180, 900, False, trial.extras)
        for trial in trials
    ]
    assert [reader.roster for reader in readers] == [False, False, True]
    assert readers[0].pitch is None and readers[1].pitch is readers[2].pitch
    # The training rows of every setting go through one cache.
    row = fold.rows[-1]
    kept = [fold._training_evidence(trial, row, row["kickoff_utc"]) for trial in trials]
    assert ["extras" in slots["home"] for slots in kept] == [False, True, True]
    assert fold.personnel_cache_hits == 0
    assert fold._training_evidence(trials[1], row, row["kickoff_utc"]) is kept[1]


def test_a_match_without_rosters_is_the_same_match_with_absences_left_out(injury_database):
    """The daily file is refused as a whole when these two differ."""
    from zucai.predict.goal_pricing import daily
    from zucai.predict.goal_pricing.t164_daily import _absences

    context, target = _small_fold(injury_database)
    fold, trial = context.fold, _trial()
    target = dict(target, home_absence=None, away_absence=None)
    width = len(sum(model._full_personnel_fields(trial), ()))
    fold._fit[trial] = {
        scope: replace(part, slopes=np.r_[part.slopes[:-width], np.full(width, 0.1)])
        for scope, part in fold.fit(trial).items()
    }

    def both(nominal):
        values = dict.fromkeys(model._EXTRA_VALUES, 0.5)
        values.update(nominal_attack=nominal, nominal_defense=nominal)
        fold._target_inputs.clear()
        fold._personnel = lambda *_, **__: dict(home=dict(extras=values), away={})
        return [fold.predict(trial, [target], use_absences=use)[0] for use in (False, True)]

    without, actual = both(0.5)
    assert not any(side["known"] for side in actual["t164_inputs"]["absence"].values())
    actual["absences"] = _absences(target, without, actual, full_profile=True)
    assert daily._valid_absence_effect(actual, without, context.cutoff)
    without, actual = both(0.9)
    assert actual["expected_home_goals"] != without["expected_home_goals"]


def _match(attack, defense, today, **weights):
    slot = dict(
        lineup_attack_delta=attack,
        lineup_defense_delta=defense,
        extras=dict(today_attack=today[0], today_defense=today[1]),
        expected_lineup=dict(
            source="official", reason=None, formation="4-3-3", would_start=[], replacements=[]
        ),
    )
    return dict(
        t164_fit=dict(personnel=weights),
        team_strengths=dict(home_expected_goals=2, away_expected_goals=1),
        absences={side: dict(missing_n=1, expected_goals_delta=-0.1) for side in ("home", "away")},
        t164_inputs=dict(personnel=dict(home=slot, away=slot)),
    )


@pytest.mark.parametrize(
    "attack,defense,today,weights,text",
    [
        (0.2, 0.2, (-0.4, -0.4), (1, 1, 1, 1), "，比平时弱"),
        (0.2, 0.2, (-0.4, -0.4), (1, 1, 0, 0), "，比平时强"),
        (0.2, 0.2, (-0.4, -0.4), (0, 1, 1, 0), "，进攻比平时弱、防守比平时强"),
        (0.2, 0.2, (-0.4, -0.4), (0, 0, 1, 1), "，比平时弱"),
        (None, None, (-0.4, 0.4), (1, 1, 1, 1), "，进攻比平时弱、防守比平时强"),
        (0.2, 0.2, (None, None), (1, 1, 1, 1), "，比平时强"),
        (None, None, (None, None), (1, 1, 1, 1), "，缺少实力对照"),
        (0.2, 0.2, (-0.4, -0.4), (0, 0, 0, 0), "学到的力度是 0"),
        (-0.2, -0.2, (0.4, 0.4), (1, 1), "，比平时弱"),
    ],
)
def test_daily_note_follows_what_the_model_really_did(attack, defense, today, weights, text):
    from zucai.digest_absences import _expected_note

    names = "expected_own_attack", "expected_other_defense"
    names += "own_today_attack", "other_today_defense"
    note = _expected_note(_match(attack, defense, today, **dict(zip(names, weights, strict=False))))
    assert text in note and ("力度是 0" in note) == (not any(weights))


def test_strength_check_and_report_count_both_measures():
    from test_t150_absences import _example, _fit
    from zucai.predict.goal_pricing.t150_absences import check_strength

    sample = _example()
    sample["sides"]["home"]["with_absences"] += 1e-12
    both = dict(expected_own_attack=0, expected_other_defense=0)
    for today, stops in (
        (dict(own_today_attack=0, other_today_defense=0), True),
        ({}, True),
        (dict(own_today_attack=0, other_today_defense=0.1), False),
    ):
        latest = dict(_fit(), personnel=dict(league={**both, **today}))
        if stops:
            with pytest.raises(ValueError, match="联赛组"):
                check_strength(latest, sample)
        else:
            check_strength(latest, sample)
    result = dict(
        example=dict(sample, configuration=dict(personnel_mode="expected")),
        quality={},
        monthly=[dict(_fit(), personnel=dict(league={**both, "own_today_attack": 0.1}))],
    )
    said = "".join(_until_blocks(result))
    assert "expected_own_attack 为 0" not in said and "expected_other_defense 为 0" in said


def _until_blocks(result):
    from unittest.mock import patch

    from zucai.predict.goal_pricing import t150_report

    lines = []
    with patch.object(t150_report, "render_quality", lambda quality: ()):
        for line in t150_report.render_absences(result, "d" * 40):
            if "伤停带上减不带" in line:
                break
            lines.append(line)
    return lines


@pytest.fixture
def replayed(inputs):
    return inputs("first")


def test_full_replay_starts_with_every_input_and_writes_what_it_kept(replayed):
    from zucai.predict.goal_pricing.version_parameters import read_version_parameters

    choice = json.loads((replayed / "selection.json").read_bytes())
    asked = [
        step["trials"] for step in choice["candidate_rounds"] if step["coordinate"] == "extras"
    ]
    assert len(asked) == len(choice["candidates"]) * (len(EXTRAS) + 1)
    assert asked[0][0]["config"]["extras"] == [*EXTRAS] and len(asked[0]) == 2
    version = read_version_parameters("t164-v99", path=replayed / "goal_pricing_t164-v99.json")
    assert version.trial == choice["candidates"][choice["primary"]]
```

## 附三：第五样的参考改法（接着附一打）

605 行，SHA-256 `7eef2aeb8d005a8986b93fa64048927b2b9eadb24bedfcae9ad1b56bc4776a42`。审查窗口写的，Claude 改过两处：带了五样里任何一样，非联赛那一半就借；最后「一起拿掉」那一轮不带第五样。日报那两句也在里面。次序：附一 → 附二那份测试放好 → 附三。

```diff
diff --git a/src/zucai/digest_absences.py b/src/zucai/digest_absences.py
index 848db8c..0c7d0fc 100644
--- a/src/zucai/digest_absences.py
+++ b/src/zucai/digest_absences.py
@@ -314,20 +314,22 @@ def _weighted_side(label, players, roster, *, brief):
     return text
 
 
-def _lineup_change(slot, weights):
-    """Today's eleven against the usual one, as the fitted model weighs its two measures."""
-    changes = []
+def _lineup_change(slot, weights, usual):
+    """Today's eleven and missing men against the usual ones, as the fitted model weighs them."""
+    extras, changes = slot.get("extras") or {}, []
+    missing = extras.get("absent_minutes")
+    fewer = usual - missing if missing is not None and usual is not None else None
     for axis, names in (
-        ("attack", ("expected_own_attack", "own_today_attack")),
-        ("defense", ("expected_other_defense", "other_today_defense")),
+        ("attack", ("expected_own_attack", "own_today_attack", "own_absent_minutes")),
+        ("defense", ("expected_other_defense", "other_today_defense", "other_absent_minutes")),
     ):
         change = slot[f"lineup_{axis}_delta"]
-        if names[1] in weights:
-            today = (slot.get("extras") or {}).get(f"today_{axis}")
+        if any(name in weights for name in names[1:]):
+            values = change, extras.get(f"today_{axis}"), fewer
             terms = [
                 weights[name] * value
-                for name, value in zip(names, (change, today), strict=True)
-                if value is not None
+                for name, value in zip(names, values, strict=True)
+                if name in weights and value is not None
             ]
             change = sum(terms) if terms else None
         changes.append(change)
@@ -336,6 +338,7 @@ def _lineup_change(slot, weights):
 
 def _expected_note(match):
     weights = match["t164_fit"].get("personnel", {})
+    usual = match["t164_fit"].get("usual_absent_minutes")
     zero = not any(
         weights.get(name, 0)
         for name in (
@@ -343,6 +346,8 @@ def _expected_note(match):
             "expected_other_defense",
             "own_today_attack",
             "other_today_defense",
+            "own_absent_minutes",
+            "other_absent_minutes",
         )
     )
     parts, changes = [], []
@@ -365,7 +370,9 @@ def _expected_note(match):
             continue
         if info.get("reason"):
             reason = info["reason"].replace("看得清的场不足", "最近看得清首发的比赛不足 3 场")
-            parts.append(f"{label}猜不出首发（{reason}），缺阵没有计入")
+            known = (slot.get("extras") or {}).get("absent_minutes") is not None
+            how = "只按缺的人平时踢多少时间计入" if known else "缺阵没有计入"
+            parts.append(f"{label}猜不出首发（{reason}），{how}")
             continue
         if info["source"] == "official":
             text = "按官方首发计入：" + count
@@ -378,7 +385,7 @@ def _expected_note(match):
             if info["would_start"]:
                 text += f"（{names('would_start')}），顶上来的是 {names('replacements')}"
             text += f"；猜的阵型 {info['formation']}"
-        attack, defense = _lineup_change(slot, weights)
+        attack, defense = _lineup_change(slot, weights, usual)
         if attack is None or defense is None:
             text += "，缺少实力对照，缺阵没有计入"
         elif attack == defense == 0:
diff --git a/src/zucai/predict/goal_pricing/health_check.py b/src/zucai/predict/goal_pricing/health_check.py
index 008073c..7a93254 100644
--- a/src/zucai/predict/goal_pricing/health_check.py
+++ b/src/zucai/predict/goal_pricing/health_check.py
@@ -372,7 +372,7 @@ def inspect_inputs(database, batch_dir, parameters, *, paths=False):
         del form, tables, schedule
         gc.collect()
         with _measure(times, "players"):
-            players = PlayerHistory.read(database, with_absences=False, full_metrics=True)
+            players = PlayerHistory.read(database, full_metrics=True)
             census.player_inputs(players, rows, prepared, targets)
             added = health_inputs.added_inputs(PitchHistory(corpus, players), rows, cutoff)
         if not paths:
diff --git a/src/zucai/predict/goal_pricing/health_inputs.py b/src/zucai/predict/goal_pricing/health_inputs.py
index 2d10f58..03db6dc 100644
--- a/src/zucai/predict/goal_pricing/health_inputs.py
+++ b/src/zucai/predict/goal_pricing/health_inputs.py
@@ -2,13 +2,16 @@
 
 from collections import Counter, defaultdict
 from math import isfinite
+from statistics import fmean
 
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing import history, model
 from zucai.predict.goal_pricing.absence_history import SIDES
 from zucai.predict.goal_pricing.same_level_form import WINDOWS, FormHistory
+from zucai.predict.goal_pricing.t164_expected_lineup import ExpectedLineups
 from zucai.predict.goal_pricing.t164_model import _full_absence_counts
 from zucai.predict.goal_pricing.t164_players import FULL_PLAYER_FEATURES
+from zucai.predict.goal_pricing.t263_on_pitch import minutes_evidence
 
 TEAM = model.earned_feature_names(extended=True, metric_profile=model.FULL_METRIC_PROFILE)
 STANDINGS = (
@@ -411,10 +414,26 @@ def added_inputs(pitch, rows, cutoff):
     month = cutoff.normalize().replace(day=1)
     known = (row for row in rows if row["available_utc"] < month)
     return dict(
-        years=years, month_utc=month.isoformat(), on_pitch=pitch.scores(month, known).receipt
+        years=years,
+        month_utc=month.isoformat(),
+        on_pitch=pitch.scores(month, known).receipt,
+        absent_minutes=_absent_minutes(pitch.players, rows, cutoff),
     )
 
 
+def _absent_minutes(players, rows, cutoff):
+    """Sides with a usable roster, and how many men who play every minute they miss on average."""
+    lineups, counts = ExpectedLineups(players, rows, cutoff, None, {}, {}), []
+    for row in rows:
+        missing, _ = players._absences.training_players(row, cutoff)
+        for side, absent in zip(SIDES, missing, strict=True):
+            if absent is not None:
+                recent = lineups.recent(row[f"{side}_id"], row["kickoff_utc"])
+                counts.append(minutes_evidence(absent, recent)["absent_minutes"])
+    counts = [count for count in counts if count is not None]
+    return dict(sides=len(counts), average=fmean(counts) if counts else None)
+
+
 def target_rows(rows, form_history, schedule, tables, trial, audit):
     result = []
     for row in rows:
diff --git a/src/zucai/predict/goal_pricing/health_report.py b/src/zucai/predict/goal_pricing/health_report.py
index 4f75353..fde2492 100644
--- a/src/zucai/predict/goal_pricing/health_report.py
+++ b/src/zucai/predict/goal_pricing/health_report.py
@@ -224,6 +224,8 @@ LABELS = {
     "stints": "段数",
     "goals_per_side": "一队一场的进球",
     "extra_man": "多一个人多进的球",
+    "absent_minutes": "缺阵的人平时踢多少",
+    "average": "平均缺几个踢满的人",
 }
 _STATUS = {"ok": "照常", LISTED: "只列", PROBLEM: "要处理"}
 _KINDS = {"result": "改判", "points": "加扣分", "playoff": "附加赛不进表"}
@@ -540,7 +542,17 @@ def _added(added):
         cells = [str(counts.get(name, 0)) for name in names]
         if any(counts.values()):
             lines.append(f"| {year} | " + " | ".join(cells) + " |")
-    return [*lines, "", f"{added['month_utc'][:7]} 用的在场攻防分 " + _counts(added["on_pitch"])]
+    lines.extend(["", f"{added['month_utc'][:7]} 用的在场攻防分 " + _counts(added["on_pitch"])])
+    missing = added["absent_minutes"]
+    if missing["sides"]:
+        lines.extend(
+            [
+                "",
+                f"有缺阵名单、最近十场里又有五场上场时间的 {missing['sides']} 队次，"
+                f"平均缺 {missing['average']:.2f} 个踢满的人。",
+            ]
+        )
+    return lines
 
 
 def render(doc):
diff --git a/src/zucai/predict/goal_pricing/t150_absences.py b/src/zucai/predict/goal_pricing/t150_absences.py
index 7a87edd..0f63456 100644
--- a/src/zucai/predict/goal_pricing/t150_absences.py
+++ b/src/zucai/predict/goal_pricing/t150_absences.py
@@ -98,7 +98,14 @@ def example(context, trial, frozen):
 def check_strength(latest, sample):
     weights = latest["personnel"].get("league", {})
     mode = "expected" if "expected_own_attack" in weights else "weighted"
-    names = f"{mode}_own_attack", f"{mode}_other_defense", "own_today_attack", "other_today_defense"
+    names = (
+        f"{mode}_own_attack",
+        f"{mode}_other_defense",
+        "own_today_attack",
+        "other_today_defense",
+        "own_absent_minutes",
+        "other_absent_minutes",
+    )
     if not any(weights.get(name, 0) > 0 for name in names):
         raise ValueError("最后月初联赛组伤停力度均为零或缺失，停止回放，交所有者决定")
     if all(side["with_absences"] == side["without_absences"] for side in sample["sides"].values()):
diff --git a/src/zucai/predict/goal_pricing/t150_report.py b/src/zucai/predict/goal_pricing/t150_report.py
index ddc5950..d73e663 100644
--- a/src/zucai/predict/goal_pricing/t150_report.py
+++ b/src/zucai/predict/goal_pricing/t150_report.py
@@ -194,23 +194,23 @@ def render_absences(result, commit):
             )
     latest = result["monthly"][-1]["personnel"]["league"]
     yield ""
-    for key, today, meaning in (
+    for key, others, meaning in (
         (
             f"{mode}_own_attack",
-            "own_today_attack",
+            ("own_today_attack", "own_absent_minutes"),
             "本队首发进攻变化不直接影响本队进球"
             if expected
             else "本队缺阵的进攻分不会直接扣减本队进球",
         ),
         (
             f"{mode}_other_defense",
-            "other_today_defense",
+            ("other_today_defense", "other_absent_minutes"),
             "对手首发防守变化不直接影响本队进球"
             if expected
             else "对手缺阵的防守分不会直接增加本队进球",
         ),
     ):
-        if latest[key] == 0 and not latest.get(today, 0):
+        if latest[key] == 0 and not any(latest.get(name, 0) for name in others):
             yield f"最后一个月初联赛组 {key} 为 0，{meaning}。"
     yield ""
     yield "### 伤停带上减不带"
diff --git a/src/zucai/predict/goal_pricing/t164_expected_lineup.py b/src/zucai/predict/goal_pricing/t164_expected_lineup.py
index a462204..c486b3d 100644
--- a/src/zucai/predict/goal_pricing/t164_expected_lineup.py
+++ b/src/zucai/predict/goal_pricing/t164_expected_lineup.py
@@ -15,7 +15,11 @@ from scipy.special import expit
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing.absence_history import SIDES
 from zucai.predict.goal_pricing.same_level_form import competition_kind
-from zucai.predict.goal_pricing.t263_on_pitch import shape_evidence, video_evidence
+from zucai.predict.goal_pricing.t263_on_pitch import (
+    minutes_evidence,
+    shape_evidence,
+    video_evidence,
+)
 
 START = utc("2023-01-01T00:00:00Z")
 FEATURES = (
@@ -726,6 +730,7 @@ class ExpectedLineups:
                 **scores.evidence(team, xi, recent, usual),
                 **shape_evidence(recent),
                 **video_evidence(recent, scores.video_leagues),
+                **minutes_evidence(missing, recent),
             )
             if details:
                 self.pitch_receipts[squads.cutoff.isoformat()] = scores.receipt
diff --git a/src/zucai/predict/goal_pricing/t164_model.py b/src/zucai/predict/goal_pricing/t164_model.py
index 2845969..f9d0f2a 100644
--- a/src/zucai/predict/goal_pricing/t164_model.py
+++ b/src/zucai/predict/goal_pricing/t164_model.py
@@ -67,6 +67,7 @@ _EXTRA_VALUES = (
     "forwards",
     "cancelled_for",
     "cancelled_against",
+    "absent_minutes",
 )
 # Each entry reads one side's value: whose, which, and the sign that should raise own goals.
 _EXTRA_COLUMNS = {
@@ -83,6 +84,20 @@ _EXTRA_COLUMNS = {
         ("other", "forwards", 0),
     ),
     "video": (("own", "cancelled_for", 0), ("other", "cancelled_against", 0)),
+    "absent_minutes": (("own", "absent_minutes", -1), ("other", "absent_minutes", 1)),
+}
+_MINUTES = ("own_absent_minutes", "other_absent_minutes")
+# Who plays this match and who misses it. Cups, European and national matches with a
+# roster are far too few to learn it from, so they borrow what the leagues teach.
+_LEAGUE_TAUGHT = {
+    *_FULL_KNOWN,
+    *_FULL_LINEUP_KNOWN,
+    *_PERSONNEL_FIELDS["expected"],
+    *(
+        name + flag
+        for name in ("own_today_attack", "other_today_defense", *_MINUTES)
+        for flag in ("", "_known")
+    ),
 }
 
 
@@ -263,12 +278,13 @@ def _extra_values(slot, absences=True):
         names = _EXTRA_VALUES
         if not absences:
             names = (name.replace("today", "nominal") for name in names)
-        return [np.nan if values[name] is None else values[name] for name in names]
+        values = map(values.get, names)
+        return [np.nan if value is None else value for value in values]
     return [np.nan] * len(_EXTRA_VALUES) if values is None else values
 
 
-def _full_extra_columns(columns, own, other, *, guessed, absences):
-    """This match's eleven needs a guess; the last ten elevens and matches do not."""
+def _full_extra_columns(columns, own, other, *, guessed, absences, listed):
+    """This match's eleven needs a guess and its missing men a roster; the rest need neither."""
     sides = {
         who: dict(zip(_EXTRA_VALUES, _extra_values(slot, absences), strict=True))
         for who, slot in (("own", own), ("other", other))
@@ -277,11 +293,35 @@ def _full_extra_columns(columns, own, other, *, guessed, absences):
     for who, name, sign in columns:
         value = sides[who][name]
         known = bool(np.isfinite(value)) and (guessed or not name.startswith("today"))
+        known = known and (listed[who] or name != "absent_minutes")
         flags.append(float(known))
         (signed if sign else free).append((sign or 1) * float(value) if known else 0.0)
     return [*flags, *free], signed
 
 
+def _against_usual(trial, columns, usual=None):
+    """Every roster misses someone. Only more or fewer than the usual listed side says anything."""
+    fields = sum(_full_personnel_fields(trial), ())
+    columns = np.asarray(columns, dtype=float)
+    own, other = map(fields.index, _MINUTES)
+    own_known, other_known = (fields.index(f"{name}_known") for name in _MINUTES)
+    if usual is None:
+        listed = columns[:, own_known] == 1
+        usual = -float(columns[listed, own].mean()) if listed.any() else 0.0
+    columns[:, own] += usual * columns[:, own_known]
+    columns[:, other] -= usual * columns[:, other_known]
+    return columns, usual
+
+
+def _league_taught(trial):
+    """Places, counted from the last column, of the slopes the other half borrows."""
+    # Versions frozen before T263 go on learning each half alone.
+    if not trial.extras:
+        return []
+    fields = sum(_full_personnel_fields(trial), ())
+    return [i - len(fields) for i, name in enumerate(fields) if name in _LEAGUE_TAUGHT]
+
+
 def _full_personnel_columns(trial, counts, evidence, *, use_absences, disabled):
     mode = trial.personnel_mode
     absent = trial.use_absence_counts and use_absences and "absence_count" not in disabled
@@ -305,6 +345,10 @@ def _full_personnel_columns(trial, counts, evidence, *, use_absences, disabled):
                 other,
                 guessed=lineup and "weighted_absence" not in disabled,
                 absences=use_absences,
+                listed={
+                    who: use_absences and "weighted_absence" not in disabled and np.isfinite(count)
+                    for who, count in zip(("own", "other"), counts[i], strict=True)
+                },
             )
             rows.append(
                 [
@@ -408,6 +452,7 @@ class CandidateFold(FormCandidateFold):
         self.captured_training_only = captured_training_only
         self.personnel = personnel
         self._personnel_arrays = {}
+        self._usual_absent_minutes = {}
         self._training_player_absence_counts = {}
         self.personnel_cache_hits = 0
         self.personnel_cache_misses = 0
@@ -505,13 +550,16 @@ class CandidateFold(FormCandidateFold):
 
     def _personnel_columns(self, trial, row, at, evidence, *, use_absences, training=False):
         if self.full_profile:
-            return _full_personnel_columns(
+            columns = _full_personnel_columns(
                 trial,
                 _full_absence_counts(row, at, training=training),
                 evidence,
                 use_absences=use_absences,
                 disabled=self.disabled_features,
             )
+            if "absent_minutes" in trial.extras and not training:
+                columns, _ = _against_usual(trial, columns, self.usual_absent_minutes(trial))
+            return columns
         return _personnel_columns(
             trial.personnel_mode, _absence_values(row, at), evidence, use_absences=use_absences
         )
@@ -635,11 +683,20 @@ class CandidateFold(FormCandidateFold):
                         training=True,
                     )
                 )
+            if "absent_minutes" in trial.extras:
+                values, self._usual_absent_minutes[key] = _against_usual(trial, values)
             self._personnel_arrays[key] = np.asarray(values)
             if self.full_profile and trial.personnel_mode != "count":
                 self._training_player_absence_counts[key] = roster_counts
         return self._personnel_arrays[key]
 
+    def usual_absent_minutes(self, trial):
+        """What a listed side misses on average in the rows this fold learns from."""
+        self._training_personnel(trial)
+        return self._usual_absent_minutes[
+            trial.personnel_mode, trial.player_parameters, trial.use_absence_counts, trial.extras
+        ]
+
     def training_player_absence_counts(self, trial):
         """Return the counted roster sources for this fitted personnel configuration."""
         return self._training_player_absence_counts.get(
@@ -670,12 +727,20 @@ class CandidateFold(FormCandidateFold):
                 if self.full_profile
                 else _PERSONNEL_FIELDS[trial.personnel_mode]
             )
-            self._fit[trial] = {
-                domestic: _fit_correction(
-                    features[pick],
+            taught, fitted = _league_taught(trial), {}
+            for domestic, pick in ((True, league), (False, ~league)):
+                if not pick.any():
+                    continue
+                design, start = features[pick], offset[pick]
+                if borrows := bool(taught) and not domestic:
+                    lent = fitted[True].slopes[taught] if fitted else np.zeros(len(taught))
+                    start = start + design[:, taught] @ lent
+                    design[:, taught] = 0
+                fitted[domestic] = part = _fit_correction(
+                    design,
                     truth[pick],
                     weights[pick],
-                    offset[pick],
+                    start,
                     strength[pick],
                     shortages[pick],
                     variant=trial.former_variant,
@@ -684,9 +749,9 @@ class CandidateFold(FormCandidateFold):
                     form_columns=2 * ratio_count,
                     positive_tail=len(positive_personnel),
                 )
-                for domestic, pick in ((True, league), (False, ~league))
-                if pick.any()
-            }
+                if borrows:
+                    part.slopes[taught] = lent
+            self._fit[trial] = fitted
         return self._fit[trial]
 
     def _trial_receipt(self, trial, part):
@@ -699,7 +764,11 @@ class CandidateFold(FormCandidateFold):
             if self.full_profile
             else _PERSONNEL_FIELDS[trial.personnel_mode]
         )
+        usual = {}
+        if "absent_minutes" in trial.extras:
+            usual = {"usual_absent_minutes": self.usual_absent_minutes(trial)}
         return {
+            **usual,
             "baseline_offset_coefficient": int(trial.variant == "t164-b"),
             "form_ratios": {
                 name: part.slopes[width * i : width * (i + 1)].tolist()
@@ -741,6 +810,7 @@ class CandidateFold(FormCandidateFold):
             trial.personnel_mode == "expected",
             bool(trial.extras),
             "roster" in trial.extras,
+            "absent_minutes" in trial.extras,
         )
         if key not in self._target_inputs:
             rows = []
@@ -749,6 +819,10 @@ class CandidateFold(FormCandidateFold):
                 form = self._form_for(trial, row, at)
                 motive = self._motivation(row, at, key[3], form)
                 people = self._personnel(row, at, trial) if key[4] else {}
+                if trial.extras and not key[-1]:
+                    # The guess is shared. A version without this input shows what it always did.
+                    for slot in people.values():
+                        del slot["extras"]["absent_minutes"]
                 entry = {"form": form, "motivation": motive, "personnel": people}
                 if self.full_profile and all_evidence:
                     counts = _full_absence_counts(row, at, training=False)[0]
diff --git a/src/zucai/predict/goal_pricing/t164_selection.py b/src/zucai/predict/goal_pricing/t164_selection.py
index bcec68d..18a2194 100644
--- a/src/zucai/predict/goal_pricing/t164_selection.py
+++ b/src/zucai/predict/goal_pricing/t164_selection.py
@@ -33,7 +33,12 @@ AXES = (
 )
 # The owner asked for these inputs, so every trial starts with all of them. Each is then
 # taken out alone, and at last all together. An input stays unless that is clearly better.
-EXTRA_AXES = (*(("extras", (item,)) for item in EXTRAS), ("extras", EXTRAS))
+# The minutes of missing men sit that last round out: no roster in the selection window was
+# captured before kickoff, so what the others cost must not take these along.
+EXTRA_AXES = (
+    *(("extras", (item,)) for item in EXTRAS),
+    ("extras", tuple(item for item in EXTRAS if item != "absent_minutes")),
+)
 
 
 def assert_window(rows, start, end):
diff --git a/src/zucai/predict/goal_pricing/t182_selection_audit.py b/src/zucai/predict/goal_pricing/t182_selection_audit.py
index c35079c..793dafd 100644
--- a/src/zucai/predict/goal_pricing/t182_selection_audit.py
+++ b/src/zucai/predict/goal_pricing/t182_selection_audit.py
@@ -32,12 +32,14 @@ _MISSING_EVIDENCE = {
     "on_pitch": "缺至少三场看得清的首发，没法和近来比",
     "shape": "缺至少五场十一个人位置都全的首发",
     "video": "缺至少五场事件记录，或这个赛事没有录像裁判的记录",
+    "absent_minutes": "缺截点前已核对的赛前伤停名单，或最近十场里有上场时间的不到五场",
 }
 _EXTRA_LABELS = {
     "roster": "替补席和红牌停赛（只用来猜首发）",
     "on_pitch": "在场时进几个丢几个",
     "shape": "阵型变化",
     "video": "被录像裁判取消的进球",
+    "absent_minutes": "缺的人平时踢多少分钟",
 }
 
 
@@ -194,6 +196,7 @@ def _availability(target, inputs, training, neutral_venues):
         ),
         "shape": any(values.get("defenders") is not None for values in extras),
         "video": any(values.get("cancelled_for") is not None for values in extras),
+        "absent_minutes": any(values.get("absent_minutes") is not None for values in extras),
         "absence_count": any(slot["known"] for slot in inputs["absence"].values()),
         "weighted_absence": weighted
         or any(
diff --git a/src/zucai/predict/goal_pricing/t263_on_pitch.py b/src/zucai/predict/goal_pricing/t263_on_pitch.py
index bd888e8..d022151 100644
--- a/src/zucai/predict/goal_pricing/t263_on_pitch.py
+++ b/src/zucai/predict/goal_pricing/t263_on_pitch.py
@@ -322,6 +322,15 @@ def shape_evidence(recent):
     }
 
 
+def minutes_evidence(missing, recent):
+    """How many full matches of men the roster takes away, by their minutes in the last ten."""
+    rows = [game.minutes for game in recent if game.minutes]
+    if missing is None or len(rows) < TEAM_MATCHES:
+        return dict(absent_minutes=None)
+    minutes = fsum(min(played.get(player, 0), 90) for played in rows for player in set(missing))
+    return dict(absent_minutes=minutes / (90 * len(rows)))
+
+
 def video_evidence(recent, leagues):
     """Goals taken back per match, only where the competition is known to use a video referee."""
     rows = [
diff --git a/src/zucai/predict/goal_pricing/version_parameters.py b/src/zucai/predict/goal_pricing/version_parameters.py
index eaa0b01..d31790f 100644
--- a/src/zucai/predict/goal_pricing/version_parameters.py
+++ b/src/zucai/predict/goal_pricing/version_parameters.py
@@ -18,7 +18,7 @@ DIRECTORY = Path(__file__).resolve().parents[4] / "data/model"
 VERSION = re.compile(r"t164-(?:pre|v[1-9][0-9]*)")
 OWNER_PERSONNEL_MODE = "expected"
 # Inputs added by T263, always written in this order.
-EXTRAS = ("roster", "on_pitch", "shape", "video")
+EXTRAS = ("roster", "on_pitch", "shape", "video", "absent_minutes")
 TRIAL_FIELDS = {
     "variant",
     "shrinkage",
diff --git a/tests/test_t263_on_pitch.py b/tests/test_t263_on_pitch.py
index 8a087cc..3106eaa 100644
--- a/tests/test_t263_on_pitch.py
+++ b/tests/test_t263_on_pitch.py
@@ -385,8 +385,11 @@ def test_every_input_starts_in_and_leaves_only_when_clearly_better_without():
     assert kept == dict.fromkeys(selection.VARIANTS, EXTRAS)
     assert all(trial["config"]["extras"] == [*EXTRAS] for trial in rounds[0]["trials"])
     assert run({"shape": 0.0004})[0]["t164-b"] == EXTRAS
-    assert run({"shape": 0.0006})[0]["t164-b"] == ("roster", "on_pitch", "video")
-    assert run(dict.fromkeys(EXTRAS, 0.0004))[0]["t164-a"] == ()  # Together they cost enough.
+    kept = tuple(item for item in EXTRAS if item != "shape")
+    assert run({"shape": 0.0006})[0]["t164-b"] == kept
+    # Together the other four cost enough. The missing men's minutes only ever leave alone.
+    assert run(dict.fromkeys(EXTRAS, 0.0004))[0]["t164-a"] == ("absent_minutes",)
+    assert run({"absent_minutes": 0.0006})[0]["t164-b"] == EXTRAS[:-1]
     assert run(dict.fromkeys(EXTRAS, 0.01) | {"video": -0.01})[0]["t164-a"] == ("video",)
 
 
@@ -424,6 +427,8 @@ def test_columns_line_up_with_their_names_and_signed_signals_come_last():
         "other_recent_defense",
         "own_today_attack",
         "other_today_defense",
+        "own_absent_minutes",
+        "other_absent_minutes",
     )
     assert own["own_recent_attack"] == 1 and own["other_recent_defense"] == -20
     assert own["own_today_attack"] == 3
@@ -469,8 +474,9 @@ def test_comparison_takes_each_input_out_alone():
         on_pitch=(("roster", "on_pitch", "shape"), ("roster", "shape")),
         shape=(("roster", "shape"), ("roster",)),
         video=(("roster", "shape", "video"), ("roster", "shape")),
+        absent_minutes=(("roster", "shape", "absent_minutes"), ("roster", "shape")),
     )
-    assert [plan[item].enabled for item in EXTRAS] == [True, False, True, False]
+    assert [plan[item].enabled for item in EXTRAS] == [True, False, True, False, False]
 
 
 def test_this_match_is_compared_at_the_month_start_and_before_kickoff():
@@ -518,7 +524,9 @@ def test_this_match_is_compared_at_the_month_start_and_before_kickoff():
     free = engine.evidence(target, 1, at, None, None, squads, None, details=True)
     assert free["expected_lineup"]["starters"] == everyone
     assert free["extras"] == extras | nominal | dict(
-        today_attack=nominal["nominal_attack"], today_defense=nominal["nominal_defense"]
+        today_attack=nominal["nominal_attack"],
+        today_defense=nominal["nominal_defense"],
+        absent_minutes=None,
     )
     # Nobody left to guess: neither prediction has an eleven, so nothing is adjusted.
     stuck = engine.evidence(target, 1, at, [1], None, squads, None, details=True)
@@ -683,9 +691,9 @@ def test_health_report_lists_only_the_years_that_have_something():
 
     years = {"2022": dict(bench=0), "2024": dict(bench=2, event_pages=1, stitched=1)}
     receipt = dict(matches=1, stints=2, players=24)
-    text = "\n".join(
-        _added(dict(years=years, month_utc="2024-09-01T00:00:00+00:00", on_pitch=receipt))
-    )
+    listed = dict(sides=0, average=None)
+    added = dict(years=years, on_pitch=receipt, absent_minutes=listed)
+    text = "\n".join(_added(dict(added, month_utc="2024-09-01T00:00:00+00:00")))
     assert "2022" not in text and "| 2024 | 2 | 1 | 0 | 0 | 1 |" in text
     assert "2024-09 用的在场攻防分" in text
 
@@ -727,6 +735,7 @@ def test_added_inputs_leave_everything_else_of_a_fold_alone(injury_database):
         slots = fold.inputs(trial, targets)[0]["personnel"]
         for side in ("home", "away"):
             names = {*model._EXTRA_VALUES, "usual_matches", "nominal_attack", "nominal_defense"}
+            names -= {"absent_minutes"} - {*trial.extras}
             assert set(slots[side].pop("extras")) == names
         assert slots == plain
     readers = [
```

## 附四：第五样的新测试

`tests/test_t263_absent_minutes.py`（386 行，SHA-256 `569713b8e675b3a3ffcfd08b01ea414af4067837aeda8f5f5d952808eba8099c`）。全是合成的小库，不联网。

```python
"""T263-1, fifth input: the men a roster takes away, by the minutes they usually play."""

from types import SimpleNamespace

import numpy as np
import pytest

from test_injuries_storage import injury_database as injury_database
from test_t150_expected import _history
from test_t263_on_pitch import _match, _scores, _small_fold, _trial, _until_blocks
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_inputs
from zucai.predict.goal_pricing import t164_expected_lineup as expected
from zucai.predict.goal_pricing import t164_model as model
from zucai.predict.goal_pricing.t157_model import _fit_correction
from zucai.predict.goal_pricing.t263_on_pitch import minutes_evidence
from zucai.predict.goal_pricing.version_parameters import EXTRAS

NOW = utc("2025-03-01T00:00:00Z")
FOUR = "roster", "on_pitch", "shape", "video"
TAUGHT = {
    "absence_own_known",
    "absence_other_known",
    "lineup_own_known",
    "lineup_other_known",
    "expected_own_attack",
    "expected_other_defense",
    "own_today_attack_known",
    "other_today_defense_known",
    "own_today_attack",
    "other_today_defense",
    "own_absent_minutes_known",
    "other_absent_minutes_known",
    "own_absent_minutes",
    "other_absent_minutes",
}


def _missing(men, games):
    recent = [SimpleNamespace(minutes=minutes) for minutes in games]
    return minutes_evidence(men, recent)["absent_minutes"]


def test_a_regular_weighs_more_than_a_substitute_and_both_count():
    games = [{1: 90, 2: 90, 14: 20 * (i % 2)} for i in range(10)]
    assert _missing([1], games) == 1
    assert _missing([14], games) == pytest.approx(100 / 900)
    assert _missing([1, 2, 14], games) == pytest.approx(2 + 100 / 900)
    assert _missing([1, 1], games) == 1
    assert _missing([], games) == _missing([99], games) == 0
    assert _missing([1], [{1: 120}] * 10) == 1  # Extra time makes nobody more than one man.


def test_minutes_need_a_roster_and_five_matches_with_minutes():
    assert _missing(None, [{1: 90}] * 10) is None
    assert _missing([1], [{1: 90}] * 4) is None
    assert _missing([1], [{1: 90}] * 4 + [{}] * 6) is None
    assert _missing([1], [{1: 90}] * 5 + [{}] * 5) == 1  # An empty page is not a match he missed.
    assert _missing([1], [{1: 90}] * 5 + [{2: 90}] * 5) == 0.5


def _evidence(missing, **changes):
    from zucai.predict.goal_pricing.t164_players import _Squads

    engine, target, positions = _history(**changes)
    at, scores = target["kickoff_utc"], _scores()
    engine.pitch = SimpleNamespace(clocks=lambda members: [], page=lambda members, when: None)
    engine.scores_at, engine.pitch_receipts = lambda when: scores, {}
    skills = {p: (0, 0) for p in positions}
    squads = _Squads(
        skills, {1: ()}, expected.month_of(at), 180, 10, rosters={}, player_positions=positions
    )
    slot = engine.evidence(target, 1, at, missing, None, squads, None, details=False)
    return slot["extras"]["absent_minutes"]


def test_the_ten_matches_before_this_one_say_who_plays():
    # In those ten man 11 started seven times and came on for twenty minutes three times.
    assert _evidence([1, 11]) == pytest.approx(1 + (7 * 90 + 3 * 20) / 900)
    assert _evidence([]) == 0 and _evidence(None) is None
    # Men 2 and 3 sit out this very match. Nobody knows that before kickoff.
    assert _evidence([2, 3], change=True) == _evidence([2, 3]) == 2


def _slot(minutes):
    return dict(extras=dict(absent_minutes=minutes))


def _rows(trial, home, away, counts=((1, 1), (1, 1)), **kwargs):
    options = dict(use_absences=True, disabled=set()) | kwargs
    sides = dict(home=_slot(home), away=_slot(away))
    return model._full_personnel_columns(trial, counts, sides, **options)


def _named(trial, rows):
    names = [f"{who}_absent_minutes{flag}" for who in ("own", "other") for flag in ("_known", "")]
    fields = sum(model._full_personnel_fields(trial), ())
    return [[row[fields.index(name)] for name in names] for row in rows]


def test_columns_can_only_cost_own_goals_and_add_the_opponents():
    trial = _trial()
    # The last columns are the ones whose slopes cannot go below 0.
    assert model._full_personnel_fields(trial)[1][-2:] == model._MINUTES
    assert _named(trial, _rows(trial, 2.0, 0.5)) == [[1, -2, 1, 0.5], [1, -0.5, 1, 2]]
    nobody = [[0, 0, 0, 0]] * 2
    assert _named(trial, _rows(trial, None, None)) == nobody
    unlisted = ((np.nan, 1), (1, np.nan))
    assert _named(trial, _rows(trial, 2.0, 0.5, unlisted)) == [[0, 0, 1, 0.5], [1, -0.5, 0, 0]]
    assert _named(trial, _rows(trial, 2.0, 0.5, use_absences=False)) == nobody
    assert _named(trial, _rows(trial, 2.0, 0.5, disabled={"weighted_absence"})) == nobody
    # Listed and nobody missing is known, and is not the same as no roster.
    assert _named(trial, _rows(trial, 0.0, None)) == [[1, 0, 0, 0], [0, 0, 1, 0]]


@pytest.fixture
def listed_fold(monkeypatch):
    """Two training matches with rosters, one without, and everything else left out."""
    rosters = {"a": (2.0, 0.5), "b": (1.0, None), "c": (None, None)}

    def counts(row, at, *, training):
        home, away = (np.nan if n is None else 1 for n in rosters.get(row["match_id"], (1, 1)))
        return np.array([[home, away], [away, home]])

    def evidence(trial, row, at):
        return dict(zip(("home", "away"), map(_slot, rosters[row["match_id"]]), strict=True))

    monkeypatch.setattr(model, "_full_absence_counts", counts)
    fold = object.__new__(model.CandidateFold)
    fold.full_profile, fold.disabled_features, fold.cutoff = True, set(), NOW
    fold.personnel = SimpleNamespace(first_strength_cutoff=utc("2023-01-01T00:00:00Z"))
    fold.rows = [dict(match_id=key, kickoff_utc=utc("2024-05-01T00:00:00Z")) for key in rosters]
    fold._personnel_arrays, fold._usual_absent_minutes = {}, {}
    fold._training_player_absence_counts, fold._training_evidence = {}, evidence
    return fold


def test_only_more_or_fewer_than_the_usual_training_side_counts(listed_fold):
    fold, trial, usual = listed_fold, _trial(), 3.5 / 3
    kept = _named(trial, fold._training_personnel(trial))
    expected_rows = [
        [1, usual - 2, 1, 0.5 - usual],
        [1, usual - 0.5, 1, 2 - usual],
        [1, usual - 1, 0, 0],
        [0, 0, 1, 1 - usual],
        [0, 0, 0, 0],
        [0, 0, 0, 0],
    ]
    np.testing.assert_allclose(kept, expected_rows)
    assert fold.usual_absent_minutes(trial) == pytest.approx(usual)
    # The next matches are held against the same number, however many they miss themselves.
    for missing in (4.0, 0.0):
        sides = dict(home=_slot(missing), away=_slot(None))
        rows = fold._personnel_columns(trial, dict(match_id="x"), NOW, sides, use_absences=True)
        np.testing.assert_allclose(_named(trial, rows)[0], [1, usual - missing, 0, 0])
        assert fold.usual_absent_minutes(trial) == pytest.approx(usual)
    fold.rows = fold.rows[2:]
    fold._personnel_arrays.clear()
    assert fold.usual_absent_minutes(trial) == 0  # Nobody listed yet.


def _learning_fold(trial, league, seed=1):
    """Leagues and the others live by opposite rules, so nobody can mistake whose were learned."""
    fields = sum(model._full_personnel_fields(trial), ())
    n, rng = len(league), np.random.default_rng(seed)
    people = rng.normal(size=(n, len(fields)))
    slopes = {
        True: [0.12 if name in TAUGHT else 0.05 for name in fields],
        False: [0.24 if name in TAUGHT else 0.15 for name in fields],
    }
    change = np.where(league, people @ slopes[True], people @ slopes[False])
    truth = rng.poisson(np.exp(0.2 + change)).astype(float)
    ratios = 2 * len(model.WINDOWS) * len(trial.families)
    zero = np.zeros(n)
    fold = object.__new__(model.CandidateFold)
    fold.full_profile, fold._fit = True, {}
    fold._training_form = lambda trial: (np.zeros((n, 2 * ratios)), zero, league, zero)
    fold._training_context = lambda stage, references: np.zeros((n, 0))
    fold._training_personnel = lambda trial: people
    fold._training_baseline = lambda: (zero, zero, zero + 0.2, zero + 1, truth)
    key = trial.personnel_mode, trial.player_parameters, trial.use_absence_counts, trial.extras
    fold._usual_absent_minutes = {key: 0.97}

    def alone(pick, offset=0.0, columns=slice(0, 0)):
        design = np.column_stack((np.zeros((n, 2 * ratios)), people))[pick]
        design[:, columns] = 0
        options = dict(variant=trial.former_variant, league=bool(league[pick].all()))
        options |= dict(ratio_columns=ratios, form_columns=2 * ratios)
        tail = len(model._full_personnel_fields(trial)[1])
        start, ones, none = 0.2 + offset, zero[pick] + 1, zero[pick]
        start = start + none
        return _fit_correction(
            design, truth[pick], ones, start, none, none, positive_tail=tail, **options
        )

    return fold, people, alone


def _same(one, other):
    np.testing.assert_array_equal(one.slopes, other.slopes)
    assert (one.intercept, one.reference) == (other.intercept, other.reference)


@pytest.mark.parametrize("extras", [EXTRAS, FOUR, ("shape",)])
def test_the_other_half_borrows_what_leagues_learn_about_who_plays(extras):
    trial, league = _trial(extras), np.arange(6000) % 2 == 0
    fields = sum(model._full_personnel_fields(trial), ())
    places, taught = model._league_taught(trial), TAUGHT & {*fields}
    assert {fields[i] for i in places} == taught and len(places) == len(taught) >= 6
    fold, people, alone = _learning_fold(trial, league)
    leagues, others = fold.fit(trial)[True], fold.fit(trial)[False]
    _same(leagues, alone(league))
    lent = leagues.slopes[places]
    assert lent.min() > 0.05
    np.testing.assert_array_equal(others.slopes[places], lent)
    # Its own columns it still learns itself, from what the borrowed ones leave over.
    rest = alone(~league, people[~league][:, places] @ lent, places)
    own = np.setdiff1d(np.arange(len(others.slopes)), np.array(places) + len(others.slopes))
    np.testing.assert_array_equal(others.slopes[own], rest.slopes[own])
    assert others.intercept == rest.intercept
    # Twice what the leagues say would fit these rows better. They are not asked.
    assert alone(~league).slopes[places].mean() > 1.5 * lent.mean()
    receipt = fold.coefficients(trial)
    for name, value in zip((fields[i] for i in places), lent, strict=True):
        assert receipt["nonleague"]["personnel"][name] == value
    usual = {part.get("usual_absent_minutes") for part in receipt.values()}
    assert usual == ({0.97} if extras == EXTRAS else {None})


def test_without_any_league_row_the_borrowed_columns_say_nothing():
    trial = _trial()
    fold, _, _ = _learning_fold(trial, np.zeros(600, dtype=bool))
    fitted = fold.fit(trial)
    assert fitted.keys() == {False}
    assert not fitted[False].slopes[model._league_taught(trial)].any()
    assert fitted[False].slopes.any()


def test_versions_frozen_before_these_inputs_learn_each_half_alone():
    trial, league = _trial(()), np.arange(2000) % 2 == 0
    fold, _, alone = _learning_fold(trial, league)
    assert not model._league_taught(trial)
    _same(fold.fit(trial)[True], alone(league))
    _same(fold.fit(trial)[False], alone(~league))
    assert "usual_absent_minutes" not in fold.coefficients(trial)["league"]


def test_versions_without_this_input_never_mention_it(injury_database):
    context, target = _small_fold(injury_database)
    fold, targets = context.fold, [target]
    five, four = (fold.inputs(_trial(extras), targets)[0] for extras in (EXTRAS, FOUR))
    for side in ("home", "away"):
        assert "absent_minutes" not in four["personnel"][side]["extras"]
        del five["personnel"][side]["extras"]["absent_minutes"]
    assert five == four
    for extras in (EXTRAS, FOUR):
        said = fold.predict(_trial(extras), targets)[0]["t164_fit"]
        assert ("usual_absent_minutes" in said) == (extras == EXTRAS)


def test_report_says_where_the_minutes_were_known():
    from zucai.predict.goal_pricing.t182_selection_audit import (
        _EXTRA_LABELS,
        _MISSING_EVIDENCE,
        _availability,
    )

    assert tuple(_EXTRA_LABELS) == EXTRAS and _EXTRA_LABELS.keys() <= _MISSING_EVIDENCE.keys()
    target, venues = dict(home_id=1, away_id=2), SimpleNamespace(classify=lambda row: None)
    rest = dict(motivation={}, absence={}, form=dict.fromkeys(("home", "away"), dict(windows={})))
    for minutes, known in ((0.0, True), (1.2, True), (None, False)):
        inputs = dict(rest, personnel=dict(home={}, away=_slot(minutes)))
        found = _availability(target, inputs, (set(), set(), set(), set()), venues)
        assert found["absent_minutes"] is known


def test_health_check_counts_listed_sides_and_whom_they_miss(monkeypatch):
    from zucai.predict.goal_pricing.health_report import _added

    recent = {
        "a": [SimpleNamespace(minutes={1: 90})] * 10,
        "b": [SimpleNamespace(minutes={1: 90})] * 4,
    }
    rosters, asked = {"x": ((1,), (1,)), "y": ((), None)}, []

    def recall(team, at):
        asked.append((team, at))
        return recent[team]

    monkeypatch.setattr(health_inputs, "ExpectedLineups", lambda *_: SimpleNamespace(recent=recall))
    source = SimpleNamespace(training_players=lambda row, at: (rosters[row["match_id"]], {}))
    players = SimpleNamespace(_absences=source)
    rows = [
        dict(match_id="x", home_id="a", away_id="b", kickoff_utc=1),
        dict(match_id="y", home_id="a", away_id="a", kickoff_utc=2),
    ]
    found = health_inputs._absent_minutes(players, rows, NOW)
    assert found == dict(sides=2, average=0.5) and asked == [("a", 1), ("b", 1), ("a", 2)]
    assert health_inputs._absent_minutes(players, [], NOW) == dict(sides=0, average=None)
    added = dict(years={}, month_utc="2025-03", on_pitch={}, absent_minutes=found)
    assert _added(added)[-1].endswith(" 2 队次，平均缺 0.50 个踢满的人。")


def test_health_check_reads_the_rosters_it_counts(injury_database, tmp_path, monkeypatch):
    from test_injuries_storage import document, ingest
    from test_t185_health_check import _past_players, _run, _seal

    _past_players(injury_database)
    listed = document()
    listed.update(response=listed["response"][:1], results=1)
    listed["response"][0]["fixture"] = dict(id=103, date="2024-08-20T12:00:00Z")
    ingest(injury_database, data=listed, captured="2024-08-20T10:00:00Z")
    _seal(injury_database)
    found, read = dict(sides=3, average=1.25), []

    def count(players, rows, cutoff):
        read.extend(players._absences.indices)
        return found

    monkeypatch.setattr(health_inputs, "_absent_minutes", count)
    assert _run(injury_database, tmp_path)["added_inputs"]["absent_minutes"] == found
    report = (tmp_path / "health.md").read_text(encoding="utf-8")
    assert read and "3 队次，平均缺 1.25 个踢满的人" in report


def test_absences_are_not_called_idle_when_only_the_minutes_move_a_prediction():
    from test_t150_absences import _example, _fit
    from zucai.digest_absences import _expected_note
    from zucai.predict.goal_pricing.t150_absences import check_strength

    sample = _example()
    sample["sides"]["home"]["with_absences"] += 1e-12
    idle = dict.fromkeys(name for name in TAUGHT if not name.endswith("_known"))
    idle = dict.fromkeys(idle, 0)
    with pytest.raises(ValueError, match="联赛组"):
        check_strength(dict(_fit(), personnel=dict(league=idle)), sample)
    assert "力度是 0" in _expected_note(_match(0.2, 0.2, (0.1, 0.1), **idle))
    for name, silent, said in (
        ("own_absent_minutes", "expected_own_attack 为 0", "expected_other_defense 为 0"),
        ("other_absent_minutes", "expected_other_defense 为 0", "expected_own_attack 为 0"),
    ):
        weights = idle | {name: 0.01}
        fitted = dict(_fit(), personnel=dict(league=weights))
        check_strength(fitted, sample)
        assert "力度是 0" not in _expected_note(_match(0.2, 0.2, (0.1, 0.1), **weights))
        example = dict(sample, configuration=dict(personnel_mode="expected"))
        text = "".join(_until_blocks(dict(example=example, quality={}, monthly=[fitted])))
        assert silent not in text and said in text


@pytest.mark.parametrize(
    "missing,weights,text",
    [
        (2.5, (0.1, 0.1, 0.02, 0.04), "，比平时弱"),  # The eleven looks stronger. Many are missing.
        (0.0, (0.1, 0.1, 0.02, 0.04), "，比平时强"),
        (2.5, (0.1, 0.1, 0.0, 0.04), "，进攻比平时强、防守比平时弱"),
        (2.5, (0.1, 0.1, 0.0, 0.0), "，比平时强"),
        (None, (0.1, 0.1, 0.02, 0.04), "，比平时强"),
        (1.0, (0.0, 0.0, 0.02, 0.04), "，和平时一样"),
    ],
)
@pytest.mark.parametrize("today", [True, False])
def test_daily_note_weighs_the_missing_men_too(missing, weights, text, today):
    from zucai.digest_absences import _expected_note

    names = "expected_own_attack", "expected_other_defense", *model._MINUTES
    weights = dict(zip(names, weights, strict=True))
    if today:
        weights |= dict(own_today_attack=0, other_today_defense=0)
    match = _match(0.05, 0.05, (0.3, 0.3), **weights)
    match["t164_fit"]["usual_absent_minutes"] = 1.0
    match["t164_inputs"]["personnel"]["home"]["extras"]["absent_minutes"] = missing
    assert text in _expected_note(match)


@pytest.mark.parametrize(
    "missing,text", [(1.5, "只按缺的人平时踢多少时间计入"), (None, "缺阵没有计入")]
)
def test_daily_note_says_when_only_the_minutes_count(missing, text):
    from zucai.digest_absences import _expected_note

    match = _match(None, None, (None, None), own_absent_minutes=0.02, other_absent_minutes=0.04)
    slot = match["t164_inputs"]["personnel"]["home"]
    slot["expected_lineup"]["reason"] = "看得清的场不足"
    slot["extras"]["absent_minutes"] = missing
    assert f"不足 3 场），{text}" in _expected_note(match)
```
