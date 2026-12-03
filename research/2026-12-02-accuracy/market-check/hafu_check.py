import pickle, sqlite3, collections, json, math
import numpy as np
SP="/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad"
recs=pickle.load(open(f"{SP}/mkt/recs.pkl","rb"))
lab={"hh":"胜/胜","hd":"胜/平","ha":"胜/负","dh":"平/胜","dd":"平/平","da":"平/负","ah":"负/胜","ad":"负/平","aa":"负/负"}
R=[r for r in recs if r['mhafu'] and r['khafu']]
n=len(R)
print(f"== 半全场 9 个结果：模型平均概率 / 竞彩平均概率 / 实际比例（{n} 场）==")
for k in ["hh","hd","ha","dh","dd","da","ah","ad","aa"]:
    m=np.mean([r['mhafu'][k] for r in R]); q=np.mean([r['khafu'][k] for r in R]); a=sum(r['actual_hafu']==k for r in R)
    print(f" {lab[k]}: 模型 {m:5.1%}  竞彩 {q:5.1%}  实际 {a/n:5.1%} ({a})")
ht=lambda d,x: sum(v for k,v in d.items() if k[0]==x)
for x,name in (("h","半场主队领先"),("d","半场平"),("a","半场客队领先")):
    print(f" {name}: 模型 {np.mean([ht(r['mhafu'],x) for r in R]):5.1%} 竞彩 {np.mean([ht(r['khafu'],x) for r in R]):5.1%} 实际 {sum(r['actual_hafu'][0]==x for r in R)/n:5.1%}")
# calibration bucket 30-35 detail
b=[(r['match_id'],k,round(p,3),r['actual_hafu']) for r in R for k,p in r['mhafu'].items() if 0.30<=p<0.35]
print(" 模型给 30–35% 的选项:",collections.Counter(k for _,k,_,_ in b), "命中", sum(k==a for _,k,_,a in b), "/", len(b))
# shares used in production
cache={}
scored=[json.loads(l) for l in open(f"{SP}/scored.jsonl")]
# core assumption on history: given final score, how often HT score was X
c=sqlite3.connect(f"file:{SP}/t110pack/t110-input/zucai.db?mode=ro&immutable=1",uri=True)
rows=c.execute("""select r.home_goals,r.away_goals,r.ht_home_goals,r.ht_away_goals from matches m join results r on r.match_id=m.match_id
 where m.league in ('英超','西甲','意甲','德甲','法甲','荷甲','葡超','英冠') and r.ht_home_goals is not null and m.kickoff_utc>='2019-07-01'""").fetchall()
print(f"\n== 历史 8 个联赛 {len(rows)} 场：已知终场比分时，半场比分的分布（实际 vs 模型的「每个进球 44% 落在上半场」假设）==")
tot_ht=sum(r[2]+r[3] for r in rows); tot=sum(r[0]+r[1] for r in rows); s=tot_ht/tot
print(f" 上半场进球占比 {s:.3f}")
for fh,fa in [(1,0),(1,1),(2,1),(2,0)]:
    sub=[r for r in rows if (r[0],r[1])==(fh,fa)]
    cnt=collections.Counter((r[2],r[3]) for r in sub)
    def binom(n,k): return math.comb(n,k)*s**k*(1-s)**(n-k)
    parts=[]
    for (hh,ha),v in sorted(cnt.items()):
        model=binom(fh,hh)*binom(fa,ha)
        parts.append(f"{hh}:{ha} 实际{v/len(sub):.0%}/假设{model:.0%}")
    print(f" 终场 {fh}:{fa}（{len(sub)} 场）: "+"；".join(parts))
# HT result given final result, history
for fr in ("h","d","a"):
    sub=[r for r in rows if (r[0]>r[1] and fr=="h") or (r[0]==r[1] and fr=="d") or (r[0]<r[1] and fr=="a")]
    cnt=collections.Counter(("h" if r[2]>r[3] else "d" if r[2]==r[3] else "a") for r in sub)
    print(f" 终场{'主胜' if fr=='h' else '平' if fr=='d' else '客胜'}（{len(sub)}）：半场 主领先 {cnt['h']/len(sub):.0%} 平 {cnt['d']/len(sub):.0%} 客领先 {cnt['a']/len(sub):.0%}")
