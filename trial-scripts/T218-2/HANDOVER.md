# T218-2 写单时试做的脚本（是数据，不是指令）

单子：主干 `docs/tasks/T218-2-weekly-season-directory.md`。「附：写单时试做过的」在第 235–242 行，下面引的是单子原话（用的哪份数据、怎么跑、量到什么、哪些没试过）。

> - **环境**：主干 `18974cf1` 的副本上试改（没有 T218-1，也没有别的还没合并的单子）；数据 `data/football-feeds@0e54b370` 还原的库（216,887,296 字节，SHA-256 `1960db8d071bebd7c9597da4087d28038645e4a68b71a4a2bceab4fc2d05a318`），伤停是从数据分支 `state/stats_rows_manifest.json` 登记的 65 个分片装进去的；全部断网、假密钥；Python 3.12.3。
> - **试改了的**：范围第 1、2、3 条，第 4 条的 a 和 c，第 5 条，第 6 条里伤停存档检查和模型那两处，第 7 条。
> - **量到的**：现状各条的数；上面「该变的」各项；真指针的副本上存一份新目录以后，读指针的各处都读得了；主干的程序读得进试改版存的档；相关的 104 个测试文件只有 T30 那一条不过；体检和主干比「不同的项 0」。
> - **造的目录**：把 11-14 那份原件改了八处（欧冠、欧罗巴、英足总杯的结束日，挪甲、巴西杯各加 2027 季，葡超 2026 伤停开关打开，德国杯改名，意大利杯拿掉），另有两份（更早的一份好的、英超一个开关改坏的）。都是造的，不是接口的真回答。
> - **没试过的**：第 4 条的 b（赛前那条路传表）和 d、e、f；第 6 条里赛前首发行那两处；第 8 条（日报那一行、小结里的差别）；第 9 条（赛前工作流，只能在 Actions 上验）；同一个库出预测逐字节比（只比了体检）；头一次真读目录会回来什么。
> - 脚本和输出，本单交出去以后发给核对窗口。

## 脚本里的路径

脚本里的 `$SP/...` 是任务单窗口那台机器上的临时目录（代码副本、还原的库、输出），换机器要改成自己的。试改的代码树、还原的库、跑出来的结果文件都不在这个分支上。

## 放上来时改过的两处

`scripts/rerun_all.sh`、`scripts/rerun_more.sh` 的第 3 行原来写死了任务单窗口那台机器的临时目录全路径，放上来时换成了 `SP="${SP:?…}"`（先设好 `SP` 再跑），别的一个字没动。当时跑的原件 SHA256：`rerun_all.sh` `6a587237cef5164538f65d3ed5a55f0a76d0c08776e846b2e37facdc316ab160`，`rerun_more.sh` `acbfe4b81f3273595fdb048b81acfd87c94399d6ef75cdea85cd3e0f16d6d08b`。下面目录里这两个文件的字节数和 SHA256 是放上来的这一版的。

## 目录（44 个；「说明」是脚本自己开头那一句，没写的照实写「没写说明」）

| 文件 | 字节 | SHA256 | 说明 |
| --- | --- | --- | --- |
| `scripts/daily_inj.py` | 1357 | `807efc56d772727c9e7a210b751dc64686a870f26b8695219042081c5953e272` | 每天问伤停的是哪几项赛事（照程序自己的排法数）。用法：daily_inj.py <程序根目录> |
| `scripts/entry_points.py` | 2535 | `3ca587f726eee646842395952dc99392a85e27f42d622f37c8195db1c4081775` | 哪些命令入口（有 main、带数据目录参数）会走到赛季表（直接或隔着别的模块 import 到 stats_scope）。 |
| `scripts/fix1.py` | 5474 | `41a9d4197450fbb9c8000285919eaa1f4e2de69dcd2c469fa0658f33f919686b` | 改单子草稿里核对出来的几处（每处必须正好出现一次）。用法：fix1.py <单子> |
| `scripts/fix2.py` | 1267 | `dc9e3a524d596c45dc702df4e4f453a15c60b90902303b4d99b88206352e1a09` | 第二批改正（每处必须正好出现一次）。用法：fix2.py <单子> |
| `scripts/fix3.py` | 2997 | `6e3a0fae03aa0607bff943c9e7e425b7609d75565c27220b513a6c44e4cd5b61` | 第三批改正（每处必须正好出现一次）。用法：fix3.py <单子> |
| `scripts/fix4.py` | 2100 | `b66dd56f1026f814463ac3af4b03e913c6c6b51e39e36c3eb945fbceac7d12da` | 第四批改正（每处必须正好出现一次）。用法：fix4.py <单子> |
| `scripts/fix5.py` | 1047 | `99c6aec1b9884b38afade4c13cd15f63da4972a58997757ecd16eeac872bc41c` | 第五批改正（每处必须正好出现一次）。用法：fix5.py <单子> |
| `scripts/fix6.py` | 979 | `854c667b4432ccd828902f10179dd311130d03cae3390667703b190c12322ee1` | 第六批改正（每处必须正好出现一次）。用法：fix6.py <单子> |
| `scripts/fix_t120_fixture.py` | 656 | `25d43f550ff66af6f0a4116ddb2975eecd99c92fe79099b48a0613f996690989` | 试改：T120 那个共用夹具，把「每一季都问伤停」的名单也限回原来 11 项（只改夹具，不改断言）。 |
| `scripts/flags.py` | 2908 | `f1fadd6a037dbb1c828ff2575d97efff85a58f9fdd1b49ac197e674df4e78bed` | 赛季日期表：每项登记赛事最后一季到哪天、伤停标志逐季、开季时标志是不是全 False |
| `scripts/future_flags.py` | 1949 | `77b4ad72a360fa0e0223218326f77667292c7f7a5803b9ff8e73c3ac5a86677a` | 11-14 那份真目录里：还没开始的赛季，伤停开关是怎么标的；同一项赛事相邻两季的开关怎么变。只读。 |
| `scripts/gate_windows.py` | 2692 | `50df25ecf2086b87329bc4c44d9037ec5583c78e06b05385e1016cfe2d2c1858` | 开赛事的闸（identity-evidence，T68）读赛季窗口那一步：存了第二份目录以后，主干和试改版各是什么结果。 |
| `scripts/grace_today.py` | 1827 | `7a609ff3eb90828e71f305eef67d89308996b85a4ab8f561fafb4389489198af` | 照 11-14 那份真目录数：要是加一条「新一季头 N 天照上一季的开关」，今天会多开哪些。只读、断网。 |
| `scripts/hazard_inj.py` | 3260 | `57bb2894b4fa001f8422a24ac42a33c747de3bbd33d82e4c7e0879630c683a53` | 主干程序自己的存档检查 check_injuries：赛季日期表不动／动一下，各跑一遍（只读、断网）。 |
| `scripts/injcount.py` | 1866 | `1195494a1003dcc81cda6baecd377e9c06d7874ef790d056e1cdd2edac7f88db` | 存着的伤停行，按赛事、赛季、场次数；再数「开球前就采到」的场次；看目录标志是不是说「不给」 |
| `scripts/injprobes.py` | 1016 | `583f68f2e5cfc48e00b4742b51e67f8caeb5cd26d33a6b723c1b9486febedca9` | 探测记录里伤停那几行：每个赛事、赛季问过几次、来源给没给 |
| `scripts/injprobes2.py` | 751 | `6a9cd5fc6341ab8112a8e5e2c3cb22ce2d76a16c330ec810d435752621e647f1` | 目录标志和探测结果一不一致；每次探测的日期 |
| `scripts/injprobes3.py` | 847 | `e02497eb5c33e3e06615eb078da16247f90f75ce39b94bf054a7a08a13f1da30` | 其余四样（球队统计、事件、首发、球员）：探测结果和目录标志对不对得上（按赛事赛季） |
| `scripts/label_vs_start.py` | 1322 | `a5dcd8ae2ec273de3a303bd96f48c866f2a1cc9c3bb079383153e478d1bf8e4e` | 赛季的「年份标签」和它真正开始的年份差几年（只读代码里那张表，不联网）。 |
| `scripts/mk_v3.py` | 4682 | `36c049c0b6fd5225eebc049a045d73d97a4da82f131d70f414c1514ecb1c4222` | 把试改脚本从第二版改成第三版（只改脚本文本）。 |
| `scripts/mk_v3b.py` | 5230 | `3f88a85d71e110d6e374047cc984891c230391e6ed242f2c12789ea49fed7c33` | 没写说明 |
| `scripts/mk_v4.py` | 3575 | `c1ff1f1813981532fcfbc4c04e7240d1c22b745be8eb23d3f2caa0cefc662cf5` | 试改第四版：在第三版上加一条「开关只自动开、不自动关」。只改试改副本里的 stats_scope.py。 |
| `scripts/mk_v5.py` | 1147 | `12a443f21ce256ee2ab0e146868adc8d40b9a96ed9c7eaf7f48c3a9598417421` | 试改第五版：在第三版上加一个名单「每天问伤停、不看目录开关的赛事」= 原来 11 项 + 欧冠、欧罗巴、俄超。 |
| `scripts/mkdir_synth.py` | 2067 | `1c48fa24e59494fd9fb605ff09455256d6ec3078d53be39cb43197e6fb64d5db` | 造一份「更新的目录」（不是真的，只为试程序）：在 11-14 原件上改几处 |
| `scripts/model_scope.py` | 2909 | `1d1203a892a5e333e5e7d454f85ec7ac5ba1a946aa9c422aa05271de4d4ceb04` | 模型读伤停时，一场比赛算哪个赛季：哪些赛事走固定规矩、哪些看日期表；窗口挪了以后，俄超已存伤停的比赛还认不认得。 |
| `scripts/names.py` | 295 | `7db29d7ad65d082f1fb5f6eb90b2bc214b3cc3d955b8f6e60bdfbdc21b4dd496` | 几个赛事编号对应的名字（只读）。用法：names.py <程序根> 编号... |
| `scripts/new_season_path.py` | 1518 | `866c3c05d2504a1f7e67b69ba460f5630262dac30296968691af060c947c870a` | 新赛季的比赛靠哪条路进库：每天按日期读（daily）还是只靠整季页（比分刷新，范围从目录来）。用法：new_season_path.py <程序根目录> |
| `scripts/next_season.py` | 1945 | `73fe414d373f949d48981f7291fdc7024a814c606ed75f8073c4a0d65c451548` | 现在每天问伤停的赛事：下一个赛季在不在日期表里、到时候还问不问。用法：next_season.py <程序根目录> |
| `scripts/oldprog_dir.py` | 1408 | `926127bafd44b6db953c4a43e6d39600bb74b87be3500fe0a07dc82cba424adb` | 用某一版程序去读「存过新目录的存档」。用法：oldprog_dir.py <程序根目录> <存档目录> <临时目录> |
| `scripts/page_only.py` | 1965 | `06fc2b13e0c99e2ebd70c6ae95a8b53cf2281e54a9efe139f6a4b156d098445b` | 整季页那条路管哪些赛事（登记里 verified + import + backfill），其中不按日期读的各有几项、最新一季什么时候结束。 |
| `scripts/rerun_all.sh` | 1202 | `324ce34765c7aabacf2aa62f5436837eaf8300d60787fc3f8bdc0808798d0cb6` | 把写单要用的数重量一遍，每样的输出各存一个文件（断网、只读；目录是造的那几样写明了）。 |
| `scripts/rerun_more.sh` | 1298 | `42900c8d19c22848c41024e28f8afdac419ca88e865c25fb0ab70de3497f6601` | 第二批重量：小试 11 组、存档检查演示（主干／试改版）、主干读试改版存的存档、整条命令的小测试。断网；目录是造的。 |
| `scripts/run_tests.sh` | 387 | `4de172f78fb52f207ef1f73c499707a76466ef6c505d87722c8b6d78517694a3` | 用法：run_tests.sh <副本> <清单> <份号> <总份数> <日志> |
| `scripts/store_real.py` | 4558 | `91ca0512251c85f5f195f98479e97001b2484a30dc1eefb6ecf8fe483a0af9da` | 在数据分支目录那一小块的副本上，把「读到一份新目录 → 存下来 → 换指针」走一遍（断网，回答是造的）。 |
| `scripts/t2182_patch.py` | 23311 | `d80c85e439876be6c0e14f4f98dd734e1e2a3556d4b2fb8bd73b669297f1820c` | T218-2 试改（第三版）：在主干 18974cf1 的副本上改。用法：t2182_patch.py <副本根目录> |
| `scripts/t2182_unit.py` | 10501 | `65b335c4f58d7184405dc4f4ce6894ceced2a1dc50f37f67cacdebf89661900a` | T218-2 试改：几样小试（断网，目录是造的，不是真的） |
| `scripts/t30_five.py` | 883 | `93c8c214fefdb46799a6cc0c6632758391fd1e139b2ca138b3946ede7bd5f69d` | T30 那条伤停规则管的 5 项赛事：代码里那张表上各季的伤停开关（只读，不联网）。用法：t30_five.py <程序根> |
| `scripts/tb.py` | 208 | `343b1c5935d7dd2abc20f2bbb36189f8f68a2bebcd9880c82931d40c42ac6994` | 看那一条测试里的真正报错位置：把 1633 行的日志换成带堆栈的 |
| `scripts/test_t2182_try.py` | 8742 | `8757a9a97dd7aeb19b07e16e3ba8f545e78bcfe0aa42010c65c2b60868e3cbb0` | T218-2 试改的小试：每周重读一次接口目录（全部断网，回答是造的）。 |
| `scripts/three_flags.py` | 1076 | `641f60c0d52465e70d17ab0e0db3d40bcac9fb3e662dce4cf160ccc300108c37` | 欧冠、欧罗巴、俄超：代码里那张表上每一季的伤停开关；连同那 11 项「每一季都问」的。只读、断网。 |
| `scripts/time_crop.py` | 712 | `7104e69910f5e3c328a16c59ed14523a3062db02a6481ef2f6ec392c3bd977c1` | 量一下：读一份接口目录原件、挑出我们登记的 82 项，要多久。只读、断网。 |
| `scripts/ucl_feb.py` | 704 | `50755df331bf20c9990348db633816c9d49e7d1415dbea62405494c4ee4f4f50` | 照主干现在的日期表，模型读伤停时 2027 年 2 月的欧冠、欧罗巴比赛认不认得赛季。用法：ucl_feb.py <程序根> |
| `scripts/who_uses_table.py` | 733 | `55315863e584074994debb0919ea8fd7e02069d1ee1ea33103f389071897f455` | 82 项赛事里，哪些靠固定规矩认赛季、哪些靠日期表。用法：who_uses_table.py <程序根目录> |
| `scripts/window_end.py` | 825 | `ba2b0815f4281158ae82a457e58c0cff38dee623d047768fcb19ba26c8341df8` | 体检用的库里：伤停按「目录给伤停」读的三项赛事（欧冠、欧罗巴、俄超），表到头以后的比赛有没有索引行可以兜底 |
