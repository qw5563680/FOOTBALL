"""故意改坏参考改法，一处一处看新测试抓不抓得到。breaks.py <源码目录> <跑测试的脚本 rt.sh> <临时日志>"""
import subprocess as S,sys
from pathlib import Path
W,rt,log=Path(sys.argv[1]),sys.argv[2],sys.argv[3]; only=set(sys.argv[4:])
N='src/zucai/predict/goal_pricing/new_teams.py'; H='src/zucai/predict/goal_pricing/history.py'; D='src/zucai/predict/goal_pricing/daily.py'
B=[
 ('开球差一点也算',N,'Match.kickoff_utc == row.kickoff_utc)','Match.kickoff_utc >= row.kickoff_utc)'),
 ('主客不管',N,'if known & numbers[getattr(other, f"{_SIDES[side]}_team_id")]:','if known & (numbers[other.home_team_id] | numbers[other.away_team_id]):'),
 ('几个编号随便挑',N,'if len(candidates) > 1:','if len(candidates) > 9:'),
 ('两支正式队随便挑',N,'if len(formal) > 1:','if len(formal) > 9:'),
 ('不查是不是对手自己',N,'if target in seen:','if False:'),
 ('比分不一样也不撤',N,'if any(witness.agrees is False for witness in witnesses):','if False:'),
 ('不查前后两天',N,'if _clash(session, query, target, witnesses):','if False:'),
 ('不看登记过的',N,'''                    if provider == "apif" and any(
                        matching_exclusions(vetoes, other.league, [number], other.match_id)
                    ):''','''                    if False:'''),
 ('国家队也判',N,'if any(row.league in national for row in rows):','if False:'),
 ('有别的来源比赛的也判',N,'if any(row.source != "jc" for row in rows):','if False:'),
 ('不看旁边那份比分',N,'_score(other) or scores.get(other.match_id),','_score(other),'),
 ('正式队不优先',N,'target = formal[0] if formal else min(owners[number])','target = max(t for t in owners[number] if names[t].startswith(f"{provider}:"))'),
 ('没认上的也换',N,'if team is not None and team.reason is None:','if team is not None and team.borrowed_id:'),
 ('同一场算两次',N,'pairs.append((*pair, None))','pass'),
 ('出错往外冒',N,'''    except Exception:
        LOG.exception("新队这一班没有认，预测照旧")
        return {}''','''    except ZeroDivisionError:
        return {}'''),
 ('连名字一起换',H,'''        for fixture in fixtures.values():
            for side in _SIDES:
                fixture[side] = team_names[fixture[f"{side}_id"]]
        # Matches keep the names the lottery printed. Only the ids below decide whose past counts.
        self.new_teams = read_new_teams(session, absence_root) if new_teams else {}
        self.new_team_matches = borrow_histories(fixtures, self.new_teams)
''','''        self.new_teams = read_new_teams(session, absence_root) if new_teams else {}
        self.new_team_matches = borrow_histories(fixtures, self.new_teams)
        for fixture in fixtures.values():
            for side in _SIDES:
                fixture[side] = team_names[fixture[f"{side}_id"]]
'''),
 ('存档不写那一格',D,'if match_id in corpus.new_team_matches:','if False:'),
 ('存档那一格不查',D,'or (NEW_TEAM in row and not valid_evidence(row[NEW_TEAM], row))',''),
 ('每天那条路不开',D,'corpus = load_corpus(database, with_absences=with_absences, new_teams=True)','corpus = load_corpus(database, with_absences=with_absences)'),
 ('缺阵名单读不出时忘了开',D,'corpus = load_corpus(database, new_teams=True)','corpus = load_corpus(database)'),
 ('缺人版那一格不对',D,'for key in (ROUTE, NEW_TEAM))','for key in (ROUTE,))'),
 ('新模型那条路不开','src/zucai/predict/goal_pricing/t164_daily.py','with_absences=True, new_teams=True)','with_absences=True)'),
 ('体检不开','src/zucai/predict/goal_pricing/health_check.py','with_absences=True, new_teams=True)','with_absences=True)'),
 ('比分清单不送过去','src/zucai/cloud_predict.py','                *map(SCORES.format, PROVIDERS),\n',''),
 ('几场候选也记比分','src/zucai/sources/apif_audit.py','if key in scores and len(candidates) == 1 and candidates[0].startswith("jc:"):','if key in scores and candidates and candidates[0].startswith("jc:"):'),
 ('接口后来改的比分不更新','src/zucai/sources/apif_audit.py','if key not in records or any(records[key][name] != row[name] for name in _SCORE_FIELDS)','if key not in records'),
 ('日报用别的班的清单','src/zucai/digest_aliases.py','            if row["run_id"] in (runs or {feed_run})\n',''),
 ('清单又和存档自己的班号比','src/zucai/digest_aliases.py','if row["run_id"] in (runs or {feed_run})','if row["run_id"] == feed_run'),
 ('没有待核名单就不写','src/zucai/digest_aliases.py','    if LIST in feed["files"]:\n','    if candidates and LIST in feed["files"]:\n'),
 ('名单以外的不写','src/zucai/digest_aliases.py','    if others:\n','    if False:\n'),
 ('名单以外没认上的也写','src/zucai/digest_aliases.py','        if team_id not in named and row["reason"] in ("", SCORE)\n','        if team_id not in named\n'),
 ('同一支队写两遍','src/zucai/digest_aliases.py','        if team_id not in named and row["reason"] in ("", SCORE)\n','        if row["reason"] in ("", SCORE)\n'),
 ('有处置结论的就不提认了谁','src/zucai/digest_aliases.py','if row is not None and (not steps or row["reason"] in ("", SCORE)):','if row is not None and not steps:'),
 ('有处置结论的没认上也写','src/zucai/digest_aliases.py','if row is not None and (not steps or row["reason"] in ("", SCORE)):','if row is not None:'),
 ('两个赛事只写一处','src/zucai/digest_aliases.py','            row = program.get(team_id)\n','            row = None if team_id in named else program.get(team_id)\n'),
 ('清单里不带队名','src/zucai/predict/goal_pricing/new_teams.py','                name=team.name,\n',''),
 ('日报把撤的写成认的','src/zucai/digest_aliases.py','    if row["reason"]:\n','    if False:\n'),
 ('采集不写清单','src/zucai/sources/apif_command.py','''                audit_unattached_scores(
                    audit_dir, "apif", games, [*result["suspected"], *result["held"]], sha
                )
''',''),
]
missed=[]
B=[b for b in B if not only or b[0] in only]
for name,f,o,n in B:
    p=W/f; t=p.read_text(encoding='utf-8'); assert t.count(o)==1,(name,t.count(o))
    p.write_text(t.replace(o,n),encoding='utf-8')
    try: S.run(['bash',rt,str(W),log,'tests/test_t237_new_teams.py'],check=False)
    finally: p.write_text(t,encoding='utf-8')
    out=open(log,encoding='utf-8').read(); ok='rc=1' in out.splitlines()[-1]
    first=[l for l in out.splitlines() if l.startswith('FAILED')]
    print(('抓到' if ok else '没抓到'),name,len(first),first[0].split('::')[1][:70] if first else out.splitlines()[-1],flush=True)
    if not ok: missed.append(name)
print('一共',len(B),'处，没抓到',missed)
