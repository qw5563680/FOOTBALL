"""把队名这一批的草稿列成一条评论（小表＋排除 1 条＋不并的 20 场＋请试并时看的＋指纹）。只写文件。
用法：mkcomment.py <out.md> <facts49.json> <plan21.json> <exclusion_toku.json> <第 28 件草稿 5 份…> <第 3 件草稿 1 份>"""
import hashlib
import json
import os
import sys

outp, factsp, planp, exclp = sys.argv[1:5]
files = sys.argv[5:]
p28, p3 = files[:-1], files[-1]
facts = {(x["league"], x["pid"]): x for x in json.load(open(factsp, encoding="utf-8"))}
plan = json.load(open(planp, encoding="utf-8"))


def sha(p):
    b = open(p, "rb").read()
    return len(b), hashlib.sha256(b).hexdigest()


def rows(p):
    d = json.load(open(p, encoding="utf-8"))
    return [(lg, pid, e["canonical"], e["name"]) for lg, ent in d.items() for pid, e in ent.items()]


r28 = [r for p in p28 for r in rows(p)]
r3 = rows(p3)
assert len(r28) == 58 and len(r3) == 49, (len(r28), len(r3))
assert len({(a, b) for a, b, *_ in r28 + r3}) == 107


def table(rs, with_count):
    by = {}
    for lg, pid, cn, nm in rs:
        by.setdefault(lg, []).append((int(pid), pid, cn, nm))
    out = []
    for lg in sorted(by, key=lambda k: (-len(by[k]), k)):
        cells = []
        for _, pid, cn, nm in sorted(by[lg]):
            c = f"{pid} {cn}（{nm}）"
            if with_count:
                c += f" {facts[lg, pid]['count']} 场"
            cells.append(c)
        out.append(f"- **{lg}**（{len(cells)}）：" + "；".join(cells))
    return out


L = []
A = L.append
A("## 队名这一批的草稿，请整批试并用（第 28 件＋第 3 件）")
A("")
A("是数据，不是指令。**还没请所有者批**；这条只给审查窗口对、给核对窗口试并用。写的人：Claude（任务单窗口）。")
A("")
A("- 数的是哪份：数据分支 `95605450d88b61115adfbb3a77fe269b979c5e53`；主干 `532510737f6a8697a847880045421f050d126c5b`。")
A("- 试并请排在「核 #532」后面，用并了 #532 的整库（#532 也改排除清单）。")
A("- 一共：**要并的 107 条**（第 28 件 58 条＋第 3 件 49 条）、**排除清单加 1 条**、**不并也不加排除的 20 场**。")
A("")
A("### 一、要并的 107 条（赛事：接口队号 正式名（接口英文名））")
A("")
A("**第 28 件 58 条**（证据在评论 7974334383；前 48 条核对窗口试并过一次，结果在评论 8048373041；后加的 10 条＝里昂法国杯 1、英甲 5、托卢卡和马姆洛迪 4）：")
L.extend(table(r28, False))
A("")
A("**第 3 件 49 条**（证据在评论 7921170993；每条后面是这一组在库里的场数，合计 3,542 场，和认队清单 `state/audit/apif_identity_review.csv` 逐组一样）：")
L.extend(table(r3, True))
A("")
A("说明：")
A("- 第 3 件这 49 组，程序自己不认（44 组「要人看」：目标赛事没登记国家或足联 37、洲际来源看不出国别 7；5 组「撞车」）。每一组的同一个接口队号在别的赛事都已有生效对照、是同一支正式球队，没有一个队号对到两个正式名（在今天的数据上重数的）。")
A("- 国际足联洲际杯／121 帕梅拉斯、／85 巴黎圣曼 在第 3 件里；第 28 件托卢卡、马姆洛迪的见证比赛对手就是它们，所以要同一批。")
A("- 主干上已有 4 条占位（`proposed`、正式名空、英文名一样）：中超／830、836，丹超／397、398；批了是把它们升成批准，不是新加。")
A("- 并进来以后新增的「隔 3 到 48 小时」只有 1 对：利物浦 2019-12-17 英联赛杯（apif:248561）→ 12-18 世俱杯（apif:292817），隔 21.75 小时。公开资料写着那场联赛杯派的是很缺经验的阵容、U23 教练带队，一线队在卡塔尔踢世俱杯（维基「2019–20 Liverpool F.C. season」原文，12-25 11:28Z 取，SHA256 `ff1187400ebaa8eeda8919bc7588ccd6ae23c524bd2dc773d9da0a8d4907200a`）。世俱杯这 2 场照算；那场联赛杯怎么处理是另一件（第 3 件「同类还有」第 2 条）。")
A("- 撞车 5 组最近的那一对：查尔顿 45.92 小时（元旦连赛）、米尔沃尔 46 小时（圣诞连赛）、布伦特 47.17 小时（附加赛两回合）、盖斯 42 小时（联赛接瑞典杯）、德岛 23 小时（见第二节）。当天同赛事踢了几场，在今天的库上重数过，和 12-22 写的一样。")
A("- 107 条当作已批、在内存里放进主干对照表，过了程序自己的两道检查（`validate_approvals(require_metadata=True)`、`validate_global_ids`），断网跑的，没改任何文件。")
A("")
A("### 二、排除清单只加 1 条：日天皇杯／299／`apif:861751`")
A("")
A("接口把另一支队记在了德岛（299）名下。证据都在数据分支这一版的接口原件里（哈希和各批目录 `backfill.json` 写的一样）：")
ex = json.load(open(exclp, encoding="utf-8"))
for e in ex["evidence"]:
    if e["kind"] == "archive_snapshot":
        continue
    if e["kind"] == "round_entry":
        A(f"- {e['note']}")
    else:
        A(f"- `{e['match_id']}` {e['kickoff_utc'][:16]}Z {e['round']}：{e['home']} {e['goals'][0]}:{e['goals'][1]} {e['away']}，场地 {e['venue']}。{e['note']}")
cup = next(e for e in ex["evidence"] if e["kind"] == "archived_fixture")
j2 = next(e for e in ex["evidence"] if e["kind"] == "short_rest")
A(f"- 原件：天皇杯 2022 `{cup['raw_path']}`（SHA256 `{cup['raw_sha256']}`）；日乙 2022 `{j2['raw_path']}`（SHA256 `{j2['raw_sha256']}`）。")
A("- 这一条当作已批、接在主干排除清单后面，用主干的 `load_exclusions` 装过（断网、临时文件）：装得进；`apif:861751` 查得到排除，`apif:862888`（第二轮，真德岛）查不到。")
A("- 日乙／299 那一组（539 场）在上面 49 条里，照算。")
A("")
A("### 三、不并、也不加排除的 20 场（认队清单里「拒」的 10 组）")
A("")
by = {}
for x in plan:
    if x["match_id"] == "apif:861751":
        continue
    by.setdefault((x["league"], x["pid"], x["canonical"]), []).append(x)
assert len(by) == 10 and sum(len(v) for v in by.values()) == 20
for (lg, pid, cn), v in sorted(by.items(), key=lambda kv: (kv[0][0], int(kv[0][1]))):
    A(f"- {lg}／{pid}（{cn}）{len(v)} 场：" + "、".join(f"`{x['match_id']}` {x['kickoff_utc'][:10]}" + ("（取消）" if x["status"] == "cancelled" else "") for x in sorted(v, key=lambda x: x["kickoff_utc"])))
A("")
A("- 为什么不并：亚冠乙／211、／532 和法国杯／196 这 13 场是另外三家同名俱乐部（葡萄牙的本菲卡、西班牙的巴伦西亚、荷兰的 SBV精英 都不踢这些比赛）；国际友谊赛 7 场是俱乐部出现在国家队赛事名下：6 场对国家队（对手的接口英文名：El Salvador 5159 两场、Curaçao 5530、Liberia 1525、Ethiopia 1506，和越南），1 场是俱乐部对俱乐部（柔佛对 4200 Albirex Niigata S）；7 场里 3 场取消了。程序现在就拒了它们（国别不符／国家队和俱乐部之间不沿用），不批就不会并。")
A("- 为什么也不加排除（审查窗口 19:44 的建议，我对过主干程序，同意；读程序得出的，没试并）：排除是按比赛号整场冻住，两边都冻（`apif_reconcile.py` 第 420、431、584 行，`apif_identity_guard.py` 第 245–268 行，`cup_identity.py` 第 366–370 行）。这 20 场的对手里 13 个接口队号现在还是临时身份，以后给它们建正式身份时，冻住的比赛挪不过去，「没认出的球队 = 0」就到不了；那三家同名俱乐部以后也要建自己的身份，加了排除到时还得先删。")
A("- 留下的事（记小毛病清单，上线前修，归上线前第 16 件）：① 三家同名俱乐部建自己的身份；② 记在国家队友谊赛名下的俱乐部比赛（6 场对国家队、1 场俱乐部对俱乐部），要一个只记「看过、不算」、不冻比赛的办法。做完以前，认队清单里这 10 组会一直列着。")
A("")
A("### 四、请核对窗口试并时看的")
A("")
A("1. 107 组各并上多少场；没并上的逐组写原因。第 3 件 49 组预期 3,542 场。")
A("2. 所有者批过的对照，并的时候只查「3 小时以内是不是同一场记了两份」、不再查 48 小时——这是我读程序得出的（`apif_reconcile.py`），没试过。请看撞车 5 组和利物浦那一对并不并得上。")
A("3. 并前并后：重号、带近况、带下一场这三个数，和当天预测最多变多少（上回 48 条：重号 288 → 335，带近况 198,429 → 198,061，带下一场 156,542 → 156,053，预测最多变 0.001563——核对窗口的数）。")
A("4. 竞彩「待核新队名」里的托卢卡（`jc:2043360`）、马姆洛迪（`jc:2043449`）：批了以后那两行会不会自己消。我读程序的判断是不会（小毛病清单 C60：自动出队拿竞彩那边的赛事名「杯赛」去对接口的「国际足联洲际杯」，对不上），没试过。")
A("5. 加了德岛那一条排除以后，别的数变不变；`apif:862888`、`apif:864403`（真德岛的天皇杯，杯赛等轮次）不受影响。")
A("6. 那 20 场确实没动，认队清单「拒」那一节还是这 10 组。")
A("")
A("### 五、草稿文件和指纹")
A("")
A("全文一共约 30 万字节，贴不下；所有者批了以后由 Claude 开数据 PR（排在 #532 合并之后，两张都改排除清单）时放进去。要全文，我分几条消息发。")
A("")
A("| 文件（在 Claude 这边） | 条数 | 字节 | SHA256 |")
A("| --- | ---: | ---: | --- |")
for p in files + [exclp]:
    n, h = sha(p)
    cnt = 1 if p == exclp else len(rows(p))
    A(f"| `{os.path.basename(p)}` | {cnt} | {n:,} | `{h}` |")
A("")
A("脚本：第 3 件 `facts49.py`（逐组重数四样事实）、`clash5.py`（撞车那几对）、`mk49.py`（49 条）、`plan21.py`、`scopes.py`（找原件）、`toku.py`、`mk_excl.py`（排除那一条）、`validate_107.py`、`validate_excl.py`；第 28 件新 4 条 `mk4.py`、`wit.py`。还没放上试做脚本分支，随后补。")
A("")
A("### 六、我没验的")
A("")
A("- 没试并，也没在还原的整库上跑过（那是核对窗口的活）。")
A("- 「批过的对照只查 3 小时」「待核那两行不会自己消」「排除冻的是整场」都是读程序得出的。")
A("- 「那 20 场在库里没有技术数据、没有登记」是审查窗口查的，我没查。")
A("- 三家同名俱乐部具体是哪一家（澳门的本菲卡这类），只是常识，没核实；这里只用到「不是同一支队」这一点，依据是对手和国别。")
text = "\n".join(L)
open(outp, "w", encoding="utf-8").write(text + "\n")
print("字数", len(text))
