"""「要人看」那 20 组（撞车 16、淘汰了又出现 4）逐组列：把临时身份和正式球队并在一起看，隔 3 到 48 小时的每一对。只读，不联网。
用法：python3 -I near.py <数据目录> [小时数，默认 48]"""
import collections, csv, datetime as dt, json, sys
d = sys.argv[1]; LIMIT = float(sys.argv[2]) if len(sys.argv) > 2 else 48
GROUPS = {  # 核对窗口 #228 评论 8077005668 的〔撞〕〔淘〕
 "亚冠精英": [2939], "中北美冠": [1601, 1603, 9569], "挪威杯": [325], "日天皇杯": [279, 288], "瑞典杯": [2170, 2171, 2240],
 "英联赛杯": [74], "英足总杯": [1348, 1356, 1376], "荷兰杯": [203, 419, 422], "英锦标赛": [1359], "葡萄牙杯": [4716, 4724]}
teams = {r[0]: (r[1], json.loads(r[2])) for r in map(json.loads, open(d + "/teams.jsonl", encoding="utf-8"))}
review = {(r["league"], r["provider_team_id"]): r for r in csv.DictReader(open(d + "/apif_identity_review.csv", encoding="utf-8"))}
prov = {r["provider_match_id"]: r for r in csv.DictReader(open(d + "/apif_identity_matches.csv", encoding="utf-8"))}
score = {r[0]: f"{r[1]}:{r[2]}" for r in map(json.loads, open(d + "/results.jsonl", encoding="utf-8"))}
by = collections.defaultdict(list); rows = {}
for r in map(json.loads, open(d + "/matches.jsonl", encoding="utf-8")):
    rows[r[0]] = r; by[r[3]].append(r); by[r[4]].append(r)
prov_team = {t[0].split(":")[-1]: i for i, t in teams.items() if t[0].startswith("apif:team:")}
when = lambda r: dt.datetime.fromisoformat(r[5].replace("Z", "+00:00"))
def show(r):
    n = lambda i: teams[i][0]
    p = prov.get(r[0].split(":")[1]) if r[1] == "apif" else None
    return f"{r[0]} {r[2]} {r[5][:16]} {n(r[3])}–{n(r[4])}{'（'+p['home']+'–'+p['away']+'）' if p else ''} {score.get(r[0], r[7])}"
FORMAL = {2939: "利雅胜利", 1601: "多伦多", 1603: "温哥华", 9569: "纳什维尔", 325: "特罗姆瑟", 279: "札幌冈萨", 288: "名古屋鲸", 2170: "盖斯", 2171: "Varberg", 2240: "米亚尔比",
          74: "谢周三", 1348: "米尔顿", 1356: "布莱克浦", 1376: "诺茨郡", 203: "布雷达", 419: "阿尔梅勒", 422: "埃因", 1359: "Luton", 4716: "卡萨皮亚", 4724: "阿尔维卡"}
names = {v[0]: k for k, v in teams.items()}
for league, pids in GROUPS.items():
    for pid in pids:
        tid, home = prov_team.get(str(pid)), names[FORMAL[pid]]
        # 临时身份在所有赛事的比赛（那 111 条装上以后也会并过来）加正式球队全部；至少有一场是本组这个赛事的
        allr = sorted({r[0]: r for r in by[tid] + by[home]}.values(), key=when)
        mine = [r for r in by[tid] if r[2] == league]; ids = {r[0] for r in mine}
        print(f"## {league}/{pid} ＝{FORMAL[pid]}（库 {home}；临时 {tid}）本组 {len(mine)} 场；认队清单 {(review.get((league, str(pid))) or {}).get('reason')}")
        seen = set()
        for i, a in enumerate(allr):
            for b in allr[i + 1:]:
                gap = (when(b) - when(a)).total_seconds() / 3600
                if gap > LIMIT: break
                key = (a[5], b[5])
                if gap >= 3 and (a[0] in ids or b[0] in ids) and "cancelled" not in (a[7], b[7]) and key not in seen:
                    seen.add(key); print(f"   隔 {gap:.1f} 小时｜{show(a)}｜{show(b)}")
