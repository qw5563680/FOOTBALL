"""重试名单上「挡下」的行，对着同一版数据分支的比赛表看：库里有没有这一行、有没有比分、两队是不是临时身份、连没连上竞彩那一场。只读。
用法：held_state.py <重试名单 csv> <matches.jsonl> <results.jsonl> <result_source_links.jsonl> <teams.jsonl>"""
import collections, csv, json, sys
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")))
ms = {}
for l in open(sys.argv[2], encoding="utf-8"):
    m = json.loads(l); ms[m[0]] = m
res = {json.loads(l)[0] for l in open(sys.argv[3], encoding="utf-8")}
links = collections.defaultdict(set)
for l in open(sys.argv[4], encoding="utf-8"):
    r = json.loads(l); links[r[0]].add(r[1]); links[r[1]].add(r[0])
names = {}
for l in open(sys.argv[5], encoding="utf-8"):
    t = json.loads(l); names[t[0]] = t[1]
held = [r for r in rows if r["outcome"] == "挡下"]
def kind(s):
    if "竞彩窗口" in s or s.startswith("jc 候选身份不全"): return "①竞彩窗口那道关"
    for k, v in (("已有生效的球队ID关联，新别名未获核准", "②杯赛新别名未获核准"), ("fd 多来源赛果关系", "③fd 多来源冲突"), ("jc 多来源赛果关系", "⑥jc 多来源冲突"), ("既有比赛的来源、联赛或主客身份冲突", "⑤既有比赛冲突")):
        if s.startswith(k): return v
    return "④已有独立球队身份" if "已有独立球队身份" in s else "其他"
tab = collections.defaultdict(collections.Counter); lg = collections.defaultdict(collections.Counter)
for r in held:
    k = "apif:" + r["provider_match_id"]; m = ms.get(k)
    if m is None: s = "库里没有这一行"
    else:
        linked = bool(links.get(k)) or bool(m[10]) or any(x[10] == k for x in ())
        s = "库里有一行，" + ("有比分" if k in res else "没比分") + ("，连着竞彩" if any(str(x).startswith("jc:") for x in links.get(k, ())) or str(m[10] or "").startswith("jc:") else "")
    tab[kind(r["reason"])][s] += 1; lg[(kind(r["reason"]), s.split("，")[0])][r["league"]] += 1
print("挡下", len(held))
for k in sorted(tab): print(k, sum(tab[k].values()), dict(tab[k]))
for k in sorted(lg):
    if k[0].startswith("①"): print("  ", k, lg[k].most_common())
print("ok")
