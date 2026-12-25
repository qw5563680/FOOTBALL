import sys
from pathlib import Path
p = Path(sys.argv[1]); t = p.read_text(encoding="utf-8")
def rep(old, new, n=1):
    global t
    assert t.count(old) == n, (t.count(old), old[:70])
    t = t.replace(old, new)

# 1 刷新那一头：一项一项比
rep('''from zucai.stats_scope import crop_catalogue, directory_original
''', '''from zucai.stats_scope import approved_names, crop_each, directory_original
''')
rep('''def _registered(raw, codes):
    """What the programs use of one answer: our competitions' names, seasons and flags."""
    parsed = parse_apif_catalogue(raw)
    rows = {row["id"]: row for row in parsed["leagues"] if row["id"] in codes}
    table = crop_catalogue(raw, codes)
    return rows, table["leagues"], table["season_windows"]
''', '''def _registered(raw, registry):
    """What the programs use of one answer: our competitions' names, seasons and flags."""
    names = approved_names(registry)
    parsed = parse_apif_catalogue(raw)
    rows = {row["id"]: row for row in parsed["leagues"] if row["id"] in names}
    return rows, crop_each(raw, names)
''')
rep('''        raw, codes = path.read_bytes(), set(registry["providers"]["apif"])
        new, stored = _registered(raw, codes), directory_original(root)
        same = stored is not None and new == _registered(stored[0].read_bytes(), codes)
''', '''        new, stored = _registered(path.read_bytes(), registry), directory_original(root)
        same = stored is not None and new == _registered(stored[0].read_bytes(), registry)
''')
# 2 格式
rep('''    return (
        _table(table)["leagues"]
''', '''    return (
        _table(table)["leagues"]
''')
# 3 模型读伤停那条路上的第二处查表也用同一份
rep('''
# 三、补采命令''', '''edit("stats_direct.py",
(\'\'\'def technical_season(kickoff, league_id):
    """Use existing provider-season conversions or an unambiguous archived interval."""
    try:
        return provider_season(kickoff, league_id)
    except ValueError:
        from zucai.stats_scope import catalogue_season

        return catalogue_season(league_id, kickoff)
\'\'\', \'\'\'def technical_season(kickoff, league_id, table=None, stored=None):
    """Use existing provider-season conversions or an unambiguous archived interval."""
    try:
        return provider_season(kickoff, league_id)
    except ValueError:
        from zucai.stats_scope import catalogue_season

        # A row that is already stored is not judged again by today's date table.
        return stored if stored is not None else catalogue_season(league_id, kickoff, table)
\'\'\'),
)
edit("injuries_identity.py",
(\'\'\'def direct_injury_binding(match, teams):\'\'\', \'\'\'def direct_injury_binding(match, teams, table=None, stored=None):\'\'\'),
(\'\'\'    season = technical_season(kickoff, league_id)
    home, away = match["home_team_id"], match["away_team_id"]\'\'\',
 \'\'\'    season = technical_season(kickoff, league_id, table, stored)
    home, away = match["home_team_id"], match["away_team_id"]\'\'\'),
(\'\'\'def direct_injury_bindings(session):\'\'\', \'\'\'def direct_injury_bindings(session, table=None):\'\'\'),
(\'\'\'        if (binding := direct_injury_binding(row, direct_teams(session))) is not None\'\'\',
 \'\'\'        if (binding := direct_injury_binding(row, direct_teams(session), table)) is not None\'\'\'),
)
edit("stats_archive.py",
(\'\'\'                binding = direct_injury_binding(match, teams)
\'\'\', \'\'\'                binding = direct_injury_binding(match, teams, stored=season)
\'\'\'),
)

# 三、补采命令''')
rep('''            tuple(_read_rows(session, ApifFixtureIndex, tables)),
            InjuryLookup(session),
            season_table(root),
        )
\'\'\'),
)''', '''            tuple(_read_rows(session, ApifFixtureIndex, tables)),
            InjuryLookup(session),
            season_table(root),
        )
\'\'\'),
(\'\'\'            tuple(direct_injury_bindings(session).values()) if self.injuries else ()\'\'\',
 \'\'\'            tuple(direct_injury_bindings(session, self.season_table).values())
            if self.injuries
            else ()\'\'\'),
)''')
rep('''        read_time = _ReadTimePages(
            tuple(indices.values()), with_players=with_players, table=season_table(root)
        )
\'\'\'),
)''', '''        read_time = _ReadTimePages(
            tuple(indices.values()), with_players=with_players, table=season_table(root)
        )
\'\'\'),
(\'\'\'            for match_id, row in direct_injury_bindings(session).items():\'\'\',
 \'\'\'            for match_id, row in direct_injury_bindings(session, season_table(root)).items():\'\'\'),
)''')
# 4 去掉十一月那条伤停名单（五项赛事所有赛季）
rep('''
# 七、T194 测试造的假目录补上取回时间（一处）''', '''
# 八、十一月实测名单里「五项赛事所有赛季都没有伤停」那一条去掉，由目录的开关说了算
edit("stats_coverage.json",
(\'\'\',
    {
      "endpoint": "injuries",
      "leagues": [98, 292, 169, 94, 848],
      "seasons": "all",
      "stage": "all"
    }\'\'\', ""), top=base / "data/api_football")

# 七、T194 测试造的假目录补上取回时间（一处）''')
p.write_text(t, encoding="utf-8")
