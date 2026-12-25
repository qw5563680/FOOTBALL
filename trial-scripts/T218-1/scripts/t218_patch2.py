# 试做第二步：判断「一年之内踢完的赛事」时，上一季也要在一年之内（目录里最新那季的结束日期只到当时排好的最后一场）
import pathlib, sys
p = pathlib.Path(sys.argv[1]) / "stats_scope.py"; s = p.read_text(encoding="utf-8")
a = '''    interval = _catalogue(CATALOGUE_PATH)["season_windows"].get(str(league_id), {}).get(str(season))
    if interval is None:
        return None
    first, last = interval
    return first[:4] == last[:4]
'''
b = '''    windows = _catalogue(CATALOGUE_PATH)["season_windows"].get(str(league_id), {})
    interval = windows.get(str(season))
    if interval is None:
        return None
    earlier = [int(year) for year in windows if int(year) < int(season)]
    if int(season) == max(map(int, windows)) and earlier:
        first, last = windows[str(max(earlier))]
        if first[:4] != last[:4]:
            return False
    first, last = interval
    return first[:4] == last[:4]
'''
assert s.count(a) == 1; p.write_text(s.replace(a, b), encoding="utf-8"); print("改好")
