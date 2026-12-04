import pytest
import responses


@pytest.fixture(autouse=True, scope="session")
def forbid_live_http():
    """An unregistered requests call must fail even outside a test's local mock."""
    with responses.RequestsMock():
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
