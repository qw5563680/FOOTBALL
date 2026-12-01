"""Full offline prediction tolerates stored SFC rows with None or absent kickoff clocks."""

import shutil
from datetime import date, timedelta

from forecast_publication_support import confirm_fixture
from sfc_publication_support import confirm_report
from test_cloud_predict import NOW
from test_cloud_predict import scheduled_archive as scheduled_archive
from zucai import cloud_predict
from zucai.cloud_feeds import digest, export_feeds, restore_feeds
from zucai.daily_digest import generate
from zucai.db import get_engine, session_scope
from zucai.forecast_coverage import read_coverage
from zucai.models import SfcIssue
from zucai.predict.dixon_coles import DixonColes
from zucai.report.render import load_batch
from zucai.report.sfc import build_sfc_report
from zucai.scoreboard.command import run as score_archive
from zucai.sfc_reports import publish_reports, read_reports


def test_full_cloud_run_keeps_unknown_sfc_clocks_out_of_formal_jc_selection(
    scheduled_archive, tmp_path, monkeypatch
):
    original, params = scheduled_archive
    archive = tmp_path / "with-unknown-sfc"
    shutil.copytree(original, archive)
    database = tmp_path / "unknown-sfc.db"
    restore_feeds(archive, database)
    snapshot = []
    for seq in range(1, 15):
        row = {
            "seq": seq,
            "fixture_id": str(900000 + seq),
            "home": f"未核实主队{seq}",
            "away": f"未核实客队{seq}",
            "league": "亚冠精英",
            "kickoff_basis": "placeholder",
            "match_id": None,
            "matched_identity": None,
            "mapping": "unmatched",
            "reason": "unmatched",
            "source_ended": False,
            "mapping_evidence": {},
        }
        if seq % 2:
            row.update(kickoff_utc=None, source_kickoff_utc=None)
        snapshot.append(row)
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add(
            SfcIssue(
                issue_no="26175",
                sale_end_utc=(NOW + timedelta(hours=12)).isoformat(),
                observed_utc=(NOW - timedelta(minutes=1)).isoformat(),
                source_url="https://trade.500.com/sfc/",
                raw_sha256="a" * 64,
                date_basis="source",
                snapshot=snapshot,
            )
        )
    engine.dispose()
    export_feeds(database, archive, date(2026, 11, 2), "unknown-clock-seed")
    source_state = (archive / "state/sfc/26175.json").read_bytes()
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    control = cloud_predict.run(original, params, "clock-check")
    result = cloud_predict.run(archive, params, "clock-check")

    coverage = read_coverage(archive, result)
    rows = coverage["sfc"]["26175"]
    assert len(rows) == 14
    assert all(row["baseline"] is not None for row in rows)
    assert all(row["kickoff_utc"] is None and row["identity"] is None for row in rows)
    assert all(not row["formal"] for row in rows)
    assert result["sfc_extra_dates"] == control["sfc_extra_dates"] == []
    assert result["jc_extra_dates"] == control["jc_extra_dates"]
    assert set(result["forecasts"]) == set(control["forecasts"])
    assert (archive / "state/sfc/26175.json").read_bytes() == source_state

    trained = result["leagues"]["英超"]
    old_model = DixonColes.load(original / control["leagues"]["英超"]["model_path"])
    new_model = DixonColes.load(archive / trained["model_path"])
    assert new_model.engine.get_params() == old_model.engine.get_params()
    assert new_model.training_rows == old_model.training_rows
    assert new_model.sources == old_model.sources
    for day, entry in result["forecasts"].items():
        batch = load_batch(archive / entry["path"] / "forecast.json")
        previous = load_batch(original / control["forecasts"][day]["path"] / "forecast.json")
        assert [row["match_id"] for row in batch["predictions"]] == [
            row["match_id"] for row in previous["predictions"]
        ]
        for current, old in zip(batch["predictions"], previous["predictions"], strict=True):
            for field in ("status", "reason", "model_probabilities", "market", "sfc_only"):
                assert current.get(field) == old.get(field)
        # Adding issue state changes only archive/model provenance hashes in the
        # rendered JC outputs; the remaining CSV and Markdown bytes are identical.
        for filename in ("report.csv", "report.md"):
            current = (archive / entry["path"] / filename).read_bytes()
            old = (original / control["forecasts"][day]["path"] / filename).read_bytes()
            for current_hash, old_hash in (
                (result["database_sha256"], control["database_sha256"]),
                (trained["sha256"], control["leagues"]["英超"]["sha256"]),
            ):
                current = current.replace(current_hash.encode(), b"<same-provenance-field>")
                old = old.replace(old_hash.encode(), b"<same-provenance-field>")
            assert current == old

    # The real SFC reporting entry point also leaves all unknown fixtures unselected.
    day = min(result["forecasts"])
    path = archive / result["forecasts"][day]["path"] / "forecast.json"
    batch = load_batch(path)
    engine = get_engine(database)
    with session_scope(engine) as session:
        issue = session.get(SfcIssue, "26175")
        report = build_sfc_report(
            session,
            issue,
            batch,
            forecast_sha256=digest(path),
            generated=NOW,
            allow_missing=True,
        )
        assert all(
            row["probabilities"] is None and row["selection"] == list("hda")
            for row in report["rows"]
        )
        assert issue.snapshot == snapshot
    engine.dispose()

    # Follow the production chain through SFC report freezing, a local Git receipt,
    # scoreboard inputs and the complete daily digest, not just the coverage builder.
    for root in (original, archive):
        confirm_fixture(root, (NOW + timedelta(seconds=30)).isoformat())
    assert publish_reports(archive, now=NOW + timedelta(seconds=45)) == ["26175"]
    frozen = read_reports(archive, include_unconfirmed=True)
    assert frozen and len(frozen[0][1]["rows"]) == 14
    assert all(row["probabilities"] is None for row in frozen[0][1]["rows"])
    confirm_report(archive, (NOW + timedelta(minutes=1)).isoformat())
    for root in (original, archive):
        score_archive(root, as_of=NOW + timedelta(minutes=2))
    output = generate(
        archive,
        tmp_path / "daily-unknown",
        now=NOW + timedelta(minutes=3),
        run_id="clock-check",
    ).read_text()
    assert "14 场 26175 期：正式预测 0/14，基准 14/14" in output
    detail = output.split("## 预测覆盖明细", 1)[1].split("\n## ", 1)[0]
    unknown_rows = [line for line in detail.splitlines() if "未核实主队" in line]
    assert len(unknown_rows) == 14
    assert all("开球时间待核" in line and "基准（无球队信息）" in line for line in unknown_rows)
    assert (archive / "state/sfc/26175.json").read_bytes() == source_state
