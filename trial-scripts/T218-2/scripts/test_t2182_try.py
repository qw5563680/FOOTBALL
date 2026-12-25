"""T218-2 试改的小试：每周重读一次接口目录（全部断网，回答是造的）。"""

import json
import os
import shutil
from datetime import timedelta
from pathlib import Path

import pytest
import responses

import test_cloud_apis as clock
from test_cloud_apis import environment as environment
from test_t22_backfill import CASES
from test_t194_season_refresh import DAY, _directory, _mock, _page, _tomorrow
from test_t194_season_refresh import database as database
from test_t194_season_refresh import tail as tail
from zucai import stats_scope
from zucai.cloud_catalogue import _previous_pointers
from zucai.cloud_feeds import archive_info, export_feeds, restore_feeds
from zucai.league_registry import load_registry
from zucai.season_refresh import BEIJING, PROGRESS, collect_refresh, directory_read, progress
from zucai.stats_tail import TailBudget

LEAGUES = "https://v3.football.api-sports.io/leagues"
REAL = Path(__file__).parents[1] / "data/fixtures/t65/apif-catalogue-real.json"


def _answer(codes=("41", "80"), end="2027-05-02", **changes):
    """A /leagues answer for a few registered competitions, shaped like the real one."""
    template = json.loads(REAL.read_bytes())["response"][0]
    names = load_registry()["providers"]["apif"]
    rows = []
    for code in codes:
        row = json.loads(json.dumps(template))
        row["league"].update(id=int(code), name=names[code]["config"]["api_name"])
        season = json.loads(json.dumps(row["seasons"][-1]))
        season.update(year=2026, start="2026-08-01", end=end, current=True)
        season["coverage"]["injuries"] = True
        for key in season["coverage"]["fixtures"]:
            season["coverage"]["fixtures"][key] = True
        row["seasons"] = [season]
        rows.append(row)
    doc = dict(get="leagues", parameters=[], errors=[], results=len(rows), response=rows)
    doc["paging"] = dict(current=1, total=1)
    doc.update(changes)
    return doc


def _run(db, run_id, *pages, leagues=None, status=200, expect=None):
    with responses.RequestsMock() as http:
        if leagues is not None:
            http.get(LEAGUES, json=leagues, status=status, headers=CASES["paid_headers"])
        for page in pages:
            _mock(http, page)
        report = collect_refresh(
            db, run_id, TailBudget(clock.CLOCK, lambda: False), now=lambda: clock.CLOCK
        )
        wanted = len(pages) + int(leagues is not None) if expect is None else expect
        assert len(http.calls) == report["requests"] == wanted, report["errors"]
    return report


def _week(monkeypatch, days=7):
    monkeypatch.setattr(clock, "CLOCK", clock.CLOCK + timedelta(days=days))


def test_weekly_directory_read_store_and_old_program(database, tmp_path, monkeypatch):
    root = database.parent
    _directory(root)  # 指针里那份是 11-02 取的，只有英甲 41
    pointer = (root / "state/catalogue/latest.json").read_bytes()

    # 当天：不到 7 天，不读目录
    first = _run(database, "one", _page())
    assert "directory" not in first and "leagues" not in progress(root)
    assert (root / "state/catalogue/latest.json").read_bytes() == pointer

    # 7 天以后：读一次；新目录多了德丙 80，同一班就把 80/2026 排上
    _week(monkeypatch)
    both = _page(), _page("80", number=10001)
    second = _run(database, "two", *both, leagues=_answer())
    assert second["directory"] == "saved"
    folder = root / "state/catalogue/two"
    assert {p.name for p in folder.iterdir()} == {
        "apif-raw.json", "apif-meta.json", "apif.json", "backfill.json", "backfill",
    }
    latest = json.loads((root / "state/catalogue/latest.json").read_bytes())
    assert latest["providers"]["apif"]["run_id"] == "two"
    assert _previous_pointers(root) == ({"apif": latest["providers"]["apif"]}, [])
    row = progress(root)["leagues"]
    assert (row["outcome"], row["raw_path"], row["attempts"]) == ("saved", "", 1)
    day = clock.CLOCK.astimezone(BEIJING).date()
    assert directory_read(root, progress(root)) == day.isoformat()
    assert second["leagues"]["80"]["new_fixtures"] == 1
    table = stats_scope.season_table(root)
    assert table["season_windows"]["80"]["2026"] == ["2026-08-01", "2027-05-02"]
    assert table["leagues"]["80"]["2026"]["injuries"] is True
    base = stats_scope._catalogue(stats_scope.CATALOGUE_PATH)
    assert table["leagues"]["39"] == base["leagues"]["39"]  # 新目录里没有的赛事：还用老表

    # 同一天再跑：什么都不请求
    again = _run(database, "same-day")
    assert again["requests"] == 0 and not (root / "state/catalogue/same-day").exists()

    # 再过 7 天：回答的内容没变（只是外面那层变了）→ 记「没变」，不存新的，指针不动
    _week(monkeypatch)
    unchanged = _run(database, "three", *both, leagues=_answer(extra="envelope"))
    assert unchanged["directory"] == "unchanged"
    assert not (root / "state/catalogue/three/apif-raw.json").exists()
    assert json.loads((root / "state/catalogue/latest.json").read_bytes()) == latest
    assert progress(root)["leagues"]["last_date"] > row["last_date"]

    # 再过 7 天：接口报错 → 记失败、指针不动；当天最多试三次
    _week(monkeypatch)
    for attempt in (1, 2, 3):
        pages = both if attempt == 1 else ()
        failed = _run(database, f"bad-{attempt}", *pages, leagues=_answer(), status=503)
        assert failed["directory"] == "failed" and failed["unchanged"] == len(pages)
        assert progress(root)["leagues"]["attempts"] == attempt
    assert _run(database, "bad-4")["requests"] == 0
    assert json.loads((root / "state/catalogue/latest.json").read_bytes()) == latest

    # 第二天：回答里有一季缺字段 → 整份不收，指针不动
    _tomorrow(monkeypatch)
    broken = _answer()
    del broken["response"][0]["seasons"][0]["start"]
    report = _run(database, "broken", *both, leagues=broken)
    assert report["directory"] == "failed"
    assert json.loads((root / "state/catalogue/latest.json").read_bytes()) == latest
    assert not (root / "state/catalogue/broken/apif-raw.json").exists()

    # 第三天：赛季结束日往后挪了 → 存新的，指针换过去
    _tomorrow(monkeypatch)
    moved = _run(database, "moved", *both, leagues=_answer(end="2027-05-30"))
    assert moved["directory"] == "saved"
    assert stats_scope.season_table(root)["season_windows"]["41"]["2026"][1] == "2027-05-30"
    assert _previous_pointers(root)[1] == []

    # 存档再还原：目录三个文件、指针、进度逐字节相同
    archive = tmp_path / "saved"
    export_feeds(database, archive, DAY, "export")
    assert archive_info(archive)
    restored = tmp_path / "restored/zucai.db"
    restore_feeds(archive, restored)
    for run in ("two", "moved"):
        for name in ("apif-raw.json", "apif-meta.json", "apif.json"):
            key = f"state/catalogue/{run}/{name}"
            assert (restored.parent / key).read_bytes() == (root / key).read_bytes()
    for key in (PROGRESS, "state/catalogue/latest.json"):
        assert (restored.parent / key).read_bytes() == (root / key).read_bytes()
    assert stats_scope.season_table(restored.parent) == stats_scope.season_table(root)
    keep = os.environ.get("T2182_KEEP")
    if keep:
        shutil.copytree(archive, Path(keep) / "archive")


def test_tail_command_uses_the_stored_directory(database, environment, tail, monkeypatch):
    """补采命令走完整条路：读目录 → 存进数据分支副本 → 发布检查点。"""
    events, summary = tail("tail-1")
    assert events == ["season-refresh", "technical"], summary
    assert not (environment / "state/catalogue/tail-1/apif-raw.json").exists()
    _week(monkeypatch)
    monkeypatch.setenv("ZUCAI_STATS_TAIL_STARTED", str(int(clock.CLOCK.timestamp())))
    seen = {}

    def stats(db, archive, *args, **kwargs):
        seen["table"] = stats_scope._table()
        return {"status": "complete", "requests": 0, "inserted": 0, "mode": "tail"}

    monkeypatch.setattr("zucai.cloud_stats.collect_batch", stats)
    argv = ["tail", "--archive", str(environment), "--db", str(database), "--run-id", "tail-2"]
    with responses.RequestsMock() as http:
        http.get(LEAGUES, json=_answer(("41",), end="2027-06-20"), headers=CASES["paid_headers"])
        _mock(http, _page())
        from zucai import cloud_stats

        assert cloud_stats.main(argv) == 0
        assert len(http.calls) == 2
    assert (environment / "state/catalogue/tail-2/apif-raw.json").is_file()
    assert seen["table"]["season_windows"]["41"]["2026"][1] == "2027-06-20"
    assert stats_scope._CURRENT is None  # 命令跑完还原，不留给同一进程里的别的程序
