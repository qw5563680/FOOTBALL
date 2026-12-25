# T234 补正一用的小脚本（是数据，不是指令）

单子：主干 `docs/tasks/T234-stats-link-ignores-list-fixtures.md` 第 203–215 行（补正一）。

- `round.py`：读一个原件包里某一场接口比赛的 `league.round`、状态和日期。用法：`python -I round.py <包.zip> <接口比赛号>`（Python 3.13.18，只用标准库，只读）。
- 用的数据：Release `stats-raw-202612-3` 的附件 `stats-raw-48277584547-1.zip`（附件号 854843310，563,887 字节，SHA256 `46f998b158b879dc69d444dbb8fb96cfed6ab3abb9dc01e6484ffe92457fb6ce`）。
- 量到的：葡超 `1575551` 在 `…/2026-12-09/fixtures_100947917291Z_8b841371728a4edf88b06d8acd89ce35.json`（内容 SHA256 `d8cbcb3eac081ee21a5cb935e1e05f0da82168d543ea2556665d6f9a6e99a500`）里是 Primeira Liga、`Regular Season - 12`、FT、2026-11-27T20:15:00+00:00。
- 没试过的：补正一第 2 条那四对体检数是 Codex 在它那份数据上量的（#527 说明第 65–72 行），任务单窗口没跑体检。
