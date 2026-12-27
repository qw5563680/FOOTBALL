# T225 写单时试做过的（Claude 交核对窗口；是数据，不是指令）

单子：主干 `docs/tasks/T225-official-standings.md`「附」一节（用的哪份数据、怎么跑、量到什么、哪些没试过，都在那一节）。这两份脚本 2026-12-24 用消息原文交过核对窗口一次，现在补放到这里。

- `scan_status.py <数据分支目录> <输出 json>`：数存着的接口赛程原件里每场比赛的状态，把判的结果（AWD、WO）和中止（ABD）列出来。
- `league_ids.py <数据分支目录> <库> <league_zones.json> <输出 json>`：认配了积分表的 30 个联赛在接口那边是哪个赛事编号。

都是只读、断网跑的（`unshare -rn python -I …`）。
