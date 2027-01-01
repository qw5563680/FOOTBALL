"""存着的最新目录里，登记的赛事有哪几季起止倒着写、哪几季同一年写了两份（主干 crop_catalogue 的警告）；只补历史的几个。用法：warn.py <数据分支检出目录>"""
import hashlib, json, logging, sys
from pathlib import Path
from zucai import stats_scope
from zucai.league_registry import provider_entries
D = Path(sys.argv[1]); seen = []
class H(logging.Handler):
    def emit(self, r): seen.append(r.getMessage())
logging.getLogger("zucai.stats_scope").addHandler(H()); logging.getLogger("zucai.stats_scope").setLevel(logging.WARNING)
latest = json.loads((D / "state/catalogue/latest.json").read_text())["providers"]["apif"]
raw = (D / "state/catalogue" / latest["run_id"] / "apif-raw.json").read_bytes()
codes = dict(provider_entries("apif")); code = json.loads(stats_scope.CATALOGUE_PATH.read_text())
stats_scope.crop_catalogue(raw, {c: codes.get(c, {}) for c in code["leagues"]})
print("只补历史的", sum(bool(v.get("history_only")) for v in codes.values()), "登记", len(codes), "指针", latest["run_id"], latest["raw_sha256"][:12])
for m in sorted(seen): print(m)
