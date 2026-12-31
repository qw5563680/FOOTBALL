"""故意改坏 T263-3 甲的参考程序，一处一处跑测试。用法：breaks1.py <源码副本> <rt.sh 的绝对路径> [只跑第几个,…]"""
import subprocess,sys,time
from pathlib import Path
R=Path(sys.argv[1]); RT=sys.argv[2]; only={int(x) for x in sys.argv[3].split(",")} if len(sys.argv)>3 else None
A="src/zucai/referees.py"; B="src/zucai/referee_backfill.py"; C="src/zucai/cloud_feeds.py"; D="src/zucai/sources/apif_command.py"; E="src/zucai/sources/api_football.py"
L=[
 ("月份照当地钟算",A,"FILES[kickoff.astimezone(UTC).month - 1]","FILES[kickoff.month - 1]"),
 ("时间不折成同一个钟",A,"at.astimezone(UTC).isoformat(","at.isoformat("),
 ("存的时候重复写法不去",A,"rows = _changes(stored | fresh)","rows = stored | fresh"),
 ("读的时候两个文件不去重",A,"in _changes(rows).items():\n        names","in sorted(rows.items()):\n        names"),
 ("只读一个月的文件",A,"for file in FILES:  #","for file in FILES[9:10]:  #"),
 ("去重时只看名字不看哪一场",A,"if last != (number, name):","if last is None or last[1] != name:"),
 ("老的盖掉新的不并",A,"_changes(stored | fresh)","_changes(dict(fresh))"),
 ("没名字的也记",A,"for g in games if g.referee]","for g in games]"),
 ("记名字出错就往外抛",A,"    except Exception as exc:\n        logging","    except ZeroDivisionError as exc:\n        logging"),
 ("名字两头空格不去",E,'referee=round_text(fixture.get("referee"))','referee=fixture.get("referee")'),
 ("每天的页不记",D,"                record_referees(audit_dir, games, seen)\n",""),
 ("没登记的赛事也记",B,'if str(row["league"]["id"]) not in leagues:','if not leagues:'),
 ("读不开的页当没看见",B,'        report["reasons"]["读不开"] += 1\n',''),
 ("存进清单的场数不写",B,'    report["inserted"] = len(rows)\n',''),
 ("没写名字的场数不记",B,'                report["reasons"]["没写裁判"] += 1\n','                pass\n'),
 ("不看采集记录里的哈希",B,'        if sha != report["sha256"]:','        if not at:'),
 ("索引里别的地方的也当包",B,"\"WHERE raw_location LIKE 'release:%#%'\"","\"WHERE raw_location <> ''\""),
 ("包里不相干的页也读",B,'if row["sha256"] in origins:','if row["sha256"]:'),
 ("不读轮次那一路指的页",B,'if row["sha256"] in origins:','if False:'),
 ("读过的包里的页还读",B,"        if sha not in read:\n","        if sha:\n"),
 ("这一趟刚读的不算读过",B,'for row in (*prior, *reports)}','for row in prior}'),
 ("包里的页不核哈希",B,'if hashlib.sha256(raw).hexdigest() != sha or meta["sha256"] != sha:','if meta["sha256"] != sha:'),
 ("包里的采集记录不核哈希",B,'if hashlib.sha256(raw).hexdigest() != sha or meta["sha256"] != sha:','if hashlib.sha256(raw).hexdigest() != sha:'),
 ("一个包没有自己的时限",B,"_remaining_time(min(deadline, monotonic() + PACKAGE_SECONDS))","_remaining_time(deadline)"),
 ("全部没有总时限",B,"_remaining_time(min(deadline, monotonic() + PACKAGE_SECONDS))","_remaining_time(monotonic() + PACKAGE_SECONDS)"),
 ("到了总时限还往下试",B,"                if monotonic() >= deadline:\n                    return\n",""),
 ("闹钟用不了还往下试",B,"                LOG.warning(\"裁判名字补旧无法限时，剩下的包下班再读\")\n                return\n","                LOG.warning(\"裁判名字补旧无法限时，剩下的包下班再读\")\n"),
 ("一个包不通就全停",B,"except (BadZipFile, KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:","except BadZipFile as exc:"),
 ("补旧出错就往外抛",B,"    except Exception as exc:\n        LOG.warning(\"裁判名字补旧没做完","    except ZeroDivisionError as exc:\n        LOG.warning(\"裁判名字补旧没做完"),
 ("看过哪些页不存",B,"    write_reports(path, prior, reports)\n",""),
 ("别的活也去下载",B,"in _released(database, read, store) if store else ():","in _released(database, read, store) if True else ():"),
 ("每天的链上不补旧",C,"    backfill_referees(target, known=verified_files, processed_at=processed_at, store=store)\n",""),
 ("补旧不给下载的门路",C,"    backfill_referees(target, known=verified_files, processed_at=processed_at, store=store)\n","    backfill_referees(target, known=verified_files, processed_at=processed_at)\n"),
 ("还原老存档时名字文件不清",C,'            *(f"state/audit/{name}" for name in REFEREE_FILES),\n',''),
 ("还原老存档时清单不清",C,"            REFEREE_SOURCES,\n",""),
]
bad=[]
for i,(name,f,a,b) in enumerate(L,1):
    if only and i not in only: continue
    p=R/f; t=p.read_text(encoding="utf-8")
    if t.count(a)!=1: print(i,name,"式样对不上",t.count(a),flush=True); bad.append(i); continue
    p.write_text(t.replace(a,b),encoding="utf-8"); log=R.parent/"brk1.log"; s=time.time()
    try: subprocess.run(["bash",RT,str(R),str(log),"tests/test_t263_referees.py"],timeout=100)
    finally: p.write_text(t,encoding="utf-8")
    tail=log.read_text(encoding="utf-8").strip().split("\n"); rc=tail[-1]; hit=[l.split("::")[-1][:70] for l in tail if l.startswith("FAILED")]
    ok=rc=="rc=1" and hit; print(i,name,"抓到" if ok else "没抓到 "+rc,len(hit),(hit or [""])[0],f"{time.time()-s:.0f}s",flush=True)
    if not ok: bad.append(i)
print("共",len(L),"处；没抓到",bad,flush=True)
