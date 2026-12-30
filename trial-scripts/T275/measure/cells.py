"""联赛的平局差在哪几格、哪几个半年：新模型照 T268、T269 出的表。cells.py <M.npz>"""
import sys
import numpy as np
Z=np.load(sys.argv[1]); M,h,a,L,mon=Z['M'],Z['h'],Z['a'],Z['L'],Z['mon']
half=np.array([x[:4]+('上' if x[5:7]<'07' else '下') for x in mon])
def cell(m,i,j): r=int(((h==i)&(a==j)&m).sum()); e=M[m,i,j].sum(); return f'{i}:{j} {r}/{e:.0f}={r/e:.2f}'
print('联赛',int(L.sum()),'｜',' '.join(cell(L,i,i) for i in range(5)),'｜平一共',int(((h==a)&L).sum()),round(sum(M[L,i,i].sum() for i in range(10))))
print('别的比分',' '.join(cell(L,*c) for c in ((1,0),(0,1),(2,0),(0,2),(2,1),(1,2),(3,0),(0,3),(3,1),(1,3),(3,2),(2,3))))
for s in sorted(set(half)): m=L&(half==s); print(s,int(m.sum()),' '.join(cell(m,i,i) for i in range(4)))
m=L&(mon>='2024-01'); hi=((h==a)&(h>=2)); print('2024 起 2:2 以上',int((hi&m).sum()),round(sum(M[m,i,i].sum() for i in range(2,10)),1),'1:1 以下',int(((h==a)&(h<2)&m).sum()),round(M[m,0,0].sum()+M[m,1,1].sum(),1))
