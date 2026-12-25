"""第 28 件队名证据的 #228 评论。用法：mkcomment2.py <checked.json> <owner_list.md> <entries_draft.json> <输出 md>"""
import collections, hashlib, json, sys
c = json.load(open(sys.argv[1], encoding="utf-8")); lst = open(sys.argv[2], encoding="utf-8").read().rstrip("\n"); sha = hashlib.sha256(open(sys.argv[3], "rb").read()).hexdigest()
n = len(c); by = collections.Counter(x["league"] for x in c); strict0 = [x["jc_name"] for x in c if x["n_ok"] == 0]
allm = len({w["api"] for x in c for w in x["witness"]}); strictm = len({w["api"] for x in c for w in x["witness"] if w["all_ok"]})
L = []
L.append(f"**第 28 件：要批的队名证据备好了——{n} 支队**（Claude 12-23；数据分支 `0e54b370`，主干 `18974cf1`；断网、只读）")
L.append("")
L.append(f"1. **上午记的「44 支队、50 场」改成 {n} 支队、见证用到 {allm} 场比赛。** 多出来的 6 支：")
L.append("   - 1 支是我上午数错的：接口 1641131（2026-09-25 中国女对越南女）是加时赛，竞彩记的是 90 分钟的 0:0，我拿接口加时后的 1:0 去比，没对上。照常规时间比分比就对上了，多出「越南女」。同一种错别处有没有也查了：212 场被挡的比赛全部改用原件里的常规时间比分重比，比错的只有这一场（另有 5 场法国杯是被挡时还没踢、现在原件里踢完了，不是比错）。")
L.append("   - 5 支是把「对上不止一场」的 7 场竞彩比赛逐场看过以后多出来的：伯顿、米尔顿、克劳利、布罗姆利（英锦标赛）、南锡（法国杯）。7 场里 1 场早已接上，其余 6 场都定下了是哪一场接口比赛。")
L.append(f"2. **按赛事**：{'、'.join(f'{k} {v}' for k, v in by.most_common())}。")
L.append(f"3. **证据有多硬**：看比赛不看队名——同一赛事、开球同一分钟、主客同一边、常规时间比分一样，而且接口那边同开球同比分的只有这一场，算一场严的见证。{allm} 场比赛里严的 {strictm} 场；{n - len(strict0)} 支队至少有 1 场严的见证；{len(strict0)} 支（{'、'.join(strict0)}）只有靠排除或前后一致定下的见证，清单里逐场写了理由。一支接口球队对上两支项目队、一支项目队对上两支接口球队的，都是 0。")
L.append("4. **条目草稿 50 条**：程序自己的格式检查过了（当作已批放进主干的对照表，在内存里查的，没写任何文件）。草稿的 SHA256 `" + sha + "`（批之前还可能改）。")
L.append("5. **没试过的**：没跑试合并（归核对窗口）。亚运男足、亚运女足要用两种项目里以前没用过的类别；这些队在同一赛事里的老比赛（3,566 队次）并过来会不会撞车，都要试合并才知道。")
L.append("6. **接下来**：讲给所有者 → 所有者点头后核对窗口试合并 → 试过了请所有者批 → Claude 开数据 PR。脚本和数据到时一起交核对窗口。")
L.append("")
L.append("<details><summary>给所有者看的清单（50 支队，逐支写了见证）</summary>")
L.append("")
L.append(lst)
L.append("")
L.append("</details>")
s = "\n".join(L) + "\n"; assert "3566 队次" in lst
open(sys.argv[4], "w", encoding="utf-8").write(s); print("ok", len(s))
