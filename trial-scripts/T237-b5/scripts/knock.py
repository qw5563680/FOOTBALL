"""「淘汰了又出现」4 组和 2939：按赛季、按时间列这支队在这个杯赛的每一场（轮次、比分、点球）。只读。
用法：python3 -I knock.py <数据目录> <赛事> <接口编号> [从哪年] [到哪年]"""
import collections, csv, json, sys
d, league, pid = sys.argv[1:4]; lo = int(sys.argv[4]) if len(sys.argv) > 4 else 0; hi = int(sys.argv[5]) if len(sys.argv) > 5 else 9999
rounds = {r[0]: r[3] for r in map(json.loads, open(d + "/match_rounds.jsonl", encoding="utf-8"))}
score = {r[0]: f"{r[1]}:{r[2]}" for r in map(json.loads, open(d + "/results.jsonl", encoding="utf-8"))}
status = {r[0]: r[7] for r in map(json.loads, open(d + "/matches.jsonl", encoding="utf-8"))}
rows = [r for r in csv.DictReader(open(d + "/apif_identity_matches.csv", encoding="utf-8")) if r["league"] == league and pid in (r["home_provider_id"], r["away_provider_id"]) and lo <= int(r["season"]) <= hi]
for r in sorted(rows, key=lambda r: r["kickoff_utc"]):
    m = "apif:" + r["provider_match_id"]
    print(r["season"], m, r["kickoff_utc"][:16], rounds.get(m), f"{r['home']}({r['home_provider_id']})–{r['away']}({r['away_provider_id']})", score.get(m) or status.get(m) or "库里没有")
