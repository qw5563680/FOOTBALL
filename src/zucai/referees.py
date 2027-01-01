"""Who referees a match, as each schedule page spelt it. Nothing here asks the API.

The files lie among the audits, so an older program carries them along untouched and this
part can be taken out again. One file per calendar month of the kickoff: a daily run then
rewrites one or two small files, not the names of six years.
"""

import json
import logging
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from zucai.league_registry import provider_config
from zucai.sources.apif_audit import _read, _write

FIELDS = ("provider_match_id", "captured_utc", "referee")
FILES = tuple(
    f"apif_referees_{month}.csv"
    for month in "jan feb mar apr may jun jul aug sep oct nov dec".split()
)


def _load(path):
    return {
        (int(row["provider_match_id"]), row["captured_utc"], row["referee"])
        for row in _read(path, FIELDS)
    }


def _changes(rows):
    """Keep the first sighting of each change, including a return to an earlier spelling."""
    last = None
    for number, at, name in sorted(rows):
        if last != (number, name):
            yield number, at, name
            last = number, name


def read_referees(folder):
    """{fixture number: ((capture time, name), ...)}, oldest first."""
    rows, names = set(), defaultdict(list)
    for file in FILES:  # A match put off to another month has rows in both.
        rows |= _load(Path(folder) / file)
    for number, at, name in _changes(rows):
        names[number].append((at, name))
    return {number: tuple(seen) for number, seen in names.items()}


def store_referees(folder, sightings):
    """Merge (kickoff, fixture number, name, capture time) rows and count the new ones."""
    months, added = defaultdict(set), 0
    for kickoff, number, name, at in sightings:
        stamp = at.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
        months[FILES[kickoff.astimezone(UTC).month - 1]].add((int(number), stamp, name))
    for file, fresh in months.items():
        path = Path(folder) / file
        stored = _load(path)
        rows = list(_changes(stored | fresh))
        new = set(rows) - stored
        if new:
            _write(path, FIELDS, (dict(zip(FIELDS, row, strict=True)) for row in rows))
        added += len(new)
    return added


def page_referees(raw, seen, leagues):
    """How many matches of these competitions are on the page, and what it says of them."""
    count, named = 0, []
    games = json.loads(raw)["response"]
    if not isinstance(games, list):
        raise ValueError("赛程页没有比赛列表")
    for row in games:
        if str(row["league"]["id"]) not in leagues:
            continue
        count, fixture = count + 1, row["fixture"]
        name = fixture.get("referee")
        if isinstance(name, str) and (name := " ".join(name.split())):
            kickoff = datetime.fromtimestamp(fixture["timestamp"], UTC)
            named.append((kickoff, int(fixture["id"]), name, seen))
    return count, named


def record_referees(folder, raw, seen):
    """What one asked page says. Losing it must never stop the day's import.

    A day's page holds every competition: the big leagues and the Champions League are
    imported from elsewhere, but this is where their referees are written."""
    try:
        store_referees(folder, page_referees(raw, seen, provider_config("apif"))[1])
    except Exception as exc:
        logging.getLogger(__name__).warning("裁判名字这一页没记下：%s", exc)
