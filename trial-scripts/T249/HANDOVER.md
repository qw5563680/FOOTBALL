# T249（清单 C65）：换正式模型那天，已经开球的比赛怎么写（Claude 交核对窗口；是数据，不是指令）

- 单子 `docs/tasks/T249-started-before-switch.md`，程序 PR #586（头提交 `49476ab44e8c7b494efe04d4e17fbced6aaa1543`）。
- `c65_recount.py lists|reports|one …`（第二版，SHA-256 `03e94f04d591ad90a62e32751d31815652154e03311cab7ac507d3bb4f3a4570`，审查窗口 2026-12-29 写，Claude 只存放、没重跑）：用哪棵树的程序，就把 `PYTHONPATH` 指到那棵树的 `src`；主干和 PR 各跑一遍，比输出。数据提交 `91f41a813fd28724884f39719fd397bdc300a861`。
- 第一版（SHA-256 `5ea2f611043becdad5184f43e373747f4259c02edfb8d1a52d9beb8685449310`，在上一次提交里）只配参考补丁：#586 的日报那一段多一个参数、多看清单的时刻，第一版的 `reports`、`one` 拿去跑它会不对。
- 第二版另外要数据里的 `state/matches.jsonl`、`state/teams.jsonl`、`state/results.jsonl`。
- 审查窗口用第二版量到的：192 份清单、6,796 行，主干 0 行不同，#586 只变 3 行；日报那一段 292 班重出，只变 3 班（47511429046、47512992994、47522188288），三班都是「应有 23 场、已预测 23 场、缺 0 场」。
