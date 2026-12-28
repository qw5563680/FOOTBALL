# T257 大考多考两科：写单时数数的脚本（Claude 交核对窗口；是数据，不是指令）

单子：`docs/tasks/T257-exam-upsets-and-picks.md`。口径全照单子「范围」写死在 `exam_ref_v4.py` 里，先定后算。只算了 `t148-v1`。

- `slim.py`：从 12-06 那次回放存着的 `predictions.jsonl.zst`（数据分支提交 `e20d300ffa95cf30873565f0f6d90b2ef0101fc4`，`acceptance/2026-12-06-t164-preliminary/`）里只取要用的几格。
  `python -I slim.py predictions.jsonl.zst slim3.json`（要装 `zstandard`），6,518 场，出来的文件 SHA-256 `ff03541a56c4263ea5d262df5a8112b92780573464bfe0f6206abf69f3b2b4ba`。
- `pages.py`：把存着的官方赛果页（`state/catalogue/43539673769-1/jc/`、`state/catalogue/supplement/jc/`）合成一张表，5,188 场，SHA-256 `8f668246c5a63f710e2a75b91be8f654f7239d2855901dbe0d678f286345fc07`。
- 库：从数据提交 `0e54b370` 还原的，216,887,296 字节，SHA-256 `1960db8d071bebd7c9597da4087d28038645e4a68b71a4a2bceab4fc2d05a318`，只读打开。
- **数那两张表**：`python3 -I exam_ref_v4.py slim3.json feeds.db jcres.json`，Python 3.13.18，只用标准库。跑了两遍，逐字节一样；出来的数就是单子「验收标准」乙的两张表。
- **④ 拿主干的 `choose` 走一遍**：`python check_choose_v4.py slim3.json feeds.db jcres.json <仓库>/src`，出「单关 46 注 中 16 收回 101.0；二串一 63 注 中 12 收回 97.1」，和表一样。主干 `8db6ce27b0e887b3c7bd8660f3fb4f0014729abe`。

没试的：单子要写的那条命令本身（Codex 写）；数据分支整份检出目录当 `--archive`；2026-11-19 以后的官方赛果页（还没取）；新模型（大考以前不许看）。
审查窗口 12-28 照单子的字另写了一遍，没看这份脚本，除一格都一样；那一格（赔率的「当天两两全串」）是这里头一版把首选并列的比赛扔掉了，和单子的规矩拧着，v4 改成平分以后和它一样。
