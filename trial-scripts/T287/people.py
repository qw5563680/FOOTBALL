"""人员数据（阵容、转会、教练）现在归到哪支队：每一行过一遍程序自己的 annotate_team_ownership。
用法：people.py <库（会往里装人员行）> <对照表 api_football.json> <人员分片目录> <出口.json>"""
import collections, json, sqlite3, sys, time
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from zucai.stats_people_identity import PeopleIdentity, annotate_team_ownership
from zucai.stats_people_rows import restore_people_rows
from zucai.stats_people_store import PEOPLE_COLUMNS

db, aliases, cache, out = sys.argv[1:5]
t = time.time()
print("装进去的行", restore_people_rows(db, release=None, shard_cache=Path(cache)), round(time.time() - t), "秒")
uri = Path(db).resolve(strict=True).as_uri() + "?mode=ro"
engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
tally, detail = collections.Counter(), collections.defaultdict(collections.Counter)
with Session(engine) as session:
    session.connection().exec_driver_sql("BEGIN")
    resolver = PeopleIdentity(session, aliases_path=aliases)
    print("依据有效", not resolver.invalid, "；按赛事并队记录", len(resolver.scoped), "；普通并队记录", len(resolver.ordinary), "；竞彩定名", len(resolver.jc))
    raw = session.connection().connection.driver_connection
    for table, columns in PEOPLE_COLUMNS.items():
        n = 0
        for values in raw.execute(f"SELECT {','.join(columns)} FROM {table}"):
            row = dict(zip(columns, values)); n += 1
            annotate_team_ownership(resolver, table, row)
            for prefix in ("from_", "to_") if table == "player_transfers" else ("",):
                code = row[f"{prefix}team_resolution_code"] or "认得"
                tally[table, prefix, code] += 1
                detail[f"{table}|{prefix}|{row[prefix + 'provider_team_id']}|{row[prefix + 'team_id']}"][f"{row[f'current_{prefix}team_id']}|{code}"] += 1
        print(table, n, "行")
for k in sorted(tally): print("  ", *k, tally[k])
json.dump({"tally": {"|".join(k): v for k, v in tally.items()}, "detail": detail}, open(out, "w", encoding="utf-8"), ensure_ascii=False)
print("用时", round(time.time() - t), "秒")
