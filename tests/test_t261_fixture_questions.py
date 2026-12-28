"""T261-2. Synthetic ID batches, archived alongside the T197 season samples."""

import csv
import hashlib
import json
from zipfile import ZipFile

import pytest
import requests
import responses

from test_t197_season_pages_probe import API, FIRST, SAMPLE, SECOND, change, put, rows
from test_t197_season_pages_probe import env as env
from zucai import cloud_season_pages_probe as probe
from zucai.cloud_feeds import archive_info


def url(ids):
    return API + "?ids=" + "-".join(map(str, ids))


def answer(ids, returned=None):
    page = json.loads((SAMPLE / "9004.json").read_bytes())
    games = []
    for number in ids if returned is None else returned:
        game = json.loads(json.dumps(page["response"][0]))
        game["fixture"].update(id=number, status={"short": "FT"})
        game["events"] = []
        games.append(game)
    page.update(parameters={"ids": "-".join(map(str, ids))}, results=len(games), response=games)
    return page


def folder(env, name):
    return env.archive / f"state/catalogue/{name}/season-pages"


def test_empty_questions_preserve_the_season_probe(env):
    put(env.root / "questions.json", [])
    with responses.RequestsMock() as http:
        http.get(FIRST, body=(SAMPLE / "9004.json").read_bytes())
        result = env.run("only", "--max-requests", "1")
        assert [r.request.url for r in http.calls] == [FIRST]
    assert "questions" not in result and rows(result)[9004]["outcome"] == "complete"
    assert set(json.loads((folder(env, "only") / "manifest.json").read_bytes())) == {
        "run_id",
        "pages",
    }


def test_ids_in_batches_of_twenty_first_shared_limit_and_verified_resume(env):
    first = list(range(101, 121))
    last = [121]
    put(env.root / "questions.json", last + first)
    old = env.db.read_bytes()
    with responses.RequestsMock() as http:
        http.get(url(first), json=answer(first))
        one = env.run("one", "--max-requests", "1")
        assert [r.request.url for r in http.calls] == [url(first)]
        assert one["requests"] == 1 and one["stopped_reason"] == "max_requests"
        assert [q["outcome"] for q in one["questions"]] == ["complete", "pending"]
        assert rows(one)[9004]["outcome"] == "pending"
        put(env.root / "questions.json", first + last)
        http.get(url(last), json=answer(last))
        http.get(FIRST, body=(SAMPLE / "9004.json").read_bytes())
        two = env.run("two", "--max-requests", "2")
        assert [r.request.url for r in http.calls] == [url(first), url(last), FIRST]
        assert two["requests"] == 2 and two["questions"][0]["source_run"] == "one"
        assert rows(two)[9004]["outcome"] == "complete"
        http.get(SECOND, body=(SAMPLE / "9005.json").read_bytes())
        again = env.run("again")
        assert again["requests"] == 1 and rows(again)[9004]["outcome"] == "reused"
        assert all(q["outcome"] == "reused" for q in again["questions"])
        assert len(env.release.downloads) == 3
        put(env.root / "questions.json", [])
        assert env.run("noids")["requests"] == 0
    assert env.db.read_bytes() == old
    assert not json.loads((folder(env, "one") / "teams.json").read_bytes())
    docs = json.loads((folder(env, "two") / "manifest.json").read_bytes())
    [entry] = docs["questions"]
    assert entry["fixture_ids"] == last and entry["name"] == docs["pages"][0]["name"]
    with (env.archive / probe.ASSETS).open() as f:
        receipts = list(csv.DictReader(f))
    assert [r["run_id"] for r in receipts] == ["one", "two", "again"]
    receipt = receipts[1]
    path = env.release.root / receipt["tag"] / receipt["name"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == receipt["sha256"]
    with ZipFile(path) as z:
        raw = z.read(entry["member"])
        assert json.loads(raw) == answer(last)
        assert hashlib.sha256(raw).hexdigest() == entry["raw_sha256"]
    assert not any(
        key.endswith(".zip") or key.endswith(entry["member"])
        for key in archive_info(env.archive)["files"]
    )


@pytest.mark.parametrize(
    "returned,state,missing,extra",
    [
        ([3, 4, 5], "partial", [], [5]),
        ([3], "partial", [4], []),
        ([], "empty", [3, 4], []),
        ([3, 3, 4], "partial", [3], []),
        ([4, 3], "complete", [], []),
    ],
)
def test_answers_report_gaps_and_reuse_the_verified_original(env, returned, state, missing, extra):
    ids = [3, 4]
    put(env.root / "questions.json", ids)
    with responses.RequestsMock() as http:
        http.get(url(ids), json=answer(ids, returned))
        first = env.run("answer", "--max-requests", "1")
        http.get(FIRST, body=(SAMPLE / "9004.json").read_bytes())
        second = env.run("recheck", "--max-requests", "1")
        assert [r.request.url for r in http.calls] == [url(ids), FIRST]
    for report in (first, second):
        [row] = report["questions"]
        assert row["answer"] == state and row["unexpected"] == extra
        assert row["unanswered"] == missing and row["answered"] == sorted(set(ids) - set(missing))
        assert sorted(map(int, row["problems"])) == missing
        if returned == [3, 3, 4]:
            assert "重复" in row["problems"]["3"]
    assert second["questions"][0]["outcome"] == "reused"


@pytest.mark.parametrize(
    "issue", ["archive", "zip", "member", "wrong_batch", "network", "scope", "api_error"]
)
def test_no_credit_without_a_verified_reply(env, monkeypatch, issue):
    ids = [3, 4]
    put(env.root / "questions.json", ids)
    doc = answer(ids)
    if issue == "scope":
        doc["parameters"]["ids"] = "6-7"
    if issue == "api_error":
        doc["errors"] = {"rateLimit": "retry"}
    with responses.RequestsMock() as http:
        if issue == "network":
            http.get(url(ids), body=requests.ConnectionError("sensitive"))
        else:
            http.get(url(ids), json=doc)
        with monkeypatch.context() as patch:
            if issue == "archive":
                patch.setattr(env.release, "upload", lambda tag, path: {})
            bad = env.run("bad", "--max-requests", "1")
        assert bad["requests"] == 1 and http.calls[0].request.url == url(ids)
        if issue == "zip":
            [file] = env.release.root.rglob("*.zip")
            file.write_bytes(b"bad ZIP")
        elif issue == "wrong_batch":
            ids = [5, 6]
            put(env.root / "questions.json", ids)
            change(
                env.archive,
                "state/catalogue/bad/season-pages/manifest.json",
                lambda m: m["questions"][0].update(fixture_ids=ids),
            )
        elif issue == "member":
            change(
                env.archive,
                "state/catalogue/bad/season-pages/manifest.json",
                lambda m: m["questions"][0].update(raw_sha256="0" * 64),
            )
        else:
            [failed] = bad["questions"]
            assert (
                failed["outcome"] == "failed"
                and failed["reason"]
                and "sensitive" not in str(failed)
            )
        http.get(url(ids), json=answer(ids))
        good = env.run("fixed", "--max-requests", "1")
        assert [r.request.url for r in http.calls] == [url([3, 4]), url(ids)]
    assert good["questions"][0]["answer"] == "complete"


@pytest.mark.parametrize("ids", [[True], [0], [-1], ["2-3"], list(range(1, 22)) + [1], {}])
def test_validate_all_ids_before_contacting_either_service(env, ids):
    put(env.root / "questions.json", ids)
    with responses.RequestsMock() as http, pytest.raises(ValueError):
        env.run("badids")
    assert not http.calls and not env.release.selections


def test_no_question_bypasses_the_quota_reserve(env):
    put(env.root / "questions.json", [5])
    change(env.archive, probe.QUOTA, lambda q: q.update(used=6500, remaining=1000))
    with responses.RequestsMock() as http:
        blocked = env.run("blocked")
    assert blocked["stopped_reason"] == "quota" and not http.calls
    assert blocked["questions"][0]["outcome"] == "pending" and not env.release.selections


def test_event_coverage_is_listed_without_copying_events_to_the_archive(env):
    ids = [6, 7, 8, 9]
    put(env.root / "questions.json", ids)
    doc = answer(ids)
    present, _, absent, invalid = doc["response"]
    present["events"] = [{"type": "Goal", "detail": "synthetic-goal-test"}]
    del absent["events"]
    invalid["events"] = "invalid"
    with responses.RequestsMock() as http:
        http.get(url(ids), json=doc)
        report = env.run("details", "--max-requests", "1")
    assert report["questions"][0]["events"] == {
        "6": {"outcome": "ok", "rows": 1},
        "7": {"outcome": "empty", "rows": 0},
        "8": {"outcome": "missing", "rows": None},
        "9": {"outcome": "invalid", "rows": None},
    }
    for p in folder(env, "details").glob("*.json"):
        assert "synthetic-goal-test" not in p.read_text()
