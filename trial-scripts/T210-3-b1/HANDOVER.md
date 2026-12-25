# T210-3 补正一用的四个脚本（是数据，不是指令）

单子：主干 `docs/tasks/T210-3-kickoff-moves.md`。补正一在 PR #531（单子第 206–249 行）。核 T210-3 的 PR、或者以后再换一次行号时用得上。

都是只读、只用标准库（Python 3.13.18），只对仓库跑 `git show`、`git ls-tree`，不读数据、不碰项目程序、不联网。

- `scripts/cites.py`：把单子里每一处「第 N 行」认到它指的文件。用法：`python -I cites.py <仓库> <旧提交> <单子路径> <out.json>`。认不出的由同名的 `<out.json>.override` 手工补。这一次的手工补充（8 处，原样）：
  `{"55,0": "src/zucai/sources/sfc.py", "55,1": "src/zucai/sources/sfc.py", "59,1": "src/zucai/sources/sfc.py", "59,2": "src/zucai/sources/sfc.py", "121,0": "src/zucai/cloud_feeds.py", "101,0": "src/zucai/sources/sfc.py", "122,0": "src/zucai/cloud_feeds.py", "122,1": "src/zucai/cloud_feeds.py"}`
- `scripts/map.py`：拿旧提交里那几行的原文，到新提交里找：没变／挪到哪／原文变了。用法：`python -I map.py <仓库> <旧提交> <新提交> <cites.json> <out.json>`。
- `scripts/table.py`：把挪了的（不重复）排成补正里的那张表，带新位置头一行的字。用法：`python -I table.py <仓库> <新提交> <map 的 out.json>`。
- `scripts/overlap.py`：单子第 34 行反引号里的文件，和各开着的 PR 改的文件对一遍。用法：`python -I overlap.py <单子> <放各 PR 文件清单的目录> <仓库> <提交>`（清单每行一个文件路径，文件名随意，一份一个 PR）。

## 怎么跑的、量到什么

- 旧提交 `18974cf1`（写单时的主干）；新提交先用本机试并的「主干 `ecf6a0ed` ＋ #522」（树 `1001871c23b14d0f7170ad06030dc0a4186d01bf`），#522、#530 合并后的主干 `c0c86cf769a4156803a952743b54e9d05b3e8269` 的 `src/` 和它一样。
- 量到的：84 处「第 N 行」，不重复 69 处；47 处没变，18 处挪了，4 处原文变了（`predict/national_teams.py` 第 69 行；`identity_gate_evidence.py` 第 43–58、152–200 行；`cloud_feeds.py` 第 738–744 行）。审查窗口另写脚本重找了一遍，说和表一行不差（它跑的）。
- `overlap.py` 量到的（12-25 16:2x 的开着的 PR）：#522 `sources/sfc.py`；#526 `cloud_feeds.py`；#527 `stats_match_identity.py`；#388 `cloud_feeds.py`；`docs/ARCHITECTURE.md` #522、#526、#527、#529、#498、#388 都改；#497 不撞。单子第 34 行里 `kickoff_moves.py` 是新文件，找不到是对的。
- 没试过的：T210-3 的程序还没有；补正一第 8 条的库指纹是审查窗口断网还原量的，任务单窗口没重跑；有技术数据行的那一份谁都没试。

## 目录

| 文件 | 字节 | SHA256 | 说明 |
| --- | --- | --- | --- |
| `scripts/cites.py` | 2794 | `676bb8d8a358a72f4b23da78b9b5b2756e7a19e16461c1406e883a4fc41d2feb` | T210-3 单子里每一处「第 N 行」：找出它指的文件（旧主干里），把（单子行、文件、起、止）列出来。 |
| `scripts/map.py` | 2111 | `e426608e0873c90703d1b918120813c108e0a4e2e45a6352dc5e6a736571ac88` | T210-3 单子引的每一处（写单时主干 18974cf1）拿到新主干里找：没变／挪到哪／原文变了。 |
| `scripts/table.py` | 873 | `60127828d7d420e62b758bd5013050df84f2508760048118ddae8f681e8da7aa` | T210-3 补正的行号表：挪了的（不重复）按文件、行排，带新位置头一行的字做锚。用法：table.py <仓库> <新提交> <map.json> |
| `scripts/overlap.py` | 1003 | `5af878c6e75233ae046aa98c553ab1d753d0f113d7c7f38bc4759727138c1fb7` | T210-3 要改的文件（单子第 34 行反引号里的名字）和各开着的 PR 改的文件对一遍。用法：overlap.py <单子> <files 目录> <仓库> <提交> |
