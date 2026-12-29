"""The sale deadline determines whether an ended flag invalidates a frozen lineup."""

from datetime import timedelta

import pytest

from test_sfc_report import NOW, build
from test_sfc_report import complete_issue as complete_issue
from zucai.report.render import _timestamp
from zucai.report.sfc import OPTIONS
from zucai.sfc_digest import _issue_lines
from zucai.sfc_publication import with_publication


@pytest.fixture
def lineup(complete_issue):
    engine, issue, batch = complete_issue
    frozen = with_publication(
        build(engine, issue, batch),
        {
            "published_utc": (NOW + timedelta(minutes=1)).isoformat(),
            "commit": "a" * 40,
            "candidate_path": "candidate/sfc.json",
        },
    )
    current = {
        "issue_no": issue.issue_no,
        "snapshot": [dict(row) for row in issue.snapshot],
        "sale_end_utc": frozen["sale_end_utc"],
        "official_verification": {"checked_at": NOW.isoformat(), "status": "pending"},
    }
    return current, frozen, _timestamp(frozen["sale_end_utc"])


def digest(current, frozen, now):
    lines = _issue_lines("issue.json", current, [("report", frozen)], [], now, str)
    return "\n".join(lines)


def assert_withheld(text):
    assert "场次或主客对阵存在差异，当前展示采用第三方场次快照" in text
    assert "无法确认赶上停售" in text
    assert text.count("无冻结概率") == 14
    assert "本期不展示任九复式" in text


def test_ended_flags_keep_all_picks_at_and_after_deadline(lineup):
    current, frozen, end = lineup
    assert not any(row.get("source_ended") for row in frozen["rows"])
    for row in current["snapshot"]:
        row["source_ended"] = True
    for now in (end, end + timedelta(hours=1)):
        text = digest(current, frozen, now)
        assert "已确认赶上停售" in text
        assert "无冻结概率" not in text
        assert "复式九场全中概率" in text
        table, _, _ = text.partition("14 场各取模型最高项")
        picks = [
            line.split(" | ")
            for line in table.splitlines()
            if line.startswith("| ") and " VS " in line
        ]
        assert len(picks) == 14
        for cells, row in zip(picks, frozen["rows"], strict=True):
            assert cells[6] == OPTIONS[row["top_outcome"]]
            assert cells[7].replace(r"\+", "+") == "+".join(OPTIONS[k] for k in row["selection"])


def test_changed_home_still_withheld_after_deadline(lineup):
    current, frozen, end = lineup
    current["snapshot"][0]["home"] = "另一支主队"
    assert_withheld(digest(current, frozen, end + timedelta(minutes=1)))


def test_ended_flag_still_withheld_before_deadline(lineup):
    current, frozen, end = lineup
    current["snapshot"][0]["source_ended"] = True
    assert_withheld(digest(current, frozen, end - timedelta(seconds=1)))


def test_ended_flag_still_withheld_without_deadline(lineup):
    current, frozen, end = lineup
    current["sale_end_utc"] = None
    current["snapshot"][0]["source_ended"] = True
    assert_withheld(digest(current, frozen, end))
