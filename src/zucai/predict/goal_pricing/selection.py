"""The fixed T142 coordinate search on the selection window alone."""

import logging
import math
from dataclasses import asdict, replace

from zucai.predict.goal_pricing.model import LevelParameters, Parameters

LOG = logging.getLogger(__name__)
COORDINATES = (
    ("half_life_days", (90, 180, 270, 365, 540, 730)),
    ("mix", (0, 0.25, 0.5, 0.75)),
    ("shrink", (0.2, 0.3, 0.5)),
    ("season_discount", (1.0, 0.8, 0.6, 0.4)),
    ("coach_discount", (1.0, 0.7, 0.5, 0.3)),
)
TOLERANCE = 0.0005


def select_parameters(score_candidates, *, coordinates=COORDINATES):
    # The full version starts with its extra widths on. They go only when clearly worse.
    names = {name for name, _ in coordinates}
    start = current = LevelParameters() if "level_sd" in names else Parameters()
    trials = []
    for index, (name, values) in enumerate((*coordinates, coordinates[0]), start=1):
        LOG.info("T142 选参第 %d 轮 %s，比较 %d 个值", index, name, len(values))
        candidates = tuple(replace(current, **{name: value}) for value in values)
        losses = tuple(float(value) for value in score_candidates(candidates))
        if len(losses) != len(values) or any(not math.isfinite(value) for value in losses):
            raise ValueError("选参候选须在相同非空场次上都有有限损失")
        best = min(losses)
        winner = min(
            (
                position
                for position, loss in enumerate(losses)
                if (loss <= best + TOLERANCE if name == "national_sd" else loss - best < TOLERANCE)
            ),
            key=lambda position: (abs(values[position] - getattr(start, name)), losses[position]),
        )
        trials.extend(
            dict(
                round=index,
                coordinate=name,
                parameters=asdict(candidate),
                log_loss=loss,
                selected=position == winner,
            )
            for position, (candidate, loss) in enumerate(zip(candidates, losses, strict=True))
        )
        current = candidates[winner]
        LOG.info("T142 第 %d 轮完成，%s=%s", index, name, values[winner])
    return current, trials
