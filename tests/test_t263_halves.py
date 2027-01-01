"""T263-4: chances before the break and after it. Made-up numbers only."""

import json
from datetime import timedelta
from hashlib import sha256
from types import SimpleNamespace

import numpy as np
import pytest

from test_injuries_storage import injury_database as injury_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_t263_on_pitch import _small_fold, _trial, _write
from test_t263_strictness import write_referees
from test_train_output_t16 import training_db as training_db
from zucai import cloud_predict
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_report, t263_halves, technical
from zucai.predict.goal_pricing import t164_model as model
from zucai.predict.goal_pricing import t182_selection_audit as audit
from zucai.predict.goal_pricing.same_level_form import FormHistory
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.t164_replay import _actual_roster_future_use
from zucai.predict.goal_pricing.t263_halves import (
    FOLDER,
    HalfHistory,
    Halves,
    _as_matches,
    list_files,
)
from zucai.predict.goal_pricing.version_parameters import EXTRAS
from zucai.sources.apif_stats import STAT_TYPES
from zucai.stats_halves import HalfRow

NOW = utc("2024-12-02T00:00:00Z")  # A Monday.
DAY, HOUR = timedelta(days=1), timedelta(hours=1)
BEFORE = EXTRAS[:-1]
KEYS = [key for key, _ in STAT_TYPES.values()]
NOTHING = {
    side: dict(matches=0, attack=0.0, defense=0.0, latest_utc=None) for side in ("home", "away")
}


def _page(number, kickoff, home, away, *, captured=None, outcome="ok"):
    """One stored line. home, away: what each side did before the break and after it."""
    vectors = [[half.get(key) for key in KEYS] for side in (home, away) for half in side]
    return HalfRow(
        *(number, 39, 2024, 1, 2, kickoff.isoformat(), outcome, 1),
        (captured or kickoff + 3 * HOUR).isoformat(),
        *("a" * 64, "release/page.json"),
        *(vectors if outcome == "ok" else [[]] * 4),
        "",
    )


def _seen(matches, attack, defense, days):
    """What one side reads when its newest counted match was so many days before NOW."""
    newest = (NOW - days * DAY + 3 * HOUR).isoformat()
    attack, defense = pytest.approx(attack), pytest.approx(defense)
    return dict(matches=matches, attack=attack, defense=defense, latest_utc=newest)


def _shots(first, second):
    return dict(shots=first), dict(shots=second)


def write_halves(root, *pages):
    """Put monthly files beside a database."""
    (root / FOLDER).mkdir(parents=True, exist_ok=True)
    pages = pages or [_page(999, utc("2024-08-20T12:00Z"), _shots(5, 4), _shots(3, 6))]
    for month in {page.month for page in pages}:
        lines = [json.dumps(list(page)) for page in sorted(pages) if page.month == month]
        (root / FOLDER / f"{month}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return list_files(root)


def _match(number, days, home=1, away=2, *, league="英超", red=0.0):
    kickoff = NOW - days * DAY
    return dict(
        match_id=f"apif:{number}",
        league=league,
        kickoff_utc=kickoff,
        available_utc=kickoff + 2 * HOUR,
        home_id=home,
        away_id=away,
        home_goals=1,
        away_goals=0,
        home_events=dict(red_fraction=red),
    )


def _halves(rows, leans, *, cutoff=NOW, late=(), usual=False):
    """Price ten doubled shots as one log goal. leans: {number: (home, away)} in shots.

    usual: take the competition's mean off as in a forecast. Otherwise leave every lean alone.
    """
    kickoffs = {row["match_id"]: row["kickoff_utc"] for row in rows}
    pages = {}
    for number, sides in leans.items():
        kickoff = kickoffs[f"apif:{number}"]
        first, second = _as_matches(_page(number, kickoff, *(_shots(9 + x, 9) for x in sides)))
        clock = kickoff + (9 * DAY if number in late else 3 * HOUR)
        pages[number] = (clock.value, first, second)

    def targets(rows, *, require_technical):
        assert require_technical
        return np.exp(
            [[row[f"{side}_stats"]["shots"] / 10 for side in ("home", "away")] for row in rows]
        )

    form = FormHistory(rows)
    form.earned_at = lambda at: SimpleNamespace(targets=targets)
    history = HalfHistory(pages, {match: int(match[5:]) for match in kickoffs})
    with pytest.MonkeyPatch.context() as patch:
        if not usual:
            patch.setattr(t263_halves, "above_average", lambda leagues, at, leans, known: leans)
        return Halves(history, rows, cutoff, form, lambda row, at: (row["match_id"],))


def _season(team=1, n=25, *, first=1, league="英超"):
    """One match a week, always at home and each time against somebody else."""
    return [
        _match(first + i, 7 * (n - i), home=team, away=100 + first + i, league=league)
        for i in range(n)
    ]


def test_each_half_is_priced_as_a_whole_match():
    home = (
        dict(shots=6, possession=60, expected_goals=0.4, corners=3, yellow_cards=1, saves=2),
        dict(shots=5, possession=40, expected_goals=0.9, corners=None, yellow_cards=2, saves=0),
    )
    away = dict(shots=1, expected_goals=0.1), dict(shots=2)
    first, second = _as_matches(_page(1, NOW, home, away))
    # Counts double, percentages do not. What one half lacks cannot tell the halves apart,
    # and a blank card may be none or may be missing.
    assert first["home_stats"] == dict(shots=12, possession=60, expected_goals=0.8, saves=4)
    assert second["home_stats"] == dict(shots=10, possession=40, expected_goals=1.8, saves=0)
    assert (first["away_stats"], second["away_stats"]) == (dict(shots=2), dict(shots=4))
    assert first["home_stat_tier"] == second["home_stat_tier"] == "xg"
    assert first["away_stat_tier"] == second["away_stat_tier"] == "api"
    assert _as_matches(_page(1, NOW, home, ({}, dict(shots=3)))) is None


def test_leans_of_both_sides_shrink_towards_none():
    rows = [_match(1, 30), _match(2, 20, home=3, away=1), _match(3, 10, home=1, away=4)]
    halves = _halves(rows, {1: (4, -1), 2: (2, 5), 3: (0, 0)})
    # One more shot before the break is two more in a whole match, a fifth of a log goal.
    found = halves.evidence(_match(9, -1, home=1, away=3))
    assert found["home"] == _seen(3, (4 + 5 + 0) / 5 / 13, (-1 + 2 + 0) / 5 / 13, 10)
    assert found["away"] == _seen(1, 2 / 5 / 11, 5 / 5 / 11, 20)
    # Each training match reads what was known before its own kickoff.
    np.testing.assert_allclose(halves.training[0], 0)
    np.testing.assert_allclose(halves.training[1], [[0, 0], [4 / 5 / 11, -1 / 5 / 11]])
    np.testing.assert_allclose(halves.training[2], [[9 / 5 / 12, 1 / 5 / 12], [0, 0]])
    assert halves.evidence(_match(9, -1, home=7, away=8)) == NOTHING


def test_the_window_is_that_of_recent_form():
    rows = [*_season(), _match(90, 3, home=1, away=2, league="英足总杯")]
    halves = _halves(rows, {n: (n, 0) for n in (*range(1, 26), 90)})
    expected = _seen(20, sum(range(6, 26)) / 5 / 30, 0, 7)
    assert halves.evidence(_match(99, -1))["home"] == expected
    # A cup match reads the same league matches, and the one in the cup never counts.
    assert halves.evidence(_match(99, -1, league="英足总杯"))["home"] == expected
    # Matches nobody asked about keep their places.
    halves = _halves(rows, {n: (n, 0) for n in (1, 2, 24, 25)})
    assert halves.evidence(_match(99, -1))["home"] == _seen(2, 49 / 5 / 12, 0, 7)


def test_a_red_card_says_nothing_about_the_break():
    rows = [_match(1, 20, red=0.4), _match(2, 10)]
    halves = _halves(rows, {1: (9, 0), 2: (3, 0)})
    assert halves.evidence(_match(9, -1))["home"]["matches"] == 1
    assert halves.evidence(_match(9, -1))["home"]["attack"] == pytest.approx(3 / 5 / 11)


def _others(n=40, *, days=300, league="英超"):
    """Matches of other teams, one a day."""
    return [_match(500 + i, days - i, 700 + 2 * i, 701 + 2 * i, league=league) for i in range(n)]


@pytest.mark.parametrize(
    "n,days,result,counts",
    [(30, 300, 2, True), (29, 300, 2, False), (30, 390, 2, False), (30, 300, 298 * 24, False)],
)
def test_leans_are_taken_against_the_mean_of_the_year(n, days, result, counts):
    rows = [*_others(n, days=days), _match(1, 10), _match(2, 5)]
    # Even a page that came early waits for the result of its match.
    rows[0]["available_utc"] = rows[0]["kickoff_utc"] + result * HOUR
    leans = {500 + i: (-4, -3 + 2 * (i % 2)) for i in range(n)} | {1: (1, 0)}
    found = _halves(rows, leans, usual=True).evidence(_match(9, -1))["home"]
    # Each side has its own mean: hosts lean four shots to the second half, visitors two.
    assert found == (_seen(1, 5 / 5 / 11, 2 / 5 / 11, 10) if counts else NOTHING["home"])
    # The mean of one competition says nothing about another.
    other = [*_others(n, days=days, league="西甲"), _match(1, 10), _match(2, 5)]
    assert _halves(other, leans, usual=True).evidence(_match(9, -1)) == NOTHING


def _plain_side(rows, leans, known, team, at):
    """One side's numbers, counted match by match."""

    def above(row):
        kickoff, i = row["kickoff_utc"], row["match_id"]
        usual = [
            leans[other["match_id"]]
            for other in rows
            if known.get(other["match_id"], NOW) < kickoff
            and other["league"] == row["league"]
            and kickoff - 365 * DAY <= other["kickoff_utc"]
        ]
        if len(usual) < 30 or known.get(i, NOW) >= at:
            return None
        return [leans[i][k] - sum(lean[k] for lean in usual) / len(usual) for k in (0, 1)]

    games = [r for r in rows if team in (r["home_id"], r["away_id"]) and r["available_utc"] < at]
    found = [(team == row["home_id"], above(row)) for row in games[-20:]]
    found = [pair if home else pair[::-1] for home, pair in found if pair is not None]
    return [len(found), *(sum(pair[k] for pair in found) / 5 / (len(found) + 10) for k in (0, 1))]


def test_numbers_match_a_plain_count():
    rng = np.random.default_rng(5)
    rows = [_match(n, 130 - n, *rng.choice(6, 2, replace=False) + 1) for n in range(1, 121)]
    leans = {n: tuple(rng.integers(-6, 7, 2).tolist()) for n in range(1, 121) if n % 4}
    late = {n for n in leans if n % 5 == 0}
    halves = _halves(rows, leans, late=late, usual=True)
    by_match = {f"apif:{n}": lean for n, lean in leans.items()}
    known = {
        row["match_id"]: row["kickoff_utc"] + (9 * DAY if n in late else 3 * HOUR)
        for n, row in enumerate(rows, 1)
        if n in leans
    }
    sides = ("home", "away")
    for row, found in zip(rows, halves.training, strict=True):
        at = row["kickoff_utc"]
        plain = [_plain_side(rows, by_match, known, row[f"{side}_id"], at)[1:] for side in sides]
        np.testing.assert_allclose(found, plain, atol=1e-12)
    assert np.count_nonzero(halves.training) > 200
    found = halves.evidence(_match(999, -1, 1, 2))
    plain = [_plain_side(rows, by_match, known, team, NOW) for team in (1, 2)]
    numbers = [[found[side][name] for name in ("matches", "attack", "defense")] for side in sides]
    np.testing.assert_allclose(numbers, plain, atol=1e-12)
    assert found["home"]["matches"] > 10


def test_halves_wait_for_their_clock_even_in_training():
    rows = [_match(1, 20), _match(2, 15), _match(3, 10), _match(4, 5)]
    halves = _halves(rows, {1: (5, 0), 4: (7, 0)}, late={1, 4})
    attack = halves.training[:, 0, 0]
    np.testing.assert_allclose(attack, [0, 0, 1 / 11, 1 / 11])
    assert halves.evidence(_match(9, -1))["home"]["matches"] == 1
    # A target that kicks off before the cutoff reads no later than its kickoff.
    assert halves.evidence(_match(9, 12))["home"]["matches"] == 0
    assert halves.evidence(_match(9, 11))["home"]["matches"] == 0
    assert halves.evidence(_match(9, 10.9))["home"]["matches"] == 1


def test_the_past_answers_the_same_without_what_came_later():
    rng = np.random.default_rng(4)
    rows = [_match(n, 200 - 2 * n, *rng.choice(6, 2, replace=False) + 1) for n in range(1, 100)]
    leans = {n: tuple(rng.integers(-4, 5, 2).tolist()) for n in range(1, 100) if n % 3}
    late = {n for n in leans if n % 5 == 0}
    whole = _halves(rows, leans, late=late)
    cutoff = NOW - 60 * DAY
    past = [row for row in rows if row["available_utc"] < cutoff]
    known = {n: x for n, x in leans.items() if rows[n - 1] in past}
    then = _halves(past, known, cutoff=cutoff, late=late)
    np.testing.assert_array_equal(whole.training[: len(past)], then.training)
    for home, away in ((1, 2), (3, 4), (5, 6)):
        target = _match(999, 60, home, away)
        assert whole.evidence(target) == then.evidence(target)
    history = HalfHistory({n: ((NOW + n * DAY).value, {}, {}) for n in range(5)})
    assert [*history.truncated(NOW + 3 * DAY)._pages] == [0, 1, 2] and len(history._pages) == 5


def test_halves_are_read_beside_the_database_each_with_its_clock(injury_database, caplog):
    root = injury_database.parent
    counts = [dict(type=name, value=4) for name in STAT_TYPES if name == "Total Shots"]
    teams = [dict(team=dict(id=team), statistics=counts) for team in (1, 3)]
    _write(injury_database, "statistics", "103", teams, "2024-08-22T09:00:00Z")
    kickoff = utc("2024-08-21T19:00Z")  # A Wednesday.
    pages = [
        _page(103, kickoff, _shots(5, 4), _shots(3, 6)),
        _page(2, kickoff, _shots(1, 1), _shots(1, 1), captured=kickoff + 30 * DAY),
        _page(3, kickoff, (), (), outcome="none"),
    ]
    assert not HalfHistory.read(injury_database)._pages
    [path] = write_halves(root, *pages)
    history = HalfHistory.read(injury_database)
    assert history.receipt == dict(files=1, matches=2, sha256=sha256(path.read_bytes()).hexdigest())
    early, late = (history._pages[number][0] for number in ("103", "2"))
    assert early == (kickoff + 3 * HOUR).value
    assert late == utc("2024-08-26T12:00Z").value
    assert history.page(("fd:older", "fd:unknown"), early + 1)[1]["home_stats"] == dict(shots=10)
    assert history.page(("fd:older",), early) is None and history.page((), early + 1) is None
    players = PlayerHistory.read(injury_database, full_metrics=True)
    assert [*players.halves._pages] == ["2", "103"]
    assert [*players.truncated(utc("2024-08-23T00:00Z")).halves._pages] == ["103"]
    # Two numbers of one match cannot both be right.
    assert history.page(("fd:older",), early + 1) and not HalfHistory(
        {1: (0, {}, {}), 2: (0, {}, {})}, {"a": 1, "b": 2}
    ).page(("a", "b"), 1)
    path.write_text("[1]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="列数"):
        HalfHistory.read(injury_database)
    assert not caplog.text and not HalfHistory.for_day(injury_database)._pages
    assert caplog.text.count("上下半场的数没有还原") == 1


def test_columns_take_the_attack_of_one_side_and_the_defense_of_the_other():
    trial, sides = _trial(("roster", "halves")), dict(home={}, away={})
    names = sum(model._full_personnel_fields(trial), ())
    assert names[:2] == ("own_first_half", "other_first_half") == model._HALVES
    assert names[2:] == sum(model._full_personnel_fields(_trial(("roster",))), ())
    # Cups have too few matches to learn it from.
    assert {-len(names), 1 - len(names)} <= {*model._league_taught(trial)}
    fold = object.__new__(model.CandidateFold)
    fold.full_profile, fold.disabled_features = True, set()
    row, leans = dict(match_id="x", kickoff_utc=NOW), ((0.1, 0.2), (0.3, 0.4))
    options = dict(use_absences=True, halves=leans)
    found = fold._personnel_columns(trial, row, NOW, sides, **options)
    assert [side[:2] for side in found] == [[0.1, 0.4], [0.3, 0.2]]
    plain = fold._personnel_columns(_trial(("roster",)), row, NOW, sides, **options)
    assert plain == [side[2:] for side in found]


def test_only_a_version_that_reads_halves_is_moved_by_them(injury_database, monkeypatch):
    context, target = _small_fold(injury_database)
    fold, targets = context.fold, [target]
    with monkeypatch.context() as guard:
        guard.setattr(t263_halves, "read_halves", lambda *args: pytest.fail("not this version"))
        before = fold.predict(_trial(BEFORE), targets)
    unknown = fold.inputs(_trial(), targets)[0]
    assert unknown["halves"] == NOTHING and not fold.halves.training.any()
    training = np.linspace(-1, 1, 4 * len(fold.rows)).reshape(-1, 2, 2)
    found = {side: _seen(5, 0.3, -0.2, 9) | dict(attack=0.3, defense=-0.2) for side in NOTHING}
    fold.halves = SimpleNamespace(training=training, evidence=lambda row: found)
    fold._fit.clear(), fold._personnel_arrays.clear(), fold._target_inputs.clear()
    assert fold.predict(_trial(BEFORE), targets) == before
    assert "halves" not in json.dumps(before, default=str)
    known = fold.inputs(_trial(), targets)[0]
    assert known.pop("halves") == found and unknown.pop("halves") == NOTHING
    assert known == unknown == fold.inputs(_trial(BEFORE), targets)[0]
    arrays = {extras: fold._training_personnel(_trial(extras)) for extras in (BEFORE, EXTRAS)}
    # The referee's two columns come first, and both sides of a match follow each other.
    np.testing.assert_array_equal(np.delete(arrays[EXTRAS], [2, 3], axis=1), arrays[BEFORE])
    np.testing.assert_array_equal(arrays[EXTRAS][::2, 2:4], training[:, [0, 1], [0, 1]])
    np.testing.assert_array_equal(arrays[EXTRAS][1::2, 2:4], training[:, [1, 0], [0, 1]])
    read, columns = [], fold._personnel_columns
    monkeypatch.setattr(
        fold,
        "_personnel_columns",
        lambda *args, **options: read.append(options["halves"]) or columns(*args, **options),
    )
    fold._target_inputs.clear()
    fold.predict(_trial(), targets)
    assert read and all(leans == [(0.3, -0.2)] * 2 for leans in read)
    assert context.personnel.receipts(EXTRAS)["halves"]["files"] == 0
    assert "halves" not in context.personnel.receipts(BEFORE)


def test_a_page_from_after_the_forecast_is_counted_as_a_violation():
    target = _match(9, -1)
    for newest, wrong in ((NOW - HOUR, 0), (NOW, 1), (NOW + DAY, 1), (None, 0)):
        halves = NOTHING | dict(away=NOTHING["away"] | dict(latest_utc=newest and str(newest)))
        prediction = dict(t164_inputs=dict(personnel={}, absence={}, halves=halves))
        assert _actual_roster_future_use([[prediction]], [target], NOW, full=True) == wrong


def test_the_exam_knows_which_matches_had_halves():
    side = dict(windows={})
    inputs = dict(personnel={}, absence={}, motivation={}, form=dict(home=side, away=side))
    venues, training = SimpleNamespace(classify=lambda row: None), [set()] * 4
    for halves, known in ((NOTHING, False), (NOTHING | dict(away=_seen(1, 0, 0, 9)), True)):
        found = audit._availability(_match(9, -1), inputs | dict(halves=halves), training, venues)
        assert found["halves"] is known
    assert {*EXTRAS} <= {*audit._EXTRA_LABELS} & {*audit._MISSING_EVIDENCE}


@pytest.mark.parametrize("broken", [None, "one file", "no files"])
def test_a_day_takes_all_months_of_its_own_commit_or_none(broken, tmp_path, monkeypatch, caplog):
    from zucai import publication_history
    from zucai.stats_archive import ROWS_MANIFEST

    months = {f"{FOLDER.as_posix()}/2024-{month}.jsonl": month.encode() for month in ("08", "09")}
    kept = {ROWS_MANIFEST: b"pinned technical rows", f"{FOLDER.as_posix()}/packages.json": b"{}"}
    kept |= months if broken != "no files" else {}
    feed = json.dumps(dict(files={key: sha256(raw).hexdigest() for key, raw in kept.items()}))
    commit = "a" * 40
    frozen = {f"{commit}:{key}": raw for key, raw in kept.items()}
    frozen[f"{commit}:feed_manifest.json"] = feed.encode()
    if broken == "one file":
        frozen[f"{commit}:{FOLDER.as_posix()}/2024-09.jsonl"] = b"something else"
    run = {"feed_snapshot": {"commit": commit}}
    run["feed_manifest_sha256"] = sha256(feed.encode()).hexdigest()
    monkeypatch.setattr(
        publication_history, "git_read", lambda root, command, *args: frozen.get(args[0])
    )
    manifest, digest = cloud_predict._goal_pricing_technical_source(
        None, run, tmp_path, restore=True
    )
    assert sha256(manifest.read_bytes()).hexdigest() == digest
    found = {(FOLDER / path.name).as_posix(): path.read_bytes() for path in list_files(tmp_path)}
    assert found == ({} if broken else months)
    assert caplog.text.count("上下半场的数没有还原") == int(bool(broken))


def test_restore_command_takes_the_months_along(technical_case, tmp_path):
    frozen, manifest, release, _ = technical_case
    write_halves(manifest.parents[1])
    out = tmp_path / "restored"
    options = {"database": frozen, "manifest": manifest, "shard-cache": release.root, "out": out}
    assert not technical.main([f"--{name}={value}" for name, value in options.items()])
    assert [path.name for path in list_files(out)] == ["2024-08.jsonl"]


def test_an_exam_records_the_months_it_read_and_needs_some(tmp_path, monkeypatch):
    from zucai import cloud_feeds
    from zucai.predict.goal_pricing import t245_restore

    (tmp_path / "state/audit").mkdir(parents=True)
    for name in (t245_restore.ROWS, "state/audit/injuries_ingest_audit.csv"):
        (tmp_path / name).write_text(name, encoding="utf-8")
    (tmp_path / "state/audit/stats_ingest_audit.csv").write_text("x", encoding="utf-8")
    write_referees(tmp_path)
    monkeypatch.setattr(cloud_feeds, "restore_feeds", lambda archive, source: None)
    monkeypatch.setattr(technical, "restore_technical_database", lambda *a, **kw: pytest.fail())
    # Nor will a month in which the provider had no halves to give.
    unanswered = _page(999, utc("2024-08-20T12:00Z"), (), (), outcome="none")
    for months in (lambda: None, lambda: write_halves(tmp_path, unanswered)):
        months()
        with pytest.raises(ValueError, match="没有上下半场的数"):
            t245_restore._restore(None, tmp_path, None)
    [path] = write_halves(tmp_path)
    key = (FOLDER / path.name).as_posix()
    found = t245_restore.sidecars(tmp_path / "zucai.db")
    assert found[key] == sha256(path.read_bytes()).hexdigest()


def test_health_check_counts_measured_matches_by_year(injury_database, tmp_path):
    from test_t185_health_check import _past_players, _run, _seal

    _past_players(injury_database)
    _seal(injury_database)
    counts = [dict(type=name, value=4) for name in STAT_TYPES if name == "Total Shots"]
    teams = [dict(team=dict(id=team), statistics=counts) for team in (1, 3)]
    _write(injury_database, "statistics", "103", teams, "2024-08-22T09:00:00Z")
    found = _run(injury_database, tmp_path / "before")["added_inputs"]["halves"]
    text = (tmp_path / "before/health.md").read_text(encoding="utf-8")
    assert f"\n上下半场没数：{found['reason']}。\n" in text
    write_halves(
        injury_database.parent,
        _page(103, utc("2024-08-21T19:00Z"), _shots(5, 4), _shots(3, 6)),
    )
    found = _run(injury_database, tmp_path / "after")["added_inputs"]["halves"]
    assert found["years"]["2024"]["with_halves"] == 1
    text = (tmp_path / "after/health.md").read_text(encoding="utf-8")
    matches = found["years"]["2024"]["matches"]
    assert (
        f"| UTC 年 | 场数 | 有上下半场分开的数 |\n|---|---:|---:|\n| 2024 | {matches} | 1 |" in text
    )
    assert health_report._halves(None) == []  # A document from before this input.
