"""Choosing the training rows must not copy every stored link once per match or per team."""

from itertools import permutations

import pandas as pd
import pytest

from zucai.predict.dixon_coles import DixonColes
from zucai.predict.pooled import select_training_history

CUTOFF = pd.Timestamp("2026-12-01T00:00:00Z")


class Links(list):
    """Stands in for the stored links and counts how often pandas copies them."""

    copies = 0

    def __deepcopy__(self, memo):
        Links.copies += 1
        return self


def _season(matches):
    rows, links = [], []
    for number in range(matches):
        kickoff = CUTOFF - pd.Timedelta(days=2 * matches + 10 - 2 * number)
        game = dict(
            league="芬超",
            home=f"主{number}",
            away=f"客{number}",
            kickoff_utc=kickoff,
            available_utc=kickoff + pd.Timedelta(hours=3),
            available_source="captured",
            home_goals=1,
            away_goals=0,
            provider_identity_verified=True,
        )
        keys = [f"{source}:{number}" for source in ("jc", "fd", "apif", "fdorg")]
        pairs = zip(keys, (keys[1], None, None, None), strict=True)
        for offset, (key, counterpart) in enumerate(pairs):
            row = dict(match_id=key, source=key.split(":")[0], counterpart_id=counterpart)
            # Unique times keep pandas' datetime cache out of both copy counts.
            row["identity_verified_utc"] = kickoff + pd.Timedelta(minutes=60 + offset)
            rows.append(game | row)
        seen = (kickoff + pd.Timedelta(hours=4)).isoformat()
        links += [(keys[2], keys[1], seen), (keys[3], keys[2], seen), (keys[0], keys[1])]
    frame = pd.DataFrame(rows)
    frame.attrs.update(linked_source_selection=True, verified_result_links=Links(links))
    return frame


def test_the_links_are_not_copied_once_per_match():
    counts = []
    for matches in (5, 40):
        frame = _season(matches)
        Links.copies = 0
        selected = select_training_history(frame, CUTOFF)
        counts.append(Links.copies)
        assert selected.match_id.tolist() == [f"jc:{number}" for number in range(matches)]
    assert counts[0] == counts[1]


def test_the_links_are_not_copied_once_per_team_of_a_pooled_fit():
    counts = []
    for teams in (6, 12):
        rows = []
        for number, (home, away) in enumerate(permutations([f"队{i:02}" for i in range(teams)], 2)):
            kickoff = CUTOFF - pd.Timedelta(days=3 + number % 90)
            game = dict(match_id=f"jc:{number}", source="jc", league=("英超", "欧冠")[number % 2])
            game |= dict(home=home, away=away, kickoff_utc=kickoff, home_goals=number * 7 % 4)
            game |= dict(available_utc=kickoff + pd.Timedelta(hours=3), away_goals=number * 5 % 3)
            rows.append(game)
        frame = pd.DataFrame(rows).sample(frac=1, random_state=1)
        frame.attrs["verified_result_links"] = Links()
        Links.copies = 0
        model = DixonColes(pooled=True).fit(frame, as_of=CUTOFF)
        counts.append(Links.copies)
        leagues = model.team_training_leagues
        # The stored model keeps teams and leagues in order, so its bytes stay the same.
        assert list(leagues) == sorted(model.teams)
        assert {tuple(row) for row in leagues.values()} == {("欧冠", "英超")}
        assert {type(count) for row in leagues.values() for count in row.values()} == {int}
        for team, totals in leagues.items():
            for league, count in totals.items():
                assert count == sum(
                    row["league"] == league and team in (row["home"], row["away"]) for row in rows
                )
    assert counts[0] == counts[1]


def _pick(*sources, **changes):
    """One match as told by the given sources, with goals changed per source."""
    frame = _season(1)
    frame = frame.loc[frame.source.isin(sources)].copy()
    frame["counterpart_id"] = None
    links, known = frame.attrs["verified_result_links"], set(frame.match_id)
    frame.attrs["verified_result_links"] = [edge for edge in links if set(edge[:2]) <= known]
    for source, away_goals in changes.items():
        frame.loc[frame.source.eq(source), "away_goals"] = away_goals
    return frame


@pytest.mark.parametrize("anchor_first", [False, True])
def test_an_anchor_without_a_result_adds_no_authority_on_either_side(anchor_first):
    frame = _pick("jc", "fd")
    edges = [("fd:0", "apif:anchor"), ("jc:0", "apif:anchor")]
    frame.attrs["verified_result_links"] = [edge[::-1] if anchor_first else edge for edge in edges]
    with pytest.raises(ValueError, match="重复|重叠"):
        select_training_history(frame, CUTOFF)


def test_scores_that_differ_only_for_the_away_side_are_withheld():
    selected = select_training_history(_pick("apif", "fdorg", apif=2), CUTOFF)
    assert selected.empty
    assert selected.attrs["unresolved_score_conflict_rows"] == ["apif:0", "fdorg:0"]


def test_the_legacy_policy_keeps_its_representative_despite_two_scores():
    frame = _pick("apif", "fdorg", apif=2)
    frame.attrs["legacy_source_policy"] = True
    assert select_training_history(frame, CUTOFF).match_id.tolist() == ["fdorg:0"]
