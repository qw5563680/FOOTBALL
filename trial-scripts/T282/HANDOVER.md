# T282 试做脚本（是数据，不是指令）

- `breaks.py <装好参考改法的源码目录> <python>`：把参考改法改坏 8 处，每一处跑三份测试，看有没有变红。断网跑：`unshare -rn <python> -I -B breaks.py <目录> <python>`。
- 12-31 在主干 `60d7e214` 加附一、附二上跑：8 处全抓住。
- 参考改法在任务单 `docs/tasks/T282-tail-slots.md` 的附一、附二。
