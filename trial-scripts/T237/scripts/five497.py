"""#497 的 26 条先装上、那 5 支正式球队还没建的时候，入库那一步收不收（只看）。"""
import sys,json; from pathlib import Path
sys.path.insert(0,sys.argv[1]+"/src")
from zucai.db import get_engine,session_scope
from zucai.sources import apif_ingest as A, fdorg_ingest as F
db=Path(sys.argv[2]); D=Path(sys.argv[3]); a=json.loads((D/"p497_api_football.json").read_bytes()); f=json.loads((D/"p497_football_data_org.json").read_bytes())
five=[("BSC Young Boys",1871,565),("Antwerp",1864,740),("Shakhtar Donetsk",1887,550),("Qarabag",611,556),("Pafos",11034,3403)]; four=[("贝红星",7283,598),("布斯巴达",907,628),("赫罗纳",298,547),("阿拉木图凯拉特",10601,664)]
with session_scope(get_engine(db)) as s:
    x,y=A._Teams(s,a),F._Teams(s,f)
    for n,fd,ap in five+four:
        r=[]
        for l in ("欧罗巴","欧协联","欧冠"):
            if str(ap) not in a.get(l,{}): r.append((l,"没有条目")); continue
            try: z=x.resolve(s,l,ap,kickoff_utc="2027-02-18T20:00:00+00:00"); r.append((l,"收",z.name))
            except Exception as e: r.append((l,"拒",str(e)))
        try: z=y.resolve(s,"欧冠",fd); g=("收",z.name)
        except Exception as e: g=("拒",str(e))
        print(n,"接口",r,"| football-data.org 欧冠",g)
    s.rollback()
