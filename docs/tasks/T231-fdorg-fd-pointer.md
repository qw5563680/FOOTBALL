# T231 football-data.org 那条路：竞彩行带着没存成行的 football-data 记号时，也能认成同一场

## 来源

- T230「以后要补」第 3 条：football-data.org 行的并队那条路是同样的毛病，要另写一张单，上线前做完。
- 所有者 12-23 19:49（审查窗口转达）第 2 点：「「一场只配一对」只是并队那一步的规矩。每天那一步可以三行一起配，8 月到现在已有 102 场。请写清楚，以后能不能让并队那一步也用同样的查法，把这几场补上。」
- 所有者 12-21 21:44：「新模型出来的比赛，必须把所有的队伍都认得，不管他是在联赛踢还是在杯赛踢」。

## 大白话：现在是什么毛病，改成什么样

- football-data.org 是另一家给比分的接口，管欧冠和 9 个国内联赛（英冠、英超、西甲、意甲、荷甲、巴甲、德甲、法甲、葡超）。它的比赛和竞彩那一行认成同一场，靠的是在竞彩行上写一个指向它的记号。
- 这 9 个联赛 football-data 的周文件也有。周文件那一步碰到竞彩已有的比赛，不另存一行，只在竞彩行上留一个 `fd:` 开头的记号（指向一行库里并没有的比赛）。记号的位置只有一个，被它占了，football-data.org 那一行就认不上去：并队那一步把这支队在这个联赛整个跳过；每天那一步每班都把它记成「疑似重复」。
- 今天库里 0 场。要等有新球队进这 9 个联赛（比如升级的队）、队名又批得晚，才会头一次碰上。碰上以后这支队在这个联赛并不回来，它的比赛一直挂在临时身份上。
- 改成：这一种情形也认成同一场。竞彩行上的记号不动，另写一条带时间的同场证明（和 T230 同一个写法）。别的拒绝情形一条不松。

## 怎么交

| 分支 | PR 标题 | 开工 |
| --- | --- | --- |
| `codex/T231-fdorg-fd-pointer` | `【AI交接】T231: football-data.org 那条路认得竞彩行上的 football-data 记号` | 本单合并、T230 合并、#506 合并、所有者发「做 T231」以后。等 T230：两张都改 `tests/test_reconcile_jc.py` 里同一条测试，窄规矩也要和 T230 定下来的写法一致。等 #506：它也改 `sources/fdorg_ingest.py`。 |

- 一个 PR：程序、测试、文档一起交。没有数据文件要改，不用所有者另批名单。
- 交审时在 PR 上贴「验收标准」第 1 条的测试结果。
- **合并先后：T232 → T230 → 本单。** 本单补认过的比赛同样会让欧战合池的老读法回头算时撞车，T232 修的就是这个；T232 没合并，本单不合并。
- 合并前、派运行之前都看队列：每天那条链、补采有在跑或在排队的，等它跑完。
- **合并以后要派一班确认运行**（`operation=daily`，核对窗口派）：本单改到每天采 football-data.org 的那一步。库里现在 0 场，预计这一班的产出和上一班比没有本单带来的变化。

## 写单时查过的三样（`AGENTS.md`）

1. **几张单会不会改到同一个文件**（对着程序里实际调用的地方查，主干 `1480f955e7f336ef06418080aea8e5c0f28e64ae`）：
   - 本单改 `src/zucai/sources/jc_counterpart.py`、`src/zucai/sources/apif_reconcile.py`、`src/zucai/sources/fdorg_ingest.py`、`tests/test_reconcile_jc.py`（一处预期）、`docs/ARCHITECTURE.md`，新加测试。
   - `late_jc_candidate` 有 5 处调用：`apif_reconcile.py` 的 `_jc_links`（第 266 行）、`jc_identity.py` 第 148 行、`apif_scoped_reconcile.py` 第 149 行、`jc_counterpart.py` 自己的补链命令 `relink_jc`（第 214 行，T40）、`check_late_observation`（第 124 行；它又被 `apif_ingest.py` 第 456 行和 `fdorg_ingest.py` 第 311 行调）。新加的开关默认关着，只有 football-data.org 的两处打开（`_jc_links` 里是 football-data.org 的比赛时、`fdorg_ingest.py` 第 311 行）；别的调用处一个字不改。
   - `_jc_links` 有 2 处调用：`apif_reconcile.py` 第 364 行（API-Football，认不成有退路，T230 管）和第 648 行（football-data.org，没有退路，本单管）。范围并队只管 API-Football，不走这条路。
   - 开着的 12 张 PR（#388、#497、#498、#505、#506、#508、#509、#510、#511、#512、#513、#514）的文件清单都看过（12-24 15:40 北京时间）：#506 改 `fdorg_ingest.py`；别的没有一张改 `jc_counterpart.py`、`apif_reconcile.py`、`tests/test_reconcile_jc.py`、`tests/test_jc_counterpart.py`、`tests/test_fdorg_ingest.py`。`docs/ARCHITECTURE.md` 有 9 张在改，谁后合并谁先把主干合进来。
2. **单子里的数和程序自己出的数是不是同一种数法**：和 T230 相同——「同场证明」数 `result_source_links` 表里不同的「来源比赛号 → 对方比赛号」对；「竞彩行带 football-data 记号」数 `matches.counterpart_id` 以 `fd:` 开头、`matches` 表里又没有这个编号的竞彩行；并队结果看并队审计 `state/audit/apif_identity_merges.csv`。
3. **实现者拿不拿得到同一份数据**：测试用合成的小库。真库上今天没有这个形状，合并前核对用演练（「验收标准」第 2 条）。

本单不动新模型读法；它动的是认同一场（关联）这一环，核对窗口在合并前核对时跑体检命令，改前改后应当全部相同（库里 0 场）。

## 现状

怎么量的：程序行号对的是主干 `1480f955`；数是数据分支 `b9b713f89f35648bc071153038eb3afb071dab8d` 的状态文件。都是断网、只读、在临时目录里的副本上做的。

1. **并队那一步**（`apif_reconcile.py` 第 648 行直接调 `_jc_links`，第 224–281 行）：同联赛三小时内正好有一行竞彩时，走 `jc_counterpart.late_jc_candidate`（第 56–111 行）。竞彩行的记号不是空的、也不是这一场自己，就报「jc 行已有不同 counterpart」（第 92–93 行），`_jc_links` 改报「同联赛三小时内规范身份已有比赛」；就算过了这一关，第 270–274 行还要求竞彩行的记号是空的。拒了以后，这支临时球队在这个联赛的合并整个跳过。认成的话，第 713 行把竞彩行的记号写成这场 football-data.org 比赛。
2. **每天那一步**（`fdorg_ingest.py` 第 301–313 行）：库里还没有这场 football-data.org 行时，认到竞彩行就直接挂在竞彩行上，不另建行，竞彩行的记号有值就不动。库里已经有这场 football-data.org 行时，走 `check_late_observation` → `late_jc_candidate`，竞彩行的记号被 `fd:` 占着就报错，记成「疑似重复」。API-Football 每天那一步对留行的联赛不做这道检查（`apif_ingest.py` 第 452–458 行，读程序读出来的），football-data.org 没有这个豁免。
3. **所以本单的形状是**：库里已经有一行 football-data.org 比赛（球队还是临时身份时建的）＋同一场的竞彩行带着没存成行的 `fd:` 记号。并队那一步和每天那一步都认不成。
4. **今天 0 场。** 带着没存成行的 `fd:` 记号的竞彩行 515 行，旁边有 football-data.org 行的 0 行；这 9 个联赛里：西甲 70、意甲 68、德甲 54、英超 54、法甲 33、英冠 30、荷甲 29、巴甲 27、葡超 22。主客里有临时身份的 football-data.org 行 91 行，全在欧冠（欧冠没有 football-data 周文件，碰不上）。football-data.org 行在这 9 个联赛各有：英冠 130、英超 77、西甲 64、意甲 60、荷甲 56、巴甲 54、德甲 54、法甲 50、葡超 50。football-data.org 行和竞彩行之间的同场证明 330 条，对应的竞彩行都带着指向这一行的记号。
5. **开球时间的写法。** 写同场证明要两行的开球时间都是现在的写法（带微秒）；旧写法写不成（`record_result_link` 报「赛果关联观察与当前已存比赛快照不符」）。数据分支 `74fda78c` 那一版，库里开球时间不是现在写法的行 0。
6. **现有测试钉住了什么。** `tests/test_reconcile_jc.py` 第 192–240 行 `test_other_conflicts_keep_original_rejection_and_database_bytes`，来源 `fdorg`、情形 `jc_linked`：竞彩行记号是没存成行的 `fd:elsewhere`，现在要求拒绝、库一个字节不变。这正是本单要改的形状。
7. **当初为什么这样定。** T40（`docs/tasks/T40-late-jc-counterpart-relink.md` 第 23 行）：「任何其他情况（多候选、主客相反、任一侧已有不同链接、球队为临时身份）保持现有 `_Suspected`，不猜。」T41（第 21 行）：「其余任何冲突（非 jc 来源、方向不同、多场、任一侧已有链接或声明）保持现有拒绝与原因不变。」这两张单都是靠竞彩行的记号认同一场，记号位被占了就只能拒绝；本单改用带时间的同场证明，不动记号。T105 修的是库里存着 football-data 行的那一种，本单不动它。
8. **每班自己会补证明，但不够。** `source_result_reconcile.reconcile_source_results`（每天那条链 `sync`／`apis` 每班都跑）对 15 个联赛里两支队都绑好的接口行写身份记录；三小时内同样两支队、每个来源正好一行的，写同场证明，整段不看记号。所以并上以后下一班它也会写证明；本单还是要在并的当场写，免得中间有一段两行没连上。
9. **读的那一头**：新读法（单联赛）在合成库上试过 7 种状态，都只算一遍。欧战合池的老读法回头算会撞车，归 T232。

## 范围

1. **`jc_counterpart.py`**：
   - 加一个判断「竞彩行的记号以 `fd:` 开头、`matches` 表里又没有这个编号的行」。
   - `late_jc_candidate`、`check_late_observation` 各加一个默认关着的开关。开着的时候，竞彩行的记号是上面这一种，不算「jc 行已有不同 counterpart」。别的检查（接口行自己带记号、接口行被别的比赛声明、竞彩行被别的比赛声明、多个候选、主客相反）照旧。
2. **并队那一步**（`apif_reconcile.py`）：
   - `_jc_links` 只对 football-data.org 的比赛打开开关。竞彩行记号是上面这一种、并且两行的开球时间都是现在的写法，才放行；开球时间是旧写法的照旧拒绝，原因照旧。
   - 认成以后：football-data.org 行挪到正式球队名下；竞彩行的记号不改；当场写一条同场证明（football-data.org 行 → 竞彩行，时间是当时的时刻）；补链审计照旧记一行，原因写 `reconcile_fd_pointer`（记号是空的那一种照旧写 `reconcile`）；并队审计的原因照旧是 `merged_and_linked`。
   - 整支球队在这个联赛的每一场都要过检查，有一场过不了整支不并——这条照旧。
   - API-Football 的比赛走 `_jc_links` 时开关是关的，结果和主干一样（那边归 T230）。
3. **每天那一步**（`fdorg_ingest.py` 第 311 行）：打开开关。库里已有这场 football-data.org 行、竞彩行带着上面这一种记号时，不再记成「疑似重复」，照认到已有比赛处理（`linked_existing`），竞彩行的记号不改。
4. **测试**（全部离线、合成小库）：
   - a. 并队那一步，football-data.org，3 种开球写法 × 7 种竞彩行记号（空、这场自己、没存成行的 `fd:`、存成行的 `fd:`、指别的接口行、接口行自己带记号、竞彩行被别的行声明）共 21 格：和主干比，只有「现在的写法＋没存成行的 `fd:`」这一格由拒绝变成认成，竞彩行记号不变、多 1 条证明、补链审计有 1 行 `reconcile_fd_pointer`；别的 20 格结果、原因、库的字节都和主干一样。
   - b. 每天那一步，两个来源 × 8 种情形 × 跑两遍：football-data.org＋没存成行的 `fd:` 由「疑似重复」变成 `linked_existing`，跑第二遍结果一样；「没存成行的 `fd:`＋竞彩行被别的行声明」照旧拒绝，原因变成「jc 行已被其他比赛声明」；API-Football 的各行和主干一样。
   - c. 整支球队里有一场过不了：整支不并，库不变。
   - d. `test_other_conflicts_keep_original_rejection_and_database_bytes` 的 `fdorg`＋`jc_linked` 这一格改成新的预期（认成、有证明、记号不变）；这条测试别的格一个不改。除此之外现有测试不改。
5. **文档**：`docs/ARCHITECTURE.md` 讲并队和迟到竞彩行的那一段写上这一种情形怎么认、证明什么时候写。

## 不做

- 不改 API-Football 那一路（T230）。不改范围并队。
- 不改写、不清掉竞彩行上的 `fd:` 记号（和 T230 一样）。不改补链命令 `relink_jc`。
- 不改库里存着 football-data 行的那一种（T105）。
- 不改读的那一头（欧战合池老读法归 T232）。
- 不回头处理已经在库里的比赛：今天 0 场，没有要补的。

## 验收标准

1. **测试**：`pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 不报错。「范围」第 4 条 a–d 都有，PR 上贴各自的结果。
2. **合并前核对**（核对窗口，用 PR 的头提交和当时最新的数据还原整库，断网）：
   - 真库：整个并队那一步，改前改后结果一样，一场不挪（今天 0 场）。每天采 football-data.org 那一步用最近一班的原件重放，改前改后库逐表相同。
   - 演练（只在副本上）：造出「现状」第 3 条的形状——这 9 个联赛里，一行 football-data.org 比赛挂在临时身份上、别名表里这支队已经批了、同一场的竞彩行带着没存成行的 `fd:` 记号。主干：并队那一步这支队整个跳过，原因「同联赛三小时内规范身份已有比赛」。本单：挪 1 场，竞彩行记号不变，多 1 条证明，补链审计 1 行 `reconcile_fd_pointer`。怎么造由核对窗口定，写在核对结论里；真库的副本上造出来过不了别的保护的，改用测试夹具的合成库演练，写明。
   - 演练的库再走一遍每天采 football-data.org 那一步：不记「疑似重复」。
   - 体检命令在真库上改前改后全部相同。
   - 每天的预测：最近一班的批次，改前改后逐字节相同。
3. **合并以后**（核对窗口派，派之前、派之后都看队列）：一班 `operation=daily` 六步成功；正式模型还是 `t148-v1`、参数哈希不变；竞彩每场都有预测；football-data.org 那一步的「疑似重复」数和上一班比没有本单带来的变化。Claude 核结果，在本单的 PR 上发回执。

## 以后要补

- 没有为赶进度先放下的。今天库里 0 场，没有要回头补的数据。

## 和别的单子的关系

- T230（API-Football 那一路同样的形状）：本单照它定下来的窄规矩写；两张都改 `tests/test_reconcile_jc.py` 的同一条测试，本单等它合并。
- T232（欧战合池老读法）：管补认以后回头算撞车。合并先后：T232 → T230 → 本单。
- T40、T41（迟到的竞彩行、并队时配对）：本单在它们「一律拒绝」的情形里放开一种，原因见「现状」第 7 条。
- T105（football-data.org 行和存着的 football-data 行）：不动。
- 同场证明（`result_source_links`）：本单用现成的 `record_result_link`，不改它。
- #506（T215-1）：也改 `fdorg_ingest.py`，本单等它合并。

## 附：写单时试做过的

都是断网、只在临时目录里的副本上做的；脚本和数据的指纹另交核对窗口。

- 试改版：主干 `1480f955` 上改 3 个文件（`jc_counterpart.py`、`apif_reconcile.py`、`fdorg_ingest.py`，共 +40 −9），就是「范围」第 1–3 条的写法。
- 并队那一步 21 格、每天那一步 32 行：结果就是「范围」第 4 条 a、b 写的。
- 新读法 7 种状态：都只算竞彩行 1 场，不报错。
- 现有测试：整套测试在试改版上只有 1 个不过，就是「现状」第 6 条那一格（要改预期的那一条）。
- 没试的：真库上整个并队那一步和每天那一步；演练；体检命令；每天的预测。这些在「验收标准」第 2 条由核对窗口做。

## 补正一（2026-12-26，Claude；对着主干 `653dea56` 重查）

本单是 12-24 对着主干 `1480f955` 写的，那时 T230 还没做。之后 T232（#518）、#506（T215-1）、T230（#532）、T210-3（#534）合并了。**开工以这一节为准。**

数没有重量：「现状」第 4 条的数还是 12-24 在数据分支 `b9b713f8` 上数的；验收第 2 条本来就写了用「当时最新的数据」由核对窗口重量，照办。这一节是 Claude 读程序对出来的，没有试改；对行号的脚本是 `claude/trial-scripts-vu4wzz` 分支的 `trial-scripts/T231/scripts/relocate2.py`。

1. **开工条件都齐了**：本单在主干上；T230（#532）12-26 00:59 合并；#506 12-25 合并；T232（#518）12-25 13:00 合并（合并先后 T232 → T230 → 本单 还是这个顺序）。所有者说「做 T231」就能开工。
2. **行号**：本单引的程序行，在主干 `653dea56` 上只有一处挪了——`apif_scoped_reconcile.py` 第 149 行现在是第 151 行。别的都没动：`apif_reconcile.py` 第 224–281、266、270–274、364、648、713 行，`jc_counterpart.py` 第 56–111、92–93、124、214 行，`jc_identity.py` 第 148 行，`fdorg_ingest.py` 第 301–313、311 行，`apif_ingest.py` 第 452–458、456 行，`tests/test_reconcile_jc.py` 第 192–240 行。
3. **T230 最后落在了别处**，和本单写的时候想的不一样：
   - T230 没有改 `_jc_links`、`jc_counterpart.py`，也没有改 `tests/test_reconcile_jc.py`。它改的是 `sources/apif_move.py`：加了 `_claimed_elsewhere`（第 148–156 行），在 `confirm_peers` 里用（第 211 行）；测试是新文件 `tests/test_t230_merge_step_fd_pointer.py`。
   - 所以「怎么交」「和别的单子的关系」里写的「两张都改 `tests/test_reconcile_jc.py` 里同一条测试」不成立了：那条测试现在只有本单改。本单的范围不变。
   - T230 定下来的窄规矩就是 `_claimed_elsewhere` 里那一句：竞彩行、记号以 `fd:` 开头、`matches` 表里没有这个编号的行，才不算「被别处占着」；并且只在要写同场证明的时候放行（开球时间是旧写法的不放）。本单「范围」第 1 条要加的判断和它是同一句。**这一句只写一处、两边都用**（放 `jc_counterpart.py` 还是别处，Codex 定；`apif_move._claimed_elsewhere` 改成调它，行为不变），不许两份各写各的。这样本单多碰一个文件 `sources/apif_move.py`；`tests/test_t230_merge_step_fd_pointer.py` 一个字不改、照样全过。
4. **会不会改到同一个文件**（12-26 对着 GitHub 上各 PR 实际改的文件重查）：
   - 开着的 PR：#537（T235）、#498（T212）、#497、#388 都不改 `jc_counterpart.py`、`apif_reconcile.py`、`fdorg_ingest.py`、`apif_move.py`、`tests/test_reconcile_jc.py`；#538、#539 只有任务单。
   - 还没开工的：T210-4 也改 `fdorg_ingest.py`，排在本单后面。队名大单 T237-1 改 `fdorg_ingest.py` 第 125–145 行和 `apif_reconcile.py`（一遍并到底），本单改 `fdorg_ingest.py` 第 301–313 行和 `apif_reconcile.py` 的 `_jc_links`，段不同；两张可以同时做，谁后合并谁先并主干。T218-1 不碰这几个文件。
5. 合并以后照旧派一班确认运行（`operation=daily`，核对窗口派），验收第 3 条不变。
