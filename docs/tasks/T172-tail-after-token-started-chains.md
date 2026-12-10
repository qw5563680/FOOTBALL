# T172 用运行自带钥匙启动的整条链跑完后，照样接上补采

## 来源

12-08 北京 06:04，第 407 班（[运行 47917513147](https://github.com/qw5563680/FOOTBALL/actions/runs/47917513147)）跑完。这一班结果成功，日报也正常，可跑完后补采一直没有启动。

Claude 06:15 在窗口把原因、影响和修法告诉了所有者，并抄送讨论窗口。所有者随后回（Claude 06:22 收到）：

> 修，写 T172 任务单。

## 怎么交

一个 PR，由 Codex 做。

| 分支 | PR 标题 | 什么时候合并 |
| --- | --- | --- |
| `codex/T172-tail-after-token-started-chains` | `【AI交接】T172: 自带钥匙启动的整条链跑完后照样接上补采` | 现在就能开工，和 T170 不改同一批文件；过审后按「攒一批再合并」，由所有者定哪天合并 |

## 现状（主干 `2feb0a66`）

### 一、补采只认「每日工作流跑完」这一个信号

- **入口**：`.github/workflows/football-stats-tail.yml` 只有 `workflow_run` 一个入口（第 2–6 行）。「Football cloud feeds」在 `main` 上跑完，补采就启动。
- **放行那一步**：`admission`（第 13–28 行）先看触发它的那一班是不是本仓库的、是不是定时或手动启动的，再跑 `python3 -m zucai.stats_tail admit`。时限 5 分钟（第 16 行）。
- **放行的判断**：`src/zucai/stats_tail.py` 第 156 行 `main()`。
  - 事件不是 `workflow_run` 就不放行（第 162 行）。
  - 从事件里取出那一班（第 164 行），下面三条都满足才放行（第 167–171 行）：
    - 距下一班超过 20 分钟（第 34 行 `next_daily`）；
    - 第 129 行 `daily_source()` 认定那一班是 `main` 上已跑完、没取消也没跳过的定时班或手动整条链，而且日报那一步跑过（成功、失败都算）；
    - 第 101 行 `queue_waiting()` 查不到别的写数据运行在排队。
- **采集那一步**：`src/zucai/cloud_stats.py` 第 49 行 `require_actions()` 还要再核一次启动方式，第 54 行规定 `tail` 只允许 `workflow_run`。
- **文档**：`README.md` 第 555–556 行、`docs/ARCHITECTURE.md` 第 922–923 行，写的都是「每日工作流跑完后启动补采」。

### 二、有两种整条链是用运行自带的钥匙启动的

GitHub 给每次运行发一把自带的钥匙（`GITHUB_TOKEN`）。用它启动的运行，页面上显示「Manually run by github-actions[bot]」，运行记录里的 `actor` 是 `github-actions[bot]`。

1. **时间门另起的那一班**：`.github/workflows/football-feeds.yml` 第 113 行起的 `dispatch-gated-daily`。
   - 15:40 那档定时（`40 7 * * *`），或者手动 `daily` 加 `gate=true`，时间门判定要提前跑时，用自带钥匙另起一班整条链（`operation=daily`、`gate=false`）。
   - 这是 T164-5 加的（[#375](https://github.com/qw5563680/FOOTBALL/pull/375)，提交 `25a5f450`），为的是空班不占写数据的锁。
2. **看门狗补跑的那一班**：
   - 相关代码：`.github/workflows/football-watchdog.yml` 第 36–40 行；`src/zucai/watchdog.py` 第 80 行 `decide()`、第 181 行 `dispatch()`。
   - 某一档既缺定时班、也缺手动整条链时，看门狗用自带钥匙补一班（下面是北京时间，括号里是 UTC）：
     - 10:40（02:40）、17:40（09:40）两档补 `daily`；
     - 15:40（07:40）那档补 `daily` 加 `gate=true`，再由时间门另起一班，就是上面第 1 种。
   - 17:40 那档只缺预测时，看门狗补的是 `predict`，不是整条链，不在本单范围。

### 三、实测：这种班跑完，补采不启动

| 那一班 | 启动者 | 跑完（UTC） | 补采 | 补采创建（UTC） |
| --- | --- | --- | --- | --- |
| [47683627346](https://github.com/qw5563680/FOOTBALL/actions/runs/47683627346) 定时 | qw5563680 | 12-06 19:27:33 | [47691567252](https://github.com/qw5563680/FOOTBALL/actions/runs/47691567252) | 19:27:36 |
| [47760024312](https://github.com/qw5563680/FOOTBALL/actions/runs/47760024312) 手动 | qw5563680 | 12-07 07:50:01 | [47775061184](https://github.com/qw5563680/FOOTBALL/actions/runs/47775061184) | 07:50:04 |
| [47790917245](https://github.com/qw5563680/FOOTBALL/actions/runs/47790917245) 手动 | qw5563680 | 12-07 10:44:55 | [47803208291](https://github.com/qw5563680/FOOTBALL/actions/runs/47803208291) | 10:44:59 |
| [47816213423](https://github.com/qw5563680/FOOTBALL/actions/runs/47816213423) 定时 | qw5563680 | 12-07 13:23:00 | [47829960864](https://github.com/qw5563680/FOOTBALL/actions/runs/47829960864) | 13:23:06 |
| [47917469245](https://github.com/qw5563680/FOOTBALL/actions/runs/47917469245) 时间门（定时） | qw5563680 | 12-07 20:58:30 | [47917532053](https://github.com/qw5563680/FOOTBALL/actions/runs/47917532053)：放行没过（时间门这一班没有日报那一步），没采 | 20:58:34 |
| [47917513147](https://github.com/qw5563680/FOOTBALL/actions/runs/47917513147) 时间门另起 | github-actions[bot] | 12-07 22:04:11 | 没有 | — |

- 到 12-07 22:25:59 UTC，也就是第 407 班跑完 21 分钟后，补采还是没有启动。
- 第 407 班和前面手动启动的两班比，分支（`main`）、事件（`workflow_dispatch`）、结论（`success`）都一样，只差启动者。
- GitHub 的说明（[Triggering a workflow from a workflow](https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/triggering-a-workflow)）说：用自带钥匙触发的事件，不会再启动新的运行；只有 `workflow_dispatch`、`repository_dispatch` 例外，总会启动。说明里没有直接写到 `workflow_run`，本单以上表的实测为准。

### 四、影响

- 每天的预测和日报不受影响。
- 补采少跑：
  - **平常**：每天少半小时左右，即 15:40 那档提前跑完后、到 17:40 那一班之前这段。补采要在下一班前 20 分钟停。
  - **定时晚点、或看门狗补跑的日子**：一次就少补一整次。12-08 那次从北京 06:04 到 10:20（10:40 那班前 20 分钟），约 4 小时 16 分。
  - 补采还在补往年的技术数据和人员表（T170 等的转会、名单、教练），少补就晚到。

## 范围

1. **这两种班跑完，补采照样接上。**
   - 推荐做法（GitHub 允许用自带钥匙「手动启动」别的工作流）：
     - `football-stats-tail.yml` 加一个手动入口（`workflow_dispatch`），带两个输入：要接的那一班的运行号、第几次尝试（attempt）。
     - `football-feeds.yml` 的整条链（`operation=daily`、`gate=false`）由 `github-actions[bot]` 启动时（`github.actor`），在整条链最后加一步：用自带钥匙手动启动 `football-stats-tail.yml`（`ref: main`），把本班的运行号和 attempt 传过去。
     - 这一步排在 `digest`（第 1200 行，含第 1279 行的模型打包）跑完之后。`digest` 被跳过、或整条链被取消时，这一步不跑。
     - 这一步只要 `actions: write` 权限，只给这一个 job。摘要写明叫起了哪一次补采，GitHub 接口调用次数照 `dispatch-gated-daily` 的写法记。
     - 叫起补采失败时，摘要写明原因，但不让整条链变成失败：日报早已发出，预测不受影响。
     - 定时班和所有者账号启动的班不加这一步，照旧走 `workflow_run`。
   - 实现者有更简单、同样可靠的办法也可以用，在 PR 里写明理由。但不能用个人令牌、GitHub App 或别的新密钥，不要所有者另外配任何东西。
2. **放行检查和现在一样严。** 从手动入口进来的补采，放行前：
   - 按运行号和 attempt 从 GitHub 读那一班。必须是本仓库「Football cloud feeds」在 `main` 上的运行，启动者（`actor`）是 `github-actions[bot]`。
   - 那一班还没跑完，就等它跑完：最多等 10 分钟，每次查隔 15 秒以上，查了几次写进摘要，`admission` 的时限跟着调。等满 10 分钟还没跑完就不放行，摘要写明原因。
   - 跑完以后，照现在的三条判：距下一班超过 20 分钟；`daily_source()` 的各项都满足；没有别的写数据运行在排队。
3. **同一条链最多接一次补采。**
   - 所有者账号启动的链（定时、手动）：照旧只走 `workflow_run`。手动入口拿到这种链的运行号，不放行。
   - `github-actions[bot]` 启动的链：只走手动入口。万一 GitHub 以后也为这种链发 `workflow_run`，那一路不放行。判断看运行记录里的 `actor`（第一次启动的人），不看重跑的人。
   - 手动入口里，同一个运行号的同一次 attempt 已经有一次补采放行通过的，不再放行。做法由实现定，例如把运行号和 attempt 写进补采的运行标题，放行前查一遍。
4. **采集那一步认得手动入口。** `cloud_stats.py` 的 `require_actions()` 让 `tail` 也接受 `workflow_dispatch`。补采工作流的 `collect` 只在放行通过后才跑，现在就是这样，保持不变。`daily`、`backfill` 两种不变。
5. **文档。** `README.md` 第 555–556 行、`docs/ARCHITECTURE.md` 第 922–923 行改写成下面几句：
   - 补采有两个入口：所有者账号启动的整条链跑完后由 `workflow_run` 接；自带钥匙启动的整条链（时间门另起、看门狗补跑）在最后一步手动启动补采。
   - 两个入口的放行检查相同，同一条链只接一次。
   - 表结构不变，在文档里写明不变。
6. **测试（离线）。**
   - **工作流结构**：沿用 `tests/test_early_schedule_workflow.py` 的 `run_job_conditions` 和 `tests/test_t139_tail_workflow.py` 的读法。
     - 叫起补采那一步，只在 `github-actions[bot]` 启动的 `daily`（`gate=false`）整条链里跑。这些都不跑：定时三档；所有者手动的 `daily`；`daily` 加 `gate=true` 的时间门那一班；`predict` 等其他操作。
     - 这一步排在 `digest` 之后；`digest` 被跳过时不跑；整条链被取消时不跑。
     - 只有这一个 job 有 `actions: write`。整条链的写数据锁不变，还是整个运行持有 `write-football-feed-data`。
     - `football-stats-tail.yml` 的 `workflow_run` 入口原样保留，新加的手动入口带运行号和 attempt 两个输入，`collect` 的锁和 `queue: max` 不变。
   - **放行**：照 `tests/test_t139_tail_workflow.py` 第 99 行那样构造 GitHub 回答，下面各一例。
     - 自带钥匙启动、已跑完、日报跑过：放行。
     - 先在跑、等着等着跑完了：跑完后放行。一直不跑完：等满 10 分钟不放行。用假时钟，不真等。
     - 取消、跳过、日报没跑、距下一班不到 20 分钟、有别的写数据运行排队：都不放行。
     - 手动入口拿到所有者账号启动的链：不放行。
     - `workflow_run` 来自 `github-actions[bot]` 启动的链：不放行。
     - `workflow_run` 来自所有者账号启动的链：和主干一样，现有用例照过。
     - 同一个运行号、同一次 attempt 第二次从手动入口进来：不放行。同一个运行号的下一次 attempt：照常判。
     - 运行号指向别的工作流、别的分支或别的仓库：不放行。
   - **采集那一步**：`require_actions("tail")` 接受 `workflow_run` 和 `workflow_dispatch`；其他事件、或不在 Actions 里，照旧拒绝。`daily`、`backfill` 照旧。

## 不做

- 不改补采本身：采什么、先后、每批保存、240 分钟时限、1,000 次额度留量、停的条件都不变。
- 不改写数据的锁，不改时间门的判定，不改看门狗什么时候补跑、补什么。
- 不改每天的预测、日报、模型和记分板。
- 不加个人令牌、GitHub App 或别的新密钥，不改仓库设置。
- 12-08 少补的那几小时不追补，也不为补采另跑整条链。
- 开发环境不发真实请求。测试只用离线构造的 GitHub 回答。

## 验收标准

1. **离线**：范围第 6 条的测试通过；现有测试全部通过；`ruff check src tests`、`ruff format --check src tests` 通过。
   重点看这几个测试文件：`tests/test_early_schedule_workflow.py`、`tests/test_t139_tail_workflow.py`、`tests/test_t139_tail.py`、`tests/test_t164_tail_checkpoints.py`、`tests/test_t85_watchdog.py`、`tests/test_daily_chain_workflow.py`。
2. **写给 Claude（合并前）**：断网核对，用真实运行记录。
   - Claude 先从 GitHub 取下两班的运行记录和各 job 的结论，存成离线样本。样本只放在 Claude 自己的工作目录，不进仓库。
     - 第 407 班：47917513147，`github-actions[bot]` 启动。
     - 12-07 13:23 跑完的那一班：47816213423，定时。
   - 用 PR 代码判放行，「现在」固定成同一个时间，排队为空：
     - 第 407 班：从手动入口进来放行，从 `workflow_run` 进来不放行。
     - 47816213423：从 `workflow_run` 进来放行，和主干代码的结论一样；从手动入口进来不放行。
   - 用工作流结构测试的读法核对：第 407 班那种启动方式会跑叫起补采那一步；定时班、所有者手动的整条链不跑。
3. **写给 Claude（合并后）**：确认运行不另外触发，等它自然出现。
   - 合并后第一次由 `github-actions[bot]` 启动的整条链（时间门另起或看门狗补跑）跑完后，几分钟内有一次补采启动。
     - 放行通过的：正常采集、保存。记下运行号、开始时间、请求数、补上的场数。
     - 距下一班不到 20 分钟而没放行的，也算对，照实记下。
   - 合并后第一次定时或所有者手动的整条链跑完后，补采照旧启动，而且只启动一次。
   - 两种都看到，而且没有一条链接了两次补采，再在 PR 上发回执。

## 和别的单子的关系

- T170（[#388](https://github.com/qw5563680/FOOTBALL/pull/388)）改的是模型代码，和本单不改同一批文件，可以同时做。
- 本单修的是 T164-5 带来的一处漏洞。T164-5（[#375](https://github.com/qw5563680/FOOTBALL/pull/375)）的合并后验收照它自己的第 7 条做，回执里写明这处漏洞交给 T172 修。
