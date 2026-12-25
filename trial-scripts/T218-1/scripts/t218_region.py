# 哪些赛事季的「一年之内踢完」答案变了
import json, sys
root = sys.argv[1]; sys.path.insert(0, root + "/src")
from zucai.stats_scope import CATALOGUE_PATH, _catalogue, catalogue_same_calendar_year
w = _catalogue(CATALOGUE_PATH)["season_windows"]
print(json.dumps({f"{c}:{y}": catalogue_same_calendar_year(int(c), int(y)) for c, v in w.items() for y in v}))
