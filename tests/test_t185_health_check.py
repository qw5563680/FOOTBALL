"""Exercise the offline T185 entry point against small, deliberately imperfect archives."""

import hashlib
import json
import logging
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from test_injuries_storage import document, ingest
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _seal
from test_t142_history import _event, _fixture, _observation
from test_t147_goal_pricing_daily import BATCH
from test_t147_goal_pricing_daily import daily_database as daily_database
from test_t147_goal_pricing_daily import technical_case as technical_case
from test_t164_players import _lineup, _past_players
from test_train_output_t16 import training_db as training_db
from zucai import identity_splits
from zucai.db import get_engine
from zucai.identity_inventory import split_counts
from zucai.injuries_storage import AUDIT_NAME
from zucai.models import Match, MatchLineup, MatchStat, Result, Team
from zucai.predict.base import utc
from zucai.predict.goal_pricing import health_check, t164_context
from zucai.predict.goal_pricing.health_report import changes
from zucai.stats_audit import write_audit
from zucai.stats_link_gaps import LINK_AUDIT

PARAMETERS = Path(__file__).parents[1] / "data/model/goal_pricing_t164-pre.json"


def _run(db, tmp_path, *, batch=BATCH, paths=False, expected=0):
    folder = tmp_path / "batch"
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "forecast.json").write_text(json.dumps(batch), encoding="utf-8")
    args = [
        "--database",
        str(db),
        "--batch",
        str(folder),
        "--parameters",
        str(PARAMETERS),
        "--out",
        str(tmp_path),
    ]
    original = hashlib.sha256(db.read_bytes()).hexdigest()
    assert health_check.main(args + (["--paths"] if paths else [])) == expected
    assert hashlib.sha256(db.read_bytes()).hexdigest() == original
    doc = json.loads((tmp_path / "health.json").read_bytes())
    assert doc["database_sha256"] == original
    assert ("红线违规" in (tmp_path / "health.md").read_text(encoding="utf-8")) == bool(expected)
    return doc


def test_archive_counts_and_stable_output(injury_database, tmp_path, capsys):
    db = injury_database
    _past_players(db)
    _lineup(db, "2024-08-20T15:00:00Z", fixture="103", away_team=3, away=range(31, 42))
    data = document()
    data["response"][0]["fixture"]["id"] = 5000
    ingest(db, data=data)
    _seal(db)
    # The earlier roster is in the database, but its receipt is outside the sealed archive.
    audit = db.parent / "state/audit" / AUDIT_NAME
    before = audit.read_bytes()
    raw = document()
    raw["response"] = raw["response"][:1]
    raw["results"] = 1
    raw["response"][0]["fixture"] = {"id": 103, "date": "2024-08-20T12:00:00Z"}
    ingest(db, data=raw, captured="2024-08-20T10:00:00Z")
    audit.write_bytes(before)
    engine = get_engine(db)
    with Session(engine) as session, session.begin():
        session.add_all(
            [
                Team(id=11, name="apif:team:88"),
                Team(id=12, name="对手"),
                Team(id=13, name="正式名", aliases=["apif:英超:team:88"]),
            ]
        )
        session.flush()
        for i, (name, when) in enumerate(
            (("José Mourinho", "2024-08-01"), ("J. Mourinho", "2024-08-04"))
        ):
            match = _fixture(session, f"fd:extra{i}", kickoff=utc(when + "T12:00Z"), league="英超")
            session.add(
                MatchLineup(
                    **_observation(match, "team", "home", 3),
                    endpoint="lineups",
                    role="team",
                    captured_before_kickoff=False,
                    raw_value={},
                    value={"coach": {"id": 100 + i, "name": name}},
                )
            )
        # A revision must not introduce a second coach change for this team and match.
        session.add(
            MatchLineup(
                **_observation(match, "team", "home", 4, version=2),
                endpoint="lineups",
                role="team",
                captured_before_kickoff=False,
                raw_value={},
                value={"coach": {"id": 101, "name": "J. Mourinho"}},
            )
        )
        _event(session, match, 1, "home", 3, "Goal", "Normal Goal", 43)
        older = session.get(Match, "fd:older")
        options = _observation(older, "shots", "home", 3, basis="backfilled")
        options.update(provider_fixture_id="103", team_id=1)
        session.add(
            MatchStat(
                **options,
                endpoint="statistics",
                stat_key="shots",
                value=11,
                raw_value=11,
                unit="count",
            )
        )
        bad = _observation(match, "shots", "home", 3)
        bad["team_id"] = 13
        session.add(
            MatchStat(
                **bad, endpoint="statistics", stat_key="shots", value=7, raw_value=7, unit="count"
            )
        )
        session.add(
            MatchStat(
                **_observation(match, "passes", "away", 3),
                endpoint="statistics",
                stat_key="passes",
                value=4,
                raw_value=4,
                unit="count",
            )
        )
        # Published after the cutoff, despite a pre-cutoff capture.
        late = _observation(match, "red_cards", "home", 3, provider="fd")
        late["available_utc"] = "2024-09-15T10:00:00Z"
        session.add(
            MatchStat(
                **late, endpoint="csv", stat_key="red_cards", value=2, raw_value=2, unit="count"
            )
        )
        # Same pair and UTC day, but not strictly identical clocks. This stays
        # visible even with an exact-kickoff deduplicator in the model.
        duplicate = _fixture(session, "jc:dup", kickoff=utc("2024-09-02T12:00:01Z"), league="英超")
        duplicate.home_team_id = 4
        duplicate.away_team_id = 2
        # Known after the cutoff. More than a week would count from the next Monday.
        _fixture(
            session,
            "fd:future",
            kickoff=utc("2024-09-06T12:00Z"),
            available=utc("2024-09-12T00:00Z"),
        ).home_team_id = 3
        session.add(
            Result(
                match_id="fd:awayprev",
                home_goals=2,
                away_goals=1,
                available_utc="2024-09-02T15:00Z",
                available_source="captured",
            )
        )
    engine.dispose()
    write_audit(
        db.parent / LINK_AUDIT,
        [
            dict(
                provider_fixture_id=code,
                endpoint="fixtures",
                league="英超",
                outcome="rejected",
                reason=reason,
                captured_utc="2024-09-09T10:00:00Z",
            )
            for code, reason in [("900", "候选不全"), ("900", "身份临时"), ("100", "身份临时")]
        ],
    )
    batch = dict(
        batch_id="offline", as_of_utc="2024-09-10T11:00Z", predictions=[{"match_id": "fd:target"}]
    )
    doc = _run(db, tmp_path, batch=batch)
    archived = doc["archive"]
    counts = archived["years"]["2024"]
    assert (counts["lineup"], counts["pregame"], counts["postgame"]) == (1, 0, 1)
    assert archived["coaches"]["records"] == 2
    assert archived["coaches"]["same_name_id_pairs"] == 1
    assert archived["coaches"]["same_name_transitions"] == 1
    assert archived["links"]["unresolved"]["by_reason"] == {"身份临时": 1}
    assert archived["links"]["since_registered"]["temporary_by_league"] == {"英超": 1}
    counts = split_counts(db)
    assert archived["teams"]["split"] == counts["identities"] == 1
    assert archived["teams"]["approved_pending"] == counts["approved_pending"]
    assert archived["teams"]["matches"] == 2
    assert archived["teams"]["technical"] == 1
    assert archived["teams"]["any_detail"] == 2
    assert archived["teams"]["unverified"] == {"total": 0, "by_league": {}}
    assert archived["incorrect_teams"]["match_stats"] == 1
    assert archived["unlinked_injuries"]["matches"] == 1
    assert doc["duplicates"]["same_order"]["count"] == 1
    assert doc["training"]["absence_reasons"]["home"]["capture_receipt_missing"] == 3
    assert doc["training"]["unlinked"]["2024"]["absence.no_match"] == 1
    assert doc["training"]["linked_drops"]["2024"]["absence.no_usable_input"] == 1
    assert doc["reconciliation"]["goals"] == {"checked": 1, "different": 1}
    # No blocked shots on record here, so the team total cannot be compared with the players.
    assert not {"shots", "unblocked_shots"} & doc["reconciliation"].keys()
    assert doc["red_lines"]["monday_backfills"]["stats"] == 1
    assert doc["target_counts"]["2024"]["players"] == 1
    assert doc["training"]["years"]["2024"]["players"] == 1
    assert doc["features"]["2024"]["team.red_cards"]["state"] == "empty"
    assert doc["features"]["2024"]["team.red_cards"]["missing_fraction"] == 1.0
    assert doc["features"]["2024"]["lineup.official"]["state"] == "constant"
    assert doc["red_lines"]["latest_utc"]["results"] == "2024-09-02T15:00:01+00:00"
    assert doc["red_lines"]["violations"] == 0
    assert doc["training_matches"] == 6
    assert len(doc["targets"]) == 2
    report = (tmp_path / "health.md").read_text(encoding="utf-8")
    assert "主队伤停·缺少整页采集凭证 3" in report
    assert "伤停·没有挂接比赛 1" in report
    assert "伤停·没有可用输入 1" in report
    assert "capture_receipt_missing" not in report
    assert "| 2024 | 训练场数 | — | — | 6 | — |" in report
    # Compare every numeric leaf from a real CLI output, including each feature family.
    all_counts = changes({"schema_version": 1}, doc).replace("fd:target", "")
    assert not any(char.isascii() and char.isalpha() for char in all_counts)
    second = _run(db, tmp_path / "repeat", batch=batch)
    for snapshot in doc, second:
        snapshot.pop("resources")
    assert json.dumps(doc) == json.dumps(second)
    assert (tmp_path / "health.json").read_bytes() == (
        json.dumps(
            json.loads((tmp_path / "health.json").read_bytes()),
            sort_keys=True,
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    ).encode()
    assert health_check.main(["--compare", str(tmp_path), str(tmp_path / "repeat")]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 2
    second["training_matches"] += 1
    diff = changes(doc, second)
    assert len(diff.splitlines()) == 3 and "训练场数 | 6 | 7" in diff


def test_health_and_proposal_commands_count_alias_only_owner_once(
    daily_database, tmp_path, monkeypatch, capsys
):
    engine = get_engine(daily_database)
    with Session(engine) as session, session.begin():
        session.add_all(
            [
                Team(id=11, name="apif:team:95911"),
                Team(id=12, name="apif:team:95912"),
                Team(id=13, name="正式甲", aliases=["apif:荷甲:team:95911"]),
                Team(id=14, name="正式乙"),
                Team(id=15, name="apif:team:95913"),  # No stored fixture.
                Team(id=16, name="正式丙"),
            ]
        )
        session.flush()
        _fixture(session, "apif:859011", kickoff=utc("2024-08-01T12:00Z"), league="荷兰杯")
    engine.dispose()
    aliases = tmp_path / "aliases.json"
    monkeypatch.setattr("zucai.identity_inventory.ALIASES", aliases)
    entries = {"95911": dict(canonical="正式甲", status="auto_verified")}
    aliases.write_text(json.dumps({"荷甲": entries}))
    before = _run(daily_database, tmp_path / "direct")
    assert before["archive"]["teams"]["split"] == 1
    entries["95912"] = dict(canonical="正式乙", status="auto_verified")
    entries["95913"] = dict(canonical="正式丙", status="auto_verified")
    aliases.write_text(json.dumps({"荷甲": entries}))
    after = _run(daily_database, tmp_path / "mapped")
    identity_splits.main(
        [
            "--database",
            str(daily_database),
            "--as-of",
            BATCH["as_of_utc"],
            "--aliases",
            str(aliases),
            "--out",
            str(tmp_path / "plan"),
        ]
    )
    plan = json.loads((tmp_path / "plan/proposals.json").read_bytes())
    progress = split_counts(daily_database, aliases_path=aliases)
    teams = after["archive"]["teams"]
    assert teams["split"] == plan["split"] == progress["identities"] == 2
    assert teams["approved_pending"] == plan["approved_pending"] == 0
    assert progress["approved_pending"] == 0
    for key in ("automatic_pending", "review"):
        assert teams[key] == plan[key] == progress[key]
    assert teams["split_matches"] == progress["matches"]
    assert teams["matches"] == plan["totals"]["all"]["matches"] == progress["matches"] == 1
    assert plan["totals"]["all"]["row_sum"] == 2
    report = (tmp_path / "mapped/health.md").read_text(encoding="utf-8")
    assert "重号 2 个" in report and "本赛事有批准仍有未排除存量的编号 0 个" in report
    assert before["database_sha256"] == after["database_sha256"]
    assert changes(before, after).splitlines()[2:] == [
        "| 库内 / 球队 / 球队反查 / 未并组 / 分类 / 要人看 | 1 | 2 |",
        "| 库内 / 球队 / 球队反查 / 未并组 / 要人看的原因 / 轮次不知道 | 1 | 2 |",
        "| 库内 / 球队 / 球队反查 / 未并组 / 合计 | 1 | 2 |",
        "| 库内 / 球队 / 要人看 / 轮次不知道 / 组数 | 1 | 2 |",
        "| 库内 / 球队 / 要人看 / 轮次不知道 / 编号数 | 1 | 2 |",
        "| 库内 / 球队 / 重号球队数 | 1 | 2 |",
    ]
    with capsys.disabled():
        log = logging.Logger("t186.health")
        log.addHandler(logging.StreamHandler())
        log.info(
            "T186 db_sha256=%s split=1->2 unique_matches=1 row_sum=2 approved_pending=0",
            after["database_sha256"],
        )


def test_compare_chinese_labels_for_counts_reasons_and_features(tmp_path, capsys):
    before = {
        "schema_version": 1,
        "training_matches": 5,
        "archive": {"unlinked_injuries": {"matches": 2, "rows": 7}},
        "resources": {"peak_bytes": 123},
    }
    after = {
        "schema_version": 1,
        "training_matches": 6,
        "archive": {
            "unlinked_injuries": {"matches": 1, "rows": 7, "by_league": {"英超": {"matches": 1}}},
            "links": {"since_registered": {"temporary_by_league": {"英超": 2}}},
            "teams": {"by_year": {"2024": {"matches": 4}}},
            "years": {"2024": {"stats_linked": 2}},
        },
        "training": {
            "years": {"2024": {"matches": 6}},
            "absence_reasons": {"home": {"capture_receipt_missing": 3}},
            "linked_drops": {"2024": {"absence.no_usable_input": 1}},
        },
        "features": {"2024": {"player.shots_on_target": {"missing": 3}}},
        "target_counts": {"2024": {"next_match_missing": 1}},
        "targets": [{"match_id": "jc:123", "side": "away", "absence": {"count": 2}}],
        "paths": {"matches": [{"match_id": "jc:123", "max_difference": 0.01}]},
    }
    for name, data in (("before", before), ("after", after)):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "health.json").write_text(json.dumps(data), encoding="utf-8")
    assert health_check.main(["--compare", str(tmp_path / "before"), str(tmp_path / "after")]) == 0
    table = capsys.readouterr().out
    assert "| 库内 / 伤停未挂接 / 场数 | 2 | 1 |" in table
    assert "| 训练场数 | 5 | 6 |" in table
    assert "| 训练 / 年份 / 2024 / 训练场数 | — | 6 |" in table
    assert "按赛事 / 英超 / 场数" in table
    assert "按年份 / 2024 / 场数" in table
    assert "最后一条拒绝但后来已登记 / 身份临时按赛事 / 英超" in table
    assert "伤停原因 / 主队 / 缺少整页采集凭证" in table
    assert "挂接后未单独进入训练 / 2024 / 伤停·没有可用输入" in table
    assert "球员·射正 / 空值数" in table
    assert "技术统计（已挂接）" in table and "下一场（缺失）" in table
    assert "jc:123 / 客队 / 伤停 / 缺阵人数" in table
    assert "逐场 / jc:123 / 概率最大差" in table
    assert not any(char.isascii() and char.isalpha() for char in table.replace("jc:123", ""))
    assert len(table.splitlines()) == 15


@pytest.mark.parametrize("violation", ["market", "future", "target"])
def test_red_lines_force_failure(daily_database, tmp_path, monkeypatch, violation):
    original = t164_context.full_history

    def read(*args, **kwargs):
        rows = original(*args, **kwargs)
        if violation == "market":
            with Session(health_check._read_session(daily_database)) as session:
                session.execute(text("SELECT price FROM odds LIMIT 1")).all()
        elif violation == "future":
            rows[0]["technical_available_utc"] = utc("2030-01-01T00:00Z")
        return rows

    targets = t164_context.full_targets

    def modified(*args, **kwargs):
        rows = targets(*args, **kwargs)
        if violation == "target":
            rows[0]["home_absence"].update(listed=True, captured_utc="2030-01-01T00:00Z")
        return rows

    monkeypatch.setattr(t164_context, "full_history", read)
    monkeypatch.setattr(t164_context, "full_targets", modified)
    doc = _run(daily_database, tmp_path, expected=1)
    audit = doc["red_lines"]
    assert audit["violations"] == 1
    if violation == "market":
        assert audit["market_fields"] == ["odds.price"]
    elif violation == "future":
        assert audit["after_cutoff"] == {"technical": 1}
    else:
        assert audit["target_after_cutoff"] == {"absence": 1}


def test_compare_daily_and_replay(daily_database, tmp_path):
    doc = _run(daily_database, tmp_path, paths=True)
    assert doc["paths"]["matches"]
    assert doc["paths"]["over_tolerance"] == 0
    assert doc["excluded"]["jc:missing"] == "missing_identity"
    assert all(row["max_difference"] <= 1e-9 for row in doc["paths"]["matches"])


def test_paths_attributes_probability_difference_to_inputs(daily_database, tmp_path, monkeypatch):
    daily = health_check.t164_daily._rows

    def altered(*args, **kwargs):
        original, rows = daily(*args, **kwargs)
        target = next(r for r in rows if r["status"] == "predicted")
        pool = next(v for v in target["probabilities"].values() if v)
        pool[next(iter(pool))] += 0.01
        target["t164_inputs"]["form"]["home"]["league"] = "different"
        return original, rows

    monkeypatch.setattr(health_check.t164_daily, "_rows", altered)
    doc = _run(daily_database, tmp_path, paths=True)
    altered = [r for r in doc["paths"]["matches"] if r["max_difference"] > 1e-9]
    assert doc["paths"]["over_tolerance"] == len(altered) == 1
    assert "form.home.league" in altered[0]["different_fields"]
    assert altered[0]["max_difference"] == pytest.approx(0.01)
