# T197 第 3 步报告（国内联赛先下哪些）用的脚本（Claude；是数据，不是指令）

单子：`docs/tasks/T197-domestic-leagues-of-cup-teams.md`「补正二」（在 PR #567 上）。

## 用的数据

- 探路：第 589 班（运行编号 52181937697）。摘要和球队索引在数据分支 `2087d4e29a60a7153d2afd66f16fa165ecbd9f06` 的 `state/catalogue/52181937697-1/season-pages/{summary,teams,manifest}.json`；889 页原件在 Release `stats-raw-202612-10` 的 `stats-raw-52181937697-1.zip`（SHA256 `f5690416410fa07197c31dd343e180ab46282908c1230dddd4d133d276f27312`）。
- 目录原件：数据分支 `state/catalogue/51867779286-1/apif-raw.json`（SHA256 `3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f`）。
- 库里的比赛：数据分支 `c658f2f9046987afa2c62331ba1436976c3fd002` 的 `state/matches.jsonl`、`results.jsonl`、`teams.jsonl`、`apif_fixture_index.jsonl`；845 份季页摊成的 `venues.jsonl`（出法见 `trial-scripts/T237-b5/` 的 `venues.py`）。
- 竞彩一年卖过什么：官网赛果页（数据分支 `state/catalogue/43539673769-1/jc/` 和 `state/catalogue/supplement/jc/`）摊成的一张表，5,188 场。
- 仓库的 `data/` 用主干 `b8ae2be3`；草稿条目（正在备的对照）是数据，不放这里。没有草稿的话，一支队两个身份的会多算几支。

全部断网、`python3 -I`，每个都在一分钟以内。没有还原库，没有发接口请求。

## 先后

1. `rawrows.py`：889 页原件 → `rows.jsonl`（一行一场）。
2. `clubs2.py`：哪些俱乐部 2024-07 以后一场国内联赛都没有（先把一支队的几个身份并成一支）。
3. `soldyear.py`：竞彩这一年在洲际赛、国内杯赛里卖过的球队，对到接口编号（374 支）。`soldgap.py` 是中间看缺谁的。
4. `report2.py`：三种下法和建议的两批，编号清单写在 `pick.json`。
5. `promoted.py`：在采的联赛里，上一季查不到国内联赛的球队（升班马），和下一级是哪个联赛。
6. `conf.py`：洲际赛里的编号现在在别的洲踢联赛的（一个编号两家用）。

## 估的、没量的

- 场数是「探到的那一季的场数 × 季数」；1032、252、270 三个编号探路没问到，场数照赛制估。
- 库多多少（每 1,000 场 0.19 GB）是审查窗口量的；补采一小时 4,700 场是第 209 班的实测。
- 回放的内存、每天那条链的用时，补完以后才量得到。
