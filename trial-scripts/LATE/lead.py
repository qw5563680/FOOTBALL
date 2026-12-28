"""官方首发在接口里提前多久拿得到：从守首发的流程存的附件名字数。只读。
用法：lead.py <附件名清单.tsv> <仓库> <数据提交>
附件名：answer-<接口场号>-<问的时刻>-<答的时刻>-<full 两队十一人都齐｜other 没有或不齐>-<sha>.zip"""
import collections, datetime as dt, json, re, statistics, subprocess, sys
PAT = re.compile(r"answer-([1-9]\d*)-(\d{8}T\d{12})-(\d{8}T\d{12})-(full|other)-[0-9a-f]{64}\.zip")
stamp = lambda s: dt.datetime.strptime(s, "%Y%m%dT%H%M%S%f").replace(tzinfo=dt.timezone.utc)
asks = collections.defaultdict(dict)
for line in open(sys.argv[1], encoding="utf-8"):
    m = PAT.fullmatch(line.rstrip("\n").split("\t")[1])
    if m: asks[m[1]][stamp(m[2])] = m[4]
need = set(asks); info = {}
p = subprocess.Popen(["git", "-C", sys.argv[2], "cat-file", "blob", f"{sys.argv[3]}:state/apif_fixture_index.jsonl"], stdout=subprocess.PIPE)
for raw in p.stdout:
    key = raw[:24].split(b'"')[1].decode() if raw[:2] == b'["' else raw[1:24].split(b",")[0].decode()
    if key in need:
        r = json.loads(raw); info[key] = (r[4], dt.datetime.fromisoformat(r[7].replace("Z", "+00:00")))
print("问过的比赛", len(asks), "认得开球时间的", len(info))
rows = []
for f, got in asks.items():
    if f not in info: continue
    lg, k = info[f]; t = sorted(got); lead = lambda x: (k - x).total_seconds() / 60
    full = [x for x in t if got[x] == "full"]
    rows.append((lg, f, k, [round(lead(x)) for x in t if got[x] == "other"], round(lead(full[0])) if full else None))
ok = [r for r in rows if r[4] is not None]
print("开球前拿到两队十一人的", len(ok), "没拿到的", len(rows) - len(ok))
v = sorted(r[4] for r in ok); print("第一次拿到时离开球几分钟：", v); print("中位", statistics.median(v))
# 真正公布的时刻在「上一次还没有」和「这一次有了」之间
span = [(min(r[3]) if r[3] else None, r[4]) for r in ok]; print("上一次问还没有→这一次有了（分钟）：", sorted(span, key=lambda x: x[1]))
by = collections.defaultdict(list)
for r in rows: by[r[0]].append((r[3], r[4]))
for lg, x in sorted(by.items(), key=lambda kv: -len(kv[1])):
    print(lg, "场", len(x), "拿到", sorted((b for _, b in x if b is not None), reverse=True), "没拿到", sum(b is None for _, b in x), "没拿到的最后一次问在开球前", sorted(min(a) for a, b in x if b is None and a))
