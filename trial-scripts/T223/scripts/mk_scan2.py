import sys
d = sys.argv[1]; s = open(d + "/scan_all.py", encoding="utf-8").read()
def rep(a, b):
    global s
    assert s.count(a) == 1, a[:50]
    s = s.replace(a, b)
# 同一场多份：取采集时间最晚的那份（库里留的也是最新一版）
rep('rec = dict(n=len(evs)', 'parts = name.split("/"); stamp = (parts[-2] if len(parts) > 1 else "") + "_" + parts[-1].split("_")[1]\n                rec = dict(k=stamp, n=len(evs)')
rep('if fid not in fx or rec["n"] > fx[fid]["n"]: fx[fid] = rec', 'if fid not in fx or rec["k"] > fx[fid]["k"]: fx[fid] = rec')
rep('# 数三样', '# （第二版：同一场取最晚采的那份）数三样')
open(d + "/scan_all2.py", "w", encoding="utf-8").write(s); print("written")
