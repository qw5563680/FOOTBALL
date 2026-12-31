import json

import pytest

from zucai.predict.goal_pricing.neutral_venues import NeutralVenues

TARGET = {
    "league": "示例邀请赛",
    "kickoff_utc": "2026-06-11T20:00:00+00:00",
    "home": "主队",
    "away": "客队",
}
EDITION = {
    "league": "示例邀请赛",
    "edition": "示例 2026",
    "start_beijing": "2026-06-12",
    "end_beijing": "2026-07-12",
    "hosts": ["东道主一", "东道主二"],
}
FIXTURE = {"date_beijing": "2026-06-12", "home": "主队", "away": "客队"}


def _rules(path, *, editions=(), fixtures=()):
    path.write_text(
        json.dumps({"version": 1, "editions": list(editions), "fixtures": list(fixtures)}),
        encoding="utf-8",
    )
    return NeutralVenues.read(path)


def test_only_confirmed_edition_and_fixture_are_neutral(tmp_path):
    default = NeutralVenues.read()
    assert default.apply(TARGET) is TARGET
    rules = _rules(tmp_path / "venues.json", editions=[EDITION], fixtures=[FIXTURE])
    assert rules.apply(TARGET) == dict(TARGET, neutral_venue=True)
    edition = dict(TARGET, away="非主办球队")
    assert rules.apply(edition) == dict(edition, neutral_venue=True)
    host = dict(TARGET, away="东道主二", neutral_venue=True)
    assert rules.apply(host) == dict(host, neutral_venue=False, away_ground=True)
    scoped = dict(TARGET, league="示例超级杯", home="客队", away="主队")
    assert rules.apply(scoped) == dict(scoped, neutral_venue=True)
    other = dict(TARGET, kickoff_utc="2026-07-12T16:00:00+00:00")
    assert rules.apply(other) is other
    assert "neutral_venue" not in TARGET


@pytest.mark.parametrize(
    ("editions", "fixtures"),
    [
        ([dict(EDITION, hosts=[])], []),
        ([dict(EDITION, start_beijing="2026-6-12")], []),
        ([EDITION, dict(EDITION, edition="冲突届次")], []),
        ([], [dict(FIXTURE, away="主队")]),
        ([], [FIXTURE, dict(FIXTURE, home="客队", away="主队")]),
    ],
)
def test_invalid_rules_fail_before_prediction(tmp_path, editions, fixtures):
    with pytest.raises(ValueError, match="中立场"):
        _rules(tmp_path / "venues.json", editions=editions, fixtures=fixtures)
