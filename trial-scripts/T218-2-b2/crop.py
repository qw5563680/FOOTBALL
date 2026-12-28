"""主干的裁表程序裁得了哪一份。用法：crop.py <代码表 json> <原件>…（断网、只读）"""
import json, sys
from pathlib import Path
from zucai import stats_scope
code = json.loads(Path(sys.argv[1]).read_bytes()); ids = set(code["leagues"])
for p in sys.argv[2:]:
    try:
        out = stats_scope.crop_catalogue(Path(p).read_bytes(), ids)
        print(Path(p).name, "裁得出", len(out["leagues"]), "项", sum(map(len, out["leagues"].values())), "季；和代码表一样：", out["leagues"] == code["leagues"] and out["season_windows"] == code["season_windows"])
    except Exception as e:
        print(Path(p).name, "报错", type(e).__name__, e)
