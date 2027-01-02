"""Read a lottery team nobody has recognised yet as the club a provider names in the same match.

Only ids decide: one kickoff, an opponent both sources already share, the same side, and a
single possible number. Names are never compared. Nothing is written to the database, so a
wrong answer lasts one run and leaving this module out undoes everything.
"""

import csv
import io
import logging
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from zucai.models import Match, Result, Team
from zucai.national_team_scope import jc_national_competitions
from zucai.predict.base import utc
from zucai.sources.apif_identity_guard import load_exclusions, matching_exclusions
from zucai.sources.base import _atomic_write

LOG = logging.getLogger(__name__)

FIELD = "new_team"
PROVIDERS = ("apif", "fdorg")
SCORES = "state/audit/{}_unattached_scores.csv"
LIST = "state/audit/jc_new_teams.csv"
LIST_FIELDS = (
    *("run_id", "team_id", "name", "league", "reason", "provider", "number", "borrowed_name"),
    *("kickoff_utc", "side", "rival", "score", "provider_score"),
)
CLASH = pd.Timedelta(hours=48)
_NUMBER = re.compile(r"(?:t209:)?(apif|fdorg):(?:[^:]+:)?team:([1-9][0-9]*)")
_SIDES = {"home": "away", "away": "home"}

NO_MATCH = "接口那边没有对得上的一场"
NO_OPPONENT = "对手也认不得"
VETOED = "登记过不是同一支"
SEVERAL = "几场比赛指向不同的编号"
SHARED = "这个编号挂着两支正式球队"
ITSELF = "认出来的是自己的对手"
CLASHED = "那支队前后两天还有别的比赛"
SCORE = "踢完比分对不上"
NATIONAL = "国家队赛事，照老规矩请批"


@dataclass(frozen=True)
class Witness:
    """One match both sources store. A score is None until its source has reported it."""

    match_id: str
    provider_match_id: str
    kickoff: pd.Timestamp
    side: str
    rival: str
    score: tuple | None
    provider_score: tuple | None

    @property
    def agrees(self):
        return (
            None if None in (self.score, self.provider_score) else self.score == self.provider_score
        )


@dataclass(frozen=True)
class NewTeam:
    """`reason` is None when the lottery team may be read as team `borrowed_id`."""

    team_id: int
    name: str
    league: str
    reason: str | None = None
    provider: str | None = None
    number: str | None = None
    borrowed_id: int | None = None
    witnesses: tuple[Witness, ...] = ()

    @property
    def confirmed(self):
        return self.reason is None and any(witness.agrees for witness in self.witnesses)

    @property
    def decisive_match(self):
        # Any mismatch vetoes the whole team. Otherwise prefer the first confirmed game.
        order = {False: 0, True: 1, None: 2}
        return min(self.witnesses, key=lambda w: (order[w.agrees], w.kickoff, w.provider_match_id))

    def evidence(self, side):
        witness = self.decisive_match
        return dict(
            side=side,
            provider=self.provider,
            number=self.number,
            team_id=self.team_id,
            borrowed_team_id=self.borrowed_id,
            witness=[witness.match_id, witness.provider_match_id],
            confirmed=self.confirmed,
        )


def valid_evidence(value, row):
    """Each entry must point at the id this row was forecast with."""
    fields = {"side", "provider", "number", "team_id", "borrowed_team_id", "witness", "confirmed"}
    if (
        not isinstance(value, list)
        or not 1 <= len(value) <= 2
        or not row["match_id"].startswith("jc:")
    ):
        return False
    seen = set()
    for entry in value:
        if not isinstance(entry, dict) or entry.keys() != fields:
            return False
        side, provider, witness = entry["side"], entry["provider"], entry["witness"]
        if (
            not isinstance(side, str)
            or side not in _SIDES
            or side in seen
            or provider not in PROVIDERS
            or not isinstance(entry["number"], str)
            or not re.fullmatch(r"[1-9][0-9]*", entry["number"])
            or type(entry["team_id"]) is not int
            or entry["team_id"] <= 0
            or type(entry["borrowed_team_id"]) is not int
            or entry["borrowed_team_id"] != row[f"{side}_id"]
            or entry["borrowed_team_id"] == entry["team_id"]
            or not isinstance(witness, list)
            or len(witness) != 2
            or not all(isinstance(key, str) for key in witness)
            or not re.fullmatch(r"jc:[^:\s]+", witness[0])
            or not re.fullmatch(rf"{provider}:[1-9][0-9]*", witness[1])
            or type(entry["confirmed"]) is not bool
        ):
            return False
        seen.add(side)
    return True


def borrow_histories(fixtures, found):
    """Point lottery matches at the recognised clubs. Return the evidence of each match."""
    used = {}
    for match_id, fixture in fixtures.items() if found else ():
        for side in _SIDES:
            team = found.get(fixture[f"{side}_id"])
            if team is not None and team.reason is None:
                fixture[f"{side}_id"] = team.borrowed_id
                used.setdefault(match_id, []).append(team.evidence(side))
    return used


def proven_pairs(found, fixtures, links):
    """Both stored rows of a finished witness are one match, so they must count once."""
    taken = {key for left, right, _ in links for key in (left, right)}
    pairs = []
    for team in found.values():
        for witness in team.witnesses if team.reason is None else ():
            pair = witness.match_id, witness.provider_match_id
            same = len({fixtures[key]["league"] for key in pair}) == 1
            if witness.agrees and same and taken.isdisjoint(pair):
                taken.update(pair)
                pairs.append((*pair, None))
    return pairs


def read_scores(root):
    """Final scores on provider pages that one unbound lottery team kept out of the database."""
    scores = {}
    for provider in PROVIDERS if root is not None else ():
        path = Path(root) / SCORES.format(provider)
        if path.exists():
            with path.open(encoding="utf-8", newline="") as stream:
                for row in csv.DictReader(stream, strict=True):
                    key = f"{provider}:{row['provider_match_id']}"
                    scores[key] = int(row["home_goals"]), int(row["away_goals"])
    return scores


def read_new_teams(session, root):
    """An extra for the daily forecast. A failure here must leave the forecast as it was."""
    try:
        return recognise(session, read_scores(root))
    except Exception as exc:
        LOG.warning("新队这一班没有认，预测照旧：%s", exc)
        return {}


def write_list(database, run_id):
    """Say in the digest whom the program recognised, by which match, and whom it took back."""
    engine = None
    try:
        database = Path(database).resolve()
        root, uri = database.parent, database.as_uri() + "?mode=ro"
        engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
        with Session(engine) as session:
            found = recognise(session, read_scores(root))
            names = dict(session.execute(select(Team.id, Team.name)).all())
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, LIST_FIELDS)
        writer.writeheader()
        for team in found.values():
            row = dict(
                run_id=run_id,
                team_id=team.team_id,
                name=team.name,
                league=team.league,
                reason=team.reason,
            )
            if team.witnesses:
                witness = team.decisive_match
                row.update(
                    provider=team.provider,
                    number=team.number,
                    borrowed_name=names[team.borrowed_id],
                    kickoff_utc=witness.kickoff.isoformat(),
                    side=witness.side,
                    rival=witness.rival,
                    score=_shown(witness.score),
                    provider_score=_shown(witness.provider_score),
                )
            writer.writerow(row)
        path = root / LIST
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(path, output.getvalue().encode("utf-8"))
    except Exception as exc:
        LOG.warning("新队清单这一班没写成，别的照旧：%s", exc)
    finally:
        if engine is not None:
            engine.dispose()


def _shown(score):
    return None if score is None else f"{score[0]}:{score[1]}"


def recognise(session, scores=None):
    """Judge every lottery team that has no provider number and only lottery matches."""
    names, numbers, owners = {}, {}, defaultdict(set)
    for team, name, labels in session.execute(select(Team.id, Team.name, Team.aliases)):
        names[team] = name
        found = (_NUMBER.fullmatch(label) for label in (name, *(labels or ())))
        numbers[team] = {match.groups() for match in found if match}
        for number in numbers[team]:
            owners[number].add(team)
    fields = "match_id source league home_team_id away_team_id kickoff_utc counterpart_id".split()
    query = select(
        *(getattr(Match, name) for name in fields),
        Match.status,
        Result.home_goals,
        Result.away_goals,
    ).outerjoin(Result, Result.match_id == Match.match_id)
    unknown = {
        side
        for sides in session.execute(
            select(Match.home_team_id, Match.away_team_id).where(Match.source == "jc")
        )
        for side in sides
        if not numbers[side]
    }
    if not unknown:
        return {}
    games = defaultdict(list)
    for row in session.execute(
        query.where(Match.home_team_id.in_(unknown) | Match.away_team_id.in_(unknown))
    ):
        for team in unknown.intersection((row.home_team_id, row.away_team_id)):
            games[team].append(row)
    # The schedule is indexed by (league, kickoff), but the lottery can call any cup 杯赛.
    # Read the relevant times together instead of scanning the whole table once per game.
    times = {row.kickoff_utc for rows in games.values() for row in rows if row.source == "jc"}
    by_kickoff = defaultdict(list)
    for other in session.execute(
        query.where(Match.source.in_(PROVIDERS), Match.kickoff_utc.in_(times))
    ):
        by_kickoff[other.kickoff_utc].append(other)

    result, national, vetoes = {}, jc_national_competitions(), load_exclusions()
    for team, rows in sorted(games.items()):
        if any(row.source != "jc" for row in rows):
            continue  # Known under its own name elsewhere. It has a history of its own.
        rows.sort(key=lambda row: (row.kickoff_utc, row.match_id))
        if any(row.league in national for row in rows):
            result[team] = NewTeam(team, names[team], rows[-1].league, NATIONAL)
        else:
            result[team] = _judge(
                by_kickoff, team, rows, names, numbers, owners, scores or {}, vetoes
            )
    targets = {item.borrowed_id for item in result.values() if item.reason is None}
    if targets:
        around = defaultdict(list)
        for row in session.execute(
            select(
                Match.home_team_id,
                Match.away_team_id,
                Match.match_id,
                Match.counterpart_id,
                Match.kickoff_utc,
            ).where(
                Match.status != "cancelled",
                Match.home_team_id.in_(targets) | Match.away_team_id.in_(targets),
            )
        ):
            for target in targets.intersection((row.home_team_id, row.away_team_id)):
                around[target].append((utc(row.kickoff_utc), row))
        for team, item in result.items():
            if item.reason is None and _clash(around[item.borrowed_id], item.witnesses):
                result[team] = replace(item, reason=CLASHED)
    return result


def _judge(by_kickoff, team, rows, names, numbers, owners, scores, vetoes):
    base = dict(team_id=team, name=names[team], league=rows[-1].league)
    found, opponents, vetoed, seen = defaultdict(list), False, False, set()
    for row in rows:
        side = "home" if row.home_team_id == team else "away"
        rival = getattr(row, f"{_SIDES[side]}_team_id")
        seen.add(rival)
        if not numbers[rival]:
            continue
        opponents = True
        for other in by_kickoff[row.kickoff_utc]:
            known = {n for n in numbers[rival] if n[0] == other.source}
            if known & numbers[getattr(other, f"{_SIDES[side]}_team_id")]:
                for provider, number in numbers[getattr(other, f"{side}_team_id")]:
                    if provider != other.source:
                        continue
                    # The owner's list names provider matches booked on a wrong number.
                    if provider == "apif" and any(
                        matching_exclusions(vetoes, other.league, [number], other.match_id)
                    ):
                        vetoed = True
                    else:
                        found[provider, number].append((side, row, other))
    if not found:
        reason = VETOED if vetoed else NO_MATCH if opponents else NO_OPPONENT
        return NewTeam(**base, reason=reason)
    for provider in PROVIDERS:
        candidates = [number for number in found if number[0] == provider]
        if len(candidates) > 1:
            return NewTeam(**base, reason=SEVERAL)
        if not candidates:
            continue
        number = candidates[0]
        formal = [t for t in owners[number] if not names[t].startswith(f"{provider}:")]
        if len(formal) > 1:
            return NewTeam(**base, reason=SHARED)
        target = formal[0] if formal else min(owners[number])
        witnesses = [
            Witness(
                row.match_id,
                other.match_id,
                utc(row.kickoff_utc),
                side,
                names[getattr(row, f"{_SIDES[side]}_team_id")],
                _score(row),
                _score(other) or scores.get(other.match_id),
            )
            for side, row, other in found[number]
        ]
        base.update(
            provider=provider, number=number[1], borrowed_id=target, witnesses=tuple(witnesses)
        )
        if target in seen:
            return NewTeam(**base, reason=ITSELF)
        if any(witness.agrees is False for witness in witnesses):
            return NewTeam(**base, reason=SCORE)
        return NewTeam(**base)
    raise AssertionError("unreachable")


def _score(row):
    return None if row.home_goals is None else (row.home_goals, row.away_goals)


def _clash(around, witnesses):
    """A wrong number on the provider's page usually shows as two matches in two days."""
    same = {key for w in witnesses for key in (w.match_id, w.provider_match_id)}

    def pairing(at, row):
        return at, row.home_team_id, row.away_team_id

    # The 14-match pool keeps a row of its own for a match the provider also lists.
    witnessed = {
        pairing(at, row) for at, row in around if {row.match_id, row.counterpart_id} & same
    }
    return any(
        abs(at - witness.kickoff) < CLASH and pairing(at, row) not in witnessed
        for witness in witnesses
        for at, row in around
    )
