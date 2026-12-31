"""Monthly statements from synthetic, frozen scoreboard rows and official draws."""

import hashlib
import json
from pathlib import Path

import pytest

from test_daily_digest import NOW as DIGEST_AT
from test_daily_digest import digest_archive as digest_archive
from test_scoreboard_command import scoreboard_archive as scoreboard_archive
from zucai.daily_digest import generate
from zucai.scoreboard import command, monthly, monthly_render, monthly_sfc
from zucai.scoreboard.score import instant

AT = instant("2026-12-03T03:00:00Z")
NOV = "2026-11-30T15:59:59Z"
DEC = "2026-11-30T16:00:00Z"


def _save(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(content, ensure_ascii=False).encode()
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _game(n, kickoff=DEC, **changes):
    return (
        dict(
            record_id=str(n),
            match_id=f"jc:{n}",
            batch_id="early",
            generated_utc="2026-11-29T03:00:00Z",
            kickoff_utc=kickoff,
            league="合成杯",
            model_name="dixon-coles",
            model_version="v1",
            model_probabilities={"a": 0.4, "d": 0.4, "h": 0.2},
            market=None,
            home_goals=0,
            away_goals=0,
            actual="d",
        )
        | changes
    )


def _books(root, scored, markets=(), picks=()):
    folder = root / "scoreboard"
    folder.mkdir(exist_ok=True, parents=True)
    for name, rows in (("scored", scored), ("markets", markets), ("daily_picks", picks)):
        (folder / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def _read(root):
    return json.loads((root / "scoreboard/monthly.json").read_bytes())


def _outputs(root):
    return {
        p.relative_to(root): p.read_bytes()
        for p in (root / "scoreboard").rglob("*")
        if p.is_file() and "monthly" in str(p.relative_to(root))
    }


def test_latest_official_only_beijing_months_and_partial_markets(tmp_path):
    tied = dict(d=0.4, h=0.4, a=0.2)
    rows = [
        _game(1, NOV),
        _game(
            2,
            record_id="chosen",
            batch_id="b",
            generated_utc="2026-11-29T04:00:00Z",
            model_probabilities=tied,
            market=dict(probabilities={"h": 0.1, "d": 0.6, "a": 0.3}),
        ),
        _game(2),
        _game(3),
        _game(4, match_id="fd:4"),
        _game(5, validation_status="experimental_unadopted"),
    ]
    hit = dict(model_hit=True, baseline_hit=False)
    picks = [
        dict(
            kind="double", sale_day="2026-11-30", settlement=dict(status="void", return_per_100=100)
        ),
        dict(
            kind="single",
            sale_day="2026-12-01",
            settlement=dict(status="won", return_per_100=135.5),
        ),
        dict(kind="every", sale_day="2026-11-30", settlement=None),
    ]
    _books(
        tmp_path,
        rows,
        [
            dict(record_id="chosen", score=hit | dict(top_five_hit=True), half_full_time=hit),
            dict(record_id="2", half_full_time=hit),
            dict(record_id="3", score=hit),
        ],
        picks,
    )
    names = [
        dict(match_id="jc:2", batch_id=b, home=name, away="客队")
        for b, name in [("b", "新队名"), ("early", "错名")]
    ]
    monthly.update(tmp_path, names, AT)
    original = _outputs(tmp_path)
    monthly.update(tmp_path, list(reversed(names)), AT)
    assert original == _outputs(tmp_path)
    doc = _read(tmp_path)
    assert doc["bet_allowed"] is False and doc["excluded_non_jc"] == 1
    assert len(doc["sha256"]) == 3
    nov, dec = [doc["months"][k] for k in ("2026-11", "2026-12")]
    assert nov["count"] == nov["hits"] == 1
    assert dec["count"] == 2 and dec["hits"] == 1 and dec["draw_picks"] == 1
    assert dec["models"][0]["name"] == "dixon-coles"
    assert dec["market"] == dict(
        count=1, hits=0, market_hits=1, disagree=1, ours=0, theirs=1, neither=0
    )
    assert dec["markets"]["half_full_time"]["count"] == 1
    assert nov["picks"]["double"]["stake"] == nov["picks"]["double"]["returned"] == 0
    assert dec["picks"]["single"]["returned"] == 135.5
    detail = (tmp_path / "scoreboard/monthly/2026-12.md").read_text()
    assert "新队名" in detail and "错名" not in detail and "场次少，看不出什么" in detail
    overview = (tmp_path / "scoreboard/monthly.md").read_text()
    assert overview.index("2026-12.md") < overview.index("2026-11.md")
    chapter = "\n".join(monthly_render.section(tmp_path, AT, None))
    assert "半全场" in chapter and "各 2 场" not in chapter and "%" not in chapter


def _freeze(
    root,
    issue,
    end=DEC,
    *,
    name="a",
    generated="2026-11-29T00:00:00Z",
    published="2026-11-30T10:00:00Z",
    combo=True,
    change=None,
    diffs=(),
):
    folder = root / "sfc" / issue / "history" / name
    rows = [dict(seq=i, match_id=f"jc:{i}") for i in range(1, 15)]
    if change:
        rows[0].update(change)
    report = dict(
        issue_no=issue,
        rows=rows,
        source=dict(official_verification=dict(differences=diffs)),
        combo=dict(selections=[["h", "d"]] * 7 + [["h"]] * 7, lines=128) if combo else None,
    )
    digest = _save(folder / "sfc.json", report)
    _save(
        folder / "manifest.json",
        dict(
            files={"sfc.json": digest},
            generated_utc=generated,
            sale_end_utc=end,
            sale_state="published_before_deadline",
            publication_evidence={"commit": "a"},
            published_utc=published,
        ),
    )
    return folder


def _draw(issue, result="3" * 14, first=1):
    def prize(level, amount, count=1):
        return dict(level=level, amount=str(amount), count=str(count), total=str(amount * count))

    return dict(
        issue_no=issue,
        result=result,
        sale_end="2026-12-01 00:00:00",
        matches=[dict(seq=i, infohub_match_id=i, score="1:0", half="0:0") for i in range(1, 15)],
        prizes_sfc=[prize("一等奖", 6996 if first else 0, first), prize("二等奖", 166)],
        prizes_rj=[prize("任选9场", 123)],
        pool_sfc=0,
        sales_sfc=20000,
        sales_rj=20000,
    )


def _draws(root, *draws):
    raw = "".join(json.dumps(d) + "\n" for d in draws).encode()
    (root / "sfc/draws-2026.jsonl").write_bytes(raw)
    _save(
        root / "sfc/draws-state.json",
        dict(years={"2026": dict(sha256=hashlib.sha256(raw).hexdigest(), count=len(draws))}),
    )


def _nine(report):
    return dict(lines=1, selections=[dict(seq=i, outcomes=["h"]) for i in range(1, 10)])


def test_no_next_month_page_until_beijing_midnight(tmp_path):
    _books(tmp_path, [_game(1)])
    _freeze(tmp_path, "27001", end="2027-01-01T09:00:00Z")
    page = tmp_path / "scoreboard/monthly/2027-01.md"
    index = tmp_path / "scoreboard/monthly.md"
    monthly.update(tmp_path, [], instant("2026-12-31T15:59:59Z"))
    assert set(_read(tmp_path)["months"]) == {"2026-12"}
    assert not page.exists() and "2027-01" not in index.read_text()
    monthly.update(tmp_path, [], instant("2026-12-31T16:00:00Z"))
    assert set(_read(tmp_path)["months"]) == {"2026-12", "2027-01"}
    assert page.is_file() and "2027-01" in index.read_text()
    assert "2027-01-01 至 2027-01-01" in page.read_text()


def test_published_edition_and_real_grading(tmp_path, monkeypatch):
    monkeypatch.setattr(monthly_sfc, "pick_nine_multi_plan", _nine)
    _books(tmp_path, [])
    _freeze(tmp_path, "26161", NOV)
    _freeze(tmp_path, "26162", name="1", generated="2026-11-30T09:00:00Z")
    # Neither the earlier issue copy with a higher run number nor the late copy is opened.
    _freeze(tmp_path, "26162", name="9").joinpath("sfc.json").unlink()
    _freeze(tmp_path, "26162", name="10", generated="2026-11-30T12:00:00Z", published=DEC).joinpath(
        "sfc.json"
    ).unlink()
    _freeze(tmp_path, "26163", combo=False)
    _freeze(tmp_path, "26164")
    _freeze(tmp_path, "26165")
    _draws(
        tmp_path,
        _draw("26161", "3" * 13 + "0"),
        _draw("26162"),
        _draw("26163", "*1" + "3" * 12),
        _draw("26164", "**" + "3" * 12, first=0),
    )
    monthly.update(tmp_path, [], AT)
    doc = _read(tmp_path)
    assert "sfc/draws-2026.jsonl" in doc["sha256"]
    nov, dec = [doc["months"][k]["sfc"] for k in ("2026-11", "2026-12")]
    assert nov["sfc"]["returned"] == 166
    assert dec["sfc"]["count"] == 2 and dec["sfc"]["cost"] == 512
    assert dec["nine"]["count"] == 3 and dec["nine"]["draw_misses"] == 1
    issue = {r["issue"]: r for r in dec["issues"]}
    assert issue["26162"]["sfc"]["returned"] == 6996 + 7 * 166
    assert issue["26164"]["sfc"]["first"] == 4
    assert issue["26164"]["sfc"]["estimated"]
    assert issue["26163"]["sfc"] is None and issue["26163"]["nine"]["misses"] == 1
    assert issue["26165"]["pending"]
    page = (tmp_path / "scoreboard/monthly/2026-12.md").read_text()
    for text in ["2 场取消，算对", "官方那期没人中一等奖，少算了这一笔", "还没开奖", "没有方案"]:
        assert text in page


@pytest.mark.parametrize(
    ("change", "diffs"),
    [
        ({"seq": 2}, []),
        ({"match_id": "jc:400"}, []),
        (None, [dict(field="home", status="conflict")]),
    ],
)
def test_mismatch_excludes_both_games(tmp_path, monkeypatch, change, diffs):
    monkeypatch.setattr(monthly_sfc, "pick_nine_multi_plan", _nine)
    _books(tmp_path, [_game(1)])
    _freeze(tmp_path, "26161", change=change, diffs=diffs)
    _draws(tmp_path, _draw("26161"))
    monthly.update(tmp_path, [], AT)
    block = _read(tmp_path)["months"]["2026-12"]["sfc"]
    assert block["skipped"] and not block["sfc"]["count"] and not block["nine"]["count"]


@pytest.mark.parametrize("bad", ["report", "draw"])
def test_only_draw_section_is_lost(tmp_path, bad):
    _books(tmp_path, [_game(1)])
    folder = _freeze(tmp_path, "26161")
    _draws(tmp_path, _draw("26161"))
    file = folder / "sfc.json" if bad == "report" else tmp_path / "sfc/draws-2026.jsonl"
    file.write_bytes(b"{}")
    monthly.update(tmp_path, [], AT)
    data = _read(tmp_path)["months"]["2026-12"]
    assert "sfc" not in data and data["count"] == 1
    assert (
        "开奖记录读不出来，这一块没出" in (tmp_path / "scoreboard/monthly/2026-12.md").read_text()
    )


def test_digest_identical_without_valid_record(digest_archive, tmp_path):
    path = digest_archive / "scoreboard/monthly.json"

    def render(folder="daily"):
        return generate(
            digest_archive, tmp_path / folder, now=DIGEST_AT, run_id="offline-1"
        ).read_bytes()

    original = render()
    path.write_bytes(b"{")
    assert render() == original
    _save(
        path, dict(schema_version=1, as_of_utc=DIGEST_AT.isoformat(), bet_allowed=False, months={})
    )
    assert render() == original
    trial = tmp_path / "only-for-monthly"
    _books(trial, [_game(1, "2026-11-02T04:00:00Z")])
    monthly.update(trial, [], DIGEST_AT)
    path.write_bytes((trial / "scoreboard/monthly.json").read_bytes())
    chapter = "\n".join(monthly_render.section(digest_archive, DIGEST_AT, None))
    assert "11 月" in chapter and "十四场" not in chapter
    extended = render("with-monthly")
    assert extended.count(chapter.encode()) == 1
    assert extended.replace((chapter + "\n").encode(), b"") == original


def test_replay_and_failed_publication_keep_last_record(scoreboard_archive, monkeypatch, caplog):
    root = scoreboard_archive
    command.run(root, as_of="2026-11-05T00:00:00Z")
    command.run(root, replay_days=1)
    assert not _outputs(root)
    command.run(root)
    original = _outputs(root)
    assert len(original) >= 3
    command.run(root, replay_days=1)
    assert _outputs(root) == original
    replace = Path.replace

    def fail(source, target):
        if target.name == "monthly.json" and not source.name.endswith(".bak"):
            raise OSError("offline monthly test")
        return replace(source, target)

    monkeypatch.setattr(Path, "replace", fail)
    assert command.run(root)["bet_allowed"] is False
    assert _outputs(root) == original and "每月战绩" in caplog.text
