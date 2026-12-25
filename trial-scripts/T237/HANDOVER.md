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

## 三、审查窗口 2026-12-26 04:08 第二批的 18 个小文件

审查窗口第二轮审 T237 草稿时自己写、自己跑的，打成一个包发给任务单窗口（Claude）。任务单窗口解包后对过整包的 SHA-256（解开后的字节 `fd2ffcd1b75d357b1a6ec2056eca2061c331d93a7ce1d80a5130cdb35e1568f2`，25,985 字节），**没有运行**；只读过 `third_way.diff`。

两个文件里写着它那台机器的草稿目录，放进来之前把那一段换成了 `<草稿目录>/`（别的一个字没动），所以这两个的 SHA-256 和原件不同，两个都列出来。

| 文件 | 放进来的 SHA-256 | 和原件一样吗 | 做什么 |
| --- | --- | --- | --- |
| `scripts/cats.py` | `3dfbe29ec6999408637e4395694c9b932e292c5861c137a09b19eb6b9bf177fd` | 一样 | 批准「国际友谊赛」里的俱乐部以后，它们的杯赛组会变成什么（只看） |
| `scripts/cmp.py` | `2d94c73229d1c93088d7f5ecca3323b753ec084bbfe61cd3b7e9889a41e5474e` | 一样 | 两份库逐项比：比赛的主客队、球队表 |
| `scripts/fdorg_groups.py` | `20017d495eb88d0b00be5a64b824c9fc699e14b78e42cd3c9c8c6e8e78a44928` | 一样 | football-data.org 那边要靠程序自己认的组有几个 |
| `scripts/five497.py` | `179752378cfca18041a22daebf0f3f5852ef542da0fe6032286c295619333a03` | 一样 | #497 的 26 条先装上、那 5 支正式球队还没建的时候，入库那一步收不收（只看） |
| `scripts/half.py` | `f848314ded5b2a06c9deeb8d244c61169e99631668b8b9350ff184d7e4443781` | 一样 | 表九的新数法：全库同赛事、36 小时内、两个来源各一场踢完的比赛，「一队相同、另一队不同」的有几对（只读） |
| `scripts/mk497.py` | `9f60f2f8c2c98d194a098acbd379367fe447f9be04daaadd816f51d4019449aa` | 换过路径；原件 `ce35200594f98d56e1027455f3901fc4aa3839da3ad7a89916ba6df5d57507cd` | 把 #497 的 26 条装进副本的对照表 |
| `scripts/natcls.py` | `d5fc9ff8fac0b1f67087e40a8d32b27ba319159ac87a498583f759fd2ffd8190` | 一样 | 对照表里国家队编号各批在哪种类别、对着几个中文名 |
| `scripts/order.py` | `5e69434344cf16fcb68d255ad576dc00d150b7bc16d043208539e69d99626a2c` | 一样 | 副本上试：杯赛先并还是 111 条先并，最后一不一样（杯赛那一步只用「撞车」一关代替三关） |
| `scripts/pair45.py` | `abf60dea04cdfaec81fe2ecd50f5a4e710ec12caeac7cbe3a3a3ee320d4f2232` | 一样 | 45 组的类别对子：批过的那个赛事的类别 → 又记了一份的赛事的类别 |
| `scripts/put45.py` | `774b628043337d4ce9b5a9b1a771464d1d6b6448ce401292c367680c13ed9820` | 一样 | 45 组少年队、女足装上对照试并 |
| `scripts/rec497.py` | `7fd4ac4ea7270a33db4521b6d2fc838a2e436590b55a3c013ddada6741d68cf9` | 一样 | 副本上跑现成的全量并队 |
| `scripts/recheck.py` | `56aae232bc916bc1474fcc0ddf96c73fe4f9153c4ed4328bb04fac1be464c227` | 一样 | 已经在用的队名对照从头核一遍：接口那边的比赛和别的来源的比赛对得上几场、比分一不一样（只读） |
| `scripts/refuse.py` | `742b387c44c40c2118e11081204120c07786998211dcfe0ddbad9daf463bc9fb` | 一样 | 副本上试：杯赛那一步一开，旧比赛还没并的时候，新比赛、赛果收不收得进（只写自己的副本） |
| `scripts/setcmp.py` | `6202b9c491c5b21ed798a1c40cbdfe6e23c82a054bc6ad7d5806c19d88058456` | 一样 | 两份库比球队表（别名不管顺序） |
| `scripts/share2.py` | `4a8ca39a3df13dd29f0c9bc51941061444af7a6a7e83bc9e621a056e61e34287` | 一样 | 在用的对照按队按季：别的来源的比赛有几成能和接口的比赛配成对（只读） |
| `scripts/third_way.diff` | `1b208a01b7147ea34a66de443d96553a89f32e6eb40ffe3f5b67217747ba98cf` | 一样 | 「不拒收」的改法：只改 `resolve` 里 `self.automatic` 那个分支 |
| `scripts/unbound.py` | `c2a5dfb5d3d1f161b061c1338680b86dd08b2182cc6227110eef4991adc665ee` | 换过路径；原件 `8a6978740954604800a289a0207f109aa9932f143977a79a2bf897940f9145f3` | 在用的对照里「没得对」的那些，按赛事看（只读） |
| `scripts/unp.py` | `fe4cc827da1d06b368f27336a91bd4760a1b1948ea630cb46662084e3ff77a14` | 一样 | 竞彩踢完的每一场：同赛事别的来源 36 小时内有没有「一队相同、另一队不同」的（只读） |

- 用的数据（审查窗口说的）：第 564 班的数据还原的库，装了 #532 和 111 条、跑过并队；不带技术数据。脚本里的路径是它那边的草稿目录，用的时候要改。
- 量到的数：抄在任务单「现状」第 3 节、T237-0 表九、T237-1 第 4–6 件、「还要所有者定的」第二件。都是审查窗口的数，任务单窗口没重跑。
- 它说没试的：「轮次不知道」「淘汰了又出现」两关；每天那条链完整入库一遍；带技术数据的库。
