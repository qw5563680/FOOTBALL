# T223 试改：把手上 80 个附件里每一份批量原件的每一场、四样技术数据，用一棵代码树（主干或试改）读一遍，逐份记下结果。只读，断网。
# 用法：replay_all.py <代码树根> <附件目录> <输出.jsonl> <第几片> <共几片>
import collections, hashlib, json, os, sys, zipfile
root, zdir, out, shard, nshard = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
sys.path.insert(0, os.path.join(root, "src")); sys.dont_write_bytecode = True
from zucai.sources.apif_stats import fixture_identity, parse_endpoint
from zucai.stats_finished_fixtures import endpoint_view
from zucai.stats_probe import _detail_payload
CAPTURED = "2026-12-22T00:00:00Z"
def digest(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:20]
def outside(row):
    return row.get("endpoint") == "events" and type(row.get("elapsed")) is int and row["elapsed"] < 0
c = collections.Counter(); n = 0
with open(out, "w", encoding="utf-8") as w:
    for zi, z in enumerate(sorted(x for x in os.listdir(zdir) if x.endswith(".zip"))):
        if zi % nshard != shard: continue
        with zipfile.ZipFile(os.path.join(zdir, z)) as f:
            for name in f.namelist():
                if "stats-fixture-batch" not in name or not name.endswith(".json") or name.endswith(".meta.json"): continue
                try: data = json.load(f.open(name))
                except Exception: c["读不开的原件"] += 1; continue
                for member in data.get("response") or []:
                    try: fid = fixture_identity(member)["provider_fixture_id"]
                    except Exception as exc: c["比赛身份读不出"] += 1; continue
                    for ep in ("statistics", "events", "lineups", "players"):
                        n += 1
                        rec = dict(k=[z, name.split("/")[-1], fid, ep], st=((member.get("fixture") or {}).get("status") or {}).get("short"), lid=(member.get("league") or {}).get("id"), se=(member.get("league") or {}).get("season"))
                        try:
                            payload, meta, outcome, ctx = endpoint_view(json.loads(json.dumps(member)), fid, ep, member, {"raw_location": "x"})
                            rows_in = json.loads(payload)["response"]
                            rec["view"] = outcome if isinstance(outcome, str) else str(outcome)[:40]
                            rec["gate"] = list(_detail_payload("fixtures/" + ep, rows_in, {}))
                            rejected, skipped = [], []
                            rows = parse_endpoint(json.loads(payload), endpoint=ep, fixture=ctx, captured_utc=CAPTURED, rejected=rejected, skipped=skipped)
                            rec.update(ok=True, n=len(rows), rej=[x["reason"] for x in rejected], skip=[x.get("reason", "球员没有供应商编号") for x in skipped],
                                       d=digest(rows), d0=digest([r for r in rows if not outside(r)]), neg=sum(1 for r in rows if outside(r)),
                                       starts=dict(collections.Counter(r["side"] for r in rows if r.get("role") == "start")),
                                       team=[(r["side"], (r.get("value") or {}).get("skipped_start"), (r.get("value") or {}).get("skipped_bench")) for r in rows if r.get("role") == "team"])
                        except Exception as exc:
                            rec.update(ok=False, err="%s: %s" % (type(exc).__name__, str(exc)[:70]))
                        w.write(json.dumps(rec, ensure_ascii=False) + "\n")
print("份数", n, dict(c)); print("ok")
