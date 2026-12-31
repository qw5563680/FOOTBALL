# T285 每月复盘那一页：程序自己更新

第三版（2027-01-01）。第一版写的是「最近一个月放最上面，早的折起来」；所有者 02:29 看过实物，定成现在这样，第一版作废。第三版照审查窗口的评论 8263790237（#632）改了三处小的：月初场次少的时候头一句不写百分比，别处提到记号的评论不算那个月，太长的那条线多留些余地。

## 来源

- 所有者 2027-01-01 凌晨在「足球项目」频道说的（服务器抄来的，前几句是语音，识别可能有错字；只摘和这一页有关的）：
  - 01:32「我要的是呃每个月的数据复盘跟统计，比如说命中率是多少，然后爆冷率上用了多少，你要自己发挥一下，对吧？上半场就办全场的命中率是多少，比分的命中率是多少，啊，哪个联赛的命中率是多少，都得给我列出来放在这里面」「你还要自我发挥一下，给我进行补充。」
  - 01:33「那你就得把它标明白了是给谁看的，然后再做一份给我看的。」
  - 01:47「你放这里，我还要找，我在 GitHub 上面看多方便啊！」
  - 01:48「你这个每月复盘应该要做一个跳转窗口啊！二零二六年十一月的，对吧？我一点就可以跳；二零二六年十二月的，我一点也可以跳。你到后面数据多了，我怎么看啊？」
  - 01:50「你也得写清楚啊！多少场的命中率是多少多少，多少场的命中率是多少多少，对吧？」
  - 02:29（打字）「好像第一个这样有个目录就可以了，不用每一个月都单独开一页，你到后面不越积越多吗？」「把那两个去掉。」
- 照这几句，11 月、12 月两个月 Claude 当晚用脚本算好，放在 [#631](https://github.com/qw5563680/FOOTBALL/issues/631) ：正文是目录，每个月是它下面的一条评论，点月份就跳过去。本单让程序每一班自己算、自己更新，以后不用手工。
- 「命中率、爆冷、上半场、半全场、比分、每个联赛」是所有者点名的；和赔率比、平局、总进球、越有把握是不是越准、和上个月比、每一周、纸上记账是补充的。

**它帮我们比赔率多知道什么**：模型不会因为它变准。它让人一眼看见哪里不准：两个月冷了 132 场只猜中 4 场，就是这样数出来的。

## 大白话

1. **永远就一页，网址不变。** 最上面是目录，一年一行；点月份，就在这一页里往下跳到那个月，每个月都能回目录、去上一个月和下一个月。以后再多几个月也不另开一页。
2. 每一班的日报发完，程序自己更新这一页：这个月的数跟着变，过完的月不变就不动；新的一个月头一场比完，自己多出那个月。
3. 「打算怎么改」那一段由 Claude 每月手写，程序更新的时候原样留着，不许盖掉。
4. 每天的预测不动，不多问体育接口，不花钱，能整张退。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**：旧文件只改 `scoreboard/command.py`、`digest_notify.py`、`docs/ARCHITECTURE.md` 三个，另加三个程序文件、一份测试。拿参考改法和在审的 #629、#636、#637、#638，和已经写好参考的 T279、T280、T283 各并了一遍，都不撞，**谁先谁后都行**。
2. **数法**：挑哪些场次、按什么分月，用的就是[每月战绩表](T273-monthly-record.md) `monthly.build` 交回来的那一份，不另挑。爆冷和大考「抓冷门」（[T257](T257-exam-upsets-and-picks.md)）一个算法，赔率那几列和每周成绩单一个算法（`weekly_metrics.read_odds`）。审查窗口拿自己另写的程序把三页的 39 张表、5,341 格重算过一遍，一个不差（#632 的评论 8262069468）。
3. **实现者拿不拿得到数据**：全在公开的数据分支上，提交 `ee6b8b4937552182c235c93c6b889a97b5462499`：`scoreboard/{scored,markets}.jsonl`、`scoreboard/monthly.json`、`forecasts/`、`state/odds/2026-11.jsonl`、`2026-12.jsonl`。

## 怎么交

- 做的人看任务表。分支 `codex/T285-monthly-review`，一个 PR，标题 `【AI交接】T285: 每月复盘那一页，程序自己更新`。
- 附一是程序和文档的参考改法，附二是测试，可以直接用：在主干 `536666b13eacea60a81c15ae4787cf0b3c17d21b` 上两份一起贴，树是 `7bd18e9ab2b8e72680e07859252a6ce5bb0c5a30`。发现哪里不对就照「范围」改，在 PR 里写明。
- 审查：DeepSeek；合并前核对：核对窗口。不动 `data/`，不动工作流文件，**能整张退**：退了以后数据分支上多出来的那个文件夹没人读，#631 停在最后一版。
- 合并后不单派确认运行，看下一班定时的。

## 范围

### 一、数从哪来

| 那一页写的 | 从哪来 |
|---|---|
| 场次、主客队、比分、首选、把握、赔率看好谁 | `monthly.build` 交回来的 `matches` |
| 比分、前五比分、总进球、半全场中没中 | `markets.jsonl` 里存好的 `model_hit`、`top_five_hit`，不重算；没存的不进那一样的场数 |
| 我们报的是哪个比分、几个球 | 冻结预测里的比分表，照竞彩的分法合成 31 种比分、8 种进球数，取最大的 |
| 上半场胜平负 | 记分行 `half_full_time` 里的九个把握，按上半场那个字母加起来取最大的，一样大按主胜、平、客胜的先后；对着真实的半场结果 |
| 赔率在比分、总进球、半全场上看好哪个 | `weekly_metrics.read_odds`：报出来那一刻以前最后一份完整的价，取最看好的；上半场那一列用半全场九个价照上一行的办法加 |
| 爆冷 | 赔率最看好的那一边把握大于五成，结果不是它；正好五成不算 |
| 单关、二串一、十四场、任九 | `monthly.json` 里现成的，只写次数和中几次，不写钱 |

### 二、写成什么样

照附一的 `monthly_review_render.py`，一个字不差。要守住的几条：

1. 一份目录（`index.md`）：一年一行的月份链接、每个月一行的合计、所有月份合起来的命中率、每个联赛合起来。每个月一份（`<年-月>.md`）：头一行是藏着的记号 `<!-- zucai-monthly-review:<年-月> -->`，第二行是回目录、上一个、下一个；下面十节：每种玩法、每个联赛、爆冷、比分、我们都报了什么、越有把握是不是越准、和赔率看法不一样的时候、每一周、纸上记账、每一场。
2. **每个命中率都带着场数和猜中几场。** 不到十场的只写猜中几场，不写百分比，**最上面那句「一句话」和爆冷那一句也一样**（新的一个月头一两天，开头看见的就是这两句）；不到十场的联赛折起来。一边倒五场以上的联赛一个都没有，就不放那张空表。
3. **「数到北京时间几点」只写在目录和还没过完的那个月上**，过完的月不写。这样过完的月份，数字不变，文件就一个字节不变，下面「一样就不写」才管用。
4. **太长**：一个月的整页超过 60,000 个字（GitHub 一条评论最多 65,536，剩下的留给换成网址的链接和手写的那一段），先不放第十节「每一场」那张大表，换成一句话加链接，指到数据分支上那个月的每月战绩明细 `scoreboard/monthly/<年-月>.md`；别的节照放。12 月 278 场是 31,873 个字，光那张表占 20,557 个；照这样要六百场上下才碰得到。
5. 目录和每个月都有一对记号（`<!-- zucai-review-note:start -->`、`<!-- zucai-review-note:end -->`），程序写的时候中间空着，留给手写。

### 三、什么时候写，放到哪

1. **记分板那一步**：`monthly.update` 后面接着写 `scoreboard/monthly_review/` 里的几份。赔率要趁还原的库还在的时候读。带 `--as-of`、`--replay-days` 回看时不读也不写。读不到赔率或者哪一步出错，只记日志，留着上一次的，记分板照常。
2. **日报那一步**：`digest_notify.publish` 里，日报的评论、目录、置顶、关上个月都做完，最后才更新这一页。
   - 认哪一页：标题一字不差是「每月复盘（给所有者看）：点月份，看那个月」的 Issue。没有，或者有两个同名的，一处都不写，记一行日志；**不自己新开。**
   - **每个月是它下面的一条评论，靠头一行的记号认。先找，找到就改那一条；找不到才贴一条新的。** 重跑多少遍，一个月也只有一条。只认程序自己（`github-actions[bot]`）和仓库所有者的号写的，**而且一开头就是这个记号的**；别人照抄记号的、话里提到记号的，都不算。同一个月找到两条，一处都不写，记日志。
   - 多了一个月：目录多一格，上一个月那条多一个「下一个」。这不用另写，每一班都把所有月份照存档重出一遍，**和现在的一样就不写，不一样才写**。过完的月也这样：晚到的赛果会让它变，变了就跟着改。
   - 相对链接换成网址：月份指到那一条评论，「回到目录」指到正文，明细指到数据分支。
   - 手写的那一段原样搬过来。动笔以前把那一块再取一遍，刚写进去的字也留得住。记号不是正好一对、先后反了，那一块不改，记日志，别的照改。
   - 先写各个月，再写目录，最后把这一页和「足球项目：给所有者看的一页」置顶（连同当月的日报正好三个，GitHub 最多给三个）。
   - 出什么错都只记日志，日报、回执、退出码不受影响；GitHub 说次数不够也不等。补发旧日报（带 `--date`）不做这一步。
3. **新的一个月开日报那一页的时候**，开头那句话后面加两行链接：「项目进度」和「命中率、爆冷、每个联赛」。哪一页没有就不写哪一行。
4. `docs/ARCHITECTURE.md` 写上这几个文件和这一步。

## 不做

- 不给每个月单独开一页，不自己新开 Issue。
- 不改模型、预测、记分；每月战绩表、每周成绩单那几个文件一个字节不变，日报正文一个字不变。
- 不自动写「为什么错」「怎么改」；不写回了多少钱，不写推荐，不写该买什么。**这一页的数不许拿去调任何参数。**
- 不改工作流文件，不发新的体育接口请求。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 拿数据提交 `ee6b8b49…`，截点取那份 `scoreboard/monthly.json` 的 `as_of_utc`，写出来的三份一个字节不差（两个记号中间空着）：
   - `index.md`：`269abd125477c722b1e51120a675b8b15487529c18d26d37ce4578b6318e0233`
   - `2026-11.md`：`710bd06c52bd0ff1e6b819be2d49c753ee7cdafd2039e9275365f10c33a1d850`
   - `2026-12.md`：`f03f3a49424e56fd29a40b1c0c341c9ecd18de3b5e23a607db359b3481eb877d`

   脚本 `real.py` 和怎么跑，在试做脚本分支 `claude/trial-scripts-vu4wzz` 的 `trial-scripts/T285/`。
2. `tests/test_t285_monthly_review.py`（附二）全过，Claude 跑是 32 条。旧测试一条不改、全过；整套看自动检查。`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、合并前（核对窗口，断网）

1. 同一份存档、同一个库，装前装后各跑一遍记分板和日报：预测、日报正文、记分板别的文件逐字节一样，只多 `scoreboard/monthly_review/` 那几份。记分板那一步多用几秒，照实写（Claude 拿两个月的存档试，读赔率 0.3 秒、写页 0.6 秒；整库没量过）。
2. 逐处改坏，每一种都有测试抓住。第二版的程序 Claude 改坏 51 种，全抓住了，脚本 `trial-scripts/T285/breaks.py`；第三版改的四处，审查窗口各退回去一次，都有测试变红。
3. 对得上就写「可以合并、每天的预测没变」。

### 丙、合并以后（Claude）

1. 头一班定时的链跑完：#631 的正文和下面两条评论是机器人更新的，手写的话还在，数和当天的 `monthly.json` 对得上，没有多开 Issue，没有多出来的评论。发回执。
2. 一月头一场比完以后的那一班：自己多出一月那一条，目录多一格，12 月那条多一个「下一个」。
3. 02-01 看换月：一月那条不再写「还没过完」。

## 没试过的

- 真由机器人去改。#631 和下面两条评论是用所有者的号贴的，机器人改不改得动，要等头一班才知道。改不动只会记一行日志，不碍着日报；那时候 Claude 把那两条旧评论的记号去掉，下一班程序会自己贴新的，再把旧的删掉。
- 页面和点月份、回目录的跳转真试过：现在 #631 上的就是附一这份程序写的，用浏览器点过。

## 以后要补

- 每个联赛连着几个月的走势，攒够三个月再加。
- 每周一给 ChatGPT、Gemini 查的那一份，直接指到这一页，不再另列一遍数。

## 附一：程序和文档的参考改法（围栏里的内容连同末尾那个换行，SHA-256 `3cb7f64bddeb3e508398cb75cd2893545064cc78d3b4b2736e3b9242a80e61c6`）

存成文件，用 `git apply` 贴。

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index c205323..7826396 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -2606,6 +2606,14 @@ T265 起，够格的每一场另记一行 `kind=every`，编号 `every:<比赛
 十四场和任九按北京时间停售月计。先从各期清单选停售前有发布证据且生成时间最晚的一份，
 只开这一份报告核对哈希，再对照官方开奖，按已公布的单注奖金记税前回款。原记分板的结算口径不变。
 
+T285 起，每月战绩写完再写给所有者看的每月复盘：`scoreboard/monthly_review/index.md` 是目录和各月合计，
+`scoreboard/monthly_review/YYYY-MM.md` 是那个月的命中率、每个联赛、爆冷、比分、把握和逐场明细。取数和每月战绩同一批场次，
+另按比赛编号和预测时间读库里那一刻的五种赔率，只用来对照。过完的月份不带时间，数字没变文件就一个字节不变；
+没读到赔率或哪一步出错都保留上一版。日报发出、置顶、关旧页以后，`monthly_review_notify` 把这几份放上标题固定的那个 Issue：
+正文是目录，每个月一条评论，靠开头的 `<!-- zucai-monthly-review:YYYY-MM -->` 认，新的月份只多一条评论，不开新 Issue。
+两个 `zucai-review-note` 记号中间是手写的，程序原样留着；记号不成对就不改那一块，同名或同月找到两份就一处都不写。
+这一步不等接口额度，失败只记日志，日报和回执照常。补发旧日报时不跑。
+
 ## T55 预测发布时间与读取时重新选版
 
 `forecast_publication.py` 维护发布证据，不改变数据库或冻结 `forecast.json` / 实验 / 复式文件。
diff --git a/src/zucai/digest_notify.py b/src/zucai/digest_notify.py
index 8d1d1a6..b425ae0 100644
--- a/src/zucai/digest_notify.py
+++ b/src/zucai/digest_notify.py
@@ -15,6 +15,7 @@ from uuid import uuid4
 
 import requests
 
+from zucai import monthly_review_notify
 from zucai.daily_digest import DISCLAIMER, _day
 from zucai.digest_history import notification_path, read_notification, rendered_versions
 from zucai.forecast_archive import _path
@@ -516,7 +517,8 @@ def publish(body, repository, *, now=None, history_root=None, report_day=None, v
                     json={
                         "title": title,
                         "body": DISCLAIMER
-                        + "\n\n本月每日摘要；同日第二班更新原评论。请订阅此 Issue 查看通知。",
+                        + "\n\n本月每日摘要；同日第二班更新原评论。请订阅此 Issue 查看通知。"
+                        + monthly_review_notify.links(issues, repository),
                     },
                 )
             elif manage_month and issue["state"] == "closed":
@@ -577,6 +579,9 @@ def publish(body, repository, *, now=None, history_root=None, report_day=None, v
                 api.request(
                     "PATCH", f"{api.root}/issues/{previous['number']}", json={"state": "closed"}
                 )
+        if history_root and report_day is None:
+            api.github = GitHubApi(wait_for_quota=False)  # Extra pages never wait for quota.
+            monthly_review_notify.update(api, issues, Path(history_root).parent, repository)
     return issue["number"], comment_id
 
 
diff --git a/src/zucai/monthly_review_notify.py b/src/zucai/monthly_review_notify.py
new file mode 100644
index 0000000..de70a5c
--- /dev/null
+++ b/src/zucai/monthly_review_notify.py
@@ -0,0 +1,104 @@
+"""Keep the owner's monthly review Issue equal to the archived pages.
+
+One Issue holds everything: its body is the directory and every month is one comment below it.
+This runs after the daily report is delivered and is never part of that delivery: every
+failure is only logged.
+"""
+
+import logging
+import re
+
+from zucai.forecast_archive import _path
+from zucai.scoreboard.monthly_review_render import TITLE, github_text, marker
+
+LOG = logging.getLogger(__name__)
+OWNER_TITLE = "足球项目：给所有者看的一页"
+PAGE = re.compile(r"index|\d{4}-\d{2}")
+
+
+def _only(found, name):
+    if len(found) > 1:
+        raise ValueError(f"有 {len(found)} 个都是「{name}」，分不清改哪一个")
+    return found[0] if found else None
+
+
+def _find(issues, wanted):
+    return _only([i for i in issues if i["title"] == wanted and "pull_request" not in i], wanted)
+
+
+def links(issues, repository):
+    """Two lines for a new month's daily report Issue; empty when a page is missing."""
+    try:
+        pages = (
+            ("项目进度", "给所有者看的一页", _find(issues, OWNER_TITLE)),
+            ("命中率、爆冷、每个联赛", "每月复盘", _find(issues, TITLE)),
+        )
+    except ValueError:
+        return ""
+    lines = [
+        f"- {what}：[{name}](https://github.com/{repository}/issues/{page['number']})"
+        for what, name, page in pages
+        if page
+    ]
+    return "\n\n" + "\n".join(lines) if lines else ""
+
+
+def _text(item):
+    return (item.get("body") or "").replace("\r\n", "\n")
+
+
+def _comments(api, path, months):
+    """That month's comment, written by the program or by the repository owner."""
+    ours = [c for c in api.pages(path) if c["user"]["login"] in {"github-actions[bot]", api.owner}]
+    return {
+        month: _only([c for c in ours if _text(c).startswith(marker(month))], month)
+        for month in months
+    }
+
+
+def _publish(api, issues, archive, repository):
+    folder = _path(archive, "scoreboard/monthly_review")
+    pages = {
+        path.stem: path.read_text(encoding="utf-8")
+        for path in sorted(folder.glob("*.md"))
+        if PAGE.fullmatch(path.stem)
+    }
+    if "index" not in pages:
+        return
+    issue = _find(issues, TITLE)
+    if issue is None:
+        LOG.warning("没有「%s」那一页，每月复盘没放上去", TITLE)
+        return
+    here, path = f"issues/{issue['number']}", f"{api.root}/issues/{issue['number']}/comments"
+    targets = _comments(api, path, [name for name in pages if name != "index"])
+    for month, comment in targets.items():
+        if comment is None:
+            # The markers are in the archived text, so a run that stops here is repaired later.
+            targets[month] = api.request("POST", path, json={"body": pages[month]})
+    site = f"https://github.com/{repository}"
+    urls = {m: f"{site}/{here}#issuecomment-{c['id']}" for m, c in targets.items()}
+    urls["index"] = f"{site}/{here}#issue-{issue['id']}"
+    paths = {m: f"{api.root}/issues/comments/{c['id']}" for m, c in targets.items()}
+    targets["index"], paths["index"] = issue, f"{api.root}/{here}"
+    files = f"{site}/blob/data/football-feeds/scoreboard"
+    for name, item in targets.items():
+        wanted = github_text(pages[name], _text(item), urls, files)
+        if wanted is not None and wanted.rstrip() == _text(item).rstrip():
+            continue
+        # Read again right before writing: a note typed since the listing must survive.
+        wanted = github_text(pages[name], _text(api.request("GET", paths[name])), urls, files)
+        if wanted is None:
+            LOG.warning("每月复盘 %s 里手写那一段的记号不对，这一块不改", name)
+            continue
+        api.request("PATCH", paths[name], json={"body": wanted})
+        LOG.info("每月复盘 %s 更新了", name)
+    for page in (issue, _find(issues, OWNER_TITLE)):
+        if page:
+            api.pin_current(page, None)
+
+
+def update(api, issues, archive, repository):
+    try:
+        _publish(api, issues, archive, repository)
+    except Exception:
+        LOG.exception("每月复盘没放上去，日报不受影响")
diff --git a/src/zucai/scoreboard/command.py b/src/zucai/scoreboard/command.py
index 6722d32..efc029e 100644
--- a/src/zucai/scoreboard/command.py
+++ b/src/zucai/scoreboard/command.py
@@ -20,7 +20,7 @@ from zucai.parlay import paper as parlay_paper
 from zucai.parlay.archive import load_documents
 from zucai.predict.experiments.global_rating_contract import RATING_RUN_KEY, RATING_VERSION
 from zucai.publication_history import publication_updates
-from zucai.scoreboard import baselines, monthly, team_market_blend
+from zucai.scoreboard import baselines, monthly, monthly_review, team_market_blend
 from zucai.scoreboard import paper as paper_accounts
 from zucai.scoreboard.experimental import (
     load_experiments,
@@ -302,6 +302,11 @@ def run(archive: Path, *, as_of=None, replay_days=None):
                 LOG.exception("独立融合计分失败，保留已归档评分证据")
                 blend_raw = None
                 blend_summary = dict(previous_blend or {}, status="unavailable")
+        review_quotes = (
+            monthly_review.quotes(database, scored)
+            if as_of is None and replay_days is None
+            else None
+        )
         try:
             from zucai import sfc_draws_half
 
@@ -464,6 +469,7 @@ def run(archive: Path, *, as_of=None, replay_days=None):
     )
     if as_of is None and replay_days is None:
         monthly.update(archive, forecasts, at)
+        monthly_review.update(archive, forecasts, at, review_quotes)
     try:
         from zucai.web_research_score import update as update_web_research
 
diff --git a/src/zucai/scoreboard/monthly_review.py b/src/zucai/scoreboard/monthly_review.py
new file mode 100644
index 0000000..278250f
--- /dev/null
+++ b/src/zucai/scoreboard/monthly_review.py
@@ -0,0 +1,132 @@
+"""Archive the owner's monthly review pages from frozen forecasts and finished ledgers.
+
+The matches are exactly those of the monthly record (``monthly.build``). Odds are only a
+comparison and nothing written here is read by a model.
+"""
+
+import logging
+
+from zucai import daily_picks
+from zucai.forecast_archive import _path
+from zucai.predict.derive import crs, ttg
+from zucai.predict.goal_pricing.evaluation import BUCKETS
+from zucai.predict.hafu_share import HAFU_SELECTIONS
+from zucai.scoreboard import monthly, monthly_review_render
+from zucai.scoreboard.markets import (
+    SCORE_BUCKETS,
+    TOTAL_GOALS_BUCKETS,
+    score_bucket,
+    total_goals_bucket,
+)
+from zucai.scoreboard.score import OUTCOMES, instant
+from zucai.scoreboard.weekly_metrics import read_odds
+from zucai.sources.sporttery import BEIJING
+
+LOG = logging.getLogger(__name__)
+
+
+def quotes(database, scored):
+    """Read the quotes while the restored database still exists. ``None`` skips this update."""
+    try:
+        # read_odds keeps one clock per match, so the last forecast before kickoff goes last.
+        return read_odds(database, sorted(scored, key=lambda row: instant(row["generated_utc"])))
+    except Exception:
+        LOG.exception("每月复盘没读到赔率，这一班不更新，保留上一次的文件")
+        return None
+
+
+def _first_half(probabilities):
+    halves = {side: sum(p for key, p in probabilities.items() if key[0] == side) for side in "hda"}
+    return max(OUTCOMES, key=halves.__getitem__)
+
+
+def _row(row, market, forecast, prices):
+    odds = (row.get("market") or {}).get("probabilities")
+    favourite, choice = row["favourite"], row["choice"]
+    home_goals, away_goals = row["home_goals"], row["away_goals"]
+    result = dict(
+        kick=f"{row['kickoff']:%m-%d %H:%M}",
+        league=row["league"],
+        home=row["home"] or "主队",
+        away=row["away"] or "客队",
+        hg=home_goals,
+        ag=away_goals,
+        actual=row["actual"],
+        pick=choice,
+        p=row["confidence"],
+        P=row["model_probabilities"],
+        hit=row["hit"],
+        fav=favourite,
+        fp=odds[favourite] if odds else None,
+        qp=odds[choice] if odds else None,
+        fhit=row["market_hit"] if odds else None,
+    )
+    best = {pool: max(BUCKETS[pool], key=p.__getitem__) for pool, (_, p) in prices.items()}
+    grid = forecast.get("score_matrix")
+    for key, block, pool, classes, spread, actual in (
+        ("score", "score", "crs", SCORE_BUCKETS, crs, score_bucket),
+        ("goals", "total_goals", "ttg", TOTAL_GOALS_BUCKETS, ttg, total_goals_bucket),
+    ):
+        if stored := market.get(block):
+            real = actual(home_goals, away_goals)
+            result[key], result[f"{key}_actual"] = stored["model_hit"], real
+            if grid is not None:
+                result[f"{key}_pick"] = max(classes, key=spread(grid).__getitem__)
+            if pool in best:
+                result[f"o_{key}"] = best[pool] == real
+    if stored := market.get("score"):
+        result["five"] = stored.get("top_five_hit")
+    half = row.get("half_full_time") or {}
+    if (stored := market.get("half_full_time")) and half.get("probabilities"):
+        real, said = half["actual"], half["probabilities"]
+        first = _first_half(said)
+        result.update(
+            hf=stored["model_hit"],
+            hf_pick=max(HAFU_SELECTIONS, key=said.__getitem__),
+            hf_actual=real,
+            half=first == real[0],
+            half_pick=first,
+        )
+        if "hafu" in best:
+            result["o_hf"] = best["hafu"] == real
+            result["o_half"] = _first_half(prices["hafu"][1]) == real[0]
+    return result
+
+
+def rows(matches, markets, forecasts, prices):
+    """One flat record per match and month, in the names the page uses."""
+    frozen = {(r["match_id"], r["batch_id"]): r for r in forecasts}
+    return {
+        month: [
+            _row(
+                row,
+                markets.get(row["record_id"], {}),
+                frozen.get((row["match_id"], row["batch_id"]), {}),
+                prices.get(row["match_id"], {}),
+            )
+            for row in group
+        ]
+        for month, group in matches.items()
+    }
+
+
+def update(archive, forecasts, at, prices):
+    """Never stop the scoreboard; any failure keeps the pages of the last good run."""
+    if prices is None:
+        return
+    try:
+        doc, matches = monthly.build(archive, forecasts, at)
+        markets = {r["record_id"]: r for r in monthly._read(archive, "markets", {})}
+        pages = monthly_review_render.build(
+            rows(matches, markets, forecasts, prices),
+            doc["months"],
+            instant(at).astimezone(BEIJING),
+        )
+        _path(archive, "scoreboard/monthly_review").mkdir(exist_ok=True)
+        files = {
+            _path(archive, f"scoreboard/monthly_review/{name}.md"): text.encode()
+            for name, text in pages.items()
+        }
+        daily_picks._write(archive, files)
+    except Exception:
+        LOG.exception("每月复盘没写成，保留上一次的文件")
diff --git a/src/zucai/scoreboard/monthly_review_render.py b/src/zucai/scoreboard/monthly_review_render.py
new file mode 100644
index 0000000..d969982
--- /dev/null
+++ b/src/zucai/scoreboard/monthly_review_render.py
@@ -0,0 +1,518 @@
+"""Render the owner's monthly review: one directory and one block per Beijing month.
+
+On GitHub the directory is an Issue and every block is a comment below it, so a new month
+never opens another Issue. The owner reads these on a phone, so a table cell holds one or
+two numbers. Rows come from ``monthly_review.rows``; a missing value is ``None`` and never
+counts as a miss.
+"""
+
+from collections import Counter, defaultdict
+from datetime import date, timedelta
+
+SIDES = dict(h="主胜", d="平", a="客胜")
+HALVES = dict(h="胜", d="平", a="负")
+KINDS = (
+    ("胜平负", "hit", "fhit"),
+    ("上半场胜平负", "half", "o_half"),
+    ("半全场", "hf", "o_hf"),
+    ("比分", "score", "o_score"),
+    ("总进球", "goals", "o_goals"),
+)
+ALL_KINDS = (*KINDS, ("比分，前五个里有", "five", None))
+SHORT = dict(hit="胜平负", half="上半场", hf="半全场", score="比分", goals="总进球")
+OTHERS = dict(half="上半场", hf="半全场", score="比分", five="比分前五个里有", goals="总进球")
+NOTE_START = "<!-- zucai-review-note:start -->"
+NOTE_END = "<!-- zucai-review-note:end -->"
+TITLE = "每月复盘（给所有者看）：点月份，看那个月"
+FEW = 10  # Below this a percentage says nothing, so only counts are shown.
+LIMIT = 60000  # GitHub takes 65,536 characters; the rest is for full links and the note.
+
+
+def month_name(month):
+    return f"{month[:4]} 年 {int(month[5:])} 月"
+
+
+def marker(month):
+    """Hidden first line of a block; the program finds that month's comment by it."""
+    return f"<!-- zucai-monthly-review:{month} -->"
+
+
+def _before(month):
+    year, number = map(int, month.split("-"))
+    return f"{year - 1}-12" if number == 1 else f"{year}-{number - 1:02d}"
+
+
+def _share(part, whole):
+    return f"{100 * part / whole:.0f}%"
+
+
+def _percent(part, whole):
+    return _share(part, whole) if whole >= FEW else "—"
+
+
+def _known(rows, key):
+    return [r[key] for r in rows if r.get(key) is not None]
+
+
+def _hits(rows, key):
+    """Inside a sentence: how many matches, how many right, the percentage."""
+    values = _known(rows, key)
+    if not values:
+        return "—"
+    rate = f"，{_share(sum(values), len(values))}" if len(values) >= FEW else ""
+    return f"{len(values)} 场中 {sum(values)} 场{rate}"
+
+
+def _cell(rows, key):
+    """Inside a table: hits above, percentage below. Say so when some matches have no value."""
+    values = _known(rows, key)
+    if not values:
+        return "—"
+    count = f"{sum(values)}" if len(values) == len(rows) else f"{len(values)} 场里 {sum(values)}"
+    return count + (f"<br>{_share(sum(values), len(values))}" if len(values) >= FEW else "")
+
+
+def _favourites(rows):
+    """One-sided matches (the odds give one side more than half) and those it did not win."""
+    hot = [r for r in rows if r["fp"] and r["fp"] > 0.5]
+    return hot, [r for r in hot if not r["fhit"]]
+
+
+def _table(columns, rows):
+    head = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
+    return [*head, *("| " + " | ".join(map(str, row)) + " |" for row in rows), ""]
+
+
+def _fold(name, lines):
+    return ["<details>", f"<summary>{name}</summary>", "", *lines, "</details>", ""]
+
+
+def _match(row, league=True):
+    teams = f"{row['home']} {row['hg']}:{row['ag']} {row['away']}"
+    return f"{row['league']}<br>{teams}" if league else teams
+
+
+def _by_league(rows):
+    leagues = defaultdict(list)
+    for row in rows:
+        leagues[row["league"]].append(row)
+    return sorted(leagues.items(), key=lambda item: (-len(item[1]), item[0]))
+
+
+def _picked(rows, pick, actual, hit, names=str):
+    """What we said, how often, how often right, and how often it really happened."""
+    said, real = Counter(r[pick] for r in rows), Counter(r[actual] for r in rows)
+    good = Counter(r[pick] for r in rows if r[hit])
+    order = sorted(set(said) | set(real), key=lambda k: (-said[k], -real[k], str(k)))
+    return [(names(k), said[k], good[k], real[k]) for k in order]
+
+
+def _picked_table(name, lines):
+    return _table(
+        (name, "我们报了", "猜中", "命中率", "真踢成这样的"),
+        [
+            (label, said, good, _percent(good, said) if said else "—", real)
+            for label, said, good, real in lines
+        ],
+    )
+
+
+def _upset_table(groups, name):
+    lines = []
+    for label, rows in groups:
+        hot, cold = _favourites(rows)
+        if hot:
+            expected = f"{sum(1 - r['fp'] for r in hot):.0f}"
+            caught = sum(r["hit"] for r in cold)
+            rate = _percent(len(cold), len(hot))
+            lines.append((label, len(hot), len(cold), rate, expected, caught))
+    return _table((name, "一边倒", "冷了", "爆冷率", "照赔率该冷", "我们猜中"), lines)
+
+
+def _league_tables(leagues):
+    results = []
+    for league, rows in leagues:
+        right = sum(r["hit"] for r in rows)
+        rate = f"**{_percent(right, len(rows))}**" if len(rows) >= FEW else "—"
+        odds = _cell(rows, "fhit").split("<br>")[0]
+        results.append(
+            (league, len(rows), right, rate, odds, sum(r["actual"] == "d" for r in rows))
+        )
+    others = [
+        (league, len(rows), *(_cell(rows, key) for key in OTHERS)) for league, rows in leagues
+    ]
+    return [
+        "胜平负：",
+        "",
+        *_table(("联赛", "场数", "猜中", "命中率", "赔率猜中", "打平"), results),
+        "别的玩法，各猜中几场：",
+        "",
+        *_table(("联赛", "场数", *OTHERS.values()), others),
+    ]
+
+
+def _directory(months):
+    """One line per year, the newest first; every month is a link."""
+    years = {}
+    for month in sorted(months, reverse=True):
+        years.setdefault(month[:4], []).append(f"[{int(month[5:])} 月]({month}.md)")
+    lines = (f"## {year} 年：{' ｜ '.join(links)}" for year, links in years.items())
+    return [text for line in lines for text in (line, "")]
+
+
+def _around(months, month):
+    order = sorted(months)
+    at, links = order.index(month), ["[回到目录](index.md)"]
+    if at:
+        links.append(f"上一个：[{month_name(order[at - 1])}]({order[at - 1]}.md)")
+    if at + 1 < len(order):
+        links.append(f"下一个：[{month_name(order[at + 1])}]({order[at + 1]}.md)")
+    return " ｜ ".join(links)
+
+
+def _summary(rows, old):
+    hot, cold = _favourites(rows)
+    priced = [r for r in rows if r["fav"]]
+    right = sum(r["hit"] for r in rows)
+    text = f"**一句话**：报了 {len(rows)} 场，胜平负猜中 {right} 场"
+    if len(rows) >= FEW:
+        text += f"，命中率 **{_share(right, len(rows))}**"
+    text += (f"（上个月 {_hits(old, 'hit')}）" if old else "") + "。"
+    if priced:
+        ours, theirs = sum(r["hit"] for r in priced), sum(r["fhit"] for r in priced)
+        text += f"有赔率的 {len(priced)} 场里，我们中 {ours} 场，赔率最看好的中 {theirs} 场。"
+    if hot:
+        text += f"爆冷 {len(cold)} 场，我们猜中 {sum(r['hit'] for r in cold)} 场。"
+    return text
+
+
+def _kinds(rows, old):
+    lines = []
+    for name, key, odds in ALL_KINDS:
+        ours = _known(rows, key)
+        if not ours:
+            continue
+        theirs, last = _known(rows, odds) if odds else [], _known(old, key)
+        line = [name, len(ours), sum(ours), f"**{_percent(sum(ours), len(ours))}**"]
+        line.append(_percent(sum(theirs), len(theirs)) if theirs else "—")
+        if old:
+            line.append(_percent(sum(last), len(last)) if last else "—")
+        lines.append(line)
+    columns = ("玩法", "场数", "猜中", "命中率", "赔率的命中率", *(["上个月我们"] if old else []))
+    out = ["## 一、每种玩法", "", *_table(columns, lines)]
+    if any(r["fav"] for r in rows):
+        counts = [f"{name} {_hits(rows, odds)}" for name, _, odds in KINDS if _known(rows, odds)]
+        out += ["赔率最看好的，各是多少场中多少场：" + "；".join(counts) + "。", ""]
+    if old:
+        counts = [f"{name} {_hits(old, key)}" for name, key, _ in KINDS if _known(old, key)]
+        out += ["上个月我们：" + "；".join(counts) + "。", ""]
+    if len(_known(rows, "hf")) < len(rows):
+        out += [
+            f"上半场、半全场只有 {len(_known(rows, 'hf'))} 场有数，"
+            "别的场那时候还没开始报，或者没有半场比分。",
+            "",
+        ]
+    return out
+
+
+def _leagues(leagues):
+    big = [item for item in leagues if len(item[1]) >= FEW]
+    small = [item for item in leagues if len(item[1]) < FEW]
+    out = ["## 二、每个联赛", ""]
+    out += [f"不到 {FEW} 场的联赛折在下面，只写猜中几场：场次太少，百分比没意思。", ""]
+    if big:
+        out += _league_tables(big)
+    if small:
+        out += _fold(f"不到 {FEW} 场的 {len(small)} 个联赛，点开看", _league_tables(small))
+    return out
+
+
+def _upsets(rows, old, leagues):
+    out = ["## 三、爆冷", ""]
+    out += ["赔率觉得一个队有一半以上的机会赢（一边倒），结果没赢，就算爆冷。", ""]
+    hot, cold = _favourites(rows)
+    if not hot:
+        return [*out, "这个月没有这样的比赛。", ""]
+    last, last_cold = _favourites(old)
+    caught = [r for r in cold if r["hit"]]
+    text = f"- 一边倒的 {len(hot)} 场，冷了 {len(cold)} 场"
+    if len(hot) >= FEW:
+        text += f"，**爆冷率 {_share(len(cold), len(hot))}**"
+    if last:
+        rate = _share(len(last_cold), len(last))
+        text += f"（上个月 {len(last)} 场冷 {len(last_cold)} 场，{rate}）"
+    out.append(text + f"。照赔率自己算，该冷 {sum(1 - r['fp'] for r in hot):.0f} 场。")
+    drawn = sum(r["actual"] == "d" for r in cold)
+    out.append(f"- {len(cold)} 场里，打平 {drawn} 场，热门直接输掉 {len(cold) - drawn} 场。")
+    listed = "；".join(f"{_match(r, False)}（我们报{SIDES[r['pick']]}）" for r in caught)
+    same = sum(r["pick"] == r["fav"] for r in hot)
+    out += [
+        f"- **我们猜中 {len(caught)} 场**{'：' + listed if caught else ''}。"
+        f"{len(hot)} 场里有 {same} 场，我们选的就是那个热门。",
+        "",
+    ]
+    bands = ((0.5, 0.6, "五成到六成"), (0.6, 0.7, "六成到七成"), (0.7, 2, "七成以上"))
+    groups = [
+        ("主队是热门", [r for r in hot if r["fav"] == "h"]),
+        ("客队是热门", [r for r in hot if r["fav"] == "a"]),
+        *((name, [r for r in hot if low < r["fp"] <= high]) for low, high, name in bands),
+    ]
+    out += _upset_table(groups, "赔率给热门的把握")
+    crowded = [item for item in leagues if len(_favourites(item[1])[0]) >= 5]
+    if crowded:
+        out += _upset_table(crowded, "联赛（一边倒五场以上的）")
+    if cold:
+        lines = [
+            (
+                r["kick"][:5],
+                _match(r),
+                f"{SIDES[r['fav']]} {100 * r['fp']:.0f}%",
+                f"{100 * r['P'][r['fav']]:.0f}%",
+                SIDES[r["pick"]] + (" ✓" if r["hit"] else ""),
+            )
+            for r in sorted(cold, key=lambda r: (-r["fp"], r["kick"], r["home"]))
+        ]
+        out += _fold(
+            f"这 {len(cold)} 场冷门，点开看（赔率最有把握的排最前）",
+            _table(("日期", "比赛", "赔率看好", "我们给它", "我们报"), lines),
+        )
+    return out
+
+
+def _scores(rows):
+    if not rows:
+        return []
+    most = _picked(rows, "score_pick", "score_actual", "score")
+    name, said, good, real = most[0]
+    out = ["## 四、比分", ""]
+    out += [
+        f"- 报的比分里 {name} 最多：{len(rows)} 场里报了 {said} 场，中 {good} 场；"
+        f"真踢成 {name} 的有 {real} 场。",
+        "- 照竞彩的分法，太大的比分合成「胜其他」「平其他」「负其他」，也各算一种。",
+        "",
+    ]
+    out += _picked_table("比分", most[:12])
+    right = [(r["kick"][:5], r["league"], _match(r, False)) for r in rows if r["score"]]
+    if right:
+        name = f"猜中比分的 {len(right)} 场，点开看"
+        out += _fold(name, _table(("日期", "赛事", "比赛"), right))
+    return out
+
+
+def _said(rows, scored):
+    out = ["## 五、我们都报了什么", ""]
+    out += _picked_table("胜平负", _picked(rows, "pick", "actual", "hit", SIDES.get))
+    halves = [dict(r, half_actual=r["hf_actual"][0]) for r in rows if r.get("half") is not None]
+    if halves:
+        first = _picked(halves, "half_pick", "half_actual", "half", SIDES.get)
+        both = _picked(halves, "hf_pick", "hf_actual", "hf", lambda k: HALVES[k[0]] + HALVES[k[1]])
+        out += [*_picked_table("上半场", first), *_picked_table("半全场", both)]
+    if scored:
+        goals = _picked(
+            scored,
+            "goals_pick",
+            "goals_actual",
+            "goals",
+            lambda k: "7 个以上" if k == "7+" else f"{k} 个",
+        )
+        out += _picked_table("总进球", sorted(goals))
+    wrong = [r for r in rows if not r["hit"]]
+    drawn = sum(r["actual"] == "d" and r["pick"] != "d" for r in wrong)
+    out += [f"胜平负猜错的 {len(wrong)} 场里，有 {drawn} 场是打平没报出来的。", ""]
+    return out
+
+
+def _confidence(rows):
+    bands = (
+        (0.6, 2, "六成以上"),
+        (0.5, 0.6, "五成到六成"),
+        (0.4, 0.5, "四成到五成"),
+        (0, 0.4, "不到四成"),
+    )
+    lines = []
+    for low, high, name in bands:
+        group = [r for r in rows if low <= r["p"] < high]
+        if group:
+            right, expected = sum(r["hit"] for r in group), sum(r["p"] for r in group)
+            rate = _percent(right, len(group))
+            lines.append((name, len(group), right, rate, f"{expected:.0f}"))
+    columns = ("我们的把握", "场数", "猜中", "命中率", "照把握该中")
+    return ["## 六、越有把握，是不是越准", "", *_table(columns, lines)]
+
+
+def _apart(rows):
+    priced = [r for r in rows if r["fav"]]
+    apart = [r for r in priced if r["fav"] != r["pick"]]
+    ours, theirs = sum(r["hit"] for r in apart), sum(r["fhit"] for r in apart)
+    far = [r for r in priced if r["p"] - r["qp"] >= 0.1]
+    return [
+        "## 七、和赔率看法不一样的时候",
+        "",
+        f"- 两边看好的不一样，有 {len(apart)} 场：我们对 {ours} 场，赔率对 {theirs} 场，"
+        f"都没对 {len(apart) - ours - theirs} 场。",
+        f"- 我们比赔率高出十个点以上的 {len(far)} 场：我们自己说该中 "
+        f"{sum(r['p'] for r in far):.0f} 场，赔率说该中 {sum(r['qp'] for r in far):.0f} 场，"
+        f"真中 {sum(r['hit'] for r in far)} 场。",
+        "",
+    ]
+
+
+def _weeks(month, rows):
+    weeks = defaultdict(list)
+    for row in rows:
+        day = date(int(month[:4]), *map(int, row["kick"][:5].split("-")))
+        weeks[day - timedelta(days=day.weekday())].append((day, row))
+    lines = []
+    for _, group in sorted(weeks.items()):
+        days, games = [day for day, _ in group], [row for _, row in group]
+        span = f"{min(days):%m-%d}"
+        if len(set(days)) > 1:
+            span += f" 到 {max(days):%m-%d}"
+        right = sum(r["hit"] for r in games)
+        rate = _percent(right, len(games))
+        scores, upsets = sum(_known(games, "score")), len(_favourites(games)[1])
+        lines.append((span, len(games), right, rate, scores, upsets))
+    columns = ("哪几天", "场数", "胜平负猜中", "命中率", "比分猜中", "冷门")
+    return ["## 八、每一周", "", *_table(columns, lines)]
+
+
+def _paper(record):
+    out = ["## 九、纸上记账（没有真的买）", ""]
+    if picks := record.get("picks"):
+        single, double = picks["single"], picks["double"]
+        out.append(
+            f"- 单关挑了 {single['count']} 次、中 {single['wins']} 次；"
+            f"二串一挑了 {double['count']} 次、中 {double['wins']} 次。"
+        )
+    else:
+        out.append("- 单关、二串一：那时候还没开始记。")
+    if record.get("sfc"):
+        all_games, nine = record["sfc"]["sfc"], record["sfc"]["nine"]
+        best = f"，最多对 {all_games['best']} 场" if "best" in all_games else ""
+        out.append(
+            f"- 十四场 {all_games['count']} 期{best}，中 {all_games['wins']} 期。"
+            f"任九 {nine['count']} 期，中 {nine['wins']} 期。"
+        )
+    return [*out, ""]
+
+
+def _every(rows):
+    lines = []
+    for r in rows:
+        ours = f"{SIDES[r['pick']]} {100 * r['p']:.0f}%"
+        if r.get("score_pick"):
+            ours += f"<br>{r['score_pick']}"
+        odds = f"{SIDES[r['fav']]} {100 * r['fp']:.0f}%" if r["fav"] else "—"
+        right = "、".join(name for key, name in SHORT.items() if r.get(key)) or "都没中"
+        lines.append((r["kick"].replace(" ", "<br>"), _match(r), ours, odds, right))
+    return _fold(
+        f"{len(rows)} 场全在这里，点开看",
+        _table(("开球", "比赛", "我们报", "赔率看好", "猜中了什么"), lines),
+    )
+
+
+def month_page(month, rows, old, record, months, at=None):
+    """``old`` is the month before. ``at`` is set only while the month is still running, so the
+    page of a finished month stays byte-identical until one of its numbers changes."""
+    leagues = _by_league(rows)
+    scored = [r for r in rows if r.get("score") is not None and r.get("score_pick")]
+    running = f"这个月还没过完，数到北京时间 {at}。" if at else ""
+    out = [marker(month), _around(months, month), "", f"# {month_name(month)}复盘", ""]
+    out += [
+        f"只数竞彩卖的比赛，每一场用开球前最后报的那一版。只对照，不下注。{running}",
+        "",
+        _summary(rows, old),
+        "",
+        NOTE_START,
+        NOTE_END,
+        "",
+    ]
+    out += [*_kinds(rows, old), *_leagues(leagues), *_upsets(rows, old, leagues)]
+    out += [*_scores(scored), *_said(rows, scored), *_confidence(rows), *_apart(rows)]
+    out += [*_weeks(month, rows), *_paper(record), "## 十、每一场", ""]
+    every = _every(rows)
+    if len("\n".join(out + every)) > LIMIT:
+        every = [f"场次太多放不下，看[每一场的明细](../monthly/{month}.md)。", ""]
+    return "\n".join(out + every).rstrip() + "\n"
+
+
+def index_page(months, at, current):
+    games = [row for rows in months.values() for row in rows]
+    hot, cold = _favourites(games)
+    priced = [r for r in games if r["fav"]]
+    called = [r for r in games if r["pick"] == "d"]
+    out = ["# 每月复盘（给所有者看）", "", "**点月份，就在这一页里往下跳到那个月**：", ""]
+    out += _directory(months)
+    out += [
+        "只数竞彩卖的比赛，每一场用开球前最后报的那一版。只对照，不下注。"
+        f"数到北京时间 {at}。表里上面是猜中几场，下面是命中率。",
+        "",
+    ]
+    lines = []
+    for month, rows in sorted(months.items(), reverse=True):
+        upsets = _favourites(rows)[1]
+        lines.append(
+            (
+                f"[{month}]({month}.md)" + ("<br>没过完" if month == current else ""),
+                len(rows),
+                *(_cell(rows, key) for key in SHORT),
+                f"{len(upsets)} 场<br>猜中 {sum(r['hit'] for r in upsets)}",
+            )
+        )
+    out += _table(("月份", "场数", *SHORT.values(), "冷门"), lines)
+    out += [NOTE_START, NOTE_END, "", f"## 从 {month_name(min(months))}到现在合起来", ""]
+    totals = []
+    for name, key, odds in ALL_KINDS:
+        if ours := _known(games, key):
+            theirs = _known(games, odds) if odds else []
+            rate = f"**{_percent(sum(ours), len(ours))}**"
+            other = _percent(sum(theirs), len(theirs)) if theirs else "—"
+            totals.append((name, len(ours), sum(ours), rate, other))
+    out += _table(("玩法", "场数", "猜中", "命中率", "赔率的命中率"), totals)
+    out += [
+        f"- **冷门**：赔率一边倒的 {len(hot)} 场，冷了 {len(cold)} 场，"
+        f"我们猜中 {sum(r['hit'] for r in cold)} 场；"
+        f"{sum(r['pick'] == r['fav'] for r in hot)} 场我们选的就是那个热门。",
+        f"- **平局**：打平 {sum(r['actual'] == 'd' for r in games)} 场，"
+        f"我们报过 {len(called)} 场平，中 {sum(r['hit'] for r in called)} 场。",
+        f"- **和赔率比**：同样的 {len(priced)} 场，我们中 {sum(r['hit'] for r in priced)} 场，"
+        f"赔率最看好的中 {sum(r['fhit'] for r in priced)} 场。",
+        "",
+    ]
+    big = [item for item in _by_league(games) if len(item[1]) >= FEW]
+    out += [f"## 每个联赛合起来（{FEW} 场以上的）", "", *_league_tables(big)]
+    out += ["爆冷：", "", *_upset_table(big, "联赛")]
+    return "\n".join(out).rstrip() + "\n"
+
+
+def build(months, records, at):
+    """Return ``{file stem: text}``; a month without a finished match has no page."""
+    months = {
+        month: sorted(rows, key=lambda r: (r["kick"], r["home"]))
+        for month, rows in months.items()
+        if rows
+    }
+    if not months:
+        return {}
+    current, stamp = f"{at:%Y-%m}", f"{at:%Y-%m-%d %H:%M}"
+    pages = {"index": index_page(months, stamp, current)}
+    for month, rows in months.items():
+        old, running = months.get(_before(month), []), stamp if month == current else None
+        pages[month] = month_page(month, rows, old, records[month], months, running)
+    return pages
+
+
+def github_text(text, old, urls, folder):
+    """Turn an archived page into GitHub text, or ``None`` when ``old`` must not be touched.
+
+    Relative links become ``urls``; whatever people wrote between the two markers is kept.
+    """
+    text = text.replace("](../", f"]({folder}/")
+    for name, url in urls.items():
+        text = text.replace(f"]({name}.md)", f"]({url})")
+    if old.count(NOTE_START) != 1 or old.count(NOTE_END) != 1:
+        return None
+    if old.index(NOTE_END) < old.index(NOTE_START):
+        return None
+    note = old.split(NOTE_START)[1].split(NOTE_END)[0]
+    return text.split(NOTE_START)[0] + NOTE_START + note + NOTE_END + text.split(NOTE_END)[1]
````

## 附二：测试 `tests/test_t285_monthly_review.py`（算法同上，SHA-256 `f36826673de5ae5b2e21b7b3287c73bbca9a7aeaf3a7fbb3abb887ff478a171b`）

整份存成这个文件。

````python
"""Monthly review pages: synthetic frozen forecasts and an in-memory GitHub, never a real one."""

import json
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import responses

from test_digest_history import TODAY, render_version
from test_digest_notify import API, FIXTURE, NOW, ROOT, pinned
from test_digest_notify import actions as actions
from test_scoreboard_command import scoreboard_archive as scoreboard_archive
from test_t273_monthly import _books, _game
from zucai import digest_notify, github_api, monthly_review_notify
from zucai.predict.goal_pricing.evaluation import BUCKETS
from zucai.scoreboard import command, monthly, monthly_review
from zucai.scoreboard import monthly_review_render as render
from zucai.scoreboard.score import instant

AT = instant("2026-12-03T03:00:00Z")  # 11:00 in Beijing
START, END = render.NOTE_START, render.NOTE_END
REPOSITORY = "owner/repo"


def _grid(**cells):
    grid = [[0.0] * 8 for _ in range(8)]
    for cell, value in cells.items():
        grid[int(cell[1])][int(cell[2])] = value
    return grid


def _forecast(n, grid, **changes):
    row = dict(match_id=f"jc:{n}", batch_id="early", home=f"主{n}", away=f"客{n}")
    return row | dict(score_matrix=grid) | changes


def _prices(pool, *first, weight=2.0):
    """The named classes share the highest probability; every other class gets the rest."""
    values = {label: weight if label in first else 1.0 for label in BUCKETS[pool]}
    total = sum(values.values())
    return "2026-11-29T01:00:00+00:00", {label: v / total for label, v in values.items()}


def _pages(root, forecasts, prices=None, at=AT):
    monthly_review.update(root, forecasts, at, {} if prices is None else prices)
    folder = root / "scoreboard/monthly_review"
    return {path.stem: path.read_text() for path in folder.glob("*.md")}


def _flat(**changes):
    """One finished match in the form the renderer reads."""
    return (
        dict(
            kick="12-01 20:00",
            league="合成杯",
            home="甲队",
            away="乙队",
            hg=1,
            ag=1,
            actual="d",
            pick="h",
            p=0.45,
            P=dict(h=0.45, d=0.3, a=0.25),
            hit=False,
            fav="h",
            fp=0.6,
            qp=0.6,
            fhit=False,
        )
        | changes
    )


def test_scores_goals_and_halves_use_the_lottery_classes(tmp_path):
    # 1:1 is the likeliest single score, but 6:0 and 7:0 together make 胜其他 likelier.
    grid = _grid(p11=0.4, p60=0.3, p70=0.3)
    # First-half letters: draw and away tie at 0.4, so the draw comes first. 半全场 picks 负胜.
    half = dict(status="scored", actual="dh", probabilities=dict(ah=0.4, dh=0.2, dd=0.2, hd=0.2))
    half["probabilities"] |= {k: 0.0 for k in ("hh", "ha", "da", "ad", "aa")}
    game = _game(1, home_goals=6, away_goals=0, actual="h", half_full_time=half)
    hit, miss = (dict(model_hit=x, baseline_hit=False) for x in (True, False))
    score = dict(hit, top_five_hit=False)
    markets = [dict(record_id="1", score=score, total_goals=miss, half_full_time=miss)]
    _books(tmp_path, [game], markets)
    doc, matches = monthly.build(tmp_path, [_forecast(1, grid)], AT)
    prices = {
        "jc:1": dict(
            crs=_prices("crs", "胜其他"), ttg=_prices("ttg", "2", "6"), hafu=_prices("hafu", "da")
        )
    }
    [row] = monthly_review.rows(matches, {"1": markets[0]}, [_forecast(1, grid)], prices)["2026-12"]
    assert (row["score_pick"], row["score_actual"], row["score"]) == ("胜其他", "胜其他", True)
    assert (row["goals_pick"], row["goals_actual"], row["goals"]) == ("2", "6", False)
    assert (row["half_pick"], row["half"], row["hf_pick"], row["hf"]) == ("d", True, "ah", False)
    assert row["five"] is False and row["o_score"] is True
    assert row["o_goals"] is False  # Two goals and six goals tie; the first class counts.
    assert row["o_hf"] is False and row["o_half"] is True
    assert row["home"] == "主1" and row["fav"] is None and row["fhit"] is None


def test_quotes_are_the_last_ones_before_the_forecast_that_counts(tmp_path):
    database = tmp_path / "odds.db"
    with closing(sqlite3.connect(database)) as db:
        db.execute("CREATE TABLE matches(match_id, source)")
        db.execute("CREATE TABLE odds(match_id, pool, line, selection, price, snapshot_utc)")
        db.execute("INSERT INTO matches VALUES('jc:1', 'jc')")
        for day, home in ((29, 2.0), (30, 1.5)):
            row = [("h", home, day), ("d", 4.0, day), ("a", 4.0, day)]
            sql = "INSERT INTO odds VALUES('jc:1','had',0,?,?,'2026-11-'||?||'T01:00:00Z')"
            db.executemany(sql, row)
        db.commit()
    # The ledger may list the later forecast first.
    games = [_game(1, record_id="later", generated_utc="2026-11-30T03:00:00Z"), _game(1)]
    assert monthly_review.quotes(database, games)["jc:1"]["had"][1]["h"] == pytest.approx(4 / 7)
    assert monthly_review.quotes(database, games[1:])["jc:1"]["had"][1]["h"] == pytest.approx(0.5)


def test_missing_markets_odds_and_names_stay_unknown(tmp_path):
    market = dict(record_id="1", score=dict(model_hit=True, baseline_hit=False))
    _books(tmp_path, [_game(1)], [market])
    doc, matches = monthly.build(tmp_path, [], AT)
    [row] = monthly_review.rows(matches, {"1": market}, [], {})["2026-12"]
    assert row["home"] == "主队" and row["score"] is True and "score_pick" not in row
    assert row.get("five") is None and row.get("hf") is None and row.get("o_score") is None
    page = _pages(tmp_path, [])["2026-12"]
    assert "这个月没有这样的比赛" in page and "## 四、比分" not in page
    assert "赔率最看好的，各是" not in page and "主队 0:0 客队" in page
    assert "只有 0 场有数" in page


def test_months_follow_the_monthly_record_and_only_the_running_one_has_a_stamp(tmp_path):
    rows = [
        _game(1, "2026-11-30T15:59:59Z"),
        _game(2, "2026-11-30T16:00:00Z"),
        _game(3, generated_utc="2026-11-28T03:00:00Z"),
        _game(3, record_id="later", batch_id="b"),
        _game(4, match_id="fd:4"),
        _game(5, validation_status="experimental_unadopted"),
    ]
    _books(tmp_path, rows)
    names = [_forecast(3, None), _forecast(3, None, batch_id="b", home="新队名")]
    pages = _pages(tmp_path, names)
    assert set(pages) == {"index", "2026-11", "2026-12"}
    december, november = pages["2026-12"], pages["2026-11"]
    assert "报了 2 场" in december and "报了 1 场" in november
    assert "新队名" in december and "主3" not in december
    assert "这个月还没过完，数到北京时间 2026-12-03 11:00。" in december
    assert "11:00" not in november and "没过完" not in november
    assert "数到北京时间 2026-12-03 11:00" in pages["index"]
    assert "[2026-12](2026-12.md)<br>没过完" in pages["index"]
    top = "[回到目录](index.md) ｜ 上一个：[2026 年 11 月](2026-11.md)\n"
    assert december.startswith("<!-- zucai-monthly-review:2026-12 -->\n" + top)
    assert "[回到目录](index.md) ｜ 下一个：[2026 年 12 月](2026-12.md)\n" in november
    assert "上个月 1 场中" in december and "上个月" not in november
    later = _pages(tmp_path, names, at=instant("2027-01-01T03:00:00Z"))
    assert later["2026-11"] == november  # A finished month changes only with its numbers.
    assert "数到北京时间" not in later["2026-12"]


def test_upsets_need_more_than_half_and_a_draw_counts():
    hot = [
        _flat(),
        _flat(fp=0.5, qp=0.5),
        _flat(actual="h", hg=2, fhit=True, hit=True),
        _flat(actual="a", ag=3, pick="a", hit=True, fp=0.71, home="丙队"),
    ]
    page = render.month_page("2026-12", hot, [], {}, ["2026-12"])
    assert "一边倒的 3 场，冷了 2 场" in page
    assert "2 场里，打平 1 场，热门直接输掉 1 场" in page
    assert "**我们猜中 1 场**：丙队 1:3 乙队（我们报客胜）。3 场里有 2 场" in page
    folded = page.split("这 2 场冷门")[1].split("</details>")[0]
    assert folded.index("丙队") < folded.index("甲队")  # The surest favourite first.
    assert "客胜 ✓" in folded


def test_small_groups_show_counts_only():
    nine = [_flat(hit=True, actual="h", hg=2, fhit=True) for _ in range(9)]
    page = render.month_page("2026-12", nine, [], {}, ["2026-12"])
    assert "不到 10 场的 1 个联赛" in page and page.count("| 合成杯 | 9 | 9 | — |") == 1
    ten = render.month_page("2026-12", [*nine, _flat()], [], {}, ["2026-12"])
    assert "| 合成杯 | 10 | 9 | **90%** |" in ten and "个联赛，点开看" not in ten
    index = render.index_page({"2026-12": nine}, "2026-12-03 11:00", "2026-12")
    assert "合成杯" not in index
    index = render.index_page({"2026-12": [*nine, _flat()]}, "2026-12-03 11:00", "2026-12")
    assert "合成杯" in index


def test_the_first_days_of_a_month_show_counts_only():
    def lines(rows):
        page = render.month_page("2026-12", rows, [], {}, ["2026-12"])
        top = next(line for line in page.split("\n") if line.startswith("**一句话**"))
        cold = next(line for line in page.split("\n") if line.startswith("- 一边倒的"))
        return page, top, cold

    won = _flat(hit=True, actual="h", hg=2, fhit=True)
    page, top, cold = lines([won, won, won, _flat()])
    assert "报了 4 场，胜平负猜中 3 场。" in top and "%" not in top
    assert "4 场，冷了 1 场。照赔率自己算" in cold and "%" not in cold
    assert "一边倒五场以上" not in page  # No league has enough: no empty table.
    page, top, cold = lines([won] * 9 + [_flat()])
    assert "猜中 9 场，命中率 **90%**" in top and "**爆冷率 10%**" in cold
    assert "一边倒五场以上" in page


def test_full_list_gives_way_when_the_page_is_too_long(monkeypatch):
    page = render.month_page("2026-12", [_flat()], [], {}, ["2026-12"])
    assert "1 场全在这里" in page and "../monthly/" not in page
    monkeypatch.setattr(render, "LIMIT", len(page) - 2)
    short = render.month_page("2026-12", [_flat()], [], {}, ["2026-12"])
    assert "全在这里" not in short and "(../monthly/2026-12.md)" in short
    assert START in short and "## 九、纸上记账" in short


def test_archive_order_does_not_change_the_pages():
    rows = [
        _flat(kick=f"12-0{n} 20:00", home=f"队{n}", score=True, score_pick="1:1") for n in (1, 2, 3)
    ]
    rows = [dict(r, score_actual="1:1", goals=True, goals_pick="2", goals_actual="2") for r in rows]
    at = datetime(2027, 1, 5, 11)
    pages = render.build({"2026-12": rows, "2027-01": []}, {"2026-12": {}}, at)
    assert pages == render.build({"2026-12": rows[::-1]}, {"2026-12": {}}, at)
    assert set(pages) == {"index", "2026-12"} and render.build({}, {}, at) == {}


def test_directory_has_one_line_per_year_and_months_link_to_their_neighbours():
    months = {m: [_flat()] for m in ("2026-11", "2026-12", "2027-01", "2027-02")}
    pages = render.build(months, dict.fromkeys(months, {}), datetime(2027, 2, 5, 11))
    this_year = "## 2027 年：[2 月](2027-02.md) ｜ [1 月](2027-01.md)\n\n"
    last_year = "## 2026 年：[12 月](2026-12.md) ｜ [11 月](2026-11.md)\n"
    assert this_year + last_year in pages["index"]
    nearby = "[回到目录](index.md) ｜ 上一个：[2026 年 12 月](2026-12.md) ｜ 下一个：[2027 年 2 月]"
    assert nearby in pages["2027-01"] and "2026-11" not in pages["2027-01"]


def test_any_failure_keeps_the_last_pages(tmp_path, monkeypatch, caplog):
    _books(tmp_path, [_game(1)])
    first = _pages(tmp_path, [_forecast(1, None)])
    monthly_review.update(tmp_path, [_forecast(1, None, home="改名")], AT, None)
    folder = tmp_path / "scoreboard/monthly_review"
    assert {path.stem: path.read_text() for path in folder.glob("*.md")} == first
    with monkeypatch.context() as patch:
        patch.setattr(render, "month_page", lambda *a: 1 / 0)
        assert _pages(tmp_path, [_forecast(1, None, home="改名")]) == first
    assert "每月复盘没写成" in caplog.text
    assert monthly_review.quotes(tmp_path / "missing.db", [_game(1)]) is None
    assert "没读到赔率" in caplog.text


def test_scoreboard_writes_pages_only_on_a_normal_run(scoreboard_archive, monkeypatch, caplog):
    folder = scoreboard_archive / "scoreboard/monthly_review"
    with monkeypatch.context() as patch:
        patch.setattr(monthly_review, "read_odds", lambda *a: 1 / 0)
        command.run(scoreboard_archive, as_of="2026-11-05T00:00:00Z")
        command.run(scoreboard_archive, replay_days=1)
    assert not folder.exists() and "没读到赔率" not in caplog.text  # A replay reads no odds.
    command.run(scoreboard_archive)
    assert (folder / "index.md").exists() and len(list(folder.glob("20*.md"))) >= 1
    kept = {path.name: path.read_bytes() for path in folder.iterdir()}
    monkeypatch.setattr(monthly_review, "read_odds", lambda *a: 1 / 0)
    assert command.run(scoreboard_archive)["bet_allowed"] is False
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == kept


class GitHub:
    """One in-memory repository that records every write."""

    root, owner = "/repos/owner/repo", "owner"

    def __init__(self, *issues, comments=(), broken=()):
        self.issues = {i["number"]: i for i in issues}
        self.comments = {c["id"]: c for c in comments}
        self.writes, self.pins, self.broken = [], [], broken

    def listing(self):
        return [dict(i) for i in self.issues.values()]

    def pages(self, path):
        assert path == f"{self.root}/issues/5/comments"
        return [dict(c) for c in self.comments.values()]

    def request(self, method, path, json=None):
        if method in self.broken:
            raise digest_notify.GitHubUnanswered("断线")
        if method != "GET":
            self.writes.append((method, path))
        if method == "POST":
            assert path == f"{self.root}/issues/5/comments"  # Never a new Issue.
            number = max(self.comments, default=70) + 1
            self.comments[number] = _comment(number, json["body"], "github-actions[bot]")
            return dict(self.comments[number])
        kind, number = path.rsplit("/", 2)[1:]
        item = (self.comments if kind == "comments" else self.issues)[int(number)]
        item.update(json or {})
        return dict(item)

    def pin_current(self, issue, previous):
        assert previous is None
        self.pins.append(issue["number"])


NOTE = f"{START}\n手写的话\n{END}"


def _issue(number, title, body=NOTE, **more):
    return dict(number=number, id=900 + number, title=title, body=body, node_id=f"N{number}") | more


def _comment(number, body, login="owner"):
    return dict(id=number, body=body, user=dict(login=login))


def _month(number, month, note=NOTE, login="owner"):
    return _comment(number, f"{render.marker(month)}\n{note}", login)


def _archive(root, *months):
    folder = root / "scoreboard/monthly_review"
    folder.mkdir(parents=True)
    links = " ".join(f"[{m}]({m}.md)" for m in months)
    (folder / "index.md").write_text(f"目录 {links}\n{START}\n{END}\n尾巴\n")
    for month in months:
        text = f"{render.marker(month)}\n[回到目录](index.md) {links}\n{START}\n{END}\n"
        (folder / f"{month}.md").write_text(text + f"[明细](../monthly/{month}.md)\n")
    (folder / "notes.md").write_text("不相干的文件")
    return root


SITE = "https://github.com/owner/repo"
OWNER_PAGE = monthly_review_notify.OWNER_TITLE


def test_every_month_is_one_comment_on_the_same_issue(tmp_path):
    archive = _archive(tmp_path, "2026-12", "2027-01")
    stranger = _month(60, "2027-01", login="somebody")
    # A comment that merely quotes a marker is not that month's comment.
    quoting = _comment(59, f"十二月那条开头是 {render.marker('2026-12')}")
    api = GitHub(
        _issue(5, render.TITLE),
        _issue(7, OWNER_PAGE),
        comments=[quoting, stranger, _month(61, "2026-12")],
    )
    monthly_review_notify.update(api, api.listing(), archive, REPOSITORY)
    assert set(api.issues) == {5, 7} and set(api.comments) == {59, 60, 61, 62}
    assert api.comments[59] == quoting
    assert api.comments[60] == stranger  # Only the owner's and the program's comments count.
    december, january = api.comments[61]["body"], api.comments[62]["body"]
    assert NOTE in december and january.count(START) == 1
    assert f"[回到目录]({SITE}/issues/5#issue-905)" in december
    assert f"[2027-01]({SITE}/issues/5#issuecomment-62)" in december and ".md)" in december
    assert f"[明细]({SITE}/blob/data/football-feeds/scoreboard/monthly/2026-12.md)" in december
    assert december.startswith(render.marker("2026-12") + "\n")
    index = api.issues[5]["body"]
    assert f"[2026-12]({SITE}/issues/5#issuecomment-61)" in index and "尾巴" in index
    assert NOTE in index and "(2026-12.md)" not in index
    assert api.issues[7]["body"] == NOTE and api.pins == [5, 7]  # Pinned, never written.
    before = len(api.writes)
    for item in (*api.issues.values(), *api.comments.values()):
        # The web editor stores CRLF and drops the last newline.
        item["body"] = item["body"].rstrip().replace("\n", "\r\n")
    monthly_review_notify.update(api, api.listing(), archive, REPOSITORY)
    assert len(api.writes) == before


def test_a_note_typed_after_the_listing_survives(tmp_path, monkeypatch):
    api = GitHub(_issue(5, render.TITLE), comments=[_month(61, "2026-12")])
    issues, comments = api.listing(), api.pages(f"{api.root}/issues/5/comments")
    fresh = f"{START}\n刚刚写的\n{END}"
    api.issues[5]["body"], api.comments[61] = fresh, _month(61, "2026-12", fresh)
    monkeypatch.setattr(api, "pages", lambda path: comments)
    monthly_review_notify.update(api, issues, _archive(tmp_path, "2026-12"), REPOSITORY)
    for item in (api.issues[5], api.comments[61]):
        assert "刚刚写的" in item["body"] and "手写的话" not in item["body"]


@pytest.mark.parametrize(
    "note", ["没有记号", START, f"{END}\n{START}", f"{START}{END}{START}{END}"]
)
def test_broken_markers_leave_that_part_alone(tmp_path, note, caplog):
    api = GitHub(_issue(5, render.TITLE), comments=[_month(61, "2026-12", note)])
    kept = api.comments[61]["body"]
    monthly_review_notify.update(api, api.listing(), _archive(tmp_path, "2026-12"), REPOSITORY)
    assert api.comments[61]["body"] == kept and "目录" in api.issues[5]["body"]
    assert "每月复盘 2026-12 里手写那一段的记号不对" in caplog.text
    api = GitHub(_issue(5, render.TITLE, None), comments=[_month(61, "2026-12")])
    monthly_review_notify.update(api, api.listing(), tmp_path, REPOSITORY)
    assert api.issues[5]["body"] is None and "明细" in api.comments[61]["body"]


@pytest.mark.parametrize(
    "issues, comments",
    [
        ([_issue(7, OWNER_PAGE)], []),
        ([_issue(5, render.TITLE), _issue(9, render.TITLE)], []),
        ([_issue(5, render.TITLE, pull_request={})], []),
        ([_issue(5, f"{render.TITLE}（旧）")], []),
        ([_issue(5, render.TITLE)], [_month(61, "2026-12"), _month(62, "2026-12")]),
    ],
)
def test_missing_or_ambiguous_targets_write_nothing(tmp_path, issues, comments, caplog):
    api = GitHub(*issues, comments=comments)
    monthly_review_notify.update(api, api.listing(), _archive(tmp_path, "2026-12"), REPOSITORY)
    assert api.writes == [] and api.pins == [] and "每月复盘" in caplog.text


def test_nothing_archived_means_no_request(tmp_path, caplog):
    api = SimpleNamespace()  # Any use would raise and be logged.
    monthly_review_notify.update(api, [_issue(5, render.TITLE)], tmp_path, REPOSITORY)
    assert caplog.text == ""


@pytest.mark.parametrize("broken", ["GET", "PATCH", "POST"])
def test_github_failures_are_only_logged(tmp_path, broken, caplog):
    api = GitHub(_issue(5, render.TITLE), broken=[broken])
    monthly_review_notify.update(api, api.listing(), _archive(tmp_path, "2026-12"), REPOSITORY)
    assert "每月复盘没放上去，日报不受影响" in caplog.text


def _github(body, *issues):
    """Answers for one ordinary digest delivery, with real HTTP requests."""
    issue, stamp = FIXTURE["issue"], "2026-11-03T10:00:00Z"
    comment = {**FIXTURE["comment"], "created_at": stamp, "updated_at": stamp, "body": body}
    responses.get(ROOT + "/issues", json=[issue, *issues])
    responses.get(ROOT + "/issues/101/comments", json=[])
    responses.post(ROOT + "/issues/101/comments", json=comment, status=201)
    responses.patch(ROOT + "/issues/101", json=issue)
    responses.post(API + "/graphql", json=pinned([issue["node_id"], "N5"]))


def _review_calls():
    return [c.request for c in responses.calls if "/issues/5" in c.request.url]


@pytest.mark.parametrize("status", [200, 403, 502])
@responses.activate
def test_digest_is_delivered_whatever_happens_to_the_review(actions, tmp_path, monkeypatch, status):
    # No requests left for half an hour. The digest would wait for them, this page must not.
    reset = int(time.time()) + 1800
    quota = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)}
    monkeypatch.setenv("ZUCAI_GITHUB_DEADLINE", str(reset + 1800))
    monkeypatch.setattr(github_api.time, "sleep", lambda _: pytest.fail("不该等"))
    archive = _archive(tmp_path)
    _version, body = render_version(archive / "daily", "review")
    _github(body, _issue(5, render.TITLE))
    responses.get(ROOT + "/issues/5/comments", json=[])
    headers = quota if status == 403 else None
    responses.get(ROOT + "/issues/5", json=_issue(5, render.TITLE), status=status, headers=headers)
    responses.patch(ROOT + "/issues/5", json=_issue(5, render.TITLE))
    result = digest_notify.publish(
        body, FIXTURE["repository"], now=NOW, history_root=archive / "daily"
    )
    assert result == (FIXTURE["issue"]["number"], FIXTURE["comment"]["id"])
    calls = _review_calls()
    assert [c.method for c in calls] == ["GET", "GET", "PATCH"][: 3 if status == 200 else 2]
    if status == 200:
        assert "手写的话" in json.loads(calls[2].body)["body"]


@responses.activate
def test_old_reports_never_touch_the_review(actions, tmp_path):
    archive = _archive(tmp_path)
    version, body = render_version(archive / "daily", "old")
    _github(body, _issue(5, render.TITLE))
    digest_notify.redeliver(
        archive / "daily", TODAY, version["version_id"], FIXTURE["repository"], now=NOW
    )
    assert _review_calls() == []


@responses.activate
def test_a_new_month_links_both_pages(actions):
    issues = [_issue(5, render.TITLE), _issue(7, OWNER_PAGE)]
    responses.get(ROOT + "/issues", json=issues)
    responses.post(ROOT + "/issues", json=FIXTURE["issue"], status=201)
    responses.post(API + "/graphql", json=pinned([FIXTURE["issue"]["node_id"]]))
    responses.get(ROOT + "/issues/101/comments", json=[])
    responses.post(ROOT + "/issues/101/comments", json=FIXTURE["comment"], status=201)
    responses.patch(ROOT + "/issues/101", json=FIXTURE["issue"])
    body = "非购买建议 · BET 禁用\n<!-- zucai-daily:2026-11-03 -->\n摘要\n"
    digest_notify.publish(body, FIXTURE["repository"], now=datetime(2026, 11, 3, 10, tzinfo=UTC))
    [created] = [
        json.loads(c.request.body)["body"]
        for c in responses.calls
        if c.request.method == "POST" and c.request.url.endswith("/issues")
    ]
    site = f"https://github.com/{FIXTURE['repository']}/issues"
    assert created.endswith(
        f"查看通知。\n\n- 项目进度：[给所有者看的一页]({site}/7)"
        f"\n- 命中率、爆冷、每个联赛：[每月复盘]({site}/5)"
    )
    assert monthly_review_notify.links([], REPOSITORY) == ""
    twice = [_issue(5, render.TITLE), _issue(6, render.TITLE)]
    assert monthly_review_notify.links(twice, REPOSITORY) == ""
````
