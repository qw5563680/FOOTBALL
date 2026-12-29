"""一处一处弄坏参考改法，看测试抓不抓得住。用法：mut.py <树> <跑测试的脚本> [第几条,…]"""
import subprocess, sys
from pathlib import Path
tree, runner = Path(sys.argv[1]), sys.argv[2]
K = "src/zucai/predict/goal_pricing/known_schedule.py"; H = "src/zucai/predict/goal_pricing/history.py"
cases = [
    ("不读存下的赛季", K, "        if self._stored_editions and fixture.season is not None:\n", "        if False:\n"),
    ("旧口径也读赛季", K, "        self._stored_editions = full_profile\n", "        self._stored_editions = True\n"),
    ("日本的杯赛照旧一年一届", K, "        if name in self._autumn_cups and kickoff >= _AUTUMN_START:\n", "        if False:\n"),
    ("日本的杯赛早几年也算跨年", K, "        if name in self._autumn_cups and kickoff >= _AUTUMN_START:\n", "        if name in self._autumn_cups:\n"),
    ("只看日子对应的那一届", K, "        editions = {season}\n        editions.update(\n            e for e, seen in self._editions.get((league, season), {}).items() if seen < at\n        )\n", "        editions = {season}\n"),
    ("没踢的场次也用来找是哪几届", K, ".items() if seen < at\n", ".items()\n"),
    ("不看日子对应的那一届", K, "        editions = {season}\n", "        editions = set()\n"),
    ("下一场不用来找是哪一届", K, "            editions.add(self.schedule.cup_edition(first))\n", "            pass\n"),
    ("下一个赛季的下一场也算进来", K, "        if first and self.schedule.cup_season(first.kickoff, league) == season:\n", "        if first:\n"),
    ("上一季拖过来的踢完了还留着", K, "        return {e for e in editions if e == season or not self.schedule.cup_over(league, e, at)}\n", "        return editions\n"),
    ("这一季自己的踢完了也扔掉", K, "if e == season or not self.schedule.cup_over(league, e, at)}", "if not self.schedule.cup_over(league, e, at)}"),
    ("决赛踢完了不算完", K, "        return final is not None and final < at\n", "        return False\n"),
    ("决赛没踢也算完", K, "        return final is not None and final < at\n", "        return final is not None\n"),
    ("超级杯踢完也算出局", K, "                    continue  # A super cup already played says nothing about the other cups.\n", "                    pass\n"),
    ("踢过决赛的都不算", K, "                if self.schedule.cup_over(league, edition, at) and all(\n", "                if self.schedule.cup_over(league, edition, at) and any(\n"),
    ("切开的日程忘了带上口径", K, "        cropped._stored_editions = self._stored_editions\n", "        cropped._stored_editions = False\n"),
    ("切开的日程忘了日本那几个", K, "        cropped._autumn_cups = self._autumn_cups\n", "        cropped._autumn_cups = set()\n"),
    ("延期的照旧当下一场", K, "fixture.superseded or fixture.called_off(at)", "fixture.superseded"),
    ("后来才知道的延期也跳过", K, "        return self.cancelled and self.checked is not None and self.checked <= at\n", "        return self.cancelled\n"),
    ("正好那一刻看到的不算", K, "self.checked <= at\n", "self.checked < at\n"),
    ("两份里只看早的那一份", K, "checked=None if None in checks else max(checks)", "checked=None if None in checks else min(checks)"),
    ("有一份没看过也算看过", K, "checked=None if None in checks else max(checks)", "checked=max((c for c in checks if c), default=None)"),
    ("同一场两份赛季只看第一份", K, "season=seasons.pop() if len(seasons) == 1 else None", "season=members[0].season"),
    ("赛季漏进比分表", H, 'frame.drop(columns=["status", "season"])', 'frame.drop(columns="status")'),
    ("赛季没读", H, "season=seasons.get(row.match_id)", "season=None"),
    ("老库没有那张表就报错", H, "    if not inspect(session.connection()).has_table(MatchRound.__tablename__):\n        return {}\n", ""),
    ("没有赛季的也收", H, ".where(MatchRound.season.is_not(None))", ""),
    ("还没出场的杯赛照旧当没有", K, '                    or (kind == "cup" and self._yet_to_enter(team, league, edition, at))\n', ""),
    ("欧战也这样等", K, '                    or (kind == "cup" and self._yet_to_enter(team, league, edition, at))\n', "                    or self._yet_to_enter(team, league, edition, at)\n"),
    ("这一届没开踢也等", K, "            and bool(self._known((league, edition), at))\n", ""),
    ("上一届没踢过也等", K, "            and bool(self._known((team, league, edition - 1), at))\n", ""),
    ("上一届看成上上届", K, "self._known((team, league, edition - 1), at)", "self._known((team, league, edition - 2), at)"),
    ("老口径也走这条", K, "            isinstance(edition, int)\n            and bool", "            bool"),
]
missed = 0
only = [int(n) for n in sys.argv[3].split(",")] if len(sys.argv) > 3 else range(1, len(cases) + 1)
for number, (name, file, old, new) in enumerate(cases, 1):
    if number not in only: continue
    path = tree / file; text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (name, text.count(old))
    try:
        path.write_text(text.replace(old, new), encoding="utf-8")
        run = subprocess.run(["bash", runner, str(tree), "tests/test_t216_cup_editions.py", "tests/test_t192_round_labels.py", "tests/test_t157_motivation.py", "tests/test_t216_one_match_once.py"], capture_output=True, text=True)
        tail = run.stdout.strip().splitlines()[-1] if run.stdout.strip() else "?"
        missed += run.returncode == 0; print("漏了" if run.returncode == 0 else "抓到", name, "｜", tail, flush=True)
    finally:
        path.write_text(text, encoding="utf-8")
print("一共", len(cases), "漏了", missed)
