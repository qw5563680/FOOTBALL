"""After a model switch, matches already under way keep the last word sent out for them."""

from datetime import datetime, timedelta

import pytest

from sfc_publication_support import prepare_remote
from test_cloud_predict import NOW
from test_cloud_predict import scheduled_archive as scheduled_archive
from test_digest_review_regressions import install
from test_stats_rows import LocalRelease
from test_t94_coverage import _catalog
from test_t147_goal_pricing_publication import _add_release_technical_rows
from test_t149_formal_execution import _confirm
from test_t190_schedule import AT, FIX, KEY, _prior
from test_t190_schedule import seeded as seeded
from zucai import cloud_predict, daily_digest
from zucai.db import session_scope
from zucai.digest_context import earlier_model_rows, frozen_rows
from zucai.digest_display import _formal_by, _probabilities
from zucai.forecast_archive import verify_forecasts
from zucai.forecast_coverage import build_coverage, latest_coverage, read_coverage
from zucai.forecast_publication import publication_times
from zucai.frozen_models import load_frozen_batch
from zucai.models import Match
from zucai.sources.sporttery import SportteryCalculator, utc_stamp

OLD = {"formal_model": "goal-pricing", "formal_model_version": "t148-v1"}
SENT = {**OLD, "model_name": "goal-pricing", "model_version": "t148-v1"}
PROBABILITIES = {"h": 0.5, "d": 0.3, "a": 0.2}


@pytest.fixture(params=[{}, {**OLD, "formal_model_version": "t164-v1"}], ids=["fallback", "switch"])
def coverage(request, seeded):
    """The list of a run whose formal model is not the one that sent the earlier row."""
    engine, _, _ = seeded
    feed = SportteryCalculator()
    feed.parse(FIX.read_bytes(), captured=AT)
    listing = next(row for row in feed.catalog if row["match_id"] == KEY)

    def build(kickoff, *previous, day_after=False):
        as_of = AT + timedelta(hours=1) if day_after else AT
        stamp = utc_stamp(kickoff)
        fixture = dict(listing, source="jc", kickoff_utc=stamp)
        batch = dict(
            request.param,
            as_of_utc=as_of.isoformat(),
            generated_utc=(as_of + timedelta(minutes=10)).isoformat(),
            mode="prematch",
            models=[{"prediction_leagues": ["德乙"]}],
            predictions=[dict(fixture, status="excluded", reason="预测截点时已开赛")],
        )
        with session_scope(engine) as session:
            if session.get(Match, KEY) is None:
                _prior(session)
                session.flush()
            match = session.get(Match, KEY)
            match.home_team_id, match.kickoff_utc = 1, stamp
            session.flush()
            return build_coverage(
                session,
                run_id="after",
                as_of=as_of,
                generated=batch["generated_utc"],
                catalog=[fixture],
                skipped=[],
                schedule={},
                batches=[batch],
                configured_leagues={"德乙"},
                previous_rows=[_said(fixture, **row) for row in previous],
            )

    build.own = request.param or {"formal_model": "dixon-coles", "formal_model_version": None}
    return build


def _said(fixture, *, hours=5, **changes):
    at = _at(-hours)
    row = dict(fixture, status="predicted", mode="prematch", model_probabilities=PROBABILITIES)
    row.update(SENT, as_of_utc=at, generated_utc=at, published_utc=at, forecast_path="before")
    return {**row, **changes}


def _only(document):
    [row] = document["jc"]["2026-11-06"]
    return row


def test_started_match_counts_with_the_name_of_the_model_that_sent_it(coverage):
    kickoff = AT - timedelta(hours=1)
    assert not _only(coverage(kickoff))["formal"]
    document = coverage(kickoff, {})
    row = _only(document)
    assert row["formal"] and row["formal_probabilities"] == PROBABILITIES
    assert row["formal_by"] == OLD and row["formal_forecast_path"] == "before"
    assert not document["gaps"]

    # The older freeze reached readers last. Its standby belongs to the attribution.
    sent_last = dict(
        hours=6, published_utc=_at(-2), forecast_path="last", previous_model_version="t142-v1"
    )
    picked = _only(coverage(kickoff, {}, sent_last))
    assert picked["formal_forecast_path"] == "last"
    assert picked["formal_by"] == {**OLD, "previous_model_version": "t142-v1"}
    # A valid forecast by the current model always takes precedence, even if older.
    own = dict(
        coverage.own,
        model_name=coverage.own["formal_model"],
        model_version=coverage.own["formal_model_version"],
        hours=7,
        forecast_path="own",
    )
    picked = _only(coverage(kickoff, own, sent_last))
    assert picked["formal_forecast_path"] == "own" and "formal_by" not in picked


@pytest.mark.parametrize(
    "change",
    [
        {"mode": "replay"},
        {"published_utc": None},
        {"published_utc": AT.isoformat()},
        {"home": "另一队"},
        {"status": "excluded", "reason": "缺少同来源同联赛的模型"},
        {"model_version": "t164-pre"},
    ],
)
def test_only_a_formal_row_published_before_kickoff_counts(coverage, change):
    kickoff = AT - timedelta(hours=1)
    assert coverage(kickoff, change) == coverage(kickoff)


def test_match_still_to_start_waits_for_the_current_model(coverage):
    kickoff = AT + timedelta(minutes=11)
    document = coverage(kickoff, {})
    assert document == coverage(kickoff) and document["gaps"]
    assert _only(coverage(AT + timedelta(minutes=10), {}))["formal"]


def test_later_exclusion_by_the_current_model_stands(coverage):
    kickoff = AT - timedelta(hours=1)
    own = dict(coverage.own, status="excluded", reason="缺少同来源同联赛的模型")
    assert not _only(coverage(kickoff, {}, dict(own, hours=3)))["formal"]
    assert _only(coverage(kickoff, {}, dict(own, hours=7)))["formal"]


def test_kickoff_during_the_run_past_midnight_is_no_gap(coverage):
    kickoff = AT + timedelta(hours=1, minutes=5)
    assert coverage(kickoff, day_after=True)["gaps"]
    document = coverage(kickoff, {}, day_after=True)
    assert not document["gaps"] and "jc_previous" not in document
    later = dict(coverage.own, status="excluded", reason="本次不报", hours=3)
    # The previous sales day must also respect the current model's later decision.
    assert coverage(kickoff, {}, later, day_after=True)["gaps"]


def test_report_fills_only_what_the_current_model_never_spoke_on():
    def row(kickoff, said=-5):
        return dict(SENT, kickoff_utc=_at(kickoff), as_of_utc=_at(said))

    latest = {"started": row(0), "waiting": row(1), "own": row(-1), "later": row(-1)}
    latest["before"] = row(-1)
    said = {"later": {"as_of_utc": _at(-4)}, "before": {"as_of_utc": _at(-6)}}
    found = earlier_model_rows(latest, {"own": {}}, said, {"generated_utc": _at(0)})
    assert set(found) == {"started", "before"}
    assert all(row["formal_by"] == OLD for row in found.values())
    assert not earlier_model_rows(latest, {}, {}, {})

    identity = dict(source="jc", league="德乙", home="甲", away="乙", kickoff_utc=_at(0))
    fixture = dict(identity, match_id=KEY)
    batches, publications, published_jc = [], {}, {}
    for path, made, sent, change in (
        ("first", -4, -3, {}),
        ("last", -5, -2, {}),
        ("other", -2, -1, {"away": "丙"}),
        ("invalid", -0.5, -1, {}),
    ):
        forecast = _said(fixture, hours=-made, **change)
        batch = dict(
            OLD,
            batch_id=path,
            as_of_utc=_at(made),
            generated_utc=_at(made),
            mode="prematch",
            predictions=[forecast],
        )
        batches.append(("2026-11-06", path, batch))
        publications[path] = {"published_utc": _at(sent)}
    frozen_rows(batches, {KEY: identity}, AT, publications=publications, published_jc=published_jc)
    assert published_jc[KEY]["forecast_path"] == "last"


def _at(hours):
    return (AT + timedelta(hours=hours)).isoformat()


def test_report_after_a_switch(scheduled_archive, tmp_path, monkeypatch):
    archive, params = scheduled_archive
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    install(archive, _catalog("jc:t17-today", "jc:t17-tomorrow"))
    prepare_remote(archive, (NOW - timedelta(minutes=1)).isoformat())
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    clock = NOW
    monkeypatch.setattr(cloud_predict, "_now", lambda: clock)
    worker = cloud_predict._goal_worker
    monkeypatch.setattr(
        cloud_predict,
        "_goal_worker",
        lambda directory, request, timeout: worker(
            directory, dict(request, generated_utc=clock.isoformat()), timeout
        ),
    )

    def publish(run_id, pointer):
        run = cloud_predict.run(
            archive,
            params,
            run_id,
            formal_model=pointer,
            production_state=tmp_path / run_id,
            technical_cache=release.root,
        )
        _confirm(archive, clock + timedelta(seconds=2))
        batches = [load_frozen_batch(archive, entry) for entry in run["forecasts"].values()]
        return run, {row["match_id"]: row for batch in batches for row in batch["predictions"]}

    _, before = publish("before", "dixon-coles")
    clock = datetime.fromisoformat("2026-11-03T14:30:00+00:00")
    run, after = publish("after", "goal-pricing:t142-v1")
    assert after["jc:t17-today"]["status"] == "excluded"
    read_before = read_coverage(archive, run)["jc"]
    [today] = [r for r in read_before["2026-11-03"] if r["home"] == "A"]
    assert today["formal_by"] == {"formal_model": "dixon-coles", "formal_model_version": None}

    text = daily_digest.generate(
        archive, tmp_path / "digest", now=clock + timedelta(seconds=3), run_id="after"
    ).read_text()
    for name in ("竞彩销售日 2026-11-03", "预测覆盖明细"):
        lines = text.split("## " + name, 1)[1].split("\n## ", 1)[0].splitlines()
        started = next(line for line in lines if "A VS B" in line)
        assert _probabilities(before["jc:t17-today"]) in started
        assert "开球前由旧模型发布" in started
        waiting = next(line for line in lines if "C VS D" in line)
        assert _probabilities(after["jc:t17-tomorrow"]) in waiting
        assert "发布" not in waiting
    assert "应有 2 场、已预测 2 场、缺 0 场。" in text

    # A model label is never a substitute for a publication receipt.
    manifest = verify_forecasts(archive)
    publications = publication_times(archive, manifest)

    def rechecked():
        checked = latest_coverage(
            archive, manifest, clock + timedelta(seconds=3), publications=publications
        )
        return next(r for r in checked["jc"]["2026-11-03"] if r["home"] == "A")

    prior = manifest["runs"].pop("before")
    missing = rechecked()
    assert not missing["formal"] and "formal_by" not in missing
    manifest["runs"]["before"] = prior
    del publications[today["formal_forecast_path"]]
    missing = rechecked()
    assert not missing["formal"] and "formal_by" not in missing
    assert read_coverage(archive, run)["jc"] == read_before


def test_label_names_the_version():
    assert _formal_by({"formal_by": OLD}) == "；开球前由进球定价 t148-v1 发布"
    assert _formal_by({}) == ""
