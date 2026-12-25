# 试做第三步：「本赛季」——属于这项赛事最新开始的那一季、不早于那一季的开始日期、那一季开始不到一年，就算本赛季；别的照老办法
import pathlib, sys
R = pathlib.Path(sys.argv[1])
p = R / "stats_scope.py"; s = p.read_text(encoding="utf-8")
s += '''

def in_newest_started_season(league_id, season, kickoff, as_of):
    """Whether this fixture belongs to the latest archived season that has already opened."""
    windows = _catalogue(CATALOGUE_PATH)["season_windows"].get(str(league_id), {})
    today = as_of.date()
    opened = [int(year) for year, (first, _) in windows.items() if first <= today.isoformat()]
    if not opened or season != max(opened):
        return False
    first = date.fromisoformat(windows[str(season)][0])
    return kickoff.date() >= first and (today - first).days < 365
'''
p.write_text(s, encoding="utf-8")
p = R / "stats_schedule.py"; s = p.read_text(encoding="utf-8")
a = "    catalogue_season_started,\n"; assert s.count(a) == 1; s = s.replace(a, a + "    in_newest_started_season,\n")
a = "def fixture_season_region(kickoff, now, league_id, season):\n"; assert s.count(a) == 1
s = s.replace(a, a + '''    if league_id is not None and in_newest_started_season(league_id, season, kickoff, now):
        return "current"
''')
p.write_text(s, encoding="utf-8"); print("改好")
