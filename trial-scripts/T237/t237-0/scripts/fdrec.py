"""装上英文名条目以后，把旧的 football-data 队并过去。用法：fdrec.py <库> <放人员档案三个分片的目录，文件名是 <sha256>.jsonl.zst>"""
import sys,json,time,pathlib,csv
from zucai.stats_identity import reconcile_fd_aliases
t=time.time(); r=reconcile_fd_aliases(pathlib.Path(sys.argv[1]),"try28fd",shard_cache=pathlib.Path(sys.argv[2])); print(json.dumps(r,ensure_ascii=False)[:2500]); print(round(time.time()-t,1),"秒")
