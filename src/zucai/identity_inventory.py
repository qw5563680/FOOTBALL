"""One read-only definition of split APIF identities, shared by all consumers."""

import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from zucai.identity_clubs import ClubIndex, _formal_teams, database_exclusions
from zucai.sources.apif_aliases import validate_approvals
from zucai.sources.apif_command import ALIASES
from zucai.sources.fd_ingest import _canonical


@dataclass
class Inventory:
    temporary: dict
    owners: dict
    split: dict
    excluded: dict
    matches: int
    approved_pending: set

    clubs: ClubIndex

    def counts(self):
        review = defaultdict(list)
        for row in self.clubs.review_rows():
            review[row["reason"]].append(row["provider_team_id"])
        return dict(
            identities=len(self.split),
            matches=self.matches,
            approved_pending=len(self.approved_pending),
            automatic_pending=sum(
                row["section"] == "automatic" for row in self.clubs.decisions.values()
            ),
            review={
                reason: dict(groups=len(ids), identities=len(set(ids)))
                for reason, ids in review.items()
            },
        )


def inventory(db, aliases=None, *, categories_path=None):
    if aliases is None:
        aliases = json.loads(Path(ALIASES).read_bytes())
    validate_approvals(aliases, require_metadata=True)
    teams = _formal_teams(db)
    excluded = database_exclusions(db, teams)
    clubs = ClubIndex(
        db, "apif", aliases, teams=teams, excluded=excluded, categories_path=categories_path
    )
    temporary, owners = clubs.temporary, clubs.owners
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
    return Inventory(temporary, owners, split, excluded, games, pending, clubs)


def split_counts(database, *, aliases_path=ALIASES):
    aliases = json.loads(Path(aliases_path).read_bytes())
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return inventory(db, aliases).counts()
