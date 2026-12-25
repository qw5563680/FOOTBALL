# T223 试改：模型数「点球、乌龙球、红牌时刻」的那个函数，改前改后对同一场给出的数一不一样。只读，断网。
# 用法：model_events.py <试改代码树> <主干 history.py> <附件目录>
import collections, json, os, re, sys, zipfile, types
root, main_hist, zdir = sys.argv[1:4]
sys.path.insert(0, os.path.join(root, "src")); sys.dont_write_bytecode = True
from zucai.sources.apif_stats import fixture_identity, parse_endpoint
from zucai.stats_finished_fixtures import endpoint_view
from zucai.predict.goal_pricing import history as proto_hist
src = open(main_hist, encoding="utf-8").read()
m = re.search(r"\ndef _events_by_side\(rows\):\n.*?\n\n\ndef ", src, re.S); assert m
ns = {"_SIDES": proto_hist._SIDES}; exec(m.group(0)[:-len("\n\n\ndef ")], ns); main_fn = ns["_events_by_side"]; proto_fn = proto_hist._events_by_side
Item = collections.namedtuple("Item", "side value")
def items(rows): return [(Item(r["side"], (r["event_type"], r["detail"] or "", r["elapsed"], r["extra"])), None) for r in rows]
latest = {}
for z in sorted(x for x in os.listdir(zdir) if x.endswith(".zip")):
    with zipfile.ZipFile(os.path.join(zdir, z)) as f:
        for name in f.namelist():
            if "stats-fixture-batch" not in name or not name.endswith(".json") or name.endswith(".meta.json"): continue
            try: data = json.load(f.open(name))
            except Exception: continue
            for member in data.get("response") or []:
                evs = member.get("events") or []
                if any(type((e.get("time") or {}).get("elapsed")) is int and e["time"]["elapsed"] < 0 for e in evs):
                    latest[str(member["fixture"]["id"])] = member   # 附件、原件按名字排过序，后面的盖前面的
c = collections.Counter(); ex = []
for fid, member in latest.items():
    payload, meta, outcome, ctx = endpoint_view(json.loads(json.dumps(member)), fid, "events", member, {"raw_location": "x"})
    rows = parse_endpoint(json.loads(payload), endpoint="events", fixture=ctx, captured_utc="2026-12-22T00:00:00Z", rejected=[], skipped=[])
    neg = [r for r in rows if type(r["elapsed"]) is int and r["elapsed"] < 0]; rest = [r for r in rows if r not in neg]
    c["场"] += 1; c["负分钟的牌"] += len(neg); c["其中红牌"] += sum(1 for r in neg if (r["detail"] or "").casefold() in ("red card", "second yellow card", "yellow red card"))
    before = main_fn(items(rest)); after = proto_fn(items(rows)); naive = main_fn(items(rows))
    c["改前（库里没有这些牌）和改后（库里有、读的时候不算）一样"] += before == after
    if before != after: ex.append(fid)
    c["要是只存不改模型那一句，会变的场"] += naive != before
print(dict(c)); print("不一样的场", ex[:5]); print("ok")
