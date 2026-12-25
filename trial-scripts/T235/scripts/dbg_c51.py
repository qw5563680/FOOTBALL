import pytest
from test_t191_sfc_draws_collect import FULL, replay, seed_complete  # noqa: F401

import zucai.sfc_draws as draws


def test_dbg(replay, capsys):  # noqa: F811
    folder = seed_complete(replay)
    (folder / "settled.jsonl").write_text('{"issue_no":"26178","rows":[]}\n')
    replay.checks["26178"] = FULL.replace(b"1129", b"1130")
    out = []
    state = replay.run()
    out.append((0, state["last_run"]["reason"], state["last_run"]["check"], dict(state["check"])))
    for i in range(5):
        replay.sleep(25 * 3600)
        state = replay.run()
        out.append((i + 1, state["last_run"]["reason"], state["last_run"]["check"], {k: state["check"].get(k) for k in ("queue", "again", "status", "until", "incomplete")}))
    with capsys.disabled():
        for item in out:
            print(item)
