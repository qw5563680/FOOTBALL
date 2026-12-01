# P2 预测报告

> **非购买建议 · BET 禁用 · 各联赛P2历史评估门槛见逐场状态**

常规 90 分钟含补时。纯模型仅使用球队历史比分；市场 SP 和去水概率单独对照。
EV 为模型概率 × SP − 1 的点估计，EV > 0.05 仅加粗显示，不构成 BET 或购买建议。

批次：46610781544-1-2026-12-04；模式：prematch。
生成时间（北京时间）：2026-12-01 17:06:56；数据截止（北京时间）：2026-12-01 17:06:42。

## 模型与训练范围

版本为模型文件 SHA256；所有展示时间均为北京时间。assumed 占比表示使用假定赛果可知时间的训练场次占比，不代表已核实发布时间。

| 模型 | 版本 SHA256 | 来源 | 联赛 | 模型截点 | 训练场数 | 最近赛果可知时间 | 可知依据 | assumed 占比 | 训练库 SHA256 | 评估库 SHA256 | 数据库说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dixon-coles | cf71b282c8314fc4e70ab858b1242342fbce17f13eea7908eb9150e56a02b9ee | fd,jc | 德甲 | 2026-12-01 17:03:24 | 1629 | 2026-11-30 20:57:57 | mixed | 94.54% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 946909d47b426e7468cf7eb52ec2cf65014b70141494b8b4f146b1eacc1526bd | fd,jc | 意甲 | 2026-12-01 17:03:24 | 2030 | 2026-12-01 14:58:26 | mixed | 94.73% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 6fc2c88e45b8a7bda5efdc05cfd3ff4a21cc775bcd425ff08e712d173d982b1e | fd,jc | 西甲 | 2026-12-01 17:03:24 | 2039 | 2026-12-01 14:58:26 | mixed | 95.14% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 6a8335f0de2023da9910a8c17b98bbcd4d9d9abe876b43cbedba4a7eb69b05f0 | fd,jc | 英超 | 2026-12-01 17:03:24 | 2020 | 2026-11-30 20:57:57 | mixed | 95.54% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | b6cdccfc8c79071b0a5513b2717c8e8a3d4a76a74c611f5331511570e87ceb4e | fd,jc | 法甲 | 2026-12-01 17:03:24 | 1786 | 2026-11-30 20:57:57 | mixed | 97.31% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 39734e8449c4848892fe408e25bdf19907824e7e499fce449ea2cf37e63d2145 | apif,fd,fdorg,jc | 荷甲 | 2026-12-01 17:03:24 | 1656 | 2026-11-30 06:00:00 | mixed | 97.52% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | — | — |
| dixon-coles | 576403f0532011d7e7a5ab00a87dd647c24ed01116c266caec022e61ee58ab42 | fd,jc | 葡超 | 2026-12-01 17:03:24 | 1637 | 2026-12-01 14:58:26 | mixed | 98.05% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 6b3b151eb912016c429986d9c8ad2328f1e782d4f5b2d80545d134ca48fa746c | apif,fd,fdorg,jc | 英冠 | 2026-12-01 17:03:24 | 2976 | 2026-11-29 23:00:00 | mixed | 98.59% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | — | — |
| dixon-coles | 3f0e8c2d25d11766cb7f832e0ebe4ac64258826ea0ee38ab5851c63e942c3c62 | apif,fd,jc | 瑞超 | 2026-12-01 17:03:24 | 1824 | 2026-11-30 20:57:30 | mixed | 98.25% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | — | — |
| dixon-coles | a06c198671ced650f1de37c77a5b9776a94e20c4141da06b8d76b12c1568ee69 | apif,fd,jc | 挪超 | 2026-12-01 17:03:24 | 1843 | 2026-12-01 14:58:26 | mixed | 98.48% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | — | — |
| dixon-coles | 4bc9cd27a599ca03a3adc8c3aa56906dadbb90243f3417ea7df24d6a524347ed | apif,fd,jc | 法乙 | 2026-12-01 17:03:24 | 1862 | 2026-11-24 21:34:09 | mixed | 99.52% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | — | — |
| dixon-coles | 27484146f761c37ab44ec2b01d54aa0424257874c8960595e44e0dda4cc601e6 | apif,fd,jc | 日职 | 2026-12-01 17:03:24 | 3022 | 2026-11-29 19:09:31 | mixed | 98.38% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | — | — |
| dixon-coles | 1ffb9d559eb2af2243922149b8b5f93fe65fc4bf745ce58324c44ef94b20d781 | apif,fd,jc | 芬超 | 2026-12-01 17:03:24 | 1172 | 2026-11-14 16:18:30 | mixed | 98.89% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | — | — |
| dixon-coles | 08f99c8972c616ce8fc7eda764eddbabd06290b8096c87d820197740153860ed | fd,jc | 巴甲 | 2026-12-01 17:03:24 | 2259 | 2026-11-30 20:57:57 | mixed | 98.14% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | ba525da0d0f2b0fd7808e4706a52feb4bc6bb428153cddcd1823c9e8535c4087 | apif,fd,jc | 美职 | 2026-12-01 17:03:24 | 4785 | 2026-11-29 18:58:59 | mixed | 99.39% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | — | — |
| dixon-coles | 87e2eb7f4d8524e5427a68cbd2385a2dc4ea3b99ac38f98931c0513f5f1d7f54 | apif,jc | 欧国联 | 2026-12-01 17:03:24 | 818 | 2026-11-18 11:18:59 | mixed | 87.29% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | — | — |
| dixon-coles | 2af15e93643a22b49707395762c50957587d3fc0e71a8af66948bbef48f2cb4e | apif,jc | 韩职 | 2026-12-01 17:03:24 | 2243 | 2026-11-29 19:09:31 | mixed | 98.22% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | 16548228c3c13d7668247104ea7b458c8378497366550ac8c8c014564dc95c2e | apif,jc | 澳超 | 2026-12-01 17:03:24 | 2290 | 2026-11-29 02:02:28 | mixed | 98.95% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | 56bbb4a50e1a86d1d25f0133409804296fb1e4dd4485ba7cf9f29aab30f4a59e | apif,jc | 沙职 | 2026-12-01 17:03:24 | 2593 | 2026-11-29 18:58:59 | mixed | 99.27% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | 1dd8b10efce1fc56fb85ddc988fae7e7def8c908d37df16e0dae9ff62417994f | 评估库 ≠ 训练库 |
| dixon-coles | e097c6abda30e75ef6251844f9ab4f33541485ceae9b6a9dbe66c32ffa7a0346 | apif,jc | 德乙 | 2026-12-01 17:03:24 | 4717 | 2026-11-30 02:15:35 | mixed | 99.45% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | 5f2eb263016233afd55c8d2b880ec21753881e49916b0ae3b4645751c5f325c1 | 评估库 ≠ 训练库 |
| dixon-coles | 43f24b4201fd96facbd121e2c945382a290eceb0ebd9d66845c72caeec33b4e7 | apif,jc | 荷乙 | 2026-12-01 17:03:24 | 3886 | 2026-11-30 02:15:35 | mixed | 99.13% | a4536873a97f9d23cccd21a175dfb7cd1185b2f2ea2c8ea8e69c2d1910b5b590 | e1da97a554d7ef2ba40fe611a7c1c5eb962b8efba2117709bbdb6e9e96385710 | 评估库 ≠ 训练库 |

来源列为显式选择的训练语料范围；实际符合截点的训练来源及场数见 forecast.json 的 training_source_counts（null 表示旧模型未记录）。

## 纯模型与市场对照

| 比赛 ID / 编号 | 联赛 / 对阵 | 开球（北京时间） | 状态 / 排除原因 | 模型主胜 | 模型平局 | 模型客胜 | 市场主胜 | 市场平局 | 市场客胜 | SP 主胜 | SP 平局 | SP 客胜 | EV 主胜 | EV 平局 | EV 客胜 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fdorg:560662 / — | 英超 / 热刺 vs 富勒姆 | 2026-12-04 04:00:00 | 已预测 · 可用（旧规，考核中） · 仅历史证据 | 41.86% | 29.30% | 28.84% | — | — | — | — | — | — | — | — | — |

## 比分前五与快照

- fdorg:560662：1:1（13.97%）、1:0（9.93%）、0:0（8.84%）、2:1（8.71%）、0:1（7.82%）；市场快照（北京时间）：无完整赛前快照；模型：dixon-coles / 6a8335f0de2023da9910a8c17b98bbcd4d9d9abe876b43cbedba4a7eb69b05f0。

半全场（实验，纯推导量；不参与任何下注建议，BET 禁用）：

- 热刺 vs 富勒姆（fdorg:560662）：胜/胜 24.85%；胜/平 5.50%；胜/负 1.74%；平/胜 14.71%；平/平 18.29%；平/负 10.75%；负/胜 2.30%；负/平 5.50%；负/负 16.35%；半场进球占比 0.443785（联赛，2020 场）。
