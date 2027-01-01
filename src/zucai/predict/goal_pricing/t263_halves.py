"""T263-4. Whether a side creates its chances before the break or after it.

The month's earned-goal regression prices each half as if it had lasted the whole match. The
log ratio of the two prices is how far that attack leaned towards the first half. Most lean the
other way, so the competition's mean of the year before is taken off. Before the break the score
has steered the play less: equal full-match numbers may mean more for a side that earned them
early. A side without measured halves reads zero, and so does one like the others.
"""

import hashlib
import logging
import re
import sqlite3
from contextlib import closing
from copy import copy
from pathlib import Path

import numpy as np
import pandas as pd

from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import _dated
from zucai.predict.goal_pricing.model import TEAM_BLANK_METRICS
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.predict.goal_pricing.t263_referees import above_average
from zucai.sources.apif_stats import STAT_TYPES
from zucai.stats_halves import read_halves

# Set before the first trial, which may only use matches from before August 2025.
PRIOR_MATCHES = 10
FOLDER = Path("state/half_statistics")
HALF_FILE = re.compile(r"state/half_statistics/[0-9]{4}-(?:0[1-9]|1[0-2])\.jsonl")
_SIDES = ("home", "away")


def list_files(root):
    """The files a copy of this archive must carry. Older archives have none."""
    return tuple(sorted((Path(root) / FOLDER).glob("*.jsonl")))


def _as_matches(row):
    """Both halves of one page as two rows of technical numbers, doubled where they count."""
    halves = ({}, {})
    for side, pair in zip(
        _SIDES,
        ((row.home_first, row.home_second), (row.away_first, row.away_second)),
        strict=True,
    ):
        stats = ({}, {})
        for (key, unit), first, second in zip(STAT_TYPES.values(), *pair, strict=True):
            # The page leaves a card or an offside that never happened blank, like one it lacks.
            if first is None or second is None or key in TEAM_BLANK_METRICS:
                continue
            for values, value in zip(stats, (first, second), strict=True):
                values[key] = value if unit == "%" else 2 * value
        if not stats[0]:
            return None
        tier = "xg" if "expected_goals" in stats[0] else "api"
        for half, values in zip(halves, stats, strict=True):
            half.update({"stat_tier": tier, f"{side}_stats": values, f"{side}_stat_tier": tier})
    return halves


class HalfHistory:
    """Every measured match by its provider's number, with the moment its halves may be used."""

    def __init__(self, pages=(), fixtures=None, files=()):
        """pages: {fixture number: (clock, first half, second half)}. fixtures: {match: number}."""
        self._pages, self._fixtures = dict(pages), fixtures or {}
        digest = hashlib.sha256(b"".join(path.read_bytes() for path in files)).hexdigest()
        self.receipt = dict(files=len(files), matches=len(self._pages), sha256=digest)

    @classmethod
    def for_day(cls, database):
        """Only daily inference may continue if a verified file turns out to be unreadable."""
        try:
            return cls.read(database)
        except (OSError, ValueError, OverflowError) as exc:
            logging.getLogger(__name__).warning(
                "上下半场的数没有还原，要用它的版本这一班都当没有：%s", exc
            )
            return cls()

    @classmethod
    def read(cls, database):
        """The halves beside this database. An archive without them has measured none."""
        path = Path(database).resolve(strict=True)
        pages = {}
        for number, row in read_halves(path.parent / FOLDER).items():
            if row.outcome == "ok" and (halves := _as_matches(row)) is not None:
                pages[str(number)] = (_dated(utc(row.kickoff), utc(row.captured)).value, *halves)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            fixtures = dict(
                db.execute(
                    "SELECT DISTINCT match_id, provider_fixture_id FROM match_stats"
                    " WHERE provider = 'apif'"
                )
            )
        return cls(pages, fixtures, list_files(path.parent))

    def truncated(self, cutoff):
        """Independently remove what was not known yet, for replay cutoff audits."""
        past, limit = copy(self), utc(cutoff).value
        past._pages = {number: page for number, page in self._pages.items() if page[0] < limit}
        return past

    def page(self, members, limit):
        """The one measured page of this match known before a moment."""
        numbers = {self._fixtures[member] for member in members if member in self._fixtures}
        page = self._pages.get(numbers.pop()) if len(numbers) == 1 else None
        return page if page is not None and page[0] < limit else None


class Halves:
    """One fold's measured matches, and how far each side had leaned by any moment."""

    def __init__(self, history, rows, cutoff, form, members):
        self.cutoff, self.form = utc(cutoff), form
        found = []
        for index, row in enumerate(rows):
            events = [row.get(f"{side}_events") or {} for side in _SIDES]
            if any((event.get("red_fraction") or 0) > 0 for event in events):
                continue  # Eleven against ten after the card says nothing about the break.
            page = history.page(members(row, self.cutoff), self.cutoff.value)
            if page is not None:
                found.append((index, page))
        self._leans, self._first = {}, None
        if found:
            earned = form.earned_at(self.cutoff)
            first, second = (
                np.log(earned.targets([page[half] for _, page in found], require_technical=True))
                for half in (1, 2)
            )
            played = [rows[index] for index, _ in found]
            leagues = np.array([row["league"] for row in played], dtype=object)
            kickoffs = np.array([utc(row["kickoff_utc"]).value for row in played])
            # A page never counts before its own result does.
            known = [utc(row["available_utc"]).value for row in played]
            clocks = np.maximum([page[0] for _, page in found], known)
            usual = [above_average(leagues, kickoffs, lean, clocks) for lean in (first - second).T]
            for row, clock, home, away in zip(played, clocks.tolist(), *usual, strict=True):
                if np.isfinite(home) and np.isfinite(away):
                    self._leans[row["match_id"]] = (clock, float(home), float(away))
        if self._leans:
            self._first = min(clock for clock, *_ in self._leans.values())
        self.training = np.zeros((len(rows), 2, 2))
        for index, row in enumerate(rows if self._leans else ()):
            at = utc(row["kickoff_utc"]).value
            if at > self._first:
                self.training[index] = [self._side(row, side, at)[1:3] for side in _SIDES]

    def _side(self, row, side, at):
        """Measured matches among the last twenty at its level, both leans and the newest clock."""
        team, kind = row[f"{side}_id"], competition_kind(row["league"])
        kickoff = utc(row["kickoff_utc"]).value
        league = row["league"]
        if kind not in {"league", "national"}:
            league = self.form._domestic_level(team, kickoff, at)
        games = self.form._window(team, league, kind == "national", kickoff, at) if league else ()
        count, own, other, latest = 0, 0.0, 0.0, None
        for game in games:
            clock, home, away = self._leans.get(game.match_id, (at, 0.0, 0.0))
            if clock < at:
                count += 1
                mine, theirs = (home, away) if team == game.home else (away, home)
                own, other = own + mine, other + theirs
                latest = clock if latest is None else max(latest, clock)
        shrink = count + PRIOR_MATCHES
        return count, own / shrink, other / shrink, latest

    def evidence(self, target):
        """What a forecast of this match may use, for both sides."""
        at = min(self.cutoff, utc(target["kickoff_utc"])).value
        result = {}
        for side in _SIDES:
            count, own, other, latest = self._side(target, side, at)
            latest = None if latest is None else pd.Timestamp(latest, tz="UTC").isoformat()
            result[side] = dict(matches=count, attack=own, defense=other, latest_utc=latest)
        return result
