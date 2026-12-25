# T223 试改：把出错待核的 1,141 条记录对应的原件，各用一棵代码树（主干／试改）重读一遍，记下结果。只读，断网。
# 用法：replay.py <代码树根> <err_held.json> <附件目录> <输出.json>
import collections, hashlib, json, os, re, sys, zipfile
root, heldp, zdir, out = sys.argv[1:5]
sys.path.insert(0, os.path.join(root, "src")); sys.dont_write_bytecode = True
from zucai.sources.apif_stats import fixture_identity, parse_endpoint
from zucai.stats_finished_fixtures import endpoint_view
from zucai.stats_probe import _detail_payload
held = json.load(open(heldp, encoding="utf-8"))
cache = {}
def load(loc):
    m = re.match(r"release:[^/]+/([^#]+)#(.+)\?fixture=(\d+)/(\w+)$", loc)
    if not m: return None
    z, member, fid, ep = m.groups(); zp = os.path.join(zdir, z)
    if not os.path.exists(zp): return None
    key = (z, member)
    if key not in cache:
        with zipfile.ZipFile(zp) as f:
            name = member if member in f.namelist() else next((n for n in f.namelist() if n.endswith(member.split("/")[-1])), None)
            cache.clear(); cache[key] = {str(r["fixture"]["id"]): r for r in json.load(f.open(name))["response"]} if name else {}
    return cache[key].get(fid)
def digest(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]
res = {}; c = collections.Counter()
for r in sorted(held, key=lambda r: r.get("raw") or ""):
    loc = r.get("raw") or ""
    member = load(loc) if "?fixture=" in loc else None
    if member is None: c["没有原件"] += 1; continue
    ep = r["endpoint"]; key = r["key"]
    try:
        fid = fixture_identity(member)["provider_fixture_id"]
        payload, meta, outcome, ctx = endpoint_view(json.loads(json.dumps(member)), fid, ep, member, {"raw_location": "x"})
        gate = _detail_payload("fixtures/" + ep, json.loads(payload)["response"], {})
        c[(ep, "结构检查", gate)] += 1
        rejected, skipped = [], []
        rows = parse_endpoint(json.loads(payload), endpoint=ep, fixture=ctx, captured_utc=r["last"], rejected=rejected, skipped=skipped)
        kinds = collections.Counter(row.get("role") or row.get("event_type") or "stat" for row in rows)
        res[key] = dict(ok=True, gate=list(gate), ep=ep, rows=len(rows), rejected=[x["reason"] for x in rejected], skipped=[(x.get("role"), x.get("reason", "")) for x in skipped], kinds=dict(kinds), digest=digest(rows),
                        neg=sum(1 for row in rows if ep == "events" and type(row.get("elapsed")) is int and row["elapsed"] < 0),
                        starts=dict(collections.Counter(row["side"] for row in rows if row.get("role") == "start")))
        c[(ep, "读得进" + ("，有行被挡" if rejected else ""))] += 1
    except Exception as exc:
        res[key] = dict(ok=False, ep=ep, error="%s: %s" % (type(exc).__name__, str(exc)[:60]))
        c[(ep, "整份被挡：" + str(exc)[:24])] += 1
json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False)
for k, v in sorted(c.items(), key=lambda x: str(x[0])): print(k, v)
print("ok")
