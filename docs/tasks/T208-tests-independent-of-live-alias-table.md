# T208 测试的准备数据不跟着正式队名对照表走

来源：所有者 2026-12-18 02:09（北京时间）批准欧协联 7 条队名对照（①–⑦）。Claude 照批准开数据 PR #459 时，其中 3 样被仓库自己的测试挡住，只好先不写：
④ 中日德兰（接口编号 397）、连带的 ⑤ 斯海杜克（608，和 ④ 是同一场比赛的两边）、① 帕纳辛纳在欧罗巴的那一条（617）。
挡住它们的不是数据有错，是几组测试拿真实球队的接口编号当假数据用、又读正式的对照表——真实球队一被批准，测试就坏。改测试是改代码，所以写成本单交 Codex。
本单是小修，只改测试和测试用的样本，不改程序。

## 现状（主干 `d8b78737`；Claude 2026-12-18 实测，命令和结果在 #459 的说明和 `docs/reviews/2026-12-18-conference-league-seven-names-approval.md`）

### 一、中日德兰 397

- `tests/test_t95_cup_team_flow.py` 第 32 行 `PROVIDER_IDS = (254, 397, 992003, 992004)`：前两个是真实的接口球队编号（254 在苏格兰，397 是 FC Midtjylland，
  国家出自 `tests/test_t99_country_evidence.py` 第 16–17 行那份真实的 /teams 裁剪样本），被当成「欧罗巴里两支还没有人认领的新球队」。
- `tests/test_t99_canonical_entrypoints.py` 的 4 条测试（`test_plan_and_apply_use_the_same_verified_team_country`、
  `test_apply_revalidates_current_country_before_writing_any_identity[missing|empty|conflict]`）用这份准备数据走「新建球队」那条路，断言结论是「新建」（`new`）；
  走的时候读的是正式对照表 `data/team_aliases/api_football.json`。
- 正式对照表里 `欧协联` 397 或 `欧罗巴` 397 任何一条写成批准，程序（`src/zucai/identity_canonical.py` 第 380–417 行）就认出 397 已经是库里的球队，
  结论变成「待核」（`pending_review`，`no_unique_witnessed_provider_team`），4 条都不过。
- 实测：#459 的提交 `15e1bfe4`、`b8468f2c`（写了两条 397）在 GitHub 自动检查 `Test shard 3 / 6` 上两次失败，都是这 4 条、都是 `assert 'pending_review' == 'new'`；
  本地同样失败；只拿掉 `欧协联` 397 还剩 1 条不过，只拿掉 `欧罗巴` 397 四条都不过，两条都拿掉 4 条通过。提交 `1fc999ef`（不写 397、608）自动检查 8/8 通过。
- 254 现在没有任何批准条目，所以还没坏；它哪天被批准，同样会坏。

### 二、帕纳辛纳在欧罗巴的 617

- 离线样本 `data/fixtures/t20/apif_3_2024.json`（欧罗巴 2024）里有一场「Ajax 对 Panathinaikos」（接口比赛 1274782）。
- 三条测试拿正式对照表，往一个只有 `Home`、`Away` 两支假球队的空库（`tests/test_cloud_apis.py` 第 27–46 行的 `environment`）里导这份样本，要求挡 0 场：
  `tests/test_cloud_cups.py::test_cup_backfill_roundtrips_and_second_run_inserts_zero[apif-3,848]`、
  `tests/test_cloud_cups.py::test_direct_cup_union_keeps_completed_seasons_when_later_fetch_fails[apif]`、
  `tests/test_t22_backfill.py::test_paid_backfill_repeat_retains_quota_and_source_priority[3,848]`。
- `欧罗巴` 617 一写成带 `binding_scope` 的批准，`src/zucai/sources/apif_ingest.py` 第 178–179 行就按「俱乐部规范身份缺失，须先建档或完成体彩通知定名」把这一场挡掉
  （空库里没有「帕纳辛纳」这一行），三条测试不过。实测：写上 617 三条不过，拿掉三条都过。正式库里有这一行，不会挡。
- 同一份样本里还有 FC Lugano（606）、Borac Banja Luka（3364）、FK Partizan（573）等真实球队，以后批到它们的欧罗巴条目会撞同一个毛病。

### 三、同一类还有没有（写单时只找到上面两组；要实现者找全）

仓库里读到正式对照表的测试文件有二十多个。其中有的本来就是要核正式表（比如核批准信息齐不齐），那种不该改；
要改的是这一类：**拿构造的或裁剪的比赛数据去走程序，结果却取决于正式表里某支真实球队批没批**。写单时 Claude 只实测出上面两组，没有逐个文件查。

## 范围

1. 上面两组测试改成不取决于正式对照表里真实球队批没批。办法由实现者在下面两种里选，写在 PR 里：
   - 测试自己带一份冻结的对照表（放 `data/fixtures/` 或用 `tmp_path` 现写），走程序时指到这一份；程序已有 `aliases_path` 这类参数的直接用，没有的在测试里替换读表的地方，不改程序。
   - 或者把准备数据里的真实编号换成一看就是假的编号（照同一文件里 `992003`、`992004` 的写法），连带的裁剪样本一起换；真实的 /teams 裁剪样本另留一条只核样本本身的测试。
2. 找全同一类：列出所有读正式对照表（`data/team_aliases/` 下三张表）的测试文件，逐个标明「本来就是核正式表（不改）」还是「拿构造数据走程序（要改成不取决于正式表）」，清单贴在 PR 里；标成后一种的照第 1 条改。
3. 加一条看门的测试：把正式接口对照表在内存里改一份——现状第一、二节点到的编号（254、397、606、617、3364、573、608）在 `欧协联`、`欧罗巴` 各补一条带 `binding_scope` 的批准条目——
   拿这份改过的表重跑上面两组测试用到的准备步骤，结论不变。以后再有同类编号，加进这条测试的名单就行。
4. 不动任何测试原来要核的那件事：断言照旧（「新建」还是「新建」、「挡 0 场」还是「挡 0 场」），只是不再取决于正式表。

## 不做

- 不改 `src/` 下任何程序；不改正式的三张对照表和证据文件（④⑤、617 由 Claude 在本单合并后另开数据 PR 补）。
- 不放宽、不跳过、不删任何测试。
- 不改 `apif_ingest.py` 第 178–179 行那条规矩（正式库里它是对的）。

## 体检的数

本单不改采集、入库、关联和读法，只改测试，体检命令的数不会变，不用贴。

## 验收标准

1. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 不报错。
2. 改动只在 `tests/` 和 `data/fixtures/`（要动别的先在 PR 里说明）。范围第 2 条的清单在 PR 里。
3. 实现者自己验一遍并贴结果：在本地把 #459 证据文件 `data/identity_reviews/evidence/conference-league-seven-2026-12-18.json` 里 `approved_but_not_entered` 的两支（397、608）
   按 #459 同样的写法补进正式表的 `欧协联`、`欧罗巴`，再补 `欧罗巴` 617，全套测试仍然全绿；验完把正式表改回去，不提交这几条。
4. 写给 Claude（合并后）：只改测试，不在每天出预测那条路上，不派确认运行。Claude 另开数据 PR 补 ④⑤ 和 `欧罗巴` 617、397、608，那个 PR 的自动检查全过，就算本单验收通过；在本单的 PR 发回执。

## 排在第几、和哪几张冲突

- 现在就能做，不依赖别的单。要改的 `tests/test_t95_cup_team_flow.py`、`tests/test_t99_canonical_entrypoints.py`、`tests/test_t99_country_evidence.py`、`tests/test_cloud_apis.py`、
  `tests/test_cloud_cups.py`、`tests/test_t22_backfill.py` 和 `data/fixtures/t20/`，开着的 PR（#457、#445、#444、#436、#435、#430、#434、#388）都没有改（Claude 12-18 逐个查了文件清单）。
  范围第 2 条找出来的别的测试文件撞不撞，实现者开工时再对一遍。
- 不挡新模型换上；挡的是 ④ 中日德兰、⑤ 斯海杜克和帕纳辛纳欧罗巴那一条进库（这三样已经批了，只差这张单）。
