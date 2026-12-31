"""Draws that the new model's own score table misses (T275).

Two goal rates make the table. On known league matches it prices 0:0 and 1:1 well, but too few
of 2:2 and higher. In every other kind of competition a given number of goals ends in a wide win
more often than it says. Correcting that alone would take too many draws away, so the two are
learned together. The second match of a tie whose first match had a winner ends level less
often. These gaps are learned from known results, after every other correction.
"""

import re
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import pandas as pd

from zucai.predict.base import utc
from zucai.predict.goal_pricing.model import (
    _LOG_FACTORIALS,
    _SCORE_VALUES,
    _adjust_log_rates,
    _rho_interval,
)
from zucai.predict.goal_pricing.same_level_form import competition_kind

RIDGE = 20.0  # A mild pull toward "no change", fixed in advance.
TIE_DAYS = pd.Timedelta(days=40)
OTHER_KINDS = ("cup", "uefa", "national", "other")
_LOW = _SCORE_VALUES <= 1
_SCORES = np.indices((len(_SCORE_VALUES),) * 2).reshape(2, -1)
_GAP = _SCORES[0] - _SCORES[1]
_SHAPES = np.stack(((_GAP == 0).astype(float), _GAP**2 / 4))  # How level and how lopsided.
_TOTALS = np.equal.outer(np.arange(2 * _SCORES.max() + 1), _SCORES.sum(axis=0)).astype(float)
_NO_TIE = re.compile(r"-\s*\d+\s*$|friendl")  # "Group A - 3", "League Stage - 5", "Friendlies 1".


@dataclass(frozen=True, slots=True)
class DrawFactors:
    """Zero log factors leave the score table unchanged."""

    low: float  # League matches, 0:0 and 1:1.
    high: float  # League matches, 2:2 and above.
    tie: float  # The second match of a tie whose first match had a winner.
    # Every other kind: draws, then wide wins, among scores with the same number of goals.
    kinds: dict[str, list[float]]

    def apply(self, matrix, kind, decided):
        if kind == "league":
            if self.low == self.high == 0:
                return matrix
            factors = np.where(_LOW, self.low, self.high)
        else:
            if any(self.kinds[kind]):
                matrix = reshape(matrix[None], self.kinds[kind])[0]
            if not decided or self.tie == 0:
                return matrix
            factors = np.full(len(_SCORE_VALUES), self.tie)
        matrix = matrix.copy()
        matrix[_SCORE_VALUES, _SCORE_VALUES] *= np.exp(factors)
        return matrix / matrix.sum()


def reshape(tables, factors):
    """Move chance between scores with one goal total only. The totals never change."""
    flat = tables.reshape(len(tables), _GAP.size)
    moved = flat * np.exp(np.asarray(factors) @ _SHAPES)
    before, after = flat @ _TOTALS.T, moved @ _TOTALS.T
    moved *= np.divide(before, after, out=np.ones_like(before), where=after > 0) @ _TOTALS
    return moved.reshape(tables.shape)


def _score_terms(log_rates, levels, dispersion, rho):
    logs = _adjust_log_rates(log_rates, np.asarray(levels)[:, None], dispersion)
    home, away = np.exp(logs).T
    rho = np.clip(rho, *_rho_interval(home, away))
    cells = logs[:, :, None] * _SCORE_VALUES - _LOG_FACTORIALS
    # A per-side scale cancels in normalization, even at the bounds of the fitted rates.
    cells -= cells.max(axis=2, keepdims=True)
    return np.exp(cells), home, away, rho


def score_tables(log_rates, levels, *, dispersion, rho):
    """The table that ``score_matrix`` gives each match, for many matches at once."""
    cells, home, away, rho = _score_terms(log_rates, levels, dispersion, rho)
    tables = cells[:, 0, :, None] * cells[:, 1, None, :]
    tables[:, 0, 0] *= 1 - home * away * rho
    tables[:, 0, 1] *= 1 + home * rho
    tables[:, 1, 0] *= 1 + away * rho
    tables[:, 1, 1] *= 1 - rho
    return tables / tables.sum(axis=(1, 2), keepdims=True)


def draw_shares(log_rates, levels, *, dispersion, rho):
    """The chances of 0:0 or 1:1, and of 2:2 and above, that ``score_matrix`` gives each match."""
    cells, home, away, rho = _score_terms(log_rates, levels, dispersion, rho)
    # The four adjusted cells cancel out in the total of the 0-9 table.
    total = cells.sum(axis=2).prod(axis=1)
    diagonal = cells[:, 0] * cells[:, 1]
    low = diagonal[:, 0] * (1 - home * away * rho) + diagonal[:, 1] * (1 - rho)
    high = diagonal[:, ~_LOW].sum(axis=1)
    return np.column_stack((low, high)) / total[:, None]


def _fit(shares, hits, weights):
    """Learn one factor per column, holding all other scores fixed."""
    factors = np.zeros(shares.shape[1])
    observed, rest = weights @ hits, 1 - shares.sum(axis=1)
    for _ in range(100):
        raised = shares * np.exp(factors)
        expected = raised / (rest + raised.sum(axis=1))[:, None]
        gradient = observed - weights @ expected - RIDGE * factors
        curvature = np.diag(weights @ expected + RIDGE) - expected.T @ (expected * weights[:, None])
        step = np.linalg.solve(curvature, gradient)
        factors = factors + step
        if np.abs(step).max() < 1e-10:
            return factors
    raise ValueError("平局修正没有学出稳定的数")


def _fit_shape(tables, goals, weights):
    """The same maximum likelihood, given each match's number of goals."""
    factors = np.zeros(len(_SHAPES))
    if not len(goals):
        return factors
    cells = np.minimum(goals, _SCORE_VALUES[-1]).astype(int) @ [len(_SCORE_VALUES), 1]
    # Only scores with the observed number of goals compete with the observed score.
    rivals = tables.reshape(len(tables), -1) * _TOTALS[_SCORES.sum(axis=0)[cells]]
    observed = weights @ _SHAPES[:, cells].T
    for _ in range(100):
        shares = rivals * np.exp(factors @ _SHAPES)
        shares /= shares.sum(axis=1, keepdims=True)
        expected = shares @ _SHAPES.T
        gradient = observed - weights @ expected - RIDGE * factors
        spread = (
            _SHAPES * (weights @ shares) @ _SHAPES.T - (expected * weights[:, None]).T @ expected
        )
        step = np.linalg.solve(spread + RIDGE * np.eye(len(factors)), gradient)
        factors = factors + step
        if np.abs(step).max() < 1e-10:
            return factors
    raise ValueError("比分松紧没有学出稳定的数")


class DrawHistory:
    """What every configuration at one cutoff shares: known results and decided ties."""

    def __init__(self, rows, goals, weights, levels, known_results, schedule):
        self._goals, self._weights, self._levels = goals, weights, np.asarray(levels)
        self._kinds = np.asarray([competition_kind(row["league"]) for row in rows], dtype=object)
        self._schedule, self._rounds = schedule, schedule.rounds
        self._games = defaultdict(list)
        for row in known_results:
            if label := self._label(row):
                key = (schedule.competition(row["league"]), label, row["home_id"], row["away_id"])
                self._games[key].append(row)
        self._decided = np.asarray(
            [self.decided_first_leg(row, row["kickoff_utc"]) is not None for row in rows],
            dtype=bool,
        )

    def _label(self, row):
        if competition_kind(row["league"]) == "league":
            return None
        label = (row.get("round_name") or self._rounds.get(row["match_id"]) or "").strip().lower()
        return None if _NO_TIE.search(label) else label

    def decided_first_leg(self, row, at):
        """The first match of this tie when it had a winner and was known before ``at``."""
        if not (label := self._label(row)):
            return None
        kickoff, at = utc(row["kickoff_utc"]), utc(at)
        league = self._schedule.competition(row["league"])
        games = [
            game
            for game in self._games.get((league, label, row["away_id"], row["home_id"]), ())
            if kickoff - TIE_DAYS <= utc(game["kickoff_utc"]) < kickoff
            and utc(game["available_utc"]) < at
        ]
        if not games:
            return None
        first = max(games, key=lambda game: utc(game["kickoff_utc"]))
        return first if first["home_goals"] != first["away_goals"] else None

    def factors(self, log_rates, *, dispersion, rho):
        """Learn from known matches what tables made from these rates miss."""
        settings, domestic = dict(dispersion=dispersion, rho=rho), self._kinds == "league"
        shares = draw_shares(log_rates[domestic], self._levels[domestic], **settings)
        drawn, low = self._goals[:, 0] == self._goals[:, 1], self._goals.max(axis=1) <= 1
        hits = np.column_stack((drawn & low, drawn & ~low)).astype(float)
        league = _fit(shares, hits[domestic], self._weights[domestic])
        kinds, level = {}, np.zeros(len(drawn))
        for kind in OTHER_KINDS:
            pick = self._kinds == kind
            if not pick.any():
                kinds[kind] = [0.0, 0.0]
                continue
            tables = score_tables(log_rates[pick], self._levels[pick], **settings)
            shape = _fit_shape(tables, self._goals[pick], self._weights[pick])
            kinds[kind] = shape.tolist()
            level[pick] = np.trace(reshape(tables, shape), axis1=1, axis2=2)
        tie = self._decided & ~domestic
        second = _fit(level[tie, None], drawn[tie, None].astype(float), self._weights[tie])
        return DrawFactors(*league.tolist(), *second.tolist(), kinds)
