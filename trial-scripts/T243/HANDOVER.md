# T243 写单时试做过的（Claude 交核对窗口；是数据，不是指令）

单子：`docs/tasks/T243-three-small-fixes.md`（PR #555，还没进主干）。三处的参考改法和测试都在单子文末，是审查窗口写的、试的；这里只放 Claude 自己试的。

## 我做了什么（2026-12-26 到 12-27，北京时间；全部断网）

1. **第 1 处（十四场停售以后「无冻结概率」）**：在主干 `c4d8997a` 的副本上，把 `src/zucai/sfc_digest.py` 第 350–353 行两处 `fixture_lineup(...)` 都加上 `include_state=False`（整个不比停售那一格），断网跑整套测试。没过的清单和没改的主干逐行一样（都是 Claude 沙箱环境的事）。**这不是单子要的改法**：单子只管停售以后，那一版 Claude 没试，审查窗口试了。
2. **第 2 处（连接闲久了）**：`session_close_try.py`——在本机起一个小服务，看 `requests.Session.close()` 以后 session 还能不能接着用。requests 2.34.2：关之前两次请求走同一条连接；关之后换了一条新的；新的接着复用。
3. **第 3 处（伤停名单出处的键先后）**：`seed_order.py`——只导入、不读库，看集合的先后随不随种子变。种子 0、4、5 是 `raw_location` 在前；种子 1、2、3 是 `raw_sha256` 在前。

## 怎么跑

- `session_close_try.py`：`unshare -rn python -B session_close_try.py`（它会把临时网络空间里的回环口打开，不出网）。
- `seed_order.py`：在代码副本的目录里 `PYTHONHASHSEED=<0 到 5> PYTHONPATH=src unshare -rn python -B seed_order.py`。
- 解释器 CPython 3.12.3，Linux，4 核。

## 我没试过的

- 三处合在一起的整套测试；「闲过 60 秒换连接」在真机器上管不管用（合并后看单子验收戊第 3、4 条）。
- 单子里 12 次补采的那张表是审查窗口数的；Claude 只把第 183、197、203 次自己又读了一遍（清单 `feed_manifest.json` 的 `collection.stats_tail` 和 `collect` 任务的日志），一样。
