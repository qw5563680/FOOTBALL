"""Break the reference one place at a time. Every break must turn a test red."""
import subprocess, sys
from pathlib import Path
W=Path(sys.argv[1]); PY=sys.argv[2]
TESTS=['tests/test_t282_tail_slots.py','tests/test_t172_tail_admission.py','tests/test_t141_people_tail.py']
C,T='src/zucai/cloud_stats.py','src/zucai/stats_tail.py'
BLOCK=(W/C).read_text(encoding='utf-8'); a=BLOCK.index('            if budget.before_batch(datetime.now(UTC), 1_000) == "queued":'); b=BLOCK.index('        if not args.db.exists():'); BLOCK=BLOCK[a:b]
R=(W/C).read_text(encoding='utf-8'); r0=R.index('        if not args.db.exists():'); RESTORE=R[r0:R.index('        release = ReleaseStore()')]
CASES=[
 ('放行改回 20 分钟',T,'ADMISSION_MARGIN = timedelta(minutes=40)','ADMISSION_MARGIN = timedelta(minutes=20)'),
 ('放行改成 41 分钟',T,'ADMISSION_MARGIN = timedelta(minutes=40)','ADMISSION_MARGIN = timedelta(minutes=41)'),
 ('开工不看排队',C,BLOCK,''),
 ('看不出来也走人',C,'== "queued":','in ("queued", "queue_unavailable"):'),
 ('先解包再看排队',C,'        if args.command == "tail":\n            if not set(',RESTORE+'        if args.command == "tail":\n            if not set('),
 ('让出来却记成失败',C,'                return 0\n','                return 1\n'),
 ('让出来不写状态',C,'                write_outputs(report)\n                write_summary(report)\n                LOG','                write_summary(report)\n                LOG'),
 ('摘要不写原因',C,'                    "tail_stop": "queued",\n',''),
]
missed=[]
for name,path,old,new in CASES:
    f=W/path; t=f.read_text(encoding='utf-8'); assert t.count(old)==1,(name,t.count(old)); f.write_text(t.replace(old,new),encoding='utf-8')
    try: p=subprocess.run([PY,'-B','-m','pytest','-q','-x','-p','no:cacheprovider','--tb=line',*TESTS],cwd=W,capture_output=True,text=True,env={'PYTHONPATH':str(W/'src'),'PATH':'/usr/bin:/bin','PYTHONDONTWRITEBYTECODE':'1','HOME':'/tmp'})
    finally: f.write_text(t,encoding='utf-8')
    print('抓到' if p.returncode else '没抓到',name,'|',next((l for l in p.stdout.splitlines() if 'Error' in l or 'assert' in l),'')[-110:],flush=True)
    if not p.returncode: missed.append(name)
print('一共',len(CASES),'处，没抓到',missed)
