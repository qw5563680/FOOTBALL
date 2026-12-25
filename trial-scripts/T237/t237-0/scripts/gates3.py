"""独立数「杯赛等轮次」各组过不过三关（T237「补充一」第 2、3 条写死的走法）。只读，不发请求。
用法：gates3.py <库> <放三个 csv 的目录：state/audit 的 apif_identity_matches、apif_held_unbound、apif_round_sources> <排除清单 json> <清单写到哪>
（PYTHONPATH 指到要用的那棵程序树：没装 111 条的是主干，装了的把两份 json 换掉）
第三个参数要和那棵树里的排除清单是同一份：撞车那一关直接用程序自己算的，它读的是树里那一份。
一组＝赛事＋接口编号；正式球队名下、临时身份名下的比赛都算，扣掉排除清单里这一组的场，取消的不算。
轮次：库里存的 → 同一场接口那一行的（库里：同一个编号、开球相差 3 小时以内）→ 押着没入库的那一行的（用这一组的编号挑，各份原件写法要正好一种）；都没有＝「没轮次」。
淘汰：同一届（接口自己写的赛季，没有才按日期）；小组赛那一档不算；同一轮对上两个以上对手的不算；两回合合计，打平看库里的点球，没有就不算证据；以后又有「轮次更后、开球也更晚」的比赛才算「又出现」。"""
import collections,csv,datetime as dt,json,pathlib,re,sqlite3,sys
from zucai.identity_inventory import inventory
from zucai.predict.goal_pricing.known_schedule import _PHASE_ROUND,_SECTION_GROUP,_round_order
csv.field_size_limit(10**9)
db=sqlite3.connect(f"file:{pathlib.Path(sys.argv[1]).resolve()}?mode=ro",uri=True); inv=inventory(db); A=pathlib.Path(sys.argv[2])
rows=[r for r in inv.clubs.review_rows() if r["section"]=="cup_wait"]; T=lambda k: dt.datetime.fromisoformat(k[:19])
season={}; span=collections.defaultdict(lambda:["9","0"])
for r in csv.DictReader(open(A/"apif_identity_matches.csv")):
    season["apif:"+r["provider_match_id"]]=r["season"]; s=span[r["league"],r["season"]]; s[0]=min(s[0],r["kickoff_utc"][:10]); s[1]=max(s[1],r["kickoff_utc"][:10])
lab={m:x for m,x in db.execute("select match_id,round_label from match_rounds") if x}
link={b:a for a,b in db.execute("select provider_match_id,counterpart_id from result_source_links")}
res={m:(h,a) for m,h,a in db.execute("select match_id,home_goals,away_goals from results")}
pens={m:(h,a) for m,h,a in db.execute("select match_id,home_penalties,away_penalties from match_shootouts")}
M={m:(s,l,h,a,k,st) for m,s,l,h,a,k,st in db.execute("select match_id,source,league,home_team_id,away_team_id,kickoff_utc,status from matches")}
by=collections.defaultdict(set)
for m,x in M.items(): by[x[2],x[1]].add(m); by[x[3],x[1]].add(m)
held=list(csv.DictReader(open(A/"apif_held_unbound.csv"))); ids={r["provider_match_id"] for r in held}; heldlab=collections.defaultdict(set)
for r in csv.DictReader(open(A/"apif_round_sources.csv")):
    for a,b in json.loads(r["observations"] or "[]"):
        if str(a) in ids and b: heldlab[str(a)].add(b)
excl={(x["league"],str(x["team_id"]),m) for x in json.loads(pathlib.Path(sys.argv[3]).read_text())["exclusions"] for m in x["match_ids"]}
own=lambda m: lab.get(m) or lab.get(link.get(m))
def edition(m):
    s=season.get(m) or season.get(link.get(m))
    if s: return s
    l,k=M[m][1],M[m][4][:10]; c=[s for (g,s),(a,b) in span.items() if g==l and a<=k<=b]; return c[0] if len(c)==1 else None
# 四项赛事补的写法，只对这一项赛事生效。Sectional 不能排 60–62：同一项赛事的「Group Stage - 10」就是 60
EXT={"英锦标赛":{"sectional quarter-finals":90,"sectional semi-finals":91,"sectional finals":92},"亚冠乙":{"zonal semi-finals":90,"zonal finals":91,"inter-zonal semi-finals":92,"inter-zonal finals":93}}
NUM={"日联赛杯":(r"1st round - (\d+)",30),"亚冠精英":(r"(?:league phase (?:west|east)|ranking of second-placed teams) - (\d+)",50)}
def order(l,x,ext):
    r=_round_order(x)
    if r is not None or not ext or not x: return r
    n=x.strip().lower()
    if l in NUM and (g:=re.fullmatch(NUM[l][0],n)): return NUM[l][1]+int(g.group(1))
    return EXT.get(l,{}).get(n)
def group(l,x):  # 是不是小组赛那一档：看写法，不看排的号
    n=x.strip().lower(); return bool(_PHASE_ROUND.fullmatch(n) or _SECTION_GROUP.fullmatch(n) or (l in NUM and re.fullmatch(NUM[l][0],n)))
out=collections.defaultdict(collections.Counter); passed=collections.defaultdict(set); why={}; how=collections.Counter()
for r in rows:
    l,pid=r["league"],str(r["provider_team_id"]); key=f"{l}/{pid}"; X={m for a,b,m in excl if (a,b)==(l,pid)}; F=r["canonical_team_row_id"]
    tmp={t for t,p in inv.split.items() if str(p)==pid}; team={F}|tmp; al={m for t in team for m in by[t,l]}-X; al={m for m in al if M[m][5]!="cancelled"}
    api=[m for m in al if M[m][0]=="apif" and own(m)]; L={}
    for m in al:
        x=own(m); w="库里存的"
        if not x:
            t=next((y for y in api if abs(T(M[y][4])-T(M[m][4]))<=dt.timedelta(hours=3)),None); x=t and own(t); w="同一场接口那一行"
        if not x:
            h=[q["provider_match_id"] for q in held if m in json.loads(q["candidates"] or "[]") and pid in (q["home_provider_id"],q["away_provider_id"])]
            c=set().union(*(heldlab[i] for i in h)) if h else set(); x=next(iter(c)) if len(c)==1 else None; w="押着没入库的那一行"
        if x: L[m]=x; how[w]+=1
    no=len(al)-len(L); clash=bool(r.get("clash"))
    for step in ("现在","补瑞典杯","再补写法"):
        ext=step=="再补写法"; O={m:order(l,x,ext) for m,x in L.items()}; bad=any(o is None for o in O.values()); G=collections.defaultdict(list); ko=[]
        for m,o in O.items():
            if o is not None and edition(m) is not None: G[edition(m)].append(m)
        for s,g in G.items():
            tie=collections.defaultdict(lambda:collections.defaultdict(list))
            for m in g:
                if not group(l,L[m]): tie[O[m]][M[m][3] if M[m][2] in team else M[m][2]].append(m)
            for o,opp in tie.items():
                if len(opp)>1: continue
                q=next(iter(opp.values()))
                if any(m not in res for m in q): continue
                d=pk=0
                for m in q:
                    sg=1 if M[m][2] in team else -1; d+=sg*(res[m][0]-res[m][1]); pk=sg*(pens[m][0]-pens[m][1]) if m in pens else pk
                if d<0 or (d==0 and pk<0):
                    end=max(M[m][4] for m in q); z=[m for m in g if O[m]>o and M[m][4]>end]
                    if z: ko.append((s,sorted(q),sorted(z)[:2]))
        nn=bool(no) and not (step!="现在" and l=="瑞典杯"); ok=not(nn or bad or clash or ko)
        for k,v in {"组":1,"没轮次":nn,"排不出先后":bad,"撞车":clash,"淘汰":bool(ko),"三关都过":ok}.items(): out[step][k]+=int(v)
        if ok: passed[step].add(key)
        elif ext: why[key]=[k for k,v in (("没轮次",nn),("排不出",bad),("撞车",clash),("淘汰",ko)) if v]
for k,v in out.items(): print(k,dict(v))
print("轮次从哪读来的",dict(how)); print("最后还留给人的",len(why),why)
pathlib.Path(sys.argv[4]).write_text(json.dumps({k:sorted(v) for k,v in passed.items()},ensure_ascii=False))
