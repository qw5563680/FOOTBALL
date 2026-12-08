# T174 人员数据过了保存点接着写：补采采人员数据不再存档失败

## 来源

Codex 在 T173 的 PR（[#392](https://github.com/qw5563680/FOOTBALL/pull/392)）说明最后一段写了：人员数据采集存过一个保存点以后，再写数据库就报错。

Claude 在主干 `a65e7e88` 和 #392 的 `c3cb7164` 上断网复现，结果一样（[#392 合并前核对](https://github.com/qw5563680/FOOTBALL/pull/392#issuecomment-7513697327)「另外」一段）。12-08 北京 18:16 Claude 在窗口把原因和影响告诉了所有者，并抄送讨论窗口。所有者回（Claude 18:32 收到）：

> 修，写 T174 任务单

## 怎么交

一个 PR，由 Codex 做。

| 分支 | PR 标题 | 什么时候合并 |
| --- | --- | --- |
| `codex/T174-people-checkpoint-session` | `【AI交接】T174: 人员数据过了保存点接着写` | 现在就能开工。和 T173（#392）同一天合并：T173 一合并，补采就会采人员数据，没有本单，第一个保存点之后就存档失败 |

## 现状（主干 `a65e7e88`）

### 一、毛病在哪

- `src/zucai/stats_people_queue.py` 第 299 行 `collect_people()`：整段人员采集都在第 310 行同一个 `session_scope(engine)` 里。
- `src/zucai/db.py` 第 123–133 行 `session_scope()`，第 129 行是 `with Session(engine, expire_on_commit=False) as session, session.begin():`。
- 第 312–315 行 `flush_completed()`：先 `session.commit()`，再写审计（`write_audit(audit, notes)`），清空 `notes`。
- 每采完一个「队＋端点」，第 429–430 行调 `save_completed(flush_completed)`，也就是 `src/zucai/stats_batch.py` 第 1237–1250 行。离上次保存满 50 个请求（`stats_tail.CHECKPOINT_REQUESTS`）或 15 分钟（`CHECKPOINT_INTERVAL`），就先 `flush()`，再 `save_archive(final=False)` 存一个保存点。
- 第一次保存时，`session.commit()` 把 `session.begin()` 开的事务交掉了。之后这个会话再写（`ingest_people_pages()`）或再提交（下一次 `flush_completed()`），SQLAlchemy 报：
  `InvalidRequestError: Can't operate on closed transaction inside context manager`。
- 这个错谁都不接：
  - `collect_people()` 只接 `TailPaused`、`StatsStopped`、`QuotaExceeded`，和 `ValueError`、`TypeError`、`KeyError`。
  - `stats_batch.py` 第 942 行 `collect_tail_people()` 也不接。
  - 错一直传到 `collect_batch()` 外层（第 1414–1420 行），结果是 `archive_failed`、`tail_stop="archive_failed"`，日报记存档失败。
- 第一个保存点存进去的留着。之后采的没有存下：请求花了，数据没进来，下一次补采重采。

### 二、为什么以前没出事

- T141 加的那道关一直挡着人员数据，补采没走到这一步。那道关 T173 要拆。
- 现有测试 `tests/test_t164_tail_checkpoints.py` 的 `test_checkpoint_waits_until_all_pages_of_a_team_endpoint_are_saved` 只采一个端点。存完第一个保存点，就因为有排队的运行（`queued`）停了，没有走到「存过以后接着写」。

### 三、Claude 的复现（断网）

- 用现有测试的夹具：
  - `tests/test_t164_tail_checkpoints.py` 的 `checkpoint_run`，每个请求后都存一个保存点；
  - `tests/test_t141_people_tail.py` 的 `people_response`。
- 一个队（`TeamScope(47, …)`），三个端点，没有排队的运行（`waiting` 一直是 False）。
- 主干和 #392 结果一样：
  - 只发了 `coachs`、`transfers` 两个请求，`players/squads` 没发；
  - 存了 1 个保存点（1 个请求）；
  - 然后 `archive_failed`，错就是上面那个。
- 调用栈（主干行号）：`stats_people_queue.py` 第 430 行 → `stats_batch.py` 第 1249 行 `flush()` → `stats_people_queue.py` 第 313 行 `session.commit()`。

### 四、影响

- T173 合并以后，补采会走到人员数据。Claude 用 #392 的代码在第 33 次补采开始时的数据（`cf47ee15`）上算过：要问的球队 2,537 支，每队三个端点，至少约 7,600 个请求。
- 不修：
  - 每次补采最多存下第一个保存点（约 50 个请求），然后存档失败。
  - 一天 2–3 次补采，人员数据要 50 到 70 多天才采完。
  - 这期间往年一场也补不上：人员数据排在往年前面。
  - T170（[#388](https://github.com/qw5563680/FOOTBALL/pull/388)）的真实回放也一直等。
- 修好：照补采按北京日记的请求数（12-05 7,953 个、12-06 3,578 个），人员数据一两天采完，接着补往年。这是估算，没验证。

## 范围

1. **过了保存点接着写。** 一次补采里，人员采集可以跨过任意多个保存点。每个保存点之后照常写库、写审计，直到采完或照规矩停下。
   - 每个保存点存进去的三样要一一对上：数据库里的人员行、审计（`state/audit/stats_ingest_audit.csv`）、原件（审计里的指纹和存进 Release 的原件一致）。
   - 怎么改由 Codex 定，例如每次保存后开新的事务或新的会话。选哪种、为什么，写在 PR 里。
   - 只改 `src/zucai/stats_people_queue.py`：
     - 不改 `src/zucai/db.py` 的 `session_scope()`，别处都在用；
     - 不改 `src/zucai/stats_batch.py`，T173 在改它。
     - 非改不可的，停下来在 PR 里说明，由所有者定。
   - 停下时照旧：
     - 限速、额度保底、离下一班 20 分钟、有排队的运行等，照 T139、T164 的规矩停。
     - 已采完的「队＋端点」提交、写审计。
     - 分页没采完的，照旧记「补采停止，分页待续」。
   - 出错的照旧：`ValueError`、`TypeError`、`KeyError` 记成 `error` 或 `unsupported`，接着采下一个。
2. **测试（离线）**：下面各一例，保存点设成每个请求一次（照 `checkpoint_run`）。
   - 一个队三个端点，没有排队的运行：
     - 三个请求都发出；
     - 没有 `archive_failed`；
     - 存下的人员行、审计、原件指纹对得上。
   - 有行的页（`data/fixtures/t141/` 里 47 队的教练、转会、名单样本）和空页混着，两个队六个端点：都发出，每样的行数对。
   - 一个端点分两页（照现有用例），后面还有别的端点：两页照旧一起存，之后接着采。
   - 存过保存点以后被叫停（有排队的运行；额度保底）：
     - 停得干净，`tail_stop` 照实写；
     - 再跑一次补采，从没采的接着采，不重采已存的。
   - 采到最后一个端点正好存一个保存点：结尾照常收尾，行和审计都不重复。
   - T141、T164 现有的用例照过；T173 先合并的，合并主干后连 `tests/test_t173_tail_queue.py` 一起照过。要改的写明原因。
3. **文档**：`docs/ARCHITECTURE.md` 补采保存点那一段（第 925 行附近）补一句：人员采集可以跨多个保存点，每个保存点的人员行、审计、原件一一对上。表结构不变，写明不变。

## 不做

- 不改人员数据的采法、范围、刷新周期、每端点最多五页（T141）。
- 不改保存点的条件（50 个请求或 15 分钟）。
- 不改补采的先后、停的条件、时限、额度保底；不改 T172 的入口和放行；不改 T173 拆的那道关。
- 不改 `db.session_scope()`；不改表结构。
- 不为本单另跑补采，也不另跑整条链。
- 开发环境不发真实请求，测试只用离线样本。

## 验收标准

1. **离线**：范围第 2 条的测试通过；现有测试全部通过；`ruff check src tests`、`ruff format --check src tests` 通过。
   重点看：`tests/test_t141_people_tail.py`、`tests/test_t141_people_store.py`、`tests/test_t164_tail_checkpoints.py`；T173 先合并的，加 `tests/test_t173_tail_queue.py`。
2. **写给 Claude（合并前）**：断网，用测试夹具，不发真实请求。
   - Claude 的复现用例（一个队三个端点、每个请求都保存、没有排队的运行），主干和 PR 代码各跑一次：
     - 主干照旧只发 2 个请求，以 `archive_failed` 停；
     - PR 代码三个请求都发出，没有 `archive_failed`，每个保存点里的人员行、审计、原件指纹对得上。
   - 保存点按正式的 50 个请求：40 个队，每队三个端点，共 120 个请求，跨两个保存点再到结尾。PR 代码同样全发出、对得上。
3. **写给 Claude（合并后，和 T173 一起）**：确认运行不另外触发，等它自然出现。
   - T173、本单合并后，第一次走到人员数据的补采：
     - 跨过至少一个保存点，没有 `archive_failed`；
     - 三张人员表有行，审计和原件指纹对得上；
     - 记下请求数、保存点个数。
   - 本单的回执和 T173 第 3 条的回执一起做，各发在自己的 PR 上。

## 和别的单子的关系

- T173（#392）改 `stats_batch.py`，本单改 `stats_people_queue.py`，代码文件不重叠，可以同时做。
  - 两边都可能改 `docs/ARCHITECTURE.md`，各改各的小节；后合并的一个合并主干后重跑测试。
  - 两边同一天合并。T173 先过审的，等本单。
- T172（#390）改 `stats_tail.py`、`cloud_stats.py` 和两个工作流，不重叠。
- T170（#388）的真实回放，等人员数据采到以后再做。
