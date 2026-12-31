# T263-2 新模型加转会：谁走了、谁来了；走了的人不再猜他首发

## 来源

- 母单 [T263](T263-in-store-inputs-for-new-model.md) 那八样里的一样。所有者 12-26 02:18：「只要数据是正确的，没有问题的，我缺的字段，缺的东西都给我放进去新模型」；12-28 21:18：「行，开工。告诉经理跟审查。」（八样这一版都加，大考一起考；只是开工，不含合并、安装、上线、花钱）。
- 按 12-30 17:45 的规矩：单子写好、看过、进了主干，任务表直接挂「能」。
- 停着的 #388（T170）做过一版。只搬「走了谁、来了谁」和「走了的人不再猜他首发」；它的「变动以前的比赛再降一档」不要（T170 开头写过：在选参窗口上量过，带折扣的更差）。

**它帮我们比赔率多知道什么**：窗口刚关的那几周，谁走了、谁来了、他在老东家踢多少，赛果里还看不出来。库里存着 44 万条转会，模型一条都没读过。

## 大白话

1. **现在吃两处亏。**
   - 猜首发的时候，还在猜已经转走的人。2024 年 8 月到 2025 年 7 月的 16,694 队次里，有 1,144 队次猜进了开球前就转走的人，一共 2,608 人次。
   - 模型不知道这队少了谁、多了谁，只能等赛果慢慢显出来。
2. **做两样。**
   - 走了的人，不再猜他首发，也不再当他是「缺的人」。
   - 另给模型两个数：**走了几个踢满的人、来了几个踢满的人。** 走的人，按他最近十场在这队踢几成算；来的人，按他转会以前在老东家最近十场踢几成算，减掉他在新东家已经踢到的。
3. **长什么样**（老比赛，程序算的）：

   | 比赛 | 走了 | 来了 |
   |---|---|---|
   | 英超 2025-01-25 曼城主场对切尔西 | 0.40：K. Walker | 2.70：Omar Marmoush 0.80、A. Khusanov 0.57、Vitor Nunes 1.00、C. Echeverri 0.33 |
   | 德甲 2025-01-26 法兰克福客场对霍芬海姆 | 0.80：Omar Marmoush | 0.15：E. Wahi |
   | 意甲 2024-08-18 博洛尼亚主场对乌迪内斯 | 2.60：A. Saelemaekers、J. Zirkzee、R. Calafiori、V. Kristiansen | 2.64：Juan Miranda、M. Erlić、K. Bonifazi、T. Dallinga |

4. **只看最近半年的比赛。** 半年以前谁在踢，说不了现在的事：照程序的学法，不设这条线，这两个数看不出用处；设了半年，才显出来。线是量过几种以后挑的（四个月到八个月都行，不是碰巧一个尖），最后留不留由大考说了算。
5. **好处照实说：小。** 两万一千场老比赛上，每一百场的损失少 0.025（胜平负）、0.040（比分），这是没带 T263-1 那五样时量的，叠在一起还值多少没量；有一边走或来两个以上的那 3,368 场，少 0.143、0.192。猜首发从平均猜对 8.16 个变成 8.20 个，隔了二十五天以上的头一场从 6.14 变成 6.49。
6. **每天的预测一个数不变**，只有新模型读。不发新的请求，不花钱，程序能整个退掉。
7. 只认接口给的人和队的编号，不看人名、队名。赔率、身价一样都不碰。

## 怎么交

- 接在 T263-1（#609）后面，等它进主干。同一个窗口做最顺手（Football 开发1.1）。
- 分支 `codex/T263-2-transfers`；PR 标题 `【AI交接】T263-2: 新模型加转会`。一个 PR。
- 不动 `data/`、不动工作流、不改表，每天的预测不变：审过、核对窗口写了「可以合并、每天的预测没变」，DeepSeek 自己合。
- 每天那条路会多取一份转会名单（33 MB 的长期附件，不是接口请求），所以合并以后跑一班 `operation=predict`，另要一次试算（`operation=trial`，`{"version":"t164-pre"}`）；能和别的单子共用。
- 能整个退：新文件一个，别的都是加开关；没有哪份存档会因为它变样子。
- **要在大考试跑（T245 验收丁）以前装好**，试跑和真跑之间不动。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（Claude 12-31 拿参考程序一张一张叠过）：
   - T237-4 甲：`cloud_predict.py` 的 `_goal_pricing_technical_source` 两处（一行 `import`、清单里一行），两边都留。
   - T263-1、T269、T264（#609、#610、#599）：附二、附三就是叠在这三张上面打的。
   - T277、T275：没有新的撞处；它们和 T263-1 本来就撞的几处，两边都留。
   - T259 也改 `t164_context.py`、`t164_model.py`、`t164_replay.py`，没叠；谁后合并，谁先把主干合进来，两边都留。
2. **数法**：「队次」是一场两队各算一次。「几个踢满的人」：一个人在那几场里一共踢的分钟，除以 90 × 场数，几个人加起来。损失都是每一百场的，负数是变准，方括号是 95% 的范围。
3. **实现者拿不拿得到数据**：附三的测试全是现造的小名单，不用真数据。整库的数由核对窗口核。Codex 手上那份库旁边没有转会名单也不要紧，体检会写「转会没数」。

## 现状

程序：主干 `70830dd6`。数据：数据分支 12-11 那份还原的完整技术库（比赛到 12-10 前后），断网、只读，Claude 数的。

1. **转会名单**（`player_transfers`，T141）：440,301 条、130,007 个人。来源是接口的球队转会页，每队每七天重问一次。一条写着哪个人、哪天、从哪支队（接口编号）、到哪支队、什么时候起算知道。
   - 日期可疑的、两头是同一支队的不能用，剩 435,304 条。没写从哪来的 4,458 条，没写到哪去的 9,334 条。
   - 什么时候起算知道：回头补的 440,038 条记成转会的第二天零点；平常采到的 263 条记成采到那一刻。
2. **名单不在库里，在长期附件里**：`state/stats_people_rows_manifest.json` 写着是哪一份、多大、指纹。最新那份 440,604 条、32,804,218 字节。每天出预测、大考还原，现在都不取它。
3. **`predict/` 下面没有一个文件读人员表**，有一条测试守着（`tests/test_t155_people_identity.py` 的 `test_predictions_do_not_read_people_projections`）。
4. **接口编号**：首发页里 `role` 是 `team` 的那几行，写着这支队在库里的编号和接口编号。库里有的球队，一支只对一个接口编号；倒过来有 221 个接口编号对着库里两支队（同一家俱乐部存成两支）。
5. **转会页问没问到**：2025 年 8 月以前的 46,896 队次里，问到的 39,949；问过、页是空的 2,639（多是国家队）；没问过、但在别人的转会里出现过的 3,982；都没有的 325（还有 1 队次连接口编号都没有）。

## 范围

附二是 Claude 写好、试过的参考程序，附三是测试。照着做，写法可以改；改了哪里、为什么，PR 里写明。

### 1. 名单怎么读（新文件 `t263_transfers.py`）

- `predict/` 下面只许这一个文件碰人员表。照清单上的指纹核过再读；指纹不对、缺文件，报 `TransfersMissing`。
- 可疑日期的、两头同一支队的不要。没写从哪来、没写到哪去的留着。
- 一个人同一天的几条并成一次：同一天进了又出的那支队，是路过，不算。写着去了两支队的，只算他离开了，不算他到了哪支。
- 每一问都带时刻，只用那个时刻以前已经知道的。`truncated(截点)` 单独把以后的删掉，给大考查偷看用。

### 2. 谁算「走了」（`gone`）

- 他在本队最近十场的名单上（首发、替补、上过场都算）；从最后一次在名单上那天起，有一条开球以前就知道的、**从本队这个编号**转出去的记录；后来没有转回来。
- 去了哪里没写，也算走了。
- 走了的人：不进猜首发的候选；教程序怎么猜的老比赛也一样拿掉；「缺的人平时踢多少」里不算他；不算「伤愈回来」。

### 3. 走了几个、来了几个（`evidence`）

- 先要有数可算：转会名单里（那一刻以前）出现过这支队，并且**最近半年**本队有三场以上看得清首发。不够就是「不知道」，不是 0。
- **走了几个踢满的人**：走了的人，各自在这几场里踢了几成（没有球员页的那一场，首发按 90 分钟算），加起来。
- **来了几个踢满的人**：从这几场最早那一场的当天起转来的人，按他转会那天以前半年、老东家最近十场里踢了几成，减去他在本队这几场已经踢的，不到 0 算 0，加起来。老东家在库里存成两支队的，两支的比赛合起来看。老东家没有三场看得清的，这个人记成「不知道」，不加。
- 今天在缺阵名单上的新人，不算「来了」。「不带缺阵」的那一份预测要读另一个数（`nominal_joined_minutes`，把他算上），这样两边都没有名单的比赛，两份预测还是一个数不差。

### 4. 放进模型（`t164_model.py`）

- 四列，每列另带一个「知不知道」的记号：本队走的（只许让自己少进）、对手走的（只许让自己多进）、本队来的（多进）、对手来的（少进）。
- 联赛、非联赛各学各的，不照抄联赛那一半的系数：这四列在杯赛、欧战里有数的场次够多，自己学得出来（附一）。

### 5. 插口和挑参数

- `EXTRAS` 最后加一样 `transfers`，次序变成 `("roster", "on_pitch", "shape", "video", "absent_minutes", "transfers")`。不带它的版本，写出来的文件、算出来的数和今天一个字节不差，也不去开那份名单。
- 挑参数多一轮：单独拿掉它。最后「一起拿掉」那一轮跟着变成五样（「缺的人平时踢多少」照旧不跟着拿）。规矩不变：拿掉以后好出 0.0005 以上才拿掉。

### 6. 名单怎么送到

- **每天出预测**：`_goal_pricing_technical_source` 把清单放到预测读库的那个目录；技术库还原好、回执写完以后，另开一个进程把名单取下来、核指纹、放到库旁边，自己限 3 分钟。**取不下来、卡住，都只记一行日志**：技术库照用，不用它的版本照旧出。（不能在还原技术库的那个进程里取：它一共只有 20 分钟，名单下到一半不回话，时间到了连还原好的技术库一起作废，当天只能退到老模型。）
- **正式模型要是用了它、名单却没有**：报 `goal_pricing_transfers_missing`，照现有的路由上一任顶班，日报写「转会名单没有还原」。
- **大考**（T245 的还原和十台机器）：名单和清单一起进还原底账，记指纹。存档里有清单却取不下来，停，不许不声不响地少一样。
- 回执、每天的附件写清用的是哪一份名单（指纹、条数）。

### 7. 报告、日报、体检

- 大考报告「各项资料用／不用」那张表多一行「谁转走了、谁转来了」。
- 日报那句「比平时弱／强」：带缺阵的那一份里，新人在缺阵名单上会少算，所以算力度时把「来的」那两列也加进去。换上新模型以前，日报一个字不变。
- 体检第 10 节末尾多一张表：每年有数的队次、平均走了几个、来了几个踢满的人。没有名单就写「转会没数」和为什么。

### 8. 文档

- `docs/ARCHITECTURE.md`：T141 那一节补一句谁在读它；「T164 完整版模型」里 T263-1 那一段后面，写清怎么认、怎么算、放在哪一格、名单怎么送到。
- `docs/DATA_SOURCES.md`：T140 那一节补一句，转会名单从这一版起进新模型。

## 不做

- 不动正式模型、不动每天的预测、不动日报的版式；不改表、不改采集、不发新的请求。
- 不把新来的人放进猜首发的候选；不按老东家的联赛高低打折；不看身价、转会费、租借还是买断。
- 不凭人名、队名对人对队。
- 不碰赔率；不用开球以后才知道的转会；不看这样东西在选参、留出、全新三段比赛上准不准。
- 不动 #388。T263-2 交审以后，请所有者定它关不关。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 附三的测试全过；全量测试、`ruff check`、`ruff format --check` 过。
2. 老测试只改七份：`test_t155_people_identity.py`（只放行 `t263_transfers.py` 这一个文件）、`test_t164_daily.py`（带六样的那个版本要有名单）、`test_t245_full_replay.py`（小样旁边放一份名单）、`test_t263_absent_minutes.py`、`test_t263_on_pitch.py`（多一样以后，次序、列名、轮次跟着变）、`test_t1646_audit_copy_consumers.py`（多抄一份名单的清单）、`test_t149_formal_execution.py`（多一种「名单没有还原」的原因）。别的要动，逐条写明为什么。
3. 不带 `transfers` 的版本和改以前逐字节相同，也不打开名单（附三 `test_only_a_version_that_reads_transfers_opens_the_list`）。
4. 走了的人：候选里没有他、教的时候也没有他、「缺的人平时踢多少」里不算他、不算伤愈（`test_departed_men_are_neither_guessed_nor_missed`、`test_the_guess_is_taught_with_the_same_men_it_is_made_from`）。
5. 截点以后才知道的转会，删掉和不删掉，答出来的一样（`test_the_past_answers_the_same_without_what_came_later`）。
6. 名单取不下来：每天那条路照旧出、记一行日志，卡住超时也一样（`test_a_list_that_hangs_costs_the_day_only_the_list`）；大考停下来；用它的正式版本交给上一任（附三各有一条）。

### 乙、整库（核对窗口合并前做，断网；写明用的是哪一份库、名单的指纹）

1. `t148-v1`、`t164-pre` 改前改后逐字节一样。
2. 整库上，完整版带六样走一周（周一截点，跨一次月）：不报错；报用时、程序和整机最高占多少内存。**整机超过 14 GB 就停，告诉 Claude。** 不看、不报准不准。
3. 同一周走两遍，逐字节一样（两遍用同样的线程数）。
4. 体检改前改后 `--compare`：只多第 10 节末尾那张表，别的一个数不变。那张表和 Claude 的对一下（12-11 那份库；改过规矩以后别的库数会不一样，写明是哪一份）：

   | UTC 年 | 队次 | 平均走了几个踢满的人 | 平均来了几个踢满的人 |
   |---|---:|---:|---:|
   | 2023 | 10,064 | 0.12 | 0.09 |
   | 2024 | 16,933 | 0.44 | 0.39 |
   | 2025 | 17,543 | 0.52 | 0.44 |
   | 2026 | 14,885 | 0.62 | 0.50 |

5. 大白话第 3 条那三场，程序认的人和数对得上。

### 丙、合并以后（Claude 收）

- 确认班成功；正式模型的版本、参数指纹不变，和上一班同场比没有因为这张单变的。
- 日志里没有「转会名单没有还原」；多取的那一份花了多少秒，贴数（资源记录里「转会名单」那一行）。
- 试算 `t164-pre` 和核对窗口合并前算的一样。回执。

### 丁、大考

- 试跑里带着六样走通；还原底账里有名单的指纹，十台机器读的是同一份。
- 报告「谁转走了、谁转来了」那一行照实讲给所有者。
- 挑参数那一段多两个候选，推多一个小时出头（T245 量过：两个候选一周约八十秒、约四十九周）。试跑量完再看要不要加棒。

## 以后要补（为赶进度先放下的）

- **新来的人没放进猜首发的候选**，他头几场只算进「来了几个」。粗试过，放进去平均只多猜中 0.007 个，先不做。
- **不看老东家在哪一级踢**：从低级别联赛回来的、租借期满的，照他在那边踢几成全数算。赛季头几场「来了」会偏大（2024-08-17 西汉姆联算出来 5.81 个）。等各国联赛的老比赛补齐（T197-2），联赛高低量得准了，再打折。
- **没问过转会页的俱乐部**（3,982 队次），走的、来的都只数得到一部分。
- **猜不出首发的队次多了一点**：拿掉走了的人以后，候选里凑不齐十个外场球员的，16,845 队次里有 151 队次，算「猜不出」，走原来的老办法。
- **大考里知道得比平时早**：老转会是回头补的，记成转会第二天就知道；平时一队七天才问一次。按晚七天知道算，猜首发从 8.157 变成 8.196（猜得出的是 16,710 队次，比附一那张表多 16 个，所以头一个数不是 8.160），还是比不看转会强；「走、来」那四列没有按晚七天量过。
- **半年这条线是看过几种写法以后挑的**，挑的时候用的也是下面那两万一千场，好处可能说大了一点。大考那一轮单独拿掉它，才是真考。
- 日报不写谁走了、谁来了。换上新模型以后，看得懂再加。

## 试做（Claude，断网、只读；只看 2025 年 8 月 1 日以前的比赛，不拿来定留不留）

- 参考程序装在「主干 `70830dd6` ＋ #599 ＋ #609（照 #609 评论 8239953443 把最后那一段补上）＋ #610」上：头一版用到这些文件的 150 份测试，1,959 条全过。审查窗口 12-31 11:40 查出：名单下载要是卡住，会把当天的预测拖到老模型去（#613 的评论 8243271697）；照它给的改法，名单改成另开一个进程取，和还原、名单有关的 30 份测试再跑一遍，431 条全过；后来又补一条（老存档没有名单时不多开进程），它那一份 42 条也全过，都没有失败、没有跳过。`ruff check`、`ruff format --check` 过；故意改坏 71 处（头一版 62 处，新改的几行 9 处），处处有测试抓到。整套测试没跑，看 CI。
- 「走」「来」两个数，另写了一份脚本不看参考程序、照上面的规矩从原始转会条目重算（还没加半年那条线的那一版）：38,486 队次两边都有数，人和数 0 处不同。加半年那条线以后，参考程序和量数那份脚本 114,025 场对过：「走」处处一样；「来」少的 505 队次，都是新人自己在缺阵名单上，是第 3 节写明的那一条。
- 用时、内存（整库 114,025 场）：读名单 6.6 秒；算这四列多 124 秒；最高 6.6 GB。体检第 10 节多 55 秒。
- 脚本放进试做脚本分支 `trial-scripts/T263-2/`。

## 附一：量过的数（Claude，2024 年 1 月到 2025 年 7 月，21,046 场；每个月初重学，只考下一个月）

不是原样跑程序，是照它的学法另写的一遍：外面那一层照 [T269](T269-outer-layer-width.md)（修正之后不再拉开），底用每个月初程序自己拟合的强弱。「底子」带近况、赛程和教练、动力、猜首发那六列，**没有带 T263-1 那五样**。加「走、来」的那几行，猜首发也不再猜走了的人。都是和底子比，每一百场的损失，负数是变准，方括号是 95% 的范围（按周抽样 2,000 次）；比分是大考那 31 档。

| 只看最近多久 | 全部，胜平负 | 全部，比分 | 联赛 14,719 场，胜平负 | 走或来两个以上的 3,368 场，胜平负 | 同左，比分 |
|---|---:|---:|---:|---:|---:|
| 不设线 | −0.001 [−0.022, +0.017] | +0.003 [−0.030, +0.035] | +0.005 | −0.037 | +0.016 |
| 八个月 | −0.020 [−0.042, −0.000] | −0.030 [−0.064, +0.002] | −0.014 | −0.110 | −0.131 |
| 七个月 | −0.020 [−0.045, +0.003] | −0.036 [−0.073, −0.003] | −0.015 | −0.120 | −0.177 |
| **半年** | **−0.025 [−0.049, −0.004]** | **−0.040 [−0.073, −0.009]** | **−0.020** | **−0.143 [−0.258, −0.033]** | **−0.192 [−0.331, −0.061]** |
| 五个月 | −0.026 [−0.050, −0.003] | −0.048 [−0.079, −0.021] | −0.011 | −0.168 | −0.213 |
| 四个月 | −0.031 [−0.055, −0.009] | −0.058 [−0.100, −0.022] | −0.008 | −0.173 | −0.276 |

- 杯赛、欧战里有数的 2,463 场，半年那一行：胜平负 −0.075 [−0.189, +0.039]，比分 −0.082 [−0.246, +0.073]。方向对，场次少，说不死。
- 换一种底（只用当时没见过赛果的强弱去学）：半年是 −0.025 [−0.052, −0.001] / −0.028 [−0.060, +0.005]，联赛 −0.022 [−0.043, −0.003] / −0.032 [−0.061, −0.005]。不设线在这种底上全部是 −0.046 [−0.070, −0.024]，好处几乎全在杯赛欧战（−0.142），联赛只有 −0.004。两种底说法不一样的是杯赛那一块，联赛上都是设了线更好。
- 有数的队次（2025 年 8 月以前）：不设线 39,617，半年 36,013；平均走 0.68 → 0.33 个，来 0.55 → 0.28 个踢满的人。

**猜首发**（2024 年 8 月到 2025 年 7 月，每个月初重学；十一个里平均猜对几个；没用缺阵名单）：

| | 队次 | 现在 | 不猜走了的人 |
|---|---:|---:|---:|
| 全部 | 16,694 | 8.160 | 8.204 |
| 候选里有人已经转走 | 9,133 | 8.057 | 8.135 |
| 8、9 月 | 3,330 | 8.039 | 8.140 |
| 1、2 月 | 2,728 | 8.135 | 8.203 |
| 别的月份 | 10,636 | 8.204 | 8.225 |
| 隔 25 天以上的头一场 | 1,504 | 6.140 | 6.494 |

**怎么认「走了」最稳**：照第 2 节的规矩标出 55,174 人次，后来真首发的只有 25 人次。另外两种认法都不要：只看他最后一条转会写着去了别处，多标 3,340 人次，里头 29 个首发了；看他后来在别的队露过面，多标 6,741 人次，里头 1,561 个首发了。

## 附二：参考程序

贴在「主干 `70830dd62145c706a11b185fe9568871302ca217` ＋ #599（`0ac21c1ef4257b82b670180e1336ea459a03dd15`）＋ #609（`994886c919cdfbd373a958095b103791ac4ac34e`，照它的评论 8239953443 补最后那一段）＋ #610（`72de287e9380afa8a65f4695e9019b1df232ee31`）」上。贴不上就用 `git apply --3way`。只有 `src/`，文档要自己写。SHA-256 `a38b3592cc117519a78509783c760b8965a58d162e7fefa531290f59cb2aaac2`。

````diff
diff --git a/src/zucai/cloud_predict.py b/src/zucai/cloud_predict.py
index c03c4ebac..85bf61bd3 100644
--- a/src/zucai/cloud_predict.py
+++ b/src/zucai/cloud_predict.py
@@ -507,6 +507,7 @@ def _stage_formal_goal_pricing(
                     "goal_pricing_version_unavailable",
                     "goal_pricing_parameters_missing",
                     "goal_pricing_parameters_invalid",
+                    "goal_pricing_transfers_missing",
                 }
             ):
                 reason = "goal_pricing_failed"
@@ -1505,6 +1506,7 @@ def record_experiment_unavailable(archive, run_id, production_state, *, reason):
 
 
 def _goal_pricing_technical_source(archive, run, directory, *, restore):
+    from zucai.predict.goal_pricing.t263_transfers import MANIFEST as TRANSFERS_MANIFEST
     from zucai.predict.goal_pricing.technical import TechnicalRestoreError
     from zucai.publication_history import git_read
     from zucai.stats_archive import ROWS_MANIFEST
@@ -1531,6 +1533,7 @@ def _goal_pricing_technical_source(archive, run, directory, *, restore):
                 *(key for key in sorted(files) if is_audit_file(key)),
                 "state/audit/injuries_ingest_audit.csv",
                 SCOPED_AUDIT,
+                TRANSFERS_MANIFEST,
             ):
                 if key in files:
                     raw = git_read(archive, "show", f"{commit}:{key}")
diff --git a/src/zucai/digest_absences.py b/src/zucai/digest_absences.py
index 0c7d0fc92..86f5921c6 100644
--- a/src/zucai/digest_absences.py
+++ b/src/zucai/digest_absences.py
@@ -348,6 +348,9 @@ def _expected_note(match):
             "other_today_defense",
             "own_absent_minutes",
             "other_absent_minutes",
+            # A newcomer on the list counts for less than one who can play.
+            "own_joined_minutes",
+            "other_joined_minutes",
         )
     )
     parts, changes = [], []
diff --git a/src/zucai/digest_views.py b/src/zucai/digest_views.py
index d7d916d41..cd59652ad 100644
--- a/src/zucai/digest_views.py
+++ b/src/zucai/digest_views.py
@@ -329,6 +329,7 @@ def formal_fallback_lines(run):
         "goal_pricing_failed": "计算失败",
         "goal_pricing_parameters_missing": "新版本参数文件缺失",
         "goal_pricing_parameters_invalid": "新版本参数文件校验失败",
+        "goal_pricing_transfers_missing": "转会名单没有还原",
     }
     label = f"{messages[reason]}，`{reason}`" if reason in messages else "计算失败"
     if previous := run.get("previous_model_version"):
diff --git a/src/zucai/job_technical.py b/src/zucai/job_technical.py
index aa49551c5..d36cd5bd5 100644
--- a/src/zucai/job_technical.py
+++ b/src/zucai/job_technical.py
@@ -10,7 +10,7 @@ from dataclasses import asdict
 from pathlib import Path
 from time import monotonic
 
-from zucai.predict.goal_pricing import technical
+from zucai.predict.goal_pricing import t263_transfers, technical
 from zucai.predict.goal_pricing.technical import TechnicalRestoreError
 from zucai.run_resources import MemoryExceeded, supervise
 from zucai.sources.base import _atomic_write
@@ -18,6 +18,7 @@ from zucai.stats_archive import ROWS_MANIFEST
 from zucai.stats_release import ReleaseStore, sha256, validate_name, validate_tag
 
 LOG = logging.getLogger(__name__)
+TRANSFER_SECONDS = 3 * 60
 
 
 def _write(path, data):
@@ -45,6 +46,13 @@ class _PublicAttachments(ReleaseStore):
         return self._download_asset((tag, name), dest)
 
 
+def _release(cache):
+    if cache:
+        return technical._LocalRelease(Path(cache))
+    trial = os.getenv("ZUCAI_OPERATION") == "trial" or os.getenv("GITHUB_JOB") == "trial"
+    return _PublicAttachments() if trial else ReleaseStore()
+
+
 def _restore(root):
     from zucai.cloud_predict import _goal_pricing_technical_source
 
@@ -53,12 +61,6 @@ def _restore(root):
     manifest, digest = _goal_pricing_technical_source(
         Path(request["archive"]), run, root, restore=True
     )
-    cache = request["cache"]
-    release = technical._LocalRelease(Path(cache)) if cache else None
-    if release is None and (
-        os.getenv("ZUCAI_OPERATION") == "trial" or os.getenv("GITHUB_JOB") == "trial"
-    ):
-        release = _PublicAttachments()
     db = root / "restored.db"
     inputs = technical.restore_technical_database(
         request["database"],
@@ -66,8 +68,9 @@ def _restore(root):
         manifest,
         expected_database_sha256=run["database_sha256"],
         expected_manifest_sha256=digest,
-        release=release,
-        shard_cache=cache,
+        release=_release(request["cache"]),
+        shard_cache=request["cache"],
+        transfers=False,
     )
     # restore_rows has already checked every row against the pinned snapshot.
     # Seal both the verified SQLite bytes and the (possibly redirected) proof.
@@ -123,6 +126,20 @@ def prepare(root, archive, database, run, *, cache, timeout, limit):
         root.mkdir(exist_ok=True)
     report["seconds"] = monotonic() - start
     _write(root / "receipt.json", {**identity, **report})
+    if not report.get("reason") and (root / t263_transfers.MANIFEST).exists():
+        _fetch_transfers(root)
+
+
+def _fetch_transfers(root):
+    """The library is already sealed. A download that hangs may only cost the list itself."""
+    try:
+        supervise(
+            [sys.executable, "-m", "zucai.job_technical", "transfers", str(root)],
+            "转会名单",
+            timeout=TRANSFER_SECONDS,
+        )
+    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
+        LOG.warning("转会名单没有还原，要用它的版本这一班出不来：%s", exc)
 
 
 def require_ready(root, run):
@@ -221,7 +238,11 @@ def final_check(state):
 
 def main():
     logging.basicConfig(level=logging.INFO, format="%(message)s")
-    root = Path(sys.argv[1])
+    root = Path(sys.argv[-1])
+    if sys.argv[1] == "transfers":
+        cache = json.loads((root / "request.json").read_bytes())["cache"]
+        technical.stage_transfers(root, _release(cache))
+        return
     try:
         _restore(root)
     except TechnicalRestoreError as exc:
diff --git a/src/zucai/predict/goal_pricing/formal.py b/src/zucai/predict/goal_pricing/formal.py
index 162f23825..fbefc30fc 100644
--- a/src/zucai/predict/goal_pricing/formal.py
+++ b/src/zucai/predict/goal_pricing/formal.py
@@ -18,6 +18,7 @@ from zucai.models import Match, Odds
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing import MODEL_NAME, MODEL_VERSION, daily
 from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, PROMOTION_PLAYOFFS
+from zucai.predict.goal_pricing.t263_transfers import TransfersMissing
 from zucai.predict.goal_pricing.technical import (
     TechnicalRestoreError,
     _LocalRelease,
@@ -234,20 +235,23 @@ def build_formal_batches(
 
         builder = t164_daily.build_attachments
         extra = dict(requested_version=requested_version, version_parameters=version_parameters)
-    documents = builder(
-        database,
-        batches,
-        run_id,
-        code_sha=code_sha,
-        formal_seconds=None,
-        technical=technical,
-        technical_restore_seconds=technical_restore_seconds,
-        generated_utc=generated_utc,
-        on_fitted=fitted,
-        exclusions=exclusions,
-        **({"absences": absences} if _supports_absences() else {}),
-        **extra,
-    )
+    try:
+        documents = builder(
+            database,
+            batches,
+            run_id,
+            code_sha=code_sha,
+            formal_seconds=None,
+            technical=technical,
+            technical_restore_seconds=technical_restore_seconds,
+            generated_utc=generated_utc,
+            on_fitted=fitted,
+            exclusions=exclusions,
+            **({"absences": absences} if _supports_absences() else {}),
+            **extra,
+        )
+    except TransfersMissing as exc:
+        raise FormalGoalPricingError("goal_pricing_transfers_missing", str(exc)) from exc
     formal = {}
     for batch in batches:
         batch_id = batch["batch_id"]
diff --git a/src/zucai/predict/goal_pricing/health_inputs.py b/src/zucai/predict/goal_pricing/health_inputs.py
index 7163ae380..41448310a 100644
--- a/src/zucai/predict/goal_pricing/health_inputs.py
+++ b/src/zucai/predict/goal_pricing/health_inputs.py
@@ -12,6 +12,7 @@ from zucai.predict.goal_pricing.t164_expected_lineup import ExpectedLineups
 from zucai.predict.goal_pricing.t164_model import _full_absence_counts
 from zucai.predict.goal_pricing.t164_players import FULL_PLAYER_FEATURES
 from zucai.predict.goal_pricing.t263_on_pitch import minutes_evidence
+from zucai.predict.goal_pricing.t263_transfers import TransfersMissing
 
 TEAM = model.earned_feature_names(extended=True, metric_profile=model.FULL_METRIC_PROFILE)
 STANDINGS = (
@@ -422,6 +423,7 @@ def added_inputs(pitch, rows, cutoff):
         month_utc=month.isoformat(),
         on_pitch=pitch.scores(month, known).receipt,
         absent_minutes=_absent_minutes(pitch.players, rows, cutoff),
+        transfers=_transfers(pitch.players, rows, cutoff),
     )
 
 
@@ -438,6 +440,33 @@ def _absent_minutes(players, rows, cutoff):
     return dict(sides=len(counts), average=fmean(counts) if counts else None)
 
 
+def _transfers(players, rows, cutoff):
+    """By year, the sides this input knows and the full matches they lost and gained on average."""
+    try:
+        moves = players.transfers
+    except TransfersMissing as exc:
+        return dict(reason=str(exc))
+    lineups, memo = ExpectedLineups(players, rows, cutoff, None, {}, {}), {}
+    years = defaultdict(list)
+    for row in rows:
+        at = row["kickoff_utc"]
+        for side in SIDES:
+            team = row[f"{side}_id"]
+            games = lineups.recent(team, at)
+            gone = moves.gone(team, at, games)
+            values, _ = moves.evidence(team, at, games, gone, None, lineups.recent, memo)
+            if values["left_minutes"] is not None:
+                years[str(at.year)].append((values["left_minutes"], values["joined_minutes"]))
+    return dict(
+        rows=moves.receipt["rows"],
+        years={
+            year: dict(sides=len(sides), left=fmean(left), joined=fmean(joined))
+            for year, sides in years.items()
+            for left, joined in [zip(*sides, strict=True)]
+        },
+    )
+
+
 def target_rows(rows, form_history, schedule, tables, trial, audit):
     result = []
     for row in rows:
diff --git a/src/zucai/predict/goal_pricing/health_report.py b/src/zucai/predict/goal_pricing/health_report.py
index 5ac3e1ae5..1b9ba02d2 100644
--- a/src/zucai/predict/goal_pricing/health_report.py
+++ b/src/zucai/predict/goal_pricing/health_report.py
@@ -234,6 +234,9 @@ LABELS = {
     "extra_man": "多一个人多进的球",
     "absent_minutes": "缺阵的人平时踢多少",
     "average": "平均缺几个踢满的人",
+    "transfers": "转会",
+    "left": "平均走了几个踢满的人",
+    "joined": "平均来了几个踢满的人",
 }
 _STATUS = {"ok": "照常", LISTED: "只列", PROBLEM: "要处理"}
 _KINDS = {"result": "改判", "points": "加扣分", "playoff": "附加赛不进表"}
@@ -572,6 +575,21 @@ def _added(added):
                 f"平均缺 {missing['average']:.2f} 个踢满的人。",
             ]
         )
+    moves = added["transfers"]
+    if "reason" in moves:
+        return [*lines, "", f"转会没数：{moves['reason']}。"]
+    names = ("sides", "left", "joined")
+    lines.extend(
+        [
+            "",
+            f"转会名单 {moves['rows']} 条。名单里有这支队、最近半年又有三场看得清首发的：",
+            "",
+            "| UTC 年 | " + " | ".join(map(_label, names)) + " |",
+            "|---|" + "---:|" * len(names),
+        ]
+    )
+    for year, found in sorted(moves["years"].items()):
+        lines.append(f"| {year} | {found['sides']} | {found['left']:.2f} | {found['joined']:.2f} |")
     return lines
 
 
diff --git a/src/zucai/predict/goal_pricing/t164_context.py b/src/zucai/predict/goal_pricing/t164_context.py
index 4855c1583..a79f61e43 100644
--- a/src/zucai/predict/goal_pricing/t164_context.py
+++ b/src/zucai/predict/goal_pricing/t164_context.py
@@ -280,10 +280,10 @@ class PersonnelAdapter:
     ):
         from zucai.predict.goal_pricing.t164_expected_lineup import ExpectedLineups
 
-        roster = "roster" in extras
+        roster, transfers = "roster" in extras, "transfers" in extras
         key = ("expected", captured, half_life_days)
         if extras:
-            key += (roster,)
+            key += (roster, transfers)
         if key not in self._lineups:
             cache = self.cache.setdefault(key, {})
             positions = self.cache.setdefault(("positions", half_life_days), {})
@@ -320,6 +320,8 @@ class PersonnelAdapter:
             added = {}
             if extras:
                 added = dict(roster=roster, pitch=self._pitch(), scores_at=scores_at)
+            if transfers:
+                added["transfers"] = self.players.transfers
             self._lineups[key] = ExpectedLineups(
                 self.players,
                 history,
diff --git a/src/zucai/predict/goal_pricing/t164_expected_lineup.py b/src/zucai/predict/goal_pricing/t164_expected_lineup.py
index c67f98e52..d3a8cec9b 100644
--- a/src/zucai/predict/goal_pricing/t164_expected_lineup.py
+++ b/src/zucai/predict/goal_pricing/t164_expected_lineup.py
@@ -259,6 +259,7 @@ def predict_lineup(
     details=True,
     save_design=None,
     roster=False,
+    gone=frozenset(),
 ):
     """The nominal selection also supplies the on-pitch comparison without absences."""
     if not clear(games):
@@ -267,7 +268,7 @@ def predict_lineup(
         return dict(reason="学把握的样本不够")
 
     def rank(excluded):
-        pool = _pool(games, kickoff, league, excluded, positions, roster)
+        pool = _pool(games, kickoff, league, gone.union(excluded or ()), positions, roster)
         if not pool:
             return []
         features = np.asarray([values for _, values in pool.values()], dtype=float)
@@ -298,7 +299,7 @@ def predict_lineup(
             replacements=[p for p in xi if p not in nominal],
             names={str(p): names.get(p) for p in set(nominal + xi)},
             previous=list(games[0].starters),
-            returning=sorted(games[0].missing.difference(missing or ())),
+            returning=sorted(games[0].missing.difference(missing or (), gone)),
         )
     return result
 
@@ -333,8 +334,8 @@ class ExpectedLineups:
     """
 
     roster = False
-    # Whole event pages and month-start scores, read only for the added inputs.
-    pitch = scores_at = None
+    # Whole event pages, month-start scores and transfers, read only for the added inputs.
+    pitch = scores_at = transfers = None
 
     def __init__(
         self,
@@ -349,6 +350,7 @@ class ExpectedLineups:
         roster=False,
         pitch=None,
         scores_at=None,
+        transfers=None,
     ):
         self.players = players
         self.cutoff = cutoff
@@ -358,6 +360,7 @@ class ExpectedLineups:
         if pitch is not None:
             self.roster, self.pitch, self.scores_at = roster, pitch, scores_at
             self.pitch_receipts = {}
+            self.transfers, self._played_before = transfers, {}
         # A new read of the archive gets a new token, even for the same path.
         # Only roll forward. Leave old readers their own tables on a reset.
         scope = players.cache_token, captured_only
@@ -536,6 +539,10 @@ class ExpectedLineups:
                 break
         return games
 
+    def _gone(self, team, at, games):
+        """Men who have left this club can neither start for it nor be missed by it."""
+        return frozenset() if self.transfers is None else self.transfers.gone(team, at, games)
+
     def _label_design(self, row, side, missing):
         kickoff = row["kickoff_utc"]
         team = row[f"{side}_id"]
@@ -553,7 +560,8 @@ class ExpectedLineups:
         if not clear(games):
             return None
         lines = self.positions(month_of(kickoff))
-        pool = _pool(games, kickoff, row["league"], missing, lines, self.roster)
+        absent = self._gone(team, kickoff, games).union(missing)
+        pool = _pool(games, kickoff, row["league"], absent, lines, self.roster)
         if not pool:
             return None
         return tuple(pool), np.asarray([values for _, values in pool.values()], dtype=float)
@@ -631,6 +639,8 @@ class ExpectedLineups:
         )
         if self.pitch is not None:
             receipt["on_pitch"] = dict(sorted(self.pitch_receipts.items()))
+        if self.transfers is not None:
+            receipt["transfers"] = self.transfers.receipt
         return receipt
 
     def predict(self, target, team, at, missing, positions, *, details=True):
@@ -669,6 +679,7 @@ class ExpectedLineups:
             details=details,
             save_design=save_design if not details and at == kickoff else None,
             roster=self.roster,
+            gone=self._gone(team, min(at, kickoff), games),
         )
         result.update(month=month.isoformat(), group=group)
         return result
@@ -723,15 +734,25 @@ class ExpectedLineups:
             absence_evidence=absence,
         )
         if self.pitch is not None:
+            when = min(at, target["kickoff_utc"])
             if recent is None:
-                recent = self.recent(team, min(at, target["kickoff_utc"]))
+                recent = self.recent(team, when)
+            gone = self._gone(team, when, recent)
+            absent = None if missing is None else set(missing) - gone
             scores, usual = self.scores_at(squads.cutoff), squads.teams.get(team, ())
             slot["extras"] = dict(
                 **scores.evidence(team, xi, recent, usual),
                 **shape_evidence(recent),
                 **video_evidence(recent, scores.video_leagues),
-                **minutes_evidence(missing, recent),
+                **minutes_evidence(absent, recent),
             )
+            if self.transfers is not None:
+                moved, who = self.transfers.evidence(
+                    team, when, recent, gone, missing, self.recent, self._played_before
+                )
+                slot["extras"].update(moved)
+                if details:
+                    slot["transfers"] = who
             if details:
                 self.pitch_receipts[squads.cutoff.isoformat()] = scores.receipt
                 # The eleven without the roster. Predictions that leave absences out read it.
diff --git a/src/zucai/predict/goal_pricing/t164_model.py b/src/zucai/predict/goal_pricing/t164_model.py
index 4d08dd1b0..8c11222a5 100644
--- a/src/zucai/predict/goal_pricing/t164_model.py
+++ b/src/zucai/predict/goal_pricing/t164_model.py
@@ -68,7 +68,15 @@ _EXTRA_VALUES = (
     "cancelled_for",
     "cancelled_against",
     "absent_minutes",
+    "left_minutes",
+    "joined_minutes",
 )
+# What a forecast reads instead when it must ignore today's absence list.
+_NOMINAL = {
+    "today_attack": "nominal_attack",
+    "today_defense": "nominal_defense",
+    "joined_minutes": "nominal_joined_minutes",
+}
 # Each entry reads one side's value: whose, which, and the sign that should raise own goals.
 _EXTRA_COLUMNS = {
     "on_pitch": (
@@ -85,6 +93,12 @@ _EXTRA_COLUMNS = {
     ),
     "video": (("own", "cancelled_for", 0), ("other", "cancelled_against", 0)),
     "absent_minutes": (("own", "absent_minutes", -1), ("other", "absent_minutes", 1)),
+    "transfers": (
+        ("own", "left_minutes", -1),
+        ("other", "left_minutes", 1),
+        ("own", "joined_minutes", 1),
+        ("other", "joined_minutes", -1),
+    ),
 }
 _MINUTES = ("own_absent_minutes", "other_absent_minutes")
 # Who plays this match and who misses it. Cups, European and national matches with a
@@ -280,7 +294,7 @@ def _extra_values(slot, absences=True):
     if isinstance(values, dict):
         names = _EXTRA_VALUES
         if not absences:
-            names = (name.replace("today", "nominal") for name in names)
+            names = (_NOMINAL.get(name, name) for name in names)
         values = map(values.get, names)
         return [np.nan if value is None else value for value in values]
     return [np.nan] * len(_EXTRA_VALUES) if values is None else values
@@ -610,7 +624,8 @@ class CandidateFold(FormCandidateFold):
                 key += (reader.history_key(at),)
                 if trial.extras:
                     marked = self.personnel.venues is not None
-                    key += ("extras", "roster" in trial.extras, marked)
+                    moved = "transfers" in trial.extras
+                    key += ("extras", "roster" in trial.extras, moved, marked)
             if key in cache:
                 cache.move_to_end(key)
                 self.personnel_cache_hits += 1
@@ -816,6 +831,7 @@ class CandidateFold(FormCandidateFold):
             trial.personnel_mode == "expected",
             bool(trial.extras),
             "roster" in trial.extras,
+            "transfers" in trial.extras,
             "absent_minutes" in trial.extras,
         )
         if key not in self._target_inputs:
diff --git a/src/zucai/predict/goal_pricing/t164_players.py b/src/zucai/predict/goal_pricing/t164_players.py
index 0a8d806ef..cad686a47 100644
--- a/src/zucai/predict/goal_pricing/t164_players.py
+++ b/src/zucai/predict/goal_pricing/t164_players.py
@@ -6,7 +6,7 @@ from array import array
 from bisect import bisect_left
 from collections import Counter, defaultdict
 from dataclasses import dataclass, replace
-from functools import lru_cache, partial
+from functools import cached_property, lru_cache, partial
 from math import isfinite
 from pathlib import Path
 
@@ -27,6 +27,7 @@ from zucai.predict.goal_pricing.history import (
     effective_technical_time,
 )
 from zucai.predict.goal_pricing.model import _visible
+from zucai.predict.goal_pricing.t263_transfers import TransferHistory, TransfersMissing
 from zucai.stats_audit import iter_audit
 from zucai.stats_match_identity import earlier_edition, matches_provider_fixture
 
@@ -749,7 +750,17 @@ def _archived_lineup(rows, captures, cutoff, *, pregame, with_positions=False):
 class PlayerHistory:
     """One read-only archive scan for both offline replay and online inference."""
 
-    def __init__(self, records, fixtures, links, absences, lineup_captures, *, full_metrics=False):
+    def __init__(
+        self,
+        records,
+        fixtures,
+        links,
+        absences,
+        lineup_captures,
+        *,
+        full_metrics=False,
+        transfers=None,
+    ):
         self._records = records
         self._fixtures = fixtures
         self._source_links = tuple(links)
@@ -761,6 +772,7 @@ class PlayerHistory:
         if full_metrics:
             self._absences = self._absences.full
         self._lineup_captures = lineup_captures
+        self._read_transfers = transfers
         self.full_metrics = full_metrics
         self.feature_names = FULL_PLAYER_FEATURES if full_metrics else PLAYER_FEATURES
         self._player_available = self._available_from(players_only=True)
@@ -771,6 +783,13 @@ class PlayerHistory:
         self._match_cache = {}
         self.swapped_pages = ()
 
+    @cached_property
+    def transfers(self):
+        """Who left and who joined each team. Only versions with this input open the list."""
+        if self._read_transfers is None:
+            raise TransfersMissing("这份球员历史没有带转会名单")
+        return self._read_transfers()
+
     def _available_from(self, *, players_only):
         available = {}
         for (match, _), rows in self._records.items():
@@ -855,6 +874,7 @@ class PlayerHistory:
                     absences,
                     captures,
                     full_metrics=full_metrics,
+                    transfers=partial(TransferHistory.read, path),
                 )
                 history.swapped_pages = tuple(sorted(turned))
                 return history
@@ -897,6 +917,7 @@ class PlayerHistory:
             ),
             captures,
             full_metrics=self.full_metrics,
+            transfers=lambda: self.transfers.truncated(at),
         )
 
     def _members(self, target, cutoff):
diff --git a/src/zucai/predict/goal_pricing/t182_selection_audit.py b/src/zucai/predict/goal_pricing/t182_selection_audit.py
index 79e350d68..877e81b64 100644
--- a/src/zucai/predict/goal_pricing/t182_selection_audit.py
+++ b/src/zucai/predict/goal_pricing/t182_selection_audit.py
@@ -37,6 +37,7 @@ _MISSING_EVIDENCE = {
     "shape": "缺至少五场十一个人位置都全的首发",
     "video": "缺至少五场事件记录，或这个赛事没有录像裁判的记录",
     "absent_minutes": "缺截点前已核对的赛前伤停名单，或最近十场里有上场时间的不到五场",
+    "transfers": "转会名单里没有这两队，或最近十场里看得清首发的不到三场",
 }
 _EXTRA_LABELS = {
     "roster": "替补席和红牌停赛（只用来猜首发）",
@@ -44,6 +45,7 @@ _EXTRA_LABELS = {
     "shape": "阵型变化",
     "video": "被录像裁判取消的进球",
     "absent_minutes": "缺的人平时踢多少分钟",
+    "transfers": "谁转走了、谁转来了",
 }
 
 
@@ -211,6 +213,7 @@ def _availability(target, inputs, training, neutral_venues):
         "shape": any(values.get("defenders") is not None for values in extras),
         "video": any(values.get("cancelled_for") is not None for values in extras),
         "absent_minutes": any(values.get("absent_minutes") is not None for values in extras),
+        "transfers": any(values.get("left_minutes") is not None for values in extras),
         "absence_count": any(slot["known"] for slot in inputs["absence"].values()),
         "weighted_absence": weighted
         or any(
diff --git a/src/zucai/predict/goal_pricing/t245_restore.py b/src/zucai/predict/goal_pricing/t245_restore.py
index 4f3695840..7e3485ee1 100644
--- a/src/zucai/predict/goal_pricing/t245_restore.py
+++ b/src/zucai/predict/goal_pricing/t245_restore.py
@@ -19,6 +19,7 @@ import zstandard
 
 from zucai.artifact_github import restore_reserve
 from zucai.github_api import GitHubApi, GitHubRateLimited
+from zucai.predict.goal_pricing import t263_transfers
 from zucai.stats_audit import audit_files
 from zucai.stats_release import ReleaseStore, sha256
 
@@ -35,6 +36,7 @@ def sidecars(database):
             root / ROWS,
             root / "state/audit/injuries_ingest_audit.csv",
             *(audit_files(ingest) or [ingest]),
+            *t263_transfers.list_files(root),
         )
     }
 
@@ -157,6 +159,9 @@ def _restore(archive, root, release):
     source = root / "feeds.db"
     restore_feeds(archive, source)
     restore_technical_database(source, root / "zucai.db", root / ROWS, release=release)
+    # The daily run may go on without the transfer list. An exam that has one may not.
+    if (root / t263_transfers.MANIFEST).exists():
+        t263_transfers.stage(root, release=release)
     source.unlink()
 
 
diff --git a/src/zucai/predict/goal_pricing/t263_transfers.py b/src/zucai/predict/goal_pricing/t263_transfers.py
new file mode 100644
index 000000000..cfe4d3eb5
--- /dev/null
+++ b/src/zucai/predict/goal_pricing/t263_transfers.py
@@ -0,0 +1,228 @@
+"""T263-2. Who has left a team and who has joined it, read from the stored transfer list.
+
+Nothing else under predict/ reads the people tables. A stored row says when it could be
+known: the day after the transfer date, or later when the project saw it later.
+"""
+
+import sqlite3
+from collections import Counter, defaultdict
+from contextlib import closing
+from functools import cache
+from itertools import groupby
+from math import fsum
+from operator import itemgetter
+from pathlib import Path
+
+import numpy as np
+import pandas as pd
+
+from zucai.predict.base import utc
+from zucai.stats_people_rows import PEOPLE_MANIFEST as MANIFEST
+from zucai.stats_people_rows import _read_rows, read_people_manifest
+
+__all__ = ["MANIFEST", "VALUES", "TransferHistory", "TransfersMissing", "list_files", "stage"]
+
+TABLE = "player_transfers"
+FIELDS = (
+    "player_id",
+    "transfer_date",
+    "from_provider_team_id",
+    "to_provider_team_id",
+    "available_utc",
+    "suspicious_date",
+)
+VALUES = ("left_minutes", "joined_minutes", "nominal_joined_minutes")
+USUAL_MATCHES = 3
+RECENT_DAYS = 180
+_DAY = 24 * 3600 * 10**9
+_NEVER = np.iinfo(np.int64).max
+
+
+class TransfersMissing(ValueError):
+    """No usable transfer list beside this database. A version that reads it cannot run."""
+
+
+def _shard(root):
+    shard = (read_people_manifest(root) or {"shards": {}})["shards"].get(TABLE)
+    if shard is None:
+        raise TransfersMissing("人员技术归档清单里没有转会名单")
+    return shard
+
+
+def stage(root, *, release):
+    """Put the verified transfer list beside the rebuilt database."""
+    with _read_rows(_shard(root), Path(root) / "state", release, None) as rows:
+        for _ in rows:
+            pass
+
+
+def list_files(root):
+    """The two files a copy of this archive must carry. Older archives have neither."""
+    if not (Path(root) / MANIFEST).exists():
+        return ()
+    return Path(root) / MANIFEST, Path(root) / "state" / f"{_shard(root)['sha256']}.jsonl.zst"
+
+
+def _recent(games, at):
+    """Who played more than half a year ago says little about who plays now."""
+    return [game for game in games if at - game.kickoff.value <= RECENT_DAYS * _DAY]
+
+
+def _shares(games):
+    """The part of a full match each man played, averaged over these matches."""
+    if len(games) < USUAL_MATCHES:
+        return None
+    total = Counter()
+    for game in games:
+        # A match without a player page still names its eleven.
+        for player, minutes in (game.minutes or dict.fromkeys(game.starters, 90)).items():
+            total[player] += min(minutes, 90)
+    return {player: minutes / (90 * len(games)) for player, minutes in total.items()}
+
+
+class TransferHistory:
+    """The whole list of one archive. Every question names the moment it is asked."""
+
+    def __init__(self, rows, numbers, receipt=None):
+        day, stamp = cache(lambda text: pd.Timestamp(text).value // _DAY), cache(utc)
+        # A doubtful date, or the same club twice, says nothing about where a man plays.
+        moves = np.array(
+            [
+                (player, day(date), origin or 0, target or 0, stamp(known).value)
+                for player, date, origin, target, known, doubtful in rows
+                if not doubtful and origin != target
+            ],
+            dtype="i8",
+        ).reshape(-1, 5)
+        self._load(moves[np.lexsort(moves.T[::-1])], numbers, receipt)
+
+    def _load(self, moves, numbers, receipt):
+        # Our two rows of one provider club are one club to the transfer list.
+        self.numbers, self.receipt, self._teams = dict(numbers), receipt, defaultdict(list)
+        for team, number in sorted(self.numbers.items()):
+            self._teams[number].append(team)
+        self._moves = moves
+        self._men = moves[:, 0].copy()
+        self._leavers, self._newcomers = (
+            table[np.lexsort(table.T[::-1])].T.copy()
+            for table in (moves[moves[:, column] > 0][:, [column, 1, 0]] for column in (2, 3))
+        )
+        clubs, places = np.unique(moves[:, 2:4], return_inverse=True)
+        first = np.full(len(clubs), _NEVER)
+        np.minimum.at(first, places.ravel(), np.repeat(moves[:, 4], 2))
+        self._listed = dict(zip(clubs.tolist(), first.tolist(), strict=True))
+
+    @classmethod
+    def read(cls, database):
+        """The list staged beside this database, and the provider number of each of our teams."""
+        path = Path(database).resolve(strict=True)
+        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
+            numbers = db.execute(
+                "SELECT DISTINCT team_id, provider_team_id FROM match_lineups "
+                "WHERE provider='apif' AND role='team' AND team_id IS NOT NULL "
+                "AND provider_team_id IS NOT NULL ORDER BY team_id, provider_team_id"
+            ).fetchall()
+        try:
+            shard = _shard(path.parent)
+            places = [shard["columns"].index(name) for name in FIELDS]
+            with _read_rows(shard, path.parent / "state", None, None) as rows:
+                return cls(
+                    ([row[place] for place in places] for row in rows),
+                    numbers,
+                    dict(sha256=shard["sha256"], rows=shard["rows"]),
+                )
+        except (OSError, ValueError) as exc:
+            raise TransfersMissing(f"转会名单读不出来：{exc}") from exc
+
+    def truncated(self, cutoff):
+        """Independently remove what was not known yet, for replay cutoff audits."""
+        copy = object.__new__(TransferHistory)
+        moves = self._moves[self._moves[:, 4] < utc(cutoff).value]
+        copy._load(moves, self.numbers, self.receipt)
+        return copy
+
+    def _last_move(self, player, club, at):
+        """His latest move out of or into this club known before ``at``: day, came, origin.
+
+        His rows of one day are one move. A club he both joins and leaves that day is a stop
+        on the way. Two destinations say that he left, not where he plays.
+        """
+        begin, end = np.searchsorted(self._men, (player, player + 1))
+        last = None
+        rows = (row for row in self._moves[begin:end].tolist() if row[4] < at)
+        for day, group in groupby(rows, key=itemgetter(1)):
+            origins, targets = map(set, zip(*(row[2:4] for row in group), strict=True))
+            left, joined = origins - targets - {0}, targets - origins - {0}
+            if club in left:
+                last = day, False, None
+            elif joined == {club}:
+                last = day, True, min(left) if len(left) == 1 else None
+        return last
+
+    def _movers(self, table, club, since):
+        clubs, days, players = table
+        begin, end = np.searchsorted(clubs, (club, club + 1))
+        begin += np.searchsorted(days[begin:end], since)
+        return sorted(set(players[begin:end].tolist()))
+
+    def gone(self, team, at, games):
+        """Men of these matches who have left the club since they were last on its sheet."""
+        club, at = self.numbers.get(team), utc(at).value
+        if club is None or not games:
+            return frozenset()
+        seen = {}
+        for game in games:  # Newest first, so the first match that names a man is his last.
+            for player in (*game.starters, *game.bench, *game.minutes):
+                seen.setdefault(player, game.kickoff.value // _DAY)
+        return frozenset(
+            player
+            for player in self._movers(self._leavers, club, min(seen.values()))
+            if player in seen
+            and (last := self._last_move(player, club, at)) is not None
+            and not last[1]
+            and last[0] >= seen[player]
+        )
+
+    def _played_before(self, club, day, recent, memo):
+        """What each man played in the club's last ten matches of the half year before that day."""
+        if (club, day) not in memo:
+            when = pd.Timestamp(day * _DAY, tz="UTC")
+            games = [game for team in self._teams.get(club, ()) for game in recent(team, when)]
+            games.sort(key=lambda game: game.kickoff, reverse=True)
+            memo[club, day] = _shares(_recent(games[:10], when.value))
+        return memo[club, day]
+
+    def evidence(self, team, at, games, gone, missing, recent, memo):
+        """Full matches a game that went with some men and came with others, and who they were.
+
+        A newcomer counts with what he played at the club he came from, less what he already
+        plays here. Without matches there he counts for nothing. None: the list lacks the club,
+        or the team has too few matches in the last half year.
+        """
+        club, at = self.numbers.get(team), utc(at).value
+        games = _recent(games, at)
+        here = _shares(games)
+        if here is None or self._listed.get(club, _NEVER) >= at:
+            return dict.fromkeys(VALUES), None
+        left = {player: here[player] for player in sorted(gone) if player in here}
+        since = games[-1].kickoff.value // _DAY
+        joined = {}
+        for player in self._movers(self._newcomers, club, since):
+            last = self._last_move(player, club, at)
+            if last is None or not last[1] or last[0] < since:
+                continue
+            there = self._played_before(last[2], last[0], recent, memo) if last[2] else None
+            joined[player] = (
+                None if there is None else max(0.0, there.get(player, 0.0) - here.get(player, 0.0))
+            )
+        gained = {player: value for player, value in joined.items() if value}
+        absent = set(missing or ())
+        values = (
+            fsum(left.values()),
+            fsum(value for player, value in gained.items() if player not in absent),
+            fsum(gained.values()),
+        )
+        return dict(zip(VALUES, values, strict=True)), {
+            name: [dict(player_id=player, minutes=share) for player, share in men.items()]
+            for name, men in (("left", left), ("joined", joined))
+        }
diff --git a/src/zucai/predict/goal_pricing/technical.py b/src/zucai/predict/goal_pricing/technical.py
index f7db38d82..f674ea6ff 100644
--- a/src/zucai/predict/goal_pricing/technical.py
+++ b/src/zucai/predict/goal_pricing/technical.py
@@ -3,6 +3,7 @@
 import argparse
 import hashlib
 import json
+import logging
 import re
 import shutil
 import sqlite3
@@ -11,6 +12,7 @@ from dataclasses import dataclass
 from pathlib import Path
 from tempfile import TemporaryDirectory
 
+from zucai.predict.goal_pricing import t263_transfers
 from zucai.stats_archive import (
     INDEX_FILE,
     ROW_TABLES,
@@ -23,6 +25,7 @@ from zucai.stats_failures import SCOPED_AUDIT
 from zucai.stats_release import ReleaseStore, sha256
 from zucai.stats_rows import restore_rows
 
+LOG = logging.getLogger(__name__)
 TECHNICAL_RESTORE_REASONS = {
     "technical_data_empty",
     "technical_restore_failed",
@@ -123,6 +126,7 @@ def restore_technical_database(
     expected_manifest_sha256=None,
     release=None,
     shard_cache=None,
+    transfers=True,
 ):
     """Restore pinned shards into a new DB in the caller's private working directory."""
     source, destination = Path(source_db), Path(dest_db)
@@ -157,7 +161,6 @@ def restore_technical_database(
         if scoped_snapshot:
             proof["scoped_snapshot"] = scoped_snapshot
         (destination.parent / _PROOF).write_bytes((json.dumps(proof) + "\n").encode())
-        return TechnicalInputs(original_sha, manifest_sha, rows)
     except TechnicalRestoreError:
         destination.unlink(missing_ok=True)
         raise
@@ -171,6 +174,17 @@ def restore_technical_database(
         raise TechnicalRestoreError(
             "technical_data_invalid", str(exc), manifest_sha256=manifest_sha
         ) from exc
+    if transfers:
+        stage_transfers(destination.parent, release)
+    return TechnicalInputs(original_sha, manifest_sha, rows)
+
+
+def stage_transfers(root, release):
+    """Only a version that reads transfers needs the list. Nothing here may stop the others."""
+    try:
+        t263_transfers.stage(root, release=release)
+    except Exception as exc:
+        LOG.warning("转会名单没有还原，要用它的版本这一班出不来：%s", exc)
 
 
 def read_technical_inputs(database, *, checked_sha256=None):
@@ -240,6 +254,10 @@ def main(argv=None):
                 audit = stage / "state/audit" / source.relative_to(directory)
                 audit.parent.mkdir(parents=True, exist_ok=True)
                 shutil.copyfile(source, audit)
+        people = args.manifest.parent / Path(t263_transfers.MANIFEST).name
+        if people.exists():
+            (stage / "state").mkdir(exist_ok=True)
+            shutil.copyfile(people, stage / t263_transfers.MANIFEST)
         restore_technical_database(
             args.database,
             stage / "zucai.db",
diff --git a/src/zucai/predict/goal_pricing/version_parameters.py b/src/zucai/predict/goal_pricing/version_parameters.py
index 14284c588..c3111cf04 100644
--- a/src/zucai/predict/goal_pricing/version_parameters.py
+++ b/src/zucai/predict/goal_pricing/version_parameters.py
@@ -18,7 +18,7 @@ DIRECTORY = Path(__file__).resolve().parents[4] / "data/model"
 VERSION = re.compile(r"t164-(?:pre|v[1-9][0-9]*)")
 OWNER_PERSONNEL_MODE = "expected"
 # Inputs added by T263, always written in this order.
-EXTRAS = ("roster", "on_pitch", "shape", "video", "absent_minutes")
+EXTRAS = ("roster", "on_pitch", "shape", "video", "absent_minutes", "transfers")
 TRIAL_FIELDS = {
     "variant",
     "shrinkage",
````

## 附三：测试

新文件 `tests/test_t263_transfers.py`，加七份老测试的改动。贴在附二上面。SHA-256 `ce0dd25731a34fc508e8cd9801aa09171e9646cf4368e9c993a6e49a5e71f5e4`。

````diff
diff --git a/tests/test_t149_formal_execution.py b/tests/test_t149_formal_execution.py
index 0069e280e..fb963dcd4 100644
--- a/tests/test_t149_formal_execution.py
+++ b/tests/test_t149_formal_execution.py
@@ -165,6 +165,7 @@ def test_real_technical_worker_then_published_legacy_and_revert(
         ("bad_hash", "technical_data_invalid"),
         ("bad_count", "technical_data_invalid"),
         ("crash", "goal_pricing_failed"),
+        ("no_transfers", "goal_pricing_transfers_missing"),
         ("timeout", "goal_pricing_timeout"),
     ],
 )
@@ -206,9 +207,11 @@ def test_whole_batch_falls_back_after_formal_worker_failure(
         portable["technical_data"] = manifest
         path.write_text(json.dumps(portable), encoding="utf-8")
     prepare_remote(archive, (NOW - timedelta(minutes=1)).isoformat())
-    if mode in {"crash", "timeout"}:
+    if mode in {"crash", "no_transfers", "timeout"}:
 
         def broken_worker(*_):
+            if mode == "no_transfers":
+                return dict(reason_code=reason)
             if mode == "crash":
                 raise subprocess.CalledProcessError(2, "worker")
             raise subprocess.TimeoutExpired("worker", 0.01)
diff --git a/tests/test_t155_people_identity.py b/tests/test_t155_people_identity.py
index 61814db2c..57c915a98 100644
--- a/tests/test_t155_people_identity.py
+++ b/tests/test_t155_people_identity.py
@@ -623,4 +623,7 @@ def test_predictions_do_not_read_people_projections():
         r"\b(?:people_as_of|PlayerTransfer|TeamSquadSnapshot|CoachTenure|PeopleBase|"
         r"player_transfers|team_squad_snapshots|coach_tenures|stats_people_\w+)\b"
     )
-    assert paths and not [path for path in paths if banned.search(path.read_text(encoding="utf-8"))]
+    # T263-2 gives the new model one input from the stored transfer list. One file reads it.
+    allowed = source / "predict/goal_pricing/t263_transfers.py"
+    assert allowed in paths
+    assert [path for path in paths if banned.search(path.read_text(encoding="utf-8"))] == [allowed]
diff --git a/tests/test_t1646_audit_copy_consumers.py b/tests/test_t1646_audit_copy_consumers.py
index 564326ebc..adf4b1927 100644
--- a/tests/test_t1646_audit_copy_consumers.py
+++ b/tests/test_t1646_audit_copy_consumers.py
@@ -10,6 +10,7 @@ from sfc_publication_support import git
 from zucai import identity_trial
 from zucai.cloud_predict import _goal_pricing_technical_source
 from zucai.predict.experiments.injury_command import _input_hashes
+from zucai.predict.goal_pricing.t263_transfers import MANIFEST
 from zucai.predict.goal_pricing.technical import TechnicalRestoreError
 from zucai.stats_archive import ROWS_MANIFEST
 
@@ -34,6 +35,7 @@ def test_prediction_reopens_numbered_receipts_from_its_frozen_commit(tmp_path, t
         ROWS_MANIFEST: b"{}\n",
         SHARDS[0]: b"record_key\nfirst\n",
         SHARDS[1]: b"record_key\nsecond\n",
+        MANIFEST: b'{"shards": {}}\n',
         "state/audit/stats_ingest_audit/000000.csv": b"not a numbered audit\n",
     }
     for key, body in payloads.items():
@@ -64,6 +66,7 @@ def test_prediction_reopens_numbered_receipts_from_its_frozen_commit(tmp_path, t
         assert {(restored / key).read_bytes() for key in SHARDS} == {
             payloads[key] for key in SHARDS
         }
+        assert (restored / MANIFEST).read_bytes() == payloads[MANIFEST]
         assert not (restored / AUDIT).exists()
         assert not (restored / "state/audit/stats_ingest_audit/000000.csv").exists()
 
diff --git a/tests/test_t164_daily.py b/tests/test_t164_daily.py
index 9eafba6a7..ae7fd507c 100644
--- a/tests/test_t164_daily.py
+++ b/tests/test_t164_daily.py
@@ -20,6 +20,7 @@ from test_t147_goal_pricing_daily import (
 )
 from test_t149_goal_pricing_formal import _shell
 from test_t164_version_parameters import selected_document
+from test_t263_transfers import write_transfers
 from test_train_output_t16 import training_db
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing import formal, manual_lists, t157_model, t164_daily, technical
@@ -45,6 +46,7 @@ def test_daily_full_version_uses_replay_inference_and_freezes_all_current_inputs
         params["selected_configuration"].update(personnel_mode="expected", use_absence_counts=False)
     if version == "t164-v4":
         params["selected_configuration"]["extras"] = [*EXTRAS]
+        write_transfers(daily_database.parent)
     path = tmp_path / f"goal_pricing_{version}.json"
     write_version_parameters(path, params)
     config = read_version_parameters(version, path=path)
diff --git a/tests/test_t245_full_replay.py b/tests/test_t245_full_replay.py
index 44507f867..c8de2f194 100644
--- a/tests/test_t245_full_replay.py
+++ b/tests/test_t245_full_replay.py
@@ -16,6 +16,7 @@ from zucai.db import get_engine, session_scope
 from zucai.models import MatchStat
 from zucai.predict.base import utc
 from zucai.predict.goal_pricing import t150_absences, t164_replay
+from zucai.predict.goal_pricing.t263_transfers import list_files
 from zucai.stats_audit import audit_files
 
 VERSION = "t164-v99"
@@ -96,6 +97,8 @@ def _windows(monkeypatch, dates):
 @pytest.fixture
 def inputs(archive, tmp_path, monkeypatch):
     """Everything replaced here belongs to the sample. The program itself stays untouched."""
+    from test_t263_transfers import write_transfers
+
     _add_ablated_metrics(archive)
     _windows(monkeypatch, WINDOWS)
     monkeypatch.setattr(t150_absences, "EXAMPLE", "fd:target")
@@ -133,11 +136,13 @@ def inputs(archive, tmp_path, monkeypatch):
     monkeypatch.setattr(t164_replay, "T157_SELECTION_SHA", _digest(selection))
 
     base = archive.parent
+    write_transfers(base)
     ingest = base / "state/audit/stats_ingest_audit.csv"
     sidecars = (
         base / "state/stats_rows_manifest.json",
         base / "state/audit/injuries_ingest_audit.csv",
         *(audit_files(ingest) or [ingest]),
+        *list_files(base),
     )
     receipt = tmp_path / "reconstruction.json"
     _save(
diff --git a/tests/test_t263_absent_minutes.py b/tests/test_t263_absent_minutes.py
index 322fed484..4bcdc0f08 100644
--- a/tests/test_t263_absent_minutes.py
+++ b/tests/test_t263_absent_minutes.py
@@ -18,6 +18,7 @@ from zucai.predict.goal_pricing.version_parameters import EXTRAS
 
 NOW = utc("2025-03-01T00:00:00Z")
 FOUR = "roster", "on_pitch", "shape", "video"
+FIVE = (*FOUR, "absent_minutes")
 TAUGHT = {
     "absence_own_known",
     "absence_other_known",
@@ -99,7 +100,7 @@ def _named(trial, rows):
 
 
 def test_columns_can_only_cost_own_goals_and_add_the_opponents():
-    trial = _trial()
+    trial = _trial(FIVE)
     # The last columns are the ones whose slopes cannot go below 0.
     assert model._full_personnel_fields(trial)[1][-2:] == model._MINUTES
     assert _named(trial, _rows(trial, 2.0, 0.5)) == [[1, -2, 1, 0.5], [1, -0.5, 1, 2]]
@@ -248,14 +249,14 @@ def test_versions_frozen_before_these_inputs_learn_each_half_alone():
 def test_versions_without_this_input_never_mention_it(injury_database):
     context, target = _small_fold(injury_database)
     fold, targets = context.fold, [target]
-    five, four = (fold.inputs(_trial(extras), targets)[0] for extras in (EXTRAS, FOUR))
+    five, four = (fold.inputs(_trial(extras), targets)[0] for extras in (FIVE, FOUR))
     for side in ("home", "away"):
         assert "absent_minutes" not in four["personnel"][side]["extras"]
         del five["personnel"][side]["extras"]["absent_minutes"]
     assert five == four
-    for extras in (EXTRAS, FOUR):
+    for extras in (FIVE, FOUR):
         said = fold.predict(_trial(extras), targets)[0]["t164_fit"]
-        assert ("usual_absent_minutes" in said) == (extras == EXTRAS)
+        assert ("usual_absent_minutes" in said) == (extras == FIVE)
 
 
 def test_report_says_where_the_minutes_were_known():
@@ -298,7 +299,8 @@ def test_health_check_counts_listed_sides_and_whom_they_miss(monkeypatch):
     assert found == dict(sides=2, average=0.5) and asked == [("a", 1), ("b", 1), ("a", 2)]
     assert health_inputs._absent_minutes(players, [], NOW) == dict(sides=0, average=None)
     added = dict(years={}, month_utc="2025-03", on_pitch={}, absent_minutes=found)
-    assert _added(added)[-1].endswith(" 2 队次，平均缺 0.50 个踢满的人。")
+    added["transfers"] = dict(reason="没有名单")
+    assert _added(added)[-3].endswith(" 2 队次，平均缺 0.50 个踢满的人。")
 
 
 def test_health_check_reads_the_rosters_it_counts(injury_database, tmp_path, monkeypatch):
diff --git a/tests/test_t263_on_pitch.py b/tests/test_t263_on_pitch.py
index d7904f56a..b7e19165d 100644
--- a/tests/test_t263_on_pitch.py
+++ b/tests/test_t263_on_pitch.py
@@ -393,9 +393,10 @@ def test_every_input_starts_in_and_leaves_only_when_clearly_better_without():
     assert run({"shape": 0.0004})[0]["t164-b"] == EXTRAS
     kept = tuple(item for item in EXTRAS if item != "shape")
     assert run({"shape": 0.0006})[0]["t164-b"] == kept
-    # Together the other four cost enough. The missing men's minutes only ever leave alone.
+    # Together the others cost enough. The missing men's minutes only ever leave alone.
     assert run(dict.fromkeys(EXTRAS, 0.0004))[0]["t164-a"] == ("absent_minutes",)
-    assert run({"absent_minutes": 0.0006})[0]["t164-b"] == EXTRAS[:-1]
+    kept = tuple(item for item in EXTRAS if item != "absent_minutes")
+    assert run({"absent_minutes": 0.0006})[0]["t164-b"] == kept
     assert run(dict.fromkeys(EXTRAS, 0.01) | {"video": -0.01})[0]["t164-a"] == ("video",)
 
 
@@ -435,6 +436,10 @@ def test_columns_line_up_with_their_names_and_signed_signals_come_last():
         "other_today_defense",
         "own_absent_minutes",
         "other_absent_minutes",
+        "own_left_minutes",
+        "other_left_minutes",
+        "own_joined_minutes",
+        "other_joined_minutes",
     )
     assert own["own_recent_attack"] == 1 and own["other_recent_defense"] == -20
     assert own["own_today_attack"] == 3
@@ -481,8 +486,9 @@ def test_comparison_takes_each_input_out_alone():
         shape=(("roster", "shape"), ("roster",)),
         video=(("roster", "shape", "video"), ("roster", "shape")),
         absent_minutes=(("roster", "shape", "absent_minutes"), ("roster", "shape")),
+        transfers=(("roster", "shape", "transfers"), ("roster", "shape")),
     )
-    assert [plan[item].enabled for item in EXTRAS] == [True, False, True, False, False]
+    assert [plan[item].enabled for item in EXTRAS] == [True, False, True, False, False, False]
 
 
 def test_this_match_is_compared_at_the_month_start_and_before_kickoff():
@@ -700,7 +706,8 @@ def test_health_report_lists_only_the_years_that_have_something():
     years = {"2022": dict(bench=0), "2024": dict(bench=2, event_pages=1, stitched=1)}
     receipt = dict(matches=1, stints=2, players=24)
     listed = dict(sides=0, average=None)
-    added = dict(years=years, on_pitch=receipt, absent_minutes=listed)
+    moves = dict(rows=1, years={})
+    added = dict(years=years, on_pitch=receipt, absent_minutes=listed, transfers=moves)
     text = "\n".join(_added(dict(added, month_utc="2024-09-01T00:00:00+00:00")))
     assert "2022" not in text and "| 2024 | 2 | 1 | 0 | 0 | 1 |" in text
     assert "2024-09 用的在场攻防分" in text
@@ -716,8 +723,10 @@ def _small_fold(injury_database, **kwargs):
         load_corpus,
         prepare_fold,
     )
+    from test_t263_transfers import write_transfers
 
     _past_players(injury_database)
+    write_transfers(injury_database.parent)
     corpus = load_corpus(injury_database, with_absences=True)
     context = prepare_fold(
         corpus,
@@ -786,8 +795,12 @@ def test_added_inputs_leave_everything_else_of_a_fold_alone(injury_database):
         slots = fold.inputs(trial, targets)[0]["personnel"]
         for side in ("home", "away"):
             names = {*model._EXTRA_VALUES, "usual_matches", "nominal_attack", "nominal_defense"}
+            names |= {"nominal_joined_minutes"}
+            if "transfers" not in trial.extras:
+                names -= {"left_minutes", "joined_minutes", "nominal_joined_minutes"}
             names -= {"absent_minutes"} - {*trial.extras}
             assert set(slots[side].pop("extras")) == names
+            assert slots[side].pop("transfers", None) is None
         assert slots == plain
     readers = [
         context.personnel.lineups(fold.rows, at, 10, 180, 900, False, trial.extras)
@@ -819,7 +832,7 @@ def test_a_match_without_rosters_is_the_same_match_with_absences_left_out(injury
 
     def both(nominal):
         values = dict.fromkeys(model._EXTRA_VALUES, 0.5)
-        values.update(nominal_attack=nominal, nominal_defense=nominal)
+        values.update(nominal_attack=nominal, nominal_defense=nominal, nominal_joined_minutes=0.5)
         fold._target_inputs.clear()
         fold._personnel = lambda *_, **__: dict(home=dict(extras=values), away={})
         return [fold.predict(trial, [target], use_absences=use)[0] for use in (False, True)]
diff --git a/tests/test_t263_transfers.py b/tests/test_t263_transfers.py
new file mode 100644
index 000000000..a6f8abc23
--- /dev/null
+++ b/tests/test_t263_transfers.py
@@ -0,0 +1,695 @@
+"""T263-2: who has left a team and who has joined it. Synthetic transfers only."""
+
+import json
+import logging
+import sqlite3
+from contextlib import closing
+from datetime import timedelta
+from hashlib import sha256
+from types import SimpleNamespace
+
+import numpy as np
+import pytest
+import zstandard
+
+from sfc_publication_support import commit_report
+from test_cloud_predict import NOW as DAILY_NOW
+from test_cloud_predict import scheduled_archive as scheduled_archive
+from test_injuries_storage import injury_database as injury_database
+from test_t147_goal_pricing_daily import technical_case as technical_case
+from test_t150_expected import _history
+from test_t188_daily import daily_job as daily_job
+from test_t263_on_pitch import _match, _scores, _trial
+from test_train_output_t16 import training_db as training_db
+from zucai import cloud_predict, job_technical
+from zucai.predict.base import utc
+from zucai.predict.goal_pricing import health_inputs, technical
+from zucai.predict.goal_pricing import t164_expected_lineup as expected
+from zucai.predict.goal_pricing import t164_model as model
+from zucai.predict.goal_pricing.t164_expected_lineup import Game
+from zucai.predict.goal_pricing.t164_players import PlayerHistory
+from zucai.predict.goal_pricing.t263_transfers import (
+    MANIFEST,
+    TransferHistory,
+    TransfersMissing,
+    list_files,
+)
+from zucai.predict.goal_pricing.version_parameters import EXTRAS
+from zucai.stats_people_store import PEOPLE_COLUMNS
+
+NOW = utc("2024-09-01T00:00:00Z")
+OURS, OTHER, FOREIGN = 100, 200, 300  # Provider clubs. The first two are teams of ours.
+NUMBERS = ((1, OURS), (2, OTHER), (3, OTHER))
+BEFORE = EXTRAS[:-1]
+
+
+def move(player, date, origin, target, *, known=None, doubtful=0):
+    """One stored row. It is known the day after the move unless the test says otherwise."""
+    known = known or (utc(f"{date}T00:00Z") + timedelta(days=1)).isoformat()
+    return player, date, origin, target, known, doubtful
+
+
+def write_transfers(root, *moves):
+    """Put a list beside a database the way the archive keeps it: a description and one shard."""
+    columns = PEOPLE_COLUMNS["player_transfers"]
+    names = ("player_id", "transfer_date", "from_provider_team_id", "to_provider_team_id")
+    lines = []
+    for number, values in enumerate(moves or [move(900001, "2020-01-01", 900002, 900003)], 1):
+        row = dict.fromkeys(columns) | dict(id=number, provider="apif", record_key=str(number))
+        row |= dict(zip((*names, "available_utc", "suspicious_date"), values, strict=True))
+        text = json.dumps([row[name] for name in columns], ensure_ascii=False, separators=",:")
+        lines.append(f"{text}\n".encode())
+    body = b"".join(lines)
+    packed, content = zstandard.ZstdCompressor().compress(body), sha256(body).hexdigest()
+    shard = dict(
+        tag="stats-raw-202612",
+        name=f"stats-people-player_transfers-{content[:16]}.jsonl.zst",
+        sha256=sha256(packed).hexdigest(),
+        size=len(packed),
+        columns=[*columns],
+        rows=len(lines),
+        content_sha256=content,
+    )
+    (root / "state").mkdir(exist_ok=True)
+    (root / "state" / f"{shard['sha256']}.jsonl.zst").write_bytes(packed)
+    block = dict(version=1, shards=dict(player_transfers=shard), raw_archives=[])
+    (root / MANIFEST).write_text(json.dumps(block), encoding="utf-8")
+    return shard
+
+
+def _game(days, minutes, *, bench=(), now=NOW):
+    """A match that many days before ``now``. The first eleven names started."""
+    men = tuple(minutes)
+    return Game(now - timedelta(days=days), "英超", men[:11], {}, dict(minutes), set(), bench=bench)
+
+
+def _eleven(*others, minutes=90):
+    return dict.fromkeys((*others, *range(1, 12 - len(others))), minutes)
+
+
+@pytest.mark.parametrize(
+    "moves,left",
+    [
+        ([move(7, "2024-07-01", OURS, OTHER)], True),
+        ([move(7, "2024-07-01", OURS, None)], True),  # Released, or retired.
+        ([move(7, "2024-07-01", OURS, OTHER), move(7, "2024-07-01", OURS, FOREIGN)], True),
+        # Known one second before the question, and exactly at it.
+        ([move(7, "2024-08-30", OURS, OTHER, known="2024-08-31T23:59:59Z")], True),
+        ([move(7, "2024-08-30", OURS, OTHER, known="2024-09-01T00:00:00Z")], False),
+        # Lent out and back again. Back and sold on the same day: he left with the first loan.
+        ([move(7, "2024-06-20", OURS, OTHER), move(7, "2024-08-01", OTHER, OURS)], False),
+        (
+            [
+                move(7, "2024-06-20", OURS, OTHER),
+                move(7, "2024-08-01", OTHER, OURS),
+                move(7, "2024-08-01", OURS, FOREIGN),
+            ],
+            True,
+        ),
+        # He played for us after that move, so it cannot be the one that took him away.
+        ([move(7, "2024-05-01", OURS, OTHER)], False),
+        ([move(7, "2024-07-01", FOREIGN, OTHER)], False),
+        # His loan was ended and renewed on one day. The two rows cancel out.
+        ([move(7, "2024-07-01", OURS, OTHER), move(7, "2024-07-01", OTHER, OURS)], False),
+        ([move(7, "2024-07-01", OURS, OURS)], False),
+        ([move(7, "2024-07-01", OURS, OTHER, doubtful=1)], False),
+    ],
+)
+def test_a_man_is_gone_after_a_known_move_away_from_this_club(moves, left):
+    games = [_game(100, _eleven(), bench=(12,)), _game(107, _eleven(13))]
+    sold = [move(player, "2024-07-01", OURS, OTHER) for player in (12, 13, 99)]
+    moves = TransferHistory([*moves, *sold], NUMBERS)
+    # A substitute who never came on counts too. Man 99 was not on any of these sheets.
+    assert moves.gone(1, NOW, games) == ({7, 12, 13} if left else {12, 13})
+    assert moves.gone(1, NOW, []) == moves.gone(4, NOW, games) == frozenset()
+
+
+def _clubs():
+    """Ten matches of ours, and ten of one other club that we hold under two team rows."""
+    ours = [_game(3 + 7 * i, _eleven(8) | ({12: 45} if i < 5 else {})) for i in range(10)]
+    regular = [_game(60 + 7 * i, {21: 90, 22: 90 * (i % 2), 25: 90, 1: 90}) for i in range(10)]
+    regular[3].minutes[21] = 120  # Extra time does not make more than one match.
+    return {1: ours, 2: regular[::2], 3: regular[1::2]}
+
+
+def _evidence(moves, *, at=NOW, missing=(), teams=None, numbers=NUMBERS):
+    teams, asked = teams or _clubs(), []
+
+    def recent(team, when):
+        asked.append((team, when))
+        return [game for game in teams.get(team, ()) if game.kickoff < when][:10]
+
+    moves = moves if isinstance(moves, TransferHistory) else TransferHistory(moves, numbers)
+    games = recent(1, at)
+    values, who = moves.evidence(1, at, games, moves.gone(1, at, games), missing, recent, {})
+    return values, who, asked[1:]
+
+
+def test_minutes_that_went_and_minutes_that_came():
+    moves = [
+        move(8, "2024-08-30", OURS, OTHER),
+        move(12, "2024-08-30", OURS, None),
+        move(21, "2024-08-01", OTHER, OURS),
+        move(22, "2024-08-01", OTHER, OURS),
+        move(1, "2024-08-02", OTHER, OURS),  # Plays every minute here already.
+        move(23, "2024-08-03", FOREIGN, OURS),  # We hold no match of his old club.
+        move(24, "2024-08-03", None, OURS),
+        move(25, "2024-06-01", OTHER, OURS),  # Longer here than these ten matches reach back.
+        move(26, "2024-08-05", OTHER, OURS),
+        move(26, "2024-08-06", OURS, FOREIGN),  # Gone again.
+    ]
+    values, who, asked = _evidence(moves)
+    assert values["left_minutes"] == pytest.approx(1 + 5 * 45 / 900)
+    assert values["joined_minutes"] == values["nominal_joined_minutes"] == pytest.approx(1.5)
+    assert who["left"] == [dict(player_id=8, minutes=1.0), dict(player_id=12, minutes=0.25)]
+    came = {man["player_id"]: man["minutes"] for man in who["joined"]}
+    assert came == pytest.approx({1: 0.0, 21: 1.0, 22: 0.5, 23: None, 24: None})
+    # His old club is asked as it was on the day he moved, under both of its team rows, once.
+    assert sorted(asked) == [
+        (team, utc(f"2024-08-0{day}T00:00Z")) for team in (2, 3) for day in (1, 2)
+    ]
+    # A newcomer on today's list does not play today. Leaving absences out puts him back.
+    values, _, _ = _evidence(moves, missing=[21, 8])
+    assert values["joined_minutes"] == pytest.approx(0.5)
+    assert values["nominal_joined_minutes"] == pytest.approx(1.5)
+    assert values["left_minutes"] == pytest.approx(1.25)
+
+
+def test_several_rows_of_one_day_are_one_move():
+    moves = [
+        move(21, "2024-08-01", OTHER, OURS),
+        move(21, "2024-08-01", OURS, None),  # Signed and released.
+        move(22, "2024-08-01", OTHER, OURS),
+        move(22, "2024-08-01", OTHER, FOREIGN),  # Two destinations: he left, not where to.
+        move(25, "2024-08-01", OTHER, OURS),
+        move(25, "2024-08-01", FOREIGN, OURS),  # Two origins: he is here, not from where.
+    ]
+    values, who, _ = _evidence(moves)
+    assert who == dict(left=[], joined=[dict(player_id=25, minutes=None)])
+    assert values["joined_minutes"] == values["nominal_joined_minutes"] == 0
+
+
+def test_the_last_ten_matches_of_his_old_club_count_across_its_two_rows():
+    teams = {
+        1: _clubs()[1],
+        2: [_game(80 + 7 * i, _eleven(30)) for i in range(10)],  # The older ones, without him.
+        3: [_game(35 + 7 * i, _eleven(21)) for i in range(6)],
+    }
+    values, _, _ = _evidence([move(21, "2024-08-01", OTHER, OURS)], teams=teams)
+    assert values["joined_minutes"] == pytest.approx(0.6)
+
+
+def test_only_the_last_half_year_counts_and_starters_play_ninety_without_a_page():
+    """Three matches within 180 days, one just outside, at his new club and at his old one."""
+    ours = [_game(days, _eleven(12)) for days in (3, 90, 180)] + [_game(181, _eleven(13))]
+    for game in ours:
+        game.minutes.clear()
+    moves = [
+        move(12, "2024-08-30", OURS, OTHER),
+        move(13, "2024-08-30", OURS, OTHER),  # Last seen 181 days ago.
+        move(21, "2024-03-05", OTHER, OURS),  # The day of the oldest match that counts.
+        move(22, "2024-03-04", OTHER, OURS),
+    ]
+    joined = utc("2024-03-05T00:00Z")
+    for oldest, there in ((180, 1.0), (181, None)):
+        old = [_game(days, _eleven(21, 22), now=joined) for days in (1, 2, oldest)]
+        values, who, _ = _evidence(moves, teams={1: ours, 2: old})
+        assert values["left_minutes"] == 1 and values["joined_minutes"] == (there or 0)
+        assert who["left"] == [dict(player_id=12, minutes=1.0)]
+        assert who["joined"] == [dict(player_id=21, minutes=there)]
+    # Two matches in the half year are too few, however many came before them.
+    few = {1: [ours[0], ours[1], *(_game(181 + i, _eleven(12)) for i in range(8))]}
+    assert _evidence(moves, teams=few)[1] is None
+
+
+def test_unknown_is_not_nobody():
+    nobody = dict(left_minutes=0.0, joined_minutes=0.0, nominal_joined_minutes=0.0)
+    listed = [move(99, "2024-08-01", OTHER, OURS, known="2024-08-31T23:59:59Z")]
+    assert _evidence(listed)[0] == nobody
+    # The list first names this club at the very moment of the question, or never. A row
+    # with the same club twice names nobody's move.
+    late = move(99, "2024-08-01", OTHER, OURS, known=NOW.isoformat())
+    for moves in ([late], [move(98, "2024-08-01", OURS, OURS)], []):
+        values, who, _ = _evidence([move(99, "2024-08-01", OTHER, FOREIGN), *moves])
+        assert values == dict.fromkeys(nobody) and who is None
+    assert _evidence(listed, numbers=((2, OTHER),))[0] == dict.fromkeys(nobody)
+    short = _clubs()
+    short[1] = short[1][:2]
+    assert _evidence(listed, teams=short)[0] == dict.fromkeys(nobody)
+
+
+def test_the_past_answers_the_same_without_what_came_later():
+    rng = np.random.default_rng(263)
+    clubs, days = [OURS, OTHER, FOREIGN, None], np.arange(200)
+    rows = []
+    for _ in range(400):
+        date = utc("2024-02-20T00:00Z") + timedelta(days=int(rng.choice(days)))
+        known = date + timedelta(days=int(rng.integers(1, 20)))
+        origin, target = rng.choice(4, 2)
+        rows.append(
+            move(
+                int(rng.integers(1, 30)),
+                date.date().isoformat(),
+                clubs[origin],
+                clubs[target],
+                known=known.isoformat(),
+                doubtful=int(rng.integers(10) == 0),
+            )
+        )
+    whole = TransferHistory(rows, NUMBERS)
+    reversed_rows = TransferHistory(rows[::-1], NUMBERS[::-1])
+    differ = 0
+    for day in range(0, 90, 6):
+        at = NOW - timedelta(days=day)
+        cut = whole.truncated(at)
+        known = [row for row in rows if utc(row[4]) < at]
+        answers = [_evidence(x, at=at)[:2] for x in (whole, cut, reversed_rows)]
+        answers.append(_evidence(known, at=at)[:2])
+        assert all(answer == answers[0] for answer in answers)
+        # The shortened list has forgotten what came later, whenever it is asked.
+        later = at + timedelta(days=12)
+        assert _evidence(cut, at=later)[:2] == _evidence(known, at=later)[:2]
+        differ += answers[0] != _evidence(whole, at=later)[:2]
+    assert differ > 5
+
+
+def _engine(moves=None, **changes):
+    from zucai.predict.goal_pricing.t164_players import _Squads
+
+    engine, target, positions = _history(**changes)
+    at, scores = target["kickoff_utc"], _scores()
+    engine.pitch = SimpleNamespace(clocks=lambda members: [], page=lambda members, when: None)
+    engine.scores_at, engine.pitch_receipts = lambda when: scores, {}
+    if moves is not None:
+        engine.transfers = TransferHistory(moves, NUMBERS, dict(sha256="0" * 64, rows=len(moves)))
+        engine._played_before = {}
+    squads = _Squads(
+        {p: (p / 10, p / 12) for p in positions},
+        {1: ()},
+        expected.month_of(at),
+        180,
+        10,
+        rosters={},
+        player_positions=positions,
+    )
+
+    def slot(missing=(), details=True, late=timedelta(0)):
+        return engine.evidence(target, 1, at + late, missing, None, squads, None, details=details)
+
+    return engine, target, slot
+
+
+def test_departed_men_are_neither_guessed_nor_missed():
+    sold = [move(2, "2024-10-14", OURS, OTHER, known="2024-10-14T12:00:00Z")]
+    plain, _, before = _engine()
+    engine, target, after = _engine(sold)
+    assert target["kickoff_utc"] == utc("2024-10-15T12:00Z")
+    assert 2 in before()["expected_lineup"]["starters"]
+    slot = after()
+    guess = slot["expected_lineup"]
+    assert 2 not in guess["starters"] and len(guess["starters"]) == 11
+    # Without today's absences he is still gone. A listed man who left is not a missing man.
+    assert 2 not in guess["without_missing"] and guess["would_start"] == []
+    listed = after([2, 3])
+    assert listed["expected_lineup"]["would_start"] == [3]
+    assert listed["extras"]["absent_minutes"] == 1 == before([3])["extras"]["absent_minutes"]
+    assert before([2, 3])["extras"]["absent_minutes"] == 2
+    assert slot["extras"]["left_minutes"] == 1 and slot["extras"]["joined_minutes"] == 0
+    assert slot["transfers"]["left"] == [dict(player_id=2, minutes=1.0)]
+    assert slot["extras"]["defenders"] is None or slot["extras"]["defenders"] <= 0
+    # Known on the day itself is too late: nobody could have read it before the match.
+    late = [move(2, "2024-10-14", OURS, OTHER, known=target["kickoff_utc"].isoformat())]
+    assert _engine(late)[2]()["expected_lineup"] == before()["expected_lineup"]
+    assert "transfers" not in before() and "left_minutes" not in before()["extras"]
+    assert engine.receipts()["transfers"] == dict(sha256="0" * 64, rows=1)
+    assert "transfers" not in plain.receipts()
+    training = after(details=False)
+    assert "transfers" not in training
+    assert training["extras"].items() <= slot["extras"].items()
+
+
+def test_nothing_learned_after_the_kickoff_is_used():
+    """However late a match is asked about, only what was known before it counts."""
+    sold = [move(2, "2024-10-14", OURS, OTHER, known="2024-10-15T12:00:01Z")]
+    engine, target, slot = _engine(sold)
+    kickoff, late = target["kickoff_utc"], timedelta(days=30)
+    assert slot(late=late) == slot()
+    assert slot(late=late)["extras"]["left_minutes"] is None
+    assert engine.transfers.gone(1, kickoff + late, engine.recent(1, kickoff)) == {2}
+
+
+def test_a_man_who_left_while_he_was_out_does_not_return():
+    sold = [move(3, "2024-10-14", OURS, OTHER, known="2024-10-14T12:00:00Z")]
+    for moves, back in ((None, [3, 4]), (sold, [4])):
+        engine, target, slot = _engine(moves)
+        engine.recent(1, target["kickoff_utc"])[0].missing.update((3, 4))
+        assert slot()["expected_lineup"]["returning"] == back
+
+
+def test_the_guess_is_taught_with_the_same_men_it_is_made_from():
+    """Man 2 leaves on the eve of match 289. Until then he is a candidate."""
+    sold = [move(2, "2024-10-14", OURS, OTHER, known="2024-10-14T12:00:00Z")]
+    engine, target, _ = _engine(sold)
+    rows = [row for _, row, _ in (ref for ref, _ in engine.teams[1])]
+    at = target["kickoff_utc"]
+    for row, there in ((rows[270], True), (rows[288], False)):
+        kickoff = row["kickoff_utc"]
+        ids, x = engine._label_design(row, "home", set())
+        assert (2 in ids) == there
+        lines = engine.positions(expected.month_of(kickoff))
+        result = engine._predict(row, 1, kickoff, engine.recent(1, kickoff), (), lines, False)
+        assert (2 in result["starters"]) == there
+        kept = engine._pending[row["match_id"], 1]
+        assert kept[4] == ids and np.array_equal(kept[5], x)
+        # The kept design is the one the later label join reads.
+        again, same = engine._label_design(row, "home", set())
+        assert again is kept[4] and same is kept[5]
+    changed = engine.models_at(expected.month_of(at) + timedelta(days=31))
+    assert changed != _engine()[0].models_at(expected.month_of(at) + timedelta(days=31))
+
+
+def _slot(left, joined, nominal=None):
+    nominal = joined if nominal is None else nominal
+    return dict(
+        extras=dict(left_minutes=left, joined_minutes=joined, nominal_joined_minutes=nominal)
+    )
+
+
+def test_columns_can_only_cost_the_team_that_lost_men_and_help_the_one_that_gained():
+    trial, two = _trial(("transfers",)), ((1, 1), (1, 1))
+    names = [f"{who}_{what}_minutes" for what in ("left", "joined") for who in ("own", "other")]
+    flags, signals = model._full_personnel_fields(trial)
+    # The slopes of the last columns cannot go below 0.
+    assert signals[-4:] == tuple(names)
+
+    def columns(home, away, counts=two, **options):
+        options = dict(use_absences=True, disabled=set()) | options
+        rows = model._full_personnel_columns(trial, counts, dict(home=home, away=away), **options)
+        rows = [dict(zip((*flags, *signals), row, strict=True)) for row in rows]
+        return [[row[name] for name in names] for row in rows], [
+            [row[f"{name}_known"] for name in names] for row in rows
+        ]
+
+    values, known = columns(_slot(2.0, 0.5), _slot(0.25, 3.0))
+    assert values == [[-2.0, 0.25, 0.5, -3.0], [-0.25, 2.0, 3.0, -0.5]]
+    assert known == [[1] * 4] * 2
+    # Needs no absence list of today. An unknown side is not a side that nobody left.
+    unlisted = ((np.nan, 1), (1, np.nan))
+    values, known = columns(_slot(None, None), _slot(0.25, 3.0), unlisted)
+    assert values == [[0, 0.25, 0, -3.0], [-0.25, 0, 3.0, 0]]
+    assert known == [[0, 1, 0, 1], [1, 0, 1, 0]]
+    listed = _slot(2.0, 0.5, nominal=1.5)
+    assert columns(listed, _slot(0.25, 3.0))[0][0][2] == 0.5
+    assert columns(listed, _slot(0.25, 3.0), use_absences=False)[0][0][2] == 1.5
+    # Leagues do not lend these slopes to cups. Cups have enough of their own.
+    assert not {*names} & model._LEAGUE_TAUGHT
+    before = sum(model._full_personnel_fields(_trial(BEFORE)), ())
+    after = sum(model._full_personnel_fields(_trial(EXTRAS)), ())
+    added = [name for name in after if name not in before]
+    assert added == [f"{name}_known" for name in names] + names
+    assert [name for name in after if name in before] == [*before]
+
+
+def test_only_a_version_that_reads_transfers_opens_the_list(injury_database):
+    from test_t263_on_pitch import _small_fold
+
+    context, target = _small_fold(injury_database, component_cache={}, feature_cache={})
+    fold, targets = context.fold, [target]
+    before = fold.inputs(_trial(BEFORE), targets)[0]
+    assert "transfers" not in json.dumps(before, default=str)
+    assert "left_minutes" not in json.dumps(before, default=str)
+    (injury_database.parent / MANIFEST).unlink()
+    with pytest.raises(TransfersMissing, match="转会名单"):
+        fold.inputs(_trial(), targets)
+    write_transfers(injury_database.parent)
+    after = fold.inputs(_trial(), targets)[0]
+    for side in ("home", "away"):
+        extras = after["personnel"][side]["extras"]
+        for name in ("left_minutes", "joined_minutes", "nominal_joined_minutes"):
+            assert extras.pop(name) is None  # The made-up list names other clubs.
+        assert after["personnel"][side].pop("transfers") is None
+    assert after == before
+    # The training rows of both versions go through one cache.
+    row, trials = fold.rows[-1], (_trial(BEFORE), _trial())
+    kept = [fold._training_evidence(trial, row, row["kickoff_utc"]) for trial in trials]
+    assert kept[0] is not kept[1] and fold.personnel_cache_hits == 0
+
+
+def test_a_past_cutoff_drops_later_rows_of_the_list(injury_database):
+    early, late = move(8, "2024-08-01", OURS, OTHER), move(9, "2024-09-20", OURS, OTHER)
+    write_transfers(injury_database.parent, early, late)
+    players = PlayerHistory.read(injury_database, full_metrics=True)
+    whole, past = (archive.transfers._moves for archive in (players, players.truncated(NOW)))
+    assert (whole[:, 0].tolist(), past[:, 0].tolist()) == ([8, 9], [8])
+
+
+def test_a_damaged_list_is_a_missing_list(injury_database):
+    shard = write_transfers(injury_database.parent)
+    assert TransferHistory.read(injury_database).receipt == dict(sha256=shard["sha256"], rows=1)
+    path = list_files(injury_database.parent)[1]
+    path.write_bytes(path.read_bytes()[:-1])
+    with pytest.raises(TransfersMissing, match="SHA256"):
+        TransferHistory.read(injury_database)
+    path.unlink()
+    with pytest.raises(TransfersMissing, match="本地缺少"):
+        TransferHistory.read(injury_database)
+
+
+@pytest.mark.parametrize(
+    "damage", [None, "no description", "no shard", "wrong bytes", "something nobody thought of"]
+)
+def test_restore_puts_the_list_beside_the_database_and_never_fails_for_it(
+    technical_case, tmp_path, damage, caplog
+):
+    frozen, manifest, release, _ = technical_case
+    root, store = tmp_path / "restored", tmp_path / "kept"
+    root.mkdir(), store.mkdir()
+    shard = write_transfers(store)
+    if damage != "no description":
+        (root / "state").mkdir()
+        (root / MANIFEST).write_bytes((store / MANIFEST).read_bytes())
+    asked = []
+
+    def download(tag, name, path):
+        if name != shard["name"]:
+            return release.download(tag, name, path)
+        asked.append((tag, name))
+        if damage == "no shard":
+            raise OSError("附件取不到")
+        if damage == "something nobody thought of":
+            raise KeyError(name)
+        packed = list_files(store)[1].read_bytes()
+        path.write_bytes(packed[::-1] if damage == "wrong bytes" else packed)
+        return path
+
+    with caplog.at_level(logging.WARNING):
+        inputs = technical.restore_technical_database(
+            frozen, root / "zucai.db", manifest, release=SimpleNamespace(download=download)
+        )
+    assert technical.read_technical_inputs(root / "zucai.db") == inputs
+    assert len(asked) == (damage != "no description")
+    assert ("转会名单没有还原" in caplog.text) == bool(damage)
+    if damage is None:
+        assert TransferHistory.read(root / "zucai.db").receipt["rows"] == 1
+    else:
+        with pytest.raises(TransfersMissing):
+            TransferHistory.read(root / "zucai.db")
+
+
+@pytest.mark.parametrize("seconds", [60, 0.001])
+def test_a_list_that_hangs_costs_the_day_only_the_list(daily_job, monkeypatch, caplog, seconds):
+    archive, params, state, release = daily_job
+    shard = write_transfers(archive)
+    kept = release.root / shard["tag"] / shard["name"]
+    kept.parent.mkdir(parents=True, exist_ok=True)
+    list_files(archive)[1].rename(kept)
+    feed = json.loads((archive / "feed_manifest.json").read_bytes())
+    feed["files"][MANIFEST] = sha256((archive / MANIFEST).read_bytes()).hexdigest()
+    (archive / "feed_manifest.json").write_text(json.dumps(feed), encoding="utf-8")
+    commit_report(archive, (DAILY_NOW - timedelta(seconds=30)).isoformat())
+    monkeypatch.setattr(job_technical, "TRANSFER_SECONDS", seconds)
+    with caplog.at_level(logging.WARNING):
+        result = cloud_predict.run(
+            archive, params, "263-1", production_state=state, technical_cache=release.root
+        )
+    # The sample is too small for t148-v1. The version before it reads the same library.
+    assert (result["formal_model"], result["formal_model_version"]) == ("goal-pricing", "t142-v1")
+    root = state / "technical"
+    assert "reason" not in json.loads((root / "receipt.json").read_bytes())
+    assert ("转会名单没有还原" in caplog.text) == (seconds < 1)
+    if seconds < 1:
+        with pytest.raises(TransfersMissing):
+            TransferHistory.read(root / "restored.db")
+    else:
+        assert TransferHistory.read(root / "restored.db").receipt["rows"] == 1
+
+
+def test_an_archive_from_before_the_list_fetches_nothing(daily_job, monkeypatch):
+    archive, params, state, release = daily_job
+    started = []
+    monkeypatch.setattr(job_technical, "_fetch_transfers", started.append)
+    cloud_predict.run(
+        archive, params, "263-1", production_state=state, technical_cache=release.root
+    )
+    assert "reason" not in json.loads((state / "technical/receipt.json").read_bytes())
+    assert not started
+
+
+def test_restore_command_takes_the_list_along(technical_case, tmp_path):
+    frozen, manifest, release, _ = technical_case
+    shard = write_transfers(tmp_path)
+    description, packed = list_files(tmp_path)
+    (manifest.parent / description.name).write_bytes(description.read_bytes())
+    kept = release.root / shard["tag"] / shard["name"]
+    kept.parent.mkdir(parents=True, exist_ok=True)
+    kept.write_bytes(packed.read_bytes())
+    out = tmp_path / "restored"
+    options = {"database": frozen, "manifest": manifest, "shard-cache": release.root, "out": out}
+    assert not technical.main([f"--{name}={value}" for name, value in options.items()])
+    assert TransferHistory.read(out / "zucai.db").receipt["rows"] == 1
+
+
+def test_an_exam_records_the_list_it_read(tmp_path):
+    from zucai.predict.goal_pricing.t245_restore import ROWS, sidecars
+
+    audits = [f"state/audit/{name}_ingest_audit.csv" for name in ("injuries", "stats")]
+    (tmp_path / "state/audit").mkdir(parents=True)
+    for name in (ROWS, *audits):
+        (tmp_path / name).write_text(name, encoding="utf-8")
+    database = tmp_path / "zucai.db"
+    assert {*sidecars(database)} == {ROWS, *audits}  # An archive from before this list.
+    write_transfers(tmp_path)
+    _, shard = list_files(tmp_path)
+    found = sidecars(database)
+    assert {*found} == {ROWS, *audits, MANIFEST, f"state/{shard.name}"}
+    assert found[f"state/{shard.name}"] == sha256(shard.read_bytes()).hexdigest()
+    shard.unlink()
+    with pytest.raises(FileNotFoundError):
+        sidecars(database)
+
+
+def test_an_exam_stops_when_its_list_cannot_be_fetched(tmp_path, monkeypatch):
+    from zucai import cloud_feeds
+    from zucai.predict.goal_pricing import t245_restore
+
+    kept, asked = tmp_path / "kept", []
+    kept.mkdir()
+    write_transfers(kept)
+
+    def feeds(archive, source):
+        source.write_bytes(b"")
+        if archive == kept:
+            (source.parent / "state").mkdir()
+            (source.parent / MANIFEST).write_bytes((archive / MANIFEST).read_bytes())
+
+    def lost(tag, name, path):
+        asked.append(name)
+        raise OSError("附件取不到")
+
+    # The daily restore only warns about the list and goes on.
+    monkeypatch.setattr(cloud_feeds, "restore_feeds", feeds)
+    monkeypatch.setattr(technical, "restore_technical_database", lambda *_, **__: None)
+    release = SimpleNamespace(download=lost)
+    for archive in (tmp_path / "older", kept):
+        root = tmp_path / f"root-{archive.name}"
+        root.mkdir()
+        if archive == kept:
+            with pytest.raises(OSError, match="附件取不到"):
+                t245_restore._restore(archive, root, release)
+        else:
+            t245_restore._restore(archive, root, release)
+            assert not asked and not (root / "feeds.db").exists()
+    assert len(asked) == 1
+
+
+def test_report_says_where_the_moves_were_known():
+    from zucai.predict.goal_pricing.t182_selection_audit import _availability
+
+    target, venues = dict(home_id=1, away_id=2), SimpleNamespace(classify=lambda row: None)
+    rest = dict(motivation={}, absence={}, form=dict.fromkeys(("home", "away"), dict(windows={})))
+    for left, known in ((0.0, True), (0.4, True), (None, False)):
+        inputs = dict(rest, personnel=dict(home={}, away=_slot(left, 0.0)))
+        found = _availability(target, inputs, (set(), set(), set(), set()), venues)
+        assert found["transfers"] is known
+
+
+def test_health_check_counts_the_sides_and_the_men_by_year(monkeypatch):
+    from zucai.predict.goal_pricing.health_report import _added
+
+    class Reader:
+        def __init__(self, *_):
+            self.teams = _clubs()
+
+        def recent(self, team, at):
+            return [game for game in self.teams.get(team, ()) if game.kickoff < at][:10]
+
+    monkeypatch.setattr(health_inputs, "ExpectedLineups", Reader)
+    moves = TransferHistory(
+        [move(8, "2024-08-30", OURS, OTHER), move(21, "2024-08-01", OTHER, OURS)],
+        NUMBERS,
+        dict(sha256="0" * 64, rows=2),
+    )
+    rows = [
+        dict(match_id="x", home_id=1, away_id=9, kickoff_utc=NOW),
+        dict(match_id="y", home_id=1, away_id=1, kickoff_utc=NOW - timedelta(days=10)),
+    ]
+    found = health_inputs._transfers(SimpleNamespace(transfers=moves), rows, NOW)
+    assert found == dict(rows=2, years={"2024": dict(sides=3, left=pytest.approx(1 / 3), joined=1)})
+    added = dict(years={}, month_utc="2025-03", on_pitch={}, absent_minutes=dict(sides=0))
+    assert _added(added | dict(transfers=found))[-1] == "| 2024 | 3 | 0.33 | 1.00 |"
+
+    class Unread:
+        @property
+        def transfers(self):
+            raise TransfersMissing("库旁边没有")
+
+    found = health_inputs._transfers(Unread(), rows, NOW)
+    assert found == dict(reason="库旁边没有")
+    assert _added(added | dict(transfers=found))[-1] == "转会没数：库旁边没有。"
+
+
+def test_daily_note_never_says_nothing_moved_when_a_listed_newcomer_did():
+    from zucai.digest_absences import _expected_note
+
+    names = ("expected_own_attack", "expected_other_defense", "own_absent_minutes")
+    idle = dict.fromkeys(names, 0.0)
+    assert "缺阵没有改动预测" in _expected_note(_match(0.2, 0.2, (0.1, 0.1), **idle))
+    weights = idle | dict(own_joined_minutes=0.01)
+    assert "缺阵没有改动预测" not in _expected_note(_match(0.2, 0.2, (0.1, 0.1), **weights))
+
+
+def test_formal_run_without_the_list_hands_over_to_the_version_before(monkeypatch):
+    from zucai.digest_views import formal_fallback_lines
+    from zucai.predict.goal_pricing import formal
+
+    def unread(*_, **__):
+        raise TransfersMissing("库旁边没有")
+
+    monkeypatch.setattr(formal.daily, "build_attachments", unread)
+    with pytest.raises(formal.FormalGoalPricingError, match="库旁边没有") as failed:
+        formal.build_formal_batches(
+            None, [], "1-1", technical=None, code_sha="a" * 40, requested_version="t142-v1"
+        )
+    assert failed.value.reason_code == "goal_pricing_transfers_missing"
+    lines = formal_fallback_lines(
+        dict(
+            formal_fallback_reason="goal_pricing_transfers_missing",
+            previous_model_version="t164-v1",
+            formal_model="goal-pricing",
+            formal_model_version="t164-v1",
+        )
+    )
+    assert lines[0].startswith("新模型本班未生成（转会名单没有还原") and "t164-v1 顶班" in lines[0]
+    assert "goal_pricing_transfers_missing" not in technical.TECHNICAL_RESTORE_REASONS
+
+
+def test_team_numbers_come_from_the_team_row_of_a_line_up_page(tmp_path):
+    write_transfers(tmp_path)
+    rows = [("apif", "team", 1, 11), ("apif", "team", 1, 11), ("apif", "team", 2, 22)]
+    # Another source, a player's row, and pages that lack one of the two numbers.
+    rows += [("fdorg", "team", 1, 99), ("apif", "start", 2, 98)]
+    rows += [("apif", "team", None, 33), ("apif", "team", 3, None)]
+    with closing(sqlite3.connect(tmp_path / "zucai.db")) as db, db:
+        db.execute("CREATE TABLE match_lineups (provider, role, team_id, provider_team_id)")
+        db.executemany("INSERT INTO match_lineups VALUES (?, ?, ?, ?)", rows)
+    assert TransferHistory.read(tmp_path / "zucai.db").numbers == {1: 11, 2: 22}
````
