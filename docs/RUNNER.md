# Windows 自托管竞彩运行器

当前运行器**已经注册**：Windows，目录 **`D:\actions-runner`**，标签 **`football-local`**。
当前采用**非管理员、用户登录时触发的计划任务**运行 `run.cmd`，不是 Windows 服务；无需重新注册。
仓库变量 `FOOTBALL_FEEDS_RUNNER` 现在为空，由审查方在合并后设置为单个标签 **`football-local`**。
工作流 `runs-on` 直接使用该字符串，不拆逗号，也不用 JSON。

`apis` 和 `verify` 使用 GitHub 托管 Ubuntu，无需本机。只有 `sporttery` 需要能访问中国竞彩网且获准采集的运行器。
电脑须开机、联网；当前计划任务方案还需要用户登录。变量为空时整个 sporttery job 显示 **skipped**。

## 软件与首次注册

1. 安装 Git for Windows，保证运行器进程的 PATH 能找到 `git`（默认安装即可）；工作流会按 `git` 的位置自行定位 Git Bash，
   不需要把 Git 的 bin 目录加进 PATH，运行器目录下的 `.path` 文件在 Windows 上也不生效。
   运行器压缩包自带 Node；工作流的 `actions/setup-python@v5` 安装 **Python 3.12**，
   不假设电脑已安装 Python。运行账号须能写运行器目录、Python 工具缓存，并访问 GitHub、PyPI 和体彩域名。
   sporttery 的采集和发布步骤用 Git Bash，清理文件夹和检查磁盘用 Windows 自带的 PowerShell。
   Windows 自带的 PowerShell 默认不允许运行脚本文件。工作流顶层的 `PSExecutionPolicyPreference: RemoteSigned`
   允许执行运行器在本机生成的脚本，换启动方式或换电脑都无需另改账号或整机设置。
2. 只有新电脑或已移除的运行器才需注册。在仓库 **Settings → Actions → Runners → New self-hosted runner**
   选择 Windows / x64，按页面给出的最新下载命令和校验说明下载、解压，再进入运行器目录。
3. 从同一页面取得短期注册令牌。非管理员方式在普通 PowerShell 中执行：

   ```powershell
   Set-Location D:\actions-runner
   $runnerRegistrationToken = Read-Host 'GitHub 页面中的临时注册令牌'
   .\config.cmd --unattended --url https://github.com/qw5563680/FOOTBALL --token "$runnerRegistrationToken" --labels football-local --name "$env:COMPUTERNAME-football"
   Remove-Variable runnerRegistrationToken
   ```

   注册令牌是 GitHub 的短期运行器令牌，不是两个数据 API 的 key。以下启动方式二选一，
   不要让同一运行器同时以服务和计划任务启动。

## 方式 A：非管理员登录计划任务（当前采用）

在 Windows **任务计划程序 → 创建任务**中检查已有任务，避免重复创建：

- 常规：使用当前 Windows 账号，选择“只在用户登录时运行”，不勾选“使用最高权限运行”。
- 触发器：“登录时”，选择该用户。可按本机情况设置短暂延迟，等待网络就绪。
- 操作：“启动程序”；程序填 `C:\Windows\System32\cmd.exe`，
  参数填 `/c D:\actions-runner\run.cmd`，**起始于**填 `D:\actions-runner`。
- 设置：允许手动运行；取消“运行超过指定时间则停止”，避免运行器被定时终止；
  “如果任务已在运行”选择“不启动新实例”。按电脑的供电策略检查条件是否会阻止启动。

保存后可右键任务 → 运行，在 GitHub Runners 页确认显示 **Idle**。登录时任务会重新启动监听；
注销、关机、睡眠或网络中断可能使运行器离线。当前机器使用这一路径，不应查找或操作 Windows Runner 服务。

重启监听以前先看两样：桌面上有没有已经开着的黑窗口，有一个就够，开第二个只会反复报已有会话，关掉正在干活的那一个会让那一班的竞彩步骤作废（2026-12-27 第 584 班）；电脑靠代理软件上网的，代理软件开着没有，没开就连不上 GitHub（2026 年 12 月里有 6 回）。

## 方式 B：管理员 Windows 服务

新安装时使用管理员 PowerShell 执行注册命令并加 `--runasservice`：

```powershell
Set-Location D:\actions-runner
$runnerRegistrationToken = Read-Host 'GitHub 页面中的临时注册令牌'
.\config.cmd --unattended --url https://github.com/qw5563680/FOOTBALL --token "$runnerRegistrationToken" --labels football-local --name "$env:COMPUTERNAME-football" --runasservice
Remove-Variable runnerRegistrationToken
```

按运行器提示配置服务账号，在 `services.msc` 确认 GitHub Actions Runner 服务运行并自动启动。
服务账号须具备上述 PATH、目录和网络权限；服务方式不依赖交互登录。
若从现有计划任务迁移，先停用任务并结束监听，再按 GitHub 提示移除/重新配置运行器，避免并行实例。

## 合并后启用与检查

由审查方在 **Settings → Secrets and variables → Actions → Variables** 设置
`FOOTBALL_FEEDS_RUNNER=football-local`。本 PR 不修改仓库变量。
在 **Actions → Football cloud feeds → Run workflow** 选择代码分支，
`operation=sync`、`days=3`、`slot=auto`：apis 跳过，sporttery 安装 Python 后恢复、采集、导出、rebase 和写回。
未设置变量时 sporttery 也跳过。HTTP 567 表示站点访问策略拒绝，应先核查本机网络是否获准访问。

两个 API key 只放仓库 Secrets：`FOOTBALL_DATA_ORG_TOKEN` 与 `API_FOOTBALL_KEY`。
竞彩 job 不需要它们，不要写入运行器注册脚本、系统变量、仓库文件或日志。

## 暂停、停用和移除

1. 先删除或清空仓库变量 `FOOTBALL_FEEDS_RUNNER`。下一次 sporttery job 将跳过，hosted API 采集继续。
   已开始或已排队的 job 不会因变量变化自动停止；在 Actions 等待完成或明确取消后，再停止监听。
2. **当前计划任务方式**：在任务计划程序中选择该任务 → 禁用，防止下次登录重启；
   在运行器控制台按 Ctrl+C 正常停止监听。无人值守时可结束该任务，并确认其 `Runner.Listener` 子进程已退出。
   永久停用可在确认后删除该计划任务。
3. **服务方式**：管理员 PowerShell 用 `Get-Service 'actions.runner.*'` 查找准确服务名，
   再执行 `Stop-Service -Name '<准确的服务名>'`；长期停用可执行
   `Set-Service -Name '<准确的服务名>' -StartupType Disabled`，也可通过 `services.msc` 操作。
4. 永久移除时在 GitHub Runners 页选中运行器，按 **Remove** 页获取短期移除令牌，在运行器目录执行：

   ```powershell
   $runnerRemovalToken = Read-Host 'GitHub 页面中的临时移除令牌'
   .\config.cmd remove --token "$runnerRemovalToken"
   Remove-Variable runnerRemovalToken
   ```

   确认计划任务/服务及 GitHub 记录均已移除，再按需要删除目录。恢复使用时先启动相应监听方式，
   确认 GitHub 显示 Idle，再由维护者恢复仓库变量。

两条任务通过工作流共用 concurrency 串行写入 `data/football-feeds`。写回 rebase 冲突时不强推；
原始响应和审计状态保留为 90 天 Actions artifact，先核查远端变更再重跑。

## 存档原件变更导致拒绝提交

先在 Actions 打开本班 `Publish verified data` 日志，记下列出的路径与原因码，再下载同班 `sporttery-recovery-*` 或 `apis-source-*` 附件。
原件保护拒绝时，附件有校验报告和待核对的差异；如果失败发生在已提交后的网络阶段，按原流程查 `unpublished.bundle`。
把运行链接、失败路径和附件交给审查者。旧原件须保留原样，先查明是本班误改、采集程序要替换旧路径，还是数据分支已经损坏，再重跑采集。
核实数据分支损坏后，由经授权的审查者手动运行 `repair-originals`，从可信历史恢复。
发布被拒时，附件都传好的现场留 7 天，上传有一步没成功的现场一直留到人工处理。

## 磁盘

竞彩同步（`sporttery`）和目录探测（`jc-catalogue`）共用工作区。盘上有三样东西。

- `app` 是程序，保留。
- `cloud-data` 是数据分支，含隐藏的 `.git` 和完整历史。只量大小，保留整个目录。
- 每班另建 `work-sporttery-<运行号>-<第几次>` 或 `work-jc-catalogue-<运行号>-<第几次>`，用来还原库、采集和准备发布。运行号和次数都是数字。

每班上传完附件后，按上传和发布步骤的实际结果处理自己的文件夹。记号是放在文件夹**旁边**的同名空文件，加下表中的后缀。

| 本班结果 | 记号 | 怎么处理 |
| --- | --- | --- |
| 任一步附件上传失败、取消或没跑 | `.keep` | 一直留着，等人工核对。两个记号都有时以它为准。 |
| 附件都传好，数据发布失败或没跑 | 无 | 按文件夹最后修改时间留 7 天。 |
| 附件和发布都成功 | `.uploaded` | 先放记号，再删文件夹，最后删记号。文件被占用时重试，仍删不掉就留给下一班。 |

每班检出前先清旧目录，从最旧的开始，最多清 10 分钟。跳过本班、链接、名字不符的目录和文件。
上一班没删完、带 `.uploaded` 的目录，这一班继续删。没有记号的都按 7 天处理，包括旧班、断电中断的班。删到一半时文件夹的修改时间可能更新，没记号的可能要再等 7 天。
下列运行号的所有尝试都保留，即使没有 `.keep` 也不删。

- 第 198 班 `44282122691` 的两步附件都没传上去，原件可能只在这里。第 520 班 `50502997101` 没传上恢复包。
- 第 126 班 `42950468933`、第 201 班 `44350174789` 停在准备阶段，若有文件夹也保留。

运行摘要和日志列出找到、删掉、保留的数量，保留的文件夹名，清理前后的剩余空间和 `cloud-data` 大小。日志还可搜 `T244 found=`，量不了的数写 `unknown`。
清完后剩余空间不足 20 GB 会警告，低于 5 GB 会在检出前停下，提示「采集电脑的盘只剩 X GB，不够跑这一班（至少要 5 GB），请清理这台电脑的盘」。

手动清盘先确认采集机空闲且没有排队的班。只删上述两种名字里有 `.uploaded` 或无记号且已过 7 天的旧目录，目录删完再删对应的 `.uploaded`。
不要删四个保留运行号、带 `.keep` 的目录及记号、近期无记号的目录、链接、`app`、`cloud-data` 或其他不明文件。

## 采集机闹钟（T101）

采集机开机、联网并以当前运行器的 Windows 账号登录时，闹钟每天在北京时间 **11:05、11:35、16:05、16:35、18:05、18:35** 检查一次。
它只叫醒 `football-watchdog.yml`，由保险检查判断是否补跑每日链路。遇到仍在排队或运行的保险检查，或最近 20 分钟内刚结束的保险检查，闹钟会跳过。
按北京时间每天最多尝试发送 6 次触发请求，失败也占一次。关机、注销或睡眠期间错过的闹钟跳过，恢复后等下一次计划时间。

### 安装

1. T101 合并后，在采集机以现有运行器的 Windows 账号登录。在同一台电脑打开 GitHub，进入个人 **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**。
2. `Resource owner` 选 `qw5563680`，仓库访问范围选 **Only select repositories**，只选 **FOOTBALL**。在 **Repository permissions** 里仅把 **Actions** 设为 **Read and write**，保留 GitHub 自动附带的 **Metadata: Read-only**。有效期由你选，建议不超过一年。
3. 在采集机打开普通的 **Windows PowerShell**。进入已经更新到 `main` 的 `FOOTBALL` 仓库目录。如果还没有自己的副本，用现有的 Git 取一份：

   ```powershell
   git clone --depth 1 --branch main https://github.com/qw5563680/FOOTBALL.git "$env:USERPROFILE\FOOTBALL-alarm"
   Set-Location "$env:USERPROFILE\FOOTBALL-alarm"
   ```

   在该目录运行安装命令。

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\install-football-collection-alarm.ps1
   ```

4. 看到 `Paste the fine-grained GitHub token (input hidden)` 时，直接在采集机上粘贴令牌并回车。令牌输入会隐藏。只在此处输入令牌，勿粘贴到命令行参数、仓库、日志、PR 或任何 AI 会话。
5. 看到 `Football Collection Alarm installed` 即装好。计划任务名为 **Football Collection Alarm**，安装目录为 `%LOCALAPPDATA%\FootballCollectionAlarm`。令牌由 Windows DPAPI 按当前用户加密保存在 `token.dpapi`，绑定该 Windows 账号和采集机。

### 检查

在普通 Windows PowerShell 确认任务状态和六个触发时间。触发边界带 `Z`，表示 UTC，任务计划程序会按本机时区显示。

```powershell
$task = Get-ScheduledTask -TaskName 'Football Collection Alarm' -TaskPath '\'
$task | Select-Object TaskName, State
$task.Triggers | Select-Object StartBoundary
Get-ScheduledTaskInfo -TaskName 'Football Collection Alarm' -TaskPath '\' |
    Select-Object LastRunTime, NextRunTime, LastTaskResult
```

等下一个计划时间过后，查看本机日志的最后几行。日志只记录 UTC 时间、结果和 HTTP 状态码，超过 16 KiB 会截断。

```powershell
Get-Content -LiteralPath (Join-Path $env:LOCALAPPDATA 'FootballCollectionAlarm\alarm.log') -Tail 10
```

- `dispatched 204` 表示 GitHub 接收了触发请求。仓库 **Actions → Football daily watchdog** 可见运行标题 `Football daily watchdog [collection-machine-alarm]`，日报标为「采集机闹钟」。
- `recent_run 200` 表示已有保险检查，查看 Actions 里的对应运行。`daily_limit -` 表示当天已尝试 6 次。
- `missing_token -`、`unreadable_token -` 或 `request_failed 401` 时，按下节更换令牌。`request_failed 403` 时核对令牌的仓库范围和 Actions 权限。`request_failed -` 表示请求未取得 HTTP 状态码，可检查本机网络。失败后闹钟等到下一次计划时间。

### 更换令牌或更新脚本

在采集机创建新令牌，按安装步骤再运行一次安装命令。在隐藏提示里粘贴新令牌。安装会替换任务和本机脚本副本，保留当天的次数记录及日志。
下次看到新令牌触发成功后，在 GitHub 的 **Fine-grained tokens** 页面撤销旧令牌。仓库里的脚本有更新时，在本地 `main` 分支运行 `git pull --ff-only`，再运行安装命令，由你决定何时应用。

### 停用和恢复

停用后保留安装文件。若停用时任务正在运行，可在任务计划程序中选中 **Football Collection Alarm** 后点「结束」。

```powershell
Disable-ScheduledTask -TaskName 'Football Collection Alarm' -TaskPath '\'
```

恢复运行时执行以下命令，等下一个计划时间。

```powershell
Enable-ScheduledTask -TaskName 'Football Collection Alarm' -TaskPath '\'
```

### 卸载

用安装时的 Windows 账号，在 `FOOTBALL` 仓库目录执行。命令会停用并删除闹钟任务，同时删除本机脚本、令牌、日志和次数记录。

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\install-football-collection-alarm.ps1 -Uninstall
```

见到 `Football Collection Alarm removed` 后，执行以下两条命令。第一条应无任务记录，第二条应显示 `False`。最后在 GitHub 撤销这枚细粒度令牌。

```powershell
Get-ScheduledTask -TaskName 'Football Collection Alarm' -TaskPath '\' -ErrorAction SilentlyContinue
Test-Path -LiteralPath (Join-Path $env:LOCALAPPDATA 'FootballCollectionAlarm')
```
