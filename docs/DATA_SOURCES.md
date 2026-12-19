# 数据源说明

## T186 同编号球队的合并提案

`python -m zucai.identity_splits` 只读恢复库中的球队、比赛、赛果和技术记录，
按 `data/team_aliases/api_football.json`、`data/identity_categories.json` 及
`data/identity_reviews/t68-team-categories.json` 核实已有绑定、赛事类别和适用范围。
请使用已恢复技术分片的库，另指定一个新的输出目录。

- `owners.md` 分提案、以前批准、本次需人工核、不提案和排除五段。按接口编号和赛事逐行展示，
  段合计与全表合计按比赛编号去重，并列按行之和。对手同在清单内时不能把两行算成两场。
- 指定 `--archive` 后，`premerge.json` 覆盖本轮所有提案赛事。T119 线索只用于核查原件。
  先查来源国别、足联和类别，读批准排除清单 `data/api_football/identity_exclusions.json`。
  国别不符不提案。缺地理证据的行和同赛事两个编号指向同队的行只列人工核对。
  国别人工核对证据项使用 kind=manual_geography、reviewer、originals（非空原件列表）、conclusion。
  由 Claude 查原件，所有者另批。名称标记只接受按来源赛事登记的批准例外。
- `proposals.json` 按接口编号与目标赛事拆分，保留正式和临时球队行号、绑定与类别出处、逐场编号、
  主客及时间。`technical` 数有全场统计的比赛，`any_detail` 另计包含半场统计、事件或阵容的覆盖。
- `approvals.proposed.json` 沿用 T68 的赛事与编号结构。条目保持 `proposed`，批准人、批准时刻与批准 PR 留空。
  Claude 核对且所有者批准后，单独提交数据 PR，将经批准的条目连同真实批准信息写入正式对照表。
  该文件不会自动导入。原批准的赛事和日期不改，另一赛事须独立提案、独立批准。
  排除和例外先审批，随后重出清单。本批和已批准项全部演练，核不了的提案整行撤出，保留原因和卡住的场次。
  实改和清单不一致或仍有应并未并的编号时，命令非零退出并保留差异，不输出批准文件。

普通合并记录在 `state/audit/apif_identity_merges.csv`，范围合并记录在
`state/audit/apif_scoped_identity_merges.csv`。涉及技术分片的普通合并在后者另留
`ordinary_identity_merged` 凭据，供 T154 试恢复和冻结读取共同核对。
赛程重核沿用归档原件与 `stats_link_audit.csv`，不重新请求赛程，也不改变伤停原始观察时间。

## T109 DeepSeek 赛前事实

T109 用同一 Chat Completions 接口的搜索工具。研究请求只挂 `deepseek_web_search`，补救请求只整理原文。
两步都用文本格式。开发和离线验收只读取已存档响应，运行器不直接请求体育网站或任意来源网址。

- 五份已存档的 T70 搜索响应证实：引用标注 `message.annotations[].url_citation` 使用 Unicode 字符偏移，部分跨过换行，
  按 `end_index - 1` 绑定到目标行。搜索来源有网址、标题、摘要和可能缺失的 `published_at`，五份样本的非空日期均对应北京时间午夜。
  无充分日期证据的事实不计人数。[样本及其原件哈希](../data/fixtures/t109_web_facts/README.md)
- 归档的 HTTP 400 说明联网工具不支持同请求的 `response_format`。HTTP 422 用例按已知响应形态构造。
  T109 的新行格式和真实单场费用由审查者试跑后核验。接口缺实际扣费字段时只报估算和「接口未提供」。

## T70 DeepSeek 联网研究（2026-11-28 单场实测通过）

赛前球队模型的 `predict --data-first` 用 Chat Completions 获取候选网址及元数据，再以同一批费用上限的
Fetch 接口获取原网页 Markdown。原页必须同时核对已核准的目标联赛、实际对阵、日期或开球时间和该字段的原文。
本地事实缓存保留正文、原页哈希、发布时间与采集时间。REST Fetch 按成功取回的页面估算每次 $0.00075，纳入本批限额。
下文 Chat Completions 自带工具按 token 计费。赛前模型新入口的真实自动调用仍待独立验收，离线验证使用接口样本。
[Chat Completions 网页工具](https://api-docs.deepseek.com/guides/web_tools.md#chat-completions-api) · [Fetch 协议](https://api-docs.deepseek.com/api/fetch.md) · [Fetch 计费](https://api-docs.deepseek.com/guides/search.md#billing)

- 接口：POST https://api.deepseek.com/chat/completions（OpenAI 兼容；适配器 src/zucai/web_research_provider.py）。
- 模型：deepseek-flash。普通联网搜索需 thinking disabled（本项目固定使用）。
- 工具：deepseek_web_search、deepseek_read_url。Chat Completions 下声明为
  {"type": "deepseek_web_search"} / {"type": "deepseek_read_url"}（type 即工具名，
  不可用 builtin_function/function 嵌套，tool_choice 不可点名这两个工具）；
  结构步不传工具。
- safety_check 实际要求：必须是对象 {"level": "high"}（布尔值会被 422 拒绝）；
  只能与联网工具一起出现在研究请求中；不能与 response_format（json_object）
  同请求（400：only text is supported together with deepseek_web_search,
  deepseek_read_url, safety_check or title）。本项目不注入 title。
- 响应：工具调用在 message.server_tool_calls（steps[].calls[]）；引用在
  message.annotations（url_citation）；服务端工具次数在 usage.server_tool_use
  .{tool_search,tool_fetch,tool_image_search}；安全审查 token 计入 completion
  （completion_tokens_details.safety_tokens）。
- 计费：服务端工具不单独计费，只按 token；本地估算按 deepseek-flash 美元
  峰值价（输入 $0.3/M、输出 $1.2/M，非峰值减半）。接口 usage 不返回实际账单
  （billed_cost/billed_currency 为 null），manifest 的 estimated_spend/budget_charged
  均为本地估算，真实费用以 DeepSeek 平台账单为准。实测单场：研究步 16,478 +
  结构步 4,110 = 20,588 tokens，估算 $0.0092292（约 ¥0.066）。
- 实测（run 46144898949，周六005 西甲 贝蒂斯 vs 巴列卡诺）：1 次
  deepseek_web_search（服务端 6 次 tool_search）、身份核对 matched（贝蒂斯→126、
  巴列卡诺→178）、报告 15 条引用、无逐场比分引用、18 条告警全部为事实缺
  published_utc（unknown_publication，不阻断）、record status=ok。

## T191 胜负游戏开奖记录

T191-1 第一轮由采集电脑于 2026-12-17 06:11 UTC 开始执行，[第 486 班，运行 49989292360](https://github.com/qw5563680/FOOTBALL/actions/runs/49989292360)。
附件 `sfc-draws-49989292360-1` 留存 90 天。以下是这次运行的结果，共读 28 页，另读各主机的 robots.txt。

| 候选 | robots.txt | 页数 | 第一轮结果 |
| --- | --- | ---: | --- |
| [竞彩网传统足彩](https://www.sporttery.cn/ctzc/ctzq/index.html) | 200，禁止 `/*.pdf$`、`/*.js$`、`/*.json$`、`/*.php$`、`/*.mp4$` | 3 | 三页都需执行脚本。只看到数据主机 `webapi.sporttery.cn`，没有具体路径。 |
| [竞彩网手机版](https://m.sporttery.cn/mctzc/wqkj/) | 404，按无规则处理 | 1 | 需执行脚本。 |
| [中国体彩网](https://www.lottery.gov.cn/) | 200，禁止项与竞彩网传统足彩相同 | 8 | 往期页需执行脚本，本站脚本禁止读取。读到任选 9 场游戏介绍，未读 14 场规则页。 |
| [500 开奖页](https://kaijiang.500.com/sfc.shtml) | 200，禁止 `/js/`、`/static/`、`/images/`、`/inc/`、`/*?`、`/dlt_*.shtml`、`/shtml/dlt/*_2.shtml` | 8 | 入口页有 26184 期完整记录。26178、26162、26180、01001 四个单期页均为 HTTP 200，但在导航处截断。另读了站点首页、体彩总览和 3D 页。 |
| [500 历史表](https://zx.500star.com/zc/lskj.shtml) | 200，共 64 条规则 | 8 | 历史表只看到最新一期的赛果串，栏目首页有 26184 期完整记录，另有赔率页、新闻页。未读到往期记录。 |

T206 第二轮仍只探测。**官方数据地址需验证**。`webapi.sporttery.cn` 自己的 robots.txt、每天的名单路径判定和开奖接口均待正式探测核实。不能套用 `www.sporttery.cn` 的规则。

- 官方主机最多 8 次。先后两次哨兵读取每天的 `/gateway/uniform/football/getMatchCalculatorV1.qry`，只记状态及必要元数据，不存名单原件。中间最多 6 次，限 `getHistoryPageListV1.qry` 首页和有明确总页数的末页，以及 `getFootBallDrawInfoByDrawNumV1.qry` 的 26178、26162、26180、23001 期。没有哨兵就不探，遇拦截立即停止候选请求。
- `kaijiang.500.com` 只作核对，最多 7 次。读入口及其列出的 26178、26162、26180、23001、01001 单期页，最后对照读一次 26178，只用第 486 班的 User-Agent。没读全的页保留已收部分，不作字段判断。
- 合计最多 15 次，两个主机各先读一次 robots.txt，另计。404、410 视为无规则，无法核实则跳过该主机。禁止路径不读，遵守 UTC 访问时段和更长的间隔。同主机间隔至少 3 秒，每次至多 3 MiB，不重试，不跟随跳转，不执行脚本。
- 只在当天最后一班（北京时间 17:40）的 `sporttery` 步骤结束后、距次日 10:40 至少 6 小时且无其他运行或排队时触发，约 18:30 至次日 04:40。触发者盯到结束，失败或哨兵异常立即通知所有者。名单路径禁止或 robots 读不到，当天通知所有者。次日首班还需核实竞彩名单条数及 `trade.500.com` 的 `/jczq/`、`/sfc/`，再作验收。

原件与逐页判定仅留在 Actions 附件中 90 天。销售额、注数、奖金、奖池不进模型，来源须经所有者批准后才能接入。

## T79 胜负彩官方公告

14 场胜负游戏使用国家体育总局体育彩票管理中心签发的周公告和调整公告。采集读取[竞彩网足彩公告](https://www.sporttery.cn/ctzc/zcgg/index.html)、[温州市体彩中心足彩专区](https://www.wztc.cn/zczq/index.shtml)和[甘肃省体彩中心足球彩票通知](https://www.gstc.org.cn/newsList/110300)。每个可用目录读取最近两份周安排以及此后列出的调整。公告的签发日、站点刊发时间和抓取时间分别保存。比对采用明确标注“胜负游戏（14场和任选9场）”的表，分别读取顺序、主队、客队与北京时间售期。

竞彩网、温州市体彩中心和甘肃省体彩中心的正式 robots.txt 检查结论均**未核实**。
2026-11-23 的开发环境检查不作为依据。由审查者经 Actions 获取正式运行中程序自己的检查证据后回填。
当前逐站的 robots.txt 原件、HTTP 状态和路径判定**未单独留档**。采集程序每次运行按站点读取规则，
遇到 403、服务错误、规则无法读取或路径被禁止时跳过相应请求，404/410 按未提供规则处理。
请求使用公开入口，间隔至少 1 秒。适用的 crawl-delay 更长时延长间隔，超出预算则跳过。每站每次最多读取 12 篇正文，
每页最多 3 MiB。成功取得的目录和公告原字节及 HTTP 元数据按 RawStore 约定保存。

[11 月 17 日公告的甘肃版](https://www.gstc.org.cn/newsDetail/110300/80791)正文列出 26166 至 26171 六期胜负游戏，赛程附件为图片，不能单凭它核实球队或售期。[温州版](https://www.wztc.cn/system/2026/11/18/105874264.shtml)提供同一签发日的完整 HTML 表。两站是同一公告的发布渠道。完整的正式调整公告通常重新列出场次和时间，例如[第 26049 期调整通知](https://www.sporttery.cn/ctzc/zcgg/20260320/10052806.html)。发现修订但缺少可读表时留待核，不通过 OCR 或猜测从第三方补齐。500 网继续提供主要第三方快照，T89 增加澳客备用名单。测试仅回放离线原件裁片及明确标注的模拟差异。

选期逐期比较本轮公告、上轮导出的公告摘要和库内已归档公告，限定在截点可知的签发、刊发与抓取记录。若本轮只读到早于已知调整的旧转载，沿用已归档调整的售期、来源、原件哈希和原抓取时刻，本轮核对标为待核。若本轮确知更新版本但附件不可读，该版本仍待核。原来的第三方停售时间和历史冻结报告各自保留当时证据。

目录列出调整公告但详情读取失败时，采集摘要和受影响期次同时记录此前可核实的售期及待核公告。待核记录保存详情网址、目录网址和哈希、首次观察时间、读取失败时间和原因。标题没有明确期号时，相关期次保持待核，直至读到正文确认适用范围。下次采集在同站既有 12 篇正文上限内重试已归档的网址。目录只剩旧周公告时，日报继续标示上次官方停售。恢复可读后按新正文核对，仍保留当期名单来源自己的停售时间。

## T119 同源球队编号的核对依据

国内赛事的国家和洲际赛事的足联取自 `data/league_map.json`；`data/football_confederations.json` 逐足联记录
成员协会及其官方入口。成员资格供跨赛事编号沿用核验，具体赛季和比赛身份仍依赖正式批准与赛程证据。
排除决定保存在 `data/api_football/identity_exclusions.json`，按赛事、接口队号及可选比赛号记载原因、证据和批准回执。

离线体检读取存档的 API-Football `fixtures` JSON 与同名 `.meta.json`。赛程、赛事/赛季、轮次、场地、90 分钟比分、
加时和点球字段仅用于列出待核线索。读取失败、失配和记录缺口随报告留痕，复用原件完成检查，无供应商请求。
[成员协会清单及出处](../data/football_confederations.json) · [T119 任务单](tasks/T119-same-provider-id-guard.md)

## T68 关联数口径更正与新赛事存量重放（2026-11-15）

固定 `8b900f4cf0f9a1ca1afbafc9298e97b7cc7519f2`，截止 `2026-11-14T16:30:00Z`
（北京时间 11 月 15 日 00:30），仅原归档得日职 **3/52**、瑞超 **0/77**。
上一轮 **31/52**、**19/77** 还使用归档外的 66 份 FD CSV/sidecar 辅助文件；
它们分别额外验证 28、19 场既有关系，没有新建生产关联。辅助文件不能省略。
日职分母=当前赛季已存竞彩36+原待核额外16；瑞超=24+53，不能把赛季全部赛事或球队数混为这个分母。
逐场差额、原文件名/哈希/行号与命令见 `reports/t68-scoped-history-and-identity-approval/README.md`。

同一归档中的沙职2026原件306行、世界杯2026原件104行已在独立核心表副本复现286/73行身份拒收。
获批范围身份合并后的重放消除此项拒收，保留未获批或有冲突的场次，不据此宣布每日采集可开。
未修改原件、采集时刻、正式数据、模型或预测；没有体育网络请求或正式密钥使用。

## T68 竞彩目录时刻前置核验（2026-11-14）

沿用第1节已记录的官方 `getMatchHeadV1.qry` 路径、robots/访问结论和1秒间隔，不增加新体育接口。
开发仅重放 `data/fixtures/t68/heads/`；一年以前比赛的真实可读性仍须审查者在 `football-local`
手动 Actions 先试最早5场，成功后再扩量。本轮不把合成离线测试写成线上实测，不使用正式 API key。

固定 `e370db1d5cabe1cb33ddbfff3029c6d802bb8992` 的原目录406页重验通过：365天、4966独立ID。
旧汇总 `partial` 来自旧解析器拒绝20个合法空日；工具保留旧状态并从完整原页重算，不直接信任摘要。
新路线1083场与泛称179场共1262场。固定归档的146场同ID竞彩库内记录已逐项验证来源、双方唯一身份、
赛事与北京日期，可限于复用已有时刻，实际计划为146场免请求、1116场待取；其中3场取消比赛不作绑定的完赛证据。
这是库内来源链核验，不声称补到了缺失的头部原件，也不把结果核对时间改称原件捕获时间。
该清单只决定补时刻范围，不批准球队或赛事关联。每份新原件保存实际捕获时间、HTTP状态、URL及SHA256，
校验竞彩编号、双方编号、北京日期；上次失败不能当作已完成，冲突不能用新返回自动覆盖。
[Task1复审](https://github.com/qw5563680/FOOTBALL/pull/140#pullrequestreview-5904484794)后增加全量连续3次非成功停止，
剩余未请求可续跑；先导仍首个失败即停。库内证据只固定首份快照，后续不随库增长重复复制，缺项用官方head。

## T68 身份证据离线回放（2026-11-14）

绑定提案只复用四批 T61 已保存 fixtures 原件及完整竞彩目录；FD 辅助原件另列原路径、HTTP、
哈希、真实捕获时间、既有时区和别名配置。任何缺页、损坏、矛盾或无法定位的竞争行都不能被略去后宣称唯一。
只有双方准确开球时间、同向身份、90分钟赛果与完整窗口同时成立才继续检查类别和批准范围。
赛后核验是今天获得的历史资料，不能声称旧赛前预测已经使用过。

代码验证使用 `data/fixtures/` 内的离线原件，并通过真实归档读取和提案入口测试。
固定归档回放另存验收记录，源文件保持只读；提案输入中的目录页、逐场原件、sidecar、当前表和旧快照均须通过清单核验。
官方球队数字编号与项目球队编号分别保存；已有项目身份只由全部已存竞彩场次的精确编号证据确认，赛事不限。
这不把泛称赛事纳入绑定范围。开启检查同时验证同批 `/leagues` 的赛季日期、APIF 暂缓与疑似审计，
每日日期原件在内存副本重新执行实际导入器；不会依据填报的计数或“拒收”标签判定完成。

类别按赛事注册表提供依据，初始登记全部为 `proposed`；经审查及所有者批准后才可作为默认类别。
个别预备队、青年队或冲突身份单列，全部官方别名中的标记只能否决，缺少 Women/U21 等字样不能证明成年男足身份。
待审类别、待创建身份及其依赖链的审批缺口与严格证据分开计数；已有历史候选不提供授权。
同一固定输入的输出可重复，实际执行时刻另记，绝不把归档观测时标或今天的历史资料核验写成旧预测当时已经可知。
无新增体育请求，不扩大 T63 的独立留行、身份可知时标或模型来源范围。

## T68 回填旧记录的请求上限核对（2026-11-14）

固定 `e370db1` 的 `state/catalogue/43572899357-1/backfill.json` 原 SHA256 为
`819afdd453cf7f423e9ab6dccba54c73487b79a2648b26500ff2d459c3c6d648`。
计划696个范围，49个已完成跳过；余647个中，前200个有原件且实际请求数等于本批上限200，
后447个无原件，与旧报告的失败范围集合一致。结合旧代码的预算检查及 T65 审查记录，
这447个应解释为“达到本次请求上限，未请求待续”。另外39个已有原件的 partial 范围仍保留问题，
不能把所有 ValueError 或全部486个旧错误一并改成待续。
PR #139 后续增补所述 run 43604840359 的旧回填 partial/523 误入日报，改由独立 `*_backfill` 键保存；
每日状态只读取每日来源。历史原件及旧日志不回写，缺少可辨 operation 的旧值不推测来源。
本次核对没有重新请求这些范围，也没有回写旧日志；完整逐范围解释随 T68 验收包保存。

## T63 新增训练来源的权限与历史边界（2026-11-14）

新来源训练清单增加15联赛 APIF、9联赛 FDORG；具体集合见 README 的 T63 节。
其中七个原可用联赛的主版本继续只用原 `fd,jc`，新来源另行冻结为实验候选；八个原实验联赛直接使用新来源。
本地仅使用已保存归档和 `data/fixtures/`，真实体育 HTTP 请求0、正式 key 使用0；没有真实回填。
固定输入为 `data/football-feeds@e5848e5d7de83a0cd024fa3e03e08cf6db6c7ee4`，原归档只读。
该档 APIF 相关原件仅含 `/leagues` 目录，缺 `/fixtures` 赛果响应原件；
恢复并重新核验规范化记录不能称为原 HTTP 重放，也不能证明历史时效。完整响应重放仍待审查者补原件。

| 范围 | 已实现 | 仍缺的真实证据 / 操作 |
| --- | --- | --- |
| APIF 英超39、西甲140、意甲135、德甲78、法甲61、荷甲88、葡超94 | 复用已核验身份映射，route改 import，保留 identity bridge | 每季实际赛果权限；当前 `result_seasons_available=[]`、daily/backfill关闭；每日权限另需 `result_daily_verified` |
| APIF 日职98、瑞超113、挪超103、芬超244、美职253 | 保留既有赛果 route，接入显式训练清单 | 已知可读年份仍须按 T61 真实目录/权限交集执行完整回填；当前零星行不是完整赛季 |
| APIF 英冠/法乙/巴甲 | 训练策略已允许，候选目录 ID 40/62/71 不自动写成核准路线 | 目录 ID/名称/国家/年份与总表映射审查、账号实际权限，之后才配置及回填 |
| FDORG 英超/英冠/西甲/意甲/德甲/法甲/荷甲/葡超/巴甲 | 现有 route 进入训练清单，历史权限走原 T61 核验 | 逐季成功下载记录与缺历史清单；不能从目录赛季数量倒推可读年份 |

目录可见、身份索引可读、某一历史季可读和当前 daily 可读是不同证据。
对新开放的七路线，date 响应也逐行校验 `league.season`，历史授权不能放行未来赛季。
真实 probe 与回填均由 reviewer 执行；先在独立归档副本重放，验证15联赛及欧战不会触发跨源重叠拒绝。

新增结果按实际导入时刻计可知时间；旧比分/时间保持原样。历史 assumed 行不改标 captured，
最多使用已有真实观察作保守界。数字球队绑定及跨源关系另外保存真实核验时间；旧归档没有证明就排除历史新增源，
不得以今日的成功核验追溯开放旧截点。比分修订也不能沿用旧版本时间。
每日 `state/audit/apif_results_crosscheck.csv` 列出比分/时间差异、未核实身份及独立的关联风险。
T68 将纯临时身份按联赛汇总；比分一致、缺赛果或未配对而无独立风险的行仍只保留计数。
有断指针、主客/身份冲突或跨日重叠时继续逐场列出，不能被“比分一致”或“临时身份”遮住。
既有导入允许竞彩行只保留 FD/APIF/FDORG 来源编号而不另建来源比赛；这种外部引用单独说明，
不能仅因 `matches` 中没有该编号称为断链，也不能据此免除训练隔离或声称同场关系已核实。
`comparison_rows` 是全部比较记录数，`raw_actionable_rows` 是汇总前待核数，`rows` 是 CSV 实际数据行数。
柏林联合—波鸿 2024-12-14 判罚/场上比分单列；所有者决定前旧来源口径不变。

补采后美职 `apif:1490585`、`apif:1490596` 与各自 FD 候选仍有一侧身份缺口。
不凭原名补映射或声称同场；新来源训练在对应旧 FD 已可知时暂时排除这两条 APIF，
保留 FD 赛果并在训练说明/待核审计列出双方编号及原因。此排除不作用于七个旧规版本，
不改变原时间，也不把没有完整身份的关系伪造成已核验。

所有新来源定义均标“实验”，不沿用七个原 `fd,jc` 定义的资格；七个原定义保留“可用（旧规，考核中）”。
原七联赛旧版本继续使用 fd,jc；欧战保留原来源范围、优先级与可知时间规则，
付费赛果先到的窗口可以更早纳入，竞彩到达后替换代表而不重复计数。静态归档相同不代表到达顺序无影响。
T66 的单边占位 APIF→FD 关系只支持完整图核验后的旧优先代表，不伪造 T63 双边规范身份证明或核验时间。
新来源的证明门禁不会追溯改变旧定义或旧冻结记录。
真实配对 LL / 上一场覆盖实验按获审的 [事前协议](experiments/T63-source-latency-protocol.md) 执行，
历史结果仅供参考，不按旧 gate 恢复新定义资格。实验及合并后连续三次每日成功的验收状态见
[T63 验收说明](../reports/t63-apif-results-for-existing-15-leagues/README.md)，完整批准登记和前瞻计数由 T67 处理。

## T66 FD 故障复现与时效修复（2026-11-14）

固定 `data/football-feeds@e5848e5` 恢复后52条FD统计关联原样通过；仅将 `jc:2042418`
的空 counterpart 设为 `fd:N1:20261101:zwolle:den-haag` 即复现导出拒绝。
另外51条jc→fdorg均为已吸收引用，所指fdorg行在当前库中不存在；对应FD原件按正式球队匹配走竞彩优先分支，
不会执行独立FD/fdorg补链。独立补链的反向、重复、共享声明等规则保留。

复用T48已保存的9份2026-11-04 CSV，全部52条关联均可在原件找到。
其中N1原件SHA256为 `5f5cdffe5f8c413ae73bd1988b259d453a05ba6884e2a2b6060a17fa71867ed1`，
第97行是2026-11-01兹沃勒1:0海牙；真实捕获时间为北京时间2026-11-04 22:07:19.980721
（UTC14:07:19.980721），裁剪fixture保留原始行及时间，SHA按裁剪字节另记。
初版验收只使用上述11-04旧原件，当时shell访问GitHub API被代理403拒绝。
审查修订时通过GitHub连接的附件下载能力成功取得运行43543648051的完整artifact，
SHA256为 `ab410c4abdacfffc914d8833419a31c1d2ebbb22c4836ba79cbf61ae84da37e5`。
其中15份非空HTTP200 CSV用于同批离线回放，15份空重定向响应排除；没有重新请求体育数据。
新增真实裁剪样本为FIN第2719行（AC Oulu 2:0 KuPS）和SWE第3601行（Sirius 2:0 Halmstad），
捕获时间、URL和原行保留，原件与裁剪哈希见 `data/fixtures/t66/fd-apif-real-provenance.json`。
晚到FD可为上述唯一同场APIF行补显式关联；未知一方仍保留原供应商球队ID，不从该关系推断通用队名映射。
重复来源的训练代表沿用既有优先级，原APIF赛果及其记录时间均保留；该处理不证明预测效果改善。

开发环境只读归档并离线测试，没有体育HTTP或正式密钥使用；沿用本文件现有FD路径/robots结论。
采集锚定周一开始的UTC自然周，本周首次实际运行采一次；全部联赛文件完成即记录成功，单行拒收不阻止回执。
整联赛失败才在后续班次重试；周六补采成功不会推迟下周一采集。
早晚班均可复用刚下载的FD CSV保存统计，不追加请求、不改变原件捕获时间和可知时间规则。
正式补采、成功发布、FD最新开球推进到11-09之后以及19个模型训练，由审查者在合并后线上验收。

2026-11-14核对 [GitHub官方Release文档](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases#storage-and-bandwidth-quotas)：
每个Release最多1000个附件，单文件小于2GiB。FD正常采集成功后同周跳过且不复用旧raw，避免每班追加FD包；
整联赛失败后的重试仍可能新增附件。该修复不宣称已经治理APIF统计、伤停回执等其他附件的总增长。

T166 在每批开始前按 `stats-raw-YYYYMM` / `experiments-YYYYMM`、`-2` 至 `-99` 的顺序分页数全附件，
选择首个至少剩余 300 个名额的库。此前各库均不足时创建下一个。整批使用同一个库，行和清单记录实际 tag。
日报班的 API-Football 和 FD 两次技术发布各自选库和提交。失败只回滚本批，保留已提交的数据和已扣额度。
读取仍按每个资产原有 tag；已有附件不搬移。终止重试后上传仍被 4xx 拒绝时，技术批次记 `RELEASE_REJECTED`，本批数据不提交。
技术库最近一次已知成功名额快照保存在 `feed_manifest.json` 的 `collection.stats.release_usage`（tag、used）；
失败批次保留此前快照。运行摘要和日报显示库名与已用数 `/ 1000`，无记录写「缺失」；
规则和状态位置见 [ARCHITECTURE.md 的 T166 节](ARCHITECTURE.md#t166-release-附件库自动换库)。

## T65 真实响应复核（2026-11-14）

只读固定归档 `data/football-feeds@e5848e5d7de83a0cd024fa3e03e08cf6db6c7ee4`，
没有新请求体育接口，没有使用正式密钥；沿用下文 T61 的 robots/接口限制，不扩展请求路径。
APIF 原件 `state/catalogue/43539439430-1/apif-raw.json` 为 3,090,059 字节，SHA256
`173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a`，含 1,251 赛事、8,816 赛季条目。
id 271 的 2026 年记录起止为 2286-11-20 / 1970-01-01，确认为日期警告而非整个目录失败的理由。
继续全量解析另发现 5 组同赛事同年份、内容不同的条目：397/2018、276/2018、379/2020、402/2019、542/2021。
按所有者合并 PR #136 后的隔离规则完整离线重放成功：保留全部1,251赛事，
8,816原始赛季行规范化为8,811个年份（8,806正常、5冲突），共6条警告（五组冲突与id271坏日期）。
冲突年份的全部原值、原件路径、SHA及JSON指针进入警告，回填规划排除冲突年份；
缺字段、错误类型、重复赛事ID和非JSON仍整份拒收。真实裁剪样本还保留同赛事的正常相邻年份。
独立离线目录已生成可被正式校验器读取的 `apif` 指针；正式 `latest.json` 未变，合并后仍须审查者重新probe。

竞彩原件运行 `43539673769-1` 覆盖北京时间 2025-11-01 至 2026-10-31：406 页、365 天，
其中 20 天是真实空页；4,966 场涉及 54 个赛事，所有页附带相同的 113 条官方字典。
原捕获时段为 UTC 2026-11-14 01:18:16.425088 至 01:25:02.847971；离线重算另记实际执行时间。
规范化字典与重算不能宣称是重新联网获得。真实裁剪样本及完整原件哈希在 `data/fixtures/t65/`。

总表计数来自 500 彩票网的竞彩销售编号日与胜负彩期次，官方计数使用赛果 `matchDate`；
两边统计时点和分母不同，数目不等不是自动判定映射错误的理由。名称对照需逐行审查，
日职/百年构想、升降级附加赛、世预赛分区、官方「国际赛」「杯赛」等保持语义疑问。
API 目录里找到名称/年份不等于账号有读取权限，也不证明该联赛包含附加赛。
麒麟挑战杯与 Kirin Cup 不能仅凭相似名称核准；熊猫杯在本份目录查找未发现，
不扩大为该服务永远没有数据的结论。新增候选不进入每日或历史下载计划。

PR #135 于 UTC 2026-11-14 02:21:53 的正式审查明确核准了 62 个新增 provider 身份，
逐 ID 清单按审查原文保留；原文的「60」与实际列表计数不一致，以列出的 62 个唯一 ID 为准。
按修订任务，这62条路由只加入历史范围（`backfill=true`、`daily=false`）；普通每日范围仍为11条，
历史范围为73条。日期导入与候选生成使用同一每日范围，新增赛事不会污染旧赛事输出。
账号赛季权限仍未核验，没有触发下载。以当前注册表离线规划出的696个范围只证明规划行为，不能冒充实际可读或已下载。
英冠40、法乙62、巴甲71、U21预选850、Kirin Cup916仍保持禁用候选。
67个新路由使用唯一中文项目名，避免两个 FA Cup 或多个 Super Cup 被导入同一个联赛名。
没有改变原46个provider对象、旧21行核准记录或技术统计白名单。

## T61 总目录（2026-11-14实现前核查）

北京时间 2026-11-14 08:02（UTC 00:02），匿名读取API根目录的 robots：
`https://v3.football.api-sports.io/robots.txt` HTTP403，
`https://api.football-data.org/robots.txt` HTTP404。
前者无法取得规则，后者没有该文件；均不解释为任意网页抓取许可，没有为robots附加密钥。
公开网站的robots在当前网络/浏览连接中不可读，不能据此声称已经核验其网页抓取权限。
原件及HTTP/SHA记录在T61独立验收数据分支 `public-policies/manifest.json`，无凭据。

实际通过联网浏览读取 [API-Football条款](https://www.api-football.com/terms) 与
[football-data.org注册页所载条款](https://www.football-data.org/client/register)。
前者要求遵守账号和速率限制、不转售原始数据；字段覆盖说明不保证每场/每季实际可得。
后者要求保护单应用凭据、合理使用与来源署名；原有署名保留。
本单只实现已订阅API的文档端点，不绕过访问限制、不抓网页体育数据、不新购服务。
开发测试没有使用正式key，也未调用真实 `/leagues`、`/competitions`、fixtures或竞彩赛果；真实结果由审查者Actions生成。

目录probe每次各请求一次 APIF `/leagues` 与 FDORG `/v4/competitions`，不追加status请求；
沿用API节流及配额。原件安全检查在归档前进行，响应若回显任一凭据则不保存。
APIF seasons中的技术coverage对象不等于赛程/赛果布尔字段；缺失保留null。
FDORG `numberOfAvailableSeasons` 仅是数量，当前season之外的年份不倒推。
API列出的年份均先标 `access=unverified`；历史导入成功/拒绝记录才能证明该次实际权限。
FD只列已核实DIV；D2保留未核准。FD静态清单默认没有完整历史年份，不编造季列表，
须在 `catalogue_seasons` 配置PR中附明确年份证据。旧FD历史回填保持原行为。

竞彩目录复用既有官方逐日赛果分页和请求间隔/robots结论，只取leagueId、名称、场数，不导入比分，
不调用额外头信息接口；跨12完整月逐日枚举是现有接口的必要粒度。页面fetch计数不冒充底层HTTP重试次数。
90行来源别名精确对照，日职等重名保留歧义，不自动取舍。A/B/C未核准映射不得回填或每日导入；
各接口无目录/无年份/未实测分别列明，不写成“接口无”。固定归档的真实覆盖表见T61验收说明。

所有接口和页面结构都可能变化。标「需验证」的条目在实现时先抓一次真实响应确认，并把裁剪后的样本放进 `data/fixtures/`。

## 1. 中国竞彩网 sporttery.cn（竞彩官方）

- 在售赛程与各玩法赔率（2026-11-01 已核实，中国竞彩网当前计算器的接口）：
  `GET https://webapi.sporttery.cn/gateway/uniform/football/getMatchCalculatorV1.qry?poolCode=had,hhad,crs,ttg,hafu&channel=c`
  返回 JSON，`value.matchInfoList[]` 按日期分组，每场含 `matchId`、`matchNumStr`（周六001）、
  `leagueAbbName`、`homeTeamAbbName`、`awayTeamAbbName`、`matchDate`、`matchTime`，
  以及 `had`、`hhad`（含 `goalLine`）、`crs`、`ttg`、`hafu` 各玩法赔率对象。
  `--date` 按组内 `businessDate`（竞彩编号日）筛选。开球使用北京时间
  `matchDate + matchTime`，跨午夜时两日期可以不同。按 `poolList` 的具体玩法、固定奖、
  在售及单关/过关字段核对，采集时已经开赛的比赛不记作赛前。
  `ttg.s7` 是 7 球及以上。比分的 `s1sh/s1sd/s1sa` 是胜其他/平其他/负其他，
  入库选项分别为 `5+`、`draw_other`、`away_other`。字段尾部的 f 是变化标记，不是报价。
  原始快照每次保留；相同市场十分钟内原价重采不重复入库，变价时整组同时记录，
  以便还原同一时刻的完整赔率。报价时间使用实际采集时间，源站更新时间随原件保存。
  T114 识别第 330 班和第 175 班的官方空名单应答。HTTP 200、`success: true`、`errorCode: "0"`
  且 `value` 是空对象或仅含 `vtoolsConfig` 时，记成功检查、0 场和 `official_empty_roster=true`。
  `vtoolsConfig` 也存在于正常在售应答中，识别空名单仅检查上述结构。
  [277 字节原件样本](../data/fixtures/t114/official-empty-roster.json)的 SHA256 为
  `38629eaeff25257d4dce790918929cace16704b6d957c118b977e0bd40ba1a9d`。
- 已完赛结果（2026-11-01 核实，旧路径返回 HTTP 403）：
  `GET https://webapi.sporttery.cn/gateway/uniform/football/getUniformMatchResultV1.qry?matchBeginDate=YYYY-MM-DD&matchEndDate=YYYY-MM-DD&leagueId=&pageSize=30&pageNo=1&isFix=0&matchPage=1&pcOrWap=1`。
  按北京时间开球日期逐日调用，用返回的 pageNo、pages、total 核对全部数据。
  完赛只取已开奖记录的 sectionsNo999（常规时间）和 sectionsNo1（半场）。
  Refund、取消、延期、无效做状态更新；待开奖不产生比分。表级 lastUpdateTime 不能当作某场比分的发布时间。
  结果列表通常没有开球时分。按同场 sportteryMatchId 请求
  `https://webapi.sporttery.cn/gateway/uniform/football/getMatchHeadV1.qry?source=web&sportteryMatchId=ID`，
  核对主客队体彩ID与日期，读取 matchDateTime。详情里的另一个 matchId 属于供应商，不用作竞彩主键。
- 请求头需要 `Referer: https://www.sporttery.cn/` 和常见浏览器 UA，否则可能 403。
- 限速：同一接口间隔 ≥ 1 秒。

T39（2026-11-05）：只用离线 fixtures，未重新请求站点或 robots；沿用已有 sporttery 路径与限速，
不改变 Selling、销售状态及固定奖金玩法的保留规则。每次解析另外保存完整响应编号清单
`state/audit/jc_catalog/<YYYY-MM>.csv`（营业日、竞彩号、体彩ID、主客、联赛、状态、是否保留、捕获UTC、开球UTC），
跳过记录 `state/audit/jc_skipped/<YYYY-MM>.csv` 另含原因。T42 按采集 `captured_utc` 的 UTC 月分片，
不按比赛日期、营业日或北京时间分月；字段、原去重键与在售筛选不变。旧单文件 `jc_catalog.csv` / `jc_skipped.csv`
作为 2026-11 的兼容部分保留，不迁移、不改写；同一捕获记录重放仍去重，矛盾值仍拒绝。
分片随 feed manifest 哈希导出/恢复；T46 日报核对读取清单全部已归档月份及旧单文件，再按最新条目的实际开球日期限定本周及未来范围，防止跨月捕获的相关比赛漏查；不增加采集请求。
原全归档哈希校验保留；T42 只做离线实现，不新增请求，不更改既有赔率分片。
按营业日 / 编号 / 捕获时刻去重；保留标记只表示解析通过，
不冒充最终入库成功。旧归档没有完整清单不能凭连续编号判断缺号，缺跳过记录不能臆断未开售。
`collection.jc` 分存 `schedule_updated_utc` / `results_updated_utc`，仅对应阶段完整成功时前进，
失败阶段保留上次成功时刻，并记录当前状态、run与原因。sporttery 原件随 `sporttery-source-<run>` artifact 保留90天。

### 2026-11-06 晚间旧赔率核对（run 42242081711）

本轮只读取既有 `sporttery-source-42242081711-1` artifact 与数据分支离线重放，没有新请求、未重读 robots，
不改变端点、频率或在售过滤。原件捕获 UTC `2026-11-06T15:26:05.030882Z`（北京 23:26:05），HTTP 200、
`success=true/errorCode=0`。48 行全为 `matchStatus=Selling`、`sellStatus=2`，`bettingSingle/bettingAllUp=0`；
239 个玩法的 `single/allUp` 均为 0，`vtoolsConfig` 同时给出“抱歉，本彩种已停止销售”。
47 行仍带 had 数字，但报价存在不等于可售；解析按既有 `sellStatus==1` / 在售固定奖玩法规则跳过 48 行，
原因全部 `sell_status_not_1`，并非把源站正常在售状态误读。停销原因、恢复时刻没有证据，不作推断。
原件 SHA256：`d9e14edf6ffc1b18753a221bf69598de9d06061b611ae1bf9803dc8780a70b68`。
裁剪两行回归样本及说明见 `data/fixtures/t36_odds/`；完整 48 行复核不作为联网测试。

对应 `collection.jc.schedule_matches=0/odds_snapshots=0`，接口成功检查时间虽前进，赔率没有新增入库。
11-07 冻结批次 25 场 predicted：24 场的市场快照时间为 UTC `2026-11-06T03:35:23.875726Z`
（北京 11:35:23），1 场 market=null；另外 5 场 excluded 未生成预测。11-06 批次 13 场全部 excluded。
日报只按逐场 `market.snapshot_utc` 展示此证据，不把 `schedule_updated_utc`、run 或归档时间当报价时间。
`odds_snapshots` 是新增入库的玩法选项条数；零值还可能由原价去重造成，必须结合原件/跳过审计判断原因。
这批可确认源站响应不满足在售条件；不据此扩大为所有历史/未来时刻的停售结论。

### T52 失效竞彩编号与欧国联映射（离线复核）

固定复核数据分支提交 `1b8cc9c697b863d4c92b4e0006f2190d053e1fcb`：26163 期前六场
桥接到 `jc:2042692`–`jc:2042697`，但这六个 ID 不在 `state/matches.jsonl`。
`state/audit/jc_skipped/2026-11.csv` 保留了六场的三次观察；2026-11-11 的观察中
`sellStatus=2`、`retained=0`、`reason=sell_status_not_1`。完整清单照存，只有可售固定奖
玩法解析通过的比赛才进入竞彩比赛库。500 编号对照由另一份归档页面提供，本身不创建竞彩比赛。
因此“已有编号对照但无竞彩比赛记录”符合两个采集路径的既有约定，不能把编号存在当成入库证明。

T52 不更改销售规则、不补造竞彩比赛。T190 起，竞彩名单列出、两队认得、暂停中的场次也进库，不补造名单里没有的比赛。
T52 仅当欧国联对照目标在库中不存在，允许复用原有国家队
来源 ID、名称核验、主客方向、联赛及精确开球校验，寻找已有比赛；新证据保留原 `bridge`，
并记录 `bridge_fallback_reason=target_match_missing`。目标真实存在但身份冲突仍拒绝，
不以回退绕开。真实归档裁剪样本及来源哈希见 `data/fixtures/t52/`，实跑记录见
`reports/t52-dead-bridge/README.md`。本次只读已保存归档，没有新增体育请求或使用正式 key。

### T190 竞彩名单的销售状态（2026-12-13 离线复核）

据数据分支 `bfe159c2809abc1e104e9c8bd6568255225232b2` 的 11 月、12 月 `jc_catalog`，
11-06 03:35Z 至 12-13 04:31:51Z 的 173 次采集共 3,616 行、462 场。所有行都是 `matchStatus=Selling`，
都有固定奖金玩法。2,319 行 `sellStatus=1`、`retained=1`，1,297 行 `sellStatus=2`、`retained=0`。
北京时间工作日整单在卖 77 次（11:08–21:59），整单为 2 的 47 次均在 11:00–22:00 之外。
周末整单在卖 24 次（11:10–23:01），整单为 2 的 22 次均在 11:00–23:00 之外。
11-27 19:45、20:25、21:35 三次混合状态，每次 37 场在卖、1 场为 2。
11-06 23:26 原件 48 行全为 2，接口同时提示「抱歉，本彩种已停止销售」。
26 场首次列出时为 2，19 场后来转为 1，7 场直到开球只见过 2。
因此 2 表示当时没有在卖，可能是整单停售，也可能只有一场暂停，不能据此判作取消或作废。

解析和报价仍只接受原来的在售条件。暂停行保留目录和 `sell_status_not_1` 审计，已认出双方且尚未开球的只存赛程。
赛前网页消息按最新完整名单中可核实的库内场次选取，T70 仍需在售和报价。沿用原有请求、路径及限速。

### T54 竞彩缩写与明确别名（离线复核）

竞彩赛程读取 `homeTeamAbbName` / `awayTeamAbbName` 等缩写字段；本次归档中，
五字的「阿尔巴尼亚」显示为四字「阿尔巴尼」。这是源站缩写证据，不将任意队名机械截成四字，
更不凭前缀或相似程度推断身份。明确别名表为 `data/team_aliases/sporttery.json`，
按赛事、原缩写精确查询，只启用带证据的 `approved` 条目。

赛程与官方赛果建队均复用此表；未经批准的新名称仍独立建队，登记到
`state/alias_candidates/jc.json` 等待人工核验，候选本身不能授权合并。
手动 `reconcile` 对批准条目指定的竞彩比赛校正球队编号，核对对应 API 比赛的
赛事、主客、精确开球时间、来源球队绑定及唯一关联；审计保存在
`state/audit/jc_identity_merges.csv` 与 `state/audit/jc_relink.csv`。
保留旧 Team 行和原预测、赛果、赔率、账本，不批量改名。

本次固定数据提交 `b492f4d7c501fd8cdbd2694d760f2f13892f796c`，使用 26163 原批次
`43198864630-1` 的模型与截止时间，在隔离副本执行历史重放。没有新请求、正式 key 或新增采集路径，
不重复请求 robots；沿用上文已核验路径和限速。七支待核球队的逐项结论、原件哈希及四条验收证据
见 [T54 验收记录](../reports/t54-jc-short-name/README.md)。

T56 不增加来源或请求，复用上述批准的国家队身份，把唯一的“阿尔巴尼→阿尔巴尼亚”
标记为按国家队生效，仅允许欧国联、友谊赛、世预赛、欧洲杯、世界杯这五个明确赛事名。
不将其他缩写升级为批准，也不扩展到俱乐部赛事；正式缩写查表冲突即拒绝。
选择此方案是因为已核实的是同一国家队身份，跨赛事可复用原证据，无需删除旧1156或改写历史。
日报展示已归档的待核原名、赛事与首次观察比赛编号；没有新的自动识别或批准入口。

F 去重验收固定数据分支 `baac74d6975d01fa1a49fb9a1981d32102e20497`
（北京时间2026-11-12 01:55），该时点是21组/42注；较晚的 T54 快照 `b492f4d7`
已增至27组/54注，不能混作同一验收样本。T56 只读账本与北京11月6日实际预测原件，
全部结果另存归档外，不发体育请求、不使用正式 key；沿用已有 robots/访问边界，无新路径需探测。

### T53 默认实力披露（复用冻结预测）

仅复用固定数据提交 `1b8cc9c697b863d4c92b4e0006f2190d053e1fcb` 中的预测、
已归档模型和期次，不新增采集或正式 key 请求，也没有新增站点/路径需要探测。
`forecasts/2026-11-06/42024862563-1/forecast.json` 的 `jc:2042523` 原件记录
`unknown_team_prior=true`、`prior_method=weakest_quartile_half_shrinkage`，
主队训练赛事记录非空、客队为空，可确认费伦茨使用默认实力。
真实主队未知与双方已知样例来自同一批次；没有找到历史双方均未知样例，
该边界用明确标为合成的输入配合原模型离线验证，不冒充历史比赛。
裁剪方式与原件哈希见 `data/fixtures/t53/`，逐项实跑结果见 `reports/t53-unknown-team-prior/README.md`。

### T45 两注纸面现金流与停售字段

2026-11-06 本轮仅复用离线样本，未发真实请求、未重新读取 robots；不新增采集端点、路径或请求次数。
`data/fixtures/t39/jc_catalog_12.json` 和 T45 合成样本验证现有 poolList / 单关过关解析，不能当作线上新核验。
清单新增保留原始 `poolList`（含 poolCode、poolOddsType、poolStatus、single/allUp）、`lastUpdateTime`
与 `sale_end_fields`。后者仅保存响应实际出现的 sale/sell/bet 与 end/stop/close/deadline 命名字段
（含各 poolList 项的位置和原值），缺失存空，不由开球、更新时间、赔率快照或电脑时间推算。
现有离线原件没有可确认为官方停售时刻的字段；合成 sellEndTime/saleDeadline 用例只验证保留能力。
字段含义、时区、共同销售窗口与实际可出票时间仍需审查者真实核验，第一版所有组可执行性「未核实」。

已有旧清单表头仍可读；旧单文件保持原字节，月分片下一次写入扩列、旧行未知字段留空。
同捕获键已有字段矛盾仍拒绝；不改变竞彩保留规则、赔率快照可知时间或市场输入边界。

取位依据入口为所有者提供的[福建体彩网胜平负游戏规则](https://www.fjtc.com.cn/2024-04/01/content_31550872.htm)。
本轮未取得并核验该页面正文，因此**官方逐注取位、倍数、封顶、税费均未核实**。
`Config.rounding` 默认 ROUND_DOWN 到 0.01 元，可选 ROUND_HALF_UP；两者仅为显式纸面假设，
不是已确认官方结算规则。正常两场各分支按 `2 × 单选 SP × 该双选项 SP` 取位后再减整组 4 元；
不多返一次本金，不把中奖自动算盈利。取消/异常场次保持待结，不猜 SP=1 或退款。
固定验收例按以上假设：3.60 / 8.00 元，整组 −0.40 / +4.00 元，覆盖 48%、盈利 18%、EV −1.48、ROI −37%。

## 2. 500.com

- robots（2026-11-02 实际读取 `https://trade.500.com/robots.txt`）：`User-agent: *` 下明确
  `Disallow: /jczq/?`、`Disallow: /zc6/index.php?expect=*`，这些路径禁止请求。
  未禁止 `/jczq/` 根路径及 `/sfc/`（含期次查询）。此结论限 robots 路径规则，不替代站方使用条件。
- 竞彩赛果**近期备用**根页：`https://trade.500.com/jczq/`。`C500JcHistory` 每批只 GET 一次根路径，
  不带任何查询串，不跟随重定向，不再提供历史编号日查询；同接口请求间隔至少1秒，原件及HTTP元信息落盘。
  `--source c500` 解码 GBK，仍仅读取已结算的精确比分选项。“其他”、未结算保留未知；无精确半场比分。
  `--from/--to` 按北京时间开球自然日筛选，先从全部比赛行（含未结算）核对请求的每一天，
  缺任何日期或覆盖信息不完整时整批报错，不部分入库，提示历史回填用 jc。跨午夜比赛直接由同一根页读取，
  编号日与开球自然日分列；不靠导航链接推断覆盖，不额外请求前一编号日。
  覆盖只证明当前页可见比赛，不能保证边界日期的全天场次完整；日内已移除的比赛无法回补。
  2026-11-02 03:36 北京时间实抓：编号日11月1日5场、11月2日9场；开球自然日分别为11月2日、3日，
  共14场，精确已结算选项为0，回放无赛果写入。这次根页未提供历史比分玩法的结算表，不推测比分、
  不执行JS、不改请求路径补抓。已覆盖但无精确赛果会日志说明零场；源的实际可用性受此限制。
  `cloud_feeds` 只调用默认 jc 官方赛果，没有 c500 备用调用路径。
  备用场次默认用 c500:fixtureid。若页面另外给出的体彩ID、主客队、编号及开球时刻与已有官方场次同时相符，
  可补入该官方场次；较低等级来源不能覆盖已有官方赛果。
- 单场欧赔/亚盘历史：`https://odds.500.com/fenxi/ouzhi-{fid}.shtml`、`.../yazhi-{fid}.shtml`
  （HTML 表格，`fid` 为 500.com 的比赛 ID，与竞彩 `matchId` 不同，需要建立映射，需验证）。
- 14 场胜负彩期次（2026-11-01实际核实）：`https://trade.500.com/sfc/`，指定期次 `?expect=26155`。
  静态GB2312/GB18030页面无需运行JS。读 `input#expect`、`input#buyendtime` 和
  `table#vsTable tr[data-cid]` 的1–14顺序；主客读 `a.team-l/team-r`，联赛读 `td-evt`，
  时间读 `td-endtime`，fixture ID读 `/fenxi/shuju-ID.shtml`。不能把 `data-pjgl` 平均概率或
  `data-bjpl` 报价当球队模型。请求指定期号必须核对返回期号，缺行/重复/身份字段不全整期拒绝。
  当前26156页 `buyendtime=2026-11-02 22:00:00`，26155历史页为空；空值存null，不用开球时间代替。
  页面写“官方截止”仍仅是第三方转述，未验证官方销售资格或网点出票时刻。
  开球仅有月日时分：有完整截止时按其前7天至后30天唯一年份解释，跨年可处理；无截止时以期号
  YY对应2000+YY作年份，并披露 `issue_year_assumed`；无完整截止且涉及1月/12月或跨度超过30天则拒绝。
  实际robots读取未禁止 `/sfc/`；同接口请求间隔至少1秒。原字节和读取时刻保留，不抓登录或购票路径。
  T26 沿用 T12 的上述 robots 结论；开发环境不重新联网。自建 runner 每次 `sync` 对当期 `/sfc/`
  与公开 `/jczq/` 根路径各发送 **1 次 GET**，每班合计 **2 次**、通常每日两班共 **4 次**；
  T39 的15:40条件班实际执行时另加2次，手动 sync 每次另加2次。两次请求共用至少1秒间隔，无查询参数、无自动重试、不跟随重定向，
  不请求 `/jczq/?` 等禁止路径。复用 T07 fixture_id / 体彩 ID / 主客球队 ID / 开球核验与原件证据，
  只关联库内已有比赛；未匹配行留在快照和审计，不创建球队。只在数字桥接成立且两个500页面联赛标签一致时，
  云端允许体彩使用不同的联赛显示名，原标签与库内联赛分别留存，不添加通用名称别名。
  Claude 在旧提交 84fbad1 的 Actions 41675857136（数据分支 08c2b04）确认 26158 期抓取成功但 0/14 匹配，
  促成本次补桥接；修复后真实匹配数和托管机访问能力仍待 Claude 验收。本地只用约13KB的 T07 页面及
  明确标注为合成的完整桥接 fixture，不声称本次实测。
  T35 沿用上述 robots/根路径范围，不增加请求。已确认 ID 桥接或 counterpart 的云端映射使用
  库内 Match.kickoff_utc，500 页面原值另存 source_kickoff_utc；未映射的北京00:00且与同期其他比赛
  日期不一致时标 kickoff_basis=placeholder。未映射行不参与报告的已开球判断，但仍列出原因与原时钟。
  冲突审计保留500主客ID、jc候选与双方身份；下一次 sync 用新桥接重试，不按短名相似度猜测。
  本次只做 data/fixtures/t26 合成离线验证；下一期截止前冻结报告的真实验收由 Claude 执行，尚未实测。
  T39 继续沿用已读取的 robots 结论，不新增路径或本地真实请求。胜负彩存好时间以远程数据分支中
  首次引入原报告且内容哈希一致的提交 `%cI` 为准，与算完时间分记；未推送的本地提交、缺历史或失败发布
  都不能确认赶上停售。Git 提交时刻不是服务器接收日志；这里严格采用任务单指定的提交时间口径。
  真实15:40班与截止前发布验收仍由 Claude 在 Actions 观察。
  期次顺序（所有者 2026-11-19 定）：胜负彩按顺序一期一期跟，日报一次只展示轮到的那一期。`/sfc/` 根页显示的「当前期」
  不可靠——2026-11-17 根页曾显示 26171，而 26166 到 11-18 才出现。判定见 `zucai.sfc_sequence`：在售期次的编号不越过尚未公布的编号才算
  「轮到」（不超过已截止最大编号加一，或从那里起连续已归档）；轮到的各期里先截止的为当前期。根页显示的若是越过去的期次，不入库；
  根页不是当前期（或上一期已截止、下一期未归档）时，同一班**多发 1 次** `GET /sfc/?expect=<期号>` 取该期，核对返回期号，
  不符、重定向、非 200 或缺行一律记「尚未取到」，不用别的期次顶替。该请求同样无自动重试、不跟随重定向、与前一次间隔至少 1 秒；
  robots 未禁止 `/sfc/`（禁止的是 `/zc6/index.php?expect=*` 与 `/jczq/?`，均不请求）。每班请求数由 2 次变为 **2 或 3 次**。
  `?expect=` 的指定期次页面 2026-11-01 已实际核实可读；它在定时采集里的首次真实使用由审查者在 Actions 观察后回填，此前不声称已实测。
  **竞彩不卖的场次**（2026-11-19 核实）：胜负彩一期里常有竞彩不卖的比赛。26166 期 14 场中竞彩只列出 5 场
  （周五 004–008），另有 4 场库内有 API-Football 赛程（其中 3 场来源印的是简称：达姆施、海登、阿尔城、博德），5 场法乙库内没有任何赛程
  （football-data.co.uk 只有赛果；法乙的 API-Football 路线尚未核实开启）。简称对照见 `data/team_aliases/sfc_clubs.json`；
  法乙等没有赛程来源的联赛，其胜负彩场次原先无法预测。
  **名单自带赛程**（T78）：这类场次改由名单这一行本身充当赛程（联赛、主客队、开球时间都取自第三方的期次页面），
  条件与边界见 `docs/ARCHITECTURE.md`「名单自带赛程（T78）」。不增加任何请求；对阵与开球时间没有第二个来源可核对，报告里照此写明。
  法乙的 API-Football 路线仍是候选，未核实、未开启。
  **越过去的期次日报里不提**（所有者 2026-11-19 定）。500 网期次快照继续标记 `third_party`。
  [T79 胜负彩官方公告](#t79-胜负彩官方公告) 用体彩周公告和调整公告核对场序、主客队及停售时间，
  并将当班截点前可核实的官方售期纳入选期。已公布的期次按开售时间进入在售范围，
  再按已有顺序和停售规则选取当前一期。日报只展示当前轮到的期次。
- T07比赛ID对照（2026-11-01实际核实）：仅GET公开根路径 `https://trade.500.com/jczq/`，
  不发送robots禁止的 `/jczq/?` 历史查询。行字段 `data-fixtureid/data-id` 连接500比赛ID与体彩ID，
  `data-homeid/data-awayid` 必须与SFC球队链接 `/team/ID/` 方向一致；手工 T07 开球时刻也须一致。
  再检查已有官方Match的联赛和开球。当前页不覆盖的历史场次只能使用已有counterpart或精确身份匹配。
  每条实际使用的ID对照携带URL、读取UTC和原件SHA256；不根据相似简称猜球队，不在查找阶段修改别名。
  同一期再次采集时，当前页已移除的场次可复用旧snapshot中的对照；保留旧读取时刻并重新校验，
  新旧主客球队ID或体彩ID冲突时拒绝。当前页自身获取/解析失败仍返回失败，不伪装为成功。
  先有SFC简称记录、后有ID对照但竞彩记录尚未入库时，保留原c500身份并追加counterpart，仍标unmatched；
  不以相同队名/开球去覆盖已明确指向另一体彩ID的对照。手工 T07 归档对照与新开球冲突仍须核实后再导入；
  T35 云端只在 ID 关联成立时采用库内时钟，不将页面占位时间视为真实开球。
  T122 将原有 `瑞典超 -> 瑞超`（fixture1362837/jc2042440）迁入 `data/team_aliases/sfc_leagues.json`，
  并登记胜负彩名单的「亚冠杯」、竞彩对照页的「亚冠」到「亚冠精英」，以及名单的「意杯」到「意大利杯」。
  逐项验收依据及所有者批准记录随表保存，原始标签与库内标签分别保留。沿用原请求和 robots 规则。
  500 网胜负彩只在球队编号和印法完全相同的情况下跨俱乐部赛事复用已获批简称，原批准记录留在 `sfc_clubs.json`。
  采集归档保留未获批准的原文和 500 网球队编号，同赛事同时间的唯一候选只作查证依据。
  实抓根页面广告含非GB字节，解码允许替换无关内容，但所消费的身份字段出现替换字符就拒绝。
  2026-11-05 01:46（北京）实抓：已停售场次（`data-isend="1"`，周四002–007 欧战）仍留在当前页，但
  `data-fixtureid/data-homeid/data-awayid` 全为空；此前整页判失败导致 26160 期首次采集 `SFC collection failed: ValueError`。
  2026-12-02 又观察到在售场次周四003 的 `data-fixtureid` 为 `-1`，`data-homeid/data-awayid` 均为空。
  三个编号有任一个不是正整数时跳过该行并记 warning，采集记录和日报列出跳过的竞彩编号。
  页面列了比赛而没有任何可用对照时仍拒绝。[原件来源运行](https://github.com/qw5563680/FOOTBALL/actions/runs/46933690730)
- 页面编码可能是 GBK，解析前按 `response.apparent_encoding` 处理。

## 3. 体彩官网 lottery.gov.cn

- 传统足彩开奖与期次信息，作为 500.com 的备用来源（需验证接口）。

## 4. football-data.co.uk（历史赛果与收盘赔率，T08）

- 无 key、静态 CSV；用途仍受站方条款约束，不能把免费读取视为任意自动访问或再分发授权。
  2026-11-02 核对 robots.txt：`User-agent: *` 不设 Disallow，仅对 GPTBot、ClaudeBot、CCBot 等具名 AI 爬虫全站禁止；
  本项目采集器 UA 为 `ZucaiResearch`，不在禁止名单内，按普通访客规则访问。只 GET，请求开始间隔至少 2 秒，不转发完整原始文件。
  T11 于北京时间 2026-11-02 再读 robots.txt，规则与上述记录一致；本轮使用既有采集器重建六季英超验收副本。
  [来源说明](https://www.football-data.co.uk/data.php) · [字段说明](https://www.football-data.co.uk/notes.txt)。
- 主联赛按季文件：`https://www.football-data.co.uk/mmz4281/{SSSS}/{DIV}.csv`，`SSSS` 为两位起止年份（`2526`），
  `DIV` 为 `E0 E1 E2 E3 EC SC0 D1 D2 I1 I2 SP1 SP2 F1 F2 N1 B1 P1 T1 G1`（2026-11-02 核实英格兰页面，其余需验证）。
  列头以 `Div, Date, Time, HomeTeam, AwayTeam, FTHG, FTAG, FTR, HTHG, HTAG, HTR` 开头，`Date` 为 `dd/mm/yyyy`，
  收盘赔率列在普通赔率列名的庄家前缀后加 `C`，如 `B365CH`、`PSCH`、`AvgCH`、`MaxCH`。
- 其他联赛合并文件：`https://www.football-data.co.uk/new/{CCC}.csv`，一个文件含全部赛季（2026-11-02 核实 `JPN.csv` 自 2012 起）。
  列：`Country, League, Season, Date, Time, Home, Away, HG, AG, Res, PSCH, PSCD, PSCA, MaxCH, MaxCD, MaxCA, AvgCH, AvgCD, AvgCA, BFECH, ..., B365CH, ...`。
  `CCC` 候选：`JPN SWE NOR FIN USA BRA CHN DNK AUT SWZ POL MEX ARG IRL ROU RUS`（需验证）。
- `Time` 的时区基准无官方说明，必须用当季文件与库中 jc 场次比对后逐联赛写进 `data/football_data_co_uk/leagues.json`。
- 队名为英文，与 sporttery 中文缩写的对齐只走 `data/team_aliases/football_data_co_uk.json`，规则见 T08 任务单。

### T18 回填前访问复核（北京时间 2026-11-03）

03:48:10 北京时间（2026-11-02 19:48:10 UTC）重新读取
`https://www.football-data.co.uk/robots.txt`，同站跳转后最终 HTTP 200，732 字节；
原件 SHA256 为 `2dbd3891735d090f6a577d1281efeba5be6280e17bb1e4a8fd936cdc69c2d236`。
通配 `User-agent: *` 的 `Disallow` 为空；GPTBot、ChatGPT-User、ClaudeBot 等具名机器人仍被全站禁止。
规则与已有核验一致，回填沿用项目既有 `ZucaiResearch` 采集器标识和用户已确认的用途，不更换 UA 绕过限制。
本次开发前仅读取 robots，未在线下载 CSV；原件和响应头保存在忽略的 `work/t18/`。

首次规则读取随同站跳转，未记录逐跳发送间隔；随后于 03:54:15–03:54:18 北京时间
通过回填专用通道再次读取 robots，302/200 两次 GET 的实际发送间隔为 **2.100098 秒**，
最终原件 SHA256 与首次相同。本次开发共 4 次 robots GET，0 次 CSV 请求；
补测记录在 `work/t18/robots-paced.json`，没有把未测量的首次间隔作为限速验收证据。

回填运行会重新读取并归档 robots，检查每个计划 CSV 路径；规则不允许或读取失败时停止。
沿用既有限速器，每个 HTTP 跳转均限速；回填发送入口另以 2.1 秒间隔留出准备开销余量，
记录真实请求开始时间和最短间隔，周一当季采集逻辑不变。CSV/robots 请求数分列，失败请求和重定向也计数；
原件、URL/HTTP/读取时间/SHA256、请求明细与拒绝/疑似重复审计供 Actions artifact 保留 90 天。

### T08 实际核验（北京时间 2026-11-02）

已下载主文件 `E0 E1 SP1 I1 D1 D2 F1 F2 N1 P1` 的2627样本；除D2外各再下载2122–2526。
已下载合并文件 `JPN SWE NOR FIN USA BRA`，导入按 Season 起始年2021–2026筛选。
其余代码仍未核验。主文件最终URL会重定向到无 www 的同站地址，回放仅接受这两种相同路径。
验收初次下载时只限制文件请求，内部重定向未等待；审查发现后改为每一跳单独限速并留原件。
修复后实际复抓E0/2122，302到200两跳最小单调时钟间隔2.0秒、CSV哈希与原件一致。
这次复核不改变早期下载记录，完整证据见验收中的 `redirect_smoke.json`。
JPN当前标记为 `2026/2027`，保留该原值，不改写为2026。合并文件 Country/League 的边缘空格被清理后核验。

### T16 日职赛季边界核验（2026-11-02 UTC）

17:16:11–17:16:25 UTC 重新读取同站 robots.txt 与 `new/JPN.csv`，各经一次同站302后200，
共4次GET，每一跳请求开始间隔最短2.100088秒。robots通配规则为空Disallow，具名AI爬虫全站禁止；
继续使用项目既有 `ZucaiResearch` UA。完整响应及逐跳UTC、SHA256只保存在 `work/t16/jpn-verification/`。
JPN原件SHA256为 `3cb71791de545f20a52fdf0cbda11c219f6a8a907b6fec06b285e77efd49164b`。

原件中2025自然年赛季共380行，日期为2025-02-14至2025-12-06；`Season=2026/2027` 共120行，
日期为2026-08-07至2026-10-25。后者支持新赛季在8月开始；文件没有2026年1–7月记录，
因此本次不能独立确认过渡赛事的实际开闭赛日期或覆盖完整性，也不能把缺行视为没有过渡赛事。
8条原始端点记录裁剪为 `data/fixtures/t16/jpn_season_boundaries.csv`（LF换行1265字节），
同目录 `provenance.json` 保存来源、读取UTC、原件/裁剪SHA256、robots与缺口说明；测试只读离线样本。

T16已选B1的UTC分类规则为：日职/JPN在2025及以前按自然年；
`[2026-01-01, 2026-08-01)` 记为 `2026T`，永不计为完整赛季；
自2026-08-01起按每年8月1日换季，首季记为 `2627`。1月1日和8月1日是评估分类边界，
不是本次实测的赛事开球日；来源原有 `Season` 字段仍保留。最近完整季跳过 `2026T`，不改写T15冻结指标。

| 代码 | 联赛 | Time 基准 | 精确UTC比对场数 | 说明 |
| --- | --- | --- | ---: | --- |
| E0 | 英超 | Europe/London | 54 | 验证通过 |
| E1 | 英冠 | Europe/London | 30 | 验证通过 |
| SP1 | 西甲 | Europe/London | 69 | 验证通过 |
| I1 | 意甲 | Europe/London | 70 | 验证通过 |
| D1 | 德甲 | Europe/London | 54 | 验证通过 |
| D2 | 德乙 | 未确定 | 0 | 同时段候选歧义，无唯一锚点，禁止导入 |
| F1 | 法甲 | Europe/London | 33 | 验证通过 |
| F2 | 法乙 | Europe/London | 5 | 单场身份仍待核对 |
| N1 | 荷甲 | Europe/London | 27 | 验证通过 |
| P1 | 葡超 | Europe/London | 22 | 样本内与 Europe/Lisbon 等价，不能识别唯一地理时区 |
| JPN | 日职 | Europe/London | 28 | 验证通过 |
| SWE | 瑞超 | Europe/London | 18 | 另1场差15分钟，仅身份链接，不算精确时区证据 |
| NOR | 挪超 | Europe/London | 17 | 验证通过 |
| FIN | 芬超 | Europe/London | 11 | 验证通过 |
| USA | 美职 | Europe/London | 16 | 3场尚未唯一对齐 |
| BRA | 巴甲 | Europe/London | 27 | 另1场落在英国回拨歧义时刻，拒绝猜测fold |

以上为本批逐场实证的时间转换规则，站方没有公布 Time 的基准；用于历史季还含规则跨季稳定假设。
P1 导入逐行再次检查 London/Lisbon 是否仍给出同一 UTC，遇到差异拒绝。
只有比分入库（`fetch_fd`）在夏令时结束时刻重复、开始时刻不存在时，按切换前后的两个偏移量各算一次，
取较晚的 UTC（春季即按跳时前的偏移量换算），等价时区也按同一规则比较。这样不会提前用到截点之后才可知的比分。
两个候选和所取时刻逐行记在 `state/audit/fd_dst_resolved_rows.csv`。时区核验、身份核验存档、技术统计仍拒绝这两类时刻。
离线核验脚本 `examples/t08_verify_identity.py` 对候选时区分别建立双向唯一的±3小时有向比赛图；
只由身份一致的唯一配对逐步传播别名，不使用名称相似度或比分挑选。比分只用于匹配后的反证。
至少两场UTC完全相同且优于非等价候选时区才能标 verified；冲突别名不部分激活。
249条 auto_verified 别名有SHA与jc ID证据，没有 proposed 条目。完整证据、未知英文名称和未匹配场次见
[T08验收](../reports/2026-11-02-t08-acceptance/README.md)。英文未对齐历史球队仍可建独立身份，不能据此声称跨源全部统一。

`PSC* / B365C* / AvgC* / MaxC*` 仅在完整且有限、大于1时存 `closing_odds`。
本轮字段说明提示2025-07-23之后Pinnacle报价可能失准；保留原件，不用于模型或正式市场基准。
正式回测仍只读有赛前时间戳的普通had快照，缺少配对市场样本时指标为null。
CLI必须显式启用 `--assume-known-after`；重复相同比分保留原可知时间，更正使用新采集时刻，旧快照不能倒写。
未来结果、空比分、空Time、CSV结构或身份冲突均保留拒绝原因，不能转为0:0或午夜开球。

## 5. football-data.org v4（欧洲主流联赛全量赛程与赛果，T09）

T192 将每场的 `stage` 原文和有效的整数 `matchday` 分开存入 `match_rounds`。读取时按固定对照转成赛程用的写法，例如 `REGULAR_SEASON` 加 12 得到 `Regular Season - 12`。缺轮次号的常规赛、对照表外的值保留原文，不能据此认定为常规轮。旧比赛的原件只在 Actions 附件里保留 90 天，数据分支没有存，补旧命令不为此重采。

- 基地址 `https://api.football-data.org/v4/`，请求头 `X-Auth-Token`；key 仅从运行时环境变量 `FOOTBALL_DATA_ORG_TOKEN` 读取，不进命令、仓库、日志或 sidecar。
- 本源映射九个国内联赛 `PL ELC PD SA BL1 FL1 DED PPL BSA` 和欧冠 `CL`（T20）；欧洲杯、世界杯不入库。免费档限非商业使用，README 标注来源。
- 端点：`GET /competitions/{code}/matches?season=YYYY[&status=FINISHED]`、`GET /matches?dateFrom&dateTo&competitions=`。
- `utcDate` 为 UTC ISO；`dateTo` **排他**。真实接口单次日期跨度最多 **10 天**，超出返回 HTTP 400 `Specified period must not exceed 10 days.`。
  `--days N` 的 `2N+1` 天自动拆成不超过 10 天的连续窗口，端点无重叠/无空档；如 UTC 2026-11-02 的 `--days 7` 为 `[2026-10-26,2026-11-05)`、`[2026-11-05,2026-11-10)`。
  每窗单独归档与提交；`--raw-file` 一次回放一窗，按原 `--days` 规划验证 URL、HTTP、SHA256。新增 sidecar 字段 `window_anchor_date` 保留起算 UTC 日期，采集跨午夜时仍可复原原窗口。
- 正常限速每 6 秒一次，429 按 `X-RequestCounter-Reset` 秒数等待后只重试一次；缺头默认 60 秒，非法重置值直接失败。
  **最大允许等待 900 秒（15 分钟）**，超过直接报错退出，不等待或提前重试，已归档响应保留。
- `FINISHED` 的常规时间取 `fullTime`；`duration=EXTRA_TIME/PENALTY_SHOOTOUT` 必须取 `regularTime`，不得把加时或点球比分当 90 分钟，也不反推。
  缺少有效常规时间比分或半场比分超过常规时间比分的行拒绝；`AWARDED` 拒绝。
  `SCHEDULED/TIMED` 只建赛程；`POSTPONED/CANCELLED` 只处理已有本源赛程；其余进行中状态不产生赛果。
- `lastUpdated` 是修改时间，不是赛果发布时间，不能作为路线 B 的 published。季回填必须显式 `--assume-known-after 3h`；日常增量用真实采集时刻。
- 默认配置 `data/football_data_org/competitions.json` 九联赛均为 `earliest_season=2023`，`verified_utc` 为各联赛实测拒绝边界的 UTC。
  `data/team_aliases/football_data_org.json` 正式保存 172 条 `auto_verified`，每条保留本源数字 ID、规范名和包含两端比赛 ID、UTC、原件 SHA256 的证据。
  导入器默认读取该文件；proposed 不生效，可通过 `--aliases-file` 显式替换。
- 未对齐球队写 `data/fdorg_unmatched_teams.csv`：`league,team_id,english_name,first_seen_utc`，以联赛/ID 去重并保留最早真实观察 UTC。
  早期原件后回放会更新最早时间；`--audit-dir` 可改目录。该清单、拒绝与疑似重复清单均被忽略，不作自动猜名。

### T09 带凭据核验记录（北京时间 2026-11-02）

- 云端先行 PL 实测：起始年 2026、2025、2024、2023 各 HTTP 200 / 380 场；2022 及抽查的 2021–2016 为 403。
  九联赛后续均成功取得 2023–2026，向前至 2022 均 403。本账户最早确认可读的欧洲赛季为 **2023/24**，巴甲为 **2023 自然年**。
  这是本账户在本轮的实测边界，不代表所有套餐，亦未穷举每个更早年份；当前季为全赛程，历史季筛 FINISHED。
- 2026-11-02 **02:59:34.786 北京时间**（2026-11-01 18:59:34.786 UTC）真实 HTTP 429：
  `X-RequestCounter-Reset: 52`、`X-Requests-Available-Minute: 0`，无 `Retry-After`。此前匿名 403 的 `86400` 不能作为该账户 429 的证据，也不会导致等待整天。
- 首轮 36 份成功整季响应共 13,196 行；当季 3,296 行。旧版采集脚本末尾 15 天窗口真实 400，补采 `[2026-10-28,2026-11-06)` 9 天窗口 200；本轮已修复 CLI 与采集脚本自动分窗。
- 英冠真实 `fdorg:536448`（2024 季）返回 `EXTRA_TIME`、`fullTime=1:1`、`regularTime=0:1`、`halfTime=0:0`，解析为常规时间 0:1。
  英冠 `fdorg:557838` 的 `regularTime=0:0` 与 `halfTime=1:1` 冲突，已拒绝；其余八联赛取得的 2023–2026 样本中未观察到加时/点球。
- 三个真实裁剪件位于 `data/fixtures/t09/live_*.json`，来源、UTC、原件与裁剪 SHA256 在同目录 `provenance.json`；`synthetic_*` 继续明确标为合成异常场景。
  本轮提交前再次检查 token 的原始字节与 JSON 解码回显。pytest 只读离线样本，不使用真实 key 联网。
- 逐联赛实际入库、链接率、未链接名单、部分重建基线限制及同截点回测见 [T09 验收](../reports/2026-11-02-t09-acceptance/README.md)。
  来源署名及使用条件以 [站方条款](https://www.football-data.org/client/register) 为准；API `robots.txt` 本轮 HTTP 404。

### T20 欧冠访问实测（北京时间 2026-11-03）

使用本账户只读请求确认 `CL` / 数字 ID `2001` 为 UEFA Champions League；按 7 月换季。
2022 返回 HTTP 403，2023–2026 返回 HTTP 200。2023/24 共 125 场，2024/25、2025/26 各 189 场；
2026/27 当前列出 144 场联赛阶段（54 场完赛），后续淘汰赛尚未排定，不用缺少的赛程补造记录。
前三季各含 3 场加时或点球完赛，仍按既有 `regularTime` 取 90 分钟比分，不合并两回合。

| 起始年 | HTTP | 场数 / 完赛 | 原件 SHA256 |
| --- | ---: | ---: | --- |
| 2022 | 403 | 0 / 0 | `2ed7e446e2d24b88fc0a2944c28555c9df188c3193a9ca7f0189709b821d3c44` |
| 2023 | 200 | 125 / 125 | `3584b91d4624d6b79cb90d6d717de6357073a1bdeab8023dd1cbb31490cc29e9` |
| 2024 | 200 | 189 / 189 | `1544614455fc30a1b07060dd3221981f3a8654defdb5697fd69730795890bd2e` |
| 2025 | 200 | 189 / 189 | `e0492ec52276ca36aaa10f0348638c3f7b0717de6a731cd3bf43b4879cd98a0d` |
| 2026 | 200 | 144 / 54 | `8d16386bc62c727812f6a471b81f946879f59f6ad2a3a8c6cf164c784cbf44a4` |

实现前匿名复读 API robots.txt：HTTP 404，未提供规则；原件 SHA256：
`55f7d9e99b8e2d4e0e193b2f0275501e6d9c1ebd29cadbea6a0da48a8587e3e0`。五次带凭据赛季 GET 间隔至少 6.1 秒；无赔率、阵容等额外请求。
每日 CL 并入原 fdorg `competitions=` 日期窗口，窗口和请求次数不变。核验 UTC 另见 competitions.json。

欧战别名只复用同源数字球队 ID 的已核验关联及 T09/T10 主客方向比赛图；没有证据的球队保留
`fdorg:team:<id>` / `apif:team:<id>`，写入现有未对齐审计。名称相似和比分都不作为身份依据。
正式配置与持久身份有冲突时沿用隔离/拒绝，不能自动覆盖竞彩赛果或非空 counterpart。

T117 按库内精确队名和别名解析同源编号上的名称差异。按日期采集时，只有冲突赛事受影响的 UTC 日期暂停入库。
FDORG 从多日原件定位实际被挡的日期，APIF 记录原件请求日期。
超出正常回看范围的待补日期持续显示在日报。手动 `operation=apis` 的 `days` 接受 0–14，
APIF 从当前 UTC 日期向前取共 `days` 天。`days=0` 跳过 APIF 日期请求，保留 FDORG 当天窗口。
定时和手动 `daily` 的范围维持现有 3 天参数。

## 6. API-Football v3 / api-sports.io（亚洲与北欧联赛，T10）

T192 取 `league.round` 去掉首尾空白后的原文，存入 `match_rounds.round_label`，`matchday` 留空。两个接口的轮次字段缺失或类型错误都不会丢掉比赛。补旧只读已存的整季原件；写法冲突先留审计，缺关联不猜。

北京时间 2026-11-02（实际采集 UTC 2026-11-01）在本账户完成带凭据验证。
基地址 `https://v3.football.api-sports.io/`，只支持 api-sports.io 直连；头为
`x-apisports-key`，值只读运行环境 `API_FOOTBALL_KEY`。T10/T22 日常采集不访问赔率、事件、阵容或统计端点；
T30 另允许审查者通过手动 Actions 对技术数据端点做有界探测，不入库、不进入模型，见下方模板。

### 账户、赛季与日期权限实测

以下为 **付费前的历史实测**，不是当前套餐权限：`/status` 返回 Free、active=true、limit_day=100。`/leagues?id=` 能列出多个赛季，
但这个元数据列表**不代表账户读取权限**。九联赛逐个请求 2021–2026，日职另测元数据标为
current 的 2027；2022–2024 全部取得整季，2021/2025/2026（及日职2027）均为
HTTP 200 且 `errors.plan` 明确提示仅允许 2022–2024。年份用赛季起始年，澳超、丹超为跨年赛季。
本轮 27 份整季原件均 `paging.current=1,total=1`，共 7,059 行，不裁成竞彩开售子集。

|ID/规范联赛|元数据 current 起始年|整季实际可用年份|current 整季|
|---|---:|---|---|
|98/日职|2027|2022、2023、2024|拒绝，HTTP 200 + errors.plan|
|292/韩职|2026|2022、2023、2024|拒绝，HTTP 200 + errors.plan|
|188/澳超|2026|2022、2023、2024|拒绝，HTTP 200 + errors.plan|
|113/瑞超|2026|2022、2023、2024|拒绝，HTTP 200 + errors.plan|
|103/挪超|2026|2022、2023、2024|拒绝，HTTP 200 + errors.plan|
|244/芬超|2026|2022、2023、2024|拒绝，HTTP 200 + errors.plan|
|119/丹超|2026|2022、2023、2024|拒绝，HTTP 200 + errors.plan|
|253/美职|2026|2022、2023、2024|拒绝，HTTP 200 + errors.plan|
|169/中超|2026|2022、2023、2024|拒绝，HTTP 200 + errors.plan|

`/fixtures?date=2024-05-18` 返回 HTTP 200 + `errors.plan`，提示允许 UTC 日期
2026-10-31 至 2026-11-02。随后三天分别取得 1,568、1,187、229 行，全为单页；
日端点覆盖所有赛事，再按配置联赛过滤。**整季当季不可用，但最近三天增量可用**，两者分开披露。
窗口随账户和运行日期改变，不能把本轮日期当作永久权限规则；未来实际 API 错误仍中止，不能当空成功。
配置及逐请求 SHA256、核验 UTC 见 `data/api_football/leagues.json`。

### T99 欧战球队列表

`/teams` 的 `league` 和 `season` 参数仅用于欧罗巴 3、欧协联 848 当前赛季。
两次请求须经所有者批准，由 DeepSeek 从 GitHub 托管 Actions 执行。原始响应和元数据归档在
`state/catalogue/<运行编号>/apif-team-countries/`，运行摘要记录请求数及哈希。
北京时间 2026-11-27 的正式探测共发两次请求，欧罗巴返回 76 行，欧协联返回 165 行，均为 HTTP 200 且单页完整。
国家字段为 `response[].team.country`，以 `team.id` 对应接口球队编号，`team.national=false` 表示俱乐部。
两份真实原件裁片、采集时刻、原件及裁片哈希见 [T99 样本来源](../data/fixtures/t99/teams-real-provenance.json)。
[正式 Actions 运行](https://github.com/qw5563680/FOOTBALL/actions/runs/45976356364)

### T60 韩职、澳超历史训练的离线核对（2026-11-14 UTC）

固定数据分支 `1657093073ea0e231cef476e1eac4e9ac58ebcb8`，manifest run `43529278648-1`，
归档生成 `2026-11-13T23:46:10.162655+00:00`。正常恢复后库 SHA256 为
`1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f`。
本次只读已归档数据，网络请求 0；不使用正式 key，不更新既有 robots、权限或计费结论。

| 联赛 | APIF 赛季 / 场数 | 归档实际 UTC 日期范围 |
| --- | --- | --- |
| 韩职 | 2022 / 232；2023 / 232；2024 / 232；2025 / 232 | 2022-02-19–10-29；2023-02-25–12-09；2024-03-01–12-08；2025-02-15–12-08 |
| 澳超 | 2223 / 163；2324 / 169；2425 / 176；2526 / 163 | 2022-10-07–2023-06-03；2023-10-20–2024-05-25；2024-10-18–2025-05-31；2025-10-17–2026-05-23 |

日期支持韩职自然年、澳超跨年分类；UTC 1 月 1 日 / 7 月 1 日是评估分类边界，
不是赛事实际开幕日期。首尾真实记录裁剪入 `data/fixtures/t60/`，附原库和样本哈希。
另有部分季韩职 2026 的 APIF 185 / JC 25 行、澳超 2627 的 APIF 10 / JC 12 行；
完整历史分别共 1138 / 693 行。已有 JC counterpart 多为导入器保留的外部 ID，
本归档不存在双方同时有赛果的训练重复；模拟后来 APIF 完赛的测试单独验证按链接去重与未链接拒绝。

采集表 ID `292`、`188` 均未标 `identity_only`，保留已实测的最近三天日期增量范围，
`ApiFootball` 的普通采集过滤仍包含两者，故不需扩采集。中超、丹超回填保留给后续池模型，
没有增加其单联赛训练资格。实际训练来源只由新的显式清单及参数条目决定，不能由权限表推断。

T62-A 的模型池读取 `data/model/params.json` 中显式声明的训练来源和赛事范围。覆盖清单用当班归档中已知的
`apif`、`fdorg` 常规时间赛果核对接口历史，再核对赛事内的球队绑定。「本次归档没有该赛事的接口历史赛果」
描述的是归档内容。模型池配置沿用已归档的来源和赛果，当前仅配置原欧战池。

回填按既有开球后 3 小时 assumed 规则保存；选参沿用真实 `available_utc`，不重写成真实捕获时间，
不读取赔率表。韩职选 90 天、澳超选 365 天，均 `p2_ready=false`。
本归档无未完赛的两联赛 JC 目标；验收在独立副本按已有赛前冻结证据恢复两场目标状态，
保留比分和可知时间，执行实际每日入口。该结果仅是明确标注的离线历史流程回放；
合并后未来场次的真实冻结与记分板验收仍由审查者执行。

### T20 欧罗巴与欧协联访问实测（北京时间 2026-11-03）

`/leagues?id=3` 确认为 UEFA Europa League（欧罗巴），`id=848` 确认为 UEFA Europa Conference League（欧协联）；
两项元数据当前季均为 2026。以下为付费前的历史实测；当前权限见下方 T22 表。逐年读取 fixtures 后，只有 2022–2024 整季可读；2021、2025、2026
均是 HTTP 200 + `errors.plan`，不得当成空成功。整季响应均为一页，含资格赛，统计口径不等同正赛场数。

| ID | 2022 场数 | 2023 场数 | 2024 场数 | 2021 / 2025 / 2026 |
| --- | ---: | ---: | ---: | --- |
| 3 | 175 | 175 | 269 | errors.plan |
| 848 | 415 | 417 | 409 | errors.plan |

两次联赛元数据和十二次赛季探测共 14 次 APIF GET，均经既有 DailyQuota、reserve=10 与 6.1 秒间隔；
配额从数据分支持久状态接续，末次有效响应头剩余 91。部分响应头向上跳变，仍按既有规则记录，
不能把它解释为请求未发送或每天可额外请求。原件 SHA256、各次 UTC、权限与分页证据逐条写入
`data/api_football/leagues.json` 的 `season_probes`；裁剪样本来源和哈希见 `data/fixtures/t20/provenance.json`。

实现前匿名复读 API robots.txt：HTTP 403，提示需应用凭据，无法取得规则；没有附加 key 试探 robots。
原件 SHA256：`655336a82939309b1dee698b9e2541264ba4a22338046a8c76d9ddea4add456b`。本轮只请求授权 API 的 leagues/fixtures 端点。
日常仍用最近三个 UTC 日的全赛事 fixtures 响应，只增加 3 / 848 的本地过滤，额外请求为 0；
整季回填只由手动 backfill 触发。欧冠只使用 fdorg，APIF 配置不加入欧冠 ID 2。

### 配额和安全归档

本轮共 69 次 APIF GET，均在同一 UTC 日；本地日计数69，最后一个有效每日头为62。
有些权限拒绝无配额头，且每日头观察到向上跳变；本地请求数不等同于服务端已收费数。
实际成功响应带 `x-ratelimit-requests-limit: 100`、`x-ratelimit-requests-remaining`；
`x-ratelimit-limit: 10`、`x-ratelimit-remaining` 是分钟额度，不能用来当每日剩余。
UTC 零点重置是本地计数规则，T10 本轮没有跨午夜实测服务端重置。
后续 Claude 在 T22 审查中记录服务端于 UTC 23:00（当时巴黎零点）重置；每日响应头仍为权威值，
本地计数保持 UTC 零点重置，只会更保守，不额外释放请求额度。

每次请求前在 `data/api_football_quota.json` 持久预占，包括权限错误及网络失败；
线程锁和进程文件锁覆盖整个 GET。每日头是剩余额度的权威值；缺头则延用保守本地扣减，
T22 起本地实际发送数上限默认等于 `limit_day`，可用 `ZUCAI_APIF_DAILY_CAP` 下调；
日上限优先使用 `x-ratelimit-requests-limit`，`/status` 可提供缺失的上限，未取得二者时回退 100 并显示「回退」。
剩余缺失时按 `limit_day - used` 保守计算；已有服务端剩余额度则继续扣减，不因某次缺头而重置。
剩余 ≤ `--reserve`（默认10、范围 0 至 `limit_day-1`）停止并报错，损坏配额文件也报错。
文件只适用于使用同一持久目录的采集进程；其他机器使用同一 key 的消耗靠下一次响应头反映，不能实时共享。
不隐式重试或跟随重定向，默认间隔6.1秒。429 中止；每个后续 GET 都重新过守卫。

原始 JSON 和 sidecar 仅写 `data/raw/api-football/`，认证请求头不落盘；sidecar 仅增存合法数字的两个每日配额响应头及头部校验是否通过。复用 T09
`safe_json_for_archive`，检查原始字节、完整 UTF-8 JSON 的键和值、JSON 转义和重复键覆盖前的值。
非 JSON、截断 JSON 或 key 回显拒绝归档；即使正文不安全，合法数字配额头仍会被记录。
配额头校验仍先执行；校验失败则先保存通过安全检查的响应再报错，避免再次丢掉付费档问题的证据。
`/status` 正文与当前响应头的日上限不一致时拒绝混用计数；请求、头部处理与正文配额更新在同一把锁内完成，防止恢复已被另一请求消耗的额度。
真实裁剪 fixture 在导出前后再检查，原件/裁剪件 SHA256 写进 `data/fixtures/t10/provenance.json`。

多页时原件逐页保存并计数；所有页面齐全后生成 `assembled-fixtures`（附逐页 URL/UTC/SHA256），
以最后一页采集时刻保守作为整个集合的 captured 下界，再一次核验身份并入库，防止第一页抢占歧义链接。
后续页失败保留已下载原件，整个未完成范围不入库；更早已完成赛季保持提交。单独多页片段不得离线入库。

### T22 停用事件与付费档验证（北京时间 2026-11-03）

以下事件来自 T22 任务单和审查者的 Actions 运行记录，本次开发未发正式 key 请求：

- UTC 2026-11-02 23:01–23:10（北京时间 11-03 07:01–07:10），接口返回
  `errors.access: "Your account is suspended"`。平台给出的常见原因包括共享云 IP；
  本项目使用共享 GitHub runner 和开发云环境，任务单记录当天约 30 次，低于免费档 100 次。
  这是平台说明与任务单的判断，不能据此独立确定平台内部封禁机制。
- 所有者在北京时间 2026-11-03 开通付费订阅；按平台说明，付费会解除免费账号的此类停用。
- T20 回填 [run 41592640152](https://github.com/qw5563680/FOOTBALL/actions/runs/41592640152)
  仍失败：旧守卫只允许剩余配额 0–100，付费响应返回数千时在归档前报错。
  T22 将上限改为按响应读取，并保留安全的失败响应。

**Claude 已在 Actions 验证：当前套餐 Pro，每日上限 7500；两次 probe 的相邻 `/status` 观察均不计费。**
以下证据来自审查者的真实运行，开发环境没有向 API 发请求：

| 操作 | run ID | 数据分支提交 | 实测结果 |
| --- | --- | --- | --- |
| `apis days=3 slot=late` | [41597131650](https://github.com/qw5563680/FOOTBALL/actions/runs/41597131650) | `3f43484eab4787a521fd8b4777a7427e6c24cb48` | 3 次日期请求成功，无 plan/access 错误；limit_day=7500、remaining=7491、无回退；新增 1、链接竞彩 8、更新 2 |
| `probe leagues=3,848 seasons=2021-2026` | [41597368373](https://github.com/qw5563680/FOOTBALL/actions/runs/41597368373) | `769067c6010f6af1357ebc1a145860d7725d74ab` | 12 个赛季均可读；status 的 current 9→9，两个每日头均为 limit=7500、remaining=7491 |
| `probe leagues=98,292,188,113,103,244,119,253,169 seasons=2025,2026` | [41597683219](https://github.com/qw5563680/FOOTBALL/actions/runs/41597683219) | `8eb0cedcbb5ab39e290ac594d10c9011792f3392` | 18 个赛季均可读；status 的 current 21→21，两个每日头均为 limit=7500、remaining=7479 |

首组 status 观察 UTC 为 `2026-11-03T07:36:32.172161Z` / `07:36:38.233882Z`，两份原件 SHA256 均为
`85e68e331127f555fc7bf27318ff2820ed263eb79a5ba854ad2f0cd80ee2d138`；第二组为
`2026-11-03T07:39:17.299486Z` / `07:39:23.097367Z`，原件 SHA256 均为
`8fa8a21ab0b45ef947c18cb57b11f39560942fc605e3e2525fb6afbe78242c42`。
完整逐次证据见 [status 审计](https://github.com/qw5563680/FOOTBALL/blob/8eb0cedcbb5ab39e290ac594d10c9011792f3392/state/audit/apif_status_probes.csv)。
`data/fixtures/t22/quota_cases.json` 仍是合成测试数据；本次结论依据上述真实审计，不能用合成样本代替。

`operation=probe` 按原 6.1 秒请求间隔查询两次 `/status`，将 `plan`、`current`、`limit_day`、
两个每日响应头、UTC 和原件 SHA256 写入 `state/audit/apif_status_probes.csv`。
每次成功或失败尝试都记录 `http/outcome/reason`；无法安全归档或未收到响应时保留失败原因，HTTP/SHA 留空。
旧八列 CSV 在追加前原子补列，保留已有值与原件哈希；旧行都是成功记录，补为 `http=200/outcome=ok`。
同一 UTC 日、套餐/上限一致、正文与响应头相符时，计数不变记为 `unbilled`，增加 1 记为 `billed`；
跨日、缺头、计数冲突或其他变化记为 `unknown`，不得据此开启自动刷新。
只有持久状态 `status_free=true` 时，后续 `apis` 和 apif `backfill` 开头才自动查一次；摘要把 `/status` 请求单列。
不计费是本次相邻观测的结论，审查者仍须核对原件；共享账号的并发消耗可能让结果变成未知或计费。
套餐或上限变化会清除旧结论，等待重新 probe。本地硬上限保守计入 `/status` 的实际发送次数。

T128 回放 2026-11-06 的成功 `/status` 归档，核实 `response.subscription.end` 是带 UTC 偏移的 ISO 8601 字符串。
原件该字段为 `2026-12-03T06:51:14+00:00`，即北京时间 2026-12-03 14:51:14。程序保存已核实的到期和观察时间。
已有日常归档和 T22 审查探测的原件哈希一致，离线夹具移除了账户资料。
[真实裁剪样本](../data/fixtures/t128/README.md) · [原运行](https://github.com/qw5563680/FOOTBALL/actions/runs/42256764906)。

日常采集已用次数达到记录的服务端每日上限时，每个 UTC 日可额外尝试一次 `/status`。尝试纳入本地计数，保持请求间隔。
只有有效的状态回执才可更新恢复额度，正常采集仍按既有保留量和本地上限判断。

T138 单独处理响应头上限骤降。本地已用次数达到响应头新上限时，立即用 `/status` 复核，保持原请求间隔。
只有有效回执给出的上限高于本地已用次数，才按回执更新额度并继续按原规则采集。复核确认额度偏低、请求失败或回执无效时暂停接口采集。
暂停后每班开头最多复核一次，整个 UTC 日合计最多 8 次。复核照常计入本地请求数，计费仍以已有探测证据为准，缺少证据时按计费处理。
配额归档保留骤降时的每日响应头字段、复核时的套餐字段和可用的原件 SHA256，日报顶部显示暂停或恢复状态。

以下为付费后的实际权限表。30 个范围均 HTTP 200、`errors=[]`、`paging.current=1,total=1`；
数字为第一页 `results`，欧战包含资格赛，**不是入库场数或已完赛场数**。破折号表示本次未探测：

| 联赛 ID / 名称 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 / 欧罗巴 | 177 | 175 | 175 | 269 | 271 | 224 |
| 848 / 欧协联 | 423 | 415 | 417 | 409 | 409 | 366 |
| 98 / 日职 | — | — | — | — | 380 | 200 |
| 292 / 韩职 | — | — | — | — | 232 | 228 |
| 188 / 澳超 | — | — | — | — | 163 | 156 |
| 113 / 瑞超 | — | — | — | — | 242 | 240 |
| 103 / 挪超 | — | — | — | — | 242 | 240 |
| 244 / 芬超 | — | — | — | — | 179 | 179 |
| 119 / 丹超 | — | — | — | — | 193 | 132 |
| 253 / 美职 | — | — | — | — | 540 | 510 |
| 169 / 中超 | — | — | — | — | 240 | 240 |

逐次 UTC、HTTP、分页及原件 SHA256 见 [赛季权限审计](https://github.com/qw5563680/FOOTBALL/blob/8eb0cedcbb5ab39e290ac594d10c9011792f3392/state/audit/apif_season_probes.csv)。
`leagues.json` 按这 30 行更新 `season_probes`，保留 run ID 和上述数据提交；各联赛 `verified_utc`
取本次最后一条观察时间。`seasons_available` 为 3/848 的 2021–2026，以及九联赛的 2022–2026
（2022–2024 沿用 T10 已有证据，不假称本次重测）。除日职外，当季 2026 的 `current_season_accessible=true`；
日职元数据仍标 current=2027，本次未探测付费档 2027，维持 false 表示未确认，不能解读为付费后拒绝。
九联赛的 2021 同样没有付费实测，不擅自开放。离线审计副本和来源哈希见 `data/fixtures/t22/provenance.json`。

权限探测唯一入口为审查者手动 `workflow_dispatch operation=probe source=apif`。
逐赛季只查询第一页，不调用导入器；`http/errors/results/paging/raw_sha256` 保存在
`state/audit/apif_season_probes.csv`，全部原件在该 run 的 artifact，任何失败仍为 partial。
T20 已随 main `171f41a` 合入本分支；`backfill --source apif` 复用其导入与欧战身份核验，
允许范围取 `seasons_available`，默认两项欧战，也可显式选择九联赛。
这些 T22 真实验收已由 Claude 完成，run ID、数据提交与场数见
[T22 审查阶段二](reviews/2026-11-03-t22-review.md)；
欧战仍有身份隔离，因此由 T23 继续处理。
本次开发也未重新访问 robots；沿用第 6 节与 T14 的既有访问记录，真实复核留给审查者的 Actions 验证。
正式凭据只保存在 Actions Secrets，任何开发环境不得用正式 key 发请求。

### 批量逐场技术数据探测（T164-1，运行 397）

`fixtures?ids=<id1>-<id2>-…` 每次最多 20 个编号。审查者从 main 以 `operation=probe` 和
`options={"probe_kind":"fixture-batch"}` 运行，沿用 6.1 秒间隔。三次请求各返回 20 场，
每日余额连续由 5,169 减至 5,168、5,167、5,166，每次扣 1 次。60 场都含统计、事件、首发和球员四个区块，
其中 10 场的球员区块为空。扣额依据相邻同一 UTC 日、同限额的服务端剩余额度头，缺头或余量回升时无法推算。
[实测运行](https://github.com/qw5563680/FOOTBALL/actions/runs/47639144775)

对照 `1557505` 和 `1570482` 的八份单问原件。统计、阵容、球员明细和事件顺序均吻合。
事件中 11 条换人描述的编号有差异，单问按每队各自从 1 开始。原件与元数据保存在
[运行附件](https://github.com/qw5563680/FOOTBALL/actions/runs/47639144775/artifacts/15983033174)，
审计为 `state/audit/apif_fixture_batch_probes.csv`。开发沿用既有 robots 记录并断网重放。

### 技术数据端点实测（T30）

开发仅使用 `data/fixtures/t30/` 合成响应，没有请求真实 API、使用正式 key 或重新请求 robots；
沿用本节已有访问记录。Claude 已在 [PR #46 审查](https://github.com/qw5563680/FOOTBALL/pull/46#pullrequestreview-5764074861)
记录两轮真实探测，运行信息引用于下表；本次修复未自行读取真实原件，字段与权限结论以审查记录为准。

`operation=probe probe_kind=stats` 复用 T22 的安全归档、动态每日配额、reserve=10、6.1 秒间隔；
不改变 job 上限（当时 60 分钟，2026-12-14 起 `apis` 作业上限为 120 分钟，所有者 2026-12-16 批准再改为 180 分钟）。默认七桥接＋十一采集＋欧冠 2 的 19 个 ID，年份 `2022,2024,2026`。
每个 ID 一次 `/leagues?id=` 保存逐年 coverage（七桥接同时刷新，不能把既有 true 当作统计有值）；
除欧冠 2 外每联赛季取 fixtures 首页、injuries 首页；每个样本依次请求
`fixtures/statistics`、`fixtures/events`、`fixtures/lineups`、`fixtures/players`。
端点是待验证候选；必须核对响应 `get`、请求参数回显、results 与列表、首页分页，错误保留原件，
不自动尝试别的端点，不请求赔率/预测。即使 metadata coverage=false，仍用小样本观察记录实际结果。

抽样先覆盖 FT、AET/PEN、PST/CANC 三组；每组内先选 jc 行 `counterpart_id` 关联的 apif 比赛，
再选普通 apif 来源等库内已知 ID，最后选未知 ID，同档按 ID 稳定排序；再补足同组剩余样本，
按 per_scope 截断。不抽进行中/未开始比赛，不按队名匹配，也不由 ID 大小推断比赛阶段。
这修复了小 ID 资格赛遮住已有竞彩关联联赛阶段样本的问题；无 jc 关联的历史季仍可能只抽到资格赛。
整轮首次 FT statistics 成功后最多加测一次候选 `half=true`；单列参数、原件与字段，`period_basis=unknown`，
由审查者核实是否被接受且真正含半场统计。其他样本的 FT/AET 仅标开球记录的完赛状态，
**不证明统计是 90 分钟还是含加时，更不能将 AET 数据用于 90 分钟模型**。

按所有者对 PR #46 的修复要求，CLI 与工作流默认 per_scope=1，完整范围最坏为
19＋54×(1＋1×4＋1)＋1＝344 次。显式 per_scope=2 的完整范围仍为 560 次，
会在恢复归档、写状态和发送请求前拒绝；两项欧战单季 per_scope=2 为 23 次。
预算含元数据、赛程、逐场端点、伤停和半场候选；不另查 status，不追分页，不自动重试。

CSV `state/audit/apif_stats_probes.csv` 逐请求保存 run_id、UTC、联赛/季/fixture、已知 match_id、
状态、endpoint/parameters/response_get、HTTP/errors/results/paging、coverage、响应叶字段路径、
statistics type 列表、expected_goals 出现/非空两个标志、null/空字符串字段计数、period_basis、SHA256、
耗时（含限速等待与归档）、本项实际请求数、剩余配额、outcome/reason。数值 0 和字符串 "0" 不是缺失；
expected_goals 未出现不补造。空事件/伤停不能据此判为无权限；HTTP 200 errors 非空一定失败。
有效响应还需通过对应端点的记录结构检查；只有球队信息而没有阵容/球员统计，记为空数据。
伤停正文的联赛与赛季必须匹配请求。无法抽到比赛时，四个逐场端点各写零请求 skipped 行，
注明赛程首页失败/为空或无合适状态；不补造 HTTP/原件哈希，整轮记 partial。
去重键为 run_id、联赛、季、fixture、端点、参数、原件哈希、outcome、reason；相同观察重复追加不改字节，
不同 run/原件/失败原因继续保留。网络或归档失败没有完整原件时 SHA 留空，实际发送仍计入配额；
配额触底停止整轮并保留 partial。其他请求失败继续下一项，原件归档失败不会记成功。
安全 sidecar 仅保存数字每日/分钟配额头，不保存认证头；原件在 data/raw/api-football 下随 artifact 保留。

Actions 按赛事×季×端点汇总抽样数、有效响应数、有效率、空响应数、空字段数、请求数和剩余额度。
有效率＝有效响应数 / 实际请求数（包括网络失败；未请求显示 —），不作为全季覆盖率。
有效只表示本次结构通过且有内容，不代表字段准确、全季可用或模型效果；联赛元数据不作为抽样覆盖证明。

| run ID / 日期 | 数据提交 / artifact | 实际请求 / 剩余配额 | 范围 / 抽样规则 | 结论 |
| --- | --- | --- | --- | --- |
| [41779592141](https://github.com/qw5563680/FOOTBALL/actions/runs/41779592141) / 2026-11-04 | `53288de` | 344 / 7163 | 19 联赛、2022/2024/2026、per_scope=1 | 据审查评论：54 联赛季×5端点有响应；欧战仅抽到资格赛 |
| [41783408987](https://github.com/qw5563680/FOOTBALL/actions/runs/41783408987) / 2026-11-04 | `9e85252` | 31 / 7122 | 3,848、2024、per_scope=3 | 据审查评论：补到 PEN/AET；仍需补查欧战联赛阶段 |

| 联赛 / 赛季 | 端点 / 响应 get | 样本数 / 有效数 / 空响应数 | 字段 / xG / 空值 | FT/AET/半场口径 | 原件 SHA256 | 结论 |
| --- | --- | --- | --- | --- | --- | --- |
| 待填写 | 待填写 | 待填写 | 待填写 | 待填写 | 待填写 | 未验证 |

真实验收由 Claude 触发：原件齐全、≥18 联赛季×5端点、请求≤500，并核对账户当日其他消耗后剩余≥6900；
上述两轮使用修复前的抽样规则，jc 关联优先的修复仍待 Claude 补测欧战联赛阶段。
“剩余≥6900”是实测验收值，不会伪造为每次运行的保证。结果回填本节后再作为 T31 字段字典依据。

#### 审查者回填：三轮真实探测结果（2026-11-04，run 41779592141 / 41783408987 / 41785683100，共 398 次请求）

| 项目 | 实测 |
| --- | --- |
| 配额响应头 | `x-ratelimit-limit: 300`（每分钟）、`x-ratelimit-requests-limit: 7500`（每日，Pro） |
| `/leagues?id=` coverage | 12 个采集联赛与欧冠：events / lineups / statistics_fixtures 全 true；statistics_players 芬超 2022/2024 false；injuries 日职、韩职、中超、欧协联 false，澳超 2022 false |
| `fixtures/statistics` | 固定 16 类（Shots on/off Goal、Total/Blocked Shots、Shots inside/outsidebox、Fouls、Corner Kicks、Offsides、Ball Possession `"60%"`、Yellow/Red Cards、Goalkeeper Saves、Total passes、Passes accurate、Passes % `"85%"`），偶见 `Free Kicks`；`expected_goals` / `goals_prevented` 为字符串（`"0.96"`）。**xG 自 2024 季起出现，2022 季 19 个联赛全部没有**；2024 季丹超、澳超、2026 季韩职样本为 null |
| `fixtures/statistics?half=true` | 两次实测：资格赛样本 results 0；联赛阶段样本（fixture 1636207）除 `statistics` 外另返回 `statistics_1h`、`statistics_2h` 两组，上下半场相加等于全场（AC 米兰角球 4＋6＝10）。**半场统计在该样本上可得**；其他联赛与历史赛季未实测。2026-11-18 更正：原结论「参数被忽略，半场统计不可得」只比较了 `statistics` 一组，是审查者的错误，见 `docs/reviews/2026-11-18-t47-t49-review.md` |
| `fixtures/events` | 54/54 联赛季 + 欧战联赛阶段有数据：`time.elapsed/extra`、`type`（Goal / Card / subst / Var）、`detail`、team、player、assist |
| `fixtures/lineups` | 全部有数据：formation、coach、startXI / substitutes（player.id/name/number/pos/grid）；赛后抓取不证明赛前已知 |
| `fixtures/players` | 国内 15 联赛有（games.minutes/rating/position、shots、passes、tackles、duels、dribbles、fouls、cards、penalty）；欧罗巴 / 欧协联**联赛阶段有、资格赛没有**；芬超 2022/2024、韩职 2024 为空 |
| `injuries?league&season` | 每季一页 200–6000 条，`player.type`（Missing Fixture / Questionable）、`player.reason`、`fixture.id/date`、team；日职、韩职、中超、葡超、欧协联三季为空 |
| 欧战资格赛 | statistics 为空或仅牌数、players 为空；联赛阶段完整（欧罗巴 AC米兰–本菲卡 xG 0.96 / 0.64） |
| 欧冠（apif 联赛 2） | 本任务只读元数据（coverage 全 true），联赛阶段未探测 |

原件：artifact `apis-source-41779592141-1`（715 文件，SHA256 `b517cd58…`）、`apis-source-41783408987-1`、`apis-source-41785683100-1`（SHA256 `db30d08f…`）；审计 `state/audit/apif_stats_probes.csv`。审查记录 `docs/reviews/2026-11-04-t30-review.md`。

#### 审查者回填：半场统计覆盖范围（T75 第一段，2026-11-18，所有者批准上限 250 次，另批准补测 2023 赛季 40 次）

`fixtures/statistics?fixture=<id>&half=true` 的覆盖范围探测。34 次 Actions 运行（`operation=probe`、`probe_kind=stats`、
每次 1 个联赛 1 个赛季 1 场已完赛比赛），实际请求 267 次（首轮 227 次，补测 2023 赛季 40 次），探测后剩余日配额 7,214。只探测，技术数据未入库；
逐次审计行在数据分支 `state/audit/apif_stats_probes.csv`，原始响应在各运行的 artifact `apis-source-<run>-1`。

| 赛季 | 联赛（API ID） | 带 `half=true` 的结果 |
| --- | --- | --- |
| 2026 | 英超 39、法甲 61、德甲 78、意甲 135、西甲 140、荷甲 88、葡超 94、欧罗巴 3、欧协联 848、日职 98、挪超 103、瑞超 113、丹超 119、中超 169、澳超 188、芬超 244、美职 253、韩职 292 | 18 个联赛各 1 场，全部返回 `statistics_1h` 与 `statistics_2h` |
| 2024 | 英超 39、西甲 140、德甲 78、日职 98、美职 253 | 5 个联赛各 1 场，全部返回上下半场两组 |
| 2023 | 英超 39、西甲 140、德甲 78、日职 98、美职 253 | 5 个联赛各 1 场，全部 `results 0`（同一场不带参数时全场统计正常返回） |
| 2022 | 英超 39、西甲 140、德甲 78、日职 98、美职 253 | 5 个联赛各 1 场，全部 `results 0`（同上） |

- **结论**：2024 与 2026 赛季的抽样全部可得；2022 与 2023 赛季的抽样全部不可得。抽样显示半场统计自 2024 赛季起出现
  （与 xG 自 2024 赛季起出现一致）；2025 赛季未测。
  每个联赛赛季只抽 1 场，不能据此断言该联赛赛季的每一场都有。欧罗巴与欧协联抽到的是联赛阶段比赛，资格赛未重测
  （2026-11-04 的资格赛样本为 `results 0`）。英冠 40、法乙 62、巴甲 71、欧冠 2 不在探测程序允许的联赛内，未测。
- **半场内有哪些项**（取 3 份原始响应逐项核对：英超 2026 fixture 1557367、芬超 2026 fixture 1638117、英超 2024 fixture 1208021）：
  上下半场两组的统计项与全场相同（17 或 18 类）。射门、射正、角球、越位、扑救、传球、黄牌等计数项上下半场相加等于全场
  （英超两场各 12 项、芬超 15 项，无不符）。`expected_goals` 分半场给出且相加等于全场（如 1.32＋0.56＝1.88）。
  控球率与传球成功率各半场单独给百分比。**英超两场的 `Fouls` 半场值为空而全场有值，`goals_prevented` 只有全场值**；
  芬超该场没有这两个缺口。其余 26 份带半场的响应只核对了是否含两组，未逐项核对。
- **配额**：带 `half=true` 的请求与普通请求一样计 1 次。
- 丹超第一次运行（run 44394115317）赛程请求网络失败、未抽到样本，只耗 3 次请求；重试（run 44403091821）成功。
- 同一时段有其他会话与定时任务使用同一工作流，探测逐个串行触发，未取消任何排队运行。

**T20 范围修订（所有者 2026-11-04 批准）**：允许向 API-Football 请求欧冠（联赛 ID 2）的 `/fixtures?league&season`，**仅用于建立技术数据关联索引**（apif fixture ID ↔ 库内 fdorg / jc `match_id`），不导入赛程、不导入比分、不改 fdorg 优先级；索引规则与其他联赛一致（T31）。

以上三轮结论原样引用 PR #49 所在 `claude/clever-ride-vu4wzz` 分支的审查者回填，
作为 T31 定稿依据；覆盖上方旧模板中「尚待联赛阶段补测」的历史状态。T31 开发未请求真实 API、
未读取正式 key、未重新请求 robots，也未把合成 fixtures 当作实测结果。

### T31 技术数据字段字典（2026-11-04 定稿）

| apif statistics.type | 规范 stat_key | 单位 | fd 对应列（主 / 客） |
| --- | --- | --- | --- |
| Shots on Goal | shots_on_target | count | HST / AST |
| Shots off Goal | shots_off_target | count | — |
| Total Shots | shots | count | HS / AS |
| Blocked Shots | shots_blocked | count | — |
| Shots insidebox | shots_inside_box | count | — |
| Shots outsidebox | shots_outside_box | count | — |
| Fouls | fouls | count | HF / AF |
| Corner Kicks | corners | count | HC / AC |
| Offsides | offsides | count | HO / AO |
| Ball Possession | possession | % | — |
| Yellow Cards | yellow_cards | count | HY / AY |
| Red Cards | red_cards | count | HR / AR |
| Goalkeeper Saves | saves | count | — |
| Total passes | passes | count | — |
| Passes accurate | passes_accurate | count | — |
| Passes % | pass_accuracy | % | — |
| expected_goals | expected_goals | goals | — |
| goals_prevented | goals_prevented | goals（可为负） | — |
| Free Kicks（可选） | free_kicks | count | — |
| 无同义映射 | free_kicks_conceded | count | HFKC / AFKC |

只解析 fd 九主联赛季文件 E0/E1/SP1/I1/D1/F1/F2/N1/P1；国别合并文件不解析。
HFKC/AFKC 不能填进 fouls 或 Free Kicks。fd 缺列记 `column_absent`，空串记 `empty`；
apif 明确 null 记 `null`、缺项记 `not_provided`、非法数值记 `invalid_value`。
xG 缺值统一为 `not_provided`，2024 季之前为 `not_provided_before_2024`，不补 0。
原始数值或字符串完整保存在 raw_value；`"60%" → 60.0`，`"0.96" → 0.96`，`"0" → 0.0`。
未知 statistics.type 保留在哈希指向的原件中，不擅自赋予规范含义。

FT 的 period_basis 为 `90`；AET/PEN 为 `incl_extra_time`，同时 `extra_time_included=true`、
`eligible_90=false`；其他状态为 unknown，不进入 90 分钟特征。没有半场列，也不请求 half 参数。
这里的 FT 标记遵从所有者定稿规则，不声称统计端点自身返回了分段口径。

events 保存 type/detail、time.elapsed/extra、team/player/assist 原文；规范值另外给 elapsed+extra，
elapsed 未知则总时间未知，不把未知补成 0。lineups 保存 formation/coach/startXI/substitutes 和球员
id/name/number/pos/grid，规范 role 为 team/start/bench；captured_before_kickoff 严格按原件抓取时间 < 开球判断。
players 以 role=player_stats 保存完整原文和规范 JSON，单列 games.minutes/rating/position，数字字符串转数值；
不推断未提供的出场时间、射门或抢断定义。没有球员原文的空响应只记审计。

所有技术数据在 T31 导入均为 `backfilled`，available_utc 留 null；不借用结果可知时间，
赛后抓取的阵容不宣称赛前已知。原件与 sidecar 的 URL、HTTP、SHA256、抓取 UTC 均须核验；
原件缺失拒绝入库，HTTP 200 但 errors 非空拒绝并记审计。

T34a（2026-11-05，离线实现）：日常新增行在库内比赛 finished 且捕获时间严格晚于开球+2h时，
改记 `captured / available_utc=captured_utc`；backfill、已有记录不改。预开球阵容不满足该条件仍不进入
本轮技术强度模型。周一early只复用已下载的九主联赛fd CSV保存统计，不新增CSV/API请求；已被竞彩吸收的
fd比赛只能沿唯一既有counterpart精确关联保存，不能用名字补绑定。新null不填0，旧历史继承值不算本次捕获。
所有者采纳 PR #68 建议修 1：目标 strict 以真实捕获时刻为可知时刻，backfilled 行在
captured_utc 严格早于特征截点时可用，effective_available_utc=captured_utc；原 backfilled 标记与
captured/available 保留，不改写库中历史行。captured 行仍要求捕获/可知时间都早于截点；历史开球+3h边界不变。
训练特征单独用 backfill_replay（开球+3h 假设），标签仍须 kickoff < available_utc < 拟合截点；
训练与目标证据分别标 training_availability_mode=backfill_replay、target_availability_mode=strict_capture_time。
理由是回填已经被真实抓到，对之后的预测确实已知；T33 的历史截点早于回填捕获时间，仍拒绝，原回放协议与结果不变。
覆盖率captured仍只数存储中的captured行版本，不把可用于目标预测的backfilled行改计为captured，非场数。
本任务无新的真实HTTP/robots权限核验；请求端点、路径和频率沿本节已记录的T30/T32结论，
开发环境没有读取正式key或触发Actions。真实captured覆盖与连续前瞻结果由审查者后续回填。

T107 用 #328 的 FD 原件重放时发现，留档的 HTTP 302 空响应排在 HTTP 200 CSV 之前，旧每日入库因此提前退出。
新版保留跳转原件，复用同班通过 URL、状态、SHA 与 sidecar 校验的最终文件，沿用文件的真实采集 UTC。
API-Football 则按已关联完赛比赛分班补取，旧班缺口在后续班次继续排队，每班上限仍为 300 次。
身份和终场状态需由现有归档证据确认。数据来源、统计口径和实验特征截点沿用本节约定。
[离线复现与三个周末逐场缺口](../reports/t107-stats-collection/README.md)。

T32 使用 `data/api_football/stats_coverage.json` 的初始 unsupported 规则：players 对 3/848 **资格赛**、
芬超 244 的 2022/2024、韩职 292 的 2024；injuries 对 98/292/169/94/848。这些是探测空响应的
调度依据，不是永久权限结论；不排除 3/848 联赛阶段的 players。T31 没有实现 injuries 入库。
欧冠 2 的配置只开放 index_only，不宣称任何赛季 fixtures 权限已核实，普通比赛采集与回填仍排除。
`stats link --fetch` 仅允许审查者在 Actions 手动对七桥接＋2 请求一页 fixtures，不导入比赛；
原件回放 `--raw-file` 不发请求。以上为 T31 边界；T32 技术通道的间隔、任务时长与增量如下，普通采集请求不变。

### T48 既有 fd 原件的统计附着

T48（2026-11-07，既有归档离线修复）：历史 fd 统计可复用已核验 jc→fd counterpart；
另一来源已占用 counterpart 或为空时，用正式 fd 别名、同联赛/同向主客规范ID、三小时窗口和
双向唯一证据建立独立 `fd_stats_links`，不覆盖 fdorg 关系，不作相似名绑定。只读已保存
CSV及sidecar，不新增体育HTTP、robots、权限或配额结论。旧原件的 captured_utc、SHA和
backfilled/null available 保持原样；旧冻结预测与账户不回写。原件重放入口不依赖 ok 游标。

### T38 伤停字段、捕获时间与空接口边界

复用 `injuries?league&season` 已有单页请求，不新增采集源、路径、频率或配额。正式 key 只在 Actions；
本次实现不请求体育 API 或 robots，沿用本节已归档的 T30/T32 权限与 robots 结论。开发时只回放已经归档的原件，
不是一次新的线上权限实测。历史 11 联赛×2022–2025 约44次请求已由所有者批准，合入后由 Claude 执行。

| 原字段 | 存储与解释 |
| --- | --- |
| league.id / season | 对照请求范围与现有赛事配置，league / provider_season |
| fixture.id / date | provider_fixture_id / fixture_kickoff_utc；无有效日期拒绝并审计，不猜开球 |
| team.id | provider_team_id；T181 沿已核验的索引或已入库的直连比赛校验 match_id / team_id / side，未关联留 NULL |
| player.id / name | player_id / player_name；没有 ID 不按名字补绑定，名字或原因缺失保留 NULL |
| player.type | injury_type 原文，Missing Fixture / Questionable 分别计缺阵/存疑；未知类型保留并审计，不塞进已知类别 |
| player.reason | 原文 reason，未知不推断伤势严重程度或影响权重 |
| sidecar fetched_at_utc / sha256 | 真实 captured_utc、UTC captured_day、raw_sha256，另保留 raw_location/parser_version/version 与完整 raw_value |

日常原件中只有 fixture.date 严格晚于 capture 的行标 captured，available=capture，captured_before_kickoff=true；
相等或已开球条目为 backfilled/NULL。历史入口一律 backfilled，即使条目日期在未来。
存储标记不等于永远不能使用：目标 strict 与 T34a 一致，以真实 capture 作为回填行的有效可知时间，
capture<截点才用，并保留原标记。训练 backfill_replay 另列“历史名单赛前已知”的假设，不改库中 available 或 T33 历史结论。
同一条目按内容变化版本化；未变只延长 last_captured_utc，首次捕获及原件来源保留。
每页完整捕获回执压缩上 Release；git CSV 只存每页计数、定位哈希和大小，无索引联赛不追加逐条未关联审计。
空页、没有本场名单、缺上一场首发均为 null，不能当作0名伤员或0名主力缺阵。

任务单限定的有数据范围为英超、西甲、意甲、德甲、法甲、荷甲、丹超、瑞超、挪超、美职、澳超；
日职、韩职、中超、葡超、欧冠/欧罗巴/欧协联的空接口事实按既有探测/任务单记录，不把它推广为永久权限保证。
覆盖率单列 captured/backfilled 存储版本数、已关联数和关联率；原件行数、去重后行数与有效特征场数是不同数字。
新增只读解析与实验不代表伤停已经用于正式预测。连续7天捕获覆盖和44次历史回填实测由 Claude 后续回填。
实验协议 v2 同时报告 strict 与 backfill_replay 目标表，后者显式假设最近归档名单赛前已知，不能混为严格赛前证据；主候选仅用缺阵人数差，首发交集作为有阵容子集附加分析。

#### T181 赛程编号补齐

现有 `fixtures?league&season` 请求仅在日报后补采中覆盖经批准的伤停对照缺口。美职 `253`、瑞超 `113`、
挪超 `103` 的 2022 至 2026 赛季，以及欧罗巴 `3` 的 2026 赛季，合计最多 16 个赛季范围的一次成功请求。
实际请求只在有尚未尝试对照的未挂伤停时加入队列，失败重试遵循补采规则。端点与季页权限沿用既有
Pro 实测（美职、瑞超、挪超运行 `41597683219`，欧罗巴运行 `41597368373`）。接口季页只提供比赛编号和身份原件，
球队仍须有正式编号证据，赛果入口与赛果可知时间规矩保持原有行为。

### T32 技术数据调度、配额与覆盖率（离线实现；2026-11-04 首批真实验收见下表）

本轮只使用离线 fixtures 和合成 Release transport，没有真实 API/CSV/status/robots 请求、
没有读取正式 key，也没有触发 Actions。robots 沿用本节 T30/T14 的既有证据；未新增访问结论。
所有者于 2026-11-04 批准技术通道最小间隔 1.0 秒、分钟 remaining ≤ 20 等下一分钟、429 停批，
普通赛程与 status 仍为 6.1 秒。以下请求数为调度规则或预算估计，不是已测覆盖率：

| 范围 / 端点 | 请求 / 单位与限制 | 离线合成证据 | 真实验收 |
| --- | --- | --- | --- |
| index | 七桥接 39/140/135/78/61/88/94＋欧冠 2，自 2022 起每联赛季 fixtures 一页；约 40 次量级 | 范围、已有比赛链接、页游标；不导入赛程比分 | 待 Claude Actions 首批 index |
| fd | E0/E1/SP1/I1/D1/F1/F2/N1/P1 九主联赛季文件，免费无 key；页/文件计量 | 离线原件回放、已有 fd 比赛附着；不解析国别/赔率 | 待 Claude 首批 fd |
| statistics → events → lineups → players | 按已链接比赛逐场，约 22,075 × 4 ≈ 88,400 次；xG 自 2024 季起 | 离线游标、空值、失败/unsupported 分类 | 待 Claude 英超 2025 statistics |
| injuries | 仅英超、西甲、意甲、德甲、法甲、荷甲、丹超、瑞超、挪超、美职、澳超 11 联赛 | 允许范围、原件归档和游标；不虚构球员数据 | 待 Claude |
| 历史批次 | 单 run ≤ 7000，reserve 10＋日常预留 300；timeout 300 分钟 | 触底停批和可续跑路径 | 待 Claude 配额与重复运行验收 |
| 晚班 daily | ≤ 300；复用普通采集 fixtures 页，普通日期/status 请求数不增加 | 昨日完赛、在售 60–30 分钟阵容窗口、错过窗口记录 | 待 Claude 连续两天摘要 |

空响应最多首抓＋2 次补抓，相邻至少 7 天；unsupported 不重试，网络失败计配额且本轮不补发。
HTTP 200 + errors 判失败，不将错误正文当成功数据。字段 null 保留 null，missing_reason 明示，
red_cards 等不补 0；T33 可另从 events 推导但本任务不修改模型输入。

覆盖率快照 `state/stats_coverage.json` 与其 SHA256 随数据分支保存，按赛事×供应商赛季×端点×阶段
列应取/已取/有效/空值/失败/未支持，另外保留 requests/null_fields/missed。逐场端点只以已链接比赛作分母；
index/fd 分别以页/文件计量，不能与逐场计数相加计算百分比。摘要异常节照录六项冻结数字、观测 UTC 和源链接。
T32 后续修正：成功解析并完成拒绝审计的 index 页 / fd 文件记 ok，`rejected_rows` 单独计数，不再冒充失败页/文件；
下表是修正前真实运行的原始记录，不重写其历史数字。新口径及第四批别名的真实覆盖率待 Claude 在 Actions 验证。

| 当前总体覆盖率 | 应取 | 已取 | 有效 | 空值 | 失败 | 未支持 | 证据性质 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 索引 index（7 桥接＋欧冠 2 × 2022–2026，run 41839748435） | 40 页 | 40 | 9,779 场关联 | — | 拒绝 3,425 场（候选不全 1,916 / 身份临时 1,469 / 多对一 16 / 同窗冲突 10） | 0 | 真实（审查者 2026-11-04 Actions，剩余日额度 7,019） |
| 索引 index 重跑（PR #58 合入后，run 41856263820） | 36 页（4 页已 ok 跳过） | 36 | 10,724 场关联（英超 2022–2025 各 380、法甲 2022 380） | — | 拒绝行 2,466（单列，不计失败） | 0 | 真实；10 组 fd 分裂身份合并执行（1,116 场、6,192 行重定向）；剩余额度 6,712 |
| fd 九主联赛 × 2022–2026（run 41841959728） | 45 文件 | 45 | 217,008 行 | 0 | 442 行（2026/27 当季库内未导入场次） | 0 | 真实（0 次 API 请求，45 个分片 4.08 MB 入 Release） |
| statistics 英超 2025（run 41845338676 + 补抓 41859114220） | 380 场（全季） | 380 | 380（13,680 行） | 0 | 0 | 0 | 真实；首批 272 场，第四批别名与合并后补抓 108 场；null 字段 754（xG 等按口径保留 null）；剩余额度 6,597 |
| 同范围重跑（run 41847153226） | 272 | 0 新请求 | 0 新增 | — | — | — | 真实；分片与配额不变 |
| 生产全范围（events / lineups / players / injuries、其余联赛季） | 未实测 | 未实测 | 未实测 | 未实测 | 未实测 | 未实测 | 待后续 stats-backfill 批次 |
| 摘要测试：英超 2025 statistics | 380 | 379 | 371 | 8 | 1 | 0 | 仅 `data/fixtures/t32/digest_coverage.json` 合成冻结数字，非真实覆盖 |

真实完成门槛仍为英超 2025/26 statistics ≥95%、余额保留日常额度、中断续跑无重复、相同范围第二批 0 请求、
连续两日日常摘要有覆盖行。未验收前不声称已达标；本节后续由 Claude 据 Actions 原件回填。

默认 feeds 改为 index-only；三个技术行表按联赛×供应商赛季压缩 JSONL.zst，基名
`stats-rows-<league>-<season>` 加内容哈希后缀，和 `stats-raw-<run_id>.zip` 原件共同放月度 Release
`stats-raw-YYYYMM` 或按 T166 选定的序号库，分别有 `SHA256SUMS-<run_id>` 与 `SHA256SUMS-raw-<run_id>`。
manifest 记录 tag/文件名/哈希/大小/分片行数；分支仅保存索引、游标、覆盖率、审计和哈希清单。
先验证 Release 再提交数据库；归档失败批次回滚但请求扣费不回滚。手动 collector 失败后仍发布
quota-only 状态和错误记录，使下一次 runner 延续实际已扣额度；无变更启动失败不产生提交，取消/未执行不发布。
artifact 副本保留 90 天。
`zucai stats restore-rows --db data/zucai.db --archive ../cloud-data --release stats-raw-202611`
按清单校验下载，也接受 `--release stats-raw-202612-2`；省略 release 装回清单中的全部月份及序号库。
行表只在装回后逐行校验，日常预测无需下载。

所有者已批准的 45 个七桥接 apif ID 按原 PR #49 证据使用，7 个无证据 ID 仍 proposed。
Den Haag → 海牙 保留 PR #49 的批准；[PR #56 审批评论](https://github.com/qw5563680/FOOTBALL/pull/56#issuecomment-6633553662)
追加 10 组 fd 精确名称合并与第四批 9 个 apif ID。第三批 5 个已有条目更正中文规范名并保留旧审批链接；
评论 C 的 Metz 112 与 B 重复，原正式文件无此条目，按第四批新增。8 个暂不批准 ID 不写入正式文件。
合并只按正式所有者批准清单及既有前置检查执行，不推断名字；本次无真实接口请求，离线样本不代表生产覆盖率。
模型、特征、参数、赛果可知时钟及冻结预测均不变。

### T143-1 开球前的官方首发

主干 Actions 的 Football pregame lineups 单独向 API-Football 请求 `GET /fixtures/lineups?fixture=<已核验比赛编号>`。
使用原来的接口账号、分钟限速、日额度保护和赛事范围。竞彩跨销售日查当下已采到的目录，曾有 `matchStatus=Selling`、`sellStatus=1`、`retained=1` 的场次，
只要该场最新记录的 `matchStatus` 仍是 `Selling`，夜间停售或单场暂停（`sellStatus=2`）后也照问。
当期 14 场按归档的关联比赛编号核对，不拿网页的比赛编号直接请求接口，不靠队名猜测。首发流程不请求赔率，拒绝含市场字段的回答。

开球前 90 至 5 分钟（含两端）可以请求，同场相隔至少 15 分钟，最多 6 次，主客各有 11 名带编号的首发即停。
定时和手动共享北京日 300 次上限，达到上限时把首个被挡的场次记入 `limit.json` 和日志。
窗口、间隔和次数集中在 `src/zucai/pregame_lineups.py`。只保留实际收到的回答和时间，不回填过去的赛前时刻。

仓库 Releases 的 `pregame-lineups-YYYYMMDD` 按北京日分库，长期保留且不覆盖，独立于 `stats-raw-YYYYMM`。
下载 `answer-*.zip` 后先与文件名末尾的 SHA256 核对，再用包内清单的 `raw_sha256` 核对原件。
`asked_utc` 和 `minutes` 表示发问时间和当时距开球的分钟数，`captured_utc` 是收到回答的时间，入库以这个时间为准。
`home`、`away` 为能对应到球员编号的首发人数，`requested` 区分实际请求和登记后未能发出的情况。
`daily_requests` 含中断时无法排除已扣费的登记。只在有请求登记、没有完整回答时也保留登记，避免重跑超额。

离线回放使用 [T139 的挪超 1494796 原件](../data/fixtures/t139/missing-player-id/README.md)，测试用赛前时刻是构造的。
接口一般在开球前多久给全仍待核实。合并后首次手动运行和随后三天的定时采集使用同一规则，
按赛事统计首次给全时距开球的分钟数分布，以及一直未采全的场次和请求次数。

### T139 技术目录、首发原件与续采边界

T139 使用已存档的 API-Football `/leagues` 全量目录，原件路径为
`state/catalogue/43562856462-1/apif-raw.json`，SHA256 为 `173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a`。
仓库的 `data/api_football/season_coverage.json` 是登记赛事各供应商赛季的裁剪结果，本版 SHA256 为
`c9df7a7f96b023a3861b8b3f659533dd3de31596f973a61134b55d94456bcb35`。重建命令及原始证据见[覆盖表说明](../data/api_football/README.md)。
目录标志是供给声明。新增范围标「不提供」的端点记录游标并跳过请求，旧实测拒采规则仍优先。
同赛事、赛季和端点连续 10 场空响应会记为「实测为空」，避免在该季继续消耗请求。
技术采集继续沿用既有路径、robots 证据、限速与正式凭据使用规则。

开发离线重放了已归档的挪超 `1494796`（腓特烈斯塔对布兰）首发页。原件 SHA256 为
`6e7ae99502d84ea7b9e61b730b3eacedfe4b09714b348607212638e199312767`。主队替补 Chris Pondy（27 号）
的供应商编号为空，入库保留双方 37 名有编号球员及两行球队数据，审计写明这一次跳过。首发证据、赛程裁片与哈希均在
[离线夹具说明](../data/fixtures/t139/missing-player-id/README.md)。其他名单结构错误仍拒收整份响应。

预测前只请求近期数据，较早完场的技术数据由整条每日链结束后另起补采。补采与每日链共用写队列，停止条件为距下一班 20 分钟、
运行 240 分钟、日余额不足 1,000 次、每 50 次检查发现写队列需要让路，以及既有限流与配额停止条件。
日报进度根据队列与已入库数据计算。`captured` / `backfilled` 标注仍取原有依据。直连比赛保存有效原件，
单项回答缺少结束方式，批量回答按通过身份核对的 `fixture.status.short` 标记统计时段。

### T164 已完赛比赛批量补采

启用配置 `data/api_football/fixture_batch_backfill.json` 锁定运行 `47639144775`、
原裁片 SHA256 `9026c863f1efe475c38debc2fae5dc18cad0c1a19f7f25fd5c45a449a4ae5799` 和每次扣额 1。
[离线样本](../data/fixtures/t164-backfill/47639144775-1.observed.json)在探测裁片上补回同一附件的完整事件区块，
用于核对两队换人顺序。

启用后每日班和日报后的补采班按既有阶段处理。赛前首发照旧用 `fixtures/lineups?fixture=…`。
完赛比赛最多 20 个编号一组，按各赛事的当前赛季优先，其后由新到旧补至 2023；每季先联赛、再欧战和杯赛、后国家队。
从同一原件拆出球队统计、事件、赛后首发和球员统计。换人描述按各队在原事件数组中的出现顺序重编号，
再由原解析器入库。原批量响应及其 SHA256 保留，可按比赛和区块回查。已有成功游标或已归档的有效单问回执继续复用。
批量不提供半场统计时，半场原件仍沿用独立的 `fixtures/statistics?fixture=…&half=true` 路径。
已确认缺块或空块参与原有的范围熔断，并记下原件定位；比赛身份、时段或区块结构错误留作待查。
请求前依核定扣费在原配额锁内扣减，至少留 1,000 次日配额给预测，沿用原分钟限速。

### T180 直连比赛的统计时段

批量 `fixtures?ids=…` 上报每场 `fixture.status.short`，球队统计、事件、首发和球员四个单项路径均不返回这个字段。
`FT` 代表常规 90 分钟，`AET`、`PEN` 代表数据含加时，其余结束方式保留未知。同比赛同原件的四项技术行使用同一标记。
以数据提交 `3e493fe8` 的 259 个技术分片和 `451d9b6e` 的训练名单为准，旧直连行标为未知的 20,895 场中，
17,739 场有批量原件，3,156 场只有单项原件。训练名单中被该标记挡住的有 14,949 场球队统计（12,595 场有实际数值）、
20,213 场事件、18,125 场主教练和 9,841 场球员单场数据。50 个 Release 原件包中已抽核一个包的 1,000 场，
其中 `FT` 904、`AET` 41、`PEN` 55。这些数是重标前的归档核对结果。
[样本、统计口径与合并前核对要求](tasks/T180-direct-rows-real-period.md)

T187 核对同场各数据项的来源。批量原件的某项为空时，核实比赛身份和 `fixture.status.short` 后仍可标记旧单项行，
保留数值、来源和采集时间。核对失败、结束方式冲突或无法识别时保留未知并记审计。
先读进度与技术行所指的同场批量回答。单项收到过回答不代表有批量证据。
缺批量原件线索的单项沿用补采队列和额度，因连续空答停采的只取结束方式。

### T178 球员传球成功数（离线核对）

API-Football 球员统计中的 `passes.accuracy` 是传球成功次数，`passes.total` 是传球总次数。球员原件中的整数字符串按次数读取，`null` 按原样归档。模型使用 `full-v1` 时按下节的逐场规则读取空值。球队统计中的 `Passes %` 仍按百分比读取。

核对 T164-1 已归档的 1 份批量响应和 2 份 `fixtures/players` 单场响应的真实裁片。三个响应共保留 8 条球员统计，8 条都有非空的 `accuracy` 和 `total`，8/8（100%）满足 `0 ≤ accuracy ≤ total`。按比赛、球队、球员去重后是两场比赛的 4 条，批量和单场数值全部一致。4/4 满足上述范围，出场且传球总数大于 0 的是 3/3。合成测试输入未计入。 [离线裁片与原件指纹](../data/fixtures/t164-backfill/47639144775-1.observed.json) · [探测运行](https://github.com/qw5563680/FOOTBALL/actions/runs/47639144775)

英超比赛 `1557505` 的 Jair 出场 90 分钟，原件给出 `accuracy="35"`、`total=50`。如果 `35` 是百分比，50 次传球每多成功一次只会增加 2 个百分点，17 次是 34%，18 次是 36%，无法得到 35%。按成功次数读取是 35 次、成功率 70%。同一场英超比赛还有一条未出场球员的 0/0。西甲比赛 `1570482` 的两条出场记录分别是 33/36 和 24/26。 [原件附件](https://github.com/qw5563680/FOOTBALL/actions/runs/47639144775/artifacts/15983033174)

### T179 API-Football 技术统计空值的口径

以下结果来自 Claude 对数据分支 `451d9b6e` 副本的离线核对。球员样本为 10,042 场、310,504 条上过场的球员记录。 [数据提交](https://github.com/qw5563680/FOOTBALL/tree/451d9b6e) · [任务单与核对口径](tasks/T179-provider-blank-means-zero.md)

**球员数据。** 约 8,280 场在射门、射正、关键传球、抢断、拦截、封堵、过人、犯规、越位和进球等项只填正数，零次留空。这些比赛分布在 2023 至 2026 年。另有 1,114 场同类项目明写零次，都是 2026 年的比赛，开赛月份可查的均在 8 月以后。后一类的丢球、被过、造点、送点、罚丢点球和扑出点球这 6 项全场为空，其中 254 场已有点球记录，这几项仍缺。约 640 场混用两种写法，多数项目明写零次，射门总数和关键传球的零次仍留空。

`full-v1` 用预测截点前已可见的同一场双方球员记录判断，出场时间须大于 0 且不超过 120 分钟。参与判断的 27 项是射门、射正、关键传球、过人成功、被犯规、越位、抢断、拦截、封堵、对抗成功、犯规、扑救、传球总数、传球成功数、对抗总数、过人尝试、被过、黄牌、红牌、造点、送点、罚丢点球、扑出点球、进球、助攻、丢球和罚进点球。

1. 某项有球员明写 `0` 时，该场该项其余空值保留缺失。
2. 某项同时有数值和空值，且没有明写 `0` 时，把该场该项的空值读作 0。
3. 某项全场为空时，比较这场比赛在第 2 步和第 1 步判定的项目数。第 2 步项目更多时全空项读作 0，否则保留缺失。

换算为 0 的球员出场分钟计入该指标每 90 分钟值的分母。评分、门将挽救的进球按各自原口径读取。若一队出场 1–120 分钟的球员中超过 11 人标为「不是替补」，`full-v1` 视为接口未填好替补标记，按截点前可见的 11 人首发名单判定，名单内为首发，名单外为替补，缺完整名单时全队该项记缺失。若上场球员中无人标为队长，视为接口未填好队长标记，全队该项记缺失。其余情况各项保留原值。库中原值和 `legacy`（含 `t164-pre`）读法不变。扑救和扑出点球只计门将。

| 球员对账 | 原先把空当缺失 | 逐场判定后 |
| --- | --- | --- |
| 球员射正合计对球队射正 | 20,026 个球队场次中 16,563 个无法计算 | 20,016 个可算，19,839 个相等（99.1%） |
| 球员犯规合计对球队犯规 | 16,563 个无法计算 | 19,617 / 19,989 相等（98.1%） |
| 球员越位合计对球队越位 | 15,711 个无法计算 | 18,885 / 18,978 相等（99.5%） |
| 门将扑救合计对球队扑救 | 1,361 个无法计算 | 19,743 / 19,891 相等（99.3%） |
| 本队过人成功合计对对手被过 | 18,718 个无法计算 | 17,585 / 17,822 相等（98.7%），2,172 个仍无法计算 |
| 球员进球合计对实际进球 | 5,826 个无法计算 | 6,749 / 7,052 相等，301 个偏低，2 个偏高 |

球员进球不含乌龙球，任务单记录的 301 个偏低场次按此解释。罚过点球的球队场次中，511 个的「造点」合计仍为 0，另有 1,526 个记录了造点人。「送点」有 13 个场次对不上。归档未记录的造点人保留原状。

| 球员指标 | 原本有数 | 空改成 0 | 仍是没数据 |
| --- | ---: | ---: | ---: |
| 进球 | 75,576 | 234,928 | 0 |
| 射门 | 140,017 | 170,313 | 174 |
| 射正 | 109,675 | 200,697 | 132 |
| 越位 | 77,153 | 233,219 | 132 |
| 封堵 | 96,650 | 213,722 | 132 |
| 抢断 | 191,038 | 119,334 | 132 |
| 被过 | 101,407 | 175,072 | 34,025 |
| 造点 | 19,666 | 255,177 | 35,661 |
| 送点 | 20,311 | 254,702 | 35,491 |
| 丢球 | 276,611 | 0 | 33,893 |
| 罚丢点球 | 276,611 | 0 | 33,893 |
| 黄牌、红牌、罚进点球（各项） | 310,504 | 0 | 0 |

**球队数据。** `full-v1` 对 `apif` 的红牌、黄牌和越位，若 `missing_reason` 为 `"null"`，须在同一场、同一队、同一次采集原件的其他统计项里找到至少一个数，才读作 0。整次采集全空、字段未提供（`not_provided`）或其他缺失原因仍按缺失读取。`fd` 沿用原口径。

Claude 对账的 36,796 个 `apif` 球队场次里，34,088 个有统计数值，2,708 个整行为空。以下核对只统计有数值的球队场次中的空值。

| 球队指标 | 空值及明写值 | 同场对账 |
| --- | --- | --- |
| 红牌 | 23,665 个空，7,442 个明写 0，2,979 个大于 0 | 有比赛事件可核的 15,339 个空值中，15,335 个没有本队红牌事件（99.97%） |
| 黄牌 | 922 个空 | 有比赛事件可核的 590 个空值中，586 个没有本队黄牌事件（99.3%） |
| 越位 | 2,324 个空 | 有球员数据可核的 1,050 个空值中，1,036 个球员越位合计为 0（98.7%） |

原先对红牌空值使用有数行的平均数，该部分有数行里约 29% 出现红牌。其他球队统计保留缺失。球队该项为空而球员合计分别大于 0、等于 0 的场次数为射门 16、2，犯规 16、23，传球 22、23，扑救 21、116。核对的 football-data.co.uk 行中，零次均为明写，空值有 4 行。

原始采集、入库、字段和表结构沿用既有规则。回放报告列出球员 27 项及球队 3 项的「原本有数／空改成 0／仍是没数据」次数。分量表的「有数的比例」按该次拟合实际使用的记录计算，计入换算出的 0。该档整列缺失时标「没数据」，该档有数且分量绝对值小于 0.001 时标「数据说没用」。这也区分了 `fd` 档无预期进球、控球率和传球记录等缺失情况。核对时 `free_kicks_conceded` 的 27,954 行全为空。

### T23 identity-only 桥接（2026-11-03，Claude 已完成第一轮实测）

正式凭据仅由 Claude 在 Actions 使用，开发环境没有发 API、status 或 robots 请求。
robots 沿用上文记录，本轮未重新探测。真实证据：

- [probe 41612517821](https://github.com/qw5563680/FOOTBALL/actions/runs/41612517821)：
  7 次 `/leagues?id=` 全部 HTTP 200 / ok，数据提交 `d12e1ff032fd20f3a46d4c37328bdae46cada88b`。
- [identity 41612781709](https://github.com/qw5563680/FOOTBALL/actions/runs/41612781709)：
  14 次 fixtures，130 / 150 支自动核验，数据提交
  [`68c1c2bff2f16c983d97524c1a621812bd405754`](https://github.com/qw5563680/FOOTBALL/commit/68c1c2bff2f16c983d97524c1a621812bd405754)。

| ID | 规范联赛 | API 名称 / 国家 | metadata verified_utc（UTC） | 自动核验 / 两季球队数 |
| --- | --- | --- | --- | ---: |
| 39 | 英超 | Premier League / England | 2026-11-03T09:38:25.720340Z | 19 / 23 |
| 140 | 西甲 | La Liga / Spain | 2026-11-03T09:38:31.770928Z | 20 / 23 |
| 135 | 意甲 | Serie A / Italy | 2026-11-03T09:38:37.915228Z | 20 / 23 |
| 78 | 德甲 | Bundesliga / Germany | 2026-11-03T09:38:43.961523Z | 18 / 21 |
| 61 | 法甲 | Ligue 1 / France | 2026-11-03T09:38:50.063059Z | 18 / 18 |
| 88 | 荷甲 | Eredivisie / Netherlands | 2026-11-03T09:38:56.161772Z | 18 / 21 |
| 94 | 葡超 | Primeira Liga / Portugal | 2026-11-03T09:39:02.265570Z | 17 / 21 |

七个条目的 `verification_status=verified`，`verified_utc` 原样取
[`apif_league_probes.csv`](https://github.com/qw5563680/FOOTBALL/blob/68c1c2bff2f16c983d97524c1a621812bd405754/state/audit/apif_league_probes.csv)
对应行的 `observed_utc`，配置保留 probe run/提交/原件哈希。元数据均列 2010–2026，
不据此开放导入：仍为 `identity_only=true`、`seasons_available=[]`，`identity_seasons` 默认
仍是 2025、2026，历史赛季（2021–2024）仅在显式给出时请求；不进入日采集、backfill 或直接 fetch 导入。

[`state/alias_candidates/apif.json`](https://github.com/qw5563680/FOOTBALL/blob/68c1c2bff2f16c983d97524c1a621812bd405754/state/alias_candidates/apif.json)
七联赛的 130 条 `auto_verified` 已按中文联赛键原样复制进正式别名，所有 evidence 字段保留。
审计副本及逐联赛内容哈希见 `data/fixtures/t23/apif_league_probes.csv` 与 `stage1_provenance.json`。
葡超实际 17 支未达到任务单逐联赛至少 18 支的目标；审批和回填验收尚未完成，不能宣称全部验收通过。

**Brighton 51 / Nacional 225 未核验原因（对 68c1c2b 的只读离线定位）。**
两队并非名称格式不一致，而是 T08 正式 fd 别名表根本没有相应条目。数据库仍分别使用原名
`Brighton`（team 480）和 `Nacional`（team 503），共有 192 / 73 条 fd 比赛（全历史口径）。
这些行不能通过 `read_counterparts` 的“双方都具备已核验中文名”条件。例如
`fd:E0:20260830:chelsea:brighton`、`fd:P1:20260919:nacional:famalicao` 均被排除。

APIF 两季分别有 38+38 / 34+34 场；竞彩同窗参考分别有 29 / 5 个，
但同窗不是同队证据。两联赛当前 jc 的所有中文球队名都已属于其他已核验 APIF ID；
在完整对照图收敛后，两队虽各有 124 / 68 条时间邻近边，兼容边均为 0，没有可证明的主客对应。
因此保留 `proposed` 是正确结果，不能按英文名称猜中文、放宽图规则或把参考列当作绑定。
后续审批清单应包含这两队；另外 18 支未核验球队全部只有 2025 季出场，标「仅 2025 季」供所有者判断。
本次不补写未经核验的 T08 别名，不替所有者批准这 20 支球队。

由审查者运行 `operation=probe probe_kind=leagues`，默认一次请求一个候选 ID，共 7 次
`/leagues?id=`，沿用安全归档、6.1 秒间隔和 reserve=10。返回 ID、名称、国家及 League 类型须全部
与候选配置相符；分页、数量或 API 错误都记失败。逐次 UTC、HTTP、原件 SHA256 和结论写
`state/audit/apif_league_probes.csv`，原件在 artifact。元数据年份不作为付费读取权限证明。

有成功 metadata 审计后，`operation=identity` 默认七联赛各取 2025/2026 两季，最多 **14 次 fixtures**；
不另查 status，不追分页。响应必须完整单页且无解析拒绝，才参与同联赛主客方向图。
对照只用已有 jc 与 T08 已核验时区和中文规范名的 fd；同场 jc/fd 已知对照优先保留 jc。
不依赖球队名字相似度，不使用比分或赔率挑选身份。输出候选和身份审计，不导入任何比赛、球队或赛果。

候选证据含来源比赛 ID、对方比赛 ID、UTC 差、整季原件 SHA256、元数据 SHA256、fd 配置 SHA256；
写入 `state/alias_candidates/apif.json` 和 `state/audit/apif_identity.csv`。
本轮已仅复制真实 `auto_verified` 条目到正式文件，保留证据交 Claude 再审查。
欧战继续按同一 APIF 数字球队 ID 桥接正式条目，待审候选不生效。
输出前跨联赛检查同源 ID 的规范名；出现冲突时撤回整轮新候选并报告 partial，不发布矛盾身份。
无法核验的球队由只读 `zucai aliases proposals` 输出审批清单；jc 候选中文名仅作未核验参考，
国家或赛季字段缺失时明确说明，建议规范名留空。新批准条目必须记录批准人、UTC 时间和 PR 链接。

回填将另存 `apif_identity_matches.csv` 的身份字段与范围完整标记，方便离线计数和核验；
此表不含赛果/赔率，不进入模型。两张 APIF 拒绝/疑似重复审计按 `(provider_match_id, raw_sha256, reason)`
去重；缺合法比赛 ID 时用原件行号区分。不同原件或原因保留，fd/fdorg 审计不变。
另由 `apif_identity_scopes.csv` 记录每季最近一次尝试的 UTC、哈希、完整状态和行数；
空响应、拒绝或失败不会沿用旧成功，重现旧哈希仍视为新的观察。评估只选最近范围对应的比赛原件。

**放宽规则仅离线评估。** `zucai aliases evaluate` 读取完整 2025/2026 证据，统计同联赛 ±3h 双向唯一
配对且同队在两场不同比赛中一致的候选，扣除现有严格图已经能核验的球队，并列冲突。
合成 fixture 中两支球队虽满足双场一致，但现有严格图同样能核验，额外解决为 0；
这只是离线测试结论，不能外推到生产库。缺完整范围时输出 `insufficient_evidence`，不宣称零冲突成功。
正式结论须等真实 identity、别名审查和所有者审批完成后再对数据分支评估；当前尚无该阶段数据。
即使额外至少 20 支且零冲突，也只为下一任务提供依据，本任务不放宽任何生产身份规则。

第一批 41 条已获所有者批准并写入正式文件，另有两条欧战运行期自动核验转正，来源见下节。
待 Claude 继续验收：复核本轮正式别名后再合并及回填，补充 2026 隔离数、
新增 jc 关联、竞彩已售比赛对应率/球队绑定率和同范围重复运行的行数不变证明。

### 字段和身份边界

T23 阶段二由 Claude 在 `fd12c4b` 真实回填：欧战 run 41615438667、九联赛 41615881200，
重复运行 41617361107 / 41617536712，数据最终提交 `75371c2`。
欧战拒绝 1215 行、新建 jc 关联 0、2026 隔离 39；根因是历史 `apif:team:<id>` 独立身份挡住新别名。
详见 [PR #34 阶段二审查](https://github.com/qw5563680/FOOTBALL/pull/34#issuecomment-6601053083)。
按新增第 8 项提供独立 `operation=reconcile`，复用已核验 ID 和导入器的规范名查找，严格检查同联赛三小时冲突，
不放宽身份推断或导入器拒绝规则；审计写 `apif_identity_merges.csv`，冻结内容与比赛编号不改。
欧战别名审计的重复时间/runner 路径不再形成新行，实际不同原件与身份依据保留。
Claude 随后在 `604726d` 真实运行 reconcile [41623813368](https://github.com/qw5563680/FOOTBALL/actions/runs/41623813368)：
合并/删除 63 队、重定向 1104 个不同比赛 ID（按联赛/球队计 1346 次）、冲突 0，比赛数不变。
欧战回填 [41624033560](https://github.com/qw5563680/FOOTBALL/actions/runs/41624033560) 新建 jc 关联 12；
重复回填 [41624065507](https://github.com/qw5563680/FOOTBALL/actions/runs/41624065507) 新增/新关联均 0，
四张 APIF 审计字节不变，最终数据提交 `1d0152677977cd807dd4f49ff3985c8ed49319b5`。
这些是本轮正式别名更新前的结果，详见 [复审评论](https://github.com/qw5563680/FOOTBALL/pull/34#issuecomment-6602226081)。

**第 9 项及首批批准（2026-11-03）。** 从上述提交的 `apif_cup_aliases.csv` 全部 825 行中筛出
status=auto_verified 且 evidence 含 counterpart_id 的欧战行，共两条，均为 jc 比赛证据：
欧协联 400 FC Copenhagen → 哥本哈根（apif:1636406 / jc:2041986），
632 Universitatea Craiova → 克拉约瓦（apif:1636482 / jc:2041989）。
name、canonical、status、完整 evidence 原样转入正式文件，保留原始时间及 runner 路径，不复制 proposed。

按 [批准评论 6602500381](https://github.com/qw5563680/FOOTBALL/pull/34#issuecomment-6602500381)，
将 [原表第 4 节](https://github.com/qw5563680/FOOTBALL/pull/34#issuecomment-6601053083) 全部 41 行写为 approved：
欧罗巴 13、韩职 12、澳超 9、挪超 1、美职 4、日职 2。来源名、中文规范名逐字取原表，
approved_by=qw5563680，approved_utc=2026-11-03T11:11:00+00:00，approval_pr 为 PR #34 完整链接。
仅改变这 43 个联赛/ID，既有 130 条桥接及表外 proposed、其他联赛原样保留；来源副本及哈希在
`data/fixtures/t23/stage3_*`，可完全离线核对。本地没有真实 API 请求、真实合并或 workflow_dispatch。

本轮批准后的 reconcile → 欧战/九联赛回填 → 重复回填仍由 Claude 验收。
按任务单最新口径，要求竞彩已售的 2026 欧战全部有 apif 对应（更新前基线 10/32、2/4），
已售球队绑定率 ≥90%（基线 16/29、6/8）。isolated_2026 继续报告；它含竞彩未售场次，
不再作为 ≤10 的门槛。当前 73 不能与此前在身份检查即拒绝的 39 直接比较。

**第五批批准与同场关联（2026-11-05，T41 离线实现）。** [PR #82](https://github.com/qw5563680/FOOTBALL/pull/82)
批准的 651 费伦茨、628 布斯巴达、998 特拉布宗，在任务单记录的 reconcile run 42044312338 中仍有当前同场冲突：
`apif:1636208 ↔ jc:2042523`、`apif:1636337 ↔ jc:2042520`、`apif:1636476 ↔ jc:2042530`。
T41 只在已有正式批准和其他身份检查全部通过后，用规范球队 ID 投影复用 T40 的唯一同向 jc 判定；
双方未链接、未被声明且 ±3 小时内唯一时，重定向球队外键并在同一事务设置 jc counterpart。
身份审计记 `merged_and_linked`，`jc_relink.csv` 另记 `outcome=linked, reason=reconcile`；写入失败两份审计与数据库一起回退。
fdorg 临时身份复用同一逻辑；反向、多候选、占用及非 jc 冲突保持原拒绝，不改正式别名、赛果、可知时间或训练守卫。
本地只使用带这三对 ID 的合成 fixtures 验证，合并及关联后的训练视图仍由原规则排除 API 侧。
真实三对补链与下一档欧战训练验收仍由 Claude 在 Actions 执行，不将离线样本当作已完成真实合并。

时间仅取 `fixture.timestamp`（Unix UTC），不从可能改格式的显示字符串推断。
常规时间比分只取 `score.fulltime`，半场取 `score.halftime`。真实韩职 `apif:1317866`
（2024 季）`fulltime=2:1`、`extratime=1:0`、`goals=3:1`；芬超 `apif:1313003`
为 `fulltime=2:2`、`goals=3:3`，点球另列。因此 `goals` 不能替代90分钟比分，也不能取点球结果。
`FT/AET/PEN` 完赛；`NS/TBD` 和进行中状态存 scheduled、没有赛果；`PST/CANC/ABD` 存 cancelled；
`AWD/WO` 进入拒绝清单，不写比分。MLS 2023 原件还有一条 `short="Canc"`，按实证显式等同 `CANC`，
不任意容错未知状态。缺失或非法常规时间比分逐行拒绝。

复用 `ApiGame`。别名键为本源数字球队 ID，按联赛组织；approved/auto_verified 生效，
proposed 不生效，未知身份用 `apif:team:<id>` 保存。当前自动核验来自完整主客方向比赛图：
一部分经 T08 已核验的 FD 时区及规范名桥接，一部分直接核对最近三天 jc；不按名字相似度或比分选边。
别名记录附原件 SHA256、对方比赛ID、UTC差值和桥接配置哈希；新增历史球队及沿革仍需人工核验。

去重优先 `jc`，其次 `fd:`、`fdorg:`；只填空的官方 counterpart，不覆盖其赛果。
单队对齐、反向冲突、同窗来源身份不明等隔离，直接训练和读取训练历史也检查迟到重叠。
赛季回填必须显式 `--assume-known-after`，写 assumed；`--date` 增量只用实际 captured，
同比分、晚到未结算观察和更正的可知时间沿用 T09/T03 规则。

[本轮验收及缺口](../reports/2026-11-02-t10-acceptance/README.md)：韩职和澳超链接率未达到90%，
仅jc日职样本不足以完成训练；联合模型已实际回测，不据此宣称效果提升。

用途以站方当前条款为准，标注来源 [API-Football](https://www.api-football.com/)；
本任务不授予额外的数据再分发许可；T14 已将最近三天日期增量接入 cloud_feeds 定时采集。

## T140 API-Football 教练/转会/名单端点探测（2026-12-05 实测）

教练、转会与球员名单三个端点在本账户套餐（Pro，7500 请求/天）下可用，且都计入每日额度。
审查者触发 `operation=probe`（`options={"probe_kind":"people"}`），
[run 47494080470](https://github.com/qw5563680/FOOTBALL/actions/runs/47494080470)（head 2a49c6bb）成功：
任务单 12 类抽样（英超/西甲/意甲/德甲/德乙/英甲/日职/中超/欧国联/国际友谊赛/英足总杯/葡萄牙杯各 1 支）全部取到，
38 次请求（两次 /status + 36 次端点调用）全部 HTTP 200，限速 6.1 秒生效。
审计 `state/audit/apif_people_probes.csv`、`state/audit/apif_people_probe_assets.csv` 与 feed_manifest.json 条目在数据分支；
原件在 Release `stats-raw-202612` 的 `stats-raw-47494080470-1.zip`，sha256 `801677e6ccdf233653d2e48f29fa694d5df92ebdf4dc09b16d48b03607bb8d6a`，下载与 SHA256SUMS 核对一致。

- 端点：`coachs`、`transfers`、`players/squads`（按 `{team}` 取）。限速 ≥ 6.1 秒。
- 计费：三个端点都计每日额度；/status 前后 `requests.current` 2608 → 2634（净增 26），每个成功请求计 1 次。
  本次与 daily 班并发运行，逐端点精确计数对不齐（审计标「计费待核」），额度增减真实可见。
- coachs 字段：id/name/firstname/lastname/age/birth{date,place,country}/height/weight/nationality/photo/
  team{id,name,logo}/career[]{team{id,name,logo},start,end}；日期 YYYY-MM-DD；每队 1–6 名教练、履历 2–29 行，
  在任行（end 为 null）普遍存在。
- transfers 字段：players[]{player{id,name},transfers[]{date,type,teams{in{id,name,logo},out{…}}}}；
  日期 YYYY-MM-DD；每队 49–355 名球员、82–874 行转会。
- squads 字段：team{id,name,logo}+players[]{id,name,age,number,position,photo}；17–37 人，
  号码/位置基本齐全（个别球员缺 number）。

已知坑（写 T141 前注意）：
1. 国家队（欧国联、国际友谊赛）的 transfers 返回空数组，coachs/squads 正常。
2. transfers.type 混枚举值（Loan/Free/Transfer/Return from loan 等）与金额字符串，金额格式不统一
   （"€ 5M"、"10M €"、"700K €"、"2M"），解析需单独处理。
3. 转会方向两端 id 可能为空（missing_in_team 最多 13、missing_out_team 最多 11）。
4. 日职/中超最早的转会日期出现 1926-01-01，疑似脏占位值。

[T140 第 383 班探测](https://github.com/qw5563680/FOOTBALL/actions/runs/47494080470)的 36 份球队端点原件
与归档审计逐一校验。名单样本只有当前快照，响应没有名单日期或历史名单。教练任期的 204 个日期都落在月初，
只能当月处理。12 支样本球队中有 6 支同时返回 2–3 名在任教练，响应未标明谁是主教练。
每场主教练仍以逐场首发名单为依据。样本和原件哈希见[夹具说明](../data/fixtures/t141/README.md)。

## T40 后到竞彩的精确补链（2026-11-05，离线实现）

依据 [T40 任务单](tasks/T40-late-jc-counterpart-relink.md) 对晚班
[run 42005610679](https://github.com/qw5563680/FOOTBALL/actions/runs/42005610679) 的记录，
欧战训练被 `apif:1636324 / jc:2042508` 的未链接重叠拒绝。任务单统计当时共有 **25 对**同联赛、
同主客球队 ID、开球相差 ≤3 小时且互无 counterpart 的 API/竞彩对：欧罗巴 **9 对 apif ↔ jc**、
欧冠 **16 对 fdorg ↔ jc**；2026-07 以来 113 场竞彩杯赛中 85 场已有 counterpart，28 场没有。
这些数字来自任务单的生产排查记录，本次未重新读取生产数据或执行真实补链验收。

根因是 API 独立赛程先入库，竞彩开售后才出现官方行，后续 API 导入将“既有 API 行＋jc 候选”一律隔离。
竞彩补回赛果后，两行共同进入训练范围，既有重复守卫按设计拒绝。T40 的 `linked_late_jc` 与手动
`operation=relink-jc` 只接受规范主客球队 ID 完全相同、同联赛、三小时内、双方空闲未被声明且候选唯一的关联；
临时身份、反向主客、多个候选和已有冲突链接均跳过，不按名称、拼音或相似度推断。
离线命令仅设置 `jc.counterpart_id`，API Result 不覆盖竞彩赛果；技术数据、伤停仍按 provider fixture ID 存储，
特征沿既有 counterpart 使用。联合训练只排除已核验链接的 API 行，未链接重复仍拒绝。
逐对结果及跳过原因写入 `collection.jc`、Actions 摘要和 `state/audit/jc_relink.csv`，纳入归档哈希与恢复校验。

本次只用 `data/fixtures/` 离线样本，未请求 API、赛程、赛果或 robots.txt，未注入正式 key；
不新增端点，沿用各来源现有访问边界。真实补链数量、下一档欧战训练恢复及后一周的新场次仍由审查者在 Actions 验收，
不将离线测试作为 25 对生产补链完成的证明。

## T04/T13特征提取的数据可知边界（t04-v2）

本任务不新增联网采集；只读T03/T06已归档的公开赛程、赛果及had/hhad快照。
旧T04验收库有866场比赛、833个赛果、3450条赔率，赛果的captured时刻集中于
2026-11-01 13:03:07–13:26:51 UTC（北京时间21:03:07–21:26:51）。这些是实际采集时刻，
不能改成历史开球后固定时间来填满回测特征。结果表没有独立发布时间的行，不能声称当时已经可用。

依赖赛果的特征仍要求历史开球和赛果available_utc都严格早于目标的min(as_of,kickoff)，
没有可知时间的赛果排除；NULL旧来源标记仅在已有时间时兼容为captured。
assumed默认可用但逐窗披露，strict模式排除。球队近况/交锋限同来源、同联赛，
跨赛季不自动重置。t04-v2保留原43个模型字段及顺序，仅两列休息天数改定义，其余41列不变。

休息天数改为“距最近已知开球的间隔”：从matches取同来源、同球队、所有赛事中开球严格早于目标kickoff的最近一场，
以目标kickoff减去前场kickoff换算天数。scheduled/finished均可，cancelled排除，不要求Result或available_utc；
前场开球可晚于as_of但必须早于目标开球。meta_home_rest_match_id/meta_away_rest_match_id替代旧休息窗口n/assumed_n，
审计只记录赛程依据，不能伪造比分或结果可知时刻。结果历史的计数、依据与assumed占比继续描述赛果，纯赛程休息证据
不计入meta_history_n或假设占比分母；strict模式不因赛程没有赛果而将其排除。
当前matches仅保存当前版本，不能证明赛程、状态或改期在历史as_of时已经可知；间隔也可能漏掉未采集的杯赛，不能当完整赛程或真实休息期证明。

市场列独立取各玩法严格早于min(as_of,kickoff)的最新完整快照。普通had仍输出market_p_home/market_p_draw/market_p_away；
删除market_line，新增可空整数market_hhad_line及market_hhad_p_home/market_hhad_p_draw/market_hhad_p_away。
hhad三项必须同一snapshot_utc、同一整数line；不跨时刻、跨线或与had拼接。两组概率各自按逆价比例归一化去水，
无完整快照时对应组缺失。这7列均只在MARKET_COLUMNS，不进入模型白名单。
数据仅供既有个人分析用途，代码依赖的许可不授予额外的数据再分发权。

[旧T04实际验收](../reports/2026-11-02-t04-acceptance/README.md)的计数、缺失比例及完整文件保持原样，属于t04-v1，
不代表修正后的休息天数及hhad覆盖。T13归档重建库保留同一批866场比赛及833个赛果，但只有2319条赔率，
较原库缺少第三批报价采集；不是旧库的完整逐字节副本。[T13验收](../reports/2026-11-02-t13-acceptance/README.md)
分别列出同一重建库的v1/v2对比及旧T04冻结统计，不把报价缺口归因于特征定义修正。
按AGENTS.md第8条，新reports验收只提交README与SHA256清单；
全量Parquet、metadata及逐场证据归档时放data/football-feeds分支或Release附件，并在README写明位置与哈希。

## 队名对齐

不同来源的队名写法不同（如「曼联」「曼彻斯特联」）。`teams.aliases` 存所有见过的别名，
对齐规则在 `zucai/sources/teams.py` 里维护，未知队名先写入 `data/unmatched_teams.csv` 供人工确认，不要静默猜测。

## 合规

只抓公开页面，遵守各站 robots 和限速，抓取结果仅用于个人分析。

## T14 定时采集的访问复核（北京时间 2026-11-02）

实现前匿名各读取一次 robots.txt：football-data.co.uk 返回 200，通配 UA 没有禁止路径，
具名 AI 爬虫仍全站禁止；与既有记录一致，工作流沿用项目 ZucaiResearch UA，仅采已核验配置的 CSV。
football-data.org API 返回 404；api-sports API 返回 403，提示缺少应用凭据，无法读取 robots 规则。
没有为 robots 请求附加 key，也没有试探禁止路径。本轮没有在线请求 fd CSV 或 sporttery。
API 接口、分页完整性和身份规则沿用 T09/T10；在线冒烟仅各一次 GET，不重试或跟随重定向，
结果见 T14 验收 README，响应原件不入库。凭据只从环境注入，Actions 仅使用对应的两个 Secrets。

## T14a partial 原因复核（北京时间 2026-11-02）

云端各发送一次 GET：fdorg `--days 1` 返回 HTTP 200、73 场，命令成功；
apif `--date 2026-10-30` 返回 HTTP 200 但含 `errors.plan`（账户日期访问限制），
在 `ApiFootball._document()` 的 API 错误检查处抛出 ValueError，不能当无比赛成功。
这是本次云端复现结果；未下载或重放首次 Actions 运行的 artifact。
合法空响应、仅含未配置联赛的日期响应仍成功返回零行；权限、结构、分页等失败仍为 partial。
摘要只展示显式标记的本地校验说明，最多80字；动态外部异常不直接进入摘要，requests 异常使用通用原因。
fdorg 凭据在请求前区分变量未设置/为空与含非法字符，不输出值、长度或具体字符。
采集范围、解析、去重、配额和工作流均保持原规则。

## T15 静态评估库（北京时间 2026-11-02）

继续使用现有 `fetch fd` 与 ZucaiResearch UA；本轮 robots.txt 经同站302跳转后200，通配规则无禁止路径，
具名AI爬虫仍全站禁止。采集器、解析、时区、身份去重和可知时间规则均未改。
恢复 `data/football-feeds` 的 jc 行后，用已核验15联赛的2122–2627/自然年2021–2026 CSV 形成一次性静态库；
沿用 jc > fd，jc 原有赛果可知时间不重写，fd 显式使用开球后3h的 assumed 假设。
本任务不调用 fdorg/apif/jc 网络采集；原件与全量评估只保留工作目录，报告登记请求次数、间隔和库SHA256。

从T15起，旧“正式回测不消费 closing_odds”限定改为：只允许独立的回测对照列读取；
按完整B365、PS、Avg顺序取一组，去水后只用于同场指标。模型、未知球队先验、校准及选参不读取价格，
T06 不能将这些无时间戳价格当作执行SP。收盘价是赛前最后报价，由出版方赛后发布，仅作参照上限。
上述2025-07-23后的Pinnacle质量提示继续适用，报告注明其只是B365缺失时的次选参考。

### 男子欧国联（T50）

T129 的训练使用库内 API-Football 成年男子国家队比赛。数据分支 `74a3686` 的国际友谊赛类别中，
任务核对发现 163 个球队编号还出现在俱乐部、青年或女子赛事，涉及 430 场。
训练按配置赛事和球队编号核对双方，要求双方均见于正式成年男子国家队赛事，排除上述身份冲突并记录场数。
身份关联只按现有批准流程核实的接口编号及适用范围使用。
[原归档](https://github.com/qw5563680/FOOTBALL/tree/74a3686192c02926e3a9c1c1f2db5056f770cdeb) · [T129 任务单](tasks/T129-national-team-model-all-senior-internationals.md)

使用原有 API-Football v3 fixtures 路径、密钥保护与配额保留规则。2026-11-09 北京时间的账号实测返回 2018、2020、2022、2024、2026 五届，共 824 条赛程及赛果。当前届数据每日刷新一次。正式采集保留每届响应的哈希、采集日期、正常与冲突行数。期次队名缩写仅按这次核实的 500 球队编号和名称展开，再核对两队、联赛与准确开球时刻。[接口原始运行记录](https://github.com/qw5563680/FOOTBALL/actions/runs/42526632355)

#### T58 对照来源与补表（2026-11-13，北京时间）

`state/nations_league.json` **不是队名表**。`src/zucai/nations.py:collect_editions`
调用原 API-Football fixtures 采集函数，按 `data/api_football/leagues.json["5"]`
列出的赛季归档计数/哈希/日期，用于同日跳过和冲突重试；不会从该状态生成球队对照。
实际查表是人工核准的 `data/api_football/nations.json`，T58 另加赛事内核准表
`data/team_aliases/sfc.json`，未核准 ID 即使碰巧与库内全名相同也不匹配。

本次仅使用既有 `data/football-feeds@e901c14b2c3aac1496832cc98cb2ab7e3bd7aeb2`：
`state/sfc/26164.json`（原页 `https://trade.500.com/sfc/`；实际读取
2026-11-13 18:10:36.997461 北京时间 / 10:10:36.997461 UTC）、`state/teams.jsonl`
与 `state/matches.jsonl`。裁剪原行及完整来源文件哈希见 `data/fixtures/t58/provenance.json`。
新增表每条记录同时保存 500 编号/原标签、规范名、APIF 队伍编号、对应比赛/主客方向、
准确开球时间、归档提交及来源哈希；批准只限欧国联，禁止模糊或前缀匹配。
14 个补充编号为 77、55、31、62、53、21、20、3、26、37、27、80、157、19。
其中实际恢复的是格鲁吉—匈牙利（apif:1528973）、罗马尼—波兰（apif:1528977）、
芬兰—圣马力（apif:1528981）；其余补充编号用于保留本期原先可靠的完整名匹配。
选择小范围核准表而非猜齐所有国家：当前归档不能证明所有未出现国家的 500 编号。

本任务只读本地归档和离线 fixtures，没有请求体育页面、使用正式 key 或增加联网采集；
既有 robots.txt 核查与请求限制不变。旧冻结报告/CSV、预测、模型和账本不改。
新报告根据实际证据说明缺表/占位/冲突/待桥接；无法由缺桥接推出竞彩未开售。

竞彩首批 5 个候选也只核验该固定库。处置结论是固定清单内的身份检查，
不表示批准所有跨语言别名。哥伦比亚、巴拉圭、新加坡、阿根廷在已检查的名称与比赛证据中
无重复身份；湘南海洋与既有 Shonan Bellmare 存在疑点，继续 pending，待补足 T54 配对证据。
详细清单、实际处置时刻和恢复验证见 [T58 验收](../reports/t58-sfc-name-table-and-small-fixes/README.md)。

#### T59 候选处置与手工降级（2026-11-13，北京时间）

本次不增加数据来源、采集端点、请求频率或正式 key 使用；只读取既有归档与离线 fixtures，
没有请求体育站点或重读 robots，沿用上文已核验的访问边界。
`candidate-review` 是核验结果的归档发布操作，先恢复当时最新数据再严格核对已提交计划中的
身份清单/队列哈希，不将 T58 旧副本覆盖正式库。处置审计与实际 UTC/北京时间一起保存，
旧截点不会使用之后的处置结论。正式首批运行由审查者触发并留 Actions 证据；
离线结果不能当作线上已发布，也不表示模型已适用。

手工 `fetch_sfc` 对未核准国家队编号改为保存 unmatched 和 `national_team_name_missing`，
完整 14 行仍归档，CSV 仅含有比赛 ID 的行；已知编号与名称冲突继续拒绝。
验证复用 T07 页面和明确标为合成的未核准编号，不声称新增真实页面验证。

### 国家队历史参考补充（T51，2026-11-10 北京时间核对）

数据为 [martj42/international_results](https://github.com/martj42/international_results)，
固定提交 `b0948cb558c927c357db4067eac5b37b96d0e4bb`，CSV实际取回于
`2026-11-09T21:22:19.049977+00:00`。[数据许可CC0-1.0](https://github.com/martj42/international_results/blob/b0948cb558c927c357db4067eac5b37b96d0e4bb/LICENSE)。
T51不增加抓取器，不访问体育API、使用正式key或新增自动抓取；仅复用已经保存的CSV。
本次人工查看官方页面核实身份/时段/时间；没有将页面内容或PDF整份再分发。
robots核查：UEFA的公开规则未禁止本次newsfiles/news路径；raw.githubusercontent.com/robots.txt
返回404，FFF与EnglandFootball的robots通过本次浏览工具未能读取，不据此宣称可自动采集。
程序始终只读本地原件，没有绕过访问限制或对这些站点实施自动抓取。

审核计划 `data/history/international-results-t51-plan.json` 固定主分支基线 `fa7f7ec`、
数据归档基线 `67ffe55`（6份月度CSV及其哈希）与19场事实清单。
3场新增欧洲杯记录均为中立场、90分钟比分；[葡萄牙—法国](https://www.uefa.com/newsfiles/EURO/2024/2036206_FR.pdf)
为0:0，点球3:5另列；[西班牙—法国](https://www.uefa.com/newsfiles/EURO/2024/2036209_FR.pdf)
及[西班牙—英格兰](https://www.uefa.com/newsfiles/EURO/2024/2036211_FR.pdf)均为2:1。
开球时间交叉核对法国足协的21h与英格兰足协的20h BST，再用Europe/Paris、Europe/London
夏令时换算到19:00UTC；不能把UEFA PDF打印的21.00CET一律按UTC+1处理。
逐场足协链接和实际核对时间都在审核计划。

原库没有准确开球时刻、常规/加时比分分栏或技术统计。本样本西班牙—荷兰原库3:3含加时，
正式档的90分钟2:2正确且保留。未审核别名、友谊赛、原库其他行一律不导入。
新资料仅作历史参考，不填造历史可知时间，不进入正式训练、预测、日报或账本。


## T55 发布时间证据（2026-11-12 离线复核）

只读取已保存的数据分支冻结文件和本地 Git 对象；未新增体育来源请求、未使用 API key，
既有 robots.txt 与请求节流规则不变。正式发布确认来自成功 push 后刷新远程引用并核验原件；
旧批次以首次加入文件的远程可达提交时间作保守历史依据，未知不视为赛前发布。
固定快照 `b492f4d7c501fd8cdbd2694d760f2f13892f796c` 中，11-07 的 run 42380973719
正式文件生成 14:28:57 UTC，首次加入提交时间 14:34:18 UTC，四场 14:30 开球；
重选前一个赛前已发布批次后四场正式概率逐字节相同，命中仍为 3/4，xG 共同样本从 31 变 35。
详细原件、提交证明和哈希见 `reports/t55-scoreboard-publication/README.md`。

## T68 当月补充页的未结算行（2026-11-18）

所有者提供真实运行 44135483201 与数据归档 `3d9740f`：
`state/catalogue/supplement/jc/2026-11/2026-11-17-p1.json` 有 `jc:2042830`、`jc:2042829`，
两行 `matchResultStatus="1"`、比分为空。日期已结束不等于官方已经结算。
原页 SHA256 `faf28eedb55b21ec01a1a842c4954570ce8c0dfb339bdfc42db39cb21246ebd2`，
真实捕获 `2026-11-17T17:06:30.803269Z`（北京时间 11 月 18 日 01:06:30）。
小夹具保留这两行与一条已结算行，裁剪说明在 `data/fixtures/t68-supplement/unsettled-provenance.json`。
裁剪页的清单计数随裁剪调整，不冒充未修改原件；测试中的结算成功响应是明确标注的合成变体，不能当成真实赛果。
未结算页整日暂缓，旧归档重取成功且全部结算后才替换并留底；不修改原始捕获时间。
本次仅通过 GitHub 读取已存原件及离线样本回放，未请求体育接口，不使用正式密钥；
沿用现有 JC 普查访问路径和间隔，不新增采集端点。

## T68 开启证据的观察时间修正（2026-11-18）

所有者转述审查者在 `3d9740f` 副本发现：沙职 294 行仅 `result_checked_utc` 与检查端重放不同。
根因是生成端 equivalent 模式把执行截点作为 `seen`，dates 模式把整季原件的时间用于所有日期原件。
两种模式现均取本份已归档原件 sidecar 的 `fetched_at_utc`，不修改原件或真实采集时间；
实际导入时间仍独立保存，检查端规则未改。
开发验证只用既有 `data/fixtures/` 样本构建离线入口测试；测试中的新增场次和不同捕获时刻为合成上下文，
不冒充生产归档真实重放，也未重新核验审查者报告的 294 行数量。不请求体育接口或使用正式密钥。

### 澳客公开足彩页（运行器探测）

独立诊断检查 `www.okooo.com/zucai/` 和 `/zucai/ren9/` 的首页与按期页面。2026-11-24 北京时间实际读取的 robots.txt 对这两个路径放行，声明 UTC 01:30–18:30 的 Visit-time。每次探测重新读取规则，间隔至少 3 秒。HTTP 405、重定向、期号不符、少于 14 场、身份不唯一与公告冲突均保留证据。云开发机及既有运行器样本均记录过 200 和 405，运行器的常规可读性待审查者复核。诊断结构化字段只包含名单、赛事、开球时间、停售及公开比赛编号。

[公开胜负彩入口](https://www.okooo.com/zucai/) · [任选九场入口](https://www.okooo.com/zucai/ren9/) · [robots.txt](https://www.okooo.com/robots.txt)

### T89 澳客备用胜负彩名单

自建运行器执行 `sync` 时，500 网本班请求失败或缺少当前应展示期的完整 14 场名单，才按已有期次顺序和售期规则尝试备用来源。期号已经确认且当前在售时，澳客请求使用 `https://www.okooo.com/zucai/<期号>/`。每班最多两次澳客 HTTP 请求，先重新读取一次 `robots.txt`，获准后再访问按期页面。请求启动间隔至少 3 秒，并遵守规则公布的更长间隔和 UTC 访问时段。不能确定当前期号时不请求。405、重定向、期号不符和场数不足均记录具体失败原因，本班结束备用请求。

生产备用采集只保存期号、场序、赛事、主客原名、开球时间、停售时间、公开比赛编号及溯源信息。页面 HTML 只在内存处理，落盘的名单附原响应 SHA-256。公开编号为澳客比赛编号。球队编号留空。名单收录时同时检查当前有效的售期和澳客停售时刻。两边尚未停售时若时间不同，仍可留下各自的时间及差异，报告资格沿用有效官方停售时间。官方核对仍用 T79 的公告证据，T82 按名单来源说明冲突。

澳客简称独立登记在 `data/team_aliases/sfc_okooo.json`。证据由 Claude 核验后交所有者批准。#223 是逐场证据，现有 500 网 ID 对照也只适用于 500 网。澳客未获批的异名按未映射保留。T89 在开发环境只用 `data/fixtures/okooo/` 的页面和本地模拟 HTTP 验证。正式采集机的补验由 DeepSeek 通过 `operation=probe` 的 `okooo-sfc` 取得，实际备用班次留待合并后验收。

[既有探测报告](../reports/okooo-public-probe/README.md) · [运行器观察记录](https://github.com/qw5563680/FOOTBALL/actions/runs/45417504091) · [此前离线回放](../reports/okooo-offline-acceptance/README.md) · [逐场名称证据](../reports/okooo-team-name-review/README.md)

### T90 新球体育、雷速体育和澳客竞彩探测

2026-11-26 北京时间 13:47 至 13:48，正式采集机实测新球体育、雷速体育和澳客竞彩。新球体育两份 robots.txt 分别返回 HTTP 302 和 404，访问规则无法核实，赛程页请求 0 次。雷速体育的 robots.txt 返回 HTTP 200，对探测标识没有适用的路径限制，静态首页也返回 200，首页未确认专用的 14 场或竞彩赛程链接。澳客 robots.txt 允许 `/jingcai/`，规定 UTC 01:30–18:30 的访问时段。澳客竞彩页这次返回 200，静态正文没有可核对的对阵和开球时间（0 行）。雷速、澳客各只请求 1 次公开页面，稳定性未核实。[T90 运行](https://github.com/qw5563680/FOOTBALL/actions/runs/45763565563) · [回填报告及哈希](../reports/t92-zgzcw-probe/README.md)

所有者已决定放弃新球体育、雷速体育两个渠道，T92 从探测候选名单移除这两项。澳客竞彩探测页保留为对照。澳客的 14 场页面继续作为 T89 的正式备用名单来源。[所有者决定](https://github.com/qw5563680/FOOTBALL/pull/243#issuecomment-7183868593)

### T92 中国足彩网备用赛程探测

2026-11-26 北京时间 21:26 至 21:27，正式采集机从公开索引提供的两个 `cp.zgzcw.com` 路径探测 14 场与竞彩。`cp.zgzcw.com/robots.txt` 返回 HTTP 200，禁止 `/homePage/`，未公布时段。两个候选页均返回 200，均为 0 条可核对的静态对阵，字段为空，未复读。澳客竞彩对照同为 HTTP 200 和 0 条静态对阵。中国足彩网首页的实际入口和未读到对阵的原因仍未确认。[运行 45826832242](https://github.com/qw5563680/FOOTBALL/actions/runs/45826832242) · [附件 backup-sources-45826832242-1](https://github.com/qw5563680/FOOTBALL/actions/runs/45826832242/artifacts/15122555379) · [报告与哈希](../reports/t92-zgzcw-probe/README.md)

### T97 中国足彩网从首页发现入口

第二轮沿用 `operation=probe`、`probe_kind=backup-sources`，先核验 `www.zgzcw.com` 的 robots，再从静态首页找 14 场和竞彩足球入口。只接受 `zgzcw.com` 与其子域的链接，每个访问域各核验自己的 robots。找不到明确入口时记录首页相关链接文字。中国足彩网页面请求上限为 6 次，澳客竞彩对照为 3 次，robots 每域一次单独计数。两次请求至少间隔 3 秒，并遵守适用规则的更长间隔和访问时段。`www.zgzcw.com` 的正式访问规则待第二轮核验。[T97 任务单](tasks/T97-zgzcw-probe-from-homepage.md)

证据含标题、响应字节数、表格与脚本数、关键字计数及按赛程字段裁剪的表格文字。未读到对阵时，区分「不是对阵页」「需要执行脚本」「是普通网页但结构未识别」，证据不足时注明未确认。读到静态对阵的页面在预算内复读，逐次比较有效行数与字段覆盖。探测只输出证据，保留澳客竞彩作为对照。正式结果由 DeepSeek 合并后在采集机验证，并由 Claude 回填。[回填报告](../reports/t92-zgzcw-probe/README.md#t97-第二轮实测)

2026-11-27 北京时间 01:08 至 01:09 的第二轮实测（[运行 45863141357](https://github.com/qw5563680/FOOTBALL/actions/runs/45863141357)）：`www.zgzcw.com`、`cp.zgzcw.com`、`news.zgzcw.com` 三份 robots.txt 都返回 HTTP 200，没有请求被禁止的路径。
首页是普通网页，给出的 14 场入口 `cp.zgzcw.com/zgzcw/lottery/14csfc/index.jsp` 返回 HTTP 302（探测不跟随跳转，去向未记录），竞彩入口 `news.zgzcw.com/jczq/index.shtml` 是推荐文章栏目，不是对阵页。两轮都没有读到期号、场序、主客队和开球时间，稳定性未验证。

所有者 2026-11-27 决定放弃中国足彩网，不接入；竞彩备用来源改看本文件第 2 节已在使用的 500 网竞彩根页（任务单 T98）。逐页证据与哈希见 [探测报告](../reports/t92-zgzcw-probe/README.md)。

### T98 500 网竞彩备用名单

同一班通过 `C500JcRoot` 共用 `https://trade.500.com/jczq/` 的原始观察。官方赛程失败且本班还没读过根页时，
才单独读一次。沿用第 2 节核实的根路径，遵守至少 1 秒的 500 网请求间隔。带查询串的历史页和跳转保留原访问限制。
单独读取的响应只在内存保留，归档只保存赛程字段、原件哈希和读取时刻。根页用于这批采集机可见的赛程。

体彩 ID、编销售日的竞彩编号、白名单赛程字段从行属性提取。球队映射沿用已批准的 500 网编号和简称、
既有胜负彩证据与库内身份。赛事只用精确名称或既有核实对照。未核实的队伍、赛事或疑似占位时间进入 T94 缺口。
每次备用补赛程都注明尚无官方报价和销售状态。正式结果由合并后的采集机验收。
[T98 任务单](tasks/T98-jc-fixture-backup-from-500.md) · [离线验收](../reports/t98-jc-fixture-backup/README.md)

T114 遇到官方成功返回空名单时，仅复用本班 14 场已读取的根页。备用启动后归档保存根页读取时刻、
原件 SHA256 和 T98 读取的当前销售赛程行数。已停售行不计入当前销售名单。零行写「500 网备用名单同样为空」。
根页未取得或无法解析时，行数未知。
