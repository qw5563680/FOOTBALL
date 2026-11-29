"""Decide whether a paid trial can add a historical input used by the frozen model."""

import argparse
import json
from pathlib import Path

from zucai.prematch.schema import METRICS, RATE_COMPONENTS, SIDES


def candidate_gaps(packet, trained):
    components = {key: (num, den) for key, num, den in RATE_COMPONENTS}
    for side in SIDES:
        recent = packet["recent"][side]
        team = packet["target"][side]
        for feature in sorted(trained):
            _, field = feature.split("/", maxsplit=1)
            parts = field.split(".", maxsplit=2)
            if len(parts) < 2 or parts[0] not in {"for", "against"}:
                continue
            direction, kind = parts[:2]
            if len(recent) < 10:
                yield dict(team=team, field=feature, reason="同联赛已完赛场次不足十场")
            for match_id in recent:
                game = packet["games"][match_id]
                if kind in {"goals", "half_goals"}:
                    missing = game["goals" if kind == "goals" else "half"] is None
                elif len(parts) == 3:
                    measured = "home" if (game["home"] == team) == (direction == "for") else "away"
                    stats = game["statistics"][measured]
                    keys = components.get(kind, (kind.removesuffix("_mean_reported_pct"),))
                    missing = (
                        all(key in METRICS for key in keys)
                        and any(stats.get(key) is None for key in keys)
                        and all(
                            not stats.get(key) or stats[key]["provider"] == parts[2] for key in keys
                        )
                    )
                else:
                    missing = False
                if missing:
                    yield dict(team=team, match_id=match_id, field=feature, reason="库值缺失")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("match_id")
    args = parser.parse_args()
    batch = json.loads((args.baseline / "forecast.json").read_bytes())
    (row,) = batch["predictions"]
    if (
        batch["provider_requests"]
        or batch["mode"] != "historical_replay"
        or row["match_id"] != args.match_id
    ):
        raise SystemExit("免费预检的场次或模式不符")
    if row["status"] != "predicted" and row.get("reason") != "no_fitted_features_for_target":
        raise SystemExit(f"本场基础资料或模型不可用，预检结束：{row.get('reason')}")
    (training,) = args.baseline.glob("training-*.json")
    fit = json.loads(training.read_bytes())["model"]
    packet = json.loads((args.baseline / row["input_file"]).read_bytes())
    gaps = list(candidate_gaps(packet, fit["features"])) if fit else []
    (args.baseline / "eligible-gaps.json").write_text(
        json.dumps(gaps, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if not gaps:
        raise SystemExit("本场未找到可补的已训练历史指标，预检结束")
    print(
        f"同联赛归档场数 {row['history_counts']}，找到可补的已训练指标，详情见 eligible-gaps.json"
    )


if __name__ == "__main__":
    main()
