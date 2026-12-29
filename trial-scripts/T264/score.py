"""记分板里同一场记了两份的：scored（正式、顶上的）、ledger、markets、market blend、parlay。用法：score.py <仓库> <数据提交>"""
import collections, datetime as dt, json, subprocess, sys
repo, sha = sys.argv[1:3]
def lines(p):
    return [json.loads(x) for x in subprocess.run(["git", "-C", repo, "cat-file", "blob", f"{sha}:{p}"], check=True, capture_output=True, text=True).stdout.splitlines()]
def t(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
teams = {r[0]: r[1] for r in lines("state/teams.jsonl")}
M = {r[0]: dict(id=r[0], src=r[1], lg=r[2], h=r[3], a=r[4], ko=t(r[5]), st=r[7], cp=r[10]) for r in lines("state/matches.jsonl")}
L = collections.defaultdict(set)
for r in lines("state/result_source_links.jsonl"):
    ids = [v for v in r if isinstance(v, str) and v in M]
    for x in ids: L[x].update(ids)
for m in M.values():
    if m["cp"]: L[m["id"]].add(m["cp"]); L[m["cp"]].add(m["id"])
def same(x, y):
    a, b = M.get(x), M.get(y)
    if y in L[x]: return "库里互指"
    if a and b and frozenset((a["h"], a["a"])) == frozenset((b["h"], b["a"])) and abs((a["ko"] - b["ko"]).total_seconds()) <= 2 * 86400: return "同两队两天内"
    if a and b and {a["h"], a["a"]} & {b["h"], b["a"]} and abs((a["ko"] - b["ko"]).total_seconds()) < 3 * 3600: return "有一队同时踢"
for name in ("scored", "ledger", "markets", "team_market_blend", "parlay_sd_ledger"):
    rows = lines(f"scoreboard/{name}.jsonl")
    print("==", name, len(rows), "字段", sorted(rows[0])[:14] if rows else "")
    ids = collections.defaultdict(set)
    for r in rows:
        if "match_id" in r: ids[r["match_id"]].add(r.get("model_name") or r.get("model") if isinstance(r.get("model"), str) else r.get("model_name"))
    if not ids: continue
    keys = sorted(ids, key=lambda k: M[k]["ko"] if k in M else dt.datetime.min.replace(tzinfo=dt.timezone.utc))
    print("   场", len(ids), "不在库", sum(k not in M for k in ids), "来源", collections.Counter(k.split(":")[0] for k in ids))
    by = collections.defaultdict(list)
    for k in keys:
        if k in M:
            for s in ("h", "a"): by[M[k][s]].append(k)
    found = {}
    for g in by.values():
        for i, x in enumerate(g):
            for y in g[i + 1:]:
                if (M[y]["ko"] - M[x]["ko"]).total_seconds() > 2 * 86400: break
                why = same(x, y)
                if why: found[tuple(sorted((x, y)))] = why
    for k in keys:
        for o in L[k]:
            if o in ids and o != k: found[tuple(sorted((k, o)))] = "库里互指"
    print("   同一场两份", len(found))
    for (x, y), why in sorted(found.items(), key=lambda kv: str(M[kv[0][0]]["ko"]))[:60]:
        print("     ", why, x, M[x]["lg"], teams[M[x]["h"]], teams[M[x]["a"]], str(M[x]["ko"])[:16], "|", y, M[y]["lg"], teams[M[y]["h"]], teams[M[y]["a"]], str(M[y]["ko"])[:16], ids[x] & ids[y] or (ids[x], ids[y]))
