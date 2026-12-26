"""T242-1. Cropped official draws and the probabilities/selections of 26 issued tickets."""

import csv
import hashlib
import json
from pathlib import Path

import pytest

from zucai import sfc_backcalc as calc

FIXTURE = json.loads((Path(__file__).parents[1] / "data/fixtures/sfc_backcalc.json").read_bytes())
DRAWS = {r["issue_no"]: r for r in FIXTURE["draws"]}
FAV = {"h": 0.6, "d": 0.25, "a": 0.15}
OPEN = {"h": 0.45, "d": 0.21, "a": 0.34}


def _inputs(row):
    return {i: dict(zip("hda", p, strict=True)) for i, p in enumerate(row["p"], 1) if p}


def test_all_published_covers_reproduced_at_their_own_cap():
    assert len(FIXTURE["published"]) == 26
    for row in FIXTURE["published"]:
        forecast = calc.Forecast(_inputs(row))
        [ticket] = forecast.choose("sfc", "coverage", row["cap"])
        assert list(ticket) == row["selections"], row["issue"]


@pytest.mark.parametrize(
    "ticket, result, sfc, expected",
    [
        (["h"] * 14, "h" * 14, True, (1, 1, 0)),
        (["h"] * 14, "d" + "h" * 13, True, (1, 0, 1)),
        (["hd", "hda"] + ["h"] * 12, "h" * 14, True, (6, 1, 3)),
        (["hd", "hda"] + ["h"] * 12, "*" + "h" * 13, True, (6, 2, 4)),
        (["hd", "hda"] + ["h"] * 12, "**d" + "h" * 11, True, (6, 0, 6)),
        (["h"] * 9 + [""] * 5, "h" * 14, False, (1, 1, 0)),
        (["hd"] + ["h"] * 9 + [""] * 4, "h" * 14, False, (19, 10, 0)),
        (["hd"] + ["h"] * 9 + [""] * 4, "*" + "h" * 9 + "d" * 4, False, (19, 19, 0)),
    ],
)
def test_count_winning_lines(ticket, result, sfc, expected):
    assert calc.grade(ticket, result, "sfc" if sfc else "nine") == expected


def test_tax_and_prize_pools():
    assert calc.after_tax(10000) == 10000
    assert calc.after_tax(10001) == 8000.8
    paid = calc.payout(DRAWS["23001"], "sfc", 1, 0)
    assert paid["shared_gross"] == 5_000_000 and not paid["estimated"]
    assert paid["shared_net"] == 4_000_000
    paid = calc.payout(DRAWS["23002"], "sfc", 1, 0)
    assert paid["shared_gross"] == pytest.approx(53777980 / 39, abs=0.01)
    paid = calc.payout(DRAWS["23053"], "sfc", 1, 0)
    assert paid["estimated"] and paid["published_gross"] == 0
    assert paid["shared_gross"] == min(
        5_000_000, float(DRAWS["23053"]["pool_sfc"].replace(",", ""))
    )
    for game, first, second, field, sales, portion in (
        ("nine", 1, 0, "prizes_rj", 22103712, 0.64),
        ("sfc", 0, 1, "prizes_sfc", 43422530, 0.64 * 0.3),
    ):
        prize = DRAWS["23001"][field][second]
        count = int(prize["count"])
        assert abs(sales * portion / count - int(prize["amount"].replace(",", ""))) < 1
        assert calc.payout(DRAWS["23001"], game, first, second)["shared_gross"] == pytest.approx(
            sales * portion / (count + 1), abs=0.01
        )
    draw = dict(
        DRAWS["23002"],
        prizes_sfc=[
            dict(DRAWS["23002"]["prizes_sfc"][0], amount="9,999"),
            dict(DRAWS["23002"]["prizes_sfc"][1], amount="2"),
        ],
    )
    assert calc.payout(draw, "sfc", 1, 1)["published_net"] == 8000.8
    assert calc.payout(draw, "nine", 1, 0)["published_net"] == 2549


def test_three_way_and_upset_rules():
    p = {i: FAV if i < 13 else OPEN for i in range(1, 15)}
    forecast = calc.Forecast(p)
    for game, methods in (
        ("sfc", ("coverage", "upset")),
        ("nine", ("coverage", "nine_upset", "two_tickets")),
    ):
        for method in methods:
            tickets = forecast.choose(game, method, 864)
            assert tickets == calc.Forecast(p).choose(game, method, 864)
            sizes = [calc.grade(t, "h" * 14, game)[0] for t in tickets]
            assert tickets and sum(sizes) <= 864
            if method == "upset":
                # Two open games can supply only 2 × 3 × 3 = 18 lines.
                assert sizes == [18] * 6
                assert [t.index("da") for t in tickets] == list(range(6))
            if method == "nine_upset":
                assert len(tickets) <= 6 and min(sizes) >= 100
                cold = [[i for i, s in enumerate(t[:12]) if s and "h" not in s] for t in tickets]
                assert all(len(ids) == 1 for ids in cold)
                assert len({ids[0] for ids in cold}) == len(cold)
            if method == "two_tickets":
                assert len(tickets) == 2 and tickets[0] != tickets[1]
    del p[3]
    for method in ("upset", "coverage"):
        assert all(t[2] == "hda" for t in calc.Forecast(p).choose("sfc", method, 64))
        with pytest.raises(calc.NoTicket, match="缺"):
            calc.Forecast(p).choose("sfc", method, 2)
    with pytest.raises(calc.NoTicket, match="正路"):
        calc.Forecast({i: OPEN for i in range(1, 15)}).choose("sfc", "upset", 64)
    with pytest.raises(calc.NoTicket, match="9"):
        calc.Forecast({1: FAV}).choose("nine", "coverage", 64)


def _archive(tmp_path):
    archive = tmp_path / "archive"
    folder = archive / "sfc"
    folder.mkdir(parents=True)
    data = "".join(json.dumps(dict(row, matches=[])) + "\n" for row in DRAWS.values()).encode()
    (folder / "draws-2023.jsonl").write_bytes(data)
    meta = dict(count=len(DRAWS), sha256=hashlib.sha256(data).hexdigest())
    (folder / "draws-state.json").write_text(json.dumps({"years": {"2023": meta}}))
    return archive


def test_offline_cli_cutoff_sources_and_read_only(tmp_path):
    archive = _archive(tmp_path)
    path = tmp_path / "inputs.jsonl"
    records = [
        dict(
            issue_no="23001",
            seq=i,
            source=source,
            cutoff_utc="2023-01-01T13:30:00Z",
            probabilities=FAV,
        )
        for source in ("early", "late")
        for i in range(1, 15)
    ]
    records[-1]["cutoff_utc"] = "2023-01-01T13:30:01Z"
    path.write_text("".join(json.dumps(row) + "\n" for row in records))
    out = tmp_path / "result"
    args = [
        "--archive",
        str(archive),
        "--probabilities",
        str(path),
        "--data-commit",
        "abc123",
        "--caps",
        "64",
    ]
    calc.main([*args, "--out", str(out)])
    report = (out / "backcalc.md").read_text()
    assert "abc123" in report and "BET" in report and "late" in report and "晚于" in report
    with (out / "backcalc.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert {r["source"] for r in rows if int(r["lines"] or 0)} == {"early"}
    assert len([r for r in rows if int(r["lines"] or 0)]) == 5
    assert json.loads((out / "backcalc.json").read_bytes())["details"]
    with pytest.raises((ValueError, SystemExit)):
        calc.main([*args, "--out", str(archive / "bad")])
    assert not (archive / "bad").exists()
    with pytest.raises((ValueError, SystemExit)):
        calc.main([*args, "--out", str(out), "--caps", "1501"])


def test_actual_minimum_even_when_spending_more_does_not_increase_probability():
    # Optimizing with only an upper bound returns 16 doubles, although 108
    # lines are possible. Enforce the floor on the finished ticket.
    inputs = {i: FAV if i <= 10 else dict(h=0.5, d=0.5, a=0) for i in range(1, 15)}
    tickets = calc.Forecast(inputs).choose("sfc", "upset", 864)
    assert len(tickets) == 6
    assert {calc.grade(t, "h" * 14, "sfc")[0] for t in tickets} == {108}


def test_selection_cannot_see_results_or_prizes_and_two_ticket_intersection():
    p = {i: FAV for i in range(1, 11)}
    f = calc.Forecast(p)
    left = ("h",) * 9 + ("",) * 5
    right = ("",) + ("h",) * 9 + ("",) * 4
    assert f._union(left, right) / f.unit**14 == pytest.approx(2 * 0.6**9 - 0.6**10)
    other = dict(DRAWS["23001"], result="3 " * 14, sales_sfc="1", sales_rj="1")

    def pick(draw):
        return {r["method"]: r["tickets"] for r in calc._details(draw, "人工", p, p, [432], None)}

    assert pick(DRAWS["23001"]) == pick(other)


def test_frozen_missing_rows_and_nine_identity_rule():
    row = next(x for x in FIXTURE["published"] if x["issue"] == "26177")
    p = _inputs(row)
    rows = [
        dict(seq=i, probabilities=probs, kickoff_utc="2026-12-04T19:00:00Z")
        for i, probs in p.items()
    ]
    rows[8]["identity_pending"] = {"away": {"name": "波城", "other": "Pau"}}
    report = dict(
        rows=rows, published_utc="2026-12-04T11:40:20Z", combo=dict(selections=row["selections"])
    )
    full, nine = calc._frozen(report)
    assert len(full) == 14 and len(nine) == 13 and 9 not in nine
    rows[0]["probabilities"] = None
    assert calc._published(report, "sfc") == (tuple(row["selections"]),)
    report["combo"] = None
    with pytest.raises(calc.NoTicket):
        calc._published(report, "sfc")


def test_missing_probabilities_stay_covered_and_scoreboard_difference_is_reported():
    row = next(r for r in FIXTURE["published"] if r["issue"] == "26162")
    p = _inputs(row)
    del p[5]
    report = dict(combo=dict(selections=row["selections"]), max_lines=row["cap"])
    # Read the issued fourteen-leg ticket verbatim, even when our current input lacks a probability.
    issued = calc._published(report, "sfc")
    assert issued[0][4] == row["selections"][4]
    result = calc._settle(DRAWS["23001"], "sfc", issued, row["cap"])
    board = {"sfc": {"23001": not bool(result["first"])}, "nine": {}}
    record = next(calc._details(DRAWS["23001"], calc.FROZEN, p, p, [64], board, report))
    assert (
        record["method"] == "published"
        and record["missing"] == 1
        and "记分板" in record["difference"]
    )


def test_draw_audit_and_archive_integrity(tmp_path):
    path = _archive(tmp_path)
    report = calc.calculate(path, "23001", None, [64], None, "offline")
    summary = report["history"]["合计"]
    assert summary["counts"]["nine_matched"] == 5
    assert summary["counts"]["second_matched"] == 4
    assert summary["exceptions"] == ["23053 二等奖封顶"]
    assert summary["cancellations"][0]["issue_no"] == "23050"
    year = path / "sfc/draws-2023.jsonl"
    year.write_bytes(year.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="SHA256"):
        calc.calculate(path, "23001", None, [64], None, "offline")


def test_tiers_use_different_bases_and_tax_on_combined_winning_lines():
    sfc = dict(
        issue_no="23001",
        source="x",
        game="sfc",
        method="coverage",
        cap=64,
        lines=1,
        first=1,
        second=0,
        cost=2,
        reason="",
        published_gross=10000,
        published_net=10000,
        shared_gross=9900,
        shared_net=9900,
    )
    nine = dict(
        sfc, game="nine", nine_prize=1500, first=8, published_gross=12000, published_net=9600
    )
    first, second = calc._summary([sfc, nine])
    assert first["published"]["tiers"] == [0, 0, 1] and first["published"]["valuable"] == 1
    assert first["shared"]["tiers"] == [0, 1, 0]
    assert second["published"]["tiers"] == [1, 0, 0] and second["published"]["valuable"] == 0


def test_allocation_optimizes_the_sum_before_cost_and_game_number():
    # The highest individual ticket (9) loses to the two smaller ones (5+6).
    # At the same 11 points try an expensive ticket and then a later game.
    candidates = [
        (1, [(9, 9, ("a",)), (4, 5, ("b",))]),
        (2, [(4, 6, ("c",))]),
        (3, [(9, 11, ("d",)), (4, 5, ("e",))]),
    ]
    assert calc._allocate(candidates, 9) == (("b",), ("c",))


def test_at_threshold_and_more_than_six_favorites():
    p = {
        i: dict(h=0.9, d=0.05, a=0.05) if i <= 8 else dict(h=0.55, d=0.25, a=0.2)
        for i in range(1, 15)
    }
    tickets = calc.Forecast(p).choose("sfc", "upset", 64)
    assert [ticket.index("da") for ticket in tickets] == list(range(8, 14))
    for ticket in tickets:
        assert ticket.count("h") == 13


def test_pool_coverage_compares_at_published_cent_precision():
    # 23022: 33,014,268 × .448 = 14,790,392.064, reported at 14,790,392.06.
    record = DRAWS["23022"]
    assert calc._year([record])["counts"]["none_covered"] == 1
    short = dict(record, pool_sfc="14,790,392.05")
    assert calc._year([short])["counts"]["none_covered"] == 0
