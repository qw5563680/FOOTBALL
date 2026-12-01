# T107 三个周末的技术统计缺口

使用固定数据 [`6e6d3f78`](https://github.com/qw5563680/FOOTBALL/tree/6e6d3f78e5fc1fcf598cac3078ce3a7779550e54)，归档截止 2026-12-01 15:01:05 北京时间（07:01:05 UTC）。按原实验线的赛事范围和完赛身份合并规则，查到 **FD 射正 0/203**、**API-Football xG 33/96**。下文有 203 场 FD 缺口和 63 场 xG 缺口的逐场清单。 [任务单](../../docs/tasks/T107-stats-collection-repair.md) · [固定归档清单](https://github.com/qw5563680/FOOTBALL/blob/6e6d3f78e5fc1fcf598cac3078ce3a7779550e54/feed_manifest.json)

## 口径与覆盖

按北京时间开球日纳入三段日期，只算固定库里已经完赛的同场实体。同联赛、同主客同开球的记录与当时有效的正式关联按现有实验代码去重。覆盖数要求主客双方具有截至固定截点可用的 90 分钟技术值。射正沿用 9 联赛近 10 场，xG 沿用英超、西甲、意甲近 10 场和德甲近 5 场。本节统计历史原材料，预测的覆盖仍须逐队走原窗口。只恢复项目比赛、球队、关联及相应技术字段，不读取赔率，也不运行训练或预测。 [实验字段与窗口](https://github.com/qw5563680/FOOTBALL/blob/d1011eb88bb1e5a259877197353b3ee4cb89b7c1/src/zucai/predict/experiments/parallel.py#L16-L41) · [现有同场历史逻辑](https://github.com/qw5563680/FOOTBALL/blob/d1011eb88bb1e5a259877197353b3ee4cb89b7c1/src/zucai/predict/experiments/history.py#L44-L102)

| 北京时间开球日 | FD 双方射正 | FD 缺失 | API-Football 双方 xG | API-Football 缺失 |
| --- | ---: | ---: | ---: | ---: |
| 11-06 至 11-08 | 0/68 | 68 | 1/31 | 30 |
| 11-21 至 11-23 | 0/73 | 73 | 19/36 | 17 |
| 11-27 至 11-29 | 0/62 | 62 | 13/29 | 16 |
| 合计 | 0/203 | 203 | 33/96 | 63 |

| 联赛 | FD 前／中／后周末 | API-Football xG 前／中／后周末 |
| --- | --- | --- |
| 英超 | 0/9 · 0/9 · 0/9 | 0/9 · 3/9 · 3/9 |
| 英冠 | 0/12 · 0/12 · 0/12 | 不适用 |
| 西甲 | 0/7 · 0/9 · 0/7 | 1/7 · 6/9 · 4/7 |
| 意甲 | 0/8 · 0/9 · 0/6 | 0/8 · 6/9 · 4/6 |
| 德甲 | 0/7 · 0/9 · 0/7 | 0/7 · 4/9 · 2/7 |
| 法甲 | 0/4 · 0/9 · 0/7 | 不适用 |
| 法乙 | 0/8 · 0/7 · 0/0 | 不适用 |
| 荷甲 | 0/8 · 0/9 · 0/8 | 不适用 |
| 葡超 | 0/5 · 0/0 · 0/6 | 不适用 |

`0/0` 表示固定库该日期范围无该联赛的已完赛实体。三个周末的缺失均为主客双方都无该项有效值，没有仅一方有值的场次。

## FD 射正为何缺失

固定 `stats_coverage.json` 中，FD 技术观察累计 `backfilled=223632`、`captured=0`。按对应季分片逐行计算，203 场的双方射正在固定截点均没有可用记录。这说明每日 FD 步骤未把三周的射正存进目前归档。逐场清单供审查者查看，旧档是否真的给出每一格仍以实际原件为准。 [固定可用性统计](https://github.com/qw5563680/FOOTBALL/blob/6e6d3f78e5fc1fcf598cac3078ce3a7779550e54/state/stats_coverage.json)

以北京时间周一有存档的运行复查历史日志，并对有 FD 步骤的 runs 读取 apis 作业。

| 日期 | 复查结果 | 运行证据 |
| --- | --- | --- |
| 11-02 | 查到的 apis 作业尚无这两个技术采集步骤。 | [当日归档作业](https://github.com/qw5563680/FOOTBALL/actions/runs/41424636735/job/125368497090) |
| 11-09 | 有 FD 步骤条件语句，已查的相关日志无 FD 技术入库输出。 | [当日 FD 步骤](https://github.com/qw5563680/FOOTBALL/actions/runs/42528674715/job/128877802249) |
| 11-16 | 实际输出 `partial · 请求 0 · 新增 0`，该步骤日志未见 `技术归档失败 / ValueError`。 | [当日 FD 步骤](https://github.com/qw5563680/FOOTBALL/actions/runs/43796390270/job/133066067255) |
| 11-23 | 明确记录 `技术归档失败 / ValueError`，请求 0，新增 0。 | [当日 FD 步骤](https://github.com/qw5563680/FOOTBALL/actions/runs/45163428288/job/137654278515) |
| 11-30 | #328 明确重复 `技术归档失败 / ValueError`，请求 0，新增 0；发布归档保留失败回执。 | [#328 apis 日志](https://github.com/qw5563680/FOOTBALL/actions/runs/46416980057/job/141842048487) · [FD 失败回执](https://github.com/qw5563680/FOOTBALL/blob/01a4252203781dd3ed9dde6ee7bfdde0de6b75a8/feed_manifest.json) |

归档和日志支持至少两个周一出现同一错误类型。其余班次按上述原始输出记，无法确认是否曾遇到同一个异常。

### #328 原件离线重放

用户提供的 ZIP 中，30 份 CSV 和 30 份采集记录与 #328 同班 Release 中的对应文件逐字节一致。
旧代码按文件名先读 `D1-2627_122059109291Z_0a02713bbb3e47858d4b823de2fc7ebe.csv`。
它是留档的 HTTP 302 空响应，`stats_storage.load_raw` 在访问数据库前就抛出
`ValueError: 技术数据原件须为 HTTP 200；错误原件保留供审计`，后面的正常 CSV 没有机会入库。
本次修复略过已归档的跳转响应，对最终 200 文件仍执行原有检查。
[同班统计原件 ZIP](https://github.com/qw5563680/FOOTBALL/releases/download/stats-raw-202611/stats-raw-46416980057-1.zip) · [裁剪样本及来源校验](../../data/fixtures/t107/)。

| 离线输入 | 修复前 | 修复后 |
| --- | --- | --- |
| 真实 302 和从 200 原件裁剪的同一场比赛 | `ValueError`，入库前中断 | 新增 16 条统计，主队射正 9、客队 4，再处理一次新增 0 |
| 用户提供的完整原件目录，与同班数据 `01a42522` 的德甲局部副本 | 同一 `ValueError` | 复用 1 份完整德甲 200 CSV，新增 1,168 条统计；26 条 CSV 比赛行仍未通过既有入库核验 |

局部副本包含 6,895 支球队、148,941 场比赛及 9 条德甲 FD 关联，没有恢复旧统计分片或赛果。
新增记录均沿用原件采集时间北京时间 2026-11-30 20:21:01.326284（`2026-11-30T12:21:01.326284Z`）。
60 个源文件、球队和比赛数据在回放前后相同。1,168 是统计行数。
可提交的最小回归用 `PYTHONPATH=src python -m pytest -q tests/test_t107_captured_fd.py` 重跑。
[同班数据快照](https://github.com/qw5563680/FOOTBALL/tree/01a4252203781dd3ed9dde6ee7bfdde0de6b75a8) · [入库回归](../../tests/test_t107_captured_fd.py)。

## 开发对照与上线验收

用同一份合成输入和冻结时间，在 `d1011eb8` 与本分支分别真实训练、预测。定时班和手动 `daily`
各跑两个批次，每批次冻结今日和明日的 `forecast.json`、`report.md`、`report.csv` 和 `manifest.json`。
共 32 个正式文件逐字节相同，按相对路径排序连接后的 SHA-256 为
`625cca0a91a81880858fd08e7552295c776ff2bee5b8bcd3223dd6782a9a1c63`。
两次运行使用同一临时路径和 `PYTHONHASHSEED=0`，固定模型文件中持久化的参数路径和集合序列化顺序。
复算命令为 `PYTHONHASHSEED=0 PYTHONPATH=src OPENBLAS_NUM_THREADS=1 python -m pytest -o addopts= -q --basetemp=/tmp/t107-byte-replay tests/test_cloud_predict.py -k run_restores_trains_and_freezes_two_days_without_mutating_inputs`。
第二次复算前将第一次的冻结文件另存用于对照。

合并后第一班周一的 FD 每日入库、补采后连续七天的 24 小时覆盖率、两条实验线重新给未开赛比赛出预测的首班，均由正式运行验收。
其中覆盖率目标是至少 95%，应逐场记下未达标原因。证据以真实采集的时间、日报和冻结批次为准。

## API-Football xG 为何缺失

旧日常链只在晚档启动统计，并且 `match_units` 只考虑**当时库内已完赛且开球日在北京时间昨日**的历史统计。后续竞彩同步能更新比赛状态，过了原来的日期窗口后，该场也不会再次被选中。对 11-22、11-23、11-29、11-30 每一天，核对该日两次实际统计作业保存的同班竞彩同步前归档与固定游标。 [旧工作流](https://github.com/qw5563680/FOOTBALL/blob/d1011eb88bb1e5a259877197353b3ee4cb89b7c1/.github/workflows/football-feeds.yml#L343-L351) · [旧历史统计选场](https://github.com/qw5563680/FOOTBALL/blob/d1011eb88bb1e5a259877197353b3ee4cb89b7c1/src/zucai/stats_schedule.py#L266-L297)

| 代码 | 场数 | 逐场证据与处理条件 |
| --- | ---: | --- |
| P | 30 | 两次符合旧日期窗口的晚档，索引指向的库内比赛均为 `scheduled`。原件多已给 FT，旧选场仍按数据库状态跳过。固定快照已有 FT 索引，统计游标无请求记录。 |
| F | 1 | `1570460` 巴列卡诺对巴伦西亚在旧窗口的两班索引上下文都还是 `2H`，后一个班库内赛果已完。保留的首份 FT 原件后来才取得。 |
| I | 20 | 真实原件与已批准球队对照核到相同双方及开球，固定索引仍挂着独立 `fdorg:` 行。该行固定状态为 `scheduled`、索引原件为 `NS`，对应竞彩行已完赛。须先核对同场关联及终场上下文，防止独立赛程行吸走统计。 |
| A | 9 | 用原件正向核到 API 比赛号，固定索引无该号。关联审计对该号有 `候选不全` 或 `多对一` 拒绝记录。需先核对关联；候选号未直接采用。 |
| U | 3 | 无固定技术索引，现有 57 份原件 ZIP 未能按赛事、准确开球和同向主客核到唯一 API 比赛号，留待核。 |

这 63 场里有 60 场能从固定索引或匹配过的原件给出 API 比赛号。固定清单下 57 个原件 ZIP 共 27,005,882 字节，已逐个校验大小和 SHA-256。检查其中的 `fixtures/statistics` 原件，未发现这 60 个已知比赛号的统计响应。原件只有赛程／完赛时，不能据此确认供应商会返回 xG。 [固定技术索引](https://github.com/qw5563680/FOOTBALL/blob/6e6d3f78e5fc1fcf598cac3078ce3a7779550e54/state/apif_fixture_index.jsonl) · [关联拒绝明细](https://github.com/qw5563680/FOOTBALL/blob/6e6d3f78e5fc1fcf598cac3078ce3a7779550e54/state/audit/stats_link_audit.csv) · [统计游标](https://github.com/qw5563680/FOOTBALL/blob/6e6d3f78e5fc1fcf598cac3078ce3a7779550e54/state/stats_backfill_cursor.json)

| 旧窗口北京日 | 查到的统计作业与请求数 | 同班竞彩同步前的数据快照 |
| --- | --- | --- |
| 11-22 | [44927192226](https://github.com/qw5563680/FOOTBALL/actions/runs/44927192226/job/136915755779) 111 次 · [45011600603](https://github.com/qw5563680/FOOTBALL/actions/runs/45011600603/job/137174918575) 0 次 | [d37284a6](https://github.com/qw5563680/FOOTBALL/tree/d37284a6) · [e9bc78b8](https://github.com/qw5563680/FOOTBALL/tree/e9bc78b8) |
| 11-23 | [45048943753](https://github.com/qw5563680/FOOTBALL/actions/runs/45048943753/job/137289576904) 108 次 · [45163428288](https://github.com/qw5563680/FOOTBALL/actions/runs/45163428288/job/137654278515) 0 次 | [aa24ba57](https://github.com/qw5563680/FOOTBALL/tree/aa24ba57) · [8660febe](https://github.com/qw5563680/FOOTBALL/tree/8660febe) |
| 11-29 | [46172315042](https://github.com/qw5563680/FOOTBALL/actions/runs/46172315042/job/141063250058) 91 次 · [46254818185](https://github.com/qw5563680/FOOTBALL/actions/runs/46254818185/job/141320955612) 15 次 | [467b52ce](https://github.com/qw5563680/FOOTBALL/tree/467b52ce) · [79874e45](https://github.com/qw5563680/FOOTBALL/tree/79874e45) |
| 11-30 | [46294031076](https://github.com/qw5563680/FOOTBALL/actions/runs/46294031076/job/141443826963) 131 次 · [46416980057](https://github.com/qw5563680/FOOTBALL/actions/runs/46416980057/job/141842048487) 34 次 | [e0a04b8d](https://github.com/qw5563680/FOOTBALL/tree/e0a04b8d) · [01a42522](https://github.com/qw5563680/FOOTBALL/tree/01a42522) |

### #328 的 API 步骤为什么显示 partial

日志实际为 34 请求、644 新增，距离每班 300 请求上限仍有余量。比较 [采集前游标](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/stats_backfill_cursor.json) 和 [采集后游标](https://github.com/qw5563680/FOOTBALL/blob/01a42522/state/stats_backfill_cursor.json)，34 个实际请求里，`statistics` 3/3 成功、`events` 3/3 成功、`lineups` 12 成功 2 拒绝、`players` 9 成功 5 拒绝。另有 3 个赛前阵容条目错过窗口，未发请求。七个拒绝在固定导入审计里均为「供应商 ID 须为正整数」。班末游标还有 83 个 `error`，旧程序扫描到任何一个 `error` 便将批次标为 `partial`。该批的部分失败与上述 xG 未获请求的缺口分别计。 [#328 日志](https://github.com/qw5563680/FOOTBALL/actions/runs/46416980057/job/141842048487) · [固定技术导入审计](https://github.com/qw5563680/FOOTBALL/blob/6e6d3f78e5fc1fcf598cac3078ce3a7779550e54/state/audit/stats_ingest_audit.csv)

## 交给审查者的补采清单

FD 使用 2026 年起季（CSV `2627`）的九个分区，下面逐场表列出 203 个目标。不扩大到其他赛季。固定游标的九个同季 FD 历史文件记录均为 `error`，补采时可按实际修复后的入口继续核对。

API-Football 同为 `season=2026`。先补 P/F 中 31 场已核对的索引。I/A/U 要先做身份或终场核对，再决定是否进入本次补采。现有 `stats-backfill` 参数按赛事、赛季、端点选择，逐场表是验收清单。手动运行时按现有配额和游标核对实际请求。补采保留真实采集时刻，只供其后生成的预测。 [现有回填输入](https://github.com/qw5563680/FOOTBALL/blob/d1011eb88bb1e5a259877197353b3ee4cb89b7c1/.github/workflows/football-feeds.yml#L661-L700)

| 来源 | 赛事代码 | 赛季 | 目标 | 已核可先补 | 待身份或状态核对 |
| --- | --- | --- | ---: | ---: | ---: |
| FD | E0 英超 | 2627 | 27 | 按 CSV 核对 | 以逐场响应为准 |
| FD | E1 英冠 | 2627 | 36 | 按 CSV 核对 | 以逐场响应为准 |
| FD | SP1 西甲 | 2627 | 23 | 按 CSV 核对 | 以逐场响应为准 |
| FD | I1 意甲 | 2627 | 23 | 按 CSV 核对 | 以逐场响应为准 |
| FD | D1 德甲 | 2627 | 23 | 按 CSV 核对 | 以逐场响应为准 |
| FD | F1 法甲 | 2627 | 20 | 按 CSV 核对 | 以逐场响应为准 |
| FD | F2 法乙 | 2627 | 15 | 按 CSV 核对 | 以逐场响应为准 |
| FD | N1 荷甲 | 2627 | 25 | 按 CSV 核对 | 以逐场响应为准 |
| FD | P1 葡超 | 2627 | 11 | 按 CSV 核对 | 以逐场响应为准 |
| API-Football | 39 英超 | 2026 | 21 | 10 | 11 |
| API-Football | 140 西甲 | 2026 | 12 | 6 | 6 |
| API-Football | 135 意甲 | 2026 | 13 | 5 | 8 |
| API-Football | 78 德甲 | 2026 | 17 | 10 | 7 |

## 逐场 FD 射正清单

下表每场的 FD 主、客射正均为缺失。比赛 ID 为现有实验历史采用的同场代表。

### 11-06 至 11-08

| 北京时间开球 | 联赛／FD 分区 | 主队 vs 客队 | 库内比赛 ID |
| --- | --- | --- | --- |
| 11-07 03:00 | 法乙／F2 | 布洛涅 vs 阿纳西 | `fd:F2:20261106:boulogne:annecy` |
| 11-07 03:00 | 法乙／F2 | 第戎 vs 圣旺红星 | `fd:F2:20261106:dijon:red-star` |
| 11-07 03:00 | 法乙／F2 | 敦刻尔克 vs 甘冈 | `fd:F2:20261106:dunkerque:guingamp` |
| 11-07 03:00 | 法乙／F2 | 格勒诺布 vs 兰斯 | `fd:F2:20261106:grenoble:reims` |
| 11-07 03:00 | 法乙／F2 | 蒙彼利埃 vs 梅斯 | `jc:2042558` |
| 11-07 03:00 | 荷甲／N1 | 威廉二世 vs 兹沃勒 | `jc:2042559` |
| 11-07 03:30 | 德甲／D1 | 汉堡 vs 门兴 | `jc:2042561` |
| 11-07 03:45 | 意甲／I1 | 威尼斯 vs 乌迪内斯 | `jc:2042562` |
| 11-07 03:45 | 法甲／F1 | 图卢兹 vs 斯特拉斯 | `jc:2042563` |
| 11-07 04:00 | 英冠／E1 | 德比郡 vs 博尔顿 | `jc:2042565` |
| 11-07 04:00 | 英超／E0 | 埃弗顿 vs 考文垂 | `jc:2042564` |
| 11-07 04:00 | 西甲／SP1 | 塞维利亚 vs 阿拉维斯 | `jc:2042566` |
| 11-07 04:45 | 葡超／P1 | 法马利康 vs 阿罗卡 | `jc:2042567` |
| 11-07 20:30 | 英冠／E1 | 布城 vs 诺维奇 | `fd:E1:20261107:bristol-city:norwich` |
| 11-07 20:30 | 英冠／E1 | 雷克斯 vs 伍尔弗 | `fd:E1:20261107:wrexham:wolves` |
| 11-07 20:30 | 英冠／E1 | 朴次茅斯 vs 斯托克城 | `jc:2042588` |
| 11-07 20:30 | 英超／E0 | 利兹联 vs 热刺 | `jc:2042587` |
| 11-07 21:00 | 法乙／F2 | 克莱蒙 vs 罗德兹 | `fd:F2:20261107:clermont:rodez` |
| 11-07 21:00 | 西甲／SP1 | 马拉加 vs 桑坦德 | `jc:2042589` |
| 11-07 22:00 | 意甲／I1 | 都灵 vs 莱切 | `jc:2042590` |
| 11-07 22:00 | 意甲／I1 | 卡利亚里 vs 弗洛西诺 | `jc:2042591` |
| 11-07 22:30 | 德甲／D1 | 莱红牛 vs 奥格斯堡 | `jc:2042592` |
| 11-07 22:30 | 德甲／D1 | 帕德博恩 vs 法兰克福 | `jc:2042593` |
| 11-07 22:30 | 德甲／D1 | 多特蒙德 vs 埃沃斯堡 | `jc:2042594` |
| 11-07 22:30 | 德甲／D1 | 美因茨 vs 拜仁 | `jc:2042595` |
| 11-07 23:00 | 英冠／E1 | 布莱克本 vs 西汉姆联 | `fd:E1:20261107:blackburn:west-ham` |
| 11-07 23:00 | 英冠／E1 | 加的夫城 vs 伯恩利 | `fd:E1:20261107:cardiff:burnley` |
| 11-07 23:00 | 英冠／E1 | 查尔顿 vs 谢菲联 | `fd:E1:20261107:charlton:sheffield-united` |
| 11-07 23:00 | 英冠／E1 | 普雷斯顿 vs 南安普敦 | `fd:E1:20261107:preston:southampton` |
| 11-07 23:00 | 英冠／E1 | 女王巡游 vs 林肯城 | `fd:E1:20261107:qpr:lincoln` |
| 11-07 23:00 | 英冠／E1 | 沃特福德 vs 米堡 | `fd:E1:20261107:watford:middlesbrough` |
| 11-07 23:00 | 英冠／E1 | 西布罗姆 vs 米尔沃尔 | `fd:E1:20261107:west-brom:millwall` |
| 11-07 23:00 | 英冠／E1 | 伯明翰 vs 斯旺西 | `jc:2042598` |
| 11-07 23:00 | 英超／E0 | 阿森纳 vs 赫尔城 | `jc:2042596` |
| 11-07 23:00 | 英超／E0 | 富勒姆 vs 纽卡斯尔 | `jc:2042597` |
| 11-07 23:15 | 西甲／SP1 | 西班牙人 vs 拉科 | `jc:2042600` |
| 11-07 23:30 | 荷甲／N1 | 福图纳 vs 特尔斯达 | `jc:2042601` |
| 11-08 01:00 | 意甲／I1 | 帕尔马 vs 博洛尼亚 | `jc:2042603` |
| 11-08 01:30 | 德甲／D1 | 斯图加特 vs 不来梅 | `jc:2042605` |
| 11-08 01:30 | 英超／E0 | 诺丁汉 vs 曼城 | `jc:2042604` |
| 11-08 01:30 | 西甲／SP1 | 奥萨苏纳 vs 毕尔巴鄂 | `jc:2042606` |
| 11-08 01:45 | 荷甲／N1 | 海牙 vs 鹿斯巴达 | `fd:N1:20261107:den-haag:sparta-rotterdam` |
| 11-08 02:00 | 法甲／F1 | 欧塞尔 vs 巴黎 | `jc:2042607` |
| 11-08 02:00 | 葡超／P1 | 阿尔维卡 vs 卡萨皮亚 | `jc:2042608` |
| 11-08 03:00 | 法乙／F2 | 波城 vs 南特 | `fd:F2:20261107:pau-fc:nantes` |
| 11-08 03:00 | 法乙／F2 | 圣埃蒂安 vs 拉瓦勒 | `fd:F2:20261107:st-etienne:laval` |
| 11-08 03:45 | 意甲／I1 | 罗马 vs 萨索洛 | `jc:2042609` |
| 11-08 04:00 | 荷甲／N1 | SBV精英 vs 前进之鹰 | `fd:N1:20261107:excelsior:go-ahead-eagles` |
| 11-08 04:00 | 西甲／SP1 | 巴伦西亚 vs 皇马 | `fd:SP1:20261107:valencia:real-madrid` |
| 11-08 04:05 | 法甲／F1 | 巴黎圣曼 vs 特鲁瓦 | `fd:F1:20261107:paris-sg:troyes` |
| 11-08 04:30 | 葡超／P1 | 里斯本 vs 摩雷伦斯 | `fd:P1:20261107:sp-lisbon:moreirense` |
| 11-08 19:15 | 荷甲／N1 | 海伦芬 vs 费耶诺德 | `fd:N1:20261108:heerenveen:feyenoord` |
| 11-08 19:30 | 意甲／I1 | 那不勒斯 vs 拉齐奥 | `jc:2042617` |
| 11-08 21:00 | 西甲／SP1 | 埃尔切 vs 贝蒂斯 | `jc:2042618` |
| 11-08 21:30 | 荷甲／N1 | 特温特 vs 阿贾克斯 | `jc:2042620` |
| 11-08 22:00 | 意甲／I1 | 蒙扎 vs 亚特兰大 | `jc:2042625` |
| 11-08 22:00 | 意甲／I1 | 热那亚 vs AC米兰 | `jc:2042626` |
| 11-08 22:00 | 法甲／F1 | 雷恩 vs 里尔 | `fd:F1:20261108:rennes:lille` |
| 11-08 22:00 | 英超／E0 | 布赖顿 vs 布伦特 | `fd:E0:20261108:brighton:brentford` |
| 11-08 22:00 | 英超／E0 | 桑德兰 vs 切尔西 | `jc:2042622` |
| 11-08 22:00 | 英超／E0 | 伊普斯 vs 伯恩茅斯 | `jc:2042623` |
| 11-08 22:00 | 英超／E0 | 水晶宫 vs 利物浦 | `jc:2042624` |
| 11-08 22:30 | 德甲／D1 | 科隆 vs 勒沃库森 | `jc:2042627` |
| 11-08 23:15 | 西甲／SP1 | 皇家社会 vs 巴列卡诺 | `jc:2042628` |
| 11-08 23:30 | 葡超／P1 | 葡国民 vs 维塞乌 | `fd:P1:20261108:nacional:academico-viseu` |
| 11-08 23:30 | 葡超／P1 | 圣克拉拉 vs 吉维森特 | `fd:P1:20261108:santa-clara:gil-vicente` |
| 11-08 23:45 | 荷甲／N1 | 坎布尔 vs 埃因霍温 | `fd:N1:20261108:cambuur:psv-eindhoven` |
| 11-08 23:45 | 荷甲／N1 | 阿尔克马 vs 格罗宁根 | `jc:2042630` |

### 11-21 至 11-23

| 北京时间开球 | 联赛／FD 分区 | 主队 vs 客队 | 库内比赛 ID |
| --- | --- | --- | --- |
| 11-21 03:00 | 法乙／F2 | 阿纳西 vs 克莱蒙 | `fd:F2:20261120:annecy:clermont` |
| 11-21 03:00 | 法乙／F2 | 甘冈 vs 罗德兹 | `fd:F2:20261120:guingamp:rodez` |
| 11-21 03:00 | 法乙／F2 | 梅斯 vs 布洛涅 | `fd:F2:20261120:metz:boulogne` |
| 11-21 03:00 | 法乙／F2 | 南锡 vs 第戎 | `fd:F2:20261120:nancy:dijon` |
| 11-21 03:00 | 法乙／F2 | 圣旺红星 vs Pau | `fd:F2:20261120:red-star:pau-fc` |
| 11-21 03:30 | 德甲／D1 | 拜仁 vs 科隆 | `jc:2042884` |
| 11-21 03:45 | 法甲／F1 | 特鲁瓦 vs 勒阿弗尔 | `jc:2042885` |
| 11-21 04:00 | 西甲／SP1 | 毕尔巴鄂 vs 西班牙人 | `jc:2042886` |
| 11-21 20:30 | 英冠／E1 | 诺维奇 vs 加的夫城 | `fd:E1:20261121:norwich:cardiff` |
| 11-21 20:30 | 英冠／E1 | 南安普敦 vs 德比郡 | `fd:E1:20261121:southampton:derby` |
| 11-21 20:30 | 英冠／E1 | 米尔沃尔 vs 女王巡游 | `jc:2042907` |
| 11-21 20:30 | 英超／E0 | 曼城 vs 富勒姆 | `jc:2042906` |
| 11-21 21:00 | 法乙／F2 | 拉瓦勒 vs 蒙彼利埃 | `fd:F2:20261121:laval:montpellier` |
| 11-21 21:00 | 西甲／SP1 | 阿拉维斯 vs 拉科 | `fd:SP1:20261121:alaves:la-coruna` |
| 11-21 22:00 | 意甲／I1 | 拉齐奥 vs 莱切 | `fd:I1:20261121:lazio:lecce` |
| 11-21 22:00 | 意甲／I1 | 科莫 vs 卡利亚里 | `jc:2042908` |
| 11-21 22:30 | 德甲／D1 | 勒沃库森 vs 帕德博恩 | `fd:D1:20261121:leverkusen:paderborn` |
| 11-21 22:30 | 德甲／D1 | 门兴 vs 多特蒙德 | `jc:2042909` |
| 11-21 22:30 | 德甲／D1 | 埃沃斯堡 vs 弗赖堡 | `jc:2042910` |
| 11-21 22:30 | 德甲／D1 | 法兰克福 vs 霍芬海姆 | `jc:2042911` |
| 11-21 22:30 | 德甲／D1 | 柏林联合 vs 莱红牛 | `jc:2042912` |
| 11-21 23:00 | 英冠／E1 | 博尔顿 vs 朴次茅斯 | `fd:E1:20261121:bolton:portsmouth` |
| 11-21 23:00 | 英冠／E1 | 林肯城 vs 雷克斯 | `fd:E1:20261121:lincoln:wrexham` |
| 11-21 23:00 | 英冠／E1 | 米堡 vs 布城 | `fd:E1:20261121:middlesbrough:bristol-city` |
| 11-21 23:00 | 英冠／E1 | 谢菲联 vs 沃特福德 | `fd:E1:20261121:sheffield-united:watford` |
| 11-21 23:00 | 英冠／E1 | 斯托克城 vs 伯明翰 | `fd:E1:20261121:stoke:birmingham` |
| 11-21 23:00 | 英冠／E1 | 斯旺西 vs 西布罗姆 | `fd:E1:20261121:swansea:west-brom` |
| 11-21 23:00 | 英冠／E1 | 西汉姆联 vs 普雷斯顿 | `fd:E1:20261121:west-ham:preston` |
| 11-21 23:00 | 英冠／E1 | 伍尔弗 vs 查尔顿 | `fd:E1:20261121:wolves:charlton` |
| 11-21 23:00 | 英超／E0 | 伯恩茅斯 vs 诺丁汉 | `jc:2042913` |
| 11-21 23:00 | 英超／E0 | 热刺 vs 伊普斯 | `jc:2042914` |
| 11-21 23:00 | 英超／E0 | 维拉 vs 桑德兰 | `jc:2042915` |
| 11-21 23:00 | 英超／E0 | 考文垂 vs 水晶宫 | `jc:2042916` |
| 11-21 23:00 | 英超／E0 | 切尔西 vs 利兹联 | `jc:2042917` |
| 11-21 23:15 | 西甲／SP1 | 巴列卡诺 vs 巴伦西亚 | `fd:SP1:20261121:vallecano:valencia` |
| 11-21 23:30 | 荷甲／N1 | 奈梅亨 vs 埃因霍温 | `jc:2042918` |
| 11-22 00:15 | 法甲／F1 | 尼斯 vs 巴黎圣曼 | `fd:F1:20261121:nice:paris-sg` |
| 11-22 01:00 | 意甲／I1 | 帕尔马 vs 罗马 | `jc:2042919` |
| 11-22 01:30 | 德甲／D1 | 沙尔克04 vs 斯图加特 | `jc:2042921` |
| 11-22 01:30 | 英超／E0 | 纽卡斯尔 vs 阿森纳 | `jc:2042920` |
| 11-22 01:30 | 西甲／SP1 | 塞维利亚 vs 贝蒂斯 | `jc:2042922` |
| 11-22 01:45 | 荷甲／N1 | 费耶诺德 vs SBV精英 | `fd:N1:20261121:feyenoord:excelsior` |
| 11-22 01:45 | 荷甲／N1 | 乌德勒支 vs 坎布尔 | `fd:N1:20261121:utrecht:cambuur` |
| 11-22 03:00 | 法乙／F2 | 兰斯 vs 圣埃蒂安 | `fd:F2:20261121:reims:st-etienne` |
| 11-22 03:45 | 意甲／I1 | 那不勒斯 vs 都灵 | `fd:I1:20261121:napoli:torino` |
| 11-22 03:45 | 法甲／F1 | 朗斯 vs 图卢兹 | `fd:F1:20261121:lens:toulouse` |
| 11-22 03:45 | 法甲／F1 | 里尔 vs 里昂 | `fd:F1:20261121:lille:lyon` |
| 11-22 03:45 | 法甲／F1 | 斯特拉斯 vs 布雷斯特 | `fd:F1:20261121:strasbourg:brest` |
| 11-22 03:45 | 法甲／F1 | 摩纳哥 vs 欧塞尔 | `jc:2042923` |
| 11-22 04:00 | 荷甲／N1 | 格罗宁根 vs 海伦芬 | `fd:N1:20261121:groningen:heerenveen` |
| 11-22 04:00 | 荷甲／N1 | 特尔斯达 vs 兹沃勒 | `fd:N1:20261121:telstar:zwolle` |
| 11-22 04:00 | 西甲／SP1 | 皇马 vs 塞尔塔 | `fd:SP1:20261121:real-madrid:celta` |
| 11-22 19:15 | 荷甲／N1 | 特温特 vs 威廉二世 | `jc:2042926` |
| 11-22 19:30 | 意甲／I1 | 尤文图斯 vs 威尼斯 | `jc:2042927` |
| 11-22 20:00 | 英冠／E1 | 伯恩利 vs 布莱克本 | `jc:2042928` |
| 11-22 21:00 | 西甲／SP1 | 巴萨 vs 比利亚雷 | `jc:2042929` |
| 11-22 21:30 | 荷甲／N1 | 阿贾克斯 vs 海牙 | `fd:N1:20261122:ajax:den-haag` |
| 11-22 21:30 | 荷甲／N1 | 鹿斯巴达 vs 阿尔克马 | `jc:2042930` |
| 11-22 22:00 | 意甲／I1 | 博洛尼亚 vs 乌迪内斯 | `jc:2042931` |
| 11-22 22:00 | 意甲／I1 | 萨索洛 vs 热那亚 | `jc:2042932` |
| 11-22 22:00 | 法甲／F1 | 巴黎 vs 昂热 | `fd:F1:20261122:paris-fc:angers` |
| 11-22 22:00 | 英超／E0 | 赫尔城 vs 布赖顿 | `fd:E0:20261122:hull:brighton` |
| 11-22 22:30 | 德甲／D1 | 奥格斯堡 vs 美因茨 | `jc:2042933` |
| 11-22 23:15 | 西甲／SP1 | 桑坦德 vs 皇家社会 | `jc:2042934` |
| 11-22 23:45 | 荷甲／N1 | 前进之鹰 vs 福图纳 | `fd:N1:20261122:go-ahead-eagles:for-sittard` |
| 11-23 00:15 | 法甲／F1 | 洛里昂 vs 雷恩 | `fd:F1:20261122:lorient:rennes` |
| 11-23 00:30 | 德甲／D1 | 不来梅 vs 汉堡 | `jc:2042936` |
| 11-23 00:30 | 英超／E0 | 利物浦 vs 曼联 | `jc:2042935` |
| 11-23 01:00 | 意甲／I1 | AC米兰 vs 弗洛西诺 | `jc:2042937` |
| 11-23 01:30 | 西甲／SP1 | 奥萨苏纳 vs 马拉加 | `fd:SP1:20261122:osasuna:malaga` |
| 11-23 03:45 | 意甲／I1 | 亚特兰大 vs 国际米兰 | `jc:2042939` |
| 11-23 03:45 | 法甲／F1 | 马赛 vs 勒芒 | `jc:2042940` |
| 11-23 04:00 | 西甲／SP1 | 赫塔费 vs 马竞 | `jc:2042941` |

### 11-27 至 11-29

| 北京时间开球 | 联赛／FD 分区 | 主队 vs 客队 | 库内比赛 ID |
| --- | --- | --- | --- |
| 11-28 03:00 | 荷甲／N1 | 格罗宁根 vs 威廉二世 | `jc:2043057` |
| 11-28 03:30 | 德甲／D1 | 不来梅 vs 门兴 | `jc:2043059` |
| 11-28 03:45 | 意甲／I1 | 威尼斯 vs 博洛尼亚 | `jc:2043060` |
| 11-28 03:45 | 法甲／F1 | 布雷斯特 vs 巴黎 | `jc:2043061` |
| 11-28 04:00 | 英冠／E1 | 南安普敦 vs 米堡 | `jc:2043063` |
| 11-28 04:00 | 英超／E0 | 诺丁汉 vs 切尔西 | `jc:2043062` |
| 11-28 04:00 | 西甲／SP1 | 莱万特 vs 桑坦德 | `jc:2043064` |
| 11-28 04:15 | 葡超／P1 | 马里迪莫 vs 葡国民 | `fd:P1:20261127:maritimo:nacional` |
| 11-28 04:15 | 葡超／P1 | 马里迪莫 vs fdorg:team:5529 | `fdorg:567361` |
| 11-28 20:30 | 英冠／E1 | 林肯城 vs 伍尔弗 | `fd:E1:20261128:lincoln:wolves` |
| 11-28 20:30 | 英冠／E1 | 普雷斯顿 vs 诺维奇 | `fd:E1:20261128:preston:norwich` |
| 11-28 20:30 | 英冠／E1 | 布莱克本 vs 查尔顿 | `jc:2043090` |
| 11-28 21:00 | 西甲／SP1 | 贝蒂斯 vs 巴列卡诺 | `jc:2043091` |
| 11-28 22:00 | 意甲／I1 | 弗洛西诺 vs 帕尔马 | `jc:2043092` |
| 11-28 22:30 | 德甲／D1 | 帕德博恩 vs 沙尔克04 | `jc:2043093` |
| 11-28 22:30 | 德甲／D1 | 科隆 vs 埃沃斯堡 | `jc:2043094` |
| 11-28 22:30 | 德甲／D1 | 汉堡 vs 拜仁 | `jc:2043095` |
| 11-28 22:30 | 德甲／D1 | 美因茨 vs 柏林联合 | `jc:2043096` |
| 11-28 23:00 | 英冠／E1 | 伯明翰 vs 博尔顿 | `fd:E1:20261128:birmingham:bolton` |
| 11-28 23:00 | 英冠／E1 | 德比郡 vs 沃特福德 | `fd:E1:20261128:derby:watford` |
| 11-28 23:00 | 英冠／E1 | 米尔沃尔 vs 伯恩利 | `fd:E1:20261128:millwall:burnley` |
| 11-28 23:00 | 英冠／E1 | 西布罗姆 vs 布城 | `fd:E1:20261128:west-brom:bristol-city` |
| 11-28 23:00 | 英冠／E1 | 西汉姆联 vs 斯托克城 | `fd:E1:20261128:west-ham:stoke` |
| 11-28 23:00 | 英冠／E1 | 雷克斯 vs 朴次茅斯 | `fd:E1:20261128:wrexham:portsmouth` |
| 11-28 23:00 | 英冠／E1 | 女王巡游 vs 谢菲联 | `jc:2043099` |
| 11-28 23:00 | 英超／E0 | 曼联 vs 布伦特 | `jc:2043097` |
| 11-28 23:00 | 英超／E0 | 利兹联 vs 考文垂 | `jc:2043098` |
| 11-28 23:15 | 西甲／SP1 | 马拉加 vs 毕尔巴鄂 | `fd:SP1:20261128:malaga:ath-bilbao` |
| 11-28 23:30 | 荷甲／N1 | SBV精英 vs 特尔斯达 | `fd:N1:20261128:excelsior:telstar` |
| 11-28 23:30 | 葡超／P1 | 阿罗卡 vs 里奥阿维 | `fd:P1:20261128:arouca:rio-ave` |
| 11-28 23:30 | 葡超／P1 | 摩雷伦斯 vs 圣克拉拉 | `jc:2043100` |
| 11-29 00:15 | 法甲／F1 | 昂热 vs 朗斯 | `fd:F1:20261128:angers:lens` |
| 11-29 01:00 | 意甲／I1 | 都灵 vs 拉齐奥 | `jc:2043101` |
| 11-29 01:30 | 德甲／D1 | 斯图加特 vs 法兰克福 | `jc:2043104` |
| 11-29 01:30 | 英超／E0 | 伊普斯 vs 维拉 | `jc:2043103` |
| 11-29 01:30 | 西甲／SP1 | 埃尔切 vs 马竞 | `jc:2043105` |
| 11-29 01:45 | 荷甲／N1 | 埃因霍温 vs 前进之鹰 | `fd:N1:20261128:psv-eindhoven:go-ahead-eagles` |
| 11-29 02:00 | 葡超／P1 | 维塞乌 vs 阿尔维卡 | `fd:P1:20261128:academico-viseu:alverca` |
| 11-29 03:45 | 意甲／I1 | 国际米兰 vs 热那亚 | `jc:2043106` |
| 11-29 03:45 | 法甲／F1 | 勒阿弗尔 vs 斯特拉斯 | `fd:F1:20261128:le-havre:strasbourg` |
| 11-29 03:45 | 法甲／F1 | 尼斯 vs 特鲁瓦 | `fd:F1:20261128:nice:troyes` |
| 11-29 03:45 | 法甲／F1 | 巴黎圣曼 vs 洛里昂 | `fd:F1:20261128:paris-sg:lorient` |
| 11-29 03:45 | 法甲／F1 | 勒芒 vs 里尔 | `jc:2043107` |
| 11-29 04:00 | 荷甲／N1 | 坎布尔 vs 鹿斯巴达 | `jc:2043108` |
| 11-29 04:00 | 西甲／SP1 | 皇马 vs 阿拉维斯 | `fd:SP1:20261128:real-madrid:alaves` |
| 11-29 04:30 | 葡超／P1 | 吉马良斯 vs 阿马多拉 | `fd:P1:20261128:guimaraes:estrela` |
| 11-29 19:15 | 荷甲／N1 | 海牙 vs 乌德勒支 | `jc:2043114` |
| 11-29 19:30 | 意甲／I1 | 乌迪内斯 vs 佛罗伦萨 | `jc:2043115` |
| 11-29 20:00 | 英冠／E1 | 斯旺西 vs 加的夫城 | `fd:E1:20261129:swansea:cardiff` |
| 11-29 20:00 | 英超／E0 | 埃弗顿 vs 利物浦 | `jc:2043116` |
| 11-29 21:00 | 西甲／SP1 | 巴伦西亚 vs 奥萨苏纳 | `jc:2043117` |
| 11-29 21:30 | 荷甲／N1 | 费耶诺德 vs 阿贾克斯 | `fd:N1:20261129:feyenoord:ajax` |
| 11-29 21:30 | 荷甲／N1 | 福图纳 vs 海伦芬 | `fd:N1:20261129:for-sittard:heerenveen` |
| 11-29 22:00 | 意甲／I1 | 萨索洛 vs 那不勒斯 | `jc:2043118` |
| 11-29 22:00 | 法甲／F1 | 欧塞尔 vs 马赛 | `fd:F1:20261129:auxerre:marseille` |
| 11-29 22:05 | 英超／E0 | 布赖顿 vs 纽卡斯尔 | `fd:E0:20261129:brighton:newcastle` |
| 11-29 22:05 | 英超／E0 | 富勒姆 vs 伯恩茅斯 | `jc:2043120` |
| 11-29 22:05 | 英超／E0 | 桑德兰 vs 热刺 | `jc:2043121` |
| 11-29 22:05 | 英超／E0 | 水晶宫 vs 赫尔城 | `jc:2043122` |
| 11-29 22:30 | 德甲／D1 | 弗赖堡 vs 莱红牛 | `jc:2043123` |
| 11-29 23:15 | 西甲／SP1 | 拉科 vs 巴萨 | `jc:2043124` |
| 11-29 23:45 | 荷甲／N1 | 兹沃勒 vs 阿尔克马 | `fd:N1:20261129:zwolle:az-alkmaar` |

## 逐场 API-Football xG 清单

下表每场的 API-Football 主、客 xG 均为缺失。P/F 的 API 比赛号可以直接在固定索引按号复核。I 给出所挂的旧索引对象；A 中的 API 号码是原件候选。P/F 最后一列为旧窗口两班的 APIF 赛程状态，独立于库内比赛状态。

### 11-06 至 11-08

| 北京时间开球 | 联赛 | 主队 vs 客队 | 库内比赛 ID | API 比赛号 | 原因与证据 |
| --- | --- | --- | --- | --- | --- |
| 11-07 03:30 | 德甲 | 汉堡 vs 门兴 | `jc:2042561` | 1575218 | I · fdorg:565852 |
| 11-07 03:45 | 意甲 | 威尼斯 vs 乌迪内斯 | `jc:2042562` | 1550196 | I · fdorg:558537 |
| 11-07 04:00 | 英超 | 埃弗顿 vs 考文垂 | `jc:2042564` | 1557460 | I · fdorg:560634 |
| 11-07 04:00 | 西甲 | 塞维利亚 vs 阿拉维斯 | `jc:2042566` | 1570450 | I · fdorg:564740 |
| 11-07 20:30 | 英超 | 利兹联 vs 热刺 | `jc:2042587` | 1557463 | I · fdorg:560632 |
| 11-07 21:00 | 西甲 | 马拉加 vs 桑坦德 | `jc:2042589` | 1570447 | I · fdorg:564744 |
| 11-07 22:00 | 意甲 | 都灵 vs 莱切 | `jc:2042590` | 1550195 | I · fdorg:558532 |
| 11-07 22:00 | 意甲 | 卡利亚里 vs 弗洛西诺 | `jc:2042591` | 1550188 | I · fdorg:558534 |
| 11-07 22:30 | 德甲 | 莱红牛 vs 奥格斯堡 | `jc:2042592` | 1575213 | I · fdorg:565848 |
| 11-07 22:30 | 德甲 | 帕德博恩 vs 法兰克福 | `jc:2042593` | 1575220 | I · fdorg:565853 |
| 11-07 22:30 | 德甲 | 多特蒙德 vs 埃沃斯堡 | `jc:2042594` | 1575212 | I · fdorg:565850 |
| 11-07 22:30 | 德甲 | 美因茨 vs 拜仁 | `jc:2042595` | 1575217 | I · fdorg:565851 |
| 11-07 23:00 | 英超 | 阿森纳 vs 赫尔城 | `jc:2042596` | 1557457 | I · fdorg:560640 |
| 11-07 23:00 | 英超 | 富勒姆 vs 纽卡斯尔 | `jc:2042597` | 1557461 | I · fdorg:560633 |
| 11-07 23:15 | 西甲 | 西班牙人 vs 拉科 | `jc:2042600` | 1570446 | I · fdorg:564745 |
| 11-08 01:00 | 意甲 | 帕尔马 vs 博洛尼亚 | `jc:2042603` | 1550194 | I · fdorg:558535 |
| 11-08 01:30 | 德甲 | 斯图加特 vs 不来梅 | `jc:2042605` | 1575214 | I · fdorg:565849 |
| 11-08 01:30 | 英超 | 诺丁汉 vs 曼城 | `jc:2042604` | 1557465 | I · fdorg:560641 |
| 11-08 01:30 | 西甲 | 奥萨苏纳 vs 毕尔巴鄂 | `jc:2042606` | 1570448 | I · fdorg:564739 |
| 11-08 03:45 | 意甲 | 罗马 vs 萨索洛 | `jc:2042609` | 1550187 | I · fdorg:558531 |
| 11-08 19:30 | 意甲 | 那不勒斯 vs 拉齐奥 | `jc:2042617` | 1550193 | A · 候选不全／多对一 |
| 11-08 21:00 | 西甲 | 埃尔切 vs 贝蒂斯 | `jc:2042618` | 1570445 | A · 候选不全／多对一 |
| 11-08 22:00 | 意甲 | 蒙扎 vs 亚特兰大 | `jc:2042625` | 1550192 | A · 候选不全／多对一 |
| 11-08 22:00 | 意甲 | 热那亚 vs AC米兰 | `jc:2042626` | 1550190 | A · 候选不全／多对一 |
| 11-08 22:00 | 英超 | 布赖顿 vs 布伦特 | `fd:E0:20261108:brighton:brentford` | — | U · 未核到唯一编号 |
| 11-08 22:00 | 英超 | 桑德兰 vs 切尔西 | `jc:2042622` | 1557466 | A · 候选不全／多对一 |
| 11-08 22:00 | 英超 | 伊普斯 vs 伯恩茅斯 | `jc:2042623` | 1557462 | A · 候选不全／多对一 |
| 11-08 22:00 | 英超 | 水晶宫 vs 利物浦 | `jc:2042624` | 1557459 | A · 候选不全／多对一 |
| 11-08 22:30 | 德甲 | 科隆 vs 勒沃库森 | `jc:2042627` | 1575219 | A · 候选不全／多对一 |
| 11-08 23:15 | 西甲 | 皇家社会 vs 巴列卡诺 | `jc:2042628` | 1570449 | A · 候选不全／多对一 |

### 11-21 至 11-23

| 北京时间开球 | 联赛 | 主队 vs 客队 | 库内比赛 ID | API 比赛号 | 原因与证据 |
| --- | --- | --- | --- | --- | --- |
| 11-21 22:00 | 意甲 | 科莫 vs 卡利亚里 | `jc:2042908` | 1550200 | P · FT / FT |
| 11-21 22:30 | 德甲 | 门兴 vs 多特蒙德 | `jc:2042909` | 1575226 | P · FT / FT |
| 11-21 22:30 | 德甲 | 埃沃斯堡 vs 弗赖堡 | `jc:2042910` | 1575229 | P · FT / FT |
| 11-21 22:30 | 德甲 | 法兰克福 vs 霍芬海姆 | `jc:2042911` | 1575223 | P · FT / FT |
| 11-21 22:30 | 德甲 | 柏林联合 vs 莱红牛 | `jc:2042912` | 1575225 | P · FT / FT |
| 11-21 23:00 | 英超 | 伯恩茅斯 vs 诺丁汉 | `jc:2042913` | 1557468 | P · FT / FT |
| 11-21 23:00 | 英超 | 热刺 vs 伊普斯 | `jc:2042914` | 1557476 | P · FT / FT |
| 11-21 23:00 | 英超 | 维拉 vs 桑德兰 | `jc:2042915` | 1557467 | P · FT / FT |
| 11-21 23:00 | 英超 | 考文垂 vs 水晶宫 | `jc:2042916` | 1557471 | P · 2H / 2H |
| 11-21 23:00 | 英超 | 切尔西 vs 利兹联 | `jc:2042917` | 1557470 | P · 2H / 2H |
| 11-21 23:15 | 西甲 | 巴列卡诺 vs 巴伦西亚 | `fd:SP1:20261121:vallecano:valencia` | 1570460 | F · 2H / 2H |
| 11-22 21:00 | 西甲 | 巴萨 vs 比利亚雷 | `jc:2042929` | 1570455 | P · FT / FT |
| 11-22 22:00 | 意甲 | 博洛尼亚 vs 乌迪内斯 | `jc:2042931` | 1550199 | P · FT / FT |
| 11-22 22:00 | 意甲 | 萨索洛 vs 热那亚 | `jc:2042932` | 1550206 | P · FT / FT |
| 11-22 22:00 | 英超 | 赫尔城 vs 布赖顿 | `fd:E0:20261122:hull:brighton` | — | U · 未核到唯一编号 |
| 11-22 22:30 | 德甲 | 奥格斯堡 vs 美因茨 | `jc:2042933` | 1575224 | P · FT / FT |
| 11-22 23:15 | 西甲 | 桑坦德 vs 皇家社会 | `jc:2042934` | 1570459 | P · FT / FT |

### 11-27 至 11-29

| 北京时间开球 | 联赛 | 主队 vs 客队 | 库内比赛 ID | API 比赛号 | 原因与证据 |
| --- | --- | --- | --- | --- | --- |
| 11-28 21:00 | 西甲 | 贝蒂斯 vs 巴列卡诺 | `jc:2043091` | 1570463 | P · FT / FT |
| 11-28 22:00 | 意甲 | 弗洛西诺 vs 帕尔马 | `jc:2043092` | 1550210 | P · FT / FT |
| 11-28 22:30 | 德甲 | 帕德博恩 vs 沙尔克04 | `jc:2043093` | 1575238 | P · FT / FT |
| 11-28 22:30 | 德甲 | 科隆 vs 埃沃斯堡 | `jc:2043094` | 1575236 | P · FT / FT |
| 11-28 22:30 | 德甲 | 汉堡 vs 拜仁 | `jc:2043095` | 1575235 | P · FT / FT |
| 11-28 22:30 | 德甲 | 美因茨 vs 柏林联合 | `jc:2043096` | 1575234 | P · FT / FT |
| 11-28 23:00 | 英超 | 曼联 vs 布伦特 | `jc:2043097` | 1557484 | P · FT / FT |
| 11-28 23:00 | 英超 | 利兹联 vs 考文垂 | `jc:2043098` | 1557483 | P · FT / FT |
| 11-29 21:00 | 西甲 | 巴伦西亚 vs 奥萨苏纳 | `jc:2043117` | 1570472 | P · FT / FT |
| 11-29 22:00 | 意甲 | 萨索洛 vs 那不勒斯 | `jc:2043118` | 1550213 | P · FT / FT |
| 11-29 22:05 | 英超 | 布赖顿 vs 纽卡斯尔 | `fd:E0:20261129:brighton:newcastle` | — | U · 未核到唯一编号 |
| 11-29 22:05 | 英超 | 富勒姆 vs 伯恩茅斯 | `jc:2043120` | 1557481 | P · FT / FT |
| 11-29 22:05 | 英超 | 桑德兰 vs 热刺 | `jc:2043121` | 1557486 | P · FT / FT |
| 11-29 22:05 | 英超 | 水晶宫 vs 赫尔城 | `jc:2043122` | 1557479 | P · FT / FT |
| 11-29 22:30 | 德甲 | 弗赖堡 vs 莱红牛 | `jc:2043123` | 1575233 | P · FT / FT |
| 11-29 23:15 | 西甲 | 拉科 vs 巴萨 | `jc:2043124` | 1570465 | P · FT / FT |

## 固定归档怎样复算

先把固定提交和所列文件取到本地。Release 只读取固定清单里的既有资产，没有访问体育数据供应商。对应季实际读取 16 个技术行分片，共 1,558,046 字节。以下命令从该提交取本节用的 Git 文件，再从 GitHub 下载清单列出的 16 份既有 Release 分片，后面的 Python 逐个校验 SHA256 和大小。数据仓库若为部分克隆，可在 Git 对象齐全后给 `git show` 设 `GIT_NO_LAZY_FETCH=1`。

```bash
REV=6e6d3f78e5fc1fcf598cac3078ce3a7779550e54
FEED_REPO=/path/to/local-feeds
export T107_INPUTS=/path/to/isolated-t107
mkdir -p "$T107_INPUTS/state" "$T107_INPUTS/shards"
for p in feed_manifest.json state/teams.jsonl state/matches.jsonl \
         state/apif_fixture_index.jsonl state/result_source_links.jsonl \
         state/stats_backfill_cursor.json state/stats_coverage.json; do
  git -C "$FEED_REPO" show "$REV:$p" > "$T107_INPUTS/$p"
done
PYTHONPATH=src python - <<'PY'
import json, os
from pathlib import Path
from urllib.request import urlretrieve
from zucai.predict.experiments.parallel import specifications

root = Path(os.environ["T107_INPUTS"])
manifest = json.loads((root / "feed_manifest.json").read_bytes())
leagues = {s[3] for s in specifications()}
for shard in manifest["technical_data"]["row_shards"]:
    if shard["league"] in leagues and shard["provider_season"] in {"2026", "2627"}:
        prefix = "https://github.com/qw5563680/FOOTBALL/releases/download"
        urlretrieve(f"{prefix}/{shard['tag']}/{shard['name']}", root / "shards" / shard["name"])
PY
```

在项目代码根目录，使用已安装项目及 `.[model]` 的 Python 环境。以下是用于生成上述盘点的实跑代码。数据副本与 `census.json` 都写到隔离目录。

```bash
PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 python - <<'PY'
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import zstandard
from sqlalchemy.orm import Session

from zucai.db import get_engine, init_db
from zucai.predict.experiments.history import unified_history
from zucai.predict.experiments.parallel import specifications
from zucai.result_source_links import restore_result_links
from zucai.sources.apif_stats import instant

root = Path(os.environ.get('T107_INPUTS', '/tmp/t107-coverage'))
manifest = json.loads((root / 'feed_manifest.json').read_bytes())
cutoff = instant(manifest['created_utc'])
tech = manifest['technical_data']
shards = [
    row for row in tech['row_shards']
    if row['league'] in {item[3] for item in specifications()}
    and row['provider_season'] in {'2026', '2627'}
]
zone = ZoneInfo('Asia/Shanghai')
windows = [(date(2026, 11, 6), date(2026, 11, 8)),
           (date(2026, 11, 21), date(2026, 11, 23)),
           (date(2026, 11, 27), date(2026, 11, 29))]
leagues = {item[3] for item in specifications()}

def verified(relative):
    data = (root / relative).read_bytes()
    assert manifest['files'][relative] == hashlib.sha256(data).hexdigest(), relative
    return data

def rows(relative):
    return [json.loads(line) for line in verified(relative).splitlines()]

def verified_json(relative):
    return json.loads(verified(relative))

def insert(db, table, names, data):
    db.executemany(
        f"INSERT INTO {table} ({','.join(names)}) VALUES ({','.join('?' for _ in names)})", data
    )

def window_of(kickoff):
    local = kickoff.astimezone(zone).date()
    return next((i for i, (lhs, rhs) in enumerate(windows, 1) if lhs <= local <= rhs), None)

matches = rows('state/matches.jsonl')
teams = rows('state/teams.jsonl')
team_index = {tid: (name, json.loads(aliases)) for tid, name, aliases in teams}
index_keys = tech['columns']['apif_fixture_index']
index = [dict(zip(index_keys, r, strict=True)) for r in rows('state/apif_fixture_index.jsonl')]
by_match_id, by_apif_id = defaultdict(list), {}
for item in index:
    item['evidence'] = json.loads(item['evidence'])
    by_match_id[item['match_id']].append(item)
    by_apif_id[item['provider_fixture_id']] = item
cursor = verified_json('state/stats_backfill_cursor.json')
coverage = verified_json('state/stats_coverage.json')

# Project model chooses the same exact canonical representatives; in-memory audit
# loads no scores or prices, and no forecasting, training or fetching function is called.
with TemporaryDirectory(prefix='t107-census-') as temp:
    engine = get_engine(Path(temp) / 'coverage.db')
    init_db(engine)
    with closing(sqlite3.connect(Path(temp) / 'coverage.db')) as db, db:
        db.execute('PRAGMA foreign_keys=ON')
        for table, data in [('teams', teams), ('matches', matches)]:
            assert len(data) == manifest['counts'][table]
            insert(db, table, manifest['columns'][table], data)
        verified('state/result_source_links.jsonl')
        restore_result_links(db, root, manifest)
        cols = tech['columns']['match_stats']
        providers = {'fd': 'shots_on_target', 'apif': 'expected_goals'}
        for shard in shards:
            compressed = root / 'shards' / shard['name']
            raw = compressed.read_bytes()
            assert len(raw) == shard['size'] and hashlib.sha256(raw).hexdigest() == shard['sha256']
            counts, kept = Counter(), []
            with zstandard.ZstdDecompressor().stream_reader(io.BytesIO(raw)) as reader:
                for line in io.TextIOWrapper(reader, encoding='utf-8'):
                    record = json.loads(line)
                    table = record['table']
                    assert tech['columns'][table] == record['columns']
                    counts[table] += 1
                    if table != 'match_stats':
                        continue
                    r = dict(zip(cols, record['row'], strict=True))
                    if providers.get(r['provider']) == r['stat_key']:
                        kept.append(record['row'])
            assert all(counts[k] == n for k, n in shard['counts'].items())
            insert(db, 'match_stats', cols, kept)
        assert db.execute('PRAGMA quick_check').fetchone() == ('ok',)
    census = {}
    with Session(engine) as session:
        for name, provider, stat, league, _ in specifications():
            if name not in census:
                census[name] = {'fixtures': [], 'sources': {}}
                census[name]['view'] = unified_history(session, provider=provider, as_of=cutoff)
            view, canonical = census[name]['view']
            out = census[name]['fixtures']
            for game in canonical:
                if game['league'] != league or not (window := window_of(game['kickoff_utc'])):
                    continue
                item = {key: game[key] for key in ('match_id','league','home','away','home_team_id',
                                                  'away_team_id','status','history_match_ids')}
                item.update(weekend=window, kickoff_utc=game['kickoff_utc'].isoformat(),
                            kickoff_beijing=game['kickoff_utc'].astimezone(zone).isoformat())
                item['stats'] = {side: view._value(game, game[side+'_team_id'], stat, cutoff, 'strict')
                                 for side in ['home','away']}
                links = [link for mid in game['history_match_ids'] for link in by_match_id[mid]]
                # APIF pointer alone is not an index entry and cannot schedule a statistics call.
                item['pointers'] = sorted({
                    str(view.matches[mid].get('counterpart_id')) for mid in game['history_match_ids']
                    if str(view.matches[mid].get('counterpart_id')).startswith('apif:')
                })
                assert all(link['match_id'] in game['history_match_ids'] for link in links)
                item['apif_index'] = []
                for l in links:
                    key = f"apif:{l['provider_league_id']}:{l['season']}:statistics:{l['provider_fixture_id']}:history"
                    evidence = l['evidence']
                    context = evidence.get('fixture', {}).get('fixture', {})
                    item['apif_index'].append({
                        'key': key, 'fixture_id': l['provider_fixture_id'],
                        'match_id': l['match_id'], 'status': context.get('status', {}).get('short'),
                        'context_utc': evidence.get('fixture_captured_utc', l['captured_utc']),
                        'index_url': evidence.get('fixture_raw_location', l['raw_location']),
                        'cursor': cursor['records'].get(key),
                    })
                out.append(item)
        engine.dispose()

for name, item in census.items():
    del item['view']
    print(name, 'all=', len(item['fixtures']))
    for i in range(1, 4):
        rows = [m for m in item['fixtures'] if m['weekend'] == i]
        good = [m for m in rows if all(x['value'] is not None for x in m['stats'].values())]
        missing = [m for m in rows if m not in good]
        print('weekend', i, len(good), '/', len(rows), 'missing', len(missing))
        print('good', Counter(m['league'] for m in good), 'missing',Counter(m['league'] for m in missing))
        print('missing reasons', Counter(tuple(x['missing_reason'] for x in m['stats'].values()) for m in missing))
        print('APIF indexes', Counter(tuple((x['status'], (x['cursor'] or {}).get('outcome')) for x in m['apif_index']) for m in missing))
print('coverage totals', coverage['availability_basis_counts'])
(root / 'census.json').write_text(json.dumps(census, ensure_ascii=False, indent=2))
PY
```

按 API 比赛号在每个旧窗口的数据快照重放资格。同场索引保存的 `match_id` 指到那一版 `state/matches.jsonl` 的状态，取用的原件及终场状态在索引 `evidence.fixture`。例如收录巴列卡诺这场的两次旧调度，可直接重读这四个 Git 对象。

```bash
for s in d37284a6 e9bc78b8; do
  git -C "$FEED_REPO" show "$s:state/apif_fixture_index.jsonl" | rg '^\["1570460",'
  git -C "$FEED_REPO" show "$s:state/matches.jsonl" | rg '^\["fdorg:564751",'
done
```

本次仅读取固定 Git 归档、既有 GitHub Release 和 Actions 日志。没有执行补采、触发新工作流或写正式库。
