"""T164 earned-goal form on the exact T157 match windows."""

from bisect import bisect_left
from collections import defaultdict
from functools import lru_cache

import numpy as np
import pandas as pd

from zucai.predict.base import utc
from zucai.predict.goal_pricing.model import (
    FULL_METRIC_PROFILE,
    LEGACY_METRIC_PROFILE,
    STAT_TIERS,
    earned_feature_names,
    fit_earned_goals,
)
from zucai.predict.goal_pricing.same_level_form import WINDOWS, FormHistory, _ratio


class _EarnedSeason:
    """Prefix totals of complete technical games at their actual knowledge times."""

    def __init__(self, games, revisions, earned):
        games_by_id = {game.match_id: game for game in games}
        data = [
            (match_id, time, row) for match_id in games_by_id for time, row in revisions(match_id)
        ]
        estimates = earned.targets((row for _, _, row in data), require_technical=True)
        by_game = defaultdict(dict)
        for (match_id, time, row), pair in zip(data, estimates, strict=True):
            time = max(time, games_by_id[match_id].known)
            observed = all(
                row.get(f"{side}_stats")
                and row.get(f"{side}_stat_tier", row.get("stat_tier")) in STAT_TIERS
                for side in ("home", "away")
            )
            by_game[match_id][time] = (
                observed,
                tuple(pair) if observed and np.isfinite(pair).all() else None,
            )

        self._games = {}
        changes = []
        for match_id, versions in by_game.items():
            times, readings = [], []
            previous = (0.0, 0.0, 0)
            for time, reading in sorted(versions.items()):
                times.append(time)
                readings.append(reading)
                _observed, pair = reading
                if pair is None and previous[2] == 0:
                    continue
                if pair is not None and games_by_id[match_id].away_ground:
                    pair = pair[::-1]
                current = (*pair, 1) if pair is not None else (0.0, 0.0, 0)
                changes.append((time, *(v - old for v, old in zip(current, previous, strict=True))))
                previous = current
            self._games[match_id] = (times, readings)

        changes.sort()
        self._times = [change[0] for change in changes]
        self._totals = np.cumsum([(0.0, 0.0, 0), *(change[1:] for change in changes)], axis=0)

    def reading(self, match_id, cutoff):
        history = self._games.get(match_id)
        if history is None:
            return False, None
        times, readings = history
        index = bisect_left(times, cutoff)
        return readings[index - 1] if index else (False, None)

    def means(self, cutoff):
        home, away, count = self._totals[bisect_left(self._times, cutoff)]
        return (home / count, away / count) if count else (0.0, 0.0)


def _empty_windows():
    return {
        size: {
            "technical_count": 0,
            "earned_count": 0,
            "earned_goals_for": None,
            "earned_goals_against": None,
            "earned_attack_ratio": 1.0,
            "earned_defense_ratio": 1.0,
            "technical_match_ids": [],
            "earned_match_ids": [],
        }
        for size in WINDOWS
    }


class TechnicalFormHistory(FormHistory):
    """Preserve goals-only windows and add earned ratios without imputing missing games."""

    def __init__(self, rows, corpus, *, earned_models=None, metric_profile=LEGACY_METRIC_PROFILE):
        earned_feature_names(extended=True, metric_profile=metric_profile)
        rows = tuple(rows)
        super().__init__(rows)
        self.corpus = corpus
        self.metric_profile = metric_profile
        self.on_month_fit = None
        self.earned_models = {} if earned_models is None else earned_models
        # In-memory corpora used by callers can omit this optimization hint.
        first = getattr(corpus, "first_team_technical_utc", pd.Timestamp.min)
        if metric_profile == FULL_METRIC_PROFILE:
            first = getattr(corpus, "first_full_team_technical_utc", first)
        self._first_team_technical = None if first is None else first.value
        self._rows = {row["match_id"]: row for row in rows}
        self._form_games = {game.match_id: game for game in self._games}
        self._seasons = defaultdict(list)
        for game in self._games:
            self._seasons[game.league, game.season].append(game)
        self._earned_season = lru_cache(maxsize=1024)(self._build_earned_season)
        self._technical_opponent = lru_cache(maxsize=131072)(self._technical_opponent_raw)

    @staticmethod
    def _month(cutoff):
        return utc(cutoff).normalize().replace(day=1)

    def _prefix_identity(self, game):
        if self.metric_profile != FULL_METRIC_PROFILE:
            return game
        # These same links select the revision series in technical_revisions.
        row = self._rows[game.match_id]
        return game, row.get("member_ids", (game.match_id,)), row.get("result_equivalents", ())

    def earned_at(self, cutoff):
        month = self._month(cutoff)
        if month not in self.earned_models:
            rows = (
                self.corpus.view(
                    month,
                    with_schedule=False,
                    extended_technical=True,
                    **(
                        {"metric_profile": self.metric_profile}
                        if self.metric_profile == FULL_METRIC_PROFILE
                        else {}
                    ),
                )
                if self._has_possible_technical(month.value)
                else ()
            )
            self.earned_models[month] = fit_earned_goals(
                rows, cutoff=month, extended=True, metric_profile=self.metric_profile
            )
            if self.on_month_fit is not None and rows:
                self.on_month_fit(month, rows, self.earned_models[month])
        return self.earned_models[month]

    def _has_possible_technical(self, cutoff):
        return self._first_team_technical is not None and self._first_team_technical < cutoff

    def _build_earned_season(self, league, season, month):
        return _EarnedSeason(
            self._seasons[league, season],
            lambda match_id: self.corpus.technical_revisions(
                self._rows[match_id],
                **(
                    {"metric_profile": self.metric_profile}
                    if self.metric_profile == FULL_METRIC_PROFILE
                    else {}
                ),
            ),
            self.earned_at(month),
        )

    def _technical_opponent_raw(self, team, league, national, kickoff, shrink):
        games = self._window(team, league, national, kickoff, kickoff)
        windows = self._earned_windows(team, games, national, kickoff, shrink, adjusted=False)
        return {
            size: (row["earned_attack_ratio"], row["earned_defense_ratio"])
            for size, row in windows.items()
        }

    def _earned_windows(self, team, games, national, cutoff, shrink, *, adjusted):
        if not games or not self._has_possible_technical(cutoff):
            return _empty_windows()
        month = self._month(pd.Timestamp(cutoff, unit="ns", tz="UTC"))
        samples = []
        for game in games:
            season = self._earned_season(game.league, game.season, month)
            observed, pair = season.reading(game.match_id, cutoff)
            match_id = game.match_id if observed else None
            means = season.means(cutoff) if pair is not None else (0.0, 0.0)
            if pair is None or not all(means):
                samples.append((match_id, None))
                continue
            if game.neutral:
                means = ((means[0] + means[1]) / 2,) * 2
            elif game.away_ground:
                means = means[::-1]
            opponent = game.away
            if team != game.home:
                pair, means, opponent = pair[::-1], means[::-1], game.home
            adjustment = (
                self._technical_opponent(opponent, game.league, national, game.kickoff, shrink)
                if adjusted
                else None
            )
            samples.append((match_id, (pair, means, adjustment)))

        result = {}
        for size in WINDOWS:
            technical_ids, earned_ids = [], []
            scored = conceded = expected_for = expected_against = 0.0
            adjusted_for = adjusted_against = 0.0
            for match_id, sample in samples[:size]:
                if match_id is not None:
                    technical_ids.append(match_id)
                if sample is None:
                    continue
                (goals, against), (exposure, exposure_against), adjustment = sample
                earned_ids.append(match_id)
                scored += goals
                conceded += against
                expected_for += exposure
                expected_against += exposure_against
                attack, defense = adjustment[size] if adjustment is not None else (1.0, 1.0)
                adjusted_for += goals / defense
                adjusted_against += against / attack
            count = len(earned_ids)
            result[size] = {
                "technical_count": len(technical_ids),
                "earned_count": count,
                "earned_goals_for": scored / count if count else None,
                "earned_goals_against": conceded / count if count else None,
                "earned_attack_ratio": _ratio(adjusted_for, expected_for, count, shrink),
                "earned_defense_ratio": _ratio(adjusted_against, expected_against, count, shrink),
                "technical_match_ids": technical_ids,
                "earned_match_ids": earned_ids,
            }
        return result

    def _side(self, row, side, kind, kickoff, cutoff, shrink, adjusted, include_match_ids):
        output = super()._side(row, side, kind, kickoff, cutoff, shrink, adjusted, True)
        games = [self._form_games[key] for key in output["windows"][WINDOWS[-1]]["match_ids"]]
        ratios = self._earned_windows(
            row[f"{side}_id"], games, kind == "national", cutoff, shrink, adjusted=adjusted
        )
        for size, window in output["windows"].items():
            window.update(ratios[size])
            if not include_match_ids:
                window.pop("match_ids")
                window.pop("technical_match_ids")
                window.pop("earned_match_ids")
        return output
