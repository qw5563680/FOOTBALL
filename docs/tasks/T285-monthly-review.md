# T285 每月复盘那一页：程序自己算、自己更新

## 来源

- 所有者 2027-01-01 01:32 在「足球项目」频道语音说的（服务器抄来的，语音识别可能有错字）：「我要的是呃每个月的数据复盘跟统计，比如说命中率是多少，然后爆冷率上用了多少，你要自己发挥一下，对吧？上半场就办全场的命中率是多少，比分的命中率是多少，啊，哪个联赛的命中率是多少，都得给我列出来放在这里面」；接着：「你还要自我发挥一下，给我进行补充。」；01:33：「那你就得把它标明白了是给谁看的，然后再做一份给我看的。」
- 11 月、12 月两个月，Claude 当晚用脚本算好，放在 [#631](https://github.com/qw5563680/FOOTBALL/issues/631) 。本单让程序每一班自己算、自己更新那一页，以后不用手工。
- 「命中率、爆冷、上半场、半全场、比分、每个联赛」是所有者点名的；和赔率比、平局、越有把握是不是越准、和上个月比、纸上记账是补充的。

**它帮我们比赔率多知道什么**：模型不会因为它变准。它让人一眼看见哪里不准：两个月冷了 132 场只猜中 4 场，就是这样数出来的。

## 大白话

1. 一页，网址不变（#631），标题写明给所有者看。最近一个过完的月整页放最上面，更早的折起来，这个月只写一行。
2. 每一班跑完自己更新；每月 1 号自己换成新的一个月。
3. 「打算怎么改」那一段由 Claude 每月手写，程序更新的时候原样留着，不许盖掉。
4. 每天的预测不动，不多问接口，不花钱，能整张退。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**：要改 `scoreboard/command.py`、`scoreboard/monthly_render.py`、`digest_notify.py`、`docs/ARCHITECTURE.md`，新文件 `scoreboard/monthly_review.py`。`monthly_render.py` 和 [T284](T284-small-fixes.md) 是同一个文件，`monthly.py` 的出月份办法 [T276](T276-small-fixes.md) 第 8 条在改：**等这两张进了主干再开**，由做它们的窗口接着做。
2. **数法**：挑哪些场次、按什么分月，和 [每月战绩表](T273-monthly-record.md) 完全一样（竞彩、开球前最后一版正式预测、北京月份）。爆冷和大考「抓冷门」（[T257](T257-exam-upsets-and-picks.md)）一个算法。赔率那几列和每周成绩单一个算法（`weekly_metrics.read_odds`、`odds_scores`）。
3. **实现者拿不拿得到数据**：全在公开的数据分支上，提交 `ee6b8b4937552182c235c93c6b889a97b5462499`：`scoreboard/{scored,markets}.jsonl`、`scoreboard/monthly.json`、`forecasts/`、`state/odds/2026-11.jsonl`、`2026-12.jsonl`。

## 怎么交

- 分支 `codex/T285-monthly-review`，标题 `【AI交接】T285: 每月复盘那一页，程序自己更新`。
- 不动 `data/`、不动工作流文件，能整张退。核对窗口写了「可以合并、每天的预测没变」，DeepSeek 审过就能合。合并后不单派，看下一班定时的。

## 范围

### 一、算什么、写成什么样

照附一的参考脚本，一个字不差。每个数怎么来：

| 那一页写的 | 从哪来 |
|---|---|
| 场次、主客队、比分、首选、把握、赔率看好谁 | `monthly.build` 交回来的 `matches`（同一份挑法，不许另写一遍） |
| 比分、前五比分、总进球、半全场中没中 | `markets.jsonl` 里存好的 `model_hit`、`top_five_hit`，不重算；没存的不进那一样的场数 |
| 上半场胜平负 | 记分行 `half_full_time` 里的九个把握，按上半场那个字母加起来取最大的，一样大按主胜、平、客胜的先后；对着真实的半场比分 |
| 赔率在比分、总进球、半全场上看好哪个 | `weekly_metrics.read_odds` 取报出来那一刻以前最后一份完整的价，`odds_scores` 判中没中；上半场那一格用半全场九个价照上一行的办法加 |
| 爆冷 | 赔率最看好的那一个把握大于 0.5，结果不是它 |
| 单关、二串一、十四场、任九 | `monthly.json` 里现成的，只写次数和中几次，不写钱 |

### 二、放哪、什么时候更新

1. **记分板那一步**：`monthly.update` 后面接着写 `scoreboard/monthly_review.md`，就是整页的字，两个记号（`<!-- zucai-review-note:start -->`、`end`）中间空着。带 `--as-of`、`--replay-days` 回看时不写。自己出错只记日志，留着上一次的，记分板照常。
2. **日报那一步**：`digest_notify.publish` 里，日报的评论、目录、置顶、关上个月都做完以后，最后更新 #631：
   - 读 `scoreboard/monthly_review.md`；取 #631 现在的正文；把两个记号中间那一段原样搬过来；和现在的一样就不写，不一样才写一次。
   - 标题不是以「每月复盘（给所有者看）」开头，或者正文里记号不是正好一对、先后反了：不写，记一行日志。
   - 这一步出什么错都只记日志，不影响日报、回执和退出码。
   - 补发旧日报（带 `--date`）时不做这一步。
3. **太长**：整页超过 65,000 个字，从最早的一个月开始不放，末尾写「更早的看每月战绩表」和链接。
4. **日报加一行**：`monthly_render.section` 最后加「- 命中率、爆冷、每个联赛，看[每月复盘](https://github.com/qw5563680/FOOTBALL/issues/631)。」本来整节不出的时候，这一行也不出。
5. `docs/ARCHITECTURE.md` 写上这个文件和这一步。

## 不做

- 不改模型、预测、记分、每周成绩单、每月战绩表那几个文件的内容。
- 不自动写「为什么错」「怎么改」。
- 不写回了多少钱、不写推荐、不写该买什么。这一页的数不许拿去调任何参数。
- 不改工作流文件，不发新的接口请求，不改日报别的地方。

## 验收标准

### 甲、离线（Codex 交审时贴）

1. 拿数据提交 `ee6b8b49…`，截点取那份 `monthly.json` 的 `as_of_utc`：写出来的 `monthly_review.md` 和附一脚本写的一字不差，SHA-256 `0f01803a1e62a8b2307f928569a75a63311ad87edfa3ddc1124cb254bd744268`（两个记号中间空着）。
2. 新测试至少有：没有赔率的场、没有半场的场、两个比分同价、一个月一场没有、换月那天（2 月 1 日：1 月整页在上，12 月折起来，2 月没有比赛就不写那一行）、不到十场的联赛、没有一边倒的月份。
3. 更新 #631 的测试（假的 GitHub）：手写的那一段留着；一样就不写；记号少一个、多一对、反了都不写；标题不对不写；GitHub 报错时日报照样算成功；太长时先丢最早的月。
4. `pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

### 乙、合并前（核对窗口）

1. 每天的预测逐字节一样；记分板别的文件逐字节一样，只多一个新文件。
2. 同一份存档出的日报，只多范围二第 4 条那一行。
3. 记分板那一步多用几秒，照实写。

### 丙、合并以后（Claude）

- 头一班跑完：#631 是机器人更新的，手写那一段还在，数和 `monthly.json` 对得上。回执。
- 02-01 看换月：1 月整页在上，11 月、12 月折起来。

## 以后要补

- 每个联赛连着几个月的走势，攒够三个月再加。
- 每周一给 ChatGPT、Gemini 查的那一份，直接指到这一页，不再另列一遍数。

## 附一：参考脚本（写 #631 用的就是它）

`games.json` 一行一场，字段写在脚本开头；照「一」那张表从存档里取的两个小脚本在试做脚本分支 `trial-scripts/T285/`。`review.py` SHA-256 `fb682002e29d288058cb1b5bbf43280abc551b4105d4dc09317db7bfa5c60a21`。

````python
"""每月复盘那一页的参考脚本。用法：review.py <games.json> <monthly.json> <经理写的话.md> <出口.md>
games.json 一行一场（挑法和每月战绩表一样）：month, kick(北京 月-日 时:分), league, home, away, hg, ag, actual, pick, p, P{h,d,a},
fav, fp(赔率给热门的把握), qp(赔率给我们首选的把握), hit, fhit, half, o_half, hf, o_hf, score, o_score, five, goals, o_goals；没有的写 null。"""
import json, sys
from collections import defaultdict

SIDE = {"h": "主胜", "d": "平", "a": "客胜"}
KINDS = (("胜平负", "hit", "fhit"), ("上半场胜平负", "half", "o_half"), ("半全场", "hf", "o_hf"), ("比分", "score", "o_score"), ("总进球", "goals", "o_goals"))
COLUMNS = ("hit", "half", "hf", "score", "goals", "fhit")
START, END = "<!-- zucai-review-note:start -->", "<!-- zucai-review-note:end -->"
cn = lambda month: f"{int(month[5:])} 月"
share = lambda a, b: f"{100 * a / b:.0f}%"


def known(rows, key):
    return [r[key] for r in rows if r.get(key) is not None]


def rate(rows, key, count=True):
    v = known(rows, key)
    return "—" if not v else share(sum(v), len(v)) + (f"（{len(v)} 场中 {sum(v)}）" if count else "")


def favourites(rows):
    hot = [r for r in rows if r["fp"] and r["fp"] > 0.5]
    cold = [r for r in hot if not r["fhit"]]
    return hot, cold


def doubted(rows):
    v = [r for r in favourites(rows)[0] if r["fp"] - r["P"][r["fav"]] >= 0.1]
    return len(v), sum(not r["fhit"] for r in v), sum(1 - r["fp"] for r in v)


def table(columns, rows):
    return ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns), *("| " + " | ".join(map(str, r)) + " |" for r in rows), ""]


def month_page(month, rows, before, last, record):
    """一个月整页。before 是上个月的比赛，没有就空着。"""
    now, old = cn(month), cn(last)
    hot, cold = favourites(rows)
    hot0, cold0 = favourites(before)
    priced = [r for r in rows if r["fav"]]
    got = [r for r in cold if r["hit"]]
    out = [f"## {month[:4]} 年 {now}", ""]
    out += [f"**一句话**：报了 {len(rows)} 场，胜平负猜中 {sum(known(rows, 'hit'))} 场，命中率 **{rate(rows, 'hit', False)}**" + (f"（{old} {rate(before, 'hit', False)}）" if before else "")
            + f"。同样的 {len(priced)} 场里，我们中 {sum(r['hit'] for r in priced)} 场，赔率最看好的中 {sum(r['fhit'] for r in priced)} 场。爆冷 {len(cold)} 场，我们只猜中 {len(got)} 场。", ""]
    out += ["### 一、每种玩法猜中多少", ""]
    body = [(name, "**" + rate(rows, key, False) + "**" + rate(rows, key)[len(rate(rows, key, False)):], *([rate(before, key)] if before else []), rate(rows, odds)) for name, key, odds in KINDS]
    body.append(("比分，前五个里有", rate(rows, "five"), *([rate(before, "five")] if before else []), "—"))
    out += table(("玩法", now, *([old] if before else []), f"赔率最看好的（{now}）"), body)
    if len(known(rows, "hf")) < len(rows):
        out += [f"上半场、半全场只有 {len(known(rows, 'hf'))} 场报了，别的场那时候还没开始报，或者没有半场比分。", ""]
    out += ["### 二、爆冷", "", "赔率觉得一个队有一半以上的机会赢，结果没赢，就算爆冷（和大考「抓冷门」一个算法）。", ""]
    if hot:
        out.append(f"- 这样的比赛 {len(hot)} 场，冷了 {len(cold)} 场，**爆冷率 {share(len(cold), len(hot))}**" + (f"（{old} {len(hot0)} 场冷 {len(cold0)} 场，{share(len(cold0), len(hot0))}）" if hot0 else "") + f"。照赔率自己算，该冷 {sum(1 - r['fp'] for r in hot):.0f} 场。")
        out.append(f"- {len(cold)} 场里，打平 {sum(r['actual'] == 'd' for r in cold)} 场，热门直接输掉 {sum(r['actual'] != 'd' for r in cold)} 场。")
        out.append(f"- **我们猜中 {len(got)} 场**" + ("：" + "；".join(f"{r['home']} {r['hg']}:{r['ag']} {r['away']}（我们报{SIDE[r['pick']]}）" for r in got) if got else "") + f"。{len(hot)} 场里有 {sum(r['pick'] == r['fav'] for r in hot)} 场，我们选的就是那个热门。")
        a, b = doubted(rows), doubted(before)
        line = f"- 我们比赔率少给热门十个点以上的，有 {a[0]} 场，冷了 {a[1]} 场，赔率自己算该冷 {a[2]:.0f} 场。"
        if b[0]:
            line += f"{old}是 {b[0]} 场冷 {b[1]} 场，该冷 {b[2]:.0f} 场。两个月合起来 {a[0] + b[0]} 场冷 {a[1] + b[1]} 场，该冷 {a[2] + b[2]:.0f} 场。"
        out += [line, "", "冷得最厉害的十场：", ""]
        worst = sorted(cold, key=lambda r: (-r["fp"], r["kick"], r["home"]))[:10]
        out += table(("日期", "赛事", "比赛", "赔率给热门", "我们给热门"), [(r["kick"][:5], r["league"], f"{r['home']} {r['hg']}:{r['ag']} {r['away']}", f"{SIDE[r['fav']]} {100 * r['fp']:.0f}%", f"{100 * r['P'][r['fav']]:.0f}%") for r in worst])
    else:
        out += ["这个月没有这样的比赛。", ""]
    leagues, earlier = defaultdict(list), defaultdict(list)
    for r in rows: leagues[r["league"]].append(r)
    for r in before: earlier[r["league"]].append(r)
    ordered = sorted(leagues.items(), key=lambda x: (-len(x[1]), x[0]))
    big, small = [x for x in ordered if len(x[1]) >= 10], [x for x in ordered if len(x[1]) < 10]
    names = ("胜平负", "上半场", "半全场", "比分", "总进球", "赔率的胜平负")
    out += ["### 三、每个联赛", ""]
    if big:
        lines = []
        for league, v in big:
            first = f"**{rate(v, 'hit', False)}**" + (f"（{old} {rate(earlier[league], 'hit', False)}）" if len(earlier[league]) >= 10 else "")
            lines.append((league, len(v), first, *(rate(v, k, False) for k in COLUMNS[1:])))
        out += table(("联赛", "场数", *names), lines)
    if small:
        few = lambda v: f"{sum(v)}/{len(v)}" if v else "—"
        out += ["不到 10 场的，场次太少看不出什么，只写中了几场（中／报）：", ""] + table(("联赛", *names), [(league, *(few(known(v, k)) for k in COLUMNS)) for league, v in small])
    drawn, called = sum(r["actual"] == "d" for r in rows), [r for r in rows if r["pick"] == "d"]
    wrong = [r for r in rows if not r["hit"]]
    out += ["### 四、平局", "", f"- 打平 {drawn} 场，占 {share(drawn, len(rows))}。我们报平 {len(called)} 场，中 {sum(r['hit'] for r in called)} 场。", f"- 猜错的 {len(wrong)} 场里，有 {sum(r['actual'] == 'd' for r in wrong)} 场是打平没报出来的。", ""]
    out += ["### 五、越有把握，是不是越准", ""]
    bands = ((0.6, 2, "六成以上"), (0.5, 0.6, "五成到六成"), (0.4, 0.5, "四成到五成"), (0, 0.4, "不到四成"))
    groups = [(name, [r for r in rows if low <= r["p"] < high]) for low, high, name in bands]
    out += table(("我们的把握", "场数", "照把握该中", "真中", "命中率"), [(name, len(v), f"{sum(r['p'] for r in v):.0f}", sum(r["hit"] for r in v), rate(v, "hit", False)) for name, v in groups])
    split = [r for r in priced if r["fav"] != r["pick"]]
    ours, theirs = sum(r["hit"] for r in split), sum(r["fhit"] for r in split)
    far = [r for r in priced if r["p"] - r["qp"] >= 0.1]
    out += ["### 六、和赔率看法不一样的时候", "", f"- 两边看好的不一样，有 {len(split)} 场：我们对 {ours} 场，赔率对 {theirs} 场，都没对 {len(split) - ours - theirs} 场。"]
    out += [f"- 我们比赔率高出十个点以上的 {len(far)} 场：我们自己说该中 {sum(r['p'] for r in far):.0f} 场，赔率说该中 {sum(r['qp'] for r in far):.0f} 场，真中 {sum(r['hit'] for r in far)} 场。", ""]
    out += ["### 七、纸上记账（没有真的买）", ""]
    picks, sfc = record.get("picks") or {}, record.get("sfc")
    out.append(f"- 单关挑了 {picks['single']['count']} 次、中 {picks['single']['wins']} 次；二串一挑了 {picks['double']['count']} 次、中 {picks['double']['wins']} 次。" if picks else "- 单关、二串一：那时候还没开始记。")
    if sfc:
        best = f"，最多对 {sfc['sfc']['best']} 场" if "best" in sfc["sfc"] else ""
        out.append(f"- 十四场 {sfc['sfc']['count']} 期{best}，中 {sfc['sfc']['wins']} 期。任九 {sfc['nine']['count']} 期，中 {sfc['nine']['wins']} 期。")
    return out + ["", f"每一场的明细：[{month}](https://github.com/qw5563680/FOOTBALL/blob/data/football-feeds/scoreboard/monthly/{month}.md)", ""]


def page(games, monthly, note, at, current):
    """current 是现在的北京月份。最近一个过完的月整页放最上面，更早的折起来，这个月只写一行。"""
    months = defaultdict(list)
    for g in games: months[g["month"]].append(g)
    done = sorted((m for m in months if m < current), reverse=True)
    hot, cold = favourites(games)
    priced = [g for g in games if g["fav"]]
    first = min(months)
    out = ["# 每月复盘（给所有者看）", "", f"每个月一份，最新的在最上面。只数竞彩卖的比赛，每一场用开球前最后报的那一版。只对照，不下注。数到北京时间 {at}。", ""]
    out += [f"**从 {first[:4]} 年 {cn(first)}到现在合起来**", ""]
    out += [f"1. **冷门**：赔率一边倒的 {len(hot)} 场，冷了 {len(cold)} 场，我们猜中 {sum(g['hit'] for g in cold)} 场；{sum(g['pick'] == g['fav'] for g in hot)} 场我们选的就是那个热门。"]
    called = [g for g in games if g["pick"] == "d"]
    out += [f"2. **平局**：打平 {sum(g['actual'] == 'd' for g in games)} 场，我们报过 {len(called)} 场平，中 {sum(g['hit'] for g in called)} 场。"]
    out += [f"3. **和赔率比**：同样的 {len(priced)} 场，我们中 {sum(g['hit'] for g in priced)} 场，赔率最看好的中 {sum(g['fhit'] for g in priced)} 场。", "", START, note.strip(), END, ""]
    if rows := months.get(current):
        _, bad = favourites(rows)
        out += [f"**{cn(current)}到现在**：报了 {len(rows)} 场，胜平负中 {sum(g['hit'] for g in rows)} 场（{rate(rows, 'hit', False)}），爆冷 {len(bad)} 场、猜中 {sum(g['hit'] for g in bad)} 场。", ""]
    for i, month in enumerate(done):
        last = f"{int(month[:4]) - 1}-12" if month.endswith("-01") else f"{month[:5]}{int(month[5:]) - 1:02d}"
        text = month_page(month, months[month], months.get(last, []), last, monthly["months"][month])
        out += text if not i else ["<details>", f"<summary>{month[:4]} 年 {cn(month)}，点开看</summary>", "", *text[2:], "</details>", ""]
    return "\n".join(out).rstrip() + "\n"


if __name__ == "__main__":
    from datetime import datetime, timedelta
    read = lambda p: open(p, encoding="utf-8").read()
    games, monthly = json.loads(read(sys.argv[1])), json.loads(read(sys.argv[2]))
    at = datetime.fromisoformat(monthly["as_of_utc"]) + timedelta(hours=8)
    text = page(games, monthly, read(sys.argv[3]), f"{at:%Y-%m-%d %H:%M}", f"{at:%Y-%m}")
    open(sys.argv[4], "w", encoding="utf-8").write(text); print(len(text))
````
