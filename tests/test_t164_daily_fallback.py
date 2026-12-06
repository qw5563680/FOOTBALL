from pathlib import Path

import pytest

from zucai import cloud_predict
from zucai.formal_model import FormalModel


@pytest.mark.parametrize("failures", [0, 1, 2])
def test_fallback_order_respects_one_formal_budget(tmp_path, monkeypatch, failures):
    # This unit test explicitly exercises the offline timeout override.
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    selected = FormalModel("goal-pricing", "t164-pre", previous_version="t148-v1")
    monkeypatch.setattr(cloud_predict, "load_formal_model", lambda **kw: selected)
    monkeypatch.setattr(cloud_predict, "perf_counter", lambda: 100.0)
    monkeypatch.setattr(cloud_predict, "_now", lambda: "frozen-cutoff")
    attempts = []

    def calculate(archive, params, run_id, *, formal, **kwargs):
        attempts.append((formal.version or formal.name, kwargs))
        if len(attempts) <= failures:
            raise cloud_predict._FormalGoalFailed(
                "goal_pricing_failed", database_sha="frozen-db", feed_sha="frozen-feed"
            )
        return dict(
            formal.fields(), **{k: v for k, v in kwargs.items() if k.startswith("fallback")}
        )

    monkeypatch.setattr(cloud_predict, "_run_formal", calculate)
    result = cloud_predict.run(
        tmp_path,
        Path("params"),
        "offline",
        feed_commit="a" * 40,
        formal_timeout=60,
    )
    assert [version for version, _ in attempts] == ["t164-pre", "t148-v1", "dixon-coles"][
        : failures + 1
    ]
    assert attempts[0][1]["formal_deadline"] == 130
    if failures:
        assert attempts[1][1]["formal_deadline"] == 160
        assert attempts[1][1]["frozen_database_sha"] == "frozen-db"
        assert attempts[1][1]["expected_feed_sha"] == "frozen-feed"
    assert result["formal_model_version"] == (
        "t164-pre" if failures == 0 else "t148-v1" if failures == 1 else None
    )


@pytest.mark.parametrize("override", ["formal_timeout", "technical_cache"])
def test_actions_rejects_offline_execution_overrides(tmp_path, monkeypatch, override):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(
        cloud_predict, "load_formal_model", lambda **kw: FormalModel("goal-pricing", "t148-v1")
    )
    monkeypatch.setattr(
        cloud_predict, "_run_formal", lambda *a, **k: pytest.fail("production override accepted")
    )
    value = 60 if override == "formal_timeout" else tmp_path / "cache"
    with pytest.raises(ValueError, match="仅用于离线演练"):
        cloud_predict.run(tmp_path, Path("params"), "ci-protection", **{override: value})


def test_invalid_new_configuration_tries_previous_before_dixon(tmp_path, monkeypatch):
    selected = FormalModel("goal-pricing", "unknown", "goal_pricing_parameters_invalid", "t148-v1")
    monkeypatch.setattr(cloud_predict, "load_formal_model", lambda **kw: selected)
    calls = []

    def calculate(*args, formal, **kwargs):
        calls.append(formal.version)
        return kwargs

    monkeypatch.setattr(cloud_predict, "_run_formal", calculate)
    result = cloud_predict.run(tmp_path, None, "offline", feed_commit="a" * 40)
    assert calls == ["t148-v1"]
    assert result["fallback_reason"] == "goal_pricing_parameters_invalid"


def test_fallback_daily_explains_previous_without_showing_second_model():
    from zucai.digest_views import formal_fallback_lines

    text = "".join(
        formal_fallback_lines(
            dict(
                formal_model="goal-pricing",
                formal_model_version="t148-v1",
                previous_model_version="t148-v1",
                formal_fallback_reason="goal_pricing_failed",
            )
        )
    )
    assert "由上一任 t148-v1 顶班" in text
