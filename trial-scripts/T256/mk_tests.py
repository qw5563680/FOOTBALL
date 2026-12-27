"""T256 参考改法：钉住旧数的测试跟着改。用法：python3 -I mk_tests.py <副本目录>"""
import sys
from pathlib import Path
root = Path(sys.argv[1]) / "tests"
def sub(name, *pairs):
    p = root / name; s = p.read_text(encoding="utf-8")
    for a, b, n in pairs:
        assert s.count(a) == n, (name, a, s.count(a)); s = s.replace(a, b)
    p.write_text(s, encoding="utf-8")
sub("test_cloud_stats_probe.py", ('plan["request_budget"] == 344', 'plan["request_budget"] == 401', 1),
    ('len(plan["leagues"]) == 19 and len(plan["scopes"]) == 54', 'len(plan["leagues"]) == 22 and len(plan["scopes"]) == 63', 1))
sub("test_stats_command.py", ("INDEX_REQUEST_LEAGUES == {2, 39, 140, 135, 78, 61, 88, 94}", "INDEX_REQUEST_LEAGUES == {2, 39, 140, 135, 78, 61, 88, 94, 40, 62, 71}", 1))
sub("test_stats_schedule.py", ("assert len(list(index_units(plan(None, None, \"index\", NOW)))) == 40", "assert len(list(index_units(plan(None, None, \"index\", NOW)))) == 55", 1),
    ("assert len(list(index_units(default))) == 40", "assert len(list(index_units(default))) == 55", 1),
    ("assert enabled == INJURY_LEAGUES | {2, 3, 32, 235}", "assert enabled == INJURY_LEAGUES | {2, 3, 32, 40, 71, 235}", 1),
    ("assert enabled == INJURY_LEAGUES | {2, 3, 235}", "assert enabled == INJURY_LEAGUES | {2, 3, 40, 235}", 1))
sub("test_t61_registry.py", ('assert provider_ids("apif", "index_only") == {2}', 'assert provider_ids("apif", "index_only") == {2, 40, 62, 71}', 1))
sub("test_t61_technical_scope.py", ("assert len(ALLOWED_LEAGUES) == 19", "assert len(ALLOWED_LEAGUES) == 22", 1))
sub("test_t139_stats_scope.py", ("for league_id in (40, 999999):", "for league_id in (916, 999999):", 1))
sub("test_t65_reviewed_routes.py", ('UNREVIEWED_IDS = frozenset("40 62 71 850 916".split())', 'UNREVIEWED_IDS = frozenset("850 916".split())\n# T256: fixture index and technical details only, never an importer.\nINDEX_ONLY_IDS = frozenset("40 62 71".split())', 1),
    ('''        assert not UNREVIEWED_IDS & routes.keys()\n''', '''        assert not (UNREVIEWED_IDS | INDEX_ONLY_IDS) & routes.keys()\n''', 1),
    ('''    for code in UNREVIEWED_IDS:
        route = registry["providers"]["apif"][code]
        assert route["status"] == "candidate"
        assert route["daily"] is False and route["backfill"] is False
''', '''    for code in UNREVIEWED_IDS:
        route = registry["providers"]["apif"][code]
        assert route["status"] == "candidate"
        assert route["daily"] is False and route["backfill"] is False
    for code in INDEX_ONLY_IDS:
        route = registry["providers"]["apif"][code]
        assert (route["status"], route["mode"]) == ("verified", "index_only")
        assert route["config"]["index_only"] is True
        assert route["daily"] is False and route["backfill"] is False
''', 1))
sub("test_t65_daily_scope.py", ('PENDING_CODES = {"40", "62", "71", "850", "916"}', 'PENDING_CODES = {"40", "62", "71", "850", "916"}  # 40, 62 and 71 are index-only (T256)', 1))
sub("test_t211_pregame_routes.py", ('(IDS, "英冠", "接口这一路没批准")', '(IDS, "麒麟杯", "接口这一路没批准")', 1), ('feed = projection(tmp_path, link="forward", league="英冠")', 'feed = projection(tmp_path, link="forward", league="麒麟杯")', 1))
