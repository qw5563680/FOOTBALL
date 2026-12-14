# P2 预测报告

> **非购买建议 · BET 禁用 · 各联赛P2历史评估门槛见逐场状态**

常规 90 分钟含补时。纯模型仅使用球队历史比分；市场 SP 和去水概率单独对照。
EV 为模型概率 × SP − 1 的点估计，EV > 0.05 仅加粗显示，不构成 BET 或购买建议。

批次：49354327433-1-2026-12-16；模式：prematch。
生成时间（北京时间）：2026-12-15 03:26:23；数据截止（北京时间）：2026-12-15 03:25:52。

## 模型与训练范围

版本为模型文件 SHA256；所有展示时间均为北京时间。assumed 占比表示使用假定赛果可知时间的训练场次占比，不代表已核实发布时间。

| 模型 | 版本 SHA256 | 来源 | 联赛 | 模型截点 | 训练场数 | 最近赛果可知时间 | 可知依据 | assumed 占比 | 训练库 SHA256 | 评估库 SHA256 | 数据库说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dixon-coles | 10315f3bee6cf0f936cb7bf026f46468c2fabf601b2979c1ac1489073ec81b72 | fd,jc | 德甲 | 2026-12-15 02:42:17 | 1644 | 2026-12-14 10:22:31 | mixed | 93.73% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | c7ac85dfb24ff42adda0ea8b546770a228fbf0323ed963569e3888b4d3d9241f | fd,jc | 意甲 | 2026-12-15 02:42:17 | 2046 | 2026-12-14 10:22:31 | mixed | 94.04% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | a58cea5be7edaa013220f629314d1243ec1918789b19141c1226a850947c6313 | fd,jc | 西甲 | 2026-12-15 02:42:17 | 2055 | 2026-12-14 10:22:08 | mixed | 94.70% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 6c7d6e4317c5103d74fda53f48a27b183b254e31c932f5717131707d051e1f0c | fd,jc | 英超 | 2026-12-15 02:42:17 | 2048 | 2026-12-14 10:22:31 | mixed | 94.34% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 880a8952a1a7613a230fc1fada4f7df04a88b4b36118cbe8da7afdb0ceb1ee83 | fd,jc | 法甲 | 2026-12-15 02:42:17 | 1799 | 2026-12-14 10:22:31 | mixed | 96.83% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 5a4ffd94a1e4ac1893e36badc12934f5d54e564a0a04e782e3ed0b66ac96c56c | apif,fd,fdorg,jc | 荷甲 | 2026-12-15 02:42:17 | 1672 | 2026-12-14 14:46:53 | mixed | 96.83% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 45b467dc394d950ae852a2e62b2c58ee849434600e687ac288b0836d12941b08 | fd,jc | 葡超 | 2026-12-15 02:42:17 | 1648 | 2026-12-14 10:22:08 | mixed | 97.75% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | 4a6ef9916c4df3b96ca555f235d9896874fa9a72f48521d0dec0f6c380f46263 | apif,fd,fdorg,jc | 英冠 | 2026-12-15 02:42:17 | 3012 | 2026-12-14 00:41:41 | mixed | 98.04% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 7c66914e15ba7af8a460f934000aceee70bd3dcc05d0fdd57b1bb63785ac8f14 | apif,fd,jc | 瑞超 | 2026-12-15 02:42:17 | 1826 | 2026-11-30 20:57:30 | mixed | 98.52% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 856f53c5d3b2977db89a20e0264660163d0c83ad38c7b663d8ed1085d0693273 | apif,fd,jc | 挪超 | 2026-12-15 02:42:17 | 1859 | 2026-12-14 10:22:31 | mixed | 98.28% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 967e117be807601378834daf2b3143879eb13f167da2f3d4b81833b2304db0df | apif,fd,jc | 法乙 | 2026-12-15 02:42:17 | 1874 | 2026-12-08 12:08:38 | mixed | 99.47% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 8c2b5e93352232848f20e4514dd345ef75efc6e5b2082a6a37db87a0ec55ae8d | apif,fd,jc | 日职 | 2026-12-15 02:42:17 | 3043 | 2026-12-13 17:09:10 | mixed | 98.09% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 125c6bece3860d738351a928ea5bff4f97c49d163d3873ad47773dad877670da | apif,fd,jc | 芬超 | 2026-12-15 02:42:17 | 1172 | 2026-11-14 16:18:30 | mixed | 98.89% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 34a6472e06eccc74af17aa2a84258ff25b99acea58727d741f0aec20f6f6cd99 | fd,jc | 巴甲 | 2026-12-15 02:42:17 | 2276 | 2026-12-03 11:30:00 | mixed | 98.15% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 043ffdcc0cf337a94369fd105a3500033c9e6bbb1c8684410b525eb5fdb31e09 | 评估库 ≠ 训练库 |
| dixon-coles | cfb049d18c077b0b4099b416e3f6d506369170d8614f006070c8ce2326d2ee6f | apif,fd,jc | 美职 | 2026-12-15 02:42:17 | 4796 | 2026-12-13 16:40:47 | mixed | 99.46% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 696d5ffa5646fdfef7abc6a16f23f8977931cbf7f1db6fa2bb757bace980cdd0 | apif,fd,fdorg,jc | 欧战 | 2026-12-15 02:42:17 | 28444 | 2026-12-14 14:46:53 | mixed | 96.91% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 385035b903b4aa575365a8635f187e7d18bd49b5c24ab46cdfdfd5ed386ea1dd | 评估库 ≠ 训练库 |
| dixon-coles | 8a88be7b12ab4590d369a36b8a1d4cff501a94e222b6fefda496ad14310da01d | apif,fd,jc | 德国杯 | 2026-12-15 02:42:17 | 6904 | 2026-12-14 10:22:31 | mixed | 97.75% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 4547a2c4f5b0748fde7117da76bcc1b06640eee8bef2d6cc1414a48eb3b7d7a4 | apif,fd,jc | 意大利杯 | 2026-12-15 02:42:17 | 2300 | 2026-12-14 10:22:31 | mixed | 94.48% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 2012141f6bd0e9ccef0bfb0420b15aaebce9c326fa992080d8d93b8d6e5eba88 | apif,fd,jc | 英格兰杯赛 | 2026-12-15 02:42:17 | 5823 | 2026-12-14 10:22:31 | mixed | 96.99% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | d72cee945efd9eb65b44390a311d7d1e9c16a76dd06bc4f6ec0a5eca1a559509 | apif,fd,jc | 西班牙杯赛 | 2026-12-15 02:42:17 | 2259 | 2026-12-14 10:22:08 | mixed | 95.17% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | df677ebddf65091d3cf245ff1ec0764f544a9be6bc30b06f619b26c527d2de69 | apif,fd,jc | 日联赛杯 | 2026-12-15 02:42:17 | 3508 | 2026-12-13 17:09:10 | mixed | 98.06% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 1d6bf30dbb45e3955e68d2c2a2033a4e423464da8c79754982e042e575849004 | apif,fd,jc | 韩国杯 | 2026-12-15 02:42:17 | 2382 | 2026-12-12 16:52:46 | mixed | 97.98% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | d6fd1435587023b53c0f85154d8cf41ae8c272fca81f3503e251640a679f5263 | apif,fd,jc | 亚冠精英 | 2026-12-15 02:42:17 | 7793 | 2026-12-13 19:23:08 | mixed | 98.06% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | cb931a9e3c0869c93cd9670a4a44a8ee5f97fc548a04631cb43ed8abe4cdf273 | apif,jc | 欧国联 | 2026-12-15 02:42:17 | 7099 | 2026-12-14 07:30:00 | mixed | 99.82% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | — | — |
| dixon-coles | 9d93afb3cdbd2b88b936aad92a364ed82aaa9e9f13aec092d8f7fca7e7fc6279 | apif,jc | 韩职 | 2026-12-15 02:42:17 | 2251 | 2026-12-12 16:52:46 | mixed | 97.87% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | 2ff8466a8b3f246c9554788468bab94543601a36586a8559a1874945cd74474a | apif,jc | 澳超 | 2026-12-15 02:42:17 | 2299 | 2026-12-13 19:23:08 | mixed | 98.56% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 1f5a99bfad007629272d2272fc0dfb10d4a11b9e0dcad775bb22f7dbc4d5f44f | 评估库 ≠ 训练库 |
| dixon-coles | f1c4daf5115292fc5f67f267e33de0f43d09ae54fd5e652520d2915710c6d725 | apif,jc | 沙职 | 2026-12-15 02:42:17 | 2615 | 2026-12-13 09:33:28 | mixed | 98.55% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 1dd8b10efce1fc56fb85ddc988fae7e7def8c908d37df16e0dae9ff62417994f | 评估库 ≠ 训练库 |
| dixon-coles | 40f9dd6b43d193f0a5387f3a8b8445f9cec89764463262ad87b5f85fa80234c9 | apif,jc | 德乙 | 2026-12-15 02:42:17 | 4735 | 2026-12-14 00:41:45 | mixed | 99.07% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | 5f2eb263016233afd55c8d2b880ec21753881e49916b0ae3b4645751c5f325c1 | 评估库 ≠ 训练库 |
| dixon-coles | 1b778e2b6350399500258ef5502bb1737512cd8cfe8628ca587c91284cc0c198 | apif,jc | 荷乙 | 2026-12-15 02:42:17 | 3909 | 2026-12-12 10:50:36 | mixed | 98.54% | e2ea3de1ca19fc0f2a32186688ab9631445dbb13f7973b5f6abd6570bc77be7c | e1da97a554d7ef2ba40fe611a7c1c5eb962b8efba2117709bbdb6e9e96385710 | 评估库 ≠ 训练库 |

来源列为显式选择的训练语料范围；实际符合截点的训练来源及场数见 forecast.json 的 training_source_counts（null 表示旧模型未记录）。

## 纯模型与市场对照

| 比赛 ID / 编号 | 联赛 / 对阵 | 开球（北京时间） | 状态 / 排除原因 | 模型主胜 | 模型平局 | 模型客胜 | 市场主胜 | 市场平局 | 市场客胜 | SP 主胜 | SP 平局 | SP 客胜 | EV 主胜 | EV 平局 | EV 客胜 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

## 比分前五与快照

