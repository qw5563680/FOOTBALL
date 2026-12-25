"""第 28 件加 5 条：英甲／谢周三 74、米尔顿 1348、奥德汉姆 1349、布莱克浦 1356、诺茨郡 1376。
证据两块：① 同一个接口队号在英锦标赛的见证（照抄本批英锦标赛那一条）；② 撞车那几对比赛逐对写明（库里的行＋怎么看的）。
用法：mk_l1.py <draft45> <draft3> <feeds.db> <主干 api_football.json> <pub 目录> <out.json>"""
import copy, hashlib, json, sqlite3, sys
from datetime import datetime
d = {}
for p in sys.argv[1:3]:
    for lg, ent in json.load(open(p, encoding="utf-8")).items():
        d.setdefault(lg, {}).update(ent)
db = sqlite3.connect("file:" + sys.argv[3] + "?mode=ro&immutable=1", uri=True)
main = json.load(open(sys.argv[4], encoding="utf-8")); pub = sys.argv[5]
assert "英甲" not in main, "主干已有英甲条目"
name = dict(db.execute("select id, name from teams")); rid = {v: k for k, v in name.items()}
res = dict(db.execute("select match_id, home_goals || ':' || away_goals from results"))
ts = lambda s: datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")
def row(mid):
    r = db.execute("select match_id, league, kickoff_utc, home_team_id, away_team_id, status from matches where match_id=?", (mid,)).fetchone()
    assert r, mid
    return dict(match_id=r[0], league=r[1], kickoff_utc=r[2], home=name[r[3]], away=name[r[4]], status=r[5], score=res.get(r[0]))
sha = lambda f: hashlib.sha256(open(pub + "/" + f, "rb").read()).hexdigest()
SW = dict(url="https://en.wikipedia.org/wiki/2011–12_Sheffield_Wednesday_F.C._season", fetched_utc="2026-12-24T22:56Z", raw_sha256=sha("2011___12_Sheffield_Wednesday_F_C__seaso.txt"),
          says="2011-08-11 19:45 联赛杯第一轮 Sheffield Wednesday 0–0 Blackpool（加时，点球 4–2）；2011-08-13 15:00 英甲第 2 轮 Bournemouth 2–0 Sheffield Wednesday")
OL = dict(url="https://en.wikipedia.org/wiki/2011–12_Oldham_Athletic_A.F.C._season", fetched_utc="2026-12-24T22:57Z", raw_sha256=sha("oldham_1112.txt"),
          says="2012-04-07 15:00 英甲第 41 轮 Oldham Athletic 0–1 Charlton Athletic；2012-04-09 12:45 英甲第 42 轮 Sheffield Wednesday 3–0 Oldham Athletic")
PLAYED = "两场都踢完了，都在接口同一个队号名下；公开资料查到这两场的日期、对手、比分，和库里一样。是真的不到 48 小时踢了两场，不是两支队记在一个编号下。"
FUTURE = "两场都还没踢（库里是 scheduled），都在接口同一个队号名下，是接口自己排的赛程；杯赛和联赛排到了一起，哪一场改期等接口更新。不是两支队记在一个编号下（「以后会改期」是 Claude 的推断）。"
PAIRS = {"74": [(43.25, "apif:455684", "apif:460698", PLAYED, SW)], "1349": [(45.75, "apif:461173", "apif:461178", PLAYED, OL)],
         "1348": [(0.0, "apif:1564518", "apif:1654641", FUTURE, None)], "1376": [(0.0, "apif:1564519", "apif:1654631", FUTURE, None)],
         "1356": [(0.75, "apif:1661446", "apif:1564326", FUTURE, None), (19.0, "apif:1564512", "apif:1654624", FUTURE, None)]}
out = {"英甲": {}}
for pid, pairs in PAIRS.items():
    src = d["英锦标赛"][pid]; w = copy.deepcopy(src["evidence"][0])
    prov = rid["apif:team:" + pid]; assert str(prov) == w["provisional_team_row_id"], (pid, prov)
    assert name[int(w["project_team_id"])] == src["canonical"]
    w["witness_league"] = "英锦标赛"
    w["note"] = "英甲没有竞彩卖过的比赛，找不到本赛事的见证；这里的见证是同一个接口队号 " + pid + " 在英锦标赛的比赛，照抄本批「英锦标赛／" + pid + "」那一条。原注：" + w["note"]
    rows = []
    for hours, a, b, review, source in pairs:
        ra, rb = row(a), row(b)
        got = abs((ts(rb["kickoff_utc"]) - ts(ra["kickoff_utc"])).total_seconds()) / 3600
        assert abs(got - hours) < 1e-9, (pid, got, hours)
        me = "apif:team:" + pid
        assert all(me in (r["home"], r["away"]) for r in (ra, rb)), (pid, ra, rb)
        item = dict(hours=hours, matches=[ra, rb], review=review)
        if source: item["public_source"] = source
        rows.append(item)
    clash = dict(kind="clash_reviewed", rule="T209 第 2 条「撞车」：认成同一支以后有两场开球相差不到 48 小时；程序不自己认，交给人看",
                 counted_by="审查窗口 12-25 用程序自己的 ClubIndex 跑的（主干 99674795）；Claude 另从库里数过，一样。这支队不到 48 小时的就是下面这几对，没有别的",
                 db_commit="b9b713f8（比赛、赛果、球队三张表）", pairs=rows)
    out["英甲"][pid] = dict(binding_scope={"category": "club/men/senior/first", "leagues": ["英甲"]}, canonical=src["canonical"], evidence=[w, clash], name=src["name"], status="proposed")
    print(pid, src["canonical"], [(r["hours"], [m["match_id"] + " " + m["league"] + " " + m["kickoff_utc"][:16] + " " + m["status"] + " " + str(m["score"]) for m in r["matches"]]) for r in rows])
text = json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
open(sys.argv[6], "w", encoding="utf-8").write(text)
print("5 条 字节", len(text.encode()), "sha256", hashlib.sha256(text.encode()).hexdigest())
