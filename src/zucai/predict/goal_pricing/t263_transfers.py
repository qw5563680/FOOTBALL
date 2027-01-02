"""T263-2. Who has left a team and who has joined it, read from the stored transfer list.

Nothing else under predict/ reads the people tables. A stored row says when it could be
known: the day after the transfer date, or later when the project saw it later.
"""

import sqlite3
from bisect import bisect_left
from collections import Counter, defaultdict
from contextlib import closing
from functools import cache
from itertools import groupby
from math import fsum
from operator import itemgetter
from pathlib import Path

import numpy as np
import pandas as pd

from zucai.predict.base import utc
from zucai.stats_people_rows import PEOPLE_MANIFEST as MANIFEST
from zucai.stats_people_rows import _read_rows, read_people_manifest

__all__ = ["MANIFEST", "VALUES", "TransferHistory", "TransfersMissing", "list_files", "stage"]

TABLE = "player_transfers"
FIELDS = (
    "player_id",
    "transfer_date",
    "from_provider_team_id",
    "to_provider_team_id",
    "available_utc",
    "suspicious_date",
)
VALUES = ("left_minutes", "joined_minutes", "nominal_joined_minutes")
USUAL_MATCHES = 3
RECENT_DAYS = 180
_DAY = 24 * 3600 * 10**9
_NEVER = np.iinfo(np.int64).max


class TransfersMissing(ValueError):
    """No usable transfer list beside this database. A version that reads it cannot run."""


def _shard(root):
    shard = (read_people_manifest(root) or {"shards": {}})["shards"].get(TABLE)
    if shard is None:
        raise TransfersMissing("人员技术归档清单里没有转会名单")
    return shard


def stage(root, *, release):
    """Put the verified transfer list beside the rebuilt database."""
    with _read_rows(_shard(root), Path(root) / "state", release, None) as rows:
        for _ in rows:
            pass


def list_files(root):
    """The two files a copy of this archive must carry. Older archives have neither."""
    if not (Path(root) / MANIFEST).exists():
        return ()
    return Path(root) / MANIFEST, Path(root) / "state" / f"{_shard(root)['sha256']}.jsonl.zst"


def _recent(games, at):
    """Who played more than half a year ago says little about who plays now."""
    return [game for game in games if at - game.kickoff.value <= RECENT_DAYS * _DAY]


def _shares(games):
    """The part of a full match each man played, averaged over these matches."""
    if len(games) < USUAL_MATCHES:
        return None
    total = Counter()
    for game in games:
        # A match without a player page still names its eleven.
        for player, minutes in (game.minutes or dict.fromkeys(game.starters, 90)).items():
            total[player] += min(minutes, 90)
    return {player: minutes / (90 * len(games)) for player, minutes in total.items()}


class TransferHistory:
    """The whole list of one archive. Every question names the moment it is asked."""

    def __init__(self, rows, numbers, receipt=None):
        day, stamp = cache(lambda text: pd.Timestamp(text).value // _DAY), cache(utc)
        # A doubtful date, or the same club twice, says nothing about where a man plays.
        moves = np.array(
            [
                (player, day(date), origin or 0, target or 0, stamp(known).value)
                for player, date, origin, target, known, doubtful in rows
                if not doubtful and origin != target
            ],
            dtype="i8",
        ).reshape(-1, 5)
        self._load(moves[np.lexsort(moves.T[::-1])], numbers, receipt)

    def _load(self, moves, numbers, receipt):
        # Our two rows of one provider club are one club to the transfer list.
        self.numbers, self.receipt, self._teams = dict(numbers), receipt, defaultdict(list)
        for team, number in sorted(self.numbers.items()):
            self._teams[number].append(team)
        self._moves = moves
        self._men = moves[:, 0].copy()
        # T304: each man's rows are read once, and an answer is kept for as long as it holds.
        self._rows, self._answers = {}, {}
        self._leavers, self._newcomers = (
            table[np.lexsort(table.T[::-1])].T.copy()
            for table in (moves[moves[:, column] > 0][:, [column, 1, 0]] for column in (2, 3))
        )
        clubs, places = np.unique(moves[:, 2:4], return_inverse=True)
        first = np.full(len(clubs), _NEVER)
        np.minimum.at(first, places.ravel(), np.repeat(moves[:, 4], 2))
        self._listed = dict(zip(clubs.tolist(), first.tolist(), strict=True))

    @classmethod
    def read(cls, database):
        """The list staged beside this database, and the provider number of each of our teams."""
        path = Path(database).resolve(strict=True)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            numbers = db.execute(
                "SELECT DISTINCT team_id, provider_team_id FROM match_lineups "
                "WHERE provider='apif' AND role='team' AND team_id IS NOT NULL "
                "AND provider_team_id IS NOT NULL ORDER BY team_id, provider_team_id"
            ).fetchall()
        try:
            shard = _shard(path.parent)
            places = [shard["columns"].index(name) for name in FIELDS]
            with _read_rows(shard, path.parent / "state", None, None) as rows:
                return cls(
                    ([row[place] for place in places] for row in rows),
                    numbers,
                    dict(sha256=shard["sha256"], rows=shard["rows"]),
                )
        except (OSError, ValueError) as exc:
            raise TransfersMissing(f"转会名单读不出来：{exc}") from exc

    def truncated(self, cutoff):
        """Independently remove what was not known yet, for replay cutoff audits."""
        copy = object.__new__(TransferHistory)
        moves = self._moves[self._moves[:, 4] < utc(cutoff).value]
        copy._load(moves, self.numbers, self.receipt)
        return copy

    def _last_move(self, player, club, at):
        """His latest move out of or into this club known before ``at``: day, came, origin.

        His rows of one day are one move. A club he both joins and leaves that day is a stop
        on the way. Two destinations say that he left, not where he plays.
        """
        if player not in self._rows:
            begin, end = np.searchsorted(self._men, (player, player + 1))
            rows = self._moves[begin:end].tolist()
            self._rows[player] = rows, sorted(row[4] for row in rows)
        rows, known = self._rows[player]
        # Between two moments at which a row of his became known, nothing he is asked changes.
        key = player, club, bisect_left(known, at)
        if key not in self._answers:
            self._answers[key] = self._scan(rows, club, at)
        return self._answers[key]

    @staticmethod
    def _scan(rows, club, at):
        last = None
        rows = (row for row in rows if row[4] < at)
        for day, group in groupby(rows, key=itemgetter(1)):
            origins, targets = map(set, zip(*(row[2:4] for row in group), strict=True))
            left, joined = origins - targets - {0}, targets - origins - {0}
            if club in left:
                last = day, False, None
            elif joined == {club}:
                last = day, True, min(left) if len(left) == 1 else None
        return last

    def _movers(self, table, club, since):
        clubs, days, players = table
        begin, end = np.searchsorted(clubs, (club, club + 1))
        begin += np.searchsorted(days[begin:end], since)
        return sorted(set(players[begin:end].tolist()))

    def gone(self, team, at, games):
        """Men of these matches who have left the club since they were last on its sheet."""
        club, at = self.numbers.get(team), utc(at).value
        if club is None or not games:
            return frozenset()
        seen = {}
        for game in games:  # Newest first, so the first match that names a man is his last.
            for player in (*game.starters, *game.bench, *game.minutes):
                seen.setdefault(player, game.kickoff.value // _DAY)
        return frozenset(
            player
            for player in self._movers(self._leavers, club, min(seen.values()))
            if player in seen
            and (last := self._last_move(player, club, at)) is not None
            and not last[1]
            and last[0] >= seen[player]
        )

    def _played_before(self, club, day, recent, memo):
        """What each man played in the club's last ten matches of the half year before that day."""
        if (club, day) not in memo:
            when = pd.Timestamp(day * _DAY, tz="UTC")
            games = [game for team in self._teams.get(club, ()) for game in recent(team, when)]
            games.sort(key=lambda game: game.kickoff, reverse=True)
            memo[club, day] = _shares(_recent(games[:10], when.value))
        return memo[club, day]

    def evidence(self, team, at, games, gone, missing, recent, memo):
        """Full matches a game that went with some men and came with others, and who they were.

        A newcomer counts with what he played at the club he came from, less what he already
        plays here. Without matches there he counts for nothing. None: the list lacks the club,
        or the team has too few matches in the last half year.
        """
        club, at = self.numbers.get(team), utc(at).value
        games = _recent(games, at)
        here = _shares(games)
        if here is None or self._listed.get(club, _NEVER) >= at:
            return dict.fromkeys(VALUES), None
        left = {player: here[player] for player in sorted(gone) if player in here}
        since = games[-1].kickoff.value // _DAY
        joined = {}
        for player in self._movers(self._newcomers, club, since):
            last = self._last_move(player, club, at)
            if last is None or not last[1] or last[0] < since:
                continue
            there = self._played_before(last[2], last[0], recent, memo) if last[2] else None
            joined[player] = (
                None if there is None else max(0.0, there.get(player, 0.0) - here.get(player, 0.0))
            )
        gained = {player: value for player, value in joined.items() if value}
        absent = set(missing or ())
        values = (
            fsum(left.values()),
            fsum(value for player, value in gained.items() if player not in absent),
            fsum(gained.values()),
        )
        return dict(zip(VALUES, values, strict=True)), {
            name: [dict(player_id=player, minutes=share) for player, share in men.items()]
            for name, men in (("left", left), ("joined", joined))
        }
