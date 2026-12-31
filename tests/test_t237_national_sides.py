"""T237 补充七：国家队的少年队、女足，同一个接口编号在别的国家队赛事里自己认。"""

from datetime import timedelta

import pytest

from test_apif_ingest import WHEN, game, ingest
from test_apif_ingest import db as db
from test_t119_identity_guard import _pairs, _stock
from zucai.db import session_scope
from zucai.models import Match, Team
from zucai.sources.apif_reconcile import reconcile

YOUTH = "national/men/U23/asian_games"
WOMEN = "national/women/senior/standard"


def _approved(league, category, key="551", canonical="北港", name="Synthetic U23"):
    entry = dict(
        status="approved",
        canonical=canonical,
        name=name,
        binding_scope=dict(category=category, leagues=[league]),
        evidence=[dict(kind="owner_reviewed_fixture")],
        approved_by="qw5563680",
        approved_utc="2026-01-01T00:00:00Z",
        approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1",
    )
    return {league: {key: entry}}


def _home(session, match_id="apif:91001"):
    return session.get(Team, session.get(Match, match_id).home_team_id)


@pytest.mark.parametrize(
    "origin,category,target,known",
    [
        ("亚运男足", YOUTH, "亚洲杯23", True),
        ("亚运男足", YOUTH, "奥运男足", True),
        ("亚运男足", YOUTH, "国际友谊赛", True),
        ("亚运女足", WOMEN, "女亚洲杯", True),
        ("亚运女足", WOMEN, "亚洲杯23", False),
        ("亚运男足", YOUTH, "女亚洲杯", False),
        ("亚运男足", YOUTH, "日职", False),
        ("日职", "club/men/senior/first", "亚洲杯23", False),
        ("世界杯", "national/men/senior/standard", "亚洲杯", False),
        ("世界杯", "national/men/senior/standard", "亚洲杯23", False),
    ],
)
def test_one_number_is_one_side_between_national_competitions(db, origin, category, target, known):
    name = "Synthetic W" if "/women/" in category else "Synthetic"
    aliases = _approved(origin, category, name=name)
    with session_scope(db) as s:
        assert ingest(s, game(league=target), mapping=aliases)["inserted"] == 1
        side = _home(s)
        binding = f"apif:{target}:team:551"
        assert (side.name == "北港") is known
        assert (binding in side.aliases) is known
        assert (f"t209:{binding}" in side.aliases) is known
        assert target not in aliases


def test_clubs_and_senior_sides_never_pass_downwards():
    from zucai.identity_clubs import same_national_side

    assert not same_national_side("club/men/U21/reserve", "club/men/senior/first")
    assert not same_national_side("club/men/senior/first", "national/men/U23/standard")
    assert not same_national_side("national/women/senior/standard", "national/women/U20/standard")
    assert same_national_side("national/women/U20/standard", "national/women/senior/standard")


@pytest.mark.parametrize("hours,known", [(47, False), (48, True)])
def test_two_games_inside_48_hours_still_wait_for_the_owner(db, hours, known):
    aliases = _approved("亚运男足", YOUTH)
    one = game(league="亚洲杯23")
    other = game(
        league="亚洲杯23",
        provider_match_id=91002,
        away_provider_id=553,
        kickoff_utc=WHEN - timedelta(hours=hours),
    )
    with session_scope(db) as s:
        assert ingest(s, one, other, mapping=aliases)["inserted"] == 2
        assert (_home(s).name == "北港") is known


def test_another_number_with_the_same_name_is_not_taken(db):
    aliases = _approved("亚运男足", YOUTH, key="777")
    with session_scope(db) as s:
        assert ingest(s, game(league="亚洲杯23"), mapping=aliases)["inserted"] == 1
        assert _home(s).name == "apif:team:551"


def test_the_full_merge_moves_old_games_once(tmp_path, monkeypatch):
    db, _ = _stock(tmp_path, monkeypatch, "亚运男足", "亚洲杯23")
    assert reconcile(db, "first")["rekeyed_matches"] == 2
    assert _pairs(db)[0][1:] == ("合成甲", "合成乙")
    assert reconcile(db, "again")["rekeyed_matches"] == 0
