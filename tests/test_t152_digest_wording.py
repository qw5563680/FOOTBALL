"""Check the display without altering the verified prediction or ledger inputs."""

from collections import Counter
from copy import deepcopy

from test_t112_digest_absences import BATCH, GENERATED, MATCH, MATCH_ID, NOW, RUN, _reader, _web
from zucai import daily_digest, digest_absences, digest_coverage
from zucai.absences import make_apif_document
from zucai.digest_views import _market_gap_line
from zucai.formal_model import DIXON_COLES, GOAL_PRICING


def test_four_roster_counts_agree_with_evidence_for_each_frozen_match(tmp_path, monkeypatch):
    match_statuses = [(True, True)] * 7 + [(True, False)] * 16 + [(False, True)] * 4
    match_statuses += [(False, False)] * 4
    rows = [dict(MATCH, match_id=f"jc:{i}") for i in range(len(match_statuses))]
    states = dict(zip((row["match_id"] for row in rows), match_statuses, strict=True))
    api = make_apif_document(BATCH, RUN, {MATCH_ID: _reader()}, generated_utc=GENERATED)
    api = api["matches"][MATCH_ID]
    web = _web()
    viewed = Counter()
    original = digest_absences._render_row

    def track(match, apif, online, note):
        viewed[(apif is not None, online is not None)] += 1
        return original(match, apif, online, note)

    monkeypatch.setattr(digest_absences, "_render_row", track)
    monkeypatch.setattr(digest_absences, "_match_rows", lambda *_: rows)
    monkeypatch.setattr(
        digest_absences,
        "_apif",
        lambda _archive, match, *_: (
            (api, "api", "sha", False) if states[match["match_id"]][0] else None
        ),
    )
    monkeypatch.setattr(
        digest_absences,
        "select_web_document",
        lambda _archive, match_id, *_: ((web, "web", "sha") if states[match_id][1] else None, None),
    )
    lines, receipts = digest_absences.section(
        tmp_path,
        NOW,
        manifest={},
        publications={},
        latest={},
        planned_days=[],
        batches=[
            (
                "2026-12-02",
                MATCH["forecast_path"],
                {"formal_model": GOAL_PRICING, "formal_model_version": "t142-v1"},
            )
        ],
    )
    assert viewed == Counter(match_statuses)
    assert viewed.total() == 31 and len([line for line in lines if line.startswith("| 周")]) == 31
    assert lines[2] == (
        "31 场：接口和联网都取得 7 场，只有接口 16 场，"
        "只有联网 4 场，都没取得 4 场（没有冻结名单 4 场）。"
    )
    assert "正式模型怎么计入" in lines[4]
    assert "现在的正式版本只数" not in "\n".join(lines)
    assert receipts == {"api": "sha", "web": "sha"}


def test_coverage_compacts_only_identical_missing_rows_in_new_reports():
    missing = {
        "formal": False,
        "baseline": None,
        "kickoff_utc": None,
        "match_id": None,
        "reason": "尚未取得完整的14场赛程表",
        "action": "补齐逐场赛程",
    }
    coverage = {
        "as_of_utc": "2026-12-05T00:00:00Z",
        "jc": {},
        "sfc": {"26179": [dict(missing, seq=n) for n in range(1, 15)]},
    }
    source = deepcopy(coverage)
    header, shown = digest_coverage.sections(coverage, None, formal_only=True)
    assert "未生成 14/14" in header[0]
    assert [line.split(" | ")[1] for line in shown if "26179 期" in line] == ["第 1–14 场"]
    assert source == coverage

    def field_lines(*, formal_only=True):
        return [
            line
            for line in digest_coverage.sections(coverage, None, formal_only=formal_only)[1]
            if "26179 期" in line
        ]

    assert len(field_lines(formal_only=False)) == 14
    coverage["sfc"]["26179"][4]["reason"] = "比赛身份仍待核"
    separately = field_lines()
    assert len(separately) == 14 and "比赛身份仍待核" in separately[4]
    coverage["sfc"]["26179"][4].update(reason=missing["reason"], formal=True)
    assert len(field_lines()) == 14


def test_market_gap_wording_keeps_the_directions_and_percentage_points():
    rows = [
        {
            "match_id": "jc:t177-gap",
            "jc_num": "周三004",
            "home": "埃因霍温",
            "away": "马竞",
            "status": "predicted",
            "model_probabilities": {"h": 0.545, "d": 0.230, "a": 0.225},
            "market": {"probabilities": {"h": 0.4, "d": 0.3, "a": 0.3}},
        }
    ]
    [line, _] = _market_gap_line(rows, model_label="正式模型")
    assert line == (
        "正式模型与市场参考差距最大的方向：周三004 埃因霍温 VS 马竞，"
        "主胜，正式模型高 14.5 个百分点。"
    )
    assert line.replace("正式模型", "球队模型") == _market_gap_line(rows)[0]


def test_the_original_paper_settlement_count_belongs_with_legacy_bets():
    periods = {
        DIXON_COLES: {"first_date": "2026-12-05", "last_date": "2026-12-05"},
        GOAL_PRICING: {"first_date": "2026-12-05", "last_date": "2026-12-05"},
    }
    summary = {"formal_model_periods": periods, "accounts": {"1.05": {"A": {"settled": 93}}}}
    proof = "模拟盈利证据（A / 1.05）：已结 93 / 500"
    legacy = daily_digest._settlement_sections(
        [], {"accounts": summary["accounts"]}, [], NOW.date(), None
    )
    assert proof in "\n".join(legacy) and "旧模型纸面账户" not in "\n".join(legacy)
    current = daily_digest._settlement_sections([], summary, [], NOW.date(), None)
    assert proof not in "\n".join(current)
    paper = daily_digest._paper_sections([], summary, {}, None, NOW, None, paused=True)
    assert "旧模型纸面账户 · " + proof in "\n".join(paper)
