"""T272. Pair the synthetic T197 catalogue with explicit World seasons, never live HTTP."""

import json
from hashlib import sha256

import pytest
import responses

from test_t197_season_pages_probe import (
    API,
    FIRST,
    LATEST,
    META,
    RAW,
    ROOT,
    SAMPLE,
    SECOND,
    change,
    put,
    season,
)
from test_t197_season_pages_probe import env as env
from zucai import cloud_season_pages_probe as probe
from zucai.cloud_feeds import MANIFEST


def test_approved_list_matches_appendix_one():
    entries = json.loads((ROOT / "data/api_football/world_season_pages.json").read_bytes())
    assert len(entries) == len({row["league_id"] for row in entries}) == 42
    assert sum(len(row["seasons"]) for row in entries) == 107
    assert all(row["seasons"] == sorted(set(row["seasons"])) for row in entries)
    assert 2026 in next(r["seasons"] for r in entries if r["league_id"] == 11)
    draft = json.dumps(entries, ensure_ascii=False, indent=2).encode()
    assert (
        sha256(draft).hexdigest()
        == "8d5af4cf3ea906fa0aa3e423410235c0000485529d2127473d972c7f78b4b739"
    )


def listed(*years, code=9001):
    return {"league_id": code, "name": "Other", "seasons": list(years)}


def use_list(env, monkeypatch, entries):
    path = env.root / "world_season_pages.json"
    put(path, entries)
    monkeypatch.setattr(probe, "WORLD_PAGES", path)


def add_years(env, years, *, include_history=False):
    def extend(doc):
        world = next(item for item in doc["response"] if item["league"]["id"] == 9001)
        # Explicitly approved years can have unusable dates, as for Sudamericana 2026.
        world["seasons"].extend(season(y, "2286-11-20", False, "1970-01-01") for y in years)
        if include_history:
            domestic = next(item for item in doc["response"] if item["league"]["id"] == 9004)
            domestic["seasons"].extend(season(y, current=False) for y in (2022, 2023, 2023))

    change(env.archive, RAW, extend)
    digest = sha256((env.archive / RAW).read_bytes()).hexdigest()
    change(env.archive, META, lambda d: d.update(sha256=digest))
    change(env.archive, LATEST, lambda d: d["providers"]["apif"].update(raw_sha256=digest))


def test_the_whole_original_plan_survives_before_the_list(env, monkeypatch):
    files = {RAW, META, LATEST}
    original = probe.season_plan(env.archive, files)["leagues"]
    use_list(env, monkeypatch, [listed(2024)])
    pages = probe.season_plan(env.archive, files)["leagues"]
    old = next(r for r in original if r["league_id"] == 9001)
    assert old["skip_reason"] == "World" and old["outcome"] == "skipped"
    assert pages == [*original, old | dict(listed=True, skip_reason=None, outcome="pending")]


@pytest.mark.parametrize(
    "entries,why",
    [
        ([listed(2024), listed(2024, code=3)], "已登记"),
        ([listed(2025, code=9004)], "World"),
        ([listed(2025, code=9999)], "目录"),
        ([listed(2023, 2024)], "赛季"),
        ([listed(2024), listed(2024)], "重复"),
        ([listed(2024, 2024)], "赛季"),
        ([listed(2024, code=True)], "正整数"),
        ([listed(2024, code=0)], "正整数"),
        ([listed(2024.0)], "赛季"),
        ([listed(True)], "赛季"),
        ([listed(2024, 2023)], "升序"),
        ([listed()], "赛季"),
        ([listed(2024) | {"name": ""}], "名称"),
        ([None], "清单"),
        ({}, "清单"),
    ],
)
def test_invalid_list_stops_before_even_the_id_questions(env, monkeypatch, entries, why):
    use_list(env, monkeypatch, entries)
    put(probe.QUESTIONS, [123])
    before = (env.archive / MANIFEST).read_bytes()
    with responses.RequestsMock() as http, pytest.raises(ValueError, match=why):
        env.run("invalid")
    assert not http.calls and not env.release.selections
    assert (env.archive / MANIFEST).read_bytes() == before


def test_page_ceiling_counts_seasons_not_competitions(env, monkeypatch):
    years = list(range(1900, 2051))
    add_years(env, set(years) - {2024})
    use_list(env, monkeypatch, [listed(*years[:-1])])
    rows = probe.season_plan(env.archive, {RAW, META, LATEST})["leagues"]
    assert sum(bool(r.get("listed")) for r in rows) == 150
    use_list(env, monkeypatch, [listed(*years)])
    with responses.RequestsMock() as http, pytest.raises(ValueError, match="150"):
        env.run("too-many")
    assert not http.calls and not env.release.selections


def answer(year):
    doc = json.loads((SAMPLE / "9004.json").read_bytes())
    doc["parameters"].update(league="9001", season=str(year))
    for row in doc["response"]:
        row["league"].update(id=9001, season=year)
    return doc


def test_originals_then_listed_pages_resume_by_season_and_count_verified_outcomes(env, monkeypatch):
    add_years(env, [2025, 2026], include_history=True)
    use_list(env, monkeypatch, [listed(2024, 2025, 2026)])
    urls = [API + f"?league=9001&season={y}" for y in (2024, 2025, 2026)]
    earlier = API + "?league=9004&season=2023"
    empty = answer(2024) | dict(results=0, response=[])
    with responses.RequestsMock() as http:
        # History starts in 2023. Duplicate years only cost one page.
        http.get(earlier, json=empty | dict(parameters=dict(league="9004", season="2023")))
        http.get(FIRST, body=(SAMPLE / "9004.json").read_bytes())
        http.get(SECOND, body=(SAMPLE / "9005.json").read_bytes())
        http.get(urls[0], json=empty)
        first = env.run("first", "--max-requests", "4")
        assert first["requests"] == 4 and first["stopped_reason"] == "max_requests"
        assert first["counts"]["listed"] == dict(complete=0, empty=1, failed=0, pending=2)
        http.get(urls[1], json=answer(2025))
        http.get(urls[2], json=answer(2026), status=503)
        second = env.run("second")
        assert second["requests"] == 2
        assert [call.request.url for call in http.calls] == [earlier, FIRST, SECOND, *urls]
        assert second["counts"]["listed"] == dict(complete=1, empty=1, failed=1, pending=0)
        reused, good, failed = second["leagues"][-3:]
        assert reused["outcome"] == "reused" and reused["fixtures"] == 0
        assert failed["outcome"] == "failed" and failed["reason"]
        assert good["season"] == 2025 and good["fixtures"] == 4
        assert good["finished"] == 3 and good["teams"] == 5
        assert (good["first_date"], good["last_date"]) == ("2025-02-01", "2025-02-04")
        assert len(good["raw_sha256"]) == 64
        http.get(urls[2], json=answer(2026))
        third = env.run("third")
        assert third["requests"] == 1 and http.calls[-1].request.url == urls[2]
        last = env.run("last")
        assert last["requests"] == 0 and len(http.calls) == 7
        assert last["counts"]["listed"] == dict(complete=2, empty=1, failed=0, pending=0)
        assert all(r["outcome"] == "reused" for r in last["leagues"][-3:])
    index = env.archive / "state/catalogue/last/season-pages/teams.json"
    assert (
        index.read_bytes()
        == (env.archive / "state/catalogue/third/season-pages/teams.json").read_bytes()
    )
    teams = json.loads(index.read_bytes())
    assert [r for r in teams["101"] if r["league_id"] == 9001] == [
        dict(league_id=9001, season=y, matches=4) for y in (2025, 2026)
    ]
