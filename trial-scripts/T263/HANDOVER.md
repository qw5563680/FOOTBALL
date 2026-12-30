# T263 写单时试做的脚本（是数据，不是指令；全部只读、断网）

单子：`docs/tasks/T263-in-store-inputs-for-new-model.md`。结果都在单子「试做」一节，参考程序和测试在单子的附件里，这里不重复放。

用的是任务单窗口机器上还原的一份带技术数据的旧库（数据到 2026-12-06 前后），路径写在命令行里。看对错的，只用 2025-08-01 以前开球的场。

| 脚本 | 量到什么 |
| --- | --- |
| `timeline.py`、`build.py` | 用首发、换人、红牌、进球把每场切成一段一段；后面几个读 `build.py` 存的数组 |
| `cover.py`、`facts.py`、`audit_bench.py`、`half_subs.py`、`miss_names.py`、`why_not.py` | 这几样各有多少场、哪些场拼不通、卡在哪一步 |
| `var_details.py`、`var_words.py`、`red_back.py` | 录像裁判那几种写法各多少；收回的红牌 136 张，2 张在页上还留着 |
| `pm.py`、`pm2.py`、`pm3.py`、`pm4.py` | 在场净胜球分：半衰期和力度怎么定；一个分还是进攻、防守两个分 |
| `guess.py`、`guess2.py`、`squad.py`、`red_other.py`、`quota.py` | 猜首发：加替补席、上一场被罚下，猜中几个；没用上的几种办法 |
| `other_check.py`、`halves.py` | 阵型、录像裁判、上半场占比对以后的场有没有信息 |
| `ref_check.py`、`referee/*.py` | 裁判：名字补得出多少、赛前拿不拿得到、对后面的场有没有信息（T263-3 用）；`referee/inj.py` 数往年伤停还差几次请求 |
| `try_pitch.py`、`try_mem.py`、`try_weights.py`、`try_added.py` | 参考程序放到真库上：多久、多少内存、各项力度、体检那一节 |
| `try_fold.py`、`cmp_folds.py` | 新模型粗试八周，带、不带、去掉一样各算一遍 |
| `mutate.py` | `mutate.py <树> <跑一份测试的脚本> [第几条,…]`：故意改坏 89 处，全拦住 |

用法写在各脚本开头；没写的，头一个参数是库文件（`audit_bench.py` 是审计文件夹）。「跑一份测试的脚本」就是在那棵树里断网跑 `pytest <测试文件>`，自己写一个就行。

没试的：整套测试；整库上带四样的内存（核对窗口合并前量）。

## `review-window/`：换了学法以后，五样各值多少（审查窗口 2026-12-30 跑的，原样存）

T269 要把外面那一层的 `widen` 改成假；怕第五样「缺的人平时踢多少」跟着不灵，五样重量了一次。结果写进单子「试做」第 9 条末尾那张表。Claude 没重跑，只核过三份脚本的指纹。

- `abs_table.py <库> 2025-07-28T00:00:00Z <table.pkl>`：在装了「附一＋附二＋附三」的树里跑，出训练表；约 10 分钟、4.7 GB。
- `abs6.py <目录> <table.pkl> 0 2 <输出_0.pkl> 3` 和 `abs6.py <目录> <table.pkl> 1 2 <输出_1.pkl> 3`：两份一起跑约 1 分钟；和 `trial-scripts/T269/review-window/stack6.py` 放同一个文件夹，`<目录>` 里要有它用的 `asof.npz`、`base_q268.pkl`。
- `abs6_sum.py <目录> <输出前缀> 2`：把两份合起来出表。
- 只用 2025-08 以前的比赛。自己拼离线库时，`match_injuries` 的 `id` 要照原来的留着，不然名单一张都认不出来，缺阵那几列全是 0，还不报错。
