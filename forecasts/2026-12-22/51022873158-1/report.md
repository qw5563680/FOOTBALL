# P2 预测报告

> **非购买建议 · BET 禁用 · 各联赛P2历史评估门槛见逐场状态**

常规 90 分钟含补时。纯模型仅使用球队历史比分；市场 SP 和去水概率单独对照。
EV 为模型概率 × SP − 1 的点估计，EV > 0.05 仅加粗显示，不构成 BET 或购买建议。

批次：51022873158-1-2026-12-22；模式：prematch。
生成时间（北京时间）：2026-12-22 19:04:52；数据截止（北京时间）：2026-12-22 19:04:36。

## 模型与训练范围

版本为模型文件 SHA256；所有展示时间均为北京时间。assumed 占比表示使用假定赛果可知时间的训练场次占比，不代表已核实发布时间。

| 模型 | 版本 SHA256 | 来源 | 联赛 | 模型截点 | 训练场数 | 最近赛果可知时间 | 可知依据 | assumed 占比 | 训练库 SHA256 | 评估库 SHA256 | 数据库说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dixon-coles | 9aa5507ede2e5a7fafadf0d3c3f3437fbf9acee0843ad7a16900881fd01c1863 | fd,jc | 德甲 | 2026-12-22 18:12:55 | 1654 | 2026-12-21 14:07:30 | mixed | 93.35% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 190bd9b0f858aeb06f828eaddf293a7edbab5d3e57b5024995efcecb1216a765 | fd,jc | 意甲 | 2026-12-22 18:12:55 | 2057 | 2026-12-21 14:07:30 | mixed | 93.68% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 4907b0627cf1c395c9d61c92d33291244329dd9e3173a47508689dcc4d755cae | fd,jc | 西甲 | 2026-12-22 18:12:55 | 2066 | 2026-12-22 12:16:36 | mixed | 94.43% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 9e34f219264f97cbc04e90e70a11c9076ac7ea612960d1d72ac942ed0b1e8709 | fd,jc | 英超 | 2026-12-22 18:12:55 | 2059 | 2026-12-22 12:16:36 | mixed | 93.88% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | d5f6d657068daa05a27934f1b07c680314d20e2f7198501b79bc26ae3b036557 | fd,jc | 法甲 | 2026-12-22 18:12:55 | 1804 | 2026-12-14 10:22:31 | mixed | 96.84% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 90a1d05b4f47e3cd2dfa7dde80d60ebb32e10665f63c34a619635f62d0c0a72f | apif,fd,fdorg,jc | 荷甲 | 2026-12-22 18:12:55 | 1681 | 2026-12-21 12:35:24 | mixed | 96.67% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | b3c3c55738272a7eb809079e52fee579907df4714626c810793f86accb8c8d35 | fd,jc | 葡超 | 2026-12-22 18:12:55 | 1657 | 2026-12-22 12:16:36 | mixed | 97.59% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | fcb7c81892613dce811fcdc11e68ac6ff322ddab252333487d92e3490267e6f0 | apif,fd,fdorg,jc | 英冠 | 2026-12-22 18:12:55 | 3024 | 2026-12-20 01:16:23 | mixed | 97.98% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | 0e7372f6bcedf2ea21aca84815ffc553a1dfa3a60497b0827be8a9d1d9a24b7b | apif,fd,jc | 瑞超 | 2026-12-22 18:12:55 | 1826 | 2026-11-30 20:57:30 | mixed | 98.52% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | b4f73cf139a6fd24cdcab231e4d5f57f2222169263e8b19d6287d0a3fdfc9bcf | apif,fd,jc | 挪超 | 2026-12-22 18:12:55 | 1861 | 2026-12-14 10:22:31 | mixed | 98.55% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | a4dc2d57faaaaae10948d35828c16543eb3e2e923f47a3132eac8e6b28f855c6 | apif,fd,jc | 法乙 | 2026-12-22 18:12:55 | 1885 | 2026-12-15 12:27:40 | mixed | 99.42% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | 51a7915f4d0b479f3c5b79e6c7c74755adf9221c97cb044407809f328d004aa9 | apif,fd,jc | 日职 | 2026-12-22 18:12:55 | 3672 | 2026-12-20 14:43:34 | mixed | 98.28% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | 44328e0e6507b36426aa01b40920f930a7ed4a79b1a20aadb252faafb61b71c3 | apif,fd,jc | 芬超 | 2026-12-22 18:12:55 | 1172 | 2026-11-14 16:18:30 | mixed | 98.89% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | 0aa61f5d7bcc778ee8c9ca19b6d93b758af8fffc809cb896a1497cbe329e19e5 | fd,jc | 巴甲 | 2026-12-22 18:12:55 | 2280 | 2026-12-03 11:30:00 | mixed | 98.16% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 63589a85295c0bd42fc69b8e238dc725a2b55cd82e1b60b98497806765afb93f | apif,fd,jc | 美职 | 2026-12-22 18:12:55 | 4812 | 2026-12-19 14:46:27 | mixed | 99.46% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | 2275e443812fe16122a8317731e9ed02f5dea29698da6abfa75b8fe2d9e76672 | apif,fd,fdorg,jc | 欧战 | 2026-12-22 18:12:55 | 28536 | 2026-12-22 12:16:36 | mixed | 96.78% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 385035b903b4aa575365a8635f187e7d18bd49b5c24ab46cdfdfd5ed386ea1dd | 评估库 ≠ 训练库 |
| dixon-coles | 3ee679d288b479f4c49500b6d13d952a6f6c486b1281575124759841ff310703 | apif,fd,jc | 德国杯 | 2026-12-22 18:12:55 | 6923 | 2026-12-21 14:07:30 | mixed | 97.53% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | 032c424de53bf3650a3c46572f793732da59631fbb5e3d89ba007867598259e1 | apif,fd,jc | 意大利杯 | 2026-12-22 18:12:55 | 2312 | 2026-12-21 14:07:30 | mixed | 94.12% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | b7887e642fbb779632f1898f5b7fbf34e7f8bdf2ab13e961cf8387bc60b2fbb9 | apif,fd,jc | 英格兰杯赛 | 2026-12-22 18:12:55 | 5848 | 2026-12-22 12:16:36 | mixed | 96.77% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | 48838343670fbfc14598e82969f8cf3582786766f3ecc43b9c118198cef5428b | apif,fd,jc | 西班牙杯赛 | 2026-12-22 18:12:55 | 2270 | 2026-12-22 12:16:36 | mixed | 94.93% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | 06dacf8a3606cd0b8b49670cc268a3ed0369d63701e37d26cbfe8e107e81336f | apif,fd,jc | 日联赛杯 | 2026-12-22 18:12:55 | 4144 | 2026-12-20 14:43:34 | mixed | 98.21% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | 36de1b721d1e6b2be8863137fda68119d0a1b64507d1036c93f13012e280c924 | apif,fd,jc | 韩国杯 | 2026-12-22 18:12:55 | 2382 | 2026-12-12 16:52:46 | mixed | 97.98% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | c6076576cd9dd7286845c21a1f7315368eebb75fb6a324519a9b326c0f6021a8 | apif,fd,jc | 亚冠精英 | 2026-12-22 18:12:55 | 8429 | 2026-12-21 19:20:22 | mixed | 98.07% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | 285d21184a8dde771bc468d7a0e13cb46bfd7487c0cd179f87015810dc8465e3 | apif,jc | 欧国联 | 2026-12-22 18:12:55 | 7099 | 2026-12-14 07:30:00 | mixed | 99.82% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | — | — |
| dixon-coles | 56667f1b2b3f21d00952269ddd6a6183ac85a563404b01bd172b8a9d25b85297 | apif,jc | 韩职 | 2026-12-22 18:12:55 | 2251 | 2026-12-12 16:52:46 | mixed | 97.87% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | 54db12cdeded00fe8126b8c8e502fd97e69debcc0c33050a9d564b599cb70628 | apif,jc | 澳超 | 2026-12-22 18:12:55 | 2306 | 2026-12-21 19:20:22 | mixed | 98.27% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | 66ae17a0d70a8e54bf6451f6e0564b30e8cbc345c50684628575dc839222e007 | apif,jc | 沙职 | 2026-12-22 18:12:55 | 2626 | 2026-12-22 04:11:15 | mixed | 98.13% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 1dd8b10efce1fc56fb85ddc988fae7e7def8c908d37df16e0dae9ff62417994f | 评估库 ≠ 训练库 |
| dixon-coles | 456142063c0a6deb2c19dc688d90bfee602b2a68f7c75b9611093e184b80bc38 | apif,jc | 德乙 | 2026-12-22 18:12:55 | 4744 | 2026-12-20 23:28:37 | mixed | 98.88% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | 5f2eb263016233afd55c8d2b880ec21753881e49916b0ae3b4645751c5f325c1 | 评估库 ≠ 训练库 |
| dixon-coles | 7a505a13f8d80db6d0eded3ebc8749336c33fd390a01ed60ce369c465afbc11f | apif,jc | 荷乙 | 2026-12-22 18:12:55 | 3921 | 2026-12-20 07:36:18 | mixed | 98.24% | 6ec0d7d1f25cedf5bbc9175d057deaace47758dbb9beba42c5873963a3313b09 | e1da97a554d7ef2ba40fe611a7c1c5eb962b8efba2117709bbdb6e9e96385710 | 评估库 ≠ 训练库 |

来源列为显式选择的训练语料范围；实际符合截点的训练来源及场数见 forecast.json 的 training_source_counts（null 表示旧模型未记录）。

## 纯模型与市场对照

| 比赛 ID / 编号 | 联赛 / 对阵 | 开球（北京时间） | 状态 / 排除原因 | 模型主胜 | 模型平局 | 模型客胜 | 市场主胜 | 市场平局 | 市场客胜 | SP 主胜 | SP 平局 | SP 客胜 | EV 主胜 | EV 平局 | EV 客胜 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jc:2043596 / 周一002 | 葡超 / 里奥阿维 vs 本菲卡 | 2026-12-22 02:45:00 | 排除：预测截点时已开赛 | — | — | — | — | — | — | — | — | — | — | — | — |
| jc:2043597 / 周一003 | 英超 / 切尔西 vs 维拉 | 2026-12-22 04:00:00 | 排除：预测截点时已开赛 | — | — | — | — | — | — | — | — | — | — | — | — |
| jc:2043598 / 周一004 | 西甲 / 毕尔巴鄂 vs 贝蒂斯 | 2026-12-22 04:00:00 | 排除：预测截点时已开赛 | — | — | — | — | — | — | — | — | — | — | — | — |
| jc:2043599 / 周一005 | 葡超 / 法马利康 vs 波尔图 | 2026-12-22 04:45:00 | 排除：预测截点时已开赛 | — | — | — | — | — | — | — | — | — | — | — | — |

## 比分前五与快照


## 球队＋市场（实验）

- jc:2043596：未生成（球队模型未生成）。
- jc:2043597：未生成（球队模型未生成）。
- jc:2043598：未生成（球队模型未生成）。
- jc:2043599：未生成（球队模型未生成）。
