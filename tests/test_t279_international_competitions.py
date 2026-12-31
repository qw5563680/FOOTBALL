"""T279 step one: 42 competitions between countries; the full version alone learns. Offline."""

import hashlib
import json
from collections import Counter

import pandas as pd
import pytest

from test_t142_history import KICKOFF, _fixture
from test_t142_history import db_session as db_session
from test_t156_national_identity import approvals as approvals
from test_t226_awarded_results import entry as ruling
from test_t226_awarded_results import listed as listed
from zucai import nations
from zucai.identity_categories import load_categories
from zucai.league_registry import load_registry
from zucai.national_team_scope import classified_senior_competitions, senior_competitions
from zucai.predict.goal_pricing import history, known_schedule, same_level_form
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.learned_competitions import learn_only
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LEGACY_METRIC_PROFILE
from zucai.predict.seasons import season_bounds, season_for
from zucai.result_source_links import record_result_link
from zucai.sources import apif_scoped_reconcile as scoped
from zucai.sources.apif_national_identity import scoped_national_aliases
from zucai.stats_scope import CATALOGUE_PATH, TECHNICAL_LEAGUES

DAY = pd.Timedelta(days=1)
LATER = KICKOFF + 60 * DAY
FULL = dict(extended_technical=True, metric_profile=FULL_METRIC_PROFILE)


@pytest.fixture(scope="module")
def registered():
    return {
        code: entry
        for code, entry in load_registry()["providers"]["apif"].items()
        if entry.get("history_only") and entry["config"]["api_country"] == "World"
    }


def test_42_competitions_between_countries_wait_for_their_category(registered):
    categories, senior = load_categories(load_registry()), classified_senior_competitions()
    nations_only = {code for code, entry in registered.items() if entry.get("identity_national")}
    assert (len(registered), len(nations_only)) == (42, 20)
    ids = ",".join(sorted(registered, key=int))
    assert (
        hashlib.sha256(ids.encode()).hexdigest()
        == "3bf066b30e0658ae6b4b822e8847f20ab0f3097850cca4949110059ce9402acd"
    )
    assert (
        sum(y >= 2023 for e in registered.values() for y in e["config"]["catalogue_seasons"]) == 108
    )
    for code, entry in registered.items():
        config, national = entry["config"], code in nations_only
        assert (entry["status"], entry["mode"], entry["groups"]) == ("verified", "import", ["B"])
        assert entry["backfill"] and not entry["daily"]
        assert entry["technical"] is False and int(code) not in TECHNICAL_LEAGUES
        assert config["api_type"] == "Cup"
        assert categories[code]["status"] == "proposed"
        assert categories[code]["category"] == (
            "national/men/senior/standard" if national else "club/men/senior/first"
        )
        assert (senior.get(int(code)) == config["league"]) is national
        assert int(code) not in senior_competitions()
    federations = Counter(
        entry.get("identity_confederation")
        for code, entry in registered.items()
        if code not in nations_only
    )
    assert federations == {"AFC": 5, "CAF": 5, "CONCACAF": 5, "CONMEBOL": 2, "OFC": 2, None: 3}


def test_their_names_are_not_used_by_anything_else(registered):
    registry = load_registry()
    names = Counter(
        entry["config"]["league"]
        for routes in registry["providers"].values()
        for entry in routes.values()
    )
    names.update({row["project_name"] for row in registry["competitions"]})
    assert all(names[entry["config"]["league"]] == 1 for entry in registered.values())


def test_they_are_filed_like_the_old_competitions_of_the_same_sort(registered):
    schedule_kinds = known_schedule._verified_competitions()[0]
    for entry in registered.values():
        old = "世预赛亚洲区" if entry.get("identity_national") else "解放者杯"
        league = entry["config"]["league"]
        assert schedule_kinds[league] == schedule_kinds[old]
        assert same_level_form.competition_kind(league) == same_level_form.competition_kind(old)
    # Cups inside one country keep their own kind.
    assert schedule_kinds["比利时杯"] == same_level_form.competition_kind("比利时杯") == "cup"


def test_every_season_of_theirs_can_be_told_apart(registered):
    windows = json.loads(CATALOGUE_PATH.read_bytes())["season_windows"]
    for code, entry in registered.items():
        league = entry["config"]["league"]
        for year in map(str, entry["config"]["catalogue_seasons"]):
            low, high = season_bounds(year, league)
            last = high - pd.Timedelta(nanoseconds=1)
            assert season_for(low, league) == season_for(last, league) == year
            if year in windows[code]:
                assert low == pd.Timestamp(windows[code][year][0], tz="UTC")


def _ids(rows):
    return [row["match_id"] for row in rows]


# 英乙 and 比利时杯 are two of the 241 domestic competitions of T197-2: the same rule.
LEARNED = ["南美杯", "泰王杯", "英乙", "比利时杯"]


def test_all_283_follow_one_rule(registered):
    assert len(learn_only()) == 241 + 42
    international = {entry["config"]["league"] for entry in registered.values()}
    assert international | set(LEARNED) <= learn_only()
    assert learn_only().isdisjoint({"英冠", "解放者杯", "欧国联", "友谊赛"})


@pytest.mark.parametrize("league", LEARNED)
def test_only_the_full_version_learns_from_them(db_session, league):
    _fixture(db_session, "apif:1", league="解放者杯")
    _fixture(db_session, "apif:2", KICKOFF + 7 * DAY, league=league)
    # A match on sale is a forecast somebody gets, so every version keeps learning from it.
    _fixture(db_session, "jc:3", KICKOFF + 14 * DAY, league=league)
    corpus = history.HistoryCorpus(db_session)
    for source in (corpus, corpus.truncated(LATER)):
        assert _ids(source.view(LATER)) == ["apif:1", "jc:3"]
        assert _ids(source.view(LATER, **FULL)) == ["apif:1", "apif:2", "jc:3"]


def test_no_replay_asks_about_competitions_nobody_gets_a_forecast_for(db_session):
    _fixture(db_session, "apif:1", league="解放者杯")
    _fixture(db_session, "apif:2", KICKOFF + 7 * DAY, league="英乙")
    _fixture(db_session, "apif:3", KICKOFF + 14 * DAY, league="南美杯")
    _fixture(db_session, "jc:4", KICKOFF + 21 * DAY, league="南美杯")
    corpus = history.HistoryCorpus(db_session)
    assert _ids(corpus.matches(KICKOFF, LATER)) == ["apif:1", "jc:4"]


def test_match_on_sale_keeps_the_result_its_provider_copy_brings(db_session):
    provider = _fixture(db_session, "apif:1", league="南美杯")
    sold = _fixture(db_session, "jc:2", league="南美杯")
    record_result_link(db_session, provider, sold, KICKOFF + pd.Timedelta(hours=4))
    corpus = history.HistoryCorpus(db_session)
    for rows in (corpus.view(LATER), corpus.matches(KICKOFF, LATER)):
        [row] = rows
        assert set(row["member_ids"]) == {"apif:1", "jc:2"}


@pytest.mark.parametrize("league", LEARNED)
def test_importing_them_moves_nothing_the_older_versions_read(db_session, league):
    _fixture(db_session, "apif:1", league="解放者杯")
    target = dict(match_id="jc:9", league="解放者杯", kickoff_utc=LATER, home_id=11, away_id=12)

    def read(profile):
        corpus = history.HistoryCorpus(db_session)
        full = profile == FULL_METRIC_PROFILE
        rows = corpus.view(LATER, metric_profile=profile, extended_technical=full)
        [asked] = corpus.targets(LATER, [target], metric_profile=profile)
        return repr(rows), asked["home_context"]

    legacy, full = read(LEGACY_METRIC_PROFILE), read(FULL_METRIC_PROFILE)
    _fixture(db_session, "apif:2", LATER - 3 * DAY, league=league)
    assert read(LEGACY_METRIC_PROFILE) == legacy
    rows, context = read(FULL_METRIC_PROFILE)
    assert "apif:2" in rows and "apif:2" not in full[0]
    assert (context["rest_days"], context["recent14"]) == (3, 1)
    assert (full[1]["rest_days"], full[1]["recent14"]) == (60, 0)


@pytest.mark.parametrize("kind", ["abandoned", "unknown_90"])
def test_a_match_there_without_a_usable_score_is_no_day_played_for_the_older_versions(
    db_session, listed, kind
):
    """The hand-kept list puts such a match back on the calendar, and only there."""
    _fixture(db_session, "apif:1", league="解放者杯")
    target = dict(match_id="jc:9", league="解放者杯", kickoff_utc=LATER, home_id=11, away_id=12)

    def rest(profile):
        corpus = history.HistoryCorpus(db_session)
        [asked] = corpus.targets(LATER, [target], metric_profile=profile)
        return corpus, asked["home_context"]["rest_days"]

    _fixture(db_session, "apif:2", LATER - 3 * DAY, league="比利时杯")
    corpus, days = rest(FULL_METRIC_PROFILE)
    game = corpus.fixture("apif:2")
    [row] = [r for r in corpus.view(LATER, **FULL) if r["match_id"] == "apif:2"]
    page = dict(path="state/catalogue/1-1/backfill/147-2024.json", sha256="a" * 64)
    listed(
        ruling(
            "apif:2",
            kind,
            (row["home_goals"], row["away_goals"]),
            league="比利时杯",
            kickoff_utc=game["kickoff_utc"].isoformat(),
            home=game["home"],
            away=game["away"],
            approved_utc=(LATER - 2 * DAY).isoformat(),
            **({"evidence": [page]} if kind == "unknown_90" else {}),
        )
    )
    corpus, after = rest(FULL_METRIC_PROFILE)
    assert [each.reason for each in corpus.awarded] == [None]
    assert days == after == 3
    assert rest(LEGACY_METRIC_PROFILE)[1] == 60


@pytest.mark.parametrize(
    ("league", "label", "kind"),
    [("南美杯", "Group Stage - 1", "other"), ("比利时杯", "Quarter-finals", "cup")],
)
def test_next_match_there_is_known_to_the_full_version_alone(league, label, kind):
    def game(key, day, home, away, league, label):
        return dict(
            match_id=key,
            kickoff_utc=KICKOFF + day * DAY,
            league=league,
            home_id=home,
            away_id=away,
            round_name=label,
        )

    now = game("jc:1", 0, 11, 12, "巴甲", "Regular Season - 20")
    following = game("apif:2", 3, 11, 13, league, label)

    def known(row, *, full):
        schedule = MotivationSchedule((now, row), {}, full_profile=full)
        return schedule.next_match(now, "home", KICKOFF - DAY)

    seen = known(following, full=True)
    assert (seen["match_id"], seen["kind"], seen["days"]) == ("apif:2", kind, 3)
    assert known(following, full=False) is None
    # Once it is on sale the older versions see it as well.
    assert known(dict(following, match_id="jc:2"), full=False)["match_id"] == "jc:2"


@pytest.mark.committed_team_aliases
def test_approval_may_name_them_so_the_nation_is_not_stored_twice(approvals):
    """Without it a nation gets a provisional second team in each of the 20."""
    approvals[0]["binding_scope"]["leagues"].append("泰王杯")
    approvals[1]["binding_scope"]["leagues"].append("南美杯")
    accepted, held = nations.senior_approval_records()
    assert set(accepted) == {approvals[0]["provider_team_id"]}
    assert set(held) == {approvals[1]["provider_team_id"]}
    aliases = json.loads(scoped.ALIASES.read_bytes())
    _, bindings = scoped_national_aliases(aliases, "0" * 64)
    assert ("泰王杯", approvals[0]["provider_team_id"]) in bindings
    assert not {league for league, _ in bindings} & {"波罗的海杯", "欧美杯"}
    # The table of European teams may name the two that Europeans play in.
    key, entry = next(iter(aliases["欧国联"].items()))
    entry["binding_scope"]["leagues"] += ["波罗的海杯", "欧美杯"]
    _, wider = scoped_national_aliases(aliases, "0" * 64)
    assert wider - bindings == {("波罗的海杯", key), ("欧美杯", key)}
