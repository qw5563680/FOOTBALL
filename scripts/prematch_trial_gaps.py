"""Decide whether a paid trial can add a historical input used by the frozen model."""

import argparse
import json
from pathlib import Path

from zucai.prematch.gaps import candidate_gaps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("match_id")
    args = parser.parse_args()
    batch = json.loads((args.baseline / "forecast.json").read_bytes())
    (row,) = batch["predictions"]
    if (
        batch["provider_requests"]
        or batch.get("api_football_requests", 0)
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
    if min(len(packet["recent"][side]) for side in ("home", "away")) < 10:
        raise SystemExit(
            f"两队须各有十场同联赛已完赛记录，实际 {row['history_counts']}，免费预检结束"
        )
    if not gaps:
        raise SystemExit("本场未找到可补的已训练历史指标，预检结束")
    print(
        f"同联赛归档场数 {row['history_counts']}，找到可补的已训练指标，详情见 eligible-gaps.json"
    )


if __name__ == "__main__":
    main()
