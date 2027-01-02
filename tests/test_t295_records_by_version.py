"""Synthetic formal freezes and scores spanning two Beijing months."""

import hashlib
import json
from datetime import date

import pytest

from zucai import daily_digest, digest_views
from zucai.formal_model import DIXON_COLES, GOAL_PRICING
from zucai.scoreboard import command, markets, monthly, monthly_review, score, sfc

OLD, NEW = "t148-v1", "t164-v1"
AT = score.instant("2026-12-04T04:00:00Z")
DAYS = ("11-29", "11-30", "12-01", "12-02", "12-03")


def _history(versions, standby=False):
    runs, publications = [], {}
    for n, (day, version) in enumerate(zip(DAYS, versions, strict=True)):
        # The first t164 batch is generated after midnight Beijing, on the prior UTC date.
        stamp = "2026-12-01T17:10:00Z" if n == 3 else f"2026-{day}T00:00:00Z"
        entry = dict(path=f"forecasts/{n}", generated_utc=stamp)
        publications[f"forecasts/{n}/forecast.json"] = dict(published_utc=stamp)
        run = dict(generated_utc=stamp, forecasts={day: entry}, leagues={})
        if version:
            run.update(formal_model=GOAL_PRICING, formal_model_version=version)
        if standby and n == 4:
            run["formal_fallback_reason"] = "timeout"
        runs.append(run)
    return runs, publications


def _sample(root, versions=(None, OLD, OLD, OLD, OLD), *, standby=False):
    runs, publications = _history(versions, standby)
    periods = score.formal_model_periods(runs, publications, AT)
    scored, sidecars, issues, latest = [], [], [], {}
    for n, (run, day) in enumerate(zip(runs, DAYS, strict=True)):
        version = run.get("formal_model_version")
        context = dict(formal_model=GOAL_PRICING, formal_model_version=version) if version else {}
        hit = n != 2
        actual = "h" if hit else "d"
        probs = dict(h=0.6, d=0.3, a=0.1)
        row = dict(
            record_id=str(n),
            match_id=f"jc:{n}",
            batch_id=f"合成批次{n}",
            generated_utc=run["generated_utc"],
            kickoff_utc=f"2026-{day}T05:00:00Z",
            available_utc=f"2026-{day if n < 2 else '12-03'}T07:00:00Z",
            league="合成杯",
            home=f"主队{n}",
            away=f"客队{n}",
            p2_label="P2 实验",
            model_name=GOAL_PRICING if version else DIXON_COLES,
            model_version=version or "hash",
            model_probabilities=probs,
            actual=actual,
            home_goals=int(hit),
            away_goals=0,
            model=score._loss(probs, actual),
            uniform=score._loss(dict.fromkeys("hda", 1 / 3), actual),
            market=None,
        )
        scored.append(row)
        latest[row["match_id"]] = dict(row, **context)
        block = dict(
            model_log_loss=1.0,
            baseline_log_loss=1.2,
            model_hit=hit,
            baseline_hit=False,
            outcome_log_loss_difference=-0.1,
            top_five_hit=True,
            expected_goals=1.0,
            actual_goals=int(hit),
        )
        sidecars.append(
            dict(
                record_id=str(n),
                league=row["league"],
                kickoff_utc=row["kickoff_utc"],
                score=block,
                total_goals=block,
                half_full_time=block,
            )
        )
        issues.append(
            dict(
                issue_no=str(n),
                report_generated_utc=run["generated_utc"],
                single_hits=14 if hit else 10,
                combo_all_hit=hit,
                rows=[],
                **context,
            )
        )
    active = [row["record_id"] for row in scored]
    probability = score.summarize_formal_scores(
        scored, AT, active_keys=active, forecast_rows=[], periods=periods, runs=runs
    )
    market = markets.summarize_formal_markets(sidecars, scored, periods)
    fourteen = sfc._formal_statistics(issues, periods)
    sfc._add_multi_statistics(fourteen, root, issues, {})
    audit = dict(
        active_keys=active,
        newly_scored=0,
        excluded={},
        result_corrections=[],
        settlement_corrections=[],
        paper_skips={},
        late_batches=0,
    )
    summary = dict(
        probability=probability,
        market_scores=market,
        sfc=fourteen,
        audit=audit,
        as_of_utc=AT.isoformat(),
        accounts=command.account_statistics([], AT),
        gates=dict(simulated_profit_evidence=False),
        formal_model_periods=score.formal_model_periods(runs, publications, AT, with_times=True),
    )
    board = command.render_scoreboard(summary) + sfc.render_diagnostics(summary)
    settlement = daily_digest._settlement_sections(scored, summary, [], date(2026, 12, 3), None)
    review = digest_views.review_sections(latest, {}, {}, scored, summary, None, [], AT)
    folder = root / "scoreboard"
    folder.mkdir(parents=True)
    for name, rows in (("scored", scored), ("markets", sidecars), ("daily_picks", [])):
        (folder / f"{name}.jsonl").write_bytes(command._jsonl(rows))
    forecasts = list(latest.values())
    if NEW in versions:
        _, changes = score.formal_history(runs, publications, AT)
        current = next(key for key, period in periods.items() if period.get("current"))
        monthly.update(root, forecasts, AT, current_version=current)
        monthly_review.update(root, forecasts, AT, {}, changes=changes)
    else:
        monthly.update(root, forecasts, AT)
        monthly_review.update(root, forecasts, AT, {})
    return {
        "probability": command._json(probability),
        "market_scores": command._json(market),
        "sfc": command._json(fourteen),
        "scoreboard": board.encode(),
        "settlement": "\n".join(settlement).encode(),
        "review": "\n".join(review).encode(),
        **{
            path.relative_to(folder).as_posix(): path.read_bytes()
            for path in folder.rglob("*")
            if path.is_file() and path.suffix in {".md", ".json"}
        },
    }


def test_single_version_bytes(tmp_path):
    # Generated by _sample on main 2838b0fb. Compare actual JSON and rendered bytes,
    # including whitespace, ordering, legacy-model times and every monthly file.
    expected = {
        "probability": "427315980a6c51f6f4ca186f2ee018923d8bdcc3a2db93fff7605b9fbc151140",
        "market_scores": "2a967bacf055aeceaefbf1de424277f6c0f8381e29bdefbc887aebf5b6215650",
        "sfc": "cb2af55f3881a3e28fbac26a89f42d6c6c33c6ff135b6b6adbfe023b934e87e1",
        "scoreboard": "1b7e7fb70acbfbc15b380ef2cd8318daae95f0ae49a1de995d39cd7bc3632e1c",
        "settlement": "3431556c850040827926d6033bb297ff442a1096a9deeda9dcaff7939eaa46f5",
        "review": "709dbecd0219dd7f845366a924da9b8d66484d9b389a0c8f68d9d59be5e1a05d",
        "monthly.json": "89e5d58c542d49cc7d01782ce131574d6cf4313fccd2e883ee3fe2a401edbd5f",
        "monthly.md": "a83c01305124c562a696745c719d30198b8b61edba8fb71389f10f776c5ccbf9",
        "monthly/2026-11.md": "b779b902218814115879bbc0d39b7af9b253006fcbfa400c6f0704bde5fbce11",
        "monthly/2026-12.md": "2a24e14c019a0d79f63e65f15846d1209fa8f3a0168cbb8753be5b54b3304540",
        "monthly_review/2026-11.md": (
            "8dd2f65a326672c250ada58f5d56ec8375fa995776861da3dd0f0fbda8b0306a"
        ),
        "monthly_review/2026-12.md": (
            "fb2dc2b21a11f0ec6e846256d40765b5f5c2a7aae1180d5a974abd604b42cbb4"
        ),
        "monthly_review/index.md": (
            "10f1d4a38e034f34000c17c690549cf1434f13db20dd9e6cb7c075b4175e5b46"
        ),
    }
    actual = _sample(tmp_path)
    assert {key: hashlib.sha256(value).hexdigest() for key, value in actual.items()} == expected


def _groups(outputs, key):
    return json.loads(outputs[key])["by_formal_model"]


@pytest.mark.parametrize("standby", [False, True])
def test_switch_and_latest_standby(tmp_path, standby):
    single = _sample(tmp_path / "single")
    pages = _sample(
        tmp_path / "switch", (None, OLD, OLD, NEW, OLD if standby else NEW), standby=standby
    )
    counts = {OLD: 2 + standby, NEW: 2 - standby}
    for section in ("probability", "market_scores", "sfc"):
        before = _groups(single, section)
        after = _groups(pages, section)
        assert set(after) == {DIXON_COLES, OLD, NEW}
        assert after[DIXON_COLES] == before[DIXON_COLES]
        combined = before[GOAL_PRICING]
        if section == "probability":
            assert combined["total"]["n"] == sum(counts.values())
            for version, n in counts.items():
                assert after[version]["total"]["n"] == n
                assert {r["model_version"] for r in after[version]["league_versions"]} == {version}
        elif section == "market_scores":
            for key, total in combined["total"].items():
                assert total["n"] == 4 and total["model_accuracy"] == 0.75
                for version, n in counts.items():
                    market = after[version]["total"][key]
                    assert market["n"] == n
                    assert market["model_accuracy"] == (n - (version == OLD)) / n
        else:
            assert combined["issues"] == 4
            for version, n in counts.items():
                group = after[version]
                assert group["issues"] == n
                assert group["average_single_hits"] == (14 * n - 4 * (version == OLD)) / n
                caps = group["multi_by_max_lines"]["sfc"]
                assert caps[0]["issues"] == n and caps[0]["all_hit"] == n - (version == OLD)

    end = 3 if standby else 1
    old_title = f"上一个模型（{OLD}），11 月 30 日到 12 月 {end} 日"
    new_title = f"新模型（{NEW}），自 12 月 2 日起"
    for page in ("review", "settlement", "scoreboard"):
        text = pages[page].decode()
        assert text.count(old_title) == text.count(new_title) == (4 if page == "scoreboard" else 1)
        if page == "scoreboard":
            continue
        previous, current = text.split(old_title)[1].split(new_title)
        assert "主队2" in previous and "主队3" in current
        assert ("主队4" in previous) is standby
        assert ("主队4" in current) is not standby
        for group, n, missed in ((previous, counts[OLD], 1), (current, counts[NEW], 0)):
            if page == "review":
                assert f"已结 {n} 场、猜对 {n - missed} 场" in group
            else:
                assert f"累计样本：{n}" in group
    previous_month = pages["monthly/2026-11.md"].decode()
    switched = pages["monthly/2026-12.md"].decode()
    assert f"上一个模型（goal-pricing，{OLD}）" in previous_month
    assert f"上一个模型（goal-pricing，{OLD}） | {counts[OLD] - 1} | {int(standby)} |" in switched
    assert f"现在的模型（goal-pricing，{NEW}） | {counts[NEW]} | {counts[NEW]} |" in switched
    assert pages["monthly_review/2026-11.md"] == single["monthly_review/2026-11.md"]
    sentence = (
        f"这个月 2 号换的模型：换以前 {counts[OLD] - 1} 场中 {int(standby)} 场，"
        f"换以后 {counts[NEW]} 场中 {counts[NEW]} 场。"
    )
    assert (
        pages["monthly_review/2026-12.md"].decode().replace(sentence + "\n\n", "").encode()
        == single["monthly_review/2026-12.md"]
    )
    assert sentence in pages["monthly_review/2026-12.md"].decode()


def test_switch_back_and_publication_cutoff(tmp_path):
    versions = (None, OLD, OLD, NEW, OLD)
    pages = _sample(tmp_path, versions)
    board = pages["scoreboard"].decode()
    assert f"新模型（{OLD}），自 11 月 30 日起" in board
    assert f"上一个模型（{NEW}），12 月 2 日到 12 月 2 日" in board
    assert _groups(pages, "probability")[OLD]["total"]["n"] == 3
    assert f"现在的模型（goal-pricing，{OLD}）" in pages["monthly/2026-11.md"].decode()
    runs, published = _history(versions)
    periods, changes = score.formal_history(reversed(runs), published, AT)
    assert periods[OLD]["current"] and not periods[NEW]["current"]
    recap = pages["monthly_review/2026-12.md"].decode()
    assert recap.count("换的模型") == 1
    assert "这个月 2 号换的模型：换以前 2 场中 1 场，换以后 1 场中 1 场。" in recap
    assert changes == [(date(2026, 12, 2), OLD, NEW), (date(2026, 12, 3), NEW, OLD)]
    published["forecasts/4/forecast.json"]["published_utc"] = "2026-12-05T00:00:00Z"
    periods, changes = score.formal_history(runs, published, AT)
    assert periods[NEW]["current"] and len(changes) == 1
    assert list(score.formal_model_periods(runs, published, "2026-12-01T16:59:59Z")) == [
        DIXON_COLES,
        GOAL_PRICING,
    ]


def test_daily_hand_lists_read_only_the_selected_official_batch(tmp_path):
    today = date(2026, 12, 2)
    batch = dict(
        batch_id="today",
        formal_model=GOAL_PRICING,
        formal_model_version=NEW,
        generated_utc="2026-12-01T17:10:00Z",
    )
    path = tmp_path / "forecasts/today/goal_pricing.json"
    path.parent.mkdir(parents=True)
    batch["goal_pricing_path"] = path.relative_to(tmp_path).as_posix()

    def lines(**changes):
        return daily_digest._hand_list_lines(tmp_path, dict(batch, **changes), today)

    counts = dict(adjustments=1, conferences=0, venues=3, league_tables=2)
    assert not lines()
    for raw in (
        "{",
        "{}",
        '{"hand_lists":null}',
        '{"hand_lists":{"status":"unavailable","reason":"合成"}}',
        '{"hand_lists":{"problems":1}}',
        json.dumps(dict(hand_lists=dict(problems=0, problem_counts=dict.fromkeys(counts, 0)))),
    ):
        path.write_text(raw)
        assert not lines()
    path.write_text(json.dumps(dict(hand_lists=dict(problems=6, problem_counts=counts))))
    assert not lines(formal_model_version=OLD)
    assert not lines(goal_pricing_path=None)
    assert not lines(generated_utc="2026-12-01T15:59:00Z")
    assert lines() == [
        "手写名单与积分榜要处理 6 条：官方调整 1，美职分区名单 0，积分榜 2，中立场表 3。",
        "",
    ]


def test_digest_rebuilds_old_group_on_the_first_new_batch_before_scoring(tmp_path):
    pages = _sample(tmp_path)
    scores = monthly._read(tmp_path, "scored", {})
    saved = dict(
        probability=json.loads(pages["probability"]),
        market_scores=json.loads(pages["market_scores"]),
        audit=dict(active_keys=[row["record_id"] for row in scores]),
        as_of_utc="2026-12-03T10:00:00Z",
    )
    forecasts = [
        dict(
            row,
            mode="prematch",
            status="predicted",
            as_of_utc=row["generated_utc"],
            published_utc=row["generated_utc"],
        )
        for row in scores
    ]
    runs, publications = _history((None, OLD, OLD, OLD, OLD))
    stamp = "2026-12-04T02:00:00Z"
    runs.append(
        dict(
            formal_model=GOAL_PRICING,
            formal_model_version=NEW,
            leagues={},
            generated_utc=stamp,
            forecasts={"12-04": dict(path="new", generated_utc=stamp)},
        )
    )
    publications["new/forecast.json"] = dict(published_utc=stamp)
    periods = score.formal_model_periods(runs, publications, AT)
    view = daily_digest._published_score_view(tmp_path, saved, scores, forecasts, runs, periods, AT)
    assert view["audit"]["active_keys"] == saved["audit"]["active_keys"]
    for field in ("probability", "market_scores"):
        groups = view[field]["by_formal_model"]
        assert groups[OLD] == saved[field]["by_formal_model"][GOAL_PRICING]
        assert set(groups) == {DIXON_COLES, OLD, NEW}
    assert view["probability"]["by_formal_model"][NEW]["total"]["n"] == 0
    assert periods[NEW]["current"]


def test_sfc_caps_read_the_version_from_the_referenced_report(tmp_path):
    runs, published = _history((None, OLD, OLD, NEW, OLD), standby=True)
    periods = score.formal_model_periods(runs, published, AT)
    summary = sfc._formal_statistics([], periods)
    nine = {}
    for issue, version in (("01", NEW), ("02", OLD)):
        report = dict(
            issue_no=issue,
            generated_utc=runs[-1]["generated_utc"],
            pick_nine_max_lines=64,
            forecast_batch=dict(formal_model=GOAL_PRICING, formal_model_version=version),
        )
        raw = command._json(report)
        name = f"{issue}.json"
        (tmp_path / name).write_bytes(raw)
        nine[issue] = dict(
            report_path=name, report_sha256=hashlib.sha256(raw).hexdigest(), all_hit=issue == "01"
        )
    sfc._add_multi_statistics(summary, tmp_path, [], nine)
    for version in (OLD, NEW):
        [cap] = summary["by_formal_model"][version]["multi_by_max_lines"]["pick_nine"]
        assert cap["issues"] == 1 and cap["all_hit"] == int(version == NEW)
