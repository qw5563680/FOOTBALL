"""T271 要补的比赛：每个赛事、每季、每个轮次几场，连同每一页原件的位置和 SHA-256。只读、不联网。
用法：table.py <仓库> <数据提交> <存原件的 zip 所在目录>"""
import collections, hashlib, json, pathlib, subprocess, sys, zipfile

repo, sha, assets = sys.argv[1:4]
LEAGUES = {2: "欧冠", 78: "德甲", 135: "意甲", 61: "法甲", 88: "荷甲", 94: "葡超", 39: "英超", 140: "西甲"}
QUALIFY = ("Preliminary Round", "1st Qualifying Round", "2nd Qualifying Round", "3rd Qualifying Round", "Play-offs")
DONE = ("FT", "AET", "PEN")


def show(path):
    return subprocess.run(["git", "-C", repo, "show", f"{sha}:{path}"], capture_output=True, check=True).stdout.decode()


known = {str(json.loads(line)[0]) for line in show("state/apif_fixture_index.jsonl").splitlines()}
known |= {json.loads(line)[0][5:] for line in show("state/matches.jsonl").splitlines() if json.loads(line)[0].startswith("apif:")}
zips = {}; rows = collections.Counter(); pages = []; other = collections.Counter(); first = {}; last = {}; status = collections.Counter()
for code, league in LEAGUES.items():
    for season in range(2022, 2027):
        cursor = json.loads(show(f"state/stats_backfill_cursor/apif-{code}-{season}.json"))
        unit = next(v for k, v in cursor.items() if ":index:" in k)
        archive, member = unit["raw_location"].removeprefix("release:").split("#")
        path = pathlib.Path(assets) / archive
        if path not in zips: zips[path] = zipfile.ZipFile(path)
        body = zips[path].read(member)
        assert hashlib.sha256(body).hexdigest() == unit["raw_sha256"], (league, season)
        page = json.loads(body)["response"]
        take = 0
        for row in page:
            label = row["league"]["round"]; short = row["fixture"]["status"]["short"]
            wanted = (season == 2022 or label in QUALIFY) if code == 2 else not label.startswith("Regular Season")
            if not wanted: continue
            if str(row["fixture"]["id"]) in known:
                other[(league, season, label, "库里已经有")] += 1; continue
            status[(league, short)] += 1
            if short not in DONE:
                other[(league, season, label, "没踢完：" + short)] += 1; continue
            rows[(league, season, label)] += 1; take += 1
            day = row["fixture"]["date"][:10]
            first[(league, season)] = min(first.get((league, season), day), day); last[(league, season)] = max(last.get((league, season), day), day)
        if take: pages.append((league, season, len(page), take, first[(league, season)], last[(league, season)], unit["raw_sha256"], unit["raw_location"]))
print("| 赛事 | 接口赛季 | 轮次（接口原文） | 场数 |\n| --- | --- | --- | ---: |")
for (league, season, label), count in sorted(rows.items(), key=lambda item: (list(LEAGUES.values()).index(item[0][0]), item[0][1], -item[1], item[0][2])):
    print(f"| {league} | {season} | `{label}` | {count} |")
print("合计", sum(rows.values()), {league: sum(c for (l, _, _), c in rows.items() if l == league) for league in LEAGUES.values()})
print()
print("| 赛事 | 接口赛季 | 页上几场 | 要补几场 | 最早一场 | 最晚一场 | 这一页的 SHA-256 | 存在哪 |\n| --- | --- | ---: | ---: | --- | --- | --- | --- |")
for p in pages: print("| " + " | ".join(str(x) for x in p[:6]) + f" | `{p[6]}` | `{p[7].removeprefix('release:')}` |")
print(); print("不收的：", dict(other)); print("状态：", dict(status))
