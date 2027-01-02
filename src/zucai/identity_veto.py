"""Owner withdrawals of automatic recognition, independent of explicit approvals.

Use the exact (provider, league, number) from apif_auto_teams.csv, with the
owner's decision beside each entry. Fixture-level APIF mistakes continue to
use identity_exclusions.json, including the temporary JC history loan.
"""

EXCLUDED: frozenset[tuple[str, str, str]] = frozenset()


def excluded(provider, league, number):
    return (provider, league, str(number)) in EXCLUDED
