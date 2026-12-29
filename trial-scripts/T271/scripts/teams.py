"""要补的那些比赛里，两队的接口编号现在认不认得（对照表里任何一个赛事绑过就算）。只读、不联网。
用法：teams.py <仓库> <主干提交> <数据提交> <存原件的 zip 所在目录>"""
import collections, json, pathlib, subprocess, sys, zipfile

repo, main, sha, assets = sys.argv[1:5]
LEAGUES = {2: "欧冠", 39: "英超", 140: "西甲", 135: "意甲", 78: "德甲", 61: "法甲", 88: "荷甲", 94: "葡超"}
QUALIFY = ("Preliminary Round", "1st Qualifying Round", "2nd Qualifying Round", "3rd Qualifying Round", "Play-offs")


def show(rev, path):
    return subprocess.run(["git", "-C", repo, "show", f"{rev}:{path}"], capture_output=True, check=True).stdout.decode()


bound = collections.defaultdict(set)
for league, teams in json.loads(show(main, "data/team_aliases/api_football.json")).items():
    for key, row in teams.items():
        if isinstance(row, dict) and row.get("canonical"): bound[str(key)].add(league)
index = set()
for line in show(sha, "state/apif_fixture_index.jsonl").splitlines():
    v = json.loads(line); index.add(str(v[0])); bound[str(v[8])].add("索引"); bound[str(v[9])].add("索引")
for line in show(sha, "state/matches.jsonl").splitlines():
    v = json.loads(line)
    if v[0].startswith("apif:"): index.add(v[0][5:])
for line in show(sha, "state/result_source_identities.jsonl").splitlines():
    v = json.loads(line)
    for cell in (v[-2:] if isinstance(v, list) else (v.get("home_provider_binding"), v.get("away_provider_binding"))):
        if isinstance(cell, str) and cell.startswith("apif:") and ":team:" in cell:
            bound[cell.rsplit(":", 1)[1]].add("身份表·" + cell.split(":")[1])
import re
temporary = set(); named = set()
for line in show(sha, "state/teams.jsonl").splitlines():
    v = json.loads(line)
    if str(v[1]).startswith("apif:team:"): temporary.add(str(v[1]).rsplit(":", 1)[1]); continue
    for m in re.finditer(r"apif:[^:\"]*:team:(\d+)", v[2] or ""): named.add(m.group(1))
zips = {}; C = collections.Counter(); unknown = collections.Counter(); names = {}
for code, league in LEAGUES.items():
    for season in range(2022, 2027):
        try: cursor = json.loads(show(sha, f"state/stats_backfill_cursor/apif-{code}-{season}.json"))
        except subprocess.CalledProcessError: continue
        unit = next(v for k, v in cursor.items() if ":index:" in k)
        archive, member = unit["raw_location"].removeprefix("release:").split("#")
        path = pathlib.Path(assets) / archive
        if path not in zips: zips[path] = zipfile.ZipFile(path)
        for row in json.loads(zips[path].read(member))["response"]:
            label = row["league"]["round"]
            if row["fixture"]["status"]["short"] not in ("FT", "AET", "PEN") or str(row["fixture"]["id"]) in index: continue
            if code == 2:
                if season != 2022 and label not in QUALIFY: continue
                kind = "欧冠 2022 整季" if season == 2022 and label not in QUALIFY else "欧冠资格赛附加赛"
            else:
                if label.startswith("Regular Season"): continue
                kind = "七联赛附加赛"
            sides = [str(row["teams"][s]["id"]) for s in ("home", "away")]
            known = sum(bool(bound.get(s)) for s in sides)
            C[(kind, "要补")] += 1; C[(kind, f"两队里认得 {known} 队")] += 1
            for s, side in zip(sides, ("home", "away")):
                if not bound.get(s): unknown[(kind, s)] += 1; names[s] = (row["teams"][side]["name"], row["league"].get("country"))
for key in sorted(C): print(*key, C[key])
for kind in ("欧冠 2022 整季", "欧冠资格赛附加赛", "七联赛附加赛"):
    ids = [s for (k, s) in unknown if k == kind]
    print(kind, "不认得的队里：库里已有正式名字的（别的赛事绑过）", sum(s in named for s in ids), "；库里是临时身份的", sum(s in temporary and s not in named for s in ids), "；库里完全没有的", sum(s not in named and s not in temporary for s in ids))
    print(kind, "不认得的队", len(ids), "支；例子：", "；".join(f"{names[s][0]}（{unknown[(kind, s)]} 场）" for s in sorted(ids, key=lambda s: -unknown[(kind, s)])[:12]))
