import json
from pathlib import Path

import pytest

from zucai.predict.goal_pricing.evaluation import BUCKETS
from zucai.predict.goal_pricing.replay import _json
from zucai.predict.goal_pricing.t164_report import main, render, summarize


def _row(key, day, *, with_lineup=False):
    def probabilities(value):
        return {"had": dict(h=value, d=0.4, a=0.6 - value)}

    return {
        "match_id": key,
        "league": "英超",
        "scope": "league",
        "technical": True,
        "lineup": with_lineup,
        "level_change": False,
        "kickoff_utc": day,
        "actual": {"home_goals": 1, "away_goals": 0},
        "predictions": {
            key: {"probabilities": probabilities(score)}
            for key, score in {
                "t164-a": 0.5,
                "t164-b": 0.45,
                "t164-base": 0.42,
                "t148-v1": 0.4,
                "t157-b": 0.4,
            }.items()
        },
    }


def _write(file: Path, rows):
    file.write_bytes(b"".join(_json(row) for row in rows))


def test_fresh_block_does_not_report_small_sample_intervals(tmp_path):
    models, references = tmp_path / "predictions.jsonl", tmp_path / "references.jsonl"
    rows = [
        _row("old:a", "2026-12-01T12:00:00+00:00"),
        _row("fresh:b", "2026-12-05T01:00:00+00:00"),
        _row("fresh:c", "2026-12-08T01:00:00+00:00", with_lineup=True),
    ]
    _write(models, rows)
    _write(references, [{"match_id": r["match_id"], "comparisons": {}} for r in rows])
    report = summarize(models, references, primary="t164-a")
    assert report["blocks"]["holdout"]["n"] == 1
    assert report["blocks"]["fresh"]["n"] == 2
    assert report["blocks"]["fresh"]["comparisons"]["had"]["t148-v1"]["interval"] is None
    assert report["blocks"]["combined"]["comparisons"]["had"]["t148-v1"]["interval"]
    assert report["blocks"]["combined"]["comparisons"]["had"]["t148-v1"]["n"] == 3
    assert report["by_group"]["with_lineup"]["n"] == 1
    assert report["by_group"]["without_lineup"]["n"] == 2


def test_references_only_score_paired_games(tmp_path):
    models, references = tmp_path / "predictions.jsonl", tmp_path / "references.jsonl"
    rows = [_row("has", "2026-12-01T12:00:00+00:00"), _row("missing", "2026-12-02T12:00:00Z")]
    _write(models, rows)
    _write(
        references,
        [
            {"match_id": "has", "comparisons": {"market": {"had": dict(h=0.2, d=0.4, a=0.4)}}},
            {"match_id": "missing", "comparisons": {}},
        ],
    )
    pair = summarize(models, references, primary="t164-b")["blocks"]["combined"]["comparisons"][
        "had"
    ]["market"]
    assert pair["n"] == 1
    assert pair["difference"] == pytest.approx(-0.8109302162163288)


def test_market_fields_in_nested_model_receipt_are_rejected(tmp_path):
    models, references = tmp_path / "predictions.jsonl", tmp_path / "references.jsonl"
    row = _row("candidate", "2026-12-01T12:00:00Z")
    row["predictions"]["t164-a"]["t164_inputs"] = {"home": [{"prices": [1.2]}]}
    _write(models, [row])
    _write(references, [{"match_id": "candidate", "comparisons": {}}])
    with pytest.raises(ValueError, match="市场字段"):
        summarize(models, references, primary="t164-a")


NOV, DEC = "2026-11-{:02}T12:00:00+00:00", "2026-12-{:02}T12:00:00+00:00"
MANIFEST = dict(
    status="初步",
    data_background=dict(coverage_text="缺口", delay_text="晚登记"),
    selection_sha256="0" * 64,
    data_commit="1" * 40,
    database_sha256="2" * 64,
    elapsed_seconds=1.0,
)


def _had(*values):
    return {"had": dict(zip("hda", values, strict=True))}


def _crs(*best):
    choices = BUCKETS["crs"]
    rest = (1 - 0.2 * len(best)) / (len(choices) - len(best))
    return {"crs": {choice: 0.2 if choice in best else rest for choice in choices}}


def _pick_run(folder, games):
    """Each game: day, score, new model, t148-v1, market (None where a source has nothing)."""
    folder.mkdir()
    models, references = [], []
    for number, (day, (home, away), new, old, market) in enumerate(games):
        row = _row(f"apif:{number}", day)
        row["actual"] = {"home_goals": home, "away_goals": away}
        row["predictions"] = {
            name: {"probabilities": value}
            for name, value in {"t164-a": new, "t148-v1": old}.items()
            if value is not None
        }
        models.append(row)
        references.append({"match_id": row["match_id"], "comparisons": {"market": market}})
    _write(folder / "predictions.jsonl", models)
    _write(folder / "references.jsonl", references)
    return folder / "predictions.jsonl", folder / "references.jsonl"


def _picks(folder, games):
    return summarize(*_pick_run(folder, games), primary="t164-a")["single_pick"]


def test_single_pick_counts_draws_and_shares_ties(tmp_path):
    draw, home, both = _had(0.3, 0.4, 0.3), _had(0.5, 0.3, 0.2), _had(0.4, 0.2, 0.4)
    table = _picks(
        tmp_path / "run",
        [
            (NOV.format(3), (1, 1), draw, home, both),  # 1, 0, 0 of a match
            (NOV.format(4), (2, 0), home, draw, both),  # 1, 0, 1/2
            (NOV.format(11), (0, 1), home, both, draw),  # 0, 1/2, 0
        ],
    )["holdout"]["had"]
    assert table["n"] == 3
    assert {k: (v["hits"], v["ties"]) for k, v in table["sources"].items()} == {
        "t164-a": (2, 0),
        "t148-v1": (0.5, 1),
        "market": (0.5, 2),
    }
    assert table["sources"]["t164-a"]["accuracy"] == pytest.approx(2 / 3)
    for pair in table["differences"].values():
        assert pair["difference"] == pytest.approx(1.5 / 3)
        assert pair["n"] == 3 and pair["blocks"] == 2


def test_single_pick_scores_share_three_way_ties_and_other_scores(tmp_path):
    three, other = _crs("1:0", "1:1", "0:1"), _crs("胜其他")
    table = _picks(
        tmp_path / "run",
        [
            (NOV.format(3), (1, 0), _crs("1:0"), three, three),
            (NOV.format(4), (7, 0), other, three, other),
        ],
    )["combined"]["crs"]
    assert table["sources"]["t164-a"]["hits"] == 2
    assert table["sources"]["t148-v1"]["hits"] == pytest.approx(1 / 3)
    assert table["sources"]["market"]["hits"] == pytest.approx(4 / 3)
    assert [row["ties"] for row in table["sources"].values()] == [0, 2, 1]
    assert all(pair["interval"] is None for pair in table["differences"].values())


def test_single_pick_counts_draws_for_all_sources_without_rounding(tmp_path):
    draw = {**_had(0.4, 0.4000000000000001, 0.2), **_crs("1:1")}
    games = [(NOV.format(9), (1, 1), draw, draw, draw)]
    table = _picks(tmp_path / "run", games)["holdout"]
    assert set(table) == {"had", "crs"}
    for pool in table.values():
        assert pool["n"] == 1
        assert all(row == dict(hits=1, accuracy=1, ties=0) for row in pool["sources"].values())


def test_single_pick_lines_use_the_same_games(tmp_path):
    a, both = _had(0.5, 0.3, 0.2), {**_had(0.5, 0.3, 0.2), **_crs("1:0")}
    table = _picks(
        tmp_path / "run",
        [
            (NOV.format(3), (1, 0), both, both, both),
            (NOV.format(4), (1, 0), both, both, None),  # no quote
            (NOV.format(5), (1, 0), both, None, both),  # no t148-v1
            (NOV.format(6), (1, 0), both, both, _crs("1:0")),  # only the score pool is quoted
            (NOV.format(7), (1, 0), both, a, both),
        ],
    )
    assert (table["holdout"]["had"]["n"], table["holdout"]["crs"]["n"]) == (2, 2)
    for pool, matches in (("had", 2), ("crs", 2)):
        sources = table["combined"][pool]["sources"].values()
        assert [row["hits"] for row in sources] == [matches] * 3
    empty = table["fresh"]["had"]
    assert empty["n"] == 0
    assert all(row == dict(hits=0, accuracy=None, ties=0) for row in empty["sources"].values())
    assert all(pair["difference"] is None for pair in empty["differences"].values())


def test_single_pick_requires_result_and_selected_candidate_pool(tmp_path):
    home = _had(0.6, 0.2, 0.2)
    models, refs = _pick_run(
        tmp_path / "run",
        [
            (NOV.format(3), (1, 0), home, home, home),
            (NOV.format(4), (None, None), home, home, home),
            (NOV.format(5), (1, 0), home, home, home),
        ],
    )
    rows = [json.loads(line) for line in models.read_bytes().splitlines()]
    for row in rows[:2]:
        row["predictions"]["t164-b"] = {"probabilities": _had(0.2, 0.2, 0.6)}
    rows[2]["predictions"]["t164-b"] = {"probabilities": _crs("1:0")}
    _write(models, rows)
    table = summarize(models, refs, primary="t164-b")["single_pick"]["combined"]["had"]
    assert table["n"] == 1
    assert table["sources"]["t164-b"]["hits"] == 0
    assert table["differences"]["market"]["difference"] == -1


def test_single_pick_intervals_follow_the_block_and_repeat(tmp_path):
    home, away = _had(0.6, 0.2, 0.2), _had(0.2, 0.2, 0.6)
    games = [
        (day.format(n), (1, 0) if n % 3 else (0, 1), home, away, away)
        for day, days in ((NOV, range(2, 30)), (DEC, range(5, 20)))
        for n in days
    ]
    first = _picks(tmp_path / "one", games)
    assert first == _picks(tmp_path / "two", games)
    for name in ("holdout", "combined"):
        pair = first[name]["had"]["differences"]["market"]
        low, high = pair["interval"]
        assert 0 < low <= pair["difference"] <= high
    fresh = first["fresh"]["had"]["differences"]["market"]
    assert fresh["difference"] > 0 and fresh["interval"] is None


@pytest.mark.parametrize("count", [299, 300])
def test_single_pick_fresh_limit_counts_all_games_including_unquoted(tmp_path, count):
    home = _had(0.6, 0.2, 0.2)
    games = [(DEC.format(n), (1, 0), home, home, home) for n in (5, 12)]
    games += [(DEC.format(13), (1, 0), home, home, None)] * (count - 2)
    summary = summarize(*_pick_run(tmp_path / "run", games), primary="t164-a")
    table = summary["single_pick"]["fresh"]["had"]
    assert table["n"] == 2
    for pair in table["differences"].values():
        assert pair["interval"] == ([0.0, 0.0] if count == 300 else None)


def test_single_pick_is_shown_apart_and_old_summaries_still_print(tmp_path):
    home = _had(0.5, 0.3, 0.2)
    games = [(NOV.format(n), (1, 0), home, _had(0.2, 0.3, 0.5), home) for n in (3, 10)]
    summary = summarize(*_pick_run(tmp_path / "run", games), primary="t164-a")
    text = render(summary, MANIFEST)
    start, stop = text.index("\n## 每场只猜一个"), text.index("\n## 分组")
    assert "| 留出 | 胜平负 | t148-v1 | 2 | 0.00 | 0.0% | 0 | +100.0 | [+100.0, +100.0] |" in text
    assert "| 留出 | 胜平负 | 新模型 t164-a | 2 | 2.00 | 100.0% | 0 | — | — |" in text
    assert text.count(" | 0 | — | — | — | — | — |") == 12
    del summary["single_pick"]
    assert render(summary, MANIFEST) == text[:start] + text[stop:]


def test_single_pick_command_leaves_the_finished_run_alone(tmp_path):
    home = _had(0.5, 0.3, 0.2)
    games = [(NOV.format(n), (1, 0), home, home, home) for n in (3, 10)]
    summary = summarize(*_pick_run(tmp_path / "run", games), primary="t164-a")
    (tmp_path / "run/summary.json").write_text(json.dumps(dict(selected="t164-a")))
    before = {path.name: path.read_bytes() for path in (tmp_path / "run").iterdir()}
    main([str(tmp_path / "run"), "--out", str(tmp_path / "table")])
    assert json.loads((tmp_path / "table/single_pick.json").read_bytes()) == summary["single_pick"]
    assert "| 合计 | 胜平负 | 竞彩赔率 | 2 |" in (tmp_path / "table/single_pick.md").read_text(
        "utf-8"
    )
    with pytest.raises(SystemExit):
        main([str(tmp_path / "run"), "--out", str(tmp_path / "run/table")])
    with pytest.raises(SystemExit):
        main([str(tmp_path / "run"), "--out", str(tmp_path / "run")])
    with pytest.raises(FileExistsError):
        main([str(tmp_path / "run"), "--out", str(tmp_path / "table")])
    assert {path.name: path.read_bytes() for path in (tmp_path / "run").iterdir()} == before


@pytest.mark.parametrize("extra", ["predictions", "references"])
def test_single_pick_command_rejects_unpaired_match_before_creating_output(tmp_path, extra):
    folder, out = tmp_path / "run", tmp_path / "new/table"
    home = _had(0.5, 0.3, 0.2)
    _pick_run(folder, [(NOV.format(3), (1, 0), home, home, home)])
    (folder / "summary.json").write_text(json.dumps(dict(selected="t164-a")))
    path = folder / f"{extra}.jsonl"
    row = json.loads(path.read_bytes())
    with path.open("ab") as stream:
        stream.write(_json({**row, "match_id": "extra"}))
    with pytest.raises(ValueError, match="^球队回放与独立对照没有按相同比赛编号对齐$"):
        main([str(folder), "--out", str(out)])
    assert not out.parent.exists()
