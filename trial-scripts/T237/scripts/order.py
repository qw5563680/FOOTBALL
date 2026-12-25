"""副本上试：杯赛那一步先并、还是 111 条先并，最后并出来的一不一样。杯赛那一步只用「撞车」一关代替三关。只写自己的副本。"""
import sys,time,pathlib,collections
from zucai import identity_clubs as C
from zucai.sources import apif_reconcile as R
old=C.ClubIndex.decide
def decide(self,league,pid,games):
    row=old(self,league,pid,games)
    if row.get("section")=="cup_wait":
        if row["clash"]: return C.label(row,"collision",C.CLASHED)
        row["source_entry"]=self.aliases[row["sources"][0]["league"]][pid]
        return C.label(row,"automatic",C.AUTO)
    return row
C.ClubIndex.decide=decide
db=pathlib.Path(sys.argv[1]); 
for i in range(int(sys.argv[2])):
    t=time.time(); r=R.reconcile(db,f"order-{sys.argv[3]}-{i}")
    print(sys.argv[3],i,{k:r[k] for k in("merged_teams","rekeyed_matches","deleted_teams","skipped_conflicts","status")},round(time.time()-t,1),"秒",flush=True)
    if not r["rekeyed_matches"]: break
