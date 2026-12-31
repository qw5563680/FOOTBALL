"""读 fitg7 这一类出口：每样比底子、每样比第二样。每 100 场差多少（负＝更准），按周整块重抽 2,000 次。用法：sumany.py <table.npz> <出口.pkl> <比谁> <谁> [<谁>…]"""
import sys,pickle,numpy as np
T=np.load(sys.argv[1]); Z=pickle.load(open(sys.argv[2],"rb")); idx=Z["idx"]; day=T["day"].astype("datetime64[D]").astype(int)[idx]; wk=(day+3)//7; lg=T["league"].astype(bool)[2*idx]; own,kn=Z["own"],Z["kn"]
h,a=own[2*idx],own[2*idx+1]; both=(kn[2*idx]+kn[2*idx+1])==2; mo=T["day"].astype("datetime64[M]").astype(int)[idx]%12+1
big=both&(np.maximum(h.max(1),a.max(1))>=2); cuts={"全部":np.ones(len(idx),bool),"联赛":lg,"杯赛欧战国家队":~lg,"联赛、有数":both&lg,"杯赛欧战、有数":both&~lg,"有一边走或来 2 个以上":big}
def line(d,m):
    rng=np.random.default_rng(20261230); d=d[m]; w=wk[m]; u,inv=np.unique(w,return_inverse=True); s=np.bincount(inv,d); c=np.bincount(inv); r=rng.integers(0,len(u),(2000,len(u))); b=s[r].sum(1)/c[r].sum(1); return f"{100*d.mean():+.3f} ({100*np.quantile(b,.025):+.3f}, {100*np.quantile(b,.975):+.3f})"
old=sys.argv[3]
for new in sys.argv[4:]:
    print("==",new,"比",old)
    for n,m in cuts.items(): print("  ",n,int(m.sum()),"胜平负",line(Z["res"][new][:,0]-Z["res"][old][:,0],m),"比分",line(Z["res"][new][:,1]-Z["res"][old][:,1],m),"进球",line(Z["pois"][new]-Z["pois"][old],m))
