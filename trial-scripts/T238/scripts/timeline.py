"""补采日志的时间线：每次整份存档从几点到几点、推上去是几点、两次存档中间隔多久；带「请求」字样的行各种样子数一数。只读。
用法 timeline.py <日志>"""
import re, sys, collections, datetime as dt
T = lambda s: dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S")
rows = []
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    m = re.match(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\.\d+Z (.*)$", line.rstrip("\n"))
    if m: rows.append((T(m.group(1)), m.group(2)))
print("有时间的行", len(rows), "；第一行", rows[0][0], "最后一行", rows[-1][0])
starts = [t for t, b in rows if "publish_rows 开始" in b]
ends = [(t, b) for t, b in rows if "publish_rows 结束" in b]
pushes = [t for t, b in rows if re.search(r"^\s+[0-9a-f]{7,}\.\.[0-9a-f]{7,}\s+HEAD -> data/football-feeds|-> data/football-feeds$", b) and "FETCH_HEAD" not in b]
commits = [(t, b) for t, b in rows if "stats checkpoint" in b]
print("publish_rows 开始", len(starts), "结束", len(ends), "；像推送的行", len(pushes), "；带 stats checkpoint 的行", len(commits))
for t, b in commits[:3]: print("  例：", t, b[:150])
shape = collections.Counter(); ex = {}
for t, b in rows:
    if "请求" in b or "request" in b.lower():
        k = re.sub(r"\d+", "N", b)[:90]; shape[k] += 1; ex.setdefault(k, b[:190])
print("带「请求」的行，各种样子：")
for k, n in shape.most_common(14): print("  ", n, "|", ex[k])
dur = []
for t, b in ends:
    m = re.search(r"用时 ([\d.]+) 秒", b); dur.append(float(m.group(1)) if m else None)
print("publish_rows 用时（秒）：", [round(x) for x in dur if x is not None])
