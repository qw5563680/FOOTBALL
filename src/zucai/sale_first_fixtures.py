"""Give unambiguous sale-first matches an API-Football row for technical collection."""

import logging
import re

from sqlalchemy import func, select

from zucai.models import ApifFixtureIndex, Match
from zucai.stats_match_identity import has_bound_team

LOG = logging.getLogger(__name__)


def add_sale_first_fixtures(session):
    """Add missing APIF schedules only. The score stays with the sale row."""
    # Count all owners before filtering out cancelled sales.
    unique_claims = (
        select(Match.counterpart_id)
        .where(Match.counterpart_id.startswith("apif:"))
        .group_by(Match.counterpart_id)
        .having(func.count() == 1)
    )
    candidates = select(Match).where(
        Match.source == "jc",
        Match.status != "cancelled",
        Match.counterpart_id.in_(unique_claims),
        Match.counterpart_id.not_in(select(Match.match_id)),
        func.substr(Match.counterpart_id, 6).not_in(select(ApifFixtureIndex.provider_fixture_id)),
    )
    additions = []
    for sale in session.scalars(candidates):
        if not re.fullmatch(r"apif:[1-9][0-9]*", sale.counterpart_id):
            continue
        fixture = Match(
            match_id=sale.counterpart_id,
            source="apif",
            status="scheduled",
            league=sale.league,
            home_team_id=sale.home_team_id,
            away_team_id=sale.away_team_id,
            kickoff_utc=sale.kickoff_utc,
        )
        if has_bound_team(session, fixture, fixture.home_team_id) and has_bound_team(
            session, fixture, fixture.away_team_id
        ):
            additions.append(fixture)
    session.add_all(additions)
    session.flush()
    LOG.info("竞彩先到的比赛补接口行 %d 场", len(additions))
    return len(additions)
