from zucai.prematch.gaps import candidate_gaps, history_search_plan
from zucai.prematch.schema import METRICS, SIDES, cell, slots


def test_paid_trial_groups_only_trainable_cells_and_requires_both_complete_windows():
    games = {}
    for index in range(10):
        stats = {s: slots(METRICS) for s in SIDES}
        stats["home"]["shots"] = cell(0, "apif") if index != 2 else None
        stats["away"]["shots"] = None if index in (0, 2) else cell(0, "apif")
        stats["home"]["corners"] = cell(1, "other")
        games[str(index)] = dict(
            home="A",
            away="B",
            kickoff_utc=f"2026-10-{index + 1:02}T12:00:00Z",
            statistics=stats,
            score_status="known",
            goals=[1, 0],
            half=[0, 0],
        )
    packet = dict(
        target=dict(home="A", away="B"), games=games, recent={side: list(games) for side in SIDES}
    )
    trained = [
        "team/for.shots.apif",
        "opponent/against.shots.apif",
        "team/for.corners.apif",
        "team/for.goals",
        "team/context.suspended_n",
    ]
    plan = history_search_plan(packet, trained)
    assert list(plan) == ["2", "0"]
    assert plan["2"] == [{"key": "shots", "side": s, "provider": "apif"} for s in ("away", "home")]
    assert plan["0"] == [{"key": "shots", "side": "away", "provider": "apif"}]
    packet["recent"]["away"].pop()
    assert list(candidate_gaps(packet, trained))
    assert history_search_plan(packet, trained) == {}
