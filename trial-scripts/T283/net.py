"""真从公开地址下：一条一条和六条一起各要多久（本机走代理，只为比快慢）。
用法：net.py <清单 json> <空文件夹> <六条一起下几份回执> <一条一条下几份回执>"""
import json, logging, sys, time
from pathlib import Path
logging.basicConfig(level=logging.WARNING)
from zucai import stats_release as R
old = R.PublicAssets.__init__
def init(self, repository=None):
    old(self, repository); self.session.trust_env = True   # 这台机器出网要走代理
R.PublicAssets.__init__ = init
b = json.load(open(sys.argv[1])); root = Path(sys.argv[2]); root.mkdir()
rec = b["injury_receipts"]; shards = b["row_shards"]
many, one = int(sys.argv[3]), int(sys.argv[4])
def go(name, store, items):
    t = time.perf_counter(); n = sum(1 for _ in R.fetch(store, [(a["tag"], a["name"], root / a["name"]) for a in items])); s = time.perf_counter() - t
    bad = [a["name"] for a in items if R.sha256(root / a["name"]) != a["sha256"]]
    print(name, n, "份", round(s, 1), "秒", round(s / n, 3), "秒一份", "哈希不对", len(bad), flush=True)
class One:
    def __init__(self): self.s = R.PublicAssets("qw5563680/FOOTBALL")
    def download(self, *a): return self.s.download(*a)
go("一条一条 回执", One(), rec[-one:])
go("六条一起 回执", R.ReleaseStore("qw5563680/FOOTBALL", token=""), rec[:many])
go("六条一起 分片", R.ReleaseStore("qw5563680/FOOTBALL", token=""), shards)
