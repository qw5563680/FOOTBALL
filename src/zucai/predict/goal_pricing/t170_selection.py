"""Owner-approved T170 choices, evaluated in order on the fixed selection window."""

from dataclasses import asdict, dataclass, replace
from itertools import product
from math import isfinite

from zucai.predict.goal_pricing.selection import TOLERANCE
from zucai.predict.goal_pricing.t164_selection import AXES

THRESHOLDS = (0.35, 0.25, 0.15)
DISCOUNTS = (0.7, 0.5, 0.3)
MODES = ("none", "a", "b", "ab")
_PLAYER_FIELDS = ("regularization", "player_shrinkage_matches", "player_half_life_days")
PLAYER_AXES = tuple((name, values) for name, values in AXES if name in _PLAYER_FIELDS)


@dataclass(frozen=True, slots=True)
class Choice:
    mode: str
    threshold: float
    discount: float
    player_parameters: tuple

    def receipt(self):
        return {
            **asdict(self),
            "player_parameters": dict(zip(_PLAYER_FIELDS, self.player_parameters, strict=True)),
        }


def tune_turnover(base_trial, score_candidates):
    """Freeze each choice before testing the next, reusing identical trials only."""
    base_player = tuple(base_trial[key] for key in _PLAYER_FIELDS)
    losses, rounds = {}, []

    def measure(stage, candidates):
        unseen = tuple(
            dict.fromkeys(candidate for candidate in candidates if candidate not in losses)
        )
        scores = tuple(score_candidates(unseen)) if unseen else ()
        if len(scores) != len(unseen) or any(not isfinite(score) for score in scores):
            raise ValueError("T170 选参须在相同且非空的比赛上得到有限损失")
        losses.update(zip(unseen, scores, strict=True))
        minimum = min(losses[candidate] for candidate in candidates)
        selected = next(
            candidate for candidate in candidates if losses[candidate] - minimum < TOLERANCE
        )
        rounds.append(
            {
                "stage": stage,
                "trials": [
                    {
                        "config": candidate.receipt(),
                        "log_loss": losses[candidate],
                        "selected": candidate == selected,
                    }
                    for candidate in candidates
                ],
            }
        )
        return selected

    discount_trial = measure(
        "threshold_discount",
        tuple(
            Choice("a", threshold, discount, base_player)
            for threshold, discount in product(THRESHOLDS, DISCOUNTS)
        ),
    )
    selected = measure("mode", tuple(replace(discount_trial, mode=mode) for mode in MODES))
    if base_trial["personnel_mode"] == "count" and selected.mode != "none":
        for name, values in PLAYER_AXES:
            if selected.mode == "a" and name != "player_half_life_days":
                continue
            index = _PLAYER_FIELDS.index(name)
            selected = measure(
                name,
                tuple(
                    replace(
                        selected,
                        player_parameters=(
                            *selected.player_parameters[:index],
                            value,
                            *selected.player_parameters[index + 1 :],
                        ),
                    )
                    for value in values
                ),
            )
    return selected, losses[selected], rounds
