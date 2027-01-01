"""T263-3. Who referees a match, and how many more yellow cards than usual he shows.

Names come from the stored schedule pages, cards from the stored event and statistics pages.
A match without a name, a new man and one without countable cards all read zero, which is
what an average referee reads.
"""

import csv
import hashlib
import logging
import re
import sqlite3
import unicodedata
from collections import defaultdict
from contextlib import closing
from copy import copy
from pathlib import Path

import numpy as np
import pandas as pd

from zucai.league_registry import load_registry
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import _dated
from zucai.referees import FILES, read_referees

# Fixed on fixtures before August 2025. The owner decided that this input stays in.
PRIOR_MATCHES = 12
AVERAGE_DAYS = 365
AVERAGE_MATCHES = 30
AUDIT = Path("state/audit")
_SIDES = ("home", "away")
_DAY = 24 * 3600 * 10**9
_NEVER = np.iinfo(np.int64).max
_LETTERS = str.maketrans({"ø": "o", "ł": "l", "ı": "i", "đ": "d", "æ": "a"})


def list_files(root):
    """The files a copy of this archive must carry. Older archives have none."""
    return tuple(path for name in FILES if (path := Path(root) / AUDIT / name).is_file())


def sightings(root):
    """Check every stored row, even for a match outside this copy of the database."""
    for number, entries in read_referees(Path(root) / AUDIT).items():
        for at, name in entries:
            if number <= 0 or not name.strip():
                raise ValueError("裁判名字或比赛编号无效")
            yield number, utc(at), name


def words(text):
    """A name without accents, dots and capitals."""
    text = unicodedata.normalize("NFKD", text.casefold().translate(_LETTERS))
    return tuple(re.findall("[a-z]+", text.encode("ascii", "ignore").decode()))


def fits(full, other):
    """Whether two spellings from one country can be one man. A lone surname never is."""
    if len(set(full)) > 1 and set(full) == set(other):
        return True  # The surname may be printed first.
    # An initial or a short form opens the whole first name: M. or Mich for Michael.
    if not (full[0].startswith(other[0]) or other[0].startswith(full[0])):
        return False
    left, right = set(full[1:]), set(other[1:])
    return bool(left and right) and (left <= right or right <= left)


def people(days):
    """{(country, words): fullest spelling of the same man}, from the days each one worked.

    A shorter spelling joins the only fuller one it fits. It stays apart when it fits two
    men, or when both spellings worked on one day.
    """
    countries, full = defaultdict(list), {}
    for country, name in days:
        countries[country].append(name)
    for country, names in countries.items():
        men = {}
        for name in sorted(names, key=lambda name: (-len("".join(name)), name)):
            worked = set(days[country, name])
            found = [man for man, busy in men.items() if fits(man, name) and not busy & worked]
            man = found[0] if len(found) == 1 else name
            men.setdefault(man, set()).update(worked)
            full[country, name] = country, man
    return full


def _countries():
    """Where a referee without a country works. European competitions count as the world."""
    result = {}
    for entry in load_registry()["providers"]["apif"].values():
        config = entry["config"]
        name = entry.get("identity_country") or config.get("api_country") or config.get("country")
        result[config["league"]] = " ".join(words(name or "World"))
    return result


class RefereeHistory:
    """Every sighting of a name with the moment it may be used, oldest first per match."""

    def __init__(self, sightings=(), fixtures=None, files=()):
        """sightings: (fixture number, capture, clock, name). fixtures: {match: number}."""
        sightings = sorted(sightings, key=lambda row: row[:2])
        places = {name: n for n, name in enumerate(dict.fromkeys(row[3] for row in sightings))}
        rows = [(*row[:3], places[row[3]]) for row in sightings]
        self._rows = np.array(rows, dtype=np.int64).reshape(-1, 4)
        self._fixtures, self._spellings = fixtures or {}, tuple(places)
        self._countries, self._names = _countries(), {}
        digest = hashlib.sha256(b"".join(path.read_bytes() for path in files)).hexdigest()
        self.receipt = dict(files=len(files), rows=len(rows), sha256=digest)

    @classmethod
    def for_day(cls, database):
        """Only daily inference may continue if a verified file turns out to be unreadable."""
        try:
            return cls.read(database)
        except (OSError, ValueError, OverflowError, csv.Error) as exc:
            logging.getLogger(__name__).warning(
                "裁判的名字没有还原，要用它的版本这一班都当普通裁判：%s", exc
            )
            return cls()

    @classmethod
    def read(cls, database):
        """The names beside this database. An archive without them knows no referee."""
        path = Path(database).resolve(strict=True)
        kickoffs, fixtures = {}, {}
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            for match, kickoff in db.execute("SELECT match_id, kickoff_utc FROM matches"):
                if match.startswith("apif:"):
                    kickoffs[int(match[5:])] = kickoff
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE name = 'apif_fixture_index'"
            ).fetchone():
                for match, number, kickoff in db.execute(
                    "SELECT match_id, provider_fixture_id, kickoff_utc FROM apif_fixture_index"
                ):
                    fixtures[match] = int(number)
                    kickoffs.setdefault(int(number), kickoff)
        return cls(
            (
                (number, seen.value, _dated(kickoffs[number], seen).value, name)
                for number, seen, name in sightings(path.parent)
                if number in kickoffs
            ),
            fixtures,
            list_files(path.parent),
        )

    def truncated(self, cutoff):
        """Independently remove what was not known yet, for replay cutoff audits."""
        past = copy(self)
        past._rows = self._rows[self.known(cutoff)]
        return past

    def fixture(self, members):
        """The provider's number of this match, or zero when its rows disagree or have none."""
        numbers = {
            int(member[5:]) if member.startswith("apif:") else self._fixtures.get(member)
            for member in members
        } - {None}
        return numbers.pop() if len(numbers) == 1 else 0

    def known(self, cutoff):
        """Places of the sightings that count as known before this moment."""
        return np.flatnonzero(self._rows[:, 2] < utc(cutoff).value)

    def newest(self, numbers, places):
        """For each match, the place of its newest sighting among these, or -1."""
        result = np.full(len(numbers), -1)
        if len(places):
            last = np.searchsorted(self._rows[places, 0], numbers, side="right") - 1
            found = (last >= 0) & (self._rows[places[last], 0] == numbers)
            result[found] = places[last[found]]
        return result

    def seen(self, number, limit=None):
        """Places of one match's sightings captured before a moment, or of all of them."""
        begin, end = np.searchsorted(self._rows[:, 0], (number, number + 1))
        places = np.arange(begin, end)
        return places if limit is None else places[self._rows[places, 1] < utc(limit).value]

    def name(self, place, league):
        """(country, words) of one sighting. None when nothing of the name can be read."""
        spelling = self._rows[place, 3]
        key = int(spelling), league
        if key not in self._names:
            name, _, country = self._spellings[spelling].partition(",")
            country = " ".join(words(country)) or self._countries.get(league, "")
            self._names[key] = (country, found) if (found := words(name)) else None
        return self._names[key]

    def spelling(self, place):
        return self._spellings[self._rows[place, 3]], int(self._rows[place, 1])

    def clock(self, places):
        return self._rows[places, 2]


def yellow_cards(row, page):
    """Both sides' yellow cards in ninety minutes. Only a page with events may say none."""
    if page is not None:
        return page.booked
    counts = [(row.get(f"{side}_stats") or {}).get("yellow_cards") for side in _SIDES]
    return None if None in counts else sum(counts)


def above_average(leagues, kickoffs, cards, clocks):
    """Cards above the same competition's mean of the year before each match.

    Only matches whose cards were known by that kickoff are averaged. NaN without cards, or
    with fewer than thirty such matches.
    """
    result = np.full(len(cards), np.nan)
    counted = np.isfinite(cards)
    for league in np.unique(leagues[counted]):
        rows = np.flatnonzero(counted & (leagues == league))
        arrive = np.argsort(clocks[rows], kind="stable")
        # A late page never leaves before it came.
        gone = np.maximum(kickoffs[rows] + AVERAGE_DAYS * _DAY, clocks[rows])
        leave = np.argsort(gone, kind="stable")
        total = np.zeros(len(rows))
        number = np.zeros(len(rows), dtype=np.int64)
        for order, moments, sign in ((arrive, clocks[rows], 1), (leave, gone, -1)):
            place = np.searchsorted(moments[order], kickoffs[rows], side="left")
            total += sign * np.concatenate(([0.0], np.cumsum(cards[rows][order])))[place]
            number += sign * place
        usable = number >= AVERAGE_MATCHES
        result[rows[usable]] = cards[rows[usable]] - total[usable] / number[usable]
    return result


class Referees:
    """One fold's men: who is who by its cutoff, and what each had shown by any moment."""

    def __init__(self, history, rows, cutoff, pitch):
        self.history, self.cutoff = history, utc(cutoff)
        self._members = pitch.players._members
        members = [self._members(row, self.cutoff) for row in rows]
        numbers = np.array([history.fixture(ids) for ids in members], dtype=np.int64)
        places = history.newest(numbers, history.known(self.cutoff))
        names = [
            history.name(place, row["league"]) if place >= 0 else None
            for row, place in zip(rows, places, strict=True)
        ]
        kickoffs = np.array([row["kickoff_utc"].value for row in rows], dtype=np.int64)
        days = defaultdict(list)
        for name, day in zip(names, (kickoffs // _DAY).tolist(), strict=True):
            if name is not None:
                days[name].append(day)
        self.men = people(days)
        self._worked = defaultdict(dict)
        for name, dates in days.items():
            self._worked[self.men[name]].update(dict.fromkeys(dates, name))
        cards, clocks = np.full(len(rows), np.nan), np.full(len(rows), _NEVER)
        for i, (row, ids) in enumerate(zip(rows, members, strict=True)):
            if (known := row.get("earned_technical_available_utc")) is None:
                continue
            if (count := yellow_cards(row, pitch.page(ids, self.cutoff))) is not None:
                cards[i], clocks[i] = count, known.value
        above = above_average(
            np.array([row["league"] for row in rows], dtype=object), kickoffs, cards, clocks
        )
        matches = defaultdict(list)
        for i, name in enumerate(names):
            if name is not None:
                matches[self.men[name]].append(i)
        self._records, self.training = {}, np.zeros(len(rows))
        self.measured = np.zeros(len(rows), dtype=bool)  # Health only. A known mean may be zero.
        for man, group in matches.items():
            group = np.array(group)
            credited = group[np.isfinite(above[group])]
            when = np.maximum(clocks[credited], history.clock(places[credited]))
            order = np.lexsort((numbers[credited], kickoffs[credited], when))
            self._records[man] = (
                when[order],
                np.concatenate(([0.0], np.cumsum(above[credited][order]))),
            )
            counted, self.training[group] = self._strictness(man, kickoffs[group])
            self.measured[group] = counted > 0
        self.named = np.array([name is not None for name in names], dtype=bool)

    def _strictness(self, man, moments):
        """Matches counted before each moment, and his extra cards, shrunk towards none."""
        when, totals = self._records[man]
        counted = np.searchsorted(when, moments, side="left")
        return counted, totals[counted] / (counted + PRIOR_MATCHES)

    def _man(self, name, day):
        """A target spelling must respect the same day conflicts as the training spellings."""
        if name in self.men:
            man = self.men[name]
            return man if self._worked[man].get(day, name) == name else None
        found = [
            man
            for man, busy in self._worked.items()
            if man[0] == name[0] and day not in busy and fits(man[1], name[1])
        ]
        return found[0] if len(found) == 1 else None

    def evidence(self, target):
        """Who a page captured before the forecast and the kickoff names, and his number."""
        later = target.get("later_referee") is True
        kickoff = utc(target["kickoff_utc"])
        limit = None if later else min(self.cutoff, kickoff)
        number = self.history.fixture(self._members(target, self.cutoff))
        places = self.history.seen(number, limit)
        result = dict(name=None, captured_utc=None, matches=0, strictness=0.0)
        if not len(places):
            return result
        spelling, captured = self.history.spelling(places[-1])
        result.update(name=spelling, captured_utc=pd.Timestamp(captured, tz="UTC").isoformat())
        name = self.history.name(places[-1], target["league"])
        if name is not None and (man := self._man(name, kickoff.value // _DAY)) is not None:
            at = min(self.cutoff, kickoff).value
            counted, strictness = self._strictness(man, at)
            result.update(matches=int(counted), strictness=float(strictness))
        return result

    def found_later(self, target):
        """Whether only a page captured after the forecast or the kickoff names him."""
        number = self.history.fixture(self._members(target, self.cutoff))
        limit = min(self.cutoff, utc(target["kickoff_utc"]))
        return not len(self.history.seen(number, limit)) and bool(len(self.history.seen(number)))
