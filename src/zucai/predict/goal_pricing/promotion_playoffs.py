"""Promotion play-offs that the archive files under the upper league.

A play-off joins two divisions. Both teams' strength learns from it. The upper league's scoring
level and home advantage do not.
"""

import json
from bisect import bisect_left
from collections import defaultdict

import pandas as pd

from zucai.predict.goal_pricing.known_schedule import read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import ADJUSTMENTS_PATH, league_round
from zucai.predict.goal_pricing.same_level_form import competition_kind

_MEMBERSHIP_WINDOW = pd.Timedelta(days=330)


class PromotionPlayoffs:
    """Which matches are play-offs is settled before kickoff, so no cutoff applies to a label."""

    def __init__(self, late_rounds=(), listed=()):
        self.late_rounds, self.listed = frozenset(late_rounds), frozenset(listed)

    @classmethod
    def read(cls, session, path=ADJUSTMENTS_PATH):
        rounds = read_schedule_rounds(session)
        # Files without any round: a person wrote down which matches were play-offs. The league
        # tables check these entries. The formal model must not stop at a table's other mistakes.
        entries = json.loads(path.read_bytes())["adjustments"]
        return cls(
            (key for key, label in rounds.items() if league_round(label) is False),
            (
                entry["match_id"]
                for entry in entries
                if isinstance(entry, dict)
                and entry.get("kind") == "playoff"
                and isinstance(entry.get("match_id"), str)
            ),
        )

    def mark(self, rows):
        """Mark listed games and late rounds with a team absent from league play for 330 days."""
        late, ordinary = [], defaultdict(list)
        for row in rows:
            if competition_kind(row["league"]) != "league":
                continue
            if not self.listed.isdisjoint(row["member_ids"]):
                row["promotion_playoff"] = True
            elif not self.late_rounds.isdisjoint(row["member_ids"]):
                late.append(row)
            else:
                for side in ("home_id", "away_id"):
                    ordinary[row["league"], row[side]].append(row["kickoff_utc"])
        for days in ordinary.values():
            days.sort()

        def belongs(league, team, kickoff):
            days = ordinary.get((league, team), ())
            first = bisect_left(days, kickoff - _MEMBERSHIP_WINDOW)
            return first < len(days) and days[first] < kickoff

        for row in late:
            if not all(
                belongs(row["league"], row[side], row["kickoff_utc"])
                for side in ("home_id", "away_id")
            ):
                row["promotion_playoff"] = True
