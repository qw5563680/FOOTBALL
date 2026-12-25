# 欧冠、欧罗巴、俄超：代码里那张表上每一季的伤停开关；连同那 11 项「每一季都问」的。只读、断网。
# 用法：three_flags.py <程序根目录>
import sys

sys.path.insert(0, sys.argv[1] + "/src")
from zucai import stats_scope as S  # noqa: E402
from zucai.league_registry import provider_entries  # noqa: E402

base = S._catalogue(S.CATALOGUE_PATH)
names = {code: e["config"]["league"] for code, e in provider_entries("apif").items()}
for code in ("2", "3", "235"):
    row = {y: base["leagues"][code][y]["injuries"] for y in sorted(base["leagues"][code], key=int)}
    print(names[code], code, row)
    print("   各季问不问（2022 起）：", {y: S.unsupported_reason(int(code), y, "injuries") for y in range(2022, 2028)})
print("那 11 项每一季都问的，表上的伤停开关（2022 起）：")
for code in sorted(S.LEGACY_INJURY_LEAGUES):
    seasons = base["leagues"].get(str(code), {})
    print("  ", names.get(str(code), code), code, {y: seasons[y]["injuries"] for y in sorted(seasons, key=int) if int(y) >= 2022})
