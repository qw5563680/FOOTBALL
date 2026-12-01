# P2 预测报告

> **非购买建议 · BET 禁用 · 各联赛P2历史评估门槛见逐场状态**

常规 90 分钟含补时。纯模型仅使用球队历史比分；市场 SP 和去水概率单独对照。
EV 为模型概率 × SP − 1 的点估计，EV > 0.05 仅加粗显示，不构成 BET 或购买建议。

批次：46616330032-1-2026-12-04；模式：prematch。
生成时间（北京时间）：2026-12-01 17:47:23；数据截止（北京时间）：2026-12-01 17:47:07。

## 模型与训练范围

版本为模型文件 SHA256；所有展示时间均为北京时间。assumed 占比表示使用假定赛果可知时间的训练场次占比，不代表已核实发布时间。

| 模型 | 版本 SHA256 | 来源 | 联赛 | 模型截点 | 训练场数 | 最近赛果可知时间 | 可知依据 | assumed 占比 | 训练库 SHA256 | 评估库 SHA256 | 数据库说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dixon-coles | 68bc9a116a1b90ea6d76fe2612bd30723df92fdf4e15076b4db24f730456b05d | fd,jc | 德甲 | 2026-12-01 17:43:31 | 1629 | 2026-11-30 20:57:57 | mixed | 94.54% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 1fbb7c6e30b4ff38d4ef94af4039307ca3a321ff0d6986d79f6a1cee6cca4fd9 | fd,jc | 意甲 | 2026-12-01 17:43:31 | 2030 | 2026-12-01 14:58:26 | mixed | 94.73% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | dbd659f6df77a9f6b94759e68edf9fe76a0030b5f9a5b49b05b7c940a3b876c9 | fd,jc | 西甲 | 2026-12-01 17:43:31 | 2039 | 2026-12-01 14:58:26 | mixed | 95.14% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | c0536f674c91db495927ba39030329d7ed2d6b1fc7a723d59e5b3f689024c9b5 | fd,jc | 英超 | 2026-12-01 17:43:31 | 2020 | 2026-11-30 20:57:57 | mixed | 95.54% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | c627e0fdd33626d4e87594d8b16ae3f67d7f62492f6d3bdec3043882fa8be203 | fd,jc | 法甲 | 2026-12-01 17:43:31 | 1786 | 2026-11-30 20:57:57 | mixed | 97.31% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | a4b0ef29b738a4e2f925cba703f710872ce837b2411c39782f059b4382d2b002 | apif,fd,fdorg,jc | 荷甲 | 2026-12-01 17:43:31 | 1656 | 2026-11-30 06:00:00 | mixed | 97.52% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | — | — |
| dixon-coles | 3991f0367a915f1826d95b8afd8d9adbcd23c92734db31528b07ee66a2bc4e00 | fd,jc | 葡超 | 2026-12-01 17:43:31 | 1637 | 2026-12-01 14:58:26 | mixed | 98.05% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 83cf64b8c7de7fb4a1f4d3f045c2ae91543032e656a9cef5af0617ae17080731 | apif,fd,fdorg,jc | 英冠 | 2026-12-01 17:43:31 | 2976 | 2026-11-29 23:00:00 | mixed | 98.59% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | — | — |
| dixon-coles | f1297d076d7474998880759ea1cf18c6d675485ed5c8692f53e8d734de9dbc40 | apif,fd,jc | 瑞超 | 2026-12-01 17:43:31 | 1824 | 2026-11-30 20:57:30 | mixed | 98.25% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | — | — |
| dixon-coles | 5e88120167f91c2c174963c5f345a59246cf53bac72c2ca4a2963cbefff5805f | apif,fd,jc | 挪超 | 2026-12-01 17:43:31 | 1843 | 2026-12-01 14:58:26 | mixed | 98.48% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | — | — |
| dixon-coles | 20c966ba7817da9018280bfbaf11d509b3c57b61bf44f4cd5321ca774d18f658 | apif,fd,jc | 法乙 | 2026-12-01 17:43:31 | 1862 | 2026-11-24 21:34:09 | mixed | 99.52% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | — | — |
| dixon-coles | 08bbeacf2ea805169f53479f8d0736762cb8695c287d5847d62e5cd19c86782f | apif,fd,jc | 日职 | 2026-12-01 17:43:31 | 3022 | 2026-11-29 19:09:31 | mixed | 98.38% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | — | — |
| dixon-coles | 9bd41bd17be4c4241b8edfaba0520e37b4223b83b171460efd382c45a0dd8eb9 | apif,fd,jc | 芬超 | 2026-12-01 17:43:31 | 1172 | 2026-11-14 16:18:30 | mixed | 98.89% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | — | — |
| dixon-coles | 030bbca88dac94681c132750d0bba7ec54736ab1eac92e6533893f11c63c5542 | fd,jc | 巴甲 | 2026-12-01 17:43:31 | 2259 | 2026-11-30 20:57:57 | mixed | 98.14% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 8901be41f552594310b24918a59aa9b5d7c425ef2d60acc3e71990de365133ab | apif,fd,jc | 美职 | 2026-12-01 17:43:31 | 4785 | 2026-11-29 18:58:59 | mixed | 99.39% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | — | — |
| dixon-coles | 97fc24a1dc747eeed27ca60388d2128cde0cd695cf0f3a53636396b29685a797 | apif,jc | 欧国联 | 2026-12-01 17:43:31 | 818 | 2026-11-18 11:18:59 | mixed | 87.29% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | — | — |
| dixon-coles | 55bce8bc8e9db298603a7745180a75a03baaafeaf2ed0eafcfbaea73a8e6aa5b | apif,jc | 韩职 | 2026-12-01 17:43:31 | 2243 | 2026-11-29 19:09:31 | mixed | 98.22% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | bc4b48d3eb7c20b32efdf26328d41c090ec96c1dcadd0d51fc7a328ec935b561 | apif,jc | 澳超 | 2026-12-01 17:43:31 | 2290 | 2026-11-29 02:02:28 | mixed | 98.95% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | 7bb213fca3a039d92bf48aadbd6e69b33fe796b501bc56e9b71c703c189776b1 | apif,jc | 沙职 | 2026-12-01 17:43:31 | 2593 | 2026-11-29 18:58:59 | mixed | 99.27% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | 1dd8b10efce1fc56fb85ddc988fae7e7def8c908d37df16e0dae9ff62417994f | 评估库 ≠ 训练库 |
| dixon-coles | e58e67bcf3aa755e23f8faf943897cf70252644d17489f52428367a5bbd29242 | apif,jc | 德乙 | 2026-12-01 17:43:31 | 4717 | 2026-11-30 02:15:35 | mixed | 99.45% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | 5f2eb263016233afd55c8d2b880ec21753881e49916b0ae3b4645751c5f325c1 | 评估库 ≠ 训练库 |
| dixon-coles | d791bdf3aef79a1894b4753ed26d2499fc6e7476139fc7a24f0e6d8dcc88c3b6 | apif,jc | 荷乙 | 2026-12-01 17:43:31 | 3886 | 2026-11-30 02:15:35 | mixed | 99.13% | aa1bde111e6288fadf77301c4f3eb233e7fd0ecf047976abc2f0d19e3292422b | e1da97a554d7ef2ba40fe611a7c1c5eb962b8efba2117709bbdb6e9e96385710 | 评估库 ≠ 训练库 |

来源列为显式选择的训练语料范围；实际符合截点的训练来源及场数见 forecast.json 的 training_source_counts（null 表示旧模型未记录）。

## 纯模型与市场对照

| 比赛 ID / 编号 | 联赛 / 对阵 | 开球（北京时间） | 状态 / 排除原因 | 模型主胜 | 模型平局 | 模型客胜 | 市场主胜 | 市场平局 | 市场客胜 | SP 主胜 | SP 平局 | SP 客胜 | EV 主胜 | EV 平局 | EV 客胜 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fdorg:560662 / — | 英超 / 热刺 vs 富勒姆 | 2026-12-04 04:00:00 | 已预测 · 可用（旧规，考核中） · 仅历史证据 | 41.86% | 29.30% | 28.84% | — | — | — | — | — | — | — | — | — |

## 比分前五与快照

- fdorg:560662：1:1（13.97%）、1:0（9.93%）、0:0（8.84%）、2:1（8.71%）、0:1（7.82%）；市场快照（北京时间）：无完整赛前快照；模型：dixon-coles / c0536f674c91db495927ba39030329d7ed2d6b1fc7a723d59e5b3f689024c9b5。

半全场（实验，纯推导量；不参与任何下注建议，BET 禁用）：

- 热刺 vs 富勒姆（fdorg:560662）：胜/胜 24.85%；胜/平 5.50%；胜/负 1.74%；平/胜 14.71%；平/平 18.29%；平/负 10.75%；负/胜 2.30%；负/平 5.50%；负/负 16.35%；半场进球占比 0.443785（联赛，2020 场）。
