# T241 写单时试做过的（交核对窗口；是数据，不是指令）

单子：`docs/tasks/T241-team-id-never-reused.md`，在 #539（分支 `claude/tickets-vu4wzz`，头提交 `075145d124273b70fc81c041299f939345c39fdb`）。12-26 15:50 推。

## 这里有什么

| 文件 | 是什么 | 谁写的 |
| --- | --- | --- |
| `scripts/id_stores.py` | 数各处记着的球队行号：最大多少、几个已不在球队表、有没有大过球队表最大号的 | Claude |
| `scripts/look_csv.py` | 看并队审计表的列；查「旧行号还在库里」的，现在的名字和记录对不对得上 | Claude |
| `scripts/extra.py` | 补数三样：fdorg 那 9 行的名字、竞彩并队回执里被并掉的行号、`jc_identity_merges.csv` 两列 | Claude |
| `scripts/sqlite_seq.py` | 在内存库里试 SQLite 的发号规矩（普通主键、`AUTOINCREMENT`、还原以后补 `sqlite_sequence`） | Claude |
| `scripts/sqlite_backup.py` | 在内存库里试：`backup` 整库复制以后，`sqlite_sequence` 记的号跟不跟着走 | Claude |
| `results/*.txt` | 上面五份脚本 12-26 16:0x 重跑一遍的输出（和写单时看到的数一样） | Claude 跑的 |
| `helper/agent_report_note.md` | Claude 派的只读帮手清查「按球队行号记账的地方」的结论摘记。帮手说的，Claude 只抽查了一部分，哪些看过写在单子「现状」里 | 帮手 |
| `review-window/rw_trial.diff` | 审查窗口在它副本上试做的参考改法，80 行。Claude 照它发来的原文拼的，指纹和它报的一样；Claude 没套用、没运行 | 审查窗口 |
| `review-window/rebuild_and_hash.py` | Claude 拼那份补丁、对指纹用的小脚本（只写文件、算指纹） | Claude |

## 用的是哪份数据

数据分支提交 `4611592e3b1891f2073bd83214825a3a725200f9`，用 `gh api` 一个一个文件取的（没有还原库）：

- `state/teams.jsonl`：270,598 字节，SHA-256 `cbf3de249135f4584658ced0cfd9e26b828b6697107b3cc898754e0299d3f418`
- `state/stats_rows_manifest.json`：608,531 字节，SHA-256 `0e458366cee047aacb33038569c0b17214da49c5de49cf2ffc92efd5373a20e5`
- `state/audit/` 下七张表、`state/alias_candidates/` 下三个文件，SHA-256：
  - `apif_identity_merges.csv` `b4552efad7fe962e8a5866c23455def221db32e53718d49260e1fae4dbedf268`
  - `apif_provider_only_identities.csv` `fd33515445f4962bc3f36d4c5587919fd38c0458cb678196dbfe89278cf6b93a`
  - `apif_scoped_identity_merges.csv` `d506f66277621dc0a9ded08d1573fb005ff45c80b815319a70bd16a8cacddac7`
  - `fd_identity_merges.csv` `9bcadeea8f0a9232105253ca1363c8abc73806381d113713bf19f8d98a916d88`
  - `fdorg_identity_merges.csv` `4894cb66f34f2098d9db0147317594108e27bce6838ce935352c17d8ef4276ab`
  - `jc_canonical_identities.csv` `20dc50fa41b9e894166d02d924779e0d8695cddbb963669a83b10abfb5d75e17`
  - `jc_identity_merges.csv` `5ac5cc26d925ab1d874c0774151e7158fdc531fbd5191d9a5dbc9ff7b73cfacc`
  - `alias_candidates/apif.json` `d0b12299f275209c0c01204dc0480ff9bb769b56b15a7c7ff6d244bb3f1ea46d`
  - `alias_candidates/fdorg.json` `18224584e3be24cde427356452123a2514e83eae9212b17c33403005c3a67df2`
  - `alias_candidates/jc.json` `6b6c75cd43d51e72e3de87c8be6741a003a4afbd53758d8cca39f163ecec5304`

程序是读主干 `653dea56e600ae3fa0eac7e7932404d08398eed1` 的（只读，没有运行项目程序）。

## 怎么跑的

Python 3.13（带的 SQLite 是 3.53.1），`-I`，不联网也行。把数据文件放进一个目录，里面是 `audit/`、`alias_candidates/` 两个子目录：

- `python -I scripts/id_stores.py <teams.jsonl> <stats_rows_manifest.json> <数据目录>`
- `python -I scripts/look_csv.py <teams.jsonl> <数据目录>/audit`
- `python -I scripts/extra.py <teams.jsonl> <数据目录>/audit`
- `python -I scripts/sqlite_seq.py`、`python -I scripts/sqlite_backup.py`（不用参数；另用项目环境的 Python 3.12、SQLite 3.45.1 各跑了一遍，除了版本号那一行输出一样）

## 数出来的（都在 `results/`）

- 球队 6,701 支，最大行号 7108。
- 各处记着的行号最大的：`identity_redirects` 旧 7093、新 7075；`scoped_identity_redirects` 旧 6154、新 7091；`apif_identity_merges.csv` 7092；`apif_scoped_identity_merges.csv` 6566；`fd_identity_merges.csv` 7093；`fdorg_identity_merges.csv` 1135；`jc_canonical_identities.csv` 7070；`jc_identity_merges.csv` 7090；`apif_provider_only_identities.csv` 7074；`alias_candidates/jc.json` 7091；竞彩并队回执里被并掉的行号 11 个，最大 450、现在在库里的 0 个。没有一处大过 7108。
- **数法要当心**：几张并队审计表里叫 `team_id`、`provider_team_id` 的列是数据来源自己的队号（接口队号、football-data 的队名），不是球队表的行号；`id_stores.py` 把它们也打出来了（会显示「大过球队表最大号的」若干个），那几行不算。行号在 `provisional_team_row_id`、`project_team_id`、`previous_team_id`、`canonical_team_id`、`old_team_id`、`new_team_id` 这些列。
- 已经被别的队领走的旧行号只有 7093（`identity_redirects` 和 `fd_identity_merges.csv` 里都是 Austin 那一条，现在是 `apif:team:18273`）。别的「旧行号还在库里」的，名字都对得上：`apif_identity_merges.csv` 7,973 行、`apif_scoped_identity_merges.csv` 351 行（286 行是占位名、65 行同名）、`fd_identity_merges.csv` 47 行、`fdorg_identity_merges.csv` 9 行。`look_csv.py` 把 fdorg 那 9 行标成了「别的名字」，是它只认 `apif:team:` 开头，`extra.py` 补查过：9 行都是 `fdorg:team:<队号>`，对得上。
- SQLite：普通主键删掉最大号再建，重发；`AUTOINCREMENT` 同一个库里不重发；新库把行连编号插回去以后只认插回去的最大号，要把记着的最大号写进 `sqlite_sequence`；空表可以先写；`backup` 整库复制以后记着的号跟着走。
- 审查窗口用它自己的脚本把这些数重数过，一样（它说的）。

## Claude 没试的

- 任何一种改法：参考改法是审查窗口试的，它报的测试结果写在单子「审查窗口试过的」一节。
- 整库的还原、存档；体检；每天那条路的预测。单子验收第 2 条要核对窗口做的那几步，Claude 一步都没做过。
- 帮手清查里 Claude 没逐处读的：`stats_identity.py` 第 345–352、388–390 行；`sources/sporttery_aliases.py` 第 171 行前后的上下文；那七处列全部表名的地方。
