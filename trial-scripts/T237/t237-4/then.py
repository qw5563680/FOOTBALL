"""倒回去看：竞彩每一个当时认不出的队名，开球前最后一次数据提交里，接口那边有没有「四样都对得上」的一场。
用法：then.py <存档里的待核清单.json> <出口.json>  （只读公开仓库的数据分支，不发体育接口请求）"""
import csv, io, json, re, subprocess, sys
from datetime import datetime, timedelta

R = "repos/qw5563680/FOOTBALL"
def api(path, *more):
    return subprocess.run(["gh", "api", path, *more], capture_output=True, text=True, check=True, encoding="utf-8").stdout
def raw(sha, path):
    p = subprocess.run(["curl", "-sSfL", "--max-time", "90", f"https://raw.githubusercontent.com/qw5563680/FOOTBALL/{sha}/{path}"], capture_output=True)
    return p.stdout.decode("utf-8") if p.returncode == 0 else ""
def when(v): return datetime.fromisoformat(v.replace("Z", "+00:00"))

queue = json.load(open(sys.argv[1], encoding="utf-8")); rows = []
for league, names in queue.items():
    for name, entry in names.items():
        ev = min(entry["evidence"], key=lambda x: x["captured_utc"])
        rows.append(dict(league=league, name=name, status=entry["status"], **ev))
rows.sort(key=lambda r: (r["kickoff_utc"], r["match_id"])); cache = {}
out = []
for r in rows:
    kick = when(r["kickoff_utc"])
    until = (kick - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    c = json.loads(api(f"{R}/commits?sha=data/football-feeds&until={until}&per_page=1"))[0]
    sha, at = c["sha"], c["commit"]["committer"]["date"]
    if sha not in cache:
        cache.clear()
        teams = {t[0]: (t[1], t[2] if isinstance(t[2], list) else json.loads(t[2] or "[]")) for t in map(json.loads, raw(sha, "state/teams.jsonl").splitlines())}
        matches = [json.loads(x) for x in raw(sha, "state/matches.jsonl").splitlines()]
        held = list(csv.DictReader(io.StringIO(raw(sha, "state/audit/apif_held_unbound.csv"))))
        doubt = list(csv.DictReader(io.StringIO(raw(sha, "state/audit/apif_suspected_duplicates.csv"))))
        cache[sha] = teams, matches, held, doubt
    teams, matches, held, doubt = cache[sha]
    me = next((m for m in matches if m[0] == r["match_id"]), None)
    res = dict(r, commit=sha[:12], commit_utc=at)
    if me is None:
        res["result"] = "那一版里还没有这场竞彩"; out.append(res); print(json.dumps(res, ensure_ascii=False)); continue
    ids = {"home": me[3], "away": me[4]}
    def numbers(tid):
        name, labels = teams[tid]
        return {(m[1], m[3]) for x in [name, *labels] if (m := re.fullmatch(r"(?:t209:)?(apif|fdorg):(?:(.+):)?team:([1-9][0-9]*)", x))}
    known = {s: numbers(t) for s, t in ids.items()}
    other = "away" if r["side"] == "home" else "home"
    res.update(team_id=ids[r["side"]], numbers=sorted(map(list, known[r["side"]])), opponent=teams[ids[other]][0], opponent_numbers=sorted(map(list, known[other])))
    found = {}
    for m in matches:
        if m[1] in ("apif", "fdorg") and abs(when(m[5]) - kick) <= timedelta(hours=3):
            sides = {"home": numbers(m[3]) & {(m[1], n) for s, n in numbers(m[3]) if s == m[1]}, "away": {(s, n) for s, n in numbers(m[4]) if s == m[1]}}
            for d in ("home", "away"):
                o = "away" if d == "home" else "home"
                if sides[o] & known[other]:
                    found[m[0]] = dict(where="库里", league=m[2], same_minute=when(m[5]) == kick, same_side=d == r["side"], number=sorted(n for _, n in sides[d]), team=teams[m[3] if d == "home" else m[4]][0], minutes=(when(m[5]) - kick).total_seconds() / 60)
    for label, rowsx in (("暂缓", held), ("可疑重复", doubt)):
        for h in rowsx:
            if not h.get("kickoff_utc") or abs(when(h["kickoff_utc"]) - kick) > timedelta(hours=3): continue
            hid = h.get("home_provider_id") or h.get("home_id"); aid = h.get("away_provider_id") or h.get("away_id")
            for d, o_id, my in (("home", aid, hid), ("away", hid, aid)):
                if ("apif", str(o_id)) in known[other]:
                    found.setdefault("apif:" + str(h.get("provider_match_id")), dict(where=label, league=h.get("league"), same_minute=when(h["kickoff_utc"]) == kick, same_side=d == r["side"], number=[str(my)], team=(h.get("home") if d == "home" else h.get("away")), minutes=(when(h["kickoff_utc"]) - kick).total_seconds() / 60))
    good = {k: v for k, v in found.items() if v["same_minute"] and v["same_side"]}
    nums = {n for v in good.values() for n in v["number"]}
    if len(nums) == 1:
        n = next(iter(nums)); own = [t for t in teams if any(x == ("apif", n) for x in numbers(t))]
        games = {t: sum(m[7] == "finished" and t in (m[3], m[4]) for m in matches) for t in own}
        res.update(number=n, owners=[[t, teams[t][0], games[t]] for t in own])
    res.update(found=found, result="配上" if len(nums) == 1 else ("对手也认不得" if not known[other] else "没配上"))
    out.append(res); print(json.dumps({k: v for k, v in res.items() if k not in ("captured_utc", "found", "side", "numbers", "opponent_numbers")}, ensure_ascii=False), flush=True)
json.dump(out, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
