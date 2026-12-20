"""Direct pregame lineups use the same recorded identities at all three stages."""

import hashlib
import json
import sqlite3
from datetime import timedelta

import pytest

from test_t139_missing_player_id import FIXTURE_ID, _fixture, _lineups
from test_t139_missing_player_id import lineup_database as lineup_database
from test_t143_pregame import GAME, KICK, RAW, _projection
from test_t143_pregame import observe as observe
from zucai.pregame_import import complete_lineups, import_pending
from zucai.pregame_schedule import _catalog, daily_line, schedule
from zucai.result_source_links import RESULT_LINK_FILE
from zucai.stats_archive import INDEX_FILE
from zucai.stats_audit import AUDIT_FILE, iter_audit

NOW = KICK - timedelta(minutes=45)
IDS = [_fixture()["teams"][side]["id"] for side in ("home", "away")]


def save(root, feed, name, rows):
    data = "".join(json.dumps(row) + "\n" for row in rows).encode()
    (root / name).write_bytes(data)
    feed["files"][name] = hashlib.sha256(data).hexdigest()


def projection(root, *, link="proof", numbers=IDS, league="挪超", indexed=False):
    feed = _projection(root)
    feed["columns"]["teams"] = ["id", "name", "aliases"]
    save(
        root,
        feed,
        "state/teams.jsonl",
        [
            [i, "team" + str(i), json.dumps([f"apif:{league}:team:{n}"] if n else [])]
            for i, n in enumerate(numbers, 1)
        ],
    )
    if not indexed:
        del feed["files"][INDEX_FILE]
    if link != "proof" or league != "挪超":
        del feed["files"][RESULT_LINK_FILE], feed["result_source_links"]
        rows = [
            json.loads(line) for line in (root / "state/matches.jsonl").read_text().splitlines()
        ]
        for row in rows:
            row[2] = league
            if link == "forward" and row[0] == "jc:1":
                row[-1] = GAME["match_id"]
            if link == "reverse" and row[0] == GAME["match_id"]:
                row[-1] = "jc:1"
        save(root, feed, "state/matches.jsonl", rows)
    if link == "self":
        save_issue = {
            "issue": {"observed_utc": NOW.isoformat()},
            "matches": [{"match_id": GAME["match_id"]}],
        }
        save(root, feed, "state/sfc/26171.json", [save_issue])
    return feed


@pytest.mark.parametrize("link", ["self", "forward", "reverse", "proof"])
def test_direct_three_approved_paths(tmp_path, link):
    feed = projection(tmp_path, link=link)
    items = schedule(tmp_path, feed, NOW)
    assert len(items) == 1
    item = items[0]
    assert item["fixture_id"] == FIXTURE_ID and item["fixture"]["direct"]
    assert [item["fixture"]["teams"][s]["id"] for s in ("home", "away")] == IDS


def test_index_wins_over_direct(tmp_path):
    feed = projection(tmp_path, indexed=True)
    items = [r for r in schedule(tmp_path, feed, NOW) if r["fixture_id"] == FIXTURE_ID]
    assert len(items) == 1 and not items[0]["fixture"].get("direct")


@pytest.mark.parametrize(
    "numbers,league,reason",
    [
        ([None, IDS[1]], "挪超", "身份没对上"),
        ([IDS[0], IDS[0]], "挪超", "身份没对上"),
        (IDS, "英冠", "接口这一路没批准"),
    ],
)
def test_refuse_wrong_team_or_scope(tmp_path, numbers, league, reason):
    feed = projection(tmp_path, link="forward", numbers=numbers, league=league)
    assert not schedule(tmp_path, feed, NOW)
    from zucai.pregame_coverage import classify_sales

    rows = classify_sales(tmp_path, feed, list(_catalog(tmp_path, feed)), {}, NOW, {"jc:1"})
    assert rows["jc:1"]["category"] == reason


def no_index(db, status):
    with sqlite3.connect(db) as c:
        c.execute("DELETE FROM results")
        c.execute("DELETE FROM apif_fixture_index")
        c.execute("UPDATE matches SET status=?", (status,))
        for i, n in enumerate(IDS, 1):
            c.execute(
                "UPDATE teams SET aliases=? WHERE id=?", (json.dumps([f"apif:挪超:team:{n}"]), i)
            )


def direct():
    return dict(GAME, fixture=dict(_fixture(), direct=True))


@pytest.mark.parametrize("status", ["scheduled", "finished"])
def test_read_direct_even_before_result(lineup_database, observe, status):
    from zucai.stats_archive import check_stats

    no_index(lineup_database, status)
    report = observe(45, RAW, games=[direct()])
    assert report["attempts"][0]["home"] == 11
    state = {}
    result = import_pending(lineup_database, observe.release, state, KICK + timedelta(minutes=10))
    assert result == dict(inserted=39, processed=1, errors=0)
    with sqlite3.connect(lineup_database) as c:
        assert complete_lineups(c, lineup_database) == {FIXTURE_ID: NOW.isoformat()}
        check_stats(c)


def test_bad_response_and_retry(lineup_database, observe):
    no_index(lineup_database, "scheduled")
    wrong = _lineups()
    wrong["response"][0]["team"]["id"] += 200000
    result = observe(45, json.dumps(wrong).encode(), games=[direct()])
    assert result["attempts"][0]["reason"]
    assert not list(observe.release.root.rglob("*-full-*.zip"))
    state = {}
    for h in (1, 71, 72, 73):
        outcome = import_pending(lineup_database, observe.release, state, KICK + timedelta(hours=h))
        assert outcome["inserted"] == 0
        assert outcome["processed"] == int(h == 72)
        assert outcome["errors"] == int(h < 72)
    assert len(observe.release.downloads) == 3
    assert state["closed"]
    audit = list(iter_audit(lineup_database.parent / AUDIT_FILE))
    assert any(r["outcome"] == "rejected" and "球队" in r["detail"] for r in audit)


@pytest.mark.parametrize("conflict", ["missing", "teams", "season", "league_id"])
def test_direct_rechecks_identity_each_batch(lineup_database, observe, conflict):
    no_index(lineup_database, "finished")
    game = direct()
    if conflict in ("season", "league_id"):
        game[conflict] += 1
    observe(45, RAW, games=[game])
    with sqlite3.connect(lineup_database) as c:
        if conflict == "teams":
            c.execute("UPDATE teams SET aliases='[]'")
        elif conflict == "missing":
            c.execute("UPDATE matches SET match_id='apif:10'")
    state = {}
    first = import_pending(lineup_database, observe.release, state, KICK)
    assert first == dict(processed=0, errors=1, inserted=0)
    assert not any(state["done"].values()) and not state["closed"]
    assert len(observe.release.downloads) == 1
    if conflict == "missing":
        with sqlite3.connect(lineup_database) as c:
            c.execute("UPDATE matches SET match_id=?", (GAME["match_id"],))
    no_index(lineup_database, "finished")
    second = import_pending(lineup_database, observe.release, state, KICK + timedelta(hours=72))
    assert second == dict(
        processed=1, errors=0, inserted=39 if conflict in ("missing", "teams") else 0
    )
    assert len(observe.release.downloads) == 2 and state["closed"]
    audit = list(iter_audit(lineup_database.parent / AUDIT_FILE))
    expected = {"missing": "比赛编号", "teams": "球队", "season": "赛季", "league_id": "赛事"}
    assert any(expected[conflict] in r["detail"] and "留待重读" in r["reason"] for r in audit)


def test_direct_late_receipt_cannot_count_as_pregame(lineup_database, observe, monkeypatch):
    from zucai import pregame_lineups

    no_index(lineup_database, "scheduled")
    save_response = pregame_lineups.LineupStore.save_response

    def slow(*args, **kwargs):
        return save_response(*args, **dict(kwargs, captured_at=KICK))

    monkeypatch.setattr(pregame_lineups.LineupStore, "save_response", slow)
    assert observe(5, games=[direct()])["attempts"][0]["reason"] == "after_kickoff"
    result = import_pending(lineup_database, observe.release, {}, KICK + timedelta(days=3))
    assert result == dict(processed=1, errors=0, inserted=0)
    with sqlite3.connect(lineup_database) as c:
        assert not complete_lineups(c, lineup_database)


def test_direct_receipt_does_not_rewrite_postgame(lineup_database, observe, tmp_path):
    from test_t139_missing_player_id import _archive
    from zucai.stats_storage import ingest_apif

    no_index(lineup_database, "finished")
    from zucai.db import get_engine, session_scope
    from zucai.models import Match
    from zucai.stats_direct import direct_context

    engine = get_engine(lineup_database)
    with session_scope(engine) as session:
        context = direct_context(session, session.get(Match, GAME["match_id"]))
    engine.dispose()
    raw = _archive(tmp_path, "lineups", RAW)
    assert (
        ingest_apif(lineup_database, raw, endpoint="lineups", direct_context=context)["inserted"]
        == 39
    )
    observe(45, games=[direct()])
    with sqlite3.connect(lineup_database) as c:
        before = c.execute("SELECT * FROM match_lineups ORDER BY id").fetchall()
        import_pending(lineup_database, observe.release, {}, KICK + timedelta(days=3))
        assert c.execute("SELECT * FROM match_lineups ORDER BY id").fetchall() == before
        assert not complete_lineups(c, lineup_database)


def test_coverage_matches_digest_by_date_and_league(tmp_path, capsys):
    from zucai.cli import main
    from zucai.pregame_schedule import COVERAGE

    feed = projection(tmp_path, indexed=True)
    feed["created_utc"] = KICK.isoformat()
    stamp = NOW.isoformat()
    state = dict(
        observed_utc=stamp,
        complete={FIXTURE_ID: stamp},
        asked={FIXTURE_ID: stamp, "1494797": stamp},
        limited={"1494797": "day"},
    )
    coverage = dict(pregame_lineups=state)
    save(tmp_path, feed, COVERAGE, [coverage])
    (tmp_path / "feed_manifest.json").write_text(json.dumps(feed))
    line = daily_line(tmp_path, feed, list(_catalog(tmp_path, feed)), coverage, KICK)
    assert line == (
        "昨天开售的竞彩比赛共 4 场，开球前采到官方首发 1 场，没采到 3 场"
        "（接口没给 1 场，到上限没问 0 场，流程没醒 0 场，被规矩筛掉 1 场，"
        "开球前库里没有接口比赛 0 场，接口这一路没批准 0 场，身份没对上 1 场）。"
    )
    date = "2026-11-08"
    assert (
        main(
            ["stats", "pregame-coverage", "--archive", str(tmp_path), "--from", date, "--to", date]
        )
        == 0
    )
    lines = capsys.readouterr().out.splitlines()
    assert lines[:2] == [
        prefix + line.replace("昨天开售", "当天开售") for prefix in [date + " 北京日 ", "  挪超 "]
    ]
    assert len(lines) == 5
    for n, category in enumerate(["接口没给", "被规矩筛掉", "身份没对上"], 2):
        assert f"jc:{n} 挪超 " in lines[n] and category in lines[n]


def test_daily_limit_and_eligible_but_unasked(tmp_path, lineup_database, observe):
    from zucai import pregame_lineups as probe
    from zucai.pregame_coverage import classify_sales

    feed = projection(tmp_path, indexed=True)
    catalog = list(_catalog(tmp_path, feed))
    keys = {"jc:1", "jc:2"}
    assert {
        r["category"] for r in classify_sales(tmp_path, feed, catalog, {}, KICK, keys).values()
    } == {"流程没醒"}
    tag = probe.day_tag(KICK)
    directory = observe.release.root / tag
    directory.mkdir(parents=True)
    start = NOW.strftime(probe.CLOCK)
    for n in range(1, 300):
        (directory / f"ask-{n}-{start}.json").write_text("{}")
    observe(30, games=[GAME, dict(GAME, fixture_id="1494797")])
    state = {}
    import_pending(lineup_database, observe.release, state, KICK)
    assert state["limited"] == {"1494797": tag} and tag in state["cap_reached"]
    rows = classify_sales(tmp_path, feed, catalog, state, KICK, keys)
    assert rows["jc:2"]["category"] == "到上限没问"
    assert rows["jc:1"]["category"] == "接口没给"


def test_direct_absent_or_with_no_proof(tmp_path):
    from zucai.pregame_coverage import classify_sales

    feed = projection(tmp_path, link="none", league="德乙")
    catalog = list(_catalog(tmp_path, feed))

    def category():
        return classify_sales(tmp_path, feed, catalog, {}, KICK, {"jc:4"})["jc:4"]["category"]

    assert not schedule(tmp_path, feed, NOW)
    assert category() == "身份没对上"
    path = "state/matches.jsonl"
    rows = [json.loads(line) for line in (tmp_path / path).read_text().splitlines()]
    save(tmp_path, feed, path, [r for r in rows if not r[0].startswith("apif:")])
    assert category() == "开球前库里没有接口比赛"


def test_direct_scheduled_round_trip(tmp_path, lineup_database, observe):
    from test_stats_rows import LocalRelease
    from zucai.cloud_feeds import export_feeds, restore_feeds
    from zucai.stats_rows import publish_rows, restore_rows

    no_index(lineup_database, "scheduled")
    observe(45, RAW, games=[direct()])
    assert import_pending(lineup_database, observe.release, {}, NOW)["inserted"] == 39
    releases = LocalRelease(tmp_path / "parts")
    publish_rows(
        lineup_database,
        tmp_path / "assets",
        release=releases,
        tag="stats-raw-202611",
        run_id="t211",
    )
    archive = tmp_path / "archive"
    export_feeds(lineup_database, archive, NOW.date(), "t211")
    restored = tmp_path / "fresh" / "feeds.db"
    restored.parent.mkdir()
    restore_feeds(archive, restored)
    restore_rows(restored, archive, release=releases)
    with sqlite3.connect(restored) as db:
        assert complete_lineups(db, restored) == {FIXTURE_ID: NOW.isoformat()}


def test_legacy_sparse_checkout_keeps_index_and_checks_present_teams(tmp_path):
    feed = projection(tmp_path, indexed=True)
    cols = feed["technical_data"]["columns"]["apif_fixture_index"]
    rows = [json.loads(line) for line in (tmp_path / INDEX_FILE).read_text().splitlines()]
    save(tmp_path, feed, INDEX_FILE, [r for r in rows if r[cols.index("match_id")] == "jc:2"])
    path = tmp_path / "state/teams.jsonl"
    path.unlink()
    assert [g["match_id"] for g in schedule(tmp_path, feed, NOW)] == ["jc:2"]
    path.write_text("changed")
    with pytest.raises(ValueError, match="校验"):
        schedule(tmp_path, feed, NOW)


# T211-2 supplement: review the sales as of their own lineup windows.
CUTOFF = KICK - timedelta(minutes=5)
LATER = CUTOFF + timedelta(microseconds=1)


def change_projection(root, feed, name, columns, match, **changes):
    rows = [json.loads(line) for line in (root / name).read_text().splitlines()]
    selected = [r for r in rows if r[columns.index("match_id")] == match]
    assert len(selected) == 1
    for key, value in changes.items():
        selected[0][columns.index(key)] = value
    save(root, feed, name, rows)


def sale_row(root, feed, key, *, catalog=None, at=KICK, state=None):
    from zucai.pregame_coverage import classify_sales

    if catalog is None:
        catalog = list(_catalog(root, feed))
    return classify_sales(root, feed, catalog, state or {}, at, {key})[key]


@pytest.mark.parametrize("key", ["jc:1", GAME["match_id"]])
@pytest.mark.parametrize("status,expected", [("finished", "流程没醒"), ("cancelled", "被规矩筛掉")])
def test_review_status_of_both_linked_games(tmp_path, key, status, expected):
    feed = projection(tmp_path)
    change_projection(
        tmp_path, feed, "state/matches.jsonl", feed["columns"]["matches"], key, status=status
    )
    assert sale_row(tmp_path, feed, "jc:1")["category"] == expected
    # A retrospective review must not revive a finished game for collection.
    assert schedule(tmp_path, feed, NOW) == []


@pytest.mark.parametrize(
    "captured,expected", [(CUTOFF, "流程没醒"), (LATER, "开球前库里没有接口比赛")]
)
def test_review_index_capture_boundary(tmp_path, captured, expected):
    feed = projection(tmp_path, indexed=True)
    columns = feed["technical_data"]["columns"]["apif_fixture_index"]
    change_projection(
        tmp_path, feed, INDEX_FILE, columns, "jc:2", captured_utc=captured.isoformat()
    )
    row = sale_row(tmp_path, feed, "jc:2")
    assert row["category"] == expected
    if captured > CUTOFF:
        assert "索引" in row["reason"]


@pytest.mark.parametrize("verified,expected", [(CUTOFF, "流程没醒"), (LATER, "身份没对上")])
def test_review_proof_boundary_without_discarding_independent_counterpart(
    tmp_path, verified, expected
):
    feed = projection(tmp_path)
    path = tmp_path / RESULT_LINK_FILE
    proof = json.loads(path.read_bytes())
    proof[feed["result_source_links"]["columns"].index("verified_utc")] = verified.isoformat()
    save(tmp_path, feed, RESULT_LINK_FILE, [proof])
    assert sale_row(tmp_path, feed, "jc:1")["category"] == expected
    change_projection(
        tmp_path,
        feed,
        "state/matches.jsonl",
        feed["columns"]["matches"],
        "jc:1",
        counterpart_id=GAME["match_id"],
    )
    assert sale_row(tmp_path, feed, "jc:1")["category"] == "流程没醒"


def test_review_latest_visible_sale_only_and_same_daily_total(tmp_path):
    from zucai.pregame_coverage import report
    from zucai.pregame_schedule import COVERAGE, sale_ids

    feed = projection(tmp_path, indexed=True)
    path = tmp_path / "state/audit/jc_catalog/2026-11.csv"
    # jc:2 withdrawn too late. jc:3 already withdrawn, relisted too late.
    # jc:1 put on hold exactly at cutoff, but still a retained sale.
    with path.open("a") as stream:
        stream.write(f"2026-11-08,jc:2,{LATER.isoformat()},Closed,0,0\n")
        stream.write(f"2026-11-08,jc:3,{LATER.isoformat()},Selling,1,1\n")
        stream.write(f"2026-11-08,jc:1,{CUTOFF.isoformat()},Selling,2,0\n")
    feed["files"][path.relative_to(tmp_path).as_posix()] = hashlib.sha256(
        path.read_bytes()
    ).hexdigest()
    catalog = list(reversed(list(_catalog(tmp_path, feed))))
    day = KICK.date()
    keys = sale_ids(catalog, KICK, day=day)
    assert keys == {"jc:1", "jc:2", "jc:3", "jc:4"}
    assert sale_row(tmp_path, feed, "jc:2", catalog=catalog)["category"] == "流程没醒"
    assert sale_row(tmp_path, feed, "jc:3", catalog=catalog)["category"] == "被规矩筛掉"
    assert sale_row(tmp_path, feed, "jc:1", catalog=catalog)["category"] == "流程没醒"
    coverage = dict(pregame_lineups={"observed_utc": KICK.isoformat()})
    feed["created_utc"] = KICK.isoformat()
    save(tmp_path, feed, COVERAGE, [coverage])
    (tmp_path / "feed_manifest.json").write_text(json.dumps(feed))
    line = daily_line(tmp_path, feed, catalog, coverage, KICK)
    assert "共 4 场" in line and "流程没醒 2 场，被规矩筛掉 1 场" in line
    assert report(tmp_path, day, day).splitlines()[0] == f"{day} 北京日 " + line.replace(
        "昨天开售", "当天开售"
    )


def test_review_late_index_cannot_hide_a_timely_direct_proof(tmp_path):
    feed = projection(tmp_path, indexed=True)
    columns = feed["technical_data"]["columns"]["apif_fixture_index"]
    change_projection(
        tmp_path, feed, INDEX_FILE, columns, GAME["match_id"], captured_utc=LATER.isoformat()
    )
    result = sale_row(tmp_path, feed, "jc:1")
    assert (result["route"], result["category"]) == ("直连", "流程没醒")


def test_review_sales_with_different_kickoffs_in_one_call(tmp_path):
    from zucai.pregame_coverage import classify_sales

    feed = projection(tmp_path, indexed=True)
    change_projection(
        tmp_path,
        feed,
        "state/matches.jsonl",
        feed["columns"]["matches"],
        "jc:3",
        kickoff_utc=(KICK + timedelta(minutes=30)).isoformat(),
    )
    keys = {"jc:2", "jc:3"}
    sales = []
    for key in keys:
        sales.append(
            dict(
                match_id=key,
                captured_utc=NOW.isoformat(),
                matchStatus="Selling",
                sellStatus="1",
                retained="1",
            )
        )
        sales.append(
            dict(
                match_id=key,
                captured_utc=KICK.isoformat(),
                matchStatus="Closed",
                sellStatus="0",
                retained="0",
            )
        )
    rows = classify_sales(tmp_path, feed, sales, {}, KICK + timedelta(hours=1), keys)
    assert rows["jc:2"]["category"] == "流程没醒"
    assert rows["jc:3"]["reason"] == "未保留开售记录或已撤下"


def test_review_both_index_and_direct_proof_arrived_too_late(tmp_path):
    # Like jc:2043540, the index points to the sale while a separate proof
    # links the same provider fixture to it. Neither existed at window end.
    feed = projection(tmp_path, indexed=True)
    change_projection(
        tmp_path,
        feed,
        INDEX_FILE,
        feed["technical_data"]["columns"]["apif_fixture_index"],
        GAME["match_id"],
        match_id="jc:1",
        captured_utc=LATER.isoformat(),
    )
    proof = json.loads((tmp_path / RESULT_LINK_FILE).read_bytes())
    proof[feed["result_source_links"]["columns"].index("verified_utc")] = LATER.isoformat()
    save(tmp_path, feed, RESULT_LINK_FILE, [proof])
    assert sale_row(tmp_path, feed, "jc:1")["category"] == "开球前库里没有接口比赛"
