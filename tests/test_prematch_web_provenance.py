from zucai.prematch.inputs import _merge_games, team_features
from zucai.prematch.schema import CONTEXT, METRICS, SIDES, slots
from zucai.sources.apif_stats import instant


def test_only_new_recent_values_count_as_web_inputs_and_retain_source():
    cutoff = instant("2026-11-29T03:40:00+08:00")
    identity = dict(
        league="Cup", home="Tavernes", away="Valencia", kickoff_utc="2026-11-10T20:00:00Z"
    )
    archived = dict(**identity, match_id="local:1", goals=[0, 6], half=None, score_status="known")
    receipt = dict(
        url="https://example.org/results",
        quote="Tavernes 0-6 Valencia (HT 0-4)",
        published_utc="2026-11-13T22:55:00+00:00",
        captured_utc="2026-11-28T19:36:41+00:00",
    )
    found = dict(**identity, **receipt, goals=[0, 6], half=[0, 4], match_id="web:1")

    [game] = _merge_games([archived], [found], cutoff)
    assert game["score_web_evidence"] == receipt
    assert game["half_web_evidence"] == receipt
    game["statistics"] = {side: slots(METRICS) for side in SIDES}
    packet = dict(
        target=dict(home="Valencia", kickoff_utc="2026-11-29T13:00:00Z"),
        games={game["match_id"]: game},
        recent={"home": [game["match_id"]]},
        context={"home": slots(CONTEXT)},
    )
    features = team_features(packet, "home")
    assert features["for.goals"] == {"value": 6, "n": 1, "web_n": 0}
    assert features["for.half_goals"] == {"value": 4, "n": 1, "web_n": 1}
    assert features["kickoff_interval_days"]["web_n"] == 0
