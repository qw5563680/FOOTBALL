"""One dropped connection must not cost a whole top-up, check or daily report."""

import io
import json
import logging
import time
from datetime import UTC, datetime
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError

import pytest
import responses
from requests import ConnectionError

from test_digest_notify import FIXTURE, ROOT, pinned
from test_stats_batch import NOW
from test_stats_batch import batch as batch
from test_t141_people_tail import calls, register_people
from test_t167_tail_collection import _receipt, _register
from test_t173_tail_queue import _people_calls, _run, _seed
from test_t173_tail_queue import one_team as one_team
from zucai import digest_notify, watchdog
from zucai.digest_notify import API, DISCLAIMER, _day
from zucai.stats_tail import TailBudget, queue_waiting


def http_error(code):
    return HTTPError("https://api.github.com/", code, "details", None, None)


@pytest.fixture
def github(monkeypatch):
    """Answer each real urlopen call from a script; collect the calls and the waits."""

    def start(*script):
        script, seen, waits = list(script), [], []

        def urlopen(request, timeout):
            assert timeout == 10
            seen.append((request.get_method(), request.full_url))
            answer = script.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return io.BytesIO(json.dumps(answer).encode())

        monkeypatch.setattr(watchdog, "urlopen", urlopen)
        monkeypatch.setattr(time, "sleep", waits.append)
        return watchdog.GitHub("example/repo", "offline-token"), seen, waits

    return start


@pytest.mark.parametrize(
    ("failures", "waits"),
    [
        ([URLError("offline disconnect")], [2]),
        ([TimeoutError("offline timeout"), http_error(502)], [2, 5]),
        ([IncompleteRead(b"half")], [2]),
    ],
)
def test_an_unanswered_read_is_asked_again(github, caplog, failures, waits):
    client, seen, waited = github(*failures, {"id": 7})
    with caplog.at_level(logging.WARNING):
        assert client.request(client.workflow) == {"id": 7}
    assert waited == waits and len(seen) == len(failures) + 1 and len(set(seen)) == 1
    assert caplog.text.count("GitHub 读取遇到") == len(failures)
    assert "offline-token" not in caplog.text


@pytest.mark.parametrize("last", [URLError("offline"), http_error(503), IncompleteRead(b"half")])
def test_a_read_that_never_answers_still_fails(github, last):
    client, seen, waited = github(URLError("first"), URLError("second"), last)
    with pytest.raises(OSError):
        client.request(client.workflow)
    assert len(seen) == 3 and waited == [2, 5]


@pytest.mark.parametrize("code", [403, 404, 429])
def test_a_refusal_is_not_asked_again(github, code):
    client, seen, waited = github(http_error(code))
    with pytest.raises(HTTPError) as error:
        client.request(client.workflow)
    assert error.value.code == code and len(seen) == 1 and not waited


@pytest.mark.parametrize("failure", [URLError("offline"), http_error(502), TimeoutError()])
def test_a_dispatch_is_sent_once_even_without_an_answer(github, failure):
    client, seen, waited = github(failure)
    with pytest.raises(OSError):
        client.dispatch({"operation": "daily"})
    assert [method for method, _ in seen] == ["POST"] and not waited


def test_one_dropped_queue_question_does_not_stop_the_tail(github):
    empty = {"workflow_runs": [], "total_count": 0}
    client, seen, waited = github(URLError("offline disconnect"), *[empty] * 8)
    budget = TailBudget(NOW, lambda: queue_waiting(client, 1))
    assert budget.check(NOW, 0, 5_000) is None
    assert len(seen) == 9 and waited == [2]
    client, seen, waited = github(*[URLError("offline")] * 3)
    budget = TailBudget(NOW, lambda: queue_waiting(client, 1))
    assert budget.check(NOW, 0, 5_000) == "queue_unavailable"
    assert len(seen) == 3


@pytest.mark.parametrize("dropped", [1, 2])
def test_one_dropped_batch_request_does_not_stop_the_tail(batch, one_team, dropped):
    _, archive, _, _ = batch
    current, history = _seed(batch)
    first = ("fixtures", {"ids": ["104"]})
    rest = ("fixtures", {"ids": ["105-103-102"]})
    with responses.RequestsMock(assert_all_requests_are_fired=dropped == 1) as http:
        for _ in range(dropped):
            _register(http, current, transport=ConnectionError("offline disconnect"))
        _register(http, current)
        register_people(http, (47,))
        _register(http, *history)
        result = _run(batch, f"dropped-{dropped}", bundled=True)
        if dropped == 1:
            assert calls(http) == [first, first, *_people_calls(), rest]
        else:
            assert calls(http) == [first, first]
        assert result["requests"] == len(http.calls)
    assert result.get("tail_stop") == (None if dropped == 1 else "collection_failed")
    receipt, held = _receipt(archive)
    assert receipt["outcome"] == ("ok" if dropped == 1 else "error") and not held


@pytest.fixture
def report(tmp_path, monkeypatch):
    """Post today's report through main; GitHub keeps what it accepted."""
    for name, value in {
        "GITHUB_ACTIONS": "true",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_TOKEN": "offline-token",
    }.items():
        monkeypatch.setenv(name, value)
    waits = []
    monkeypatch.setattr(time, "sleep", waits.append)
    today = _day(datetime.now(UTC))
    body = f"{DISCLAIMER}\n<!-- zucai-daily:{today} -->\n摘要\n"
    path = tmp_path / "latest.md"
    path.write_text(body, encoding="utf-8")
    issue = dict(FIXTURE["issue"], title=f"每日报告 {today:%Y-%m}")
    comments, posts = [], []

    def start(*answers):
        answers = list(answers)

        def post(request):
            posts.append(json.loads(request.body)["body"])
            status, accepted = answers.pop(0)
            if accepted:
                comments.append(dict(FIXTURE["comment"], body=body))
            if status is None:
                raise ConnectionError("offline disconnect")
            answer = comments[-1] if status == 201 else {"message": "details"}
            return status, {}, json.dumps(answer)

        responses.get(ROOT + "/issues", json=[issue])
        responses.add_callback(
            responses.GET,
            ROOT + "/issues/101/comments",
            callback=lambda _: (200, {}, json.dumps(comments)),
        )
        responses.add_callback(responses.POST, ROOT + "/issues/101/comments", callback=post)
        responses.patch(ROOT + "/issues/101", json=issue)
        responses.post(API + "/graphql", json=pinned([issue["node_id"]]))
        code = digest_notify.main(["--file", str(path), "--repository", FIXTURE["repository"]])
        return code, posts, comments, waits

    return start


@pytest.mark.parametrize(
    ("answers", "sent", "waits"),
    [
        ([(500, False), (201, True)], 2, [5]),
        ([(None, False), (502, False), (201, True)], 3, [5, 20]),
        # The comment exists although its answer was lost: found, never posted twice.
        ([(500, True)], 1, [5]),
        ([(None, True)], 1, [5]),
    ],
)
@responses.activate
def test_an_unanswered_report_is_delivered_once(report, answers, sent, waits):
    code, posts, comments, waited = report(*answers)
    assert code == 0 and len(posts) == sent and len(comments) == 1 and waited == waits


@pytest.mark.parametrize(
    ("answers", "sent", "waits"),
    [([(403, False)], 1, []), ([(500, False)] * 3, 3, [5, 20])],
)
@responses.activate
def test_a_refused_or_unreachable_report_still_fails(report, answers, sent, waits):
    code, posts, comments, waited = report(*answers)
    assert code == 1 and len(posts) == sent and not comments and waited == waits
