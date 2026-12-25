"""T235 试改法第三步（接 try_patch2.py）：到点该重读的期排到队列最前面。
原因：队列每班只读前 2 页，没读全的期会一直轮着排在前面，重读的期排在最后就轮不到（在测试的回放里看到的）。
用法：try_patch3.py <副本根目录>
"""

import sys
from pathlib import Path

path = Path(sys.argv[1]) / "src/zucai/sfc_draws.py"
text = path.read_text(encoding="utf-8")
old = "        k for k in dict.fromkeys(site[\"queue\"] + samples + again) if k not in done\n"
new = "        k for k in dict.fromkeys(again + site[\"queue\"] + samples) if k not in done\n"
assert text.count(old) == 1
path.write_text(text.replace(old, new), encoding="utf-8")
print("改了 sfc_draws.py 1 处")
