"""批准「国际友谊赛」里的俱乐部以后，它们的杯赛组会变成什么（只看，不写库）"""
import json,sys,sqlite3,pathlib,collections
sys.path.insert(0,sys.argv[1]+"/src")
from zucai.identity_inventory import inventory
al=json.loads(pathlib.Path(sys.argv[1]+"/data/team_aliases/api_football.json").read_bytes())
q=sqlite3.connect("file:a/zucai.db?mode=ro",uri=True); inv=inventory(q,al)
want={"1605","1615","1616","2523","2746","64","1612","4220"}
for r in inv.clubs.review_rows():
    if r["provider_team_id"] in want: print(r["league"],r["provider_team_id"],r.get("canonical"),r["section"],r["reason"],len(r["matches"]))
