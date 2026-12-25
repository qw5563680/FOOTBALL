# 试做用：在主干副本上把「认赛季」改成先看记下的赛季（按接口比赛编号），没有再按日期
# t218_patch.py <proto/src/zucai>
import pathlib, sys
R = pathlib.Path(sys.argv[1])
def sub(f, a, b, n=1):
    p = R / f; s = p.read_text(encoding="utf-8"); assert s.count(a) == n, (f, s.count(a), a[:60]); p.write_text(s.replace(a, b), encoding="utf-8")
sub("stats_direct.py", '''def technical_season(kickoff, league_id):
    """Use existing provider-season conversions or an unambiguous archived interval."""
''', '''@cache
def _recorded():
    import os
    path = os.environ.get("PROTO_SEASONS")
    return {k: tuple(v) for k, v in json.load(open(path, encoding="utf-8")).items()} if path else {}


def technical_season(kickoff, league_id, match_id=None):
    """Prefer the season printed on this fixture's own page, then the date rules."""
    seen = _recorded().get(match_id)
    if seen is not None and seen[0] == league_id:
        return seen[1]
''')
sub("stats_direct.py", "    season = technical_season(kickoff, league_id)\n    if season is None:\n        return None\n    sides", "    season = technical_season(kickoff, league_id, match.match_id)\n    if season is None:\n        return None\n    sides")
sub("stats_direct.py", 'if technical_season(kickoff, league) != scope["season"]:', 'if technical_season(kickoff, league, key) != scope["season"]:')
sub("stats_direct.py", "        and direct_row_season(row) == technical_season(instant(match.kickoff_utc), league)\n", "        and direct_row_season(row) is not None\n")
sub("stats_schedule.py", "season = _technical_season(instant(game.kickoff_utc), league_id)", "season = _technical_season(instant(game.kickoff_utc), league_id, game.match_id)")
sub("pregame_schedule.py", 'season = technical_season(kickoff, league) if route.direct else row["season"]', 'season = technical_season(kickoff, league, game.match_id) if route.direct else row["season"]')
sub("stats_people_queue.py", "season = technical_season(kickoff, league_id) if league_id is not None else None", "season = technical_season(kickoff, league_id, game.match_id) if league_id is not None else None")
sub("injuries_identity.py", "season = technical_season(kickoff, league_id)", 'season = technical_season(kickoff, league_id, match["match_id"])')
sub("stats_link.py", "season = technical_season(kickoff, league_id) if league_id is not None else None", "season = technical_season(kickoff, league_id, game.match_id) if league_id is not None else None")
sub("stats_progress.py", "season = technical_season(kickoff, league_id) if league_id is not None else None", "season = technical_season(kickoff, league_id, match_id) if league_id is not None else None")
print("改好")
