"""欧冠和七个联赛：接口存下来的整季赛程页里，库里没有的比赛各多少。只读、不联网。
用法：gap.py <仓库> <数据提交> <存原件的 zip 所在目录>"""
import collections, datetime as dt, json, pathlib, subprocess, sys, zipfile

repo, sha, assets = sys.argv[1:4]
LEAGUES = {2: "欧冠", 39: "英超", 140: "西甲", 135: "意甲", 78: "德甲", 61: "法甲", 88: "荷甲", 94: "葡超"}


def show(path):
    return subprocess.run(["git", "-C", repo, "show", f"{sha}:{path}"], capture_output=True, check=True).stdout.decode()


known = set(); team = {}
for line in show("state/apif_fixture_index.jsonl").splitlines():
    v = json.loads(line)
    known.add(str(v[0])); team[v[8]] = v[10]; team[v[9]] = v[11]
stored = {}
for line in show("state/matches.jsonl").splitlines():
    v = json.loads(line)
    stored[v[0]] = v
    if v[0].startswith("apif:"):
        known.add(v[0][5:])
pairs = collections.defaultdict(list)
for v in stored.values():
    pairs[(v[2], str(v[3]), str(v[4]))].append(v[5][:10])


def near(league, home, away, day):
    if home not in team or away not in team: return None
    days = pairs.get((league, str(team[home]), str(team[away])), [])
    return any(abs((dt.date.fromisoformat(d) - dt.date.fromisoformat(day)).days) <= 2 for d in days)
names = sorted(p for p in show("state/stats_backfill_cursor/").splitlines() if False)
zips = {}
total = collections.Counter(); rounds = collections.defaultdict(collections.Counter); notes = []
for code, league in LEAGUES.items():
    for season in range(2021, 2027):
        try:
            cursor = json.loads(show(f"state/stats_backfill_cursor/apif-{code}-{season}.json"))
        except subprocess.CalledProcessError:
            notes.append(f"{league} {season}：没有这一季的页"); continue
        unit = next((v for k, v in cursor.items() if ":index:" in k), None)
        if unit is None or unit["outcome"] != "ok":
            notes.append(f"{league} {season}：赛程页没拿到"); continue
        archive, member = unit["raw_location"].removeprefix("release:").split("#")
        path = pathlib.Path(assets) / archive
        if not path.exists():
            notes.append(f"{league} {season}：手上没有 {archive}"); continue
        if path not in zips: zips[path] = zipfile.ZipFile(path)
        page = json.loads(zips[path].read(member))
        rows = page["response"]
        for row in rows:
            fid = str(row["fixture"]["id"]); status = row["fixture"]["status"]["short"]
            label = row["league"]["round"]
            done = status in ("FT", "AET", "PEN")
            total[(league, season, "页上")] += 1
            if not done:
                total[(league, season, "没踢完或取消")] += 1; continue
            if fid in known:
                total[(league, season, "库里有")] += 1; continue
            day = row["fixture"]["date"][:10]
            seen = near(league, row["teams"]["home"]["id"], row["teams"]["away"]["id"], day)
            if seen:
                total[(league, season, "库里有这场、只是没和接口连上")] += 1; continue
            total[(league, season, "库里没有")] += 1
            if seen is None: total[(league, season, "库里没有（其中有一队接口编号库里还不认得）")] += 1
            rounds[(league, season)][label] += 1
for key in sorted(total): print(*key, total[key])
print()
for key in sorted(rounds):
    print(*key, "；".join(f"{name} {count}" for name, count in sorted(rounds[key].items(), key=lambda item: -item[1])))
print(); print("\n".join(notes))
