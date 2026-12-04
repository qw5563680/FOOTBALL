"""Offline collection and accounting with the real archive and a mocked provider."""

import csv
import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from test_t109_facts_parser import source, step
from zucai import web_facts as facts
from zucai.cloud_feeds import export_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Team
from zucai.sources.sporttery import CATALOG_FIELDS
from zucai.web_research_provider import ProviderError

NOW = datetime(2026, 12, 2, 10, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.value = NOW

    def __call__(self):
        return self.value


class Provider:
    def __init__(self, clock, *, advance=timedelta(), status=422):
        self.clock = clock
        self.advance = advance
        self.status = status
        self.material = []

    def facts_research_reserve(self, prompt, material):
        return Decimal("0.015")

    def facts_research(self, prompt, material):
        self.material.append(material)
        self.clock.value += self.advance
        raise ProviderError("http", self.status, detail="safe provider response")


def archive_with_sales(tmp_path, fixtures, *, home_aliases=(), away_aliases=(), observed=()):
    database = tmp_path / "feed" / "db"
    archive = tmp_path / "archive"
    engine = get_engine(database)
    init_db(engine)
    captured = NOW - timedelta(minutes=1)
    day = NOW.date()
    catalogue = database.parent / "state/audit/jc_catalog/2026-12.csv"
    catalogue.parent.mkdir(parents=True)
    with (
        session_scope(engine) as session,
        catalogue.open("w", encoding="utf-8", newline="") as output,
    ):
        writer = csv.DictWriter(output, fieldnames=CATALOG_FIELDS)
        writer.writeheader()
        session.add_all(
            (
                Team(id=1, name="利物浦", aliases=list(home_aliases)),
                Team(id=2, name="纽卡斯尔", aliases=list(away_aliases)),
            )
        )
        session.flush()
        for index, (league, offset, selling) in enumerate(fixtures, 1):
            kickoff = NOW + offset
            info = dict(
                match_id=f"jc:{index}",
                league=league,
                jc_num=f"周三{index:03}",
                kickoff_utc=kickoff,
            )
            session.add(
                Match(**info, source="jc", home_team_id=1, away_team_id=2, status="scheduled")
            )
            writer.writerow(
                {
                    **info,
                    "kickoff_utc": kickoff.isoformat(),
                    "business_date": day.isoformat(),
                    "captured_utc": captured.isoformat(),
                    "matchId": str(index),
                    "home": "利物浦",
                    "away": "纽卡斯尔",
                    "matchStatus": "Selling" if selling else "Stopped",
                    "sellStatus": "1",
                    "retained": "1",
                    "has_fixed_odds": "1",
                }
            )
    engine.dispose()
    if observed:
        with (catalogue.parent.parent / "apif_unmatched_teams.csv").open(
            "w", encoding="utf-8", newline=""
        ) as output:
            writer = csv.writer(output)
            writer.writerow(("league", "team_id", "english_name", "first_seen_utc"))
            writer.writerows(observed)
    export_feeds(
        database,
        archive,
        day,
        "offline-feed",
        collection={
            "jc": {"schedule_status": "complete", "schedule_updated_utc": captured.isoformat()}
        },
    )
    return archive


def records(archive):
    return {
        path.parent.name.replace("-", ":", 1): json.loads(path.read_bytes())
        for path in archive.glob("web_research/facts/*/*/*.json")
        if not path.name.endswith(".raw.json")
    }


def test_selection_prioritizes_non_six_and_limits_six_without_forecasts(tmp_path):
    archive = archive_with_sales(
        tmp_path,
        [
            *(("英超", timedelta(hours=1, minutes=i), True) for i in range(6)),
            ("日职", timedelta(hours=35), True),
            ("美职", timedelta(hours=30), True),
            ("澳超", timedelta(hours=36, seconds=1), True),
            ("日职", timedelta(minutes=19), True),
            ("日职", timedelta(hours=1), False),
        ],
    )
    selected = facts.select_candidates(archive, NOW, [], max_matches=20)
    assert [item.match_id for item in selected] == [
        "jc:8",
        "jc:7",
        "jc:1",
        "jc:2",
        "jc:3",
        "jc:4",
        "jc:5",
    ]
    assert set(facts.SIX_LEAGUES) == {39, 140, 135, 78, 61, 88}
    assert selected[2].material["home_names"][0] == "利物浦"
    assert "Liverpool FC" in selected[2].material["home_names"]


@pytest.mark.parametrize(
    ("until_kickoff", "last_success", "expected"),
    [
        (36 * 60, None, True),
        (36 * 60 + 1, None, False),
        (20 - 1, None, False),
        (20, None, True),
        (31 * 60, 24 * 60, False),
        (30 * 60, 12 * 60, False),
        (30 * 60, 12 * 60 + 1, True),
        (6 * 60, 3 * 60, False),
        (6 * 60, 3 * 60 + 1, True),
    ],
)
def test_refresh_deadlines(until_kickoff, last_success, expected):
    last = NOW - timedelta(minutes=last_success) if last_success is not None else None
    assert facts.due(NOW + timedelta(minutes=until_kickoff), NOW, last) is expected


def test_disabled_daily_keeps_missing_archive_untouched(tmp_path):
    archive = tmp_path / "missing"
    assert not facts.run(archive, "daily-1", clock=Clock())
    assert not archive.exists()


def test_provider_failure_freezes_pre_kickoff_with_raw_hash_and_rolls_up_usage(tmp_path):
    archive = archive_with_sales(tmp_path, [("英超", timedelta(hours=2), True)])
    clock = Clock()
    provider = Provider(clock)
    result = facts.run(
        archive,
        "trial-1",
        manual=True,
        max_matches=1,
        max_cost="0.02",
        clock=clock,
        client=provider,
    )
    assert result
    assert provider.material == [
        {
            "league": "英超",
            "home_names": provider.material[0]["home_names"],
            "away_names": provider.material[0]["away_names"],
            "kickoff_beijing": "2026-12-02T20:00:00+08:00",
            "kickoff_utc": "2026-12-02T12:00:00+00:00",
        }
    ]
    store = archive / "web_research/facts/2026-12-02/jc-1"
    record = records(archive)["jc:1"]
    assert record["status"] == "provider_failed:422"
    assert record["home"]["status"] == "未取得：provider_failed:422"
    assert record["home"]["missing_n"] is None
    assert record["collected_utc"] == NOW.isoformat()
    assert (
        record["raw_sha256"]
        == hashlib.sha256((store / "trial-1.raw.json").read_bytes()).hexdigest()
    )
    quality = json.loads((archive / "scoreboard/web_facts/trial-1.json").read_bytes())
    assert quality["cumulative"]["requested_matches"] == 1
    assert quality["cumulative"]["statuses"] == {"provider_failed:422": 1}
    assert quality["batch"]["budget_used_usd"] == "0.015"
    assert quality["batch"]["matches"][0]["requests"][0]["billed_cost"] == "接口未提供"
    assert not facts.run(
        archive,
        "trial-1",
        manual=True,
        max_matches=1,
        max_cost="0.02",
        clock=clock,
        client=provider,
    )
    assert len(provider.material) == 1


def test_time_budget_marks_remaining_fixtures_without_research(tmp_path):
    archive = archive_with_sales(tmp_path, [("日职", timedelta(hours=2), True)] * 2)
    clock = Clock()
    provider = Provider(clock, advance=timedelta(minutes=6, seconds=31), status=400)
    assert facts.run(
        archive,
        "trial-2",
        manual=True,
        max_matches=2,
        max_cost="0.05",
        clock=clock,
        client=provider,
    )
    assert len(provider.material) == 1
    assert records(archive)["jc:1"]["status"] == "provider_failed:400"
    skipped = records(archive)["jc:2"]
    assert (skipped["status"], skipped["budget_reason"], skipped["raw_sha256"]) == (
        "budget_exhausted",
        "time",
        None,
    )
    assert len(list(archive.glob("web_research/facts/*/*/*.raw.json"))) == 1


def test_provider_completion_after_kickoff_leaves_only_spend_evidence(tmp_path):
    archive = archive_with_sales(tmp_path, [("日职", timedelta(minutes=20), True)])
    clock = Clock()
    provider = Provider(clock, advance=timedelta(minutes=20))
    assert facts.run(
        archive,
        "trial-late",
        manual=True,
        max_matches=1,
        max_cost="0.02",
        clock=clock,
        client=provider,
    )
    assert not list(archive.glob("web_research/facts/*/*/*.json"))
    quality = json.loads((archive / "scoreboard/web_facts/trial-late.json").read_bytes())
    assert quality["batch"]["budget_used_usd"] == "0.015"
    assert quality["batch"]["late_matches"] == 1


def test_trial_cap_counts_all_previous_research_even_after_prompt_changes(tmp_path):
    archive = archive_with_sales(tmp_path, [("英超", timedelta(hours=1), True)])
    config = tmp_path / "config.json"
    settings = json.loads(facts.CONFIG.read_bytes())
    config.write_text(json.dumps({**settings, "trial_max_cost": "0.02"}), encoding="utf-8")
    clock = Clock()
    provider = Provider(clock)
    assert facts.run(
        archive,
        "trial-cost-1",
        config=config,
        manual=True,
        max_matches=1,
        max_cost="0.10",
        clock=clock,
        client=provider,
    )
    assert facts.run(
        archive,
        "trial-cost-2",
        config=config,
        manual=True,
        max_matches=1,
        max_cost="0.10",
        clock=clock,
        client=provider,
    )
    assert len(provider.material) == 1
    new_file = archive / "web_research/facts/2026-12-02/jc-1/trial-cost-2.json"
    new = json.loads(new_file.read_bytes())
    assert new["status"] == "budget_exhausted" and new["budget_reason"] == "cost"
    quality = json.loads((archive / "scoreboard/web_facts/trial-cost-2.json").read_bytes())
    assert quality["cumulative"]["requested_matches"] == 1
    assert quality["cumulative"]["statuses"] == {"budget_exhausted": 1, "provider_failed:422": 1}


def test_daily_cli_preserves_unrelated_archive_bytes_and_reports_writes(tmp_path, monkeypatch):
    archive = archive_with_sales(tmp_path, [("英超", timedelta(hours=1), True)])
    retained = (
        "daily/2026-12-02/report.md",
        "forecasts/2026-12-02/old-1/forecast.json",
        "forecasts/2026-12-02/old-1/experimental.json",
        "scoreboard/accounts.json",
    )
    for name in retained:
        path = archive / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())

    def snapshot():
        return {
            path.relative_to(archive).as_posix(): path.read_bytes()
            for path in archive.rglob("*")
            if path.is_file()
        }

    before = snapshot()
    output = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    config = tmp_path / "config.json"
    settings = json.loads(facts.CONFIG.read_bytes())
    config.write_text(
        json.dumps({**settings, "enabled": False, "enabled_at_utc": None}), encoding="utf-8"
    )
    argv = ["--archive", str(archive), "--config", str(config), "--run-id", "daily-1"]

    def unexpected_provider():
        pytest.fail("disabled collection initialized the provider")

    monkeypatch.setattr(facts, "DeepSeek", unexpected_provider)
    with monkeypatch.context() as disabled:
        disabled.setattr(facts, "archive_info", lambda *_: pytest.fail("disabled read the feed"))
        assert facts.main(argv) == 0
    assert output.read_text() == "facts_written=false\n"
    assert snapshot() == before

    clock = Clock()
    provider = Provider(clock)
    config.write_text(
        json.dumps({**settings, "enabled": True, "enabled_at_utc": NOW.isoformat()}),
        encoding="utf-8",
    )
    monkeypatch.setattr(facts, "DeepSeek", lambda: provider)
    run = facts.run

    def run_frozen(*args, **kwargs):
        return run(*args, **kwargs, clock=clock)

    monkeypatch.setattr(facts, "run", run_frozen)
    assert facts.main(argv) == 0
    assert output.read_text() == "facts_written=false\nfacts_written=true\n"
    after = snapshot()
    assert {path: after[path] for path in before} == before
    assert after.keys() - before.keys() == {
        "web_research/facts/2026-12-02/jc-1/daily-1.json",
        "web_research/facts/2026-12-02/jc-1/daily-1.raw.json",
        "scoreboard/web_facts/daily-1.json",
    }
    quality = json.loads(after["scoreboard/web_facts/daily-1.json"])
    assert quality["batch"]["mode"] == "daily"


def test_prompt_version_mismatch_stops_before_provider(tmp_path, monkeypatch):
    from zucai import web_facts_parser

    archive = archive_with_sales(tmp_path, [("英超", timedelta(hours=1), True)])
    clock = Clock()
    provider = Provider(clock)
    monkeypatch.setattr(web_facts_parser, "_PROMPT_HASHES", {})
    with pytest.raises(ValueError, match="prompt_version_mismatch"):
        facts.run(
            archive,
            "trial-mismatch",
            manual=True,
            max_matches=1,
            max_cost="0.02",
            clock=clock,
            client=provider,
        )
    assert not provider.material
    assert not records(archive)


def test_exhausted_cap_writes_skip_without_initializing_provider(tmp_path, monkeypatch):
    archive = archive_with_sales(tmp_path, [("英超", timedelta(hours=1), True)])
    clock = Clock()

    def unexpected_provider():
        pytest.fail("the run cannot afford a request")

    monkeypatch.setattr(facts, "DeepSeek", unexpected_provider)
    assert facts.run(
        archive, "trial-empty", manual=True, max_matches=1, max_cost="0.01", clock=clock
    )
    row = records(archive)["jc:1"]
    assert (row["status"], row["budget_reason"]) == ("budget_exhausted", "cost")


def test_failed_quality_write_rolls_back_only_new_fact_files(tmp_path, monkeypatch):
    archive = archive_with_sales(tmp_path, [("英超", timedelta(hours=1), True)])
    clock = Clock()
    provider = Provider(clock)

    def collect(run_id):
        return facts.run(
            archive,
            run_id,
            manual=True,
            max_matches=1,
            max_cost="0.02",
            clock=clock,
            client=provider,
        )

    assert collect("trial-1")
    before = {path: path.read_bytes() for path in archive.rglob("*") if path.is_file()}
    write_once = facts._write_once

    def fail_quality_only(path, payload, **kwargs):
        if path == archive / "scoreboard/web_facts/trial-2.json":
            raise OSError("quality write failed")
        return write_once(path, payload, **kwargs)

    with monkeypatch.context() as armed:
        armed.setattr(facts, "_write_once", fail_quality_only)
        with pytest.raises(OSError, match="quality write failed"):
            collect("trial-2")
    after = {path: path.read_bytes() for path in archive.rglob("*") if path.is_file()}
    assert after == before
    assert collect("trial-3")


def test_archived_api_names_require_unique_exact_provider_binding(tmp_path):
    archive = archive_with_sales(
        tmp_path,
        [("英超", timedelta(hours=1), True)],
        home_aliases=("apif:英超:team:991", "apif:英超:team:992", "apif:英超:team:993"),
        away_aliases=("apif:英超:team:992",),
        observed=(
            ("英超", "991", "Liverpool Official Label", NOW.isoformat()),
            ("英超", "992", "Ambiguous Label", NOW.isoformat()),
            ("英超", "993", "Future Label", (NOW + timedelta(seconds=1)).isoformat()),
            ("英超", "994", "Unbound Label", NOW.isoformat()),
        ),
    )
    (candidate,) = facts.select_candidates(archive, NOW, [], max_matches=20)
    assert "Liverpool Official Label" in candidate.material["home_names"]
    assert not {"Ambiguous Label", "Future Label", "Unbound Label"} & set(
        candidate.material["home_names"] + candidate.material["away_names"]
    )


def test_out_of_time_provider_response_keeps_only_previous_success(tmp_path):
    archive = archive_with_sales(tmp_path, [("英超", timedelta(hours=2), True)] * 3)
    clock = Clock()

    class DelayedProvider(Provider):
        def facts_research(self, prompt, material):
            self.material.append(material)
            clock.value += timedelta(minutes=8) if len(self.material) == 2 else timedelta(seconds=3)
            return replace(
                step(
                    "NOINFO|H\nNOINFO|A",
                    sources=[source("https://example.com/story", title="利物浦对阵纽卡斯尔")],
                ),
                estimated_cost=Decimal("0.008"),
            )

    provider = DelayedProvider(clock)
    assert facts.run(
        archive,
        "trial-overtime",
        manual=True,
        max_matches=3,
        max_cost="0.05",
        clock=clock,
        client=provider,
    )
    assert len(provider.material) == 2
    retrieved = records(archive)
    assert retrieved["jc:1"]["status"] == "no_info"
    assert retrieved["jc:2"]["status"] == retrieved["jc:3"]["status"] == "budget_exhausted"
    assert retrieved["jc:2"]["budget_reason"] == retrieved["jc:3"]["budget_reason"] == "time"
    quality = json.loads((archive / "scoreboard/web_facts/trial-overtime.json").read_bytes())
    assert quality["cumulative"]["requested_matches"] == 2
    assert quality["cumulative"]["parsed_matches"] == 1


def test_daily_successes_do_not_reach_trial_gate_sample(tmp_path):
    def batch(run_id, mode, count):
        return {
            "run_id": run_id,
            "mode": mode,
            "started_utc": NOW.isoformat(),
            "prompt_version": "v1",
            "prompt_sha256": "a" * 64,
            "matches": [
                {
                    "match_id": f"jc:{n}",
                    "league": "英超",
                    "status": "ok",
                    "diagnostics": {"records": 1},
                    "requests": [{"estimated_cost_usd": "0.01"}],
                }
                for n in range(count)
            ],
        }

    trial = batch("trial-1", "trial", 29)
    daily = batch("daily-1", "daily", 1)
    result = facts.web_facts_quality.build_report(
        tmp_path, daily, {"trial-1": trial}, [], NOW, facts.SIX_LEAGUES.values()
    )
    assert result["current_prompt"]["requested_matches"] == 30
    assert result["gates"]["parse_success"] == "未评估"
    assert result["gates"]["estimated_cost"] == "未评估"


def test_six_league_pairs_each_side_at_latest_shared_cutoff():
    kickoff = NOW + timedelta(hours=2)
    known = {"status": "已列出", "missing_n": 2}
    unknown = {"status": "来源未提及", "missing_n": None}
    fixture = "jc:1", kickoff
    web = {fixture: [(NOW, {"home": known, "away": known})]}
    api = {
        fixture: [
            (NOW + timedelta(minutes=10), {"home": unknown, "away": known}),
            (NOW + timedelta(minutes=20), {"home": known, "away": unknown}),
            (NOW + timedelta(minutes=30), {"home": known, "away": unknown}),
        ]
    }
    assert facts.web_facts_quality._paired_api(web, api, {"jc:1": "英超"}, ("英超",)) == (2, 2)


def test_mixed_script_canonical_names_do_not_count_as_foreign(tmp_path, monkeypatch):
    kickoff = NOW + timedelta(hours=1)
    candidate = facts.Candidate("jc:1", "韩职", kickoff, ["FC首尔"], ["某队U21"])
    monkeypatch.setattr(facts, "select_candidates", lambda *_, **__: [candidate])
    clock = Clock()
    assert facts.run(
        tmp_path,
        "trial-names",
        manual=True,
        max_matches=1,
        max_cost="0.02",
        clock=clock,
        client=Provider(clock),
    )
    quality = json.loads((tmp_path / "scoreboard/web_facts/trial-names.json").read_bytes())
    assert quality["cumulative"]["both_without_foreign_names"] == 1
