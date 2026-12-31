"""从真的 Release 走公开地址完整还原一遍，或者全用本机的文件；收尾算出库的指纹，好和另一份程序比。
用法：e2e.py <放库的空文件夹> <只含索引的 feeds.db> <state 文件夹> 公开
      e2e.py <放库的空文件夹> <只含索引的 feeds.db> <state 文件夹> 本机 <分片夹> <回执夹>
只读本项目自己仓库公开的附件，不带凭据，不发体育接口请求。"""
import hashlib, logging, os, resource, shutil, sys, time
from pathlib import Path
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
root, db0, state = map(Path, sys.argv[1:4])
root.mkdir(); shutil.copyfile(db0, root / "feeds.db"); os.symlink(state, root / "state")
from zucai import stats_release as SR, stats_rows as R
spent = {}
def timed(mod, name):
    f = getattr(mod, name)
    def g(*a, **k):
        t = time.perf_counter(); v = f(*a, **k); spent[name] = spent.get(name, 0) + time.perf_counter() - t; return v
    setattr(mod, name, g)
for n in ("prepare_receipts", "_apply", "check_stats"): timed(R, n)
shards = None
if sys.argv[4] == "公开":
    os.environ.pop("GITHUB_TOKEN", None)
    class Only(SR.ReleaseStore):          # 公开地址以外的一次都不许问，漏了就报错
        def _request(self, method, url, **k): raise AssertionError("问了接口")
    release = Only("qw5563680/FOOTBALL")
    if os.getenv("HTTPS_PROXY"):          # 开发用的容器出网要走代理；GitHub 的机器上没有这一层
        first = SR.PublicAssets.__init__
        def init(self, *a, **k):
            first(self, *a, **k); self.session.trust_env = True
        SR.PublicAssets.__init__ = init
else:
    shards, recs = map(Path, sys.argv[5:7])
    class Local:
        def download(self, tag, name, dest): shutil.copyfile(recs / name, dest)
    release = Local()
t = time.perf_counter()
out = R.restore_rows(root / "feeds.db", None, release=release, shard_cache=shards)
print("一共", round(time.perf_counter() - t, 1), {k: round(v, 1) for k, v in spent.items()}, out,
      "最多内存", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "MB", flush=True)
h = hashlib.sha256()
with open(root / "feeds.db", "rb") as f:
    while b := f.read(1 << 24): h.update(b)
print("库", (root / "feeds.db").stat().st_size, h.hexdigest(), flush=True)
