"""补采日志：每一遍整份存档的四个钟点（开始写行包、写完行包、提交、推完），和上一遍推完到这一遍开始之间隔了多久。只读。
用法 cycles.py <日志>"""
import re, sys, datetime as dt
T = lambda s: dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S")
rows = []
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    m = re.match(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\.\d+Z (.*)$", line.rstrip("\n"))
    if m: rows.append((T(m.group(1)), m.group(2)))
ev = []
for i, (t, b) in enumerate(rows):
    if "publish_rows 开始" in b: ev.append(("开始", t, i))
    elif "publish_rows 结束" in b: ev.append(("写完", t, i))
    elif "stats checkpoint" in b and b.startswith("[data/football-feeds"): ev.append(("提交", t, i, re.search(r"checkpoint ([\w-]+)", b).group(1)))
    elif re.search(r"\s[0-9a-f]{7,}\.\.[0-9a-f]{7,}\s+\S+ -> data/football-feeds", b): ev.append(("推完", t, i))
cyc = []; cur = {}
for e in ev:
    if e[0] == "开始": cur = {"开始": e[1]}
    elif e[0] == "写完": cur["写完"] = e[1]
    elif e[0] == "提交": cur["提交"] = e[1]; cur["名"] = e[3]
    elif e[0] == "推完":
        cur["推完"] = e[1]; cyc.append(cur); cur = {}
print("遍数", len(cyc), "（含开头整理赛季那一遍）")
prev = None; tot_save = 0; tot_gap = 0; n = 0
fmt = lambda t: (t + dt.timedelta(hours=8)).strftime("%H:%M:%S") if t else "-"
for c in cyc:
    s = c.get("开始"); p = c["推完"]
    save = (p - s).total_seconds() if s else None
    gap = (s - prev).total_seconds() if (s and prev) else None
    print(c.get("名", "?").ljust(15), "开始", fmt(s), "写完", fmt(c.get("写完")), "提交", fmt(c.get("提交")), "推完", fmt(p),
          "| 存一遍", round(save) if save is not None else "-", "秒 | 离上一遍推完", round(gap) if gap is not None else "-", "秒")
    if save is not None and c.get("名", "").isdigit(): tot_save += save; n += 1
    if gap is not None and c.get("名", "").isdigit(): tot_gap += gap
    prev = p
print("编号的", n, "遍：存档合计", round(tot_save / 60, 1), "分钟；两遍之间合计", round(tot_gap / 60, 1), "分钟")
print("整个收集那一步：", fmt(rows[0][0]), "到", fmt(rows[-1][0]), "＝", round((rows[-1][0] - rows[0][0]).total_seconds() / 60, 1), "分钟")
