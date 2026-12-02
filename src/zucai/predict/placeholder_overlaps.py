"""Set aside opaque provider rows before running the original overlap guards."""

from collections import defaultdict, deque

import pandas as pd

from zucai.predict.base import reject_cross_source_overlaps

PLACEHOLDER_OVERLAP_EXCLUSIONS = "placeholder_overlap_exclusions"
_PLACEHOLDER_PREFIXES = ("apif:team:", "fdorg:team:")
_PROVIDER_SOURCES = ("apif", "fdorg")
_GUARDED_SOURCES = ("jc", "fd", *_PROVIDER_SOURCES)


def _score_reference(row):
    return dict(
        match_id=row.match_id,
        source=row.source,
        home_goals=row.home_goals,
        away_goals=row.away_goals,
    )


def placeholder_overlap_exclusions(frame):
    """Collect every comparison for each removable row in the guard's input."""
    if frame.source.nunique() < 2:
        return []
    providers = frame.loc[frame.source.isin(_PROVIDER_SOURCES)]
    if providers.empty:
        return []
    opaque = providers.home.astype(str).str.startswith(
        _PLACEHOLDER_PREFIXES
    ) | providers.away.astype(str).str.startswith(_PLACEHOLDER_PREFIXES)
    if not opaque.any():
        return []

    selected = frame.loc[
        frame.source.isin(_GUARDED_SOURCES) & frame.league.isin(providers.loc[opaque, "league"])
    ]
    window = pd.Timedelta(hours=3)
    recent = defaultdict(deque)
    overlapping = defaultdict(list)
    candidates = []
    for row in selected.sort_values(["kickoff_utc", "match_id"]).itertuples(index=False):
        teams = [
            str(name)
            for name in (row.home, row.away)
            if row.source in _PROVIDER_SOURCES and str(name).startswith(_PLACEHOLDER_PREFIXES)
        ]
        if teams:
            candidates.append((row, teams))
        group = recent[row.league]
        while group and group[0][0].kickoff_utc < row.kickoff_utc - window:
            group.popleft()
        for other, other_teams in group:
            if row.source == other.source or not (teams or other_teams):
                continue
            # With no apif row, only a fdorg row's own fdorg placeholder
            # triggers the original guard's placeholder branch.
            if "apif" not in (row.source, other.source) and not any(
                name.startswith("fdorg:team:") for name in (*teams, *other_teams)
            ):
                continue
            if teams:
                overlapping[row.match_id].append(_score_reference(other))
            if other_teams:
                overlapping[other.match_id].append(_score_reference(row))
        group.append((row, teams))

    return [
        dict(
            **_score_reference(row),
            league=row.league,
            kickoff_utc=row.kickoff_utc.isoformat(),
            placeholder_teams=teams,
            overlaps=overlapping[row.match_id],
        )
        for row, teams in candidates
        if row.match_id in overlapping
    ]


def screen_training_overlaps(frame):
    exclusions = placeholder_overlap_exclusions(frame)
    if exclusions:
        frame = frame.loc[~frame.match_id.isin(row["match_id"] for row in exclusions)].copy()
        frame.attrs[PLACEHOLDER_OVERLAP_EXCLUSIONS] = exclusions
    reject_cross_source_overlaps(frame)
    return frame
