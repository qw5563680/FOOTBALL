"""The approved season sheet and temporary, time-stamped league rulings."""

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest

from test_t157_replay import WINDOWS
from test_t196_standings import GAMES, KEY, SOURCE, controls, match
from test_train_output_t16 import training_db as training_db
from zucai.predict.base import utc
from zucai.predict.goal_pricing import league_standings as ls
from zucai.predict.goal_pricing import t157_replay, t164_replay


def test_all_36_rules_and_members_match_evidence():
    zones = ls.read_league_zones()
    sheet = Path(__file__).resolve().parents[1] / "docs/tasks/T196-evidence.md"
    seen = set()
    for line in sheet.read_text(encoding="utf8").splitlines():
        if line.startswith("### "):
            league = line[4:].split("（")[0]
            if league.startswith("日职"):
                break
        if not line.startswith("| "):
            continue
        cells = [x.strip() for x in line.split("|")[1:-1]]
        if not cells[0].isdigit():
            continue
        key = league, cells[0]
        z = zones[key]
        if len(cells) == 3:
            if league == "美职":
                assert tuple("、".join(g) + f"（{len(g)}）" for g in z.members) == tuple(cells[1:])
            continue
        assert key not in seen
        seen.add(key)
        assert z.teams == int(cells[1])
        assert z.regular_only == (league in {"芬超", "美职"})
        assert (z.europe_slots, z.europe_ceiling, z.relegation_slots) == tuple(
            map(int, cells[-5:-2])
        )
        assert z.evidence == tuple(u.strip() for u in cells[-2].split("；"))
        if league in {"芬超", "丹超", "韩职"}:
            assert z.format == "split"
            assert (z.after, z.rounds) == (int(cells[2]), int(cells[5]))
            assert (z.groups, z.group_rounds) == tuple(
                tuple(map(int, s.split("、"))) for s in cells[3:5]
            )
            names = {"goals": "进球数", "difference": "净胜球"}
            assert "、".join(names[t] for t in z.tiebreak) == cells[6]
        elif league == "美职":
            assert z.format == "conferences" and z.rounds == int(cells[3])
            assert z.leader == cells[4].strip("`")
            assert tuple(map(len, z.members)) == tuple(map(int, cells[2].split("、")))
        else:
            assert z.format == "fixed" and z.rounds == int(cells[2])
    assert len(seen) == 36


def test_j1_special_season_is_the_only_shootout_rule():
    zones = ls.read_league_zones()
    assert {key for key, zone in zones.items() if zone.shootout_points} == {("日职", "2026T")}
    assert zones["日职", "2026T"] == ls.LeagueZone(
        teams=20,
        rounds=18,
        europe_slots=0,
        europe_ceiling=0,
        relegation_slots=0,
        regular_only=False,
        evidence=("https://en.wikipedia.org/wiki/J1_100_Year_Vision_League",),
        format="conferences",
        members=(
            (
                "东京",
                "东京绿茵",
                "千叶市原",
                "川崎前锋",
                "柏太阳神",
                "横滨水手",
                "水户蜀葵",
                "浦和红钻",
                "町田泽维",
                "鹿岛鹿角",
            ),
            (
                "京都",
                "冈山绿雉",
                "名古屋鲸",
                "大阪樱花",
                "大阪钢巴",
                "广岛三箭",
                "神户胜利",
                "福冈黄蜂",
                "长崎航海",
                "清水鼓动",
            ),
        ),
        leader="conference",
        shootout_points=(2, 1),
    )
    assert ("日乙", "2026T") not in zones


def _write(path, **data):
    path.write_text(json.dumps(dict(schema_version=1, **data)), encoding="utf8")
    return path


BASE = dict(
    teams=4,
    rounds=3,
    europe_slots=1,
    europe_ceiling=1,
    relegation_slots=0,
    regular_only=True,
    evidence=[SOURCE],
    format="fixed",
)
SPLIT = dict(
    BASE,
    format="split",
    after=3,
    groups=[2, 2],
    group_rounds=[2, 1],
    rounds=5,
    tiebreak=["goals", "difference"],
)
CONF = dict(
    BASE,
    format="conferences",
    leader="conference",
    members=[["A", "D"], ["B", "C"]],
    europe_slots=0,
    europe_ceiling=0,
)


def read(tmp_path, entry, changes=()):
    path = _write(tmp_path / "zones.json", leagues={KEY[0]: {KEY[1]: entry}})
    adjust = _write(tmp_path / "adjust.json", adjustments=changes)
    return ls.read_league_zones(path, adjustments_path=adjust)[KEY]


@pytest.mark.parametrize("entry", [BASE, SPLIT, CONF])
def test_format_fields_are_strict(tmp_path, entry):
    zone = read(tmp_path, entry)
    if entry == CONF:
        assert controls(GAMES[:2], 1, 4, zone)["europe_pressure"] is None
    for remove in entry:
        with pytest.raises(ValueError):
            read(tmp_path, {k: v for k, v in entry.items() if k != remove})
    for bad in (
        dict(extra=1),
        dict(rounds=0),
        dict(rounds=True),
        dict(europe_slots=-1),
        dict(format="other"),
        dict(evidence=["http://example.com"]),
    ):
        with pytest.raises(ValueError):
            read(tmp_path, dict(entry, **bad))


@pytest.mark.parametrize(
    ("source", "bad"),
    [
        (BASE, dict(rounds=2)),
        (SPLIT, dict(after=4, rounds=6)),
        (SPLIT, dict(groups=[1, 3])),
        (SPLIT, dict(groups=[2, 3])),
        (SPLIT, dict(after=0)),
        (SPLIT, dict(rounds=6)),
        (SPLIT, dict(group_rounds=[2, False])),
        (SPLIT, dict(group_rounds=[2, 0])),
        (SPLIT, dict(teams=6, groups=[3, 3], after=5, rounds=7)),
        (SPLIT, dict(tiebreak=["goals", "goals"])),
        (CONF, dict(members=[["A", "B"], ["B", "D"]])),
        (CONF, dict(members=[["A", "A"], ["B", "D"]])),
        (CONF, dict(members=[["A", "B"], ["C"]])),
        (CONF, dict(europe_ceiling=2)),
        (CONF, dict(leader="local")),
        (CONF, dict(members=[["A", "B"], ["C", ""]])),
    ],
)
def test_invalid_format_numbers_and_lists(tmp_path, source, bad):
    with pytest.raises(ValueError):
        read(tmp_path, dict(source, **bad))


AT = "2026-09-08T12:00:00Z"
BEFORE = "2026-09-08T11:59:59Z"
LATER = "2026-09-09T12:00:00Z"
COMMON = dict(league=KEY[0], season=KEY[1], note="测试", effective_utc=AT, evidence=[SOURCE])
RESULT = dict(
    COMMON,
    kind="result",
    match_id="m1",
    home="A",
    away="D",
    kickoff_utc=GAMES[0]["kickoff_utc"],
    home_goals=0,
    away_goals=3,
)
POINTS = dict(COMMON, kind="points", team="A", points=-2)


@pytest.mark.parametrize(
    "change",
    [
        dict(RESULT, home="D"),
        dict(RESULT, home_goals=-1),
        dict(RESULT, away_goals=True),
        dict(RESULT, kickoff_utc="2026-09-01"),
        dict(RESULT, effective_utc="2026-09-01T12:00+01:00"),
        dict(RESULT, league="未知"),
        dict(RESULT, season="2526"),
        dict(RESULT, kind="cancel"),
        dict(RESULT, note=""),
        dict(POINTS, points=0),
        dict(POINTS, points=1.5),
        dict(POINTS, points=True),
        dict(POINTS, other=1),
        dict(POINTS, evidence=[]),
        dict(RESULT, evidence=["http://example.org"]),
        {k: v for k, v in RESULT.items() if k != "match_id"},
    ],
)
def test_invalid_rulings(tmp_path, change):
    with pytest.raises(ValueError):
        read(tmp_path, BASE, [change])


def test_effective_clock_latest_result_cumulative_points_and_no_mutation(tmp_path):
    changes = [
        dict(RESULT, effective_utc=LATER, home_goals=1, away_goals=1),
        dict(POINTS, effective_utc=LATER),
        RESULT,
        POINTS,
    ]
    zone = read(tmp_path, dict(BASE, rounds=6), changes)
    rows = [dict(GAMES[0], match_id="also"), *GAMES[:2]]
    original = deepcopy(rows)
    assert [controls(rows, 1, 2, zone, at=t)["points"] for t in [BEFORE, AT, LATER]] == [3, -2, -3]
    assert controls(rows, 1, 2, zone)["played"] == 1
    assert controls(rows[:-2] + [rows[-1]], 1, 2, zone, at=AT)["points"] == -2
    clocks, snapshots = ls.LeagueTables(rows, {KEY: zone})._checkpoints[KEY]
    assert clocks[-2:] == [(utc(AT), 0), (utc(LATER), 0)]
    club = next(c for c in snapshots[-2] if c.team == 1)
    assert (club.scored, club.conceded) == (0, 3)
    assert rows == original


def test_missing_result_restored_in_kickoff_order_and_split_with_adjusted_points(tmp_path):
    rows = GAMES[1:] + [match(7, 2, 1)]
    original = deepcopy(rows)
    change = dict(RESULT, home_goals=1, away_goals=0)
    zone = read(tmp_path, SPLIT, [change])
    assert controls(rows, 1, 2, zone, at=BEFORE) is None
    assert controls(rows, 1, 2, zone, at=AT) == controls(
        [*GAMES, rows[-1]], 1, 2, read(tmp_path, SPLIT)
    )
    assert rows == original
    revised = read(tmp_path, SPLIT, [dict(POINTS, points=-7)])
    assert controls(GAMES, 1, 2, revised, at=BEFORE)["rank"] == 1
    assert controls(GAMES, 1, 2, revised, at=AT)["rank"] == 3
    assert controls([*GAMES, rows[-1]], 1, 2, revised, at=AT) is None


def test_ignore_missing_and_ambiguous_names_and_respect_result_cutoff(tmp_path):
    rows = [GAMES[0], dict(GAMES[1], home="A")]
    missing = dict(RESULT, match_id="new", kickoff_utc="2026-09-05T10:00Z")
    zone = read(
        tmp_path,
        BASE,
        [missing, dict(missing, home="missing"), POINTS, dict(POINTS, team="missing")],
    )
    assert controls(rows, 1, 2, zone) == controls(rows, 1, 2, read(tmp_path, BASE))
    # A future second identity must not change the interpretation of an earlier penalty.
    later = dict(match(9, 2, 3), home="A")
    rows = [*GAMES[:2], later]
    zone = read(tmp_path, BASE, [POINTS])
    assert controls(rows, 1, 2, zone, at=AT)["points"] == 1
    assert controls(rows, 1, 2, zone, at=later["available_utc"])["points"] == 1


def test_replay_fingerprints_and_mid_run_change(tmp_path, monkeypatch, training_db):
    path = _write(tmp_path / "changes.json", adjustments=[])
    monkeypatch.setattr(ls, "ADJUSTMENTS_PATH", path)
    monkeypatch.setattr(t164_replay, "ADJUSTMENTS_PATH", path)
    monkeypatch.setattr(t164_replay, "SOURCE_ROOT", tmp_path)
    monkeypatch.setattr(t164_replay, "BASELINE_FILE", _write(tmp_path / "baseline.json"))
    monkeypatch.setattr(t164_replay, "ZONES_PATH", _write(tmp_path / "zones.json"))
    for name in [
        "state/stats_rows_manifest.json",
        "state/audit/injuries_ingest_audit.csv",
        "state/audit/stats_ingest_audit.csv",
        "feed_manifest.json",
        "state/stats_coverage.json",
    ]:
        f = tmp_path / name
        f.parent.mkdir(exist_ok=True, parents=True)
        f.write_bytes(b"{}")
    monkeypatch.setattr(t164_replay.subprocess, "check_output", lambda *a, **k: b"test")

    def snapshot():
        return t164_replay._snapshot(
            training_db, tmp_path, tmp_path / "baseline.json", tmp_path / "zones.json"
        )["code_files_sha256"]

    first = snapshot()
    for i in (1, 2):
        out = tmp_path / f"run{i}"
        if i == 2:
            path.write_bytes(path.read_bytes() + b"\n")
        t157_replay.run(training_db, out, **WINDOWS)
        manifest = json.loads((out / "manifest.json").read_bytes())
        assert (
            snapshot()[path.name]
            == manifest["league_adjustments_sha256"]
            == sha256(path.read_bytes()).hexdigest()
        )
    assert first[path.name] != snapshot()[path.name]
    render = t157_replay.render

    def changed(*args, **kwargs):
        path.write_bytes(path.read_bytes() + b" ")
        return render(*args, **kwargs)

    monkeypatch.setattr(t157_replay, "render", changed)
    with pytest.raises(ValueError, match="输入发生变化"):
        t157_replay.run(training_db, tmp_path / "invalid", **WINDOWS)
    assert not (tmp_path / "invalid").exists()
