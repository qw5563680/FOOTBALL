"""同一场竞彩比赛，一班一班重报，数字变多少；最后一次报离开球、离停售多久。只读，只看正式的 t148-v1。
用法：drift.py <仓库> <数据提交> <从哪天> <到哪天>"""
import collections, datetime as dt, json, statistics, subprocess, sys
repo, sha, lo, hi = sys.argv[1:5]
def out(*a): return subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True, text=True).stdout
t = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
got = collections.defaultdict(dict); gen = {}
for p in out("ls-tree", "-r", "--name-only", sha, "forecasts").splitlines():
    day, run, name = p.split("/")[1:4]
    if not lo <= day <= hi or name != "goal_pricing.json": continue
    d = json.loads(out("cat-file", "blob", f"{sha}:{p}"))
    a = d.get("absence_variant") or {}
    if a.get("model_version") != "t148-v1" or a.get("status") != "complete": continue
    when = t(d["generated_utc"])
    for r in a["predictions"]:
        pr = (r.get("probabilities") or {}).get("had")
        if pr and r["match_id"].startswith("jc:"): got[r["match_id"]][when] = (pr, t(r["kickoff_utc"]), r.get("absences"))
def close(k):  # 卖到几点（北京）：平日 22:00、周六周日 23:00
    b = k + dt.timedelta(hours=8); day = b.date() if b.hour >= 11 else b.date() - dt.timedelta(1)
    return dt.datetime.combine(day, dt.time(23 if day.weekday() >= 5 else 22), dt.timezone.utc) - dt.timedelta(hours=8)
lead, stale, step, whole, flip, flip2, n = [], [], [], [], 0, 0, 0
for m, x in got.items():
    k = next(iter(x.values()))[1]; seq = [w for w in sorted(x) if w < k]
    if not seq: continue
    n += 1; lead.append((k - seq[-1]).total_seconds() / 3600)
    end = min(k, close(k)); before = [w for w in seq if w < end]
    if before: stale.append((end - before[-1]).total_seconds() / 3600)
    top = lambda p: max("hda", key=lambda q: p[q]); gap = lambda a, b: max(abs(a[q] - b[q]) for q in "hda") * 100
    if len(seq) > 1:
        step.append(gap(x[seq[-1]][0], x[seq[-2]][0])); whole.append(gap(x[seq[-1]][0], x[seq[0]][0]))
        flip += top(x[seq[-1]][0]) != top(x[seq[0]][0])
q = lambda v, p: sorted(v)[min(len(v) - 1, int(len(v) * p))]
print("比赛", n, "报过两次以上的", len(step))
print("最后一次报离开球（小时）：中位 %.1f，四分之三的比赛在 %.1f 以内，最长 %.1f" % (statistics.median(lead), q(lead, .75), max(lead)))
print("停售（或开球）以前最后一次报，离停售（或开球）几小时：中位 %.1f，四分之三以内 %.1f；停售以前没报过的 %d" % (statistics.median(stale), q(stale, .75), n - len(stale)))
print("最后两次报的差（百分点，胜平负里最大的一项）：中位 %.2f，九成以内 %.2f，最大 %.2f；头一次到最后一次：中位 %.2f，九成以内 %.2f，最大 %.2f；首选换过的 %d 场" % (statistics.median(step), q(step, .9), max(step), statistics.median(whole), q(whole, .9), max(whole), flip))
def show(name, pick):
    d, f, big = [], 0, []
    for m, x in got.items():
        k = next(iter(x.values()))[1]; seq = [w for w in sorted(x) if w < k and pick(w, k)]
        if len(seq) < 2: continue
        g = gap(x[seq[-1]][0], x[seq[0]][0]); d.append(g); f += top(x[seq[-1]][0]) != top(x[seq[0]][0])
        if g >= 1: big.append((round(g, 2), m, len(seq)))
    print(name, "场", len(d), "中位 %.2f，九成以内 %.2f，最大 %.2f，差 1 个点以上 %d 场，首选换 %d 场" % (statistics.median(d), q(d, .9), max(d), len(big), f), sorted(big)[-8:])
show("开球前 72 小时以内各版", lambda w, k: (k - w).total_seconds() <= 72 * 3600)
show("开球前 24 小时以内各版", lambda w, k: (k - w).total_seconds() <= 24 * 3600)
show("开球前 12 小时以内各版", lambda w, k: (k - w).total_seconds() <= 12 * 3600)
