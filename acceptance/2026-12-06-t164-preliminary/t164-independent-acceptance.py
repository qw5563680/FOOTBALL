"""Read-only T164 evidence checks. No model fitting and no provider access."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime
from math import comb, fsum, isclose, isfinite
from pathlib import Path

CODE = "23757e0d47c41f171bd199df0ca8021e2a5f91c9"
DATA = "a5e8d8bdfb42581cba960bd9bf2fa9bf008533dd"
VARIANTS = ("t164-a", "t164-b")
BUCKETS = {"had": 3, "crs": 31, "ttg": 8, "hafu": 9}
EPS = 1e-9
MARKET_KEYS = {"market", "odds", "price", "prices", "sp", "ev", "overround"}


def when(stamp):
    value = datetime.fromisoformat(stamp)
    assert value.tzinfo is not None
    return value


def check_close(left, right):
    assert isfinite(left) and isfinite(right) and isclose(left, right, abs_tol=EPS, rel_tol=0)


def outcome(home, away):
    return "h" if home > away else "a" if home < away else "d"


def market_free(value):
    if isinstance(value, dict):
        assert all(not (set(key.lower().split("_")) & MARKET_KEYS) for key in value)
        for item in value.values():
            market_free(item)
    elif isinstance(value, list):
        for item in value:
            market_free(item)


def derive(prediction):
    matrix = prediction["score_matrix"]
    n = len(matrix)
    assert n and all(len(row) == n for row in matrix)
    assert all(isfinite(p) and p >= 0 for row in matrix for p in row)
    check_close(fsum(fsum(row) for row in matrix), 1)
    check_close(fsum(home * fsum(row) for home, row in enumerate(matrix)),
                prediction["expected_home_goals"])
    check_close(
        fsum(away * fsum(row[away] for row in matrix) for away in range(n)),
        prediction["expected_away_goals"],
    )
    exact = {
        f"{home}:{away}"
        for home in range(6)
        for away in range(6)
        if home == away <= 3 or (home != away and min(home, away) <= 2)
    }
    recorded = prediction["probabilities"]
    buckets = {kind: dict.fromkeys(distribution, 0.0) if distribution else None
               for kind, distribution in recorded.items()}
    assert set(buckets) == set(BUCKETS)
    for kind, distribution in recorded.items():
        if distribution is not None:
            assert len(distribution) == BUCKETS[kind]
            check_close(fsum(distribution.values()), 1)
        else:
            assert kind == "hafu"
    share = (prediction["half_share"] or {}).get("share")
    splits = None
    if share is not None:
        assert 0 < share < 1 and buckets["hafu"] is not None
        splits = [[comb(g, k) * share**k * (1 - share)**(g - k) for k in range(g + 1)]
                  for g in range(n)]
    else:
        assert buckets["hafu"] is None
    other = dict(h="胜其他", d="平其他", a="负其他")
    for home, row in enumerate(matrix):
        for away, p in enumerate(row):
            result = outcome(home, away)
            detail = f"{home}:{away}"
            buckets["had"][result] += p
            buckets["crs"][detail if detail in exact else other[result]] += p
            buckets["ttg"][str(home + away) if home + away < 7 else "7+"] += p
            if splits is not None:
                for ht_home, home_weight in enumerate(splits[home]):
                    for ht_away, away_weight in enumerate(splits[away]):
                        key = outcome(ht_home, ht_away) + result
                        buckets["hafu"][key] += p * home_weight * away_weight
    for kind, distribution in buckets.items():
        if distribution is not None:
            for key, p in distribution.items():
                check_close(p, recorded[kind][key])


def inspect_inputs(prediction, cutoff, kickoff, coverage):
    data = prediction["t164_inputs"]
    assert set(data) == {"form", "motivation", "personnel"}
    limit = min(cutoff, kickoff)
    for side in ("home", "away"):
        windows = data["form"][side]["windows"]
        assert set(windows) <= {"6", "10", "15", "20"}
        for size, window in windows.items():
            assert 0 <= window["earned_count"] <= window["technical_count"] <= window["count"]
            assert window["count"] <= int(size)
            ids = window["technical_match_ids"]
            assert len(ids) == len(set(ids)) == window["technical_count"]
            coverage["window_technical"] += bool(ids)
        context = data["motivation"][side]
        assert {"next_match", "standings", "cup_status"} <= context.keys()
        next_game = context["next_match"]
        if next_game is not None:
            assert when(next_game["kickoff_utc"]) > kickoff
            coverage["next_game"] += 1
        roster = data["personnel"][side]
        assert isinstance(roster["lineup_official"], bool)
        for tag in ("lineup_evidence", "absence_evidence"):
            evidence = roster[tag] or {}
            for field in ("captured_utc", "available_utc"):
                if evidence.get(field) is not None:
                    assert when(evidence[field]) < limit
        lineup = roster["lineup_evidence"]
        if roster["lineup_official"]:
            assert lineup and len(set(lineup["player_ids"])) == 11
            assert 0 <= lineup["typical_matches"] <= 10
            coverage["official_xi"] += 1
        else:
            assert lineup is None
            assert roster["lineup_attack_delta"] is None and roster["lineup_defense_delta"] is None
        players = roster["absence_players"]
        if players is not None:
            assert len({person["player_id"] for person in players}) == len(players)
            coverage["verified_absence_sides"] += 1
        for term in ("attack", "defense"):
            expected = roster[f"absence_{term}"]
            if players is None or any(person[term] is None for person in players):
                assert expected is None
            else:
                check_close(expected, fsum(person[term] for person in players))


def check_smoke(path):
    row = json.loads(path.read_bytes())
    prediction = row["prediction"]
    coverage = Counter()
    derive(prediction)
    market_free(prediction)
    inspect_inputs(prediction, when(row["cutoff_utc"]), when(row["target"]["kickoff_utc"]), coverage)
    print(json.dumps(dict(match=row["target"]["match_id"], code=row["code"],
                         coverage=coverage, all_four_markets=all(prediction["probabilities"].values())),
                     ensure_ascii=False, sort_keys=True))


def check_final(path, log):
    import numpy as np

    manifest = json.loads((path / "manifest.json").read_bytes())
    selection_file = path / "selection.json"
    selection_bytes = selection_file.read_bytes()
    selection = json.loads(selection_bytes)
    parameters = json.loads((path / "goal_pricing_t164-pre.json").read_bytes())
    assert manifest["code_commit"] == CODE and manifest["data_commit"] == DATA
    assert manifest["historical_technical_clock"] == selection["historical_technical_clock"]
    assert hashlib.sha256(selection_bytes).hexdigest() == manifest["selection_sha256"]
    assert parameters["selection_sha256"] == manifest["selection_sha256"]
    assert parameters["selected_configuration"] == selection["candidates"][selection["primary"]]
    assert parameters["parameters"] == selection["parameters"]
    assert when(selection["selection_end_utc"]) == when(manifest["holdout_start_utc"])
    assert selection["scored_market"] == "crs"
    market_free(parameters)
    log_text = log.read_text()
    freeze_line = next(i for i, line in enumerate(log_text.splitlines())
                       if "选参已冻结" in line and manifest["selection_sha256"] in line)
    comparison_line = next(i for i, line in enumerate(log_text.splitlines())
                           if "对比累计" in line)
    assert freeze_line < comparison_line
    audit = manifest["audit"]
    assert audit["checked"] == len(audit["sample"]) == len(set(audit["sample"])) == 200
    assert not (audit["truncation_mismatches"] or audit["outcome_mismatches"])
    assert audit["used_after_cutoff"] == 0 and audit["conditional_schedule_safe"] is True
    ids, coverage = [], Counter()
    sampled = set(audit["sample"])
    with (path / "predictions.jsonl").open() as stream:
        for line in stream:
            row = json.loads(line)
            ids.append(row["match_id"])
            if row["match_id"] not in sampled:
                continue
            cutoff, kickoff = when(row["cutoff_utc"]), when(row["kickoff_utc"])
            for variant in VARIANTS:
                prediction = row["predictions"][variant]
                market_free(prediction)
                derive(prediction)
                inspect_inputs(prediction, cutoff, kickoff, coverage)
                coverage["complete_hafu"] += prediction["probabilities"]["hafu"] is not None
    assert len(ids) == len(set(ids)) >= 200
    indexes = np.random.default_rng(164).choice(len(ids), size=200, replace=False)
    assert [ids[i] for i in sorted(indexes)] == audit["sample"]
    print(json.dumps(dict(code=CODE, selection_sha256=manifest["selection_sha256"],
                         regularity_rows=len(ids), seed_164_distinct_checks=200,
                         derived_candidate_predictions=400, coverage=coverage),
                     ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("input", type=Path)
    cli.add_argument("--log", type=Path)
    args = cli.parse_args()
    if args.log:
        check_final(args.input, args.log)
    else:
        check_smoke(args.input)
