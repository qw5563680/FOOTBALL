"""第 28 件查清后的 #228 评论正文：数都由程序填。用法：mkcomment.py <pair.json> <need.json> <输出 md>"""
import collections, json, sys
d = json.load(open(sys.argv[1], encoding="utf-8")); n = json.load(open(sys.argv[2], encoding="utf-8")); els = json.load(open(sys.argv[4], encoding="utf-8"))
tot = len(d); ns = sum(x["status"] == "NS" for x in d)
r_s = sum(x["reason"].startswith("jc") for x in d); r_h = tot - r_s
like = [x for x in d if len(x["same"]) == 1]; like_ns = sum(x["status"] == "NS" for x in like)
allc = {c[0]: c for x in d for c in x["cands"]}
linked = sum(1 for c in allc.values() if c[5])
uniq = n["uniq"]; multi = n["multi"]; none = n["none"]
u_ns = sum(r["status"] == "NS" for r in uniq)
ok = [r for r in uniq if all(k != "都没有" for k in r["kinds"])]
need = [r for r in uniq if any(k == "都没有" for k in r["kinds"])]
by = {x["id"]: x for x in d}
crash = sum(1 for r in ok if any((s["t209"] or [["", ""]])[0][0].startswith("② 撞车没过") and not s["bound"] for s in by[r["api"]]["sides"]))
def other(lg, tid): return els[f"{lg}:{tid}"]["alias"]
need_new = [r for r in need if any(not s["bound"] and not s["t209"] and not other(r["league"], s["id"]) for s in by[r["api"]]["sides"])]
need_else = [r for r in need if r not in need_new]
teams_need = {}
for r in need_new:
    for s in by[r["api"]]["sides"]:
        if not s["bound"] and not s["t209"] and not other(r["league"], s["id"]): teams_need[(r["league"], s["id"])] = s["name"]
else_teams = sorted({(k.split(":")[0], v["name"], v["alias"][0][0], v["alias"][0][1]) for k, v in els.items() if v["alias"]})
all_teams = {}
for x in d:
    for s in x["sides"]:
        all_teams[(x["league"], s["id"])] = "已有对照" if s["bound"] else "试算名单里" if s["t209"] else "都没有"
at = collections.Counter(all_teams.values())
sec = collections.Counter()
seen = set()
for x in d:
    for s in x["sides"]:
        k = (x["league"], s["id"])
        if k in seen or s["bound"] or not s["t209"]: continue
        seen.add(k); sec[s["t209"][0][0][:1] + ("撞车没过" if "撞车没过" in s["t209"][0][0] else "")] += 1
def cnt(c): return "、".join(f"{k} {v}" for k, v in c.most_common())
L = []
L.append("**第 28 件查清了：竞彩窗口挡在库外的接口比赛，归第 4 件的只有一小部分**（Claude 12-23 断网数，只读；数据分支 `0e54b370`，主干 `18974cf1`；已验证）")
L.append("")
L.append("怎么数的：重试清单 `state/audit/apif_identity_retry_targets.csv` 里结果是「挡下」、原因是「jc 候选身份不全、主客冲突或存在重复比赛」或「球队未绑定，三小时竞彩窗口暂缓入库」的行。两队的接口编号从清单指的 11 份赛季页原件里取（`state/catalogue/…`）。每场对着的竞彩比赛从 `apif_suspected_duplicates.csv`、`apif_held_unbound.csv` 取。")
L.append("")
L.append(f"1. **一共 {tot} 场，不是 153 场。** 两种原因各 {r_s}、{r_h} 场。存下的那一页里已经踢完的 {tot - ns} 场，当时还没踢的 {ns} 场（{cnt(collections.Counter(x['league'] + ' ' + x['kickoff'][5:10] for x in d if x['status'] == 'NS'))}，现在都过了开球日）。12-22 晚写的 153 场少了 {tot - 153} 场；当时是怎么少数的没查清，以这次为准。")
L.append("2. **为什么挡。** 同一个赛事里，开球前后 3 小时内有一场竞彩比赛，接口这一场的两支队又还没认出来，程序分不清它是不是竞彩那一场，就整场不入库（`sources/apif_ingest.py` 第 408 行那一条）。所以一场竞彩比赛会连带挡住同一时段的好几场。")
L.append(f"3. **{tot} 场背后是 {len(allc)} 场竞彩比赛**（其中 {len(allc) - linked} 场到现在没连上接口）。拿「同开球、同比分」对了一遍：")
L.append(f"   - {len(uniq)} 场竞彩比赛正好对上一场接口比赛（其中 {u_ns} 场当时还没踢，只对了开球）。")
L.append(f"   - {len(multi)} 场对上不止一场，要看队名才分得清：" + "、".join(f"`{m}`（{allc[m][2]} 对 {allc[m][3]}，{len(v)} 场）" for m, v in multi.items()) + "。")
L.append(f"   - {len(none)} 场没对上：" + "、".join(f"`{m}`（{allc[m][2]} 对 {allc[m][3]}，{allc[m][1][:10]}，{'已取消' if allc[m][4] == 'cancelled' else '已踢完'}）" for m in none) + "。")
L.append(f"   - 按接口比赛算：和某一场竞彩比赛同开球、同比分的 {len(like)} 场（踢完 {len(like) - like_ns}、当时没踢 {like_ns}；真是那一场的最多 {len(uniq) + len(multi)} 场），其余 {tot - len(like)} 场只是同一时段的别的比赛。")
L.append(f"4. **归第 4 件（T209-2）的：{len(ok)} 场。** 正好对上的 {len(uniq)} 场里，两支队都已有对照、或者在 T209 试算名单（`docs/tasks/T209-trial/groups-48h.txt`）里的，只有这些（{cnt(collections.Counter(r['league'] for r in ok))}）；试算认成的队和竞彩那场的两支队名字都一样。其中 {crash} 场各有一支队在「② 撞车没过」那 11 组里，要人看。")
L.append(f"5. **第 4 件的规矩认得、试算名单里却没有的：{len(need_else)} 场。** 这 {len(need_else)} 场各有一支队，同一个接口编号在别的联赛有生效对照。全部 {tot} 场里这样的队有 {len(else_teams)} 支（" + "、".join(f"{a}的 {b}〔{c}里是{e}〕" for a, b, c, e in else_teams) + f"）。试算只看库里已有的行，被这道关挡在库外的它看不见；写 T209-2 时要把挡在库外的也算进去。")
L.append(f"6. **要新备队名证据的：{len(need_new)} 场、{len(teams_need)} 支队**（{cnt(collections.Counter(k[0] for k in teams_need))}）。这些队的接口编号在哪个赛事都没有生效对照，第 4 件的规矩认不出来。")
L.append(f"7. 全部 {tot} 场一共涉及 {len(all_teams)} 个「赛事＋接口队号」：已有对照 {at['已有对照']}、T209 试算名单里 {at['试算名单里']}（② 过了撞车 {sec['②']}、① 同国联赛 {sec['①']}、② 撞车没过 {sec['②撞车没过']}）、这个赛事里都没有 {at['都没有']}（其中 {len(else_teams)} 个在别的联赛有生效对照，{at['都没有'] - len(else_teams)} 个哪儿都没有）。")
L.append("8. 读程序推的，没跑过：竞彩那一场的两支队认出来以后，同一时段别的比赛就不再被它挡。放出来以后这些比赛的队怎么记，没核实。")
L.append("")
L.append("| 赛事 | 挡下 | 和竞彩比赛同开球同比分 | 只是同一时段 | 背后的竞彩比赛 |")
L.append("| --- | ---: | ---: | ---: | ---: |")
lg_jc = collections.defaultdict(set)
for x in d:
    for c in x["cands"]: lg_jc[x["league"]].add(c[0])
for lg, v in collections.Counter(x["league"] for x in d).most_common():
    a = sum(1 for x in like if x["league"] == lg)
    L.append(f"| {lg} | {v} | {a} | {v - a} | {len(lg_jc[lg])} |")
L.append(f"| 合计 | {tot} | {len(like)} | {tot - len(like)} | {len(allc)} |")
L.append("")
L.append("（一场竞彩比赛只算在一个赛事里；" + ("各赛事相加等于合计。" if sum(len(v) for v in lg_jc.values()) == len(allc) else "各赛事相加和合计不等。") + "）")
L.append("")
L.append("下一步：Claude 给这 " + str(len(teams_need)) + " 支队备队名证据（每支队列出是哪一场、两边的开球和比分），那 " + str(len(multi)) + " 场对上不止一场的逐场看队名；讲给所有者、所有者批了才提交。法国杯、欧协联当时没踢的那些，等重试用上新的一页再对比分。")
L.append("")
L.append("<details><summary>要新备证据的 " + str(len(need_new)) + " 场（竞彩比赛｜接口比赛｜两队在这个赛事里的情况）</summary>")
L.append("")
for r in sorted(need_new, key=lambda r: (r["league"], r["kickoff"])):
    sc = "当时没踢" if r["status"] == "NS" else f"{r['score'][0]}:{r['score'][1]}"
    L.append(f"- {r['league']} {r['kickoff'][:10]} `{r['jc']}` {r['jc_home']} 对 {r['jc_away']}｜接口 {r['api']} {r['api_home']} 对 {r['api_away']}，{sc}｜{r['kinds'][0]}、{r['kinds'][1]}")
L.append("")
L.append("</details>")
open(sys.argv[3], "w", encoding="utf-8").write("\n".join(L) + "\n")
print("字数", len("\n".join(L)), "ok")
