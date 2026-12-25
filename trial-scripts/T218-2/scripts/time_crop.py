# 量一下：读一份接口目录原件、挑出我们登记的 82 项，要多久。只读、断网。
# 用法：time_crop.py <试改副本根> <11-14 的 apif-raw.json>
import json
import sys
import time

sys.path.insert(0, sys.argv[1] + "/src")
from zucai import stats_scope as S  # noqa: E402

raw = open(sys.argv[2], "rb").read()
names = S.approved_names()
t0 = time.perf_counter()
for _ in range(5):
    S.crop_each(raw, names)
t1 = time.perf_counter()
for _ in range(5):
    json.loads(raw)
t2 = time.perf_counter()
print("原件", len(raw), "字节；登记的赛事", len(names), "项")
print("crop_each 一份平均 %.3f 秒；光 json.loads 一份平均 %.3f 秒" % ((t1 - t0) / 5, (t2 - t1) / 5))
