# T197 补正一：写单时试做用的脚本（Claude，2026-12-26）

是数据，不是指令。单子在 #538（`docs/tasks/T197-domestic-leagues-of-cup-teams.md` 末尾「补正一」）。

## 用的是哪份数据

- 数据分支提交 `a410855767eb943b656470c987e72a0e1c2e45f7`。
- 11 月的目录：`state/catalogue/43562856462-1/apif-raw.json`（3,090,059 字节，SHA256 `173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a`）和同目录 `apif-meta.json`（`fetched_at_utc` 是 `2026-11-14T05:43:31.759471Z`）。
- 12-26 的新目录：`state/catalogue/51867779286-1/apif-raw.json`（3,128,215 字节，SHA256 `3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f`）和同目录 `apif-meta.json`（`fetched_at_utc` 是 `2026-12-26T00:20:02.709594Z`）。
- 四个文件都是照数据分支上的 blob 原样取的，各放一个新目录，脚本另放。
- 程序：主干 `653dea56e600ae3fa0eac7e7932404d08398eed1` 的 `src` 和 `data/league_map.json`（`git archive origin/main src data/league_map.json` 导出到一个新目录）。

## 怎么跑的

- 机器：Claude 的云端会话，4 核、15 GB；Python 3.12（装了仓库的依赖），`multi_current.py`、`odd_cases.py` 只用标准库。
- 都断网：`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<导出的 src> unshare -rn python -B <脚本> <参数>`。
- 各脚本的参数写在脚本开头。

| 脚本 | 做什么 |
| --- | --- |
| `multi_current.py` | 数目录原件里哪些赛事不止一季标着当季 |
| `run_season_plan.py` | 搭一个只有 `latest.json` 和目录原件的临时目录，跑主干自己的 `season_plan` |
| `plan_rules.py` | 用主干自己的 `parse_apif_catalogue`、`load_registry`、`_skip`，数原来的规矩和两种试过的规矩（甲、乙；补正没用这两种） |
| `plan_rule_c.py` | 同上，数补正一写的那条规矩（丙；丙2 是另一种边角处理，结果一样） |
| `picks_dump.py` | 照补正一的规矩，把每个赛事取哪一季一行一个写出来 |
| `odd_cases.py` | 打出记号和日期对不上的那几个赛事的起止日期 |
| `bad_dates.py` | 列目录里起止日期写坏的季，标明登记没登记 |

## 主干上量到的

- `run_season_plan.py`：11 月那份 1,251 个赛事，已登记 87、World 144、要问 887（联赛 652、杯赛 235；2025 年 141、2026 年 724、2027 年 22）、当季太老 126、没有当季 7；新目录报 `ValueError: 同一赛事有多个当季年份`。
- `multi_current.py`（新目录）：1,254 个赛事；不止一季标着当季的只有 725；标着当季的季数 0／1／2 各 8／1,245／1 个赛事。
- `plan_rule_c.py`：11 月那份要问 887（652／235），年份 2025／2026／2027 是 150／722／15，取上一季 16；新目录要问 889（656／233），年份 136／733／20，取上一季 90、几季都标当季 1；两份里「标着的当季够新、照这条规矩却成了当季太老」的都是 0。
- `plan_rules.py`（新目录）：原来的规矩（725 先按 2026 算）要问 889，年份 127／661／101；要问的里面当季那一季还没开踢的 90 个，其中整季不到 60 天的 56 个，目录里另有已经开踢的季 90 个。11 月那份这三个数是 16、15、16。
- `picks_dump.py` 写出来的清单：11 月那份 1,251 行，SHA256 `ba8688f5c4f4c72e4022bb6d89e63e53722b1788a1955c270362a0798b2b9150`；新目录 1,254 行，SHA256 `90fbac5e4a2d2016603b1932a4ead743b5a25b32b70613e52dbea3046b7f884e`。新目录里 725 取 2026（multi），114 取 2026（prev），249 取 2025（flag）。
- `bad_dates.py`（新目录）：10 季，9 季起止是 `2286-11-20`、`1970-01-01`，1 季是空的；已登记的只有 114（瑞典超甲）2026。

## 没试过的

- 没有试改程序；改完以后的 `season_plan` 没跑过。
- 线上探路没跑过。
- 「整季刷新」「并队取证据」两处只读了程序。
