"""逐处改坏 T261 的参考改法，看新测试抓不抓得到。用法：python3 -I mut261.py <树> <run.sh>"""
import subprocess, sys
tree, run = sys.argv[1:3]; G = tree + '/src/zucai/predict/goal_pricing/'
M = [
 ('awarded_results.py', 'if self.kind == "overturned":', 'if True:'),
 ('awarded_results.py', 'if self.kind == "overturned":', 'if False:'),
 ('awarded_results.py', 'e.reason is None and e.kind in MISTAKES)', 'e.kind in MISTAKES and False)'),
 ('awarded_results.py', 'e.reason is None and e.kind in MISTAKES)', 'e.reason is None and e.kind in ("extra_time", "wrong_team"))'),
 ('awarded_results.py', 'e.reason is None and e.kind in MISTAKES)', 'e.reason is None and e.kind in _SCORED)'),
 ('awarded_results.py', '        if self.kind in MISTAKES:\n', '        if self.kind in _SCORED[1:]:\n'),
 ('awarded_results.py', '        elif any(clubs[side] != name for side, name in entry.wrong):\n            reason = "那一边已经不是清单里写的那支队"\n', ''),
 ('awarded_results.py', '        elif entry.kind == "wrong_team":\n            pass\n', ''),
 ('awarded_results.py', 'if kind in KINDS:\n        return _sources(evidence)', 'if kind in ():\n        return _sources(evidence)'),
 ('awarded_results.py', '        and evidence\n', ''),
 ('awarded_results.py', '        and _text(item["path"])\n', ''),
 ('awarded_results.py', '        and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) is not None\n', ''),
 ('awarded_results.py', 'if "wrong_sides" in entry and sides not in (["home"], ["away"], ["home", "away"]):', 'if False:'),
 ('awarded_results.py', '({"wrong_sides"} & set(entry) if kind in _SCORED else set())', '({"wrong_sides"} & set(entry))'),
 ('history.py', 'stranger = min(0, *team_names) - 1', 'stranger = -1'),
 ('history.py', 'for side, name in entry.wrong if entry.reason is None else ():', 'for side, name in entry.wrong:'),
 ('history.py', '        _set_apart(fixtures, team_names, listed)\n', ''),
 ('history.py', 'if entry.kind in ("abandoned", "unknown_90")', 'if entry.kind == "abandoned"'),
 ('history.py', 'if e.reason is None and e.score is not None}', 'if e.reason is None}'),
 ('history.py', '            MatchStat.endpoint.in_(("csv", "statistics")),\n            MatchStat.match_id.not_in(unread),\n', '            MatchStat.endpoint.in_(("csv", "statistics")),\n'),
 ('history.py', '                    MatchStat.match_id.not_in(unread),\n', ''),
 ('history.py', '            MatchEvent.match_id.not_in(unread),\n', ''),
 ('history.py', 'aliases.get(team, ())', 'aliases[team]'),
 ('t164_players.py', '                    model.match_id.not_in(unread),\n', ''),
 ('t164_players.py', 'full_metrics=full_metrics, unread=unread)', 'full_metrics=full_metrics)'),
]
import os
ONLY = {int(x) for x in os.environ.get('ONLY', '').split(',') if x}
for n, (name, a, b) in enumerate(M, 1):
    if ONLY and n not in ONLY: continue
    s = open(G + name, encoding='utf-8').read(); assert s.count(a) == 1, (n, s.count(a), a)
    open(G + name, 'w', encoding='utf-8').write(s.replace(a, b))
    try:
        out = subprocess.run([run, tree, *sys.argv[3:]], capture_output=True, text=True, timeout=110).stdout
    finally:
        open(G + name, 'w', encoding='utf-8').write(s)
    last = out.strip().splitlines(); bad = [l for l in last if l.startswith(('FAILED', 'ERROR'))]
    print(n, name, '抓到' if bad else '★没抓到', len(bad), a.strip()[:60].replace('\n', ' '), flush=True)
