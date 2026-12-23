"""Point-in-time eligibility for the senior men's national-team training corpus."""

import logging
import re

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import aliased

from zucai.injuries_identity import KICKOFF_TOLERANCE
from zucai.models import ApifFixtureIndex, Match, Result, Team
from zucai.national_team_scope import (
    NATIONS,
    SCOPE_VERSION,
    classified_senior_leagues,
    national_scope_sha256,
    official_competitions,
    senior_competitions,
)
from zucai.predict.base import normalize_sources
from zucai.sources.apif_stats import instant

LOG = logging.getLogger(__name__)
NATIONAL_TRAINING = "national_team_training"
NATIONAL_SELECTION = "national_training_selection"
SOURCES = ["apif", "jc"]
_PROVISIONAL = re.compile(r"apif:team:([1-9][0-9]*)\Z")


def _provider_number(league, name, aliases, indexed):
    prefix = f"apif:{league}:team:"
    numbers = {
        int(alias[len(prefix) :])
        for alias in aliases or ()
        if alias.startswith(prefix) and re.fullmatch(r"[1-9][0-9]*", alias[len(prefix) :])
    }
    if placeholder := _PROVISIONAL.fullmatch(name):
        numbers.add(int(placeholder[1]))
    if indexed is not None:
        numbers.add(indexed)
    return next(iter(numbers)) if len(numbers) == 1 else None


def _match_identities(session, leagues):
    """Use the exact scoped binding or the corresponding fixture's provider IDs."""
    home, away = aliased(Team), aliased(Team)
    index = ApifFixtureIndex
    query = (
        select(
            Match.match_id,
            Match.league,
            Match.kickoff_utc,
            Result.available_utc,
            home.name.label("home"),
            away.name.label("away"),
            home.aliases.label("home_aliases"),
            away.aliases.label("away_aliases"),
            index.provider_fixture_id,
            index.kickoff_utc.label("index_kickoff"),
            index.provider_league_id,
            index.home_provider_id,
            index.away_provider_id,
        )
        .select_from(Match)
        .join(Result, Result.match_id == Match.match_id)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .outerjoin(
            index,
            (index.match_id == Match.match_id)
            & (index.league == Match.league)
            & (index.home_team_id == Match.home_team_id)
            & (index.away_team_id == Match.away_team_id),
        )
        .where(Match.status == "finished", Match.source == "apif")
    )
    ids, official, conflicting = {}, {}, {}
    senior = classified_senior_leagues()
    official_leagues = set(official_competitions().values())
    for row in session.execute(query):
        direct_index = (
            row.match_id == f"apif:{row.provider_fixture_id}"
            and (row.league not in leagues or row.provider_league_id == leagues[row.league])
            and abs(instant(row.index_kickoff) - instant(row.kickoff_utc)) <= KICKOFF_TOLERANCE
        )
        numbers = (
            _provider_number(
                row.league,
                row.home,
                row.home_aliases,
                row.home_provider_id if direct_index else None,
            ),
            _provider_number(
                row.league,
                row.away,
                row.away_aliases,
                row.away_provider_id if direct_index else None,
            ),
        )
        if numbers[0] is not None and numbers[0] == numbers[1]:
            numbers = (None, None)
        if row.league in leagues:
            ids[row.match_id] = numbers
        if not row.available_utc or row.available_utc <= row.kickoff_utc:
            continue
        if row.league in official_leagues:
            evidence = official
        elif row.league not in senior:
            evidence = conflicting
        else:
            continue
        for team in numbers:
            if team is not None:
                evidence[team] = min(evidence.get(team, row.available_utc), row.available_utc)
    return ids, official, conflicting


def read_national_history(session, source=None):
    """Load the original teams and scoped APIF evidence for each later cutoff."""
    from zucai.predict.backtest import read_history

    selected = normalize_sources(source) or SOURCES
    if "apif" not in selected or not set(selected) <= set(SOURCES):
        raise ValueError("国家队训练来源须包含 apif，并且仅限 apif / jc")
    leagues = {league: code for code, league in senior_competitions().items()}
    history = read_history(
        session,
        NATIONS,
        "apif",
        training_leagues=sorted(leagues),
        source_selection="cutoff",
    )
    ids, official, conflicting = _match_identities(session, leagues)
    pairs = [ids.get(match_id, (None, None)) for match_id in history.match_id]
    home, away = zip(*pairs, strict=True)
    history["national_home_id"] = pd.array(home, dtype="Int64")
    history["national_away_id"] = pd.array(away, dtype="Int64")
    history.attrs.update(
        {
            NATIONAL_TRAINING: SCOPE_VERSION,
            "national_official_appearances": {
                number: pd.Timestamp(known) for number, known in official.items()
            },
            "national_conflicting_appearances": {
                number: pd.Timestamp(known) for number, known in conflicting.items()
            },
            "prediction_leagues": [NATIONS],
            "pool_name": NATIONS,
            "sources": selected,
            "national_training_scope_sha256": national_scope_sha256(),
        }
    )
    return history


def select_senior_matches(eligible, cutoff):
    """Filter training candidates already known strictly before the fitting time."""
    home, away = eligible.national_home_id, eligible.national_away_id
    official = {
        number
        for number, known in eligible.attrs["national_official_appearances"].items()
        if known < cutoff
    }
    conflicting = {
        number
        for number, known in eligible.attrs["national_conflicting_appearances"].items()
        if known < cutoff
    }
    missing_id = home.isna() | away.isna()
    wrong_category = ~missing_id & (home.isin(conflicting) | away.isin(conflicting))
    unverified = ~(missing_id | wrong_category) & (~home.isin(official) | ~away.isin(official))
    selected = eligible.loc[~(missing_id | wrong_category | unverified)].copy()
    rejected = {
        "missing_provider_identity": int(missing_id.sum()),
        "conflicting_team_category": int(wrong_category.sum()),
        "no_official_senior_appearance": int(unverified.sum()),
    }
    selected.attrs[NATIONAL_SELECTION] = {
        "candidate_match_rows": len(eligible),
        "excluded_match_rows": sum(rejected.values()),
        "excluded_reasons": rejected,
    }
    LOG.info(
        "国家队训练候选 %s 场，剔除 %s 场：%s", len(eligible), sum(rejected.values()), rejected
    )
    return selected
