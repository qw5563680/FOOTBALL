"""T208: exercise the original T99, T20 and T22 assertions with both cups approved."""

import io
import json
from pathlib import Path

import pytest

from test_cloud_apis import ROOT
from test_cloud_apis import environment as environment
from test_cloud_cups import (
    test_cup_backfill_roundtrips_and_second_run_inserts_zero as test_cup_roundtrip,
)
from test_cloud_cups import (
    test_direct_cup_union_keeps_completed_seasons_when_later_fetch_fails as test_cup_union,
)
from test_t22_backfill import (
    test_paid_backfill_repeat_retains_quota_and_source_priority as test_paid_backfill,
)
from test_t99_canonical_entrypoints import cup_archive as cup_archive
from test_t99_canonical_entrypoints import (
    test_apply_revalidates_current_country_before_writing_any_identity as test_revalidate,
)
from test_t99_canonical_entrypoints import (
    test_plan_and_apply_use_the_same_verified_team_country as test_plan_and_apply,
)
from zucai.sources.apif_aliases import validate_approvals

# Recollect these cases with their original parametrization and assertions.
__all__ = [
    "test_cup_roundtrip",
    "test_cup_union",
    "test_paid_backfill",
    "test_plan_and_apply",
    "test_revalidate",
]

CLUBS = {
    "254": "Heart Of Midlothian",
    "397": "FC Midtjylland",
    "606": "FC Lugano",
    "617": "Panathinaikos",
    "3364": "Borac Banja Luka",
    "573": "FK Partizan",
    "608": "HNK Hajduk Split",
}


@pytest.fixture(scope="module", autouse=True)
def approved_in_both_cups():
    """Install the upstream table before any function-scoped fixtures run."""
    official = ROOT / "data/team_aliases/api_football.json"
    aliases = json.loads(official.read_bytes())
    for league in ("欧协联", "欧罗巴"):
        for pid, name in CLUBS.items():
            aliases.setdefault(league, {})[pid] = dict(
                status="approved",
                name=name,
                canonical=f"模拟批准球队{pid}",
                approved_by="synthetic",
                approved_utc="2026-12-18T00:00:00Z",
                approval_pr="https://github.com/qw5563680/FOOTBALL/pull/999999999",
                binding_scope={"leagues": [league], "category": "club/men/senior/first"},
            )
    validate_approvals(aliases, require_metadata=True)
    payload = json.dumps(aliases, ensure_ascii=False)
    original = Path.open

    def read_approved(path, mode="r", *args, **kwargs):
        if path == official and mode in ("r", "rt", "rb"):
            return io.BytesIO(payload.encode()) if mode == "rb" else io.StringIO(payload)
        return original(path, mode, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Path, "open", read_approved)
        assert json.loads(official.read_bytes()) == aliases
        yield
