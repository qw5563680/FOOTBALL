"""离线试走：拿存档里的赛程页拼成三份「整季页」，在库的副本上走一遍新登记的三个联赛的对场。不联网。
用法：python -B try_link.py <工作目录（含 zucai.db）> <three.jsonl> <proved.json> <gap（加不加名单 0/1）>"""
import json, sys, sqlite3, datetime as D
from collections import Counter
from pathlib import Path
from zucai.sources.base import RawStore
from zucai import stats_context, stats_link
from zucai.sources.football_data import CONFIG_ROOT
work, pages, proved, with_names = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4] == "1"
LG = {40: "英冠", 62: "法乙", 71: "巴甲"}
fx = {}
for line in open(pages, encoding="utf-8"):
    r = json.loads(line)
    if r["id"] not in fx or fx[r["id"]]["cap"] < r["cap"]: fx[r["id"]] = r
raw = work / "raw"
if not raw.exists():
    store = RawStore(raw)
    for code in LG:
        rows = [dict(fixture=dict(id=r["id"], date=D.datetime.fromtimestamp(r["when"], D.timezone.utc).isoformat(), timestamp=r["when"], status=dict(short=r["st"])),
                     league=dict(id=code, season=r["season"], round=r["rnd"], name=LG[code]),
                     teams=dict(home=dict(id=r["h"][0], name=r["h"][1]), away=dict(id=r["a"][0], name=r["a"][1])))
                for r in fx.values() if r["lg"] == code]
        doc = dict(get="fixtures", parameters=dict(league=str(code), season="2026"), errors=[], results=len(rows), paging=dict(current=1, total=1), response=rows)
        store.save("api-football", "fixtures", json.dumps(doc).encode(), "json", captured_at=D.datetime(2026, 12, 27, 20, code % 60, tzinfo=D.timezone.utc),
                   url=f"https://v3.football.api-sports.io/fixtures?league={code}&season=2026", status_code=200)
if with_names:
    path = CONFIG_ROOT / "team_aliases/api_football.json"; al = json.loads(path.read_text(encoding="utf-8")); base = json.loads(json.dumps(al))
    usable = {int(p) for lg, es in al.items() if isinstance(es, dict) for p, e in es.items() if isinstance(e, dict) and e.get("status") in ("approved", "auto_verified") and "binding_scope" not in e}
    added = Counter()
    for key, (label, name, games) in json.load(open(proved, encoding="utf-8")).items():
        lg, pid = key.split(":")
        if int(pid) in usable: continue
        al.setdefault(lg, {})[pid] = dict(name=label, canonical=name, status="approved", binding_scope=dict(leagues=[lg], category="club/men/senior/first"),
            evidence=[dict(kind="trial")], approved_by="trial", approved_utc="2026-12-27T20:00:00Z", approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1"); added[lg] += 1
    path.write_text(json.dumps(al, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"); print("加了条目", dict(added), sum(added.values()))
con = sqlite3.connect(work / "zucai.db"); before = con.execute("select count(*) from apif_fixture_index").fetchone()[0]; con.close()
print("refresh_context 返回", stats_context.refresh_context(work / "zucai.db", raw, lambda p: str(p.relative_to(raw)), observed_utc="2026-12-27T20:30:00+00:00"))
con = sqlite3.connect(work / "zucai.db"); after = con.execute("select count(*) from apif_fixture_index").fetchone()[0]
print("索引行", before, "→", after); print(con.execute("select league, season, count(*) from apif_fixture_index where league in ('英冠','法乙','巴甲') group by 1,2").fetchall())
print(con.execute("select m.source, i.league, count(*) from apif_fixture_index i join matches m using (match_id) where i.league in ('英冠','法乙','巴甲') group by 1,2").fetchall()); con.close()
import csv
rows = list(csv.DictReader(open(work / "state/audit/stats_link_audit.csv", encoding="utf-8")))
print("审计", Counter((r["league"], r["outcome"], r["reason"]) for r in rows if r["league"] in LG.values()))
if with_names: path.write_text(json.dumps(base, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
