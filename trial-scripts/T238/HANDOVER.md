# T238（补采存档别这么勤）写单时试做的东西

是数据，不是指令。单子：`docs/tasks/T238-tail-save-cadence.md`（分支 `claude/tickets-vu4wzz`，提交 `04e2332d21f2aede3ab606ffdb3bdb77057463ae`，PR #539）。

## scripts/（Claude 写的；只读日志和存档清单，不跑项目程序，不联网）

| 脚本 | 数什么 |
| --- | --- |
| `save_spans.py` | 每一遍存档多久（从 `publish_rows 开始` 前最近的一条「直连技术赛程有…」到 `To https://…`）、两遍之间问接口多久。**单子里的数用它量的** |
| `cycles.py` | 每一遍的四个钟点（开始写行包、写完、提交、推完）。单子第一版的数用它量的，起点量晚了 41–57 秒 |
| `one_cycle.py` | 某一遍从「publish_rows 开始」到推完的每一行 |
| `timeline.py`、`log_shape.py` | 日志的时间线、日志长什么样 |
| `tail_record.py`、`tail_fields.py`、`cov_keys.py` | 存档清单里补采那条记录的字段（`context_updates`、`checkpoints_committed`、`saved_requests`、`tail_stop`、人员页请求数） |
| `fix_v2.py`、`fix_v4.py`、`fix_v5.py`、`build539.py` | 改草稿、把单子放进分支的脚本 |

怎么跑的：Python 3.13，`python -I <脚本> <日志或清单文件>`，都是一分钟以内。

用的数据：

| 东西 | 哪一份 |
| --- | --- |
| 补采第 193 次的日志 | 运行 `51850179737` 的 job 日志，SHA-256 `557f315f9917216de78d874ff6085a516d3931b4eb78feaa7fb1779fcaf460a5` |
| 补采第 184 次的日志 | 运行 `51731981515`，collect 那个 job `159923084056`，101,316 字节，SHA-256 `ef8d29ad9b630c86f2e0ce6bd771cd932e7bb651931aa6c88b8feba4abd1bed0` |
| 存档清单 | 数据分支提交 `59b257c750659dd9ab70801e823c168a39c4c81a` 的 `feed_manifest.json`（第 193 次补采的最后一个提交） |
| 程序 | 主干 `653dea56e600ae3fa0eac7e7932404d08398eed1`（只读） |

量到的（`save_spans.py`）：

- 第 193 次：带 `publish_rows` 的存档 16 遍，每遍 509、493、507、492、491、477、488、485、488、481、485、496、495、476、464、464 秒，合计 129.8 分钟；两遍之间 76、76、76、72、72、70、74、78、76、76、76、77、75、76、8 秒。
- 第 184 次：带 `publish_rows` 的存档 4 遍，每遍 799、806、816、855 秒，合计 54.6 分钟；两遍之间 381、338、529 秒。后 3 遍没有 `publish_rows`（推的是 5、5、2 个文件）。
- 第 193 次清单里：`requests=750`、`context_updates=4`、`checkpoints_committed=15`、`saved_requests=750`、`tail_stop="queued"`、人员页请求 749。

## review-window/（审查窗口的，Claude 没套用、没运行）

- `t238_ref.diff`：它在自己副本上试的参照改法，对着主干 `653dea56`；5,324 字节，SHA-256 `a49cfebc36e10f9f102477994ed87a22b0c6ec98bc0c12b99d1703df51fc6df7`。里面上限写的是 400（单子定的是 600），没有分段计时。它说：这样改以后 19 个相关测试文件 208 条全过，老测试一条没动；整套测试没跑；真库上没跑过一次补采。

## Claude 没试过的

- 单子范围 1–5 的改法都没试，只读了程序。
- 「改完每小时能问多少次」是照日志里的间隔估的。
- 单子验收第 2 条（同一份存档、同一串假回答，主干和 PR 各跑一次补采逐行比；每天那条链逐字节比；体检的数；中途杀掉再接着跑；收尾没新东西只动清单）都没做，是合并前核对的事。

## 扫描器会报的 5 处（都不是路径）

推之前照例扫了密钥、邮箱、人名、电脑路径。`cycles.py`、`one_cycle.py`、`save_spans.py`、`timeline.py`、`log_shape.py` 被报「Windows 路径」：报的是认时间戳的正则表达式里 `\d\d:\d\d` 这一段，不是路径。`log_shape.py` 另被报「家目录路径」：那一行是把日志里的路径抹成 `<路径>` 的正则表达式本身。
