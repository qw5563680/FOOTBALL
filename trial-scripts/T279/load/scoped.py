"""按赛事归并一趟：54 支国家队改名。用法：scoped.py <库的副本> <班号>"""
import sys, time, logging
from pathlib import Path
from zucai.sources.apif_scoped_reconcile import reconcile_scoped
logging.basicConfig(level=logging.WARNING); t = time.time()
x = reconcile_scoped(Path(sys.argv[1]), "1,4,5,6,7,9,10,22,23,30,32,34,37,1222".split(","), sys.argv[2])
print("按赛事归并", {k: (v if isinstance(v, (int, str, bool)) or v is None else len(v)) for k, v in x.items()}, round(time.time() - t), "秒", flush=True)
