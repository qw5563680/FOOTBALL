"""在 patch214.py 改过的工作区上再改一遍：审查窗口 12-26 21:39 对事实后要补的（都对着主干 4e88bcda 自己核过，标了「它的数」的除外）。
用法 patch214b.py <仓库目录>"""
import sys, pathlib
root = pathlib.Path(sys.argv[1])
out = {}

def rep(s, old, new, n=1):
    assert s.count(old) == n, (s.count(old), old[:60])
    return s.replace(old, new)

p = root / 'docs/tasks/T214-daily-name-lists-report.md'
s = p.read_text(encoding='utf-8')
s = rep(s, '第 1049–1093 行', '第 1049–1092 行', 2)
s = rep(s, '1035–1072 → 1049–1093', '1035–1072 → 1049–1092')
# 现状：补三条
s = rep(s, '- 用时：这一节在体检里 17.381 秒（#508 的说明里实现者交审时量的，含建 `TableCensus`；Claude 没量）。\n',
'''- 用时：这一节在体检里 17.381 秒（#508 的说明里实现者交审时量的，含建 `TableCensus`）；审查窗口 12-26 在它的机器上建一次表 33 秒。两个数都不是 Claude 量的。
- 试算那一版走的是老口径：`data/model/goal_pricing_t164-pre.json` 没写 `metric_profile`，默认 `LEGACY_METRIC_PROFILE`（`version_parameters.py` 第 150–151 行）。
  老口径下 `prepare_fold` 不读中立场规则（`t164_context.py` 第 431–433 行，`venues = None`），历史行是 `corpus.view(...)`；新口径才读 `NeutralVenues.read()`、历史行走 `full_history`（第 426–430 行）。
  体检永远走新口径（`health_check.py` 第 332、341 行）。所以现在试算和体检用的历史行不是同一份：审查窗口 12-26 在 12-25 的库上两种都算过，
  144,131 行对 144,112 行，差的 19 行全是国家队比赛、不进积分表；轮次一样；T213 那一节逐条相同（178 季，停表 2 处：日乙 26/27、韩职 2026）。这是它的数，Claude 没跑。
- `_rows` 现在返回两样（第 103 行）。按两样拆的有：`build_attachments` 第 185 行、体检 `health_check.py` 第 212 行、`tests/test_t185_health_check.py` 第 407–418 行。
- 「上一任」那条路也走这里：`previous_goal_pricing.py` 第 49–53 行，上一任是新模型的版本时用 `t164_daily.build_attachments`。
''')
# 范围第 1 条
s = rep(s, '''   `targets` 用这一批算预测时的那批目标行（`_rows` 第 72 行）。
''', '''   `targets` 用这一批算预测时的那批目标行（`_rows` 第 72 行）。`_rows` 的返回个数不许变（体检和它的测试都按两样拆，本单不改体检），目标行另想办法带出来，PR 里写明用的哪一种。
   中立场规则：这一折有（新口径）就用它的；没有（老口径，现在的 `t164-pre` 就是）就照体检那样读 `NeutralVenues.read()`。
''')
# 范围第 2 条
s = rep(s, '   结构对、各项条数加起来等于 `problems`、截点和附件一致。未生成的附件（`unavailable`）不带。',
           '   结构对、`problem_counts` 四项加起来等于 `problems`。未生成的附件（`unavailable`）不带。\n'
           '   （补正一去掉了原来的「截点和附件一致」：这一节只有 `problems`、`problem_counts`、`adjustments`、`conferences`、`venues`、`league_tables` 六个键，没有截点，没东西可核；附件自己的 `as_of_utc` 照旧核。）\n'
           '   「上一任」那条路的附件也会带上这一节（它走同一个函数），照带，不另做开关。')
# 验收第 2 条
s = rep(s, '   - 每一批的 `hand_lists` 和同库、同一批（体检 `--batch` 指这一批的目录）跑 T213 体检第 9 项逐条相同；',
           '   - 每一批的 `hand_lists` 和同库、同一批（体检 `--batch` 指这一批的目录）跑 T213 体检第 9 项逐条相同；\n'
           '     两边历史行不是同一份时（老口径的版本，见现状），把两份历史行差的那些列出来（几行、是哪一类比赛）；因为它差出来的条目，逐条写明原因；')
# 补正一：第 2、3 条后面加
s = rep(s, '   多花的时间：每个截点多建一次表，照 #508 量的大约 17 秒，在验收第 2 条「合计超过 60 秒要写明」那条线以内（估的，交审时照实量）。',
           '   多花的时间：每个截点多建一次表，#508 量的是 17 秒、审查窗口量的是 33 秒，都在验收第 2 条「合计超过 60 秒要写明」那条线以内（别人量的，交审时照实量）。')
s = rep(s, '写单时该查的三样（`AGENTS.md`），这次补查：',
'''4. **审查窗口 12-26 对草稿时指出、Claude 对着主干核过的四处**（现状、范围、验收里已经写进去）：
   - 目标行是 `_rows` 里面的局部变量；`_rows` 的返回个数不许变（体检第 212 行和它的测试都按两样拆）。
   - 试算那一版（老口径）这一折没有中立场规则，照体检读 `NeutralVenues.read()`。
   - 老口径的历史行和体检的不是同一份（现在差 19 行国家队比赛，这一节逐条相同——审查窗口的数）；验收第 2 条加了「差的列出来、差出来的写明原因」。
   - 范围第 2 条原来的「截点和附件一致」没东西可核，去掉了。
   另外两样只是提醒：「上一任」那条路的附件也会带上这一节；在 `t164_daily.py` 里引入 `manual_lists` 不多带第三方包（审查窗口看的，Claude 只看了它开头的引入：标准库和 `zucai` 自己的模块）。

写单时该查的三样（`AGENTS.md`），这次补查：''')
s = rep(s, 'T213（#508）和 T212（#498）都合并了。重查出三样和写单时不一样，单子里对应的句子已经直接改掉，这里写明改了什么、为什么：',
           'T213（#508）和 T212（#498）都合并了。重查出几样和写单时不一样，单子里对应的句子已经直接改掉，这里写明改了什么、为什么：')
assert '\t' not in s
out[p] = s

p = root / 'docs/tasks/T164-full-model-and-base-data.md'
s = p.read_text(encoding='utf-8')
s = rep(s, '（核对窗口量的：整库两个进程同开要 14.7 GB 以上，它 16 GB 的机器被系统杀了两次）。',
           '（核对窗口在 #498 的评论 8084824389 里写的：整库真开 2 个进程跑了两次，都被系统停掉，整机 14.5 GB 以上，那台机器一共 16 GB）。')
assert '\t' not in s
out[p] = s
for p, s in out.items():
    p.write_text(s, encoding='utf-8'); print('写了', p.relative_to(root), len(s))
