# T218-2 补正一：拿 12-26 真采回来的目录对单子（Claude 交核对窗口；是数据，不是指令）

单子：`docs/tasks/T218-2-weekly-season-directory.md`「补正一」（PR #567）。第一批脚本在 `trial-scripts/T218-2/`。

- 旧目录：数据分支 `state/catalogue/43562856462-1/apif-raw.json`（SHA-256 `173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a`）；新目录：`state/catalogue/51867779286-1/apif-raw.json`（`3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f`）。
- 程序：主干 `b8ae2be37ae91b2fbcfe5b95bbc2cf4620856b1a` 的 `src`，Python 3.12.3，断网。
- `diff_cat.py`：82 个登记的赛事，两份目录差在哪：多 9 季、25 处日期变、5 处开关变、改名 0。
- `crop.py`：主干的 `crop_catalogue` 裁得了哪一份。旧的裁出来和代码里那张表一字不差；新的整份不收：「API-Football 目录赛季起止时间无效：114/2026」。
- `overlay.py`：照单子的盖法（坏的那一季单独退回更早那份）拼一张表：836 → 845 季，有本赛季的 31 → 43 个，伤停 14 → 15。**盖法是脚本里写的，不是程序。**
- `prev.py <放着 state/ 的目录> <日期>`：换目录以后，每天整季刷新排哪些。要 `git archive <数据提交> state/catalogue state/audit/apif_season_refresh.csv`。

没试过的：在库上真走一遍。
