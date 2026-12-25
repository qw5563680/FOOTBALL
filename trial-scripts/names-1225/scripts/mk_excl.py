"""德岛那一场（日天皇杯／299／apif:861751）的排除条目草稿，格式照主干 data/api_football/identity_exclusions.json。只写文件。
用法：mk_excl.py <toku.json> <two.txt（赛事编号 原件路径 sha）> <天皇杯原件> <日乙原件> <feed_manifest.json> <数据提交号> <out.json>"""
import hashlib
import json
import sys

tp, twop, cupp, j2p, fm, commit, outp = sys.argv[1:8]
t = json.load(open(tp, encoding="utf-8"))
two = {}
for line in open(twop, encoding="utf-8"):
    code, path, sha = line.split()
    two[code] = (path, sha)
assert hashlib.sha256(open(cupp, "rb").read()).hexdigest() == two["102"][1]
assert hashlib.sha256(open(j2p, "rb").read()).hexdigest() == two["99"][1]
manifest = hashlib.sha256(open(fm, "rb").read()).hexdigest()
cup = {r["fixture_id"]: r for r in t["cup_299"]}
j2 = {r["fixture_id"]: r for r in t["j2_299_near"]}
a, b, c = cup[861751], cup[862888], j2[837710]
assert a["home"] == "15215 Fukuyama City" and a["away"] == "299 Tokushima Vortis" and a["goals"] == [3, 2] and a["status"] == "FT" and a["round"] == "1st Round"
assert b["home"] == "299 Tokushima Vortis" and b["away"] == "15215 Fukuyama City" and b["goals"] == [2, 1] and b["status"] == "FT" and b["round"] == "2nd Round"
assert c["home"] == "299 Tokushima Vortis" and c["kickoff_utc"][:16] == "2022-05-21T05:00" and a["kickoff_utc"][:16] == "2022-05-22T04:00"
assert [r["fixture_id"] for r in t["cup_15215"]] == [861751, 862888]
d = t["cup_days"]
assert d["2022-05-21"] == dict(fixtures=9, with_j2_team=0, rounds=["1st Round"]) and d["2022-05-22"] == dict(fixtures=15, with_j2_team=1, rounds=["1st Round"]) and d["2022-06-01"]["fixtures"] == 29 and d["2022-06-01"]["with_j2_team"] == 13


def fx(r, kind, code, note):
    path, sha = two[code]
    return dict(kind=kind, match_id="apif:%d" % r["fixture_id"], raw_path=path, raw_sha256=sha, request={"league": code, "season": "2022"},
                kickoff_utc=r["kickoff_utc"][:19] + "Z", competition=r["competition"], round=r["round"], status=r["status"], home=r["home"], away=r["away"],
                goals=r["goals"], extratime=r["extratime"], penalty=r["penalty"], venue=r["venue"], note=note)


assert a["kickoff_utc"].endswith("+00:00") and b["kickoff_utc"].endswith("+00:00") and c["kickoff_utc"].endswith("+00:00")
rec = {
    "league": "日天皇杯",
    "team_id": "299",
    "match_ids": ["apif:861751"],
    "reason": "接口编号 299 在日天皇杯名下混进了 1 场第一轮比赛（2022-05-22 客场 2-3 输给 Fukuyama City），不是德岛漩涡（Tokushima Vortis）：德岛漩涡那一季从第二轮打起，对手正是第一轮赢球的 Fukuyama City",
    "evidence": [
        dict(kind="archive_snapshot", data_branch_commit=commit, feed_manifest_sha256=manifest,
             note="证据全部出自数据分支这一版里的接口原件（断网读取，零请求）；比赛编号、原件路径和哈希可逐条复查。原件哈希和各批目录 backfill.json 里写的一样。"),
        fx(a, "archived_fixture", "102", "2022 赛季第一轮，挂在 299 名下的这支队客场 2-3 输给 Fukuyama City，被淘汰；场地 EDION Stadium（不是德岛的主场）。"),
        fx(b, "same_season_conflict", "102", "同一赛季、同一编号 06-01 又打第二轮，主场 2-1 赢了同一个对手 Fukuyama City；第一轮已被淘汰的队不可能再出场，第一轮赢球的 Fukuyama City 第二轮碰的才是德岛漩涡。Fukuyama City（15215）这一季在天皇杯只有这两场。"),
        fx(c, "short_rest", "99", "前一天 05:00Z 德岛漩涡在主场踢日乙第 17 轮，离 05-22 04:00Z 那场只隔 23 小时，又不在同一个地方。"),
        dict(kind="round_entry", raw_path=two["102"][0], raw_sha256=two["102"][1], request={"league": "102", "season": "2022"},
             note="第一轮 2022-05-21、05-22 一共 24 场，带日乙球队编号的只有这 1 场；日乙球队第二轮才进：06-01 的 29 场里 13 场带日乙球队（日乙 22 支队的编号取自日乙 2022 原件）。",
             first_round={"2022-05-21": d["2022-05-21"], "2022-05-22": d["2022-05-22"]}, second_round={"2022-06-01": d["2022-06-01"]}),
    ],
}
text = json.dumps(rec, ensure_ascii=False, indent=2) + "\n"
open(outp, "w", encoding="utf-8").write(text)
print("排除条目草稿 字节", len(text.encode()), "sha256", hashlib.sha256(text.encode()).hexdigest())
