"""改坏一处、跑新测试，看拦不拦得住。用法：mutate.py <树> <one_test.sh> [只跑哪几条，逗号隔开]"""
import subprocess, sys
tree, runner = sys.argv[1:3]; only = set(map(int, sys.argv[3].split(","))) if len(sys.argv) > 3 else None
G = "src/zucai/predict/goal_pricing/"
P, L, M, S, C, V, H, Y, A, D, HI, X, T5, R5, N = (G + "t263_on_pitch.py", G + "t164_expected_lineup.py", G + "t164_model.py", G + "t164_selection.py", G + "t164_context.py", G + "version_parameters.py", G + "history.py", G + "t164_players.py", G + "t182_selection_audit.py", G + "t164_daily.py", G + "health_inputs.py", "src/zucai/digest_absences.py", G + "t150_absences.py", G + "t150_report.py", G + "t164_replay.py")
MUT = [
 (P, 'video = True\n', 'video = False\n'), (P, '("goal cancelled", "goal disallowed")', '("goal cancelled",)'), (P, 'elif dismissal and player is not None:', 'elif dismissal:'),
 (P, 'if elapsed is None:\n            timed = False', 'if elapsed is None:\n            timed = True'), (P, 'if not 0 <= elapsed <= 90:', 'if not 0 <= elapsed <= 120:'), (P, 'elif detail != "missed penalty":', 'else:'),
 (P, 'minute, extra or 0, dismissal, len(item.key), item.key', 'minute, extra or 0, dismissal, item.key'), (P, 'minute, extra or 0, dismissal, len(item.key), item.key', 'minute, 0, dismissal, len(item.key), item.key'), (P, 'minute, extra or 0, dismissal, len(item.key), item.key', 'minute, extra or 0, len(item.key), item.key'),
 (P, 'NOBODY if dismissal else other', 'other'), (P, 'or not page.timed', ''), (P, '!= tuple(score):\n        return None', '!= tuple(score):\n        pass'), (P, 'any(len(set(xi)) != 11 for xi in starters)', 'any(len(xi) != 11 for xi in starters)'),
 (P, 'before < when <= minute', 'before <= when < minute'), (P, 'minute = max(elapsed, 1)', 'minute = elapsed'), (P, 'if minute > before:', 'if True:'), (P, 'rows.append((minute - before, scored, men))', 'rows.append((minute, scored, men))'), (P, 'elif None in (off, new):\n                return None', 'elif None in (off, new):\n                continue'),
 (P, 'elif new in xi and off not in xi:', 'elif False:'), (P, 'xi.add(off)\n            else:\n                return None', 'xi.add(off)\n            else:\n                pass'), (P, 'x += length * direction', 'x += 0.999 * length * direction'), (P, 'goal = 1e-20 * size', 'goal = 1e-3 * size'),
 (P, '0.5 ** (ages / HALF_LIFE_DAYS)', '0.5 ** (ages / 365)'), (P, 'rates = goals * (90 / minutes)[:, None]', 'rates = goals.copy()'), (P, 'RIDGE = 1000.0', 'RIDGE = 500.0'), (P, 'x[0] - lead + away @ attack', 'x[0] + lead + away @ attack'), (P, 'x[0] + x[1] + lead', 'x[0] + lead'),
 (P, 'USUAL_MATCHES = 8', 'USUAL_MATCHES = 7'), (P, 'RECENT_MATCHES = 3', 'RECENT_MATCHES = 2'), (P, 'TEAM_MATCHES = 5', 'TEAM_MATCHES = 4'), (P, 'known = len(recent) >= RECENT_MATCHES', 'known = bool(recent)'), (P, 'if known and len(xi) == 11 else None', 'if known else None'),
 (P, 'if len(game.starters) == 11]\n            weights', ']\n            weights'), (P, 'lines[:3]', 'lines[:4]'), (P, 'if len(game.lines) == 11]', ']'), (P, 'and game.league in leagues', ''), (P, 'game.page.cancelled[1 - game.side]', 'game.page.cancelled[game.side]'),
 (P, 'if page.video and (month - kickoff).total_seconds() < VIDEO_DAYS * _DAY:', 'if page.video:'), (P, 'bisect_left(self.clocks(members), at)\n        if key not in self._pages', '0\n        if key not in self._pages'), (P, 'score = row["home_goals"], row["away_goals"]\n        key = members, bisect_left(self.clocks(members), at), starters, score', 'score = row["home_goals"], row["away_goals"]\n        key = members, 0, starters, score'),
 (L, 'if game.league == league:\n            return game.page', 'if True:\n            return game.page'), (L, 'elif game.bench:', 'else:'), (L, 'bool(bench & 1)', 'bool(bench)'), (L, 'out & 3 == 3', 'out & 3 > 0'), (L, 'out & 7 == 7', 'out & 7 > 0'), (L, '_WEIGHT_SUM[played] / named if named else 0', '_WEIGHT_SUM[played]'), (L, 'player in sent_off,', 'False,'),
 (L, 'stamps.update(self.pitch.clocks(self.players._members(row, self.cutoff)))', 'pass'), (L, 'self.scores_at(squads.cutoff), squads', 'self.scores_at(at), squads'), (L, 'recent = self.recent(team, min(at, target["kickoff_utc"]))\n            scores', 'recent = self.recent(team, self.cutoff)\n            scores'), (L, 'if any(utc(month) > cutoff for month in receipt.get("on_pitch", ())):', 'if False:'), (L, 'len(beta) != len(fields)', 'len(beta) != 20'),
 (M, '(("own", "cancelled_for", 0), ("other", "cancelled_against", 0))', '(("own", "cancelled_for", 0), ("own", "cancelled_against", 0))'), (M, '("other", "today_defense", -1)', '("other", "today_defense", 1)'), (M, 'and (guessed or not name.startswith("today"))', ''), (M, 'guessed=lineup and "weighted_absence" not in disabled,', 'guessed=True,'), (M, 'or (self.extras and self.personnel_mode != "expected")', ''), (M, 'object.__setattr__(self, "extras", tuple(self.extras))', 'pass'), (M, 'key += ("extras", "roster" in trial.extras)', 'pass'),
 (M, '            bool(trial.extras),\n            "roster" in trial.extras,\n', ''),
 (S, 'values["extras"] = list(extras)', 'values["extras"] = extras'), (S, 'tuple(dict.fromkeys((trial, replace(trial, extras=kept))))', 'tuple(dict.fromkeys((replace(trial, extras=kept), trial)))'), (S, 'starts = {field: EXTRAS if field == "extras" else options[0]', 'starts = {field: () if field == "extras" else options[0]'),
 (C, 'if extras:\n            key += (roster,)', 'if False:\n            key += (roster,)'), (C, 'roster = "roster" in extras', 'roster = bool(extras)'), (V, 'or trial.get("extras", []) != [item for item in EXTRAS if item in trial.get("extras", [])]', ''), (V, 'or (trial.get("extras") and trial["personnel_mode"] != "expected")', ''),
 (H, 'events, _ = _whole_event_page(events, pages, cutoff)', 'pass'), (H, 'clocks.update(stamp for stamp, _ in self._event_pages.get(fixture_id, ()))', 'pass'), (H, 'clocks = {item.conservative for item in items if item.conservative is not None}', 'clocks = set()'),
 (Y, 'tuple(sorted(int(player) for player in bench if player.isdecimal()))', '()'), (A, 'kept in ({*trial.extras, item}, {*trial.extras} - {item})', 'kept in ({item}, set())'), (D, 'roster="roster" in trial.get("extras", ())', 'roster=False'),
 (HI, 'counts["stitched"] += pitch.game(row, members, page, cutoff) is not None', 'counts["stitched"] += 1'), (HI, 'known = (row for row in rows if row["available_utc"] < month)', 'known = rows'), (HI, 'counts["bench"] += bool(lineup and lineup.bench)', 'counts["bench"] += bool(lineup)'),
 (X, '            "own_today_attack",\n            "other_today_defense",\n        )\n    )', '        )\n    )'), (X, 'if names[1] in weights:', 'if False:'), (X, 'weights[name] * value', 'value'), (T5, ', "own_today_attack", "other_today_defense"', ''), (R5, ' and not latest.get(today, 0)', ''),
 (M, 'guessed=lineup and "weighted_absence" not in disabled,', 'guessed=weighted and lineup,'), (M, 'name.replace("today", "nominal")', 'name'), (L, 'nominal = expected.get("without_missing", xi) if xi else xi', 'nominal = xi'), (L, 'nominal = expected.get("without_missing", xi) if xi else xi', 'nominal = expected.get("without_missing", xi)'), (M, 'absences=use_absences,\n            )\n            rows', 'absences=True,\n            )\n            rows'),
 ("src/zucai/predict/goal_pricing/health_report.py", 'if any(counts.values()):\n            lines', 'if True:\n            lines'),
 (N, '(*AXES, *EXTRA_AXES)', 'AXES'), (N, '{name: trial_values(trial) for name, trial in selected.items()}', '{name: asdict(trial) for name, trial in selected.items()}'),
]
alive = []
for i, (p, a, b) in enumerate(MUT, 1):
    if only and i not in only: continue
    path = f"{tree}/{p}"; s = open(path, encoding="utf-8").read()
    if s.count(a) != 1: print(i, "对不上", s.count(a), p.split("/")[-1], a[:80]); continue
    open(path, "w", encoding="utf-8").write(s.replace(a, b))
    try:
        r = subprocess.run([runner, tree, "-x", "tests/test_t263_on_pitch.py", "tests/test_t164_daily.py"], capture_output=True, text=True)
    finally:
        open(path, "w", encoding="utf-8").write(s)
    if r.returncode == 0: alive.append(i); print(i, "漏", p.split("/")[-1], a[:110].replace("\n", "⏎"), "→", b[:60].replace("\n", "⏎"), flush=True)
print("共", len(MUT), "漏", len(alive), alive)
