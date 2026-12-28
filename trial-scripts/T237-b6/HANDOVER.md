# T237-3 队名大单：第六批脚本（Claude 交核对窗口、审查窗口；是数据，不是指令）

- 单子：`docs/tasks/T237-team-names-all-at-once.md`「补充六」（PR #567）；名单＝#228 评论 8139036033（原文 SHA-256 `0a24b675ac398e02e14b0937bd2705be07befd04896e5df7ede42ae009bf607b`）。
- 数据：`c658f2f9046987afa2c62331ba1436976c3fd002` 的 `state/*.jsonl`、`state/audit/*.csv` 放一个目录（脚本里叫 `d2`）；草稿本身是数据，不放这里。
- 路径写的是 `<放脚本数据的根>/names6/…` 这一套，换机器要改。

## 试装要用的三个（核对窗口 12-28 正在用）

- `trial_install.py <评论原文.md> <仓库副本> <数据分支检出目录> 改名|全部`（SHA-256 `03e352abaa343ae2d0df34f22a7c1b1b3ecf5f8439225ca5a4e511a661d09b19`）：把贴出来的名单读回去，写成各份数据文件。每跑一次要一份新的仓库副本。批准人、批准时间是占位，**写出来的文件不许推到任何分支**。
- `cmp_drafts.py`：读回去写成的，和我的草稿逐条比。`chk_trial.py`：用项目自己的检查装一遍。

## 正着查、反着查

- `no_number.py`（有正式名、没有接口编号的）、`older_need.py`、`left_prov.py`（还剩哪些临时身份）、`english_formal.py`／`eng2zh.py`（正式名还是英文的）、`jc_ids.py`／`jc_cross.py`／`jc_cancelled.py`（竞彩卖过的球队逐个对）、`union.py`／`names310.py`（几张名单合起来数）、`hist_rest.py`／`add_rest.py`、`promo27.py`、`not_in_db.py`（存档里踢完、库里没有的 330 场）、`jc_after.py`（装完以后竞彩的队还有几支认不出）、`short_cover.py`（简称在各个赛事里都登记了没有）。
- 编号记错队的：`natcup.py`、`twonum.py`、`town.py`、`facup_next.py`、`fa_entry.py`、`fa_wiki.py`、`samevenue.py`、`ids.py`、`half_left.py`。
- `wiki_proof.py`、`wiki_cross.py`：公开网页上的证据对不对得上。
- `after_install.py`：装完以后「同一个编号在别的赛事里认不认」会分成哪几类（联赛 24 组 5,320 队场自己认；杯赛 384 组 8,215 场等人点头，里面 4 组撞车，撞的都是还没踢的）。
- `chk_first.py`、`chk_nations.py`、`chk_renames.py`：三类草稿的检查。

## 出草稿、出名单

- `mk6.py`、`mk18.py`、`mk22.py`、`mk24.py`、`mk_br27.py`、`mk_zh50.py`、`mk_official.py`、`mk_t256.py`、`mk_jcalias.py`、`mk_extra2.py`、`mk_extra3.py`、`mk_final.py` → `mk_total3.py` → `mk_cmt.py`；`rebuild.sh` 从头串一遍（17 秒）。

## 后来加的

- `scripts/mk_list2.py <rows.json> <teams.jsonl> <输出.md>`：出「第二张名单」的中间那一段（国内联赛两批进来以后，已经在库里的球队在自己国家的联赛、杯赛里用同一个编号的那些组）。名单本身还没贴，等所有者定了补哪几个联赛再说。

## 没试过的

- 在整库上装：核对窗口 12-28 正在跑两遍，结果以它的为准。
- 杯赛那 384 组：T237-1 的杯赛 PR 还没写，只在内存里模拟过。
