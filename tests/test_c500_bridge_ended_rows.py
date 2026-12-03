"""Rows whose sale has closed stay on the 500 JC page with blank provider IDs (seen 2026-11-05)."""

import logging
from pathlib import Path

import pytest

from zucai.sources.c500 import C500FixtureBridge

RAW = (Path(__file__).parents[1] / "data/fixtures/t26/full-bridge.html").read_bytes()
ENDED = (
    '<tr class="bet-tb-tr bet-tb-end" data-fixtureid="" data-homesxname="水晶宫" '
    'data-awaysxname="霍芬海姆" data-matchdate="2026-11-06" data-matchtime="01:45" '
    'data-simpleleague="欧罗巴" data-id="2042519" data-homeid="" data-awayid="" '
    'data-matchnum="周四002" data-isend="1"><td></td></tr>'
)


def page(*rows: str) -> bytes:
    text = RAW.decode("gb18030")
    head, tail = text.split("<tr", 1)
    return (head + "".join(rows) + "<tr" + tail).encode("gb18030")


def test_rows_without_any_provider_id_are_skipped_not_fatal(caplog):
    baseline = C500FixtureBridge().parse(RAW)
    with caplog.at_level(logging.WARNING, logger="zucai.sources.c500"):
        bridges = C500FixtureBridge().parse(page(ENDED))
    assert bridges == baseline
    assert all(b["jc_id"] != "jc:2042519" for b in bridges)
    assert "跳过1场" in caplog.text and "周四002" in caplog.text


@pytest.mark.parametrize(
    "fixture_id,home_id,away_id",
    [
        ("", "", ""),
        ("-1", "", ""),
        ("1420000", "", ""),
        ("1420000", "1", "0"),
        ("1420000", "¹", "2"),
        (None, "1", "2"),
    ],
)
def test_bad_provider_ids_only_skip_the_affected_row(fixture_id, home_id, away_id):
    row = ENDED
    for attr, value in (("fixtureid", fixture_id), ("homeid", home_id), ("awayid", away_id)):
        row = row.replace(f'data-{attr}=""', f'data-{attr}="{value}"' if value is not None else "")
    source = C500FixtureBridge()
    baseline = source.parse(RAW)
    assert source.parse(page(row)) == baseline
    assert source.skipped_match_nums == ["周四002"]
    assert source.parse(RAW) == baseline
    assert source.skipped_match_nums == []


@pytest.mark.parametrize("fixture_id", ["", "-1", "1420000"])
def test_page_with_only_unusable_rows_is_rejected(fixture_id):
    text = RAW.decode("gb18030")
    head, _ = text.split("<tr", 1)
    row = ENDED.replace('data-fixtureid=""', f'data-fixtureid="{fixture_id}"')
    body = (head + row + "</tbody></table></body></html>").encode("gb18030")
    with pytest.raises(ValueError, match="^比赛ID对照页没有任何带球队ID的场次$"):
        C500FixtureBridge().parse(body)


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("missing_header", "500比赛ID对照页不完整"),
        ("duplicate", "比赛ID对照重复，不能自动匹配"),
        ("decoding", "比赛ID对照身份缺失或解码失败"),
    ],
)
def test_invalid_page_still_fails(case, message):
    if case == "missing_header":
        raw = RAW.replace(b"betTbThead", b"x")
    elif case == "duplicate":
        head, rows = RAW.split(b"<tr", 1)
        first_row = rows.split(b"</tr>", 1)[0]
        raw = head + b"<tr" + first_row + b"</tr><tr" + rows
    else:
        raw = RAW.replace(b'data-homesxname="', b'data-homesxname="\xff', 1)
    with pytest.raises(ValueError, match=f"^{message}$"):
        C500FixtureBridge().parse(raw)
