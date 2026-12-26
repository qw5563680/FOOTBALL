"""补采日志：每一遍存档从「算进度」那一行（publish_rows 开始前最近的一条「直连技术赛程有…」）到推送那一行（To https://…）用多久；
两遍之间（上一遍推完到下一遍开始算进度）用多久——这一段才是真在问接口。只读。
用法 save_spans.py <日志>"""
import re, sys, datetime as dt
ev = []
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\.\d+Z (.*)", line)
    if not m: continue
    t = dt.datetime.fromisoformat(m.group(1)); rest = m.group(2)
    if "直连技术赛程有" in rest: ev.append((t, "A"))
    elif "publish_rows 开始" in rest: ev.append((t, "B"))
    elif rest.startswith("To https://github.com"): ev.append((t, "E"))
spans, gaps, last_end = [], [], None
for i, (t, k) in enumerate(ev):
    if k != "B": continue
    start = max(tt for tt, kk in ev[:i] if kk == "A")
    end = next(tt for tt, kk in ev[i:] if kk == "E")
    if last_end is not None: gaps.append((start - last_end).total_seconds())
    spans.append((end - start).total_seconds()); last_end = end
print("带 publish_rows 的存档", len(spans), "遍；每遍秒数", [int(x) for x in spans])
print("合计", round(sum(spans) / 60, 1), "分钟；最短", int(min(spans)), "最长", int(max(spans)))
print("两遍之间（问接口）秒数", [int(x) for x in gaps])
