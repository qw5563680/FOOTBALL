"""T233 离线回放。页面取自现有样本，异常、球队库、ID 对照和场序变动均为合成。"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
import requests
import responses
from responses import matchers
from sqlalchemy import select

from test_sfc_official_pipeline import (
    BEIJING_DAY,
    FIXTURES,
    NOW,
    SAMPLES,
    ReplayClock,
    _notice,
    _setup_replay,
)
from test_t89_okooo_fallback import BOT_RULES, OKOOO
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.cloud_predict import open_national_fixtures
from zucai.daily_digest import generate
from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, SfcIssue, SfcIssueMatch, Team
from zucai.okooo_probe import inspect_page
from zucai.report.sfc import _markdown, build_sfc_report
from zucai.sources import c500, okooo_sfc, sfc
from zucai.sources.c500 import URL, C500JcRoot, C500Sfc, SfcFixture, SfcSnapshot

ROOT = C500Sfc.url
PAGE = (SAMPLES / "c500_26169.html").read_bytes()
BRIDGE = (FIXTURES / "t26/full-bridge.html").read_bytes()
BACKUP = (FIXTURES / "okooo/26169.html").read_bytes()
BACKUP_URL = OKOOO + "/zucai/26169/"
ORIGINAL = NOW - timedelta(hours=1)
DIRECT = {1, 2, 4, 13}
CONFLICT = "澳客对应与上一班不一致，须人工核对"


@pytest.fixture
def offline(tmp_path, monkeypatch):
    _setup_replay(tmp_path, monkeypatch)
    monkeypatch.setattr(ReplayClock, "instant", NOW)
    monkeypatch.setattr(okooo_sfc, "datetime", ReplayClock)
    monkeypatch.setattr(sfc, "fetch_official_notices", lambda: _notice())
    waits = []
    monkeypatch.setattr(c500, "sleep", waits.append)
    path = tmp_path / "data/feed.db"
    path.parent.mkdir()
    with responses.RequestsMock() as http:
        yield path, http, waits


def _backup(http):
    http.get(OKOOO + "/robots.txt", body=BOT_RULES)
    http.get(BACKUP_URL, body=BACKUP)


def _urls(http):
    return [c.request.url for c in http.calls]


def test_a_root_recovers_before_backup(offline):
    path, http, waits = offline
    http.get(ROOT, body=requests.ConnectionError("DNS " + "x" * 300))
    http.get(ROOT, body=PAGE)
    http.get(URL, body=BRIDGE)
    result = sfc.collect_current_sfc(path)
    assert result["status"] == "complete" and result["mapped"] + result["unmatched"] == 14
    assert _urls(http) == [ROOT, ROOT, URL] and waits == [5]
    assert (result["primary_attempts"], result["bridge_attempts"], result["requests"]) == (2, 1, 3)
    (reason,) = result["primary_retry_reasons"]
    assert "DNS" in reason and len(reason) == 200
    assert "primary_error" not in result and result["okooo"]["requests"] == 0


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_due_page_retries_separately(offline, status):
    path, http, waits = offline
    http.get(
        ROOT,
        body=(SAMPLES / "c500_26171.html").read_bytes(),
        match=[matchers.query_param_matcher({})],
    )
    due = ROOT + "?expect=26169"
    http.get(due, status=status)
    http.get(due, body=PAGE)
    http.get(URL, body=BRIDGE)
    result = sfc.collect_current_sfc(path)
    assert result["issue_no"] == "26169" and result["due_status"] == "collected"
    assert _urls(http) == [ROOT, due, due, URL] and waits == [5]
    assert result["requests"] == 4 and result["primary_attempts"] == 1
    assert result["due_attempts"] == 2 and str(status) in result["due_retry_reasons"][0]


@pytest.mark.parametrize("status", [567, 404, 429, 501, 302, 200])
def test_j_non_transient_or_incomplete_root(offline, status):
    path, http, waits = offline
    http.get(ROOT, status=status, body=PAGE[:100], headers={"Location": ROOT + "?bad=1"})
    _backup(http)
    result = sfc.collect_current_sfc(path)
    assert result["status"] == "complete" and result["okooo"]["status"] == "collected"
    assert _urls(http) == [ROOT, OKOOO + "/robots.txt", BACKUP_URL]
    assert result["requests"] == result["primary_attempts"] == 1
    assert result["bridge_attempts"] == 0 and not waits


@pytest.mark.parametrize("recover", [True, False])
def test_o_bridge_shares_success_or_failure(offline, recover):
    path, http, waits = offline
    http.get(ROOT, body=PAGE)
    http.get(URL, body=requests.Timeout("timeout"))
    if recover:
        http.get(URL, body=BRIDGE)
    root = C500JcRoot()
    result = sfc.collect_current_sfc(path, jc_root=root)
    if recover:
        assert result["status"] == "complete" and root.snapshot()[0] == BRIDGE
        assert "timeout" in result["bridge_retry_reasons"][0]
    else:
        assert result["status"] == "partial" and "timeout" in result["errors"][0]
        with pytest.raises(requests.Timeout):
            root.snapshot()
    n = 2 if recover else 3
    assert _urls(http) == [ROOT] + [URL] * n and waits == [5] * (n - 1)
    assert result["bridge_attempts"] == n and result["requests"] == n + 1


def test_o_exhausted_bridge_with_available_backup(offline):
    path, http, waits = offline
    http.get(
        ROOT,
        body=(SAMPLES / "c500_26171.html").read_bytes(),
        match=[matchers.query_param_matcher({})],
    )
    http.get(ROOT + "?expect=26169", status=404)
    _backup(http)
    http.get(URL, status=503)
    result = sfc.collect_current_sfc(path, jc_root=C500JcRoot())
    assert result["status"] == "complete" and result["okooo"]["status"] == "collected"
    assert "503" in result["bridge_error"] and result["bridge_attempts"] == 3
    assert result["requests"] == 5 and waits == [5, 5]


@pytest.mark.parametrize("recover", [True, False])
def test_p_standalone_jc_page_has_one_budget(offline, recover):
    _, http, waits = offline
    http.get(URL, status=502)
    http.get(URL, body=requests.ConnectionError("DNS"))
    if recover:
        http.get(URL, body=BRIDGE)
    root = C500JcRoot()
    for _ in range(2):
        if recover:
            assert root.snapshot()[0] == BRIDGE
        else:
            with pytest.raises(requests.ConnectionError):
                root.snapshot()
    assert _urls(http) == [URL] * 3 and waits == [5, 5]


def _lineup(*, same_time=True):
    page = inspect_page(BACKUP, "26169", "sfc", NOW.isoformat())
    rows = [
        SfcFixture(
            seq=r["seq"],
            fixture_id=r["okooo_fixture_id"],
            home=r["home"],
            away=r["away"],
            league=r["league"],
            kickoff_utc=datetime.fromisoformat(r["kickoff_beijing"]).astimezone(UTC),
            ended=False,
        )
        for r in page["rows"]
    ]
    if same_time:
        # 合成同一联赛、同一时刻的 14 场，复现第 6、9、13 场可能串场。
        rows = [replace(r, league="英冠", kickoff_utc=rows[5].kickoff_utc) for r in rows]
    return SfcSnapshot("26169", datetime.fromisoformat(page["sale_end_utc"]), rows, "explicit")


def _store(session, lineup, *, primary=False, at=NOW, bridges=()):
    return sfc.ingest_issue(
        session,
        lineup,
        observed=at,
        raw_sha256=("a" if primary else "b") * 64,
        url=ROOT if primary else BACKUP_URL,
        mapped_only=True,
        bridges=bridges,
    )


def _seed(session, backup, *, bridged=False):
    fixtures, bridges = [], []
    for row in backup.fixtures:
        i = row.seq
        f = replace(row, fixture_id=str(8000 + i), home_id=str(2 * i), away_id=str(2 * i + 1))
        fixtures.append(f)
        home, away = [
            Team(name=label if i in DIRECT else label + "全名", aliases=[label])
            for label in (f.home, f.away)
        ]
        session.add_all([home, away])
        session.flush()
        source = "jc" if bridged else "fdorg"
        key = f"{source}:{i}"
        session.add(
            Match(
                match_id=key,
                source=source,
                league=f.league,
                home_team_id=home.id,
                away_team_id=away.id,
                kickoff_utc=f.kickoff_utc,
                status="scheduled",
            )
        )
        if bridged:
            bridges.append(
                dict(
                    fixture_id=f.fixture_id,
                    home_id=f.home_id,
                    away_id=f.away_id,
                    jc_id=key,
                    league=f.league,
                    home=home.name,
                    away=away.name,
                    kickoff_utc=f.kickoff_utc.isoformat(),
                )
            )
    session.flush()
    primary = replace(backup, fixtures=fixtures)
    record = _store(session, primary, at=ORIGINAL, primary=True, bridges=bridges)
    assert len(_ids(record.snapshot)) == 14
    return primary, bridges


@pytest.fixture
def session(tmp_path):
    engine = get_engine(tmp_path / "test.db")
    init_db(engine)
    with session_scope(engine) as s:
        yield s
    engine.dispose()


@pytest.fixture
def lineup(session):
    backup = _lineup()
    _seed(session, backup)
    return backup


def _ids(rows):
    return [r["match_id"] for r in rows if r["match_id"]]


def _carried(rows):
    return {
        r["seq"] for r in rows if r["mapping_evidence"]["basis"] == "carried_from_issue_snapshot"
    }


def _swap(lineup, a, b):
    rows = lineup.fixtures.copy()
    rows[a - 1], rows[b - 1] = replace(rows[b - 1], seq=a), replace(rows[a - 1], seq=b)
    return replace(lineup, fixtures=rows)


def test_b_three_failures_keep_fourteen_and_l_readers_agree(offline, tmp_path):
    path, http, waits = offline
    engine = get_engine(path)
    init_db(engine)
    with session_scope(engine) as session:
        _seed(session, _lineup(same_time=False))
        expected = _ids(session.get(SfcIssue, "26169").snapshot)
    engine.dispose()
    http.get(ROOT, body=requests.ConnectionError("DNS"))
    _backup(http)
    result = sfc.collect_current_sfc(path)
    assert result["status"] == "complete", result
    assert result["mapped"] == 14 and result["carried"] == 10 and not result["unmatched"]
    assert (
        result["requests"] == result["primary_attempts"] == 3 and "DNS" in result["primary_error"]
    )
    assert _urls(http) == [ROOT] * 3 + [OKOOO + "/robots.txt", BACKUP_URL]
    assert waits == [5, 5]
    archive = tmp_path / "archive"
    export_feeds(path, archive, BEIJING_DAY, "t233", collection={"sfc": result})
    digest = generate(archive, tmp_path / "digest", now=NOW, run_id="t233")
    assert "其中 10 场沿用 500 网上一班的对应" in digest.read_text(encoding="utf-8")
    restored = tmp_path / "restored/feed.db"
    restore_feeds(archive, restored)
    engine = get_engine(restored)
    with session_scope(engine) as session:
        record = session.get(SfcIssue, "26169")
        assert (
            _ids(record.snapshot)
            == expected
            == list(session.scalars(select(SfcIssueMatch.match_id).order_by(SfcIssueMatch.seq)))
        )
        assert _ids(sfc.refresh_snapshot(session, record)) == expected
        assert set().union(*open_national_fixtures(session, NOW).values()) == set(expected)
        carried = record.snapshot[5]
        model = dict(model_name="dixon-coles", model_version="d" * 64)
        batch = dict(
            schema_version=1,
            batch_id="synthetic",
            generated_utc=NOW.isoformat(),
            as_of_utc=NOW.isoformat(),
            mode="prematch",
            probability_type="P2",
            validation_status="experimental_unadopted",
            bet_allowed=False,
            input={},
            models=[
                dict(
                    **model,
                    source="fdorg",
                    league=carried["league"],
                    availability_basis="strict",
                    model_as_of_utc=NOW.isoformat(),
                    last_available_utc=ORIGINAL.isoformat(),
                    training_games=100,
                    assumed_training_share=0,
                )
            ],
            predictions=[
                dict(
                    **model,
                    match_id=carried["match_id"],
                    **carried["matched_identity"],
                    status="predicted",
                    model_probabilities={"h": 0.5, "d": 0.3, "a": 0.2},
                    score_matrix=[[0.3, 0.2], [0.5, 0]],
                    top_scores=[],
                    market=None,
                    ev=None,
                )
            ],
        )
        report = build_sfc_report(
            session, record, batch, forecast_sha256="c" * 64, generated=NOW, allow_missing=True
        )
        assert _ids(report["rows"]) == expected
        assert report["rows"][5]["probabilities"] == {"h": 0.5, "d": 0.3, "a": 0.2}
        md = _markdown(report).decode()
        assert "10 场沿用" in md and "2026-11-22 23:00:00" in md
    engine.dispose()


@pytest.mark.parametrize("change", ["source", "database", "cancelled", "league"])
def test_c_d_changed_clock_league_or_cancelled(session, lineup, change):
    row = lineup.fixtures[5]
    if change == "source":
        lineup.fixtures[5] = replace(row, kickoff_utc=row.kickoff_utc + timedelta(minutes=1))
    elif change == "league":
        lineup.fixtures[5] = replace(row, league="英超")
    elif change == "database":
        session.get(Match, "fdorg:6").kickoff_utc = row.kickoff_utc + timedelta(minutes=1)
    else:
        session.get(Match, "fdorg:6").status = "cancelled"
    session.flush()
    rows = _store(session, lineup).snapshot
    assert not rows[5]["match_id"] and len(_ids(rows)) == 13 and len(_carried(rows)) == 9


def test_e_one_resolved_but_conflicting_side_blocks_both(session, lineup):
    lineup.fixtures[5] = replace(lineup.fixtures[5], away=lineup.fixtures[0].away)
    row = _store(session, lineup).snapshot[5]
    assert not row["match_id"] and row["mapping"] == "unmatched" and row["reason"] == CONFLICT


@pytest.mark.parametrize("hint", ["26169", None, "26170"])
def test_f_pending_amendment(session, lineup, hint):
    session.get(SfcIssue, "26169").official_verification = {
        "pending_amendments": [{"issue_hint": hint}]
    }
    rows = _store(session, lineup).snapshot
    assert len(_carried(rows)) == (10 if hint == "26170" else 0)
    assert len(_ids(rows)) == len(_carried(rows)) + 4


def test_g_no_previous_issue_still_requires_t89_names(session, lineup):
    rows = _store(session, replace(lineup, issue_no="26170")).snapshot
    assert {r["seq"] for r in rows if r["match_id"]} == DIRECT
    assert all("primary_snapshot" not in r["mapping_evidence"] for r in rows)


def test_h_k_two_backups_keep_original_flat_evidence_and_compare_instants(session, lineup):
    old = session.get(SfcIssue, "26169").snapshot[5]
    assert old["kickoff_utc"].endswith(".000000Z")
    assert lineup.fixtures[5].kickoff_utc.isoformat().endswith("+00:00")
    for n in range(2):
        rows = _store(session, lineup, at=NOW + timedelta(hours=n)).snapshot
        assert len(_ids(rows)) == 14 and len(_carried(rows)) == 10
        proof = rows[5]["mapping_evidence"]["primary_snapshot"]
        assert (
            proof["source_url"],
            proof["raw_sha256"],
            datetime.fromisoformat(proof["observed_utc"]),
        ) == (ROOT, "a" * 64, ORIGINAL)
        for key in ("home", "away", "fixture_id", "mapping_evidence"):
            assert proof[key] == old[key]
        assert proof["fixture_id"] != rows[5]["fixture_id"]


def test_m_same_time_swapped_unrecognized_teams(session, lineup):
    record = _store(session, _swap(lineup, 6, 9))
    for rows in (record.snapshot, sfc.refresh_snapshot(session, record)):
        assert not rows[5]["match_id"] and not rows[8]["match_id"] and len(_ids(rows)) == 12


def test_n_one_side_must_agree_literally_or_through_t89(session, lineup):
    lineup.fixtures[5] = replace(lineup.fixtures[5], home="甲")
    lineup.fixtures[6] = replace(lineup.fixtures[6], home="乙", away="丙")
    lineup.fixtures[7] = replace(
        lineup.fixtures[7], home="丁", away=lineup.fixtures[7].away + "全名"
    )
    rows = _store(session, lineup).snapshot
    assert {6, 8} <= _carried(rows) and 7 not in _carried(rows) and not rows[6]["match_id"]


def _add_jc(session, seq):
    old = session.get(Match, f"fdorg:{seq}")
    session.add(
        Match(
            match_id=f"jc:{seq}",
            source="jc",
            league=old.league,
            home_team_id=old.home_team_id,
            away_team_id=old.away_team_id,
            kickoff_utc=old.kickoff_utc,
            status="scheduled",
        )
    )
    session.flush()


@pytest.mark.parametrize("before_store", [True, False])
def test_q_new_jc_counterparts_for_exact_and_carried_rows(session, lineup, before_store):
    if not before_store:
        record = _store(session, lineup)
    for seq in (6, 13):
        _add_jc(session, seq)
    if before_store:
        record = _store(session, lineup)
    views = [sfc.refresh_snapshot(session, record)]
    if before_store:
        views.append(record.snapshot)
    for rows in views:
        assert (
            len(_ids(rows)) == 14
            and rows[5]["match_id"] == "jc:6"
            and rows[12]["match_id"] == "jc:13"
        )
        assert 6 in _carried(rows) and 13 not in _carried(rows)


def test_i_r_restore_bridges_for_every_slot_and_retain_previous_conflict(session):
    backup = _lineup()
    primary, bridges = _seed(session, backup, bridged=True)
    changed = dict(bridges[2], jc_id="jc:999")

    def conflict(at):
        return _store(session, primary, at=at, primary=True, bridges=[changed]).snapshot

    old = conflict(ORIGINAL + timedelta(minutes=1))
    assert old[2]["mapping_evidence"]["previous_bridge"]["jc_id"] == "jc:3"
    backup.fixtures[6] = replace(backup.fixtures[6], home="甲", away="乙")
    rows = _store(session, backup).snapshot
    assert rows[0]["match_id"] and not rows[6]["match_id"] and 6 in _carried(rows)
    assert all("primary_snapshot" in r["mapping_evidence"] for r in rows)
    restored = conflict(NOW + timedelta(hours=1))
    assert len(_ids(restored)) == 13 and not restored[2]["match_id"]
    assert restored[2]["mapping_evidence"]["previous_bridge"]["jc_id"] == "jc:3"
    for i in (0, 5, 6):
        assert restored[i]["mapping_evidence"]["reused_from_issue_snapshot"]
        assert restored[i]["fixture_id"] == primary.fixtures[i].fixture_id


def test_s_conflict_stays_blocked_until_primary_returns(session):
    backup = _lineup()
    primary, _ = _seed(session, backup)
    swapped = _swap(backup, 6, 13)
    for n in range(2):
        record = _store(session, swapped, at=NOW + timedelta(hours=n))
        for rows in (record.snapshot, sfc.refresh_snapshot(session, record)):
            assert len(_ids(rows)) == 12 and not rows[5]["match_id"] and not rows[12]["match_id"]
            assert (
                rows[5]["reason"] == CONFLICT
                and rows[5]["mapping_evidence"]["requires_manual_review"]
            )
            assert "fdorg:13" not in _ids(rows)
    record = _store(session, primary, at=NOW + timedelta(hours=2), primary=True)
    assert record.source_url == ROOT and len(_ids(record.snapshot)) == 14


@pytest.mark.parametrize("change", ["cancelled", "moved", "other", "missing"])
def test_read_rechecks_database_and_new_t89_result_without_rewriting(session, lineup, change):
    record = _store(session, lineup)
    old = session.get(Match, "fdorg:6")
    if change == "missing":
        session.delete(session.get(SfcIssueMatch, ("26169", 6)))
        session.flush()
        session.delete(old)
    elif change == "cancelled":
        old.status = "cancelled"
    elif change == "moved":
        old.kickoff_utc = lineup.fixtures[5].kickoff_utc + timedelta(minutes=1)
    else:
        f = lineup.fixtures[5]
        home, away = Team(name=f.home), Team(name=f.away)
        session.add_all([home, away])
        session.flush()
        session.add(
            Match(
                match_id="jc:999",
                source="jc",
                league=f.league,
                home_team_id=home.id,
                away_team_id=away.id,
                kickoff_utc=f.kickoff_utc,
                status="scheduled",
            )
        )
    session.flush()
    row = sfc.refresh_snapshot(session, record)[5]
    assert not row["match_id"] and row["mapping"] == "unmatched"
    reason = {"other": CONFLICT, "cancelled": "取消", "moved": "开球", "missing": "不在库里"}
    assert reason[change] in row["reason"]
    assert record.snapshot[5]["match_id"] == "fdorg:6"


@pytest.mark.parametrize("reverse", [True, False])
def test_q_explicit_counterpart_can_have_another_league_label(session, lineup, reverse):
    _add_jc(session, 6)
    jc = session.get(Match, "jc:6")
    old = session.get(Match, "fdorg:6")
    jc.league = "英格兰冠军联赛"
    if reverse:
        old.counterpart_id = jc.match_id
    else:
        jc.counterpart_id = old.match_id
    session.flush()
    record = _store(session, lineup)
    assert record.snapshot[5]["match_id"] == "jc:6"
    assert sfc.refresh_snapshot(session, record)[5]["match_id"] == "jc:6"


def test_o_cached_root_does_not_count_twice(offline):
    path, http, waits = offline
    http.get(URL, status=502)
    http.get(URL, body=BRIDGE)
    root = C500JcRoot()
    root.snapshot()
    http.get(ROOT, body=PAGE)
    result = sfc.collect_current_sfc(path, jc_root=root)
    assert result["status"] == "complete" and result["requests"] == 1
    assert result["bridge_attempts"] == 0 and _urls(http) == [URL, URL, ROOT] and waits == [5]
