"""T264：改坏一处、跑新测试，看拦不拦得住。用法：mutate264.py <树> <one_test.sh> [只跑哪几条，逗号隔开]"""
import subprocess, sys
tree, runner = sys.argv[1:3]; only = set(map(int, sys.argv[3].split(","))) if len(sys.argv) > 3 else None
G = "src/zucai/predict/goal_pricing/"
H, M, N, P, S, T7, T4, TF, HC, HI, HR, ML = (G + f for f in ("history.py", "model.py", "neutral_venues.py", "promotion_playoffs.py", "same_level_form.py", "t157_model.py", "t164_model.py", "technical_form.py", "health_check.py", "health_inputs.py", "health_report.py", "manual_lists.py"))
MUT = [
 (H, 'MatchEvent.player_id.is_(None),\n        func', 'func'), (H, 'func.lower(MatchEvent.detail).in_(_RED_CARDS)', 'MatchEvent.detail.in_(_RED_CARDS)'), (H, 'func.lower(MatchEvent.detail).in_(_RED_CARDS),\n', ''),
 (H, 'if name in names[card[:2]]', 'if any(name in names[card[0], side] for side in ("home", "away"))'), (H, '        if name:\n            cards', '        if True:\n            cards'), (H, 'MatchLineup.role == "team",\n        MatchLineup.provider_fixture_id.in_', 'MatchLineup.provider_fixture_id.in_'),
 (H, 'return kind, "" if card in coach_cards else detail, *when', 'return kind, detail, *when'), (H, 'return frozenset()\n    cards', 'raise ValueError\n    cards'),
 (H, 'if not awards_only:\n            self._playoffs.mark(selected)', 'if False:\n            self._playoffs.mark(selected)'), (H, 'if not awards_only:\n            self._playoffs.mark(selected)', 'self._playoffs.mark(selected)'), (H, 'cropped._playoffs = self._playoffs', 'cropped._playoffs = PromotionPlayoffs()'),
 (M, 'return PROMOTION_PLAYOFFS if row.get("promotion_playoff") else row["league"]', 'return row["league"]'), (M, 'league = np.array([league_index[_rate_column(r)] for r in rows])', 'league = np.array([league_index.get(r["league"], 0) for r in rows])'),
 (M, 'if row.get("neutral_venue", False):\n        return False, False\n', ''), (M, 'return not away, away', 'return True, away'), (M, 'return not away, away', 'return not away, False'), (M, 'grounds.T.ravel()', 'grounds.ravel()'), (M, 'elif second:\n            base_away += advantage', 'elif second:\n            base_home += advantage'),
 (N, '{self.hosts[rule]} if rule in self.hosts else ()', '()'), (N, 'if row[side] in hosts), "neutral")', 'if row[side] in hosts), "home")'), (N, 'for side in ("home", "away") if row', 'for side in ("away", "home") if row'), (N, 'if entry["host"] not in sides:', 'if False:'), (N, 'set(entry) - {"league", "host"}', 'set(entry) - {"league"}'),
 (N, 'row = dict(row, away_ground=ground == "away")', 'pass'), (N, 'if bool(row.get("away_ground", False)) != (ground == "away"):', 'if True:'), (N, 'if ground is None:\n            return row\n', ''),
 (P, 'pd.Timedelta(days=330)', 'pd.Timedelta(days=30)'), (P, 'pd.Timedelta(days=330)', 'pd.Timedelta(days=3300)'), (P, 'if league_round(label) is False)', 'if not league_round(label))'), (P, 'if entry["kind"] == "playoff"', 'if True'), (P, 'if competition_kind(row["league"]) != "league":', 'if False:'),
 (P, 'elif not self.late_rounds.isdisjoint(row["member_ids"]):', 'elif row["match_id"] in self.late_rounds:'), (P, 'if not self.listed.isdisjoint(row["member_ids"]):', 'if row["match_id"] in self.listed:'), (P, 'if not all(\n', 'if not any(\n'), (P, 'and days[first] < kickoff', ''), (P, 'ordinary[row["league"], row[side]]', 'ordinary["", row[side]]'), (P, '        for days in ordinary.values():\n            days.sort()\n', ''),
 (S, 'return self.away if self.away_ground else self.home', 'return self.home'), (S, 'bool(row.get("away_ground", False)),', 'False,'), (S, 'if team == game.host else', 'if team == game.home else'), (S, 'scored = [game.side(game.host)[1:] for game in games]', 'scored = [game.side(game.home)[1:] for game in games]'),
 (T7, 'competition[side] += advantage', 'competition[0] += advantage'), (T7, 'baseline[side] += advantage', 'baseline[0] += advantage'), (T4, 'if row.get("away_ground"):\n                        entry["away_ground"] = True\n', ''), (T4, 'if row.get("away_ground"):', 'if True:'),
 (TF, 'if pair is not None and games_by_id[match_id].away_ground:', 'if False:'), (TF, 'elif game.away_ground:\n                means = means[::-1]\n', ''),
 (HC, 'counts["away_ground"] += int(row["away_ground"])', 'pass'), (HI, 'for key in ("away_ground", "promotion_playoff"):', 'for key in ("away_ground",):'), (HI, 'for key in ("away_ground", "promotion_playoff"):', 'for key in ("promotion_playoff",):'), (HI, 'away_ground=bool(row.get("away_ground")),', 'away_ground=False,'),
 (HR, '        if "name" in row:\n            subject += f" 东道主 {row[\'name\']}"\n', ''), (HR, '            "neutral",\n            "away_ground",\n            "promotion_playoff",\n', '            "neutral",\n'), (HR, '                    "neutral",\n                    "away_ground",\n', '                    "neutral",\n'), (ML, 'if (league, day, sides) in venues.hosts:', 'if False:'),
 (G + "formal.py", 'sorted(model.league_index.keys() - {PROMOTION_PLAYOFFS})', 'sorted(model.league_index)'),
 (G + "t164_replay.py", 'for row in _full_training_rows(rows):', 'for row in rows:'), (G + "t164_replay.py", 'questions.append(dict(row, league=target["league"]))', 'questions.append(row)'),
 (G + "t164_replay.py", '        if self.metric_profile == FULL_METRIC_PROFILE:\n            rows = _questions(self.corpus, rows)\n', '        rows = _questions(self.corpus, rows)\n'),
 (G + "t164_replay.py", '        if self.metric_profile == FULL_METRIC_PROFILE:\n            rows = _questions(self.corpus, rows)\n', ''),
]
alive = []
for i, (p, a, b) in enumerate(MUT, 1):
    if only and i not in only: continue
    path = f"{tree}/{p}"; s = open(path, encoding="utf-8").read()
    if s.count(a) != 1: print(i, "对不上", s.count(a), p.split("/")[-1], a[:80].replace("\n", "⏎")); continue
    open(path, "w", encoding="utf-8").write(s.replace(a, b))
    try:
        r = subprocess.run([runner, tree, "-x", "tests/test_t264_small_readings.py", "tests/test_t264_coach_cards.py", "tests/test_t182_neutral_venues.py"], capture_output=True, text=True)
    finally:
        open(path, "w", encoding="utf-8").write(s)
    if r.returncode == 0: alive.append(i); print(i, "漏", p.split("/")[-1], a[:110].replace("\n", "⏎"), "→", b[:60].replace("\n", "⏎"), flush=True)
print("共", len(MUT), "漏", len(alive), alive)
