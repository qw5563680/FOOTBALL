import math

import pytest

from zucai.predict.experiments.parallel import SOT_LEAGUES
from zucai.predict.experiments.shots_evaluate import evaluate_shots


def rows_for(match_id, league, season, kickoff, probability, *, has_sot=True):
    baseline = [0.5, 0.25, 0.25]
    candidate = [probability, (1 - probability) / 2, (1 - probability) / 2]
    return [
        {
            "match_id": match_id,
            "league": league,
            "season": season,
            "kickoff_utc": kickoff,
            "actual": 0,
            "baseline": baseline,
            "candidate": candidate,
            "has_sot": has_sot,
            "policy": policy,
            "reason": None,
        }
        for policy in ("conservative", "three_hours")
    ]


def test_log_loss_differences_and_shot_coverage_use_the_same_matches():
    rows = (
        rows_for("fd:1", "英超", "2324", "2023-08-05T15:00:00Z", 0.6)
        + rows_for("fd:2", "英超", "2425", "2024-08-10T15:00:00Z", 0.7, has_sot=False)
        + rows_for("fd:3", "西甲", "2324", "2023-08-12T15:00:00Z", 0.4)
    )
    summary = evaluate_shots(rows, leagues=("英超", "西甲"))
    conservative = summary["policies"]["conservative"]
    delta = [math.log(0.5 / probability) for probability in (0.6, 0.7, 0.4)]
    assert conservative["overall"]["paired"]["n"] == 3
    assert conservative["overall"]["paired"]["log_loss"]["difference"] == pytest.approx(
        sum(delta) / 3
    )
    assert conservative["by_season"]["2324"]["paired"]["log_loss"]["difference"] == pytest.approx(
        (delta[0] + delta[2]) / 2
    )
    england = conservative["by_league"]["英超"]
    assert england["paired"]["log_loss"]["difference"] == pytest.approx(sum(delta[:2]) / 2)
    assert england["shot_coverage"] == {"matches": 1, "total": 2, "share": 0.5}
    assert england["models"]["candidate"]["top_accuracy"] == 1
    assert england["paired"]["replicates"] == 2000
    assert england["paired"]["seed"] == 3301
    assert summary == evaluate_shots(list(reversed(rows)), leagues=("英超", "西甲"))
    assert summary["gate"]["status"] == "insufficient_evidence"


def full_sample(*, holdout=0.65, research=0.65, harm_league=None):
    rows = []
    for season in ("2324", "2425", "2526"):
        year = 2000 + int(season[:2])
        for league in SOT_LEAGUES:
            value = 0.4 if league == harm_league else (research if season == "2526" else holdout)
            for day in (3, 12):
                rows.extend(
                    rows_for(
                        f"{season}-{league}-{day}",
                        league,
                        season,
                        f"{year}-08-{day:02d}T15:00:00Z",
                        value,
                    )
                )
    return rows


def test_gate_uses_unseen_seasons_for_improvement_and_each_league_for_harm():
    assert (
        evaluate_shots(full_sample(), leagues=SOT_LEAGUES, full_span=True)["gate"]["status"]
        == "pass"
    )
    assert (
        evaluate_shots(full_sample(), leagues=SOT_LEAGUES)["gate"]["status"]
        == "insufficient_evidence"
    )
    # The research season alone cannot make the candidate meet the adoption gate.
    rows = full_sample(holdout=0.5, research=0.95)
    for row in rows:
        if row["policy"] == "three_hours":
            row["candidate"] = [0.8, 0.1, 0.1]
    assert evaluate_shots(rows, leagues=SOT_LEAGUES, full_span=True)["gate"]["status"] == "fail"

    summary = evaluate_shots(full_sample(harm_league="葡超"), leagues=SOT_LEAGUES, full_span=True)
    assert summary["gate"]["holdout"]["log_loss"]["interval"][1] < 0
    assert summary["gate"]["harmed_leagues"] == ["葡超"]
    assert summary["gate"]["status"] == "fail"


def test_a_skipped_fixture_stays_in_coverage_and_is_excluded_from_paired_losses():
    rows = full_sample()
    rows[0].update(candidate=None, reason="insufficient_training")
    summary = evaluate_shots(rows, leagues=SOT_LEAGUES, full_span=True)
    all_matches = summary["policies"]["conservative"]["overall"]
    assert all_matches["paired"]["n"] == all_matches["shot_coverage"]["total"] - 1
    assert all_matches["excluded"] == {"insufficient_training": 1}
    assert summary["gate"]["status"] == "pass"
    for row in rows:
        if row["league"] == "英超" and row["season"] == "2324":
            row.update(candidate=None, reason="insufficient_training")
    assert evaluate_shots(rows, leagues=SOT_LEAGUES, full_span=True)["gate"]["status"] == (
        "insufficient_evidence"
    )


def test_comparisons_require_unique_ids_and_same_fixture_labels():
    rows = full_sample()
    with pytest.raises(ValueError, match="重复"):
        evaluate_shots([rows[0], *rows], leagues=SOT_LEAGUES)
    rows[1]["actual"] = 1
    with pytest.raises(ValueError, match="同一场比赛"):
        evaluate_shots(rows, leagues=SOT_LEAGUES)
