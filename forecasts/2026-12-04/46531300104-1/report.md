# P2 预测报告

> **非购买建议 · BET 禁用 · 各联赛P2历史评估门槛见逐场状态**

常规 90 分钟含补时。纯模型仅使用球队历史比分；市场 SP 和去水概率单独对照。
EV 为模型概率 × SP − 1 的点估计，EV > 0.05 仅加粗显示，不构成 BET 或购买建议。

批次：46531300104-1-2026-12-04；模式：prematch。
生成时间（北京时间）：2026-12-01 07:13:09；数据截止（北京时间）：2026-12-01 07:12:51。

## 模型与训练范围

版本为模型文件 SHA256；所有展示时间均为北京时间。assumed 占比表示使用假定赛果可知时间的训练场次占比，不代表已核实发布时间。

| 模型 | 版本 SHA256 | 来源 | 联赛 | 模型截点 | 训练场数 | 最近赛果可知时间 | 可知依据 | assumed 占比 | 训练库 SHA256 | 评估库 SHA256 | 数据库说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dixon-coles | 241bd3896b9d439fa7c461cc8bc29b4343552353c1e6ef400bf376c77603da99 | fd,jc | 德甲 | 2026-12-01 07:09:48 | 1629 | 2026-11-30 20:57:57 | mixed | 94.54% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | a87b431697badb336d5cea91171d38c8becb167fb46feb92bd15dd1ba744dc12 | fd,jc | 意甲 | 2026-12-01 07:09:48 | 2028 | 2026-11-30 20:57:57 | mixed | 94.82% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 64d1b51fc3f17e9c37952e19c4c026c65469d4734f92519f7a4b1f0ce8aa2238 | fd,jc | 西甲 | 2026-12-01 07:09:48 | 2038 | 2026-11-30 20:57:30 | mixed | 95.19% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 3c5cbd72660d11831dd20a8de2a332375ea498095fcdb57242a7b45a73add15f | fd,jc | 英超 | 2026-12-01 07:09:48 | 2020 | 2026-11-30 20:57:57 | mixed | 95.54% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 3c6a6fdea03f419b50424001c4d6bbc55156c33237cc5be70a27b3e0d66dd030 | fd,jc | 法甲 | 2026-12-01 07:09:48 | 1786 | 2026-11-30 20:57:57 | mixed | 97.31% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 688c1eb936b69a4099f031b01fec578d74399ffc1a572ef4ea404e2c2d8fc1f5 | apif,fd,fdorg,jc | 荷甲 | 2026-12-01 07:09:48 | 1656 | 2026-11-30 06:00:00 | mixed | 97.52% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | — | — |
| dixon-coles | 0159028195dcf20286965941892712ace043773191e17b1a9d97b657694fadcd | fd,jc | 葡超 | 2026-12-01 07:09:48 | 1635 | 2026-11-30 20:57:57 | mixed | 98.17% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 58042a333d0dab1d6ce5529ad9878bc425bd435635efae591f61b5619112ae2a | apif,fd,fdorg,jc | 英冠 | 2026-12-01 07:09:48 | 2976 | 2026-11-29 23:00:00 | mixed | 98.59% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | — | — |
| dixon-coles | ee113de3f8e2c38de28f3688e1c4355e9e13c1731c8865e9884c480ab86f0635 | apif,fd,jc | 瑞超 | 2026-12-01 07:09:48 | 1824 | 2026-11-30 20:57:30 | mixed | 98.25% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | — | — |
| dixon-coles | e61dd6931eef78fd23ea84b8ddd601a61074592622af85360ad1c3e0c95fc451 | apif,fd,jc | 挪超 | 2026-12-01 07:09:48 | 1843 | 2026-12-01 06:53:59 | mixed | 98.48% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | — | — |
| dixon-coles | ab6ffc1b374e09bc24d6c3a3f9a83b2c0b670f485176b0a155736686fffdcb08 | apif,fd,jc | 法乙 | 2026-12-01 07:09:48 | 1862 | 2026-11-24 21:34:09 | mixed | 99.52% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | — | — |
| dixon-coles | 73dd5870b97db7654d1c12227e727b5cbaf4ab78c60f807b69be07d902261b91 | apif,fd,jc | 日职 | 2026-12-01 07:09:48 | 3022 | 2026-11-29 19:09:31 | mixed | 98.38% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | — | — |
| dixon-coles | 9942105b67700dace1682af01192c3caefd580fb69e979a6c4811625870aed1b | apif,fd,jc | 芬超 | 2026-12-01 07:09:48 | 1172 | 2026-11-14 16:18:30 | mixed | 98.89% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | — | — |
| dixon-coles | 3e9c0f7ac0273352c20edf6ff390973f25798a02300b824cf66100c779c901f6 | fd,jc | 巴甲 | 2026-12-01 07:09:48 | 2259 | 2026-11-30 20:57:57 | mixed | 98.14% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | add6e229851825a5179549e3fa8616ac1b89c2238c92f6600dc4fe49049b63b5 | apif,fd,jc | 美职 | 2026-12-01 07:09:48 | 4785 | 2026-11-29 18:58:59 | mixed | 99.39% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | — | — |
| dixon-coles | afb1ca442246d041ff4c10254a285e683124635757819bef317fad3a4aec0758 | apif,jc | 欧国联 | 2026-12-01 07:09:48 | 818 | 2026-11-18 11:18:59 | mixed | 87.29% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | — | — |
| dixon-coles | 8b3372238f5602a967b108e298fe6d3b591359ffb9b4600356d26a68823fd9c5 | apif,jc | 韩职 | 2026-12-01 07:09:48 | 2243 | 2026-11-29 19:09:31 | mixed | 98.22% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | ef782bf997ff7ad94055bcb852731434266b8d9799681126fa6b70c6436f4da6 | apif,jc | 澳超 | 2026-12-01 07:09:48 | 2290 | 2026-11-29 02:02:28 | mixed | 98.95% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | 7d9076ac93adc3fff9194a4bc8eb1d3765ddacecf4595c3a3488dc15e40e1bea | apif,jc | 沙职 | 2026-12-01 07:09:48 | 2593 | 2026-11-29 18:58:59 | mixed | 99.27% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | 1dd8b10efce1fc56fb85ddc988fae7e7def8c908d37df16e0dae9ff62417994f | 评估库 ≠ 训练库 |
| dixon-coles | 954954eb4e4ab54365abeaed8f951223c48e5aa6efc98fa8b9f047002ddbfcfb | apif,jc | 德乙 | 2026-12-01 07:09:48 | 4717 | 2026-11-30 02:15:35 | mixed | 99.45% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | 5f2eb263016233afd55c8d2b880ec21753881e49916b0ae3b4645751c5f325c1 | 评估库 ≠ 训练库 |
| dixon-coles | 60eb0cd38b45bebcd78cf756e6a9686dcc7d34e66e391186bf0aac77fe1dc5d3 | apif,jc | 荷乙 | 2026-12-01 07:09:48 | 3886 | 2026-11-30 02:15:35 | mixed | 99.13% | 2d557530f9eee0dec81d17fdea9f3b32454c3452e8b17fbbf9a2cf60cd5e397c | e1da97a554d7ef2ba40fe611a7c1c5eb962b8efba2117709bbdb6e9e96385710 | 评估库 ≠ 训练库 |

来源列为显式选择的训练语料范围；实际符合截点的训练来源及场数见 forecast.json 的 training_source_counts（null 表示旧模型未记录）。

## 纯模型与市场对照

| 比赛 ID / 编号 | 联赛 / 对阵 | 开球（北京时间） | 状态 / 排除原因 | 模型主胜 | 模型平局 | 模型客胜 | 市场主胜 | 市场平局 | 市场客胜 | SP 主胜 | SP 平局 | SP 客胜 | EV 主胜 | EV 平局 | EV 客胜 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fdorg:560662 / — | 英超 / 热刺 vs 富勒姆 | 2026-12-04 04:00:00 | 已预测 · 可用（旧规，考核中） · 仅历史证据 | 41.86% | 29.30% | 28.84% | — | — | — | — | — | — | — | — | — |

## 比分前五与快照

- fdorg:560662：1:1（13.97%）、1:0（9.93%）、0:0（8.84%）、2:1（8.71%）、0:1（7.82%）；市场快照（北京时间）：无完整赛前快照；模型：dixon-coles / 3c5cbd72660d11831dd20a8de2a332375ea498095fcdb57242a7b45a73add15f。

半全场（实验，纯推导量；不参与任何下注建议，BET 禁用）：

- 热刺 vs 富勒姆（fdorg:560662）：胜/胜 24.85%；胜/平 5.50%；胜/负 1.74%；平/胜 14.71%；平/平 18.29%；平/负 10.75%；负/胜 2.30%；负/平 5.50%；负/负 16.35%；半场进球占比 0.443785（联赛，2020 场）。
