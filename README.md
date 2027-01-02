# FOOTBALL · 中国足彩比赛分析与预测

用公开数据对中国体育彩票的足球玩法做数据分析和结果预测。核心是一个
**每场比赛的比分概率分布模型**：有了比分分布，竞彩胜平负、让球胜平负、
比分、总进球、半全场，以及 14 场胜负彩/任选 9 场，都可以从同一个分布推导出来。

> 本项目仅做数据分析与概率估计，不构成任何投注建议。

## 支持的玩法

| 玩法 | 预测输出 | 数据来源 |
| --- | --- | --- |
| 竞彩 胜平负 (had) | 主胜 / 平 / 客胜概率，对比官方赔率算期望值 | 中国竞彩网 |
| 竞彩 让球胜平负 (hhad) | 带让球线的三项概率 | 中国竞彩网 |
| 竞彩 比分 (crs) / 总进球 (ttg) / 半全场 (hafu) | 由比分分布推导 | 中国竞彩网 |
| 传统 14 场胜负彩 / 任九 | 每期 14 场的胜平负概率表与组合建议 | 体彩官网 / 500.com |

## 技术数据存储（T31 / T32 / T38）

快速开始的 `stats` 命令只把技术数据附着到已有比赛。先恢复 feeds 数据库，运行 `stats migrate`，
再回放原件；`--raw-file` 与 `--fixture-file` 均须有同名 `.meta.json` sidecar（URL、HTTP 200、
SHA256、带时区的 fetched_at_utc）。原件缺失、请求范围不一致或哈希不符即停止。
不会新建球队或比赛，也不会训练、生成特征或改写冻结预测。

- `stats ingest-fd`：九个主联赛季文件，每次一份 CSV，保存到已有 fd 比赛或经精确核验的竞彩比赛；不新建身份、不解析国别文件或赔率。T48 的额外统计关联保留原有 fdorg counterpart。
- `stats replay-fd`：按显式清单定向重放已归档 CSV；先校验全部原件、sidecar 哈希和真实捕获时间，再逐文件事务处理。绕过历史调度的 ok 游标，不请求网络，也不修改游标。
- `stats link`：以正式球队 ID 别名和同联赛季、主客、开球 ±3 小时的一对一证据建立索引；冲突写 `state/audit/stats_link_audit.csv`。
- `stats ingest-apif`：按 `--endpoint statistics|statistics_half|events|lineups|players` 分别回放；`statistics_half` 读取带 `half=true` 的原件，只写半场表 `match_half_stats`（T75 步骤 A，仅供离线使用，补采与存档另用月文件）；先用已归档 fixtures 页建立索引，导入时仍用该页核对所属比赛及 FT/AET 状态。
- `stats ingest-injuries`：离线回放伤停季页；默认全部标历史回填。只有原本的日常原件才加 `--daily`，且只有抓取早于开球的条目可记赛前捕获。未关联的记录保留空身份并写审计，不创建球队。
- `--raw-location`：离线回放时可标注长期原件归档地址；上传由 T32 云端批次统一处理。

`stats link --fetch --league 39 --season 2024 --db data/zucai.db` 仅允许 Claude 在 Actions 手动执行：
每次一页 fixtures，允许七个桥接联赛及欧冠 2、英冠 40、法乙 62、巴甲 71。仍过每日配额并保留 10 次，间隔 6.1 秒。
后四项用 `index_only` 将接口编号关联到已有比赛，不从接口导入赛程或比分。本地用 `--raw-file` 离线回放。
T31 独立回放命令不自动请求；T32 的手动作业与晚班技术增量见下方云端采集，真实验收由审查者安排。

附属表为 match_stats / match_events / match_lineups / match_injuries / apif_fixture_index，以及 T48 的 fd_stats_links。默认 feeds 仅保存
`state/apif_fixture_index.jsonl`、覆盖率、游标、审计与分片清单；四个行表不整表提交数据分支。
manifest v2 的 `technical_data.version=3` 增加伤停分片行数和 SHA256；
旧版技术归档 v1/v2 仍可恢复，旧清单不凭空增加伤停行。`restore_feeds` 默认只还原索引和审计，
日常预测每班取回一次技术行，正式计算和发布后的实验共用同一份只读库。手动取回使用 `stats restore-rows`（见快速开始）。
重复原件不重复写入，空值不覆盖有效值，更正保留旧版本，审计随数据分支归档。
额外 fd 统计关联使用可选的哈希列入清单文件 `state/fd_stats_links.jsonl`，先于技术行恢复；
旧归档没有该文件仍可恢复，T31/T32/T38 行分片格式不变。
T66 修复后，先有统计关联、后导入赛果时，原本为空的竞彩 counterpart 可以补为该关联的同一 FD 编号；
原有 fdorg 关系不替换，原统计证据不重写。后续新统计仍追加真实原件观察并逐行校验，不能因编号相同跳过证据。
历史技术行 available_utc 留空、标 backfilled；伤停按下节的真实抓取时间区分。FT 与含加时分开；2024 赛季起有全场统计的 90 分钟完赛场次，日报后的补采按 T75-2 另问上下半场统计，按开球 UTC 月份存入 `state/half_statistics/`，不进入模型。范围与缺项见 `docs/DATA_SOURCES.md`。

## T33 技术特征实验（第一轮）

T34a 起每天保留两套独立实验结果，规则见下方「每日并行实验（T34a）」；它们不替换正式模型，也不进入虚拟账户。

独立入口 `python -m zucai.predict.experiments.command` 只读取已恢复行表的 feeds 库，
按先提交的 `docs/experiments/T33-evaluation-protocol.json` 做月度选窗、每周滚动评价。
可用 `--provider fd --leagues 英超 英冠` 运行协议内子集；输出目录必须不存在。
fd 九联赛射正与 apif 四联赛 xG 分表，完整与去掉对手被射正/xGA项的消融共用完整样本。
候选系数从历史比分拟合，赔率只在模型和窗口选择全部结束后作为独立市场对照加入。

T33 原快照的回填捕获时间晚于历史截点，`strict` 仍排除这些行，冻结协议与既有结果不改。
T34a 起 strict 按真实捕获时刻判断，已在截点前抓到的回填可用于之后的预测，规则见下文。
`backfill_replay` 把历史开球+3小时当作**假设**可用时间，
只称历史回放，不能证明当时拿到了这些版本。窗口缺值保留 null，并逐场记录回退的原模型版本。
结果目录保存六列模型、市场与均匀基准、缺失原因、原始证据、训练参数、分组与配对自助区间；
完整压缩 JSONL/JSON 放数据分支 `experiments/t33/`，main 的 reports 仅放 README 和 SHA256SUMS。
本轮不接入每日预测，不修改正式参数、P2 或虚拟账户，BET 继续禁用。

## T38 伤停信息与独立实验

伤停开始入库，保留“缺阵 / 存疑”、球员 ID、原因、所属比赛和真实抓取时间；缺失原因、球员或球队身份不填零。
历史季页始终标回填，不能当作当时赛前已经看到的消息。和 T34a 一样，资料真正抓到以后才可用于之后的目标比赛。
每队取截点前最新完整名单；没有本场名单就记空缺，不当作无人受伤。另与上一场已结束比赛的首发名单取交集，
上一场阵容不全则该项为空，不估身价或主力权重。同一条目内容不变只延长末次捕获时间，变化才保留新版本。完整快照压缩到 Release，数据分支只存每页计数与哈希。

离线实验先冻结 [T38 协议](docs/experiments/T38-design-and-evaluation.md)。T34b 尚未合入时，以 T33 射正模型为宿主，
主候选只加入伤停人数差；首发缺阵人数差保留为有阵容子集的附加分析，缺失不填零。
训练用历史回放假设，目标分“严格按实际捕获时间”和“假设最近归档名单赛前已知的历史回放”两张表，独立选窗与评价，互不填空。
候选缺输入时留空，不拿原模型概率充数。历史期没有可用名单时会明确报告“证据不足”，不能说准确率已提高。
全量结果打包到 `experiments-YYYYMM` Release，上传核对哈希；不写进数据分支。
每日摘要只增加伤停存储数量与关联率，正式预测、P2、BET 和虚拟账户规则保持原样。

## 赛前缺阵一览（T112）

每个预测批次可冻结一份 `absences.json`，保留截点前最新接口整页的证据，区分两队是否列在页内。
日报在「今日与明日预测」之后列出确定缺阵球员、存疑人数、来源和采集时间，未知名单保持为空。
T109 每日开启后，日报也可用早于本批截点的联网记录补充接口没列出的一侧。正式球队模型继续按原输入计算。
T146 随新竞彩批次冻结 `web_facts.json`，保存截点前可见的联网记录出处和哈希，供以后按批次核对。
[归档与记录格式](docs/ARCHITECTURE.md#t112-赛前缺阵冻结和日报)

## 技术栈

- Python 3.11+，命令行工具 `zucai`
- SQLite 存储（单文件 `data/zucai.db`），SQLAlchemy 建模
- `requests` + `lxml` 抓取，抓到的原始页面落盘到 `data/raw/` 便于回放
- `pandas` 做特征，`scikit-learn` / `scipy` 做模型（起步用 Dixon-Coles 泊松模型，再加梯度提升）
- `pytest` 测试，抓取逻辑全部基于 `data/fixtures/` 里的离线样本测试

## 快速开始

T217 原件搬家由 `Football artifact originals` 在技术补采跑完后执行，也可在主干手动派。作业内使用
`python -m zucai.artifact_originals sweep`。它把临时附件中缺的原件长期保存在当月的 `stats-raw-YYYYMM`
或其序号库中。按附件创建日（UTC）找 `stats-raw-originals-YYYYMMDD.zip` 和同名日期的
`SHA256SUMS-raw-originals-YYYYMMDD`，先核 SHA256，再按包内 `index.json` 查原路径、大小、哈希和分包号。
[取回和续搬规则](docs/ARCHITECTURE.md#原件搬家t217)。

T188 在 Linux 上断网量技术统计还原和存档，用同一份只含索引的静态底库和清单，按顺序取第 1、11、21……个附件。

```bash
python -m zucai.stats_benchmark --database /data/base.db \
  --manifest /data/state/stats_rows_manifest.json --assets /data/releases \
  --every 10 --out /tmp/rows-run-1
```

本地附件放在 `<附件目录>/<Release 标签>/<文件名>` 或直接按文件名存放，包含伤停回执。保留清单旁原有的 `state/audit/`。
每次指定新输出目录。改用 `--every 1` 量全量并校验原行快照。临时副本可用 `--copy-dir <目录>` 放在另一块盘。
命令在私有副本上还原，再复制一份存档。上传仅计算哈希。查看 `report.json` 中分阶段秒数、进程树峰值和临时文件峰值（字节）、
索引条数、按 ID 排序的四表行哈希及沿用附件数。对比 `manifest.json` 及 `assets/`，同机各跑三次取中位数。
抽样去掉了整库快照并重新生成校验清单，核对改前、改后的抽样输出时用同一步长。

T188 只试算不发布。所有者同意后，审查者在 Football cloud feeds 选 `operation=trial`，在 `options` 中填
`{"version":"t164-pre"}` 或 `{"version":"t148-v1"}`。省略版本时用 `t164-pre`。作业使用最新数据提交的临时副本和公开附件，
不改正式指针或数据分支。查看 Actions 摘要里的用时、内存峰值和剩余硬盘，按开球日期分目录的批次附件保留 14 天。
试算发生回退时，作业报告失败，保留实际生成的批次供查因。

离线演练在 `cloud_predict run` 中指定 `--production-state <新目录>` 和 `--technical-cache <本地附件目录>`。
还原和计算分别用 `--restore-timeout`、`--formal-timeout` 指定秒数。用 `--memory-limit-mb 1` 演练两次计算都超限，
另加 `--previous-memory-limit-mb 11000` 只压低新版本上限。只在本机数据副本上确认发布后，用同一班的
`cloud_predict experiments --archive <副本> --run-id <班号> --production-state <同一目录> --offline-experiments`
把实验附件和校验文件保存在该目录下的 `offline-experiments/`。演练回执只对应本地文件，勿推送。这些覆盖参数在 Actions 中禁用。

T191-1 由审查者在 Football cloud feeds 手动选 `operation=probe`，options 只填 `{"probe_kind":"sfc-draws"}`。T206 第二轮只探测官方往期列表、单期数据和 500 开奖页，前后各检查一次每天的竞彩名单地址，另用两套请求头对照 26178 期。采集电脑将原件（哨兵除外）与结论保存为 90 天的 Actions 附件，不入库。[触发时段和异常处理](docs/DATA_SOURCES.md#t191-胜负游戏开奖记录)。

T192 从已还原的同目录存档补比赛轮次，运行 `python -m zucai.round_backfill --database data/zucai.db`，全程断网。

T215-1、T217-2 补点球胜负。每天的 `apis` 作业用最多 10 分钟读 GitHub 长期附件库里的未读包，到点停，下班接着读。已读证据随存档保留，有冲突就不补，清单读全才可凭包内证据新存。
本地运行 `python -m zucai.shootout_backfill --database data/zucai.db`，只读还原库旁的目录页和已存审计，断网也能重对后来入库的比赛。

T185 离线体检用 `python -m zucai.predict.goal_pricing.health_check --database <只读库> --batch <冻结批次目录> --parameters data/model/goal_pricing_t164-pre.json --out <输出目录>`。加 `--paths` 对照每日和回放，单用 `--compare <旧输出目录> <新输出目录>` 列出变化。

- 体检加 `--standings <存档>/state/audit/standings_probe.json <存档>/scoreboard/standings/weekly.json` 对官方积分榜，可只给一份。
- 主干每天的 `apis` 作业运行 `python -m zucai.standings_weekly collect --archive cloud-data --run-id "$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"`，UTC 周五起每周取一次。
- 记分板作业运行 `python -m zucai.standings_weekly check --archive cloud-data`，只在本周榜单或三份配置变化后还原临时库对数。

核对接口登记数时，把同一数据提交的 `state/audit/stats_link_audit.csv` 放到只读库所在目录下的相同相对路径。贴对比表时附上两份数据的提交号，同一提交多次还原得到的库文件 SHA256 可能不同。

T191-2、T191-3 断网核对胜负游戏往期开奖用 `python -m zucai.sfc_draws report --archive <数据分支目录>`。完整归档只读核对，按年列出官方没给的半场比分、已补场数及来源、还差的场次及原因、没认出的队名和比分差异。复核时半场比分相同的仍算「已补」，另列「比赛编号或来源变化」。只有开奖文件的旧归档仍将原报告写入 `sfc/draws-state.json`。

T242-1 断网回算十四场、任九复式用 `python -m zucai.sfc_backcalc --archive <数据分支目录> --data-commit <数据提交号> --out <归档外的输出目录>`，可加 `--from-issue 26160 --to-issue 26188 --caps 64 864`。只做纸面核算，BET 禁用。

T142 进球定价离线回放使用 `python -m zucai.predict.goal_pricing.replay --db <静态库> --out <新目录> --as-of <UTC截点>`。

T236 离线测量联赛水平分层用 `python -m zucai.predict.goal_pricing.level_trial --db <静态库副本> --out <新目录> --as-of <带时区的截点> [--params-file <参数文件>] [--fixture] [--workers <进程数>]`。

T147 进球定价在后台运行时，正式预测及现有实验落盘后，使用当班已核验的只读技术库计算 `goal_pricing.json`。
恢复失败、校验不符、清单缺有效技术统计或截点前没有可用技术统计时，附件记录「后台未生成」及原因代码。
后台计时包括取回技术行、读数、拟合和出预测，另列正式模型训练加出预测用时，供三天并行验收。日报和记分表继续读取各自原有的文件。

断网复算一班可先从本地缓存恢复技术行。缓存可保留 Release 的 `<tag>/<asset>` 目录结构。

```bash
python -m zucai.predict.goal_pricing.technical \
  --database <冻结库> --manifest <当班stats_rows_manifest.json> \
  --shard-cache <已下载的分片目录> --out <新的恢复目录>
PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  python -m zucai.predict.goal_pricing.daily --database <恢复目录>/zucai.db \
  --batch <冻结批次目录> --run-id <运行号> --code-sha <完整提交号> --out <新文件>
```

加 `--reference <已发布的goal_pricing.json>` 可核对技术清单、恢复行数和概率，并带回原用时和生成时刻以比较整份附件。

T257、T274 用 `python -m zucai.predict.goal_pricing.exam_extras <产物目录> --archive <数据分支检出目录> --database <feeds.db> --out <新文件夹>` 离线核算抓冷门、单关和二串一、平局、各类赛事，默认只算 `t148-v1`，正式大考完成后才可加 `--model t164-v1` 同场比较。

T270 用 `python -m zucai.predict.goal_pricing.exam_handicap <产物目录> --database <feeds.db> --tables <九个联赛的原表目录> --out <新文件夹>` 离线对照让球盘，默认只算 `t148-v1`，正式大考完成后才可加 `--model t164-v1`。

T148 比较同一场比赛有无缺阵人数时的概率：`PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m zucai.predict.goal_pricing.absence_replay --db <静态库> --out <新目录> --as-of <UTC截点>`。

T157 第一段离线回放用 `PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m zucai.predict.goal_pricing.replay --candidate t157 --db <静态库> --out <新目录> --as-of <周一结束后的北京时间周二零时>`。先冻结两个候选的选参结果，再用同一批比赛比较候选、t148-v1、闭眼基线和竞彩赔率。
静态库旁需有已核验的伤停整页回执、审计和技术归档清单。缺阵正则强度固定为 1。回放默认按开球前名单出预测，
判定只看至少一侧有真实赛前名单的比赛。加 `--reference` 可另算使用事后名单的参考表，其结果偏乐观。

T164 完整版用 `python -m zucai.predict.goal_pricing.t164_replay --help` 查看固定归档的离线回放参数。
[在 GitHub 上派一次回放](docs/ARCHITECTURE.md#最后一次回放怎么派)前，先用同一提交试跑。

已有还原库或裁小的副本，用下面第一条命令单独写还原回执。每次更换副本都要重写。
第二条是带续跑目录的一口气回放，示例只取两个窗口各三周。拆开时，改用下表的选项。

```bash
python -m zucai.predict.goal_pricing.t245_restore --db "$DB" --archive "$ARCHIVE" \
  --data-commit "$DATA" --out reconstruction.json
python -m zucai.predict.goal_pricing.t164_replay --db "$DB" --archive "$ARCHIVE" \
  --data-commit "$DATA" --reconstruction reconstruction.json --source-pr "$PR" \
  --t157-selection "$T157" --as-of "$END" --version t164-v99 --trial-weeks 1:3,9:3 \
  --checkpoint saved --out report
```

| 选项 | 用法 |
| --- | --- |
| `--trial-weeks 1:3,9:3` | 试跑从选参第 1 周和对比第 9 周各取 3 周。两段分别按有场次的周从 1 数起，版本固定为 `t164-v99`。完整回放不加此项。 |
| `--phase select --checkpoint relay --out locked` | 只选参和验力度。被中断时原样再执行，完成后保留三份锁定文件。 |
| `--locked locked --first-week 1 --weeks 3` | 给下面三种分片指定锁定目录、所选窗口内的起始周和周数。每份用各自的续跑目录，不用 `--out`。 |
| `--phase selection-data --checkpoint detail` | 只算选参明细。 |
| `--phase ablation --feature fouls --checkpoint fouls` | 去掉一项球队统计。其余三项分别用 `offsides`、`saves`、`goals_prevented`。 |
| `--phase holdout --checkpoint hold` | 只算留出和全新窗口，抽查从整个对比窗口抽好后按周分配。 |
| `--strict --locked locked --checkpoint relay --out report` | 从选参留下的续跑目录严格收尾。缺周即停，不现场补算。 |
| `--part detail --part hold --part fouls` | 收尾时每份加一次 `--part`，列全所有分片，包括其余三种统计。续算同一分片时也能用它接上先前的结果。 |

所有步骤共用原库、整份归档、选参依据、还原回执、数据与代码提交、截止时刻、版本、来源、试跑设置和运行环境。
有数据前提回执时每步都传同一份 `--data-readiness`。带 `--checkpoint` 时每周写完立即读回，
近况的键会按文字排成 20、6，不带时按数字排成 6、20，值相同。旧续跑目录没有核过伤停凭证，不能混用。
用 `python -m zucai.predict.goal_pricing.t164_report <已完成的回放目录> --out <回放目录外的新目录>` 另存胜平负和比分单选命中率表（`single_pick.json` 和 `single_pick.md`），原产物不变。

T180 在已恢复技术行的数据库副本上重标统计时段可运行 `zucai stats relabel-periods --db <副本> --raw-archives <已下载的原件包目录>`。

T175 离线定名提案使用 `python -m zucai.identity_sfc_notice --archive <归档目录> --data-commit <数据分支完整提交号> --out <输出目录>`，输出中文清单和证据 JSON，逐队批准后由范围合并生效。
赛季选参锁定两个候选及最终选中的版本后再算留出和新一块。输出包含逐场比较、输入证据、参数哈希以及数据覆盖。
球队模型读取赛果、技术统计和人员证据，竞彩赔率单放在比较文件里。
历史统计、球员明细及往期首发沿用 t148-v1 的保守可知时间。补采或赛后超过七天才取得的资料，
从赛后下一个周一 12:00 UTC 起可知。当场官方首发和伤停按实际赛前证据判断。
当前正式指针沿用原版本。

新一轮完整版的伤停读法由所有者在 `version_parameters.py` 的 `OWNER_PERSONNEL_MODE` 指定为
`expected`（猜首发）。有赛前官方首发直接用。否则在最近 10 场完整首发的出场球员中剔除确定缺阵者，
按首发频率、近期分钟、伤后回归、休息时间、比赛类别和位置等 19 项算首发概率。
带替补席和停赛时多六项，分别看上一场坐替补席、连续一场、两场、三场没进大名单、入选时首发的比例和同赛事上一场被罚下。
按月、分四类从过去的比赛学习，挑概率最高的 1 名门将和 10 名外场，同分取编号小的。
无法预知临时变阵，也猜不到近十场没出过场的新人。猜首发时阵型只供说明。

用月初球员分比较本场首发和平时首发的攻防实力，影响力度从历史比赛学，不再另扣人数或缺阵球员分量。
近十场中知道全部首发位置的不足 3 场、同类实际首发样本不足 2,000 人次、缺门将或外场不足 10 人时猜不出。
没有名单或猜不出的一侧不计这份首发实力差。查到名单且无人缺阵照常算。
启用缺阵分钟时，即使猜不出首发，也能按缺的人近十场平时踢多久来算。
详情见 [T150-4 猜首发](docs/ARCHITECTURE.md#t150-4-猜首发)。当前正式版本仍是 `t148-v1`。

换上新版本后，每周成绩单的「伤停起了多大作用」只比较至少一侧有赛前名单的比赛，每场取开球前最后发布的正式预测。
四个玩法各报带伤停减关掉伤停的每场 Log Loss，负数表示带伤停的损失更低。各自满 4 个 UTC 周才列区间，
不足 12 周的区间不可靠。这行只供核对，不触发换版。

每班 `goal_pricing.json` 同时保存 `t142-v1` 基准和 `absence_variant` 下的 `t148-v1`。
每日后台的 T148 只用同批次、已确认发布且采集早于预测截点的接口伤停名单。名单缺失的球队不调整；
双方均无名单时，两版概率和比分矩阵完全一致。附件记录每侧缺阵人数、采集时间、预期进球变化和训练用伤停行数。
断网复算带伤停版时，可按批次用 `--absences <已冻结的absences.json>` 提供同批伤停原件，再用 `--reference` 对比已发布结果。

使用 `zucai stats restore-people --db <已恢复的普通库> --archive <归档副本> --shard-cache <本地分片目录>`
核验并恢复球队资料。技术补采的教练核对报告可离线运行
`python -m zucai.stats_people_report --db <已恢复技术库> --audit <state/audit/stats_ingest_audit.csv> --as-of <UTC截点>`。
复核历史截点时，加 `--aliases <同版本的 API-Football 批准表>` 可固定球队归属依据。

### 正式模型指针（T149）

`data/model/formal_model.json` 决定当班先算并发布哪个模型。本次配置仍是 `dixon-coles`。运行清单和预测批次头冻结 `formal_model` 与 `formal_model_version`，缺少这两项的历史批次按 Dixon–Coles 读取。

指向 Dixon–Coles 时先发布旧模型，再跑实验和后台进球定价。指向 `goal-pricing` 的指定版本时，先发布进球定价，再生成带发布回执的 `dixon_coles.json`，供融合线和跨联赛评分线读取。进球定价整班失败时，本班明确记为 Dixon–Coles，并保存失败原因。单场未生成保留原原因。

离线演练可运行 `python -m zucai.cloud_predict run --archive <归档副本> --run-id <新运行号> --production-state <离线状态目录> --formal-model dixon-coles`。演练进球定价时，可将最后一个参数改为 `goal-pricing:t142-v1` 或带伤停的 `goal-pricing:t148-v1`，并加 `--technical-cache <本地分片目录>`。正式换上或换回由所有者批准后单独修改指针，旧批次按原记录读取。
离线推送到本地 Git 副本并确认正式发布回执后，用 `cloud_predict dixon-coles --archive <归档副本> --run-id <同一运行号> --production-state <同一状态目录>` 复算后台旧模型。

T164 的测试版本通过 `data/model/goal_pricing_<版本>.json` 读取冻结配置，离线可指定
`--formal-model goal-pricing:t164-pre` 演练。将来指针填了 `previous` 时，正式发布确认之后才运行上一任，
附件为 `goal_pricing_previous.json`，供每周成绩单核对。新模型整批失败先尝试上一任，再由 Dixon–Coles 顶班。
日报按这一班实际发布的正式版本显示，后台上一任不会写入账本。

**换模型后怎样读日报（T151）。** 每班看实际发布的正式模型。旧模型批次沿用原日报。进球定价批次的今日、明日预测列出胜平负、比分前五、总进球与半全场，旁边保留竞彩赔率作对照。单场未生成会列出原因；赛前缺阵一览说明这场名单是否参与计算。14 场、任九和爆冷同样读本班正式预测。

新旧模型的胜平负及其他玩法分段复盘和记分。换上或换回后的前七个北京日，日报顶部提示变更。进球定价积累前瞻场次期间暂停新纸面单，历史待结单继续结算。市场参考榜照常展示，实验线成绩见每周成绩单。整班由旧模型顶班时，日报说明原因，并按旧模型展示和记分，纸面账户继续暂停新单。

进球定价换过版本后，记分板和日报按实际报出预测的版本分开记。顶班那几场算给顶班的版本，标题仍以最近一次没有顶班的正式预测为准。换回原来的版本时，前后两段合在一起。每月战绩也按这个标准标出「现在的模型」和「上一个模型」。换版那个月，复盘开头会列出换版日期和两个版本各自的场数、猜中数。
当天正式预测用的是 `t164` 系列时，手写名单和积分榜有要处理的条目，日报会列出总数和分项数。

射正混合目标（T130）读取已恢复 90 分钟技术行的库副本，逐周对照正式模型与固定五五平均候选。结束日为 UTC 排除边界，默认九个射正联赛。

```bash
python -m zucai.predict.experiments.shots_replay --db work/feeds.db \
  --since 2023-07-01 --as-of 2026-07-01 --out work/t130-replay
```

逐场概率、各组成绩和通过条件见[离线回放说明](reports/t130-shots-hybrid-target/README.md)。

存档原件只读核查使用 `python -m zucai.archive_originals scan --archive <数据归档目录>`。历史恢复由审查者在 Football cloud feeds 手动选择 `repair-originals`。

### 核对与恢复模型副本（T168）

从数据归档副本读取 `models/packages.json` 核对 Release 附件。省略 `--run-id` 会核对索引里的全部包，
重复传入该参数可核对若干指定运行。

```bash
python -m zucai.model_package_command verify-download --archive work/feeds --run-id 47512992994-1
python -m zucai.model_package_command restore --archive work/feeds --run-id 47512992994-1 \
  --destination work/model-replay
```

恢复命令在指定的临时工作目录生成 `models/<运行号>/`。核对与恢复都验证包的大小、SHA256、
包内文件及对应的冻结预测证据。本地运行时把 `GITHUB_REPOSITORY` 设为 `qw5563680/FOOTBALL`，
通过现有的 `GITHUB_TOKEN` 环境变量授权读取 Release。

### 赛前联网事实（T109）

由 DeepSeek 审查者在 `main` 的 Football cloud feeds 手动试跑。选择 `operation=web-research`，在
`options` 填 `{"mode":"facts","max_matches":10,"facts_max_cost":"0.30"}`。单批最多 10 场，实际可用额度受
仓库 `data/web_facts.json` 的累计试跑上限约束。手动试跑的证据见 `web-research-<运行号>-<尝试号>` 附件。

T145 将每日的 `web-facts` 作业排在竞彩同步之后、预测之前，使当班发布且早于预测截点的联网记录可在当班日报显示。
自动采集每班最多 20 场、每日最多 1 美元。采集失败、超时或跳过时，预测仍按原条件运行。
每日开关在三项门槛通过后于 2026-12-04 打开。所有者当天确认纳入 05:25Z 的达标试跑，启用时间登记为 05:00Z。
冻结资料供「赛前缺阵一览」和质量统计使用，首发保留来源原句。完整路径和验收门槛见[架构说明](docs/ARCHITECTURE.md#t109-赛前联网事实)。

### 赛前联网取数后运行球队模型（开发验证）

选定一场已核实、尚未开赛的联赛比赛，程序按已核准的赛事标识筛选，再取双方各自最近 10 场同联赛已结束比赛，合并各队的主客场。杯赛、欧战、其他级别及非一线队数据跳过，缺统计的合格场次仍保留。每场核对双方 39 项技术指标、分时段比分和场地，目标场另查伤停、停赛、参赛资格、官宣首发和预计轮换。它先写入带出处和时间的冻结输入，再由项目的 Dixon–Coles 球队模型计算 90 分钟胜平负和一个主比分。有效数据不足时报告原因。

```bash
# 在可用既有凭据的验收环境设置 MATCH_ID、MODEL_FILE、WEB_BUDGET_USD。金额是整批获批的美元估算上限。
zucai predict --data-first --db data/zucai.db --match-id "$MATCH_ID" --model-file "$MODEL_FILE" \
  --forecast-archive ../cloud-data --fact-store work/prematch-facts.db --max-web-cost "$WEB_BUDGET_USD" --out work/prematch-live

# 历史回放只读截至指定时刻已捕获的资料。每次验收使用一个新的输出目录。
zucai predict --data-first --db data/zucai.db --match-id "$MATCH_ID" --model-file "$MODEL_FILE" \
  --forecast-archive ../cloud-data --fact-store work/prematch-facts.db --replay --as-of "$AS_OF_ISO" --out work/prematch-replay
```

输入库沿用已恢复的赛程、赛果和技术行。技术行存于 Release 的归档按下文 `stats restore-rows` 恢复。模型文件须在所选截点前已训练，历史预测归档须保留完整的发布与文件校验记录。打开 `report.md` 查看覆盖和模型结果，`audit-*.md` 逐场列原库值、网页值、出处、时间及是否实际入模。`forecast.json` 记录用到的字段及贡献，`training-*.json` 记录同联赛训练范围与留出成绩。比赛间隔按「两场同联赛开球间隔」展示。独立事实缓存保留原网页证据和时间，旧跨赛事缓存与旧训练特征留存供查阅。

巴伦西亚国王杯 6–0 是西甲预测的排除例。复跑时加入或拿掉这条记录，两队的西甲近十场、均值和模型概率完全一致。日职的真实缺项和原页自动读取的离线结果见[赛前同联赛取数验收](reports/prematch-data-first/README.md)。真实自动联网由 DeepSeek 在授权环境独立验证，上线由小梁决定。

核对同联赛历史里的 API-Football 角球、射门和射正时，可用 `--apif-statistics-raw <原件.json>` 加载已有原件，旁边须有原来的 `.meta.json`。复用上面的 `--replay` 命令即可零请求演练。实时 `--apif-statistics-requests` 默认为 0，经授权的单场试跑可显式设为 1。官方来源优先补合格缺项，网页只查询其余缺项，已经取得的网页证据仍参与冲突核对。详细证据见 [#283 官方统计离线复现](reports/prematch-official-statistics/README.md)。

T70 联网研究线由审查者在 `main` 的 Football cloud feeds 选择 `operation=web-research`，在 `options` 直接填入 `web_research_max_cost`（本次获批的估算上限）做单场试跑。每日默认关闭，配置与证据见[运行说明](docs/ARCHITECTURE.md#t70-联网研究线)。

澳客足彩只读探测在 Football cloud feeds 中选择本分支、`operation=probe`，选项填 `{"probe_kind":"okooo-sfc","issues":"26169,26170"}`。运行后打开 `okooo-public-*` 附件逐场核对。

T61 只读目录由审查者在 Actions 运行：`python -m zucai.cloud_feeds probe --probe-kind catalogue --archive ../cloud-data --run-id <批次>`；
竞彩过去12个完整北京时间月目录改用 `--probe-kind jc-catalogue`，仅限 `football-local` 自托管运行器。
T68 补开球时刻先离线生成清单：`python -m zucai.jc_catalogue_kickoffs plan --archive ../cloud-data --out work/t68-head-plan.json`。
由审查者在同一自托管 Actions 以 `operation=probe`、`options={"probe_kind":"jc-kickoffs","max_requests":5}`
先试最早的5场，首个失败即停；成功原件复核后另开批次提高上限（最大7000）。全量连续3次失败即停，
成功返回会重置连续计数；剩余标为未请求，恢复后仅续取缺项。
对应命令为 `python -m zucai.cloud_feeds probe --probe-kind jc-kickoffs --max-requests 5 --archive ../cloud-data --run-id <新批次>`。
此工具只保存官方时间原件，不修改比赛表或批准球队绑定；泛称赛事的关联设计已审，实现在后续B段PR交付。
T95 为欧罗巴和欧协联补官方开球时刻。审查者在采集机的手动 Actions 选择
`operation=probe`、`leagues=3,848`、`options={"probe_kind":"jc-kickoffs","max_requests":5}`。
先跑不超过 5 次的先导，之后保持相同赛事范围，按请求预算续跑。原件和真实捕获时间随既有归档保存。
用归档副本运行 `python -m zucai.identity_binding --archive <归档> --out <新目录> --leagues 3 848`，
再用 `python -m zucai.identity_canonical plan --archive <归档> --codes 3,848` 查看新建或关联提案。
所有者逐队批准后，先执行 `cloud_feeds canonical-apply`，再按获批的带范围别名执行
`cloud_feeds scoped-reconcile --leagues 3,848`。未给出范围的旧获批别名继续走原合并流程。

T99 的欧战球队列表探测由所有者批准后交 DeepSeek。在 Football cloud feeds 的托管 Actions 选择
`operation=probe`，填 `options={"probe_kind":"team-countries"}`，`leagues` 和 `seasons` 留空。
`python -m zucai.cloud_feeds probe --probe-kind team-countries --archive ../cloud-data --run-id RUN_ID`
只读取欧罗巴、欧协联当前赛季的球队列表，各尝试一次。运行摘要列实际请求数、原件路径和 SHA-256。
建档计划和批准执行都按接口球队编号核对已归档的国家字段。缺失或不一致时保持待核。
11 支球队的回放和仍需确认的欧冠占位球队见 [T99 核对结果](reports/t99-cup-team-creation/README.md)。

T68 当月补充页面由审查者在同一自托管 Actions（沿用 jc-catalogue 的运行器与所有者本机代理）以
`operation=probe`、`options={"probe_kind":"jc-supplement","max_requests":5}` 触发：
`python -m zucai.cloud_feeds probe --probe-kind jc-supplement --max-requests 5 --archive ../cloud-data --run-id <新批次>`。
取回「普查结束次日」到「触发时北京日期前一天」每天的官方按日页面，只归档原始页面与元数据，
不导入比赛；已归档且分页完整、全部结算的日子跳过。分页不全或仍有未结算比赛的日子不发布新页面，摘要列明原因，下次重取。
旧归档含未结算行时也重取；全部结算后才替换，旧页与元数据留在 `state/catalogue/supplement/superseded/<运行编号>/jc/`，
留底随归档保存恢复，不作为当前身份或开启证据。开启检查对所查赛事的未结算行明确报分母不完整。
本赛季已入库、但晚于固定十二个月清单的竞彩比赛，开启检查以之后归档的官方赛果页面作为它的官方原件（编号、时刻、状态、比分须与库内当前记录一致；同一场有多份页面须彼此一致）；十二个月清单与球队分母不因此扩大。
每次运行到请求上限即停并在摘要写明还差哪几天，重复执行自动补齐。
T68 开启证据的近 30 天重放使用每份原件 sidecar 的 `fetched_at_utc` 作为观察时间，
执行截点另作实际导入时间保存；equivalent 与 dates 两种模式均不以截点或其他原件的时间替代。
T68 严格绑定离线回放：`python -m zucai.identity_binding --archive /path/to/frozen-archive --out work/t68-binding-1`；
可用 `--fd-raw-dir /path/to/saved-fd-originals` 加入已保存且有 sidecar 的 FD 原件。只写新的提案目录，
不修改归档或数据库；第二遍用 `--previous-candidates work/t68-binding-1/apif.json` 并另选输出目录。
输出 `owner-review.md` 先按赛事汇总，再链接单队原件证据；`existing-identity-duplicates.md` 单列既有身份冲突，不能据此合并。
旧候选原样保留，诊断结果与可提案结果分开；缺准确时刻、完整竞争窗口、身份类别或唯一规范目标时继续待核。
T68 英文名球队的比赛见证（第八节第 13 项）：`python -m zucai.identity_fd_witness --archive /path/to/frozen-archive --out work/t68-fd-witness-1`。
只读归档，对只由 fd/fdorg 建立、没有接口编号的球队，在它踢过的联赛里用已归档的接口逐场记录找出唯一对应的接口球队编号
（不少于 20 场、覆盖不少于九成五、每场同一编号同一主客位置、主客都有见证、编号不被另一支 fd 球队占用）；
名称不参与判断。输出 `fd-witness.json` 与 `owner-review.md`，全部是待审提案，不写库、不改别名表、不发请求。
创建判断随之调整：别名表里已有获批接口编号的 fd/fdorg 球队不再算「未核验」；欧冠（仅建索引的路线）按登记的赛事国别参与判断。
T68 同一家俱乐部的关联（第八节第 13 项第二阶段）：`identity_canonical plan` 的输出多一栏 `link_decisions`。
依据是官方比赛见证：一支竞彩官方球队过去十二个月的每一场官方比赛，三小时内都有同一个接口球队编号处在同一主客位置
（不少于 2 场、无一例外、主客都有见证、编号唯一且不被另一支官方球队占用），且这个编号在别名表里已有获批条目、
唯一指向库内一支球队。批准后写进 `data/identity_reviews/t68-canonical-approvals.json` 的 `link_decisions`，由同一个
`canonical-apply` 入口执行：保留有历史比赛的那一行，改用竞彩官方中文名，原名与 `jc:team:<官方编号>` 记为别名；
库里若另有一行只带竞彩比赛的同名记录，把它的比赛改指到保留行后删除。比赛总数不变，回执写进同一份审计表。
顺序要求：先执行关联，再在别名表里把这些球队的规范名改成中文、并登记英文数据源的名称对照；两步之间不要隔着新的联赛比赛日。
T68 竞彩从未开售的球队（第九节）：有的联赛当前赛季名单里有预备队（如荷乙的 Jong 球队），竞彩不卖它们的比赛，也就没有官方编号。
`identity_canonical plan` 的输出多一栏 `provider_only_candidates`，逐队列出接口编号、接口队名、比赛数和阻塞原因。
所有者逐队批准并定中文名后，写进同一份批准清单的 `provider_only_decisions`，由同一个 `canonical-apply` 入口新建球队行；
它不移动比赛、不写绑定，回执写进 `state/audit/apif_provider_only_identities.csv`。接口编号的绑定仍走别名表的审批条目。
T68 跨日决定经所有者批准后，正常 `sync/apis` 在关联核对后自动应用；副本验收也可显式执行：`python -m zucai.cross_day_decisions apply --db work/review/feeds.db --registry data/identity_reviews/t68-cross-day.json`。
命令只保存实际应用回执，不改比分、球队或同场关系；批准清单当前为空，默认仍隔离待核的新增来源行。
登记移除或快照变化会停用该决定，原因写入 `state/audit/apif_cross_day_decisions.csv`；旧回执与真实应用时间保留。
T68 每日开启条件只读检查：`python -m zucai.identity_daily_gate --archive /path/to/frozen-archive --cutoff 2026-11-14T16:30:00Z --codes 307 --out work/t68-daily-review.json`。
可用 `--evidence /path/to/review-evidence.json` 提供同一归档、截点下有 SHA 的重放与恢复证据；
输出须为归档外的新文件。工具只列逐队、逐场分母及缺口，不改 `daily`；`ready_for_review` 仍须审查，缺证据不判可开。
可选 `--fd-raw-dir /path/to/saved-fd-originals` 核验独立保存的 FD 原件；其来源不计入冻结归档。
证据包的导出、重放与逐队原因字段见 [每日检查证据格式](docs/experiments/T68-daily-gate-evidence.md)。
已保存的竞彩目录可离线重算：`python -m zucai.catalogue_replay --source-dir ../cloud-data/state/catalogue/43539673769-1 --out-dir ../t65-replay --run-id t65-offline-1`；只写新目录，不请求接口、不更新正式 `latest.json`。
目录历史回填：`python -m zucai.cloud_feeds backfill --catalogue --source apif --max-requests 500 --resume --archive ../cloud-data --run-id <新批次>`。
以上命令不在开发环境使用正式密钥；本地验证只用 `data/fixtures/` 离线样本。
T65 审查后已核准的62个新赛事身份采用唯一中文项目名，仅开放历史回填范围（`backfill=true`、`daily=false`）；每日采集由 T68 逐赛事开启。
日期导入和候选别名生成共用原每日范围。目录中五组冲突年份保留全部原值与指针、单独隔离，禁止进入回填计划；其他年份正常解析。
目录列出的赛季不代表账号可读。本次只重放已归档原件，未触发回填；独立测试目录的成功指针不代表正式 `latest.json` 已更新。

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
zucai --help
zucai db init                         # 建表，已有比赛和快照会保留
zucai fetch jc --date 2026-11-01      # 抓取该竞彩编号日在售赛程及各玩法报价
zucai fetch results --days 30         # 回填最近30个北京时间自然日的已开奖比分
zucai fetch results --from 2026-10-01 --to 2026-10-31
zucai fetch results --source c500 --from 2026-11-02 --to 2026-11-02  # 仅根页近期备用
zucai fetch sfc --issue 26156 --matches-out inputs/26156.csv
zucai fetch fd --div E0 --season 2526 --season 2627 --assume-known-after 3h
zucai fetch fd --country JPN --from-season 2021 --to-season 2026 --assume-known-after 3h
python -m zucai.pregame_watch --archive cloud-data --hours 8  # 只读，打印未来 8 小时内首个要守的开球时间，没比赛则无输出
zucai stats pregame-lineups --archive cloud-data  # 仅限主干 Actions，定时和手动共用，只存赛前官方首发附件
zucai stats pregame-coverage --archive cloud-data --from 2026-12-12 --to 2026-12-18  # 离线按北京销售日和赛事清点首发，逐场列出漏采原因
zucai stats migrate --db data/zucai.db  # 创建技术数据附属表与独立 fd 统计关联索引
zucai stats restore-rows --db data/zucai.db --archive ../cloud-data --release stats-raw-202611  # 从清单恢复该月行表；省略 --release 恢复全部
python -m zucai.predict.experiments.command --db data/zucai.db --out work/t33-run --source-commit <数据分支SHA>  # T33：恢复行表后离线实验，只读库，不接入每日预测
zucai stats ingest-fd --db data/zucai.db --div E0 --season 2425 --raw-file work/E0.csv
zucai stats replay-fd --db work/isolated/feeds.db --plan work/fd-replay.json  # 仅重放已保存原件，不采集
zucai stats ingest-injuries --db data/zucai.db --league 39 --season 2024 --raw-file work/injuries.json  # 离线历史季页，须有 sidecar
python -m zucai.predict.experiments.injury_command --db data/zucai.db --out work/t38-run --source-commit <数据分支SHA>  # 只读实验；全量归档走 Release
python -m zucai.history_supplement --plan data/history/international-results-t51-plan.json --source work/history/results.csv --archive work/history/archive --registry data/api_football/nations.json --output work/history/supplement  # T51：固定19场离线校验，只另存3场历史参考；不接入训练
python -m zucai.jc_candidate_review inspect --db work/review/feeds.db --out work/jc-inspection.json  # T58：只读恢复副本的完整身份与待核证据
python -m zucai.jc_candidate_review plan --db work/review/feeds.db --decisions work/jc-decisions.json --out work/jc-review-v2.json  # T96：按已核对的逐条决定生成计划
python -m zucai.jc_candidate_review apply --db work/review/feeds.db --plan work/jc-review-plan.json --audit work/jc-review-evidence  # 显式核验计划；只处置副本队列，不合并球队
# T59：先进入归档外的新工作目录；本地等价验收只指向副本，不发布
python -m zucai.cloud_candidate_review --archive /path/to/archive-copy --plan /path/to/FOOTBALL/data/jc_candidate_reviews/2026-11-13-first-five.json --run-id offline-review-1
# T68：先恢复独立副本；以下均为离线入口，不开每日采集、不上传
python -m zucai.identity_splits --database work/copy/feeds.db --as-of 2026-12-11T21:26:00Z --archive ../cloud-data --out work/t186-review  # 只读，出跨赛事清单、逐场演练及核对线索
python -m zucai.identity_people_check --before work/copy/feeds.db --after work/applied/feeds.db --plan work/t186-review/proposals.json --before-aliases data/team_aliases/api_football.json --after-aliases work/applied/aliases.json  # 两份已还原人员分片的副本，只读核对 T155
python -m zucai.sources.apif_scoped_reconcile --db work/copy/feeds.db --codes 307,1 --run-id t68-offline --out work/scoped-merges.json
python -m zucai.sources.apif_premerge_check --archive work/archive --leagues 66,90 > work/apif-premerge.json  # T119：仅从存档原件列出合并前的待核线索
python -m zucai.identity_canonical plan --archive work/archive --out work/creation-proposals.json  # proposed；逐条审查和所有者批准
python -m zucai.identity_canonical apply --archive work/archive --db work/copy/feeds.db --decisions work/approved-creations.json --out work/created.json
zucai stats link --db data/zucai.db --league 2 --season 2024 --raw-file work/fixtures.json
zucai stats ingest-apif --db data/zucai.db --endpoint statistics --raw-file work/statistics.json --fixture-file work/fixtures.json
# 以下 API 采集命令由审查者在 Actions 执行，正式凭据只取 Secrets；开发测试用离线 fixtures
# Actions 配置 FOOTBALL_DATA_ORG_TOKEN
zucai fetch fdorg --competition PL,PD,SA --days 7  # 自动拆成不超过10天的连续窗口
zucai fetch fdorg --competition PL --season 2025 --season 2026 --assume-known-after 3h
# Actions 配置 API_FOOTBALL_KEY
zucai fetch apif --league 98 --season 2024 --assume-known-after 3h --reserve 10
zucai fetch apif --date 2026-11-01  # UTC 日期；日常采集固定最近三天
zucai train --league 英超 --source jc,fd,fdorg --since 2026-09-01 --output models/epl-mixed.pkl
zucai train --model dixon-coles       # 训练并按周回测
zucai tune --league 英超 --source jc,fd --db work/t15/static.db --grid 90,180,270,365,540,730
zucai train --league 英超 --source jc,fd --db work/t15/static.db --seasons 2425,2526 --fold weekly
zucai train --league 英超 --source jc,fd --predictions-out work/backtest.jsonl  # 逐场另存JSONL
zucai train --league 韩职 --source apif,jc --db work/feeds.db --output work/kleague.pkl  # T60：已恢复历史归档；澳超同用 apif,jc
zucai train --league 欧战 --db data/zucai.db --output work/cups.pkl  # 已恢复快照上的联合模型
zucai train --strict-availability    # 排除 assumed 训练，并列报告默认和严格回测
zucai train --league 英超 --source jc,fd --replay-known-after 3h  # 开发阶段历史回放
zucai features build --out data/features.parquet  # 提取球队特征，市场对比列单独隔离
python -m zucai.cloud_feeds apis --archive ../cloud-data --days 3 --run-id manual  # 在全新隔离目录运行
python -m zucai.cloud_predict run --archive ../cloud-data --params data/model/params.json --run-id manual-1 --production-state ../work-predict/production-state
python -m zucai.forecast_publication --archive ../cloud-data  # 仅成功推送并 fetch 数据分支后确认发布时间
# T88 工作流确认正式预测发布后，在独立检出计算本班实验
python -m zucai.cloud_predict experiments --archive ../cloud-experiments --run-id manual-1 --production-state ../work-predict/production-state
# 以下为实验超时时的替代步骤，按实际原因记录本班缺项
python -m zucai.cloud_predict experiment-unavailable --archive ../cloud-data --run-id manual-1 --production-state ../work-predict/production-state --reason experiment_timeout
python -m zucai.cloud_feeds backfill --archive ../cloud-data --run-id history-1  # 全新隔离目录，一次性回填
python -m zucai.cloud_stats backfill --archive ../cloud-data --run-id stats-1 --endpoints index,fd,statistics --leagues 39 --seasons 2025 --max-requests 7000 --resume  # 仅审查者在 Actions
python -m zucai.cloud_stats daily --archive ../cloud-data --run-id stats-daily-1 --max-requests 300 --phase recent  # Actions 预测前只采近期
python -m zucai.cloud_feeds backfill --archive ../cloud-data --run-id cups-cl-1 --source fdorg --leagues CL --from 2023 --to 2026
python -m zucai.cloud_feeds backfill --archive ../cloud-data --run-id cups-el-ecl-1 --source apif --leagues 3,848 --from 2025 --to 2026
python -m zucai.cloud_feeds probe --probe-kind stats --archive ../cloud-data --run-id stats-1 --source apif --leagues 3,848 --seasons 2024 --per-scope 2  # 仅审查者在 Actions 探测技术数据，不入库
python -m zucai.cloud_feeds backfill --relink-fdorg --archive ../cloud-data --run-id fd-links-1  # 仅审查者在 Actions 手动补链，不联网
# T271 仅在所有者另批准后手动派 operation=stored-pages，leagues 先填 2；队名大单装好以后再填 61,78,88,94,135。只读旧页，退代码不会删比赛。
python -m zucai.cloud_feeds backfill --relink-jc --archive ../cloud-data --run-id jc-links-1  # 仅审查者在 Actions 手动补 API 先到、竞彩后到的链接，不联网
python -m zucai.cloud_feeds reconcile --archive ../cloud-data --run-id identity-merge-1  # 审查者在 Actions 校正已核验的 APIF/FDORG 与显式批准的竞彩身份，不请求体育接口
python -m zucai.cloud_feeds scoped-reconcile --archive ../cloud-data --run-id scoped-merge-1 --leagues 307,1  # 仅审查者在 Actions：按已核验 import 路线代码做范围身份合并；Actions 手动触发时 operation=reconcile 且 leagues 非空即此路径，为空走旧全量合并
python -m zucai.cloud_feeds canonical-apply --archive ../cloud-data --run-id canonical-1  # 仅审查者在 Actions：读取 data/identity_reviews/t68-canonical-approvals.json 的已批准决定，执行后通过试恢复才导出及发布；Actions 手动触发时 operation=reconcile 且 options={"canonical_approvals":true} 即此路径；决定清单为空时不做任何修改
python -m zucai.cloud_feeds identity-evidence --archive ../cloud-data --run-id evidence-1 --leagues 307,98  # 仅审查者在 Actions：离线生成开启证据（当季/近 30 天重放、风险清单、导出后再恢复）并同次运行开启检查，不联网；Actions 手动触发时 operation=reconcile 且 options={"identity_evidence":true} 即此路径；请求的每个赛事都进入开启检查，证据未能生成的部分列为缺项并写明原因；大体积中间产物留在临时目录，数据分支只新增检查结论 register.json、各赛事 index.json 与不超过 64 KB 的小文档（单赛事单次 ≤ 1 MB，超出即报错）；可用 `--cutoff` 指定检查截止时刻
python -m zucai.cloud_feeds market-sample --archive ../cloud-data --match jc:123456 [--out reports/market-sample.md]  # 只读：输出一场比赛的市场参考完整出处页（每家运营商每条快照、来源报价时间、首次采集/预测采用标记、球队模型与市场概率并排、必发各字段状态）；默认打印到标准输出，--out 写入文件（不超过 200 KB）
zucai aliases proposals --provider apif --leagues 3,848,292,119,188,244,169 --archive ../cloud-data --out docs/aliases/2026-11-03-apif-proposed.md
zucai aliases proposals --scope cups-history --archive ../cloud-data --out docs/aliases/2026-11-04-apif-cups-history.md  # 第二批历史清单，只读、不覆盖
# 跨赛事同编号按 T209、T237 核对，旧的 aliases propagate 继续停用
zucai aliases evaluate --provider apif --leagues 3,848 --archive ../cloud-data --out work/identity-evaluation.json
python -m zucai.scoreboard run --archive ../cloud-data  # 只读已有预测和赛果，更新记分板与虚拟账户
python -m zucai.scoreboard weekly --archive ../cloud-data --period-end YYYY-MM-DD  # 周五日期。补出已记分的成绩单，--reissue 另存新版
python -m zucai.daily_digest --archive ../cloud-data --out ../cloud-data/daily  # 只读冻结数字，生成每日摘要
python -m zucai.digest_notify --date YYYY-MM-DD --version VERSION --history-root cloud-data/daily  # 仅在 Actions 补发指定的冻结日报
python -m zucai.schedule_gate --archive ../cloud-data  # 只读期次，判断是否需要15:40提前班
python -m zucai.sfc_reports --archive ../cloud-data --confirm-publication  # 用已发布的远程提交确认SFC存好时间
python -m zucai.sfc_reports --archive ../cloud-data  # 只读当日冻件，任九复式默认上限864注，可指定 --pick-nine-max-lines
pytest -q
```

数据库默认位于 `data/zucai.db`。可以设置 `ZUCAI_DB`，也可用
`zucai db init --path /path/to/football.db` 明确指定文件。
参数文件依次查找 `ZUCAI_PARAMS`、当前目录的 `data/model/params.json`、源码相对路径（兼容可编辑安装）；
例如 `ZUCAI_PARAMS=/path/to/params.json zucai train --league 英超 --source jc,fd`。
`--params-file` 显式指定时优先使用该文件。未找到文件而回落90天时会输出包含尝试路径的 WARNING；
训练及预测的参数来源记录包含 `params_path`，便于核对实际使用的配置。
同一场比赛可以保存不同采集时间的赔率和不同模型版本的预测。

500.com 赛果源定位为**近期备用**，每批只 GET 一次 `https://trade.500.com/jczq/`，不带查询串。
2026-11-02 实读 robots.txt：禁止 `/jczq/?` 和 `/zc6/index.php?expect=*`，未禁止竞彩根路径；
14场 `/sfc/?expect=` 未被禁止。`--from/--to` 仍按北京时间开球自然日筛选，范围内每一天必须出现在
根页比赛行中，否则整批报错并提示使用 jc；不再查询前一编号日的历史页面。根页覆盖随时间变化，
示例日期也可能已移出。覆盖仅代表当前页可见场次，不保证该自然日全部比赛仍在页内。
只有精确的已结算比分选项可入库，“其他”、未结算、半场比分保持未知；有场次但无精确赛果时明确记录零场。
本次实抓根页有14场、没有精确已结算赛果，详情见 [T12验收](reports/2026-11-02-t12-acceptance/README.md)。
云端自动归档当前仅调用 jc 官方赛果，无 c500 自动备用查询。

### 球队＋市场融合实验（T72）

球队模型和 T71 的竞彩市场参考在同一赛前截点冻结。融合用协议规定的单一权重做对数线性合并，
在日报第三栏显示独立结果、缺失原因与首选方向变化。有效权重与启用时点须来自已审查的回溯协议和报告。
融合只用已经冻结的两组概率，独立计分，虚拟账户、纸面串关、胜负彩选择和球队模型沿用原流程。
旧 `--market-weight` 手动工具沿用原行为，第三栏只承认 T72 模型。

初始市场权重 1.00 已获所有者批准。有融合结果的场次，两栏概率相同，日报和记分板会注明这一点。
记分板仍比较它与球队模型的表现。[所有者决定](https://github.com/qw5563680/FOOTBALL/pull/259#issuecomment-7194960017)

[事前协议](docs/experiments/T72-team-market-blend-protocol.md) 经 Claude Code 独立审查后，在固定归档副本上离线执行：

```bash
python -m zucai.market_blend_backtest --archive <归档副本> --out <新报告目录> --review-url <协议审查链接>
```

前瞻共同样本每满 200 场可离线生成复估提案。第二次起加 `--previous <上次提案>`，由审查和批准流程决定生效。

```bash
python -m zucai.market_blend_reestimate --archive <计分归档副本> --out <新提案.json> --as-of <复估UTC时刻> --effective-from <未来生效UTC时刻>
```

### 云端采集

#### T61 赛事目录与核准下载

范围依据为 [90项总表](docs/research/2026-11-14-jc-sfc-competition-master-table.md)。
`data/league_map.json` 保留全部90行及来源名称，不合并同名歧义：当前21行沿用既有核准映射，69行待目录与人工核实。
其中 A 为总表赛事，B 为相关杯赛参赛国家的各级联赛及国内杯赛，C 为国家队正式赛及友谊赛。
新增映射须在 PR 提供目录ID、名称、国家、赛季证据并由审查者核准为 `verified`；不自动按相似名称放行。
`download_policy.scope` 可从 `related` 改为 `all`，但仍只能下载已核准映射。

- [接口积分榜探路](docs/DATA_SOURCES.md#接口积分榜)由审查者在主干手动选 `operation=probe`、`options={"probe_kind":"standings","max_requests":200}`，赛事和年份留空。再次触发只取未存上、校验不符或临时出错的季，逐季结果见数据分支 `state/audit/standings_probe.json`。
- [问一次接口有没有让球盘](docs/DATA_SOURCES.md#接口让球盘)由审查者在主干手动选 `operation=probe`、`options={"probe_kind":"odds"}`，赛事和年份留空。最多问 15 次，答案在运行摘要和本次附件里，不进数据分支。
- Actions `operation=probe options={"probe_kind":"catalogue"}`：hosted runner 各请求一次 APIF `/leagues` 与 FDORG `/competitions`，不请求 `/status`、不导入比赛；FD使用核实DIV静态清单。
- `operation=probe options={"probe_kind":"jc-catalogue"}`：自托管运行器枚举过去12完整北京时间月的逐日分页，汇总真实 `leagueId` /名称/场数；与90行来源名称精确对照，缺失或歧义交所有者决定。只列赛事，不导入赛果，不请求比分头信息。
- `operation=probe options={"probe_kind":"jc-supplement","max_requests":5}`：同一自托管运行器与所有者本机代理，取回并归档「普查结束次日」到「触发时北京日期前一天」每天的官方按日页面到 `state/catalogue/supplement/jc/`；只归档原始页面与元数据，不导入比赛、不改开启检查规则。仅跳过分页完整且全部结算的日子；分页不全或未结算的日子不发布新页面，下次重取；旧页在新一天全部结算后移入 `supplement/superseded/<运行编号>/` 留底；到请求上限即停并在摘要写明还差哪几天及原因。
- `operation=backfill source=apif options={"catalogue":true}`：读取 `state/catalogue/latest.json` 与核准映射；可填 `leagues`、`from_season`、`to_season` 收窄范围。每批有效上限为输入 `max_requests` 与映射配置上限的较小值（配置默认500），APIF每日另保留500请求，沿既有6.1秒间隔和账号真实配额。
- 同一入口支持 `source=fdorg|fd`。默认续跑只跳过成功导入且原件SHA仍可验证的范围；失败/拒绝范围保留。`resume=false` 或 CLI `--no-resume` 重新核对已经成功的范围，重复导入不新增同一比赛。仍在进行的赛季需这样刷新全季；普通每日增量独立持续运行。

目录的赛季清单不是账号权限承诺，首次历史下载实际验证是否可读；失败不当作零场。
FDORG总目录只给当前赛季，额外历史年仅采用已有成功 `season_probes`，不从可用赛季数量倒推年份。
FD静态DIV没有完整历史年份，`catalogue_seasons` 须通过带证据的配置PR补全；缺年份列为待核。
已有传统FD回填不变。每天按核准配置的 `daily` 标志读取新赛事；未匹配球队保留来源ID和既有 unmatched 审计/候选流程，不自动合并。

所有目录、原件、游标在 `state/catalogue/`，随 feeds manifest 校验与恢复；完整失败原因保留。
本改动没有运行真实目录/回填；[验收说明](reports/t61-all-leagues-catalogue-and-download/README.md)列出离线证据及审查者后续步骤。
连续三次正常线上成功及新赛果入库尚待审查者验收；T61不改变模型、概率、冻结报告或账本。

快速开始：由审查者在 Actions 手动运行 `operation=probe source=apif leagues=3,848 seasons=2021-2026`，查看权限审计表。

[数据分支 `data/football-feeds`](https://github.com/qw5563680/FOOTBALL/tree/data/football-feeds)
保存四来源 jc / fd / fdorg / apif 的可恢复归档。`matches/YYYY-MM.csv` 按 **UTC 开球月份**分组，
同时展示北京时间；`state/odds/` 按报价采集月保留完整快照，`state/closing_odds.jsonl` 独立保存无时间戳收盘价。
`feed_manifest.json` v2 记录表字段、全局行数、各来源行数与规范化行 SHA256，以及每个归档文件的 SHA256；
仍能读取原有 v1。恢复后可按联赛使用 `zucai train --source jc,fd,fdorg,apif --league 英超`，
样本数量、可知时间和跨来源身份校验仍按训练命令原规则执行。

工作流 **Football cloud feeds** 每日 UTC **02:40 / 09:40**（北京时间 **10:40 / 17:40**）照常运行。
T39 另加 UTC **07:40**（北京 **15:40**）：只读已归档胜负彩期次，当日或次日有停售期次才运行
竞彩同步 → 预测 → 记分板 → 日报；没有期次则结束，缺失或无法判断则保守运行。提前班不运行 apis，不增加 fdorg/apif 请求。

每班随冻结预测保存今明两个竞彩销售日与各个在售 14 场期次的覆盖清单。正式模型缺席时，
「基准（无球队信息）」只显示截点前已知 90 分钟赛果的主胜／平／客胜比例，同联赛无可用赛果时用全库比例。
日报顶部与运行摘要列正式、基准和未生成场数，逐场明细写出缺口与待办。已开球且没有可核实赛前概率、
开球时间不明或历史赛果不足时，明确列为未生成。基准独立计分，不进入任九、复式、模拟账户、纸面串关或转正规程。
未配置模型的赛事，按本次归档分别写明缺少接口历史、球队绑定尚未核实，或身份与历史已具备但尚未配置模型池。
两期归档回放和复现命令见 [T94 验收记录](reports/t94-coverage/README.md)。

GitHub 的 cron 可能排队迟到，设定 10:40 不代表当天一定在 10:40 启动；T43 任务单记录过早班迟到约15小时。
独立的 **Football daily watchdog** 在北京时间 **11:05 / 11:35、16:05 / 16:35、18:05 / 18:35**
检查三档日报工作流。缺档时请求补跑，每次检查的结论都在该次 Actions 摘要。也可以在该工作流选择
**Run workflow**，立即检查当前档次。

Windows 采集机可安装本地计划任务，在同一组六个时间点叫醒 `Football daily watchdog`，由已有保险检查判断是否补跑。
日报顶部会写清本档的检查时间和触发来源。安装、换令牌和卸载步骤见[采集机闹钟](docs/RUNNER.md#采集机闹钟t101)。

需要补跑时，在 Actions 选择 **`operation=daily`**，一次完成采集、竞彩同步、联网事实采集、预测、记分板和日报，
不用再分三次等待。默认 **`gate=false`**，不检查期次；勾选 **`gate=true`** 则先只读已有胜负彩期次，
明确今明没有停售期次就跳过整条链，摘要写「跳过提前班次」。有期次或无法判断时继续运行。
例如 dispatch 输入 `{"operation":"daily"}` 或 `{"operation":"daily","gate":true}`。
daily 使用定时采集的默认范围（days=3、slot=auto），不使用针对其他单独操作的覆盖选项；
gate 对其他操作不生效。原来的三条 cron 均保留，不保证准点，也不在仓库引入外部调度器。

| job | 运行器 | 时间 / 范围 |
| --- | --- | --- |
| `schedule-gate` | `ubuntu-latest` | 15:40 班或手动 daily 勾选 gate 时读取 `state/sfc/` 判定；不请求体育数据 |
| `apis` | `ubuntu-latest`，不依赖运行器变量 | fdorg 九个国内联赛及欧冠共用前后各 `days` 个 UTC 日窗口，默认 3，共 7 天一次请求；apif 固定今天、昨天、前天，过滤配置含欧罗巴、欧协联，通常各一次请求；fd 距上次完整成功采集满 7 个 UTC 自然日时拉已核验联赛当季，无成功记录则本班补采，假设延时仍为 3h |
| `sporttery` | 仓库变量 `FOOTBALL_FEEDS_RUNNER` 指定的标签 | 官方在售赛程与赛果 `sync` 后，分别单次请求 `/sfc/` 与 `/jczq/` 根页，归档并关联当期14场；未配置时整个 job 显示 skipped |
| `web-facts` | `ubuntu-latest`，14 分钟上限 | 在 `main` 的日常链中，竞彩同步结束后从已核实的在售快照采集赛前事实。手动 `operation=web-research` 配合 `mode: facts` 进入此作业 |
| `predict` | `ubuntu-latest`，总上限 130 分钟 | 每次定时采集后（含迟到班次）或手动 `operation=predict`；先发布正式预测及 14 场诊断，确认后才运行实验，实验计算预算 30 分钟 |
| `web-research` | `ubuntu-latest`，14 分钟上限 | T70 联网研究线。每日默认关闭，启用时使用本班已确认发布的预测。另支持不带 `mode` 的 `operation=web-research` 单场试跑 |
| `scoreboard` | `ubuntu-latest`，30 分钟上限 | 早晚班均更新赛后评分和虚拟账户，等待预测及 T70 作业结束。预测失败时仍可结算旧批次，另支持手动 `operation=scoreboard` |
| `digest` | `ubuntu-latest`，15 分钟上限 | 等待 `scoreboard`，把冻结数字写成每日摘要并推送到当月 Issue；另支持手动 `operation=digest` |
| `stats-backfill` | `ubuntu-latest`，300 分钟上限 | 只在手动 `operation=stats-backfill` 时运行；独立恢复数据库、按范围续跑技术数据，与其他 job 共用写锁 |
| `candidate-review` | `ubuntu-latest`，15 分钟上限 | 审查者手动选择已提交的核验计划；只恢复归档、处置待核队列和发布审计，不采集、训练、记账或发日报 |

`main` 定时和手动 `daily` 的作业依赖顺序为 `apis → sporttery → web-facts → predict → web-research → scoreboard → digest`。
北京时间 15:40 定时档和手动 `daily` 加 `gate=true` 先运行独立的只读时间门。明确无期次时到此结束，绕过数据写锁。
获准后，时间门自动派发一条 `gate=false` 的每日链，运行链接见时间门的摘要。定时提前档从 `sporttery` 开始，手动提前档从 `apis` 开始。
所有写入作业由同一个每日运行从采集到日报持有 `write-football-feed-data` 锁。原有手动触发方式照常使用。
`apis` 失败则跳过预测，预测失败时仍可结算旧批次并发日报。竞彩作业的真实状态传给预测与日报。
`predict` 共 130 分钟，正式步骤上限 110 分钟，实验只用发布确认后到第 128 分钟的剩余时间。
Actions 摘要分别记录正式与实验阶段耗时，以及实验启动的 UTC 时间。实验超时、报错或发布失败时，
已经发布的正式预测可继续结算，日报沿用「未生成」及原因的展示。
手动 `daily` 的期次检查、常规采集、竞彩同步、预测、记分和日报作业在 Actions 摘要首行记录「手动整条链（gate=true/false）」。feed 清单保留原字符串 `run`，
另记 `event_name` / `operation`；forecast 清单每条 `runs` 也记录这两个字段。定时为 `schedule` / null，
补跑为 `workflow_dispatch` / `daily`，旧清单仍可恢复。同一天补跑时日报的更新次数沿用原有计数。
普通操作写回前先 fetch 再 rebase；发布最多尝试 3 轮，fetch / push 遇远端 5xx 或临时网络错误均间隔 30 秒重试。
权限错误和 rebase 冲突立即失败，不强推、不重新采集；远端有新提交仍先 rebase。摘要记录失败阶段、次数和错误。
竞彩在首次联网前另保存本次提交的增量 Git 恢复包，上传 `sporttery-recovery-<run>-<attempt>` artifact（90天）。T217 另将恢复包整包长期保存。
原始响应仍在 `sporttery-source-<run>-<attempt>`。先核对两步附件上传。两步和数据发布都成功时，采集机当班删掉工作文件夹。
附件都传好但发布未成功时，本地副本留 7 天。任一步上传未成功时，整个文件夹一直留到人工处理。
本地恢复包在 `work-sporttery-<run>-<attempt>/publication-recovery/`，不含 Git 配置或凭据。详见[采集机磁盘](docs/RUNNER.md#磁盘)。

恢复由审查者核对后进行：先对附件执行 `sha256sum -c SHA256SUMS`，在独立的数据分支检出中
`git bundle verify /path/to/unpublished.bundle`，再 `git fetch /path/to/unpublished.bundle HEAD`。
按 `recovery.txt` 的 base/head 核对提交：远端仍为 base 时可 `git merge --ff-only FETCH_HEAD`；
远端已经前进时只重放该范围的未发布提交，冲突必须人工核查，不能整目录覆盖或强推。
恢复后运行 `cloud_feeds verify` 校验哈希、行数和冻结记录，再按原发布流程交审查者处理；
已应用过的提交不重复重放，不重新采集、训练或记账。恢复包不改旧预测，也不冒称当时已发布。

发布失败不阻止沿用已发布快照生成预测，但日报明确写“竞彩数据发布失败”，并展示各预测批次所用的
数据提交、归档 run/时间及竞彩接口检查/赛果成功时间；归档时间不代表竞彩或赔率更新时间，未知仍写未知。
工作流通过 `SPORTTERY_PUBLISH_STATUS` 传递发布步骤结果；本地离线重放可显式传
`cloud_predict run --sporttery-publish-status failure --feed-commit <原数据提交>` 或
`daily_digest --jc-publish-status failure`（其余参数照原命令）。旧冻结不补写新字段。
fd 主联赛赛季按七月换季推导（如 2627），
已配置 country 合并文件只导入当前自然年；`leagues.json` 可用 `current_season` 明确覆盖。
未核验联赛不采集。API 解析、去重规则不变；分页必须完整，额外分页同样消耗配额。

在仓库 **Settings → Secrets and variables → Actions → Secrets** 配置
`FOOTBALL_DATA_ORG_TOKEN`、`API_FOOTBALL_KEY`。工作流只从这两个 Secrets 注入 API 凭据，
不使用仓库 Variables 或命令行参数传 key。API-Football 配额保存到 `state/api_football_quota.json`，
每次恢复并继续扣减；每日上限跟随 `x-ratelimit-requests-limit`，也可由 `/status` 提供，
两者尚未提供时回退 100，摘要明确标注「回退」。默认保留 10 次，每次请求间隔仍为 6.1 秒；
本地日上限默认等于套餐上限，可用仓库 Actions Variable `ZUCAI_APIF_DAILY_CAP` 下调（空值表示默认）。
该值取与套餐上限的较小值，不能扩大服务器额度；损坏配额文件拒绝重新假定完整预算。
T128 增加当日额度恢复检查。每日采集因已用次数达到记录的服务端上限而受阻时，每个 UTC 日可查询一次套餐状态。
该次尝试计入本地已用次数。收到有效额度、通过原有保留量和本地上限检查后，当班继续采集。
套餐到期前不足 7 天、已到期、当班额度下降或采集被挡时，日报顶部显示对应提醒。
T138 在每日响应头报出更低的上限、且本地已用次数已达到该上限时立即用 `/status` 复核。
有效回执的上限必须高于本地已用次数，采集方才按原配额规则继续。上限确认过低或复核失败时，接口采集暂停，
后续每班开头最多再复核一次，整个 UTC 日合计最多 8 次。普通额度耗尽继续沿用 T128 检查。
该 UTC 日的日报顶部保留一行额度暂停、复核失败或恢复情况，复核时刻显示北京时间。
正式 key 只供 Actions 使用，任何开发环境均不得拿正式 key 联网。
各源拒绝、疑似重复、未对齐 CSV 保存为 `state/audit/<source>_*.csv`，保留已有历史。
竞彩旧 `state/rejected_results.csv` / `state/unmatched_teams.csv` 继续兼容。
API 单源、单窗口或单日期失败时继续其他采集并标记 `partial`；摘要列入库、链接、拒绝、请求数（fd 列为成功下载文件数）、
剩余配额、`plan`、`limit_day` 和失败原因。`errors.plan` / `errors.access` 在通过安全归档检查后保留原文，仍标记 partial；其他上游错误不直接输出正文。单行拒绝/疑似重复也标记 partial。
数据库、归档校验和写回冲突仍使对应 job 失败。安全检查通过的原始响应和审计状态作为 Actions artifact 保留 90 天，
可见性继承仓库权限。T217 在补采后把原件和采集元数据另存长期附件库，工作流不会将原始响应提交到 main。

审查者仍可通过手动 `operation=stats-backfill` 回填技术数据。
默认 `endpoints=index,fd,statistics,events,lineups,players,injuries`，`max_requests=7000`、`resume=true`；
`leagues` 可选 API 联赛 ID 或 fd 九主联赛代码，`seasons` 使用 2022 起供应商起始年（如 `2025`、`2022-2025`）。
日职改制后按供应商结束年记季；默认范围包含已开始的 2027 季，显式 `seasons=2026` 不扩展。
`resume=true` 在每个端点内先续跑已记录的未完成单元；`resume=false` 按所选范围重新枚举。
两者都保留成功回执、空响应补抓间隔与 unsupported 记录，不提供清空历史或强制重复请求。
索引覆盖七个桥接联赛和四个只建索引的赛事，每个联赛每季一页 fixtures。fd 仅九个主联赛季文件，免费且不使用 API key。
手动回填沿用按端点采集的顺序 `statistics → events → lineups → players`，之后再处理伤停。

[T197-2](docs/tasks/T197-2-domestic-leagues-backfill.md) 第一步登记两批 241 个国内赛事（99 个联赛、142 个杯赛）。
它们只供完整版模型学习历史，正式模型读不到，也不出考题。类别待批，暂不问技术数据，未回填前也不刷新。登记不会自动下载或导入比赛。
[离线生成登记和覆盖表](data/api_football/README.md)后，须按任务单另行探测、核对并批准球队编号，才能手动回填 2023 年起的整季比分。
补过的季按[每周刷新规则](docs/SEASON_REFRESH.md)排在原有赛事后面。
T279 用同样的办法另登记 42 个国际赛事（国家队 20 个、俱乐部 22 个）。

T139 的逐场请求覆盖 [登记表](data/league_map.json) 中允许采集技术数据的已导入赛事。
T256 把英冠、法乙、巴甲加入原有 19 个赛事的逐场范围。对上已有比赛后，按接口编号取首发、球员、事件和技术统计。
这三个联赛从 2023 季起补，伤停按各季目录标记取。比赛和比分保留原来源。
[赛季覆盖表](data/api_football/README.md) 用已归档目录生成。新增范围按赛季跳过目录明确不提供的端点，既有实测拒采规则优先。
原 xG 缺失补采继续使用既有赛事范围和 2024 季起的窗口。
伤停沿用原 11 个赛事，并纳入覆盖表明确提供的登记赛事。伤停仍按供应商赛季页请求，用北京时间日游标避免重复。

预测前的 `daily --phase recent` 每班最多请求 300 次。逐场请求先处理开球前 60–30 分钟的在售首发，
再按开球时间从近到远为最近三日窗口内已完场的比赛采集四个端点。较早的完场比赛留给独立的
`Football technical data tail` 工作流。所有者账号启动的定时班或手动整条链跑完后，由 `workflow_run` 接上补采。
时间门或看门狗用运行自带 `GITHUB_TOKEN` 启动的整条链，在日报及模型打包步骤结束后手动启动补采。
两个入口使用相同的放行检查，同一来源运行的同一次尝试最多放行一次。日报没跑、链被取消或检查未通过时不采集。
技术表结构、保存点及其数据格式不变。
补采复用 `write-football-feed-data` 排队组和历史回填的归档方式，按开球从近到远逐场续采。

补采每批从准备发出第一次请求时计时，满 15 分钟或 600 次请求，先到为准。单场或批量响应处理完、人员端点完整处理后保存。
每批开始前先检查其他写入有无排队，再按当时的附件库余量选库。批内每 50 次请求再查一次，有排队就存好已采的内容后停止。
校验并保存本批 Release 原件和变动的行包后，
发布数据分支的游标、覆盖统计、请求计数和额度。
距下一定时班 20 分钟、已跑满 240 分钟、当天剩余不到 1,000 次或遇到原有限流和配额限制时，发布已完整收集的最后一批后停止。
若运行突然被停，下一次从数据分支上最后一个已发布批次继续。任务上限为 270 分钟。
技术审计和进度随保存点写入分片，恢复时按清单合并读取。审计命令仍使用原有逻辑路径。
同一赛事、同一赛季、同一端点连续 10 场收到空响应后记为「实测为空」，中间有非空数据则重新计数。
日报顶部的补采进度按有效队列及已入库资料列出四项场数。本赛季可请求项完成后显示更早历史，有记录时列出昨日请求量及上次提前结束原因。

T164 的[正式探测](https://github.com/qw5563680/FOOTBALL/actions/runs/47639144775)三次各问 20 场，每次扣 1 次额度。
每日班和补采班使用[已核实配置](data/api_football/fixture_batch_backfill.json)，完赛比赛每请求最多放 20 场，
优先补当季联赛、欧战和杯赛、国家队，再按同样顺序补历年赛季。批量换人描述按各队在事件中的出现顺序编号，原件照存。
日报按比赛计剩余场数，单列接口不给的项目，并在有昨日完成场数时显示预计天数。赛前首发仍在原时间窗单问。

T167 的补采中，同一比赛与端点累计三次收到原件但核对出错后进入「出错待核」，每七天再问一次。
待核项单列，不挡人员资料或更早历史，也不计入日报的普通待补场数和估算。FD 的比赛信息刷新会跳过已归档的
API-Football 技术批量页，运行摘要列出跳过页数。

首发或球员统计中缺少正整数供应商编号时只跳过该球员，记下姓名、号码和首发或替补身份。其他阵容结构错误仍整页拒收。
已有索引时沿用核验索引。无索引的已完场 API-Football 比赛须能核实赛事、赛季及两侧编号，统计时段保留 `unknown`。
错过赛前窗口只记缺失。补采的结果由独立工作流记录，已经结束的每日链状态和日报保留。

技术请求间隔至少 1.0 秒，分钟响应头 remaining ≤ 20 等待下分钟，429 立即停止本批；
历史批次除 reserve=10 外再预留日常 300 次，日常预算上限 300，历史单 run 上限 7000。
**原有普通赛程与 status 的 6.1 秒间隔不变。** 手动回填的空响应首抓后最多再补两次，每次间隔至少 7 天。
每日模式的完场空响应可在后续班次按原游标补抓。unsupported 不重试，网络失败计配额且本轮不重试，HTTP 200 + errors 计失败。
覆盖率按联赛 / 供应商赛季 / 端点 / 阶段保存应取、已取、有效、空值、失败、未支持；
逐场分母是可核实的索引场次及接口已完场场次，按场次编号去重。index/fd 单位为页或文件。null 字段保留 null，不补 0。
index 页和 fd 文件成功解析后记 ok，拒绝行写审计并单列 `rejected_rows`，不算整页失败、不因拒绝行在 resume 时重复请求；真正响应错误、解析失败或 HTTP 错误仍记失败。
摘要只在异常节照录 `state/stats_coverage.json` 的冻结数字与观测 UTC。

技术原件与 sidecar 打包为 `stats-raw-<run_id>.zip`，四个行表（T38 增加伤停）按联赛×供应商赛季写压缩 JSONL；
行分片基名 `stats-rows-<league>-<season>` 加内容哈希后缀形成不可变文件名，避免同月多批覆盖。
二者发布到月度 Release `stats-raw-YYYYMM`，清单分别为 `SHA256SUMS-raw-<run_id>`、`SHA256SUMS-<run_id>`，
feed manifest 记录 tag、文件名、SHA256、大小及分片行数。先验证外部原件和行分片再提交本批数据库/游标；
失败不入库，但已发生请求仍扣配额；手动回填的采集步骤失败后仍发布仅含配额和错误记录的归档更新，
防止下一次 runner 丢失已扣额度。取消或未执行采集时不发布；启动即失败且归档未变时发布脚本不产生提交。
Actions artifact 同时保留 raw/state/stats_assets 90 天。T217 将尚未长期保存的原件另存到月度库。
`stats restore-rows --db ... --archive ... --release ...` 按清单下载、校验和恢复；省略 release 恢复全部月份。
规范化行不进 main；模型、特征、参数与冻结预测规则不变。

首次切换须由审查者和所有者协调：T31 主分支只能读技术归档 v1，T32 普通导出也不会丢弃尚未上传的
v1 行表。先暂停普通定时作业并处理已排队的旧代码运行，在 T32 分支完成首次 stats-backfill 的
Release 发布与 v2 迁移验收，合入 T32 后再恢复普通任务；也可先合入，再在普通任务恢复前立即迁移。
共享写锁只防同时写入，不能代替这一步版本切换。实现者不执行此生产切换。

工作流 dispatch 总计仍为 10 项输入。原 `from_season`、`to_season`、`probe_kind`、`per_scope` 合并到
一个 JSON 字符串 `options`（默认 `{}`）；T43 为新增 boolean `gate` 腾出位置，把 `slot` 也放入 options。
调用者原来的顶层 `slot` 要改写为 `options.slot`，auto / early / late 的含义与缺省 auto 不变；其余输入保持原义：

| 原 dispatch 输入 | 新 dispatch 输入 |
| --- | --- |
| `from_season=2023 to_season=2026` | `options={"from_season":"2023","to_season":"2026"}` |
| `probe_kind=stats per_scope=2` | `options={"probe_kind":"stats","per_scope":2}` |
| `probe_kind=leagues` | `options={"probe_kind":"leagues"}` |
| `slot=early` | `options={"slot":"early"}` |

probe 缺省仍为 seasons / 1；JSON 非对象、未知键或非法选项在 API 请求前失败。
手动 stats-backfill 只启动自己的 job，不连带普通采集、训练、评分或摘要。
fd 名称合并只读取正式别名文件中所有者批准的条目（原 PR #49 的 Den Haag 与 PR #56 的 10 组）；
逐项通过名称、比赛、技术行和索引检查后才合并，不按相似名字推断。第四批别名及合并后的覆盖率仍待 Claude 在 Actions 验收，离线合成样本不代表实测。

每次 API 采集后，仅对本次完整且可核验的响应离线执行 T09/T10 主客方向身份图，
以恢复后的 jc 记录为证据。fdorg 复用 `fdorg_verify` 图与证据生成函数，apif 调用 `apif_verify.infer_aliases`；
不把日期窗口当作完整赛季；同次运行的完整响应按联赛合并、按比赛 ID 去重后统一核验。
解析拒绝会留下覆盖缺口；若相关 jc 比赛的 ±180 分钟邻域没有完整覆盖，本次该联赛不产生新候选。
跨原件身份冲突或候选反向名称冲突须人工核验，不覆盖已有候选文件。新增 `auto_verified` 候选及原件 SHA256、
jc 比赛 ID、UTC 时间差追加到 `state/alias_candidates/fdorg.json` 和 `apif.json`。
候选不参与后续自动导入；审查方定期核对证据后另开 PR 合入 main 的正式别名文件。

T54 竞彩赛程及赛果建队前先查 `data/team_aliases/sporttery.json` 的赛事内明确批准别名。
未命中的新名称独立建队并登记到 `state/alias_candidates/jc.json`，随 feeds 哈希导出与恢复；
不会按前缀或相似程度合并。已产生的重复身份只由手动 `reconcile` 根据批准条目的具体比赛证据校正，
不会批量重命名历史球队或改写已冻结预测。离线验收见 [T54 记录](reports/t54-jc-short-name/README.md)。

T58 提供离线候选处置：先 `inspect` 核对固定库的完整身份和比赛证据，再明确填写计划
`version=1`、`reviewer`、`inventory_sha256`、`queue_sha256` 和 `decisions`。
每条决定含 `league`、`raw_name`、`team_id`、`checked_names`（精确原名及已核实名称）、
`conclusion`（`distinct` / `duplicate` / `unresolved`）与 `reason`。
`apply` 校验队列、身份清单、原始比赛方向和时间；任一变化须重新核验。
仅固定库内无重复的条目转为 `cleared`；确认或疑似重复继续 pending，按 T54 另做证据核准。
这不批准通用别名，也不证明球队模型已适用。导出/恢复沿用原 feeds 哈希机制；
生产处置须另按当时最新库制定计划，不能直接把本次旧副本推回正式数据。
首批核验及胜负彩修复见 [T58 验收](reports/t58-sfc-name-table-and-small-fixes/README.md)。

T59 增加正式处置入口，由审查者在 **Actions → Football cloud feeds → Run workflow**
选择含本通道及计划的已审查代码分支，设置 `operation=candidate-review`、
`options={"plan":"data/jc_candidate_reviews/2026-11-13-first-five.json"}`，其余输入保持默认。
计划必须已经提交，运行时文件字节必须等于所选提交。恢复最新归档后按计划版本重新核验。
本地验收用上方等价命令，在归档外的新工作目录执行；只修改所指向的副本。
任一哈希变化就停止，须对最新归档重新 `inspect`、核对证据、提交新计划，不照搬旧副本。

通过后仅发布队列、`feed_manifest.json` 和
`state/audit/jc_candidate_reviews/<run-id>/{plan,identity_inventory,review,operation}.json`；
其他归档文件保持原字节，旧截点的日报仍显示当时待核状态。
发布脚本使用 `PUBLISH_EXPECTED_BASE` 检查数据分支仍是核验基线；远端前进即失败，
不能用普通 rebase 或恢复包跳过重新核验。运行证据留在 `candidate-review-<run>-<attempt>` artifact（90 天），T217 另将它整包存入长期附件库。
先看发布步骤结果，不能把“处置准备完成”当作正式发布成功。
首批计划目标为四个国家队 `cleared`、湘南海洋继续 pending；开发验收与正式运行分记，
线上处置及下一份日报是否从 5 变为 1 仍须审查者触发后核对。

T96 的新版处置计划逐条记录候选、已核对的球队和比赛证据哈希。
`plan --decisions` 读取含 `reviewer` 和 `decisions` 的人工草稿，决定字段沿用上文；
执行时重做原证据检查，涉及的记录变化才需要复核。旧 `version=1` 计划仍以完整清单和队列双哈希核验。
日常采集后，有所有者批准且库中已生效的接口绑定或已完成的批准队名合并，可把待核条目标为 `resolved` 并留证。
日报列出全部待核及下一步，当班自动出队列一次。人工核对清除继续为 `cleared`。

T22 权限探测由 Claude 在 **Actions → Football cloud feeds → Run workflow** 选择 PR 分支执行：
`operation=probe source=apif leagues=3,848 seasons=2021-2026`。
九个既有联赛另跑 `leagues=98,292,188,113,103,244,119,253,169 seasons=2025,2026`。
每个联赛 × 赛季只取第一页，不入库；HTTP、错误、结果数、分页和原件 SHA256 写入
`state/audit/apif_season_probes.csv`，原件及 sidecar 留在本次 artifact。
任务结束沿用统一写锁、数据分支导出及恢复校验，不推进竞彩赛果同步日期。

probe 先连续查询两次 `/status`，将套餐、日计数和每日响应头的变化记录到
`state/audit/apif_status_probes.csv`。相同 UTC 日、套餐及上限一致，且两次正文/响应头
一致显示计数不变时才记为不计费；计数增加一次记为计费，其他情况保留「未知」。
普通的开班自动刷新沿用不计费证据。后续 `apis` 和 apif `backfill` 开头的 `/status` 另列请求数，日期采集仍按原安排。
每日采集适用上面的 T128 当日恢复检查与 T138 上限下降复核。
本地硬上限仍保守计入所有实际请求，包括 `/status`。Claude 已在 Actions 验证 Pro / 7500 次，
连续两次 status 计数保持 9→9（后一次 probe 为 21→21），记录为不计费；详情见 [DATA_SOURCES §6](docs/DATA_SOURCES.md)。
`apif_status_probes.csv` 同时记录成功和失败尝试；失败列出 HTTP、安全原件 SHA256 或失败原因。
旧八列审计表自动补列，原有记录和哈希保留。

T23 的七个 **identity-only** 联赛只用于核验球队 ID，不进入每日采集或任何比赛导入：
英超 39、西甲 140、意甲 135、德甲 78、法甲 61、荷甲 88、葡超 94，已由 Claude 的
[probe 41612517821](https://github.com/qw5563680/FOOTBALL/actions/runs/41612517821) 确认。
[identity 41612781709](https://github.com/qw5563680/FOOTBALL/actions/runs/41612781709) 核验出 130 条别名，
已保留完整证据纳入正式文件；剩余 20 支待审批，真实回填验收仍待 Claude。
核验流程为先运行 `operation=probe options={"probe_kind":"leagues"}`（leagues 留空选择这七个），
每个 ID 一次 `/leagues?id=` 请求，核对名称、国家和联赛类型；这不是赛季权限证明。
有成功审计后再运行 `operation=identity`，默认七联赛、`seasons=2025,2026`，最多 14 次 fixtures 请求。
T68 第八节第 11 项起允许显式给出 2021–2024 历史赛季：`seasons=2021` 一联赛一季一次请求，
跨四个历史赛季最多 7 × 4 = 28 次；默认范围不变，历史赛季只在显式给出时请求。
英冠 40、法乙 62、巴甲 71 用已存的整季赛程页离线核对队名，不接受手动 `operation=identity`。
identity 不额外查询 status，不补拉分页；不完整响应不作为核验依据。它只用已有 jc 和 T08 已核验的 fd
比赛图生成候选证据，写入 `state/alias_candidates/apif.json` 和 `state/audit/apif_identity.csv`，
不改变比赛、球队、赛果、冻结预测或竞彩水位。请求间隔 6.1 秒、reserve=10 保持原样。

候选里的 `auto_verified` 须由实现者保留完整证据复制进正式别名文件，再经 Claude 审查；
之后欧战复用已有 `same_provider_id` 桥接。未确认的球队使用快速开始里的 `aliases proposals` 生成
只读审批清单，jc 参考名不绑定，建议规范名留给所有者填写。具体批准格式及顺序见
[别名审批说明](docs/aliases/README.md)。`aliases evaluate` 只输出离线评估，不放宽生产规则。
T29 的 `--scope cups-history` 列出仍为临时身份、欧罗巴/欧协联合计至少 10 场的 apif ID，
按出场数降序；给出来源原名、赛季范围、近两季最多三个已绑定对手，建议中文名留空。
末尾另列待审批 fdorg 身份、没有 apif 生效别名的 jc 欧战球队供对照，以及身份/场数度量。
不带 `--scope` 仍生成 T23 第一批清单；历史模式固定两项赛事，不使用 `--leagues` 筛选。

T20 的三项欧战在导入前另做运行期核验：复用同源已生效的国内联赛数字球队 ID，
再用完整响应与 jc 的双向唯一主客方向图补充身份；不读取待审候选作为生效别名。
历史回填（包括直接 fetch 重复指定 `--season`）先下载所选全部赛季，再统一核验，
避免先入库的未知身份挡住较新赛季的证据。后续下载失败仍保留此前完整范围的导入结果。
依据写入 `state/audit/{fdorg,apif}_cup_aliases.csv`，已入库的来源 ID 绑定随数据库归档保存。
APIF 杯赛旧路线只用不带范围的正式条目、库内杯赛关联及完整比赛证据；新 `binding_scope` 条目不作锚点，
也不阻断独立的库内回退或同份原件里其他球队的推断。所有比赛保留在竞争图中，新旧规范名冲突仍拒绝；
无独立旧证据时，目标杯赛的带范围条目只保留自身授权，继续按每场范围检查。
无法核验的保留 `fdorg:team:<id>` / `apif:team:<id>`，写入各源未对齐 CSV，不猜中文名。
导入器仍拒绝直接重绑已有独立身份。T23 另提供审查者手动触发的 `operation=reconcile`：
T29 将其扩展为：同一 apif ID 在任意联赛的正式别名为 `auto_verified/approved`，即可在该 ID
有历史的所有联赛逐一检查并合并；`fdorg:team:<id>` 同样依据 football_data_org.json 处理。
`same_provider_id` 只在同一数据源内生效，APIF 与 FDORG 的相同数字不是同一球队证据。
规范名缺失或不唯一、已有其他来源 ID 绑定、临时身份带 aliases 等情况跳过并记审计。三小时内有另一来源时，
APIF 只给能唯一核实的同场记录补来源关系。比赛编号、赛果和预测不改，排除所有表的引用后才删除临时行。
Actions 摘要显示合并球队、重定向比赛、删除空临时行和冲突数，并列合并前后的 jc 欧战球队
少于 20/60 场数量、两源临时身份数及欧战出场数。统计沿用任务单 2025-07-01 UTC 起的 jc 参赛样本，
不代表当前销售状态；库内场数也不是有效训练场数。先 reconcile，再 backfill；第二次 reconcile 合并 0。
它不接受 source/leagues/seasons，检查全库两源临时身份；没有任何正式生效同源 ID 的 proposed 不处理。
同一来源的同编号球队换到同国联赛，通过类别、范围、国别和 48 小时撞车检查后，入库和并队可直接认。
football-data.co.uk 用归一后的原名核对。先批准排除和名称例外，再用 `zucai.identity_splits` 核对。
杯赛、欧战和洲际俱乐部赛还要核对轮次和淘汰记录。少年队、女足国家队按同来源同编号、性别、年龄方向和撞车记录核对。
程序能认但本赛事还有待并比赛的，新场、改期和赛果先留在临时身份下，全量并队时一起搬。
需人工确认的身份由 Claude 核对、所有者批准后走正式对照数据 PR。旧工具 `aliases propagate` 继续停用。
每天的待核清单和撞车证据见数据分支 `state/audit/apif_identity_review.csv`、`state/audit/fd_identity_review.csv` 和 [数据源说明](docs/DATA_SOURCES.md)。

Actions → **Run workflow** 选择代码分支后使用以下参数（`days` 默认 3，`slot` 默认 auto）：
`source` 选项统一为 fd / fdorg / apif，用于 backfill；probe 固定 apif，避免页面默认 fd 造成误用。
`leagues` 输入默认留空，由步骤脚本决定：probe 用 `3,848`，backfill 用该来源默认范围。
`seasons` 供赛季 probe（留空用 `2021-2026`）及 identity（留空用 `2025,2026`；
显式给出时允许 2021–2026，一请求一季）；
`probe_kind=leagues` 只查元数据，不接收年份；`from_season` / `to_season` 仅供 backfill，含首尾。
教练、转会和球队名单的只读探测由审查者在 Football cloud feeds 选择 `operation=probe`、`options={"probe_kind":"people"}`，`leagues` 和 `seasons` 留空。

T30 的 `probe_kind=stats` 只在手动 Actions 中探测逐场技术统计、事件、阵容、球员与伤停。
默认 22 个赛事，包括七个桥接联赛、十一个采集联赛、欧冠 2、英冠 40、法乙 62 和巴甲 71。
欧冠只请求元数据。默认探测年份为 `2022,2024,2026`。
`per_scope` 默认 1，表示每联赛季最多抽样一场；先按 FT、AET/PEN、PST/CANC 各取一场，
再补足，名额不足按此顺序截断。同组先选 jc 行 counterpart 已关联的 apif 比赛，再选普通 apif
来源等库内已知 ID，最后选未知 ID；同档按 ID 排序。不按名称猜关联，也不按 ID 大小判断比赛阶段。
这样已有竞彩关联的欧战联赛阶段比赛能优先于较小 ID 的资格赛；未关联的历史赛季仍可能只抽到资格赛。
每个范围只读赛程首页与伤停首页，每个样本读取四个逐场端点；整轮至多加测一次 `half=true`，
三轮真实探测已确认 half 参数被忽略，T31 因此不解析半场统计；不能由成功状态推断分段口径。
所有请求沿用 6.1 秒间隔与 reserve=10，启动前计算最坏请求预算，超过 500 次就拒绝，尚未采集。
**默认范围最多 401 次请求（22 次元数据＋63×6＋1 次半场候选），在 500 次上限内。**
显式 `--per-scope 2` 的完整范围需 653 次，超出上限。可以缩小联赛或赛季范围，
例如上方两项欧战单季两场为 23 次。
`state/audit/apif_stats_probes.csv` 和 Actions 摘要分别记录成功、空响应、权限/限流/结构错误与空字段；
抽不到比赛时，四个逐场端点各记一条零请求跳过及原因，整轮标为 partial。
配额触底立即停止并保留部分证据。原件及每日/分钟配额 sidecar 在本次 artifact；不自动改权限配置，
不导入比赛、不训练，也不触发预测、记分板或摘要推送。抽样有效率不代表全赛季覆盖率。

T164-1 由审查者在合并后从 main 手动运行 Football cloud feeds，选择 `operation=probe`，
仅填 `options={"probe_kind":"fixture-batch"}`，赛事、年份留空。用归档选择三组各 20 场已完赛比赛，
批量问三次，再对其中两场单问四个端点，合计最多 11 次并沿用 6.1 秒间隔。只写探测审计和配额，
比赛、预测和日报不更新。摘要显示逐场四块和扣额推算，原件与裁剪样本在本次 `apis-source-*` 附件。

- `operation=daily`：一次补跑完整每日链，默认不检查期次；`gate=true` 先检查今明停售期次。不会改变模型、账户或日报计算规则。
- `operation=apis`：只采 API；`options={"slot":"early"}` 仍须在 UTC 周一才采 fd，late 始终跳过 fd。
  计划事件一律传 auto，按实际启动时刻以 UTC 09:00 为界判定早晚班，并输出 apis.slot；手动 auto 同样处理。
  每次定时运行均预测，手动 apis 仍不触发预测；fd 仍只在 UTC 周一 early 采集。
- `operation=relink-fdorg`：仅手动 Actions 补存量 fd/fdorg 链接，对应 `backfill --relink-fdorg`；
  不采集、不注入 key、不训练、不运行记分板。摘要列补链/跳过数、原因和逐对清单；只改 counterpart，保留赛果和预测原件。
- `operation=relink-jc`：仅手动 Actions 补独立 apif/fdorg 与后到竞彩的链接，对应 `backfill --relink-jc`；
  同联赛、规范主客球队 ID 完全相同、开球相差 ≤3 小时，且双方都没有 counterpart、未被其他比赛声明、候选唯一时，
  只设置 `jc.counterpart_id`；歧义和临时球队身份跳过。与 `--relink-fdorg` 及来源/范围参数互斥。
  不采集、不注入 key、不训练、不运行记分板或日报；沿用写锁、竞彩水位、归档恢复和冻结预测校验。
  `collection.jc`、步骤摘要及 `state/audit/jc_relink.csv` 保存补链数、已链接数、跳过原因和逐对清单。
  后续 API 入库对同样的唯一后到竞彩记 `linked_late_jc`，竞彩赛果优先；联合训练仅排除已核验链接的 API 行，未链接重叠仍拒绝。
- `operation=reconcile`：仅手动运行 APIF/FDORG 存量身份合并及显式批准的竞彩比赛身份校正，不触发采集、预测或记分板；
  复用写回锁，保持竞彩水位。普通并队、按赛事并队和竞彩定名都先在临时副本试恢复现有技术分片，再校验并发布归档。
  此步骤只读取本项目 GitHub Release。恢复不了时数据分支保持原样，摘要会列出未能恢复的明细。
- `operation=backfill`：**一次性历史回填，不定时**。只在 `apis` 托管机运行（180 分钟上限），
  `sporttery` 与 `predict` 跳过；沿用写回锁和发布脚本。
  `source=fd`（默认）保持国内历史回填；`source=fdorg` 默认欧冠 CL 2023 至当季；
  `source=apif` 默认欧罗巴 3、欧协联 848 各 2021–2026 六季；显式 `leagues` 也可选择原有九联赛。
  `leagues` 可空，或填该来源的逗号分隔代码；API 回填凭据仍只取 Actions Secrets。
  例如 `source=apif leagues=3,848 from_season=2025 to_season=2026`；2021 可单独再跑起止均为 2021。
  九联赛用 `leagues=98,292,188,113,103,244,119,253,169 from_season=2025 to_season=2026`。
  允许年份始终取 `leagues.json` 的实测 `seasons_available`，不按套餐名推测权限。
- `operation=verify`：托管机恢复并校验归档文件、表行数、来源哈希与独立的 `forecast_manifest.json`；不写数据分支，摘要为 `verified`，没有预测的旧归档仍兼容。
- `operation=identity`：只在手动 Actions 核验七个桥接联赛，默认 2025/2026；必须先通过元数据 probe，
  只发布候选和审计，不触发竞彩同步、训练预测或记分板。source 固定 apif，leagues 留空选择七联赛。
- `operation=predict`：跳过采集，在托管机使用现有归档训练并预测；`days` / `slot` 不影响预测。
  `sporttery` 跳过、失败、赛程阶段未完整成功或归档水位不是今日时，摘要注明「竞彩数据非今日」。
  即使任务成功且赛果更新到了今天，赛程失败也不能把旧赛程与旧赔率当作今日数据；旧归档无分阶段状态时沿用原判断。
- `operation=scoreboard`：只用现有冻结预测和归档赛果计算记分板，不采集、不训练；`days` / `slot` 不影响此操作。
  早晚定时运行及手动 predict 后也会运行记分板；预测失败仍可结算旧批次，整个工作流取消时不运行。
  北京时间周五 16:00 以后头一次记分时另出每周成绩单，哪一班都行，当天没有班就下一班补出。`options={"weekly_end":"YYYY-MM-DD"}`
  只补出指定周五的成绩单，另加 `"weekly_reissue":true` 时把新版另存，原版保留。
- `operation=digest`：只读取现有冻结预测和记分板，重新生成并推送北京当日摘要；采集、训练和记分板计算均跳过。
  `days` / `slot` 不影响此操作；早晚定时以及手动 predict / scoreboard 后自动推送。
- `operation=sync`：`apis` job 跳过，`sporttery` 在配置的自托管机采集；无变量时跳过。
  原有 `football-ingest-verify-*` / `football-ingest-run-*` 标签入口仍兼容。

T18 默认回填 15 个已核验联赛：E0/E1/SP1/I1/D1/F1/F2/N1/P1 的 2122–2627 六季，
JPN/SWE/NOR/FIN/USA/BRA 的 2021–2026 六个起始自然年；共 60 份 CSV（不含重定向跳数）。
合并文件每联赛只下载一次，来源中的 `2026/2027` 标签保留，按起始年 2026 筛选。
本地可筛选范围，例如在全新的隔离目录运行：

```bash
python -m zucai.cloud_feeds backfill --archive ../cloud-data --run-id history-subset --leagues E0,JPN --from 2425 --to 2526
```

fd 的 `--from/--to` 含首尾，接受赛季代码 `2425` 或起始自然年 `2024`；上述两联赛示例分别对应
E0 的 2425/2526 与 JPN 的 2024–2025。省略时默认 2021–2026；这些筛选参数仅用于 backfill。
回填先恢复现有归档，沿用 jc > fd、既有别名/疑似重复规则和开球后 3h 的 `assumed` 假设；
重复相同文件不新增比赛或赛果，比分更正仍按原导入器处理，不改官方比分和可知时间。
单文件 404、网络或解析失败记为 partial 后继续其他文件；有拒绝/疑似重复也明确标记 partial。
完成后恢复一次新归档并校验（包含已有预测清单），不推进竞彩补抓水位、不重新训练。

运行摘要列每联赛回填前/新增/回填后 fd 赛果数、失败项、拒绝/疑似重复、CSV 请求次数与真实最短间隔。
每次运行重新检查 robots，读取失败或规则禁止时停止；原有限速器保留，回填发送入口另留 2.1 秒间隔余量。
逐跳请求记录追加到数据分支 `state/audit/fd_backfill_requests.csv`；CSV/robots 原件及 SHA256 校验文件、
完整运行记录、审计作为 `apis-source-<run-id>-<attempt>` artifact 保留 90 天，不提交到 main。
T217 另把其中的原件和采集元数据存进长期附件库。
回填成功后手动运行 `operation=predict` 使用新增历史；每周一当季增量逻辑保持原样。

欧战回填使用快速开始里的 `--source fdorg|apif` 命令，API 的 `--from/--to` 只接受四位起始年。
fdorg 每季一次请求（CL 2023–2026 共 4 次），apif 两项赛事六季共 12 次整季请求，另计已验证不计费的 status；
若有分页继续沿用原分页和 `reserve=10` 配额守卫。源的 6 秒 / 6.1 秒限速保持原样。
2026-11-03 付费后实测两项欧战 2021–2026、九联赛 2025/2026 可读；历史免费档拒绝已记录在 DATA_SOURCES，失败仍不当作空赛季成功。
当季日增量仍可由现有日期请求采集，不增加每日请求次数；摘要单列三项欧战库内比赛/赛果与本次新增行数。
回填摘要另列每赛事每季解析、入库、链接竞彩、拒绝、疑似重复、不同球队 ID 对齐率（apif 显示回填前→后）及未对齐数，
来源行数包含欧战并经过恢复校验；不覆盖竞彩比分，历史赛果沿用开球后 3h 的 assumed。
T23 的 apif 摘要另列本次新建立的 jc 关联、2026 季本次仍隔离场数，以及 jc 三小时窗口内候选球队的对齐率；
这个候选分母包含尚未确认身份的同时开球球队，不能当作已确认的在售球队名单。
APIF 拒绝/疑似重复审计按比赛 ID、原件 SHA256、原因去重，首次运行也整理旧重复行；不同原件和原因都保留。
欧冠 2026 当前只公布 144 场，后续淘汰赛尚未全部排出；apif 历史包含资格赛，
详见 [数据来源 §5、§6](docs/DATA_SOURCES.md)。本任务只接数据，欧战模型另由 T21 处理。

自托管变量由审查方在合并后设置为单个标签 **`football-local`**，`runs-on` 直接使用该字符串；
当前 Windows 运行器已注册在 `D:\actions-runner`，通过用户登录计划任务运行 `run.cmd`。注册和停用见
[docs/RUNNER.md](docs/RUNNER.md)。竞彩官网曾对 GitHub 托管机返回 HTTP 567，故保持此门控。
竞彩同步复查最近几天、遗漏日期、逾期未结场次及仍未解决的拒绝日期；仅更晚被接受的同源观察能解除待补抓。
API 采集不会推进竞彩回填水位。早晚班均预测，`predict` 等待两条采集腿结束，`apis` 失败或工作流取消时不预测；
15:40 提前班在有期次或无法判断时预测，apis 跳过。原 UTC 周一 early 采集 fd 规则不变。

T17 用 `params.json` 的各联赛来源（当前均为 `jc,fd`）、半衰期和校准开关训练；
恢复库只读，截点前 56 天的回测仅作冒烟检查，不更新 P2 证据。训练依赖现有 `[model]` extra，
工作流通过绝对路径 `ZUCAI_PARAMS` 定位代码分支内参数，不复制或改写配置。
本地也可用 `ZUCAI_PARAMS=/path/to/params.json python -m zucai.cloud_predict run --archive /path/to/cloud-data --run-id manual-2`；
`--params` 显式参数优先，运行 ID 必须唯一。单联赛失败记为 `partial`，其他联赛继续；
预测仅使用本次成功模型，缺模型、已开球场次按 T06 规则列入排除。空比赛日仍生成四件套。

数据分支新增以下路径，main 不保存模型或预测产物：

| 路径 | 内容 |
| --- | --- |
| `models/<run-id>/` | 各联赛 `.pkl` 与 `.train.json`；失败联赛仅有原因 JSON |
| `models/latest.json` | 各联赛最新成功模型路径、SHA256、训练截点、训练库哈希及 P2 标签；失败不替换上次成功项 |
| `forecasts/<北京开球日>/<run-id>/` | `forecast.json`、`report.md`、`report.csv`、`manifest.json`；同日重跑另存目录 |
| `forecast_manifest.json` | 每次运行、两日批次、模型/P2/训练库证据及所有模型、训练 JSON、报告和最新索引的 SHA256 |

Actions 摘要第一行为「非购买建议 · BET 禁用 · P2 标签含义见 README」，随后列各联赛训练结果和
两日实际 T06 比赛表（模型、市场去水概率与 EV 分列），紧跟原报告的「比分前五与快照」；空批次省略比分节。
半全场（T69，实验）：每日预测的每场已预测比赛在冻结预测、报告表与每日摘要里附带半全场九种结果概率（`hh/hd/ha/dh/dd/da/ah/ad/aa`）、所用半场进球占比、占比依据层级与样本场数；占比由该模型拟合同一批训练行（同一截点、同一可知时间规则，上半场进球数之和 ÷ 全场进球数之和）估计，带半场比分的训练行不足 300 场时欧战联合模型回退到所在池，其余单联赛模型直接回退到当次运行全部模型训练行的合计，层级与样本数一并写入输出，不设人工常数。半全场是纯推导量（按占比对全场比分矩阵做二项拆分），不改胜平负概率、不重新拟合；标「实验」，不参与任何下注建议，BET 保持禁用。回测按九分类计分（Log Loss 为主、Brier 为辅，逐联赛），对照两条仅作基准的底线：固定占比 1/2 与开赛前最后一次竞彩半全场赔率去水隐含概率；没有半场比分的比赛不计分并逐联赛列出排除数与原因；记分板从合并后第一份冻结预测起记录半全场九分类结果，不回填旧预测。
摘要只复制已有报告内容，不重算或改写冻结报告。报告、模型及索引另以 artifact 保存 90 天；
数据分支长期保留每次冻结目录。模型校验不执行 pickle；预测只载入本次训练的可信模型。
归档写回为新路径设置 Git `-text`，避免 Windows 换行转换破坏冻结哈希。

### 前瞻记分板与模拟账户（T19）

**日报头一节（T258，只记账，不下注）**。北京时间每天 11:00 至 21:59，记分时从当天在售的竞彩胜平负中，
最多挑一场单关和一组二串一。只看正式模型最看好的唯一结果，赢面比当天赔率去除抽水后高出至少 10 个百分点才入选。
按模型赢面从高到低挑，单关须能单买，二串一须能过关且四队各异。挑定就不换，空位当天再试，回放只结账。
够格的每一场也逐场列出、各记一笔（T265），下面大表里在编号前打 ★。
日报按模型版本对照模型、赔率各自预计的命中次数和实际命中次数，并列出每 100 块收回多少。独立记账，不进模拟账户或转正统计。

#### 每日并行实验（T34a）

工作流先将正式预测发布到数据分支并确认，再在独立检出中运行 `dc-sot-v1`（fd 射正，九主联赛近10场）和 `dc-xg-v1`
（apif xG，英超/西甲/意甲近10场，德甲近5场）。两者均为 **TEAM / P2 实验**，首行提示
**实验 · 不下注**。训练截点与当批正式模型相同，半衰期固定90天；复用 T33 已拟合的函数形式、
重新拟合系数，发布未经校准的原始概率，不用赔率训练、选窗或校准。

目标预测采用 `strict_capture_time`：captured 行的捕获/可知时间须早于截点；backfilled 行在
`captured_utc < 特征截点` 时可用，有效可知时间取真实捕获时刻，原回填标记及时间仍保留。
相等或晚于截点的回填仍拒绝，历史比赛开球+3小时也须早于截点，不补缺值、不改库内已有时间。
训练特征单独使用 `backfill_replay`，在样本自身开球前取历史窗口；标签仍须满足
`kickoff < available_utc < 当批拟合截点`。训练回放是已披露的假设，不能当成严格历史实时验证。
这样已经拿到的历史统计可用于今后的预测，无须等数月重新积累 captured 标签；T33 历史回放结论不变。
缺少完整窗口或拟合失败时概率留空，写 `fallback_reason` 和明细，绝不用正式概率填实验栏。
同规范球队 ID 的已核验 counterpart 或同联赛/同开球/同主客 ID 仅在实验特征内合为一次出场，保留原统计行 ID；
竞彩已绑定的历史也参与窗口，不要求它必须另有实体 fd 行。正式模型的训练选择不变。

每个 `forecasts/<北京开球日>/<run-id>/` 新增 **`experimental.json`**；原有四件套不改字段/字节。
实验文件记录胜平负、最高比分及概率、历史比赛 ID、n/N、统计值、可知依据、特征截点和系数哈希；
训练证据与目标 features 都注明 `training_availability_mode=backfill_replay` 和
`target_availability_mode=strict_capture_time`，保留 captured/available/effective_available_utc。
它的 SHA256 进入 `forecast_manifest.json`，实验实际发布时刻另记在清单中。完整预测副本、训练样本特征与
系数存入 Release **`experiments-YYYYMM`**，ZIP 和 `SHA256SUMS-<run>-<hash>` 都校验上传回执。
Release 中每日实验 JSON 与冻结文件同字节；是否及时发布以 forecast manifest 的发布时间为准。
全量实验训练文件保存在 Release。上传、恢复或超时等失败只记本班实验空缺，数据显示依据该班实际证据。
单个 experimental.json 格式异常时整文件跳过，原因写入 `summary.json → experimental_audit.invalid_files`；
其他实验文件与正式评分、虚拟账户照常处理。原归档哈希校验仍保留，损坏哈希不被忽略。
现有 predict job 使用已有 `contents: write` 的 GITHUB_TOKEN，没有新 job / 权限 / 体育数据请求。

日常 apif 技术行在比赛已完赛且实际捕获晚于开球+2小时后记录 `captured/available_utc`。
当班若下载了 fd CSV，就额外**离线读取本班已经下载的文件**（包括晚班补采，不再请求文件），用同样条件保存射正等统计；
只沿已经核验的 `jc.counterpart_id=fd:<id>` 附着，不创建比赛/球队、不按名字匹配。
历史回填仍全部 `backfilled`，原有相同值/相同原件不重新标时间。fd 每周一次、apif 日常增量的可用节奏不同，
目标完整窗口已在截点前捕获、且有至少11场合格的回放训练样本时才可能出预测；不保证首日所有联赛都有结果。
覆盖率摘要的 `captured` 是存储行版本数量，不能当作已覆盖比赛数。

采用规则现在固定在 `scoreboard/summary.json → experiments.rules`，逐**模型×联赛**判断：

- 同场、同批次、开球前已发布的前瞻共同样本至少200场。
- `实验 − 正式` 的 LogLoss 差小于0，UTC周整块自助95%区间上限也小于0（2000次、种子3301）。
- 同一共同样本的10桶校准误差不劣：将三类概率放入等宽10桶，按桶内样本数加权
  `abs(平均概率−实际频率)`；实验误差不得大于正式误差。
- 实验覆盖率至少为正式的90%：分母为实验启用后该联赛正式已评分场次，分子为同批有效实验场次；
  迟到、缺附件、缺统计都留在分母。没有实验结果的比赛不被悄悄删掉。

摘要分别显示当日有预测/空缺数与原因、累计共同样本、LL/Brier配对差及区间、尚未达到的条件。
实验自身所有有效预测另计评分，正式累计、原有 P2 证据和账户资金历史不混入实验成绩。
实验实际类别概率为0时 LL 明示 `Infinity`，不截断为有限改善；区间不足不判通过。
全部满足也只写 **「达到采用门槛，待所有者决策」**，不会自动替换。BET 禁用和 T28 限制保持不变。
初次上线通常大多为空；真实晚班、捕获一周及连续至少14天比较由审查者在 Actions 验收。

当前四条实验线为射正 `dc-sot-v1`、预期进球 `dc-xg-v1`、球队与市场对照 `team-market-blend-v1`
及跨联赛评分 `elo-global-v1`。跨联赛评分用同一个归档球队 ID 延续评分，只更新截点前可知的 90 分钟赛果，
按同一批正式模型已有预测的比赛尝试冻结概率，缺少一方评分时留原因。它标为 **TEAM / P2 实验 · 不下注**。
真实回溯的同场 Log Loss 差为 +0.00216，低于进入前瞻实验的上限 0.015。前瞻成绩单合并所有联赛应用采用门槛，
另列联赛分组、默认强度子样本和「各半平均」评分对照。[T100 回溯记录](reports/t100-cross-league-rating/README.md)

仅复用本机已下载 fd 原件的 Actions 步骤入口（不发 fd/APIF 请求）：

```bash
python -m zucai.cloud_stats daily --archive ../cloud-data --endpoints fd --max-requests 1 --run-id "$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
```

#### 正式预测与虚拟账户

**非购买建议 · BET 禁用 · 虚拟资金模拟 · 竞彩含抽水**

记分板读取数据分支中经过哈希校验的 `forecast.json` 和恢复出的赛果库，不抓新数据、不重新预测。
同场只给开球前已发布的最后一批 `prematch` / `predicted` 预测打分；生成和发布时间都严格早于开球，赛果可知时刻
严格晚于生成且不晚于记分板截点，身份和常规时间比分必须完整。事后生成的 `historical_replay`、
假设可知时间 `assumed`、缺时间或身份变动的结果不算真实前瞻证据。
三列指标分别为纯模型、等概率与预测时 SP 去水后的市场参照；不读取后来的赔率或收盘价。
缺 SP 仍计模型评分，市场 n 单列；相同市场覆盖样本上的模型指标也写入 JSON。

T55 新批次在成功推送并核验远程分支原件后记录 `published_utc`；本地生成和入库时间不代表发布。
历史批次只读完整数据分支历史，以首次加入该冻结文件的提交时间作回退依据，并核对原件 SHA256；
原件不符或个别文件时间未知就不算赛前已发布。T57 将核验过的历史证据独立落盘；
仍需历史而 Git 整体不可用时，记分板/日报明确失败，不发布清零结果。已保存并校验通过的证据可离线复用。记分板分别显示发布晚于开球和发布时间未知的排除数。
正式、实验配对和纸面账户共用该门槛；旧评分保留，账户统计仅剔除发布时间不合格的冻结注单。
其余注单的注额、原决定时资金、结算及前瞻/回放标记原样保留，不从零重放，不补造历史票据。
新批次开票和正常结算仍沿用原账本规则；统计筛选不回写旧账本。


A–E 每档门槛各有五个账户，分别从 **10000 虚拟币**开始，共 15 份独立统计。
A–E 五个账户只对冻结预测行 `p2_ready=true` 的「P2 可用」模型开新票；false 或缺失时记录「模型为 P2 实验，不下注」。
实验预测继续冻结和评分；已有注单、注额、赔率和资金历史保留，仍按原规则结算，不重新读取参数文件判定 P2。
计算 `ratio = 模型概率 × 冻结 SP`，要求 **ratio 严格大于** `1.00 / 1.05 / 1.10`；
等价于 `edge = ratio − 1` 严格大于 `0.00 / 0.05 / 0.10`。默认 1.05 档指预期收益超过 5%。
例如模型概率 48%、冻结 SP 2.5 时，ratio = 1.20，入选 1.05 档虚拟账户；ratio 恰好 1.05 时不入选。
无候选时如实记零注。

| 账户 | 固定模拟规则 |
| --- | --- |
| A 单场固定额 | 每场取 ratio 最大的一个选项，ratio 严格超过门槛才生成 100 虚拟币注单 |
| B 单场四分之一凯利 | 相同选项；注额为可用资金 × `(p×SP−1)/(SP−1)` × 1/4，上限 2%，下限 10 |
| C 热门对照组 | 每场选冻结 SP 最低的选项，固定 100；不按模型概率排序、不检查 ratio 门槛，各档仍独立记账 |
| D 二串一 | 同一北京开球日候选按 edge 排序取两场，固定 100；全部命中才按冻结 SP 乘积计算回报 |
| E 三串一 | 同上取三场；候选不足记录原因 |
| F 单选＋双选二串一 | 独立纸面账，两张 2 元注单共 4 元；每批默认最多 3 组，按证据等级分列，允许标明 P2 实验的概率；规则见下节 |

A–E 同分按主/平/客顺序、再按比赛 ID 稳定排序。按批次生成时间处理；A/B/C 每个比赛每档每账户最多一注，
D/E 每个北京开球日每档每账户最多一注。后续批次不替换已有注单，因此纸面账户与「最后一批预测评分」口径不同。
注单保存原批次、选项、SP、注额、规则及冻结指纹；结算只填同一条的结算字段。
注额按分向下取整，未结本金占用可用资金，凯利只用该决定时刻已知的资金；上限已小于 10 或固定额超过余额时跳过。
回报率分母只计已结投入，当前资金为起始资金加已结盈亏，可用资金再扣未结本金；不借款，不把待结当作亏损。
取消、缺赛果或缺可信观察时间的注单保持待结，不猜测退款规则。已存评分或已结注单遭遇比分更正会提示复核，
原记录不静默覆盖；迟到的旧批次不倒填已建立的虚拟资金历史。

**单关偏差**：模拟假设均可单关，竞彩部分场次实际不开单关；也未模拟奖金封顶等其他现实规则。
竞彩赔率含抽水，历史预测准确不代表有盈利证据。首次补记已开球的历史批次时，注单明确标记 `replayed=true`，
只使用真实冻结的概率和 SP；这不等于当时已经生成了注单，不会把事后重建预测混入前瞻评分。

| 文件（均在数据分支） | 内容 |
| --- | --- |
| `scoreboard/scored.jsonl` | 逐场评分追加日志；同一比赛/批次不重复，汇总按比赛取最后一批，旧记录保留 |
| `scoreboard/ledger.jsonl` | 三档 A–E 五账户的冻结注单、跳过原因、批次处理记录及结算；不改原注额和 SP |
| `scoreboard/parlay_sd_ledger.jsonl` | F 的两张基础注、整组决策、批次锁与结算；独立 SHA256 存在 summary.parlay_sd |
| `scoreboard/summary.json` | 联赛 × 模型版本、按月及总体指标，10 桶校准/平局偏差、账户统计、门槛和文件 SHA256 |
| `scoreboard/scoreboard.md` | 每日覆盖的文本记分板，默认 1.05、另两档附表、每周资金点；历史由 Git 保留 |
| `daily/YYYY-MM-DD.md` | 北京当日摘要；同日第二班更新，历史版本由 Git 保留 |
| `daily/latest.md` | 与最近一次当日摘要完全相同的正文，便于手机打开 |
| `daily/YYYY-MM-DD/<run>.md`、`<run>.json` | 每次发报的不可覆盖正文与待结注单快照；同一天重复运行有独立版本 |
| `daily/YYYY-MM-DD/<run>.notification.json` | 成功更新 Issue 后的评论编号与正文哈希回执 |

每天直接看[最新摘要](https://github.com/qw5563680/FOOTBALL/blob/data/football-feeds/daily/latest.md)，
或者订阅置顶的「每日报告 YYYY-MM」Issue。工作流先归档全文，再发 Issue 评论。评论超出 65,536 字符时，
发布缩短版和对应版本的全文链接。同日有可核实且已推送的上一版送达回执时，可以编辑已有评论。
月报目录按北京时间一天一行、从新到旧排列，有机器人评论时链接评论，否则链接当天最新归档。
目录下方展示最新日报，空间不足时展示缩短版或归档全文链接。自动目录外的人工说明照常保留。
需要补发时，在 Actions 选择 `operation=digest`，在 `options` 同时填写
`{"digest_date":"YYYY-MM-DD","digest_version":"VERSION"}`。版本号取自 `daily/<日期>/` 下的归档文件名，
保留原生成时间，直接发送该版。每月首次成功更新目录后置顶当月 Issue，并取消上月置顶及关闭上月 Issue。
如果 1 日漏跑，下一次运行补做换月。顶层仅 `contents: write`；仅 digest job 增加 `issues: write`，不新增 Secret。
GitHub App / 邮件是否提醒取决于账号的订阅与通知设置；编辑评论不保证再次提醒，真实通知由 Actions 验收。

摘要开头分开写“竞彩接口最近成功检查”和“赛果更新至”，不能用日报生成时间替代。
接口检查成功不等于赔率更新：另列本次采集结果及新增入库有效赔率条数（玩法选项记录数，不是比赛数）。
零新增明确提示“本次未取得新的有效赔率，以下使用历史快照，不代表当前可购买价格。”
今明预测和复盘按每场冻结的 `market.snapshot_utc` 显示赔率采集时间，不能用最新一场代表全部。
比该批接口检查更早的报价标“历史快照”；时间缺失/非法标未知，无报价标“未冻结赔率”。
本次结果只有在“运行编号和重试次数都对应、发布明确成功”时才计作本次新增；未确认时写未知，上次结果另列。
手动生成新日报且本次跳过采集时明确写“本次未执行采集”，另列归档最近一次采集的结果、时间和新增数量。
旧归档无采集记录或采集失败时，不能把默认的零条当成已确认没有新赔率。
赛程失败写“赛程更新失败”，赛果失败写“赛果更新失败”，赛果只到了一部分写“赛果部分未到，还有 N 场待核对”。
提示注明 run，待核对数只统计本周已开球、没有已知赛果的冻结预测场次；整体同步失败但没有对应阶段记录时写“竞彩同步失败，失败阶段未记录”。
旧归档没有分项时刻就写未知。
「竞彩销售日跨午夜」指按销售日编号排在同一天、实际在北京次日开球的比赛。销售日清单按原编号归组。
生成预测时，除北京今天和明天的完整开球日批次，还会按比赛 ID 补入明天销售日里跨到第三天开球的场次。
该额外批次只覆盖这些场次。开球日明细只放发报时未开球的比赛，复盘保留每场最后有效赛前概率，
按竞彩编号列出比分和首项命中，开头写“已结 / 猜对 / 猜错 / 待核对”数量。随后保留昨日评分、1.05 档五账户与异常。
账户同时列已结注数、已结投入、盈亏和回报率；待结按本版发报时刻拆成“未开球”和“已开球、赛果未核对”。
“较上一版”只核对前版冻结的待结集合。云端按生成时间从有送达回执的归档版本选择前一版。
本地离线重放生成的对照仅用于核对两份归档。头部标本日第几次更新。
首行固定「非购买建议 · BET 禁用」。排除行统一显示「未预测：原因」，缺失状态不以零填空；门槛未达显示「证据不足」。
昨日评分按赛果可知时间的北京日归类，昨日注单按生成或结算北京日归类。日均 LogLoss / Brier 只对
`scoreboard/scored.jsonl` 中昨日有效逐场评分取算术平均，标注「由当日 N 场逐场评分平均，非记分板原字段」，
同时保留逐场原值；0 场显示「昨日无已结算场次」。不从概率和赛果重算评分，不改记分板；累计等指标直接引用原值。
竞彩同步合并来源状态；`jc_catalog.csv` 保留响应完整编号，`jc_skipped.csv` 记录原筛选规则跳过原因。
日报只按清单逐号核对（包括末尾编号），按**真实北京时间开球日**核对本版计划覆盖的今日/明日，
并单列这两天实际成功冻结的批次；缺整批不能缩小计划范围。小节分列“确定漏了（原因已知）”、
“原因未查明”、“尚未进入预测窗口”和“开球时间缺失，无法判断窗口”，后两类不计漏预测。
未来场次写开球日与预计开始覆盖日期（开球日前一天），不承诺“下一班”一定生成或准点。
日报读取清单各月归档后，按最新记录的实际北京开球日保留本周及未来场次；跨周/跨月营业日不会提前删场。
开球时间未知只保留本周一前一天起捕获的条目，避免无关旧记录堆入日报，仍不猜开球日。
“已入库但无赛前预测”不是遗漏原因；仅与最新清单同次捕获、同编号/ID的明确跳过记录算原因证据。
没有证据时仍报确定缺预测，但原因未查明；整批缺失单独说明，不互相冒充原因。
编号日/营业日只作清单标识，不替代开球日；截点前没有可用清单时写
“截点前没有可用清单，无法核对是否漏预测”，不输出零漏项计数，不凭编号断档推断。竞彩原件 artifact 保留 90 天，T217 另把原件存进长期附件库。
未记录的来源明确显示未知，配额可读取已有配额快照并标日期，均非实时查询。
命令的 `--out` 是输出目录；写入归档内部时只允许 `daily/`。本地生成不推送，推送命令仅允许在 Actions 中执行。

记分板 job 将前 60 行贴入 Actions 摘要，四文件另存 artifact 90 天；使用原有写回锁与发布脚本。
记分板主体更新这四个文件，T26 另维护下述14场诊断日志；feed/forecast 清单、数据库、模型和旧预测不变，失败回滚本次写入。
可在归档副本中运行 `python -m zucai.scoreboard run --archive ../cloud-data --replay-days 7`
补记最近七天已经冻结的批次；`--as-of` 可指定带时区的历史截点，但不能倒退已有记分板。
没有符合条件的完赛场次时保留 n=0 和未知指标，不制造旧预测或旧赛果。


### 单选＋双选二串一：新账户 F（T45）

预测完成后自动追加 `forecasts/<北京日>/<run>/parlay_sd.json`，日报增加
「二串一候选（单选＋双选，纸面）」；`scoreboard run` 同时维护独立 F 账本。
原 D 仍是两场单选、固定 100 的规则，成绩不与 F 混算。F 不沿用 A–E 的三档 ratio 或 P2 开票限制，
允许标明「P2 实验」的模型概率做纸面组，BET 继续禁用；独立实验模型榜和市场榜只作参考，不向 F 开票。

单选保留冻结模型的唯一最高项；有同场可用独立模型时要求方向一致。**不再用固定的
0.10 / 0.05 差值排除单选或双选，也不因伤停名单缺失直接排除纸面候选**。第一、第二概率和差值
只说明排序；最高项并列时写「无法确定唯一最高项」，不强行选单选。最高项不足 50% 时提示
「该项排序第一，但另外两项合计更可能」，不设新的百分数门槛。双选三搭配全算，保留覆盖、
放掉项和差值；覆盖完全相同按胜＋平、胜＋负、平＋负顺序，并标「数值并列」。
单选 SP 小于 1.20 排除、等于 1.20 继续审核；双选不套 1.20。没有合法完整球队模型概率就留空。

伤停区分名单确认无人缺席、有人缺席、资料未知、具体证据使原研究失效。未知保留 null，
可做纸面比较并在冻结、日报、账户 F 保留缺口；只有带来源、具体理由及截点前时间的研究失效证据才排除。
T38 Missing Fixture 人数不等于已医学确诊伤员数，也不据人数加减概率。BET 仍禁用。

每批先在同证据等级枚举全部 `9×N×(N−1)` 种安排，再按未显示舍入的覆盖概率做贪心筛选。
同分按比赛 ID、主/平/客顺序；主展示各等级依次为前瞻已验证、历史门槛通过、P2 实验，跨等级共用
比赛与四队 ID 的占用记录，不拿不同证据混排。默认共 3 组、上限 5；不够就少给，不重复压同一支球队，
也不把贪心筛选说成全局最优。日报同时展示今明两批时，再按日期检查已冻结组的球队占用与本版上限，
不重复展示、不重新配组；各批次账本保留。另列各等级盈利概率最高组；各榜重合只是对照，不算额外分散。

两注各 2 元，合计 4 元。固定离线例：覆盖 **48%**，整组盈利概率 **18%**，两分支返还 **3.60 / 8.00**，
EV **−1.48 元**，ROI **−37%**；第一注中仍亏 **0.40 元**，就按亏损记。每组分开写原单选命中、
两注结果、整组覆盖与盈利，取消或未知赛果保持待结。重复同批不重复记账；首次冻结即锁定（包括零组），不改旧选择、赔率或注额。旧版仍可读、照常结算。

T56 在 F 汇总与日报并列显示原组数、按精确比赛及单选/双选选项去重后的不同组合数，
列出跨批次重复次数和出现最多的比赛；首次出现组的命中统计与原按组统计并列。
本金、奖金、原命中数与冻结账本不变；不同组合仍可能共享比赛，不能当成独立机会。

独立诊断参数和纸面取位由 `zucai.parlay.single_double.Config(single_direction_gap=0.10,
 double_fragile_gap=0.05, max_groups=3, rounding="ROUND_DOWN")` 配置，`build` / `archive.freeze`
均接受 `config=`；所有实际值进入冻件。两个差值是**未经验证的实验筛选参数，仅计算旧规则影响**，
`threshold_filters_enabled=false` 固定关闭，没有另一套默认筛选。冻件列旧规则排除的场次/有序配对、
恢复的候选及分联赛计数，不能据此宣称准确度或盈利改善。
修正后的新批次使用 `single_plus_double_v2`，`rule_effective_utc` 是该批实际生效时刻；
已经冻结的 v1 批次不改、不补票。账户 F 按规则版本、伤停资料齐全/缺失、证据等级与事后重建分别统计。
只改玩法层，不改模型或 `params.json`。
默认奖金取到分并向下取整，可另选 `ROUND_HALF_UP`；两者均为未核实的纸面假设，依据和边界见
[数据源说明](docs/DATA_SOURCES.md#t45-两注纸面现金流与停售字段)。第一版可执行性一律「未核实」，
不根据开球时间、SP 或更新时间编造停售时间，不计算多组「至少中一组」概率。

### 竞彩备用赛程（T98）

500 网根页优先复用本班原件。只补主客、赛事和时间可核实且官方库缺位的比赛，继续用体彩比赛 ID。
日报逐场标明备用来源，缺口列出原因。备用场次可出球队模型，官方恢复后的新批次才按原规则参与账户和纸面串关。
详细证据见[竞彩备用名单](docs/DATA_SOURCES.md#t98-500-网竞彩备用名单)。

### 14 场胜负彩自动诊断（T26）

自建 runner 在 sync 中从体彩机构的公告目录读取胜负游戏的周安排和调整通知，并与名单来源的期号、停售时间、14 场顺序及主客队逐项核对。多期同时开售时，日报在符合顺序的在售期中选择最早停售的一期。日报显示核对状态，逐场差异、来源链接及所用版本见期次归档。

T89 启用澳客备用名单。500 网取不到当前应展示期的完整名单，且能确定该期仍在售时，才按同一期号请求澳客胜负彩页面。
使用澳客时，日报显示「本期名单来自备用来源澳客」。未经所有者批准的澳客简称按未映射处理，其他场次照常核对。
访问时段、请求上限和既有探测证据见[数据源说明](docs/DATA_SOURCES.md#t89-澳客备用胜负彩名单)。

500 网采集读取 `https://trade.500.com/sfc/` 和 `https://trade.500.com/jczq/`。若首页展示的是另一期，可按期号补取当前应展示期。以数字 ID 对照连接库内竞彩；
已证实同场的多来源候选按 jc > fd > fdorg 选择，同优先级冲突仍待核。无法匹配的行只保存期次快照并进入
`state/audit/sfc_unmatched.csv`，不创建球队或比赛。重复抓取同一期不重复入库或追加相同审计。
500 网的「亚冠杯」「亚冠」「意杯」「瑞典超」先按已核实的赛事对照处理，再核对比赛。缺少赛事对照、简称未获批准等情况在逐场原因中显示。
已获批的 500 网俱乐部简称在球队编号、名单印法都一致时，可在其他俱乐部赛事的胜负彩名单关联和公告核对中复用。
有待批简称时，采集归档保留期号、场序、球队编号和候选依据，日报在 14 场一节汇总简称数和未对上场次数。
采集失败记 partial，保留已采集的竞彩数据。托管机能否直接采集留给 Claude probe。
sync / apis 将本轮来源状态合入上一份 collection，保留另一腿的记录；每条新增 run_id / observed_utc，
表示该来源最近一次运行，并非全在本班采集。sync 同时记录 jc 状态，未统计的总请求数不填假零。

预测 job 随后只读取当日最新一次预测的两份冻结 JSON，为所有未截止期次生成14行概率表。
无模型行保留空概率，按三选处理；默认上限864注，若三选最低注数已经超限，则明确显示无法生成完整复式，
不缩减缺失场次的选项。覆盖概率是跨场独立近似下的14场全覆盖诊断，不是盈利概率。
T35：已映射场次用库内开球时间；未映射行中，北京 00:00 且日期与同期其他场次不一致的来源时间
标为「占位开球时间」。截止前且所有已映射比赛未开球时可以生成候选，未映射不挡整期生成。
T39 冻结资格另看存好时间：`generated_utc` 是算完，`published_utc` 是报告首次进入远程数据分支的提交时间。
首次发布后核对提交中的原文件哈希，追加确认版本及提交号，保留原文件。只有存好早于停售才算赶上；
17:29 算完、17:32 存好、17:30 停售，仍写“本期错过停售”。没有发布证据写“无法确认赶上停售”。
这两类只显示对阵与“无冻结概率”，不显示胜平负概率、3+1+0 或复式列；报告、清单、Actions 摘要都保留三个时刻。
下一次 jc 同步后重试短名/身份冲突的 ID 桥接，报告生成也重查未映射行；不会按相似名字强行配对。
摘要分别标「未映射：原因」「占位开球时间」「无模型」，无概率的 `3+1+0` 全包＝无预测。
同批预测补上映射时另存报告版本，不覆盖旧报告或原预测。
SFC 步骤失败不会丢弃本次已生成的竞彩预测，运行步骤和 artifact 留下失败证据。

| 数据分支路径 | 内容 |
| --- | --- |
| `state/sfc/<issue>.json` | 第三方 14 场快照、已匹配的关联及本期已有的官方核对记录，可从归档恢复 |
| `sfc/<issue>/report.md`、`report.csv`、`sfc.json`、`manifest.json` | 最新期次诊断与原件哈希 |
| `sfc/<issue>/history/<run-id>[-mapping-<hash>]/` | 每批及补映射候选的不可覆盖四文件 |
| `sfc/<issue>/history/<candidate>-published-<commit12>/` | 发布后追加的确认版本，原候选和冻结预测不改 |
| `sfc/settled.jsonl` | 一期一条的诊断：单选命中数、有模型场数、复式是否全中及各场原概率/赛果 |

14 场都有可核验90分钟赛果后才结算，使用截止且开赛前最后一份冻结报告；缺失/取消/身份冲突保持待结。
无模型场次没有单选首项，三选覆盖不算单选命中；不可行复式的全中结果为空。已记期次不重复追加，
也不因后到报告或更正赛果回写旧诊断。`scoreboard/summary.json` 的 `sfc` 和记分板末节显示期数、平均命中数、
命中数分布；14 场复式和任九复式另按结算所用报告冻结的上限分组，64 注、864 注各写已结与全中期数，
不跨组汇总，新旧正式模型各计各的。复式未生成单列，无法读取报告时列为「上限未记录」。
原有竞彩账户与统计规则不变。每日摘要增加14场小节和上一已结算期命中数。
任九只展示复式，保留默认实力与身份待核说明；没有方案时显示原因。历史已发布的报告和结算记录不重写，
旧期按冻结上限结算；14 场单选和模拟照留。全程仅作诊断，不估奖金、不另设虚拟账户，BET 禁用。

两条门槛彼此独立：

- **前瞻已验证**：单个联赛 n ≥ 200 且模型 LL ≤ 等概率 LL。JSON 的联赛字段单独判定，
  顶层 `gates.prospective_verified` 仅表示至少有一个联赛通过。新 T06 报告在 P2 标签旁标明
  「仅历史证据」或「前瞻已验证」，证据在生成时冻结；云端使用预测之前已有的记分板，未提供证据的手工批次保守标为仅历史证据。
  原 P2 状态和门槛不变，旧报告不补写新标签。
- **模拟盈利证据**：仅账户 A / 1.05，已结注数 ≥ 500、回报率 > 0、删去总回报最高的 ceil(5%) 注后仍 > 0，
  且固定种子 20261103、bootstrap 1000 次的回报率 95% 区间下限 > −2%。达成只标
  「达到模拟门槛，待所有者决策」，**BET 仍禁用，不改任何默认值**。小样本和空集不宣称已验证。

最大回撤按逐注结算后的资金峰值计算，最长连亏按结算顺序计算；周表按北京时间周一分组。
连续四个完整且均有样本的北京周，平局偏差绝对值均 > 5 个百分点，或某联赛最近 100 场 LL 高于等概率时，
记分板标黄提示复核和重跑 tune；不会自动调参。逐注 bootstrap 未处理串关之间的相关性，仅作模拟稳健性描述。

### 运行公开预测样例

在仓库根目录使用 Python 3.12。安装模型依赖后，一条命令会下载并校验公开的 2019/20 英超样例，
回放阿森纳对曼联，随后对 2020 年 1 月起的比赛按周回测。比赛和模型只写入临时目录。

```bash
python -m pip install -e ".[model]"
python examples/t05_public_replay.py
```

也可将同一来源的原始 `E0.csv` 传给 `python examples/t05_public_replay.py --csv E0.csv` 离线运行。
样例以 UTC 开球后 3 小时作为赛果已知时间，这是假设。主模型只接收主客队、常规时间比分和时间信息。
CSV 的 Bet365 收盘价列 `B365CH/B365CD/B365CA` 仅用于单独的回测对照，发布方未给出逐场报价时刻。
样例同时列出 90 天半衰期和每日衰减 0.001 的纯模型指标，均使用同一批留出比赛。
[英超原始 CSV](https://www.football-data.co.uk/mmz4281/1920/E0.csv) · [数据来源与使用说明](https://www.football-data.co.uk/data.php)

有赛果数据库后，用 `zucai train --model dixon-coles` 训练并保存至 `models/dixon-coles.pkl`。
`--db` 指定数据库，`--league` 选择一个赛事，`--source jc,fd` 可显式选择多个来源；不同联赛须分别训练。
`--since YYYY-MM-DD` 指定回测开始日，之前的赛果可用于训练。
`--as-of YYYY-MM-DD` 将所有数据截在当日 UTC 零时。可用 `--output` 另存每次的模型。
训练默认stdout只含汇总、折信息及各赛季指标，不包含逐场预测数组。市场样本缺失时指标为 null。
`--predictions-out work/backtest.jsonl` 将逐场记录另存为JSON Lines（拒绝覆盖已有文件），
stdout的相应 `predictions` 字段改为 `{"path": ..., "rows": n}`。每行 `evaluation` 标明
`backtest` 或 `strict_backtest`；严格模式两组记录写在同一文件，总行数为两组评分n之和。
`evaluate()` 的完整返回值保持不变。
`availability_basis` 为 `mixed` 时必须连同 `assumed_training_share` 和 `assumed_eval_share` 解读；
顶层与每周 fold 分别披露训练和评估样本中固定延时假设的比例。顶层训练比例按各 fold 的训练样本数
加权，评估比例按实际成功预测的比赛数计算。NULL 来源按 `captured` 处理，可知时间缺失仍排除。
`--strict-availability` 排除所有 `assumed` 行后训练并保存模型，在同一 JSON 中并列输出默认
`backtest` 与严格 `strict_backtest`；严格样本不足时返回错误，避免将不完整数据说成复核结果。
公开 CSV 演示的所有比分均标为 `assumed`，其指标为 `mixed`，训练与评估假设占比均为 100%。
`--replay-known-after 3h`（也支持如 `90m`，默认关闭）只在内存中将晚于开球加延时的
`captured/published` 赛果提前到该假设时刻，标为 `replayed`；不改变 `assumed`、未知可知时间或库中数据。
它与 `--strict-availability` 互斥。训练命令只读已有数据库，不建库或迁移；旧库须先显式运行 `db init`。
回测顶层与每折披露 `replayed_training_share`、`replayed_eval_share`，分母分别沿用上述训练加权及
成功评估样本口径。只要实际使用过重放的训练或评估行，`availability_basis` 就为 `replayed`，优先于 `mixed`；
原有 `assumed` 占比仍独立保留。**带 `replayed` 的指标只能叫“开发阶段历史回放”，不能当作前瞻验证。**
模型保存实际训练重放占比及延时；模型元数据的 `replayed_eval_share` 指本次训练命令关联的周滚动回测占比，
不是最终拟合模型的留出测试。单独调用 `fit` 或旧模型没有关联回测时该字段为 null。
报告的 `uniform` 为与模型同一批成功评分比赛的等概率参照（主/平/客各 1/3），顶层和每折均有
对数损失与 Brier：非空集分别为 `ln(3) ≈ 1.098612`、`2/3 ≈ 0.666667`，空集为 null。
这是固定比较参照，不是可达到误差的数学下限，也不代表市场概率。
只加载本项目自行训练、来源可信的模型文件。

### 评估、选参与 P2 门槛（T15）

15联赛的真实数据结果、校准对比和静态库SHA256见[T15验收报告](reports/2026-11-02-t15-model-selection/README.md)。

`train --seasons 2425,2526 --fold weekly` 按欧洲联赛 UTC 七月换季；瑞超/挪超/芬超/美职/巴甲
按自然年，例如 `--seasons 2024,2025`。日职按B1分段：2025及以前按自然年，
2026年1–7月归为 `2026T`，永不计入P2完整季；自2026年8月1日UTC起按8月换季，记为 `2627`。
最近完整季查找及新选参的验证季跳过过渡季：2025季冻结的参数用于 `2627` 验证，
选择截点仍为2026年1月1日，不使用过渡期赛果选参。已发布T15日职配置的旧验证窗口标签 `2026` 仅按 `2026T` 解读，
不改参数文件，也不将它套用于 `2627` 的历史评估；新命令须显式使用分段标签。
每折累积截点前所有跨季历史，开球和赛果可知时间均须严格早于截点。
weekly 在周一冻结；跨季的一周在赛季边界再切开，monthly 在月初冻结。`--since` 可进一步缩小评估范围，
部分赛季不能通过完整赛季门槛。默认不重放 jc 的晚到可知时间。

`zucai tune` 默认用最近三个完整赛季分别选参（当前欧洲为2324/2425/2526），每季六候选在 monthly
walk-forward 上按模型 LogLoss 选择；同分选更短半衰期，候选须覆盖同一完整可评分集。
下一赛季单独验证，最终用 weekly 折重新评估；因此完整2425和2526分别使用2324和2425选出的参数，
2627使用2526选出的参数。当前季只报部分季指标，不算完整季。选择过程中不读取价格。
结果写 `data/model/params.json`，stdout 为全量 JSON（建议重定向到 `work/`）。

`train` 默认读取联赛推荐半衰期，`--half-life-days` 覆盖并在模型和 JSON 标记 `parameter_source=cli`。
`--params-file` 可指定另一份配置；无有效配置或配置选择时刻晚于训练截点则回落90天。
历史评估使用配置中的上一季选择映射；未覆盖季为明确披露的90天回落，显式 CLI 参数为固定参数评估。
T06 读取配置核对门槛；已加载模型保持实际拟合参数，要改变半衰期须重新训练，不能仅改配置。
已冻结报告保留当时 P2 状态，不随配置变化重写。

未知球队默认使用训练联赛最弱四分位攻击参数均值、最弱四分位防守参数均值，各向全联赛均值收缩50%。
较高 defence 表示较弱防守；先验方法不因 T37 改变。
T37 对已知和未知球队都检查低比分修正 rho：仅在该场需要时限制到四个低比分格非负的合法区间，
不改已拟合参数、半衰期或校准。`forecast.json` 元数据记录 `rho_clipped`、`rho_before`、`rho_after`、
合法区间与原因；报告比赛行及 Actions 摘要标「低比分修正受限」。这类场次仍产生预测并照常评分，
不因此升级 P2 或启用 BET。其余无效矩阵仍明确排除，正常已知球队保留原预测路径。
未知球队另保留 `unknown_team_prior`、先验方法与兼容字段 `prior_rho_clipped`。
T53 新预测另记录 `home_unknown_team` / `away_unknown_team`，只增加披露，不改变先验或概率。
单场、日报、14场和二串一注明使用默认实力的一方及方法；概率保留供研究，
相关比赛不进入二串一主候选、任九复式或最看好排序。记分板与复盘分开显示
使用默认实力、双方已知和旧资料未记录的结果。旧预测、旧报告和账本不回写；
旧元数据只有总标记且缺少分队证据时，明确显示缺失方未记录，不从概率高低推断。
T56 行内只写“默认实力：客队 费伦茨”等短标签，先验方法与解释每表脚注一次。
日报预测表逐行保留模型名和比分前五，仅64位模型版本哈希以 M 编号在表后列全；
各日 P2 用语统一为“可用 / 实验”，不随默认实力出现与否变化，CSV 字段与内容不变。
评估另列未知球队、跳过先验前的已知球队集、counterpart_id 链接的 jc 子集（含恢复的既有API链接，小样本参考），
逐折披露 warmup/fit_failed/unknown_team/invalid_grid；空集指标为 null。
10桶校准同时报告 `draw_mean`、`draw_rate` 和预测减实际的 `draw_bias`。
`tune` 默认先按未校准的选择季S选半衰期；只有该候选在S的平局偏差绝对值超过3个百分点，
才为S+1开启校准。开关和选择偏差随各窗口冻结，不能根据S+1表现回选。
校准在每个训练折内用原时间衰减权重拟合一个平局log-odds截距（限制[-6,6]），
将比分矩阵对角线乘以该截距的指数并重新归一化；非平局间相对比例不变。
训练内无效概率行单独计数，不进入校准；评估无效矩阵仍明确跳过。
`tune --draw-calibration/--no-draw-calibration` 可强制全程开/关做诊断；
`train` 同名开关覆盖配置并记录来源。强制比较属于探索性检查，不据此回改滚动验证的开关。
T16禁止强制校准诊断改写默认正式参数：`tune --draw-calibration` 或 `--no-draw-calibration`
必须显式给出独立的 `--params-file work/diagnostic-params.json`；指向任一默认候选路径同样拒绝，
包括 `ZUCAI_PARAMS` 指定但尚不存在的文件。

三列对照是模型、等概率、收盘基准；Brier 为三分类平方误差之和。收盘组只取完整有限且大于1的
B365、其次PS、其次Avg，按倒数归一化去水，缺失时为空；另列相同收盘覆盖样本上的模型指标。
**收盘价是赛前最后报价，由出版方赛后发布，仅作参照上限**，不能作为当时可执行赔率。
无市场信息进入模型、先验、参数选择或校准；原有带时间戳 had 基准仍单独保留。

`p2_ready` 只看最近两个完整赛季的 weekly 验证：两季均有有效评分且无跳过或不可知赛果，评分数量须与范围内场数一致，合计 n≥500，
模型 LogLoss 比等概率低≥0.05，且相同比赛上的模型 LogLoss 不比收盘基准高超过0.05。
收盘配对集也要求 n≥500，防止用少量行情认证整个联赛；缺失证据、部分季或 monthly 结果均不通过。
门槛按两季合并场均指标计算，完整规则和理由在 params.json 中。
T06 只有与已验收来源、半衰期、先验及校准配置相符、且门槛证据在预测时已存在的模型显示“P2 可用”，
T16按A1改为策略绑定：来源集合、累计训练策略、半衰期、先验方法及校准开关须一致，
模型训练截点不早于参数选择时刻，不能使用重放模型；跨季后证据必须覆盖最新两完整季。
训练库与评估库无需SHA256相等，模型分别记录 `training_database_sha256` 与
`evaluation_database_sha256`，T06模型表并列显示，已知哈希不同时标注“评估库 ≠ 训练库”。
评估库哈希优先取模型训练时保存的配置快照；模型未保存该值时回落到当前配置。
后续更新配置不会改写模型已保存的哈希，P2判定仍使用预测时配置中的策略与证据。
哈希只用于追溯语料，策略不符或证据过期仍显示“P2 实验”。历史评估不等于新增数据的前瞻验证。
**BET 始终禁用，P2 达标不授予任何执行权限。** 本任务不自动训练；该项顺延T17。

### 韩职、澳超的 API 历史训练（T60）

每日训练新增韩职、澳超，显式来源均为 `apif,jc`。唯一国内 APIF 训练清单为
[`data/model/apif_history_training.json`](data/model/apif_history_training.json)，
与采集权限表分开；以后增加此类联赛只增清单与 `params.json` 条目。
T60 当时保留的 15 个国内联赛，现由下节 T63 扩大来源；韩职、澳超和欧国联的来源政策不变。
中超、丹超仅保存历史供后续池模型使用，本次没有新增其单联赛模型。

韩职按 UTC 自然年、澳超按 UTC 7 月跨年分类。`read_history` 仅对明确接入的新联赛
复用既有 counterpart 去重，优先 JC；无链接、身份冲突仍拒绝，可知时间规则保持严格早于训练截点。
在含 2022–2024 回填的固定归档 `1657093` 上，沿用 T15/T16 的 season-S monthly 选参、
S+1 weekly 验证：韩职选 90 天、澳超选 365 天，均为实际选参结果。
来源、最弱四分位收缩先验与训练规则写入参数条目，**两者均为「P2 实验」**，门槛和 BET 禁用规则不变。
历史回填含 assumed 可知时间，回测数字只作描述；有效性须由上线后的前瞻样本判断。
训练规模、选参窗口、字节回归和离线每日流程回放见
[`T60 验收`](reports/t60-apif-history-domestic-training/README.md)。

### 沙职接入每日采集与训练（T68 开启、T62 第一项）

沙职（API-Football 307）在开启检查通过、所有者批准后接入：`data/league_map.json` 把该路线改为
`daily=true` 并登记开启依据；`data/model/apif_history_training.json` 与 `params.json` 各增一条，
来源 `apif,jc`，按 UTC 7 月跨年分类，沿用同一选参规程，选得 270 天，**标「P2 实验」**，不进虚拟账户。
每日采集用的按日接口本来就返回全部赛事，接入沙职不增加请求次数。
回测数字只作描述，有效性看上线后的前瞻样本；BET 保持禁用。
验收见 [`沙职开启验收`](reports/t68-saudi-opening/README.md)。

### 德乙接入每日采集与训练（T68 开启）

德乙（API-Football 79）在开启检查通过、所有者批准后接入，做法与沙职相同：`data/league_map.json` 把该路线改为
`daily=true` 并登记开启依据；`data/model/apif_history_training.json` 与 `params.json` 各增一条，来源 `apif,jc`，
按 UTC 7 月跨年分类，沿用同一选参规程，选得 540 天，**标「P2 实验」**，不进虚拟账户。
回测相对等概率的 Log Loss 改善只有 0.030，低于项目自己的 0.05 门槛，这是它只能标实验的原因之一。
每日采集不增加请求次数；回测数字只作描述，有效性看上线后的前瞻样本；BET 保持禁用。
验收见 [`德乙开启验收`](reports/t68-deyi-opening/README.md)。

### 荷乙接入每日采集与训练（T68 开启）

荷乙（API-Football 89）在开启检查通过、所有者批准后接入，做法与沙职、德乙相同：`data/league_map.json` 把该路线改为
`daily=true` 并登记开启依据；`data/model/apif_history_training.json` 与 `params.json` 各增一条，来源 `apif,jc`，
按 UTC 7 月跨年分类，沿用同一选参规程，选得 730 天，**标「P2 实验」**，不进虚拟账户。
荷乙本赛季 20 支球队里有 4 支预备队（青年阿贾克斯、青年埃因霍温、青年阿尔克马、青年乌德勒支），竞彩不卖它们的比赛；
它们按任务单第九节单独建了身份，比赛照常采集并进入训练，但不会出现在竞彩预测清单里。
回测相对等概率的 Log Loss 改善 0.062，但没有收盘赔率对照，按规程仍只能标实验。
每日采集不增加请求次数；回测数字只作描述，有效性看上线后的前瞻样本；BET 保持禁用。
验收见 [`荷乙开启验收`](reports/t68-heyi-opening/README.md)。

### 既有 15 联赛的付费赛果（T63）

英超、英冠、西甲、意甲、德甲、法甲、法乙、荷甲、葡超、日职、瑞超、挪超、芬超、巴甲、美职
的新来源版本在原 `fd,jc` 外增加 `apif`；其中英超、英冠、西甲、意甲、德甲、法甲、荷甲、葡超、巴甲增加 `fdorg`。
来源优先级仍为 `jc > fd > fdorg > apif`。新来源版本每次拟合先按当时实际可知时间过滤，再选择同场来源：
付费结果先到可以先用，免费或竞彩结果后到才替换。独立 APIF 比分保留供每日核对，旧来源比分与旧时间不覆盖。

新增来源须有唯一数字球队绑定，以及按真实核验时刻保存的身份/同场关系证明。
旧归档没有这些证明时，不能把今日核验倒填到历史截点；历史 `assumed` 也不能冒充实际入库。
新导入或比分修正的 `available_utc` 不早于实际导入。审计输出
`state/audit/apif_results_crosscheck.csv`，比分及开球冲突逐场列明；旧来源已采用的比分保持原状，
柏林联合—波鸿的判罚与场上比分差异由所有者决定。只有新增源且相互冲突的同场结果暂不训练。
CSV 只保留冲突和身份未核实的待处理行；一致、缺赛果和缺配对仍在汇总计数中，
`comparison_rows` 是全部比较记录数，`rows` 是实际导出的 CSV 数据行数。

七个原身份桥接路线改为 `import`，保留身份索引功能，但 `daily/backfill` 仍关闭、
`result_seasons_available=[]`。真实目录、赛季读取权限、daily 权限须由审查者核实；
英冠、法乙、巴甲的 APIF 映射仅核准建索引和取技术明细，普通比赛采集的 `daily`、`backfill` 仍关闭。

按 [所有者修订的任务单](https://github.com/qw5563680/FOOTBALL/pull/136)，日常冻结分两类：

- 英超、西甲、意甲、德甲、法甲、葡超、巴甲保留原 `fd,jc` 参数条目和训练定义，标 **可用（旧规，考核中）**；
  原版继续进入日常预测、纸面账户、串关和14场，同批另存新来源候选，标 **实验**；候选不供纸面账户、串关或替代14场主版本。
- 英冠、法乙、荷甲、日职、瑞超、挪超、芬超、美职直接采用新来源版本，标 **实验**。
  14场继续显示其有效主版本的实验概率与组合诊断，A–F纸面账户仍不纳入；诊断展示不代表批准或购买建议。

七个候选使用主批的相同训练/预测截点与比赛 ID，单独保存参数、模型、训练说明和完整
`source_versions.json`，受归档 manifest 哈希、原子写入及重复运行不覆盖约束。
候选失败不替代旧版；候选自己的生成时间和推送后发布证明决定能否算赛前记录，不能继承主批发布时间。
欧战保留原来源范围、优先级和可知时间规则；付费赛果先到时可以更早参与，竞彩到达后替换代表、不重复计数。
因此静态归档拟合一致，不代表所有到达顺序下训练语料相同。
候选尝试的成功、部分失败、失败及原因记录到 `source_version_status`，在运行摘要和日报显示；
失败状态不冒充已生成的候选模型或预测。
若新增 APIF 与旧 FD 只有一侧身份对得上，保留旧 FD，符合严格待核条件的 APIF 暂不重复用于训练；
两行都在截点前可知才排除，训练说明与审计均给出编号和原因，不自动建立球队映射。

新冻结记录的 `model_definition_id` 由赛事、模型族、来源集合、拟合方法、先验方法、校准方法和选参协议确定；
每日模型文件 SHA 仍在 `model_version`，每日训练和既定协议内年度选参不产生新定义。
新版批次要求模型和逐场版本、资格标记一致，缺失时不能降级为旧冻结兼容模式。
原七联赛的资格只适用于固定的旧定义；改变来源或方法不沿用其资格。历史回测只供参考，不再提供按旧 gate 恢复标签的命令。
完整批准登记和前瞻计数属于 T67，本任务不实现。

来源时效与配对 Log Loss 按获审的 [事前协议](docs/experiments/T63-source-latency-protocol.md) 执行；
结果及连续三次每日线上验收状态见验收说明，不据小样本宣称模型改善。
[T63 验收说明](reports/t63-apif-results-for-existing-15-leagues/README.md) 区分离线实现与待审查者事项。
后续新旧版本收益比较的[前瞻协议草案](docs/experiments/T63-prospective-source-comparison-protocol.md)
尚待 Claude 批准；本轮未运行该实验，也未据此决定候选转正。

### 欧战联合模型（T21）

`--league 欧战` 将欧冠、欧罗巴、欧协联和有参赛球队的已核验国内联赛合在一个 Dixon–Coles 中拟合，
共用一个主场参数；没有人为联赛系数或 Elo。训练只用球队身份、赛果和时间权重。
`params.json` 的 `欧战.leagues` 是三个预测目标，`training_leagues` 是训练语料范围，
`sources` 为 `jc,fd,fdorg,apif`。未配置训练范围时，从已有国内联赛条目中按球队 ID 查询参赛关系。
尚未对齐的 `apif:team:*` / `fdorg:team:*` 保持独立球队；样本量不代表身份全部对齐。
新联合模型的求解路径补齐低比分修正的导数，并先求初值再做带约束拟合，保存 `fitting_method`；
原公式与约束不变，但数值结果不保证与依赖旧梯度一致。国内及单联赛拟合路径保持原样。

```bash
# 只读已恢复的数据分支快照；不采集、不请求 API
python -m zucai train --league 欧战 --db data/zucai.db --as-of 2026-11-03T17:21:12+00:00 \
  --seasons 2324,2425,2526 --output work/cups.pkl --predictions-out work/cups-predictions.jsonl
# 单独复制参数文件后选参，避免覆盖已发布配置；默认来源读取欧战条目
cp data/model/params.json work/cups-params.json
python -m zucai tune --league 欧战 --db data/zucai.db --params-file work/cups-params.json \
  --seasons 2324,2425,2526 --as-of 2026-11-03T17:21:12+00:00
```

按 UTC 7 月换季，仍用 S 季 monthly 选择半衰期和校准开关，S+1 季 weekly 评估。
训练用全语料，只给三项欧战评分。市场列只取 **jc 严格赛前最后一份完整 had 快照去水**，
没有快照就为 null；国内联赛的收盘价不能补入欧战市场列。历史赛季的市场配对数量可能为零。

三赛事共用「欧战」P2 证据：最新两完整季 n ≥ 500、模型 LL 比等概率低 ≥ 0.05，
同场 jc 市场配对 n ≥ 300，配对模型 LL 不比市场高超过 0.05；其余完整性规则沿用 T15。
来源、训练联赛范围、三项目标、已冻结参数或证据季不匹配时显示「P2 实验」。15 个国内联赛仍用原门槛和原参数。
静态历史评估不是前瞻验证，BET 保持禁用。指标与身份限制见
[T21 评估报告](reports/2026-11-04-t21-cups-model/README.md)。

每次定时预测训练一次「欧战」，注册到 `(jc, 欧冠)`、`(jc, 欧罗巴)`、`(jc, 欧协联)`。
摘要显示欧战总训练数和各训练联赛场数；比赛概率、比分前五和 P2 标签沿用 T06 冻结格式。
比赛自身仍保留实际赛事名，T19 记分板和模拟账户继续分别统计，无需改评分或账户规则。

模型池可在 `params.json` 的 `leagues` 中配置。新池显式声明 `pooled: true`、预测目标 `leagues`、
训练范围 `training_leagues` 和来源 `sources`。训练范围要包含全部目标，每个目标只能路由到一个模型。
各池使用独立模型版本和 P2 实验标记。杯赛池的目标和联赛训练范围如下。

| 模型池 | 预测目标 | 联赛训练范围 |
| --- | --- | --- |
| 德国杯 | 德国杯、德超杯 | 德甲、德乙 |
| 意大利杯 | 意大利杯、意超杯 | 意甲 |
| 英格兰杯赛 | 英联赛杯、英足总杯、英社区盾 | 英超、英冠 |
| 西班牙杯赛 | 西国王杯、西超杯 | 西甲 |
| 日联赛杯 | 日联赛杯 | 日职 |
| 韩国杯 | 韩国杯 | 韩职 |
| 亚冠精英 | 亚冠精英 | 日职、韩职、澳超、沙职 |

这七个池使用 `apif`、`fd`、`jc`，半衰期固定 365 天，关闭平局校准。只有双方都在截点前可用的本池联赛赛果里
出现过，该场目标杯赛赛果才进入训练。交手记录分成几片时，保留比赛最多的一片，同数时优先球队更多的一片，再按球队名排序决定。
训练记录注明放下的杯赛和未纳入的球队。主客双方各须在预测截点前 365 天至少有 10 个实际纳入拟合的联赛比赛日。
覆盖清单和日报逐场说明资料不足或缺少交手连接的原因，并显示原有基准概率。
中立场的决赛和超级杯仍按名义主队使用主场优势。杯赛接口赛果来自已回填资料，竞彩售出场次按原渠道更新。

### 多赛季历史数据（T08）

`fetch fd` 只导入已核实时区的 football-data.co.uk 常规时间赛果。下载前须具有站方允许的用途和访问许可；
本次自动访问已获用户确认许可，书面依据尚未独立核阅。原始 CSV 和数据库不上传仓库。
必须显式设置结果可知时间假设，如 `--assume-known-after 3h`；这不是真实发布时间。
下载原件附 URL、HTTP 状态、读取时刻与 SHA256。`--raw-file path.csv` 可离线回放同名 `.csv.meta.json`
完整且哈希、URL、采集时刻有效的原件；主联赛回放每次只选一个赛季。
新收盘价格存入 `closing_odds`，无报价时刻。T15 仅允许回测对照读取，模型、先验、校准和实盘报价不读取。

球队只用已批准或比赛证据核对过的别名。同场官方比赛保留 jc 身份和赛果，身份未齐的可疑重复单独隔离。
未知英文名称保留英文身份并记入 `data/unmatched_teams.csv`；以后批准别名时若同一联赛已有独立身份，需要先核对合并。
仅其他联赛留有同名英文身份时，当前联赛的已核验别名可正常使用，不擅自合并其他联赛的历史。
拒绝行与可疑重复写入 `fd_rejected_rows.csv`、`fd_suspected_duplicates.csv`，可用 `--audit-dir` 指定目录。
单行失败不会丢弃其他合格场次；文件级身份、网络或结构错误仍报错。
`--leagues-file`、`--aliases-file` 可显式指定经过审查的配置，默认使用本仓库 `data/` 中的版本。

新模型的 `sources` 表示选择的来源范围，`training_source_counts` 表示截点前实际参与拟合的场数。
T06 对范围内来源可预测，冻结格式升级为 schema 2；旧单来源模型与 schema 1 报告仍能读取。
T14 已接入日常采集和数据分支恢复；T66 改为每个 UTC 自然周（周一开始）成功采集一次，不再依赖周一早班。
可选 `state/fd_collection.json` 记录批次的实际 UTC 开始时刻，随 feeds 哈希导出恢复。
全部已核验联赛文件都下载并导入完成才记成功；单行拒收、疑似重复仍报告 partial，但不阻止该回执。
整联赛失败、配置失败或无范围不更新，后续班次重试；旧归档恢复会清掉未发布的新本地回执。
同周成功后跳过，周六补采成功也会在下周一重新采集。FD 统计复用只读取本班下载的文件，跳过采集的班次不重复打包。
历史原始 CSV 仍只保存在采集环境或 Actions artifact，手动子集回填不记成完整日常成功。
[时区及数据限制](docs/DATA_SOURCES.md#4-football-datacouk历史赛果与收盘赔率t08) ·
[真实数据验收与缺口](reports/2026-11-02-t08-acceptance/README.md)。

### 整个联赛的赛程与赛果（T09）

Football data provided by the [Football-Data.org API](https://www.football-data.org/).
支持 `PL ELC PD SA BL1 FL1 DED PPL BSA` 九个联赛，仅采集赛程与 90 分钟（含补时）赛果。
`--days 7` 覆盖 UTC 今天前后各 7 天（共 15 天），自动拆成 10 天和 5 天两个连续窗口。
每个窗口单独请求、落盘和提交；后续窗口失败时保留此前文件与已导入行。预定比赛只建赛程，增量完赛按采集时刻可知。
`--season` 用赛季**起始年**，必须显式指定历史可知时间假设；当季整季也遵守此规则。
历史赛季可加 `--finished-only`。本账户九联赛最早确认可读的起始年为 2023，2022 返回 403；欧洲为 2023/24，巴甲为 2023 自然年赛季。
仅把密钥设在运行采集的环境中，不写入命令、仓库或快照。

默认读取 `data/team_aliases/football_data_org.json` 的 172 条带证据 auto_verified ID 别名；
`data/football_data_org/competitions.json` 记录九联赛实测起始年和核验 UTC。
新核验结果可在训练库副本上先复核，再用 `--aliases-file` 指向替代文件。
`proposed` 不生效。相同比赛保留竞彩官方记录，其次保留 T08 的 `fd:`，单独的本源记录使用 `fdorg:`。
同一赛季或单个分窗可通过 `--raw-file` 和快照自带的校验文件离线重放，不需要凭据；
多窗口逐份重放，仍使用原 `--days` 参数；赛季回放仍需一次指定一个赛季。分窗 sidecar 的 `window_anchor_date` 保留最初 UTC 起算日，跨午夜也不平移请求范围。
例如 `zucai fetch fdorg --competition PL,PD,SA --days 7 --raw-file /path/to/window.json`。
429 最多按服务端重置时间等待 15 分钟；超过时退出并保留归档，未等待就提前重试的情况不会发生。
未对齐球队按联赛和本源 ID 写入 `data/fdorg_unmatched_teams.csv`，字段为 `league,team_id,english_name,first_seen_utc`；
重复采集不重复追加，较早原件的回放会更新最早观察时间。与拒绝/疑似重复清单一样可用 `--audit-dir` 指定目录，均不进仓库。
[来源与数据边界](docs/DATA_SOURCES.md#5-football-dataorg-v4欧洲主流联赛全量赛程与赛果t09)。

### 亚洲与北欧联赛（T10）

数据来源：[API-Football / API-Sports](https://www.api-football.com/)。
支持日职98、韩职292、澳超188、瑞超113、挪超103、芬超244，以及丹超119、美职253、中超169。
免费档历史实测只开放 2022、2023、2024；2026-11-03 Claude 的付费档 probe 已确认九联赛 2025、2026，
可用年份现为 2022–2026。日职元数据 current=2027 尚未在付费档验证，仍标未确认。
`--date` 继续采最近三天；元数据 current 不代表实际读取权限。

历史回填必须显式假定可知延时；日期增量只记真实 captured。比分只取90分钟 `score.fulltime`。
`--season` 可重复，每个完整赛季独立提交；先归档所有页再整体核对身份，后续失败保留已完成赛季和安全原件。
默认每日保留10次额度，配额文件须持久保存并供本机采集共享；到界限明确报错，不自动跨日等待。
离线重放用 `--raw-file <原件.json>` 加同名 sidecar；参数仍须与原件一致，多页须用完整 assembled 归档。
`--aliases-file`、`--leagues-file`、`--quota-file`、`--audit-dir` 可指定替代路径。

别名在 `data/team_aliases/api_football.json`，proposed 逐条保留待审查，尚未核验的名称不自动合并。
官方比分优先，其次 fd/fdorg；拒绝、可疑重复和未对齐清单写入审计目录，默认不提交。
本轮韩职、澳超链接率及仅jc训练样本未满足完整验收，见[实际结果](reports/2026-11-02-t10-acceptance/README.md)。
T14 已接入最近三天的定时采集；配额与规范化数据在数据分支持久化，原始 JSON 保留为 Actions artifact。
T17 国内模型仍只使用已配置的 jc/fd；T21 欧战联合模型单独使用 jc/fd/fdorg/apif。
[接口实测与权限](docs/DATA_SOURCES.md#6-api-football-v3--api-sportsio亚洲与北欧联赛t10)。

### 批量预测与冻结报告（T06）

使用项目训练出的可信模型文件。按来源和联赛分别训练，多个模型可重复指定 `--model-file`。
新结果按T15门槛显示 **P2 实验** 或 **P2 可用**，BET 禁用；仅历史比分模型，不含伤停、正式首发或天气等输入。

```bash
zucai train --league 英超 --source jc --strict-availability --output models/epl.pkl
zucai predict --match-id jc:2042428 --model-file models/epl.pkl --out reports/my-batch
zucai predict --matches matches.csv --model-file models/epl.pkl --out reports/another-batch
zucai predict --date 2026-11-02 --model-file models/epl.pkl --out reports/by-kickoff-day
zucai report --batch reports/my-batch/forecast.json --out reports/another-export
python examples/t06_public_replay.py --out reports/public-replay
```

`matches.csv` 必须有 `match_id` 列，可附 `home,away,league,source,kickoff_utc` 核对身份；有冲突的场次
列明原因并排除，不根据相似队名换场。`--date` 是北京时间**开球自然日**，竞彩编号单独展示。
无输入选择器时默认当天；历史回放默认截点的北京时间开球日。

每批输出 `forecast.json`、`report.md`、`report.csv`、`manifest.json`，目录必须为新目录。
冻结 JSON 保存原精度比分矩阵、模型文件 SHA256、训练范围/数量/可知时间依据，以及当次完整 SP 快照。
Markdown/CSV 从同一 JSON 生成，后续改价或回填比分不会改变旧报告，重新导出前核对 SHA256。
数据库的 `batch_id/mode/as_of_utc` 将预测关联到冻结报告，旧行保持未知，不自动当作赛前实录。
真实生成时间在模型计算完成时记录；写报告后和提交前再次检查开球，跨过开球则取消本批并回滚。

模型与赔率概率分列。报价须为单个时刻完整的普通胜平负三项，早于开球且不晚于预测截点；
无报价时仍可做纯模型预测，市场栏留空。EV 只是点估计，突出显示不表示通过验证或具备可购买价值。
`--market-weight w` 默认0；显式开启另存市场相关实验模型和独立版本，不覆盖纯模型行，缺完整SP则报错。

历史回放必须同时给出 `--replay --as-of 带时区的ISO时间`，保留真实生成时间并明确标为事后重建。
当前比赛表保留最新赛程/状态，不能证明历史改期或取消在当时是否已知；回放不能重新称为未见验证。
公开样例使用2019/20英超真实比分，假设赛果开球3小时后可知，`mixed/assumed=100%`；不伪填官方SP。

当前 PR 中的实际验收报告保存在 `reports/2026-11-01-t06-acceptance/`，可直接在私有 GitHub 查看。
早晚班、符合期次条件的 15:40 班与手动 `operation=predict` 将两日冻结报告保存到数据分支 `forecasts/`，
详见上方「云端采集」。手工运行 `zucai predict` 的本地报告仍需自行归档；可视化窗口属于后续交付。

### 赛前球队特征（T04）

先安装可选Parquet依赖；命令只读已有数据库，不建空库、不迁移输入库。`--match-id`可重复，省略时提取全库目标。

```bash
python -m pip install -e ".[features]"
zucai features build --db data/zucai.db --out data/features.parquet
zucai features build --db data/zucai.db --match-id jc:2042428 --as-of 2026-11-01T22:00:00+08:00 --strict-availability --out data/strict-features.parquet
```

`feature_version=t04-v2`保留原有43个球队模型字段及其顺序：双方近5/10场进球、失球、积分的均值及90天半衰期加权均值，
主队近5主场/客队近5客场、双方休息天数，以及最近3次交锋的主胜/平/客胜比例和进球均值。
仅`home_rest_days/away_rest_days`改为按赛程计算，其余41列的定义与计算保持不变。
近况/交锋限同来源同联赛，跨赛季沿用数据；每个赛果窗口记录有效n、assumed数量及所用比赛。

休息天数是“距最近已知开球的间隔”：从`matches`取同来源、同球队、跨所有赛事且开球严格早于**目标开球**的最近一场，
用目标开球减去该场开球并换算为天。不要求`Result`或`available_utc`，`scheduled/finished`均可，排除`cancelled`。
该赛程的开球可晚于`as_of`，只要早于目标开球。`meta_home_rest_match_id/meta_away_rest_match_id`记录所用ID，
替代旧的休息窗口n/assumed_n；休息审计单独保存赛程证据，不伪造比分或赛果可知依据。
`meta_history_n/meta_history_basis/meta_assumed_history_share`继续描述赛果历史，纯赛程休息证据不计入其样本或假设占比分母。
库内可能缺失未采集的杯赛，间隔不能当作完整真实休息期。
Python公共函数也在同一SQLite事务快照内读取并刷新ORM缓存；调用时使用短生命周期、正常autoflush的Session，
由调用方结束事务。已有事务继续使用其快照，不会被函数提交或回滚。

每场有效截点是`min(as_of, 开球)`；依赖赛果的历史比赛开球、赛果可知时刻，以及市场报价均必须严格早于截点。
迟到采集的旧比分不会被放回当时的特征。无样本保留NaN，不用0补均值；不足5/10/3场按实际n计算。
默认可使用明确标记的assumed数据并披露比例；`--strict-availability`将其排除。NULL旧标记仅在有时间时兼容为captured。
当前库只保留当前赛程/比分版本，不能证明某一赛程及其状态、改期在历史`as_of`时已知；历史提取是重建，不等于当时冻结的未见验证。

`market_p_home/market_p_draw/market_p_away`独立取严格早于有效截点的最新完整普通胜平负`had`快照。
删除旧`market_line`，新增可空整数`market_hhad_line`及`market_hhad_p_home/market_hhad_p_draw/market_hhad_p_away`。
`hhad`独立选择严格早于有效截点、同一时刻且同一整数让球线的最新完整三项快照；不跨时刻、跨让球线或与`had`拼接。
两组概率各自按逆价比例归一化去水，缺完整快照时对应组保持缺失。
`MARKET_COLUMNS`共7列，`MODEL_FEATURE_COLUMNS`显式白名单仍排除全部market_和meta_列。
**本次不训练或升级模型，现有Dixon–Coles预测不会自动读取这些特征。**

输出同名前缀的`.parquet`、`.metadata.json`、`.manifest.json`；任何文件已存在就拒绝覆盖。
metadata含原始精度的证据、提取完成时刻、数据截点、字段名单和逐列缺失率；manifest校验两个文件。
使用`pandas.read_parquet`读取；Parquet引擎选项依据[pandas官方文档](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.to_parquet.html)。
本次只读已有数据，不新增联网采集；日常新导出尚未自动上传云端。
按[AGENTS.md第8条](AGENTS.md)，新增`reports/`验收产物只提交README与SHA256清单；全量Parquet、metadata及逐场证据
归档时放`data/football-feeds`分支或Release附件，在README注明位置和哈希。
[旧T04验收与缺失率](reports/2026-11-02-t04-acceptance/README.md)为保持原样的`t04-v1`冻结证据：866场提取成功，
但841场在各自截点无可用赛果历史，不能用其旧休息天数和4列市场统计代表`t04-v2`。导出成功不表示历史训练数据充足或模型已验证。
[T13修正验收](reports/2026-11-02-t13-acceptance/README.md)披露归档重建库的报价缺口，并在同一重建库比较v1/v2及旧T04冻结统计。

### 14场胜负彩期次分析（T07）

与竞彩足球二串一分开：按期号读取14场对阵，复用T06已冻结的**纯球队模型**概率。
先抓取并导出比赛清单，再使用相应来源/联赛的可信模型；模型可以重复指定。

```bash
zucai fetch sfc --issue 26156 --matches-out inputs/26156.csv
zucai predict --matches inputs/26156.csv --model-file models/epl.pkl --out reports/26156-model
zucai report sfc --issue 26156 --batch reports/26156-model/forecast.json --max-lines 64 --out reports/26156-sfc
```

`fetch sfc` 不指定期号时取500页面当前期；`report sfc` 仅在库中恰有一期时可以省略期号。
`--db` 指定独立数据库；CSV和报告均拒绝覆盖已有文件/目录。普通 `report --batch ... --out ...` 保持原用法。
T59 起，手工抓取遇未核准的国家队编号也只将该行标为 unmatched，保存
`national_team_name_missing` 和缺表明细，整期 14 行照常归档；已知编号与名称冲突仍拒绝。
`--matches-out` 仅导出有比赛 ID 的行并记录导出/缺身份数量，例如一行缺编号时快照保留 14 行、CSV 为 13 行。

优先用已归档的比赛对照或500当前竞彩页的比赛/主客球队ID连接已有竞彩记录，再核对联赛与开球时间；
没有可靠ID对照时才按已知队名/别名、主客、联赛和时间精确匹配。赛事名称按
`data/team_aliases/sfc_leagues.json` 中已核实的对照读取。
其余以 `c500:fixtureID` 保存，报告列出 `unmatched/ambiguous`。查找期间不创建简称球队或添加别名，
不把jc模型直接套到不同来源/联赛。ID对照页只请求公开根路径，不请求其robots禁止的历史查询路径。
补齐并核实球队别名/赛程或提供对应历史数据训练模型后，重新抓期次、重新预测，保留旧报告。

报告始终有14行；缺少任一场可用概率或身份冲突时，整期覆盖与复式留空。输入齐全时用动态规划
求不超过上限的最优**完整复式**覆盖（每场选1/2/3项，注数为各场选项数之积；不研究过滤缩水票）。
覆盖概率使用跨场独立近似，仅指14/14赛果均在覆盖范围内，不是含13场奖的中奖概率或净盈利概率。
页面赔率、平均概率、混合模型不进入计算，计算不需要蒙特卡洛模拟。所有结果仍为P2，BET禁用。

来源截止是第三方页面转述，官方资格和出票窗口未核实；历史页缺截止时保留未知。
缺完整年份时，历史短日期用期号年份解释并披露 `issue_year_assumed`；涉及1月/12月或跨度超过30天则拒绝，要求补充完整日期依据。
`historical_replay` 继续标为事后重建。期次来源采集时间和原预测生成时间分别显示；
报告新生成不代表在当时已获得完整期次或在售资格。

导出 `sfc.json/report.md/report.csv/manifest.json`。JSON内含完整期次映射、引用预测批次、模型依据
与SHA256，便于离开本机后复核；后续改库不会覆盖旧版。[真实验收报告](reports/2026-11-01-t07-acceptance/README.md)
随PR进入私有GitHub。当前feeds自动归档**不包含**期次表和这些报告，尚未启用自动同步。

## 目录结构

```
src/zucai/          Python 包
  cli.py            命令行入口（子命令：fetch / features / train / predict / report）
  db.py             SQLite 连接与建表
  models.py         SQLAlchemy 表定义
  sources/          各数据源抓取器（sporttery、c500 ...）
  features/         特征工程
  predict/          模型：dixon_coles、gbdt ...
  report/           预测结果输出（markdown / csv）
tests/              pytest，抓取器测试只用 data/fixtures 里的离线样本
data/raw/           抓取落盘的原始响应（不入库，.gitignore）
data/fixtures/      提交到仓库的小样本，供测试使用
docs/               架构、数据源说明、任务单
```

## 协作方式

- 架构与任务单由 Claude（本地）维护在 `docs/` 下。
- 具体实现由 Codex 云端按 `docs/tasks/` 中的任务单逐个完成，每个任务一个 PR。
- Codex 的工作约定见 [AGENTS.md](AGENTS.md)。

欧国联使用国家队模型，训练读取库内已核验的成年男子国家队赛事，按 730 天半衰期估计。两队都要有训练记录，缺一队则说明原因并使用现有基准。仍在售的 14 场期次即使在两天之后开球，也会为其中已确认身份的欧国联比赛生成赛前记录。报告保留「P2 实验」标记，任九沿用截止前发布、至少九场有模型概率的条件。详见 [T129](docs/tasks/T129-national-team-model-all-senior-internationals.md)。

### 国家队同场见证和正式预测（T156）

用归档库的副本列出竞彩与 API-Football 中开球时间、比分一致且两侧各只有一场的成年男子国家队比赛。输出供备核球队编号使用。
已有同场编号的竞彩比赛和已被占用的接口比赛均不参加，`skipped_linked` 分别列出两侧排除的场数。

```bash
python -m zucai.national_match_links --db work/copy/feeds.db > national-witnesses.json
```

逐队批准后，由获批的 `scoped-reconcile` 班把适用赛事里的历史改挂到规范球队，并按准确开球时间及主客身份补同场关系。
成年男子国家队批准条目可用 `other_jc_names` 列出所有者批准的其他竞彩写法。在赛事清单内精确命中时，按规范名复用或新建球队行。
进球定价用已核实的接口赛事计算该场，批次附件标记尚未对上的赛事口径。日报只在官方在售名单仍有未接历史的球队时提示队名。

### 新旧欧国联模型离线对照（T129）

在已套用获批球队关联的孤立数据库副本上运行。逐个北京时间比赛日截断已知赛果，用原欧国联模型和新国家队模型计算同场胜平负。结果写入新的输出目录。

```bash
python -m zucai.predict.national_replay --db work/feeds.db \
  --since 2022-06-01 --through 2026-11-30 --out work/t129-replay
```

逐场结果保存训练截点和排除原因。固定验收期按月份整块重抽样 2,000 次，比较每场 Log Loss 差。历史冻结版本保留原有记录。
