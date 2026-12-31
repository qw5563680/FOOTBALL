# T278（上下半场：对不上的只空那一项）写单时试做的脚本（是数据，不是指令）

单子：`docs/tasks/T278-half-time-blank-one-item.md`。只读、断网，Python 3.12 加项目依赖；`off.py` 什么都不用装。源码目录由 `PYTHONPATH` 给（主干加附一）。

1. 先备两个目录：`half/`＝数据分支上的 `state/half_statistics/`（月份文件和 `packages.json`）；`raw/`＝`packages.json` 里写的那几个 zip，从 Release 下载，文件名不改。
2. `off.py <half> <raw> <出口.json>`：直接从原件数哪一场哪一边哪一项对不上，不用程序里的任何函数。
3. `real.py <half> <raw> <上一步的出口.json>`：走一遍参考改法的重读，和上一步逐场比，再读一遍看是不是什么都不变。

头一趟那份数据（数据提交 `8789c9e2308cb8b604f0deebc6fc1abf31a3bca4`，3,594 行、300 行没收、7 个包）的结果：

```
重读 {'ok': 290, 'refused': 10} 取了几包 7；不对的 0；再读一遍 {}
```

`breaks.py <源码目录> <rt.sh> <临时日志>`：故意改坏 17 处，处处有测试抓到。`rt.sh` 是跑测试用的，先设 `PY`。

没试的：正式机器上走一趟补采。
