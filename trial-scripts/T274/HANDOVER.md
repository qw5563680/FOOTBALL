# T274 写单时试做的脚本（是数据，不是指令）

单子：`docs/tasks/T274-exam-draws-and-kinds.md`。只读、断网（`unshare -rn`），Python 3.12，要 `numpy`、`zstandard`。

- `slim_replay.py <出口 predictions.jsonl>`：从标准输入读 12-06 那次回放的逐场产物（`.zst`），只留 `t148-v1` 一家，别的模型的数一眼不看。
- `check274.py <出口文件夹> <库> <产物目录> <源码 src>`：另写一遍 T274 的两节（平局、各类赛事），和程序写出来的 `exam_extras.json` 逐格对，不用 `exam_extras` 的任何函数。12-31 06:35 加了新三列（真平、两家各自预计平）的核对。

怎么跑：先 `git show <数据提交>:acceptance/2026-12-06-t164-preliminary/predictions.jsonl.zst | python -I slim_replay.py replay/predictions.jsonl`，同一个文件夹里再放那次回放的 `goal_pricing_t164-pre.json`、`summary.json`；官方赛果页照数据分支的 `state/catalogue/` 原样放进 `archive/`；然后
`python -m zucai.predict.goal_pricing.exam_extras replay --archive archive --database <库> --out <没有过的新文件夹>`，再跑 `check274.py`。

用的数据：
- 回放：数据分支提交 `e20d300ffa95cf30873565f0f6d90b2ef0101fc4`。
- 库：数据分支提交 `0e54b370` 还原的，216,887,296 字节，SHA-256 `1960db8d071bebd7c9597da4087d28038645e4a68b71a4a2bceab4fc2d05a318`。**不能换成 12-10 那份整库**：收盘价不一样，数对不上。

量到的：单子里「验收标准」乙那几张表；`check274.py` 对出来不一样的格子 0 个。没试的：整套测试；新模型的回放（开考前不许看）。
