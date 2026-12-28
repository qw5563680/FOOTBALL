"""把改好的两处程序照着弄坏，看新测试抓不抓得到。用法：python3 -I mut.py <树> <run.sh>"""
import pathlib, subprocess, sys
x, run = pathlib.Path(sys.argv[1]), sys.argv[2]; H = x / 'src/zucai/predict/goal_pricing/history.py'; P = x / 'src/zucai/predict/goal_pricing/t164_players.py'
M = [
 ('空白做成整个进程共用', H, "        blank, unknown = {\"member_ids\": ()}, {}\n", "        blank, unknown = {\"member_ids\": ()}, _MUT\n", ("class HistoryCorpus:\n", "_MUT = {}\n\n\nclass HistoryCorpus:\n")),
 ('有事件页的也当空白', H, "        observed = [self._statistics, self._events]\n", "        observed = [self._statistics]\n", None),
 ('有教练页的也当空白', H, " if full_profile else [self._coaches]\n", " if full_profile else []\n", None),
 ('完整口径漏看全套统计', H, "[self._full_statistics, self._full_coaches] if full_profile", "[self._full_coaches] if full_profile", None),
 ('两种「没有名单」混成一种', H, "unknown.setdefault(cells[\"home_absence\"][\"reason\"], cells)", "unknown.setdefault(\"x\", cells)", None),
 ('有名单的也共用', H, "                if cells[\"home_absence\"][\"source\"] is None:\n", "                if True:\n", None),
 ('时间每行各一份', H, "captured = clocks[row.captured_utc] = utc(row.captured_utc)", "captured = utc(row.captured_utc)", None),
 ('可用时间串了口径', H, "                three_hours=known[1],", "                three_hours=known[0],", None),
 ('快照漏了主客', H, "                fixture_id,\n                side,\n                row.endpoint,", "                fixture_id,\n                \"home\",\n                row.endpoint,", None),
 ('不一样的也换成赛程表的', H, "                if fixture.get(field) == row[field]:\n                    row[field] = fixture[field]", "                if field in fixture:\n                    row[field] = fixture[field]", None),
 ('事件页各存一份', H, "members.setdefault(keys, keys)", "keys", None),
 ('首发名单不排序', P, "tuple(sorted(shared.setdefault(int(player), int(player)) for player in ids))", "tuple(shared.setdefault(int(player), int(player)) for player in ids)", None),
]
for name, f, a, b, extra in M:
    old = f.read_text(encoding='utf-8'); s = old; assert s.count(a) == 1, (name, s.count(a)); s = s.replace(a, b)
    if extra: assert s.count(extra[0]) == 1; s = s.replace(*extra)
    f.write_text(s, encoding='utf-8')
    try: r = subprocess.run([run, str(x), 'tests/test_history_repeats.py'], capture_output=True, text=True)
    finally: f.write_text(old, encoding='utf-8')
    bad = [l.split('::')[1].split(' ')[0] for l in r.stdout.splitlines() if l.startswith('FAILED')]; print('抓到' if bad else '漏了', name, bad[:3], flush=True)
