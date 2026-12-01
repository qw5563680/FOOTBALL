# P2 预测报告

> **非购买建议 · BET 禁用 · 各联赛P2历史评估门槛见逐场状态**

常规 90 分钟含补时。纯模型仅使用球队历史比分；市场 SP 和去水概率单独对照。
EV 为模型概率 × SP − 1 的点估计，EV > 0.05 仅加粗显示，不构成 BET 或购买建议。

批次：46628113748-1-2026-12-04；模式：prematch。
生成时间（北京时间）：2026-12-01 18:54:22；数据截止（北京时间）：2026-12-01 18:54:08。

## 模型与训练范围

版本为模型文件 SHA256；所有展示时间均为北京时间。assumed 占比表示使用假定赛果可知时间的训练场次占比，不代表已核实发布时间。

| 模型 | 版本 SHA256 | 来源 | 联赛 | 模型截点 | 训练场数 | 最近赛果可知时间 | 可知依据 | assumed 占比 | 训练库 SHA256 | 评估库 SHA256 | 数据库说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dixon-coles | c36d8d9b93760a3909dd5adaa2f905f2c74e2ed9523d68de9d7fbe0b4feebfa4 | fd,jc | 德甲 | 2026-12-01 18:50:52 | 1629 | 2026-11-30 20:57:57 | mixed | 94.54% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | d4586cb72b79a424a9e1e5fcec24ddaca9c7253386cb8bc37b3c34588ab4f159 | fd,jc | 意甲 | 2026-12-01 18:50:52 | 2030 | 2026-12-01 14:58:26 | mixed | 94.73% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | cfc45cf804b2c58dbd7c56fa0b505f58a8612129a831f8e47b4dff15b3661168 | fd,jc | 西甲 | 2026-12-01 18:50:52 | 2039 | 2026-12-01 14:58:26 | mixed | 95.14% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | dd52dd1073201d787dbb3b44e37eb2e089cda307b6338a832279149a4577d041 | fd,jc | 英超 | 2026-12-01 18:50:52 | 2020 | 2026-11-30 20:57:57 | mixed | 95.54% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | ca574633e0e9d1e8fb431f3a810fb168162c1fdaf528e8a787f2a2df31b4a70e | fd,jc | 法甲 | 2026-12-01 18:50:52 | 1786 | 2026-11-30 20:57:57 | mixed | 97.31% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | ce34aacb13fea2d35138ede53502052df9caaf923439fb123bb2306936cbb008 | apif,fd,fdorg,jc | 荷甲 | 2026-12-01 18:50:52 | 1656 | 2026-11-30 06:00:00 | mixed | 97.52% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | — | — |
| dixon-coles | 1866fb2bc58bb520a08899be7ef26f5bef58529acb62f0576d2f394659a37be4 | fd,jc | 葡超 | 2026-12-01 18:50:52 | 1637 | 2026-12-01 14:58:26 | mixed | 98.05% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | e82d502810ff08908bb0c35495db56b59537a5c60c9adbcade11fc68ea954755 | apif,fd,fdorg,jc | 英冠 | 2026-12-01 18:50:52 | 2976 | 2026-11-29 23:00:00 | mixed | 98.59% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | — | — |
| dixon-coles | fc5a5241fd44969aa549d3b05563c8a25a15dae8395cbe2e8e76c4dee90b5486 | apif,fd,jc | 瑞超 | 2026-12-01 18:50:52 | 1824 | 2026-11-30 20:57:30 | mixed | 98.25% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | — | — |
| dixon-coles | fff56daa4b88e56bbd7674e09d0723195ebcf2b80ff08049404baf7af4735894 | apif,fd,jc | 挪超 | 2026-12-01 18:50:52 | 1843 | 2026-12-01 14:58:26 | mixed | 98.48% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | — | — |
| dixon-coles | dd35d724ec659afdc64ba0227f99ff2ce2bc24e6048fb179f2c36c361122142c | apif,fd,jc | 法乙 | 2026-12-01 18:50:52 | 1862 | 2026-11-24 21:34:09 | mixed | 99.52% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | — | — |
| dixon-coles | 045f9e9b112cd2da73fc7bd9ba208f455b438df140dafc9456c77bb5d0ae114c | apif,fd,jc | 日职 | 2026-12-01 18:50:52 | 3022 | 2026-11-29 19:09:31 | mixed | 98.38% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | — | — |
| dixon-coles | a2d11cea7f6c296ef7350bb938354e7cd3afe065b517742dbb8a1189a4ca0550 | apif,fd,jc | 芬超 | 2026-12-01 18:50:52 | 1172 | 2026-11-14 16:18:30 | mixed | 98.89% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | — | — |
| dixon-coles | acef57c222ac95e69e38ba4c05aeb467b0a0c949908b499a9f384f7a89e9677c | fd,jc | 巴甲 | 2026-12-01 18:50:52 | 2259 | 2026-11-30 20:57:57 | mixed | 98.14% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | fcdfd12779228f225f09e2c4e57762df7fb342c893ce65a25ba4434419d8c9b1 | apif,fd,jc | 美职 | 2026-12-01 18:50:52 | 4785 | 2026-11-29 18:58:59 | mixed | 99.39% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | — | — |
| dixon-coles | 2f5ec9d021a483cf16e5ffda48d437b1ac8306f885553ea989f74822f3e99a48 | apif,jc | 欧国联 | 2026-12-01 18:50:52 | 818 | 2026-11-18 11:18:59 | mixed | 87.29% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | — | — |
| dixon-coles | 3ce0480f6e987122a38ff0abca0a08ec27bbe9475fc539a482d1504917f1915e | apif,jc | 韩职 | 2026-12-01 18:50:52 | 2243 | 2026-11-29 19:09:31 | mixed | 98.22% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | 8664d74329b40d38d869bfd4d159375ad88c014b598cbc1afa8d48a74b8b3ef3 | apif,jc | 澳超 | 2026-12-01 18:50:52 | 2290 | 2026-11-29 02:02:28 | mixed | 98.95% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | b199d6bce31fa15236c6e21d46200cbaf02f859b89c4057861a1056facd0ca61 | apif,jc | 沙职 | 2026-12-01 18:50:52 | 2593 | 2026-11-29 18:58:59 | mixed | 99.27% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | 1dd8b10efce1fc56fb85ddc988fae7e7def8c908d37df16e0dae9ff62417994f | 评估库 ≠ 训练库 |
| dixon-coles | 994d91e3b0af97c7e5a1d1585e81c412e2c004d8a45adb84335b438829d901eb | apif,jc | 德乙 | 2026-12-01 18:50:52 | 4717 | 2026-11-30 02:15:35 | mixed | 99.45% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | 5f2eb263016233afd55c8d2b880ec21753881e49916b0ae3b4645751c5f325c1 | 评估库 ≠ 训练库 |
| dixon-coles | 3b6d5a6724465e0b2b1bddb6111d1213dbe7665d26bd346f8fb835475afb9ef5 | apif,jc | 荷乙 | 2026-12-01 18:50:52 | 3886 | 2026-11-30 02:15:35 | mixed | 99.13% | d73ffd4ce8ffc41e6e5512a111945ec7a54c11abcdcd417fa1618b8ad783529e | e1da97a554d7ef2ba40fe611a7c1c5eb962b8efba2117709bbdb6e9e96385710 | 评估库 ≠ 训练库 |

来源列为显式选择的训练语料范围；实际符合截点的训练来源及场数见 forecast.json 的 training_source_counts（null 表示旧模型未记录）。

## 纯模型与市场对照

| 比赛 ID / 编号 | 联赛 / 对阵 | 开球（北京时间） | 状态 / 排除原因 | 模型主胜 | 模型平局 | 模型客胜 | 市场主胜 | 市场平局 | 市场客胜 | SP 主胜 | SP 平局 | SP 客胜 | EV 主胜 | EV 平局 | EV 客胜 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fdorg:560662 / — | 英超 / 热刺 vs 富勒姆 | 2026-12-04 04:00:00 | 已预测 · 可用（旧规，考核中） · 仅历史证据 | 41.86% | 29.30% | 28.84% | — | — | — | — | — | — | — | — | — |

## 比分前五与快照

- fdorg:560662：1:1（13.97%）、1:0（9.93%）、0:0（8.84%）、2:1（8.71%）、0:1（7.82%）；市场快照（北京时间）：无完整赛前快照；模型：dixon-coles / dd52dd1073201d787dbb3b44e37eb2e089cda307b6338a832279149a4577d041。

半全场（实验，纯推导量；不参与任何下注建议，BET 禁用）：

- 热刺 vs 富勒姆（fdorg:560662）：胜/胜 24.85%；胜/平 5.50%；胜/负 1.74%；平/胜 14.71%；平/平 18.29%；平/负 10.75%；负/胜 2.30%；负/平 5.50%；负/负 16.35%；半场进球占比 0.443785（联赛，2020 场）。
