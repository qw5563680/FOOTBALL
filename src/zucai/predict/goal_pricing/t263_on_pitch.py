"""What happened while each player was on the pitch, known strictly before every month start."""

from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from itertools import groupby
from math import fsum
from operator import itemgetter

import numpy as np
from scipy.sparse import csr_matrix

from zucai.predict.goal_pricing.absence_history import SIDES
from zucai.predict.goal_pricing.model import at_home

# Fixed on fixtures before August 2025. A replay only switches the input on or off.
HALF_LIFE_DAYS = 730
RIDGE = 1000.0
USUAL_MATCHES = 8
RECENT_MATCHES = 3
TEAM_MATCHES = 5
VIDEO_DAYS = 365
_DAY = 86400
_DISMISSALS = ("red card", "second yellow card", "yellow red card")
NOBODY = 0  # Comes on for a dismissed player. A substitution without a number has None.


@dataclass(frozen=True, slots=True)
class EventPage:
    """One whole page: goals, changes of the men on the pitch, and what the referee took back."""

    goals: tuple = ()  # (minute, side)
    changes: tuple = ()  # (minute, side, off, on), in page order
    sent_off: tuple = (frozenset(), frozenset())
    cancelled: tuple = (0, 0)
    video: bool = False
    timed: bool = True
    booked: int = 0  # Yellow cards of both sides.


@dataclass(frozen=True, slots=True)
class Stints:
    minutes: np.ndarray
    goals: np.ndarray  # one column per side
    men: np.ndarray  # eleven places per side; an empty place is zero


def read_page(items):
    """Keep the first ninety minutes. Stoppage time belongs to minute 45 or 90."""
    if not items:
        return None
    goals, changes = [], []
    sent_off, cancelled = (set(), set()), [0, 0]
    video, timed, booked = False, True, 0
    for item in items:
        kind, detail, elapsed, extra, player, other = item.value
        side, detail = SIDES.index(item.side), detail.casefold()
        dismissal = kind == "Card" and detail in _DISMISSALS
        booked += kind == "Card" and detail == "yellow card" and 0 <= (elapsed or 0) <= 90
        if kind == "Var" and elapsed is not None and 0 <= elapsed <= 90:
            video = True
            cancelled[side] += detail.startswith(("goal cancelled", "goal disallowed"))
        # A dismissal in extra time still matters for the next match, not for the stints.
        elif dismissal and player is not None:
            sent_off[side].add(player)
        if not (kind in ("Goal", "subst") or dismissal):
            continue
        if elapsed is None:
            timed = False
            continue
        if not 0 <= elapsed <= 90:
            continue
        minute = max(elapsed, 1)
        if kind != "Goal":
            # event:9 comes before event:10.
            order = minute, extra or 0, dismissal, len(item.key), item.key
            changes.append((order, (minute, side, player, NOBODY if dismissal else other)))
        elif detail != "missed penalty":
            goals.append((minute, side))
    return EventPage(
        tuple(sorted(goals)),
        tuple(change for _, change in sorted(changes, key=itemgetter(0))),
        tuple(map(frozenset, sent_off)),
        tuple(cancelled),
        video,
        timed,
        booked,
    )


def cut_stints(page, starters, score):
    """Cut the match wherever its men change. None unless names and goals both add up."""
    if page is None or not page.timed or any(len(set(xi)) != 11 for xi in starters):
        return None
    if tuple(sum(side == i for _, side in page.goals) for i in (0, 1)) != tuple(score):
        return None
    on = [set(xi) for xi in starters]
    rows, before = [], 0
    moments = [(minute, tuple(group)) for minute, group in groupby(page.changes, itemgetter(0))]
    for minute, changes in (*moments, (90, ())):
        if minute > before:
            scored = [
                sum(before < when <= minute and side == i for when, side in page.goals)
                for i in (0, 1)
            ]
            men = [player for xi in on for player in (*sorted(xi), *[0] * (11 - len(xi)))]
            rows.append((minute - before, scored, men))
        before = minute
        for _, side, off, new in changes:
            xi = on[side]
            if new == NOBODY:  # A coach or a man on the bench changes nothing.
                xi.discard(off)
            elif None in (off, new):
                return None
            elif off in xi and new not in xi:
                xi.remove(off)
                xi.add(new)
            elif new in xi and off not in xi:  # Printed the other way round.
                xi.remove(new)
                xi.add(off)
            else:
                return None
    minutes, goals, men = zip(*rows, strict=True)
    return Stints(
        np.asarray(minutes, dtype=float), np.asarray(goals, dtype=float), np.asarray(men, np.int32)
    )


def _solve(multiply, diagonal, target):
    """Conjugate gradients from zero, so a fit never depends on which month came before."""
    x = np.zeros_like(target)
    residual = target.copy()
    step = residual / diagonal
    direction, size = step.copy(), residual @ step
    goal = 1e-20 * size
    for _ in range(500):
        if size <= goal:
            return x
        image = multiply(direction)
        length = size / (direction @ image)
        x += length * direction
        residual -= length * image
        step = residual / diagonal
        previous, size = size, residual @ step
        direction = step + size / previous * direction
    raise ArithmeticError("在场攻防分未收敛")


def fit_scores(month, games, grounds=None):
    """Ridge attack and defence per player, given who else was there and who had more men.

    grounds holds at_home per match. Without it every listed home side had its own ground.
    """
    minutes = np.concatenate([game.minutes for _, game in games])
    goals = np.concatenate([game.goals for _, game in games])
    men = np.concatenate([game.men for _, game in games])
    ages = [(month - kickoff).total_seconds() / _DAY for kickoff, _ in games]
    stints = [len(game.minutes) for _, game in games]
    ages = np.repeat(ages, stints)
    grounds = [(True, False)] * len(games) if grounds is None else grounds
    own, others = np.repeat(np.asarray(grounds, dtype=float), stints, axis=0).T
    weights = minutes / 90 * 0.5 ** (ages / HALF_LIFE_DAYS)
    rates = goals * (90 / minutes)[:, None]
    present = men > 0
    players, columns = np.unique(men[present], return_inverse=True)
    places = np.zeros(men.shape, dtype=np.int32)
    places[present] = columns
    n = len(players)

    def incidence(half):
        there = present[:, half]
        ends = np.concatenate(([0], np.cumsum(there.sum(axis=1))))
        return csr_matrix((np.ones(ends[-1]), places[:, half][there], ends), shape=(len(men), n))

    home, away = incidence(slice(11)), incidence(slice(11, 22))
    home_t, away_t = home.T.tocsr(), away.T.tocsr()
    extra_men = (present[:, :11].sum(axis=1) - present[:, 11:].sum(axis=1)).astype(float)
    ridge = np.concatenate(([1.0] * 3, np.full(2 * n, RIDGE)))

    def forward(x):
        attack, defense = x[3 : 3 + n], x[3 + n :]
        lead = x[2] * extra_men
        return (
            x[0] + own * x[1] + lead + home @ attack - away @ defense,
            x[0] + others * x[1] - lead + away @ attack - home @ defense,
        )

    def on_own_ground(left, right):
        return (own * left).sum() + (others * right).sum()

    def backward(left, right):
        return np.concatenate(
            (
                [left.sum() + right.sum(), on_own_ground(left, right), extra_men @ (left - right)],
                home_t @ left + away_t @ right,
                -(away_t @ left + home_t @ right),
            )
        )

    def multiply(x):
        left, right = forward(x)
        return backward(weights * left, weights * right) + ridge * x

    played = home_t @ weights + away_t @ weights
    total = weights.sum()
    diagonal = ridge + np.concatenate(
        ([2 * total, on_own_ground(weights, weights), 2 * weights @ extra_men**2], played, played)
    )
    x = _solve(multiply, diagonal, backward(weights * rates[:, 0], weights * rates[:, 1]))
    receipt = dict(
        matches=len(games),
        stints=len(men),
        players=n,
        goals_per_side=float(x[0]),
        home=float(x[1]),
        extra_man=float(x[2]),
    )
    return PitchScores(month, players, x[3 : 3 + n], x[3 + n :], receipt)


class PitchScores:
    """Scores frozen at one month start. A player nobody has seen yet counts as average."""

    def __init__(self, month, players=(), attack=(), defense=(), receipt=None):
        self.month = month
        self.receipt = receipt or dict(matches=0, stints=0, players=0)
        self.video_leagues = frozenset()
        self._scores = {
            int(player): (float(a), float(d))
            for player, a, d in zip(players, attack, defense, strict=True)
        }
        self._usual = {}

    def total(self, xi):
        scores = [self._scores[player] for player in xi if player in self._scores]
        return tuple(fsum(score[axis] for score in scores) for axis in (0, 1))

    def mean(self, elevens, weights=None):
        totals = [self.total(xi) for xi in elevens]
        weights = [1.0] * len(totals) if weights is None else weights
        size = fsum(weights)
        return tuple(
            fsum(w * total[axis] for w, total in zip(weights, totals, strict=True)) / size
            for axis in (0, 1)
        )

    def usual(self, team, games):
        """Two-year half-life over every eleven known at the month start."""
        if team not in self._usual:
            games = [game for game in games if len(game.starters) == 11]
            weights = [
                0.5 ** ((self.month - game.kickoff).total_seconds() / _DAY / HALF_LIFE_DAYS)
                for game in games
            ]
            self._usual[team] = (
                self.mean([game.starters for game in games], weights)
                if len(games) >= USUAL_MATCHES
                else None,
                len(games),
            )
        return self._usual[team]

    def evidence(self, team, xi, recent, games):
        """How the last ten elevens differ from the usual one, and this one from the last ten."""
        usual, n = self.usual(team, games)
        latest = self.mean([game.starters for game in recent]) if recent else None
        known = len(recent) >= RECENT_MATCHES
        first = tuple(a - b for a, b in zip(latest, usual, strict=True)) if known and usual else ()
        today = self.total(xi) if known and len(xi) == 11 else None
        second = tuple(a - b for a, b in zip(today, latest, strict=True)) if today else ()
        return dict(
            zip(
                ("recent_attack", "recent_defense", "today_attack", "today_defense"),
                (*(first or (None, None)), *(second or (None, None))),
                strict=True,
            ),
            usual_matches=n,
        )


class PitchHistory:
    """Pages and month-start scores shared by every fold that reads the same archive."""

    def __init__(self, corpus, players):
        self.corpus, self.players = corpus, players
        self._clocks, self._pages, self._games, self.months = {}, {}, {}, {}

    def clocks(self, members):
        if members not in self._clocks:
            self._clocks[members] = sorted(self.corpus.event_clocks(members))
        return self._clocks[members]

    def page(self, members, at):
        key = members, bisect_left(self.clocks(members), at)
        if key not in self._pages:
            self._pages[key] = read_page(self.corpus.event_page(members, at))
        return self._pages[key]

    def game(self, row, members, page, at):
        """The match cut into stints, or None when its names or goals do not add up."""
        teams = self.players._match_data(members, row["kickoff_utc"], at).teams
        starters = tuple(match.starters for _, _, match in teams)
        score = row["home_goals"], row["away_goals"]
        key = members, bisect_left(self.clocks(members), at), starters, score
        if key not in self._games:
            self._games[key] = cut_stints(page, starters, score)
        return self._games[key]

    def scores(self, month, rows, venues=None):
        """Fit one month. venues marks the grounds of rows that did not pass full_history."""
        key = month, venues is not None
        if key not in self.months:
            games, grounds, leagues = [], [], set()
            for row in rows:
                members = self.players._members(row, month)
                page = self.page(members, month)
                if page is None:
                    continue
                kickoff = row["kickoff_utc"]
                if page.video and (month - kickoff).total_seconds() < VIDEO_DAYS * _DAY:
                    leagues.add(row["league"])
                if (game := self.game(row, members, page, month)) is not None:
                    games.append((kickoff, game))
                    grounds.append(at_home(venues.apply(row) if venues else row))
            scores = fit_scores(month, games, grounds) if games else PitchScores(month)
            scores.video_leagues = frozenset(leagues)
            self.months[key] = scores
        return self.months[key]


def shape_evidence(recent):
    """Defenders and forwards in the last three elevens against the last ten."""
    lines = [Counter(game.lines.values()) for game in recent if len(game.lines) == 11]
    if len(lines) < TEAM_MATCHES:
        return dict(defenders=None, forwards=None)
    return {
        name: float(np.mean([n[line] for n in lines[:3]]) - np.mean([n[line] for n in lines]))
        for name, line in (("defenders", "D"), ("forwards", "F"))
    }


def minutes_evidence(missing, recent):
    """How many full matches of men the roster takes away, by their minutes in the last ten."""
    rows = [game.minutes for game in recent if game.minutes]
    if missing is None or len(rows) < TEAM_MATCHES:
        return dict(absent_minutes=None)
    minutes = fsum(min(played.get(player, 0), 90) for played in rows for player in set(missing))
    return dict(absent_minutes=minutes / (90 * len(rows)))


def video_evidence(recent, leagues):
    """Goals taken back per match, only where the competition is known to use a video referee."""
    rows = [
        (game.page.cancelled[game.side], game.page.cancelled[1 - game.side])
        for game in recent
        if game.page is not None and game.league in leagues
    ]
    if len(rows) < TEAM_MATCHES:
        return dict(cancelled_for=None, cancelled_against=None)
    scored, conceded = np.mean(rows, axis=0)
    return dict(cancelled_for=float(scored), cancelled_against=float(conceded))
