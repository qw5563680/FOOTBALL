# T223 写单时试做的脚本（是数据，不是指令）

单子：主干 `docs/tasks/T223-stats-kept-rows.md`。「附：写单时试做过的」在第 194–202 行，补正一在第 204–240 行。下面两段引的是单子原话。

## 用的数据、怎么跑、量到什么（单子第 196–200 行）

> - 只读、断网（`unshare -rn`），Python 3.12.3 跑主干 `18974cf1` 的代码，3.13 跑只读脚本。数据：`data/football-feeds@0e54b37079f6b4bda11d38418ec3cdddcb983bdc` 的审计（主文件加 7 个分片）和进度文件；`stats-raw-202612` 起的 80 份附件（2,246 份批量原件）。
> - 做法：在主干的副本上照范围第 1 到 5 条改了一遍（6 个文件里的 5 个：`apif_stats.py`、`stats_probe.py`、`stats_storage.py`、`stats_audit.py`、`history.py`），上面「该变的」「不许变的」前两条是改前改后各跑一遍得来的。
> - 试做测试 `test_t223_try.py`（2 个）：照主干现在的样子摆好「牌被挡、回执 `rejected: 1`」，再读同一份字节。主干：当成读过，牌没存，没有完整的一页。试改版：牌存上，新回执写进，模型读得到完整的一页，第三遍算读过。
> - 测试：和这几个文件有关的 17 个测试文件，主干 318 个全过；试改版 317 个过，不过的就是点名的那 1 个。
> - 整套测试（12-23，断网，两棵树都不带 `.git`）：各 8,407 个，都是过 8,084、不过 147、出错 175、跳过 1；不过和出错的 325 个里 324 个两边一样，是不带 `.git`、断网跑才有的。只在试改版不过的 1 个，就是点名要改的 `[player_repeat]`。只在主干副本不过的 1 个（`test_prematch_trial_workflow.py::test_trial_runner_rejects_wrong_checkout_before_prediction`）是两棵树摆法不同：它要读 git 提交号，主干副本没有 `.git`，试改版的 `scripts` 连着真仓库。和这张单无关。

## 没试过的（单子第 201 行）

> - **没试过的**：范围第 6 条（重新排队）没写代码，只数了该排的是哪些；第 5 条的 `reason` 只在入库那一处试了，成批跑的那条路没试；真的发请求；假接口演练；带技术数据行的库上的体检和预测；球队统计的同一份字节重读。都写进了验收。

## 脚本里的路径对应什么

脚本和 `run_*.sh` 里的 `$SP/...` 是任务单窗口那台机器上的临时目录，换机器要改成自己的：

- `$SP/d1222/main`：主干 `18974cf1` 的代码副本。
- `$SP/tk223/proto`：在主干副本上照范围第 1 到 5 条试改的那棵树，`scripts/patch_proto.py`、`scripts/patch_proto2.py` 改出来的（用法：给它试改树的根目录）。核 Codex 的 PR 时以 PR 的程序为准，不用还原这棵树。
- `$SP/tk223/main0`：跑整套测试用的主干副本（不带 `.git`）。
- `$SP/item6/zips`：`stats-raw-202612` 起的 80 份附件。
- `$SP/prodB/bin/python`：Python 3.12.3，装了项目依赖；只读脚本用的是 Python 3.13。
- `scripts/fix_draft1.py`、`scripts/fix_draft2.py` 改的是单子草稿的文字，不是程序；`mk_dup2.py`、`mk_replay2.py`、`mk_scan2.py` 是从前一版脚本改出第二版用的。

## 补正一用的对行号脚本（`linecheck/`，5 个）

单子补正一把引用的行号换成当时主干的行号。这 5 个是那时用的：`cites.py`、`map.py`、`m2/amap.py` 把单子引的每一处拿到新主干里找、报新行号（只读）；`patch7.py`、`patch8.py` 是照查出来的行号改单子文字用的（改的是单子，不是程序）。没有量数据。

| 文件 | 字节 | SHA256 | 说明 |
| --- | --- | --- | --- |
| `linecheck/cites.py` | 2313 | `bc056fd8e90e4415552b44593026e22e50b9ab89cbdb510e95eab58a4a9a7fc1` | 列出 T223 单子里「文件 + 第 N 行」的引用，并把旧主干那几行的原文拿到新主干里找，报新行号。 |
| `linecheck/map.py` | 2484 | `711ebe02a3043d247f5fef123587b693e025d12c6878574b0766c3afdf1f9e54` | T223 单子引的每一处（写单时主干 18974cf1）拿到新主干里找。用法：map.py <仓库> <旧> <新> |
| `linecheck/patch7.py` | 4131 | `d9e6452563efb7c1117ae42eb538b5a8e3bd76c9449da5961ede54b3568652fe` | 没写说明 |
| `linecheck/patch8.py` | 3711 | `73b04dd75d8cb6dd40893e78841e6b01c2600499dd5c3953c6dbc6791b5cdb27` | 没写说明 |
| `linecheck/m2/amap.py` | 391 | `1730160eaf5ef9da47ef3c29a5b6984024237a0f087bff1e7c32a6399f21d3f5` | 没写说明 |

## 目录（42 个；「说明」是脚本自己开头那一句，没写的照实写「没写说明」）

| 文件 | 字节 | SHA256 | 说明 |
| --- | --- | --- | --- |
| `scripts/audit_last.py` | 1869 | `91091d05088072f421ce5fdb5f57a99a2e213c3e094f32c60b65c40b820725fa` | 技术数据四样：每一场每一样，审计里最后一条回执是什么（收下／整份被挡／收下但有行被挡）。只读。 |
| `scripts/audit_tally.py` | 1819 | `e2be758fd73374844afe740369bd396a0bc2c391bbc80c6984bba0f202da3dd8` | T223 改前的数：入库审计（主文件＋分片）里，三类被挡各有多少场、多少条。只读。 |
| `scripts/chg_detail.py` | 2488 | `99fffac406821b6a85ab0c6882b936b2a1f300438f1e89fe768d7ceb02732f9f` | 没写说明 |
| `scripts/cmp_all.py` | 2759 | `739701a3a7696ce182f829fedcbeeeab8c7c3cfdb89e043ecf9368a9a2823b45` | T223 试改：主干和试改两棵树把同一批原件各读一遍，逐份比。只读。 |
| `scripts/cmp_full.py` | 1133 | `75b4bf276b6622d7f042283e3da94b7672245b0bf428d75bd97ede2b10b7ee9b` | 比两份整套测试的输出：最后一行汇总、不过和出错的测试清单的差别。用法：cmp_full.py <试改版输出> <主干输出> |
| `scripts/cur_fx.py` | 740 | `bbe20d1c920a2d5ccb9b5abc5459472246835e0ede16d5808098fb773397d1e6` | 进度文件里某几场比赛四样各记成什么（只读）。用法：cur_fx.py <进度目录> <场次编号>... |
| `scripts/dup_people.py` | 4648 | `996633ae579e6ec5d268cbfe47fdff081af366b86c45ca387fe71e7d7918fa9d` | T223 写单前：首发/球员里「同一人出现两次」的原件长什么样，哪一条该留。只读，断网。 |
| `scripts/dup_people2.py` | 5145 | `bddb88f168b6d8ba441acd97c7fc1ed3c13df88049ac66949c6026e5d70e2ee2` | T223 写单前：首发/球员里「同一人出现两次」的原件长什么样，哪一条该留。只读，断网。 |
| `scripts/dup_summary.py` | 3143 | `92dfeb16753ff9742a928408c657f7a13628d4b59926c2b9869ae99552d17722` | T223 现状的数：首发名单里同一个球员编号出现两次的，是什么样。只读。 |
| `scripts/ev_audit.py` | 1841 | `5287af76e1dc460fc3530ebbfdeb2b66e800680861099204ca66283adb844aa4` | 事件端点有行被拒的比赛：审计里其余事件到底进没进库。只读。 |
| `scripts/ev_shrink.py` | 1072 | `d6b925a25eb972c097eb1158769d4c26d7816035ddb6c5615bab5b5c75686298` | 有负分钟牌的比赛里，同一场先后几份回答的事件条数有没有变少（变少＝库里可能留着旧回答多出来的事件） |
| `scripts/fix_draft1.py` | 3357 | `11c972ea63bdc14e4b3d434b18e23c49378d65d39b889d07e495137ee59ca451` | 没写说明 |
| `scripts/fix_draft2.py` | 1185 | `3c8ccfa94b7a3322989f2eef1d64fc471ed3ce23a8d510ad4902aadc3e973b60` | 没写说明 |
| `scripts/held_after.py` | 1456 | `bee927259e619dc686201f68fec7b0337ca79cbfb95c0000a4723c9fe0c5aa59` | 日报「出错待核」那 1,141 样（item7 照程序自己的数法列的）里，哪些归本单、改完再问以后还剩什么。只读。 |
| `scripts/mk_dup2.py` | 1147 | `3506300a919ced3bb118e0bd0554195a20acbd924118ddbce8e8d6f589a7da0b` | 没写说明 |
| `scripts/mk_replay2.py` | 690 | `4240548cbab7c3f7eedaa53d89dba0ee804c0f427d65d6307d79ae6e1a014682` | 没写说明 |
| `scripts/mk_scan2.py` | 725 | `b807c72046069b97e6382d952682df6fe95458f7b5dc962bd716832c185df8c6` | 没写说明 |
| `scripts/model_events.py` | 2802 | `d0bfe197a3df10c8083cc57a0303f65c04231ca8ce1b44e372d0f123732628c7` | T223 试改：模型数「点球、乌龙球、红牌时刻」的那个函数，改前改后对同一场给出的数一不一样。只读，断网。 |
| `scripts/neg_cursor.py` | 1565 | `2d09420750926076a2fbde7a0adfb0adff7148153a6f444388411b76a4a5cf5d` | 审计里有负分钟牌被挡的 951 场：补采进度里事件这一样记成什么。只读。 |
| `scripts/neg_events.py` | 3209 | `626977343892d5f818523a10222a00a6035f504e35a934e15658c9c37a7b55f6` | T223 写单前：负分钟的事件到底是什么——谁吃的牌（首发／替补／教练／名单外）、comments 写什么、同一场有没有正常的同人同牌 |
| `scripts/neg_final.py` | 4293 | `f21c42839e77eb5ad8900b42235009146c704cb2ee17e47b7587beee7608c977` | T223：负分钟的牌，逐张对照同一份原件里的「球员统计」（踢了几分钟）和换人事件，看这张牌是不是在场上吃的。只读，断网。 |
| `scripts/neg_ok.py` | 2124 | `5d14dfb4432a6b687333abee74a0bcf3a39be3d969aa4454b78a0fdcc30e0cbd` | 有负分钟牌被挡、补采进度里却记「ok」的比赛：看进度那条记录的全部字段，再看审计里这场事件的各条回执。只读。 |
| `scripts/neg_summary.py` | 3377 | `287f9319c18cb6f70746631c749857befab976249ba34a2b521ef34258b48c4b` | T223 现状的数：附件里每场最后一份回答（附件、原件按名字排序，后面的盖前面的）里，负分钟的牌是什么样。只读。 |
| `scripts/one_fx.py` | 788 | `dc0a032a0673f2d5773a59c5c9907b207610c5d0b35f93a19fdd03bd72fbbcde` | 一场比赛在入库审计里的全部事件回执（只读）。用法：one_fx.py <审计主文件> <分片目录> <场次编号> [端点] |
| `scripts/patch_proto.py` | 5599 | `bc48de812945888850397ecadd262881321613de72e65f95e19a6362e147fe7b` | 没写说明 |
| `scripts/patch_proto2.py` | 2554 | `f8470cd249ed836d543241fddfea59d6ca0d7acfa370664d91a3a43dc85a4dd9` | T223 试改第二步：同一份回答再读——有行被挡的老回执不算「读过」，重读的新回执记得下。只改试改树里的真副本。 |
| `scripts/red_offpitch.py` | 3596 | `ba6d940f8c033de38c886301d2332e6a9e12198ee423db652d8d7786f5f8ae93` | 同类的数：正常分钟的红牌里，有多少是给了当时不在场上的人（没上场的替补、已经被换下的首发）。只读。 |
| `scripts/red_staff.py` | 3025 | `3626457a761ae1e2ffdb8e8cadfb4306d816ed4d974b7a32c3ed700bbb92c317` | 正常分钟的红牌里「不在两队名单里」「没有球员编号」「没上场的替补」「已换下的首发」各是谁：打开这些场的原件看。只读，断网。 |
| `scripts/replay.py` | 2934 | `8208032c16a1b6a165fca4b41489ce21aca2d8b848c2775d25b63aa0b4e18a6a` | T223 试改：把出错待核的 1,141 条记录对应的原件，各用一棵代码树（主干／试改）重读一遍，记下结果。只读，断网。 |
| `scripts/replay2.py` | 3126 | `a5e6a00772879a18bb0ab9f8122b33c94d958f85f0a30b697aa1992346f442b4` | T223 试改：把出错待核的 1,141 条记录对应的原件，各用一棵代码树（主干／试改）重读一遍，记下结果。只读，断网。 |
| `scripts/replay_all.py` | 3645 | `22414991346593780b0090575e5c71b0514740706be41b5d027e2e13c041fd40` | T223 试改：把手上 80 个附件里每一份批量原件的每一场、四样技术数据，用一棵代码树（主干或试改）读一遍，逐份记下结果。只读，断网。 |
| `scripts/requeue_count.py` | 4072 | `e279a6f208217e2504399cbe517b955974f7ec190c6d3a6ad919417cd3158ff1` | T223 改前的数：四样技术数据里，每场每样「最后一次真的读」的回执有行被挡或整份被挡的，进度文件里现在记成什么。只读。 |
| `scripts/run_all.sh` | 451 | `82f4fe3827b27d42e8ee7f06dba6c99263c957867551f2f9c6e493fe03f1a3f5` | 没写说明 |
| `scripts/run_full.sh` | 631 | `b52a622a3c635c3b0afb86f2cc9d296023cd3544c4b921bdc34f19810958e867` | 整套现有测试断网跑一遍（不中途停；每个测试跑完就删它的临时目录，省磁盘），结果写到文件。 |
| `scripts/run_full_both.sh` | 249 | `fbb97373e830d1de18de760a5cd506842c8b800a1ee97fc681eb886d7fab04ae` | 先试改版、后主干副本，一个跑完再跑下一个。 |
| `scripts/run_tests.sh` | 422 | `a341086e0e1a6838f9358729009e587e2e8df47c9dbff119bc302b52e091edc5` | 在一棵代码树上断网跑一批现有测试；结果写到文件。 |
| `scripts/scan_all.py` | 5183 | `e874a196081e2401d4c9c84d48074c3454d94812ffc98e52a52d69395f36a7a0` | T223 同类问题找全：把手上 80 个附件里全部批量原件过一遍（不只出错的场）。只读，断网。 |
| `scripts/scan_all2.py` | 5359 | `ac9f9ce27c2322cdebc9e8e57b45b740fa45794daaf98b8762675e84fe92a353` | T223 同类问题找全：把手上 80 个附件里全部批量原件过一遍（不只出错的场）。只读，断网。 |
| `scripts/show2.py` | 702 | `04f80866eb52b48d0e8a8f50f0800dbe539c469de36db5e51e3abb2a3a0e7158` | 没写说明 |
| `scripts/typeless.py` | 1388 | `dfc3fd7f9d217e3ce04fef2c91dccae94fac6cdd1fad503380e5c499a8e88862` | 没写说明 |
| `plug/tbplug.py` | 467 | `7f06e892d01290094dba6461ece8070069491162247f0b3b4a36335c8371ce6e` | 只用于试改排查：程序把异常吞掉只记一句警告时，把当时的调用栈写到文件。 |
| `ptests/test_t223_try.py` | 5403 | `c841e0d3c040f601700804e685ceaa663fe5874ce1d5f7dc445117c65ed073c3` | T223 写单时的试做测试（不进仓库）：同一份回答里有一张负分钟的牌，老回执记着「挡了 1 行」。 |
