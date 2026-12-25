# 第 28 件队名证据（前 54 条：45＋3＋里昂 1＋英甲 5）备草稿用的脚本（是数据，不是指令）

出处：任务表 #228 评论 7974334383（第 28 件的证据和清单）。草稿全文在评论 8065197107（gzip＋base64），整批小表在评论 8065047749。所有者还没批。新加的 4 条（托卢卡、马姆洛迪）和第 3 件 49 条的脚本在 `trial-scripts/names-1225/`。

## 用的数据

- 条目草稿里的见证都取自数据分支 `data/football-feeds` 提交 `0e54b37079f6b4bda11d38418ec3cdddcb983bdc`（比赛、球队、比分三张表和存着的赛季页原件）。
- 12-24 重数「现在还挡着的场」用的是提交 `74fda78c` 上的重试名单（`state/audit/apif_identity_retry*.csv`）和比赛表。
- 12-25 那几个（`cmp.py`、`kinds.py`、`lyon.py`、`l1wit.py`、`clash5.py`、`mk_lyon.py`、`mk_l1.py`）用的是一份从 12-24 的存档还原出来的整库（只读打开）和主干的 `data/team_aliases/api_football.json`。
- 用到项目程序的只有几个验证脚本（`validate45.py`、`validate49.py`、`validate_all.py`、`mk3.py` 里的验证那一段）：把草稿当作已批放进内存里的对照表，跑主干的 `validate_approvals(require_metadata=True)`、`validate_global_ids`，断网跑。

## 怎么跑的

机器：任务单窗口的云端容器。只读脚本 Python 3.13.18（`python -I`，断网 `unshare -rn`）；验证脚本 Python 3.12.3、`PYTHONPATH=<主干>/src`。每个脚本的参数写在文件头的「用法」里。先后顺序大致是：

1. 12-23 头一遍（查清是哪些队）：`classify.py` → `tally.py`／`tally2.py` → `teams.py` → `pair.py` → `need.py` → `elsewhere.py` → `evidence.py` → `coverage.py`。
2. 12-23 备见证：`originals.py` → `check.py` → `recheck_full.py`、`fix_aet.py`（加时赛改用 90 分钟比分）→ `multi.py`、`fix_multi.py`（对上不止一场的 6 场）→ `mklist.py` → `mkcomment.py`、`mkcomment2.py`；`fix_mk.py`、`fix_mk2.py` 是改 `mkcomment.py` 用的一次性补丁。
3. 12-24 重数：`tally3.py`、`filter_pair.py`、`cover45.py`、`cover45b.py`、`held_state.py`、`validate45.py`；另一类挡下的 3 支队 `fd_conflict.py`、`wit3.py`、`mk3.py`；全库扫旧行 `stale_sched.py`；`one_case.py`、`review_count.py` 是看单场、数清单用的。
4. 12-25 加里昂和英甲 5 支：`cmp.py`、`kinds.py`、`lyon.py`、`l1wit.py`、`clash5.py`、`pubgrep.py`、`mk_lyon.py`、`mk_l1.py`、`validate49.py`、`validate_all.py`；`mk_c28.py` 是给评论 7974334383 加「12-25 再补」那一段的。

## 量到什么

- 草稿指纹（和评论 8065047749 第五节一样）：`entries_draft45.json` 129,755 字节；`entries_draft3.json` 36,596 字节；`entry_lyon.json` 2,055 字节；`entries_l1_5.json` 23,549 字节。54 条的证据种类都是 `owner_reviewed_fixture`，英甲 5 条另带 `clash_reviewed`。
- 54 条当作已批放进内存里的对照表，两道检查都过（12-25 和新 4 条、第 3 件 49 条一起又过了一遍，见 `names-1225`）。
- 核对窗口拿前 48 条在副本上试并过（任务表 #228 评论 8048373041，它跑的）。

## 没试过的

- 任务单窗口没试并，没在还原的整库上跑项目程序。
- 这批脚本是边查边写的，有几个是一次性补丁（`fix_*.py`），不保证换一份数据还能原样跑；`tally.py`、`tally2.py`、`fix_mk.py`、`fix_mk2.py` 文件里没写说明。

## 目录

| 文件 | 字节 | SHA256 | 说明 |
| --- | --- | --- | --- |
| `scripts/check.py` | 3903 | `67d8a36c325b07e74268e23a5b4dd2347d00fa9b1c94bae433d7d42b53725e6d` | 第 28 件：44 支队的见证，一场一场对原件和库。用法：check.py <teams44.json> <originals.json> <库> <数据分支目录> <输出 json> |
| `scripts/clash5.py` | 1886 | `ae51459fc3b54e5173942279ea624292365837543951a358249d18dc8b998bf7` | 5 支英甲撞车的队：把临时身份和正式身份名下的比赛合起来按开球时间排，列出相隔不到 48 小时的相邻两场（同一分钟、对手一样的算同一场的两份，不算）。 |
| `scripts/classify.py` | 3715 | `6a65172d36273a6e5ebbd30ebdfe8ab203f9524022bd91868aaca83f2e103c2c` | 竞彩窗口挡下的接口比赛：逐场取两队编号，看每支队有没有生效对照、在不在 T209 试算名单里。只读。 |
| `scripts/cmp.py` | 1747 | `c3959c1cb6074e0f873b99e6ad6b39f6569ae6f91cea1f3d886246784300ebb3` | 把核对窗口试合并结果表里的队名，和我的两份底稿（45＋3）逐个对。用法：cmp.py <评论.md> <draft45.json> <draft3.json> |
| `scripts/cover45.py` | 1710 | `8e6e5c004d8fb051ef7781bc4e5cb877d4d1f554b177e7c4d69aa9b447e3abb3` | 第 28 件：现在还挡着的场里，两边的接口球队现在认不认得；45 支都批了以后两边都认得的有几场。只读。 |
| `scripts/cover45b.py` | 2844 | `c79638feddb1ea15c52018e3d47ed068bc60cb1bf8dbd3968352538800ad5b8a` | 第 28 件：真挡着的场（重试名单上竞彩窗口那道关「挡下」，去掉库里已经有比分或已连上竞彩的旧记录）里，45 支批了以后两边都认得的有几场。只读。 |
| `scripts/coverage.py` | 2617 | `8cdbf5169f12255fedd7686157c1797f34efe8eb0cf8f17b19da1ad3319a4766` | 第 28 件：44 支队，每支队在这个赛事里的竞彩比赛有几场、几场有见证。用法：coverage.py <teams44.json> <need.json> <库> <输出 json> |
| `scripts/elsewhere.py` | 2778 | `0c19839a37f4b7a53d45d2c3d522321ca415478ab41f30350914fe72476f60c1` | 「都没有」的那些队：同一个接口队号在别的赛事有没有生效对照、在不在 T209 试算名单（别的赛事）里。只读。 |
| `scripts/evidence.py` | 3429 | `60967b2ff763b7604c83c3933c5340699cd02adff094cf8b334df167dbf0f540` | 第 28 件：要新备队名证据的队，一支一行。用法：evidence.py <need.json> <pair.json> <库> <输出 json> |
| `scripts/fd_conflict.py` | 1960 | `6d989855e85d06720262eeb5c77a5d6efa3e6ea7a8484a42321f3b67c1af548d` | 重试名单上「fd 多来源赛果关系有身份冲突或多候选」的行：是哪支队、哪几场。只读。 |
| `scripts/filter_pair.py` | 577 | `a0044e11f2e7d7534213b11a54ff217e9c24c600cd7b84a96ce7a261d26cc6c9` | 把 12-23 的 pair.json 只留现在还挡着的场。用法：filter_pair.py <csv> <pair.json> <输出> |
| `scripts/fix_aet.py` | 2881 | `ea02e275b63cda3b08eafcb9a690879fe378b3802e47451092d90ba31f4f55d1` | 第 28 件更正：加时赛要拿常规时间（90 分钟）的比分和竞彩比。用法：fix_aet.py <pair.json> <need.json> <originals.json> <库> <pair_v2.json> <need_v2.json> |
| `scripts/fix_mk.py` | 3809 | `d33d77dd49c8a58b597a28e68693aa1938eda989e94fb41aa80d1feeb15831f5` | （文件里没写说明） |
| `scripts/fix_mk2.py` | 1051 | `83fa736bde8b423516dd18f5d1c3ee5d5cff90f1a4eca9a97f9beb1bc2dad904` | （文件里没写说明） |
| `scripts/fix_multi.py` | 3007 | `d2246d96656ca081bc73026b16b07e7ea3e2c04088b33a6121656a40bb0d6fc6` | 第 28 件：对上不止一场的 6 场竞彩比赛，逐场看过以后定下是哪一场接口比赛，加进见证（标明是靠排除或前后一致定的，不算严的见证）。 |
| `scripts/held_state.py` | 2246 | `058396346cc930c5bf8a23f1140ee58f8dc92ab743fefd7f9d05aa06e10b5ae6` | 重试名单上「挡下」的行，对着同一版数据分支的比赛表看：库里有没有这一行、有没有比分、两队是不是临时身份、连没连上竞彩那一场。只读。 |
| `scripts/kinds.py` | 1314 | `b6a6e0cd980c6e319f0b6085010c498a01d5cbd95b257178b9da20857d8bb98c` | 别名表里证据的种类各几条；底稿里南锡和 5 支英锦标赛队的条目长什么样。用法：kinds.py <api_football.json> <draft45.json> |
| `scripts/l1wit.py` | 2498 | `36ff65a159a02ab81b38675bed25a602f31b0915e6b358a4c115aee53519e07d` | 5 支英甲撞车的队：库里英甲有几场挂在临时身份下；竞彩卖过的英甲里，有没有和接口行同一分钟、主客同边、比分一样的见证。只读。 |
| `scripts/lyon.py` | 1167 | `fb7afa9a1311e1c845c43a9ec203098610f7eca11542d0a43c2964d6eee6d27b` | 看里昂、和 5 支英甲撞车的队，在别名表里哪些赛事有条目；法国杯别名表里有哪些队。用法：lyon.py <api_football.json> <feeds.db> |
| `scripts/mk3.py` | 5609 | `a26496b4e0e38c5233a8880bd7ce1485ac65687a50af91facb575a601bfb6339` | 另一类挡下（fd 多来源冲突）背后的 3 支队：照第 28 件草稿的写法出 3 条条目草稿，和 45 条一起当作已批放进主干对照表（只在内存里）， |
| `scripts/mk_c28.py` | 4937 | `f3140107c535ff974842942d66ba0de7f8dae82214428bea6ecbe6f24f0a234d` | 第 28 件评论（7974334383）最上面加一段「12-25 再补」。用法：mk.py <live.md> <里昂草稿> <英甲 5 条草稿> <出目录> <HH:MM> |
| `scripts/mk_l1.py` | 5189 | `6fc2dd10d6ad08879446651e4bb2d2104553bfb7afbae79111146ac4ed541c75` | 第 28 件加 5 条：英甲／谢周三 74、米尔顿 1348、奥德汉姆 1349、布莱克浦 1356、诺茨郡 1376。 |
| `scripts/mk_lyon.py` | 2297 | `7e9de75227351d1f352f67f478beca1eac31d7c4eaf3b061293c0e824ad18958` | 第 28 件加一条：法国杯／80＝里昂。见证和南锡那条是同一场（apif 1653659 ＝ jc:2043584），只是换成主队这一边。 |
| `scripts/mkcomment.py` | 8237 | `b01ae1604e19c90cf66ca7333743a0013cbe638df50ab1f9841d45d5c3f0356d` | 第 28 件查清后的 #228 评论正文：数都由程序填。用法：mkcomment.py <pair.json> <need.json> <输出 md> |
| `scripts/mkcomment2.py` | 3287 | `99265791e23a74f356b91da260109bdf4c86de026a57af52c8888a8402db4979` | 第 28 件队名证据的 #228 评论。用法：mkcomment2.py <checked.json> <owner_list.md> <entries_draft.json> <输出 md> |
| `scripts/mklist.py` | 9213 | `86dc9d0c0c5781e60b21286f346f6b5c9d11b63881252b37f604b7fb48a84ebe` | 第 28 件：44 支队的条目草稿和给所有者看的清单。用法：mklist.py <checked.json> <数据分支目录> <数据提交号> <条目草稿 json> <清单 md> |
| `scripts/multi.py` | 3211 | `7e9012078a825c4009f4c37a0c5b2332f0c38c23a1967102095e96ee445249ea` | 第 28 件：对上不止一场的竞彩比赛逐场看。用法：multi.py <need_v2.json> <pair_v2.json> <recheck_full.json> <checked.json> <elsewhere.json> <库> <输出 json> |
| `scripts/need.py` | 2360 | `0e4635ce6851c34a989a1c454d923ca38bc2e742044f337ce6049e830333c8a7` | 把「像是竞彩那一场」的接口比赛按竞彩比赛归拢：一场竞彩比赛对上几场接口比赛；对得上唯一一场的，两边四支队各是什么情况。只读。 |
| `scripts/one_case.py` | 1269 | `3461a0740881f93ad551ffcb4751a57fd4d0f2514c92bc01d3ff45ea031450d1` | 看一场挡着的接口比赛和它旁边的竞彩行。只读。用法：one_case.py <重试名单 csv> <matches.jsonl> <teams.jsonl> <results.jsonl> <接口比赛号> <竞彩 match_id> |
| `scripts/originals.py` | 1872 | `cc7f7ff3613f1331869453afedab1d87663e23b41b0d0e9814314c01c96e1076` | 第 28 件：见证用的接口比赛，在数据分支存着的赛季页原件里各在哪一份。用法：originals.py <数据分支目录> <teams44.json> <输出 json> |
| `scripts/pair.py` | 1966 | `3f5d40b77ffc84b1f6f80196d7c54cb2b39147241c138b17565282f89374886a` | 竞彩窗口挡下的那些场：哪些真是竞彩卖的那一场（同开球、同比分），哪些只是同一时段的别的比赛。只读。 |
| `scripts/pubgrep.py` | 491 | `5429878030575312768026e123966e959271e7f84f4b5547790a892900204e9e` | 在下载的公开页面原文里找日期，打印前后一小段。只读。用法：pubgrep.py <文件> <日期1> [日期2 …] |
| `scripts/recheck_full.py` | 2235 | `5bf6cf9c780b80b508365456fb2e876c019870ce80798db86475105744872dea` | 第 28 件：212 场被挡比赛，踢完的全部改用原件里的常规时间比分重算「同开球同比分」。用法：recheck_full.py <数据分支目录> <pair.json> <库> <输出 json> |
| `scripts/review_count.py` | 419 | `aa3ccae9358f6d8732b1274354f2e250cfd6518bcb8fcc8f740a7e650837dfd7` | 数 apif_identity_review.csv：行数、按列分。只读。用法：review_count.py <csv> |
| `scripts/stale_sched.py` | 1977 | `5e2296f648e6f3971b8f4730da3a1d52f8b8f6fad3697d860652fce9be03c063` | 全库：开球时间已过（早于给定日期）、状态不是踢完、没有比分的行有多少；按来源、连没连上别的行、是不是在重试名单上分。只读。 |
| `scripts/tally.py` | 1139 | `695b27607224377287f00d32ab3af35d2d760391effc01504c61aa3ed4baf446` | （文件里没写说明） |
| `scripts/tally2.py` | 459 | `457ef9af3ea78facdc0f88ce85d24106d733dfa36175325f85385b61758926ca` | （文件里没写说明） |
| `scripts/tally3.py` | 1507 | `93c13506abea3e6c15a5870eee4f5cab9310fd3854a8b2757336da067e13f11a` | 第 28 件重数：现在的挡在库外清单里，「竞彩窗口」那道关挡的有多少场、哪些联赛；和 12-23 备的 50 条对一下。只读。 |
| `scripts/teams.py` | 1291 | `2b5d80467c98a263b76c28fc99ef05ad47349205ed9c28cfa3e96bf7d602d562` | 竞彩窗口挡下的那些场：涉及哪些接口球队、各自是哪一种（已有对照／试算名单里／都没有）、程序自己有没有出过候选。只读。 |
| `scripts/validate45.py` | 3124 | `ee2bbfaa5567951d80ea724b91f6797ffe9ee7dd5906015b5f35963c005779be` | 第 28 件：把 50 条草稿去掉库里已经绑上的，剩下的当作已批放进主干对照表（只在内存里），跑程序自己的两道检查；再对着今天的 teams.jsonl 查撞不撞。只读，除了写出 45 条的草稿文件。 |
| `scripts/validate49.py` | 1478 | `2208dbb072207d486f58a09b35ccd063bea397a058d102843082eebc16de057d` | 第 28 件：48 条草稿（45＋3）加里昂 1 条，当作已批放进主干对照表（只在内存里），跑程序自己的两道检查。只读。 |
| `scripts/validate_all.py` | 1466 | `1c33f1a22dc98676ebde1dc32b1f223806b0fd6b3783724e3be160e89687a281` | 第 28 件：草稿（45＋3＋里昂 1＋英甲 5），当作已批放进主干对照表（只在内存里），跑程序自己的两道检查。只读。 |
| `scripts/wit3.py` | 3462 | `aee6cc74a14823a8f86e696d95f7543b16b641f794437d771eda28452f852cb0` | 重试名单上「fd 多来源赛果关系有身份冲突或多候选」挡下的 33 场：从数据分支存着的赛季页原件里取两队的接口编号和名字， |
