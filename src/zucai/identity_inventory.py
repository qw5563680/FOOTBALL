"""One read-only definition of split APIF identities, shared by all consumers."""

import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from zucai.sources.apif_aliases import validate_approvals
from zucai.sources.apif_command import ALIASES
from zucai.sources.apif_identity_guard import excluded_matches, load_exclusions
from zucai.sources.fd_ingest import _canonical, normalize_team

_TEMP = re.compile(r"apif:team:([1-9][0-9]*)")
_BINDING = re.compile(r"apif:(.+):team:([1-9][0-9]*)")


@dataclass
class Inventory:
    temporary: dict
    owners: dict
    split: dict
    excluded: dict
    matches: int
    approved_pending: set

    def counts(self):
        return dict(
            identities=len(self.split),
            matches=self.matches,
            approved_pending=len(self.approved_pending),
        )


def inventory(db, aliases=None):
    if aliases is None:
        aliases = json.loads(Path(ALIASES).read_bytes())
    validate_approvals(aliases, require_metadata=True)
    teams = {
        team: (name, json.loads(raw))
        for team, name, raw in db.execute("SELECT id,name,aliases FROM teams ORDER BY id")
    }
    temporary, owners, names = {}, defaultdict(dict), defaultdict(set)
    for team, (name, labels) in teams.items():
        if match := _TEMP.fullmatch(name):
            temporary[match[1]] = team
        elif not name.startswith(("apif:", "fdorg:", "fd:", "jc:")):
            for label in [name, *labels]:
                names[normalize_team(label).casefold()].add(team)
                if binding := _BINDING.fullmatch(label):
                    owners[binding[2]].setdefault(team, (name, labels, set()))[2].add(binding[1])

    # An active mapping supplies the ID. Resolve its canonical row just as _Teams.one
    # does, keeping *all* owners so disagreements fail closed during nomination.
    for league, entries in aliases.items():
        for key in entries.keys() & temporary.keys():
            canonical = _canonical(aliases, league, key)
            if canonical:
                for team in sorted(names[canonical.casefold()]):
                    owners[key].setdefault(team, (*teams[team], set()))

    exclusions = load_exclusions()
    excluded = {}
    if exclusions:
        games = db.execute(
            "SELECT match_id,league,home_team_id,away_team_id FROM matches WHERE source='apif'"
        )
        excluded = excluded_matches(teams, games, exclusions)
    candidates = {v: k for k, v in temporary.items()}
    split, pending, games = {}, set(), 0
    for mid, league, home, away in db.execute(
        "SELECT match_id,league,home_team_id,away_team_id FROM matches"
    ):
        counted = False
        for team in (home, away):
            key = candidates.get(team)
            if key is None:
                continue
            if key in owners:
                split[team] = key
                counted = True
            if mid not in excluded and _canonical(aliases, league, key):
                pending.add(key)
        games += counted
    return Inventory(temporary, owners, split, excluded, games, pending)


def split_counts(database, *, aliases_path=ALIASES):
    aliases = json.loads(Path(aliases_path).read_bytes())
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return inventory(db, aliases).counts()
