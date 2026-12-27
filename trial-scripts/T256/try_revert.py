"""退回以后，新登记的联赛留在库里的技术行、伤停行还读不读得回。离线小样本。
用法：python -B try_revert.py <build|check> <目录> <程序根目录> [move]"""
import json, sqlite3, sys
from pathlib import Path
mode, work, root = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
moved = len(sys.argv) > 4
FIX = root / "data/fixtures/t38"
db = work / "feeds.db"
if mode == "build":
    from zucai.db import get_engine, init_db, session_scope
    from zucai.injuries_storage import ingest_injuries
    from zucai.kickoff_moves import move_kickoff
    from zucai.models import ApifFixtureIndex, Match, Team
    from zucai.sources.apif_stats import instant
    from zucai.sources.base import RawStore
    e = get_engine(db); init_db(e)
    text = (FIX / "injuries_context.json").read_text(encoding="utf-8")
    ctx = json.loads(text.replace("英超", "英冠"))
    with session_scope(e) as s:
        s.add_all(Team(**r) for r in ctx["teams"]); s.flush()
        s.add_all(Match(**r) for r in ctx["matches"]); s.flush()
        for r in ctx["indices"]:
            r = dict(r, provider_league_id=40)
            s.add(ApifFixtureIndex(**r, captured_utc="2024-08-01T00:00:00Z", available_utc=None, availability_basis="backfilled",
                raw_sha256="a"*64, raw_location="fixture-context", parser_version="t38-test",
                evidence=dict(fixture=dict(fixture=dict(id=int(r["provider_fixture_id"]), date=r["kickoff_utc"], status=dict(short="NS")),
                    league=dict(id=40, season=2024), teams=dict(home=dict(id=r["home_provider_id"]), away=dict(id=r["away_provider_id"]))))))
    doc = json.loads((FIX / "injuries.json").read_text(encoding="utf-8"))
    doc["parameters"]["league"] = "40"
    for r in doc["response"]: r["league"]["id"] = 40
    raw = RawStore(work / "raw").save("api-football", "injuries", json.dumps(doc).encode(), "json", captured_at=instant("2024-09-09T10:00:00Z"), status_code=200,
        url="https://v3.football.api-sports.io/injuries?league=40&season=2024")
    print("入库", ingest_injuries(db, raw, league_id=40, season=2024, daily=True))
    if moved:
        with session_scope(e) as s:
            for m in s.query(Match).all():
                if m.status == "scheduled":
                    move_kickoff(s, m, "2024-09-14T12:00:00Z", "scheduled", writer="trial", captured_utc="2024-09-09T12:00:00Z"); print("改期", m.match_id)
    e.dispose()
con = sqlite3.connect(db)
print("索引", con.execute("select league, count(*) from apif_fixture_index group by 1").fetchall(), "伤停", con.execute("select league, match_id is not null, count(*) from match_injuries group by 1,2").fetchall())
from zucai.stats_archive import check_stats
try: print(root.name, "读回检查", check_stats(con))
except Exception as x: print(root.name, "读回检查 拦下", type(x).__name__, str(x)[:300])
