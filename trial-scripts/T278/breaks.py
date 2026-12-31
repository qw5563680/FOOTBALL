"""故意改坏 T278 的参考改法。breaks.py <源码目录> <跑测试的脚本 rt.sh> <临时日志>"""
import subprocess as S,sys
from pathlib import Path
W,rt,log=Path(sys.argv[1]),sys.argv[2],sys.argv[3]
H='src/zucai/stats_halves.py'; A='src/zucai/sources/apif_stats.py'; T='src/zucai/stats_batch.py'
B=[
 ('四项也收',H,'MAX_MISMATCHED = 3','MAX_MISMATCHED = 4'),
 ('三项就退',H,'if len(mismatched) > MAX_MISMATCHED:','if len(mismatched) >= MAX_MISMATCHED:'),
 ('只空上半场',A,'            for row in (first, second):','            for row in (first,):'),
 ('只空下半场',A,'            for row in (first, second):','            for row in (second,):'),
 ('写成 0 不写空',A,'row.update(value=None, missing_reason="halves_do_not_add_up")','row.update(value=0, missing_reason="halves_do_not_add_up")'),
 ('不写是哪一项',H,'return "ok", vectors, f"上下半场相加不等于全场，空着：{names}" if names else ""','return "ok", vectors, ""'),
 ('默认也不报错',A,'            if mismatched is None:\n                raise ValueError(f"{key[0]}:{key[1]} 上下半场相加不等于全场")\n','            if mismatched is None:\n                mismatched = []\n'),
 ('没满 14 天的不重读',H,'if row.outcome != "refused" or not row.reason.endswith(OLD_REFUSAL):','if row.outcome != "refused" or not row.mature or not row.reason.endswith(OLD_REFUSAL):'),
 ('别的原因也重读',H,'if row.outcome != "refused" or not row.reason.endswith(OLD_REFUSAL):','if row.outcome != "refused":'),
 ('有数的也重读',H,'if row.outcome != "refused" or not row.reason.endswith(OLD_REFUSAL):','if not (row.outcome == "ok" or row.reason.endswith(OLD_REFUSAL)):'),
 ('不核指纹',H,'if original is None or hashlib.sha256(original[0]).hexdigest() != row.sha256:','if original is None:'),
 ('问过几次重新算',H,'known = (fixture, row.attempts, row.captured, row.sha256, row.location)','known = (fixture, 1, row.captured, row.sha256, row.location)'),
 ('主客写反',H,'"teams": {"home": {"id": row.home}, "away": {"id": row.away}},','"teams": {"home": {"id": row.away}, "away": {"id": row.home}},'),
 ('没问半场就不存',T,'if half_store is not None and (half_requests or half_store.changed):','if half_store is not None and half_requests:'),
 ('别的包也记成半场的',T,'package = raw_archives[0] if half_requests and raw_archives else None','package = raw_archives[0] if raw_archives else None'),
 ('报告不写重读',T,'                        report["half_reread"] = counts\n','                        pass\n'),
 ('小结不写重读','src/zucai/cloud_stats.py','if again := report.get("half_reread"):','if again := report.get("half_reread_"):'),
]
missed=[]
for name,f,o,n in B:
    p=W/f; t=p.read_text(encoding='utf-8'); assert t.count(o)==1,(name,t.count(o))
    p.write_text(t.replace(o,n),encoding='utf-8')
    try: S.run(['bash',rt,str(W),log,'tests/test_t278_half_items.py','tests/test_t75_half_statistics.py','tests/test_t75_2_halves.py'],check=False)
    finally: p.write_text(t,encoding='utf-8')
    out=open(log,encoding='utf-8').read(); ok=out.splitlines()[-1]!='rc=0'
    first=[l for l in out.splitlines() if l.startswith(('FAILED','ERROR'))]
    print(('抓到' if ok else '没抓到'),name,len(first),first[0].split('::')[-1][:80] if first else out.splitlines()[-1],flush=True)
    if not ok: missed.append(name)
print('一共',len(B),'处，没抓到',missed)
