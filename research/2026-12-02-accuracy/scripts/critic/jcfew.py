import sqlite3, sys, collections, bisect
from datetime import datetime, timedelta, timezone
db=sys.argv[1]
c=sqlite3.connect(f'file:{db}?mode=ro',uri=True)
def P(s):
    s=s.replace('Z','+00:00'); d=datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
INTL={'欧国联','欧冠','欧罗巴','欧协联','国际赛','亚冠精英','亚冠乙','亚洲杯','世预赛','解放者杯'}
rows=c.execute("select source, count(*), min(kickoff_utc), max(kickoff_utc) from matches group by source").fetchall()
print(rows)
jc=c.execute("select match_id, league, home_team_id, away_team_id, kickoff_utc from matches where source='jc' and kickoff_utc>='2026-08-01' and kickoff_utc<'2026-12-02'").fetchall()
print('jc rows', len(jc))
bymon=collections.Counter((k[:7]) for _,_,_,_,k in jc)
print(sorted(bymon.items()))
# team-league history (results with available_utc), dedup within 30h
hist=collections.defaultdict(list)
for mid, lg, h, a, k, av in c.execute("select m.match_id, m.league, m.home_team_id, m.away_team_id, m.kickoff_utc, r.available_utc from matches m join results r on r.match_id=m.match_id where r.home_goals is not null"):
    t=P(k)
    hist[(h,lg)].append(t); hist[(a,lg)].append(t)
dd={}
for key, ts in hist.items():
    ts.sort(); out=[]
    for t in ts:
        if out and (t-out[-1]).total_seconds()<30*3600: continue
        out.append(t)
    dd[key]=out
def cnt(team, lg, t):
    ts=dd.get((team,lg),[])
    lo=bisect.bisect_left(ts, t-timedelta(days=365)); hi=bisect.bisect_left(ts, t)
    return hi-lo
leagues=collections.Counter(lg for _,lg,_,_,_ in jc)
print(leagues.most_common(60))
stat=collections.defaultdict(lambda:[0,0])
for mid, lg, h, a, k in jc:
    if lg in INTL or '杯' in lg: continue
    t=P(k); n=min(cnt(h,lg,t), cnt(a,lg,t))
    m=k[:7]
    stat[m][0]+=1
    if n<10: stat[m][1]+=1
for m in sorted(stat): print(m, 'domestic jc', stat[m][0], 'fewdata(<10)', stat[m][1], '%.1f%%'%(100*stat[m][1]/max(1,stat[m][0])))
print('--- model domestic leagues only ---')
DOM={'德甲','意甲','西甲','英超','法甲','荷甲','葡超','英冠','瑞超','挪超','法乙','日职','芬超','巴甲','美职','韩职','澳超','沙职','德乙','荷乙'}
stat=collections.defaultdict(lambda:[0,0,0])
for mid, lg, h, a, k in jc:
    if lg not in DOM: continue
    t=P(k); n=min(cnt(h,lg,t), cnt(a,lg,t))
    m=k[:7]
    stat[m][0]+=1
    if n<10: stat[m][1]+=1
    if n<3: stat[m][2]+=1
for m in sorted(stat): print(m, 'domestic jc', stat[m][0], 'fewdata(<10)', stat[m][1], '(<3)', stat[m][2], '%.1f%%'%(100*stat[m][1]/max(1,stat[m][0])))
# per league in Sep-Oct
pl=collections.defaultdict(lambda:[0,0])
for mid, lg, h, a, k in jc:
    if lg not in DOM or not ('2026-09'<=k[:7]<='2026-10'): continue
    t=P(k); n=min(cnt(h,lg,t), cnt(a,lg,t))
    pl[lg][0]+=1; pl[lg][1]+= n<10
print(sorted(pl.items(), key=lambda x:-x[1][1]))
