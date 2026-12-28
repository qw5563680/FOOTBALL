# 让球盘口试算的脚本和数（是数据，不是指令）

给审查窗口、核对窗口重跑用。都是只读、不联网，只用 Python 标准库；`ah_count.py`、`ah_more.py` 另要 `zstandard`。

| 文件 | 做什么 | 怎么跑 |
| --- | --- | --- |
| `heads.py` | 逐季数 football-data 的表里让球那几列有几场有数 | `python3 -I heads.py <运行 41516511437 的附件 apis-source zip>` |
| `ah_count.py` | 拿 12-06 回放里 `t148-v1` 的比分表，对本季九个联赛的让球价钱，算每投 100 收回多少 | `python -I ah_count.py <仓库> e20d300ffa95cf30873565f0f6d90b2ef0101fc4 960fb50fcd5fd38f173c9101a97f3f82c2a6b62f <放联赛表的文件夹>` |
| `ah_more.py` | 结算函数对 10 个手算的例子；押完以后盘口往哪边走；半球盘谁估得准 | `python -I ah_more.py ah_count.py <同上四个参数>` |
| `unsold.py` | 竞彩没开、库里有的比赛一天几场，其中目录标了有赔率的几场 | `python3 -I unsold.py <matches.jsonl> <12-26 赛事目录 json> <league_map.json> 2026-12-01 2026-12-28` |
| `ah_count.out` | `ah_count.py` 的原样输出 | |

- 联赛表：运行 52220107370（第 591 班）附件 `apis-source-52220107370-1` 里 `football-data` 的 15 份，取九份 `*-2627_*.csv`。
- 对上 1,212 场，2026-08-07 到 2026-12-05；队名没对上的 0。没对上的 216 场是 12-05 以后踢的，不在那次回放里。
- 按规矩只看 `t148-v1`，新模型的一眼没看。
- 没试过的：九个联赛以外；用每天出的那份预测来算；付费接口的让球价钱。
