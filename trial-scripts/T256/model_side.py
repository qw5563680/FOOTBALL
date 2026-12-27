import hashlib, json
from zucai.predict.goal_pricing import known_schedule as k, same_level_form as s, evaluation as e
from zucai.scoreboard import markets as m
def norm(x):
    if isinstance(x, dict): return sorted((str(a), norm(b)) for a, b in x.items())
    if isinstance(x, (set, frozenset, list, tuple)): return sorted(map(str, x))
    return str(x)
from zucai.national_team_scope import classified_senior_leagues
out = dict(kinds=norm(k._competition_kinds()), verified=norm(k._verified_competitions()), same=norm(s._competition_kinds()), senior=norm(classified_senior_leagues()))
for name in ("_fd_baseline_routes",):
    for mod in (e, m):
        if hasattr(mod, name): out[mod.__name__] = norm(getattr(mod, name)())
for a, b in out.items(): print(a, len(b), hashlib.sha256(json.dumps(b, ensure_ascii=False).encode()).hexdigest()[:16])
