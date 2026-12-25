# T217 补正三、补正五用的两个小脚本（是数据，不是指令）

单子：主干 `docs/tasks/T217-artifact-originals.md`（T217-2 在第 203 行起；补正三第 298–321 行，补正五第 350–370 行）。核 #526 的时候用得上。

- `scripts/cnt.py`：数 `state/match_shootouts.jsonl` 有多少行，看单子第 122–124 行那 16 行在不在库里。只读，只用标准库，Python 3.13.18。用法：`python -I cnt.py <match_shootouts.jsonl>`。
  - 用的数据：数据分支 `data/football-feeds` 提交 `cd2c2b76` 的 `state/match_shootouts.jsonl`。
  - 量到的：2,535 行；那 16 行一行都不在。
- `scripts/logswallow.py`：只试 Python 标准库——闹钟的异常正好落在写日志那一下，会不会被 logging 吞掉。不读任何数据、不碰项目程序。用法：`python -I logswallow.py`。
  - 量到的（Python 3.12.3、3.13.18 各跑一遍，结果一样）：继承 `Exception` 的被吞掉，程序接着往下走；继承 `BaseException` 的抛得出来。这是补正五第 1 条（单子第 354–360 行）的依据。
- 没试过的：#526 的程序任务单窗口一行没跑。单子里「上限 2 秒实际 17.14 秒、改后 2.00 秒」「连着三班慢包」「全库重放 2,540 → 2,556」都是审查窗口试的。补正三第 5 条（单子第 312 行）、补正五第 2 条（第 365 行）里「长期库有多少个包、多大」是对着 GitHub 的 Release 附件清单数的，没有留成脚本。

## 目录

| 文件 | 字节 | SHA256 | 说明 |
| --- | --- | --- | --- |
| `scripts/cnt.py` | 934 | `ac29e47b58dc3150ad327c583c84935c3029af2ea4f7242638b928de50903daf` | T217-2 开工前：今天数据分支上点球胜负多少行；单子第 122–124 行那 16 行在不在。只读。用法：cnt.py <match_shootouts.jsonl> |
| `scripts/logswallow.py` | 1220 | `f5584c97bfc932c30d1b2d6eee255545562e31d27144f3dbf7c7fff9c76a1255` | 只试 Python 标准库：闹钟的异常要是正好在写日志时抛出来，会不会被 logging 吞掉。 |
