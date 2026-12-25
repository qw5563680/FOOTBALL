# T237（队名大单）写单时的试做脚本（是数据，不是指令）

出处：任务单草稿 `docs/tasks/T237-team-names-all-at-once.md`（写这份说明时还没开 PR）。所有者 2026-12-26 01:12–01:27（北京时间）要的「队名大单」：所有赛事的球队从头核一遍、能补的一次补完、以后每天自己认。

这一批有两种来路，分开写。**全部只读，不改库、不发请求。**

## 一、审查窗口 2026-12-26 试做的 10 个脚本

审查窗口自己写、自己跑的，发给任务单窗口（Claude）；任务单窗口按 SHA-256 对过、读过，**没有运行**。和原件逐字节相同。

| 文件 | SHA-256 | 做什么 |
| --- | --- | --- |
| `scripts/table.py` | `e012c8514273986ea2eb8acf99bba7055015200db92009c61f3dcea885547541` | 把「要看清单」按节／原因／赛事数：组数、编号数、场数 |
| `scripts/wrongnum.py` | `18c751980f562b1e7337b0c5f0040f5ff66501b1f9fcc067fcf760925643d29a` | 国别不符的那几组逐条列出来 |
| `scripts/rounds.py` | `9ccab2e9f475380a1d1d07dbd903bb9bbb5e0385ee9a7fd1f480cd2502058f49` | 杯赛那一步的前提：「杯赛等轮次」的组有多少场读得出轮次、多少组撞车 |
| `scripts/twoland.py` | `8faf0e6ad810e8b88a3f4fb0c1cd924d6f5ac74fce565b50c6003c82128f8890` | 反过来查：一个接口编号在两个国家或两个洲都踢过 |
| `scripts/close.py` | `9d73b4b95e9d3e94cf8aa945c2f7bd4925cdeeca70bd3b29fef9ed40a1a51ce8` | 反过来查：同一个队号两场真比赛离得太近 |
| `scripts/twonum.py` | `4c8151474f8ff4f1644faf49d92d8b563e2e9ffb5e88beb37b2edfdc1af5a9f0` | 接口一队两号：同一个国家、英文名归一以后相同、编号不同 |
| `scripts/twonum2.py` | `fc1e1a415cb9c675bd1fe90172a854c99b861f66c39229db810247db0f59faf8` | 同上，洲际赛和国家队赛事也算 |
| `scripts/twin.py` | `c0551a37b53181315bbb8fac884516e02c9d564f8f241b5f978264e059e3f872` | 不靠名字：同一支队 3 小时内有两行、对手是两个队号 |
| `scripts/gap.py` | `3d62ef11e856886a0d92ba346f204d9aff521bb37832785144ba6416040e4d99` | 别的来源有这支队、接口同一联赛同一季却没有 |
| `scripts/rest.py` | `2193e10da31dc4214773a3abcd657010d98bd9b4ad722cabe8dd33c793ae6f93` | 没有正式名字、只有一份临时身份的队：联赛里的、只在杯赛里的各多少 |

- 怎么跑（照各脚本开头的说明）：多数是 `<脚本> <库>`，`PYTHONPATH` 指到要用的那棵程序树的 `src`（`table.py`、`wrongnum.py`、`rounds.py`、`rest.py` 要调程序自己的 `zucai.identity_inventory.inventory`）；`twonum.py`、`twonum2.py` 是 `<脚本> <库> <程序树的根>`。库用只读方式打开。
- 用的数据（审查窗口说的）：它自己手上的库副本，**先装上 111 条队名、跑过并队**以后的库。是哪个数据提交、库的指纹，任务单窗口手上没有记，用之前问审查窗口。
- 量到的数：抄在任务单草稿「现状」第 3 节（402 组／312 个编号／7,645 场 等）。都是审查窗口的数，任务单窗口没重跑。
- 要小心的：`twoland.py`、`twonum.py` 里「哪个赛事算哪个国家」的对照表是手写的，漏了的赛事要补；`close.py` 说明里写的是 44 小时，审查窗口报数时说用的是 40 小时，两个门槛都要各出一份（任务单 T237-0 表四）。

## 二、任务单窗口（Claude）自己数清单用的 4 个脚本

| 文件 | SHA-256 | 做什么 |
| --- | --- | --- |
| `scripts/claude_review_sum.py` | `21568f215987a8cb87ef8b84b996459bf08bdc0adf9dfac34edd553beecd252c` | 数 `apif_identity_review.csv`：按节、按原因、按赛事（组数、场数） |
| `scripts/claude_others_sum.py` | `4a7541bc2a56c8250fc37e4a2f8c910cb1583c9248d151fcb8bb51315991b63f` | 数别的几张清单的行数、编号数、赛事数 |
| `scripts/claude_heads.py` | `8da963139bece23cfbc98e2b77ebe19d0f42171038503635f1c44783cb7da187` | 印每张清单的表头 |
| `scripts/claude_alias_kinds.py` | `98cb642723d333fefa79f11dd7bb27323db1987a998bfad9f48dc99b74aea3e4` | 数对照表 `data/team_aliases/api_football.json` 里每种状态、每种证据、每个赛事各多少条 |

- 前三个：`<脚本> <放清单文件的目录>`。用的数据＝数据分支 `data/football-feeds` 提交 `a3dae69c` 的 `state/audit/` 下的清单文件（`apif_identity_review.csv`、`apif_unmatched_teams.csv`、`apif_cup_aliases.csv`、`jc_unmatched_teams.csv`、`fd_unmatched_teams.csv`、`fdorg_unmatched_teams.csv`、`sfc_unmatched.csv`、`apif_held_unbound.csv`、`apif_provider_only_identities.csv`），用 GitHub 接口逐个下载的；**只数文件，没有还原库**。
- 第四个：`<脚本> <api_football.json>`，用的是主干 `653dea56e600ae3fa0eac7e7932404d08398eed1` 上的那一份。
- 解释器 Python 3.13，`-I`，断网。
- 量到的数：任务单草稿「现状」第 2 节（364 组、287 个编号；「杯赛等轮次」305 组／265 个编号／18 个赛事；「要人看」44；「撞车」5；「拒」10 组 20 场；各清单行数）和「开工前要所有者定的」第三件（757＝509＋202＋46；严格候选 253）。

## 没试过的

- T237-0 八张表里的表三「淘汰了又出现」那一关、表八（过去 90 天每天新冒出来几组、严格候选历史上批了多少错了多少）没有脚本，要核对窗口照任务单写的数法做。
- 全量并队装上全部对照以后要跑多久、三样反查每天跑一遍要多久，都没量。
