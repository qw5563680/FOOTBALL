"""A connection left idle by a long save is replaced, so the next page is not lost."""

from types import SimpleNamespace

import pytest
import requests

from test_api_football import ROOT, source, transport
from zucai.cloud_catalogue_backfill import RequestBudget, _Session
from zucai.sources import api_football
from zucai.sources.base import RawStore
from zucai.stats_client import StatsClient


@pytest.fixture
def line(monkeypatch):
    """A session that records what happens on it, and a clock moved by hand."""
    session = transport(monkeypatch, [(ROOT / "synthetic_season.json").read_bytes()] * 3)
    session.hooks, clock, order, get = {}, [1000.0], [], session.get
    monkeypatch.setattr(api_football, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(session, "close", lambda: order.append("close"))

    def send(url, **kwargs):
        order.append("get")
        clock[0] += 3
        return get(url, **kwargs)

    monkeypatch.setattr(session, "get", send)
    return SimpleNamespace(session=session, clock=clock, order=order)


def test_idle_connection_is_replaced_before_the_next_request(line, tmp_path):
    budget = RequestBudget(3)
    client = source(tmp_path, session=_Session(line.session, budget), min_interval=0)
    for wait in (0, 60, 61):
        line.clock[0] += wait
        client.fetch_raw(league_id=98, season=2024)
    assert budget.used == 3
    assert line.order == ["get", "get", "close", "get"]


def test_a_failed_request_counts_as_the_last_use(line, tmp_path, monkeypatch):
    def fail(url, **kwargs):
        line.clock[0] += 30
        raise requests.ConnectionError("dropped")

    client = source(tmp_path, session=line.session, min_interval=0)
    client.fetch_raw(league_id=98, season=2024)
    line.clock[0] += 40
    with monkeypatch.context() as patch:
        patch.setattr(line.session, "get", fail)
        with pytest.raises(ValueError, match="已计入本地配额"):
            client.fetch_raw(league_id=98, season=2024)
    line.clock[0] += 5
    client.fetch_raw(league_id=98, season=2024)
    assert client.request_count == 3 and line.order == ["get", "get"]


def test_the_technical_collector_follows_the_same_rule(line, tmp_path, caplog):
    client = StatsClient(
        store=RawStore(tmp_path / "raw"),
        quota_path=tmp_path / "state/quota.json",
        session=line.session,
        sleep=lambda seconds: None,
    )
    with caplog.at_level("INFO", logger=api_football.__name__):
        for wait in (0, 30, 500):
            line.clock[0] += wait
            client.fetch_raw(league_id=98, season=2024)
    assert line.order == ["get", "get", "close", "get"]
    assert caplog.messages == ["接口连接闲置 500 秒，换新连接"]
