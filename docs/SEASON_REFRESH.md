# T194 当季比分刷新

每天的按日期采集名单保持原样。主干 Actions 放行的技术补采（`cloud_stats tail`）在采技术数据之前，先读一次整季赛程和比分。只选 API-Football 登记中已核准导入、允许回填、未开启 daily 的赛事。沿用目录计划对 relevant 或全范围、年份、接口权限和冲突的检查。不会请求球队技术统计或自动开启赛事。

## 怎样挑季

按北京日期判断。赛季开始日最多在 30 天后，允许提前取得新季赛程。目录结束日和最近一份原件的最后比赛日期取较晚值，再留 120 天，覆盖跨年杯赛的冬歇和延期。两端都含当天。日期无法确定时，预演列为 missing_dates。

在上述窗口内，目录最新季入选。更早的赛季只有原件仍含 TBD、NS、1H、HT、2H、ET、BT、P、SUSP、INT、LIVE 或 PST 才入选。无原件的旧季没有未完赛证明。按手动完成记录和刷新进度指向的原件元数据 fetched_at_utc 选最新，失败和没变的检查时间不替代原件时间。

T197-2、T279 登记的 `history_only` 赛事从 2023 季起排手动回填。未获批准前不可派回填。
自动刷新还须在手动回填或刷新进度中找到当季可核验的原件，只有探测附件的季仍算「还没补过」。
满足上面的当季条件后，取最近一次已经到达的北京时间周一 20:00 为界。上次成功时间早于这条线才问。
原件采集时间和成功检查时间取较晚者，没变也算成功，失败不顺延一周。周一晚没刷完，下班接着刷。

手动目录回填仍覆盖所有获批回填的赛事。完成且不在进行中的季才跳过，未完成的仍采。旧游标逐条核对文件、哈希、来源、赛事及年份，同季只留最新。初次迁移采用当时登记的 league、api_name、api_country、api_type，无法辨认迁移前的映射变化。以后这四项才影响同一来源、赛事和季的进度键。手动操作才写回迁移结果。fd、fdorg 保留原规则。

## 每周读一次赛事目录

补采在排整季比分计划前检查 API-Football 目录。距上一次成功读取满 7 天，才用现有客户端问一次 `/leagues`。还没有周读记录时，从 `state/catalogue/latest.json` 的 apif 项所指原件的采集时间算。每次都扣当天接口额度，沿用补采的时间、排队和余量保护。失败沿用原目录，每个北京日最多试三次，次日再试。手动探测 `probe_kind=catalogue` 仍须所有者同意。

用手动探测的解析器检查整份回答，只比较登记赛事的原始记录。相同就记「没变」，不存副本。不同就在 `state/catalogue/<运行号>/` 保存 `apif-raw.json`、`apif-meta.json` 和 `apif.json`，只换指针中的 apif 项。当班就按新目录排整季比分，检查点通过后重排后续技术采集。改名、缺失的赛事暂停整季刷新，其他赛事继续。手动点名时会报错。

进度表中的 `scope=leagues` 单独记读取结果，`raw_path` 为空。成功无论存没存都更新成功时间，失败保留上回成功时间。这一行不占整季比分的 220 次上限。只要发出了目录请求，即使没问比分也要发布检查点。

## 每日额度与保存

原有赛事每天按北京日期成功一次即止。先刷原有赛事，再刷到期的历史赛事，各组内从最久未刷的季开始。两组共用每天 220 次上限，失败也计数，每季每天含首次最多三次。沿用技术补采的排队轮询和时间检查，下一班排队、无法确认排队、距下一班不超过 20 分钟、运行时限到或剩余额度不足 1,000 时停止。跨北京日留到下一班重排。

仅比较 response 数组原文。相同则不入库、不新增原件和两份身份审计，仍更新检查时间、进度和摘要。变更页交给手动目录回填的同一导入器，不二次下载。沿用开球后三小时的假定可知规则、已知观测时间保护、竞彩关联、未绑定暂缓和冲突审计。

当班既没读目录也没发出比分刷新请求时（例如当天已全部刷过），只在 job 摘要里记下跳过原因，直接继续技术补采。此时不复制数据目录，不写本班的 backfill.json，不导出或发布比分刷新检查点。

只要发出过请求，即使页面没变或请求失败，仍要保存当日进度和已用额度。在副本导出检查后，用技术补采的发布脚本先推一个检查点，保留原采集截止日和每日记录。刷新遇错会在运行摘要注明，技术补采继续。检查点未确认时以数据分支实际提交为准。

## 在哪里看

- 补采 job 摘要和有请求时写入的 `state/catalogue/<运行号>/backfill.json`（operation 为 season-refresh）列请求量及前后额度、变更与没变的季数、新原件连同元数据的字节数、比赛和范围审计净增行数。范围审计按季更新。整季收齐时只保留本页每场的最新身份记录，遗漏的场次保留，没收齐不删行。净增可为零或负数。
- leagues 按赛事编号汇总。new_results、score_corrections 按库内 90 分钟比分前后对比，包含已关联竞彩。new_fixtures、kickoff_changed 和 new_cancelled 记实际新增比赛、开球变化和新取消。新入库时已取消的比赛计入 new_fixtures，导入器单列在 cancelled。另看导入器的 inserted、corrected、held_unbound、suspected_duplicates、rejected_rows、new_linked_jc。scopes 和 errors 可查逐季处理结果。
- skipped 中 not_backfilled 为还没补过，this_week 为本周已采，inactive 为窗口外或旧季无未完赛，today 为当天已刷，attempts 和 limit 是重试及总量上限，reserve、queued、next_daily 分别表示额度不足、排队和临近下一班。
- `state/audit/apif_season_refresh.csv` 每季一行。saved 表示新存，unchanged 沿用原件，failed 留待重试。新原件及元数据在 `state/catalogue/<运行号>/backfill/api-football/<日期>/`。仅刷新进度变化不会改手动完成记录。
- reprobe 列出目录里还没有新一季、最新一季结束至少 30 天的赛事。存新目录的摘要另列赛事改名、缺失，赛季增减、日期和五项开关的变化。重复年份和坏日期的处理也写入摘要。
- 日报只在需要留意时加一行，列整项停住、当前或未来赛季没有可用日期、目录少了赛季、伤停供给中断或满 14 天没读成功。日期完全错开的新目录只报一次，写出旧日期和新日期。已结束的坏季和能沿用代码表日期的坏季只进摘要。

## 断网预演

在项目根目录运行下列命令。参数是已有数据分支的本地副本或还原后含 state 的目录。只读原件、目录、进度和本地登记，不连接数据库，不发请求。需要比较映射时，可向 preview 传入 registry 副本和首次返回的 completed 组成的版本 1 checkpoint。rows 可传入刷新进度副本。日期按北京时间零点处理，核对周一界线时可改传带时区的 datetime。

```sh
PYTHONPATH=src python - /path/to/football-feeds <<'PY'
import sys
from datetime import date
from zucai.season_refresh import preview

for day in ("2026-12-13", "2026-12-24", "2027-01-15", "2027-03-01"):
    p = preview(sys.argv[1], date.fromisoformat(day))
    print(day, len(p["refresh"]), len(p["manual_skip"]), len(p["manual_request"]))
    for scope, reason in p["refresh"].items():
        print(scope, reason, p["originals"].get(scope, {}).get("unfinished"))
    print("跳过", p["manual_skip"], "请求", p["manual_request"])
    print("未入选", p["inactive"], p["skipped"], "待探测", p["reprobe"])
PY
```
