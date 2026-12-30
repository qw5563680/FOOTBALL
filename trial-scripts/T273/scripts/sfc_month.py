"""十四场和任九的月账。用法：python3 -I sfc_month.py <仓库> <数据提交> [期号起]
每一期取停售以前最后一份已发布的方案（sale_state=published_before_deadline，published_utc 早于停售），
按官方开奖的十四个结果和单注奖金算：花多少、中没中、回多少。只读，不写库，不联网。"""
import datetime as dt, json, re, subprocess, sys
from collections import defaultdict
R, D = sys.argv[1], sys.argv[2]; lo = int(sys.argv[3]) if len(sys.argv) > 3 else 26150
git = lambda *a: subprocess.run(["git", "-C", R, *a], check=True, capture_output=True).stdout
bj = dt.timezone(dt.timedelta(hours=8)); at = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
draws = {}
for l in git("show", f"{D}:sfc/draws-2026.jsonl").decode().splitlines():
    x = json.loads(l); draws[x["issue_no"]] = x
names = [n for n in git("ls-tree", "-r", "--name-only", D, "sfc/").decode().splitlines() if n.endswith("/sfc.json")]
by = defaultdict(list)
for n in names:
    m = re.match(r"sfc/(\d{5})/(?:history/([^/]+)/)?sfc\.json$", n)
    if m and int(m[1]) >= lo: by[m[1]].append((m[2] or "", n))
N = lambda s: float(str(s).replace(",", "")) if s not in (None, "", "-") else 0.0
MAP = {"3": "h", "1": "d", "0": "a"}
def last(issue):
    c = sorted((x for x in by[issue] if "-published-" in x[0]), key=lambda x: int(x[0].split("-")[0]), reverse=True); seen = 0
    for h, n in c:
        r = json.loads(git("show", f"{D}:{n}")); seen += 1
        end = r["source"].get("sale_end_utc") or r.get("sale_end_utc")
        if r.get("sale_state") == "published_before_deadline" and r.get("publication_evidence") and end and at(r["published_utc"]) < at(end): return n, r, at(end), seen, len(c)
    return None, None, None, seen, len(c)
sys.path.insert(0, R + "/src")
from zucai.pick_nine import optimize_pick_nine
def nine(r):
    """和程序一样：有方案就用存好的，没有就按那一份的概率和上限重算。"""
    if r.get("pick_nine"): return r["pick_nine"]
    rows = [x for x in r["rows"] if x.get("probabilities")]
    if "pick_nine_max_lines" not in r or len(rows) < 9: return None
    return optimize_pick_nine(rows, r["pick_nine_max_lines"], rule_version=r.get("pick_nine_rule", 1))
T = defaultdict(lambda: defaultdict(float)); out = []
for i in sorted(by):
    d = draws.get(i); n, r, end, seen, tot = last(i)
    if r is None: print(i, "没有停售前发布的方案", f"（看了 {seen}/{tot} 份）", "官方", bool(d)); continue
    mon = end.astimezone(bj).strftime("%Y-%m"); res = d and d.get("result", "").split(); row = dict(issue=i, month=mon, end=end.astimezone(bj).strftime("%m-%d %H:%M"), model=(r["forecast_batch"].get("formal_model"), r["forecast_batch"].get("formal_model_version")), path=n)
    ok = bool(res) and len(res) == 14
    act = [MAP.get(x, x) for x in res] if ok else None
    if r.get("combo"):
        c = r["combo"]; sel = c["selections"]; miss = [k for k in range(14) if act[k] not in sel[k] and act[k] != "*"] if ok else None
        row["sfc"] = dict(lines=c["lines"], cost=2 * c["lines"], miss=None if miss is None else len(miss))
        if ok:
            p = {x["level"]: N(x["amount"]) for x in d["prizes_sfc"]}; back = 0.0
            if not miss: back = p.get("一等奖", 0) + p.get("二等奖", 0) * sum(len(s) - 1 for s in sel)
            elif len(miss) == 1: back = p.get("二等奖", 0) * len(sel[miss[0]])
            row["sfc"].update(back=back, first=p.get("一等奖"), second=p.get("二等奖"))
    q = nine(r)
    if q:
        sel = {s["seq"]: s["outcomes"] for s in q["selections"]}; miss = [k for k in sel if act[k - 1] not in sel[k] and act[k - 1] != "*"] if ok else None
        row["rj"] = dict(lines=q["lines"], cost=2 * q["lines"], miss=None if miss is None else len(miss), draws=None if miss is None else sum(act[k - 1] == "d" for k in miss))
        if ok: row["rj"]["back"] = 0.0 if miss else N(d["prizes_rj"][0]["amount"])
    row["official"] = ok; row["star"] = ok and "*" in res; out.append(row)
    print(i, row["end"], row["model"][1], "官方" if ok else "还没开奖", "有取消场" if row["star"] else "", "｜十四场", row.get("sfc"), "｜任九", row.get("rj"))
    if ok:
        for k in ("sfc", "rj"):
            if k in row: t = T[(mon, k)]; t["期"] += 1; t["花"] += row[k]["cost"]; t["中"] += not row[k]["miss"]; t["回"] += row[k]["back"]; t["错的场"] += row[k]["miss"]; t["错的场里打平"] += row[k].get("draws") or 0
for k in sorted(T): print(k, dict(T[k]))
json.dump(out, open(sys.argv[4], "w"), ensure_ascii=False) if len(sys.argv) > 4 else None
