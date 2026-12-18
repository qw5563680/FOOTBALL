"""Compare the digest with the API roster and expected goals frozen by the formal worker."""

import json
from copy import deepcopy
from datetime import timedelta

import pytest

from sfc_publication_support import prepare_remote
from test_cloud_predict import NOW
from test_cloud_predict import scheduled_archive as scheduled_archive
from test_stats_rows import LocalRelease
from test_t112_digest_absences import (
    BATCH,
    DIRECTORY,
    GENERATED,
    MATCH,
    MATCH_ID,
    PUBLISHED,
    RUN,
    _freeze,
    _reader,
    _web,
)
from test_t112_digest_absences import NOW as DIGEST_NOW
from test_t147_goal_pricing_publication import _add_release_technical_rows
from test_t148_goal_pricing_publication import LISTED_TARGET, UNLISTED_TARGET, _seed_rosters
from test_t149_formal_execution import _confirm
from zucai import cloud_predict, daily_digest
from zucai.absences import make_apif_document, record_formal_usage, validate_apif_document
from zucai.digest_absences import section
from zucai.forecast_archive import verify_forecasts
from zucai.frozen_models import load_frozen_batch


@pytest.mark.parametrize("version", ["t148-v1", "t142-v1"])
def test_formal_worker_freezes_actual_roster_usage_and_digest_reads_it(
    scheduled_archive,
    tmp_path,
    monkeypatch,
    version,
):
    archive, params = scheduled_archive
    _seed_rosters(tmp_path / "seed.db", tmp_path)
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    prepare_remote(archive, (NOW - timedelta(minutes=1)).isoformat())
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    worker = cloud_predict._goal_worker

    def clocked_worker(directory, request, timeout):
        return worker(directory, dict(request, generated_utc=NOW.isoformat()), timeout)

    monkeypatch.setattr(cloud_predict, "_goal_worker", clocked_worker)
    run_id = "151-injuries"
    run = cloud_predict.run(
        archive,
        params,
        run_id,
        production_state=tmp_path / "production-state",
        technical_cache=release.root,
        formal_model=f"goal-pricing:{version}",
    )
    assert run["formal_model"] == "goal-pricing" and run["formal_model_version"] == version
    published = NOW + timedelta(seconds=2)
    _confirm(archive, published)
    manifest = verify_forecasts(archive, require_goal_pricing_receipts=True)
    report = daily_digest.generate(
        archive, tmp_path / "digest", run_id=run_id, now=published + timedelta(seconds=1)
    ).read_text()
    injury_table = report.split("## 赛前缺阵一览\n", 1)[1].split("\n## ", 1)[0]
    assert "正式模型不读伤停" not in injury_table
    targets = set()
    for entry in manifest["runs"][run_id]["forecasts"].values():
        batch = load_frozen_batch(archive, entry)
        document = json.loads((archive / entry["absences_path"]).read_bytes())
        assert document["schema_version"] == 1
        assert (
            entry["absences_publication_evidence"]["commit"]
            == entry["publication_evidence"]["commit"]
        )
        baseline = json.loads((archive / entry["goal_pricing_path"]).read_bytes())
        for row in batch["predictions"]:
            key = row["match_id"]
            roster = document["matches"][key]
            assert roster["model_used"] is (version == "t148-v1" and key == LISTED_TARGET)
            if key not in {LISTED_TARGET, UNLISTED_TARGET}:
                continue
            targets.add(key)
            line = next(
                line
                for line in injury_table.splitlines()
                if f"{row['home']} VS {row['away']}" in line
            )
            if version == "t142-v1":
                assert "未计入（这个版本不带伤停）" in line
            elif key == UNLISTED_TARGET:
                assert "没查到名单，未调整" in line
            else:
                old = next(item for item in baseline["predictions"] if item["match_id"] == key)
                changes = []
                for side in ("home", "away"):
                    before = old[f"expected_{side}_goals"]
                    after = row["team_strengths"][f"{side}_expected_goals"]
                    assert after - before == row["absences"][side]["expected_goals_delta"]
                    changes.append(f"{before:.2f}→{after:.2f}")
                assert "按人数计入（不分主力替补，存疑的不算）" in line
                assert f"主队预期进球 {changes[0]}（" in line and f"客队 {changes[1]}（" in line
                for side, label in (("home", "主队"), ("away", "客队")):
                    n = roster[side]["missing_n"]
                    expected = (
                        f"{label}缺 {n} 人" if n is not None else f"{label}没查到名单（不调整）"
                    )
                    assert expected in line
    assert injury_table.count("读法：现在的正式版本只数") == (version == "t148-v1")
    assert targets == {LISTED_TARGET, UNLISTED_TARGET}


@pytest.mark.parametrize("version", ["t148-v1", "t164-pre"])
def test_web_late_and_pre_t151_rosters_follow_the_original_frozen_inputs(tmp_path, version):
    formal = {"formal_model": "goal-pricing", "formal_model_version": version}
    match = dict(
        MATCH,
        model_name="goal-pricing",
        model_version=version,
        status="predicted",
        team_strengths={"home_expected_goals": 1.25, "away_expected_goals": 0.875},
        absences={
            "reason": None,
            "home": {
                "missing_n": 1,
                "source": "captured",
                "captured_utc": _reader()["page"]["collected_utc"],
                "expected_goals_delta": -0.25,
            },
            "away": {"missing_n": None, "expected_goals_delta": 0.125},
        },
    )
    batch = dict(BATCH, **formal, generated_utc=GENERATED, predictions=[match])
    apif_path = DIRECTORY + "/absences.json"
    parent_path = match["forecast_path"]
    document = make_apif_document(batch, RUN, {MATCH_ID: _reader()}, generated_utc=GENERATED)
    # The pre-T151 boolean alone could never establish that a roster had been used.
    assert document["matches"][MATCH_ID]["model_used"] is False
    entry = {"path": DIRECTORY, "absences_path": apif_path}
    manifest = {"runs": {RUN: {**formal, "forecasts": {"2026-12-02": entry}}}, "files": {}}
    manifest["files"][apif_path] = _freeze(tmp_path, apif_path, document)
    original = {"published_utc": PUBLISHED, "commit": "a" * 40}
    pubs = {parent_path: original, apif_path: original}

    def render():
        lines, _ = section(
            tmp_path,
            DIGEST_NOW,
            manifest=manifest,
            publications=pubs,
            latest={MATCH_ID: match},
            batches=[("2026-12-02", parent_path, batch)],
            planned_days=["2026-12-02"],
            web_enabled_at="2026-12-02T02:00:00+00:00",
        )
        return "\n".join(lines)

    assert (
        "按人数计入（不分主力替补，存疑的不算）：主队缺 1 人、客队没查到名单（不调整）；"
        "主队预期进球 1.50→1.25（−16.7%），客队 0.75→0.88（+16.7%）"
    ) in render()
    assert render().count("新模型换上以后改成看缺的是谁。") == 1
    pubs[apif_path] = dict(original, commit="b" * 40)
    assert "未计入（这份接口名单未用于本场正式预测）" in render()
    web_path = "web_research/facts/2026-12-02/jc-12/16-1.json"
    _freeze(tmp_path, web_path, _web())
    del pubs[apif_path]
    assert "未计入（联网名单还没过对照门槛）" in render()

    # A later page or another formal version cannot claim a T148 count/capture match.
    claimed = deepcopy(document)
    claimed["matches"][MATCH_ID]["model_used"] = True
    validate_apif_document(claimed, batch, RUN)
    for header in (
        {"formal_model": "dixon-coles", "formal_model_version": None},
        {**formal, "formal_model_version": "t142-v1"},
    ):
        with pytest.raises(ValueError):
            validate_apif_document(claimed, dict(batch, **header), RUN)
    match["absences"]["home"]["captured_utc"] = batch["as_of_utc"]
    with pytest.raises(ValueError):
        validate_apif_document(claimed, batch, RUN)


def test_listed_zero_and_excluded_match_are_distinct():
    features = _reader()
    features["sides"]["home"]["records"][0]["injury_type"] = "Questionable"
    features["home"] = {"missing_n": {"value": 0}, "questionable_n": {"value": 1}}
    document = make_apif_document(BATCH, RUN, {MATCH_ID: features}, generated_utc=GENERATED)
    match = dict(
        MATCH,
        model_name="goal-pricing",
        model_version="t148-v1",
        status="predicted",
        absences={
            "reason": None,
            "home": {
                "missing_n": 0,
                "source": "captured",
                "captured_utc": features["page"]["collected_utc"],
            },
            "away": {"missing_n": None},
        },
    )
    batch = dict(
        BATCH, formal_model="goal-pricing", formal_model_version="t148-v1", predictions=[match]
    )
    assert record_formal_usage(document, batch)["matches"][MATCH_ID]["model_used"] is True
    match["status"] = "excluded"
    assert record_formal_usage(document, batch)["matches"][MATCH_ID]["model_used"] is False


@pytest.mark.parametrize(
    ("version", "mode", "prefix"),
    [
        ("t148-v1", "count", "按人数计入（不分主力替补，存疑的不算）"),
        ("t164-pre", "count", "按人数计入（不分主力替补，存疑的不算）"),
        ("t164-pre", "weighted", "按缺阵球员的分量计入（看主力）"),
        ("t164-pre", "lineup", "按缺阵球员的分量计入（看主力，含赛前公布的首发）"),
    ],
)
def test_digest_uses_each_frozen_parameter_choice_and_unrounded_delta(
    tmp_path, version, mode, prefix
):
    from zucai.predict.goal_pricing.version_parameters import read_version_parameters

    formal = {"formal_model": "goal-pricing", "formal_model_version": version}
    collected = _reader()["page"]["collected_utc"]

    def side(n, change):
        return dict(
            missing_n=n, source="captured", captured_utc=collected, expected_goals_delta=change
        )

    key = "jc:2043538"
    match = dict(
        MATCH,
        match_id=key,
        model_name="goal-pricing",
        model_version=version,
        status="predicted",
        team_strengths=dict(
            home_expected_goals=4.006193806591093, away_expected_goals=0.9000280089502509
        ),
        absences=dict(
            reason=None, home=side(8, 0.021456473971065648), away=side(10, -0.0005862409825505566)
        ),
    )
    if mode != "count":
        match["t164_inputs"] = {
            "personnel": {
                side: {
                    "absence_players": [
                        {
                            "player_id": i,
                            "minutes_share": 0 if i in (5, 6) else i / 10,
                            "strength_basis": "no_observed_minutes_share"
                            if i in (5, 6)
                            else "measured",
                        }
                        for i in range(1, n + 1)
                    ]
                }
                for side, n in (("home", 8), ("away", 10))
            }
        }
        match["t164_fit"] = {
            "personnel": {"weighted_own_attack": 0.25, "weighted_other_defense": 0.0}
        }
    batch = dict(BATCH, **formal, generated_utc=GENERATED, predictions=[match])
    features = _reader(8)
    features["away"] = dict(missing_n={"value": 10}, questionable_n={"value": 0})
    features["sides"]["away"] = _reader(10)["sides"]["home"]
    for team, values in features["sides"].items():
        for player in values["records"]:
            player.update(match_id=key, side=team, player_name=f"{team}-{player['player_id']}")
    doc = make_apif_document(batch, RUN, {key: features}, generated_utc=GENERATED)
    roster = DIRECTORY + "/absences.json"
    entry = {"path": DIRECTORY, "absences_path": roster}
    files = {roster: _freeze(tmp_path, roster, doc)}
    if version == "t164-pre":
        params = read_version_parameters(version).document
        params["selected_configuration"]["personnel_mode"] = mode
        attachment = DIRECTORY + "/goal_pricing.json"
        entry["goal_pricing_path"] = attachment
        files[attachment] = _freeze(
            tmp_path, attachment, dict(model_version=version, version_parameters=params)
        )
    manifest = {"runs": {RUN: {**formal, "forecasts": {"2026-12-02": entry}}}, "files": files}
    receipt = {"published_utc": PUBLISHED, "commit": "a" * 40}
    path = match["forecast_path"]
    lines, _ = section(
        tmp_path,
        DIGEST_NOW,
        manifest=manifest,
        publications={roster: receipt, path: receipt},
        latest={key: match},
        batches=[("2026-12-02", path, batch)],
        planned_days=["2026-12-02"],
    )
    row = next(line for line in lines if "周三001" in line)
    expected = "主队缺 8 人、客队缺 10 人"
    reading = (
        "读法：现在的正式版本只数确定缺阵的人数（一侧最多按 10 人），不看缺的是谁、是不是主力；"
        "两边都缺得多会相互抵消。新模型换上以后改成看缺的是谁。"
    )
    if mode != "count":
        expected = (
            "主队缺 8 人，平时出场最多的是 home-8（80%）、home-7（70%）、home-4（40%），"
            "另有 2 人没有出场记录，按 0 算；"
            "客队缺 10 人，平时出场最多的是 away-10（100%）、away-9（90%）、away-8（80%），"
            "另有 2 人没有出场记录，按 0 算"
        )
        reading = (
            "读法：正式版本看缺的是不是主力——平时出场越多、球员数据越好的人缺阵，扣得越多；"
            "存疑的不算，没有出场记录的人按 0 算。扣多少的力度是拿历史比赛学的；"
            "历史上没有赛前名单，没法回头验证它比数人数更准，起了多大作用看每周成绩单「伤停起了多大作用」那一行。"
        )
    assert row.split(" | ")[-1].removesuffix(" |") == (
        f"{prefix}：{expected}；主队预期进球 3.98→4.01（+0.5%），客队 0.90→0.90（−0.1%）"
    )
    assert [line for line in lines if line.startswith("读法：")] == [reading]


def test_frozen_players_use_numeric_ties_unlisted_side_and_zero_strength():
    from zucai.digest_absences import _model_note
    from zucai.formal_model import FormalModel

    roster = make_apif_document(BATCH, RUN, {MATCH_ID: _reader(2)}, generated_utc=GENERATED)[
        "matches"
    ][MATCH_ID]
    stamp = roster["page"]["collected_utc"]
    details = []
    for record, pid, name in zip(
        roster["home"]["records"], ("10", "2"), ("Kane", "Musiala"), strict=True
    ):
        record.update(player_id=pid, player_name=name)
        details.append(dict(player_id=int(pid), minutes_share=0.885, strength_basis="measured"))
    match = dict(
        MATCH,
        status="predicted",
        model_name="goal-pricing",
        model_version="t164-pre",
        team_strengths=dict(home_expected_goals=0.0, away_expected_goals=1.0001),
        absences=dict(
            reason=None,
            home=dict(missing_n=2, source="captured", captured_utc=stamp, expected_goals_delta=0.0),
            away=dict(missing_n=None, expected_goals_delta=0.0001),
        ),
        t164_inputs={
            "personnel": {"home": {"absence_players": details}, "away": {"absence_players": None}}
        },
        t164_fit={"personnel": {"weighted_own_attack": 0, "weighted_other_defense": 0.1}},
    )

    def render():
        return _model_note(
            FormalModel("goal-pricing", "t164-pre"), match, roster, None, True, "weighted"
        )

    assert render() == (
        "按缺阵球员的分量计入（看主力）：主队缺 2 人，"
        "平时出场最多的是 Musiala（89%）、Kane（89%）；"
        "客队没查到名单（不调整）；主队预期进球 0.00→0.00（—），客队 1.00→1.00（0.0%）"
    )
    roster["home"]["records"][0]["player_name"] = None
    with pytest.raises(ValueError, match="人名"):
        render()
    roster["home"]["records"][0]["player_name"] = "Kane"
    match["t164_fit"]["personnel"]["weighted_other_defense"] = 0
    assert render() == (
        "按缺阵球员的分量计入（看主力）：这一班学到的力度是 0，缺阵没有改动预测；"
        "主队缺 2 人、客队没查到名单（不调整）"
    )


def test_count_limit_zero_baseline_and_rounded_zero():
    from zucai.digest_absences import _model_note
    from zucai.formal_model import FormalModel

    stamp = _reader()["page"]["collected_utc"]
    match = dict(
        MATCH,
        model_name="goal-pricing",
        model_version="t148-v1",
        status="predicted",
        team_strengths=dict(home_expected_goals=0.25, away_expected_goals=0.9999),
        absences={"reason": None},
    )
    roster = {"match_id": MATCH_ID, "page": {"collected_utc": stamp}}
    for side, n, delta in [("home", 12, 0.25), ("away", 0, -0.0001)]:
        match["absences"][side] = dict(
            missing_n=n, source="captured", captured_utc=stamp, expected_goals_delta=delta
        )
        roster[side] = dict(status="已列出", missing_n=n)
    formal = FormalModel("goal-pricing", "t148-v1")
    assert _model_note(formal, match, roster, None, True, "count") == (
        "按人数计入（不分主力替补，存疑的不算）：主队缺 12 人（按 10 人算）、客队缺 0 人；"
        "主队预期进球 0.00→0.25（—），客队 1.00→1.00（0.0%）"
    )
