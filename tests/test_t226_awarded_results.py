"""Synthetic, offline: a ruled score counts in the standings and is learned nowhere."""

import json
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import test_t142_history
from test_t147_goal_pricing_daily import BATCH
from test_t185_health_check import PARAMETERS
from test_train_output_t16 import training_db as training_db
from zucai.models import Base, Match, Result, Team
from zucai.predict.goal_pricing import (
    awarded_results,
    health_check,
    history,
    t157_model,
    t157_replay,
    t164_daily,
    t164_replay,
)
from zucai.predict.goal_pricing.absence_replay import ACTUAL_FIELDS, BASELINE
from zucai.predict.goal_pricing.health_report import _awarded, changes, render
from zucai.predict.goal_pricing.known_schedule import CupResultHistory, MotivationSchedule
from zucai.predict.goal_pricing.league_standings import Adjustment, LeagueTables, LeagueZone
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, Parameters, fit
from zucai.predict.goal_pricing.replay import _folds
from zucai.predict.goal_pricing.t157_replay import _changed_truth
from zucai.result_source_links import record_result_link

LEAGUE, CUP = "德乙", "德国杯"
# Next match, standings and cup progress are all switched on.
EVERY_STAGE = 3
ZONE = {(LEAGUE, "2627"): LeagueZone(4, 6, 1, 1, True, ("https://example.com/rules",))}
START, CUTOFF = pd.Timestamp("2026-09-01T00:00Z"), pd.Timestamp("2026-09-20T00:00Z")
ENTRY = dict(
    league=LEAGUE,
    kickoff_utc="2026-09-04T12:00:00Z",
    home="甲",
    away="乙",
    home_goals=0,
    away_goals=3,
    ruling="合成：赛会判的",
    evidence=["https://example.com/ruling"],
    approved_by="所有者",
    approved_utc="2026-09-10T00:00:00Z",
    approval_pr="https://example.com/pr/1",
)


def entry(key, kind, score=(0, 3), **changes):
    played = dict(played_home_goals=1, played_away_goals=1) if kind == "overturned" else {}
    goals = dict(home_goals=score[0], away_goals=score[1])
    return {**ENTRY, **goals, **played, "match_id": key, "kind": kind, **changes}


@pytest.fixture
def listed(tmp_path, monkeypatch):
    path = tmp_path / "awarded.json"
    monkeypatch.setattr(awarded_results, "PATH", path)

    def write(*entries):
        document = {"schema_version": 1, "matches": list(entries)}
        path.write_text(json.dumps(document), encoding="utf-8")

    write()
    return write


@pytest.fixture
def world():
    """Four clubs. Each kind of match is followed by one ordinary game of both clubs."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(Team(id=n, name=name, aliases=[]) for n, name in enumerate("甲乙丙丁", 1))
        session.flush()

        def game(key, day, home, away, goals, *, league=LEAGUE, hour=12, half=(None, None)):
            kickoff = pd.Timestamp(f"2026-09-{day:02}T{hour:02}:00Z")
            match = Match(
                match_id=key,
                source=key.split(":")[0],
                league=league,
                home_team_id=home,
                away_team_id=away,
                kickoff_utc=kickoff,
                status="finished" if goals else "scheduled",
            )
            session.add(match)
            session.flush()
            if goals:
                known = kickoff + pd.Timedelta(hours=3)
                scores = dict(zip(ACTUAL_FIELDS, (*goals, *half), strict=True))
                session.add(
                    Result(match_id=key, **scores, available_utc=known, available_source="captured")
                )
                session.flush()
            return match

        session.game = game
        game("fd:1", 1, 1, 2, (1, 0))
        game("fd:2", 1, 3, 4, (2, 2))
        game("fd:ruled", 4, 1, 2, (0, 3), half=(0, 2))
        game("fd:3", 8, 1, 3, (1, 1))
        game("fd:4", 8, 2, 4, (2, 0))
        yield session
    engine.dispose()


def contexts(rows):
    return {(r["match_id"], s): r[f"{s}_context"] for r in rows for s in ("home", "away")}


def learned(rows):
    return {row["match_id"]: tuple(row[name] for name in ACTUAL_FIELDS[:2]) for row in rows}


def view(corpus, at=CUTOFF):
    return corpus.view(at, extended_technical=True, metric_profile=FULL_METRIC_PROFILE)


def test_committed_list_is_readable_and_an_empty_one_changes_nothing(world, listed):
    assert isinstance(awarded_results.read_awarded_results(awarded_results.PATH), tuple)
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    assert corpus.awarded == ()
    assert corpus.official_results(CUTOFF, rows) is rows
    assert learned(rows)["fd:ruled"] == (0, 3)
    assert _awarded(awarded_results.summary(())) == [
        "",
        "### 判出来的比分",
        "",
        "清单 0 条，生效 0 条。",
    ]


@pytest.mark.parametrize("kind", awarded_results.KINDS)
def test_each_kind_is_read_as_written(world, listed, kind):
    before = history.HistoryCorpus(world)
    plain, old = view(before), before.matches(START, CUTOFF)
    target = dict(before.fixture("fd:3"), match_id="new", kickoff_utc="2026-09-21T12:00Z")
    (old_target,) = before.targets(CUTOFF, [target], metric_profile=FULL_METRIC_PROFILE)
    listed(entry("fd:ruled", kind))
    corpus = history.HistoryCorpus(world)
    rows, scored = view(corpus), corpus.matches(START, CUTOFF)
    (new_target,) = corpus.targets(
        CUTOFF, [target], history=rows, metric_profile=FULL_METRIC_PROFILE
    )
    expected = learned(plain)
    if kind == "overturned":
        expected["fd:ruled"] = (1, 1)
        (row,) = (row for row in rows if row["match_id"] == "fd:ruled")
        # The archived half-time score belongs to the ruling, or to nobody knows what.
        assert row["ht_home_goals"] is row["ht_away_goals"] is None
    else:
        del expected["fd:ruled"]
    assert learned(rows) == learned(scored) == expected
    assert {row["match_id"] for row in old} == {"fd:1", "fd:2", "fd:3", "fd:4", "fd:ruled"}

    kept = {key: value for key, value in contexts(plain).items() if key[0] in expected}
    if kind == "not_played":
        assert (old_target["home_context"]["season_games"], new_target["home_context"]) == (
            3,
            dict(old_target["home_context"], season_games=2, recent14=1),
        )
        rest = {key: value["rest_days"] for key, value in contexts(rows).items()}
        assert (rest["fd:3", "home"], rest["fd:4", "home"], rest["fd:3", "away"]) == (7, 7, 7)
        assert kept["fd:3", "home"]["rest_days"] == 4
    else:
        assert (contexts(rows), new_target) == (kept, old_target)

    official = corpus.official_results(CUTOFF, rows)
    assert learned(official) == learned(plain)
    assert LeagueTables(official, ZONE)._checkpoints == LeagueTables(plain, ZONE)._checkpoints
    assert LeagueTables(rows, ZONE)._checkpoints != LeagueTables(plain, ZONE)._checkpoints


def test_an_abandoned_match_keeps_the_coach_who_was_there(world, listed, monkeypatch):
    monkeypatch.setattr(test_t142_history, "TEAMS", (1, 4))
    for number in range(6):
        game = world.game(f"apif:{number}", 9 + number, 1, 4, (1, 0))
        test_t142_history._coach(world, game, "home", 3, 7 if number < 2 else 8)
    world.flush()
    before = contexts(view(history.HistoryCorpus(world)))
    listed(entry("apif:2", "abandoned", (1, 0)))
    after = contexts(view(history.HistoryCorpus(world)))
    # The new coach's first match is the abandoned one: his five games still start there.
    assert before["apif:3", "home"]["coach_state"] == "changed"
    assert after == {key: value for key, value in before.items() if key[0] != "apif:2"}


def test_a_ruling_known_later_than_the_cutoff_is_not_read(world, listed):
    listed(entry("fd:ruled", "abandoned"))
    corpus = history.HistoryCorpus(world)
    for hour, size in ((15, 2), (16, 3)):
        at = pd.Timestamp(f"2026-09-04T{hour}:00Z")
        rows = view(corpus, at)
        assert set(learned(rows)) == {"fd:1", "fd:2"}
        assert len(corpus.official_results(at, rows)) == size
        cropped = corpus.truncated(at)
        assert view(cropped, at) == rows
        assert cropped.official_results(at, rows) == corpus.official_results(at, rows)
    changed = _changed_truth(corpus, pd.Timestamp("2026-09-04T00:00Z"))
    assert set(learned(view(changed))) == {"fd:1", "fd:2", "fd:3", "fd:4"}


@pytest.mark.parametrize("kind", awarded_results.KINDS)
def test_an_early_link_does_not_reveal_a_later_score(world, listed, kind):
    ruled = world.game("apif:late", 6, 1, 2, (0, 3))
    copy = world.game("jc:early", 6, 1, 2, (2, 1))
    record_result_link(world, ruled, copy, pd.Timestamp("2026-09-07T00:00Z"))
    at = pd.Timestamp("2026-09-10T00:00Z")
    world.get(Result, ruled.match_id).available_utc = at
    world.flush()
    plain = history.HistoryCorpus(world)
    listed(entry(ruled.match_id, kind))
    corpus = history.HistoryCorpus(world)
    for source in (corpus, corpus.truncated(at)):
        rows = view(source, at)
        assert rows == view(plain, at)
        assert source.official_results(at, rows) is rows
        assert learned(source.matches(START, at))[copy.match_id] == (2, 1)
    after = at + pd.Timedelta(seconds=1)
    rows = view(corpus, after)
    assert learned(corpus.official_results(after, rows))[copy.match_id] == (0, 3)
    assert learned(rows).get(copy.match_id) == ((1, 1) if kind == "overturned" else None)


def test_an_existing_standings_adjustment_still_takes_precedence(world, listed):
    before = view(history.HistoryCorpus(world))
    adjustment = Adjustment(
        kind="result",
        effective_utc=pd.Timestamp("2026-09-06T12:00Z"),
        evidence=("https://example.com/ruling",),
        note="合成：更正官方积分表",
        match_id="fd:ruled",
        home="甲",
        away="乙",
        kickoff_utc=pd.Timestamp(ENTRY["kickoff_utc"]),
        home_goals=2,
        away_goals=0,
    )
    zones = {key: replace(zone, adjustments=(adjustment,)) for key, zone in ZONE.items()}
    listed(entry("fd:ruled", "overturned"))
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    official = corpus.official_results(CUTOFF, rows)
    assert learned(rows)["fd:ruled"] == (1, 1)
    assert learned(official)["fd:ruled"] == (0, 3)
    tables = LeagueTables(official, zones)._checkpoints
    assert tables == LeagueTables(before, zones)._checkpoints
    assert tables != LeagueTables(official, ZONE)._checkpoints


def test_a_cup_tie_nobody_finished_still_puts_the_loser_out(world, listed):
    rounds = {"fd:q": "Quarter-finals", "fd:e": "Round of 16", "fd:s": "Semi-finals"}
    world.game("fd:e", 2, 1, 4, (2, 0), league=CUP)
    world.game("fd:q", 10, 1, 3, (0, 3), league=CUP)
    world.game("fd:s", 14, 3, 2, (1, 0), league=CUP)
    before = history.HistoryCorpus(world)
    schedule = MotivationSchedule(before._fixtures, ZONE, rounds)
    target = dict(before.fixture("fd:3"), match_id="new", kickoff_utc=CUTOFF)

    def state(rows):
        return CupResultHistory(rows, schedule).context(target, "home", CUTOFF)["domestic_cup"]

    out = state(view(before))
    assert out == 0
    for kind in awarded_results.KINDS:
        listed(entry("fd:q", kind))
        corpus = history.HistoryCorpus(world)
        assert state(corpus.official_results(CUTOFF, view(corpus))) == out


def test_other_copies_of_the_match_follow_the_ruling(world, listed):
    ruled = world.game("apif:ruled", 6, 1, 2, (0, 3))
    linked = world.game("jc:copy", 6, 1, 2, (1, 1))
    record_result_link(world, ruled, linked, pd.Timestamp("2026-09-07T00:00Z"))
    world.game("fdorg:unlinked", 6, 1, 2, (1, 1))
    world.flush()
    plain = {"fd:1", "fd:2", "fd:3", "fd:4", "fd:ruled"}
    assert set(learned(history.HistoryCorpus(world).matches(START, CUTOFF))) == {
        *plain,
        "jc:copy",
        "fdorg:unlinked",
    }
    for kind in ("not_played", "abandoned"):
        listed(entry("apif:ruled", kind))
        corpus = history.HistoryCorpus(world)
        rows = view(corpus)
        assert set(learned(rows)) == plain
        official = learned(corpus.official_results(CUTOFF, rows))
        assert {k: v for k, v in official.items() if k not in plain} == {"jc:copy": (0, 3)}


def test_entries_that_do_not_fit_the_archive_have_no_effect_and_say_why(world, listed):
    world.game("fd:later", 25, 1, 2, None)
    world.game("apif:provisional", 9, 3, 4, (0, 3), league="芬超")
    before = view(history.HistoryCorpus(world))
    listed(
        entry("fd:none", "not_played"),
        entry("fd:later", "not_played"),
        entry("fd:ruled", "abandoned", (3, 0)),
        entry("apif:provisional", "not_played"),
        entry("fd:4", "not_played", (2, 0)),
    )
    corpus = history.HistoryCorpus(world)
    reasons = {item.match_id: item.reason for item in corpus.awarded}
    assert reasons == {
        "fd:none": "库里没有这一场",
        "fd:later": "这一场不是已结束",
        "fd:ruled": "比分和库里不一样",
        "apif:provisional": "有一边球队没认下来，本来就不拿来学",
        "fd:4": None,
    }
    assert learned(view(corpus)) == {
        key: value for key, value in learned(before).items() if key != "fd:4"
    }
    lines = _awarded(awarded_results.summary(corpus.awarded))
    assert lines[3] == "清单 5 条，生效 1 条。"
    assert lines[4:] == [f"- 没生效：{k}，{v}。" for k, v in reasons.items() if v]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (dict(extra=1), "字段"),
        (dict(evidence=None), "出处"),
        (dict(evidence=["not a link"]), "出处"),
        (dict(ruling=" "), "文字"),
        (dict(kind="walkover"), "类型"),
        (dict(kind="overturned"), "字段"),
        (dict(played_home_goals=1, played_away_goals=1), "字段"),
        (dict(home_goals=True), "比分"),
        (dict(away_goals=-1), "比分"),
        (dict(kickoff_utc="2026-09-04T12:00:00"), None),
        (dict(approved_utc="yesterday"), None),
    ],
)
def test_a_malformed_entry_refuses_the_whole_list(listed, change, message):
    listed(entry("fd:1", "abandoned"), {**entry("fd:2", "not_played"), **change})
    with pytest.raises(ValueError, match=message):
        awarded_results.read_awarded_results()


def test_duplicates_missing_fields_and_other_structures_are_refused(listed, tmp_path):
    short = entry("fd:1", "abandoned")
    del short["approval_pr"]
    same = entry("fd:1", "overturned", played_home_goals=0, played_away_goals=3)
    for bad in ((short,), (same,), (entry("fd:1", "abandoned"), entry("fd:1", "not_played"))):
        listed(*bad)
        with pytest.raises(ValueError):
            awarded_results.read_awarded_results()
    other = tmp_path / "other.json"
    bad_versions = [{"schema_version": v, "matches": []} for v in (2, True, 1.0)]
    for value in ([], {"matches": []}, *bad_versions):
        other.write_text(json.dumps(value))
        with pytest.raises(ValueError, match="版本或结构"):
            awarded_results.read_awarded_results(other)


def test_reused_training_features_follow_the_official_rows(world):
    rows = view(history.HistoryCorpus(world))
    base = fit(rows, CUTOFF, BASELINE)
    schedule = MotivationSchedule(history.HistoryCorpus(world)._fixtures, ZONE)
    cache = {}

    def features(official, **options):
        fold = t157_model.CandidateFold(
            rows, base, CUTOFF, schedule, ZONE, official=official, **options
        )
        fold.prepare_motivation(EVERY_STAGE)
        return fold._context_arrays.tolist()

    other = [dict(row, home_goals=9) if row["match_id"] == "fd:ruled" else row for row in rows]
    late = dict(rows[0], match_id="late", home_id=2, away_id=1, available_utc=CUTOFF)
    fold = t157_model.CandidateFold(rows, base, CUTOFF, schedule, ZONE, official=[*rows, late])
    assert fold.official == rows
    first = features(rows, feature_cache=cache)
    assert first == features(None) == features([*rows, late])
    assert features(other, feature_cache=cache) == features(other) != first


@pytest.fixture
def ruled(training_db, listed, monkeypatch):
    """List one early match of the small library and note who gets to see its ruling."""
    corpus = history.load_corpus(training_db)
    first = corpus.matches("2026-01-01T00:00Z", "2026-12-01T00:00Z")[0]
    key, score = first["match_id"], (first["home_goals"], first["away_goals"])
    listed(entry(key, "abandoned", score, league=first["league"]))
    seen = set()

    def note(reader, rows):
        def build(self, *args, _original=reader.__init__, **kwargs):
            _original(self, *args, **kwargs)
            if given := rows(self, *args):
                seen.add((type(self).__name__, learned(given).get(key)))

        monkeypatch.setattr(reader, "__init__", build)

    note(LeagueTables, lambda _, rows, *__: rows)
    note(CupResultHistory, lambda _, rows, *__: rows)
    note(t157_model.CandidateFold, lambda fold, *_: fold.official)
    return lambda *names: seen == {(name, score) for name in names}


def test_every_t157_fold_counts_the_ruling_and_records_the_list(
    training_db, tmp_path, ruled, monkeypatch
):
    windows = dict(
        selection_start="2026-09-24T00:00Z",
        selection_end="2026-10-04T00:00Z",
        holdout_start="2026-10-05T00:00Z",
        as_of="2026-10-16T00:00Z",
        fixture=True,
    )
    t157_replay.run(training_db, tmp_path / "out", **windows)
    assert ruled("CandidateFold", "LeagueTables", "CupResultHistory")
    manifest = json.loads((tmp_path / "out/manifest.json").read_bytes())
    path = awarded_results.PATH
    assert manifest["awarded_results_sha256"] == sha256(path.read_bytes()).hexdigest()

    def changed(*args, render=t157_replay.render, **kwargs):
        path.write_bytes(path.read_bytes() + b" ")
        return render(*args, **kwargs)

    monkeypatch.setattr(t157_replay, "render", changed)
    with pytest.raises(ValueError, match="输入发生变化"):
        t157_replay.run(training_db, tmp_path / "invalid", **windows)


def test_every_t164_fold_counts_the_ruling(training_db, tmp_path, ruled):
    corpus = history.load_corpus(training_db, with_absences=True)
    replay = t164_replay.Replay(
        corpus,
        training_db,
        MotivationSchedule(corpus._fixtures, {}),
        {},
        t157_model.Trial("t157-b", 10, False, EVERY_STAGE),
        metric_profile=FULL_METRIC_PROFILE,
    )
    trial = replay.trial_type("t164-a", 10, False, EVERY_STAGE, "both", "lineup", 10)
    folds = _folds(corpus.matches("2026-10-05T00:00Z", "2026-10-15T00:00Z"))
    audit = replay.compare(folds, Parameters(), {"t164-a": trial}, "t164-a", tmp_path)
    assert audit["checked"] and audit["used_after_cutoff"] == 0
    assert audit["truncation_mismatches"] == audit["outcome_mismatches"] == []
    assert ruled("CandidateFold", "LeagueTables", "CupResultHistory")


def test_the_t164_receipt_carries_the_list(training_db, tmp_path, monkeypatch):
    for name in (
        "feed_manifest.json",
        "state/stats_coverage.json",
        "state/stats_rows_manifest.json",
        "state/audit/injuries_ingest_audit.csv",
        "state/audit/stats_ingest_audit.csv",
    ):
        (tmp_path / name).parent.mkdir(exist_ok=True, parents=True)
        (tmp_path / name).write_bytes(b"{}")
    monkeypatch.setattr(t164_replay.subprocess, "check_output", lambda *_, **__: "test")
    receipt = tmp_path / "feed_manifest.json"
    files = t164_replay._snapshot(training_db, tmp_path, receipt, receipt)["code_files_sha256"]
    committed = awarded_results.PATH.read_bytes()
    assert files["data/model/awarded_results.json"] == sha256(committed).hexdigest()
    path = tmp_path / "awarded.json"
    monkeypatch.setattr(awarded_results, "PATH", path)
    path.write_bytes(committed + b" ")
    changed = t164_replay._snapshot(training_db, tmp_path, receipt, receipt)["code_files_sha256"]
    assert changed["data/model/awarded_results.json"] == sha256(path.read_bytes()).hexdigest()
    assert changed != files


def test_the_health_check_counts_the_ruling_and_lists_it(training_db, tmp_path, ruled):
    (tmp_path / "forecast.json").write_text(json.dumps(BATCH), encoding="utf-8")
    document = health_check.inspect_inputs(training_db, tmp_path, PARAMETERS, paths=False)
    assert ruled("TableCensus")
    awarded = document["awarded_results"]
    assert [row["reason"] for row in awarded["items"]] == [None]
    assert "清单 1 条，生效 1 条。" in render(document)
    # The table of a run before and after the list was filled shows the change.
    empty = dict(document, awarded_results=awarded_results.summary(()))
    assert changes(empty, document).splitlines()[2:] == [
        "| 判出来的比分清单 / 生效条数 | 0 | 1 |",
        "| 判出来的比分清单 / 清单条数 | 0 | 1 |",
        "| 判出来的比分清单 / 按种类 / 没踢满 | 0 | 1 |",
    ]


def test_the_daily_attachment_counts_the_ruling(monkeypatch):
    seen = []
    fold = SimpleNamespace(official="official", schedule=SimpleNamespace(rounds={}))
    context = SimpleNamespace(cutoff=CUTOFF, history="learned", neutral_venues={}, fold=fold)
    lists = t164_daily.manual_lists
    monkeypatch.setattr(lists, "TableCensus", lambda rows, *_, **__: seen.append(rows))
    monkeypatch.setattr(lists, "inspect_hand_lists", lambda *_, **__: {})
    monkeypatch.setattr(t164_daily, "_check_hand_lists", lambda report: [])
    assert t164_daily._hand_lists(context, [], {}, {}, "batch") == {}
    assert seen == ["official"]
