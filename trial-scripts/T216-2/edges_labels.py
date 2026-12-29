"""要是把读不出的两种老写法也认了（英锦标赛 Sectional …，日联赛杯 1st Round - N），会动多少个队次。用法同 edges.py。"""
import re, runpy, sys
from zucai.predict.goal_pricing import known_schedule as ks
plain = ks._round_order
def order(label):
    found = plain(label)
    if found is not None or not isinstance(label, str): return found
    text = label.strip().lower()
    for rank, name in ((90, "sectional quarter-finals"), (91, "sectional semi-finals"), (92, "sectional finals"), (92, "sectional final")):
        if text == name: return rank
    m = re.fullmatch(r"1st round - (\d+)", text)
    return 30 + int(m.group(1)) if m else None
ks._round_order = order
sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name="__main__")
