"""挑几场老比赛（2025-08 以前），印出程序认的「谁走了、谁来了、各踢多少」，给单子当对数用。只读、断网，不看准不准。
用法：python -B examples.py <src> <库（旁边要有转会名单）> <出口.json>"""
import sys,time,json,sqlite3
sys.path.insert(0,sys.argv[1])
from pathlib import Path
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_check as H, history, t164_context
from zucai.predict.goal_pricing.t164_expected_lineup import ExpectedLineups
db=Path(sys.argv[2]); cutoff=utc('2025-08-01T00:00:00Z'); say=lambda *a: print(*a,flush=True); t0=time.time()
corpus=history.load_corpus(db,with_absences=True); rows=t164_context.full_history(corpus,cutoff,neutral_venues=H.NeutralVenues.read()); say('读库',round(time.time()-t0),'秒',len(rows),'场')
players=H.PlayerHistory.read(db,full_metrics=True); moves=players.transfers; lineups,memo=ExpectedLineups(players,rows,cutoff,None,{},{}),{}; say('球员',round(time.time()-t0),'秒')
link=sqlite3.connect(db.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
teams=dict(link.execute('select id,name from teams').fetchall()); out=[]
for row in rows:
    at=row['kickoff_utc']
    if not (utc('2024-08-01T00:00:00Z')<=at<cutoff) or row['league'] not in {'英超','意甲','西甲','德甲','法甲','英冠','英足总杯','英联赛杯','欧冠','欧罗巴','欧协联','德国杯','意大利杯','法国杯','西国王杯'}: continue
    for side in ('home','away'):
        team=row[f'{side}_id']; games=lineups.recent(team,at); gone=moves.gone(team,at,games); values,who=moves.evidence(team,at,games,gone,None,lineups.recent,memo)
        if values['left_minutes'] is not None: out.append(dict(match=row['match_id'],league=row['league'],kickoff=at.isoformat(),side=side,team=teams.get(team,team),rival=teams.get(row['away_id' if side=='home' else 'home_id']),left=values['left_minutes'],joined=values['joined_minutes'],who=who))
import zstandard,io
folder=db.parent/'state'; names={}
for shard in sorted(folder.glob('*.jsonl.zst')):
    with shard.open('rb') as f:
        for line in io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(f),encoding='utf-8'):
            row=json.loads(line); names[row[0]]=row[1]
say('名字',len(names))
for o in out:
    for men in o['who'].values():
        for m in men: m['name']=names.get(m['player_id'])
json.dump(out,open(sys.argv[3],'w'),ensure_ascii=False); say('队次',len(out),round(time.time()-t0),'秒')
