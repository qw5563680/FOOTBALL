"""T191-3. 合成样本，仅在临时目录对照开奖、还原库和记分板。"""

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from test_scoreboard_command import scoreboard_archive as scoreboard_archive
from test_scoreboard_score import NOW
from test_t191_sfc_draws_collect import ITEMS, evidence
from zucai import sfc_draws as draws
from zucai import sfc_draws_half as half
from zucai.scoreboard import command

WHEN = datetime(2026, 11, 1, tzinfo=UTC)
AVAILABLE = "2023-01-02T22:00:00.000000Z"


def seed(root, issue="23001", seq=1, **changes):
    archive = draws._Archive(root)
    item = dict(ITEMS[0], lotteryDrawNum=issue)
    row = draws._record(item, evidence())
    for i, game in enumerate(row["matches"], 1):
        game.update(seq=i, half="0:0")
    row["matches"][seq - 1].update(
        dict(
            date="2023-01-02",
            home="甲 队",
            home_short="甲",
            away="乙队",
            away_short="乙  简",
            score="2:1",
            result="3",
            half=None,
        )
        | changes
    )
    archive._remember(issue, row)
    archive.changed.add(draws._year(issue))
    archive.save()


def add_game(
    database, source="fd", *, kickoff="2023-01-02T19:00:00Z", score=(2, 1), ht=(1, 0), sides=(1, 2)
):
    with sqlite3.connect(database) as conn:
        conn.execute(
            "INSERT INTO matches VALUES(?,?,?,?,?,?)",
            (source + ":5", source, *sides, kickoff, source),
        )
        conn.execute(
            "INSERT INTO results VALUES(?,?,?,?,?,?)", (source + ":5", *score, *ht, AVAILABLE)
        )


@pytest.fixture
def case(tmp_path):
    db = tmp_path / "games.db"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE teams(id, name, aliases);
            INSERT INTO teams VALUES(1,'甲队','[]'), (2,'乙正名','["乙简"]'), (3,'丙队','[]');
            CREATE TABLE matches(match_id, source, home_team_id, away_team_id,
                                 kickoff_utc, result_provider);
            CREATE TABLE results(match_id,home_goals,away_goals,ht_home_goals,ht_away_goals,
                                 available_utc);
        """)
    return tmp_path, db, tmp_path / "sfc/draws-half.jsonl"


def summary(root, db):
    return draws.report(root, database=db)["半场比分待补"]


def test_half_roundtrip_preserves_official_files_and_prior_evidence(case):
    root, db, out = case
    seed(root, "23001", 11)
    seed(root, "22099", 4)
    add_game(db)
    original = {p: p.read_bytes() for p in [db, *out.parent.iterdir()]}
    half.fill(root, db, now=WHEN)
    filled = out.read_bytes()
    assert draws._lines(out) == [
        dict(
            issue_no=i,
            seq=s,
            half="1:0",
            source="fd",
            match_id="fd:5",
            result_available_utc=AVAILABLE,
            filled_at_utc=WHEN.isoformat(),
        )
        for i, s in [("22099", 4), ("23001", 11)]
    ]
    # A later agreeing source must not change the selected receipt.
    add_game(db, "apif")
    half.fill(root, db, now=WHEN + timedelta(days=1))
    assert out.read_bytes() == filled
    report = summary(root, db)
    assert report["官方没给"]["场数"] == report["已补"]["场数"] == 2
    assert report["已补"]["各来源"] == {"fd": 2}
    assert report["已补"]["各年"]["2022"]["各来源"] == {"fd": 1}
    assert report["比赛编号或来源变化"] == []
    assert report["还差"]["场数"] == 0
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE results SET ht_away_goals=1")
    half.fill(root, db)
    assert out.read_bytes() == filled
    report = summary(root, db)
    assert report["还差"]["原因"] == {"和库里对不上": 2}
    assert report["已补"]["场数"] == 0
    assert report["还差"]["各年"]["2023"]["原因"] == {"和库里对不上": 1}
    assert report["和库里对不上"][0]["half"] == "1:0"
    assert all(path.read_bytes() == raw for path, raw in original.items() if path != db)


@pytest.fixture
def filled_game(case):
    root, db, out = case
    seed(root)
    add_game(db)
    half.fill(root, db, now=WHEN)
    return root, db, out, out.read_bytes()


@pytest.mark.parametrize(
    ("match_id", "source"), [("apif:9", "apif"), ("fd:9", "fd"), ("fd:5", "apif")]
)
def test_recheck_same_half_keeps_first_source_and_lists_current_match(
    filled_game, match_id, source
):
    root, db, out, original = filled_game
    [saved] = draws._lines(out)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE matches SET match_id=?, result_provider=?", (match_id, source))
        conn.execute("UPDATE results SET match_id=?", (match_id,))
    half.fill(root, db, now=WHEN + timedelta(days=1))
    report = summary(root, db)
    assert report["已补"]["各来源"] == {"fd": 1}
    assert report["已补"]["各年"]["2023"]["场数"] == 1
    assert report["还差"]["场数"] == 0 and not report["还差"]["逐场"]
    assert report["和库里对不上"] == []
    current = dict(half="1:0", match_id=match_id, source=source, result_available_utc=AVAILABLE)
    assert report["比赛编号或来源变化"] == [{"saved": saved, "current": [current]}]
    assert out.read_bytes() == original


@pytest.mark.parametrize(
    ("change", "reason", "current"),
    [
        ("UPDATE results SET ht_away_goals=1", "半场比分变化", ["1:1"]),
        ("DELETE FROM matches", "库里没有这一场", []),
        ("UPDATE results SET home_goals=3", "全场比分对不上", []),
        ("UPDATE results SET ht_home_goals=NULL", "库里有但没有半场比分", []),
        (None, "几个来源半场比分不一样", []),
    ],
    ids=["different-half", "missing-match", "different-full", "missing-half", "conflict"],
)
def test_recheck_different_or_unverifiable_half_counts_as_missing(
    filled_game, change, reason, current
):
    root, db, out, original = filled_game
    if change is None:
        add_game(db, "apif", ht=(0, 1))
    else:
        with sqlite3.connect(db) as conn:
            conn.execute(change)
    half.fill(root, db)
    report = summary(root, db)
    assert report["已补"]["场数"] == 0
    assert report["还差"]["原因"] == {"和库里对不上": 1}
    assert report["还差"]["逐场"] == {"和库里对不上": {"23001": [1]}}
    [row] = report["和库里对不上"]
    assert row["reason"] == reason and row["half"] == "1:0"
    assert [c["half"] for c in row["current"]] == current
    assert report["比赛编号或来源变化"] == []
    assert out.read_bytes() == original


@pytest.mark.parametrize(
    ("kickoff", "ok"),
    [
        ("2022-12-31T23:59:59Z", False),
        ("2023-01-01T00:00:00Z", True),
        ("2023-01-03T23:59:59Z", True),
        ("2023-01-04T00:00:00Z", False),
    ],
)
def test_utc_window(case, kickoff, ok):
    root, db, out = case
    seed(root)
    add_game(db, kickoff=kickoff)
    before = db.read_bytes()
    half.fill(root, db)
    assert bool(draws._lines(out)) is ok
    assert db.read_bytes() == before


@pytest.mark.parametrize(
    ("game", "other", "reason"),
    [
        (None, None, "库里没有这一场"),
        ({"sides": (2, 1)}, None, "库里没有这一场"),
        ({"ht": (None, None)}, None, "库里有但没有半场比分"),
        ({"ht": (0, None)}, None, "库里有但没有半场比分"),
        ({"score": (3, 1)}, None, "全场比分对不上"),
        ({}, (0, 1), "几个来源半场比分不一样"),
        ({"ht": (3, 0)}, None, "半场比分比全场大"),
        ({"ht": (0, 2)}, None, "半场比分比全场大"),
    ],
)
def test_no_guessing(case, game, other, reason):
    root, db, out = case
    seed(root)
    if game is not None:
        add_game(db, **game)
    if other:
        add_game(db, "apif", ht=other)
    half.fill(root, db)
    assert not draws._lines(out)
    report = summary(root, db)
    assert report["还差"]["原因"] == {reason: 1}
    assert report["还差"]["逐场"][reason] == {"23001": [1]}


def approval():
    return dict(
        canonical="甲队",
        status="approved",
        approved_by="qw5563680",
        approved_utc="2026-12-23T10:00:00Z",
        approval_pr="https://github.com/qw5563680/FOOTBALL/pull/123",
        evidence=[
            dict(
                issue_no="23001",
                seq=1,
                side="home",
                date="2023-01-02",
                opponent="乙队",
                score="2:1",
                match_id="fd:5",
            )
        ],
    )


def test_unknown_names_and_only_approved_full_names_as_fallback(case, monkeypatch):
    root, db, out = case
    seed(root, home="甲队全名", home_short="甲短")
    seed(root, "23002", home="甲队全名", home_short="甲短", away="乙队全名", away_short="乙短")
    add_game(db)
    half.fill(root, db)
    assert not draws._lines(out)
    report = summary(root, db)
    assert report["还差"]["队名没认出"] == {"甲队全名": 2, "乙队全名": 1}
    assert report["还差"]["场数"] == 2
    assert report["还差"]["各年"]["2023"]["队名没认出"] == report["还差"]["队名没认出"]
    path = root / "合成-名字表.json"
    monkeypatch.setattr(half, "PATH", path)
    names = {
        "甲队全名": approval(),
        "乙队全名": dict(approval(), status="pending"),
        "乙队": approval(),
    }
    path.write_text(draws._dump(dict(version=1, names=names)), encoding="utf-8")
    half.fill(root, db)
    assert [r["issue_no"] for r in draws._lines(out)] == ["23001"]
    assert summary(root, db)["还差"]["队名没认出"] == {"乙队全名": 1}


@pytest.mark.parametrize(
    "bad",
    [
        "approved_by",
        "approved_utc",
        "approval_pr",
        "seq",
        "opponent",
        "match_id",
        "day",
        "score",
        "empty",
        "owner",
        "timestamp",
        "pr",
    ],
)
def test_whole_table_rejected(tmp_path, bad):
    path = tmp_path / "合成-名字表.json"
    entry = approval()
    if bad in entry:
        del entry[bad]
    elif bad == "empty":
        entry["evidence"] = []
    elif bad == "day":
        entry["evidence"][0]["date"] = "2023-02-29"
    elif bad == "owner":
        entry["approved_by"] = "other"
    elif bad == "timestamp":
        entry["approved_utc"] = "未知"
    elif bad == "pr":
        entry["approval_pr"] = "https://example.org/pull/12"
    else:
        del entry["evidence"][0][bad]
    path.write_text(
        draws._dump(dict(version=1, names={"甲": approval(), "乙": entry})), encoding="utf-8"
    )
    with pytest.raises(ValueError):
        half.load(path)


def test_missing_fields_and_cancelled_are_never_filled(case):
    root, db, out = case
    seed(root, date=None)
    seed(root, "23002", score=None)
    seed(root, "23003", score="*")
    seed(root, "23004", score=":")
    seed(root, "23005", result="*")
    add_game(db)
    half.fill(root, db)
    assert not draws._lines(out)
    assert summary(root, db)["还差"]["原因"] == {"记录里没有日期或比分": 2, "取消": 1}


@pytest.mark.parametrize("official", ["0:1", "1:0"])
def test_later_official_half_only_in_audit_wins(case, official):
    root, db, out = case
    seed(root)
    add_game(db)
    half.fill(root, db)
    old = out.read_bytes()
    games = draws.read_draws(root)["23001"]["matches"]
    new = [dict(games[0], half=official), *games[1:]]
    audit = dict(issue_no="23001", changes=dict(matches=dict(old=games, new=new)))
    draws._append(out.parent / "draws-audit.jsonl", [audit])
    half.fill(root, db)
    assert out.read_bytes() == old
    report = summary(root, db)
    assert report["官方后来给了"] == 1
    assert report["已补"]["场数"] == report["还差"]["场数"] == 0
    assert bool(report["与官方不同"]) == (official != "1:0")
    if official != "1:0":
        assert report["与官方不同"][0]["official"] == "0:1"
    out.unlink()
    half.fill(root, db)
    assert not draws._lines(out)


def test_scoreboard_continues_after_failure(scoreboard_archive, monkeypatch, caplog):
    def fail(archive, database, **kwargs):
        assert database.is_file()
        raise ValueError("合成失败")

    seed(scoreboard_archive)
    monkeypatch.setattr(half, "fill", fail)
    assert command.run(scoreboard_archive, as_of=NOW)["probability"]["total"]["n"] == 4
    assert "合成失败" in caplog.text
    assert (scoreboard_archive / "scoreboard/scoreboard.md").is_file()
    assert not (scoreboard_archive / "sfc/draws-half.jsonl").exists()


def test_official_annual_score_also_takes_precedence(case):
    root, db, out = case
    seed(root)
    add_game(db)
    half.fill(root, db)
    old = out.read_bytes()
    seed(root, half="2:1")
    half.fill(root, db)
    report = summary(root, db)
    assert out.read_bytes() == old
    assert report["官方没给"]["场数"] == report["已补"]["场数"] == 0
    assert report["与官方不同"][0]["official"] == "2:1"


def test_legacy_index_missing_and_damaged_year_rejected(case):
    root, db, out = case
    seed(root)
    add_game(db)
    state = out.parent / "draws-state.json"
    content = json.loads(state.read_bytes())
    del content["half_pending"]
    state.write_text(draws._dump(content), encoding="utf-8")
    half.fill(root, db)
    old = out.read_bytes()
    assert len(draws._lines(out)) == 1
    path = out.parent / "draws-2023.jsonl"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="SHA256"):
        half.fill(root, db)
    assert out.read_bytes() == old


def test_new_agreeing_sources_and_later_pending_receipts(case):
    root, db, out = case
    seed(root)
    add_game(db)
    add_game(db, "apif")
    add_game(db, "jc", ht=(None, None))
    half.fill(root, db, now=WHEN)
    [first] = draws._lines(out)
    assert first["half"] == "1:0"
    seed(root, "22099")
    half.fill(root, db, now=WHEN + timedelta(hours=1))
    second, old = draws._lines(out)
    assert second["issue_no"] == "22099"
    assert old == first
    assert second["filled_at_utc"] != old["filled_at_utc"]


def test_report_cli_checks_same_three_tables_without_editing_state(scoreboard_archive, capsys):
    from test_scoreboard_score import samples

    root = scoreboard_archive
    game = samples()[1]["jc:one"]
    seed(root, date=game["kickoff_utc"][:10], home=game["home"], away=game["away"], score="2:0")
    state = root / "sfc/draws-state.json"
    original = state.read_bytes()
    command.run(root, as_of=NOW)
    out = root / "sfc/draws-half.jsonl"
    assert out.is_file() and not out.read_bytes()
    draws.main(["report", "--archive", str(root)])
    report = json.loads(capsys.readouterr().out)["半场比分待补"]
    assert report["还差"]["原因"] == {"库里有但没有半场比分": 1}
    assert report["已补"]["各年"]["2023"]["场数"] == 0
    assert report == summary(root, root.parent / "seed.db")
    assert original == state.read_bytes()
    assert not out.read_bytes()
    results = root / "state/results.jsonl"
    results.write_bytes(results.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="results.jsonl"):
        draws.report(root)
    assert original == state.read_bytes()
