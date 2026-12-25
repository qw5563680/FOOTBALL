"""两份库逐项比：比赛的主客队、球队表。"""
import sqlite3,sys,collections
def load(p):
    q=sqlite3.connect(f"file:{p}?mode=ro",uri=True)
    return dict((r[0],r[1:]) for r in q.execute("select id,name,aliases from teams")), dict((r[0],r[1:]) for r in q.execute("select match_id,source,league,home_team_id,away_team_id,kickoff_utc,status from matches"))
ta,ma=load(sys.argv[1]); tb,mb=load(sys.argv[2])
print("比赛",len(ma),len(mb),"不同",sum(ma.get(k)!=mb.get(k) for k in ma.keys()|mb.keys()))
print("球队",len(ta),len(tb),"不同",sum(ta.get(k)!=tb.get(k) for k in ta.keys()|tb.keys()))
d=[k for k in ma if ma[k]!=mb.get(k)]
print([ (k,ma[k],mb.get(k)) for k in d[:8]])
d=[k for k in ta.keys()|tb.keys() if ta.get(k)!=tb.get(k)]; print([(k,ta.get(k),tb.get(k)) for k in d[:6]])
