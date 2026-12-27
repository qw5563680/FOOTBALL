"""把 T251 的参考改法写进一份主干副本：apply_ref.py <副本目录>"""
import sys
from pathlib import Path

root = Path(sys.argv[1])


def rep1(text, old, new):
    assert text.count(old) == 1, (text.count(old), old[:60])
    return text.replace(old, new)


p = root / "src/zucai/artifact_github.py"
t = p.read_text(encoding="utf-8")
t = rep1(
    t,
    """            if len(batch) < 100 or len(rows) >= expected:
                return rows.values() if len(rows) == expected else None
            page += 1
""",
    """            if len(batch) < 100 or len(rows) >= expected:
                surplus = expected - len(rows)
                return (rows, surplus) if 0 <= surplus < 100 else None
            page += 1
""",
)
t = rep1(
    t,
    """        for attempt in range(3):
            rows = self._artifact_listing()
            if rows is not None:
                return [r for r in rows if not r["name"].startswith("ci-test-shard-")]
            LOG.warning("第 %d 次清点 Actions 附件时分页不一致", attempt + 1)
""",
    """        # Expired artifacts leave the pages at once, but GitHub's total can lag by
        # about 20 minutes. Trust a short listing only if a second pass repeats it.
        previous = None
        for attempt in range(3):
            listing = self._artifact_listing()
            if listing is not None:
                rows, surplus = listing
                if not surplus or rows.keys() == previous:
                    if surplus:
                        LOG.warning("附件总数比列出来的多 %d 个，两遍列出来的一样，照搬", surplus)
                    return [r for r in rows.values() if not r["name"].startswith("ci-test-shard-")]
                previous = rows.keys()
            LOG.warning("第 %d 次清点 Actions 附件时分页不一致", attempt + 1)
""",
)
p.write_text(t, encoding="utf-8")

p = root / "tests/test_artifact_originals.py"
t = p.read_text(encoding="utf-8")
t = rep1(
    t,
    """def test_incomplete_actions_listing_never_seals_a_day():
    service = Service(artifact(1))
    original = service.request

    def truncated(method, url, **kwargs):
        response = original(method, url, **kwargs)
        if url.endswith("/actions/artifacts"):
            response._content = json.dumps(dict(response.json(), total_count=2)).encode()
        return response

    service.request = truncated
    report = service.sweep()
    assert report.errors and not service.downloads and not service.uploads
    assert service.calls.count("/repos/offline/football/actions/artifacts") == 3
""",
    """def relist(service, *passes):
    \"\"\"Serve one (total, visible ids) pair per listing pass.\"\"\"
    original, left = service.request, list(passes)

    def request(method, url, **kwargs):
        response = original(method, url, **kwargs)
        if url.endswith("/actions/artifacts"):
            total, ids = left.pop(0)
            rows = [a for a in response.json()["artifacts"] if a["id"] in ids]
            response._content = json.dumps(dict(total_count=total, artifacts=rows)).encode()
        return response

    service.request = request
    return left


@pytest.mark.parametrize(
    "passes",
    [
        [(0, {1, 2, 3})] * 3,  # fewer than listed
        [(103, {1, 2, 3})] * 3,  # at least one page is missing
        [(3, {2, 3}), (3, {1, 3}), (3, {1, 2})],  # no two passes agree
    ],
)
def test_incomplete_actions_listing_never_seals_a_day(passes):
    service = Service(artifact(1), artifact(2), artifact(3))
    left = relist(service, *passes)
    report = service.sweep()
    assert report.errors and not service.downloads and not service.uploads
    assert not left


def test_expired_artifacts_still_in_the_total_do_not_stop_the_sweep(caplog):
    service = Service(artifact(1), artifact(2))
    left = relist(service, (5, {1, 2}), (4, {1, 2}))
    report = service.sweep()
    assert not report.errors and report.moved == 2 and not left
    assert [a["id"] for a in service.index()["artifacts"]] == [1, 2]
    assert "附件总数比列出来的多 2 个" in caplog.text


def test_row_skipped_while_paging_is_not_lost():
    service = Service(artifact(1), artifact(2))
    left = relist(service, (3, {1}), (3, {1, 2}), (3, {1, 2}))
    assert service.sweep().moved == 2 and not left
    assert [a["id"] for a in service.index()["artifacts"]] == [1, 2]
""",
)
p.write_text(t, encoding="utf-8")
