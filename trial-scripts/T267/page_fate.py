"""12-09 那趟真页面里往后 4～14 天的比赛，和今天存档里的比：开球时间变没变、和竞彩那一行连上没有。用法：page_fate.py <附件.zip> <仓库> <今天的数据提交>"""
import collections, datetime as dt, json, subprocess, sys, zipfile
z = zipfile.ZipFile(sys.argv[1]); repo, sha = sys.argv[2:4]; t = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
def rows(name):
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/{name}.jsonl"], stdout=subprocess.PIPE)
    for x in p.stdout:
        r = json.loads(x)
        if isinstance(r, list): yield r
M = {r[0]: r for r in rows("matches")}; done = {r[0] for r in rows("results")}; links = collections.defaultdict(set)
for r in rows("result_source_links"):
    s = [x for x in r if isinstance(x, str) and x in M]
    for a in s:
        for b in s:
            if a != b: links[a].add(b)
for r in M.values():
    if r[10] in M: links[r[0]].add(r[10]); links[r[10]].add(r[0])
C, odd, jc_gap = collections.Counter(), [], collections.Counter()
for n in z.namelist():
    if "football-data-org" not in n or n.endswith(".meta.json"): continue
    at = t(json.loads(z.read(n + ".meta.json"))["fetched_at_utc"])
    for g in json.loads(z.read(n))["matches"]:
        k = t(g["utcDate"]); day = (k.date() - at.date()).days
        if day < 4: continue
        r = M.get(f"fdorg:{g['id']}"); C["一共"] += 1
        if r is None: C["今天库里没有"] += 1; odd.append((g["id"], g["competition"]["code"], g["utcDate"], g["homeTeam"]["name"], g["awayTeam"]["name"])); continue
        gap = (t(r[5]) - k).total_seconds() / 3600; C["开球没变" if not gap else "开球变了"] += 1
        if gap: odd.append((r[0], r[2], g["utcDate"], r[5][:16], r[7]))
        jc = [x for x in links[r[0]] if x.startswith("jc:")]; C["连着竞彩那一行" if jc else "竞彩没卖、单独一行"] += 1
        if not jc and r[0] not in done: C["  单独一行又没比分"] += 1; odd.append(("没比分", r[0], r[2], r[5][:16], r[7]))
        for x in jc: jc_gap[round((t(M[x][5]) - t(r[5])).total_seconds() / 60)] += 1; C["竞彩那一行有比分"] += x in done
print(dict(C)); print("竞彩和它差几分钟", dict(jc_gap)); [print("  ", o) for o in odd[:20]]
