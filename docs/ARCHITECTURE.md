# 架构说明

## T185 最终版输入体检

`predict.goal_pricing.health_check` 是独立的离线只读检查工具，不进入每天的采集、预测或发布流程。
以还原好的冻结数据库及旁边的回执和审计为输入，从批次 `forecast.json` 取目标和截点。
采集与挂接直接查库，训练和目标走最终版输入读取函数，按年份、队次分列。输出目录只写 `health.json` 与 `health.md`。
时间或市场字段越界时先写报告再以非零码退出。加 `--paths` 才分别拟合每日与回放路径，`--compare` 只读两份结果，不重新拟合。
第 9 项「手写名单与积分榜」（T213，`predict.goal_pricing.manual_lists`，JSON 键 `hand_lists`）列出按队名对的三份手写名单
（官方调整、美职分区名单、中立场表）里对不上的条目，以及积分榜哪一季从哪一场停表、恢复没有、哪一季没成过表。
有要处理的就在报告最上面加粗写出条数；退出码不变，仍只看红线。建表和这一项共用同一次 `TableCensus`，不另建一遍积分表。

## T68 获批新赛事的离线身份处理（2026-11-15）

`apif_scoped_reconcile` 只接受 T68 已核验的新路线、正式表中 `approved` 且带 `binding_scope` 的条目。
逐联赛核验数字编号、规范身份唯一性、范围和时间后，先同时投影双方，再复用严格的竞彩关联检查。
旧 `apif_reconcile`、每日调度与采集开关不变；不传播到其他赛事，不改 match_id、比分、可知时间或预测。
主客反向、多候选、已占用关系留待核，不按比分选一场；再次执行仍检查这些关系以及后来出现的竞彩行。
临时球队已有技术数据或身份快照外键引用时保守阻断，须专项核对，不能只改比赛表留下不一致的附件。
身份审计在 `state/audit/apif_scoped_identity_merges.csv`，关联审计沿用 `jc_relink.csv`，失败恢复审计并回滚数据库。
线上入口：Actions 手动触发 `operation=reconcile` 且 `leagues` 非空时运行 `cloud_feeds scoped-reconcile`（恢复→合并→试恢复技术分片→导出→发布）；
清单只记 `operation/status/run_id/leagues/各计数`，明细留在上述两个审计 CSV，且该记录不进入每日状态，不替换原有各来源记录。
规范身份创建的线上入口同型：`operation=reconcile` 且 `options={"canonical_approvals": true}` 时运行 `cloud_feeds canonical-apply`，
读取 `data/identity_reviews/t68-canonical-approvals.json`（空清单为安全空操作）；清单只记 `operation/status/run_id/created/already_applied/decisions`，
明细在 `state/audit/jc_canonical_identities.csv`，同样不进入每日状态、不替换原有各来源记录。

`identity_canonical plan/apply` 是单独的审批入口。plan 读取全部已核验路线的官方数字证据，输出待审决定；
apply 只接受与固定归档一致、逐编号审查且经所有者批准的决定，并再次核对当前库完整球队与比赛身份。
名字或别名相撞不能用创建操作绕过已有身份核对；未知类别、类别冲突、未来批准时间等均拒绝。
创建前还要求批准引用的原件与 sidecar 已完整恢复到数据库旁，且属于 feeds 导出白名单；缺文件或哈希不符即停止。
它只新建 Team 与唯一 `jc:team:<官方编号>` 标识，不修改比赛、正式 APIF 表或采集权限。
同一入口另接受 `link_decisions`（动作 `link_existing_identity`）：官方比赛见证判定官方球队与库内既有球队是同一家俱乐部时，
保留既有行（改用官方中文名，原名与 `jc:team:<官方编号>` 记为别名），把只带竞彩比赛的同名行并入后删除；所有引用球队的列一并改指，
任何约束被破坏则整笔回滚。表结构不变；回执仍写 `state/audit/jc_canonical_identities.csv`，`decision_json` 里带动作、被并入行编号与见证。
读归档时，被并入的旧编号按已认证的回执换算成保留行编号，所以更早的库快照不会被当成身份冲突；回执缺失或与当前球队表矛盾即拒绝。
同一入口还接受 `provider_only_decisions`（动作 `create_provider_identity`，模块 `zucai.identity_provider_only`）：
竞彩从未开售、因而没有官方编号的来源球队（预备队），由所有者逐队批准后新建规范球队行。执行时按当前归档重算：
该编号在当前赛季名单内、没有任何获批绑定、不是任何官方球队的见证编号；本赛事每支官方球队都已有确定的见证编号；
它的每一场比赛，对手在三小时内都没有竞彩官方比赛（否则它就是那场官方比赛的另一方）；接口给它的每个队名都带预备队标记
（Jong、Castilla、Reserve；`II`、`B` 不算）；中文名未被占用。任何一条不成立即整批停止、不写入。
它只新建 Team 行，不移动比赛、不改别名表；表结构不变，回执写 `state/audit/apif_provider_only_identities.csv`
（赛事编号、接口球队编号、项目编号、规范名、创建 UTC、完整批准决定），沿用 feeds 白名单导出恢复。

数据模型无新增表；审批回执 `state/audit/jc_canonical_identities.csv` 记录官方编号、项目编号、规范名、
实际创建 UTC 和完整批准决定（原件路径/哈希/位置、类别、批准人/时间、审查链接）。沿用 feeds 白名单导出恢复。
归档读取器先校验回执清单哈希、原始数字编号/主客位置和当前身份一致性，再识别新建的规范身份；
后来新增的竞彩观察不使原始批准失效，矛盾身份仍阻断。不把今天核准的身份写成过去赛前已经可知。

每日开启检查对缺少或无效 `current_season` 返回 `blocked/current_season_not_configured`，
分母为 null，避免把完整历史误称当前赛季，也不猜测当前年份。候选路线及其他模式仍不获得 import 开启资格。

## T63 截点内赛果择源与可审计证据

`data/model/apif_history_training.json` 在 T60 两联赛外，显式列入既有15联赛的 APIF 来源和其中9联赛的 FDORG。
新范围标 `availability_policy=actual_capture`，不改变求解器数值参数、来源优先级或 P2 gate。
新来源版本的 `read_history` 保留全体原始结果行；`DixonColes.fit` 和逐折训练共用
`select_training_history(frame, as_of)`，先验证身份、可知时间，再按 `jc > fd > fdorg > apif` 取代表。
后到的高优先级行不会提前删除过去可用的低优先级行。评估标签按评价结束截点选唯一实体，训练仍用各折独立截点。

新增两张可选证明表，原 `matches/results/teams` 格式不变：

| 表 / 归档 | 保存内容与约束 |
| --- | --- |
| `result_source_identities` / `state/result_source_identities.jsonl` | 来源、联赛、同向规范球队 ID、两侧精确供应商绑定、开球及真实 `verified_utc`；要求每边唯一正整数绑定且全局不重复。当前快照再次核验不改首次时间；换绑后旧证明失活，重新核验追加版本。 |
| `result_source_links` / `state/result_source_links.jsonl` | APIF→JC/FD/FDORG 或 FDORG→JC/FD 的完整身份快照与真实 `verified_utc`；同联赛同向主客、开球差≤3小时；整个关联组件每来源最多一个比赛 ID。 |

record/load/export/restore 均校验引用与组件唯一性。旧快照缺文件合法，训练只读时不建表；
旧档恢复清除工作目录中较晚的证明与审计状态，manifest 白名单/SHA/行数校验覆盖新文件。
新增来源参与的无时标 `counterpart_id` 不作为历史链接证据；有时标关系只在 `verified_utc < as_of` 后生效。
旧 FD/JC、韩职/澳超及非 T63 范围的 legacy 关联保留明确兼容政策，不能据此为新增来源补造历史证明。

`source_eligible_history` 只生成内存视图，不改库中旧时间。新增源的有效时间至少为当前比分可知界和身份证明时刻的最大值；
旧 `assumed` 只允许用不早于原时间的真实 `result_checked_utc` 作保守界，原标记仍为 assumed。
缺身份证明、缺实际观察、replayed 或未核准数字身份均不能训练。仅新增源互相比分冲突时隔离；
存在既有 JC/FD 时保留其既有优先选择并记录审计，不按新来源改写旧比分。

APIF 的 T63 导入路径即使存在旧来源同场行，也保存独立 APIF 比分。新的捕获/修正和身份/关联证明
以实际导入核验时刻为下限，旧响应 sidecar 时间只保留为捕获证据，不能倒填今日才确认的映射。
`source_result_reconcile` 在每日采集后核对当前存量身份与关系，只写证明表；未结算锚可以连接实体但不是赛果。
`source_results_audit` 只读输出比分/开球冲突及身份未核实的待处理行，绝不写训练取舍或数据库；
一致和缺配对保留汇总计数，`comparison_rows` 为完整比较分母，`rows` 为 CSV 数据行数。
T66 的单边占位 APIF→FD 关系仅作完整数据库校验后的旧代表证据，不能产生 T63 双边规范身份证明。

`source_result_quarantine` 另处理新增 APIF 与旧 FD 的未核实身份重叠：完整库中双向候选唯一、
无其他声明或核验关系、同向恰一队 ID 相同，且 FD 另一队没有该联赛 APIF 绑定时，只列为疑问。
两行均已在拟合截点前可知才排除新增 APIF，保留既有 FD；FD 尚不可知时不提前排除 APIF。
不建同场证明、不改球队/赛果/时间；绑定冲突、反向、多候选和无完整库证据仍由原保护拒绝。
训练 JSON 的 `source_identity_exclusions` 与审计 `unverified_fd_identity_overlap` 明列这些行。
七个旧规版本与欧战 legacy 路径不使用该排除逻辑。

技术索引的同场多行只按当前有效 `ResultSourceLink` 组件识别；新索引仍按 JC/FD/FDORG/APIF
优先级选一个目标，既有索引目标保持。组件内供应商 fixture ID、完整图占用和反向/共享球队
仍须一致。赛前阵容用实际截止已生效的证明追溯竞彩在售资格，不补旧 counterpart。
既有 FD 统计关联同样验证完整证明组件并保留原 JC 目标；恢复先加载赛果关联证明，再验证 FD 统计关联。
实验统计历史、伤停和单独的市场比较也读取有效证明。历史标签按模型截止选代表，统计/伤停特征
按每次 `build` 的实际赛前截止重新取得只读视图，证明等于或晚于截止均不启用；不能用模型总截止
的较晚证明替早期样本合并身份。无显式截止的旧离线实验历史入口保守不启用新增证明。
市场关联只用于拟合完成后的比较，不进入球队模型。

七个旧规可用联赛保留完整原 `params.json` 条目。`read_history` 默认对 T63 的纯 `fd,jc` 输入和欧战池
采用原读取/去重语义；`source_selection="cutoff"` 可显式选择新语义。欧战池保留原优先级/可知时间规则；付费赛果先于竞彩到达时会更早使用付费行，竞彩到达后替换代表且不重复计数。静态归档相同不等于所有到达顺序下语料不变。
原七联赛拟合/预测须在相同归档、截点与 main 独立进程逐项比较，不能仅以参数未改声称不变。

欧战原物化去重之后，只有触及当前语料的有效 `ResultSourceLink` 才启用额外的时标兼容选择：
新关系须在 `verified_utc < as_of` 后生效，原已验证 counterpart 边只帮助新关系找到原物化代表，
包括已被旧 JC 代表替代的 FD 锚。未结算锚不作为赛果，失效快照不授权去重。
该兼容分支不对旧欧战行施加新增身份或 assumed 门禁，保留原比分优先级；无相关新证明时原路径不变。

`predict.model_definitions` 用固定七字段生成稳定 `model_definition_id`，与每日模型 SHA `model_version` 分开。
旧七联赛与固化的原方法定义及实际模型训练来源相符时标“可用（旧规，考核中）”；八个原实验联赛直接使用新来源，
七个旧联赛的新来源候选也始终标“实验”。旧 gate 仍供历史参考，不用于自动恢复候选资格或自动撤销原定义资格；
原有模型适用性、未知球队及非重放等检查继续执行。完整批准登记和前瞻计数留给 T67。

`cloud_predict` 先按原子归档流程冻结主批。Actions 按 T88 发布并确认主批后，
再由 `source_version_training` 在实验阶段以原截点训练七个候选。
`source_version_archive` 保存 `models/{run_id}/*.source-expanded.pkl`、训练 JSON、候选参数及每个主批旁的
完整 `source_versions.json`，校验同 ID/同截点、定义、模型哈希与失败排除记录；候选失败不改变主批或 LATEST。
主运行清单另存 `source_version_status`：complete/partial/failed、失败阶段、固定原因码、异常类别、
失败联赛、是否实际冻结候选附件和记录 UTC。恢复时验证状态与附件一致；日报及运行摘要显示，
不公布原始异常文本。外层训练/预测/冻结失败仅记录状态，不生成伪候选；主批文件逐字节保留。
`forecast_publication` 为候选文件单独核对远端 path/SHA 和推送后时间，attached 时间不等于 published。

新批次顶层 `model_definition_schema=1` 要求模型及每条预测完整携带 definition、variant 和 paper 标记，
下游评分透传父批次格式，纸面 A–F 按版本资格入票；14场另验证有效主批、模型与逐场定义一致性，
保留八个原实验联赛主版本的概率及组合诊断，七个并行候选不能替代旧主版；八个原实验联赛的诊断展示不以纸面资格为门禁。
七个旧规主版仍须匹配固定完整方法定义及原资格；同为 `fd,jc` 的手工选参或方法变更不能冒用旧主版。
候选或漏标记录不能退回旧格式。
已冻结的旧格式继续兼容读取，不重写原预测或账本。

七个桥接 route 的 import 模式不等于权限开放：regular season 只读 `result_seasons_available` 的核准年，
date 解析另需 `result_daily_verified=true`，并逐行检查返回的赛季。两个配置和 daily/backfill 开关仍须审查者核准。
identity-only 客户端继续提供旧身份索引，不获得赛果下载权。

## T66 FD 导入校验与补采

`fd_stats_links` 的原身份、别名和原始 counterpart 证据保持不变。赛果导入将空的竞彩
counterpart 补为同一 `provider_fixture_id` 时，校验认可该一致状态；不同FD键、其他来源、
原fdorg被替换、反向、共享球队、窗口外或多候选继续拒绝。同一FD键存在其他直接行或其他声明时也拒绝。
已有proof时，统计解析不得因出现精确counterpart而走旧路径提前返回；新原件观察按原规则追加，
`store_rows` 与 `check_stats` 对有proof的技术行始终核验捕获时刻、SHA和位置。
没有proof的既有fd/counterpart归档保持兼容，不新增数据库表。

迟到FD与现存APIF行的同场关系保存在原APIF行的 `counterpart_id`，不修改原球队ID、比分、半场比分或可知时间。
只接受同联赛三小时内、双方方向一致且候选双向唯一的关系：两方规范球队相同，或APIF恰有一方为未绑定的
`apif:team:<id>`、另一方规范球队同向相同。后一种只是这场比赛的证据，不把未知球队注册成全局别名。
主客反向、另一个已知对手、重复候选、既有冲突声明继续拒绝；双方都未知不建立关系。
欧战读取仍按 `jc > fd > fdorg > apif` 选择一条代表，未证明的重叠仍走原拒绝守卫。
导出/恢复重新核验新增APIF到FD关系，防止篡改身份后继续使用已保存指针。
已知方的供应商绑定须在全部球队中唯一；占位方若后来有明确绑定，不得与FD对侧矛盾。
训练读取先在完整数据库中核验这些关系，再筛取完赛代表，不能因只看有赛果行而漏掉未完赛的竞争候选。

`fd_due` 按周一开始的UTC自然周判断，本周还没有成功证据就在首个实际运行班次采集，失败则后续班次补采。
成功限定为非空、全部已核验联赛的文件下载并导入完成，没有整联赛失败；单行拒收或疑似重复不影响回执。
成功后保存 `state/fd_collection.json`，
字段为 `version=1` 与 `last_successful_run_started_utc`；它不是文件捕获时刻，也不表示预测有效。
整联赛失败不推进、不擦除原成功状态；行级partial仍保留审计警告；其他来源失败不否定FD文件批次完成。
写下载回执前，把有技术统计的联赛文件按联赛、赛季和原件 SHA256 生成的日常进度键，写入已有
`state/stats_backfill_cursor/meta.json` 的 `metadata.fd_weekly_keys`。本周有下载回执且每个键的
`outcome` 都为 `ok`，后续班次才跳过下载。同内容的文件可复用已有成功进度，单行拒收不触发重下。
还缺成功进度就按原范围再采英国站。未记文件键的旧回执沿用原有周界，周一到期时换入新清单。
跨年也按 UTC 周一边界计算。
该可选文件进入feeds白名单与SHA，导出/恢复严格核验字段、UTC时间及不得晚于归档创建时刻；
恢复不含此文件的旧快照会移除较新的本地回执，避免上次未发布的成功状态抑制补采。
独立调度判断遇无效或未来回执会要求重试；档案本身有坏回执时仍拒绝恢复，不能绕过档案完整性。

已有FD统计复用步骤覆盖正常apis的早、晚班，仍只读取本班raw目录；无目录即不执行，体育请求为零。
该步骤使用 `<run>-<attempt>-fd` 批次名，避免晚班API统计与FD统计先后发布时冲突覆盖同名校验附件。
晚班API端点、预算、模型和来源范围不变。
正常完整成功后该FD复用每周只运行一次；失败班次已下载的部分原件仍保留并复用，重试可能增加附件。
工作目录每次新建，feeds恢复不恢复原raw目录，因此本周跳过FD采集的班次没有FD原件可再次打包。

## T65 真实目录校验与待审对照

API-Football 的单个赛季日期字符串格式错误、日期年超出固定 1900–2100 范围或起止倒置，
仅将该赛季两端日期置空；`warnings` 保存赛事 ID、赛季年份、原值和原因，并汇总到运行摘要。
赛事/年份及权限语义保留，日期警告不会把 `access=unverified` 变成已授权。
同赛事重复年份保留一个 `status=conflict/access=conflict` 占位，日期与覆盖率不任选一条；
警告保存全部 `original_records`、`raw_sha256`、`raw_path` 与 `record_pointers`。
每条原记录仍先做完整结构校验，缺字段、错误数据类型、重复赛事 ID 及非 JSON 继续整份拒收。
`raw_season_count` 与规范化年份数分列；冲突年份不作可读赛季，回填规划的 `excluded` 明列排除原因，
显式指定这些年份也不能绕过排除。其他年份和赛事正常解析。

竞彩严格识别真实零页（页数、页号、页大小、结果数均为零、空比赛数组、合法 `leagueList`），
同时兼容旧离线样本。官方字典独立保存为 `state/catalogue/<run>/jc-leagues.json`，
逐项记录 ID、简称、全称与首次观察运行、日期、捕获 UTC、原件路径和 SHA；跨页字典冲突拒绝。
该文件纳入 feeds 路径白名单及 SHA 导出/恢复，不新增数据库表，也不导入比赛或比分。

`catalogue_replay` 调用与线上相同的分页验证、字典聚合和总表对照。
写入前验证原运行摘要、12 月窗口、完整日期/分页、URL 参数、HTTP 状态、捕获时刻、原件 SHA 及重复身份。
只能新建运行目录，保留原捕获时间，另记 `replayed_utc`、源运行与源摘要 SHA；
`requests=0` 与 `replayed_pages` 分列，不改源目录、数据库或 `latest.json`。

90 行注册表增加 `official_catalogue` 与 `api_catalogue_proposal`，包含手工明确对照、
目录字段、查找名称、原件证据及双方场数/日期口径。官方 `proposed_status=verified` 只是
实现者的待审提案，`status=candidate/review_status=pending` 不授予任何下载权限。
`catalogue_mappings` 只按明确 ID 核对完整官方名称，名称改变或语义歧义列为待决定，
没有观察到比赛单独披露；保留旧简称核对以便比较。升降级、赛事改制及泛化名称不自动拆分。
API 候选路由 `daily=false/backfill=false/seasons_available=[]`，
`catalogue_seasons` 只是原件列出的年份。
PR #135 的 2026-11-14 审查逐 ID 核准了其中 62 个 provider 身份（审查文字写 60，明细实际 62），
按所有者合并 PR #136 后的任务修订，仅 `backfill=true`、`daily=false`；
账号权限仍为 `access_status=unverified/seasons_available=[]`。
40/62/71/850/916 仍是禁用候选。明确一对一的总表映射随审查转核准，时期或多 ID 归属歧义继续候选，
官方14类所有者待决定事项不被 provider 身份核准替代。
导入路由的 `config.league` 使用固定中文项目名，同一 provider 的 import 路由不得重名；
官方泛称「国际赛」「杯赛」「世预赛」只作对照，不覆盖项目细分的赛事名。
`daily_provider_config()` 统一供日期导入及候选别名生成使用，保留原11个普通每日路由及欧国联特殊日期行为；
历史导入仍取完整核准范围。新路由不因出现在日期原件中而进入数据库、拒收审计或候选队列，
也不会因新赛事的拒收状态抑制旧赛事候选。不同原件仍保存各自真实 SHA，不抹除来源差异。
T68 后续逐赛事完成球队绑定并开启每日采集，本单不执行真实回填。

## T68 目录开球时刻证据

`jc_catalogue_kickoffs.plan_kickoffs` 逐页重验固定 JC 目录的哈希、分页、日期覆盖和编号，
以已核准新路线的精确赛事名对应官方字典 ID，再加泛称39/73/76；不建立泛称赛事关联。
`collect_kickoffs` 只接受手动自托管 Actions，先验证最早历史先导，随后按显式预算续取。先导首个失败即停；全量连续3次非成功即停，成功重置计数。
原件复用 `SportteryResults._head_time` 校验竞彩 ID、双方体彩 ID、北京日期；明确的午夜时间及赛前捕获时间有效。
缺日期内时刻、坏哈希、错误来源、冲突响应不得成为成功游标。现有数据库时刻不替代独立来源身份核对。

原件、同名 sidecar、计划和结果分别保存为 `state/catalogue/<run>/jc-heads/<id>.json(.meta.json)`、
`jc-kickoff-plan.json`、`jc-kickoffs.json`，进入 feeds manifest 白名单；恢复后再次核验成功原件才能跳过请求。
请求、失败、尚未请求、已有证据跳过分别计数；保存真实捕获时间。未新增数据库表、未改比赛或模型输入。
已有calculator赛程原件、互相冲突的head原件按内容哈希归档并恢复，不能让恢复丢失旧冲突。
限定的同JC ID库内时刻另存manifest/表/别名来源快照：`source`与`result_provider`均须为jc，
目录双方数字ID、精确规范名的唯一归属、赛事及北京日期逐项核对。快照按内容去重，记录真实核验时刻，
不将结果核对时间称为raw捕获时间，不据此批准任何新球队绑定。
首次保存后仅重验固定快照，不再随当前库或manifest变化新增快照；无旧缓存时最多新增一份core和一份manifest。
按当前固定输入，比赛表、球队表、别名及manifest合计21,386,943字节；后续批次新增数据库快照为0。
已有多个旧缓存保留且全部参与冲突检查，新增缺项走官方head。
`collection["jc-kickoffs"]`仅含计数、停止原因、明细路径及SHA；明细保存在本次目录。下一次正常sync/apis
不继承这个历史probe状态，仍保留其它provider摘要，避免旧partial一直影响日报。

### T95 欧罗巴与欧协联

补开球时刻的计划为欧罗巴（APIF 3、竞彩目录 70）和欧协联（APIF 848、竞彩目录 1033103）
分别核对原有 APIF 导入登记及官方字典。旧赛事依据是
[`data/api_football/leagues.json`](../data/api_football/leagues.json) 和 [T20 实测](DATA_SOURCES.md#t20-欧罗巴与欧协联访问实测北京时间-2026-11-03)。
T65 的 62 条路线维持原 #135 核查，泛称 39、73、76 沿用原规则。
手动 `jc-kickoffs` 可传 `--leagues 3,848` 定向探测，计划按范围核对先导，预算、1 秒限速、冲突留底、
原件 sidecar 及成功跳过规则沿用。未传范围时检查原目录及这两个赛事。

`identity_binding --leagues 3 848` 读取与其他路线相同的官方开球原件、完整竞争窗口、主客方向、比分及类别证据。
两项赛事已有一线队类别批准。缺时刻、多个候选或主客反向时，相关提案继续待核。
`identity_canonical plan --codes 3,848` 列出新建或关联既有身份的结论。经所有者批准并
`canonical-apply` 后，带范围的获批别名经 `scoped-reconcile --leagues 3,848`
合并存量 APIF 比赛身份，核对同场竞彩关联。该入口按赛事和批准范围投影主客队，保留比赛 ID、赛果和可知时间。
不带范围的旧别名仍执行原有合并逻辑。

### T99 欧战球队国家证据

`team-countries` 仅由手动 GitHub 托管 Actions 调用。沿用 API-Football 的限速、配额和安全归档通道，
按欧洲赛事赛季起始年分别请求 3、848 的 `/teams`，每项尝试一次。响应必须与请求赛事、赛季相符并完整单页。
原件、HTTP 元数据和索引进入 `state/catalogue/<运行编号>/apif-team-countries/`，其路径和哈希加入 feeds manifest。
探测只追加证据和记录请求配额，跳过比赛库恢复与导出。分页不全、请求失败及有效 HTTP 原件均在运行摘要可查。

跨国俱乐部的建档计划和 `canonical-apply` 共用球队国家读取器。它校验 feeds manifest 中的探测索引、
球队列表原件和 HTTP 元数据，再核对端点、赛事、赛季、单页完整性及采集时刻。列表是后来追加的证据，
允许晚于比赛快照生成，采集时刻不得晚于本次判断。输出按唯一见证的接口球队编号附上
`response[].team.country` 的原件路径、SHA-256、字段位置和采集时间。
国家缺失、为空、冲突或完整原件不可核实，均保持待核。国家确定后逐队列明同国或联赛国家未知的未核验球队。
跨国联赛尚未获批的 `fdorg:team:<编号>` 占位球队仍拦截。国内联赛及国家队沿用原有判定。
批准文件沿用现有格式。运行时按当前归档重算，结论为新建且其余审批校验通过才创建。

## T68 严格身份提案与范围约束

`identity_binding` 是独立离线入口，不接收密钥，不打开比赛库，只写不存在的新输出目录。
`identity_binding_archive` 从固定 feeds manifest 验证核心表、目录与全部 APIF 原件，
可另读已有 FD CSV/sidecar；这些辅助文件单独记录来源，不能冒称来自目录归档。
未完赛、被拒收及缺时刻的原始竞争行仍参与完整性和唯一性检查。

先在三小时竞争窗口内检查双向唯一，再核对准确开球时间、主客、90分钟比分、唯一规范目标和明确身份类别。
正式批准条目可作锚，数据库占用及旧候选只可否决，不能创造授权；名称相似度与比分均不消歧。
提案按层记录稳定 ID、实际使用的依赖、原件路径/SHA/指针与原捕获时间。可重复输出使用固定归档的观测时标，
实际执行时间另存验收记录，不回填采集时间。被否或矛盾证据不能留下生效候选，依赖候选同步撤下。
新增候选仍为 `proposed`，写进输出 `apif.json` 不使导入器获得新身份。

竞彩身份键为 `jc-team:<官方数字编号>`，数据库身份为 `project-team:<项目编号>`；图中的
`canonical_team_id` 不是数据库ID，真实数据库目标另存 `project_team_id`。只有同一竞彩比赛编号、同向官方双方编号
与同一清单核验过的当前比赛/球队/赛果行一致，才认定既有项目身份；归档旧快照只提供时刻。
编号见证取归档中全部已存竞彩场次，包括泛称及本次提案范围外赛事；后者不因此获得赛事关联授权。
对不上既有项目身份时输出创建提案，名称只展示，不参与身份选择。

`data/identity_categories.json` 按赛事登记类别及依据，初始条目全部待审。经审查和所有者核准的赛事类别才是默认值；
预备队、青年队和冲突身份仍逐个核对。逐队类别/标签例外登记在 `data/identity_reviews/t68-team-categories.json`，初始为空。
核准例外同时限定赛事、官方球队编号、接口球队编号、类别和精确标签，并校验依据哈希与所有者批准时间；不授权绑定。
全部保留的官方名称、当场名称与接口名称只能提供否决证据。
没有独立编号对手锚时，至少需要一场非平局见证，并记录所有一致见证；比分不能从多个竞争场次中挑出一个。
自身或必需依赖仍缺类别/创建审批的，证据标为 `conditional_verified`，依赖缺口逐层传递并保留根因；
`strict_verified` 也只是工具的证据分类，不代替PR批准。两种情况下新增候选的 `status` 都仍是 `proposed`。

`official_register.json` 每个赛事和官方球队编号一行，包含提案、具体未提案理由、全部时间/方向候选与原件定位。
`owner-review.md` 是中文索引，赛事页先给四列汇总，再链接 `owner-review/<赛事>-<官方队号>.md` 的完整证据。
`owner-review.html` 是轻量索引，链接同目录单队页；`existing_identity_duplicates.json` 另列共享数字编号的身份冲突，不能自动合并。
旧候选队列按原字典保留，包括其历史状态字段；旧候选及其新增待审复核均不能充当正式授权。

旧 `state/alias_candidates/apif.json` 按 manifest SHA 读取并保留；显式 `--previous-candidates`
用于独立第二遍回放，不覆盖首轮证据。`diagnostic_matches` 与 `new_competition_diagnostic`
省略部分授权检查，只检验图匹配与已知答案，不能复制成正式别名。

T68 新条目的 `binding_scope` 显式限定赛事与球队类别，并可给出包含端点的 `start_utc/end_utc`。
范围校验不改变无该字段的既有批准条目。正式别名仍须经 PR 核准；跨赛事传播不允许越过新批准范围，
临时身份合并沿用现有 reconcile/relink-jc，冻结预测和历史模型文件不回写。本模块不新增数据库表。

### T119 同源数字编号的合并前核验

旧式数字编号新增跨赛事沿用时，普通合并和杯赛别名桥共用 `apif_identity_guard`。国内赛事须与原获批球队的
国内赛事同国，国内来源沿用到洲际赛事按目标足联的成员协会核验。只有洲际来源时，须与目标洲际赛事属于同一足联。
登记缺失或俱乐部与国家队类别跨用时暂不沿用。赛事归属依据 `data/league_map.json`，足联成员依据
`data/football_confederations.json`。别名桥继续使用库内已有的同赛事绑定，`binding_scope` 继续按原批准范围校验。

`data/api_football/identity_exclusions.json` 可以按赛事和接口队号排除整个范围，也可列出特定 `apif:<比赛号>`。
普通合并、范围合并和每次采集应用同一份排除清单。批准或证据字段不完整时停止，初始清单没有待执行决定。
被挡记录在 `state/audit/apif_identity_guard.csv`（FDORG 的地理分支对应 `fdorg_identity_guard.csv`）附赛事、
编号、规范目标、原因和场次，合并回执列出总数。已归位的历史保留原样。

`python -m zucai.sources.apif_premerge_check` 读取离线归档中的接口赛程原件及 sidecar，输出待核线索与覆盖情况。
检查赛事地理、淘汰后再出场、同轮对手、44 小时间隔与常用主场城市。缺少回合、点球或场地证据时保留不确定性，
输出仅供逐场复核，正式身份仍经既有批准流程。

### T117 每日接口身份冲突与待补日期

杯赛别名桥和普通合并按库内精确队名与别名核对身份。名称不同但唯一解析到同一球队时使用库内现名，
不同球队、无法解析或歧义时仍报冲突。T119 地理防线、已获批绑定范围及单场排除同时生效。
按日期导入时，冲突只阻断受影响赛事在冲突 UTC 日期的比赛。FDORG 的多日原件按冲突队号找出受影响日期，
其余日期与赛事照常入库。已隔离的日期不会为相邻场次提供身份见证，挡下的赛事原件不作为别名候选证据。
日报和采集摘要标出来源、日期、赛事、接口队号和发生分歧的名称。其它导入错误展示脱敏后至多 120 个字符。

`state/api_missed_dates.json` 随 feeds 清单校验和恢复，按来源与 UTC 日期保留未成功导入的观察。
普通回看范围滚过该日后，日报顶部持续提示，直到同来源再次覆盖该日并完整导入。清单为空时省略该文件及提示。
定时班次和手动 `daily` 使用当前的 3 天参数，APIF 请求当天及前两日，FDORG 保留其前后日期窗口。
手动 `operation=apis` 可设 `days=0–14`，用于明确补采旧日期。`0` 跳过 APIF 日期请求，保留 FDORG 当天窗口。
待补清单本身不发起请求。

## T68 跨日来源隔离与人工决定

新隔离沿用 T63 的新增来源政策：`actual_result_leagues()` 中的15个赛事，APIF15项、FDORG9项，
仍须属于原 `apif_history_sources()` 且通过双方在同一截点的可知性筛选。韩职/澳超原政策与 legacy 路径不扩大时标范围，
新赛事也不因此取得训练资格。普通三小时关联和原单未知 FD 保护保留。

`pending_fd_identity_overlaps` 另枚举同赛事、同向规范双方 ID、相差不超过36小时的跨来源风险。
不以比分挑选或确认同场，候选保留到训练截点；只有该截点已生效且完整的关系组件才能免除已连接实体的重复风险。
隔离在选择来源代表之前进行，避免 FD 已被 JC 代表替代后漏掉待核接口行。
与可靠旧 JC/FD 重叠时暂缓新增来源；只有两个新增付费来源而未核准关系时，两条均暂缓。

`data/identity_reviews/t68-cross-day.json` 是最小人工决定清单，当前 `decisions=[]`。
仅处理指定的跨日成对 ID（大于3小时、不超过36小时），每项保存完整当前快照、原件路径/SHA/观察时间、
批准人、批准时间与本仓库 PR 引用。字段校验不代替实际 PR 审查。
正常 `sync/apis` 在采集、关联核对后且审计/导出前调用应用入口；`cross_day_decisions apply` 也可用于副本验收。
应用用程序实际当前时间写 `state/t68_cross_day_receipts.json`，
保留批准条目哈希和核验原件内容，不提供回填应用时间参数，不改比赛、结果、球队或 T63 关系表。
训练只使用当前快照和清单仍匹配、批准及实际应用均早于截点的回执。
`same_match` 在隔离层按原来源优先级只选一次；两个新增来源比分矛盾仍暂缓。
`different_match` 只放行指定对，不豁免其它未决重叠。未来、损坏或失效回执不能成为历史授权。
回执是可选的 manifest 哈希文件，旧归档仍可恢复，恢复旧档会清理目标目录残留的新回执；不新增数据库表。

每日赛果审计只将纯临时身份按赛事汇总，分别记录临时球队数、不同 APIF 比赛数和比较行数。
临时身份伴随关系断裂、反向、时间、比分、多候选或其它身份证据冲突时，仍保留逐场明细和 `risk_reasons`。
摘要保留完整比较分母、聚合前行数与聚合计数，不把报告缩短解释为问题已经解决。
竞彩只保存外部 FD/APIF/FDORG 编号而没有独立来源比赛的合法用法另计 `non_entity_source_references`；
不以缺少该 Match 行判断链，不据此提供同场豁免；竞争引用和真实的实体断指针仍逐场待核。

失效状态逐决定/逐对写入 `state/audit/apif_cross_day_decisions.csv`，并进入 `source_results_audit` 摘要。
快照变化的条目保持停用，不阻塞另一条有效批准；移除/修改登记后旧回执仍保留，不能改写应用时间。
原件只允许登记目录内的相对路径，拒绝越界、符号链接、缺失、超限和哈希错误。

## T68 采集状态与每日开启检查

`RequestBudget` 在发请求及预留 APIF 每日额度之前检查本批上限，使用专用 `DeferredRequestBudget`。
本范围实际请求数为0时记录 `deferred_request_budget`，进入 `deferred_scopes`，不写成功游标；
已经取过部分分页后达到上限仍是不完整范围，说明中明确中途停止。真实 HTTP、配置或原件校验失败继续单列。

导入器将只有球队未绑定导致的暂缓记为 `held_unbound`，与 `suspected_duplicates`、`rejected_rows` 分开。
多候选、反向或已知身份矛盾仍是风险；不能因同时存在未绑定球队而降级。普通 Actions 采集表和日报分别展示这些数量，日报不因暂缓单独报异常，
历史回填的暂缓范围不写成功 checkpoint，批准绑定后仍可回放。
历史回填分别保存为 `collection.apif_backfill/fdorg_backfill/fd_backfill`，普通及目录回填都不覆盖每日来源键。
sync/apis 汇总当前日常状态时不计历史回填的 partial，回填本轮的失败和真实待核赛果仍使其运行 partial。
旧来源槽只有明确 `operation=backfill/catalogue-backfill` 且来源一致才分离；无标记旧值原样保留。
若旧槽与独立槽已有不同报告，以带记录SHA的 legacy 键另存，不丢记录。日报顶部和异常区共用每日视图，
没有每日证据显示“未记录”，不把旧回填记录改成成功。内部 `status_collection` 仅控制状态汇总，不裁剪完整归档。
`stats_batch.collect_batch(daily=True)` 的后续导出也使用同一每日视图；本轮 stats 错误与真实待核赛果继续影响状态，非daily入口保留原汇总语义。
候选生成只在能从原行安全确定赛事时隔离该赛事；缺少有效赛事编号则整份原件不作完整性证据。
其它赛事仍须具有完整竞争窗口，不能把坏行静默删掉后声称唯一。

`identity_daily_gate` 读取固定归档和正式别名，球队分母仍为官方12个月窗口；比赛分母为库内当季竞彩与此前暂缓/疑似接口比赛，
已核实的同场关联只算一次，目录从未入库的比赛单列说明。赛季界线验证归档 `/leagues` 原件；不能用年份猜测跨年赛季。
当季重放、最近30个完整北京时间日（或有真实分母的等量样本）、风险逐项处置、二次0新增、导出恢复证据分别检查。
12完整月的固定目录与最近30日的官方窗口独立核对：后者可通过 `recent_replay.official_originals`
提供逐日官方原件及 sidecar，复用已有URL、分页、字典、比赛和球队ID校验；不扩写旧12月窗口。
`results.official_match_ids` 必须覆盖实际近期官方分母，缺任一天仍不充分。
此前暂缓 ID 不与当前原件求交而消失；只有已核验原件能证明它属于别季时才单列排除。
`current_season_replay.held_explanations` 可保存逐ID的原件哈希与说明，但 `still_held` 仍阻止就绪，不能当已解决。
辅助证据以路径/SHA绑定同一归档和截止；空分母、缺证据及当前未绑定球队不能被算作100%或可开。
输出是归档外的新文件，不写赛事注册表；`ready_for_review` 只是提交审查的材料，真实日常权限与连续三次运行仍由审查者确认。

## T61 目录、核准映射与历史下载

`league_registry.py` 读取 `data/league_map.json`：90个总表行与原始中文名称无损保存；
provider route 分别记录核准状态、A/B/C组、import/identity_only/index_only/nations模式、daily/backfill开关。
默认适配器和命令改读该配置；显式离线配置注入仍保留。原有 APIF 11导入＋7身份＋1索引及特殊欧国联5、
FDORG 10赛事、FD 15核实DIV行为不扩张；FD D2继续拒绝。特殊欧国联日程沿原逻辑，目录普通回填不混入。
新增核准路线不用再修改硬编码集合；FDORG新数字ID可由 `config.api_id` 提供，冲突拒绝。
比赛赛程、赛果授权与技术统计授权分开。T61 接入时保留当时的 19 项技术范围。
T139 在后文单列已导入赛事的技术端点覆盖与调度。新的候选映射仍不能凭目录自行开启采集。

`cloud_catalogue` 只读获取两个API总目录并写原件、元数据、规范化解析和独立服务状态；
`cloud_jc_catalogue` 只读枚举过去12完整北京时间月的逐日分页，保留来源赛事ID、名称、场数及精确交叉表。
API目录只能hosted Actions，JC只能self-hosted `football-local` Actions；均为手动probe。
`latest.json` 按提供商指向最近成功解析的目录，部分失败不会清除其他提供商先前成功证据。
目录可见不代表账号权限；无时段/年份证据不造值。

`cloud_catalogue_backfill` 在联网前校验映射、目录SHA、显式赛季范围；再复用既有导入器，
保留来源优先、球队身份、拒绝与待核记录。失败和分页均计入运行上限，APIF仍过耐久每日预算并保留500请求。
成功导入范围才进入 `state/catalogue/backfill-checkpoint.json`；恢复时原件SHA须仍有效才跳过。
游标是已成功处理过的快照，不意味着进行中赛季已经结束；全季刷新用 `--no-resume`，每日增量独立执行。

新增证据布局：`state/catalogue/<run>/{apif,fdorg,fd,jc,summary,backfill}.json`；
API探测原件 `*-raw.json` / `*-meta.json`，JC原件 `jc/<月>/<日>-pN.json` 及sidecar，
回填原件 `backfill/<来源>/<日>/<原件>` 及sidecar。各批次不得覆盖；路径白名单和SHA加入feeds manifest。
任何层级符号链接拒绝；恢复旧快照时删除工作副本中较晚的目录证据和游标，避免未来游标残留。
SQLite schema、模型参数、概率、冻结预测及账本格式不变。

## 总体流程

```
数据源(sporttery / 500.com / 体彩官网)
   │  fetch_raw()  ── 原始响应落盘 data/raw/<source>/<date>/
   ▼
解析 parse() ── dataclass
   ▼
SQLite data/zucai.db  (matches / odds / results / sfc_issues ...)
   ▼
特征工程 features/  ── 按比赛生成特征行（近期状态、主客场、历史交锋；赔率隐含概率单独放 market_ 列，不入模）
   ▼
模型 predict/  ── 输出每场比赛的比分概率矩阵 P(home_goals, away_goals)
   ▼
玩法推导 ── 胜平负 / 让球 / 比分 / 总进球 / 半全场 / 14 场组合
   ▼
报告 report/ ── markdown 表 + csv，含与官方赔率对比的期望值
```

一个核心原则：**模型只负责比分分布**，各玩法的概率全部从分布推导。这样新增玩法只需加一个推导函数。

第二条原则：**预测概率只来自球队数据与模型**。官方赔率的隐含概率只作为比较基准和期望值计算的分母，不作先验、不默认融合、不进入模型输入；融合实验必须显式开启并以独立模型名另存。

## T85 日报保险检查

`football-watchdog.yml` 在 UTC 03:05 / 03:35、08:05 / 08:35、10:05 / 10:35 分别检查
02:40、07:40、09:40 档。定时检查用自己的 cron 保留档次，手动检查选择最近已到的档次。
检查超过下一档的 HH:30 后，该旧档结束。工作流在 GitHub 托管机上运行，只读取工作流运行与
job 记录，用本次运行的 `GITHUB_TOKEN` 向 `main` 请求一次补跑。

任意分支有采集工作流排队或运行时，本次检查等待下一轮。已结束的主分支运行按 UTC 档次
HH:30 起的创建时间比对。用现有 `Identify manual daily chain` 步骤辨认手动整条链，包含期次检查后
跳过下游的运行。已运行的 `schedule-gate` 还可辨认迟到的 07:40 定时批次。
GitHub 的运行列表没有原定 cron，02:40 和 09:40 的跨档迟到按创建时间归档，迟到定时和补跑仍可能各运行一次。

缺档触发 `daily`，07:40 档附加 `gate=true`。09:40 定时批次明确跳过预测时仅触发 `predict`，
已有手动预测则等待。接口不可用或证据读不到时，摘要记录原因并留待下一次检查。
合并后由 Claude 连续观察三天，每档核对至少一次检查，遇到缺档时核对补跑及整条链的运行结果。

T165-1 的 [定时时区试用工作流](../.github/workflows/schedule-timezone-probe.yml) 只记录显式 UTC 和默认时区的触发时间，临时试用，T165-2 删除。

T101 在采集机上使用当前 Windows 用户的计划任务补充六个固定检查时间。闹钟只读并触发 `football-watchdog.yml`，
近 20 分钟有检查时跳过，每个北京日最多发送六次触发请求。GitHub 细粒度令牌由该账号本地输入并加密保存，
按原计划任务方式登录运行。闹钟传入 `collection-machine-alarm`，运行记录标题携带这一标记。
日报读取 Actions 的本仓库检查记录并按档展示 GitHub 定时、采集机闹钟或手动触发，读取失败与本档无运行分别显示。
补发已有日报时沿用冻结版本中的内容。

## 模块

### T129 成年男子国家队训练

欧国联模型键继续沿用赛事名，新版本标为 P2 实验。训练只读配置列出的 15 项成年男子国家队赛事及截点前可知的 APIF 赛果，
两侧球队均须有正式国家队赛事的身份依据。俱乐部、青年组或女子赛事出现的同编号须排除。训练记录保留每项赛事的纳入场数和排除场数。
同一接口编号仅在获批范围内用 T119 的跨赛事关联归到欧国联具名行，国家队批准记录由所有者确认。

正式合并拟合使用 730 天半衰期和同一项主场参数。缺球队样本时报告原因并沿用基准兜底。离线 `national_replay` 对照旧欧国联训练和新国家队训练，
按北京时间比赛日给出逐场概率、可知时间和按月配对区间。冻结预测和账本继续保存原来的模型标识。合并前的固定赛期闸门见 [T129](tasks/T129-national-team-model-all-senior-internationals.md)。

### T156 成年男子国家队历史与正式赛事口径

`data/api_football/nations.json` 的 `teams` 和 `sfc` 沿用既有欧国联身份及 T51 的冻结文件哈希。新增逐队审批数组
`senior_approvals` 放在同目录的 `nations_senior_approvals.json`，由所有者核准 `provider_team_id`、接口英文 `name`、
规范中文 `canonical`、审批人、UTC 时刻及 PR。每条的
`binding_scope` 必须用 `national/men/senior/standard` 类别，并逐项列出 `national_team_training.json` 中允许用的赛事。
`national_provider_identity` 证据保存接口编号和英文名、原件固定数据提交及 `state/` 路径。有竞彩见证时一并保存两场编号。
见证命令只读已完场的赛果。开球、比分完全一致且两侧唯一才输出证据，见证本身不产生授权。

T160 允许在同一批准条目内加可选的 `other_jc_names` 字符串数组，记录所有者批准的其他竞彩中文写法。
去掉首尾空白后，每项须是非空中文队名，不得与本条规范名相同、重复、带来源前缀或撞上欧洲表规范名。
跨条目对比规范名和备用写法，写法冲突的条目整条挂起并记录原因。省略字段时沿用原格式和认名行为。

按赛事并队只用明确获批的 APIF 编号。跨类别观察、重复编号和超出获批范围的记录须待核。获批中文名还没有球队行时，
明确选择该赛事的并队操作可把已有占位行原地改名，保留球队行号、比赛、赛果及技术数据。内部标记保留该行原有的 APIF 编号，
供其他成年男子国家队赛事恢复既有技术数据。启用新的赛事关联仍需该赛事批准。之后竞彩成年男子国家队比赛可用完全相同的中文名复用该行。
竞彩入库先查原有赛事别名表，再在 `jc_national_competitions()` 清单内精确查生效条目的备用写法。
两种批准对照有冲突时拒绝入库。命中备用写法时，按竞彩直接使用规范名的流程查找球队，已有球队行则复用，缺少时用规范名新建。
无对照时沿用原来的普通队名解析。
赛程和官方赛果保留原始写法，备用写法不写入全局球队别名，也不加入待核新队名队列。
正式采集首次成功使用每个备用写法时，记录规范名、原写法、批次号和采集时间到 `state/jc_national_other_names.json`。
该文件随归档校验、恢复。日报在待核队名的位置只展示对应首用批次的一行，后续批次不重复。
已有规范球队行时，已获批的对应可把技术索引的本地球队号随所属场次一起改挂，要求索引的供应商编号、赛事和主客一致，开球相差不超过 3 小时，原件字段不变。
`apif_scoped_identity_merges.csv` 保存编号、赛事、旧行号、规范名、并入行号及审批证据。T153 恢复只认仍有效的批准和本班审计。

两侧完成身份核对后，按精确 UTC 开球、同一主客及唯一性写竞彩 `counterpart_id`。竞彩「国际赛」可以指向已核实的成年男子
国家队赛事。进球定价在赛前计算这场时用接口赛事的进球水平、主场优势和半场口径，仍展示竞彩原赛事名和编号。
竞彩赛程晚到时，同步班只对两侧都已建立有效球队对应的未开赛场次复核同场关系，只写关联字段。
`goal_pricing.json` 保存路由的接口赛事及编号，未对上的记录标「赛事口径未对上」。训练赛果可知时间沿用现有规则。
日报按官方在售证据列出尚未接上历史的球队，并在异常栏列出仍未核实的场次编号。

### T51 国家队历史参考资料

`python -m zucai.history_supplement` 是独立离线入口，只读取固定审核计划、
`international_results/results.csv`、既有 `nations.json` 和月度归档副本。
先校验版本、SHA256、球队编号/名称、赛事、主客方向、开球UTC、常规90分钟比分、
中立场及独立官方依据，再生成全新的资料目录。16场既有赛果只作核对，3场欧洲杯另存
`supplement.jsonl`，使用 `uefa:` 比赛身份及已核验的 `apif:` 球队身份；不编造 APIF 比赛ID。

目录包含 `supplement.jsonl`、逐场 `audit.json`、完整 `plan.json`、球队映射 `registry.json`
和 SHA256 `manifest.json`。`read_supplement` 复核哈希、完整19场计划、编号与比赛的绑定、
球队映射、审计决定及全部计数。同批重复执行返回新增0；不同内容拒绝
替换旧目录。任何输入校验失败均无部分结果。补充目录必须在正式归档之外。

此功能没有数据库迁移、定时入口、网络请求，也不接入 `restore_feeds`、特征或模型。
`historical_available_utc=null`，真实取回时间另存；不能据此重写历史预测或声称当时已知。
本批只处理已核验19场；扩大样本、更新基线或正式集成需另行核对。原始CSV的含加时比分与
人工核验的90分钟比分同时保留；程序校验事实清单的一致性，不自动解释UEFA网页或PDF。

| 模块 | 职责 |
| --- | --- |
| `zucai/cli.py` | `argparse` 子命令：`fetch`、`features`、`train`、`predict`、`report`、`db` |
| `zucai/db.py` | `get_engine()`、`init_db()`，数据库路径默认 `data/zucai.db`，可用环境变量 `ZUCAI_DB` 覆盖 |
| `zucai/models.py` | SQLAlchemy ORM 表定义（见下） |
| `zucai/sources/base.py` | `Source` 抽象类、落盘与重放工具、统一的 `requests.Session`（UA、重试、限速） |
| `zucai/sources/sporttery.py` | 中国竞彩网：在售赛程 + 各玩法赔率、已完赛结果 |
| `zucai/sources/c500.py` | 500.com：历史赛果、欧赔/亚盘历史、14 场胜负彩期次 |
| `zucai/sources/football_data.py` | 历史 CSV 的下载、严格时区转换和解析 |
| `zucai/sources/fd_ingest.py` | 显式别名、官方优先去重、结果可知时间与独立收盘价归档 |
| `zucai/cloud_feeds.py` | `apis` / `sync` / `verify` / `export` / `probe` / `backfill --source fd\|fdorg\|apif`；四来源 v2 归档与 v1 恢复、SHA256、运行摘要 |
| `zucai/sources/jc_counterpart.py` | API 先到、竞彩后到的精确关联检查与离线 `backfill --relink-jc`，只补 counterpart 并归档逐对审计 |
| `zucai/cloud_backfill.py` | 仅手动的 fd 六季历史回填、范围筛选、逐跳请求与联赛增量审计；复用既有下载/导入器 |
| `zucai/cloud_probe.py` | Actions 手动权限与计费探测，逐季第一页、CSV 审计、不入库 |
| `zucai/apif_budget.py` | 跨平台配额格式校验，兼容旧数据分支状态 |

| `zucai/cloud_api_backfill.py` | 仅手动的欧战及 apif 九联赛历史范围、欧战联合核验、配额守卫、分赛事赛季入库与前后对齐统计 |
| `zucai/sources/cup_identity.py` | 欧战运行期数字 ID 桥接与 T09/T10 主客方向图；证据写审计 CSV，未知身份保持来源编号 |
| `zucai/cloud_apis.py` | hosted API 编排、FD成功日期补采、独立窗口失败与跨运行配额 |
| `zucai/cloud_predict.py` | 只读恢复库 → 按已发布参数多联赛训练 → 两个北京日的纯模型预测、Actions 摘要 |
| `zucai/forecast_archive.py` | 模型与报告追加归档、最新成功模型索引、独立 SHA256 清单与无 pickle 校验 |
| `zucai/scoreboard/` | 冻结预测与赛果配对、三列概率评分、五种虚拟账户、稳健性统计与文本记分板；不训练或联网 |
| `zucai/parlay/` / `digest_parlay.py` | T45 同批单选＋双选枚举、独立 F 账本与冻结视图；不训练、不读取后续价格 |
| `zucai/daily_digest.py` / `digest_notify.py` | 只读冻结归档生成 daily Markdown；仅在 Actions 用 GITHUB_TOKEN 更新每月 Issue |
| `zucai/cloud_aliases.py` | 复用 T09/T10 离线身份图，只追加带证据的待审候选 |
| `zucai/cloud_candidate_review.py` | 按计划版本核验最新归档，复用 T58 处置规则，仅更新队列、审计和清单 |
| `zucai/sources/fd_verify.py` | 离线复核当前赛季与 jc 的身份图、候选时区和覆盖缺口 |
| `zucai/features/` | `build_features(session, match_ids=None, as_of=None, *, strict_availability=False) -> DataFrame`；43个球队字段，市场/元信息分离 |
| `zucai/predict/base.py` | `Model` 抽象类：`fit(df)`、`predict_score_matrix(row) -> ndarray[10,10]`、`save/load` |
| `zucai/predict/dixon_coles.py` | 基线模型，带时间衰减的泊松攻防强度 |
| `zucai/predict/derive.py` | 由比分矩阵推导各玩法概率 |
| `zucai/predict/hafu_share.py` | 半全场推导：`hafu(matrix, share)` 二项拆分九种结果（`share=0.5` 与 T05 旧实现逐位相同）；占比只用同截点训练行估计（带半场比分 <300 场时按池、再按当次全部模型行回退，层级与样本写入输出）；每日预测按「出这场预测的模型」取占比（`report/batch.py` 的 `half_share_for`，T131），模型池的赛事（欧冠、英联赛杯等）用池自己的占比；出了球队模型预测却取不到占比的比赛写 `half_full_time_missing`（模型名与原因），日志告警，日报半全场一节末尾列出「另有 N 场没有半全场」；半全场赔率只作对照基准，不进入任何估计 |
| `zucai/report/` | markdown / csv 输出，期望值计算 |

### 欧战数据来源（T20）

| 赛事 | 来源 / 代码 | 已核验历史 | 每日增量 |
| --- | --- | --- | --- |
| 欧冠 | fdorg / CL（2001） | 2023/24 至当季，7 月换季 | 并入既有 competitions 日期窗口 |
| 欧罗巴 | apif / 3 | 2022/23–2024/25，含资格赛 | 原来的最近三个 UTC 日响应，本地过滤 |
| 欧协联 | apif / 848 | 2022/23–2024/25，含资格赛 | 原来的最近三个 UTC 日响应，本地过滤 |

只增加赛事配置与导入编排，不增加 APIF 每日请求；欧冠不从 apif 回填。

### 快照与重放

抓取器用 `RawStore.save_response()` 保存 HTTP 响应的原始字节，同时生成同名的
`.meta.json`，记录最终 URL、HTTP 状态码、UTC 采集时刻 `fetched_at_utc` 和原字节 SHA256。
同一来源同一时刻的多次抓取各有独立文件。原始响应出现时，元数据已可读取。
单独导入字节可使用 `save(source, name, content, ext)`，缺失的 HTTP 字段保存为 null。
重放时将 `load(path)` 返回的字节传给纯函数 `parse`，从 `load_metadata(path)` 取回
原采集时刻，用作赔率的 `snapshot_utc`。测试环境统一阻止未登记的 HTTP 请求。

## 数据模型

### 比赛开球与改期记录（T210-3）

竞彩在售和备份清单、各来源赛果、14 场、接口和 football-data.org 的赛程都经 `kickoff_moves.move_kickoff` 判断改期。
`upsert_match` 收到开球必须同时收到写入来源和采集时刻。新建或开球没变不记。赛果按来源区分，缓存详情页用详情页自己的采集时间。
已完场且改动超过三小时只拒绝改开球，其他字段仍按来件更新。同一场的旧时间、新时间和拒绝原因均相同，只留第一次拒绝，两个时间轮流报也不重复记。
接口和 football-data.org 各自的原有拦截条件仍先执行。

`match_kickoff_moves` 用 `(match_id, seq)` 作主键，按场从 1 递增。每笔保留前后开球和状态、写入来源、采集时刻、原件哈希和位置、是否执行及拒绝原因、
跟随的接口编号和释放的认领列表（本阶段为空）。没有原件时原件字段留空。比赛编号不设外键，备用行换成正式编号后历史留在原编号下。旧库或冻结库缺表视为无记录，不补旧账。

| 随比赛保存的资料 | 改期后怎样核对 |
| --- | --- |
| 接口比赛清单 | 每次成功改期都把新开球与当前清单时间比较。相差超过三小时就同事务跟随，在 `evidence.kickoff_history` 追加原时间、采集时刻、原件哈希、跟随标记、比赛编号和序号。三小时以内等接口重采。 |
| 伤停 | 当前开球或清单时间和伤停行相差超过三小时，允许用本场一次已执行改期的旧时间核对，仍只差三小时以内。缺清单时，冻结名单和回放在找比赛、复核名单两步都用这条规则。赛季、主客和球队仍须符合。已发布的行不改，仍用伤停行的开球判可知时间。改早后，在新开球或之后采到的每日页不用。赛后补采的整季页沿用原有可知时间规则。 |
| 赛果关联 | 两端各自的快照须与当前开球相同，或与已执行改期的旧时间完全相同且离当前开球不超过三小时。两端当前开球相差也须在三小时以内，超过就略过这条关联。联赛、两队、核验时间与组件唯一性照旧核对。 |
| 赛果身份快照 | 只核本场的当前开球或三小时内有记录的旧开球，继续查主客绑定，保持原来的首次核验时间。 |
| football-data 技术关联 | 同联赛、主客两队都相符的竞彩目标可按当前开球或已执行改期的旧开球进入前后三小时窗口。其他行只看当前开球。同场分组仍要有有效赛果证明。 |

14 场备用名单沿用旧登记仍要求开球完全相同。以上放宽均不适用于拒绝执行的记录。
有记录才导出 `state/match_kickoff_moves.jsonl` 和清单块，校验版本、列、行数和 SHA-256。还原顺序在比赛之后、赛果关联之前。
在库比赛的序号必须连续，执行成功的记录前后相接并以当前开球为终点。已删除比赛只校验记录字段。
**第一笔改期出档后不能整单回退。** 旧程序会拒绝未知文件，旧伤停等也依赖改期记录。出问题另开 PR 向前修，保留读取和校验。
合并和派确认运行前均须等旧程序退出运行及排队队列，未合入这版的分支不派读取最新存档的运行。

### 比赛轮次（T192）

`match_rounds` 用 `(match_id, provider)` 作主键。每行保存来源比赛编号、轮次原文、轮次号、关联依据、首次采到该值的 UTC 时刻和原件 SHA256。
接口和 football-data.org 共用一套关联规则。按顺序写入自己的行或入库时选定的行、自己指向的行、指向自己的行、赛果连线的另一端。只走一层，只有库里已有的行才写，不按队名和开球时间配对。
同一来源换了编号保留旧记录。同编号的值未变保留首见时间，较晚采到新值才更新。编号冲突、值的变化分别留在 `state/audit/apif_round_changes.csv` 和 `state/audit/fdorg_round_changes.csv` 中，按来源分文件。

从还原库旁的 `state/catalogue/` 补旧用 `python -m zucai.round_backfill --database data/zucai.db`。只填空缺，先检查同一个接口编号有无不同写法。每份原件的路径、哈希、行数、跳过原因和观察记录保存在 `state/audit/apif_round_sources.csv`。每次都用全部已记观察重查关联，补上后来才对得上的行。只读新原件的正文，采集时刻从同名 `.meta.json` 取。旧审计里的 814 条元数据记录保留，今后只把正文当作原件。没有元数据的旧样本用本次首次读到的时间。每天在 `cloud_feeds.main` 最后一次检查和导出前自动补读，沿用还原时校验的清单。技术补采直接导出，新增文件等下次每天采集才补读。

非空表单独导出为 `state/match_rounds.jsonl`，清单校验列、行数和 SHA256。还原旧存档时表为空。赛程先用技术索引原件里的轮次，再用接口、football-data.org 的记录。有分歧就记录警告，保留排在前面的值。比分的可知时间照原有规则处理。

仅在判断欧战出局时，若本队同赛事同季最后一场已知比赛是 `League Stage - N` 或 `League Phase - N`，其他球队随后踢的三十二强（排序 202）按附加赛（99）比较，不能据此认定本队出局，十六强及以后、老赛制小组赛和国内杯沿用原判法。

### 点球胜负（T215-1、T217-2）

`match_shootouts` 以 `(match_id, provider)` 为主键。`provider_match_id` 记录来源比赛编号，`home_penalties` 与 `away_penalties` 单独存双方点球数，`via` 记录关联途径，`captured_utc` 和 `origin_sha256` 记录首次看到该值的时刻和原件。90 分钟比分、杯赛进程和模型读数规则保持原样。

两个来源入库和补旧共用轮次的 `RoundTargets`。主客参照依次取来源自己的比赛、入库时关联的比赛、唯一反向指向来源的比赛。另一个目标的主客球队编号都相同才写。参照不明、主客不符或同一来源编号冲突时跳过并记录原因。重复采到同一值保留首见时间，后续更正另记新旧值。变更写入 `state/audit/apif_shootout_changes.csv` 和 `state/audit/fdorg_shootout_changes.csv`。

`cloud_feeds.main` 在导出前紧跟轮次补旧运行。只有 GitHub Actions 的 `apis` 作业执行 `apis` 采集时读取长期附件库。
按月度库和序号库列出 Release 自带的附件清单，按包名和 SHA256 排序。匿名列库用独立的请求额度，不读写作业共用的令牌用量文件。
按公开地址逐个读取未读包，校验大小和 SHA256，解析后删除临时文件。读包共用 10 分钟，每包最多 60 秒且不超过总时限的剩余时间。Linux 主线程的计时器覆盖下载、重试日志和等待、校验、解析。单包超时就跳到下一包，总时限到了才收尾。只记已完整读完的包，下班接着读。列库失败时继续处理目录页，下载、校验或解压失败的包留到下一班重试。`sync` 和本地命令 `python -m zucai.shootout_backfill --database data/zucai.db` 只用本地文件。

- `state/audit/apif_shootout_sources.csv` 保留 T215-1 目录页的字段和读法。目录页有更早的有效同比分观察时仍记「较早观察」并修正首见时间和出处。
- `state/audit/apif_shootout_packages.csv` 按包名和整包 SHA256 去重，记库名、成员路径、正文 SHA256、采集与处理时刻、来源、逐场状态和点球数、读入当班写入与跳过的数量及原因。清点未完成时，候选场次记「等包读完再判」。没有目标页的包也留一行，成员路径为空。包里更早的观察留在审计里，保留已有点球行的采集时刻和出处。
- `state/audit/apif_shootout_scan.csv` 记最近一次清点的时间、状态、包总数、本班新读数、剩余数和未读包名。列库失败、未读完或还没有清点记录时，审计里和本班新读的包仍可否决目录页的比分，只有目录页能提供新存的比分、采集时刻和出处。清单全部读过后才可凭包内证据补旧。
- `state/audit/apif_shootout_pending.csv` 每次按来源比赛编号重列未能确认或没有库内关联的场次、原因和点球数。按同一来源的编号汇总目录页和各班留存的包内观察，忽略进行中页，比分冲突不补。每次都按当前库里的关联重新找目标，晚到的比赛无需再次下载原件。两个来源分开入库，沿用原有的主客核对。

三张新增审计表沿用原有的 `apif_*.csv` 存档白名单。恢复旧快照时清掉不属于该版的审计。

非空表单独导出到 `state/match_shootouts.jsonl`，还原和身份核对都检查列、行数、SHA256 和外键。没有这块的旧存档还原为空表。**如需回退，只将 `cloud_feeds.EXPORT_SHOOTOUTS` 改为 `False`，保留读取逻辑，不能整单回退。** 等一整班成功导出不含这个文件和清单块的存档后，旧程序才能接手。

### T186、T209 球队身份与技术数据

API-Football 和 football-data.org 各自按来源和球队编号认队，平台之间不互认数字。
有本赛事生效对照的，照本赛事的范围执行。没有时，并队、入库、提案、进度和体检共用
`identity_clubs.ClubIndex`。先扣除登记过的错场，再查编号是否只指向一支正式球队、
来源对照是否生效（`approved`、`auto_verified`）、适用范围是否覆盖全组、T68 类别和队名标记是否相符。
通过后按所有者 2026-12-19 定的三条规则处理。

1. 同国联赛可以沿用同一来源的编号，前提是没有撞车。
2. 国内杯赛、欧战和洲际俱乐部赛事须另核轮次，本阶段全部记「杯赛等轮次」。每日杯赛别名桥仍按原条件运行。
3. 国家不同、国家无法确定、赛事种类未登记均不自动沿用。国家队走原有判断。

撞车按开球时刻查。把这个编号在各赛事、临时和正式身份名下的比赛，连同正式球队在其他来源的比赛一起排。
不算 `cancelled`。只要本组任意一场和另一场相隔不到 48 小时，整组就要人工核对。正好 48 小时可以过。
只有两行互相指向，或两行相隔不超过三小时且来源不同，或三小时内双方球队相同，才按一场处理。

自动认出的绑定与 `t209:` 标记保存在球队行的 `aliases`，并队审计记录来源条目、查过的比赛数和最近两场的间隔。
不改仓库对照表。新比赛沿用已认的绑定。原身份仍有本赛事存量时先拒收入库，整组并完再收。
本赛事获批后按正式对照处理，撤回批准不凭旧绑定继续入库。旧的跨赛事沿用开关和手工传播工具均不提供捷径。
每次并队、每日入库后复查已认出的组，新增撞车列出两场比赛，不自动拆队。
待核清单 `state/audit/apif_identity_review.csv`（含 football-data.org）和
`state/audit/fd_identity_review.csv` 记每组原因和首次出现日期。日报按球队去重，只列总数和当天新增数。

手动合并按获准的比赛同时更新主客行、接口索引、全场和半场统计、事件、阵容、伤停。
伤停内容校验码随关联更新，原件、原时间和历史冻结件保留。另一来源已有同场记录时，
沿用 T181 对赛事、主客、三小时窗口及唯一性的核对，写可验证的来源关系并保留两条比赛。
需要同时并两侧才能核实的比赛在同一个保存点处理。证据冲突时退回相关操作，其他球队继续处理。
先核完整批，再按临时行号和赛事名排序。各赛事独立，互为对手的待并行共用保存点，任何一场核不了都退回该组。
删除临时行之前检查全部外键，每个会话只取一次外键清单，逐支球队核对实际引用数。仍被引用的行留存并记录引用表及行数。
外置技术分片在试恢复和正式恢复时依据归档内的并队审计及当前生效对照改挂，仍用原行验证旧快照。

`state/stats_coverage.json` 中的 `split_identities` 统计同编号另有正式身份的临时行数和名下去重场数。
T185 体检第 5 项、提案清单和补采进度共用 `identity_inventory.inventory`。它同时查球队行上的正式绑定和生效对照所指的既有正式行，不计没有比赛的临时行。
体检里的赛果场数只计截点前已完赛且有赛果的比赛，同场两边都重号只计一次。补采进度仍报这些身份名下的全部去重场数。
`approved_pending` 只数本赛事有生效条目、扣除批准排除后还有未并比赛的接口编号，应用后应为零。
普通审计 `state/audit/apif_identity_merges.csv` 的 merged 和 merged_and_linked 供人员表 T155 投影；
只认带 same_provider_id 和 source_entries 的完整证据。旧行不迁移、不补写，也不能据此猜测人员的归属。
技术恢复只读 `state/audit/apif_scoped_identity_merges.csv` 的 scoped_identity_merged 和 ordinary_identity_merged。
普通并队涉及技术行或外置分片时，也在这里按同一赛事、编号、临时行、正式队名保存恢复凭据。两份审计用途不同。
并队时核实的同场关系记在 verified_groups，试恢复的 _technical_audit 只补实测 technical_rows，不在另一份凭据重算同场关系。
T154 在暂存区恢复通过才能发布，磁盘写入失败即中止发布。核对机曾用 510 秒、峰值约 13.3 GB 暂存空间，
此外还需容纳输入库、归档和工作副本。提案演练单独在系统临时目录复制 SQLite 库，在副本内统一回滚，不动正式数据。

补采阶段用 `identity_recheck` 记录对照与球队身份摘要。版本改变后，只对仍未登记的「身份临时」
比赛重读带哈希与采集时刻的赛程原件，复用登记检查，成功后续接伤停重挂和现有技术补采队列。
`new_queue_fixtures` 是同一批次、同一范围下新登记后增加的比赛数，已经能按接口比赛编号直连的场次不重复计数。


`scoreboard/markets.jsonl` 用 `scored.jsonl` 的记录号追加正式预测的比分（31 档）、总进球（8 档）和已有半全场（9 档）成绩。
比分和总进球取同场同批的冻结比分矩阵，找不到矩阵的记录跳过并计数。每条闭眼基线只计预测生成前 3 个日历年开球、
截至生成时已有赛果的已核准 FD 国内联赛比赛，每档加一；半全场只计半场比分齐备的比赛。逐场保存两种成绩和基线场数。
`scoreboard/summary.json` 的 `files` 保存该文件的 SHA256，`market_scores` 按当前有效赛前预测汇总，并按 UTC 周估计区间。
旧记分板可读取，首次运行时从原有记录补算。预测文件、已有逐场成绩、原基准及纸面账户沿用各自的归档。

`scoreboard weekly` 仅读冻结预测、逐场成绩和恢复后的只读数据库。本期按开球北京时间从上周五
12:00（含）到本周五 12:00（不含）选择竞彩在售且已核实赛果的比赛。累计从首批已发布的新正式模型起算。
计入开球前最后一批已发布的正式预测，旧模型顶班单列。同场对照采用该批次的冻结后台旧模型、进球定价
带伤停与不带伤停的两套预测、已有闭眼基线，以及正式预测生成时刻及之前最后一组完整竞彩报价。
报价倒数归一后只参与评分。总进球 7+ 档仅支持赔率预期进球的下界，未冻结的闭眼派生指标留空。

四个玩法共同场次的 Log Loss 差按北京比赛日整块重抽样 2,000 次，固定种子。不到 30 场时只报场数。
每周五早班按当时的记分截点出 `scoreboard/weekly/<期末日期>.md` 和同名 JSON。JSON 记录同批次证据、
选用的报价时刻、冻结文件和场次清单哈希。重复运行保留已有版，重出另存 `-2`、`-3` 并保留旧版。
与上一张的差距从已有 JSON 读取。当班的日报顶部链接已发布的当期成绩单。

赛前联网实验通过 `predict --data-first` 读取业务库，并将证据写入独立 SQLite 文件（`--fact-store`）。
`searches` 按赛事身份、取数规则版本、请求场次和时刻留存搜索结果、原页正文及哈希、来源发布时间和拒收原因。
`observations` 保存实际在开球前冻结的基础比分分布、同联赛取数版本、已用特征、输入哈希和模型定义，等赛果可知后用于训练。
一次历史回放只查询在当时已可知的记录，不向未来训练写入反推的样本。赛前伤停每 15 分钟、赛程列表每 6 小时、
历史技术统计每天可刷新，同一批次共享费用上限。每场独立保存输入文件及 SHA256。
赛程、网页近期比赛和回放都按目标的已核准联赛取前十场。旧版查询不会命中新查询键，旧版训练观察保留并标明排除原因。
调整模型以同赛事、同基础模型定义且有赛前发布凭据的比赛拟合。冻结输出同时留存中文逐场核对表。回放报告给出按时间留出的原模型、
加资料模型和均分基准成绩；不足以学习该场特征时，写明未生成原因。项目正式转正门槛另行评审。

T45 不加数据库表：比赛与球队身份仍取 `matches` 的主外键。新 F 决策与结算独立保存在
`scoreboard/parlay_sd_ledger.jsonl`，结构与冻结文件见「T45」节；原 A–E 账本和表结构不变。

T59 不加数据库表。新增可选的归档目录
`state/audit/jc_candidate_reviews/<run-id>/`，每次包含 `plan.json`（原计划字节）、
`identity_inventory.json`（本次完整球队身份清单）、`review.json`（T58 逐项处置及相关比赛证据）、
`operation.json`（运行、操作者、代码提交、前后哈希、UTC/北京时间与零体育请求记录）。
四文件纳入 `feed_manifest.json.files` 的 SHA256，随 `export_feeds` / `restore_feeds` 保留；
旧归档可不含此目录。只接受规定的运行目录和四个文件名，拒绝符号链接；恢复前验证清单哈希，
不从未列入清单的额外文件恢复审计。处置不能覆盖已存在的同名运行目录。

### T141 转会、名单和教练

| 表 | 观察内容 |
| --- | --- |
| `player_transfers` | 按供应商、球员、日期、转出和转入球队去重。保留原类型、更新日、空球队编号和早于 1950 年的可疑日期。 |
| `team_squad_snapshots` | 每次采集的名单快照。同内容记录一次采集标记并引用原快照，球员行只存一份。 |
| `coach_tenures` | 接口给出的任期和在任状态。供应商缺球队编号时保留原名，无法获得主教练身份的确认。 |

三表记录原件哈希、位置和可知时间。名单取完整快照采集时间。日常发现的转会与任期取首次实际采集时刻。
本轮首次补录的历史转会按转会次日 UTC 零点，历史任期按开始月份的次月首日 UTC 零点，并分别标注回填依据。
统一读数函数只读取 `available_utc` 严格早于截点的行，任期结束和接口更新时间也遵守各自的可知时间。
项目球队关联依赖已生效的供应商编号绑定，缺少绑定时保留供应商记录。
采集时的本地球队行号是快照。T155 的 `people_as_of` 先按截点确定可见记录，再按供应商和球队编号从所读库的比赛与并队审计解析当前归属。
转会的转出和转入两侧独立处理。解析需有明确批准、适用赛事和唯一的当前球队。有日期范围的批准还要覆盖人员记录的有效日期。
本地行号变化时，需同时有按赛事并队、普通并队或竞彩定名的已执行审计。原行号、快照键、原件哈希和可知时间按原样返回。
无法确认时，当前行号留空并列出原因码和中文说明。对照报告仍按供应商球队编号计数，附带按原因汇总的待核记录数。
读取可使用库旁清单校验过哈希的 `state/team_aliases/api_football.json`。旧归档用同版本代码的批准表并以库内证据核实。
复核历史截点时，用 `--aliases` 指定随该库冻结的批准表。对照报告记录所用批准表的来源和 SHA256。模型读取范围由各项模型任务单单独审批。

日报后补采先处理本赛季中补采自身可请求的赛后四个端点，再采球队的转会、名单和教练，最后补更早的历史比赛。
最近三日窗口的比赛归日常班采集。补采用自己的队列判断本赛季还有哪些赛后项目可采。
本次尚未实际发过请求的项目会挡住后续队列。本次实际请求后仍出错不满三次或未取得回答的项目不挡本班，下一次补采仍先重试。
放行依据当班实际发出的请求记录在运行内存中。
限速、额度保底、连续失败和距下一班 20 分钟等停止条件不变，表结构不变。比赛按 T139 的 UTC 开球时间划分赛季。
按自然年赛制的赛事从当年 1 月 1 日起算，其余从当前赛季的 7 月 1 日起算。球队端点的首次采集和刷新都排在较早的历史比赛之前。
未来七天有赛的球队优先，其余按最近开球时间从近到远排。球队端点每七天刷新，国家队转会明确为空后 30 天刷新。
人员采集与技术比赛队列共用赛季起点。人员端点短暂故障的下一次尝试距首次失败一天，连续失败延长为 2、4、最多 7 天。
限流仍结束本班，接口明确不支持的端点继续按七天重试。
每个端点最多读取五页，预算、限流及让路条件沿用 T139。
人员数据分片与原件通过 Release 归档，数据分支通过 `state/stats_people_rows_manifest.json` 和技术审计记录哈希。
按球队统计的教练核对报告可对已恢复技术库运行，首发中的主教练继续供现有模型使用。

### T31 技术数据附属表

T75 步骤 A 新增 `match_half_stats`（半场统计）。它不并入 `match_stats`：`features/stats.py` 按「比赛、球队、统计项」取
`match_stats` 的最新版本，半场行混入会被当成全场值的新版本。来源是带 `half=true` 的 `fixtures/statistics` 响应里的
`statistics_1h` / `statistics_2h` 两组，同一响应的全场一组只用于校验：整数计数项上下半场相加必须等于全场，xG 相加与全场之差
不超过 0.02，否则整场拒收并写审计；空值照存为空，不补值。响应没有半场两组时不生成行，审计记「无半场数据」。
只接受 90 分钟完赛（FT）的比赛。只追加、按原件哈希去重的版本规则与 `match_stats` 相同。
**当前只有离线入库命令会写这张表；它尚未进入 feeds 归档与行分片，导出遇到非空的 `match_half_stats` 会拒绝执行**
（步骤 B 纳入归档，步骤 C 接入采集）。`stats migrate` 与 `init_db` 都会创建它。

T48 新增 `fd_stats_links`：`provider_fixture_id` 主键、`match_id` 唯一外键，保存
div/season/league、原件开球、原始主客名称与规范球队 ID、真实 captured_utc、原件 SHA256/位置、
正式别名快照哈希和逐次原件观察证据。只建立统计附着，不修改 `matches.counterpart_id`，不创建球队或比赛。
已有明确 jc→fd counterpart 在历史和日常路径均可复用；额外关联只用正式 approved/auto_verified
别名、同联赛/同向主客 ID、三小时窗口及双向唯一检查，反向、歧义或同窗冲突拒绝并审计。

该索引不加入 `STATS_COLUMNS`/`ROW_TABLES`，不改变既有技术数据 v1/v2/v3 的行快照。
feeds 将可选 `state/fd_stats_links.jsonl` 列入文件哈希及独立版本化描述，恢复时先装入并验证
全部身份/别名/原件观察，再验证和恢复技术行；writer 与 archive 共用同一关联验证。
没有额外索引的旧归档继续走既有 fd/counterpart 校验。额外关联缺失或篡改不能授权技术行。

清单中的 `fd_stats_links` 单独计版本，`columns` 沿用数据库的 15 列，`count` 只数关联行。

- 第 1 版只有 `version: 1`、`columns`、`count`。每场一行 JSON 数组，`evidence` 内含完整队名表。
- 第 2 版写 `version: 2`，增加队名表份数 `alias_tables`。文件开头按 `aliases_sha256` 升序
  对每份被引用的表写一行 JSON 对象，含 `aliases_sha256` 和 `aliases`（表的原 JSON 字符串）。
  随后按原顺序写关联数组，`evidence` 省去 `aliases`，用本行的 `aliases_sha256` 查表。
  导出时试拼，证据文字有任何差异就保留该行完整证据。全部保留时表数为 0。
  恢复时核对哈希、表数、引用及行数，拼回后沿用原身份校验。库内证据始终含完整队名表。

**回退只将 `fd_stats_archive.WRITE_VERSION` 改为 1，保留两版读取能力。不能整体撤回本次改动，
否则已经发布的第 2 版归档会读不进来。**

`stats replay-fd` 使用显式的原件路径、div、season、CSV SHA256、sidecar SHA256、真实
captured_utc 和长期 raw_location。先检查全部清单，再逐原件事务重放；不依赖调度游标，
不请求网络、不改来源时钟；历史回放仍为 backfilled/null available。重放前必须在隔离副本
完整恢复旧技术分片和回执，随后本地 publish_rows/export/restore 验证，不向生产自动发布。

技术数据独立保存，不改 `matches`、`results`、`teams` 等既有表，不改赛果可知时间、冻结预测、
模型或训练选择。`stats migrate` 只创建附属表（T38 第五张，T48 另加统计关联索引）；日常 `init_db` 在新库中也会创建它们。

| 表 | 内容与逻辑身份 |
| --- | --- |
| `match_stats` | fd / apif 每场每侧每指标；`stat_key`、原始 JSON 标量 `raw_value`、数值 `value`、`unit` |
| `match_half_stats` | T75 步骤 A：apif 每场每侧每个半场每指标，列与 `match_stats` 相同；`endpoint` 固定 `statistics_half`，`period_basis` 只取 `1h` / `2h`，`eligible_90` 与 `extra_time_included` 恒为假，`record_key` 为 `<1h或2h>:<home或away>:<stat_key>` |
| `match_events` | apif 事件，保留 type/detail、elapsed/extra、player/assist ID、原事件和规范 `value`。仅牌允许负整数 `elapsed`，此时 `total_minute=null`、`outside_play=true` |
| `match_lineups` | apif 阵容团队记录、首发、替补、逐场球员统计；用 endpoint 区分 lineups/players，role 区分 team/start/bench/player_stats；formation、minutes/rating/position、`captured_before_kickoff`，完整 raw/value JSON 保留教练和其余字段 |
| `apif_fixture_index` | 数字 fixture ID → 一个既有 match_id；联赛/赛季、开球、两侧供应商 ID 与规范 team_id、正式别名来源及其规范化内容哈希；fixture ID 和 match_id 两侧唯一 |
| `match_injuries`（T38） | 供应商伤停观察；league/provider_season、fixture 与球员 ID、原类型与原因、真实捕获时刻；经索引关联，未关联的 match_id/team_id/side 全为 NULL，原件保留并审计 |

前三表共用 `provider/provider_fixture_id/endpoint/record_key/match_id/team_id/provider_team_id/side`，
`period_basis/extra_time_included/eligible_90`，`captured_utc/available_utc/availability_basis`，
`raw_sha256/raw_location/parser_version/missing_reason/version`。`raw_location` 可填本地原件路径或未来
Release 归档位置；T31 回放不上传，T32 批次负责上传。`captured_utc` 必须取已校验 sidecar 的实际抓取时间；本阶段导入一律
`availability_basis=backfilled, available_utc=null`，不借用比赛赛果的时钟。
首发的 `captured_before_kickoff` 只表示抓取是否严格早于开球，不自行授予历史赛前可用资格。
FT 标 `90/false/true`；AET/PEN 标 `incl_extra_time/true/false`；其余状态 `unknown/false/false`。
没有半场统计列，含加时数据禁止作为 90 分钟特征；特征消费者留给 T33。

`sources/apif_stats.py` 只解析已归档的四类端点，先核对 get、fixture、errors、results 和完整单页。
`sources/fd_stats.py` 经 `FootballDataCoUk.parse_statistics` 解析九个主联赛季文件，不读赔率，不解析国别文件。
`stats ingest-fd` 挂到已有且联赛/开球一致的 fd 主键，或经 T48 证据核验的既有竞彩主键；不创建球队或比赛。
解析异常按来源行拒绝并写 `state/audit/stats_ingest_audit.csv`，同批其他有效行可继续。
空 statistics 对两支已知球队写缺失指标；空 events/lineups/players 只记审计，不虚构事件或球员。
事件按原件位置编号。只有 `Card` 可以保留负分钟，补时仍须为空或非负整数。两个模型读事件时都略过场外的牌，
红牌既不计少一人的时间，也不计时间未知。写入过负分钟以后，回退程序也要保留 `history._events_by_side` 的过滤。
`type=null` 的事件逐条跳过，审计写 `outcome=skipped`、`reason=事件没有类型`，`detail` 带上 `comments`。
整页都没有类型按空回答处理。缺字段、空白或其他无效类型仍拒收。

首发和逐场球员数据先核对球队、名单和统计结构，主客编号冲突、重复球队和无效结构仍整页拒收。
在同一份回答的两队里一起数正整数球员编号。缺编号的跳过本人，重复编号的跳过每一处，其余照收。
首发球队行的规范 `value` 按队记录 `skipped_start` 和 `skipped_bench`，计数随本次名单更新，`raw_value` 保留原文。
审计一人一行，`outcome=skipped`，原因写「球员没有供应商编号」或「球员编号重复」。
`detail` 记比赛 ID、主客侧、姓名、号码和首发或替补（未知时保留未知），重复的另记 `player_id`。

跳过球员的入库回执沿用 `partial:missing-player-id`，跳过事件用 `partial:missing-event-type`。
四样技术数据的回执只要 `rejected > 0`，相同原件再来就重新解析。新旧回执的六项审计键相同时，
保留旧回执。重读后仍有行被挡，新回执的 `reason` 写「解析规则更新后重读，还挡着 N 行」，N 是本次拒绝行数。
全部收下才写「解析规则更新后重读」。两种原因分开去重，后续完整回执仍能写入。
读回执时仍按行键和 `rejected` 判断完整性，完整回执没有行键且拒绝行数为 0。
单次请求四样的采集按场、按样取截至运行时刻的最后一张入库或整份拒收回执，采集时刻相同取审计里靠后的。
`capture:` 副本、`partial:` 回执参与排序，逐行拒绝和跳过不参与。最后仍有行被挡时，历史补采的 `ok` 退回 `pending`。
最后有行被挡或整份拒收时，更早的干净回执不能拦住到期复核。其余仍按原来的完整回执和开球时间判断是否采过。
赛前记录、出错复核间隔、football-data 的 CSV 路径均不变。

`stats link` 只以正式 auto_verified/approved 的同源 ID 解析规范球队，再核对同联赛季、主客 ID、
开球 ±3 小时和两侧唯一性；可沿用其他联赛的正式 same_provider_id，但不能凭英文名或相似度猜测。
未合并的临时身份、反向、多个候选、同窗球队冲突均隔离到 `state/audit/stats_link_audit.csv`，
reason 为「候选不全 / 多对一 / 主客反向 / 身份临时 / 同窗冲突」。整页检查完才建立索引，
不折叠多个来源行来猜唯一对象。待导入整页中的反向、重复和共享球队同窗冲突
会隔离所有涉及的 fixture，而非只检查数据库里的候选；自然年联赛也核对原件声明的赛季，不能只比较两个开球时刻。
重采时，更新的接口原件通过身份核对、开球离所指比赛不超过 3 小时，清单才跟着改期。
同一步也补齐已存最新证据中的改期。`evidence.kickoff_history` 每次追加原开球、采集时刻和原件 SHA-256。
排球员数据、认球员身份、国家队历史与重认、赛前研究对同场同赛事同主客使用同一容差。
赛前研究仍要求原件与清单的开球一致，技术整页则须同时离清单和比赛各不超过 3 小时。

14 场名单自建的比赛（`c500`）不接技术数据登记，在登记和同场证明里既不作同伴，也不算旁边另有一场。
只有自建行时记「候选不全」。补采除重试原有拒绝项外，还用已有原件重放仍指向自建行的登记，缺原件就保留并记缺口。
原比赛已取消（且非该编号自己的接口行）或是名单自建行，才可改指向。新比赛须未取消、同联赛同主客，
通过正式身份、开球窗口和双向唯一性检查。接口联赛号、赛季、主客队号不变，原件不得更旧，
该接口编号在原比赛也不能有球队统计、事件或首发。
重写主客证据，`evidence.repoints` 追加新旧比赛编号、采集时刻和原件 SHA-256。
从自建行改指审计记 `repointed_list_fixture`，从取消行改指仍记 `repointed_cancelled_target`。
旧伤停保留原挂靠，存档仍按改指记录、原比赛的赛事、赛季、主客、球队及 3 小时窗口验收。
读历史时，只有改指记录明确列出的原自建行与现登记的联赛、主客队一致，才把绑在它上面的伤停也认作这场的。
退回 T234 之前的程序仍能读这种存档，登记不会自动退回，历史读法会漏掉仍绑在自建行的伤停。

离线可回放已有采集联赛的 fixtures 原件；新增索引请求只允许七桥接 ID 39/140/135/78/61/88/94 与欧冠 2，
每联赛季一次 `/fixtures?league&season`，不跟分页。2 的 `index_only=true` 与普通导入、日常采集、backfill 隔离；
`--fetch` 仅在手动 Actions 下可运行，沿用配额 reserve=10 与 6.1 秒间隔。T31 不安排任何定时采集。
索引原件通过 `ApiFootball.fetch_index_raw` 公开入口请求一页，范围校验由客户端统一维护，
复用其配额、间隔与安全归档逻辑，不扩展日常比赛导入范围。

`stats_storage.py` 按 `(provider, provider_fixture_id, endpoint, record_key, version)` 追加，
同原件哈希和逻辑键唯一；已处理的 `(provider_fixture_id, endpoint, raw_sha256)` 在导入审计中保留回执，
包括空响应和全数值不变的响应。回执保存当次解析的 record_keys 和有值的 valid_keys；有值但不变的
较新观察同样推进该行的观察时钟，防止较旧、未见哈希的响应反向更正。相同正文哈希的新抓取只记新的
capture 时钟回执，不重复入表；再次回放同一抓取连审计字节也不变。
新 null 不覆盖已有有效值；更正值写下一 version，旧行保留。复合事件/阵容的 null 字段保留前一版本的
有效规范值，原始 JSON 仍保留本次原文，并以 `partial_null_retained` 明示；不冒充新原件实际提供了这些值。
只对同一事件身份（主客/类型/时间/球员）保留空值；教练/球员/助攻等嵌套 ID 改变时也不混入旧实体字段。
事件没有供应商事件 ID，`record_key=event:<响应中的序号>`；每次原件及旧版本均可重放，不能把序号当事件实体 ID。
事件插入/删除后的完整集合必须按选定响应原件及其回执 record_keys 解释，不能把所有位置的最新版本简单拼成当前事件集合；
本阶段不提供事件集合特征，消费时的快照选择由 T33 实现。
数据库写入、拒绝审计和回执在一次事务边界内完成，异常或提交失败恢复审计原字节并回滚所有新行。

T31 旧归档采用 feeds manifest v2 的可选 `technical_data={version:1, columns, counts}`，配套四个文件：
`state/match_stats.jsonl`、`state/match_events.jsonl`、`state/match_lineups.jsonl`、`state/apif_fixture_index.jsonl`。
每行沿用按 columns 排序的 JSON 数组；文件 SHA256 进入原 manifest.files，stats 审计 CSV 一并归档。
原有五表的 counts、sources 行哈希不改。四表扩展必须整体存在或整体缺失；旧 v1/v2 无扩展归档恢复为空附属表。
export/restore/verify 检查完整性、哈希、行数、外键和主客/索引一致性，校验失败不替换目标库。
恢复时 stats 两张审计 CSV 与所恢复的数据库同步；旧归档缺失的技术审计会从目标目录清除，防止残留较新回执误跳过数据。
没有新建或改写 forecast/report/scoreboard 文件。unsupported 初始名单保存于
`data/api_football/stats_coverage.json`，供 T32 调度使用；资格赛与联赛阶段分开，不将抽样空值推广为永久无权限。

### T38 伤停附属表、快照与外部归档

`match_injuries` 除整数主键 id 外，字段为 provider/endpoint、league/provider_season、provider_fixture_id、
match_id/team_id/provider_team_id/side、player_id/player_name、injury_type/reason、fixture_kickoff_utc、
captured_utc/captured_day/last_captured_utc/available_utc/availability_basis/captured_before_kickoff、
record_key/content_sha256/raw_sha256/raw_location/parser_version/version、完整 raw_value JSON。
captured_utc 是该内容版本首次捕获，last_captured_utc 是末次观察；内容未变只单调延长后者，不新增行。
该区间只说明首末实际观察，不假设中间未抓取时名单一直未变；逐次名单仍以压缩回执为准。
唯一键为 (provider, provider_fixture_id, record_key, version)；内容改变（含 A→B→A）保留新版本，首次来源不覆盖。
缺球员 ID 仍保留 NULL 并审计，不按名字绑定；关联仍核验索引联赛季、主客 ID 与开球±3h。

伤停入库与采集计划共用 `technical_competitions()` 的联赛配置和名称，计划范围外的编号仍拒收，表结构不变。
`injuries_storage` 与审计在同一事务写入。完整页快照（成员、空页、删除、冲突与拒绝明细）保存为
`state/injuries_captures/<sha256>.json.gz`，这是本地外部行表缓存，不进入 git 数据分支。
`state/audit/injuries_ingest_audit.csv` 每页只追加一条计数与压缩回执路径/哈希/字节数；无索引联赛同样仅每页计数。
压缩回执作为不可变资产发布到 stats-raw-YYYYMM Release，technical_data.injury_receipts 记录描述。
restore-rows 先校验所有回执大小/哈希再装回，缺失/损坏不能伪造完整名单。
特征按截点前最新单次完整捕获读取；即使条目复用同一版本，也不把不同抓取的球员记录拼成未出现过的名单。
缺本场、空页、身份失败仍为 null。每日入口 capture<kickoff 才标 captured/available=capture；
历史入口永远 backfilled/NULL；strict 另按真实捕获时刻判断，不改原存储来源。
PR #72 尚未部署的旧日版本表结构不作为已发布数据兼容格式；生产既有 v1/v2 技术归档保持兼容。

T38 的 technical_data.version=3 在原三张行表之外增加 match_injuries，四表仍按联赛×供应商赛季压缩上传
`stats-raw-YYYYMM` Release；未关联伤停按自身 league/provider_season 分片，不丢弃。数据分支仅增加伤停审计，
覆盖率和清单记录数量/哈希；绝不放伤停整表 JSONL。旧 technical_data v1/v2 原清单仍能校验与恢复，伤停表为空；
旧清单只读导出不改版本，首次重新发布才升级 v3。restore-rows 校验历史分片、ID、来源、外键、时间、哈希后原子替换，
历史发布校验只允许伤停版本的 last_captured_utc 单调延长，其余内容/来源字段不得改写；
已有正式 fd 身份合并清单重定向技术引用时也包含新表，合并前置规则不变。未发布的新伤停行和更正无法被普通导出悄悄丢弃。
新旧代码交替发布前需由审查者协调排队作业，旧代码不接受 v3；不通过降低校验来兼容旧写入者。

`stats_coverage.injuries` 给全部存储版本的 captured/backfilled/已关联/总行数及关联率（空集 NULL），
另列联赛×供应商季明细；不是球员去重数、比赛覆盖率或预测能力指标。日摘要与 Actions 摘要只转述这些数，
预测 report/forecast 不增加伤停信息。任务单列出的空接口联赛保留来源说明，不把空响应解释为健康名单。

#### T181 伤停补挂与对照缺口

伤停先沿已核验的比赛索引关联。缺索引时，已入库的 `apif:<fixture_id>` 以同赛事赛季、开球相差不超过三小时和
已有供应商主客球队身份核验。只挂已核实的主客，仍缺身份的按原因保留。每次伤停入库和技术补采复核旧空链接，
沿用原捕获时刻、可知时刻、原件和版本。归档只允许从空身份变为可验证的链接，重算对应内容指纹，旧名单的原始成员回执继续可核验。

日报后补采对已经采到伤停、缺比赛编号且从未尝试对照的范围做定向取数。美职、瑞超、挪超范围为 2022 至 2026 赛季，
欧罗巴范围为 2026 赛季，每个有缺口的范围至多一页成功的赛程原件，沿用额度、让路、重试和停批规则。
只有已有规范球队和比赛能进入索引。成功核验后，同一班再次补挂。没有新增伤停赛事。

`state/stats_coverage.json` 和日报技术补采进度记录未对上的接口比赛数及原因、仍有未挂上伤停条目的去重比赛数。
旧覆盖快照没有这些字段时沿用原展示。伤停计数和可用时间采用与预测截点一致的证据。

### T32 批次、游标与外部行表归档

`cloud_stats backfill` 在全新隔离工作目录恢复 feeds；`cloud_stats daily` 使用普通 apis 晚班已恢复的
数据库和 fixtures 原件，不新增普通 fixtures/status 请求。技术请求走独立 1.0 秒限速通道，分钟头
remaining ≤ 20 时等到下一分钟，429 立即停止。原普通采集/status 的 6.1 秒规则不变。
历史批次至多 7000 次，除 reserve=10 外预留日常 300 次；日常至多 300 次。失败请求同样扣配额。
共用发布脚本将 fetch 与本地 rebase 分开；fetch / push 的 5xx 与网络错误共享最多3轮发布尝试，间隔30秒。
fetch-first / non-fast-forward 下一轮先 fetch/rebase 再推；权限错误与 rebase 冲突立即失败，摘要记录阶段、错误与次数，
绝不强推、创建空提交或重采数据。T36 后续修复依据 run 42198016056：原 `git pull --rebase` 网络失败位于 push 重试之外。

sporttery 发布步骤指定 `PUBLISH_RECOVERY_DIR`，本地提交后、首次网络操作前，以远端跟踪提交为 base 创建
`unpublished.bundle`（`HEAD ^base`）、`recovery.txt`（run/base/head/feed SHA）、`SHA256SUMS`。
包只含本次待发布 Git 对象，不含 `.git/config`、认证头、key 或数据库；包含本次导出的比赛、赔率、结果、审计及清单原字节。
`always()` 上传独立90天恢复 artifact，T217 另存到长期附件库。runner 工作目录另留本地副本；持续网络故障时附件上传不能保证成功。
恢复以 base 为前提校验 bundle；远端已前进时重放增量提交，冲突停下，不能用旧快照覆盖后续账本。
恢复和重复发布不运行评分/记账，只发布相同字节；已有冻结预测与账本不倒写。

sporttery job 输出 `publish_status=steps.publish_jc.outcome`，predict / digest 通过环境传递；
预测 `forecast_manifest.runs.*` 新增可选 `sporttery_publish_status` 与 `feed_snapshot`
（commit、run_id、created_utc、schedule_updated_utc、results_updated_utc），引用本次实际恢复的归档。
原 `feed_manifest_sha256` / 数据库 SHA 校验保留，旧四件套和模型算法不变。发布失败仍标 `sporttery_stale`；
日报分开呈现本次 job 发布失败和每批冻结预测的数据版本/时间，后续仅重发摘要也保留该批警告。
缺少新字段的旧冻结继续可读；归档生成时间不得替代竞彩成功采集时间，缺失写未知。
索引按七桥接＋欧冠 2 的 2022 起赛季页；fd 按九主联赛季文件；四端点依次 statistics/events/lineups/players，
injuries 仅 11 个有数据联赛。全部范围先验证，未知端点/联赛/季节参数在请求前拒绝。

`state/stats_backfill_cursor.json` version 1 记录每个来源 / 联赛季 / 端点 / fixture / 阶段单元的
attempts、结果和上次尝试时间，成功回执幂等跳过。空响应最多首抓＋2 次补抓，补抓间隔至少 7 天；
成功解析的 index 页与 fd 文件记 ok，已审计拒绝行单列 `rejected_rows`，resume 不为这些行重新请求整页；
拒绝行不把批次或 collection_status 标为 partial。响应 errors、解析失败、HTTP 错误仍记失败；正常空响应单列 null，预算/限流停批仍保持 partial。
resume 在每个端点内优先已有未完成单元；no-resume 按所选范围顺序枚举，两者都不清空成功/重试/权限回执。
unsupported 不再重试。HTTP 200 + errors、网络失败、权限不足分别记录 failed/unsupported，网络失败本批不补发；
限流和配额触底保留已完成部分，下一批可 resume。赛前阵容仅在 60–30 分钟窗口尝试一次，记录实际捕获 UTC；
错过窗口写 missed，赛后阵容不能补造赛前可用性。
请求前在限速等待之后再次检查阵容窗口；HTTP 状态独立于响应体读取，非 JSON 的 429 也停批，
401/403 也将该联赛季全部端点记 unsupported。日常 injuries 按各联赛当前供应商季取一页；
默认历史范围按下文 T139 的赛季规则加入已开赛的供应商赛季标签。

T32 引入的 `technical_data.version=2`（T38 扩展为 v3，见上节）仅保留 `state/apif_fixture_index.jsonl` 与
`state/stats_rows_manifest.json` 描述副本、游标、覆盖率和 `state/audit/stats_*.csv`。
`match_stats` / `match_events` / `match_lineups` 按联赛×供应商赛季导出 JSONL.zst，文件名由
`stats-rows-<league>-<season>` 基名、内容哈希后缀组成；同月新内容用新名字，不覆盖不可变资产。
三个行表全部历史版本、身份和空值语义一起保存。原件与 sidecar 打包 `stats-raw-<run_id>.zip`；
原件和行分片同在本批选定的月度 Release（`stats-raw-YYYYMM` 或其序号库，选库规则见下文 T166）。
每批清单为 `SHA256SUMS-raw-<run_id>` / `SHA256SUMS-<run_id>`，
manifest 记录 release tag、文件名、SHA256、大小和行数，数据分支不承载大行表。
只建索引且三张行表均为空时，不生成或上传行表校验清单，`checksum_asset` 省略（读取也接受空分片时为 null）；
索引、游标、覆盖率和审计仍正常发布与恢复。原件目录为空时同样不生成或上传 ZIP 和原件校验清单。
默认 `restore_feeds` 只恢复索引、清单、覆盖率和审计；`check_stats` 在这种模式只验索引。
`zucai stats restore-rows --db data/zucai.db --archive ../cloud-data --release stats-raw-202611`
按持久清单下载、解压、逐分片校验后原子替换数据库；`--release` 也接受 `stats-raw-202612-2` 等序号库。
省略 `--release` 时恢复清单中所有月份及其序号库，并核对完整快照。
逐行校验仅在行表装回后执行，旧 version 1 归档仍支持。
同一批次 restore 与 publish 共用临时的按 SHA256 命名的压缩分片缓存，历史分片只下载一次；
发布前仍校验缓存大小、哈希、行数及历史行内容，批次结束即删除缓存，不增加数据分支文件。

版本切换不是自动兼容发布：T31 代码不接受 v2；T32 普通导出拒绝丢弃尚未发布分片的 v1 行表。
真实验收时由审查者协调暂停普通作业（含已排队旧代码运行），完成首次 stats-backfill 迁移和 T32 合入，
确认代码与归档版本一致后再恢复定时任务；并发写锁不能解决格式不兼容。

原件和行分片须先完成上传与哈希核验，再接纳暂存数据库、游标及归档；归档失败整批不入库，
已经发送的请求仍保留配额扣减。手动 stats-backfill 的发布步骤在 collector 成功或失败后均执行，
把归档失败时的 quota-only 状态与错误记录写回数据分支；数据库/游标仍保持回滚。取消或 collector 未执行时跳过，
启动失败且无归档变化时沿用发布脚本的无变更退出。晚班技术步骤 continue-on-error，普通 feeds 可照常发布。
`ReleaseStore` 在当前进程的同一实例内，为每个 Release 读取一次元数据并完成一轮附件清单分页。
后续下载与上传前核对复用该清单。附件跳转后的 CDN 下载使用 GitHub 返回的短期签名地址。
上传经名称、大小和 SHA256 校验后，把确认的附件加入缓存。

**长期库读写重试（T227）**。读库、列清单、下载的每一跳（含流式读取和跳转后的主机）遇到连接失败或
HTTP 500–599 共用一组等待，依次等 2、5、10 秒，最多问 4 次。重试前关闭错误响应。
开始接收正文后断流则从附件原地址重新下载，各跳重新计数。清单里没有文件时直接报缺失，不重列。
4xx 不按此规则重试，已确认的限流按 T91 处理。

上传中断或返回 5xx 时清掉该库的清单缓存，按同样的间隔等待后重新列清单。只有同名、大小和 SHA256
都一致才认作已到，没到才重传，最多尝试 4 轮。大小或哈希冲突时拒绝覆盖，也不删除。
GitHub 返回 502 后可能留下同名的零字节 `starter` 附件，后续同名上传仍会被挡住，须报所有者决定清理。
建库返回 5xx 时等待后先按库名找，仍是 404 才再建，最多尝试 4 轮。建库返回 422 时沿用并发建库的处理，再按库名读一次。

最终失败由出错的动作记录一行，含库名、适用的文件名、错误类名、可用的 HTTP 状态码和尝试次数。
缺附件时加清单份数，同名冲突加附件编号、大小和 `state`。按库名读到 404 不记失败。
日志不写请求地址、网络异常原文或密钥。普通 Release HTTP 异常保留状态码与脱敏后的响应摘录，跳转到外部主机的正文不保留。

Actions 保留 raw/state/stats_assets 90 天。T217 另存其中的原件。采集工作流共用 `write-football-feed-data` 写锁；
独立手动 stats-backfill job 超时 300 分钟，不触发其他 job。API key 和 Release token 仅注入技术采集步骤，
沿用 contents:write；没有新增 cron 或权限。

### 原件搬家（T217）

`Football artifact originals` 接在主干 `Football technical data tail` 的 `workflow_run completed`
事件之后，保留 `workflow_dispatch`。只运行主干代码，不使用上游附件里的程序、脚本或配置。
并发组 `football-originals` 独立运行，权限只有 `contents: write` 与 `actions: read`。只向 Release
追加文件，不写数据分支、不打开比赛库、不把搬家包登记到技术清单的 `raw_archives`。
合并后头几次补采结束要核对是否自动触发。若未触发，报告所有者决定，不自行切换触发办法。

**预留技术还原次数**。先问一次 `GET /rate_limit`，日志记录 `resources.core` 的总数和剩余次数。
只读抓取 `data/football-feeds` 最新一版的文件名及 `state/stats_rows_manifest.json`。
一次冷还原要下载每个 `row_shards` 分片和每个 `injury_receipts` 回执，按两张清单涉及的不同
`tag` 各查一次库、各列完附件。每库有 n 个附件时需 `n // 100 + 1` 页，正好整百也要查最后一页。
按两次冷还原预留 `ZUCAI_GITHUB_RESERVE`。列完库前先按每库最多 1,000 个附件保护余量，
随后按实际页数计算，上传前计入本批新增的附件。每小时总数本身不够时提示所有者决定。
本轮剩余次数不足就正常收尾。开工前、每个日包开始前，以及处理完有新增文件的附件或遇到坏包后，
分别查 `football-feeds.yml` 和 `football-stats-tail.yml` 各自最近 100 次运行，
每个文件请求一次 `GET /actions/workflows/<文件>/runs?per_page=100`。任一运行处于 `ACTIVE` 中的状态就收尾，
包括提前班和手动补采。只略过采集流程的只读时间门（`display_title` 为 `Football feed deadline gate`）。
已发布的产出、未选出原件或所选内容全部已在库里的附件仍记入索引，不逐件查队列。
附件分页总数变化、缺项或编号重复时从第一页重列，最多列三遍。搬家命令统一使用 `ReleaseStore` 的读写重试，
每次请求继续检查预留次数。Actions 附件的 ZIP 接口保留 JSON 请求头。
作业上限 180 分钟，第 165 分钟起不再开新批，为在途上传、回读和摘要留时间。

**选取和恢复**。列出 Actions 全部附件，每页 100 个。按创建日（UTC）分组，最晚处理前天，
优先搬最早过期的组。采集附件只认原件、随附的 `.meta.json` 及 `publication-recovery/`。
原件路径不含 `catalogue` 这一段，且在前三段有 `raw`、以 `tail-raw/` 开头，或第二段是日期且
第一段不是 `state` 或 `data`。恢复包、试采包、核对证据和未知种类整包选取。产出附件仅在
`<运行号>-<尝试次数>` 未作为完整路径段出现时整包选取。排除 `ci-test-shard-*`。
所有原件按长期库内容去重。数据分支里有同样的原件也照搬。

1. 在所有 `stats-raw-YYYYMM` 及序号库找 `stats-raw-originals-YYYYMMDD.zip`。建包月份按搬家时刻，
   包名日期按附件创建日。超过 1.5 GB 时续包加 `-p2`、`-p3` 等后缀。每包配
   `SHA256SUMS-raw-originals-YYYYMMDD`（续包加相同后缀）。从
   `https://github.com/<仓库>/releases/download/<库>/<文件>` 公开取回，先对校验文件运行 `sha256sum -c`。
2. 每包根目录 `index.json` 列 `date`、`parts`、`artifacts`。同一天各分包索引相同。每个附件记
   `id`、`name`、`kind`、`run_id`、`run_attempt`、`branch`、`created_at`、`expires_at`、
   `output_in_data`、`selected`、`skipped` 和 `files`。没有要搬的文件也留一项。
   每份文件按 `part` 从相应分包的 `<id>-<name>/<path>` 取回，再核 `size` 和 `sha256`。
   `part` 为空表示内容已存在，按哈希在各库的 `stats-raw-*.zip` 中查找。
3. 每次从公开下载地址扫描长期原件包，核对整包、索引和成员哈希。整天材料齐备才开始传，
   分包先传续包。所有分包和校验文件都核过才算搬完。中断后从未完成的日期重建，
   相同文件沿用，同名不同内容拒绝覆盖。没有额外的进度文件。
4. 作业摘要给出已搬附件数、文件数、字节数、剩余数、最早过期时刻及新种类。
   坏包按编号报告并继续处理其他附件。下载、解包或回读校验失败，或仍有十天内过期的附件未搬完，作业报错。

### T166 Release 附件库自动换库

GitHub 每个 Release 最多容纳 1,000 个附件。每月第一个技术库仍叫 `stats-raw-YYYYMM`，实验库仍叫
`experiments-YYYYMM`；后续库依次加 `-2` 至 `-99`。月份须为 01–12，`-0`、`-1`、`-02`、`-100` 均不合法。
技术数据和人员探测沿用 UTC 月，实验各入口沿用原来的月份算法；已有库名、附件和历史记录保持原值。

日报班里的 API-Football 和本地 FD 文件导入是两次技术发布，各自选库和提交。技术采集、人员探测和实验发布都在本批
开始时选一次库。从当月基名按序号检查，用每页 100 条的 Release 附件接口
数全现有附件，选择第一个剩余名额不少于 300 的库；剩余名额按 `1000 − 已用数` 计算，恰好剩 300 时仍可选。
此前各库均不足时创建下一个序号库。选库请求经过现有 `GitHubApi` 的额度记账和重试；没有可用序号或选库失败时，
按归档失败处理。一批的原件包、校验单、行分片和伤停回执全部上传到选定的同一个库，中途不换库。
FD 步骤按当时的余量选库，两步可以使用不同的库。
新增行的原件位置和新附件描述记录实际选中的库。大小、哈希、赛事赛季和行数均一致的分片沿用原描述，
随清单保留各自原有的 tag；同一份清单可以引用多个库。新校验单列出该份清单的全部分片和伤停回执。

上传最终被 Release 以 4xx 拒绝时，技术批次原因码为 `RELEASE_REJECTED`，实验记录使用 `release_rejected`。
批次失败处理只涉及当前批次，已发送的请求仍保留配额扣减。FD 步骤失败时保留 API-Football 已提交的技术行、伤停和附件清单。
FD 上传失败沿用原有归档流程记录本批失败状态。API-Football 步骤失败时，FD 步骤照常选库和采集。
下一批重新选库。已上传的不可变附件不删除、不搬移。原有连接失败核对、限流重试和哈希检查继续执行。
恢复、试恢复、进球定价读取分片及伤停回执时，始终使用每个资产描述中记录的 tag，不根据月份反推库名。

技术和实验发布的运行摘要均显示所选库名及已用数 `/ 1000`。计数以选库时完整分页得到的附件数为起点，
加上本批核验成功的新附件；同名复用不重复计数，需要核对上传结果时重新读取附件清单。
技术库的最近一次已知成功名额快照保存于数据分支 `feed_manifest.json` 的
`collection.stats.release_usage={"tag":"stats-raw-202612-2","used":N}`。补采另在
`collection.stats_tail.release_usage` 保留本班记录，同时更新前述公共名额快照，保留其他日常采集字段。
失败批次沿用此前保存的快照；没有实际观测到本次库名和数量时，不推算新值。
日报在「apif 配额剩余」之后照录「技术附件库：`<tag>` 已用 N / 1000。」；缺少名额记录时显示「缺失」，不写 0。
该数字是归档时保存的快照，日报不为显示它额外查询 Release。

### T164-6 技术补采记录表与进度

日班采集和日报后补采在隔离工作区按记录表顺序建立查重和可知时钟索引。每次入库事务成功才把审计行留在内存，
失败时撤回本次行及其查重键和时钟。日班的技术步骤和每个补采保存点各落盘一次。跨保存点沿用本班在内存中的索引。
读取时先读旧的 `state/audit/stats_ingest_audit.csv`，再按编号读
`state/audit/stats_ingest_audit/000001.csv` 等分片。旧文件和已写满的分片保持原字节。
新增分片最多 40,000,000 字节，每份保留原 CSV 表头，记录列、数值、顺序和查重规则沿用旧表。

进度按记录键前三段写入 `state/stats_backfill_cursor/<来源>-<赛事>-<赛季>.json`。
同目录的 `meta.json` 保存版本、熔断、其他进度元数据、分片校验值及合并顺序。
读取时校验并还原原进度对象。旧整份进度仍可读。第一次迁移随下一次成功保存同时写入新分片及清单并移除旧文件，
以后只写字节有变化的进度文件。中断后从数据分支最后一个完整的保存点继续。

feeds 清单按物理文件逐一记录哈希。打包、恢复、试恢复和预测相关读取都带齐冻结清单中的分片，原件和技术行仍按各自 Release 回执核验。
发布脚本按 Git 内容核查本次修改的文件，超过 50,000,000 字节在运行摘要列出文件和大小，
超过 95,000,000 字节拒绝发布。未变动的旧审计大文件不计入。SQLite 表结构不变。

### T153 按赛事并队后的技术行恢复

并队审计 `state/audit/apif_scoped_identity_merges.csv` 随 feeds 清单固定。技术行恢复仅在审计记有成功并队，
且项目 APIF 别名表中同一供应商编号仍是带 `binding_scope` 的 `approved` 条目时，按赛事及开球时间核对适用范围。
规范球队按审计里的规范名在当前库内精确查找。唯一球队行且等于该场对应主客方时，才替换技术行的 `team_id`。
行 ID、供应商编号、原件哈希和采集时刻继续照录旧版本。分片的哈希及原始快照仍验证，恢复库照常检查外键、主客一致性和行数。
缺少依据或身份冲突的恢复失败在统计分项显示「并队后技术数据存档未跟上」，日志记 `SCOPED_IDENTITY_REDIRECT_REQUIRED`。

日班采集、日报后补采、进球定价共用这条恢复路径。进球定价读取同一冻结 feeds 提交的审计和技术清单，
并以恢复后快照核实后台复算库的内容。发布前使用同一并队规则核对历史行，新分片写入核准后的队号，
清单留用到的赛事、旧新行号、审计及批准链接。既有 fd 身份重定向仍按自己的批准清单处理。

### T204 体彩通知定名后的接口编号

按体彩通知定名时，原球队行保留，临时名换成中文名。别名里的
`apif:sfc-notice-renamed:team:<编号>` 保留了这支球队原来的接口编号。
直连技术数据、人员排队、伤停关联、对照提议和人员探测都用 `stats_direct`
核对同一行的标记。它在其他赛事也有效，不给其他赛事新增批准或绑定。

编号必须是正整数，标记只能归一支球队。本赛事绑定、临时名或适用的成年国家队标记
给出不同编号时拒绝识别，主客两侧不能是同一编号。对照提议和人员探测已有的补充证据
也不能盖过冲突。成年国家队标记仍限原有赛事，模型读取所要求的联赛绑定不变。

### T154 球队身份变更的发布前试恢复

手动 `reconcile`（含 APIF、FDORG 和竞彩存量身份校正）、`scoped-reconcile`、`canonical-apply`
完成本地变更后、导出 feeds 之前，把改后的库复制到临时目录。用本班恢复的技术清单、刚写好的并队审计和
每日技术采集共用的 `restore_rows` 试恢复所有分片。只读取本项目 GitHub Release，沿用现有下载缓存和请求预算。
试恢复通过后才导出改后的原库。失败时作业报错，摘要写「并队以后技术数据存档恢复不了，本次没有生效」，
同时在摘要和日志保留异常类型及原始原因。逐行校验失败时，在临时副本清理前记录
最多 20 条失败行的技术表、行号和比赛编号，再从本次拟发布的库补查赛事、主客球队行号及名称。
缺少对应比赛或球队的字段标为未核实。原有按分片汇总的旧球队行号、当前球队行号及受影响行数照常保留。
试恢复即使只发现一条错误也拒绝发布，正常恢复和发布仍在首个错误处停止。
普通并队或竞彩定名导致的旧技术行号冲突会挡住发布，只有 T153 已支持的按赛事并队可以依批准和审计换行号。
`relink-jc`、`relink-fdorg` 只补比赛关联，日常 FD 技术采集在恢复技术行后同步校正球队关联，继续沿用各自入口。


### T143-1 赛前官方首发

主干的 `.github/workflows/football-pregame-lineups.yml` 每小时第 3、13、23、33、43、53 分钟尝试叫醒，也可手动启动。
关口先查本流程的运行列表，排除自己。另有未结束的运行就退出，查不到列表则放行。接力带 `relay=true`，直接放行。
只在看守作业上使用 `football-pregame-lineups` 并发组，不取消在跑的作业，让定时来的运行在排队之前就能退出。

- 普通启动和守满 330 分钟后都用 `python -m zucai.pregame_watch --archive cloud-data --hours 8` 查看未来 8 小时。
  只按跨日开售后未撤下的竞彩比赛和当期 14 场查开球时间，与能否对上接口无关。没有比赛就等下次定时，读不了按有比赛处理。
  有比赛才守，守满后仍有比赛就用本次令牌的 `actions: write` 权限向主干发起同一流程的手动接力。接力启动不重复查这 8 小时。
- 一开始先采一轮，以后对齐 UTC 时钟每 5 分钟一轮。每轮用 `git ls-remote` 检查数据分支，有新提交才在副本里刷新稀疏检出的清单，
  包括赛程、球队、索引、核验关系、目录和额度。更新失败沿用上一份，使用的文件按 `feed_manifest.json` 校验，不恢复数据库。
  原来的采集命令连续 3 轮出错就失败，不再接力。接力请求失败会写进运行小结并标记失败。
- **停止看守**时先在 Actions 取消正在运行的看守，再停用 Football pregame lineups 流程，避免定时重新叫醒。取消和失败不会发起接力。
- `contents: write` 只用于独立的 GitHub Release 日库 `pregame-lineups-YYYYMMDD`（北京时间）。原件按日长期保留，已有附件不覆盖。
  日库与技术补采月库分开，两个检出目录都不保存推送凭据。

- `pregame_schedule` 只看采集时刻不晚于当下的竞彩目录。按比赛编号查曾经开售并保留（`Selling/1/1`）的场次，
  以各场自己最新一条记录判断是否撤下。仍为 `Selling` 就保留，夜间停售、单场暂停（`Selling/2/0`）和跨销售日都不影响。
  另取当前已观测期次里有比赛编号的 14 场成员。
  接口场号优先取技术索引。没有索引时，从技术采集范围内的未赛 `apif:<场号>` 取赛事和赛季，在球队表查主客各自唯一且不同的接口队号。
  两路都只认本场、对应场或所有者核验的唯一同场关系。跨来源核对身份快照、核验时间和两路的全部声明，同一接口场号只列一次。
- `pregame_lineups` 每次先查今天和昨天的附件名，跨午夜保留同场次数和间隔。请求前先存 `ask-*.json`，
  限速等待后、实际发出前再核对窗口。异常中断后已登记但无法确认的请求仍占名额。每个 `answer-*.zip` 的文件名带包的 SHA256，
  包内 `manifest.json` 记录请求与采集时刻、场次、人数和日计数，有安全原件时另存 `lineups.json`。两份附件共用场次和登记时刻。
- `cloud_stats daily` 与 `cloud_stats tail` 在主干的技术行还原后、开始新采集前读取未处理的首发附件。校验包、原件和时刻，
  按采集时刻还原原件元数据，交给 `ingest_apif` 复核索引、写入 `match_lineups` 和技术审计。重复回答沿用原来的去重规则。
  直连附件另存赛事、赛季和主客队号。采集和入库均核对场号、队号，严格按开球前收到的回答计算首发。
  入库按接口场号回查比赛，可未赛或已完赛。直连身份不符或找不到比赛时在技术审计记录原因，每班只重读一次，
  开球满 72 小时仍不符就记为拒收并结清该附件。保留已有赛后行。附件下载或文件校验失败留到下班重读。即使没有新接口请求，新增行也须发布技术分片。
  原有每日班的开球前 30–60 分钟采集保持不变。没有新增或修改表结构。
- `state/stats_coverage.json` 的 `pregame_lineups` 随分片和审计一起发布，记录近期已处理附件、已归档的旧日库、近期请求与采全的场次。
  日报按北京时间昨天的竞彩销售日去重，只算开售过的比赛。体检的完整首发总数覆盖全部赛事，含仅在 14 场中的比赛。
  两处均要求同一次已入库回答的主客首发各有 11 个不同的球员编号、均有开球前的对应行。体检原有的逐年赛前首发记录数保留。
  预测仍由 T164 严格检查开球时间和截点，收到回答时已开球的名单不作赛前证据。
  `listed_utc` 记最近一次成功列出附件日期时的查询开始时间。整个目录读取失败时沿用上次成功时间，旧状态用 `observed_utc`。
  `unlisted` 记这次列不出附件或读不到限额记录的北京日库。`unread` 按日库、接口场号记待重读的回答附件名，
  列出当天附件后重算该日，没列出来的日子保留上次记录。`refused` 记最终拒收的完整回答的接口场号和附件名，随 `asked` 保留 7 天。
  `unanswered` 按日库记只有请求登记、没有同一场号和登记时刻的回答的场次。
- 日报与离线命令 `zucai stats pregame-coverage` 共用清点规则。逐条候选先认开球前采全，再认接口这一路没批准。
  还没开球、有候选但开球后还没重新查过附件库、该场回答待读或首发窗口跨到的任一日库没查清，依次判为「还不能判」。
  接口给了完整首发但最终入库检查没过，判为身份没对上。其余沿用原分类。同一场有多条候选时只计一格，采全优先，其次是还不能判。
  日报总数等于采全、还不能判和没采到之和。还不能判为零时沿用原句。日报不另查附件库。
  接口没给指问过但未采全。到上限没问须有日库的限额记录，点名该场或能证明整个窗口已无名额。
  流程没醒包括窗口内没有请求记录和登记过请求但没有存下回答两种原因。
  被规矩筛掉包括赛季不符、接口不支持、开球相差超过 3 小时、比赛取消或开售后撤下。
  缺竞彩比赛或直连赛事同一时间窗里缺接口比赛，记开球前库里没有接口比赛。登记表未批准技术采集的记接口这一路没批准。
  索引赛事缺少关联、直连路有接口比赛却无同场证明、队号不明等记身份没对上。同窗只用于解释，不能据此认同场。
  核对采集资格时，日报和命令以每场竞彩开球前 5 分钟为截止时刻，尚未到时的只看到本次清点时刻。归档时已完赛的按未赛判，取消的仍筛掉。
  索引只认截至当时已采到的行，同场证明只认截至当时已核验的关系。若唯一可用的索引来得太晚，记开球前库里没有接口比赛。
  同一场有独立的直连依据时仍认直连。销售日开售总数仍用 `sale_ids(..., day=销售日)`，只有判撤下时才取截止前最后可见的开售状态，
  沿用已保留开售记录、暂停销售不等于撤下的规矩。同赛事有没有接口比赛、赛季范围、接口不支持标记没有历史时点，仍按现有记录判断。
  实际采集挑比赛仍用当班状态。旧版缺球队表的索引投影仍显示旧版日报。

### T139 近期采集和每日链结束后续采

`stats_scope.py` 以 `league_map.json` 的已核实导入赛事和旧范围判断是否允许请求。
`data/api_football/season_coverage.json` 从已归档 `/leagues` 裁出五个覆盖标志和赛季区间，原件与产物哈希见该目录 README。
T219 每日班和日报后补采使用批量请求时，球队统计、事件、首发和球员数据只按游标里的实际权限拒绝停采。
每次开工把这四项因 T30 名单、目录标「不提供」或连续 10 场「实测为空」而跳过的记录重新排队，保留已有凭据和次数。
赛前首发的独立作业和每日班开球前 60–30 分钟的单问也只看实际权限拒绝，赛事登记、赛季范围、窗口和额度照旧。
手动逐项 `stats-backfill` 仍看这三条。按赛事、供应商赛季、端点继续累计连续空答，中途非空则重新计数，满 10 场仍记审计。
单独请求的伤停继续按原有 T30 名单和目录标志筛选，保留原 11 个赛事的口径。

逐场队列取 `apif_fixture_index` 和库内已完场的接口比赛并集，同一供应商场次编号只取一次。
索引继续优先。无索引时校验 `apif:<编号>`、比赛来源、登记赛事、赛季及唯一的供应商主客 ID。
T220 每次日报后补采在写 T181 同场证据前，先在同一事务里为竞彩先到的比赛补接口行。
仅补未取消、独占有效接口编号（取消场次也算认领）、既无接口行也无索引且两队在该赛事各有唯一核准接口队号的比赛。
补行沿用竞彩的赛事、主客队和开球时间，状态为未赛。已有比分的比赛核验后可在同一班排队，未赛的等比分到齐再写证据。
T181 按正式球队编号核对跨来源同场证据，同赛事、主客方向、每来源一行、开球差不超过三小时，且同窗两队没有其他比赛。
已核验组件任一行完赛且有赛果，即可采集被同一对照指向的技术数据。原对照目标保持稳定，非正式球队及冲突仍待核。
新同场证据按实际核验时刻保存到 `result_source_links`，供现有训练读法合并行。赛果来源与 T63 可知时间规则仍然沿用。
日报后补采用已核验原件重试曾拒绝的对照，原件缺失留待核，未变的对照审计不重复追加。
默认赛季在 2022 至当年的基础上，按赛事加入目录中已到开赛日的下一年标签。比如挪威杯从
2026-08-21 起可排入接口标为 2027 的赛季，手动逐项补采仍按该赛季的目录标志选择端点。显式赛季、索引页和 FD 文件按原范围排队。
直连单项回答缺少结束方式，保存 `period_basis=unknown`、`eligible_90=false`、`extra_time_included=false`。
批量回答核对比赛身份后，按该场 `fixture.status.short` 标记四项技术数据。`FT` 标常规 90 分钟，`AET`、`PEN` 标含加时，
其他结束方式保留未知。同一场同一原件的直连行必须使用相同的时段，三个时段字段须相互一致。
其解析版本后缀 `+t139-direct:<供应商赛季>` 保存归档分片所需的赛季信息，恢复时重新校验身份。缺失的索引和赛程原件保持缺失。

`daily --phase recent` 在原 300 次上限内优先在售赛前首发，再逐场处理最近三日窗口的完赛请求。
最近窗口按已完赛比赛的开球时刻切分，最近和较早的比赛分别按开球时间从新到旧排列。
同场处理球队统计、比赛事件、首发、球员四个端点，再处理下一场。伤停继续按当前供应商赛季采集。
手动 `stats-backfill` 保留原端点顺序。日报顶部按归档截点显示去重场次及四项进度，自然年赛事以 1 月 1 日为当季起点，
其余以赛季对应的 7 月 1 日为起点。可请求项采完后展示历史进度，已有的昨日补采量及上次停批原因一起呈现。

所有者账号启动的定时班或手动整条每日链在 `main` 跑完后，由 `.github/workflows/football-stats-tail.yml` 的 `workflow_run` 入口接上补采。
`github-actions[bot]` 用运行自带 `GITHUB_TOKEN` 启动的整条链，
在日报及模型打包步骤结束后，以源运行号和 attempt 手动启动补采。日报被跳过或整条链被取消时不发起这个请求，
请求失败只记运行摘要，不改变已经完成的预测和日报结果。

手动入口先从 GitHub 核实源运行属于本仓库、每日工作流和 `main`，且原始 `actor` 为 `github-actions[bot]`。
源运行尚未结束时最多等 10 分钟，查询间隔至少 15 秒。摘要记录查询次数，到时仍未结束则不放行。
两个入口都要求整条链符合原有规则并确实跑过日报，距下一定时班超过 20 分钟，且没有其他写数据运行排队。
入口按源运行的原始 `actor` 分流。同一源运行号和同一次 attempt 最多放行一次。手动入口的采集只接受本次补采尝试的放行结果。
采集仍单独进入 `write-football-feed-data`，`queue: max` 保留其他已在等待的写入。技术表结构和保存点数据格式不变。
补采只处理较早场次。T164-5 每 50 次请求或约 15 分钟在响应处理完成后保存。人员接口在完整端点处理完后保存，沿用每端点最多五页。
人员采集可以在同一班跨多个保存点继续写库和审计，每个保存点内的人员行、审计记录和 Release 原件指纹一一对应，表结构不变。
同一个采集器保留顺序、分钟限速和整轮时间及额度限制。先按 SHA-256 校验 Release 原件和技术分片，再通过原发布脚本把
数据分支的游标、覆盖统计、请求计数和额度一起推送到同一个 Git 提交。每个原件包按运行号和批次编号命名，原表结构不变。
分支写入以本地已知提交为基准，原件守卫验证通过且远端匹配才发布。上传完成而分支提交前中断会留下未引用的附件，
恢复只从数据分支已发布的检查点读取。每个保存点对应一个独立批次，首次请求前检查排队，再按 T166 用该批开始时的 UTC 月和库余量选库。
本批的新附件都使用选中的库，历史分片继续按原地址读取。只更新结束状态时沿用上次保存的库名和用量。
摘要逐批记录请求、场次、耗时和变更文件字节数。

1. 距下一定时班 20 分钟（UTC 02:20、07:20、09:20）。
2. 已运行 240 分钟，工作流任务上限 270 分钟。
3. 当天剩余 API-Football 配额不足 1,000 次。
4. 每个小批次开始前检查排队。检测到其他数据写入等待或无法核实队列时停止。
5. HTTP 429、现有请求限额或配额等原有停止条件。

续采复用 `stats-backfill` 的恢复、Release 校验与分支发布。补采状态属于独立运行，已结束的每日链的结果和发布时间持续可追溯。

T180 在日报后补采恢复技术行后重标旧直连行。按 `raw_location` 读取已归档的批量原件，校验原件包及响应 SHA256，
并核对比赛编号、开球、主客、赛事和赛季。一个场次的批量证据缺失、校验失败或结束方式相冲突时，保留该场原值，
将原因写入技术采集审计，继续处理其他场次。只更新已核实行的 `period_basis`、`eligible_90`、`extra_time_included`，
沿用原来的采集时刻和可知时刻。保存时复用未变的分片并替换受影响的分片与清单。失败时由下一次日报后补采重试。
已经恢复技术行的数据库副本可用 `zucai stats relabel-periods --db <副本> --raw-archives <原件包目录>` 断网核对。

T187 按比赛和数据项分别检查直连单项原件。优先从该场任一项已保存的批量原件核实结束方式。
即使相应区块为空，也可以只改原单项行的三个时段字段。已知时段的版本保持原样，进度另记批量证据及哈希。
`received` 可能沿用以前的单项回答，不能证明收到过批量原件。断网重标命令从副本同目录读取进度，
同步更新副本进度，输出重标前后的分项原因、混合来源和有行却被标为不支持的场数。
没有批量凭据的单项在本赛季未完成的技术采集之后、普通往年待补之前进入原批量队列。
重新核实结束方式时也检查同场四项内容，实际权限拒绝、额度和停批条件照旧。
正常补采取得非空批量回答后按原版本规则追加，旧单项版本保留。进度文件的 `direct_unknown_period` 按端点统计直连场次中仍没有已知时段版本的数量。
同接口比赛编号后续通过核验索引取得的已知时段也计为已解决。

T164 的完赛批量取数由已核验的探测配置启用。使用官方响应的 fixture 编号、完赛状态、开球、赛事赛季及主客编号核对库内绑定，
再把每个端点区块交给既有解析与入库流程。每行 `raw_sha256` 为整份批量原件的 SHA256，
`raw_location` 为原有 Release 包内路径追加 `?fixture=<编号>/<端点>`。复核时用追加部分定位同一原件内的比赛和区块。
批量事件中的 `Substitution N` 沿响应事件顺序为主客各自从 1 编号，拆分视图再交给原解析器。
事件的 `event:<数组位置>`、时间和球员标识沿用原件。数据库 `raw_value` 记录拆分视图，
档案中的完整批量响应保留上游的原编号。
技术表结构及 `captured_utc`、`available_utc` 的取值规则沿用单问。赛后首发不写成赛前观测。

启用后，覆盖归档的 `fixture_progress` 按物理比赛去重，分别记录本赛季和历年待补场数，并逐端点记录已存、待补、接口不给。
日报「接口不给」表示问过、没给。此前空答的项随同场其他项带回时，有数据就入库，仍空则不动原记录。
只有日报后补采会因空答主动再问，距上次空答满 7 天、累计空答不足 3 次才问。结束方式不明留下的标记不触发再问。
昨日进度按实际补完的比赛估算天数，只为复查空答发的请求不增加补完场数。HTTP 请求数另记。旧 `state/stats_coverage.json` 的版本和 `rows` 仍能读取。

`state/stats_coverage.json` version 1 的 `observed_utc` 与 rows 按 league/season/endpoint/phase
保存 expected/fetched/valid/null/failed/unsupported，以及 requests/null_fields/missed/rejected_rows。
逐场端点分母为已链接 fixture，index/fd 的单位分别为页/文件。null_fields 表示空字段，不能作为 0 值；
不从请求数推算覆盖率。该文件 SHA256 进入 feeds files；daily_digest 仅在异常节照录六项冻结计数、来源链接、
观测 UTC，旧归档没有该文件时摘要字节不变，不重写任何预测/报告/评分证据。

每次补数据保存进度时，`stats_batch` 在接口球队的 `split_identities` 旁写入 `stats_identity.fd_coverage` 的三项统计，同步刷新 football-data 待核清单。
这些数只供排查，不授权并队。

- `fd_club_identities` 记跨联赛自己认但仍待并的组数，以及按原因分的待核组数和原名数。

- `fd_split_identities.pairs` 数有 football-data 比赛且别名为空的球队与另一支持有同名别名的球队组成的身份对。
  名字和别名均用 `normalize_team` 归一，同一对只数一次。`matches` 按前者名下的 football-data 场次累计，两支都有问题时各计一场。
- `fd_suspected_missing` 从 `state/audit/fd_suspected_duplicates.csv` 统计仍在库外的场数，`matches` 为合计，`by_league` 按联赛列出。
  同一联赛代码、同一主客原名的记录按开球时间排序，与本组最早开球相差不到三小时的合为一场。
  组内任一 `fd_match_id` 已在库里，或任一开球前后三小时内（含边界）同联赛有主客依次相符的比赛，就不计入。
  分别用队名及别名比原名和该联赛原名下生效的规范名（`approved` 或 `auto_verified`），都归一后忽略大小写。

`stats_identity.reconcile_fd_aliases` 的直接批准清单仍只读正式 fd 别名文件里
status=approved、approved_by=qw5563680 且审批字段完整的精确名称对。
原名在本联赛没有对照时，存量并队和新比赛入库共用 `identity_fd.fd_decisions`。
按 `normalize_team` 归一并忽略大小写，同一来源其他联赛的生效对照须恰好指向一支正式球队。
两个联赛分别按其他来源同名赛事登记的国家认，国家明确一致且通过上述撞车检查才沿用。
不放宽疑似重复、独立身份和第三方名称冲突的检查。
跨联赛授权、写入规范球队的别名、审计的 `team_id` 和 `identity_redirects.source_name` 均保留来源对照的原名（如 `Paris FC`）。
`check_fd_aliases` 在测试中只读检查同联赛生效的原名和归一名是否指向同一规范名。入库先用原名查本联赛对照。
并到已有身份前，检查原身份 aliases 为空、仅被获准或自动核实的同名联赛组的 fd 比赛引用、主客不同、比赛时段无冲突。
复用 `apif_move.TECHNICAL` 的全场和半场统计、事件、首发、伤停五张表。它们和 `apif_fixture_index` 里属于这些比赛的行须与主客一致，随比赛改球队编号。
旧球队名下挂在别场的技术行、主客不符的行都阻止该队合并。审计的 `alias_source.technical_conflicts` 按表记行数。比赛 ID、原件、技术版本和赛果不变。
删队前用 `apif_move.delete_if_unused` 查库里所有指向 `teams.id` 的外键，包括 ORM 未登记的表。存档人员或库里仍有引用时，审计的 `alias_source.remaining_references` 按表记行数。
人员数据在采集尾段才还原。首次有能合并的球队时，先按 `state/stats_people_rows_manifest.json` 流式核验并读完所有人员分片，
统计 `player_transfers` 的转出和转入球队，以及 `team_squad_snapshots`、`coach_tenures` 的球队引用。每批只读一次，不写入采集库。只有原地改名或没有通过预检的候选时不读。
清单不存在时按零行处理，`people_check` 记「存档里没有人员数据」。清单路径无效、分片取不到、大小、哈希或行数不符时，本批不并队。
`people_check` 记录出错的环节和异常类型，读取分片时还标明表名，不记录下载地址。下次运行重新核对。
每队一个保存点。引用不能迁移、核对未过或违反约束时只回滚该队，审计写原因，其他队继续。成功后才登记并队记录、计数和成功审计。
审计文件与数据库仍同事务提交。
历史分片的 identity_redirects 记录来源联赛、英文名、规范名、前后球队 ID 和审批链接，并对照正式批准清单验证；
兼容旧 Den Haag 三字段记录。跨联赛自动并队另记来源联赛，恢复时核对生效的来源原名、国别、规范身份以及球队行上绑定旧编号的合并标记。
旧分片不覆盖，重新发布时仅允许核实过的身份对应的 team_id 差异。
**补充规则（所有者 2026-11-19 同意改跨联赛合并规则）。**
(1) *两级联赛一起并*：同一个英文名在两个联赛都有 approved 条目且指向同一个规范名时，原身份在这两个联赛的 fd 比赛一起并入；
只批了其中一个联赛且另一联赛未通过 T209 检查的，仍拒绝。同场冲突检查按联赛分别做。
(2) *规范名无主时原地改名*：库里没有任何身份（队名或别名）占用规范名时，不合并，直接把 fd 原身份改名为规范名、
英文名记入 aliases；身份 ID、全部比赛（含欧战等非 fd 比赛）、来源绑定与技术行都不动，所以不产生 identity_redirects。
前提是该身份有 fd 比赛的每个联赛都已有指向同一规范名的 approved 条目，且英文名没有被别的身份占用。
审计行 `reason=renamed`、`matches_rekeyed=0`；批次报告新增计数 `renamed_teams`。原地改名只读正式批准清单，不推断队名。
(3) *同一场比赛两家来源各存一份时，连起来再合并*（所有者 2026-11-19「先修复第一条」）：一家俱乐部在库里是两个身份时，
导入程序认不出 API-Football 的一行和 football-data.co.uk 的一行是同一场比赛，两份都留着；合并时「同联赛三小时内规范身份已有比赛」的检查因此拒绝。
现在这一对比赛如果同时满足：另一份来自 apif 且还没有链接；两份都有赛果且比分相同；按合并后的身份套用导入程序自己的对场规则
（`fd_apif_counterpart.find_apif_candidate`：主客完全一致，或 apif 一侧是占位身份而另一侧完全一致，候选唯一、来源绑定唯一）能通过，
就照常合并，并写上导入程序平时写的那个指针（apif 行的 `counterpart_id` 指向 fd 行）。两行比赛、两份赛果、技术数据版本都不删不改；
训练沿用既有的链接规则，同一场只取一份。批次报告用 `linked_fixtures` 统计这类指针。
(4) *14 场名单自带赛程*：对同联赛三小时内的 500 网记录，按并队后的主客身份调用 `apif_reconcile._sfc_projection`。
只有未开赛、无赛果、无出入指针、联赛和主客一致、开球时刻完全相同，且期次快照逐项证实为 `sfc_own_fixture`，才认作同一场。
保留两行，不改名单、不写指针。`sfc_same_games` 在批次报告里记对数、在审计的 `alias_source` 里记两行比赛编号。其余同时段冲突照旧拒绝。
第三批 apif 规范名更正保留 approved_by / approved_utc 等原字段，approval_pr 由单链接扩展为按先后顺序的链接列表，
每个链接仍必须是本仓库 PR / 审批评论，原审批链接不丢失；Metz 112 原正式文件无条目，按第四批新增一次。

### T167 补采出错待核与 FD 上下文

补采按比赛、端点和阶段记录 `response_errors` 及 `last_response_error_utc`。只有收到并保留可核验原件、
解析或关联拒绝该回答时才累计。未取得回答、服务失败和限速照原规则计请求和保留诊断。
首次补采把旧进度中已知拒绝原因、有对应原件的记录按原尝试数迁移。累计三次后进入「出错待核」，
保留理由和原件，每隔七天允许一次重试，成功后清除待核。普通日班取数沿用原有调度。

本赛季可请求项、人员资料、往年覆盖窗沿用现有先后。往年依次处理 2025、2024、2023 等赛季。待核项已到重试时间时也不阻断后续队列。
`stats_progress` 和 `stats_coverage.json` 的 `fixture_progress` 分本赛季和历史记录
`review_pending` 及 `review_pending_by_endpoint`。按物理比赛去重。某场仍有普通缺项时照常计普通待补一场，
只有待核项的比赛单列，待补场数和预计天数均排除。无待核时保留旧版日报写法。
覆盖汇总的 `rows[].error_review` 按端点单列原 `failed` 中已转待核的记录。

FD 日班与普通比赛信息刷新检查原件哈希、来源 URL、响应参数和页码。`fixtures?ids=…` 批量页通过检查后
由比赛信息刷新跳过，报告记录 `context_batch_pages_skipped`。批量技术的解析和存档继续由技术采集处理，
日期页、联赛赛季页仍按既有规则刷新。

### 既有赛程与赛果存储

T08 增加 `closing_odds`，不改变既有 timestamped `odds`。FD 导入每行独立 SAVEPOINT，
文件内合格行在一个外层事务提交。错误行有行号、原件哈希和原因。缺失或无效的 Time、无赛果仍拒收。
仅比分入库（`fetch_fd`）开启 `resolve_dst`。夏令时重复或跳过的本地时刻取两个候选中较晚的 UTC，
避免提前用到截点之后才可知的比分。时区核验、身份核验存档和技术统计仍拒绝这两类时刻。
`state/audit/fd_dst_resolved_rows.csv` 按联赛代码、行号、原件哈希去重，记下两个候选及所取时刻。
`dst_resolved_rows` 统计本次范围内用此规则换算的行数，重复回放同一原件仍计数，审计只写一次。
同联赛、规范主客和三小时内的 jc 比赛优先；只补空 counterpart，不覆盖官方比分。
身份不完整且存在同联赛同时间官方场次，或有反向主客冲突时隔离。读取历史与直接拟合亦拒绝已知的 jc/fd 重复。
当前赛季核验得到的别名跨历史赛季使用，球队沿革仍须人工维护。历史结果固定延时只属于 assumed。

T09 用 `FootballDataOrg` 下载原始响应，用 `ApiGame` 传递 UTC 赛程和常规时间比分。
`fdorg_ingest` 以联赛和本源**数字球队 ID**解析别名，优先链接同一联赛、同主客、开球相差不超过三小时的
`jc`，其次链接 `fd`，不覆盖其比分。只匹配一队或主客冲突的候选隔离到
`fdorg_suspected_duplicates.csv`。新比赛的键为 `fdorg:<数字比赛ID>`。预定比赛没有
`Result`；历史导入须显式标为假设，增量使用抓取时间，比分更正按 T03 规则重新计时。
`lastUpdated` 和返回的赔率字段都不进模型。若可信观察显示开球后比赛仍未结束，历史假设不可早于或等于这次观察。
读取训练历史和直接拟合均拒绝三个来源间已知的同场重复。较高优先级赛程晚到时，如果 fdorg 场次只有部分球队
已对齐、主客颠倒，或临时球队身份无法排除同窗候选，会报告比赛 ID 并阻止这些身份进入同一训练集。

T24 补充 fd 后到的路径：只有同联赛、开球相差不超过三小时、规范主客球队 ID 完全相同，
且两侧均唯一、没有不同 counterpart 或其他比赛占用时，才把既有 fdorg 的 `counterpart_id` 指向 fd；
fd 行照常保存；按最终保留的开球时刻复核链接，后续改时超出窗口时隔离，旧观察不改变原时间规则。
fdorg 重采确认该链接，不更新 fd 比分，也不重写原 fdorg 比分/可知时间。
jc > fd > fdorg 优先级不变；多候选、反向主客或已有冲突链接仍隔离，不使用名字匹配。
fd 两张拒绝/疑似重复 CSV 保持 `(行键, raw_sha256, reason)` 去重，行键为联赛代码和原件行号。
fdorg 两张表改按 `(provider_match_id 或 row_number, reason, candidates)` 去重：优先数字比赛 ID，
解析缺 ID 时回退原件行号。响应中的易变字段会使原件哈希变化，因此 fdorg 忽略 `raw_sha256` 判断重复，
保留首次出现行的原件哈希作溯源；原因或候选列表变化时仍追加。四张表既有历史行（含重复）均原样保留，
只阻止重复追加，不改写首次证据。
`workflow_dispatch operation=relink-fdorg` 调用 `cloud_feeds backfill --relink-fdorg`，入口拒绝本地和 schedule，
不注入凭据、不联网、不执行回填下载。它扫描同窗存量对，只补 counterpart，遇 jc 候选亦跳过；
清单和补链/跳过原因写入 collection 与 Actions 摘要。沿用写锁、归档恢复校验和冻结预测哈希校验，
不删比赛、不改赛果/可知时间/训练选择；再次运行新增链接为 0。

T10 新增 `ApiFootball`、`apif_quota`、`apif_ingest`、`apif_command`、`apif_verify`；复用 `ApiGame`，
不新增表或列。来源 `apif`、主键 `apif:<fixture_id>`，球队绑定 `apif:<league>:team:<id>`，
未知球队名 `apif:team:<id>`。别名三状态复用 T08 规范查找，数字ID负责本源身份。
入库按 jc > fd > fdorg > apif 选择同一比赛，已知同场只链接，不覆盖高优先级比分。
竞彩先到的比赛在入库时仍只链接，补采时由 T220 另补一行接口行，只用来问技术数据，不带比分。
取消/延期/腰斩保留 cancelled 场次且无结果，判罚/弃权拒绝。历史结果须显式 assumed，日增量为 captured。
配额在数据库外的持久JSON中提前扣减，以线程锁和文件锁串行化请求；合法每日响应头更新剩余额度，
即使正文无法安全归档也不丢失该配额观察。分页全部读完后一次核对完整集合并提交，失败保留原始分页。
为保持 T09 既有函数不改，CLI 通过新增 `apif_cli.extend_cli` 注册和路由，训练 guard 通过
`apif_guard.extend_guard` 扩展；原来的函数体保持不变，直接 Model.fit 与 read_history 均获得四来源重叠保护。

T40 补充 API 先到、竞彩后到的路径：后续 apif/fdorg 再入库时，仅当既有行仍为本源独立行、
本身没有 counterpart 且未被其他比赛声明，并存在唯一同联赛、同向规范主客球队 ID 完全相同、开球相差 ≤3 小时的 jc 行，
且 jc 同样没有 counterpart、未被其他比赛声明，才设置 `jc.counterpart_id=<API match_id>`，outcome 记为 `linked_late_jc`。
多候选、主客相反、任一侧被占用或已有不同链接、`apif:team:<id>` / `fdorg:team:<id>` 临时身份继续隔离；不按名称猜测。
此路径沿用 `linked_existing` 的官方优先语义，API 自己的 Result 不覆盖竞彩赛果。

`workflow_dispatch operation=relink-jc` 调用 `cloud_feeds backfill --relink-jc`，拒绝本地、schedule、
`--relink-fdorg` 及来源/范围参数组合。离线扫描 apif/fdorg 存量并应用同一精确规则，只更新 jc 的 counterpart_id；
比赛行、两侧比分/可知时间及其他字段不变。技术数据和伤停继续按 provider fixture ID 保存，特征沿 T34a counterpart 取用。
报告以 `collection.jc` 保存，`state/audit/jc_relink.csv` 逐对列 API/竞彩 ID、联赛、双方 UTC 开球、
linked / already_linked / 跳过原因及候选；摘要列计数和原因分布。审计随 SHA256 清单导出、恢复和校验，
沿用同一写锁、竞彩同步水位与冻结预测校验，不注入凭据、不采集、不训练、不运行记分板或日报。
`predict/pooled.linked_representatives` 按既有优先级排除已链接的 API 行并写 `linked_rows_excluded`；
T111 在每处训练保护调用前，按原保护两层的同联赛、三小时（含边界）和跨来源条件，筛出触发保护的占位身份重叠。
只将触发重叠且自身带占位队名的 apif/fdorg 记录暂不使用。剩余未链接或冲突的记录仍由原
`reject_cross_source_overlaps` / `apif_guard` 拒绝。读取历史时筛查仅用于检查，输出保留原行；每次拟合在按可知时刻选样、
比分冲突扣留及互链去重之后重新筛查。回测评估也排除当折已知的这类标签。原档的身份、比分和可知时刻保持原样。
`placeholder_overlap_exclusions` 记录本次拟合实际排除的比赛及每个同窗对照，写入 `*.train.json` 和运行清单的模型结果。
同班日报顶部按模型和赛事显示近 14 天的排除统计，最多展示 5 个比赛编号；训练失败仍保留独立提示。

T232 只在欧战合池老读法有带时间的同场证明时，随历史行读取库或回放存档里的身份核实时间。
每个截点先按当时生效的证明选代表行，再按 T111 排除占位身份，最后在原重叠检查前筛一次。
仅当 `actual_result_leagues()` 的 15 个联赛中，apif 或 fdorg 行有核实记录且核实时间不早于截点，
又与另一来源的行同联赛、开球相差不超过三小时、至少一支球队相同时，才暂时排除这条接口行。
评估时它不算已知结果。比赛号排序后记入训练表的 `attrs["identity_pending_overlap_rows"]`，
清单非空才写入 `*.train.json`。未发生重叠时仍按比分可用时间选行，不提前使用证明。
没有核实记录、核实早于截点或不在这 15 个联赛内的重叠仍走原检查。

模型元数据改用 `sources: list[str]`，旧可信模型的 `source` 读取为单元素列表。
`training_source_counts` 与范围分开；严格模式或截点过滤后某来源计数可为零，但不能推导模型对未选择来源的支持。
新 T06 冻结 JSON 为 schema 2，`models[].sources` 必须是非空列表；比赛自身仍用单值 source。
每个 league/source 只能被一个已加载模型覆盖，交叠时拒绝；T07 按同一集合匹配。schema 1 旧报告保持可读。
未提供 source 且训练库有多个来源时仍要求显式选择；所有训练保持单一联赛。

T04不改数据库结构。CLI以query_only连接并显式BEGIN固定读取快照，读取既有Match/Result/Team/Odds。
公共build_features函数同样确保SQLite实际事务已开始，刷新已有ORM对象以避免混用旧身份与新比分。
事务结束由调用方负责；Python调用请使用短生命周期、正常autoflush的Session，已有事务会继续使用其快照。
T13将feature_version升为t04-v2，MODEL_FEATURE_COLUMNS的43列及顺序保持不变；仅home_rest_days/away_rest_days
改为赛程开球间隔，其余41列的定义和计算不变。每场有效截点取min(as_of,kickoff)，依赖赛果的历史开球与
结果available均严格小于截点；NULL可知时间不入赛果窗口。performance按source/league/team分组，
H2H按目标主队视角转向；原有窗口n/assumed_n与逐场赛果证据继续保存于meta_列及DataFrame.attrs/metadata JSON。

rest直接从matches按source/team跨赛事选取开球严格早于目标kickoff的最近一场，间隔为目标kickoff减前场kickoff的天数。
scheduled/finished均可，不依赖Result、available_utc或其来源依据，cancelled排除；前场开球可位于as_of与目标kickoff之间。
meta_home_rest_match_id/meta_away_rest_match_id替代原休息窗口n/assumed_n，审计独立记录赛程证据，不附造出的赛果字段。
meta_history_n/meta_history_basis/meta_assumed_history_share继续描述有合法可知依据的赛果历史，保持原含义；
纯赛程休息证据不增加赛果历史数或假设占比分母，strict_availability不排除无赛果的有效赛程。

MARKET_COLUMNS共7列：market_p_home/market_p_draw/market_p_away分别来自普通had最新完整快照；
market_hhad_line与market_hhad_p_home/market_hhad_p_draw/market_hhad_p_away来自独立选择的hhad最新完整快照。
两个玩法的报价时刻均严格早于min(as_of,kickoff)，概率分别按逆价比例归一化；hhad三项必须同一时刻、同一整数line，
禁止跨时刻、跨line或跨玩法拼接。旧market_line删除，market_hhad_line为可空整数；缺完整快照则该组缺失。
这7个市场字段与meta_身份/截点列均不进入43列模型白名单。
生成完成时刻与as_of分别保存。独立导出Parquet、metadata JSON及manifest；不自动写Prediction、不触发训练，
不改变T05/T06现有模型。本次不新增联网采集。历史特征使用当前数据库版本重建；赛果仍按可知时间过滤，
赛程当前版本不能证明其在历史as_of已知，亦无法恢复所有改期/取消版本。休息间隔可能漏掉未采集赛事。
旧T04验收冻结文件保留t04-v1语义，不覆盖。按AGENTS.md第8条，新reports验收只提交README与SHA256清单；
全量Parquet、metadata和逐场证据归档时放data/football-feeds分支或Release附件，并在README记录位置与哈希。

T07在既有 `sfc_issues` 中新增可空 `observed_utc/source_url/raw_sha256/date_basis/snapshot`。
`snapshot` 保存14场原始身份、来源fixture/球队ID、匹配状态、候选ID及已匹配的规范身份。
`mapping_evidence` 记录counterpart或当前公开竞彩页ID对照（附URL、读取UTC和SHA256）；
查找不修改Team，仅确需新增未匹配比赛时创建未知球队。原联赛标签与规范身份标签分别保留。
当前页面移除旧比赛后，重抓同一期复用其snapshot内原ID对照与原读取时刻，再核验球队ID/开球；
新旧ID冲突须人工核对，不因翻页丢失规范身份或创建简称副本。
`sale_end_utc` 改为可空，历史页面没有截止时间就保存null；旧库仅重建该表并保留原期号/截止，
迁移内检查外键，恢复每连接外键开关。`sfc_issue_matches` 的期号/序号/比赛外键关系保留。
抓取在单事务中替换当期最新映射，原始HTTP快照逐次保留，较旧采集不能倒写；官方比赛不被覆盖。
`report sfc` 从经哈希核验的T06冻结JSON取纯模型概率，按当期期次映射及数据库再核身份。
14场概率齐全才计算完整复式覆盖；动态规划每个精确注数保留最大对数覆盖概率状态。
输出冻结JSON内嵌T06证据批次，Markdown/CSV从同一字节载荷渲染，不改变原预测版本和生成时间。
CSV独立保留每行的P2、模式、BET/执行禁用、原预测截点/生成时刻、报告时刻和截止状态。
T26 将期次表与诊断报告加入 cloud_feeds 自动归档，云端路径不创建未匹配球队/比赛，细节见 T26 一节。

时间字段接受带时区的 ISO 8601 字符串或 datetime，统一存为固定微秒精度的 UTC 字符串
（如 `2026-10-31T16:15:00.000000Z`）。不接受无时区的时间。每个 SQLite 连接启用外键检查。
`zucai db init` 只创建缺失的表。业务写入通过 `session_scope` 一起提交，异常时整批回滚。

### `teams`
| 列 | 说明 |
| --- | --- |
| `id` | 自增 |
| `name` | 规范化队名，唯一；外文名称也可保留 |
| `aliases` | JSON 数组，各来源出现过的别名 |

队名匹配使用规范名和已记录的别名。首次观察到的未知规范名会建一条独立记录，
并在 `data/unmatched_teams.csv` 留下首次来源、原名、规范名和 UTC 观察时刻
（`source, raw_name, normalized, created_utc`），供人工核对。清单记录首次观察，
数据库写入另由事务管理。女足、青年队标记保留。

### `matches`
| 列 | 说明 |
| --- | --- |
| `match_id` | 主键，`来源:来源ID`，如 `jc:2026110101` |
| `source` | `jc` / `c500`（14 场名单自带赛程，见「名单自带赛程（T78）」） / `fd` / `fdorg` / `apif`；FD 主键如 `fd:E0:20250815:liverpool:bournemouth`，FDORG 使用来源数字比赛 ID |
| `league` | 联赛名 |
| `home_team_id` / `away_team_id` | 外键 `teams.id` |
| `kickoff_utc` | 开赛时间 |
| `jc_num` | 竞彩编号，如 `周六001`，可空 |
| `status` | `scheduled` / `finished` / `cancelled` |
| `result_checked_utc` / `result_provider` | 最近一次被接受的状态观察时间与来源；fdorg 未结算观察还限定赛果可知时间。旧快照不得倒写比分 |
| `counterpart_id` | 备用源报告的候选体彩ID，或官方记录已经核对的备用ID。只有编号、开球、主客均匹配才将同场归一，并保留既有预测和报价 |

`upsert_match(session, match_id=..., **fields)` 接收完整赛程字段，同一主键再次导入时
更新本次提供的字段。主客队不同，来源前缀与 `source` 一致。

### `odds`
| 列 | 说明 |
| --- | --- |
| `id` | 自增 |
| `match_id` | 外键 |
| `pool` | `had` / `hhad` / `crs` / `ttg` / `hafu` / `euro_<book>` / `asia_<book>` |
| `line` | 让球线或盘口，`had` 为 0 |
| `selection` | 选项，如 `h`/`d`/`a`、`2:1`、`3+` |
| `price` | 赔率 |
| `snapshot_utc` | 抓取时间，同一场可有多次快照 |

`match_id / pool / line / selection / snapshot_utc` 组合唯一。不同采集时间可保留不同价格。

### `closing_odds`（T08）

| 列 | 说明 |
| --- | --- |
| `match_id / bookmaker / pool` | 联合主键，match_id 外键；bookmaker 限 PS/B365/Avg/Max，pool 固定 had |
| `h / d / a` | 完整、有限且大于1的三项收盘价 |
| `basis` | 固定 publisher_closing；没有任何报价时间戳列 |

官方已匹配比赛的收盘价可归在 jc ID 下，但不写 `Odds`；仅覆盖这张独立表的同庄家组。
原始版本保留在 CSV 快照。T15 仅回测对照允许读取此表；模型、先验、校准、T06 报价及球队特征不读取，不能当当前可执行 SP。
T14 将 `closing_odds` 加入 `cloud_feeds.TABLES`，v2 逐行导出/恢复全部来源的五张表；
旧 v1 缺少此表时恢复为空表。共享球队只记全局哈希，其他表另按所属比赛来源计算行数和哈希。

### `results`
| 列 | 说明 |
| --- | --- |
| `match_id` | 主键 |
| `home_goals` / `away_goals` | 常规时间含补时，加时及点球分开处理 |
| `ht_home_goals` / `ht_away_goals` | 半场，可空 |
| `available_utc` / `available_source` | 当前比分版本的最早可知时刻及依据。可核实发布时刻为 published，本次两个数据源默认用实际采集时刻 captured |

历史批量导入可显式传 `--assume-known-after 3h` 使用开球后延时，写作 assumed，并输出实际写入量。
相同比分保留已有依据（含 assumed）和原时刻，按未变化计数。仅来源可核实的 published 时刻可替换 assumed。
比分更正时若缺少新的发布依据，改为新版本的实际观察时刻。
旧库按缺列逐项迁移，有日期但没有标记的旧记录按 captured 处理。既缺日期又缺标记的旧行仍为未知。
取消状态没有比分行。官方日期分页必须完整；单场比分或身份冲突记入 `data/rejected_results.csv`，
其余合格场次继续处理。独立回填命令在有拒绝记录时仍返回非零；仅当请求页全部读完时抛出专门的
`ResultRowsRejected`。T39 云端对各阶段预期的网络、分页和解析错误记录失败，保留已完成的独立窗口，
只发布已完整采集的赛程/赛果；未完成分页仍不部分入库。失败结果窗口不推进 through_beijing。
数据库、I/O 和未预期程序错误仍抛出，不绕过归档校验；独立回填 CLI 的错误语义不变。
拒绝清单随规范化表按哈希保存和恢复。按 `(日期, 比赛ID)` 取观察时刻最新的拒绝，只有同来源的完赛或取消
状态有严格更晚的接受时刻才解除；等时刻冲突和后续页面缺行均保留待补抓。`date_windows` 将未解除的旧日期
加入回看，不依赖该场是否已存在或仍为 scheduled。清单保留历史，manifest 的 `collection_status`、
`pending_result_count`、`pending_result_dates` 表示当前待补抓状态，Actions 摘要明确显示 partial。
旧归档没有拒绝清单仍可恢复。当前云端同步只用 jc 官方源。重跑保留已冻结的预测值。

### `sfc_issues` / `sfc_issue_matches`
`sfc_issues` 的主键是字符串 `issue_no`，`sale_end_utc` 保存采集页所报截止时间。可空 JSON 列 `official_verification` 保存同一期的公告版本、核对时刻、开停售时间及逐字段结论。云端期次 JSON 只在有核对记录时导出该字段，旧归档恢复为空。云端采集摘要的 `official_schedule` 也记录尚无第三方快照的官方排期，供日报选期。
`sfc_issue_matches` 以 `(issue_no, seq)` 为主键，`seq` 为 1..14，
`match_id` 引用比赛。同一期中一场比赛只能占一个位置。

### `predictions`
| 列 | 说明 |
| --- | --- |
| `id` | 自增 |
| `match_id` | 外键 |
| `model_name` / `model_version` | 如 `dixon-coles` / `2026.11.01` |
| `p_home` / `p_draw` / `p_away` | 胜平负概率 |
| `score_matrix` | JSON，10x10 比分概率 |
| `created_utc` | 生成时间 |
| `batch_id` / `mode` / `as_of_utc` | T06冻结批次、prematch/historical_replay模式与数据截止；旧行可空，未知不得算作赛前实录 |

单次预测由比赛、模型名、模型版本和生成时间共同区分。三项概率均在 [0, 1]，
总和与 1 的误差小于 0.000001。比分矩阵的形状由 T05 的模型层校验。

T06加载同来源同联赛的可信模型文件，以文件SHA256标记版本，完整报价只在报告/显式混合实验使用。
`report/batch.py` 生成纯模型预测和逐场排除清单，`report/command.py` 管理事务与开球截止复核，
`report/render.py` 不读取数据库或模型，仅从冻结JSON产生Markdown/CSV并校验清单。
训练/加载、生成和文件输出的时刻分开记录：固定 as_of 后运行模型，再取真实计算完成时间；
导出后和数据库提交前仍须早于所有已预测场次开球，超时则回滚本批并清理自己创建的文件。
比分、赔率、队名的后续更新不改变批次JSON。报告版本只追加，不覆盖。
预测冻件当前通过私有PR保存，不在 `cloud_feeds.TABLES` 中；feeds同步不承担预测报告归档。

## 模型路线

1. **Dixon-Coles**（T05）：每队攻击/防守强度 + 主场优势 + 低比分修正，按时间衰减加权拟合。
   不需要任何外部特征，只要历史比分，适合作为基线。
   T37 在预测时检查单场 rho 合法区间；必要的限制写入冻结元数据和报告比赛行，不回写训练参数。
2. **赔率基准**（T05/T06）：官方赔率去抽水后的隐含概率只作为回测对比基准和期望值分母，不作先验、不默认融合、不进入模型输入。融合实验必须显式开启并以独立模型名另存。
3. **GBDT**（后续）：在特征表上用 LightGBM/sklearn 预测胜平负，再与比分模型融合。

## 评估

T05 在单一联赛和来源内封装 `penaltyblog==1.13.1` 的 Dixon–Coles 模型（MIT）。
每周 UTC 周一前冻结一次参数，只用开球和赛果可知时刻都早于截点的记录。
每支球队的攻防、主场优势及低比分修正从赛果拟合。时间权重使用
`exp(-ln(2) × 日数 / 半衰期)`，默认 90 天。预测元数据保留训练截点、最近可知赛果时刻、
训练场数和 0–9 球截断丢弃的质量。比分矩阵以主队进球为行、客队为列，截断后归一化。
半全场推导以终场比分为条件，近似假定各粒进球均匀落在上下半场。T15 默认对新球队使用训练联赛保守先验；样本不足仍披露跳过。

训练命令按场次选取严格早于开球、三项价格齐全的最后一次 `had` 快照，按倒数价格等比例去水。
三分类 Brier 为三个类别平方误差之和的场均值。校准表汇总胜平负三类的预测与实际频率。
市场覆盖不全时分别报告全体模型、同场模型和同场市场三组结果。市场报价可比每周模型训练截点更接近开球。

评估指标包括对数损失、Brier 和按预测概率分桶的校准。评估只用赛前已知的信息构造预测。

`read_history` 同时读取 `available_source`，NULL 兼容为 `captured`。可知时刻未知的行不入训练或评估。
模型只用严格早于截点已知的赛果；回测按 UTC 周一前一微秒冻结模型，每周单独拟合，市场报价只作对照。
报告的顶层和每个 fold 均有 `assumed_training_share` 与 `assumed_eval_share`；顶层训练比例按 fold
训练样本数加权，评估比例覆盖实际成功预测的比赛。任一已使用训练或评估行不是 published/captured 时，
`availability_basis` 为 mixed，引用指标必须同时引用假设占比。`--strict-availability` 排除全部 assumed
后训练模型，并在同一 JSON 的 `backtest` / `strict_backtest` 中并列提供两种回测。
模型文件和预测元数据保存实际训练样本的 `availability_basis` 与 `assumed_training_share`。

T126 在历史截点读取赛果时，竞彩 `captured` 赛果已有 `fd:` 同场编号且原可知时间比开球晚超过 48 小时，
可以沿用 FD 的开球后 3 小时口径。推定时刻须早于截点，来源记 `assumed`。截点晚于原可知时间后，
沿用原时间和来源。无 FD 同场编号的赛果沿用原采集时间。数据库记录不变。严格模式仍排除这些推定值，
手工指定 `--replay-known-after` 仍执行 T11 的重放口径。
有训练或成功评估用到这类推定赛果时，回测报告 `restored_fd_result_availability` 按比赛编号去重，
列出还原场数和北京时间开球月份。假定占比依旧按实际训练样本和成功评估样本计算。

T11 的 `train --replay-known-after 3h` 默认关闭，与 `--strict-availability` 互斥。`read_history`
在读出后仅对 `captured/published` 且 `available_utc - kickoff_utc > 延时` 的行创建内存重放副本，
将可知时间设为开球加延时，来源标为 `replayed`，并通过 `attrs["replay_delay"]` 保存延时。
时间未知、恰好等于延时、其他来源的行不重放。训练入口只读已有库，不初始化、不迁移、不写赛果。
T06 真实预测路径不应用这项转换，仍使用库中的可知时间。

回测顶层及每折新增 `replayed_training_share`、`replayed_eval_share`，分别按实际训练样本数加权、
按成功预测的评估样本数计算；未知球队等跳过样本不计入评估分母。任一已使用训练或评估行被重放，
`availability_basis` 为 `replayed`，优先于 `mixed`；`assumed` 占比照常独立披露。
模型文件及元数据保留训练重放占比、延时，以及训练命令关联的周滚动回测 `replayed_eval_share`；
单独 `fit` 或旧模型没有关联回测时后者为 null，不声称是最终模型的独立留出结果。
**带 `replayed` 的指标只能叫“开发阶段历史回放”，不能当作前瞻验证。**

报告顶层及每折的 `uniform` 使用与模型完全相同的成功评估集，主/平/客概率各为 1/3，
非空集的对数损失为 ln(3)，三分类 Brier 为 2/3；空集保持 n=0、指标 null。
这是固定参照，不是误差的数学下限；市场基准仍单独报告，不参与拟合。

## T14 云端持久化

`apis` hosted job 与可选 `sporttery` 自托管 job 使用工作流级 concurrency
`write-football-feed-data`；sporttery 依赖 apis 完成后才 checkout 数据分支，避免基于同一个旧快照写回。
手动 sync 时 apis 跳过；verify 在 apis 内执行只读恢复。
`FOOTBALL_FEEDS_RUNNER` 是单标签字符串（`football-local`），直接传给 sporttery 的 runs-on，变量为空时跳过。每次写回先提交，再
`git fetch origin data/football-feeds`、`git rebase FETCH_HEAD`、普通 push；冲突保留原件及竞彩增量恢复包 artifact 并失败。
运行目录按 run ID/attempt 隔离，Windows 步骤用 Git Bash 和 setup-python 3.12。
API 模块按需导入，竞彩与 verify 不加载 Unix-only API 配额锁。

`state/{teams,matches,results,closing_odds}.jsonl` 与 `state/odds/YYYY-MM.jsonl`
保存原始规范化列；月度展示 CSV 按 UTC 开球月分组，同时含 `source`、UTC 与北京时间。
manifest v2 的 `sources` 包含各来源 matches/results/odds/closing_odds 行数和按全列稳定排序的
JSONL SHA256，`files` 覆盖所有表、CSV、配额、审计及候选；旧 v1 可恢复并在下次导出升级。
校验在替换目标数据库前完成。API 单源/单窗口失败保留已完成结果，导出 collection=partial；
`through_beijing` 只由竞彩同步推进，防止 API 运行跳过官方历史补抓。

工作库旁 `data/state/` 与数据分支 `state/` 一一映射：配额是 `api_football_quota.json`，
审计是 `audit/<source>_*.csv`，候选是 `alias_candidates/{fdorg,apif}.json`。
T42 竞彩完整清单与跳过审计改存 `state/audit/jc_catalog/<YYYY-MM>.csv`、
`state/audit/jc_skipped/<YYYY-MM>.csv`，月份仅取 `captured_utc` 的 UTC 月，不按营业日或北京时间分片。
每次采集只写对应月的两个文件（空响应保留字段头），字段与原去重键不变；缺采集时刻拒绝写入，不借机器当前时间。
旧 `jc_catalog.csv` / `jc_skipped.csv` 属于 2026-11，保留原字节、不迁移、不再追加；
11 月写入仍对照旧记录检查同键冲突与重复，避免把旧记录复制进新分片。
分片按精确的目录/月名白名单进入 manifest SHA256 清单，导出、校验与恢复保留原字节；恢复时清理本快照之外的旧月份，
只处理这两个目录下合法月份 CSV，不动其他文件或赔率分片。
竞彩兼容的旧拒绝清单保留，并同步到 audit；未知球队清单按来源拆分。恢复这些状态后
继续追加/去重，不把每天的配额重新置零；原始响应和运行期 lock 文件不进入数据分支。
候选只来自本次成功完整响应与 jc 身份的双向唯一方向图；解析拒绝的范围不生成候选，
同次运行完整响应先按联赛合并、按比赛 ID 去重，保留跨窗口的竞争边。任何相关 jc 比赛的
±180 分钟邻域未被成功完整响应覆盖时，本次该联赛延后核验，避免边界别名成为传播锚点。
已确认别名作为锚点，待审候选从不作为锚点或自动入库配置。不同批次证据保留，
跨原件同 ID 身份冲突、候选与正式别名冲突、多个候选 ID 指向同一规范名均需人工复核。
竞彩逾期未结补抓仅查询 jc 所有的场次；API 赛程不会触发永远无法由竞彩解除的补抓。
T26 起 sync / apis 把本轮 collection 按来源合入恢复的 manifest，未运行来源原样保留；
新记录含 run_id / observed_utc，表示各来源最近一轮，非同一批采集。collection_status 汇总保留状态及待补抓记录；
Actions 步骤摘要仍只列本轮，完整历史保留在 Actions，manifest 不是历史运行日志。其他手动操作的口径不变。

没有数据库迁移；T14 不改变解析、去重、比分可知性或训练输入。

### T108 原件完整性与恢复

同目录的 `.meta.json` 是原件字节的独立 SHA256 凭据。发布脚本先核查实际暂存区，再以拉取后的远端版本为基线核查每次推送的候选提交。
已存原件和凭据只增，新增原件须与同名凭据一致。拒绝时记录文件名，已配置的恢复附件目录保存校验记录及差异补丁。
正常的表、预测和报告导出仍走各自的校验。每班恢复采集库或预测库后另核对原件与凭据，失配写入步骤摘要；日报只在有失配时显示数量。
这项自检是提示，归档清单本身的严格恢复校验继续执行。

原件自检按归档中的 `.meta.json` 查找凭据。数据分支的这类凭据位于 `state/` 和 `acceptance/`。
`experiments/` 的 `SHA256SUMS` 由实验流程核对。日常发布为已有 `acceptance/` 的归档追加 `acceptance/** -text`，
使新检出的原件保留 Git 中的字节。带固定基线的候选发布保留现有属性规则。

Windows 采集机的 `sporttery` 自检会自动处理旧工作区的纯换行差异（T127）。发现哈希失配时，只有该已跟踪文件
现行规则为 `-text`、索引字节符合凭据且工作区 CRLF 转为 LF 后与索引逐字节一致，才重新检出这一个文件，保留索引原样。
写回后再次核对哈希，通过时在步骤摘要和日志中写「已按换行规则重新检出」及路径。其余失配仍报 `sha256_mismatch`。
Linux 班次和手动 `archive_originals scan` 命令继续只读核查。

手动重新检出可作为备用。先快进到含新规则的提交，暂停使用该工作区的采集并确认 `acceptance/` 没有暂存改动，
再在数据分支工作区用 Git Bash 执行下列命令。旧副本留在工作区外，已跟踪文件按现行规则重新检出。

```bash
acceptance_backup=$(mktemp -d ../acceptance-before-t118.XXXXXX) &&
  mv -- acceptance/ "$acceptance_backup/" &&
  git ls-files -z -- acceptance/ | git checkout-index -z --stdin
```

审查者从默认分支手动执行 `operation=repair-originals`。从当前数据版本的 Git 历史找最近仍与当前凭据哈希一致的原件，
恢复原件并更新 `feed_manifest.json` 的对应引用和 `state/audit/archive_originals_repairs.csv`。无法找到的原件只列在报告中。
发布前重新复算历史凭据、审核清单改动和审计；正式归档基线变化时停在发布前，附件留存现场。
已有 `.meta.json` 的补充页同路径替换或删旧页也会被保护拦下；这类旧采集流程需另行适配追加版本路径。

## T22 按套餐配额与手动权限探测

`state/api_football_quota.json` 延续 `date_utc`、`used`、`remaining`，新增：

| 字段 | 含义 |
| --- | --- |
| `limit_day` | 服务端每日上限，响应头优先；未知时 100 |
| `plan` | `/status` 返回的套餐名，未知为 null |
| `observed_utc` | 最近成功接收配额头或 status 的 UTC 时间，旧文件为 null |
| `limit_source` | header / status / stored / fallback，摘要显示 fallback 为「回退」 |
| `current` | 最近 status 的服务端已用次数，未知为 null；不同于本地 used |
| `status_free` | 两次 status 计数对照的结论：true / false / null（未知） |
| `status_checked_utc`、`status_evidence` | 计费对照时间与两份原件 SHA256；结论可查证 |
| `recovery_status_date_utc` | T128 保存最近一次被挡后查询套餐状态的 UTC 日期，成功和失败均占用这一次机会 |
| `subscription_expires_utc`、`subscription_observed_utc` | T128 保存最后一次有效订阅到期时间及观察时间，旧归档可缺省 |
| `quota_drop_recheck` | T138 保存当日额度骤降、阻断状态和 `/status` 复核事件，旧归档可缺省 |

`used` 记录本地所有实际尝试，包括失败与 status；服务端剩余额度以每日响应头为准。
请求前持锁预占；`reserve=10` 不变，本地日上限为 `min(limit_day, ZUCAI_APIF_DAILY_CAP)`，未设置时等于套餐上限。
UTC 换日清空日计数、剩余额度和当日骤降复核记录，保留最近套餐信息。上限或套餐变化时清除旧计费结论。
缺失 remaining 时用 `limit_day-used`，已有剩余额度不因缺头补满。旧三字段文件继续读取并标记回退，
无效状态拒绝重置。`verify` 使用不依赖 fcntl 的 `apif_budget` 校验新增字段，Windows 路径不加载配额文件锁。
配额头先校验，安全原件随后落盘；配额校验错误延迟到落盘后抛出，认证回显等不安全原件仍拒绝保存。

`probe` 仅允许手动 Actions，固定允许两个欧战与原有九联赛、2021 至当前 UTC 年，
默认 3,848 / 2021–2026；每范围一页，不调用比赛导入器或别名核验。
先做两次 status 计费对照；只有持久结论为不计费时，后续 `apis` 和 apif `backfill` 才开头刷新一次 status。
status 审计逐次记录 `http/outcome/reason` 和可用的原件 SHA256；旧八列记录原子补列，原值保留。

T128 为日常采集增加恢复检查。已用次数达到记录的服务端每日上限时，配额锁内登记 UTC 日并预占一次
`/status` 尝试。失败同样保留尝试记录，应答通过原有安全归档检查后留存。有效状态更新额度后再次走原配额检查，
当班只在额度可用时继续。套餐到期时间取有效 `response.subscription.end`，缺失或无效值不改变已有观察。
日报顶部按实际到期时刻判断是否提醒，显示北京时间到期日，并读取当班的额度下降和服务端上限阻断证据。

T138 在每日响应头上限比原记录更低且已用次数达到新上限时登记事件，允许一次 `/status` 越过该服务端额度阻断。
有效回执的 `limit_day` 高于本地已用次数才解除骤降阻断，按回执更新 `limit_day` 和 `current` 后重新检查原配额规则。
上限仍过低或复核失败时维持阻断。每班最多尝试一次，每个 UTC 日最多 8 次，成功和失败均占尝试次数。
日常赛果与当天技术数据共用复核机会。T139 日报后补采按自己的额度停止条件执行，等后续日常采集复核。
复核保留头部的上限、剩余额度、本地已用次数和可用的原件 SHA256，以及复核时刻、运行号、套餐、日上限、
服务端已用次数和结果。复核失败使用 `QUOTA_RECHECK_FAILED` 并留存失败类别。
旧配额文件如已处于上限骤降后的阻断状态，缺失的原上限和原件哈希记为空值。
日报只读截点可见的当日事件，用北京时间显示最近一次复核，伤停和统计分项使用固定原因码对应的中文说明。

两个审计 CSV 按运行追加；恢复/导出沿用 feed manifest v2 与统一写锁，表行、竞彩同步日期、模型及预测冻结文件保持原值。
probe 不自动改写权限配置。本次按 Claude 的两次真实 probe 更新允许年份和证据哈希；
T20 回填已接入，九个国内联赛仅扩展范围选择，继续使用原导入器及生效别名，不把欧战推断套用到国内联赛。
apif 回填的每季和联赛摘要新增前后对齐率：同一批不同球队 ID，回填前按正式别名及既有数据库绑定统计，
回填后按本轮完整响应联合核验得到的映射统计；该指标不改变身份导入策略。
仅链接竞彩、未形成持久球队绑定的映射，下次仍需按相同证据重新核验，不计入回填前对齐率。

## T23 身份桥接与审批（不导入桥接联赛比赛）

`ApiFootball` 默认只加载非 `identity_only` 联赛；显式身份客户端只加载七个桥接联赛。
日期解析、直接 fetch 和 backfill 均无法把桥接联赛导入比赛库。候选初始状态为
`verification_status=needs_verification`、`verified_utc=null`；Claude 实测后改为 `verified`，
时间逐条取元数据审计，`metadata_probe` 保留 run、数据提交与原件哈希。
`seasons_available` 仍为空；`identity_seasons` 默认仍是 2025、2026，只限定身份核验目标，
不开放比赛导入；T68 第八节第 11 项起 2021–2024 历史赛季（fd 历史覆盖的联赛）也在允许范围，
但仅在显式给出时请求，默认范围不变。

`probe --probe-kind leagues` 只调用 `/leagues?id=`，将 ID、名称、国家、类型及安全原件核对结果
写入 `state/audit/apif_league_probes.csv`。`identity` 必须找到各联赛最新的成功记录，
并与当前候选配置匹配；元数据没有通过时不会发赛季请求。
默认七联赛 × 两季共 14 次 fixtures，不查询 status，不追加分页；分页或解析拒绝使该范围无效。
同联赛完整响应合并后复用 `apif_verify.infer_aliases`。对照是已有 jc，以及 T08 已核验时区、
且双方规范名均为生效别名的 fd 记录；已知同场 jc/fd 对照优先保留 jc，其他竞争记录不省略。
仅已核验正式别名可作锚点，旧候选不参与推断。正式别名、数据库与模型均不写。
输出前还核对所有正式/候选联赛的同源 ID；发现跨联赛规范名冲突则撤回本轮全部新增候选，
审计记为未核验并报告 partial，不能保留恰好先检查到的一方。

候选保持 `state/alias_candidates/apif.json` 原结构，证据含 APIF 比赛 ID、对方比赛 ID、
UTC 差、整季原件 SHA256、元数据 SHA256 和 fd 两份配置 SHA256。
`state/audit/apif_identity.csv` 按运行记录球队状态、来源名、国家、两个赛季出场数和证据。
需实现者把真实运行中的 `auto_verified` 条目保留证据复制进正式文件，经过审查后才生效。
欧战 `same_provider_id` 已遍历所有正式联赛别名，直接复用七联赛的数字 ID；不新增名字匹配规则。

别名状态仍为 `proposed` / `auto_verified` / `approved`。新批准条目附：

| 字段 | 含义 |
| --- | --- |
| `approved_by` | 所有者的 GitHub 账号，非空 |
| `approved_utc` | 带偏移的 UTC 批准时间 |
| `approval_pr` | 本仓库批准所在 PR 的完整链接 |

读取仓库正式别名时，新 `approved` 条目强制填齐并校验三项。显式指定的旧版离线别名文件与底层导入接口
允许无审批字段的历史记录，但一旦出现任一审批字段就须填齐；不编造历史批准来源。
审批清单从只读归档及仓库正式配置生成。建议规范名留空，jc 参考列明确未核验；清单既不是别名文件，
也不参与自动桥接。国家、赛季或完整覆盖缺失会明确披露，不把未知场数写成整季覆盖。

APIF 两张拒绝/疑似重复表选择**汇总表去重**方案：按
`(provider_match_id, raw_sha256, reason)` 去重，原子重写并整理已有重复行；没有合法比赛 ID 的拒绝行
用原件行号区分，防止丢掉不同坏行。不同原件或不同原因保留。fd/fdorg 审计写法不变。
完整采集另写 `state/audit/apif_identity_matches.csv`：只保存联赛、赛季、数字球队/比赛 ID、名称、开球、
原件 SHA256、完整标记和范围行数，供离线计数及评估；不含赔率或赛果，也不用于训练。
该表复用 feed manifest 的 `state/audit/apif_*.csv` 布局，无数据库 schema 迁移。
`apif_identity_scopes.csv` 单独保存每个联赛/赛季最近一次尝试的 UTC、原件哈希、完整状态与行数。
请求前先标未完成，空响应、解析拒绝或请求失败不会遗留旧成功状态；相同哈希重现也更新最近观察。
离线评估先按这张范围表选原件，再检查对应比赛行；没有范围记录的旧归档视为证据不足。

回填摘要新增本次真正新建的 jc counterpart 数、2026 季本次仍隔离的不同比赛数，
以及同联赛 jc ±3h 窗口候选球队对齐率。窗口分母保守包含同时开球的未知球队，不声称全是已确认在售球队。
`aliases evaluate` 只读完整的 2025/2026 范围，比较双向唯一窗口、同队两场一致的候选与现有严格图；
已能严格核验的 ID 不算额外解决。缺范围或行数不完整则 `insufficient_evidence`，不会把无数据当零冲突成功。
输出只作研究结果，即使达到至少 20 支、零冲突，也不改变任何生产身份规则。

### 存量同源身份合并（T23 第 8 项 / T29）

`cloud_feeds reconcile` 是独立的手动 Actions 操作，不接收来源/联赛/年份选择，不访问体育接口或注入体育数据 key；
只在试恢复时读取本项目 GitHub Release。
`apif_reconcile` 遍历 `apif:team:<正整数>` 和 `fdorg:team:<正整数>` 临时行及其有比赛的每个联赛。
T29 的合并授权只来自各自正式文件 api_football.json / football_data_org.json 中的 active 别名：
同一来源数字 ID 在任意联赛为 `auto_verified/approved`，便对它在所有联赛的存量历史生效，
包括“欧战正式别名 → 丹超历史”。不额外推断比赛图、不读取待审候选；数据库里单独残留的绑定不能替代正式授权。
只有 proposed 的 ID 不处理。目标查找复用 `_Teams.one`（规范化 name/aliases）；APIF approved 要有完整批准来源，
FDORG 既有批准格式继续兼容，有审批来源字段时仍校验。两源数字空间隔离，不因 ID 数字相同跨源认队。
导入器的“已有独立身份”拒绝规则保持原样。正式别名须先按下面的传播步骤提交审查，再做真实合并。

`aliases propagate --archive <目录>`（`alias_propagation.py`）校验并只读恢复归档，按临时身份的
同源比赛找出有历史的联赛。只从运行前两份正式文件各自的 `auto_verified/approved` ID 传播，
不读待审候选，不根据名字推断；目标已有 active 条目保持原样，无 active 来源或无临时历史就不写。
同 ID 的多个 active 来源规范名须一致；选原始证据条目优先于已传播条目，其余按来源联赛名稳定排序。
canonical/status 取来源原值，已有目标来源名保留（无则取来源名），不沿用目标旧 proposed 的拒绝原因；
evidence 替换为一条 `{kind: same_provider_id, source_league, source_status, source_aliases_sha256}`，
哈希是本轮写入前该来源正式文件的原始字节 SHA256。approved_by/approved_utc/approval_pr 原样复制；
approved 来源缺审批信息则拒绝传播，不补造批准字段。跨联赛规范名冲突、目标反向别名冲突拒绝本次全部写入。
两份输出全部检查通过后才原子写各文件，第二份写入失败恢复前一份；没有变化则不写文件。
命令逐条 logging 输出改动和来源证明，不改数据库/数据分支，重复运行 0 条；改动先走 PR 再供 Actions 使用。

reconcile 另检查目标的正式落地：APIF 取配置中非 identity_only 联赛，FDORG 取 cloud_apis 的
COMPETITION_CODES 对应配置，分别排除 CUP_LEAGUES。若这些日常采集的非杯赛目标缺少正式 active
(联赛, ID)，写审计 reason=`目标联赛正式别名未传播`、记冲突跳过并保留该联赛临时历史。
欧战仍按既有跨联赛桥接检查；同一临时身份已合并的其他联赛不受这个跳过影响。
本轮丹超/400 由欧协联/400 原 auto_verified 传播为哥本哈根，保留同源 ID 证据；未改 `_Teams.resolve`。
PR #45 评论 6616192600 的 15 个 approved ID 另外按有历史的欧战联赛落地，随后传播新增 6 个联赛条目；
批准字段及来源原文保存在 t29 离线审批 fixture。实际身份合并仍交由审查者在 Actions 验收。

逐联赛前置检查：同源 ID 的各正式来源联赛规范名一致、来源/目标联赛无反向别名冲突；
目标唯一存在且不是临时行、临时 aliases 为空、目标无不同的本联赛同源 ID，当前 ID 未被其他球队占用；
同联赛目标的任何比赛与待移动比赛相差 ≤3h 均算冲突，临时行若被其他来源的比赛引用也跳过。
T41 的竞彩同场例外用已批准的规范球队 ID 替换待移动身份后，复用
`jc_counterpart.late_jc_candidate(..., team_ids=规范主客ID)` 的只读判定，冲突恰为唯一同向同联赛的 jc 行，
开球相差 ≤3h、双方 counterpart 均为空且未被其他比赛声明。反向、多个候选及任何占用仍保留原拒绝原因。
同一联赛/ID 的全部待移动比赛须先检查完，再更新 matches 的 home_team_id/away_team_id、追加来源绑定；
符合例外时在同一事务设置 `jc.counterpart_id=<API match_id>`，API counterpart 保持空，竞彩赛果与 API 原赛果均不改。
身份审计 reason=`merged_and_linked`，同时复用 T40 写入 `state/audit/jc_relink.csv` 的
`outcome=linked, reason=reconcile` 回执；无同场链接的原路径仍为 `merged`。APIF/FDORG 共享此路径，不新增名字判断或放宽训练守卫。

T105 的 FD 同场例外只处理正式别名已核验的 fdorg 占位球队。替换为规范球队后，同联赛三小时窗口只允许一条冲突记录，
该条须来源为 fd、主客 ID 与方向一致、开球是同一 UTC 时刻。两侧均须未占用，从 fd 反查也须唯一指向同一条 fdorg。
同向同刻的 `c500` 行只有在期次行与快照均证明为 `sfc_own_fixture`，且仍无赛果、无来源关联时，才按已知销售名单行保留。
同一联赛的更新若同时需要竞彩和 FD 两种例外，仍按原规则拒绝。
球队名下的比赛全部通过检查后，才更新球队身份并沿用 `fdorg.counterpart_id = <FD 比赛 ID>` 的同场关系。
成功的 fd/fdorg 关系随 `state/audit/fdorg_relink.csv` 归档，reconcile 与 relink-fdorg 共用，重跑按比赛对去重。
训练继续按现有互链去重。同班日报从已核验预测清单的对应 run ID 读取联赛和模型池的训练状态，
失败时在顶部显示名称和简短原因。历史运行、其他批次和晚于日报截点的训练记录不进入该提示。

所有联赛不再引用临时行才删除它；无别名/未批准行保留。SQLite 事务内处理，审计写入失败时回滚数据库；
数据库最终提交失败时恢复两源身份审计及补链审计（原本不存在则移除），任一审计写失败亦回退已写文件，避免失败产物误报成功；本轮不发布。
除上述球队外键和同场 counterpart 外，match_id、开球、状态及其他字段、results/odds/closing_odds/predictions/sfc_issue_matches 均不改，无 schema 迁移。

`state/audit/apif_identity_merges.csv` 与新增 `fdorg_identity_merges.csv` 分开保存任务单九列，
防止相同数字 ID 的两个来源发生审计键冲突。alias_source 包含 kind=`same_provider_id`、provider、
source_leagues、source_entries（原状态/批准来源/证据）、正式文件哈希、目标联赛与 ID；
按 `(league, team_id, canonical)` 保留一行，语义不变时保留原 run_id/字节；冲突解决后的成功更新原行而不重复追加。
为兼容既有手动工作流，reconcile 报告仍放 `collection.apif`，T29 各总数为 APIF+FDORG 合计；
`merged_teams` 计本轮实际移动过的不同临时行，`rekeyed_matches` 计不同比赛 ID（主客都移动也只算一场），
`deleted_teams` 计最终删掉的无引用行，`skipped_conflicts` 只计已有解析结果却未通过检查的联赛/ID。
没有 active 解析结果单列 unresolved_pairs，不计冲突。队表减少数等于 deleted_teams，比赛数保持不变。
恢复/导出仍使用原数据分支格式与全局写锁，竞彩水位不前进；再次恢复及 verify_forecasts 校验后发布。

T29 的 `cup_history` 只读统计 `coverage_before/coverage_after`，与 `aliases proposals --scope cups-history`
使用同一口径：2025-07-01 UTC 起库内 jc 欧冠/欧罗巴/欧协联球队（任务单基线，不等于实时销售状态），
分别计库内不同 match_id 少于 20、少于 60 及 20–59 的球队数；少于 60 是包含少于 20 的累计数。
两源临时身份数含无比赛的行，欧战出场按球队/比赛计，双方均临时的一场计两次；均含所有比赛状态，
不是训练样本数，不改训练筛选。清单只读，因此本次合并/重定向/冲突跳过均标 0；reconcile 摘要给实际本轮数及前后覆盖。

`cups_history_proposals` 复用 `aliases_snapshot` 校验/临时恢复数据分支，输出 manifest SHA256。
只列仍临时、欧罗巴/欧协联合计 ≥10 的 APIF ID，按合计降序/数字 ID 升序，一 ID 一行，原名取杯赛审计。
赛季按既有 7 月换季从开球日期分组；近两季相对于归档 `through_beijing`，不使用运行当天时间。
对手参考只接受库内 jc 身份或正式 APIF/FDORG active 别名精确对应的规范队，最多三个；不列同窗比赛，规范名填写格保持空白。
另列未授权 fdorg 身份（原名取 unmatched 审计），末尾附没有 APIF 正式/持久绑定的 jc 欧战球队及 fdorg 正式别名。
只写新的 Markdown，不覆盖已有文件或写入归档；参考列不影响任何绑定判定。默认 T23 清单和导入器 `_Teams.resolve` 不变。

`apif_cup_aliases.csv` 改为按球队状态和语义证据去重并整理旧重复行：比较 evidence 时递归忽略
`seen_utc`、`sidecar`，保留首次原始证据供追踪；不同 raw_sha256、规范名、状态或实际匹配依据仍保留。
不修改 fdorg 的别名审计写法。身份合并审计走既有 `state/audit/{apif,fdorg}_*.csv` 归档白名单。

## T15 评估与参数文件（无数据库迁移）

T16按所有者选择的A1采用策略绑定：`model_readiness` 不再要求训练库与评估库SHA256相等；
仍核对相同来源集合、累计非重放训练策略、半衰期、先验方法、校准开关、模型训练截点不早于参数选择时刻，
以及证据在预测时已存在且覆盖最新两个完整季。门槛数值及BET禁用保持不变。
训练模型保留旧 `database_sha256` 兼容字段，同时保存 `training_database_sha256` 与
训练时配置中的 `evaluation_database_sha256`；T06优先读回模型保存的评估库哈希，模型未保存该值时
才回落到预测时配置。P2策略与证据检查仍使用预测时配置。冻结JSON保留两个哈希，模型表并列显示，
并在不同时标注“评估库 ≠ 训练库”。旧冻件没有新字段时维持原渲染；配置更新不回写旧报告。

参数文件按显式 `--params-file`，或 `ZUCAI_PARAMS` → 当前目录 → 源码相对路径定位；
条目及P2所需证据字段先校验，错误使用点名联赛与字段的ValueError。找不到文件时90天回落会记录WARNING与尝试路径。
参数来源增加 `params_path`；显式校准诊断须指定独立参数输出文件，不能写入任一默认候选路径，
包括尚不存在的 `ZUCAI_PARAMS` 目标，比较前统一展开用户目录并解析相对路径与符号链接。
`train --predictions-out` 将完整逐场记录写JSONL，`evaluation` 区分默认/严格回测；stdout只留汇总或文件引用，
不改变 `evaluate()` 供选参使用的完整返回值。

赛季边界改为按联赛配置的分段表：日职/JPN在2025及以前按自然年，2026年1–7月标签 `2026T`，
2026年8月起按8月换季标签 `2627`。过渡季不能成为完整评估或选参季；最近完整季回溯和新选参验证均跳过它。
2025选参窗口仍在2026年1月1日冻结，但验证从2627的2026年8月1日开始，不能用过渡期赛果回选参数。
旧已发布日职窗口标签 `2026` 只在训练配置兼容层映射为 `2026T`，不改写配置字节或旧冻件。

`predict/seasons.py` 定义 UTC 跨季/自然年边界，`backtest.py` 在价格表与结果历史分离的前提下，
按周或月冻结、跨季累积训练，并输出赛季、总体、同场收盘、未知球队及 jc 链接子集。
`predict/tuning.py` 从赛季 S 的完整 monthly walk-forward 选择半衰期，仅在 S+1 验证，
最终另跑 weekly，`predict/parameters.py` 原子更新 `data/model/params.json` 的选择时刻、窗口、
数据库哈希、来源、先验政策及 P2 门槛证据。最近两完整季的规则见 README 评估一节。
`predict/calibration.py` 只接收训练折预测平局概率、实际赛果和时间衰减权重，拟合单个log-odds截距。
默认是否开启只由选中候选的S季未校准平局偏差决定（绝对值>3个百分点），S+1不能回选开关。
每个验证季的半衰期和校准开关分别冻结；CLI覆盖各自独立，模型元数据记录实际值及来源。
训练入口只读同一数据库快照；模型输入只含球队身份、比分和可知时间。赔率不进入先验或选参。
未知球队按最弱四分位攻防向联赛均值收缩50%，沿用训练集的主场优势和低比分修正；
T37 将预测时的非负约束扩展到已知球队：设当场进球强度为 λ、μ，rho 合法区间是
`[max(-1/λ, -1/μ), min(1, 1/(λμ))]`，对应 00 / 01 / 10 / 11 四格的修正因子非负。
采用方案 A，仅限制当场计算使用的 rho；不修改模型保存的 rho、攻防、先验、半衰期与平局校准。
强度直接取 penaltyblog 同一底层计算函数的返回值，避免两套指数运算的舍入差异；若合法边界仍产生
极小负值，至多将 rho 向零移动 8 个浮点可表示步长并记录次数，仍无效则按原检查拒绝，绝不直接把负格填零。
元数据记录 `rho_clipped/rho_before/rho_after/rho_legal_interval/rho_clip_reason/rho_roundoff_steps`；
原因是 `outside_legal_interval` 或 `boundary_roundoff`，无调整时原因 null；未知球队保留兼容的
`prior_rho_clipped`（仅未知球队调整时 true）。报告比赛行标「低比分修正受限」及前后值，Actions 摘要复用该行；
该场仍参与原评分，P2 / BET / 虚拟账户规则不变。正常已知球队保持原路径，旧模型默认保持跳过未知球队。
训练内校准仍使用原路径及原无效行排除规则；不重算 T33 旧产物。裁剪只保证概率合法，不代表极端强度已校准，
原 0–9 球截断及 `excluded_score_mass` 披露不变。

T06 冻结 JSON 仍兼容 schema 1/2；新批次 `validation_status=league_gated`，每场另有
`p2_ready/p2_label`，模型内附 params SHA256 与门槛证据。旧批次 experimental_unadopted
保持原渲染字节。读取新配置不会改变已拟合权重或旧报告；BET 始终 false。


## T21 欧战联合模型

`DixonColes(pooled=True)` 允许混合联赛历史，模型名仍为 dixon-coles，模型联赛为「欧战」。
同一规范球队名共享攻防参数，未知 `apif:team:*` / `fdorg:team:*` 原样作为独立身份；
不按名字猜测、不补别名、不重写数据库。全池只有一个 `home_advantage` 和一个低比分修正参数，
无联赛系数、Elo 或赛事类型主场偏移。先验、时间衰减与平局校准沿用 T15。
国内及单联赛 pooled 原样使用 penaltyblog 拟合路径。多联赛使用
`pooled_dc_full_gradient_al_slsqp_v1`：保留原 DC 负对数似然、参数边界、attack 和等式约束及最终
SLSQP 精度；为完整似然提供解析梯度（含四类低比分修正及原 `1e-9` floor 的导数）。
依赖原梯度漏掉低比分修正对进球强度的导数，不能把它与新路径称作数值等价。
同折、同边界的增广拉格朗日 L-BFGS-B 只求初值，固定最多 8 外步、每步 300 内迭代，
不引用其他折的参数或验证结果；最终仍经原目标的 SLSQP，独立检查成功、有限值、边界与 attack 和残差 ≤ `1e-6`。
预求解失败回落本折原始起点，最终失败拒绝产物。`fitting_method/solver_diagnostics` 保存这一路径，
参数条目和 P2 证据均绑定方法版本；单联赛路径不能冒用多联赛证据。数值加速不是预测改善证据。

参数条目 `欧战.leagues` 固定三个预测目标；`training_leagues` 为累计训练范围，`sources`
记录所选来源。默认范围是三项欧战，加已有国内联赛条目中、截止前通过球队 ID 有欧战参赛关系的联赛。
来源保持 `jc > fd > fdorg > apif`：只在 pooled 内存视图中选择**已经有 counterpart 链接**、
同联赛同主客身份且符合既有三小时时窗的高优先行，记录排除的低优先 match_id；
不推断新链接、不改采集/去重/可知时间规则。未链接或冲突的交叠继续由原训练守卫拒绝。
只读事务与读取前后库哈希检查仍生效。

模型保存 `training_leagues={实际联赛: 截点前场数}`、声明范围 `training_league_scope`、
`prediction_leagues`，以及 `team_training_leagues`。逐场 `predict_with_metadata` 另给
`pooled`、全池场数、`home_training_leagues` / `away_training_leagues` 和共同主场参数。
这些数量只来自严格早于训练截点、可知时间有效的记录；声明范围不能代替实际支持量。

`evaluate(target_leagues=...)` 训练用全语料，只对三项目标评分；统一 UTC 7 月换季，
保持周/月起点前一微秒冻结、跨季拆折和物理隔离 S+1 的选参规则。
逐场保留真实赛事名，`by_league` 给赛事 × 赛季的 model / uniform / market 与配对模型指标。
`home_mean/home_rate/home_bias` 分别为平均主胜概率、主胜频率、两者差值；共同主场参数是 log 进球强度尺度，
不是胜率百分点。报告披露这些指标，主队偏差只作为 T21a 的研究依据，不在本任务补偏移。
市场只读取 jc 严格赛前最后一份三项完整 had 快照并倒数归一化；缺失为 null。
欧战不读 closing_odds，赔率不进入模型、先验、校准或候选排序。

欧战单独门槛 `CUPS_GATE`：最新两完整季合计模型 n ≥ 500、相对等概率 LL 改善 ≥ 0.05、
jc 市场配对 n ≥ 300、配对模型 LL 不比市场差超过 0.05；weekly、两季非空、无跳过/不可知标签等规则保留。
证据同时绑定「欧战」组、三个目标和训练联赛范围；`model_readiness` 再核来源、实际模型范围、
参数/先验/校准、策略与证据时效。两库哈希继续采用 T16 A1 追溯规则。
市场证据不足即「P2 实验」，不借其他赔率或降低门槛。15 个国内条目及其 P2 证据保持原值，BET 禁用。

T06 的普通竞彩注册键为 `(jc, 欧冠)`、`(jc, 欧罗巴)`、`(jc, 欧协联)`。胜负彩专用注册范围按 T93 处理。
各目标共享同一模型对象及版本，冻结批次 `models` 只有一条「欧战」模型。预测行保留实际赛事名和来源，
渲染器按声明目标校验证据。T07 读取同一冻结目标映射，T19 仍按预测行赛事名计分和统计虚拟账户。

T62-A 从参数配置解析池名、预测目标和训练范围。不同池可共用训练赛事，预测目标重复时拒绝配置。
新池以截点前可用的常规时间赛果建交手图，赛事或球队超出模型支持时写明拒绝原因。
每个池独立拟合、冻结和注册，按实际目标赛事路由。新增池保持 P2 实验，欧战继续使用原定义及 P2 证据规则。

T121 在 T116 的德国杯、意大利杯池中分别加入德超杯、意超杯，新增英格兰杯赛、西班牙杯赛、日联赛杯、韩国杯和亚冠精英池。
各池的联赛和目标范围见 `data/model/params.json`。七池使用 `apif`、`fd`、`jc`，固定 365 天半衰期、关闭平局校准，
预测标记 P2 实验，纸面账户资格为 false。欧战继续按原配置拟合。

欧战以外的池先从本次截点可用的联赛赛果取球队集合，再筛掉任一侧不在集合中的目标杯赛赛果。交手图有多片时按比赛数、
球队数、排序后的球队名依次选择拟合的一片。训练记录披露被筛掉的杯赛场数和未纳入的球队及比赛数，日报在有未纳入球队时
提示对应的池和球队数。预测只使用实际拟合行中的非目标联赛比赛日，截点前 365 天双方各有至少 10 日才出球队模型概率。
没有模型概率时逐场说明限制，基准预测照常可用。中立场的决赛和超级杯沿用名义主队优势。杯赛使用接口回填赛果及正常的
竞彩渠道，杯赛接口每日采集尚未开启。

## T17 定时训练与冻结预测

T39 保留 UTC 02:40 / 09:40，新增 UTC 07:40（北京15:40）。`schedule-gate` 只在新班次读取
数据分支 `state/sfc/` 的停售日期：当日/次日有期次运行，明确没有则结束，缺失、损坏、未知截止或
读取失败则保守运行。该班次跳过 `apis`，获准后从 `sporttery` 开始。

T43 的 `workflow_dispatch operation=daily` 用于补跑 GitHub cron 排队迟到的整条链，三条 cron 与全局写锁不变。
工作流入口如下；旧操作的采集范围、失败处理和业务计算均保持原义：

| 入口 | 期次检查 | 后续 job |
| --- | --- | --- |
| schedule 02:40 / 09:40 UTC | 不运行 gate | apis → sporttery → web-facts → predict → web-research → scoreboard → digest |
| schedule 07:40 UTC | 独立只读 schedule-gate | 允许时派发新运行，从 sporttery 开始，持锁至 digest |
| daily，gate=false（默认） | 不运行 gate | apis → sporttery → web-facts → predict → web-research → scoreboard → digest |
| daily，gate=true | 独立只读 schedule-gate | 允许时派发 gate=false 的每日链。明确无期次时只结束时间门 |
| apis / sync / predict / scoreboard / digest 等原手动操作 | 不受 gate 影响 | 保留各自原来的范围与后续 job |

T164-5 将 07:40 定时和手动 `daily gate=true` 本次运行放进独立的时间门组，补采排队检查也略过这类运行。
gate 成功且 `run_early=false` 时只保留只读结果。需要提前或无法判断时，以现有工作流派发新运行，由新运行在整个链路持有
`write-football-feed-data`。手动入口和看门狗触发参数照常使用。新运行标记来自 07:40 定时的提前档，沿用该档跳过 `apis` 的行为。
`web-facts` 继续按预测的时间门条件判断，每日联网作业只在 `main` 执行。
daily 强制 `--slot auto` 和默认 days=3；按实际 UTC 09:00 分早晚，fd 仍仅 UTC 周一 early。
predict 保留 `needs.apis.result != 'failure'`，预测失败不妨碍记分板结算旧批次；digest 继续显式依赖 sporttery，
把其真实状态与本次 run ID 传给 daily_digest，更新次数沿用 T39 已送达版本计数，不改报告内容规则。
手动 `daily` 的期次检查、常规采集、竞彩同步、预测、记分和日报作业在摘要首行写「手动整条链（gate=…）」。
Windows sporttery 在设置好 Git Bash 后写入，gate 判定跳过下游时也有该标记。
dispatch 保持10项输入：新增 boolean gate 默认 false，将原 slot 放入已有 options JSON，仍为 auto/early/late、默认 auto，
采集前验证枚举；daily 不读取其他操作的 options。没有外部调度实现，不修改 docs/RUNNER.md。

运行来源只作归档元数据：`feed_manifest.json` 的 `run` 字符串不变，增加并列 `event_name` / `operation`；
`forecast_manifest.json.runs[run_id]` 增加同名字段。事件名取 `GITHUB_EVENT_NAME`，操作由 workflow 的
`ZUCAI_OPERATION=${{ inputs.operation }}` 传入；schedule 的 operation 为 null，daily 为 `workflow_dispatch` / `daily`，
非 Actions 默认 local / null。旧清单缺这两个字段仍可校验和恢复，表行、已冻结文件与 manifest 版本不变。

每次 schedule / daily 采集后（早晚班及迟到班次）或 `workflow_dispatch operation=predict` 运行 hosted
`predict` job，依赖 `apis`、`sporttery` 和 `web-facts`。预测按原条件在事实作业结束后继续。手动 apis 不触发预测。定时采集传 `--slot auto`，
以实际 UTC 09:00 为界判定 early/late，apis job 输出 slot；fd 仍仅 UTC 周一 early 采集。沿用工作流级 `write-football-feed-data` 锁，
`apis` 失败或整体取消时不运行，竞彩 job 跳过仍运行并提示「竞彩数据非今日」。手动 predict 不采集。
`sporttery_stale` 同时检查竞彩 job 结果、`through_beijing` 与 `collection.jc.schedule_status`；
赛程阶段非 `complete` 时即使 job 成功、赛果水位已到当日，也提示旧赛程与赔率未确认更新。旧归档缺该字段时默认 `complete`，兼容原判断。
安装现有 `[model]` extra，`ZUCAI_PARAMS` 指向 app 内的绝对配置路径。T88 将 `predict` job
总上限定为 130 分钟，正式步骤上限 110 分钟。各段实际预算见 T188。

`cloud_predict.run` 在临时目录调用 `restore_feeds` 并记录工作库 SHA256。每个联赛调用现有 `train`，
来源严格取配置，原有国内条目只允许 jc/fd；T21 的「欧战」条目允许 jc/fd/fdorg/apif。
T60 另由 `data/model/apif_history_training.json` 显式声明韩职、澳超的 apif/jc 来源集合，
`predict/training_sources.py` 校验配置，不从采集权限或 identity-only 标记推断训练资格。
两联赛的 `read_history` 复用已存在 counterpart 的 `linked_representatives`：仅同联赛、同主客、
三小时时窗内的明确链接优先保留 JC；原 `reject_cross_source_overlaps` / `apif_guard` 不变。
未声明来源拒绝；韩职按自然年、澳超按 7 月跨年。旧 15 联赛、欧战池、欧国联的分支不变。
仅新增两条参数，沿用 T15/T16 选参与先验、availability 和 P2 gate；两者 `p2_ready=false`。
没有数据库迁移，也不修改采集范围、赛果、身份、冻结预测或旧账本。
配置决定半衰期、先验和校准，默认累计历史、非 strict、无 replay。
`since=cutoff−56d` 仅缩短冒烟回测，训练仍使用截点前的累计可知历史；不导出逐场回测，不重算 P2 门槛。
单联赛失败记录原因、整次标记 partial，其他训练继续。模型 P2 标签由 `model_readiness` 计算。
欧战只训练一次，摘要附实际 `training_leagues` 场数；注册到三个 jc 杯赛键，归档模型键仍为「欧战」。

预测阶段以本班截点确定北京今天和明天，按开球日选取库内竞彩比赛。若明天的竞彩销售日目录中有场次
在第三天开球，使用截点前每个编号的最新观察，按比赛 ID 补这个开球日的部分批次。在售传统足彩的
可用场次也可加入，单列为胜负彩专用行。复用 `predict_batch`，显式 `persist=False, allow_empty=True`，
SQLite 连接 `query_only=ON`。每个开球日批次分别输出四件套，空日也保留批次；
缺模型或已开球会列出排除原因。
生成、导出及归档后再次检查开球时刻；任何预测已经开球则撤销本次发布。运行前后工作库和参数
SHA256 必须一致，不插入 Prediction、不迁移输入库、不改 schema。

数据分支以 `models/<run-id>/<league>.pkl`、`<league>.train.json` 保存本次训练，失败只有 JSON；
`models/latest.json` 保留每联赛最新成功模型，失败时仍指向上次成功项。
`forecasts/<YYYY-MM-DD 北京日>/<run-id>/` 保存 T06 四件套，不覆盖旧 run。
同一北京日的多个 run 分目录保留；记分板按生成时刻选择同场开球前最后一批，不按目录日期去重。
独立 `forecast_manifest.json` v1 的 `runs` 记录训练库/参数 SHA256、截点、联赛状态和 P2、
各开球日批次及预测/排除数量。`files` 覆盖模型、训练 JSON、所有四件套与 latest 索引的 SHA256。
每次运行的 `jc_extra_dates` 列出仅补了跨午夜竞彩场次的北京开球日。
各批次 `forecast.json` 中 `input.scope` 的取值含义如下。

| `input.scope` | 批次覆盖范围 |
| --- | --- |
| 缺省 | 北京今天或明天的完整竞彩开球日 |
| `sfc_only` | 仅覆盖胜负彩专用的开球日，日报的竞彩覆盖统计排除该批次 |
| `jc_spillover` | 跨午夜部分批次，`input.jc_scope_match_ids` 记录该开球日计划覆盖的竞彩比赛 ID |

任何批次中，额外纳入的胜负彩专用比赛均标为行级 `sfc_only`，不会被计入竞彩覆盖。
旧批次若缺 `input.scope` 但日期列在运行的 `jc_extra_dates` 中，日报读取时用其中已有的竞彩行 ID
识别部分范围。部分批次可合并计算已覆盖的比赛 ID，进入正常今明开球日范围后仍须有完整批次才能确认整日覆盖。
T45 追加 `parlay_sd.json` 及不可覆盖的内容哈希版本，均纳入同一清单；原四件套与 experimental.json 不改字节。
发布失败只回滚本次新目录与索引；已有冻结文件保持原字节。数据分支 Git 属性关闭新归档路径的换行转换。

`export_feeds` / `archive_info` 和 feed manifest 保持原接口。`cloud_feeds verify` 额外调用独立
`verify_forecasts`：验证路径、文件哈希、T06 内层清单、批次/模型对应关系和最新模型索引，绝不反序列化 pickle。
没有预测目录的旧归档仍通过；有预测而缺清单、损坏文件或符号链接则失败。
Actions artifact 保存本次模型、两日报告及索引 90 天，长期证据以数据分支为准。摘要复用实际 report.md
的比赛表，顶部固定免责声明；所有概率仍是纯模型，市场仅对照，BET 禁用。
T26 在 predict job 的两日冻结步骤后运行 `zucai.sfc_reports`，只读取当日最新 run 的两个冻件，不扩大模型预测日期范围。
SFC 步骤标 `continue-on-error`，失败保留运行记录并仍发布已成功冻结的竞彩数据；SFC 产物一并保存 artifact。

### T188 每班的只读技术库与资源预算

`cloud_predict run` 固定训练和预测截点、选好场次，再按冻结提交的清单还原一次技术统计。
`production-state/technical/` 只在当班保留。清单、审计、伤停回执和核验记录与库分开存放。
还原通过分片、外键、条数和行快照核验后，记录原库和还原库各自的 SHA256、清单 SHA256、各表条数及含并队后快照的依据。
每次使用前重算文件哈希、核对班次、条数和快照依据。还原库的每个字节都必须与已核验快照对应，作业结束时再核一次并写入摘要。
新版本、上一任接班、后台补算、实验和缺阵名单只读打开同一个库。批次发布和实验各写自己的工作树。
还原失败、超时或校验不通过直接走 Dixon–Coles，后台沿用失败原因，避免再次下载。开球检查沿用 T203。

`restore_rows` 逐个校验压缩附件的大小和 SHA256，直接从解压流解析每行。每表按编号分块记重复 ID，
空表批量插入，已有数据分批查编号并比较全部 SQL 值。临时库通过身份、回执、外键、条数和快照检查后才替换原库。
并队试恢复保留 T204 的问题行和球队计数。行快照按表、按 ID 排序，遇到经批准的并队，另按原球队及对应伤停摘要还原旧快照。
`publish_rows` 在同一只读事务里核对当前行、计算快照、分赛事赛季压缩，再逐个流式核对历史分片。
所有历史行都通过后才上传，未变化的附件沿用原描述。两个函数的开始和结束都有日志，结束记录成功或失败及秒数。
离线基准命令只调用本地附件目录。以每个阶段的执行进程和后代为单位采样 RSS，辅以执行进程自身高水位。
临时文件按工作目录采样，排除还原后原子改名的库文件，计入未安装的回执、日志文件和暂存压缩文件。

|顺序|预算（分钟）|最坏累计（分钟）|
|---|---:|---:|
|装环境、取数选场|2 + 1.5|3.5|
|技术统计还原|20|23.5|
|新版本计算|35，无上一任时 45|58.5 或 68.5|
|上一任接班|10，无上一任时跳过|68.5|
|Dixon–Coles 顶班|30|98.5|
|发布及确认|约 2.5|101|
|可选后台计算、发布|至多剩 27|128|
|汇总和收尾|2|130|

正式步骤上限 110 分钟，即使装环境用 2 分钟、正式步骤用满，仍给发布及收尾留 18 分钟。
实验须等正式回执发布完成，按顺序补算上一任（上限 31）、后台算旧模型（31，仅进球定价正式时）、
既有实验（36）、后台算新模型（21，仅旧模型正式时）。这些上限含发布及清理，且共同受第 128 分钟截止约束。
最坏时上一任后台最多剩 27 分钟，扣掉预留发布的 5 分钟至多算约 22 分钟。若用满，后续各段剩 0，按缺席处理。
若没有上一任，第一段改为旧模型后台或既有实验，同样只剩 27 分钟。已经发布的预测保留。

Linux 监护进程每 0.1 秒检查任务及其所有后代的同时驻留内存总量。同班计算串行，共用 11 GB 上限。
超过上限只终止当前计算树，正式计算依次退到上一任、Dixon–Coles，后台写对应的未生成原因。
正式父进程预算 3 GB。摘要逐段列用时、内存峰值和开始、结束的磁盘余量。内存、还原用时或技术采集用时
超过相应上限的 70% 时标注并输出以「资源提醒」开头的日志。采集以 `apis` 现行 180 分钟为准，阈值 126 分钟。
资源记录留在摘要和日志，`goal_pricing.json` 沿用原字段和版本。

手动 `trial` 从 `options.version` 选择版本，在独立队列的同型机器上检出最新数据，在本机临时副本上运行同一计算入口。
只用公开附件，沿用上述还原、计算预算和内存保护。无发布步骤，按批次保存结果 14 天。运行须先取得所有者同意。

### T88 正式预测先发布

Actions 的 `cloud_predict run --production-state` 冻结正式批次，并在运行临时目录保留供实验复用的工作库。
先生成只依赖正式预测的 14 场诊断，再推送模型和冻结预测到数据分支。随后核对远端已发布的原件，
按 T55 写入并推送正式预测与 14 场的发布证据。正式阶段完成后才启动实验进程。

`cloud_predict experiments` 在独立 Git 检出中复用同一训练快照和原截点，计算新来源候选与 T34a 并行实验，
再追加纸面复式附加产物。工作流给实验进程 30 分钟，到期发出终止信号，30 秒后仍未退出则强制结束。
实验及其发布也受剩余作业时间限制，给清理和产物上传留出余量。
实验产物按确认后的正式提交另行推送，再从远端核对附件和写入发布回执。
实验超时、报错、进程被终止或发布失败时，Actions 摘要写明阶段和原因。远端仍为确认后的正式提交时，
`experiment-unavailable` 沿用实验空缺格式记下「实验未生成」及原因，纸面复式可基于现有正式预测独立冻结。
实验失败不阻断记分板和日报，日报仍按原有口径展示缺失原因。整条工作流取消仍遵循各 job 的原有条件。

Actions 摘要分别记录正式阶段和实验阶段耗时，并列出实验启动 UTC。合并后的正式运行验收对照
正式推送与实验启动顺序、两段耗时，以及连续三天是否还有预测因超时缺失。模型、选参、回测及归档格式沿用原有规则。

### T168 模型副本归档到 Release

日报链在正式预测发布成功且日报步骤结束之后处理模型副本。先处理本班，再按运行号从旧到新处理，
每班最多 60 份，归档及数据分支保存用时最多 15 分钟。此步骤的异常和预算耗尽记录在运行摘要及日志，
GitHub 接口调用沿用日报任务现有计数。

每份副本先按原预测清单完整核对，含来源候选的参数和训练内容。相对路径、固定顺序、时间和文件属性
组成可重复打包的 `models-<运行号>.zip`。包上传到当月 `models-YYYYMM` Release，
剩不到 300 个位置时按 T166 换下一个序号库。下载回验通过才在 `models/packages.json` 追加凭据，
记录运行号、库名、包大小和 SHA256、包内每个文件的 SHA256、核验时间与当班运行号。
中断留下的同名附件须下载并逐文件核对，吻合后复用。记录索引和删掉已归档目录随同一次 Git 保存完成。

数据分支持有 `models/latest.json`、包索引、最新索引指向的运行和按运行号最新的三份。当班副本和
尚未成功归档的副本保留。默认核对按原 SHA256 验证本地文件，缺失的旧模型文件须由与冻结清单完全匹配的包索引覆盖。
`latest.json` 引用的模型仍须有本地文件。源候选的本地参数或训练文件缺失时，经下载核对再查内容。
冻结的 `forecast_manifest.json` 仍是每份副本字节和预测证据的原始凭据。

`python -m zucai.model_package_command verify-download` 下载并完整核验指定包。需要模型字节时用同一模块的
`restore` 写到指定的临时工作目录。身份门同时核对留存文件和包索引。数据分支当前工作树随着归档缩小，
旧 Git 提交仍保存历史字节。

## T18 一次性 fd 历史回填

`cloud_feeds backfill` 恢复到全新工作目录的 `data/zucai.db` 后调用 `cloud_backfill.collect_backfill`。
`backfill_scopes` 只接受 verified 配置，默认九个按季联赛各 2122–2627、六个合并文件各筛 2021–2026；
显式联赛、起始/结束范围先校验。源文件每份独立处理；合并文件保持来源 Season 标签，按既有起始年函数筛选。

一次运行使用一个既有 `FootballDataCoUk` 下载器，逐文件落盘后通过 `fetch_fd(raw_file=..., assume=3h)`
离线导入。解析、别名、官方优先去重、结果可知时间和收盘赔率规则完全复用；不执行 API 历史采集或别名推断。
同一结果保留原可知时间；幂等依靠现有比赛/赛果/收盘价主键和导入规则，不增加 schema。
文件失败隔离到 `failed_scopes`，其他文件继续；行拒绝/疑似重复也使本次状态 partial。

回填专用 HTTP adapter 复用 `RateLimiter(2.1)` 在实际发送入口留出余量，原有共享 2 秒 limiter 不改。
禁用隐式 HTTP 重试，重定向仍由原采集器逐跳处理。robots 在同一限速通道读取并归档，每个计划 CSV
须被现有 ZucaiResearch UA 允许；robots 获取/校验失败不导入数据。记录全部开始时刻、跳转/失败状态和响应 SHA256，
CSV/robots 次数分列，少于两次 CSV 请求时最短间隔为 null。

新请求审计追加到工作库旁 `state/audit/fd_backfill_requests.csv`；原有 fd 拒绝/疑似重复/未知队名清单继续沿用。
每文件的统计与原件索引、每联赛前后 fd 赛果数写入 feed manifest 的 `collection.fd`，完整运行 JSON
和原始 HTTP 字节仅进 raw artifact。`export_feeds` / `archive_info` 格式不变，竞彩水位保持原值；
结束后恢复新归档并校验 feed 与已有 forecast manifest，旧模型/预测冻结目录保持原样。

`workflow_dispatch operation=backfill` 只运行 apis hosted job，180 分钟上限；共用既有写回锁、发布脚本和
90 天原件/审计 artifact。T217 另存其中的原件。sporttery/predict 跳过。定时事件及周一当季采集逻辑不变。完成回填后另行手动
`operation=predict`，以实际训练场数核验历史覆盖，不改 params/P2 标签与门槛。

## T19 前瞻记分板与虚拟账户

T190 对前一销售日列出、北京跨日后在截点仍未开球且本班没有正式预测的比赛，
在 `coverage.json` 的 `jc_previous` 按原销售日保留明细，计入 `gaps`，不增加今、明两张竞彩表的行数。
没有这些缺口的旧文件仍可直接读取。未入库的暂停行以同一套只读身份查询区分缺球队与入库异常。

T94 在每个预测 run 的第一天目录独立冻结 `coverage.json`。文件随 `forecast_manifest.json`
校验 SHA-256，复用数据分支发布及独立时间回执。旧 run 可没有该字段，已有冻结文件继续按原格式读取。
清单使用竞彩销售日原目录、在售 14 场各期和截至预测截点可知的期次排期。逐场保存正式预测覆盖、基准来源、
没有正式预测的原因与待办，并汇总竞彩中未配置正式模型的联赛。日报与预测 job summary 从同一清单计数。
无模型时先核对截点前的接口归档，再核对双方赛事内的球队绑定。两项具备时将缺口标作模型或模型池未配置。
日报只有在能核对真实赛前发布时间时才展示概率，后续班可沿用同一比赛已发布的赛前基准。
`historical-1x2-baseline/v2` 统计严格早于截点已有 captured/published 依据的 90 分钟赛果，排除重复及冲突，
不使用 assumed/replayed 历史，不引入赔率或平滑。本赛事可用赛果达到常量 `MIN_LEAGUE_HISTORY=100` 才用本赛事比例；
不足 100 场则用全部赛事合计，保存 `history_scope=global` 与合计 `history_count`，日报在现有状态栏注明来源及场数。
已有 v1 冻结文件继续读取，不改写或重算其历史成绩；v1/v2 按模型名与版本分别记分。
14 场已知场次的开球时间为占位值或缺失时，只要本班生成时刻早于该期已知停售时刻，也可冻结基准；
生成、发布校验和日报展示均以停售时刻作这类基准的截止界，保留 `kickoff_utc=null`，不将停售时刻写成比赛开球或身份。
已停售、缺停售时刻、已结束或连场次赛程也未取得时仍列明未生成原因；竞彩及正常开球时刻的判断不变。
占位场次未核实身份和真实开球前不进入评分；后来核实更早的开球时刻时，仍排除开球后才发布的基准。
基准条目不写入正式预测、模型对比、任九、复式、虚拟账户、纸面串关或转正规程。
独立评分追加到 `scoreboard/baseline.jsonl`，只计入身份可核实且赛前已发布的基准及有效常规时间赛果，
其 SHA-256 与独立 Log Loss、Brier 写入 `scoreboard/summary.json` 的 `coverage_baseline`。
同一比赛出现在两个名单只计一次，统计不影响 BET。

T34a 另读 `experimental.json`，实验评分在同一 `scored.jsonl` 追加，以
`(match_id,batch_id,model_name)` 为键并标 `experimental_unadopted`。原评分键、正式累计与原证据门槛不变；
`paper.py` 仍仅接收原 `forecast.json`，不传入任何实验行。`probability.model_leagues` 增加正式模型名×联赛，
`experiments.groups` 按实验名×联赛分列自身有效评分、同场同批共同样本、LL/Brier配对差及UTC周整块自助区间。
选最新尝试时保留 missing 和迟到，计算评分时另检查开球前实际发布；缺失附件也不能缩小正式覆盖分母。
原先已追加的实验评分也保留，汇总仅选择当前有效批次。实际类零概率的实验 LL 序列化为 `Infinity`，
不改旧评分裁剪口径，也不让实验非有限损失阻止正式结算。

T100 的 `elo-global-v1` 用所有联赛合并的共同样本执行同一采用规则。分母是实验启用后有正式球队预测并已评分的比赛，
正式预测与评分须同一比赛、同一批、同一截点，并核对实际赛前发布。逐联赛和正式模型用了默认强度的计数为描述性结果。
「各半平均」在计分时使用双方三项概率的算术平均，作为成绩单对照。300 场和 600 场检查点按事前失败标准提供证据，
实验采用仍由所有者决定。

`python -m zucai.scoreboard run --archive <data-branch>` 校验既有 feed / forecast 清单，
恢复到临时数据库并用 SQLite `mode=ro` 读取常规时间赛果；结束复核库和输入清单哈希。
不迁移数据库，不读取价格表，不加载 pickle，不调用训练或来源采集器。

- `score.py`：通过 `load_batch` 读取全部冻件，保留 `batch_id/generated_utc/model_version` 和原件 SHA256。
  排除回放/事后生成，按生成时间及批次 ID 稳定排序，同场选择开球前最后一批；再核对身份、完整比分、
  `generated < available <= as_of` 与 captured/published 依据。三分类 LL 使用 1e-15 下界，Brier 为平方误差和，
  市场概率只由原 SP 倒数归一化，缺报价不剔除模型行。评分按比赛/批次追加去重；后到批次不删除原评分，
  汇总以当前最后一批的键筛选，每场只计一次。比分更正留审计，不静默改写已存证据。
- `paper.py`：按真实批次时序处理冻件，各门槛独立 A–E 账户。
  新批次只允许冻结行 `p2_ready is True` 进入候选及热门列表；false/缺失时 A/B/C × 三门槛各记
  `model_not_p2_ready`，D/E 候选不足沿用原原因；不重算 P2、不读参数文件，已处理批次与既有注单保留并照常结算。
  门槛比较的是 `ratio=p×冻结 SP`，严格 `ratio > 1.00/1.05/1.10`，等价于 `edge=ratio−1 > 0.00/0.05/0.10`；
  用十进制概率与 SP 直接相乘比较，恰好等于门槛不入选。单场选最大 ratio（与最大 edge 同序），
  C 只看最低 SP，串关同一北京开球日取前两/三场。
  A/B/C 每场只生成一次有效注单，D/E 每天只生成一次；跳过原因和已处理批次也进入 ledger。
  T83 按冻结预测的 `input.scope=jc_spillover` 或运行清单的 `jc_extra_dates` 识别跨午夜批次，
  在 A–E 决策入口跳过整个批次，包括 ticket、skip 和 batch 记录。胜负彩专用行仍按 `sfc_only` 排除。
  跨午夜比赛的预测照常用于前瞻记分和日报，进入北京开球日的完整批次后按原规则参与账户决策。
  冻结字段 SHA256 不包括 settlement，结算只填后者。历史补记标明 replayed，旧批次迟到不回写资金历史。
  可用现金为初始 10000 减已投入加决定时刻已知回报，未结本金保留占用；凯利 1/4、2% 上限、10 下限，
  上下限或余额不能同时满足则跳过。金额使用十进制与分精度，不借款。串关全部结果齐全后才结算；缺失/取消保持待结。
- `statistics.py`：ROI 只用已结投入，资金/可用现金并列，最大回撤和连亏按结算时序；北京周资金表。
  稳健性去掉总回报最高的 ceil(5%)，固定种子 20261103、bootstrap 1000 次和 95% 分位区间。
  A/1.05 满足已结 n≥500、ROI>0、trimmed ROI>0、区间下限>−2% 时只写模拟证据标记，不改变 BET。
- `command.py` / `render.py`：先读并验证现有评分/账本，分阶段写四文件，异常恢复旧字节；独立 `summary.json`
  保存其他三文件 SHA256，维持原 feed/forecast 清单接口。输出联赛、联赛×版本、月份、总体三列指标及校准，
  默认展示 1.05，附表另两档，固定免责行及单关偏差。`--replay-days` 限定新补记批次，不伪造历史预测；
  已有累计记录保留，显式截点不得倒退已发布状态。`summary.gates.prospective_verified` 只表示至少一个联赛通过，
  真正标签按各联赛 n≥200 且模型 LL≤等概率独立判定。
- `evidence.py`：新 T06 批次可携带预测之前已存在的记分板证据和摘要 SHA256；默认未知即「仅历史证据」。
  只新增报告元数据/标签，P2 和模型概率不变。旧冻件缺新字段时维持原渲染，后续记分板变化不回写。
  `cloud_predict._summary` 仅复制原 `report.md` 的比分前五节，空批次不复制；不为摘要改写报告或哈希。

数据分支保存 `scoreboard/scored.jsonl`、`ledger.jsonl`、`summary.json`、`scoreboard.md` 四件套；
代码分支没有运行产物或 reports 新增。发布脚本显式暂存 scoreboard，并用 `scoreboard/** -text` 保持字节哈希。
`scoreboard` job 依赖 `[predict]`，早晚定时、手动 predict 后和手动 scoreboard 都可运行；预测跳过或
失败时仍能结算旧批次，取消则停止。托管机 30 分钟，共用写回锁，artifact 90 天，Actions 贴前 60 行。
漂移仅提示：四个连续完整且有样本的北京周平局偏差绝对值均>5个百分点，或最近100场LL高于等概率；不自动 tune。

## T55 预测发布时间与读取时重新选版

`forecast_publication.py` 维护发布证据，不改变数据库或冻结 `forecast.json` / 实验 / 复式文件。
新批次的 `forecast_manifest.json` 每个 `runs[*].forecasts[day]` 写入 `publication_required=true`；
未确认时不回退为生成时间，也不回退为本地提交时间。预测 job 的首次 publish 成功后，先 fetch
`refs/remotes/origin/data/football-feeds`，核对远程可达历史中的路径和原件 SHA256，再采样当前 UTC 写
`published_utc` 与 `publication_evidence`，最后第二次 push 清单。证据含 method、candidate_path、
candidate_sha256、commit、ref、published_utc。第二次 push 失败时新批次保持未知，后续可再次确认；
已确认的首次时间不改写。没有推送的本地提交不能提供证据。

正式批次、`experimental_` 与 `parlay_` 附件各保留对应 receipt；历史附件原有的
`experimental_published_utc` / `parlay_published_utc` 是本地归档时刻，不能单独证明远程发布。
旧批次无新 marker/receipt 时，只读完整、非 shallow 的远程数据分支历史，以首次加入文件的提交
**committer** 时间作为历史回退。该时间是任务允许的历史近似，不声称恢复了真实 push 完成时刻。
首次加入的 blob、当前原件与清单 SHA256 必须完全一致；若文件后来改写，不采纳更晚版本替代冻结证据。
个别原件导不出、SHA 不同、早于生成（Git 秒级精度的同秒截断除外）或坏 receipt，均为未知；
整体 Git 历史不可用的失败语义见下面 T57 说明。
离线解压副本可显式提供只读 Git 仓库，仍逐文件验证固定快照字节；不 fetch、不改索引、不回填旧清单。

### T57 历史证据持久化与失败边界

`state/publication/forecast_history.json` 和 `state/publication/sfc_history.json` 是独立的附加状态：
`{"schema_version": 1, "entries": {"<candidate_path>": {"method": "historical_first_containing_commit",
"candidate_path": "...", "candidate_sha256": "...", "commit": "...", "ref": "refs/remotes/origin/data/football-feeds",
"published_utc": "UTC ISO..."}}}`。第一次成功推导的条目为准，只追加从未存在的路径，
不更改已有条目；哈希不符或格式/时间不合格的已有条目不被重新推导覆盖。
每次读取核对路径、方法、commit/ref 格式、时间、预测清单 SHA256 以及当前原件 SHA256；
SFC 原件另经现有报告清单校验。`post_push_confirmation` 回执始终优先，坏回执/新批次待确认
继续遵守 T55 的未知语义，不用历史近似补造成功推送。

只读 `publication_times` / `resolve_publications` 保持只读；记分板与日报用 `pending` 收集新增证据，
完成全部读取/计算后将状态文件并入各自的输出事务。原子替换失败时，状态、报告和既有文件一同恢复。
因此 SFC 历史不可读导致日报失败时，先前推导出的预测证据也不会提前落盘。

尚未被有效回执或落盘证据覆盖的历史候选需要查询 Git。非仓库/缺 `.git`、目录非仓库顶层、
浅克隆、缺远程发布引用、缺远端配置、Git 命令失败或无法解析历史，抛出
`PublicationHistoryError`（`ValueError` 子类），点名原因；两个 CLI 非零退出，不产出清零报告。
SFC 历史查询采用同样边界。Git 正常但个别路径没有首次加入记录、原件哈希不匹配等，
只令该文件保持未知；不改变发布门槛、选版、概率、原评分或账本。所有需要历史的候选已覆盖时
不调用 Git，缺 `.git` 或 shallow 不影响复用。Git 完整历史检出配置保持不变。

首次写入尚未纳入 feeds 的历史状态时，不改 `feed_manifest.json`，满足第一次运行只有
`state/publication/` 和记分板/日报输出变化的约束。下次正常 `export_feeds` 把两文件加入
`files` SHA256 清单；导出以归档已有条目优先，再合入工作库旁的未见条目，防止旧工作副本丢失新证据。
若文件已在清单中，后续追加时其清单哈希与状态/输出一起原子更新。`restore_feeds` 只恢复已纳入清单
且通过哈希校验的历史文件；恢复不含该状态的旧快照时删除目标目录遗留文件。
首次落盘后、下次常规导出前可直接在原归档复用，但未入清单的状态不会被冒充为已通过 feeds 恢复校验。
无数据库迁移、联网或 workflow 调整。

有效行共同要求 `as_of_utc <= generated_utc < kickoff_utc`、`published_utc < kickoff_utc`，
且生成/发布都不晚于读取截点。同场在有效行中沿用原生成时间和 batch_id 排序，不改概率或模型。
`published_after_kickoff`（含恰好开球）、`publication_unknown` 与 `publication_not_yet_available`
分别审计。记分板展示前两类排除数。实验同场同批配对必须满足正式与实验双方发布门槛，F 账户
同时核对正式文件和复式附件，采用两者较晚的发布时间。

`scored.jsonl` 旧行保持原始字节，新增有效版可追加，汇总 active_keys 在读取时重选；
`evidence.py` 不信任旧 summary 中尚未重选的 active_keys。A–E / F 旧账本如含不合格注单，
先验证冻结字段，再只在统计视图中剔除不合格记录。A–E 剔除含不合格预测腿的 ticket；
F 按 `(batch_id, group_id)` 同时剔除不合格 group 及关联 ticket，保留其他批次同 group_id 的记录。
其余原始行、batch/skip 标记、注额、cash_before、created_utc、replayed 和 settlement 全部保留。
此校正不调用从空账本开始的 `advance_ledger`，不生成替代票据，也不向账本追加校正记录；
`filtered_in_memory` 和排除计数仅描述读取视图。账户统计重新聚合剩余的原注单，不重算每张票的冻结字段。
正常新批次开票、现金约束和待结票结算仍由原 `advance_ledger` 处理原账本，不受统计筛选改写。
日报的资金及待结明细使用同一原注单子集，不把旧 summary/ledger 中的不合格记录重新计入。

日报 active_keys 同时包含已评分和待结预测；只有已评分键集合实际变化才重算概率汇总，
待结键不触发重算。必要重算传入完整 frozen forecast_rows（包括非竞彩展示范围）恢复旧评分的默认实力披露，
保留已有零样本联赛行，并将新变成零样本的联赛置零。无评分变更时沿用原 probability 全部字段，
包括 prior_strata、model_leagues 和零样本联赛。缺失旧赔率时间不阻断摘要，冻结票据原 SP 不被重新取值。

T52 附项：欧国联期次刷新时，只有 JC/APIF 的明确 counterpart 链接、相同联赛、球队 ID/主客方向及
精确开球时间均成立，才允许既有 APIF↔后到 JC 视为同一场；不按简称或相近时间推断。
日报未展示期次提醒不再引用原始快照的 mapped/unmapped 计数。

## T53 默认实力披露与候选隔离

`prediction_disclosure.py` 只读冻结行的 `metadata`，统一返回是否使用先验、主客缺失方、
先验方法与证据来源。新预测在已有 `unknown_team_prior` / `prior_method` 之外记录
`home_unknown_team`、`away_unknown_team`；Dixon-Coles 计算、训练参数、概率矩阵均不改变。
旧欧战冻件可从双方完整且一致的 `home_training_leagues` / `away_training_leagues` 判定缺失方；
仅有总标记时显示“缺失方未记录”，不能猜测。没有历史标记的记录属于未记录组，不能冒称双方已知。

单场与日报保留原研究概率，注明缺失方/球队及方法。14场与任九复用原预测证据，
默认实力场次不进入置信度排序或任九复式；完整14场研究覆盖计算保持原数学口径。
二串一 F 不允许相关球队模型场次出现在主组任一腿或最高排序，保留诊断；市场对照仍独立。
既有 A–E 中，仅新批次 D/E 的排名候选增加这项排除，A/B/C 的既有规则不变。
已经冻结的报告展示通过只读视图补说明或过滤当前候选，不重选旧组、不重写原件或既有账本决定。

记分板 `probability.prior_strata` 按 `default_strength` / `known_teams` / `unrecorded` 分层。
新评分行可附 `prior_disclosure`；旧评分由精确比赛/批次/模型版本及原件路径/哈希关联，
仅在内存补齐披露。原总评分、active_keys、P2 门槛和已存评分字节不变；
日报本周复盘与14场已结诊断同样分别展示，未记录证据不归入已知组。
没有新增数据库表、正式数据请求或可执行投注能力。

T56 将行内说明缩为“默认实力：客队 费伦茨”或“默认实力：缺失方未记录”。
先验方法和研究/候选解释在每张有关表后只写一次；若方法不同，脚注按精确比赛 ID 对应方法，
未记录方法仍明示未记录。日报预测表在每行保留模型名与原比分前五，只有64位十六进制
模型版本哈希引用表后 M 编号，其他版本字符串仍直接显示；P2 各表、各日统一为“可用 / 实验”。
按 PR114 所有者决定，行长不再要求减半，不使用比分 S 编号，也不按默认实力有无切换布局；
单场与14场 CSV 的字段和完整披露值保持原字节，不把展示缩写写回旧冻件。

## T86 爆冷预测诊断

日报的竞彩今日、明日、销售日和 14 场预测表使用各行对应的冻结球队胜平负概率。最高项为热门结果，
第二高项是最可能爆冷的结果。并列时依主胜、平、客胜顺序。爆冷概率为 1 减热门结果的概率。
`upset.py` 固定档位阈值，热门概率小于 45% 为高，45%（含）到 60%（不含）为中，60%（含）以上为低。
以冻结概率原值判档。阈值由所有者决定，调整时记录批准日期。

冻结证据注明使用默认实力、身份待核、开球时间为占位，或缺少有效球队模型概率时，该行显示「不评」和原因。
旧归档沿用可核实的原字段。爆冷栏和复盘均在生成日报时读取冻件，隔离于概率生成、原始冻件和投注账本。

复盘小表统计北京时间本周已结场次。竞彩使用与最后有效赛前预测对应的记分板活跃评分，14 场使用有发布证据的
赛前报告与身份吻合的归档赛果。报告需在停售及该场开球前已发布。14 场逐场纳入已经观测到的常规时间赛果。
同一比赛 ID 横跨批次仅计一次。不同 ID 须有归档中的 counterpart 关联，且赛事、主客球队 ID、开球时刻均一致才去重。
存在多版时使用最近生成的有效冻结版本。各档展示已结样本数、实际爆冷数、实际爆冷率、赛前平均爆冷概率。
这个统计只随日报渲染，既有模型成绩、模拟账户和串关结算各走原流程。

## T45 单选＋双选：独立纸面组合与账户 F

`parlay/single_double.py` 只读同 batch 的原精度 TEAM 概率与同目录独立实验概率。
`status=predicted`、纯模型 `market_weight=0`、版本、身份、未开球、普通胜平负冻结 SP 都须成立。
`eligibility` 以规范 team_id 占用所有四队，并核对当前比赛主客、联赛和实际开球时刻；
`single=0/allUp=1` 可以过关审核，Selling/固定奖 had 不符排除；未知资格仅进参考。
市场倒数归一化单独构成 MARKET 参考榜，不填 model_probabilities。

`Config` 保留 single_direction_gap=0.10、double_fragile_gap=0.05 作为未经验证的实验筛选参数，
仅供 `legacy_filter_diagnostic` 对同批冻结输入做旧规则影响对照；threshold_filters_enabled 固定 false，
没有启用筛选的实验模式。max_groups=3（1–5）、rounding=ROUND_DOWN（或 ROUND_HALF_UP）不变。
默认不按差值排除；单选最高项完全并列时 selection/original_direction=null、原因 single_top_tied，
独立模型最高项不一致仍不能当单选。保留 top_probability、second_probability、direction_gap、
top_below_half；小于 50% 只是文字说明。双选三搭配保留 coverage_probability、omitted_probability、
selected_min_minus_omitted 与 selected_gaps；完全同分按 h+d、h+a、d+a，标 numerical_tie/tied_selections，
顺序不代表更可靠。双选无 1.20 限制，单选等于 1.20 仅价格通过。

伤停从 `experimental_archive.freeze_parallel` 已恢复技术行的隔离库经只读回调获取，复用 T38 strict
快照，不另下 Release、不写训练库。`confirmed_injured_out` 作为选择证据名映射 T38 `missing_n`，
保留 captured_utc、availability_basis、原 evidence 与 missing_reason；其实际含义是供应商 Missing Fixture
人数，不声称全为已确诊伤员。失败隔离且未知不填 0，绝不退用市场或主观概率。
`parlay/evidence.py` 将两队资料分 confirmed_none / confirmed_absences / unknown；缺失、覆盖不足、
捕获不早于截点时 confirmed_injured_out=null，不直接否决纸面比较。可选
`injuries[match_id].research_invalidation={reason, source, observed_utc}` 须有具体理由、来源且 observed_utc
严格早于预测截点，才记 research_invalidated 并排除该场两种配腿；不从人数或缺失推断研究失效。
组合的 injury_coverage 检查两场四队，missing/complete 随冻结记录和 F 注单保存。
`legacy_filter_diagnostic` 独立记录旧差值/伤停门槛的逐场原因、恢复参加排序的有序配对和分联赛数，
不反馈候选、排名、账户 F；恢复配对数不是新增票数，跨联赛配对在涉及联赛各计一次，不作收益或准确率结论。

每一证据等级完整枚举 9×N×(N−1)，保存枚举/合格/参考/各拒绝原因计数。用 Decimal 从冻结值的
十进制表示计算 q1+q2 后排序，同分按两个 match_id 及 h/d/a；贪心登记比赛与四队 ID。
主展示依次消费前瞻已验证、历史门槛通过、P2 实验等级，跨等级共用占用、总数不超过 max_groups；
不混级配腿，不宣称全局最优。独立实验与市场榜仅对照，不算新增组、不进 F。
另存每榜覆盖最高与盈利概率最高组；不计算跨组联合或「至少中一组」。

现金流固定两注各 2、总成本 4；跨场独立近似，逐分支金额为 `2×SP_A×SP_B` 按配置取分。
概率乘积、排序值另保留十进制字符串；利润严格 >0 才计盈利概率，=0 回本，<0 亏损；EV 与 ROI 分列。
默认取位及税费/奖金封顶未核实，只是纸面假设。所有组 BET=false、可执行性未核实、动作 PASS。

| 文件或字段 | 内容 / 不变性 |
| --- | --- |
| `forecasts/<日>/<run>/parlay_sd.json` | 当前主组、分级榜、实验与市场参考榜、诊断、配置、证据和两注现金流 |
| 同目录 `parlay_sd-<sha256>.json` | 不可覆盖副本；旧版本链仍可读，新批首次冻结后即锁定，不再替换 |
| `forecast_manifest.runs.*.forecasts.*` | parlay_path、parlay_versions、parlay_published_utc；files 纳入各版本 SHA256 |
| `scoreboard/parlay_sd_ledger.jsonl` | account=F、rule=single_plus_double_v2（兼容 v1）；两 ticket、一 group 与跨规则 batch 锁 |
| `summary.parlay_sd` | rules 按版本/伤停资料/证据/是否事后重建分列；totals 仅全账核对；待结原因、更正审计、ledger_sha256 不变 |
| `daily/<日>/<run>.json` | 另存 parlay_pending 与 parlay_versions，原 A–E pending 不动 |

`cloud_predict` 在正式预测冻结后追加组合，Actions 将其随实验阶段的附加产物另行发布。
实验阶段不可用时可以从正式预测独立冻结组合。组合发布前再次检查最早腿未开球；
parlay_published_utc 是归档写入时刻，不是官方停售凭据。schema_version=2、rule=single_plus_double_v2，
rule_effective_utc 记录新规则对本批开始生效的实际生成时刻，不倒填发布前的历史。
首次冻结即锁定（包括零组、尚未记账批次），换规则或配置也不重写；新规则只作用于新批次。
F 已有任意 v1/v2 记录的 batch_id 均不重开票；原决策哈希、赔率、注额、结算保留，旧文件无新增字段仍可读。
T83 在二串一冻结和 F 账本的新决策入口跳过跨午夜批次，依据冻结预测的 `input.scope=jc_spillover`
或运行清单的 `jc_extra_dates` 识别。即使已有该批次的历史附件，也只按原规则读取附件及既有账本记录，
待结注单照常结算。北京开球日的完整批次照常冻结并参与 F 账户决策。胜负彩专用日期仍按 `sfc_extra_dates` 排除。
组合失败只记录错误，不撤销正式预测。日报只读取各日最新预测对应冻件（缺失不借旧批补齐），
去掉发报时已开球/状态变化组。今明批次按日期显示时共用四队/比赛占用与展示上限，
只删去重复或超限的冻结组、不重新配组或重算；原各批次 F 账本不受展示过滤影响。

`parlay/paper.py` 复用原身份和赛果可知时间校验，每张基础注仅追加 settlement；其余决定字段带哈希。
F 允许原模型 P2 实验组；原 A–E 的 P2 门槛、账户 D 规则和历史完全不变。组级 covered 与 profit 分开，
单选命中率、基础注结果、覆盖率、盈利率、已结投入/盈亏/ROI 按证据等级及 replayed 分列；
取消、缺赛果或身份变化保持待结，比分更正只提示。历史首次补记标 replayed，不冒充当时已开票。
F 账本与记分板在同一发布事务内写入，失败恢复旧字节；同批次重复运行账本字节不变。
日报附 F「较上一版」补结数、覆盖/盈利/亏损数，沿用 T39 更新序号和成功推送回执。

### T56：F 组合去重展示

`parlay/dedup.py` 只读 F 账本，`summary.parlay_sd.deduplication` 增加机会计数与首次出现命中口径。
精确键是 `(单选 match_id, single_selection, 双选 match_id, sorted(double_selections))`。
单选/双选角色与各自选项属于键；双选顺序、批次、SP、模型版本与规则版本不属于键，
不按球队名、球队 ID、概率或近似名称合并。不同组合即使共享一张基础注仍分别计数。

首次出现按 `decision_utc` 升序选组，同一时刻按原账本顺序；只读该组已有 settlement，
不借用后来重复组的结算。去重表与原按组表并列组合数、已结/待结、覆盖数/率、单选命中数和两注命中数。
后者仅是首次组所属两注的命中计数，不是另一个跨组合基础注去重结果。
原 totals、规则/伤停/证据分层、成本、奖金、利润、ROI 与原账本均不改。

跨批次重复清单列精确配腿选项、总出现次数、额外重复次数（总次数减1）、批次及首组 ID；
显示先列首次冻结的主客对阵、中文“主胜 / 平 / 客胜”，比赛 ID 在括号内；
最多重复比赛同样展示对阵。名字只复制供展示，不参与键或计数，缺失明确标记、不靠后来名字推断。
“被重复押注最多”按原基础注中的比赛出现次数排名，列出所有并列比赛及各自组数。
例如同一单选＋双选组合跨三批出现，是3组、重复2组、6张基础注，两种基础注选法各出现3次。
日报从已校验旧账本在内存生成同一视图，旧 summary 缺少新增字段也能展示，不要求重写归档。
去重后的组合仍可能共享比赛，不能当作独立机会或据此估算联合中奖概率。

## T25 每日摘要与 Issue 推送

`python -m zucai.daily_digest --archive <data-branch> --out <data-branch>/daily` 先用
`archive_info`、`verify_forecasts` 和 `read_state` 校验 feed / forecast / scoreboard 的路径与字节哈希，
只读 JSON/JSONL，不恢复数据库、不反序列化模型、不调用预测或评分。输出 `daily/<北京日>.md` 与
完全相同的 `daily/latest.md`，首行固定「非购买建议 · BET 禁用」；只允许归档内 daily/ 或归档外目录，
拒绝符号链接。T39 同时写 `daily/<北京日>/<run>.md|json` 不可覆盖版本，含生成UTC、输入哈希、
本日更新序号、上一版引用与每账户待结 record_id / 最早腿开球 / 发报时分类；写失败一起恢复旧字节。
同run但不同输入或时刻另加内容后缀，相同输入重复生成字节一致；禁止倒退当日已有版本。
旧冻结文件与清单不改；daily目录仍由数据分支 Git 保存。

T39 页面依次是头部、今日与明日未开球预测、14场、复盘、昨日评分、虚拟账户、异常。
T45 在14场后增加纸面二串一小节与独立 F 收支；其余分节顺序不变。头部独立展示
`collection.jc.schedule_updated_utc/results_updated_utc` 最近成功时刻，前者标“竞彩接口最近成功检查”，
不能称为所有场次赔率更新时间；失败保留旧成功时刻，未知不以
through_beijing/归档生成时间替代。赛程阶段失败提示「赛程更新失败」，赛果阶段失败提示「赛果更新失败」，
赛果 `partial` 提示「赛果部分未到，还有 N 场待核对」，不将部分结果未到称为失败；兼容旧 `failed_stages`。
实际 sporttery job 失败也传入日报；若没有同次运行的失败阶段记录，提示「竞彩同步失败，失败阶段未记录」，不猜失败阶段。
各提示引用对应run，待核对数仅为本周冻结预测中已开球无已知赛果的场数；两阶段同时失败则分别显示。
`digest_odds` 将接口阶段结果、`collection.jc.odds_snapshots` 新增入库报价数、逐场冻结赔率时间分开显示。
报价数是各玩法选项的新增记录数，不是场数；成功但零新增时给出历史快照警告，不能单凭零新增判断停售
（十分钟内原价重采也可能去重）。日报已有 `run_id=GITHUB_RUN_ID-GITHUB_RUN_ATTEMPT` 与
`jc_sync_run_id=GITHUB_RUN_ID`，完整上下文传入 header/collection，严格比较归档 `collection.jc.run_id`
的运行编号和正整数重试次数，不再以前缀或缺少 attempt 的旧编号认定本次。发布状态必须明确 success；
本次阶段 complete、有效检查时间不晚于日报截点，才把计数解释为本次。不同尝试、发布 skipped/缺失/failure，
本次新增保持未知，归档最近一次结果/接口检查时刻/新增数单列。`jc_sync_status=skipped` 优先标“本次未执行采集”，
不误称发布失败，不把归档最近一次的零新增提醒写成本次零新增；无运行上下文的离线展示只称归档最近一次。
旧记录缺字段、阶段失败的初始 0 保持未知；竞彩 job 失败阶段的归属也沿用相同的完整尝试号匹配。
今明每批及复盘逐场读取 `forecast.json` 的 `market.snapshot_utc`，不取数据库当前最大报价时间，
不借 run/归档时间补全；比该批 feed_snapshot 接口检查早的时间标历史快照。部分更新不代表其他场次更新。
冻结行无赔率时显示「无赔率：」和原 `market_missing_reason`，旧记录缺原因时显示「无赔率：原因未记录」。
预测批次汇总按原因列出场数，复盘没有赛前预测批次时显示「—（无赛前预测批次）」。
有报价但时间缺失或非法仍显示「未知（冻结记录缺少有效赔率时间）」。
T72 在预测行 `experimental_blend` 冻结 `team-market-blend-v1`。当天的球队模型与 T71 市场参考
共用真实赛前截点，融合引用市场快照编号和采集时间，记录协议哈希、权重版本和明确的未生成原因。
融合失败按行记载，球队模型仍正常冻结。旧线性手动工具 `dixon-coles+market` 沿用原格式。
比分矩阵、模型输入和账本只按各自原流程消费球队模型。融合分流到
`scoreboard/team_market_blend.jsonl` 独立评分，报告发布过的球队模型、市场参考和融合的覆盖及共同样本成绩，
按比赛配对比较两组差值。收盘价赛后对照单列。共同样本不足 200 场时只报数，300 场关停条件由协议事先写定。
前瞻共同样本每满 200 场可以从已核对的计分归档副本生成复估提案，提交已批准的新配置时保存上一版本，
新版本到生效时刻才启用。提案只写指定的独立输出。

T71 起预测记录的市场对象扩为市场参考并加版本字段：`market`（预测行）与 `market_reference`（未预测行）同构，
键含 `prices/snapshot_utc/probabilities/type/source/execution_verified`（原有）与
`method_version/operator/supplier/source_quote_time/collected_utc/snapshot_id/return_rate/first_capture_utc/opening_odds`（新增）；
未生成时记录 `market_missing_reason`（未开售/报价不完整/采集晚于截点）。日报三栏显示
「球队模型」「市场参考」「球队＋市场（实验）」，融合栏依 T72 冻结结果显示；旧批次保留缺失说明；
市场信息不进入球队模型的任何输入、先验、校准或选参。
仅日报调用 `verify_forecasts/load_batch(allow_unknown_odds_time=True)` 兼容旧冻件未知时间，保留原值且仍校验
全部文件哈希、概率与批次/模型一致性；默认读取、写入冻结报告、记分板等继续严格要求有效报价时间。
日报重放不改变预测、原清单、纸面账本或结算，不补报价、不重新计账。

日报顶部的竞彩销售日清单按目录的 `business_date` 收录当日编号，使用截点前每个编号的最新观察并保留跨午夜比赛。
它按比赛 ID 查找开球前已发布的最新有效冻结预测，逐行展示目录的北京时间开球、对阵、球队模型概率和冻结批次生成时刻。
缺预测仍保留该行，列出同期同步跳过或冻结排除原因。当天目录不可用时，覆盖场数记为无法核对。

下方开球日明细按发报时已知的开球时间分栏，含当班范围内的跨午夜部分批次。只显示当时尚未开球的场次。
每场已预测行沿用通过时间与发布证据校验的冻结预测，较新的空批次或迟到预测不会抹掉它。
未预测行照录可用的冻结排除原因。改期的预测行和排除行均按更正后的北京开球日分栏，来源仍链接原冻结批次。
逐场显示原胜平负、模型名、P2“可用 / 实验”与原 top_scores 前五，64 位模型版本哈希以 M 编号在表后完整列出。

昨日评分只过滤 summary.audit.active_keys，按 available_utc 的北京日归类；匹配原批次球队名称，缺失时
保留 match_id。日均 LogLoss/Brier 只对同一筛选结果中 `scoreboard/scored.jsonl` 的 `model.log_loss` /
`model.brier` 原值求算术平均，旁注「由当日 N 场逐场评分平均，非记分板原字段」，同时逐场显示原值。
均值在显示舍入前计算，日均展示四位小数；N=0 显示「昨日无已结算场次」，不填零或做除法。
这只是摘要汇总，不从概率和赛果重新评分，不写回 scoreboard 的任何文件、不改变其公式或输出。
累计、联赛、月度数字凡展示均直接取原 summary，不通过摘要的逐场子集重建。
两道门槛展示原联赛样本 n/200、A/1.05 已结数/500 与原布尔标记，样本数量不代替其余条件，BET 仍禁用。
复盘只读本周已开球记录，复用 `prematch_rows` 取每场最后有效赛前批次，与 active_keys 原评分核对；
赛后 excluded 不替换旧有效概率。首行统计已结/首项命中/未中/待核对（并列沿 h/d/a 次序），不重算损失。
`audit_rows` 默认仍只读取本周涉及月份；T46 日报清单/跳过核对明确传 all_shards=True，
读取 manifest 声明的各月分片及旧单文件，避免相关比赛捕获在更早月份时被漏掉，未来捕获行仍排除。
取每个营业日/编号的最新清单后，按实际北京开球日保留本周及未来场次；营业日仅作编号身份。
开球时间未知/非法时只保留本周一前一天起捕获的条目，保留未知，不据营业日猜日期；无关旧记录不进入日报。
原有 `archive_info` 全归档哈希校验保持，不能用选择性读取绕过文件完整性检查。
完整清单仍按营业日/编号逐项核对实际展示的预测集合，包括末尾编号；旧批有预测但未列入当前表也明确提示。
confirmed 与 reason_known 独立保存；已入库但无有效赛前预测只说明状态，不证明原因。
原因已知须有采集器支持的明确跳过原因、相同营业日/编号/ID和与最新清单相同的捕获时刻；
缺证据、过期或未知原因均归原因未查明并计入漏预测总数。单场原因不推断整批失败原因。
T46 在范围筛选之前区分证据是否可得：截点前没有任何可用清单行（包括只存在未来捕获记录）
传 None，显示“截点前没有可用清单，无法核对是否漏预测”，不输出漏项计数；已有截点前清单，
经范围筛选后为空则保留 []，说明范围内为空；范围内有行则正常核对。audit_rows 的共享接口不变。
部分营业日清单不为其他日期作完整性保证。
两表由原竞彩响应解析生成，保留条件不变；按营业日/编号/真实捕获时刻去重，不用名称绑定球队。

五账户并列 accounts.1.05 的 settled、settled_stakes、returns−settled_stakes、roi 和资金/现金；
聚合值不从裁剪账本重建。另照录昨日注单与冻结 SP/注额/返还/盈亏/replayed。
待结以本版 generated_utc 与最早一腿开球比较，等于开球算已开球；缺时间单列未知，不猜未开球。
“较上一版”仅用上版冻结待结ID集合，照录本版新增可见结算的中/错/原盈亏之和，账户分别展示，不与模型命中混算。

四来源状态、疑似重复与 partial 原因照录 feed_manifest.collection；T26 的 sync / apis 保留各来源最近状态，
旧归档缺记录时明确「未记录」，不从全局 complete 推断来源成功。APIF 配额缺少 collection 字段时可读 feed 清单中
已验哈希的 state/api_football_quota.json，注明快照 UTC 日期；不查询实时配额。页面标示采集归档时间与
记分板截点，旧快照不冒充本次采集结果。源文本含禁止购买措辞时失败，不发布被改写的摘要。

`digest` job 依赖 schedule-gate、scoreboard、sporttery，定时、手动 predict/scoreboard/digest 时运行，取消时停止；上游失败时仍可
展示最后归档的状态。手动 digest 时其他四个 job 均跳过（包括从旧采集标签发起），不采集、不训练、不结算。
沿用工作流全局写锁和发布脚本；显式暂存 daily/，设置 `daily/** -text`，发布成功才通知，artifact 保存 90 天。
工作流顶层保留 `contents: write`。digest job 用 `issues: write` 发布日报、`contents: write` 归档，
用 `actions: read` 查询当前档次的保险检查记录。
只有通知步骤得到显式 GITHUB_TOKEN 环境变量，源码仓库 checkout 不持久化凭证。

`digest_notify` 需要 Actions 的 schedule 或 workflow_dispatch 运行环境及 `GITHUB_TOKEN`。
常规发布使用 `--file cloud-data/daily/latest.md --history-root cloud-data/daily`。补发在
`operation=digest` 的 `options` 中同时指定 `digest_date` 与 `digest_version`，对应命令
`python -m zucai.digest_notify --date YYYY-MM-DD --version VERSION --history-root cloud-data/daily`。
补发跳过重新渲染和 Markdown 发布步骤，按日期和版本读取已归档正文，校验归档哈希，保留原生成时间。
两条路径都校验首行免责说明及唯一的北京时间日报日期标记。正文在 65,536 字符以内时发全文。
超限时按原有顺序保留能放下的完整二级章节和其中的三级小节，列出省略的标题，链接到对应版本的归档全文。
若连省略标题清单也放不下，改用简短说明并保留免责行、日期标记和全文链接。全文及元数据仍保存在原归档版本。
「每日报告」页的自动目录按北京时间一天一行，日期倒序排列。每行链接到当天的机器人评论，
当天无评论时链接到当天最新的冻结日报。评论列表无法读取时保留目录中已有的当日评论链接，
其余日期使用最新归档链接。同一天再次发布或补发仍只占一行，历次版本可在数据分支的 `daily/<日期>/` 查看。
目录更新只替换自动标记内的内容。目录下的「最新日报」按日期和冻结生成时刻选取，
所用归档版本可以比目录链接指向的评论更新。先尝试嵌入全文，再按剩余空间嵌入缩短版，最后只放全文链接。

REST 分页精确查找「每日报告 YYYY-MM」，不存在则创建。当前月 Issue 已关闭时先重新打开。
按日期标记查找当天的 github-actions[bot] 评论。已有送达回执的版本跳过评论写入，
缺回执时可用完全匹配的已送达评论补回。前版评论对应已知归档且送达回执已推送到数据分支时，
可按版本顺序编辑同日评论。补发较早版本时保留已经送达的新版评论。
同名 Issue 或无法唯一确定同一版本的重复评论会报错。
先确认评论正文并保存回执，再更新月度目录、通过 GraphQL 置顶和关闭上月 Issue。换月漏跑时下一班补做。
读取、创建或编辑评论遇到判定为权限拒绝的 HTTP 403 时，仍尝试用冻结归档更新目录，本次通知仍记失败。
已定位冻结版本的通知流程失败时，按次写入 `daily/<日期>/notification-failures/<版本>/<UUID>.json`，
记录版本和全文哈希、失败阶段和时刻、HTTP 状态、类别、请求 ID、限流字段及已知恢复时间。
记录排除凭证和响应正文。通知步骤成功或失败后都会尝试推送新增回执和失败记录，运行附件保留 90 天。
整体由写锁串行化。

T39 云端带 `--require-notified-history`，仅从有送达回执的版本选“上一版”。通知步骤确认 GitHub 返回的正文后
写独立 `<version>.notification.json` 并推送。回执保留 Issue 和评论 ID、归档全文的 `markdown_sha256`，
用 `comment_sha256` 记录实际评论正文的哈希，并用 `shortened` 标明是否发的是缩短版。旧回执继续有效。
回执缺失时，选“上一版”仍须等送达证据补齐。本地默认按归档版本离线对比，只表示重放，不证明实际通知。
不改无关 Issue 或人工评论。HTTP/GraphQL 失败显式报错，日志不输出 token 或响应正文。通知是否到手机、
编辑是否再次提醒、GITHUB_TOKEN 实际置顶权限由 Claude 的 Actions 运行验收，不以离线测试冒充实测。

### T91 GitHub 接口限流

Release 的 GitHub API 与上传请求，以及日报的 REST 和 GraphQL 请求共用限流处理。仅确认限流的
403/429 或 GraphQL 限流错误可在等待后重试一次。主限流依据 `X-RateLimit-Reset`，要求等待的响应依据
`Retry-After`，在恢复时刻后再等 1 秒。恢复时刻缺失或等待将超过本步骤的截止时间时，报告限流原因和已知恢复时刻。
普通 403 仍按权限失败处理。日志和通知失败证据记录状态码、原因类别、可核验的请求 ID 与限流信息。

`apis`、`stats-backfill` 与 `predict` 的 Release 访问给日报保留 25 次 REST core 配额。
配额以业务请求收到的响应头为准。达到预留余量时停止进一步的 Release 调用，让日报先使用保留的额度。
`apis` 与 `stats-backfill` 的等待截止分别为作业开始后的第 175 和 295 分钟（`apis` 作业上限 2026-12-14 起由 60 分钟改为 120 分钟，截止随之由第 55 分钟改为第 115 分钟；所有者 2026-12-16 批准再改为 180 分钟，截止随之改为第 175 分钟）。
`digest` 作业上限 75 分钟，其 API 等待使用作业开始后第 70 分钟的截止时间，为小时配额恢复和后续收尾留时间。
T88 实验阶段仍受自身时间预算约束。
触及预留底线、等不到恢复或重试后仍限流时，日志记录资源、剩余次数、底线和恢复时间。等不到时还记录本步等待截止时间。
`python -m zucai.github_api summary` 同时向作业日志和运行摘要写入本项目 Release 和日报 API 的实际请求尝试次数
（含重试）。从响应头按资源分别统计每小时总数、最低余量、最近余量和恢复时间。旧用量记录可缺 `limit`，
未观测到的数写「未知」，无相关请求的作业记为 0 次。

## T26 14 场胜负彩每日诊断

T54 在竞彩输入端增加赛事内明确别名表 `data/team_aliases/sporttery.json`，赛程和官方赛果
均先按批准缩写解析规范球队。未知新名称独立建队并保留待审证据
`state/alias_candidates/jc.json`；该文件纳入原 feeds 清单、SHA256 与恢复校验。
不新增数据库表。已存在的重复身份经手动 `cloud_feeds reconcile` 校正：仅批准证据列出的
竞彩比赛可重绑球队，要求来源绑定、主客方向、赛事、准确开球和唯一 counterpart 一致；
保留旧 Team 行，不批量改名。`collection.jc_identity` 单独保存校正结果，
`state/audit/jc_identity_merges.csv` 与 `jc_relink.csv` 跟随事务记录身份与关联变更。
映射与预测仍由原 SFC 逻辑产生，历史重放写独立输出，冻结文件不回写。

T56 采用已批准国家队缩写按球队复用方案。仅将已核实的“阿尔巴尼→阿尔巴尼亚”标为
`scope=national_team`，在明确列出的欧国联、友谊赛、世预赛、欧洲杯、世界杯精确查表；
其他赛事仍限赛事内批准，不做模糊匹配。交叠批准若指向不同规范名则拒绝导入。
这样可将新观察绑定规范身份1149，保留旧1156和历史外键，不引入退役状态或数据库迁移。
日报采集状态后只读 `feed_manifest` 已校验的 `state/alias_candidates/jc.json`：
按待核原名/赛事计数，选择截点前最早 `captured_utc` 的比赛编号，逐条列出状态；
无待核条目时省去待核行。日报只读归档。

T58 `jc_candidate_review` 通过显式计划处置恢复副本的候选队列。只读全部 Team 与 Match，
固定身份/比赛清单及原队列 SHA256，校验候选原比赛、方向、赛事、时间和精确名称。
`distinct` 只表示本次固定库核验无重复，写 `cleared`；`duplicate` / `unresolved`
仍 pending，前者标记 `T54_reconcile_required`，本工具从不合并球队或改比赛。
完整计划、身份清单、逐条核验和 UTC/北京时间另存新审计目录；队列留审计哈希与核验时间。
核验时间之后的日报才隐藏 cleared；旧截点仍显示当时 pending，不倒填历史。
状态沿用 `state/alias_candidates/jc.json` 的导出/恢复，不增表、不改原 reconcile 校验。

T59 在此基础上增加独立的 `candidate-review` dispatch job，仍由审查者触发。
`options.plan` 只接受 `data/jc_candidate_reviews/<名称>.json` 中已提交的原字节，
`version=1` 计划内的 `inventory_sha256` / `queue_sha256` 必须与当次恢复的最新归档相符。
本地等价入口为 `python -m zucai.cloud_candidate_review --archive <副本> --plan <计划> --run-id <新ID>`，
须在归档外的新工作目录执行，选择记录与失败摘要不写进归档。
通道恢复临时数据库、调用原 `review_candidates`，再检查数据库字节未变化；
只原位更新队列、新审计和清单，清单最后写入，写入失败回滚，不重新导出其他归档。
计划哈希不符、归档损坏、同名审计已存在或核验期间归档变化均拒绝处置。

job 与原流程共用 `write-football-feed-data` 写锁，发布仍调用 `publish-football-feeds.sh`；
新增 `PUBLISH_EXPECTED_BASE` 固定核验开始时的数据分支提交，发布前 fetch 发现远端已前进就停止，
不把旧计划自动 rebase 到新队列，也不顺带迁移旧归档的 `.gitattributes`。
其他调用未设置该变量时保留原发布行为。
失败证据与 Git 恢复包留在 Actions artifact；恢复包也不能代替对最新归档重新核验。
新操作不进入采集、预测、记分板或日报 job；原 cron 和原流程保持不变。
线上首批处置及后续日报由审查者另留运行记录，本地副本验收不代表已经正式发布。

`sources.sfc.collect_current_sfc` 仅在 sync 自建 runner 路径运行：复用 C500Sfc 的静态页面解析，
取无参数 `/sfc/` 与 `/jczq/` 根页，必要时另取按期名单。T233 对这三页禁用底层自动重试、拒绝重定向，共用至少 1 秒的站内间隔。
连接失败、超时、正文接收中断、解码失败或 HTTP 500、502、503、504 才等至少 5 秒再试，每页每班最多发 3 次。解析和期号核验在重试之外。
`collection.sfc.requests` 计本步实际发出的 500 网请求。`primary_attempts`、`bridge_attempts` 分别计根名单页和对照页，
另取按期名单时记 `due_attempts`。各页重试前的失败原因记在对应的 `*_retry_reasons`，每条最多 200 字。
根名单页失败记 `primary_error`。对照页失败记 `bridge_error`，已有澳客备用名单时只用备用名单。
仅有 500 网名单时，`ingest_issue` 关闭自建，沿用本期已核实且无冲突的编号，先算完整快照，再比较有 `match_id` 的行数。
新期或场数增加时才写期次、关联和审计，照常核对官方公告。否则连同原核对一起保留。
报告和日报读取本班 `collection.sfc.bridge_fallback`，换上写 `complete`，保留旧记录写 `partial`。
本路径也逐行传递 `primary_snapshot`。对照页缺失或仅漏列某场时，该场既有的 `bridge` 与
`previous_bridge` 作为冲突证据保存，禁止认回旧比赛。
`C500FixtureBridge` 解析出的 bridges 连同原URL/读取UTC/原件哈希传入 `ingest_issue(mapped_only=True)`；
校验 fixture_id、体彩 ID、来源主客球队 ID，沿用已有 counterpart、归档桥接及精确身份匹配。
T35：云端已由 ID 桥接/counterpart 确认的场次采用库内开球时间，不因500页面时间不同拒绝已确定的关联；
无 ID 桥接的精确身份匹配仍要求同开球时间。手工 T07 的桥接时间核验不变。
同场候选经 counterpart 或同联赛/开球/主客 ID 确认后，按 jc > fd > fdorg 取唯一最高优先级；
真实冲突及最高优先级并列仍 ambiguous。桥接命中体彩 ID 且两个500页面联赛标签一致时，云端允许
库内联赛显示名不同，原标签与 matched_identity.league 分存，不生成通用别名，手工 T07 联赛校验不变。
T52：欧国联桥接目标在 `Match` 中不存在时，沿用国家队来源 ID 与精确开球匹配已有比赛，
新映射证据记录 `bridge_fallback_reason=target_match_missing` 并完整保留 `bridge`。
已存在目标仍走严格冲突核验，不因匹配失败而降级；后续刷新会重新检查保留的原对照。
T58：`state/nations_league.json` 是 `nations.collect_editions` 写出的每届采集进度，
保存 day/raw_sha256/accepted/rejected/conflicts；它不生成或提供队名。
`nations.identities()` 读取人工核准的 `data/api_football/nations.json`，其中 `sfc`
映射 500 球队编号/原标签到规范名，`teams` 映射 API-Football 国家队身份。
新增 `data/team_aliases/sfc.json` 仅在欧国联按精确编号读取 `approved + national_team`
条目，必须附证据并与国家队 APIF 身份表一致，再严格核对原标签或规范名。
本次仅核准固定 26164 期有证据的 14 个缺失编号（含原先靠全名回退成功的球队），
未声称覆盖所有参赛国。无核准编号不再靠同名回退；生成 `national_team_name_missing`
和 `missing_teams` 证据后保留 unmatched。已知编号与名称冲突仍按冲突拒绝。
不修改原 Team/Match，仍要求联赛、主客顺序和准确开球全部一致。
新报告只根据该证据、冲突和占位状态展示原因；未发布版本保留“无冻结概率”且不显示概率。
缺桥接不据此声称“竞彩未开售”。CSV 字段不变，旧冻结报告不重写。
不创建或修改 Team/Match。未匹配/歧义的
snapshot 行保持 match_id、matched_identity 为 null，全部14行仍保留；只有已匹配行写 sfc_issue_matches。
T59 将手工 `fetch_sfc` 的未核准编号同样按行降级，不再因该项缺表中止整期；
保留 `national_team_name_missing` / `missing_teams`。已知编号与名称冲突仍抛错并回滚，
其他手工身份、桥接及时间校验不变。CSV 只导出 `match_id` 非空的行，并记导出/缺身份数量，
完整 snapshot 始终保留 14 行；不为缺表行创建球队或比赛。
审计 sfc_unmatched.csv 按期号/序号/fixture/reason/candidates 去重，保留首次原件哈希。
T35 补 provider_home_id、provider_away_id、conflicting_identities 列；`conflicting_identity` 保存
来源双方 ID/名称、桥接双方 ID/体彩 ID、候选库内双方身份及冲突原因。下一次 sync 使用新桥接重试，
旧失败证据不等于已生效绑定；已有成功桥接与新桥接相冲突时仍拒绝该行并保留前后证据。
英冠/巴甲短名在 jc 开售后沿同一500 fixture/球队 ID 桥接补映射，不生成名字相似度规则。
SFC 失败不撤销已采集竞彩，collection.sfc 标 partial 并保存安全原因，手机摘要也显示该状态。

### T96 待核队列

日常采集完成后复核当前队列。只有项目已批准的接口编号实际在球队行生效，或项目已批准的精确队名对照
已经完成归并并由原候选场次指到同一行时，才标为 `resolved`。原因、核对时间、运行编号和批准依据随队列归档。
既有依据均不满足时，还可使用经 `nations.py` 校验的国家队所有者批准，须与原队号、精确名称、唯一同编号绑定、成年国家队赛事及批准时点和范围一致；仅改队列，表结构不变。
`cleared` 继续表示人工核对的独立身份。日报按截点和运行编号显示当前待核及当班自动出队。

`jc_candidate_review plan` 从人工核对的草稿生成 `version=2` 计划，为每条决定保存 `scope_sha256`。
执行时重算当前候选、核对名称和同场冲突涉及的球队行，以及对应比赛证据的哈希，并执行原来的逐条校验。
旧版全清单双哈希计划及旧审计沿用原规则，归档发布仍使用同一写锁和数据分支检查。

### T89 澳客备用名单

`collect_current_sfc` 先用 500 网和 T79 官方证据确定当前应展示的在售期。500 网本班缺少该期完整名单时，才用
`sources.okooo_sfc.OkoooSfc` 读取同一期澳客胜负彩页面。无法确认当前在售期时不发备用请求。采集时重新检查有效售期和澳客停售时刻。
双方时间在采集时都未到而彼此不同时，保留名单供官方核对及 T82 差异说明，报告资格沿用有效官方停售时间。
澳客请求前重新读取 robots.txt，检查按期路径和 UTC 访问窗口。每班上限两次，分别是 robots.txt 和一张按期页。
请求间隔至少 3 秒。限行、405、重定向、期号不符或场序不完整时结束本班备用采集。`collection.sfc.okooo` 记录期号、
备用状态、原因、总请求数及 robots.txt/页面各自的请求数。采集成功时也记录实际来源 URL 和原响应 SHA-256。

澳客页面仅在内存中提取字段。落盘名单保存期号、停售、场序、赛事、队名、精确开球和本源比赛编号，并附响应哈希与采集时刻。
期次快照和官方核对保留澳客来源。澳客印刷队名按原文保存。澳客独立认场仅采用已核实的本源简称或库内精确队名，要求同赛事、同主客、同开球时刻。
独立的 `data/team_aliases/sfc_okooo.json` 按赛事和澳客原名称登记证据及所有者批准。
本源编号与 500 网编号独立。没有可沿用的对应时，未获批异名仍留作未映射。

#### T233 同一期切到备用时保留比赛对应

- `ingest_issue` 按期号和场序找上一行，用原有 `match_id` 查库。澳客的联赛名须与上一行的 `league` 或该场在库里的 `Match.league` 完全相同。
  澳客开球与上一行的 `kickoff_utc` 或 `source_kickoff_utc` 须为同一时刻。库里该场仍在、未取消、开球与上一行 `kickoff_utc` 相同，
  且 `_pending_for` 未查到本期待处理更正。
  主客至少一边原文相同或按 T89 认出同队同侧。澳客自己认到同一场时按独立对应记数。
- 同一编号、`counterpart_id` 互指或联赛、主客球队 ID、开球时刻相同，均算同一场。已有竞彩登记时优先用竞彩。
  若澳客认成另一场或有一边认成别队，写入 `mapping_evidence.requires_manual_review`，标「澳客对应与上一班不一致，须人工核对」。
  读快照或下一班继续走备用均不再认这一行，500 网回来才解除。其余不够条件的行照 T89 独立认场。
- 每一行的 `mapping_evidence.primary_snapshot` 保留原 500 网的 `source_url`、`observed_utc`、`raw_sha256`、
  `fixture_id`、`home`、`away`、`match_id` 和原样的 `mapping_evidence`。连续备用只传递这一份，不逐班嵌套。
  500 网恢复时整期换回，按原 500 网 `fixture_id` 接回旧对照，含 `previous_bridge` 的新旧编号冲突继续核查。
  证据仍在 `state/sfc/<期号>.json`，无新增存档文件。
- 沿用行的 `basis` 为 `carried_from_issue_snapshot`。`refresh_snapshot` 只复核比赛存在、未取消、未改期和澳客未认成另一场，
  可换到同场的竞彩登记。复核不通过时在读取结果里写明原因、清空关联，不回写快照。预测、报告和覆盖清点共用这一读法。
  `collection.sfc.carried` 单列沿用场数，`mapped` 含沿用。报告在期次来源下写沿用场数和原 500 网读取时间。

日报显示「本期名单来自备用来源澳客」，有沿用时写明场数。官方公告核对和 T82 冲突说明使用当期实际名单来源。
澳客不可用时保留失败原因与既有归档，日报仍按有效期次显示可取得的证据。
sync 另写 collection.jc（赛程处理数、赔率快照数、结果窗口数、未解决拒绝行及状态）；
请求总数与新入库数未计量则为 null，不把处理数误写为新增数。sync / apis 合并上一份来源状态，避免互相抹除。

### T98 竞彩备用名单

同一 `sync` 班次中，14 场对照和竞彩备用通过 `C500JcRoot` 共用 500 网根页的响应或最终错误，两边合计最多 3 次。
竞彩备用单独读取时也遵守 T233 的重试规则。完整官方名单沿用原写入。
备用只插入已核实且缺失的 `jc:<体彩编号>`。持久证据在 `state/jc_fixture_backup.json`，通过供数清单校验和恢复。
活跃证明含来源、读取时间、原件哈希、销售日、既有球队 ID 和核对依据。官方恢复后同 ID 更新，字段差异追加审计。
旧归档缺少此文件时视为没有备用证据。

本班补入、缺口和官方变更在 `collection.jc_backup`。预测按截点读取已核实的备用场次和 T94 缺口，
冻结行用 `jc_backup` 标出当时来源。球队模型沿用原流程，市场参考与融合显示缺少官方报价，账户与纸面串关
读取冻结来源判断资格。日报核对官方与备用身份的区别，官方更正队伍或赛事后旧冻件留供复盘。

T190 对官方 `Selling/2` 的未开球赛程，按在售行的核准别名、国家队备用写法和库内精确身份只查不写。
两队可识别且不同，才经同一改期和身份校验写入 `matches`，不存报价。备用身份按官方证据对账，
保留真实的 `Selling/2`。归档 `collection.jc` 增加 `paused_rows`（暂停行数）、`paused_saved`
（成功写入的场数，含更新）和 `paused_skipped`（未保存的分原因计数），原目录的 `retained` 仍表示报价筛选结果。
官方名单中有暂停证据、截点前从未见到 `Selling/1` 且 `retained=1` 的场次，在预测行冻结
`jc_sale_status: "not_yet_on_sale"`，旧模型后台及新来源候选沿用同场标记。日报标「竞彩未开售」，
模型照常计分，无赔率不做市场对照或融合，纸面账户及串关均不接收。已见在售记录的场次不加字段。

T114 将 HTTP 200 且 `success: true`、`errorCode: "0"`、`value` 为空对象或仅含
`vtoolsConfig` 的赛程应答记为官方当前没有在售名单。归档保存 `collection.jc.official_empty_roster=true`、
`schedule_status=complete` 和场数 0，`schedule_updated_utc` 记本次官方接口读取时刻。日报说明
官方当前没有在售名单。本次采集与发布成功且归档水位为当日时，预测批次的新鲜度检查通过。

官方没有名单时，仅用本班 14 场已读的 500 网竞彩根页核对备用赛程。启用备用时，
`collection.jc_backup` 保存 `root_rows`（T98 解析到的当前销售赛程行数）、
`root_raw_sha256`（原件 SHA256）、`root_observed_utc`（读取时刻）。无法核实的字段记 `null`。
日报将成功解析的零行写作「500 网备用名单同样为空」，根页未取得或无法解析时写「缺口数未确认」。

`sfc_state.py` 从数据库导出 `state/sfc/<issue>.json`，含 schema_version=1、issue 全字段及 mapped matches；
纳入 feed_manifest 的路径/哈希清单。恢复时在临时数据库原表数据恢复之后校验14序号、fixture唯一性、
外键及快照/关联表一致性，再恢复现有 SfcIssue 表；不增加 schema，不改变原 TABLES 或旧归档兼容性。
早期只有期号、没有 snapshot 的记录留在原库，导出时记 warning 并跳过，不补造对阵，也不阻塞其他数据归档；
已存在但结构损坏的快照仍报错，不能按旧记录静默跳过。
不存在新造球队/比赛以填补外键的路径，原子替换目的库前完成校验。期次重采替换当前映射，原请求字节仍存 artifact。

`sfc_reports.py` 恢复归档到临时只读库，选北京当日最新一次 run 的两份 T06 JSON，保留原模型概率、版本及
逐行原批次时点。两份 JSON 以 forecast_sources 原路径、SHA256、完整正文存证；forecast_batch 只是引用合并视图，
不是新增模型推断。复用 T07 build_sfc_report 的身份/时间/模型核验和 optimize_cover 动态规划。
云端缺概率行显示「无模型」，概率/单选首项保持 null、复式强制三选；先扣除 3^missing 所需注数再优化已知场。
最少注数超64时 combo=null，显示最低注数和不可行原因，不伪造覆盖率。完整三选覆盖的缺模型行无需补造概率，
其余覆盖仍明确跨场独立近似。T35 候选生成条件为「截止前且所有已映射比赛未开球」，写入前再次检查
截止和这些库内开球时间；未映射行不参与已开球判断，显示「未映射：原因」。
快照/报告新增 `source_kickoff_utc` 保留页面时钟，`kickoff_basis` 为 database / provider / placeholder；
已映射行的 kickoff_utc 和 matched_identity.kickoff_utc 一律来自库内 Match。
未映射行仅在北京整点00:00且日期与同期期内其他场次不一致时标 placeholder，保留原值并注明待核实，
同日期的正常午夜场不自动标占位。报告每次只读重查未映射行，复用归档桥接并查询最新恢复库，
已映射行刷新库内时钟，仍核对原身份与冻结预测。不会改写源期次、球队、比赛或预测文件。

每期最新四文件在 `sfc/<issue>/{report.md,report.csv,sfc.json,manifest.json}`，相同内容冻结在
`sfc/<issue>/history/<run-id>/`。同 run 的报告输入变化时另存 `<run-id>-mapping-<报告输入哈希前16位>`。
相同行内容、来源、14 场和任九注数上限重复运行不新增；任一上限变化也另存指纹版本，旧历史永不覆盖。
换批保留旧历史，写失败恢复当前视图。每份清单验证JSON/MD/CSV原字节，
引用的 T06 原件也核验；`sfc/** -text whitespace=cr-at-eol` 保留发布与恢复字节。

### T191-2 胜负游戏往期开奖

数据分支的 `sfc/` 下只用平铺文件存开奖数据。这里的子目录留给期号，新增其他目录会影响 14 场报告读取。

- `sfc/draws-YYYY.jsonl` 按期号前两位确定年份，期号升序，一期一行。只写有完整赛果串和奖级的官方记录，保留原文和来源凭据。来源空项写 `null`，字段路径列在 `missing`。
- `sfc/draws-state.json` 记录各年份文件的 SHA256 和行数、已连续读到的期号、23001 所在页的检查结果、待公布期、暂停情况、500 网核对队列、最近一班统计和离线报告。读取前核对年份文件集合、哈希和行数。
- 重读同一期有变动时保留原行，把两次来源、时间和差异追加到 `sfc/draws-audit.jsonl`。500 网的逐项核对另写 `sfc/draws-check.jsonl`，队名写法差异单列。

文件为 UTF-8，每行以 LF 结束，先写临时文件再替换。原件由 `RawStore` 留在采集电脑。
离线报告单列 2023 年以来的期数、缺期原因、自检差异数和官方采集状态。是否连续读到 23001 看从首页逐页补到的位置，单独找到 23001 所在页不算补齐。
离线报告只读既有名单和 `sfc/settled.jsonl`，不改结算。开奖记录不入库，不进模型，也不放进 `collection`。

### T191-3 往期开奖的半场比分

记分板在临时比赛库删除前只读查询 `teams`、`matches` 和 `results`。用核验过的年份文件和
`draws-state.json` 的 `half_pending` 找到待补场次。老归档缺这份清单时从年份文件重建。
取消、没有日期或全场比分的场次不补。补录失败只记日志，记分板继续。全程不请求外部服务。

- 主客队各自用全名和简称去空格后，精确查库内队名和别名。两种写法都没找到才按全名查
  `data/team_aliases/sfc_history.json`，只用于往期开奖。表的 `version` 为 1，`names` 按全名索引。
  每项用 `canonical` 指明库内队名，只有 `status` 为 `approved`，且 `approved_by` 为所有者、
  `approved_utc` 为 UTC 时间、`approval_pr` 为本仓库 PR 链接的条目才生效。
  `evidence` 至少一条，每条含 `issue_no`、`seq`、`side`（`home` 或 `away`）、`date`、
  `opponent`、`score`、`match_id`。格式无效时拒绝整张表。
- 库里的主客顺序和全场比分须与官方一致，UTC 开球日在记录日期前一天至后一天以内。
  有半场比分的来源必须一致，且任一队半场进球不得超过全场。多个来源一致时按 `match_id`
  字典序取第一份凭据。已补的行永不替换。
- 唯一新增的归档文件 `sfc/draws-half.jsonl` 按 `issue_no`、`seq` 升序，一场一行。
  `half` 写作 `1:0`，`source` 为赛果来源，`match_id` 为比赛库编号，`result_available_utc`
  沿用该赛果的可知时间，`filled_at_utc` 为首次补录的记分板运行时间。整份写入临时文件再替换。
- 离线报告按 `feed_manifest.json` 校验球队、比赛、赛果三张表的哈希、字段和行数，逐场重查，
  按年统计「官方没给」「已补」「还差」，列出来源、原因和未认出的队名。
  复核已补行时沿用补录的认场和比分检查。找到候选且半场比分相同的，按首次补录的来源计入「已补」。
  若所有候选中都找不到原比赛编号和来源的组合，另列在「比赛编号或来源变化」中，`saved` 为原补录行，
  `current` 为当前全部候选。仅多出一致来源时不列。没有合格候选或半场比分变了的才记「和库里对不上」，
  计入「还差」。复核不改补录行。官方后来给出半场比分时以官方为准，
  包括只在 `draws-audit.jsonl` 里留下的新值。原补录行留存不用，双方不同的另列。
  补录和完整归档的报告都不写官方记录或状态文件。补录文件不参与结算、预测、训练或参数选择。

### T87 任九模型复式

T169 按所有者决定将 14 场和任九复式默认上限均改为 864 注，分别冻结在 `max_lines` 和
`pick_nine_max_lines`。14 场默认值由 `DEFAULT_SFC_MAX_LINES` 统一提供。日报读取报告本身的上限，旧报告仍显示 64。
现有生成入口 `zucai.sfc_reports` 可以为新报告指定 `--pick-nine-max-lines`。
任九只展示复式，默认实力诊断和身份待核说明保留在 14 场之后、任九复式之前；没有方案时在复式标题下说明原因。报告须在停售前发布，逐场发布时间须早于开球。缺少可用赛前概率、
使用默认实力、身份待核或开球时刻为占位的场次均不参与。遇到官方场序或主客冲突，沿用日报 T82 的屏蔽规则。

动态规划同时选择 9 场和每场的 1 至 3 个结果。以已选场数和总注数为状态，保留模型覆盖概率最大的组合。
T102 为新复式先将各项模型概率四舍六入、五成双取到六位，用整数概率乘积精确比较。全包覆盖为 1。
最高覆盖相同时先取注数少的，再比较整份方案全包场次的最高单项概率，从低到高优先。双选按相同顺序比较，
仍并列时按原场号。单场按六位概率从高到低取结果，概率并列依主胜、平、客胜排序。所有选项数相乘得到注数。
14 场复式改用同一排序，保留全选 14 场的要求。旧冻结报告适用其原规则和计算结果。
在跨场相互独立的近似下，各场所选结果的概率相加，再逐场相乘，得到 9 场全中的估算概率。
日报附原场序、总注数、按每注 2 元计算的金额和复式自身的九场全中概率，不再展示任九单选表、单选概率或模拟，也不与单选比较。

确认版报告由同一份冻结球队概率、注数上限和可核实的首次发布时间导出复式方案。旧版报告、清单和已结算记录保持原字节，
不补发、不改上限。每期使用最后一份按时发布的报告，按其中冻结的上限结算；已有 64 注期仍按 64 注，新报告才采用 864 注。
赛后独立核对所选 9 场已知的常规时间赛果。`scoreboard/summary.json` 的 `sfc.pick_nine_multi` 保存
全中与否、赛果可知时刻及原冻结报告路径和哈希，日报在任九复盘中引用。14 场整期结算、虚拟账户和纸面串关
沿用各自的流程。BET 禁用。

**进攻/防守强度与一万次模拟（T77）。** 每条冻结预测新增 `team_strengths`（仅展示，不参与任何计算；取不到时为 `null`，不影响预测）：
主客队的 `*_attack_index`、`*_defence_index`（100 为该模型全部已拟合球队的平均，越高越强；防守指数已把「数值越大丢球越多」的参数方向反过来）、
`home_expected_goals` / `away_expected_goals`（这场比赛的预期进球，与胜平负概率同一组参数）、`*_default_strength`（该侧用了默认实力）。
日报在预测表下方按此列出一张小表；旧批次没有这个字段，日报字节不变。
`zucai.simulate` 对已冻结的概率做 10,000 次抽样：14 场一节保留一行「中几场」的分布（全中、错 1 场、错 2 场、错 3 场及以上），
种子由期号与冻结预测哈希导出，可逐字重现；同时保留精确算法（逐场卷积）供对账。单场胜平负不做模拟（公式结果是精确值），
测试只验证抽样与公式在抽样误差内一致。模拟不读取赔率或市场信息，不改变任何预测。

**14 场预测不依赖竞彩（所有者 2026-11-19 定）。** 每日预测原先只覆盖竞彩列出的比赛（今、明两个北京日），外加欧国联的胜负彩场次，
所以一期里竞彩不卖的场次没有预测。现在「轮到的那一期」（`zucai.sfc_sequence` 的 in_line）里每一场对上了库内比赛的场次都是预测目标，
不论竞彩卖不卖、也不论离开赛还有几天：`cloud_predict.open_national_fixtures` 按北京开球日把它们加入每一班的预测，直到该期截止，
即每班更新一次。今、明两日之外的批次与竞彩不卖的场次标 `sfc_only`，与欧国联场次走同一条通道（不进虚拟账户与纸面串关，日报的竞彩表不列）。
没轮到的期次不加。
**竞彩编号指向空记录（T190）。** 500 网对照的主客方编号与开球时间须一致。目标缺失时，先核对编号行的球队，
再用名单印法和获批编号简称补全，认到不同球队则报冲突。沿用同赛事、同队、同时刻的库内查找和 T78 条件，
证据保留 `bridge` 和 `bridge_fallback_reason=target_match_missing`。后续采集重新核对，优先选已核实的竞彩记录。
欧国联继续走 T52。

**名单自带赛程（T78）。** 库内没有对应比赛的场次（例如法乙：football-data.co.uk 只在赛后给赛果）由名单这一行本身充当赛程：
采集期次时，竞彩没卖、库里也没有这场比赛、两队都是库内已有球队且在该联赛已有比赛记录、开球时间不是占位时间的，
写一条 `matches` 记录（`source='c500'`，`match_id='c500:<来源场次编号>'`）。不新建球队、不改名、不加别名；映射依据记 `sfc_own_fixture`。
其后各步重读快照时只认不建；竞彩开售或接口有了这场赛程后，映射自动改到正规来源那一条。来源改开球时间的，下一次采集时跟着改。
单联赛与合并模型都可按 T93 预测各自目标赛事的名单自带赛程。自带赛程只有对阵和开球时刻，属于预测输入范围。
报告与日报在表下写明哪几场取自期次来源本身（第三方）。
胜负彩来源印的俱乐部简称（如「达姆施」）与库内队名不同、又没有竞彩编号可对时，读 `data/team_aliases/sfc_clubs.json`
（`zucai.sfc_club_names`）。批准条目保留原赛事和出处。T122 按 500 网球队编号和印出的简称完全一致跨俱乐部赛事复用，
只用于 500 网胜负彩的名单关联和公告核对。相同编号及印法指向两支球队时，加载报错并列出两个条目位置。
映射依据记为 `approved_club_short_names`，球队别名表不写入这类简称。竞彩备用赛程仍按原赛事读取批准。

T122 在 500 网名单关联阶段读取 `data/team_aliases/sfc_leagues.json`，先统一名单和对照页的赛事名称，再核对球队、
主客顺序和开球时刻。自带赛程使用库内赛事名，原始印法随快照保留。没对上时，逐场列出未登记的赛事、待批简称或
原有身份、时间问题。未批准简称的候选只作为复核线索，同班采集归档记录期号、场序、主客、来源球队编号和印法；
同赛事同时间只有唯一候选时，也记录该场的库内编号及对阵。日报汇总本班待批简称和受影响场次。

### T93 胜负彩补充场次的模型范围

`cloud_predict` 在预测前把当前期次补充的比赛 ID 交给 `predict_batch`，当次冻结行标记 `sfc_only`。
所有模型依其训练来源和预测目标登记胜负彩范围，也支持通过 T78 核验的 `c500` 自带赛程。
未获确认的身份和已有多个候选仍保留待核。模型使用原冻结训练参数，输出中保留原比赛 ID、真实来源、赛事、模型版本和可用性标记。
有占位身份或缺少有效球队历史时，按现有默认实力规则披露，任九候选继续排除这类场次。

同场同时存在库内竞彩及其他来源时，已核验的竞彩记录优先。刷新只读映射时，以同赛事、有序主客队和精确开球时刻为依据，保留原归档。
赛前记分选择也以赛事、主客、开球时刻配对，仅在竞彩预测已证实赛前发布时，从活跃样本排除对应的非竞彩 `sfc_only` 行。
同一版旧冻件和评分记录保持原字节。竞彩日报、虚拟账户、纸面串关继续用各自的既有范围。

T103 在单联赛模型的 `sfc_only` 范围内沿用已核实映射，使用原赛程的比赛 ID 和来源。期次名单关联到
不同供应商的赛程时，模型按同联赛、已有身份和赛前时刻计算，默认实力仍按原规则标记。这个权限随该场
胜负彩范围使用，普通竞彩路由、训练语料范围和池模型继续沿用原规则。

**身份待核标记。** `data/identity_reviews/pending-identities.json` 列出「同一家俱乐部在库内还有另一个队名、尚未合并」的队名对
（`canonical` 是竞彩中文名，`other` 是另一个库内队名）。生成 14 场报告时（`zucai.identity_pending`），如果某场比赛的一方在清单里，
且另一个队名下还挂着**同一联赛**的比赛，该行写入 `identity_pending`（`{"home"|"away": {"name", "other"}}`），
状态栏注明「身份待核」，并且不进入最高项置信度排序和任九复式。标记只读当前库，不改冻结预测、不改比赛和球队；
两个身份合并后另一个队名不复存在，标记自动消失。它与「默认实力」互相独立：一方只有一两场历史时不会被标「默认实力」，但会被标「身份待核」。

T39 新候选报告和manifest均记录 publication_schema=1、generated_utc（真正算完时刻）、sale_end_utc、
published_utc=null、sale_state=deadline_unconfirmed、publication_commit/evidence=null。
首次push后 `sfc_reports --confirm-publication` 从远程 data/football-feeds 可达的完整历史读取首次新增
candidate sfc.json 的提交 `%cI`，核对该提交原始blob SHA256；仅本地未推送提交、浅克隆、缺提交或哈希不符都不确认。
追加 `<candidate>-published-<commit12>` 四文件版本并刷新当前视图，再发布；原候选、forecast.json与哈希不变。
存好严格早于停售才标 published_before_deadline，等于或晚于标 missed_deadline；缺证据标 deadline_unconfirmed。
Git提交时刻只有整秒，计算时刻保留微秒；同秒截断仅用于检查发布时间是否早于计算，不改变停售的严格比较。
初次生成与确认都写Actions摘要，首轮push失败仍显示存好未知。Git提交时刻按任务单使用，不声称能查到服务器接收日志。
digest对旧报告可只读查Git补证据，无法取得则未知；这两种不合格状态只显示对阵及“无冻结概率”，无概率/复式列。
`read_reports` 默认过滤新格式未确认/迟到候选，旧诊断记录和手工T07兼容；不修改 scoreboard.sfc 的计分/结算公式。

`scoreboard.sfc` 选择截止且所有比赛开球前最后一份报告，不把事后重建作为诊断。只在14场全部有 finished、
完整90分钟比分、身份一致、captured/published 且报告之后/结算截点之前可知时追加 `sfc/settled.jsonl`。
每条含 issue_no、报告路径/哈希/生成时间、settled_utc、single_hits、single_evaluated、combo_all_hit、14行原概率/首项/复式项/赛果。
缺模型行不计首项命中，不可行复式的 combo_all_hit=null；一期仅追加一次，不覆盖旧诊断。
summary.sfc 保存 issues、average_single_hits、hit_distribution、latest、settled_sha256 与固定诊断/BET禁用标记。
T169 在各正式模型块（旧单块则在 sfc 直接）新增 `multi_by_max_lines`，其中 `sfc` 与 `pick_nine` 分别保存
按冻结上限分组的 `{max_lines, issues, all_hit, not_generated}`。上限从结算引用的报告读取并核 SHA256，
无法读取时 `max_lines=null`、显示「上限未记录」。14 场复式未生成计入本组已结期数并单列，不计全中或未全中；
任九沿用只有方案才有结算的口径。64 注与 864 注互不相加，新旧正式模型分别统计，单选统计不按上限拆分。
记分板末节在各模型块显示两份复式分组合计，无已结期时说明；每周成绩单和日报不增加合计。
记分板末节显示诊断；SFC JSONL 与记分板四文件一起写，失败一起回滚，既有概率评分和竞彩账户公式不变。

`sfc_digest.section` 只读并核验以上档案，在今明预测之后显示最新期号、第三方截止、14行概率、复式注数与覆盖、
上一已结算期命中数；没报告时仍从归档快照列14行。T35 将未映射、占位开球时间和无模型分开展示，
占位时钟注明待核实，缺概率的三选明确「全包＝无预测」。结算条件及记分口径不变，未齐14场身份/赛果继续待结。
不新增资金账户、不估奖金、不做任九。
真实 sync/predict/摘要/结算验收由 Claude 在 Actions 执行，离线 tests 不承担访问能力证明。

## T20 欧战采集与一次性 API 回填

`cloud_feeds backfill --source` 默认仍为 fd，完整保留 T18 路径；fdorg 只允许 CL，
默认从配置的最早可读年到按 7 月换季的当季；apif 默认 3/848 的已核验 2021–2026；显式选择还允许原九联赛，年份只取配置的 `seasons_available`。
API 范围只接受四位起始年，禁用未核验历史范围；真实套餐/分页失败记 partial，不当空成功。
沿用原下载器限速、原件校验、APIF 持久配额与 reserve=10，所有分页完整后才进入后续导入。

`cup_identity` 仅作用于三项欧战：先从同源生效的国内联赛数字 ID 与库内已确认的杯赛 ID 绑定
建立锚点，再复用 T09/T10 主客方向图；不改变国内联赛待审候选流程。只用比赛 ID、主客方向和
UTC 时间，不用队名相似或比分。源联赛的完整生效别名须不存在反向冲突，未出现在杯赛中的竞争 ID 也检查。
请求或响应带状态/轮次等筛选、解析拒绝或不完整分页的原件不能提供新图证据；
fdorg 还须有与原件行数相符的 `resultSet.count`，不能把缺计数的片段视为完整响应。
日期/赛季覆盖按赛事单独核对，相关竞彩比赛 ±180 分钟邻域必须完整。竞争边、跨原件身份和反向别名冲突不猜解。
回填先下载所选全部赛季、联合核验后才逐个离线重放，较新赛季的竞彩证据可用于较早季的同源 ID。
直接 fetch 重复指定多个杯赛 `--season` 也先联合核验，后续下载失败仍导入此前完整范围再报错。
日增量和单范围 fetch 在当前完整响应内核验；边界不足时保留未知身份。
旧 `fdorg_verify` 的国内联赛双循环完整性检查对 CL 明确给出不适用原因，不套用联赛队数或异常退出。

运行期生效别名不改仓库 JSON；证据追加 `state/audit/{fdorg,apif}_cup_aliases.csv`，
导入器通过既有 `teams.aliases` 保存来源 ID 绑定，随原表归档；之后导入复用已确认绑定。
未知身份仍使用来源前缀并写原未对齐 CSV。存量独立身份不自动提升或合并，沿用原导入器拒绝规则。
jc > fd > fdorg > apif、只填空 counterpart、常规时间比分、历史 assumed=3h、增量 captured 均保持原样。

`collection.<source>` 记录分赛事赛季解析、来源入库/赛果、链接竞彩、拒绝/疑似重复和球队对齐统计；
分母为该范围不同的球队数字 ID，跨季总体再次去重。Actions 摘要展示相同口径，日增量单列三项欧战。
不改变 schema、feed manifest 版本、导出表格式或既有冻结文件；仍恢复归档并校验来源行数与 forecast 哈希。
workflow_dispatch 的 source/leagues 通过环境变量和 Bash 参数数组传递，API key 仅从 Secrets 注入。
backfill 不触发模型训练，欧战模型由 T21 处理。

## T33 赛前技术特征与独立实验（第一轮）

T34a 的前瞻入口独立于下述历史回放命令，不改第一轮产物、协议或结论。

`features/stats.py` 从已恢复的 `match_stats` 建立只读版本索引，不创建表、不抓取数据。
`StatsFeatures.build` 的截点为 `min(as_of,kickoff)`；窗口保留同来源、同联赛最近5/10场
已结束比赛，历史开球+3小时必须严格早于截点。同场对手视角取同一 match_id 的另一队，
不重复累计 counterpart。缺比赛/统计、非90分钟、未知时段均保留缺失，不用更早场次凑数。
每项输出有效 n/N、算术均值、90天半衰期加权均值、比赛ID、原件哈希、版本与可知时间证据。
权重为 `exp(-ln(2)*距截点天数/90)`，只有 N 场都有效才输出均值；0有效，null不填0。
研究字段包括 xG/xGA、射门/射正/被射正、角球、主客子集、红牌比赛标记、T13休息天数；
对手DC参数只在参数截点早于比赛特征截点时返回。本轮阵容不入模，标 not_used_in_first_round。

时间口径分开保存：T34a 按所有者决定扩展 `strict`，backfilled 行以真实 captured_utc 作为
effective_available_utc，严格早于截点才可用，证据保留原 backfilled/available/captured；不改库中旧行。
T33 原数据的回填 captured_utc 晚于其历史截点，仍以 backfilled_not_known 拒绝，冻结协议与结果不变。
captured 行要求自身 available_utc 与 captured_utc 均早于截点，并且 available 不早于 captured。
`backfill_replay` 的规则不改，显式以历史
开球+3小时假设回填可用，携带真实后采时间，不称当时已知；最新回填可能含后来更正。
captured 更正仅选择截点前可用版本。训练样本的 feature_cutoff 是样本自身开球，
fit_cutoff 是该轮训练边界，两个时间分别保存，评价周不能倒灌进过去的训练特征。

`predict/experiments/intensity.py` 为独立 DC 强度回归：
`log λh=b0+home+b_for*log1p(home_for)+b_against*log1p(away_against)`，
`log λa=b0+b_for*log1p(away_for)+b_against*log1p(home_against)`。
只用四项同供应商近期衰减统计解释强度，以90分钟整数进球作似然标签；xG不强转整数，
射正数不当进球。截距、主场项、两项系数、低比分rho均在训练折拟合，系数边界仅作数值约束。
新名为 dc-xg-v1 / dc-sot-v1；消融去掉 against 项，两臂共同要求四项齐全、至少11场，
训练比赛及回退行集合一致。预测rho若需合法性裁剪则记录。仅复用T15训练折平局偏移，
不增加第二轮的特征校准层。TEAM 拟合、先验、校准、选窗均不读取赔率。

`evaluate.py` / `metrics.py` / `command.py` 实现冻结协议：2024/25月度选择5/10场窗口，
2025/26按T15周一及7月季初边界逐周重拟合；所有臂半衰期固定90天。
基线是原样 DixonColes 实现及未知球队先验，不声称复现线上后来调参的配置。
统计不足或拟合失败时两臂均回退对应基线，逐场保存实际与请求版本及缺失原因，
全目标和真正实验共同样本分开。只在所有拟合/选窗结束后，将明确counterpart且同联赛、
主客规范ID一致、开球相差不超过3小时的 jc had 截点前完整报价去水，作为 MARKET 列；
无同场同时报价则为 null，不用 fd 收盘价替代。赔率不进入历史训练帧。

指标包括不裁剪的LL（零概率为Infinity字符串）、三分类求和Brier、并列首项均分命中贡献、
10桶校准、平局偏差和覆盖率；比分Brier使用现行归一化0..9网格加概率0的其他类，
超网格真值仍评分，另留归一化前排除质量，不声称尾部已校准。六组配对对照固定同为raw
或同为calibrated，按UTC周整块自助2000次、seed3301、95%区间；跨联赛同周共用块。
联赛/赛季、冷启动、统计缺失分别汇总，欧战没有足够统计时明确未覆盖。
`group_comparisons.json` 对冷启动/统计缺失的两组分别给出全部六项配对区间，供应商和时间口径分开。
它只读取已保存预测，不重新拟合或选窗；记录生成代码版本和原预测文件哈希，可单独追加复核。
历史回放不是新增未见验证；无选择期实验时默认5仅作诊断，不宣称有效选参或模型改善。

入口用SQLite只读URI与query_only，并核对前后库哈希；输出禁止覆盖。
数据分支 `experiments/t33/<批次>/` 保存 protocol/input_manifest/summary、逐场预测及特征证据、
每折参数和训练ID、选窗输出（JSONL.zst）及SHA256SUMS。正式分支 reports 只提交
README和SHA256SUMS，合计不超过200KB。无生产模型注册，不修改 params/P2/BET/T28。

## T34a 并行模型与冻结输入、实际可知时间

`store_rows(..., daily=True)` 只在 Match.finished 且本次真实 captured_utc 严格晚于开球+2小时时
写 `availability_basis=captured / available_utc=captured_utc`；历史 backfill、未完赛、边界相等均保持
backfilled/NULL。相同原件/数值沿 T31 去重，不改已有行可知时间；更正新增 version，含历史值保留的
partial_null_retained 复合行仍标 backfilled，不把继承值伪装成本次观测。三张行表格式、分片、恢复列不变。
`stats_availability` 按三表全部存储版本计数，coverage 增加 availability_basis_counts、availability_rows；
每个请求范围行另加 captured_rows。fd 起始年2026映射供应商季2627；同范围不同 phase 引用同一存储计数，不能相加。

现有晚班 cloud_stats daily 原端点及预算不变。现有 apis job 的早班新增一次无体育网络请求的本地处理步骤：
若本工作目录已有普通采集下载的 fd 原件，调用 daily --endpoints fd。`stats_captured_fd` 只读取本UTC日已抓取、
不晚于运行时刻、在计划范围内的九主联赛CSV；URL/SHA/sidecar 仍经 load_raw 校验，按原件哈希记游标，requests=0。
早班这一步只保留所需 GITHUB_TOKEN，不传 API_FOOTBALL_KEY。
FD普通赛程抓取仍只有UTC周一early，不重复请求。回填 ingest_fd 仍只附着实体 fd 行；日常路径还允许不存在实体fd时，
沿唯一既有 jc.counterpart_id 精确链接、同联赛且开球±3小时附着；provider_fixture_id 保留原fd ID，
match_id/team_id来自既有jc比赛。store_rows/check_stats验证这个确切链接，多个候选拒绝；不创建/修改比赛球队、
不改任何导入器或 _Teams.resolve。外部行表仍先验证上传后接纳，失败照旧回滚。

**T107 日常补采与日报。** 正常早晚班和手动 `daily` 都运行技术统计步骤，沿用每班 300 次上限。
赛后选择先核对库内已完赛比赛与可信的接口终场索引。早一班未取到的仍保留补采机会，不随开球日翻过旧窗口而失效。
API-Football 的四个 xG 实验联赛还会检查已有统计是否具备双方有效 xG。未核实的身份与终场状态继续待核。
FD 本地回放略过留作证据的跳转响应，读取通过原有校验的 200 CSV，仍按原件捕获时间和哈希保存与去重。
统计失败沿用独立运行，日志与日报只传递脱敏原因码。日报还列出两条实验线最近有赛前预测发布的日期，
只有连续三个北京自然日均有可核实的零场记录才提示停摆。旧归档没有相应记录时保留原展示。

**T120 伤停采集顺序。** 每日 API-Football 技术批次先用共享配额请求北京日的伤停页，再按原逐场队列补采统计。
各联赛每天复用同一个伤停游标，历史回填仍先跑逐场端点。`collection.stats` 保存伤停已采页数、逐场请求数和各自的原因码。
随后的 FD 本地回放保留 API-Football 的两个结果及其原 run ID 和观测 UTC。日报顶部仅引用本班、截点时可见的记录，
分开显示伤停和统计状态。旧清单继续使用当班步骤的采集失败提示。

**T201 每日技术存档。** 日报和运行摘要的分项共用中文原因表。每日技术存档失败（含选库失败）时，
`feed_manifest.json` 的 `collection.stats.daily_archives` 分别为 `apif`、`fd` 保存北京日期、班次、
观测 UTC、失败班次及存档失败的原因码。失败时不提交暂存的行和进度。本班报告的 `reason_codes` 保留全部
原因，`archive_failure_code` 单记中止存档的原因。日报和运行摘要在「一行没存上」后只写这一项。
只要本班有拒收行，就另列实际存入和拒收行数，存档失败时存入为 0 行。
同一北京日后续班次继续带上未补的失败记录。接口技术数据有行入库，或 FD 文件全部有成功进度后，
仅在补上的班次显示两班的北京时间。跨北京日不再显示或结转，英国站的每周重试仍独立按 UTC 周判断。

Actions 确认原模型四件套与清单已推送到数据分支后，实验阶段才调用 `experimental_archive.freeze_parallel`。
另复制临时库、从既有 Release 恢复技术行。恢复、计算、拟合或上传失败时保留本班空缺及原因。
实验附加发布与正式预测独立。run 记录 `experimental_protocol` 激活截点。
两个模型严格固定射正九联赛N10、xG英西意N10/德N5、半衰期90。所有者采纳 PR #68 建议修 1 后：
训练标签仍须 `kickoff < available_utc < 拟合截点`；训练特征在样本各自开球前用 backfill_replay，
对历史统计作开球+3h 可用假设，与 T33 一致。目标特征截点仍是当批原模型训练截点，使用 strict：
backfilled 行须真实 captured_utc 严格早于截点，有效可知时间取 captured_utc；原标记、捕获时间保留，
captured 行既有校验不变。已捕获的回填可以用于之后的预测，避免把存储标签误当成永远不可知；
不把训练回放冒称历史实时验证。T33 历史截点早于回填实际捕获时刻，原协议、测试与历史结果不改。
fits、每条训练证据与目标 features 均写 training_availability_mode=backfill_replay 和
target_availability_mode=strict_capture_time，实验文件头和预测行也保留两字段。availability_mode
在目标文件仍为 strict（兼容旧冻结读取），训练快照为 backfill_replay。沿用 StatsIntensity 原始未校准分布，
参数由拟合估计；特征/先验/选窗/拟合/校准不接收市场字段，不传正式模型作回退。

`experiments.history` 只在内存中按已核验 counterpart（规范主客ID和联赛一致、开球±3h）或完全相同
联赛/开球/主客ID合并历史出场；代表顺序 jc > fd > fdorg > apif，统计仍保留供应商、原 match_id/stat_id。
历史可结束边界用组内最晚开球+3h，训练特征截点用组内最早开球，冲突标签跳过并计原因。
这是实验窗口去重，不改变库内身份或正式训练数据选择。所有已知来源的同规范球队历史均进入窗口，
不只保留有统计的场次；目标最近N场有null/非90分钟/截点之后或相等时才捕获的统计即缺失，不往前补一场。
有效行冻结四项输入的n/N、历史ID、每项值、原件哈希、版本、captured/available、系数哈希和模型版本；
无效行冻结null概率及明确原因，始终p2_ready=false、experimental_unadopted。

每个两日目录的 experimental.json 由稳定排序JSON序列化，SHA256进入 forecast_manifest.files；
原 forecast/report 内层清单不变，旧归档无实验字段照常校验。`attach_experiments` 写入附件、哈希和本地归档时间
`experimental_published_utc`。T55 远端回执用于判断实际发布，记分板取生成时间与已证实发布时间中的较晚者。
load_experiments 按文件先完整校验再接纳行；JSON、身份、时间、概率或必要字段格式异常时整文件跳过，
同一比赛/模型重复、缺失原因缺漏、非法P2标签类型及夹带market对象也在该边界拒绝，避免进入下游后才失败。
将相对路径、批次、invalid_experimental_file 与错误明细写入 summary.experimental_audit.invalid_files，
不接纳该文件此前已解析的部分行。其他附件、正式评分和账本继续运行；归档 SHA256 校验不放宽。
完整每日JSON副本及训练样本特征、系数、训练ID打包不可变ZIP到本批按 T166 选定的 Release
`experiments-YYYYMM` 或其序号库，复用 stats_release.upload_verified/upload_checksums，不上传空校验清单。
Release JSON与数据分支冻结副本
同字节；实际交付裁决以 forecast_manifest 时间为准，晚于开球则摘要记空缺且不评分。
数据分支 experiments/<批次>/ 不新增全量文件（本任务无需建立该目录）；若后续加索引，只能README/SHA≤1MB。
main无实验结果大文件，T33已入数据分支历史不重写。

summary.experiments.rules 固定：每联赛前瞻共同n≥200；实验−正式LL<0且UTC周整块2000次/seed3301自助
95%上限<0；共同样本三类概率等宽10桶、按桶内数量加权的绝对校准偏差不劣；共同有效数/实验启用后的
同联赛正式已评分数≥90%。迟到、缺附件、空缺留在分母，只匹配同比赛同批次。规则满足仅提示
“达到采用门槛，待所有者决策”，不替换模型、不改params/P2/BET/T28。日摘要照录 experiments 小节，
首行“实验 · 不下注”；原昨日结算均值先过滤实验评分，原累计和账户统计不混入实验。
真实验证包括首次晚班、captured积累一周及至少14天并行，由Claude执行，本地离线测试不冒充这些结果。

### T109 赛前联网事实

采集器只提交联赛名、库内球队正式名、已批准的外文名、北京时间与 UTC 开球时间。使用同一供应商适配层，
搜索仅挂 `deepseek_web_search`。首轮没有合格行且响应完整时，最多再用一次无工具请求整理行格式。
提示词 v1 的两个文件按「研究原字节、NUL、补救原字节」拼接校验 SHA-256。事实逐条绑定标注网址、来源日期和原句，
可按球员原名回查标题或摘要。出处与时效都通过才计人数，首发原句另存。展示内容只标「来源提及」。

每场冻结文件为 `web_research/facts/<开球北京日>/<比赛编号>/<运行号>.json`，同目录的
`<运行号>.raw.json` 是研究及补救响应的证据，不作展示输入。目录中的比赛编号用 `jc-<数字>`，兼容 Windows 检出和 Actions 附件。文件内的 `match_id` 保留 `jc:<数字>`。记录格式 v1 使用
`schema_version`、`match_id`、`run_id`、`kickoff_utc`、`collected_utc`、`status`、`home`、`away`、
`lineups`、`truncated`、`prompt_version`、`prompt_sha256`、`raw_sha256`；预算中止可另有 `budget_reason`。
每方使用 `status`、`reason_code`、`missing_n`、`questionable_n` 和 `records`。逐人记录包括比赛和主客标识、
球员名与编号、状态、原因、来源、出处、来源日期、采集时刻、运行号，并附 `quote`、`provenance`、`freshness`。
球队模型、实验模型和模拟账户没有这份文件的读取入口。

`data/web_facts.json` 控制每日是否运行、启用时间、每日额度、场数与累计试跑额度。每日配置缺省关闭，直到
累计 30 场的最终提示词版本通过任务单的三项门槛。门槛已于 2026-12-04 通过（32 场次），每日开关随即打开。
自动采集每班最多 20 场，每日预算上限 1 美元。六联赛最多 5 场作对照，先查其它联赛。
启用时间登记为 `2026-12-04T05:00:00Z`，早于开关实际合并的时间（约 06:51Z）：所有者 2026-12-04 决定把当天 05:25Z 那次达标试跑
（运行 47273522816，10 场）采到的记录也放进日报。「赛前缺阵一览」展示的是采集时间晚于这个时刻、且早于该场预测截点的联网记录；
更早的三次试跑不展示。每日采集到启用时刻才开工，日报用它筛选记录，T146 将它随预测冻结供联网出处清单复核。
候选为当前在售、尚未开球且距开球 20 分钟至 36 小时的比赛。首次查询和临近开球的重查共用任务单到期规则。
批次最多 8 分钟，在 6 分半后不再发起新场，补救请求需要至少 90 秒。每日及试跑分别按已留存的用量约束后续批次。

T145 将事实采集交给 `web-facts` 作业，在 `sporttery` 结束后、`predict` 开始前串行运行。
作业从刚检出的数据分支读取已核实的在售与身份快照，竞彩同步失败时可使用之前的归档。
当班新证据在预测前发布，合格记录可进入当班日报，并避免在预测的实验发布阶段改动数据分支头。
每日入口限 `main` 的定时班和手动 `daily`，沿用预测的期次检查与 `apis` 失败守卫。事实作业失败、超时或跳过时，
预测按原条件继续运行。作业上限 14 分钟，采集步骤上限 9 分钟。采集成功且写入新记录时才发布。

手动 `operation=web-research` 配合 `options` 中的 `mode: facts` 只运行 `web-facts`，使用 `max_matches`（最多 10 场）和 `facts_max_cost`。
事实证据保存在 `web-research-<运行号>-<尝试号>` 附件。只填 T70 的单场费用选项时运行 `web-research`。
两种手动试跑沿用相同的附件名称和压缩包内的 `cloud-data/` 路径前缀。
启用日常 T70 时，它继续在正式预测确认发布后运行，证据保存在 `web-research-t70-<运行号>-<尝试号>` 附件。记分板和日报随后生成。

累计质量快照存于 `scoreboard/web_facts/<运行号>.json`，保留估算金额和接口给出的实际费用字段，缺实际费用时写明。
赶上率按最后发布的赛前预测批次截点核对，六联赛队次对照读取 T112 已发布的接口冻结件，另报相邻成功记录人数的稳定性。
日报只读取早于本批截点且晚于每日启用时刻的合格冻结文件。

### T70 联网研究线

`web-research` 是独立的第五条实验线，使用当前已核验的竞彩在售目录。只读取已发布、身份与当期目录一致、仍未开赛的球队预测。每日启用时仅取本班已确认发布的预测。研究原文及其结构化结果各走一个 DeepSeek 请求。提示词由 `data/prompts/web_research_v1.md` 提供，运行记录保存版本和原字节 SHA-256。

`DEEPSEEK_API_KEY` 只注入运行研究的 Actions 步骤。手动 `operation=web-research` 只在 `main` 单独执行，上限一场，`options` 的 `web_research_max_cost` 需要填本次获批的估算限额。对应命令由工作流运行 `python -m zucai.web_research --archive cloud-data --run-id RUN-ATTEMPT --max-matches 1 --max-cost LIMIT`。

默认每日停用。所有者根据首场实际费用决定是否设置仓库变量 `FOOTBALL_WEB_RESEARCH_ENABLED=true`、`FOOTBALL_WEB_RESEARCH_MAX_COST` 和 `FOOTBALL_WEB_RESEARCH_MAX_MATCHES`。启用时估算费用上限必填，场数默认 5。超时和返回异常由独立作业记录，正式预测先发布，记分与日报随后可照常运行。

研究的独立清单 `web_research/runs/<研究批次>/manifest.json` 记录请求用量及归档哈希。对应原预测目录下的 `forecasts/<北京日>/<预测批次>/web_research/<研究批次>/` 另存 `web_research.json`、逐场原报告及响应证据。冻结检查原预测哈希、发布回执和真实开球时刻，旧预测清单和报表保持原字节。模型、复式和账本沿用原输入。提供方引用和信息发布时间来自原始响应与报告，核对仅以库内资料、报价和出处证据为准。

新日报可单列「联网研究线（实验）」。`scoreboard/web_research.json` 与 `scoreboard/web-research.md` 单列成绩及比赛编号配对的分母。覆盖率的分母是发起过研究且已核实常规时间赛果的比赛，分子是有明确判断的比赛。首项命中与概率评分分别计算。同一批有完整比较条件的比赛上报告球队模型、赔率基准和研究概率的 Log Loss、三项求和 Brier。全联赛合在一起评价，分联赛数字作描述。无可靠倾向不计命中和失误。正式记分板继续使用原文件。

### T100 跨联赛球队评分

`elo-global-v1` 跨联赛评分是正式批次稳定后运行的预测实验，与两条技术统计实验和 T72 球队与市场融合一起计分。
它读取归档已有球队 ID、比赛时刻和常规时间赛果。按原来源、身份与可知时点规则选择赛果。比赛开球前记录预期，赛果达到
可知时刻后按预期误差更新评分。模型版本绑定已登记协议和回溯选定的参数，训练与目标分别标 `backfill_replay`、
`strict_capture_time`。同批正式 Dixon–Coles 已生成的场次进入实验，缺评分留空并附原因。原身份行按固定归档保留。
回溯的身份缺口、分组比较和证据地址见 [T100 报告](../reports/t100-cross-league-rating/README.md)。

## T112 赛前缺阵冻结和日报

预测实验阶段复用当班只读技术库、整页回执和同一数据提交的 `state/audit/injuries_ingest_audit.csv`。
严格读取按联赛和接口赛季选截点前的最新赛前捕获整页。三条身份路径为 `index`、`index+read_time`、
`read_time`。读取时仅用截点前的接口球队编号与库内 ID 的一对一对应、主客身份和三小时开球容差。
候选有歧义、出现第三队、已记录身份冲突或页损坏时，保留相应原因。历史回填不作为赛前名单。

同一次读取供纸面串关诊断和 `forecasts/<开球北京日>/<run>/absences.json` 复用。读取结果保存在该次的
`production-state/parlay-injuries.json`，实验后续失败或超时也能冻结相同名单。行表恢复失败时冻结
`rows_restore_failed` 状态，由日报显示。附件单独写入预测归档清单和发布回执，不覆盖已冻结文件。

### 缺阵记录格式 v1

接口文件顶层为 `schema_version`、`batch_id`、`run_id`、`as_of_utc`、`generated_utc`、`matches`。
每场包括 `match_id`、`status`、`identity_path`、`model_used`（当前固定为 false）、`home`、`away`、
`page`（含 `collected_utc`、`raw_sha256`、`raw_location`，无证据时为空）。
T109 联网文件按比赛分别冻结，目录编号 `jc-<数字>` 对应文件内的 `jc:<数字>`。顶层含版本、比赛、运行号、开球和采集时刻、场次状态、两侧、首发列表、截断标记、
提示词版本及哈希、原始响应哈希，预算耗尽可附 `budget_reason`。

- 每侧字段为 `status`、`reason_code`、`missing_n`、`questionable_n`、`records`。接口状态为「已列出」
  「页内有本场但未列出该队」「页内没有本场」「未取得」。非「已列出」的人数为空。联网状态为「已列出」
  「来源未提及」「未取得：<状态码>」。
- 逐人字段为 `match_id`、`side`、`player_name`、`player_id`、`status`、`reason`、`source`、`evidence`、
  `source_date`、`collected_utc`、`run_id`。状态是「确定缺阵」「存疑」「复出可用」，来源为 `apif` 或 `web`。
  接口出处为原件哈希和位置，联网出处为网址列表。球员编号和来源日期可为空。
- 联网逐人记录另有 `quote`、`provenance`（`annotation`、`snippet_name`、`none`）、
  `freshness`（`ok`、`unverified`）。有出处且时效合格的记录计入人数。联网 `lineups` 单列主客、类别、
  来源原句、出处、来源日期、出处方式和时效。输出使用字段白名单，拒收含非白名单字段的文件。

日报依照已发布的预测批次读取附件，并在渲染回执的 `inputs.absences` 保存所用文件路径和 SHA-256。
联网记录须在配置的每日启用时刻之后、该批截点之前。同一场同一侧优先显示接口名单。每队最多展示八名确定缺阵球员，
另外标记总数和存疑人数，显示北京时间及距截点的时长。没有可读冻结件时省略整节和该回执键。

### T146 随竞彩预测冻结联网记录出处

新运行在冻结正式预测时把每日联网开关的启用时刻记录到预测清单的 `web_facts_enabled_at_utc`。
`null` 代表关闭，旧运行没有该字段。实验阶段完成 `absences.json` 后，为每个竞彩批次在同目录独立写入
`forecasts/<开球北京日>/<run>/web_facts.json`。附件失败记日志，已有附件原字节保留，旧运行继续按原格式校验。

`web_facts.json` 的文件头含 `schema_version`、`batch_id`、`run_id`、`as_of_utc`、`generated_utc`、
`enabled_at_utc`、`matches`。逐场只保存 `path`、`sha256`、来源 `run_id`、`collected_utc` 和整场 `status`，
或者保存 `reason`，说明开关关闭、没有记录或截点前没有可用版本。选取函数与日报共用，按同一开球时刻取启用后、
截点前最新且通过校验的记录。`absences.json` 仍保存接口缺阵名单，联网附件只保存出处，供历史核对。

预测清单登记 `web_facts_path` 和该文件的 SHA256，发布后写 `web_facts_published_utc` 与
`web_facts_publication_evidence`。`verify_forecasts(..., require_web_facts_receipts=True)` 可在已发布归档上核对
新附件的回执，暂存归档沿用现有的推送后确认流程。

## T38 伤停特征与独立离线比较

`features/injuries.py` 是只读构建器，目标截点 min(as_of,kickoff)。strict 继承 T34a 的真实捕获时间规则：
backfilled 行的 effective_available_utc=captured_utc，严格小于截点才可用；保留 basis 与原 available=NULL。
captured 行要求 capture/available 均在截点前，不能用后来补抓的名单预测过去。选择最新合格页的完整快照；
本场名单缺失、最新页为空、身份不明或同次捕获内容冲突均返回 null 与原因，不沿用一份已被后续观察否定的旧名单。
人数按供应商 player ID 去重，不按名字相似合并。missing_n/questionable_n 为本场该队已知名单中两种原类型人数；
missing_last_starters_n 为缺阵 ID 与该队上一场首发 ID 的交集。上一场须真实已结束且开球+3h<截点，
不往更早比赛补首发；无完整阵容则该项 null。每项保留 n、captured、basis、effective time、原件、版本、缺失原因。
同场多来源先按规范 ID / 精确开球或已核验 counterpart 合组；上一场的结束边界与阵容回放时间使用组内最晚开球+3h，
目标截点及伤停名单回放假设使用组内最早开球，避免来源间时差令资料过早进入或错误排除。

训练单独用 backfill_replay：明确假设历史伤停名单在该场开球前已知（不证明当时版本），历史技术统计仍为 T33 开球+3h假设；
标签须 kickoff < available < 拟合截点。协议 v2 目标分 strict_capture_time 与 backfill_replay 两张独立表；
后者假设最近归档伤停名单开球前已知、统计在开球+3h已知，属于历史回放，不能充作前瞻证据。
两表独立选窗、拟合、指标/配对区间、阵容子集分析，不混算、不互相填空，口径进入路径、证据及参数文件。
T34b 在协议冻结时尚未合入，因此使用 dc-sot-v1；主候选只加 missing_n 主客差，客队取反，系数折内拟合。
missing_last_starters_n 原值作为双方阵容完整子集的附加分析列；缺失不填0，不阻断主候选。消融去掉人数差，与主候选共用完整训练掩码。
不改 T33 模块、生产注册或每日并行模型，原模型不作为候选的填空来源。

协议先提交于 docs/experiments/T38-*，时间切分、六列与六组配对、自助和分组见协议。无共同候选样本时报告证据不足，
不能把合成测试指标当精度结论，也不把回放训练当新增前瞻验证。选窗按共同候选场次，市场对照仅在全部拟合与选窗之后附加。
`python -m zucai.predict.experiments.injury_command` 只读库，输出禁止覆盖，输入前后 SHA256 一致才归档；
全量逐场证据/参数/指标/协议 ZIP 使用 stats_release.upload_verified/upload_checksums 上传本批按 T166 选定的
`experiments-YYYYMM` 或其序号库，不写数据分支；main reports 仅 README/SHA256SUMS≤200 KB。
上传失败不得声称已发布，保持本地证据供审查者接续。

## T68 未结算补充页与留底

赛果页的未结算行不参与已核实身份见证；读取器保留未核实状态或问题说明，不解引用空赛果。
开启检查的近 30 天官方分母按所查赛事识别未结算行，明确报告该日不完整，其他赛事的未结算行不误阻断。
`jc-supplement` 整日分页完整且全部结算后才发布；旧日未结算时重新取回。
开启检查核对本赛季比赛时，固定十二个月清单之外的已入库竞彩比赛由 `later_official`（之后归档的官方赛果页面行）提供官方原件；这些行不进入提案清单与球队分母。
替换前，旧页面及同名 sidecar 原样保存到 `state/catalogue/supplement/superseded/<run_id>/jc/<年月>/`。
该路径列入 feeds 状态白名单，随导出、恢复保存；当前证据读取与补充扫描不使用留底。
同一留底路径已有不同内容时拒绝覆盖，要求新运行编号；重取失败时保留原页。
无数据库结构变化。

## T68 近 30 天证据重放的两个时间

`identity_gate_evidence_gen` 的 equivalent 模式按所选原件的 sidecar 抓取时间导入，
dates 模式逐份读取各日期原件自己的 sidecar 抓取时间；均作为 `seen` 传给导入器。
`imported_utc` 继续使用本次证据执行截点。前者记录原始观察，后者记录本次实际重放，不能互相替代。
检查端、数据库结构及证据核对规则不变；全部重放只在临时副本执行。

## T147 进球定价后台附件

正式预测和发布回执确认后，既有实验线沿用原时间预算。脚本随后确认远端正式基线，另开工作树运行进球定价。
从正式预测记录的采集提交核对 `feed_manifest.json` 及其中登记的技术行清单。复用当班已还原的技术库、审计和伤停回执。
冻结库原件及哈希保持原样。后台计算的约 15 分钟上限包括校验和读数。
恢复失败、技术统计为空、截点前没有可用技术统计或超时时，后台保存原因和空的预测列表。从同一份合格副本和截点调用 T142 的训练、权重和比分分布逻辑，
采用 `data/model/goal_pricing.json` 的五个固定参数。同一截点只拟合一次球队实力，应得进球回归按月复用。

`forecasts/<开球北京日>/<run>/goal_pricing.json` 覆盖正式 `forecast.json` 中的预测与排除项。每场记录比赛身份、开球、截点、生成状态、训练场数、从联赛均值估计的球队、预期进球和比分矩阵。胜平负、总进球、31 档比分、半全场从这张矩阵推导。缺少可用的历史半场比分时保留半全场缺项及原因。
附件头登记实验状态、禁止投注、批次、运行号、代码和参数版本、冻结库 SHA-256、技术行清单 SHA-256、各技术表行数和训练里有可用技术统计的场数。
作业摘要和附件列出取回技术行、读数、拟合、出预测各段耗时以及正式训练加出预测耗时。断网复算使用同一份技术行清单和本地分片恢复副本，运行模型前核对恢复记录。

附件和哈希单独登记，必须有对应发布回执。写入使用可核验的远端基线，已发布的附件不能被重算覆盖。没有附件的旧批次依旧可读。日报、记分板和纸面串关沿用已有输入。数据库表结构保持不变。

## T157 同级别近况和战意轮换离线回放

国内联赛只取同一联赛、本赛季及紧邻上一赛季、赛前已经知道比分的比赛，分别取最近 6、10、15、20 场。
窗口不足时保留实取场数。杯赛和欧战用两队各自最近有记录的国内联赛窗口，成年国家队用已登记的成年国家队赛事历史。
无可用窗口的一队保留长期攻防参考，并附缺窗口标记。

每个窗口的攻防比用总进球或总失球除以同联赛、同赛季、与各场主客场方向一致的期望总数。令该比值为 `R`、实取场数为 `n`、收缩常数为 `k`，
收缩后为 `(n × R + k) / (n + k)`。对手修正版本先用每场当时可知的对手同大小窗口收缩比，分别折算进球和失球，再按相同公式处理。
候选 A 的窗口系数由泊松回归学习并限制为非负。联盟内两队都满 20 场时，长期攻防响应系数至多等于全部窗口进失球比系数之和。
场次不足时的额外系数按缺口占 20 场的比例线性增加。非联赛单独拟合长期参考系数。候选 B 的原 t148-v1 对数进球率在修正里系数固定为 1。
两者沿用 t148-v1 的赛事进球水平、主场优势、伤停调整、比分分布与半场比例，新增输入只来自比分、赛程和积分。

下一场只看本场后 8 天以内。以轮次或固定循环轮数确认常规联赛赛程。需未来结果决定的附加赛和淘汰赛不进入该输入。
杯赛和欧战在截点与待用赛程之间，双方都没有该赛事更早的已列比赛时才可采用。积分形势只用截点前的赛果、对应赛季的队数、轮数和名额。
距离榜首、欧战区和降级区的分差除以剩余场数的最高可得积分，再限幅和乘赛季进度。没有规则或不能确认时记录缺项。
「还在」或「已出局」要求有确定的后续赛程或有足够的赛段证据，否则标为未知。模型用独立缺失标记区分实际零值。

`replay --candidate t157` 沿用 T142 的按周截点，2025-08 至 2026-06 选参，2026-07 起留出。
各候选在选参窗完整评估 24 种配置，配置及主候选的 SHA256 在读取留出比赛前写出。
逐场以同一批比赛比较 90 分钟胜平负、比分、总进球、半全场。伤停只使用三套数都能在同一周截点见到的记录。
赛前赔率和闭眼基线供留出对照。过关线依任务单固定，按 UTC 周整块重抽样 2,000 次。预测样本、报告及回放清单写入新目录，标记为实验。

## T148 进球定价缺阵人数

`t148-v1` 在 `t142-v1` 已拟合的球队实力上，估计自己和对手各缺几人对进球率的影响。
两列人数和原有四项比赛因素一起估计。再将两项缺阵效应加到候选的原基准预测上。
每侧只数接口标为 `Missing Fixture` 的不同球员编号，最多 10 人。有名单才计数。缺名单、场次页不完整或身份冲突时留空，
该侧无调整。人数按训练均值中心化。自己缺阵的系数不得为正，对手缺阵的系数不得为负。
如果估出的方向相反，该项系数固定为零，再拟合其他系数。两侧均缺数据或恰好位于训练均值时，原基准的预测原样保留。

训练优先使用比赛开球前最新的一份已核验整页，按真实捕获时刻确定可知时间。
没有赛前名单时，选同赛事同供应商赛季最新的一页历史补录，按开球后下一个 UTC 周一 12:00 作为假定可知时刻。
接口比赛编号和双方必须能与归档中核验的身份对应。缺阵两列的 L2 强度固定为 1。
严格回放对目标场只读开球前已捕获的最后一页，所有留出比赛均按这一口径出预测。
判定只用至少一侧有真实赛前名单的同场比较。严格样本少于 12 个 UTC 周时标明区间不可靠。
正式批次读取同一批冻结的 `absences.json` 时，以批次预测截点为准。
开球前采到的名单可能晚于实际的预测截点，因此严格回放仍可能略偏乐观。

每日后台在同一份已经核验的技术恢复库上共用一次球队拟合。附件 v3 顶层保留 T142 结果，在 `absence_variant` 附加 T148。
目标场名单只读已发布的同批 `absences.json`，核对回执、哈希、比赛范围与采集截点。网页或目标场的事后补录不用于这一步。
每侧记录实际与封顶人数、采集时刻、来源及预期进球变化。训练伤停为零或伤停拟合失败时，T148 写明未生成，
T142 仍保留本班结果。正式预测及原伤停、实验、网页附件照常读取和核验。

离线回放显式加 `--reference` 时，另算允许事后补录名单的参考表，标为「参考，偏乐观」。
参考表不参与判定或截点抽查。置信区间按比赛开球所在的 UTC 周整块重抽样。
赔率和市场字段不参与读数或评估。

T112 的接口附件按项目赛事和供应商赛季查覆盖目录，并以实测不提供的记录为准。欧冠（2）和欧联（3）
使用现有的 `absences.json` 与日报格式。欧协联（848）继续标明没有接口来源。旧 11 个联赛用原赛季和证据口径，
纸面诊断、旧技术实验和 T38 仍沿用各自原有范围。

## T149 正式模型指针

`data/model/formal_model.json` 登记 `formal`、`version`、改动日期和所有者批准依据。正式运行启动时读取一次。文件缺失或不合法时沿用 Dixon–Coles，作业摘要写明原因。离线副本可用 `cloud_predict run --formal-model dixon-coles` 或 `--formal-model goal-pricing:t142-v1` 临时指定，正式工作流只读取配置文件。

运行清单与每份 `forecast.json` 的 `formal_model`、`formal_model_version` 记录实际出正式预测的模型。旧模型各行保留各自的模型校验码，批次级版本留空。批次缺少这两个字段时按旧模型读取。后来修改配置只影响新运行。

指向 `dixon-coles` 时，正式预测和发布回执先完成，随后生成既有实验和 T147 进球定价附件。指向 `goal-pricing` 时，正式阶段从冻结库的临时副本恢复技术行，使用所选版本冻结预测和 `goal_pricing.json`。整班计算失败按 T188 顺序接班并记录原因。单场未生成保留原原因。
正式指向 `t148-v1` 时，从恢复库读取截至同一预测截点的接口名单，将这份 `absences.json` 与正式预测一同冻结。正式预测逐场取 `absence_variant` 的结果，附件顶层保留 `t142-v1` 的对照。
正式步骤上限 110 分钟，技术统计还原单列 20 分钟，进球定价计算共 45 分钟，预留 30 分钟供 Dixon–Coles 回退。
进球定价正式时，旧模型后台计算最多约 25 分钟，再留时间保存发布回执。总作业上限仍为 130 分钟。
回退重新使用同一已校验冻结库与训练截点。作业摘要区分新模型尝试、旧模型回退的用时，日报顶部记录当班回退原因。

进球定价正式发布确认后，后台使用同一截点和同一冻结库运行 Dixon–Coles，生成 `dixon_coles.json`，其中包含预测行、模型清单或未生成原因。预测清单登记附件及发布回执。融合线与跨联赛评分线通过统一函数按批次取旧球队模型行，旧模型正式时从 `forecast.json` 取，进球定价正式时从已确认的附件取。后台缺记录时注明对应实验未生成的原因。
`zucai.frozen_models.load_frozen_batch` 读取历史批次当时的正式模型，`load_old_batch` 提供该批次的旧模型输入或缺失原因。
独立评分检查旧模型附件自己的回执、哈希和发生时间。

换上或换回均走所有者批准的独立指针变更。已冻结批次的归档不回填，数据库表结构保持不变。

### T203 每日预测的三次开球检查

每日正式模型、接班的上一任和顶班的 Dixon–Coles 都按单场检查。预测截点时已经开赛的场次沿用原原因。
一批算完准备写出时，只把此刻已经开球、原本有预测的场次改为「计算结束时已开赛」
（`kickoff_passed_during_prediction`）。生成覆盖清单以后、发布前再查一次。临时归档、索引和清单校验通过，
提交前再查一次。这两处新发现的场次写「报告冻结时已开赛」（`kickoff_passed_before_freeze`）。
开球时间等于检查时间也算开赛。其他场次沿用原计算结果。整批都开赛时仍发布排除记录。

`forecast.json` 的 `generated_utc` 是这一批最后一次写出时间。发布前或发布时发生改写才增加批次字段
`kickoff_checks_utc`，按顺序记录第一次写批和每次因开球改写的时刻，末项等于 `generated_utc`。
读取时核对每场开球时间。计算结束时排除的场次须晚于预测截点且不晚于第一次写批，冻结时排除的须晚于
第一次写批且不晚于相应改写。每次改写至少新增一场排除。保留的预测必须在开球前写出，并通过发布前和
提交前的实时检查。数据分支推送后的实际发布时间仍由原发布回执核对。

排除行保留身份和训练依据，去掉概率、比分、半全场、市场参考和伤停影响。进球定价两套逐场结果同步排除，
`goal_pricing.json` 字段和版本不变。伤停名单保留，`model_used` 改为假。复算和上一任后台沿用冻结排除。
重写时同步更新报告、覆盖清单和逐日、逐联赛计数。已有有效的更早预测仍可覆盖该场，覆盖清单用
`current_exclusion_reason` 记录本次排除原因。提交前新发现开球时，先由归档事务回滚本班，改好临时文件并重新核验，
再从同一冻结输入发布。每轮至少少一场有预测的比赛，因此不会无限重试。输入变化、文件不一致等故障仍按原规则处理。

`python -m zucai.cloud_predict run` 的离线选项 `--offline-clock TRAIN AS_OF WRITE CHECK COMMIT`
依次指定训练截点、预测截点、写批、发布前和提交前的带时区 ISO 时间。五项允许相等，不能倒退。
子进程用指定的写批时间冻结附件。耗时仍按实际运行计量。不传选项时读系统时钟，GitHub Actions 禁用此选项。

## T164 完整版模型

### T182 完整版的数据口径

完整版选择与预测沿用同一份赛前目标伤停规则。每次捕获须不晚于预测截点且早于开球。冻结名单和历史恢复名单
都按比赛及实际捕获时刻传入。缺少有效名单用单独的已知标记表达，人数占位零由标签和有效零分开。
训练伤停沿用 T148 的可知时间。事后补录名单从比赛开球后下一个周一 12:00 UTC 起可知，
可知时间早于训练截点才使用。赛前名单优先，按实际采集时间判断。计算历史球员实力、出场份额和首发仍以该场开球为界。
训练的球员缺阵特征缓存按该折能否看到补录名单、是否只用赛前名单分开。使用事后补录名单学到的伤停分量可能偏乐观，报告另列训练只用赛前名单
的同窗对照，并按训练折区分按球员计算时读到的赛前、事后补录名单队次。
复盘的按周截点保持不变，周截点后至开球前新增的名单不会进入该周目标预测。

球员次数按实际上场时间折算为每 90 分钟，`rating`、`substitute`、`captain` 保留原量纲。
`passes.accuracy` 依据 T178 已归档的同场批量和单项对照作为传准次数。缺实力分的人员先使用截点前同位置均值，
再使用球队均值。无本队上场份额时份额取零，另记人数。逐场证据记录填补人数、未上场人数及来源。

`data/model/neutral_venues.json` 仅供完整版读取，默认规则为空。`editions` 每条含 `league`、`edition`、
北京时间 `start_beijing` 与 `end_beijing`、规范球队名 `hosts`。同届东道主参赛时保留主场项，其余场次标为中立。
`fixtures` 每条含 `date_beijing`、`home`、`away`，可用 `league` 限赛事。已核验的单场规则优先于届次规则。
规则含重复条目、重叠届次日期或非法日期时报告配置错误。正式条目的来源核验及所有者批准另行完成。
赛事名和球队名要和库里一字不差，对不上的规则不起作用也不报错；体检第 9 项会报对不上的。

完整版修正层沿用所选半衰期、换帅与换季折扣。教练证据不足为未知，单列指示并不降权。
杯赛归类同时接受登记赛事的全名与库存简称，未知分类及缺轮次单列。选参按原窗口，只为完整版加 1095 和 1460 天候选。
最终报告记录数据提交及前提证据，在选参窗逐项对比覆盖和用／不用的四种得分。旧版路径保留既有默认参数和特征口径。

回放和每日计算共用 `t164_context.prepare_fold`。同级别近况沿 T157 的 6、10、15、20 场窗口，
按当时本赛事、同主客场均值标准化。已完赛但技术数据当时尚不可用的场次仍计入赛果窗口。
技术数据场数与有应得进球估计的场数分开保留。应得进球按 UTC 月初的历史资料拟合。
完整版折算每个队次时按行独立求和并取指数，其他行的增减不改变这一行的浮点结果。

版本参数文件 `data/model/goal_pricing_<版本名>.json` 的 `metric_profile` 指定球队和球员的指标清单。
缺少该字段的旧文件按 `legacy` 计算。T164-4 的选参和对比使用 `full-v1`，
并将它写入最终版本的参数文件。未知清单名报配置错误。

| 层面 | `legacy` | `full-v1` 增加 |
| --- | --- | --- |
| 球队 | 预期进球、射正、禁区内射门、射门、禁区外射门、被封堵射门、角球、控球率、传球成功率、点球进球、本队少一人时长、对手少一人时长、犯规、越位、扑救、阻止进球 | 黄牌、红牌张数、传球总数、任意球、被判任意球（仅 FD 档） |
| 球员 | 评分、射门、射正、关键传球、过人成功、被犯规、越位、抢断、拦截、封堵、对抗成功、犯规、扑救（门将）、挽救的进球（门将） | 传球总数、传球成功数、对抗总数、过人尝试、被过、黄牌、红牌、造点、送点、罚丢点球、扑出点球（门将）、是否替补上场、是否队长、进球、助攻、丢球、罚进点球 |

球队射偏可由总射门、射正和被封堵射门推得，球队成功传球数与传球总数和成功率重复。
球衣号码属于登记资料。正式 t148-v1 和 t142-v1 继续使用各自现有的输入和参数。

`full-v1` 在读取时判断接口把零次写成空的情况。球员使用同一场双方在截点前可见且出场超过 0、不超过 120 分钟的记录。
27 项次数指标逐项判断。有明写 0 时，其余空值保留缺失。有数、无明写 0 且有空值时，空值读为 0。整场全空的一项仅在后一种
项目数多于前一种时读为 0。读成 0 后，该球员对应的出场分钟计入这一项的每 90 分钟值。
评分、门将挽救的进球沿用原口径，扑救和扑出点球仍只计门将。
`full-v1` 分队判断替补和队长标记。若一队出场 1–120 分钟的球员中超过 11 人标为「不是替补」，
则按截点前可见的 11 人首发名单重定首发和替补。没有完整名单时，全队替补标记均记为缺失，所有人的 `starter` 均为否。
若上场球员中无人标为队长，全队队长标记均记为缺失。其余情况各项沿用原值。`legacy`（含 `t164-pre`）读法不变。

球队只将 API-Football 的红牌、黄牌和越位中 `missing_reason` 为 `"null"` 的值读为 0，
前提是同一场、同一队、同一次采集原件的其他项至少有一个数。整次采集全空、`not_provided` 或其他缺失保持原样。
数据库保留供应商的原值，采集、入库和表结构沿用既有规则。`legacy` 沿用原来的空值读法，包括没有清单字段的 `t164-pre`。

回放报告按球员 27 项和球队 3 项列出「原本有数／空改成 0／仍是没数据」的条数。分量表按球队的 `xg`、`api`、`fd` 档和
球员进攻、防守拟合列出「有数的比例」，分母是本次拟合使用的记录，换算出的 0 计为有数。整列缺失标「没数据」，
有数且分量绝对值小于 0.001 时标「数据说没用」。 [字段口径与对账](DATA_SOURCES.md#t179-api-football-技术统计空值的口径)

历史技术和球员行共用 t148-v1 的 `effective_technical_time` 保守口径。补采或赛后超过七天取得的行，
按赛后下一个周一 12:00 UTC 计。赛后七天内采集的行取实际采集与可核发布时间中较晚的时间。
拟合和窗口只读可知时间严格早于截点的行。保存实际采集时间和原件出处以供核对。

球员评分与统计先按出场分钟折成每 90 分钟，再按时间衰减并往同位置均值收缩。
进攻、防守的各项权重来自月初回归。伤停损失用球员实力乘他在本队的平时出场份额。
当场的官方首发须实际在开球前采到且早于预测截点。往期的首发按上述历史资料口径进入常用首发，伤停和停赛仍按实际采集时间判断。
每场冻结四个窗口、下一场与积分形势、欧战杯赛状态、伤停名单和首发证据，未参与本版计算的量也保留。

新版本配置文件登记算法、已选配置、长期实力参数、数据提交和选参哈希。回放先锁选参再评估，
每日运行直接读取版本文件。正式发布确认后，指针配置的上一任生成独立的 `goal_pricing_previous.json`，
每周成绩单用同场数据比较。新版本整批失败尝试上一任，两者均失败才由 Dixon–Coles 顶班。
配置上一任时，新版本和上一任分别有 35 和 10 分钟。上一任后台失败记录原因，已发布的正式批次继续可用。

### T150-2 伤停读法与同场比较

T150-2 存档的伤停读法为 `weighted`。新一轮选参改用下节的 `expected`。版本文件的 `selected_configuration` 保存
`personnel_mode` 和 `use_absence_counts=false`。回放与每天都由 `t164_model.Trial` 解释配置，
移除本队和对手缺阵人数的回归列及系数，保留名单是否可知、无出场记录人数和分量是否可算的标记。
没有开关的存档继续按原有配置复算。球员分只用当月月初以前可知的样本，缺少出场记录的人按零计。

选参窗口结束后先锁定选择和哈希，再检查最后月初和冻结批次 `50069885477-1` 的拜仁比赛。
若联赛两项力度均为零，或该场两队预期进球都未变，停止发布，由所有者决定。检查不会改选候选。
逐月力度、严格样本、待核球队和逐人例子写入最终报告。例子仅从校验过的批次取比赛编号、截点和赛前名单。
严格样本要求至少一侧有不晚于预测截点且早于开球的名单。四个玩法各取同场带伤停减关掉伤停的每场
Log Loss 差，负数代表带上后损失更低。区间按 UTC 周整块重抽 2,000 次，种子 3301。

每周成绩单从第一批已发布的正式 `t164-v*` 赛前预测起算。沿用每场开球前最后一批正式预测，
只比较同批已冻结、已发布且符合上述严格条件的两份结果。各玩法满 4 个 UTC 周才显示 95% 区间，
不足 12 周注明区间不可靠。只报告，不派生预测或自动动作。

### T150-4 猜首发

所有者指定新一轮 `full-v1` 选参的 `OWNER_PERSONNEL_MODE` 为 `expected`，同时关闭
`use_absence_counts`。每日与回放共用 `prepare_fold`、`PersonnelAdapter` 和
`t164_expected_lineup.ExpectedLineups`。从现有球员档案取记录，不读阵型列，不向外请求数据。
存档中的旧配置按原读法复算，当前正式指针及参数不变。

- 在预测截点（训练场次在开球前）向前取最近 10 场完整首发，至少 3 场知道全部 11 人的线。
  首发位置缺失时用同场可见的出场位置。候选为首发过或替补踢过正分钟的人。
  每人按首发最常站的线分组，同票取最近，未首发过用当月初的 `player_positions`。
  位置仍未知者和本场确定缺阵者剔除，存疑者保留。预测只认不晚于截点且早于开球的采集名单。
  训练场次另可用在拟合截点前已可知的补采名单。历史场次的出场、首发、名单和同场关联按可知时间查版本。
- 每月 UTC 1 日零点以前开球且已知的球队场次按联赛、欧战、杯赛、国家队和其他四组分别拟合。
  预测截点早于开球月初时，可见范围仍止于预测截点。样本从 2023-01-01 UTC 起，有完整实际首发、
  看得清的历史不少于 3 场。实际首发只作标签。每个候选人一行，19 项输入见 `FEATURES`，含联赛参照场、
  近十场按 0.7 的场序幂加权的首发率、刚回归、近三场分钟、休息天数、上次首发距今多久、位置及同线人数。
  逻辑回归为总对数损失加斜率平方和的一半，不罚截距，牛顿步最大绝对值小于 1e-8 时结束。
  可见性改变时重建相应样本，同组按开球、比赛编号、主客侧排序，逐月从零开始解。正例不足 2,000 行不借用其他组。
- 取把握最高的 1 名门将、10 名外场，同分取编号小的。缺门将、外场不足 10 人、看得清的场不足、
  学把握的样本不够，分别记原因。阵型只数后中前，不约束人选。假设无人缺阵时重新算同线人数和概率，
  两份名单的差仅用于解释。已有早于截点和开球的完整官方首发就用官方的。临时变阵及近十场没出场的新人无法预知。
- 球员分固定在截点所在月初。用 `lineup_strength` 算首发合计，缺分照原办法补，与同一批历史首发
  按 `typical` 原有时间衰减求得的平均实力相减。进攻差以本队视角入模，防守差取对手的相反数，
  `expected_own_attack` 和 `expected_other_defense` 的系数均非负，按历史拟合。
  每侧只带名单和首发可用标记，无名单、猜不出或无法算实力差时该侧两项及标记都置零。
  没有名单仍猜并留底，已知无人缺阵照常计算。`use_absences=False` 把两侧都关闭，保留同一批输入。

每日附件的 `expected_lineup_models.fields` 依次为截距和 19 个输入名。`months` 以开球月初 ISO 时间为键，
各有 `cutoff_utc` 和 `groups`（`league`、`uefa`、`cup`、`national_other`），每组含
`coefficients`（20 个数，样本不足为空）、`rows`、`positive` 和 `last_kickoff_utc`。
回放每折在 `coefficients.jsonl` 同样保存一次。每场的 `t164_inputs.personnel.home/away` 中保存
`lineup_attack_delta`、`lineup_defense_delta`、`lineup_official`、官方证据和名单证据。
其中 `expected_lineup` 留下以下各项。

| 字段 | 说明 |
| --- | --- |
| `source`、`reason`、`roster_known` | predicted 猜的、official 官方、unavailable 无法猜，失败原因，名单是否已知 |
| `month`、`group`、`candidates` | 猜的把握模型和候选人的 player_id、name、line、probability |
| `starters`、`formation`、`strength_delta` | 本场 11 人编号、后中前人数、相对平时的原始攻防差，有依据才填 |
| `without_missing`、`would_start`、`replacements`、`names` | 无缺阵时的 11 人、两份名单各自独有的人及编号对应姓名 |
| `previous`、`returning` | 上一场首发、上一场缺阵本场未列缺阵者，供赛后比较 |

日报只转述冻结结果。最终报告在预测完成后读实际首发，按留出和全新窗口核对猜中人数、回归球员命中率、
阵型、十档校准及 Brier 分。严格样本的带上减不带、月初力度和拜仁例子沿用上节截点和配对规则。

#### T150-5 猜首发的复用范围

每日和回放共用同一套规则。以下内容只在本进程内存里，随本次运行结束释放。不会写入数据分支、
附件或下一班。冻结件中原有的月度系数和逐场证据照常输出。

- 数据按本次读取的历史库对象和球员档案的 `cache_token` 隔离。即使路径相同，重新读库也换标识。
  `prepare_fold` 的组件缓存还区分技术量排除项和指标版本。首发训练另按名单口径（是否只认赛前采集）
  和球员半衰期分开。球员常用位置按半衰期和 UTC 月初快照复用。
- 猜首发用的月初球员分单独保留最近使用的四份，以月初拟合对象（含正则参数）、历史快照对象、
  评分时刻、半衰期、收缩分钟和首发窗口为键。截点回退清空，超出四份时淘汰最久未用的。
  这些分数只用月初可见的比赛，独立于本场名单。按球员用 `np.add.at` 逐次累加，按位置用
  `np.add.accumulate` 从上一块的末值接着加，保持每次浮点相加的顺序。看主力仍走原累加路径。
- 每套把握模型按开球月初和预测截点二者中较早的时刻、比赛组别取用。只用严格早于该时刻的记录。
  同一份数据向后走时，按可见时间增补或替换样本，整组没有新事件就沿用上次解。有变动的组仍对
  排好序的全部样本从零求解。换档案、换名单口径或预测截点回退会隔离滚动表；请求尚未算过的更早月份
  时清空样本重建。若所需月份已算过，则无需为整库重排事件。
- 每个截点内，近十场按比赛编号和当时可见的版本读取。训练场次站在开球前猜过一次后，暂存候选编号和
  19 列输入，最多 4,096 个队次，达到上限就清空再存。后来实际首发可见时，须比赛编号、球队、开球时刻、
  赛事、排除的缺阵球员集合和月初位置快照均一致才能取回，用过即删。否则按原时刻重算。
  这一项不存实际首发或把握；没有名单的球队也照常算候选人和 11 人。
- 近十场用十个二进制位表示入选的场次。所有 1,024 种组合都按原先从近到远的顺序对 0.7 的幂求和，
  不用总和减去跳过的场次。该常量表只取决于固定权重，与数据库和截点无关。

### T184 完整版训练样本与证据

以下规则只适用于 `full-v1`。训练先按截点取得已核实的赛果，再按 UTC 开球时刻及有序主客队编号分组。
比分相同的多条记录按 `stats_link.SOURCE_PRIORITY` 留一条，沿用同场成员提供的技术、事件、人员和名单证据。
技术修订、月初球员快照仍分别检查赛果和各自的可知时间。同主客同开球但比分矛盾，以及六小时内主客相反的两场，
均排除。目标比赛仍按原编号逐场保留。换帅标记与折扣都在同一支球队相邻记录间比较。编号改变时，
姓名去重音、去点、转小写后，首词首字母和末词均相同则视为同一人。缺姓名时仍按编号比。

伤停先用已有同场成员，缺少成员索引时才按赛事、UTC 开球时刻和有序球队编号精确找唯一的来源比赛。
T189 为完整版回放的目标比赛补上第三条路。仅在前两条都找不到时，与每日冻结共用 `InjuryPages` 的选页、
认球队、认比赛和整页校验。只用折截点以前采到的球队对应，开球时间最多相差三小时，按截点取最新的赛前每日页。
认不出或有歧义时不推测名单。训练和旧版均不启用这条路。逐场 `identity_receipt.read_time` 和报告单列临时认出的场次。
训练优先赛前名单，其次补采页，再看联赛同赛季最新且校验通过的每日页。每日页在开球后采得且整场名单可核实，
按事后补录计作 `daily_backfilled`，与普通补采共用周一时间规则及只用赛前名单的对照。目标比赛只读赛前实采。
留出报告分别统计精确补认、对照采集晚于折截点、下一场已知和未知的场次或队次。最新同场对照只用于挂名单。
赛程使用最新开球时间，可能包含后来改期的信息，未使用赛后结果。

训练按冻结输入对象隔离缓存，重新读取球员资料会重建。月初拟合共用精简比赛行和按可见版本准备的球员数据，
只保留当前拟合的整队状态。按人计算的训练输入单独保留最近使用的 25 万条，和近况缓存分开回收。不同班次之间不写持久缓存。

## T151 日报与记分读取每班正式预测

正式预测的入口是 `zucai.frozen_models.load_frozen_batch`。按批次冻结的模型名称、版本和该场的开球前发布回执读数。只有旧批次时沿用旧版日报、记分板和账本。进球定价正式批次的覆盖清单、竞彩、14 场、任九及爆冷均使用该批正式行。日报显示胜平负、冻结比分前五、冻结矩阵的八档总进球、半全场及强度。赔率、市场状态与市场参考榜供单独比较。缺预测的场次保留冻结原因。实验线照常在后台记录，日报将其连续缺预测提醒放在异常栏。

日报从截点内已发布的正式批次识别切换，按北京时间在切换当日及后六天显示提示。整班顶班记入旧模型的成绩并说明原因。分段记分的 `summary.probability.by_formal_model` 与 `summary.market_scores.by_formal_model` 按各场最后一份有效正式预测汇总。旧批次原有 JSONL 仍按各行的模型和冻结批次读取。`dixon_coles.json` 在进球定价正式时只供后台。新模型与顶班均暂停 A–F 新单，旧单仍按原账和赛果结算。

`absences.json` 延用结构版本 1。进球定价正式批次的逐场 `model_used` 表示本场正式计算是否使用了这份接口名单：带伤停的 t148-v1 确有预测、至少一侧在截点前已列出且与正式计算一致时为真，已列出且确认人数为零也算。日报照录冻结预测中两侧预期进球的变化，注明缺名单或未计入的原因。后到名单、联网待核名单及不带伤停的版本均无权宣称已计入。历史冻结名单保留原值。
