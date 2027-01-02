"""Predeclared T164 selection using only the approved earlier fixture window."""

from dataclasses import asdict, replace
from datetime import UTC, datetime
from math import isfinite

from zucai.predict.base import utc
from zucai.predict.goal_pricing.replay import HOLDOUT_START as _HOLDOUT_START
from zucai.predict.goal_pricing.replay import SELECTION_START as _SELECTION_START
from zucai.predict.goal_pricing.selection import COORDINATES, TOLERANCE
from zucai.predict.goal_pricing.version_parameters import EXTRAS, OWNER_PERSONNEL_MODE

SELECTION_START = datetime.fromisoformat(_SELECTION_START).astimezone(UTC)
HOLDOUT_START = datetime.fromisoformat(_HOLDOUT_START).astimezone(UTC)
FRESH_START = datetime(2026, 12, 5, tzinfo=UTC)
VARIANTS = ("t164-a", "t164-b")
FULL_BASE_COORDINATES = (
    ("half_life_days", (*COORDINATES[0][1], 1095, 1460)),
    *COORDINATES[1:],
    ("level_sd", (0.0, 0.15, 0.3, 0.5, 0.9)),
    ("home_sd", (0.0, 0.05, 0.1, 0.2)),
    ("open_sd", (0.0, 0.05, 0.1, 0.15)),
    ("national_sd", (0.0, 0.4, 0.6, 0.8)),
    ("extra_nations", (True, False)),
    ("extra_clubs", (True, False)),
)

# Each coordinate is evaluated on the same selection matches and frozen once.
# The owner fixes the mode before form, motivation and player tuning begin.
AXES = (
    # First, so that every later choice is made at the width it will be used with.
    ("widen", (True, False)),
    ("form_mode", ("goals", "earned", "both")),
    ("shrinkage", (10, 6, 3)),
    ("opponent_adjusted", (False, True)),
    ("motivation", (0, 1, 2, 3)),
    ("personnel_mode", (OWNER_PERSONNEL_MODE,)),
    ("regularization", (10, 3, 1)),
    ("player_shrinkage_matches", (5, 10, 3)),
    ("player_half_life_days", (180, 90, 365)),
    # Start with draw corrections enabled. Keep them when the losses are tied.
    ("draws", (True, False)),
)
# The owner asked for these inputs, so every trial starts with all of them. Each is then
# taken out alone, and at last all together. An input stays unless that is clearly better.
# The minutes of missing men sit that last round out: no roster in the selection window was
# captured before kickoff, so what the others cost must not take these along.
# The referee has no round at all. The owner decided that he stays in, whatever he gains.
EXTRA_AXES = (
    *(("extras", (item,)) for item in EXTRAS if item != "referee"),
    ("extras", tuple(item for item in EXTRAS if item not in ("absent_minutes", "referee"))),
)


def assert_window(rows, start, end):
    ids = set()
    for row in rows:
        name, kickoff = row["match_id"], utc(row["kickoff_utc"])
        if name in ids or not utc(start) <= kickoff < utc(end):
            raise ValueError("回放窗口的比赛重复或超出固定日期范围")
        ids.add(name)


def canonical_sections(rows, end):
    windows = {"selection": [], "holdout": [], "fresh": []}
    for row in rows:
        kickoff = utc(row["kickoff_utc"])
        if not utc(SELECTION_START) <= kickoff < utc(end):
            continue
        key = (
            "selection"
            if kickoff < utc(HOLDOUT_START)
            else "holdout"
            if kickoff < utc(FRESH_START)
            else "fresh"
        )
        windows[key].append(row)
    return windows


def trial_values(trial):
    """What files say about a trial. Those frozen before T263 never mention extras."""
    values = asdict(trial)
    if extras := values.pop("extras", ()):
        values["extras"] = list(extras)
    return values


def _options(trial, coordinate, options):
    if coordinate != "extras":
        return tuple(replace(trial, **{coordinate: value}) for value in options)
    kept = tuple(item for item in trial.extras if item not in options)
    return tuple(dict.fromkeys((trial, replace(trial, extras=kept))))


def tune_trials(trial_type, score_candidates, *, axes=AXES):
    """Return both frozen configurations, exact scores, and the rounds examined."""
    losses, rounds = {}, []
    starts = {field: EXTRAS if field == "extras" else options[0] for field, options in axes}
    current = {
        name: trial_type(variant=name, use_absence_counts=False, **starts) for name in VARIANTS
    }
    for coordinate, options in axes:
        groups = {name: _options(trial, coordinate, options) for name, trial in current.items()}
        unseen = tuple(
            candidate for group in groups.values() for candidate in group if candidate not in losses
        )
        if unseen:
            measured = tuple(score_candidates(unseen))
            if len(measured) != len(unseen) or any(not isfinite(value) for value in measured):
                raise ValueError("T164 选参须在共同的非空比赛上得到有限损失")
            losses.update(zip(unseen, measured, strict=True))
        for name, group in groups.items():
            best = min(losses[t] for t in group)
            winner = next(t for t in group if losses[t] - best < TOLERANCE)
            rounds.append(
                dict(
                    candidate=name,
                    coordinate=coordinate,
                    trials=[
                        dict(config=trial_values(t), log_loss=losses[t], selected=t == winner)
                        for t in group
                    ],
                )
            )
            current[name] = winner
    return current, losses, rounds


def choose_candidate(selected, losses):
    a, b = VARIANTS
    return a if losses[selected[a]] - losses[selected[b]] < TOLERANCE else b


def selection_edges(parameters):
    fields = {
        "half_life_days",
        "coach_discount",
        "season_discount",
        "level_sd",
        "home_sd",
        "open_sd",
        "national_sd",
    }
    edges = []
    for field, candidates in FULL_BASE_COORDINATES:
        # A width of zero means switched off. The comparison table shows that case.
        used = [value for value in candidates if value]
        value = getattr(parameters, field)
        if field in fields and value in (min(used), max(used)):
            edges.append(dict(parameter=field, value=value))
    return edges
