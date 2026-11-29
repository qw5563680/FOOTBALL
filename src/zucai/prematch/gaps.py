"""Identify missing observations which can supply an already trained historical feature."""

from collections import defaultdict

from zucai.prematch.schema import METRICS, RATE_COMPONENTS, SIDES
from zucai.sources.apif_stats import instant

_COMPONENTS = {key: (num, den) for key, num, den in RATE_COMPONENTS}


def _missing_cells(game, team, feature, archive_only):
    _, field = feature.split("/", maxsplit=1)
    parts = field.split(".", maxsplit=2)
    if len(parts) < 2 or parts[0] not in {"for", "against"}:
        return []
    direction, kind = parts[:2]
    if kind in {"goals", "half_goals"}:
        key = "goals" if kind == "goals" else "half"
        conflict = (
            game["score_status"] == "conflict" or game.get("score_conflict")
            if key == "goals"
            else game.get("half_conflict")
        )
        source = (game.get("archived") or {}) if archive_only else game
        return [{"key": key, "side": "match"}] if source.get(key) is None and not conflict else []
    if len(parts) != 3:
        return []
    provider = parts[2]
    measured = "home" if (game["home"] == team) == (direction == "for") else "away"
    opposite = "away" if measured == "home" else "home"
    statistics = game["statistics_archived"] if archive_only else game["statistics"]
    cells = []
    for key in _COMPONENTS.get(kind, (kind.removesuffix("_mean_reported_pct"),)):
        if key not in METRICS:
            return []
        value = statistics[measured][key]
        if value is not None:
            if value["provider"] != provider:
                return []
            continue
        # _add_web requires compatible server-side measurements for a pair.
        partner = statistics[opposite][key]
        if partner is not None and partner["provider"] != provider:
            return []
        cells.append(dict(key=key, side=measured, provider=provider))
    return cells


def candidate_gaps(packet, trained, *, archive_only=False):
    features = sorted(trained)
    for side in SIDES:
        team = packet["target"][side]
        for match_id in packet["recent"][side]:
            game = packet["games"][match_id]
            if game["score_status"] == "ambiguous_kickoff":
                continue
            for feature in features:
                if cells := _missing_cells(game, team, feature, archive_only):
                    yield dict(
                        team=team, match_id=match_id, field=feature, cells=cells, reason="库值缺失"
                    )


def history_search_plan(packet, trained, *, archive_only=False):
    """Group both teams' model features into one request per distinct history fixture."""
    if any(len(packet["recent"][side]) < 10 for side in SIDES):
        return {}
    grouped = defaultdict(dict)
    for gap in candidate_gaps(packet, trained, archive_only=archive_only):
        for cell in gap["cells"]:
            key = (cell["key"], cell["side"], cell.get("provider", ""))
            grouped[gap["match_id"]][key] = cell
    ranked = sorted(
        grouped,
        key=lambda mid: (len(grouped[mid]), instant(packet["games"][mid]["kickoff_utc"]), mid),
        reverse=True,
    )
    return {mid: [grouped[mid][key] for key in sorted(grouped[mid])] for mid in ranked}
