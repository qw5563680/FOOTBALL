"""在内存盘上把 12-21 那份只含索引的库完整还原一遍，量每一段花多少秒。断网、只动副本。
用法：time_restore.py <放库的空文件夹> <只含索引的 feeds.db> <state 文件夹> <分片夹> <回执夹>"""
import json, logging, os, resource, shutil, sys, time
from pathlib import Path
logging.basicConfig(level=logging.INFO, format="%(message)s")
root, db0, state, shards, recs = map(Path, sys.argv[1:6])
root.mkdir(); shutil.copyfile(db0, root / "feeds.db"); os.symlink(state, root / "state")
from zucai import stats_rows as R
class Local:
    def download(self, tag, name, dest):
        shutil.copyfile(recs / name, dest)
spent = {}
def timed(name):
    f = getattr(R, name)
    def g(*a, **k):
        t = time.perf_counter(); v = f(*a, **k); spent[name] = spent.get(name, 0) + time.perf_counter() - t; return v
    setattr(R, name, g)
for n in ("prepare_receipts", "_apply", "check_stats", "install_receipts"): timed(n)
t = time.perf_counter()
out = R.restore_rows(root / "feeds.db", None, release=Local(), shard_cache=shards)
print("一共", round(time.perf_counter() - t, 1), {k: round(v, 1) for k, v in spent.items()}, out, "最多内存", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "MB", flush=True)
print("库", (root / "feeds.db").stat().st_size)
