"""T237-2. All fixtures, captures and approvals in this module are synthetic."""

import csv
import json
import re
import sqlite3
from datetime import UTC, date, datetime, timedelta

import pytest

from zucai import identity_crosscheck as checks
from zucai.apif_identity_metrics import FIELDS
from zucai.cloud_feeds import STATE_FILE
from zucai.db import get_engine, init_db
from zucai.identity_inventory import inventory
from zucai.identity_review import write_review

WHEN = datetime(2025, 1, 10, tzinfo=UTC)
ALIASES = {"荷甲": {str(i): dict(status="auto_verified", canonical=f"合成{i}") for i in (1, 2)}}


def stamp(hour):
    return (WHEN + timedelta(hours=hour)).isoformat()


@pytest.fixture
def sample(tmp_path, monkeypatch):
    path = tmp_path / "local.db"
    engine = get_engine(path)
    init_db(engine)
    engine.dispose()
    monkeypatch.setattr(checks, "REGISTRY", tmp_path / "decisions.json")
    with sqlite3.connect(path) as db:
        db.executemany(
            "INSERT INTO teams VALUES(?,?,?)",
            [(i, f"合成{i}", json.dumps([f"apif:荷甲:team:{i}"])) for i in range(1, 6)],
        )
        db.execute("INSERT INTO teams VALUES (6, 'apif:team:1','[]')")
        db.execute("INSERT INTO teams VALUES (7, 'apif:team:7','[]')")
        db.commit()
        yield db, path
    db.close()


def game(db, mid, h=1, a=2, hour=0, league="荷甲", status="finished", linked=None, result=True):
    db.execute(
        """INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,
        kickoff_utc,status,counterpart_id) VALUES(?,?,?,?,?,?,?,?)""",
        (mid, mid.split(":")[0], league, h, a, stamp(hour), status, linked),
    )
    if result:
        db.execute("INSERT INTO results(match_id,home_goals,away_goals) VALUES(?,1,1)", (mid,))


def capture(path, mid, h=1, a=2, hour=0, league="荷甲", home="FC Höme", away="South", season=2025):
    target = path.parent / "state/audit/apif_identity_matches.csv"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", newline="") as out:
        writer = csv.DictWriter(out, FIELDS)
        if out.tell() == 0:
            writer.writeheader()
        writer.writerow(
            dict(
                provider_match_id=mid,
                home_provider_id=h,
                away_provider_id=a,
                kickoff_utc=stamp(hour),
                league=league,
                season=season,
                home=home,
                away=away,
            )
        )


def run(sample, aliases=ALIASES, excluded=()):
    db, path = sample
    state = inventory(db, aliases)
    state.excluded.update(dict.fromkeys(excluded))
    return checks.inspect(db, path, state)


def test_four_checks_daily_csv_and_exact_owner_rulings(sample):
    db, path = sample
    capture(path, 1)
    capture(path, 2, league="法甲", a=5, away="West")
    capture(path, 3, h=4, home="Home CF")
    game(db, "apif:1")
    game(db, "fd:9", 1, 3, 96)
    db.commit()
    before = path.read_bytes()
    today = date(2025, 1, 12)
    write_review(path, today, apif_aliases=ALIASES, fdorg_aliases={}, fd_aliases={})
    assert re.fullmatch(STATE_FILE, checks.FILE)
    target = path.parent / checks.FILE
    first = target.read_bytes()
    write_review(path, today, apif_aliases=ALIASES, fdorg_aliases={}, fd_aliases={})
    assert target.read_bytes() == first
    assert path.read_bytes() == before
    rows = list(csv.DictReader(first.decode().splitlines()))
    assert {r["kind"] for r in rows} == {
        "跨国或跨洲",
        "同国同名不同号",
        "别的来源有而接口没有",
        "在用对照对不上",
    }
    assert all(json.loads(r["evidence"]) and r["day"] == today.isoformat() for r in rows)
    assert [(r["kind"], r["key"]) for r in rows] == sorted((r["kind"], r["key"]) for r in rows)
    decisions = [
        dict(
            kind=r["kind"],
            key=json.loads(r["key"]),
            decision="是" if i == 0 else "不是",
            status="approved",
            approved_by="qw5563680",
            approved_utc=stamp(20),
            approval_pr="https://github.com/qw5563680/FOOTBALL/pull/123",
            reason="合成复核",
            evidence=[{"kind": "合成"}],
        )
        for i, r in enumerate(rows)
    ]
    next(d for d in decisions if d["kind"] == "同国同名不同号")["decision"] = "同一家、换过号、不并"

    def save():
        checks.REGISTRY.write_text(json.dumps(dict(version=1, decisions=decisions)))

    save()
    counts, pending = run(sample)
    assert not pending and sum(counts["pending"].values()) == 0
    write_review(path, today, apif_aliases=ALIASES, fdorg_aliases={}, fd_aliases={})
    assert len(target.read_text().splitlines()) == 1
    assert path.read_bytes() == before
    capture(path, 5, h=8, home="FC Home")
    assert [r["kind"] for r in run(sample)[1]] == ["同国同名不同号"]
    decisions.append(decisions[0])
    save()
    with pytest.raises(ValueError):
        run(sample)
    decisions.pop()
    decisions[0].pop("approved_utc")
    save()
    with pytest.raises(ValueError):
        run(sample)


def test_country_and_name_exceptions_and_reversed_witness(sample):
    db, path = sample
    game(db, "apif:1")
    game(db, "fd:2", 2, 1, 36)
    capture(path, 1, hour=240)
    capture(path, 3, league="荷乙", home="Home")
    capture(path, 4, league="国际友谊赛", away="Away")
    capture(path, 5, league="法甲", h=4, a=5)
    capture(path, 6, h=3, a=1, home="Home CF", away="FC Höme")
    counts, rows = run(sample)
    assert not rows
    assert counts["distinct"] == 1
    assert counts["bindings"]["对得上"] == 2
    assert counts["other_matches"]["两队相同"] == 1


def test_distinct_proof_must_cover_every_pair_in_same_season_and_round(sample):
    db, path = sample
    for i in (1, 2, 3):
        capture(
            path,
            i,
            i,
            10 + i,
            home="AFC Assyríska",
            away=f"Other {i}",
            season=2024 if i == 1 else 2025,
        )
        game(db, f"apif:{i}", i, 5, hour=100 * i)
        db.execute(
            """INSERT INTO match_rounds
            (match_id,provider,provider_match_id,round_label,via,captured_utc)
            VALUES(?, 'apif', ?, 'Round 1', 'own_row', ?)""",
            (f"apif:{i}", str(i), stamp(0)),
        )
    counts, rows = run(sample)
    assert counts["pending"]["同国同名不同号"] == 1 and counts["distinct"] == 0
    assert json.loads(rows[0]["key"])[-1] == ["1", "2", "3"]
    capture(path, 7, 1, 2, home="Assyriska", away="Assyriska")
    assert run(sample)[0]["distinct"] == 0
    capture(path, 8, 1, 3, home="Assyriska", away="Assyriska")
    assert run(sample)[0]["distinct"] == 1


@pytest.mark.parametrize(
    "hours,src,other,expected",
    [
        (48, "apif", 3, 0),
        (47, "apif", 3, 1),
        (36, "fd", 2, 0),
        (37, "fd", 2, 2),
        (3, "fd", 3, 0),
        (4, "fd", 3, 1),
        (3, "apif", 2, 0),
        (3, "apif", 3, 1),
    ],
)
def test_finish_pairs_include_unmerged_half_only_for_short_rest(
    sample, hours, src, other, expected
):
    db, _ = sample
    game(db, "apif:1", 6)
    game(db, f"{src}:2", other, 1, hours)
    counts, _ = run(sample)
    assert counts["pending"]["相隔不到48小时"] == expected
    assert counts["pending"]["同场重复"] == 0
    assert counts["pending"]["三小时内对手不同"] == int(other == 2 and hours <= 3)


@pytest.mark.parametrize(
    "reason", ["linked", "side_link", "excluded", "no_result", "cancelled", "scheduled"]
)
def test_short_rest_requires_two_distinct_finished_results(sample, reason):
    db, _ = sample
    game(db, "apif:1", 7, 2, linked="fd:2" if reason == "linked" else None)
    game(
        db,
        "fd:2",
        7,
        3,
        25,
        status=reason if reason in ("cancelled", "scheduled") else "finished",
        result=reason != "no_result",
    )
    if reason == "side_link":
        db.execute(
            "INSERT INTO result_source_links VALUES('apif:1','fd:2',?,'荷甲',7,3,?,?)",
            (stamp(0), stamp(0), stamp(25)),
        )
    counts, _ = run(sample, excluded={"apif:1"} if reason == "excluded" else ())
    assert not counts["pending"]["相隔不到48小时"]


def test_friendly_totals_duplicates_and_temporary_only(sample):
    db, _ = sample
    game(db, "apif:1", 7, 2, 0, "国际友谊赛")
    game(db, "apif:2", 7, 3, 39, "国际友谊赛")
    game(db, "apif:3", 2, 7, 3, "世预赛", status="scheduled")
    game(db, "apif:4", 2, 7, 2, "世预赛", status="cancelled")
    counts, rows = run(sample)
    assert counts["friendly"] == counts["under40"] == counts["friendly40"] == 1
    assert counts["pending"]["相隔不到48小时"] == 1
    assert counts["pending"]["同场重复"] == 1
    assert [r["kind"] for r in rows] == ["同场重复"]


def test_merged_bindings_and_split_partition(sample):
    db, _ = sample
    db.execute(
        "UPDATE teams SET aliases=? WHERE id=1",
        (json.dumps(["apif:荷甲:team:1", "apif:荷乙:team:55"]),),
    )
    for i, league in enumerate(("荷甲", "荷乙", "荷兰杯", "法甲", "英超", "俱世界杯")):
        game(db, f"apif:{i}", 6, 2, 100 * i, league)
    before = inventory(db, ALIASES).counts()
    counts, _ = run(sample, excluded={"apif:4"})
    split = counts["split_groups"]
    assert split["total"] == sum(split["classes"].values()) == 6
    assert split["classes"] == {"程序自己认待并": 1, "规矩挡着": 3, "要人看": 1, "登记了排除": 1}
    assert split["blocked"] == {"国别不符": 1, "类别": 1, "全球性赛事": 1}
    assert split["manual"] == {"轮次不知道": 1}
    assert sum(split["blocked"].values()) == split["classes"]["规矩挡着"]
    assert sum(split["manual"].values()) == split["classes"]["要人看"]
    assert counts["pending"]["正式球队绑多个编号"] == 1
    assert not counts["audit_present"]
    assert before == inventory(db, ALIASES).counts()
    assert before["matches"] == 6 and before["identities"] == 1


def test_opponent_pairs_and_one_side_are_independent_of_confirmed_mapping(sample):
    db, path = sample
    capture(path, 10, 1, 5)
    capture(path, 11, 1, 2, hour=96)
    game(db, "fd:1", 1, 2)
    game(db, "apif:2", 1, 5, 3)
    game(db, "fd:3", 1, 2, 96)
    game(db, "apif:4", 1, 5, 97)
    game(db, "fd:5", 1, 3, 97, status="cancelled")
    counts, _ = run(sample)
    assert counts["pending"]["三小时内对手不同"] == 1
    assert counts["pending"]["只有一队相同"] == 1
    assert counts["other_matches"]["两队相同"] == 1
    assert counts["bindings"]["对得上"] == 2
    assert not counts["pending"]["在用对照对不上"]
    assert not run(sample, excluded={"apif:10"})[0]["pending"]["只有一队相同"]


def test_fresh_crosscheck_replaces_stale_audit_on_restore(sample, tmp_path):
    from zucai.cloud_feeds import export_feeds, restore_feeds

    db, path = sample
    today = date(2025, 1, 10)
    old = tmp_path / "old"
    export_feeds(path, old, today, "old")
    capture(path, 1)
    capture(path, 2, league="法甲")
    write_review(path, today, apif_aliases=ALIASES, fdorg_aliases={}, fd_aliases={})
    archive = tmp_path / "archive"
    export_feeds(path, archive, today, "new")
    dest = tmp_path / "restored/local.db"
    restore_feeds(archive, dest)
    files = (checks.FILE, "state/audit/apif_identity_matches.csv")
    for name in files:
        assert (dest.parent / name).read_bytes() == (path.parent / name).read_bytes()
    restore_feeds(old, dest)
    assert all(not (dest.parent / name).exists() for name in files)


def test_health_uses_the_actual_training_omissions_and_works_without_captures(sample):
    from types import SimpleNamespace

    from zucai.predict.goal_pricing.health_check import _unverified
    from zucai.predict.goal_pricing.health_report import _crosscheck_lines

    dropped = ["apif:12", "fdorg:8", "apif:2"]
    corpus = SimpleNamespace(
        _results=SimpleNamespace(attrs={"unverified_source_rows": dropped}),
        _fixtures={
            mid: {"league": league}
            for mid, league in zip([*dropped, "apif:1"], ["甲", "甲", "乙", "丙"], strict=True)
        },
    )
    omitted = _unverified(corpus)
    assert omitted == dict(total=3, by_league={"甲": 2, "乙": 1})
    lines = "\n".join(_crosscheck_lines(dict(crosscheck=run(sample)[0], unverified=omitted)))
    assert "接口比赛因一方身份未核实而未参加训练 3 场" in lines
    assert "甲 2" in lines and "乙 1" in lines
    assert "没有接口逐场审计" in lines


def test_binding_denominators_index_time_and_mistaken_target(sample):
    db, path = sample
    aliases = {
        "荷甲": {str(i): dict(status="auto_verified", canonical=f"合成{i}") for i in range(1, 6)}
    }
    aliases["荷甲"]["7"] = dict(status="proposed", canonical="合成7")
    aliases["荷甲"]["1"].update(
        status="approved",
        approved_by="qw5563680",
        approved_utc=stamp(0),
        approval_pr="https://github.com/qw5563680/FOOTBALL/pull/123",
    )
    game(db, "fd:1", 1, 2, 0)
    game(db, "fd:2", 2, 4, 100)
    capture(path, 1, 1, 3, hour=1)
    capture(path, 1, 1, 2, hour=240)
    capture(path, 2, 3, 8, hour=400)
    db.execute(
        """INSERT INTO apif_fixture_index VALUES
        ('1','apif','fixtures','fd:1','荷甲',88,2025,?,1,2,1,3,?,NULL,'backfilled',?,
        'sample','v1','{}',1)""",
        (stamp(0), stamp(0), "a" * 64),
    )
    counts, _ = run(sample, aliases)
    assert counts["other_matches"]["两队相同"] == 1
    assert counts["bindings"] == {
        "对得上": 2,
        "只有接口有": 1,
        "只有别的来源有": 1,
        "双方都没有": 1,
        "两边都有但对不上": 0,
    }
    assert counts["pending"]["索引指向别队"] == 1
    game(db, "apif:1", 1, 2, 400)
    counts, _ = run(sample, aliases)
    assert counts["other_matches"]["两队相同"] == 0
    assert counts["bindings"]["对得上"] == 1
    assert counts["bindings"]["两边都有但对不上"] == 1


def test_cross_continent_national_is_ignored_and_duplicate_capture_does_not_add_names(sample):
    _, path = sample
    capture(path, 1)
    capture(path, 1, home="FC Changed")
    capture(path, 2, h=4, home="Changed")
    capture(path, 3, 1, 3, league="欧冠")
    capture(path, 4, 1, 3, league="国际友谊赛")
    assert not run(sample)[1]
    capture(path, 5, 1, 3, league="亚冠精英")
    counts, rows = run(sample)
    assert counts["pending"]["跨国或跨洲"] == 2
    assert {json.loads(r["key"])[0] for r in rows} == {"1", "3"}


def test_a_decided_short_rest_pair_leaves_every_total(sample):
    db, _ = sample
    game(db, "apif:1", 7, 2, 0, "国际友谊赛")
    game(db, "apif:2", 7, 3, 39, "国际友谊赛")
    names = ("friendly", "under40", "friendly40")
    counts, _ = run(sample)
    assert [counts[n] for n in names] == [1, 1, 1]
    row = dict(
        kind="相隔不到48小时",
        key=[7, "apif:1", "apif:2"],
        decision="不是",
        status="approved",
        approved_by="qw5563680",
        approved_utc=stamp(20),
        approval_pr="https://github.com/qw5563680/FOOTBALL/pull/123",
        reason="合成复核",
        evidence=[{"kind": "合成"}],
    )
    checks.REGISTRY.write_text(json.dumps(dict(version=1, decisions=[row])))
    counts, _ = run(sample)
    assert counts["pending"]["相隔不到48小时"] == 0
    assert [counts[n] for n in names] == [0, 0, 0]


@pytest.mark.parametrize("broken", ["registry", "audit"])
def test_a_failed_crosscheck_leaves_the_collection_alone(sample, caplog, broken):
    db, path = sample
    capture(path, 1)
    db.commit()
    today = date(2025, 1, 12)
    whole = write_review(path, today, apif_aliases=ALIASES, fdorg_aliases={}, fd_aliases={})
    kept = (path.parent / checks.FILE).read_bytes()
    if broken == "registry":
        checks.REGISTRY.write_text('{"version": 1}')
    else:
        (path.parent / "state/audit/apif_identity_matches.csv").write_text("old,columns\n1,2\n")
    later = today + timedelta(days=1)
    assert whole == write_review(path, later, apif_aliases=ALIASES, fdorg_aliases={}, fd_aliases={})
    assert (path.parent / checks.FILE).read_bytes() == kept
    assert "球队反查没算成（ValueError" in caplog.text


def test_the_registry_in_this_repository_is_readable():
    # Daily runs only log a broken registry, so it must be refused here.
    assert isinstance(checks._decided(), set)


@pytest.mark.parametrize(
    "field, value",
    [
        ("approved_by", "someone"),
        ("reason", " "),
        ("evidence", []),
        ("decision", "也许"),
        ("key", []),
    ],
)
def test_incomplete_ruling_is_refused(sample, field, value):
    ruling = dict(
        kind="跨国或跨洲",
        key=["1", ["Netherlands"], []],
        decision="是",
        status="approved",
        approved_by="qw5563680",
        approved_utc=stamp(20),
        approval_pr="https://github.com/qw5563680/FOOTBALL/pull/123",
        reason="合成复核",
        evidence=[{"kind": "合成"}],
    )
    checks.REGISTRY.write_text(json.dumps(dict(version=1, decisions=[ruling])))
    assert len(checks._decided()) == 1
    ruling[field] = value
    checks.REGISTRY.write_text(json.dumps(dict(version=1, decisions=[ruling])))
    with pytest.raises(ValueError):
        checks._decided()


def test_short_rest_edges(sample):
    db, _ = sample
    game(db, "apif:1", 7, 2, 0, "国际友谊赛")
    game(db, "apif:2", 7, 3, 40)  # Exactly 40 hours, and only one of the two is a friendly.
    game(db, "apif:3", 4, 5, 200)
    game(db, "apif:4", 5, 4, 204)  # One source, one pair, but more than three hours apart.
    game(db, "apif:5", 1, 3, 400)
    game(db, "fd:6", 1, 4, 425, linked="apif:5")  # The later row holds the link.
    counts, _ = run(sample)
    assert counts["pending"]["相隔不到48小时"] == 3
    assert counts["under40"] == 2
    assert counts["friendly"] == counts["friendly40"] == 0


def test_other_sources_and_excluded_rows_are_no_errors(sample):
    db, _ = sample
    game(db, "apif:1", 1, 2)
    game(db, "fd:2", 2, 1, 3)  # Another source wrote the same match.
    game(db, "apif:3", 1, 5, 2)
    game(db, "fd:4", 3, 4, 300, "英超")  # The provider has no match of this competition.
    assert not run(sample, excluded={"apif:3"})[1]


def test_one_excluded_match_does_not_settle_its_group(sample):
    from zucai.predict.goal_pricing.health_report import _crosscheck_lines

    db, _ = sample
    game(db, "apif:1", 1, 2)
    game(db, "apif:2", 6, 3, 20, "荷兰杯")
    game(db, "apif:3", 6, 4, 300, "荷兰杯")
    counts, _ = run(sample, excluded={"apif:3"})
    split = counts["split_groups"]
    assert split["classes"] == {"程序自己认待并": 0, "规矩挡着": 0, "要人看": 1, "登记了排除": 0}
    assert split["manual"] == {"撞车": 1}
    assert "  - 撞车 1 组。" in _crosscheck_lines(dict(crosscheck=counts))


def test_one_opponent_in_one_round_does_not_prove_two_teams(sample):
    db, path = sample
    for i in (1, 2):
        capture(path, i, i, 5, hour=100 * i, home="AFC Assyríska")
        game(db, f"apif:{i}", i, 5, hour=100 * i)
        db.execute(
            """INSERT INTO match_rounds
            (match_id,provider,provider_match_id,round_label,via,captured_utc)
            VALUES(?, 'apif', ?, 'Round 1', 'own_row', ?)""",
            (f"apif:{i}", str(i), stamp(0)),
        )
    assert run(sample)[0]["pending"]["同国同名不同号"] == 1


def test_domestic_side_on_another_continent_is_reported(sample):
    _, path = sample
    capture(path, 1)
    capture(path, 2, 1, 3, hour=50, league="亚冠精英")
    (row,) = [r for r in run(sample)[1] if r["kind"] == "跨国或跨洲"]
    assert json.loads(row["key"])[0] == "1"


def test_page_match_is_found_within_its_limits(sample):
    db, path = sample
    game(db, "fd:1", 1, 2)
    capture(path, 1, hour=30)
    game(db, "fd:2", 1, 2, 500)
    capture(path, 2, 1, 5, hour=510)  # One side alone counts within three hours only.
    game(db, "fd:3", 3, 4, 800)
    game(db, "apif:3", 3, 4, 800, status="cancelled", result=False)
    capture(path, 3, 3, 4, hour=800)
    found = run(sample)[0]["other_matches"]
    assert found == {"两队相同": 1, "只有一队相同": 0, "没找到同场": 2, "接口没有该赛事": 0}
