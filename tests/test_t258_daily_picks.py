"""One single and one two-leg parlay a day: when they are made, settled and shown."""

import json
import re
from datetime import timedelta
from types import SimpleNamespace

import pytest

from test_daily_digest import NOW as REPORT_TIME
from test_daily_digest import digest_archive as digest_archive
from test_scoreboard_command import files
from test_scoreboard_command import scoreboard_archive as scoreboard_archive
from test_scoreboard_score import NOW as OLD_CUTOFF
from zucai import daily_picks
from zucai.daily_digest import generate
from zucai.scoreboard.command import run as score_archive
from zucai.scoreboard.score import instant

NOON = instant("2027-01-09T04:30:00Z")  # 北京时间 2027-01-09 12:30，周六
MODEL = SimpleNamespace(name="goal-pricing", version="t164-v1")


def match(number, model, prices, *, home=None, away=None, kickoff="2027-01-09T15:00:00Z", **extra):
    snapshot = extra.pop("snapshot", "2027-01-09T03:20:00Z")
    run = extra.pop("run", "9001-1")
    generated = extra.pop("generated", "2027-01-09T04:10:00Z")
    return {
        "match_id": f"jc:{number}",
        "source": "jc",
        "jc_num": f"周六{number:03d}",
        "league": "测试联赛",
        "home": home or f"主{number}",
        "away": away or f"客{number}",
        "kickoff_utc": kickoff,
        "status": "predicted",
        "mode": "prematch",
        "batch_id": f"{run}-2027-01-09",
        "forecast_path": f"forecasts/2027-01-09/{run}/forecast.json",
        "forecast_sha256": "a" * 64,
        "generated_utc": generated,
        "as_of_utc": generated,
        "published_utc": generated,
        "model_name": MODEL.name,
        "model_version": MODEL.version,
        "model_probabilities": dict(zip("hda", model, strict=True)),
        "market": {
            "source": "stored_had_snapshot",
            "prices": dict(zip("hda", prices, strict=True)),
            "snapshot_utc": snapshot,
        },
        "metadata": {"unknown_team_prior": False},
        **extra,
    }


def sale(*numbers, single=(), captured="2027-01-09T03:20:00Z", status="Selling", day="2027-01-09"):
    return [
        {
            "business_date": day,
            "match_id": f"jc:{number}",
            "matchStatus": status,
            "captured_utc": captured,
            "poolList": json.dumps(
                [
                    {"poolCode": "HHAD", "bettingSingle": 0, "bettingAllup": 1},
                    {
                        "poolCode": "HAD",
                        "bettingSingle": int(number in single),
                        "bettingAllup": 1,
                    },
                ]
            ),
        }
        for number in numbers
    ]


HOME = (0.70, 0.20, 0.10)
PRICES = (1.60, 3.6, 5.0)
ROWS = [
    match(1, (0.62, 0.22, 0.16), (1.90, 3.4, 3.7)),  # 赔率算 0.48，高出 14 个点
    match(2, HOME, PRICES),  # 赔率算 0.57，高出 13 个点，把握最大
    match(3, (0.20, 0.25, 0.55), PRICES),  # 看好的和赔率相反，高出 37 个点，把握最小
    match(4, (0.66, 0.20, 0.14), (1.50, 3.9, 5.6)),  # 赔率算 0.61，只高出 5 个点
]


def advance(rows, catalog, *, at=NOON, ledger=(), results=None, **options):
    return daily_picks.advance(list(ledger), rows, catalog, results or {}, at, **options)


def picked(ledger, kinds=tuple(daily_picks.KINDS)):
    rows = [r for r in ledger if r["kind"] in kinds]
    return {r["record_id"]: [leg["match_id"] for leg in r["legs"]] for r in rows}


def test_picks_our_favourite_well_above_the_price_surest_first():
    ledger, today = advance(ROWS, sale(1, 2, 3, 4, single=(1, 3, 4)))
    assert picked(ledger) == {"2027-01-09:single": ["jc:1"], "2027-01-09:double": ["jc:2", "jc:1"]}
    assert today == {"sale_day": "2027-01-09", "candidates": 3, "why": {}}
    leg = ledger[0]["legs"][0]
    assert (leg["selection"], leg["sp"], leg["model_probability"]) == ("h", 1.90, 0.62)
    assert leg["price_probability"] == pytest.approx(0.4826, abs=1e-4)
    only, _ = advance(ROWS[2:], sale(3, 4, single=(3, 4)))
    assert [(x["match_id"], x["selection"]) for x in only[0]["legs"]] == [("jc:3", "a")]
    assert ledger[0]["model_version"] == "t164-v1"
    assert all(row["settlement"] is None for row in ledger)


@pytest.mark.parametrize(
    ("change", "kept"),
    [
        ({}, True),
        ({"prices": (1.08, 8.5, 21.0)}, False),
        ({"prices": (1.5, 3.9, 5.6)}, False),
        ({"model": (0.60, 0.20, 0.20), "prices": (1.8, 3.6, 3.6)}, True),
        ({"model": (0.59, 0.21, 0.20), "prices": (1.8, 3.6, 3.6)}, False),
        ({"model": (0.45, 0.30, 0.25), "prices": (3.0, 3.3, 2.2)}, True),
        ({"model": (0.30, 0.42, 0.28), "prices": (2.4, 3.2, 2.9)}, True),
        ({"metadata": {"unknown_team_prior": True}}, False),
        ({"jc_backup": True}, False),
        ({"kickoff": "2027-01-09T04:20:00Z"}, False),
        ({"snapshot": "2027-01-08T12:00:00Z"}, False),
        ({"model": (0.4, 0.2, 0.4)}, False),
        ({"published_utc": None}, False),
        ({"formal_fallback_reason": "训练失败"}, False),
    ],
)
def test_only_a_fresh_priced_unstarted_known_official_match_counts(change, kept):
    change = dict(change)
    row = match(7, change.pop("model", HOME), change.pop("prices", PRICES), **change)
    ledger, _ = advance([row], sale(7, single=(7,)))
    assert bool(ledger) is kept


def test_ties_teams_and_withdrawn_matches():
    rows = [match(n, HOME, PRICES) for n in (12, 11)]
    rows.append(match(13, HOME, PRICES, home="主11"))
    ledger, _ = advance(rows, sale(11, 12, 13, single=(12, 13)))
    assert picked(ledger) == {
        "2027-01-09:single": ["jc:12"],
        "2027-01-09:double": ["jc:11", "jc:12"],
    }
    ledger, _ = advance([rows[1], rows[2]], sale(11, 13))
    assert picked(ledger) == {}  # 同一支队不能占两场
    gone = sale(11, 12) + sale(11, status="Refund", captured="2027-01-09T04:00:00Z")
    assert picked(advance(rows, gone)[0]) == {}


def test_a_match_after_midnight_belongs_to_the_day_it_was_sold():
    rows = [match(n, HOME, PRICES, kickoff="2027-01-09T19:00:00Z") for n in (21, 22)]
    ledger, _ = advance(rows, sale(21, 22, single=(21,)))  # 北京时间 01-10 03:00 开球，01-09 卖
    assert picked(ledger) == {
        "2027-01-09:single": ["jc:21"],
        "2027-01-09:double": ["jc:21", "jc:22"],
    }
    assert advance(rows, sale(21, 22, single=(21,), day="2027-01-10"))[0] == []


def test_a_pick_never_changes_and_an_empty_place_may_be_filled_later():
    ledger, today = advance(ROWS[:1], sale(1, 2, single=(1,)))
    assert picked(ledger) == {"2027-01-09:single": ["jc:1"]}
    assert today["why"] == {"double": "none_double"}
    frozen = json.dumps(ledger, sort_keys=True)
    evening = NOON + timedelta(hours=7)
    later = [
        match(
            1, (0.30, 0.20, 0.50), (3.0, 3.4, 2.1), run="9002-1", generated="2027-01-09T11:10:00Z"
        ),
        *(match(n, HOME, PRICES, run="9002-1", generated="2027-01-09T11:10:00Z") for n in (5, 6)),
    ]
    again, _ = advance(ROWS[:1] + later, sale(1, 5, 6, single=(1, 5)), at=evening, ledger=ledger)
    assert json.dumps(again[: len(ledger)], sort_keys=True) == frozen
    assert picked(again)["2027-01-09:double"] == ["jc:5", "jc:6"]
    changed = json.loads(json.dumps(again))
    changed[0]["legs"][0]["sp"] = 9.9
    with pytest.raises(ValueError, match="已定的内容被改过"):
        advance([], [], at=evening, ledger=changed)


@pytest.mark.parametrize("beijing", ["09T00:30", "09T10:59", "09T22:00", "09T23:30"])
def test_nothing_is_picked_outside_the_selling_hours(beijing):
    at = instant(f"2027-01-{beijing}:00+08:00")
    row = match(1, HOME, PRICES, generated="2027-01-08T16:10:00Z")
    row["market"]["snapshot_utc"] = "2027-01-08T16:05:00Z"
    assert advance([row], sale(1, single=(1,)), at=at) == ([], None)


@pytest.mark.parametrize(("rows", "catalog"), [([], sale(1, 2, single=(1,))), (ROWS, None)])
def test_without_todays_prices_the_day_stays_empty(rows, catalog):
    ledger, today = advance(rows, catalog)
    assert ledger == [] and set(today["why"].values()) == {"no_price"}


def test_no_single_on_open_sale_is_said_plainly():
    ledger, today = advance(ROWS, sale(1, 2, 3, 4))
    assert picked(ledger) == {"2027-01-09:double": ["jc:2", "jc:1"]}
    assert today["why"] == {"single": "no_single"}


def test_replay_settles_but_never_picks():
    assert advance(ROWS, sale(1, 2, single=(1,)), pick=False) == ([], None)


def result(home, away, *, status="finished", kickoff="2027-01-09T15:00:00Z", available=None):
    return {
        "status": status,
        "home_goals": home,
        "away_goals": away,
        "kickoff_utc": kickoff,
        "available_utc": available or "2027-01-09T17:00:00Z",
    }


CANCELLED = result(None, None, status="cancelled")


@pytest.mark.parametrize(
    ("first", "second", "hours", "status", "paid"),
    [
        (result(1, 0), result(2, 1), 13, "won", 304),
        (result(1, 0), result(1, 1), 13, "lost", 0),
        (result(0, 0), None, 13, "lost", 0),
        (result(1, 0), None, 13, None, None),
        (result(1, 0), result(2, 1, available="2027-01-10T09:00:00Z"), 13, None, None),
        (result(1, 0), CANCELLED, 13, None, None),
        (result(1, 0), CANCELLED, 60, "won", 190),
        (CANCELLED, CANCELLED, 60, "void", 100),
        (result(1, 0), result(0, 1, kickoff="2027-01-11T15:00:00Z"), 60, "won", 190),
        (result(1, 0), result(2, 1, kickoff="2027-01-10T15:00:00Z"), 60, "won", 304),
    ],
)
def test_settlement_follows_the_match_number_and_voids_like_the_official_rule(
    first, second, hours, status, paid
):
    ledger, _ = advance(ROWS, sale(1, 2, 3, 4))
    results = {key: value for key, value in (("jc:1", first), ("jc:2", second)) if value}
    # 每场价钱：1.90 和 1.60
    settled, _ = advance([], [], at=NOON + timedelta(hours=hours), ledger=ledger, results=results)
    got = settled[0]["settlement"]
    assert (got and got["status"]) == status
    if status:
        assert got["return_per_100"] == pytest.approx(paid, abs=0.011)
        final, _ = advance([], [], at=NOON + timedelta(hours=90), ledger=settled, results={})
        assert final[0]["settlement"] == got


def test_counts_are_kept_per_model_version():
    ledger, _ = advance(ROWS, sale(1, 2, 3, 4))
    settled, _ = advance(
        [],
        [],
        at=NOON + timedelta(hours=13),
        ledger=ledger,
        results={"jc:1": result(1, 0), "jc:2": result(2, 1)},
    )
    models = daily_picks.summarize(settled)
    double = models["goal-pricing"]["t164-v1"]["double"]
    assert (double["picked"], double["settled"], double["won"]) == (1, 1, 1)
    assert (double["expected_model"], double["expected_price"]) == (0.43, 0.27)  # 0.70×0.62
    other = SimpleNamespace(name="goal-pricing", version="t164-v2")
    assert daily_picks._ledger_line(models, other) == "- 记账：现在这个模型还没有记录。"


@pytest.mark.parametrize(("first", "hits"), [(result(1, 0), 0.62), (CANCELLED, 0)])
def test_a_void_leg_is_not_counted_as_expected(first, hits):
    ledger, _ = advance(ROWS, sale(1, 2, 3, 4))
    late, results = NOON + timedelta(hours=60), {"jc:1": first, "jc:2": CANCELLED}
    settled, _ = advance([], [], at=late, ledger=ledger, results=results)
    row = daily_picks.summarize(settled)["goal-pricing"]["t164-v1"]["double"]
    assert row["expected_model"] == hits


def test_a_failure_keeps_the_last_good_files(tmp_path, monkeypatch):
    archive = tmp_path / "archive"
    (archive / "scoreboard").mkdir(parents=True)
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, 3, 4, single=(1,)))
    daily_picks.update(archive, {}, ROWS, {}, NOON)
    before = files(archive)
    assert set(before) == {daily_picks.LEDGER, daily_picks.SUMMARY}
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: 1 / 0)
    daily_picks.update(archive, {}, ROWS, {}, NOON)
    assert files(archive) == before
    (archive / daily_picks.LEDGER).write_bytes(b"{}\n")
    broken = files(archive)
    daily_picks.update(archive, {}, ROWS, {}, NOON)
    assert files(archive) == broken
    assert "账本读不出来" in "\n".join(daily_picks.section(archive, NOON, MODEL))


def test_the_chapter_in_plain_words(tmp_path, monkeypatch):
    archive = tmp_path / "archive"
    (archive / "scoreboard").mkdir(parents=True)
    assert daily_picks.section(archive, NOON, MODEL) == []
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, 3, 4, single=(1,)))
    daily_picks.update(archive, {}, ROWS, {}, NOON)
    text = "\n".join(daily_picks.section(archive, NOON, MODEL))
    assert (
        "- 单关：周六001 主1–客1 主胜"
        "（01-09 23:00 开球，赢面我们算六成二、赔率算四成八，赔率 1.90）。" in text
    )
    assert "两场都中才算中，合起来我们算四成三，赔率 3.04。" in text
    assert "- 昨天的：单关没挑；二串一没挑。" in text
    assert "单关挑了 1 次，还没出结果" in text
    assert "建议购买" not in text and "推荐" not in text and "%" not in text
    results = {"jc:1": result(1, 0), "jc:2": result(1, 1)}
    morning = NOON + timedelta(hours=20)
    daily_picks.update(archive, {}, [], results, morning)
    text = "\n".join(daily_picks.section(archive, morning, MODEL))
    assert "- 今天的：11 点开卖以后再挑。" in text
    assert "- 昨天的：单关 主1–客1 主胜，中了；二串一 主2–客2 主胜＋主1–客1 主胜，没中。" in text
    assert (
        "单关出了结果的 1 次，我们以为能中 0.6 次，赔率觉得能中 0.5 次，真中 1 次，"
        "每投 100 块收回 190 块（闭着眼买大约 88）" in text
    )


def test_an_empty_place_says_why(tmp_path, monkeypatch):
    archive = tmp_path / "archive"
    (archive / "scoreboard").mkdir(parents=True)
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 4, single=(4,)))
    daily_picks.update(archive, {}, ROWS, {}, NOON)
    text = "\n".join(daily_picks.section(archive, NOON, MODEL))
    assert "- 单关：开了单关的比赛里，没有一场我们算的赢面高出赔率十个点，没挑。" in text
    assert "- 二串一：我们算的赢面高出赔率十个点、能串在一起的不到两场，没挑。" in text


@pytest.mark.parametrize(
    ("value", "text"),
    [(0.63, "六成三"), (0.60, "六成"), (0.099, "不到一成"), (0.1, "一成"), (1, "十成")],
)
def test_share_in_tenths(value, text):
    assert daily_picks._share(value) == text


def test_scoreboard_run_keeps_the_picks_apart(scoreboard_archive):
    score_archive(scoreboard_archive, as_of=OLD_CUTOFF)
    own = {daily_picks.LEDGER, daily_picks.SUMMARY}
    assert not own & set(files(scoreboard_archive))
    score_archive(scoreboard_archive)
    after = files(scoreboard_archive)
    assert own <= set(after) and after[daily_picks.LEDGER] == b""
    assert json.loads(after[daily_picks.SUMMARY])["models"] == {}
    assert (
        b"daily_picks" not in after["scoreboard/summary.json"] + after["scoreboard/scoreboard.md"]
    )


def test_the_chapter_comes_first_and_changes_nothing_else(digest_archive, tmp_path):
    def report(name):
        out = tmp_path / name
        return generate(digest_archive, out, now=REPORT_TIME, run_id="offline-1").read_text()

    plain = report("plain")
    daily_picks.update(digest_archive, {"files": {}}, [], {}, REPORT_TIME)
    text = report("picks")
    title = "## 今天挑的单关和二串一（只记账，不下注）"
    assert re.findall(r"(?m)^## .*$", text) == [title, *re.findall(r"(?m)^## .*$", plain)]
    start = text.index("\n" + title)
    assert text[:start] + text[text.index("\n## ", start + 5) :] == plain


@pytest.mark.parametrize("model,kept", [(0.94, False), (0.95, True)])
def test_very_short_price_has_the_same_gap_rule(model, kept):
    row = match(1, (model, 0.03, 0.97 - model), (1.08, 8.5, 21.0))
    assert bool(advance([row], sale(1, single=(1,)))[0]) is kept


def test_just_under_ten_points_is_not_rounded_up():
    row = match(1, (0.5999999999, 0.2000000001, 0.2), (1.8, 3.6, 3.6))
    assert not advance([row], sale(1, single=(1,)))[0]


def test_latest_catalog_as_of_decision_uses_only_the_had_flags():
    catalog = sale(1, 2, 3, single=(2,))
    catalog[0]["poolList"] = json.dumps(
        [{"poolCode": "HAD", "single": 1, "allUp": 1, "bettingSingle": 0, "bettingAllup": 0}]
    )
    catalog += sale(2, captured="2027-01-09T05:00:00Z", status="Refund")
    ledger, _ = advance(ROWS, catalog)
    assert picked(ledger) == {"2027-01-09:single": ["jc:2"], "2027-01-09:double": ["jc:2", "jc:3"]}
    moved = sale(2, captured="2027-01-09T04:00:00Z", day="2027-01-10")
    assert picked(advance(ROWS, moved + catalog)[0]) == {}


@pytest.mark.parametrize("change", [{"published_utc": None}, {"status": "excluded"}])
def test_a_new_run_without_a_usable_row_cannot_reopen_an_older_run(change):
    newest = match(1, HOME, PRICES, run="9002-1", generated="2027-01-09T04:20:00Z", **change)
    assert not advance([*ROWS, newest], sale(1, 2, 3, single=(1,)))[0]


def test_a_fallback_run_is_rejected_before_filtering_for_open_matches():
    fallback = match(5, HOME, PRICES, formal_fallback_reason="训练失败")
    ledger, today = advance([*ROWS, fallback], sale(1, 2, 3, single=(1,)))
    assert not ledger and set(today["why"].values()) == {"fallback"}


def test_known_result_at_the_cutoff_prevents_a_decision():
    catalog = sale(1, single=(1,))
    result_at = result(2, 1, available=NOON.isoformat())
    assert not advance(ROWS, catalog, results={"jc:1": result_at})[0]
    assert advance(ROWS, catalog, results={"jc:1": result(2, 1)})[0]


@pytest.mark.parametrize("hour,minute", [(11, 0), (21, 59)])
def test_selling_time_includes_its_first_and_last_minute(hour, minute):
    snapshot = "2027-01-09T02:59:00Z"
    row = match(1, HOME, PRICES, generated=snapshot, snapshot=snapshot)
    at = instant(f"2027-01-09T{hour:02}:{minute:02}:00+08:00")
    assert advance([row], sale(1, single=(1,), captured=snapshot), at=at)[0]


@pytest.mark.parametrize("replay", [{"as_of": NOON}, {"replay_days": 1}])
def test_replay_options_only_settle_at_the_scoreboard_entry(
    scoreboard_archive, monkeypatch, replay
):
    from zucai.scoreboard import command

    monkeypatch.setattr(command, "datetime", SimpleNamespace(now=lambda _tz: NOON))
    (scoreboard_archive / "scoreboard").mkdir()
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, 3, single=(1,)))
    earlier = match(1, HOME, PRICES, kickoff="2027-01-09T04:20:00Z")
    daily_picks.update(scoreboard_archive, {}, [earlier], {}, NOON - timedelta(minutes=15))

    def with_live_choices(archive, feed, _forecasts, _results, at, *, pick, **_options):
        known = {"jc:1": result(1, 0, available=at.isoformat())}
        daily_picks.update(archive, feed, ROWS, known, at, pick=pick)

    monkeypatch.setattr(command, "update_daily_picks", with_live_choices)
    score_archive(scoreboard_archive, **replay)
    ledger, _ = daily_picks.read(scoreboard_archive)
    assert picked(ledger) == {"2027-01-09:single": ["jc:1"]}
    assert ledger[0]["settlement"]["return_per_100"] == 160


def test_cancelled_single_refund_at_36_hours_and_no_recalculation():
    ledger, _ = advance(ROWS[:1], sale(1, single=(1,)))
    deadline = instant(ROWS[0]["kickoff_utc"]) + timedelta(hours=36)
    results = {"jc:1": CANCELLED}
    early, _ = advance([], [], ledger=ledger, results=results, at=deadline - timedelta(seconds=1))
    assert early == ledger
    final, _ = advance([], [], ledger=early, results=results, at=deadline)
    assert final[0]["settlement"]["return_per_100"] == 100
    assert advance([], [], ledger=final, results={"jc:1": result(0, 1)}, at=deadline)[0] == final


@pytest.mark.parametrize("damage", ["decision", "summary", "truncated", "missing"])
def test_broken_picks_are_isolated_even_when_scoring_and_rendering(
    scoreboard_archive, monkeypatch, damage
):
    import hashlib

    root = scoreboard_archive
    score_archive(root, as_of=OLD_CUTOFF)
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, single=(1,)))
    daily_picks.update(root, {}, ROWS, {}, NOON)
    ledger, summary = root / daily_picks.LEDGER, root / daily_picks.SUMMARY
    state = json.loads(summary.read_bytes())
    if damage == "decision":
        ledger.write_bytes(ledger.read_bytes().replace(b'"sp": 1.9', b'"sp": 9.9'))
        state["ledger_sha256"] = hashlib.sha256(ledger.read_bytes()).hexdigest()
        summary.write_text(json.dumps(state), encoding="utf-8")
    elif damage == "summary":
        state["models"][MODEL.name][MODEL.version]["single"]["won"] = 99
        summary.write_text(json.dumps(state), encoding="utf-8")
    elif damage == "truncated":
        summary.write_bytes(b"{")
    else:
        ledger.unlink()
    before = {p: p.read_bytes() if p.exists() else None for p in (ledger, summary)}
    assert score_archive(root)["bet_allowed"] is False
    assert {p: p.read_bytes() if p.exists() else None for p in before} == before
    lines = daily_picks.section(root, NOON, MODEL)
    assert [s for s in lines if s.startswith("- ")] == ["- 账本读不出来，原因见运行记录。"]


@pytest.mark.parametrize("existing", [True, False])
def test_second_file_failure_restores_both_files(tmp_path, monkeypatch, existing):
    from pathlib import Path

    (tmp_path / "scoreboard").mkdir()
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, single=(1,)))
    if existing:
        daily_picks.update(tmp_path, {}, ROWS[:1], {}, NOON)
    before = files(tmp_path)
    replace = Path.replace

    def fail_summary(self, target):
        if target == tmp_path / daily_picks.SUMMARY:
            raise OSError("写汇总失败")
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", fail_summary)
    daily_picks.update(tmp_path, {}, ROWS, {}, NOON + timedelta(minutes=1))
    assert files(tmp_path) == before


def test_visible_run_manifest_can_supersede_all_forecast_rows():
    catalog = sale(1, 2, single=(1,))
    newest = {"run_id": "9002-1"}
    assert not advance(ROWS, catalog, latest_run=newest)[0]
    newest["formal_fallback_reason"] = "训练失败"
    ledger, today = advance(ROWS, catalog, latest_run=newest)
    assert ledger == [] and set(today["why"].values()) == {"fallback"}


def test_later_model_keeps_old_decision_bytes_and_starts_its_own_counts(tmp_path, monkeypatch):
    (tmp_path / "scoreboard").mkdir()
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, 3, single=(1,)))
    daily_picks.update(tmp_path, {}, ROWS[:1], {}, NOON)
    original = (tmp_path / daily_picks.LEDGER).read_bytes()
    new_rows = [dict(row, model_version="t164-v2") for row in ROWS[1:]]
    daily_picks.update(tmp_path, {}, new_rows, {}, NOON + timedelta(minutes=1))
    assert (tmp_path / daily_picks.LEDGER).read_bytes().startswith(original)
    ledger, state = daily_picks.read(tmp_path)
    assert len(picked(ledger)) == 2
    versions = state["models"][MODEL.name]
    assert set(versions[MODEL.version]) == {"single", "every"}
    assert set(versions["t164-v2"]) == {"double", "every"}


def test_a_later_ledger_is_invisible_to_an_earlier_report(tmp_path, monkeypatch):
    (tmp_path / "scoreboard").mkdir()
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, single=(1,)))
    daily_picks.update(tmp_path, {}, ROWS, {}, NOON)
    assert daily_picks.section(tmp_path, NOON - timedelta(seconds=1), MODEL) == []


def test_closed_market_uses_the_same_no_price_message(tmp_path, monkeypatch):
    (tmp_path / "scoreboard").mkdir()
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, status="Refund"))
    daily_picks.update(tmp_path, {}, ROWS, {}, NOON)
    lines = daily_picks.section(tmp_path, NOON, MODEL)
    assert lines[3:5] == [
        "- 单关：今天没采到在售比赛的赔率，没挑。",
        "- 二串一：今天没采到在售比赛的赔率，没挑。",
    ]


def test_the_surest_is_judged_by_our_number_not_by_the_price():
    ours_first = match(5, (0.66, 0.20, 0.14), (2.25, 3.4, 3.1))  # 我们算 0.66，赔率只算 0.42
    price_first = match(1, (0.62, 0.22, 0.16), (1.90, 3.4, 3.7))  # 我们算 0.62，赔率算 0.48
    ledger, _ = advance([price_first, ours_first], sale(1, 5, single=(1, 5)))
    assert picked(ledger) == {"2027-01-09:single": ["jc:5"], "2027-01-09:double": ["jc:5", "jc:1"]}


def test_two_equal_favourites_are_no_favourite():
    # 主胜高出 11 个点，但和客胜并列第一
    row = match(1, (0.4, 0.2, 0.4), (3.2, 3.3, 2.1))
    assert not advance([row], sale(1, single=(1,)))[0]


EVERY = (daily_picks.EVERY,)


def test_every_accepted_match_is_kept_once_in_its_first_numbers():
    ledger, _ = advance(ROWS, sale(1, 2, 3, 4))
    assert picked(ledger, EVERY) == {f"every:jc:{n}": [f"jc:{n}"] for n in (2, 1, 3)}
    evening = dict(run="9002-1", generated="2027-01-09T11:10:00Z")
    moved = [match(1, (0.95, 0.03, 0.02), PRICES, **evening), match(5, HOME, PRICES, **evening)]
    later, _ = advance(moved, sale(1, 5), at=NOON + timedelta(hours=7), ledger=ledger)
    assert later[: len(ledger)] == ledger
    assert list(picked(later[len(ledger) :], EVERY)) == ["every:jc:5"]
    # 改了销售日，还是同一场，不再记第二次
    tomorrow = [match(1, HOME, PRICES, generated="2027-01-10T04:10:00Z")]
    tomorrow[0].update(kickoff_utc="2027-01-10T15:00:00Z")
    tomorrow[0]["market"]["snapshot_utc"] = "2027-01-10T03:20:00Z"
    on_sale = sale(1, day="2027-01-10", captured="2027-01-10T03:20:00Z")
    again, today = advance(tomorrow, on_sale, at=NOON + timedelta(days=1), ledger=later)
    assert today["candidates"] == 1 and again == later


def test_whose_number_is_right_counts_only_matches_that_were_played():
    ledger, _ = advance(ROWS, sale(1, 2, 3, 4))
    results = {"jc:1": result(1, 0), "jc:2": result(0, 0), "jc:3": CANCELLED}
    settled, _ = advance([], [], at=NOON + timedelta(hours=60), ledger=ledger, results=results)
    models = daily_picks.summarize(settled)
    row = models["goal-pricing"]["t164-v1"][daily_picks.EVERY]
    assert (row["picked"], row["settled"], row["won"], row["lost"], row["void"]) == (3, 3, 1, 1, 1)
    assert (row["expected_model"], row["expected_price"]) == (1.32, 1.05)  # 0.62 ＋ 0.70
    assert daily_picks._claim_line(models, MODEL) == (
        "- 谁算得准：高出十个点的，出了结果的一共 2 场，"
        "我们以为能中 1.3 场，赔率觉得能中 1.1 场，真中 1 场。"
    )
    other = SimpleNamespace(name="goal-pricing", version="t164-v2")
    assert "还没有一场出结果" in daily_picks._claim_line(models, other)


def test_the_chapter_lists_every_match_by_kickoff(tmp_path, monkeypatch):
    (tmp_path / "scoreboard").mkdir()
    rows = [*ROWS, match(5, HOME, PRICES, kickoff="2027-01-09T12:00:00Z")]
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: sale(1, 2, 3, 4, 5))
    daily_picks.update(tmp_path, {}, rows, {}, NOON)
    lines = daily_picks.section(tmp_path, NOON, MODEL)
    assert lines[3] == "- 今天高出十个点的 4 场（下面大表里打 ★ 的就是）："
    assert [line[4:9] for line in lines[4:8]] == ["周六005", "周六001", "周六002", "周六003"]
    assert lines[4] == (
        "  - 周六005 主5–客5 主胜（01-09 20:00 开球，赢面我们算七成、赔率算五成六，赔率 1.60）"
    )
    assert lines[8].startswith("- 单关：") and "昨天高出十个点的" not in "\n".join(lines)
    assert daily_picks.marked(tmp_path, NOON) == {"jc:1", "jc:2", "jc:3", "jc:5"}
    assert daily_picks.marked(tmp_path, NOON - timedelta(seconds=1)) == set()
    midnight = NOON + timedelta(hours=12)
    assert daily_picks.marked(tmp_path, midnight) == {"jc:1", "jc:2", "jc:3", "jc:5"}
    known = {"jc:5": result(2, 0, available="2027-01-09T14:00:00Z")}
    daily_picks.update(tmp_path, {}, [], known, midnight)
    text = "\n".join(daily_picks.section(tmp_path, midnight, MODEL))
    assert "- 昨天高出十个点的：主5–客5 主胜，中了；主1–客1 主胜，还没出结果；" in text
    assert "今天高出十个点的" not in text


@pytest.mark.parametrize(
    ("catalog", "said"), [(sale(4), True), (None, False), (sale(4, status="Refund"), False)]
)
def test_none_is_only_said_after_looking(tmp_path, monkeypatch, catalog, said):
    (tmp_path / "scoreboard").mkdir()
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_args: catalog)
    daily_picks.update(tmp_path, {}, ROWS, {}, NOON)
    none = "- 今天高出十个点的：没有。"
    assert (none in daily_picks.section(tmp_path, NOON, MODEL)) is said
    lines = daily_picks.section(tmp_path, NOON + timedelta(days=1), MODEL)  # 今天还没挑过
    assert "- 单关：今天没挑成。" in lines and none not in lines


def test_daily_history_starts_with_the_first_check_and_keeps_other_days(tmp_path, monkeypatch):
    (tmp_path / "scoreboard").mkdir()
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_: sale(4))
    daily_picks.update(tmp_path, {}, ROWS, {}, NOON)
    path = tmp_path / daily_picks.SUMMARY
    original = json.loads(path.read_bytes())
    original.pop("days", None)
    path.write_text(json.dumps(original))
    lines = daily_picks.section(tmp_path, NOON, MODEL)
    assert "- 今天高出十个点的：没有。" in lines

    daily_picks.update(tmp_path, {}, ROWS, {}, NOON)
    _, state = daily_picks.read(tmp_path)
    days = state.pop("days")
    assert state == original
    assert daily_picks.section(tmp_path, NOON, MODEL) == lines
    assert days == {
        "2027-01-09": {
            "candidates": 0,
            "why": original["today"]["why"],
            "as_of_utc": NOON.isoformat(),
        }
    }

    later = NOON + timedelta(hours=1)
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_: sale(1, single=(1,)))
    daily_picks.update(tmp_path, {}, ROWS, {}, later)
    _, state = daily_picks.read(tmp_path)
    assert state["days"] == {
        "2027-01-09": {
            "candidates": 1,
            "why": {"double": "none_double"},
            "as_of_utc": later.isoformat(),
        }
    }

    tomorrow = NOON + timedelta(days=1)
    daily_picks.update(tmp_path, {}, [], {}, tomorrow)
    _, next_day = daily_picks.read(tmp_path)
    assert next_day["days"] == state["days"] | {
        "2027-01-10": {
            "candidates": 0,
            "why": {"single": "no_price", "double": "no_price"},
            "as_of_utc": tomorrow.isoformat(),
        }
    }
    daily_picks.update(tmp_path, {}, [], {}, tomorrow + timedelta(hours=1), pick=False)
    daily_picks.update(tmp_path, {}, [], {}, tomorrow + timedelta(hours=11))
    assert daily_picks.read(tmp_path)[1]["days"] == next_day["days"]


def test_stand_in_day_never_reports_no_candidates(tmp_path, monkeypatch):
    (tmp_path / "scoreboard").mkdir()
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_: sale(1))
    daily_picks.update(tmp_path, {}, [dict(ROWS[0], formal_fallback_reason="offline")], {}, NOON)
    lines = daily_picks.section(tmp_path, NOON, MODEL)
    assert "顶班" in "\n".join(lines)
    assert "- 今天高出十个点的：没有。" not in lines


def test_one_candidate_without_a_single_or_double_still_counts(tmp_path, monkeypatch):
    (tmp_path / "scoreboard").mkdir()
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_: sale(1))
    daily_picks.update(tmp_path, {}, ROWS, {}, NOON)
    ledger, state = daily_picks.read(tmp_path)
    assert state["today"]["candidates"] == 1 and not picked(ledger)
    lines = daily_picks.section(tmp_path, NOON, MODEL)
    assert "今天高出十个点的 1 场" in "\n".join(lines)
    assert "- 今天高出十个点的：没有。" not in lines


@pytest.mark.parametrize("why", [{}, {"double": "none_double"}])
def test_the_day_it_is_installed_never_denies_a_pick_already_made(tmp_path, monkeypatch, why):
    kept = set(daily_picks.KINDS) - set(why)
    ledger, today = advance(ROWS, sale(1, 2, 3, 4, single=(1,)))
    before = [row for row in ledger if row["kind"] in kept]
    state = dict(as_of_utc=NOON.isoformat(), models=daily_picks.summarize(before))
    state["today"] = {**today, "why": why}
    monkeypatch.setattr(daily_picks, "read", lambda _archive: (before, state))
    text = "\n".join(daily_picks.section(tmp_path, NOON, MODEL))
    assert "- 单关：周六001" in text and "今天高出十个点的" not in text


def test_the_big_table_puts_a_star_before_those_matches_only(digest_archive, tmp_path, monkeypatch):
    from zucai import daily_digest
    from zucai.digest_views import forecast_sections

    row = {"status": "excluded", "reason": "样例", "league": "测试联赛", "forecast_path": "f"}
    rows = [
        {**row, "match_id": f"jc:{n}", "jc_num": f"周六{n:03d}", "home": "甲", "away": "乙"}
        | {"kickoff_utc": "2027-01-09T15:00:00Z"}
        for n in (1, 2)
    ]
    batch = {"batch_id": "b", "generated_utc": "2027-01-09T04:10:00Z", "predictions": rows}
    batch.update(formal_model=MODEL.name, formal_model_version=MODEL.version)

    def table(**options):
        day, latest = NOON.date(), {row["match_id"]: row for row in rows}
        batches = [(day.isoformat(), "f", batch)]
        return forecast_sections(batches, day, "o/r", now=NOON, latest=latest, **options)

    plain, stars = table(), table(marked={"jc:2"})
    assert [a == b for a, b in zip(plain, stars, strict=True)].count(False) == 1
    assert [x[:9] for x in stars if "周六" in x[:9]] == ["| 周六001 |", "| ★ 周六002"]

    seen = []
    monkeypatch.setattr(daily_picks, "marked", lambda *_args: {"jc:2"})
    monkeypatch.setattr(
        daily_digest, "_forecast_sections", lambda *_a, marked, **_k: seen.append(marked) or []
    )
    generate(digest_archive, tmp_path / "out", now=REPORT_TIME, run_id="offline-1")
    assert seen == [{"jc:2"}]


def test_a_broken_ledger_puts_no_star(tmp_path):
    (tmp_path / "scoreboard").mkdir()
    (tmp_path / daily_picks.LEDGER).write_bytes(b"{}\n")
    assert daily_picks.marked(tmp_path, NOON) == set()


def test_every_keeps_exact_bytes_and_one_row_across_batches_and_sale_days(tmp_path, monkeypatch):
    (tmp_path / "scoreboard").mkdir()
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_: sale(1, 2, 3, 4))
    daily_picks.update(tmp_path, {}, ROWS, {}, NOON)
    ledger = tmp_path / daily_picks.LEDGER
    before = ledger.read_bytes()
    assert len(before.splitlines()) == 4
    newer = match(1, (0.80, 0.1, 0.1), PRICES)
    more = match(5, HOME, PRICES)
    same_match = dict(more, batch_id="9001-1-2027-01-10")
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_: sale(1, 5))
    daily_picks.update(tmp_path, {}, [newer, more, same_match], {}, NOON + timedelta(hours=1))
    after = ledger.read_bytes()
    assert after.startswith(before)
    assert [json.loads(b)["record_id"] for b in after[len(before) :].splitlines()] == ["every:jc:5"]
    tomorrow = NOON + timedelta(days=1)
    moved = match(
        1,
        HOME,
        PRICES,
        generated="2027-01-10T04:10:00Z",
        kickoff="2027-01-10T15:00:00Z",
        snapshot="2027-01-10T03:20:00Z",
    )
    monkeypatch.setattr(
        daily_picks,
        "audit_rows",
        lambda *_: sale(
            1,
            day="2027-01-10",
            captured="2027-01-10T03:20:00Z",
        ),
    )
    daily_picks.update(tmp_path, {}, [moved], {}, tomorrow)
    assert ledger.read_bytes() == after
    assert "- 今天高出十个点的：没有。" not in daily_picks.section(tmp_path, tomorrow, MODEL)


def test_yesterday_shows_all_four_settlement_states(tmp_path, monkeypatch):
    (tmp_path / "scoreboard").mkdir()
    monkeypatch.setattr(daily_picks, "audit_rows", lambda *_: sale(1, 2, 3, 5))
    rows = [*ROWS, match(5, HOME, PRICES)]
    daily_picks.update(tmp_path, {}, rows, {}, NOON)
    postponed = result(0, 0, kickoff="2027-01-11T15:00:00Z")
    known = {"jc:1": result(2, 0), "jc:2": result(0, 0), "jc:3": postponed}
    next_day = NOON + timedelta(days=1)
    daily_picks.update(tmp_path, {}, [], known, next_day, pick=False)
    text = daily_picks.section(tmp_path, next_day, MODEL)
    assert (
        "- 昨天高出十个点的：主1–客1 主胜，中了；主2–客2 主胜，没中；"
        "主3–客3 客胜，作废，不算；主5–客5 主胜，还没出结果。"
    ) in text
    assert any("出了结果的一共 2 场" in line and "真中 1 场" in line for line in text)
