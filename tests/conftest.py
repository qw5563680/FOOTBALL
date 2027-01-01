import os
from pathlib import Path
from unittest import mock

import pytest
import responses


@pytest.fixture(autouse=True, scope="session")
def forbid_live_http():
    """An unregistered requests call must fail even outside a test's local mock."""
    with responses.RequestsMock():
        yield


@pytest.fixture(autouse=True)
def own_environment():
    """The cloud commands point ZUCAI_DB at their own database and leave it so; the next
    test must not read that file."""
    with mock.patch.dict(os.environ):
        yield


@pytest.fixture(autouse=True, scope="session")
def old_model_pointer(tmp_path_factory):
    """Tests written for the old model must not change with the committed formal-model
    pointer; a test about the pointer itself passes the file it means explicitly."""
    import json

    import zucai.formal_model as formal_model

    pointer = tmp_path_factory.mktemp("formal-model") / "formal_model.json"
    pointer.write_text(
        json.dumps(
            {
                "formal": formal_model.DIXON_COLES,
                "version": None,
                "changed_on": "2026-12-04",
                "reason": "测试固定使用旧模型指针",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(formal_model, "FORMAL_MODEL_PATH", pointer)
        yield


@pytest.fixture
def sfc_fixture_clock(monkeypatch):
    """Judge the lottery period sequence at the time the archived sample pages were
    current (period 26156 closed on 2026-11-02), not at the real clock."""
    from datetime import UTC, datetime

    import zucai.sources.sfc as sfc

    monkeypatch.setattr(sfc, "fetch_official_notices", lambda: [])
    monkeypatch.setattr(
        sfc, "_sequence_time", lambda meta: datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "committed_team_aliases: verify the repository's actual team approvals"
    )


@pytest.fixture(scope="session")
def alias_tables():
    root = Path(__file__).resolve().parents[1] / "data"
    tables = {
        root / "team_aliases" / name: root / "fixtures/t208" / name
        for name in ("api_football.json", "football_data_co_uk.json", "football_data_org.json")
    }
    # The approved first teams are a live list as well; the samples start without any.
    first = "t237-first-team-approvals.json"
    tables[root / "identity_reviews" / first] = root / "fixtures/t208" / first
    before = {path: path.read_bytes() for path in tables}
    yield tables
    assert {path: path.read_bytes() for path in tables} == before


@pytest.fixture(autouse=True)
def frozen_team_aliases(request, alias_tables, monkeypatch):
    """Pin only the default reads of the live tables, including paths bound at import time.

    Cloud entry points have no aliases_path parameter. Leave custom paths and
    approval checks alone. Keep verifying the actual files for accidental writes.
    """
    if request.node.get_closest_marker("committed_team_aliases"):
        return
    original = Path.open

    def read_fixture(path, mode="r", *args, **kwargs):
        if mode in ("r", "rt", "rb"):
            path = alias_tables.get(path, path)
        return original(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", read_fixture)


@pytest.fixture
def without_halves(monkeypatch):
    """Keep exact pre-T75-2 request and publication assertions with the new phase off."""
    from zucai import stats_halves

    monkeypatch.setattr(stats_halves, "COLLECT_HALVES", False)


@pytest.fixture(autouse=True)
def sample_world_season_pages(request, monkeypatch):
    """Keep each synthetic catalogue paired with its own list of World pages."""
    sample = getattr(request.module, "SAMPLE", None)
    if isinstance(sample, Path) and (sample / "world_season_pages.json").is_file():
        from zucai import cloud_season_pages_probe

        monkeypatch.setattr(
            cloud_season_pages_probe, "WORLD_PAGES", sample / "world_season_pages.json"
        )
