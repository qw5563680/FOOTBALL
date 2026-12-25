"""副本上试：杯赛那一步只认「三关都过」那些组，跑全量并队。只写你给的那份副本。用法：go326.py <库> <gates3.py 写出来的清单>"""
import sys,time,pathlib,json
from zucai import identity_clubs as C
from zucai.sources import apif_reconcile as R
ok=set(json.load(open(sys.argv[2]))["再补写法"]); old=C.ClubIndex.decide
def decide(self,league,pid,games):
    row=old(self,league,pid,games)
    if row.get("section")=="cup_wait" and f"{league}/{pid}" in ok:
        row["source_entry"]=self.aliases[row["sources"][0]["league"]][pid]; return C.label(row,"automatic",C.AUTO)
    return row
C.ClubIndex.decide=decide
for i in range(3):
    t=time.time(); r=R.reconcile(pathlib.Path(sys.argv[1]),f"try326-{i}"); print(i,{k:r[k] for k in("merged_teams","rekeyed_matches","deleted_teams","skipped_conflicts","status")},round(time.time()-t,1),"秒",flush=True)
    if not r["rekeyed_matches"]: break
